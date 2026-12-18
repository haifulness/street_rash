"""Classic and everyday road bikes: Workhorse 125 (commuter), Thumper 350 (classic single), Boulevard 500 (cruiser).

Builders use the shared helpers in `generators.bikes` (imported as B: B.node, B.socket, B.world,
B.finish, B.nitro_upgrades, B.root_node) and parts in `generators.bike_parts`.

Every bike follows the node layout described in `generators.bikes`. Parts are modelled in world
coordinates (Blender: +Z up, bike faces +Y, ground at z = 0) and joined into their node's frame.
Rider sockets are placed from the shared rider poses (generators/rider.py SEATED): relative to
socket_seat, upright hands sit at (+-0.29, +0.40, +0.20) and feet at (+-0.19, +0.20, -0.50); cruiser
hands at (+-0.36, +0.40, +0.32) and feet at (+-0.22, +0.58, -0.42).
"""
import math

import bmesh
from mathutils import Euler, Matrix, Vector

from generators import bike_parts as bp
from generators import bikes as B
from srlib import materials, shapes
from srlib.scene import make_lods, join, mesh_object

# ---------------------------------------------------------------------------------------------------------------
# Small helpers shared by the three builders.
# ---------------------------------------------------------------------------------------------------------------


def _xf(location, rotation=(0, 0, 0)):
    return Matrix.Translation(Vector(location)) @ Euler(rotation, "XYZ").to_matrix().to_4x4()


def _apply(bm, matrix):
    bmesh.ops.transform(bm, matrix=matrix, verts=bm.verts)
    return bm


def _along(bm, start, end):
    """Move a mesh built along +Z (from z = 0) so that +Z runs from start towards end."""
    d = Vector(end) - Vector(start)
    rot = Vector((0, 0, 1)).rotation_difference(d.normalized()).to_euler()
    return shapes.transform_bm(bm, Vector(start), rot)


def _merge_all(bms):
    bms = [b for b in bms if b is not None]
    return shapes.merge(*bms) if len(bms) > 1 else bms[0]


def _mats():
    m = materials.library()
    m["gauge"] = materials.pbr("M_gauge_face", (0.75, 0.75, 0.72), roughness=0.35)
    m["plate"] = materials.pbr("M_plate", (0.85, 0.85, 0.8), roughness=0.4)
    m["frame"] = materials.pbr("M_frame", (0.03, 0.03, 0.032), metallic=0.0, roughness=0.35, coat=0.6)
    m["spring"] = materials.pbr("M_spring_chrome", (0.85, 0.85, 0.86), metallic=1.0, roughness=0.12)
    m["reflector"] = materials.pbr("M_reflector", (0.45, 0.02, 0.01), roughness=0.2)
    return m


def tube(points, r, seg=8, smooth=2, caps=True):
    return shapes.tube(points, r, seg, smooth, caps)


def cable(points, r=0.0045):
    return shapes.tube(points, r, 5, 3)


def stadium(length, height, n=8, center=(0, 0)):
    """Closed (u, v) outline of a rounded slot: two half circles joined by straight runs."""
    rr = height / 2
    half = max(length / 2 - rr, 0.0)
    pts = []
    for i in range(n + 1):
        a = -math.pi / 2 + math.pi * i / n
        pts.append((center[0] + half + rr * math.cos(a), center[1] + rr * math.sin(a)))
    for i in range(n + 1):
        a = math.pi / 2 + math.pi * i / n
        pts.append((center[0] - half + rr * math.cos(a), center[1] + rr * math.sin(a)))
    return pts


def seat(profile, n=18, e=2.6, seams=(), piping=0.0045):
    """Lofted seat from (y, width, height, z_centre) sections, with piping along both top shoulders
    and stitched cross seams at the y positions in `seams`. Returns (cushion, piping)."""
    secs = [(y, shapes.superellipse(w, h, e, n, (0, zc))) for y, w, h, zc in profile]
    cushion = shapes.loft(secs)
    k = 0.707 ** (2 / e)  # superellipse shoulder at 45 degrees
    pipe = []
    for sx in (-1, 1):
        pts = [(sx * (w / 2) * k * 1.01, y, zc + (h / 2) * k * 1.01) for y, w, h, zc in profile]
        pipe.append(tube(pts, piping, 5, 2, caps=True))
    for ys in seams:
        # interpolate the section at ys
        for (y0, w0, h0, z0), (y1, w1, h1, z1) in zip(profile, profile[1:]):
            if min(y0, y1) <= ys <= max(y0, y1):
                t = (ys - y0) / (y1 - y0) if y1 != y0 else 0
                w, h, zc = w0 + (w1 - w0) * t, h0 + (h1 - h0) * t, z0 + (z1 - z0) * t
                pts = []
                for i in range(9):
                    a = math.radians(40 + 100 * i / 8)
                    c, s = math.cos(a), math.sin(a)
                    x = (w / 2) * math.copysign(abs(c) ** (2 / e), c) * 1.01
                    z = zc + (h / 2) * abs(s) ** (2 / e) * 1.01
                    pts.append((x, ys, z))
                pipe.append(tube(pts, piping * 0.8, 4, 2))
                break
    return cushion, _merge_all(pipe)


def knee_pads(y, z, half_w, length, height, ribs=5, toe=0.0):
    """Rubber knee grips on both tank flanks, with raised ribs."""
    out = []
    for sx in (-1, 1):
        pad = shapes.extrude_profile(shapes.superellipse(length, height, 3.5, 16, (y, z)), 0.012, "X")
        shapes.transform_bm(pad, (sx * half_w, 0, 0), (0, 0, -sx * toe))
        out.append(pad)
        for i in range(ribs):
            zz = z - height * 0.36 + height * 0.72 * i / max(ribs - 1, 1)
            rib = shapes.cube((0.006, length * 0.8, 0.008), (sx * (half_w + 0.007), y, zz), rotation=(0, 0, -sx * toe))
            out.append(rib)
    return _merge_all(out)


def blinker(base, sx, length, rear=False, lens_r=0.024):
    """Stalk out sideways from `base` with an amber lens facing forward (or back). Returns (stalk, lens)."""
    bx, by, bz = base
    tip = (bx + sx * length, by, bz)
    stalk = tube([base, tip], 0.007, 6, 1)
    d = -1 if rear else 1
    big, small = lens_r, lens_r * 0.6
    lc = (tip[0] + sx * 0.012, by + d * 0.012, bz)
    lens = shapes.cylinder(big if not rear else small, 0.04, 12, "Y", location=lc, radius2=small if not rear else big)
    housing = shapes.sphere(lens_r * 0.75, 10, 6, location=(tip[0] + sx * 0.012, by - d * 0.012, bz))
    return shapes.merge(stalk, housing), lens


def round_lamp(center, radius, depth, rot=(0, 0, 0)):
    """Round lamp facing +Y at `center`: (shell, chrome bezel, lens)."""
    shell, lens = bp.headlamp_round(radius, depth)
    rim_pts = []
    for i in range(5):
        a = 2 * math.pi * i / 5
        rim_pts.append((radius * 1.02 + 0.007 * math.cos(a), 0.004 + 0.007 * math.sin(a)))
    bezel = shapes.revolve(rim_pts, 20, "Y", closed_profile=True)
    for bm in (shell, lens, bezel):
        shapes.transform_bm(bm, center, rot)
    return shell, bezel, lens


def gauge(center, radius, depth, tilt):
    """Round instrument: cup and face, tilted back towards the rider by `tilt` (radians)."""
    cup = shapes.cylinder(radius, depth, 20, "Z", bevel=0.006)
    face = shapes.cylinder(radius * 0.86, 0.004, 20, "Z", location=(0, 0, depth / 2 + 0.001))
    needle = shapes.cube((0.004, radius * 0.7, 0.003), (0.0, radius * 0.3, depth / 2 + 0.004), rotation=(0, 0, 0.7))
    for bm in (cup, face, needle):
        shapes.transform_bm(bm, center, (tilt, 0, 0))
    return cup, shapes.merge(face, needle)


def gaiter(length, r_small, r_big, folds):
    """Rubber fork bellows along +Z from z = 0."""
    prof = []
    for i in range(folds * 2 + 1):
        prof.append((r_big if i % 2 else r_small, length * i / (folds * 2)))
    return shapes.revolve(prof, 10, "Z", cap=False)


def coil_shock(bottom, top, body_r, spring_r, coils, spring_mat_cover=False):
    """Twin-shock unit: damper rod, spring, eyes. Returns (body, spring) bmeshes in world space."""
    d = Vector(top) - Vector(bottom)
    L = d.length
    body = shapes.cylinder(body_r, L * 0.55, 10, "Z", location=(0, 0, L * 0.30))
    body = shapes.merge(body, shapes.cylinder(body_r * 0.55, L * 0.5, 8, "Z", location=(0, 0, L * 0.72)))
    for z in (0.0, L):
        body = shapes.merge(body, shapes.cylinder(0.016, 0.03, 10, "X", location=(0, 0, z)))
    body = shapes.merge(body, shapes.cylinder(spring_r + 0.006, 0.012, 14, "Z", location=(0, 0, L * 0.12)))
    if spring_mat_cover:
        body = shapes.merge(body, shapes.cylinder(spring_r + 0.004, L * 0.28, 14, "Z", location=(0, 0, L * 0.80)))
    spring = shapes.helix(spring_r, L * (0.5 if spring_mat_cover else 0.68), coils, 0.0045, 6, 4, location=(0, 0, L * 0.13))
    return _along(body, bottom, top), _along(spring, bottom, top)


def chain_loop(x, c1, r1, c2, r2, link=0.0055):
    """Drive chain in the YZ plane at `x`: c1 front sprocket (y, z), c2 rear sprocket."""
    pts = []
    for i in range(7):  # rear sprocket, over the back
        a = math.radians(90 + 180 * i / 6)
        pts.append((x, c2[0] + r2 * math.cos(a), c2[1] + r2 * math.sin(a)))
    for i in range(7):  # front sprocket, round the front
        a = math.radians(-90 + 180 * i / 6)
        pts.append((x, c1[0] + r1 * math.cos(a), c1[1] + r1 * math.sin(a)))
    pts.append(pts[0])
    return shapes.tube(pts, link, 4, 1, caps=False)


def sprocket(radius, x, teeth=30):
    """Toothed sprocket disc around X."""
    prof = []
    for i in range(teeth * 2):
        a = 2 * math.pi * i / (teeth * 2)
        r = radius if i % 2 == 0 else radius - 0.008
        prof.append((r * math.cos(a), r * math.sin(a)))
    s = shapes.extrude_profile(prof, 0.006, "X")
    return shapes.transform_bm(s, (x, 0, 0))


def drum_hub(side, width, radius, depth=0.05, fins=2):
    """Brake drum on the `side` (+1 right / -1 left) of a spoked hub, with cooling rings."""
    hub = shapes.cylinder(0.036, width, 12, "X")
    for sx in (-1, 1):
        hub = shapes.merge(hub, shapes.cylinder(0.05, 0.008, 16, "X", location=(sx * width * 0.42, 0, 0)))
    xc = side * (width / 2 - depth / 2)
    drum = shapes.cylinder(radius, depth, 20, "X", location=(xc, 0, 0))
    for i in range(fins):
        drum = shapes.merge(drum, shapes.cylinder(radius + 0.006, 0.004, 20, "X", location=(xc - side * (0.008 + i * 0.012), 0, 0)))
    return shapes.merge(hub, drum)


