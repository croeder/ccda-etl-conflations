"""C-CDA to staging: the format-specific parser the paper calls an adapter, for the
Procedures, Results, Vital Signs, Medications and Problems sections.

It reads the same places in the document as the conversion package's configurations for them, and turns
dates into dates with the package's own function, so a difference in the output comes from the
design and not from the extraction. It looks up no vocabulary.

Every entry is read once and kept, whatever its mood, status or code, because which of those
matter depends on the OMOP table, and that isn't known until the code is mapped. A panel of results
or vital signs is staged as an event of its own, and each entry in it points to it, and so are the supplies and
administrations inside a medication and the problems inside a concern.
"""
from lxml import etree

NS = {'hl7': 'urn:hl7-org:v3'}
V3, TYPE = '{urn:hl7-org:v3}', '{http://www.w3.org/2001/XMLSchema-instance}type'
PROCEDURES = ('2.16.840.1.113883.10.20.22.2.7', '2.16.840.1.113883.10.20.22.2.7.1')
DEVICES = '2.16.840.1.113883.10.20.22.2.23'
UDI = '2.16.840.1.113883.3.3719'
STATEMENTS = {V3 + 'procedure', V3 + 'act', V3 + 'observation'}
# sections made of groups: their templates, the group, what wraps its members, the members read, and the event type
GROUPS = {
    'results': ({'2.16.840.1.113883.10.20.22.2.3', '2.16.840.1.113883.10.20.22.2.3.1'}, 'organizer', 'component',
                {V3 + 'procedure', V3 + 'observation'}, 'result'),
    'vital_signs': ({'2.16.840.1.113883.10.20.22.2.4', '2.16.840.1.113883.10.20.22.2.4.1'}, 'organizer', 'component',
                    {V3 + 'observation'}, 'vital sign'),
    'problems': ({'2.16.840.1.113883.10.20.22.2.5', '2.16.840.1.113883.10.20.22.2.5.1'}, 'act', 'entryRelationship',
                 {V3 + 'observation'}, 'problem'),
}
MEDICATIONS, MEDICATIONS_REQUIRED = '2.16.840.1.113883.10.20.22.2.1', '2.16.840.1.113883.10.20.22.2.1.1'
ADMINISTRATION, SUPPLY = V3 + 'substanceAdministration', V3 + 'supply'
ALL = ('procedures', *GROUPS, 'medications')
EVENT_TYPES = {'procedures': 'procedure', 'devices': 'procedure', 'medications': 'medication', **{k: v[-1] for k, v in GROUPS.items()}}

SECTIONS = etree.XPath('./hl7:component/hl7:structuredBody/hl7:component/hl7:section', namespaces=NS)
DEVICE_CODE = etree.XPath('hl7:participant/hl7:participantRole/hl7:playingDevice/hl7:code', namespaces=NS)
DEVICE_ID = etree.XPath(f'hl7:participant/hl7:participantRole/hl7:id[@root="{UDI}"]', namespaces=NS)
PRODUCT = etree.XPath('(hl7:consumable | hl7:product)/hl7:manufacturedProduct', namespaces=NS)
MATERIAL_CODE = etree.XPath('hl7:manufacturedMaterial/hl7:code', namespaces=NS)
PRODUCT_ID = etree.XPath(f'hl7:id[@root="{UDI}"]', namespaces=NS)

COLUMNS = {
    'staging_event': ['event_id', 'patient_id', 'event_type', 'start_datetime', 'source_format', 'document_id',
                      'parent_event_id', 'section', 'entries_optional',
                      'statement', 'statement_number', 'source_id_root', 'source_id_extension', 'mood_code', 'status_code',
                      'negated', 'time_value', 'time_value_known', 'time_low', 'time_low_known', 'time_high', 'time_high_known',
                      'time_value_day_only', 'time_low_day_only', 'time_low_known_day_only', 'time_high_day_only',
                      'time_high_known_day_only'],
    'staging_event_code': ['event_id', 'code_value', 'code_system', 'code_type', 'code_display'],
    'staging_measurement_detail': ['event_id', 'result_value', 'result_unit', 'ref_range', 'first_value', 'first_value_text'],
    'staging_medication_detail': ['event_id', 'route_code', 'route_system', 'dose', 'dose_unit', 'quantity'],
    'staging_device_detail': ['event_id', 'unique_device_id'],
}


def day_only(text):
    text = (text or '').strip()
    return (len(text) == 8 and text.isdigit()) or (len(text) == 10 and '-' in text)


def children(e, wrapper, tags):
    """The statements inside each of e's entry or component elements."""
    for w in e.iterchildren(V3 + wrapper):
        yield from w.iterchildren(*tags)


def value_of(e):
    return e.get('value') if e is not None else None


