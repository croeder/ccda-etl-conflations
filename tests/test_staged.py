"""The staged pipeline must give the package's records on entries Synthea never makes:
other statements, moods and statuses, time ranges, values, units, devices, and missing or odd parts.

Needs duckdb, pandas and the package in data/pkg/domain-first (`make records` puts it there); skipped without them.

run: .venv/bin/python -m unittest discover -s tests -v
"""
import contextlib, io, itertools, os, sys, unittest
from collections import Counter

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
SRC = os.path.join(ROOT, 'data', 'pkg', 'domain-first', 'src')
sys.path.insert(0, os.path.join(ROOT, 'experiments'))
try:
    import duckdb, pandas  # noqa: F401
    import staged as sp
except ImportError:
    sp = None

SNOMED, UCUM = '2.16.840.1.113883.6.96', '2.16.840.1.113883.6.8'
DOMAINS = {'p': 'Procedure', 'm': 'Measurement', 'o': 'Observation', 'd': 'Device', 'c': 'Condition', 'x': 'Drug'}
CODES = {(SNOMED, k): [{'source_concept_id': i, 'target_domain_id': d, 'target_concept_id': 100 + i}]
         for i, (k, d) in enumerate(DOMAINS.items(), 1)}
CODES[SNOMED, 'v'] = [{'source_concept_id': 20, 'target_domain_id': 'Meas Value', 'target_concept_id': 120}]
CODES[SNOMED, 'w'] = [{'source_concept_id': 21, 'target_domain_id': 'Meas Value', 'target_concept_id': 121}]
CODES['http://unitsofmeasure.org', 'mg'] = [{'source_concept_id': 31, 'target_domain_id': 'Unit', 'target_concept_id': 131}]
CODES[UCUM, 'mg'] = [{'source_concept_id': 30, 'target_domain_id': 'Unit', 'target_concept_id': 130}]

TIMES = ['', '<effectiveTime value="20200102030405"/>', '<effectiveTime value="20200102"/>',
         '<effectiveTime value="20200102030405-0700"/>', '<effectiveTime value="not a date"/>',
         '<effectiveTime><low value="20200102"/><high value="20200105"/></effectiveTime>',
         '<effectiveTime><high value="20200105"/></effectiveTime>',
         '<effectiveTime><low value="20200102"/><high nullFlavor="UNK"/></effectiveTime>',
         '<effectiveTime value="20200103"><low value="20200102"/><high value="20200105101112"/></effectiveTime>',
         '<effectiveTime><low nullFlavor="UNK" value="20200101"/><high nullFlavor="UNK" value="20200109"/></effectiveTime>'
         '<effectiveTime><low value="2020-01-02"/><high value="2020-01-05"/></effectiveTime>',
         '<effectiveTime nullFlavor="UNK" value="20200104"/><effectiveTime value="20200106"/>',
         '<effectiveTime><low value="20200102101112"/></effectiveTime>',
         '<effectiveTime><high nullFlavor="UNK" value="20200109"/></effectiveTime>',
         '<effectiveTime><low nullFlavor="UNK" value="20200101"/><low value="20200102101112"/></effectiveTime>',
         '<effectiveTime><low nullFlavor="UNK" value="20200101"/></effectiveTime>',
         '<effectiveTime><low nullFlavor="UNK"/><high value="20200105"/></effectiveTime><effectiveTime value="20200107"/>']
VALUES = ['', '<value xsi:type="PQ" value="5" unit="mg"/>', '<value xsi:type="PQ" value="5.25" unit="unknown"/>',
          f'<value xsi:type="CD" code="v" codeSystem="{SNOMED}"/>', f'<value xsi:type="CE" code="w" codeSystem="{SNOMED}"/>',
          f'<value xsi:type="CD" code="v" codeSystem="{SNOMED}"/><value xsi:type="CE" code="w" codeSystem="{SNOMED}"/>',
          f'<value xsi:type="CO" code="v" codeSystem="{SNOMED}"/>', '<value xsi:type="CD" code="nowhere" codeSystem="x"/>', '<value xsi:type="ST">some\ntext</value>',
          '<value xsi:type="ST">' + 'long ' * 20 + '</value>', '<value xsi:type="INT" value="3"/>',
          '<value xsi:type="INT" value="3"/><value xsi:type="PQ" value="4" unit="mg"/>']