def brake_plate(center, side, width, radius, arm_to):
    """Non-rotating drum backing plate at the axle, with the brake cam arm pointing to `arm_to` (y, z offset)."""
    cx, cy, cz = center
    x = cx + side * (width / 2 + 0.004)
    plate = shapes.cylinder(radius * 0.97, 0.012, 24, "X", location=(x, cy, cz), radius2=radius * 0.9)
    nut = shapes.cylinder(0.018, 0.03, 6, "X", location=(x + side * 0.012, cy, cz))
    boss = shapes.cylinder(0.012, 0.02, 8, "X", location=(x + side * 0.01, cy + arm_to[0] * 0.55, cz + arm_to[1] * 0.55))
    arm = tube([(x + side * 0.016, cy + arm_to[0] * 0.55, cz + arm_to[1] * 0.55),
                (x + side * 0.02, cy + arm_to[0], cz + arm_to[1])], 0.006, 6, 1)
    return shapes.merge(plate, nut, boss), arm


def wheel_set(parent, base, m, radius, tyre_w, tyre_h, spokes="wire", drum=None, discs=(), segs=30,
              rim_mat=None, spoke_mat=None, hub_mat=None, extra=(), spoke_count=36, alloy_count=9):
    """Wheel on its axle node, like bike_parts.wheel but with drum hubs and lighter segment counts.
    drum: (side, radius) for a drum-brake hub."""
    rim_r = radius - tyre_h
    parts = [
        mesh_object(f"{base}_tyre", bp.tyre(radius, tyre_w, tyre_h, rim_r, segs), m["rubber"], parent, 35),
        mesh_object(f"{base}_rim", bp.rim(rim_r, tyre_w * 0.75, segs), rim_mat or m["chrome"], parent, 40),
    ]
    hub_w = 0.12 if drum else 0.08
    if drum:
        side, dr = drum
        parts.append(mesh_object(f"{base}_hub", drum_hub(side, hub_w, dr), hub_mat or m["alloy"], parent, 40))
    else:
        parts.append(mesh_object(f"{base}_hub", bp.hub(0.05, hub_w, 16), hub_mat or m["alloy"], parent, 40))
    if spokes == "wire":
        parts.append(mesh_object(f"{base}_spokes", bp.wire_spokes(rim_r, 0.048, hub_w * 0.9, spoke_count), spoke_mat or m["chrome"], parent))
    else:
        parts.append(mesh_object(f"{base}_spokes", bp.alloy_spokes(rim_r, 0.055, count=alloy_count, split=False, thickness=0.026),
                                 spoke_mat or m["alloy"], parent, 30))
    for i, (x, outer) in enumerate(discs):
        parts.append(mesh_object(f"{base}_disc{i}", bp.disc(outer, outer * 0.64, x=x, segments=32), m["disc"], parent, 30))
        carrier = shapes.cylinder(outer * 0.62, 0.012, 16, "X", location=(x - math.copysign(0.004, x), 0, 0))
        for k in range(5):
            a = 2 * math.pi * k / 5
            carrier = shapes.merge(carrier, shapes.cylinder(0.006, 0.014, 6, "X", location=(x, outer * 0.68 * math.cos(a), outer * 0.68 * math.sin(a))))
        parts.append(mesh_object(f"{base}_carrier{i}", carrier, m["alloy"], parent, 30))
    for name, bm, mat in extra:
        parts.append(mesh_object(f"{base}_{name}", bm, mat, parent, 30))
    return make_lods(join(parts, f"{base}_lod0", parent), base, parent=parent)


def finned_cylinder(base, tilt, barrel_r, length, fins, fin, head_h, round_fins=False):
    """Air-cooled cylinder from `base` along a tilted +Z (tilt about X; negative leans forward).
    fin = (width, depth) for square fins, or radius for round fins.
    Returns (barrel+fins bmesh, head bmesh, rocker-cover bmesh, local->world matrix)."""
    M = _xf(base, (tilt, 0, 0))
    barrel = shapes.cylinder(barrel_r, length, 14, "Z", location=(0, 0, length / 2))
    for i in range(fins):
        z = 0.018 + i * (length - 0.03) / max(fins - 1, 1)
        if round_fins:
            f = shapes.cylinder(fin, 0.007, 20, "Z", location=(0, 0, z))
        else:
            f = shapes.cube((fin[0], fin[1], 0.007), (0, 0, z), bevel=0.012, segments=1)
        barrel = shapes.merge(barrel, f)
    if round_fins:
        head = shapes.cylinder(fin * 0.92, head_h, 20, "Z", location=(0, 0, length + head_h / 2))
        for k in range(3):
            head = shapes.merge(head, shapes.cylinder(fin * 1.02, 0.006, 20, "Z", location=(0, 0, length + 0.012 + k * head_h * 0.32)))
        cover = shapes.cylinder(fin * 0.8, 0.04, 20, "Z", location=(0, 0, length + head_h + 0.02), radius2=fin * 0.65)
    else:
        w, dd = fin
        head = shapes.cube((w * 0.92, dd * 0.92, head_h), (0, 0, length + head_h / 2), bevel=0.014, segments=2)
        for k in range(3):
            head = shapes.merge(head, shapes.cube((w * 1.02, dd * 1.0, 0.006), (0, 0, length + 0.012 + k * head_h * 0.3), bevel=0.01, segments=1))
        cover = shapes.cube((w * 0.78, dd * 0.7, 0.04), (0, 0, length + head_h + 0.02), bevel=0.014, segments=2)
    for bm in (barrel, head, cover):
        _apply(bm, M)
    return barrel, head, cover, M


def muffler_along(start, end, profile, segs=16):
    """Revolve `profile` [(radius, t 0..1)] along the segment start->end."""
    L = (Vector(end) - Vector(start)).length
    bm = shapes.revolve([(r, t * L) for r, t in profile], segs, "Z", cap=True)
    return _along(bm, start, end)


def fender(center, radius, width, start, end, segs, valance=0.0, lip=0.006):
    """Fender arc around an axle (angles in degrees from +Y towards +Z). valance pulls the sides down."""
    w = width / 2
    prof = [(radius - valance, -w - lip), (radius + 0.004, -w * 0.85), (radius + 0.012, -w * 0.4), (radius + 0.014, 0.0),
            (radius + 0.012, w * 0.4), (radius + 0.004, w * 0.85), (radius - valance, w + lip)]
    outer = shapes.revolve_arc(prof, start, end, segs, "X", (0, center[0], center[1]))
    bmesh.ops.solidify(outer, geom=outer.faces[:], thickness=0.004)
    return outer


def side_panel(outline, x, thickness=0.028):
    """Side cover from a (y, z) outline at +-x (pass the sign in x)."""
    bm = shapes.extrude_profile(outline, thickness, "X")
    bm = shapes.transform_bm(bm, (x, 0, 0))
    return bm


def _fork_point(front, axis, x, d):
    return Vector((x, front[0], front[1])) + axis * d


def _handlebar_parts(m, bars_at, bw, brise, bsweep, bar_mat, mirror_w, mirror_stalk, switch=True):
    """Bars, grips, levers, mirrors, switch housings, bar-end weights and cables, in world space."""
    parts = []
    for name, bm, mat in [
        ("bars", bp.handlebar(bw, brise, bsweep), bar_mat),
        ("grips", bp.grips(bw, brise, bsweep), m["rubber"]),
        ("levers", bp.lever_pair(bw, brise, bsweep), m["alloy"]),
        ("mirrors", bp.mirror_pair(mirror_w, 0, mirror_stalk), m["chrome"]),
    ]:
        parts.append(B.world(name, shapes.transform_bm(bm, bars_at), mat))
    bx, by, bz = bars_at
    w = bw / 2
    if switch:
        sw = None
        for sx in (-1, 1):
            s = shapes.cube((0.04, 0.045, 0.04), (bx + sx * (w - 0.155), by - bsweep * 0.95, bz + brise), bevel=0.01, segments=1)
            end = shapes.cylinder(0.019, 0.02, 10, "X", location=(bx + sx * (w + 0.012), by - bsweep, bz + brise))
            sw = _merge_all([sw, s, end])
        parts.append(B.world("switches", sw, m["plastic_black"]))
        mc = shapes.cylinder(0.018, 0.05, 10, "Y", location=(bx + w - 0.19, by - bsweep * 0.85 + 0.02, bz + brise + 0.03))
        parts.append(B.world("master_cyl", mc, m["black_metal"]))
    return parts


def _bar_cables(bars_at, bw, brise, bsweep, down_to):
    """Throttle and clutch cables from the switchgear looping forward and down to `down_to` (y, z)."""
    bx, by, bz = bars_at
    w = bw / 2
    out = []
    for sx, dx in ((1, 0.045), (-1, -0.045), (1, 0.07)):
        a = (bx + sx * (w - 0.17), by - bsweep * 0.9, bz + brise)
        pts = [a, (a[0] - sx * 0.04, a[1] + 0.10, a[2] - 0.01), (dx, by + 0.12, bz - 0.10), (dx * 0.6, down_to[0], down_to[1])]
        out.append(cable(pts))
    return _merge_all(out)


def _footpegs(m, y, z, x, peg_len=0.09):
    pegs = []
    for sx in (-1, 1):
        pegs.append(shapes.cylinder(0.017, peg_len, 10, "X", location=(sx * (x + peg_len / 2 - 0.03), y, z)))
    hangers = []
    for sx in (-1, 1):
        hangers.append(shapes.cube((0.03, 0.05, 0.05), (sx * (x - 0.05), y, z), bevel=0.008))
    return B.world("pegs", _merge_all(pegs), m["rubber"]), B.world("peg_mounts", _merge_all(hangers), m["black_metal"])


