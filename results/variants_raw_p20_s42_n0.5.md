# Package variants on raw_p20_s42_n0.5

33 documents, 257.6 MB, one core. Conversion is the unprofiled total over all documents; stage shares come from a profiled run, weighted by each document's conversion time.

| Variant | Package commit | Type checking | Records | Mean conversion (s) | Repeats (s) | Faster than first row | XML parse | Extraction | Mapping | Visit reconcile | Type checking | Date parsing | Other |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| bench-published-177f1be | 177f1be | on | 124,095 | 257.6 | 256.6 / 257.7 / 258.4 | 1.0x | 0.9% | 25.5% | 0.7% | 0.1% | 44.5% | 3.4% | 25.7% |
| bench-published-177f1be | 177f1be | off | 124,095 | 119.0 | 119.0 / 119.0 / 118.9 | 2.2x | 2.0% | 64.2% | 2.3% | 0.3% | 0.0% | 10.6% | 22.7% |
| bench-speedups-c080e20 | c080e20 | off | 124,095 | 38.7 | 38.7 / 38.7 / 38.6 | 6.7x | 6.1% | 47.6% | 3.2% | 0.1% | 0.0% | 20.2% | 28.8% |
| bench-all-fixes-2432839 | 2432839 | off | 124,095 | 21.0 | 21.0 / 20.9 / 21.0 | 12.3x | 11.3% | 47.4% | 4.0% | 0.2% | 0.0% | 17.5% | 31.0% |

Every variant produced the same number of records.
