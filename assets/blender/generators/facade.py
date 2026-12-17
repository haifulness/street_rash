"""Old-quarter street kit: shophouse façade modules, sidewalk, road, utility pole, cables, tree and small props.

Modules are 4 m wide, face +Y (towards the street) and have their origin at the bottom centre of the
façade line. Stack shop + floor(s) + roof to make a tube house. Textures use world-scale box UVs.
"""
import math
import random

from mathutils import Vector

from srlib import materials, shapes
from srlib.scene import box_uv, empty, join, make_lods, mesh_object, set_props

W = 4.0
SHOP_H, FLOOR_H, ROOF_H = 3.6, 3.2, 1.0
WALL_D = 0.25

PLASTER_TINTS = {
    "ochre": (1.0, 0.78, 0.38),
    "cream": (1.0, 0.95, 0.82),
    "green": (0.72, 0.88, 0.7),
    "grey": (0.8, 0.8, 0.8),
}
SIGN_COLOURS = [(0.55, 0.02, 0.02), (0.7, 0.5, 0.02), (0.02, 0.12, 0.45), (0.02, 0.3, 0.12)]


def mats(tint="ochre"):
    return {
        "plaster": materials.textured(f"M_plaster_{tint}", "plaster_beige", tint=PLASTER_TINTS[tint]),
        "plaster_grey": materials.textured("M_plaster_old", "plaster_grey"),
        "concrete": materials.textured("M_sidewalk", "sidewalk_concrete"),
        "asphalt": materials.textured("M_asphalt", "asphalt"),
        "shutter": materials.textured("M_shutter", "corrugated_iron", metallic=1.0),
        "rust": materials.textured("M_rust", "rusty_metal", metallic=1.0),
        "dark": materials.pbr("M_interior", (0.06, 0.05, 0.045), roughness=0.9),
        "wood": materials.pbr("M_wood_dark", (0.12, 0.06, 0.03), roughness=0.6),
        "glass": materials.pbr("M_window_glass", (0.05, 0.06, 0.07), roughness=0.05, metallic=0.4),
        "iron": materials.pbr("M_iron_paint", (0.02, 0.025, 0.02), roughness=0.5),
        "louvre": materials.pbr("M_louvre_green", (0.08, 0.25, 0.15), roughness=0.55),
        "steel": materials.pbr("M_tank_steel", (0.7, 0.7, 0.72), metallic=1.0, roughness=0.3),
        "kerb": materials.pbr("M_kerb", (0.32, 0.32, 0.31), roughness=0.85),
        "ac": materials.pbr("M_ac_unit", (0.75, 0.75, 0.72), roughness=0.4),
        "paint_line": materials.pbr("M_road_paint", (0.7, 0.68, 0.6), roughness=0.7),
    }


def block(name, size, loc, mat, uv=2.5, parent=None, bevel=0.0):
    obj = mesh_object(name, shapes.cube(size, loc, bevel=bevel), mat, None, 30 if bevel else None)
    box_uv(obj, uv)
    return obj


def wall_with_openings(width, height, depth, openings, mat, y=0.0, uv=2.5):
    """A wall slab (front face at y) with rectangular openings [(x_centre, z_bottom, w, h)]: built from strips."""
    parts = []
    xs = sorted({-width / 2, width / 2, *[o[0] - o[2] / 2 for o in openings], *[o[0] + o[2] / 2 for o in openings]})
    for x0, x1 in zip(xs, xs[1:]):
        xc = (x0 + x1) / 2
        hole = next((o for o in openings if o[0] - o[2] / 2 <= xc <= o[0] + o[2] / 2), None)
        spans = [(0.0, height)] if hole is None else [(0.0, hole[1]), (hole[1] + hole[3], height)]
        for z0, z1 in spans:
            if z1 - z0 > 1e-3 and x1 - x0 > 1e-3:
                parts.append(block("wall", (x1 - x0, depth, z1 - z0), (xc, y - depth / 2, (z0 + z1) / 2), mat, uv))
    return parts


