"""C-CDA to staging: the format-specific parser the paper calls an adapter.

It reads the same places in the document as the conversion package's configurations, and turns
dates into dates with the package's own function, so a difference in the output comes from the
design and not from the extraction. It looks up no vocabulary.

Every entry is read once and kept, whatever its mood, status or code, because which of those
matter depends on the OMOP table, and that isn't known until the code is mapped. An entry that
holds others (a panel, a concern, a medication with its supplies) is staged as an event of its
own, and the ones inside point to it.
"""
from lxml import etree

NS = {'hl7': 'urn:hl7-org:v3', 'sdtc': 'urn:hl7-org:sdtc'}
V3, SDTC, TYPE = '{urn:hl7-org:v3}', '{urn:hl7-org:sdtc}', '{http://www.w3.org/2001/XMLSchema-instance}type'
SECTION, UDI = '2.16.840.1.113883.10.20.22.2.', '2.16.840.1.113883.3.3719'


def tags(*names):
    return {V3 + n for n in names}


def templates(*ends):
    return {SECTION + e for e in ends}


# sections of plain entries: their templates, and the statements read
ENTRIES = {
    'procedures': (templates('7', '7.1'), tags('procedure', 'act', 'observation')),
    'devices': (templates('23'), tags('procedure', 'supply')),
    'plan': (templates('10', '10.1'), tags('observation')),
    'assessments': (templates('8', '8.1'), tags('act')),
    'social': (templates('17'), tags('observation')),
    'encounters': (templates('22', '22.1'), tags('encounter')),
    'immunizations': (templates('2', '2.1'), tags('substanceAdministration')),
}
# sections of groups: their templates, the group, what wraps its members, and the members read
GROUPS = {
    'results': (templates('3', '3.1'), 'organizer', 'component', tags('procedure', 'observation')),
    'vital_signs': (templates('4', '4.1'), 'organizer', 'component', tags('observation')),
    'problems': (templates('5', '5.1'), 'act', 'entryRelationship', tags('observation')),
    'devices': (templates('23'), 'organizer', 'component', tags('procedure', 'supply')),
    'medications': (templates('1', '1.1'), 'substanceAdministration', 'entryRelationship', tags('substanceAdministration', 'supply')),
}
EVENT_TYPES = {'procedures': 'procedure', 'devices': 'device', 'plan': 'plan', 'assessments': 'assessment', 'social': 'social history',
               'encounters': 'encounter', 'immunizations': 'immunization', 'results': 'result', 'vital_signs': 'vital sign',
               'problems': 'problem', 'medications': 'medication', 'substances': 'substance', 'header': 'encounter', 'patient': 'patient'}


def path(expression):
    return etree.XPath(expression, namespaces=NS)


SECTIONS = path('./hl7:component/hl7:structuredBody/hl7:component/hl7:section')
DEVICES = path('hl7:participant/hl7:participantRole/hl7:playingDevice')
SUBSTANCES = path('hl7:entry/hl7:act/hl7:entryRelationship/hl7:observation/hl7:participant/hl7:participantRole/hl7:playingEntity')
DEVICE_CODE = path('hl7:participant/hl7:participantRole/hl7:playingDevice/hl7:code')
DEVICE_ID = path(f'hl7:participant/hl7:participantRole/hl7:id[@root="{UDI}"]')
OWN_DEVICE_ID = path(f'hl7:id[@root="{UDI}"]')
PRODUCT = path('(hl7:consumable | hl7:product)/hl7:manufacturedProduct')
MATERIAL_CODE = path('hl7:manufacturedMaterial/hl7:code')
LOT = path('hl7:manufacturedMaterial/hl7:lotNumberText')
KNOWN_ID, KNOWN = path('hl7:id[not(@nullFlavor="UNK")]'), '[not(@nullFlavor="UNK")]'
ADDRESS = ('hl7:streetAddressLine', 'hl7:city', 'hl7:state', 'hl7:postalCode')

ENCOMPASSING = path('./hl7:componentOf/hl7:encompassingEncounter')
FACILITIES = path('hl7:location/hl7:healthCareFacility')
ROLES = path('hl7:participant/hl7:participantRole')
PATIENTS = path('./hl7:recordTarget/hl7:patientRole')
# whose name and address a provider row comes from, by where the document gives it
PROVIDERS = {'attending': path('hl7:encounterParticipant[@typeCode="ATND"]/hl7:assignedEntity'),
             'responsible': path('hl7:responsibleParty/hl7:assignedEntity'), 'performer': path('hl7:performer/hl7:assignedEntity')}
