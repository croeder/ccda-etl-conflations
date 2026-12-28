"""A staging layer for C-CDA: does it give the same OMOP records, and when is it faster?

"Engineering the missing middle" (doi:10.1093/jamia/ocag193) proposes a staging layer between the
parser and the vocabulary mapping, and sketches one in its Table 1. This experiment fills in that
sketch for everything the conversion package reads, and converts it to OMOP in SQL (DuckDB).

  compare   convert the documents both ways and compare every field of every record
  time      time both ways, for a first run and for the two kinds of re-run

The direct pipeline is the conversion package, unchanged, with all of its configurations and its
matching of records to visits.

`time` also measures "same code, nothing saved": the adapter and the SQL run together, with the
staging tables in memory and thrown away. It separates what staging saves from what comes of
rewriting the package's general code as an adapter.

usage: python3 experiments/staged.py compare --src <package src> --xml <dir> [--concept CONCEPT.csv]
       python3 experiments/staged.py time    --src <package src> --xml <dir> [--concept CONCEPT.csv]
              [--repeats N] [--db staging.duckdb]
"""
import argparse, contextlib, importlib, inspect, os, statistics, sys, time
from collections import Counter

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path[:0] = [os.path.join(ROOT, 'lib'), os.path.join(ROOT, 'staging')]
import bench_common as bc

TABLES = ('person', 'visit_occurrence', 'provider', 'care_site', 'location', 'condition_occurrence', 'procedure_occurrence',
          'measurement', 'observation', 'drug_exposure', 'device_exposure')


class Direct:
    """The conversion package."""

    def __init__(self, src, maps):
        os.environ['NO_TYPEGUARD'] = '1'                    # same records either way; see `make records`
        with contextlib.redirect_stdout(sys.stderr):
            self.package = bc.load_package(src)
        self.configs = self.package.get_meta_dict()
        name = self.package.__name__.rsplit('.', 1)[0]
        self.to_datetime = importlib.import_module(name + '.util').cast_to_datetime
        # vocabulary, visits, value sets, patient ids, data partners; newer versions use the first map for the next two
        one_map = 'visit_map_dict' not in inspect.signature(self.package.process_string_to_dict).parameters
        self.maps = (maps[0], *maps[3:]) if one_map else maps

    def convert(self, text, name):
        return self.package.process_string_to_dict(text, name, False, *self.maps)


def documents(files):
    """(file name, document text) for every ClinicalDocument."""
    return [(os.path.basename(p), m.group(1)) for p in files for m in bc.DOC_RE.finditer(bc.read_text(p))]


def parse(text):
    from lxml import etree
    return etree.fromstring(text)


class Staged:
    def __init__(self, path, to_datetime):
        import duckdb
        self.db = duckdb.connect(path)
        self.db.execute('SET threads TO 1')                 # the direct pipeline has one core too
        self.to_datetime = to_datetime

    def sql(self, name):
        with open(os.path.join(ROOT, 'staging', name), encoding='utf-8') as f:
            self.db.execute(f.read())

    def load(self, table, columns, rows):
        import pandas as pd
        frame = pd.DataFrame(rows, columns=columns, dtype=object)
        self.db.register('frame', frame)
        self.db.execute(f'INSERT INTO {table} ({", ".join(columns)}) SELECT * FROM frame')
        self.db.unregister('frame')

    def vocabulary(self, codemap):
        rows = [(s, c, r[0]['source_concept_id'], r[0]['target_domain_id'], r[0]['target_concept_id'])
                for (s, c), r in codemap.items() if r]
        self.db.execute('CREATE OR REPLACE TABLE codemap (code_system VARCHAR, code VARCHAR, source_concept_id INTEGER, '
                        'domain_id VARCHAR, concept_id INTEGER)')
        self.load('codemap', ['code_system', 'code', 'source_concept_id', 'domain_id', 'concept_id'], rows)

    def fill(self, trees, names, patients, partners):
        import adapter
        a = adapter.Adapter(self.to_datetime)
        self.sql('schema.sql')
        docs = []
        for i, (tree, name) in enumerate(zip(trees, names)):
            person = str(patients.get(name, 0)) if adapter.PATIENTS(tree) else None
            docs.append((i, name, person, partners.get(name, 0)))
            a.read(tree, i, person)
        self.load('staging_document', ['document_id', 'filename', 'patient_id', 'data_partner_id'], docs)
        for table, columns in adapter.COLUMNS.items():
            if a.rows[table]:
                self.load(table, columns, a.rows[table])

    def records(self):
        for table in TABLES:
            cursor = self.db.execute(f'SELECT * FROM {table}')
            names = [c[0] for c in cursor.description]
            for row in cursor.fetchall():
                r = dict(zip(names, row))
                yield r.pop('document_id'), r


def plain(v):
    return v.item() if hasattr(v, 'item') else v


def key(record):
    """A record as a set of its non-empty values, by name, type and value."""
    return tuple(sorted((k, type(v).__name__, str(v)) for k, v in ((k, plain(v)) for k, v in record.items()) if v is not None))


