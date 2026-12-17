"""Procedural mesh builders returning bmesh objects (no context or viewport needed)."""
import math

import bmesh
from mathutils import Matrix, Vector

from .scene import transform_bm


def cube(size=(1, 1, 1), location=(0, 0, 0), bevel=0.0, segments=2, rotation=(0, 0, 0)):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=Vector(size), verts=bm.verts)
    if bevel > 0:
        bmesh.ops.bevel(bm, geom=bm.edges[:], offset=bevel, segments=segments, profile=0.5, affect="EDGES", clamp_overlap=True)
    return transform_bm(bm, location, rotation)


def cylinder(radius, depth, segments=16, axis="Z", location=(0, 0, 0), radius2=None, caps=True, bevel=0.0):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=caps, cap_tris=False, segments=segments, radius1=radius,
                          radius2=radius if radius2 is None else radius2, depth=depth)
    if bevel > 0:
        rim = [e for e in bm.edges if not all(abs(f.normal.z) < 0.5 for f in e.link_faces) and len(e.link_faces) == 2
               and any(abs(f.normal.z) > 0.5 for f in e.link_faces) and any(abs(f.normal.z) <= 0.5 for f in e.link_faces)]
        bmesh.ops.bevel(bm, geom=rim, offset=bevel, segments=2, profile=0.5, affect="EDGES", clamp_overlap=True)
    rot = {"Z": (0, 0, 0), "X": (0, math.pi / 2, 0), "Y": (math.pi / 2, 0, 0)}[axis]
    return transform_bm(bm, location, rot)


def sphere(radius, segments=16, rings=8, location=(0, 0, 0), scale=(1, 1, 1)):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=segments, v_segments=rings, radius=radius)
    return transform_bm(bm, location, (0, 0, 0), scale)


def _axis_frame(axis):
    """(axial, radial_a, radial_b) unit vectors for revolving around an axis."""
    return {
        "X": (Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))),
        "Y": (Vector((0, 1, 0)), Vector((0, 0, 1)), Vector((1, 0, 0))),
        "Z": (Vector((0, 0, 1)), Vector((1, 0, 0)), Vector((0, 1, 0))),
    }[axis]


def revolve(profile, segments=24, axis="X", closed_profile=False, location=(0, 0, 0), cap=False):
    """Revolve a profile of (radius, axial) points around an axis. Use closed_profile for tyres/tori."""
    ax, ra, rb = _axis_frame(axis)
    bm = bmesh.new()
    rings = []
    for i in range(segments):
        t = 2 * math.pi * i / segments
        d = ra * math.cos(t) + rb * math.sin(t)
        rings.append([bm.verts.new(d * r + ax * h) for r, h in profile])
    n = len(profile)
    last = n if closed_profile else n - 1
    for i in range(segments):
        a, b = rings[i], rings[(i + 1) % segments]
        for j in range(last):
            k = (j + 1) % n
            bm.faces.new((a[j], b[j], b[k], a[k]))
    if cap and not closed_profile:
        for j in (0, n - 1):
            if profile[j][0] > 1e-6:
                ring = [r[j] for r in rings]
                bm.faces.new(ring if j == n - 1 else list(reversed(ring)))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return transform_bm(bm, location)


def _catmull(points, samples):
    pts = [Vector(p) for p in points]
    if len(pts) < 3 or samples <= 1:
        return pts
    out = []
    ext = [pts[0] * 2 - pts[1], *pts, pts[-1] * 2 - pts[-2]]
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
        for s in range(samples):
            t = s / samples
            t2, t3 = t * t, t * t * t
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t3))
    out.append(pts[-1])
    return out


def tube(points, radius, segments=10, smooth=4, caps=True, radii=None):
    """Sweep a circle along a polyline (smoothed with Catmull-Rom). radii: optional per-input-point radius."""
    path = _catmull(points, smooth)
    if radii is not None:
        rad = [v.x for v in _catmull([(r, 0, 0) for r in radii], smooth)]
    else:
        rad = [radius] * len(path)
    bm = bmesh.new()
    rings = []
    normal = None
    for i, p in enumerate(path):
        tan = (path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)]).normalized()
        if normal is None:
            helper = Vector((0, 0, 1)) if abs(tan.z) < 0.9 else Vector((1, 0, 0))
            normal = tan.cross(helper).normalized()
        else:  # parallel transport
            normal = (normal - tan * normal.dot(tan)).normalized()
        binormal = tan.cross(normal)
        ring = []
        for s in range(segments):
            a = 2 * math.pi * s / segments
            ring.append(bm.verts.new(p + (normal * math.cos(a) + binormal * math.sin(a)) * rad[i]))
        rings.append(ring)
    for a, b in zip(rings, rings[1:]):
        for s in range(segments):
            t = (s + 1) % segments
            bm.faces.new((a[s], a[t], b[t], b[s]))
    if caps:
        bm.faces.new(list(reversed(rings[0])))
        bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def superellipse(width, height, exponent=2.5, n=16, center=(0, 0)):
    """Closed ring of (x, z) points: a rounded rectangle-ish section. exponent 2 = ellipse, higher = boxier."""
    pts = []
    for i in range(n):
        t = 2 * math.pi * i / n
        c, s = math.cos(t), math.sin(t)
        x = (width / 2) * math.copysign(abs(c) ** (2 / exponent), c)
        z = (height / 2) * math.copysign(abs(s) ** (2 / exponent), s)
        pts.append((center[0] + x, center[1] + z))
    return pts


