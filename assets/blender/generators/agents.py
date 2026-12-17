"""Ambient agents: street dog, cow (rigged quadrupeds) and a pedestrian (MPFB human).

Quadrupeds are built from a node graph: a skin modifier gives the body, the same graph gives the bones,
and weights come from distance to each bone. They face +Y in Blender. Clips: idle, walk, trot (dog)
or flee, flinch; all loop except flinch.
"""
import math

import bpy
from mathutils import Matrix, Vector

from srlib import materials, shapes
from srlib import rig as R
from srlib.scene import apply_modifiers, decimated_copy, empty, link, set_props, tri_count

FPS = 30

# name: (parent, position, radius)
DOG = {
    "hips": (None, (0, -0.22, 0.50), 0.085),
    "belly": ("hips", (0, 0.0, 0.49), 0.10),
    "chest": ("belly", (0, 0.20, 0.52), 0.11),
    "neck": ("chest", (0, 0.31, 0.63), 0.065),
    "head": ("neck", (0, 0.39, 0.71), 0.072),
    "snout": ("head", (0, 0.50, 0.67), 0.038),
    "nose": ("snout", (0, 0.555, 0.66), 0.02),
    "ear_l": ("head", (0.05, 0.37, 0.84), 0.01),
    "ear_r": ("head", (-0.05, 0.37, 0.84), 0.01),
    "shoulder_l": ("chest", (0.07, 0.24, 0.46), 0.05),
    "elbow_l": ("shoulder_l", (0.07, 0.22, 0.29), 0.032),
    "wrist_l": ("elbow_l", (0.07, 0.24, 0.08), 0.02),
    "paw_fl": ("wrist_l", (0.07, 0.28, 0.022), 0.026),
    "shoulder_r": ("chest", (-0.07, 0.24, 0.46), 0.05),
    "elbow_r": ("shoulder_r", (-0.07, 0.22, 0.29), 0.032),
    "wrist_r": ("elbow_r", (-0.07, 0.24, 0.08), 0.02),
    "paw_fr": ("wrist_r", (-0.07, 0.28, 0.022), 0.026),
    "hip_l": ("hips", (0.075, -0.22, 0.45), 0.06),
    "knee_l": ("hip_l", (0.075, -0.15, 0.29), 0.036),
    "hock_l": ("knee_l", (0.075, -0.27, 0.13), 0.02),
    "paw_bl": ("hock_l", (0.075, -0.24, 0.022), 0.026),
    "hip_r": ("hips", (-0.075, -0.22, 0.45), 0.06),
    "knee_r": ("hip_r", (-0.075, -0.15, 0.29), 0.036),
    "hock_r": ("knee_r", (-0.075, -0.27, 0.13), 0.02),
    "paw_br": ("hock_r", (-0.075, -0.24, 0.022), 0.026),
    "tail1": ("hips", (0, -0.31, 0.54), 0.026),
    "tail2": ("tail1", (0, -0.42, 0.60), 0.018),
    "tail3": ("tail2", (0, -0.51, 0.66), 0.01),
}


def _scaled(spec, s, extra=None):
    out = {k: (p, tuple(c * s for c in pos), r * s) for k, (p, pos, r) in spec.items()}
    out.update(extra or {})
    return out


