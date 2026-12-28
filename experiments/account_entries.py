"""What became of each clinical entry in the source documents?

Counts of source entries and of OMOP rows can show that something is missing, but not what,
or why. This experiment runs the unchanged conversion package and records, for every entry,
the row it became or the reason it has none. It uses no staging layer and changes no output.

An "entry" here is a C-CDA clinical statement: any act, encounter, observation, organizer,
procedure, substanceAdministration or supply (and the two rarer kinds) inside a section. They
are found by walking the document, not with the package's paths, so an entry that no
configuration reads is still counted.

Each entry gets exactly one outcome, the first that applies:

  kept        at least one configuration made a clinical row from it
  duplicate   its only rows were equal to rows already made, and were dropped as repeats
  no home     read, but its code's domain is one that no configuration reading it accepts
  no domain   read, but the vocabulary maps don't have its code, so it has no domain to route by
  detail      not read itself; it is inside an entry that was read
  wrapper     not read itself; it contains an entry that was read
  not read    no configuration reads it, or anything inside or around it

"Kept" means kept in some clinical table, not necessarily the best one: an encounter kept only as an
observation counts as kept. "By configuration" in the report shows which tables took what. Outcomes
depend on the vocabulary: a code missing from CONCEPT.csv is "no domain" here whatever OMOP says.

Rows for Person, Provider, Location and Care_Site don't count as keeping an entry: they
describe who and where, not the event.

How it sees the outcomes: it wraps three functions of the package while they run. The package's
code and records are untouched, and the run stops if the rows don't add up to its output.

usage: python3 experiments/account_entries.py --src <package src> --xml <dir> [--concept CONCEPT.csv]
          [--title NAME] [--entries entries.csv]        report on stdout
"""
import argparse, contextlib, csv, os, sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'lib'))
import bench_common as bc

V3 = '{urn:hl7-org:v3}'
STATEMENTS = {V3 + t for t in ('act', 'encounter', 'observation', 'observationMedia', 'organizer', 'procedure',
                               'regionOfInterest', 'substanceAdministration', 'supply')}
PROBLEM = '2.16.840.1.113883.10.20.22.4.4'           # Problem Observation, whose diagnosis is in its value
NOT_EVENTS = {'Person', 'Provider', 'Location', 'Care_Site'}
OUTCOMES = ['kept', 'duplicate', 'no home', 'no domain', 'detail', 'wrapper', 'not read']


class Watcher:
    """Follows one document at a time through the package."""

    def __init__(self, ddp):
        self.ddp, self.domain = ddp, None
        self.single, self.sort, self.distinct = (ddp.parse_config_for_single_root, ddp.sort_output_and_omit_dict,
                                                 ddp.make_distinct)
        ddp.parse_config_for_single_root = self.on_root
        ddp.sort_output_and_omit_dict = self.on_sort
        ddp.make_distinct = self.on_distinct
        self.start()

    def start(self):
        self.root = None
        self.elements = []                  # holding every element keeps lxml's objects, and their identity, stable
        self.events = []                    # [element, config, expected domain, found domain, row or None, repeat?]
        self.by_row = {}

    def on_root(self, element, path, config, details, *rest, **kw):
        if self.root is None:
            self.root = element.getroottree().getroot()
            self.elements = list(self.root.iter())
        self.domain = None
        row = self.single(element, path, config, details, *rest, **kw)
        event = [element, config, details.get('root', {}).get('expected_domain_id'), self.domain, row, False]
        self.events.append(event)
        if row is not None:
            self.by_row[id(row)] = event
        return row

    def on_sort(self, row, *rest, **kw):     # the last place the row's domain is visible
        self.domain = row.get('domain_id') or None        # the package uses 0 for a code its maps don't have
        if self.domain == '0':
            self.domain = None
        return self.sort(row, *rest, **kw)

    def on_distinct(self, rows):
        out = self.distinct(rows)
        first = {id(r) for r in out}
        for r in rows:
            if id(r) not in first:
                self.by_row[id(r)][5] = True
        return out


def statement_of(element):
    """The nearest clinical statement at or above an element, or None outside one."""
    while element is not None:
        if element.tag in STATEMENTS:
            return element
        element = element.getparent()


