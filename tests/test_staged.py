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
CODES[SNOMED, 'visit'] = [{'source_concept_id': 40, 'target_domain_id': 'Visit', 'target_concept_id': 9202}]
CODES[SNOMED, 'visit2'] = [{'source_concept_id': 42, 'target_domain_id': 'Visit', 'target_concept_id': 9203}]
CODES[SNOMED, '289908002'] = [{'source_concept_id': 41, 'target_domain_id': 'Observation', 'target_concept_id': 141}]
# the package checks for these three before it converts anything
CODES[SNOMED, '608837004'] = [{'source_concept_id': 1, 'target_domain_id': 'Drug', 'target_concept_id': 1340204}]
OTHER_MAPS = {('2.16.840.1.113883.6.259', '1026-4'): [{'target_concept_id': '9201'}]}, {('2.16.840.1.113883.6.238', '2106-3'): [{'target_concept_id': '8527'}]}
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


def when(low='', high='', value=''):
    v = f' value="{value}"' if value else ''
    return (f'<effectiveTime{v}>' + (f'<low value="{low}"/>' if low else '') + (f'<high value="{high}"/>' if high else '')
            + '</effectiveTime>')


ADDRESS = '<addr><streetAddressLine>1 Main\nSt</streetAddressLine><city>Denver</city><state>CO</state><postalCode>80202</postalCode></addr>'
NAME = '<assignedPerson><name><given> Ann </given><family>Lee </family></name></assignedPerson>'
SPECIALTY = f'<code code="p" codeSystem="{SNOMED}"/>'
ASSIGNED = ['<id root="a" extension="1"/>' + ADDRESS + NAME + SPECIALTY, '',
            '<id nullFlavor="UNK"/><id root="2.16.840.1.113883.4.6" extension="npi"/><id root="2.16.840.1.113883.4.814" extension="dea"/>'
            '<code code="unmapped" codeSystem="x"/>',
            '<addr><city>' + 'long ' * 20 + '</city></addr><addr><city>second</city><state>second</state></addr>',
            '<assignedPerson><name><family>Only</family></name></assignedPerson>']
ROLES = [f'<participantRole classCode="SDLOC"><id root="place" extension="2"/>{SPECIALTY}{ADDRESS}'
         '<playingEntity classCode="PLC"><name>The Clinic</name></playingEntity></participantRole>',
         '<participantRole classCode="SDLOC"/>',
         f'<participantRole classCode="SDLOC"><id nullFlavor="UNK" root="hidden"/><id root="shown"/><code code="o" codeSystem="{SNOMED}"/>'
         '<playingEntity><name>not a place</name></playingEntity></participantRole>',
         f'<participantRole><id root="who"/><code code="o" codeSystem="{SNOMED}"/>' + ADDRESS.replace('Denver', 'Boulder') + '</participantRole>',
         '<participantRole><code code="unmapped" codeSystem="x"/></participantRole>']
FACILITIES = ['', f'<healthCareFacility><id root="f" extension="3"/>{SPECIALTY}<location><name>Hospital</name>{ADDRESS}</location></healthCareFacility>',
              '<healthCareFacility><code code="unmapped" codeSystem="x"/></healthCareFacility>']


def coded(code, translations=()):
    def one(tag, c, more=''):
        system = f' codeSystem="{SNOMED}"' if c != 'nosystem' else ''
        return f'<{tag} code="{c}"{system}>{more}</{tag}>'
    return one('code', code, ''.join(one('translation', t) if t else '<translation/>' for t in translations)) if code else ''


def encounter(code='', time=None, id=None, mood='EVN', inner='', translations=()):
    return (f'<entry><encounter moodCode="{mood}">{own(next(serial)) if id is None else id}{coded(code, translations)}'
            f'{TIMES[5] if time is None else time}{inner}</encounter></entry>')


def performer(*people, tag='performer'):
    return ''.join(f'<{tag}><assignedEntity>{p}</assignedEntity></{tag}>' for p in people)


def takes_part(*roles):
    return ''.join(f'<participant>{r}</participant>' for r in roles)