# Zebu-type village cow (light, humped), roughly 1.2 m at the shoulder.
COW = {
    "hips": (None, (0, -0.55, 1.08), 0.24),
    "belly": ("hips", (0, -0.10, 0.98), 0.32),
    "chest": ("belly", (0, 0.35, 1.02), 0.30),
    "hump": ("chest", (0, 0.40, 1.30), 0.12),
    "neck": ("chest", (0, 0.62, 1.12), 0.15),
    "head": ("neck", (0, 0.82, 1.18), 0.12),
    "snout": ("head", (0, 1.05, 1.00), 0.085),
    "nose": ("snout", (0, 1.12, 0.96), 0.07),
    "ear_l": ("head", (0.20, 0.80, 1.17), 0.02),
    "ear_r": ("head", (-0.20, 0.80, 1.17), 0.02),
    "horn_l": ("head", (0.10, 0.80, 1.34), 0.015),
    "horn_r": ("head", (-0.10, 0.80, 1.34), 0.015),
    "dewlap": ("chest", (0, 0.50, 0.78), 0.05),
    "shoulder_l": ("chest", (0.16, 0.40, 0.92), 0.12),
    "elbow_l": ("shoulder_l", (0.16, 0.34, 0.60), 0.07),
    "wrist_l": ("elbow_l", (0.16, 0.36, 0.22), 0.045),
    "paw_fl": ("wrist_l", (0.16, 0.39, 0.04), 0.05),
    "shoulder_r": ("chest", (-0.16, 0.40, 0.92), 0.12),
    "elbow_r": ("shoulder_r", (-0.16, 0.34, 0.60), 0.07),
    "wrist_r": ("elbow_r", (-0.16, 0.36, 0.22), 0.045),
    "paw_fr": ("wrist_r", (-0.16, 0.39, 0.04), 0.05),
    "hip_l": ("hips", (0.17, -0.58, 1.00), 0.14),
    "knee_l": ("hip_l", (0.17, -0.48, 0.62), 0.08),
    "hock_l": ("knee_l", (0.16, -0.66, 0.30), 0.045),
    "paw_bl": ("hock_l", (0.16, -0.62, 0.04), 0.05),
    "hip_r": ("hips", (-0.17, -0.58, 1.00), 0.14),
    "knee_r": ("hip_r", (-0.17, -0.48, 0.62), 0.08),
    "hock_r": ("knee_r", (-0.16, -0.66, 0.30), 0.045),
    "paw_br": ("hock_r", (-0.16, -0.62, 0.04), 0.05),
    "tail1": ("hips", (0, -0.78, 1.10), 0.04),
    "tail2": ("tail1", (0, -0.86, 0.80), 0.025),
    "tail3": ("tail2", (0, -0.88, 0.50), 0.035),
}

LEGS = {  # leg name: (upper bone, lower bone, gait phase for a walk)
    "fl": ("elbow_l", "wrist_l"), "fr": ("elbow_r", "wrist_r"),
    "bl": ("knee_l", "hock_l"), "br": ("knee_r", "hock_r"),
}


def skin_body(name, spec, subdiv=2):
    """Mesh from the node graph via the skin modifier (applied)."""
    names = list(spec)
    me = bpy.data.meshes.new(name)
    verts = [spec[n][1] for n in names]
    edges = [(names.index(p), i) for i, (n, (p, _, _)) in enumerate(spec.items()) if p]
    me.from_pydata(verts, edges, [])
    obj = link(bpy.data.objects.new(name, me))
    skin = obj.modifiers.new("skin", "SKIN")
    skin.use_smooth_shade = True
    for i, n in enumerate(names):
        r = spec[n][2]
        obj.data.skin_vertices[0].data[i].radius = (r, r)
    obj.data.skin_vertices[0].data[0].use_root = True
    sub = obj.modifiers.new("subsurf", "SUBSURF")
    sub.levels = subdiv
    sub.render_levels = subdiv
    apply_modifiers(obj)
    obj.data.shade_smooth()
    return obj


def armature(name, spec):
    arm = bpy.data.armatures.new(name)
    rig = link(bpy.data.objects.new(name, arm))
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    bones = {}
    for n, (p, pos, _) in spec.items():
        if p is None:
            b = arm.edit_bones.new(n)
            b.head = Vector(pos)
            b.tail = Vector(pos) + Vector((0, 0.08 * (1 if pos[2] < 0.7 else 2), 0))
        else:
            b = arm.edit_bones.new(n)
            b.head = Vector(spec[p][1])
            b.tail = Vector(pos)
            if (b.tail - b.head).length < 1e-4:
                b.tail = b.head + Vector((0, 0, 0.02))
        bones[n] = b
    for n, (p, _, _) in spec.items():
        if p is not None:
            bones[n].parent = bones[p]
            bones[n].use_connect = False
    bpy.ops.object.mode_set(mode="OBJECT")
    for pb in rig.pose.bones:
        pb.rotation_mode = "QUATERNION"
    return rig


