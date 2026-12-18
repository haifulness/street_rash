"""Scooter and dirt-derived bikes: Piazza 150 (big-body scooter), Trailhound 250 (dual-sport), Dirtstreet 690 (supermoto).

Builders use the shared helpers in `generators.bikes` (imported as B: B.node, B.socket, B.world,
B.finish, B.nitro_upgrades, B.root_node) and parts in `generators.bike_parts`.

Every bike follows the node layout described in `generators.bikes`. Parts are modelled in world
coordinates (Blender: +Z up, bike faces +Y, ground at z = 0) and joined into their node's frame.
Rider sockets come from the shared upright pose (generators/rider.py): relative to socket_seat the
hands sit at (+-0.29, +0.40, +0.20) and the feet at (+-0.19, +0.20, -0.50).

Designs are original blends of their class references (docs/bike-design.md §1, §4):
- Piazza 150: steel-bodied classic scooter apron and engine-side bulge, with a big-wheel scooter's
  handlebar-cover headlamp, exposed belt case and twin shocks.
- Trailhound 250: road-legal trail bike; stacked twin lamps in a short cowl, hand guards, knobbies.
- Dirtstreet 690: big-single supermoto; USD fork, wave front disc with radial caliper, angular high can.
"""
import math

import bmesh
from mathutils import Vector

from generators import bike_parts as bp
from generators import bikes as B
from srlib import materials, shapes

UPRIGHT_HAND = (0.29, 0.40, 0.20)  # (x, forward, up) from socket_seat
UPRIGHT_FOOT = (0.19, 0.20, -0.50)


# ---------------------------------------------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------------------------------------------
def _cube(size, location=(0, 0, 0), bevel=0.0, segments=1, rotation=(0, 0, 0)):
    """Box with a single-segment bevel: small parts don't need rounder edges than that."""
    return shapes.cube(size, location, bevel, segments, rotation)


def _lerp(a, b, t):
    return a + (b - a) * t


def _se(w, h, e, t, cx=0.0, cz=0.0):
    """Point at angle t on a superellipse (same parametrisation as shapes.superellipse)."""
    c, s = math.cos(t), math.sin(t)
    return (cx + (w / 2) * math.copysign(abs(c) ** (2 / e), c), cz + (h / 2) * math.copysign(abs(s) ** (2 / e), s))


def _yloft(sections, e=3.0, n=24):
    """Loft along +Y through (y, width, height, cx, cz) superellipse sections."""
    return shapes.loft([(y, shapes.superellipse(w, h, e, n, (cx, cz))) for y, w, h, cx, cz in sections])


def _vloft(slices, e=2.6, n=28):
    """Solid swept upward through horizontal slices (z, width, y_front, y_back)."""
    sections = []
    for z, w, yf, yb in slices:
        yc, d = (yf + yb) / 2, yf - yb
        sections.append((z, [(x, -(yc + dz)) for x, dz in shapes.superellipse(w, d, e, n)]))
    return shapes.transform_bm(shapes.loft(sections), (0, 0, 0), (math.pi / 2, 0, 0))


def _surface_line(sections, t, e=3.0, grow=1.01, radius=0.004, segments=6):
    """Trim strip running along a _yloft surface at superellipse angle t."""
    pts = []
    for y, w, h, cx, cz in sections:
        x, z = _se(w * grow, h * grow, e, t, cx, cz)
        pts.append((x, y, z))
    return shapes.tube(pts, radius, segments, smooth=3)


def _seam(section, t0, t1, e=3.0, grow=1.008, radius=0.0025, n=22):
    """Panel seam: an arc around one _yloft section."""
    y, w, h, cx, cz = section
    pts = []
    for i in range(n + 1):
        x, z = _se(w * grow, h * grow, e, math.radians(_lerp(t0, t1, i / n)), cx, cz)
        pts.append((x, y, z))
    return shapes.tube(pts, radius, 5, smooth=1, caps=False)


def _path(points, t):
    """Linear interpolation along a polyline of tuples, t in [0, 1]."""
    f = t * (len(points) - 1)
    i = min(int(f), len(points) - 2)
    return tuple(_lerp(a, b, f - i) for a, b in zip(points[i], points[i + 1]))


def _strip(path, widths, droop=2.5, nu=8, nv=16, thickness=0.006, x0=0.0):
    """Curved plastic blade (fenders, plate hangers): centre line path [(y, z)], widths along it."""
    def f(u, v):
        y, z = _path(path, v)
        w = _path([(w,) for w in widths], v)[0]
        x = (u - 0.5) * w
        return (x0 + x, y, z - droop * x * x)
    return shapes.sheet(f, nu, nv, thickness)


def _between(a, b, radius, segments=8):
    return shapes.tube([a, b], radius, segments, smooth=1)


def _shock(bottom, top, body_r, spring_r, spring_mat, m, coils=8, reservoir=None):
    """Coil-over shock: (parts list of (name, bm, mat))."""
    a, b = Vector(bottom), Vector(top)
    d = b - a
    rot = Vector((0, 0, 1)).rotation_difference(d.normalized()).to_euler()
    parts = [
        ("shock_body", shapes.tube([a, a + d * 0.55], body_r * 0.6, 10, 1), m["chrome"]),
        ("shock_can", shapes.tube([a + d * 0.45, b], body_r, 12, 1), m["black_metal"]),
        ("shock_eye_lo", shapes.cylinder(body_r * 1.2, 0.03, 10, "X", location=tuple(a)), m["alloy"]),
        ("shock_eye_hi", shapes.cylinder(body_r * 1.2, 0.03, 10, "X", location=tuple(b)), m["alloy"]),
        ("shock_spring", shapes.transform_bm(shapes.helix(spring_r, d.length * 0.62, coils, spring_r * 0.16, 7, 4),
                                             a + d * 0.12, rot), spring_mat),
        ("shock_seat", shapes.transform_bm(shapes.cylinder(spring_r * 1.15, 0.012, 14, "Z"), a + d * 0.76, rot), m["alloy"]),
    ]
    if reservoir is not None:
        r_at, r_off = reservoir
        c = a + d * r_at + Vector(r_off)
        parts.append(("reservoir", shapes.transform_bm(shapes.cylinder(body_r * 0.95, d.length * 0.35, 12, "Z"), c, rot), m["alloy"]))
    return parts


def _knobs(radius, width, count=40, height=0.014):
    """Knobby tread blocks around X: centre block and shoulder pairs alternating."""
    bm = None
    for i in range(count):
        a = 2 * math.pi * i / count
        if i % 2 == 0:
            items = [(0.0, (width * 0.42, 0.034, height), 0.0)]
        else:
            items = [(sx * width * 0.37, (width * 0.24, 0.03, height * 0.9), 0.006) for sx in (-1, 1)]
        for x, size, drop in items:
            r = radius - size[2] / 2 - drop
            k = _cube(size, (x, -r * math.sin(a), r * math.cos(a)), rotation=(a, 0, 0))
            bm = k if bm is None else shapes.merge(bm, k)
    return bm