def section_of(element):
    while element is not None and element.tag != V3 + 'section':
        element = element.getparent()
    return element


def section_name(section):
    title = section.findtext(V3 + 'title')
    code = section.find(V3 + 'code')
    return (title or (code is not None and (code.get('displayName') or code.get('code'))) or 'untitled').strip()


def code_of(statement):
    """The code that says what the entry is about: the product's for a medication, immunization or
    supply, the diagnosis for a problem, otherwise the statement's own."""
    paths = ['consumable/manufacturedProduct/manufacturedMaterial/code',
             'product/manufacturedProduct/manufacturedMaterial/code', 'code']
    if any(t.get('root') == PROBLEM for t in statement.findall(V3 + 'templateId')):
        paths.insert(0, 'value')
    for p in paths:
        c = statement.find('/'.join(V3 + x for x in p.split('/')))
        if c is not None and c.get('code'):
            return c.get('codeSystem') or '', c.get('code'), c.get('displayName') or ''
    return '', '', ''


def account(w):
    """One record per entry in the document the watcher has just seen."""
    read = defaultdict(list)
    for e in w.events:
        s = statement_of(e[0])
        if s is not None and e[2] not in NOT_EVENTS:
            read[s].append(e)
    above_read = set()
    for s in read:
        p = s.getparent()
        while p is not None:
            above_read.add(p)
            p = p.getparent()
    for s in w.elements:
        if s.tag not in STATEMENTS:
            continue
        section = section_of(s)
        if section is None:
            continue
        events = read.get(s, [])
        kept = [e for e in events if e[4] is not None and not e[5]]
        domains = sorted({e[3] for e in events if e[3] is not None})
        if kept:
            outcome = 'kept'
        elif any(e[4] is not None for e in events):
            outcome = 'duplicate'
        elif domains:
            outcome = 'no home'
        elif events:
            outcome = 'no domain'
        else:
            p = s.getparent()
            while p is not None and p not in read:
                p = p.getparent()
            outcome = 'detail' if p is not None else 'wrapper' if s in above_read else 'not read'
        system, code, name = code_of(s)
        yield {'section': section_name(section), 'statement': s.tag[len(V3):], 'code_system': system, 'code': code,
               'name': name, 'outcome': outcome, 'domain': '|'.join(domains), 'rows': len(kept),
               'read_by': len(events), 'rejections': sum(e[4] is None for e in events)}


def table(head, rows):
    out = ['| ' + ' | '.join(head) + ' |', '| ' + ' | '.join(['---'] * len(head)) + ' |']
    return out + ['| ' + ' | '.join(f'{c:,}' if isinstance(c, int) else str(c) for c in r) + ' |' for r in rows]


