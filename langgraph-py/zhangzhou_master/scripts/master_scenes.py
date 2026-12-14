"""Build 5 true CCTV-blockbuster Cycles-grade 1920x1080 scenes for Zhangzhou."""
import math
import os
import random
import bpy
import bmesh
from mathutils import Vector, Matrix

from master_materials import hex_rgba


FONT_DIR = "/Users/yang/fe/fe/langgraph-py/zhangzhou_promo/fonts"
FONT_CN_REG = os.path.join(FONT_DIR, "SongtiSCRegular.ttf")
FONT_CN_LIGHT = os.path.join(FONT_DIR, "SongtiSCLight.ttf")
FONT_EN_SERIF = "/System/Library/Fonts/Supplemental/Georgia.ttf"


def load_fonts() -> dict:
    fonts = {}
    for k, p in [("cn_reg", FONT_CN_REG), ("cn_light", FONT_CN_LIGHT), ("en_serif", FONT_EN_SERIF)]:
        if os.path.exists(p):
            fonts[k] = bpy.data.fonts.load(p, check_existing=True)
        else:
            fonts[k] = bpy.data.fonts.load("/System/Library/Fonts/Supplemental/Songti.ttc", check_existing=True)
    return fonts


def get_fcurves(obj):
    if not obj.animation_data or not obj.animation_data.action:
        return []
    act = obj.animation_data.action
    out = []
    if hasattr(act, "layers") and len(act.layers) > 0:
        for layer in act.layers:
            for strip in layer.strips:
                if hasattr(strip, "channelbags"):
                    for cb in strip.channelbags:
                        out.extend(cb.fcurves)
    elif hasattr(act, "fcurves"):
        out.extend(act.fcurves)
    return out


def set_ease(obj, interp="BEZIER"):
    for fc in get_fcurves(obj):
        for kp in fc.keyframe_points:
            kp.interpolation = interp
            if interp == "BEZIER":
                kp.handle_left_type = "AUTO_CLAMPED"
                kp.handle_right_type = "AUTO_CLAMPED"


def assign_mat(obj, mat):
    if obj.data.materials:
        obj.data.materials[0] = mat
    else:
        obj.data.materials.append(mat)


def set_smooth(obj, smooth=True):
    if obj.type == "MESH":
        for p in obj.data.polygons:
            p.use_smooth = smooth


def add_bevel(obj, width=0.02, segments=2):
    mod = obj.modifiers.new("Bevel", "BEVEL")
    mod.width = width
    mod.segments = segments
    mod.limit_method = "ANGLE"
    mod.angle_limit = math.radians(32)
    return mod


def new_mesh_obj(name, bm, col, mat=None, smooth=False, location=(0, 0, 0), cast_shadow=True):
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    col.objects.link(obj)
    obj.location = location
    if mat:
        assign_mat(obj, mat)
    if smooth:
        set_smooth(obj, True)
    obj.visible_shadow = cast_shadow
    return obj


def configure_cycles_metal(scene, samples=36):
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "METAL"
    prefs.get_devices()
    for d in prefs.devices:
        d.use = (d.type == "METAL")
    scene.cycles.device = "GPU"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.035
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 5
    scene.cycles.diffuse_bounces = 2
    scene.cycles.glossy_bounces = 3
    scene.cycles.transmission_bounces = 3
    scene.cycles.transparent_max_bounces = 6
    scene.cycles.sample_clamp_indirect = 6.0


def setup_scene_base(
    name, frame_end=120, engine="CYCLES", samples=32, exposure=0.0,
    bloom_thresh=1.0, bloom_str=0.24, streak_str=0.14, vignette_str=0.22,
):
    sc = bpy.data.scenes.new(name)
    sc.frame_start = 1
    sc.frame_end = frame_end
    sc.render.fps = 24
    # Native 2.35:1 IMAX/Anamorphic Cinema Widescreen (1920x816 — faster AND ultra-cinematic!)
    sc.render.resolution_x = 1920
    sc.render.resolution_y = 816
    sc.render.resolution_percentage = 100

    if engine == "CYCLES":
        configure_cycles_metal(sc, samples=samples)
    else:
        sc.render.engine = "BLENDER_EEVEE"
        sc.eevee.taa_render_samples = samples
        sc.eevee.use_raytracing = True
        sc.eevee.use_shadows = True
        sc.eevee.shadow_ray_count = 2
        sc.eevee.shadow_step_count = 8

    sc.view_settings.view_transform = "AgX"
    try:
        sc.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    sc.view_settings.exposure = exposure
    sc.view_settings.gamma = 1.0

    # Pro Cinema Compositor: Fog Glow + Subtle Anamorphic Streaks + Soft Vignette + 2.25:1 Cinema Bars!
    sc.render.use_compositing = True
    ng = bpy.data.node_groups.new(f"Comp_{name}", "CompositorNodeTree")
    sc.compositing_node_group = ng
    ng.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")

    rl = ng.nodes.new("CompositorNodeRLayers")
    rl.scene = sc
    rl.layer = sc.view_layers[0].name
    rl.location = (-700, 0)

    # 1. Soft Creamy Lens Halation (Fog Glow)
    gl1 = ng.nodes.new("CompositorNodeGlare")
    gl1.location = (-400, 80)
    gl1.inputs["Type"].default_value = "Fog Glow"
    gl1.inputs["Threshold"].default_value = bloom_thresh
    gl1.inputs["Strength"].default_value = bloom_str
    gl1.inputs["Size"].default_value = 0.72
    ng.links.new(rl.outputs["Image"], gl1.inputs["Image"])
    last_out = gl1.outputs["Image"]

    # 2. Subtle Horizontal Anamorphic Streaks on brightest sun/lantern/beacon speculars!
    if streak_str > 0.0:
        gl2 = ng.nodes.new("CompositorNodeGlare")
        gl2.location = (-140, 80)
        gl2.inputs["Type"].default_value = "Streaks"
        gl2.inputs["Streaks"].default_value = 2
        gl2.inputs["Streaks Angle"].default_value = 0.0
        gl2.inputs["Threshold"].default_value = 3.0
        gl2.inputs["Strength"].default_value = streak_str
        gl2.inputs["Fade"].default_value = 0.88
        ng.links.new(last_out, gl2.inputs["Image"])
        last_out = gl2.outputs["Image"]

    # 3. Soft Cinema Vignette
    if vignette_str > 0.0:
        em = ng.nodes.new("CompositorNodeEllipseMask")
        em.location = (-360, -260)
        em.inputs["Position"].default_value = (0.5, 0.5)
        em.inputs["Size"].default_value = (0.86, 0.78)
        bl = ng.nodes.new("CompositorNodeBlur")
        bl.location = (-120, -260)
        bl.inputs["Size"].default_value = (260.0, 260.0)
        ng.links.new(em.outputs["Mask"], bl.inputs["Image"])

        mx_v = ng.nodes.new("ShaderNodeMix")
        mx_v.data_type = "RGBA"
        mx_v.blend_type = "MULTIPLY"
        mx_v.location = (140, 40)
        mx_v.inputs["Factor"].default_value = vignette_str
        ng.links.new(last_out, mx_v.inputs["A"])
        ng.links.new(bl.outputs["Image"], mx_v.inputs["B"])
        last_out = mx_v.outputs["Result"]

    out = ng.nodes.new("NodeGroupOutput")
    out.location = (440, 40)
    ng.links.new(last_out, out.inputs["Image"])
    return sc


def setup_physical_sky(scene, sun_elev_deg=8.0, sun_rot_deg=180.0, strength=0.45, air=1.8, ozone=1.8, sun_intensity=1.0, sun_disc=True):
    world = bpy.data.worlds.new(f"World_{scene.name}")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    n, l = nt.nodes, nt.links
    n.clear()
    out = n.new("ShaderNodeOutputWorld"); out.location = (500, 0)
    bg = n.new("ShaderNodeBackground"); bg.location = (200, 120)
    bg.inputs["Strength"].default_value = strength
    sky = n.new("ShaderNodeTexSky"); sky.location = (-160, 120)
    sky.sky_type = "MULTIPLE_SCATTERING"
    sky.sun_disc = sun_disc
    sky.sun_size = math.radians(2.2)
    sky.sun_intensity = sun_intensity
    sky.sun_elevation = math.radians(sun_elev_deg)
    sky.sun_rotation = math.radians(sun_rot_deg)
    sky.air_density = air
    sky.ozone_density = ozone
    l.new(sky.outputs["Color"], bg.inputs["Color"])
    l.new(bg.outputs["Background"], out.inputs["Surface"])
    return world


def setup_dark_world(scene, color_hex="#080605", strength=0.08):
    world = bpy.data.worlds.new(f"World_{scene.name}")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = hex_rgba(color_hex)
        bg.inputs["Strength"].default_value = strength
    return world


def add_sun_light(col, name, elev_deg, azim_deg, energy=5.0, color=(1.0, 0.78, 0.48), angle_deg=1.8):
    ld = bpy.data.lights.new(name, type="SUN")
    ld.energy = energy
    ld.color = color
    ld.angle = math.radians(angle_deg)
    lo = bpy.data.objects.new(name, ld)
    col.objects.link(lo)
    el, az = math.radians(elev_deg), math.radians(azim_deg)
    src = Vector((math.cos(el) * math.sin(az), math.cos(el) * math.cos(az), math.sin(el)))
    lo.rotation_euler = (-src).to_track_quat("-Z", "Y").to_euler()
    return lo


def add_camera(scene, col, name, lens, loc_s, loc_e, tgt_s, tgt_e, f_end=120, fstop=5.6):
    tgt = bpy.data.objects.new(f"{name}_Tgt", None)
    col.objects.link(tgt)
    tgt.location = tgt_s; tgt.keyframe_insert("location", frame=1)
    tgt.location = tgt_e; tgt.keyframe_insert("location", frame=f_end)
    set_ease(tgt)

    cd = bpy.data.cameras.new(name)
    cd.lens = lens
    cd.sensor_width = 36.0
    cd.clip_start = 0.05
    cd.clip_end = 1200.0
    cd.dof.use_dof = True
    cd.dof.focus_object = tgt
    cd.dof.aperture_fstop = fstop

    cam = bpy.data.objects.new(name, cd)
    col.objects.link(cam)
    cam.location = loc_s; cam.keyframe_insert("location", frame=1)
    cam.location = loc_e; cam.keyframe_insert("location", frame=f_end)
    set_ease(cam)

    tr = cam.constraints.new(type="TRACK_TO")
    tr.target = tgt
    tr.track_axis = "TRACK_NEGATIVE_Z"
    tr.up_axis = "UP_Y"
    scene.camera = cam
    return cam, tgt


def add_text_3d(col, name, body, font, mat, size=0.1, align_x="LEFT", space_char=1.1, loc=(0, 0, 0), rot=(0, 0, 0)):
    cv = bpy.data.curves.new(name, type="FONT")
    cv.body = body
    cv.font = font
    cv.size = size
    cv.extrude = size * 0.02
    cv.align_x = align_x
    cv.align_y = "CENTER"
    cv.space_character = space_char
    obj = bpy.data.objects.new(name, cv)
    col.objects.link(obj)
    obj.location = loc
    obj.rotation_euler = rot
    assign_mat(obj, mat)
    obj.visible_shadow = False
    return obj


def add_cinema_hud(col, cam, fonts, mats, tag, title_cn, sub_en, align_x="LEFT", margin_x=0.88, margin_y=0.68, f_end=120):
    """Crisp editorial typography placed cleanly inside the native 2.35:1 Anamorphic Widescreen frustum."""
    depth = 3.2
    half_w = depth * 18.0 / cam.data.lens
    half_h = half_w * (816.0 / 1920.0)
    u = half_h

    px = -margin_x * half_w if align_x == "LEFT" else (margin_x * half_w if align_x == "RIGHT" else 0.0)
    py = margin_y * half_h

    root = bpy.data.objects.new(f"HUD_{cam.name}", None)
    col.objects.link(root)
    root.parent = cam
    root.location = (px, py - 0.04 * u, -depth)
    root.keyframe_insert("location", frame=1)
    root.location = (px, py, -depth)
    root.keyframe_insert("location", frame=26)
    root.location = (px, py, -depth)
    root.keyframe_insert("location", frame=f_end)
    set_ease(root)

    t1 = add_text_3d(col, f"{cam.name}_Tag", tag, fonts["cn_reg"], mats["title_gold"], size=0.088 * u, align_x=align_x, space_char=1.22, loc=(0, 0.16 * u, 0))
    t2 = add_text_3d(col, f"{cam.name}_CN", title_cn, fonts["cn_reg"], mats["title_ivory"], size=0.168 * u, align_x=align_x, space_char=1.10, loc=(0, 0.0, 0))
    t3 = add_text_3d(col, f"{cam.name}_EN", sub_en, fonts["en_serif"], mats["title_ivory"], size=0.050 * u, align_x=align_x, space_char=1.15, loc=(0, -0.145 * u, 0))
    for t in (t1, t2, t3):
        t.parent = root

    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bw = 0.56 * u
    bx = bw * 0.5 if align_x == "LEFT" else (-bw * 0.5 if align_x == "RIGHT" else 0.0)
    bar = new_mesh_obj(f"{cam.name}_Bar", bm, col, mat=mats["title_bar"], location=(bx, -0.085 * u, 0), cast_shadow=False)
    bar.parent = root
    bar.scale = (0.001, 0.006 * u, 0.001); bar.keyframe_insert("scale", frame=1)
    bar.scale = (bw, 0.006 * u, 0.001); bar.keyframe_insert("scale", frame=28)
    set_ease(bar)
    return root


