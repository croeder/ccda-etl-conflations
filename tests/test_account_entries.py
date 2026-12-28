"""Unit tests for experiments/account_entries.py, with a small stand-in for the conversion package.

run: .venv/bin/python -m unittest discover -s tests -v
"""
import os, sys, types, unittest

from lxml import etree

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'experiments'))
import account_entries as ae

DOC = """<ClinicalDocument xmlns="urn:hl7-org:v3"><component><section><title>S</title>
<entry><procedure><code code="kept" codeSystem="x"/><entryRelationship><observation/></entryRelationship></procedure></entry>
<entry><procedure><code code="kept" codeSystem="x"/></procedure></entry>
<entry><procedure><code code="homeless" codeSystem="x"/></procedure></entry>
<entry><procedure><code code="unmapped" codeSystem="x"/></procedure></entry>
<entry><organizer><component><procedure><code code="other" codeSystem="x"/></procedure></component></organizer></entry>
<entry><act><code code="ignored" codeSystem="x"/></act></entry>
</section></component></ClinicalDocument>"""
DOMAIN = {'kept': 'Procedure', 'other': 'Measurement', 'homeless': 'Device', 'unmapped': 0}


def package():
    """Two configurations read every procedure, one for each domain; equal rows are dropped."""
    p = types.SimpleNamespace()
    p.sort_output_and_omit_dict = lambda row, *a: {'code': row['code']}

    def single(element, path, config, details, *a):
        code = element.find(ae.V3 + 'code').get('code')
        row = p.sort_output_and_omit_dict({'code': code, 'domain_id': DOMAIN[code]})
        return row if DOMAIN[code] == details['root']['expected_domain_id'] else None

    def distinct(rows):
        return [r for i, r in enumerate(rows) if r not in rows[:i]]
    p.parse_config_for_single_root, p.make_distinct = single, distinct
    return p


class Account(unittest.TestCase):
    def setUp(self):
        p = package()
        self.w = ae.Watcher(p)
        root = etree.fromstring(DOC)
        self.rows = 0
        for domain in ('Procedure', 'Measurement'):
            rows = [p.parse_config_for_single_root(e, '', domain, {'root': {'expected_domain_id': domain}})
                    for e in root.iter(ae.V3 + 'procedure')]
            self.rows += len(p.make_distinct([r for r in rows if r is not None]))
        self.entries = list(ae.account(self.w))

    def test_one_outcome_for_every_entry(self):
        self.assertEqual([e['outcome'] for e in self.entries],
                         ['kept', 'detail', 'duplicate', 'no home', 'no domain', 'wrapper', 'kept', 'not read'])

    def test_rows_add_up(self):
        self.assertEqual(sum(e['rows'] for e in self.entries), self.rows)

    def test_a_kept_entry_can_have_rejections(self):
        self.assertEqual((self.entries[0]['read_by'], self.entries[0]['rejections']), (2, 1))

    def test_the_domain_found_is_reported(self):
        self.assertEqual([e['domain'] for e in self.entries if e['outcome'] in ('no home', 'no domain')], ['Device', ''])


if __name__ == '__main__':
    unittest.main()
