"""Track 1 "Old Quarter Run": a 2.75 km loop through a Vietnamese town, built from the street kit.

The layout is a closed Catmull-Rom centre-line through CONTROL. Along it the generator lays the road,
kerbs, sidewalks and shoulders, rows of shophouses (kit templates, instanced and joined per chunk),
poles and cable bundles, market stalls, decals and road markings, then the metadata objects that
export_track.py turns into track.json:

  track                     root empty: id, name, laps, agent pool sizes
  centerline, racingline    closed poly curves
  lane_##, sidewalk_##      poly curves (props: direction, speed_limit / closed)
  spawn_##, checkpoint_##   empties, rotation Z = heading (props: half_width)
  crossing_##, bump_##      empties (props: a, b / half_length, radius)
  cowzone_##                cube empties, scale = half extents
  dogspot_##                empties
  *_col                     collision trimeshes (prop: surface)
  *_colbox                  cube empties, scale = half extents
  chunk_##                  render chunk roots with a chunk_##_lod0 mesh (export_track.py adds the
                            lightmap UVs and _lod1)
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
from mathutils.kdtree import KDTree

from generators import facade as F
from srlib import materials, shapes
from srlib.paths import BUILD
from srlib.scene import box_uv, join, mesh_object, set_props

TRACK_ID = "vn-old-quarter"
TRACK_NAME = "Old Quarter Run"
LAPS = 3
SEED = 1977

# Centre-line control points in driving order (metres). Start line at the second point, heading +Y.
CONTROL = [
    (0, -150), (0, 0), (0, 200), (0, 330), (-25, 400), (-110, 428), (-260, 422), (-370, 440), (-440, 395),
    (-452, 300), (-438, 205), (-472, 125), (-438, 45), (-462, -70), (-430, -195), (-340, -295), (-200, -335),
    (-60, -318), (80, -352), (205, -318), (255, -238), (190, -190), (70, -228), (8, -205),
]
START_CONTROL = 1
# Zones by control-point span: edge of town (open fields, cows) and the market street.
ZONE_SPANS = {"edge": (13, 16), "market": (17, 19)}

STEP = 2.0
ROAD_HALF = 4.0
KERB_W, KERB_H = 0.2, 0.15
FACADE = 7.0  # façade line, metres from the centre
SIDEWALK_MID = 5.6
SHOULDER = 6.5
GROUND_Z = -0.03
CHUNK_LEN = 200.0
UV_PIECE = 5  # rows (10 m) per disconnected piece of road and sidewalk mesh, for lightmap packing
MODULE_W, MODULE_D = 4.0, 6.0

AGENTS = {"cars": 11, "scooters": 24, "trucks": 6, "pedestrians": 70, "joggers": 14, "dogs": 18, "cows": 6}
LANE_SPEED = 9.0  # m/s
PAINTS = [(0.55, 0.02, 0.02), (0.02, 0.05, 0.25), (0.8, 0.8, 0.82), (0.05, 0.05, 0.05), (0.6, 0.45, 0.05),
          (0.25, 0.04, 0.08), (0.1, 0.3, 0.12), (0.5, 0.5, 0.52)]


# ---------------------------------------------------------------------------------------------- centre-line

def catmull_closed(points, per_metre=2.0):
    n = len(points)
    out = []
    for i in range(n):
        p0, p1, p2, p3 = (Vector((*points[(i + k) % n], 0)) for k in (-1, 0, 1, 2))
        k = max(4, int((p2 - p1).length * per_metre))
        for j in range(k):
            t = j / k
            out.append(0.5 * (2 * p1 + (p2 - p0) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t
                              + (3 * p1 - p0 - 3 * p2 + p3) * t * t * t))
    return out


class Centre:
    """The centre-line resampled every ~STEP metres, with tangents and right vectors (closed loop)."""

    def __init__(self, control, start_index):
        dense = catmull_closed(control)
        cum = [0.0]
        for i in range(len(dense)):
            cum.append(cum[-1] + (dense[(i + 1) % len(dense)] - dense[i]).length)
        total = cum[-1]
        # Start the loop at the start control point.
        start = Vector((*control[start_index], 0))
        s0 = cum[min(range(len(dense)), key=lambda i: (dense[i] - start).length)]
        self.n = int(round(total / STEP))
        self.length = total
        self.step = total / self.n
        self.pts = []
        j = 0
        for k in range(self.n):
            s = (s0 + k * self.step) % total
            if s < cum[j]:
                j = 0
            while cum[j + 1] < s:
                j += 1
            a, b = dense[j], dense[(j + 1) % len(dense)]
            t = (s - cum[j]) / max(cum[j + 1] - cum[j], 1e-9)
            self.pts.append(a.lerp(b, t))
        self.tan, self.right = [], []
        for i in range(self.n):
            t = (self.pts[(i + 1) % self.n] - self.pts[i - 1]).normalized()
            self.tan.append(t)
            self.right.append(Vector((t.y, -t.x, 0)))
        self.kd = KDTree(self.n)
        for i, p in enumerate(self.pts):
            self.kd.insert(p, i)
        self.kd.balance()
        self.control_s = [self.nearest(Vector((*c, 0)))[1] * self.step for c in control]

    def nearest(self, p):
        co, i, d = self.kd.find(Vector((p.x, p.y, 0)))
        return d, i

    def frame(self, s):
        """(point, tangent, right) at distance s (wrapped)."""
        f = (s % self.length) / self.step
        i = int(f) % self.n
        t = f - int(f)
        j = (i + 1) % self.n
        return self.pts[i].lerp(self.pts[j], t), self.tan[i].lerp(self.tan[j], t).normalized(), \
            self.right[i].lerp(self.right[j], t).normalized()

    def offset(self, i, d, z=0.0):
        return self.pts[i % self.n] + self.right[i % self.n] * d + Vector((0, 0, z))

    def yaw(self, t):
        """Blender Z rotation that turns local +Y onto direction t."""
        return math.atan2(-t.x, t.y)


def zone_of(centre, i):
    s = (i % centre.n) * centre.step
    for name, (a, b) in ZONE_SPANS.items():
        sa, sb = centre.control_s[a], centre.control_s[b]
        if sa <= s <= sb:
            return name
    return "town"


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
        self.c = Centre(CONTROL, START_CONTROL)
        self.m = street_materials()
        self.tmpl = Templates()
        self.chunk_count = max(1, round(self.c.length / CHUNK_LEN))
        self.chunk_cols = [collection(f"chunk_{k:02d}") for k in range(self.chunk_count)]
        self.cols = {name: collection(name, hidden=name in ("collision", "markers"))
                     for name in ("collision", "markers", "props", "proxy")}
        self.prop_count = 0
        self.box_count = 0
        self.blocks = []  # (chunk, matrix, height, tint) for the proxies
        self.sign_food = json.loads((BUILD / "textures" / "signs.json").read_text())["food"]

    # ---- chunks
    def chunk_of_index(self, i):
        return min(int(((i % self.c.n) * self.c.step) // (self.c.length / self.chunk_count)), self.chunk_count - 1)

    def chunk_range(self, k):
        per = self.c.n / self.chunk_count
        return int(round(k * per)), int(round((k + 1) * per))

    def add(self, obj, i):
        move_to(obj, self.chunk_cols[self.chunk_of_index(i)])
        return obj

    def collide_box(self, name, center, half, yaw, knockable=False):
        self.box_count += 1
        e = box_empty(f"{name}_{self.box_count:04d}_colbox", center, half, yaw, self.cols["collision"])
        if knockable:
            e["knockable"] = True  # small furniture a bike rides through and knocks over

    def prop(self, model, tmpl, matrix, i, color=None, box=None, knockable=False):
        """Instanced prop: drawn instanced at runtime, present here for baking and collision."""
        self.prop_count += 1
        tmpl["model"] = model  # export_track.py writes each template once as props/<model>.glb
        tmpl["asset_type"] = "prop"
        obj = place(tmpl, matrix, self.cols["props"])
        obj.name = f"prop_{self.prop_count:05d}"
        set_props(obj, model=model, chunk=self.chunk_of_index(i))
        if color is not None:
            obj["color"] = list(color)
        if box is not None:
            center, half = box
            loc, rot, _ = matrix.decompose()
            self.collide_box("prop", loc + rot @ Vector(center), half, rot.to_euler().z, knockable)
        return obj

    # ---- road surface
    def road(self):
        c = self.c
        lat = [-ROAD_HALF, -2.0, 0.0, 2.0, ROAD_HALF]
        for k in range(self.chunk_count):
            a, b = self.chunk_range(k)
            rows = [[c.offset(i, d) for d in lat] for i in range(a, b + 1)]
            obj = mesh_object(f"road_{k:02d}", strip_bm(rows, piece=UV_PIECE), self.m["asphalt"])
            box_uv(obj, 4.0)
            move_to(obj, self.chunk_cols[k])
            self.markings(k, a, b)
            self.sides(k, a, b)

    def sides(self, k, a, b):
        c = self.c
        for side in (1, -1):
            runs, cur = [], None
            for i in range(a, b + 1):
                z = "edge" if zone_of(c, i) == "edge" else "town"
                if cur is None or cur[0] != z:
                    if cur:
                        cur[1].append(i)  # share the boundary row
                    cur = (z, [i])
                    runs.append(cur)
                else:
                    cur[1].append(i)
            for z, idx in runs:
                if len(idx) < 2:
                    continue
                order = idx if side > 0 else idx  # winding fixed below via normals
                if z == "town":
                    kerb = [[c.offset(i, side * ROAD_HALF), c.offset(i, side * ROAD_HALF, KERB_H),
                             c.offset(i, side * (ROAD_HALF + KERB_W), KERB_H)] for i in order]
                    walk = [[c.offset(i, side * (ROAD_HALF + KERB_W), KERB_H), c.offset(i, side * FACADE, KERB_H),
                             c.offset(i, side * FACADE)] for i in order]
                    self.surface(f"kerb_{k:02d}", kerb, self.m["kerb"], side, k, 1.0)
                    self.surface(f"sidewalk_{k:02d}", walk, self.m["concrete"], side, k, 2.0)
                else:
                    sh = [[c.offset(i, side * ROAD_HALF), c.offset(i, side * SHOULDER, GROUND_Z + 0.005)] for i in order]
                    self.surface(f"shoulder_{k:02d}", sh, self.m["laterite"], side, k, 3.0)

    def surface(self, name, rows, mat, side, k, tile):
        bm = strip_bm(rows, piece=UV_PIECE)
        if side < 0:
            bmesh.ops.reverse_faces(bm, faces=bm.faces)
        obj = mesh_object(name, bm, mat)
        box_uv(obj, tile)
        move_to(obj, self.chunk_cols[k])

    def markings(self, k, a, b):
        c = self.c
        bm = bmesh.new()
        z = 0.008
        for i in range(a, b):
            s = i * c.step
            if int(s // 3.0) % 2 == 0:  # dashed centre line, 3 m dash / 3 m gap
                quad_bm([c.offset(i, -0.06, z), c.offset(i, 0.06, z), c.offset(i + 1, 0.06, z), c.offset(i + 1, -0.06, z)], bm)
            for d in (-3.75, 3.65):  # solid edge lines
                quad_bm([c.offset(i, d, z), c.offset(i, d + 0.1, z), c.offset(i + 1, d + 0.1, z), c.offset(i + 1, d, z)], bm)
        obj = mesh_object(f"markings_{k:02d}", bm, self.m["paint_line"])
        box_uv(obj, 1.0)
        move_to(obj, self.chunk_cols[k])

    # ---- buildings
    def facade_line(self, side):
        c = self.c
        pts = [c.offset(i, side * FACADE, KERB_H) for i in range(c.n)]
        cum = [0.0]
        for i in range(c.n):
            cum.append(cum[-1] + (pts[(i + 1) % c.n] - pts[i]).length)
        return pts, cum

    def buildings(self):
        c = self.c
        signs = list(range(64))
        self.rnd.shuffle(signs)
        sign_i = 0
        for side in (1, -1):
            pts, cum = self.facade_line(side)
            u, j = MODULE_W / 2, 0
            while u < cum[-1] - MODULE_W / 2:
                while cum[j + 1] < u:
                    j += 1
                t = (u - cum[j]) / max(cum[j + 1] - cum[j], 1e-9)
                origin = pts[j].lerp(pts[(j + 1) % c.n], t)
                i = j
                u += MODULE_W
                if zone_of(c, i) == "edge":
                    continue
                facing = -c.right[i] * side  # towards the street
                yaw = c.yaw(facing)
                rot = Matrix.Rotation(yaw, 4, "Z")
                ok = True
                for lx, ly in ((-2, 0), (2, 0), (-2, -MODULE_D), (2, -MODULE_D), (0, -MODULE_D)):
                    corner = origin + rot @ Vector((lx, ly, 0))
                    # Behind the façade every point should be its depth further from the road, unless
                    # another stretch of road runs closer (overlap) or the façade line folds (inside bends).
                    if c.nearest(corner)[0] < FACADE - ly - 0.6:
                        ok = False
                        break
                if not ok:
                    continue
                sign = signs[sign_i % len(signs)]
                sign_i += 1
                self.building(origin, yaw, i, sign)

    def building(self, origin, yaw, i, sign):
        rnd = self.rnd
        tint = rnd.choice(Templates.TINTS)
        floors = rnd.choices((0, 1, 2, 3), weights=(1, 4, 4, 2))[0]
        col = self.chunk_cols[self.chunk_of_index(i)]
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
        rot = Matrix.Rotation(yaw, 4, "Z")
        center = origin + rot @ Vector((0, -MODULE_D / 2, height / 2))
        self.collide_box("bldg", center, (MODULE_W / 2, MODULE_D / 2, height / 2), yaw)
        self.blocks.append((self.chunk_of_index(i), origin.copy(), yaw, height, tint))
        if self.sign_food[sign]:
            self.eatery(origin, yaw, i)

    def back_row(self, origin, yaw, front_height, col):
        """A plain block behind the shophouse so the street doesn't read as a stage set."""
        rnd, c = self.rnd, self.c
        rot = Matrix.Rotation(yaw, 4, "Z")
        depth = rnd.uniform(5.0, 12.0)
        for lx, ly in ((-2, -MODULE_D - depth), (2, -MODULE_D - depth), (0, -MODULE_D - depth)):
            if c.nearest(origin + rot @ Vector((lx, ly, 0)))[0] < FACADE - ly - 0.6:
                return
        height = max(4.0, front_height + rnd.uniform(-4.0, 6.0))
        mat = F.mats(rnd.choice(Templates.TINTS))["plaster"]
        obj = F.block("filler", (F.W, depth, height), (0, -MODULE_D + 0.05 - depth / 2, height / 2), mat, 3.0)
        obj.matrix_world = frame_matrix(origin, yaw)
        move_to(obj, col)

    def eatery(self, origin, yaw, i):
        """A low table and plastic stools on the sidewalk in front of a food shop."""
        rot = Matrix.Rotation(yaw, 4, "Z")
        base = origin + rot @ Vector((self.rnd.uniform(-1, 1), 1.3, -KERB_H)) + Vector((0, 0, KERB_H))
        table = self.tmpl.prop("table", F.table)
        stool = self.tmpl.prop("stool_tint", lambda: F.stool(None))
        self.prop("table", table, frame_matrix(base, yaw), i, box=((0, 0, 0.22), (0.32, 0.32, 0.22)), knockable=True)
        colour = self.rnd.choice(((0.05, 0.2, 0.6), (0.6, 0.05, 0.04)))
        for dx, dy in ((-0.55, 0.0), (0.55, 0.05), (0.0, 0.55), (0.05, -0.55))[: self.rnd.randint(2, 4)]:
            p = base + rot @ Vector((dx, dy, 0))
            self.prop("stool", stool, frame_matrix(p, yaw + self.rnd.uniform(-0.6, 0.6)), i, color=colour)

    # ---- street furniture
    def furniture(self):
        c, rnd = self.c, self.rnd
        pole_parts = None
        poles = []
        s = 10.0
        while s < c.length - 20:
            i = int(s / c.step)
            zone = zone_of(c, i)
            d = 4.6 if zone != "edge" else 5.6
            p = c.offset(i, d, KERB_H if zone != "edge" else GROUND_Z)
            poles.append((i, p, zone))
            s += rnd.uniform(28, 38)
        tmpl_pole = self.tmpl.prop("pole", lambda: F.pole(F.mats("grey")))
        for idx, (i, p, zone) in enumerate(poles):
            obj = place(tmpl_pole, frame_matrix(p, c.yaw(c.tan[i])), self.chunk_cols[self.chunk_of_index(i)])
            obj.name = f"pole_{idx:03d}"
            self.collide_box("pole", p + Vector((0, 0, 4.5)), (0.16, 0.16, 4.5), 0)
        top = Vector((0, 0, 8.4))
        for idx in range(len(poles)):
            i, p, zone = poles[idx]
            j, q, _ = poles[(idx + 1) % len(poles)]
            if (q - p).length > 60:
                continue
            count = 3 if zone == "edge" else rnd.randint(6, 11)
            bm = F.cables(p + top, q + top, count, sag=rnd.uniform(0.6, 1.1), seed=idx)
            self.add(mesh_object("cables", bm, self.m["iron"]), i)
            if zone != "edge" and rnd.random() < 0.4:  # across the street to the opposite façade
                far = c.offset(i, -FACADE + 0.3, KERB_H + rnd.uniform(5.5, 7.0))
                bm = F.cables(p + top - Vector((0, 0, 0.1)), far, rnd.randint(2, 5), sag=0.5, seed=idx + 1000)
                self.add(mesh_object("cables_across", bm, self.m["iron"]), i)
        self.poles = poles

    def greenery_and_parking(self):
        c, rnd = self.c, self.rnd
        tree = self.tmpl.prop("tree", F.tree)
        sparrow = self.sparrow_template()
        pole_s = [p[0] * c.step for p in self.poles]

        def near_pole(s, gap=3.0):
            return any(abs(c.length / 2 - abs(abs(s - ps) - c.length / 2)) < gap for ps in pole_s)

        s = 20.0
        while s < c.length - 10:
            i = int(s / c.step)
            zone = zone_of(c, i)
            if zone == "edge":
                for _ in range(2):
                    side = rnd.choice((1, -1))
                    d = side * rnd.uniform(9, 45)
                    p = c.offset(i, d, GROUND_Z)
                    if c.nearest(p)[0] > 8.5:
                        self.prop("tree", tree, frame_matrix(p, rnd.uniform(0, 6.28)), i,
                                  box=((0, 0, 1.5), (0.25, 0.25, 1.5)))
                s += rnd.uniform(10, 18)
                continue
            if rnd.random() < 0.35 and not near_pole(s):
                side = rnd.choice((1, -1))
                p = c.offset(i, side * 5.4, KERB_H)
                self.prop("tree", tree, frame_matrix(p, rnd.uniform(0, 6.28)), i,
                          box=((0, 0, 1.5), (0.25, 0.25, 1.5)))
            if rnd.random() < 0.55:
                side = rnd.choice((1, -1))
                facing = c.right[i] * side  # nose towards the façade
                for k in range(rnd.randint(2, 5)):
                    sk = s + k * 0.85
                    ik = int(sk / c.step)
                    p = c.offset(ik, side * 6.2, KERB_H)
                    yaw = c.yaw(facing) + rnd.uniform(-0.2, 0.2)
                    self.prop("scooter", sparrow, frame_matrix(p, yaw), ik, color=rnd.choice(PAINTS),
                              box=((0, 0, 0.55), (0.35, 0.95, 0.55)))
            s += rnd.uniform(14, 26)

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

    def market(self):
        c, rnd = self.c, self.rnd
        stall = self.tmpl.prop("stall", F.stall)
        cart = self.tmpl.prop("cart", F.cart)
        a, b = (c.control_s[x] for x in ZONE_SPANS["market"])
        s = a + 6
        while s < b - 6:
            i = int(s / c.step)
            for side in (1, -1):
                if rnd.random() < 0.7:
                    p = c.offset(i, side * 5.5, KERB_H)
                    facing = -c.right[i] * side
                    if rnd.random() < 0.7:
                        self.prop("stall", stall, frame_matrix(p, c.yaw(facing)), i,
                                  color=rnd.choice(((0.1, 0.25, 0.6), (0.6, 0.1, 0.05), (0.85, 0.85, 0.85))),
                                  box=((0, 0, 0.45), (0.85, 0.45, 0.45)))
                    else:
                        self.prop("cart", cart, frame_matrix(p, c.yaw(c.tan[i])), i,
                                  color=rnd.choice(((0.75, 0.1, 0.05), (0.1, 0.35, 0.6))),
                                  box=((0, 0, 0.8), (0.65, 0.4, 0.8)))
            s += rnd.uniform(6, 9)

    def decals(self):
        c, rnd = self.c, self.rnd
        for k in range(self.chunk_count):
            a, b = self.chunk_range(k)
            puddles, patches, iron = bmesh.new(), bmesh.new(), bmesh.new()
            for _ in range(rnd.randint(3, 7)):
                i = rnd.randrange(a, b)
                d = rnd.choice((-1, 1)) * rnd.uniform(2.8, 3.8)
                centre = c.offset(i, d, 0.006)
                r = rnd.uniform(0.4, 1.3)
                n = 12
                ring = [centre + Vector((math.cos(t) * r * rnd.uniform(0.7, 1.15), math.sin(t) * r * rnd.uniform(0.5, 1.0), 0))
                        for t in (2 * math.pi * q / n for q in range(n))]
                puddles.faces.new([puddles.verts.new(p) for p in ring])
            for _ in range(rnd.randint(2, 4)):
                i = rnd.randrange(a, b - 2)
                d0 = rnd.uniform(-3.5, 1.5)
                w = rnd.uniform(1.0, 2.0)
                L = rnd.randint(1, 2)
                quad_bm([c.offset(i, d0, 0.004), c.offset(i, d0 + w, 0.004), c.offset(i + L, d0 + w, 0.004),
                         c.offset(i + L, d0, 0.004)], patches)
            for _ in range(2):
                i = rnd.randrange(a, b)
                centre = c.offset(i, rnd.uniform(-2.5, 2.5), 0.006)
                iron.faces.new([iron.verts.new(centre + Vector((math.cos(t) * 0.35, math.sin(t) * 0.35, 0)))
                                for t in (2 * math.pi * q / 14 for q in range(14))])
            for bm, mat, name in ((puddles, self.m["puddle"], "puddles"), (patches, self.m["patch"], "patches"),
                                  (iron, self.m["iron"], "manholes")):
                obj = mesh_object(f"{name}_{k:02d}", bm, mat)
                box_uv(obj, 4.0 if name == "patches" else 1.0)
                move_to(obj, self.chunk_cols[k])

    # ---- metadata
    def markers(self):
        c, rnd = self.c, self.rnd
        col = self.cols["markers"]
        root = bpy.data.objects.new("track", None)
        col.objects.link(root)
        set_props(root, id=TRACK_ID, name=TRACK_NAME, laps=LAPS, agents=json.dumps(AGENTS),
                  chunk_count=self.chunk_count, road_half_width=ROAD_HALF)
        curve("centerline", c.pts, True, col)
        curve("racingline", self.racing_line(), True, col)
        curve("lane_01", [c.offset(i, 2.0) for i in range(c.n)], True, col, direction=1, speed_limit=LANE_SPEED)
        curve("lane_02", [c.offset(i, -2.0) for i in reversed(range(c.n))], True, col, direction=-1,
              speed_limit=LANE_SPEED)
        curve("sidewalk_01", [c.offset(i, SIDEWALK_MID, KERB_H) for i in range(c.n)], True, col)
        curve("sidewalk_02", [c.offset(i, -SIDEWALK_MID, KERB_H) for i in reversed(range(c.n))], True, col)
        # Starting grid: two abreast, 4 m apart, behind the line.
        for k in range(8):
            p, t, r = c.frame(-7 - 4 * (k // 2))
            pos = p + r * (-1.3 if k % 2 == 0 else 1.3)
            marker(f"spawn_{k + 1:02d}", pos, c.yaw(t), col)
        count = round(c.length / 125)
        for k in range(count):
            p, t, _ = c.frame(k * c.length / count)
            marker(f"checkpoint_{k + 1:02d}", p, c.yaw(t), col, half_width=FACADE)
        # Crossings (zebra) and speed bumps in the town and market.
        crossing_s = []
        s = 90.0
        while s < c.length - 60:
            if zone_of(c, int(s / c.step)) != "edge":
                crossing_s.append(s)
            s += rnd.uniform(230, 330)
        zebra = bmesh.new()
        for k, s in enumerate(crossing_s):
            p, t, r = c.frame(s)
            marker(f"crossing_{k + 1:02d}", p, c.yaw(t), col, a=list(p - r * SIDEWALK_MID), b=list(p + r * SIDEWALK_MID))
            for d in [x * 1.0 - 3.5 for x in range(8)]:
                q0, q1 = p + r * d - t * 1.5, p + r * (d + 0.5) - t * 1.5
                zebra_q = [q0, q1, q1 + t * 3.0, q0 + t * 3.0]
                quad_bm([v + Vector((0, 0, 0.008)) for v in zebra_q], zebra)
            if k % 2 == 0:
                self.bump(len([o for o in col.objects if o.name.startswith("bump_")]) + 1, s - 12)
        z_obj = mesh_object("zebra", zebra, self.m["paint_line"])
        box_uv(z_obj, 1.0)
        # Split zebra paint into chunks by nearest crossing.
        self.split_by_chunk(z_obj)
        ma, mb = (c.control_s[x] for x in ZONE_SPANS["market"])
        self.bump(len([o for o in col.objects if o.name.startswith("bump_")]) + 1, ma - 15)
        self.bump(len([o for o in col.objects if o.name.startswith("bump_")]) + 1, mb + 15)
        # Cows in the fields at the edge of town, wandering onto the road.
        ea, eb = (c.control_s[x] for x in ZONE_SPANS["edge"])
        for k, f in enumerate((0.3, 0.72)):
            p, t, r = c.frame(ea + (eb - ea) * f)
            centre = p + r * 10.0
            cz = bpy.data.objects.new(f"cowzone_{k + 1:02d}", None)
            cz.empty_display_type = "CUBE"
            cz.location = centre
            cz.rotation_euler = (0, 0, c.yaw(t))
            cz.scale = (18.0, 35.0, 1.0)  # x across the road, y along it
            col.objects.link(cz)
        # Dogs outside shops.
        made = 0
        while made < 20:
            i = rnd.randrange(c.n)
            if zone_of(c, i) == "edge":
                continue
            side = rnd.choice((1, -1))
            p = c.offset(i, side * 6.3, KERB_H)
            marker(f"dogspot_{made + 1:02d}", p, c.yaw(-c.right[i] * side), col)
            made += 1

    def bump(self, k, s):
        c = self.c
        p, t, r = c.frame(s)
        yaw = c.yaw(t)
        radius, half = 0.25, 4.2
        centre = p + Vector((0, 0, -0.175))
        marker(f"bump_{k:02d}", centre, yaw, self.cols["markers"], half_length=half, radius=radius)
        segs = 14
        for q in range(segs):
            x0 = -half + 2 * half * q / segs
            cyl = shapes.cylinder(radius, 2 * half / segs, 20, "X", location=(x0 + half / segs, 0, 0))
            obj = mesh_object(f"bump_{k:02d}_{q}", cyl, self.m["bump_yellow" if q % 2 == 0 else "bump_black"])
            obj.matrix_world = frame_matrix(centre, yaw)
            self.add(obj, int(s / c.step))

    def split_by_chunk(self, obj):
        """Move a mesh's faces into per-chunk objects by the nearest centre-line point."""
        c = self.c
        me = obj.data
        buckets = {}
        for poly in me.polygons:
            k = self.chunk_of_index(c.nearest(poly.center)[1])
            buckets.setdefault(k, []).append(poly.index)
        for k, polys in buckets.items():
            bm = bmesh.new()
            bm.from_mesh(me)
            keep = set(polys)
            bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.index not in keep], context="FACES")
            part = mesh_object(f"{obj.name}_{k:02d}", bm, me.materials[0])
            move_to(part, self.chunk_cols[k])
        bpy.data.objects.remove(obj, do_unlink=True)

    def racing_line(self, half=2.8, iterations=400, k=6):
        """Smooth the centre-line within the lane edges: repeatedly pull points towards the
        midpoint of their neighbours, clamped to +-half metres laterally."""
        c = self.c
        off = [0.0] * c.n
        for _ in range(iterations):
            pts = [c.pts[i] + c.right[i] * off[i] for i in range(c.n)]
            new = off[:]
            for i in range(c.n):
                mid = (pts[i - k] + pts[(i + k) % c.n]) / 2
                lateral = (mid - c.pts[i]).dot(c.right[i])
                new[i] = max(-half, min(half, off[i] + 0.5 * (lateral - off[i])))
            off = new
        return [c.pts[i] + c.right[i] * off[i] for i in range(c.n)]

    # ---- collision and ground
    def collision(self):
        c = self.c
        col = self.cols["collision"]
        road = strip_bm([[c.offset(i, d) for d in (-ROAD_HALF, 0, ROAD_HALF)] for i in range(c.n + 1)])
        o = mesh_object("road_col", road)
        set_props(o, surface="asphalt")
        move_to(o, col)
        walk, shoulder = bmesh.new(), bmesh.new()
        for side in (1, -1):
            for i in range(c.n):
                town = zone_of(c, i) != "edge" and zone_of(c, i + 1) != "edge"
                rows = []
                for j in (i, i + 1):
                    if town:
                        rows.append([c.offset(j, side * ROAD_HALF), c.offset(j, side * ROAD_HALF, KERB_H),
                                     c.offset(j, side * FACADE, KERB_H)])
                    else:
                        rows.append([c.offset(j, side * ROAD_HALF), c.offset(j, side * SHOULDER, GROUND_Z + 0.005)])
                bm = walk if town else shoulder
                tmp = strip_bm(rows)
                if side < 0:
                    bmesh.ops.reverse_faces(tmp, faces=tmp.faces)
                me = bpy.data.meshes.new("tmp")
                tmp.to_mesh(me)
                tmp.free()
                bm.from_mesh(me)
                bpy.data.meshes.remove(me)
        for bm, name, surface in ((walk, "sidewalk_col", "concrete"), (shoulder, "shoulder_col", "dirt")):
            bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.001)
            o = mesh_object(name, bm)
            set_props(o, surface=surface)
            move_to(o, col)
        # Ground: 100 m grid tiles over the whole area, a little below the road.
        xs = [p.x for p in c.pts]
        ys = [p.y for p in c.pts]
        x0, x1 = math.floor((min(xs) - 300) / 100) * 100, math.ceil((max(xs) + 300) / 100) * 100
        y0, y1 = math.floor((min(ys) - 300) / 100) * 100, math.ceil((max(ys) + 300) / 100) * 100
        rows = [[Vector((x, y, GROUND_Z)) for x in range(x0, x1 + 1, 100)] for y in range(y0, y1 + 1, 100)]
        g = mesh_object("ground_col", strip_bm(rows))
        set_props(g, surface="grass")
        move_to(g, col)
        ground = mesh_object("ground", strip_bm([[Vector((x0, y, GROUND_Z)), Vector((x1, y, GROUND_Z))] for y in (y0, y1)]),
                             self.m["grass"])
        box_uv(ground, 6.0)
        move_to(ground, self.cols["proxy"])

    # ---- far view
    def proxies(self):
        c = self.c
        per_chunk = {k: [] for k in range(self.chunk_count)}
        root = bpy.data.objects.new("proxy", None)
        self.cols["proxy"].objects.link(root)
        set_props(root, asset_type="track_proxy")
        bpy.data.objects["ground"].parent = root
        proxy_mats = {t: materials.pbr(f"M_proxy_{t}", tuple(0.45 * x for x in F.PLASTER_TINTS[t]), roughness=0.9)
                      for t in Templates.TINTS}
        for k, origin, yaw, height, tint in self.blocks:
            bm = shapes.cube((MODULE_W, MODULE_D, height), (0, -MODULE_D / 2, height / 2))
            o = mesh_object("pbox", bm, proxy_mats[tint])
            o.matrix_world = frame_matrix(origin, yaw)
            per_chunk[k].append(o)
        for k in range(self.chunk_count):
            a, b = self.chunk_range(k)
            idx = list(range(a, b, 5)) + [b]
            rows = [[c.offset(i, d, 0.0 if abs(d) <= ROAD_HALF else KERB_H) for d in (-FACADE, -ROAD_HALF, ROAD_HALF, FACADE)]
                    for i in idx]
            road = mesh_object("proad", strip_bm(rows), self.m["asphalt"])
            box_uv(road, 4.0)
            per_chunk[k].append(road)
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
            a, b = self.chunk_range(k)
            centre = sum((self.c.pts[i % self.c.n] for i in range(a, b)), Vector()) / max(b - a, 1)
            set_props(root, asset_type="track_chunk", chunk=k, center=list(centre))

    def build(self):
        self.road()
        self.buildings()
        self.furniture()
        self.greenery_and_parking()
        self.market()
        self.decals()
        self.markers()
        self.collision()
        self.proxies()
        self.finish_chunks()
        tint_by_object_colour()
        print(f"[track] {TRACK_ID}: {self.c.length:.0f} m, {self.chunk_count} chunks, "
              f"{len(self.blocks)} buildings, {self.prop_count} props, {self.box_count} collision boxes")


def build_track():
    TrackBuilder().build()


ASSETS = {TRACK_ID: ("tracks", build_track)}
