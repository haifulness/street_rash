"""Rigged rider: MPFB2 human on the shared game-engine skeleton, riding outfit, full-face helmet.

The rider's origin is the seat contact point: the client places the root at the bike's socket_seat.
Rig space while posing: MPFB humans face -Y, character left (bones *_l) is +X. The root is turned
180 degrees at the end so the exported rider faces +Y in Blender (-Z in the game).

Clips: upright, sport_tuck, cruiser (seated poses, 1 frame); swing_L, swing_R and kick_L, kick_R (start
from upright, use additively); fall, bail_getup.
Off the bike, rooted at the feet: down (lying), getup, walk and run (loops), lift (standing a bike up).
"""
import math

import bpy
from mathutils import Matrix, Vector

from srlib import materials, shapes
from srlib import rig as R
from srlib.scene import apply_modifiers, decimated_copy, empty, mesh_object, set_props, tri_count

FPS = 30

# Rider styles. Each is its own model (riders/rider_<style>.glb) with the same skeleton and clips; the client
# tints the M_<slot> materials from the style's palettes (linear RGB). Slots: jacket (the top: tee, shirt, track
# top, suit), shell (a loose layer over it: vest, leather jacket, blazer), pants, trim (stripes, back patch),
# gloves, boots (any footwear), skin, helmet, helmet_trim.
#   top:    bare | short (short sleeves) | long | suit (race suit up to the chin)
#   shell:  None | vest (sleeveless, open front) | jacket (zipped, collar) | blazer (open front, collar, hem)
#   feet:   boots | sneakers | shoes;  hands: bare | gloves;  stripes: suit stripes on arms and legs;
#   bands:  track-suit contrast shoulders, cuffs and ankle bands
#   ease:   how far fabric stands off the body (top, pants), metres
STYLES = {
    "leather": {"top": "long", "shell": "jacket", "feet": "boots", "hands": "gloves", "ease": (0.006, 0.01)},
    "vest": {"top": "bare", "shell": "vest", "feet": "boots", "hands": "bare", "ease": (0.0, 0.012),
             "chain": True},
    "veston": {"top": "long", "shell": "blazer", "feet": "shoes", "hands": "bare", "ease": (0.008, 0.014)},
    "tracksuit": {"top": "long", "bands": True, "feet": "sneakers", "hands": "bare", "ease": (0.02, 0.02)},
    "shirtless": {"top": "bare", "feet": "boots", "hands": "bare", "ease": (0.0, 0.016), "chain": True},
    "tee": {"top": "short", "feet": "sneakers", "hands": "bare", "ease": (0.014, 0.012)},
    "police": {"top": "suit", "stripes": True, "feet": "boots", "hands": "gloves", "ease": (0.006, 0.006),
               "armour": True},
}

SKIN = [(0.5, 0.33, 0.24), (0.42, 0.27, 0.19), (0.3, 0.18, 0.12), (0.16, 0.095, 0.06)]
BLACK, CHAR, WHITE = (0.02, 0.02, 0.022), (0.06, 0.06, 0.065), (0.72, 0.72, 0.7)
DENIM, DARK_DENIM, WASHED = (0.05, 0.085, 0.19), (0.025, 0.03, 0.06), (0.13, 0.19, 0.3)


def _pal(skin, jacket, pants, boots, helmet, helmet_trim, shell=BLACK, trim=WHITE, gloves=BLACK):
    rgb = lambda c: [round(x, 3) for x in c]
    return {"skin": rgb(SKIN[skin]), "jacket": rgb(jacket), "shell": rgb(shell), "pants": rgb(pants),
            "trim": rgb(trim), "gloves": rgb(gloves), "boots": rgb(boots), "helmet": rgb(helmet),
            "helmet_trim": rgb(helmet_trim)}


