"""A staging layer for five C-CDA sections: does it give the same OMOP records, and when is it faster?

"Engineering the missing middle" (doi:10.1093/jamia/ocag193) proposes a staging layer between the
parser and the vocabulary mapping, and sketches one in its Table 1. This experiment fills in that
sketch for Procedures, the paper's own example, and for Results, Vital Signs, Medications and
Problems, and converts them to OMOP in SQL (DuckDB).

  compare   convert the documents both ways and compare every field of every record
  time      time both ways, for a first run and for the two kinds of re-run

The direct pipeline is the conversion package's configurations for the same sections, unchanged. Facts
that belong to a whole document (person, provider, visit) come from the package's own header and
encounter configurations and are given to both pipelines, outside the timings.

`time` also measures "same code, nothing saved": the adapter and the SQL run together, with the
staging tables in memory and thrown away. It separates what staging saves from what comes of
rewriting the package's general code as an adapter for a few sections.

usage: python3 experiments/staged.py compare --src <package src> --xml <dir> [--concept CONCEPT.csv]
       python3 experiments/staged.py time    --src <package src> --xml <dir> [--concept CONCEPT.csv]
              [--repeats N] [--db staging.duckdb]
       --sections results limits either step to one section; separate several with commas
"""
import argparse, contextlib, datetime, importlib, os, re, statistics, sys, time
from collections import Counter, defaultdict

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path[:0] = [os.path.join(ROOT, 'lib'), os.path.join(ROOT, 'staging')]
import bench_common as bc

# a configuration's path names its section's template
TEMPLATES = {'procedures': '10.20.22.2.7', 'results': '10.20.22.2.3', 'vital_signs': '10.20.22.2.4',
             'medications': '10.20.22.2.1', 'problems': '10.20.22.2.5'}
CONTEXT = ('person_id', 'provider_id', 'visit_occurrence_id')
TABLES = ('procedure_occurrence', 'measurement', 'observation', 'device_exposure', 'drug_exposure', 'condition_occurrence')


class Direct:
    """The conversion package, limited to the configurations that read the given sections."""

    def __init__(self, src, maps, sections=tuple(TEMPLATES)):
        os.environ['NO_TYPEGUARD'] = '1'                    # same records either way; see `make records`
        with contextlib.redirect_stdout(sys.stderr):
            LD = bc.load_package(src)
        self.ddp, vt = LD.DDP, LD.VT
        name = LD.__name__.rsplit('.', 1)[0]
        self.to_datetime = importlib.import_module(name + '.util').cast_to_datetime
        meta = LD.get_meta_dict()
        self.configs = {k: v for k, v in meta.items() if self.reads(v, sections)}
        # everything that can give a document its person, provider or visit
        self.context_configs = {k: v for k, v in meta.items() if not self.reads(v, TEMPLATES)
                                and any(f in v and v[f]['config_type'] != 'FK' and v[f]['config_type'] for f in CONTEXT)
                                and v['root'].get('expected_domain_id') in ('Person', 'Provider', 'Visit')}
        codemap, visit, valueset, mspi, partner = maps
        for name, m in (('codemap', codemap), ('visitmap', visit), ('valueset', valueset)):
            if hasattr(vt, f'set_{name}_dict'):             # newer versions keep one map
                getattr(vt, f'set_{name}_dict')(m)
        vt.set_mspi_map(mspi); vt.set_partner_map(partner)
        self.partner = partner

    @staticmethod
    def reads(config, sections):
        return any(re.search(re.escape(TEMPLATES[s]) + '["\']', config['root']['element']) for s in sections)

    def context(self, tree, name):
        pk = defaultdict(list)
        for k, v in self.context_configs.items():
            self.ddp.parse_config_from_xml_file(tree, k, v, name, pk)
        return {f: list(pk[f]) for f in CONTEXT if pk[f]}

    def convert(self, tree, name, context):
        pk = defaultdict(list, {k: list(v) for k, v in context.items()})
        return {k: self.ddp.parse_config_from_xml_file(tree, k, v, name, pk) or [] for k, v in self.configs.items()}


def documents(files):
    """(file name, document text) for every ClinicalDocument."""
    return [(os.path.basename(p), m.group(1)) for p in files for m in bc.DOC_RE.finditer(bc.read_text(p))]


def parse(text):
    from lxml import etree
    return etree.fromstring(text)


def only(values):
    return int(values[0]) if values is not None and len(values) == 1 and values[0] is not None else None


class Staged:
    def __init__(self, path, to_datetime, sections=tuple(TEMPLATES)):
        import duckdb
        self.db = duckdb.connect(path)
        self.db.execute('SET threads TO 1')                 # the direct pipeline has one core too
        self.to_datetime, self.sections = to_datetime, sections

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

    def fill(self, trees, contexts, names, partner):
        import adapter
        a = adapter.Adapter(self.to_datetime, self.sections)
        self.sql('schema.sql')
        docs = []
        for i, (tree, context, name) in enumerate(zip(trees, contexts, names)):
            person = str(only(context.get('person_id')))
            docs.append((i, name, person, partner.get(name, 0), only(context.get('provider_id')),
                         only(context.get('visit_occurrence_id'))))
            a.read(tree, i, person)
        self.load('staging_document', ['document_id', 'filename', 'patient_id', 'data_partner_id', 'provider_id',
                                       'visit_occurrence_id'], docs)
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
    direct = Direct(a.src, (codemap, visit, valueset, {n: 900000 + i for i, n in enumerate(names)}, {n: 7 for n in names}), a.sections)
    return codemap, direct, documents(files)


def compare(a):
    codemap, direct, docs = setup(a)
    names, contexts, expected = [n for n, _ in docs], [], Counter()
    with contextlib.redirect_stdout(sys.stderr):            # the package prints a line for each bad date
        for i, (name, text) in enumerate(docs):             # one tree at a time: they take far more memory than the text
            tree = parse(text)
            contexts.append(direct.context(tree, name))
            expected.update((i, key(r)) for rows in direct.convert(tree, name, contexts[i]).values() for r in rows)
        staged = Staged(':memory:', direct.to_datetime, a.sections)
        staged.fill((parse(t) for _, t in docs), contexts, names, direct.partner)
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
    codemap, direct, docs = setup(a)
    names, texts = [n for n, _ in docs], [t for _, t in docs]
    with contextlib.redirect_stdout(sys.stderr):
        contexts = [direct.context(parse(t), n) for t, n in zip(texts, names)]
    out = {}

    def run_parse():
        for t in texts:
            parse(t)
    out['parse'] = timed(run_parse, a.repeats)

    def run_direct():
        for t, n, c in zip(texts, names, contexts):
            direct.convert(parse(t), n, c)
    out['direct'] = timed(run_direct, a.repeats)

    if os.path.exists(a.db):
        os.remove(a.db)
    saved, memory = (Staged(p, direct.to_datetime, a.sections) for p in (a.db, ':memory:'))
    for s in (saved, memory):
        s.vocabulary(codemap)

    def fill(s):
        s.fill((parse(t) for t in texts), contexts, names, direct.partner)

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
    print(f'{len(docs)} documents, {size / 1e6:.0f} MB, {entries:,} staged entries ({", ".join(a.sections)}), {records:,} records, one core, '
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
ap.add_argument('--sections', type=lambda s: tuple(s.split(',')), default=tuple(TEMPLATES))
if __name__ == '__main__':
    a = ap.parse_args()
    sys.exit({'compare': compare, 'time': time_all}[a.step](a) or 0)
