"""Write experiment results as CSV rows that carry the machine and code versions
they were measured with, so results from different machines can be compared.

results/<experiment>.csv holds the latest result for each configuration, not a history:
writing a configuration's rows replaces the rows already there for that configuration.
git keeps the earlier versions."""
import csv, datetime, os, platform, subprocess

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))


def _git_head(path):
    try:
        return subprocess.run(['git', '-C', path, 'rev-parse', '--short', 'HEAD'],
                              capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        return ''


def machine(src=None):
    """Description of the machine and the conversion package version."""
    cpu = platform.processor() or platform.machine()
    try:
        if platform.system() == 'Darwin':
            cpu = subprocess.run(['sysctl', '-n', 'machdep.cpu.brand_string'], capture_output=True, text=True).stdout.strip() or cpu
        elif os.path.exists('/proc/cpuinfo'):
            for line in open('/proc/cpuinfo'):
                if line.startswith('model name'):
                    cpu = line.split(':', 1)[1].strip(); break
    except Exception:
        pass
    return {
        'timestamp': datetime.datetime.now().isoformat(timespec='seconds'),
        # a machine description, not the host name, so result files can be published;
        # BENCH_HOST overrides it, e.g. to tell apart two machines of the same kind
        'host': os.environ.get('BENCH_HOST') or f'{cpu}, {os.cpu_count()} cores',
        'os': f'{platform.system()} {platform.release()}',
        'cpu': cpu,
        'cores': os.cpu_count(),
        'python': platform.python_version(),
        'package_commit': _git_head(os.path.join(src, '..')) if src else '',
    }


def write(experiment, rows, src=None, config=()):
    """Write rows (dicts) to results/<experiment>.csv with machine columns added.

    config names the row columns that, with the host and the package commit, identify a
    configuration. Rows already in the file for a configuration in rows are replaced;
    rows for other configurations are kept."""
    if not rows:
        return None
    m = machine(src)
    new_rows = [{**r, **m} for r in rows]
    key_cols = tuple(config) + ('host', 'package_commit')
    key = lambda r: tuple(str(r.get(k, '')) for k in key_cols)
    replaced = {key(r) for r in new_rows}
    # RESULTS_DIR redirects results, e.g. for tests, away from the committed results/ folder
    path = os.path.join(os.environ.get('RESULTS_DIR') or os.path.join(ROOT, 'results'), f'{experiment}.csv')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    old_rows, old_fields = [], []
    if os.path.exists(path):
        with open(path, newline='') as f:
            rd = csv.DictReader(f)
            old_fields = rd.fieldnames or []
            old_rows = [r for r in rd if key(r) not in replaced]
    fields = list(new_rows[0].keys()) + [k for k in old_fields if k not in new_rows[0]]
    with open(path, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        w.writeheader()
        w.writerows(old_rows + new_rows)
    return path
