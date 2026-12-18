"""The Old Quarter's street network: centre lines, streets, junctions, traffic lanes and walking paths.

A track has one closed main route (the lap). Branches leave and rejoin it (other ways round part of
it); side streets meet it or another street and end in a row of buildings. Every street has a road
out to `half` metres from its centre line and a sidewalk out to `facade`. Where centre lines cross
or touch there is a junction; each street running out of a junction is an arm of it.

Blender axes: +Z up; lateral offsets are positive to the right of a line's direction.
"""
import math

from mathutils import Vector
from mathutils.kdtree import KDTree

STEP = 2.0
ROAD_HALF = 3.6  # two lanes, one each way
WALK = 3.0
ROLES = ("route", "branch", "side")

# The square: a roundabout round a plaza. The route goes round its north half counter-clockwise.
SQUARE = (-250.0, 424.0)
RING = 40.0  # roundabout radius at the road centre


def ring_point(deg, r=RING):
    a = math.radians(deg)
    return (round(SQUARE[0] + r * math.cos(a), 2), round(SQUARE[1] + r * math.sin(a), 2))


# Main-route control points in driving order (metres). The start line is at START_CONTROL, heading +Y.
ROUTE_CONTROL = [
    (0, -150), (0, 0), (0, 200), (0, 330), (-25, 400), (-110, 428), (-180, 424),
    ring_point(0), ring_point(30), ring_point(60), ring_point(90), ring_point(120), ring_point(150), ring_point(180),
    (-320, 424), (-370, 440), (-440, 395), (-452, 300), (-438, 205), (-472, 125), (-438, 45), (-462, -70),
    (-430, -195), (-340, -295), (-200, -335), (-80, -325), (40, -275), (150, -215), (240, -225), (270, -300),
    (215, -375), (110, -395), (25, -360), (2, -300),
]
START_CONTROL = 1
# Stretches of the route by control point: the edge of town (fields, cows) and the market street.
ZONE_SPANS = {"edge": (21, 24), "market": (25, 27)}

# Other ways round part of the route. End points are snapped onto the route.
BRANCHES = [
    # A back street outside the wiggly west boulevard, a block further out: about as long as the main way.
    # Shortcuts are single lane: one-way traffic, the race's way.
    {"id": "back_street", "kind": "street", "half": 2.2, "walk": 2.2,
     "control": [(-451, 330), (-482, 300), (-515, 245), (-517, 120), (-515, 25), (-500, -50), (-470, -110)]},
    # A ngõ cutting the inside of the north-east corner: shorter, 3.2 m wide and cluttered.
    {"id": "alley", "kind": "alley", "half": 1.6, "walk": 0.45,
     "control": [(0, 272), (-18, 300), (-42, 350), (-62, 392), (-78, 424)]},
    # Over the square's plaza, south of the fountain, where the route goes round the ring.
    {"id": "square_cut", "kind": "plaza", "half": 2.0, "walk": 0.0,
     "control": [ring_point(0), (-228, 413), (-250, 407), (-272, 413), ring_point(180)]},
]

# Streets off the route. An end within SNAP metres of another street is snapped onto it.
SIDE_STREETS = [
    # The south half of the roundabout, one way, counter-clockwise like the route's half.
    {"id": "ring_south", "kind": "street", "half": 3.6, "walk": 3.0,
     "control": [ring_point(180), ring_point(225), ring_point(270), ring_point(315), ring_point(360)]},
    {"id": "ma_may_n", "kind": "street", "half": 3.6, "walk": 2.0, "control": [ring_point(90), (-250, 545)]},
    {"id": "ma_may_s", "kind": "street", "half": 3.6, "walk": 2.0, "control": [ring_point(270), (-250, 300)]},
    {"id": "hang_bac", "kind": "street", "half": 3.6, "walk": 2.0, "control": [(-88, 140), (88, 140)]},
    {"id": "hang_dao", "kind": "street", "half": 3.6, "walk": 2.0, "control": [(-130, -238), (-130, -418)]},
    {"id": "ta_hien", "kind": "street", "half": 3.6, "walk": 2.0, "control": [(100, -140), (100, -285)]},
    # Over the boulevard's underpass, crossing the back street at grade.
    {"id": "hang_gai", "kind": "street", "half": 3.6, "walk": 2.0, "control": [(-590, 120), (-375, 120)]},
]
SNAP = 3.0

