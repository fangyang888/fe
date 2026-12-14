"""Build 5 independent 1920x1080 CCTV-style blockbuster Blender scenes for Zhangzhou."""
import math
import os
import random
import bpy
import bmesh
from mathutils import Vector, Matrix

from cinema_materials import hex_rgba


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


def setup_scene_base(name, frame_end=120, samples=28, exposure=0.0, bloom_thresh=1.1, bloom_str=0.22):
    """Create and configure an independent 1920x1080 EEVEE Next cinema scene with Bloom compositor."""
    scene = bpy.data.scenes.new(name)
    scene.frame_start = 1
    scene.frame_end = frame_end
    scene.render.fps = 24
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    scene.render.resolution_percentage = 100

    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = samples
    scene.eevee.use_raytracing = True
    scene.eevee.use_shadows = True
    scene.eevee.shadow_ray_count = 2
    scene.eevee.shadow_step_count = 8
    scene.eevee.shadow_resolution_scale = 1.0

    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    scene.view_settings.exposure = exposure
    scene.view_settings.gamma = 1.0

    # Blender 5.3 Compositor with Cinema Optical Bloom
    scene.render.use_compositing = True
    ng = bpy.data.node_groups.new(f"Comp_{name}", "CompositorNodeTree")
    scene.compositing_node_group = ng
    ng.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    rl = ng.nodes.new("CompositorNodeRLayers")
    rl.scene = scene
    rl.layer = scene.view_layers[0].name
    rl.location = (-300, 0)
    gl = ng.nodes.new("CompositorNodeGlare")
    gl.location = (40, 0)
    gl.inputs["Type"].default_value = "Bloom"
    gl.inputs["Threshold"].default_value = bloom_thresh
    gl.inputs["Strength"].default_value = bloom_str
    gl.inputs["Size"].default_value = 0.72
    out = ng.nodes.new("NodeGroupOutput")
    out.location = (380, 0)
    ng.links.new(rl.outputs["Image"], gl.inputs["Image"])
    ng.links.new(gl.outputs["Image"], out.inputs["Image"])
    return scene


def setup_physical_sky(scene, sun_elev_deg=12.0, sun_rot_deg=0.0, strength=0.45, air=1.4, ozone=1.2, fog_density=0.0, fog_color="#EEDCC5"):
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
    sky.sun_disc = True
    sky.sun_size = math.radians(2.2)
    sky.sun_intensity = 0.95
    sky.sun_elevation = math.radians(sun_elev_deg)
    sky.sun_rotation = math.radians(sun_rot_deg)
    sky.air_density = air
    sky.ozone_density = ozone

    l.new(sky.outputs["Color"], bg.inputs["Color"])
    l.new(bg.outputs["Background"], out.inputs["Surface"])
    # NOTE: Never attach infinite World VolumeScatter in EEVEE (extinguishes sky & sun!).
    # Atmospheric haze is created cleanly with bounded volumetric/mist planes instead.
    return world


def setup_dark_world(scene, color_hex="#0C0A09", strength=0.15):
    world = bpy.data.worlds.new(f"World_{scene.name}")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    bg = nt.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = hex_rgba(color_hex)
        bg.inputs["Strength"].default_value = strength
    return world


def add_sun_light(col, name, elev_deg, azim_deg, energy=5.0, color=(1.0, 0.88, 0.72), angle_deg=1.8):
    ld = bpy.data.lights.new(name, type="SUN")
    ld.energy = energy
    ld.color = color
    ld.angle = math.radians(angle_deg)
    lo = bpy.data.objects.new(name, ld)
    col.objects.link(lo)
    # Point sun from (elev, azim) toward origin
    el = math.radians(elev_deg)
    az = math.radians(azim_deg)
    src = Vector((math.cos(el) * math.sin(az), math.cos(el) * math.cos(az), math.sin(el)))
    lo.rotation_euler = (-src).to_track_quat("-Z", "Y").to_euler()
    return lo


def add_camera(scene, col, name, lens, loc_s, loc_e, tgt_s, tgt_e, f_end=120, fstop=5.6):
    tgt = bpy.data.objects.new(f"{name}_Tgt", None)
    col.objects.link(tgt)
    tgt.location = tgt_s
    tgt.keyframe_insert("location", frame=1)
    tgt.location = tgt_e
    tgt.keyframe_insert("location", frame=f_end)
    set_ease(tgt)

    cd = bpy.data.cameras.new(name)
    cd.lens = lens
    cd.sensor_width = 36.0
    cd.clip_start = 0.05
    cd.clip_end = 1000.0
    cd.dof.use_dof = True
    cd.dof.focus_object = tgt
    cd.dof.aperture_fstop = fstop

    cam = bpy.data.objects.new(name, cd)
    col.objects.link(cam)
    cam.location = loc_s
    cam.keyframe_insert("location", frame=1)
    cam.location = loc_e
    cam.keyframe_insert("location", frame=f_end)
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


def add_cinema_hud(col, cam, fonts, mats, tag, title_cn, sub_en, align_x="LEFT", margin_x=0.86, margin_y=0.73, dark_text=False, f_end=120):
    """Crisp CCTV x Anthropic editorial typography locked safely inside the 16:9 cinema frustum."""
    depth = 3.2
    half_w = depth * 18.0 / cam.data.lens
    half_h = half_w * 9.0 / 16.0
    u = half_h

    px = -margin_x * half_w if align_x == "LEFT" else (margin_x * half_w if align_x == "RIGHT" else 0.0)
    py = margin_y * half_h

    root = bpy.data.objects.new(f"HUD_{cam.name}", None)
    col.objects.link(root)
    root.parent = cam
    root.location = (px, py - 0.05 * u, -depth)
    root.keyframe_insert("location", frame=1)
    root.location = (px, py, -depth)
    root.keyframe_insert("location", frame=24)
    root.location = (px, py, -depth)
    root.keyframe_insert("location", frame=f_end)
    set_ease(root)

    mat_main = mats["title_ink"] if dark_text else mats["title_ivory"]
    mat_tag = mats["title_gold"] if not dark_text else mats["terracotta_tile"]
    mat_sub = mats["title_ivory"] if not dark_text else mats["title_ink"]

    t1 = add_text_3d(col, f"{cam.name}_Tag", tag, fonts["cn_reg"], mat_tag, size=0.072 * u, align_x=align_x, space_char=1.22, loc=(0, 0.14 * u, 0))
    t2 = add_text_3d(col, f"{cam.name}_CN", title_cn, fonts["cn_reg"], mat_main, size=0.142 * u, align_x=align_x, space_char=1.10, loc=(0, 0.0, 0))
    t3 = add_text_3d(col, f"{cam.name}_EN", sub_en, fonts["en_serif"], mat_sub, size=0.044 * u, align_x=align_x, space_char=1.15, loc=(0, -0.125 * u, 0))
    for t in (t1, t2, t3):
        t.parent = root

    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bw = 0.48 * u
    bx = bw * 0.5 if align_x == "LEFT" else (-bw * 0.5 if align_x == "RIGHT" else 0.0)
    bar = new_mesh_obj(f"{cam.name}_Bar", bm, col, mat=mats["title_shadow_bar"], location=(bx, -0.072 * u, 0), cast_shadow=False)
    bar.parent = root
    bar.scale = (0.001, 0.006 * u, 0.001)
    bar.keyframe_insert("scale", frame=1)
    bar.scale = (bw, 0.006 * u, 0.001)
    bar.keyframe_insert("scale", frame=26)
    set_ease(bar)
    return root


def create_hollow_cyl_bm(r_out, r_in, h, segs=48, z0=0.0):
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


def create_lathe_bm(profile_rz, segs=56):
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


def make_pine_tree_mesh(name, mats):
    """Create a realistic multi-tier Fujian pine tree mesh (reused via instancing!)."""
    bm = bmesh.new()
    # 4 layered organic jagged conifer tiers
    tiers = [
        (0.55, 1.35, 0.68, 0.05),
        (1.05, 1.15, 0.56, 0.04),
        (1.52, 0.95, 0.42, 0.03),
        (1.92, 0.78, 0.28, 0.01),
    ]
    for z0, h, r1, r2 in tiers:
        m = Matrix.Translation((0, 0, z0 + h * 0.5))
        bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=9, radius1=r1, radius2=r2, depth=h, matrix=m)
    rng = random.Random(77)
    for v in bm.verts:
        if v.co.z > 0.4:
            v.co.x += rng.uniform(-0.07, 0.07)
            v.co.y += rng.uniform(-0.07, 0.07)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(mats["pine_foliage"])
    return mesh


def make_broadleaf_mesh(name, mats):
    bm = bmesh.new()
    for dx, dy, dz, r in [(0, 0, 1.25, 0.72), (0.42, 0.2, 1.05, 0.52), (-0.38, 0.18, 1.1, 0.50), (0.1, -0.4, 1.0, 0.48)]:
        bmesh.ops.create_icosphere(bm, subdivisions=2, radius=r, matrix=Matrix.Translation((dx, dy, dz)))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    for p in mesh.polygons:
        p.use_smooth = True
    mesh.materials.append(mats["bamboo_foliage"])
    return mesh


def fbm2(x, y):
    return (
        0.52 * math.sin(x * 0.055 + 0.4) * math.cos(y * 0.048 - 0.3)
        + 0.28 * math.sin(x * 0.12 - y * 0.09 + 1.1)
        + 0.15 * math.cos(x * 0.23 + y * 0.19 - 0.7)
        + 0.08 * math.sin(x * 0.47 - y * 0.38)
    )


