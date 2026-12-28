"""The Spark version of the staged pipeline must give the DuckDB version's records, on the same made-up documents.

Needs what test_staged.py needs, and Spark 4 with Java 17 or later; skipped without them.

run: .venv/bin/python -m unittest tests.test_staged_spark -v
"""
import contextlib, io, os, random, sys, tempfile, unittest
from collections import Counter

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(ROOT, 'experiments'), os.path.join(ROOT, 'staging')]
import test_staged as made_up
import to_spark


class SparkSql(unittest.TestCase):
    def test_the_file_is_up_to_date(self):
        def read(name):
            with open(os.path.join(ROOT, 'staging', name), encoding='utf-8') as f:
                return f.read()
        self.assertEqual(to_spark.convert(read('to_omop.sql')), read('to_omop_spark.sql'), 'run python3 staging/to_spark.py')


def session(work):
    try:
        import staged_spark
        with contextlib.redirect_stderr(io.StringIO()):
            return staged_spark, staged_spark.SparkStaged(work, 2)
    except Exception as e:
        raise unittest.SkipTest(f'no Spark 4 here: {type(e).__name__}')


@unittest.skipUnless(made_up.sp and os.path.isdir(made_up.SRC), 'needs duckdb, pandas and data/pkg/domain-first')
class SameAsDuckDB(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.module, cls.spark = session(os.path.join(cls.folder.name, 'work'))
        docs = made_up.make_documents()
        files = []
        for name, text in docs.items():
            files.append(os.path.join(cls.folder.name, name))
            with open(files[-1], 'w', encoding='utf-8') as f:
                f.write(text)
        cls.spark.fill(files, made_up.SRC, {n: 9 + i for i, n in enumerate(docs)}, {n: 7 for n in docs})
        cls.spark.vocabulary(made_up.CODES)
        cls.spark.to_omop()

    @classmethod
    def tearDownClass(cls):
        cls.spark.spark.stop()
        cls.folder.cleanup()

    def test_same_records(self):
        duck = self.module.Duck(self.spark.work, 2)
        duck.to_omop()
        expected, got = (Counter(map(self.module.key, x.records())) for x in (duck, self.spark))
        missing, extra = expected - got, got - expected
        detail = [(sorted(set(m) - set(x)), sorted(set(x) - set(m))) for m, x in zip(sorted(missing), sorted(extra))]
        self.assertGreater(sum(expected.values()), 20000)
        self.assertTrue(not missing and not extra, f'{sum(missing.values())} missing, {sum(extra.values())} extra; first: {detail[:2]}')

    def test_numbers_are_written_as_python_writes_them(self):
        random.seed(1)
        numbers = [0.0, 1.0, 5.25, 0.1, 0.0001, 0.00012, 0.00057624, 0.00001, 1.8254e-12, 1e-7, 9999999.0, 1e7, 12345678.5, 1e15, 1e16,
                   1.5e16, 1e22, 1.25e100, 123456789012.25, -0.0005, -2e7, -3e-9]
        numbers += [round(random.uniform(0, 10 ** e), random.randint(0, 12)) for e in range(-3, 12) for _ in range(20)]
        rows = self.spark.spark.createDataFrame([(x,) for x in numbers], 'x double').selectExpr('x', 'py_num(x) t').collect()
        self.assertEqual([(r.x, r.t) for r in rows if r.t != str(r.x)], [])


if __name__ == '__main__':
    unittest.main()
