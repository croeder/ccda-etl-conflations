"""C-CDA to staging: the format-specific parser the paper calls an adapter, for the
Procedures, Results and Vital Signs sections.

It reads the same places in the document as the conversion package's configurations for them, and turns
dates into dates with the package's own function, so a difference in the output comes from the
design and not from the extraction. It looks up no vocabulary.

Every entry is read once and kept, whatever its mood, status or code, because which of those
matter depends on the OMOP table, and that isn't known until the code is mapped. A panel of results
or vital signs is staged as an event of its own, and each entry in it points to it.
"""
from lxml import etree

NS = {'hl7': 'urn:hl7-org:v3'}
V3, TYPE = '{urn:hl7-org:v3}', '{http://www.w3.org/2001/XMLSchema-instance}type'
PROCEDURES = ('2.16.840.1.113883.10.20.22.2.7', '2.16.840.1.113883.10.20.22.2.7.1')
DEVICES = '2.16.840.1.113883.10.20.22.2.23'
UDI = '2.16.840.1.113883.3.3719'
STATEMENTS = {V3 + 'procedure', V3 + 'act', V3 + 'observation'}
# sections made of panels: their templates, the statements read inside a panel, and the event type
PANELS = {
    'results': ({'2.16.840.1.113883.10.20.22.2.3', '2.16.840.1.113883.10.20.22.2.3.1'}, {V3 + 'procedure', V3 + 'observation'}, 'result'),
    'vital_signs': ({'2.16.840.1.113883.10.20.22.2.4', '2.16.840.1.113883.10.20.22.2.4.1'}, {V3 + 'observation'}, 'vital sign'),
}
ALL = ('procedures', *PANELS)

SECTIONS = etree.XPath('./hl7:component/hl7:structuredBody/hl7:component/hl7:section', namespaces=NS)
DEVICE_CODE = etree.XPath('hl7:participant/hl7:participantRole/hl7:playingDevice/hl7:code', namespaces=NS)
DEVICE_ID = etree.XPath(f'hl7:participant/hl7:participantRole/hl7:id[@root="{UDI}"]', namespaces=NS)

COLUMNS = {
    'staging_event': ['event_id', 'patient_id', 'event_type', 'start_datetime', 'source_format', 'document_id',
                      'parent_event_id', 'section',
                      'statement', 'statement_number', 'source_id_root', 'source_id_extension', 'mood_code', 'status_code',
                      'negated', 'time_value', 'time_low', 'time_high', 'time_high_known', 'time_high_day_only',
                      'time_high_known_day_only'],
    'staging_event_code': ['event_id', 'code_value', 'code_system', 'code_type', 'code_display'],
    'staging_measurement_detail': ['event_id', 'result_value', 'result_unit', 'ref_range', 'first_value', 'first_value_text'],
    'staging_device_detail': ['event_id', 'unique_device_id'],
}


def day_only(text):
    text = (text or '').strip()
    return (len(text) == 8 and text.isdigit()) or (len(text) == 10 and '-' in text)


def children(e, wrapper, tags):
    """The statements inside each of e's entry or component elements."""
    for w in e.iterchildren(V3 + wrapper):
        yield from w.iterchildren(*tags)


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
            for kind, (roots, inside, _) in PANELS.items():
                if kind not in self.sections or not templates.intersection(roots):
                    continue
                for panel in children(section, 'entry', {V3 + 'organizer'}):
                    number += 1
                    parent = self.entry(panel, kind, number, document_id, patient_id)
                    for e in children(panel, 'component', inside):
                        number += 1
                        self.entry(e, kind, number, document_id, patient_id, parent)

    def entry(self, e, section, number, document_id, patient_id, parent=None):
        self.event_id += 1
        n, statement = self.event_id, e.tag[len(V3):]
        code = status = source = None
        low = high = known = None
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
                else:
                    high = c if high is None else high
                    if known is None and c.get('nullFlavor') != 'UNK':
                        known = c
        value = self.time(times[0].get('value')) if times else None
        low = self.time(low.get('value')) if low is not None else None
        high_text = high.get('value') if high is not None else None
        known_text = known.get('value') if known is not None else None
        high, known = self.time(high_text), self.time(known_text)
        self.rows['staging_event'].append((
            n, patient_id, PANELS[section][2] if section in PANELS else 'procedure', value or low or high, 'C-CDA', document_id,
            parent, section, statement, number,
            source.get('root') if source is not None else None, source.get('extension') if source is not None else None,
            e.get('moodCode'), status, e.get('negationInd') == 'true', value, low, high, known,
            day_only(high_text), day_only(known_text)))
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
        return n

    def values(self, n, values):
        first = values[0]
        pq = next((v for v in values if v.get(TYPE) == 'PQ'), None)
        number = pq.get('value') if pq is not None else None
        self.rows['staging_measurement_detail'].append((
            n, float(number) if number is not None else None, first.get('unit'), None, first.get('value'),
            ''.join(first.itertext())))
        self.code(n, first, 'value_first')
        for kind in ('CE', 'CD'):
            v = next((v for v in values if v.get(TYPE) == kind), None)
            if v is not None:
                self.code(n, v, 'value_' + kind.lower())

    def code(self, n, c, kind):
        if c.get('code') is not None or c.get('codeSystem') is not None:
            self.rows['staging_event_code'].append((n, c.get('code'), c.get('codeSystem'), kind, c.get('displayName')))