IDS = [None, '', '<id nullFlavor="UNK"/><id root="second"/>', '<id root="' + 'x' * 60 + '"/>']
STATUS = ['<statusCode code="completed"/>', '<statusCode code="active"/>', '<statusCode code="aborted"/>', '']
DEVICES = ['', f'<participant><participantRole><id root="2.16.840.1.113883.3.3719" extension="udi"/><playingDevice>'
               f'<code code="d" codeSystem="{SNOMED}"/></playingDevice></participantRole></participant>',
           f'<participant><participantRole><playingDevice><code code="p" codeSystem="{SNOMED}"/></playingDevice>'
           '</participantRole></participant>']


serial = itertools.count(1)


def entry(tag, code, mood='EVN', status=STATUS[0], time=None, value='', id=None, device='', negated=''):
    # The package drops repeated rows, so entries that differ only in what is being tested would hide each other.
    # Every entry therefore gets its own id, or its own time when the id is what is being tested.
    n = next(serial)
    if id is None:
        id = f'<id root="r" extension="{n}"/>'
    if time is None:
        time = f'<effectiveTime value="{2000 + n // 86400:04d}0102{n // 3600 % 24:02d}{n // 60 % 60:02d}{n % 60:02d}"/>'
    system = f' codeSystem="{SNOMED}"' if code != 'nosystem' else ''
    code = f'<code code="{code}"{system}/>' if code else ''
    return (f'<entry><{tag} classCode="X" moodCode="{mood}"{negated}>{id}{code}{status}{time}{value}{device}</{tag}></entry>')


def own(n):
    return f'<id root="r" extension="{n}"/>'


def medication(code, tag='substanceAdministration', mood='EVN', status=STATUS[0], time=None, id=None, amount='', udi='',
               translation='', inner='', negated='', system=SNOMED):
    n = next(serial)
    time = TIMES[5] if time is None else time
    system = f' codeSystem="{system}"' if code != 'nosystem' else ''
    code = f'<code code="{code}"{system}>{translation}</code>' if code else ''
    wrapper = 'product' if tag == 'supply' else 'consumable'
    inner = f'<entryRelationship>{inner}</entryRelationship>' if inner else ''
    return (f'<{tag} moodCode="{mood}"{negated}>{own(n) if id is None else id}{status}{time}{amount}<{wrapper}><manufacturedProduct>{udi}'
            f'<manufacturedMaterial>{code}</manufacturedMaterial></manufacturedProduct></{wrapper}>{inner}</{tag}>')


def medications():
    udi = '<id root="other"/><id root="2.16.840.1.113883.3.3719" extension="udi"/>'
    amounts = ['', f'<routeCode code="v" codeSystem="{SNOMED}"/><doseQuantity value="2" unit="mg"/>', '<routeCode code="v"/>',
               '<routeCode code="unmapped" codeSystem="x"/><doseQuantity value="0.5"/>', '<quantity value="30"/>',
               '<doseQuantity unit="' + 'long ' * 20 + '"/><quantity value="30.0"/>', '<routeCode nullFlavor="UNK"/>']
    translations = ['', f'<translation code="p" codeSystem="{SNOMED}"/><translation codeSystem="second"/>', '<translation code="x"/>',
                    '<translation codeSystem="' + 'y' * 60 + '"/>']

    def each(code, **k):
        for t in TIMES:
            yield medication(code, time=t, **k)
        for i in IDS:
            yield medication(code, id=i, **k)
        for mood, s in itertools.product(('EVN', 'INT', 'RQO'), STATUS):
            yield medication(code, mood=mood, status=s, **k)
        for a in amounts:
            yield medication(code, amount=a, **k)
        for t in translations:
            yield medication(code, translation=t, **k)
        yield medication(code, udi=udi, **k)
        yield medication(code, negated=' negationInd="true"', **k)
    for code in list(DOMAINS) + ['unmapped', 'nosystem', '']:
        for m in each(code):
            yield m
        for tag in ('substanceAdministration', 'supply'):
            for m in each(code, tag=tag):
                yield medication('x', inner=m)
            for outer, inner in itertools.product(TIMES, TIMES) if code == 'd' else ():
                yield medication('d', time=outer, inner=medication(code, tag=tag, time=inner))
            for i in IDS:
                yield medication('p', id=i, inner=medication(code, tag=tag))
    # a dispense as C-CDA defines it
    yield medication('p', inner=medication('x', tag='supply', status='<templateId root="2.16.840.1.113883.10.20.22.4.18"/>' + STATUS[0]))