def shop(m, sign=0, seed=1):
    """Ground-floor shop. `sign` picks a plain coloured fascia; None leaves the fascia for a sign
    mesh added on top (the track uses a text atlas)."""
    rnd = random.Random(seed)
    parts = []
    pier = 0.35
    for sx in (-1, 1):
        parts.append(block("pier", (pier, WALL_D, SHOP_H), (sx * (W / 2 - pier / 2), -WALL_D / 2, SHOP_H / 2), m["plaster"]))
    parts.append(block("lintel", (W, WALL_D, 0.7), (0, -WALL_D / 2, SHOP_H - 0.35), m["plaster"]))
    parts.append(block("cornice", (W, 0.12, 0.1), (0, 0.04, SHOP_H - 0.02), m["plaster"], bevel=0.02))
    # fascia sign
    if sign is not None:
        sign_mat = materials.pbr(f"M_sign_{sign}", SIGN_COLOURS[sign % len(SIGN_COLOURS)], roughness=0.45, coat=0.5)
        parts.append(mesh_object("sign", shapes.cube((W - 0.5, 0.08, 0.55), (0, 0.12, SHOP_H - 0.95), bevel=0.015), sign_mat, None, 30))
    parts.append(mesh_object("sign_border", shapes.cube((W - 0.4, 0.06, 0.62), (0, 0.08, SHOP_H - 0.95)), m["iron"], None))
    # rolled shutter housing + side rails
    parts.append(block("shutter_box", (W - 2 * pier, 0.30, 0.32), (0, -0.08, SHOP_H - 0.87), m["shutter"], 1.5))
    for sx in (-1, 1):
        parts.append(block("rail", (0.05, 0.06, SHOP_H - 1.0), (sx * (W / 2 - pier - 0.025), -0.05, (SHOP_H - 1.0) / 2), m["rust"], 1.0))
    # interior: floor, back and side walls, ceiling, shelves with goods
    depth = 3.2
    parts.append(block("floor", (W - 2 * pier, depth, 0.15), (0, -depth / 2, 0.075), m["concrete"], 2.0))
    parts.append(block("back", (W, 0.1, SHOP_H - 0.7), (0, -depth, (SHOP_H - 0.7) / 2), m["dark"]))
    for sx in (-1, 1):
        parts.append(block("side", (0.1, depth, SHOP_H - 0.7), (sx * (W / 2 - pier), -depth / 2, (SHOP_H - 0.7) / 2), m["dark"]))
    parts.append(block("ceiling", (W - 2 * pier, depth, 0.1), (0, -depth / 2, SHOP_H - 0.72), m["dark"]))
    goods = [materials.pbr(f"M_goods_{i}", c, roughness=0.6) for i, c in enumerate([(0.6, 0.1, 0.05), (0.7, 0.6, 0.1), (0.1, 0.3, 0.6), (0.85, 0.85, 0.8), (0.2, 0.45, 0.15)])]
    for sx in (-1, 1):
        x = sx * (W / 2 - pier - 0.3)
        parts.append(block("shelf", (0.5, 2.2, 2.0), (x, -1.9, 1.15), m["wood"], 1.0))
        for i in range(10):
            g = rnd.choice(goods)
            parts.append(mesh_object("good", shapes.cube((0.12 + rnd.random() * 0.15, 0.2, 0.15 + rnd.random() * 0.2),
                                                         (x + sx * 0.3, -1.0 - rnd.random() * 1.8, 0.4 + 0.45 * (i % 4))), g, None))
    parts.append(block("counter", (1.6, 0.6, 0.9), (0.3, -0.9, 0.6), m["wood"], 1.0))
    parts.append(block("step", (W - 2 * pier, 0.3, 0.15), (0, 0.05, 0.075), m["concrete"], 2.0))
    return parts


def floor_balcony(m):
    door = (0.0, 0.0, 1.5, 2.4)
    parts = wall_with_openings(W, FLOOR_H, WALL_D, [door], m["plaster"])
    # french doors: frame + glass panes
    parts.append(block("door_frame", (1.5, 0.08, 2.4), (0, -0.12, 1.2), m["wood"], 1.0))
    for sx in (-1, 1):
        parts.append(mesh_object("pane", shapes.cube((0.55, 0.02, 1.9), (sx * 0.36, -0.08, 1.2)), m["glass"], None))
    # balcony slab, railing, plants, AC unit
    parts.append(block("slab", (3.3, 0.9, 0.15), (0, 0.45, -0.075), m["plaster"], 2.5))
    rail = []
    for z in (0.08, 1.0):
        rail.append(shapes.tube([(-1.6, 0.85, z), (1.6, 0.85, z)], 0.018, 6, 1))
    for sx in (-1, 1):
        rail.append(shapes.tube([(sx * 1.6, 0.0, 1.0), (sx * 1.6, 0.85, 1.0)], 0.018, 6, 1))
        rail.append(shapes.tube([(sx * 1.6, 0.85, 0.0), (sx * 1.6, 0.85, 1.0)], 0.02, 6, 1))
    for i in range(27):
        x = -1.56 + i * 0.12
        rail.append(shapes.tube([(x, 0.85, 0.08), (x, 0.85, 1.0)], 0.007, 4, 1, caps=False))
    parts.append(mesh_object("railing", shapes.merge(*rail), m["iron"], None))
    pot = materials.pbr("M_pot", (0.45, 0.15, 0.06), roughness=0.8)
    leaf = materials.pbr("M_leaf", (0.04, 0.12, 0.03), roughness=0.7)
    for x in (-1.2, 1.1):
        parts.append(mesh_object("pot", shapes.cylinder(0.14, 0.25, 12, "Z", location=(x, 0.6, 0.125), radius2=0.18), pot, None))
        parts.append(mesh_object("plant", shapes.sphere(0.25, 10, 6, location=(x, 0.6, 0.45), scale=(1, 1, 1.2)), leaf, None, 60))
    parts.append(block("ac", (0.8, 0.3, 0.55), (1.45, 0.17, 2.6), m["ac"], 1.0, bevel=0.02))
    return parts


