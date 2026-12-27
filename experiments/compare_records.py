"""Do different versions of the converter produce the same records, value for value?

Three steps, each a subcommand, because each package version must load in its own process:

  maps      write the lookup files every converter reads (codemap.csv, mspi.csv, partner.csv),
            so Python and Java route records from the same vocabulary and ids
  convert   run one version of the Python package and write its records as JSON lines
  compare   compare record files against the first one and print a Markdown report

Each line of a record file is {"file", "doc", "config", "record"}; record is a list of
[field, value] pairs in output order, and each value is tagged with its type (I: integer,
F: float, S: string, D: date, T: datetime, B: boolean, null for none). The Java port's
--jsonl option writes the same format, so 1 and "1" count as different.

Records are matched within each document and configuration. "Matching" counts records that
have an identical partner in the baseline, whatever their order; "same order" says whether
they also come out in the same order.

A document a converter fails on is written to <out>.failed and reported; it is never dropped
from the comparison silently.

usage: python3 experiments/compare_records.py maps --xml <dir> [--concept CONCEPT.csv] --out <dir>
       python3 experiments/compare_records.py convert --src <package src> --xml <dir> --maps <dir>
              --out records.jsonl [--no-typeguard]
       python3 experiments/compare_records.py compare --xml <dir> name=records.jsonl [name=records.jsonl ...]
"""
import argparse, csv, datetime, hashlib, json, os, sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'lib'))
import bench_common as bc

CODEMAP = ['src_vocab_code_system', 'src_code', 'source_concept_id', 'target_domain_id', 'target_concept_id']


def write_maps(a):
    files = bc.list_files(a.xml)
    codemap = bc.build_maps(files, a.concept)[0]
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, 'codemap.csv'), 'w', newline='') as f:
        w = csv.writer(f); w.writerow(CODEMAP)
        for (system, code), rows in sorted(codemap.items()):
            for r in rows:
                w.writerow([system, code] + [r[c] for c in CODEMAP[2:]])
    # The converters look these up by file name. Every document gets its own person id.
    for name, column, value in (('mspi', 'person_id', lambda i: 900000 + i), ('partner', 'data_partner_id', lambda i: 7)):
        with open(os.path.join(a.out, name + '.csv'), 'w', newline='') as f:
            w = csv.writer(f); w.writerow(['filename', column])
            w.writerows((os.path.basename(p), value(i)) for i, p in enumerate(files))
    print(f'{len(files)} documents, {len(codemap)} codes -> {a.out}')


def read_maps(folder):
    codemap, other = defaultdict(list), defaultdict(list)
    with open(os.path.join(folder, 'codemap.csv'), newline='') as f:
        for r in csv.DictReader(f):
            key = (r['src_vocab_code_system'], r['src_code'])
            codemap[key].append({'source_concept_id': int(r['source_concept_id']), 'target_domain_id': r['target_domain_id'],
                                 'target_concept_id': int(r['target_concept_id'])})
            other[key].append({'source_concept_id': None, 'target_domain_id': r['target_domain_id'],
                               'target_concept_id': r['target_concept_id']})
    valueset, visit = dict(other), dict(other)
    # The package checks for these entries before it converts anything.
    valueset[('2.16.840.1.113883.6.238', '2106-3')] = [{'source_concept_id': None, 'target_domain_id': 'Race', 'target_concept_id': '8527'}]
    visit[('2.16.840.1.113883.6.259', '1026-4')] = [{'source_concept_id': None, 'target_domain_id': 'Visit', 'target_concept_id': '9201'}]

    def by_file(name, column):
        with open(os.path.join(folder, name + '.csv'), newline='') as f:
            return {r['filename']: r[column] for r in csv.DictReader(f)}
    return dict(codemap), visit, valueset, by_file('mspi', 'person_id'), by_file('partner', 'data_partner_id')


def tag(v):
    if v is None:
        return None
    if hasattr(v, 'item'):                       # numpy scalar
        v = v.item()
    if isinstance(v, bool):
        return f'B:{v}'
    if isinstance(v, datetime.datetime):         # before date: a datetime is also a date
        return f'T:{v}'
    if isinstance(v, datetime.date):
        return f'D:{v}'
    if isinstance(v, str):
        return 'S:' + v
    if isinstance(v, int):
        return f'I:{v}'
    if isinstance(v, float):
        return f'F:{v!r}'
    return f'X:{v!r}'


