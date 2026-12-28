# Java port on raw_p20_s42_n0.5

33 documents, 257.6 MB, one core, type checking off. Mean of the repeats. Java times include reading files, writing records as text, and warm-up; Python times do not include reading or writing.

| Version | Commit | Records | Conversion (s) | Faster than first row |
| --- | --- | --- | --- | --- |
| Python, original | 177f1be | 128,197 | 122.7 | 1.0x |
| Python, speedups | c080e20 | 128,197 | 39.7 | 3.1x |
| Python, domain-first | 2432839 | 128,197 | 22.0 | 5.6x |
| Java, extract first | 2e4c43f | 128,197 | 10.6 | 11.6x |
| Java, domain first | 2e4c43f | 128,197 | 8.1 | 15.1x |
