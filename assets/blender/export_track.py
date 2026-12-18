"""Export a generated track .blend: track.json, render chunks with baked light, the far-view proxy, the
shared materials and the instanced prop models, into assets/build/tracks/<id>/ (optimize.mjs makes the
runtime copies).

Usage: blender -b -P assets/blender/export_track.py -- <id> [--no-bake] [--chunks 0,3] [--samples 1024]
       [--reference]

Coordinates: game (x, y, z) = Blender (x, z, -y); a Blender rotation about +Z is the same game yaw.

Baked light holds the diffuse light the browser cannot compute: the sky, occluded by the street, plus
every bounce (the sun's included), i.e. INDIRECT with the sun lamp on + DIRECT with it off. It is baked
per face corner into the chunk meshes' COLOR_0 (divided by bakedLightScale) rather than into a texture:
the street is built from thousands of small separate parts, which a UV atlas would spend on margins.
The sun's direct light and shadows stay real-time, and static matte materials take no light from the
environment map at runtime (see docs/art-guide.md, lighting).
"""
import json
import math
import sys
import time
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from srlib import lighting  # noqa: E402
from srlib.export import export_glb  # noqa: E402
from srlib.paths import BLEND_OUT, BUILD, MATERIALS, RENDERS  # noqa: E402
from srlib.scene import decimated_copy, tri_count  # noqa: E402

FORMAT_VERSION = 2
LOD1_RATIO = 0.3
WORLD_STRENGTH = 0.8
SUN_CLAMP = 20.0
HDRI = "street_late"
EXPOSURE = 1.0  # stops; matches the browser's renderer.toneMappingExposure = 2 ** EXPOSURE


def game(v):
    return [round(float(v[0]), 4), round(float(v[2]), 4), round(float(-v[1]), 4)]


def yaw_of(obj):
    return round(float(obj.matrix_world.to_euler().z), 5)


def args():
    a = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    opts = {"id": a[0], "bake": "--no-bake" not in a, "reference": "--reference" in a,
            "samples": 1024, "chunks": None}
    for i, x in enumerate(a):
        if x == "--samples":
            opts["samples"] = int(a[i + 1])
        elif x == "--chunks":
            opts["chunks"] = [int(c) for c in a[i + 1].split(",")]
    return opts


def objects(prefix, suffix=""):
    return sorted((o for o in bpy.data.objects if o.name.startswith(prefix) and o.name.endswith(suffix)),
                  key=lambda o: o.name)


def curve_points(obj):
    mw = obj.matrix_world
    return [game(mw @ Vector(p.co[:3])) for p in obj.data.splines[0].points]


def trimesh(obj):
    me = obj.data
    me.calc_loop_triangles()
    mw = obj.matrix_world
    verts = []
    for v in me.vertices:
        verts += game(mw @ v.co)
    idx = []
    for t in me.loop_triangles:
        idx += list(t.vertices)
    return {"name": obj.name, "surface": obj["surface"], "vertices": verts, "indices": idx}


def metadata(track_id):
    root = bpy.data.objects["track"]
    centre = bpy.data.objects["centerline"]
    pts = [Vector(p.co[:3]) for p in centre.data.splines[0].points]
    length = sum((pts[(i + 1) % len(pts)] - pts[i]).length for i in range(len(pts)))
    lanes = [{"id": o.name, "direction": int(o["direction"]), "points": curve_points(o),
              "speedLimit": float(o["speed_limit"]), "closed": bool(o["closed"]),
              "next": json.loads(o["next"]) if "next" in o else []} for o in objects("lane_")]
    data = {
        "version": FORMAT_VERSION,
        "id": track_id,
        "name": root["name"],
        "laps": int(root["laps"]),
        "length": round(length, 2),
        **({"roadHalfWidth": float(root["road_half_width"])} if "road_half_width" in root else {}),
        "centerline": curve_points(centre),
        "racingLine": curve_points(bpy.data.objects["racingline"]),
        **network(),
        "spawns": [{"position": game(o.location), "yaw": yaw_of(o)} for o in objects("spawn_")],
        "checkpoints": [{"position": game(o.location), "yaw": yaw_of(o), "halfWidth": float(o["half_width"])}
                        for o in objects("checkpoint_")],
        "lanes": lanes,
        "sidewalks": [{"id": o.name, "points": curve_points(o), "closed": bool(o["closed"])} for o in objects("sidewalk_")
                      if o.type == "CURVE"],
        "crossings": [{"id": o.name, "a": game(o["a"]), "b": game(o["b"])} for o in objects("crossing_")],
        "cowZones": [{"id": o.name, "center": game(o.location), "halfExtents": [o.scale.x, o.scale.y], "yaw": yaw_of(o)}
                     for o in objects("cowzone_")],
        "dogSpots": [{"position": game(o.location), "yaw": yaw_of(o)} for o in objects("dogspot_")],
        "bumps": [{"position": game(o.location), "yaw": yaw_of(o), "halfLength": float(o["half_length"]),
                   "radius": float(o["radius"])} for o in objects("bump_") if o.type == "EMPTY"],
        "collision": {
            "trimeshes": [trimesh(o) for o in objects("", "_col") if o.type == "MESH"],
            "boxes": [{"name": o.name, "halfExtents": [round(o.scale.x, 4), round(o.scale.z, 4), round(o.scale.y, 4)],
                       "position": game(o.location), "yaw": yaw_of(o),
                       **({"knockable": True} if o.get("knockable") else {})} for o in objects("", "_colbox")],
        },
        "agents": json.loads(root["agents"]),
    }
    props = []
    for o in bpy.data.collections["props"].objects:
        entry = {"model": o["model"], "position": game(o.location), "yaw": yaw_of(o)}
        if "color" in o:
            entry["color"] = [round(float(c), 4) for c in o["color"]]
        props.append(entry)
    data["render"] = {"props": props}
    return data