# Where the route leaves the ground. An underpass dips under a street (`under`); an overpass climbs over
# the route's own earlier stretch where the lap crosses itself (`over`, the later of the two crossings).
# `dz` is the road height at the middle, `flat` the length held there (the tunnel's covered length, or
# the bridge deck), then smooth ramps: the grade eases in and out over RAMP_CURVE metres to at most
# RAMP_GRADE (2% grade change per 10 m), so no crest launches a bike.
LEVELS = [
    {"id": "underpass", "under": "hang_gai", "dz": -6.0, "flat": 60.0},
    {"id": "overpass", "over": "route", "dz": 6.5, "flat": 30.0},
]
RAMP_GRADE = 0.07
RAMP_CURVE = 35.0
# Raised and sunk roads keep their sidewalk at street level, beyond a wall this far out from the kerb.
WALL_OUT = 1.4
# Junctions of the route with these side streets have traffic lights; the value is the phase offset, s.
SIGNALLED = {"hang_bac": 0.0, "hang_dao": 7.0, "ta_hien": 3.0, "hang_gai": 11.0}
SIGNAL = {"green": 14.0, "amber": 3.0, "allRed": 2.0}
# An open street's end this close to another centre line touches it; junctions closer than MERGE are one.
TOUCH, MERGE = 1.0, 12.0

# The plaza inside the roundabout's ring, and the fountain at its middle.
PLAZA_RADIUS = RING - ROAD_HALF
FOUNTAIN_RADIUS = 5.0

LANE_SPEED = 9.0  # m/s
ROUTE_LANE = 1.8  # traffic lane centres either side of the route's centre line
STREET_LANE = 1.8


def catmull(points, closed, per_metre=2.0):
    """A Catmull-Rom spline through `points` (x, y), densely sampled. An open spline runs from the
    first point to the last."""
    pts = [Vector((p[0], p[1], 0)) for p in points]
    n = len(pts)
    if not closed:
        pts = [2 * pts[0] - pts[1]] + pts + [2 * pts[-1] - pts[-2]]
    out = []
    for i in (range(n) if closed else range(1, n)):
        if closed:
            p0, p1, p2, p3 = (pts[(i + k) % n] for k in (-1, 0, 1, 2))
        else:
            p0, p1, p2, p3 = pts[i - 1], pts[i], pts[i + 1], pts[i + 2]
        k = max(4, int((p2 - p1).length * per_metre))
        for j in range(k):
            t = j / k
            out.append(0.5 * (2 * p1 + (p2 - p0) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t
                              + (3 * p1 - p0 - 3 * p2 + p3) * t * t * t))
    if not closed:
        out.append(pts[-2].copy())
    return out