def _seg_dist(p, a, b):
    ab = b - a
    t = max(0.0, min(1.0, (p - a).dot(ab) / max(ab.length_squared, 1e-9)))
    return (p - (a + ab * t)).length


def weight_by_distance(body, rig, spec, falloff=4.0):
    """Skin weights from distance to bone segments (top two bones, inverse-distance blend)."""
    segs = {}
    for b in rig.data.bones:
        segs[b.name] = (b.head_local.copy(), b.tail_local.copy())
    groups = {n: body.vertex_groups.new(name=n) for n in segs}
    for v in body.data.vertices:
        d = sorted(((max(_seg_dist(v.co, *segs[n]) - spec[n][2] * 0.5, 0.002), n) for n in segs))[:2]
        w = [(1.0 / dist ** falloff, n) for dist, n in d]
        total = sum(x for x, _ in w)
        for x, n in w:
            groups[n].add([v.index], x / total, "REPLACE")
    mod = body.modifiers.new("armature", "ARMATURE")
    mod.object = rig
    body.parent = rig


def paint_regions(body, spec, mats, rules):
    """rules: [(material key, node names)]: faces nearest those nodes get that material; default 'coat'."""
    keys = list(mats)
    body.data.materials.clear()
    for k in keys:
        body.data.materials.append(mats[k])
    nodes = {n: Vector(spec[n][1]) for n in spec}
    lookup = {}
    for key, names in rules:
        for n in names:
            lookup[n] = key
    for poly in body.data.polygons:
        c = poly.center
        nearest = min(nodes, key=lambda n: (c - nodes[n]).length - spec[n][2])
        poly.material_index = keys.index(lookup.get(nearest, "coat"))


def capture(rig):
    R.update()
    return {pb.name: pb.matrix.copy() for pb in rig.pose.bones}


def write_clip(rig, name, frames):
    from generators.rider import write_keys
    act = R.new_action(rig, name)
    for frame, mats in frames:
        write_keys(rig, frame, mats)
    R.push_to_nla(rig, act)
    R.reset_pose(rig)


def gait(rig, cycle, phases, swing, flex, bob, steps=12, spine=0.0):
    """Leg cycle: phases per leg (0..1), swing/flex amplitudes in degrees, bob in metres."""
    frames = []
    for i in range(steps + 1):
        t = i / steps
        R.reset_pose(rig)
        R.translate(rig.pose.bones["hips"], (0, 0, bob * math.cos(4 * math.pi * t)))
        if spine:
            R.rotate(rig.pose.bones["belly"], (0, 1, 0), math.radians(spine) * math.sin(2 * math.pi * t))
        for leg, (upper, lower) in LEGS.items():
            a = 2 * math.pi * (t + phases[leg])
            R.rotate(rig.pose.bones[upper], (1, 0, 0), math.radians(swing) * math.sin(a))
            lift = max(0.0, math.cos(a))  # flex while the leg swings forward
            sign = 1 if leg.startswith("f") else -1
            R.rotate(rig.pose.bones[lower], (1, 0, 0), sign * math.radians(flex) * lift)
        if "tail1" in rig.pose.bones:
            R.rotate(rig.pose.bones["tail1"], (0, 0, 1), math.radians(10) * math.sin(2 * math.pi * t))
        frames.append((round(t * cycle), capture(rig)))
    return frames


def idle(rig, cycle=60, steps=6, wag=25):
    frames = []
    for i in range(steps + 1):
        t = i / steps
        R.reset_pose(rig)
        R.rotate(rig.pose.bones["chest"], (1, 0, 0), math.radians(1.5) * math.sin(2 * math.pi * t))
        R.rotate(rig.pose.bones["head"], (0, 0, 1), math.radians(12) * math.sin(2 * math.pi * t))
        R.rotate(rig.pose.bones["tail1"], (0, 0, 1), math.radians(wag) * math.sin(6 * math.pi * t))
        frames.append((round(t * cycle), capture(rig)))
    return frames


