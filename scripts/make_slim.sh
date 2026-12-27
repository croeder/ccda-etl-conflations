#!/bin/bash
# Make the slim concept extract from a CONCEPT.csv downloaded from Athena.
# usage: scripts/make_slim.sh CONCEPT.csv concept_slim.tsv
# Output columns: concept_id, domain_id, vocabulary_id, standard_concept, concept_code, invalid_reason
set -euo pipefail
in=$1; out=$2
[ -f "$in" ] || { echo "no CONCEPT.csv at $in" >&2; exit 1; }
columns=$(head -1 "$in" | tr -d '\r' | cut -f1,3,4,6,7,10 | tr '\t' ' ')
[ "$columns" = "concept_id domain_id vocabulary_id standard_concept concept_code invalid_reason" ] ||
  { echo "$in is not an Athena CONCEPT.csv: its first line does not have the expected tab-separated columns" >&2; exit 1; }
mkdir -p "$(dirname "$out")"
trap 'rm -f "$out.tmp"' EXIT
awk -F'\t' 'BEGIN{OFS="\t"} NR>1 && $4 ~ /^(SNOMED|RxNorm|LOINC|ICD10CM|ICD9CM|CPT4|HCPCS|CVX)$/ {print $1,$3,$4,$6,$7,$10}' "$in" > "$out.tmp"
[ -s "$out.tmp" ] || { echo "$in has no concepts from the vocabularies used here" >&2; exit 1; }
mv "$out.tmp" "$out"
echo "$out: $(wc -l < "$out" | tr -d ' ') concepts"
counts=$(cut -f3 "$out" | sort | uniq -c)
echo "$counts"
for v in SNOMED RxNorm LOINC ICD10CM ICD9CM CPT4 HCPCS CVX; do
  case "$counts" in *" $v"*) ;; *) echo "warning: no $v concepts in $in" ;; esac
done
