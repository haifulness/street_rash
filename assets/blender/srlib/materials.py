"""PBR materials that export cleanly to glTF (metallic-roughness, optional clearcoat)."""
import bpy

from .paths import MATERIALS

_cache = {}


def _principled(mat):
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    return nt, bsdf


def pbr(name, color=(0.5, 0.5, 0.5), metallic=0.0, roughness=0.5, coat=0.0, coat_roughness=0.05,
        emission=None, emission_strength=1.0, alpha=1.0, transmission=0.0, ior=1.5):
    """Flat-colour PBR material. color is linear RGB."""
    if name in _cache:
        return _cache[name]
    mat = bpy.data.materials.new(name)
    nt, bsdf = _principled(mat)
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if coat > 0:
        bsdf.inputs["Coat Weight"].default_value = coat
        bsdf.inputs["Coat Roughness"].default_value = coat_roughness
    if emission is not None:
        bsdf.inputs["Emission Color"].default_value = (*emission, 1.0)
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    if transmission > 0:
        bsdf.inputs["Transmission Weight"].default_value = transmission
        bsdf.inputs["IOR"].default_value = ior
    if alpha < 1.0:
        bsdf.inputs["Alpha"].default_value = alpha
        mat.surface_render_method = "BLENDED"
    _cache[name] = mat
    return mat


def _image(path, non_color):
    img = bpy.data.images.load(str(path), check_existing=True)
    if non_color:
        img.colorspace_settings.name = "Non-Color"
    return img


def textured(name, library, tint=None, roughness_scale=None, metallic=0.0, normal_strength=1.0):
    """PBR material from a texture set in assets/materials/<library>/ (color, normal, roughness).
    Needs UVs in the mesh (see scene.box_uv). tint multiplies the base colour."""
    if name in _cache:
        return _cache[name]
    folder = MATERIALS / library
    if not (folder / "color.jpg").exists():
        raise FileNotFoundError(f"{folder}/color.jpg missing: run node assets/scripts/fetch-materials.mjs")
    mat = bpy.data.materials.new(name)
    nt, bsdf = _principled(mat)
    nodes, links = nt.nodes, nt.links
    col = nodes.new("ShaderNodeTexImage")
    col.image = _image(folder / "color.jpg", False)
    if tint is not None:
        mix = nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0
        mix.inputs["B"].default_value = (*tint, 1.0)
        links.new(col.outputs["Color"], mix.inputs["A"])
        links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    else:
        links.new(col.outputs["Color"], bsdf.inputs["Base Color"])
    rough_path = folder / "roughness.jpg"
    if rough_path.exists():
        rough = nodes.new("ShaderNodeTexImage")
        rough.image = _image(rough_path, True)
        links.new(rough.outputs["Color"], bsdf.inputs["Roughness"])
    elif roughness_scale is not None:
        bsdf.inputs["Roughness"].default_value = roughness_scale
    nrm_path = folder / "normal.jpg"
    if nrm_path.exists():
        nimg = nodes.new("ShaderNodeTexImage")
        nimg.image = _image(nrm_path, True)
        nmap = nodes.new("ShaderNodeNormalMap")
        nmap.inputs["Strength"].default_value = normal_strength
        links.new(nimg.outputs["Color"], nmap.inputs["Color"])
        links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
    bsdf.inputs["Metallic"].default_value = metallic
    _cache[name] = mat
    return mat


def clear_cache():
    _cache.clear()


# Shared palette (linear RGB). Paint is recoloured per rider at runtime.
def paint(color=(0.6, 0.05, 0.02)):
    return pbr("M_paint", color, metallic=0.0, roughness=0.35, coat=1.0, coat_roughness=0.04)


def library():
    """Common bike and vehicle materials."""
    return {
        "paint": paint(),
        "chrome": pbr("M_chrome", (0.9, 0.9, 0.9), metallic=1.0, roughness=0.07),
        "alloy": pbr("M_alloy", (0.7, 0.7, 0.72), metallic=1.0, roughness=0.3),
        "black_metal": pbr("M_black_metal", (0.02, 0.02, 0.022), metallic=1.0, roughness=0.45),
        "steel": pbr("M_steel", (0.55, 0.56, 0.58), metallic=1.0, roughness=0.35),
        "rubber": pbr("M_rubber", (0.018, 0.018, 0.018), roughness=0.88),
        "plastic_black": pbr("M_plastic_black", (0.02, 0.02, 0.02), roughness=0.55),
        "plastic_grey": pbr("M_plastic_grey", (0.12, 0.12, 0.12), roughness=0.6),
        "seat": pbr("M_seat", (0.015, 0.014, 0.013), roughness=0.7),
        "glass": pbr("M_glass", (0.9, 0.92, 0.95), roughness=0.02, transmission=1.0),
        "lamp": pbr("M_lamp", (0.9, 0.9, 0.85), roughness=0.1, emission=(1.0, 0.95, 0.85), emission_strength=2.0),
        "tail_lamp": pbr("M_tail_lamp", (0.5, 0.01, 0.01), roughness=0.15, emission=(1.0, 0.02, 0.01), emission_strength=1.0),
        "amber": pbr("M_amber", (0.8, 0.35, 0.02), roughness=0.15),
        "engine": pbr("M_engine", (0.25, 0.25, 0.26), metallic=1.0, roughness=0.5),
        "disc": pbr("M_disc", (0.6, 0.6, 0.62), metallic=1.0, roughness=0.25),
    }