def floor_window(m, shutters_open=(True, False)):
    wins = [(-0.95, 0.9, 0.9, 1.5), (0.95, 0.9, 0.9, 1.5)]
    parts = wall_with_openings(W, FLOOR_H, WALL_D, wins, m["plaster"])
    for (x, z, w, h), open_ in zip(wins, shutters_open):
        parts.append(mesh_object("glass", shapes.cube((w, 0.02, h), (x, -0.15, z + h / 2)), m["glass"], None))
        parts.append(block("sill", (w + 0.2, 0.18, 0.06), (x, 0.05, z - 0.03), m["plaster"], 1.0))
        for sx in (-1, 1):
            # louvred shutter leaves: hinged at the opening edge, open against the wall or closed in the opening
            hinge_x = x + sx * w / 2
            slats = []
            for i in range(12):
                zz = z + 0.08 + i * (h - 0.16) / 11
                if open_:
                    slats.append(shapes.cube((w / 2, 0.012, 0.09), (hinge_x + sx * w / 4, 0.03, zz), rotation=(0.6, 0, 0)))
                else:
                    slats.append(shapes.cube((w / 2, 0.012, 0.09), (x + sx * w / 4, -0.02, zz), rotation=(0.6, 0, 0)))
            frame_x = hinge_x + sx * w / 4 if open_ else x + sx * w / 4
            frame_y = 0.03 if open_ else -0.02
            slats.append(shapes.cube((w / 2, 0.03, 0.05), (frame_x, frame_y, z + 0.02)))
            slats.append(shapes.cube((w / 2, 0.03, 0.05), (frame_x, frame_y, z + h - 0.02)))
            parts.append(mesh_object("shutter", shapes.merge(*slats), m["louvre"], None))
    return parts


def roof(m):
    parts = [block("parapet", (W, 0.2, ROOF_H), (0, -0.1, ROOF_H / 2), m["plaster"]),
             block("coping", (W + 0.06, 0.3, 0.08), (0, -0.1, ROOF_H + 0.04), m["plaster_grey"], 1.0),
             block("roof_slab", (W, 6.0, 0.2), (0, -3.1, 0.1), m["concrete"], 2.0)]
    parts.append(mesh_object("tank", shapes.cylinder(0.5, 1.4, 20, "X", location=(0.6, -1.4, 1.35), bevel=0.04), m["steel"], None, 40))
    for x in (0.1, 1.1):
        parts.append(block("stand", (0.08, 0.8, 0.8), (x, -1.4, 0.6), m["rust"], 1.0))
    return parts


def sidewalk(m, depth=2.6, length=W):
    parts = [block("slab", (length, depth, 0.15), (0, depth / 2, 0.075), m["concrete"], 2.0),
             mesh_object("kerb", shapes.cube((length, 0.18, 0.2), (0, depth + 0.09, 0.08), bevel=0.02), m["kerb"], None, 30)]
    box_uv(parts[-1], 1.0)
    return parts


def road(m, width=8.0, length=W):
    parts = [block("asphalt", (length, width, 0.1), (0, width / 2, -0.05), m["asphalt"], 4.0)]
    parts.append(mesh_object("drain", shapes.cube((0.5, 0.3, 0.02), (1.0, 0.25, 0.005)), m["iron"], None))
    return parts


