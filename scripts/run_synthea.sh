#!/usr/bin/env bash
# Generate large C-CDA documents with Synthea.
# usage: scripts/run_synthea.sh [patients] [age-range] [seed] [end date, YYYYMMDD]
set -euo pipefail
cd "$(dirname "$0")/.."
N=${1:-50}; AGES=${2:-70-95}; SEED=${3:-42}; END_DATE=${4:-20261214}
JAR=synthea-with-dependencies.jar
# Pinned to the v4.0.0 release. Its jar was built from a07a65555, one commit before the tag;
# the tag commit changes only the version string in build.gradle.
SYNTHEA_VERSION=v4.0.0
SYNTHEA_SHA256=ed43c20ad40ba5c3bc724503a5af032715fe3c491620b766148e7c2361e6ecc1
if [ ! -f "$JAR" ]; then
  curl -sSL -o "$JAR" "https://github.com/synthetichealth/synthea/releases/download/$SYNTHEA_VERSION/synthea-with-dependencies.jar"
fi
actual=$(shasum -a 256 "$JAR" | cut -d' ' -f1)
if [ "$actual" != "$SYNTHEA_SHA256" ]; then
  echo "$JAR is not Synthea $SYNTHEA_VERSION (sha256 $actual); delete it to download the pinned release" >&2
  exit 1
fi
# years_of_history is set in synthea.properties: the command-line flag has been reported not to apply.
# Without a date Synthea simulates up to today, so the same seed gives different documents on another day.
java -jar "$JAR" -c synthea.properties -s "$SEED" -cs "$SEED" -p "$N" -a "$AGES" -r "$END_DATE" -e "$END_DATE" Massachusetts
.venv/bin/python scripts/size_report.py output/ccda 2>/dev/null || python3 scripts/size_report.py output/ccda
