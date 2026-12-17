"""Render a quick look at a generated asset and print triangle counts per LOD.

Usage: blender -b <asset.blend> -P assets/blender/preview.py -- <out.png> [side|front|three_quarter|rear] [samples]
"""
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from srlib.paths import MATERIALS  # noqa: E402
from srlib.scene import tri_count  # noqa: E402

args = sys.argv[sys.argv.index("--") + 1:]
out = args[0]
view = args[1] if len(args) > 1 else "three_quarter"
samples = int(args[2]) if len(args) > 2 else 64
anim = args[3] if len(args) > 3 else None
frame = int(args[4]) if len(args) > 4 else 0

scene = bpy.context.scene
for obj in scene.objects:
    ad = obj.animation_data
    if ad and ad.nla_tracks:
        for track in ad.nla_tracks:
            track.mute = track.name != anim
scene.frame_set(frame)
counts = {}
for obj in scene.objects:
    if obj.type != "MESH":
        continue
    lod = next((f"lod{i}" for i in range(3) if obj.name.endswith(f"_lod{i}")), "other")
    counts[lod] = counts.get(lod, 0) + tri_count(obj)
    hidden = lod in ("lod1", "lod2") or (obj.name.startswith("upgrade_") and not obj.name.endswith("_1"))
    obj.hide_render = hidden
print("[preview] triangles:", ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))

# bounds of visible meshes
pts = [o.matrix_world @ Vector(c) for o in scene.objects if o.type == "MESH" and not o.hide_render for c in o.bound_box]
lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
center = (lo + hi) / 2
size = max((hi - lo).length, 0.5)
print(f"[preview] size x={hi.x - lo.x:.2f} y={hi.y - lo.y:.2f} z={hi.z - lo.z:.2f} m")

# world: HDRI
world = bpy.data.worlds.new("preview")
scene.world = world
world.use_nodes = True
nt = world.node_tree
env = nt.nodes.new("ShaderNodeTexEnvironment")
env.image = bpy.data.images.load(str(MATERIALS / "hdri" / "street_day.hdr"))
nt.links.new(env.outputs["Color"], nt.nodes["Background"].inputs["Color"])
nt.nodes["Background"].inputs["Strength"].default_value = 1.0

# ground
bpy.ops.mesh.primitive_plane_add(size=size * 8, location=(center.x, center.y, 0))
ground = bpy.context.object
gm = bpy.data.materials.new("ground")
gm.use_nodes = True
gm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.18, 0.18, 0.18, 1)
gm.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.9
ground.data.materials.append(gm)

sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
sun.data.energy = 3.0
sun.data.angle = math.radians(2)
sun.rotation_euler = (math.radians(50), 0, math.radians(140))
scene.collection.objects.link(sun)

dirs = {"side": Vector((1, 0, 0.12)), "front": Vector((0, 1, 0.15)), "rear": Vector((0, -1, 0.2)),
        "three_quarter": Vector((1, 0.9, 0.45)), "top": Vector((0.01, 0, 1))}
d = dirs[view].normalized()
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
cam.data.lens = 70
scene.collection.objects.link(cam)
cam.location = center + d * size * 2.2
cam.rotation_euler = (center - cam.location).to_track_quat("-Z", "Y").to_euler()
scene.camera = cam

scene.render.engine = "CYCLES"
scene.cycles.samples = samples
scene.cycles.use_denoising = True
scene.cycles.device = "GPU"
prefs = bpy.context.preferences.addons["cycles"].preferences
prefs.compute_device_type = "METAL"
prefs.get_devices()
for dev in prefs.devices:
    dev.use = True
scene.render.resolution_x = 1280
scene.render.resolution_y = 800
scene.view_settings.view_transform = "AgX"
scene.render.filepath = out
bpy.ops.render.render(write_still=True)
print("[preview] wrote", out)
