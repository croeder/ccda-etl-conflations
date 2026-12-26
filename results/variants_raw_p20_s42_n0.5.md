# Package variants on raw_p20_s42_n0.5

33 documents, 257.6 MB, one core. Conversion is the unprofiled total over all documents; stage shares come from a profiled run, weighted by each document's conversion time.

| Package branch | Package commit | Type checking | Records | Mean conversion (s) | Repeats (s) | Faster than first row | XML parse (build tree) | Extraction | Mapping | Visit reconcile | Type checking | Date parsing | Other |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| original | 177f1be | on | 124,095 | 263.5 | 263.2 / 263.9 / 263.4 | 1.0x | 1.0% | 25.8% | 0.7% | 0.1% | 44.3% | 3.5% | 25.6% |
| original | 177f1be | off | 124,095 | 119.1 | 119.0 / 119.2 / 119.3 | 2.2x | 2.0% | 64.2% | 2.3% | 0.3% | 0.0% | 10.5% | 22.7% |
| speedups | c080e20 | off | 124,095 | 38.9 | 39.0 / 38.8 / 38.9 | 6.8x | 6.0% | 47.6% | 3.1% | 0.1% | 0.0% | 20.1% | 29.0% |
| domain-first | 2432839 | off | 124,095 | 20.8 | 20.9 / 20.8 / 20.8 | 12.6x | 11.2% | 47.3% | 4.0% | 0.2% | 0.0% | 17.5% | 31.0% |

Every variant produced the same number of records.
