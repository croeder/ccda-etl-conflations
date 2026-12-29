# Every run of the Spark designs, 33 documents (raw_p20_s42_n0.5)

Run on December 28, 2026, on an 8-core Apple M3, with the OHDSI vocabulary release of August 29, 2026. Every run produced 128,197 records. The designs are defined under "The `step1` variants" in the README. Copied from the run logs, because `step1_spark_design.csv` keeps only the latest run of each configuration.

"Original Python" is package commit 177f1be with type checking on. "Polished Python" is 2432839 with it off. "Polished Java" is ccda2omop-java 2e4c43f. F and G used batches of 32 documents. The average leaves out the time spent building concept maps, which the Java runs do before timing starts.

| Version | Design | Seconds, each run | Of which maps | Average without maps |
| --- | --- | --- | --- | --- |
| Original Python | A | 84.6 | 2.3 | 82.3 |
| Original Python | B | 136.1 | 2.3 | 133.8 |
| Original Python | C | 141.1, 135.8, 133.5 | 2.3, 2.3, 2.2 | 134.5 |
| Original Python | D | 462.3 | 2.5 | 459.8 |
| Original Python | E | 134.8, 126.6, 126.9 | 2.4, 2.3, 2.2 | 127.1 |
| Original Python | F | 393.8 | 2.2 | 391.6 |
| Original Python | G | 117.5 | 2.3 | 115.2 |
| Polished Python | A | 10.8, 10.0, 10.2 | 2.3, 2.3, 2.2 | 8.1 |
| Polished Python | B | 36.2, 36.2, 37.0 | 2.2, 2.2, 2.2 | 34.3 |
| Polished Python | C | 41.4, 42.4, 44.2 | 2.2, 2.2, 2.3 | 40.4 |
| Polished Python | E | 36.6, 35.8, 37.4 | 2.3, 2.2, 2.4 | 34.3 |
| Polished Java | A | 3.6, 3.5, 3.9 | not timed | 3.7 |
| Polished Java | B | 8.9, 9.2, 9.2 | not timed | 9.1 |
| Polished Java | C | 16.1, 17.0, 17.1 | not timed | 16.7 |
| Polished Java | E | 9.6, 9.8, 10.7 | not timed | 10.0 |