def pole(m, height=9.0):
    concrete = m["kerb"]
    parts = [mesh_object("shaft", shapes.cylinder(0.14, height, 12, "Z", location=(0, 0, height / 2), radius2=0.09), concrete, None, 40),
             mesh_object("crossarm", shapes.cube((1.4, 0.08, 0.08), (0, 0, height - 0.6)), m["iron"], None)]
    box_uv(parts[0], 1.0)
    insul = materials.pbr("M_insulator", (0.6, 0.6, 0.55), roughness=0.3)
    for x in (-0.6, -0.2, 0.2, 0.6):
        parts.append(mesh_object("insulator", shapes.cylinder(0.04, 0.12, 8, "Z", location=(x, 0, height - 0.5)), insul, None))
    # meter boxes and a coil of spare cable strapped to the pole
    for i, z in enumerate((2.4, 2.9, 3.4)):
        parts.append(mesh_object("meter", shapes.cube((0.28, 0.14, 0.4), (0.2 * (-1) ** i, 0.12, z), bevel=0.01), m["ac"], None))
    coil = shapes.revolve([(0.28, -0.05), (0.32, 0.0), (0.28, 0.05), (0.24, 0.0)], 20, "Y", closed_profile=True, location=(0, 0.18, 5.0))
    parts.append(mesh_object("coil", coil, m["iron"], None))
    return parts


def cables(a, b, count=8, sag=0.8, spread=0.25, seed=3):
    """A sagging bundle of cables from a to b (world points)."""
    rnd = random.Random(seed)
    a, b = Vector(a), Vector(b)
    bms = []
    for i in range(count):
        off = Vector(((rnd.random() - 0.5) * spread, (rnd.random() - 0.5) * spread * 0.3, (rnd.random() - 0.5) * spread))
        s = sag * (0.7 + rnd.random() * 0.6)
        pts = []
        for k in range(13):
            t = k / 12
            p = a.lerp(b, t) + off
            p.z -= s * 4 * t * (1 - t)
            pts.append(p)
        bms.append(shapes.tube(pts, 0.008 + rnd.random() * 0.01, 5, 1, caps=False))
    return shapes.merge(*bms)


def tree(seed=5, height=6.5):
    rnd = random.Random(seed)
    bark = materials.pbr("M_bark", (0.18, 0.15, 0.12), roughness=0.9)
    lime = materials.pbr("M_trunk_paint", (0.8, 0.8, 0.76), roughness=0.8)
    leaf = materials.pbr("M_leaf", (0.04, 0.12, 0.03), roughness=0.7)
    parts = [mesh_object("trunk", shapes.tube([(0, 0, 0), (0.1, 0.05, height * 0.5), (0.2, -0.1, height * 0.75)], 0.16, 10, 3,
                                              radii=[0.2, 0.14, 0.1]), bark, None, 50),
             mesh_object("lime", shapes.cylinder(0.205, 1.0, 12, "Z", location=(0, 0, 0.5)), lime, None, 50)]
    for i in range(9):
        c = Vector((rnd.uniform(-1.6, 1.6), rnd.uniform(-1.4, 1.4), height * 0.75 + rnd.uniform(-0.4, 1.2)))
        parts.append(mesh_object("canopy", shapes.sphere(rnd.uniform(0.9, 1.5), 12, 8, location=c, scale=(1, 1, 0.75)), leaf, None, 60))
    return parts


def stool(colour=(0.05, 0.2, 0.6)):
    """Plastic stool. With colour None the plastic is near-white `M_tint_plastic`, for tinting per instance."""
    if colour is None:
        plastic = materials.pbr("M_tint_plastic", (0.85, 0.85, 0.85), roughness=0.45)
    else:
        plastic = materials.pbr(f"M_stool_{colour[2]:.2f}", colour, roughness=0.45)
    seat = shapes.cylinder(0.14, 0.03, 16, "Z", location=(0, 0, 0.26), bevel=0.01)
    legs = shapes.revolve([(0.12, 0.0), (0.15, 0.0), (0.13, 0.25), (0.11, 0.25)], 16, "Z", closed_profile=True)
    return [mesh_object("stool", shapes.merge(seat, legs), plastic, None, 40)]


def table():
    top = materials.pbr("M_table", (0.7, 0.7, 0.68), roughness=0.4)
    t = shapes.cube((0.6, 0.6, 0.03), (0, 0, 0.42), bevel=0.01)
    for sx in (-1, 1):
        for sy in (-1, 1):
            t = shapes.merge(t, shapes.cylinder(0.015, 0.42, 6, "Z", location=(sx * 0.26, sy * 0.26, 0.21)))
    return [mesh_object("table", t, top, None, 40)]


