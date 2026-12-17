"""Melee weapons. Convention: origin at the centre of the grip, weapon extends along +Z from the fist,
striking side faces +Y. length_class (short | medium | long) picks the swing timing; one swing clip fits all."""
from srlib import materials, shapes
from srlib.scene import empty, make_lods, mesh_object, set_props


def root(name, length_class, length, damage_hint):
    r = empty(f"weapon_{name}", size=0.1)
    set_props(r, asset_type="weapon", weapon_id=name, length_class=length_class, length=length, grip_offset=[0, 0, 0],
              damage_hint=damage_hint)
    empty("socket_grip", parent=r, size=0.03)
    return r


def hand():
    """Bare fist: no mesh; the entry carries the grip and timing data."""
    root("hand", "short", 0.0, "light")


def bottle():
    r = root("bottle", "medium", 0.27, "medium")
    glass = materials.pbr("M_bottle_glass", (0.08, 0.35, 0.12), roughness=0.05, transmission=0.9, ior=1.5)
    label = materials.pbr("M_bottle_label", (0.75, 0.62, 0.3), roughness=0.6)
    # held by the neck (grip at z = 0); the body is the striking end, along +Z
    prof = [(0.0, -0.06), (0.013, -0.06), (0.015, -0.05), (0.014, 0.0), (0.016, 0.03), (0.034, 0.08), (0.036, 0.20),
            (0.034, 0.215), (0.0, 0.218)]
    body = mesh_object("bottle", shapes.revolve(prof, 24, "Z", cap=False), glass, r, 45)
    lab = mesh_object("label", shapes.revolve([(0.0365, 0.11), (0.0365, 0.17)], 24, "Z"), label, r, 45)
    from srlib.scene import join
    make_lods(join([body, lab], "bottle_lod0", r), "bottle", ratios=(0.4,), parent=r)


def bat():
    r = root("bat", "long", 0.84, "heavy")
    wood = materials.pbr("M_bat_wood", (0.55, 0.38, 0.2), roughness=0.45, coat=0.4)
    tape = materials.pbr("M_bat_tape", (0.02, 0.02, 0.02), roughness=0.8)
    prof = [(0.0, -0.10), (0.024, -0.10), (0.027, -0.095), (0.014, -0.085), (0.0125, 0.0), (0.014, 0.15), (0.022, 0.38),
            (0.031, 0.58), (0.033, 0.70), (0.031, 0.735), (0.022, 0.745), (0.0, 0.746)]
    body = mesh_object("bat", shapes.revolve(prof, 24, "Z"), wood, r, 40)
    grip = mesh_object("tape", shapes.revolve([(0.0145, -0.08), (0.0145, 0.12)], 24, "Z"), tape, r, 40)
    from srlib.scene import join
    make_lods(join([body, grip], "bat_lod0", r), "bat", ratios=(0.4,), parent=r)


ASSETS = {
    "weapon_hand": ("weapons", hand),
    "weapon_bottle": ("weapons", bottle),
    "weapon_bat": ("weapons", bat),
}