def number(text):
    try:
        return float(text) if text is not None else None
    except ValueError:
        return None


class Adapter:
    def __init__(self, to_datetime, sections=ALL):
        self.sections = sections
        self.to_datetime = to_datetime          # the package's cast_to_datetime
        self.rows = {t: [] for t in COLUMNS}
        self.event_id = 0

    def time(self, text):
        return self.to_datetime(text) if text else None

    def read(self, document, document_id, patient_id):
        """Stage every entry the package's configurations for these sections could read."""
        number = 0
        for section in SECTIONS(document):
            templates = {t.get('root') for t in section.iterchildren(V3 + 'templateId')}
            if 'procedures' in self.sections:
                kind = 'procedures' if templates.intersection(PROCEDURES) else 'devices' if DEVICES in templates else None
                if kind:
                    for e in children(section, 'entry', STATEMENTS):
                        number += 1
                        self.entry(e, kind, number, document_id, patient_id)
            for kind, (roots, group, wrapper, inside, _) in GROUPS.items():
                if kind not in self.sections or not templates.intersection(roots):
                    continue
                for g in children(section, 'entry', {V3 + group}):
                    number += 1
                    parent = self.entry(g, kind, number, document_id, patient_id)
                    for e in children(g, wrapper, inside):
                        number += 1
                        self.entry(e, kind, number, document_id, patient_id, parent)
            if 'medications' in self.sections and templates.intersection((MEDICATIONS, MEDICATIONS_REQUIRED)):
                optional = MEDICATIONS in templates
                for e in children(section, 'entry', {ADMINISTRATION}):
                    number += 1
                    parent = self.entry(e, 'medications', number, document_id, patient_id, None, optional)
                    for inner in children(e, 'entryRelationship', {ADMINISTRATION, SUPPLY}):
                        number += 1
                        self.entry(inner, 'medications', number, document_id, patient_id, parent, optional)

    def entry(self, e, section, number, document_id, patient_id, parent=None, optional=None):
        self.event_id += 1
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
        written = [value_of(x) for x in (times[0] if times else None,
                                         next((t for t in times if t.get('nullFlavor') != 'UNK'), None),
                                         low, low_known, high, high_known)]
        read = {t: self.time(t) for t in set(written)}
        value, value_known, low, low_known, high, high_known = (read[t] for t in written)
        self.rows['staging_event'].append((
            n, patient_id, EVENT_TYPES[section], value or low or high, 'C-CDA', document_id,
            parent, section, optional, statement, number,
            source.get('root') if source is not None else None, source.get('extension') if source is not None else None,
            e.get('moodCode'), status, e.get('negationInd') == 'true', value, value_known, low, low_known, high,
            high_known, *(day_only(written[i]) for i in (0, 2, 3, 4, 5))))
        if code is not None:
            self.code(n, code, 'event')
        if participant:
            device = DEVICE_CODE(e)
            if device:
                self.code(n, device[0], 'device')
            udi = DEVICE_ID(e)
            if udi:
                self.rows['staging_device_detail'].append((n, udi[0].get('extension')))
        if values:
            self.values(n, values)
        if section == 'medications':
            self.medication(n, e)
        return n

    def medication(self, n, e):
        product = PRODUCT(e)
        if product:
            code, udi = MATERIAL_CODE(product[0]), PRODUCT_ID(product[0])
            if code:
                self.code(n, code[0], 'product')
                translation = code[0].find(V3 + 'translation')
                if translation is not None:
                    self.code(n, translation, 'translation')
            if udi:
                self.rows['staging_device_detail'].append((n, udi[0].get('extension')))
        route, dose, quantity = (e.find(V3 + x) for x in ('routeCode', 'doseQuantity', 'quantity'))
        if route is not None or dose is not None or quantity is not None:
            self.rows['staging_medication_detail'].append((
                n, route.get('code') if route is not None else None, route.get('codeSystem') if route is not None else None,
                value_of(dose), dose.get('unit') if dose is not None else None, value_of(quantity)))

    def values(self, n, values):
        first = values[0]
        pq = next((v for v in values if v.get(TYPE) == 'PQ'), None)
        self.rows['staging_measurement_detail'].append((
            n, number(value_of(pq)), first.get('unit'), None, first.get('value'),
            ''.join(first.itertext())))
        self.code(n, first, 'value_first')
        for kind in ('CE', 'CD'):
            v = next((v for v in values if v.get(TYPE) == kind), None)
            if v is not None:
                self.code(n, v, 'value_' + kind.lower())

    def code(self, n, c, kind):
        if c.get('code') is not None or c.get('codeSystem') is not None:
            self.rows['staging_event_code'].append((n, c.get('code'), c.get('codeSystem'), kind, c.get('displayName')))
