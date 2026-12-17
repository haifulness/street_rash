#!/usr/bin/env bash
# Full asset build: catalog -> CC0 materials -> Blender generate -> glTF export -> optimise -> budget check.
# Usage: pnpm assets:build [asset ...]   (no names = everything, look-dev scene included)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
command -v blender >/dev/null || { echo "blender (5.x) not on PATH" >&2; exit 1; }

npx tsx assets/scripts/export-catalog.ts
node assets/scripts/fetch-materials.mjs
[[ -x .tools/ktx/bin/ktx ]] || bash assets/scripts/setup-tools.sh

blender -b -P assets/blender/generate.py -- "$@"
blender -b -P assets/blender/export_all.py -- "$@"
node assets/scripts/optimize.mjs "$@"
node assets/scripts/check-budgets.mjs