# =============================================================================
# SCENE 1: EPIC FUJIAN MOUNTAIN SUNRISE & SEA OF CLOUDS (序 · 山海云起)
# =============================================================================
def build_scene1_sunrise(mats, fonts, samples=28):
    sc = setup_scene_base("Scene_Act1_Sunrise", frame_end=120, samples=samples, exposure=-1.05, bloom_thresh=0.95, bloom_str=0.34)
    col = sc.collection
    setup_physical_sky(sc, sun_elev_deg=2.4, sun_rot_deg=180.0, strength=0.48, air=2.1, ozone=2.2)
    add_sun_light(col, "S1_Sun", elev_deg=5.5, azim_deg=180.0, energy=5.2, color=(1.0, 0.62, 0.30), angle_deg=2.2)

    # 3 Dramatic Layered Mountain Ranges receding into the golden sunrise cloud sea!
    def build_mountain_range(name, y_center, width, depth, h_scale, valley_cut=True, seed=0):
        nx, ny = 88, 36
        bm = bmesh.new()
        grid = []
        for iy in range(ny + 1):
            ty = iy / ny
            y = y_center + (ty - 0.5) * depth
            env_y = math.sin(math.pi * ty) ** 0.75
            row = []
            for ix in range(nx + 1):
                tx = ix / nx
                x = (tx - 0.5) * width
                # Dramatic V-valley opening in center so golden sunrise pours straight through!
                v_factor = (0.28 + 0.85 * min(1.0, abs(x) / (width * 0.24))) if valley_cut else (0.65 + 0.45 * abs(math.sin(x * 0.04 + seed)))
                n_val = 0.55 + 0.55 * fbm2(x + seed * 17.0, y - seed * 11.0)
                ridge = abs(math.sin(x * 0.032 + seed) * math.cos(y * 0.045))
                z = max(-2.0, h_scale * env_y * v_factor * (0.45 + 0.65 * n_val + 0.35 * ridge))
                row.append(bm.verts.new((x, y, z)))
            grid.append(row)
        for iy in range(ny):
            for ix in range(nx):
                bm.faces.new((grid[iy][ix], grid[iy][ix + 1], grid[iy + 1][ix + 1], grid[iy + 1][ix]))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        return new_mesh_obj(name, bm, col, mat=mats["mountain_sunrise"], smooth=True)

    # Foreground framing ridges (left/right silhouette framing)
    build_mountain_range("S1_Mtn_Fore", y_center=30.0, width=110.0, depth=38.0, h_scale=17.5, valley_cut=True, seed=1)
    # Midground dramatic Fujian peaks
    build_mountain_range("S1_Mtn_Mid", y_center=85.0, width=190.0, depth=56.0, h_scale=25.0, valley_cut=True, seed=4)
    # Far misty mountain horizon
    build_mountain_range("S1_Mtn_Far", y_center=155.0, width=280.0, depth=70.0, h_scale=32.0, valley_cut=False, seed=9)

    # Dense pine forest silhouettes along foreground ridges for epic CCTV scale!
    pine_mesh = make_pine_tree_mesh("S1_PineMesh", mats)
    rng = random.Random(101)
    for _ in range(280):
        side = -1.0 if rng.random() < 0.5 else 1.0
        px = side * rng.uniform(11.0, 44.0)
        py = rng.uniform(16.0, 46.0)
        env_y = math.sin(math.pi * max(0.05, min(0.95, (py - 11.0) / 38.0))) ** 0.75
        v_factor = 0.28 + 0.85 * min(1.0, abs(px) / 26.4)
        n_val = 0.55 + 0.55 * fbm2(px + 17.0, py - 11.0)
        ridge = abs(math.sin(px * 0.032 + 1) * math.cos(py * 0.045))
        pz = 17.5 * env_y * v_factor * (0.45 + 0.65 * n_val + 0.35 * ridge) - 0.30
        to = bpy.data.objects.new("S1_Pine", pine_mesh)
        col.objects.link(to)
        sc_t = rng.uniform(0.45, 0.88)
        to.location = (px, py, pz)
        to.scale = (sc_t, sc_t, sc_t * rng.uniform(0.9, 1.25))
        to.rotation_euler = (0, 0, rng.uniform(0, 6.28))

    # Multi-layered Glowing Golden Cloud Sea (云海) flowing through the valley!
    for idx, (yc, zc, sx, sy) in enumerate([(44, 6.2, 120, 46), (78, 8.0, 170, 62), (120, 9.8, 220, 74)]):
        bm_c = bmesh.new()
        bmesh.ops.create_grid(bm_c, x_segments=24, y_segments=12, size=0.5)
        for v in bm_c.verts:
            v.co.x *= sx
            v.co.y *= sy
            v.co.z = 1.4 * math.sin(v.co.x * 0.08 + idx) * math.cos(v.co.y * 0.09)
        cl = new_mesh_obj(f"S1_CloudSea_{idx}", bm_c, col, mat=mats["cloud_sunrise"], smooth=True, location=(0, yc, zc), cast_shadow=False)
        cl.location = (-3.5 * (idx + 1), yc, zc)
        cl.keyframe_insert("location", frame=1)
        cl.location = (3.5 * (idx + 1), yc, zc)
        cl.keyframe_insert("location", frame=120)
        set_ease(cl)

    # Epic Aerial Drone Push-in Camera
    cam, _ = add_camera(
        sc, col, "Cam_S1", lens=36.0,
        loc_s=(0.0, -4.0, 17.2),
        loc_e=(0.0, 14.0, 15.6),
        tgt_s=(0.0, 95.0, 14.8),
        tgt_e=(0.0, 110.0, 15.2),
        f_end=120, fstop=8.0,
    )

    # Monumental Centered CCTV Opening Title Floating in the Glowing Golden Sky!
    depth = 4.0
    half_h = (depth * 18.0 / cam.data.lens) * (9.0 / 16.0)
    u = half_h
    t_root = bpy.data.objects.new("S1_TitleRoot", None)
    col.objects.link(t_root)
    t_root.parent = cam
    t_root.location = (0, 0.14 * u, -depth)
    t_root.keyframe_insert("location", frame=1)
    t_root.location = (0, 0.22 * u, -depth)
    t_root.keyframe_insert("location", frame=45)
    t_root.location = (0, 0.22 * u, -depth)
    t_root.keyframe_insert("location", frame=120)
    set_ease(t_root)

    for nm, body, fnt, mt, sz, sp, py in [
        ("S1_T_Eyebrow", "中 国  ·  福 建", fonts["cn_light"], mats["title_gold"], 0.072 * u, 1.38, 0.26 * u),
        ("S1_T_Main", "漳   州", fonts["cn_reg"], mats["title_ivory"], 0.34 * u, 1.15, 0.04 * u),
        ("S1_T_Sub", "山 海 交 响  ·  千 年 闽 南", fonts["cn_light"], mats["title_ivory"], 0.095 * u, 1.24, -0.22 * u),
        ("S1_T_EN", "ZHANGZHOU  ·  WHERE MOUNTAINS MEET THE SEA", fonts["en_serif"], mats["title_gold"], 0.044 * u, 1.16, -0.34 * u),
    ]:
        t = add_text_3d(col, nm, body, fnt, mt, size=sz, align_x="CENTER", space_char=sp, loc=(0, py, 0))
        t.parent = t_root

    bm_b = bmesh.new()
    bmesh.ops.create_cube(bm_b, size=1.0)
    bar = new_mesh_obj("S1_RuleBar", bm_b, col, mat=mats["title_shadow_bar"], location=(0, -0.125 * u, 0), cast_shadow=False)
    bar.parent = t_root
    bar.scale = (0.001, 0.006 * u, 0.001)
    bar.keyframe_insert("scale", frame=10)
    bar.scale = (0.95 * u, 0.006 * u, 0.001)
    bar.keyframe_insert("scale", frame=48)
    set_ease(bar)
    return sc


# =============================================================================
# SCENE 2: TIANLUOKENG TULOU — CCTV 《航拍中国》 AERIAL VALLEY MORNING MIST
# =============================================================================
def _tulou_ground_z(x, y):
    """Smooth realistic terraced Fujian valley bowl with gentle central plateau for Tianluokeng."""
    r = math.hypot(x, y)
    # Gentle hillside rise toward back (+Y) and surrounding amphitheater ridges
    base_slope = 0.08 * y + 0.0048 * (r ** 2) * (0.45 + 0.55 * (1.0 if y > -5 else 0.35))
    undul = 2.4 * fbm2(x * 1.4, y * 1.4) * min(1.0, max(0.0, (r - 8.5) / 14.0))
    # Subtle stepped tea terraces outside the immediate Tulou pads!
    raw_z = base_slope + undul
    if 8.0 < r < 34.0:
        step = 1.15
        q = raw_z / step
        frac = q - math.floor(q)
        smooth_step = math.floor(q) + (0.5 - 0.5 * math.cos(math.pi * min(1.0, frac * 2.2)))
        raw_z = 0.65 * raw_z + 0.35 * (smooth_step * step)
    # Flatten immediate building plateau gently around center
    if r < 9.5:
        raw_z = 0.25 * raw_z + 0.05 * y
    return raw_z


