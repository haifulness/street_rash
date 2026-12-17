"""Look-dev street corner: the same scene rendered by Cycles (ground truth) and by the browser.

Builds a short old-quarter street from the kit, places generated assets, bakes an indirect-light lightmap
for the static street, renders a Cycles reference and writes everything the browser page needs:
  assets/build/lookdev/street_static.glb   static street with a second UV set (TEXCOORD_1) for the lightmap
  assets/build/lookdev/lightmap.png        sRGB-encoded indirect light; multiply by layout.lightmap.scale
  assets/build/lookdev/layout.json         asset placements, clips, camera, sun, exposure (game coordinates)
  assets/renders/lookdev_cycles.png        the reference render (also copied to the build as reference.png)
"""
import json
import math
import random
import shutil

import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

from generators import facade as F
from srlib import materials
from srlib.export import export_glb
from srlib.paths import BLEND_OUT, BUILD, MATERIALS, RENDERS
from srlib.scene import join

OUT = BUILD / "lookdev"
LIGHTMAP_SIZE = 2048
BAKE_SAMPLES = 64
RENDER_SAMPLES = 128
SUN_CLAMP = 20.0  # HDRI luminance above this is the sun, moved into a lamp (see extract_sun)
WORLD_STRENGTH = 0.8
EXPOSURE = 0.0
CAMERA = {"location": (2.3, 9.5, 1.55), "target": (-0.9, -6.0, 2.3), "hfov": 70.0}


def to_game(v):
    """Blender (x, y, z) -> game/glTF (x, z, -y)."""
    return [round(v[0], 4), round(v[2], 4), round(-v[1], 4)]


def place_parts(parts, location, yaw_deg):
    m = Matrix.Translation(Vector(location)) @ Matrix.Rotation(math.radians(yaw_deg), 4, "Z")
    for p in parts:
        p.matrix_world = m @ p.matrix_world
    return parts


def build_street():
    rnd = random.Random(7)
    static = []
    tints = list(F.PLASTER_TINTS)
    for side, x, yaw in (("west", -6.6, -90), ("east", 6.6, 90)):
        for i in range(6):
            y = -10 + 4 * i
            m = F.mats(rnd.choice(tints))
            z = 0.15
            static += place_parts(F.shop(m, sign=rnd.randrange(4), seed=i + (10 if side == "east" else 0)), (x, y, z), yaw)
            z += F.SHOP_H
            for _ in range(rnd.choice((1, 2, 2, 3))):
                parts = F.floor_balcony(m) if rnd.random() < 0.5 else F.floor_window(m, (rnd.random() < 0.5, rnd.random() < 0.5))
                static += place_parts(parts, (x, y, z), yaw)
                z += F.FLOOR_H
            static += place_parts(F.roof(m), (x, y, z), yaw)
        m = F.mats("grey")
        static += place_parts(F.sidewalk(m, 2.6, 24.0), (x, 0, 0), yaw)
    m = F.mats("grey")
    static += place_parts(F.road(m, 8.0, 24.0), (-4.0, 0, 0), -90)
    for y in (-9.0, 9.0):
        static += place_parts(F.pole(m), (-4.35, y, 0.15), 0)
    from srlib.scene import mesh_object
    static.append(mesh_object("cables_along", F.cables((-4.35, -9, 8.4), (-4.35, 9, 8.4), 10, 0.9), m["iron"]))
    static.append(mesh_object("cables_across", F.cables((-4.35, 9, 8.3), (6.5, 6.5, 7.2), 7, 0.7, seed=4), m["iron"]))
    static.append(mesh_object("cables_across2", F.cables((-4.35, -9, 8.3), (6.5, -11, 7.6), 6, 0.6, seed=9), m["iron"]))
    for y, seed in ((-5.5, 5), (7.5, 6)):
        static += place_parts(F.tree(seed), (5.6, y, 0.15), 0)
    for dx, dy, col in ((0.0, 0.0, (0.05, 0.2, 0.6)), (0.55, 0.35, (0.6, 0.05, 0.04)), (0.1, 0.75, (0.05, 0.2, 0.6))):
        static += place_parts(F.stool(col), (5.0 + dx, 1.5 + dy, 0.15), 0)
    static += place_parts(F.table(), (5.4, 1.9, 0.15), 0)
    return join(static, "street_static")


def append(asset, category, location, yaw_deg, clip=None, frame=0):
    """Append an asset hierarchy from its generated .blend; returns (root, layout entry)."""
    path = BLEND_OUT / category / f"{asset}.blend"
    with bpy.data.libraries.load(str(path)) as (src, dst):
        dst.objects = list(src.objects)
    roots = []
    for o in dst.objects:
        bpy.context.scene.collection.objects.link(o)
        if o.parent is None:
            roots.append(o)
    root = roots[0]
    root.location = location
    root.rotation_euler = (0, 0, root.rotation_euler.z + math.radians(yaw_deg))
    for o in dst.objects:
        if o.name.split(".")[0].endswith(("_lod1", "_lod2")) or (o.name.startswith("upgrade_") and not o.name.startswith("upgrade_nitro_1")):
            o.hide_render = True
        ad = o.animation_data
        if ad and ad.nla_tracks:
            for t in ad.nla_tracks:
                t.mute = t.name != clip
    entry = {"asset": asset, "position": to_game(location), "yaw": round(math.radians(yaw_deg), 5), "clip": clip, "time": frame / 30}
    return root, dst.objects, entry