class Line:
    """A centre line resampled every ~STEP metres, with tangents and right vectors. A closed line
    starts at control point `start_index`; an open one runs from its first control point to its last
    and has `n + 1` points."""

    def __init__(self, control, closed=True, start_index=0):
        self.closed = closed
        dense = catmull(control, closed)
        m = len(dense)
        segs = m if closed else m - 1
        cum = [0.0]
        for i in range(segs):
            cum.append(cum[-1] + (dense[(i + 1) % m] - dense[i]).length)
        total = cum[-1]
        s0 = 0.0
        if closed:
            start = Vector((*control[start_index][:2], 0))
            s0 = cum[min(range(m), key=lambda i: (dense[i] - start).length)]
        self.n = max(1, int(round(total / STEP)))
        self.length = total
        self.step = total / self.n
        self.count = self.n if closed else self.n + 1
        self.pts = []
        j = 0
        for k in range(self.count):
            s = (s0 + k * self.step) % total if closed else min(k * self.step, total)
            if s < cum[j]:
                j = 0
            while j + 1 < segs and cum[j + 1] < s:
                j += 1
            a, b = dense[j], dense[(j + 1) % m]
            t = (s - cum[j]) / max(cum[j + 1] - cum[j], 1e-9)
            self.pts.append(a.lerp(b, min(max(t, 0.0), 1.0)))
        self.tan, self.right = [], []
        for i in range(self.count):
            if closed:
                t = (self.pts[(i + 1) % self.count] - self.pts[i - 1]).normalized()
            else:
                t = (self.pts[min(i + 1, self.count - 1)] - self.pts[max(i - 1, 0)]).normalized()
            self.tan.append(t)
            self.right.append(Vector((t.y, -t.x, 0)))
        self.z = [0.0] * self.count  # road height per sample (pts stay flat: projection is horizontal)
        self.kd = KDTree(self.count)
        for i, p in enumerate(self.pts):
            self.kd.insert(p, i)
        self.kd.balance()
        self.control_s = [self.project(Vector((*c[:2], 0)))[0] for c in control]

    def nearest(self, p):
        """(horizontal distance, index) of the closest sample point."""
        _, i, d = self.kd.find(Vector((p.x, p.y, 0)))
        return d, i

    def project(self, p):
        """(s, distance) of the closest point on the line itself, between samples too."""
        _, i = self.nearest(p)
        q = Vector((p.x, p.y, 0))
        best = ((q - self.pts[i]).length, i * self.step)
        for j in (i - 1, i):
            if self.closed:
                a, b = j % self.count, (j + 1) % self.count
            elif 0 <= j < self.count - 1:
                a, b = j, j + 1
            else:
                continue
            ab = self.pts[b] - self.pts[a]
            t = max(0.0, min(1.0, (q - self.pts[a]).dot(ab) / max(ab.length_squared, 1e-12)))
            d = (q - (self.pts[a] + ab * t)).length
            if d < best[0]:
                best = (d, (j + t) * self.step)
        return self.wrap(best[1]), best[0]

    def distance(self, p):
        return self.project(p)[1]

    def lateral(self, p):
        """Signed distance of p to the right of the line."""
        s, _ = self.project(p)
        q, _, r = self.frame(s)
        return (Vector((p.x, p.y, 0)) - q).dot(r)

    def wrap(self, s):
        return s % self.length if self.closed else min(max(s, 0.0), self.length)

    def frame(self, s):
        """(point, tangent, right) at distance s (wrapped on a closed line, clamped on an open one). The
        point is at street level; `height(s)` is the road's height there."""
        f = self.wrap(s) / self.step
        i = min(int(f), self.count - 1)
        t = f - i
        j = (i + 1) % self.count if self.closed else min(i + 1, self.count - 1)
        return (self.pts[i].lerp(self.pts[j], t), self.tan[i].lerp(self.tan[j], t).normalized(),
                self.right[i].lerp(self.right[j], t).normalized())

    def height(self, s):
        f = self.wrap(s) / self.step
        i = min(int(f), self.count - 1)
        j = (i + 1) % self.count if self.closed else min(i + 1, self.count - 1)
        return self.z[i] + (self.z[j] - self.z[i]) * (f - i)

    def raised(self, s, margin=0.0):
        """Whether the road is off street level within `margin` metres of s."""
        return any(abs(self.height(s + m)) > 1e-3 for m in (-margin, 0.0, margin))

    def at(self, s, d=0.0, z=0.0):
        """A point at street level (z above it), `d` metres to the right."""
        p, _, r = self.frame(s)
        return p + r * d + Vector((0, 0, z))

    def road(self, s, d=0.0, z=0.0):
        """A point on the road surface, which may be raised or sunk."""
        return self.at(s, d, z + self.height(s))

    def offset(self, i, d, z=0.0):
        i = i % self.count if self.closed else min(max(i, 0), self.count - 1)
        return self.pts[i] + self.right[i] * d + Vector((0, 0, z))

    def road_offset(self, i, d, z=0.0):
        i = i % self.count if self.closed else min(max(i, 0), self.count - 1)
        return self.offset(i, d, z + self.z[i])

    def set_level(self, centre, dz, flat):
        """Raise (dz > 0) or sink the road round s = `centre`: `dz` over `flat` metres, then ramps."""
        g, lc = RAMP_GRADE, RAMP_CURVE
        h = abs(dz)
        ls = max(0.0, (h - g * lc) / g)
        ramp = 2 * lc + ls

        def drop(v):  # height lost v metres down the ramp from the flat
            if v <= 0:
                return 0.0
            if v < lc:
                return g * v * v / (2 * lc)
            if v < lc + ls:
                return g * lc / 2 + g * (v - lc)
            if v < ramp:
                return h - g * (ramp - v) ** 2 / (2 * lc)
            return h

        for i in range(self.count):
            u = i * self.step - centre
            if self.closed:
                u = (u + self.length / 2) % self.length - self.length / 2
            v = abs(u) - flat / 2
            self.z[i] += math.copysign(h - drop(v), dz)
        return (centre - flat / 2 - ramp, centre + flat / 2 + ramp)

    @staticmethod
    def yaw(t):
        """Blender Z rotation that turns local +Y onto direction t."""
        return math.atan2(-t.x, t.y)


