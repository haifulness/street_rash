"""Rigged rider: MPFB2 human on the shared game-engine skeleton, riding outfit, full-face helmet.

The rider's origin is the seat contact point: the client places the root at the bike's socket_seat.
Rig space while posing: MPFB humans face -Y, character left (bones *_l) is +X. The root is turned
180 degrees at the end so the exported rider faces +Y in Blender (-Z in the game).

Clips: upright, sport_tuck, cruiser (seated poses, 1 frame); swing_L, swing_R (start from upright,
use additively); fall, bail_getup.
Off the bike, rooted at the feet: down (lying), getup, walk (loop), lift (standing a bike up).
"""
import math

import bpy
from mathutils import Matrix, Vector

from srlib import materials, shapes
from srlib import rig as R
from srlib.scene import apply_modifiers, decimated_copy, empty, mesh_object, set_props, tri_count

FPS = 30

# Outfit presets: linear RGB tints applied by the client to the M_jacket / M_pants / M_gloves / M_boots / M_helmet materials.
OUTFITS = [
    {"name": "street", "jacket": [0.05, 0.05, 0.055], "pants": [0.35, 0.42, 0.6], "gloves": [0.03, 0.03, 0.03], "boots": [0.12, 0.07, 0.04], "helmet": [0.75, 0.75, 0.78]},
    {"name": "racer", "jacket": [0.7, 0.05, 0.03], "pants": [0.06, 0.06, 0.07], "gloves": [0.6, 0.6, 0.6], "boots": [0.05, 0.05, 0.05], "helmet": [0.05, 0.05, 0.06]},
    {"name": "courier", "jacket": [0.55, 0.45, 0.08], "pants": [0.22, 0.2, 0.15], "gloves": [0.08, 0.06, 0.04], "boots": [0.2, 0.12, 0.06], "helmet": [0.6, 0.35, 0.02]},
]

SEATED = {
    # hand target, foot target (left side; right is mirrored), torso lean forward (deg), pelvis offset forward (m)
    "upright": {"hand": (0.29, -0.40, 0.20), "foot": (0.19, -0.20, -0.50), "lean": 12},
    "sport_tuck": {"hand": (0.33, -0.52, 0.22), "foot": (0.19, 0.03, -0.45), "lean": 38},
    "cruiser": {"hand": (0.36, -0.40, 0.32), "foot": (0.22, -0.58, -0.42), "lean": -6},
}


def make_human(gender=1.0, age=0.5, muscle=0.6, weight=0.5, height=0.55, **more):
    from bl_ext.blender_org.mpfb.services.humanservice import HumanService
    from bl_ext.blender_org.mpfb.services.targetservice import TargetService

    macros = TargetService.get_default_macro_info_dict()
    macros.update({"gender": gender, "age": age, "muscle": muscle, "weight": weight, "height": height, **more})
    body = HumanService.create_human(macro_detail_dict=macros)
    rig = HumanService.add_builtin_rig(body, "game_engine")
    # Freeze the macro shape keys and drop the hidden helper geometry; keep the armature modifier.
    apply_modifiers(body, only=[m.name for m in body.modifiers if m.type == "MASK"])
    if body.data.shape_keys:
        body.shape_key_clear()
    for vg in list(body.vertex_groups):
        if vg.name.startswith("helper") or vg.name in ("HelperGeometry", "JointCubes", "body", "Left", "Mid", "Right"):
            body.vertex_groups.remove(vg)
    return body, rig


REGIONS = {
    "gloves": ("hand", "thumb", "index", "middle", "ring", "pinky"),
    "boots": ("foot", "ball"),
    "pants": ("pelvis", "thigh", "calf"),
    "jacket": ("spine", "clavicle", "upperarm", "lowerarm"),
    "skin": ("neck", "head"),
}


def assign_regions(body, rig, mats):
    """Give each face the outfit material of the bone that dominates its vertices."""
    names = {vg.index: vg.name for vg in body.vertex_groups}
    rest = {b.name: (rig.matrix_world @ b.head_local) for b in rig.data.bones}
    region_of = {}
    for region, prefixes in REGIONS.items():
        for bone in rest:
            if bone.startswith(prefixes):
                region_of[bone] = region
    me = body.data
    vregion = []
    for v in me.vertices:
        best = max(v.groups, key=lambda g: g.weight, default=None)
        bone = names.get(best.group) if best else None
        region = region_of.get(bone, "jacket")
        co = body.matrix_world @ v.co
        if bone and bone.startswith("calf") and co.z < 0.36:
            region = "boots"  # boots come up the shin
        if bone and bone.startswith("lowerarm"):
            hand = rest["hand_l" if bone.endswith("_l") else "hand_r"]
            if (co - hand).length < 0.07:
                region = "gloves"  # glove cuffs
        vregion.append(region)
    order = list(mats)
    me.materials.clear()
    for key in order:
        me.materials.append(mats[key])
    for poly in me.polygons:
        votes = {}
        for vi in poly.vertices:
            votes[vregion[vi]] = votes.get(vregion[vi], 0) + 1
        poly.material_index = order.index(max(votes, key=votes.get))