def encounters():
    for code in list(DOMAINS) + ['visit', 'unmapped', 'nosystem', '']:
        for t in TIMES:
            yield encounter(code, time=t)
        for i in IDS:
            yield encounter(code, id=i)
        yield encounter(code, mood='INT', inner=performer(ASSIGNED[0]) + takes_part(ROLES[0], ROLES[3]))
        for t in (['visit'], ['visit', 'visit2'], ['unmapped', 'visit'], ['', 'p', 'visit'], ['unmapped'] * 3 + ['visit'], ['unmapped'] * 4 + ['visit']):
            yield encounter(code, translations=t)
        for v in VALUES[:4]:
            yield encounter(code, inner=v)
    for people in [[a] for a in ASSIGNED] + [ASSIGNED, ASSIGNED[::-1]]:
        yield encounter(inner=performer(*people))
        yield encounter(inner=performer(*people) + takes_part(ROLES[2]))
    for roles in [[r] for r in ROLES] + [ROLES, ROLES[::-1], ROLES[1:]]:
        yield encounter(inner=takes_part(*roles))


def plain_entries(tag, mark=''):
    for code in list(DOMAINS) + ['unmapped', '']:
        for t in TIMES:
            yield entry(tag, code, time=mark + t)
        for v in VALUES:
            yield entry(tag, code, value=v, time=mark + TIMES[2])
        for i in IDS:
            yield entry(tag, code, id=i, time=mark + TIMES[2])
        yield entry(tag, code, mood='INT', status=STATUS[2], time=mark + TIMES[3])


def social():
    kinds = ['2.16.840.1.113883.10.20.22.4.111', '2.16.840.1.113883.10.20.22.4.109', '2.16.840.1.113883.10.20.15.3.8',
             '2.16.840.1.113883.10.20.22.4.78', '2.16.840.1.113883.10.20.22.4.85']
    for some in [[k] for k in kinds] + [kinds, [kinds[3], kinds[3]], ['other'], []]:
        yield from plain_entries('observation', ''.join(f'<templateId root="{k}"/>' for k in some))


def immunizations():
    lots = ['', '<lotNumberText>lot 1</lotNumberText>', '<lotNumberText/>']
    for m in medications():
        yield m
    for code, status, lot in itertools.product(['x', 'p', 'd', 'unmapped'], STATUS, lots):
        yield medication(code, status=status, time=TIMES[2], translation=f'<translation code="x" codeSystem="{SNOMED}"/>').replace(
            '</manufacturedMaterial>', lot + '</manufacturedMaterial>')


def device(code, type='DEV', udi=''):
    code = f'<code code="{code}" codeSystem="{SNOMED}"/>' if code else ''
    return (f'<participant typeCode="{type}"><participantRole>{udi}<playingDevice>{code}</playingDevice></participantRole></participant>')


def equipment():
    udi = '<id root="2.16.840.1.113883.3.3719" extension="udi"/>'
    some = [device('d'), device('d', 'PRD'), device('p'), device('') + device('d', udi=udi), device('d', udi=udi) + device('d') + device('d', 'PRD')]
    for tag, d in itertools.product(('procedure', 'supply'), some):
        def one(**k):
            return entry(tag, 'p', device=d, **k)
        for t in TIMES:
            yield one(time=t)
        for mood, status in itertools.product(('EVN', 'INT'), STATUS):
            yield one(mood=mood, status=status)
            yield ('<entry><organizer moodCode="%s">%s%s%s</organizer></entry>' % (mood, status, TIMES[5], one(time='')
                                                                                  .replace('entry>', 'component>')))
        for outer, inner in itertools.product(TIMES, TIMES[:7]):
            yield (f'<entry><organizer moodCode="EVN">{STATUS[0]}{outer}' + one(time=inner).replace('entry>', 'component>')
                   + '</organizer></entry>')


