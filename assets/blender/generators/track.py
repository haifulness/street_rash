"""Track 1 "Old Quarter Run": a 2.8 km lap through a Vietnamese town's street network, built from the street kit.

The streets are laid out in generators/network.py: the main route (the lap), branches that leave and rejoin
it (a back street, an alley, a cut over the square), and side streets with junctions, traffic lights and a
roundabout. generators/ground.py turns them into one ground overlay (roads, sidewalks, plazas, shoulders);
this builder stands shophouses along its outline and dresses the streets: poles and cables, trees, parked
scooters, lamps, signs, lights, the square's fountain and landmarks, the alley's clutter. Then it writes the
metadata objects export_track.py turns into track.json:

  track                     root empty: id, name, laps, agent pool sizes
  centerline, racingline    the main route and its racing line (closed poly curves)
  branch_<id>, branchline_<id>  each branch and its racing line (props: kind, half_width, from, to)
  side_<id>                 side streets (props: kind, half_width)
  junction_<id>             empties (props: paths, signal as JSON)
  lane_*, sidewalk_*        poly curves (props: direction, speed_limit, next / closed)
  plaza_<id>                closed poly curves walkers wander inside
  spawn_##, checkpoint_##   empties, rotation Z = heading (props: half_width)
  crossing_##, bump_##      empties (props: a, b / half_length, radius)
  cowzone_##                cube empties, scale = half extents
  dogspot_##                empties
  *_col                     collision trimeshes (prop: surface)
  *_colbox                  cube empties, scale = half extents
  chunk_##                  render chunk roots (a square of the map each) with a chunk_##_lod0 mesh
  proxy_##                  far-view stand-ins
  prop_##### (collection "props")  instanced props (props: model, color)

Blender axes: +Z up, driving starts at the origin heading +Y. Lateral offsets are positive to the
right of the driving direction.
"""
import json
import math
import random

import bmesh
import bpy
from mathutils import Matrix, Vector

from generators import facade as F
from generators.ground import CUT, FIELD, FIELD_Z, KERB_H, PLAZA, RAMP, ROAD, SHOULDER, WALK, Ground
from generators.network import FOUNTAIN_RADIUS, PLAZA_RADIUS, RING, ROAD_HALF, SQUARE, WALL_OUT, WALK as ROUTE_WALK, Line, Network
from srlib import materials, shapes
from srlib.paths import BUILD
from srlib.scene import box_uv, join, mesh_object, set_props

TRACK_ID = "vn-old-quarter"
TRACK_NAME = "Old Quarter Run"
LAPS = 3
SEED = 1977

GROUND_Z = -0.03
CELL = 140.0  # render chunks are squares of the map this size: dense crossroads need small ones
MODULE_W, MODULE_D = 4.0, 6.0
SIDEWALK_MID = ROAD_HALF + ROUTE_WALK / 2

AGENTS = {"cars": 14, "scooters": 30, "trucks": 6, "pedestrians": 90, "joggers": 16, "dogs": 18, "cows": 6}
PAINTS = [(0.55, 0.02, 0.02), (0.02, 0.05, 0.25), (0.8, 0.8, 0.82), (0.05, 0.05, 0.05), (0.6, 0.45, 0.05),
          (0.25, 0.04, 0.08), (0.1, 0.3, 0.12), (0.5, 0.5, 0.52)]
FORK_LABELS = {"back_street": "PHỐ SAU", "alley": "NGÕ TẮT"}


def cell_of(p):
    return (math.floor(p.x / CELL), math.floor(p.y / CELL))


def obb_overlap(a, b, slack=0.05):
    """Two footprints (centre, x axis, y axis, half x, half y) overlap (2D separating axis test)."""
    for axis in (a[1], a[2], b[1], b[2]):
        ra = (a[3] - slack) * abs(a[1].dot(axis)) + (a[4] - slack) * abs(a[2].dot(axis))
        rb = (b[3] - slack) * abs(b[1].dot(axis)) + (b[4] - slack) * abs(b[2].dot(axis))
        if abs((b[0] - a[0]).dot(axis)) > ra + rb:
            return False
    return True


# ---------------------------------------------------------------------------------------------- helpers

def collection(name, hidden=False):
    col = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(col)
    col.hide_render = hidden
    return col


def move_to(obj, col):
    for c in obj.users_collection:
        c.objects.unlink(obj)
    col.objects.link(obj)
    return obj


def strip_bm(rows, bm=None, piece=None):
    """Quads between consecutive cross-section rows (lists of equal length). With `piece`, the strip is
    cut into disconnected runs of that many rows, so a lightmap unwrap packs short rectangles instead
    of one long curved band."""
    bm = bm or bmesh.new()
    prev = None
    for k, row in enumerate(rows):
        verts = [bm.verts.new(p) for p in row]
        if prev:
            for a in range(len(row) - 1):
                bm.faces.new((prev[a], prev[a + 1], verts[a + 1], verts[a]))
        if piece and k % piece == 0 and k > 0:
            verts = [bm.verts.new(p) for p in row]
        prev = verts
    return bm


def quad_bm(corners, bm=None):
    bm = bm or bmesh.new()
    bm.faces.new([bm.verts.new(c) for c in corners])
    return bm


def fork_arrow(side):
    """A painted fork arrow as polygons in (along, right) metres from its tail: a straight arrow, and an
    arm leaving it at 30° toward `side` (+1 right, -1 left) with its own head."""
    w = 0.16
    shapes = [[(0.0, -w), (3.2, -w), (3.2, w), (0.0, w)],
              [(3.2, -0.55), (3.2, 0.55), (4.9, 0.0)]]
    a = math.radians(30)
    du, dv = math.cos(a), side * math.sin(a)  # along the arm
    nu, nv = -dv, du  # across it
    u0, u1 = 1.0, 3.4  # the arm's length along its own direction
    shapes.append([(u0 * du - w * nu, u0 * dv - w * nv), (u1 * du - w * nu, u1 * dv - w * nv),
                   (u1 * du + w * nu, u1 * dv + w * nv), (u0 * du + w * nu, u0 * dv + w * nv)])
    tip = 4.8
    shapes.append([(u1 * du - 0.5 * nu, u1 * dv - 0.5 * nv), (u1 * du + 0.5 * nu, u1 * dv + 0.5 * nv),
                   (tip * du, tip * dv)])
    return shapes


def image_material(name, path, roughness=0.5):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(str(path), check_existing=True)
    tex.interpolation = "Linear"
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = roughness
    return mat


def box_empty(name, center, half, yaw, col):
    e = bpy.data.objects.new(name, None)
    e.empty_display_type = "CUBE"
    e.empty_display_size = 1.0
    e.location = center
    e.rotation_euler = (0, 0, yaw)
    e.scale = half
    col.objects.link(e)
    return e


def marker(name, location, yaw, col, **props):
    e = bpy.data.objects.new(name, None)
    e.empty_display_type = "ARROWS"
    e.empty_display_size = 1.0
    e.location = location
    e.rotation_euler = (0, 0, yaw)
    set_props(e, **props)
    col.objects.link(e)
    return e


def curve(name, pts, closed, col, **props):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    sp = cu.splines.new("POLY")
    sp.points.add(len(pts) - 1)
    for i, p in enumerate(pts):
        sp.points[i].co = (p.x, p.y, p.z, 1.0)
    sp.use_cyclic_u = closed
    obj = bpy.data.objects.new(name, cu)
    set_props(obj, closed=closed, **props)
    col.objects.link(obj)
    return obj


# ---------------------------------------------------------------------------------------------- materials

def street_materials():
    m = F.mats("grey")
    m.update({
        "laterite": materials.textured("M_laterite", "laterite"),
        "grass": materials.textured("M_grass", "grass"),
        "patch": materials.textured("M_asphalt_patch", "asphalt", tint=(0.62, 0.62, 0.6)),
        "puddle": materials.pbr("M_puddle", (0.015, 0.015, 0.017), roughness=0.04),
        "oil": materials.pbr("M_oil_stain", (0.02, 0.02, 0.02), roughness=0.35),
        "bump_yellow": materials.pbr("M_bump_yellow", (0.75, 0.55, 0.03), roughness=0.6),
        "bump_black": materials.pbr("M_bump_black", (0.03, 0.03, 0.03), roughness=0.7),
        "signs": image_material("M_signs", BUILD / "textures" / "signs.png", roughness=0.45),
    })
    return m


def tint_by_object_colour():
    """Multiply the base colour of every M_tint_* material by the object's `color` property, so
    baked and preview renders show the per-instance paint the game applies at runtime."""
    for mat in bpy.data.materials:
        if not mat.name.startswith("M_tint_") or not mat.use_nodes:
            continue
        nt = mat.node_tree
        bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
        attr = nt.nodes.new("ShaderNodeAttribute")
        attr.attribute_type = "OBJECT"
        attr.attribute_name = "color"
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0
        mix.inputs["A"].default_value = bsdf.inputs["Base Color"].default_value
        nt.links.new(attr.outputs["Color"], mix.inputs["B"])
        nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])


# ---------------------------------------------------------------------------------------------- templates