def network():
    """The street network: branches off the route, side streets, junctions and plazas."""
    curves = lambda prefix: [o for o in objects(prefix) if o.type == "CURVE"]  # noqa: E731
    branches = []
    for o in curves("branch_"):
        sid = o.name[len("branch_"):]
        branches.append({"id": sid, "kind": o["kind"], "points": curve_points(o), "halfWidth": float(o["half_width"]),
                         "racingLine": curve_points(bpy.data.objects[f"branchline_{sid}"]),
                         "from": float(o["from_s"]), "to": float(o["to_s"])})
    sides = [{"id": o.name[len("side_"):], "kind": o["kind"], "points": curve_points(o), "halfWidth": float(o["half_width"])}
             for o in curves("side_")]
    junctions = []
    for o in objects("junction_"):
        j = {"id": o.name[len("junction_"):], "position": game(o.location), "paths": json.loads(o["paths"])}
        if o.get("signal"):
            j["signal"] = json.loads(o["signal"])
        junctions.append(j)
    plazas = [{"id": o.name, "points": curve_points(o)} for o in curves("plaza_")]
    return {"branches": branches, "sideStreets": sides, "junctions": junctions, "plazas": plazas}


def chunk_meshes():
    return [o for o in objects("chunk_", "_lod0")]


def make_lod1(lod0):
    """A fresh lod1 decimated from lod0 (after the bake, so it carries the baked light)."""
    old = bpy.data.objects.get(lod0.name.replace("_lod0", "_lod1"))
    if old:
        bpy.data.objects.remove(old, do_unlink=True)
    lod1 = decimated_copy(lod0, lod0.name.replace("_lod0", "_lod1"), int(tri_count(lod0) * LOD1_RATIO), lod0.parent)
    lod1.data.name = lod1.name
    lod1.hide_render = True
    return lod1


def export_materials(path, objs):
    """One small quad per material the chunks and proxy use; the client swaps them in by name."""
    import bmesh
    used = sorted({m for o in objs if o.type == "MESH" for m in o.data.materials if m}, key=lambda m: m.name)
    quads = []
    for i, mat in enumerate(used):
        bm = bmesh.new()
        bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=0.5)
        me = bpy.data.meshes.new(f"mat_{mat.name}")
        bm.to_mesh(me)
        bm.free()
        me.uv_layers.new(name="UVMap")
        me.materials.append(mat)
        obj = bpy.data.objects.new(f"mat_{mat.name}", me)
        obj.location = (i * 1.2, 0, 0)
        bpy.context.scene.collection.objects.link(obj)
        quads.append(obj)
    export_glb(path, quads)
    for q in quads:
        bpy.data.objects.remove(q, do_unlink=True)
    print(f"[track] {len(used)} materials -> {path.name}")


def chunk_info(lod0):
    root = lod0.parent
    c = Vector(root["center"])
    pts = [lod0.matrix_world @ Vector(b) for b in lod0.bound_box]
    radius = max(math.hypot(p.x - c.x, p.y - c.y) for p in pts)
    return game(c), round(radius, 2)


def setup_lighting(scene, out_dir):
    sky = lighting.extract_sun(MATERIALS / "hdri" / f"{HDRI}.hdr", out_dir / "env.hdr", WORLD_STRENGTH, SUN_CLAMP)
    sun = lighting.setup_world(scene, sky, WORLD_STRENGTH)
    print(f"[track] HDRI sun: {sky.describe()}")
    return sky, sun


