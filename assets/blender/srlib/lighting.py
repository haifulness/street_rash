"""Sun and sky set-up shared by the look-dev scene and the tracks.

HDRIs carry the sun as a few very bright pixels. Cycles shadows them; a browser's image-based light
cannot. `extract_sun` moves that energy into a sun lamp so both renderers light a scene the same way.
"""
import math
from dataclasses import dataclass

import bpy
import numpy as np
from mathutils import Vector

LUMA = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)


@dataclass
class Sky:
    to_sun: Vector
    """Unit vector towards the sun (Blender axes)."""
    strength: float
    """Sun irradiance, W/m^2 (three's DirectionalLight.intensity)."""
    colour: tuple
    image: bpy.types.Image
    """The clamped HDRI, sun removed."""

    def describe(self):
        el = math.degrees(math.asin(self.to_sun.z))
        az = math.degrees(math.atan2(self.to_sun.y, self.to_sun.x))
        return f"elevation {el:.1f} deg, azimuth {az:.1f} deg, {self.strength:.2f} W/m2, colour {self.colour}"


def extract_sun(path, browser_copy, world_strength, clamp=20.0):
    """Clamp pixels brighter than `clamp` and turn the removed energy into a sun.

    Direction: the energy-weighted mean direction of the removed light. Strength: the irradiance it
    delivered (times `world_strength`, the world's background strength). Colour: the removed energy's
    colour. Writes `<name>_nosun.hdr` next to the source and a 1024x512 copy at `browser_copy`.
    """
    img = bpy.data.images.load(str(path))
    w, h = img.size
    px = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    px = px.reshape(h, w, 4)
    rgb = px[:, :, :3]
    lum = rgb @ LUMA
    scale = np.where(lum > clamp, clamp / np.maximum(lum, 1e-6), 1.0)[:, :, None]
    excess = rgb * (1 - scale)
    # Blender equirect: row 0 is the bottom (v = 0); u = atan2(y, -x) / 2pi + 0.5.
    theta = ((np.arange(h) + 0.5) / h - 0.5) * math.pi
    phi = ((np.arange(w) + 0.5) / w - 0.5) * 2 * math.pi
    ct, st = np.cos(theta)[:, None], np.sin(theta)[:, None]
    dirs = np.stack([-np.cos(phi)[None, :] * ct, np.sin(phi)[None, :] * ct, np.broadcast_to(st, (h, w))], -1)
    d_omega = (2 * math.pi / w) * (math.pi / h) * np.cos(theta)[:, None]
    weight = (excess @ LUMA) * d_omega
    to_sun = Vector((weight[:, :, None] * dirs).sum((0, 1))).normalized()
    irradiance = (excess * d_omega[:, :, None]).sum((0, 1)) * world_strength
    strength = float(irradiance @ LUMA)
    colour = tuple(round(float(c), 4) for c in irradiance / max(irradiance.max(), 1e-6))

    rgb *= scale
    img.pixels.foreach_set(px.ravel())
    img.file_format = "HDR"
    img.filepath_raw = str(path.with_name(f"{path.stem}_nosun.hdr"))
    img.save()
    small = img.copy()
    small.scale(1024, 512)
    small.file_format = "HDR"
    browser_copy.parent.mkdir(parents=True, exist_ok=True)
    small.filepath_raw = str(browser_copy)
    small.save()
    bpy.data.images.remove(small)
    return Sky(to_sun, strength, colour, img)


def setup_world(scene, sky, world_strength, sun_angle_deg=0.6):
    """World from the clamped HDRI plus the extracted sun lamp."""
    world = bpy.data.worlds.new("sky")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    env = nt.nodes.new("ShaderNodeTexEnvironment")
    env.image = sky.image
    nt.links.new(env.outputs["Color"], nt.nodes["Background"].inputs["Color"])
    nt.nodes["Background"].inputs["Strength"].default_value = world_strength
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy = sky.strength
    sun.data.color = sky.colour
    sun.data.angle = math.radians(sun_angle_deg)
    sun.rotation_euler = sky.to_sun.to_track_quat("Z", "Y").to_euler()
    scene.collection.objects.link(sun)
    return sun


def cycles(scene, samples, exposure=0.0):
    """Cycles on the Metal GPU, denoised, AgX view."""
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
    scene.view_settings.exposure = exposure


def lightmap_uv(obj, name="Lightmap", margin=0.004):
    """Add a non-overlapping UV layer for lightmaps (smart project, whole mesh) after the existing ones."""
    bpy.context.view_layer.objects.active = obj
    for o in bpy.context.scene.objects:
        o.select_set(o == obj)
    uv = obj.data.uv_layers.new(name=name)
    obj.data.uv_layers.active = uv
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=margin, area_weight=0.0, scale_to_bounds=True)
    bpy.ops.object.mode_set(mode="OBJECT")
    obj.data.uv_layers.active = obj.data.uv_layers[0]
    obj.data.uv_layers[0].active_render = True


