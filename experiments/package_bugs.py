"""Show each bug in PACKAGE_BUGS.md: a small document, and the records the conversion package makes from it.

It prints what the package does and doesn't judge it, so run it again after a fix to see the difference.

usage: python3 experiments/package_bugs.py [--src data/pkg/original/src] [--bug N]
"""
import argparse, contextlib, os, re, sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path[:0] = [os.path.join(ROOT, 'experiments')]
import staged as sp

SNOMED, URL, UCUM = '2.16.840.1.113883.6.96', 'http://unitsofmeasure.org', '2.16.840.1.113883.6.8'
DOMAINS = {'procedure': 'Procedure', 'measurement': 'Measurement', 'observation': 'Observation', 'device': 'Device', 'drug': 'Drug'}
CODES = {(SNOMED, c): [{'source_concept_id': i, 'target_domain_id': d, 'target_concept_id': i}]
         for i, (c, d) in enumerate(DOMAINS.items(), 101)}
CODES[UCUM, 'mg'] = [{'source_concept_id': 130, 'target_domain_id': 'Unit', 'target_concept_id': 130}]
# the package checks for these three before it converts anything
CODES[SNOMED, '608837004'] = [{'source_concept_id': 1, 'target_domain_id': 'Drug', 'target_concept_id': 1340204}]
VISITS = {('2.16.840.1.113883.6.259', '1026-4'): [{'target_concept_id': '9201'}]}
SETS = {('2.16.840.1.113883.6.238', '2106-3'): [{'target_concept_id': '8527'}]}
CODES[SNOMED, '289908002'] = [{'source_concept_id': 140, 'target_domain_id': 'Observation', 'target_concept_id': 140}]
DONE, ABORTED = '<statusCode code="completed"/>', '<statusCode code="aborted"/>'
DAY, RANGE = '<effectiveTime value="20200102"/>', '<effectiveTime><low value="20200102"/><high value="20200110"/></effectiveTime>'
NOT_DONE = ' negationInd="true"'


def code(c, inside=''):
    return f'<code code="{c}" codeSystem="{SNOMED}">{inside}</code>'


def statement(tag, c, status=DONE, time=DAY, mood='EVN', negated='', rest=''):
    return f'<{tag} moodCode="{mood}"{negated}><id root="1.2" extension="{c}"/>{code(c)}{status}{time}{rest}</{tag}>'


def drug(c, status=DONE, time=RANGE, mood='EVN', negated='', inside='', rest=''):
    return (f'<substanceAdministration moodCode="{mood}"{negated}><id root="1.2" extension="{c}"/>{status}{time}<consumable>'
            f'<manufacturedProduct><manufacturedMaterial>{code(c, inside)}</manufacturedMaterial></manufacturedProduct></consumable>'
            f'{rest}</substanceAdministration>')


def section(template, *entries):
    return (f'<component><section><templateId root="2.16.840.1.113883.10.20.22.2.{template}"/>'
            + ''.join(f'<entry>{e}</entry>' for e in entries) + '</section></component>')


def panel(*entries):
    return f'<organizer moodCode="EVN">{DONE}{DAY}' + ''.join(f'<component>{e}</component>' for e in entries) + '</organizer>'


DISPENSE = (f'<entryRelationship><supply moodCode="EVN"><templateId root="2.16.840.1.113883.10.20.22.4.18"/><id root="1.3"/>{DONE}'
            f'{DAY}<quantity value="30"/><product><manufacturedProduct><manufacturedMaterial>{code("drug")}</manufacturedMaterial>'
            '</manufacturedProduct></product></supply></entryRelationship>')
