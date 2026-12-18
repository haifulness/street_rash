"""Sporty road bikes: Pulse 200 (sport commuter), Rogue 800 (scrambler / café racer), Apex 1000 (supersport).

Builders use the shared helpers in `generators.bikes` (imported as B: B.node, B.socket, B.world,
B.finish, B.nitro_upgrades, B.root_node) and parts in `generators.bike_parts`.

Blender frame: +Z up, the bike faces +Y, the right side is +X. Rider sockets follow the shared rider rig:
the seated poses in generators/rider.py put the hands and feet at fixed offsets from the seat socket.
"""
import math

import bmesh
from mathutils import Vector

from srlib import materials, shapes
from srlib.scene import join, make_lods, mesh_object
from generators import bikes as B
from generators import bike_parts as bp

SIDES = (-1, 1)

# Hand and foot offsets from the seat socket (y forward, z up, x outward) for each rider seat pose.
POSE = {
    "upright": {"hand": (0.29, 0.40, 0.20), "foot": (0.19, 0.20, -0.50)},
    "sport_tuck": {"hand": (0.33, 0.52, 0.22), "foot": (0.19, -0.03, -0.45)},
}


# ---------------------------------------------------------------------------------------------------------------
# Small geometry helpers (bmesh builders, world coordinates)
# ---------------------------------------------------------------------------------------------------------------
def W(name, bm, mat, smooth=35):
    return B.world(name, bm, mat, smooth)


def _mats():
    m = materials.library()
    m["plate"] = materials.pbr("M_plate", (0.85, 0.85, 0.8), roughness=0.4)
    m["lcd"] = materials.pbr("M_lcd", (0.02, 0.03, 0.04), roughness=0.1, emission=(0.25, 0.55, 0.9), emission_strength=1.5)
    m["drl"] = materials.pbr("M_drl", (0.9, 0.95, 1.0), roughness=0.1, emission=(0.85, 0.92, 1.0), emission_strength=4.0)
    m["smoke"] = materials.pbr("M_smoke_screen", (0.04, 0.045, 0.05), roughness=0.03, alpha=0.5)
    m["spring_red"] = materials.pbr("M_spring", (0.6, 0.02, 0.02), roughness=0.4, coat=0.8)
    return m


def _cube(size, location=(0, 0, 0), bevel=0.0, rotation=(0, 0, 0)):
    """Box with a single-segment bevel (cheap highlights on small parts)."""
    return shapes.cube(size, location, bevel, 1, rotation)


def _oct(w_bot, w_top, z_bot, z_top, ch=0.02, w_mid=None, z_mid=None, x0=0.0):
    """Ten-point chamfered section (x, z): an angular tank, tail or fairing cross-section."""
    wm = max(w_bot, w_top) if w_mid is None else w_mid
    zm = (z_bot + z_top) / 2 if z_mid is None else z_mid
    ct, cb = min(ch, w_top / 2 - 0.002), min(ch, w_bot / 2 - 0.002)
    pts = [(wm / 2, zm), (w_top / 2, z_top - ct), (w_top / 2 - ct, z_top), (-(w_top / 2 - ct), z_top), (-w_top / 2, z_top - ct),
           (-wm / 2, zm), (-w_bot / 2, z_bot + cb), (-(w_bot / 2 - cb), z_bot), (w_bot / 2 - cb, z_bot), (w_bot / 2, z_bot + cb)]
    return [(x0 + x, z) for x, z in pts]


def _u_section(w, z_bot, z_top, t=0.012, x0=0.0):
    """U-channel section (x, z) open at the top: belly pans and lowers."""
    h = w / 2
    outer = [(h, z_top), (h * 0.92, z_bot + 0.05), (h * 0.55, z_bot), (-h * 0.55, z_bot), (-h * 0.92, z_bot + 0.05), (-h, z_top)]
    inner = [(-h + t, z_top), (-h * 0.92 + t, z_bot + 0.05 + t * 0.5), (-h * 0.55 + t * 0.3, z_bot + t), (h * 0.55 - t * 0.3, z_bot + t),
             (h * 0.92 - t, z_bot + 0.05 + t * 0.5), (h - t, z_top)]
    return [(x0 + x, z) for x, z in outer + inner]


def _slab(points, thickness, x, rot_z=0.0, rot_y=0.0, rot_x=0.0):
    """Flat panel from a side-view outline [(y, z), ...], extruded along X, centred at x and turned about its centroid."""
    cy = sum(p[0] for p in points) / len(points)
    cz = sum(p[1] for p in points) / len(points)
    bm = shapes.extrude_profile([(y - cy, z - cz) for y, z in points], thickness, "X")
    return shapes.transform_bm(bm, (x, cy, cz), (rot_x, rot_y, rot_z))


def _bar(p0, p1, w0, w1, thick, x=0.0):
    """Tapered flat bar in the YZ plane from p0 to p1 ((y, z)), thick along X."""
    a, b = Vector(p0), Vector(p1)
    d = (b - a).normalized()
    n = Vector((-d.y, d.x))
    pts = [a - n * w0 / 2, b - n * w1 / 2, b + n * w1 / 2, a + n * w0 / 2]
    bm = shapes.extrude_profile([(p.x, p.y) for p in pts], thick, "X")
    return shapes.transform_bm(bm, (x, 0, 0))