class Templates:
    """Kit modules built once per variant; placed as linked duplicates and joined per chunk."""

    TINTS = list(F.PLASTER_TINTS)

    def __init__(self):
        self.col = bpy.data.collections.new("templates")  # not linked to the scene; kept by the fake user
        self.col.use_fake_user = True
        self.cache = {}

    def get(self, key, build):
        if key not in self.cache:
            obj = join(build(), f"tmpl_{'_'.join(map(str, key))}")
            move_to(obj, self.col)
            self.cache[key] = obj
        return self.cache[key]

    def shop(self, tint, seed):
        return self.get(("shop", tint, seed), lambda: F.shop(F.mats(tint), sign=None, seed=seed))

    def balcony(self, tint):
        return self.get(("balcony", tint), lambda: F.floor_balcony(F.mats(tint)))

    def window(self, tint, shutters):
        return self.get(("window", tint, *shutters), lambda: F.floor_window(F.mats(tint), shutters))

    def body(self, tint, floors):
        """The building behind the kit's façade slices: plaster sides and back, dark behind the windows."""
        def build():
            m = F.mats(tint)
            top = F.SHOP_H + floors * F.FLOOR_H
            front = F.WALL_D + 0.02
            out = [F.block("body_low", (F.W - 0.04, MODULE_D - 3.3, F.SHOP_H), (0, -(3.3 + MODULE_D) / 2, F.SHOP_H / 2), m["plaster"])]
            if floors:
                out.append(F.block("body_up", (F.W - 0.04, MODULE_D - front, top - F.SHOP_H),
                                   (0, -(front + MODULE_D) / 2, (F.SHOP_H + top) / 2), m["plaster"]))
                out.append(F.block("body_dark", (F.W - 0.3, 0.02, top - F.SHOP_H - 0.1),
                                   (0, -front + 0.005, (F.SHOP_H + top) / 2), m["dark"], 1.0))
            return out
        return self.get(("body", tint, floors), build)

    def roof(self, tint):
        return self.get(("roof", tint), lambda: F.roof(F.mats(tint)))

    def prop(self, name, build):
        return self.get(("prop", name), build)


def place(tmpl, matrix, col):
    obj = tmpl.copy()
    obj.matrix_world = matrix
    col.objects.link(obj)
    return obj


def frame_matrix(origin, yaw, z=0.0):
    return Matrix.Translation(origin + Vector((0, 0, z))) @ Matrix.Rotation(yaw, 4, "Z")


