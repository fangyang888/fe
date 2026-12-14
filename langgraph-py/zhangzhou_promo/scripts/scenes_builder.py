import math
import os
import random
import bpy
import bmesh
from mathutils import Vector, Euler, Matrix


FONT_DIR = "/Users/yang/fe/fe/langgraph-py/zhangzhou_promo/fonts"
FONT_CN_REG = os.path.join(FONT_DIR, "SongtiSCRegular.ttf")
FONT_CN_LIGHT = os.path.join(FONT_DIR, "SongtiSCLight.ttf")
FONT_CN_BOLD = os.path.join(FONT_DIR, "SongtiSCBold.ttf")
FONT_EN_SERIF = "/System/Library/Fonts/Supplemental/Georgia.ttf"


def load_fonts() -> dict:
    fonts = {}
    for key, path in [
        ("cn_reg", FONT_CN_REG),
        ("cn_light", FONT_CN_LIGHT),
        ("cn_bold", FONT_CN_BOLD),
        ("en_serif", FONT_EN_SERIF),
    ]:
        if os.path.exists(path):
            fonts[key] = bpy.data.fonts.load(path, check_existing=True)
        else:
            fonts[key] = bpy.data.fonts.load("/System/Library/Fonts/Supplemental/Songti.ttc", check_existing=True)
    return fonts


def get_fcurves(obj):
    """Blender 5.3 compatible helper to iterate over an object's FCurves."""
    if not obj.animation_data or not obj.animation_data.action:
        return []
    act = obj.animation_data.action
    curves = []
    if hasattr(act, "layers") and len(act.layers) > 0:
        for layer in act.layers:
            for strip in layer.strips:
                if hasattr(strip, "channelbags"):
                    for cb in strip.channelbags:
                        curves.extend(cb.fcurves)
    elif hasattr(act, "fcurves"):
        curves.extend(act.fcurves)
    return curves


def set_smooth_ease(obj, interp="BEZIER"):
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
    if obj.type != "MESH":
        return
    for p in obj.data.polygons:
        p.use_smooth = smooth


def add_bevel(obj, width=0.02, segments=2):
    mod = obj.modifiers.new("Bevel", "BEVEL")
    mod.width = width
    mod.segments = segments
    mod.limit_method = "ANGLE"
    mod.angle_limit = math.radians(32)
    return mod


def new_mesh_obj(name, bm, collection, mat=None, smooth=False, location=(0, 0, 0)):
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    obj.location = location
    if mat:
        assign_mat(obj, mat)
    if smooth:
        set_smooth(obj, True)
    return obj


def make_collection(name, parent=None):
    col = bpy.data.collections.new(name)
    if parent is None:
        bpy.context.scene.collection.children.link(col)
    else:
        parent.children.link(col)
    return col


