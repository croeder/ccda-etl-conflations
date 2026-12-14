"""Unit tests for lib/results.py: one result per configuration, machine columns.

run: .venv/bin/python -m unittest discover -s tests -v
"""
import csv, os, platform, subprocess, sys, tempfile, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'lib'))
import results


def git_repo_with_commit(parent, name):
    """A real git repository with one commit; returns (its src folder, short commit)."""
    repo = os.path.join(parent, name)
    src = os.path.join(repo, 'src')
    os.makedirs(src)
    env = {**os.environ, 'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@t', 'GIT_COMMITTER_NAME': 't', 'GIT_COMMITTER_EMAIL': 't@t'}
    subprocess.run(['git', 'init', '-q', repo], check=True)
    with open(os.path.join(src, 'x.py'), 'w') as f:
        f.write(name)
    subprocess.run(['git', '-C', repo, 'add', '.'], check=True)
    subprocess.run(['git', '-C', repo, 'commit', '-q', '-m', name], check=True, env=env)
    head = subprocess.run(['git', '-C', repo, 'rev-parse', '--short', 'HEAD'], capture_output=True, text=True).stdout.strip()
    return src, head


class ResultsWriteTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = os.path.join(self.tmp.name, 'results')
        self.env = {k: os.environ.get(k) for k in ('RESULTS_DIR', 'BENCH_HOST')}
        os.environ['RESULTS_DIR'] = self.dir
        os.environ.pop('BENCH_HOST', None)

    def tearDown(self):
        for k, v in self.env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def read(self, experiment='exp'):
        with open(os.path.join(self.dir, f'{experiment}.csv'), newline='') as f:
            return list(csv.DictReader(f))

    def text(self, experiment='exp'):
        with open(os.path.join(self.dir, f'{experiment}.csv')) as f:
            return f.read()

    def rows(self, tg, t, files=('a.xml', 'b.xml'), inputs='p2'):
        return [{'inputs': inputs, 'typeguard': tg, 'file': f, 'conversion_s': t} for f in files]

    def test_ResultsWrite_WHEN_same_configuration_written_twice_SHOULD_keep_only_second_rows(self):
        results.write('exp', self.rows('off', 1.0), config=('inputs', 'typeguard'))
        results.write('exp', self.rows('off', 2.0), config=('inputs', 'typeguard'))
        got = self.read()
        self.assertEqual(len(got), 2)
        self.assertEqual({r['conversion_s'] for r in got}, {'2.0'})

    def test_ResultsWrite_WHEN_other_configuration_written_SHOULD_keep_existing_rows(self):
        results.write('exp', self.rows('on', 1.0), config=('inputs', 'typeguard'))
        results.write('exp', self.rows('off', 2.0), config=('inputs', 'typeguard'))
        got = self.read()
        self.assertEqual(sorted((r['typeguard'], r['conversion_s']) for r in got),
                         [('off', '2.0'), ('off', '2.0'), ('on', '1.0'), ('on', '1.0')])

    def test_ResultsWrite_WHEN_inputs_differ_SHOULD_keep_both_configurations(self):
        results.write('exp', self.rows('off', 1.0, inputs='p2'), config=('inputs', 'typeguard'))
        results.write('exp', self.rows('off', 2.0, inputs='p20'), config=('inputs', 'typeguard'))
        self.assertEqual(sorted({(r['inputs'], r['conversion_s']) for r in self.read()}), [('p2', '1.0'), ('p20', '2.0')])

    def test_ResultsWrite_WHEN_rerun_has_fewer_files_SHOULD_drop_old_rows_of_that_configuration(self):
        results.write('exp', self.rows('off', 1.0, files=('a.xml', 'b.xml', 'c.xml')), config=('inputs', 'typeguard'))
        results.write('exp', self.rows('off', 2.0, files=('a.xml',)), config=('inputs', 'typeguard'))
        got = self.read()
        self.assertEqual([(r['file'], r['conversion_s']) for r in got], [('a.xml', '2.0')])

    def test_ResultsWrite_WHEN_package_commit_differs_SHOULD_keep_both_configurations(self):
        src1, c1 = git_repo_with_commit(self.tmp.name, 'pkg1')
        src2, c2 = git_repo_with_commit(self.tmp.name, 'pkg2')
        results.write('exp', self.rows('off', 1.0), src=src1, config=('inputs', 'typeguard'))
        results.write('exp', self.rows('off', 2.0), src=src2, config=('inputs', 'typeguard'))
        got = self.read()
        self.assertEqual(sorted({(r['package_commit'], r['conversion_s']) for r in got}), sorted([(c1, '1.0'), (c2, '2.0')]))

    def test_ResultsWrite_WHEN_host_differs_SHOULD_keep_both_configurations(self):
        os.environ['BENCH_HOST'] = 'machine-1'
        results.write('exp', self.rows('off', 1.0), config=('inputs', 'typeguard'))
        os.environ['BENCH_HOST'] = 'machine-2'
        results.write('exp', self.rows('off', 2.0), config=('inputs', 'typeguard'))
        self.assertEqual(sorted({(r['host'], r['conversion_s']) for r in self.read()}),
                         [('machine-1', '1.0'), ('machine-2', '2.0')])

    def test_ResultsWrite_WHEN_no_config_columns_given_SHOULD_replace_every_row_of_same_host_and_commit(self):
        results.write('exp', self.rows('on', 1.0))
        results.write('exp', self.rows('off', 2.0))
        self.assertEqual({(r['typeguard'], r['conversion_s']) for r in self.read()}, {('off', '2.0')})

    def test_ResultsWrite_WHEN_rows_empty_SHOULD_return_None_and_create_no_file(self):
        self.assertIsNone(results.write('exp', [], config=('inputs',)))
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'exp.csv')))

    def test_ResultsWrite_WHEN_rows_empty_SHOULD_leave_existing_file_unchanged(self):
        results.write('exp', self.rows('off', 1.0), config=('inputs', 'typeguard'))
        before = self.text()
        results.write('exp', [], config=('inputs', 'typeguard'))
        self.assertEqual(self.text(), before)

    def test_ResultsWrite_WHEN_file_missing_SHOULD_create_folder_and_header(self):
        path = results.write('exp', self.rows('off', 1.0), config=('inputs', 'typeguard'))
        self.assertEqual(path, os.path.join(self.dir, 'exp.csv'))
        header = self.text().splitlines()[0].split(',')
        for col in ('inputs', 'typeguard', 'file', 'conversion_s', 'host', 'package_commit', 'timestamp'):
            self.assertIn(col, header)

    def test_ResultsWrite_WHEN_new_rows_lack_an_old_column_SHOULD_keep_that_column_for_old_rows(self):
        old = [{**r, 'go_s': '0.5'} for r in self.rows('on', 1.0)]
        results.write('exp', old, config=('inputs', 'typeguard'))
        results.write('exp', self.rows('off', 2.0), config=('inputs', 'typeguard'))
        got = self.read()
        self.assertEqual({r['go_s'] for r in got if r['typeguard'] == 'on'}, {'0.5'})
        self.assertEqual({r['go_s'] for r in got if r['typeguard'] == 'off'}, {''})

    def test_ResultsWrite_WHEN_old_rows_predate_the_inputs_column_SHOULD_keep_them(self):
        legacy = [{'typeguard': 'off', 'file': 'a.xml', 'conversion_s': '9.0'}]
        results.write('exp', legacy, config=('typeguard',))
        results.write('exp', self.rows('off', 2.0), config=('inputs', 'typeguard'))
        got = self.read()
        self.assertIn(('', '9.0'), {(r['inputs'], r['conversion_s']) for r in got})
        self.assertEqual(len(got), 3)

    def test_ResultsWrite_WHEN_config_value_is_number_SHOULD_match_its_text_in_the_file(self):
        results.write('exp', [{'inputs': 'p2', 'target_share': 0.3, 'conversion_s': 1.0}], config=('inputs', 'target_share'))
        results.write('exp', [{'inputs': 'p2', 'target_share': 0.3, 'conversion_s': 2.0}], config=('inputs', 'target_share'))
        self.assertEqual([r['conversion_s'] for r in self.read()], ['2.0'])


class MachineTest(unittest.TestCase):
    def test_Machine_WHEN_BENCH_HOST_unset_SHOULD_not_record_the_host_name(self):
        saved = os.environ.pop('BENCH_HOST', None)
        try:
            m = results.machine()
        finally:
            if saved is not None:
                os.environ['BENCH_HOST'] = saved
        self.assertNotIn(platform.node(), m['host'])
        self.assertEqual(m['host'], f"{m['cpu']}, {m['cores']} cores")

    def test_Machine_WHEN_BENCH_HOST_set_SHOULD_use_it_as_host(self):
        os.environ['BENCH_HOST'] = 'lab-box'
        try:
            self.assertEqual(results.machine()['host'], 'lab-box')
        finally:
            os.environ.pop('BENCH_HOST')


if __name__ == '__main__':
    unittest.main()
