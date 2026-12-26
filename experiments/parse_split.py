"""Conflation: treating "XML parsing" as one step, when it is two: building the tree, then
extracting data from it.

Here XML parsing means only lxml turning the document's text into an etree. Extraction
means running XPath queries against that tree to get the values for OMOP fields.

For each document, times XML parsing alone (lxml building the tree, measured
directly), then the full conversion, and profiles the conversion to divide its time into:

  extraction      data_driven_parse, including the lxml parse and XPath calls it makes
                  (cProfile does not see lxml's compiled functions, so their time is
                  counted in the Python function that called them)
  mapping         vocabulary and value-set lookups (value_transformations)
  visit_reconcile visit_reconcilliation
  type_checking   typeguard's runtime checks (typeguard, typing, inspect)
  date_parsing    dateutil
  other           everything else (built-ins, logging, Python overhead)

Built-in calls such as isinstance() land in "other" even when type checking made them,
so --no-typeguard gives the direct measure of type checking: run once with and once
without, and compare conversion_s.

Profiling slows the conversion, so stage shares come from the profiled run and the
total from an unprofiled run.

With --rows-out, the records from the profiled run are written as compressed JSON lines,
one {"file", "config", "record"} object per line, so runs on different package versions
can be compared record by record. Writing happens after profiling stops.

With --repeats N the unprofiled conversion is timed N times: conversion_s is the mean,
and conversion_s_repeats lists each repeat's time, so totals over all files can be
compared repeat by repeat. Those are wall-clock times; conversion_cpu_s and
conversion_cpu_s_repeats are the processor time of the same repeats. Wall-clock well above
processor time means the conversion waited, for example for a busy core.

usage: python3 experiments/parse_split.py --src <package src> --xml <dir> [--concept CONCEPT.csv] [--label name]
            [--repeats N] [--rows-out rows.jsonl.xz]
"""
import argparse, cProfile, json, lzma, os, pstats, sys, time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'lib'))
import bench_common as bc
import results

ap = argparse.ArgumentParser()
ap.add_argument('--src', required=True)
ap.add_argument('--xml', required=True)
ap.add_argument('--concept')
ap.add_argument('--label', default='')
ap.add_argument('--repeats', type=int, default=1, help='time the unprofiled conversion this many times')
ap.add_argument('--rows-out', help='write every record to this .jsonl.xz file')
ap.add_argument('--no-typeguard', action='store_true', help='replace runtime type checking with a no-op before loading the package')
a = ap.parse_args()
if a.no_typeguard:
    import types as _t
    tg = _t.ModuleType('typeguard'); tg.typechecked = lambda f=None, **k: f if f else (lambda g: g)
    sys.modules['typeguard'] = tg

LD = bc.load_package(a.src)
files = bc.list_files(a.xml)
maps = bc.build_maps(files, a.concept)


def stage_of(filename, funcname):
    if any(x in filename for x in ('typeguard', 'typing.py', 'typing_extensions', 'inspect.py')):
        return 'type_checking'
    if 'dateutil' in filename or '_strptime' in filename:
        return 'date_parsing'
    if 'visit_reconcilliation' in filename:
        return 'visit_reconcile'
    if 'value_transformations' in filename:
        return 'mapping'
    if 'data_driven_parse' in filename:
        return 'extraction'
    return 'other'


rows = []
rows_out = lzma.open(a.rows_out, 'wt', encoding='utf-8') if a.rows_out else None
for f in files:
    text = bc.read_text(f)
    mb = len(text.encode('utf-8')) / 1e6
    from lxml import etree
    t = time.perf_counter()
    for m in bc.DOC_RE.finditer(text):
        etree.fromstring(m.group(1).encode('utf-8'))
    parse_s = time.perf_counter() - t

    times, cpu_times = [], []
    for _ in range(a.repeats):
        t, c = time.perf_counter(), time.process_time()
        n = sum(1 for _ in bc.convert_text(LD, text, f, maps))
        times.append(time.perf_counter() - t)
        cpu_times.append(time.process_time() - c)
    total_s, total_cpu_s = sum(times) / len(times), sum(cpu_times) / len(cpu_times)

    prof = cProfile.Profile()
    prof.enable()
    recs = list(bc.convert_text(LD, text, f, maps))
    prof.disable()
    if rows_out:
        for cfg, rec in recs:
            rows_out.write(json.dumps({'file': os.path.basename(f), 'config': cfg, 'record': rec},
                                      sort_keys=True, default=str) + '\n')
    del recs
    st = pstats.Stats(prof)
    by = {'extraction': 0.0, 'mapping': 0.0, 'visit_reconcile': 0.0,
          'type_checking': 0.0, 'date_parsing': 0.0, 'other': 0.0}
    for (fn, ln, name), (cc, nc, tt, ct, callers) in st.stats.items():
        by[stage_of(fn, name)] += tt
    prof_total = sum(by.values()) or 1.0
    row = {'label': a.label, 'inputs': os.path.basename(os.path.normpath(a.xml)),
           'typeguard': 'off' if a.no_typeguard else 'on', 'file': os.path.basename(f), 'MB': round(mb, 3), 'records': n,
           'xml_parse_only_s': round(parse_s, 4), 'conversion_s': round(total_s, 3),
           'repeats': a.repeats, 'conversion_s_repeats': ';'.join(f'{x:.3f}' for x in times),
           'conversion_cpu_s': round(total_cpu_s, 3), 'conversion_cpu_s_repeats': ';'.join(f'{x:.3f}' for x in cpu_times),
           'xml_parse_share_of_conversion': round(parse_s / total_s, 4) if total_s else ''}
    row.update({f'{k}_share': round(v / prof_total, 4) for k, v in by.items()})
    rows.append(row)
    print(f"{row['file'][:40]:40s} {mb:7.2f} MB  XML parse (build tree) {parse_s:6.3f}s  convert {total_s:7.2f}s  "
          f"XML parse (build tree)/convert {100 * row['xml_parse_share_of_conversion']:5.1f}%  "
          + '  '.join(f"{k} {100 * v / prof_total:4.1f}%" for k, v in by.items()), flush=True)

if rows_out:
    rows_out.close()
    print('records:', a.rows_out)
tot_parse = sum(r['xml_parse_only_s'] for r in rows); tot_conv = sum(r['conversion_s'] for r in rows)
print(f"\nall {len(rows)} files: XML parse (build tree) {tot_parse:.2f}s = {100 * tot_parse / tot_conv:.1f}% of conversion {tot_conv:.1f}s")
print('results:', results.write('parse_split', rows, a.src, config=('inputs', 'typeguard')))
