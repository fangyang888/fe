"""Cycles-grade photorealistic procedural PBR & atmospheric shaders for the Zhangzhou CCTV Masterpiece."""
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
    out.location = (760, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (400, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat, nt, bsdf, out


def make_craggy_mountain_mat():
    """Slope & altitude-driven photorealistic Fujian mountain rock + misty emerald forest shader."""
    mat, nt, bsdf, _ = _new_mat("M_CraggyMountain")
    n, l = nt.nodes, nt.links
    geom = n.new("ShaderNodeNewGeometry"); geom.location = (-1080, 260)
    tc = n.new("ShaderNodeTexCoord"); tc.location = (-1080, -100)

    # Normal Z separates steep rocky cliffs from vegetated slopes!
    sep_n = n.new("ShaderNodeSeparateXYZ"); sep_n.location = (-840, 260)
    ramp_slope = n.new("ShaderNodeValToRGB"); ramp_slope.location = (-560, 260)
    ramp_slope.color_ramp.elements[0].position = 0.56
    ramp_slope.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)  # Steep granite cliff
    ramp_slope.color_ramp.elements[1].position = 0.80
    ramp_slope.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)  # Lush forest canopy

    # Rocky cliff noise color
    n_rock = n.new("ShaderNodeTexNoise"); n_rock.location = (-780, 40)
    n_rock.inputs["Scale"].default_value = 0.25
    n_rock.inputs["Detail"].default_value = 12.0
    n_rock.inputs["Roughness"].default_value = 0.72
    r_rock = n.new("ShaderNodeValToRGB"); r_rock.location = (-520, 40)
    r_rock.color_ramp.elements[0].position = 0.28
    r_rock.color_ramp.elements[0].color = hex_rgba("#11191E")
    r_rock.color_ramp.elements[1].position = 0.78
    r_rock.color_ramp.elements[1].color = hex_rgba("#29343A")

    # Deep emerald-slate pine slope color (青绿山水 photographic depth!)
    n_for = n.new("ShaderNodeTexNoise"); n_for.location = (-780, -180)
    n_for.inputs["Scale"].default_value = 0.22
    n_for.inputs["Detail"].default_value = 12.0
    n_for.inputs["Roughness"].default_value = 0.72
    r_for = n.new("ShaderNodeValToRGB"); r_for.location = (-520, -180)
    r_for.color_ramp.elements[0].position = 0.25
    r_for.color_ramp.elements[0].color = hex_rgba("#091916")
    e_m = r_for.color_ramp.elements.new(0.55)
    e_m.color = hex_rgba("#122B22")
    r_for.color_ramp.elements[-1].position = 0.82
    r_for.color_ramp.elements[-1].color = hex_rgba("#213D2B")

    mix_col = n.new("ShaderNodeMix"); mix_col.data_type = "RGBA"; mix_col.location = (-120, 140)

    # Crisp multi-scale granite cliff crag normal bump
    n_bump = n.new("ShaderNodeTexNoise"); n_bump.location = (-560, -400)
    n_bump.inputs["Scale"].default_value = 2.8
    n_bump.inputs["Detail"].default_value = 15.0
    n_bump.inputs["Roughness"].default_value = 0.82
    bump = n.new("ShaderNodeBump"); bump.location = (80, -240)
    bump.inputs["Strength"].default_value = 0.95
    bump.inputs["Distance"].default_value = 0.45

    bsdf.inputs["Roughness"].default_value = 0.88
    bsdf.inputs["Specular IOR Level"].default_value = 0.22

    l.new(geom.outputs["Normal"], sep_n.inputs["Vector"])
    l.new(sep_n.outputs["Z"], ramp_slope.inputs["Fac"])
    l.new(tc.outputs["Object"], n_rock.inputs["Vector"])
    l.new(n_rock.outputs["Fac"], r_rock.inputs["Fac"])
    l.new(tc.outputs["Object"], n_for.inputs["Vector"])
    l.new(n_for.outputs["Fac"], r_for.inputs["Fac"])
    l.new(ramp_slope.outputs["Color"], mix_col.inputs["Factor"])
    l.new(r_rock.outputs["Color"], mix_col.inputs["A"])
    l.new(r_for.outputs["Color"], mix_col.inputs["B"])
    l.new(mix_col.outputs["Result"], bsdf.inputs["Base Color"])
    l.new(tc.outputs["Object"], n_bump.inputs["Vector"])
    l.new(n_bump.outputs["Fac"], bump.inputs["Height"])
    l.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def make_valley_terrace_mat():
    """Lush sunlit Fujian mountain terraces with varied olive/emerald tea groves and earthy ridges."""
    mat, nt, bsdf, _ = _new_mat("M_ValleyTerrace")
    n, l = nt.nodes, nt.links
    geom = n.new("ShaderNodeNewGeometry"); geom.location = (-1040, 220)
    tc = n.new("ShaderNodeTexCoord"); tc.location = (-1040, -100)
    sep_n = n.new("ShaderNodeSeparateXYZ"); sep_n.location = (-820, 220)

    # Steep terrace bund walls get rich mossy dark earth; flat tops get lush golden-jade tea foliage!
    r_sl = n.new("ShaderNodeValToRGB"); r_sl.location = (-560, 220)
    r_sl.color_ramp.elements[0].position = 0.68
    r_sl.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    r_sl.color_ramp.elements[1].position = 0.88
    r_sl.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)

    n_top = n.new("ShaderNodeTexNoise"); n_top.location = (-780, -40)
    n_top.inputs["Scale"].default_value = 0.18
    n_top.inputs["Detail"].default_value = 10.0
    n_top.inputs["Roughness"].default_value = 0.65
    r_top = n.new("ShaderNodeValToRGB"); r_top.location = (-500, -40)
    r_top.color_ramp.elements[0].position = 0.25
    r_top.color_ramp.elements[0].color = hex_rgba("#1E381B")
    em = r_top.color_ramp.elements.new(0.58)
    em.color = hex_rgba("#385426")
    r_top.color_ramp.elements[-1].position = 0.84
    r_top.color_ramp.elements[-1].color = hex_rgba("#646C31")

    n_wall = n.new("ShaderNodeTexNoise"); n_wall.location = (-780, -260)
    n_wall.inputs["Scale"].default_value = 1.4
    n_wall.inputs["Detail"].default_value = 10.0
    r_wall = n.new("ShaderNodeValToRGB"); r_wall.location = (-500, -260)
    r_wall.color_ramp.elements[0].position = 0.28
    r_wall.color_ramp.elements[0].color = hex_rgba("#33291E")
    r_wall.color_ramp.elements[1].position = 0.78
    r_wall.color_ramp.elements[1].color = hex_rgba("#5A4934")

    mix_c = n.new("ShaderNodeMix"); mix_c.data_type = "RGBA"; mix_c.location = (-120, 120)

    n_bm = n.new("ShaderNodeTexNoise"); n_bm.location = (-500, -460)
    n_bm.inputs["Scale"].default_value = 3.2
    n_bm.inputs["Detail"].default_value = 12.0
    n_bm.inputs["Roughness"].default_value = 0.78
    bm = n.new("ShaderNodeBump"); bm.location = (80, -240)
    bm.inputs["Strength"].default_value = 0.50
    bm.inputs["Distance"].default_value = 0.10

    bsdf.inputs["Roughness"].default_value = 0.86
    bsdf.inputs["Specular IOR Level"].default_value = 0.22

    l.new(geom.outputs["Normal"], sep_n.inputs["Vector"])
    l.new(sep_n.outputs["Z"], r_sl.inputs["Fac"])
    l.new(tc.outputs["Object"], n_top.inputs["Vector"])
    l.new(n_top.outputs["Fac"], r_top.inputs["Fac"])
    l.new(tc.outputs["Object"], n_wall.inputs["Vector"])
    l.new(n_wall.outputs["Fac"], r_wall.inputs["Fac"])
    l.new(r_sl.outputs["Color"], mix_c.inputs["Factor"])
    l.new(r_wall.outputs["Color"], mix_c.inputs["A"])
    l.new(r_top.outputs["Color"], mix_c.inputs["B"])
    l.new(mix_c.outputs["Result"], bsdf.inputs["Base Color"])
    l.new(tc.outputs["Object"], n_bm.inputs["Vector"])
    l.new(n_bm.outputs["Fac"], bm.inputs["Height"])
    l.new(bm.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def make_terrace_water_mat():
    """Mirror-calm sky-reflecting shallow terraced rice paddy water (梯田水镜!)."""
    mat, nt, bsdf, _ = _new_mat("M_TerraceWater")
    n, l = nt.nodes, nt.links
    tc = n.new("ShaderNodeTexCoord"); tc.location = (-720, 0)
    ns = n.new("ShaderNodeTexNoise"); ns.location = (-460, -100)
    ns.inputs["Scale"].default_value = 2.8
    ns.inputs["Detail"].default_value = 6.0
    ns.inputs["Roughness"].default_value = 0.45
    bm = n.new("ShaderNodeBump"); bm.location = (-120, -100)
    bm.inputs["Strength"].default_value = 0.035
    bm.inputs["Distance"].default_value = 0.02

    bsdf.inputs["Base Color"].default_value = hex_rgba("#16231B")
    bsdf.inputs["Roughness"].default_value = 0.028
    bsdf.inputs["IOR"].default_value = 1.333
    bsdf.inputs["Specular IOR Level"].default_value = 0.90
    bsdf.inputs["Coat Weight"].default_value = 1.0
    bsdf.inputs["Coat Roughness"].default_value = 0.015

    l.new(tc.outputs["Object"], ns.inputs["Vector"])
    l.new(ns.outputs["Fac"], bm.inputs["Height"])
    l.new(bm.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def make_rammed_earth_mat():
    """Photorealistic weathered Fujian Tulou stratified rammed earth (夯土肌理)."""
    mat, nt, bsdf, _ = _new_mat("M_RammedEarth")
    n, l = nt.nodes, nt.links
    tc = n.new("ShaderNodeTexCoord"); tc.location = (-950, 0)
    mp = n.new("ShaderNodeMapping"); mp.location = (-740, 120)
    mp.inputs["Scale"].default_value = (1.0, 1.0, 8.5)

    n_str = n.new("ShaderNodeTexNoise"); n_str.location = (-480, 200)
    n_str.inputs["Scale"].default_value = 2.8
    n_str.inputs["Detail"].default_value = 12.0
    n_str.inputs["Roughness"].default_value = 0.72

    n_age = n.new("ShaderNodeTexNoise"); n_age.location = (-480, -20)
    n_age.inputs["Scale"].default_value = 0.65
    n_age.inputs["Detail"].default_value = 8.0

    mix1 = n.new("ShaderNodeMix"); mix1.data_type = "RGBA"; mix1.location = (-180, 200)
    mix1.inputs["A"].default_value = hex_rgba("#C7A376")
    mix1.inputs["B"].default_value = hex_rgba("#8E6C46")

    mix2 = n.new("ShaderNodeMix"); mix2.data_type = "RGBA"; mix2.blend_type = "MULTIPLY"; mix2.location = (60, 160)
    mix2.inputs["Factor"].default_value = 0.30
    r_age = n.new("ShaderNodeValToRGB"); r_age.location = (-220, -40)
    r_age.color_ramp.elements[0].position = 0.25
    r_age.color_ramp.elements[0].color = (0.58, 0.54, 0.48, 1.0)
    r_age.color_ramp.elements[1].position = 0.78
    r_age.color_ramp.elements[1].color = (1.0, 0.98, 0.95, 1.0)

    n_grit = n.new("ShaderNodeTexNoise"); n_grit.location = (-480, -260)
    n_grit.inputs["Scale"].default_value = 26.0
    n_grit.inputs["Detail"].default_value = 12.0
    bm = n.new("ShaderNodeBump"); bm.location = (100, -180)
    bm.inputs["Strength"].default_value = 0.36
    bm.inputs["Distance"].default_value = 0.03

    bsdf.inputs["Roughness"].default_value = 0.88
    bsdf.inputs["Specular IOR Level"].default_value = 0.22

    l.new(tc.outputs["Object"], mp.inputs["Vector"])
    l.new(mp.outputs["Vector"], n_str.inputs["Vector"])
    l.new(n_str.outputs["Fac"], mix1.inputs["Factor"])
    l.new(tc.outputs["Object"], n_age.inputs["Vector"])
    l.new(n_age.outputs["Fac"], r_age.inputs["Fac"])
    l.new(mix1.outputs["Result"], mix2.inputs["A"])
    l.new(r_age.outputs["Color"], mix2.inputs["B"])
    l.new(mix2.outputs["Result"], bsdf.inputs["Base Color"])
    l.new(tc.outputs["Object"], n_grit.inputs["Vector"])
    l.new(n_grit.outputs["Fac"], bm.inputs["Height"])
    l.new(bm.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def make_minnan_brick_mat():
    """Rich aged Minnan red brick masonry with authentic mortar & warm dark patina."""
    mat, nt, bsdf, _ = _new_mat("M_MinnanBrick")
    n, l = nt.nodes, nt.links
    tc = n.new("ShaderNodeTexCoord"); tc.location = (-1080, 0)
    sep = n.new("ShaderNodeSeparateXYZ"); sep.location = (-880, 140)
    add_xy = n.new("ShaderNodeMath"); add_xy.operation = "ADD"; add_xy.location = (-700, 220)
    comb = n.new("ShaderNodeCombineXYZ"); comb.location = (-520, 140)

    brick = n.new("ShaderNodeTexBrick"); brick.location = (-320, 160)
    brick.offset = 0.5
    brick.inputs["Color1"].default_value = hex_rgba("#9E3820")
    brick.inputs["Color2"].default_value = hex_rgba("#6E2414")
    brick.inputs["Mortar"].default_value = hex_rgba("#AFA08D")
    brick.inputs["Scale"].default_value = 2.8
    brick.inputs["Mortar Size"].default_value = 0.022
    brick.inputs["Mortar Smooth"].default_value = 0.18
    brick.inputs["Bias"].default_value = -0.18
    brick.inputs["Brick Width"].default_value = 0.52
    brick.inputs["Row Height"].default_value = 0.17

    n_w = n.new("ShaderNodeTexNoise"); n_w.location = (-520, -180)
    n_w.inputs["Scale"].default_value = 0.85
    n_w.inputs["Detail"].default_value = 10.0
    r_w = n.new("ShaderNodeValToRGB"); r_w.location = (-260, -180)
    r_w.color_ramp.elements[0].position = 0.25
    r_w.color_ramp.elements[0].color = (0.45, 0.40, 0.38, 1.0)
    r_w.color_ramp.elements[1].position = 0.80
    r_w.color_ramp.elements[1].color = (1.0, 0.96, 0.92, 1.0)

    mix_w = n.new("ShaderNodeMix"); mix_w.data_type = "RGBA"; mix_w.blend_type = "MULTIPLY"; mix_w.location = (60, 140)
    mix_w.inputs["Factor"].default_value = 0.42

    bm = n.new("ShaderNodeBump"); bm.location = (120, -160)
    bm.inputs["Strength"].default_value = 0.42
    bm.inputs["Distance"].default_value = 0.025

    bsdf.inputs["Roughness"].default_value = 0.78
    bsdf.inputs["Specular IOR Level"].default_value = 0.32

    l.new(tc.outputs["Object"], sep.inputs["Vector"])
    l.new(sep.outputs["X"], add_xy.inputs[0])
    l.new(sep.outputs["Y"], add_xy.inputs[1])
    l.new(add_xy.outputs["Value"], comb.inputs["X"])
    l.new(sep.outputs["Z"], comb.inputs["Y"])
    l.new(comb.outputs["Vector"], brick.inputs["Vector"])
    l.new(tc.outputs["Object"], n_w.inputs["Vector"])
    l.new(n_w.outputs["Fac"], r_w.inputs["Fac"])
    l.new(brick.outputs["Color"], mix_w.inputs["A"])
    l.new(r_w.outputs["Color"], mix_w.inputs["B"])
    l.new(mix_w.outputs["Result"], bsdf.inputs["Base Color"])
    l.new(brick.outputs["Fac"], bm.inputs["Height"])
    l.new(bm.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def make_wet_cobblestone_mat():
    """Rain-slicked ancient dark granite cobblestones with realistic mirror puddles reflecting crimson lanterns."""
    mat, nt, bsdf, _ = _new_mat("M_WetCobblestone")
    n, l = nt.nodes, nt.links
    tc = n.new("ShaderNodeTexCoord"); tc.location = (-1000, 0)

    brick = n.new("ShaderNodeTexBrick"); brick.location = (-620, 200)
    brick.offset = 0.5
    brick.inputs["Color1"].default_value = hex_rgba("#2D3034")
    brick.inputs["Color2"].default_value = hex_rgba("#1E2024")
    brick.inputs["Mortar"].default_value = hex_rgba("#101113")
    brick.inputs["Scale"].default_value = 2.6
    brick.inputs["Mortar Size"].default_value = 0.028
    brick.inputs["Brick Width"].default_value = 0.62
    brick.inputs["Row Height"].default_value = 0.34

    n_pud = n.new("ShaderNodeTexNoise"); n_pud.location = (-620, -100)
    n_pud.inputs["Scale"].default_value = 0.42
    n_pud.inputs["Detail"].default_value = 8.0
    n_pud.inputs["Roughness"].default_value = 0.55

    r_rough = n.new("ShaderNodeValToRGB"); r_rough.location = (-300, -100)
    r_rough.color_ramp.elements[0].position = 0.34
    r_rough.color_ramp.elements[0].color = (0.04, 0.04, 0.04, 1.0)
    r_rough.color_ramp.elements[1].position = 0.68
    r_rough.color_ramp.elements[1].color = (0.36, 0.36, 0.36, 1.0)

    bm = n.new("ShaderNodeBump"); bm.location = (160, -220)
    bm.inputs["Strength"].default_value = 0.32
    bm.inputs["Distance"].default_value = 0.025

    bsdf.inputs["Specular IOR Level"].default_value = 0.72
    bsdf.inputs["Coat Weight"].default_value = 0.82
    bsdf.inputs["Coat Roughness"].default_value = 0.05

    l.new(tc.outputs["Object"], brick.inputs["Vector"])
    l.new(tc.outputs["Object"], n_pud.inputs["Vector"])
    l.new(brick.outputs["Color"], bsdf.inputs["Base Color"])
    l.new(n_pud.outputs["Fac"], r_rough.inputs["Fac"])
    l.new(r_rough.outputs["Color"], bsdf.inputs["Roughness"])
    l.new(brick.outputs["Fac"], bm.inputs["Height"])
    l.new(bm.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def make_ocean_mat():
    """Photorealistic turbulent golden-hour ocean catching dazzling Fresnel sunset glitter!"""
    mat, nt, bsdf, _ = _new_mat("M_Ocean")
    n, l = nt.nodes, nt.links
    tc = n.new("ShaderNodeTexCoord"); tc.location = (-1040, 0)
    mp = n.new("ShaderNodeMapping"); mp.location = (-820, 0); mp.name = "OceanDrift"

    n1 = n.new("ShaderNodeTexNoise"); n1.location = (-560, 160)
    n1.inputs["Scale"].default_value = 0.28
    n1.inputs["Detail"].default_value = 8.0
    n1.inputs["Roughness"].default_value = 0.56

    n2 = n.new("ShaderNodeTexNoise"); n2.location = (-560, -80)
    n2.inputs["Scale"].default_value = 2.4
    n2.inputs["Detail"].default_value = 12.0
    n2.inputs["Roughness"].default_value = 0.62

    add_n = n.new("ShaderNodeMath"); add_n.operation = "MULTIPLY_ADD"; add_n.location = (-260, 40)
    add_n.inputs[1].default_value = 0.42

    bm = n.new("ShaderNodeBump"); bm.location = (80, -80)
    bm.inputs["Strength"].default_value = 0.55
    bm.inputs["Distance"].default_value = 0.14

    bsdf.inputs["Base Color"].default_value = hex_rgba("#061C29")
    bsdf.inputs["Roughness"].default_value = 0.045
    bsdf.inputs["IOR"].default_value = 1.333
    bsdf.inputs["Specular IOR Level"].default_value = 0.90
    bsdf.inputs["Coat Weight"].default_value = 1.0
    bsdf.inputs["Coat Roughness"].default_value = 0.02

    l.new(tc.outputs["Object"], mp.inputs["Vector"])
    l.new(mp.outputs["Vector"], n1.inputs["Vector"])
    l.new(mp.outputs["Vector"], n2.inputs["Vector"])
    l.new(n2.outputs["Fac"], add_n.inputs[0])
    l.new(n1.outputs["Fac"], add_n.inputs[2])
    l.new(add_n.outputs["Value"], bm.inputs["Height"])
    l.new(bm.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def make_billowy_cloud_mat(name, base_hex="#FFE2B8", emit_hex="#FFAE52", emit_str=0.65, scale=0.045, max_alpha=0.72):
    """Silky billowy multi-octave cloud sea / sunset cloud / valley mist shader."""
    mat, nt, bsdf, out = _new_mat(name)
    n, l = nt.nodes, nt.links
    n.remove(bsdf)

    # Combine soft diffuse cloud scattering + warm rim emission with pure Transparent fade
    em = n.new("ShaderNodeEmission"); em.location = (220, 120)
    em.inputs["Color"].default_value = hex_rgba(emit_hex)
    em.inputs["Strength"].default_value = emit_str
    dif = n.new("ShaderNodeBsdfDiffuse"); dif.location = (220, 260)
    dif.inputs["Color"].default_value = hex_rgba(base_hex)
    add_sh = n.new("ShaderNodeAddShader"); add_sh.location = (420, 180)
    transp = n.new("ShaderNodeBsdfTransparent"); transp.location = (420, -60)
    mix_sh = n.new("ShaderNodeMixShader"); mix_sh.location = (620, 60)

    tc = n.new("ShaderNodeTexCoord"); tc.location = (-960, 0)
    ns = n.new("ShaderNodeTexNoise"); ns.location = (-680, 140)
    ns.inputs["Scale"].default_value = scale
    ns.inputs["Detail"].default_value = 10.0
    ns.inputs["Roughness"].default_value = 0.64
    ns.inputs["Distortion"].default_value = 0.45

    rn = n.new("ShaderNodeValToRGB"); rn.location = (-400, 140)
    rn.color_ramp.elements[0].position = 0.36
    rn.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    rn.color_ramp.elements[1].position = 0.78
    rn.color_ramp.elements[1].color = (max_alpha, max_alpha, max_alpha, 1.0)

    # Smooth edge fade on UV bounds so cloud sheet never has hard rectangle edges
    grad = n.new("ShaderNodeTexGradient"); grad.gradient_type = "QUADRATIC_SPHERE"; grad.location = (-440, -140)
    mp_g = n.new("ShaderNodeMapping"); mp_g.location = (-680, -140)
    mp_g.inputs["Location"].default_value = (-1.0, -1.0, 0.0)
    mp_g.inputs["Scale"].default_value = (2.0, 2.0, 1.0)

    mult = n.new("ShaderNodeMath"); mult.operation = "MULTIPLY"; mult.location = (-80, 0)

    l.new(tc.outputs["Object"], ns.inputs["Vector"])
    l.new(ns.outputs["Fac"], rn.inputs["Fac"])
    l.new(tc.outputs["Generated"], mp_g.inputs["Vector"])
    l.new(mp_g.outputs["Vector"], grad.inputs["Vector"])
    l.new(rn.outputs["Color"], mult.inputs[0])
    l.new(grad.outputs["Fac"], mult.inputs[1])
    l.new(dif.outputs["BSDF"], add_sh.inputs[0])
    l.new(em.outputs["Emission"], add_sh.inputs[1])
    l.new(mult.outputs["Value"], mix_sh.inputs["Fac"])
    l.new(transp.outputs["BSDF"], mix_sh.inputs[1])
    l.new(add_sh.outputs["Shader"], mix_sh.inputs[2])
    l.new(mix_sh.outputs["Shader"], out.inputs["Surface"])
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "BLENDED"
    if hasattr(mat, "cycles") and hasattr(mat.cycles, "emission_sampling"):
        mat.cycles.emission_sampling = "NONE"
    return mat


def make_depth_haze_mat(name, color_hex="#FFD69C", strength=1.15, max_alpha=0.42):
    """Smooth vertical atmospheric mist veil placed between distant mountain ranges for true aerial perspective!"""
    mat, nt, bsdf, out = _new_mat(name)
    n, l = nt.nodes, nt.links
    n.remove(bsdf)

    em = n.new("ShaderNodeEmission"); em.location = (260, 100)
    em.inputs["Color"].default_value = hex_rgba(color_hex)
    em.inputs["Strength"].default_value = strength
    tr = n.new("ShaderNodeBsdfTransparent"); tr.location = (260, -80)
    mx = n.new("ShaderNodeMixShader"); mx.location = (540, 0)

    tc = n.new("ShaderNodeTexCoord"); tc.location = (-920, 0)
    sep = n.new("ShaderNodeSeparateXYZ"); sep.location = (-700, 120)

    rz = n.new("ShaderNodeValToRGB"); rz.location = (-420, 180)
    rz.color_ramp.elements[0].position = 0.0
    rz.color_ramp.elements[0].color = (0.18, 0.18, 0.18, 1.0)
    ez = rz.color_ramp.elements.new(0.28)
    ez.color = (1.0, 1.0, 1.0, 1.0)
    rz.color_ramp.elements[-1].position = 0.90
    rz.color_ramp.elements[-1].color = (0.0, 0.0, 0.0, 1.0)

    ns = n.new("ShaderNodeTexNoise"); ns.location = (-440, -120)
    ns.inputs["Scale"].default_value = 3.2
    ns.inputs["Detail"].default_value = 6.0
    rn = n.new("ShaderNodeValToRGB"); rn.location = (-200, -120)
    rn.color_ramp.elements[0].position = 0.25
    rn.color_ramp.elements[0].color = (0.55, 0.55, 0.55, 1.0)
    rn.color_ramp.elements[1].position = 0.80
    rn.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)

    m1 = n.new("ShaderNodeMath"); m1.operation = "MULTIPLY"; m1.location = (20, 80)
    m2 = n.new("ShaderNodeMath"); m2.operation = "MULTIPLY"; m2.location = (200, 220)
    m2.inputs[1].default_value = max_alpha

    l.new(tc.outputs["Generated"], sep.inputs["Vector"])
    l.new(sep.outputs["Z"], rz.inputs["Fac"])
    l.new(tc.outputs["Generated"], ns.inputs["Vector"])
    l.new(ns.outputs["Fac"], rn.inputs["Fac"])
    l.new(rz.outputs["Color"], m1.inputs[0])
    l.new(rn.outputs["Color"], m1.inputs[1])
    l.new(m1.outputs["Value"], m2.inputs[0])
    l.new(m2.outputs["Value"], mx.inputs["Fac"])
    l.new(tr.outputs["BSDF"], mx.inputs[1])
    l.new(em.outputs["Emission"], mx.inputs[2])
    l.new(mx.outputs["Shader"], out.inputs["Surface"])
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "BLENDED"
    if hasattr(mat, "cycles") and hasattr(mat.cycles, "emission_sampling"):
        mat.cycles.emission_sampling = "NONE"
    return mat


def make_volumetric_beam_mat(name, color_hex="#FFD584", strength=2.2, max_alpha=0.18):
    """Buttery-smooth volumetric God-Ray / Lighthouse beam / Tea sunbeam shader (zero hard edges)."""
    mat, nt, bsdf, out = _new_mat(name)
    n, l = nt.nodes, nt.links
    n.remove(bsdf)

    em = n.new("ShaderNodeEmission"); em.location = (220, 100)
    em.inputs["Color"].default_value = hex_rgba(color_hex)
    em.inputs["Strength"].default_value = strength
    tr = n.new("ShaderNodeBsdfTransparent"); tr.location = (220, -80)
    mx = n.new("ShaderNodeMixShader"); mx.location = (500, 0)

    tc = n.new("ShaderNodeTexCoord"); tc.location = (-820, 180)
    sep = n.new("ShaderNodeSeparateXYZ"); sep.location = (-600, 180)
    rz = n.new("ShaderNodeValToRGB"); rz.location = (-340, 180)
    rz.color_ramp.elements[0].position = 0.0
    rz.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ez = rz.color_ramp.elements.new(0.16)
    ez.color = (1.0, 1.0, 1.0, 1.0)
    rz.color_ramp.elements[-1].position = 0.98
    rz.color_ramp.elements[-1].color = (0.0, 0.0, 0.0, 1.0)

    lw = n.new("ShaderNodeLayerWeight"); lw.location = (-600, -100)
    lw.inputs["Blend"].default_value = 0.45
    inv = n.new("ShaderNodeMath"); inv.operation = "SUBTRACT"; inv.location = (-380, -100)
    inv.inputs[0].default_value = 1.0
    pw = n.new("ShaderNodeMath"); pw.operation = "POWER"; pw.location = (-180, -100)
    pw.inputs[1].default_value = 2.6

    m1 = n.new("ShaderNodeMath"); m1.operation = "MULTIPLY"; m1.location = (10, 60)
    m2 = n.new("ShaderNodeMath"); m2.operation = "MULTIPLY"; m2.location = (200, 220)
    m2.inputs[1].default_value = max_alpha

    l.new(tc.outputs["Generated"], sep.inputs["Vector"])
    l.new(sep.outputs["Z"], rz.inputs["Fac"])
    l.new(lw.outputs["Facing"], inv.inputs[1])
    l.new(inv.outputs["Value"], pw.inputs[0])
    l.new(rz.outputs["Color"], m1.inputs[0])
    l.new(pw.outputs["Value"], m1.inputs[1])
    l.new(m1.outputs["Value"], m2.inputs[0])
    l.new(m2.outputs["Value"], mx.inputs["Fac"])
    l.new(tr.outputs["BSDF"], mx.inputs[1])
    l.new(em.outputs["Emission"], mx.inputs[2])
    l.new(mx.outputs["Shader"], out.inputs["Surface"])
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "BLENDED"
    if hasattr(mat, "cycles") and hasattr(mat.cycles, "emission_sampling"):
        mat.cycles.emission_sampling = "NONE"
    return mat


def make_wispy_smoke_mat(name, color_hex="#FFEAD0", strength=0.65, max_alpha=0.22):
    """Organic curling tea steam / village chimney smoke with full 3D soft edge dissolution."""
    mat, nt, bsdf, out = _new_mat(name)
    n, l = nt.nodes, nt.links
    n.remove(bsdf)

    em = n.new("ShaderNodeEmission"); em.location = (240, 100)
    em.inputs["Color"].default_value = hex_rgba(color_hex)
    em.inputs["Strength"].default_value = strength
    tr = n.new("ShaderNodeBsdfTransparent"); tr.location = (240, -80)
    mx = n.new("ShaderNodeMixShader"); mx.location = (520, 0)

    tc = n.new("ShaderNodeTexCoord"); tc.location = (-980, 0)
    sep = n.new("ShaderNodeSeparateXYZ"); sep.location = (-760, 140)

    rz = n.new("ShaderNodeValToRGB"); rz.location = (-480, 260)
    rz.color_ramp.elements[0].position = 0.0
    rz.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ez = rz.color_ramp.elements.new(0.24)
    ez.color = (1.0, 1.0, 1.0, 1.0)
    rz.color_ramp.elements[-1].position = 0.96
    rz.color_ramp.elements[-1].color = (0.0, 0.0, 0.0, 1.0)

    rx = n.new("ShaderNodeValToRGB"); rx.location = (-480, 20)
    rx.color_ramp.elements[0].position = 0.06
    rx.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ex = rx.color_ramp.elements.new(0.50)
    ex.color = (1.0, 1.0, 1.0, 1.0)
    rx.color_ramp.elements[-1].position = 0.94
    rx.color_ramp.elements[-1].color = (0.0, 0.0, 0.0, 1.0)

    ns = n.new("ShaderNodeTexNoise"); ns.location = (-480, -200)
    ns.inputs["Scale"].default_value = 3.8
    ns.inputs["Detail"].default_value = 7.0
    ns.inputs["Distortion"].default_value = 0.8

    m1 = n.new("ShaderNodeMath"); m1.operation = "MULTIPLY"; m1.location = (-180, 140)
    m2 = n.new("ShaderNodeMath"); m2.operation = "MULTIPLY"; m2.location = (0, 60)
    m3 = n.new("ShaderNodeMath"); m3.operation = "MULTIPLY"; m3.location = (180, 220)
    m3.inputs[1].default_value = max_alpha

    l.new(tc.outputs["Generated"], sep.inputs["Vector"])
    l.new(sep.outputs["Z"], rz.inputs["Fac"])
    l.new(sep.outputs["X"], rx.inputs["Fac"])
    l.new(tc.outputs["Object"], ns.inputs["Vector"])
    l.new(rz.outputs["Color"], m1.inputs[0])
    l.new(rx.outputs["Color"], m1.inputs[1])
    l.new(m1.outputs["Value"], m2.inputs[0])
    l.new(ns.outputs["Fac"], m2.inputs[1])
    l.new(m2.outputs["Value"], m3.inputs[0])
    l.new(m3.outputs["Value"], mx.inputs["Fac"])
    l.new(tr.outputs["BSDF"], mx.inputs[1])
    l.new(em.outputs["Emission"], mx.inputs[2])
    l.new(mx.outputs["Shader"], out.inputs["Surface"])
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "BLENDED"
    if hasattr(mat, "cycles") and hasattr(mat.cycles, "emission_sampling"):
        mat.cycles.emission_sampling = "NONE"
    return mat


def make_pbr(
    name, col_a, col_b=None, roughness=0.6, bump_scale=30.0, bump_str=0.08,
    metallic=0.0, coat=0.0, coat_rough=0.08, sss=0.0, specular=0.45,
    emit_hex=None, emit_str=0.0, emit_sample=True,
):
    mat, nt, bsdf, _ = _new_mat(name)
    if not emit_sample and hasattr(mat, "cycles") and hasattr(mat.cycles, "emission_sampling"):
        mat.cycles.emission_sampling = "NONE"
    n, l = nt.nodes, nt.links
    tc = n.new("ShaderNodeTexCoord"); tc.location = (-740, 0)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Coat Weight"].default_value = coat
    bsdf.inputs["Coat Roughness"].default_value = coat_rough
    bsdf.inputs["Specular IOR Level"].default_value = specular
    bsdf.inputs["Subsurface Weight"].default_value = sss
    if sss > 0:
        bsdf.inputs["Subsurface Scale"].default_value = 0.025
        bsdf.inputs["Subsurface Radius"].default_value = (1.0, 0.96, 0.88)
    if emit_hex and emit_str > 0:
        bsdf.inputs["Emission Color"].default_value = hex_rgba(emit_hex)
        bsdf.inputs["Emission Strength"].default_value = emit_str

    if col_b:
        ns = n.new("ShaderNodeTexNoise"); ns.location = (-460, 160)
        ns.inputs["Scale"].default_value = 7.5
        ns.inputs["Detail"].default_value = 10.0
        mx = n.new("ShaderNodeMix"); mx.data_type = "RGBA"; mx.location = (-100, 160)
        mx.inputs["A"].default_value = hex_rgba(col_a)
        mx.inputs["B"].default_value = hex_rgba(col_b)
        l.new(tc.outputs["Object"], ns.inputs["Vector"])
        l.new(ns.outputs["Fac"], mx.inputs["Factor"])
        l.new(mx.outputs["Result"], bsdf.inputs["Base Color"])
    else:
        bsdf.inputs["Base Color"].default_value = hex_rgba(col_a)

    if bump_str > 0:
        nb = n.new("ShaderNodeTexNoise"); nb.location = (-460, -160)
        nb.inputs["Scale"].default_value = bump_scale
        nb.inputs["Detail"].default_value = 10.0
        bm = n.new("ShaderNodeBump"); bm.location = (-80, -160)
        bm.inputs["Strength"].default_value = bump_str
        bm.inputs["Distance"].default_value = 0.025
        l.new(tc.outputs["Object"], nb.inputs["Vector"])
        l.new(nb.outputs["Fac"], bm.inputs["Height"])
        l.new(bm.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def create_master_materials() -> dict:
    m = {}
    m["craggy_mtn"] = make_craggy_mountain_mat()
    m["valley_terrace"] = make_valley_terrace_mat()
    m["terrace_water"] = make_terrace_water_mat()
    m["rammed_earth"] = make_rammed_earth_mat()
    m["minnan_brick"] = make_minnan_brick_mat()
    m["wet_cobble"] = make_wet_cobblestone_mat()
    m["ocean"] = make_ocean_mat()

    # Clouds, mist, volumetric beams & steam
    m["cloud_sunrise"] = make_billowy_cloud_mat("M_CloudSunrise", "#FFE8C4", "#FFB45C", emit_str=0.85, scale=0.032, max_alpha=0.72)
    m["cloud_sunset"] = make_billowy_cloud_mat("M_CloudSunset", "#FFBE88", "#FF6B3D", emit_str=1.35, scale=0.024, max_alpha=0.82)
    m["haze_gold"] = make_depth_haze_mat("M_HazeGold", "#FFD496", strength=1.15, max_alpha=0.46)
    m["haze_mist"] = make_depth_haze_mat("M_HazeMist", "#F4E5CA", strength=0.88, max_alpha=0.50)
    m["mist_valley"] = make_billowy_cloud_mat("M_MistValley", "#F5ECDC", "#FFE3B8", emit_str=0.42, scale=0.065, max_alpha=0.52)
    m["godray"] = make_volumetric_beam_mat("M_GodRay", "#FFD584", strength=2.2, max_alpha=0.16)
    m["beam_lighthouse"] = make_volumetric_beam_mat("M_LHBeam", "#FFE5A8", strength=4.2, max_alpha=0.22)
    m["beam_tea"] = make_volumetric_beam_mat("M_TeaBeam", "#FFD898", strength=1.35, max_alpha=0.10)
    m["tea_steam"] = make_wispy_smoke_mat("M_TeaSteam", "#FFF0D6", strength=0.65, max_alpha=0.20)
    m["village_smoke"] = make_wispy_smoke_mat("M_VillageSmoke", "#FFF0D8", strength=0.55, max_alpha=0.28)

    # Rich Natural & Architectural PBR Shaders
    m["chinese_tile_dark"] = make_pbr("M_ChineseTileDark", "#2A2E33", "#1A1D21", roughness=0.48, bump_scale=48, bump_str=0.18, coat=0.20)
    m["terracotta_tile"] = make_pbr("M_TerracottaTile", "#A63E22", "#742814", roughness=0.54, bump_scale=44, bump_str=0.18, coat=0.14)
    m["white_plaster"] = make_pbr("M_WhitePlaster", "#EAE3D5", "#CFC5B2", roughness=0.78, bump_scale=36, bump_str=0.10)
    m["granite"] = make_pbr("M_Granite", "#BEB4A4", "#8F8678", roughness=0.72, bump_scale=38, bump_str=0.22)
    m["carved_stone"] = make_pbr("M_CarvedStone", "#D1C6B4", "#A49783", roughness=0.70, bump_scale=46, bump_str=0.20)
    m["dark_timber"] = make_pbr("M_DarkTimber", "#2D1A10", "#1B0F09", roughness=0.58, bump_scale=28, bump_str=0.14)
    m["lacquer_red"] = make_pbr("M_LacquerRed", "#7D1A12", "#520E09", roughness=0.26, bump_scale=40, bump_str=0.04, coat=0.65)
    m["banner_cloth"] = make_pbr("M_BannerCloth", "#A6281A", "#7A1B10", roughness=0.85, bump_scale=55, bump_str=0.12)
    m["walnut_wood"] = make_pbr("M_WalnutWood", "#24140D", "#150B07", roughness=0.28, bump_scale=18, bump_str=0.06, coat=0.55, coat_rough=0.14)
    m["wet_slate"] = make_pbr("M_WetSlate", "#161719", "#0D0E10", roughness=0.14, bump_scale=36, bump_str=0.08, coat=0.88, coat_rough=0.04)
    m["bamboo_scoop"] = make_pbr("M_BambooScoop", "#B58D54", "#8E6B3A", roughness=0.42, bump_scale=32, bump_str=0.06, coat=0.35)
    m["foliage_dark"] = make_pbr("M_FoliageDark", "#0F2414", "#09180C", roughness=0.82, bump_scale=42, bump_str=0.28)
    m["foliage_warm"] = make_pbr("M_FoliageWarm", "#1D351A", "#2C441E", roughness=0.78, bump_scale=42, bump_str=0.26)
    m["basalt"] = make_pbr("M_Basalt", "#181B1F", "#0D0F12", roughness=0.40, bump_scale=24, bump_str=0.28, coat=0.45, coat_rough=0.14)
    m["sea_foam"] = make_pbr("M_SeaFoam", "#F4EFE6", "#D4DEE2", roughness=0.82, bump_scale=20, bump_str=0.16, emit_hex="#FFE9CC", emit_str=0.25)
    m["lh_white"] = make_pbr("M_LHWhite", "#EFE7DA", "#D4C8B4", roughness=0.58, bump_scale=34, bump_str=0.10)
    m["lh_red"] = make_pbr("M_LHRed", "#AD2C1A", "#821D10", roughness=0.52, bump_scale=34, bump_str=0.10)
    m["ceramic_basin"] = make_pbr("M_CeramicBasin", "#1E2224", "#121517", roughness=0.22, bump_scale=50, bump_str=0.03, coat=0.75)
    m["wet_pebble"] = make_pbr("M_WetPebble", "#2B2D2E", "#191B1C", roughness=0.15, bump_scale=40, bump_str=0.06, coat=0.85)
    m["narc_leaf"] = make_pbr("M_NarcLeaf", "#244A2B", "#16301B", roughness=0.36, bump_scale=22, bump_str=0.03, sss=0.25, coat=0.25)
    m["narc_petal"] = make_pbr("M_NarcPetal", "#FFFDF8", "#F4ECE0", roughness=0.22, bump_scale=40, bump_str=0.015, sss=0.45, coat=0.22)
    m["narc_gold"] = make_pbr("M_NarcGold", "#EDA31E", "#CE7E0C", roughness=0.28, bump_scale=32, bump_str=0.02, sss=0.35, coat=0.30, emit_hex="#FFB330", emit_str=0.14)
    m["porcelain"] = make_pbr("M_Porcelain", "#FCF9F2", "#F0E8DC", roughness=0.08, bump_scale=90, bump_str=0.006, sss=0.28, coat=0.92, coat_rough=0.03)
    m["gold_rim"] = make_pbr("M_GoldRim", "#DFB562", "#B88C3B", roughness=0.22, bump_scale=70, bump_str=0.015, metallic=0.96)
    m["tea_amber"] = make_pbr("M_TeaAmber", "#C6640E", "#964206", roughness=0.03, bump_str=0.0, coat=1.0, coat_rough=0.015, sss=0.48, emit_hex="#DE7614", emit_str=0.42)
    m["dark_room"] = make_pbr("M_DarkRoom", "#15100D", "#0B0807", roughness=0.90, bump_scale=22, bump_str=0.08)

    # Emissive Optical Highlights (disable Cycles MIS on decorative tiny meshes for 4x speed!)
    m["sun_disc"] = make_pbr("M_SunDisc", "#FFF7DF", None, roughness=0.1, bump_str=0.0, emit_hex="#FFCF70", emit_str=28.0, emit_sample=False)
    m["lantern_crimson"] = make_pbr("M_LanternCrimson", "#E03216", "#AA1C08", roughness=0.42, bump_scale=24, bump_str=0.05, emit_hex="#FF4F1A", emit_str=11.0, emit_sample=False)
    m["lantern_gold"] = make_pbr("M_LanternGold", "#F08C28", "#C86214", roughness=0.42, bump_scale=24, bump_str=0.04, emit_hex="#FFAA38", emit_str=9.5, emit_sample=False)
    m["warm_window"] = make_pbr("M_WarmWindow", "#FFE0A4", None, roughness=0.35, bump_str=0.0, emit_hex="#FFA842", emit_str=3.4, emit_sample=False)
    m["window_sunlit"] = make_pbr("M_WindowSunlit", "#FFF0C8", None, roughness=0.2, bump_str=0.0, emit_hex="#FFD584", emit_str=7.5, emit_sample=False)
    m["beacon_core"] = make_pbr("M_BeaconCore", "#FFF9E4", None, roughness=0.1, bump_str=0.0, emit_hex="#FFE294", emit_str=34.0, emit_sample=False)
    m["dust_mote"] = make_pbr("M_DustMote", "#FFE6B0", None, roughness=0.1, bump_str=0.0, emit_hex="#FFD884", emit_str=9.0, emit_sample=False)

    # Cinema Typography Materials (zero Cycles MIS cost!)
    m["title_ivory"] = make_pbr("M_TitleIvory", "#FFFBF2", None, roughness=0.4, bump_str=0.0, emit_hex="#FFF8EA", emit_str=1.55, emit_sample=False)
    m["title_gold"] = make_pbr("M_TitleGold", "#EFC472", None, roughness=0.28, bump_str=0.0, metallic=0.35, emit_hex="#F4C76E", emit_str=1.45, emit_sample=False)
    m["title_bar"] = make_pbr("M_TitleBar", "#ECC06A", None, roughness=0.3, bump_str=0.0, emit_hex="#F5C66E", emit_str=1.65, emit_sample=False)
    return m