def flinch(rig, drop):
    R.reset_pose(rig)
    rest = capture(rig)
    R.translate(rig.pose.bones["hips"], (0, -drop * 0.5, -drop))
    R.rotate(rig.pose.bones["neck"], (1, 0, 0), math.radians(-25))
    for leg, (upper, lower) in LEGS.items():
        R.rotate(rig.pose.bones[upper], (1, 0, 0), math.radians(12 if leg.startswith("f") else -12))
    crouch = capture(rig)
    return [(0, rest), (4, crouch), (14, crouch), (24, rest)]


def quadruped(kind, spec, coat, extra_mats, rules, clips, lods, eye_nodes):
    body = skin_body(f"{kind}_body", spec)
    # eyes: small glossy spheres merged into the body so they follow the head
    eye_mat = materials.pbr(f"M_{kind}_eye", (0.01, 0.01, 0.01), roughness=0.05)
    head = Vector(spec["head"][1])
    snout = Vector(spec["snout"][1])
    r = spec["head"][2]
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(body.data)
    for sx in (1, -1):
        c = head + (snout - head) * 0.35 + Vector((sx * r * 0.62, 0, r * 0.45))
        eye = shapes.sphere(r * 0.16, 10, 6, location=c)
        tmp = bpy.data.meshes.new("eye")
        eye.to_mesh(tmp)
        eye.free()
        bm.from_mesh(tmp)
        bpy.data.meshes.remove(tmp)
    bm.to_mesh(body.data)
    bm.free()
    rig = armature(f"{kind}_rig", spec)
    weight_by_distance(body, rig, spec)
    mats = {"coat": coat, **extra_mats, "eye": eye_mat}
    paint_regions(body, spec, mats, rules)
    # eye faces: the small spheres are the last faces; mark by distance to the eye centres
    eye_idx = list(mats).index("eye")
    for poly in body.data.polygons:
        for sx in (1, -1):
            c = head + (snout - head) * 0.35 + Vector((sx * r * 0.62, 0, r * 0.45))
            if (poly.center - c).length < r * 0.18:
                poly.material_index = eye_idx
    for name, frames in clips.items():
        write_clip(rig, name, frames(rig))
    root = empty(kind, size=0.3)
    rig.parent = root
    for i, ratio in enumerate(lods):
        target = int(tri_count(body) * ratio)
        lod = decimated_copy(body, f"{kind}_lod{i}", target, rig)
        lod.data.name = lod.name
    bpy.data.objects.remove(body, do_unlink=True)
    set_props(root, asset_type="agent", agent_kind=kind, lod_distances=[0, 20], clip_fps=FPS)
    bpy.context.scene.render.fps = FPS
    return root


def dog():
    coat = materials.pbr("M_dog_coat", (0.16, 0.08, 0.03), roughness=0.85)
    dark = materials.pbr("M_dog_dark", (0.04, 0.03, 0.025), roughness=0.6)
    walk = {"fl": 0.25, "fr": 0.75, "bl": 0.0, "br": 0.5}
    trot = {"fl": 0.0, "br": 0.0, "fr": 0.5, "bl": 0.5}
    gallop = {"fl": 0.0, "fr": 0.1, "bl": 0.5, "br": 0.6}
    clips = {
        "idle": lambda rig: idle(rig),
        "walk": lambda rig: gait(rig, 24, walk, 22, 35, 0.008),
        "trot": lambda rig: gait(rig, 14, trot, 30, 45, 0.015),
        "flee": lambda rig: gait(rig, 12, gallop, 40, 55, 0.03, spine=0),
        "flinch": lambda rig: flinch(rig, 0.1),
    }
    rules = [("dark", ("nose", "paw_fl", "paw_fr", "paw_bl", "paw_br", "ear_l", "ear_r"))]
    quadruped("agent_dog", DOG, coat, {"dark": dark}, rules, clips, (1.0, 0.35), ("head",))