PALETTES = {
    "leather": [
        _pal(1, CHAR, DENIM, BLACK, BLACK, (0.45, 0.015, 0.012), shell=BLACK, trim=(0.5, 0.02, 0.015)),
        _pal(2, CHAR, DARK_DENIM, (0.12, 0.06, 0.025), (0.12, 0.06, 0.025), BLACK, shell=(0.11, 0.045, 0.018),
             trim=(0.6, 0.42, 0.08), gloves=(0.12, 0.06, 0.025)),
        _pal(0, CHAR, BLACK, BLACK, (0.14, 0.012, 0.012), BLACK, shell=(0.14, 0.012, 0.012), trim=WHITE),
        _pal(3, CHAR, WASHED, BLACK, WHITE, BLACK, shell=BLACK, trim=(0.7, 0.48, 0.05)),
    ],
    "vest": [
        _pal(1, BLACK, DARK_DENIM, BLACK, BLACK, (0.6, 0.42, 0.08), shell=DENIM, trim=(0.6, 0.42, 0.08)),
        _pal(2, BLACK, BLACK, BLACK, BLACK, (0.45, 0.015, 0.012), shell=BLACK, trim=(0.45, 0.015, 0.012)),
        _pal(3, BLACK, DENIM, (0.12, 0.06, 0.025), (0.2, 0.22, 0.1), BLACK, shell=(0.12, 0.06, 0.025),
             trim=WHITE),
        _pal(0, BLACK, (0.2, 0.2, 0.17), BLACK, BLACK, (0.22, 0.65, 0.02), shell=BLACK, trim=(0.22, 0.65, 0.02)),
    ],
    "veston": [
        _pal(1, (0.5, 0.03, 0.03), BLACK, BLACK, BLACK, WHITE, shell=CHAR, trim=WHITE),
        _pal(0, BLACK, BLACK, BLACK, WHITE, BLACK, shell=WHITE, trim=BLACK),
        _pal(2, WHITE, (0.03, 0.03, 0.06), (0.12, 0.06, 0.025), (0.25, 0.02, 0.05), WHITE, shell=(0.25, 0.02, 0.05)),
        _pal(3, BLACK, CHAR, BLACK, (0.6, 0.42, 0.08), BLACK, shell=(0.55, 0.38, 0.07)),
    ],
    "tracksuit": [
        _pal(0, (0.45, 0.015, 0.012), (0.45, 0.015, 0.012), WHITE, WHITE, (0.45, 0.015, 0.012)),
        _pal(2, BLACK, BLACK, WHITE, BLACK, (0.7, 0.48, 0.05), trim=(0.7, 0.48, 0.05)),
        _pal(1, (0.02, 0.04, 0.2), (0.02, 0.04, 0.2), WHITE, (0.02, 0.04, 0.2), WHITE),
        _pal(3, (0.04, 0.22, 0.06), (0.04, 0.22, 0.06), BLACK, BLACK, (0.04, 0.22, 0.06)),
        _pal(1, (0.12, 0.02, 0.2), (0.12, 0.02, 0.2), WHITE, BLACK, (0.85, 0.65, 0.02), trim=(0.85, 0.65, 0.02)),
    ],
    "shirtless": [
        _pal(2, BLACK, DENIM, BLACK, BLACK, (0.85, 0.25, 0.01)),
        _pal(1, BLACK, (0.2, 0.2, 0.12), (0.12, 0.06, 0.025), (0.2, 0.22, 0.1), BLACK),
        _pal(3, BLACK, BLACK, BLACK, WHITE, (0.45, 0.015, 0.012)),
        _pal(0, BLACK, WASHED, BLACK, (0.85, 0.25, 0.01), BLACK),
    ],
    "tee": [
        _pal(1, WHITE, DENIM, WHITE, BLACK, WHITE),
        _pal(2, BLACK, WASHED, BLACK, (0.45, 0.015, 0.012), BLACK),
        _pal(0, (0.3, 0.3, 0.3), DARK_DENIM, WHITE, WHITE, (0.02, 0.15, 0.8)),
        _pal(3, (0.55, 0.38, 0.07), BLACK, WHITE, BLACK, (0.55, 0.38, 0.07)),
    ],
    # navy suit with hi-vis stripes, white helmet with a blue band
    "police": [_pal(1, (0.015, 0.025, 0.08), (0.015, 0.025, 0.08), (0.02, 0.02, 0.02), (0.8, 0.8, 0.82),
                    (0.02, 0.06, 0.3), trim=(0.75, 0.85, 0.02), gloves=(0.02, 0.02, 0.02))],
}
# Where footwear starts, metres above the ground.
SHOE_TOP = {"boots": 0.36, "sneakers": 0.13, "shoes": 0.11}
# Waistline, metres above the pelvis joint; vests and jackets come down a little past it.
WAIST = 0.1
HEM = 0.03
# Untucked tops and shells hang this much lower at the back, over the seat.
BACK_DROP = 0.14