SERVICE_PERFORMERS = path('./hl7:documentationOf/hl7:serviceEvent/hl7:performer[@typeCode="PRF"]/hl7:assignedEntity')
PERSON_FIELDS = [f'hl7:addr/{a}' for a in ADDRESS] + ['hl7:assignedPerson/hl7:name/hl7:given', 'hl7:assignedPerson/hl7:name/hl7:family']
PROVIDER_TEXT = [path(p) for p in PERSON_FIELDS]
NPI, DEA = path('hl7:id[@root="2.16.840.1.113883.4.6"]'), path('hl7:id[@root="2.16.840.1.113883.4.814"]')


def visit_paths(who, facility):
    return ([path(f'{who}/{p}') for p in PERSON_FIELDS], path(f'{who}/hl7:id{KNOWN}'), path(facility))


VISIT = {'encounter': visit_paths('hl7:performer/hl7:assignedEntity',
                                  'hl7:participant/hl7:participantRole[@classCode="SDLOC"]/hl7:id'),
         'encompassingEncounter': visit_paths('hl7:encounterParticipant[@typeCode="ATND"]/hl7:assignedEntity',
                                              'hl7:location/hl7:healthCareFacility/hl7:id')}
ROLE_ID = path(f'hl7:participant/hl7:participantRole/hl7:id{KNOWN}')


def place_paths(name, address):
    return [path(name)] + [path(f'{address}/{a}') for a in ADDRESS]


PLACE = {'facility': place_paths('hl7:location/hl7:name', 'hl7:location/hl7:addr'),
         'participant': place_paths('hl7:playingEntity[@classCode="PLC"]/hl7:name', 'hl7:addr'),
         'patient': place_paths('hl7:none', 'hl7:addr'), 'patient_address': place_paths('hl7:none', '.')}
# a patient's codes: what each is called in staging_event_code, and where it is
PATIENT_CODES = [(kind + suffix, path('hl7:patient/' + where)) for kind, tag in
                 (('gender', 'administrativeGenderCode'), ('race', 'raceCode'), ('ethnicity', 'ethnicGroupCode'))
                 for suffix, where in (('', f'hl7:{tag}[not(@nullFlavor="OTH")]'), ('_any', f'hl7:{tag}'),
                                       ('_sdtc', f'sdtc:{tag}'), ('_translation', f'hl7:{tag}/hl7:translation'))]
MAX_EVENTS = 10_000_000                         # more than any one document has
BIRTH = path('hl7:patient/hl7:birthTime')

COLUMNS = {
    'staging_event': ['event_id', 'patient_id', 'event_type', 'start_datetime', 'source_format', 'document_id',
                      'parent_event_id', 'section', 'entries_optional', 'statement', 'statement_number', 'source_id_root',
                      'source_id_extension', 'mood_code', 'status_code', 'negated', 'time_value', 'time_value_known', 'time_low',
                      'time_low_known', 'time_high', 'time_high_known', 'time_value_day_only', 'time_low_day_only',
                      'time_low_known_day_only', 'time_high_day_only', 'time_high_known_day_only'],
    'staging_event_code': ['event_id', 'code_value', 'code_system', 'code_type', 'code_display'],
    'staging_measurement_detail': ['event_id', 'result_value', 'result_unit', 'ref_range', 'first_value', 'first_value_text'],
    'staging_medication_detail': ['event_id', 'route_code', 'route_system', 'dose', 'dose_unit', 'quantity', 'lot_number'],
    'staging_device_detail': ['event_id', 'unique_device_id'],
    'staging_participant_device': ['event_id', 'participant_type', 'code_value', 'code_system', 'unique_device_id'],
    'staging_visit_detail': ['event_id', 'street', 'city', 'state', 'zip', 'given', 'family', 'performer_id_root',
                             'performer_id_extension', 'facility_id_root', 'facility_id_extension', 'role_id_root', 'role_id_extension'],
    'staging_provider': ['document_id', 'event_id', 'role', 'street', 'city', 'state', 'zip', 'given', 'family', 'id_root',
                         'id_extension', 'npi', 'dea', 'code_value', 'code_system'],
    'staging_place': ['document_id', 'event_id', 'role', 'class_code', 'has_location', 'id_root', 'id_extension', 'known_id_root',
                      'known_id_extension', 'code_value', 'code_system', 'name', 'street', 'city', 'state', 'zip'],
}


def day_only(text):
    text = (text or '').strip()
    return (len(text) == 8 and text.isdigit()) or (len(text) == 10 and '-' in text)


def children(e, wrapper, names):
    """The statements inside each of e's entry, component or entryRelationship elements."""
    for w in e.iterchildren(V3 + wrapper):
        yield from w.iterchildren(*names)


