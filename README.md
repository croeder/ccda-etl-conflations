# ccda-etl-conflations

Repeatable experiments that separate factors often run together when C-CDA to OMOP ETL performance is discussed. Each experiment changes one factor and holds the others fixed, on synthetic documents anyone can regenerate, so the results don't depend on access to a particular cluster or dataset.

## TL;DR: the timing table in the letter

This reproduces the table in the letter to the editor of *JAMIA* about "Engineering the missing middle" ([doi:10.1093/jamia/ocag193](https://doi.org/10.1093/jamia/ocag193)).

You need Python 3.10 or later, Java 17 or later, and `CONCEPT.csv` from Athena. [Getting the vocabulary](#getting-the-vocabulary) says how to download it. Then:

```
git clone https://github.com/croeder/ccda-etl-conflations
cd ccda-etl-conflations
make variants PATIENTS=20 PAD=0.5 CONCEPT_CSV=/your/path/CONCEPT.csv
```

With these settings `make` downloads the letter's 33 documents from [the release](https://github.com/croeder/ccda-etl-conflations/releases/tag/p20-s42-2026-12-14).

The times are written to `results/variants_raw_p20_s42_n0.5.md`. The letter uses three of its rows: "original" with type checking on, "speedups", and "domain-first". Times vary by machine; the ratios should be similar.

To check that the versions produce identical records, run `make records` with the same settings. For the letter's Spark timings, run `make batching` with them.

The conversion needs the real vocabulary, because a code's domain decides which entries are kept and which are skipped. `make` stops if it has none.

## The conflations

| Conflation | Experiment | Held fixed | Reports | Status |
| --- | --- | --- | --- | --- |
| **Treating "XML parsing" as one step.** It is two: building a tree in memory from the file, then extracting data from that tree. Of the two, extraction takes far longer. | `parse-split`: [parse_split.py](experiments/parse_split.py) | documents, rules, maps | XML parse time alone against conversion; profiled shares for extraction, mapping, visit reconciliation, type checking, date parsing | done |
| **Assuming a file twice as big takes twice as long to convert.** A C-CDA file holds coded entries, which become OMOP records, and narrative, which is text for people to read. The converter's work comes mainly from the coded entries, so a file can be much bigger without being much more work. In our run, files 2.1 times as big took 6% longer to convert. | `narrative`: [narrative_sweep.py](experiments/narrative_sweep.py) | coded entries | parse and conversion time as narrative grows from Synthea's own to 30% and 50% of each file | done |
| **Blaming the conversion code for a slow pipeline.** Time also goes to what surrounds it: starting Spark, reshaping records, and repeating setup for every batch. | `step1`: [step1_spark_design.py](experiments/step1_spark_design.py) | data, code, cores | wall time and MB/s for seven ways of running the same conversion, from a plain Python process pool to the production Spark design; defined in [The `step1` variants](#the-step1-variants) | done |
| **Counting safety checks as conversion work.** The published package checks argument types on every call while it runs. Turning that off made it 2.1 times faster, with the same number of records. | `parse-split`, run with and without `--no-typeguard`: [parse_split.py](experiments/parse_split.py) | documents, rules, maps, package version | conversion time with type checking on and off | done |

## The two meanings of "parsing" in `parse-split`

People often say "XML parsing" for everything between opening a C-CDA file and having its data in hand. That covers two steps, which `parse-split` keeps apart:

1. **XML parsing (building the tree).** lxml reads the document's text and builds an `etree`, a tree of elements in memory. It knows XML syntax but nothing about C-CDA or OMOP, and no OMOP field has been filled in yet.
2. **Extraction (reading from the tree).** The conversion package runs XPath queries against that tree to find the values each OMOP field needs, such as a code, a date or a patient id.

In this repo "XML parsing" always means step 1 only. The package's module for step 2 is named `data_driven_parse`, but its work is extraction. "Date parsing" is separate from both: it turns a date string, already extracted, into a date value.

The reported `extraction` share includes the package's own tree building, because cProfile counts lxml's time in the Python function that called it. The separate XML parse time is measured directly, outside the conversion, so the two columns can't be added.

## Which experiment measures each speedup

Four changes make the conversion package faster. Each is measured by comparing branches of [croeder/CCDA_OMOP_Conversion_Package](https://github.com/croeder/CCDA_OMOP_Conversion_Package):

- `original`: the package as published.
- `speedups`: `original`, plus changes 2 and 3 below.
- `domain-first`: `speedups`, plus change 4.

Changes 2 to 4 are compared with type checking off in both branches. `make variants` runs the `parse-split` experiment on all three branches and writes the times to `results/variants_<documents>.md`. A fifth change is to the Spark job, not the package, so it compares `step1` variants instead; `make report` writes those times to `results/REPORT.md`.

`make records` checks that none of changes 1 to 4 alters the output. It converts the same documents with each branch, compares every field of every record by value and type, and writes the result to `results/records_<documents>.md`: [33 documents, 128,197 records](results/records_raw_p20_s42_n0.5.md).

| Speedup | Experiment | Compares branches |
| --- | --- | --- |
| 1. Runtime type checking off | `parse-split` | "original" with type checking on, "original" with it off |
| 2. Unused log messages not built<br>3. Each XPath compiled once | `parse-split` | "original", "speedups" (2 and 3 are measured together) |
| 4. Domain checked before other fields are extracted | `parse-split` | "speedups", "domain-first" |
| 5. Each Spark batch spread across the cores | `step1` | none: variant F (one core per batch), variant G (all cores) |

## Python, Java and a staging layer, compared

Every version below converts the same 33 documents (258 MB) and produces the same 128,197 records, compared field by field. The vocabulary is the OHDSI release of August 29, 2026.

A first run starts from the source documents. A vocabulary re-run repeats the conversion after a new vocabulary release. Only the staging layer can skip the documents on a re-run.

| Version | Cores | First run | Vocabulary re-run | Command |
| --- | --- | --- | --- | --- |
| Python package, unchanged | 1 | 261.2 s | same | `make variants` |
| Python package, all four changes | 1 | 22.0 s | same | `make variants` |
| Java port | 1 | 8.1 s | same | `make java` |
| Staging layer, DuckDB | 1 | 5.1 s | 0.5 s | `make staged` |
| Python package, all four changes, on Spark | 8 | 34.3 s | same | `make designs` |
| Java port, on Spark | 8 | 9.1 s | same | `make designs` |
| Staging layer, Spark | 8 | 30.4 s | 17.1 s | `make staged-spark` |

Give each command the same settings:

```
make staged PATIENTS=20 PAD=0.5 CONCEPT_CSV=/your/path/CONCEPT.csv
```

`make designs` also times both converters on 8 cores without Spark. [The `step1` variants](#the-step1-variants) describes the designs it runs.

The times are not measured in exactly the same way:

- **Output.** The Spark versions write Parquet files and DuckDB writes to a database. The one-core Python package keeps its records in memory. The one-core Java time includes reading the files and writing the records as text.
- **Vocabulary maps.** The Python Spark time leaves out about 2 s spent building the maps. The Java maps are made before its timing starts.
- **Spark staging.** The times come from one run, and include starting Spark.

| Code | Where |
| --- | --- |
| Python package | [croeder/CCDA_OMOP_Conversion_Package](https://github.com/croeder/CCDA_OMOP_Conversion_Package), cloned into `data/pkg/` |
| Java port | [croeder/ccda2omop-java](https://github.com/croeder/ccda2omop-java), cloned by `make` |
| Staging layer | [staging/](staging/), with its design choices in [DECISIONS.md](staging/DECISIONS.md) |
| Timing scripts | [experiments/](experiments/) |

## What became of each entry

`make account` asks a different question: when a source entry has no OMOP row, why not? It runs the unchanged `original` package and gives each clinical entry in the documents one outcome: kept, dropped as a repeat, rejected by every configuration that read it, or never read. It finds the entries by walking the document, not with the package's own paths, so it also counts what the package never looks at.

It uses no staging layer. The converter already decides each row's fate while it runs; this writes the decision down for each entry. The run stops if the rows it follows don't add up to the package's output. The report goes to `results/account_<documents>.md`, with one line per entry in `data/entries_<documents>.csv`. The outcomes are defined in [account_entries.py](experiments/account_entries.py).

The result depends on the vocabulary: a code missing from `CONCEPT.csv` has no domain, so its entries are rejected.

## A staging layer, built and timed

"Engineering the missing middle" proposes a staging layer between parsing and vocabulary mapping, and doesn't build or time one. `make staged` does, for everything the conversion package reads. It fills in the paper's sketch of the tables, converts from them to OMOP in SQL with DuckDB, checks that the records match the package's value for value, and times both. [staging/DECISIONS.md](staging/DECISIONS.md) lists what the sketch left to be decided.

The times are for a first run, for a re-run with a new vocabulary, and for a re-run after the adapter or the staging tables change. A third pipeline runs the staged one's code with nothing saved, to separate what storing the staging layer saves from what comes of rewriting the package's general code.

`make staged-spark` runs the same adapter and the same rules on Spark, checks that the records match DuckDB's, and times both. `python3 experiments/staged_spark.py time --copies 10` repeats the staging tables to see how the time grows.

Reproducing the package's records also turned up bugs in the package. [PACKAGE_BUGS.md](PACKAGE_BUGS.md) lists them, and `python3 experiments/package_bugs.py` shows each one.

## The Java port

[ccda2omop-java](https://github.com/croeder/ccda2omop-java) is a port of the conversion package that reads the package's own configurations. It separates the design from its implementation: the same rules, on the same documents, in another language.

`make java` first runs `make records`, so that both languages use the current vocabulary. It then converts the documents with the port on one core, writes the times next to the Python branches' in `results/java_<documents>.md`, and compares every record with the "original" branch's in `results/java_records_<documents>.md`. It clones the port into `data/ccda2omop-java`; to use a local copy, set `JAVA_DIR`. It needs a JDK (17 or later), not only a runtime.

## The `step1` variants

Each variant converts the same documents with the same package code, on one machine with the same number of cores. Only the machinery around the conversion changes, including the output format, so differences in time come from that machinery.

| Variant | How it runs the conversion | Compare with | What the difference shows |
| --- | --- | --- | --- |
| A | Python `multiprocessing` pool, no Spark; one JSON line per record on local disk | | baseline |
| B | local Spark over the files; one Parquet row per record | A | cost of using Spark |
| C | B, with each record split into one row per field (entity-attribute-value, EAV), then deduplicated and pivoted back into one row per record for each table | B | cost of the EAV round trip |
| D | C, with files converted in batches, each in a new Spark session that rebuilds the concept maps; one pivot at the end | C | cost of repeating the setup for every batch |
| E | B's conversion, run once and persisted, then written as one table per OMOP domain with that table's own columns; no EAV, no pivot | C | time saved by avoiding EAV |
| F | B, with files picked in batches as the production transform did, which leaves each batch on one core | B | cost of that batch selection |
| G | F, with each batch repartitioned to one file per task | F | time recovered by repartitioning |

`make step1` runs A to E. `make batching` runs B, F and G on the "original" package branch. `make designs` runs A, C, D and E on "original", then A, B, C and E on "domain-first" with type checking off and with [the Java port](https://github.com/croeder/ccda2omop-java), recorded as JA, JB, JC and JE. Every run behind the published averages is in [results/designs_raw_p20_s42_n0.5.md](results/designs_raw_p20_s42_n0.5.md).

## Running

```
make all PATIENTS=20                # data, parse-split, narrative, step1, report
make parse-split PATIENTS=5         # one experiment
make records PATIENTS=20 PAD=0.5    # do the package branches produce identical records?
make report                         # results/REPORT.md from results/*.csv
```

Requirements: Java 17 or later (Synthea and Spark), Python 3.10 or later, network access the first time (Python packages and the Synthea jar). `make` creates `.venv` from `requirements.txt`.

Settings, overridable on the command line:

| Setting | Default | Meaning |
| --- | --- | --- |
| `PATIENTS` | 20 | Synthea patients; aged 70-95 with full history, about 9 MB of C-CDA each before padding |
| `SEED` | 42 | Synthea seed; the same seed, count, ages and `END_DATE` give the same documents |
| `END_DATE` | 20261214 | the date Synthea simulates up to |
| `DOCS_URL` | the release, with the default `PATIENTS`, `SEED` and `END_DATE` | archive of documents to download; set it to nothing to generate them |
| `SHARES` | 0,0.3,0.5 | narrative shares for `narrative`; 0 means Synthea's own |
| `PAD` | 0.25 | narrative share of the padded documents that `parse-split`, `step1` and `variants` convert |
| `SRC` | `~/git_projects/tislab-clad/CCDA_OMOP_Conversion_Package/src` | the conversion package's `src` folder |
| `CONCEPT_CSV` | (unset) | `CONCEPT.csv` from Athena; `make` turns it into `data/concept_slim.tsv`, which later runs use |
| `SLIM` | `data/concept_slim.tsv` if it exists, otherwise `~/git/_to_delete/concept_slim.tsv` | a concept extract you already have, instead of `CONCEPT_CSV` |
| `SYNTHETIC` | (unset) | `1` runs without a vocabulary, on guessed domains; the times and records are not comparable with real ones |
| `GO` | (unset) | path to a `ccda2omop` binary, timed alongside Python in `narrative` |
| `CORES` | all | cores for `step1` |
| `JAVA_DIR` | `data/ccda2omop-java` | the Java port; cloned at `JAVA_REF` (default `main`) if missing |

`results/<experiment>.csv` holds the latest result for each configuration (input documents, package commit, machine, and the experiment's own settings, such as type checking): a new run of a configuration replaces its rows, and git keeps the earlier ones. `parse_split.py --repeats N` times each conversion N times within one result. `scripts/pack_run.py` saves a run: its table and a manifest under `runs/<run-id>/`, and its documents and records as archives attached to a GitHub release of the same name (the concept extract is never packed). Every row carries a machine description (CPU and cores, not the host name), OS, CPU, core count, Python version and the conversion package's commit, so runs from different machines can sit in one file.

## Inputs

**Documents.** Synthea v4.0.0 (`synthea.properties`: C-CDA only, full history) with a fixed seed and end date. `scripts/run_synthea.sh` downloads the release jar and checks its sha256. With the default settings, `make` instead downloads the 33 documents behind the published results. They were made before the end date was fixed, so generating them again gives 33 documents that are similar but not identical. `scripts/pad_narrative.py` enlarges each section's human-readable narrative by cloning that section's own narrative rows, without their `ID` attributes, leaving coded entries untouched. Synthea's narrative is about 15% of each file; EHR documents can carry roughly half.

**Vocabulary.** The OHDSI vocabulary files can't be redistributed, so you download `CONCEPT.csv` yourself. `scripts/make_slim.sh` keeps the vocabularies and columns the suite uses (concept_id, domain_id, vocabulary_id, standard_concept, concept_code, invalid_reason). With no `CONCEPT_RELATIONSHIP` loaded, non-standard codes keep their own domain.

**Code under test.** The "original", "speedups" and "domain-first" branches of [croeder/CCDA_OMOP_Conversion_Package](https://github.com/croeder/CCDA_OMOP_Conversion_Package), a copy of the CLAD package. "original" is the package as published.

### Getting the vocabulary

The download can't be scripted, because Athena needs a login.

1. Create a free account at [athena.ohdsi.org](https://athena.ohdsi.org) and log in.
2. On the Download page, select SNOMED, RxNorm, LOINC, ICD10CM, ICD9CM, HCPCS and CVX, and request the bundle. Athena emails a link when it is ready.
3. Unzip the bundle and pass its `CONCEPT.csv` to `make` with `CONCEPT_CSV=`, once. `make` keeps the extract in `data/concept_slim.tsv` and warns about any vocabulary it doesn't find.

CPT4 is optional: the Synthea documents contain no CPT4 codes. To add it, select it as well, then follow the bundle's `readme.txt`, which needs a UMLS API key.

The letter's timings used an earlier, incomplete extract. With a complete one, `make` reports more codes found, and the 33 documents give 128,197 records instead of 124,095.

## Caveats

- Synthea documents stand in for size and structure, not for the content of HIE documents.
- `parse-split` stage shares come from a profiled run, which slows the conversion; totals come from an unprofiled run. cProfile does not see lxml's compiled functions, so lxml time is counted in the Python function that called it.
- `step1` batch size is set to give about 50 batches, the number of builds a 50,000-file production run needed at 1,000 files per build. Batches are therefore smaller than in production.
- The package's import runs a `git` command; in Spark each Python worker repeats it.

## Layout

```
Makefile              targets above
experiments/          parse_split.py, narrative_sweep.py, step1_spark_design.py, step1_java.py, java_convert.py, compare_records.py
lib/                  bench_common.py (package loading, maps, conversion), results.py (CSV with machine columns)
scripts/              run_synthea.sh, pad_narrative.py, make_real_concept.py, report.py, size_report.py, combine_docs.py, pack_run.py
runs/                 one folder per saved run: MANIFEST.json, parse_split.csv, SUMMARY.md
results/              CSV output and REPORT.md
```