# ---------------------------------------------------------------------------------------------------------------
# Workhorse 125: commuter standard. Single downtube frame, forward-inclined single with square fins, upswept
# chrome exhaust, gaitered fork, drum brakes, wire wheels, long flat seat, rear carrier, full chain case.
# ---------------------------------------------------------------------------------------------------------------
def workhorse(bike):
    m = _mats()
    paint = m["paint"]
    root = B.root_node(bike)
    wb, rf, rr = bike["wheelbase"], bike["wheelRadiusFront"], bike["wheelRadiusRear"]
    front = (wb / 2, rf)
    rear = (-wb / 2, rr)
    rake = math.radians(26)
    fork_len = 0.68
    hy, hz = bp.rake_point(front, rake, fork_len)
    axis = Vector((0, -math.sin(rake), math.cos(rake)))
    h = Vector((0, hy, hz))
    pivot = (-0.12, 0.36)
    seat_s = Vector((0, -0.18, 0.795))
    frame = m["frame"]

    body = []
    W = lambda name, bm, mat, smooth=35: body.append(B.world(name, bm, mat, smooth))  # noqa: E731

    # --- frame: steering head, backbone, single downtube splitting into a cradle, seat rails, shock struts ----
    W("steer_head", tube([h + axis * 0.02, h - axis * 0.19], 0.028, 12, 1), frame)
    head_low = h - axis * 0.16
    W("backbone", tube([(0, hy - 0.03, hz - 0.05), (0, hy - 0.20, 0.80), (0, 0.0, 0.77), (0, -0.06, 0.74)], 0.024, 10, 3), frame)
    W("seat_post", tube([(0, -0.06, 0.75), (0, -0.10, 0.55), (0, pivot[0] + 0.02, pivot[1] + 0.06)], 0.02, 10, 2), frame)
    W("downtube", tube([tuple(head_low), (0, head_low.y + 0.06, 0.58), (0, 0.38, 0.36)], 0.024, 10, 3), frame)
    for sx in (-1, 1):
        x = sx * 0.065
        W(f"cradle{sx}", tube([(0, 0.38, 0.36), (x, 0.33, 0.20), (x, 0.10, 0.17), (x, -0.08, 0.21), (x, pivot[0] + 0.02, pivot[1] - 0.02)], 0.016, 8, 2), frame)
        W(f"seat_rail{sx}", tube([(sx * 0.03, -0.05, 0.76), (sx * 0.10, -0.25, 0.75), (sx * 0.10, -0.70, 0.76)], 0.014, 8, 2), frame)
        W(f"strut{sx}", tube([(sx * 0.09, pivot[0] + 0.01, pivot[1] + 0.04), (sx * 0.10, -0.40, 0.62), (sx * 0.10, -0.52, 0.755)], 0.013, 8, 2), frame)
        W(f"pivot_plate{sx}", shapes.cube((0.012, 0.10, 0.14), (sx * 0.085, pivot[0] + 0.02, pivot[1] + 0.02), bevel=0.01), frame)
    W("gusset", shapes.cube((0.02, 0.10, 0.06), (0, hy - 0.10, hz - 0.12), bevel=0.01, rotation=(0.5, 0, 0)), frame)

    # --- engine: crankcase, inclined cylinder with square fins, covers, carb and airbox --------------------------
    W("crankcase", shapes.cube((0.20, 0.32, 0.22), (0, 0.06, 0.33), bevel=0.05, segments=3), m["engine"])
    W("sump", shapes.cube((0.15, 0.20, 0.06), (0, 0.10, 0.21), bevel=0.02), m["engine"])
    W("clutch_cover", shapes.cylinder(0.10, 0.035, 20, "X", location=(0.115, 0.08, 0.33), bevel=0.01), m["alloy"])
    W("clutch_cap", shapes.cylinder(0.04, 0.02, 16, "X", location=(0.14, 0.10, 0.34)), m["alloy"])
    W("kick_start", tube([(0.14, -0.02, 0.36), (0.17, -0.08, 0.40), (0.18, -0.18, 0.37)], 0.009, 6, 2), m["chrome"])
    W("stator_cover", shapes.cylinder(0.088, 0.03, 18, "X", location=(-0.11, 0.10, 0.32), bevel=0.01), m["alloy"])
    W("sprocket_cover", shapes.cube((0.03, 0.12, 0.10), (-0.11, -0.04, 0.35), bevel=0.02), m["black_metal"])
    barrel, cyl_head, cover, M = finned_cylinder((0, 0.13, 0.42), -0.45, 0.05, 0.16, 7, (0.15, 0.14), 0.08)
    W("cylinder", barrel, m["engine"])
    W("cyl_head", cyl_head, m["engine"])
    W("valve_cover", cover, m["alloy"])
    W("plug_cap", tube([M @ Vector((0.08, -0.02, 0.21)), M @ Vector((0.11, -0.05, 0.24)), (0.08, 0.10, 0.70)], 0.009, 6, 2), m["plastic_black"])
    port = M @ Vector((0.0, 0.08, 0.19))
    W("carb", shapes.cylinder(0.03, 0.08, 12, "Y", location=tuple(M @ Vector((0, -0.12, 0.17)))), m["alloy"])
    W("intake", tube([M @ Vector((0, -0.08, 0.17)), M @ Vector((0, -0.20, 0.17)), (0, -0.20, 0.58)], 0.022, 10, 2), m["rubber"])
    W("airbox", shapes.cube((0.17, 0.22, 0.20), (0, -0.25, 0.60), bevel=0.03), m["plastic_black"])
    W("battery", shapes.cube((0.08, 0.10, 0.14), (-0.06, -0.12, 0.62), bevel=0.01), m["plastic_grey"])

    # --- exhaust: chrome header under the engine, upswept muffler on the right with a heat shield --------------
    hdr = [tuple(port), (0.02, port.y + 0.05, port.z - 0.05), (0.05, 0.36, 0.40), (0.08, 0.32, 0.22),
           (0.11, 0.16, 0.15), (0.14, -0.05, 0.19), (0.16, -0.22, 0.27)]
    W("header", tube(hdr, 0.019, 10, 2), m["chrome"])
    W("header_flange", tube([port, port + (M.to_3x3() @ Vector((0, 1, 0))) * 0.014], 0.03, 12, 1), m["steel"])
    mstart, mend = Vector((0.165, -0.22, 0.27)), Vector((0.175, -0.78, 0.50))
    W("muffler", muffler_along(mstart, mend, [(0.024, 0.0), (0.04, 0.08), (0.048, 0.16), (0.048, 0.86), (0.042, 0.93),
                                               (0.02, 0.97), (0.016, 1.03)], 18), m["chrome"])
    shield = shapes.revolve_arc([(0.053, 0.10), (0.055, 0.20), (0.053, 0.30)], -70, 70, 8, "Z")
    W("heat_shield", _along(shield, mstart, mend), m["chrome"])
    W("muffler_mount", tube([(0.10, -0.42, 0.70), (0.15, -0.46, 0.45), (0.17, -0.48, 0.36)], 0.008, 6, 2), m["black_metal"])

    # --- tank with knee pads, cap and badge; long flat seat with piping ------------------------------------------
    tank = shapes.loft([
        (hy - 0.03, shapes.superellipse(0.18, 0.11, 2.6, 22, (0, hz - 0.06))),
        (hy - 0.10, shapes.superellipse(0.30, 0.18, 2.8, 22, (0, hz - 0.07))),
        (0.10, shapes.superellipse(0.34, 0.20, 3.0, 22, (0, 0.855))),
        (-0.02, shapes.superellipse(0.31, 0.16, 3.0, 22, (0, 0.845))),
        (-0.08, shapes.superellipse(0.22, 0.10, 2.8, 22, (0, 0.835))),
    ])
    W("tank", tank, paint)
    W("tank_cap", shapes.cylinder(0.035, 0.014, 18, "Z", location=(0, 0.14, 0.958), bevel=0.004), m["chrome"])
    W("knee_pads", knee_pads(0.03, 0.835, 0.152, 0.13, 0.08, ribs=5, toe=0.12), m["rubber"])
    for sx in (-1, 1):
        W(f"tank_badge{sx}", shapes.transform_bm(shapes.extrude_profile(stadium(0.11, 0.035), 0.006, "X"),
                                                  (sx * 0.168, 0.19, 0.87), (0, 0, sx * 0.1)), m["alloy"])
    cushion, piping = seat([(-0.02, 0.18, 0.06, 0.80), (-0.10, 0.27, 0.095, 0.785), (-0.36, 0.28, 0.10, 0.785),
                            (-0.58, 0.26, 0.095, 0.79), (-0.68, 0.18, 0.07, 0.79)], seams=(-0.36,))
    W("seat", cushion, m["seat"])
    W("seat_piping", piping, m["plastic_grey"])
    W("seat_pan", shapes.cube((0.24, 0.64, 0.02), (0, -0.35, 0.755), bevel=0.008), m["plastic_black"])

    # --- side covers, rear fender, tail lamp, plate, grab rail and carrier ---------------------------------------
    cover_outline = [(-0.06, 0.74), (-0.36, 0.745), (-0.32, 0.66), (-0.20, 0.56), (-0.10, 0.55), (-0.05, 0.62)]
    for sx in (-1, 1):
        W(f"side_cover{sx}", side_panel(cover_outline, sx * 0.125), paint)
        W(f"cover_badge{sx}", shapes.cube((0.004, 0.10, 0.025), (sx * 0.14, -0.20, 0.66), bevel=0.002), m["chrome"])
    W("rear_fender", fender(rear, rr + 0.035, 0.13, 55, 160, 10), paint)
    W("fender_inner", shapes.cube((0.12, 0.30, 0.01), (0, -0.62, 0.74), bevel=0.004), m["plastic_black"])
    W("tail_lamp", shapes.cube((0.13, 0.06, 0.07), (0, -0.95, 0.66), bevel=0.018, segments=2), m["tail_lamp"])
    W("tail_base", shapes.cube((0.14, 0.05, 0.08), (0, -0.91, 0.66), bevel=0.012), m["chrome"])
    W("plate_bracket", shapes.cube((0.04, 0.10, 0.012), (0, -0.92, 0.58)), m["black_metal"])
    W("plate", shapes.cube((0.18, 0.006, 0.11), (0, -0.96, 0.52), bevel=0.004, rotation=(-0.15, 0, 0)), m["plate"])
    W("reflector", shapes.cylinder(0.02, 0.008, 12, "Y", location=(0, -0.965, 0.45)), m["reflector"])
    W("tail_stay", shapes.cube((0.05, 0.012, 0.30), (0, -0.925, 0.58), bevel=0.004), m["black_metal"])
    for sx in (-1, 1):
        st, lens = blinker((sx * 0.07, -0.90, 0.66), sx, 0.09, rear=True)
        W(f"rear_blinker_stalk{sx}", st, m["black_metal"])
        W(f"rear_blinker{sx}", lens, m["amber"])
    rail = [(-0.12, -0.42, 0.80), (-0.13, -0.62, 0.81), (-0.10, -0.70, 0.81), (0.10, -0.70, 0.81), (0.13, -0.62, 0.81), (0.12, -0.42, 0.80)]
    W("grab_rail", tube(rail, 0.011, 8, 2), m["chrome"])
    carrier = [tube([(-0.11, -0.66, 0.84), (-0.11, -0.92, 0.84), (0.11, -0.92, 0.84), (0.11, -0.66, 0.84)], 0.008, 6, 2)]
    for y in (-0.72, -0.79, -0.86):
        carrier.append(tube([(-0.11, y, 0.84), (0.11, y, 0.84)], 0.006, 6, 1))
    for sx in (-1, 1):
        carrier.append(tube([(sx * 0.11, -0.66, 0.84), (sx * 0.12, -0.64, 0.81)], 0.007, 6, 1))
        carrier.append(tube([(sx * 0.11, -0.92, 0.84), (sx * 0.10, -0.88, 0.72)], 0.007, 6, 1))
    W("carrier", _merge_all(carrier), m["black_metal"])

    # --- controls, pegs, stands -----------------------------------------------------------------------------------
    pegs, mounts = _footpegs(m, 0.02, 0.30, 0.19)
    body += [pegs, mounts]
    W("pillion_pegs", _merge_all([shapes.cylinder(0.014, 0.07, 8, "X", location=(sx * 0.17, -0.40, 0.36)) for sx in (-1, 1)]), m["rubber"])
    W("gear_lever", tube([(-0.12, 0.00, 0.36), (-0.17, 0.06, 0.33), (-0.19, 0.17, 0.32)], 0.008, 6, 2), m["black_metal"])
    W("brake_pedal", tube([(0.12, -0.02, 0.30), (0.17, 0.08, 0.27), (0.18, 0.16, 0.28)], 0.008, 6, 2), m["black_metal"])
    W("centre_stand", tube([(-0.10, -0.10, 0.20), (-0.11, -0.16, 0.05), (0.11, -0.16, 0.05), (0.10, -0.10, 0.20)], 0.011, 8, 2), m["black_metal"])
    W("side_stand", tube([(-0.09, -0.02, 0.20), (-0.20, -0.10, 0.04)], 0.01, 6, 1), m["black_metal"])
    W("horn", shapes.cylinder(0.035, 0.03, 14, "Y", location=(0, 0.40, 0.50)), m["black_metal"])
    W("wiring", cable([(0.04, hy - 0.06, hz - 0.10), (0.06, 0.18, 0.76), (0.06, -0.10, 0.74)], 0.006), m["plastic_black"])
    B.finish(body, "body", root)

    # --- fork: stanchions, clamps, headlamp with chrome bezel and visor, speedo, bars ------------------------------
    fork = B.node("fork", (0, hy, hz), bp.fork_frame(rake), root)
    fp = []
    spread = 0.085
    for sx in (-1, 1):
        fp.append(B.world(f"stanchion{sx}", tube([_fork_point(front, axis, sx * spread, fork_len + 0.02),
                                                  _fork_point(front, axis, sx * spread, fork_len - 0.22)], 0.016, 10, 1), m["chrome"]))
        fp.append(B.world(f"fork_cap{sx}", shapes.transform_bm(shapes.cylinder(0.02, 0.02, 10, "Z"),
                                                                _fork_point(front, axis, sx * spread, fork_len + 0.03), (rake, 0, 0)), m["chrome"]))
        ear = [_fork_point(front, axis, sx * spread, fork_len - 0.05), _fork_point(front, axis, sx * 0.11, fork_len - 0.09) + Vector((0, 0.10, 0))]
        fp.append(B.world(f"lamp_ear{sx}", tube(ear, 0.012, 8, 1), m["black_metal"]))
    fp.append(B.world("clamp_top", shapes.cube((0.22, 0.07, 0.03), (0, hy - 0.01, hz - 0.005), bevel=0.01, rotation=(rake, 0, 0)), m["black_metal"]))
    bc = h - axis * 0.17
    fp.append(B.world("clamp_bottom", shapes.cube((0.22, 0.07, 0.04), tuple(bc), bevel=0.012, rotation=(rake, 0, 0)), m["black_metal"]))
    lamp_c = _fork_point(front, axis, 0, fork_len - 0.10) + Vector((0, 0.15, 0))
    shell, bezel, lens = round_lamp(lamp_c, 0.085, 0.09, (-0.05, 0, 0))
    fp.append(B.world("lamp_shell", shell, paint))
    fp.append(B.world("lamp_bezel", bezel, m["chrome"]))
    fp.append(B.world("lamp_lens", lens, m["lamp"]))
    visor = shapes.revolve_arc([(0.092, -0.02), (0.096, 0.02), (0.094, 0.05)], -75, 75, 10, "Y", tuple(lamp_c))
    fp.append(B.world("visor", visor, paint))
    for sx in (-1, 1):
        st, bl = blinker((sx * 0.10, lamp_c.y - 0.06, lamp_c.z + 0.02), sx, 0.08)
        fp.append(B.world(f"blinker_stalk{sx}", st, m["black_metal"]))
        fp.append(B.world(f"blinker{sx}", bl, m["amber"]))
    cup, face = gauge((0, hy + 0.02, hz + 0.07), 0.06, 0.06, 0.55)
    fp.append(B.world("speedo", cup, m["chrome"]))
    fp.append(B.world("speedo_face", face, m["gauge"]))
    fp.append(B.world("idiot_lights", shapes.cube((0.10, 0.03, 0.025), (0, hy - 0.04, hz + 0.045), bevel=0.008, rotation=(0.5, 0, 0)), m["plastic_black"]))
    bars_at = (0, hy - 0.03, hz + 0.05)
    bw, brise, bsweep = 0.70, 0.03, 0.08
    fp += _handlebar_parts(m, bars_at, bw, brise, bsweep, m["chrome"], 0.46, 0.22)
    fp.append(B.world("bar_clamp", shapes.cube((0.10, 0.04, 0.03), (0, hy - 0.03, hz + 0.035), bevel=0.008), m["chrome"]))
    fp.append(B.world("cables", _bar_cables(bars_at, bw, brise, bsweep, (hy - 0.05, hz - 0.22)), m["plastic_black"]))
    fp.append(B.world("speedo_cable", cable([(0.03, hy + 0.01, hz + 0.04), (0.06, hy + 0.10, hz - 0.10), (0.07, hy + 0.20, hz - 0.30)]), m["plastic_black"]))
    B.finish(fp, "fork", fork)

    # --- fork lower: alloy sliders, rubber gaiters, fender with stays, drum backing plate -----------------------
    lower = B.node("fork_lower", (0, hy, hz), bp.fork_frame(rake), fork)
    lp = []
    for sx in (-1, 1):
        a = _fork_point(front, axis, sx * spread, -0.03)
        lp.append(B.world(f"slider{sx}", tube([a, _fork_point(front, axis, sx * spread, 0.28)], 0.025, 12, 1), m["alloy"]))
        lp.append(B.world(f"axle_clamp{sx}", shapes.cube((0.04, 0.06, 0.05), tuple(_fork_point(front, axis, sx * spread, 0.0)), bevel=0.01, rotation=(rake, 0, 0)), m["alloy"]))
        g = gaiter(0.20, 0.02, 0.027, 5)
        lp.append(B.world(f"gaiter{sx}", _along(g, _fork_point(front, axis, sx * spread, 0.28), _fork_point(front, axis, sx * spread, 0.50)), m["rubber"]))
    lp.append(B.world("fender", fender(front, rf + 0.03, 0.11, 15, 150, 10), paint))
    for sx in (-1, 1):
        stay = [(sx * 0.07, front[0] + 0.24, front[1] + 0.14), (sx * 0.08, front[0] + 0.03, front[1] + 0.02), (sx * 0.07, front[0] - 0.20, front[1] + 0.22)]
        lp.append(B.world(f"fender_stay{sx}", tube(stay, 0.005, 6, 2), m["chrome"]))
    plate, arm = brake_plate((0, front[0], front[1]), 1, 0.12, 0.072, (-0.02, 0.09))
    lp.append(B.world("brake_plate", plate, m["alloy"]))
    lp.append(B.world("brake_arm", arm, m["black_metal"]))
    lp.append(B.world("brake_cable", cable([(0.08, front[0] - 0.02, front[1] + 0.09), (0.10, front[0] - 0.06, front[1] + 0.30),
                                             tuple(_fork_point(front, axis, 0.10, 0.48))]), m["plastic_black"]))
    B.finish(lp, "fork_lower", lower)
    wheel_f = B.node("wheel_F", (0, front[0], front[1]), (0, 0, 0), lower)
    wheel_set(wheel_f, "wheel_F", m, rf, 0.075, 0.07, spokes="wire", drum=(1, 0.065))

    # --- swingarm: box-section arms, twin chrome shocks, chain and full chain case, rear drum -------------------
    arm_n = B.node("swingarm", (0, pivot[0], pivot[1]), (0, 0, 0), root)
    ap = []
    for sx in (-1, 1):
        x = sx * 0.105
        ap.append(B.world(f"arm{sx}", shapes.loft([
            (pivot[0], shapes.superellipse(0.03, 0.05, 4, 10, (x, pivot[1]))),
            (rear[0] + 0.03, shapes.superellipse(0.026, 0.04, 4, 10, (x, rear[1]))),
        ]), m["black_metal"]))
        ap.append(B.world(f"axle_adj{sx}", shapes.cube((0.012, 0.05, 0.03), (sx * 0.105, rear[0] - 0.01, rear[1]), bevel=0.004), m["chrome"]))
        sb, ss = coil_shock((sx * 0.11, rear[0] + 0.08, rear[1] + 0.05), (sx * 0.11, -0.52, 0.755), 0.016, 0.026, 7, spring_mat_cover=True)
        ap.append(B.world(f"shock{sx}", sb, m["chrome"]))
        ap.append(B.world(f"spring{sx}", ss, m["spring"]))
    ap.append(B.world("pivot_tube", shapes.cylinder(0.022, 0.21, 12, "X", location=(0, pivot[0], pivot[1])), m["black_metal"]))
    ap.append(B.world("cross", shapes.cube((0.19, 0.03, 0.03), (0, pivot[0] - 0.10, pivot[1] - 0.005), bevel=0.008), m["black_metal"]))
    fs = (pivot[0] + 0.08, pivot[1] - 0.01)
    ap.append(B.world("chain", chain_loop(-0.075, fs, 0.04, rear, 0.085), m["black_metal"]))
    # full chain case: upper and lower covers wrapping the chain
    case = shapes.loft([
        (fs[0] + 0.05, shapes.superellipse(0.035, 0.12, 3.5, 12, (-0.085, fs[1]))),
        (fs[0] - 0.10, shapes.superellipse(0.035, 0.13, 3.5, 12, (-0.085, fs[1] - 0.005))),
        (rear[0] + 0.02, shapes.superellipse(0.035, 0.21, 3.5, 12, (-0.085, rear[1]))),
        (rear[0] - 0.09, shapes.superellipse(0.03, 0.12, 3.5, 12, (-0.085, rear[1]))),
    ])
    ap.append(B.world("chain_case", case, m["black_metal"]))
    ap.append(B.world("chain_adjuster", shapes.cylinder(0.025, 0.012, 10, "X", location=(-0.098, rear[0], rear[1])), m["chrome"]))
    plate, arm = brake_plate((0, rear[0], rear[1]), 1, 0.12, 0.072, (0.08, 0.04))
    ap.append(B.world("brake_plate", plate, m["alloy"]))
    ap.append(B.world("brake_arm", arm, m["black_metal"]))
    ap.append(B.world("brake_rod", tube([(0.085, rear[0] + 0.08, rear[1] + 0.04), (0.11, pivot[0] + 0.05, pivot[1] - 0.06)], 0.004, 5, 1), m["steel"]))
    B.finish(ap, "swingarm", arm_n)
    wheel_r = B.node("wheel_R", (0, rear[0], rear[1]), (0, 0, 0), arm_n)
    wheel_set(wheel_r, "wheel_R", m, rr, 0.09, 0.075, spokes="wire", drum=(1, 0.07),
              extra=[("sprocket", sprocket(0.085, -0.075, 24), m["alloy"])])

    # --- sockets --------------------------------------------------------------------------------------------------
    B.socket("seat", tuple(seat_s), root)
    grip_y, grip_z = bars_at[1] - bsweep, bars_at[2] + brise
    B.socket("hand_L", (-bw / 2 + 0.06, grip_y, grip_z), fork)
    B.socket("hand_R", (bw / 2 - 0.06, grip_y, grip_z), fork)
    B.socket("foot_L", (-0.19, 0.02, 0.30), root)
    B.socket("foot_R", (0.19, 0.02, 0.30), root)
    B.socket("exhaust", tuple(mend + (mend - mstart).normalized() * 0.03), root)
    B.socket("headlight", tuple(lamp_c + Vector((0, 0.03, 0))), fork)
    B.socket("taillight", (0, -0.985, 0.66), root)
    B.nitro_upgrades(root, (-0.20, -0.50, 0.55), m)
    return root



