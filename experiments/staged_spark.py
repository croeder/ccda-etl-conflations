"""The staging layer on Spark: the same adapter and the same rules as staged.py, for more documents than one machine holds.

Each worker runs the adapter on its own documents and writes its part of the staging tables as Parquet. Then Spark
runs to_omop_spark.sql, which to_spark.py makes from the DuckDB version.

  compare   check that Spark's records are the DuckDB version's, field for field
  time      time both parts, and the DuckDB version on the same staging tables

usage: python3 experiments/staged_spark.py compare --src <package src> --xml <dir> [--concept CONCEPT.csv] [--cores N]
       python3 experiments/staged_spark.py time    --src <package src> --xml <dir> [--concept CONCEPT.csv] [--cores N]
              [--repeats N] [--copies N] [--work data/staged_spark]

--copies repeats the staging tables, as if there were that many times the patients, to see how the SQL grows.
Needs Spark 4 and Java 17 or later.
"""
import argparse, glob, os, re, shutil, statistics, sys, time
from collections import Counter

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
sys.path[:0] = [os.path.join(ROOT, 'experiments'), os.path.join(ROOT, 'lib'), os.path.join(ROOT, 'staging')]
import bench_common as bc
import staged, to_spark

DOCS_PER_FILE = 1000                                        # document ids are the file's number times this


def read(name):
    with open(os.path.join(ROOT, 'staging', name), encoding='utf-8') as f:
        return f.read()


def arrow_schemas():
    """The staging tables' columns and types, from schema.sql."""
    import pyarrow as pa
    types = {'BIGINT': pa.int64(), 'INTEGER': pa.int32(), 'VARCHAR': pa.string(), 'BOOLEAN': pa.bool_(),
             'DOUBLE': pa.float64(), 'TIMESTAMP': pa.timestamp('us')}
    return {name: pa.schema([(c, types[t]) for c, t in re.findall(r'^\s+(\w+)\s+([A-Z]+)', body, re.M)])
            for name, body in re.findall(r'CREATE OR REPLACE TABLE (\w+) \((.*?)\n\);', read('schema.sql'), re.S)}


def fill_part(numbered, src, out, patients, partners):
    """Stage some files, on a worker: read each document once and write this part of every staging table."""
    import contextlib, importlib
    import pyarrow as pa, pyarrow.parquet as pq
    sys.path[:0] = [p for p in (os.path.join(ROOT, 'lib'), os.path.join(ROOT, 'staging')) if p not in sys.path]
    import adapter
    import bench_common as bc
    from lxml import etree
    numbered = list(numbered)
    if not numbered:
        return
    with contextlib.redirect_stdout(sys.stderr):
        package = bc.load_package(src)
        a = adapter.Adapter(importlib.import_module(package.__name__.rsplit('.', 1)[0] + '.util').cast_to_datetime)
        docs = []
        for i, path in numbered:
            name = os.path.basename(path)
            for j, m in enumerate(bc.DOC_RE.finditer(bc.read_text(path))):
                tree, document_id = etree.fromstring(m.group(1)), i * DOCS_PER_FILE + j
                person = str(patients.get(name, 0)) if adapter.PATIENTS(tree) else None
                docs.append((document_id, name, person, partners.get(name, 0)))
                a.read(tree, document_id, person)
    a.rows['staging_document'] = docs
    columns = dict(adapter.COLUMNS, staging_document=['document_id', 'filename', 'patient_id', 'data_partner_id'])
    for table, schema in arrow_schemas().items():
        if table in columns:
            values = list(zip(*a.rows[table])) or [[] for _ in columns[table]]
            by_name = dict(zip(columns[table], values))
            pq.write_table(pa.table([pa.array(by_name[f.name], f.type) for f in schema], schema=schema),
                           os.path.join(out, table, f'part-{numbered[0][0]:05d}.parquet'))
    yield len(docs)


