#!/usr/bin/env bash
# Baut das Paket zum Mitnehmen: package.sh [ziel.zip]
# Nur Dateien aus Git plus Stil-Sammlung — nie Einstellungen, Datenbank oder Schlüssel.
set -euo pipefail
cd "$(dirname "$0")"
OUT="$(realpath -m "${1:-design-system-ui.zip}")"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
D="$TMP/design-system-ui"; mkdir -p "$D/data"
git ls-files -z -- . ':!versions' | xargs -0 cp --parents -t "$D"
cp "$(git rev-parse --show-toplevel)/LICENSE" "$D/LICENSE"
[ -d data/designs ] || ./fetch-designs.sh
cp -r data/designs "$D/data/designs"
rm -f "$OUT"; (cd "$TMP" && python3 -m zipfile -c "$OUT" design-system-ui)
echo "$OUT ($(du -h "$OUT" | cut -f1))"
