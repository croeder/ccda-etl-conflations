"""Show each bug in PACKAGE_BUGS.md: a small document, and the records the conversion package makes from it.

It prints what the package does and doesn't judge it, so run it again after a fix to see the difference.

usage: python3 experiments/package_bugs.py [--src data/pkg/original/src] [--bug N]
"""
import argparse, contextlib, os, sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path[:0] = [os.path.join(ROOT, 'experiments')]
import staged as sp

SNOMED, URL, UCUM = '2.16.840.1.113883.6.96', 'http://unitsofmeasure.org', '2.16.840.1.113883.6.8'
DOMAINS = {'procedure': 'Procedure', 'measurement': 'Measurement', 'observation': 'Observation', 'device': 'Device', 'drug': 'Drug'}
CODES = {(SNOMED, c): [{'source_concept_id': i, 'target_domain_id': d, 'target_concept_id': i}]
         for i, (c, d) in enumerate(DOMAINS.items(), 101)}
CODES[UCUM, 'mg'] = [{'source_concept_id': 130, 'target_domain_id': 'Unit', 'target_concept_id': 130}]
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
]
SHOWN = ('_concept_id', '_date', '_datetime', 'value_as_number', 'quantity', 'unit_source_value', 'source_value', 'provider_id')
HIDDEN = ('type_concept_id', 'operator_concept_id', 'value_source_value', 'route_', 'modifier', 'verbatim', 'dose_', 'person_id',
          'value_as_concept_id', 'qualifier')


def main(a):
    os.chdir(ROOT)
    with contextlib.redirect_stdout(sys.stderr):
        package = sp.Direct(a.src, (CODES, CODES, CODES, {'a.xml': 9}, {'a.xml': 7}))
    for n, title, body in BUGS:
        if a.bug and n != a.bug:
            continue
        print(f'\n{n}. {title}')
        text = ('<ClinicalDocument xmlns="urn:hl7-org:v3" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><component>'
                f'<structuredBody>{body}</structuredBody></component></ClinicalDocument>')
        with contextlib.redirect_stdout(sys.stderr):
            made = package.convert(sp.parse(text), 'a.xml', {'person_id': [9], 'provider_id': [5]})
        rows = [(k, r) for k, v in made.items() for r in v]
        for k, r in rows:
            show = {f: str(v) if 'date' in f else sp.plain(v) for f, v in r.items()
                    if any(s in f for s in SHOWN) and not any(h in f for h in HIDDEN)}
            print(f'   {k}: ' + ', '.join(f'{f}={v}' for f, v in show.items()))
        if not rows:
            print('   no record')


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', default=os.path.join('data', 'pkg', 'original', 'src')); ap.add_argument('--bug', type=int)
    main(ap.parse_args())
