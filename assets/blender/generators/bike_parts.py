"""Bike parts shared by every bike builder. Blender frame: +Z up, bike faces +Y, axles along X."""
import math

from mathutils import Vector

from srlib import shapes
from srlib.scene import join, make_lods, mesh_object, transform_bm


def tyre(radius, width, height, rim_radius, segments=48, squareness=0.55):
    """Closed tyre cross-section revolved around X. height = sidewall height (radius - rim)."""
    rc = radius - height / 2
    prof = []
    steps = 14
    for i in range(steps + 1):
        th = math.radians(-115 + 230 * i / steps)
        c, s = math.cos(th), math.sin(th)
        radial = rc + (height / 2) * math.copysign(abs(c) ** squareness, c)
        axial = (width / 2) * math.copysign(abs(s) ** 0.8, s)
        prof.append((max(radial, rim_radius + 0.004), axial))
    prof.append((rim_radius + 0.002, width * 0.33))
    prof.append((rim_radius + 0.002, -width * 0.33))
    prof = list(reversed(prof))
    return shapes.revolve(prof, segments, "X", closed_profile=True)


def rim(rim_radius, width, segments=48):
    """Rim channel: outer lips, drop centre, inner face."""
    w = width / 2
    prof = [
        (rim_radius + 0.008, -w), (rim_radius + 0.002, -w * 0.9), (rim_radius - 0.012, -w * 0.45),
        (rim_radius - 0.014, w * 0.45), (rim_radius + 0.002, w * 0.9), (rim_radius + 0.008, w),
        (rim_radius - 0.012, w * 0.85), (rim_radius - 0.022, w * 0.3), (rim_radius - 0.022, -w * 0.3),
        (rim_radius - 0.012, -w * 0.85),
    ]
    return shapes.revolve(prof, segments, "X", closed_profile=True)


def hub(radius, width, segments=20):
    prof = [(0.012, -width / 2), (radius * 0.7, -width / 2), (radius, -width * 0.35), (radius * 0.8, 0),
            (radius, width * 0.35), (radius * 0.7, width / 2), (0.012, width / 2)]
    return shapes.revolve(prof, segments, "X", cap=True)


def wire_spokes(rim_radius, hub_radius, hub_width, count=36):
    bm = None
    for i in range(count):
        side = 1 if i % 2 else -1
        a0 = 2 * math.pi * i / count
        a1 = a0 + side * 0.55  # tangential lacing
        p0 = Vector((side * hub_width * 0.45, hub_radius * math.cos(a0), hub_radius * math.sin(a0)))
        p1 = Vector((side * 0.006, (rim_radius - 0.02) * math.cos(a1), (rim_radius - 0.02) * math.sin(a1)))
        spoke = shapes.tube([p0, p1], 0.0022, segments=4, smooth=1, caps=False)
        bm = spoke if bm is None else shapes.merge(bm, spoke)
    return bm


def alloy_spokes(rim_radius, hub_radius, count=5, split=True, thickness=0.022):
    bm = None
    for i in range(count):
        base = 2 * math.pi * i / count
        for off in ((-0.09, 0.09) if split else (0.0,)):
            a = base + off
            r0, r1 = hub_radius * 0.9, rim_radius - 0.018
            w0, w1 = 0.03, 0.014
            d = Vector((0, math.cos(a), math.sin(a)))
            t = Vector((0, -math.sin(a), math.cos(a)))
            pts = [d * r0 - t * w0 / 2, d * r1 - t * w1 / 2 + t * off * 0.3, d * r1 + t * w1 / 2 + t * off * 0.3, d * r0 + t * w0 / 2]
            spoke = shapes.extrude_profile([(p.y, p.z) for p in pts], thickness, "X")
            bm = spoke if bm is None else shapes.merge(bm, spoke)
    return bm


def disc(outer, inner, thickness=0.005, segments=40, x=0.0):
    prof = [(inner, -thickness / 2), (outer, -thickness / 2), (outer, thickness / 2), (inner, thickness / 2)]
    return shapes.revolve(prof, segments, "X", closed_profile=True, location=(x, 0, 0))


