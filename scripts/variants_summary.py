"""Summary table for `make variants`: one row per package variant on one set of documents.

Reads results/parse_split.csv (or RESULTS_DIR), keeps the rows for --inputs and the given
labels, and prints, per variant and type-checking setting: total conversion time as the mean
over repeats, the mean processor time (blank if not recorded), each repeat's total, the speedup against the first row, and the share of time
in each stage, weighted by each file's conversion time. Says whether every variant produced
the same number of records.

usage: python3 scripts/variants_summary.py --inputs raw_p20_s42_n0.5 --labels l1 l2 ...
"""
import argparse, csv, os, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
STAGES = ['extraction', 'mapping', 'visit_reconcile', 'type_checking', 'date_parsing', 'other']

ap = argparse.ArgumentParser()
ap.add_argument('--inputs', required=True, help='input folder name, as in the inputs column')
ap.add_argument('--labels', nargs='+', required=True, help='variant labels, baseline first')
a = ap.parse_args()

path = os.path.join(os.environ.get('RESULTS_DIR') or os.path.join(ROOT, 'results'), 'parse_split.csv')
with open(path, newline='') as f:
    rows = [r for r in csv.DictReader(f) if r.get('inputs') == a.inputs and r['label'] in a.labels]
if not rows:
    sys.exit(f'no parse_split rows for inputs {a.inputs} and labels {a.labels}')

groups = []
for label in a.labels:
    for tg in ('on', 'off'):
        g = [r for r in rows if r['label'] == label and r['typeguard'] == tg]
        if g:
            groups.append((label, tg, g))

first = groups[0][2]
files, mb = len(first), sum(float(r['MB']) for r in first)
out = [f'# Package variants on {a.inputs}', '',
       f'{files} documents, {mb:.1f} MB, one core. Conversion is the unprofiled total over all documents; '
       'stage shares come from a profiled run, weighted by each document\'s conversion time.', '',
       '| Package branch | Package commit | Type checking | Records | Mean conversion (s) | Mean CPU (s) | Repeats (s) | Faster than first row | XML parse (build tree) | '
       + ' | '.join(s.replace('_', ' ').capitalize() for s in STAGES) + ' |',
       '| --- | --- | --- | --- | --- | --- | --- | --- | --- | ' + ' | '.join('---' for _ in STAGES) + ' |']
base = None
records = set()
for label, tg, g in groups:
    reps = [[float(x) for x in r['conversion_s_repeats'].split(';')] for r in g]
    n = min(len(x) for x in reps)
    totals = [sum(x[i] for x in reps) for i in range(n)]
    mean = sum(totals) / n
    base = base or mean
    # blank for rows measured before processor time was recorded, so it does not read as zero
    cpu = f"{sum(float(r['conversion_cpu_s']) for r in g):.1f}" if all(r.get('conversion_cpu_s') for r in g) else ''
    weight = sum(float(r['conversion_s']) for r in g)
    share = {s: sum(float(r[f'{s}_share']) * float(r['conversion_s']) for r in g) / weight for s in STAGES}
    parse = sum(float(r['xml_parse_only_s']) for r in g)
    rec = sum(int(r['records']) for r in g)
    records.add(rec)
    commits = ','.join(sorted({r['package_commit'] for r in g}))
    out.append(f'| {label} | {commits} | {tg} | {rec:,} | {mean:.1f} | {cpu} | {" / ".join(f"{t:.1f}" for t in totals)} | '
               f'{base / mean:.1f}x | {100 * parse / mean:.1f}% | ' + ' | '.join(f'{100 * share[s]:.1f}%' for s in STAGES) + ' |')
out += ['', 'Every variant produced the same number of records.' if len(records) == 1
        else f'Record counts differ between variants: {sorted(records)}.']
print('\n'.join(out))