def cow():
    coat = materials.pbr("M_cow_hide", (0.26, 0.15, 0.06), roughness=0.75)
    dark = materials.pbr("M_cow_dark", (0.05, 0.04, 0.035), roughness=0.5)
    horn = materials.pbr("M_cow_horn", (0.35, 0.3, 0.22), roughness=0.4)
    walk = {"fl": 0.25, "fr": 0.75, "bl": 0.0, "br": 0.5}
    trot = {"fl": 0.0, "br": 0.0, "fr": 0.5, "bl": 0.5}
    clips = {
        "idle": lambda rig: idle(rig, 90, 6, 15),
        "walk": lambda rig: gait(rig, 40, walk, 16, 28, 0.015),
        "flee": lambda rig: gait(rig, 20, trot, 26, 40, 0.03),
        "flinch": lambda rig: flinch(rig, 0.12),
    }
    rules = [("dark", ("nose", "paw_fl", "paw_fr", "paw_bl", "paw_br", "tail3")), ("horn", ("horn_l", "horn_r"))]
    quadruped("agent_cow", COW, coat, {"dark": dark, "horn": horn}, rules, clips, (1.0, 0.35), ("head",))


# --- pedestrian ---------------------------------------------------------------------------------------------------
def pedestrian():
    human_agent("pedestrian", dict(gender=0.0, age=0.75, muscle=0.4, weight=0.6, height=0.4, cupsize=0.2),
                {"jacket": ("M_shirt", (0.35, 0.12, 0.1)), "pants": ("M_trousers", (0.04, 0.04, 0.05)),
                 "boots": ("M_sandals", (0.08, 0.05, 0.03))}, hat="conical")


def jogger():
    human_agent("jogger", dict(gender=1.0, age=0.4, muscle=0.6, weight=0.4, height=0.6, cupsize=0.5),
                {"jacket": ("M_sport_top", (0.02, 0.25, 0.55)), "pants": ("M_shorts", (0.03, 0.03, 0.035)),
                 "boots": ("M_trainers", (0.7, 0.7, 0.72))}, hat="cap", run=True)


def human_agent(kind, body_params, outfit, hat=None, run=False):
    """An MPFB person with idle, walk (or jog) and flinch clips."""
    from generators import rider as H

    body, rig = H.make_human(**body_params)
    rig.name = f"{kind}_rig"
    for pb in rig.pose.bones:
        pb.rotation_mode = "QUATERNION"
    skin = materials.pbr("M_skin", (0.42, 0.27, 0.19), roughness=0.5)
    mats = {region: materials.pbr(name, colour, roughness=0.8) for region, (name, colour) in outfit.items()}
    mats.update(gloves=skin, skin=skin)
    H.assign_regions(body, rig, mats)
    if hat:
        head_wear(rig, hat)

    def arms_down():
        R.rotate(rig.pose.bones["upperarm_l"], (0, 1, 0), math.radians(38))
        R.rotate(rig.pose.bones["upperarm_r"], (0, 1, 0), math.radians(-38))

    def gait_frames(cycle, thigh, calf, arm, bob, lean, elbow):
        frames = []
        steps = 16
        for i in range(steps + 1):
            t = i / steps
            a = 2 * math.pi * t
            R.reset_pose(rig)
            arms_down()
            R.rotate(rig.pose.bones["spine_01"], (1, 0, 0), math.radians(lean))
            if elbow:
                R.rotate(rig.pose.bones["lowerarm_l"], (1, 0, 0), math.radians(-elbow))
                R.rotate(rig.pose.bones["lowerarm_r"], (1, 0, 0), math.radians(-elbow))
            R.translate(rig.pose.bones["pelvis"], (0, 0, bob * math.cos(2 * a) - 0.02))
            for side, ph in (("l", 0.0), ("r", math.pi)):
                s = math.sin(a + ph)
                R.rotate(rig.pose.bones[f"thigh_{side}"], (1, 0, 0), math.radians(-thigh) * s)
                R.rotate(rig.pose.bones[f"calf_{side}"], (1, 0, 0), math.radians(calf) * max(0.0, math.cos(a + ph)))
                R.rotate(rig.pose.bones[f"upperarm_{'r' if side == 'l' else 'l'}"], (1, 0, 0), math.radians(-arm) * s)
            frames.append((round(t * cycle), capture(rig)))
        return frames

    def idle_frames():
        frames = []
        for i in range(5):
            t = i / 4
            R.reset_pose(rig)
            arms_down()
            R.rotate(rig.pose.bones["spine_02"], (1, 0, 0), math.radians(1.5) * math.sin(2 * math.pi * t))
            R.rotate(rig.pose.bones["head"], (0, 0, 1), math.radians(15) * math.sin(2 * math.pi * t))
            frames.append((round(t * 90), capture(rig)))
        return frames

    def flinch_frames():
        R.reset_pose(rig)
        arms_down()
        rest = capture(rig)
        R.rotate(rig.pose.bones["spine_01"], (1, 0, 0), math.radians(-12))
        R.rotate(rig.pose.bones["upperarm_l"], (0, 1, 0), math.radians(-60))
        R.rotate(rig.pose.bones["upperarm_r"], (0, 1, 0), math.radians(60))
        R.rotate(rig.pose.bones["lowerarm_l"], (1, 0, 0), math.radians(-90))
        R.rotate(rig.pose.bones["lowerarm_r"], (1, 0, 0), math.radians(-90))
        shy = capture(rig)
        return [(0, rest), (5, shy), (15, shy), (26, rest)]

    clips = [("idle", idle_frames()), ("walk", gait_frames(32, 24, 40, 18, 0.018, 0, 0)), ("flinch", flinch_frames())]
    if run:
        # ~2.8 steps/s: one stride (two steps) every 21 frames at 30 fps.
        clips.append(("jog", gait_frames(21, 38, 85, 32, 0.035, 8, 75)))
    for name, frames in clips:
        write_clip(rig, name, frames)

    root = empty(f"agent_{kind}", size=0.2)
    rig.parent = root
    root.rotation_euler = (0, 0, math.pi)
    for i, target in ((0, 13500), (1, 4800)):
        lod = decimated_copy(body, f"{kind}_lod{i}", target, rig)
        lod.data.name = lod.name
    bpy.data.objects.remove(body, do_unlink=True)
    set_props(root, asset_type="agent", agent_kind=kind, lod_distances=[0, 20], clip_fps=FPS)
    bpy.context.scene.render.fps = FPS


