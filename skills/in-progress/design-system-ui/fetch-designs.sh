#!/usr/bin/env bash
# Lädt die DESIGN.md-Sammlung VoltAgent/awesome-design-md (MIT) nach data/designs/.
# Sie gehört nicht zum Repo. MIT gilt für die Dateien, nicht für Marken und Logos.
set -eu
cd "$(dirname "$0")"
DEST="${DKZ_DESIGNS:-data/designs}"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
git clone --quiet --depth 1 https://github.com/VoltAgent/awesome-design-md.git "$TMP/repo"
mkdir -p "$DEST"
for f in "$TMP"/repo/design-md/*/DESIGN.md; do
  name="$(basename "$(dirname "$f")")"
  mkdir -p "$DEST/$name"
  cp "$f" "$DEST/$name/DESIGN.md"
done
cp "$TMP/repo/LICENSE" "$DEST/LICENSE"
echo "$(find "$DEST" -name DESIGN.md | wc -l) Stile in $DEST"
