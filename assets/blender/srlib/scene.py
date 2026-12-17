"""Scene, object and mesh helpers. Everything works headless (no viewport operators)."""
import math

import bmesh
import bpy
from mathutils import Matrix, Vector


def reset():
    """Empty scene with metric units."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    return scene


def link(obj, parent=None, collection=None):
    (collection or bpy.context.scene.collection).objects.link(obj)
    if parent is not None:
        obj.parent = parent
    return obj


def empty(name, location=(0, 0, 0), parent=None, size=0.1, kind="PLAIN_AXES"):
    obj = bpy.data.objects.new(name, None)
    obj.empty_display_type = kind
    obj.empty_display_size = size
    obj.location = location
    return link(obj, parent)


def mesh_object(name, bm, material=None, parent=None, smooth_angle=None):
    """Turn a bmesh into a linked object. smooth_angle (degrees) = smooth shading with sharp edges above it."""
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    if material is not None:
        me.materials.append(material)
    if smooth_angle is not None:
        me.shade_smooth()
        me.set_sharp_from_angle(angle=math.radians(smooth_angle))
    return link(obj, parent)


def transform_bm(bm, location=(0, 0, 0), rotation=(0, 0, 0), scale=(1, 1, 1)):
    m = (
        Matrix.Translation(Vector(location))
        @ Matrix.Rotation(rotation[2], 4, "Z")
        @ Matrix.Rotation(rotation[1], 4, "Y")
        @ Matrix.Rotation(rotation[0], 4, "X")
        @ Matrix.Diagonal(Vector((*scale, 1)))
    )
    bmesh.ops.transform(bm, matrix=m, verts=bm.verts)
    return bm


def apply_modifiers(obj, only=None):
    """Bake modifiers into the mesh data. only: names of the modifiers to apply; the rest are kept."""
    keep = [m for m in obj.modifiers if only is not None and m.name not in only]
    for m in keep:
        m.show_viewport = False
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(dg)
    me = bpy.data.meshes.new_from_object(ev, preserve_all_data_layers=True, depsgraph=dg)
    old = obj.data
    for m in list(obj.modifiers):
        if m not in keep:
            obj.modifiers.remove(m)
    for m in keep:
        m.show_viewport = True
    obj.data = me
    if old.users == 0:
        bpy.data.meshes.remove(old)
    return obj


def bake_transform(obj):
    """Apply an object's own transform to its mesh data (keeps the parent link)."""
    local = obj.matrix_basis.copy()
    obj.data.transform(local)
    obj.matrix_basis = Matrix.Identity(4)
    return obj


def join(objs, name, parent=None):
    """Join mesh objects into one, in the coordinate frame of `parent` (or world)."""
    objs = [o for o in objs if o.type == "MESH"]
    bm = bmesh.new()
    materials = []
    bpy.context.view_layer.update()
    inv = parent.matrix_world.inverted() if parent is not None else Matrix.Identity(4)
    for o in objs:
        me = o.data.copy()
        me.transform(inv @ o.matrix_world)
        remap = []
        for mat in me.materials:
            if mat not in materials:
                materials.append(mat)
            remap.append(materials.index(mat))
        for poly in me.polygons:
            poly.material_index = remap[poly.material_index] if remap else 0
        bm.from_mesh(me)
        bpy.data.meshes.remove(me)
    for o in objs:
        bpy.data.objects.remove(o, do_unlink=True)
    out = bpy.data.meshes.new(name)
    bm.to_mesh(out)
    bm.free()
    for mat in materials:
        out.materials.append(mat)
    obj = bpy.data.objects.new(name, out)
    return link(obj, parent)


def tri_count(obj):
    dg = bpy.context.evaluated_depsgraph_get()
    me = obj.evaluated_get(dg).to_mesh()
    me.calc_loop_triangles()
    n = len(me.loop_triangles)
    obj.evaluated_get(dg).to_mesh_clear()
    return n


def decimated_copy(obj, name, target_tris, parent=None):
    """Copy of `obj` reduced to about target_tris triangles (collapse decimation)."""
    copy = obj.copy()
    copy.data = obj.data.copy()
    copy.name = name
    link(copy, parent if parent is not None else obj.parent)
    copy.matrix_world = obj.matrix_world.copy()
    tris = tri_count(copy)
    if tris > target_tris:
        mod = copy.modifiers.new("decimate", "DECIMATE")
        mod.ratio = max(0.01, target_tris / tris)
        mod.use_collapse_triangulate = True
        apply_modifiers(copy, only=["decimate"])
    return copy


def make_lods(lod0, base_name, ratios=(0.4, 0.12), parent=None):
    """Rename lod0 to <base>_lod0 and add decimated <base>_lod1.. at each ratio of lod0's triangles."""
    lod0.name = f"{base_name}_lod0"
    lod0.data.name = lod0.name
    tris = tri_count(lod0)
    lods = [lod0]
    for i, ratio in enumerate(ratios, start=1):
        lod = decimated_copy(lod0, f"{base_name}_lod{i}", int(tris * ratio), parent)
        lod.data.name = lod.name
        lods.append(lod)
    return lods


def box_uv(obj, metres_per_tile=1.0, layer="UVMap"):
    """World-scale box projection UVs: each face projects along its dominant normal axis."""
    me = obj.data
    bm = bmesh.new()
    bm.from_mesh(me)
    uv = bm.loops.layers.uv.get(layer) or bm.loops.layers.uv.new(layer)
    s = 1.0 / metres_per_tile
    for f in bm.faces:
        n = f.normal
        ax = max(range(3), key=lambda i: abs(n[i]))
        for loop in f.loops:
            co = loop.vert.co
            if ax == 0:
                loop[uv].uv = (co.y * s * (1 if n.x > 0 else -1), co.z * s)
            elif ax == 1:
                loop[uv].uv = (co.x * s * (-1 if n.y > 0 else 1), co.z * s)
            else:
                loop[uv].uv = (co.x * s, co.y * s * (1 if n.z > 0 else -1))
    bm.to_mesh(me)
    bm.free()
    return obj


def cylinder_uv(obj, axis="X", metres_per_tile=1.0, layer="UVMap"):
    """UVs wrapping around an axis (tyres, tubes)."""
    me = obj.data
    bm = bmesh.new()
    bm.from_mesh(me)
    uv = bm.loops.layers.uv.get(layer) or bm.loops.layers.uv.new(layer)
    a = "XYZ".index(axis)
    b, c = [i for i in range(3) if i != a]
    for f in bm.faces:
        for loop in f.loops:
            co = loop.vert.co
            ang = math.atan2(co[c], co[b])
            loop[uv].uv = ((ang / (2 * math.pi)) + 0.5, co[a] / metres_per_tile)
    bm.to_mesh(me)
    bm.free()
    return obj


def set_props(obj, **props):
    for k, v in props.items():
        obj[k] = v
    return obj


def save(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True)
