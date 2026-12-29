# Staging to OMOP in DuckDB and Spark, with the staging tables repeated

Run on December 28 and 29, 2026, on an 8-core Apple M3 with 16 GB of memory, on the 33 documents (raw_p20_s42_n0.5), with the OHDSI vocabulary release of August 29, 2026. Both engines used 8 cores. Copied from three runs of `experiments/staged_spark.py time`.

| Copies | Source XML it stands for | Staged events | Records | DuckDB, first / later (s) | Spark, first / later (s) |
| --- | --- | --- | --- | --- | --- |
| 1 | 0.26 GB | 153,729 | 128,197 | 0.6 / 0.5 | 13.2 / 7.5 |
| 10 | 2.6 GB | 1,537,290 | 1,281,970 | 2.6 / 2.4 | 24.2 / 20.2 |
| 40 | 10.3 GB | 6,149,160 | 5,127,880 | 8.3 / 12.8 | 67.1 / 57.1 |

Times are from staging tables to OMOP tables on disk, and leave out starting Spark (3 to 5 s). "Later" is the median of three runs for 1 copy, and one run for 10 and 40. Spark had 3 GB of driver memory for 1 copy and 6 GB for 10 and 40.

The records of the two engines were compared field by field for 1 copy, and by row count and a hash of every row for 40 copies. They were identical. The records for 10 copies were not compared.

The copies repeat the same documents with new document, event and patient ids. They show how the SQL grows, not how it does on more varied data.