def _wave_disc(outer, inner, thickness, petals, x, segments=48):
    """Petal brake disc around X (wavy outer edge)."""
    bm = bmesh.new()
    rings = []
    for side in (-1, 1):
        ro_ring, ri_ring = [], []
        for i in range(segments):
            t = 2 * math.pi * i / segments
            ro = outer * (1 - 0.05 * (0.5 + 0.5 * math.cos(petals * t)))
            ro_ring.append(bm.verts.new((x + side * thickness / 2, ro * math.cos(t), ro * math.sin(t))))
            ri_ring.append(bm.verts.new((x + side * thickness / 2, inner * math.cos(t), inner * math.sin(t))))
        rings.append((ro_ring, ri_ring))
    (oa, ia), (ob, ib) = rings
    for i in range(segments):
        j = (i + 1) % segments
        bm.faces.new((oa[i], oa[j], ia[j], ia[i]))
        bm.faces.new((ob[i], ib[i], ib[j], ob[j]))
        bm.faces.new((oa[i], ob[i], ob[j], oa[j]))
        bm.faces.new((ia[i], ia[j], ib[j], ib[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def _disc_bolts(radius, x, count=6, r=0.007):
    bm = None
    for i in range(count):
        a = 2 * math.pi * i / count
        b = shapes.cylinder(r, 0.012, 6, "X", location=(x, radius * math.cos(a), radius * math.sin(a)))
        bm = b if bm is None else shapes.merge(bm, b)
    return bm


def _extra_mats():
    return {
        "white": materials.pbr("M_plastic_white", (0.78, 0.78, 0.76), roughness=0.45),
        "plate": materials.pbr("M_plate", (0.85, 0.85, 0.8), roughness=0.4),
        "spring": materials.pbr("M_spring", (0.6, 0.02, 0.02), roughness=0.4, coat=0.8),
        "gold": materials.pbr("M_gold_anodised", (0.85, 0.55, 0.12), metallic=1.0, roughness=0.25),
    }


def _rider_points(seat):
    """Grip (right side) and foot (right side) world points for the upright pose."""
    sx, sy, sz = seat
    grip = (UPRIGHT_HAND[0], sy + UPRIGHT_HAND[1], sz + UPRIGHT_HAND[2])
    foot = (UPRIGHT_FOOT[0], sy + UPRIGHT_FOOT[1], sz + UPRIGHT_FOOT[2])
    return grip, foot


# ---------------------------------------------------------------------------------------------------------------
# Piazza 150: big-body scooter. Monocoque body, floorboard, swinging engine/belt unit, small alloy wheels.
# ---------------------------------------------------------------------------------------------------------------
def piazza(bike):
    m = materials.library()
    x = _extra_mats()
    paint = m["paint"]
    root = B.root_node(bike)
    wb, rf, rr = bike["wheelbase"], bike["wheelRadiusFront"], bike["wheelRadiusRear"]
    front = (wb / 2, rf)
    rear = (-wb / 2, rr)
    rake = math.radians(27)
    axis = Vector((0, -math.sin(rake), math.cos(rake)))

    seat = (0.0, -0.24, 0.82)
    grip, foot = _rider_points(seat)
    bw, brise, bsweep = 0.70, 0.03, 0.10
    bars_at = (0.0, grip[1] + bsweep, grip[2] - brise)
    hz = bars_at[2] - 0.10
    head = bp.rake_point(front, rake, (hz - rf) / math.cos(rake))
    hy = head[0]
    floor_z = foot[2] - 0.01

    body = []
    # --- apron / leg shield: solid shell sliced horizontally; the beak at the bottom overhangs the fork -----
    apron = [
        (0.30, 0.38, 0.42, 0.30),
        (0.42, 0.40, 0.50, 0.32),
        (0.54, 0.43, 0.62, 0.33),
        (0.66, 0.47, 0.60, 0.31),
        (0.80, 0.45, 0.53, 0.29),
        (0.90, 0.36, 0.45, 0.28),
        (0.93, 0.24, 0.41, 0.29),
    ]
    body.append(B.world("apron", _vloft(apron, 2.6, 32), paint))

    def apron_front(z):
        for (z0, _, y0, _), (z1, _, y1, _) in zip(apron, apron[1:]):
            if z0 <= z <= z1:
                return _lerp(y0, y1, (z - z0) / (z1 - z0))
        return apron[-1][2]

    # centre "tie": raised strip down the apron with a horn grille and an LED daytime strip
    def tie(u, v):
        z = _lerp(0.58, 0.88, v)
        w = _lerp(0.09, 0.05, v)
        xx = (u - 0.5) * w
        return (xx, apron_front(z) + 0.004 - 1.2 * xx * xx, z)
    body.append(B.world("tie", shapes.sheet(tie, 4, 8, 0.008), m["plastic_grey"]))
    for i in range(4):
        z = 0.63 + i * 0.022
        body.append(B.world(f"horn_slot{i}", _cube((0.06, 0.008, 0.006), (0, apron_front(z) + 0.012, z), rotation=(-0.45, 0, 0)), m["chrome"]))
    # chrome edge trim around the apron's outer rim
    rim_pts = []
    for z, w, yf, yb in apron[1:-1]:
        rim_pts.append((w / 2 + 0.004, _lerp(yb, yf, 0.5), z))
    for sx in (-1, 1):
        body.append(B.world(f"apron_trim{sx}", shapes.tube([(sx * px, py, pz) for px, py, pz in rim_pts], 0.005, 6, 3), m["chrome"]))
    # inner leg shield: glovebox door and bag hook
    body.append(B.world("glovebox", _cube((0.26, 0.012, 0.15), (0, 0.302, 0.70), bevel=0.01, rotation=(0.08, 0, 0)), m["plastic_grey"]))
    body.append(B.world("glove_latch", _cube((0.05, 0.01, 0.02), (0, 0.294, 0.77), bevel=0.004), m["chrome"]))
    body.append(B.world("bag_hook", shapes.tube([(0, 0.32, 0.58), (0, 0.27, 0.58), (0, 0.27, 0.62)], 0.006, 6, 2), m["chrome"]))

    # --- floorboard ------------------------------------------------------------------------------------------
    floor_sec = [(0.40, 0.34, 0.10, 0.0, floor_z - 0.05), (0.34, 0.40, 0.15, 0.0, floor_z - 0.075), (0.20, 0.40, 0.17, 0.0, floor_z - 0.085), (-0.12, 0.40, 0.17, 0.0, floor_z - 0.085)]
    body.append(B.world("floor", _yloft(floor_sec, 4.0, 24), paint))
    body.append(B.world("floor_mat", _cube((0.36, 0.46, 0.01), (0, 0.13, floor_z + 0.005), bevel=0.003), m["rubber"]))
    for i in range(6):
        body.append(B.world(f"floor_rib{i}", _cube((0.012, 0.42, 0.008), (-0.15 + i * 0.06, 0.13, floor_z + 0.012)), m["rubber"]))
    for sx in (-1, 1):
        body.append(B.world(f"floor_trim{sx}", shapes.tube([(sx * 0.198, 0.40, floor_z), (sx * 0.20, 0.13, floor_z), (sx * 0.20, -0.12, floor_z)], 0.006, 6, 2), m["chrome"]))
        body.append(B.world(f"skirt_seam{sx}", shapes.tube([(sx * 0.203, 0.40, floor_z - 0.07), (sx * 0.203, -0.12, floor_z - 0.07)], 0.0025, 5, 1), m["plastic_black"]))

    # --- under-seat body with the engine-side bulge on the right ---------------------------------------------
    rear_sec = [
        (-0.10, 0.38, 0.55, 0.0, 0.425),
        (-0.22, 0.40, 0.42, 0.0, 0.51),
        (-0.36, 0.42, 0.34, 0.0, 0.59),
        (-0.62, 0.38, 0.26, 0.0, 0.65),
        (-0.86, 0.26, 0.20, 0.0, 0.70),
        (-0.98, 0.14, 0.12, 0.0, 0.72),
    ]
    body.append(B.world("rear_body", _yloft(rear_sec, 3.0, 28), paint))
    pod = [
        (-0.14, 0.10, 0.20, 0.15, 0.44),
        (-0.26, 0.17, 0.32, 0.17, 0.45),
        (-0.50, 0.17, 0.30, 0.175, 0.50),
        (-0.64, 0.09, 0.16, 0.16, 0.56),
    ]
    body.append(B.world("engine_bulge", _yloft(pod, 2.6, 20), paint))
    body.append(B.world("bulge_trim", _surface_line(pod[1:3], 0.0, 2.6, 1.01, 0.005), m["chrome"]))
    body.append(B.world("bulge_vent", _cube((0.012, 0.12, 0.05), (0.262, -0.40, 0.47), bevel=0.004), m["plastic_black"]))
    for i in range(3):
        body.append(B.world(f"vent_slat{i}", _cube((0.014, 0.11, 0.006), (0.264, -0.40, 0.455 + i * 0.015)), m["chrome"]))
    # panel seams and chrome body line along the sides
    for sec in (rear_sec[1], rear_sec[3]):
        body.append(B.world(f"seam{sec[0]}", _seam(sec, -40, 220), m["plastic_black"]))
    body.append(B.world("body_line_L", _surface_line(rear_sec[1:5], math.radians(195), 3.0, 1.01, 0.0045), m["chrome"]))
    body.append(B.world("body_line_R", _surface_line(rear_sec[1:3], math.radians(-15), 3.0, 1.01, 0.0045), m["chrome"]))

    # --- seat, grab rail, tail -----------------------------------------------------------------------------------
    seat_sec = [
        (-0.04, 0.24, 0.06, 0.0, 0.745),
        (-0.12, 0.33, 0.10, 0.0, 0.785),
        (-0.30, 0.36, 0.10, 0.0, 0.80),
        (-0.48, 0.34, 0.10, 0.0, 0.81),
        (-0.56, 0.32, 0.12, 0.0, 0.835),
        (-0.82, 0.28, 0.12, 0.0, 0.835),
        (-0.93, 0.18, 0.08, 0.0, 0.82),
    ]
    body.append(B.world("seat", _yloft(seat_sec, 2.8, 24), m["seat"]))
    body.append(B.world("seat_piping", _surface_line(seat_sec[1:6], math.radians(-10), 2.8, 1.01, 0.004), m["plastic_grey"]))
    body.append(B.world("seat_piping_L", _surface_line(seat_sec[1:6], math.radians(190), 2.8, 1.01, 0.004), m["plastic_grey"]))
    rail = [(-0.17, -0.50, 0.80), (-0.19, -0.80, 0.82), (-0.10, -0.97, 0.83), (0.10, -0.97, 0.83), (0.19, -0.80, 0.82), (0.17, -0.50, 0.80)]
    body.append(B.world("grab_rail", shapes.tube(rail, 0.011, 8, 3), m["chrome"]))
    for sx in (-1, 1):
        body.append(B.world(f"rail_foot{sx}", _between((sx * 0.17, -0.50, 0.80), (sx * 0.17, -0.50, 0.74), 0.012), m["chrome"]))
    body.append(B.world("tail_lamp", _cube((0.20, 0.05, 0.05), (0, -0.965, 0.745), bevel=0.016), m["tail_lamp"]))
    for sx in (-1, 1):
        body.append(B.world(f"rear_blinker{sx}", _cube((0.045, 0.035, 0.03), (sx * 0.12, -0.935, 0.695), bevel=0.01), m["amber"]))
    body.append(B.world("tail_guard", _strip([(-0.93, 0.66), (-0.99, 0.60), (-1.03, 0.50), (-1.04, 0.40)], [0.16, 0.18, 0.18, 0.17], 1.0, 6, 6), m["plastic_black"]))
    body.append(B.world("plate", _cube((0.17, 0.006, 0.11), (0, -1.05, 0.44), bevel=0.004, rotation=(-0.12, 0, 0)), x["plate"]))
    body.append(B.world("plate_lamp", _cube((0.05, 0.02, 0.015), (0, -1.04, 0.505), bevel=0.004), m["lamp"]))
    # stands and pillion pegs
    for sx in (-1, 1):
        body.append(B.world(f"stand_leg{sx}", _between((sx * 0.12, -0.18, 0.20), (sx * 0.13, -0.42, 0.16), 0.011), m["black_metal"]))
        body.append(B.world(f"pillion_peg{sx}", _cube((0.05, 0.08, 0.018), (sx * 0.215, -0.42, 0.40), bevel=0.006), m["alloy"]))
    body.append(B.world("stand_bar", _between((-0.13, -0.42, 0.16), (0.13, -0.42, 0.16), 0.011), m["black_metal"]))
    body.append(B.world("side_stand", _between((-0.17, -0.06, 0.17), (-0.20, -0.30, 0.13), 0.009), m["black_metal"]))
    B.finish(body, "body", root)

    # --- fork: handlebar cover with headlamp, bars, controls ------------------------------------------------------
    fork = B.node("fork", (0, hy, hz), bp.fork_frame(rake), root)
    h = Vector((0, hy, hz))
    fp = []
    spread = 0.07
    for sx in (-1, 1):
        fp.append(B.world(f"stanchion{sx}", _between(h + Vector((sx * spread, 0, 0)) + axis * 0.02, h + Vector((sx * spread, 0, 0)) - axis * 0.42, 0.017, 10), m["chrome"]))
    fp.append(B.world("clamp_top", _cube((0.19, 0.06, 0.03), tuple(h), bevel=0.01, rotation=(rake, 0, 0)), m["black_metal"]))
    fp.append(B.world("clamp_bottom", _cube((0.19, 0.06, 0.035), tuple(h - axis * 0.26), bevel=0.01, rotation=(rake, 0, 0)), m["black_metal"]))
    bx, by, bz = bars_at
    cover = [
        (by - 0.11, 0.20, 0.06, 0.0, bz + 0.012),
        (by - 0.07, 0.40, 0.11, 0.0, bz + 0.005),
        (by + 0.04, 0.44, 0.13, 0.0, bz - 0.005),
        (by + 0.14, 0.34, 0.12, 0.0, bz - 0.015),
        (by + 0.19, 0.20, 0.08, 0.0, bz - 0.025),
    ]
    fp.append(B.world("bar_cover", _yloft(cover, 2.8, 28), paint))
    fp.append(B.world("cover_seam", _seam(cover[2], -10, 190, 2.8, 1.01), m["plastic_black"]))
    lens = [(by + 0.155, 0.27, 0.05, 0.0, bz - 0.02), (by + 0.20, 0.18, 0.04, 0.0, bz - 0.025)]
    fp.append(B.world("headlamp", _yloft(lens, 3.0, 20), m["lamp"]))
    fp.append(B.world("lamp_bezel", _surface_line([(by + 0.155, 0.27, 0.05, 0.0, bz - 0.02), (by + 0.175, 0.24, 0.046, 0.0, bz - 0.022)], math.pi / 2, 3.0, 1.06, 0.004), m["chrome"]))
    for sx in (-1, 1):
        fp.append(B.world(f"blinker{sx}", _cube((0.05, 0.05, 0.03), (sx * 0.20, by + 0.12, bz - 0.01), bevel=0.012, rotation=(0, 0, sx * 0.4)), m["amber"]))
    fp.append(B.world("dash", _cube((0.20, 0.09, 0.025), (0, by - 0.09, bz + 0.05), bevel=0.01, rotation=(0.35, 0, 0)), m["plastic_black"]))
    fp.append(B.world("dash_glass", _cube((0.17, 0.07, 0.006), (0, by - 0.09, bz + 0.064), bevel=0.003, rotation=(0.35, 0, 0)), m["glass"]))
    for name, bm, mat in [
        ("bars", bp.handlebar(bw, brise, bsweep), m["chrome"]),
        ("grips", bp.grips(bw, brise, bsweep), m["rubber"]),
        ("levers", bp.lever_pair(bw, brise, bsweep), m["alloy"]),
        ("mirrors", bp.mirror_pair(0.38, 0, 0.15), m["chrome"]),
    ]:
        fp.append(B.world(name, shapes.transform_bm(bm, (bx, by + 0.02 if name == "mirrors" else by, bz + (0.04 if name == "mirrors" else 0))), mat))
    for sx in (-1, 1):
        fp.append(B.world(f"switch{sx}", _cube((0.045, 0.05, 0.045), (sx * 0.215, by - bsweep * 0.75, bz + 0.025), bevel=0.01), m["plastic_black"]))
        fp.append(B.world(f"bar_end{sx}", shapes.cylinder(0.019, 0.02, 12, "X", location=(sx * (bw / 2 + 0.01), by - bsweep, bz + brise)), m["chrome"]))
    hose = [(-0.21, by - 0.05, bz + 0.02), (-0.13, by + 0.05, bz - 0.06), (-0.085, hy + 0.06, hz - 0.18), (-0.08, (h - axis * 0.40).y + 0.03, (h - axis * 0.40).z)]
    fp.append(B.world("brake_hose", shapes.tube(hose, 0.005, 6, 3), m["rubber"]))
    B.finish(fp, "fork", fork)

    lower = B.node("fork_lower", (0, hy, hz), bp.fork_frame(rake), fork)
    lp = []
    for sx in (-1, 1):
        a = Vector((sx * spread, front[0], front[1])) + Vector((0, 0.015, 0))
        lp.append(B.world(f"slider{sx}", _between(a, a + axis * 0.34, 0.023, 12), m["black_metal"]))
        lp.append(B.world(f"axle_lug{sx}", _cube((0.035, 0.06, 0.05), (sx * spread, front[0] + 0.01, front[1]), bevel=0.01), m["black_metal"]))
    lp.append(B.world("caliper", bp.caliper((-0.072, front[0] - 0.07, front[1] + 0.08), (0.035, 0.07, 0.085), (rake + 0.4, 0, 0)), m["black_metal"]))
    lp.append(B.world("hose_lo", shapes.tube([(-0.08, front[0] - 0.12, front[1] + 0.30), (-0.08, front[0] - 0.09, front[1] + 0.12)], 0.005, 6, 1), m["rubber"]))
    fender = shapes.revolve_arc([(rf + 0.022, -0.065), (rf + 0.032, -0.03), (rf + 0.034, 0.03), (rf + 0.024, 0.065)], 15, 150, 16, "X", (0, front[0], front[1]))
    lp.append(B.world("fender", fender, paint))
    lp.append(B.world("fender_trim", shapes.revolve_arc([(rf + 0.036, -0.006), (rf + 0.038, 0.0), (rf + 0.036, 0.006)], 30, 135, 14, "X", (0, front[0], front[1])), m["chrome"]))
    B.finish(lp, "fork_lower", lower)
    wheel_f = B.node("wheel_F", (0, front[0], front[1]), (0, 0, 0), lower)
    bp.wheel(wheel_f, "wheel_F", m, rf, 0.11, 0.085, spokes="split", discs=[(-0.06, 0.11)], segments=40,
             extra=[("bolts", _disc_bolts(0.06, -0.062, 5), m["steel"])])

    # --- engine / belt-drive swingarm unit -------------------------------------------------------------------------
    pivot = (-0.12, 0.30)
    arm = B.node("swingarm", (0, pivot[0], pivot[1]), (0, 0, 0), root)
    ap = []
    ap.append(B.world("crankcase", _cube((0.22, 0.20, 0.20), (0, -0.20, 0.30), bevel=0.04, segments=3), m["engine"]))
    ap.append(B.world("cylinder", _cube((0.13, 0.16, 0.12), (0.02, -0.04, 0.235), bevel=0.02, rotation=(0.12, 0, 0)), m["engine"]))
    ap.append(B.world("cyl_head", _cube((0.15, 0.06, 0.13), (0.02, 0.06, 0.245), bevel=0.02, rotation=(0.12, 0, 0)), m["black_metal"]))
    ap.append(B.world("fan_cover", shapes.cylinder(0.09, 0.03, 20, "X", location=(0.125, -0.18, 0.30), bevel=0.01), m["plastic_black"]))
    belt = [
        (-0.08, 0.075, 0.20, -0.13, 0.31),
        (-0.30, 0.08, 0.22, -0.145, 0.31),
        (-0.60, 0.075, 0.18, -0.145, 0.27),
        (-0.74, 0.07, 0.15, -0.14, 0.24),
        (-0.80, 0.05, 0.10, -0.135, 0.24),
    ]
    ap.append(B.world("belt_case", _yloft(belt, 3.2, 20), m["alloy"]))
    for i, zz in enumerate((0.27, 0.31, 0.35)):
        ap.append(B.world(f"belt_rib{i}", _between((-0.186, -0.14, zz), (-0.186, -0.52, zz - 0.03 * i * 0.3), 0.005, 6), m["alloy"]))
    ap.append(B.world("clutch_bell", shapes.cylinder(0.07, 0.02, 20, "X", location=(-0.183, -0.64, 0.245), bevel=0.006), m["engine"]))
    ap.append(B.world("variator_cap", shapes.cylinder(0.05, 0.02, 16, "X", location=(-0.18, -0.20, 0.31), bevel=0.006), m["engine"]))
    ap.append(B.world("intake", shapes.tube([(-0.13, -0.24, 0.40), (-0.11, -0.28, 0.47), (-0.08, -0.32, 0.52)], 0.025, 8, 2), m["rubber"]))
    ap.append(B.world("right_arm", _yloft([(-0.26, 0.03, 0.07, 0.10, 0.27), (-0.48, 0.03, 0.06, 0.105, 0.255), (-0.70, 0.03, 0.05, 0.105, 0.24)], 3.0, 12), m["alloy"]))
    header = [(0.02, 0.09, 0.22), (0.06, 0.06, 0.16), (0.12, -0.12, 0.16), (0.17, -0.32, 0.20), (0.19, -0.50, 0.265)]
    ap.append(B.world("header", shapes.tube(header, 0.018, 10, 3), m["steel"]))
    muffler_xf = ((0.19, -0.50, 0.27), (-0.2, 0, 0))
    muff = shapes.revolve([(0.0, 0.02), (0.03, 0.02), (0.05, -0.02), (0.058, -0.10), (0.058, -0.36), (0.045, -0.42), (0.0, -0.42)], 20, "Y")
    ap.append(B.world("muffler", shapes.transform_bm(muff, *muffler_xf), m["black_metal"]))
    shield = shapes.revolve_arc([(0.064, -0.06), (0.066, -0.20), (0.064, -0.34)], -30, 120, 10, "Y")
    ap.append(B.world("muffler_shield", shapes.transform_bm(shield, *muffler_xf), m["chrome"]))
    tip = shapes.cylinder(0.022, 0.04, 12, "Y", location=(0, -0.43, 0.0))
    ap.append(B.world("muffler_tip", shapes.transform_bm(tip, *muffler_xf), m["chrome"]))
    for sx in (-1, 1):
        xx = sx * 0.13
        for name, bm, mat in _shock((xx, -0.64, 0.30 if sx > 0 else 0.33), (xx, -0.55, 0.60), 0.016, 0.026, x["spring"], m, 7):
            ap.append(B.world(f"{name}{sx}", bm, mat))
    ap.append(B.world("rear_caliper", bp.caliper((0.085, rear[0] + 0.07, rear[1] + 0.065), (0.03, 0.065, 0.07)), m["black_metal"]))
    ap.append(B.world("hugger", shapes.revolve_arc([(rr + 0.02, -0.07), (rr + 0.03, 0.0), (rr + 0.02, 0.07)], 70, 150, 10, "X", (0, rear[0], rear[1])), m["plastic_black"]))
    B.finish(ap, "swingarm", arm)
    wheel_r = B.node("wheel_R", (0, rear[0], rear[1]), (0, 0, 0), arm)
    bp.wheel(wheel_r, "wheel_R", m, rr, 0.13, 0.085, spokes="split", discs=[(0.075, 0.10)], segments=40)

    # --- sockets ------------------------------------------------------------------------------------------------
    B.socket("seat", seat, root)
    B.socket("hand_L", (-grip[0], grip[1], grip[2]), fork)
    B.socket("hand_R", grip, fork)
    B.socket("foot_L", (-foot[0], foot[1], floor_z + 0.01), root)
    B.socket("foot_R", (foot[0], foot[1], floor_z + 0.01), root)
    B.socket("exhaust", (0.19, -0.92, 0.355), root)
    B.socket("headlight", (0, by + 0.20, bz - 0.025), fork)
    B.socket("taillight", (0, -0.99, 0.745), root)
    B.nitro_upgrades(root, (-0.25, -0.40, 0.40), m)
    return root


# ---------------------------------------------------------------------------------------------------------------
# Dirt-derived chassis shared by Trailhound 250 (dual-sport) and Dirtstreet 690 (supermoto).
# ---------------------------------------------------------------------------------------------------------------
def _dirt(bike, moto):
    m = materials.library()
    x = _extra_mats()
    paint = m["paint"]
    if moto:
        frame_mat = materials.pbr("M_frame_moto", (0.42, 0.43, 0.45), metallic=0.9, roughness=0.32)
        fork_mat = materials.pbr("M_anodised_dark", (0.05, 0.05, 0.06), metallic=1.0, roughness=0.3)
        rear_fender_mat = m["plastic_black"]
    else:
        frame_mat = materials.pbr("M_frame", (0.03, 0.03, 0.032), metallic=0.0, roughness=0.35, coat=0.6)
        fork_mat = m["chrome"]
        rear_fender_mat = x["white"]
    root = B.root_node(bike)
    wb, rf, rr = bike["wheelbase"], bike["wheelRadiusFront"], bike["wheelRadiusRear"]
    front = (wb / 2, rf)
    rear = (-wb / 2, rr)
    rake = math.radians(26 if moto else 27)
    axis = Vector((0, -math.sin(rake), math.cos(rake)))
    fwd = Vector((0, math.cos(rake), math.sin(rake)))  # perpendicular to the steering axis, pointing forward

    seat = (0.0, None, 0.92 if moto else 0.91)
    bw, brise, bsweep, riser = (0.78 if moto else 0.80), 0.06, 0.09, 0.07
    grip_z = seat[2] + UPRIGHT_HAND[2]
    bars_z = grip_z - brise
    hz = bars_z - riser
    hy = bp.rake_point(front, rake, (hz - rf) / math.cos(rake))[0]
    bars_at = (0.0, hy - 0.02, bars_z)
    grip_y = bars_at[1] - bsweep
    seat = (0.0, grip_y - UPRIGHT_HAND[1], seat[2])
    grip, foot = _rider_points(seat)
    peg_y, peg_z = foot[1] - 0.04, foot[2] - 0.01
    pivot = (peg_y - 0.06, 0.47)
    h = Vector((0, hy, hz))
    seat_top = seat[2] + 0.03

    body = []
    # --- frame -------------------------------------------------------------------------------------------------
    body.append(B.world("steer_head", _between(h + axis * 0.03, h - axis * 0.22, 0.03, 12), frame_mat))
    hb = h - axis * 0.20
    body.append(B.world("downtube", shapes.tube([(0, hb.y - 0.01, hb.z + 0.02), (0, 0.41, 0.60), (0, 0.33, 0.40), (0, 0.29, 0.27)], 0.02, 8, 2), frame_mat))
    for sx in (-1, 1):
        spar = [(sx * 0.04, hy - 0.03, hz - 0.03), (sx * 0.10, hy - 0.16, hz - 0.10), (sx * 0.12, 0.12, 0.80), (sx * 0.12, pivot[0] + 0.05, 0.70), (sx * 0.11, pivot[0] + 0.02, pivot[1] + 0.08)]
        body.append(B.world(f"spar{sx}", shapes.tube(spar, 0.019 if not moto else 0.015, 8, 2), frame_mat))
        cradle = [(0, 0.29, 0.27), (sx * 0.07, 0.25, 0.225), (sx * 0.075, 0.05, 0.215), (sx * 0.09, pivot[0] - 0.04, 0.30), (sx * 0.11, pivot[0], pivot[1] - 0.03)]
        body.append(B.world(f"cradle{sx}", shapes.tube(cradle, 0.016, 8, 2), frame_mat))
        body.append(B.world(f"subframe{sx}", shapes.tube([(sx * 0.115, 0.10, 0.81), (sx * 0.09, -0.40, 0.845), (sx * 0.07, -0.66, 0.875)], 0.012, 8, 2), frame_mat))
        body.append(B.world(f"strut{sx}", _between((sx * 0.11, pivot[0] - 0.02, 0.62), (sx * 0.085, -0.42, 0.835), 0.011), frame_mat))
        body.append(B.world(f"pivot_plate{sx}", _cube((0.025, 0.11, 0.19), (sx * 0.115, pivot[0], pivot[1] + 0.02), bevel=0.01), m["alloy"] if moto else frame_mat))
        if moto:  # trellis bracing between spar and cradle
            for (y0, z0), (y1, z1) in [((0.30, 0.86), (0.22, 0.48)), ((0.12, 0.80), (0.05, 0.36)), ((0.05, 0.75), (-0.03, 0.33))]:
                body.append(B.world(f"truss{sx}{y0}", _between((sx * 0.115, y0, z0), (sx * 0.10, y1, z1), 0.01, 6), frame_mat))
    body.append(B.world("pivot_bolt", shapes.cylinder(0.014, 0.28, 10, "X", location=(0, pivot[0], pivot[1])), m["steel"]))

    # --- engine: single cylinder, liquid cooled ------------------------------------------------------------------
    body.append(B.world("crankcase", _cube((0.20, 0.32, 0.25), (0, 0.10, 0.385), bevel=0.04, segments=3), m["engine"]))
    body.append(B.world("clutch_cover", shapes.cylinder(0.09, 0.04, 18, "X", location=(0.12, 0.07, 0.38), bevel=0.012), m["alloy"] if not moto else m["engine"]))
    body.append(B.world("clutch_bolts", _disc_bolts(0.075, 0.142, 6, 0.006), m["steel"]))
    body.append(B.world("ignition_cover", shapes.cylinder(0.08, 0.035, 18, "X", location=(-0.115, 0.13, 0.40), bevel=0.01), m["black_metal"]))
    body.append(B.world("pump_cover", shapes.cylinder(0.035, 0.03, 10, "X", location=(0.125, 0.20, 0.30)), m["alloy"]))
    body.append(B.world("oil_filter", shapes.cylinder(0.03, 0.02, 12, "X", location=(0.13, -0.01, 0.30)), m["alloy"]))
    body.append(B.world("cylinder", _cube((0.13, 0.14, 0.20), (0, 0.18, 0.60), bevel=0.02, rotation=(-0.2, 0, 0)), m["engine"]))
    body.append(B.world("cyl_head", _cube((0.15, 0.17, 0.08), (0, 0.205, 0.735), bevel=0.02, rotation=(-0.2, 0, 0)), m["black_metal"]))
    body.append(B.world("cam_cover", _cube((0.12, 0.14, 0.04), (0, 0.215, 0.79), bevel=0.015, rotation=(-0.2, 0, 0)), m["alloy"] if not moto else fork_mat))
    body.append(B.world("plug_cap", _between((0.0, 0.17, 0.80), (0.06, 0.12, 0.84), 0.012, 8), m["rubber"]))
    body.append(B.world("throttle_body", shapes.cylinder(0.03, 0.08, 12, "Y", location=(0, 0.06, 0.71)), m["alloy"]))
    body.append(B.world("intake_boot", shapes.tube([(0, 0.03, 0.71), (0, -0.06, 0.73), (0, -0.13, 0.74)], 0.033, 10, 2), m["rubber"]))
    body.append(B.world("airbox", _cube((0.18, 0.34, 0.22), (0, -0.30, 0.72), bevel=0.03), m["plastic_black"]))
    for sx in (-1, 1):
        body.append(B.world(f"radiator{sx}", _cube((0.04, 0.12, 0.26), (sx * 0.12, 0.33, 0.65), bevel=0.008, rotation=(0.1, 0, 0)), m["black_metal"]))
        body.append(B.world(f"rad_hose{sx}", shapes.tube([(sx * 0.11, 0.28, 0.54), (sx * 0.09, 0.25, 0.50), (sx * 0.06, 0.24, 0.58)], 0.012, 8, 2), m["rubber"]))
    body.append(B.world("pump_hose", shapes.tube([(0.12, 0.30, 0.53), (0.13, 0.26, 0.40), (0.125, 0.21, 0.31)], 0.012, 8, 2), m["rubber"]))
    sprocket_c = (-0.122, pivot[0] + 0.08, 0.38)
    body.append(B.world("front_sprocket", shapes.cylinder(0.04, 0.008, 16, "X", location=sprocket_c), m["steel"]))
    body.append(B.world("sprocket_cover", _cube((0.02, 0.11, 0.10), (-0.11, sprocket_c[1] + 0.03, 0.40), bevel=0.012), m["plastic_black"]))
    skid = _strip([(0.36, 0.36), (0.30, 0.25), (0.18, 0.205), (-0.04, 0.215)], [0.16, 0.22, 0.22, 0.20], 0.6, 4, 6, 0.006)
    body.append(B.world("skid_plate", skid, m["alloy"] if not moto else m["black_metal"]))
    for sx in (-1, 1):
        body.append(B.world(f"skid_flange{sx}", shapes.tube([(sx * 0.108, 0.30, 0.27), (sx * 0.11, 0.18, 0.235), (sx * 0.10, -0.03, 0.245)], 0.006, 6, 2), m["alloy"]))
    # footpegs, levers, side stand
    for sx in (-1, 1):
        body.append(B.world(f"peg{sx}", _cube((0.09, 0.055, 0.022), (sx * 0.17, peg_y, peg_z), bevel=0.004), m["steel"]))
        for k in range(3):
            body.append(B.world(f"peg_tooth{sx}{k}", _cube((0.09, 0.006, 0.01), (sx * 0.17, peg_y - 0.02 + k * 0.02, peg_z + 0.014)), m["steel"]))
        body.append(B.world(f"peg_mount{sx}", _cube((0.04, 0.06, 0.07), (sx * 0.115, peg_y, peg_z + 0.01), bevel=0.008), frame_mat))
    body.append(B.world("gear_lever", shapes.tube([(-0.125, peg_y - 0.02, peg_z - 0.05), (-0.15, peg_y + 0.10, peg_z - 0.05), (-0.16, peg_y + 0.16, peg_z - 0.02)], 0.007, 6, 2), m["alloy"]))
    body.append(B.world("gear_toe", shapes.cylinder(0.009, 0.05, 8, "X", location=(-0.18, peg_y + 0.16, peg_z - 0.02)), m["rubber"]))
    body.append(B.world("brake_pedal", shapes.tube([(0.125, peg_y - 0.03, peg_z - 0.02), (0.145, peg_y + 0.12, peg_z - 0.07), (0.155, peg_y + 0.18, peg_z - 0.05)], 0.008, 6, 2), m["alloy"]))
    body.append(B.world("side_stand", _between((-0.12, peg_y - 0.04, 0.30), (-0.14, peg_y - 0.34, 0.33), 0.01), m["black_metal"]))

    # --- bodywork: tank, shrouds, seat, side panels, rear fender ----------------------------------------------------
    tank = [(0.40, 0.12, 0.08, 0.0, 0.92), (0.30, 0.24, 0.16, 0.0, 0.90), (0.14, 0.28, 0.18, 0.0, 0.87), (0.02, 0.24, 0.14, 0.0, 0.84)]
    body.append(B.world("tank", _yloft(tank, 2.6, 22), paint if not moto else m["plastic_black"]))
    body.append(B.world("fuel_cap", shapes.cylinder(0.032, 0.02, 14, "Z", location=(0, 0.31, 0.985)), m["alloy"]))

    def shroud(sx):
        lo, hi = (0.58, 0.97) if moto else (0.53, 0.98)
        def f(u, v):
            y = _lerp(_lerp(0.41, 0.48, v), _lerp(0.22, 0.05, v), u)
            z = _lerp(lo, hi, v) - 0.03 * u * v
            xx = 0.105 + 0.075 * math.sin(math.pi * (0.15 + 0.85 * u)) * (0.55 + 0.45 * math.sin(math.pi * v)) - 0.045 * v * v
            return (sx * xx, y, z)
        return shapes.sheet(f, 8, 5, 0.008)
    for sx in (-1, 1):
        body.append(B.world(f"shroud{sx}", shroud(sx), paint))
        body.append(B.world(f"rad_guard{sx}", _cube((0.012, 0.11, 0.05), (sx * 0.135, 0.36, 0.50), bevel=0.004, rotation=(0.1, 0, 0)), m["plastic_black"]))

    seat_sec = [
        (0.27, 0.12, 0.035, 0.0, 0.985),
        (0.16, 0.20, 0.06, 0.0, 0.955),
        (0.0, 0.24, 0.08, 0.0, seat_top - 0.03),
        (seat[1], 0.26, 0.085, 0.0, seat_top - 0.0425),
        (-0.45, 0.25, 0.08, 0.0, seat_top - 0.035),
        (-0.66, 0.20, 0.07, 0.0, seat_top - 0.025),
        (-0.74, 0.13, 0.05, 0.0, seat_top - 0.02),
    ]
    body.append(B.world("seat", _yloft(seat_sec, 4.0, 22), m["seat"]))
    body.append(B.world("seat_rib", _surface_line(seat_sec[2:6], math.pi / 2, 4.0, 1.02, 0.004), m["plastic_grey"]))

    if moto:
        sp_z, sp_bot, sp_top, sp_bulge = (0.69, 0.885), (-0.17, -0.38), (-0.05, -0.68), 0.025
        board = ((0.006, 0.22, 0.13), (-0.33, 0.80))
    else:
        sp_z, sp_bot, sp_top, sp_bulge = (0.64, 0.875), (-0.20, -0.44), (-0.08, -0.64), 0.035
        board = ((0.006, 0.17, 0.12), (-0.33, 0.775))

    def side_panel(sx):
        def f(u, v):
            y = _lerp(_lerp(sp_bot[0], sp_top[0], v), _lerp(sp_bot[1], sp_top[1], v), u)
            return (sx * (0.12 + sp_bulge * math.sin(math.pi * u) * (0.5 + 0.5 * v)), y, _lerp(sp_z[0], sp_z[1], v) + 0.03 * u * v)
        return shapes.sheet(f, 8, 4, 0.007)
    for sx in (-1, 1):
        body.append(B.world(f"side_panel{sx}", side_panel(sx), paint))
        body.append(B.world(f"number_board{sx}", _cube(board[0], (sx * (0.123 + sp_bulge * 0.85), board[1][0], board[1][1]), bevel=0.03), x["white"]))
    fender_path = [(-0.40, 0.86), (-0.66, 0.90), (-0.86, 0.935), (-1.02, 0.97)]
    body.append(B.world("rear_fender", _strip(fender_path, [0.20, 0.19, 0.16, 0.12], 2.5, 6, 9), rear_fender_mat))
    body.append(B.world("tail_lamp", _cube((0.08, 0.03, 0.03), (0, -0.93, 0.93), bevel=0.008, rotation=(-0.15, 0, 0)), m["tail_lamp"]))
    body.append(B.world("plate_hanger", _cube((0.13, 0.006, 0.17), (0, -0.86, 0.82), bevel=0.01, rotation=(-0.3, 0, 0)), m["plastic_black"]))
    body.append(B.world("plate", _cube((0.16, 0.006, 0.11), (0, -0.885, 0.78), bevel=0.004, rotation=(-0.3, 0, 0)), x["plate"]))
    for sx in (-1, 1):
        body.append(B.world(f"rear_blinker_stalk{sx}", _between((sx * 0.05, -0.86, 0.87), (sx * 0.12, -0.87, 0.87), 0.006, 6), m["rubber"]))
        body.append(B.world(f"rear_blinker{sx}", _cube((0.03, 0.04, 0.025), (sx * 0.135, -0.875, 0.87), bevel=0.008), m["amber"]))

    # --- rear shock (single, linkage) ------------------------------------------------------------------------------
    for name, bm, mat in _shock((0, pivot[0] - 0.14, 0.40), (0, pivot[0] - 0.01, 0.84), 0.022, 0.036,
                                x["gold"] if moto else x["spring"], m, 9, reservoir=(0.8, (0.05, 0.0, 0.0))):
        body.append(B.world(name, bm, mat))

    # --- exhaust --------------------------------------------------------------------------------------------------
    header = [(0.03, 0.29, 0.70), (0.07, 0.35, 0.62), (0.13, 0.33, 0.46), (0.175, 0.20, 0.36), (0.18, 0.02, 0.38), (0.175, -0.14, 0.48), (0.17, -0.22, 0.54)]
    body.append(B.world("header", shapes.tube(header, 0.02, 8, 3), m["steel"]))
    body.append(B.world("header_guard", shapes.tube(header[2:5], 0.026, 10, 3), m["black_metal"]))
    if moto:
        can_xf = ((0.175, -0.22, 0.56), (-0.30, 0, 0))
        can = _yloft([(0.02, 0.07, 0.08, 0.0, 0.0), (-0.04, 0.10, 0.13, 0.0, 0.0), (-0.30, 0.10, 0.14, 0.0, 0.005), (-0.36, 0.075, 0.10, 0.0, 0.01)], 3.4, 18)
        body.append(B.world("silencer", shapes.transform_bm(can, *can_xf), m["black_metal"]))
        band = _yloft([(-0.05, 0.108, 0.138, 0.0, 0.0), (-0.075, 0.108, 0.138, 0.0, 0.0)], 3.4, 18)
        body.append(B.world("silencer_band", shapes.transform_bm(band, *can_xf), m["alloy"]))
        endcap = shapes.cylinder(0.024, 0.05, 12, "Y", location=(0, -0.38, 0.01))
        body.append(B.world("silencer_tip", shapes.transform_bm(endcap, *can_xf), m["alloy"]))
        exhaust_end = (0.175, -0.22 - 0.40 * math.cos(0.3), 0.56 + 0.40 * math.sin(0.3))
    else:
        can_xf = ((0.18, -0.22, 0.55), (-0.25, 0, 0))
        muff = shapes.revolve([(0.0, 0.02), (0.03, 0.02), (0.05, -0.03), (0.055, -0.10), (0.055, -0.36), (0.042, -0.42), (0.0, -0.42)], 20, "Y")
        body.append(B.world("muffler", shapes.transform_bm(muff, *can_xf), m["alloy"]))
        shield = shapes.revolve_arc([(0.061, -0.05), (0.063, -0.17), (0.061, -0.28)], -20, 110, 10, "Y")
        body.append(B.world("muffler_shield", shapes.transform_bm(shield, *can_xf), m["black_metal"]))
        endcap = shapes.cylinder(0.02, 0.05, 12, "Y", location=(0, -0.44, 0.0))
        body.append(B.world("muffler_tip", shapes.transform_bm(endcap, *can_xf), m["black_metal"]))
        exhaust_end = (0.18, -0.22 - 0.46 * math.cos(0.25), 0.55 + 0.46 * math.sin(0.25))
    body.append(B.world("muffler_bracket", _between((0.17, -0.50, 0.66), (0.10, -0.47, 0.81), 0.008, 6), m["alloy"]))
    B.finish(body, "body", root)

    # --- fork, bars, lamp ---------------------------------------------------------------------------------------
    fork = B.node("fork", (0, hy, hz), bp.fork_frame(rake), root)
    fp = []
    spread = 0.085 if not moto else 0.09
    for sx in (-1, 1):
        c = h + Vector((sx * spread, 0, 0))
        if moto:
            fp.append(B.world(f"outer{sx}", _between(c + axis * 0.04, c - axis * 0.50, 0.03, 14), fork_mat))
            fp.append(B.world(f"outer_ring{sx}", _between(c - axis * 0.47, c - axis * 0.51, 0.033, 14), m["alloy"]))
        else:
            fp.append(B.world(f"stanchion{sx}", _between(c + axis * 0.03, c - axis * 0.47, 0.024, 12), fork_mat))
        fp.append(B.world(f"fork_cap{sx}", shapes.transform_bm(shapes.cylinder(0.022, 0.02, 12, "Z"), c + axis * 0.05, (rake, 0, 0)), m["alloy"]))
    fp.append(B.world("clamp_top", _cube((0.26, 0.08, 0.03), tuple(h), bevel=0.01, rotation=(rake, 0, 0)), m["alloy"]))
    fp.append(B.world("clamp_bottom", _cube((0.27, 0.08, 0.045), tuple(h - axis * 0.18), bevel=0.012, rotation=(rake, 0, 0)), m["alloy"]))
    bx, by, bz = bars_at
    for sx in (-1, 1):
        fp.append(B.world(f"riser{sx}", _between((sx * 0.05, by, hz + 0.01), (sx * 0.05, by, bz), 0.016, 10), m["alloy"]))
    for name, bm, mat in [
        ("bars", bp.handlebar(bw, brise, bsweep), m["black_metal"] if moto else m["alloy"]),
        ("grips", bp.grips(bw, brise, bsweep, 0.13), m["rubber"]),
        ("levers", bp.lever_pair(bw, brise, bsweep), m["alloy"]),
        ("mirrors", bp.mirror_pair(0.46, 0, 0.18), m["black_metal"]),
    ]:
        fp.append(B.world(name, shapes.transform_bm(bm, bars_at), mat))
    fp.append(B.world("bar_pad", _cube((0.20, 0.05, 0.045), (0, by + 0.005, bz + 0.04), bevel=0.015), m["plastic_black"]))
    for sx in (-1, 1):
        fp.append(B.world(f"switch{sx}", _cube((0.045, 0.05, 0.045), (sx * 0.24, grip_y + 0.01, grip_z), bevel=0.01), m["plastic_black"]))
    if not moto:  # hand guards
        for sx in (-1, 1):
            def guard(u, v, sx=sx):
                xx = sx * _lerp(0.25, bw / 2 + 0.01, u)
                yy = grip_y + 0.085 * (1 - u ** 3) + 0.01
                zz = grip_z + (v - 0.5) * _lerp(0.05, 0.09, math.sin(math.pi * u)) + 0.01
                return (xx, yy, zz)
            fp.append(B.world(f"hand_guard{sx}", shapes.sheet(guard, 8, 2, 0.006), x["white"]))
    for sx in (-1, 1):
        cable = [(sx * 0.24, grip_y + 0.05, grip_z), (sx * 0.15, hy + 0.06, bz + 0.03), (sx * 0.07, hy + 0.09, hz - 0.06), (sx * 0.065, hy + 0.0, hz - 0.22)]
        fp.append(B.world(f"cable{sx}", shapes.tube(cable, 0.005, 6, 3), m["rubber"]))
    lowtop = h - axis * 0.45
    fp.append(B.world("brake_hose", shapes.tube([(0.22, grip_y + 0.05, grip_z), (0.06, hy + 0.10, bz + 0.0), (-0.04, hy + 0.13, hz - 0.12),
                                                 (-0.11, lowtop.y + 0.03, lowtop.z + 0.06)], 0.005, 6, 3), m["rubber"]))

    # lamp mask, mounted on the fork tubes and parallel to them
    mask_c = h - axis * 0.15 + fwd * 0.10
    if moto:
        def mask(u, v):
            w = _lerp(0.13, 0.24, v) if v < 0.6 else _lerp(0.24, 0.16, (v - 0.6) / 0.4)
            xx = (u - 0.5) * w
            p = mask_c + axis * ((v - 0.5) * 0.30) + Vector((xx, 0, 0)) + fwd * (-2.0 * xx * xx + 0.03 * math.sin(math.pi * v))
            return tuple(p)
        fp.append(B.world("number_plate", shapes.sheet(mask, 6, 8, 0.007), x["white"]))
        for sx in (-1, 1):
            led = _cube((0.03, 0.02, 0.11), (0, 0, 0), bevel=0.006)
            fp.append(B.world(f"led{sx}", shapes.transform_bm(led, mask_c + Vector((sx * 0.035, 0, 0)) + fwd * 0.035 - axis * 0.02, (rake, 0, 0)), m["lamp"]))
        fp.append(B.world("lamp_housing", shapes.transform_bm(_cube((0.12, 0.09, 0.15), (0, 0, 0), bevel=0.02), mask_c - fwd * 0.03, (rake, 0, 0)), m["plastic_black"]))
        lamp_c = mask_c + fwd * 0.04
        for sx in (-1, 1):
            stalk = [mask_c + Vector((sx * 0.08, 0, 0)) - axis * 0.10, mask_c + Vector((sx * 0.14, 0, 0)) - axis * 0.10 - fwd * 0.02]
            fp.append(B.world(f"blinker_stalk{sx}", shapes.tube(stalk, 0.006, 6, 1), m["rubber"]))
            fp.append(B.world(f"blinker{sx}", _cube((0.03, 0.04, 0.025), tuple(stalk[1] + Vector((sx * 0.015, 0, 0))), bevel=0.008), m["amber"]))
        fp.append(B.world("dash", shapes.transform_bm(_cube((0.09, 0.025, 0.06), (0, 0, 0), bevel=0.01), h + axis * 0.05 + fwd * 0.05, (rake - 0.5, 0, 0)), m["plastic_black"]))
    else:
        def cowl(u, v):
            w = _lerp(0.20, 0.25, math.sin(math.pi * v * 0.8))
            xx = (u - 0.5) * w
            p = mask_c + axis * ((v - 0.45) * 0.30) + Vector((xx, 0, 0)) + fwd * (-1.6 * xx * xx + 0.04 * math.sin(math.pi * v) - 0.03 * v)
            return tuple(p)
        fp.append(B.world("lamp_cowl", shapes.sheet(cowl, 6, 8, 0.008), paint))
        fp.append(B.world("lamp_housing", shapes.transform_bm(_cube((0.14, 0.09, 0.20), (0, 0, 0), bevel=0.02), mask_c - fwd * 0.03, (rake, 0, 0)), m["plastic_black"]))
        for k, off in enumerate((0.05, -0.04)):
            lens = shapes.transform_bm(shapes.cylinder(0.042, 0.03, 20, "Y"), mask_c + axis * off + fwd * 0.035, (rake, 0, 0))
            fp.append(B.world(f"lamp{k}", lens, m["lamp"]))
            bezel = shapes.transform_bm(shapes.revolve([(0.042, 0.0), (0.05, 0.0), (0.05, 0.02), (0.042, 0.02)], 16, "Y", closed_profile=True), mask_c + axis * off + fwd * 0.03, (rake, 0, 0))
            fp.append(B.world(f"lamp_bezel{k}", bezel, m["black_metal"]))
        lamp_c = mask_c + axis * 0.05 + fwd * 0.05
        for sx in (-1, 1):
            fp.append(B.world(f"blinker{sx}", shapes.transform_bm(_cube((0.04, 0.03, 0.025), (0, 0, 0), bevel=0.008), mask_c + Vector((sx * 0.135, 0, 0)) - axis * 0.06, (rake, 0, sx * 0.3)), m["amber"]))
        fp.append(B.world("dash", shapes.transform_bm(_cube((0.12, 0.03, 0.08), (0, 0, 0), bevel=0.012), h + axis * 0.06 + fwd * 0.07, (rake - 0.6, 0, 0)), m["plastic_black"]))
        fp.append(B.world("dash_glass", shapes.transform_bm(_cube((0.09, 0.006, 0.055), (0, 0, 0), bevel=0.003), h + axis * 0.06 + fwd * 0.055, (rake - 0.6, 0, 0)), m["glass"]))
        # high front fender under the bottom clamp
        bc = h - axis * 0.18
        path = [(bc.y - 0.22, bc.z - 0.05), (bc.y - 0.05, bc.z - 0.03), (bc.y + 0.12, bc.z - 0.035), (bc.y + 0.28, bc.z - 0.07), (bc.y + 0.42, bc.z - 0.13)]
        fp.append(B.world("front_fender", _strip(path, [0.10, 0.12, 0.12, 0.10, 0.06], 3.5, 6, 10, 0.006), paint))
    B.finish(fp, "fork", fork)

    lower = B.node("fork_lower", (0, hy, hz), bp.fork_frame(rake), fork)
    lp = []
    for sx in (-1, 1):
        a = Vector((sx * spread, front[0], front[1])) + Vector((0, 0.012, 0))
        if moto:
            lp.append(B.world(f"inner{sx}", _between(a, a + axis * 0.40, 0.022, 12), m["chrome"]))
            lp.append(B.world(f"foot{sx}", _cube((0.05, 0.07, 0.11), (sx * spread, front[0] + 0.01, front[1] + 0.03), bevel=0.012, rotation=(rake, 0, 0)), m["black_metal"]))
        else:
            lp.append(B.world(f"slider{sx}", _between(a, a + axis * 0.38, 0.031, 12), m["black_metal"]))
            lp.append(B.world(f"axle_lug{sx}", _cube((0.05, 0.07, 0.07), (sx * spread, front[0] + 0.01, front[1]), bevel=0.012, rotation=(rake, 0, 0)), m["black_metal"]))
            g = shapes.revolve_arc([(0.038, 0.06), (0.040, 0.18), (0.038, 0.30)], -10, 190, 10, "Z")
            lp.append(B.world(f"fork_guard{sx}", shapes.transform_bm(g, a, (rake, 0, 0)), m["plastic_black"]))
    disc_x = -0.07
    if moto:
        cal = bp.caliper((-0.075, front[0] - 0.11, front[1] + 0.115), (0.045, 0.10, 0.13), (rake + 0.8, 0, 0))
        lp.append(B.world("caliper", cal, x["gold"]))
        fender = shapes.revolve_arc([(rf + 0.02, -0.07), (rf + 0.03, -0.035), (rf + 0.032, 0.035), (rf + 0.022, 0.07)], 35, 150, 14, "X", (0, front[0], front[1]))
        lp.append(B.world("fender", fender, paint))
        for sx in (-1, 1):
            lp.append(B.world(f"fender_stay{sx}", _between((sx * 0.075, front[0] - 0.04, front[1] + 0.30), (sx * spread, front[0] + 0.0, front[1] + 0.12), 0.007, 6), m["black_metal"]))
    else:
        cal = bp.caliper((-0.075, front[0] - 0.09, front[1] + 0.09), (0.035, 0.08, 0.10), (rake + 0.8, 0, 0))
        lp.append(B.world("caliper", cal, m["black_metal"]))
    lp.append(B.world("hose_lo", shapes.tube([(-0.11, (h - axis * 0.45).y + 0.03, (h - axis * 0.45).z + 0.06), (-0.10, front[0] - 0.10, front[1] + 0.25), (-0.08, front[0] - 0.10, front[1] + 0.14)], 0.005, 6, 2), m["rubber"]))
    B.finish(lp, "fork_lower", lower)

    wheel_f = B.node("wheel_F", (0, front[0], front[1]), (0, 0, 0), lower)
    if moto:
        bp.wheel(wheel_f, "wheel_F", m, rf, 0.12, 0.084, spokes="wire", segments=40,
                 extra=[("disc", _wave_disc(0.16, 0.10, 0.005, 12, disc_x), m["disc"]),
                        ("carrier", shapes.cylinder(0.10, 0.012, 20, "X", location=(disc_x + 0.006, 0, 0)), m["alloy"]),
                        ("bolts", _disc_bolts(0.08, disc_x - 0.004, 6), m["steel"])])
    else:
        knob_h = 0.014
        bp.wheel(wheel_f, "wheel_F", m, rf - knob_h * 0.8, 0.085, 0.075, spokes="wire", segments=30,
                 extra=[("knobs", _knobs(rf, 0.085, 40, knob_h), m["rubber"]),
                        ("disc", _wave_disc(0.13, 0.085, 0.005, 10, disc_x), m["disc"]),
                        ("carrier", shapes.cylinder(0.085, 0.012, 18, "X", location=(disc_x + 0.006, 0, 0)), m["alloy"])])

    # --- swingarm: tapered alloy box arms, chain, linkage ------------------------------------------------------------
    arm = B.node("swingarm", (0, pivot[0], pivot[1]), (0, 0, 0), root)
    ap = []
    for sx in (-1, 1):
        ap.append(B.world(f"arm{sx}", _yloft([(rear[0] - 0.03, 0.035, 0.05, sx * 0.095, rear[1]), ((rear[0] + pivot[0]) / 2, 0.035, 0.07, sx * 0.095, (rear[1] + pivot[1]) / 2),
                                              (pivot[0] - 0.02, 0.035, 0.08, sx * 0.10, pivot[1])], 4.0, 12), m["alloy"]))
        ap.append(B.world(f"adjuster{sx}", _cube((0.04, 0.05, 0.035), (sx * 0.095, rear[0] - 0.03, rear[1]), bevel=0.006), m["black_metal"]))
    ap.append(B.world("brace", _cube((0.20, 0.05, 0.05), (0, pivot[0] - 0.15, pivot[1] - 0.025), bevel=0.012), m["alloy"]))
    ap.append(B.world("chain_slider", _cube((0.022, 0.26, 0.016), (-0.095, pivot[0] - 0.14, pivot[1] + 0.012), bevel=0.005, rotation=(0.2, 0, 0)), m["plastic_black"]))
    ap.append(B.world("chain_guide", _cube((0.03, 0.11, 0.05), (-0.122, rear[0] + 0.20, rear[1] - 0.06), bevel=0.008), m["plastic_black"]))
    for top in (1, -1):
        ap.append(B.world(f"chain{top}", _between((sprocket_c[0], sprocket_c[1], sprocket_c[2] + top * 0.042), (sprocket_c[0], rear[0], rear[1] + top * 0.105), 0.0065, 6), m["black_metal"]))
    ap.append(B.world("rear_caliper", bp.caliper((0.08, rear[0] + 0.07, rear[1] - 0.075), (0.03, 0.07, 0.07)), m["black_metal"]))
    ap.append(B.world("caliper_hanger", _between((0.10, rear[0] + 0.02, rear[1]), (0.085, rear[0] + 0.12, rear[1] - 0.06), 0.01, 6), m["alloy"]))
    ap.append(B.world("disc_guard", _cube((0.012, 0.10, 0.05), (0.11, rear[0] + 0.10, rear[1] - 0.12), bevel=0.006, rotation=(0.6, 0, 0)), m["plastic_black"]))
    for sx in (-1, 1):
        ap.append(B.world(f"link{sx}", _between((sx * 0.03, pivot[0] - 0.14, 0.40), (sx * 0.03, pivot[0] - 0.05, 0.33), 0.012, 8), m["alloy"]))
    ap.append(B.world("link_rocker", _cube((0.08, 0.06, 0.05), (0, pivot[0] - 0.12, 0.40), bevel=0.01), m["alloy"]))
    if moto:
        ap.append(B.world("hugger", shapes.revolve_arc([(rr + 0.02, -0.08), (rr + 0.03, 0.0), (rr + 0.02, 0.08)], 70, 120, 8, "X", (0, rear[0], rear[1])), m["plastic_black"]))
    B.finish(ap, "swingarm", arm)
    wheel_r = B.node("wheel_R", (0, rear[0], rear[1]), (0, 0, 0), arm)
    sprocket = shapes.cylinder(0.105, 0.007, 36, "X", location=(sprocket_c[0], 0, 0))
    sprocket_hub = shapes.cylinder(0.05, 0.06, 16, "X", location=(sprocket_c[0] + 0.03, 0, 0))
    if moto:
        bp.wheel(wheel_r, "wheel_R", m, rr, 0.165, 0.084, spokes="wire", discs=[(0.07, 0.115)], segments=40,
                 extra=[("sprocket", sprocket, m["alloy"]), ("sprocket_hub", sprocket_hub, m["alloy"])])
    else:
        knob_h = 0.016
        bp.wheel(wheel_r, "wheel_R", m, rr - knob_h * 0.8, 0.11, 0.08, spokes="wire", discs=[(0.065, 0.11)], segments=30,
                 extra=[("knobs", _knobs(rr, 0.11, 40, knob_h), m["rubber"]), ("sprocket", sprocket, m["alloy"]), ("sprocket_hub", sprocket_hub, m["alloy"])])

    # --- sockets -----------------------------------------------------------------------------------------------
    B.socket("seat", seat, root)
    B.socket("hand_L", (-grip[0], grip[1], grip[2]), fork)
    B.socket("hand_R", grip, fork)
    B.socket("foot_L", (-foot[0], foot[1], foot[2]), root)
    B.socket("foot_R", foot, root)
    B.socket("exhaust", exhaust_end, root)
    B.socket("headlight", tuple(lamp_c), fork)
    B.socket("taillight", (0, -0.95, 0.93), root)
    B.nitro_upgrades(root, (-0.20, -0.40, 0.55), m)
    return root


def trailhound(bike):
    return _dirt(bike, moto=False)


def dirtstreet(bike):
    return _dirt(bike, moto=True)


BUILDERS = {"piazza-150": piazza, "trailhound-250": trailhound, "dirtstreet-690": dirtstreet}
