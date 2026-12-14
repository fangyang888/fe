"""Build the Anthropic-style Zhangzhou 3D promotional film and render previews or final HD MP4."""
import argparse
import os
import sys
import time
import bpy

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from materials import create_material_library, hex_to_rgba
from scenes_builder import load_fonts, build_all_scenes
from audio_gen import generate_soundtrack


ROOT_DIR = "/Users/yang/fe/fe/langgraph-py/zhangzhou_promo"
RENDER_DIR = os.path.join(ROOT_DIR, "renders")
BLEND_PATH = os.path.join(ROOT_DIR, "zhangzhou_anthropic.blend")
SOUND_PATH = os.path.join(RENDER_DIR, "soundtrack.wav")
VIDEO_PATH = os.path.join(RENDER_DIR, "zhangzhou_anthropic_promo.mp4")


def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def configure_world_and_render(samples=48, res_x=1280, res_y=720):
    scene = bpy.context.scene
    scene.frame_start = 1
    scene.frame_end = 480
    scene.render.fps = 24

    # Warm parchment ambient world so shadows are soft, warm, and never muddy black
    world = bpy.data.worlds.new("Anthropic_WarmWorld")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    bg = nt.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = hex_to_rgba("#F3ECE0")
        bg.inputs["Strength"].default_value = 0.52

    # EEVEE Next with Raytracing for fast, crisp architectural shadows & soft GI bounce on Apple M1
    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = samples
    scene.eevee.use_raytracing = True
    scene.eevee.use_shadows = True
    scene.eevee.shadow_ray_count = 2
    scene.eevee.shadow_step_count = 8
    scene.eevee.shadow_resolution_scale = 1.0

    # Resolution
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.resolution_percentage = 100

    # AgX Color Management — natural warm editorial rolloff
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        try:
            scene.view_settings.look = "AgX - Base Contrast"
        except Exception:
            pass
    scene.view_settings.exposure = 0.12
    scene.view_settings.gamma = 1.0


def attach_audio_vse(wav_path: str):
    scene = bpy.context.scene
    if not scene.sequence_editor:
        scene.sequence_editor_create()
    se = scene.sequence_editor
    # Clear old strips
    for st in list(se.strips):
        se.strips.remove(st)
    # Add 3D Scene strip or just audio? Note: in Blender, when scene.render.use_sequencer=True
    # and there are ONLY sound strips, Blender still renders the 3D viewport camera AND muxes the sound!
    # Let's verify cleanly by keeping sound strip on channel 1.
    se.strips.new_sound(name="Soundtrack", filepath=wav_path, channel=1, frame_start=1)
    scene.render.use_sequencer = True


def render_previews():
    os.makedirs(RENDER_DIR, exist_ok=True)
    scene = bpy.context.scene
    scene.render.use_sequencer = False
    scene.render.image_settings.media_type = "IMAGE"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"

    preview_frames = [
        ("act1_opening", 56),
        ("act2_tulou", 156),
        ("act3_ancient_city", 248),
        ("act4_dongshan_narcissus", 350),
        ("act5_tea_closing", 445),
    ]
    for label, fr in preview_frames:
        t0 = time.time()
        scene.frame_set(fr)
        # Ensure active marker camera is applied
        active_cam = None
        for m in sorted(scene.timeline_markers, key=lambda x: x.frame):
            if m.frame <= fr and m.camera:
                active_cam = m.camera
        if active_cam:
            scene.camera = active_cam
        out_path = os.path.join(RENDER_DIR, f"preview_{label}_f{fr:03d}.png")
        scene.render.filepath = out_path
        bpy.ops.render.render(write_still=True)
        print(f"Rendered {out_path} in {time.time() - t0:.2f}s (cam={scene.camera.name})")


def render_final_video():
    os.makedirs(RENDER_DIR, exist_ok=True)
    generate_soundtrack(SOUND_PATH)

    scene = bpy.context.scene
    # Render 3D scene directly to MP4 with H.264 + AAC audio muxed via VSE sound strip!
    attach_audio_vse(SOUND_PATH)
    scene.render.image_settings.media_type = "VIDEO"
    scene.render.image_settings.file_format = "FFMPEG"
    scene.render.ffmpeg.format = "MPEG4"
    scene.render.ffmpeg.codec = "H264"
    scene.render.ffmpeg.constant_rate_factor = "HIGH"
    scene.render.ffmpeg.ffmpeg_preset = "GOOD"
    scene.render.ffmpeg.audio_codec = "AAC"
    scene.render.ffmpeg.audio_bitrate = 192
    scene.render.filepath = VIDEO_PATH

    t0 = time.time()
    bpy.ops.render.render(animation=True)
    print(f"Finished final MP4 render: {VIDEO_PATH} in {time.time() - t0:.1f}s")


def main():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []

    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["build", "preview", "final"], default="preview")
    parser.add_argument("--samples", type=int, default=40)
    parser.add_argument("--res", choices=["720p", "1080p"], default="720p")
    args = parser.parse_args(argv)

    res_x, res_y = (1920, 1080) if args.res == "1080p" else (1280, 720)

    reset_scene()
    configure_world_and_render(samples=args.samples, res_x=res_x, res_y=res_y)
    mats = create_material_library()
    fonts = load_fonts()
    build_all_scenes(mats, fonts)

    os.makedirs(ROOT_DIR, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=BLEND_PATH)
    print(f"Saved Blender project: {BLEND_PATH}")

    if args.mode == "preview":
        render_previews()
    elif args.mode == "final":
        render_final_video()


if __name__ == "__main__":
    main()
