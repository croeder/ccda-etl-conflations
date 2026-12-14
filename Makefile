# Standalone experiments that separate the factors conflated in discussions of
# C-CDA to OMOP ETL performance. Each target changes one factor and holds the rest fixed.
#
#   make data           generate Synthea C-CDA documents (fixed seed) and concept maps
#   make parse-split    XML parsing against extraction, mapping and the rest
#   make narrative      the same documents at several narrative shares
#   make step1          Spark design on one machine: A multiprocessing, B Spark, C EAV, D batches, E per-table outputs
#   make report         summarize results/*.csv
#   make all            data, parse-split, narrative, step1, report
#
# Settings (override on the command line, e.g. make step1 PATIENTS=10):
PATIENTS ?= 20
SEED     ?= 42
AGES     ?= 70-95
SHARES   ?= 0,0.3,0.5
LABEL    ?= p$(PATIENTS)
SRC      ?= $(HOME)/git_projects/tislab-clad/CCDA_OMOP_Conversion_Package/src
SLIM     ?= $(HOME)/git/_to_delete/concept_slim.tsv
GO       ?=
CORES    ?= $(shell (sysctl -n hw.ncpu 2>/dev/null || nproc))
PY       ?= .venv/bin/python

RAW     = data/raw_p$(PATIENTS)_s$(SEED)
PADDED  = $(RAW)_n0.5
CONCEPT = data/CONCEPT_p$(PATIENTS)_s$(SEED).csv
GOFLAG  = $(if $(GO),--go $(GO),)

.PHONY: all data parse-split narrative step1 step2 step3 vocab-release routing language report venv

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
	$(PY) scripts/pad_narrative.py $(RAW) $(PADDED) --share 0.5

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

step2 step3 vocab-release routing language:
	@echo "$@: planned, not yet implemented (see README)"

report:
	@$(PY) scripts/report.py | tee results/REPORT.md