def create_hollow_cyl_bm(r_out, r_in, h, segs=56, z0=0.0):
    bm = bmesh.new()
    bo, bi, to, ti = [], [], [], []
    for i in range(segs):
        a = 2.0 * math.pi * i / segs
        ca, sa = math.cos(a), math.sin(a)
        bo.append(bm.verts.new((r_out * ca, r_out * sa, z0)))
        bi.append(bm.verts.new((r_in * ca, r_in * sa, z0)))
        to.append(bm.verts.new((r_out * ca, r_out * sa, z0 + h)))
        ti.append(bm.verts.new((r_in * ca, r_in * sa, z0 + h)))
    for i in range(segs):
        ni = (i + 1) % segs
        bm.faces.new((bo[i], bo[ni], to[ni], to[i]))
        bm.faces.new((bi[ni], bi[i], ti[i], ti[ni]))
        bm.faces.new((to[i], to[ni], ti[ni], ti[i]))
        bm.faces.new((bi[i], bi[ni], bo[ni], bo[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def create_lathe_bm(profile_rz, segs=64):
    bm = bmesh.new()
    rings = []
    for r, z in profile_rz:
        if r <= 1e-5:
            rings.append([bm.verts.new((0.0, 0.0, z))])
        else:
            rings.append([bm.verts.new((r * math.cos(2 * math.pi * i / segs), r * math.sin(2 * math.pi * i / segs), z)) for i in range(segs)])
    for k in range(len(rings) - 1):
        r0, r1 = rings[k], rings[k + 1]
        if len(r0) == 1 and len(r1) > 1:
            for i in range(segs):
                bm.faces.new((r0[0], r1[i], r1[(i + 1) % segs]))
        elif len(r0) > 1 and len(r1) == 1:
            for i in range(segs):
                bm.faces.new((r0[i], r1[0], r0[(i + 1) % segs]))
        elif len(r0) > 1 and len(r1) > 1:
            for i in range(segs):
                ni = (i + 1) % segs
                bm.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def ridged_mf(x, y, seed=0.0):
    """True sharp Ridged-Multifractal noise (creates razor-sharp realistic alpine/Fujian peaks, never blobby mounds!)."""
    val = 0.0
    amp = 0.58
    freq = 0.022
    weight = 1.0
    for oct_i in range(5):
        px = x * freq + seed * 3.7 + oct_i * 1.9
        py = y * freq - seed * 2.3 + oct_i * 2.7
        # Rotated multi-wave basis for non-grid-aligned natural geology
        n = 0.55 * math.sin(px + 0.7 * math.cos(py * 1.3)) + 0.45 * math.cos(py * 1.15 - 0.6 * math.sin(px * 0.9))
        sig = 1.0 - abs(n)
        sig = sig * sig * weight
        weight = max(0.25, min(1.0, sig * 1.65))
        val += sig * amp
        freq *= 2.08
        amp *= 0.48
    return val


def make_organic_tree_mesh(name, mat_foliage, seed=1):
    """Fine jagged multi-tiered subtropical mountain forest foliage cluster (natural silhouette, never blobby!)."""
    bm = bmesh.new()
    rng = random.Random(seed)
    # Tightly layered irregular jagged foliage tufts so distant woodlands read as real lush Fujian mountain forests!
    for k in range(11):
        ang = rng.uniform(0, 6.28)
        rad = rng.uniform(0.0, 0.58)
        dz = rng.uniform(0.45, 1.55)
        r = rng.uniform(0.24, 0.46)
        ret = bmesh.ops.create_icosphere(bm, subdivisions=1, radius=r, matrix=Matrix.Translation((rad * math.cos(ang), rad * math.sin(ang), dz)))
        for v in ret["verts"]:
            v.co.x += rng.uniform(-0.08, 0.08)
            v.co.y += rng.uniform(-0.08, 0.08)
            v.co.z += rng.uniform(-0.06, 0.08)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(mat_foliage)
    return mesh


def add_wispy_smoke_plume(col, name, origin, mat, height=4.0, width=0.55, phase=0.0, f_end=120):
    bm = bmesh.new()
    segs = 28
    rings = []
    for k in range(segs + 1):
        t = k / segs
        w = width * (0.45 + 1.15 * math.sin(math.pi * (t ** 0.8)))
        x = width * 0.65 * math.sin(t * math.pi * 2.2 + phase)
        y = width * 0.35 * math.cos(t * math.pi * 1.7 + phase)
        rings.append((bm.verts.new((x - w, y, t * height)), bm.verts.new((x + w, y, t * height))))
    for k in range(segs):
        bm.faces.new((rings[k][0], rings[k][1], rings[k + 1][1], rings[k + 1][0]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    obj = new_mesh_obj(name, bm, col, mat=mat, smooth=True, location=origin, cast_shadow=False)
    obj.location = (origin[0], origin[1], origin[2] - height * 0.08)
    obj.rotation_euler = (0, 0, phase)
    obj.keyframe_insert("location", frame=1); obj.keyframe_insert("rotation_euler", frame=1)
    obj.location = (origin[0], origin[1], origin[2] + height * 0.16)
    obj.rotation_euler = (0, 0, phase + math.radians(40))
    obj.keyframe_insert("location", frame=f_end); obj.keyframe_insert("rotation_euler", frame=f_end)
    set_ease(obj)
    return obj


# =============================================================================
# SCENE 1: EPIC FUJIAN CRAGGY PEAKS, LIQUID-GOLD RIVER, CLOUD SEA & GOD-RAYS
# =============================================================================
def build_scene1_sunrise(mats, fonts, engine="CYCLES", samples=36):
    sc = setup_scene_base("Scene_Act1_Sunrise", frame_end=120, engine=engine, samples=samples, exposure=-0.55, bloom_thresh=0.95, bloom_str=0.30, streak_str=0.16)
    col = sc.collection
    setup_physical_sky(sc, sun_elev_deg=2.2, sun_rot_deg=180.0, strength=0.68, air=2.0, ozone=2.1, sun_intensity=1.2)
    add_sun_light(col, "S1_BlazingSun", elev_deg=4.8, azim_deg=180.0, energy=8.5, color=(1.0, 0.64, 0.28), angle_deg=2.0)

    # 1. Mirror-calm Liquid-Gold Winding Canyon River (九龙江) at Z = 1.6m!
    bm_riv = bmesh.new()
    bmesh.ops.create_grid(bm_riv, x_segments=20, y_segments=60, size=0.5)
    for v in bm_riv.verts:
        v.co.x *= 120.0
        v.co.y = v.co.y * 320.0 + 165.0
        v.co.z = 1.6
    new_mesh_obj("S1_GoldenRiver", bm_riv, col, mat=mats["terrace_water"], smooth=True)

    # 2. Five Dramatic Craggy Ridged-Multifractal Mountain Ranges parting around the winding river canyon!
    def build_craggy_range(name, y_c, w, d, h_sc, canyon_half_w, seed, river_shift=0.0):
        nx, ny = 128, 42
        bm = bmesh.new()
        grid = []
        for iy in range(ny + 1):
            ty = iy / ny
            y = y_c + (ty - 0.5) * d
            env_y = math.sin(math.pi * ty) ** 0.68
            # Meandering river centerline
            riv_x = river_shift + 12.0 * math.sin(y * 0.024)
            row = []
            for ix in range(nx + 1):
                tx = ix / nx
                x = (tx - 0.5) * w
                dist_c = abs(x - riv_x)
                canyon_mask = min(1.0, max(0.0, (dist_c - canyon_half_w * 0.45) / canyon_half_w)) ** 1.15
                rmf = ridged_mf(x, y, seed=seed)
                z = -1.5 + h_sc * env_y * canyon_mask * (0.25 + 1.18 * rmf)
                row.append(bm.verts.new((x, y, z)))
            grid.append(row)
        for iy in range(ny):
            for ix in range(nx):
                bm.faces.new((grid[iy][ix], grid[iy][ix + 1], grid[iy + 1][ix + 1], grid[iy + 1][ix]))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        return new_mesh_obj(name, bm, col, mat=mats["craggy_mtn"], smooth=True)

    build_craggy_range("S1_Range1_Fore", y_c=38.0, w=150.0, d=48.0, h_sc=21.0, canyon_half_w=24.0, seed=1.3)
    build_craggy_range("S1_Range2_Mid1", y_c=95.0, w=230.0, d=62.0, h_sc=27.0, canyon_half_w=26.0, seed=4.7, river_shift=-8.0)
    build_craggy_range("S1_Range3_Mid2", y_c=162.0, w=320.0, d=76.0, h_sc=34.0, canyon_half_w=22.0, seed=8.2, river_shift=10.0)
    build_craggy_range("S1_Range4_Far", y_c=245.0, w=420.0, d=90.0, h_sc=40.0, canyon_half_w=18.0, seed=13.5, river_shift=-4.0)

    # Smooth Golden Atmospheric Depth Mist Veils between EVERY mountain range (true 《只此青绿》 aerial perspective!)
    for idx, (yc, w_h, h_h) in enumerate([(66.0, 220.0, 22.0), (128.0, 320.0, 28.0), (205.0, 420.0, 34.0)]):
        bm_hz = bmesh.new()
        v0 = bm_hz.verts.new((-w_h * 0.5, yc, 0.5))
        v1 = bm_hz.verts.new((w_h * 0.5, yc, 0.5))
        v2 = bm_hz.verts.new((w_h * 0.5, yc, h_h))
        v3 = bm_hz.verts.new((-w_h * 0.5, yc, h_h))
        bm_hz.faces.new((v0, v1, v2, v3))
        new_mesh_obj(f"S1_HazeVeil_{idx}", bm_hz, col, mat=mats["haze_gold"], cast_shadow=False)

    # 3. Blazing Low Sun Core Disc sitting low right on the golden river horizon + Fanning Volumetric God-Rays!
    bm_sd = bmesh.new()
    bmesh.ops.create_uvsphere(bm_sd, u_segments=32, v_segments=16, radius=6.8)
    new_mesh_obj("S1_SunDisc", bm_sd, col, mat=mats["sun_disc"], smooth=True, location=(0.0, 315.0, 14.5), cast_shadow=False)

    for idx, ang_deg in enumerate([-32, -20, -10, 0, 10, 20, 32]):
        bm_gr = bmesh.new()
        bmesh.ops.create_cone(bm_gr, cap_ends=False, segments=24, radius1=4.0, radius2=22.0, depth=180.0, matrix=Matrix.Translation((0, 0, 90.0)))
        gr = new_mesh_obj(f"S1_GodRay_{idx}", bm_gr, col, mat=mats["godray"], smooth=True, location=(0.0, 295.0, 15.5), cast_shadow=False)
        gr.rotation_euler = (math.radians(82 - abs(ang_deg) * 0.12), 0, math.radians(180 + ang_deg))

    # 4. Billowy Layered Golden Cloud-Sea Blankets drifting between every mountain range!
    for idx, (yc, zc, sx, sy) in enumerate([(62, 6.2, 160, 48), (124, 9.2, 220, 62), (195, 12.2, 300, 76)]):
        bm_c = bmesh.new()
        bmesh.ops.create_grid(bm_c, x_segments=28, y_segments=14, size=0.5)
        for v in bm_c.verts:
            v.co.x *= sx; v.co.y *= sy
            v.co.z = 2.2 * math.sin(v.co.x * 0.055 + idx) * math.cos(v.co.y * 0.06)
        cl = new_mesh_obj(f"S1_CloudSea_{idx}", bm_c, col, mat=mats["cloud_sunrise"], smooth=True, location=(-4.0 * (idx + 1), yc, zc), cast_shadow=False)
        cl.keyframe_insert("location", frame=1)
        cl.location = (4.0 * (idx + 1), yc, zc)
        cl.keyframe_insert("location", frame=120)
        set_ease(cl)

    # Majestic Drone Push-In Gliding High over the Winding River Canyon & Cloud Sea!
    cam, _ = add_camera(
        sc, col, "Cam_S1", lens=30.0,
        loc_s=(0.0, -8.0, 20.5),
        loc_e=(0.0, 14.0, 18.0),
        tgt_s=(0.0, 150.0, 18.5),
        tgt_e=(0.0, 175.0, 19.0),
        f_end=120, fstop=8.0,
    )

    # Monumental Centered CCTV Opening Title floating cleanly in the OPEN GOLDEN SKY well above the sun!
    depth = 4.0
    u = (depth * 18.0 / cam.data.lens) * (816.0 / 1920.0)
    t_root = bpy.data.objects.new("S1_TitleRoot", None)
    col.objects.link(t_root)
    t_root.parent = cam
    t_root.location = (0, 0.44 * u, -depth); t_root.keyframe_insert("location", frame=1)
    t_root.location = (0, 0.50 * u, -depth); t_root.keyframe_insert("location", frame=45)
    t_root.location = (0, 0.50 * u, -depth); t_root.keyframe_insert("location", frame=120)
    set_ease(t_root)

    for nm, body, fnt, mt, sz, sp, py in [
        ("S1_Eyebrow", "中 国  ·  福 建", fonts["cn_light"], mats["title_gold"], 0.078 * u, 1.42, 0.28 * u),
        ("S1_Main", "漳   州", fonts["cn_reg"], mats["title_ivory"], 0.36 * u, 1.18, 0.03 * u),
        ("S1_Sub", "山 海 交 响  ·  千 年 闽 南", fonts["cn_light"], mats["title_ivory"], 0.102 * u, 1.24, -0.24 * u),
        ("S1_EN", "ZHANGZHOU  ·  WHERE MOUNTAINS MEET THE SEA", fonts["en_serif"], mats["title_gold"], 0.048 * u, 1.16, -0.37 * u),
    ]:
        add_text_3d(col, nm, body, fnt, mt, size=sz, align_x="CENTER", space_char=sp, loc=(0, py, 0)).parent = t_root

    bm_b = bmesh.new()
    bmesh.ops.create_cube(bm_b, size=1.0)
    bar = new_mesh_obj("S1_Bar", bm_b, col, mat=mats["title_bar"], location=(0, -0.135 * u, 0), cast_shadow=False)
    bar.parent = t_root
    bar.scale = (0.001, 0.006 * u, 0.001); bar.keyframe_insert("scale", frame=10)
    bar.scale = (1.05 * u, 0.006 * u, 0.001); bar.keyframe_insert("scale", frame=48)
    set_ease(bar)
    return sc


# =============================================================================
# SCENE 2: TIANLUOKENG TULOU — MIRROR-WATER RICE TERRACES & MORNING MIST
# =============================================================================
def _valley_z(x, y):
    """Authentic continuous stepped terraced Fujian mountain valley cradling Tianluokeng."""
    r = math.hypot(x * 0.85, (y - 2.0))
    slope = 0.11 * y + 0.0022 * (x * x)
    undul = 2.4 * ridged_mf(x * 1.1, y * 1.1, seed=2.2) * min(1.0, max(0.0, (r - 9.0) / 16.0))
    z = slope + undul
    # Smoothly carve authentic stepped mountain tea terraces right into the continuous hillside!
    if r > 8.5:
        step = 1.05
        q = z / step
        frac = q - math.floor(q)
        terraced = (math.floor(q) + (0.5 - 0.5 * math.cos(math.pi * min(1.0, frac * 2.6)))) * step
        blend_t = min(1.0, (r - 8.5) / 5.0)
        z = z * (1.0 - 0.65 * blend_t) + terraced * (0.65 * blend_t)
    # Gentle flat village pad for the 5 Tulou
    if r < 10.0:
        blend = max(0.0, min(1.0, (r - 6.8) / 3.2))
        plat = 0.05 * y
        z = plat * (1.0 - blend) + z * blend
    return z


def _build_master_round_tulou(col, name, radius, height, mats, oval=(1.0, 1.0), segs=56):
    root = bpy.data.objects.new(name, None)
    col.objects.link(root)
    wt = radius * 0.25
    r_in = radius - wt

    # 1. Granite stone foundation + weathered stratified Rammed Earth wall
    new_mesh_obj(f"{name}_Base", create_hollow_cyl_bm(radius + 0.16, r_in - 0.04, 2.4, segs, z0=-1.7), col, mat=mats["granite"], smooth=True).parent = root
    new_mesh_obj(f"{name}_Wall", create_hollow_cyl_bm(radius, r_in, height, segs, z0=0.7), col, mat=mats["rammed_earth"], smooth=True).parent = root

    # 2. Inner courtyard granite pavers + 2 dark timber corridor balconies + warm central ancestral pavilion
    bm_fl = bmesh.new()
    bmesh.ops.create_cone(bm_fl, cap_ends=True, cap_tris=False, segments=segs, radius1=r_in + 0.05, radius2=r_in + 0.05, depth=0.5)
    new_mesh_obj(f"{name}_Floor", bm_fl, col, mat=mats["granite"], smooth=True, location=(0, 0, 0.35)).parent = root

    for fr in (0.34, 0.66):
        new_mesh_obj(f"{name}_Bal_{fr:.2f}", create_hollow_cyl_bm(r_in + 0.02, r_in - 0.24, 0.14, segs, z0=0.7 + height * fr), col, mat=mats["dark_timber"], smooth=True).parent = root

    hr = r_in * 0.44
    bm_h = bmesh.new()
    bmesh.ops.create_cone(bm_h, cap_ends=True, cap_tris=False, segments=20, radius1=hr, radius2=hr, depth=height * 0.38)
    new_mesh_obj(f"{name}_Hall", bm_h, col, mat=mats["rammed_earth"], smooth=True, location=(0, 0, 0.7 + height * 0.19)).parent = root
    bm_hr = bmesh.new()
    bmesh.ops.create_cone(bm_hr, cap_ends=True, cap_tris=False, segments=20, radius1=hr * 1.35, radius2=0.06, depth=0.58)
    new_mesh_obj(f"{name}_HRoof", bm_hr, col, mat=mats["chinese_tile_dark"], smooth=True, location=(0, 0, 0.7 + height * 0.38 + 0.28)).parent = root

    # 3. Carved Stone Main Gate facing front (-Y) + pair of tiny glowing crimson village lanterns!
    bm_gt = bmesh.new()
    bmesh.ops.create_cube(bm_gt, size=1.0, matrix=Matrix.Translation((0, -radius - 0.04, 1.25)) @ Matrix.Diagonal((0.76, 0.22, 1.10, 1.0)))
    new_mesh_obj(f"{name}_Gate", bm_gt, col, mat=mats["carved_stone"]).parent = root
    bm_gd = bmesh.new()
    bmesh.ops.create_cube(bm_gd, size=1.0, matrix=Matrix.Translation((0, -radius - 0.08, 1.18)) @ Matrix.Diagonal((0.46, 0.18, 0.90, 1.0)))
    new_mesh_obj(f"{name}_GateGlow", bm_gd, col, mat=mats["warm_window"]).parent = root
    for lx in (-0.42, 0.42):
        bm_ll = bmesh.new()
        bmesh.ops.create_uvsphere(bm_ll, u_segments=12, v_segments=8, radius=0.09, matrix=Matrix.Translation((lx, -radius - 0.22, 1.62)))
        new_mesh_obj(f"{name}_GateLant_{lx:.2f}", bm_ll, col, mat=mats["lantern_crimson"], smooth=True).parent = root

    # 4. Exterior upper-story timber windows + warm morning interior lights
    num_w = max(22, int(radius * 10))
    bm_wf, bm_wg = bmesh.new(), bmesh.new()
    rng = random.Random(hash(name) & 0xFFFF)
    for row_f in (0.55, 0.78):
        wz = 0.7 + height * row_f
        for i in range(num_w):
            a = 2.0 * math.pi * i / num_w
            cx, cy = (radius + 0.015) * math.cos(a), (radius + 0.015) * math.sin(a)
            bmesh.ops.create_cube(bm_wf, size=1.0, matrix=Matrix.Translation((cx, cy, wz)) @ Matrix.Rotation(a, 4, "Z") @ Matrix.Diagonal((0.08, 0.16, 0.20, 1.0)))
            if rng.random() < 0.42:
                bmesh.ops.create_cube(bm_wg, size=1.0, matrix=Matrix.Translation(((radius + 0.03) * math.cos(a), (radius + 0.03) * math.sin(a), wz)) @ Matrix.Rotation(a, 4, "Z") @ Matrix.Diagonal((0.05, 0.11, 0.14, 1.0)))
    new_mesh_obj(f"{name}_WF", bm_wf, col, mat=mats["dark_timber"]).parent = root
    new_mesh_obj(f"{name}_WG", bm_wg, col, mat=mats["warm_window"]).parent = root

    # 5. Exposed dark timber eaves rafters (檐椽) + Double-layered authentic grey-black Chinese tiled roof + white ridge ring!
    ze = 0.7 + height - 0.04
    zr = ze + 0.74
    ro, ri, rm = radius + 0.62, r_in - 0.36, (radius + r_in) * 0.5 + 0.04
    bm_rf = bmesh.new()
    specs = [(ro, ze - 0.10), (ro, ze), (rm, zr), (ri, ze), (ri, ze - 0.10), (rm, zr - 0.14)]
    rings = [[bm_rf.verts.new((rr * math.cos(2 * math.pi * i / segs), rr * math.sin(2 * math.pi * i / segs), zz)) for i in range(segs)] for rr, zz in specs]
    for k in range(len(rings)):
        r0, r1 = rings[k], rings[(k + 1) % len(rings)]
        for i in range(segs):
            ni = (i + 1) % segs
            bm_rf.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
    bmesh.ops.recalc_face_normals(bm_rf, faces=bm_rf.faces)
    new_mesh_obj(f"{name}_Roof", bm_rf, col, mat=mats["chinese_tile_dark"], smooth=True).parent = root

    # Subtle authentic white-plaster crown ridge ring + fine dark tile ribs + exposed wooden rafter tails!
    new_mesh_obj(f"{name}_CrownRidge", create_hollow_cyl_bm(rm + 0.07, rm - 0.07, 0.12, segs, z0=zr - 0.03), col, mat=mats["white_plaster"], smooth=True).parent = root

    bm_ribs, bm_raf = bmesh.new(), bmesh.new()
    for i in range(56):
        a = 2.0 * math.pi * i / 56
        p0 = Vector((rm * math.cos(a), rm * math.sin(a), zr + 0.015))
        p1 = Vector((ro * math.cos(a), ro * math.sin(a), ze + 0.015))
        vec = p1 - p0
        rot = vec.to_track_quat("X", "Z").to_matrix().to_4x4()
        bmesh.ops.create_cube(bm_ribs, size=1.0, matrix=Matrix.Translation((p0 + p1) * 0.5) @ rot @ Matrix.Diagonal((vec.length, 0.032, 0.028, 1.0)))
        # Exposed timber rafter under eave
        pr = Vector(((radius + 0.30) * math.cos(a), (radius + 0.30) * math.sin(a), ze - 0.09))
        bmesh.ops.create_cube(bm_raf, size=1.0, matrix=Matrix.Translation(pr) @ Matrix.Rotation(a, 4, "Z") @ Matrix.Diagonal((0.55, 0.045, 0.045, 1.0)))
    new_mesh_obj(f"{name}_TileRibs", bm_ribs, col, mat=mats["chinese_tile_dark"]).parent = root
    new_mesh_obj(f"{name}_Rafters", bm_raf, col, mat=mats["dark_timber"]).parent = root

    # Warm courtyard ambient point light
    pl = bpy.data.lights.new(f"{name}_WarmC", type="POINT")
    pl.energy = 1600; pl.color = (1.0, 0.68, 0.32); pl.shadow_soft_size = 1.0
    plo = bpy.data.objects.new(f"{name}_WarmC", pl)
    col.objects.link(plo); plo.location = (0, 0, height * 0.58); plo.parent = root

    root.scale = (oval[0], oval[1], 1.0)
    return root


def _build_master_square_tulou(col, name, hs, height, mats):
    root = bpy.data.objects.new(name, None)
    col.objects.link(root)
    hi = hs * 0.72

    def sq_ring(ho, hi_, z0, h):
        bm = bmesh.new()
        co = [(-ho, -ho), (ho, -ho), (ho, ho), (-ho, ho)]
        ci = [(-hi_, -hi_), (hi_, -hi_), (hi_, hi_), (-hi_, hi_)]
        bo = [bm.verts.new((x, y, z0)) for x, y in co]
        bi = [bm.verts.new((x, y, z0)) for x, y in ci]
        to = [bm.verts.new((x, y, z0 + h)) for x, y in co]
        ti = [bm.verts.new((x, y, z0 + h)) for x, y in ci]
        for i in range(4):
            ni = (i + 1) % 4
            bm.faces.new((bo[i], bo[ni], to[ni], to[i]))
            bm.faces.new((bi[ni], bi[i], ti[i], ti[ni]))
            bm.faces.new((to[i], to[ni], ti[ni], ti[i]))
            bm.faces.new((bi[i], bi[ni], bo[ni], bo[i]))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        return bm

    new_mesh_obj(f"{name}_Base", sq_ring(hs + 0.16, hi - 0.05, -1.7, 2.4), col, mat=mats["granite"]).parent = root
    w = new_mesh_obj(f"{name}_Wall", sq_ring(hs, hi, 0.7, height), col, mat=mats["rammed_earth"])
    add_bevel(w, 0.05, 2); w.parent = root

    # Stone main gate + warm doorway + pair of tiny red lanterns
    bm_gt = bmesh.new()
    bmesh.ops.create_cube(bm_gt, size=1.0, matrix=Matrix.Translation((0, -hs - 0.04, 1.25)) @ Matrix.Diagonal((0.82, 0.22, 1.15, 1.0)))
    new_mesh_obj(f"{name}_Gate", bm_gt, col, mat=mats["carved_stone"]).parent = root
    bm_gd = bmesh.new()
    bmesh.ops.create_cube(bm_gd, size=1.0, matrix=Matrix.Translation((0, -hs - 0.08, 1.20)) @ Matrix.Diagonal((0.48, 0.18, 0.92, 1.0)))
    new_mesh_obj(f"{name}_GD", bm_gd, col, mat=mats["warm_window"]).parent = root

    bm_wf, bm_wg = bmesh.new(), bmesh.new()
    rng = random.Random(202)
    for row_f in (0.52, 0.76):
        wz = 0.7 + height * row_f
        for side in range(4):
            ang = side * math.pi * 0.5
            for k in range(-3, 4):
                off = k * (hs * 0.24)
                lm = Matrix.Rotation(ang, 4, "Z") @ Matrix.Translation((hs + 0.015, off, wz))
                bmesh.ops.create_cube(bm_wf, size=1.0, matrix=lm @ Matrix.Diagonal((0.08, 0.16, 0.20, 1.0)))
                if rng.random() < 0.45:
                    lg = Matrix.Rotation(ang, 4, "Z") @ Matrix.Translation((hs + 0.03, off, wz))
                    bmesh.ops.create_cube(bm_wg, size=1.0, matrix=lg @ Matrix.Diagonal((0.05, 0.11, 0.14, 1.0)))
    new_mesh_obj(f"{name}_WF", bm_wf, col, mat=mats["dark_timber"]).parent = root
    new_mesh_obj(f"{name}_WG", bm_wg, col, mat=mats["warm_window"]).parent = root

    ze = 0.7 + height - 0.04
    zr = ze + 0.84
    ho, hi_r, hm = hs + 0.58, hi - 0.30, (hs + hi) * 0.5 + 0.04
    bm_rf = bmesh.new()
    specs = [(ho, ze - 0.10), (ho, ze), (hm, zr), (hi_r, ze), (hi_r, ze - 0.10), (hm, zr - 0.14)]
    rings = [[bm_rf.verts.new((sx * s, sy * s, z)) for sx, sy in [(-1, -1), (1, -1), (1, 1), (-1, 1)]] for s, z in specs]
    for k in range(len(rings)):
        r0, r1 = rings[k], rings[(k + 1) % len(rings)]
        for i in range(4):
            ni = (i + 1) % 4
            bm_rf.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
    bmesh.ops.recalc_face_normals(bm_rf, faces=bm_rf.faces)
    rf = new_mesh_obj(f"{name}_Roof", bm_rf, col, mat=mats["chinese_tile_dark"])
    add_bevel(rf, 0.04, 2); rf.parent = root

    # White plaster hip ridge lines
    new_mesh_obj(f"{name}_WhiteRidge", sq_ring(hm + 0.06, hm - 0.06, zr - 0.03, 0.11), col, mat=mats["white_plaster"]).parent = root

    pl = bpy.data.lights.new(f"{name}_WarmC", type="POINT")
    pl.energy = 1800; pl.color = (1.0, 0.68, 0.32)
    plo = bpy.data.objects.new(f"{name}_WarmC", pl)
    col.objects.link(plo); plo.location = (0, 0, height * 0.55); plo.parent = root
    return root


def build_scene2_tulou_valley(mats, fonts, engine="CYCLES", samples=36):
    sc = setup_scene_base("Scene_Act2_Tulou", frame_end=120, engine=engine, samples=samples, exposure=-0.55, bloom_thresh=1.0, bloom_str=0.26, streak_str=0.10)
    col = sc.collection
    # Blazing Low Golden Sunrise Skimming across the Terraced Water Mirrors & Tulou Roofs!
    setup_physical_sky(sc, sun_elev_deg=7.5, sun_rot_deg=142.0, strength=0.62, air=1.8, ozone=1.6, sun_intensity=1.1)
    add_sun_light(col, "S2_MorningSun", elev_deg=9.5, azim_deg=142.0, energy=7.2, color=(1.0, 0.76, 0.44), angle_deg=1.6)

    # 1. High-Res Continuous Stepped Terraced Valley Terrain (140x140 for crisp sculpted terrace contours!)
    nx, ny = 140, 140
    bm_t = bmesh.new()
    grid = []
    for iy in range(ny + 1):
        y = -52.0 + 132.0 * (iy / ny)
        row = []
        for ix in range(nx + 1):
            x = -80.0 + 160.0 * (ix / nx)
            row.append(bm_t.verts.new((x, y, _valley_z(x, y))))
        grid.append(row)
    for iy in range(ny):
        for ix in range(nx):
            bm_t.faces.new((grid[iy][ix], grid[iy][ix + 1], grid[iy + 1][ix + 1], grid[iy + 1][ix]))
    bmesh.ops.recalc_face_normals(bm_t, faces=bm_t.faces)
    new_mesh_obj("S2_ValleyTerrain", bm_t, col, mat=mats["valley_terrace"], smooth=True)

    # 2. Serene Reflective Village Mountain Creek / Mirror Pond nestled cleanly at the lower terrace valley floor!
    bm_pond = bmesh.new()
    bmesh.ops.create_grid(bm_pond, x_segments=16, y_segments=16, size=0.5)
    for v in bm_pond.verts:
        v.co.x *= 90.0; v.co.y = v.co.y * 28.0 - 22.0; v.co.z = -1.75
    new_mesh_obj("S2_ValleyWater", bm_pond, col, mat=mats["terrace_water"], smooth=True)

    # 3. Hyper-Detailed Tianluokeng "Four Dishes & One Soup" Tulou Complex
    tulou_specs = [
        ("sq", "S2_Buyun", (0.0, 1.2), 1.95, 2.95, (1.0, 1.0)),
        ("rd", "S2_Zhenchang", (-5.0, 4.3), 2.28, 2.75, (1.0, 1.0)),
        ("rd", "S2_Ruiyun", (5.1, 4.0), 2.24, 2.70, (1.0, 1.0)),
        ("rd", "S2_Hechang", (4.5, -3.2), 2.34, 2.82, (1.0, 1.0)),
        ("rd", "S2_Wenchang", (-4.8, -3.0), 2.18, 2.65, (1.24, 0.86)),
    ]
    for kind, nm, (tx, ty), rad, h, ov in tulou_specs:
        gz = _valley_z(tx, ty)
        t = _build_master_square_tulou(col, nm, rad, h, mats) if kind == "sq" else _build_master_round_tulou(col, nm, rad, h, mats, oval=ov)
        t.location = (tx, ty, gz - 0.15)

    # Delicate Golden Morning Village Cooking Smoke (袅袅炊烟!) curling up into the golden sunrise mist!
    add_wispy_smoke_plume(col, "S2_Smoke1", (-2.2, 2.5, 4.0), mats["village_smoke"], height=7.5, width=1.15, phase=0.2)
    add_wispy_smoke_plume(col, "S2_Smoke2", (3.6, 1.8, 3.8), mats["village_smoke"], height=6.8, width=0.95, phase=2.1)

    # 4. Towering Layered Craggy Fujian Mountain Silhouette Ranges + Silky Golden Sunrise Mist Veils!
    for idx, (yc, h_s, sd) in enumerate([(88.0, 28.0, 3.8), (155.0, 42.0, 7.6), (235.0, 56.0, 12.1)]):
        bm_bg = bmesh.new()
        gx, gy = 110, 32
        g_bg = []
        for iy in range(gy + 1):
            ty_ = iy / gy
            y_ = yc + (ty_ - 0.5) * 68.0
            ey = math.sin(math.pi * ty_) ** 0.7
            row = []
            for ix in range(gx + 1):
                x_ = -200.0 + 400.0 * (ix / gx)
                z_ = 4.0 + h_s * ey * (0.28 + 1.15 * ridged_mf(x_, y_, seed=sd))
                row.append(bm_bg.verts.new((x_, y_, z_)))
            g_bg.append(row)
        for iy in range(gy):
            for ix in range(gx):
                bm_bg.faces.new((g_bg[iy][ix], g_bg[iy][ix + 1], g_bg[iy + 1][ix + 1], g_bg[iy + 1][ix]))
        bmesh.ops.recalc_face_normals(bm_bg, faces=bm_bg.faces)
        new_mesh_obj(f"S2_FarMtn_{idx}", bm_bg, col, mat=mats["craggy_mtn"], smooth=True)

    # Smooth Golden Atmospheric Morning Mist Veils creating breathtaking 《只此青绿》 layered mountain depth!
    for idx, (yc, w_h, h_h) in enumerate([(34.0, 180.0, 22.0), (112.0, 280.0, 34.0), (188.0, 360.0, 44.0)]):
        bm_hz = bmesh.new()
        bm_hz.faces.new((
            bm_hz.verts.new((-w_h * 0.5, yc, 1.5)), bm_hz.verts.new((w_h * 0.5, yc, 1.5)),
            bm_hz.verts.new((w_h * 0.5, yc, h_h)), bm_hz.verts.new((-w_h * 0.5, yc, h_h)),
        ))
        new_mesh_obj(f"S2_HazeVeil_{idx}", bm_hz, col, mat=mats["haze_gold"], cast_shadow=False)

    # Iconic Low-Horizon 《航拍中国》 Drone Reveal: Tulou anchored in foreground terraces + towering misty Fujian peaks & golden sky!
    cam, _ = add_camera(
        sc, col, "Cam_S2", lens=28.0,
        loc_s=(-13.5, -24.5, 7.6),
        loc_e=(8.5, -22.5, 6.8),
        tgt_s=(0.0, 12.0, 6.8),
        tgt_e=(0.5, 14.0, 7.0),
        f_end=120, fstop=8.0,
    )
    add_cinema_hud(
        col, cam, fonts, mats,
        tag="01 · 南靖土楼",
        title_cn="夯土成圆，云雾山谷映晨曦",
        sub_en="TIANLUOKENG TULOU  ·  UNESCO WORLD HERITAGE",
        align_x="LEFT", margin_x=0.88, margin_y=0.68, f_end=120,
    )
    return sc


# =============================================================================
# SCENE 3: ZHANGZHOU ANCIENT CITY — ORNATE ARCHWAY, OVERHEAD LANTERN SEA & RAIN
# =============================================================================
def _build_master_swallowtail_roof(col, name, span_x, depth_y, z_base, mats, origin, rot_z=0.0, with_tiles=True):
    root = bpy.data.objects.new(name, None)
    col.objects.link(root)
    root.location = (origin[0], origin[1], z_base)
    root.rotation_euler = (0, 0, rot_z)

    nx, ny = 28, 12
    bm = bmesh.new()
    hx, hy, rh = span_x * 0.5, depth_y * 0.5, 1.48

    def rz(u, v):
        return rh * ((1.0 - abs(v)) ** 1.32) + 0.36 * (u ** 2) * (1.0 - 0.5 * abs(v)) + 0.16 * (u ** 2) * (abs(v) ** 1.6)

    tg, bg = [], []
    for ix in range(nx + 1):
        u = -1.0 + 2.0 * (ix / nx)
        rt, rb = [], []
        for iy in range(ny + 1):
            v = -1.0 + 2.0 * (iy / ny)
            z = rz(u, v)
            rt.append(bm.verts.new((u * hx, v * hy, z)))
            rb.append(bm.verts.new((u * hx, v * hy, z - 0.12)))
        tg.append(rt); bg.append(rb)
    for ix in range(nx):
        for iy in range(ny):
            bm.faces.new((tg[ix][iy], tg[ix + 1][iy], tg[ix + 1][iy + 1], tg[ix][iy + 1]))
            bm.faces.new((bg[ix][iy], bg[ix][iy + 1], bg[ix + 1][iy + 1], bg[ix + 1][iy]))
    for ix in range(nx):
        bm.faces.new((tg[ix][0], bg[ix][0], bg[ix + 1][0], tg[ix + 1][0]))
        bm.faces.new((tg[ix][ny], tg[ix + 1][ny], bg[ix + 1][ny], bg[ix][ny]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    new_mesh_obj(f"{name}_Shell", bm, col, mat=mats["terracotta_tile"], smooth=True).parent = root

    # Ribbed terracotta barrel tile rows (筒瓦) for crisp architectural shadow relief!
    if with_tiles:
        bm_tl = bmesh.new()
        n_cols = max(12, int(span_x * 4.5))
        for ic in range(n_cols + 1):
            u = -0.95 + 1.90 * (ic / n_cols)
            x = u * hx
            for sy in (-1.0, 1.0):
                p0 = Vector((x, sy * 0.06 * hy, rz(u, sy * 0.06) + 0.03))
                p1 = Vector((x, sy * hy, rz(u, sy) + 0.03))
                vec = p1 - p0
                rot = vec.to_track_quat("Z", "X").to_matrix().to_4x4()
                bmesh.ops.create_cone(bm_tl, cap_ends=True, cap_tris=False, segments=6, radius1=0.032, radius2=0.032, depth=vec.length, matrix=Matrix.Translation((p0 + p1) * 0.5) @ rot)
        new_mesh_obj(f"{name}_Tiles", bm_tl, col, mat=mats["terracotta_tile"], smooth=True).parent = root

    # Sweeping Bifurcated Swallowtail Ridge (燕尾脊)
    bm_r = bmesh.new()
    segs = 36
    rings = []
    for i in range(segs + 1):
        t = -1.0 + 2.0 * (i / segs)
        x = t * hx * 1.24
        if abs(t) <= 0.80:
            z = rz(t / 0.80, 0.0) + 0.14
            rw, rht = 0.10, 0.15
        else:
            ex = (abs(t) - 0.80) / 0.20
            z = rz(1.0, 0.0) + 0.14 + 0.65 * (ex ** 1.65)
            rw, rht = 0.10 * (1.0 - 0.65 * ex), 0.15 * (1.0 - 0.60 * ex)
        rings.append([
            bm_r.verts.new((x, -rw, z - rht * 0.6)), bm_r.verts.new((x, rw, z - rht * 0.6)),
            bm_r.verts.new((x, rw * 0.65, z + rht)), bm_r.verts.new((x, -rw * 0.65, z + rht)),
        ])
    for k in range(len(rings) - 1):
        r0, r1 = rings[k], rings[k + 1]
        for j in range(4):
            nj = (j + 1) % 4
            bm_r.faces.new((r0[j], r1[j], r1[nj], r0[nj]))
    for end_s in (-1.0, 1.0):
        bx = end_s * hx * 1.14
        bz = rz(1.0, 0.0) + 0.36
        for fk in (-1.0, 1.0):
            fr = []
            for k in range(8):
                ft = k / 7.0
                fx = bx + end_s * (0.58 * ft)
                fy = fk * (0.04 + 0.26 * (ft ** 1.3))
                fz = bz + 0.68 * (ft ** 1.5)
                rw, rht = 0.05 * (1.0 - 0.72 * ft), 0.065 * (1.0 - 0.70 * ft)
                fr.append([
                    bm_r.verts.new((fx, fy - rw, fz - rht)), bm_r.verts.new((fx, fy + rw, fz - rht)),
                    bm_r.verts.new((fx, fy + rw * 0.6, fz + rht)), bm_r.verts.new((fx, fy - rw * 0.6, fz + rht)),
                ])
            for k in range(len(fr) - 1):
                r0, r1 = fr[k], fr[k + 1]
                for j in range(4):
                    nj = (j + 1) % 4
                    bm_r.faces.new((r0[j], r1[j], r1[nj], r0[nj]))
    bmesh.ops.recalc_face_normals(bm_r, faces=bm_r.faces)
    new_mesh_obj(f"{name}_Ridge", bm_r, col, mat=mats["carved_stone"], smooth=True).parent = root
    return root


def _build_ornate_archway(col, origin, mats, fonts):
    """Ornate Monumental Zhangzhou Stone Archway (尚书探花 · 漳州石牌坊) with Dougong brackets, drum stones & ribbed eaves!"""
    root = bpy.data.objects.new("S3_OrnateArchway", None)
    col.objects.link(root)
    root.location = origin

    pillar_xs = [-3.4, -1.32, 1.32, 3.4]
    for idx, px in enumerate(pillar_xs):
        h = 5.65 if abs(px) < 2.0 else 4.65
        bm_p = bmesh.new()
        # Stepped carved granite plinth + octagonal/beveled column shaft + sculpted drum-stone buttresses (抱鼓石)
        bmesh.ops.create_cube(bm_p, size=1.0, matrix=Matrix.Translation((0, 0, 0.22)) @ Matrix.Diagonal((0.78, 1.15, 0.44, 1.0)))
        bmesh.ops.create_cube(bm_p, size=1.0, matrix=Matrix.Translation((0, 0, 0.56)) @ Matrix.Diagonal((0.56, 0.88, 0.30, 1.0)))
        # Rounded drum stones front & back
        for sy in (-0.42, 0.42):
            m_dr = Matrix.Translation((0, sy, 0.62)) @ Matrix.Rotation(math.pi * 0.5, 4, "Y")
            bmesh.ops.create_cone(bm_p, cap_ends=True, cap_tris=False, segments=16, radius1=0.28, radius2=0.28, depth=0.24, matrix=m_dr)
        # Main column shaft + carved stone capital collar
        bmesh.ops.create_cube(bm_p, size=1.0, matrix=Matrix.Translation((0, 0, h * 0.5 + 0.2)) @ Matrix.Diagonal((0.40, 0.40, h, 1.0)))
        bmesh.ops.create_cube(bm_p, size=1.0, matrix=Matrix.Translation((0, 0, h - 0.1)) @ Matrix.Diagonal((0.58, 0.62, 0.24, 1.0)))
        po = new_mesh_obj(f"S3_ArchPillar_{idx}", bm_p, col, mat=mats["carved_stone"], location=(px, 0, 0))
        add_bevel(po, 0.02, 2); po.parent = root

    # Horizontal carved beams (slightly recessed in Y vs pillar depth so ZERO coplanar black intersections!)
    beams = [
        (0.0, 3.65, 2.30, 0.34, 0.36), (0.0, 4.35, 2.30, 0.36, 0.46), (0.0, 5.10, 2.30, 0.34, 0.32),
        (-2.36, 3.15, 1.72, 0.34, 0.32), (-2.36, 3.78, 1.72, 0.36, 0.40),
        (2.36, 3.15, 1.72, 0.34, 0.32), (2.36, 3.78, 1.72, 0.36, 0.40),
    ]
    for idx, (bx, bz, bw, bd, bh) in enumerate(beams):
        bm_b = bmesh.new()
        bmesh.ops.create_cube(bm_b, size=1.0, matrix=Matrix.Diagonal((bw, bd, bh, 1.0)))
        bo = new_mesh_obj(f"S3_Beam_{idx}", bm_b, col, mat=mats["carved_stone"], location=(bx, 0, bz))
        add_bevel(bo, 0.02, 2); bo.parent = root

    # Carved Dougong Bracket Clusters (斗拱) supporting the 3 upturned roofs
    bm_dg = bmesh.new()
    for bx, bz, cnt in [(0.0, 5.32, 5), (-2.36, 4.08, 4), (2.36, 4.08, 4)]:
        for k in range(cnt):
            ox_b = bx + (k - (cnt - 1) * 0.5) * 0.52
            bmesh.ops.create_cube(bm_dg, size=1.0, matrix=Matrix.Translation((ox_b, 0, bz)) @ Matrix.Diagonal((0.18, 0.68, 0.14, 1.0)))
            bmesh.ops.create_cube(bm_dg, size=1.0, matrix=Matrix.Translation((ox_b, 0, bz + 0.12)) @ Matrix.Diagonal((0.26, 0.86, 0.12, 1.0)))
    new_mesh_obj("S3_Dougong", bm_dg, col, mat=mats["dark_timber"]).parent = root

    # Crimson Lacquer Plaque with Gold Framed Border + "漳州古城" Inscription!
    bm_pl = bmesh.new()
    bmesh.ops.create_cube(bm_pl, size=1.0, matrix=Matrix.Diagonal((1.75, 0.16, 0.58, 1.0)))
    plq = new_mesh_obj("S3_LacquerPlaque", bm_pl, col, mat=mats["lacquer_red"], location=(0, -0.22, 4.35))
    add_bevel(plq, 0.02, 2); plq.parent = root
    add_text_3d(col, "S3_PlaqueText", "漳州古城", fonts["cn_reg"], mats["title_gold"], size=0.34, align_x="CENTER", space_char=1.18, loc=(0, -0.32, 4.35), rot=(math.pi * 0.5, 0, 0)).parent = root

    # 3-Tier Upturned Ribbed Terracotta Swallowtail Eaves (重檐燕尾脊!)
    _build_master_swallowtail_roof(col, "S3_ArchRoof_Top", span_x=3.65, depth_y=1.65, z_base=5.42, mats=mats, origin=(0, 0), with_tiles=True).parent = root
    _build_master_swallowtail_roof(col, "S3_ArchRoof_L", span_x=2.55, depth_y=1.35, z_base=4.22, mats=mats, origin=(-2.42, 0), with_tiles=True).parent = root
    _build_master_swallowtail_roof(col, "S3_ArchRoof_R", span_x=2.55, depth_y=1.35, z_base=4.22, mats=mats, origin=(2.42, 0), with_tiles=True).parent = root
    return root


def _make_lantern_obj(col, name, loc, mat_globe, mats, scale=1.0, with_light=False, phase=0.0):
    piv = bpy.data.objects.new(f"{name}_Piv", None)
    col.objects.link(piv)
    piv.location = loc
    piv.scale = (scale, scale, scale)

    prof = [(0.0, -0.60), (0.09, -0.58), (0.19, -0.49), (0.25, -0.36), (0.19, -0.23), (0.09, -0.17), (0.0, -0.15)]
    new_mesh_obj(f"{name}_G", create_lathe_bm(prof, 18), col, mat=mat_globe, smooth=True).parent = piv

    bm_c = bmesh.new()
    bmesh.ops.create_cone(bm_c, cap_ends=True, cap_tris=False, segments=10, radius1=0.01, radius2=0.01, depth=0.16, matrix=Matrix.Translation((0, 0, -0.08)))
    bmesh.ops.create_cone(bm_c, cap_ends=True, cap_tris=False, segments=12, radius1=0.10, radius2=0.10, depth=0.04, matrix=Matrix.Translation((0, 0, -0.17)))
    bmesh.ops.create_cone(bm_c, cap_ends=True, cap_tris=False, segments=12, radius1=0.10, radius2=0.10, depth=0.04, matrix=Matrix.Translation((0, 0, -0.58)))
    bmesh.ops.create_cone(bm_c, cap_ends=True, cap_tris=False, segments=8, radius1=0.025, radius2=0.01, depth=0.26, matrix=Matrix.Translation((0, 0, -0.72)))
    new_mesh_obj(f"{name}_Trim", bm_c, col, mat=mats["gold_rim"], smooth=True).parent = piv

    if with_light:
        pl = bpy.data.lights.new(f"{name}_Pt", type="POINT")
        pl.energy = 320; pl.color = (1.0, 0.46, 0.16); pl.shadow_soft_size = 0.25
        plo = bpy.data.objects.new(f"{name}_Pt", pl)
        col.objects.link(plo); plo.location = (0, 0, -0.36); plo.parent = piv

    for k in range(5):
        piv.rotation_euler = (0.0, math.radians(3.8) * math.sin(k * 1.6 + phase), 0.0)
        piv.keyframe_insert("rotation_euler", frame=1 + k * 30)
    set_ease(piv)
    return piv


def build_scene3_ancient_city(mats, fonts, engine="CYCLES", samples=36):
    sc = setup_scene_base("Scene_Act3_AncientCity", frame_end=120, engine=engine, samples=samples, exposure=-0.35, bloom_thresh=0.85, bloom_str=0.34, streak_str=0.18)
    col = sc.collection
    # Dramatic Deep Blue-Hour Twilight Sky
    setup_physical_sky(sc, sun_elev_deg=-0.4, sun_rot_deg=180.0, strength=0.45, air=2.2, ozone=3.0, sun_disc=False)
    add_sun_light(col, "S3_TwilightKey", elev_deg=24.0, azim_deg=155.0, energy=1.1, color=(0.40, 0.62, 1.0), angle_deg=6.0)

    # Rain-Slicked Wet Ancient Granite Cobblestone Road reflecting blazing lantern ribbons!
    bm_st = bmesh.new()
    bmesh.ops.create_grid(bm_st, x_segments=14, y_segments=36, size=0.5)
    for v in bm_st.verts:
        v.co.x *= 14.0; v.co.y = v.co.y * 74.0 + 26.0
    new_mesh_obj("S3_WetCobbles", bm_st, col, mat=mats["wet_cobble"])

    # Ornate Monumental Zhangzhou Stone Archway
    _build_ornate_archway(col, (0.0, 12.0, 0.0), mats, fonts)

    # Continuous Two-Sided Minnan Red-Brick Qilou + Wooden Balconies (美人靠) + Hanging Banners + Swallowtail Roofs!
    for side in (-1.0, 1.0):
        x_f = side * 5.25
        x_b = side * 7.65
        for bay in range(6):
            by = -2.0 + bay * 7.2
            bm_h = bmesh.new()
            bmesh.ops.create_cube(bm_h, size=1.0, matrix=Matrix.Translation((x_b, by, 2.75)) @ Matrix.Diagonal((4.6, 6.95, 5.5, 1.0)))
            bo = new_mesh_obj(f"S3_House_{side:.0f}_{bay}", bm_h, col, mat=mats["minnan_brick"])
            add_bevel(bo, 0.03, 1)

            # White granite base + stone curb step
            bm_gb = bmesh.new()
            bmesh.ops.create_cube(bm_gb, size=1.0, matrix=Matrix.Translation((x_f + side * 0.15, by, 0.55)) @ Matrix.Diagonal((0.45, 7.0, 1.1, 1.0)))
            bmesh.ops.create_cube(bm_gb, size=1.0, matrix=Matrix.Translation((x_f - side * 0.45, by, 0.09)) @ Matrix.Diagonal((1.4, 7.1, 0.18, 1.0)))
            new_mesh_obj(f"S3_Base_{side:.0f}_{bay}", bm_gb, col, mat=mats["granite"])

            # Profiled Qilou Arcade Columns + Horizontal Wooden Balcony Beam & Carved Balustrade (美人靠)!
            bm_ar = bmesh.new()
            for dy in (-2.4, 0.0, 2.4):
                bmesh.ops.create_cube(bm_ar, size=1.0, matrix=Matrix.Translation((x_f - side * 0.72, by + dy, 1.75)) @ Matrix.Diagonal((0.36, 0.36, 3.5, 1.0)))
                bmesh.ops.create_cube(bm_ar, size=1.0, matrix=Matrix.Translation((x_f - side * 0.72, by + dy, 0.25)) @ Matrix.Diagonal((0.50, 0.50, 0.50, 1.0)))
            new_mesh_obj(f"S3_Cols_{side:.0f}_{bay}", bm_ar, col, mat=mats["carved_stone"])

            bm_bal = bmesh.new()
            bmesh.ops.create_cube(bm_bal, size=1.0, matrix=Matrix.Translation((x_f - side * 0.72, by, 3.35)) @ Matrix.Diagonal((0.42, 7.0, 0.22, 1.0)))
            bmesh.ops.create_cube(bm_bal, size=1.0, matrix=Matrix.Translation((x_f - side * 0.72, by, 3.85)) @ Matrix.Diagonal((0.12, 7.0, 0.08, 1.0)))
            for k_r in range(-9, 10):
                bmesh.ops.create_cube(bm_bal, size=1.0, matrix=Matrix.Translation((x_f - side * 0.72, by + k_r * 0.36, 3.60)) @ Matrix.Diagonal((0.06, 0.05, 0.46, 1.0)))
            new_mesh_obj(f"S3_Balcony_{side:.0f}_{bay}", bm_bal, col, mat=mats["dark_timber"])

            # Warm glowing shopfronts + upper carved mullioned lattice windows
            bm_wg = bmesh.new()
            bmesh.ops.create_cube(bm_wg, size=1.0, matrix=Matrix.Translation((x_f + side * 0.04, by, 1.55)) @ Matrix.Diagonal((0.12, 3.8, 2.1, 1.0)))
            for dy in (-1.6, 1.6):
                bmesh.ops.create_cube(bm_wg, size=1.0, matrix=Matrix.Translation((x_f + side * 0.04, by + dy, 4.25)) @ Matrix.Diagonal((0.12, 1.35, 1.15, 1.0)))
            new_mesh_obj(f"S3_Glow_{side:.0f}_{bay}", bm_wg, col, mat=mats["warm_window"])

            bm_ml = bmesh.new()
            for dy in (-1.9, -1.25, -0.62, 0.0, 0.62, 1.25, 1.9):
                bmesh.ops.create_cube(bm_ml, size=1.0, matrix=Matrix.Translation((x_f - side * 0.04, by + dy, 1.55)) @ Matrix.Diagonal((0.08, 0.06, 2.15, 1.0)))
            for dz in (0.55, 1.05, 1.55, 2.05, 2.58):
                bmesh.ops.create_cube(bm_ml, size=1.0, matrix=Matrix.Translation((x_f - side * 0.04, by, dz)) @ Matrix.Diagonal((0.08, 3.9, 0.06, 1.0)))
            for dy_u in (-1.6, 1.6):
                for ddu in (-0.66, -0.22, 0.22, 0.66):
                    bmesh.ops.create_cube(bm_ml, size=1.0, matrix=Matrix.Translation((x_f - side * 0.04, by + dy_u + ddu, 4.25)) @ Matrix.Diagonal((0.08, 0.05, 1.18, 1.0)))
                for dzu in (3.68, 4.06, 4.44, 4.82):
                    bmesh.ops.create_cube(bm_ml, size=1.0, matrix=Matrix.Translation((x_f - side * 0.04, by + dy_u, dzu)) @ Matrix.Diagonal((0.08, 1.38, 0.05, 1.0)))
            new_mesh_obj(f"S3_Lat_{side:.0f}_{bay}", bm_ml, col, mat=mats["dark_timber"])

            # Traditional vertical hanging crimson cloth shop banner on alternating bays!
            if bay in (0, 1, 3):
                bm_bn = bmesh.new()
                bmesh.ops.create_cube(bm_bn, size=1.0, matrix=Matrix.Translation((x_f - side * 1.18, by + 0.8, 2.65)) @ Matrix.Diagonal((0.03, 0.42, 1.25, 1.0)))
                new_mesh_obj(f"S3_Banner_{side:.0f}_{bay}", bm_bn, col, mat=mats["banner_cloth"])

            # Sweeping Ribbed Swallowtail Roof crowning each bay!
            _build_master_swallowtail_roof(
                col, f"S3_Roof_{side:.0f}_{bay}",
                span_x=7.0, depth_y=5.4, z_base=5.40 + (0.22 if bay % 2 == 0 else 0.0),
                mats=mats, origin=(x_b - side * 0.25, by), rot_z=math.pi * 0.5, with_tiles=(bay < 3),
            )

            # Arcade Lanterns
            for idx_l, dy in enumerate((-1.8, 1.8)):
                _make_lantern_obj(
                    col, f"S3_AL_{side:.0f}_{bay}_{idx_l}",
                    (x_f - side * 1.05, by + dy, 3.25),
                    mats["lantern_crimson"], mats, scale=0.92, with_light=(bay < 4 and idx_l == 0), phase=bay * 0.8 + idx_l,
                )

    # HERO FEATURE: Overhead Catenary Canopy of Glowing Crimson & Gold Silk Lanterns crisscrossing high above the street!
    for row_i, cy in enumerate([6.4, 16.5, 22.0, 27.5, 33.0]):
        n_l = 7
        for k in range(n_l):
            t = -1.0 + 2.0 * (k / (n_l - 1))
            lx = t * 3.6
            lz = 5.15 - 0.65 * (1.0 - t * t)
            use_gold = (k == n_l // 2)
            _make_lantern_obj(
                col, f"S3_SkyLant_{row_i}_{k}", (lx, cy, lz),
                mats["lantern_gold"] if use_gold else mats["lantern_crimson"],
                mats, scale=0.72 if not use_gold else 0.86, with_light=(use_gold and row_i < 3), phase=row_i * 0.9 + k * 0.5,
            )

    # Pair of Hero Lanterns under the Stone Archway
    _make_lantern_obj(col, "S3_ArchL", (-0.86, 12.0, 3.50), mats["lantern_crimson"], mats, scale=1.08, with_light=True, phase=0.2)
    _make_lantern_obj(col, "S3_ArchR", (0.86, 12.0, 3.50), mats["lantern_crimson"], mats, scale=1.08, with_light=True, phase=1.7)

    # Far Illuminated Minnan Pavilion with Carved Lattice Gate
    bm_end = bmesh.new()
    bmesh.ops.create_cube(bm_end, size=1.0, matrix=Matrix.Translation((0, 44.5, 3.6)) @ Matrix.Diagonal((12.0, 4.0, 7.2, 1.0)))
    new_mesh_obj("S3_FarPav", bm_end, col, mat=mats["minnan_brick"])
    bm_eg = bmesh.new()
    bmesh.ops.create_cube(bm_eg, size=1.0, matrix=Matrix.Translation((0, 42.45, 2.0)) @ Matrix.Diagonal((3.4, 0.15, 2.9, 1.0)))
    new_mesh_obj("S3_FarGlow", bm_eg, col, mat=mats["warm_window"])
    bm_el = bmesh.new()
    for dx in (-1.65, -0.82, 0.0, 0.82, 1.65):
        bmesh.ops.create_cube(bm_el, size=1.0, matrix=Matrix.Translation((dx, 42.34, 2.0)) @ Matrix.Diagonal((0.12, 0.10, 2.95, 1.0)))
    for dz in (0.60, 1.48, 2.38, 3.35):
        bmesh.ops.create_cube(bm_el, size=1.0, matrix=Matrix.Translation((0, 42.34, dz)) @ Matrix.Diagonal((3.45, 0.10, 0.12, 1.0)))
    new_mesh_obj("S3_FarLat", bm_el, col, mat=mats["dark_timber"])
    _build_master_swallowtail_roof(col, "S3_FarRoof", span_x=12.4, depth_y=5.4, z_base=7.1, mats=mats, origin=(0, 44.5), with_tiles=False)

    # Low Cinematic Steadicam Push-In down the Rain-Slicked Lantern-Filled Street!
    cam, _ = add_camera(
        sc, col, "Cam_S3", lens=32.0,
        loc_s=(-0.45, -5.6, 1.95),
        loc_e=(0.30, 1.8, 2.25),
        tgt_s=(0.0, 14.5, 3.55),
        tgt_e=(0.0, 18.0, 3.65),
        f_end=120, fstop=4.0,
    )
    add_cinema_hud(
        col, cam, fonts, mats,
        tag="02 · 漳州古城",
        title_cn="红砖燕尾，满街华灯初上",
        sub_en="ZHANGZHOU ANCIENT CITY  ·  TWILIGHT HERITAGE",
        align_x="LEFT", margin_x=0.88, margin_y=0.68, f_end=120,
    )
    return sc


# =============================================================================
# SCENE 4: DONGSHAN & VOLCANO ISLAND — EPIC SUNSET OCEAN, SEA ARCH & LIGHTHOUSE
# =============================================================================
def build_scene4_dongshan_epic(mats, fonts, engine="CYCLES", samples=36):
    sc = setup_scene_base("Scene_Act4_Dongshan", frame_end=120, engine=engine, samples=samples, exposure=-0.85, bloom_thresh=0.95, bloom_str=0.34, streak_str=0.20)
    col = sc.collection
    # Blazing Crimson-Gold Coastal Sunset directly over the East Mountain Sea!
    setup_physical_sky(sc, sun_elev_deg=2.4, sun_rot_deg=188.0, strength=0.62, air=2.1, ozone=2.5, sun_intensity=1.25)
    add_sun_light(col, "S4_SunsetSun", elev_deg=4.5, azim_deg=188.0, energy=7.5, color=(1.0, 0.56, 0.24), angle_deg=2.2)

    # 1. Blazing Low Sunset Disc sitting cleanly over open ocean horizon (casting uninterrupted molten-gold sun glitter path!)
    bm_sd = bmesh.new()
    bmesh.ops.create_uvsphere(bm_sd, u_segments=32, v_segments=16, radius=7.5)
    new_mesh_obj("S4_SunDisc", bm_sd, col, mat=mats["sun_disc"], smooth=True, location=(18.0, 265.0, 12.0), cast_shadow=False)

    # 2. High-Res Displaced Turbulent Ocean (140x140 swells catching molten-gold Fresnel reflections!)
    bm_oc = bmesh.new()
    bmesh.ops.create_grid(bm_oc, x_segments=140, y_segments=140, size=0.5)
    for v in bm_oc.verts:
        v.co.x *= 320.0; v.co.y = v.co.y * 320.0 + 135.0
        v.co.z = (
            0.34 * math.sin(v.co.x * 0.22 + v.co.y * 0.16)
            + 0.22 * math.cos(v.co.x * 0.14 - v.co.y * 0.30)
            + 0.11 * math.sin(v.co.x * 0.52 + v.co.y * 0.44)
        )
    new_mesh_obj("S4_Ocean", bm_oc, col, mat=mats["ocean"], smooth=True)

    oc_mat = mats["ocean"]
    if "OceanDrift" in oc_mat.node_tree.nodes:
        mp = oc_mat.node_tree.nodes["OceanDrift"]
        mp.inputs["Location"].default_value = (0.0, 0.0, 0.0); mp.inputs["Location"].keyframe_insert("default_value", frame=1)
        mp.inputs["Location"].default_value = (1.8, 1.2, 0.0); mp.inputs["Location"].keyframe_insert("default_value", frame=120)

    # 3. Dramatic Glowing Sunset Cloud Streaks (火烧云!) visible across the golden-violet sky!
    for idx, (xc, yc, zc, sx, sy) in enumerate([(-18, 130, 26, 120, 42), (35, 165, 31, 160, 48), (6, 205, 22, 220, 56)]):
        bm_cl = bmesh.new()
        bmesh.ops.create_grid(bm_cl, x_segments=24, y_segments=12, size=0.5)
        for v in bm_cl.verts:
            v.co.x *= sx; v.co.y *= sy
            v.co.z = 2.4 * math.sin(v.co.x * 0.04 + idx) * math.cos(v.co.y * 0.05)
        cl = new_mesh_obj(f"S4_SunsetCloud_{idx}", bm_cl, col, mat=mats["cloud_sunset"], smooth=True, location=(xc - 3.0, yc, zc), cast_shadow=False)
        cl.keyframe_insert("location", frame=1); cl.location = (xc + 3.0, yc, zc); cl.keyframe_insert("location", frame=120)
        set_ease(cl)

    # 4. Dramatic Fractured Volcanic Hexagonal Basalt Headland (solidly anchoring the lighthouse foundation!)
    cliff_x, cliff_y = -9.2, 26.0
    hex_r = 0.65
    dx_h, dy_h = hex_r * 1.78, hex_r * 1.54
    bm_bas = bmesh.new()
    rng = random.Random(606)
    for r in range(-9, 10):
        for c in range(-9, 10):
            hx = c * dx_h + (r % 2) * (dx_h * 0.5)
            hy = r * dy_h
            d = math.hypot(hx * 0.82, hy * 1.05)
            if d > 10.6:
                continue
            # Solid flat rocky summit plateau under the lighthouse (d < 2.6) stepping down organically to sea!
            if d < 2.6:
                h_col = 7.45 + rng.uniform(-0.18, 0.22)
            else:
                h_col = max(0.55, 7.6 * math.exp(-((d - 1.5) ** 2) / 28.0) + 1.2 * math.sin(hx * 0.55) * math.cos(hy * 0.5) + rng.uniform(-1.0, 0.85))
            bmesh.ops.create_cone(
                bm_bas, cap_ends=True, cap_tris=False, segments=6,
                radius1=hex_r * 0.99, radius2=hex_r * 0.95, depth=h_col + 2.0,
                matrix=Matrix.Translation((hx, hy, h_col * 0.5 - 0.8)),
            )
    bas = new_mesh_obj("S4_BasaltHeadland", bm_bas, col, mat=mats["basalt"], location=(cliff_x, cliff_y, 0.0))
    add_bevel(bas, 0.025, 1)

    # 5. Authentic Distant Misty Dongshan Archipelago Silhouettes (low graceful craggy mountain islets on far horizon!)
    for idx, (ix, iy, w_is, h_is, sd) in enumerate([(42.0, 128.0, 62.0, 13.5, 2.4), (92.0, 185.0, 95.0, 18.0, 5.1)]):
        bm_is = bmesh.new()
        nx_i, ny_i = 42, 16
        g_is = []
        for iy_ in range(ny_i + 1):
            ty = iy_ / ny_i
            row = []
            for ix_ in range(nx_i + 1):
                tx = ix_ / nx_i
                env = (math.sin(math.pi * tx) * math.sin(math.pi * ty)) ** 0.72
                px = (tx - 0.5) * w_is
                py = (ty - 0.5) * (w_is * 0.35)
                pz = -0.8 + h_is * env * (0.4 + 0.9 * ridged_mf(px * 1.4, py * 1.4, seed=sd))
                row.append(bm_is.verts.new((px, py, pz)))
            g_is.append(row)
        for iy_ in range(ny_i):
            for ix_ in range(nx_i):
                bm_is.faces.new((g_is[iy_][ix_], g_is[iy_][ix_ + 1], g_is[iy_ + 1][ix_ + 1], g_is[iy_ + 1][ix_]))
        bmesh.ops.recalc_face_normals(bm_is, faces=bm_is.faces)
        new_mesh_obj(f"S4_Archipelago_{idx}", bm_is, col, mat=mats["craggy_mtn"], smooth=True, location=(ix, iy, 0.0))

    # 6. Heroic Ultra-Detailed Dongshan Coastal Lighthouse (东山灯塔) with 24-post Gallery Rail & Twin Volumetric Beams!
    lh = bpy.data.objects.new("S4_Lighthouse", None)
    col.objects.link(lh)
    lh.location = (cliff_x, cliff_y, 7.2)

    # Stone keeper foundation + arched dark-wood doorway
    bm_fb = bmesh.new()
    bmesh.ops.create_cone(bm_fb, cap_ends=True, cap_tris=False, segments=32, radius1=1.82, radius2=1.68, depth=1.2)
    new_mesh_obj("S4_LH_Found", bm_fb, col, mat=mats["carved_stone"], smooth=True, location=(0, 0, 0.6)).parent = lh
    bm_dr = bmesh.new()
    bmesh.ops.create_cube(bm_dr, size=1.0, matrix=Matrix.Translation((0.9, -1.22, 1.35)) @ Matrix.Rotation(math.radians(35), 4, "Z") @ Matrix.Diagonal((0.55, 0.20, 1.15, 1.0)))
    new_mesh_obj("S4_LH_Door", bm_dr, col, mat=mats["dark_timber"]).parent = lh

    # Tapered Ivory Tower + Proud Vermilion Stripes (zero Z-fighting!)
    bm_tb = bmesh.new()
    bmesh.ops.create_cone(bm_tb, cap_ends=True, cap_tris=False, segments=36, radius1=1.42, radius2=0.92, depth=8.2)
    new_mesh_obj("S4_LH_Tower", bm_tb, col, mat=mats["lh_white"], smooth=True, location=(0, 0, 4.7)).parent = lh
    for zb, r1, r2 in [(2.8, 1.36, 1.28), (5.8, 1.17, 1.09)]:
        bm_bd = bmesh.new()
        bmesh.ops.create_cone(bm_bd, cap_ends=True, cap_tris=False, segments=36, radius1=r1, radius2=r2, depth=1.35)
        new_mesh_obj(f"S4_LH_Stripe_{zb:.1f}", bm_bd, col, mat=mats["lh_red"], smooth=True, location=(0, 0, zb)).parent = lh

    # Gallery Platform + 24-Baluster Circular Iron Railing!
    bm_gl = bmesh.new()
    bmesh.ops.create_cone(bm_gl, cap_ends=True, cap_tris=False, segments=36, radius1=1.32, radius2=1.32, depth=0.28, matrix=Matrix.Translation((0, 0, 8.90)))
    for i in range(24):
        a = 2 * math.pi * i / 24
        bmesh.ops.create_cone(bm_gl, cap_ends=True, cap_tris=False, segments=6, radius1=0.025, radius2=0.025, depth=0.58, matrix=Matrix.Translation((1.25 * math.cos(a), 1.25 * math.sin(a), 9.30)))
    new_mesh_obj("S4_LH_Rail", bm_gl, col, mat=mats["basalt"], smooth=True).parent = lh
    new_mesh_obj("S4_LH_TopRing", create_hollow_cyl_bm(1.28, 1.22, 0.05, 36, z0=9.56), col, mat=mats["basalt"], smooth=True).parent = lh

    # Multi-Pane Glazed Lantern Room + Blazing Fresnel Core + Red Dome + Bronze Lightning Spire
    bm_bc = bmesh.new()
    bmesh.ops.create_cone(bm_bc, cap_ends=True, cap_tris=False, segments=28, radius1=0.80, radius2=0.80, depth=1.32)
    new_mesh_obj("S4_LH_Beacon", bm_bc, col, mat=mats["beacon_core"], smooth=True, location=(0, 0, 9.68)).parent = lh

    # Dark iron lantern cage mullions around the blazing beacon!
    bm_cg = bmesh.new()
    for i in range(10):
        a = 2 * math.pi * i / 10
        bmesh.ops.create_cube(bm_cg, size=1.0, matrix=Matrix.Translation((0.83 * math.cos(a), 0.83 * math.sin(a), 9.68)) @ Matrix.Rotation(a, 4, "Z") @ Matrix.Diagonal((0.04, 0.04, 1.34, 1.0)))
    new_mesh_obj("S4_LH_Cage", bm_cg, col, mat=mats["basalt"]).parent = lh

    bm_dm = bmesh.new()
    bmesh.ops.create_uvsphere(bm_dm, u_segments=24, v_segments=12, radius=0.92)
    dm = new_mesh_obj("S4_LH_Dome", bm_dm, col, mat=mats["lh_red"], smooth=True, location=(0, 0, 10.35))
    dm.scale = (1.0, 1.0, 0.72); dm.parent = lh
    bm_sp = bmesh.new()
    bmesh.ops.create_cone(bm_sp, cap_ends=True, cap_tris=False, segments=12, radius1=0.06, radius2=0.005, depth=0.95)
    new_mesh_obj("S4_LH_Spire", bm_sp, col, mat=mats["gold_rim"], smooth=True, location=(0, 0, 11.40)).parent = lh

    # Twin-Direction Rotating Volumetric Golden Searchlight Beams sweeping over the sea!
    beam_piv = bpy.data.objects.new("S4_BeamPivot", None)
    col.objects.link(beam_piv); beam_piv.parent = lh; beam_piv.location = (0, 0, 9.68)
    beam_piv.rotation_euler = (0, 0, math.radians(-18)); beam_piv.keyframe_insert("rotation_euler", frame=1)
    beam_piv.rotation_euler = (0, 0, math.radians(32)); beam_piv.keyframe_insert("rotation_euler", frame=120)
    set_ease(beam_piv)

    for idx_b, yaw in enumerate([-56, 124]):
        bm_cn = bmesh.new()
        bmesh.ops.create_cone(bm_cn, cap_ends=False, segments=32, radius1=0.52, radius2=5.4, depth=34.0, matrix=Matrix.Translation((0, 0, 17.0)))
        bo = new_mesh_obj(f"S4_Beam_{idx_b}", bm_cn, col, mat=mats["beam_lighthouse"], smooth=True, cast_shadow=False)
        bo.parent = beam_piv; bo.rotation_euler = (math.radians(-83), 0, math.radians(yaw))

    # Sweeping Epic Coastal Cinema Camera framing FULL Lighthouse Dome, Spire, Searchlight & Sunset Ocean!
    cam, _ = add_camera(
        sc, col, "Cam_S4", lens=26.0,
        loc_s=(6.0, -9.0, 6.5),
        loc_e=(0.8, -5.8, 7.2),
        tgt_s=(0.5, 32.0, 11.2),
        tgt_e=(-0.8, 34.0, 11.6),
        f_end=120, fstop=8.0,
    )
    add_cinema_hud(
        col, cam, fonts, mats,
        tag="03 · 东山与火山岛",
        title_cn="火山玄武，落日灯塔照海疆",
        sub_en="DONGSHAN ISLAND  ·  VOLCANIC COASTLINE",
        align_x="RIGHT", margin_x=0.88, margin_y=0.68, f_end=120,
    )
    return sc


# =============================================================================
# SCENE 5: CHIAROSCURO TEA ROOM — CARVED LATTICE WINDOW, NARCISSUS & GONGFU TEA
# =============================================================================
def _build_botanical_narcissus_blossom(col, name, origin, scale, rot_euler, mats):
    root = bpy.data.objects.new(name, None)
    col.objects.link(root)
    root.location = origin
    root.scale = (scale, scale, scale)
    root.rotation_euler = rot_euler

    for i in range(6):
        is_out = (i % 2 == 0)
        az = math.radians(i * 60 + 18)
        bm = bmesh.new()
        nu, nv = 12, 6
        gt, gb = [], []
        L, W = (0.76 if is_out else 0.70), (0.30 if is_out else 0.27)
        for iu in range(nu + 1):
            u = iu / nu
            w = W * math.sin(math.pi * (u ** 0.78)) * (1.0 - 0.16 * u)
            arch = 0.10 * math.sin(math.pi * u) - 0.03 * (u ** 3)
            rt, rb = [], []
            for iv in range(nv + 1):
                v = -1.0 + 2.0 * (iv / nv)
                z = arch + 0.068 * (v * v) * math.sin(math.pi * u)
                rt.append(bm.verts.new((u * L, v * w, z + 0.006)))
                rb.append(bm.verts.new((u * L, v * w, z - 0.006)))
            gt.append(rt); gb.append(rb)
        for iu in range(nu):
            for iv in range(nv):
                bm.faces.new((gt[iu][iv], gt[iu + 1][iv], gt[iu + 1][iv + 1], gt[iu][iv + 1]))
                bm.faces.new((gb[iu][iv], gb[iu][iv + 1], gb[iu + 1][iv + 1], gb[iu + 1][iv]))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        p = new_mesh_obj(f"{name}_P{i}", bm, col, mat=mats["narc_petal"], smooth=True)
        p.parent = root
        p.location = (0, 0, -0.015 if is_out else 0.01)
        p.rotation_euler = (0, math.radians(-8 if is_out else -15), az)

    bm_c = bmesh.new()
    segs = 32
    prof = [(0, 0), (0.12, 0.02), (0.19, 0.12), (0.23, 0.24), (0.25, 0.28), (0.22, 0.28), (0.18, 0.18), (0.11, 0.06), (0, 0.04)]
    rings = []
    for rad, zz in prof:
        if rad <= 1e-5:
            rings.append([bm_c.verts.new((0, 0, zz))])
        else:
            rings.append([bm_c.verts.new((rad * (1.0 + (0.09 * math.sin(2 * math.pi * j / segs * 12) if zz > 0.18 else 0.0)) * math.cos(2 * math.pi * j / segs), rad * (1.0 + (0.09 * math.sin(2 * math.pi * j / segs * 12) if zz > 0.18 else 0.0)) * math.sin(2 * math.pi * j / segs), zz)) for j in range(segs)])
    for k in range(len(rings) - 1):
        r0, r1 = rings[k], rings[k + 1]
        if len(r0) == 1:
            for j in range(segs): bm_c.faces.new((r0[0], r1[j], r1[(j + 1) % segs]))
        elif len(r1) == 1:
            for j in range(segs): bm_c.faces.new((r0[j], r1[0], r0[(j + 1) % segs]))
        else:
            for j in range(segs):
                nj = (j + 1) % segs
                bm_c.faces.new((r0[j], r0[nj], r1[nj], r1[j]))
    bmesh.ops.recalc_face_normals(bm_c, faces=bm_c.faces)
    new_mesh_obj(f"{name}_Corona", bm_c, col, mat=mats["narc_gold"], smooth=True).parent = root

    bm_s = bmesh.new()
    for j in range(6):
        a = math.radians(j * 60)
        bmesh.ops.create_icosphere(bm_s, subdivisions=1, radius=0.028, matrix=Matrix.Translation((0.07 * math.cos(a), 0.07 * math.sin(a), 0.13)))
    new_mesh_obj(f"{name}_Stamens", bm_s, col, mat=mats["gold_rim"], smooth=True).parent = root
    return root


def build_scene5_tea_master(mats, fonts, engine="CYCLES", samples=44):
    sc = setup_scene_base("Scene_Act5_TeaClosing", frame_end=120, engine=engine, samples=samples, exposure=0.10, bloom_thresh=1.0, bloom_str=0.30, streak_str=0.06)
    col = sc.collection
    setup_dark_world(sc, "#080605", strength=0.08)

    # Dark Moody Minnan Tea Room Enclosure + Polished Walnut Table
    bm_rm = bmesh.new()
    bmesh.ops.create_cube(bm_rm, size=1.0, matrix=Matrix.Translation((0, -2.5, 4.5)) @ Matrix.Diagonal((20.0, 24.0, 11.0, 1.0)))
    bmesh.ops.reverse_faces(bm_rm, faces=bm_rm.faces)
    new_mesh_obj("S5_Room", bm_rm, col, mat=mats["dark_room"])

    bm_tb = bmesh.new()
    bmesh.ops.create_cube(bm_tb, size=1.0, matrix=Matrix.Translation((0, 0.3, -0.15)) @ Matrix.Diagonal((11.5, 4.8, 0.30, 1.0)))
    tb = new_mesh_obj("S5_WalnutTable", bm_tb, col, mat=mats["walnut_wood"])
    add_bevel(tb, 0.03, 2)

    # HERO BACKGROUND ELEMENT: Backlit Carved Wooden Chinese Window Lattice (花格木窗!) casting golden afternoon light!
    win_loc = Vector((-4.2, 3.6, 2.55))
    bm_wb = bmesh.new()
    bmesh.ops.create_cube(bm_wb, size=1.0, matrix=Matrix.Diagonal((3.2, 0.08, 3.6, 1.0)))
    wb = new_mesh_obj("S5_WindowGlow", bm_wb, col, mat=mats["window_sunlit"], location=win_loc)
    wb.rotation_euler = (0, 0, math.radians(-16))

    bm_wl = bmesh.new()
    # Traditional Chinese window lattice grid framing the golden afternoon glow
    for dx in (-1.55, -0.78, 0.0, 0.78, 1.55):
        bmesh.ops.create_cube(bm_wl, size=1.0, matrix=Matrix.Translation((dx, -0.09, 0)) @ Matrix.Diagonal((0.10, 0.14, 3.65, 1.0)))
    for dz in (-1.75, -0.88, 0.0, 0.88, 1.75):
        bmesh.ops.create_cube(bm_wl, size=1.0, matrix=Matrix.Translation((0, -0.09, dz)) @ Matrix.Diagonal((3.25, 0.14, 0.10, 1.0)))
    wl = new_mesh_obj("S5_WindowLattice", bm_wl, col, mat=mats["dark_timber"], location=win_loc)
    wl.rotation_euler = (0, 0, math.radians(-16))

    # Glistening Wet Wujin Slate Tea Tray (乌金石茶盘) + Fine Brass Inlay
    tx = -1.32
    bm_tr = bmesh.new()
    bmesh.ops.create_cube(bm_tr, size=1.0, matrix=Matrix.Diagonal((3.45, 2.20, 0.16, 1.0)))
    tr = new_mesh_obj("S5_SlateTray", bm_tr, col, mat=mats["wet_slate"], location=(tx, 0.0, 0.08))
    add_bevel(tr, 0.025, 3)

    bm_in = bmesh.new()
    bmesh.ops.create_cube(bm_in, size=1.0, matrix=Matrix.Diagonal((3.10, 0.022, 0.012, 1.0)))
    new_mesh_obj("S5_TrayBrass", bm_in, col, mat=mats["gold_rim"], location=(tx, -0.90, 0.162))

    # Museum-Grade Dehua White Porcelain Gaiwan with Fine Brushed-Gold Rim (描金白瓷盖碗)!
    gx, gy, gz = tx - 0.56, 0.08, 0.16
    saucer_p = [(0, 0), (0.38, 0), (0.42, 0.04), (0.82, 0.10), (0.88, 0.15), (0.86, 0.17), (0.78, 0.13), (0.40, 0.07), (0, 0.06)]
    new_mesh_obj("S5_Saucer", create_lathe_bm(saucer_p, 64), col, mat=mats["porcelain"], smooth=True, location=(gx, gy, gz))

    bowl_p = [(0, 0.06), (0.30, 0.06), (0.32, 0.15), (0.50, 0.28), (0.62, 0.56), (0.70, 0.78), (0.76, 0.84), (0.73, 0.86), (0.66, 0.78), (0.58, 0.54), (0.46, 0.30), (0.28, 0.17), (0, 0.16)]
    new_mesh_obj("S5_GaiwanBowl", create_lathe_bm(bowl_p, 64), col, mat=mats["porcelain"], smooth=True, location=(gx, gy, gz))
    new_mesh_obj("S5_GaiwanGoldRim", create_hollow_cyl_bm(0.762, 0.728, 0.018, 64, z0=gz + 0.842), col, mat=mats["gold_rim"], smooth=True, location=(gx, gy, 0))

    bm_tea = bmesh.new()
    bmesh.ops.create_cone(bm_tea, cap_ends=True, cap_tris=False, segments=48, radius1=0.62, radius2=0.62, depth=0.04)
    new_mesh_obj("S5_GaiwanTea", bm_tea, col, mat=mats["tea_amber"], smooth=True, location=(gx, gy, gz + 0.67))

    lid_p = [(0, 0.16), (0.14, 0.16), (0.16, 0.24), (0.12, 0.24), (0.11, 0.15), (0.26, 0.12), (0.48, 0.06), (0.62, 0.0), (0.58, -0.02), (0.44, 0.03), (0.24, 0.08), (0, 0.10)]
    lid = new_mesh_obj("S5_Lid", create_lathe_bm(lid_p, 56), col, mat=mats["porcelain"], smooth=True, location=(gx - 0.18, gy + 0.14, gz + 0.84))
    lid.rotation_euler = (math.radians(-14), math.radians(-19), 0)

    # 2 Thin-Lipped Gold-Rimmed Tasting Cups (品茗杯) filled with luminous amber Oolong tea!
    cup_p = [(0, 0), (0.17, 0), (0.18, 0.05), (0.30, 0.15), (0.38, 0.38), (0.41, 0.49), (0.385, 0.50), (0.35, 0.38), (0.27, 0.17), (0.15, 0.07), (0, 0.06)]
    for idx, (cx, cy) in enumerate([(tx + 0.62, -0.26), (tx + 1.12, 0.36)]):
        new_mesh_obj(f"S5_Cup_{idx}", create_lathe_bm(cup_p, 56), col, mat=mats["porcelain"], smooth=True, location=(cx, cy, 0.16))
        new_mesh_obj(f"S5_CupRim_{idx}", create_hollow_cyl_bm(0.412, 0.384, 0.014, 56, z0=0.648), col, mat=mats["gold_rim"], smooth=True, location=(cx, cy, 0))
        bm_ct = bmesh.new()
        bmesh.ops.create_cone(bm_ct, cap_ends=True, cap_tris=False, segments=36, radius1=0.35, radius2=0.35, depth=0.03)
        new_mesh_obj(f"S5_CupTea_{idx}", bm_ct, col, mat=mats["tea_amber"], smooth=True, location=(cx, cy, 0.56))

    # Sculpted Curved Bamboo Tea Scoop (茶则) resting cleanly on the front edge of the slate tray!
    bm_sc = bmesh.new()
    bmesh.ops.create_cone(bm_sc, cap_ends=True, cap_tris=False, segments=16, radius1=0.14, radius2=0.09, depth=0.72)
    sc_o = new_mesh_obj("S5_TeaScoop", bm_sc, col, mat=mats["bamboo_scoop"], smooth=True, location=(tx + 0.08, -0.68, 0.21))
    sc_o.scale = (1.0, 0.35, 1.0); sc_o.rotation_euler = (math.radians(88), 0, math.radians(74))

    # REAL-SCALE HERO ZHANGZHOU NARCISSUS (水仙浅盆 · 金盏银台!) resting behind-left on the walnut tea table!
    nb = Vector((-2.95, 1.15, 0.0))
    basin_p = [(0, 0), (0.58, 0), (0.68, 0.06), (0.74, 0.24), (0.71, 0.25), (0.64, 0.09), (0.54, 0.06), (0, 0.06)]
    new_mesh_obj("S5_NarcBasin", create_lathe_bm(basin_p, 48), col, mat=mats["ceramic_basin"], smooth=True, location=nb)
    rng = random.Random(808)
    bm_pb = bmesh.new()
    for i in range(14):
        a = 2 * math.pi * i / 14 + rng.uniform(-0.15, 0.15)
        r = rng.uniform(0.18, 0.52)
        bmesh.ops.create_icosphere(bm_pb, subdivisions=2, radius=1.0, matrix=Matrix.Translation((r * math.cos(a), r * math.sin(a), 0.11)) @ Matrix.Diagonal((0.12, 0.09, 0.055, 1.0)))
    new_mesh_obj("S5_WetPebbles", bm_pb, col, mat=mats["wet_pebble"], smooth=True, location=nb)

    narc_r = bpy.data.objects.new("S5_NarcRoot", None)
    col.objects.link(narc_r); narc_r.location = nb
    for i in range(9):
        ang = math.radians(-160 + i * 38)
        hl = 1.38 + 0.34 * math.sin(i * 1.8)
        ln = 0.26 + 0.14 * (i % 3)
        bm_l = bmesh.new()
        rings = []
        for s in range(12):
            t = s / 11.0
            ro, z = ln * (t ** 1.6), 0.18 + hl * t
            w = 0.048 * math.sin(math.pi * (0.1 + 0.88 * t))
            rings.append([bm_l.verts.new((ro, -w, z)), bm_l.verts.new((ro + 0.012, 0, z)), bm_l.verts.new((ro, w, z)), bm_l.verts.new((ro - 0.012, 0, z))])
        for s in range(11):
            r0, r1 = rings[s], rings[s + 1]
            for j in range(4): bm_l.faces.new((r0[j], r0[(j + 1) % 4], r1[(j + 1) % 4], r1[j]))
        bmesh.ops.recalc_face_normals(bm_l, faces=bm_l.faces)
        lf = new_mesh_obj(f"S5_NLeaf_{i}", bm_l, col, mat=mats["narc_leaf"], smooth=True)
        lf.rotation_euler = (0, 0, ang); lf.parent = narc_r

    for idx, (pos, sc_f, rot) in enumerate([
        ((0.05, -0.06, 1.62), 0.54, (math.radians(72), math.radians(14), math.radians(-16))),
        ((-0.38, 0.08, 1.34), 0.44, (math.radians(68), math.radians(22), math.radians(-28))),
        ((0.42, 0.10, 1.26), 0.42, (math.radians(70), math.radians(-6), math.radians(-8))),
    ]):
        bm_st = bmesh.new()
        bmesh.ops.create_cone(bm_st, cap_ends=True, cap_tris=False, segments=8, radius1=0.022, radius2=0.016, depth=pos[2] - 0.16, matrix=Matrix.Translation((pos[0] * 0.5, pos[1] * 0.5 + 0.08, (pos[2] - 0.16) * 0.5)))
        new_mesh_obj(f"S5_NStem_{idx}", bm_st, col, mat=mats["narc_leaf"], smooth=True).parent = narc_r
        _build_botanical_narcissus_blossom(col, f"S5_NFlower_{idx}", pos, sc_f, rot, mats).parent = narc_r

    # 3 Gossamer Wispy Sunlit Tea Steam Plumes rising into the Diagonal Golden Sunbeams!
    add_wispy_smoke_plume(col, "S5_Steam1", (gx + 0.08, gy, 0.90), mats["tea_steam"], height=1.75, width=0.22, phase=0.0)
    add_wispy_smoke_plume(col, "S5_Steam2", (gx - 0.06, gy + 0.06, 0.92), mats["tea_steam"], height=1.45, width=0.18, phase=1.8)
    add_wispy_smoke_plume(col, "S5_Steam3", (tx + 0.62, -0.26, 0.60), mats["tea_steam"], height=1.30, width=0.16, phase=3.1)

    # Floating Illuminated Golden Dust Motes (微尘光斑!) drifting inside the afternoon sunbeams!
    motes_root = bpy.data.objects.new("S5_DustMotesRoot", None)
    col.objects.link(motes_root)
    bm_dm = bmesh.new()
    for _ in range(55):
        t_beam = rng.uniform(0.15, 0.95)
        mx = -4.2 + 3.4 * t_beam + rng.uniform(-0.9, 0.9)
        my = 2.6 - 2.8 * t_beam + rng.uniform(-0.8, 0.8)
        mz = 3.2 - 2.6 * t_beam + rng.uniform(-0.6, 0.6)
        bmesh.ops.create_icosphere(bm_dm, subdivisions=1, radius=rng.uniform(0.008, 0.018), matrix=Matrix.Translation((mx, my, mz)))
    motes = new_mesh_obj("S5_DustMotes", bm_dm, col, mat=mats["dust_mote"], smooth=True, cast_shadow=False)
    motes.parent = motes_root
    motes_root.location = (0, 0, 0); motes_root.keyframe_insert("location", frame=1)
    motes_root.location = (0.18, -0.08, 0.14); motes_root.keyframe_insert("location", frame=120)
    set_ease(motes_root)

    # Dramatic Golden Afternoon Window Spotlight + Back Rim + Soft Parallel Volumetric Tyndall Shafts!
    sp = bpy.data.lights.new("S5_WindowSun", type="SPOT")
    sp.energy = 3200; sp.color = (1.0, 0.82, 0.52); sp.spot_size = math.radians(40); sp.spot_blend = 0.45; sp.shadow_soft_size = 0.16
    spo = bpy.data.objects.new("S5_WindowSun", sp)
    col.objects.link(spo); spo.location = (-5.6, 1.8, 4.8)
    spo.rotation_euler = (Vector((tx, 0.0, 0.42)) - spo.location).to_track_quat("-Z", "Y").to_euler()

    rm = bpy.data.lights.new("S5_Rim", type="AREA")
    rm.size = 3.0; rm.size_y = 2.4; rm.energy = 320; rm.color = (1.0, 0.82, 0.56)
    rmo = bpy.data.objects.new("S5_Rim", rm)
    col.objects.link(rmo); rmo.location = (-1.6, 3.8, 2.8)
    rmo.rotation_euler = (Vector((tx, 0.0, 0.6)) - rmo.location).to_track_quat("-Z", "Y").to_euler()

    fl = bpy.data.lights.new("S5_CoolFill", type="AREA")
    fl.size = 6.0; fl.energy = 85; fl.color = (0.72, 0.84, 1.0)
    flo = bpy.data.objects.new("S5_CoolFill", fl)
    col.objects.link(flo); flo.location = (5.5, -4.5, 3.4)
    flo.rotation_euler = (Vector((0, 0, 0.8)) - flo.location).to_track_quat("-Z", "Y").to_euler()

    # Single Silky Volumetric Tyndall Sunbeam Shaft streaming from the carved window lattice (zero Cycles bounce stall!)
    bm_sh = bmesh.new()
    bmesh.ops.create_cone(bm_sh, cap_ends=False, segments=28, radius1=0.55, radius2=1.85, depth=7.6, matrix=Matrix.Translation((0, 0, 3.8)))
    sh = new_mesh_obj("S5_Tyndall_0", bm_sh, col, mat=mats["beam_tea"], smooth=True, location=(-4.4, 2.8, 3.8), cast_shadow=False)
    sh.rotation_euler = (Vector((tx + 0.25, -0.1, 0.25)) - sh.location).to_track_quat("Z", "Y").to_euler()

    # Monumental Right-Side Champagne-Gold & Ivory Closing Editorial Lockup!
    lock = bpy.data.objects.new("S5_Lockup", None)
    col.objects.link(lock)
    lock.location = (0.55, 0.35, 1.18); lock.keyframe_insert("location", frame=1)
    lock.location = (0.55, 0.35, 1.34); lock.keyframe_insert("location", frame=42)
    lock.location = (0.55, 0.35, 1.34); lock.keyframe_insert("location", frame=120)
    set_ease(lock)

    # Golden Anthropic-inspired Geometric Spark Seal
    spiv = bpy.data.objects.new("S5_SealPiv", None)
    col.objects.link(spiv); spiv.parent = lock; spiv.location = (0.18, 0, 0.78)
    spiv.rotation_euler = (math.pi * 0.5, 0, 0); spiv.keyframe_insert("rotation_euler", frame=1)
    spiv.rotation_euler = (math.pi * 0.5, math.radians(36), 0); spiv.keyframe_insert("rotation_euler", frame=120)
    set_ease(spiv)
    bm_sl = bmesh.new()
    for i in range(8):
        bmesh.ops.create_cube(bm_sl, size=1.0, matrix=Matrix.Rotation(math.radians(i * 45), 4, "Z") @ Matrix.Translation((0.10, 0, 0)) @ Matrix.Diagonal((0.13, 0.020, 0.015, 1.0)))
    new_mesh_obj("S5_Seal", bm_sl, col, mat=mats["title_gold"], cast_shadow=False).parent = spiv

    for nm, body, fnt, mt, sz, sp_c, pz in [
        ("S5_Main", "漳  州", fonts["cn_reg"], mats["title_ivory"], 0.78, 1.12, 0.12),
        ("S5_Tag", "山海入画 · 慢品千年", fonts["cn_light"], mats["title_gold"], 0.21, 1.14, -0.34),
        ("S5_EN", "ZHANGZHOU  ·  FUJIAN, CHINA", fonts["en_serif"], mats["title_ivory"], 0.102, 1.10, -0.76),
    ]:
        add_text_3d(col, nm, body, fnt, mt, size=sz, align_x="LEFT", space_char=sp_c, loc=(0, 0, pz), rot=(math.pi * 0.5, 0, 0)).parent = lock

    bm_r5 = bmesh.new()
    bmesh.ops.create_cube(bm_r5, size=1.0)
    r5 = new_mesh_obj("S5_Rule", bm_r5, col, mat=mats["title_bar"], location=(1.02, 0, -0.55), cast_shadow=False)
    r5.parent = lock
    r5.scale = (0.01, 0.01, 0.015); r5.keyframe_insert("scale", frame=10)
    r5.scale = (2.04, 0.01, 0.015); r5.keyframe_insert("scale", frame=48)
    set_ease(r5)

    # Slow Reverent Macro-Cinema Pull-Back Camera (shallow DoF f/2.8 for dreamy bokeh!)
    cam, _ = add_camera(
        sc, col, "Cam_S5", lens=58.0,
        loc_s=(0.15, -7.8, 2.00),
        loc_e=(0.25, -9.2, 2.32),
        tgt_s=(0.05, 0.1, 1.15),
        tgt_e=(0.15, 0.1, 1.22),
        f_end=120, fstop=2.8,
    )
    return sc


def build_all_master_scenes(mats, fonts, engine="CYCLES", samples=32):
    return [
        build_scene1_sunrise(mats, fonts, engine=engine, samples=samples),
        build_scene2_tulou_valley(mats, fonts, engine=engine, samples=samples),
        build_scene3_ancient_city(mats, fonts, engine=engine, samples=samples),
        build_scene4_dongshan_epic(mats, fonts, engine=engine, samples=samples),
        build_scene5_tea_master(mats, fonts, engine=engine, samples=samples),
    ]