def substances():
    def act(outer, inner, code, udi='', id=None):
        n = next(serial)
        thing = f'<participant><participantRole>{udi}<playingEntity><code code="{code}" codeSystem="{SNOMED}"/></playingEntity></participantRole></participant>'
        return (f'<entry><act>{own(n) if id is None else id}{outer}<entryRelationship><observation>{inner}{thing}</observation>'
                f'</entryRelationship></act></entry>')
    for outer, inner in itertools.product(TIMES, TIMES):
        yield act(outer, inner, 'd')
    for code in list(DOMAINS) + ['unmapped']:
        yield act(TIMES[5], TIMES[2], code, '<id root="2.16.840.1.113883.3.3719" extension="udi"/>')
    for i in IDS:
        yield act('', '', 'd', id=i)


def patient(gender='', race='', ethnicity='', birth='<birthTime value="19500203"/>', address=ADDRESS):
    return (f'<recordTarget><patientRole><id root="p"/>{address}<patient>{gender}{birth}{race}{ethnicity}</patient></patientRole></recordTarget>')


def person_codes(tag):
    """The ways a patient's gender, race or ethnicity can be given."""
    def c(code, name=tag, more='', null=''):
        return f'<{name} code="{code}" codeSystem="{SNOMED}"{null}>{more}</{name}>'
    return ['', c('v'), c('v') + c('w', 'sdtc:' + tag), c('unmapped'), f'<{tag} nullFlavor="OTH"><translation code="w" codeSystem="{SNOMED}"/></{tag}>',
            c('v', null=' nullFlavor="OTH"', more='<translation code="w" codeSystem="%s"/>' % SNOMED),
            c('unmapped', more='<translation code="w" codeSystem="%s"/>' % SNOMED), c('unmapped') + c('p', 'sdtc:' + tag),
            f'<{tag} nullFlavor="UNK"/>' + c('v', 'sdtc:' + tag)]


def encompassing(code='', time='', people='', facility='', id='<id root="ee"/>', translations=()):
    place = f'<location>{facility}</location>' if facility else ''
    return f'<componentOf><encompassingEncounter>{id}{coded(code, translations)}{time}{people}{place}</encompassingEncounter></componentOf>'


def section(templates, body):
    ids = ''.join(f'<templateId root="2.16.840.1.113883.10.20.22.2.{t}"/>' for t in templates.split())
    return f'<component><section>{ids}{body}</section></component>'


def document(*sections, header=patient()):
    return ('<ClinicalDocument xmlns="urn:hl7-org:v3" xmlns:sdtc="urn:hl7-org:sdtc" '
            'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">' + header +
            '<component><structuredBody>' + ''.join(sections) + '</structuredBody></component></ClinicalDocument>')


