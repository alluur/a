#!/bin/sh
# Builds dist/acode-a-language-<version-code>-release.zip (plugin.json at the zip root).
set -eu
cd "$(dirname "$0")"
CODE=1                         # bump together with "version" in plugin.json
OUT="dist/acode-a-language-$CODE-release.zip"
mkdir -p dist
rm -f "$OUT"
zip -q -X -j "$OUT" plugin.json main.js icon.png readme.md changelogs.md
echo "$OUT"
unzip -l "$OUT"
