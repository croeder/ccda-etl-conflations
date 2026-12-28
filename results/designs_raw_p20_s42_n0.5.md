# Every run of the Spark designs, 33 documents (raw_p20_s42_n0.5)

Run on December 27, 2026, on an 8-core Apple M3. Every run produced 124,095 records. The designs are defined under "The `step1` variants" in the README. Copied from the run logs, because `step1_spark_design.csv` keeps only the latest run of each configuration.

"Original Python" is package commit 177f1be with type checking on. "Polished Python" is 2432839 with it off. "Polished Java" is ccda2omop-java 2e4c43f. The average leaves out the time spent building concept maps, which the Java runs do before timing starts.

| Version | Design | Seconds, each run | Of which maps | Average without maps |
| --- | --- | --- | --- | --- |
| Original Python | A | 103.0 | 2.3 | 100.7 |
| Original Python | B | 149.4, 173.7, 150.8 | 2.4, 2.3, 2.4 | 155.6 |
| Original Python | C | 174.9, 206.7, 195.6 | 2.3, 2.3, 2.2 | 190.1 |
| Original Python | D | 461.7 | 2.6 | 459.1 |
| Original Python | E | 137.1, 167.3, 150.6 | 2.4, 2.3, 2.3 | 149.3 |
| Original Python | F | 378.4, 375.7 | 2.2, 2.2 | 374.9 |
| Original Python | G | 129.1, 131.8 | 2.2, 2.2 | 128.2 |
| Polished Python | A | 13.7, 12.4, 14.2 | 2.4, 2.3, 2.3 | 11.1 |
| Polished Python | B | 45.5, 42.7, 51.9 | 2.2, 2.5, 2.2 | 44.4 |
| Polished Python | C | 49.9, 48.9, 55.0 | 2.3, 2.2, 2.3 | 49.0 |
| Polished Python | E | 39.5, 43.1, 47.7 | 2.2, 2.3, 2.5 | 41.1 |
| Polished Java | A | 4.1, 4.5, 4.7 | not timed | 4.4 |
| Polished Java | B | 10.2, 10.8, 12.0 | not timed | 11.0 |
| Polished Java | C | 22.0, 19.7, 22.8 | not timed | 21.5 |
| Polished Java | E | 12.1, 15.4, 13.9 | not timed | 13.8 |

The letter's times for B, F and G come from a separate `make batching` run on December 26, 2026, and are not included here.