class SparkStaged:
    def __init__(self, work, cores):
        from pyspark.sql import SparkSession
        os.environ['NO_TYPEGUARD'] = '1'
        os.environ['PYSPARK_PYTHON'] = sys.executable      # or the workers run whichever python3 comes first, without the packages
        # so that the workers can find this file, the adapter and the package's helpers
        os.environ['PYTHONPATH'] = os.pathsep.join([os.path.join(ROOT, d) for d in ('experiments', 'lib', 'staging')]
                                                   + [p for p in [os.environ.get('PYTHONPATH')] if p])
        self.work, self.cores = os.path.abspath(work), cores
        self.staging, self.out = os.path.join(self.work, 'staging'), os.path.join(self.work, 'omop')
        self.spark = (SparkSession.builder.master(f'local[{cores}]').appName('staged')
                      .config('spark.driver.memory', os.environ.get('SPARK_MEMORY', '3g')).config('spark.ui.enabled', 'false')
                      .config('spark.ui.showConsoleProgress', 'false').config('spark.sql.shuffle.partitions', str(cores * 2))
                      .config('spark.sql.files.maxPartitionBytes', '16m')
                      .config('spark.sql.warehouse.dir', self.out).getOrCreate())
        self.spark.sparkContext.setLogLevel('ERROR')

    def fill(self, files, src, patients, partners):
        shutil.rmtree(self.staging, ignore_errors=True)
        for table in arrow_schemas():
            os.makedirs(os.path.join(self.staging, table))
        src, out, numbered = os.path.abspath(src), self.staging, [(i, os.path.abspath(p)) for i, p in enumerate(files)]
        rdd = self.spark.sparkContext.parallelize(numbered, min(len(files), self.cores * 4))
        return sum(rdd.mapPartitions(lambda part: fill_part(part, src, out, patients, partners)).collect())

    def vocabulary(self, codemap):
        import pyarrow as pa, pyarrow.parquet as pq
        rows = [(s, c, int(r[0]['source_concept_id']), r[0]['target_domain_id'], int(r[0]['target_concept_id']))
                for (s, c), r in codemap.items() if r]
        os.makedirs(os.path.join(self.work, 'codemap'), exist_ok=True)
        names = ['code_system', 'code', 'source_concept_id', 'domain_id', 'concept_id']
        types = [pa.string(), pa.string(), pa.int32(), pa.string(), pa.int32()]
        pq.write_table(pa.table([pa.array(v, t) for v, t in zip(zip(*rows), types)], names=names),
                       os.path.join(self.work, 'codemap', 'codemap.parquet'))

    def to_omop(self):
        for table in arrow_schemas():
            if os.listdir(os.path.join(self.staging, table)):
                self.spark.read.parquet(os.path.join(self.staging, table)).createOrReplaceTempView(table)
        self.spark.read.parquet(os.path.join(self.work, 'codemap')).createOrReplaceTempView('codemap')
        shutil.rmtree(self.out, ignore_errors=True)
        for s in to_spark.statements(read('to_omop_spark.sql')):
            self.spark.sql(s)

    def records(self):
        for table in staged.TABLES:
            for row in self.spark.table(table).toLocalIterator():
                r = row.asDict()
                r.pop('document_id')
                yield r


class Duck:
    """The DuckDB version, on the staging tables the workers wrote."""

    def __init__(self, work, cores):
        import duckdb
        self.work, self.db = os.path.abspath(work), duckdb.connect()
        self.db.execute(f'SET threads TO {cores}')

    def to_omop(self):
        for table in arrow_schemas():
            files = os.path.join(self.work, 'staging', table, '*.parquet')
            if glob.glob(files):
                self.db.execute(f"CREATE OR REPLACE VIEW {table} AS SELECT * FROM '{files}'")
        self.db.execute(f"CREATE OR REPLACE VIEW codemap AS SELECT * FROM '{self.work}/codemap/*.parquet'")
        self.db.execute(read('to_omop.sql'))
        out = os.path.join(self.work, 'omop_duckdb')
        os.makedirs(out, exist_ok=True)
        for table in staged.TABLES:                         # Spark writes its tables to disk, so this does too
            self.db.execute(f"COPY {table} TO '{out}/{table}.parquet' (FORMAT parquet)")

    def records(self):
        for table in staged.TABLES:
            cursor = self.db.execute(f'SELECT * EXCLUDE (document_id) FROM {table}')
            names = [c[0] for c in cursor.description]
            for row in cursor.fetchall():
                yield dict(zip(names, row))

    def repeat(self, copies):
        """Repeat every staging table, giving each copy its own documents, events and patients."""
        per_copy = self.db.execute(f"SELECT max(document_id) + 1 FROM '{self.work}/staging/staging_document/*.parquet'").fetchone()[0]
        import adapter
        for table, schema in arrow_schemas().items():
            folder = os.path.join(self.work, 'staging', table)
            if not glob.glob(f'{folder}/*.parquet'):
                continue
            shift = {'document_id': f'(document_id + k * {per_copy})::INTEGER', 'patient_id': '(patient_id::BIGINT + k * 1000000)::VARCHAR'}
            shift.update({c: f'{c} + k * {per_copy * adapter.MAX_EVENTS}' for c in ('event_id', 'parent_event_id')})
            columns = ', '.join(f'{shift[c]} AS {c}' if c in shift else c for c in schema.names)
            os.makedirs(folder + '_copies')
            self.db.execute(f"COPY (SELECT {columns} FROM '{folder}/*.parquet', (SELECT unnest(range({copies})) AS k)) "
                            f"TO '{folder}_copies/all.parquet' (FORMAT parquet)")
            shutil.rmtree(folder); os.rename(folder + '_copies', folder)


