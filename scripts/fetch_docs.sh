#!/bin/bash
# Download an archive of generated documents, check it, and unpack it into data/.
# usage: scripts/fetch_docs.sh <url of raw.tar.xz> <sha256> <folder it must contain, e.g. data/raw_p20_s42>
set -euo pipefail
url=$1; sha=$2; dir=$3
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
curl -fsSL -o "$tmp/docs.tar.xz" "$url" || { echo "could not download $url" >&2; exit 1; }
actual=$(shasum -a 256 "$tmp/docs.tar.xz" | cut -d' ' -f1)
[ "$actual" = "$sha" ] || { echo "$url does not match its checksum (sha256 $actual)" >&2; exit 1; }
tar -xJf "$tmp/docs.tar.xz" -C "$tmp"
[ -d "$tmp/$(basename "$dir")" ] || { echo "$url does not contain $(basename "$dir")" >&2; exit 1; }
mkdir -p "$(dirname "$dir")"
mv "$tmp/$(basename "$dir")" "$dir"
echo "$dir: $(ls "$dir"/*.xml | wc -l | tr -d ' ') documents from $url"