def entries():
    tags, codes = ('procedure', 'act', 'observation'), list(DOMAINS) + ['unmapped', 'nosystem', '']
    for tag, code in itertools.product(tags, codes):
        for t in TIMES:
            yield entry(tag, code, time=t)
        for v in VALUES:
            yield entry(tag, code, value=v)
        for i in IDS:
            yield entry(tag, code, id=i)
        for mood, s in itertools.product(('EVN', 'INT'), STATUS):
            yield entry(tag, code, mood=mood, status=s)
        for d, t in itertools.product(DEVICES, TIMES):
            yield entry(tag, code, device=d, time=t)
        yield entry(tag, code, negated=' negationInd="true"')


def panel(body):
    """The same entries inside one panel, whose own code, status and time must not reach them."""
    body = body.replace('<entry>', '<component>').replace('</entry>', '</component>')
    return (f'<entry><organizer classCode="BATTERY" moodCode="EVN"><id root="panel"/><code code="m" codeSystem="{SNOMED}"/>'
            f'<statusCode code="completed"/>{TIMES[1]}{body}</organizer></entry>')


def problems():
    def value(code, more=''):
        system = f' codeSystem="{SNOMED}"' if code != 'nosystem' else ''
        return f'<value xsi:type="CD" code="{code}"{system}/>{more}'
    for code in list(DOMAINS) + ['unmapped', 'nosystem']:
        for t in TIMES:
            yield entry('observation', 'm', value=value(code), time=t)
        for i in IDS:
            yield entry('observation', 'c', value=value(code), id=i)
        for mood, s in itertools.product(('EVN', 'INT'), STATUS):
            yield entry('observation', '', value=value(code), mood=mood, status=s)
        yield entry('observation', 'c', value=value(code), negated=' negationInd="true"')
        yield entry('observation', 'c', value=f'<value xsi:type="ST">text</value>' + value(code))
        yield entry('observation', 'c', value=value(code, value('c')))
        yield entry('procedure', 'c', value=value(code))
    yield entry('observation', 'c')


def concern(body):
    """The same entries as problems in one concern, whose own code, status and time must not reach them."""
    body = body.replace('<entry>', '<entryRelationship>').replace('</entry>', '</entryRelationship>')
    return (f'<entry><act classCode="ACT" moodCode="EVN"><id root="concern"/><code code="c" codeSystem="{SNOMED}"/>'
            f'<statusCode code="active"/>{TIMES[1]}{body}</act></entry>')


def section(templates, body):
    ids = ''.join(f'<templateId root="2.16.840.1.113883.10.20.22.2.{t}"/>' for t in templates.split())
    return f'<component><section>{ids}{body}</section></component>'