class Street:
    """A street: its centre line, road half-width, sidewalk width and what it is to the race."""

    def __init__(self, sid, role, kind, line, half, walk):
        self.id = sid
        self.role = role
        self.kind = kind
        self.line = line
        self.half = half
        self.walk = walk
        self.facade = half + walk
        self.priority = ROLES.index(role)
        self.from_s = self.to_s = None  # main-route distances where a branch leaves and rejoins

    def dist(self, p):
        return self.line.distance(p)

    def zone(self, s):
        if self.role != "route":
            return "town"
        s = self.line.wrap(s)
        for name, (a, b) in ZONE_SPANS.items():
            if self.line.control_s[a] <= s <= self.line.control_s[b]:
                return name
        return "town"


class Arm:
    """A street running out of a junction: `dir` +1 along the street's direction, -1 against it."""

    def __init__(self, street, s, d):
        self.street, self.s, self.dir = street, s, d
        _, t, _ = street.line.frame(s)
        self.out = t * d  # unit, pointing away from the junction
        self.left = Vector((-self.out.y, self.out.x, 0))  # counter-clockwise side of `out`
        self.angle = math.atan2(self.out.y, self.out.x)

    def point(self, u, lateral=0.0, z=0.0):
        """`u` metres out along the arm, `lateral` metres to the left of `out`."""
        return self.street.line.at(self.s + self.dir * u, -self.dir * lateral, z)


class Junction:
    def __init__(self, jid, position, streets):
        self.id = jid
        self.position = position
        self.streets = streets  # highest priority first; streets[0] is light phase group 0
        self.signal = None
        self.arms = []
        for st in streets:
            s, _ = st.line.project(position)
            if st.line.closed or 1.0 < s < st.line.length - 1.0:
                self.arms += [Arm(st, s, 1), Arm(st, s, -1)]
            else:
                self.arms.append(Arm(st, s, 1 if s < st.line.length / 2 else -1))
        self.arms.sort(key=lambda a: a.angle)

    def clear(self, arm, margin=0.5):
        """How far out along `arm` both its kerbs are clear of every other street's road."""
        others = [st for st in self.streets if st is not arm.street]
        h = arm.street.half
        u = 0.0
        while u < 60:
            if all(st.dist(arm.point(u, lat)) > st.half + margin for st in others for lat in (-h, h)):
                return u
            u += 0.5
        return u


