"""Summarize results/*.csv as Markdown tables, grouped by host and label."""
import csv, glob, os, statistics
from collections import defaultdict

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))


def load(name):
    p = os.path.join(ROOT, 'results', f'{name}.csv')
    return list(csv.DictReader(open(p))) if os.path.exists(p) else []


def f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


out = ['# Results', '']

rows = load('parse_split')
if rows:
    out += ['## XML parsing against conversion (parse_split)', '',
            '| host | label | typeguard | files | MB | XML parse (build tree) s | conversion s | XML parse (build tree) share | extraction | mapping | visit reconcile | type checking | date parsing | other |',
            '| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |']
    g = defaultdict(list)
    for r in rows:
        g[(r['host'], r['label'], r.get('typeguard', ''))].append(r)
    for (h, l, tg), rs in sorted(g.items()):
        p, c = sum(f(r['xml_parse_only_s']) for r in rs), sum(f(r['conversion_s']) for r in rs)
        med = lambda k: f'{100 * statistics.median(f(r[k]) for r in rs):.0f}%'
        out.append(f"| {h} | {l} | {tg} | {len(rs)} | {sum(f(r['MB']) for r in rs):.1f} | {p:.2f} | {c:.1f} | {100 * p / c:.1f}% | "
                   f"{med('extraction_share')} | {med('mapping_share')} | {med('visit_reconcile_share')} | "
                   f"{med('type_checking_share')} | {med('date_parsing_share')} | {med('other_share')} |")
    out += ['', 'Stage columns are medians across files of shares from a profiled run; extraction includes the lxml parse and XPath calls.', '']

rows = load('narrative_sweep')
if rows:
    out += ['## Bytes against work (narrative_sweep)', '',
            '| host | label | target share | files | MB | narrative | records | XML parse (build tree) s | conversion s | Go s |',
            '| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |']
    g = defaultdict(list)
    for r in rows:
        g[(r['host'], r['label'], f(r['target_share']))].append(r)
    for (h, l, s), rs in sorted(g.items()):
        mb = sum(f(r['MB']) for r in rs)
        nar = sum(f(r['narrative_share']) * f(r['MB']) for r in rs) / mb if mb else 0
        # blank when the Go converter was not run, so it does not read as a measured 0.00
        go = f"{sum(f(r['go_s']) for r in rs):.2f}" if any(r['go_s'] for r in rs) else ''
        out.append(f"| {h} | {l} | {s:.2f} | {len(rs)} | {mb:.1f} | {100 * nar:.0f}% | {sum(int(f(r['records'])) for r in rs)} | "
                   f"{sum(f(r['xml_parse_s']) for r in rs):.2f} | {sum(f(r['conversion_s']) for r in rs):.1f} | {go} |")
    out.append('')

rows = load('step1_spark_design')
if rows:
    out += ['## Spark design on one machine (step1_spark_design)', '',
            '| host | variant | package | type checking | files | MB | cores | batch | seconds | of which maps | MB/s | records |',
            '| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |']
    for r in rows:
        out.append(f"| {r['host']} | {r['variant']} | {r['package_commit']} | {r.get('typeguard', '')} | {r['files']} | {r['MB']} | {r['cores_used']} | {r['batch']} | {r['seconds']} | {r.get('maps_s', '')} | {r['MB_per_s']} | {r['records']} |")
    out += ['', 'A multiprocessing baseline; B plain Spark; C with the EAV pivot; D with per-batch rebuilds; E typed per-table outputs from a persisted RDD. JA, JB, JC and JE are the same designs with the Java converter, whose maps are made before timing starts.', '']

if len(out) == 2:
    out.append('No results yet.')
print('\n'.join(out))
