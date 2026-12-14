"""Conflation: bytes taken as a measure of work.

Pads the same documents' narrative (<section>/<text>) to several shares of the file
and times XML parsing and conversion at each. The coded entries are identical at
every share, so any change in conversion time comes from the extra bytes alone.

usage: python3 experiments/narrative_sweep.py --src <package src> --raw <dir of unpadded xml>
            [--shares 0,0.3,0.5] [--concept CONCEPT.csv] [--go <ccda2omop binary>] [--label name]
A share of 0 means the documents as generated (Synthea's own narrative, about 15%).
"""
import argparse, os, shutil, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'lib'))
import bench_common as bc
import results

ap = argparse.ArgumentParser()
ap.add_argument('--src', required=True)
ap.add_argument('--raw', required=True)
ap.add_argument('--shares', default='0,0.3,0.5')
ap.add_argument('--concept')
ap.add_argument('--go', help='path to a ccda2omop binary to time as well')
ap.add_argument('--label', default='')
a = ap.parse_args()

from lxml import etree
LD = bc.load_package(a.src)
raw = bc.list_files(a.raw)
maps = bc.build_maps(raw, a.concept)
NS = {'h': 'urn:hl7-org:v3'}


def narrative_share(text):
    t = etree.fromstring(text.encode('utf-8'))
    full = len(etree.tostring(t))
    return sum(len(etree.tostring(x)) for x in t.xpath('//h:section/h:text', namespaces=NS)) / full if full else 0


rows = []
for share in [float(s) for s in a.shares.split(',')]:
    d = a.raw.rstrip('/') + (f'_n{share}' if share > 0 else '')
    if share > 0 and not os.path.isdir(d):
        subprocess.run([sys.executable, os.path.join(HERE, '..', 'scripts', 'pad_narrative.py'), a.raw, d, '--share', str(share)], check=True)
    for f in bc.list_files(d):
        text = bc.read_text(f)
        mb = len(text.encode('utf-8')) / 1e6
        t = time.perf_counter(); etree.fromstring(text.encode('utf-8')); parse_s = time.perf_counter() - t
        t = time.perf_counter(); n = sum(1 for _ in bc.convert_text(LD, text, f, maps)); conv_s = time.perf_counter() - t
        go_s = ''
        if a.go:
            with tempfile.TemporaryDirectory() as tin, tempfile.TemporaryDirectory() as tout:
                shutil.copy(f, tin)
                cmd = [a.go, '-input', tin, '-output', tout, '-workers', '1'] + (['-concept', a.concept] if a.concept else [])
                t = time.perf_counter(); subprocess.run(cmd, capture_output=True); go_s = round(time.perf_counter() - t, 3)
        row = {'label': a.label, 'inputs': os.path.basename(os.path.normpath(a.raw)), 'target_share': share, 'file': os.path.basename(f), 'MB': round(mb, 3),
               'narrative_share': round(narrative_share(text), 3), 'records': n,
               'xml_parse_s': round(parse_s, 4), 'conversion_s': round(conv_s, 3), 'go_s': go_s}
        rows.append(row)
        print(f"share {share:4.2f}  {row['file'][:36]:36s} {mb:7.2f} MB  narrative {100 * row['narrative_share']:4.1f}%  "
              f"parse {parse_s:6.3f}s  convert {conv_s:7.2f}s  records {n}" + (f"  go {go_s}s" if a.go else ''), flush=True)

print('results:', results.write('narrative_sweep', rows, a.src, config=('inputs', 'target_share')))