def bake_diffuse(scene, obj, size, passes, uv="Lightmap", margin=6):
    """Bake the diffuse lighting (no albedo) `passes` ({"DIRECT"}, {"INDIRECT"} or both) of `obj` into
    a float RGB array (size*size, 3), bottom row first. Uses the scene's current Cycles settings."""
    img = bpy.data.images.new("lightmap_bake", size, size, float_buffer=True)
    added = []
    for mat in obj.data.materials:
        node = mat.node_tree.nodes.new("ShaderNodeTexImage")
        node.image = img
        mat.node_tree.nodes.active = node
        added.append((mat, node))
    obj.data.uv_layers.active = obj.data.uv_layers[uv]
    bpy.context.view_layer.objects.active = obj
    for o in scene.objects:
        o.select_set(o == obj)
    bpy.ops.object.bake(type="DIFFUSE", pass_filter=set(passes), margin=margin, use_clear=True, uv_layer=uv)
    obj.data.uv_layers.active = obj.data.uv_layers[0]
    for mat, node in added:
        mat.node_tree.nodes.remove(node)
    px = np.empty(size * size * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    bpy.data.images.remove(img)
    return px.reshape(-1, 4)[:, :3].copy()


def bake_diffuse_vertices(scene, obj, passes, attr="bake"):
    """Bake the diffuse lighting (no albedo) `passes` of `obj` per face corner; returns float RGB
    (corners, 3). For meshes built from many separate small parts, where a UV atlas would be mostly
    margins. Uses the scene's current Cycles settings."""
    me = obj.data
    col = me.color_attributes.get(attr) or me.color_attributes.new(attr, "FLOAT_COLOR", "CORNER")
    me.color_attributes.active_color = col
    bpy.context.view_layer.objects.active = obj
    for o in scene.objects:
        o.select_set(o == obj)
    bpy.ops.object.bake(type="DIFFUSE", pass_filter=set(passes), target="VERTEX_COLORS", use_clear=True)
    px = np.empty(len(me.loops) * 4, dtype=np.float32)
    col.data.foreach_get("color", px)
    return px.reshape(-1, 4)[:, :3].copy()


def smooth_corners(obj, rgb):
    """Average the baked values of corners that share a vertex and face the same way, so coplanar
    neighbouring faces meet without a step (each corner is baked, and is noisy, on its own)."""
    me = obj.data
    n = len(me.loops)
    vidx = np.empty(n, dtype=np.int64)
    me.loops.foreach_get("vertex_index", vidx)
    normals = np.empty(n * 3, dtype=np.float32)
    me.corner_normals.foreach_get("vector", normals)
    q = np.round(normals.reshape(-1, 3) * 8).astype(np.int64) + 8  # ~7 degree buckets
    key = ((vidx * 17 + q[:, 0]) * 17 + q[:, 1]) * 17 + q[:, 2]
    _, group = np.unique(key, return_inverse=True)
    sums = np.zeros((group.max() + 1, 3), dtype=np.float64)
    np.add.at(sums, group, rgb)
    counts = np.bincount(group).astype(np.float64)[:, None]
    return (sums / counts)[group].astype(np.float32)


def store_vertex_light(obj, rgb, scale, attr="Lightmap"):
    """Write linear `rgb / scale`, clamped to [0, 1], as the mesh's active corner colour (exported as COLOR_0)."""
    me = obj.data
    for a in list(me.color_attributes):
        me.color_attributes.remove(a)
    col = me.color_attributes.new(attr, "FLOAT_COLOR", "CORNER")
    out = np.ones((len(me.loops), 4), dtype=np.float32)
    out[:, :3] = np.clip(rgb / scale, 0, 1)
    col.data.foreach_set("color", out.ravel())
    me.color_attributes.active_color = col
    me.color_attributes.render_color_index = 0


def lightmap_scale(rgb, percentile=99.7):
    """The value that maps to 1.0 in an encoded lightmap (the client multiplies it back)."""
    return float(max(np.percentile(rgb, percentile), 1e-3))


def save_lightmap(rgb, size, scale, path):
    """Write linear `rgb / scale`, clamped and sRGB-encoded, as an 8-bit PNG."""
    lin = np.clip(rgb / scale, 0, 1)
    enc = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.power(lin, 1 / 2.4) - 0.055)
    out = bpy.data.images.new("lightmap_out", size, size, alpha=False)
    out.colorspace_settings.name = "Non-Color"
    o = np.ones((size * size, 4), dtype=np.float32)
    o[:, :3] = enc
    out.pixels.foreach_set(o.ravel())
    path.parent.mkdir(parents=True, exist_ok=True)
    out.filepath_raw = str(path)
    out.file_format = "PNG"
    out.save()
    bpy.data.images.remove(out)
