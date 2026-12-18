"""The ground of a street network as one planar overlay: roads, plazas, sidewalks and shoulders.

Every street contributes quads (its road in strips a few metres wide, then a sidewalk or shoulder band
each side), junction corners add rounded fillets, plazas add discs. Blender's constrained Delaunay
triangulation (`delaunay_2d_cdt`) intersects all of them at once and reports which inputs cover each
output triangle, so overlaps resolve by priority (road over plaza over sidewalk over shoulder) with no
special cases at junctions. The edges between kinds become kerbs; the outline of the whole is where the
buildings stand.
"""
import math

from mathutils import Vector
from mathutils.geometry import delaunay_2d_cdt, intersect_line_line_2d

from generators.network import WALL_OUT

# RAMP: the walled corridor of a raised road (its road is built on its own; the ground under a bridge
# deck stays). CUT: the same for a sunk road, open down to it. FIELD: the open ground round the town,
# out to a margin past everything.
ROAD, PLAZA, WALK, RAMP, CUT, SHOULDER, FIELD = "road", "plaza", "walk", "ramp", "cut", "shoulder", "field"
PRIORITY = {ROAD: 5, PLAZA: 4, WALK: 3, RAMP: 2, CUT: 2, SHOULDER: 1, FIELD: 0}
WALLED = (RAMP, CUT)
KERB_H = 0.15
FIELD_Z = -0.03  # the fields sit a little below the street
FIELD_MARGIN = 300.0
SHOULDER_W = 2.5
LANE_STRIP = 3.0  # metres per road strip across, for the baked light's resolution


class Tri:
    __slots__ = ("v", "kind", "street")

    def __init__(self, v, kind, street):
        self.v, self.kind, self.street = v, kind, street


def area2(a, b, c):
    return (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x)


def bow_tie(q):
    """A quad folded over itself (the inside of a bend tighter than its offset)."""
    return area2(q[0], q[1], q[2]) * area2(q[0], q[2], q[3]) <= 0


def ccw(poly):
    """The polygon wound counter-clockwise seen from above (the triangulator drops clockwise ones)."""
    a = sum(p.x * q.y - q.x * p.y for p, q in zip(poly, poly[1:] + poly[:1]))
    return poly if a > 0 else list(reversed(poly))


def polyline_hit(a, b):
    """First crossing of polylines a and b: (point, index along a, index along b) or None."""
    for i in range(len(a) - 1):
        for k in range(len(b) - 1):
            x = intersect_line_line_2d(a[i].to_2d(), a[i + 1].to_2d(), b[k].to_2d(), b[k + 1].to_2d())
            if x is not None:
                return Vector((x.x, x.y, 0)), i, k
    return None