def head_wear(rig, kind):
    """Non la ("conical") or a running cap ("cap") on the head bone. The MPFB body faces -Y here."""
    from srlib.scene import mesh_object
    head = rig.pose.bones["head"]
    top = rig.matrix_world @ head.tail
    if kind == "conical":
        straw = materials.pbr("M_straw", (0.62, 0.52, 0.33), roughness=0.85)
        hat = shapes.revolve([(0.0, 0.17), (0.23, 0.0), (0.24, -0.004), (0.0, 0.16)], 32, "Z", closed_profile=True,
                             location=(top.x, top.y + 0.01, top.z - 0.15))
        hat_obj = mesh_object("hat", hat, straw, None, 30)
    else:
        cloth = materials.pbr("M_cap", (0.85, 0.85, 0.86), roughness=0.7)
        z0 = top.z - 0.115
        dome = shapes.revolve([(0.0, 0.122), (0.055, 0.112), (0.09, 0.08), (0.104, 0.03), (0.106, 0.0), (0.0, 0.0)], 24, "Z",
                              closed_profile=True, location=(top.x, top.y + 0.005, z0))
        brim = shapes.cube((0.17, 0.09, 0.012), (top.x, top.y - 0.135, z0 + 0.012), rotation=(0.15, 0, 0), bevel=0.004)
        hat_obj = mesh_object("hat", shapes.merge(dome, brim), cloth, None, 40)
    bpy.context.view_layer.update()
    world = hat_obj.matrix_world.copy()
    hat_obj.parent = rig
    hat_obj.parent_type = "BONE"
    hat_obj.parent_bone = "head"
    bpy.context.view_layer.update()
    hat_obj.matrix_world = world


ASSETS = {
    "agent_dog": ("agents", dog),
    "agent_cow": ("agents", cow),
    "agent_pedestrian": ("agents", pedestrian),
    "agent_jogger": ("agents", jogger),
}