def report(entries, configs, other_rows, total_rows, files, title):
    outcomes = Counter(e['outcome'] for e in entries)
    lost = [e for e in entries if e['outcome'] in ('no home', 'no domain')]
    read = [e for e in entries if e['read_by']]
    rejections = sum(e['rejections'] for e in entries)
    out = [f'# What became of each entry in {title}', '',
           f'{files} documents, {len(entries):,} entries. The unchanged package made {total_rows:,} rows: '
           f'{sum(e["rows"] for e in entries):,} clinical rows from these entries, and {other_rows:,} others '
           '(people, places, providers, and events in the document header).', '',
           '`make account` writes this report; the outcomes are defined in '
           '[account_entries.py](../experiments/account_entries.py).', '',
           '## Outcomes', '']
    out += table(['Outcome', 'Entries', 'Percent'],
                 [[o, outcomes[o], f'{100 * outcomes[o] / len(entries):.1f}%'] for o in OUTCOMES])
    out += ['', '## Rejections are not losses', '',
            f'Configurations read {len(read):,} entries and rejected a row {rejections:,} times. '
            f'Only {len(lost):,} entries were rejected by every configuration that read them. The other rejections are '
            'domain routing at work: several configurations read an entry, and the one for its domain keeps it.', '',
            '## By section', '']
    by = defaultdict(Counter)
    for e in entries:
        by[e['section']][e['outcome']] += 1
        by[e['section']]['rows'] += e['rows']
    out += table(['Section', 'Entries'] + OUTCOMES + ['Rows'],
                 [[s, sum(c[o] for o in OUTCOMES)] + [c[o] for o in OUTCOMES] + [c['rows']]
                  for s, c in sorted(by.items(), key=lambda x: -sum(x[1][o] for o in OUTCOMES))])
    out += ['', '## Entries read and not kept', '']
    names = {}
    for e in lost:
        names.setdefault((e['code_system'], e['code']), e['name'].replace('|', '/'))
    why = Counter((e['section'], e['outcome'], e['domain'] or 'none', e['code'] or 'no code',
                   names[e['code_system'], e['code']]) for e in lost)
    out += table(['Section', 'Outcome', 'Domain found', 'Code', 'Name', 'Entries'],
                 [[*k, n] for k, n in why.most_common(20)]) if why else ['None.']
    if len(why) > 20:
        out += ['', f'The 20 most common of {len(why)} combinations.']
    missing = Counter(e['code_system'] or 'no code system' for e in lost if e['outcome'] == 'no domain')
    if missing:
        out += ['', 'Entries with no domain, by code system. Check these against the vocabulary used before reading them '
                'as gaps in the mapping.', '']
        out += table(['Code system', 'Entries'], [[k, n] for k, n in missing.most_common()])
    out += ['', '## By configuration', '',
            'Every clinical configuration that read at least one entry. Rejected rows are listed by the domain found.', '']
    out += table(['Configuration', 'Accepts', 'Read', 'Kept', 'Repeats', 'Rejected', 'Domains found'],
                 [[name, c['expected'], c['read'], c['kept'], c['repeat'], c['rejected'],
                   ', '.join(f'{d or "none"} {n:,}' for d, n in c['found'].most_common()) or '-']
                  for name, c in sorted(configs.items())])
    return '\n'.join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', required=True); ap.add_argument('--xml', required=True); ap.add_argument('--concept')
    ap.add_argument('--title'); ap.add_argument('--entries')
    a = ap.parse_args()
    os.environ['NO_TYPEGUARD'] = '1'                        # same records either way; see `make records`
    with contextlib.redirect_stdout(sys.stderr):           # the package prints notes; stdout is for the report
        LD = bc.load_package(a.src)
    if not hasattr(LD.DDP, 'sort_output_and_omit_dict'):
        sys.exit('this package version has no sort_output_and_omit_dict to watch')
    files = bc.list_files(a.xml)
    maps = bc.build_maps(files, a.concept)
    w = Watcher(LD.DDP)
    entries, configs, total, other = [], {}, 0, 0
    for path in files:
        for m in bc.DOC_RE.finditer(bc.read_text(path)):
            w.start()
            with contextlib.redirect_stdout(sys.stderr):
                tables = LD.process_string_to_dict(m.group(1), path, False, *maps)
            made = sum(len(r or []) for r in tables.values())
            counted = sum(1 for e in w.events if e[4] is not None and not e[5])
            if made != counted:
                sys.exit(f'{os.path.basename(path)}: the package returned {made} rows but {counted} were followed')
            total += made
            here = [dict(e, file=os.path.basename(path)) for e in account(w)]
            other += made - sum(e['rows'] for e in here)
            entries += here
            for element, name, expected, found, row, repeat in w.events:
                if expected in NOT_EVENTS or statement_of(element) is None:
                    continue
                c = configs.setdefault(name, {'expected': expected, 'read': 0, 'kept': 0, 'repeat': 0, 'rejected': 0,
                                              'found': Counter()})
                c['read'] += 1
                c['repeat' if repeat else 'kept' if row is not None else 'rejected'] += 1
                if row is None:
                    c['found'][found] += 1
    if a.entries:
        with open(a.entries, 'w', newline='', encoding='utf-8') as f:
            out = csv.DictWriter(f, ['file'] + [k for k in entries[0] if k != 'file'])
            out.writeheader(); out.writerows(entries)
    print(report(entries, configs, other, total, len(files), a.title or os.path.basename(os.path.normpath(a.xml))))


if __name__ == '__main__':
    main()
