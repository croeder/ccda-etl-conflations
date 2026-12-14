# Standalone experiments that separate the factors conflated in discussions of
# C-CDA to OMOP ETL performance. Each target changes one factor and holds the rest fixed.
#
#   make data           generate Synthea C-CDA documents (fixed seed) and concept maps
#   make parse-split    XML parsing against extraction, mapping and the rest
#   make narrative      the same documents at several narrative shares
#   make step1          Spark design on one machine: A multiprocessing, B Spark, C EAV, D batches, E per-table outputs
#   make variants       parse-split on each package version in VARIANT_PKGS, then a summary table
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
PKG_ROOT ?= $(HOME)/git_projects/tislab-clad
# package worktrees for `make variants`, baseline first; the baseline also runs with type checking on
VARIANT_PKGS ?= $(PKG_ROOT)/ccda-pkg-bench-published-177f1be $(PKG_ROOT)/ccda-pkg-bench-speedups-c080e20 $(PKG_ROOT)/ccda-pkg-bench-all-fixes-2432839

RAW     = data/raw_p$(PATIENTS)_s$(SEED)
PADDED  = $(RAW)_n$(PAD)
CONCEPT = data/CONCEPT_p$(PATIENTS)_s$(SEED).csv
GOFLAG  = $(if $(GO),--go $(GO),)

.PHONY: all data parse-split narrative step1 variants step2 step3 vocab-release routing language report venv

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

VARIANT_LABELS = $(patsubst ccda-pkg-%,%,$(notdir $(VARIANT_PKGS)))

variants: data
	@set -e; first=1; for p in $(VARIANT_PKGS); do l=$$(basename $$p | sed 's/^ccda-pkg-//'); \
	  if [ $$first = 1 ]; then \
	    echo "== $$l, type checking on"; \
	    $(PY) experiments/parse_split.py --src $$p/src --xml $(PADDED) $(CONCEPT_ARG) --label $$l --repeats $(REPEATS) 2>>results/stderr.log | grep '^all'; \
	    first=0; \
	  fi; \
	  echo "== $$l, type checking off"; \
	  $(PY) experiments/parse_split.py --src $$p/src --xml $(PADDED) $(CONCEPT_ARG) --label $$l --repeats $(REPEATS) --no-typeguard 2>>results/stderr.log | grep '^all'; \
	done
	$(PY) scripts/variants_summary.py --inputs $(notdir $(PADDED)) --labels $(VARIANT_LABELS) | tee $(or $(RESULTS_DIR),results)/variants_$(notdir $(PADDED)).md

step2 step3 vocab-release routing language:
	@echo "$@: planned, not yet implemented (see README)"

report:
	@$(PY) scripts/report.py | tee results/REPORT.md
