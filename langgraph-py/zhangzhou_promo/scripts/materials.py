import bpy


def srgb_to_linear(c: float) -> float:
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def hex_to_rgba(hex_str: str, alpha: float = 1.0):
    h = hex_str.lstrip("#")
    r = srgb_to_linear(int(h[0:2], 16) / 255.0)
    g = srgb_to_linear(int(h[2:4], 16) / 255.0)
    b = srgb_to_linear(int(h[4:6], 16) / 255.0)
    return (r, g, b, alpha)


def _make_tactile_mat(
    name: str,
    color_a: str,
    color_b: str | None = None,
    roughness: float = 0.72,
    bump_scale: float = 45.0,
    bump_strength: float = 0.06,
    color_scale: float = 12.0,
    metallic: float = 0.0,
    coat: float = 0.0,
    coat_roughness: float = 0.12,
    subsurface: float = 0.0,
    specular: float = 0.35,
    emission_hex: str | None = None,
    emission_strength: float = 0.0,
    alpha: float = 1.0,
):
    if name in bpy.data.materials:
        return bpy.data.materials[name]

    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nodes = nt.nodes
    links = nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (600, 0)

    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (280, 0)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Specular IOR Level"].default_value = specular
    bsdf.inputs["Coat Weight"].default_value = coat
    bsdf.inputs["Coat Roughness"].default_value = coat_roughness
    bsdf.inputs["Subsurface Weight"].default_value = subsurface
    if subsurface > 0.0:
        bsdf.inputs["Subsurface Scale"].default_value = 0.04
    bsdf.inputs["Alpha"].default_value = alpha

    if emission_hex and emission_strength > 0.0:
        bsdf.inputs["Emission Color"].default_value = hex_to_rgba(emission_hex)
        bsdf.inputs["Emission Strength"].default_value = emission_strength

    tex_coord = nodes.new("ShaderNodeTexCoord")
    tex_coord.location = (-720, 0)

    if color_b:
        noise_col = nodes.new("ShaderNodeTexNoise")
        noise_col.location = (-440, 180)
        noise_col.inputs["Scale"].default_value = color_scale
        noise_col.inputs["Detail"].default_value = 6.0
        noise_col.inputs["Roughness"].default_value = 0.65

        mix_col = nodes.new("ShaderNodeMix")
        mix_col.data_type = "RGBA"
        mix_col.location = (-80, 180)
        mix_col.inputs["A"].default_value = hex_to_rgba(color_a)
        mix_col.inputs["B"].default_value = hex_to_rgba(color_b)

        links.new(tex_coord.outputs["Object"], noise_col.inputs["Vector"])
        links.new(noise_col.outputs["Fac"], mix_col.inputs["Factor"])
        links.new(mix_col.outputs["Result"], bsdf.inputs["Base Color"])
    else:
        bsdf.inputs["Base Color"].default_value = hex_to_rgba(color_a)

    if bump_strength > 0.0:
        noise_bump = nodes.new("ShaderNodeTexNoise")
        noise_bump.location = (-440, -160)
        noise_bump.inputs["Scale"].default_value = bump_scale
        noise_bump.inputs["Detail"].default_value = 8.0
        noise_bump.inputs["Roughness"].default_value = 0.6

        bump = nodes.new("ShaderNodeBump")
        bump.location = (-80, -160)
        bump.inputs["Strength"].default_value = bump_strength
        bump.inputs["Distance"].default_value = 0.02

        links.new(tex_coord.outputs["Object"], noise_bump.inputs["Vector"])
        links.new(noise_bump.outputs["Fac"], bump.inputs["Height"])
        links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def create_material_library() -> dict:
    """Create the cohesive Anthropic x Zhangzhou tactile material library."""
    mats = {}

    # 1. Signature Anthropic Warm Parchment / Linen Studio Floor & Backdrop
    mats["parchment"] = _make_tactile_mat(
        "Mat_Parchment",
        "#F4EFE6",
        "#EDE5D8",
        roughness=0.88,
        bump_scale=38.0,
        bump_strength=0.025,
        color_scale=4.0,
        specular=0.18,
    )
    mats["parchment_plinth"] = _make_tactile_mat(
        "Mat_ParchmentPlinth",
        "#EAE2D3",
        "#DFD4C2",
        roughness=0.80,
        bump_scale=55.0,
        bump_strength=0.04,
        color_scale=8.0,
        specular=0.22,
    )

    # 2. Anthropic Terracotta / Crail — also Minnan Red Brick & Roof Tiles!
    mats["terracotta"] = _make_tactile_mat(
        "Mat_Terracotta",
        "#D46C49",
        "#BC5636",
        roughness=0.72,
        bump_scale=60.0,
        bump_strength=0.08,
        color_scale=10.0,
        specular=0.28,
    )
    mats["terracotta_roof"] = _make_tactile_mat(
        "Mat_TerracottaRoof",
        "#C35B3A",
        "#9E4328",
        roughness=0.66,
        bump_scale=48.0,
        bump_strength=0.09,
        color_scale=14.0,
        specular=0.32,
    )
    mats["minnan_brick"] = _make_tactile_mat(
        "Mat_MinnanBrick",
        "#B95134",
        "#963C24",
        roughness=0.78,
        bump_scale=75.0,
        bump_strength=0.11,
        color_scale=18.0,
        specular=0.24,
    )

    # 3. Fujian Tulou Rammed Earth (夯土) & Sandstone
    mats["rammed_earth"] = _make_tactile_mat(
        "Mat_RammedEarth",
        "#D8C09E",
        "#C2A57E",
        roughness=0.84,
        bump_scale=42.0,
        bump_strength=0.10,
        color_scale=9.0,
        specular=0.20,
    )
    mats["sandstone"] = _make_tactile_mat(
        "Mat_Sandstone",
        "#E1D8C8",
        "#CEC2AD",
        roughness=0.82,
        bump_scale=65.0,
        bump_strength=0.09,
        color_scale=12.0,
        specular=0.22,
    )
    mats["dark_wood"] = _make_tactile_mat(
        "Mat_DarkWood",
        "#4E3728",
        "#38261B",
        roughness=0.68,
        bump_scale=30.0,
        bump_strength=0.07,
        color_scale=8.0,
        specular=0.28,
    )
    mats["dark_roof_tile"] = _make_tactile_mat(
        "Mat_DarkRoofTile",
        "#8D432C",
        "#6F3220",
        roughness=0.70,
        bump_scale=52.0,
        bump_strength=0.07,
        color_scale=12.0,
        specular=0.28,
    )

    # 4. Editorial Ink Charcoal & Typography
    mats["ink"] = _make_tactile_mat(
        "Mat_Ink",
        "#1E1D1B",
        None,
        roughness=0.78,
        bump_strength=0.0,
        specular=0.15,
    )
    mats["ink_muted"] = _make_tactile_mat(
        "Mat_InkMuted",
        "#5C564E",
        None,
        roughness=0.80,
        bump_strength=0.0,
        specular=0.15,
    )
    mats["accent_text"] = _make_tactile_mat(
        "Mat_AccentText",
        "#C75E3C",
        None,
        roughness=0.72,
        bump_strength=0.0,
        specular=0.20,
    )

    # 5. Sage Hills, Narcissus Leaves, Foliage
    mats["sage_hill"] = _make_tactile_mat(
        "Mat_SageHill",
        "#8D9E88",
        "#768A72",
        roughness=0.85,
        bump_scale=35.0,
        bump_strength=0.06,
        color_scale=5.0,
        specular=0.18,
    )
    mats["sage_dark"] = _make_tactile_mat(
        "Mat_SageDark",
        "#59705A",
        "#455B46",
        roughness=0.78,
        bump_scale=45.0,
        bump_strength=0.06,
        color_scale=8.0,
        specular=0.22,
    )
    mats["narcissus_leaf"] = _make_tactile_mat(
        "Mat_NarcissusLeaf",
        "#5D7C62",
        "#4A664F",
        roughness=0.48,
        bump_scale=25.0,
        bump_strength=0.02,
        subsurface=0.22,
        coat=0.15,
        specular=0.38,
    )

    # 6. Zhangzhou Narcissus Petals & Golden Corona + Porcelain
    mats["narcissus_petal"] = _make_tactile_mat(
        "Mat_NarcissusPetal",
        "#FDFBF6",
        "#F5EFE2",
        roughness=0.28,
        bump_scale=40.0,
        bump_strength=0.015,
        subsurface=0.45,
        coat=0.20,
        specular=0.42,
    )
    mats["narcissus_gold"] = _make_tactile_mat(
        "Mat_NarcissusGold",
        "#E5AE3C",
        "#D49428",
        roughness=0.34,
        bump_scale=35.0,
        bump_strength=0.02,
        subsurface=0.30,
        coat=0.25,
        specular=0.42,
    )
    mats["porcelain"] = _make_tactile_mat(
        "Mat_Porcelain",
        "#FBF8F2",
        "#F1EAE0",
        roughness=0.14,
        bump_scale=90.0,
        bump_strength=0.008,
        subsurface=0.18,
        coat=0.75,
        coat_roughness=0.06,
        specular=0.52,
    )
    mats["brass"] = _make_tactile_mat(
        "Mat_Brass",
        "#C8A462",
        "#B08C4C",
        roughness=0.32,
        bump_scale=80.0,
        bump_strength=0.02,
        metallic=0.88,
        specular=0.55,
    )

    # 7. Dongshan Island Basalt & Calm Translucent Sea
    mats["basalt"] = _make_tactile_mat(
        "Mat_Basalt",
        "#3A3D40",
        "#292B2E",
        roughness=0.78,
        bump_scale=48.0,
        bump_strength=0.14,
        color_scale=12.0,
        specular=0.30,
    )
    mats["sea_water"] = _make_sea_material()
    mats["tea_liquid"] = _make_tea_material()
    mats["steam"] = _make_steam_material()

    # 8. Warm Emissive Accents (Lanterns, Tulou Courtyard Glow, Lighthouse Beacon)
    mats["lantern_glow"] = _make_tactile_mat(
        "Mat_LanternGlow",
        "#DF643A",
        "#C94B28",
        roughness=0.55,
        bump_scale=40.0,
        bump_strength=0.03,
        emission_hex="#FF9554",
        emission_strength=3.8,
    )
    mats["warm_window"] = _make_tactile_mat(
        "Mat_WarmWindow",
        "#FFE1A8",
        None,
        roughness=0.4,
        bump_strength=0.0,
        emission_hex="#FFC675",
        emission_strength=2.6,
    )
    mats["beacon_glow"] = _make_tactile_mat(
        "Mat_BeaconGlow",
        "#FFF3D1",
        None,
        roughness=0.2,
        bump_strength=0.0,
        emission_hex="#FFD584",
        emission_strength=9.0,
    )
    mats["slate_tray"] = _make_tactile_mat(
        "Mat_SlateTray",
        "#2D2C2A",
        "#22211F",
        roughness=0.62,
        bump_scale=55.0,
        bump_strength=0.07,
        color_scale=10.0,
        specular=0.34,
    )
    mats["lighthouse_cream"] = _make_tactile_mat(
        "Mat_LighthouseCream",
        "#F5EFE4",
        "#E8DEC9",
        roughness=0.68,
        bump_scale=50.0,
        bump_strength=0.05,
        specular=0.25,
    )

    return mats


