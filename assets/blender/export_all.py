"""Export every asset .blend to a raw .glb in assets/build/<category>/.

Usage: blender -b -P assets/blender/export_all.py -- [name ...]   (no names = all)
The look-dev scene exports itself when generated (see generators/lookdev.py); tracks (a .blend with a
`track` object) are exported by export_track.py.
"""
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from srlib.export import export_glb  # noqa: E402
from srlib.paths import BLEND_OUT, BUILD  # noqa: E402

CATEGORIES = ("bikes", "riders", "weapons", "agents", "vehicles", "tracks")

args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
for category in CATEGORIES:
    for blend in sorted((BLEND_OUT / category).glob("*.blend")):
        if args and blend.stem not in args:
            continue
        if blend.stem.endswith("_baked"):
            continue
        bpy.ops.wm.open_mainfile(filepath=str(blend))
        if "track" in bpy.data.objects:
            continue
        out = BUILD / category / f"{blend.stem}.glb"
        export_glb(out)
        print(f"[export] {category}/{blend.stem}.glb ({out.stat().st_size / 1024:.0f} KiB)")
