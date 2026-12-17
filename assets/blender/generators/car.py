"""Compact sedan (original design, no badges). Faces +Y, origin on the ground at the body centre.

Nodes: car_<id> root; body_lod0..2; wheel_FL, wheel_FR, wheel_RL, wheel_RR (spin about X); socket_* for lights.
"""
import math

from srlib import materials, shapes
from srlib.scene import empty, join, make_lods, mesh_object, set_props
from generators import bike_parts as bp

LENGTH, WIDTH, WHEELBASE, TRACK = 4.40, 1.74, 2.60, 1.50
WHEEL_R, TYRE_W, TYRE_H = 0.315, 0.195, 0.127
ARCH_R = 0.37


def _lerp_table(table, y):
    """Piecewise-linear lookup in [(y, value)] sorted by descending y."""
    for (y0, v0), (y1, v1) in zip(table, table[1:]):
        if y0 >= y >= y1:
            t = (y0 - y) / (y0 - y1) if y0 != y1 else 0
            return v0 + (v1 - v0) * t
    return table[0][1] if y > table[0][0] else table[-1][1]


TOP = [(2.20, 0.60), (2.10, 0.74), (1.85, 0.82), (1.05, 0.94), (0.0, 0.97), (-1.55, 0.98), (-2.05, 0.95), (-2.20, 0.78)]
HALF_W = [(2.20, 0.76), (2.05, 0.85), (1.7, 0.87), (-1.8, 0.87), (-2.1, 0.84), (-2.20, 0.76)]
CABIN_TOP = [(1.02, 0.95), (0.30, 1.41), (-0.65, 1.43), (-1.40, 1.02), (-1.55, 0.96)]


def body_bottom(y):
    z = 0.26
    for wy in (WHEELBASE / 2, -WHEELBASE / 2):
        d = abs(y - wy)
        if d < ARCH_R:
            z = max(z, WHEEL_R + math.sqrt(ARCH_R ** 2 - d * d))
    return z


def lower_body():
    sections = []
    n = 60
    for i in range(n + 1):
        y = LENGTH / 2 - LENGTH * i / n
        top, bot = _lerp_table(TOP, y), body_bottom(y)
        w = 2 * _lerp_table(HALF_W, y)
        sections.append((y, shapes.superellipse(w, top - bot, 5.0, 24, (0, (top + bot) / 2))))
    return shapes.loft(list(reversed(sections)))


def cabin(scale_top=0.72, inset=0.0):
    sections = []
    n = 24
    y0, y1 = CABIN_TOP[0][0], CABIN_TOP[-1][0]
    for i in range(n + 1):
        y = y0 + (y1 - y0) * i / n
        top = _lerp_table(CABIN_TOP, y) - inset
        bot = 0.90
        base_w = 2 * (_lerp_table(HALF_W, y) - 0.06 - inset)
        pts = []
        for x, z in shapes.superellipse(base_w, top - bot, 3.0, 20, (0, (top + bot) / 2)):
            t = max(0.0, (z - bot) / max(top - bot, 1e-3))
            pts.append((x * (1 - (1 - scale_top) * t), z))
        sections.append((y, pts))
    return shapes.loft(list(reversed(sections)))


def build_car(car_id="sedan"):
    m = materials.library()
    m["paint"] = materials.paint((0.55, 0.56, 0.58))
    glass = materials.pbr("M_car_glass", (0.02, 0.025, 0.03), roughness=0.03, metallic=0.2)
    root = empty(f"car_{car_id}", size=0.5)
    set_props(root, asset_type="car", car_id=car_id, lod_distances=[0, 25, 70], wheelbase=WHEELBASE, wheel_radius=WHEEL_R)

    cab = mesh_object("cabin", cabin(), glass, None, 50)
    cab.data.materials.append(m["paint"])
    for poly in cab.data.polygons:
        c = poly.center
        roof_line = _lerp_table(CABIN_TOP, c.y) - 0.07
        b_pillar = abs(c.y + 0.25) < 0.07
        sill = c.z < 1.0
        if c.z > roof_line or b_pillar or sill:
            poly.material_index = 1
    parts = [mesh_object("lower", lower_body(), m["paint"], None, 50), cab]
    for sx in (-1, 1):
        parts.append(mesh_object("mirror", shapes.cube((0.16, 0.08, 0.10), (sx * 0.92, 0.95, 1.0), bevel=0.02), m["paint"], None, 40))
        parts.append(mesh_object("headlight", shapes.cube((0.36, 0.06, 0.10), (sx * 0.58, 2.17, 0.74), bevel=0.02, rotation=(0, 0, sx * 0.15)), m["lamp"], None, 40))
        parts.append(mesh_object("taillight", shapes.cube((0.34, 0.05, 0.10), (sx * 0.58, -2.19, 0.86), bevel=0.02, rotation=(0, 0, -sx * 0.1)), m["tail_lamp"], None, 40))
        parts.append(mesh_object("sill", shapes.cube((0.05, 1.8, 0.08), (sx * 0.85, 0.0, 0.30), bevel=0.02), m["plastic_black"], None, 40))
    parts.append(mesh_object("grille", shapes.cube((0.8, 0.05, 0.16), (0, 2.19, 0.58), bevel=0.02), m["plastic_black"], None, 40))
    parts.append(mesh_object("bumper_f", shapes.cube((1.6, 0.10, 0.14), (0, 2.18, 0.38), bevel=0.04), m["plastic_black"], None, 40))
    parts.append(mesh_object("bumper_r", shapes.cube((1.6, 0.10, 0.14), (0, -2.19, 0.44), bevel=0.04), m["plastic_black"], None, 40))
    plate = materials.pbr("M_plate", (0.85, 0.85, 0.8), roughness=0.4)
    parts.append(mesh_object("plate_f", shapes.cube((0.52, 0.01, 0.11), (0, 2.24, 0.50)), plate, None))
    parts.append(mesh_object("plate_r", shapes.cube((0.52, 0.01, 0.11), (0, -2.25, 0.62)), plate, None))
    # dark wheel-well liners
    for wy in (WHEELBASE / 2, -WHEELBASE / 2):
        liner = shapes.revolve_arc([(ARCH_R - 0.01, -0.80), (ARCH_R - 0.01, -0.62)], 0, 180, 12, "X", (0, wy, WHEEL_R))
        liner2 = shapes.revolve_arc([(ARCH_R - 0.01, 0.62), (ARCH_R - 0.01, 0.80)], 0, 180, 12, "X", (0, wy, WHEEL_R))
        parts.append(mesh_object("liner", shapes.merge(liner, liner2), m["plastic_black"], None))
    make_lods(join(parts, "body_lod0", root), "body", ratios=(0.33, 0.07), parent=root)

    for name, x, y in (("FL", 1, 1), ("FR", -1, 1), ("RL", 1, -1), ("RR", -1, -1)):
        node = empty(f"wheel_{name}", (x * TRACK / 2, y * WHEELBASE / 2, WHEEL_R), root, 0.1)
        bp.wheel(node, f"wheel_{name}", m, WHEEL_R, TYRE_W, TYRE_H, spokes="alloy", segments=36)
    empty("socket_headlight_L", (0.58, 2.2, 0.74), root)
    empty("socket_headlight_R", (-0.58, 2.2, 0.74), root)
    return root


ASSETS = {"car_sedan": ("vehicles", build_car)}