def convert(a):
    if a.no_typeguard:
        import types
        tg = types.ModuleType('typeguard'); tg.typechecked = lambda f=None, **k: f if f else (lambda g: g)
        sys.modules['typeguard'] = tg
    LD = bc.load_package(a.src)
    maps = read_maps(a.maps)
    files, n, failed = bc.list_files(a.xml), 0, []
    with open(a.out, 'w', encoding='utf-8') as out:
        for path in files:
            name = os.path.basename(path)
            for doc, m in enumerate(bc.DOC_RE.finditer(bc.read_text(path))):
                try:
                    tables = LD.process_string_to_dict(m.group(1), path, False, *maps)
                except Exception as e:
                    failed.append({'file': name, 'doc': doc, 'error': f'{type(e).__name__}: {e}'})
                    continue
                for config, records in tables.items():
                    for r in records or []:
                        out.write(json.dumps({'file': name, 'doc': doc, 'config': config,
                                              'record': [[k, tag(v)] for k, v in r.items()]}) + '\n')
                        n += 1
    with open(a.out + '.failed', 'w', encoding='utf-8') as f:
        f.writelines(json.dumps(x) + '\n' for x in failed)
    print(f'{len(files)} documents, {n} records, {len(failed)} documents failed -> {a.out}')


def load(path):
    """Digest of every record, in order, for each (file, doc, config); and the count of non-empty values."""
    groups, values = defaultdict(list), 0
    with open(path, encoding='utf-8') as f:
        for line in f:
            r = json.loads(line)
            values += sum(v is not None for _, v in r['record'])
            groups[(r['file'], r['doc'], r['config'])].append(hashlib.sha256(json.dumps(r['record']).encode()).digest())
    failed = 0
    if os.path.exists(path + '.failed'):
        with open(path + '.failed', encoding='utf-8') as f:
            failed = sum(1 for _ in f)
    return groups, values, failed


def compare(a):
    files = bc.list_files(a.xml)
    fingerprint = hashlib.sha256()
    for p in files:
        with open(p, 'rb') as f:
            fingerprint.update(hashlib.sha256(f.read()).digest())
    versions = [v.split('=', 1) for v in a.versions]
    base_name, (base, base_values, _) = versions[0][0], load(versions[0][1])
    out = [f'# Records compared on {os.path.basename(os.path.normpath(a.xml))}', '',
           f'{len(files)} documents. Every field of every record is compared, by value and type, with the first row; '
           f'the first row has {base_values:,} non-empty values.', '',
           f'Documents fingerprint (sha256): `{fingerprint.hexdigest()}`', '',
           '| Version | Records | Matching | Missing | Extra | Same order | Documents failed |',
           '| --- | --- | --- | --- | --- | --- | --- |']
    ok = True
    for name, path in versions:
        groups, _, failed = (base, base_values, load(path)[2]) if path == versions[0][1] else load(path)
        matching = missing = extra = 0
        bad = Counter()
        for key in set(base) | set(groups):
            x, y = Counter(base.get(key, [])), Counter(groups.get(key, []))
            m = sum((x & y).values())
            matching += m; missing += sum(x.values()) - m; extra += sum(y.values()) - m
            if x != y:
                bad[key[2]] += 1
        order = 'yes' if dict(groups) == dict(base) else 'no'
        ok = ok and not (missing or extra or failed)
        out.append(f'| {name} | {matching + extra:,} | {matching:,} | {missing:,} | {extra:,} | {order} | {failed} |')
        for config, n in bad.most_common(5):
            print(f'{name}: {config} differs in {n} documents', file=sys.stderr)
    out += ['', f'Every version produced the same records as {base_name}, value for value.' if ok
            else 'The versions do not all produce the same records.']
    print('\n'.join(out))
    return 0 if ok else 1


ap = argparse.ArgumentParser()
sub = ap.add_subparsers(dest='step', required=True)
p = sub.add_parser('maps'); p.add_argument('--xml', required=True); p.add_argument('--concept'); p.add_argument('--out', required=True)
p = sub.add_parser('convert'); p.add_argument('--src', required=True); p.add_argument('--xml', required=True)
p.add_argument('--maps', required=True); p.add_argument('--out', required=True); p.add_argument('--no-typeguard', action='store_true')
p = sub.add_parser('compare'); p.add_argument('--xml', required=True); p.add_argument('versions', nargs='+', metavar='name=records.jsonl')
a = ap.parse_args()
sys.exit({'maps': write_maps, 'convert': convert, 'compare': compare}[a.step](a) or 0)