def stall(seed=11):
    """Street vendor stall: folding table with produce baskets under a canvas umbrella."""
    rnd = random.Random(seed)
    wood = materials.pbr("M_wood_dark", (0.12, 0.06, 0.03), roughness=0.6)
    metal = materials.pbr("M_iron_paint", (0.02, 0.025, 0.02), roughness=0.5)
    canvas = materials.pbr("M_tint_canvas", (0.85, 0.85, 0.85), roughness=0.8)
    weave = materials.pbr("M_basket", (0.42, 0.3, 0.15), roughness=0.9)
    produce = [materials.pbr(f"M_produce_{i}", c, roughness=0.55) for i, c in
               enumerate([(0.55, 0.06, 0.03), (0.75, 0.5, 0.05), (0.2, 0.42, 0.08), (0.6, 0.35, 0.05)])]
    parts = [mesh_object("top", shapes.cube((1.6, 0.8, 0.04), (0, 0, 0.72)), wood, None)]
    for sx in (-1, 1):
        for sy in (-1, 1):
            parts.append(mesh_object("leg", shapes.cylinder(0.018, 0.7, 6, "Z", location=(sx * 0.74, sy * 0.34, 0.35)), metal, None))
    for i, x in enumerate((-0.5, 0.0, 0.5)):
        parts.append(mesh_object("basket", shapes.cylinder(0.22, 0.12, 14, "Z", location=(x, 0, 0.8), radius2=0.26), weave, None, 40))
        fruit = [shapes.sphere(0.045 + rnd.random() * 0.02, 8, 5, location=(x + rnd.uniform(-0.15, 0.15), rnd.uniform(-0.15, 0.15), 0.88 + rnd.random() * 0.05))
                 for _ in range(9)]
        parts.append(mesh_object("produce", shapes.merge(*fruit), produce[(i + seed) % len(produce)], None, 60))
    parts.append(mesh_object("pole", shapes.cylinder(0.02, 2.3, 8, "Z", location=(0.7, 0.3, 1.15)), metal, None))
    umbrella = shapes.revolve([(0.0, 2.45), (1.2, 2.15), (1.25, 2.1)], 16, "Z", location=(0.7, 0.3, 0.0))
    parts.append(mesh_object("umbrella", umbrella, canvas, None, 50))
    return parts


def cart():
    """Glass-box food cart on two bicycle wheels, the way banh mi and snack carts look."""
    metal = materials.pbr("M_cart_steel", (0.6, 0.6, 0.62), metallic=1.0, roughness=0.3)
    glass = materials.pbr("M_window_glass", (0.05, 0.06, 0.07), roughness=0.05, metallic=0.4)
    paint = materials.pbr("M_tint_cart", (0.85, 0.85, 0.85), roughness=0.4)
    rubber = materials.pbr("M_rubber_cart", (0.02, 0.02, 0.02), roughness=0.9)
    parts = [mesh_object("body", shapes.cube((1.2, 0.6, 0.7), (0, 0, 0.75), bevel=0.02), paint, None, 30),
             mesh_object("case", shapes.cube((1.1, 0.5, 0.5), (0, 0, 1.36)), glass, None),
             mesh_object("case_top", shapes.cube((1.2, 0.6, 0.03), (0, 0, 1.63)), metal, None)]
    for sx in (-1, 1):
        parts.append(mesh_object("wheel", shapes.cylinder(0.3, 0.04, 20, "Y", location=(sx * 0.42, -0.36, 0.3)), rubber, None, 40))
        parts.append(mesh_object("handle", shapes.tube([(sx * 0.25, 0.3, 1.0), (sx * 0.25, 0.75, 0.95)], 0.015, 6, 1), metal, None))
    parts.append(mesh_object("leg", shapes.cylinder(0.02, 0.4, 6, "Z", location=(0, 0.25, 0.2)), metal, None))
    return parts


def module(name, parts, x=0.0, ratios=(0.4,)):
    root = empty(f"prop_{name}", (x, 0, 0), size=0.5)
    set_props(root, asset_type="prop", prop_id=name, lod_distances=[0, 40])
    for p in parts:
        p.location.x += x
    make_lods(join(parts, f"{name}_lod0", root), name, ratios=ratios, parent=root)
    return root


def build_kit():
    m = mats("ochre")
    x = 0.0
    for name, parts in (
        ("facade_shop", shop(m)),
        ("facade_floor_balcony", floor_balcony(m)),
        ("facade_floor_window", floor_window(m)),
        ("facade_roof", roof(m)),
        ("sidewalk", sidewalk(m)),
        ("road", road(m)),
        ("pole", pole(m)),
        ("tree", tree()),
        ("stool", stool()),
        ("table", table()),
        ("stool_tint", stool(None)),
        ("stall", stall()),
        ("cart", cart()),
    ):
        module(name, parts, x)
        x += 6.0


ASSETS = {"street_kit": ("tracks", build_kit)}