def add_cyclorama(col, origin_x, mat_parchment, width=42.0, depth=36.0, height=22.0):
    """Seamless studio cyclorama curving smoothly upward behind the scene."""
    bm = bmesh.new()
    # Profile in YZ plane: flat floor from y=-14 to y=6, then smooth 90-deg curve up to z=height
    pts_yz = []
    # Floor
    for i in range(6):
        t = i / 5.0
        pts_yz.append((-14.0 + 20.0 * t, 0.0))
    # Curve radius R = 7.0 centered at (y=6.0, z=7.0)
    R = 7.0
    for i in range(1, 17):
        ang = -math.pi / 2 + (math.pi / 2) * (i / 16.0)
        y = 6.0 + R * math.cos(ang)
        z = R + R * math.sin(ang)
        pts_yz.append((y, z))
    # Back vertical wall
    pts_yz.append((6.0 + R, height))

    half_w = width / 2.0
    cols = 12
    grid = []
    for y, z in pts_yz:
        row = []
        for j in range(cols + 1):
            x = -half_w + width * (j / cols)
            row.append(bm.verts.new((x, y, z)))
        grid.append(row)

    for r in range(len(grid) - 1):
        for c in range(cols):
            bm.faces.new((grid[r][c], grid[r][c + 1], grid[r + 1][c + 1], grid[r + 1][c]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    obj = new_mesh_obj(f"Cyc_{origin_x}", bm, col, mat=mat_parchment, smooth=True, location=(origin_x, 0, 0))
    return obj


def add_studio_lights(col, origin_x, key_energy=1800, key_color=(1.0, 0.94, 0.86), key_pos=(-6.5, -7.5, 9.5), fill_energy=520, rim_energy=680):
    """Warm Anthropic editorial studio lighting rig."""
    # Key Light (soft large studio window sun)
    key_data = bpy.data.lights.new(f"Key_{origin_x}", type="AREA")
    key_data.shape = "RECTANGLE"
    key_data.size = 6.5
    key_data.size_y = 6.5
    key_data.energy = key_energy
    key_data.color = key_color
    key_obj = bpy.data.objects.new(f"Key_{origin_x}", key_data)
    col.objects.link(key_obj)
    key_obj.location = (origin_x + key_pos[0], key_pos[1], key_pos[2])
    direction = Vector((origin_x, 0.0, 1.0)) - key_obj.location
    key_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

    # Soft cool-warm Fill Light
    fill_data = bpy.data.lights.new(f"Fill_{origin_x}", type="AREA")
    fill_data.shape = "RECTANGLE"
    fill_data.size = 10.0
    fill_data.size_y = 8.0
    fill_data.energy = fill_energy
    fill_data.color = (0.93, 0.95, 1.0)
    fill_obj = bpy.data.objects.new(f"Fill_{origin_x}", fill_data)
    col.objects.link(fill_obj)
    fill_obj.location = (origin_x + 8.5, -5.5, 6.0)
    direction = Vector((origin_x, 0.0, 1.0)) - fill_obj.location
    fill_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

    # Back Rim Light (separates silhouettes & warms parchment backdrop)
    rim_data = bpy.data.lights.new(f"Rim_{origin_x}", type="AREA")
    rim_data.shape = "RECTANGLE"
    rim_data.size = 9.0
    rim_data.size_y = 5.0
    rim_data.energy = rim_energy
    rim_data.color = (1.0, 0.90, 0.78)
    rim_obj = bpy.data.objects.new(f"Rim_{origin_x}", rim_data)
    col.objects.link(rim_obj)
    rim_obj.location = (origin_x + 1.5, 6.5, 7.5)
    direction = Vector((origin_x, 0.0, 1.2)) - rim_obj.location
    rim_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

    return key_obj, fill_obj, rim_obj


def add_text_3d(
    col,
    name,
    body,
    font,
    mat,
    size=0.5,
    extrude=0.008,
    bevel=0.0015,
    align_x="LEFT",
    align_y="CENTER",
    space_char=1.06,
    location=(0, 0, 0),
    rotation=(math.pi / 2, 0, 0),
    cast_shadow=False,
):
    curve = bpy.data.curves.new(name=name, type="FONT")
    curve.body = body
    curve.font = font
    curve.size = size
    curve.extrude = extrude
    curve.bevel_depth = bevel
    curve.align_x = align_x
    curve.align_y = align_y
    curve.space_character = space_char
    obj = bpy.data.objects.new(name, curve)
    col.objects.link(obj)
    obj.location = location
    obj.rotation_euler = rotation
    assign_mat(obj, mat)
    obj.visible_shadow = cast_shadow
    return obj


def add_camera_with_target(col, name, lens, loc_start, loc_end, tgt_start, tgt_end, f_start, f_end, fstop=4.5):
    tgt = bpy.data.objects.new(f"{name}_Target", None)
    col.objects.link(tgt)
    tgt.location = tgt_start
    tgt.keyframe_insert("location", frame=f_start)
    tgt.location = tgt_end
    tgt.keyframe_insert("location", frame=f_end)
    set_smooth_ease(tgt)

    cam_data = bpy.data.cameras.new(name)
    cam_data.lens = lens
    cam_data.sensor_width = 36.0
    cam_data.clip_start = 0.05
    cam_data.clip_end = 200.0
    cam_data.dof.use_dof = True
    cam_data.dof.focus_object = tgt
    cam_data.dof.aperture_fstop = fstop

    cam = bpy.data.objects.new(name, cam_data)
    col.objects.link(cam)
    cam.location = loc_start
    cam.keyframe_insert("location", frame=f_start)
    cam.location = loc_end
    cam.keyframe_insert("location", frame=f_end)
    set_smooth_ease(cam)

    track = cam.constraints.new(type="TRACK_TO")
    track.target = tgt
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"

    return cam, tgt


def add_hud_caption(col, cam, fonts, mats, tag, title_cn, subtitle_en, f_start, f_end, margin_x=0.86, margin_y=0.72, depth=4.0, align_x="LEFT"):
    """Attach crisp editorial caption inside camera's exact mathematical safe frustum."""
    lens = cam.data.lens
    sensor_w = cam.data.sensor_width  # 36mm
    half_w = depth * (sensor_w * 0.5) / lens
    half_h = half_w * (9.0 / 16.0)
    # Scale text cleanly proportional to frustum height so visual font size is identical across all lenses!
    u = half_h  # 1.0 unit = half frame height

    px = -margin_x * half_w if align_x == "LEFT" else (margin_x * half_w if align_x == "RIGHT" else 0.0)
    py = margin_y * half_h
    pos = (px, py, -depth)

    root = bpy.data.objects.new(f"HUD_{cam.name}", None)
    col.objects.link(root)
    root.parent = cam
    root.location = (pos[0], pos[1] - 0.06 * u, pos[2])
    root.keyframe_insert("location", frame=f_start)
    root.location = pos
    root.keyframe_insert("location", frame=f_start + 22)
    root.location = pos
    root.keyframe_insert("location", frame=f_end)
    set_smooth_ease(root)

    # Tag (Terracotta)
    t_tag = add_text_3d(
        col, f"{cam.name}_Tag", tag, fonts["cn_reg"], mats["accent_text"],
        size=0.078 * u, extrude=0.001, bevel=0.0, align_x=align_x, space_char=1.18,
        location=(0, 0.145 * u, 0), rotation=(0, 0, 0), cast_shadow=False
    )
    t_tag.parent = root

    # Main Chinese Editorial Line
    t_cn = add_text_3d(
        col, f"{cam.name}_CN", title_cn, fonts["cn_reg"], mats["ink"],
        size=0.148 * u, extrude=0.001, bevel=0.0, align_x=align_x, space_char=1.08,
        location=(0, 0.0, 0), rotation=(0, 0, 0), cast_shadow=False
    )
    t_cn.parent = root

    # Subtle English Subline
    t_en = add_text_3d(
        col, f"{cam.name}_EN", subtitle_en, fonts["en_serif"], mats["ink_muted"],
        size=0.048 * u, extrude=0.001, bevel=0.0, align_x=align_x, space_char=1.14,
        location=(0, -0.125 * u, 0), rotation=(0, 0, 0), cast_shadow=False
    )
    t_en.parent = root

    # Thin Terracotta Editorial Hairline Bar
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bar_w = 0.42 * u
    bar_x = bar_w / 2.0 if align_x == "LEFT" else (-bar_w / 2.0 if align_x == "RIGHT" else 0.0)
    bar = new_mesh_obj(f"{cam.name}_Bar", bm, col, mat=mats["terracotta"], location=(bar_x, -0.072 * u, 0))
    bar.scale = (0.001, 0.006 * u, 0.001)
    bar.visible_shadow = False
    bar.parent = root
    bar.keyframe_insert("scale", frame=f_start)
    bar.scale = (bar_w, 0.006 * u, 0.001)
    bar.keyframe_insert("scale", frame=f_start + 26)
    set_smooth_ease(bar)

    return root


def create_hollow_cylinder_bm(r_outer, r_inner, height, segs=48, z0=0.0):
    bm = bmesh.new()
    ring_bo, ring_bi, ring_to, ring_ti = [], [], [], []
    for i in range(segs):
        a = 2.0 * math.pi * i / segs
        ca, sa = math.cos(a), math.sin(a)
        ring_bo.append(bm.verts.new((r_outer * ca, r_outer * sa, z0)))
        ring_bi.append(bm.verts.new((r_inner * ca, r_inner * sa, z0)))
        ring_to.append(bm.verts.new((r_outer * ca, r_outer * sa, z0 + height)))
        ring_ti.append(bm.verts.new((r_inner * ca, r_inner * sa, z0 + height)))
    for i in range(segs):
        ni = (i + 1) % segs
        bm.faces.new((ring_bo[i], ring_bo[ni], ring_to[ni], ring_to[i]))
        bm.faces.new((ring_bi[ni], ring_bi[i], ring_ti[i], ring_ti[ni]))
        bm.faces.new((ring_to[i], ring_to[ni], ring_ti[ni], ring_ti[i]))
        bm.faces.new((ring_bi[i], ring_bi[ni], ring_bo[ni], ring_bo[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def create_lathe_bm(profile_rz, segs=56):
    """Revolve a list of (radius, z) points around Z axis."""
    bm = bmesh.new()
    rings = []
    for r, z in profile_rz:
        if r <= 1e-5:
            v = bm.verts.new((0.0, 0.0, z))
            rings.append([v])
        else:
            ring = []
            for i in range(segs):
                a = 2.0 * math.pi * i / segs
                ring.append(bm.verts.new((r * math.cos(a), r * math.sin(a), z)))
            rings.append(ring)

    for k in range(len(rings) - 1):
        r0, r1 = rings[k], rings[k + 1]
        if len(r0) == 1 and len(r1) > 1:
            for i in range(segs):
                ni = (i + 1) % segs
                bm.faces.new((r0[0], r1[i], r1[ni]))
        elif len(r0) > 1 and len(r1) == 1:
            for i in range(segs):
                ni = (i + 1) % segs
                bm.faces.new((r0[i], r1[0], r0[ni]))
        elif len(r0) > 1 and len(r1) > 1:
            for i in range(segs):
                ni = (i + 1) % segs
                bm.faces.new((r0[i], r0[ni], r1[ni], r1[i]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


# =============================================================================
# ACT 1: OPENING MONOLITH & ANTHROPIC-STYLE KINETIC ZHANGZHOU EMBLEM
# =============================================================================
def build_act1_opening(mats, fonts):
    ox = 0.0
    col = make_collection("Act1_Opening")
    add_cyclorama(col, ox, mats["parchment"])
    add_studio_lights(col, ox, key_energy=1950, key_pos=(-5.5, -7.0, 8.5), fill_energy=540, rim_energy=760)

    # Tactile sculptural emblem centered slightly left (-1.75, 0, 1.55)
    emblem_root = bpy.data.objects.new("Act1_EmblemRoot", None)
    col.objects.link(emblem_root)
    emblem_root.location = (ox - 1.75, 0.0, 1.65)

    # Matte linen stepped circular plinth beneath emblem
    bm_p = bmesh.new()
    bmesh.ops.create_cone(bm_p, cap_ends=True, cap_tris=False, segments=64, radius1=2.25, radius2=2.20, depth=0.14)
    plinth = new_mesh_obj("Act1_Plinth", bm_p, col, mat=mats["parchment_plinth"], smooth=True, location=(ox - 1.75, 0.0, 0.07))
    add_bevel(plinth, 0.015, 2)

    # Outer Tulou-inspired Concentric Sandstone Ring (tilted gently facing camera)
    bm_ring = create_hollow_cylinder_bm(1.38, 1.12, 0.22, segs=64, z0=-0.11)
    ring_obj = new_mesh_obj("Act1_OuterRing", bm_ring, col, mat=mats["sandstone"], smooth=True)
    add_bevel(ring_obj, 0.018, 2)
    ring_obj.parent = emblem_root
    ring_obj.rotation_euler = (math.radians(78), 0, math.radians(-12))
    ring_obj.scale = (0.01, 0.01, 0.01)
    ring_obj.keyframe_insert("scale", frame=1)
    ring_obj.scale = (1.0, 1.0, 1.0)
    ring_obj.keyframe_insert("scale", frame=42)
    ring_obj.rotation_euler = (math.radians(78), 0, math.radians(16))
    ring_obj.keyframe_insert("rotation_euler", frame=96)
    set_smooth_ease(ring_obj)

    # Inner Thin Terracotta Concentric Halo
    bm_halo = create_hollow_cylinder_bm(1.02, 0.94, 0.14, segs=64, z0=-0.07)
    halo_obj = new_mesh_obj("Act1_InnerHalo", bm_halo, col, mat=mats["terracotta"], smooth=True)
    add_bevel(halo_obj, 0.012, 2)
    halo_obj.parent = emblem_root
    halo_obj.rotation_euler = (math.radians(78), 0, math.radians(18))
    halo_obj.scale = (0.01, 0.01, 0.01)
    halo_obj.keyframe_insert("scale", frame=8)
    halo_obj.scale = (1.0, 1.0, 1.0)
    halo_obj.keyframe_insert("scale", frame=48)
    halo_obj.rotation_euler = (math.radians(78), 0, math.radians(-18))
    halo_obj.keyframe_insert("rotation_euler", frame=96)
    set_smooth_ease(halo_obj)

    # Anthropic-style 12-ray Sculptural Terracotta Starburst (echoing Narcissus + Anthropic spark!)
    spark_pivot = bpy.data.objects.new("Act1_SparkPivot", None)
    col.objects.link(spark_pivot)
    spark_pivot.parent = emblem_root
    spark_pivot.rotation_euler = (math.radians(78), 0, math.radians(-30))
    spark_pivot.keyframe_insert("rotation_euler", frame=1)
    spark_pivot.rotation_euler = (math.radians(78), 0, math.radians(24))
    spark_pivot.keyframe_insert("rotation_euler", frame=96)
    set_smooth_ease(spark_pivot)

    num_rays = 12
    for i in range(num_rays):
        ang = 2.0 * math.pi * i / num_rays
        is_major = (i % 2 == 0)
        ray_len = 0.72 if is_major else 0.50
        ray_w = 0.088 if is_major else 0.062
        ray_d = 0.14 if is_major else 0.10

        bm_r = bmesh.new()
        bmesh.ops.create_cube(bm_r, size=1.0)
        bmesh.ops.scale(bm_r, vec=(ray_len, ray_w, ray_d), verts=bm_r.verts)
        bmesh.ops.translate(bm_r, vec=(ray_len * 0.52 + 0.16, 0.0, 0.0), verts=bm_r.verts)
        mat_r = mats["terracotta"] if is_major else mats["rammed_earth"]
        ray = new_mesh_obj(f"Act1_Ray_{i}", bm_r, col, mat=mat_r, smooth=False)
        add_bevel(ray, 0.024, 3)
        ray.parent = spark_pivot
        ray.rotation_euler = (0, 0, ang)

        f0 = 6 + i * 2
        ray.scale = (0.01, 0.01, 0.01)
        ray.keyframe_insert("scale", frame=f0)
        ray.scale = (1.0, 1.0, 1.0)
        ray.keyframe_insert("scale", frame=f0 + 28)
        set_smooth_ease(ray)

    # Central Brushed Brass Medallion
    bm_c = bmesh.new()
    bmesh.ops.create_cone(bm_c, cap_ends=True, cap_tris=False, segments=48, radius1=0.19, radius2=0.19, depth=0.18)
    core = new_mesh_obj("Act1_Core", bm_c, col, mat=mats["brass"], smooth=True)
    add_bevel(core, 0.02, 2)
    core.parent = spark_pivot

    # Right-side Editorial Typography (standing in warm focal plane)
    tx = ox + 0.35
    ty = 0.15
    title_root = bpy.data.objects.new("Act1_TitleRoot", None)
    col.objects.link(title_root)
    title_root.location = (tx, ty, 1.48)
    title_root.keyframe_insert("location", frame=1)
    title_root.location = (tx, ty, 1.72)
    title_root.keyframe_insert("location", frame=42)
    title_root.location = (tx, ty, 1.72)
    title_root.keyframe_insert("location", frame=96)
    set_smooth_ease(title_root)

    t_eyebrow = add_text_3d(
        col, "Act1_Eyebrow", "FUJIAN  ·  CHINA", fonts["en_serif"], mats["accent_text"],
        size=0.16, extrude=0.005, bevel=0.001, space_char=1.22,
        location=(0, 0, 0.62), rotation=(math.pi / 2, 0, 0), cast_shadow=False
    )
    t_eyebrow.parent = title_root

    t_main = add_text_3d(
        col, "Act1_MainTitle", "漳  州", fonts["cn_reg"], mats["ink"],
        size=0.88, extrude=0.018, bevel=0.003, space_char=1.10,
        location=(-0.03, 0, 0.04), rotation=(math.pi / 2, 0, 0), cast_shadow=False
    )
    t_main.parent = title_root

    # Editorial Rule Bar
    bm_bar = bmesh.new()
    bmesh.ops.create_cube(bm_bar, size=1.0)
    bar = new_mesh_obj("Act1_RuleBar", bm_bar, col, mat=mats["terracotta"], location=(1.15, 0, -0.38))
    bar.visible_shadow = False
    bar.parent = title_root
    bar.scale = (0.01, 0.012, 0.018)
    bar.keyframe_insert("scale", frame=12)
    bar.scale = (2.30, 0.012, 0.018)
    bar.keyframe_insert("scale", frame=48)
    set_smooth_ease(bar)

    t_sub = add_text_3d(
        col, "Act1_SubCN", "山海之间，慢下来", fonts["cn_light"], mats["ink"],
        size=0.25, extrude=0.006, bevel=0.001, space_char=1.18,
        location=(0, 0, -0.68), rotation=(math.pi / 2, 0, 0), cast_shadow=False
    )
    t_sub.parent = title_root

    t_en = add_text_3d(
        col, "Act1_SubEN", "Where Earth Meets Sea", fonts["en_serif"], mats["ink_muted"],
        size=0.155, extrude=0.004, bevel=0.001, space_char=1.08,
        location=(0, 0, -0.98), rotation=(math.pi / 2, 0, 0), cast_shadow=False
    )
    t_en.parent = title_root

    cam, _ = add_camera_with_target(
        col, "Cam_Act1", lens=55.0,
        loc_start=(ox - 0.15, -10.8, 2.35),
        loc_end=(ox - 0.20, -9.4, 1.92),
        tgt_start=(ox - 0.18, 0.0, 1.62),
        tgt_end=(ox - 0.18, 0.0, 1.62),
        f_start=1, f_end=96, fstop=5.6,
    )
    return cam


# =============================================================================
# ACT 2: FUJIAN TULOU — TIANLUOKENG ("四菜一汤") ARCHITECTURAL DIORAMA
# =============================================================================
def _build_round_tulou(col, name, radius, height, mats, oval_scale=(1.0, 1.0), segs=48):
    root = bpy.data.objects.new(name, None)
    col.objects.link(root)

    wall_t = radius * 0.24
    r_in = radius - wall_t

    # 1. Stone foundation ring
    bm_base = create_hollow_cylinder_bm(radius + 0.05, r_in - 0.02, 0.16, segs=segs, z0=0.0)
    base = new_mesh_obj(f"{name}_Base", bm_base, col, mat=mats["sandstone"], smooth=True)
    base.parent = root

    # 2. Rammed-earth ochre main circular wall
    bm_wall = create_hollow_cylinder_bm(radius, r_in, height, segs=segs, z0=0.16)
    wall = new_mesh_obj(f"{name}_Wall", bm_wall, col, mat=mats["rammed_earth"], smooth=True)
    wall.parent = root

    # 3. Inner courtyard paved floor & warm central Ancestral Pavilion
    bm_fl = bmesh.new()
    bmesh.ops.create_cone(bm_fl, cap_ends=True, cap_tris=False, segments=segs, radius1=r_in + 0.02, radius2=r_in + 0.02, depth=0.14)
    fl = new_mesh_obj(f"{name}_Courtyard", bm_fl, col, mat=mats["sandstone"], smooth=True, location=(0, 0, 0.07))
    fl.parent = root

    # Inner dark timber corridor rings (2 tiers)
    for tier_z in [0.16 + height * 0.38, 0.16 + height * 0.70]:
        bm_bal = create_hollow_cylinder_bm(r_in + 0.01, r_in - 0.09, 0.06, segs=segs, z0=tier_z)
        bal = new_mesh_obj(f"{name}_Bal_{tier_z:.2f}", bm_bal, col, mat=mats["dark_wood"], smooth=True)
        bal.parent = root

    # Inner Ancestral Hall miniature + warm courtyard glow
    hall_r = r_in * 0.42
    bm_h = bmesh.new()
    bmesh.ops.create_cone(bm_h, cap_ends=True, cap_tris=False, segments=24, radius1=hall_r, radius2=hall_r, depth=height * 0.34)
    hall = new_mesh_obj(f"{name}_Hall", bm_h, col, mat=mats["rammed_earth"], smooth=True, location=(0, 0, 0.14 + height * 0.17))
    hall.parent = root

    bm_hr = bmesh.new()
    bmesh.ops.create_cone(bm_hr, cap_ends=True, cap_tris=False, segments=24, radius1=hall_r * 1.25, radius2=0.05, depth=0.18)
    hroof = new_mesh_obj(f"{name}_HallRoof", bm_hr, col, mat=mats["dark_roof_tile"], smooth=True, location=(0, 0, 0.14 + height * 0.34 + 0.09))
    hroof.parent = root

    # Warm courtyard glow ring
    bm_gl = bmesh.new()
    bmesh.ops.create_cone(bm_gl, cap_ends=True, cap_tris=False, segments=24, radius1=hall_r * 0.9, radius2=hall_r * 0.9, depth=0.08)
    gl = new_mesh_obj(f"{name}_WarmCore", bm_gl, col, mat=mats["warm_window"], smooth=True, location=(0, 0, 0.24))
    gl.parent = root

    # 4. Exterior upper-story window ring (classic small Tulou defensive windows!)
    num_win = max(16, int(radius * 22))
    bm_win = bmesh.new()
    for row_frac in [0.58, 0.80]:
        wz = 0.16 + height * row_frac
        for i in range(num_win):
            a = 2.0 * math.pi * i / num_win
            cx = (radius + 0.005) * math.cos(a)
            cy = (radius + 0.005) * math.sin(a)
            m = Matrix.Translation((cx, cy, wz)) @ Matrix.Rotation(a, 4, "Z") @ Matrix.Scale(0.035, 4, (1, 0, 0)) @ Matrix.Scale(0.065, 4, (0, 1, 0)) @ Matrix.Scale(0.075, 4, (0, 0, 1))
            bmesh.ops.create_cube(bm_win, size=1.0, matrix=m)
    win_obj = new_mesh_obj(f"{name}_Windows", bm_win, col, mat=mats["dark_wood"], smooth=False)
    win_obj.parent = root

    # 5. Sweeping Overhanging Conical-Ring Terracotta Tile Roof
    z_eave = 0.16 + height - 0.03
    z_ridge = z_eave + 0.24
    r_eave_out = radius + 0.24
    r_eave_in = r_in - 0.14
    r_mid = (radius + r_in) * 0.5 + 0.02

    bm_roof = bmesh.new()
    rings_spec = [
        (r_eave_out, z_eave - 0.04),
        (r_eave_out, z_eave),
        (r_mid, z_ridge),
        (r_eave_in, z_eave),
        (r_eave_in, z_eave - 0.04),
        (r_mid, z_ridge - 0.06),
    ]
    rings = []
    for rr, zz in rings_spec:
        ring = []
        for i in range(segs):
            a = 2.0 * math.pi * i / segs
            ring.append(bm_roof.verts.new((rr * math.cos(a), rr * math.sin(a), zz)))
        rings.append(ring)
    n_sp = len(rings)
    for k in range(n_sp):
        r0 = rings[k]
        r1 = rings[(k + 1) % n_sp]
        for i in range(segs):
            ni = (i + 1) % segs
            bm_roof.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
    bmesh.ops.recalc_face_normals(bm_roof, faces=bm_roof.faces)
    roof = new_mesh_obj(f"{name}_Roof", bm_roof, col, mat=mats["terracotta_roof"], smooth=True)
    roof.parent = root

    # Radial roof tile ribs for tactile architectural crispness
    bm_ribs = bmesh.new()
    rib_cnt = 36
    for i in range(rib_cnt):
        a = 2.0 * math.pi * i / rib_cnt
        p0 = Vector((r_mid * math.cos(a), r_mid * math.sin(a), z_ridge + 0.008))
        p1 = Vector((r_eave_out * math.cos(a), r_eave_out * math.sin(a), z_eave + 0.008))
        mid = (p0 + p1) * 0.5
        vec = p1 - p0
        rot = vec.to_track_quat("X", "Z").to_matrix().to_4x4()
        m = Matrix.Translation(mid) @ rot @ Matrix.Diagonal((vec.length, 0.022, 0.018, 1.0))
        bmesh.ops.create_cube(bm_ribs, size=1.0, matrix=m)
    ribs = new_mesh_obj(f"{name}_Ribs", bm_ribs, col, mat=mats["dark_roof_tile"], smooth=False)
    ribs.parent = root

    root.scale = (oval_scale[0], oval_scale[1], 1.0)
    return root


def _build_square_tulou(col, name, half_size, height, mats):
    """Central square Tulou (步云楼) with hollow courtyard & pitched 4-sided terracotta roof."""
    root = bpy.data.objects.new(name, None)
    col.objects.link(root)

    wt = half_size * 0.28
    hi = half_size - wt

    def make_square_ring(ho, hi_, z0, h):
        bm = bmesh.new()
        co = [(-ho, -ho), (ho, -ho), (ho, ho), (-ho, ho)]
        ci = [(-hi_, -hi_), (hi_, -hi_), (hi_, hi_), (-hi_, hi_)]
        vbo = [bm.verts.new((x, y, z0)) for x, y in co]
        vbi = [bm.verts.new((x, y, z0)) for x, y in ci]
        vto = [bm.verts.new((x, y, z0 + h)) for x, y in co]
        vti = [bm.verts.new((x, y, z0 + h)) for x, y in ci]
        for i in range(4):
            ni = (i + 1) % 4
            bm.faces.new((vbo[i], vbo[ni], vto[ni], vto[i]))
            bm.faces.new((vbi[ni], vbi[i], vti[i], vti[ni]))
            bm.faces.new((vto[i], vto[ni], vti[ni], vti[i]))
            bm.faces.new((vbi[i], vbi[ni], vbo[ni], vbo[i]))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        return bm

    base = new_mesh_obj(f"{name}_Base", make_square_ring(half_size + 0.05, hi - 0.02, 0.0, 0.16), col, mat=mats["sandstone"])
    add_bevel(base, 0.02, 2)
    base.parent = root

    wall = new_mesh_obj(f"{name}_Wall", make_square_ring(half_size, hi, 0.16, height), col, mat=mats["rammed_earth"])
    add_bevel(wall, 0.03, 2)
    wall.parent = root

    # Courtyard floor + warm core
    bm_fl = bmesh.new()
    bmesh.ops.create_cube(bm_fl, size=1.0)
    bmesh.ops.scale(bm_fl, vec=(hi * 2.02, hi * 2.02, 0.14), verts=bm_fl.verts)
    fl = new_mesh_obj(f"{name}_Floor", bm_fl, col, mat=mats["sandstone"], location=(0, 0, 0.07))
    fl.parent = root

    bm_gl = bmesh.new()
    bmesh.ops.create_cube(bm_gl, size=1.0)
    bmesh.ops.scale(bm_gl, vec=(hi * 1.15, hi * 1.15, 0.18), verts=bm_gl.verts)
    gl = new_mesh_obj(f"{name}_Glow", bm_gl, col, mat=mats["warm_window"], location=(0, 0, 0.22))
    gl.parent = root

    # Windows on all 4 facades
    bm_w = bmesh.new()
    for row_frac in [0.56, 0.79]:
        wz = 0.16 + height * row_frac
        for side in range(4):
            ang = side * math.pi / 2
            for k in range(-3, 4):
                off = k * (half_size * 0.24)
                local = Matrix.Rotation(ang, 4, "Z") @ Matrix.Translation((half_size + 0.005, off, wz))
                m = local @ Matrix.Diagonal((0.03, 0.065, 0.075, 1.0))
                bmesh.ops.create_cube(bm_w, size=1.0, matrix=m)
    wobj = new_mesh_obj(f"{name}_Win", bm_w, col, mat=mats["dark_wood"])
    wobj.parent = root

    # Pitched 4-sided overhanging terracotta roof
    z_e = 0.16 + height - 0.02
    z_r = z_e + 0.28
    ho = half_size + 0.22
    hi_r = hi - 0.12
    hm = (half_size + hi) * 0.5 + 0.02

    bm_rf = bmesh.new()
    specs = [(ho, z_e - 0.04), (ho, z_e), (hm, z_r), (hi_r, z_e), (hi_r, z_e - 0.04), (hm, z_r - 0.06)]
    rings = []
    for s, z in specs:
        rings.append([bm_rf.verts.new((sx * s, sy * s, z)) for sx, sy in [(-1, -1), (1, -1), (1, 1), (-1, 1)]])
    for k in range(len(rings)):
        r0, r1 = rings[k], rings[(k + 1) % len(rings)]
        for i in range(4):
            ni = (i + 1) % 4
            bm_rf.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
    bmesh.ops.recalc_face_normals(bm_rf, faces=bm_rf.faces)
    roof = new_mesh_obj(f"{name}_Roof", bm_rf, col, mat=mats["terracotta_roof"])
    add_bevel(roof, 0.015, 2)
    roof.parent = root

    return root


def _add_sculpted_tree(col, name, loc, scale, mats):
    bm_t = bmesh.new()
    bmesh.ops.create_cone(bm_t, cap_ends=True, cap_tris=False, segments=10, radius1=0.055 * scale, radius2=0.028 * scale, depth=0.38 * scale)
    trunk = new_mesh_obj(f"{name}_Trunk", bm_t, col, mat=mats["dark_wood"], smooth=True, location=(loc[0], loc[1], loc[2] + 0.19 * scale))

    bm_c = bmesh.new()
    offsets = [(0, 0, 0.42), (0.14, 0.08, 0.34), (-0.13, 0.06, 0.36), (0.04, -0.13, 0.33)]
    radii = [0.24, 0.17, 0.16, 0.15]
    for (dx, dy, dz), rad in zip(offsets, radii):
        m = Matrix.Translation((dx * scale, dy * scale, dz * scale))
        bmesh.ops.create_icosphere(bm_c, subdivisions=3, radius=rad * scale, matrix=m)
    canopy = new_mesh_obj(f"{name}_Canopy", bm_c, col, mat=mats["sage_dark"], smooth=True, location=loc)
    return trunk, canopy


def build_act2_tulou(mats, fonts):
    ox = 80.0
    col = make_collection("Act2_Tulou")
    add_cyclorama(col, ox, mats["parchment"])
    add_studio_lights(col, ox, key_energy=2100, key_pos=(-7.0, -7.0, 10.5), fill_energy=580, rim_energy=720)

    # Museum Diorama Stepped Base Plinth
    bm_b0 = bmesh.new()
    bmesh.ops.create_cone(bm_b0, cap_ends=True, cap_tris=False, segments=72, radius1=5.55, radius2=5.48, depth=0.22)
    base0 = new_mesh_obj("Act2_DioramaBase", bm_b0, col, mat=mats["parchment_plinth"], smooth=True, location=(ox, 0, 0.11))
    add_bevel(base0, 0.02, 2)

    # Terraced Sage-Clay Mountain Contour Layers (sculpted Fujian hillside!)
    terrace_specs = [
        (5.15, 0.24, 0.22, (0.0, 0.0)),
        (4.45, 0.22, 0.44, (-0.15, 0.28)),
        (3.55, 0.20, 0.65, (-0.25, 0.55)),
        (2.45, 0.18, 0.84, (-0.20, 0.85)),
    ]
    for idx, (rad, depth, z0, (dx, dy)) in enumerate(terrace_specs):
        bm_t = bmesh.new()
        bmesh.ops.create_cone(bm_t, cap_ends=True, cap_tris=False, segments=72, radius1=rad, radius2=rad * 0.96, depth=depth)
        # Subtle organic undulation to terrace edge
        for v in bm_t.verts:
            ang = math.atan2(v.co.y, v.co.x)
            wobble = 1.0 + 0.045 * math.sin(ang * 3.0 + idx * 1.1) + 0.025 * math.cos(ang * 5.0 - idx)
            v.co.x *= wobble
            v.co.y *= wobble
        t_obj = new_mesh_obj(f"Act2_Terrace_{idx}", bm_t, col, mat=mats["sage_hill"], smooth=True, location=(ox + dx, dy, z0 + depth * 0.5))
        add_bevel(t_obj, 0.03, 2)

    # Tianluokeng "Four Dishes and One Soup" ("四菜一汤") Layout!
    tulou_configs = [
        ("square", "Tulou_Buyun_Center", (0.0, 0.30, 0.82), 0.72, 1.05, (1.0, 1.0), 99),
        ("round", "Tulou_Zhenchang_NW", (-1.85, 1.45, 0.76), 0.84, 0.96, (1.0, 1.0), 107),
        ("round", "Tulou_Ruiyun_NE", (1.85, 1.40, 0.72), 0.82, 0.94, (1.0, 1.0), 114),
        ("round", "Tulou_Hechang_SE", (1.65, -1.25, 0.56), 0.86, 0.98, (1.0, 1.0), 121),
        ("round", "Tulou_Wenchang_SW_Oval", (-1.75, -1.18, 0.58), 0.82, 0.92, (1.22, 0.86), 128),
    ]

    for kind, name, (lx, ly, lz), size, h, oscale, f_rise in tulou_configs:
        if kind == "square":
            t_root = _build_square_tulou(col, name, size, h, mats)
        else:
            t_root = _build_round_tulou(col, name, size, h, mats, oval_scale=oscale)
        # Smooth architectural rising animation from the terraced hills
        t_root.location = (ox + lx, ly, lz - 1.15)
        t_root.keyframe_insert("location", frame=f_rise)
        t_root.location = (ox + lx, ly, lz)
        t_root.keyframe_insert("location", frame=f_rise + 34)
        set_smooth_ease(t_root)

    # Sculpted Miniature Tea/Banyan Trees nestled around the terraces
    tree_spots = [
        (-3.3, 0.4, 0.46, 0.95), (-3.0, -2.0, 0.42, 0.85), (3.2, 0.2, 0.46, 1.0),
        (2.8, 2.3, 0.62, 0.80), (-0.4, 2.7, 0.80, 0.92), (0.3, -2.5, 0.44, 0.88),
        (3.4, -1.8, 0.42, 0.78), (-2.6, 2.5, 0.64, 0.75), (1.1, 2.6, 0.66, 0.72),
    ]
    for idx, (tx, ty, tz, sc) in enumerate(tree_spots):
        _add_sculpted_tree(col, f"Act2_Tree_{idx}", (ox + tx, ty, tz), sc, mats)

    # Soft warm point light floating gently inside the cluster for subtle courtyard warmth
    pl_data = bpy.data.lights.new("Act2_CourtyardWarmth", type="POINT")
    pl_data.energy = 160
    pl_data.color = (1.0, 0.76, 0.45)
    pl_data.shadow_soft_size = 0.8
    pl_obj = bpy.data.objects.new("Act2_CourtyardWarmth", pl_data)
    col.objects.link(pl_obj)
    pl_obj.location = (ox, 0.2, 2.2)

    cam, _ = add_camera_with_target(
        col, "Cam_Act2", lens=56.0,
        loc_start=(ox - 6.4, -13.6, 9.8),
        loc_end=(ox + 4.4, -12.8, 7.2),
        tgt_start=(ox - 0.15, 0.25, 1.35),
        tgt_end=(ox + 0.05, 0.35, 1.25),
        f_start=97, f_end=192, fstop=8.0,
    )
    add_hud_caption(
        col, cam, fonts, mats,
        tag="01 · 福建土楼",
        title_cn="围合百年的秩序",
        subtitle_en="TIANLUOKENG TULOU  ·  HARMONY IN EARTH",
        f_start=97, f_end=192, margin_x=0.87, margin_y=0.72, depth=4.0, align_x="LEFT",
    )
    return cam


# =============================================================================
# ACT 3: ZHANGZHOU ANCIENT CITY — MINNAN RED BRICK & SWALLOWTAIL ROOF (燕尾脊)
# =============================================================================
def _build_swallowtail_roof(col, name, span_x, depth_y, z_base, mats, origin):
    """Build authentic Minnan curved gable roof with sweeping bifurcated swallowtail ridge (燕尾脊)."""
    root = bpy.data.objects.new(name, None)
    col.objects.link(root)
    root.location = (origin[0], origin[1], z_base)

    # 1. Curved dual-slope terracotta roof surface (saddle curve dipping softly at middle, sweeping up at ends!)
    nx, ny = 36, 16
    bm = bmesh.new()
    half_x = span_x * 0.5
    half_y = depth_y * 0.5
    ridge_h = 1.25

    def roof_z(u, v):
        # u in [-1, 1] along X; v in [-1, 1] along Y
        # Authentic Minnan curved ridge rises gently toward both ends (u^2)
        ridge_lift = 0.28 * (u ** 2) + 0.10 * (u ** 4)
        # Concave pitched slope from ridge (v=0) down to eaves (|v|=1)
        slope = ridge_h * ((1.0 - abs(v)) ** 1.28)
        eave_lift = 0.14 * (u ** 2) * (abs(v) ** 1.5)
        return slope + ridge_lift * (1.0 - 0.55 * abs(v)) + eave_lift

    # Top and bottom shell for clean thickness
    thick = 0.09
    top_grid, bot_grid = [], []
    for ix in range(nx + 1):
        u = -1.0 + 2.0 * (ix / nx)
        x = u * half_x
        row_t, row_b = [], []
        for iy in range(ny + 1):
            v = -1.0 + 2.0 * (iy / ny)
            y = v * half_y
            z = roof_z(u, v)
            row_t.append(bm.verts.new((x, y, z)))
            row_b.append(bm.verts.new((x, y, z - thick)))
        top_grid.append(row_t)
        bot_grid.append(row_b)

    for ix in range(nx):
        for iy in range(ny):
            bm.faces.new((top_grid[ix][iy], top_grid[ix + 1][iy], top_grid[ix + 1][iy + 1], top_grid[ix][iy + 1]))
            bm.faces.new((bot_grid[ix][iy], bot_grid[ix][iy + 1], bot_grid[ix + 1][iy + 1], bot_grid[ix + 1][iy]))
    # Stitch edges
    for ix in range(nx):
        bm.faces.new((top_grid[ix][0], bot_grid[ix][0], bot_grid[ix + 1][0], top_grid[ix + 1][0]))
        bm.faces.new((top_grid[ix][ny], top_grid[ix + 1][ny], bot_grid[ix + 1][ny], bot_grid[ix][ny]))
    for iy in range(ny):
        bm.faces.new((top_grid[0][iy], top_grid[0][iy + 1], bot_grid[0][iy + 1], bot_grid[0][iy]))
        bm.faces.new((top_grid[nx][iy], bot_grid[nx][iy], bot_grid[nx][iy + 1], top_grid[nx][iy + 1]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    roof_mesh = new_mesh_obj(f"{name}_Shell", bm, col, mat=mats["terracotta_roof"], smooth=True)
    roof_mesh.parent = root

    # 2. Ribbed cylindrical barrel tile rows running from ridge to eaves
    bm_tiles = bmesh.new()
    tile_cols = 28
    for ic in range(tile_cols + 1):
        u = -0.96 + 1.92 * (ic / tile_cols)
        x = u * half_x
        for sign_y in (-1.0, 1.0):
            pts = []
            for s in range(7):
                v = sign_y * (0.04 + 0.96 * (s / 6.0))
                pts.append(Vector((x, v * half_y, roof_z(u, v) + 0.025)))
            for s in range(len(pts) - 1):
                p0, p1 = pts[s], pts[s + 1]
                mid = (p0 + p1) * 0.5
                vec = p1 - p0
                rot = vec.to_track_quat("Z", "X").to_matrix().to_4x4()
                m = Matrix.Translation(mid) @ rot
                bmesh.ops.create_cone(bm_tiles, cap_ends=True, cap_tris=False, segments=8, radius1=0.032, radius2=0.032, depth=vec.length + 0.02, matrix=m)
    tiles = new_mesh_obj(f"{name}_Tiles", bm_tiles, col, mat=mats["terracotta"], smooth=True)
    tiles.parent = root

    # 3. Iconic Bifurcated Sweeping Swallowtail Main Ridge (燕尾脊!)
    bm_ridge = bmesh.new()
    segs_r = 44
    # Central main ridge extending out past the gable and curving sharply upward!
    pts_main = []
    for i in range(segs_r + 1):
        t = -1.0 + 2.0 * (i / segs_r)
        # Span out to 1.24 * half_x with graceful upward sweep at tips
        x = t * (half_x * 1.22)
        if abs(t) <= 0.82:
            u_clamped = t / 0.82
            z = roof_z(u_clamped, 0.0) + 0.11
            rad_y = 0.085
            rad_z = 0.13
        else:
            extra = (abs(t) - 0.82) / 0.18
            z = roof_z(1.0, 0.0) + 0.11 + 0.42 * (extra ** 1.65)
            rad_y = 0.085 * (1.0 - 0.62 * extra)
            rad_z = 0.13 * (1.0 - 0.58 * extra)
        pts_main.append((x, z, rad_y, rad_z))

    # Build tapered rectangular-beveled ridge bar along pts_main
    r_rings = []
    for x, z, ry, rz in pts_main:
        ring = [
            bm_ridge.verts.new((x, -ry, z - rz * 0.7)),
            bm_ridge.verts.new((x, ry, z - rz * 0.7)),
            bm_ridge.verts.new((x, ry * 0.75, z + rz)),
            bm_ridge.verts.new((x, -ry * 0.75, z + rz)),
        ]
        r_rings.append(ring)
    for k in range(len(r_rings) - 1):
        r0, r1 = r_rings[k], r_rings[k + 1]
        for j in range(4):
            nj = (j + 1) % 4
            bm_ridge.faces.new((r0[j], r1[j], r1[nj], r0[nj]))
    bm_ridge.faces.new(r_rings[0][::-1])
    bm_ridge.faces.new(r_rings[-1])

    # Add the signature split twin "swallowtail" fork tips at both ends!
    for end_sign in (-1.0, 1.0):
        base_x = end_sign * half_x * 1.12
        base_z = roof_z(1.0, 0.0) + 0.28
        for fork_sign in (-1.0, 1.0):
            f_rings = []
            for k in range(10):
                ft = k / 9.0
                fx = base_x + end_sign * (0.42 * ft + 0.10 * ft * ft)
                fy = fork_sign * (0.04 + 0.22 * (ft ** 1.35))
                fz = base_z + 0.46 * (ft ** 1.45)
                rw = 0.042 * (1.0 - 0.72 * ft)
                rh = 0.055 * (1.0 - 0.70 * ft)
                f_rings.append([
                    bm_ridge.verts.new((fx, fy - rw, fz - rh)),
                    bm_ridge.verts.new((fx, fy + rw, fz - rh)),
                    bm_ridge.verts.new((fx, fy + rw * 0.6, fz + rh)),
                    bm_ridge.verts.new((fx, fy - rw * 0.6, fz + rh)),
                ])
            for k in range(len(f_rings) - 1):
                r0, r1 = f_rings[k], f_rings[k + 1]
                for j in range(4):
                    nj = (j + 1) % 4
                    bm_ridge.faces.new((r0[j], r1[j], r1[nj], r0[nj]))
            bm_ridge.faces.new(f_rings[-1])

    bmesh.ops.recalc_face_normals(bm_ridge, faces=bm_ridge.faces)
    ridge = new_mesh_obj(f"{name}_SwallowtailRidge", bm_ridge, col, mat=mats["sandstone"], smooth=True)
    ridge.parent = root
    return root


def _add_swaying_lantern(col, name, anchor_loc, mats, f_start, f_end, phase=0.0):
    pivot = bpy.data.objects.new(f"{name}_Pivot", None)
    col.objects.link(pivot)
    pivot.location = anchor_loc

    # Cord
    bm_cord = bmesh.new()
    bmesh.ops.create_cone(bm_cord, cap_ends=True, cap_tris=False, segments=8, radius1=0.012, radius2=0.012, depth=0.38)
    cord = new_mesh_obj(f"{name}_Cord", bm_cord, col, mat=mats["dark_wood"], location=(0, 0, -0.19))
    cord.parent = pivot

    # Sculpted ribbed lantern globe
    prof = [
        (0.0, -0.78), (0.09, -0.76), (0.14, -0.72), (0.21, -0.64),
        (0.24, -0.56), (0.21, -0.48), (0.14, -0.41), (0.09, -0.38), (0.0, -0.36)
    ]
    bm_g = create_lathe_bm(prof, segs=24)
    globe = new_mesh_obj(f"{name}_Globe", bm_g, col, mat=mats["lantern_glow"], smooth=True)
    globe.parent = pivot

    # Brass top & bottom collars + tassel
    for zz in (-0.38, -0.75):
        bm_c = bmesh.new()
        bmesh.ops.create_cone(bm_c, cap_ends=True, cap_tris=False, segments=20, radius1=0.105, radius2=0.105, depth=0.045)
        cap = new_mesh_obj(f"{name}_Cap_{zz:.2f}", bm_c, col, mat=mats["brass"], smooth=True, location=(0, 0, zz))
        cap.parent = pivot

    bm_tas = bmesh.new()
    bmesh.ops.create_cone(bm_tas, cap_ends=True, cap_tris=False, segments=12, radius1=0.028, radius2=0.014, depth=0.22)
    tas = new_mesh_obj(f"{name}_Tassel", bm_tas, col, mat=mats["terracotta"], smooth=True, location=(0, 0, -0.88))
    tas.parent = pivot

    # Warm point light inside lantern
    pl = bpy.data.lights.new(f"{name}_Light", type="POINT")
    pl.energy = 110
    pl.color = (1.0, 0.62, 0.30)
    pl.shadow_soft_size = 0.25
    pl_obj = bpy.data.objects.new(f"{name}_Light", pl)
    col.objects.link(pl_obj)
    pl_obj.location = (0, 0, -0.56)
    pl_obj.parent = pivot

    # Gentle breeze sway animation
    steps = 5
    for k in range(steps + 1):
        fr = int(f_start + (f_end - f_start) * (k / steps))
        ang = math.radians(4.8) * math.sin(k * math.pi * 0.85 + phase)
        pivot.rotation_euler = (0.0, ang, 0.0)
        pivot.keyframe_insert("rotation_euler", frame=fr)
    set_smooth_ease(pivot)
    return pivot


def build_act3_ancient_city(mats, fonts):
    ox = 160.0
    col = make_collection("Act3_AncientCity")
    add_cyclorama(col, ox, mats["parchment"])
    # Golden late-afternoon raking light for dramatic Minnan terracotta shadows!
    add_studio_lights(col, ox, key_energy=2350, key_color=(1.0, 0.88, 0.74), key_pos=(-9.0, -6.5, 6.2), fill_energy=480, rim_energy=820)

    # Architectural Courtyard Stone Plinth
    bm_pl = bmesh.new()
    bmesh.ops.create_cube(bm_pl, size=1.0)
    bmesh.ops.scale(bm_pl, vec=(9.6, 6.8, 0.24), verts=bm_pl.verts)
    plinth = new_mesh_obj("Act3_Plinth", bm_pl, col, mat=mats["parchment_plinth"], location=(ox, 0, 0.12))
    add_bevel(plinth, 0.025, 2)

    # Courtyard Granite Paving Slabs
    bm_pav = bmesh.new()
    for ix in range(-4, 5):
        for iy in range(-2, 3):
            m = Matrix.Translation((ix * 0.92, iy * 0.92 - 0.5, 0.255)) @ Matrix.Diagonal((0.86, 0.86, 0.04, 1.0))
            bmesh.ops.create_cube(bm_pav, size=1.0, matrix=m)
    pavers = new_mesh_obj("Act3_Pavers", bm_pav, col, mat=mats["sandstone"], location=(ox, 0, 0))
    add_bevel(pavers, 0.008, 1)

    # Main Minnan Red-Brick Hall (红砖古厝) at y = +0.75
    hall_y = 0.85
    # 1. White granite plinth base (白石裙堵)
    bm_hb = bmesh.new()
    bmesh.ops.create_cube(bm_hb, size=1.0)
    bmesh.ops.scale(bm_hb, vec=(5.6, 2.8, 0.62), verts=bm_hb.verts)
    hb = new_mesh_obj("Act3_HallBase", bm_hb, col, mat=mats["sandstone"], location=(ox, hall_y, 0.24 + 0.31))
    add_bevel(hb, 0.02, 2)

    # 2. Minnan Red Brick Upper Wall
    bm_hw = bmesh.new()
    bmesh.ops.create_cube(bm_hw, size=1.0)
    bmesh.ops.scale(bm_hw, vec=(5.45, 2.65, 1.85), verts=bm_hw.verts)
    hw = new_mesh_obj("Act3_HallWalls", bm_hw, col, mat=mats["minnan_brick"], location=(ox, hall_y, 0.86 + 0.925))
    add_bevel(hw, 0.02, 2)

    # 3. Carved Sandstone Corner Pilasters & Wooden Front Colonnade
    for sx in (-2.58, -1.25, 1.25, 2.58):
        bm_c = bmesh.new()
        bmesh.ops.create_cone(bm_c, cap_ends=True, cap_tris=False, segments=20, radius1=0.11, radius2=0.095, depth=2.32)
        mat_col = mats["sandstone"] if abs(sx) > 2.0 else mats["dark_wood"]
        col_o = new_mesh_obj(f"Act3_Col_{sx:.2f}", bm_c, col, mat=mat_col, smooth=True, location=(ox + sx, hall_y - 1.48, 0.24 + 1.16))

    # Front Porch Stone Step & Warm Timber Doorway with Glowing Interior Window
    bm_step = bmesh.new()
    bmesh.ops.create_cube(bm_step, size=1.0)
    bmesh.ops.scale(bm_step, vec=(5.8, 0.72, 0.18), verts=bm_step.verts)
    step = new_mesh_obj("Act3_Step", bm_step, col, mat=mats["sandstone"], location=(ox, hall_y - 1.55, 0.33))
    add_bevel(step, 0.015, 2)

    # Carved Recessed Timber Doorway + Warm Interior Glow (proud of granite base & brick wall)
    bm_df = bmesh.new()
    bmesh.ops.create_cube(bm_df, size=1.0)
    bmesh.ops.scale(bm_df, vec=(1.46, 0.16, 1.78), verts=bm_df.verts)
    df = new_mesh_obj("Act3_DoorFrame", bm_df, col, mat=mats["dark_wood"], location=(ox, hall_y - 1.38, 0.24 + 0.96))

    bm_dg = bmesh.new()
    bmesh.ops.create_cube(bm_dg, size=1.0)
    bmesh.ops.scale(bm_dg, vec=(1.14, 0.16, 1.50), verts=bm_dg.verts)
    dg = new_mesh_obj("Act3_DoorGlow", bm_dg, col, mat=mats["warm_window"], location=(ox, hall_y - 1.40, 0.24 + 0.92))

    # Decorative carved wooden lattice bars over doorway
    bm_lat = bmesh.new()
    for dx in (-0.36, 0.0, 0.36):
        m = Matrix.Translation((dx, hall_y - 1.49, 1.16)) @ Matrix.Diagonal((0.035, 0.03, 1.50, 1.0))
        bmesh.ops.create_cube(bm_lat, size=1.0, matrix=m)
    for dz in (0.72, 1.16, 1.56):
        m = Matrix.Translation((0.0, hall_y - 1.49, dz)) @ Matrix.Diagonal((1.16, 0.03, 0.035, 1.0))
        bmesh.ops.create_cube(bm_lat, size=1.0, matrix=m)
    lat = new_mesh_obj("Act3_DoorLattice", bm_lat, col, mat=mats["dark_wood"], location=(ox, 0, 0))

    # Two side octagonal stone-framed warm windows
    for wx in (-1.92, 1.92):
        bm_wf = create_hollow_cylinder_bm(0.38, 0.28, 0.14, segs=8, z0=-0.07)
        wf = new_mesh_obj(f"Act3_OctWin_{wx:.1f}", bm_wf, col, mat=mats["sandstone"], location=(ox + wx, hall_y - 1.34, 1.62))
        wf.rotation_euler = (math.pi / 2, math.radians(22.5), 0)
        bm_wg = bmesh.new()
        bmesh.ops.create_cone(bm_wg, cap_ends=True, cap_tris=False, segments=8, radius1=0.29, radius2=0.29, depth=0.06)
        wg = new_mesh_obj(f"Act3_OctGlow_{wx:.1f}", bm_wg, col, mat=mats["warm_window"], location=(ox + wx, hall_y - 1.32, 1.62))
        wg.rotation_euler = (math.pi / 2, math.radians(22.5), 0)

    # Main Sweeping Swallowtail Roof (燕尾脊!)
    _build_swallowtail_roof(col, "Act3_MainRoof", span_x=6.2, depth_y=3.8, z_base=2.66, mats=mats, origin=(ox, hall_y))

    # Side Lower Wing Pavilion (护厝) with solid triangular gable wall (山墙) & secondary swallowtail roof
    bm_wing = bmesh.new()
    bmesh.ops.create_cube(bm_wing, size=1.0)
    bmesh.ops.scale(bm_wing, vec=(2.1, 2.4, 1.65), verts=bm_wing.verts)
    wing = new_mesh_obj("Act3_WingWall", bm_wing, col, mat=mats["minnan_brick"], location=(ox + 3.45, -0.55, 0.24 + 0.825))
    add_bevel(wing, 0.02, 2)

    # Solid triangular brick gable prism filling cleanly under the pitched wing roof
    bm_gab = bmesh.new()
    gw, gd, gh = 1.04, 1.18, 1.18
    v0 = bm_gab.verts.new((-gw, -gd, 0.0))
    v1 = bm_gab.verts.new((gw, -gd, 0.0))
    v2 = bm_gab.verts.new((0.0, -gd, gh))
    v3 = bm_gab.verts.new((-gw, gd, 0.0))
    v4 = bm_gab.verts.new((gw, gd, 0.0))
    v5 = bm_gab.verts.new((0.0, gd, gh))
    bm_gab.faces.new((v0, v1, v2))
    bm_gab.faces.new((v4, v3, v5))
    bm_gab.faces.new((v0, v2, v5, v3))
    bm_gab.faces.new((v1, v4, v5, v2))
    bm_gab.faces.new((v0, v3, v4, v1))
    bmesh.ops.recalc_face_normals(bm_gab, faces=bm_gab.faces)
    gable = new_mesh_obj("Act3_WingGable", bm_gab, col, mat=mats["minnan_brick"], location=(ox + 3.45, -0.55, 1.88))

    wing_roof = _build_swallowtail_roof(col, "Act3_WingRoof", span_x=2.65, depth_y=2.45, z_base=1.84, mats=mats, origin=(ox + 3.45, -0.55))
    wing_roof.rotation_euler = (0, 0, math.pi / 2)

    # Left Foreground Courtyard Moon-Gate Wall (月洞门) framing the composition
    bm_mg = bmesh.new()
    # Build wall with circular archway cutout using outer rectangle + inner circular ring
    segs_mg = 32
    r_mg = 0.72
    cx_mg, cz_mg = 0.0, 1.05
    w_mg, h_mg, th_mg = 2.4, 2.05, 0.26
    # Build cleanly as front & back faces with hole? Even simpler & rock-solid: arched ring + solid flanking piers + top lintel!
    bm_ring_mg = create_hollow_cylinder_bm(r_mg + 0.14, r_mg, th_mg + 0.04, segs=32, z0=-th_mg * 0.5 - 0.02)
    mg_ring = new_mesh_obj("Act3_MoonGateRing", bm_ring_mg, col, mat=mats["sandstone"], smooth=True, location=(ox - 3.15, -1.55, 0.24 + 0.96))
    mg_ring.rotation_euler = (math.pi / 2, 0, math.radians(-18))

    # Flanking wall segments & mini terracotta coping cap on moon gate wall
    for side in (-1.0, 1.0):
        bm_p = bmesh.new()
        bmesh.ops.create_cube(bm_p, size=1.0)
        bmesh.ops.scale(bm_p, vec=(0.56, th_mg, 1.78), verts=bm_p.verts)
        px = ox - 3.15 + side * 0.98 * math.cos(math.radians(-18))
        py = -1.55 + side * 0.98 * math.sin(math.radians(-18))
        pier = new_mesh_obj(f"Act3_MG_Pier_{side:.0f}", bm_p, col, mat=mats["minnan_brick"], location=(px, py, 0.24 + 0.89))
        pier.rotation_euler = (0, 0, math.radians(-18))
        add_bevel(pier, 0.015, 2)

    bm_cap = bmesh.new()
    bmesh.ops.create_cube(bm_cap, size=1.0)
    bmesh.ops.scale(bm_cap, vec=(2.75, 0.42, 0.14), verts=bm_cap.verts)
    mg_cap = new_mesh_obj("Act3_MG_Cap", bm_cap, col, mat=mats["terracotta_roof"], location=(ox - 3.15, -1.55, 0.24 + 1.84))
    mg_cap.rotation_euler = (0, 0, math.radians(-18))
    add_bevel(mg_cap, 0.02, 2)

    # Two Gently Swaying Glowing Silk Lanterns under the Main Eaves
    _add_swaying_lantern(col, "Act3_LanternL", (ox - 1.35, hall_y - 1.62, 2.52), mats, 193, 288, phase=0.0)
    _add_swaying_lantern(col, "Act3_LanternR", (ox + 1.35, hall_y - 1.62, 2.52), mats, 193, 288, phase=1.4)

    cam, _ = add_camera_with_target(
        col, "Cam_Act3", lens=44.0,
        loc_start=(ox - 4.8, -14.8, 3.85),
        loc_end=(ox + 1.8, -13.4, 4.30),
        tgt_start=(ox + 0.15, 0.35, 2.65),
        tgt_end=(ox + 0.25, 0.50, 2.80),
        f_start=193, f_end=288, fstop=8.0,
    )
    add_hud_caption(
        col, cam, fonts, mats,
        tag="02 · 漳州古城",
        title_cn="红砖里的烟火气",
        subtitle_en="ZHANGZHOU ANCIENT CITY  ·  WARMTH IN TERRACOTTA",
        f_start=193, f_end=288, margin_x=0.87, margin_y=0.77, depth=4.0, align_x="LEFT",
    )
    return cam


# =============================================================================
# ACT 4: DONGSHAN ISLAND BASALT LIGHTHOUSE & BLOOMING ZHANGZHOU NARCISSUS
# =============================================================================
def _build_narcissus_petal_bm(length=0.92, max_w=0.34, cup_depth=0.075):
    """Sculpt a graceful cupped, pointed Zhangzhou Narcissus petal pivoted at origin (0,0,0) along +X."""
    bm = bmesh.new()
    nu, nv = 14, 8
    grid_top, grid_bot = [], []
    thick = 0.016
    for iu in range(nu + 1):
        u = iu / nu  # 0 at base, 1 at pointed tip
        # Organic teardrop/lanceolate width envelope
        w = max_w * math.sin(math.pi * (u ** 0.78)) * (1.0 - 0.18 * u)
        # Gentle upward arch then soft reflexed tip
        arch_z = 0.12 * math.sin(math.pi * u) - 0.04 * (u ** 3)
        x = u * length
        row_t, row_b = [], []
        for iv in range(nv + 1):
            v = -1.0 + 2.0 * (iv / nv)
            y = v * w
            cup = cup_depth * (v * v) * math.sin(math.pi * u)
            z = arch_z + cup
            t_loc = thick * (1.0 - 0.65 * abs(v)) * (1.0 - 0.6 * u)
            row_t.append(bm.verts.new((x, y, z + t_loc * 0.5)))
            row_b.append(bm.verts.new((x, y, z - t_loc * 0.5)))
        grid_top.append(row_t)
        grid_bot.append(row_b)

    for iu in range(nu):
        for iv in range(nv):
            bm.faces.new((grid_top[iu][iv], grid_top[iu + 1][iv], grid_top[iu + 1][iv + 1], grid_top[iu][iv + 1]))
            bm.faces.new((grid_bot[iu][iv], grid_bot[iu][iv + 1], grid_bot[iu + 1][iv + 1], grid_bot[iu + 1][iv]))
    for iu in range(nu):
        bm.faces.new((grid_top[iu][0], grid_bot[iu][0], grid_bot[iu + 1][0], grid_top[iu + 1][0]))
        bm.faces.new((grid_top[iu][nv], grid_top[iu + 1][nv], grid_bot[iu + 1][nv], grid_bot[iu][nv]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def _build_narcissus(col, origin, mats, f_start, f_end):
    """Hero blooming Zhangzhou Narcissus (水仙 · 金盏银台) in a sculptural porcelain pebble dish."""
    root = bpy.data.objects.new("Act4_NarcissusRoot", None)
    col.objects.link(root)
    root.location = origin

    # Minimalist oval porcelain shallow basin (水仙盆)
    prof_bowl = [
        (0.0, 0.0), (0.68, 0.0), (0.78, 0.05), (0.86, 0.24),
        (0.84, 0.26), (0.76, 0.09), (0.64, 0.06), (0.0, 0.06)
    ]
    bowl = new_mesh_obj("Act4_NarcissusBowl", create_lathe_bm(prof_bowl, segs=48), col, mat=mats["porcelain"], smooth=True)
    bowl.parent = root

    # Smooth river pebbles inside bowl
    rng = random.Random(42)
    bm_peb = bmesh.new()
    for i in range(14):
        ang = 2.0 * math.pi * i / 14 + rng.uniform(-0.15, 0.15)
        rad = rng.uniform(0.22, 0.56)
        m = Matrix.Translation((rad * math.cos(ang), rad * math.sin(ang), 0.12)) @ Matrix.Diagonal((rng.uniform(0.11, 0.17), rng.uniform(0.09, 0.14), 0.065, 1.0))
        bmesh.ops.create_icosphere(bm_peb, subdivisions=2, radius=1.0, matrix=m)
    pebs = new_mesh_obj("Act4_Pebbles", bm_peb, col, mat=mats["sandstone"], smooth=True)
    pebs.parent = root

    # Narcissus bulb
    bm_bulb = bmesh.new()
    bmesh.ops.create_uvsphere(bm_bulb, u_segments=24, v_segments=16, radius=0.28)
    bmesh.ops.scale(bm_bulb, vec=(1.0, 0.92, 1.18), verts=bm_bulb.verts)
    bulb = new_mesh_obj("Act4_Bulb", bm_bulb, col, mat=mats["parchment_plinth"], smooth=True, location=(0, 0, 0.28))
    bulb.parent = root

    # 7 Graceful Strap-like Curved Sage Leaves
    for i in range(7):
        ang = math.radians(-145 + i * 48)
        h_leaf = 1.65 + 0.35 * math.sin(i * 1.9)
        lean = 0.42 + 0.18 * (i % 3)
        bm_l = bmesh.new()
        segs_l = 16
        rings = []
        for s in range(segs_l + 1):
            t = s / segs_l
            r_out = lean * (t ** 1.6)
            z = 0.36 + h_leaf * t
            w = 0.075 * math.sin(math.pi * (0.12 + 0.86 * t))
            th = 0.018
            rings.append([
                bm_l.verts.new((r_out, -w, z)),
                bm_l.verts.new((r_out + th, 0.0, z)),
                bm_l.verts.new((r_out, w, z)),
                bm_l.verts.new((r_out - th, 0.0, z)),
            ])
        for s in range(segs_l):
            r0, r1 = rings[s], rings[s + 1]
            for j in range(4):
                nj = (j + 1) % 4
                bm_l.faces.new((r0[j], r0[nj], r1[nj], r1[j]))
        bmesh.ops.recalc_face_normals(bm_l, faces=bm_l.faces)
        leaf = new_mesh_obj(f"Act4_Leaf_{i}", bm_l, col, mat=mats["narcissus_leaf"], smooth=True)
        leaf.rotation_euler = (0, 0, ang)
        leaf.parent = root

    # Main Flower Stem curving gently behind the flower receptacle (never pokes through golden corona)
    bm_st = bmesh.new()
    segs_s = 16
    s_rings = []
    for k in range(segs_s + 1):
        t = k / segs_s
        x = -0.05 * (t ** 1.6)
        y = -0.02 * (t ** 1.6)
        z = 0.38 + 1.62 * t
        r = 0.036 * (1.0 - 0.25 * t)
        ring = [bm_st.verts.new((x + r * math.cos(2 * math.pi * j / 12), y + r * math.sin(2 * math.pi * j / 12), z)) for j in range(12)]
        s_rings.append(ring)
    for k in range(segs_s):
        for j in range(12):
            nj = (j + 1) % 12
            bm_st.faces.new((s_rings[k][j], s_rings[k][nj], s_rings[k + 1][nj], s_rings[k + 1][j]))
    bmesh.ops.recalc_face_normals(bm_st, faces=bm_st.faces)
    stem = new_mesh_obj("Act4_Stem", bm_st, col, mat=mats["narcissus_leaf"], smooth=True)
    stem.parent = root

    # Flower Head placed cleanly in front of stem tip
    head = bpy.data.objects.new("Act4_FlowerHead", None)
    col.objects.link(head)
    head.parent = root
    head.location = (-0.08, -0.18, 2.04)
    head.rotation_euler = (math.radians(66), math.radians(-8), math.radians(16))

    # 6 Animated Unfurling Translucent White Porcelain Petals (2 alternating whorls of 3!)
    for i in range(6):
        azim = math.radians(i * 60 + 15)
        is_outer = (i % 2 == 0)
        z_off = -0.025 if is_outer else 0.012
        piv = bpy.data.objects.new(f"Act4_PetalPiv_{i}", None)
        col.objects.link(piv)
        piv.parent = head
        piv.location = (0, 0, z_off)
        piv.rotation_euler = (0, 0, azim)

        bm_pet = _build_narcissus_petal_bm(length=0.82 if is_outer else 0.76, max_w=0.31 if is_outer else 0.28)
        pet = new_mesh_obj(f"Act4_Petal_{i}", bm_pet, col, mat=mats["narcissus_petal"], smooth=True)
        pet.parent = piv
        # Unfurl smoothly from half-bud (-52 deg upward) to graceful full bloom (-8 deg)!
        pet.rotation_euler = (0, math.radians(-52 if is_outer else -60), 0)
        pet.keyframe_insert("rotation_euler", frame=f_start + 4)
        pet.rotation_euler = (0, math.radians(-6 if is_outer else -13), 0)
        pet.keyframe_insert("rotation_euler", frame=f_start + 58)
        pet.rotation_euler = (0, math.radians(-4 if is_outer else -11), 0)
        pet.keyframe_insert("rotation_euler", frame=f_end)
        set_smooth_ease(pet)

    # Fluted Golden Cup Corona ("金盏")
    bm_cup = bmesh.new()
    segs_c = 36
    c_prof = [
        (0.0, 0.0), (0.14, 0.02), (0.21, 0.12), (0.25, 0.24),
        (0.27, 0.30), (0.24, 0.30), (0.20, 0.21), (0.13, 0.07), (0.0, 0.05)
    ]
    c_rings = []
    for rad, zz in c_prof:
        if rad <= 1e-5:
            c_rings.append([bm_cup.verts.new((0, 0, zz))])
        else:
            ring = []
            for j in range(segs_c):
                a = 2.0 * math.pi * j / segs_c
                # Delicate ruffled rim near top
                ruffle = 1.0 + (0.08 * math.sin(a * 12) if zz > 0.20 else 0.0)
                ring.append(bm_cup.verts.new((rad * ruffle * math.cos(a), rad * ruffle * math.sin(a), zz)))
            c_rings.append(ring)
    for k in range(len(c_rings) - 1):
        r0, r1 = c_rings[k], c_rings[k + 1]
        if len(r0) == 1:
            for j in range(segs_c):
                bm_cup.faces.new((r0[0], r1[j], r1[(j + 1) % segs_c]))
        elif len(r1) == 1:
            for j in range(segs_c):
                bm_cup.faces.new((r0[j], r1[0], r0[(j + 1) % segs_c]))
        else:
            for j in range(segs_c):
                nj = (j + 1) % segs_c
                bm_cup.faces.new((r0[j], r0[nj], r1[nj], r1[j]))
    bmesh.ops.recalc_face_normals(bm_cup, faces=bm_cup.faces)
    corona = new_mesh_obj("Act4_GoldenCorona", bm_cup, col, mat=mats["narcissus_gold"], smooth=True)
    corona.parent = head

    # 6 Delicate Golden Stamens inside corona
    bm_st_in = bmesh.new()
    for j in range(6):
        a = math.radians(j * 60)
        m = Matrix.Translation((0.08 * math.cos(a), 0.08 * math.sin(a), 0.15))
        bmesh.ops.create_icosphere(bm_st_in, subdivisions=2, radius=0.032, matrix=m)
    stamens = new_mesh_obj("Act4_Stamens", bm_st_in, col, mat=mats["brass"], smooth=True)
    stamens.parent = head

    return root


def build_act4_dongshan_narcissus(mats, fonts):
    ox = 240.0
    col = make_collection("Act4_DongshanNarcissus")
    add_cyclorama(col, ox, mats["parchment"])
    add_studio_lights(col, ox, key_energy=2050, key_color=(1.0, 0.95, 0.88), key_pos=(-6.5, -7.2, 8.8), fill_energy=600, rim_energy=820)

    # Sculptural Sea Diorama Plinth (Left-Center)
    bm_sea_base = bmesh.new()
    bmesh.ops.create_cone(bm_sea_base, cap_ends=True, cap_tris=False, segments=72, radius1=4.4, radius2=4.35, depth=0.22)
    sea_base = new_mesh_obj("Act4_SeaBase", bm_sea_base, col, mat=mats["parchment_plinth"], smooth=True, location=(ox - 0.85, 0.4, 0.11))
    add_bevel(sea_base, 0.02, 2)

    # Calm Slate-Blue Ocean Surface Disc (animated subtle ripple drift via SeaMapping node!)
    bm_sea = bmesh.new()
    bmesh.ops.create_cone(bm_sea, cap_ends=True, cap_tris=False, segments=72, radius1=4.12, radius2=4.12, depth=0.16)
    sea = new_mesh_obj("Act4_SeaSurface", bm_sea, col, mat=mats["sea_water"], smooth=True, location=(ox - 0.85, 0.4, 0.28))

    # Animate ocean bump drift cleanly on the SeaWater material's Mapping node
    sea_mat = mats["sea_water"]
    if "SeaMapping" in sea_mat.node_tree.nodes:
        mp = sea_mat.node_tree.nodes["SeaMapping"]
        mp.inputs["Location"].default_value = (0.0, 0.0, 0.0)
        mp.inputs["Location"].keyframe_insert("default_value", frame=289)
        mp.inputs["Location"].default_value = (0.85, 0.55, 0.0)
        mp.inputs["Location"].keyframe_insert("default_value", frame=384)

    # Volcanic Hexagonal Basalt Columns Cliff (漳州火山岛玄武岩柱!) on Left-Midground
    cliff_cx, cliff_cy = ox - 2.35, 1.15
    hex_r = 0.24
    dx_hex = hex_r * 1.78
    dy_hex = hex_r * 1.54
    bm_bas = bmesh.new()
    rng = random.Random(108)
    for row in range(-4, 5):
        for col_i in range(-4, 5):
            hx = col_i * dx_hex + (row % 2) * (dx_hex * 0.5)
            hy = row * dy_hex
            dist = math.hypot(hx, hy)
            if dist > 1.75:
                continue
            # Mound profile: taller in center where lighthouse sits, stepped down into sea!
            h_col = max(0.32, 1.65 * math.exp(-(dist ** 2) / 1.45) + rng.uniform(-0.18, 0.16))
            m = Matrix.Translation((hx, hy, 0.28 + h_col * 0.5))
            bmesh.ops.create_cone(bm_bas, cap_ends=True, cap_tris=False, segments=6, radius1=hex_r * 0.98, radius2=hex_r * 0.96, depth=h_col, matrix=m)
    basalt = new_mesh_obj("Act4_BasaltCliff", bm_bas, col, mat=mats["basalt"], smooth=False, location=(cliff_cx, cliff_cy, 0.0))
    add_bevel(basalt, 0.012, 1)

    # Dongshan Coastal Lighthouse perched atop the basalt cliff!
    lh_root = bpy.data.objects.new("Act4_Lighthouse", None)
    col.objects.link(lh_root)
    lh_root.location = (cliff_cx, cliff_cy, 1.88)

    # Cream masonry tapered tower body
    bm_lh = bmesh.new()
    bmesh.ops.create_cone(bm_lh, cap_ends=True, cap_tris=False, segments=32, radius1=0.38, radius2=0.25, depth=1.95)
    lh_body = new_mesh_obj("Act4_LH_Body", bm_lh, col, mat=mats["lighthouse_cream"], smooth=True, location=(0, 0, 0.975))
    lh_body.parent = lh_root

    # Signature Terracotta Lighthouse Bands (cleanly proud of tapered cone to prevent Z-fighting!)
    for z_band, r1, r2 in [(0.62, 0.362, 0.342), (1.35, 0.314, 0.294)]:
        bm_b = bmesh.new()
        bmesh.ops.create_cone(bm_b, cap_ends=True, cap_tris=False, segments=32, radius1=r1, radius2=r2, depth=0.30)
        band = new_mesh_obj(f"Act4_LH_Band_{z_band:.2f}", bm_b, col, mat=mats["terracotta"], smooth=True, location=(0, 0, z_band))
        band.parent = lh_root

    # Gallery Balcony Platform & Dome Cap
    bm_gal = bmesh.new()
    bmesh.ops.create_cone(bm_gal, cap_ends=True, cap_tris=False, segments=32, radius1=0.34, radius2=0.34, depth=0.08)
    gal = new_mesh_obj("Act4_LH_Gallery", bm_gal, col, mat=mats["basalt"], smooth=True, location=(0, 0, 1.98))
    gal.parent = lh_root

    # Glowing Beacon Room
    bm_bea = bmesh.new()
    bmesh.ops.create_cone(bm_bea, cap_ends=True, cap_tris=False, segments=24, radius1=0.21, radius2=0.21, depth=0.34)
    bea = new_mesh_obj("Act4_LH_Beacon", bm_bea, col, mat=mats["beacon_glow"], smooth=True, location=(0, 0, 2.18))
    bea.parent = lh_root

    bm_dom = bmesh.new()
    bmesh.ops.create_uvsphere(bm_dom, u_segments=24, v_segments=12, radius=0.24)
    dom = new_mesh_obj("Act4_LH_Dome", bm_dom, col, mat=mats["terracotta"], smooth=True, location=(0, 0, 2.34))
    dom.scale = (1.0, 1.0, 0.72)
    dom.parent = lh_root

    # Rotating Warm Beacon Spotlight sweeping gently over the bay
    sp_data = bpy.data.lights.new("Act4_BeaconSpot", type="SPOT")
    sp_data.energy = 850
    sp_data.color = (1.0, 0.84, 0.52)
    sp_data.spot_size = math.radians(34)
    sp_data.spot_blend = 0.65
    sp_obj = bpy.data.objects.new("Act4_BeaconSpot", sp_data)
    col.objects.link(sp_obj)
    sp_obj.parent = lh_root
    sp_obj.location = (0, 0, 2.18)
    sp_obj.rotation_euler = (math.radians(74), 0, math.radians(-55))
    sp_obj.keyframe_insert("rotation_euler", frame=289)
    sp_obj.rotation_euler = (math.radians(74), 0, math.radians(38))
    sp_obj.keyframe_insert("rotation_euler", frame=384)
    set_smooth_ease(sp_obj)

    # Hero Foreground Blooming Zhangzhou Narcissus (水仙 · 金盏银台) on Right Foreground!
    narc = _build_narcissus(col, (ox + 2.15, -1.35, 0.34), mats, 289, 384)
    narc.scale = (0.86, 0.86, 0.86)

    cam, _ = add_camera_with_target(
        col, "Cam_Act4", lens=52.0,
        loc_start=(ox + 3.2, -12.6, 4.35),
        loc_end=(ox + 0.6, -11.6, 3.85),
        tgt_start=(ox - 0.25, 0.0, 2.15),
        tgt_end=(ox - 0.35, 0.1, 2.25),
        f_start=289, f_end=384, fstop=8.0,
    )
    add_hud_caption(
        col, cam, fonts, mats,
        tag="03 · 花与海",
        title_cn="凌波见东山",
        subtitle_en="ZHANGZHOU NARCISSUS  &  DONGSHAN LIGHT",
        f_start=289, f_end=384, margin_x=0.87, margin_y=0.73, depth=4.0, align_x="RIGHT",
    )
    return cam


# =============================================================================
# ACT 5: GONGFU TEA RITUAL & ANTHROPIC-STYLE CLOSING END CARD
# =============================================================================
def _build_gaiwan(col, origin, mats):
    """Sculpted Dehua white porcelain Gaiwan (白瓷盖碗) with saucer, bowl, warm tea, and gently angled lid."""
    root = bpy.data.objects.new("Act5_Gaiwan", None)
    col.objects.link(root)
    root.location = origin

    # Saucer plate
    saucer_prof = [
        (0.0, 0.0), (0.36, 0.0), (0.40, 0.04), (0.78, 0.09),
        (0.84, 0.14), (0.82, 0.16), (0.75, 0.12), (0.38, 0.07), (0.0, 0.06)
    ]
    saucer = new_mesh_obj("Act5_Saucer", create_lathe_bm(saucer_prof, 56), col, mat=mats["porcelain"], smooth=True)
    saucer.parent = root

    # Flared Porcelain Bowl
    bowl_prof = [
        (0.0, 0.06), (0.28, 0.06), (0.30, 0.14), (0.48, 0.26),
        (0.58, 0.52), (0.66, 0.72), (0.72, 0.78), (0.69, 0.80),
        (0.62, 0.72), (0.54, 0.50), (0.44, 0.28), (0.26, 0.16), (0.0, 0.15)
    ]
    bowl = new_mesh_obj("Act5_GaiwanBowl", create_lathe_bm(bowl_prof, 56), col, mat=mats["porcelain"], smooth=True)
    bowl.parent = root

    # Warm Amber Oolong Tea Surface inside bowl
    bm_tea = bmesh.new()
    bmesh.ops.create_cone(bm_tea, cap_ends=True, cap_tris=False, segments=48, radius1=0.58, radius2=0.58, depth=0.04)
    tea = new_mesh_obj("Act5_GaiwanTea", bm_tea, col, mat=mats["tea_liquid"], smooth=True, location=(0, 0, 0.62))
    tea.parent = root

    # Slightly Resting Angled Porcelain Lid (inviting warmth & showing the tea!)
    lid_prof = [
        (0.0, 0.15), (0.14, 0.15), (0.15, 0.22), (0.11, 0.22), (0.10, 0.14),
        (0.24, 0.11), (0.46, 0.06), (0.58, 0.0), (0.55, -0.02), (0.42, 0.03),
        (0.22, 0.08), (0.0, 0.10)
    ]
    lid = new_mesh_obj("Act5_GaiwanLid", create_lathe_bm(lid_prof, 56), col, mat=mats["porcelain"], smooth=True, location=(-0.18, 0.12, 0.78))
    lid.rotation_euler = (math.radians(-14), math.radians(-18), 0)
    lid.parent = root
    return root


def _build_teacup(col, name, origin, mats):
    root = bpy.data.objects.new(name, None)
    col.objects.link(root)
    root.location = origin

    cup_prof = [
        (0.0, 0.0), (0.16, 0.0), (0.17, 0.05), (0.28, 0.14),
        (0.35, 0.36), (0.38, 0.46), (0.355, 0.47), (0.32, 0.36),
        (0.25, 0.16), (0.14, 0.07), (0.0, 0.06)
    ]
    cup = new_mesh_obj(f"{name}_Porcelain", create_lathe_bm(cup_prof, 48), col, mat=mats["porcelain"], smooth=True)
    cup.parent = root

    bm_t = bmesh.new()
    bmesh.ops.create_cone(bm_t, cap_ends=True, cap_tris=False, segments=36, radius1=0.32, radius2=0.32, depth=0.03)
    tea = new_mesh_obj(f"{name}_Tea", bm_t, col, mat=mats["tea_liquid"], smooth=True, location=(0, 0, 0.37))
    tea.parent = root
    return root


def _build_steam_ribbon(col, name, origin, mats, f_start, f_end, phase=0.0, height=1.75):
    """Delicate sinusoidal translucent steam ribbon rising gently above the warm tea."""
    bm = bmesh.new()
    segs = 28
    rings = []
    for i in range(segs + 1):
        t = i / segs
        w = 0.075 + 0.11 * math.sin(math.pi * t)
        x = 0.11 * math.sin(t * math.pi * 2.2 + phase)
        y = 0.06 * math.cos(t * math.pi * 1.8 + phase)
        z = t * height
        v0 = bm.verts.new((x - w, y, z))
        v1 = bm.verts.new((x + w, y, z))
        rings.append((v0, v1))
    for i in range(segs):
        bm.faces.new((rings[i][0], rings[i][1], rings[i + 1][1], rings[i + 1][0]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    obj = new_mesh_obj(name, bm, col, mat=mats["steam"], smooth=True, location=origin)
    obj.visible_shadow = False

    # Gentle rising & swaying drift
    obj.location = (origin[0], origin[1], origin[2] - 0.18)
    obj.rotation_euler = (0, 0, phase)
    obj.keyframe_insert("location", frame=f_start)
    obj.keyframe_insert("rotation_euler", frame=f_start)
    obj.location = (origin[0], origin[1], origin[2] + 0.34)
    obj.rotation_euler = (0, 0, phase + math.radians(38))
    obj.keyframe_insert("location", frame=f_end)
    obj.keyframe_insert("rotation_euler", frame=f_end)
    set_smooth_ease(obj)
    return obj


def build_act5_tea_closing(mats, fonts):
    ox = 320.0
    col = make_collection("Act5_TeaClosing")
    add_cyclorama(col, ox, mats["parchment"])
    add_studio_lights(col, ox, key_energy=1950, key_color=(1.0, 0.94, 0.86), key_pos=(-5.5, -7.0, 8.2), fill_energy=580, rim_energy=780)

    # Matte Charcoal-Slate Minimalist Gongfu Tea Tray (乌金石茶盘) positioned slightly left for balanced editorial lockup
    tray_x = ox - 1.38
    bm_tr = bmesh.new()
    bmesh.ops.create_cube(bm_tr, size=1.0)
    bmesh.ops.scale(bm_tr, vec=(3.25, 2.05, 0.14), verts=bm_tr.verts)
    tray = new_mesh_obj("Act5_SlateTray", bm_tr, col, mat=mats["slate_tray"], location=(tray_x, 0.0, 0.07))
    add_bevel(tray, 0.025, 3)

    # Subtle Brass Inlay Trim Line on Tea Tray
    bm_in = bmesh.new()
    bmesh.ops.create_cube(bm_in, size=1.0)
    bmesh.ops.scale(bm_in, vec=(2.95, 0.025, 0.012), verts=bm_in.verts)
    inlay = new_mesh_obj("Act5_TrayInlay", bm_in, col, mat=mats["brass"], location=(tray_x, -0.82, 0.142))

    # Sculpted White Porcelain Gaiwan + 2 Tasting Cups
    _build_gaiwan(col, (tray_x - 0.52, 0.10, 0.14), mats)
    _build_teacup(col, "Act5_Cup1", (tray_x + 0.62, -0.25, 0.14), mats)
    _build_teacup(col, "Act5_Cup2", (tray_x + 1.06, 0.35, 0.14), mats)

    # Animated Delicate Rising Tea Steam Ribbons
    _build_steam_ribbon(col, "Act5_Steam1", (tray_x - 0.42, 0.08, 0.78), mats, 385, 480, phase=0.0, height=1.55)
    _build_steam_ribbon(col, "Act5_Steam2", (tray_x + 0.62, -0.25, 0.54), mats, 385, 480, phase=2.1, height=1.25)

    # Right-side Anthropic-style Closing Brand Lockup (calm, serene, authoritative!)
    lock_x = ox + 0.52
    lock_root = bpy.data.objects.new("Act5_ClosingLockup", None)
    col.objects.link(lock_root)
    lock_root.location = (lock_x, 0.15, 1.32)
    lock_root.keyframe_insert("location", frame=385)
    lock_root.location = (lock_x, 0.15, 1.50)
    lock_root.keyframe_insert("location", frame=428)
    lock_root.location = (lock_x, 0.15, 1.50)
    lock_root.keyframe_insert("location", frame=480)
    set_smooth_ease(lock_root)

    # Small Terracotta Geometric Callback Seal (8-ray radial spark)
    seal_piv = bpy.data.objects.new("Act5_SealPiv", None)
    col.objects.link(seal_piv)
    seal_piv.parent = lock_root
    seal_piv.location = (0.18, 0, 0.80)
    seal_piv.rotation_euler = (math.pi / 2, 0, 0)
    seal_piv.keyframe_insert("rotation_euler", frame=385)
    seal_piv.rotation_euler = (math.pi / 2, math.radians(32), 0)
    seal_piv.keyframe_insert("rotation_euler", frame=480)
    set_smooth_ease(seal_piv)

    bm_seal = bmesh.new()
    for i in range(8):
        a = math.radians(i * 45)
        m = Matrix.Rotation(a, 4, "Z") @ Matrix.Translation((0.11, 0, 0)) @ Matrix.Diagonal((0.14, 0.024, 0.018, 1.0))
        bmesh.ops.create_cube(bm_seal, size=1.0, matrix=m)
    seal = new_mesh_obj("Act5_Seal", bm_seal, col, mat=mats["terracotta"])
    seal.visible_shadow = False
    seal.parent = seal_piv

    # Main Closing Title
    t1 = add_text_3d(
        col, "Act5_Title", "漳  州", fonts["cn_reg"], mats["ink"],
        size=0.76, extrude=0.014, bevel=0.002, space_char=1.10,
        location=(-0.03, 0, 0.10), rotation=(math.pi / 2, 0, 0), cast_shadow=False
    )
    t1.parent = lock_root

    t2 = add_text_3d(
        col, "Act5_Tagline", "让时间慢下来", fonts["cn_light"], mats["ink"],
        size=0.26, extrude=0.005, bevel=0.001, space_char=1.22,
        location=(0, 0, -0.34), rotation=(math.pi / 2, 0, 0), cast_shadow=False
    )
    t2.parent = lock_root

    # Thin Terracotta Rule
    bm_r5 = bmesh.new()
    bmesh.ops.create_cube(bm_r5, size=1.0)
    r5 = new_mesh_obj("Act5_Rule", bm_r5, col, mat=mats["terracotta"], location=(1.02, 0, -0.56))
    r5.visible_shadow = False
    r5.parent = lock_root
    r5.scale = (0.01, 0.01, 0.015)
    r5.keyframe_insert("scale", frame=395)
    r5.scale = (2.04, 0.01, 0.015)
    r5.keyframe_insert("scale", frame=432)
    set_smooth_ease(r5)

    t3 = add_text_3d(
        col, "Act5_SubEN", "ZHANGZHOU  ·  THOUGHTFUL BY NATURE", fonts["en_serif"], mats["accent_text"],
        size=0.100, extrude=0.003, bevel=0.0008, space_char=1.08,
        location=(0, 0, -0.78), rotation=(math.pi / 2, 0, 0), cast_shadow=False
    )
    t3.parent = lock_root

    cam, _ = add_camera_with_target(
        col, "Cam_Act5", lens=55.0,
        loc_start=(ox + 0.0, -8.5, 2.35),
        loc_end=(ox + 0.0, -9.9, 2.65),
        tgt_start=(ox + 0.0, 0.0, 1.32),
        tgt_end=(ox + 0.0, 0.0, 1.38),
        f_start=385, f_end=480, fstop=6.3,
    )
    return cam


def build_all_scenes(mats, fonts):
    c1 = build_act1_opening(mats, fonts)
    c2 = build_act2_tulou(mats, fonts)
    c3 = build_act3_ancient_city(mats, fonts)
    c4 = build_act4_dongshan_narcissus(mats, fonts)
    c5 = build_act5_tea_closing(mats, fonts)

    scene = bpy.context.scene
    scene.timeline_markers.clear()
    for name, frame, cam in [
        ("Act1_Opening", 1, c1),
        ("Act2_Tulou", 97, c2),
        ("Act3_AncientCity", 193, c3),
        ("Act4_Dongshan", 289, c4),
        ("Act5_TeaClosing", 385, c5),
    ]:
        m = scene.timeline_markers.new(name, frame=frame)
        m.camera = cam

    scene.camera = c1
    return [c1, c2, c3, c4, c5]
