# Results

## XML parsing against conversion (parse_split)

| host | label | typeguard | files | MB | XML parse (build tree) s | conversion s | XML parse (build tree) share | extraction | mapping | visit reconcile | type checking | date parsing | other |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Apple M3, 8 cores | bench-all-fixes-2432839 | off | 150 | 886.2 | 8.28 | 96.0 | 8.6% | 47% | 4% | 0% | 0% | 18% | 31% |
| Apple M3, 8 cores | bench-published-177f1be | off | 150 | 886.2 | 8.22 | 556.2 | 1.5% | 64% | 2% | 0% | 0% | 11% | 23% |
| Apple M3, 8 cores | bench-published-177f1be | on | 150 | 886.2 | 8.23 | 1196.2 | 0.7% | 25% | 1% | 0% | 45% | 3% | 26% |
| Apple M3, 8 cores | bench-speedups-c080e20 | off | 150 | 886.2 | 8.25 | 178.5 | 4.6% | 47% | 3% | 0% | 0% | 20% | 29% |

Stage columns are medians across files of shares from a profiled run; extraction includes the lxml parse and XPath calls.

## Bytes against work (narrative_sweep)

| host | label | target share | files | MB | narrative | records | XML parse (build tree) s | conversion s | Go s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Apple M3, 8 cores | p20 | 0.00 | 33 | 153.0 | 16% | 124095 | 0.80 | 21.6 |  |
| Apple M3, 8 cores | p20 | 0.30 | 33 | 184.0 | 30% | 124095 | 0.98 | 21.7 |  |
| Apple M3, 8 cores | p20 | 0.50 | 33 | 257.6 | 50% | 124095 | 1.47 | 22.3 |  |
| Apple M3, 8 cores | p20 | 0.60 | 33 | 322.0 | 60% | 124095 | 1.62 | 23.0 |  |