def _ring(outer, inner, thickness, n=48, x=0.0):
    """Flat ring around X. outer may be a number or a function of the angle (petal discs, sprocket teeth)."""
    fo = outer if callable(outer) else (lambda a: outer)
    bm = bmesh.new()
    rings = []
    for xx in (x - thickness / 2, x + thickness / 2):
        o, i_ = [], []
        for k in range(n):
            a = 2 * math.pi * k / n
            c, s = math.cos(a), math.sin(a)
            o.append(bm.verts.new((xx, fo(a) * c, fo(a) * s)))
            i_.append(bm.verts.new((xx, inner * c, inner * s)))
        rings.append((o, i_))
    (oa, ia), (ob, ib) = rings
    for k in range(n):
        j = (k + 1) % n
        bm.faces.new((oa[k], oa[j], ob[j], ob[k]))
        bm.faces.new((ia[k], ib[k], ib[j], ia[j]))
        bm.faces.new((oa[k], ia[k], ia[j], oa[j]))
        bm.faces.new((ob[k], ob[j], ib[j], ib[k]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def _petal(radius, lobes=12, depth=0.008):
    return lambda a: radius - depth * abs(math.sin(lobes * a / 2))


def _teeth(radius, count=40, depth=0.007):
    return lambda a: radius - depth * (0.5 + 0.5 * math.copysign(1, math.sin(count * a)))


def _along(bm, a, b, start=0.0):
    """Orient a bmesh built along +Z (origin at its base) onto the segment a -> b."""
    a, b = Vector(a), Vector(b)
    d = b - a
    rot = Vector((0, 0, 1)).rotation_difference(d.normalized()).to_euler()
    return shapes.transform_bm(bm, a + d.normalized() * start, rot)


def _shock(bottom, top, spring_mat, body_mat, shaft_mat, r_body=0.022, r_spring=0.032, coils=7, wire=0.006, reservoir=False):
    """Coil-over damper between two eyes: [(bm, mat), ...]."""
    L = (Vector(top) - Vector(bottom)).length
    out = [
        (_along(shapes.cylinder(r_body * 0.45, L * 0.6, 10, "Z", location=(0, 0, L * 0.3)), bottom, top), shaft_mat),
        (_along(shapes.cylinder(r_body, L * 0.48, 10, "Z", location=(0, 0, L * 0.74)), bottom, top), body_mat),
        (_along(shapes.cylinder(r_spring + 0.006, 0.012, 10, "Z", location=(0, 0, L * 0.12)), bottom, top), body_mat),
        (_along(shapes.helix(r_spring, L * 0.62, coils, wire, 7, 4), bottom, top, L * 0.13), spring_mat),
    ]
    for p in (bottom, top):
        out.append((shapes.cylinder(r_body * 0.75, 0.035, 10, "X", location=tuple(p)), body_mat))
    if reservoir:
        d = (Vector(top) - Vector(bottom)).normalized()
        c = Vector(top) - d * L * 0.25 + Vector((0.035, 0, 0))
        out.append((_along(shapes.cylinder(0.016, 0.09, 10, "Z", bevel=0.003), c - d * 0.045, c + d * 0.045), body_mat))
    return out


def _caliper(center, size, angle, x_out):
    """Brake caliper: body with piston bulges on the outer face. angle turns it about X (tangent to the disc)."""
    sx_, sy, sz = size
    bm = _cube(size, (0, 0, 0), bevel=0.008)
    for k in (-1, 1):
        bm = shapes.merge(bm, shapes.cylinder(sz * 0.32, sx_ * 0.4, 12, "X", location=(math.copysign(sx_ * 0.55, x_out), k * sy * 0.22, 0)))
    bm = shapes.merge(bm, _cube((sx_ * 0.7, sy * 0.25, sz * 0.5), (0, 0, -sz * 0.55), bevel=0.004))
    return shapes.transform_bm(bm, center, (angle, 0, 0))


def _disc_at(center_yz, radius, deg):
    a = math.radians(deg)
    return (center_yz[0] + radius * math.cos(a), center_yz[1] + radius * math.sin(a))


def _blinker(base, sx, m, length=0.06, lens=(0.035, 0.022, 0.02)):
    """Stalk out to the side from base, amber lens at its end."""
    b = Vector(base)
    tip = b + Vector((sx * length, 0.0, 0.0))
    return [(shapes.tube([b, tip], 0.006, 6, 1), m["plastic_black"]),
            (_cube(lens, tuple(tip + Vector((sx * lens[0] / 2, 0.004, 0))), bevel=0.006), m["amber"])]


def _chain(x, a, ra, b, rb, r=0.0055):
    """Closed chain loop around a front sprocket centred at a and a rear one at b ((y, z))."""
    pts = []
    for i in range(9):  # around the rear sprocket: top -> back -> bottom
        t = math.pi / 2 + math.pi * i / 8
        pts.append((x, b[0] + rb * math.cos(t), b[1] + rb * math.sin(t)))
    for i in range(9):  # around the front sprocket: bottom -> front -> top
        t = -math.pi / 2 + math.pi * i / 8
        pts.append((x, a[0] + ra * math.cos(t), a[1] + ra * math.sin(t)))
    pts.append(pts[0])
    return shapes.tube(pts, r, 5, smooth=1, caps=False)


def _y_spokes(rim_r, hub_r, arms=5, spread=0.16, thick=0.02, split=0.5):
    """Cast wheel: each arm leaves the hub as one spoke and forks into two at the rim."""
    bm = None
    rs = hub_r + (rim_r - hub_r) * split
    for i in range(arms):
        a = 2 * math.pi * i / arms
        d = Vector((math.cos(a), math.sin(a)))
        pieces = [_bar(d * hub_r * 0.85, d * (rs + 0.01), 0.034, 0.026, thick)]
        for s in (-1, 1):
            e = Vector((math.cos(a + s * spread), math.sin(a + s * spread)))
            pieces.append(_bar(d * rs, e * (rim_r - 0.006), 0.018, 0.013, thick * 0.85))
        for p in pieces:
            bm = p if bm is None else shapes.merge(bm, p)
    return bm


def _twin_spokes(rim_r, hub_r, arms=5, gap=0.05, thick=0.02):
    """Pairs of thin straight spokes (supersport cast wheel)."""
    bm = None
    for i in range(arms):
        a = 2 * math.pi * i / arms
        for s in (-1, 1):
            a0, a1 = a + s * gap * 0.5, a + s * gap * 1.6
            p = _bar((hub_r * 0.85 * math.cos(a0), hub_r * 0.85 * math.sin(a0)),
                     ((rim_r - 0.006) * math.cos(a1), (rim_r - 0.006) * math.sin(a1)), 0.02, 0.012, thick)
            bm = p if bm is None else shapes.merge(bm, p)
    return bm


def _tread(radius, width, count=30, depth=0.011):
    """Dual-purpose tread: staggered blocks on the crown and shoulders."""
    bm = None
    for i in range(count):
        th = 2 * math.pi * i / count
        rows = ((0.0, 0.30, 0.0),) if i % 2 else ((-0.27, 0.22, -0.45), (0.27, 0.22, 0.45))
        for xr, wr, tilt in rows:
            r = radius - depth * 0.35 - (0.012 if tilt else 0.0)
            c = _cube((width * wr, 0.028, depth), (0, 0, 0))
            c = shapes.transform_bm(c, (width * xr, 0, r), (0, tilt, 0))
            c = shapes.transform_bm(c, (0, 0, 0), (th, 0, 0))
            bm = c if bm is None else shapes.merge(bm, c)
    return bm


def _wheel(parent, base, m, radius, width, height, spokes, spoke_mat, rim_mat, discs=(), tread=False, extra=(),
           segments=32, hub=(0.045, 0.10), stripe=None):
    """Wheel assembly centred on its axle node. discs: [(x, outer, inner, lobes)] floating discs on carriers."""
    rim_r = radius - height
    tyre_r = radius - (0.008 if tread else 0.0)
    parts = [
        mesh_object(f"{base}_tyre", bp.tyre(tyre_r, width, height - (0.008 if tread else 0.0), rim_r, segments), m["rubber"], parent, 35),
        mesh_object(f"{base}_rim", bp.rim(rim_r, width * 0.75, segments), rim_mat, parent, 40),
        mesh_object(f"{base}_hub", bp.hub(*hub), m["alloy"], parent, 40),
        mesh_object(f"{base}_spokes", spokes, spoke_mat, parent, 30),
    ]
    for i, (x, outer, inner, lobes) in enumerate(discs):
        ring = _ring(_petal(outer, lobes) if lobes else outer, inner, 0.005, lobes * 3 if lobes else 36, x)
        parts.append(mesh_object(f"{base}_disc{i}", ring, m["disc"], parent, 30))
        xc = x - math.copysign(0.006, x)
        carrier = _ring(inner + 0.004, hub[0] * 0.9, 0.006, 20, xc)
        for k in range(5):  # carrier arms and floating bobbins
            a = 2 * math.pi * k / 5 + 0.26
            d = Vector((math.cos(a), math.sin(a)))
            carrier = shapes.merge(carrier, _bar(d * hub[0] * 0.8, d * (inner + 0.004), 0.022, 0.016, 0.008, xc))
            carrier = shapes.merge(carrier, shapes.cylinder(0.007, 0.012, 8, "X", location=(x, d.x * (inner + 0.003), d.y * (inner + 0.003))))
        parts.append(mesh_object(f"{base}_carrier{i}", carrier, m["alloy"], parent, 30))
    if stripe is not None:  # painted pinstripe on both rim faces
        for sxx in SIDES:
            ring = _ring(rim_r - 0.004, rim_r - 0.016, 0.003, segments, sxx * width * 0.36)
            parts.append(mesh_object(f"{base}_stripe{sxx}", ring, stripe, parent, 30))
    if tread:
        parts.append(mesh_object(f"{base}_tread", _tread(radius, width), m["rubber"], parent, 30))
    for name, bm, mat in extra:
        parts.append(mesh_object(f"{base}_{name}", bm, mat, parent, 30))
    return make_lods(join(parts, f"{base}_lod0", parent), base, parent=parent)


def _sect(w_bot, w_top, z_bot, z_top, w_mid, z_mid, n=20, e=2.6):
    """Smooth wedge section (x, z): a rounded shape whose width blends from w_bot through w_mid to w_top.
    Point 0 is the right side at z_mid, then counter-clockwise (n/4 = top, n/2 = left, 3n/4 = bottom)."""
    pts = []
    for k in range(n):
        th = 2 * math.pi * k / n
        c, s_ = math.cos(th), math.sin(th)
        x0 = math.copysign(abs(c) ** (2 / e), c)
        z0 = math.copysign(abs(s_) ** (2 / e), s_)
        if s_ >= 0:
            z = z_mid + z0 * (z_top - z_mid)
            w = w_mid + (w_top - w_mid) * abs(z0) ** 1.5
        else:
            z = z_mid + z0 * (z_mid - z_bot)
            w = w_mid + (w_bot - w_mid) * abs(z0) ** 1.5
        pts.append((x0 * w / 2, z))
    return pts


class _Surf:
    """Samples a loft (same sections as shapes.loft) to lay panels, lamps and vents onto its skin.
    s runs along the sections (0 .. len-1), t around the ring (point index, wraps)."""

    def __init__(self, sections):
        self.rings = [[Vector((x, y, z)) for x, z in pts] for y, pts in sections]
        self.n = len(self.rings[0])

    def at(self, s, t):
        s = max(0.0, min(len(self.rings) - 1.0, s))
        i = min(int(s), len(self.rings) - 2)
        fs = s - i
        j = math.floor(t)
        ft = t - j

        def on(ring):
            return ring[j % self.n].lerp(ring[(j + 1) % self.n], ft)
        return on(self.rings[i]).lerp(on(self.rings[i + 1]), fs)

    def normal(self, s, t):
        e = 0.05
        ds = self.at(s + e, t) - self.at(s - e, t)
        dt = self.at(s, t + e) - self.at(s, t - e)
        nrm = ds.cross(dt)
        p = self.at(s, t)
        i = min(int(max(0.0, s)), len(self.rings) - 1)
        centre = sum(self.rings[i], Vector()) / self.n
        out = p - Vector((centre.x, p.y, centre.z))
        if nrm.dot(out) < 0:
            nrm = -nrm
        return nrm.normalized() if nrm.length > 1e-9 else out.normalized()

    def patch(self, s0, s1, t0, t1, offset=0.003, nu=4, nv=3, thickness=0.003, skew=0.0):
        """Panel over [s0, s1] x [t0, t1] of the skin, lifted by offset; skew shifts t along s (slanted slits)."""
        def f(u, v):
            s, t = s0 + (s1 - s0) * u, t0 + (t1 - t0) * v + skew * u
            return tuple(self.at(s, t) + self.normal(s, t) * offset)
        return shapes.sheet(f, nu, nv, thickness)


def _table(tab, x):
    """Piecewise-linear lookup in [(x, y), ...]."""
    if x <= tab[0][0]:
        return tab[0][1]
    for (x0, y0), (x1, y1) in zip(tab, tab[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return tab[-1][1]


def _poly_at(poly, t):
    """Point at fraction t along a polyline of (y, z)."""
    lens = [(Vector(b) - Vector(a)).length for a, b in zip(poly, poly[1:])]
    total = sum(lens)
    d = t * total
    for k, L in enumerate(lens):
        if d <= L or k == len(lens) - 1:
            return Vector(poly[k]).lerp(Vector(poly[k + 1]), min(1.0, d / L) if L else 0.0)
        d -= L
    return Vector(poly[-1])


def _ruled(front, rear, width, sx, nu=10, nv=6, thickness=0.005, dx=0.0):
    """Side-fairing shell between two side-view edges (each bottom -> top); x = sx * (width(y, z) + dx)."""
    def f(u, v):
        p = _poly_at(front, v).lerp(_poly_at(rear, v), u)
        return (sx * (width(p.x, p.y) + dx), p.x, p.y)
    return shapes.sheet(f, nu, nv, thickness)


def _along_y(bm, a, b):
    """Orient a bmesh built along +Y (origin at its start) onto the segment a -> b."""
    a, b = Vector(a), Vector(b)
    rot = Vector((0, 1, 0)).rotation_difference((b - a).normalized()).to_euler()
    return shapes.transform_bm(bm, a, rot)


def _rider_points(seat, pose):
    """Hand and foot positions (right side) from the seat socket for a rider pose."""
    p = POSE[pose]
    hx, hy, hz = p["hand"]
    fx, fy, fz = p["foot"]
    return (hx, seat[0] + hy, seat[1] + hz), (fx, seat[0] + fy, seat[1] + fz)


def _bars(fork_parts, m, grip, bw, rise, sweep, bar_mat, mirrors=True, mirror_width=0.5, mirror_stalk=0.16):
    """Tubular handlebar whose grips end at `grip` (right-hand (x, y, z)); returns the bar centre."""
    at = (0, grip[1] + sweep, grip[2] - rise)
    items = [("bars", bp.handlebar(bw, rise, sweep), bar_mat), ("grips", bp.grips(bw, rise, sweep), m["rubber"]),
             ("levers", bp.lever_pair(bw, rise, sweep), m["alloy"])]
    if mirrors:
        items.append(("mirrors", bp.mirror_pair(mirror_width, 0, mirror_stalk), m["black_metal"]))
    for name, bm, mat in items:
        fork_parts.append(W(name, shapes.transform_bm(bm, at), mat))
    # switch cubes and the front brake reservoir
    w = bw / 2
    for sx in SIDES:
        fork_parts.append(W(f"switch{sx}", _cube((0.035, 0.04, 0.035), (sx * (w - 0.155), at[1] - sweep * 0.8, at[2] + rise * 0.95), bevel=0.008), m["plastic_black"]))
    fork_parts.append(W("reservoir", _cube((0.035, 0.03, 0.028), (w - 0.2, at[1] - sweep * 0.6 + 0.02, at[2] + rise + 0.04), bevel=0.006), m["plastic_black"]))
    return at


# ---------------------------------------------------------------------------------------------------------------
# Pulse 200: sport commuter naked. Single-cylinder liquid-cooled, perimeter frame, angular tank shrouds,
# split seat, belly pan with an underslung muffler, LED face, Y-spoke alloy wheels.
# ---------------------------------------------------------------------------------------------------------------
def pulse(bike):
    m = _mats()
    paint = m["paint"]
    frame_mat = materials.pbr("M_frame_pulse", (0.30, 0.31, 0.33), metallic=0.8, roughness=0.32, coat=0.5)
    graphite = materials.pbr("M_graphite", (0.05, 0.052, 0.056), roughness=0.45)
    wheel_mat = materials.pbr("M_wheel_graphite", (0.06, 0.062, 0.066), metallic=1.0, roughness=0.35)
    root = B.root_node(bike)
    wb, rf, rr = bike["wheelbase"], bike["wheelRadiusFront"], bike["wheelRadiusRear"]
    front, rear = (wb / 2, rf), (-wb / 2, rr)
    rake = math.radians(25)
    hy, hz = bp.rake_point(front, rake, 0.70)
    axis = Vector((0, -math.sin(rake), math.cos(rake)))
    h = Vector((0, hy, hz))
    pivot = (-0.16, 0.42)
    seat = (-0.18, 0.80)
    grip, foot = _rider_points(seat, "upright")

    body = []
    # --- tank and angular shrouds -----------------------------------------------------------------------------
    body.append(W("tank", shapes.loft([
        (hy - 0.02, _oct(0.14, 0.12, 0.80, 0.915, 0.03)),
        (0.27, _oct(0.24, 0.24, 0.745, 0.955, 0.05, 0.33, 0.86)),
        (0.12, _oct(0.26, 0.24, 0.725, 0.945, 0.05, 0.34, 0.85)),
        (0.02, _oct(0.22, 0.20, 0.74, 0.875, 0.04, 0.27)),
        (-0.04, _oct(0.18, 0.16, 0.76, 0.825, 0.03, 0.20)),
    ]), paint, 28))
    body.append(W("tank_cap", shapes.cylinder(0.038, 0.012, 16, "Z", location=(0, 0.20, 0.952), bevel=0.003), m["alloy"]))
    body.append(W("tank_spine", _cube((0.03, 0.30, 0.01), (0, 0.17, 0.948), bevel=0.004), graphite))
    for sx in SIDES:
        blade = [(0.475, 0.70), (0.41, 0.865), (0.25, 0.905), (0.06, 0.80), (0.10, 0.745), (0.30, 0.755)]
        body.append(W(f"shroud{sx}", _slab(blade, 0.02, sx * 0.176, rot_z=-sx * 0.08, rot_y=-sx * 0.18), paint, 30))
        wing = [(0.50, 0.615), (0.45, 0.705), (0.29, 0.73), (0.10, 0.675), (0.15, 0.575), (0.34, 0.535)]
        body.append(W(f"wing{sx}", _slab(wing, 0.018, sx * 0.178, rot_z=-sx * 0.09, rot_y=-sx * 0.10), graphite, 30))
        body.append(W(f"stripe{sx}", _slab([(0.44, 0.725), (0.30, 0.745), (0.14, 0.70), (0.30, 0.728)], 0.012, sx * 0.19, rot_z=-sx * 0.085, rot_y=-sx * 0.14), m["alloy"], 30))
    # --- radiator ----------------------------------------------------------------------------------------------
    rad_c = (0, 0.33, 0.62)
    body.append(W("radiator", _cube((0.25, 0.035, 0.21), rad_c, bevel=0.004, rotation=(0.3, 0, 0)), m["black_metal"]))
    for k in range(8):
        body.append(W(f"fin{k}", shapes.transform_bm(_cube((0.235, 0.04, 0.0035), (0, 0.004, -0.09 + k * 0.026)), rad_c, (0.3, 0, 0)), m["steel"]))
    for sx in SIDES:
        body.append(W(f"rad_tank{sx}", shapes.transform_bm(_cube((0.025, 0.05, 0.23), (sx * 0.135, 0, 0), bevel=0.006), rad_c, (0.3, 0, 0)), m["plastic_black"]))
    body.append(W("fan", shapes.cylinder(0.075, 0.03, 16, "Y", location=(0, 0.29, 0.61)), m["plastic_black"]))
    body.append(W("hose_low", shapes.tube([(0.10, 0.31, 0.53), (0.09, 0.26, 0.47), (0.07, 0.21, 0.44)], 0.012, 8, 3), m["rubber"]))
    body.append(W("hose_top", shapes.tube([(-0.10, 0.30, 0.71), (-0.08, 0.27, 0.70), (-0.05, 0.25, 0.66)], 0.012, 8, 3), m["rubber"]))
    body.append(W("coolant_bottle", _cube((0.04, 0.06, 0.08), (0.12, -0.02, 0.60), bevel=0.01), materials.pbr("M_bottle", (0.7, 0.7, 0.68), roughness=0.4)))
    # --- perimeter frame -----------------------------------------------------------------------------------------
    body.append(W("steer_head", shapes.tube([h + axis * 0.01, h - axis * 0.22], 0.03, 12, 1), frame_mat))
    for sx in SIDES:
        spar = [(sx * 0.045, hy - 0.01, hz - 0.07), (sx * 0.12, 0.25, 0.75), (sx * 0.14, 0.05, 0.665), (sx * 0.14, -0.10, 0.62), (sx * 0.135, -0.14, 0.53)]
        body.append(W(f"spar{sx}", shapes.tube(spar, 0.019, 10, 2), frame_mat))
        down = [(sx * 0.04, hy + 0.07, hz - 0.19), (sx * 0.09, 0.37, 0.52), (sx * 0.11, 0.27, 0.36)]
        body.append(W(f"down{sx}", shapes.tube(down, 0.016, 10, 3), frame_mat))
        body.append(W(f"brace{sx}", shapes.tube([(sx * 0.125, 0.22, 0.73), (sx * 0.10, 0.33, 0.50)], 0.011, 8, 1), frame_mat))
        body.append(W(f"mount{sx}", _slab([(0.30, 0.40), (0.22, 0.40), (0.24, 0.32), (0.30, 0.33)], 0.012, sx * 0.115), frame_mat))
        plate = [(-0.09, 0.60), (-0.19, 0.565), (-0.205, 0.38), (-0.13, 0.34), (-0.075, 0.42)]
        body.append(W(f"pivot_plate{sx}", _slab(plate, 0.018, sx * 0.135), frame_mat))
        body.append(W(f"pivot_bolt{sx}", shapes.cylinder(0.018, 0.012, 12, "X", location=(sx * 0.15, pivot[0], pivot[1])), m["alloy"]))
        body.append(W(f"sub{sx}", shapes.tube([(sx * 0.13, -0.08, 0.64), (sx * 0.095, -0.48, 0.79), (sx * 0.075, -0.74, 0.86)], 0.012, 8, 2), frame_mat))
        body.append(W(f"strut{sx}", shapes.tube([(sx * 0.13, -0.17, 0.55), (sx * 0.095, -0.44, 0.78)], 0.011, 8, 1), frame_mat))
    # --- engine: single cylinder, forward tilted ---------------------------------------------------------------------
    body.append(W("crankcase", shapes.cube((0.25, 0.36, 0.21), (0, 0.04, 0.34), bevel=0.05, segments=3), m["engine"]))
    body.append(W("sump", _cube((0.19, 0.24, 0.06), (0, 0.06, 0.22), bevel=0.02), m["engine"]))
    cyl_axis = Vector((0, math.sin(0.3), math.cos(0.3)))
    cyl_c = Vector((0, 0.19, 0.53))
    block = _cube((0.15, 0.13, 0.19), tuple(cyl_c), bevel=0.02, rotation=(-0.3, 0, 0))
    for k in range(5):
        block = shapes.merge(block, _cube((0.21, 0.17, 0.008), tuple(cyl_c + cyl_axis * (-0.06 + k * 0.03)), bevel=0.002, rotation=(-0.3, 0, 0)))
    body.append(W("cylinder", block, m["engine"], 30))
    body.append(W("head", _cube((0.18, 0.16, 0.07), tuple(cyl_c + cyl_axis * 0.13), bevel=0.02, rotation=(-0.3, 0, 0)), m["black_metal"]))
    body.append(W("valve_cover", _cube((0.15, 0.13, 0.035), tuple(cyl_c + cyl_axis * 0.18), bevel=0.012, rotation=(-0.3, 0, 0)), m["alloy"]))
    body.append(W("plug_cap", shapes.cylinder(0.012, 0.04, 8, "X", location=tuple(cyl_c + cyl_axis * 0.14 + Vector((0.1, 0, 0)))), m["rubber"]))
    body.append(W("clutch_cover", shapes.cylinder(0.095, 0.035, 24, "X", location=(0.14, 0.02, 0.35), bevel=0.01), m["alloy"]))
    body.append(W("clutch_boss", shapes.cylinder(0.04, 0.02, 16, "X", location=(0.165, 0.03, 0.36)), m["engine"]))
    body.append(W("stator_cover", shapes.cylinder(0.085, 0.035, 24, "X", location=(-0.135, 0.10, 0.36), bevel=0.01), m["engine"]))
    body.append(W("sprocket_cover", _slab([(-0.03, 0.47), (-0.12, 0.45), (-0.13, 0.35), (-0.02, 0.33)], 0.025, -0.135), m["plastic_black"]))
    body.append(W("intake", shapes.tube([(0, 0.13, 0.62), (0, 0.04, 0.66), (0, -0.04, 0.64)], 0.025, 10, 3), m["rubber"]))
    body.append(W("airbox", _cube((0.20, 0.16, 0.12), (0, -0.10, 0.66), bevel=0.02), m["plastic_black"]))
    # --- belly pan and underslung exhaust -------------------------------------------------------------------------
    body.append(W("belly", shapes.loft([
        (0.30, _u_section(0.16, 0.24, 0.36)),
        (0.16, _u_section(0.30, 0.165, 0.37)),
        (-0.02, _u_section(0.28, 0.17, 0.32)),
        (-0.10, _u_section(0.18, 0.20, 0.27)),
    ]), paint, 30))
    body.append(W("belly_trim", shapes.loft([
        (0.20, _u_section(0.31, 0.16, 0.20, 0.01)),
        (0.02, _u_section(0.29, 0.165, 0.20, 0.01)),
    ]), graphite, 30))
    header = [(0.0, 0.30, 0.63), (0.02, 0.36, 0.53), (0.04, 0.35, 0.33), (0.05, 0.26, 0.19), (0.05, 0.06, 0.17), (0.05, -0.08, 0.18)]
    body.append(W("header", shapes.tube(header, 0.019, 8, 3), m["steel"]))
    body.append(W("muffler", shapes.loft([
        (-0.06, _oct(0.12, 0.12, 0.14, 0.24, 0.03, x0=0.05)),
        (-0.15, _oct(0.20, 0.18, 0.125, 0.27, 0.04, x0=0.05)),
        (-0.29, _oct(0.18, 0.16, 0.14, 0.275, 0.04, x0=0.05)),
        (-0.335, _oct(0.12, 0.11, 0.16, 0.255, 0.03, x0=0.05)),
    ]), m["black_metal"], 30))
    for x in (0.02, 0.085):
        body.append(W(f"tip{x}", shapes.cylinder(0.021, 0.05, 12, "Y", location=(x, -0.345, 0.21), bevel=0.003), m["steel"]))
    # --- split seat, angular tail, grab rails, tail lamp ----------------------------------------------------------
    body.append(W("seat", shapes.loft([
        (0.00, _oct(0.18, 0.14, 0.74, 0.79, 0.02)),
        (-0.12, _oct(0.25, 0.25, 0.73, 0.805, 0.03)),
        (-0.34, _oct(0.24, 0.24, 0.74, 0.81, 0.03)),
        (-0.40, _oct(0.20, 0.18, 0.76, 0.835, 0.03)),
    ]), m["seat"], 32))
    body.append(W("pillion", shapes.loft([
        (-0.42, _oct(0.20, 0.18, 0.80, 0.875, 0.025)),
        (-0.62, _oct(0.16, 0.15, 0.83, 0.905, 0.025)),
        (-0.66, _oct(0.13, 0.10, 0.84, 0.90, 0.02)),
    ]), m["seat"], 32))
    body.append(W("tail_core", shapes.loft([
        (-0.36, _oct(0.22, 0.20, 0.70, 0.80, 0.03)),
        (-0.62, _oct(0.16, 0.16, 0.77, 0.86, 0.03)),
        (-0.87, _oct(0.08, 0.06, 0.865, 0.915, 0.02)),
    ]), paint, 30))
    for sx in SIDES:
        tail = [(-0.06, 0.725), (-0.16, 0.79), (-0.60, 0.858), (-0.88, 0.935), (-0.90, 0.905), (-0.66, 0.832), (-0.36, 0.77), (-0.20, 0.72)]
        body.append(W(f"tail{sx}", _slab(tail, 0.018, sx * 0.118, rot_z=-sx * 0.075, rot_y=-sx * 0.12), paint, 30))
        acc = [(-0.30, 0.785), (-0.62, 0.84), (-0.63, 0.822), (-0.34, 0.77)]
        body.append(W(f"tail_acc{sx}", _slab(acc, 0.012, sx * 0.13, rot_z=-sx * 0.075, rot_y=-sx * 0.12), graphite, 30))
        rail = [(sx * 0.105, -0.44, 0.80), (sx * 0.125, -0.47, 0.875), (sx * 0.13, -0.60, 0.905), (sx * 0.105, -0.72, 0.925)]
        body.append(W(f"rail{sx}", shapes.tube(rail, 0.011, 8, 3), m["alloy"]))
        body.append(W(f"led{sx}", _cube((0.05, 0.02, 0.014), (sx * 0.03, -0.888, 0.912), bevel=0.004, rotation=(0, 0, sx * 0.35)), m["tail_lamp"]))
    body.append(W("lamp_housing", _cube((0.11, 0.03, 0.035), (0, -0.875, 0.905), bevel=0.01), m["plastic_black"]))
    body.append(W("undertray", _cube((0.14, 0.26, 0.02), (0, -0.74, 0.82), bevel=0.008), m["plastic_black"]))
    body.append(W("plate_bracket", _cube((0.10, 0.16, 0.012), (0, -0.88, 0.76), bevel=0.004, rotation=(0.6, 0, 0)), m["plastic_black"]))
    body.append(W("plate", _cube((0.17, 0.006, 0.12), (0, -0.95, 0.67), bevel=0.004, rotation=(-0.2, 0, 0)), m["plate"]))
    for sx in SIDES:
        for bm, mat in _blinker((sx * 0.04, -0.90, 0.76), sx, m, 0.05):
            body.append(W(f"rblink{sx}", bm, mat))
    # --- pegs, levers, stand, shock ---------------------------------------------------------------------------------
    fx, fy, fz = foot
    for sx in SIDES:
        body.append(W(f"hanger{sx}", _slab([(-0.12, 0.47), (-0.08, 0.46), (fy + 0.025, fz + 0.015), (fy - 0.005, fz - 0.02), (-0.13, 0.42)], 0.01, sx * 0.152), m["black_metal"]))
        body.append(W(f"peg{sx}", shapes.cylinder(0.012, 0.08, 10, "X", location=(sx * fx, fy, fz)), m["rubber"]))
        body.append(W(f"p_hanger{sx}", _slab([(-0.30, 0.66), (-0.25, 0.64), (-0.35, 0.45), (-0.40, 0.47)], 0.012, sx * 0.12), m["black_metal"]))
        body.append(W(f"p_peg{sx}", shapes.cylinder(0.01, 0.07, 8, "X", location=(sx * 0.16, -0.38, 0.46)), m["rubber"]))
    body.append(W("gear_lever", shapes.tube([(-0.155, -0.03, 0.38), (-0.165, 0.06, 0.33), (-0.17, 0.12, 0.31)], 0.006, 6, 2), m["black_metal"]))
    body.append(W("brake_pedal", shapes.tube([(0.155, -0.05, 0.33), (0.165, 0.06, 0.30), (0.17, 0.12, 0.29)], 0.006, 6, 2), m["black_metal"]))
    body.append(W("stand", shapes.tube([(-0.12, -0.08, 0.26), (-0.22, -0.14, 0.04)], 0.01, 6, 1), m["black_metal"]))
    for bm, mat in _shock((0, -0.27, 0.41), (0, -0.13, 0.66), m["spring_red"], m["black_metal"], m["chrome"]):
        body.append(W("shock", bm, mat))
    B.finish(body, "body", root)

    # --- fork: conventional tubes, clamps, bars, LED face ------------------------------------------------------------
    fork = B.node("fork", (0, hy, hz), bp.fork_frame(rake), root)
    fp = []
    spread = 0.085
    for sx in SIDES:
        top = Vector((sx * spread, hy, hz)) + axis * 0.03
        fp.append(W(f"stanchion{sx}", shapes.tube([top, top - axis * 0.49], 0.019, 12, 1), m["chrome"]))
        fp.append(W(f"cap{sx}", shapes.cylinder(0.02, 0.02, 12, "Z", location=tuple(top + axis * 0.01)), m["alloy"]))
    fp.append(W("clamp_top", _cube((0.24, 0.08, 0.03), (0, hy, hz - 0.005), bevel=0.01, rotation=(rake, 0, 0)), m["black_metal"]))
    fp.append(W("clamp_bottom", _cube((0.24, 0.08, 0.04), tuple(h - axis * 0.20), bevel=0.012, rotation=(rake, 0, 0)), m["black_metal"]))
    bars_at = _bars(fp, m, grip, 0.70, 0.05, 0.08, m["black_metal"], mirror_width=0.48)
    for sx in SIDES:
        fp.append(W(f"riser{sx}", _cube((0.03, 0.035, 0.05), (sx * 0.055, bars_at[1], bars_at[2] - 0.02), bevel=0.006), m["alloy"]))
    fp.append(W("dash", _cube((0.15, 0.035, 0.09), (0, hy + 0.03, hz + 0.07), bevel=0.012, rotation=(-0.55, 0, 0)), m["plastic_black"]))
    fp.append(W("dash_lcd", _cube((0.12, 0.01, 0.06), (0, hy + 0.012, hz + 0.08), bevel=0.003, rotation=(-0.55, 0, 0)), m["lcd"]))
    fp.append(W("mask", shapes.loft([
        (hy + 0.09, _oct(0.16, 0.22, hz - 0.25, hz + 0.01, 0.05, 0.22, hz - 0.08)),
        (hy + 0.17, _oct(0.12, 0.20, hz - 0.24, hz - 0.02, 0.05, 0.20, hz - 0.09)),
        (hy + 0.235, _oct(0.05, 0.11, hz - 0.20, hz - 0.06, 0.02, 0.12, hz - 0.11)),
    ]), paint, 28))
    fp.append(W("mask_inner", shapes.loft([
        (hy + 0.16, _oct(0.19, 0.20, hz - 0.255, hz - 0.06, 0.04)),
        (hy + 0.215, _oct(0.12, 0.14, hz - 0.235, hz - 0.08, 0.03)),
    ]), m["plastic_black"], 28))
    for sx in SIDES:
        fp.append(W(f"drl{sx}", _cube((0.012, 0.012, 0.11), (sx * 0.06, hy + 0.205, hz - 0.15), bevel=0.003, rotation=(0.3, -sx * 0.35, 0)), m["drl"]))
        for bm, mat in _blinker((sx * 0.10, hy + 0.13, hz - 0.17), sx, m, 0.06):
            fp.append(W(f"fblink{sx}", bm, mat))
    fp.append(W("projector", shapes.cylinder(0.03, 0.03, 16, "Y", location=(0, hy + 0.222, hz - 0.155)), m["lamp"]))
    fp.append(W("projector_ring", shapes.transform_bm(_ring(0.036, 0.029, 0.02, 16, 0), (0, hy + 0.222, hz - 0.155), (0, 0, math.pi / 2)), m["chrome"]))
    fp.append(W("flyscreen", _cube((0.13, 0.005, 0.09), (0, hy + 0.17, hz + 0.04), bevel=0.003, rotation=(-0.45, 0, 0)), m["smoke"]))
    fp.append(W("cable_l", shapes.tube([(-0.22, grip[1] + 0.06, grip[2] - 0.02), (-0.14, hy + 0.02, hz - 0.02), (-0.06, hy + 0.06, hz - 0.16)], 0.004, 5, 3), m["rubber"]))
    fp.append(W("cable_r", shapes.tube([(0.20, grip[1] + 0.06, grip[2] - 0.01), (0.13, hy + 0.04, hz - 0.03), (0.09, hy + 0.10, hz - 0.22)], 0.004, 5, 3), m["rubber"]))
    B.finish(fp, "fork", fork)

    lower = B.node("fork_lower", (0, hy, hz), bp.fork_frame(rake), fork)
    lp = []
    for sx in SIDES:
        a = Vector((sx * spread, front[0], front[1])) + Vector((0, 0.012, 0))
        lp.append(W(f"slider{sx}", shapes.tube([a - axis * 0.02, a + axis * 0.34], 0.027, 12, 1), m["black_metal"]))
        lp.append(W(f"seal{sx}", shapes.cylinder(0.024, 0.02, 12, "Z", location=tuple(a + axis * 0.345)), m["rubber"]))
        lp.append(W(f"axle_nut{sx}", shapes.cylinder(0.016, 0.02, 6, "X", location=(sx * (spread + 0.03), front[0], front[1])), m["alloy"]))
    cy_, cz_ = _disc_at(front, 0.118, 140)
    lp.append(W("caliper", _caliper((-0.072, cy_, cz_), (0.04, 0.10, 0.045), math.radians(140 - 90), -1), m["alloy"]))
    lp.append(W("brake_hose", shapes.tube([(-0.08, cy_ + 0.01, cz_ + 0.03), (-0.11, front[0] - 0.08, front[1] + 0.25), (-0.10, *(Vector((0, front[0], front[1])) + axis * 0.36).yz)], 0.004, 5, 3), m["rubber"]))
    lp.append(W("fender", shapes.revolve_arc([(rf + 0.02, -0.055), (rf + 0.03, -0.025), (rf + 0.032, 0.025), (rf + 0.02, 0.055)], 30, 140, 14, "X", (0, front[0], front[1])), paint))
    lp.append(W("fender_brace", shapes.revolve_arc([(rf + 0.012, -0.09), (rf + 0.014, 0.09)], 85, 110, 3, "X", (0, front[0], front[1])), m["black_metal"]))
    B.finish(lp, "fork_lower", lower)
    wheel_f = B.node("wheel_F", (0, front[0], front[1]), (0, 0, 0), lower)
    _wheel(wheel_f, "wheel_F", m, rf, 0.10, 0.08, _y_spokes(rf - 0.08, 0.05), wheel_mat, m["alloy"], discs=[(-0.072, 0.14, 0.095, 12)], stripe=paint)

    # --- swingarm (box section), chain, rear wheel ---------------------------------------------------------------------
    arm = B.node("swingarm", (0, pivot[0], pivot[1]), (0, 0, 0), root)
    ap = []
    for sx in SIDES:
        x = sx * 0.12
        ap.append(W(f"arm{sx}", shapes.loft([
            (pivot[0] + 0.02, shapes.superellipse(0.035, 0.075, 4, 12, (x, pivot[1]))),
            ((pivot[0] + rear[0]) / 2, shapes.superellipse(0.035, 0.07, 4, 12, (x, (pivot[1] + rear[1]) / 2))),
            (rear[0] - 0.03, shapes.superellipse(0.03, 0.05, 4, 12, (x, rear[1]))),
        ]), frame_mat, 30))
        ap.append(W(f"adjuster{sx}", _cube((0.04, 0.05, 0.035), (sx * 0.125, rear[0] - 0.02, rear[1]), bevel=0.006), m["alloy"]))
    ap.append(W("cross", _cube((0.25, 0.06, 0.06), (0, pivot[0] - 0.08, pivot[1] - 0.005), bevel=0.012), frame_mat))
    ap.append(W("pivot_tube", shapes.cylinder(0.026, 0.27, 12, "X", location=(0, pivot[0], pivot[1])), frame_mat))
    ap.append(W("shock_mount", _cube((0.05, 0.06, 0.05), (0, pivot[0] - 0.11, pivot[1] + 0.01), bevel=0.01), frame_mat))
    ap.append(W("chain", _chain(-0.10, (pivot[0] + 0.10, pivot[1] - 0.02), 0.04, rear, 0.092), m["black_metal"]))
    ap.append(W("chain_guard", _slab([(pivot[0] - 0.04, pivot[1] + 0.075), (rear[0] + 0.10, rear[1] + 0.125), (rear[0] + 0.10, rear[1] + 0.10), (pivot[0] - 0.04, pivot[1] + 0.05)], 0.035, -0.10), m["plastic_black"]))
    ry, rz = _disc_at(rear, 0.10, 115)
    ap.append(W("rear_caliper", _caliper((0.082, ry, rz), (0.035, 0.08, 0.04), math.radians(115 - 90), 1), m["black_metal"]))
    ap.append(W("caliper_arm", _bar((ry - 0.02, rz - 0.01), (rear[0], rear[1]), 0.03, 0.03, 0.008, 0.10), m["black_metal"]))
    ap.append(W("hugger", shapes.revolve_arc([(rr + 0.02, -0.08), (rr + 0.03, 0.0), (rr + 0.02, 0.08)], 55, 115, 8, "X", (0, rear[0], rear[1])), m["plastic_black"]))
    B.finish(ap, "swingarm", arm)
    wheel_r = B.node("wheel_R", (0, rear[0], rear[1]), (0, 0, 0), arm)
    sprocket = _ring(_teeth(0.095, 30), 0.06, 0.007, 60, -0.10)
    _wheel(wheel_r, "wheel_R", m, rr, 0.13, 0.084, _y_spokes(rr - 0.084, 0.05), wheel_mat, m["alloy"],
           discs=[(0.075, 0.115, 0.075, 10)], extra=[("sprocket", sprocket, m["alloy"])], stripe=paint)

    # --- sockets ---------------------------------------------------------------------------------------------------------
    B.socket("seat", (0, seat[0], seat[1]), root)
    B.socket("hand_L", (-grip[0], grip[1], grip[2]), fork)
    B.socket("hand_R", grip, fork)
    B.socket("foot_L", (-foot[0], foot[1], foot[2]), root)
    B.socket("foot_R", foot, root)
    B.socket("exhaust", (0.05, -0.37, 0.21), root)
    B.socket("headlight", (0, hy + 0.235, hz - 0.155), fork)
    B.socket("taillight", (0, -0.89, 0.912), root)
    B.nitro_upgrades(root, (-0.19, -0.50, 0.64), m)
    return root


def _finned_cylinder(base, direction, length, r, fins, fin_r, head_len, m_engine, m_fin):
    """Air-cooled cylinder: round barrel with fins plus a finned square head, along `direction` from `base`."""
    d = Vector(direction).normalized()
    b = Vector(base)
    top = b + d * length
    out = [(_along(shapes.cylinder(r, length, 16, "Z", location=(0, 0, length / 2)), b, top), m_engine)]
    for k in range(fins):
        z = length * (0.15 + 0.8 * k / max(1, fins - 1))
        out.append((_along(shapes.cylinder(fin_r, 0.006, 12, "Z", location=(0, 0, z)), b, top), m_fin))
    head = _cube((fin_r * 2.1, fin_r * 2.0, head_len), (0, 0, length + head_len / 2), bevel=0.012)
    for k in range(3):
        head = shapes.merge(head, _cube((fin_r * 2.4, fin_r * 2.2, 0.006), (0, 0, length + 0.015 + k * head_len * 0.3)))
    out.append((_along(head, b, top), m_engine))
    out.append((_along(_cube((fin_r * 1.7, fin_r * 1.6, 0.03), (0, 0, length + head_len + 0.012), bevel=0.008), b, top), m_fin))
    return out


def _round_mirror(base, sx, reach=0.10, rise=0.05, r=0.045):
    """Bar-end mirror: short arm out and back from the bar end, round glass."""
    b = Vector(base)
    tip = b + Vector((sx * reach, -0.03, rise))
    arm = shapes.tube([b, b + Vector((sx * reach * 0.6, -0.01, rise * 0.3)), tip], 0.006, 6, 2)
    head = shapes.cylinder(r, 0.018, 14, "Y", location=tuple(tip + Vector((sx * 0.02, 0, 0.02))))
    return shapes.merge(arm, head)


# ---------------------------------------------------------------------------------------------------------------
# Rogue 800: scrambler with café details. Air-cooled 90° V-twin in a bronze trellis frame, long flat-topped
# tank, flat ribbed bench seat, twin high silencers, round headlamp with a wire guard,
# gaitered conventional fork, twin shocks, wire wheels with dual-purpose tyres.
# ---------------------------------------------------------------------------------------------------------------
def rogue(bike):
    m = _mats()
    paint = m["paint"]
    trellis = materials.pbr("M_trellis_bronze", (0.42, 0.27, 0.10), metallic=1.0, roughness=0.32)
    leather = materials.pbr("M_seat_brown", (0.10, 0.05, 0.025), roughness=0.6)
    fin_mat = materials.pbr("M_fin_alloy", (0.55, 0.55, 0.56), metallic=1.0, roughness=0.4)
    rim_mat = materials.pbr("M_rim_black", (0.03, 0.03, 0.032), metallic=1.0, roughness=0.3)
    root = B.root_node(bike)
    wb, rf, rr = bike["wheelbase"], bike["wheelRadiusFront"], bike["wheelRadiusRear"]
    front, rear = (wb / 2, rf), (-wb / 2, rr)
    rake = math.radians(25)
    hy, hz = bp.rake_point(front, rake, 0.66)
    axis = Vector((0, -math.sin(rake), math.cos(rake)))
    h = Vector((0, hy, hz))
    pivot = (-0.20, 0.40)
    seat = (-0.20, 0.80)
    grip, foot = _rider_points(seat, "upright")

    body = []
    # --- tank: long and flat-topped ------------------------------------------------------------------------
    body.append(W("tank", shapes.loft([
        (hy - 0.025, shapes.superellipse(0.20, 0.13, 2.4, 22, (0, hz - 0.075))),
        (0.32, shapes.superellipse(0.33, 0.22, 2.6, 22, (0, hz - 0.10))),
        (0.15, shapes.superellipse(0.36, 0.24, 2.8, 22, (0, 0.835))),
        (0.00, shapes.superellipse(0.28, 0.18, 2.6, 22, (0, 0.805))),
        (-0.06, shapes.superellipse(0.18, 0.09, 2.4, 22, (0, 0.795))),
    ]), paint, 40))
    body.append(W("tank_cap", shapes.cylinder(0.045, 0.016, 18, "Z", location=(0.05, 0.22, 0.95), bevel=0.004), m["chrome"]))
    # --- trellis frame ---------------------------------------------------------------------------------------------
    body.append(W("steer_head", shapes.tube([h + axis * 0.01, h - axis * 0.21], 0.03, 12, 1), trellis))
    for sx in SIDES:
        top = [Vector((sx * 0.05, hy - 0.02, hz - 0.06)), Vector((sx * 0.125, 0.20, 0.775)), Vector((sx * 0.14, -0.08, 0.735))]
        low = [Vector((sx * 0.05, hy + 0.06, hz - 0.21)), Vector((sx * 0.135, 0.24, 0.585)), Vector((sx * 0.145, -0.07, 0.55))]
        body.append(W(f"rail_top{sx}", shapes.tube(top, 0.013, 8, 1), trellis))
        body.append(W(f"rail_low{sx}", shapes.tube(low, 0.013, 8, 1), trellis))
        tp = [top[0].lerp(top[1], 0.5), top[1], top[1].lerp(top[2], 0.5), top[2]]
        lp_ = [low[0].lerp(low[1], 0.45), low[1], low[1].lerp(low[2], 0.5), low[2]]
        zig = [low[0], tp[0], lp_[0], tp[1], lp_[1], tp[2], lp_[2], tp[3], lp_[3]]
        for k in range(len(zig) - 1):
            body.append(W(f"brace{sx}{k}", shapes.tube([zig[k], zig[k + 1]], 0.010, 6, 1), trellis))
        plate = [(-0.02, 0.60), (-0.14, 0.60), (-0.25, 0.45), (-0.21, 0.34), (-0.11, 0.37), (-0.03, 0.50)]
        body.append(W(f"pivot_plate{sx}", _slab(plate, 0.02, sx * 0.145), m["alloy"]))
        body.append(W(f"pivot_bolt{sx}", shapes.cylinder(0.02, 0.012, 12, "X", location=(sx * 0.16, pivot[0], pivot[1])), m["chrome"]))
        sub_top = [(sx * 0.14, -0.08, 0.735), (sx * 0.11, -0.40, 0.765), (sx * 0.095, -0.64, 0.79)]
        sub_low = [(sx * 0.145, -0.16, 0.57), (sx * 0.11, -0.40, 0.765)]
        body.append(W(f"sub_top{sx}", shapes.tube(sub_top, 0.012, 8, 1), trellis))
        body.append(W(f"sub_low{sx}", shapes.tube(sub_low, 0.011, 8, 1), trellis))
        body.append(W(f"sub_brace{sx}", shapes.tube([(sx * 0.145, -0.16, 0.57), (sx * 0.125, -0.26, 0.75)], 0.009, 6, 1), trellis))
    hoop = [(-0.095, -0.64, 0.79), (-0.08, -0.72, 0.795), (0, -0.745, 0.80), (0.08, -0.72, 0.795), (0.095, -0.64, 0.79)]
    body.append(W("hoop", shapes.tube(hoop, 0.012, 8, 3), m["chrome"]))
    # --- engine: air-cooled 90-degree V-twin ----------------------------------------------------------------------------
    body.append(W("crankcase", shapes.cube((0.22, 0.40, 0.22), (0, 0.04, 0.36), bevel=0.06, segments=3), m["engine"]))
    body.append(W("sump", _cube((0.18, 0.26, 0.06), (0, 0.06, 0.235), bevel=0.02), fin_mat))
    fwd = Vector((0, math.sin(math.radians(48)), math.cos(math.radians(48))))
    back = Vector((0, -math.sin(math.radians(42)), math.cos(math.radians(42))))
    for name, base, d in (("front", (0, 0.12, 0.42), fwd), ("rear", (0, -0.03, 0.44), back)):
        for i, (bm, mat) in enumerate(_finned_cylinder(base, d, 0.15, 0.052, 5, 0.072, 0.07, m["engine"], fin_mat)):
            body.append(W(f"cyl_{name}{i}", bm, mat, 30))
    body.append(W("clutch_cover", shapes.cylinder(0.088, 0.035, 24, "X", location=(0.13, 0.11, 0.36), bevel=0.01), m["alloy"]))
    body.append(W("clutch_ring", shapes.cylinder(0.05, 0.02, 18, "X", location=(0.155, 0.11, 0.36)), m["engine"]))
    body.append(W("alt_cover", shapes.cylinder(0.09, 0.035, 24, "X", location=(-0.125, 0.07, 0.36), bevel=0.01), m["alloy"]))
    body.append(W("sprocket_cover", _slab([(-0.05, 0.44), (-0.14, 0.42), (-0.15, 0.33), (-0.05, 0.31)], 0.025, -0.13), m["black_metal"]))
    body.append(W("throttle_body", shapes.tube([(0, 0.05, 0.60), (0.05, 0.0, 0.65), (0.10, -0.03, 0.655)], 0.026, 10, 2), m["alloy"]))
    body.append(W("intake_trumpet", shapes.cylinder(0.034, 0.03, 14, "X", location=(0.115, -0.03, 0.655)), m["chrome"]))
    body.append(W("skid_plate", shapes.loft([
        (0.34, _u_section(0.14, 0.20, 0.32, 0.008)),
        (0.18, _u_section(0.22, 0.155, 0.26, 0.008)),
        (-0.10, _u_section(0.20, 0.165, 0.24, 0.008)),
    ]), m["alloy"], 30))
    oil_c = (0, 0.365, 0.44)
    body.append(W("oil_cooler", _cube((0.20, 0.03, 0.10), oil_c, bevel=0.006, rotation=(0.25, 0, 0)), m["black_metal"]))
    for k in range(5):
        body.append(W(f"oil_fin{k}", shapes.transform_bm(_cube((0.19, 0.035, 0.004), (0, 0.002, -0.04 + k * 0.02)), oil_c, (0.25, 0, 0)), fin_mat))
    for sx in SIDES:
        body.append(W(f"oil_line{sx}", shapes.tube([(sx * 0.09, 0.355, 0.40), (sx * 0.10, 0.30, 0.34), (sx * 0.10, 0.18, 0.32)], 0.007, 6, 2), m["black_metal"]))
    # --- exhaust: two headers into twin high silencers on the right ------------------------------------------------------
    fp_port = Vector((0, 0.12, 0.42)) + fwd * 0.20
    rp_port = Vector((0, -0.03, 0.44)) + back * 0.20
    h_front = [fp_port + Vector((0.02, 0.03, 0)), (0.05, 0.37, 0.50), (0.07, 0.36, 0.30), (0.10, 0.22, 0.20), (0.16, 0.0, 0.25), (0.19, -0.18, 0.47), (0.21, -0.28, 0.58)]
    h_rear = [rp_port + Vector((0.04, -0.02, 0)), (0.12, -0.24, 0.62), (0.18, -0.30, 0.66), (0.21, -0.33, 0.69)]
    body.append(W("header_front", shapes.tube(h_front, 0.02, 8, 3), m["chrome"]))
    body.append(W("header_rear", shapes.tube(h_rear, 0.02, 8, 3), m["chrome"]))
    for name, a, b in (("silencer_up", (0.215, -0.31, 0.70), (0.20, -0.64, 0.815)), ("silencer_low", (0.215, -0.27, 0.59), (0.205, -0.62, 0.705))):
        prof = [(0.0, 0.0), (0.03, 0.0), (0.042, 0.04), (0.042, 0.31), (0.035, 0.335), (0.02, 0.35), (0.0, 0.35)]
        body.append(W(name, _along(shapes.revolve(prof, 16, "Z"), a, b), m["black_metal"], 30))
        body.append(W(f"{name}_tip", _along(shapes.cylinder(0.018, 0.04, 10, "Z", location=(0, 0, 0.36)), a, b), m["chrome"]))
        body.append(W(f"{name}_band", _along(shapes.cylinder(0.046, 0.02, 16, "Z", location=(0, 0, 0.05)), a, b), m["chrome"]))
    shield = shapes.revolve_arc([(0.052, 0.06), (0.054, 0.20), (0.052, 0.30)], -40, 70, 8, "Z")
    body.append(W("heat_shield", _along(shield, (0.24, -0.29, 0.645), (0.225, -0.63, 0.76)), m["chrome"], 30))
    body.append(W("silencer_strap", shapes.tube([(0.20, -0.56, 0.77), (0.14, -0.55, 0.78), (0.11, -0.52, 0.775)], 0.007, 6, 2), m["black_metal"]))
    # --- bench seat, side covers, tail --------------------------------------------------------------------------------------
    body.append(W("seat_pan", shapes.loft([
        (0.00, shapes.superellipse(0.20, 0.04, 3, 16, (0, 0.745))),
        (-0.64, shapes.superellipse(0.24, 0.04, 3, 16, (0, 0.765))),
    ]), m["plastic_black"]))
    body.append(W("seat", shapes.loft([
        (0.02, shapes.superellipse(0.16, 0.05, 3.2, 20, (0, 0.765))),
        (-0.06, shapes.superellipse(0.27, 0.075, 3.2, 20, (0, 0.785))),
        (-0.60, shapes.superellipse(0.27, 0.08, 3.2, 20, (0, 0.80))),
        (-0.68, shapes.superellipse(0.22, 0.07, 3.0, 20, (0, 0.80))),
    ]), leather, 40))
    for k in range(6):
        y = -0.10 - k * 0.08
        top = 0.8225 + (-0.06 - y) / 0.54 * 0.0175
        body.append(W(f"rib{k}", _cube((0.22, 0.014, 0.006), (0, y, top - 0.001), bevel=0.002), leather))
    for sx in SIDES:
        oval = [(-0.25 + 0.10 * math.cos(t), 0.65 + 0.07 * math.sin(t)) for t in [i * 2 * math.pi / 14 for i in range(14)]]
        body.append(W(f"side_cover{sx}", _slab(oval, 0.016, sx * 0.135, rot_z=-sx * 0.05), paint, 40))
        body.append(W(f"airbox_side{sx}", _slab([(-0.08, 0.70), (-0.34, 0.74), (-0.36, 0.60), (-0.10, 0.56)], 0.01, sx * 0.118), m["plastic_black"]))
    body.append(W("tail_lamp", _cube((0.12, 0.025, 0.025), (0, -0.76, 0.77), bevel=0.008), m["tail_lamp"]))
    body.append(W("tail_lamp_body", _cube((0.14, 0.05, 0.035), (0, -0.735, 0.765), bevel=0.01), m["black_metal"]))
    body.append(W("rear_fender", shapes.revolve_arc([(rr + 0.03, -0.07), (rr + 0.035, 0.0), (rr + 0.03, 0.07)], 100, 140, 6, "X", (0, rear[0], rear[1])), m["black_metal"]))
    # --- pegs, controls, stand ----------------------------------------------------------------------------------------------
    fx, fy, fz = foot
    for sx in SIDES:
        body.append(W(f"hanger{sx}", _slab([(-0.12, 0.42), (-0.08, 0.40), (fy + 0.03, fz + 0.015), (fy - 0.005, fz - 0.02), (-0.13, 0.37)], 0.012, sx * 0.158), m["black_metal"]))
        peg = shapes.cylinder(0.014, 0.09, 8, "X", location=(sx * (fx + 0.005), fy, fz))
        for k in range(3):
            peg = shapes.merge(peg, _cube((0.09, 0.004, 0.008), (sx * (fx + 0.005), fy - 0.01 + k * 0.01, fz + 0.014)))
        body.append(W(f"peg{sx}", peg, m["alloy"]))
        body.append(W(f"p_peg{sx}", shapes.cylinder(0.011, 0.07, 8, "X", location=(sx * 0.17, -0.40, 0.48)), m["alloy"]))
        body.append(W(f"p_hanger{sx}", _slab([(-0.30, 0.68), (-0.26, 0.66), (-0.37, 0.47), (-0.42, 0.49)], 0.012, sx * 0.135), m["black_metal"]))
    body.append(W("gear_lever", shapes.tube([(-0.165, -0.04, 0.37), (-0.17, 0.06, 0.33), (-0.175, 0.13, 0.31)], 0.006, 6, 2), m["black_metal"]))
    body.append(W("brake_pedal", shapes.tube([(0.165, -0.06, 0.33), (0.17, 0.06, 0.30), (0.175, 0.13, 0.29)], 0.006, 6, 2), m["black_metal"]))
    body.append(W("stand", shapes.tube([(-0.12, -0.10, 0.25), (-0.23, -0.16, 0.04)], 0.01, 6, 1), m["black_metal"]))
    B.finish(body, "body", root)

    # --- fork: chrome stanchions, gaiters, round headlamp with guard, wide bar ------------------------------------------------
    fork = B.node("fork", (0, hy, hz), bp.fork_frame(rake), root)
    fp = []
    spread = 0.09
    for sx in SIDES:
        top = Vector((sx * spread, hy, hz)) + axis * 0.03
        fp.append(W(f"stanchion{sx}", shapes.tube([top, top - axis * 0.44], 0.0205, 12, 1), m["chrome"]))
        fp.append(W(f"cap{sx}", shapes.cylinder(0.021, 0.02, 12, "Z", location=tuple(top + axis * 0.01)), m["alloy"]))
        ear = Vector((sx * (spread + 0.03), hy, hz)) - axis * 0.10
        fp.append(W(f"ear{sx}", shapes.tube([ear - axis * 0.05 + Vector((-sx * 0.025, 0, 0)), ear + Vector((0, 0.10, -0.02))], 0.012, 8, 1), m["black_metal"]))
    fp.append(W("clamp_top", _cube((0.25, 0.08, 0.03), (0, hy, hz - 0.005), bevel=0.01, rotation=(rake, 0, 0)), m["alloy"]))
    fp.append(W("clamp_bottom", _cube((0.25, 0.08, 0.04), tuple(h - axis * 0.19), bevel=0.012, rotation=(rake, 0, 0)), m["black_metal"]))
    bw, rise, sweep = 0.72, 0.06, 0.12
    bars_at = _bars(fp, m, grip, bw, rise, sweep, m["black_metal"], mirrors=False)
    for sx in SIDES:
        fp.append(W(f"riser{sx}", shapes.tube([(sx * 0.05, hy - 0.015, hz + 0.01), (sx * 0.05, bars_at[1] + 0.01, bars_at[2] - 0.01)], 0.015, 8, 1), m["alloy"]))
        fp.append(W(f"mirror{sx}", _round_mirror((sx * (bw / 2 + 0.01), grip[1] - 0.005, grip[2]), sx), m["chrome"]))
    lamp_c = (0, hy + 0.13, hz - 0.12)
    shell, lens = bp.headlamp_round(0.085, 0.075)
    fp.append(W("lamp_shell", shapes.transform_bm(shell, lamp_c, (0.12, 0, 0)), m["black_metal"]))
    fp.append(W("lamp_lens", shapes.transform_bm(lens, lamp_c, (0.12, 0, 0)), m["lamp"]))
    fp.append(W("lamp_bezel", shapes.transform_bm(_ring(0.09, 0.078, 0.014, 24, 0), lamp_c, (0.12, 0, math.pi / 2)), m["chrome"]))
    guard = None
    for zz in (-0.035, 0.0, 0.035):
        w = math.sqrt(max(0.0, 0.082 ** 2 - zz ** 2))
        g = shapes.tube([(-w, 0.025, zz), (w, 0.025, zz)], 0.0035, 5, 1)
        guard = g if guard is None else shapes.merge(guard, g)
    guard = shapes.merge(guard, shapes.tube([(0, 0.025, -0.082), (0, 0.025, 0.082)], 0.0035, 5, 1))
    fp.append(W("lamp_guard", shapes.transform_bm(guard, lamp_c, (0.12, 0, 0)), m["black_metal"]))
    fp.append(W("gauge", shapes.transform_bm(shapes.cylinder(0.05, 0.035, 20, "Y", bevel=0.006), (0.0, hy - 0.005, hz + 0.075), (-0.9, 0, 0)), m["chrome"]))
    fp.append(W("gauge_face", shapes.transform_bm(shapes.cylinder(0.043, 0.01, 20, "Y"), (0.0, hy - 0.025, hz + 0.09), (-0.9, 0, 0)), m["lcd"]))
    for sx in SIDES:
        for bm, mat in _blinker((sx * 0.13, hy + 0.06, hz - 0.13), sx, m, 0.05, (0.03, 0.035, 0.03)):
            fp.append(W(f"fblink{sx}", bm, mat))
    for sx, name in ((-1, "cable_l"), (1, "cable_r")):
        fp.append(W(name, shapes.tube([(sx * 0.16, bars_at[1] - 0.01, bars_at[2] + 0.01), (sx * 0.12, bars_at[1] + 0.06, bars_at[2] - 0.01),
                                       (sx * 0.11, hy + 0.08, hz - 0.06), (sx * 0.11, hy + 0.11, hz - 0.20)], 0.004, 5, 3), m["rubber"]))
    B.finish(fp, "fork", fork)

    lower = B.node("fork_lower", (0, hy, hz), bp.fork_frame(rake), fork)
    lp = []
    for sx in SIDES:
        a = Vector((sx * spread, front[0], front[1])) + Vector((0, 0.012, 0))
        lp.append(W(f"slider{sx}", shapes.tube([a - axis * 0.02, a + axis * 0.27], 0.028, 12, 1), m["alloy"]))
        prof = []
        for k in range(9):
            prof.append((0.034 if k % 2 else 0.027, k * 0.017))
        lp.append(W(f"gaiter{sx}", _along(shapes.revolve(prof, 12, "Z"), a + axis * 0.27, a + axis * 0.40), m["rubber"], 50))
    cy_, cz_ = _disc_at(front, 0.135, 140)
    lp.append(W("caliper", _caliper((0.078, cy_, cz_), (0.04, 0.11, 0.05), math.radians(140 - 90), 1), m["black_metal"]))
    lp.append(W("fender", shapes.revolve_arc([(rf + 0.02, -0.06), (rf + 0.03, -0.03), (rf + 0.032, 0.03), (rf + 0.02, 0.06)], 25, 135, 14, "X", (0, front[0], front[1])), paint))
    lp.append(W("fork_brace", shapes.revolve_arc([(rf + 0.012, -0.10), (rf + 0.014, 0.10)], 80, 105, 3, "X", (0, front[0], front[1])), m["alloy"]))
    B.finish(lp, "fork_lower", lower)
    wheel_f = B.node("wheel_F", (0, front[0], front[1]), (0, 0, 0), lower)
    _wheel(wheel_f, "wheel_F", m, rf, 0.11, 0.088, bp.wire_spokes(rf - 0.088, 0.045, 0.08, 32), m["chrome"], rim_mat,
           discs=[(0.075, 0.16, 0.11, 0)], tread=True, hub=(0.055, 0.12))

    # --- swingarm, twin shocks, chain, rear wheel ------------------------------------------------------------------------------
    arm = B.node("swingarm", (0, pivot[0], pivot[1]), (0, 0, 0), root)
    ap = []
    for sx in SIDES:
        x = sx * 0.125
        ap.append(W(f"arm{sx}", shapes.loft([
            (pivot[0] + 0.02, shapes.superellipse(0.035, 0.065, 3, 12, (x, pivot[1]))),
            (rear[0] - 0.03, shapes.superellipse(0.03, 0.045, 3, 12, (x, rear[1]))),
        ]), m["black_metal"], 30))
        ap.append(W(f"adjuster{sx}", _cube((0.04, 0.05, 0.035), (sx * 0.13, rear[0] - 0.02, rear[1]), bevel=0.006), m["alloy"]))
        for bm, mat in _shock((sx * 0.135, rear[0] + 0.08, rear[1] + 0.05), (sx * 0.12, -0.49, 0.765), m["chrome"], m["black_metal"], m["chrome"], 0.02, 0.034, 6, 0.0055, True):
            ap.append(W(f"shock{sx}", bm, mat))
    ap.append(W("cross", _cube((0.26, 0.05, 0.05), (0, pivot[0] - 0.08, pivot[1]), bevel=0.01), m["black_metal"]))
    ap.append(W("pivot_tube", shapes.cylinder(0.026, 0.28, 12, "X", location=(0, pivot[0], pivot[1])), m["black_metal"]))
    ap.append(W("chain", _chain(-0.105, (pivot[0] + 0.12, pivot[1] - 0.02), 0.04, rear, 0.10), m["black_metal"]))
    ap.append(W("chain_guard", _slab([(pivot[0] - 0.03, pivot[1] + 0.075), (rear[0] + 0.12, rear[1] + 0.13), (rear[0] + 0.12, rear[1] + 0.105), (pivot[0] - 0.03, pivot[1] + 0.05)], 0.035, -0.105), m["chrome"]))
    ry, rz = _disc_at(rear, 0.10, 300)
    ap.append(W("rear_caliper", _caliper((0.082, ry, rz), (0.035, 0.08, 0.04), math.radians(300 - 90), 1), m["black_metal"]))
    ap.append(W("plate_arm", shapes.tube([(0.13, rear[0] + 0.02, rear[1] + 0.03), (0.15, rear[0] - 0.05, rear[1] + 0.20), (0.08, rear[0] - 0.13, rear[1] + 0.28)], 0.01, 6, 2), m["black_metal"]))
    ap.append(W("plate", _cube((0.17, 0.006, 0.12), (0, rear[0] - 0.15, rear[1] + 0.27), bevel=0.004, rotation=(-0.15, 0, 0)), m["plate"]))
    ap.append(W("plate_holder", _cube((0.19, 0.01, 0.14), (0, rear[0] - 0.143, rear[1] + 0.27), bevel=0.004, rotation=(-0.15, 0, 0)), m["black_metal"]))
    for sx in SIDES:
        for bm, mat in _blinker((sx * 0.09, rear[0] - 0.14, rear[1] + 0.35), sx, m, 0.04, (0.03, 0.035, 0.03)):
            ap.append(W(f"rblink{sx}", bm, mat))
    ap.append(W("plate_lamp", _cube((0.06, 0.03, 0.02), (0, rear[0] - 0.14, rear[1] + 0.345), bevel=0.006), m["tail_lamp"]))
    B.finish(ap, "swingarm", arm)
    wheel_r = B.node("wheel_R", (0, rear[0], rear[1]), (0, 0, 0), arm)
    sprocket = _ring(_teeth(0.10, 24), 0.065, 0.007, 48, -0.105)
    _wheel(wheel_r, "wheel_R", m, rr, 0.15, 0.09, bp.wire_spokes(rr - 0.09, 0.045, 0.08, 32), m["chrome"], rim_mat,
           discs=[(0.08, 0.12, 0.08, 0)], tread=True, hub=(0.055, 0.12), extra=[("sprocket", sprocket, m["alloy"])])

    B.socket("seat", (0, seat[0], seat[1]), root)
    B.socket("hand_L", (-grip[0], grip[1], grip[2]), fork)
    B.socket("hand_R", grip, fork)
    B.socket("foot_L", (-foot[0], foot[1], foot[2]), root)
    B.socket("foot_R", foot, root)
    B.socket("exhaust", (0.20, -0.66, 0.825), root)
    B.socket("headlight", (lamp_c[0], lamp_c[1] + 0.02, lamp_c[2]), fork)
    B.socket("taillight", (0, -0.775, 0.77), root)
    B.nitro_upgrades(root, (-0.20, -0.46, 0.62), m)
    return root


# ---------------------------------------------------------------------------------------------------------------
# Apex 1000: supersport. Inline four in an alloy twin-spar frame, full fairing in three panels per side with
# seams and vents, twin LED headlights and a central ram-air intake, bubble screen, clip-ons and rear-sets,
# high split tail, short side silencer, gold upside-down fork, twin floating discs and radial calipers.
# ---------------------------------------------------------------------------------------------------------------
def apex(bike):
    m = _mats()
    paint = m["paint"]
    spar_mat = materials.pbr("M_spar_alloy", (0.50, 0.51, 0.53), metallic=1.0, roughness=0.42)
    gold = materials.pbr("M_gold_anodised", (0.85, 0.55, 0.12), metallic=1.0, roughness=0.25)
    graphite = materials.pbr("M_graphite", (0.05, 0.052, 0.056), roughness=0.45)
    carbon = materials.pbr("M_carbon", (0.025, 0.025, 0.03), roughness=0.25, coat=1.0)
    titanium = materials.pbr("M_titanium", (0.45, 0.42, 0.40), metallic=1.0, roughness=0.3)
    caliper_mat = materials.pbr("M_caliper_red", (0.55, 0.03, 0.02), metallic=0.3, roughness=0.35, coat=0.6)
    wheel_mat = materials.pbr("M_wheel_black", (0.02, 0.02, 0.022), metallic=1.0, roughness=0.35)
    root = B.root_node(bike)
    wb, rf, rr = bike["wheelbase"], bike["wheelRadiusFront"], bike["wheelRadiusRear"]
    front, rear = (wb / 2, rf), (-wb / 2, rr)
    rake = math.radians(23.5)
    hy, hz = bp.rake_point(front, rake, 0.78)
    axis = Vector((0, -math.sin(rake), math.cos(rake)))
    h = Vector((0, hy, hz))
    pivot = (-0.14, 0.47)
    seat = (-0.22, 0.84)
    grip, foot = _rider_points(seat, "sport_tuck")

    body = []
    # --- upper cowl: nose with twin LED eyes and a ram-air mouth ------------------------------------------------------
    nose_secs = [
        (0.40, _sect(0.40, 0.28, 0.64, 0.97, 0.46, 0.85)),
        (0.52, _sect(0.36, 0.24, 0.66, 0.97, 0.42, 0.83)),
        (0.64, _sect(0.27, 0.16, 0.69, 0.94, 0.33, 0.81)),
        (0.74, _sect(0.13, 0.08, 0.725, 0.87, 0.19, 0.79)),
        (0.815, _sect(0.02, 0.015, 0.772, 0.805, 0.03, 0.788)),
    ]
    nose = _Surf(nose_secs)
    body.append(W("nose", shapes.loft(nose_secs), paint, 40))
    for sx in SIDES:
        t = (lambda a: a) if sx > 0 else (lambda a: 10 - a)
        k = sx  # slits rise toward the rear on both sides
        t0, t1 = sorted((t(18.4), t(19.95)))
        body.append(W(f"eye_socket{sx}", nose.patch(1.9, 2.97, t0, t1, 0.002, 6, 2, skew=k * 0.8), m["plastic_black"], 40))
        t0, t1 = sorted((t(18.75), t(19.7)))
        body.append(W(f"eye{sx}", nose.patch(2.05, 2.9, t0, t1, 0.0045, 5, 2, skew=k * 0.8), m["lamp"], 40))
        t0, t1 = sorted((t(18.85), t(19.0)))
        body.append(W(f"eye_drl{sx}", nose.patch(1.4, 2.6, t0, t1, 0.0055, 6, 1, skew=k * 1.1), m["drl"], 40))
        t0, t1 = sorted((t(17.2), t(17.45)))
        body.append(W(f"nose_seam{sx}", nose.patch(0.05, 2.2, t0, t1, 0.002, 8, 1), m["plastic_black"], 40))
    body.append(W("ram_air", nose.patch(2.6, 3.85, 13.0, 17.0, 0.003, 6, 4), m["plastic_black"], 40))
    # bubble screen and dash
    def screen(u, v):
        hw = 0.145 - 0.03 * v
        x = (u - 0.5) * 2 * hw
        y = 0.635 - 0.23 * v - 0.9 * x * x
        z = 0.952 + 0.17 * v - 1.4 * x * x + 0.025 * math.sin(math.pi * v)
        return (x, y, z)
    body.append(W("screen", shapes.sheet(screen, 10, 6, 0.004), m["smoke"], 50))
    body.append(W("screen_trim", shapes.tube([screen(u / 8, 0.0) for u in range(9)], 0.005, 5, 1), m["plastic_black"]))
    body.append(W("dash", _cube((0.17, 0.04, 0.10), (0, 0.445, 1.0), bevel=0.01, rotation=(-0.75, 0, 0)), m["plastic_black"]))
    body.append(W("dash_tft", _cube((0.14, 0.01, 0.07), (0, 0.425, 1.012), bevel=0.003, rotation=(-0.75, 0, 0)), m["lcd"]))
    for sx in SIDES:
        base = Vector((sx * 0.19, 0.50, 0.935))
        tip = Vector((sx * 0.29, 0.49, 0.995))
        body.append(W(f"mirror_stalk{sx}", shapes.tube([base, base + Vector((sx * 0.05, 0.0, 0.04)), tip], 0.008, 6, 2), m["plastic_black"]))
        body.append(W(f"mirror{sx}", _cube((0.10, 0.04, 0.05), tuple(tip + Vector((sx * 0.035, 0, 0.012))), bevel=0.012, rotation=(0, sx * 0.1, 0)), m["plastic_black"]))
        body.append(W(f"mirror_blink{sx}", _cube((0.08, 0.008, 0.01), tuple(tip + Vector((sx * 0.04, 0.021, 0.0))), bevel=0.003, rotation=(0, sx * 0.1, 0)), m["amber"]))
        body.append(W(f"mirror_glass{sx}", _cube((0.085, 0.006, 0.038), tuple(tip + Vector((sx * 0.035, -0.021, 0.012))), rotation=(0, sx * 0.1, 0)), m["chrome"]))

    # --- side fairings: three panels per side over a black liner, vents and gills -----------------------------------
    def width(y, z):
        base = _table([(0.15, 0.10), (0.25, 0.165), (0.40, 0.205), (0.55, 0.215), (0.70, 0.205), (0.85, 0.18), (0.95, 0.16)], z)
        return base * (1.0 - max(0.0, y - 0.40) * 1.0) * (1.0 - max(0.0, 0.12 - y) * 0.5)
    upper = ([(0.43, 0.665), (0.47, 0.79), (0.50, 0.905)], [(0.07, 0.64), (0.11, 0.745), (0.15, 0.845)])
    mid = ([(0.385, 0.42), (0.42, 0.645)], [(0.00, 0.40), (0.06, 0.622)])
    lower = ([(0.36, 0.20), (0.375, 0.405)], [(-0.05, 0.19), (-0.01, 0.385)])
    for sx in SIDES:
        body.append(W(f"liner{sx}", _ruled([(0.37, 0.19), (0.45, 0.70), (0.49, 0.88)], [(-0.04, 0.19), (0.04, 0.62), (0.13, 0.83)], width, sx, 6, 6, 0.004, -0.012), m["plastic_black"], 40))
        body.append(W(f"fair_upper{sx}", _ruled(*upper, width, sx, 10, 5), paint, 40))
        body.append(W(f"fair_mid{sx}", _ruled(*mid, width, sx, 10, 4), paint, 40))
        body.append(W(f"fair_lower{sx}", _ruled(*lower, width, sx, 10, 4), graphite, 40))
        body.append(W(f"vent{sx}", _ruled([(0.41, 0.70), (0.43, 0.785)], [(0.22, 0.69), (0.25, 0.79)], width, sx, 5, 2, 0.003, 0.004), m["plastic_black"], 40))
        for k, z in enumerate((0.715, 0.745, 0.772)):
            body.append(W(f"slat{sx}{k}", _ruled([(0.425, z), (0.425, z + 0.01)], [(0.24, z - 0.005), (0.24, z + 0.005)], width, sx, 4, 1, 0.003, 0.009), paint, 40))
        for k in range(3):
            o = k * 0.055
            body.append(W(f"gill{sx}{k}", _ruled([(0.30 - o, 0.46), (0.335 - o, 0.585)], [(0.28 - o, 0.46), (0.315 - o, 0.585)], width, sx, 1, 3, 0.003, 0.004), m["plastic_black"], 40))
        body.append(W(f"accent{sx}", _ruled([(0.38, 0.44), (0.40, 0.455)], [(0.02, 0.415), (0.03, 0.43)], width, sx, 8, 1, 0.003, 0.004), m["plastic_black"], 40))
    body.append(W("belly", shapes.loft([
        (0.37, _u_section(0.18, 0.205, 0.26, 0.01)),
        (0.20, _u_section(0.36, 0.17, 0.25, 0.01)),
        (-0.04, _u_section(0.30, 0.185, 0.25, 0.01)),
    ]), graphite, 35))
    # --- tank cover and twin-spar frame ---------------------------------------------------------------------------------
    body.append(W("tank", shapes.loft([
        (0.37, _sect(0.24, 0.16, 0.86, 1.0, 0.26, 0.93, 18)),
        (0.22, _sect(0.36, 0.28, 0.82, 1.025, 0.40, 0.92, 18)),
        (0.04, _sect(0.30, 0.24, 0.81, 0.975, 0.34, 0.89, 18)),
        (-0.08, _sect(0.22, 0.16, 0.82, 0.895, 0.24, 0.86, 18)),
    ]), paint, 40))
    body.append(W("tank_cap", shapes.cylinder(0.04, 0.008, 16, "Z", location=(0, 0.20, 1.024)), m["alloy"]))
    for sx in SIDES:
        spar = [(0.42, 0.97), (0.14, 0.855), (-0.06, 0.76), (-0.17, 0.60), (-0.205, 0.52), (-0.20, 0.40), (-0.11, 0.40),
                (-0.10, 0.54), (-0.03, 0.66), (0.14, 0.76), (0.44, 0.86)]
        body.append(W(f"spar{sx}", _slab(spar, 0.04, sx * 0.15, rot_z=sx * 0.08), spar_mat, 30))
        body.append(W(f"pivot_bolt{sx}", shapes.cylinder(0.022, 0.012, 12, "X", location=(sx * 0.19, pivot[0], pivot[1])), m["black_metal"]))
        body.append(W(f"sub{sx}", shapes.tube([(sx * 0.12, -0.06, 0.78), (sx * 0.09, -0.40, 0.84), (sx * 0.07, -0.70, 0.93)], 0.012, 8, 1), m["black_metal"]))
    body.append(W("steer_head", shapes.tube([h + axis * 0.01, h - axis * 0.22], 0.032, 12, 1), spar_mat))
    # --- engine (mostly behind the fairing), radiator, headers and side silencer ------------------------------------
    body.append(W("crankcase", shapes.cube((0.34, 0.34, 0.22), (0, 0.10, 0.34), bevel=0.05, segments=3), m["engine"]))
    body.append(W("block", _cube((0.32, 0.17, 0.22), (0, 0.18, 0.55), bevel=0.03, rotation=(-0.5, 0, 0)), m["engine"]))
    body.append(W("cam_cover", _cube((0.30, 0.15, 0.05), (0, 0.24, 0.68), bevel=0.02, rotation=(-0.5, 0, 0)), m["black_metal"]))
    body.append(W("clutch_cover", shapes.cylinder(0.09, 0.03, 20, "X", location=(0.175, 0.02, 0.36), bevel=0.008), m["alloy"]))
    body.append(W("stator_cover", shapes.cylinder(0.075, 0.03, 20, "X", location=(-0.175, 0.10, 0.36), bevel=0.008), m["alloy"]))
    rad_c = (0, 0.385, 0.63)
    body.append(W("radiator", _cube((0.40, 0.04, 0.26), rad_c, bevel=0.005, rotation=(0.35, 0, 0)), m["black_metal"]))
    for k in range(7):
        body.append(W(f"rad_fin{k}", shapes.transform_bm(_cube((0.38, 0.045, 0.004), (0, 0.003, -0.105 + k * 0.035)), rad_c, (0.35, 0, 0)), m["steel"]))
    for i, x in enumerate((-0.105, -0.035, 0.035, 0.105)):
        hdr = [(x, 0.30, 0.58), (x, 0.355, 0.46), (x * 0.8, 0.33, 0.28), (x * 0.45 + 0.02, 0.22, 0.175), (0.05, 0.06, 0.16)]
        body.append(W(f"header{i}", shapes.tube(hdr, 0.017, 8, 3), titanium))
    body.append(W("collector", shapes.tube([(0.05, 0.06, 0.16), (0.08, -0.02, 0.17), (0.15, -0.09, 0.21), (0.175, -0.13, 0.245)], 0.032, 10, 3), titanium))
    can_a, can_b = (0.175, -0.12, 0.24), (0.205, -0.46, 0.40)
    can = shapes.loft([
        (0.0, shapes.superellipse(0.085, 0.095, 3.6, 16)),
        (0.05, shapes.superellipse(0.12, 0.13, 3.6, 16)),
        (0.30, shapes.superellipse(0.11, 0.125, 3.6, 16)),
        (0.36, shapes.superellipse(0.085, 0.10, 3.2, 16)),
    ])
    body.append(W("can", _along_y(can, can_a, can_b), titanium, 30))
    body.append(W("can_cap", _along_y(shapes.cylinder(0.042, 0.03, 16, "Y", location=(0, 0.37, 0)), can_a, can_b), carbon))
    for x in (-0.02, 0.02):
        body.append(W(f"can_tip{x}", _along_y(shapes.cylinder(0.016, 0.03, 10, "Y", location=(x, 0.39, 0)), can_a, can_b), titanium))
    body.append(W("can_strap", _along_y(shapes.cylinder(0.068, 0.02, 16, "Y", location=(0, 0.22, 0)), can_a, can_b), carbon))
    # --- seat, high tail, pillion cowl, lamps, tail tidy --------------------------------------------------------------
    body.append(W("seat", shapes.loft([
        (-0.05, _sect(0.20, 0.16, 0.80, 0.83, 0.22, 0.815, 16)),
        (-0.14, _sect(0.27, 0.24, 0.80, 0.845, 0.28, 0.825, 16)),
        (-0.36, _sect(0.24, 0.20, 0.81, 0.855, 0.25, 0.835, 16)),
        (-0.43, _sect(0.17, 0.13, 0.83, 0.875, 0.18, 0.85, 16)),
    ]), m["seat"], 40))
    tail_secs = [
        (-0.20, _sect(0.22, 0.22, 0.735, 0.82, 0.27, 0.785)),
        (-0.45, _sect(0.20, 0.18, 0.79, 0.885, 0.24, 0.845)),
        (-0.70, _sect(0.14, 0.10, 0.86, 0.975, 0.17, 0.925)),
        (-0.85, _sect(0.05, 0.035, 0.94, 0.995, 0.06, 0.97)),
    ]
    tail = _Surf(tail_secs)
    body.append(W("tail", shapes.loft(tail_secs), paint, 40))
    body.append(W("cowl", shapes.loft([
        (-0.43, _sect(0.17, 0.11, 0.85, 0.915, 0.19, 0.885, 16)),
        (-0.62, _sect(0.14, 0.09, 0.88, 0.965, 0.16, 0.925, 16)),
        (-0.72, _sect(0.08, 0.05, 0.91, 0.975, 0.10, 0.945, 16)),
    ]), paint, 40))
    for sx in SIDES:
        t = (lambda a: a) if sx > 0 else (lambda a: 10 - a)
        t0, t1 = sorted((t(16.8), t(18.6)))
        body.append(W(f"tail_vent{sx}", tail.patch(0.35, 1.25, t0, t1, 0.003, 6, 3), m["plastic_black"], 40))
        t0, t1 = sorted((t(19.3), t(19.6)))
        body.append(W(f"tail_stripe{sx}", tail.patch(0.2, 2.6, t0, t1, 0.003, 10, 1), graphite, 40))
        body.append(W(f"tail_led{sx}", _cube((0.06, 0.016, 0.013), (sx * 0.032, -0.835, 0.948), bevel=0.004, rotation=(0, 0, -sx * 0.5)), m["tail_lamp"]))
    body.append(W("tail_lamp", _cube((0.05, 0.02, 0.02), (0, -0.855, 0.962), bevel=0.006), m["tail_lamp"]))
    body.append(W("undertray", shapes.loft([
        (-0.30, _u_section(0.20, 0.71, 0.76, 0.008)),
        (-0.80, _u_section(0.08, 0.90, 0.95, 0.008)),
    ]), m["plastic_black"], 35))
    body.append(W("tidy", _cube((0.09, 0.20, 0.012), (0, -0.78, 0.84), bevel=0.004, rotation=(0.75, 0, 0)), m["plastic_black"]))
    body.append(W("plate", _cube((0.17, 0.006, 0.12), (0, -0.865, 0.72), bevel=0.004, rotation=(-0.25, 0, 0)), m["plate"]))
    for sx in SIDES:
        for bm, mat in _blinker((sx * 0.035, -0.82, 0.80), sx, m, 0.05, (0.03, 0.02, 0.015)):
            body.append(W(f"rblink{sx}", bm, mat))
    # --- rear-sets, controls, shock, stand ------------------------------------------------------------------------------
    fx, fy, fz = foot
    for sx in SIDES:
        body.append(W(f"hanger{sx}", _slab([(-0.13, 0.52), (-0.08, 0.50), (fy + 0.035, fz + 0.01), (fy - 0.02, fz - 0.025), (fy - 0.04, fz + 0.03)], 0.012, sx * 0.172), m["alloy"]))
        body.append(W(f"heel{sx}", _slab([(fy + 0.06, fz + 0.12), (fy - 0.06, fz + 0.09), (fy - 0.06, fz + 0.03), (fy + 0.06, fz + 0.05)], 0.004, sx * 0.182), m["alloy"]))
        body.append(W(f"peg{sx}", shapes.cylinder(0.011, 0.075, 10, "X", location=(sx * fx, fy, fz)), m["alloy"]))
    body.append(W("shift", shapes.tube([(-0.185, fy - 0.01, fz + 0.03), (-0.19, fy + 0.08, fz + 0.0), (-0.195, fy + 0.12, fz - 0.01)], 0.006, 6, 2), m["alloy"]))
    body.append(W("shift_rod", shapes.tube([(-0.18, fy + 0.04, fz + 0.04), (-0.17, 0.0, 0.46)], 0.004, 5, 1), m["black_metal"]))
    body.append(W("brake_lever", shapes.tube([(0.185, fy - 0.01, fz + 0.02), (0.19, fy + 0.08, fz - 0.01), (0.195, fy + 0.12, fz - 0.02)], 0.006, 6, 2), m["alloy"]))
    for bm, mat in _shock((0, pivot[0] - 0.10, pivot[1] + 0.02), (0, -0.07, 0.73), m["spring_red"], m["black_metal"], gold, reservoir=True):
        body.append(W("shock", bm, mat))
    body.append(W("stand", shapes.tube([(-0.15, -0.06, 0.25), (-0.25, -0.12, 0.04)], 0.01, 6, 1), m["black_metal"]))
    B.finish(body, "body", root)

    # --- fork: gold upside-down tubes, alloy clamp, clip-ons, steering damper ---------------------------------------------
    fork = B.node("fork", (0, hy, hz), bp.fork_frame(rake), root)
    fp = []
    spread = 0.10
    for sx in SIDES:
        top = Vector((sx * spread, hy, hz)) + axis * 0.045
        fp.append(W(f"outer{sx}", shapes.tube([top, top - axis * 0.50], 0.031, 14, 1), gold))
        fp.append(W(f"cap{sx}", shapes.cylinder(0.024, 0.02, 12, "Z", location=tuple(top + axis * 0.01)), m["alloy"]))
        fp.append(W(f"adjust{sx}", shapes.cylinder(0.01, 0.015, 8, "Z", location=tuple(top + axis * 0.025)), gold))
        clamp = Vector((sx * spread, hy, hz)) + axis * 0.012
        g = Vector((sx * grip[0], grip[1], grip[2]))
        end = clamp + (g - clamp) * ((0.40 - spread) / (grip[0] - spread))
        fp.append(W(f"clip_clamp{sx}", shapes.cylinder(0.036, 0.03, 12, "Z", location=tuple(clamp)), m["black_metal"]))
        fp.append(W(f"clip_bar{sx}", shapes.tube([clamp, end], 0.011, 8, 1), m["black_metal"]))
        grip_a = clamp + (g - clamp) * ((grip[0] - 0.065 - spread) / (grip[0] - spread))
        fp.append(W(f"grip{sx}", shapes.tube([grip_a, end], 0.017, 10, 1), m["rubber"]))
        perch = grip_a + Vector((-sx * 0.02, 0, 0))
        fp.append(W(f"perch{sx}", _cube((0.035, 0.04, 0.03), tuple(perch), bevel=0.006), m["plastic_black"]))
        fp.append(W(f"lever{sx}", shapes.tube([perch + Vector((0, 0.03, 0)), perch + Vector((sx * 0.06, 0.07, -0.01)), perch + Vector((sx * 0.12, 0.07, -0.01))], 0.005, 5, 2), m["alloy"]))
    fp.append(W("clamp_top", _cube((0.29, 0.09, 0.025), (0, hy, hz - 0.005), bevel=0.01, rotation=(rake, 0, 0)), m["alloy"]))
    fp.append(W("clamp_bottom", _cube((0.29, 0.08, 0.045), tuple(h - axis * 0.20), bevel=0.012, rotation=(rake, 0, 0)), m["alloy"]))
    fp.append(W("damper", shapes.cylinder(0.012, 0.16, 10, "X", location=(0, hy + 0.06, hz - 0.02)), gold))
    fp.append(W("reservoir", _cube((0.035, 0.03, 0.03), (0.17, grip[1] + 0.04, grip[2] + 0.04), bevel=0.006), m["plastic_black"]))
    B.finish(fp, "fork", fork)

    lower = B.node("fork_lower", (0, hy, hz), bp.fork_frame(rake), fork)
    lp = []
    for sx in SIDES:
        a = Vector((sx * spread, front[0], front[1])) + Vector((0, 0.012, 0))
        lp.append(W(f"inner{sx}", shapes.tube([a, a + axis * 0.40], 0.024, 12, 1), m["chrome"]))
        lp.append(W(f"foot{sx}", _cube((0.05, 0.075, 0.12), (sx * spread, front[0] + 0.012, front[1] + 0.03), bevel=0.012, rotation=(rake, 0, 0)), m["black_metal"]))
        cy_, cz_ = _disc_at(front, 0.14, 125)
        lp.append(W(f"caliper{sx}", _caliper((sx * 0.085, cy_, cz_), (0.04, 0.11, 0.045), math.radians(125 - 90), sx), caliper_mat))
        lp.append(W(f"cal_mount{sx}", _bar((cy_ + 0.03, cz_ + 0.03), (front[0] + 0.015, front[1] + 0.08), 0.03, 0.03, 0.012, sx * spread), m["black_metal"]))
    lp.append(W("fender", shapes.revolve_arc([(rf + 0.018, -0.06), (rf + 0.026, -0.03), (rf + 0.028, 0.03), (rf + 0.018, 0.06)], 40, 128, 12, "X", (0, front[0], front[1])), carbon))
    B.finish(lp, "fork_lower", lower)
    wheel_f = B.node("wheel_F", (0, front[0], front[1]), (0, 0, 0), lower)
    _wheel(wheel_f, "wheel_F", m, rf, 0.12, 0.084, _twin_spokes(rf - 0.084, 0.05), wheel_mat, wheel_mat,
           discs=[(-0.075, 0.16, 0.115, 0), (0.075, 0.16, 0.115, 0)])

    # --- swingarm: tall braced alloy arms, chain, rear caliper -------------------------------------------------------------
    arm = B.node("swingarm", (0, pivot[0], pivot[1]), (0, 0, 0), root)
    ap = []
    for sx in SIDES:
        x = sx * 0.135
        ap.append(W(f"arm{sx}", shapes.loft([
            (pivot[0] + 0.03, shapes.superellipse(0.045, 0.11, 4, 12, (x, pivot[1]))),
            (pivot[0] - 0.22, shapes.superellipse(0.042, 0.10, 4, 12, (x, pivot[1] - 0.045))),
            (rear[0] - 0.03, shapes.superellipse(0.035, 0.06, 4, 12, (x * 1.02, rear[1]))),
        ]), spar_mat, 30))
        ap.append(W(f"adjuster{sx}", _cube((0.045, 0.05, 0.04), (sx * 0.14, rear[0] - 0.02, rear[1]), bevel=0.006), m["black_metal"]))
    ap.append(W("cross", _cube((0.26, 0.07, 0.08), (0, pivot[0] - 0.09, pivot[1] - 0.01), bevel=0.015), spar_mat))
    ap.append(W("brace", shapes.tube([(0.135, pivot[0] - 0.05, pivot[1] + 0.05), (0.12, pivot[0] - 0.22, pivot[1] + 0.07), (0.135, pivot[0] - 0.38, pivot[1] - 0.06)], 0.012, 8, 2), spar_mat))
    ap.append(W("pivot_tube", shapes.cylinder(0.028, 0.30, 12, "X", location=(0, pivot[0], pivot[1])), m["black_metal"]))
    ap.append(W("chain", _chain(-0.115, (pivot[0] + 0.10, pivot[1] - 0.03), 0.04, rear, 0.10), m["black_metal"]))
    ap.append(W("chain_guard", _slab([(pivot[0] - 0.05, pivot[1] + 0.06), (rear[0] + 0.14, rear[1] + 0.13), (rear[0] + 0.14, rear[1] + 0.105), (pivot[0] - 0.05, pivot[1] + 0.035)], 0.035, -0.115), carbon))
    ry, rz = _disc_at(rear, 0.095, 300)
    ap.append(W("rear_caliper", _caliper((0.088, ry, rz), (0.035, 0.08, 0.04), math.radians(300 - 90), 1), m["black_metal"]))
    ap.append(W("hugger", shapes.revolve_arc([(rr + 0.02, -0.10), (rr + 0.03, 0.0), (rr + 0.02, 0.10)], 60, 120, 8, "X", (0, rear[0], rear[1])), carbon))
    B.finish(ap, "swingarm", arm)
    wheel_r = B.node("wheel_R", (0, rear[0], rear[1]), (0, 0, 0), arm)
    sprocket = _ring(_teeth(0.10, 24), 0.065, 0.007, 48, -0.115)
    _wheel(wheel_r, "wheel_R", m, rr, 0.19, 0.10, _twin_spokes(rr - 0.10, 0.05), wheel_mat, wheel_mat,
           discs=[(0.088, 0.11, 0.075, 0)], extra=[("sprocket", sprocket, m["alloy"])])

    B.socket("seat", (0, seat[0], seat[1]), root)
    B.socket("hand_L", (-grip[0], grip[1], grip[2]), fork)
    B.socket("hand_R", grip, fork)
    B.socket("foot_L", (-foot[0], foot[1], foot[2]), root)
    B.socket("foot_R", foot, root)
    B.socket("exhaust", (0.207, -0.475, 0.405), root)
    B.socket("headlight", (0, 0.76, 0.80), root)
    B.socket("taillight", (0, -0.86, 0.95), root)
    B.nitro_upgrades(root, (-0.20, -0.50, 0.68), m)
    return root


BUILDERS = {"pulse-200": pulse, "rogue-800": rogue, "apex-1000": apex}