class Ground:
    def __init__(self, net, step=1, fillets=True):
        """`step` > 1 takes every step-th centre-line sample, for a coarse far-view version."""
        self.net = net
        self.inputs = []  # (kind, street, [Vector])
        for st in net.streets:
            self.street_quads(st, step)
        if fillets:
            for j in net.junctions:
                self.fillets(j)
        for pl in net.plazas:
            c, r = pl["centre"], pl["radius"]
            ring = [c + Vector((math.cos(a), math.sin(a), 0)) * r for a in (2 * math.pi * k / 72 for k in range(72))]
            self.inputs.append((PLAZA, None, [Vector((p.x, p.y)) for p in ring]))
        xs = [p.x for _, _, poly in self.inputs for p in poly]
        ys = [p.y for _, _, poly in self.inputs for p in poly]
        x0 = math.floor((min(xs) - FIELD_MARGIN) / 100) * 100
        x1 = math.ceil((max(xs) + FIELD_MARGIN) / 100) * 100
        y0 = math.floor((min(ys) - FIELD_MARGIN) / 100) * 100
        y1 = math.ceil((max(ys) + FIELD_MARGIN) / 100) * 100
        self.inputs.append((FIELD, None, [Vector((x0, y0)), Vector((x1, y0)), Vector((x1, y1)), Vector((x0, y1))]))
        self.triangulate()

    # ---- inputs
    def street_quads(self, st, step):
        line = st.line
        kind = PLAZA if st.kind == "plaza" else ROAD
        parts = max(1, round(2 * st.half / LANE_STRIP))
        lats = [-st.half + 2 * st.half * k / parts for k in range(parts + 1)]
        idx = list(range(0, line.count, step))
        if line.closed:
            idx.append(line.count)
        elif idx[-1] != line.count - 1:
            idx.append(line.count - 1)
        for i, j in zip(idx, idx[1:]):
            # Off street level: the walled corridor (or a tunnel's lid, paved over at street level), with
            # the sidewalk beyond the walls.
            si, sj = i * line.step, min(j, line.count if line.closed else line.count - 1) * line.step
            lv = self.net.level_at(st, si) or self.net.level_at(st, sj)
            out = st.half
            if lv:
                out = st.half + WALL_OUT
                lid = lv["dz"] < 0 and all(abs(x - lv["centre"]) <= lv["flat"] / 2 for x in (si, sj))
                self.quad(WALK if lid else CUT if lv["dz"] < 0 else RAMP, st,
                          [line.offset(i, -out), line.offset(i, out), line.offset(j, out), line.offset(j, -out)])
            else:
                for d0, d1 in zip(lats, lats[1:]):
                    self.quad(kind, st, [line.offset(i, d0), line.offset(i, d1), line.offset(j, d1), line.offset(j, d0)])
            edge = st.zone(si) == "edge" or st.zone(sj) == "edge"
            band, width = (SHOULDER, SHOULDER_W) if edge else (WALK, st.walk)
            if width <= 0:
                continue
            for side in (1, -1):
                a, b = side * out, side * (out + width)
                self.quad(band, st, [line.offset(i, a), line.offset(i, b), line.offset(j, b), line.offset(j, a)])

    def quad(self, kind, st, q):
        if bow_tie(q):
            return
        self.inputs.append((kind, st, ccw([Vector((p.x, p.y)) for p in q])))

    def fillets(self, j, radius=5.0, segments=8, reach=40.0, step=0.5):
        """Round the kerb at each corner between two neighbouring arms of a junction (35-165 degrees
        apart): the corner between the two kerbs, out to `radius` along each, becomes road."""
        arms = j.arms
        if len(arms) < 2:
            return
        us = [k * step for k in range(int(reach / step) + 1)]
        for k, a in enumerate(arms):
            b = arms[(k + 1) % len(arms)]
            if "plaza" in (a.street.kind, b.street.kind):
                continue
            theta = (b.angle - a.angle) % (2 * math.pi)
            if not math.radians(35) < theta < math.radians(165):
                continue
            kerb_a = [a.point(u, a.street.half) for u in us]  # a's counter-clockwise kerb
            kerb_b = [b.point(u, -b.street.half) for u in us]  # b's clockwise kerb
            hit = polyline_hit(kerb_a, kerb_b)
            if hit is None:
                continue
            x, ia, ib = hit
            r = min(radius, 0.6 * min(a.street.half, b.street.half) + 2.0)
            na, nb = ia + 1 + int(r / step), ib + 1 + int(r / step)
            if na >= len(us) or nb >= len(us):
                continue
            p1, p2 = kerb_a[na], kerb_b[nb]
            curve = [((1 - t) ** 2) * p1 + 2 * (1 - t) * t * x + (t ** 2) * p2
                     for t in (q / segments for q in range(1, segments))]
            poly = [x] + kerb_a[ia + 1:na + 1] + curve + list(reversed(kerb_b[ib + 1:nb + 1]))
            owner = a.street if a.street.priority <= b.street.priority else b.street
            self.inputs.append((ROAD, owner, ccw([Vector((p.x, p.y)) for p in poly])))

    # ---- overlay
    def triangulate(self):
        verts, faces, lookup = [], [], {}
        for _, _, poly in self.inputs:
            face = []
            for p in poly:
                key = (round(p.x, 3), round(p.y, 3))
                if key not in lookup:
                    lookup[key] = len(verts)
                    verts.append(Vector(key))
                if not face or face[-1] != lookup[key]:
                    face.append(lookup[key])
            if len(face) > 2 and face[0] == face[-1]:
                face.pop()
            faces.append(face)
        coords, _, out_faces, _, _, orig = delaunay_2d_cdt(verts, [], faces, 1, 1e-4, True)
        self.coords = [Vector((c.x, c.y, 0)) for c in coords]
        self.tris = []
        for f, src in zip(out_faces, orig):
            if len(f) != 3 or not src:
                continue
            kind, street = None, None
            for o in src:
                k, st, _ = self.inputs[o]
                better = kind is None or PRIORITY[k] > PRIORITY[kind] or (
                    k == kind and st is not None and (street is None or st.priority < street.priority))
                if better:
                    kind, street = k, st
            a, b, c = (self.coords[i] for i in f)
            if (b - a).cross(c - a).z < 0:  # counter-clockwise seen from above
                f = (f[0], f[2], f[1])
            self.tris.append(Tri(tuple(f), kind, street))
        # Edge -> triangles using it.
        self.edges = {}
        for t in self.tris:
            for e in ((t.v[0], t.v[1]), (t.v[1], t.v[2]), (t.v[2], t.v[0])):
                self.edges.setdefault((min(e), max(e)), []).append((t, e))

    @staticmethod
    def height(kind):
        return KERB_H if kind == WALK else FIELD_Z if kind == FIELD else 0.0

    def kerbs(self):
        """[(a, b, lower kind, street)]: edges where a raised sidewalk meets a lower surface, oriented
        with the sidewalk on the left."""
        out = []
        for uses in self.edges.values():
            if len(uses) != 2:
                continue
            (ta, ea), (tb, eb) = uses
            if (ta.kind == WALK) == (tb.kind == WALK):
                continue
            walk, e, other = (ta, ea, tb) if ta.kind == WALK else (tb, eb, ta)
            if other.kind in WALLED or other.kind == FIELD:  # a wall, or the town's edge (skirted)
                continue
            out.append((self.coords[e[0]], self.coords[e[1]], other.kind, walk.street))
        return out

    def outline(self):
        """The edges on the outside of the whole ground, oriented with the ground on their left:
        [(a, b, kind, street)]. Shoulders are left out (no buildings stand on the fields' side)."""
        out = []
        for uses in self.edges.values():
            inner = [(t, e) for t, e in uses if t.kind != FIELD]
            if len(inner) != 1 or len(uses) > 2 or inner[0][0].kind in WALLED:
                continue
            t, e = inner[0]
            out.append((self.coords[e[0]], self.coords[e[1]], t.kind, t.street))
        return out

    def chains(self, max_turn=math.radians(28)):
        """The outline (without shoulders) joined into runs, broken at sharp corners: [[(point, kind, street)]]."""
        edges = [e for e in self.outline() if e[2] != SHOULDER]
        nxt = {}
        for e in edges:
            nxt.setdefault((round(e[0].x, 3), round(e[0].y, 3)), []).append(e)
        used = set()
        runs = []
        for e in edges:
            if id(e) in used:
                continue
            # Follow the outline until a sharp corner, a dead end or back round a loop.
            run = [e]
            used.add(id(e))
            cur = e
            while True:
                cands = [c for c in nxt.get((round(cur[1].x, 3), round(cur[1].y, 3)), []) if id(c) not in used]
                if not cands:
                    break
                c = cands[0]
                d0, d1 = (cur[1] - cur[0]).normalized(), (c[1] - c[0]).normalized()
                if math.acos(max(-1.0, min(1.0, d0.dot(d1)))) > max_turn:
                    break
                used.add(id(c))
                run.append(c)
                cur = c
            runs.append(run)
        # Join runs that continue each other smoothly (a run may have started mid-way).
        merged = True
        while merged:
            merged = False
            ends = {(round(r[0][0].x, 3), round(r[0][0].y, 3)): r for r in runs}
            for r in runs:
                key = (round(r[-1][1].x, 3), round(r[-1][1].y, 3))
                other = ends.get(key)
                if other is None or other is r:
                    continue
                d0, d1 = (r[-1][1] - r[-1][0]).normalized(), (other[0][1] - other[0][0]).normalized()
                if math.acos(max(-1.0, min(1.0, d0.dot(d1)))) <= max_turn:
                    r.extend(other)
                    runs.remove(other)
                    merged = True
                    break
        return [[(e[0], e[2], e[3]) for e in run] + [(run[-1][1], run[-1][2], run[-1][3])] for run in runs]