class Network:
    def __init__(self):
        self.route = Street("route", "route", "street", Line(ROUTE_CONTROL, True, START_CONTROL), ROAD_HALF, WALK)
        self.streets = [self.route]
        for b in BRANCHES:
            control = list(b["control"])
            control[0] = self.snap(control[0], [self.route], math.inf)
            control[-1] = self.snap(control[-1], [self.route], math.inf)
            st = Street(b["id"], "branch", b["kind"], Line(control, False), b["half"], b["walk"])
            st.from_s = self.route.line.project(st.line.pts[0])[0]
            st.to_s = self.route.line.project(st.line.pts[-1])[0]
            self.streets.append(st)
        for d in SIDE_STREETS:
            control = list(d["control"])
            control[0] = self.snap(control[0], self.streets, SNAP)
            control[-1] = self.snap(control[-1], self.streets, SNAP)
            self.streets.append(Street(d["id"], "side", d["kind"], Line(control, False), d["half"], d["walk"]))
        self.by_id = {st.id: st for st in self.streets}
        self.levels = self.make_levels()
        self.junctions = self.find_junctions()
        self.plazas = [{"id": "plaza_square", "centre": Vector((*SQUARE, 0)), "radius": PLAZA_RADIUS}]

    def make_levels(self):
        """Raise and sink the route per LEVELS: [{id, dz, flat, centre, s0, s1, other}], where `other` is
        the street (or the route's own earlier stretch) crossing at `centre`, and s0..s1 the span off
        street level."""
        line = self.route.line
        out = []
        lower = None
        for lv in LEVELS:
            if "under" in lv:
                other = self.by_id[lv["under"]]
                centre = None
                pts = other.line.pts
                lat = [line.lateral(p) if line.distance(p) < 8 else None for p in pts]
                for k in range(len(pts) - 1):
                    l0, l1 = lat[k], lat[k + 1]
                    if l0 is not None and l1 is not None and (l0 <= 0 < l1 or l1 <= 0 < l0):
                        centre = line.project(pts[k].lerp(pts[k + 1], l0 / (l0 - l1)))[0]
                other_id = other.id
            else:
                # The lap crossing itself: two samples far apart along it but close on the map.
                best = None
                for i in range(line.count):
                    for j in range(i + int(100 / line.step), line.count):
                        d = (line.pts[i] - line.pts[j]).length
                        if d < line.step * 1.5 and (best is None or d < best[0]):
                            best = (d, i, j)
                centre = best[2] * line.step  # the later stretch goes over
                lower = best[1] * line.step
                other_id = "route"
            if centre is None:
                raise ValueError(f"level {lv['id']}: no crossing found")
            s0, s1 = line.set_level(centre, lv["dz"], lv["flat"])
            out.append({**lv, "centre": centre, "s0": s0, "s1": s1, "other": other_id,
                        "lower": lower if "over" in lv else None})
        return out

    def level_at(self, st, s, margin=0.0):
        """The level (raised or sunk span) of street `st` covering distance s, or None."""
        if st is not self.route:
            return None
        for lv in self.levels:
            u = s - lv["centre"]
            u = (u + st.line.length / 2) % st.line.length - st.line.length / 2
            if abs(u) <= lv["centre"] - lv["s0"] + margin:
                return lv
        return None

    @staticmethod
    def snap(c, streets, limit):
        p = Vector((c[0], c[1], 0))
        best = None
        for st in streets:
            s, d = st.line.project(p)
            if d < limit and (best is None or d < best[0]):
                best = (d, st.line.at(s))
        return (best[1].x, best[1].y) if best else c

    def find_junctions(self):
        found = []  # (position, {streets})
        for i, a in enumerate(self.streets):
            for b in self.streets[i + 1:]:
                pts = b.line.pts
                def level(p, sb):  # same height on both streets (no junction over or under a bridge)
                    return abs(a.line.height(a.line.project(p)[0]) - b.line.height(sb)) < 1.0

                for p, sb in ((pts[0], 0.0), (pts[-1], b.line.length)):
                    if a.dist(p) < TOUCH and level(p, sb):
                        found.append((p.copy(), {a, b}))
                lat = [a.line.lateral(p) if a.dist(p) < 4 else None for p in pts]
                for k in range(len(pts) - 1):
                    l0, l1 = lat[k], lat[k + 1]
                    if l0 is not None and l1 is not None and (l0 <= 0 < l1 or l1 <= 0 < l0):
                        p = pts[k].lerp(pts[k + 1], l0 / (l0 - l1))
                        if level(p, (k + l0 / (l0 - l1)) * b.line.step):
                            found.append((p, {a, b}))
        merged = []
        for pos, streets in found:
            for m in merged:
                if (m[0] - pos).length < MERGE:
                    m[1].update(streets)
                    break
            else:
                merged.append([pos, set(streets)])
        out = []
        for pos, streets in merged:
            ordered = sorted(streets, key=lambda st: (st.priority, self.streets.index(st)))
            name = ordered[-1].id
            j = Junction(name, pos, ordered)
            if ordered[0].role in ("route", "branch") and len(ordered) == 2 and name in SIGNALLED:
                j.signal = {**SIGNAL, "offset": SIGNALLED[name]}
            out.append(j)
        # Ids in lap order: junctions on the route by distance along it, then the rest.
        out.sort(key=lambda j: (self.route not in j.streets, self.route.line.project(j.position)[0]))
        for k, j in enumerate(out):
            j.id = f"j{k + 1:02d}_{j.id}"
        return out

    # ---- queries
    def reach(self, st, p):
        """(distance from st's centre line, its road half-width there, its corridor half-width there, level):
        a raised or sunk span's road is walled, WALL_OUT wider, with its sidewalk beyond the wall."""
        s, d = st.line.project(p)
        lv = self.level_at(st, s)
        extra = WALL_OUT if lv else 0.0
        return d, st.half + extra, st.facade + extra, lv

    def road_at(self, p, margin=0.0, grade=False):
        """The highest-priority street whose road (or ramp walls) covers p within `margin`, or None.
        With `grade`, roads off street level (bridges, tunnels) don't count."""
        for st in self.streets:
            d, half, _, lv = self.reach(st, p)
            if d < half + margin:
                if lv and (grade or self.on_lid(lv, st.line.project(p)[0], st.line)) and \
                        abs(st.line.height(st.line.project(p)[0])) > 0.5:
                    continue
                return st
        return None

    @staticmethod
    def on_lid(lv, s, line):
        """Over the covered part of an underpass, where the street level is paved over the tunnel."""
        u = (s - lv["centre"] + line.length / 2) % line.length - line.length / 2
        return lv["dz"] < 0 and abs(u) <= lv["flat"] / 2

    def in_plaza(self, p, margin=0.0):
        q = Vector((p.x, p.y, 0))
        return any((q - pl["centre"]).length < pl["radius"] + margin for pl in self.plazas)

    def walkable(self, p, margin=0.0):
        """On a sidewalk: inside some street's corridor, clear of every road and plaza by `margin`."""
        if self.road_at(p, margin) or self.in_plaza(p, margin):
            return False
        return any(d < facade for d, _, facade, _ in (self.reach(st, p) for st in self.streets))

    def in_corridor(self, p, margin=0.0):
        return (any(d < facade + margin for d, _, facade, _ in (self.reach(st, p) for st in self.streets))
                or self.in_plaza(p, margin))

    def near_junction(self, p, r):
        q = Vector((p.x, p.y, 0))
        return any((j.position - q).length < r for j in self.junctions)

    def on_ring(self, j):
        return (j.position - Vector((*SQUARE, 0))).length < RING + 2

    # ---- traffic
    def lanes(self):
        """Traffic lanes: [{id, direction, points, closed, next, speed}]. The route has a closed lane each
        way (the one against the route goes round the south half of the roundabout); every other street
        with traffic has open lanes between its junctions and dead ends, linked through the junctions
        and turning round at dead ends."""
        route = self.route
        ring = self.by_id["ring_south"]
        east, west = (route.line.project(ring.line.pts[k])[0] for k in (-1, 0))
        lanes = [{"id": "lane_01", "direction": 1, "closed": True,
                  "points": [route.line.road_offset(i, ROUTE_LANE) for i in range(route.line.count)]}]
        back = []
        for i in reversed(range(route.line.count)):
            s = i * route.line.step
            if not (east < s < west):
                back.append(route.line.road_offset(i, -ROUTE_LANE))
            if 0 <= west - s < route.line.step:
                back += [ring.line.offset(k, 1.5) for k in range(ring.line.count)]
        lanes.append({"id": "lane_02", "direction": -1, "closed": True, "points": back})

        pieces = []  # (lane, from junction, to junction)
        for st in self.streets[1:]:
            if st.kind != "street" or st is ring:
                continue
            stops = sorted((st.line.project(j.position)[0], k) for k, j in enumerate(self.junctions)
                           if st in j.streets)
            if not stops or stops[0][0] > 1.0:
                stops.insert(0, (0.0, None))
            if stops[-1][0] < st.line.length - 1.0:
                stops.append((st.line.length, None))
            for (s0, j0), (s1, j1) in zip(stops, stops[1:]):
                if s1 - s0 < 10:
                    continue
                n = max(2, int((s1 - s0) / STEP))
                base = f"lane_{st.id}_{int(s0):03d}"
                # A single-lane shortcut is one way, down its middle, the race's way.
                one_way = st.role == "branch"
                lane = 0.0 if one_way else STREET_LANE
                fwd = [st.line.at(s0 + (s1 - s0) * k / n, lane) for k in range(n + 1)]
                pieces.append(({"id": base + "_f", "direction": 1, "closed": False, "points": fwd}, j0, j1))
                if not one_way:
                    rev = [st.line.at(s1 - (s1 - s0) * k / n, -lane) for k in range(n + 1)]
                    pieces.append(({"id": base + "_r", "direction": 1, "closed": False, "points": rev}, j1, j0))
        ids = {ln["id"] for ln, _, _ in pieces}
        twin = {ln["id"]: ln["id"][:-1] + ("r" if ln["id"].endswith("f") else "f") for ln, _, _ in pieces}
        twin = {k: v for k, v in twin.items() if v in ids}
        for ln, _, j in pieces:
            if j is None:
                ln["next"] = [twin[ln["id"]]] if ln["id"] in twin else []  # a dead end: turn round
                continue
            jn = self.junctions[j]
            onward = [o["id"] for o, start, _ in pieces if start == j and o["id"] != twin.get(ln["id"])]
            if route in jn.streets:
                onward += ["lane_01"] if self.on_ring(jn) else ["lane_01", "lane_02"]
            elif ring in jn.streets:
                onward.append("lane_02")
            ln["next"] = onward or ([twin[ln["id"]]] if ln["id"] in twin else [])
        lanes += [ln for ln, _, _ in pieces]
        for ln in lanes:
            ln.setdefault("next", [])
            ln["speed"] = LANE_SPEED
        return lanes

    # ---- walkers
    def sidewalks(self, min_len=12.0):
        """Walking paths down the middle of each sidewalk, broken where they meet another road."""
        out = []
        for st in self.streets:
            if st.walk < 1.0:
                continue
            for side in (1, -1):
                run = []
                last = st.line.count if st.line.closed else st.line.count - 1
                for i in range(last + 1):
                    extra = WALL_OUT if self.level_at(st, (i % st.line.count) * st.line.step) else 0.0
                    p = st.line.offset(i, side * (st.half + extra + st.walk / 2))
                    ok = self.walkable(p, 0.3)
                    if ok:
                        run.append(p)
                    if (not ok or i == last) and run:
                        if len(run) * st.line.step >= min_len:
                            out.append(run if side > 0 else list(reversed(run)))
                        run = []
        return out