def key(record):
    return staged.key({k: str(v) if hasattr(v, 'isoformat') else v for k, v in record.items()})


def setup(a):
    files = bc.list_files(a.xml)
    codemap = bc.build_maps(files, a.concept)[0]
    names = [os.path.basename(p) for p in files]
    return files, codemap, {n: 900000 + i for i, n in enumerate(names)}, {n: 7 for n in names}


def compare(a):
    files, codemap, patients, partners = setup(a)
    s = SparkStaged(a.work, a.cores)
    n = s.fill(files, a.src, patients, partners)
    s.vocabulary(codemap); s.to_omop()
    d = Duck(a.work, a.cores); d.to_omop()
    expected, got = Counter(map(key, d.records())), Counter(map(key, s.records()))
    missing, extra = expected - got, got - expected
    print(f'{n} documents: DuckDB {sum(expected.values()):,} records, Spark {sum(got.values()):,}, '
          f'identical {sum((expected & got).values()):,}, missing {sum(missing.values()):,}, extra {sum(extra.values()):,}')
    for m, x in list(zip(sorted(missing), sorted(extra)))[:3]:
        print(f'  DuckDB only: {sorted(set(m) - set(x))}\n  Spark only: {sorted(set(x) - set(m))}', file=sys.stderr)
    return 1 if missing or extra or not expected else 0


def timed(f, repeats):
    """The first time, and the median of the ones after it: Spark compiles its queries the first time."""
    out = []
    for _ in range(repeats + 1):
        t = time.perf_counter(); f(); out.append(time.perf_counter() - t)
    return out[0], statistics.median(out[1:])


def time_all(a):
    files, codemap, patients, partners = setup(a)
    t = time.perf_counter()
    s = SparkStaged(a.work, a.cores); s.spark.range(1).count()
    start = time.perf_counter() - t
    fill = timed(lambda: s.fill(files, a.src, patients, partners), a.repeats)
    d = Duck(a.work, a.cores)
    if a.copies > 1:
        d.repeat(a.copies)
    s.vocabulary(codemap)
    duck, spark = timed(d.to_omop, a.repeats), timed(s.to_omop, a.repeats)
    events = d.db.execute('SELECT count(*) FROM staging_event').fetchone()[0]
    records = sum(d.db.execute(f'SELECT count(*) FROM {t}').fetchone()[0] for t in staged.TABLES)
    print(f'{len(files)} documents, {a.cores} cores, median of {a.repeats} after the first. Starting Spark takes {start:.1f} s and '
          f'filling staging with it {fill[0]:.1f} s the first time, then {fill[1]:.1f} s.\n')
    print(f'Staging to OMOP, {a.copies} times the documents: {events:,} staged events, {records:,} records.\n')
    print('| Seconds | First | Later |\n| --- | --- | --- |')
    for name, v in (('DuckDB', duck), ('Spark', spark)):
        print(f'| {name} | {v[0]:.1f} | {v[1]:.1f} |')


ap = argparse.ArgumentParser()
ap.add_argument('step', choices=['compare', 'time'])
ap.add_argument('--src', required=True); ap.add_argument('--xml', required=True); ap.add_argument('--concept')
ap.add_argument('--cores', type=int, default=os.cpu_count()); ap.add_argument('--repeats', type=int, default=3)
ap.add_argument('--copies', type=int, default=1); ap.add_argument('--work', default='data/staged_spark')
if __name__ == '__main__':
    a = ap.parse_args()
    sys.exit({'compare': compare, 'time': time_all}[a.step](a) or 0)
