"""Tests for the inputs the Makefile prepares. Vocabulary: a missing extract stops the run, and
CONCEPT_CSV makes the extract. Documents: from the release or from Synthea at a fixed date. They run the real make on small files in a temporary folder.

run: .venv/bin/python -m unittest discover -s tests -v
"""
import hashlib, os, shutil, subprocess, tempfile, unittest

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
COLUMNS = ['concept_id', 'concept_name', 'domain_id', 'vocabulary_id', 'concept_class_id', 'standard_concept',
           'concept_code', 'valid_start_date', 'valid_end_date', 'invalid_reason']
ROWS = [['1', 'a finding', 'Condition', 'SNOMED', 'Clinical Finding', 'S', '111', '19700101', '20991231', ''],
        ['2', 'a test', 'Measurement', 'LOINC', 'Lab Test', 'S', '222-2', '19700101', '20991231', ''],
        ['3', 'other', 'Device', 'Gemscript', 'X', 'S', '333', '19700101', '20991231', '']]
XML = ('<d><code code="111" codeSystem="2.16.840.1.113883.6.96"/>'
       '<code code="222-2" codeSystem="2.16.840.1.113883.6.1"/></d>')
CONCEPT = 'data/CONCEPT_p1_s42.csv'


class MakefileCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.join(tmp.name, 'repo')
        self.home = os.path.join(tmp.name, 'home')
        os.makedirs(self.home)
        os.makedirs(os.path.join(self.dir, 'data', 'raw_p1_s42'))
        shutil.copy(os.path.join(REPO, 'Makefile'), self.dir)
        shutil.copytree(os.path.join(REPO, 'scripts'), os.path.join(self.dir, 'scripts'))
        os.symlink(os.path.abspath(os.path.join(REPO, '.venv')), os.path.join(self.dir, '.venv'))
        self.write('data/raw_p1_s42/doc.xml', XML)

    def path(self, name):
        return os.path.join(self.dir, name)

    def write(self, name, text):
        with open(self.path(name), 'w') as f:
            f.write(text)
        return self.path(name)

    def read(self, name):
        with open(self.path(name)) as f:
            return f.read()

    def concept_csv(self, name='CONCEPT.csv', columns=COLUMNS, rows=ROWS):
        return self.write(name, '\n'.join('\t'.join(r) for r in [columns] + rows) + '\n')

    def slim(self, domain='Condition', name='my_slim.tsv'):
        return self.write(name, f'1\t{domain}\tSNOMED\tS\t111\t\n')

    def make(self, *args, target=CONCEPT):
        env = {k: v for k, v in os.environ.items() if k not in ('SLIM', 'CONCEPT_CSV', 'SYNTHETIC', 'MAKEFLAGS', 'MAKELEVEL')}
        env['HOME'] = self.home
        r = subprocess.run(['make', target, 'PATIENTS=1', *args], cwd=self.dir, env=env, capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr


class MakefileVocabularyTest(MakefileCase):
    def test_Makefile_WHEN_SLIM_is_missing_SHOULD_stop_and_say_how_to_make_it(self):
        code, out = self.make('SLIM=/no/such/slim.tsv')
        self.assertNotEqual(code, 0, out)
        self.assertIn('/no/such/slim.tsv', out)
        self.assertIn('CONCEPT_CSV=', out)
        self.assertFalse(os.path.exists(self.path(CONCEPT)))

    def test_Makefile_WHEN_no_vocabulary_is_given_SHOULD_stop_before_generating_documents(self):
        shutil.rmtree(self.path('data/raw_p1_s42'))
        self.write('scripts/run_synthea.sh', '#!/bin/sh\ntouch synthea_ran\nmkdir -p output/ccda\n')
        code, out = self.make(target='data')
        self.assertNotEqual(code, 0, out)
        self.assertFalse(os.path.exists(self.path('synthea_ran')), out)

    def test_Makefile_WHEN_an_empty_map_is_left_from_a_failed_run_SHOULD_rebuild_it(self):
        self.write(CONCEPT, '')
        code, out = self.make('SLIM=' + self.slim())
        self.assertEqual(code, 0, out)
        self.assertIn('\tCondition\tSNOMED\t', self.read(CONCEPT))

    def test_Makefile_WHEN_SLIM_is_missing_but_the_map_exists_SHOULD_still_stop(self):
        self.make('SLIM=' + self.slim())
        code, out = self.make('SLIM=/no/such/slim.tsv')
        self.assertNotEqual(code, 0, out)

    def test_Makefile_WHEN_SYNTHETIC_is_1_SHOULD_run_without_a_vocabulary_and_say_so(self):
        self.make('SLIM=' + self.slim())
        code, out = self.make('SYNTHETIC=1', target='vocab')
        self.assertEqual(code, 0, out)
        self.assertIn('synthetic', out.lower())
        dry = self.make('SYNTHETIC=1', '-n', target='parse-split')[1]
        self.assertIn('parse_split.py', dry)
        self.assertNotIn('--concept', dry)

    def test_Makefile_WHEN_CONCEPT_CSV_is_given_SHOULD_make_the_extract_and_the_map(self):
        code, out = self.make('CONCEPT_CSV=' + self.concept_csv())
        self.assertEqual(code, 0, out)
        self.assertEqual(self.read('data/concept_slim.tsv'), '1\tCondition\tSNOMED\tS\t111\t\n2\tMeasurement\tLOINC\tS\t222-2\t\n')
        self.assertIn('\tMeasurement\tLOINC\t', self.read(CONCEPT))

    def test_Makefile_WHEN_the_extract_was_made_SHOULD_use_it_without_CONCEPT_CSV(self):
        self.make('CONCEPT_CSV=' + self.concept_csv())
        os.remove(self.path(CONCEPT))
        code, out = self.make()
        self.assertEqual(code, 0, out)
        self.assertIn('\tMeasurement\tLOINC\t', self.read(CONCEPT))

    def test_Makefile_WHEN_CONCEPT_CSV_changes_SHOULD_rebuild_the_map(self):
        self.make('CONCEPT_CSV=' + self.concept_csv())
        changed = [r[:2] + ['Observation'] + r[3:] for r in ROWS]
        code, out = self.make('CONCEPT_CSV=' + self.concept_csv('NEW.csv', rows=changed))
        self.assertEqual(code, 0, out)
        self.assertIn('\tObservation\tLOINC\t', self.read(CONCEPT))

    def test_Makefile_WHEN_CONCEPT_CSV_is_missing_SHOULD_stop(self):
        code, out = self.make('CONCEPT_CSV=/no/such/CONCEPT.csv')
        self.assertNotEqual(code, 0, out)
        self.assertIn('/no/such/CONCEPT.csv', out)

    def test_Makefile_WHEN_CONCEPT_CSV_has_other_columns_SHOULD_stop_and_leave_no_extract(self):
        code, out = self.make('CONCEPT_CSV=' + self.concept_csv(columns=['x'] * 10))
        self.assertNotEqual(code, 0, out)
        self.assertFalse(os.path.exists(self.path('data/concept_slim.tsv')))

    def test_Makefile_WHEN_a_vocabulary_is_absent_from_CONCEPT_CSV_SHOULD_warn(self):
        out = self.make('CONCEPT_CSV=' + self.concept_csv())[1]
        self.assertIn('no CVX', out)
        self.assertNotIn('no SNOMED', out)


class MakefileDocumentsTest(MakefileCase):
    """Where the documents come from. A local archive stands in for the GitHub release."""
    def setUp(self):
        super().setUp()
        shutil.rmtree(self.path('data/raw_p1_s42'))
        self.write('scripts/run_synthea.sh', '#!/bin/sh\necho "$@" > synthea_args\nmkdir -p output/ccda\n')

    def archive(self):
        src = os.path.join(self.dir, 'pack', 'raw_p1_s42')
        os.makedirs(src)
        self.write('pack/raw_p1_s42/doc.xml', XML)
        out = self.path('raw.tar.xz')
        subprocess.run(['tar', '-cJf', out, '-C', self.path('pack'), 'raw_p1_s42'], check=True)
        with open(out, 'rb') as f:
            return 'file://' + out, hashlib.sha256(f.read()).hexdigest()

    def test_Makefile_WHEN_a_document_archive_is_set_SHOULD_use_it_instead_of_Synthea(self):
        url, sha = self.archive()
        code, out = self.make('SYNTHETIC=1', 'DOCS_URL=' + url, 'DOCS_SHA256=' + sha, target='data/raw_p1_s42')
        self.assertEqual(code, 0, out)
        self.assertEqual(self.read('data/raw_p1_s42/doc.xml'), XML)
        self.assertFalse(os.path.exists(self.path('synthea_args')))

    def test_Makefile_WHEN_the_archive_checksum_differs_SHOULD_stop_and_leave_no_documents(self):
        url, _ = self.archive()
        code, out = self.make('SYNTHETIC=1', 'DOCS_URL=' + url, 'DOCS_SHA256=' + '0' * 64, target='data/raw_p1_s42')
        self.assertNotEqual(code, 0, out)
        self.assertFalse(os.path.exists(self.path('data/raw_p1_s42')))

    def test_Makefile_WHEN_the_archive_cannot_be_downloaded_SHOULD_stop_and_leave_no_documents(self):
        code, out = self.make('SYNTHETIC=1', 'DOCS_URL=file:///no/such.tar.xz', 'DOCS_SHA256=' + '0' * 64, target='data/raw_p1_s42')
        self.assertNotEqual(code, 0, out)
        self.assertFalse(os.path.exists(self.path('data/raw_p1_s42')))

    def test_Makefile_WHEN_documents_are_generated_SHOULD_pass_a_fixed_date(self):
        code, out = self.make('SYNTHETIC=1', target='data/raw_p1_s42')
        self.assertEqual(code, 0, out)
        self.assertEqual(self.read('synthea_args').split(), ['1', '70-95', '42', '20261214'])

    def dry_run(self, *args):
        env = {**os.environ, 'HOME': self.home}
        r = subprocess.run(['make', '-n', 'variants', 'SYNTHETIC=1', *args], cwd=self.dir, env=env, capture_output=True, text=True)
        return r.stdout + r.stderr

    def test_Makefile_WHEN_run_with_the_letters_settings_SHOULD_use_the_released_documents(self):
        out = self.dry_run('PATIENTS=20', 'PAD=0.5')
        self.assertIn('p20-s42-2026-12-14/raw.tar.xz', out)
        self.assertNotIn('run_synthea.sh', out)

    def test_Makefile_WHEN_settings_differ_from_the_release_SHOULD_generate_documents(self):
        for args in (['PATIENTS=5'], ['PATIENTS=20', 'SEED=7'], ['PATIENTS=20', 'AGES=50-60'], ['PATIENTS=20', 'DOCS_URL=']):
            with self.subTest(args=args):
                self.assertIn('run_synthea.sh', self.dry_run(*args))


class MakefileJavaTest(MakefileCase):
    def test_Makefile_java_WHEN_records_are_left_from_an_earlier_run_SHOULD_convert_them_again(self):
        """The saved records may come from another vocabulary than the one this run uses."""
        os.makedirs(self.path('data/records_raw_p1_s42_n0.25'))
        self.write('data/records_raw_p1_s42_n0.25/original.jsonl', '{}\n')
        code, out = self.make('SLIM=' + self.slim(), '-n', target='java')
        self.assertEqual(code, 0, out)
        self.assertIn('compare_records.py maps', out)
        self.assertIn('compare_records.py convert', out)
        self.assertLess(out.index('compare_records.py convert'), out.index('java_convert.py'))


if __name__ == '__main__':
    unittest.main()
