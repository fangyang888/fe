"""Photorealistic procedural PBR & volumetric shaders for the 1080p CCTV-style Zhangzhou cinema film."""
import math
import bpy


def srgb_to_linear(c: float) -> float:
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def hex_rgba(hex_str: str, alpha: float = 1.0):
    h = hex_str.lstrip("#")
    return (
        srgb_to_linear(int(h[0:2], 16) / 255.0),
        srgb_to_linear(int(h[2:4], 16) / 255.0),
        srgb_to_linear(int(h[4:6], 16) / 255.0),
        alpha,
    )


def _new_mat(name: str):
    if name in bpy.data.materials:
        bpy.data.materials.remove(bpy.data.materials[name])
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (700, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (360, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat, nt, bsdf, out


def make_rammed_earth_mat():
    """Authentic Fujian Tulou stratified rammed earth (夯土) with subtle horizontal layers & weathering."""
    mat, nt, bsdf, _ = _new_mat("Cinema_RammedEarth")
    n, l = nt.nodes, nt.links
    tc = n.new("ShaderNodeTexCoord"); tc.location = (-900, 0)
    mp = n.new("ShaderNodeMapping"); mp.location = (-700, 120)
    mp.inputs["Scale"].default_value = (1.2, 1.2, 7.5)  # Horizontal earth compaction layers!

    noise_str = n.new("ShaderNodeTexNoise"); noise_str.location = (-460, 220)
    noise_str.inputs["Scale"].default_value = 3.2
    noise_str.inputs["Detail"].default_value = 10.0
    noise_str.inputs["Roughness"].default_value = 0.72

    mix_col = n.new("ShaderNodeMix"); mix_col.data_type = "RGBA"; mix_col.location = (-120, 220)
    mix_col.inputs["A"].default_value = hex_rgba("#C8A87E")
    mix_col.inputs["B"].default_value = hex_rgba("#9B7A54")

    # Fine grit bump + roughness variation
    noise_grit = n.new("ShaderNodeTexNoise"); noise_grit.location = (-460, -140)
    noise_grit.inputs["Scale"].default_value = 28.0
    noise_grit.inputs["Detail"].default_value = 12.0
    noise_grit.inputs["Roughness"].default_value = 0.78

    bump = n.new("ShaderNodeBump"); bump.location = (40, -160)
    bump.inputs["Strength"].default_value = 0.24
    bump.inputs["Distance"].default_value = 0.03

    bsdf.inputs["Roughness"].default_value = 0.86
    bsdf.inputs["Specular IOR Level"].default_value = 0.25

    l.new(tc.outputs["Object"], mp.inputs["Vector"])
    l.new(mp.outputs["Vector"], noise_str.inputs["Vector"])
    l.new(noise_str.outputs["Fac"], mix_col.inputs["Factor"])
    l.new(mix_col.outputs["Result"], bsdf.inputs["Base Color"])
    l.new(tc.outputs["Object"], noise_grit.inputs["Vector"])
    l.new(noise_grit.outputs["Fac"], bump.inputs["Height"])
    l.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def make_minnan_brick_mat():
    """Photorealistic Minnan red brick (闽南红砖) with crisp horizontal coursing on all wall orientations."""
    mat, nt, bsdf, _ = _new_mat("Cinema_MinnanBrick")
    n, l = nt.nodes, nt.links
    tc = n.new("ShaderNodeTexCoord"); tc.location = (-1050, 0)
    sep = n.new("ShaderNodeSeparateXYZ"); sep.location = (-860, 140)
    # Combine (X + Y) as horizontal axis and Z as vertical axis so bricks align horizontally on BOTH X- and Y-facing walls!
    add_xy = n.new("ShaderNodeMath"); add_xy.operation = "ADD"; add_xy.location = (-680, 220)
    comb = n.new("ShaderNodeCombineXYZ"); comb.location = (-500, 140)

    brick = n.new("ShaderNodeTexBrick"); brick.location = (-300, 160)
    brick.offset = 0.5
    brick.inputs["Color1"].default_value = hex_rgba("#A63E26")
    brick.inputs["Color2"].default_value = hex_rgba("#7A2A18")
    brick.inputs["Mortar"].default_value = hex_rgba("#BDB09D")
    brick.inputs["Scale"].default_value = 2.6
    brick.inputs["Mortar Size"].default_value = 0.025
    brick.inputs["Mortar Smooth"].default_value = 0.18
    brick.inputs["Bias"].default_value = -0.15
    brick.inputs["Brick Width"].default_value = 0.52
    brick.inputs["Row Height"].default_value = 0.18

    noise_w = n.new("ShaderNodeTexNoise"); noise_w.location = (-450, -200)
    noise_w.inputs["Scale"].default_value = 1.2
    noise_w.inputs["Detail"].default_value = 8.0

    mix_w = n.new("ShaderNodeMix"); mix_w.data_type = "RGBA"; mix_w.blend_type = "MULTIPLY"; mix_w.location = (40, 140)
    mix_w.inputs["Factor"].default_value = 0.30

    ramp_w = n.new("ShaderNodeValToRGB"); ramp_w.location = (-220, -180)
    ramp_w.color_ramp.elements[0].position = 0.25
    ramp_w.color_ramp.elements[0].color = (0.55, 0.50, 0.46, 1.0)
    ramp_w.color_ramp.elements[1].position = 0.80
    ramp_w.color_ramp.elements[1].color = (1.0, 0.98, 0.95, 1.0)

    bump = n.new("ShaderNodeBump"); bump.location = (120, -160)
    bump.inputs["Strength"].default_value = 0.32
    bump.inputs["Distance"].default_value = 0.02

    bsdf.inputs["Roughness"].default_value = 0.78
    bsdf.inputs["Specular IOR Level"].default_value = 0.32

    l.new(tc.outputs["Object"], sep.inputs["Vector"])
    l.new(sep.outputs["X"], add_xy.inputs[0])
    l.new(sep.outputs["Y"], add_xy.inputs[1])
    l.new(add_xy.outputs["Value"], comb.inputs["X"])
    l.new(sep.outputs["Z"], comb.inputs["Y"])
    l.new(comb.outputs["Vector"], brick.inputs["Vector"])
    l.new(tc.outputs["Object"], noise_w.inputs["Vector"])
    l.new(noise_w.outputs["Fac"], ramp_w.inputs["Fac"])
    l.new(brick.outputs["Color"], mix_w.inputs["A"])
    l.new(ramp_w.outputs["Color"], mix_w.inputs["B"])
    l.new(mix_w.outputs["Result"], bsdf.inputs["Base Color"])
    l.new(brick.outputs["Fac"], bump.inputs["Height"])
    l.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def make_wet_flagstone_mat():
    """Rain-kissed ancient granite street flagstones reflecting glowing lanterns (blockbuster realism!)."""
    mat, nt, bsdf, _ = _new_mat("Cinema_WetFlagstone")
    n, l = nt.nodes, nt.links
    tc = n.new("ShaderNodeTexCoord"); tc.location = (-950, 0)

    brick = n.new("ShaderNodeTexBrick"); brick.location = (-580, 180)
    brick.offset = 0.5
    brick.inputs["Color1"].default_value = hex_rgba("#3B3D40")
    brick.inputs["Color2"].default_value = hex_rgba("#2B2D30")
    brick.inputs["Mortar"].default_value = hex_rgba("#1A1B1D")
    brick.inputs["Scale"].default_value = 2.4
    brick.inputs["Mortar Size"].default_value = 0.025
    brick.inputs["Brick Width"].default_value = 0.65
    brick.inputs["Row Height"].default_value = 0.38

    # Puddle & wet sheen mask
    noise_wet = n.new("ShaderNodeTexNoise"); noise_wet.location = (-580, -140)
    noise_wet.inputs["Scale"].default_value = 0.55
    noise_wet.inputs["Detail"].default_value = 6.0
    noise_wet.inputs["Roughness"].default_value = 0.58

    ramp_r = n.new("ShaderNodeValToRGB"); ramp_r.location = (-260, -140)
    ramp_r.color_ramp.elements[0].position = 0.36
    ramp_r.color_ramp.elements[0].color = (0.04, 0.04, 0.04, 1.0)  # Mirror-wet puddles!
    ramp_r.color_ramp.elements[1].position = 0.68
    ramp_r.color_ramp.elements[1].color = (0.38, 0.38, 0.38, 1.0)  # Damp stone

    bump = n.new("ShaderNodeBump"); bump.location = (60, -220)
    bump.inputs["Strength"].default_value = 0.22
    bump.inputs["Distance"].default_value = 0.02

    bsdf.inputs["Specular IOR Level"].default_value = 0.65
    bsdf.inputs["Coat Weight"].default_value = 0.65
    bsdf.inputs["Coat Roughness"].default_value = 0.08

    l.new(tc.outputs["Object"], brick.inputs["Vector"])
    l.new(tc.outputs["Object"], noise_wet.inputs["Vector"])
    l.new(brick.outputs["Color"], bsdf.inputs["Base Color"])
    l.new(noise_wet.outputs["Fac"], ramp_r.inputs["Fac"])
    l.new(ramp_r.outputs["Color"], bsdf.inputs["Roughness"])
    l.new(brick.outputs["Fac"], bump.inputs["Height"])
    l.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def make_mountain_terrain_mat(name="Cinema_Mountain", col_low="#1D3324", col_mid="#2E4A30", col_high="#465D3B"):
    """Rich layered emerald-pine Fujian mountain shader with altitude & noise variation."""
    mat, nt, bsdf, _ = _new_mat(name)
    n, l = nt.nodes, nt.links
    tc = n.new("ShaderNodeTexCoord"); tc.location = (-950, 0)
    noise1 = n.new("ShaderNodeTexNoise"); noise1.location = (-620, 200)
    noise1.inputs["Scale"].default_value = 0.14
    noise1.inputs["Detail"].default_value = 10.0
    noise1.inputs["Roughness"].default_value = 0.68

    ramp = n.new("ShaderNodeValToRGB"); ramp.location = (-280, 200)
    ramp.color_ramp.elements[0].position = 0.28
    ramp.color_ramp.elements[0].color = hex_rgba(col_low)
    e_m = ramp.color_ramp.elements.new(0.55)
    e_m.color = hex_rgba(col_mid)
    ramp.color_ramp.elements[-1].position = 0.80
    ramp.color_ramp.elements[-1].color = hex_rgba(col_high)

    noise_b = n.new("ShaderNodeTexNoise"); noise_b.location = (-620, -140)
    noise_b.inputs["Scale"].default_value = 1.8
    noise_b.inputs["Detail"].default_value = 12.0
    noise_b.inputs["Roughness"].default_value = 0.75

    bump = n.new("ShaderNodeBump"); bump.location = (40, -140)
    bump.inputs["Strength"].default_value = 0.35
    bump.inputs["Distance"].default_value = 0.12

    bsdf.inputs["Roughness"].default_value = 0.90
    bsdf.inputs["Specular IOR Level"].default_value = 0.18

    l.new(tc.outputs["Object"], noise1.inputs["Vector"])
    l.new(noise1.outputs["Fac"], ramp.inputs["Fac"])
    l.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    l.new(tc.outputs["Object"], noise_b.inputs["Vector"])
    l.new(noise_b.outputs["Fac"], bump.inputs["Height"])
    l.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def make_ocean_mat():
    """Realistic golden-hour shimmering Dongshan ocean surface with animated multi-scale wave bump."""
    mat, nt, bsdf, _ = _new_mat("Cinema_Ocean")
    n, l = nt.nodes, nt.links
    tc = n.new("ShaderNodeTexCoord"); tc.location = (-1000, 0)
    mp = n.new("ShaderNodeMapping"); mp.location = (-780, 0); mp.name = "OceanDrift"

    # Large swell + fine wind ripples combined
    n_big = n.new("ShaderNodeTexNoise"); n_big.location = (-520, 120)
    n_big.inputs["Scale"].default_value = 0.22
    n_big.inputs["Detail"].default_value = 6.0
    n_big.inputs["Roughness"].default_value = 0.52

    n_fine = n.new("ShaderNodeTexNoise"); n_fine.location = (-520, -120)
    n_fine.inputs["Scale"].default_value = 1.65
    n_fine.inputs["Detail"].default_value = 10.0
    n_fine.inputs["Roughness"].default_value = 0.58

    math_add = n.new("ShaderNodeMath"); math_add.operation = "MULTIPLY_ADD"; math_add.location = (-240, 0)
    math_add.inputs[1].default_value = 0.40

    bump = n.new("ShaderNodeBump"); bump.location = (60, -80)
    bump.inputs["Strength"].default_value = 0.36
    bump.inputs["Distance"].default_value = 0.12

    bsdf.inputs["Base Color"].default_value = hex_rgba("#092433")
    bsdf.inputs["Roughness"].default_value = 0.065
    bsdf.inputs["IOR"].default_value = 1.333
    bsdf.inputs["Specular IOR Level"].default_value = 0.85
    bsdf.inputs["Coat Weight"].default_value = 0.90
    bsdf.inputs["Coat Roughness"].default_value = 0.03

    l.new(tc.outputs["Object"], mp.inputs["Vector"])
    l.new(mp.outputs["Vector"], n_big.inputs["Vector"])
    l.new(mp.outputs["Vector"], n_fine.inputs["Vector"])
    l.new(n_fine.outputs["Fac"], math_add.inputs[0])
    l.new(n_big.outputs["Fac"], math_add.inputs[2])
    l.new(math_add.outputs["Value"], bump.inputs["Height"])
    l.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def make_cloud_sea_mat(name="Cinema_CloudSea", base_hex="#F8E7CE", emit_hex="#FFCF94", emit_str=0.32, alpha_max=0.72):
    """Soft glowing layered mountain cloud sea / valley mist shader."""
    mat, nt, bsdf, _ = _new_mat(name)
    n, l = nt.nodes, nt.links
    tc = n.new("ShaderNodeTexCoord"); tc.location = (-900, 0)
    mp = n.new("ShaderNodeMapping"); mp.location = (-700, 0); mp.name = "MistDrift"

    noise = n.new("ShaderNodeTexNoise"); noise.location = (-440, 120)
    noise.inputs["Scale"].default_value = 0.055
    noise.inputs["Detail"].default_value = 8.0
    noise.inputs["Roughness"].default_value = 0.62

    # Radial soft edge fade using Generated UV distance from center
    grad = n.new("ShaderNodeTexGradient"); grad.gradient_type = "QUADRATIC_SPHERE"; grad.location = (-440, -140)
    mp_g = n.new("ShaderNodeMapping"); mp_g.location = (-660, -140)
    mp_g.inputs["Location"].default_value = (-1.0, -1.0, 0.0)
    mp_g.inputs["Scale"].default_value = (2.0, 2.0, 1.0)

    ramp_n = n.new("ShaderNodeValToRGB"); ramp_n.location = (-180, 120)
    ramp_n.color_ramp.elements[0].position = 0.34
    ramp_n.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ramp_n.color_ramp.elements[1].position = 0.76
    ramp_n.color_ramp.elements[1].color = (alpha_max, alpha_max, alpha_max, 1.0)

    mult = n.new("ShaderNodeMath"); mult.operation = "MULTIPLY"; mult.location = (100, 0)

    bsdf.inputs["Base Color"].default_value = hex_rgba(base_hex)
    bsdf.inputs["Roughness"].default_value = 0.95
    bsdf.inputs["Emission Color"].default_value = hex_rgba(emit_hex)
    bsdf.inputs["Emission Strength"].default_value = emit_str

    l.new(tc.outputs["Object"], mp.inputs["Vector"])
    l.new(mp.outputs["Vector"], noise.inputs["Vector"])
    l.new(noise.outputs["Fac"], ramp_n.inputs["Fac"])
    l.new(tc.outputs["Generated"], mp_g.inputs["Vector"])
    l.new(mp_g.outputs["Vector"], grad.inputs["Vector"])
    l.new(ramp_n.outputs["Color"], mult.inputs[0])
    l.new(grad.outputs["Fac"], mult.inputs[1])
    l.new(mult.outputs["Value"], bsdf.inputs["Alpha"])
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "BLENDED"
    return mat


def make_light_beam_mat(name="Cinema_LightBeam", color_hex="#FFD996", strength=1.6, max_alpha=0.22):
    """Volumetric-look soft optical Tyndall sunbeam / lighthouse cone shader (edge-softened via LayerWeight)."""
    mat, nt, bsdf, out = _new_mat(name)
    n, l = nt.nodes, nt.links
    n.remove(bsdf)

    em = n.new("ShaderNodeEmission"); em.location = (180, 100)
    em.inputs["Color"].default_value = hex_rgba(color_hex)
    em.inputs["Strength"].default_value = strength

    transp = n.new("ShaderNodeBsdfTransparent"); transp.location = (180, -80)
    mix = n.new("ShaderNodeMixShader"); mix.location = (460, 0)

    # Fade smoothly along beam length (Generated Z) and at grazing edges (Layer Weight Facing)
    tc = n.new("ShaderNodeTexCoord"); tc.location = (-780, 180)
    sep = n.new("ShaderNodeSeparateXYZ"); sep.location = (-560, 180)
    ramp_z = n.new("ShaderNodeValToRGB"); ramp_z.location = (-320, 180)
    ramp_z.color_ramp.elements[0].position = 0.0
    ramp_z.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    e1 = ramp_z.color_ramp.elements.new(0.18)
    e1.color = (1.0, 1.0, 1.0, 1.0)
    ramp_z.color_ramp.elements[-1].position = 0.98
    ramp_z.color_ramp.elements[-1].color = (0.0, 0.0, 0.0, 1.0)

    lw = n.new("ShaderNodeLayerWeight"); lw.location = (-560, -80)
    lw.inputs["Blend"].default_value = 0.45
    inv = n.new("ShaderNodeMath"); inv.operation = "SUBTRACT"; inv.location = (-340, -80)
    inv.inputs[0].default_value = 1.0
    pow_e = n.new("ShaderNodeMath"); pow_e.operation = "POWER"; pow_e.location = (-160, -80)
    pow_e.inputs[1].default_value = 2.2

    m1 = n.new("ShaderNodeMath"); m1.operation = "MULTIPLY"; m1.location = (0, 60)
    m2 = n.new("ShaderNodeMath"); m2.operation = "MULTIPLY"; m2.location = (180, 240)
    m2.inputs[1].default_value = max_alpha

    l.new(tc.outputs["Generated"], sep.inputs["Vector"])
    l.new(sep.outputs["Z"], ramp_z.inputs["Fac"])
    l.new(lw.outputs["Facing"], inv.inputs[1])
    l.new(inv.outputs["Value"], pow_e.inputs[0])
    l.new(ramp_z.outputs["Color"], m1.inputs[0])
    l.new(pow_e.outputs["Value"], m1.inputs[1])
    l.new(m1.outputs["Value"], m2.inputs[0])
    l.new(m2.outputs["Value"], mix.inputs["Fac"])
    l.new(transp.outputs["BSDF"], mix.inputs[1])
    l.new(em.outputs["Emission"], mix.inputs[2])
    l.new(mix.outputs["Shader"], out.inputs["Surface"])
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "BLENDED"
    return mat


def make_pbr_mat(
    name, col_a, col_b=None, roughness=0.65, bump_scale=30.0, bump_str=0.08,
    metallic=0.0, coat=0.0, coat_rough=0.1, sss=0.0, specular=0.4,
    emit_hex=None, emit_str=0.0, alpha=1.0
):
    mat, nt, bsdf, _ = _new_mat(name)
    n, l = nt.nodes, nt.links
    tc = n.new("ShaderNodeTexCoord"); tc.location = (-740, 0)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Coat Weight"].default_value = coat
    bsdf.inputs["Coat Roughness"].default_value = coat_rough
    bsdf.inputs["Specular IOR Level"].default_value = specular
    bsdf.inputs["Subsurface Weight"].default_value = sss
    if sss > 0:
        bsdf.inputs["Subsurface Scale"].default_value = 0.03
        bsdf.inputs["Subsurface Radius"].default_value = (1.0, 0.95, 0.86)
    bsdf.inputs["Alpha"].default_value = alpha
    if emit_hex and emit_str > 0:
        bsdf.inputs["Emission Color"].default_value = hex_rgba(emit_hex)
        bsdf.inputs["Emission Strength"].default_value = emit_str

    if col_b:
        ns = n.new("ShaderNodeTexNoise"); ns.location = (-460, 160)
        ns.inputs["Scale"].default_value = 9.0
        ns.inputs["Detail"].default_value = 8.0
        mx = n.new("ShaderNodeMix"); mx.data_type = "RGBA"; mx.location = (-100, 160)
        mx.inputs["A"].default_value = hex_rgba(col_a)
        mx.inputs["B"].default_value = hex_rgba(col_b)
        l.new(tc.outputs["Object"], ns.inputs["Vector"])
        l.new(ns.outputs["Fac"], mx.inputs["Factor"])
        l.new(mx.outputs["Result"], bsdf.inputs["Base Color"])
    else:
        bsdf.inputs["Base Color"].default_value = hex_rgba(col_a)

    if bump_str > 0:
        nb = n.new("ShaderNodeTexNoise"); nb.location = (-460, -150)
        nb.inputs["Scale"].default_value = bump_scale
        nb.inputs["Detail"].default_value = 9.0
        bm = n.new("ShaderNodeBump"); bm.location = (-80, -150)
        bm.inputs["Strength"].default_value = bump_str
        bm.inputs["Distance"].default_value = 0.025
        l.new(tc.outputs["Object"], nb.inputs["Vector"])
        l.new(nb.outputs["Fac"], bm.inputs["Height"])
        l.new(bm.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def make_steam_mat():
    mat, nt, bsdf, out = _new_mat("Cinema_Steam")
    n, l = nt.nodes, nt.links
    n.remove(bsdf)

    em = n.new("ShaderNodeEmission"); em.location = (220, 100)
    em.inputs["Color"].default_value = hex_rgba("#FFE9C2")
    em.inputs["Strength"].default_value = 0.72
    transp = n.new("ShaderNodeBsdfTransparent"); transp.location = (220, -80)
    mix = n.new("ShaderNodeMixShader"); mix.location = (480, 0)

    tc = n.new("ShaderNodeTexCoord"); tc.location = (-960, 0)
    sep = n.new("ShaderNodeSeparateXYZ"); sep.location = (-740, 140)

    # Vertical fade along Z
    rz = n.new("ShaderNodeValToRGB"); rz.location = (-460, 260)
    rz.color_ramp.elements[0].position = 0.0
    rz.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ez = rz.color_ramp.elements.new(0.25)
    ez.color = (1.0, 1.0, 1.0, 1.0)
    rz.color_ramp.elements[-1].position = 0.96
    rz.color_ramp.elements[-1].color = (0.0, 0.0, 0.0, 1.0)

    # Horizontal soft Gaussian-like edge fade along X so ribbon edges completely dissolve into wisp!
    rx = n.new("ShaderNodeValToRGB"); rx.location = (-460, 20)
    rx.color_ramp.elements[0].position = 0.05
    rx.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ex = rx.color_ramp.elements.new(0.50)
    ex.color = (1.0, 1.0, 1.0, 1.0)
    rx.color_ramp.elements[-1].position = 0.95
    rx.color_ramp.elements[-1].color = (0.0, 0.0, 0.0, 1.0)

    # Organic wispy turbulence noise
    ns = n.new("ShaderNodeTexNoise"); ns.location = (-460, -200)
    ns.inputs["Scale"].default_value = 4.2
    ns.inputs["Detail"].default_value = 6.0

    m1 = n.new("ShaderNodeMath"); m1.operation = "MULTIPLY"; m1.location = (-160, 140)
    m2 = n.new("ShaderNodeMath"); m2.operation = "MULTIPLY"; m2.location = (10, 60)
    m3 = n.new("ShaderNodeMath"); m3.operation = "MULTIPLY"; m3.location = (180, 220)
    m3.inputs[1].default_value = 0.24

    l.new(tc.outputs["Generated"], sep.inputs["Vector"])
    l.new(sep.outputs["Z"], rz.inputs["Fac"])
    l.new(sep.outputs["X"], rx.inputs["Fac"])
    l.new(tc.outputs["Object"], ns.inputs["Vector"])
    l.new(rz.outputs["Color"], m1.inputs[0])
    l.new(rx.outputs["Color"], m1.inputs[1])
    l.new(m1.outputs["Value"], m2.inputs[0])
    l.new(ns.outputs["Fac"], m2.inputs[1])
    l.new(m2.outputs["Value"], m3.inputs[0])
    l.new(m3.outputs["Value"], mix.inputs["Fac"])
    l.new(transp.outputs["BSDF"], mix.inputs[1])
    l.new(em.outputs["Emission"], mix.inputs[2])
    l.new(mix.outputs["Shader"], out.inputs["Surface"])
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "BLENDED"
    return mat


def create_cinema_materials() -> dict:
    m = {}
    m["rammed_earth"] = make_rammed_earth_mat()
    m["minnan_brick"] = make_minnan_brick_mat()
    m["wet_flagstone"] = make_wet_flagstone_mat()
    m["mountain_sunrise"] = make_mountain_terrain_mat("Cinema_MtnSunrise", "#11211E", "#1A302B", "#284035")
    m["mountain_valley"] = make_mountain_terrain_mat("Cinema_MtnValley", "#1E361E", "#2F4E27", "#4D6432")
    m["ocean"] = make_ocean_mat()
    m["cloud_sunrise"] = make_cloud_sea_mat("Cinema_CloudSunrise", "#FFE3BE", "#FFBC70", emit_str=0.38, alpha_max=0.62)
    m["mist_valley"] = make_cloud_sea_mat("Cinema_MistValley", "#F4ECE0", "#FFE7C4", emit_str=0.22, alpha_max=0.45)
    m["beam_lighthouse"] = make_light_beam_mat("Cinema_LighthouseBeam", "#FFE2A2", strength=2.6, max_alpha=0.22)
    m["beam_sun"] = make_light_beam_mat("Cinema_TeaSunbeam", "#FFD694", strength=1.15, max_alpha=0.11)
    m["steam"] = make_steam_mat()

    # Architectural & natural PBR materials
    m["terracotta_tile"] = make_pbr_mat("Cinema_TerracottaTile", "#A94426", "#7A2D18", roughness=0.58, bump_scale=42, bump_str=0.14, coat=0.12)
    m["dark_chinese_tile"] = make_pbr_mat("Cinema_DarkTile", "#34373B", "#222529", roughness=0.52, bump_scale=45, bump_str=0.14, coat=0.18)
    m["aged_granite"] = make_pbr_mat("Cinema_Granite", "#C7BEB0", "#9E9586", roughness=0.76, bump_scale=38, bump_str=0.18)
    m["carved_stone"] = make_pbr_mat("Cinema_CarvedStone", "#D6CCBC", "#B5A894", roughness=0.74, bump_scale=48, bump_str=0.14)
    m["dark_timber"] = make_pbr_mat("Cinema_DarkTimber", "#352116", "#22140D", roughness=0.62, bump_scale=28, bump_str=0.12)
    m["walnut_table"] = make_pbr_mat("Cinema_WalnutTable", "#261710", "#180E09", roughness=0.34, bump_scale=18, bump_str=0.06, coat=0.45, coat_rough=0.18)
    m["wet_slate_tray"] = make_pbr_mat("Cinema_WetSlate", "#191A1C", "#101113", roughness=0.18, bump_scale=34, bump_str=0.08, coat=0.75, coat_rough=0.07)
    m["pine_foliage"] = make_pbr_mat("Cinema_Pine", "#1E3B21", "#122716", roughness=0.82, bump_scale=25, bump_str=0.15)
    m["bamboo_foliage"] = make_pbr_mat("Cinema_Bamboo", "#3C662E", "#284B1F", roughness=0.72, bump_scale=28, bump_str=0.10, sss=0.12)
    m["basalt"] = make_pbr_mat("Cinema_Basalt", "#191C20", "#0E1013", roughness=0.48, bump_scale=26, bump_str=0.24, coat=0.30, coat_rough=0.18)
    m["sea_foam"] = make_pbr_mat("Cinema_SeaFoam", "#EAE6DC", "#C8D5DA", roughness=0.85, bump_scale=18, bump_str=0.15, emit_hex="#FFF1DC", emit_str=0.18)
    m["lighthouse_white"] = make_pbr_mat("Cinema_LHWhite", "#EFE8DC", "#DDD2BE", roughness=0.62, bump_scale=32, bump_str=0.08)
    m["lighthouse_red"] = make_pbr_mat("Cinema_LHRed", "#B83B24", "#922B18", roughness=0.56, bump_scale=32, bump_str=0.08)
    m["narcissus_leaf"] = make_pbr_mat("Cinema_NarcLeaf", "#2E5434", "#1E3B23", roughness=0.42, bump_scale=20, bump_str=0.03, sss=0.25, coat=0.20)
    m["narcissus_petal"] = make_pbr_mat("Cinema_NarcPetal", "#FFFDF8", "#F4ECE0", roughness=0.26, bump_scale=35, bump_str=0.02, sss=0.55, coat=0.18)
    m["narcissus_gold"] = make_pbr_mat("Cinema_NarcGold", "#EEA826", "#D48814", roughness=0.30, bump_scale=30, bump_str=0.02, sss=0.35, coat=0.25, emit_hex="#FFB838", emit_str=0.12)
    m["porcelain"] = make_pbr_mat("Cinema_Porcelain", "#FBF8F0", "#EFE8DC", roughness=0.10, bump_scale=80, bump_str=0.008, sss=0.22, coat=0.85, coat_rough=0.04)
    m["celadon_vase"] = make_pbr_mat("Cinema_Celadon", "#7A988E", "#627E74", roughness=0.14, bump_scale=60, bump_str=0.01, coat=0.85, coat_rough=0.05)
    m["tea_amber"] = make_pbr_mat("Cinema_TeaAmber", "#C86A14", "#9E4C08", roughness=0.05, bump_str=0.0, coat=0.95, coat_rough=0.02, sss=0.45, emit_hex="#D9781A", emit_str=0.38)
    m["brass"] = make_pbr_mat("Cinema_Brass", "#D6AF66", "#B38A42", roughness=0.28, bump_scale=60, bump_str=0.02, metallic=0.92)
    m["dark_room"] = make_pbr_mat("Cinema_DarkRoom", "#1B1512", "#120E0C", roughness=0.88, bump_scale=22, bump_str=0.08)

    # Glowing Cinema Accents (triggering lush Compositor Bloom!)
    m["lantern_crimson"] = make_pbr_mat("Cinema_LanternCrimson", "#D9381E", "#A82410", roughness=0.45, bump_scale=24, bump_str=0.04, emit_hex="#FF5A24", emit_str=8.5)
    m["warm_window"] = make_pbr_mat("Cinema_WarmWindow", "#FFE0A3", None, roughness=0.35, bump_str=0.0, emit_hex="#FFAE4A", emit_str=3.0)
    m["tulou_rib"] = make_pbr_mat("Cinema_TulouRib", "#4B3A32", "#352822", roughness=0.62, bump_scale=40, bump_str=0.10)
    m["beacon_core"] = make_pbr_mat("Cinema_BeaconCore", "#FFF7DE", None, roughness=0.15, bump_str=0.0, emit_hex="#FFDF88", emit_str=22.0)

    # Cinema Editorial Typography Materials (High contrast ivory/gold on dramatic skies & dark rooms!)
    m["title_ivory"] = make_pbr_mat("Cinema_TitleIvory", "#FFFBF2", None, roughness=0.4, bump_str=0.0, emit_hex="#FFF8EA", emit_str=1.35)
    m["title_gold"] = make_pbr_mat("Cinema_TitleGold", "#EBC174", None, roughness=0.3, bump_str=0.0, metallic=0.35, emit_hex="#F2C672", emit_str=1.25)
    m["title_ink"] = make_pbr_mat("Cinema_TitleInk", "#1A1917", None, roughness=0.75, bump_str=0.0)
    m["title_shadow_bar"] = make_pbr_mat("Cinema_TitleBar", "#E8B866", None, roughness=0.35, bump_str=0.0, emit_hex="#F0BD68", emit_str=1.5)
    return m