PATIENT = '<recordTarget><patientRole><id root="1.4"/><patient/></patientRole></recordTarget>'
ADDRESS = '<addr><streetAddressLine>1 Main St</streetAddressLine><city>Denver</city><state>CO</state><postalCode>80202</postalCode></addr>'
NAME = '<assignedPerson><name><given>Ann</given><family>Lee</family></name></assignedPerson>'
ENCOUNTER = (f'<encounter moodCode="EVN"><id root="1.5"/>{RANGE}<performer><assignedEntity><id root="1.6"/>{ADDRESS}{NAME}</assignedEntity>'
             f'</performer><participant><participantRole classCode="SDLOC"><id root="1.7"/>{code("observation")}{ADDRESS}<playingEntity classCode="PLC">'
             '<name>The Clinic</name></playingEntity></participantRole></participant></encounter>')
IN_HOSPITAL = f'<componentOf><encompassingEncounter><id root="1.8"/>{RANGE}</encompassingEncounter></componentOf>'


def device(tag):
    return statement(tag, 'procedure', rest=f'<participant typeCode="DEV"><participantRole><playingDevice>{code("device")}</playingDevice>'
                                            '</participantRole></participant>')


def history(kind):
    return statement('observation', 'observation', time=RANGE, rest=f'<templateId root="2.16.840.1.113883.10.20.{kind}"/>')


PQ = '<value xsi:type="PQ" value="{}" unit="mg"/>'

BUGS = [
    (1, 'a dispense inside a planned prescription', section('1.1', drug('drug', mood='INT', rest=DISPENSE))),
    (2, 'a drug with a code not in the vocabulary, and a translation that is',
     section('1.1', drug('local', inside=code('drug')))),
    (3, 'things marked as not done', section('7.1', statement('procedure', 'procedure', negated=NOT_DONE))
     + section('3.1', panel(statement('observation', 'measurement', negated=NOT_DONE, rest=PQ.format(5))))
     + section('4.1', panel(statement('observation', 'measurement', negated=NOT_DONE, rest=PQ.format(6))))
     + section('1.1', drug('drug', negated=NOT_DONE))),
    (4, 'things abandoned', section('7.1', statement('procedure', 'procedure', ABORTED), statement('procedure', 'measurement', ABORTED),
                                    statement('procedure', 'observation', ABORTED))
     + section('3.1', panel(statement('observation', 'procedure', ABORTED), statement('observation', 'measurement', ABORTED)))
     + section('1.1', drug('drug', ABORTED), drug('device', ABORTED))),
    (4, 'things planned', section('7.1', statement('procedure', 'procedure', mood='INT'), statement('procedure', 'measurement', mood='INT'))
     + section('1.1', drug('drug', mood='INT'), drug('device', mood='INT'))),
    (5, 'a procedure dated 2020, one dated 202003', section('7.1', statement('procedure', 'procedure', time='<effectiveTime value="2020"/>'),
     statement('procedure', 'procedure', time='<effectiveTime value="202003"/>'))),
    (6, 'a result with no time, in a panel that has one', section('3.1', panel(statement('observation', 'measurement', time='')))),
    (7, 'one device in a medication list, from January 2 to 10', section('1', drug('device'))),
    (8, 'the same with the entries-required template', section('1.1', drug('device'))),
    (9, 'an act, from January 2 to 10, whose code is an observation', section('7.1', statement('act', 'observation', time=RANGE))),
    (10, 'a result in mg that is an observation, and one that is a measurement',
     section('3.1', panel(statement('observation', 'observation', rest=PQ.format(5)), statement('observation', 'measurement', rest=PQ.format(5))))),
    (11, 'a vital sign whose code is an observation', section('4.1', panel(statement('observation', 'observation')))),
    (12, 'a result whose code is a procedure', section('3.1', panel(statement('observation', 'procedure')))),
    (13, 'a result with the value "high"', section('3.1', panel(statement('observation', 'measurement', rest=PQ.format('high'))))),
    (14, 'a problem whose code is an observation', section('5.1', '<act moodCode="EVN"><entryRelationship>' + statement(
        'observation', 'local', rest=f'<value xsi:type="CD" code="observation" codeSystem="{SNOMED}"/>') + '</entryRelationship></act>')),
    (15, 'a device in a supply in Medical Equipment', section('23', device('supply'))),
    (16, 'a device in a procedure in Medical Equipment', section('23', device('procedure'))),
    (17, 'social history from January 2 to 10: smoking, tobacco use, culture, home, pregnancy',
     section('17', *(history(k) for k in ('22.4.78', '22.4.85', '22.4.111', '22.4.109', '15.3.8')))),
    (18, 'a planned observation in Plan of Treatment', section('10', statement('observation', 'measurement', mood='INT'))),
    (19, 'an encounter with a performer and a place: do the keys match?', section('22.1', ENCOUNTER)),
    (20, 'the place in that encounter, whose code is an observation', section('22.1', ENCOUNTER)),
    (21, 'two assessment acts on one day, one with results and one without', section('8', statement('act', 'observation'), statement(
        'act', 'observation', time='<effectiveTime value="20200102120000"/>').replace('"1.2"', '"1.9"'))),
    (22, 'a procedure during a hospital stay, where the document has an earlier visit too', section('22.1', ENCOUNTER.replace('202001', '201901'))
     + section('7.1', statement('procedure', 'procedure', time='<effectiveTime value="20200105"/>'))),
    (23, 'a procedure in a document with one encounter, whose performer is named', section('22.1', ENCOUNTER)
     + section('7.1', statement('procedure', 'procedure', time='<effectiveTime value="20200105"/>'))),
    (23, 'the same with no performer named', section('22.1', re.sub('<performer>.*</performer>', '', ENCOUNTER))
     + section('7.1', statement('procedure', 'procedure', time='<effectiveTime value="20200105"/>'))),
]
KEYS = {19: ('visit_occurrence_id', 'provider_id', 'care_site_id'), 21: ('observation_id',), 22: ('visit_occurrence_id',), 23: ('provider_id',)}
ONLY = {19: ('Visit', 'PROVIDER', 'Care_Site'), 20: ('OBSERVATION',), 22: ('Visit', 'PROCEDURE'), 23: ('PROVIDER', 'PROCEDURE')}
SHOWN = ('_concept_id', '_date', '_datetime', 'value_as_number', 'quantity', 'unit_source_value', 'source_value', 'provider_id')
HIDDEN = ('type_concept_id', 'operator_concept_id', 'value_source_value', 'route_', 'modifier', 'verbatim', 'dose_', 'person_id',
          'value_as_concept_id', 'qualifier')