def value_of(e, attribute='value'):
    return e.get(attribute) if e is not None else None


def first(found):
    return found[0] if found else None


def text(found):
    """The text of the first element found, tags inside it dropped."""
    return ''.join(found[0].itertext()) if found else None


def ids(found):
    return value_of(first(found), 'root'), value_of(first(found), 'extension')


def number(text):
    try:
        return float(text) if text is not None else None
    except ValueError:
        return None


class Adapter:
    def __init__(self, to_datetime):
        self.to_datetime = to_datetime          # the package's cast_to_datetime
        self.rows = {t: [] for t in COLUMNS}

    def time(self, text):
        return self.to_datetime(text) if text else None

    def read(self, document, document_id, patient_id):
        """Stage everything in one document that the package's configurations could read."""
        self.document_id, self.patient_id, self.number = document_id, patient_id, 0
        self.event_id = document_id * MAX_EVENTS            # so documents can be read apart, by several workers
        self.header(document)
        for section in SECTIONS(document):
            roots = {t.get('root') for t in section.iterchildren(V3 + 'templateId')}
            for kind, (wanted, statements) in ENTRIES.items():
                if roots & wanted:
                    if kind == 'assessments':
                        self.entry(section, kind)           # its text is the assessment, so the section is an event
                    for e in children(section, 'entry', statements):
                        self.entry(e, kind)
            for kind, (wanted, group, wrapper, inside) in GROUPS.items():
                if roots & wanted:
                    optional = SECTION + '1' in roots if kind == 'medications' else None
                    for g in children(section, 'entry', {V3 + group}):
                        parent = self.entry(g, kind, None, optional)
                        for e in children(g, wrapper, inside):
                            self.entry(e, kind, parent, optional)
            self.substances(section)

    def header(self, document):
        for e in PATIENTS(document):
            n = self.entry(e, 'patient')
            for kind, where in PATIENT_CODES:
                c = first(where(e))
                if c is not None:
                    self.code(n, c, kind)
            self.place(n, 'patient', e)
            for address in e.iterchildren(V3 + 'addr'):
                self.place(n, 'patient_address', address)
        for e in ENCOMPASSING(document):
            n = self.entry(e, 'header')
            for f in FACILITIES(e):
                self.place(n, 'facility', f, f.find(V3 + 'location') is not None)
        for e in SERVICE_PERFORMERS(document):
            self.provider(None, 'service', e)

    def substances(self, section):
        """The substances named in any section's concerns, such as what a patient is allergic to."""
        acts = {}
        for s in SUBSTANCES(section):
            role = s.getparent()
            observation = role.getparent().getparent()
            act = observation.getparent().getparent()
            if act not in acts:
                acts[act] = self.entry(act, 'substances')
            n = self.entry(observation, 'substances', acts[act])
            code, udi = s.find(V3 + 'code'), first(OWN_DEVICE_ID(role))
            if code is not None:
                self.code(n, code, 'substance')
            if udi is not None:
                self.rows['staging_device_detail'].append((n, udi.get('extension')))

    def entry(self, e, section, parent=None, optional=None):
        self.event_id += 1
        self.number += 1
        n, statement = self.event_id, e.tag[len(V3):]
        code = status = source = None
        low = low_known = high = high_known = None
        times, values, participant = [], [], False
        for c in e.iterchildren():
            if c.tag == V3 + 'code' and code is None:
                code = c
            elif c.tag == V3 + 'statusCode' and status is None:
                status = c.get('code')
            elif c.tag == V3 + 'id' and source is None and c.get('nullFlavor') != 'UNK':
                source = c
            elif c.tag == V3 + 'effectiveTime':
                times.append(c)
            elif c.tag == V3 + 'value':
                values.append(c)
            elif c.tag == V3 + 'participant':
                participant = True
        for t in times:
            for c in t.iterchildren(V3 + 'low', V3 + 'high'):
                if c.tag == V3 + 'low':
                    low = c if low is None else low
                    if low_known is None and c.get('nullFlavor') != 'UNK':
                        low_known = c
                else:
                    high = c if high is None else high
                    if high_known is None and c.get('nullFlavor') != 'UNK':
                        high_known = c
        # as written: value, value known, low, low known, high, high known
        single = first(BIRTH(e)) if section == 'patient' else first(times)
        written = [value_of(x) for x in (single, next((t for t in times if t.get('nullFlavor') != 'UNK'), None),
                                         low, low_known, high, high_known)]
        read = {t: self.time(t) for t in set(written)}
        value, value_known, low, low_known, high, high_known = (read[t] for t in written)
        self.rows['staging_event'].append((
            n, self.patient_id, EVENT_TYPES[section], value or low or high, 'C-CDA', self.document_id,
            parent, section, optional, statement, self.number, value_of(source, 'root'), value_of(source, 'extension'),
            e.get('moodCode'), status, e.get('negationInd') == 'true', value, value_known, low, low_known, high,
            high_known, *(day_only(written[i]) for i in (0, 2, 3, 4, 5))))
        if code is not None:
            self.code(n, code, 'event')
        if participant and section in ('procedures', 'devices'):
            self.devices(n, e)
        if values:
            self.values(n, values)
        if section in ('medications', 'immunizations'):
            self.medication(n, e)
        elif section in ('encounters', 'header'):
            self.encounter(n, e, code)
        elif section == 'social':
            for t in e.iterchildren(V3 + 'templateId'):
                self.rows['staging_event_code'].append((n, t.get('root'), None, 'template', None))
        return n

    def devices(self, n, e):
        device, udi = first(DEVICE_CODE(e)), first(DEVICE_ID(e))
        if device is not None:
            self.code(n, device, 'device')
        if udi is not None:
            self.rows['staging_device_detail'].append((n, udi.get('extension')))
        for d in DEVICES(e):
            role, c = d.getparent(), d.find(V3 + 'code')
            self.rows['staging_participant_device'].append((
                n, role.getparent().get('typeCode'), value_of(c, 'code'), value_of(c, 'codeSystem'),
                value_of(first(OWN_DEVICE_ID(role)), 'extension')))

    def encounter(self, n, e, code):
        texts, performer, facility = VISIT[e.tag[len(V3):]]
        # the first of each found under any performer, as the package reads them, so they may be of different people
        self.rows['staging_visit_detail'].append((
            n, *(text(t(e)) for t in texts), *ids(performer(e)), *ids(facility(e)), *ids(ROLE_ID(e))))
        if code is not None:
            self.translations(n, code)
        for role, where in PROVIDERS.items():
            for p in where(e):
                self.provider(n, role, p)
        for r in ROLES(e):
            self.place(n, 'participant', r)

    def provider(self, n, role, e):
        code = e.find(V3 + 'code')
        self.rows['staging_provider'].append((
            self.document_id, n, role, *(text(t(e)) for t in PROVIDER_TEXT), *ids(KNOWN_ID(e)),
            value_of(first(NPI(e)), 'extension'), value_of(first(DEA(e)), 'extension'),
            value_of(code, 'code'), value_of(code, 'codeSystem')))

    def place(self, n, role, e, has_location=None):
        code, source = e.find(V3 + 'code'), e.find(V3 + 'id')
        self.rows['staging_place'].append((
            self.document_id, n, role, e.get('classCode'), has_location, value_of(source, 'root'), value_of(source, 'extension'),
            *ids(KNOWN_ID(e)), value_of(code, 'code'), value_of(code, 'codeSystem'), *(text(p(e)) for p in PLACE[role])))

    def medication(self, n, e):
        product, lot = first(PRODUCT(e)), None
        if product is not None:
            code, udi, lot = first(MATERIAL_CODE(product)), first(OWN_DEVICE_ID(product)), text(LOT(product))
            if code is not None:
                self.code(n, code, 'product')
                self.translations(n, code)
            if udi is not None:
                self.rows['staging_device_detail'].append((n, udi.get('extension')))
        route, dose, quantity = (e.find(V3 + x) for x in ('routeCode', 'doseQuantity', 'quantity'))
        if any(x is not None for x in (route, dose, quantity, lot)):
            self.rows['staging_medication_detail'].append((
                n, value_of(route, 'code'), value_of(route, 'codeSystem'), value_of(dose), value_of(dose, 'unit'),
                value_of(quantity), lot))

    def values(self, n, values):
        pq = next((v for v in values if v.get(TYPE) == 'PQ'), None)
        self.rows['staging_measurement_detail'].append((
            n, number(value_of(pq)), values[0].get('unit'), None, values[0].get('value'), text(values)))
        self.code(n, values[0], 'value_first')
        for kind in ('CE', 'CD'):
            v = next((v for v in values if v.get(TYPE) == kind), None)
            if v is not None:
                self.code(n, v, 'value_' + kind.lower())

    def translations(self, n, code):
        for i, t in enumerate(code.iterchildren(V3 + 'translation'), 1):
            self.code(n, t, f'translation_{i}')

    def code(self, n, c, kind):
        if c.get('code') is not None or c.get('codeSystem') is not None:
            self.rows['staging_event_code'].append((n, c.get('code'), c.get('codeSystem'), kind, c.get('displayName')))
