#!/usr/bin/env bash
# Full asset build: catalog -> CC0 materials -> sign atlas -> Blender generate -> glTF export (tracks: data,
# baked light, LUT) -> optimise -> budget and track checks.
# Usage: pnpm assets:build [asset ...]   (no names = everything, look-dev scene included)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
command -v blender >/dev/null || { echo "blender (5.x) not on PATH" >&2; exit 1; }

npx tsx assets/scripts/export-catalog.ts
node assets/scripts/fetch-materials.mjs
[[ -x .tools/ktx/bin/ktx ]] || bash assets/scripts/setup-tools.sh

node assets/scripts/make-sign-atlas.mjs

TRACKS=(vn-old-quarter)
blender -b -P assets/blender/generate.py -- "$@"
blender -b -P assets/blender/export_all.py -- "$@"
for track in "${TRACKS[@]}"; do
  if [[ $# -eq 0 || " $* " == *" $track "* ]]; then
    blender -b -P assets/blender/export_track.py -- "$track" --reference
    node assets/scripts/make-lut.mjs "$track"
  fi
done
node assets/scripts/optimize.mjs "$@"
pnpm assets:check
