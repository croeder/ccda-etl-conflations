# Package variants on raw_p20_s42_n0.5

33 documents, 257.6 MB, one core. Conversion is the unprofiled total over all documents; stage shares come from a profiled run, weighted by each document's conversion time.

| Package branch | Package commit | Type checking | Records | Mean conversion (s) | Mean CPU (s) | Repeats (s) | Faster than first row | XML parse (build tree) | Extraction | Mapping | Visit reconcile | Type checking | Date parsing | Other |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| original | 177f1be | on | 128,197 | 261.2 | 259.4 | 260.9 / 260.5 / 262.1 | 1.0x | 0.9% | 25.6% | 0.7% | 0.2% | 44.6% | 3.4% | 25.5% |
| original | 177f1be | off | 128,197 | 122.7 | 121.5 | 122.7 / 123.0 / 122.5 | 2.1x | 2.0% | 63.9% | 2.3% | 0.6% | 0.0% | 10.5% | 22.7% |
| speedups | c080e20 | off | 128,197 | 39.7 | 39.2 | 39.8 / 39.8 / 39.7 | 6.6x | 5.9% | 47.3% | 3.2% | 0.6% | 0.0% | 20.2% | 28.8% |
| domain-first | 2432839 | off | 128,197 | 22.0 | 21.5 | 22.0 / 22.0 / 21.9 | 11.9x | 10.9% | 46.7% | 3.9% | 1.1% | 0.0% | 17.5% | 30.8% |

Every variant produced the same number of records.