# ---------------------------------------------------------------------------------------------- builder
class TrackBuilder:
    def __init__(self):
        self.rnd = random.Random(SEED)
        self.net = Network()
        self.route = self.net.route
        self.c = self.route.line
        self.ground = Ground(self.net)
        self.m = street_materials()
        self.m["alley"] = materials.textured("M_alley_concrete", "sidewalk_concrete", tint=(0.62, 0.6, 0.56))
        self.m["paving"] = materials.textured("M_plaza_paving", "sidewalk_concrete", tint=(1.0, 0.86, 0.72))
        self.m["path"] = materials.textured("M_plaza_path", "sidewalk_concrete", tint=(0.72, 0.42, 0.32))
        self.tmpl = Templates()
        # Chunks: the squares of the map the ground covers.
        cells = {}
        for t in self.ground.tris:
            if t.kind in (FIELD, CUT):
                continue
            cen = sum((self.ground.coords[i] for i in t.v), Vector()) / 3
            cells.setdefault(cell_of(cen), []).append(cen)
        self.chunk_keys = sorted(cells)
        self.chunk_index = {k: i for i, k in enumerate(self.chunk_keys)}
        self.chunk_centres = [sum(cells[k], Vector()) / len(cells[k]) for k in self.chunk_keys]
        self.chunk_count = len(self.chunk_keys)
        self.chunk_cols = [collection(f"chunk_{k:02d}") for k in range(self.chunk_count)]
        self.cols = {name: collection(name, hidden=name in ("collision", "markers"))
                     for name in ("collision", "markers", "props", "proxy")}
        self.prop_count = 0
        self.box_count = 0
        self.blocks = []  # (chunk, origin, yaw, height, tint, width, depth) for the proxies
        self.footprints, self.footprint_grid = [], {}
        self.poles = []
        self.crossings = []  # (a, b) sidewalk points either side of each zebra
        self.level_collision = {}  # name -> (surface, [triangles]) for the raised and sunk roads
        self.sign_food = json.loads((BUILD / "textures" / "signs.json").read_text())["food"]

    # ---- chunks and placing
    def chunk_of(self, p):
        k = self.chunk_index.get(cell_of(p))
        if k is None:
            k = min(range(self.chunk_count), key=lambda i: (self.chunk_centres[i] - Vector((p.x, p.y, 0))).length)
        return k

    def add(self, obj, p):
        move_to(obj, self.chunk_cols[self.chunk_of(p)])
        return obj

    def collide_box(self, name, center, half, yaw, knockable=False):
        self.box_count += 1
        e = box_empty(f"{name}_{self.box_count:04d}_colbox", center, half, yaw, self.cols["collision"])
        if knockable:
            e["knockable"] = True  # small furniture a bike rides through and knocks over

    def prop(self, model, tmpl, matrix, color=None, box=None, knockable=False):
        """Instanced prop: drawn instanced at runtime, present here for baking and collision."""
        self.prop_count += 1
        tmpl["model"] = model  # export_track.py writes each template once as props/<model>.glb
        tmpl["asset_type"] = "prop"
        obj = place(tmpl, matrix, self.cols["props"])
        obj.name = f"prop_{self.prop_count:05d}"
        loc, rot, _ = matrix.decompose()
        set_props(obj, model=model, chunk=self.chunk_of(loc))
        if color is not None:
            obj["color"] = list(color)
        if box is not None:
            center, half = box
            self.collide_box("prop", loc + rot @ Vector(center), half, rot.to_euler().z, knockable)
        return obj

    def stand(self, model, tmpl, p, yaw, half=None, color=None, knockable=False):
        """A prop standing at p, its collision box `half` extents sitting on the ground."""
        box = ((0, 0, half[2]), half) if half else None
        return self.prop(model, tmpl, frame_matrix(p, yaw), color=color, box=box, knockable=knockable)

    # ---- footprints: no two buildings overlap, none stands in a street
    def footprint(self, origin, yaw, width, depth, front=0.0):
        """The rectangle behind a façade at `origin` facing `yaw` (+Y local), `front` metres in front of it."""
        rot = Matrix.Rotation(yaw, 3, "Z")
        ux, uy = rot @ Vector((1, 0, 0)), rot @ Vector((0, 1, 0))
        centre = origin + uy * (front - depth) / 2
        return (Vector((centre.x, centre.y, 0)), ux, uy, width / 2, (depth + front) / 2)

    def fits(self, fp, corridor_margin=0.4):
        c, ux, uy, hx, hy = fp
        for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1), (0, -1), (-1, 0), (1, 0)):
            if self.net.in_corridor(c + ux * (sx * hx) + uy * (sy * hy), -corridor_margin):
                return False
        if self.net.in_corridor(c, -corridor_margin):
            return False
        r = math.hypot(hx, hy)
        for cell in self.cells_around(c, r):
            for k in self.footprint_grid.get(cell, ()):
                if obb_overlap(fp, self.footprints[k]):
                    return False
        return True

    def occupy(self, fp):
        self.footprints.append(fp)
        for cell in self.cells_around(fp[0], math.hypot(fp[3], fp[4])):
            self.footprint_grid.setdefault(cell, []).append(len(self.footprints) - 1)

    @staticmethod
    def cells_around(c, r, size=20.0):
        return [(x, y) for x in range(math.floor((c.x - r) / size), math.floor((c.x + r) / size) + 1)
                for y in range(math.floor((c.y - r) / size), math.floor((c.y + r) / size) + 1)]

    # ---- ground
    def ground_meshes(self):
        g = self.ground
        mats = {"road": (self.m["asphalt"], 4.0), "alley": (self.m["alley"], 2.0), PLAZA: (self.m["paving"], 1.0),
                "path": (self.m["path"], 0.8),
                WALK: (self.m["concrete"], 2.0), SHOULDER: (self.m["laterite"], 3.0), "kerb": (self.m["kerb"], 1.0)}
        buckets = {}

        def bucket(k, key):
            if (k, key) not in buckets:
                buckets[(k, key)] = (bmesh.new(), {})
            return buckets[(k, key)]

        for t in g.tris:
            if t.kind in (FIELD, CUT):  # the fields are one far-view mesh; a cutting is open
                continue
            key = SHOULDER if t.kind == RAMP else t.kind  # bare ground under a bridge deck
            if t.kind == ROAD:
                key = "alley" if t.street is not None and t.street.kind == "alley" else "road"
            elif t.kind == PLAZA and t.street is not None:
                key = "path"  # the cut over the square, in brick-red paving
            z = g.height(t.kind)
            cen = sum((g.coords[i] for i in t.v), Vector()) / 3
            bm, vmap = bucket(self.chunk_of(cen), key)
            vs = []
            for i in t.v:
                if i not in vmap:
                    vmap[i] = bm.verts.new(g.coords[i] + Vector((0, 0, z)))
                vs.append(vmap[i])
            try:
                bm.faces.new(vs)
            except ValueError:
                pass  # a duplicate triangle
        # Kerbs where a sidewalk meets a lower surface, skirts where it meets nothing (under the façades).
        for a, b, low, _ in g.kerbs():
            bm, _ = bucket(self.chunk_of((a + b) / 2), "kerb")
            quad_bm([a, b, b + Vector((0, 0, KERB_H)), a + Vector((0, 0, KERB_H))], bm)
        for a, b, kind, _ in g.outline():
            if kind != WALK:
                continue
            bm, _ = bucket(self.chunk_of((a + b) / 2), WALK)
            quad_bm([a + Vector((0, 0, GROUND_Z)), b + Vector((0, 0, GROUND_Z)), b + Vector((0, 0, KERB_H)),
                     a + Vector((0, 0, KERB_H))], bm)
        for (k, key), (bm, _) in sorted(buckets.items(), key=lambda kv: kv[0]):
            mat, tile = mats[key]
            obj = mesh_object(f"{key}_{k:02d}", bm, mat)
            box_uv(obj, tile)
            move_to(obj, self.chunk_cols[k])

    def markings(self):
        net = self.net
        z = 0.008
        bms = {}

        def paint(p, q, d0, d1, line, s0, s1):
            k = self.chunk_of(p)
            bm = bms.setdefault(k, bmesh.new())
            quad_bm([line.road(s0, d0, z), line.road(s0, d1, z), line.road(s1, d1, z), line.road(s1, d0, z)], bm)

        def covered(o, p, h):  # another street's road over p at the same height (not a bridge over it)
            so, d = o.line.project(p)
            return d < o.half + 0.4 and abs(o.line.height(so) - h) < 1.0

        for st in net.streets:
            if st.kind != "street":
                continue
            line = st.line
            others = [o for o in net.streets if o is not st]
            if st.role == "branch" or st.id == "ring_south":
                # One-way: a single lane on a shortcut, the roundabout's half one way round.
                solid, dashed = [-(st.half - 0.25), st.half - 0.35], []
            else:
                solid, dashed = [-(st.half - 0.25), st.half - 0.35], [-0.05]
            last = line.count if line.closed else line.count - 1
            for i in range(last):
                s0, s1 = i * line.step, (i + 1) * line.step
                for d in solid + (dashed if int(s0 // 3.0) % 2 == 0 else []):
                    p = line.at((s0 + s1) / 2, d + 0.05)
                    h = line.height((s0 + s1) / 2)
                    if any(covered(o, p, h) for o in others) or (h == 0 and net.in_plaza(p, 0.5)):
                        continue
                    paint(p, p, d, d + 0.1, line, s0, s1)
        # Zebras and stop lines on every arm of a signalled junction.
        for j in net.junctions:
            if not j.signal:
                continue
            for arm in j.arms:
                u0 = j.clear(arm) + 0.5
                st = arm.street
                line = st.line
                for lat in [x * 1.0 - (st.half - 0.5) for x in range(int(2 * st.half))]:
                    # Stripes along the arm, 0.5 m wide, from u0 to u0 + 3.
                    a, b = arm.s + arm.dir * u0, arm.s + arm.dir * (u0 + 3.0)
                    d0, d1 = -arm.dir * lat, -arm.dir * (lat + 0.5)
                    bm = bms.setdefault(self.chunk_of(arm.point(u0)), bmesh.new())
                    quad_bm([line.at(a, d0, z), line.at(a, d1, z), line.at(b, d1, z), line.at(b, d0, z)], bm)
                # Stop line across the half of the road coming in (the arm's left of `out`).
                a, b = arm.s + arm.dir * (u0 + 3.6), arm.s + arm.dir * (u0 + 3.9)
                bm = bms.setdefault(self.chunk_of(arm.point(u0)), bmesh.new())
                quad_bm([line.at(a, 0, z), line.at(a, -arm.dir * (st.half - 0.3), z), line.at(b, -arm.dir * (st.half - 0.3), z),
                         line.at(b, 0, z)], bm)
                w = st.walk / 2 if st.walk else 0.5
                self.crossings.append((arm.point(u0 + 1.5, -(st.half + w), KERB_H), arm.point(u0 + 1.5, st.half + w, KERB_H)))
        # Fork arrows on the route before each branch leaves it, in the lanes running the race's way:
        # straight on, with a second arm angled off toward the branch.
        route = net.route
        rl = route.line
        for st in net.streets:
            if st.role != "branch":
                continue
            _, _, right = rl.frame(st.from_s)
            probe = st.line.at(min(18.0, st.line.length))
            side = 1.0 if (probe - rl.at(st.from_s)).dot(right) >= 0 else -1.0
            for back in (40.0, 22.0):
                s0 = st.from_s - back
                if rl.raised(s0, 6.0):
                    continue
                for lane in (route.half / 2,):
                    bm = bms.setdefault(self.chunk_of(rl.at(s0, lane)), bmesh.new())
                    for shape in fork_arrow(side):
                        quad_bm([rl.road(s0 + u, lane + v, z) for u, v in shape], bm)
        for k, bm in bms.items():
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            for f in bm.faces:
                if f.normal.z < 0:
                    f.normal_flip()
            obj = mesh_object(f"markings_{k:02d}", bm, self.m["paint_line"])
            box_uv(obj, 1.0)
            move_to(obj, self.chunk_cols[k])

    # ---- buildings
    def buildings(self):
        signs = list(range(64))
        self.rnd.shuffle(signs)
        sign_i = 0
        for chain in self.ground.chains():
            pts = [p for p, _, _ in chain]
            cum = [0.0]
            for a, b in zip(pts, pts[1:]):
                cum.append(cum[-1] + (b - a).length)
            total = cum[-1]
            if total < MODULE_W:
                continue
            streets = [st for _, _, st in chain if st is not None]
            alley = bool(streets) and max(set(streets), key=streets.count).kind == "alley"
            # Centre the row of modules on the run.
            count = int(total // MODULE_W)
            u = (total - count * MODULE_W) / 2 + MODULE_W / 2
            j = 0
            for _ in range(count):
                while cum[j + 1] < u:
                    j += 1
                t = (u - cum[j]) / max(cum[j + 1] - cum[j], 1e-9)
                origin = pts[j].lerp(pts[j + 1], t)
                lo = pts[max(0, self.index_at(cum, u - 2.0))]
                hi = pts[min(len(pts) - 1, self.index_at(cum, u + 2.0) + 1)]
                d = (hi - lo).normalized()
                facing = Vector((-d.y, d.x, 0))  # the ground (street side) is on the left of the outline
                kind = chain[j][1]
                z = KERB_H if kind == WALK else 0.0
                origin = Vector((origin.x, origin.y, z))
                u += MODULE_W
                yaw = Line.yaw(facing)
                fp = self.footprint(origin, yaw, MODULE_W, MODULE_D)
                if not self.fits(fp):
                    continue
                self.occupy(fp)
                sign = None
                if not alley:
                    sign = signs[sign_i % len(signs)]
                    sign_i += 1
                self.building(origin, yaw, sign, alley)

    @staticmethod
    def index_at(cum, u):
        lo, hi = 0, len(cum) - 2
        u = min(max(u, 0.0), cum[-1])
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if cum[mid] <= u:
                lo = mid
            else:
                hi = mid - 1
        return lo

    def building(self, origin, yaw, sign, alley=False):
        rnd = self.rnd
        tint = rnd.choice(Templates.TINTS)
        floors = rnd.choices((0, 1, 2, 3), weights=(0, 3, 4, 2) if alley else (1, 4, 4, 2))[0]
        col = self.chunk_cols[self.chunk_of(origin)]
        z = 0.0
        place(self.tmpl.shop(tint, rnd.randrange(3)), frame_matrix(origin, yaw, z), col)
        z += F.SHOP_H
        for _ in range(floors):
            if rnd.random() < 0.5:
                tmpl = self.tmpl.balcony(tint)
            else:
                tmpl = self.tmpl.window(tint, (rnd.random() < 0.5, rnd.random() < 0.5))
            place(tmpl, frame_matrix(origin, yaw, z), col)
            z += F.FLOOR_H
        place(self.tmpl.roof(tint), frame_matrix(origin, yaw, z), col)
        place(self.tmpl.body(tint, floors), frame_matrix(origin, yaw), col)
        height = z + F.ROOF_H
        self.back_row(origin, yaw, height, col)
        rot = Matrix.Rotation(yaw, 4, "Z")
        center = origin + rot @ Vector((0, -MODULE_D / 2, height / 2))
        self.collide_box("bldg", center, (MODULE_W / 2, MODULE_D / 2, height / 2), yaw)
        self.blocks.append((self.chunk_of(origin), origin.copy(), yaw, height, tint, MODULE_W, MODULE_D))
        if sign is None:
            return
        # Sign from the atlas (4 x 16 cells, row 0 at the top of the image).
        cx, cy = sign % 4, sign // 4
        u0, u1 = cx / 4, (cx + 1) / 4
        v1, v0 = 1 - cy / 16, 1 - (cy + 1) / 16
        bm = bmesh.new()
        uv = bm.loops.layers.uv.new("UVMap")
        w, h, y, zc = 3.5, 0.55, 0.115, F.SHOP_H - 0.95
        f = bm.faces.new([bm.verts.new(v) for v in ((-w / 2, y, zc - h / 2), (w / 2, y, zc - h / 2),
                                                     (w / 2, y, zc + h / 2), (-w / 2, y, zc + h / 2))])
        f.normal_flip()  # face the street (+Y)
        for loop in f.loops:
            x, _, zz = loop.vert.co
            # Seen from the street the sign's left edge is at +X.
            loop[uv].uv = (u0 + (w / 2 - x) / w * (u1 - u0), v0 + (zz - (zc - h / 2)) / h * (v1 - v0))
        sign_obj = mesh_object("sign", bm, self.m["signs"])
        sign_obj.matrix_world = frame_matrix(origin, yaw)
        move_to(sign_obj, col)
        if self.sign_food[sign]:
            self.eatery(origin, yaw)

    def back_row(self, origin, yaw, front_height, col):
        """A plain block behind the shophouse so the street doesn't read as a stage set."""
        rnd = self.rnd
        depth = rnd.uniform(5.0, 12.0)
        rot = Matrix.Rotation(yaw, 4, "Z")
        back = origin + rot @ Vector((0, -MODULE_D + 0.05, 0))
        fp = self.footprint(back, yaw, MODULE_W, depth)
        if not self.fits(fp, corridor_margin=-0.6):
            return
        self.occupy(fp)
        height = max(4.0, front_height + rnd.uniform(-4.0, 6.0))
        mat = F.mats(rnd.choice(Templates.TINTS))["plaster"]
        obj = F.block("filler", (F.W, depth, height), (0, -MODULE_D + 0.05 - depth / 2, height / 2), mat, 3.0)
        obj.matrix_world = frame_matrix(origin, yaw)
        move_to(obj, col)

    def eatery(self, origin, yaw):
        """A low table and plastic stools on the sidewalk in front of a food shop."""
        rot = Matrix.Rotation(yaw, 4, "Z")
        base = origin + rot @ Vector((self.rnd.uniform(-1, 1), 1.3, 0))
        if not self.net.walkable(base, 0.4):
            return
        table = self.tmpl.prop("table", F.table)
        stool = self.tmpl.prop("stool_tint", lambda: F.stool(None))
        self.prop("table", table, frame_matrix(base, yaw), box=((0, 0, 0.22), (0.32, 0.32, 0.22)), knockable=True)
        colour = self.rnd.choice(((0.05, 0.2, 0.6), (0.6, 0.05, 0.04)))
        for dx, dy in ((-0.55, 0.0), (0.55, 0.05), (0.0, 0.55), (0.05, -0.55))[: self.rnd.randint(2, 4)]:
            p = base + rot @ Vector((dx, dy, 0))
            self.prop("stool", stool, frame_matrix(p, yaw + self.rnd.uniform(-0.6, 0.6)), color=colour)

    # ---- raised and sunk roads
    def levels(self):
        """The overpass and the underpass: the road off street level between its walls, parapets, the
        bridge deck over the lower road (abutments, piers, expansion joints) and the tunnel shell under
        the street it passes below (tiled walls, ceiling, light strips, portals)."""
        net, c, rnd = self.net, self.c, self.rnd
        m = self.m
        mats = {
            "road": (m["asphalt"], 4.0),
            "wall": (materials.textured("M_retaining_wall", "sidewalk_concrete", tint=(0.78, 0.77, 0.74)), 2.0),
            "tile": (materials.pbr("M_tunnel_tile", (0.72, 0.7, 0.62), roughness=0.3), 1.0),
            "ceiling": (materials.pbr("M_tunnel_ceiling", (0.16, 0.16, 0.16), roughness=0.8), 2.0),
            "light": (materials.pbr("M_tunnel_light", (1.0, 0.95, 0.85), emission=(1.0, 0.92, 0.78),
                                    emission_strength=8.0), 1.0),
            "joint": (m["bump_black"], 1.0),
            "exit": (materials.pbr("M_exit_sign", (0.05, 0.55, 0.2), emission=(0.1, 0.9, 0.3), emission_strength=4.0), 1.0),
        }
        buckets = {}
        cols = self.level_collision
        up = Vector((0, 0, 1))

        def face(key, pts, toward, collide=None):
            """A face whose normal points along `toward`, into the chunk of its middle."""
            n = (pts[1] - pts[0]).cross(pts[2] - pts[0])
            if n.dot(toward) < 0:
                pts = list(reversed(pts))
            mid = sum(pts, Vector()) / len(pts)
            bm = buckets.setdefault((self.chunk_of(mid), key), bmesh.new())
            bm.faces.new([bm.verts.new(p) for p in pts])
            if collide:
                cols.setdefault(collide[0], (collide[1], []))[1].extend(
                    [[pts[0], pts[1], pts[2]]] + ([[pts[0], pts[2], pts[3]]] if len(pts) == 4 else []))

        half = ROAD_HALF
        d_in, d_out = half + 1.0, half + WALL_OUT  # the walls' faces, either side of the centre line
        lats = [-d_in] + [-half + 2 * half * k / 4 for k in range(5)] + [d_in]
        for lv in net.levels:
            rows = [i for i in range(c.count)
                    if lv in (net.level_at(self.route, i * c.step), net.level_at(self.route, (i + 1) * c.step))]
            rows.append(rows[-1] + 1)
            z = lambda i: c.z[i % c.count]  # noqa: E731
            pt = lambda i, d, h=0.0: c.offset(i, d, h)  # noqa: E731
            sunk = lv["dz"] < 0
            lid = [sunk and Network.on_lid(lv, i * c.step, c) for i in rows]
            if sunk:
                deck = [False] * len(rows)
            else:
                # Rows over the lower road's corridor (its road and sidewalks) carry the bridge deck.
                lo = c.wrap(lv["lower"])
                window = [k % c.count for k in range(int((lo - 80) / c.step), int((lo + 80) / c.step))]

                def lower_dist(p):
                    return min((c.pts[k] - Vector((p.x, p.y, 0))).length for k in window)

                over = [any(lower_dist(pt(i, d)) < half + ROUTE_WALK + 0.5 for d in (-d_out, 0.0, d_out)) for i in rows]
                first = over.index(True)
                last = len(over) - 1 - over[::-1].index(True)
                deck = [first <= k <= last for k in range(len(rows))]
            for k in range(len(rows) - 1):
                i, j = rows[k], rows[k + 1]
                # Road surface, gutter to gutter.
                for d0, d1 in zip(lats, lats[1:]):
                    face("road", [pt(i, d0, z(i)), pt(i, d1, z(i)), pt(j, d1, z(j)), pt(j, d0, z(j))], up,
                         ("road_col", "asphalt"))
                covered = lid[k] and lid[k + 1]
                for side in (1, -1):
                    inward = c.right[i % c.count] * -side
                    a_in, b_in, a_out, b_out = side * d_in, side * d_in, side * d_out, side * d_out
                    if sunk:
                        top = -0.6 if covered else 1.0
                        face("tile" if covered else "wall",
                             [pt(i, a_in, z(i)), pt(j, b_in, z(j)), pt(j, b_in, top), pt(i, a_in, top)], inward,
                             ("wall_col", "concrete"))
                        if not covered:
                            face("wall", [pt(i, a_in, top), pt(j, b_in, top), pt(j, b_out, top), pt(i, a_out, top)], up)
                            face("wall", [pt(i, a_out, KERB_H), pt(j, b_out, KERB_H), pt(j, b_out, top), pt(i, a_out, top)],
                                 -inward, ("wall_col", "concrete"))
                    else:
                        cap_i, cap_j = z(i) + 1.0, z(j) + 1.0
                        foot_i = z(i) - 1.2 if deck[k] else 0.0
                        foot_j = z(j) - 1.2 if deck[k + 1] else 0.0
                        face("wall", [pt(i, a_in, z(i)), pt(j, b_in, z(j)), pt(j, b_in, cap_j), pt(i, a_in, cap_i)], inward,
                             ("wall_col", "concrete"))
                        face("wall", [pt(i, a_in, cap_i), pt(j, b_in, cap_j), pt(j, b_out, cap_j), pt(i, a_out, cap_i)], up)
                        face("wall", [pt(i, a_out, foot_i), pt(j, b_out, foot_j), pt(j, b_out, cap_j), pt(i, a_out, cap_i)],
                             -inward, ("wall_col", "concrete"))
                if covered:
                    face("ceiling", [pt(i, -d_in, -0.6), pt(i, d_in, -0.6), pt(j, d_in, -0.6), pt(j, -d_in, -0.6)], -up,
                         ("wall_col", "concrete"))
                if deck[k] and deck[k + 1]:
                    face("wall", [pt(i, -d_out, z(i) - 1.2), pt(i, d_out, z(i) - 1.2), pt(j, d_out, z(j) - 1.2),
                                  pt(j, -d_out, z(j) - 1.2)], -up, ("wall_col", "concrete"))
            # Ends of the tunnel's lid and the bridge deck.
            along = lambda k: c.tan[rows[k] % c.count]  # noqa: E731
            for k in range(1, len(rows)):
                i = rows[k]
                if lid[k] != lid[k - 1]:
                    out = along(k) * (-1 if lid[k] else 1)  # towards the open cutting
                    face("wall", [pt(i, -d_out, -0.6), pt(i, d_out, -0.6), pt(i, d_out, KERB_H), pt(i, -d_out, KERB_H)],
                         out, ("wall_col", "concrete"))
                    # A parapet along the lid's edge, and the exit sign over the portal.
                    for toward in (out, -out):
                        face("wall", [pt(i, -d_out, KERB_H), pt(i, d_out, KERB_H), pt(i, d_out, 1.0), pt(i, -d_out, 1.0)],
                             toward, ("wall_col", "concrete"))
                    face("exit", [pt(i, -1.2, -1.5), pt(i, 1.2, -1.5), pt(i, 1.2, -0.9), pt(i, -1.2, -0.9)], out)
                if deck[k] != deck[k - 1]:
                    i = rows[k] if deck[k] else rows[k - 1]
                    out = along(k) * (-1 if deck[k] else 1)  # away from under the deck
                    face("wall", [pt(i, -d_out, 0.0), pt(i, d_out, 0.0), pt(i, d_out, z(i) - 1.2), pt(i, -d_out, z(i) - 1.2)],
                         -out, ("wall_col", "concrete"))
                    # An expansion joint across the road at each end of the deck.
                    face("joint", [pt(i, -half, z(i) + 0.006), pt(i, half, z(i) + 0.006),
                                   pt(i + 1, half, z(i + 1) + 0.006), pt(i + 1, -half, z(i + 1) + 0.006)], up)
            if sunk:
                # Light strips along the tunnel ceiling, two rows.
                for k in range(0, len(rows) - 3, 3):
                    if not (lid[k] and lid[k + 2]):
                        continue
                    i = rows[k]
                    for d in (-2.6, 2.6):
                        face("light", [pt(i, d - 0.15, -0.62), pt(i, d + 0.15, -0.62), pt(i + 2, d + 0.15, -0.62),
                                       pt(i + 2, d - 0.15, -0.62)], -up)
            else:
                # Piers under the deck where its centre line is over the lower road's sidewalks.
                pier = self.tmpl.prop("bridge_pier", F.bridge_pier)
                placed = []
                for k in range(len(rows)):
                    if not deck[k]:
                        continue
                    i = rows[k]
                    p = pt(i, 0.0)
                    dist = lower_dist(p)
                    if half + 1.0 < dist < half + ROUTE_WALK - 0.8 and all((p - q).length > 8 for q in placed):
                        placed.append(p)
                        top = z(i) - 1.2 - KERB_H
                        obj = place(pier, Matrix.Translation(p + Vector((0, 0, KERB_H))) @
                                    Matrix.Diagonal((1, 1, top / F.PIER_H, 1)), self.chunk_cols[self.chunk_of(p)])
                        obj.name = f"pier_{len(placed)}"
                        self.collide_box("pier", p + Vector((0, 0, KERB_H + top / 2)), (0.7, 0.7, top / 2), 0)
            if not sunk:
                # A sign gantry over the climb to the deck, standing on the parapet caps.
                k = len(rows) // 5
                i = rows[k]
                gantry = self.tmpl.prop("sign_gantry", lambda: F.sign_gantry(2 * (half + 1.2), 5.8))
                p, t, _ = c.frame(i * c.step)
                self.stand("sign_gantry", gantry, Vector((p.x, p.y, z(i) + 1.0)), Line.yaw(t))
            # Lamps along the raised or sunk road, on its parapets or beside the cutting.
            lamp = self.tmpl.prop("street_lamp", lambda: F.street_lamp(F.mats("grey")))
            side = 1
            for k in range(6, len(rows) - 6, 16):
                i = rows[k]
                if lid[k]:
                    continue
                s = i * c.step
                if sunk:
                    p = pt(i, side * (d_out + 0.3), KERB_H)
                else:
                    p = pt(i, side * (half + 1.2), z(i) + 1.0)
                self.stand("street_lamp", lamp, p, Line.yaw(c.frame(s)[1] * side), (0.12, 0.12, 3.75))
                side = -side
        for (k, key), bm in sorted(buckets.items(), key=lambda kv: kv[0]):
            bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.001)
            mat, tile = mats[key]
            obj = mesh_object(f"level_{key}_{k:02d}", bm, mat)
            box_uv(obj, tile)
            move_to(obj, self.chunk_cols[k])

    # ---- street furniture
    def streets_with_traffic(self):
        return [st for st in self.net.streets if st.kind == "street"]

    def furniture(self):
        """Utility poles every 28-38 m with cable bundles between them, some strung across to the far side."""
        rnd, net = self.rnd, self.net
        tmpl_pole = self.tmpl.prop("pole", lambda: F.pole(F.mats("grey")))
        top = Vector((0, 0, 8.4))
        for st in self.streets_with_traffic():
            line = st.line
            poles = []
            s = 10.0
            while s < line.length - 10:
                edge = st.zone(s) == "edge"
                d = st.half + (1.6 if edge else 0.6)
                p = line.at(s, d, GROUND_Z if edge else KERB_H)
                ok = (not net.road_at(p, 0.6)) if edge else (net.walkable(p, 0.3) and not net.near_junction(p, 16))
                if ok:
                    poles.append((s, p, edge))
                s += rnd.uniform(28, 38)
            for s, p, edge in poles:
                obj = place(tmpl_pole, frame_matrix(p, Line.yaw(line.frame(s)[1])), self.chunk_cols[self.chunk_of(p)])
                obj.name = f"pole_{len(self.poles):03d}"
                self.collide_box("pole", p + Vector((0, 0, 4.5)), (0.16, 0.16, 4.5), 0)
                self.poles.append(p)
            for k in range(len(poles) - (0 if line.closed else 1)):
                s, p, edge = poles[k]
                _, q, _ = poles[(k + 1) % len(poles)]
                if (q - p).length > 60 or len(poles) < 2:
                    continue
                count = 3 if edge else rnd.randint(6, 11)
                bm = F.cables(p + top, q + top, count, sag=rnd.uniform(0.6, 1.1), seed=len(self.poles) * 7 + k)
                self.add(mesh_object("cables", bm, self.m["iron"]), p)
                if not edge and rnd.random() < 0.4:  # across the street to the opposite façade
                    far = line.at(s, -(st.facade - 0.3), KERB_H + rnd.uniform(5.5, 7.0))
                    bm = F.cables(p + top - Vector((0, 0, 0.1)), far, rnd.randint(2, 5), sag=0.5, seed=k + 1000)
                    self.add(mesh_object("cables_across", bm, self.m["iron"]), p)

    def near_pole(self, p, gap=3.0):
        return any((q.to_2d() - p.to_2d()).length < gap for q in self.poles)

    def greenery_and_parking(self):
        rnd, net = self.rnd, self.net
        tree = self.tmpl.prop("tree", F.tree)
        sparrow = self.sparrow_template()
        for st in self.streets_with_traffic():
            line = st.line
            s = 20.0
            while s < line.length - 10:
                if st.zone(s) == "edge":
                    for _ in range(2):
                        side = rnd.choice((1, -1))
                        p = line.at(s, side * rnd.uniform(st.half + 5, st.half + 41), GROUND_Z)
                        if not net.in_corridor(p, 2.5):
                            self.stand("tree", tree, p, rnd.uniform(0, 6.28), (0.25, 0.25, 1.5))
                    s += rnd.uniform(10, 18)
                    continue
                if rnd.random() < 0.35:
                    side = rnd.choice((1, -1))
                    p = line.at(s, side * (st.half + 1.4), KERB_H)
                    if net.walkable(p, 0.8) and not self.near_pole(p) and not net.near_junction(p, 14):
                        self.stand("tree", tree, p, rnd.uniform(0, 6.28), (0.25, 0.25, 1.5))
                if st.walk >= 2.6 and rnd.random() < 0.55:
                    side = rnd.choice((1, -1))
                    for k in range(rnd.randint(2, 5)):
                        sk = s + k * 0.85
                        p, t, r = line.frame(sk)
                        p = p + r * side * (st.half + 2.2) + Vector((0, 0, KERB_H))
                        if not net.walkable(p, 0.9) or net.near_junction(p, 14):
                            continue
                        yaw = Line.yaw(r * side) + rnd.uniform(-0.2, 0.2)  # nose towards the façade
                        self.stand("scooter", sparrow, p, yaw, (0.35, 0.95, 0.55), color=rnd.choice(PAINTS))
                s += rnd.uniform(14, 26)

    def street_furniture(self):
        """Traffic lights at the stop lines of signalled junctions, street-name signs, lamps, road signs,
        bins and shrines. Everything stands on the sidewalk, clear of the roads."""
        rnd, net, T = self.rnd, self.net, self.tmpl
        lamp = T.prop("street_lamp", lambda: F.street_lamp(F.mats("grey")))
        bin_ = T.prop("bin_green", F.bin_green)
        shrine = T.prop("shrine", F.shrine)
        signs = {k: T.prop(f"sign_{k}", (lambda k=k: lambda: F.road_sign(k, seed=7))())
                 for k in ("speed", "no_entry", "no_parking", "give_way", "no_horn")}
        names = [T.prop(f"street_name_{n}", (lambda n=n: lambda: F.street_name_sign(n))()) for n in range(4)]
        lights = {}
        for j in net.junctions:
            if not j.signal:
                continue
            for arm in j.arms:
                st = arm.street
                key = round(st.half - 0.8, 1)
                if key not in lights:
                    lights[key] = T.prop(f"traffic_light_{int(key * 10)}",
                                         (lambda r=key: lambda: F.traffic_light(F.mats("grey"), reach=r))())
                u0 = j.clear(arm) + 0.5
                p = arm.point(u0 + 3.8, st.half + 0.45, KERB_H)
                self.stand(f"traffic_light_{int(key * 10)}", lights[key], p, Line.yaw(-arm.out), (0.2, 0.2, 2.8))
            arm = j.arms[0]
            n = len(self.crossings) % len(names)
            p = arm.point(j.clear(arm) + 6.5, -(arm.street.half + 0.45), KERB_H)
            self.stand(f"street_name_{n}", names[n], p, Line.yaw(-arm.out), (0.06, 0.06, 1.4))
        for st in self.streets_with_traffic():
            line = st.line
            # Street lamps on alternate sides every ~40 m.
            s, side = 25.0, 1
            while s < line.length - 20:
                p = line.at(s, side * (st.half + 0.4), KERB_H)
                if st.zone(s) != "edge" and net.walkable(p, 0.2) and not net.near_junction(p, 12) and not self.near_pole(p, 2):
                    self.stand("street_lamp", lamp, p, Line.yaw(line.frame(s)[1] * side), (0.12, 0.12, 3.75))
                s += rnd.uniform(36, 46)
                side = -side
            # Road signs on the route and the back street, either side, every 60-110 m.
            if st.role != "side":
                s = 40.0
                while s < line.length - 30:
                    side = rnd.choice((1, -1))
                    k = rnd.choice(list(signs))
                    p = line.at(s, side * (st.half + 0.35), KERB_H)
                    if net.walkable(p, 0.2) and not net.near_junction(p, 12):
                        self.stand(f"sign_{k}", signs[k], p, Line.yaw(line.frame(s)[1] * side), (0.05, 0.05, 1.3))
                    s += rnd.uniform(60, 110)
            # Bins and shrines tucked against the façades.
            s = 15.0
            while s < line.length - 15:
                side = rnd.choice((1, -1))
                p = line.at(s, side * (st.facade - 0.45), KERB_H)
                if st.zone(s) != "edge" and net.walkable(p, 0.3) and not net.near_junction(p, 10):
                    yaw = Line.yaw(line.frame(s)[1] * side)
                    if rnd.random() < 0.6:
                        self.stand("bin_green", bin_, p, yaw, (0.32, 0.4, 0.55))
                    else:
                        self.stand("shrine", shrine, p, yaw, (0.32, 0.25, 0.7))
                s += rnd.uniform(25, 45)
        self.fork_signs()

    def fork_signs(self):
        """A direction board on the island where each branch leaves the route, facing riders coming up to it."""
        net = self.net
        for st in net.streets:
            if st.role != "branch" or st.id not in FORK_LABELS:
                continue
            u = 0.0
            while u < st.line.length / 2:
                p = st.line.at(u)
                gap = self.route.dist(p) - self.route.half - st.half
                if gap > 2.4:
                    break
                u += 0.5
            else:
                continue
            p, t, _ = st.line.frame(u + 3.0)
            towards = (self.route.line.at(self.route.line.project(p)[0]) - p).normalized()
            gap = self.route.dist(p) - self.route.half - st.half
            spot = p + towards * (st.half + gap / 2) + Vector((0, 0, KERB_H))
            branch_right = self.route.line.lateral(p) > 0
            left, right = ("< ĐƯỜNG CHÍNH", FORK_LABELS[st.id] + " >") if branch_right else \
                ("< " + FORK_LABELS[st.id], "ĐƯỜNG CHÍNH >")
            tmpl = self.tmpl.prop(f"direction_{st.id}", lambda a=left, b=right: F.direction_sign(a, b))
            _, rt, _ = self.route.line.frame(self.route.line.project(p)[0])
            self.stand(f"direction_{st.id}", tmpl, spot, Line.yaw((rt + t).normalized()), (1.1, 0.1, 1.45))

    def sparrow_template(self):
        """Parked scooters: the Sparrow 110's LOD2 (dozens stand in a chunk), appended from its generated .blend."""
        from srlib.paths import BLEND_OUT
        key = ("prop", "sparrow")
        if key in self.tmpl.cache:
            return self.tmpl.cache[key]
        path = BLEND_OUT / "bikes" / "sparrow-110.blend"
        with bpy.data.libraries.load(str(path)) as (src, dst):
            dst.objects = [n for n in src.objects if n.endswith("_lod2")]
        parts = []
        for o in dst.objects:
            bpy.context.scene.collection.objects.link(o)
            parts.append(o)
        # Their parents (fork, swingarm...) were not appended: bake the parented transforms in.
        obj = join(parts, "tmpl_sparrow")
        move_to(obj, self.tmpl.col)
        self.tmpl.cache[key] = obj
        return obj


    # ---- the square
    def square(self):
        """The fountain, trees, benches, kiosks and lamps on the plaza; landmark buildings round the ring."""
        rnd, net = self.rnd, self.net
        T = self.tmpl
        centre = Vector((*SQUARE, 0))
        cut = net.by_id["square_cut"]
        fountain = T.prop("fountain", lambda: F.fountain(FOUNTAIN_RADIUS))
        place(fountain, frame_matrix(centre, 0.0), self.chunk_cols[self.chunk_of(centre)])
        self.collide_box("fountain", centre + Vector((0, 0, 0.6)), (FOUNTAIN_RADIUS * 0.8, FOUNTAIN_RADIUS * 0.8, 0.6), math.pi / 4)
        self.collide_box("fountain", centre + Vector((0, 0, 0.6)), (FOUNTAIN_RADIUS * 0.8, FOUNTAIN_RADIUS * 0.8, 0.6), 0.0)

        def on_plaza(p, clear=2.0):
            return cut.dist(p) > cut.half + clear and (p - centre).length < PLAZA_RADIUS - 1.5

        tree = T.prop("tree", F.tree)
        bench = T.prop("bench", F.bench)
        lamp = T.prop("street_lamp", lambda: F.street_lamp(F.mats("grey")))
        kiosk = T.prop("kiosk", F.kiosk)
        for k in range(12):
            a = math.radians(15 + 30 * k)
            out = Vector((math.cos(a), math.sin(a), 0))
            p = centre + out * (PLAZA_RADIUS - 6)
            if on_plaza(p):
                self.stand("tree", tree, p, rnd.uniform(0, 6.28), (0.25, 0.25, 1.5))
            b = centre + Vector((math.cos(a + 0.26), math.sin(a + 0.26), 0)) * (PLAZA_RADIUS - 10)
            if on_plaza(b, 1.5):
                self.stand("bench", bench, b, Line.yaw(-Vector((math.cos(a + 0.26), math.sin(a + 0.26), 0))),
                           (0.9, 0.3, 0.45), knockable=True)
            if k % 3 == 0:
                q = centre + Vector((math.cos(a - 0.26), math.sin(a - 0.26), 0)) * (PLAZA_RADIUS - 3)
                if on_plaza(q, 1.0):
                    self.stand("street_lamp", lamp, q, Line.yaw(Vector((math.cos(a), math.sin(a), 0))), (0.12, 0.12, 3.75))
        # Bollards along the cut over the plaza.
        bollard = T.prop("bollard", F.bollard)
        s = 0.0
        while s < cut.line.length:
            p, t, r = cut.line.frame(s)
            for side in (1, -1):
                q = p + r * side * (cut.half + 0.4)
                if net.in_plaza(q, -1.0) and not net.near_junction(q, 10):
                    self.stand("bollard", bollard, q, 0.0, (0.12, 0.12, 0.43), knockable=True)
            s += 3.5
        for deg, colour in ((65, (0.1, 0.35, 0.6)), (115, (0.65, 0.1, 0.05))):
            a = math.radians(deg)
            p = centre + Vector((math.cos(a), math.sin(a), 0)) * 15
            self.stand("kiosk", kiosk, p, Line.yaw(-Vector((math.cos(a), math.sin(a), 0))), (0.9, 0.7, 1.15), color=colour)
        # Landmarks facing the square from outside the ring.
        for deg, name, build, width, depth, height in ((45, "post_office", F.post_office, 26.0, 14.0, 15.0),
                                                        (135, "market_hall", F.market_hall, 30.0, 16.0, 11.0),
                                                        (225, "pagoda_gate", F.pagoda_gate, 14.0, 3.0, 10.4)):
            a = math.radians(deg)
            out = Vector((math.cos(a), math.sin(a), 0))
            origin = centre + out * (RING + ROAD_HALF + ROUTE_WALK + 0.3) + Vector((0, 0, KERB_H))
            yaw = Line.yaw(-out)
            fp = self.footprint(origin, yaw, width, depth)
            if not self.fits(fp):
                print(f"[track] no room for the {name} at {deg} degrees")
                continue
            self.occupy(fp)
            tmpl = T.prop(name, build)
            place(tmpl, frame_matrix(origin, yaw), self.chunk_cols[self.chunk_of(origin)])
            rot = Matrix.Rotation(yaw, 4, "Z")
            self.collide_box(name, origin + rot @ Vector((0, -depth / 2, height / 2)), (width / 2, depth / 2, height / 2), yaw)
            self.blocks.append((self.chunk_of(origin), origin.copy(), yaw, height, "cream", width, depth))
            if name == "pagoda_gate":
                # The temple yard behind the gate: a low wall round it and a hall at the back.
                hall = F.mats("cream")["plaster"]
                back = origin + rot @ Vector((0, -depth - 16, 0))
                fp = self.footprint(back, yaw, 16.0, 10.0)
                if self.fits(fp):
                    self.occupy(fp)
                    obj = join([F.block("hall", (16.0, 10.0, 6.0), (0, -5.0, 3.0), hall)], "temple_hall")
                    obj.matrix_world = frame_matrix(back, yaw)
                    self.add(obj, back)
                    self.collide_box("temple", back + rot @ Vector((0, -5.0, 3.0)), (8.0, 5.0, 3.0), yaw)
                    self.blocks.append((self.chunk_of(back), back.copy(), yaw, 6.0, "cream", 16.0, 10.0))

    # ---- the alley
    def alley(self):
        """Clutter in the ngõ: pot plants, parked scooters and a tea stall along the walls (all knockable),
        washing lines and cable bundles overhead, little shop signs on brackets."""
        rnd, net, T = self.rnd, self.net, self.tmpl
        st = net.by_id["alley"]
        line = st.line
        plant = T.prop("pot_plant", F.potted_plant)
        sparrow = self.sparrow_template()
        laundry = T.prop("laundry", lambda: F.laundry(2 * st.facade))
        sign_tmpls = [T.prop(f"alley_sign_{k}", (lambda k=k: lambda: F.alley_sign(k))()) for k in range(6)]
        table = T.prop("table", F.table)
        stool = T.prop("stool_tint", lambda: F.stool(None))
        ends = 14.0  # keep the mouths of the alley clear

        def inside(p):
            return net.road_at(p) is st and not net.near_junction(p, ends)

        s = ends
        while s < line.length - ends:
            p, t, r = line.frame(s)
            side = rnd.choice((1, -1))
            roll = rnd.random()
            spot = p + r * side * (st.half - 0.35)
            if inside(spot):
                if roll < 0.45:
                    self.stand("pot_plant", plant, spot, rnd.uniform(0, 6.28), (0.25, 0.25, 0.3), knockable=True)
                elif roll < 0.75:
                    self.stand("scooter", sparrow, p + r * side * (st.half - 0.45), Line.yaw(t) + rnd.uniform(-0.1, 0.1),
                               (0.35, 0.95, 0.55), color=rnd.choice(PAINTS), knockable=True)
                elif roll < 0.85:
                    base = p + r * side * (st.half - 0.6)
                    self.stand("table", table, base, Line.yaw(t), (0.32, 0.32, 0.22), knockable=True)
                    for dx in (-0.6, 0.6):
                        self.stand("stool", stool, base + t * dx, rnd.uniform(0, 6.28), color=(0.05, 0.2, 0.6))
            s += rnd.uniform(3.0, 6.0)
        s = ends
        while s < line.length - ends:
            p, t, _ = line.frame(s)
            self.prop("laundry", laundry, frame_matrix(p + Vector((0, 0, rnd.uniform(4.6, 5.3))), Line.yaw(t)),
                      color=rnd.choice(((0.8, 0.2, 0.2), (0.2, 0.4, 0.8), (0.9, 0.85, 0.6), (0.3, 0.6, 0.3))))
            s += rnd.uniform(9.0, 15.0)
        s, k = ends + 5, 0
        while s < line.length - ends:
            p, t, r = line.frame(s)
            side = 1 if k % 2 == 0 else -1
            wall = p + r * side * st.facade + Vector((0, 0, 2.6))
            self.stand(f"alley_sign_{k % 6}", sign_tmpls[k % 6], wall, Line.yaw(-t * side))
            s += rnd.uniform(14.0, 24.0)
            k += 1
        # Cable bundles slung low along one wall.
        pts = [line.at(s, st.facade - 0.3, 4.3) for s in range(int(ends), int(line.length - ends), 20)]
        for a, b in zip(pts, pts[1:]):
            self.add(mesh_object("alley_cables", F.cables(a, b, rnd.randint(3, 6), sag=0.4, seed=int(a.x * 13)), self.m["iron"]), a)

    def market(self):
        rnd, net = self.rnd, self.net
        c = self.c
        stall = self.tmpl.prop("stall", F.stall)
        cart = self.tmpl.prop("cart", F.cart)
        a, b = self.route.line.control_s[25], self.route.line.control_s[27]
        s = a + 6
        while s < b - 6:
            p, t, r = c.frame(s)
            for side in (1, -1):
                if rnd.random() < 0.7:
                    q = p + r * side * (ROAD_HALF + 1.5) + Vector((0, 0, KERB_H))
                    if not net.walkable(q, 0.9) or net.near_junction(q, 14):
                        continue
                    if rnd.random() < 0.7:
                        self.stand("stall", stall, q, Line.yaw(-r * side), (0.85, 0.45, 0.45),
                                   color=rnd.choice(((0.1, 0.25, 0.6), (0.6, 0.1, 0.05), (0.85, 0.85, 0.85))))
                    else:
                        self.stand("cart", cart, q, Line.yaw(t), (0.65, 0.4, 0.8),
                                   color=rnd.choice(((0.75, 0.1, 0.05), (0.1, 0.35, 0.6))))
            s += rnd.uniform(6, 9)

    def decals(self):
        """Puddles, patched asphalt and manhole covers on the roads of every chunk."""
        rnd, g = self.rnd, self.ground
        by_chunk = {}
        for t in g.tris:
            if t.kind == ROAD and t.street is not None and t.street.kind == "street":
                cen = sum((g.coords[i] for i in t.v), Vector()) / 3
                by_chunk.setdefault(self.chunk_of(cen), []).append(t)
        for k, tris in sorted(by_chunk.items()):
            def spot():
                t = rnd.choice(tris)
                a, b, c = (g.coords[i] for i in t.v)
                u, v = rnd.random(), rnd.random()
                if u + v > 1:
                    u, v = 1 - u, 1 - v
                return a + (b - a) * u + (c - a) * v, t.street
            n = max(1, len(tris) // 400)
            puddles, patches, iron = bmesh.new(), bmesh.new(), bmesh.new()
            for _ in range(rnd.randint(3, 7) * n):
                centre, _ = spot()
                r = rnd.uniform(0.4, 1.3)
                ring = [centre + Vector((math.cos(a) * r * rnd.uniform(0.7, 1.15), math.sin(a) * r * rnd.uniform(0.5, 1.0), 0.006))
                        for a in (2 * math.pi * q / 12 for q in range(12))]
                puddles.faces.new([puddles.verts.new(p) for p in ring])
            for _ in range(rnd.randint(2, 4) * n):
                centre, st = spot()
                s, _ = st.line.project(centre)
                _, t, r = st.line.frame(s)
                w, L = rnd.uniform(1.0, 2.0), rnd.uniform(2.0, 4.0)
                corners = [centre + t * x + r * y for x, y in ((0, 0), (0, w), (L, w), (L, 0))]
                if all(self.net.road_at(q) for q in corners):
                    quad_bm([q + Vector((0, 0, 0.004)) for q in corners], patches)
            for _ in range(2 * n):
                centre, _ = spot()
                iron.faces.new([iron.verts.new(centre + Vector((math.cos(a) * 0.35, math.sin(a) * 0.35, 0.006)))
                                for a in (2 * math.pi * q / 14 for q in range(14))])
            for bm, mat, name in ((puddles, self.m["puddle"], "puddles"), (patches, self.m["patch"], "patches"),
                                  (iron, self.m["iron"], "manholes")):
                for f in bm.faces:
                    if f.normal.z < 0:
                        f.normal_flip()
                obj = mesh_object(f"{name}_{k:02d}", bm, mat)
                box_uv(obj, 4.0 if name == "patches" else 1.0)
                move_to(obj, self.chunk_cols[k])

    # ---- metadata
    def markers(self):
        rnd, net = self.rnd, self.net
        c = self.c
        col = self.cols["markers"]
        root = bpy.data.objects.new("track", None)
        col.objects.link(root)
        set_props(root, id=TRACK_ID, name=TRACK_NAME, laps=LAPS, agents=json.dumps(AGENTS),
                  chunk_count=self.chunk_count, road_half_width=ROAD_HALF)
        curve("centerline", [c.road_offset(i, 0.0) for i in range(c.count)], True, col)
        curve("racingline", racing_line(c, ROAD_HALF - 1.2, True), True, col)
        for st in net.streets[1:]:
            if st.role == "branch":
                curve(f"branch_{st.id}", st.line.pts, False, col, kind=st.kind, half_width=st.half,
                      from_s=round(st.from_s, 2), to_s=round(st.to_s, 2))
                curve(f"branchline_{st.id}", racing_line(st.line, max(0.4, st.half - (1.2 if st.half > 3 else 0.6)), False),
                      False, col)
            else:
                curve(f"side_{st.id}", st.line.pts, False, col, kind=st.kind, half_width=st.half)
        for j in net.junctions:
            marker(f"junction_{j.id}", j.position, 0.0, col, paths=json.dumps([st.id for st in j.streets]),
                   signal=json.dumps(j.signal) if j.signal else "")
        for ln in net.lanes():
            curve(ln["id"], ln["points"], ln["closed"], col, direction=ln["direction"], speed_limit=ln["speed"],
                  next=json.dumps(ln["next"]))
        walks = net.sidewalks()
        alley = net.by_id["alley"]
        walks.append([alley.line.pts[i] for i in range(4, alley.line.count - 4)])  # walkers down the alley's middle
        for k, pts in enumerate(walks):
            curve(f"sidewalk_{k + 1:03d}", [p + Vector((0, 0, KERB_H if net.walkable(p) else 0.0)) for p in pts], False, col)
        for pl in net.plazas:
            ring = [pl["centre"] + Vector((math.cos(a), math.sin(a), 0)) * (pl["radius"] - 1.0)
                    for a in (2 * math.pi * q / 32 for q in range(32))]
            curve(pl["id"], ring, True, col)
        # Starting grid: two abreast, 3.2 m apart, behind the line.
        for k in range(8):
            p, t, r = c.frame(-7 - 3.2 * (k // 2))
            marker(f"spawn_{k + 1:02d}", p + r * (-1.3 if k % 2 == 0 else 1.3), Line.yaw(t), col)
        # Gates every ~125 m, only where every way round shares the route.
        spans = [(st.from_s, st.to_s) for st in net.streets if st.role == "branch"]
        gates = []
        count = round(c.length / 125)
        for k in range(count):
            s = k * c.length / count
            for a, b in spans:
                if a - 15 < s < b + 15:
                    s = b + 15
            if all(abs(c.length / 2 - abs(abs(s - g) - c.length / 2)) > 60 for g in gates):
                gates.append(s)
        for k, s in enumerate(sorted(gates)):
            p, t, _ = c.frame(s)
            half_width = ROAD_HALF + (1.0 if net.level_at(self.route, s) else ROUTE_WALK)  # wall to wall off street level
            marker(f"checkpoint_{k + 1:02d}", c.road(s), Line.yaw(t), col, half_width=half_width)
        # Mid-block zebras with a speed bump before every other one, in the town and market.
        s, n = 90.0, 0
        while s < c.length - 60:
            p, t, r = c.frame(s)
            if (self.route.zone(s) != "edge" and not net.near_junction(p, 60) and not net.in_plaza(p, 20)
                    and not net.level_at(self.route, s, 40)):
                self.zebra(c, s, ROAD_HALF)
                self.crossings.append((p - r * SIDEWALK_MID + Vector((0, 0, KERB_H)), p + r * SIDEWALK_MID + Vector((0, 0, KERB_H))))
                if n % 2 == 0:
                    self.bump(s - 12)
                n += 1
                s += rnd.uniform(230, 330)
            else:
                s += 20.0
        ma, mb = c.control_s[25], c.control_s[27]
        self.bump(ma - 15)
        self.bump(mb + 15)
        for k, (a, b) in enumerate(self.crossings):
            mid = (a + b) / 2
            marker(f"crossing_{k + 1:02d}", mid, Line.yaw(b - a), col, a=list(a), b=list(b))
        # Cows in the fields at the edge of town, wandering onto the road.
        ea, eb = c.control_s[21], c.control_s[24]
        for k, f in enumerate((0.3, 0.72)):
            p, t, r = c.frame(ea + (eb - ea) * f)
            cz = bpy.data.objects.new(f"cowzone_{k + 1:02d}", None)
            cz.empty_display_type = "CUBE"
            cz.location = p + r * 10.0
            cz.rotation_euler = (0, 0, Line.yaw(t))
            cz.scale = (18.0, 35.0, 1.0)  # x across the road, y along it
            col.objects.link(cz)
        # Dogs outside shops.
        made = 0
        streets = self.streets_with_traffic()
        while made < 20:
            st = rnd.choice(streets)
            s = rnd.uniform(0, st.line.length)
            side = rnd.choice((1, -1))
            p, t, r = st.line.frame(s)
            q = p + r * side * (st.half + st.walk * 0.75) + Vector((0, 0, KERB_H))
            if st.zone(s) == "edge" or not self.net.walkable(q, 0.3):
                continue
            marker(f"dogspot_{made + 1:02d}", q, Line.yaw(-r * side), col)
            made += 1

    def zebra(self, line, s, half):
        bm = bmesh.new()
        p, t, r = line.frame(s)
        for d in [x * 1.0 - (half - 0.5) for x in range(int(2 * half))]:
            q0, q1 = p + r * d - t * 1.5, p + r * (d + 0.5) - t * 1.5
            quad_bm([v + Vector((0, 0, 0.008)) for v in (q0, q1, q1 + t * 3.0, q0 + t * 3.0)], bm)
        for f in bm.faces:
            if f.normal.z < 0:
                f.normal_flip()
        obj = mesh_object("zebra", bm, self.m["paint_line"])
        box_uv(obj, 1.0)
        self.add(obj, p)

    def bump(self, s):
        c = self.c
        k = len([o for o in self.cols["markers"].objects if o.name.startswith("bump_")]) + 1
        p, t, r = c.frame(s)
        yaw = Line.yaw(t)
        radius, half = 0.25, 4.2
        centre = p + Vector((0, 0, -0.175))
        marker(f"bump_{k:02d}", centre, yaw, self.cols["markers"], half_length=half, radius=radius)
        segs = 14
        for q in range(segs):
            x0 = -half + 2 * half * q / segs
            cyl = shapes.cylinder(radius, 2 * half / segs, 20, "X", location=(x0 + half / segs, 0, 0))
            obj = mesh_object(f"bump_{k:02d}_{q}", cyl, self.m["bump_yellow" if q % 2 == 0 else "bump_black"])
            obj.matrix_world = frame_matrix(centre, yaw)
            self.add(obj, p)

    # ---- collision and ground
    def collision(self):
        g = self.ground
        col = self.cols["collision"]
        groups = {}  # name -> (surface, [triangles as point triples])
        for t in g.tris:
            if t.kind == CUT:
                continue
            z = Vector((0, 0, g.height(t.kind)))
            tri = [g.coords[i] + z for i in t.v]
            if t.kind == ROAD:
                name, surface = ("alley_col", "concrete") if t.street is not None and t.street.kind == "alley" else ("road_col", "asphalt")
            elif t.kind == PLAZA:
                name, surface = "plaza_col", "concrete"
            elif t.kind == WALK:
                name, surface = "sidewalk_col", "concrete"
            elif t.kind == FIELD:
                name, surface = "ground_col", "grass"
            else:
                name, surface = "shoulder_col", "dirt"
            groups.setdefault(name, (surface, []))[1].append(tri)
        for a, b, _, _ in g.kerbs():
            up = Vector((0, 0, KERB_H))
            groups["sidewalk_col"][1].extend([[a, b, b + up], [a, b + up, a + up]])
        for name, (surface, tris) in self.level_collision.items():
            groups.setdefault(name, (surface, []))[1].extend(tris)
        for name, (surface, tris) in groups.items():
            bm = bmesh.new()
            for tri in tris:
                bm.faces.new([bm.verts.new(p) for p in tri])
            bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.001)
            o = mesh_object(name, bm)
            set_props(o, surface=surface)
            move_to(o, col)
        # The fields: one far-view mesh round the whole town (with holes where roads dip below it).
        bm = bmesh.new()
        for t in g.tris:
            if t.kind == FIELD:
                try:
                    bm.faces.new([bm.verts.new(g.coords[i] + Vector((0, 0, FIELD_Z))) for i in t.v])
                except ValueError:
                    pass
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.001)
        ground = mesh_object("ground", bm, self.m["grass"])
        box_uv(ground, 6.0)
        move_to(ground, self.cols["proxy"])

    # ---- far view
    def proxies(self):
        per_chunk = {k: [] for k in range(self.chunk_count)}
        root = bpy.data.objects.new("proxy", None)
        self.cols["proxy"].objects.link(root)
        set_props(root, asset_type="track_proxy")
        bpy.data.objects["ground"].parent = root
        proxy_mats = {t: materials.pbr(f"M_proxy_{t}", tuple(0.45 * x for x in F.PLASTER_TINTS[t]), roughness=0.9)
                      for t in Templates.TINTS}
        for k, origin, yaw, height, tint, w, d in self.blocks:
            bm = shapes.cube((w, d, height), (0, -d / 2, height / 2))
            o = mesh_object("pbox", bm, proxy_mats[tint])
            o.matrix_world = frame_matrix(origin, yaw)
            per_chunk[k].append(o)
        coarse = Ground(self.net, step=5, fillets=False)
        bms = {}
        for t in coarse.tris:
            if t.kind in (FIELD, RAMP, CUT):
                continue
            cen = sum((coarse.coords[i] for i in t.v), Vector()) / 3
            key = (self.chunk_of(cen), "road" if t.kind in (ROAD, PLAZA) else "walk")
            bm = bms.setdefault(key, bmesh.new())
            z = Vector((0, 0, coarse.height(t.kind)))
            bm.faces.new([bm.verts.new(coarse.coords[i] + z) for i in t.v])
        for (k, kind), bm in bms.items():
            bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.001)
            o = mesh_object("pground", bm, self.m["asphalt"] if kind == "road" else self.m["concrete"])
            box_uv(o, 4.0)
            per_chunk[k].append(o)
        for k in range(self.chunk_count):
            if not per_chunk[k]:
                continue
            obj = join(per_chunk[k], f"proxy_{k:02d}")
            move_to(obj, self.cols["proxy"])
            obj.parent = root

    # ---- chunks
    def finish_chunks(self):
        for k, col in enumerate(self.chunk_cols):
            objs = list(col.objects)
            root = bpy.data.objects.new(f"chunk_{k:02d}", None)
            col.objects.link(root)
            lod0 = join(objs, f"chunk_{k:02d}_lod0", root)
            move_to(lod0, col)
            set_props(root, asset_type="track_chunk", chunk=k, center=list(self.chunk_centres[k]))

    def build(self):
        self.ground_meshes()
        self.levels()
        self.markings()
        self.square()  # landmarks claim their ground before the shophouses
        self.buildings()
        self.furniture()
        self.greenery_and_parking()
        self.market()
        self.alley()
        self.decals()
        self.markers()
        self.street_furniture()
        self.collision()
        self.proxies()
        self.finish_chunks()
        tint_by_object_colour()
        print(f"[track] {TRACK_ID}: {self.c.length:.0f} m lap, {len(self.net.streets)} streets, "
              f"{len(self.net.junctions)} junctions, {self.chunk_count} chunks, {len(self.footprints)} footprints, "
              f"{self.prop_count} props, {self.box_count} collision boxes")


def racing_line(line, half, closed, iterations=400, k=6):
    """Smooth a centre line within +-half metres: repeatedly pull points towards the midpoint of their
    neighbours. An open line keeps its ends on the centre line (where it meets the route)."""
    n = line.count
    off = [0.0] * n
    for _ in range(iterations):
        pts = [line.pts[i] + line.right[i] * off[i] for i in range(n)]
        new = off[:]
        for i in range(n):
            if closed:
                a, b = pts[i - k], pts[(i + k) % n]
            else:
                if i < 2 or i > n - 3:
                    new[i] = 0.0
                    continue
                a, b = pts[max(0, i - k)], pts[min(n - 1, i + k)]
            lateral = ((a + b) / 2 - line.pts[i]).dot(line.right[i])
            new[i] = max(-half, min(half, off[i] + 0.5 * (lateral - off[i])))
        off = new
    return [line.road_offset(i, off[i]) for i in range(n)]


def build_track():
    TrackBuilder().build()


ASSETS = {TRACK_ID: ("tracks", build_track)}
