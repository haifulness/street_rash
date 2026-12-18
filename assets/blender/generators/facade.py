"""Old-quarter street kit: shophouse façade modules, sidewalk, road, utility pole, cables, tree and small props.

Modules are 4 m wide, face +Y (towards the street) and have their origin at the bottom centre of the
façade line. Stack shop + floor(s) + roof to make a tube house. Textures use world-scale box UVs.
"""
import math
import random

import bmesh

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
    # Balusters: 3-sided bars every 0.24 m read as round at street distance.
    for i in range(14):
        x = -1.56 + i * 0.24
        rail.append(shapes.tube([(x, 0.85, 0.08), (x, 0.85, 1.0)], 0.009, 3, 1, caps=False))
    parts.append(mesh_object("railing", shapes.merge(*rail), m["iron"], None))
    pot = materials.pbr("M_pot", (0.45, 0.15, 0.06), roughness=0.8)
    leaf = materials.pbr("M_leaf", (0.04, 0.12, 0.03), roughness=0.7)
    for x in (-1.2, 1.1):
        parts.append(mesh_object("pot", shapes.cylinder(0.14, 0.25, 8, "Z", location=(x, 0.6, 0.125), radius2=0.18), pot, None))
        parts.append(mesh_object("plant", shapes.sphere(0.25, 8, 5, location=(x, 0.6, 0.45), scale=(1, 1, 1.2)), leaf, None, 60))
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
            for i in range(6):
                zz = z + 0.1 + i * (h - 0.2) / 5
                if open_:
                    slats.append(shapes.cube((w / 2, 0.012, 0.18), (hinge_x + sx * w / 4, 0.03, zz), rotation=(0.6, 0, 0)))
                else:
                    slats.append(shapes.cube((w / 2, 0.012, 0.18), (x + sx * w / 4, -0.02, zz), rotation=(0.6, 0, 0)))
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
    parts.append(mesh_object("tank", shapes.cylinder(0.5, 1.4, 12, "X", location=(0.6, -1.4, 1.35), bevel=0.04), m["steel"], None, 40))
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


# ---- street furniture. Convention: origin at the foot on the kerb; faces travel coming towards it (-Y);
# +X is away from the road, so anything reaching over the street goes along -X.