def attach(child_root, parent_socket):
    bpy.context.view_layer.update()
    child_root.parent = parent_socket
    child_root.matrix_parent_inverse.identity()
    child_root.location = (0, 0, 0)
    child_root.rotation_euler = (0, 0, child_root.rotation_euler.z)


def extract_sun(path):
    """Split the HDRI's sun out into a lamp, so both renderers shadow it the same way.

    Pixels brighter than SUN_CLAMP are clamped; the energy removed becomes the lamp: its direction is
    the energy-weighted mean direction, its strength the irradiance it delivered (W/m^2, times
    WORLD_STRENGTH), its colour the removed energy's colour. Writes the clamped HDRI for Cycles and a
    1k copy for the browser. Returns (to_sun, strength, colour, clamped image).
    """
    img = bpy.data.images.load(str(path))
    w, h = img.size
    px = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    px = px.reshape(h, w, 4)
    rgb = px[:, :, :3]
    lum = rgb @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
    hot = lum > SUN_CLAMP
    scale = np.where(hot, SUN_CLAMP / np.maximum(lum, 1e-6), 1.0)[:, :, None]
    excess = rgb * (1 - scale)
    # Blender equirect: row 0 is the bottom (v = 0); u = atan2(y, -x) / 2pi + 0.5.
    v = (np.arange(h) + 0.5) / h
    u = (np.arange(w) + 0.5) / w
    theta = (v - 0.5) * math.pi
    phi = (u - 0.5) * 2 * math.pi
    ct, st = np.cos(theta)[:, None], np.sin(theta)[:, None]
    dirs = np.stack([-np.cos(phi)[None, :] * ct, np.sin(phi)[None, :] * ct, np.broadcast_to(st, (h, w))], -1)
    d_omega = (2 * math.pi / w) * (math.pi / h) * np.cos(theta)[:, None]
    weight = (excess @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)) * d_omega
    to_sun = Vector((weight[:, :, None] * dirs).sum((0, 1))).normalized()
    irradiance = (excess * d_omega[:, :, None]).sum((0, 1)) * WORLD_STRENGTH
    strength = float(irradiance @ np.array([0.2126, 0.7152, 0.0722]))
    colour = tuple(float(c) for c in irradiance / max(irradiance.max(), 1e-6))

    rgb *= scale
    img.pixels.foreach_set(px.ravel())
    img.file_format = "HDR"
    img.filepath_raw = str(path.with_name(f"{path.stem}_nosun.hdr"))
    img.save()
    small = img.copy()
    small.scale(1024, 512)
    small.file_format = "HDR"
    OUT.mkdir(parents=True, exist_ok=True)
    small.filepath_raw = str(OUT / "env.hdr")
    small.save()
    return to_sun, strength, colour, img


def setup_light(scene):
    to_sun, strength, colour, image = extract_sun(MATERIALS / "hdri" / "street_day.hdr")
    world = bpy.data.worlds.new("lookdev")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    env = nt.nodes.new("ShaderNodeTexEnvironment")
    env.image = image
    nt.links.new(env.outputs["Color"], nt.nodes["Background"].inputs["Color"])
    nt.nodes["Background"].inputs["Strength"].default_value = WORLD_STRENGTH
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy = strength
    sun.data.color = colour
    sun.data.angle = math.radians(0.6)
    sun.rotation_euler = to_sun.to_track_quat("Z", "Y").to_euler()
    scene.collection.objects.link(sun)
    el = math.degrees(math.asin(to_sun.z))
    az = math.degrees(math.atan2(to_sun.y, to_sun.x))
    print(f"[lookdev] HDRI sun: elevation {el:.1f} deg, azimuth {az:.1f} deg, {strength:.2f} W/m2, colour {colour}")
    return to_sun, strength, colour


def setup_camera(scene):
    cam = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
    cam.data.sensor_fit = "HORIZONTAL"
    cam.data.angle = math.radians(CAMERA["hfov"])
    cam.data.clip_start = 0.1
    cam.location = CAMERA["location"]
    cam.rotation_euler = (Vector(CAMERA["target"]) - Vector(CAMERA["location"])).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(cam)
    scene.camera = cam


def cycles(scene, samples):
    scene.render.engine = "CYCLES"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    scene.cycles.device = "GPU"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "METAL"
    prefs.get_devices()
    for d in prefs.devices:
        d.use = True
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = EXPOSURE


def lightmap_uv(obj):
    bpy.context.view_layer.objects.active = obj
    for o in bpy.context.scene.objects:
        o.select_set(o == obj)
    uv = obj.data.uv_layers.new(name="Lightmap")
    obj.data.uv_layers.active = uv
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.004, area_weight=0.0, scale_to_bounds=True)
    bpy.ops.object.mode_set(mode="OBJECT")
    obj.data.uv_layers.active = obj.data.uv_layers[0]
    obj.data.uv_layers[0].active_render = True