def _make_sea_material():
    name = "Mat_SeaWater"
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nodes = nt.nodes
    links = nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (600, 0)

    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (280, 0)
    bsdf.inputs["Base Color"].default_value = hex_to_rgba("#38697E")
    bsdf.inputs["Roughness"].default_value = 0.18
    bsdf.inputs["Specular IOR Level"].default_value = 0.55
    bsdf.inputs["Coat Weight"].default_value = 0.65
    bsdf.inputs["Coat Roughness"].default_value = 0.08
    bsdf.inputs["Subsurface Weight"].default_value = 0.15
    bsdf.inputs["Subsurface Scale"].default_value = 0.05

    tex = nodes.new("ShaderNodeTexCoord")
    tex.location = (-720, -100)

    mapping = nodes.new("ShaderNodeMapping")
    mapping.location = (-520, -100)
    mapping.name = "SeaMapping"

    noise = nodes.new("ShaderNodeTexNoise")
    noise.location = (-300, -100)
    noise.inputs["Scale"].default_value = 4.5
    noise.inputs["Detail"].default_value = 6.0
    noise.inputs["Roughness"].default_value = 0.45

    bump = nodes.new("ShaderNodeBump")
    bump.location = (-60, -100)
    bump.inputs["Strength"].default_value = 0.14
    bump.inputs["Distance"].default_value = 0.04

    links.new(tex.outputs["Object"], mapping.inputs["Vector"])
    links.new(mapping.outputs["Vector"], noise.inputs["Vector"])
    links.new(noise.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _make_tea_material():
    name = "Mat_TeaLiquid"
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nodes = nt.nodes
    links = nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (520, 0)
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (220, 0)
    bsdf.inputs["Base Color"].default_value = hex_to_rgba("#B45E12")
    bsdf.inputs["Roughness"].default_value = 0.07
    bsdf.inputs["Coat Weight"].default_value = 0.85
    bsdf.inputs["Coat Roughness"].default_value = 0.04
    bsdf.inputs["Subsurface Weight"].default_value = 0.25
    bsdf.inputs["Subsurface Scale"].default_value = 0.04
    bsdf.inputs["Emission Color"].default_value = hex_to_rgba("#A85A14")
    bsdf.inputs["Emission Strength"].default_value = 0.22

    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _make_steam_material():
    name = "Mat_Steam"
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nodes = nt.nodes
    links = nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (640, 0)

    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (320, 0)
    bsdf.inputs["Base Color"].default_value = hex_to_rgba("#FAF6EE")
    bsdf.inputs["Roughness"].default_value = 0.9
    bsdf.inputs["Emission Color"].default_value = hex_to_rgba("#FFFDF7")
    bsdf.inputs["Emission Strength"].default_value = 0.45

    tex = nodes.new("ShaderNodeTexCoord")
    tex.location = (-600, 0)

    sep = nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-380, 120)

    # Fade in from bottom (Z=0) and fade out at top (Z=1) using Generated Z
    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.location = (-120, 120)
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    e_mid = ramp.color_ramp.elements.new(0.35)
    e_mid.color = (0.20, 0.20, 0.20, 1.0)
    ramp.color_ramp.elements[-1].position = 0.98
    ramp.color_ramp.elements[-1].color = (0.0, 0.0, 0.0, 1.0)

    links.new(tex.outputs["Generated"], sep.inputs["Vector"])
    links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bsdf.inputs["Alpha"])
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat
