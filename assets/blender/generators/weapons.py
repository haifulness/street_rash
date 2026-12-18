"""Melee weapons. Convention: origin at the centre of the grip, weapon extends along +Z from the fist,
striking side faces +Y. One swing clip fits all. They all fight the same in game (shared/catalog/weapons.ts),
so each is built chunky enough to read at race distance and fitted to the same length (TIP): the look is the only difference."""
import math

from srlib import materials, shapes
from srlib.scene import empty, join, make_lods, mesh_object, set_props, transform_bm


def root(name, length_class, length, damage_hint):
    r = empty(f"weapon_{name}", size=0.1)
    set_props(r, asset_type="weapon", weapon_id=name, length_class=length_class, length=length, grip_offset=[0, 0, 0],
              damage_hint=damage_hint)
    empty("socket_grip", parent=r, size=0.03)
    return r


# Every weapon's tip ends this far from the fist, so with the arm at full stretch they all reach exactly as
# far as a kick (and as the sim's hit zone, WeaponDef.reach): no weapon reaches further than another.
TIP = 0.55


def fit(obj, widen=1.0):
    """Stretch or squash a weapon along its length (+Z) so its tip sits at TIP; `widen` scales its girth."""
    from mathutils import Matrix
    top = max(v.co.z for v in obj.data.vertices)
    k = TIP / top
    obj.data.transform(Matrix.Diagonal((widen, widen, k, 1.0)))
    return obj


def hand():
    """Bare fist: no mesh; the entry carries the grip and timing data."""
    root("hand", "short", 0.0, "light")


def bottle():
    """A big glass bottle held by the neck."""
    r = root("bottle", "medium", TIP, "medium")
    glass = materials.pbr("M_bottle_glass", (0.08, 0.35, 0.12), roughness=0.05, transmission=0.9, ior=1.5)
    label = materials.pbr("M_bottle_label", (0.75, 0.62, 0.3), roughness=0.6)
    # held by the neck (grip at z = 0); the body is the striking end, along +Z
    prof = [(0.0, -0.07), (0.015, -0.07), (0.017, -0.06), (0.016, 0.0), (0.019, 0.05), (0.045, 0.12), (0.048, 0.29),
            (0.045, 0.305), (0.0, 0.31)]
    body = mesh_object("bottle", shapes.revolve(prof, 24, "Z", cap=False), glass, r, 45)
    lab = mesh_object("label", shapes.revolve([(0.0485, 0.16), (0.0485, 0.24)], 24, "Z"), label, r, 45)
    make_lods(fit(join([body, lab], "bottle_lod0", r), widen=1.15), "bottle", ratios=(0.4,), parent=r)


def bat():
    """A wooden bat, taped at the handle."""
    r = root("bat", "long", TIP, "heavy")
    wood = materials.pbr("M_bat_wood", (0.55, 0.38, 0.2), roughness=0.45, coat=0.4)
    tape = materials.pbr("M_bat_tape", (0.02, 0.02, 0.02), roughness=0.8)
    prof = [(0.0, -0.10), (0.025, -0.10), (0.028, -0.095), (0.015, -0.085), (0.0135, 0.0), (0.015, 0.18), (0.025, 0.46),
            (0.036, 0.70), (0.038, 0.86), (0.036, 0.895), (0.025, 0.905), (0.0, 0.906)]
    body = mesh_object("bat", shapes.revolve(prof, 24, "Z"), wood, r, 40)
    grip = mesh_object("tape", shapes.revolve([(0.0155, -0.08), (0.0155, 0.14)], 24, "Z"), tape, r, 40)
    make_lods(fit(join([body, grip], "bat_lod0", r)), "bat", ratios=(0.4,), parent=r)


def baton():
    """Side-handle police baton: black polymer shaft, ribbed grip, short side handle by the fist."""
    r = root("baton", "medium", TIP, "medium")
    black = materials.pbr("M_baton", (0.015, 0.015, 0.017), roughness=0.35, coat=0.3)
    rubber = materials.pbr("M_baton_grip", (0.03, 0.03, 0.03), roughness=0.85)
    prof = [(0.0, -0.13), (0.016, -0.13), (0.018, -0.12), (0.016, -0.11), (0.0165, 0.0), (0.019, 0.60),
            (0.017, 0.62), (0.0, 0.625)]
    shaft = mesh_object("baton", shapes.revolve(prof, 16, "Z"), black, r, 40)
    grip = mesh_object("grip", shapes.revolve([(0.0185, -0.1), (0.019, -0.04), (0.0185, 0.07)], 16, "Z"), rubber, r, 40)
    side = mesh_object("side_handle", shapes.cylinder(0.014, 0.13, 12, "Y", location=(0, -0.065, 0.1)), black, r, 40)
    make_lods(fit(join([shaft, grip, side], "baton_lod0", r)), "baton", ratios=(0.4,), parent=r)


