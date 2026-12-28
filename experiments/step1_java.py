"""Step 1 with the Java port of the conversion package (ccda2omop-java), on the same documents.

Runs ccda2omop.spark.Step1 for variants A, B, C and E of step1_spark_design.py and records them as
JA, JB, JC and JE. The Java converter checks the domain before extracting other fields, so its
Python counterpart is the domain-first branch with type checking off. Each variant gets its own
JVM, so none is warmed up by the one before it.

The lookup files are made before the timing starts; the Python variants build their maps inside
it and report that part as maps_s.

usage: python3 experiments/step1_java.py --java-repo <ccda2omop-java> --xml <dir> --concept <CONCEPT.csv>
                              [--cores N] [--variants ABCE] [--out DIR]
"""
import argparse, csv, os, shutil, subprocess, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'lib'))
import results as res

ap = argparse.ArgumentParser()
ap.add_argument('--java-repo', required=True)
ap.add_argument('--xml', required=True)
ap.add_argument('--concept', required=True)
ap.add_argument('--cores', type=int, default=os.cpu_count())
ap.add_argument('--variants', default='ABCE')
ap.add_argument('--out', default='/tmp/step1_java_out')
ap.add_argument('--driver-memory', default='4g')
args = ap.parse_args()

import pyspark
repo = os.path.abspath(args.java_repo)
spark_home = os.path.dirname(pyspark.__file__)
env = {**os.environ, 'SPARK_HOME': spark_home}
for script in ('build.sh', 'spark/build.sh'):
    subprocess.run([os.path.join(repo, script)], check=True, env=env)

maps = os.path.join(args.out, 'maps')
subprocess.run([sys.executable, os.path.join(repo, 'tools', 'make_maps.py'), args.xml, maps, args.concept], check=True)

rows = []
inputs = os.path.basename(os.path.normpath(args.xml))
for v in args.variants:
    out_csv = os.path.join(args.out, f'J{v}.csv')
    if os.path.exists(out_csv):
        os.remove(out_csv)
    subprocess.run([os.path.join(spark_home, 'bin', 'spark-submit'), '--master', f'local[{args.cores}]',
                    '--driver-memory', args.driver_memory, '--class', 'ccda2omop.spark.Step1',
                    os.path.join(repo, 'build', 'ccda2omop-spark.jar'),
                    '--xml', args.xml, '--config', os.path.join(repo, 'config', 'metadata.json'),
                    '--codemap', os.path.join(maps, 'codemap.csv'), '--partner', os.path.join(maps, 'partner.csv'),
                    '--mspi', os.path.join(maps, 'mspi.csv'), '--cores', str(args.cores), '--variants', v,
                    '--out', args.out, '--results', out_csv], check=True, env=env)
    with open(out_csv, newline='') as f:
        rows += [{'inputs': inputs, **r, 'typeguard': '', 'maps_s': 0.0} for r in csv.DictReader(f)]
    shutil.rmtree(os.path.join(args.out, f'J{v}'), ignore_errors=True)

print('results:', res.write('step1_spark_design', rows, os.path.join(repo, 'src'),
                            config=('inputs', 'variant', 'cores_used', 'batch', 'typeguard')))
