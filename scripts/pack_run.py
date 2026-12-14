"""Pack one run's inputs, records and results for a GitHub Release.

Writes runs/<run-id>/:
  MANIFEST.json   Synthea version and jar sha256, seed, patients, package commits per label,
                  machine, and each asset's size and sha256          (committed)
  parse_split.csv the rows of results/parse_split.csv whose label starts with --labels (committed)
  SUMMARY.md      conversion time per configuration: mean, min, max over repeats  (committed)
  assets/         raw.tar.xz, padded.tar.xz, rows.tar.xz         (ignored; uploaded to the release)

The concept extract (data/CONCEPT_*.csv) is never packed: it is derived from the OHDSI
vocabulary, which can't be redistributed.

usage: python3 scripts/pack_run.py <run-id> --raw DIR --padded DIR --rows DIR --labels PREFIX
                                   --patients N --seed N [--release]
--release creates the GitHub release <run-id> on origin with the assets attached.
"""
import argparse, csv, hashlib, json, os, re, statistics, subprocess, sys, tarfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def pack(src_dir, out):
    with tarfile.open(out, 'w:xz', preset=6) as t:
        t.add(src_dir, arcname=os.path.basename(os.path.normpath(src_dir)))


def synthea_pin():
    text = open(os.path.join(ROOT, 'scripts', 'run_synthea.sh')).read()
    v = re.search(r'^SYNTHEA_VERSION=(\S+)', text, re.M).group(1)
    s = re.search(r'^SYNTHEA_SHA256=(\S+)', text, re.M).group(1)
    return v, s


ap = argparse.ArgumentParser()
ap.add_argument('run_id')
ap.add_argument('--raw', required=True)
ap.add_argument('--padded', required=True)
ap.add_argument('--rows', required=True, help='folder of .jsonl.xz record files from parse_split --rows-out')
ap.add_argument('--labels', required=True, help='label prefix that selects this run\'s rows in results/parse_split.csv')
ap.add_argument('--patients', type=int, required=True)
ap.add_argument('--seed', type=int, required=True)
ap.add_argument('--release', action='store_true')
a = ap.parse_args()

run_dir = os.path.join(ROOT, 'runs', a.run_id)
assets = os.path.join(run_dir, 'assets')
os.makedirs(assets, exist_ok=True)

with open(os.path.join(ROOT, 'results', 'parse_split.csv'), newline='') as f:
    rd = csv.DictReader(f)
    fields = rd.fieldnames
    rows = [r for r in rd if r['label'].startswith(a.labels)]
for r in rows:      # rows written before results.py stopped recording the host name
    r['host'] = f"{r['cpu']}, {r['cores']} cores"
if not rows:
    sys.exit(f'no rows in results/parse_split.csv with a label starting {a.labels!r}')
with open(os.path.join(run_dir, 'parse_split.csv'), 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=fields)
    w.writeheader()
    w.writerows(rows)

# per configuration (label without its -r<n> repeat suffix, and typeguard), total conversion per repeat
# repeats are either inside one row (conversion_s_repeats) or, in older results, separate labels -r1, -r2, ...
totals = {}
for r in rows:
    config = (re.sub(r'-r\d+$', '', r['label']), r['typeguard'], r['package_commit'])
    reps = r.get('conversion_s_repeats')
    times = [float(x) for x in reps.split(';')] if reps else [float(r['conversion_s'])]
    for i, x in enumerate(times):
        rep = (r['label'], i)
        totals.setdefault(config, {}).setdefault(rep, 0.0)
        totals[config][rep] += x
base = None
lines = ['| Configuration | Type checking | Package commit | Repeats | Mean conversion (s) | Min | Max | Faster than first row |',
         '| --- | --- | --- | --- | --- | --- | --- | --- |']
for (label, tg, commit), reps in totals.items():
    v = list(reps.values())
    m = statistics.mean(v)
    base = base or m
    lines.append(f'| {label} | {tg} | {commit} | {len(v)} | {m:.1f} | {min(v):.1f} | {max(v):.1f} | {base / m:.1f}x |')
n_files = len({r['file'] for r in rows})
mb = sum(float(r['MB']) for r in rows if r['label'] == rows[0]['label'] and r['typeguard'] == rows[0]['typeguard'])
summary = (f'# {a.run_id}\n\n{a.patients} Synthea patients, seed {a.seed}: {n_files} documents, '
           f'{mb:.1f} MB as converted (padded). One core; conversion times are unprofiled totals over all documents.\n\n'
           + '\n'.join(lines) + '\n')
open(os.path.join(run_dir, 'SUMMARY.md'), 'w').write(summary)

for name, d in (('raw', a.raw), ('padded', a.padded), ('rows', a.rows)):
    print(f'packing {d} -> assets/{name}.tar.xz', flush=True)
    pack(d, os.path.join(assets, f'{name}.tar.xz'))

v, s = synthea_pin()
first = rows[0]
manifest = {
    'run_id': a.run_id,
    'synthea': {'version': v, 'jar_sha256': s, 'patients': a.patients, 'seed': a.seed,
                'properties': open(os.path.join(ROOT, 'synthea.properties')).read()},
    'package_commits': {re.sub(r'-r\d+$', '', r['label']): r['package_commit'] for r in rows},
    'suite_commit': subprocess.run(['git', '-C', ROOT, 'rev-parse', '--short', 'HEAD'],
                                   capture_output=True, text=True).stdout.strip(),
    'machine': {k: first[k] for k in ('os', 'cpu', 'cores', 'python') if k in first},
    'assets': {f: {'bytes': os.path.getsize(os.path.join(assets, f)), 'sha256': sha256(os.path.join(assets, f))}
               for f in sorted(os.listdir(assets))},
}
with open(os.path.join(run_dir, 'MANIFEST.json'), 'w') as f:
    json.dump(manifest, f, indent=2)
    f.write('\n')
print(summary)
print(f'wrote {run_dir}')

if a.release:
    subprocess.run(['gh', 'release', 'create', a.run_id, '--title', a.run_id,
                    '--notes-file', os.path.join(run_dir, 'SUMMARY.md')]
                   + [os.path.join(assets, f) for f in sorted(os.listdir(assets))], check=True, cwd=ROOT)