def chain():
    """A heavy steel chain wrapped round the fist at one end and swung out in a slight whipping
    curve. Oval links alternate flat and edge-on."""
    r = root("chain", "long", TIP, "heavy")
    steel = materials.pbr("M_chain_steel", (0.55, 0.56, 0.58), metallic=1.0, roughness=0.32)
    wrap = materials.pbr("M_chain_wrap", (0.08, 0.06, 0.05), roughness=0.85)
    links = []
    pitch = 0.05
    n = 11
    for i in range(n):
        z = 0.02 + i * pitch
        # the curve: the far end trails back against the swing (-Y) a little
        y = -0.07 * (z / 0.57) ** 2
        loop = [(0.018 * math.cos(a), 0, 0.032 * math.sin(a)) for a in [k * math.pi / 4 for k in range(8)]]
        loop.append(loop[0])
        link = shapes.tube(loop, 0.0065, segments=5, smooth=1, caps=False)
        transform_bm(link, location=(0, y, z), rotation=(math.atan2(-0.24 * z / 0.57, 1), 0, (i % 2) * math.pi / 2))
        links.append(link)
    body = mesh_object("chain", shapes.merge(*links), steel, r, 50)
    grip = mesh_object("chain_wrap", shapes.cylinder(0.026, 0.12, 14, "Z", location=(0, 0, -0.02)), wrap, r, 40)
    make_lods(fit(join([body, grip], "chain_lod0", r)), "chain", ratios=(0.5,), parent=r)


def newspaper():
    """A tightly rolled newspaper held with tape and two rubber bands; the outer page's edge spirals
    along it and the far end is a little crumpled."""
    r = root("newspaper", "medium", TIP, "light")
    paper = materials.pbr("M_newspaper", (0.78, 0.76, 0.70), roughness=0.9)
    ink = materials.pbr("M_newspaper_ink", (0.12, 0.12, 0.13), roughness=0.9)
    band = materials.pbr("M_rubber_band", (0.7, 0.12, 0.08), roughness=0.6)
    prof = [(0.0, -0.08), (0.028, -0.08), (0.030, 0.0), (0.033, 0.40), (0.037, 0.50), (0.034, 0.52), (0.0, 0.52)]
    roll = mesh_object("roll", shapes.revolve(prof, 18, "Z"), paper, r, 30)
    # the outer page's edge, a thin spiral strip printed with headline ink
    edge = shapes.helix(0.0335, 0.5, 1.5, wire=0.004, steps_per_turn=14, segments=4, location=(0, 0, -0.05))
    strip = mesh_object("edge", edge, ink, r, 40)
    parts = [roll, strip]
    for k, z in enumerate((0.05, 0.33)):
        parts.append(mesh_object(f"band_{k}", shapes.revolve([(0.0335 + 0.003 * k, z), (0.0335 + 0.003 * k, z + 0.012)], 18, "Z"), band, r, 40))
    make_lods(fit(join(parts, "newspaper_lod0", r)), "newspaper", ratios=(0.5,), parent=r)


def racket():
    """A tennis racket: taped grip, open throat, oval frame strung across; the string face faces +Y,
    so it swings flat-on."""
    r = root("racket", "long", TIP, "medium")
    frame = materials.pbr("M_racket_frame", (0.85, 0.85, 0.82), roughness=0.3, coat=0.6)
    accent = materials.pbr("M_racket_accent", (0.9, 0.15, 0.1), roughness=0.35, coat=0.6)
    grip_m = materials.pbr("M_racket_grip", (0.05, 0.05, 0.05), roughness=0.8)
    strings = materials.pbr("M_racket_strings", (0.95, 0.92, 0.6), roughness=0.5)
    parts = []
    parts.append(mesh_object("grip", shapes.cylinder(0.017, 0.22, 8, "Z", location=(0, 0, 0.02)), grip_m, r, 30))
    parts.append(mesh_object("butt", shapes.cylinder(0.02, 0.02, 8, "Z", location=(0, 0, -0.095)), grip_m, r, 30))
    # throat: two arms from the handle to the frame
    hz, a_, b_ = 0.47, 0.105, 0.14  # head centre and half-width / half-length (in X / Z)
    for sx in (1, -1):
        parts.append(mesh_object(f"throat_{sx}", shapes.tube([(0, 0, 0.12), (sx * 0.03, 0, 0.24), (sx * 0.06, 0, hz - b_ + 0.02)], 0.009, segments=8), frame, r, 40))
    ring = [(a_ * math.cos(t), 0, hz + b_ * math.sin(t)) for t in [k * 2 * math.pi / 32 for k in range(32)]]
    ring.append(ring[0])
    parts.append(mesh_object("frame", shapes.tube(ring, 0.011, segments=8, smooth=2, caps=False), frame, r, 40))
    parts.append(mesh_object("bridge", shapes.cylinder(0.008, 0.12, 8, "X", location=(0, 0, hz - b_ + 0.025)), accent, r, 40))
    # strings: a grid inside the oval
    bm = []
    for k in range(-6, 7):
        x = k * a_ / 7
        h = b_ * math.sqrt(max(0.0, 1 - (x / a_) ** 2))
        bm.append(shapes.cylinder(0.0016, 2 * h, 4, "Z", location=(x, 0, hz), caps=False))
    for k in range(-8, 9):
        z = k * b_ / 9
        w = a_ * math.sqrt(max(0.0, 1 - (z / b_) ** 2))
        bm.append(shapes.cylinder(0.0016, 2 * w, 4, "X", location=(0, 0, hz + z), caps=False))
    parts.append(mesh_object("strings", shapes.merge(*bm), strings, r, 60))
    make_lods(fit(join(parts, "racket_lod0", r)), "racket", ratios=(0.5,), parent=r)


ASSETS = {
    "weapon_hand": ("weapons", hand),
    "weapon_bottle": ("weapons", bottle),
    "weapon_bat": ("weapons", bat),
    "weapon_baton": ("weapons", baton),
    "weapon_chain": ("weapons", chain),
    "weapon_newspaper": ("weapons", newspaper),
    "weapon_racket": ("weapons", racket),
}