def reference(scene, out_dir, samples):
    """Cycles render from behind the starting grid, for comparing with the browser."""
    cam = bpy.data.objects.new("ref_cam", bpy.data.cameras.new("ref_cam"))
    scene.collection.objects.link(cam)
    spawn = bpy.data.objects["spawn_08"]
    fwd = spawn.matrix_world.to_quaternion() @ Vector((0, 1, 0))
    cam.location = spawn.location - fwd * 6 + Vector((0, 0, 2.2))
    cam.rotation_euler = (fwd * 40 + Vector((0, 0, 1.2)) + spawn.location - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.lens = 24
    cam.data.clip_end = 2000
    scene.camera = cam
    lighting.cycles(scene, samples, EXPOSURE)
    scene.render.resolution_x, scene.render.resolution_y = 1600, 900
    path = RENDERS / f"{out_dir.name}_cycles.png"
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    print(f"[track] reference at {path}; camera {game(cam.location)} -> {game(fwd)}")
    return {"position": game(cam.location), "forward": game(fwd), "fovY": math.degrees(cam.data.angle_y)}


def main():
    opts = args()
    track_id = opts["id"]
    bpy.ops.wm.open_mainfile(filepath=str(BLEND_OUT / "tracks" / f"{track_id}.blend"))
    scene = bpy.context.scene
    out_dir = BUILD / "tracks" / track_id
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    data = metadata(track_id)
    sky, sun = setup_lighting(scene, out_dir)

    for name in ("collision", "markers", "proxy"):
        bpy.data.collections[name].hide_render = True
    ground = bpy.data.objects["ground"]
    ground.hide_render = False  # it bounces light into the lightmaps
    for c in bpy.data.collections["proxy"].objects:
        c.hide_render = c is not ground
    bpy.data.collections["proxy"].hide_render = False

    meshes = chunk_meshes()
    selected = [m for i, m in enumerate(meshes) if opts["chunks"] is None or i in opts["chunks"]]
    chunks = []
    for lod0 in meshes:
        old = bpy.data.objects.get(lod0.name.replace("_lod0", "_lod1"))
        if old:
            old.hide_render = True  # never in a bake or a render
        centre, radius = chunk_info(lod0)
        cid = lod0.parent.name
        chunks.append({"id": cid, "file": f"chunks/{cid}.glb", "center": centre, "radius": radius})
    print(f"[track] metadata in {time.time() - t0:.0f}s")

    scale_path = BLEND_OUT / "tracks" / f"{track_id}_bake.json"  # kept with the .blend, not shipped
    if opts["bake"]:
        lighting.cycles(scene, opts["samples"], EXPOSURE)
        raw = {}
        for lod0 in selected:
            t = time.time()
            sun.hide_render = False
            bounce = lighting.bake_diffuse_vertices(scene, lod0, {"INDIRECT"})
            sun.hide_render = True
            sky_direct = lighting.bake_diffuse_vertices(scene, lod0, {"DIRECT"})
            sun.hide_render = False
            raw[lod0] = lighting.smooth_corners(lod0, bounce + sky_direct)
            print(f"[track] baked {lod0.name} ({tri_count(lod0)} tris) in {time.time() - t:.0f}s")
        # One scale for the whole track, so neighbouring chunks meet without a seam. A partial bake keeps the
        # scale already chosen for the others.
        if opts["chunks"] is None or not scale_path.exists():
            scale = lighting.lightmap_scale(np.concatenate(list(raw.values())))
            scale_path.write_text(json.dumps({"scale": scale}))
        scale = json.loads(scale_path.read_text())["scale"]
        for lod0, rgb in raw.items():
            lighting.store_vertex_light(lod0, rgb, scale)
            make_lod1(lod0)
        bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_OUT / "tracks" / f"{track_id}_baked.blend"))
    scale = json.loads(scale_path.read_text())["scale"] if scale_path.exists() else 1.0

    ref = reference(scene, out_dir, 128) if opts["reference"] else None

    # Geometry.
    for lod0 in selected:
        root = lod0.parent
        export_glb(out_dir / "chunks" / f"{root.name}.glb", [root, lod0, bpy.data.objects.get(lod0.name.replace("_lod0", "_lod1")) or make_lod1(lod0)],
                   images=False, vertex_colors=True)
    proxy = list(bpy.data.collections["proxy"].objects)
    export_glb(out_dir / "proxy.glb", proxy, images=False)
    export_materials(out_dir / "materials.glb", meshes + proxy)
    templates = bpy.data.collections["templates"]
    scene.collection.children.link(templates)
    for tmpl in templates.objects:
        if "model" in tmpl:
            export_glb(out_dir / "props" / f"{tmpl['model']}.glb", [tmpl])
    scene.collection.children.unlink(templates)

    data["render"].update({
        "chunks": chunks,
        "proxy": "proxy.glb",
        "lighting": {
            "sun": {"direction": game(sky.to_sun), "intensity": round(sky.strength, 4), "color": list(sky.colour)},
            "environment": {"hdri": "env.hdr", "intensity": WORLD_STRENGTH},
            "exposure": EXPOSURE,
            "bakedLightScale": round(scale, 5),
            "lut": "grade.cube",
        },
    })
    if ref:
        data["render"]["reference"] = ref
    (out_dir / "track.json").write_text(json.dumps(data, separators=(",", ":")))
    print(f"[track] wrote {out_dir / 'track.json'} ({len(data['collision']['boxes'])} boxes, "
          f"{len(data['render']['props'])} props) in {time.time() - t0:.0f}s")


main()