def _build_cinema_round_tulou(col, name, radius, height, mats, oval=(1.0, 1.0), segs=56):
    root = bpy.data.objects.new(name, None)
    col.objects.link(root)
    wt = radius * 0.25
    r_in = radius - wt

    # Mossy granite stone foundation extending deep into sloped mountain terrain!
    base = new_mesh_obj(f"{name}_Base", create_hollow_cyl_bm(radius + 0.14, r_in - 0.05, 2.2, segs, z0=-1.6), col, mat=mats["aged_granite"], smooth=True)
    base.parent = root

    # Stratified weathered Rammed Earth exterior cylinder
    wall = new_mesh_obj(f"{name}_Wall", create_hollow_cyl_bm(radius, r_in, height, segs, z0=0.6), col, mat=mats["rammed_earth"], smooth=True)
    wall.parent = root

    # Courtyard floor + central Ancestral Pavilion + warm glowing inner life
    bm_fl = bmesh.new()
    bmesh.ops.create_cone(bm_fl, cap_ends=True, cap_tris=False, segments=segs, radius1=r_in + 0.05, radius2=r_in + 0.05, depth=0.6)
    fl = new_mesh_obj(f"{name}_Floor", bm_fl, col, mat=mats["aged_granite"], smooth=True, location=(0, 0, 0.3))
    fl.parent = root

    for frac in (0.34, 0.66):
        bal = new_mesh_obj(f"{name}_Bal_{frac:.2f}", create_hollow_cyl_bm(r_in + 0.02, r_in - 0.22, 0.14, segs, z0=0.6 + height * frac), col, mat=mats["dark_timber"], smooth=True)
        bal.parent = root

    # Ancestral Hall inside courtyard
    hr = r_in * 0.44
    bm_h = bmesh.new()
    bmesh.ops.create_cone(bm_h, cap_ends=True, cap_tris=False, segments=20, radius1=hr, radius2=hr, depth=height * 0.36)
    hall = new_mesh_obj(f"{name}_Hall", bm_h, col, mat=mats["rammed_earth"], smooth=True, location=(0, 0, 0.6 + height * 0.18))
    hall.parent = root

    bm_hr = bmesh.new()
    bmesh.ops.create_cone(bm_hr, cap_ends=True, cap_tris=False, segments=20, radius1=hr * 1.32, radius2=0.08, depth=0.55)
    hroof = new_mesh_obj(f"{name}_HRoof", bm_hr, col, mat=mats["dark_chinese_tile"], smooth=True, location=(0, 0, 0.6 + height * 0.36 + 0.26))
    hroof.parent = root

    # Warm glowing interior courtyard windows + exterior defensive window array
    num_w = max(20, int(radius * 9))
    bm_wf, bm_wg = bmesh.new(), bmesh.new()
    rng = random.Random(hash(name) & 0xFFFF)
    for row_f in (0.55, 0.78):
        wz = 0.6 + height * row_f
        for i in range(num_w):
            a = 2.0 * math.pi * i / num_w
            cx, cy = (radius + 0.015) * math.cos(a), (radius + 0.015) * math.sin(a)
            m = Matrix.Translation((cx, cy, wz)) @ Matrix.Rotation(a, 4, "Z") @ Matrix.Diagonal((0.08, 0.16, 0.20, 1.0))
            bmesh.ops.create_cube(bm_wf, size=1.0, matrix=m)
            if rng.random() < 0.35:
                mg = Matrix.Translation(((radius + 0.03) * math.cos(a), (radius + 0.03) * math.sin(a), wz)) @ Matrix.Rotation(a, 4, "Z") @ Matrix.Diagonal((0.05, 0.11, 0.14, 1.0))
                bmesh.ops.create_cube(bm_wg, size=1.0, matrix=mg)
    new_mesh_obj(f"{name}_WinFrame", bm_wf, col, mat=mats["dark_timber"]).parent = root
    new_mesh_obj(f"{name}_WinGlow", bm_wg, col, mat=mats["warm_window"]).parent = root

    # Sweeping Authentic Dark Chinese Tiled Roof with overhanging timber eaves & radial tile ribs
    ze = 0.6 + height - 0.06
    zr = ze + 0.68
    ro, ri, rm = radius + 0.58, r_in - 0.36, (radius + r_in) * 0.5 + 0.04
    bm_rf = bmesh.new()
    specs = [(ro, ze - 0.10), (ro, ze), (rm, zr), (ri, ze), (ri, ze - 0.10), (rm, zr - 0.14)]
    rings = [[bm_rf.verts.new((rr * math.cos(2 * math.pi * i / segs), rr * math.sin(2 * math.pi * i / segs), zz)) for i in range(segs)] for rr, zz in specs]
    for k in range(len(rings)):
        r0, r1 = rings[k], rings[(k + 1) % len(rings)]
        for i in range(segs):
            ni = (i + 1) % segs
            bm_rf.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
    bmesh.ops.recalc_face_normals(bm_rf, faces=bm_rf.faces)
    new_mesh_obj(f"{name}_Roof", bm_rf, col, mat=mats["dark_chinese_tile"], smooth=True).parent = root

    # Subtle radial tile ridges & terracotta crown ring
    bm_ribs = bmesh.new()
    for i in range(44):
        a = 2.0 * math.pi * i / 44
        p0 = Vector((rm * math.cos(a), rm * math.sin(a), zr + 0.02))
        p1 = Vector((ro * math.cos(a), ro * math.sin(a), ze + 0.02))
        vec = p1 - p0
        rot = vec.to_track_quat("X", "Z").to_matrix().to_4x4()
        bmesh.ops.create_cube(bm_ribs, size=1.0, matrix=Matrix.Translation((p0 + p1) * 0.5) @ rot @ Matrix.Diagonal((vec.length, 0.05, 0.04, 1.0)))
    new_mesh_obj(f"{name}_Ribs", bm_ribs, col, mat=mats["tulou_rib"]).parent = root

    # Warm courtyard light
    pl = bpy.data.lights.new(f"{name}_Glow", type="POINT")
    pl.energy = 1400
    pl.color = (1.0, 0.72, 0.35)
    pl.shadow_soft_size = 1.2
    plo = bpy.data.objects.new(f"{name}_Glow", pl)
    col.objects.link(plo)
    plo.location = (0, 0, height * 0.55)
    plo.parent = root

    root.scale = (oval[0], oval[1], 1.0)
    return root


def _build_cinema_square_tulou(col, name, hs, height, mats):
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

    new_mesh_obj(f"{name}_Base", sq_ring(hs + 0.14, hi - 0.05, -1.6, 2.2), col, mat=mats["aged_granite"]).parent = root
    w = new_mesh_obj(f"{name}_Wall", sq_ring(hs, hi, 0.6, height), col, mat=mats["rammed_earth"])
    add_bevel(w, 0.06, 2)
    w.parent = root

    # Windows
    bm_wf, bm_wg = bmesh.new(), bmesh.new()
    rng = random.Random(202)
    for row_f in (0.52, 0.76):
        wz = 0.6 + height * row_f
        for side in range(4):
            ang = side * math.pi * 0.5
            for k in range(-3, 4):
                off = k * (hs * 0.24)
                loc_m = Matrix.Rotation(ang, 4, "Z") @ Matrix.Translation((hs + 0.015, off, wz))
                bmesh.ops.create_cube(bm_wf, size=1.0, matrix=loc_m @ Matrix.Diagonal((0.08, 0.16, 0.20, 1.0)))
                if rng.random() < 0.4:
                    loc_g = Matrix.Rotation(ang, 4, "Z") @ Matrix.Translation((hs + 0.03, off, wz))
                    bmesh.ops.create_cube(bm_wg, size=1.0, matrix=loc_g @ Matrix.Diagonal((0.05, 0.11, 0.14, 1.0)))
    new_mesh_obj(f"{name}_WF", bm_wf, col, mat=mats["dark_timber"]).parent = root
    new_mesh_obj(f"{name}_WG", bm_wg, col, mat=mats["warm_window"]).parent = root

    # Pitched 4-sided Chinese roof
    ze = 0.6 + height - 0.05
    zr = ze + 0.78
    ho, hi_r, hm = hs + 0.55, hi - 0.30, (hs + hi) * 0.5 + 0.04
    bm_rf = bmesh.new()
    specs = [(ho, ze - 0.10), (ho, ze), (hm, zr), (hi_r, ze), (hi_r, ze - 0.10), (hm, zr - 0.14)]
    rings = [[bm_rf.verts.new((sx * s, sy * s, z)) for sx, sy in [(-1, -1), (1, -1), (1, 1), (-1, 1)]] for s, z in specs]
    for k in range(len(rings)):
        r0, r1 = rings[k], rings[(k + 1) % len(rings)]
        for i in range(4):
            ni = (i + 1) % 4
            bm_rf.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
    bmesh.ops.recalc_face_normals(bm_rf, faces=bm_rf.faces)
    rf = new_mesh_obj(f"{name}_Roof", bm_rf, col, mat=mats["dark_chinese_tile"])
    add_bevel(rf, 0.04, 2)
    rf.parent = root

    pl = bpy.data.lights.new(f"{name}_Glow", type="POINT")
    pl.energy = 1600
    pl.color = (1.0, 0.72, 0.35)
    plo = bpy.data.objects.new(f"{name}_Glow", pl)
    col.objects.link(plo)
    plo.location = (0, 0, height * 0.5)
    plo.parent = root
    return root


def build_scene2_tulou_valley(mats, fonts, samples=28):
    sc = setup_scene_base("Scene_Act2_Tulou", frame_end=120, samples=samples, exposure=-0.85, bloom_thresh=1.0, bloom_str=0.24)
    col = sc.collection
    setup_physical_sky(sc, sun_elev_deg=9.5, sun_rot_deg=-58.0, strength=0.45, air=1.7, ozone=1.5)
    add_sun_light(col, "S2_Sun", elev_deg=13.5, azim_deg=-58.0, energy=5.8, color=(1.0, 0.82, 0.58), angle_deg=1.6)

    # Full Continuous 150m x 150m Sculpted Terraced Fujian Valley Terrain!
    nx, ny = 96, 96
    bm_ter = bmesh.new()
    grid = []
    for iy in range(ny + 1):
        y = -65.0 + 145.0 * (iy / ny)
        row = []
        for ix in range(nx + 1):
            x = -75.0 + 150.0 * (ix / nx)
            row.append(bm_ter.verts.new((x, y, _tulou_ground_z(x, y))))
        grid.append(row)
    for iy in range(ny):
        for ix in range(nx):
            bm_ter.faces.new((grid[iy][ix], grid[iy][ix + 1], grid[iy + 1][ix + 1], grid[iy + 1][ix]))
    bmesh.ops.recalc_face_normals(bm_ter, faces=bm_ter.faces)
    new_mesh_obj("S2_ValleyTerrain", bm_ter, col, mat=mats["mountain_valley"], smooth=True)

    # Tianluokeng "Four Dishes and One Soup" nestled organically into the terraced hillside!
    tulou_specs = [
        ("sq", "S2_Buyun", (0.0, 1.0), 1.95, 2.85, (1.0, 1.0)),
        ("rd", "S2_Zhenchang", (-5.0, 4.0), 2.25, 2.65, (1.0, 1.0)),
        ("rd", "S2_Ruiyun", (5.1, 3.8), 2.20, 2.60, (1.0, 1.0)),
        ("rd", "S2_Hechang", (4.4, -3.5), 2.30, 2.75, (1.0, 1.0)),
        ("rd", "S2_Wenchang", (-4.8, -3.3), 2.15, 2.55, (1.24, 0.86)),
    ]
    tulou_pads = [(x, y, rad + 1.6) for _, _, (x, y), rad, _, _ in tulou_specs]
    for kind, nm, (tx, ty), rad, h, ov in tulou_specs:
        gz = _tulou_ground_z(tx, ty)
        t = _build_cinema_square_tulou(col, nm, rad, h, mats) if kind == "sq" else _build_cinema_round_tulou(col, nm, rad, h, mats, oval=ov)
        t.location = (tx, ty, gz - 0.25)

    # 480 Finely-Scaled Clustered Pines & Bamboo covering the terraced Fujian valley & mountain backdrop!
    pine_m = make_pine_tree_mesh("S2_PineMesh", mats)
    leaf_m = make_broadleaf_mesh("S2_BambooMesh", mats)
    rng = random.Random(303)
    for _ in range(480):
        tx = rng.uniform(-56.0, 56.0)
        ty = rng.uniform(-22.0, 72.0)
        if any(math.hypot(tx - px, ty - py) < pr for px, py, pr in tulou_pads):
            continue
        if -16.0 < tx < 10.0 and -28.0 < ty < -9.5:
            continue
        tz = _tulou_ground_z(tx, ty) - 0.15
        use_pine = rng.random() < 0.62
        to = bpy.data.objects.new("S2_Tree", pine_m if use_pine else leaf_m)
        col.objects.link(to)
        s = rng.uniform(0.45, 0.95)
        to.location = (tx, ty, tz)
        to.scale = (s, s, s * rng.uniform(0.85, 1.25))
        to.rotation_euler = (0, 0, rng.uniform(0, 6.28))

    # Distant Towering Fujian Mountain Silhouette Range behind the Tulou valley for epic horizon depth!
    bm_bg = bmesh.new()
    gx, gy = 64, 24
    g_bg = []
    for iy in range(gy + 1):
        ty_ = iy / gy
        y_ = 78.0 + ty_ * 90.0
        ey = math.sin(math.pi * ty_) ** 0.7
        row = []
        for ix in range(gx + 1):
            x_ = -140.0 + 280.0 * (ix / gx)
            z_ = 8.0 + 34.0 * ey * (0.45 + 0.55 * abs(math.sin(x_ * 0.028 + 0.6)) + 0.35 * fbm2(x_ * 0.7, y_ * 0.7))
            row.append(bm_bg.verts.new((x_, y_, z_)))
        g_bg.append(row)
    for iy in range(gy):
        for ix in range(gx):
            bm_bg.faces.new((g_bg[iy][ix], g_bg[iy][ix + 1], g_bg[iy + 1][ix + 1], g_bg[iy + 1][ix]))
    bmesh.ops.recalc_face_normals(bm_bg, faces=bm_bg.faces)
    new_mesh_obj("S2_FarMountains", bm_bg, col, mat=mats["mountain_sunrise"], smooth=True)

    # Drifting Silky Morning Mountain Mist Layers floating across the back valley ridges!
    for idx, (yc, zc, sx, sy) in enumerate([(24.0, 5.2, 110, 34), (56.0, 12.5, 170, 54)]):
        bm_m = bmesh.new()
        bmesh.ops.create_grid(bm_m, x_segments=16, y_segments=8, size=0.5)
        for v in bm_m.verts:
            v.co.x *= sx
            v.co.y *= sy
            v.co.z = 0.8 * math.sin(v.co.x * 0.1 + idx)
        mo = new_mesh_obj(f"S2_Mist_{idx}", bm_m, col, mat=mats["mist_valley"], smooth=True, location=(-4.0, yc, zc), cast_shadow=False)
        mo.keyframe_insert("location", frame=1)
        mo.location = (4.0, yc, zc)
        mo.keyframe_insert("location", frame=120)
        set_ease(mo)

    # Sweeping CCTV 《航拍中国》 Drone Arc Camera (framed with distant misty peaks & golden morning sky!)
    cam, _ = add_camera(
        sc, col, "Cam_S2", lens=38.0,
        loc_s=(-14.8, -24.0, 11.4),
        loc_e=(9.8, -22.5, 9.6),
        tgt_s=(0.0, 4.5, 3.6),
        tgt_e=(0.4, 5.5, 3.5),
        f_end=120, fstop=8.0,
    )
    add_cinema_hud(
        col, cam, fonts, mats,
        tag="01 · 南靖土楼",
        title_cn="夯土成圆，围合百年烟火",
        sub_en="TIANLUOKENG TULOU  ·  UNESCO WORLD HERITAGE",
        align_x="LEFT", margin_x=0.87, margin_y=0.73, dark_text=False, f_end=120,
    )
    return sc