def helmet(rig, mats):
    """Full-face helmet built around the head bone and parented to it."""
    head = rig.pose.bones["head"]
    h, t = rig.matrix_world @ head.head, rig.matrix_world @ head.tail
    centre = h + (t - h) * 0.42 + Vector((0, -0.018, -0.015))
    shell = shapes.sphere(0.135, 28, 16, location=centre, scale=(0.92, 1.06, 1.04))
    # cut the face opening: drop verts in the front window (rig faces -Y)
    import bmesh
    kill = [v for v in shell.verts if v.co.y < centre.y - 0.07 and centre.z - 0.04 < v.co.z < centre.z + 0.05 and abs(v.co.x - centre.x) < 0.10]
    bmesh.ops.delete(shell, geom=kill, context="VERTS")
    bmesh.ops.solidify(shell, geom=shell.faces[:], thickness=0.012)
    shell_obj = mesh_object("helmet_shell", shell, mats["helmet"], None, 40)
    visor = shapes.revolve_arc([(0.133, -0.045), (0.141, 0.0), (0.133, 0.055)], -145, -35, 12, "Z", (centre.x, centre.y, centre.z + 0.005))
    visor_obj = mesh_object("helmet_visor", visor, mats["visor"], None, 40)
    from srlib.scene import join
    obj = join([shell_obj, visor_obj], "helmet")
    bpy.context.view_layer.update()
    world = obj.matrix_world.copy()
    obj.parent = rig
    obj.parent_type = "BONE"
    obj.parent_bone = "head"
    bpy.context.view_layer.update()
    obj.matrix_world = world
    return obj


def boots(rig, mat):
    """Rigid boot shells on the foot bones, so feet read as boots rather than bare toes."""
    from srlib.scene import join
    for side in ("l", "r"):
        foot, ball = rig.pose.bones[f"foot_{side}"], rig.pose.bones[f"ball_{side}"]
        ankle = rig.matrix_world @ foot.head
        toe = rig.matrix_world @ ball.tail
        fwd = Vector((toe.x - ankle.x, toe.y - ankle.y, 0))
        length = fwd.length + 0.06
        fwd.normalize()
        mid = ankle + fwd * (length / 2 - 0.07)
        mid.z = 0.045
        yaw = math.atan2(fwd.x, -fwd.y)
        sole = shapes.cube((0.105, length, 0.09), tuple(mid), bevel=0.03, segments=3, rotation=(0, 0, yaw))
        shaft = shapes.cylinder(0.062, 0.20, 16, "Z", location=(ankle.x, ankle.y, ankle.z + 0.03))
        parts = [mesh_object("sole", sole, mat, None, 40), mesh_object("shaft", shaft, mat, None, 40)]
        obj = join(parts, f"boot_{side}")
        bpy.context.view_layer.update()
        world = obj.matrix_world.copy()
        obj.parent = rig
        obj.parent_type = "BONE"
        obj.parent_bone = f"foot_{side}"
        bpy.context.view_layer.update()
        obj.matrix_world = world


def capture(rig):
    R.update()
    return {pb.name: pb.matrix.copy() for pb in rig.pose.bones}


def write_keys(rig, frame, mats):
    """Key the pose given by armature-space matrices, converting to bone-local transforms directly."""
    for pb in rig.pose.bones:
        bone = pb.bone
        pose = mats[pb.name]
        if bone.parent:
            parent_pose = mats[bone.parent.name]
            basis = bone.matrix_local.inverted() @ bone.parent.matrix_local @ parent_pose.inverted() @ pose
        else:
            basis = bone.matrix_local.inverted() @ pose
        loc, rot, _ = basis.decompose()
        pb.location = loc
        pb.rotation_quaternion = rot
        pb.keyframe_insert("location", frame=frame)
        pb.keyframe_insert("rotation_quaternion", frame=frame)


