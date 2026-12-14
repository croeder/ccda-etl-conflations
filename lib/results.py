"""Write experiment results as CSV rows that carry the machine and code versions
they were measured with, so results from different machines can be compared."""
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


def write(experiment, rows, src=None):
    """Append rows (dicts) to results/<experiment>.csv with machine columns added."""
    if not rows:
        return None
    m = machine(src)
    path = os.path.join(ROOT, 'results', f'{experiment}.csv')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fields = list(rows[0].keys()) + [k for k in m if k not in rows[0]]
    new = not os.path.exists(path)
    with open(path, 'a', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        if new:
            w.writeheader()
        for r in rows:
            w.writerow({**r, **m})
    return path
