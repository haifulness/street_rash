"""glTF export settings shared by export_all.py and the look-dev build."""
import bpy


def has_nla(objects):
    return any(o.animation_data and o.animation_data.nla_tracks for o in objects)


def export_glb(path, selection=None, images=True, vertex_colors=False):
    """Export the scene (or only `selection`) as .glb: Y-up, modifiers applied (armatures kept), extras on.
    images=False leaves textures out (materials keep their names and factors; the textures ship elsewhere).
    vertex_colors=True writes each mesh's active colour attribute as COLOR_0 (baked light)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    objects = selection if selection is not None else list(bpy.context.scene.objects)
    if selection is not None:
        for o in bpy.context.scene.objects:
            o.select_set(False)
        for o in selection:
            o.select_set(True)
    for o in objects:
        if o.animation_data and o.animation_data.nla_tracks:
            for t in o.animation_data.nla_tracks:
                t.mute = False
            o.animation_data.action = None
    bpy.ops.export_scene.gltf(
        filepath=str(path),
        export_format="GLB",
        use_selection=selection is not None,
        export_extras=True,
        export_yup=True,
        export_apply=True,
        export_texcoords=True,
        export_normals=True,
        export_tangents=False,
        export_materials="EXPORT",
        export_vertex_color="ACTIVE" if vertex_colors else "MATERIAL",
        export_image_format="AUTO" if images else "NONE",
        export_cameras=False,
        export_lights=False,
        export_skins=True,
        export_animations=has_nla(objects),
        export_animation_mode="NLA_TRACKS",
        export_force_sampling=True,
        export_frame_step=1,
        export_def_bones=False,
        export_optimize_animation_size=True,
    )
