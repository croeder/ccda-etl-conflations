"""Time the Java port of the converter on the documents the Python branches were timed on.

The port reads the package's own configurations and the same lookup files (see
compare_records.py maps), and runs on one core: one conversion thread, and a Java virtual
machine told it has one processor. It is timed in two modes, matching the Python branches:

  java, extract first   every field extracted before the domain is checked, as in "speedups"
  java, domain first    domain checked before the other fields, as in "domain-first"

Each repeat is a new Java process, so its time includes the virtual machine's warm-up. It
also includes reading the files and writing every record as text (to the null device), which
the Python times leave out, so the comparison favors Python slightly.

One further run per mode writes the records, for compare_records.py compare.

Writes results/java_convert.csv and prints a Markdown table with the Python times from
results/parse_split.csv for the same documents and machine, when they are there.

usage: python3 experiments/java_convert.py --java-dir <ccda2omop-java> --xml <dir> --maps <dir>
              --records-out <dir> [--repeats N] [--java java] [--labels original speedups domain-first]
"""
import argparse, csv, os, re, subprocess, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'lib'))
import results

MODES = [('java, extract first', 'false', 'java-extract-first'), ('java, domain first', 'true', 'java-domain-first')]

ap = argparse.ArgumentParser()
ap.add_argument('--java-dir', required=True)
ap.add_argument('--xml', required=True)
ap.add_argument('--maps', required=True)
ap.add_argument('--records-out', required=True)
ap.add_argument('--repeats', type=int, default=3)
ap.add_argument('--java', default='java')
ap.add_argument('--labels', nargs='*', default=['original', 'speedups', 'domain-first'])
a = ap.parse_args()


def run(route_first, jsonl):
    """Convert every document once; return (documents, megabytes, records, conversion seconds)."""
    p = subprocess.run([a.java, f'-Dccda2omop.routeFirst={route_first}', '-XX:ActiveProcessorCount=1',
                        '-jar', os.path.join(a.java_dir, 'build', 'ccda2omop.jar'),
                        '--config', os.path.join(a.java_dir, 'config', 'metadata.json'), '--input', a.xml,
                        '--codemap', os.path.join(a.maps, 'codemap.csv'), '--partner', os.path.join(a.maps, 'partner.csv'),
                        '--mspi', os.path.join(a.maps, 'mspi.csv'), '--threads', '1', '--jsonl', jsonl],
                       capture_output=True, text=True)
    sys.stderr.write(p.stderr)
    if p.returncode:
        sys.exit(f'the Java converter failed (exit {p.returncode}):\n{p.stderr[-2000:]}')
    head = re.search(r'(\d+) files, (\d+) documents, ([\d.]+) MB, .*conversion ([\d.]+) s', p.stdout)
    records = sum(int(n) for n in re.findall(r'\w+=(\d+)', p.stdout.split('records by table:')[1]))
    return int(head[2]), float(head[3]), records, float(head[4])


def modified(folder):
    """True when the port has changes its commit does not show, so the commit would not identify the code."""
    p = subprocess.run(['git', '-C', folder, 'status', '--porcelain', '--', 'src', 'config'], capture_output=True, text=True)
    return p.returncode != 0 or bool(p.stdout.strip())


inputs = os.path.basename(os.path.normpath(a.xml))
rows = []
for label, route_first, name in MODES:
    runs = [run(route_first, os.devnull) for _ in range(a.repeats)]
    run(route_first, os.path.join(a.records_out, name + '.jsonl'))
    docs, mb, records, _ = runs[0]
    seconds = [r[3] for r in runs]
    rows.append({'label': label, 'inputs': inputs, 'files': docs, 'MB': mb, 'records': records, 'repeats': a.repeats,
                 'conversion_s': round(sum(seconds) / len(seconds), 3), 'conversion_s_repeats': ';'.join(f'{s:.2f}' for s in seconds),
                 'java_source': 'modified' if modified(a.java_dir) else 'as committed'})
results.write('java_convert', rows, os.path.join(a.java_dir, 'src'), config=('label', 'inputs'))

table = []                                      # (version, commit, records, seconds)
path = os.path.join(os.environ.get('RESULTS_DIR') or os.path.join(results.ROOT, 'results'), 'parse_split.csv')
if os.path.exists(path):
    host = results.machine()['host']
    with open(path, newline='') as f:
        old = [r for r in csv.DictReader(f) if r.get('inputs') == inputs and r.get('host') == host]
    for label in a.labels:
        g = [r for r in old if r['label'] == label and r['typeguard'] == 'off']
        if g:
            table.append((f'Python, {label}', g[0]['package_commit'], sum(int(r['records']) for r in g), sum(float(r['conversion_s']) for r in g)))
commit = results.machine(os.path.join(a.java_dir, 'src'))['package_commit']
for r in rows:
    table.append((r['label'].replace('java', 'Java'), commit + ('' if r['java_source'] == 'as committed' else ', modified'), r['records'], r['conversion_s']))
base = table[0][3]
print(f'# Java port on {inputs}\n\n{rows[0]["files"]} documents, {rows[0]["MB"]:.1f} MB, one core, type checking off. Mean of the repeats. '
      'Java times include reading files, writing records as text, and warm-up; Python times do not include reading or writing.\n')
print('| Version | Commit | Records | Conversion (s) | Faster than first row |\n| --- | --- | --- | --- | --- |')
for version, c, n, s in table:
    print(f'| {version} | {c} | {n:,} | {s:.1f} | {base / s:.1f}x |')
