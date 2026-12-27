# Standalone experiments that separate the factors conflated in discussions of
# C-CDA to OMOP ETL performance. Each target changes one factor and holds the rest fixed.
#
#   make data           generate Synthea C-CDA documents (fixed seed) and concept maps
#   make parse-split    XML parsing against extraction, mapping and the rest
#   make narrative      the same documents at several narrative shares
#   make step1          Spark design on one machine: A multiprocessing, B Spark, C EAV, D batches, E per-table outputs
#   make batching       step1 variants B, F and G on the original package branch: the cost of the production batch selection
#   make variants       parse-split on each package branch in VARIANT_BRANCHES, then a summary table
#   make records        compare the records each package branch produces, value for value
#   make java           time the Java port on the same documents and compare its records (JDK 17 or later)
#   make report         summarize results/*.csv
#   make all            data, parse-split, narrative, step1, report
#
# Settings (override on the command line, e.g. make step1 PATIENTS=10):
PATIENTS ?= 20
SEED     ?= 42
AGES     ?= 70-95
SHARES   ?= 0,0.3,0.5
PAD      ?= 0.25
LABEL    ?= p$(PATIENTS)
SRC      ?= $(HOME)/git_projects/tislab-clad/CCDA_OMOP_Conversion_Package/src
SLIM     ?= $(HOME)/git/_to_delete/concept_slim.tsv
GO       ?=
CORES    ?= $(shell (sysctl -n hw.ncpu 2>/dev/null || nproc))
PY       ?= .venv/bin/python
REPEATS  ?= 3
# package branches for `make variants`, baseline first; the baseline also runs with type checking on.
# Each is cloned from PKG_REPO into data/pkg/<branch> the first time.
PKG_REPO ?= https://github.com/croeder/CCDA_OMOP_Conversion_Package.git
VARIANT_BRANCHES ?= original speedups domain-first
VARIANT_PKGS = $(addprefix data/pkg/,$(VARIANT_BRANCHES))
# the Java port, cloned at JAVA_REF unless JAVA_DIR names a local copy
JAVA_REPO ?= https://github.com/croeder/ccda2omop-java.git
JAVA_REF  ?= main
JAVA_DIR  ?= data/pkg/java
JAVA      ?= java

RAW     = data/raw_p$(PATIENTS)_s$(SEED)
PADDED  = $(RAW)_n$(PAD)
CONCEPT = data/CONCEPT_p$(PATIENTS)_s$(SEED).csv
GOFLAG  = $(if $(GO),--go $(GO),)

.PHONY: all data parse-split narrative step1 batching variants records java report venv

all: data parse-split narrative step1 report

venv: .venv/bin/python
.venv/bin/python:
	python3 -m venv .venv
	.venv/bin/pip install -q -r requirements.txt

$(RAW): | venv
	rm -rf output
	scripts/run_synthea.sh $(PATIENTS) $(AGES) $(SEED)
	mkdir -p data && mv output/ccda $(RAW)

$(CONCEPT): $(RAW)
	@if [ -f "$(SLIM)" ]; then $(PY) scripts/make_real_concept.py $(SLIM) $(CONCEPT) $(RAW); \
	else echo "no concept extract at $(SLIM): experiments will use synthetic maps"; touch $(CONCEPT); fi

$(PADDED): $(RAW)
	$(PY) scripts/pad_narrative.py $(RAW) $(PADDED) --share $(PAD)

data: $(RAW) $(CONCEPT) $(PADDED)

CONCEPT_ARG = $(shell [ -s $(CONCEPT) ] && echo --concept $(CONCEPT))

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

$(JAVA_DIR)/build/ccda2omop.jar:
	@[ -d "$(JAVA_DIR)" ] || git clone -q --depth 1 --branch $(JAVA_REF) $(JAVA_REPO) $(JAVA_DIR)
	$(JAVA_DIR)/build.sh

java: data | $(JAVA_DIR)/build/ccda2omop.jar
	@[ -f $(RECORDS)/$(BASELINE).jsonl ] || $(MAKE) records
	@$(PY) experiments/java_convert.py --java-dir $(JAVA_DIR) --java $(JAVA) --xml $(PADDED) --maps $(RECORDS)/maps --records-out $(RECORDS) \
	  --labels $(VARIANT_BRANCHES) --repeats $(REPEATS) 2>>results/stderr.log > $(or $(RESULTS_DIR),results)/java_$(notdir $(PADDED)).md
	@cat $(or $(RESULTS_DIR),results)/java_$(notdir $(PADDED)).md
	@s=0; $(PY) experiments/compare_records.py compare --xml $(PADDED) "Python, $(BASELINE)=$(RECORDS)/$(BASELINE).jsonl" \
	  "Java, extract first=$(RECORDS)/java-extract-first.jsonl" "Java, domain first=$(RECORDS)/java-domain-first.jsonl" \
	  > $(or $(RESULTS_DIR),results)/java_records_$(notdir $(PADDED)).md || s=$$?; cat $(or $(RESULTS_DIR),results)/java_records_$(notdir $(PADDED)).md; exit $$s

report:
	@$(PY) scripts/report.py | tee results/REPORT.md