def clip(rig, name, frames):
    """frames: [(frame, armature-space matrices)]. Writes one action and stores it as an NLA track."""
    act = R.new_action(rig, name)
    for frame, mats in frames:
        write_keys(rig, frame, mats)
    for fc in getattr(act, "fcurves", []):
        for kp in fc.keyframe_points:
            kp.interpolation = "BEZIER"
    R.push_to_nla(rig, act)
    R.reset_pose(rig)


def build_rider():
    body, rig = make_human()
    rig.name = "rider_rig"
    body.name = "rider_body"
    rig.data.name = "rider_skeleton"
    for pb in rig.pose.bones:
        pb.rotation_mode = "QUATERNION"

    mats = {
        "jacket": materials.textured("M_jacket", "leather", tint=(0.35, 0.35, 0.35)),
        "pants": materials.textured("M_pants", "fabric_denim"),
        "gloves": materials.pbr("M_gloves", (0.03, 0.03, 0.03), roughness=0.55),
        "boots": materials.pbr("M_boots", (0.05, 0.04, 0.035), roughness=0.5, coat=0.3),
        "skin": materials.pbr("M_skin", (0.42, 0.27, 0.19), roughness=0.5),
    }
    assign_regions(body, rig, mats)
    hmats = {
        "helmet": materials.pbr("M_helmet", (0.75, 0.75, 0.78), roughness=0.25, coat=1.0, coat_roughness=0.03),
        "visor": materials.pbr("M_visor", (0.02, 0.02, 0.025), roughness=0.05, metallic=0.3),
    }
    helmet(rig, hmats)
    boots(rig, mats["boots"])
    for side in ("l", "r"):
        # weapon grip: centre of the closed fist, weapon pointing out of the thumb side
        hand = rig.pose.bones[f"hand_{side}"]
        mid = rig.pose.bones[f"middle_01_{side}"]
        sock = empty(f"socket_hand_{side.upper()}", parent=rig, size=0.03)
        sock.parent_type = "BONE"
        sock.parent_bone = f"hand_{side}"
        bpy.context.view_layer.update()
        sock.matrix_world = Matrix.Translation(rig.matrix_world @ ((hand.head + mid.head) / 2))

    pelvis = rig.pose.bones["pelvis"]
    seat_drop = pelvis.head.z - 0.11  # pelvis joint sits ~11 cm above the seat when seated
    standing_drop = 0.0

    # IK chains for arms and legs (targets in rig space)
    targets = {}
    for side, sx in (("l", 1), ("r", -1)):
        for limb, bone in (("hand", f"lowerarm_{side}"), ("foot", f"calf_{side}")):
            tgt = empty(f"ik_{limb}_{side}", parent=rig, size=0.03)
            targets[(limb, side)] = tgt
            c = rig.pose.bones[bone].constraints.new("IK")
            c.target = tgt
            c.chain_count = 2
            c.use_tail = True
            pole = empty(f"pole_{limb}_{side}", parent=rig, size=0.03)
            pole.location = (sx * 0.7, 0.35, 0.25) if limb == "hand" else (sx * 0.25, -0.9, 0.1)
            c.pole_target = pole
            c.pole_angle = math.radians(-90)

    def set_ik(on):
        for side in ("l", "r"):
            for bone in (f"lowerarm_{side}", f"calf_{side}"):
                for c in rig.pose.bones[bone].constraints:
                    c.mute = not on

    def seated_base(pose):
        cfg = SEATED[pose]
        R.reset_pose(rig)
        R.translate(rig.pose.bones["pelvis"], (0, 0.0, -seat_drop))
        lean = math.radians(cfg["lean"])
        for bone, share in (("spine_01", 0.4), ("spine_02", 0.3), ("spine_03", 0.3)):
            R.rotate(rig.pose.bones[bone], (1, 0, 0), lean * share)
        R.rotate(rig.pose.bones["neck_01"], (1, 0, 0), -lean * 0.5)
        R.rotate(rig.pose.bones["head"], (1, 0, 0), -lean * 0.3)
        for side, sx in (("l", 1), ("r", -1)):
            hx, hy, hz = cfg["hand"]
            fx, fy, fz = cfg["foot"]
            targets[("hand", side)].location = (sx * hx, hy, hz)
            targets[("foot", side)].location = (sx * fx, fy, fz)
        R.update()

    # --- seated poses ---------------------------------------------------------------------------------------
    set_ik(True)
    poses = {}
    for pose in SEATED:
        seated_base(pose)
        poses[pose] = capture(rig)

    # --- swings: from upright, the hand leaves the bar, winds up and strikes out to the side ----------------
    swings = {}
    for side, sx in (("L", 1), ("R", -1)):
        s = side.lower()
        keys = []
        path = [  # (frame, hand offset from its bar position, torso twist toward the swing side in degrees)
            (0, (0, 0, 0), 0),
            (5, (sx * 0.05, 0.30, 0.38), -12),
            (9, (sx * 0.45, -0.05, 0.10), 28),
            (12, (sx * 0.38, -0.12, -0.02), 32),
            (20, (0, 0, 0), 0),
        ]
        for frame, (dx, dy, dz), twist in path:
            seated_base("upright")
            base = targets[("hand", s)].location.copy()
            targets[("hand", s)].location = base + Vector((dx, dy, dz))
            R.rotate(rig.pose.bones["spine_02"], (0, 0, 1), math.radians(twist) * sx * 0.5)
            R.rotate(rig.pose.bones["spine_03"], (0, 0, 1), math.radians(twist) * sx * 0.5)
            keys.append((frame, capture(rig)))
        swings[f"swing_{side}"] = keys

    # --- fall and get-up (forward kinematics) ---------------------------------------------------------------
    set_ik(False)

    def lying(t):
        """Seated upright blended towards lying on the left side, t in 0..1."""
        R.reset_pose(rig)
        pb = rig.pose.bones["pelvis"]
        R.translate(pb, (0.75 * t, 0.15 * t, -seat_drop - 0.62 * t))
        R.rotate(pb, (0, 1, 0), math.radians(80) * t)
        for side, sx in (("l", 1), ("r", -1)):
            R.rotate(rig.pose.bones[f"upperarm_{side}"], (0, 1, 0), math.radians(40) * t)
            R.rotate(rig.pose.bones[f"thigh_{side}"], (1, 0, 0), math.radians(-35) * (1 - t) + math.radians(-20) * t)
            R.rotate(rig.pose.bones[f"calf_{side}"], (1, 0, 0), math.radians(40) * (1 - t) + math.radians(25) * t)
        return capture(rig)

    fall = [(0, poses["upright"]), (6, lying(0.45)), (14, lying(1.0))]

    def kneel():
        R.reset_pose(rig)
        pb = rig.pose.bones["pelvis"]
        R.translate(pb, (0.75, 0.1, -seat_drop - 0.45))
        for side in ("l", "r"):
            R.rotate(rig.pose.bones[f"thigh_{side}"], (1, 0, 0), math.radians(-80 if side == "l" else -10))
            R.rotate(rig.pose.bones[f"calf_{side}"], (1, 0, 0), math.radians(90 if side == "l" else 100))
        R.rotate(rig.pose.bones["spine_01"], (1, 0, 0), math.radians(20))
        return capture(rig)

    def standing():
        R.reset_pose(rig)
        R.translate(rig.pose.bones["pelvis"], (0.75, 0.1, -0.80 - standing_drop))
        return capture(rig)

    getup = [(0, lying(1.0)), (14, kneel()), (28, standing())]

    # --- off the bike: clips rooted at the feet (the rest pose stands on the origin) -------------------------
    # The seated clips above put the origin at the seat, about 0.80 m above the ground; these are for a
    # rider the client places on the ground after a crash.
    seat_height = 0.80

    def arms_down():
        R.rotate(rig.pose.bones["upperarm_l"], (0, 1, 0), math.radians(38))
        R.rotate(rig.pose.bones["upperarm_r"], (0, 1, 0), math.radians(-38))

    def lying_ground():
        lying(1.0)
        R.translate(rig.pose.bones["pelvis"], (-0.75, -0.15, seat_height))
        return capture(rig)

    def kneel_ground():
        kneel()
        R.translate(rig.pose.bones["pelvis"], (-0.75, -0.1, seat_height))
        arms_down()
        return capture(rig)

    def stand_ground(reach=0.0):
        """Standing; `reach` 0..1 brings the hands forward and to the right, onto a bike's bars."""
        R.reset_pose(rig)
        arms_down()
        R.rotate(rig.pose.bones["upperarm_l"], (1, 0, 0), math.radians(-45) * reach)
        R.rotate(rig.pose.bones["upperarm_r"], (1, 0, 0), math.radians(-35) * reach)
        R.rotate(rig.pose.bones["lowerarm_l"], (1, 0, 0), math.radians(-30) * reach)
        R.rotate(rig.pose.bones["lowerarm_r"], (1, 0, 0), math.radians(-20) * reach)
        R.rotate(rig.pose.bones["spine_02"], (0, 0, 1), math.radians(-15) * reach)
        return capture(rig)

    def crouch_reach():
        """Squatting beside the fallen bike, hands down on it."""
        R.reset_pose(rig)
        R.translate(rig.pose.bones["pelvis"], (0, 0.12, -0.38))
        for side in ("l", "r"):
            R.rotate(rig.pose.bones[f"thigh_{side}"], (1, 0, 0), math.radians(-80))
            R.rotate(rig.pose.bones[f"calf_{side}"], (1, 0, 0), math.radians(105))
            R.rotate(rig.pose.bones[f"foot_{side}"], (1, 0, 0), math.radians(-20))
        R.rotate(rig.pose.bones["spine_01"], (1, 0, 0), math.radians(30))
        R.rotate(rig.pose.bones["spine_02"], (1, 0, 0), math.radians(15))
        R.rotate(rig.pose.bones["spine_02"], (0, 0, 1), math.radians(-20))
        arms_down()
        R.rotate(rig.pose.bones["upperarm_l"], (1, 0, 0), math.radians(-60))
        R.rotate(rig.pose.bones["upperarm_r"], (1, 0, 0), math.radians(-50))
        return capture(rig)

    def walk_frames(cycle=32, thigh=24, calf=40, arm=18, bob=0.018):
        frames = []
        steps = 16
        for i in range(steps + 1):
            t = i / steps
            a = 2 * math.pi * t
            R.reset_pose(rig)
            arms_down()
            R.translate(rig.pose.bones["pelvis"], (0, 0, bob * math.cos(2 * a) - 0.02))
            for side, ph in (("l", 0.0), ("r", math.pi)):
                sn = math.sin(a + ph)
                R.rotate(rig.pose.bones[f"thigh_{side}"], (1, 0, 0), math.radians(-thigh) * sn)
                R.rotate(rig.pose.bones[f"calf_{side}"], (1, 0, 0), math.radians(calf) * max(0.0, math.cos(a + ph)))
                R.rotate(rig.pose.bones[f"upperarm_{'r' if side == 'l' else 'l'}"], (1, 0, 0), math.radians(-arm) * sn)
            frames.append((round(t * cycle), capture(rig)))
        return frames

    down = [(0, lying_ground())]
    getup_ground = [(0, lying_ground()), (14, kneel_ground()), (28, stand_ground())]
    walk = walk_frames()
    # 1.1 s: bend down to the bike, heave it up, end standing with the hands on the bars.
    lift = [(0, stand_ground()), (8, crouch_reach()), (16, crouch_reach()), (33, stand_ground(1.0))]

    # constraints are no longer needed; the IK helpers are not exported
    for side in ("l", "r"):
        for bone in (f"lowerarm_{side}", f"calf_{side}"):
            for c in list(rig.pose.bones[bone].constraints):
                rig.pose.bones[bone].constraints.remove(c)
    for obj in [o for o in bpy.data.objects if o.name.startswith(("ik_", "pole_"))]:
        bpy.data.objects.remove(obj, do_unlink=True)
    R.reset_pose(rig)

    for pose, mats_ in poses.items():
        clip(rig, pose, [(0, mats_)])
    for name, keys in swings.items():
        clip(rig, name, keys)
    clip(rig, "fall", fall)
    clip(rig, "bail_getup", getup)
    clip(rig, "down", down)
    clip(rig, "getup", getup_ground)
    clip(rig, "walk", walk)
    clip(rig, "lift", lift)

    # LODs (skinned copies share the skeleton)
    for i, target in ((0, 22000), (1, 9500), (2, 2900)):
        lod = decimated_copy(body, f"rider_body_lod{i}", target, rig)
        lod.data.name = lod.name
    lod0 = tri_count(bpy.data.objects["rider_body_lod0"])
    bpy.data.objects.remove(body, do_unlink=True)

    root = empty("rider", size=0.2)
    rig.parent = root
    root.rotation_euler = (0, 0, math.pi)
    set_props(root, asset_type="rider", outfits=OUTFITS, lod_distances=[0, 15, 45], clip_fps=FPS)
    bpy.context.scene.render.fps = FPS
    print(f"[rider] body tris lod0={lod0}")
    return root


ASSETS = {"rider": ("riders", build_rider)}
