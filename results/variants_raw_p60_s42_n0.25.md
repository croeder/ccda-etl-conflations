# Package variants on raw_p60_s42_n0.25

117 documents, 628.6 MB, one core. Conversion is the unprofiled total over all documents; stage shares come from a profiled run, weighted by each document's conversion time.

| Package branch | Package commit | Type checking | Records | Mean conversion (s) | Repeats (s) | Faster than first row | XML parse (build tree) | Extraction | Mapping | Visit reconcile | Type checking | Date parsing | Other |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| bench-published-177f1be | 177f1be | on | 460,120 | 938.6 | 938.3 / 938.5 / 939.0 | 1.0x | 0.6% | 25.4% | 0.7% | 0.1% | 44.8% | 3.4% | 25.5% |
| bench-published-177f1be | 177f1be | off | 460,120 | 437.2 | 437.2 / 437.2 / 437.4 | 2.1x | 1.3% | 64.3% | 2.3% | 0.3% | 0.0% | 10.7% | 22.5% |
| bench-speedups-c080e20 | c080e20 | off | 460,120 | 139.8 | 139.6 / 139.9 / 140.1 | 6.7x | 4.2% | 47.7% | 3.2% | 0.1% | 0.0% | 20.3% | 28.8% |
| bench-all-fixes-2432839 | 2432839 | off | 460,120 | 75.0 | 75.4 / 74.9 / 74.8 | 12.5x | 7.9% | 47.6% | 4.0% | 0.2% | 0.0% | 17.9% | 30.3% |

Every variant produced the same number of records.
