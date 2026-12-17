"""Build asset .blend files from the generator scripts.

Usage: blender -b -P assets/blender/generate.py -- [asset ...]   (no names = all)
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from srlib import materials  # noqa: E402
from srlib.paths import BLEND_OUT, BUILD  # noqa: E402
from srlib.scene import reset, save  # noqa: E402


def _bikes():
    from generators import bikes

    catalog = {b["id"]: b for b in json.loads((BUILD / "catalog.json").read_text())["bikes"]}
    return {bike_id: ("bikes", lambda b=catalog[bike_id], f=fn: f(b)) for bike_id, fn in bikes.BUILDERS.items()}


def registry():
    reg = {}
    reg.update(_bikes())
    for module in ("rider", "weapons", "agents", "car", "facade", "lookdev", "track"):
        try:
            mod = __import__(f"generators.{module}", fromlist=["ASSETS"])
        except ModuleNotFoundError as e:
            if e.name == f"generators.{module}":
                continue
            raise
        reg.update(mod.ASSETS)
    return reg


def main():
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    reg = registry()
    names = args or list(reg)
    unknown = [n for n in names if n not in reg]
    if unknown:
        raise SystemExit(f"unknown assets: {unknown}; known: {sorted(reg)}")
    for name in names:
        category, build = reg[name]
        t = time.time()
        reset()
        materials.clear_cache()
        build()
        path = BLEND_OUT / category / f"{name}.blend"
        save(path)
        print(f"[generate] {name} -> {path.relative_to(BLEND_OUT.parent.parent)} ({time.time() - t:.1f}s)")


main()
