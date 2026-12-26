# Results

## XML parsing against conversion (parse_split)

| host | label | typeguard | files | MB | XML parse (build tree) s | conversion s | XML parse (build tree) share | extraction | mapping | visit reconcile | type checking | date parsing | other |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Apple M3, 8 cores | bench-all-fixes-2432839 | off | 117 | 628.6 | 5.92 | 75.0 | 7.9% | 47% | 4% | 0% | 0% | 18% | 31% |
| Apple M3, 8 cores | bench-published-177f1be | off | 117 | 628.6 | 5.86 | 437.2 | 1.3% | 64% | 2% | 0% | 0% | 11% | 23% |
| Apple M3, 8 cores | bench-published-177f1be | on | 117 | 628.6 | 5.86 | 938.6 | 0.6% | 25% | 1% | 0% | 45% | 3% | 26% |
| Apple M3, 8 cores | bench-speedups-c080e20 | off | 117 | 628.6 | 5.88 | 139.8 | 4.2% | 47% | 3% | 0% | 0% | 20% | 30% |
| Apple M3, 8 cores | domain-first | off | 33 | 257.6 | 2.33 | 20.8 | 11.2% | 46% | 4% | 0% | 0% | 17% | 32% |
| Apple M3, 8 cores | original | off | 33 | 257.6 | 2.39 | 119.1 | 2.0% | 64% | 2% | 0% | 0% | 11% | 23% |
| Apple M3, 8 cores | original | on | 33 | 257.6 | 2.50 | 263.5 | 1.0% | 25% | 1% | 0% | 44% | 3% | 26% |
| Apple M3, 8 cores | speedups | off | 33 | 257.6 | 2.35 | 38.9 | 6.0% | 47% | 3% | 0% | 0% | 20% | 30% |

Stage columns are medians across files of shares from a profiled run; extraction includes the lxml parse and XPath calls.

## Bytes against work (narrative_sweep)

| host | label | target share | files | MB | narrative | records | XML parse (build tree) s | conversion s | Go s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Apple M3, 8 cores | p20 | 0.00 | 33 | 153.0 | 16% | 124095 | 0.80 | 21.6 |  |
| Apple M3, 8 cores | p20 | 0.30 | 33 | 184.0 | 30% | 124095 | 0.98 | 21.7 |  |
| Apple M3, 8 cores | p20 | 0.50 | 33 | 257.6 | 50% | 124095 | 1.47 | 22.3 |  |
| Apple M3, 8 cores | p20 | 0.60 | 33 | 322.0 | 60% | 124095 | 1.62 | 23.0 |  |

## Spark design on one machine (step1_spark_design)

| host | variant | files | MB | cores | batch | seconds | MB/s | records |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Apple M3, 8 cores | B | 33 | 257.6 | 8 | 1000 | 127.0 | 2.03 | 124095 |
| Apple M3, 8 cores | F | 33 | 257.6 | 8 | 32 | 369.9 | 0.7 | 124095 |
| Apple M3, 8 cores | G | 33 | 257.6 | 8 | 32 | 115.3 | 2.23 | 124095 |

A multiprocessing baseline; B plain Spark; C with the EAV pivot; D with per-batch rebuilds; E typed per-table outputs from a persisted RDD.