def loft(sections, caps=True):
    """Skin a list of (y, [(x, z), ...]) rings with equal point counts into a closed surface along +Y."""
    bm = bmesh.new()
    rings = [[bm.verts.new((x, y, z)) for x, z in pts] for y, pts in sections]
    n = len(rings[0])
    for a, b in zip(rings, rings[1:]):
        for i in range(n):
            j = (i + 1) % n
            bm.faces.new((a[i], a[j], b[j], b[i]))
    if caps:
        bm.faces.new(rings[0])
        bm.faces.new(list(reversed(rings[-1])))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def extrude_profile(points, depth, axis="X", center=True):
    """Extrude a closed 2D polygon [(u, v), ...] along an axis. For X: (u, v) = (y, z)."""
    bm = bmesh.new()
    off = -depth / 2 if center else 0.0
    def co(u, v, w):
        return {"X": (w, u, v), "Y": (u, w, v), "Z": (u, v, w)}[axis]
    a = [bm.verts.new(co(u, v, off)) for u, v in points]
    b = [bm.verts.new(co(u, v, off + depth)) for u, v in points]
    n = len(points)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((a[i], a[j], b[j], b[i]))
    bm.faces.new(list(reversed(a)))
    bm.faces.new(b)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def subdivide(bm, cuts=1, smooth=1.0):
    bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=cuts, use_grid_fill=True, smooth=smooth)
    return bm


def merge(*bms):
    """Combine several bmeshes into the first one."""
    out = bms[0]
    for other in bms[1:]:
        me = __import__("bpy").data.meshes.new("_tmp")
        other.to_mesh(me)
        other.free()
        out.from_mesh(me)
        __import__("bpy").data.meshes.remove(me)
    return out


def mirror_x(bm):
    """Add a mirrored copy across X=0."""
    geom = bmesh.ops.duplicate(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:])["geom"]
    verts = [g for g in geom if isinstance(g, bmesh.types.BMVert)]
    bmesh.ops.scale(bm, vec=Vector((-1, 1, 1)), verts=verts)
    faces = [g for g in geom if isinstance(g, bmesh.types.BMFace)]
    bmesh.ops.reverse_faces(bm, faces=faces)
    return bm


def revolve_arc(profile, start_deg, end_deg, segments=16, axis="X", location=(0, 0, 0)):
    """Partial revolve of an open profile (fenders, cowls). Angles measured from +radial_a towards +radial_b."""
    ax, ra, rb = _axis_frame(axis)
    bm = bmesh.new()
    rings = []
    for i in range(segments + 1):
        t = math.radians(start_deg + (end_deg - start_deg) * i / segments)
        d = ra * math.cos(t) + rb * math.sin(t)
        rings.append([bm.verts.new(d * r + ax * h) for r, h in profile])
    for a, b in zip(rings, rings[1:]):
        for j in range(len(profile) - 1):
            bm.faces.new((a[j], b[j], b[j + 1], a[j + 1]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return transform_bm(bm, location)


def sheet(func, nu=12, nv=8, thickness=0.004):
    """Thin shell from a parametric surface func(u, v) -> (x, y, z), u, v in [0, 1]; thickness along normals."""
    bm = bmesh.new()
    grid = [[bm.verts.new(func(i / nu, j / nv)) for j in range(nv + 1)] for i in range(nu + 1)]
    for i in range(nu):
        for j in range(nv):
            bm.faces.new((grid[i][j], grid[i + 1][j], grid[i + 1][j + 1], grid[i][j + 1]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if thickness > 0:
        bmesh.ops.solidify(bm, geom=bm.faces[:], thickness=thickness)
    return bm


def helix(radius, height, turns, wire=0.006, steps_per_turn=10, segments=5, location=(0, 0, 0)):
    """Coil spring along +Z."""
    pts = []
    n = int(turns * steps_per_turn)
    for i in range(n + 1):
        t = i / n
        a = 2 * math.pi * turns * t
        pts.append((radius * math.cos(a), radius * math.sin(a), height * t))
    bm = tube(pts, wire, segments=segments, smooth=1)
    return transform_bm(bm, location)
