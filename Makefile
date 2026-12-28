# Standalone experiments that separate the factors conflated in discussions of
# C-CDA to OMOP ETL performance. Each target changes one factor and holds the rest fixed.
#
#   make data           generate Synthea C-CDA documents (fixed seed) and concept maps; needs a vocabulary, see CONCEPT_CSV below
#   make parse-split    XML parsing against extraction, mapping and the rest
#   make narrative      the same documents at several narrative shares
#   make step1          Spark design on one machine: A multiprocessing, B Spark, C EAV, D batches, E per-table outputs
#   make batching       step1 variants B, F and G on the original package branch: the cost of the production batch selection
#   make designs        step1 variants A, C, D and E on the original package branch, then A, B, C and E with
#                       the fastest Python (domain-first, type checking off) and with the Java port
#   make variants       parse-split on each package branch in VARIANT_BRANCHES, then a summary table
#   make records        compare the records each package branch produces, value for value
#   make account        what became of each source entry: the row it became, or why it has none
#   make staged         a staging layer: same records as the package, and times for both
#   make staged-spark   the same on Spark: same records as DuckDB, and times for both
#   make java           time the Java port on the same documents and compare its records (JDK 17 or later)
#   make report         summarize results/*.csv
#   make all            data, parse-split, narrative, step1, report
#
# Settings (override on the command line, e.g. make step1 PATIENTS=10):
PATIENTS ?= 20
SEED     ?= 42
AGES     ?= 70-95
# Synthea simulates patients up to this date, so it decides which documents come out
END_DATE ?= 20261214
# the 33 documents behind the published results, used when the settings are the ones that made them
ifeq ($(PATIENTS)/$(SEED)/$(AGES)/$(END_DATE),20/42/70-95/20261214)
DOCS_URL    ?= https://github.com/croeder/ccda-etl-conflations/releases/download/p20-s42-2026-12-14/raw.tar.xz
DOCS_SHA256 ?= eb9cae5917bf21fcb24b141f7abc8e1edc87d895f0c85c54353b430b92dbd6c4
endif
SHARES   ?= 0,0.3,0.5
PAD      ?= 0.25
LABEL    ?= p$(PATIENTS)
SRC      ?= $(HOME)/git_projects/tislab-clad/CCDA_OMOP_Conversion_Package/src
# vocabulary: CONCEPT_CSV is a CONCEPT.csv downloaded from Athena; make turns it into SLIM_MADE.
# SLIM is an extract made earlier. SYNTHETIC=1 runs without either, on made-up domains.
CONCEPT_CSV ?=
SYNTHETIC   ?=
SLIM_MADE    = data/concept_slim.tsv
ifneq ($(CONCEPT_CSV),)
override SLIM := $(SLIM_MADE)
else
SLIM     ?= $(or $(wildcard $(SLIM_MADE)),$(HOME)/git/_to_delete/concept_slim.tsv)
endif
GO       ?=
CORES    ?= $(shell (sysctl -n hw.ncpu 2>/dev/null || nproc))
PY       ?= .venv/bin/python
REPEATS  ?= 3
# package branches for `make variants`, baseline first; the baseline also runs with type checking on.
# Each is cloned from PKG_REPO into data/pkg/<branch> the first time.
PKG_REPO ?= https://github.com/croeder/CCDA_OMOP_Conversion_Package.git
VARIANT_BRANCHES ?= original speedups domain-first
VARIANT_PKGS = $(addprefix data/pkg/,$(VARIANT_BRANCHES))
# the Java port, for `make java` and `make designs`: cloned at JAVA_REF unless JAVA_DIR names a local copy
JAVA_REPO_URL ?= https://github.com/croeder/ccda2omop-java.git
JAVA_REF      ?= main
JAVA_DIR      ?= data/ccda2omop-java
JAVA          ?= java