def main(a):
    os.chdir(ROOT)
    with contextlib.redirect_stdout(sys.stderr):
        package = sp.Direct(a.src, (CODES, VISITS, SETS, {'a.xml': 9}, {'a.xml': 7}))
    for n, title, body in BUGS:
        if a.bug and n != a.bug:
            continue
        print(f'\n{n}. {title}')
        header = PATIENT + (IN_HOSPITAL if n == 22 else '')
        text = (f'<ClinicalDocument xmlns="urn:hl7-org:v3" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">{header}<component>'
                f'<structuredBody>{body}</structuredBody></component></ClinicalDocument>')
        with contextlib.redirect_stdout(sys.stderr):
            made = package.convert(text, 'a.xml')
        rows = [(k, r) for k, v in made.items() for r in v or [] if k.startswith(ONLY.get(n, '')) and k not in ('Person', 'Location')]
        for k, r in rows:
            show = {f: str(v) if 'date' in f else sp.plain(v) for f, v in r.items()
                    if (f in KEYS[n] if n in KEYS else any(s in f for s in SHOWN) and not any(h in f for h in HIDDEN))}
            print(f'   {k}: ' + ', '.join(f'{f}={v}' for f, v in show.items()))
        if not rows:
            print('   no record')


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', default=os.path.join('data', 'pkg', 'original', 'src')); ap.add_argument('--bug', type=int)
    main(ap.parse_args())
