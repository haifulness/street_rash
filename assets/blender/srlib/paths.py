from pathlib import Path

ASSETS = Path(__file__).resolve().parents[2]
REPO = ASSETS.parent
MATERIALS = ASSETS / "materials"
BLEND_OUT = ASSETS / "blender"
BUILD = ASSETS / "build"
RENDERS = ASSETS / "renders"