def make_documents():
    def all_of(make, wrap='{}'):
        return ''.join(wrap.format(x) for x in make())

    def drugs():
        return all_of(medications, '<entry>{}</entry>')

    def everything(only=None):
        """Entries for every section, with times that fall in, outside and across the visits below."""
        few = [t for t in TIMES if t]
        def some(tag, code, **k):
            return ''.join(entry(tag, code, time=t, **k) for t in few)
        each = [section('7', ''.join(some(t, c) for t in ('procedure', 'act') for c in 'pmo') + some('procedure', 'p', device=DEVICES[1])),
                section('3', panel(some('observation', 'm') + some('observation', 'o'))), section('4', panel(some('observation', 'm'))),
                section('5', concern(some('observation', '', value=f'<value xsi:type="CD" code="c" codeSystem="{SNOMED}"/>'))),
                section('1', ''.join(f'<entry>{medication(c, time=t)}</entry>' for c in 'xd' for t in few)),
                section('2', ''.join(f'<entry>{medication(c, time=t)}</entry>' for c in 'xp' for t in few)),
                section('8', some('act', 'o')), section('10', some('observation', 'm')), section('23', some('procedure', 'p', device=device('d')))]
        return each

    one_day, noon = when('20200102', '20200103'), when(value='20200102120000')
    moment, long = when(value='20200102030405'), when('20200102', '20200106')
    visits = {'none': [], 'one': [one_day], 'apart': [one_day, when(value='20200105')], 'moment': [moment, noon],
              'overlapping': [one_day, moment, long], 'twice': [long, long], 'open': [when('20200102'), when(high='20200105'), ''],
              'dates': [when('20200102', '20200102'), when('20200105', '20200106')]}
    docs = {'procedures.xml': document(section('7', all_of(entries)), section('7.1', all_of(entries))),
            'repeats.xml': document(section('7', entry('procedure', 'p', id='<id root="same"/>', time=TIMES[1]) * 3)),
            'devices.xml': document(section('23', all_of(entries)), section('23', all_of(equipment)), section('7 23', all_of(equipment))),
            'results.xml': document(section('3', panel(all_of(entries))), section('3.1', panel(all_of(entries)) + panel('')),
                                    section('3 3.1', panel(all_of(entries)))),
            'mixed.xml': document(section('7 3', all_of(entries) + panel(all_of(entries)))),
            'vitals.xml': document(section('4', panel(all_of(entries))), section('4.1', panel(all_of(entries))),
                                   section('4 4.1 3', panel(all_of(entries)))),
            'drugs.xml': document(section('1', drugs()), section('1.1', drugs()), section('1 1.1', drugs())),
            'problems.xml': document(section('5', concern(all_of(problems))), section('5.1', concern(all_of(problems)) + concern('')),
                                     section('5 5.1', concern(all_of(problems))), section('5 7', all_of(problems) + concern(all_of(problems))),
                                     section('6', concern(all_of(problems)))),
            'drug_repeats.xml': document(section('1', f'<entry>{medication("x", id="")}</entry>' * 3)),
            'loose.xml': document(section('3', all_of(entries))), 'other.xml': document(section('5', panel(all_of(entries)))),
            'empty.xml': document(),
            'encounters.xml': document(section('22', all_of(encounters)), section('22.1', all_of(encounters)), section('22 22.1', all_of(encounters))),
            'plan.xml': document(*(section(t, ''.join(plain_entries('observation'))) for t in ('10', '10.1'))),
            'assessments.xml': document(*(section(t, coded(c) + ''.join(plain_entries('act'))) for t in ('8', '8.1') for c in ('o', 'p', ''))),
            'social.xml': document(section('17', all_of(social))),
            'immunizations.xml': document(*(section(t, all_of(immunizations, '<entry>{}</entry>')) for t in ('2', '2.1'))),
            'substances.xml': document(section('6', all_of(substances)), section('99', all_of(substances)), section('5 7 8', all_of(substances)))}
    for name, times in visits.items():
        body = [section('22', ''.join(encounter('visit', time=t) for t in times))]
        docs[f'visits_{name}.xml'] = document(*body, *everything())
        docs[f'visits_{name}_header.xml'] = document(*body, *everything(), header=patient() + encompassing('visit', long))
    docs['visits_not_visits.xml'] = document(section('22', encounter('p', time=long)), *everything())
    kinds = [person_codes(t) for t in ('administrativeGenderCode', 'raceCode', 'ethnicGroupCode')]
    births = ['', '<birthTime value="19500203040506"/>', '<birthTime nullFlavor="UNK"/>']
    for i in range(len(kinds[0])):
        docs[f'patient_{i}.xml'] = document(header=patient(*(k[(i + j) % len(k)] for j, k in enumerate(kinds)), births[i % 3],
                                                           ['', ADDRESS * 2, '<addr/>' + ADDRESS][i % 3]))
    docs['no_patient.xml'] = document(section('7', entry('procedure', 'p')), header='')
    service = '<documentationOf><serviceEvent>%s</serviceEvent></documentationOf>'
    n = 0
    for person, facility in itertools.product(ASSIGNED, FACILITIES):
        for people in (performer(person, tag='encounterParticipant').replace('<encounterParticipant>', '<encounterParticipant typeCode="ATND">'),
                       performer(person, tag='encounterParticipant'), performer(person, tag='responsibleParty'),
                       performer(person, ASSIGNED[0], tag='encounterParticipant').replace('<encounterParticipant>', '<encounterParticipant typeCode="ATND">')):
            header = patient() + encompassing(['visit', 'unmapped', 'p', ''][n % 4], TIMES[n % len(TIMES)], people, facility,
                                              translations=['visit'] if n % 5 == 0 else ())
            docs[f'header_{n}.xml'] = document(section('7', entry('procedure', 'p', time=TIMES[1])), header=header)
            n += 1
    for i, person in enumerate(ASSIGNED):
        prf = performer(person).replace('<performer>', '<performer typeCode="PRF">')
        docs[f'service_{i}.xml'] = document(section('7', entry('procedure', 'p')), header=patient() + service % (prf + performer(ASSIGNED[0])))
    return docs