# ---------------------------------------------------------------------------------------------------------------
# Thumper 350: classic single. Upright long-stroke single with round fins, polished timing and primary covers,
# teardrop tank with knee grips and pinstripes, headlamp nacelle with pilot lamps, sprung solo saddle with a
# separate pillion pad, deep valanced fenders, long tapered peashooter silencer, drum brakes, wire wheels.
# ---------------------------------------------------------------------------------------------------------------
def thumper(bike):
    m = _mats()
    paint = m["paint"]
    gold = materials.pbr("M_pinstripe", (0.8, 0.55, 0.15), metallic=1.0, roughness=0.3)
    root = B.root_node(bike)
    wb, rf, rr = bike["wheelbase"], bike["wheelRadiusFront"], bike["wheelRadiusRear"]
    front = (wb / 2, rf)
    rear = (-wb / 2, rr)
    rake = math.radians(27)
    fork_len = 0.67
    hy, hz = bp.rake_point(front, rake, fork_len)
    axis = Vector((0, -math.sin(rake), math.cos(rake)))
    h = Vector((0, hy, hz))
    pivot = (-0.20, 0.36)
    seat_s = Vector((0, -0.20, 0.81))
    frame = m["frame"]

    body = []
    W = lambda name, bm, mat, smooth=35: body.append(B.world(name, bm, mat, smooth))  # noqa: E731

    # --- frame: single downtube into a duplex cradle, backbone, seat post, rear subframe ------------------------
    W("steer_head", tube([h + axis * 0.02, h - axis * 0.20], 0.03, 12, 1), frame)
    head_low = h - axis * 0.17
    W("backbone", tube([(0, hy - 0.03, hz - 0.05), (0, hy - 0.22, 0.82), (0, -0.05, 0.79), (0, -0.12, 0.76)], 0.026, 10, 3), frame)
    W("seat_post", tube([(0, -0.12, 0.77), (0, -0.16, 0.58), (0, pivot[0] + 0.02, pivot[1] + 0.06)], 0.022, 10, 2), frame)
    W("downtube", tube([tuple(head_low), (0, head_low.y + 0.04, 0.58), (0, 0.40, 0.40)], 0.026, 10, 3), frame)
    for sx in (-1, 1):
        x = sx * 0.07
        W(f"cradle{sx}", tube([(0, 0.40, 0.40), (x, 0.36, 0.22), (x, 0.16, 0.15), (x, -0.12, 0.17), (x, pivot[0] + 0.02, pivot[1] - 0.03)], 0.017, 8, 2), frame)
        W(f"seat_rail{sx}", tube([(sx * 0.03, -0.12, 0.77), (sx * 0.10, -0.32, 0.72), (sx * 0.10, -0.82, 0.70)], 0.014, 8, 2), frame)
        W(f"strut{sx}", tube([(sx * 0.09, pivot[0] + 0.01, pivot[1] + 0.04), (sx * 0.10, -0.50, 0.62), (sx * 0.10, -0.58, 0.715)], 0.014, 8, 2), frame)
        W(f"pivot_plate{sx}", shapes.cube((0.012, 0.12, 0.15), (sx * 0.085, pivot[0] + 0.02, pivot[1] + 0.02), bevel=0.01), frame)

    # --- engine: black crankcase, finned barrel, polished timing and primary covers, pushrod tube ---------------
    W("crankcase", shapes.cube((0.19, 0.36, 0.22), (0, 0.02, 0.33), bevel=0.06, segments=3), m["black_metal"])
    W("gearbox", shapes.cube((0.17, 0.16, 0.18), (0, -0.17, 0.36), bevel=0.04), m["black_metal"])
    timing = shapes.transform_bm(shapes.extrude_profile(stadium(0.26, 0.17, 8), 0.035, "X"), (0.112, 0.04, 0.36), (-0.35, 0, 0))
    W("timing_cover", timing, m["alloy"])
    W("timing_boss", shapes.cylinder(0.035, 0.02, 14, "X", location=(0.135, 0.08, 0.37)), m["chrome"])
    W("primary_case", shapes.transform_bm(shapes.extrude_profile(stadium(0.40, 0.18, 8, (-0.05, 0.33)), 0.05, "X"), (-0.12, 0, 0)), m["chrome"])
    W("primary_cap", shapes.cylinder(0.04, 0.012, 14, "X", location=(-0.15, -0.16, 0.33)), m["alloy"])
    barrel, cyl_head, cover, M = finned_cylinder((0, 0.08, 0.44), -0.10, 0.062, 0.21, 9, 0.095, 0.085, round_fins=True)
    W("cylinder", barrel, m["engine"])
    W("cyl_head", cyl_head, m["engine"])
    W("rocker_box", cover, m["alloy"])
    W("pushrod_tube", tube([(0.10, 0.03, 0.44), M @ Vector((0.10, -0.04, 0.27))], 0.012, 8, 1), m["chrome"])
    W("plug_cap", tube([M @ Vector((0.0, 0.06, 0.25)), M @ Vector((0.0, 0.10, 0.30)), (0.05, hy - 0.05, 0.82)], 0.008, 6, 2), m["plastic_black"])
    port = M @ Vector((0.0, 0.085, 0.245))
    W("carb", shapes.cylinder(0.032, 0.09, 12, "Y", location=tuple(M @ Vector((0.0, -0.14, 0.23)))), m["alloy"])
    W("intake", tube([M @ Vector((0, -0.09, 0.23)), M @ Vector((0, -0.24, 0.22)), (0, -0.30, 0.60)], 0.024, 10, 2), m["rubber"])
    W("air_filter", shapes.cylinder(0.075, 0.10, 18, "X", location=(0, -0.32, 0.60)), m["black_metal"])

    # --- peashooter exhaust: header bend down the front, long tapered silencer on the right ---------------------
    hdr = [tuple(port), (0.02, port.y + 0.06, port.z - 0.05), (0.07, 0.36, 0.48), (0.10, 0.33, 0.28),
           (0.13, 0.20, 0.19), (0.15, 0.02, 0.20), (0.16, -0.14, 0.24)]
    W("header", tube(hdr, 0.02, 10, 2), m["chrome"])
    W("header_nut", tube([port, port + (M.to_3x3() @ Vector((0, 1, 0))) * 0.02], 0.032, 12, 1), m["chrome"])
    mstart, mend = Vector((0.16, -0.14, 0.24)), Vector((0.165, -1.02, 0.34))
    W("silencer", muffler_along(mstart, mend, [(0.022, 0.0), (0.03, 0.04), (0.04, 0.20), (0.046, 0.55), (0.044, 0.80),
                                                (0.034, 0.93), (0.02, 0.985), (0.02, 1.0)], 18), m["chrome"])
    W("silencer_bracket", tube([(0.10, -0.55, 0.62), (0.15, -0.60, 0.42), (0.165, -0.62, 0.33)], 0.008, 6, 2), m["chrome"])
    W("crash_guard", _merge_all([tube([(sx * 0.05, 0.42, 0.62), (sx * 0.20, 0.40, 0.52), (sx * 0.22, 0.37, 0.34), (sx * 0.07, 0.32, 0.22)], 0.012, 8, 2)
                                 for sx in (-1, 1)]), m["chrome"])

    # --- teardrop tank: knee grips, pinstripes, filler cap, badge ----------------------------------------------
    tank_secs = [(hy - 0.02, 0.14, 0.10, 0.90), (0.30, 0.28, 0.18, 0.905), (0.16, 0.36, 0.22, 0.895), (0.0, 0.35, 0.20, 0.88),
                 (-0.12, 0.27, 0.15, 0.865), (-0.19, 0.15, 0.08, 0.86)]
    W("tank", shapes.loft([(y, shapes.superellipse(w, hh, 2.5, 24, (0, zc))) for y, w, hh, zc in tank_secs]), paint)
    k = 0.707 ** (2 / 2.5)
    stripes = []
    for sx in (-1, 1):
        stripes.append(tube([(sx * (w / 2) * k * 1.012, y, zc + (hh / 2) * k * 0.5) for y, w, hh, zc in tank_secs[1:-1]], 0.003, 4, 3))
    W("pinstripes", _merge_all(stripes), gold)
    W("knee_grips", knee_pads(0.0, 0.87, 0.168, 0.12, 0.09, ribs=6, toe=0.08), m["rubber"])
    W("tank_cap", shapes.cylinder(0.04, 0.018, 18, "Z", location=(0, 0.14, 1.003), bevel=0.005), m["chrome"])
    for sx in (-1, 1):
        W(f"tank_badge{sx}", shapes.transform_bm(shapes.extrude_profile(stadium(0.10, 0.05), 0.006, "X"),
                                                  (sx * 0.178, 0.18, 0.905), (0, 0, 0)), m["chrome"])

    # --- sprung solo saddle, springs, separate pillion pad ------------------------------------------------------
    cushion, piping = seat([(-0.07, 0.12, 0.045, 0.805), (-0.14, 0.22, 0.075, 0.80), (-0.27, 0.30, 0.085, 0.805),
                            (-0.35, 0.29, 0.08, 0.815), (-0.39, 0.22, 0.06, 0.82)], seams=(-0.22,))
    W("saddle", cushion, m["seat"])
    W("saddle_piping", piping, m["plastic_grey"])
    W("saddle_pan", shapes.cube((0.26, 0.30, 0.012), (0, -0.25, 0.77), bevel=0.005), m["black_metal"])
    springs = []
    for sx in (-1, 1):
        springs.append(shapes.helix(0.024, 0.085, 6, 0.004, 6, 4, location=(sx * 0.09, -0.34, 0.685)))
    W("saddle_springs", _merge_all(springs), m["spring"])
    W("saddle_nose_mount", tube([(0, -0.07, 0.80), (0, -0.09, 0.77)], 0.012, 8, 1), m["chrome"])
    pcush, ppipe = seat([(-0.47, 0.16, 0.05, 0.775), (-0.52, 0.22, 0.07, 0.775), (-0.64, 0.22, 0.07, 0.775), (-0.70, 0.16, 0.05, 0.775)])
    W("pillion", pcush, m["seat"])
    W("pillion_piping", ppipe, m["plastic_grey"])
    W("pillion_frame", tube([(-0.10, -0.45, 0.735), (-0.10, -0.74, 0.735), (0.10, -0.74, 0.735), (0.10, -0.45, 0.735)], 0.009, 6, 2), m["chrome"])

    # --- toolbox and battery box, valanced rear fender, round tail lamp, plate, blinkers ------------------------
    box = [(-0.08, 0.74), (-0.40, 0.70), (-0.40, 0.62), (-0.30, 0.52), (-0.14, 0.52), (-0.08, 0.60)]
    for sx in (-1, 1):
        W(f"side_box{sx}", side_panel(box, sx * 0.125, 0.06), paint)
        W(f"box_latch{sx}", shapes.cylinder(0.016, 0.01, 12, "X", location=(sx * 0.158, -0.24, 0.65)), m["chrome"])
    W("rear_fender", fender(rear, rr + 0.05, 0.17, 35, 165, 12, valance=0.035), paint)
    for sx in (-1, 1):
        W(f"fender_stay{sx}", tube([(sx * 0.10, -0.82, 0.70), (sx * 0.10, -0.95, 0.55), (sx * 0.095, -1.00, 0.45)], 0.007, 6, 2), m["chrome"])
    lamp_y, lamp_z = rear[0] + (rr + 0.06) * math.cos(math.radians(138)), rear[1] + (rr + 0.06) * math.sin(math.radians(138))
    W("tail_lamp", shapes.cylinder(0.042, 0.05, 16, "Y", location=(0, lamp_y - 0.01, lamp_z + 0.03), radius2=0.036), m["tail_lamp"])
    W("tail_housing", shapes.cylinder(0.048, 0.03, 16, "Y", location=(0, lamp_y + 0.025, lamp_z + 0.03)), m["chrome"])
    W("plate", shapes.cube((0.18, 0.006, 0.11), (0, lamp_y - 0.06, lamp_z - 0.10), bevel=0.004, rotation=(-0.5, 0, 0)), m["plate"])
    for sx in (-1, 1):
        st, lens = blinker((sx * 0.10, -0.80, 0.69), sx, 0.07, rear=True, lens_r=0.022)
        W(f"rear_blinker_stalk{sx}", st, m["chrome"])
        W(f"rear_blinker{sx}", lens, m["amber"])

    # --- controls, pegs, stands, horn -------------------------------------------------------------------------
    pegs, mounts = _footpegs(m, 0.0, 0.31, 0.19)
    body += [pegs, mounts]
    W("pillion_pegs", _merge_all([shapes.cylinder(0.014, 0.07, 8, "X", location=(sx * 0.17, -0.48, 0.38)) for sx in (-1, 1)]), m["rubber"])
    W("gear_lever", tube([(-0.12, -0.08, 0.36), (-0.17, 0.02, 0.33), (-0.19, 0.12, 0.33)], 0.008, 6, 2), m["chrome"])
    W("brake_pedal", tube([(0.12, -0.06, 0.30), (0.17, 0.04, 0.27), (0.18, 0.12, 0.28)], 0.008, 6, 2), m["chrome"])
    W("kick_start", tube([(0.14, -0.16, 0.40), (0.17, -0.22, 0.45), (0.18, -0.32, 0.43)], 0.009, 6, 2), m["chrome"])
    W("centre_stand", tube([(-0.10, -0.16, 0.18), (-0.11, -0.22, 0.03), (0.11, -0.22, 0.03), (0.10, -0.16, 0.18)], 0.012, 8, 2), m["black_metal"])
    W("horn", shapes.cylinder(0.04, 0.03, 14, "Y", location=(-0.06, 0.44, 0.56)), m["chrome"])
    W("wiring", cable([(0.04, hy - 0.06, hz - 0.12), (0.06, 0.18, 0.79), (0.06, -0.10, 0.76)], 0.006), m["plastic_black"])
    B.finish(body, "body", root)

    # --- fork: headlamp nacelle with pilot lamps and speedo, painted shrouds, chrome stanchions, bars ----------
    fork = B.node("fork", (0, hy, hz), bp.fork_frame(rake), root)
    fp = []
    spread = 0.09
    for sx in (-1, 1):
        fp.append(B.world(f"shroud{sx}", tube([_fork_point(front, axis, sx * spread, fork_len - 0.06),
                                               _fork_point(front, axis, sx * spread, fork_len - 0.21)], 0.034, 12, 1), paint))
        fp.append(B.world(f"stanchion{sx}", tube([_fork_point(front, axis, sx * spread, fork_len - 0.21),
                                                  _fork_point(front, axis, sx * spread, fork_len - 0.34)], 0.018, 10, 1), m["chrome"]))
    fp.append(B.world("clamp_top", shapes.cube((0.24, 0.08, 0.025), (0, hy - 0.005, hz + 0.0), bevel=0.01, rotation=(rake, 0, 0)), m["chrome"]))
    bc = h - axis * 0.215
    fp.append(B.world("clamp_bottom", shapes.cube((0.26, 0.08, 0.04), tuple(bc), bevel=0.012, rotation=(rake, 0, 0)), m["black_metal"]))
    nc = _fork_point(front, axis, 0, fork_len - 0.08)
    nacelle = shapes.loft([
        (nc.y - 0.12, shapes.superellipse(0.20, 0.10, 2.4, 22, (0, nc.z + 0.03))),
        (nc.y - 0.06, shapes.superellipse(0.27, 0.17, 2.6, 22, (0, nc.z + 0.01))),
        (nc.y + 0.06, shapes.superellipse(0.27, 0.19, 2.6, 22, (0, nc.z - 0.01))),
        (nc.y + 0.13, shapes.superellipse(0.235, 0.19, 2.4, 22, (0, nc.z - 0.02))),
    ])
    fp.append(B.world("nacelle", nacelle, paint))
    lamp_c = Vector((0, nc.y + 0.13, nc.z - 0.02))
    shell, bezel, lens = round_lamp(lamp_c, 0.088, 0.02, (-0.04, 0, 0))
    fp.append(B.world("lamp_bezel", bezel, m["chrome"]))
    fp.append(B.world("lamp_lens", lens, m["lamp"]))
    for sx in (-1, 1):
        pc = Vector((sx * 0.125, nc.y + 0.06, nc.z - 0.02))
        fp.append(B.world(f"pilot{sx}", shapes.cylinder(0.028, 0.05, 14, "Y", location=tuple(pc)), m["chrome"]))
        fp.append(B.world(f"pilot_lens{sx}", shapes.cylinder(0.022, 0.006, 14, "Y", location=tuple(pc + Vector((0, 0.026, 0)))), m["lamp"]))
        st, bl = blinker((sx * 0.13, nc.y - 0.04, nc.z - 0.05), sx, 0.07, lens_r=0.022)
        fp.append(B.world(f"blinker_stalk{sx}", st, m["chrome"]))
        fp.append(B.world(f"blinker{sx}", bl, m["amber"]))
    cup, face = gauge((0, nc.y + 0.0, nc.z + 0.095), 0.055, 0.04, 0.45)
    fp.append(B.world("speedo", cup, m["chrome"]))
    fp.append(B.world("speedo_face", face, m["gauge"]))
    fp.append(B.world("ammeter", shapes.cylinder(0.018, 0.012, 12, "Z", location=(0, nc.y - 0.08, nc.z + 0.07)), m["chrome"]))
    bars_at = (0, hy - 0.07, hz + 0.028)
    bw, brise, bsweep = 0.70, 0.055, 0.12
    fp += _handlebar_parts(m, bars_at, bw, brise, bsweep, m["chrome"], 0.44, 0.20)
    for sx in (-1, 1):
        fp.append(B.world(f"riser{sx}", shapes.cylinder(0.016, 0.04, 10, "Z", location=(sx * 0.07, hy - 0.06, hz + 0.01)), m["chrome"]))
    fp.append(B.world("cables", _bar_cables(bars_at, bw, brise, bsweep, (hy - 0.05, hz - 0.22)), m["plastic_black"]))
    B.finish(fp, "fork", fork)

    # --- fork lower: sliders, valanced front fender with stays, big front drum plate --------------------------
    lower = B.node("fork_lower", (0, hy, hz), bp.fork_frame(rake), fork)
    lp = []
    for sx in (-1, 1):
        lp.append(B.world(f"slider{sx}", tube([_fork_point(front, axis, sx * spread, -0.03), _fork_point(front, axis, sx * spread, 0.36)],
                                              0.027, 12, 1), m["black_metal"]))
        lp.append(B.world(f"slider_cap{sx}", tube([_fork_point(front, axis, sx * spread, 0.35), _fork_point(front, axis, sx * spread, 0.38)],
                                                  0.03, 12, 1), m["chrome"]))
    lp.append(B.world("fender", fender(front, rf + 0.04, 0.15, 5, 160, 12, valance=0.03), paint))
    for sx in (-1, 1):
        for ang in (25, 150):
            a = math.radians(ang)
            top = (sx * 0.08, front[0] + (rf + 0.035) * math.cos(a), front[1] + (rf + 0.035) * math.sin(a))
            lp.append(B.world(f"fender_stay{sx}{ang}", tube([top, (sx * 0.093, front[0] + 0.01, front[1] + 0.03)], 0.006, 6, 1), m["chrome"]))
        lp.append(B.world(f"fender_bridge{sx}", tube([(sx * 0.09, front[0] + 0.10, front[1] + 0.32), tuple(_fork_point(front, axis, sx * spread, 0.30))], 0.006, 6, 1), m["chrome"]))
    plate, arm = brake_plate((0, front[0], front[1]), 1, 0.12, 0.085, (-0.03, 0.10))
    lp.append(B.world("brake_plate", plate, m["alloy"]))
    lp.append(B.world("brake_arm", arm, m["chrome"]))
    lp.append(B.world("brake_cable", cable([(0.08, front[0] - 0.03, front[1] + 0.10), (0.11, front[0] - 0.08, front[1] + 0.32),
                                             tuple(_fork_point(front, axis, 0.12, 0.45))]), m["plastic_black"]))
    B.finish(lp, "fork_lower", lower)
    wheel_f = B.node("wheel_F", (0, front[0], front[1]), (0, 0, 0), lower)
    wheel_set(wheel_f, "wheel_F", m, rf, 0.085, 0.08, spokes="wire", drum=(1, 0.08))

    # --- swingarm: round tubes, shrouded twin shocks, chain and chain guard, rear drum -------------------------
    arm_n = B.node("swingarm", (0, pivot[0], pivot[1]), (0, 0, 0), root)
    ap = []
    for sx in (-1, 1):
        ap.append(B.world(f"arm{sx}", tube([(sx * 0.10, pivot[0], pivot[1]), (sx * 0.105, rear[0] - 0.02, rear[1])], 0.02, 10, 1), m["black_metal"]))
        sb, ss = coil_shock((sx * 0.115, rear[0] + 0.07, rear[1] + 0.05), (sx * 0.11, -0.58, 0.715), 0.017, 0.027, 6, spring_mat_cover=True)
        ap.append(B.world(f"shock{sx}", sb, m["chrome"]))
        ap.append(B.world(f"spring{sx}", ss, m["spring"]))
    ap.append(B.world("pivot_tube", shapes.cylinder(0.024, 0.22, 12, "X", location=(0, pivot[0], pivot[1])), m["black_metal"]))
    ap.append(B.world("cross", tube([(-0.10, pivot[0] - 0.12, pivot[1] - 0.005), (0.10, pivot[0] - 0.12, pivot[1] - 0.005)], 0.015, 8, 1), m["black_metal"]))
    fs = (pivot[0] + 0.10, pivot[1] - 0.01)
    ap.append(B.world("chain", chain_loop(-0.08, fs, 0.045, rear, 0.09), m["black_metal"]))
    guard = shapes.loft([
        (fs[0], shapes.superellipse(0.03, 0.025, 3, 8, (-0.085, fs[1] + 0.06))),
        (rear[0] + 0.12, shapes.superellipse(0.04, 0.03, 3, 8, (-0.085, rear[1] + 0.10))),
        (rear[0] - 0.02, shapes.superellipse(0.04, 0.03, 3, 8, (-0.085, rear[1] + 0.105))),
    ])
    ap.append(B.world("chain_guard", guard, m["chrome"]))
    plate, arm = brake_plate((0, rear[0], rear[1]), 1, 0.12, 0.08, (0.09, 0.03))
    ap.append(B.world("brake_plate", plate, m["alloy"]))
    ap.append(B.world("brake_arm", arm, m["chrome"]))
    ap.append(B.world("brake_rod", tube([(0.085, rear[0] + 0.09, rear[1] + 0.03), (0.11, pivot[0] + 0.05, pivot[1] - 0.07)], 0.004, 5, 1), m["steel"]))
    B.finish(ap, "swingarm", arm_n)
    wheel_r = B.node("wheel_R", (0, rear[0], rear[1]), (0, 0, 0), arm_n)
    wheel_set(wheel_r, "wheel_R", m, rr, 0.10, 0.08, spokes="wire", drum=(1, 0.08),
              extra=[("sprocket", sprocket(0.09, -0.08, 24), m["alloy"])])

    B.socket("seat", tuple(seat_s), root)
    grip_y, grip_z = bars_at[1] - bsweep, bars_at[2] + brise
    B.socket("hand_L", (-bw / 2 + 0.06, grip_y, grip_z), fork)
    B.socket("hand_R", (bw / 2 - 0.06, grip_y, grip_z), fork)
    B.socket("foot_L", (-0.19, 0.0, 0.31), root)
    B.socket("foot_R", (0.19, 0.0, 0.31), root)
    B.socket("exhaust", tuple(mend), root)
    B.socket("headlight", tuple(lamp_c + Vector((0, 0.02, 0))), fork)
    B.socket("taillight", (0, lamp_y - 0.04, lamp_z + 0.03), root)
    B.nitro_upgrades(root, (-0.20, -0.52, 0.52), m)
    return root