def document(*sections):
    return ('<ClinicalDocument xmlns="urn:hl7-org:v3" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            '<component><structuredBody>' + ''.join(sections) + '</structuredBody></component></ClinicalDocument>')


@unittest.skipUnless(sp and os.path.isdir(SRC), 'needs duckdb, pandas and data/pkg/domain-first')
class SameRecords(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        def body():
            return ''.join(entries())
        def sick():
            return ''.join(problems())

        def drugs():
            return ''.join(f'<entry>{m}</entry>' for m in medications())
        cls.docs = {'both.xml': document(section('7', body()), section('7.1', body())),
                    'repeats.xml': document(section('7', entry('procedure', 'p', id='<id root="same"/>', time=TIMES[1]) * 3)),
                    'devices.xml': document(section('23', body())), 'results.xml': document(section('3', panel(body())), section('3.1', panel(body()) + panel('')), section('3 3.1', panel(body()))),
                    'mixed.xml': document(section('7 3', body() + panel(body()))),
                    'drugs.xml': document(section('1', drugs()), section('1.1', drugs()), section('1 1.1', drugs())),
                    'problems.xml': document(section('5', concern(sick())), section('5.1', concern(sick()) + concern('')),
                                             section('5 5.1', concern(sick())), section('5 7', sick() + concern(sick())),
                                             section('6', concern(sick()))),
                    'drug_repeats.xml': document(section('1', f'<entry>{medication("x", id="")}</entry>' * 3)),
                    'loose.xml': document(section('3', body())), 'other.xml': document(section('5', panel(body()))),
                    'vitals.xml': document(section('4', panel(body())), section('4.1', panel(body())), section('4 4.1 3', panel(body()))),
                    'empty.xml': document()}
        names = list(cls.docs)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            cls.direct = sp.Direct(SRC, (CODES, CODES, CODES, {n: 9 + i for i, n in enumerate(names)}, {n: 7 for n in names}))

    def both(self, context):
        names, trees = list(self.docs), [sp.parse(t) for t in self.docs.values()]
        contexts = [dict(context, person_id=[9 + i]) for i in range(len(names))]
        with contextlib.redirect_stdout(io.StringIO()):
            direct = Counter((i, sp.key(r)) for i, (t, n, c) in enumerate(zip(trees, names, contexts))
                             for rows in self.direct.convert(t, n, c).values() for r in rows)
            staged = sp.Staged(':memory:', self.direct.to_datetime)
            staged.fill(trees, contexts, names, self.direct.partner)
        staged.vocabulary(CODES)
        staged.sql('to_omop.sql')
        return direct, Counter((i, sp.key(r)) for i, r in staged.records())

    def check(self, context):
        direct, staged = self.both(context)
        configs = {dict((k, v) for k, _, v in r)['cfg_name'] for _, r in direct}
        # The package's path for a dispense asks for a statusCode inside a statusCode, so it matches nothing.
        self.assertEqual(configs, {c[:50] for c in self.direct.configs} - {'Medication_medication_dispense'}, 'some configuration made no record, so it was not tested')
        missing, extra = direct - staged, staged - direct
        detail = [(sorted(set(m[1]) - set(x[1])), sorted(set(x[1]) - set(m[1]))) for m, x in zip(sorted(missing), sorted(extra))]
        self.assertFalse(missing or extra, f'{sum(missing.values())} missing, {sum(extra.values())} extra of '
                                           f'{sum(direct.values())}; first: {detail[:2]}')

    def test_one_provider_and_visit(self):
        self.check({'provider_id': [5], 'visit_occurrence_id': [6]})

    def test_several_providers_and_visits(self):
        self.check({'provider_id': [5, 6], 'visit_occurrence_id': [6, 7]})

    def test_no_provider_or_visit(self):
        self.check({})

    def test_entries_point_to_their_panel(self):
        staged = sp.Staged(':memory:', self.direct.to_datetime)
        two = panel(entry('observation', 'm') + entry('procedure', 'p')) + panel(entry('observation', 'o'))
        staged.fill([sp.parse(document(section('3', two), section('7', entry('procedure', 'p')),
                                      section('4', panel(entry('observation', 'm') + entry('procedure', 'p'))),
                                      section('5', concern(entry('observation', 'c') + entry('procedure', 'c')))))], [{'person_id': [9]}], ['a.xml'],
                    self.direct.partner)
        rows = staged.db.execute('SELECT event_id, parent_event_id, statement FROM staging_event ORDER BY event_id').fetchall()
        self.assertEqual(rows, [(1, None, 'organizer'), (2, 1, 'observation'), (3, 1, 'procedure'), (4, None, 'organizer'),
                                (5, 4, 'observation'), (6, None, 'procedure'), (7, None, 'organizer'), (8, 7, 'observation'),
                                (9, None, 'act'), (10, 9, 'observation')])


if __name__ == '__main__':
    unittest.main()