@unittest.skipUnless(sp and os.path.isdir(SRC), 'needs duckdb, pandas and data/pkg/domain-first')
class SameRecords(unittest.TestCase):
    # Two of the package's paths match nothing in a valid document: one asks for a statusCode inside a statusCode,
    # and one looks for a device's code at the top of the document.
    NEVER = {'Medication_medication_dispense', 'Device_supply'}

    @classmethod
    def setUpClass(cls):
        cls.docs = make_documents()
        cls.names = list(cls.docs)
        cls.patients, cls.partners = {n: 9 + i for i, n in enumerate(cls.names)}, {n: 7 for n in cls.names}
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            cls.direct = sp.Direct(SRC, (CODES, *OTHER_MAPS, cls.patients, cls.partners))
            cls.expected = Counter((n, sp.key(r)) for n, t in cls.docs.items()
                                   for rows in cls.direct.convert(t, n).values() for r in rows or [])

    def staged(self, docs):
        s = sp.Staged(':memory:', self.direct.to_datetime)
        with contextlib.redirect_stdout(io.StringIO()):
            s.fill([sp.parse(t) for t in docs.values()], list(docs), self.patients, self.partners)
        s.vocabulary(CODES)
        s.sql('to_omop.sql')
        return s

    def test_every_configuration_was_tested(self):
        used = {dict((k, v) for k, _, v in r)['cfg_name'] for _, r in self.expected}
        self.assertEqual(used, {c[:50] for c in set(self.direct.configs) - self.NEVER})

    def test_same_records(self):
        got = Counter((self.names[i], sp.key(r)) for i, r in self.staged(self.docs).records())
        missing, extra = self.expected - got, got - self.expected
        detail = [(m[0], sorted(set(m[1]) - set(x[1])), sorted(set(x[1]) - set(m[1]))) for m, x in zip(sorted(missing), sorted(extra))]
        self.assertTrue(not missing and not extra, f'{sum(missing.values())} missing, {sum(extra.values())} extra of '
                                           f'{sum(self.expected.values())}; first: {detail[:2] or [sorted(missing)[:1], sorted(extra)[:1]]}')

    def test_visits_are_linked_and_left_alone(self):
        """The comparison means little for visits unless records get one, lose none, and some find too many."""
        def linked(name):
            rows = [dict((k, v) for k, _, v in r) for n, r in self.expected if n == name]
            return {r.get('visit_occurrence_id') for r in rows if 'visit_occurrence_id' in r and r['cfg_name'] != 'Visit'}, len(rows)
        self.assertEqual(len(linked('visits_one.xml')[0]), 1)
        self.assertEqual(len(linked('visits_apart.xml')[0]), 2)
        self.assertEqual(len(linked('visits_none.xml')[0]), 0)
        self.assertGreater(len(linked('visits_overlapping.xml')[0]), 0)

    def test_entries_point_to_their_panel(self):
        two = panel(entry('observation', 'm') + entry('procedure', 'p')) + panel(entry('observation', 'o'))
        s = self.staged({self.names[0]: document(section('3', two), section('7', entry('procedure', 'p')),
                                                 section('4', panel(entry('observation', 'm') + entry('procedure', 'p'))),
                                                 section('5', concern(entry('observation', 'c') + entry('procedure', 'c'))), header='')})
        rows = s.db.execute('SELECT event_id, parent_event_id, statement FROM staging_event ORDER BY event_id').fetchall()
        self.assertEqual(rows, [(1, None, 'organizer'), (2, 1, 'observation'), (3, 1, 'procedure'), (4, None, 'organizer'),
                                (5, 4, 'observation'), (6, None, 'procedure'), (7, None, 'organizer'), (8, 7, 'observation'),
                                (9, None, 'act'), (10, 9, 'observation')])


if __name__ == '__main__':
    unittest.main()
