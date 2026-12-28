# Results

## XML parsing against conversion (parse_split)

| host | label | typeguard | files | MB | XML parse (build tree) s | conversion s | XML parse (build tree) share | extraction | mapping | visit reconcile | type checking | date parsing | other |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Apple M3, 8 cores | bench-all-fixes-2432839 | off | 117 | 628.6 | 5.92 | 75.0 | 7.9% | 47% | 4% | 0% | 0% | 18% | 31% |
| Apple M3, 8 cores | bench-published-177f1be | off | 117 | 628.6 | 5.86 | 437.2 | 1.3% | 64% | 2% | 0% | 0% | 11% | 23% |
| Apple M3, 8 cores | bench-published-177f1be | on | 117 | 628.6 | 5.86 | 938.6 | 0.6% | 25% | 1% | 0% | 45% | 3% | 26% |
| Apple M3, 8 cores | bench-speedups-c080e20 | off | 117 | 628.6 | 5.88 | 139.8 | 4.2% | 47% | 3% | 0% | 0% | 20% | 30% |
| Apple M3, 8 cores | domain-first | off | 33 | 257.6 | 2.40 | 22.0 | 10.9% | 46% | 4% | 0% | 0% | 17% | 32% |
| Apple M3, 8 cores | original | off | 33 | 257.6 | 2.43 | 122.7 | 2.0% | 64% | 2% | 0% | 0% | 11% | 23% |
| Apple M3, 8 cores | original | on | 33 | 257.6 | 2.39 | 261.2 | 0.9% | 25% | 1% | 0% | 45% | 3% | 26% |
| Apple M3, 8 cores | speedups | off | 33 | 257.6 | 2.36 | 39.7 | 5.9% | 47% | 3% | 0% | 0% | 20% | 30% |

Stage columns are medians across files of shares from a profiled run; extraction includes the lxml parse and XPath calls.

## Bytes against work (narrative_sweep)

| host | label | target share | files | MB | narrative | records | XML parse (build tree) s | conversion s | Go s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Apple M3, 8 cores | p20 | 0.00 | 33 | 153.0 | 16% | 124095 | 0.80 | 21.6 |  |
| Apple M3, 8 cores | p20 | 0.30 | 33 | 184.0 | 30% | 124095 | 0.98 | 21.7 |  |
| Apple M3, 8 cores | p20 | 0.50 | 33 | 257.6 | 50% | 124095 | 1.47 | 22.3 |  |
| Apple M3, 8 cores | p20 | 0.60 | 33 | 322.0 | 60% | 124095 | 1.62 | 23.0 |  |

## Spark design on one machine (step1_spark_design)

| host | variant | package | type checking | files | MB | cores | batch | seconds | of which maps | MB/s | records |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Apple M3, 8 cores | A | 177f1be | on | 33 | 257.6 | 8 | 1 | 84.6 | 2.3 | 3.05 | 128197 |
| Apple M3, 8 cores | B | 177f1be | on | 33 | 257.6 | 8 | 1 | 136.1 | 2.3 | 1.89 | 128197 |
| Apple M3, 8 cores | C | 177f1be | on | 33 | 257.6 | 8 | 1 | 141.1 | 2.3 | 1.83 | 128197 |
| Apple M3, 8 cores | D | 177f1be | on | 33 | 257.6 | 8 | 1 | 462.3 | 2.5 | 0.56 | 128197 |
| Apple M3, 8 cores | E | 177f1be | on | 33 | 257.6 | 8 | 1 | 134.8 | 2.4 | 1.91 | 128197 |
| Apple M3, 8 cores | F | 177f1be | on | 33 | 257.6 | 8 | 32 | 393.8 | 2.2 | 0.65 | 128197 |
| Apple M3, 8 cores | G | 177f1be | on | 33 | 257.6 | 8 | 32 | 117.5 | 2.3 | 2.19 | 128197 |
| Apple M3, 8 cores | A | 2432839 | off | 33 | 257.6 | 8 | 1 | 10.2 | 2.2 | 25.36 | 128197 |
| Apple M3, 8 cores | B | 2432839 | off | 33 | 257.6 | 8 | 1 | 37.0 | 2.2 | 6.97 | 128197 |
| Apple M3, 8 cores | C | 2432839 | off | 33 | 257.6 | 8 | 1 | 44.2 | 2.3 | 5.83 | 128197 |
| Apple M3, 8 cores | E | 2432839 | off | 33 | 257.6 | 8 | 1 | 37.4 | 2.4 | 6.89 | 128197 |
| Apple M3, 8 cores | JA | 2e4c43f |  | 33 | 257.6 | 8 | 1 | 3.9 | 0.0 | 65.36 | 128197 |
| Apple M3, 8 cores | JB | 2e4c43f |  | 33 | 257.6 | 8 | 1 | 9.2 | 0.0 | 28.13 | 128197 |
| Apple M3, 8 cores | JC | 2e4c43f |  | 33 | 257.6 | 8 | 1 | 17.1 | 0.0 | 15.10 | 128197 |
| Apple M3, 8 cores | JE | 2e4c43f |  | 33 | 257.6 | 8 | 1 | 10.7 | 0.0 | 24.17 | 128197 |

A multiprocessing baseline; B plain Spark; C with the EAV pivot; D with per-batch rebuilds; E typed per-table outputs from a persisted RDD. JA, JB, JC and JE are the same designs with the Java converter, whose maps are made before timing starts.