RAW     = data/raw_p$(PATIENTS)_s$(SEED)
PADDED  = $(RAW)_n$(PAD)
CONCEPT = data/CONCEPT_p$(PATIENTS)_s$(SEED).csv
GOFLAG  = $(if $(GO),--go $(GO),)

.DELETE_ON_ERROR:
.PHONY: FORCE vocab all data parse-split narrative step1 batching designs variants records java account staged staged-spark report venv

all: data parse-split narrative step1 report

venv: .venv/bin/python
.venv/bin/python:
	python3 -m venv .venv
	.venv/bin/pip install -q -r requirements.txt

$(RAW): | vocab venv
ifneq ($(DOCS_URL),)
	scripts/fetch_docs.sh "$(DOCS_URL)" "$(DOCS_SHA256)" $(RAW)
else
	rm -rf output
	scripts/run_synthea.sh $(PATIENTS) $(AGES) $(SEED) $(END_DATE)
	mkdir -p data && mv output/ccda $(RAW)
endif

# Checked before any documents are generated. An existing map is enough, unless SLIM was given for this run.
ifeq ($(SYNTHETIC),1)
vocab:
	@echo "SYNTHETIC=1: using synthetic maps with guessed domains; times and records are not comparable with real ones"
else ifneq ($(CONCEPT_CSV),)
vocab: $(SLIM_MADE)
$(SLIM_MADE): FORCE
	@scripts/make_slim.sh "$(CONCEPT_CSV)" $@
else
vocab:
	@[ -f "$(SLIM)" ] || { [ -s $(CONCEPT) ] && [ "$(origin SLIM)" = file ]; } || { \
	  echo "No concept extract at $(SLIM). The conversion needs real concepts to get the domains right."; \
	  echo "Download CONCEPT.csv from https://athena.ohdsi.org (see Inputs in README.md), then add"; \
	  echo "  CONCEPT_CSV=/your/path/CONCEPT.csv"; \
	  echo "to the make command, or SLIM=<file> for an extract you already have."; \
	  echo "SYNTHETIC=1 runs without a vocabulary, on guessed domains."; exit 1; } >&2
endif
FORCE:

# an empty map is left over from an earlier version, which made one when the extract was missing
$(shell [ -e $(CONCEPT) ] && [ ! -s $(CONCEPT) ] && rm -f $(CONCEPT))
$(CONCEPT): $(RAW) $(if $(CONCEPT_CSV),$(SLIM_MADE) FORCE,$(wildcard $(SLIM))) | vocab
	$(PY) scripts/make_real_concept.py "$(SLIM)" $(CONCEPT) $(RAW)

$(PADDED): $(RAW)
	$(PY) scripts/pad_narrative.py $(RAW) $(PADDED) --share $(PAD)

data: vocab $(RAW) $(if $(filter 1,$(SYNTHETIC)),,$(CONCEPT)) $(PADDED)

CONCEPT_ARG = $(if $(filter 1,$(SYNTHETIC)),,--concept $(CONCEPT))

parse-split: data
	$(PY) experiments/parse_split.py --src $(SRC) --xml $(PADDED) $(CONCEPT_ARG) --label $(LABEL) 2>>results/stderr.log
	$(PY) experiments/parse_split.py --src $(SRC) --xml $(PADDED) $(CONCEPT_ARG) --label $(LABEL) --no-typeguard 2>>results/stderr.log

narrative: data
	$(PY) experiments/narrative_sweep.py --src $(SRC) --raw $(RAW) --shares $(SHARES) $(CONCEPT_ARG) $(GOFLAG) --label $(LABEL) 2>>results/stderr.log