# ---------------------------------------------------------------------------------------------------------------
# Boulevard 500: cruiser. Long, low double-cradle frame, 45-degree air-cooled V-twin with round fins and a
# chrome air cleaner, staggered chrome pipes on the right, scooped seat, long teardrop tank with a chrome
# console and speedo, raked shrouded fork, pull-back bars, forward controls, fat tyres on cast wheels.
# ---------------------------------------------------------------------------------------------------------------
def boulevard(bike):
    m = _mats()
    paint = m["paint"]
    root = B.root_node(bike)
    wb, rf, rr = bike["wheelbase"], bike["wheelRadiusFront"], bike["wheelRadiusRear"]
    front = (wb / 2, rf)
    rear = (-wb / 2, rr)
    rake = math.radians(31)
    fork_len = 0.69
    hy, hz = bp.rake_point(front, rake, fork_len)
    axis = Vector((0, -math.sin(rake), math.cos(rake)))
    h = Vector((0, hy, hz))
    pivot = (-0.30, 0.34)
    seat_s = Vector((0, -0.24, 0.67))
    foot = (0.22, seat_s.y + 0.58, seat_s.z - 0.42)
    frame = m["frame"]

    body = []
    W = lambda name, bm, mat, smooth=35: body.append(B.world(name, bm, mat, smooth))  # noqa: E731

    # --- frame: double cradle, backbone under the tank, seat rails, shock mounts --------------------------------
    W("steer_head", tube([h + axis * 0.02, h - axis * 0.22], 0.032, 12, 1), frame)
    head_low = h - axis * 0.20
    W("backbone", tube([(0, hy - 0.03, hz - 0.05), (0, hy - 0.25, 0.75), (0, -0.10, 0.68), (0, -0.20, 0.63)], 0.028, 10, 3), frame)
    for sx in (-1, 1):
        x = sx * 0.08
        W(f"downtube{sx}", tube([tuple(head_low + Vector((sx * 0.03, 0, 0))), (x, head_low.y - 0.03, 0.50), (x, 0.42, 0.24),
                                 (x, 0.30, 0.14), (x, -0.20, 0.14), (x, pivot[0] + 0.02, pivot[1] - 0.06)], 0.02, 8, 2), frame)
        W(f"seat_post{sx}", tube([(x, pivot[0] + 0.02, pivot[1] - 0.06), (x, pivot[0] + 0.05, 0.50), (sx * 0.04, -0.20, 0.63)], 0.018, 8, 2), frame)
        W(f"seat_rail{sx}", tube([(sx * 0.04, -0.20, 0.63), (sx * 0.11, -0.40, 0.62), (sx * 0.12, -0.88, 0.63)], 0.015, 8, 2), frame)
        W(f"strut{sx}", tube([(x, pivot[0] + 0.03, 0.46), (sx * 0.12, -0.62, 0.62)], 0.014, 8, 1), frame)
        W(f"pivot_plate{sx}", shapes.cube((0.012, 0.12, 0.14), (sx * 0.095, pivot[0] + 0.02, pivot[1] + 0.0), bevel=0.01), frame)

    # --- V-twin: crankcase, two finned cylinders at 45 degrees, chrome rocker covers, covers and air cleaner -----
    W("crankcase", shapes.cube((0.22, 0.42, 0.22), (0, -0.02, 0.29), bevel=0.06, segments=3), m["black_metal"])
    W("gearbox", shapes.cube((0.18, 0.16, 0.16), (0, -0.24, 0.30), bevel=0.04), m["black_metal"])
    W("primary_cover", shapes.transform_bm(shapes.extrude_profile(stadium(0.46, 0.20, 8, (-0.10, 0.29)), 0.05, "X"), (-0.13, 0, 0)), m["chrome"])
    W("derby_cover", shapes.cylinder(0.055, 0.015, 18, "X", location=(-0.162, -0.04, 0.29)), m["alloy"])
    cam = [(0.16, 0.22), (0.16, 0.38), (0.02, 0.42), (-0.06, 0.36), (-0.06, 0.22)]
    W("cam_cover", shapes.transform_bm(shapes.extrude_profile(cam, 0.04, "X"), (0.125, 0, 0)), m["chrome"])
    W("starter", shapes.cylinder(0.04, 0.14, 14, "X", location=(0.02, -0.16, 0.42)), m["alloy"])
    cyls = []
    for name, base, tilt in (("front", (0, 0.07, 0.38), -0.40), ("rear", (0, -0.09, 0.38), 0.40)):
        barrel, cyl_head, cover, M = finned_cylinder(base, tilt, 0.058, 0.18, 7, 0.09, 0.07, round_fins=True)
        W(f"{name}_cylinder", barrel, m["engine"])
        W(f"{name}_head", cyl_head, m["engine"])
        W(f"{name}_rocker", cover, m["chrome"])
        W(f"{name}_plug", tube([M @ Vector((0.08, 0.0, 0.20)), M @ Vector((0.11, 0.0, 0.22))], 0.008, 6, 1), m["plastic_black"])
        cyls.append(M)
    Mf, Mr = cyls
    W("pushrods", _merge_all([tube([(0.07, sy * 0.04, 0.40), M @ Vector((0.075, 0, 0.22))], 0.008, 6, 1) for sy, M in ((1, Mf), (-1, Mr))]), m["chrome"])
    W("carb", shapes.cylinder(0.03, 0.08, 12, "X", location=(0.07, -0.01, 0.56)), m["alloy"])
    W("air_cleaner", shapes.transform_bm(shapes.cylinder(0.09, 0.04, 22, "X", bevel=0.012), (0.14, -0.01, 0.56), (0, 0, 0), (1, 1.25, 1)), m["chrome"])
    W("coil_cover", shapes.cube((0.04, 0.10, 0.08), (-0.10, -0.01, 0.58), bevel=0.015), m["chrome"])
    W("oil_lines", _merge_all([cable([(-0.06, -0.20, 0.36), (-0.09, -0.24, 0.50), (-0.06, -0.22, 0.60)], 0.005),
                               cable([(-0.06, -0.18, 0.34), (-0.10, -0.26, 0.48), (-0.08, -0.26, 0.58)], 0.005)]), m["black_metal"])

    # --- staggered chrome exhaust on the right ------------------------------------------------------------------
    pf = Mf @ Vector((0.0, 0.07, 0.20))
    pr = Mr @ Vector((0.03, -0.07, 0.20))
    front_pipe = [tuple(pf), (0.03, pf.y + 0.06, pf.z - 0.06), (0.08, 0.33, 0.36), (0.11, 0.26, 0.24), (0.15, 0.10, 0.22),
                  (0.19, -0.08, 0.25)]
    rear_pipe = [tuple(pr), (0.08, pr.y - 0.02, pr.z - 0.04), (0.16, -0.16, 0.44), (0.20, -0.26, 0.40)]
    W("front_header", tube(front_pipe, 0.021, 10, 2), m["chrome"])
    W("rear_header", tube(rear_pipe, 0.021, 10, 2), m["chrome"])
    W("front_shield", tube([(0.105, 0.30, 0.30), (0.12, 0.24, 0.235), (0.15, 0.12, 0.222)], 0.027, 10, 2), m["chrome"])
    W("rear_shield", tube([(0.10, -0.14, 0.50), (0.15, -0.17, 0.45), (0.19, -0.24, 0.41)], 0.027, 10, 2), m["chrome"])
    low_s, low_e = Vector((0.19, -0.08, 0.25)), Vector((0.20, -0.98, 0.30))
    up_s, up_e = Vector((0.20, -0.26, 0.40)), Vector((0.21, -1.00, 0.44))
    prof = [(0.024, 0.0), (0.036, 0.05), (0.045, 0.14), (0.046, 0.92), (0.044, 0.985), (0.036, 1.0)]
    W("muffler_low", muffler_along(low_s, low_e, prof, 18), m["chrome"])
    W("muffler_high", muffler_along(up_s, up_e, prof, 18), m["chrome"])
    W("muffler_tips", _merge_all([_along(shapes.cylinder(0.03, 0.02, 14, "Z", location=(0, 0, 0.01)), e, e + (e - s).normalized())
                                  for s, e in ((low_s, low_e), (up_s, up_e))]), m["black_metal"])
    W("muffler_bracket", tube([(0.12, -0.62, 0.62), (0.18, -0.66, 0.46), (0.20, -0.70, 0.30)], 0.009, 6, 2), m["chrome"])

    # --- long teardrop tank with chrome console and speedo ------------------------------------------------------
    tank_secs = [(hy + 0.01, 0.16, 0.10, 0.82), (0.32, 0.30, 0.17, 0.815), (0.15, 0.37, 0.20, 0.80), (-0.02, 0.33, 0.17, 0.785),
                 (-0.10, 0.20, 0.10, 0.775)]
    W("tank", shapes.loft([(y, shapes.superellipse(w, hh, 2.4, 24, (0, zc))) for y, w, hh, zc in tank_secs]), paint)
    W("console", shapes.loft([
        (0.30, shapes.superellipse(0.05, 0.02, 3, 10, (0, 0.905))),
        (0.18, shapes.superellipse(0.08, 0.03, 3, 10, (0, 0.905))),
        (-0.02, shapes.superellipse(0.06, 0.03, 3, 10, (0, 0.875))),
        (-0.09, shapes.superellipse(0.04, 0.02, 3, 10, (0, 0.835))),
    ]), m["chrome"])
    cup, face = gauge((0, 0.17, 0.925), 0.048, 0.03, 0.30)
    W("speedo", cup, m["chrome"])
    W("speedo_face", face, m["gauge"])
    W("tank_cap", shapes.cylinder(0.035, 0.014, 16, "Z", location=(0, 0.04, 0.89), bevel=0.004), m["chrome"])
    W("knee_pads", knee_pads(0.04, 0.785, 0.168, 0.11, 0.07, ribs=4, toe=0.15), m["rubber"])

    # --- scooped seat with backrest lip, pillion pad, bobbed rear fender, lamps, plate ----------------------------
    cushion, piping = seat([(-0.03, 0.18, 0.05, 0.70), (-0.12, 0.30, 0.07, 0.672), (-0.26, 0.37, 0.08, 0.655),
                            (-0.36, 0.35, 0.10, 0.672), (-0.42, 0.24, 0.10, 0.70)], seams=(-0.33,))
    W("seat", cushion, m["seat"])
    W("seat_piping", piping, m["plastic_grey"])
    pcush, ppipe = seat([(-0.45, 0.18, 0.05, 0.74), (-0.52, 0.24, 0.06, 0.745), (-0.66, 0.20, 0.06, 0.75), (-0.71, 0.14, 0.04, 0.75)])
    W("pillion", pcush, m["seat"])
    W("pillion_piping", ppipe, m["plastic_grey"])
    W("rear_fender", fender(rear, rr + 0.045, 0.20, 45, 152, 12, valance=0.03), paint)
    W("fender_struts", _merge_all([tube([(sx * 0.12, -0.62, 0.63), (sx * 0.125, -0.85, 0.62), (sx * 0.12, -0.98, 0.50)], 0.012, 8, 2)
                                   for sx in (-1, 1)]), m["chrome"])
    a = math.radians(132)
    lamp_y, lamp_z = rear[0] + (rr + 0.06) * math.cos(a), rear[1] + (rr + 0.06) * math.sin(a)
    W("tail_lamp", shapes.cube((0.12, 0.05, 0.045), (0, lamp_y - 0.01, lamp_z + 0.01), bevel=0.016, segments=2, rotation=(0.5, 0, 0)), m["tail_lamp"])
    W("plate", shapes.cube((0.18, 0.006, 0.11), (0, rear[0] - 0.37, 0.41), bevel=0.004, rotation=(-0.2, 0, 0)), m["plate"])
    W("plate_bracket", tube([(0, lamp_y - 0.05, lamp_z - 0.06), (0, rear[0] - 0.36, 0.47)], 0.01, 6, 1), m["black_metal"])
    for sx in (-1, 1):
        st, lens = blinker((sx * 0.12, -0.92, 0.58), sx, 0.07, rear=True, lens_r=0.024)
        W(f"rear_blinker_stalk{sx}", st, m["chrome"])
        W(f"rear_blinker{sx}", lens, m["amber"])

    # --- forward controls, side stand, horn, coil, wiring ----------------------------------------------------------
    pegs = []
    for sx in (-1, 1):
        pegs.append(shapes.cylinder(0.019, 0.10, 10, "X", location=(sx * (foot[0] + 0.02), foot[1], foot[2])))
    W("forward_pegs", _merge_all(pegs), m["rubber"])
    W("peg_mounts", _merge_all([tube([(sx * 0.08, foot[1] + 0.02, 0.20), (sx * 0.15, foot[1], foot[2] - 0.01), (sx * 0.18, foot[1], foot[2])], 0.014, 8, 2)
                                for sx in (-1, 1)]), m["chrome"])
    W("shift_lever", _merge_all([tube([(-0.16, foot[1] - 0.04, foot[2] + 0.01), (-0.17, foot[1] + 0.05, foot[2] + 0.07), (-0.19, foot[1] + 0.09, foot[2] + 0.07)], 0.007, 6, 2),
                                 tube([(-0.15, foot[1] - 0.04, foot[2] + 0.02), (-0.15, -0.20, 0.30)], 0.005, 5, 1)]), m["chrome"])
    W("brake_pedal", _merge_all([tube([(0.15, foot[1] - 0.05, foot[2]), (0.17, foot[1] + 0.06, foot[2] + 0.05), (0.18, foot[1] + 0.12, foot[2] + 0.06)], 0.008, 6, 2),
                                 shapes.cube((0.05, 0.06, 0.012), (0.19, foot[1] + 0.12, foot[2] + 0.065), bevel=0.004)]), m["chrome"])
    W("pillion_pegs", _merge_all([shapes.cylinder(0.014, 0.07, 8, "X", location=(sx * 0.17, -0.48, 0.36)) for sx in (-1, 1)]), m["rubber"])
    W("side_stand", tube([(-0.09, 0.05, 0.16), (-0.24, -0.02, 0.03)], 0.011, 6, 1), m["black_metal"])
    W("horn", shapes.cylinder(0.045, 0.025, 16, "X", location=(-0.12, 0.30, 0.52)), m["chrome"])
    W("wiring", cable([(0.04, hy - 0.05, hz - 0.12), (0.06, 0.18, 0.70), (0.06, -0.15, 0.62)], 0.006), m["plastic_black"])
    B.finish(body, "body", root)

    # --- fork: shrouded uppers, wide clamps, big chrome headlamp, blinkers, pull-back bars on risers ------------
    fork = B.node("fork", (0, hy, hz), bp.fork_frame(rake), root)
    fp = []
    spread = 0.105
    for sx in (-1, 1):
        fp.append(B.world(f"shroud{sx}", tube([_fork_point(front, axis, sx * spread, fork_len + 0.01),
                                               _fork_point(front, axis, sx * spread, fork_len - 0.24)], 0.036, 12, 1), m["black_metal"]))
        fp.append(B.world(f"stanchion{sx}", tube([_fork_point(front, axis, sx * spread, fork_len - 0.24),
                                                  _fork_point(front, axis, sx * spread, fork_len - 0.36)], 0.02, 10, 1), m["chrome"]))
        fp.append(B.world(f"lamp_ear{sx}", tube([_fork_point(front, axis, sx * spread, fork_len - 0.10),
                                                 _fork_point(front, axis, sx * 0.10, fork_len - 0.13) + Vector((0, 0.12, 0))], 0.01, 6, 1), m["chrome"]))
    fp.append(B.world("clamp_top", shapes.cube((0.28, 0.08, 0.03), (0, hy, hz), bevel=0.012, rotation=(rake, 0, 0)), m["chrome"]))
    bc = h - axis * 0.24
    fp.append(B.world("clamp_bottom", shapes.cube((0.29, 0.09, 0.045), tuple(bc), bevel=0.014, rotation=(rake, 0, 0)), m["chrome"]))
    lamp_c = _fork_point(front, axis, 0, fork_len - 0.13) + Vector((0, 0.15, 0))
    shell, bezel, lens = round_lamp(lamp_c, 0.092, 0.12, (-0.03, 0, 0))
    fp.append(B.world("lamp_shell", shell, m["chrome"]))
    fp.append(B.world("lamp_bezel", bezel, m["chrome"]))
    fp.append(B.world("lamp_lens", lens, m["lamp"]))
    for sx in (-1, 1):
        st, bl = blinker((sx * 0.13, lamp_c.y - 0.10, lamp_c.z - 0.01), sx, 0.07, lens_r=0.026)
        fp.append(B.world(f"blinker_stalk{sx}", st, m["chrome"]))
        fp.append(B.world(f"blinker{sx}", bl, m["amber"]))
    bars_at = (0, hy - 0.03, hz + 0.03)
    bw, brise, bsweep = 0.84, 0.06, 0.20
    fp += _handlebar_parts(m, bars_at, bw, brise, bsweep, m["chrome"], 0.50, 0.20)
    for sx in (-1, 1):
        fp.append(B.world(f"riser{sx}", shapes.cylinder(0.018, 0.05, 10, "Z", location=(sx * 0.06, hy - 0.025, hz + 0.01)), m["chrome"]))
    fp.append(B.world("cables", _bar_cables(bars_at, bw, brise, bsweep, (hy - 0.06, hz - 0.22)), m["plastic_black"]))
    B.finish(fp, "fork", fork)

    # --- fork lower: polished sliders, short fender, disc caliper ------------------------------------------------
    lower = B.node("fork_lower", (0, hy, hz), bp.fork_frame(rake), fork)
    lp = []
    for sx in (-1, 1):
        lp.append(B.world(f"slider{sx}", tube([_fork_point(front, axis, sx * spread, -0.03), _fork_point(front, axis, sx * spread, 0.34)],
                                              0.03, 12, 1), m["alloy"]))
        lp.append(B.world(f"axle_cap{sx}", shapes.cylinder(0.025, 0.02, 10, "X", location=(sx * (spread + 0.03), front[0], front[1])), m["chrome"]))
    lp.append(B.world("fender", fender(front, rf + 0.035, 0.15, 25, 135, 12, valance=0.02), paint))
    lp.append(B.world("caliper", bp.caliper((0.088, front[0] - 0.09, front[1] + 0.10), (0.04, 0.09, 0.11), (rake + 0.5, 0, 0)), m["black_metal"]))
    lp.append(B.world("brake_line", cable([(0.09, front[0] - 0.12, front[1] + 0.15), (0.12, front[0] - 0.16, front[1] + 0.32),
                                            tuple(_fork_point(front, axis, 0.13, 0.45))]), m["plastic_black"]))
    B.finish(lp, "fork_lower", lower)
    wheel_f = B.node("wheel_F", (0, front[0], front[1]), (0, 0, 0), lower)
    wheel_set(wheel_f, "wheel_F", m, rf, 0.13, 0.10, spokes="alloy", discs=[(0.07, 0.15)], rim_mat=m["alloy"], spoke_mat=m["black_metal"])

    # --- swingarm: box arms, chrome twin shocks, chain, chrome chain guard, rear disc ---------------------------
    arm_n = B.node("swingarm", (0, pivot[0], pivot[1]), (0, 0, 0), root)
    ap = []
    for sx in (-1, 1):
        x = sx * 0.12
        ap.append(B.world(f"arm{sx}", shapes.loft([
            (pivot[0], shapes.superellipse(0.03, 0.06, 4, 10, (x, pivot[1]))),
            (rear[0] + 0.03, shapes.superellipse(0.028, 0.045, 4, 10, (x, rear[1]))),
        ]), m["black_metal"]))
        sb, ss = coil_shock((sx * 0.13, rear[0] + 0.07, rear[1] + 0.05), (sx * 0.13, -0.62, 0.62), 0.018, 0.03, 6)
        ap.append(B.world(f"shock{sx}", sb, m["chrome"]))
        ap.append(B.world(f"spring{sx}", ss, m["spring"]))
    ap.append(B.world("pivot_tube", shapes.cylinder(0.025, 0.25, 12, "X", location=(0, pivot[0], pivot[1])), m["black_metal"]))
    ap.append(B.world("cross", shapes.cube((0.22, 0.04, 0.035), (0, pivot[0] - 0.12, pivot[1] - 0.005), bevel=0.01), m["black_metal"]))
    fs = (pivot[0] + 0.10, pivot[1] - 0.02)
    ap.append(B.world("chain", chain_loop(-0.095, fs, 0.045, rear, 0.095), m["black_metal"]))
    guard = shapes.loft([
        (fs[0], shapes.superellipse(0.03, 0.025, 3, 8, (-0.10, fs[1] + 0.065))),
        (rear[0] + 0.12, shapes.superellipse(0.045, 0.03, 3, 8, (-0.10, rear[1] + 0.11))),
        (rear[0] - 0.02, shapes.superellipse(0.045, 0.03, 3, 8, (-0.10, rear[1] + 0.115))),
    ])
    ap.append(B.world("chain_guard", guard, m["chrome"]))
    ap.append(B.world("rear_caliper", bp.caliper((0.095, rear[0] + 0.07, rear[1] + 0.07), (0.035, 0.07, 0.08)), m["black_metal"]))
    ap.append(B.world("caliper_bracket", tube([(0.10, rear[0] + 0.06, rear[1] + 0.03), (0.11, rear[0] + 0.22, rear[1] + 0.02)], 0.008, 6, 1), m["black_metal"]))
    B.finish(ap, "swingarm", arm_n)
    wheel_r = B.node("wheel_R", (0, rear[0], rear[1]), (0, 0, 0), arm_n)
    wheel_set(wheel_r, "wheel_R", m, rr, 0.16, 0.10, spokes="alloy", discs=[(0.085, 0.13)], rim_mat=m["alloy"], spoke_mat=m["black_metal"],
              extra=[("sprocket", sprocket(0.095, -0.095, 24), m["alloy"])])

    B.socket("seat", tuple(seat_s), root)
    grip_y, grip_z = bars_at[1] - bsweep, bars_at[2] + brise
    B.socket("hand_L", (-bw / 2 + 0.06, grip_y, grip_z), fork)
    B.socket("hand_R", (bw / 2 - 0.06, grip_y, grip_z), fork)
    B.socket("foot_L", (-foot[0], foot[1], foot[2]), root)
    B.socket("foot_R", (foot[0], foot[1], foot[2]), root)
    B.socket("exhaust", tuple(low_e), root)
    B.socket("headlight", tuple(lamp_c + Vector((0, 0.02, 0))), fork)
    B.socket("taillight", (0, lamp_y - 0.04, lamp_z + 0.01), root)
    B.nitro_upgrades(root, (-0.21, -0.58, 0.48), m)
    return root


BUILDERS = {"workhorse-125": workhorse, "thumper-350": thumper, "boulevard-500": boulevard}