def setup(a):
    files = bc.list_files(a.xml)
    codemap, visit, valueset, _, _ = bc.build_maps(files, a.concept)
    names = [os.path.basename(p) for p in files]
    patients, partners = {n: 900000 + i for i, n in enumerate(names)}, {n: 7 for n in names}
    return codemap, Direct(a.src, (codemap, visit, valueset, patients, partners)), documents(files), patients, partners


def compare(a):
    codemap, direct, docs, patients, partners = setup(a)
    names, expected = [n for n, _ in docs], Counter()
    with contextlib.redirect_stdout(sys.stderr):            # the package prints a line for each bad date
        for i, (name, text) in enumerate(docs):
            expected.update((i, key(r)) for rows in direct.convert(text, name).values() for r in rows or [])
        staged = Staged(':memory:', direct.to_datetime)
        # one tree at a time: they take far more memory than the text
        staged.fill((parse(t) for _, t in docs), names, patients, partners)
    staged.vocabulary(codemap)
    staged.sql('to_omop.sql')
    got = Counter((i, key(r)) for i, r in staged.records())
    missing, extra = expected - got, got - expected
    print(f'{len(docs)} documents: direct {sum(expected.values()):,} records, staged {sum(got.values()):,}, '
          f'identical {sum((expected & got).values()):,}, missing {sum(missing.values()):,}, extra {sum(extra.values()):,}')
    by = Counter(dict((k, v) for k, _, v in r)['cfg_name'] for (_, r), n in expected.items() for _ in range(n))
    print('  ' + ', '.join(f'{k} {v:,}' for k, v in sorted(by.items())))
    for (i, m), (j, x) in list(zip(sorted(missing), sorted(extra)))[:3]:
        print(f'  {names[i]}\n    direct only: {sorted(set(m) - set(x))}\n    staged only: {sorted(set(x) - set(m))}', file=sys.stderr)
    if not expected:
        print('nothing was compared: no record from either pipeline, so check the vocabulary')
    return 1 if missing or extra or not expected else 0


def timed(f, repeats):
    out = []
    for _ in range(repeats):
        t = time.perf_counter(); f(); out.append(time.perf_counter() - t)
    return statistics.median(out)


def time_all(a):
    codemap, direct, docs, patients, partners = setup(a)
    names, texts = [n for n, _ in docs], [t for _, t in docs]
    out = {}

    def run_parse():
        for t in texts:
            parse(t)
    out['parse'] = timed(run_parse, a.repeats)

    def run_direct():
        with contextlib.redirect_stdout(sys.stderr):
            for t, n in zip(texts, names):
                direct.convert(t, n)
    out['direct'] = timed(run_direct, a.repeats)

    if os.path.exists(a.db):
        os.remove(a.db)
    saved, memory = Staged(a.db, direct.to_datetime), Staged(':memory:', direct.to_datetime)
    for s in (saved, memory):
        s.vocabulary(codemap)

    def fill(s):
        s.fill((parse(t) for t in texts), names, patients, partners)

    def fill_and_save():
        fill(saved); saved.db.execute('CHECKPOINT')

    def in_memory():
        fill(memory); memory.sql('to_omop.sql')

    def new_vocabulary():
        saved.vocabulary(codemap); saved.sql('to_omop.sql')
    out['fill'] = timed(fill_and_save, a.repeats)
    staging_bytes = os.path.getsize(a.db)
    out['map'] = timed(new_vocabulary, a.repeats)
    out['unsaved'] = timed(in_memory, a.repeats)
    size = sum(len(t.encode('utf-8', 'replace')) for t in texts)
    entries = saved.db.execute('SELECT count(*) FROM staging_event').fetchone()[0]
    records = sum(saved.db.execute(f'SELECT count(*) FROM {t}').fetchone()[0] for t in TABLES)
    rows = [('First run', out['direct'], out['unsaved'], out['fill'] + out['map']),
            ('Re-run, new vocabulary', out['direct'], out['unsaved'], out['map']),
            ('Re-run, adapter or schema changed', out['direct'], out['unsaved'], out['fill'] + out['map'])]
    print(f'{len(docs)} documents, {size / 1e6:.0f} MB, {entries:,} staged events, {records:,} records, one core, '
          f'median of {a.repeats}. XML parsing alone takes {out["parse"]:.2f} s.\n')
    print('| Seconds | Direct (the package) | Same code, nothing saved | Staged |\n| --- | --- | --- | --- |')
    for name, *v in rows:
        print(f'| {name} | ' + ' | '.join(f'{x:.2f}' for x in v) + ' |')
    print(f'\nFilling staging takes {out["fill"]:.2f} s and mapping it to OMOP {out["map"]:.2f} s. '
          f'The staging database is {staging_bytes / 1e6:.1f} MB.')


ap = argparse.ArgumentParser()
ap.add_argument('step', choices=['compare', 'time'])
ap.add_argument('--src', required=True); ap.add_argument('--xml', required=True); ap.add_argument('--concept')
ap.add_argument('--repeats', type=int, default=3); ap.add_argument('--db', default='data/staging.duckdb')
if __name__ == '__main__':
    a = ap.parse_args()
    sys.exit({'compare': compare, 'time': time_all}[a.step](a) or 0)