# =============================================================================
# SCENE 3: ZHANGZHOU ANCIENT CITY — BLUE-HOUR TWILIGHT ARCHWAY & WET LANTERNS
# =============================================================================
def _build_swallowtail_roof_cinema(col, name, span_x, depth_y, z_base, mats, origin, rot_z=0.0):
    root = bpy.data.objects.new(name, None)
    col.objects.link(root)
    root.location = (origin[0], origin[1], z_base)
    root.rotation_euler = (0, 0, rot_z)

    nx, ny = 28, 12
    bm = bmesh.new()
    hx, hy = span_x * 0.5, depth_y * 0.5
    rh = 1.45

    def rz(u, v):
        return rh * ((1.0 - abs(v)) ** 1.32) + 0.34 * (u ** 2) * (1.0 - 0.5 * abs(v)) + 0.16 * (u ** 2) * (abs(v) ** 1.6)

    top_g, bot_g = [], []
    for ix in range(nx + 1):
        u = -1.0 + 2.0 * (ix / nx)
        rt, rb = [], []
        for iy in range(ny + 1):
            v = -1.0 + 2.0 * (iy / ny)
            z = rz(u, v)
            rt.append(bm.verts.new((u * hx, v * hy, z)))
            rb.append(bm.verts.new((u * hx, v * hy, z - 0.12)))
        top_g.append(rt); bot_g.append(rb)
    for ix in range(nx):
        for iy in range(ny):
            bm.faces.new((top_g[ix][iy], top_g[ix + 1][iy], top_g[ix + 1][iy + 1], top_g[ix][iy + 1]))
            bm.faces.new((bot_g[ix][iy], bot_g[ix][iy + 1], bot_g[ix + 1][iy + 1], bot_g[ix + 1][iy]))
    for ix in range(nx):
        bm.faces.new((top_g[ix][0], bot_g[ix][0], bot_g[ix + 1][0], top_g[ix + 1][0]))
        bm.faces.new((top_g[ix][ny], top_g[ix + 1][ny], bot_g[ix + 1][ny], bot_g[ix][ny]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    new_mesh_obj(f"{name}_Shell", bm, col, mat=mats["terracotta_tile"], smooth=True).parent = root

    # Sweeping bifurcated Swallowtail Main Ridge (燕尾脊)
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
            z = rz(1.0, 0.0) + 0.14 + 0.62 * (ex ** 1.65)
            rw, rht = 0.10 * (1.0 - 0.65 * ex), 0.15 * (1.0 - 0.60 * ex)
        rings.append([
            bm_r.verts.new((x, -rw, z - rht * 0.6)),
            bm_r.verts.new((x, rw, z - rht * 0.6)),
            bm_r.verts.new((x, rw * 0.65, z + rht)),
            bm_r.verts.new((x, -rw * 0.65, z + rht)),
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
                fx = bx + end_s * (0.55 * ft)
                fy = fk * (0.04 + 0.25 * (ft ** 1.3))
                fz = bz + 0.65 * (ft ** 1.5)
                rw, rht = 0.05 * (1.0 - 0.72 * ft), 0.065 * (1.0 - 0.70 * ft)
                fr.append([
                    bm_r.verts.new((fx, fy - rw, fz - rht)),
                    bm_r.verts.new((fx, fy + rw, fz - rht)),
                    bm_r.verts.new((fx, fy + rw * 0.6, fz + rht)),
                    bm_r.verts.new((fx, fy - rw * 0.6, fz + rht)),
                ])
            for k in range(len(fr) - 1):
                r0, r1 = fr[k], fr[k + 1]
                for j in range(4):
                    nj = (j + 1) % 4
                    bm_r.faces.new((r0[j], r1[j], r1[nj], r0[nj]))
    bmesh.ops.recalc_face_normals(bm_r, faces=bm_r.faces)
    new_mesh_obj(f"{name}_Ridge", bm_r, col, mat=mats["carved_stone"], smooth=True).parent = root
    return root


def _build_stone_archway(col, origin, mats):
    """Monumental Zhangzhou Ancient City Carved Stone Archway (漳州石牌坊)."""
    root = bpy.data.objects.new("S3_StoneArchway", None)
    col.objects.link(root)
    root.location = origin

    # 4 Carved Granite Pillars + Drum Stone Bases (抱鼓石)
    pillar_xs = [-3.3, -1.25, 1.25, 3.3]
    for idx, px in enumerate(pillar_xs):
        h = 5.45 if abs(px) < 2.0 else 4.55
        bm_p = bmesh.new()
        bmesh.ops.create_cube(bm_p, size=1.0, matrix=Matrix.Translation((0, 0, h * 0.5)) @ Matrix.Diagonal((0.40, 0.40, h, 1.0)))
        # Base plinth & drum blocks front/back
        bmesh.ops.create_cube(bm_p, size=1.0, matrix=Matrix.Translation((0, 0, 0.35)) @ Matrix.Diagonal((0.64, 0.92, 0.70, 1.0)))
        po = new_mesh_obj(f"S3_ArchPillar_{idx}", bm_p, col, mat=mats["carved_stone"], location=(px, 0, 0))
        add_bevel(po, 0.025, 2)
        po.parent = root

    # Horizontal Carved Stone Lintels (额枋) & Imperial Plaque Frame
    beams = [
        (0.0, 3.65, 2.9, 0.44, 0.38),
        (0.0, 4.30, 2.9, 0.46, 0.44),
        (0.0, 4.95, 2.6, 0.40, 0.32),
        (-2.28, 3.15, 2.35, 0.40, 0.34),
        (-2.28, 3.72, 2.35, 0.42, 0.38),
        (2.28, 3.15, 2.35, 0.40, 0.34),
        (2.28, 3.72, 2.35, 0.42, 0.38),
    ]
    for idx, (bx, bz, bw, bd, bh) in enumerate(beams):
        bm_b = bmesh.new()
        bmesh.ops.create_cube(bm_b, size=1.0, matrix=Matrix.Diagonal((bw, bd, bh, 1.0)))
        bo = new_mesh_obj(f"S3_ArchBeam_{idx}", bm_b, col, mat=mats["carved_stone"], location=(bx, 0, bz))
        add_bevel(bo, 0.02, 2)
        bo.parent = root

    # Central Golden-Edged Vertical Plaque ("闽南名邦")
    bm_pl = bmesh.new()
    bmesh.ops.create_cube(bm_pl, size=1.0, matrix=Matrix.Diagonal((0.72, 0.24, 1.15, 1.0)))
    plq = new_mesh_obj("S3_ArchPlaque", bm_pl, col, mat=mats["dark_timber"], location=(0, 0, 4.58))
    add_bevel(plq, 0.02, 2)
    plq.parent = root

    # 3-Tier Upturned Curved Chinese Stone Eaves (重檐翘角!)
    _build_swallowtail_roof_cinema(col, "S3_ArchRoof_Top", span_x=3.45, depth_y=1.45, z_base=5.22, mats=mats, origin=(0, 0)).parent = root
    _build_swallowtail_roof_cinema(col, "S3_ArchRoof_L", span_x=2.45, depth_y=1.25, z_base=4.22, mats=mats, origin=(-2.38, 0)).parent = root
    _build_swallowtail_roof_cinema(col, "S3_ArchRoof_R", span_x=2.45, depth_y=1.25, z_base=4.22, mats=mats, origin=(2.38, 0)).parent = root
    return root


def _add_cinema_lantern(col, name, loc, mats, with_light=True, phase=0.0):
    piv = bpy.data.objects.new(f"{name}_Piv", None)
    col.objects.link(piv)
    piv.location = loc

    prof = [(0.0, -0.58), (0.09, -0.56), (0.18, -0.48), (0.24, -0.36), (0.18, -0.24), (0.09, -0.18), (0.0, -0.16)]
    g = new_mesh_obj(f"{name}_G", create_lathe_bm(prof, 20), col, mat=mats["lantern_crimson"], smooth=True)
    g.parent = piv

    bm_c = bmesh.new()
    bmesh.ops.create_cone(bm_c, cap_ends=True, cap_tris=False, segments=12, radius1=0.012, radius2=0.012, depth=0.18, matrix=Matrix.Translation((0, 0, -0.09)))
    bmesh.ops.create_cone(bm_c, cap_ends=True, cap_tris=False, segments=14, radius1=0.10, radius2=0.10, depth=0.04, matrix=Matrix.Translation((0, 0, -0.18)))
    bmesh.ops.create_cone(bm_c, cap_ends=True, cap_tris=False, segments=14, radius1=0.10, radius2=0.10, depth=0.04, matrix=Matrix.Translation((0, 0, -0.56)))
    new_mesh_obj(f"{name}_Caps", bm_c, col, mat=mats["brass"], smooth=True).parent = piv

    if with_light:
        pl = bpy.data.lights.new(f"{name}_Pt", type="POINT")
        pl.energy = 260
        pl.color = (1.0, 0.48, 0.18)
        pl.shadow_soft_size = 0.28
        pl.use_shadow = ("ArchLant" in name)
        plo = bpy.data.objects.new(f"{name}_Pt", pl)
        col.objects.link(plo)
        plo.location = (0, 0, -0.36)
        plo.parent = piv

    # Gentle breeze sway
    for k in range(5):
        fr = 1 + k * 30
        piv.rotation_euler = (0.0, math.radians(4.2) * math.sin(k * 1.6 + phase), 0.0)
        piv.keyframe_insert("rotation_euler", frame=fr)
    set_ease(piv)
    return piv


def build_scene3_ancient_city(mats, fonts, samples=28):
    sc = setup_scene_base("Scene_Act3_AncientCity", frame_end=120, samples=samples, exposure=-0.25, bloom_thresh=0.90, bloom_str=0.38)
    col = sc.collection
    # Blue-Hour Twilight Sky (deep sapphire zenith + warm dusk horizon straight down the street!)
    setup_physical_sky(sc, sun_elev_deg=0.4, sun_rot_deg=180.0, strength=0.32, air=2.2, ozone=3.0)
    # Subtle cool twilight moon/sky directional light for architectural silhouette rim
    add_sun_light(col, "S3_TwilightRim", elev_deg=24.0, azim_deg=155.0, energy=1.15, color=(0.45, 0.65, 1.0), angle_deg=6.0)

    # Rain-kissed Wet Granite Flagstone Ancient Street (reflecting blazing crimson lanterns!)
    bm_st = bmesh.new()
    bmesh.ops.create_grid(bm_st, x_segments=12, y_segments=32, size=0.5)
    for v in bm_st.verts:
        v.co.x *= 14.0
        v.co.y = v.co.y * 72.0 + 26.0
    new_mesh_obj("S3_WetStreet", bm_st, col, mat=mats["wet_flagstone"], smooth=False)

    # Monumental Carved Stone Archway spanning the heart of the street at Y = 11.5m
    _build_stone_archway(col, (0.0, 11.5, 0.0), mats)

    # Continuous Two-Sided Minnan Red-Brick Qilou (骑楼) & Swallowtail Roofs stretching 45m deep!
    for side in (-1.0, 1.0):
        x_facade = side * 5.2
        x_body = side * 7.6
        for bay in range(6):
            by = -2.0 + bay * 7.2
            # White granite base + Red Brick Qilou body
            bm_b = bmesh.new()
            bmesh.ops.create_cube(bm_b, size=1.0, matrix=Matrix.Translation((x_body, by, 2.7)) @ Matrix.Diagonal((4.6, 6.9, 5.4, 1.0)))
            bo = new_mesh_obj(f"S3_House_{side:.0f}_{bay}", bm_b, col, mat=mats["minnan_brick"])
            add_bevel(bo, 0.03, 1)

            # Granite base plinth
            bm_gb = bmesh.new()
            bmesh.ops.create_cube(bm_gb, size=1.0, matrix=Matrix.Translation((x_facade + side * 0.15, by, 0.55)) @ Matrix.Diagonal((0.45, 7.0, 1.1, 1.0)))
            new_mesh_obj(f"S3_Base_{side:.0f}_{bay}", bm_gb, col, mat=mats["aged_granite"])

            # Qilou Arcade Columns along street edge
            for dy in (-2.4, 0.0, 2.4):
                bm_col = bmesh.new()
                bmesh.ops.create_cube(bm_col, size=1.0, matrix=Matrix.Translation((x_facade - side * 0.65, by + dy, 1.75)) @ Matrix.Diagonal((0.36, 0.36, 3.5, 1.0)))
                new_mesh_obj(f"S3_Col_{side:.0f}_{bay}_{dy:.1f}", bm_col, col, mat=mats["carved_stone"])

            # Warm glowing carved wooden lattice shopfront & upper-story windows
            bm_wg = bmesh.new()
            bmesh.ops.create_cube(bm_wg, size=1.0, matrix=Matrix.Translation((x_facade + side * 0.04, by, 1.55)) @ Matrix.Diagonal((0.12, 3.8, 2.1, 1.0)))
            for dy in (-1.6, 1.6):
                bmesh.ops.create_cube(bm_wg, size=1.0, matrix=Matrix.Translation((x_facade + side * 0.04, by + dy, 4.05)) @ Matrix.Diagonal((0.12, 1.35, 1.15, 1.0)))
            new_mesh_obj(f"S3_ShopGlow_{side:.0f}_{bay}", bm_wg, col, mat=mats["warm_window"])

            # Dark timber lattice mullions over BOTH ground shopfront and upper-story windows!
            bm_mul = bmesh.new()
            for dy in (-1.9, -0.95, 0.0, 0.95, 1.9):
                bmesh.ops.create_cube(bm_mul, size=1.0, matrix=Matrix.Translation((x_facade - side * 0.04, by + dy, 1.55)) @ Matrix.Diagonal((0.08, 0.07, 2.15, 1.0)))
            for dz in (0.55, 1.25, 1.95, 2.60):
                bmesh.ops.create_cube(bm_mul, size=1.0, matrix=Matrix.Translation((x_facade - side * 0.04, by, dz)) @ Matrix.Diagonal((0.08, 3.9, 0.07, 1.0)))
            for dy_u in (-1.6, 1.6):
                for ddu in (-0.65, 0.0, 0.65):
                    bmesh.ops.create_cube(bm_mul, size=1.0, matrix=Matrix.Translation((x_facade - side * 0.04, by + dy_u + ddu, 4.05)) @ Matrix.Diagonal((0.08, 0.06, 1.20, 1.0)))
                for dzu in (3.48, 4.05, 4.62):
                    bmesh.ops.create_cube(bm_mul, size=1.0, matrix=Matrix.Translation((x_facade - side * 0.04, by + dy_u, dzu)) @ Matrix.Diagonal((0.08, 1.40, 0.06, 1.0)))
            new_mesh_obj(f"S3_Lattice_{side:.0f}_{bay}", bm_mul, col, mat=mats["dark_timber"])

            # Sweeping Minnan Swallowtail Roof crowning each bay!
            _build_swallowtail_roof_cinema(
                col, f"S3_Roof_{side:.0f}_{bay}",
                span_x=7.0, depth_y=5.4, z_base=5.32 + (0.25 if bay % 2 == 0 else 0.0),
                mats=mats, origin=(x_body - side * 0.25, by), rot_z=math.pi * 0.5,
            )

            # Hanging Glowing Crimson Lanterns along both street eaves!
            for idx_l, dy in enumerate((-1.8, 1.8)):
                _add_cinema_lantern(
                    col, f"S3_Lant_{side:.0f}_{bay}_{idx_l}",
                    (x_facade - side * 0.95, by + dy, 3.45),
                    mats, with_light=(bay < 4 and idx_l == 0), phase=bay * 0.7 + idx_l,
                )

    # Pair of Hero Lanterns hanging right beneath the Stone Archway!
    _add_cinema_lantern(col, "S3_ArchLantL", (-0.82, 11.5, 3.48), mats, with_light=True, phase=0.2)
    _add_cinema_lantern(col, "S3_ArchLantR", (0.82, 11.5, 3.48), mats, with_light=True, phase=1.8)

    # Distant glowing Minnan Pavilion closing the far street horizon at Y = 44m
    bm_end = bmesh.new()
    bmesh.ops.create_cube(bm_end, size=1.0, matrix=Matrix.Translation((0, 44.0, 3.4)) @ Matrix.Diagonal((11.5, 4.0, 6.8, 1.0)))
    new_mesh_obj("S3_FarPavilion", bm_end, col, mat=mats["minnan_brick"])
    bm_eg = bmesh.new()
    bmesh.ops.create_cube(bm_eg, size=1.0, matrix=Matrix.Translation((0, 41.95, 1.9)) @ Matrix.Diagonal((3.2, 0.15, 2.8, 1.0)))
    new_mesh_obj("S3_FarDoorGlow", bm_eg, col, mat=mats["warm_window"])
    bm_el = bmesh.new()
    for dx in (-1.55, -0.78, 0.0, 0.78, 1.55):
        bmesh.ops.create_cube(bm_el, size=1.0, matrix=Matrix.Translation((dx, 41.84, 1.9)) @ Matrix.Diagonal((0.12, 0.10, 2.85, 1.0)))
    for dz in (0.55, 1.45, 2.35, 3.25):
        bmesh.ops.create_cube(bm_el, size=1.0, matrix=Matrix.Translation((0, 41.84, dz)) @ Matrix.Diagonal((3.25, 0.10, 0.12, 1.0)))
    new_mesh_obj("S3_FarDoorLattice", bm_el, col, mat=mats["dark_timber"])
    _build_swallowtail_roof_cinema(col, "S3_FarRoof", span_x=11.8, depth_y=5.2, z_base=6.7, mats=mats, origin=(0, 44.0))

    # Golden Inscribed Plaque on the Central Stone Archway ("闽南名邦")
    add_text_3d(
        col, "S3_ArchInscr", "漳州古城", fonts["cn_reg"], mats["title_gold"],
        size=0.34, align_x="CENTER", space_char=1.18, loc=(0.0, 11.22, 4.30), rot=(math.pi * 0.5, 0, 0),
    )

    # Low Cinematic Steadicam Push-in down the Wet Lantern-Lit Street!
    cam, _ = add_camera(
        sc, col, "Cam_S3", lens=34.0,
        loc_s=(-0.55, -5.2, 2.05),
        loc_e=(0.35, 2.2, 2.35),
        tgt_s=(0.0, 14.5, 3.35),
        tgt_e=(0.0, 18.0, 3.45),
        f_end=120, fstop=4.0,
    )
    add_cinema_hud(
        col, cam, fonts, mats,
        tag="02 · 漳州古城",
        title_cn="红砖燕尾，华灯初上",
        sub_en="ZHANGZHOU ANCIENT CITY  ·  TWILIGHT HERITAGE",
        align_x="LEFT", margin_x=0.87, margin_y=0.73, dark_text=False, f_end=120,
    )
    return sc


# =============================================================================
# SCENE 4: DONGSHAN COASTAL SUNSET — BASALT CLIFFS, LIGHTHOUSE BEAM & NARCISSUS
# =============================================================================
def _build_narcissus_blossom(col, name, origin, scale, rot_euler, mats):
    """Photorealistic backlit Zhangzhou Narcissus (水仙 · 金盏银台) blossom."""
    root = bpy.data.objects.new(name, None)
    col.objects.link(root)
    root.location = origin
    root.scale = (scale, scale, scale)
    root.rotation_euler = rot_euler

    # 6 Cupped Translucent Porcelain-White Petals
    for i in range(6):
        is_out = (i % 2 == 0)
        az = math.radians(i * 60 + 18)
        bm = bmesh.new()
        nu, nv = 10, 6
        gt, gb = [], []
        L, W = (0.76 if is_out else 0.70), (0.29 if is_out else 0.26)
        for iu in range(nu + 1):
            u = iu / nu
            w = W * math.sin(math.pi * (u ** 0.78)) * (1.0 - 0.16 * u)
            arch = 0.10 * math.sin(math.pi * u) - 0.03 * (u ** 3)
            rt, rb = [], []
            for iv in range(nv + 1):
                v = -1.0 + 2.0 * (iv / nv)
                z = arch + 0.065 * (v * v) * math.sin(math.pi * u)
                rt.append(bm.verts.new((u * L, v * w, z + 0.006)))
                rb.append(bm.verts.new((u * L, v * w, z - 0.006)))
            gt.append(rt); gb.append(rb)
        for iu in range(nu):
            for iv in range(nv):
                bm.faces.new((gt[iu][iv], gt[iu + 1][iv], gt[iu + 1][iv + 1], gt[iu][iv + 1]))
                bm.faces.new((gb[iu][iv], gb[iu][iv + 1], gb[iu + 1][iv + 1], gb[iu + 1][iv]))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        p = new_mesh_obj(f"{name}_P{i}", bm, col, mat=mats["narcissus_petal"], smooth=True)
        p.parent = root
        p.location = (0, 0, -0.015 if is_out else 0.01)
        p.rotation_euler = (0, math.radians(-8 if is_out else -15), az)

    # Fluted Golden Cup Corona ("金盏")
    bm_c = bmesh.new()
    segs = 32
    prof = [(0.0, 0.0), (0.12, 0.02), (0.19, 0.12), (0.23, 0.24), (0.25, 0.28), (0.22, 0.28), (0.18, 0.18), (0.11, 0.06), (0.0, 0.04)]
    rings = []
    for rad, zz in prof:
        if rad <= 1e-5:
            rings.append([bm_c.verts.new((0, 0, zz))])
        else:
            ring = []
            for j in range(segs):
                a = 2 * math.pi * j / segs
                ruf = 1.0 + (0.09 * math.sin(a * 12) if zz > 0.18 else 0.0)
                ring.append(bm_c.verts.new((rad * ruf * math.cos(a), rad * ruf * math.sin(a), zz)))
            rings.append(ring)
    for k in range(len(rings) - 1):
        r0, r1 = rings[k], rings[k + 1]
        if len(r0) == 1:
            for j in range(segs):
                bm_c.faces.new((r0[0], r1[j], r1[(j + 1) % segs]))
        elif len(r1) == 1:
            for j in range(segs):
                bm_c.faces.new((r0[j], r1[0], r0[(j + 1) % segs]))
        else:
            for j in range(segs):
                nj = (j + 1) % segs
                bm_c.faces.new((r0[j], r0[nj], r1[nj], r1[j]))
    bmesh.ops.recalc_face_normals(bm_c, faces=bm_c.faces)
    new_mesh_obj(f"{name}_Corona", bm_c, col, mat=mats["narcissus_gold"], smooth=True).parent = root

    # Golden Stamens
    bm_s = bmesh.new()
    for j in range(6):
        a = math.radians(j * 60)
        bmesh.ops.create_icosphere(bm_s, subdivisions=1, radius=0.028, matrix=Matrix.Translation((0.07 * math.cos(a), 0.07 * math.sin(a), 0.13)))
    new_mesh_obj(f"{name}_Stamens", bm_s, col, mat=mats["brass"], smooth=True).parent = root
    return root


def build_scene4_dongshan_sunset(mats, fonts, samples=28):
    sc = setup_scene_base("Scene_Act4_Dongshan", frame_end=120, samples=samples, exposure=-1.75, bloom_thresh=1.05, bloom_str=0.32)
    col = sc.collection
    # Deep Rich Golden-Orange Coastal Sunset over the East Mountain Sea (properly exposed!)
    setup_physical_sky(sc, sun_elev_deg=2.0, sun_rot_deg=194.0, strength=0.38, air=2.2, ozone=2.6)
    add_sun_light(col, "S4_SunsetSun", elev_deg=5.2, azim_deg=194.0, energy=4.2, color=(1.0, 0.58, 0.26), angle_deg=2.2)

    # Expansive 280m x 280m Shimmering Ocean with subtle wave displacement!
    bm_oc = bmesh.new()
    bmesh.ops.create_grid(bm_oc, x_segments=90, y_segments=90, size=0.5)
    for v in bm_oc.verts:
        v.co.x *= 280.0
        v.co.y = v.co.y * 280.0 + 115.0
        v.co.z = 0.22 * math.sin(v.co.x * 0.28 + v.co.y * 0.18) + 0.14 * math.cos(v.co.x * 0.15 - v.co.y * 0.34)
    new_mesh_obj("S4_Ocean", bm_oc, col, mat=mats["ocean"], smooth=True)

    # Animate ocean ripples cleanly on OceanDrift Mapping node
    oc_mat = mats["ocean"]
    if "OceanDrift" in oc_mat.node_tree.nodes:
        mp = oc_mat.node_tree.nodes["OceanDrift"]
        mp.inputs["Location"].default_value = (0.0, 0.0, 0.0)
        mp.inputs["Location"].keyframe_insert("default_value", frame=1)
        mp.inputs["Location"].default_value = (1.6, 1.1, 0.0)
        mp.inputs["Location"].keyframe_insert("default_value", frame=120)

    # Dramatic Coastal Volcanic Hexagonal Basalt Sea Cliff (漳州火山岛玄武岩!) on Left-Midground
    cliff_x, cliff_y = -8.5, 24.0
    hex_r = 0.68
    dx_h, dy_h = hex_r * 1.78, hex_r * 1.54
    bm_bas = bmesh.new()
    rng = random.Random(404)
    for r in range(-7, 8):
        for c in range(-7, 8):
            hx = c * dx_h + (r % 2) * (dx_h * 0.5)
            hy = r * dy_h
            d = math.hypot(hx * 0.85, hy * 1.05)
            if d > 8.2:
                continue
            h_col = max(0.7, 6.6 * math.exp(-(d ** 2) / 22.0) + rng.uniform(-0.85, 0.75))
            bmesh.ops.create_cone(
                bm_bas, cap_ends=True, cap_tris=False, segments=6,
                radius1=hex_r * 0.99, radius2=hex_r * 0.96, depth=h_col + 1.5,
                matrix=Matrix.Translation((hx, hy, h_col * 0.5 - 0.5)),
            )
    bas = new_mesh_obj("S4_BasaltCliff", bm_bas, col, mat=mats["basalt"], location=(cliff_x, cliff_y, 0.0))
    add_bevel(bas, 0.025, 1)

    # Sea-foam splash ring hugging the base of the basalt cliffs!
    bm_fm = bmesh.new()
    bmesh.ops.create_cone(bm_fm, cap_ends=True, cap_tris=False, segments=48, radius1=8.6, radius2=7.2, depth=0.22)
    for v in bm_fm.verts:
        a = math.atan2(v.co.y, v.co.x)
        wob = 1.0 + 0.14 * math.sin(a * 7) + 0.08 * math.cos(a * 13)
        v.co.x *= wob; v.co.y *= wob
    new_mesh_obj("S4_SeaFoam", bm_fm, col, mat=mats["sea_foam"], smooth=True, location=(cliff_x, cliff_y, 0.08), cast_shadow=False)

    # Distant Misty Sea Stacks / Dongshan Archipelago Silhouettes on the horizon!
    for idx, (ix, iy, rad, h) in enumerate([(22.0, 62.0, 12.0, 8.5), (-32.0, 85.0, 18.0, 12.0), (42.0, 115.0, 24.0, 14.0)]):
        bm_is = bmesh.new()
        bmesh.ops.create_cone(bm_is, cap_ends=True, cap_tris=False, segments=24, radius1=rad, radius2=rad * 0.25, depth=h)
        for v in bm_is.verts:
            if v.co.z > 0:
                v.co.z += 1.6 * math.sin(v.co.x * 0.25 + idx)
        new_mesh_obj(f"S4_Island_{idx}", bm_is, col, mat=mats["basalt"], smooth=True, location=(ix, iy, h * 0.35))

    # Heroic Dongshan Coastal Lighthouse crowning the basalt headland!
    lh = bpy.data.objects.new("S4_Lighthouse", None)
    col.objects.link(lh)
    lh.location = (cliff_x, cliff_y, 6.2)

    bm_tb = bmesh.new()
    bmesh.ops.create_cone(bm_tb, cap_ends=True, cap_tris=False, segments=36, radius1=1.35, radius2=0.88, depth=7.4)
    new_mesh_obj("S4_LH_Body", bm_tb, col, mat=mats["lighthouse_white"], smooth=True, location=(0, 0, 3.7)).parent = lh

    for zb, r1, r2 in [(2.1, 1.29, 1.21), (4.8, 1.12, 1.04)]:
        bm_bd = bmesh.new()
        bmesh.ops.create_cone(bm_bd, cap_ends=True, cap_tris=False, segments=36, radius1=r1, radius2=r2, depth=1.25)
        new_mesh_obj(f"S4_LH_Red_{zb:.1f}", bm_bd, col, mat=mats["lighthouse_red"], smooth=True, location=(0, 0, zb)).parent = lh

    # Gallery walkway & iron railing posts
    bm_gl = bmesh.new()
    bmesh.ops.create_cone(bm_gl, cap_ends=True, cap_tris=False, segments=36, radius1=1.22, radius2=1.22, depth=0.28)
    new_mesh_obj("S4_LH_Gal", bm_gl, col, mat=mats["basalt"], smooth=True, location=(0, 0, 7.5)).parent = lh

    # Blazing Beacon Room + Red Dome Cap
    bm_bc = bmesh.new()
    bmesh.ops.create_cone(bm_bc, cap_ends=True, cap_tris=False, segments=28, radius1=0.76, radius2=0.76, depth=1.25)
    new_mesh_obj("S4_LH_Beacon", bm_bc, col, mat=mats["beacon_core"], smooth=True, location=(0, 0, 8.22)).parent = lh

    bm_dm = bmesh.new()
    bmesh.ops.create_uvsphere(bm_dm, u_segments=24, v_segments=12, radius=0.86)
    dm = new_mesh_obj("S4_LH_Dome", bm_dm, col, mat=mats["lighthouse_red"], smooth=True, location=(0, 0, 8.85))
    dm.scale = (1.0, 1.0, 0.72)
    dm.parent = lh

    # Sweeping Volumetric Golden Lighthouse Beam Cone piercing the coastal dusk!
    beam_piv = bpy.data.objects.new("S4_BeamPivot", None)
    col.objects.link(beam_piv)
    beam_piv.parent = lh
    beam_piv.location = (0, 0, 8.22)
    beam_piv.rotation_euler = (0, 0, math.radians(-22))
    beam_piv.keyframe_insert("rotation_euler", frame=1)
    beam_piv.rotation_euler = (0, 0, math.radians(38))
    beam_piv.keyframe_insert("rotation_euler", frame=120)
    set_ease(beam_piv)

    bm_cone = bmesh.new()
    bmesh.ops.create_cone(bm_cone, cap_ends=False, segments=32, radius1=0.55, radius2=4.6, depth=26.0, matrix=Matrix.Translation((0, 0, 13.0)))
    beam_obj = new_mesh_obj("S4_VolBeam", bm_cone, col, mat=mats["beam_lighthouse"], smooth=True, cast_shadow=False)
    beam_obj.parent = beam_piv
    beam_obj.rotation_euler = (math.radians(-82), 0, math.radians(-58))

    # Foreground Coastal Basalt Ledge & Lush Backlit Blooming Zhangzhou Narcissus Cluster!
    narc_base = Vector((2.85, 3.6, 2.35))
    bm_rock = bmesh.new()
    for dx, dy, h in [(0, 0, 2.2), (0.65, 0.2, 1.7), (-0.6, 0.35, 1.5), (0.25, -0.5, 1.4)]:
        bmesh.ops.create_cone(bm_rock, cap_ends=True, cap_tris=False, segments=6, radius1=0.52, radius2=0.48, depth=h, matrix=Matrix.Translation((dx, dy, h * 0.5 - 2.0)))
    new_mesh_obj("S4_ForeRock", bm_rock, col, mat=mats["basalt"], location=narc_base)

    # Curved Emerald Leaves + 3 Hero Blooming Zhangzhou Narcissus catching Golden Sunset Backlight!
    narc_root = bpy.data.objects.new("S4_NarcCluster", None)
    col.objects.link(narc_root)
    narc_root.location = narc_base

    for i in range(11):
        ang = math.radians(-165 + i * 32)
        h_l = 1.45 + 0.42 * math.sin(i * 1.7)
        lean = 0.35 + 0.22 * (i % 3)
        bm_l = bmesh.new()
        rings = []
        for s in range(14):
            t = s / 13.0
            ro = lean * (t ** 1.65)
            z = h_l * t
            w = 0.055 * math.sin(math.pi * (0.1 + 0.88 * t))
            rings.append([bm_l.verts.new((ro, -w, z)), bm_l.verts.new((ro + 0.015, 0, z)), bm_l.verts.new((ro, w, z)), bm_l.verts.new((ro - 0.015, 0, z))])
        for s in range(13):
            r0, r1 = rings[s], rings[s + 1]
            for j in range(4):
                nj = (j + 1) % 4
                bm_l.faces.new((r0[j], r0[nj], r1[nj], r1[j]))
        bmesh.ops.recalc_face_normals(bm_l, faces=bm_l.faces)
        lf = new_mesh_obj(f"S4_Leaf_{i}", bm_l, col, mat=mats["narcissus_leaf"], smooth=True)
        lf.rotation_euler = (0, 0, ang)
        lf.parent = narc_root

    # 3 Stems & Hero Blossoms angled graciously toward the camera
    blossoms = [
        ((0.0, -0.05, 1.72), 0.78, (math.radians(74), math.radians(-10), math.radians(24))),
        ((-0.56, 0.12, 1.42), 0.62, (math.radians(70), math.radians(-22), math.radians(38))),
        ((0.52, 0.16, 1.32), 0.58, (math.radians(72), math.radians(12), math.radians(8))),
    ]
    for idx, (pos, sc_f, rot) in enumerate(blossoms):
        bm_st = bmesh.new()
        bmesh.ops.create_cone(bm_st, cap_ends=True, cap_tris=False, segments=10, radius1=0.032, radius2=0.022, depth=pos[2] - 0.18, matrix=Matrix.Translation((pos[0] * 0.5, pos[1] * 0.5 + 0.12, (pos[2] - 0.18) * 0.5)))
        new_mesh_obj(f"S4_Stem_{idx}", bm_st, col, mat=mats["narcissus_leaf"], smooth=True).parent = narc_root
        _build_narcissus_blossom(col, f"S4_Flower_{idx}", pos, sc_f, rot, mats).parent = narc_root

    # Gentle coastal breeze sway on the foreground Narcissus cluster
    narc_root.rotation_euler = (math.radians(-2.2), math.radians(-1.8), 0)
    narc_root.keyframe_insert("rotation_euler", frame=1)
    narc_root.rotation_euler = (math.radians(2.2), math.radians(2.0), 0)
    narc_root.keyframe_insert("rotation_euler", frame=65)
    narc_root.rotation_euler = (math.radians(-1.5), math.radians(-1.2), 0)
    narc_root.keyframe_insert("rotation_euler", frame=120)
    set_ease(narc_root)

    # Sweeping Coastal Cinema Camera framing FULL Lighthouse + Volumetric Beam + Ocean + Foreground Narcissus!
    cam, _ = add_camera(
        sc, col, "Cam_S4", lens=34.0,
        loc_s=(4.2, -5.2, 4.95),
        loc_e=(1.2, -3.8, 5.35),
        tgt_s=(-2.6, 22.0, 8.2),
        tgt_e=(-3.4, 24.0, 8.5),
        f_end=120, fstop=6.3,
    )
    add_cinema_hud(
        col, cam, fonts, mats,
        tag="03 · 山海与花",
        title_cn="火山玄武，凌波东山",
        sub_en="DONGSHAN ISLAND  &  ZHANGZHOU NARCISSUS",
        align_x="RIGHT", margin_x=0.87, margin_y=0.73, dark_text=False, f_end=120,
    )
    return sc


# =============================================================================
# SCENE 5: DARK CHIAROSCURO MINNAN TEA ROOM — TYNDALL SUNBEAM & CLOSING CARD
# =============================================================================
def build_scene5_tea_cinema(mats, fonts, samples=28):
    sc = setup_scene_base("Scene_Act5_TeaClosing", frame_end=120, samples=samples, exposure=0.05, bloom_thresh=0.95, bloom_str=0.34)
    col = sc.collection
    setup_dark_world(sc, "#0F0C0A", strength=0.14)

    # Enclosed Moody Dark Minnan Tea Room Walls (extending cleanly behind camera at Y=-14!)
    bm_rm = bmesh.new()
    bmesh.ops.create_cube(bm_rm, size=1.0, matrix=Matrix.Translation((0, -2.5, 4.5)) @ Matrix.Diagonal((20.0, 24.0, 11.0, 1.0)))
    bmesh.ops.reverse_faces(bm_rm, faces=bm_rm.faces)
    new_mesh_obj("S5_TeaRoomWalls", bm_rm, col, mat=mats["dark_room"])

    # Warm Polished Dark Walnut Tea Table
    bm_tb = bmesh.new()
    bmesh.ops.create_cube(bm_tb, size=1.0, matrix=Matrix.Translation((0, 0.2, -0.15)) @ Matrix.Diagonal((10.5, 4.2, 0.30, 1.0)))
    tb = new_mesh_obj("S5_WalnutTable", bm_tb, col, mat=mats["walnut_table"])
    add_bevel(tb, 0.03, 2)

    # Wet Dark-Veined Wujin Stone Tea Tray (乌金石茶盘) shifted slightly left
    tx = -1.45
    bm_tr = bmesh.new()
    bmesh.ops.create_cube(bm_tr, size=1.0, matrix=Matrix.Diagonal((3.55, 2.25, 0.16, 1.0)))
    tr = new_mesh_obj("S5_SlateTray", bm_tr, col, mat=mats["wet_slate_tray"], location=(tx, 0.0, 0.08))
    add_bevel(tr, 0.025, 3)

    bm_in = bmesh.new()
    bmesh.ops.create_cube(bm_in, size=1.0, matrix=Matrix.Diagonal((3.20, 0.024, 0.012, 1.0)))
    new_mesh_obj("S5_TrayBrass", bm_in, col, mat=mats["brass"], location=(tx, -0.92, 0.162))

    # Dehua White Porcelain Gaiwan (白瓷盖碗)
    gw_x, gw_y, gw_z = tx - 0.58, 0.08, 0.16
    saucer_p = [(0, 0), (0.38, 0), (0.42, 0.04), (0.82, 0.10), (0.88, 0.15), (0.86, 0.17), (0.78, 0.13), (0.40, 0.07), (0, 0.06)]
    new_mesh_obj("S5_Saucer", create_lathe_bm(saucer_p, 64), col, mat=mats["porcelain"], smooth=True, location=(gw_x, gw_y, gw_z))

    bowl_p = [(0, 0.06), (0.30, 0.06), (0.32, 0.15), (0.50, 0.28), (0.62, 0.56), (0.70, 0.78), (0.76, 0.84), (0.73, 0.86), (0.66, 0.78), (0.58, 0.54), (0.46, 0.30), (0.28, 0.17), (0, 0.16)]
    new_mesh_obj("S5_GaiwanBowl", create_lathe_bm(bowl_p, 64), col, mat=mats["porcelain"], smooth=True, location=(gw_x, gw_y, gw_z))

    bm_tea = bmesh.new()
    bmesh.ops.create_cone(bm_tea, cap_ends=True, cap_tris=False, segments=48, radius1=0.62, radius2=0.62, depth=0.04)
    new_mesh_obj("S5_GaiwanTea", bm_tea, col, mat=mats["tea_amber"], smooth=True, location=(gw_x, gw_y, gw_z + 0.67))

    lid_p = [(0, 0.16), (0.14, 0.16), (0.16, 0.24), (0.12, 0.24), (0.11, 0.15), (0.26, 0.12), (0.48, 0.06), (0.62, 0.0), (0.58, -0.02), (0.44, 0.03), (0.24, 0.08), (0, 0.10)]
    lid = new_mesh_obj("S5_Lid", create_lathe_bm(lid_p, 56), col, mat=mats["porcelain"], smooth=True, location=(gw_x - 0.18, gw_y + 0.14, gw_z + 0.84))
    lid.rotation_euler = (math.radians(-14), math.radians(-19), 0)

    # 2 White Porcelain Tasting Cups (品茗杯) filled with luminous amber Oolong tea
    cup_p = [(0, 0), (0.17, 0), (0.18, 0.05), (0.30, 0.15), (0.38, 0.38), (0.41, 0.49), (0.385, 0.50), (0.35, 0.38), (0.27, 0.17), (0.15, 0.07), (0, 0.06)]
    for idx, (cx, cy) in enumerate([(tx + 0.65, -0.26), (tx + 1.15, 0.36)]):
        new_mesh_obj(f"S5_Cup_{idx}", create_lathe_bm(cup_p, 48), col, mat=mats["porcelain"], smooth=True, location=(cx, cy, 0.16))
        bm_ct = bmesh.new()
        bmesh.ops.create_cone(bm_ct, cap_ends=True, cap_tris=False, segments=36, radius1=0.35, radius2=0.35, depth=0.03)
        new_mesh_obj(f"S5_CupTea_{idx}", bm_ct, col, mat=mats["tea_amber"], smooth=True, location=(cx, cy, 0.56))

    # Background Soft-Bokeh Celadon Vase + Single Narcissus Stem for poetic depth!
    vase_p = [(0, 0), (0.26, 0), (0.36, 0.35), (0.42, 0.72), (0.30, 1.05), (0.15, 1.32), (0.18, 1.48), (0.15, 1.49), (0.12, 1.30), (0, 1.1)]
    new_mesh_obj("S5_CeladonVase", create_lathe_bm(vase_p, 44), col, mat=mats["celadon_vase"], smooth=True, location=(-2.95, 1.65, 0.0))
    bm_vs = bmesh.new()
    bmesh.ops.create_cone(bm_vs, cap_ends=True, cap_tris=False, segments=10, radius1=0.025, radius2=0.018, depth=0.85, matrix=Matrix.Translation((0, 0, 0.42)))
    new_mesh_obj("S5_VaseStem", bm_vs, col, mat=mats["narcissus_leaf"], smooth=True, location=(-2.95, 1.65, 1.35))
    _build_narcissus_blossom(col, "S5_VaseFlower", (-2.90, 1.55, 2.22), 0.52, (math.radians(68), math.radians(12), math.radians(-18)), mats)

    # Animated Gossamer Sunlit Steam Wisps rising from the Gaiwan & Cup!
    for idx, (sx, sy, sz, ph, ht) in enumerate([(gw_x + 0.08, gw_y, 0.88, 0.0, 1.85), (gw_x - 0.05, gw_y + 0.05, 0.92, 1.6, 1.55), (tx + 0.65, -0.26, 0.58, 2.8, 1.35)]):
        bm_sm = bmesh.new()
        rings = []
        for k in range(28):
            t = k / 27.0
            w = 0.06 + 0.12 * math.sin(math.pi * t)
            x = 0.13 * math.sin(t * math.pi * 2.4 + ph)
            y = 0.06 * math.cos(t * math.pi * 1.9 + ph)
            rings.append((bm_sm.verts.new((x - w, y, t * ht)), bm_sm.verts.new((x + w, y, t * ht))))
        for k in range(27):
            bm_sm.faces.new((rings[k][0], rings[k][1], rings[k + 1][1], rings[k + 1][0]))
        bmesh.ops.recalc_face_normals(bm_sm, faces=bm_sm.faces)
        sm = new_mesh_obj(f"S5_Steam_{idx}", bm_sm, col, mat=mats["steam"], smooth=True, location=(sx, sy, sz), cast_shadow=False)
        sm.location = (sx, sy, sz - 0.15)
        sm.rotation_euler = (0, 0, ph)
        sm.keyframe_insert("location", frame=1); sm.keyframe_insert("rotation_euler", frame=1)
        sm.location = (sx, sy, sz + 0.35)
        sm.rotation_euler = (0, 0, ph + math.radians(48))
        sm.keyframe_insert("location", frame=120); sm.keyframe_insert("rotation_euler", frame=120)
        set_ease(sm)

    # Dramatic Diagonal Golden Afternoon Window Sunbeam (丁达尔光束!)
    spot_d = bpy.data.lights.new("S5_SunbeamSpot", type="SPOT")
    spot_d.energy = 2400
    spot_d.color = (1.0, 0.84, 0.58)
    spot_d.spot_size = math.radians(38)
    spot_d.spot_blend = 0.45
    spot_d.shadow_soft_size = 0.18
    spot = bpy.data.objects.new("S5_SunbeamSpot", spot_d)
    col.objects.link(spot)
    spot.location = (-5.6, -1.8, 5.2)
    spot.rotation_euler = (Vector((tx, 0.0, 0.45)) - spot.location).to_track_quat("-Z", "Y").to_euler()

    # Soft Back Rim Area Light illuminating Porcelain & Steam Silhouette!
    rim_d = bpy.data.lights.new("S5_RimArea", type="AREA")
    rim_d.size = 3.2; rim_d.size_y = 2.4; rim_d.energy = 380; rim_d.color = (1.0, 0.82, 0.56)
    rim = bpy.data.objects.new("S5_RimArea", rim_d)
    col.objects.link(rim)
    rim.location = (-1.6, 3.6, 2.8)
    rim.rotation_euler = (Vector((tx, 0.0, 0.6)) - rim.location).to_track_quat("-Z", "Y").to_euler()

    # Gentle Cool Shadow Fill from right so dark walnut & porcelain keep lush texture
    fill_d = bpy.data.lights.new("S5_CoolFill", type="AREA")
    fill_d.size = 6.0; fill_d.energy = 95; fill_d.color = (0.76, 0.86, 1.0)
    fill = bpy.data.objects.new("S5_CoolFill", fill_d)
    col.objects.link(fill)
    fill.location = (5.5, -4.0, 3.5)
    fill.rotation_euler = (Vector((0, 0, 0.8)) - fill.location).to_track_quat("-Z", "Y").to_euler()

    # Visible Volumetric Diagonal Tyndall Sunbeam Shaft!
    bm_shaft = bmesh.new()
    bmesh.ops.create_cone(bm_shaft, cap_ends=False, segments=32, radius1=0.55, radius2=1.85, depth=7.6, matrix=Matrix.Translation((0, 0, 3.8)))
    shaft = new_mesh_obj("S5_TyndallShaft", bm_shaft, col, mat=mats["beam_sun"], smooth=True, location=(-5.2, -1.4, 4.9), cast_shadow=False)
    shaft.rotation_euler = (Vector((tx + 0.1, 0.0, 0.2)) - shaft.location).to_track_quat("Z", "Y").to_euler()

    # Right-Side Monumental Gold-Ivory Closing Editorial Lockup (generous cinema right margin!)
    lock_root = bpy.data.objects.new("S5_ClosingLockup", None)
    col.objects.link(lock_root)
    lock_root.location = (0.48, 0.35, 1.25)
    lock_root.keyframe_insert("location", frame=1)
    lock_root.location = (0.48, 0.35, 1.42)
    lock_root.keyframe_insert("location", frame=42)
    lock_root.location = (0.48, 0.35, 1.42)
    lock_root.keyframe_insert("location", frame=120)
    set_ease(lock_root)

    # Golden Anthropic-inspired geometric spark seal
    seal_piv = bpy.data.objects.new("S5_SealPiv", None)
    col.objects.link(seal_piv)
    seal_piv.parent = lock_root
    seal_piv.location = (0.20, 0, 0.86)
    seal_piv.rotation_euler = (math.pi * 0.5, 0, 0)
    seal_piv.keyframe_insert("rotation_euler", frame=1)
    seal_piv.rotation_euler = (math.pi * 0.5, math.radians(36), 0)
    seal_piv.keyframe_insert("rotation_euler", frame=120)
    set_ease(seal_piv)

    bm_seal = bmesh.new()
    for i in range(8):
        m = Matrix.Rotation(math.radians(i * 45), 4, "Z") @ Matrix.Translation((0.11, 0, 0)) @ Matrix.Diagonal((0.14, 0.022, 0.016, 1.0))
        bmesh.ops.create_cube(bm_seal, size=1.0, matrix=m)
    new_mesh_obj("S5_Seal", bm_seal, col, mat=mats["title_gold"], cast_shadow=False).parent = seal_piv

    for nm, body, fnt, mt, sz, sp, pz in [
        ("S5_T_Main", "漳  州", fonts["cn_reg"], mats["title_ivory"], 0.80, 1.12, 0.14),
        ("S5_T_Tag", "山海入画 · 慢品千年", fonts["cn_light"], mats["title_gold"], 0.215, 1.14, -0.34),
        ("S5_T_EN", "ZHANGZHOU  ·  FUJIAN, CHINA", fonts["en_serif"], mats["title_ivory"], 0.105, 1.10, -0.78),
    ]:
        t = add_text_3d(col, nm, body, fnt, mt, size=sz, align_x="LEFT", space_char=sp, loc=(0, 0, pz), rot=(math.pi * 0.5, 0, 0))
        t.parent = lock_root

    bm_r5 = bmesh.new()
    bmesh.ops.create_cube(bm_r5, size=1.0)
    r5 = new_mesh_obj("S5_Rule", bm_r5, col, mat=mats["title_shadow_bar"], location=(1.02, 0, -0.56), cast_shadow=False)
    r5.parent = lock_root
    r5.scale = (0.01, 0.01, 0.015)
    r5.keyframe_insert("scale", frame=10)
    r5.scale = (2.04, 0.01, 0.015)
    r5.keyframe_insert("scale", frame=48)
    set_ease(r5)

    # Slow Reverent Macro-Cinema Pull-Back Camera!
    cam, _ = add_camera(
        sc, col, "Cam_S5", lens=58.0,
        loc_s=(0.10, -7.8, 2.05),
        loc_e=(0.22, -9.2, 2.38),
        tgt_s=(0.12, 0.1, 1.18),
        tgt_e=(0.20, 0.1, 1.25),
        f_end=120, fstop=3.2,
    )
    return sc


def build_all_cinema_scenes(mats, fonts, samples=28):
    return [
        build_scene1_sunrise(mats, fonts, samples=samples),
        build_scene2_tulou_valley(mats, fonts, samples=samples),
        build_scene3_ancient_city(mats, fonts, samples=samples),
        build_scene4_dongshan_sunset(mats, fonts, samples=samples),
        build_scene5_tea_cinema(mats, fonts, samples=samples),
    ]
