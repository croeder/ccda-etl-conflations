33 documents: DuckDB 128,197 records, Spark 128,197, identical 128,197, missing 0, extra 0

33 documents, 8 cores, median of 3 after the first. Starting Spark takes 3.9 s and filling staging with it 13.3 s the first time, then 11.7 s.

Staging to OMOP, 1 times the documents: 153,729 staged events, 128,197 records.

| Seconds | First | Later |
| --- | --- | --- |
| DuckDB | 0.6 | 0.5 |
| Spark | 13.2 | 7.5 |