step1: data
	@files=$$(ls $(PADDED)/*.xml | wc -l | tr -d ' '); batch=$$(( files / 50 )); [ $$batch -lt 1 ] && batch=1; \
	$(PY) experiments/step1_spark_design.py --src $(SRC) --xml $(PADDED) $(CONCEPT_ARG) --cores $(CORES) --batch $$batch --out data/step1_out 2>>results/stderr.log

data/pkg/%:
	git clone -q --depth 1 --branch $* $(PKG_REPO) $@

batching: data | data/pkg/original
	$(PY) experiments/step1_spark_design.py --src data/pkg/original/src --xml $(PADDED) $(CONCEPT_ARG) --cores $(CORES) --variants BFG --out data/step1_out 2>>results/stderr.log

data/ccda2omop-java:
	git clone -q --depth 1 --branch $(JAVA_REF) $(JAVA_REPO_URL) $@

# One file per batch in D. The original package's variant B is in `make batching`.
designs: data | data/pkg/original data/pkg/domain-first $(JAVA_DIR)
	$(PY) experiments/step1_spark_design.py --src data/pkg/original/src --xml $(PADDED) $(CONCEPT_ARG) --cores $(CORES) --batch 1 --variants ACDE --out data/step1_out 2>>results/stderr.log
	$(PY) experiments/step1_spark_design.py --src data/pkg/domain-first/src --xml $(PADDED) $(CONCEPT_ARG) --cores $(CORES) --batch 1 --variants ABCE --no-typeguard --out data/step1_out 2>>results/stderr.log
	$(PY) experiments/step1_java.py --java-repo $(JAVA_DIR) --xml $(PADDED) --concept $(CONCEPT) --cores $(CORES) --out data/step1_out/java 2>>results/stderr.log

variants: data | $(VARIANT_PKGS)
	@set -e; first=1; for p in $(VARIANT_PKGS); do l=$$(basename $$p); \
	  if [ $$first = 1 ]; then \
	    echo "== $$l, type checking on"; \
	    $(PY) experiments/parse_split.py --src $$p/src --xml $(PADDED) $(CONCEPT_ARG) --label $$l --repeats $(REPEATS) 2>>results/stderr.log | grep '^all'; \
	    first=0; \
	  fi; \
	  echo "== $$l, type checking off"; \
	  $(PY) experiments/parse_split.py --src $$p/src --xml $(PADDED) $(CONCEPT_ARG) --label $$l --repeats $(REPEATS) --no-typeguard 2>>results/stderr.log | grep '^all'; \
	done
	$(PY) scripts/variants_summary.py --inputs $(notdir $(PADDED)) --labels $(VARIANT_BRANCHES) | tee $(or $(RESULTS_DIR),results)/variants_$(notdir $(PADDED)).md

RECORDS = data/records_$(notdir $(PADDED))
BASELINE = $(firstword $(VARIANT_BRANCHES))
RECORDS_REPORT = $(or $(RESULTS_DIR),results)/records_$(notdir $(PADDED)).md

records: data | $(VARIANT_PKGS)
	@mkdir -p $(RECORDS)
	$(PY) experiments/compare_records.py maps --xml $(PADDED) $(CONCEPT_ARG) --out $(RECORDS)/maps
	$(PY) experiments/compare_records.py convert --src data/pkg/$(BASELINE)/src --xml $(PADDED) --maps $(RECORDS)/maps --out $(RECORDS)/$(BASELINE)-checked.jsonl 2>>results/stderr.log | tail -1
	@set -e; for b in $(VARIANT_BRANCHES); do \
	  $(PY) experiments/compare_records.py convert --src data/pkg/$$b/src --xml $(PADDED) --maps $(RECORDS)/maps --no-typeguard --out $(RECORDS)/$$b.jsonl 2>>results/stderr.log | tail -1; \
	done
	@s=0; $(PY) experiments/compare_records.py compare --xml $(PADDED) "$(BASELINE), type checking on=$(RECORDS)/$(BASELINE)-checked.jsonl" \
	  $(foreach b,$(VARIANT_BRANCHES),"$b, type checking off=$(RECORDS)/$b.jsonl") > $(RECORDS_REPORT) || s=$$?; cat $(RECORDS_REPORT); exit $$s

account: data | data/pkg/$(BASELINE)
	$(PY) experiments/account_entries.py --src data/pkg/$(BASELINE)/src --xml $(PADDED) $(CONCEPT_ARG) \
	  --entries data/entries_$(notdir $(PADDED)).csv > $(or $(RESULTS_DIR),results)/account_$(notdir $(PADDED)).md 2>>results/stderr.log
	@sed -n '1,/^## By section/p' $(or $(RESULTS_DIR),results)/account_$(notdir $(PADDED)).md

STAGED = $(PY) experiments/staged.py
STAGED_ARGS = --src data/pkg/domain-first/src --xml $(PADDED) $(CONCEPT_ARG)
STAGED_REPORT = $(or $(RESULTS_DIR),results)/staged_$(notdir $(PADDED)).md
staged: data | data/pkg/domain-first
	@$(PY) -c 'import duckdb' 2>/dev/null || $(PY) -m pip install -q -r requirements.txt
	$(STAGED) compare $(STAGED_ARGS) > $(STAGED_REPORT) 2>>results/stderr.log || { cat $(STAGED_REPORT); exit 1; }
	@echo >> $(STAGED_REPORT)
	$(STAGED) time $(STAGED_ARGS) --repeats $(REPEATS) >> $(STAGED_REPORT) 2>>results/stderr.log
	@cat $(STAGED_REPORT)

STAGED_SPARK = $(PY) experiments/staged_spark.py
SHOW_ERROR = grep -E '^[A-Za-z_.]*(Error|Exception)\b' results/staged_spark.log | sort -u | head -5; echo "Failed; the whole log is in results/staged_spark.log"; exit 1
STAGED_SPARK_REPORT = $(or $(RESULTS_DIR),results)/staged_spark_$(notdir $(PADDED)).md
staged-spark: data | data/pkg/domain-first
	@$(PY) -c 'import duckdb, pyspark, pyarrow' 2>/dev/null || $(PY) -m pip install -q -r requirements.txt
	$(STAGED_SPARK) compare $(STAGED_ARGS) > $(STAGED_SPARK_REPORT) 2>results/staged_spark.log || { cat $(STAGED_SPARK_REPORT); $(SHOW_ERROR); }
	@echo >> $(STAGED_SPARK_REPORT)
	$(STAGED_SPARK) time $(STAGED_ARGS) --repeats $(REPEATS) >> $(STAGED_SPARK_REPORT) 2>results/staged_spark.log || { $(SHOW_ERROR); }
	@cat $(STAGED_SPARK_REPORT)

$(JAVA_DIR)/build/ccda2omop.jar: | $(JAVA_DIR)
	$(JAVA_DIR)/build.sh

# records runs every time: saved records may come from another vocabulary
java: records | $(JAVA_DIR)/build/ccda2omop.jar
	@$(PY) experiments/java_convert.py --java-dir $(JAVA_DIR) --java $(JAVA) --xml $(PADDED) --maps $(RECORDS)/maps --records-out $(RECORDS) \
	  --labels $(VARIANT_BRANCHES) --repeats $(REPEATS) 2>>results/stderr.log > $(or $(RESULTS_DIR),results)/java_$(notdir $(PADDED)).md
	@cat $(or $(RESULTS_DIR),results)/java_$(notdir $(PADDED)).md
	@s=0; $(PY) experiments/compare_records.py compare --xml $(PADDED) "Python, $(BASELINE)=$(RECORDS)/$(BASELINE).jsonl" \
	  "Java, extract first=$(RECORDS)/java-extract-first.jsonl" "Java, domain first=$(RECORDS)/java-domain-first.jsonl" \
	  > $(or $(RESULTS_DIR),results)/java_records_$(notdir $(PADDED)).md || s=$$?; cat $(or $(RESULTS_DIR),results)/java_records_$(notdir $(PADDED)).md; exit $$s

report:
	@$(PY) scripts/report.py | tee results/REPORT.md