def bake_lightmap(scene, obj, dynamic):
    img = bpy.data.images.new("lightmap_bake", LIGHTMAP_SIZE, LIGHTMAP_SIZE, float_buffer=True)
    added = []
    for mat in obj.data.materials:
        node = mat.node_tree.nodes.new("ShaderNodeTexImage")
        node.image = img
        mat.node_tree.nodes.active = node
        added.append((mat, node))
    for o in dynamic:
        o.hide_render = True
    cycles(scene, BAKE_SAMPLES)
    obj.data.uv_layers.active = obj.data.uv_layers["Lightmap"]
    bpy.context.view_layer.objects.active = obj
    for o in scene.objects:
        o.select_set(o == obj)
    bpy.ops.object.bake(type="DIFFUSE", pass_filter={"INDIRECT"}, margin=6, use_clear=True, uv_layer="Lightmap")
    obj.data.uv_layers.active = obj.data.uv_layers[0]
    for mat, node in added:
        mat.node_tree.nodes.remove(node)
    for o in dynamic:
        o.hide_render = False
    px = np.empty(LIGHTMAP_SIZE * LIGHTMAP_SIZE * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    rgb = px.reshape(-1, 4)[:, :3]
    scale = float(max(np.percentile(rgb, 99.7), 1e-3))
    lin = np.clip(rgb / scale, 0, 1)
    enc = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.power(lin, 1 / 2.4) - 0.055)
    out = bpy.data.images.new("lightmap", LIGHTMAP_SIZE, LIGHTMAP_SIZE, alpha=False)
    out.colorspace_settings.name = "Non-Color"
    o = np.ones((LIGHTMAP_SIZE * LIGHTMAP_SIZE, 4), dtype=np.float32)
    o[:, :3] = enc
    out.pixels.foreach_set(o.ravel())
    OUT.mkdir(parents=True, exist_ok=True)
    out.filepath_raw = str(OUT / "lightmap.png")
    out.file_format = "PNG"
    out.save()
    return scale


def build_lookdev():
    scene = bpy.context.scene
    scene.render.fps = 30
    street = build_street()
    layout = []
    dynamic = []

    bike, objs, entry = append("sparrow-110", "bikes", (0.9, 3.2, 0.0), 168)
    layout.append(entry)
    dynamic += objs
    rider, robjs, rentry = append("rider", "riders", (0, 0, 0), 0, clip="upright")
    seat = next(o for o in objs if o.name.startswith("socket_seat"))
    attach(rider, seat)
    rentry.update({"attach": "socket_seat", "parent": len(layout) - 1})
    layout.append(rentry)
    dynamic += robjs
    for loc, yaw in (((-5.4, -2.6, 0.15), -100), ((-5.45, -1.6, 0.15), -104)):
        _, objs, entry = append("sparrow-110", "bikes", loc, yaw)
        layout.append(entry)
        dynamic += objs
    for asset, cat, loc, yaw, clip, frame in (
        ("agent_pedestrian", "agents", (-4.9, 5.8, 0.15), 200, "walk", 8),
        ("agent_dog", "agents", (-3.2, 0.6, 0.0), 65, "idle", 0),
        ("car_sedan", "vehicles", (2.6, -9.5, 0.0), 0, None, 0),
    ):
        _, objs, entry = append(asset, cat, loc, yaw, clip, frame)
        layout.append(entry)
        dynamic += objs
    scene.frame_set(8)

    to_sun, sun_strength, sun_colour = setup_light(scene)
    setup_camera(scene)

    lightmap_uv(street)
    scale = bake_lightmap(scene, street, dynamic)
    export_glb(OUT / "street_static.glb", [street])

    # Cycles reference
    cycles(scene, RENDER_SAMPLES)
    scene.render.resolution_x, scene.render.resolution_y = 1600, 900
    RENDERS.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(RENDERS / "lookdev_cycles.png")
    bpy.ops.render.render(write_still=True)
    shutil.copyfile(RENDERS / "lookdev_cycles.png", OUT / "reference.png")

    aspect = 1600 / 900
    vfov = 2 * math.degrees(math.atan(math.tan(math.radians(CAMERA["hfov"]) / 2) / aspect))
    data = {
        "camera": {"position": to_game(CAMERA["location"]), "target": to_game(CAMERA["target"]), "vfov": round(vfov, 3), "aspect": aspect},
        "sun": {"direction": to_game(to_sun), "intensity": round(sun_strength, 4), "color": [round(c, 4) for c in sun_colour]},
        "environment": {"hdri": "env.hdr", "intensity": WORLD_STRENGTH},
        "exposure": EXPOSURE,
        "toneMapping": "AgX",
        "lightmap": {"file": "lightmap.png", "scale": scale, "uv": 1},
        "static": "street_static.glb",
        "placements": layout,
    }
    (OUT / "layout.json").write_text(json.dumps(data, indent=2))
    print(f"[lookdev] lightmap scale {scale:.3f}; reference at {RENDERS / 'lookdev_cycles.png'}")


ASSETS = {"lookdev": ("lookdev", build_lookdev)}