def text_mesh(body, size, location, mat, align="CENTER", extrude=0.004):
    """Flat lettering as a mesh, upright in the XZ plane, reading along +X and facing -Y."""
    import bpy
    curve = bpy.data.curves.new("txt", "FONT")
    curve.body = body
    curve.size = size
    curve.align_x = align
    curve.align_y = "CENTER"
    curve.extrude = extrude
    obj = bpy.data.objects.new("txt", curve)
    bpy.context.scene.collection.objects.link(obj)
    obj.rotation_euler = (math.pi / 2, 0, 0)
    obj.location = location
    bpy.context.view_layer.update()
    me = bpy.data.meshes.new_from_object(obj.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    me.transform(obj.matrix_world)
    bpy.data.objects.remove(obj)
    bpy.data.curves.remove(curve)
    out = bpy.data.objects.new("text", me)
    bpy.context.scene.collection.objects.link(out)
    me.materials.append(mat)
    return out


def _sign_mats():
    return {
        "white": materials.pbr("M_sign_white", (0.85, 0.85, 0.83), roughness=0.35),
        "red": materials.pbr("M_sign_red", (0.7, 0.03, 0.03), roughness=0.35),
        "blue": materials.pbr("M_sign_blue", (0.02, 0.12, 0.5), roughness=0.35),
        "yellow": materials.pbr("M_sign_yellow", (0.85, 0.6, 0.02), roughness=0.35),
        "black": materials.pbr("M_sign_black", (0.01, 0.01, 0.01), roughness=0.5),
        "post": materials.pbr("M_sign_post", (0.45, 0.46, 0.47), metallic=1.0, roughness=0.4),
    }


def _disc(r, z, y, mat, name="plate", depth=0.012):
    return mesh_object(name, shapes.cylinder(r, depth, 28, "Y", location=(0, y, z)), mat, None, 30)


def road_sign(kind, seed=1):
    """A road sign on a grey post: speed limit, no entry, give way, no parking or no horn."""
    m = _sign_mats()
    z = 2.45
    parts = [mesh_object("post", shapes.cylinder(0.035, z + 0.2, 10, "Z", location=(0, 0.05, (z + 0.2) / 2)), m["post"], None, 40)]
    if kind == "speed":
        parts += [_disc(0.33, z, 0, m["red"]), _disc(0.26, z, -0.004, m["white"], "face"),
                  text_mesh(str(random.Random(seed).choice((30, 40, 50))), 0.26, (0, -0.012, z - 0.01), m["black"])]
    elif kind == "no_entry":
        parts += [_disc(0.33, z, 0, m["red"]),
                  mesh_object("bar", shapes.cube((0.42, 0.01, 0.1), (0, -0.009, z)), m["white"], None)]
    elif kind == "no_parking":
        parts += [_disc(0.33, z, 0, m["red"]), _disc(0.26, z, -0.004, m["blue"], "face"),
                  mesh_object("slash", shapes.cube((0.5, 0.01, 0.06), (0, -0.012, z), rotation=(0, math.radians(45), 0)), m["red"], None)]
    elif kind == "give_way":
        tri = shapes.extrude_profile([(0.0, 0.40), (-0.36, -0.22), (0.36, -0.22)], 0.012, axis="Y")
        inner = shapes.extrude_profile([(0.0, 0.26), (-0.23, -0.14), (0.23, -0.14)], 0.012, axis="Y")
        o1 = mesh_object("tri", tri, m["red"], None); o1.location = (0, 0, z)
        o2 = mesh_object("tri_in", inner, m["yellow"], None); o2.location = (0, -0.005, z)
        parts += [o1, o2]
    else:  # no horn: a crossed-out horn
        parts += [_disc(0.33, z, 0, m["red"]), _disc(0.26, z, -0.004, m["white"], "face"),
                  mesh_object("horn", shapes.cylinder(0.08, 0.2, 12, "X", location=(0, -0.012, z), radius2=0.03), m["black"], None),
                  mesh_object("slash", shapes.cube((0.5, 0.01, 0.06), (0, -0.016, z), rotation=(0, math.radians(45), 0)), m["red"], None)]
    return parts


STREET_NAMES = ["HÀNG BẠC", "HÀNG ĐÀO", "TẠ HIỆN", "MÃ MÂY", "HÀNG BUỒM", "LƯƠNG VĂN CAN", "HÀNG GAI", "ĐINH LIỆT"]


def street_name_sign(seed=1):
    """Blue street-name plate on a post, the name in white capitals."""
    m = _sign_mats()
    name = STREET_NAMES[seed % len(STREET_NAMES)]
    z = 2.7
    parts = [mesh_object("post", shapes.cylinder(0.035, z + 0.1, 10, "Z", location=(0, 0.06, (z + 0.1) / 2)), m["post"], None, 40),
             mesh_object("plate", shapes.cube((1.3, 0.02, 0.32), (0, 0, z), bevel=0.01), m["blue"], None),
             mesh_object("rim", shapes.cube((1.34, 0.018, 0.36), (0, 0.006, z), bevel=0.01), m["white"], None),
             text_mesh(name, 0.15, (0, -0.012, z - 0.005), m["white"])]
    # readable both ways: the same plate on the back
    back = text_mesh(name, 0.15, (0, 0, 0), m["white"])
    back.rotation_euler = (0, 0, math.pi)
    back.location = (0, 0.012 + 0.0, z - 0.005)
    parts.append(back)
    return parts


def traffic_light(m, reach=5.0):
    """Signal mast on the kerb: an upright with a gantry arm over the near lanes carrying a signal head,
    another head on the upright, and a countdown box. Red lit."""
    steel = materials.pbr("M_signal_pole", (0.62, 0.63, 0.6), metallic=1.0, roughness=0.35)
    housing = materials.pbr("M_signal_housing", (0.02, 0.02, 0.02), roughness=0.5)
    red = materials.pbr("M_signal_red", (0.9, 0.02, 0.01), emission=(1.0, 0.05, 0.02), emission_strength=12.0)
    amber = materials.pbr("M_signal_amber_off", (0.25, 0.15, 0.0), roughness=0.2)
    green = materials.pbr("M_signal_green_off", (0.0, 0.18, 0.06), roughness=0.2)
    digits = materials.pbr("M_signal_digits", (0.9, 0.05, 0.02), emission=(1.0, 0.1, 0.02), emission_strength=8.0)
    h = 5.6
    parts = [mesh_object("upright", shapes.cylinder(0.11, h, 14, "Z", location=(0, 0, h / 2), radius2=0.08), steel, None, 40),
             mesh_object("arm", shapes.cylinder(0.06, reach, 10, "X", location=(-reach / 2, 0, h - 0.3), radius2=0.045), steel, None, 40),
             mesh_object("base", shapes.cylinder(0.2, 0.3, 14, "Z", location=(0, 0, 0.15)), steel, None, 40)]

    def head(x, z):
        out = [mesh_object("head", shapes.cube((0.32, 0.26, 0.92), (x, 0, z), bevel=0.03), housing, None)]
        for k, (mat, dz) in enumerate(((red, 0.28), (amber, 0.0), (green, -0.28))):
            out.append(mesh_object("lamp", shapes.cylinder(0.1, 0.03, 16, "Y", location=(x, -0.135, z + dz)), mat, None, 30))
            out.append(mesh_object("visor", shapes.cylinder(0.125, 0.12, 16, "Y", location=(x, -0.2, z + dz + 0.02), caps=False), housing, None, 30))
        return out

    parts += head(-reach + 0.3, h - 0.85)
    parts += head(0.0, 3.0)[:1] + head(0.0, 3.0)[1:]
    parts.append(mesh_object("countdown", shapes.cube((0.42, 0.2, 0.3), (0, 0, 3.75), bevel=0.02), housing, None))
    parts.append(text_mesh("27", 0.2, (0, -0.105, 3.75), digits))
    return parts


def street_lamp(m):
    """A tall street lamp: tapered pole, curved arm reaching over the road, a lit head."""
    steel = materials.pbr("M_lamp_pole", (0.3, 0.32, 0.33), metallic=0.8, roughness=0.4)
    glow = materials.pbr("M_lamp_glow", (1.0, 0.85, 0.6), emission=(1.0, 0.78, 0.45), emission_strength=6.0)
    parts = [mesh_object("pole", shapes.cylinder(0.09, 7.5, 12, "Z", location=(0, 0, 3.75), radius2=0.05), steel, None, 40),
             mesh_object("arm", shapes.tube([(0, 0, 7.3), (-0.3, 0, 7.9), (-1.2, 0, 8.05), (-1.8, 0, 7.95)], 0.04, 8, 4), steel, None, 40),
             mesh_object("head", shapes.cube((0.6, 0.26, 0.1), (-1.85, 0, 7.88), bevel=0.03), steel, None),
             mesh_object("glow", shapes.cube((0.5, 0.2, 0.02), (-1.85, 0, 7.82)), glow, None)]
    return parts


def bin_green():
    """The green wheeled street bin, lid shut."""
    green = materials.pbr("M_bin_green", (0.05, 0.3, 0.08), roughness=0.55)
    rubber = materials.pbr("M_rubber_cart", (0.02, 0.02, 0.02), roughness=0.9)
    parts = [mesh_object("body", shapes.cube((0.58, 0.7, 0.95), (0, 0, 0.55), bevel=0.04), green, None, 30),
             mesh_object("lid", shapes.cube((0.62, 0.76, 0.06), (0, 0, 1.05), bevel=0.02), green, None, 30)]
    for sx in (-1, 1):
        parts.append(mesh_object("wheel", shapes.cylinder(0.1, 0.05, 12, "X", location=(sx * 0.3, 0.3, 0.1)), rubber, None, 40))
    return parts


def shrine():
    """A street-side altar for the land god: a small red shrine on a post, incense pot, fruit and two candles."""
    red = materials.pbr("M_shrine_red", (0.5, 0.02, 0.02), roughness=0.4, coat=0.5)
    gold = materials.pbr("M_shrine_gold", (0.8, 0.55, 0.1), metallic=1.0, roughness=0.3)
    wood = materials.pbr("M_wood_dark", (0.12, 0.06, 0.03), roughness=0.6)
    candle = materials.pbr("M_shrine_candle", (1.0, 0.4, 0.1), emission=(1.0, 0.35, 0.05), emission_strength=5.0)
    fruit = materials.pbr("M_produce_0", (0.55, 0.06, 0.03), roughness=0.55)
    parts = [mesh_object("post", shapes.cube((0.12, 0.12, 0.9), (0, 0, 0.45)), wood, None),
             mesh_object("box", shapes.cube((0.6, 0.45, 0.5), (0, 0, 1.15), bevel=0.02), red, None),
             mesh_object("roof", shapes.extrude_profile([(-0.4, 0.0), (0.4, 0.0), (0.0, 0.22)], 0.55, axis="Y"), red, None),
             mesh_object("trim", shapes.cube((0.64, 0.47, 0.04), (0, 0, 0.9)), gold, None),
             mesh_object("pot", shapes.cylinder(0.07, 0.09, 12, "Z", location=(0, -0.12, 0.96)), gold, None, 40)]
    parts[2].location = (0, 0, 1.4)
    for x in (-0.2, 0.2):
        parts.append(mesh_object("candle", shapes.cylinder(0.018, 0.1, 8, "Z", location=(x, -0.12, 0.97)), candle, None))
    parts.append(mesh_object("fruit", shapes.merge(*[shapes.sphere(0.04, 8, 5, location=(0.1 + 0.05 * k, -0.05, 0.95)) for k in range(3)]), fruit, None))
    for k in range(5):
        parts.append(mesh_object("incense", shapes.cylinder(0.003, 0.25, 4, "Z", location=(-0.02 + 0.01 * k, -0.12, 1.12)), red, None))
    return parts



# ---- the square: fountain, benches, kiosks and the landmark buildings round it. Landmarks face +Y with
# their origin at the bottom centre of the front, like the façade modules.

def fountain(radius=5.0):
    """A round stone basin with water and a two-tier fountain in the middle."""
    stone = materials.pbr("M_fountain_stone", (0.62, 0.6, 0.55), roughness=0.75)
    water = materials.pbr("M_water", (0.04, 0.12, 0.14), roughness=0.04, metallic=0.2)
    rim = shapes.revolve([(radius - 0.35, 0.0), (radius, 0.0), (radius, 0.55), (radius - 0.35, 0.55)], 48, "Z", closed_profile=True)
    parts = [mesh_object("rim", rim, stone, None, 40),
             mesh_object("water", shapes.cylinder(radius - 0.35, 0.02, 48, "Z", location=(0, 0, 0.38)), water, None),
             mesh_object("column", shapes.cylinder(0.35, 2.4, 16, "Z", location=(0, 0, 1.2), radius2=0.25), stone, None, 40),
             mesh_object("bowl", shapes.revolve([(0.2, 1.2), (1.6, 1.45), (1.7, 1.6), (1.5, 1.6), (0.2, 1.35)], 32, "Z", closed_profile=True), stone, None, 40),
             mesh_object("bowl_top", shapes.revolve([(0.15, 2.3), (0.8, 2.45), (0.85, 2.55), (0.7, 2.55), (0.15, 2.4)], 24, "Z", closed_profile=True), stone, None, 40),
             mesh_object("bowl_water", shapes.cylinder(1.5, 0.02, 32, "Z", location=(0, 0, 1.55)), water, None),
             mesh_object("finial", shapes.sphere(0.18, 12, 8, location=(0, 0, 2.75)), stone, None, 40)]
    return parts


def bench():
    """A park bench: wooden slats on cast-iron ends, 1.8 m long, seat facing -Y."""
    wood = materials.pbr("M_bench_wood", (0.3, 0.16, 0.07), roughness=0.6)
    iron = materials.pbr("M_iron_paint", (0.02, 0.025, 0.02), roughness=0.5)
    parts = []
    for k in range(4):
        parts.append(mesh_object("slat", shapes.cube((1.8, 0.09, 0.03), (0, -0.2 + k * 0.11, 0.45), bevel=0.008), wood, None))
    for k in range(3):
        parts.append(mesh_object("back", shapes.cube((1.8, 0.03, 0.08), (0, 0.2, 0.62 + k * 0.12), bevel=0.008), wood, None))
    for x in (-0.8, 0.8):
        parts.append(mesh_object("end", shapes.extrude_profile([(-0.25, 0.0), (-0.2, 0.0), (-0.05, 0.42), (0.2, 0.42), (0.24, 0.9),
                                                               (0.2, 0.9), (0.16, 0.46), (0.22, 0.0), (0.27, 0.0), (0.2, 0.47), (-0.25, 0.47)],
                                                              0.05, axis="X"), iron, None))
        parts[-1].location.x = x
    return parts


def kiosk(seed=3):
    """A small sheet-metal booth selling drinks and papers, with a striped awning (M_tint_* for paint)."""
    rnd = random.Random(seed)
    paint = materials.pbr("M_tint_kiosk", (0.85, 0.85, 0.85), roughness=0.45)
    dark = materials.pbr("M_interior", (0.06, 0.05, 0.045), roughness=0.9)
    canvas = materials.pbr("M_tint_canvas", (0.85, 0.85, 0.85), roughness=0.8)
    goods = [materials.pbr(f"M_produce_{i}", c, roughness=0.55) for i, c in
             enumerate([(0.55, 0.06, 0.03), (0.75, 0.5, 0.05), (0.2, 0.42, 0.08), (0.6, 0.35, 0.05)])]
    parts = [mesh_object("body", shapes.cube((1.8, 1.4, 2.3), (0, 0, 1.15), bevel=0.02), paint, None, 30),
             mesh_object("hatch", shapes.cube((1.4, 0.04, 0.9), (0, -0.7, 1.45)), dark, None),
             mesh_object("counter", shapes.cube((1.6, 0.35, 0.05), (0, -0.85, 1.0)), paint, None),
             mesh_object("roof", shapes.cube((2.0, 1.6, 0.08), (0, 0, 2.34)), paint, None)]
    parts.append(mesh_object("awning", shapes.extrude_profile([(-0.7, 2.2), (-1.4, 1.85), (-1.4, 1.8), (-0.7, 2.15)], 1.9, axis="X"), canvas, None))
    for k in range(6):
        parts.append(mesh_object("goods", shapes.cube((0.18, 0.12, 0.25), (-0.6 + k * 0.24, -0.88, 1.15)), goods[rnd.randrange(4)], None))
    return parts


def facing_street(text):
    """Turn lettering made facing -Y (text_mesh) round to face +Y, the street side of a landmark. Make it at
    the mirrored spot (-x, -y): the turn is about the origin."""
    text.rotation_euler = (0, 0, math.pi)
    return text


def _tile_roof(width, depth, z, overhang, rise, mat, curl=0.35):
    """A hipped roof of curved tiles: a loft from a wide low eave ring to a short ridge, the corners turned up."""
    w, d = width / 2 + overhang, depth / 2 + overhang
    sections = []
    for k, t in enumerate((0.0, 0.25, 0.55, 1.0)):
        ww, dd = w * (1 - 0.55 * t), d * (1 - 0.85 * t)
        lift = curl * (1 - t) ** 2
        zz = z + rise * (t ** 0.8)
        ring = [(-ww, -dd, zz + lift), (ww, -dd, zz + lift), (ww, dd, zz + lift), (-ww, dd, zz + lift)]
        sections.append(ring)
    bm = bmesh.new()
    rings = [[bm.verts.new(p) for p in r] for r in sections]
    for a, b in zip(rings, rings[1:]):
        for i in range(4):
            j = (i + 1) % 4
            bm.faces.new((a[i], a[j], b[j], b[i]))
    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return mesh_object("roof", bm, mat, None, 30)


def pagoda_gate():
    """A tam quan: a three-arched gate of plaster piers under two tiers of curved tile roofs, 14 m wide."""
    plaster = materials.textured("M_plaster_cream", "plaster_beige", tint=PLASTER_TINTS["cream"])
    tiles = materials.pbr("M_roof_tiles", (0.32, 0.1, 0.05), roughness=0.75)
    wood = materials.pbr("M_temple_red", (0.45, 0.04, 0.02), roughness=0.5, coat=0.4)
    gold = materials.pbr("M_shrine_gold", (0.8, 0.55, 0.1), metallic=1.0, roughness=0.3)
    parts = []
    for x, w in ((-6.0, 2.0), (-2.6, 1.2), (2.6, 1.2), (6.0, 2.0)):
        parts.append(block("pier", (w, 3.0, 5.2), (x, -1.5, 2.6), plaster))
    parts.append(block("lintel", (14.0, 3.0, 1.2), (0, -1.5, 5.8), plaster))
    parts.append(block("upper", (6.4, 2.6, 2.4), (0, -1.5, 8.0), plaster))
    for x in (-4.3, 0.0, 4.3):
        w = 2.6 if x else 3.4
        parts.append(mesh_object("door", shapes.cube((w, 0.1, 3.6), (x, -1.5, 1.8)), wood, None))
    for roof in (_tile_roof(14.0, 3.0, 6.4, 0.9, 1.0, tiles), _tile_roof(6.4, 2.6, 9.2, 0.7, 1.1, tiles)):
        roof.location.y = -1.5
        parts.append(roof)
    parts.append(mesh_object("plaque", shapes.cube((2.6, 0.08, 0.7), (0, 0.04, 7.9), bevel=0.02), wood, None))
    parts.append(facing_street(text_mesh("PHÚC LỘC", 0.32, (0, -0.09, 7.9), gold)))
    for x in (-6.9, 6.9):
        parts.append(mesh_object("orb", shapes.sphere(0.35, 14, 8, location=(x, -1.5, 7.7)), gold, None, 40))
    return parts


def post_office():
    """A colonial post office: ochre façade with pilasters, tall arched windows, a clock and a name band; 26 m wide."""
    m = mats("ochre")
    trim = materials.pbr("M_trim_white", (0.85, 0.83, 0.78), roughness=0.6)
    glass = m["glass"]
    dark = m["dark"]
    roof = materials.pbr("M_roof_tiles", (0.32, 0.1, 0.05), roughness=0.75)
    W, D, H = 26.0, 14.0, 12.0
    parts = [block("body", (W, D, H), (0, -D / 2, H / 2), m["plaster"]),
             block("plinth", (W + 0.4, 0.4, 1.0), (0, 0.0, 0.5), trim, 1.5),
             block("cornice", (W + 0.6, 0.8, 0.5), (0, -0.2, H), trim, 1.5),
             block("pediment", (10.0, 0.6, 2.6), (0, -0.1, H + 1.3), m["plaster"]),
             mesh_object("roof", shapes.extrude_profile([(-D / 2 - 0.5, H), (D / 2 + 0.5, H), (0.0, H + 3.0)], W, axis="X"), roof, None)]
    parts[-1].location.y = -D / 2
    for k in range(9):
        x = -W / 2 + 1.5 + k * (W - 3) / 8
        parts.append(block("pilaster", (0.6, 0.35, H - 1.0), (x, 0.15, H / 2), trim, 1.5))
    for k in range(8):
        x = -W / 2 + 1.5 + (k + 0.5) * (W - 3) / 8
        for z, h in ((1.6, 3.6), (6.6, 3.2)):
            parts.append(mesh_object("win", shapes.cube((1.5, 0.08, h), (x, 0.02, z + h / 2)), glass, None))
            parts.append(mesh_object("arch", shapes.cylinder(0.75, 0.08, 16, "Y", location=(x, 0.02, z + h)), glass, None))
    parts.append(mesh_object("door", shapes.cube((3.2, 0.1, 4.0), (0, 0.04, 2.0)), dark, None))
    parts.append(mesh_object("clock", shapes.cylinder(0.9, 0.12, 32, "Y", location=(0, 0.1, H + 1.4)), trim, None, 30))
    for k in range(2):
        a = math.radians(60 + k * 150)
        parts.append(mesh_object("hand", shapes.cube((0.06, 0.02, 0.7 - 0.25 * k), (0.3 * math.sin(a), 0.17, H + 1.4 + 0.3 * math.cos(a)),
                                                    rotation=(0, a, 0)), dark, None))
    parts.append(facing_street(text_mesh("BƯU ĐIỆN PHỐ CỔ", 0.62, (0, -0.2, H - 0.9), dark)))
    return parts


def market_hall():
    """A market hall: a long low hall under a big hipped tile roof, three arched entrances and a name board; 30 m wide."""
    m = mats("cream")
    roof = materials.pbr("M_roof_tiles", (0.32, 0.1, 0.05), roughness=0.75)
    dark = m["dark"]
    red = materials.pbr("M_sign_red", (0.7, 0.03, 0.03), roughness=0.35)
    gold = materials.pbr("M_shrine_gold", (0.8, 0.55, 0.1), metallic=1.0, roughness=0.3)
    W, D, H = 30.0, 16.0, 6.5
    parts = [block("body", (W, D, H), (0, -D / 2, H / 2), m["plaster"]),
             _tile_roof(W, D, H, 1.2, 4.5, roof, curl=0.25)]
    parts[-1].location.y = -D / 2
    for x in (-9.0, 0.0, 9.0):
        w = 5.0 if x == 0 else 3.6
        parts.append(mesh_object("door", shapes.cube((w, 0.1, 3.4), (x, 0.03, 1.7)), dark, None))
        parts.append(mesh_object("arch", shapes.cylinder(w / 2, 0.1, 20, "Y", location=(x, 0.03, 3.4)), dark, None))
    parts.append(mesh_object("board", shapes.cube((9.0, 0.12, 1.2), (0, 0.1, H - 0.4), bevel=0.03), red, None))
    parts.append(facing_street(text_mesh("CHỢ PHỐ CỔ", 0.75, (0, -0.17, H - 0.42), gold)))
    return parts


PIER_H = 5.0  # bridge piers are built this tall and scaled to fit under the deck


def bridge_pier():
    """A round concrete bridge pier with a flared head and a band of street graffiti near the foot."""
    concrete = materials.textured("M_retaining_wall", "sidewalk_concrete", tint=(0.78, 0.77, 0.74))
    paint = [materials.pbr(f"M_graffiti_{i}", c, roughness=0.6)
             for i, c in enumerate([(0.75, 0.08, 0.35), (0.05, 0.4, 0.7), (0.9, 0.6, 0.05)])]
    parts = [mesh_object("shaft", shapes.cylinder(0.7, PIER_H - 0.6, 16, "Z", location=(0, 0, (PIER_H - 0.6) / 2)), concrete, None),
             mesh_object("head", shapes.cylinder(0.7, 0.6, 16, "Z", location=(0, 0, PIER_H - 0.3), radius2=1.1), concrete, None)]
    for k, mat in enumerate(paint):
        z0 = 0.4 + k * 0.45
        parts.append(mesh_object("tag", shapes.cylinder(0.712, 0.35, 16, "Z", location=(0, 0, z0)), mat, None))
    return parts


def bollard():
    """A concrete bollard with a reflective band."""
    concrete = materials.pbr("M_bollard", (0.6, 0.6, 0.58), roughness=0.8)
    band = materials.pbr("M_sign_white", (0.85, 0.85, 0.83), roughness=0.35)
    return [mesh_object("post", shapes.cylinder(0.12, 0.85, 14, "Z", location=(0, 0, 0.425), radius2=0.1, bevel=0.02), concrete, None, 40),
            mesh_object("band", shapes.cylinder(0.113, 0.08, 14, "Z", location=(0, 0, 0.7)), band, None, 40)]


# ---- alleys (ngõ): pot plants, laundry, hanging signs

def potted_plant(seed=2):
    rnd = random.Random(seed)
    clay = materials.pbr("M_terracotta", (0.5, 0.18, 0.08), roughness=0.8)
    leaf = materials.pbr("M_leaf", (0.04, 0.12, 0.03), roughness=0.7)
    h = rnd.uniform(0.35, 0.55)
    parts = [mesh_object("pot", shapes.cylinder(0.2, h, 16, "Z", location=(0, 0, h / 2), radius2=0.26), clay, None, 40)]
    for k in range(4):
        c = (rnd.uniform(-0.15, 0.15), rnd.uniform(-0.15, 0.15), h + rnd.uniform(0.2, 0.6))
        parts.append(mesh_object("leaves", shapes.sphere(rnd.uniform(0.2, 0.32), 10, 6, location=c, scale=(1, 1, 1.3)), leaf, None, 60))
    return parts


def laundry(length=4.1, seed=4):
    """A washing line across an alley along X, with clothes pegged on it (M_tint_* for their colour)."""
    rnd = random.Random(seed)
    cord = materials.pbr("M_iron_paint", (0.02, 0.025, 0.02), roughness=0.5)
    cloth = materials.pbr("M_tint_cloth", (0.85, 0.85, 0.85), roughness=0.85)
    parts = [mesh_object("line", shapes.tube([(-length / 2, 0, 0), (0, 0, -0.12), (length / 2, 0, 0)], 0.008, 4, 4), cord, None)]
    x = -length / 2 + 0.3
    while x < length / 2 - 0.5:
        w, h = rnd.uniform(0.3, 0.5), rnd.uniform(0.3, 0.55)
        sag = -0.12 * (1 - (2 * (x + w / 2) / length) ** 2)
        parts.append(mesh_object("cloth", shapes.cube((w, 0.01, h), (x + w / 2, 0, sag - h / 2)), cloth, None))
        x += w + rnd.uniform(0.08, 0.3)
    return parts


ALLEY_SIGNS = ["PHỞ", "CÀ PHÊ", "SỬA XE", "TẠP HÓA", "BÚN CHẢ", "CẮT TÓC"]


def alley_sign(seed=1):
    """A small sign board on a bracket, sticking out from a wall (+X is into the alley), readable both ways."""
    m = _sign_mats()
    board = [m["red"], m["blue"], m["yellow"]][seed % 3]
    text = ALLEY_SIGNS[seed % len(ALLEY_SIGNS)]
    ink = m["white"] if board is not m["yellow"] else m["red"]
    parts = [mesh_object("bracket", shapes.cube((0.9, 0.04, 0.04), (0.45, 0, 0.62)), m["post"], None),
             mesh_object("board", shapes.cube((0.8, 0.05, 0.5), (0.5, 0, 0.32), bevel=0.01), board, None)]
    for y, rot in ((-0.03, 0.0), (0.03, math.pi)):
        t = text_mesh(text, 0.14, (0, 0, 0), ink)
        t.rotation_euler = (0, 0, rot)
        t.location = (0.5, y, 0.31)
        parts.append(t)
    return parts


def direction_sign(left="< CHỢ", right="ĐÍCH >"):
    """A big green direction board on two posts, for the island where the road forks."""
    m = _sign_mats()
    green = materials.pbr("M_sign_green", (0.02, 0.3, 0.12), roughness=0.35)
    parts = [mesh_object("board", shapes.cube((4.0, 0.05, 0.9), (0, 0, 2.4), bevel=0.02), green, None),
             mesh_object("rim", shapes.cube((4.06, 0.04, 0.96), (0, 0.01, 2.4), bevel=0.02), m["white"], None),
             text_mesh(left, 0.2, (-1.9, -0.03, 2.4), m["white"], align="LEFT"),
             text_mesh(right, 0.2, (1.9, -0.03, 2.4), m["white"], align="RIGHT")]
    for x in (-1.6, 1.6):
        parts.append(mesh_object("post", shapes.cylinder(0.05, 2.0, 10, "Z", location=(x, 0.05, 1.0)), m["post"], None, 40))
    return parts


def sign_gantry(span, height, top="CẦU VƯỢT", bottom="ĐI THẲNG"):
    """A gantry across a road: posts `span` apart standing on the parapets, a beam `height` up and a
    big green board under it, read by riders coming from -Y."""
    m = _sign_mats()
    green = materials.pbr("M_sign_green", (0.02, 0.3, 0.12), roughness=0.35)
    board_z = height - 0.9
    parts = [mesh_object("beam", shapes.cube((span + 0.4, 0.25, 0.3), (0, 0.2, height)), m["post"], None),
             mesh_object("board", shapes.cube((6.0, 0.05, 1.5), (0, 0, board_z), bevel=0.02), green, None),
             mesh_object("rim", shapes.cube((6.08, 0.04, 1.58), (0, 0.01, board_z), bevel=0.02), m["white"], None),
             text_mesh(top, 0.42, (0, -0.03, board_z + 0.3), m["white"]),
             text_mesh(bottom, 0.3, (0, -0.03, board_z - 0.35), m["white"])]
    for x in (-span / 2, span / 2):
        parts.append(mesh_object("post", shapes.cube((0.3, 0.3, height + 0.15), (x, 0.2, (height + 0.15) / 2)), m["post"], None))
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