SEATED = {
    # hand target, foot target (left side; right is mirrored), torso lean forward (deg), knee splay: how far the
    # knees turn out from straight ahead (deg) - street riders sit wide, knees out, not tucked against the tank
    "upright": {"hand": (0.29, -0.40, 0.20), "foot": (0.19, -0.20, -0.50), "lean": 12, "splay": 52},
    "sport_tuck": {"hand": (0.33, -0.52, 0.22), "foot": (0.19, 0.03, -0.45), "lean": 38, "splay": 44},
    "cruiser": {"hand": (0.36, -0.40, 0.32), "foot": (0.22, -0.58, -0.42), "lean": -6, "splay": 52},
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


ZONES = (("hand", "hand"), ("thumb", "hand"), ("index", "hand"), ("middle", "hand"), ("ring", "hand"),
         ("pinky", "hand"), ("foot", "foot"), ("ball", "foot"), ("pelvis", "pelvis"), ("thigh", "thigh"),
         ("calf", "calf"), ("spine", "torso"), ("clavicle", "torso"), ("upperarm", "upperarm"),
         ("lowerarm", "lowerarm"), ("neck", "neck"), ("head", "head"))


def _zone(bone):
    return next((z for prefix, z in ZONES if bone and bone.startswith(prefix)), "torso")


# Contrast panels, by the direction from a vertex's bone axis (rest pose; rig faces -Y, character left is +X):
# a stripe along the top of each arm and down the outside of each leg. Limb edge loops run along the bone, so
# these follow mesh edges cleanly; torso panels would not, so the torso stays one colour.
TRIM = {"upperarm": ("up", 0.78), "lowerarm": ("up", 0.78), "thigh": ("out", 0.8), "calf": ("out", 0.8)}


def _trim(bone, co, rest_bones):
    rule = next((v for k, v in TRIM.items() if bone.startswith(k)), None)
    if not rule:
        return False
    head, tail = rest_bones[bone]
    axis = tail - head
    t = max(0.0, min(1.0, (co - head).dot(axis) / max(axis.length_squared, 1e-9)))
    d = co - (head + axis * t)
    d -= axis.normalized() * d.dot(axis.normalized())
    if d.length < 1e-6:
        return False
    d.normalize()
    kind, limit = rule
    ref = Vector((0, 0, 1)) if kind == "up" else Vector((1 if head.x > 0 else -1, 0, 0))
    a = axis.normalized()
    ref = (ref - a * ref.dot(a))
    return ref.length > 1e-6 and d.dot(ref.normalized()) > limit


def smooth_seat(body, rig):
    """Relax the buttock crease: a leather suit bridges it, and the chase camera looks straight at it."""
    import bmesh
    pelvis = rig.matrix_world @ rig.data.bones["pelvis"].head_local
    bm = bmesh.new()
    bm.from_mesh(body.data)
    seat = [v for v in bm.verts if v.co.y > pelvis.y + 0.02 and abs(v.co.x - pelvis.x) < 0.07
            and pelvis.z - 0.2 < v.co.z < pelvis.z + 0.08]
    for _ in range(12):
        bmesh.ops.smooth_vert(bm, verts=seat, factor=0.5, use_axis_x=True, use_axis_y=True, use_axis_z=True)
    bm.to_mesh(body.data)
    bm.free()


def _waist(style, co, rest):
    """Height of the top's hem above the pelvis joint. Untucked tops drop at the back to cover the seat."""
    st = STYLES[style]
    if st["top"] in ("bare", "suit"):
        return WAIST
    back = max(0.0, min(1.0, (co.y - rest["pelvis"].y) / 0.08))  # 0 at the side seam, 1 at the back
    return WAIST - back * BACK_DROP


def _region(style, zone, bone, co, rest, rest_bones):
    """Outfit slot of one body vertex (rest pose) for a style."""
    st = STYLES[style]
    top = st["top"]
    if zone == "head" and co.z < rest["head"].z + 0.035:
        zone = "neck"  # chin and throat
    if zone in ("pelvis", "torso"):  # a level waistline: the torso's edge loops run level
        zone = "pelvis" if co.z < rest["pelvis"].z + _waist(style, co, rest) else "torso"
    if zone == "foot" or (zone == "calf" and co.z < SHOE_TOP[st["feet"]]):
        return "boots"
    if zone == "head":
        return "skin"
    if zone == "hand":
        return "gloves" if st["hands"] == "gloves" else "skin"
    if zone in ("pelvis", "thigh", "calf"):
        region = "pants"
    elif zone == "neck":
        region = "jacket" if top == "suit" else "skin"
    elif zone == "torso":
        region = "skin" if top == "bare" else "jacket"
    elif zone == "upperarm":
        head, tail = rest_bones[bone]
        along = (co - head).dot(tail - head) / max((tail - head).length_squared, 1e-9)
        region = "skin" if top == "bare" or (top == "short" and along > 0.45) else "jacket"
    else:  # lower arm: long sleeves stop at the wrist
        hand = rest["hand_l" if bone.endswith("_l") else "hand_r"]
        if top in ("bare", "short"):
            region = "skin"
        elif (co - hand).length < 0.06:
            region = "gloves" if st["hands"] == "gloves" else "skin"
        else:
            region = "jacket"
    if st.get("stripes") and region in ("jacket", "pants") and top == "suit" and _trim(bone, co, rest_bones):
        region = "trim"
    if st.get("bands") and region in ("jacket", "pants"):
        # Track suit: contrast shoulders, cuffs and ankle bands, cut along the limbs' edge loops.
        if zone in ("upperarm", "lowerarm", "calf"):
            head, tail = rest_bones[bone]
            along = (co - head).dot(tail - head) / max((tail - head).length_squared, 1e-9)
            if (zone == "upperarm" and along < 0.3) or (zone in ("lowerarm", "calf") and along > 0.72):
                region = "trim"
    return region


def _faces_region(bm, vregion, order):
    for f in bm.faces:
        votes = {}
        for v in f.verts:
            votes[vregion[v.index]] = votes.get(vregion[v.index], 0) + 1
        f.material_index = order.index(max(votes, key=votes.get))


def dress_body(body, rig, mats, style):
    """Colour the body by outfit slot, let clothing stand off the skin (smoothed, so muscles and seams do not
    show through like body paint), and add a separate loose shell (vest, jacket, blazer) where the style has one."""
    import bmesh
    st = STYLES[style]
    names = {vg.index: vg.name for vg in body.vertex_groups}
    rest = {b.name: (rig.matrix_world @ b.head_local) for b in rig.data.bones}
    rest_bones = {b.name: (rig.matrix_world @ b.head_local, rig.matrix_world @ b.tail_local) for b in rig.data.bones}
    order = list(mats)
    me = body.data
    me.materials.clear()
    for key in order:
        me.materials.append(mats[key])

    bm = bmesh.new()
    bm.from_mesh(me)
    deform = bm.verts.layers.deform.active
    bm.verts.ensure_lookup_table()
    vbone, vzone, vregion = [], [], []
    for v in bm.verts:
        dv = v[deform]
        best = max(dv.items(), key=lambda kv: kv[1], default=None)
        bone = names.get(best[0]) if best else None
        zone = _zone(bone)
        vbone.append(bone)
        vzone.append(zone)
        vregion.append(_region(style, zone, bone, v.co, rest, rest_bones))
    _faces_region(bm, vregion, order)

    # Clothing stands off the body: relax the anatomy under it, then push it out along the normal.
    ease = {"jacket": st["ease"][0], "trim": st["ease"][0], "pants": st["ease"][1]}
    if st["top"] == "suit":
        ease["trim"] = st["ease"][0]
    cloth = [v for v in bm.verts if vregion[v.index] in ease and ease[vregion[v.index]] > 0]
    tops = [v for v in cloth if vregion[v.index] != "pants"]
    for i in range(10):
        bmesh.ops.smooth_vert(bm, verts=cloth if i < 4 else tops, factor=0.5,
                              use_axis_x=True, use_axis_y=True, use_axis_z=True)
    # Trousers sit loose over the seat: smooth the buttocks into one plain shape and give it extra room.
    pv = rest["pelvis"]
    seat = [v for v in cloth if v.co.y > pv.y + 0.02 and pv.z - 0.26 < v.co.z < pv.z + 0.06
            and abs(v.co.x - pv.x) < 0.2]
    # Fill the crease: per height slice, nothing behind the pelvis sits deeper than a gentle curve through the
    # fullest point, so the seat reads as one plain rounded shape.
    slices = {}
    for v in seat:
        k = round(v.co.z * 100)
        slices[k] = max(slices.get(k, -1e9), v.co.y)
    for v in seat:
        k = round(v.co.z * 100)
        peak = max(slices.get(k + d, -1e9) for d in (-1, 0, 1))
        v.co.y = max(v.co.y, peak - 2.5 * (v.co.x - pv.x) ** 2)
    for _ in range(12):
        bmesh.ops.smooth_vert(bm, verts=seat, factor=0.6, use_axis_x=True, use_axis_y=True, use_axis_z=True)
    bm.normal_update()
    seat_set = set(seat)
    for v in cloth:
        v.co += v.normal * (ease[vregion[v.index]] + (0.012 if v in seat_set else 0.0))

    shell = st.get("shell")
    if shell:
        cx = rest["spine_02"].x
        z_button = rest["spine_02"].z
        z_neck = rest["neck_01"].z
        hand = {s_: rest[f"hand_{s_}"] for s_ in ("l", "r")}
        zones = {"vest": ("torso",), "jacket": ("torso", "upperarm", "lowerarm"),
                 "blazer": ("torso", "upperarm", "lowerarm", "pelvis")}[shell]

        def covered(f):
            votes = {}
            for v in f.verts:
                votes[vzone[v.index]] = votes.get(vzone[v.index], 0) + 1
            zone = max(votes, key=votes.get)
            m = f.calc_center_median()
            if zone == "head" or m.z > z_neck + 0.02:
                return False
            hem = HEM - BACK_DROP * max(0.0, min(1.0, (m.y - rest["pelvis"].y) / 0.08))
            if zone in ("hand", "thigh", "calf", "foot"):
                return False
            if zone == "pelvis" or m.z < rest["pelvis"].z + hem:
                if shell != "blazer" or m.z < rest["pelvis"].z - 0.1:
                    return False  # the blazer hangs a little below the waist; the others stop at it
                zone = "pelvis"
            if zone not in zones:
                return False
            if zone == "lowerarm":
                side = "l" if (m - hand["l"]).length < (m - hand["r"]).length else "r"
                head, tail = rest_bones[f"lowerarm_{side}"]
                if (m - head).dot(tail - head) / (tail - head).length_squared > 0.82:
                    return False  # cuff
            if shell in ("vest", "blazer") and f.normal.y < -0.25:  # open front: a V from the button up
                if shell == "vest":
                    w = 0.02 + 0.3 * max(0.0, m.z - z_button)
                else:
                    w = 0.015 + 0.5 * max(0.0, m.z - z_button) + 0.3 * max(0.0, z_button - m.z)
                if abs(m.x - cx) < w:
                    return False
            return True

        faces = [f for f in bm.faces if covered(f)]
        dup = bmesh.ops.duplicate(bm, geom=faces)
        new_faces = [g for g in dup["geom"] if isinstance(g, bmesh.types.BMFace)]
        new_verts = [g for g in dup["geom"] if isinstance(g, bmesh.types.BMVert)]
        shell_index = order.index("shell")
        for f in new_faces:
            f.material_index = shell_index
        for _ in range(3):
            bmesh.ops.smooth_vert(bm, verts=new_verts, factor=0.5, use_axis_x=True, use_axis_y=True, use_axis_z=True)
        bm.normal_update()
        off = {"vest": 0.022, "jacket": 0.024, "blazer": 0.022}[shell]
        for v in new_verts:
            v.co += v.normal * off
        # Cut edges follow the body's faces in steps; relax them along the edge into clean hems.
        rim = [v for v in new_verts if v.is_boundary]
        for _ in range(8):
            moved = {}
            for v in rim:
                nb = [e.other_vert(v) for e in v.link_edges if e.is_boundary]
                if len(nb) == 2:
                    moved[v] = v.co * 0.4 + (nb[0].co + nb[1].co) * 0.3
            for v, co in moved.items():
                v.co = co
        if shell != "vest":
            # The shell is the surface now; the body under it would only poke through. Keep the shirt under
            # the hem, so looking up under it shows cloth rather than the inside of the jacket.
            under = [f for f in faces if f.calc_center_median().z > rest["pelvis"].z + WAIST + 0.06]
            bmesh.ops.delete(bm, geom=under, context="FACES")
        if shell in ("jacket", "blazer"):
            # Stand-up collar: raise the shell's neckline.
            neck = rest["neck_01"]
            new_set = set(new_verts)
            edges = [e for e in bm.edges if e.is_boundary and all(v in new_set for v in e.verts)
                     and all(v.co.z > neck.z - 0.07 and (Vector((v.co.x - neck.x, v.co.y - neck.y))).length < 0.13
                             for v in e.verts)]
            ext = bmesh.ops.extrude_edge_only(bm, edges=edges)
            for v in [g for g in ext["geom"] if isinstance(g, bmesh.types.BMVert)]:
                out = Vector((v.co.x - neck.x, v.co.y - neck.y, 0))
                if out.length > 1e-6:
                    out.normalize()
                v.co += Vector((0, 0, 0.045)) + out * 0.012
            for f in [g for g in ext["geom"] if isinstance(g, bmesh.types.BMFace)]:
                f.material_index = shell_index
    bm.to_mesh(me)
    bm.free()


def decal_disc(center, right, up, radius, place, rings=6, segments=32):
    """Round decal mesh with UVs spanning its circle (u along `right`, v along `up`, as seen by the viewer).
    `place(point)` moves each vertex onto the surface it sits on."""
    import bmesh
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    grid = []
    for i in range(rings + 1):
        r = radius * i / rings
        ring = []
        for j in range(1 if i == 0 else segments):
            a = 2 * math.pi * j / segments
            x, y = r * math.cos(a), r * math.sin(a)
            v = bm.verts.new(place(center + right * x + up * y))
            ring.append((v, (0.5 + x / (2 * radius), 0.5 + y / (2 * radius))))
        grid.append(ring)

    def face(corners):
        f = bm.faces.new([c[0] for c in corners])
        for loop, c in zip(f.loops, corners):
            loop[uv].uv = c[1]

    for j in range(segments):
        face([grid[0][0], grid[1][j], grid[1][(j + 1) % segments]])
    for i in range(1, rings):
        for j in range(segments):
            k = (j + 1) % segments
            face([grid[i][j], grid[i + 1][j], grid[i + 1][k], grid[i][k]])
    bm.normal_update()
    return bm


def back_patch(rig, body, mat, lift):
    """Crew badge on the upper back, following the curve of whatever is outermost there (jacket, vest, shirt
    or bare skin, as a tattoo); `lift` is how far it stands off that surface."""
    s3 = rig.matrix_world @ rig.pose.bones["spine_03"].head
    centre = Vector((s3.x, 0, s3.z - 0.03))
    radius = 0.085
    back = [v.co for v in body.data.vertices
            if abs(v.co.x - centre.x) < radius + 0.03 and abs(v.co.z - centre.z) < radius + 0.03 and v.co.y > s3.y]

    def place(q):
        near = [c.y for c in back if (c.x - q.x) ** 2 + (c.z - q.z) ** 2 < 0.02 ** 2]
        return Vector((q.x, max(near) + lift, q.z))

    # Seen from behind (+Y, the rig faces -Y), the viewer's right is -X.
    bm = decal_disc(centre, Vector((-1, 0, 0)), Vector((0, 0, 1)), radius, place, rings=3, segments=20)
    _attach(mesh_object("back_patch", bm, mat, None, 40), rig, "spine_03")


def belt(rig, body):
    """Leather belt with a metal buckle along the waistline, where the top ends and the trousers begin."""
    from srlib.scene import join
    pelvis = rig.matrix_world @ rig.pose.bones["pelvis"].head
    z = pelvis.z + WAIST
    near = [v.co for v in body.data.vertices if abs(v.co.z - z) < 0.015 and (v.co - pelvis).length < 0.3]
    rx = max(abs(c.x - pelvis.x) for c in near) + 0.004
    front = max(pelvis.y - c.y for c in near) + 0.004
    back = max(c.y - pelvis.y for c in near) + 0.004
    pts = []
    for k in range(37):
        a = 2 * math.pi * k / 36
        dx, dy = math.sin(a), -math.cos(a)
        pts.append((pelvis.x + dx * rx, pelvis.y + dy * (front if dy < 0 else back), z))
    leather = materials.pbr("M_belt", (0.035, 0.022, 0.015), roughness=0.45, coat=0.3)
    steel = materials.pbr("M_buckle", (0.7, 0.7, 0.72), metallic=1.0, roughness=0.3)
    band = shapes.tube(pts, 0.006, segments=8, smooth=2, caps=False)
    import bmesh
    from srlib.scene import transform_bm
    for v in band.verts:  # flatten the round tube into a 4 cm strap
        v.co.z = z + (v.co.z - z) * 3.5
    buckle = shapes.cube((0.06, 0.012, 0.045), (pelvis.x, pelvis.y - front - 0.004, z), bevel=0.004)
    obj = join([mesh_object("belt_band", band, leather, None, 40), mesh_object("buckle", buckle, steel, None, 40)],
               "belt")
    _attach(obj, rig, "pelvis")


def neck_chain(rig, body, mat):
    """Heavy chain round the neck, resting on the collarbones."""
    n = rig.matrix_world @ rig.pose.bones["neck_01"].head
    base = n.z - 0.045
    near = [v.co for v in body.data.vertices if abs(v.co.z - base) < 0.012 and (v.co - n).length < 0.2]
    rx = max(abs(c.x - n.x) for c in near) + 0.006
    front = max(n.y - c.y for c in near) + 0.006
    back = max(c.y - n.y for c in near) + 0.006
    pts = []
    for k in range(33):
        a = 2 * math.pi * k / 32
        dx, dy = math.sin(a), -math.cos(a)  # starts at the front (-Y)
        drop = 0.06 * max(0.0, -dy) ** 3  # hangs lower at the front
        ry = front * (1 + 0.6 * max(0.0, -dy) ** 3) if dy < 0 else back
        pts.append((n.x + dx * rx, n.y + dy * ry, base - drop))
    chain = shapes.tube(pts, 0.0055, segments=6, smooth=2, caps=False)
    _attach(mesh_object("neck_chain", chain, mat, None, 40), rig, "spine_03")


def _attach(obj, rig, bone):
    """Parent a rigid part to a bone, keeping its world placement."""
    bpy.context.view_layer.update()
    world = obj.matrix_world.copy()
    obj.parent = rig
    obj.parent_type = "BONE"
    obj.parent_bone = bone
    bpy.context.view_layer.update()
    obj.matrix_world = world
    return obj


def _on_shell(c, a, b, h):
    """Point maker on an ellipsoid shell centred at c with semi-axes a (x), b (y), h (z). Front is -Y."""
    def at(x, psi):
        s = math.sqrt(max(0.0, 1 - (x / a) ** 2))
        return (c.x + x, c.y - b * s * math.cos(psi), c.z + h * s * math.sin(psi))
    return at


def helmet(rig, mats):
    """Full-face race helmet built around the head bone: rounded shell with chin bar, wide smoked visor on side
    pivots, contrast centre stripe, brow and chin vents, rear spoiler and a padded neck roll."""
    import bmesh
    from srlib.scene import join, transform_bm
    head = rig.pose.bones["head"]
    h, t = rig.matrix_world @ head.head, rig.matrix_world @ head.tail
    c = h + (t - h) * 0.42 + Vector((0, -0.006, -0.02))
    R, sx, sy, sz = 0.152, 0.93, 1.1, 1.0
    a_, b_, h_ = R * sx, R * sy, R * sz
    shell = shapes.sphere(R, 28, 14, location=c, scale=(sx, sy, sz))
    # eye port and neck opening
    def cut(f):
        m = f.calc_center_median()
        eye = m.y < c.y - 0.075 and c.z - 0.045 < m.z < c.z + 0.035 and abs(m.x - c.x) < 0.105
        return eye or m.z < c.z - 0.118
    bmesh.ops.delete(shell, geom=[f for f in shell.faces if cut(f)], context="FACES")
    bmesh.ops.solidify(shell, geom=shell.faces[:], thickness=0.011)
    parts = [mesh_object("helmet_shell", shell, mats["helmet"], None, 40)]

    # visor: a curved sheet hugging the shell over the eye port
    def visor_pt(u, v):
        ang = math.radians(-152 + 124 * u)  # around Z, -90 is straight ahead
        z = -0.066 + 0.128 * v
        k = math.sqrt(max(0.0, 1 - (z / (h_ + 0.004)) ** 2))
        return (c.x + (a_ + 0.004) * k * math.cos(ang), c.y + (b_ + 0.004) * k * math.sin(ang), c.z + z)
    parts.append(mesh_object("helmet_visor", shapes.sheet(visor_pt, 16, 3, 0.004), mats["visor"], None, 40))
    for side in (-1, 1):
        pod = shapes.cylinder(0.024, 0.014, 10, "X", location=(c.x + side * (a_ + 0.004), c.y - 0.035, c.z + 0.005), bevel=0.004)
        parts.append(mesh_object("visor_pivot", pod, mats["vent"], None, 40))

    # centre stripe from brow to nape
    on = _on_shell(c, a_ + 0.003, b_ + 0.003, h_ + 0.003)
    stripe = shapes.sheet(lambda u, v: on(-0.028 + 0.056 * v, math.radians(28 + 140 * u)), 16, 1, 0.002)
    parts.append(mesh_object("helmet_stripe", stripe, mats["helmet_trim"], None, 40))
    for side in (-1, 1):  # thin pinstripes either side
        pin = shapes.sheet(lambda u, v, sd=side: on(sd * (0.045 + 0.008 * v), math.radians(40 + 120 * u)), 12, 1, 0.002)
        parts.append(mesh_object("helmet_pin", pin, mats["helmet_trim"], None, 40))

    # brow vents, chin vent, rear spoiler
    for side in (-1, 1):
        x, y, z = on(side * 0.045, math.radians(62))
        vent = shapes.cube((0.022, 0.05, 0.014), (x, y, z), bevel=0.005, rotation=(math.radians(-28), 0, 0))
        parts.append(mesh_object("brow_vent", vent, mats["vent"], None, 40))
    x, y, z = on(0.0, math.radians(-38))
    parts.append(mesh_object("chin_vent", shapes.cube((0.06, 0.018, 0.03), (x, y + 0.004, z), bevel=0.006, rotation=(math.radians(20), 0, 0)), mats["vent"], None, 40))
    x, y, z = on(0.0, math.radians(150))
    parts.append(mesh_object("spoiler", shapes.cube((0.13, 0.05, 0.016), (x, y + 0.012, z + 0.006), bevel=0.006, rotation=(math.radians(-25), 0, 0)), mats["helmet"], None, 40))

    # padded neck roll filling the bottom opening
    k = math.sqrt(1 - (0.118 / h_) ** 2)
    roll = shapes.revolve([(1.0 + 0.16 * math.cos(2 * math.pi * i / 8), 0.16 * math.sin(2 * math.pi * i / 8)) for i in range(6)], 20, "Z", closed_profile=True)
    transform_bm(roll, (c.x, c.y, c.z - 0.112), (0, 0, 0), (a_ * k * 0.93, b_ * k * 0.93, 0.1))
    parts.append(mesh_object("neck_roll", roll, mats["vent"], None, 40))
    obj = _attach(join(parts, "helmet"), rig, "head")
    if "crew" in mats:
        # Crew badges on both sides of the shell, curved onto it.
        def place(q):
            d = q - c
            k = 1 / math.sqrt((d.x / a_) ** 2 + (d.y / b_) ** 2 + (d.z / h_) ** 2)
            return c + d * k * 1.012
        for side, sx in (("l", 1), ("r", -1)):
            centre = c + Vector((sx * a_, 0.03, 0.025))
            # Seen from the left (+X) the viewer's right is +Y (the back); from the right it is -Y.
            bm = decal_disc(centre, Vector((0, sx, 0)), Vector((0, 0, 1)), 0.05, place, rings=2, segments=16)
            _attach(mesh_object(f"helmet_badge_{side}", bm, mats["crew"], None, 40), rig, "head")
    return obj


def armour(rig, mats):
    """Rigid suit armour on the bones: knee sliders, elbow cups, shoulder caps and the aero hump."""
    for side, sx in (("l", 1), ("r", -1)):
        knee = rig.matrix_world @ rig.pose.bones[f"calf_{side}"].head
        slider = shapes.sphere(0.05, 12, 6, location=(knee.x + sx * 0.055, knee.y - 0.02, knee.z - 0.01), scale=(0.32, 0.9, 1.15))
        _attach(mesh_object(f"knee_slider_{side}", slider, mats["armour"], None, 40), rig, f"calf_{side}")
        guard = shapes.sphere(0.055, 12, 6, location=(knee.x, knee.y - 0.05, knee.z - 0.02), scale=(0.9, 0.4, 1.1))
        _attach(mesh_object(f"knee_guard_{side}", guard, mats["trim"], None, 40), rig, f"calf_{side}")

        elbow = rig.matrix_world @ rig.pose.bones[f"lowerarm_{side}"].head
        cup = shapes.sphere(0.042, 10, 6, location=(elbow.x, elbow.y + 0.035, elbow.z), scale=(0.9, 0.45, 1.0))
        _attach(mesh_object(f"elbow_cup_{side}", cup, mats["armour"], None, 40), rig, f"lowerarm_{side}")

        sh = rig.pose.bones[f"upperarm_{side}"]
        top = rig.matrix_world @ sh.head
        along = (rig.matrix_world @ sh.tail - top).normalized()
        cap = shapes.sphere(0.066, 12, 6, location=top + along * 0.05 + Vector((sx * 0.04, 0, 0.03)), scale=(0.85, 0.95, 0.62))
        _attach(mesh_object(f"shoulder_cap_{side}", cap, mats["trim"], None, 40), rig, f"upperarm_{side}")

    spine = rig.matrix_world @ rig.pose.bones["spine_03"].head
    neck = rig.matrix_world @ rig.pose.bones["neck_01"].head
    hump = shapes.sphere(0.08, 14, 8, location=(neck.x, neck.y + 0.07, neck.z - 0.12), scale=(0.8, 0.5, 1.4))
    _attach(mesh_object("aero_hump", hump, mats["trim"], None, 40), rig, "spine_03")


def boots(rig, mat, kind="boots"):
    """Rigid footwear on the foot bones, so feet read as boots or shoes rather than bare toes."""
    shaft_h, sole_h = {"boots": (0.20, 0.09), "sneakers": (0.07, 0.085), "shoes": (0.05, 0.07)}[kind]
    from srlib.scene import join
    for side in ("l", "r"):
        foot, ball = rig.pose.bones[f"foot_{side}"], rig.pose.bones[f"ball_{side}"]
        ankle = rig.matrix_world @ foot.head
        toe = rig.matrix_world @ ball.tail
        fwd = Vector((toe.x - ankle.x, toe.y - ankle.y, 0))
        length = fwd.length + 0.06
        fwd.normalize()
        mid = ankle + fwd * (length / 2 - 0.07)
        yaw = math.atan2(fwd.x, -fwd.y)
        mid.z = sole_h / 2
        sole = shapes.cube((0.105, length, sole_h), tuple(mid), bevel=0.03, segments=3, rotation=(0, 0, yaw))
        shaft = shapes.cylinder(0.062, shaft_h, 16, "Z", location=(ankle.x, ankle.y, ankle.z + 0.03 - (0.20 - shaft_h) / 2))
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


def build_rider(style):
    st = STYLES[style]
    # Heavy-set street riders: big shoulders and arms, thick neck.
    body, rig = make_human(muscle=1.0, weight=0.72, height=0.6)
    rig.name = "rider_rig"
    body.name = "rider_body"
    rig.data.name = "rider_skeleton"
    for pb in rig.pose.bones:
        pb.rotation_mode = "QUATERNION"

    pal = PALETTES[style][0]
    leather = dict(roughness=0.5, coat=0.2, coat_roughness=0.4)
    fabric = {
        "suit": dict(roughness=0.6, coat=0.08, coat_roughness=0.5),
        "long": dict(roughness=0.45, coat=0.15, coat_roughness=0.4) if st.get("bands") else dict(roughness=0.85),
    }.get(st["top"], dict(roughness=0.85))
    pants = (dict(roughness=0.6, coat=0.08, coat_roughness=0.5) if st["top"] == "suit"
             else dict(roughness=0.45, coat=0.15, coat_roughness=0.4) if st.get("bands") else dict(roughness=0.9))
    shell = leather if st.get("shell") in ("jacket",) else dict(roughness=0.8)
    mats = {
        "jacket": materials.pbr("M_jacket", pal["jacket"], **fabric),
        "shell": materials.pbr("M_shell", pal["shell"], **shell),
        "pants": materials.pbr("M_pants", pal["pants"], **pants),
        "trim": materials.pbr("M_trim", pal["trim"], **fabric),
        "gloves": materials.pbr("M_gloves", pal["gloves"], roughness=0.55),
        "boots": materials.pbr("M_boots", pal["boots"], roughness=0.5, coat=0.3),
        "skin": materials.pbr("M_skin", pal["skin"], roughness=0.5),
    }
    smooth_seat(body, rig)
    dress_body(body, rig, mats, style)
    if not st.get("shell"):
        del mats["shell"]
        body.data.materials.pop(index=list(body.data.materials).index(bpy.data.materials["M_shell"]))
    hmats = {
        "helmet": materials.pbr("M_helmet", (0.75, 0.75, 0.78), roughness=0.25, coat=1.0, coat_roughness=0.03),
        "visor": materials.pbr("M_visor", (0.02, 0.02, 0.025), roughness=0.05, metallic=0.3),
        "helmet_trim": materials.pbr("M_helmet_trim", (0.8, 0.8, 0.8), roughness=0.25, coat=1.0, coat_roughness=0.03),
        "vent": materials.pbr("M_helmet_vent", (0.015, 0.015, 0.017), roughness=0.5),
    }
    # Crew badges: the client puts the crew's badge texture on these (white base, so it shows as drawn).
    crew_mats = {
        "patch": materials.pbr("M_crew_patch", (0.8, 0.8, 0.8), roughness=0.85),
        "helmet": materials.pbr("M_crew_helmet", (0.8, 0.8, 0.8), roughness=0.25, coat=1.0, coat_roughness=0.03),
        "tattoo": materials.pbr("M_crew_tattoo", (0.8, 0.8, 0.8), roughness=0.5),
    }
    if style != "police":
        hmats["crew"] = crew_mats["helmet"]
    helmet(rig, hmats)
    if st.get("armour"):
        armour(rig, {"armour": materials.pbr("M_armour", (0.04, 0.04, 0.045), roughness=0.35, coat=0.5),
                     "trim": mats["trim"]})
    if style != "police":
        # Crew badge on the back: a sewn patch on clothes, a tattoo on bare skin. The client draws the badge.
        tattoo = st["top"] == "bare" and not st.get("shell")
        back_patch(rig, body, crew_mats["tattoo" if tattoo else "patch"], 0.0015 if tattoo else 0.004)
    if st["top"] == "bare":  # elsewhere the top hangs over the waistline
        belt(rig, body)
    if st.get("chain"):
        neck_chain(rig, body, materials.pbr("M_chain", (0.75, 0.55, 0.2), metallic=1.0, roughness=0.25))
    boots(rig, mats["boots"], st["feet"])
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
    knee_poles = {}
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
            if limb == "foot":
                knee_poles[side] = pole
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
            # Knee pole swung out from straight ahead (-Y) by the splay angle.
            a = math.radians(cfg["splay"])
            knee_poles[side].location = (sx * (0.25 + 0.9 * math.sin(a)), -0.9 * math.cos(a), 0.1)
        R.update()

    # --- seated poses ---------------------------------------------------------------------------------------
    set_ik(True)
    poses = {}
    for pose in SEATED:
        seated_base(pose)
        poses[pose] = capture(rig)

    # --- swings: a flat, wide sweep. The hand leaves the bar and the arm goes out wide at shoulder height,
    # cocked right back behind with the torso coiled away; then the whole arm sweeps round horizontally,
    # out to the side at full stretch at the moment of contact, and on round to the front before coming back
    # to the bar. The wrist is turned so the weapon lies flat and leads the sweep (`aim`).
    def aim_weapon(side, direction):
        """Turn the hand so the held weapon (the socket's +Z, out of the thumb side) points along `direction`
        (armature space)."""
        pb = rig.pose.bones[f"hand_{side}"]
        now = (pb.matrix.to_3x3() @ pb.bone.matrix_local.to_3x3().inverted()) @ Vector((0, 0, 1))
        q = now.rotation_difference(Vector(direction).normalized())
        axis, angle = q.to_axis_angle()
        if angle > 1e-4:
            R.rotate(pb, tuple(axis), angle)

    swings = {}
    for side, sx in (("L", 1), ("R", -1)):
        s = side.lower()
        keys = []
        path = [  # (frame, hand offset from its bar position, weapon direction or None, torso twist toward the
                  # swing side, lean into it; degrees). The rig faces -Y; +X is the left.
            (0, (0, 0, 0), None, 0, 0, 0.0),
            (6, (sx * 0.22, 0.55, 0.40), (sx * 0.35, 0.92, 0.12), -45, -6, 0.0),
            (8, (sx * 0.80, 0.38, 0.36), (sx * 0.85, 0.5, 0.08), -12, 8, 0.08),
            (10, (sx * 1.1, 0.02, 0.30), (sx * 0.9, -0.42, 0.04), 25, 24, 0.16),
            (13, (sx * 0.56, -0.38, 0.28), (sx * 0.25, -0.97, 0.0), 52, 18, 0.12),
            (16, (sx * 0.26, -0.22, 0.16), (sx * 0.15, -0.8, 0.45), 30, 6, 0.04),
            (20, (0, 0, 0), None, 0, 0, 0.0),
        ]
        # The last value: how far the hips slide across the seat toward the swing, metres, to reach out.
        for frame, (dx, dy, dz), aim, twist, lean, slide in path:
            seated_base("upright")
            R.translate(rig.pose.bones["pelvis"], (sx * slide, 0, 0))
            base = targets[("hand", s)].location.copy()
            targets[("hand", s)].location = base + Vector((dx, dy, dz))
            # Leaning into the swing side rolls the torso toward +X for the left (rig faces -Y).
            R.rotate(rig.pose.bones["spine_01"], (0, 1, 0), -math.radians(lean) * sx * 0.5)
            R.rotate(rig.pose.bones["spine_02"], (0, 1, 0), -math.radians(lean) * sx * 0.5)
            R.rotate(rig.pose.bones["spine_02"], (0, 0, 1), math.radians(twist) * sx * 0.5)
            R.rotate(rig.pose.bones["spine_03"], (0, 0, 1), math.radians(twist) * sx * 0.5)
            if aim:
                aim_weapon(s, aim)
            keys.append((frame, capture(rig)))
        swings[f"swing_{side}"] = keys

    # --- kicks: unarmed riders kick out sideways. The foot leaves the peg and the knee chambers high toward the
    # chest while the torso leans well away, then the leg stamps out straight to the side, holds for the impact
    # and comes back to the peg. Same timing as a swing.
    for side, sx in (("L", 1), ("R", -1)):
        s = side.lower()
        keys = []
        # (frame, foot offset from its peg position, torso lean away from the kick in degrees, how far the
        # hips slide off the seat toward the kick in metres: the rider hangs off the bike to reach)
        path = [
            (0, (0, 0, 0), 0, 0.0),
            (6, (sx * 0.16, -0.06, 0.44), 20, 0.06),
            (8, (sx * 0.55, -0.04, 0.36), 26, 0.14),
            (10, (sx * 1.1, 0.02, 0.27), 32, 0.24),
            (13, (sx * 1.05, 0.04, 0.24), 30, 0.22),
            (16, (sx * 0.45, 0.0, 0.20), 16, 0.1),
            (20, (0, 0, 0), 0, 0.0),
        ]
        for frame, (dx, dy, dz), lean, slide in path:
            seated_base("upright")
            R.translate(rig.pose.bones["pelvis"], (sx * slide, 0, 0))
            base = targets[("foot", s)].location.copy()
            targets[("foot", s)].location = base + Vector((dx, dy, dz))
            # Rolling about the forward axis (rig faces -Y): positive sx leans the torso toward -X, away.
            R.rotate(rig.pose.bones["spine_01"], (0, 1, 0), math.radians(lean) * sx * 0.5)
            R.rotate(rig.pose.bones["spine_02"], (0, 1, 0), math.radians(lean) * sx * 0.5)
            keys.append((frame, capture(rig)))
        swings[f"kick_{side}"] = keys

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

    def run_frames(cycle=20, thigh=48, calf=95, arm=38, elbow=80, lean=14, bob=0.035):
        """A running stride: body leaning forward, elbows bent and pumping, knees driving high, heels kicking
        up behind, and the body rising off the ground between steps."""
        frames = []
        steps = 16
        for i in range(steps + 1):
            t = i / steps
            a = 2 * math.pi * t
            R.reset_pose(rig)
            arms_down()
            R.translate(rig.pose.bones["pelvis"], (0, 0, bob * abs(math.sin(a)) - 0.04))
            R.rotate(rig.pose.bones["spine_01"], (1, 0, 0), math.radians(lean))
            for side, ph in (("l", 0.0), ("r", math.pi)):
                sn = math.sin(a + ph)
                # Thighs drive further forward than back; the calf folds as the leg swings through.
                R.rotate(rig.pose.bones[f"thigh_{side}"], (1, 0, 0), math.radians(-thigh) * (sn + 0.25) - math.radians(lean))
                R.rotate(rig.pose.bones[f"calf_{side}"], (1, 0, 0), math.radians(calf) * max(0.0, math.cos(a + ph)) + math.radians(12))
                other = "r" if side == "l" else "l"
                R.rotate(rig.pose.bones[f"upperarm_{other}"], (1, 0, 0), math.radians(-arm) * sn)
                R.rotate(rig.pose.bones[f"lowerarm_{other}"], (1, 0, 0), math.radians(-elbow))
            frames.append((round(t * cycle), capture(rig)))
        return frames

    down = [(0, lying_ground())]
    getup_ground = [(0, lying_ground()), (14, kneel_ground()), (28, stand_ground())]
    walk = walk_frames()
    run = run_frames()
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
    clip(rig, "run", run)
    clip(rig, "lift", lift)

    # LODs (skinned copies share the skeleton)
    for i, target in ((0, 19500), (1, 8500), (2, 2600)):
        lod = decimated_copy(body, f"rider_body_lod{i}", target, rig)
        lod.data.name = lod.name
    lod0 = tri_count(bpy.data.objects["rider_body_lod0"])
    bpy.data.objects.remove(body, do_unlink=True)

    root = empty("rider", size=0.2)
    rig.parent = root
    root.rotation_euler = (0, 0, math.pi)
    set_props(root, asset_type="rider", style=style, outfits=PALETTES[style], lod_distances=[0, 15, 45], clip_fps=FPS)
    bpy.context.scene.render.fps = FPS
    print(f"[rider_{style}] body tris lod0={lod0}")
    return root


ASSETS = {f"rider_{style}": ("riders", (lambda s: lambda: build_rider(s))(style)) for style in STYLES}