def wheel(parent, base, m, radius, tyre_width, tyre_height, spokes="wire", discs=(), drum=False, segments=48, extra=()):
    """Wheel assembly centred on its parent node (the axle). Returns the LOD objects."""
    rim_r = radius - tyre_height
    parts = [
        mesh_object(f"{base}_tyre", tyre(radius, tyre_width, tyre_height, rim_r, segments), m["rubber"], parent, 35),
        mesh_object(f"{base}_rim", rim(rim_r, tyre_width * 0.75, segments), m["alloy"] if spokes != "wire" else m["chrome"], parent, 40),
        mesh_object(f"{base}_hub", hub(0.055 if drum else 0.04, 0.11 if drum else 0.07), m["alloy"], parent, 40),
    ]
    if spokes == "wire":
        parts.append(mesh_object(f"{base}_spokes", wire_spokes(rim_r, 0.04, 0.07), m["chrome"], parent))
    else:
        parts.append(mesh_object(f"{base}_spokes", alloy_spokes(rim_r, 0.05, split=(spokes == "split")), m["alloy"], parent, 30))
    for i, (x, outer) in enumerate(discs):
        parts.append(mesh_object(f"{base}_disc{i}", disc(outer, outer * 0.62, x=x), m["disc"], parent, 30))
        carrier = shapes.cylinder(outer * 0.6, 0.012, 20, "X", location=(x - math.copysign(0.004, x), 0, 0))
        parts.append(mesh_object(f"{base}_carrier{i}", carrier, m["alloy"], parent, 30))
    for name, bm, mat in extra:
        parts.append(mesh_object(f"{base}_{name}", bm, mat, parent, 30))
    return make_lods(join(parts, f"{base}_lod0", parent), base, parent=parent)


def caliper(location, size=(0.04, 0.07, 0.09), rotation=(0, 0, 0)):
    return shapes.cube(size, location, bevel=0.008, segments=2, rotation=rotation)


def handlebar(width, rise, sweep, grip_len=0.12):
    """Tubular bar centred at the origin, grips at +-width/2."""
    w = width / 2
    pts = [(-w, -sweep, rise), (-w * 0.62, -sweep * 0.4, rise * 0.9), (-w * 0.25, 0, 0.02), (0, 0, 0),
           (w * 0.25, 0, 0.02), (w * 0.62, -sweep * 0.4, rise * 0.9), (w, -sweep, rise)]
    return shapes.tube(pts, 0.011, segments=8, smooth=3)


def grips(width, rise, sweep, length=0.12):
    w = width / 2
    out = None
    for sx in (-1, 1):
        g = shapes.cylinder(0.017, length, 12, "X", location=(sx * (w - length / 2 + 0.01), -sweep, rise))
        out = g if out is None else shapes.merge(out, g)
    return out


def mirror_pair(width, height, stalk=0.25):
    out = None
    for sx in (-1, 1):
        x = sx * width / 2
        stem = shapes.tube([(x, 0, 0), (x * 1.05, 0.02, stalk * 0.6), (x * 1.18, 0.0, stalk)], 0.006, segments=6, smooth=3)
        head = shapes.sphere(0.06, 12, 6, location=(x * 1.2, 0.0, stalk + 0.02), scale=(1.1, 0.35, 0.65))
        part = shapes.merge(stem, head)
        out = part if out is None else shapes.merge(out, part)
    return out


def lever_pair(width, rise, sweep):
    out = None
    w = width / 2
    for sx in (-1, 1):
        x0 = sx * (w - 0.14)
        lv = shapes.tube([(x0, -sweep + 0.03, rise + 0.01), (x0 + sx * 0.08, -sweep + 0.075, rise - 0.005), (x0 + sx * 0.15, -sweep + 0.07, rise - 0.01)],
                         0.005, segments=5, smooth=2)
        perch = shapes.cube((0.04, 0.035, 0.03), (x0, -sweep + 0.01, rise + 0.01), bevel=0.006)
        part = shapes.merge(lv, perch)
        out = part if out is None else shapes.merge(out, part)
    return out


def headlamp_round(radius, depth):
    shell = shapes.revolve([(0.0, -depth), (radius * 0.7, -depth * 0.9), (radius, -depth * 0.3), (radius * 1.02, 0.0)],
                           24, "Y", cap=False)
    lens = shapes.revolve([(radius * 0.98, 0.0), (radius * 0.6, 0.012), (0.0, 0.016)], 24, "Y")
    return shell, lens


def rake_point(axle, rake, length):
    """Point `length` up the steering axis from the front axle (axle is (y, z))."""
    return (axle[0] - length * math.sin(rake), axle[1] + length * math.cos(rake))


def fork_frame(rake):
    """Rotation (x, y, z) that tilts a node's +Z along a steering axis raked back by `rake`."""
    return (rake, 0.0, 0.0)


def oriented(bm, location, rotation):
    return transform_bm(bm, location, rotation)
