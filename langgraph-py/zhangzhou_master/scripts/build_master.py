"""Build the Cycles-grade 1080p CCTV Zhangzhou masterpiece and render 1080p stills or final video."""
import argparse
import os
import sys
import time
import bpy

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from master_materials import create_master_materials
from master_scenes import load_fonts, build_all_master_scenes


ROOT_DIR = "/Users/yang/fe/fe/langgraph-py/zhangzhou_master"
RENDER_DIR = os.path.join(ROOT_DIR, "renders")
BLEND_PATH = os.path.join(ROOT_DIR, "zhangzhou_master.blend")


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["preview", "final"], default="preview")
    parser.add_argument("--engine", choices=["CYCLES", "EEVEE"], default="CYCLES")
    parser.add_argument("--samples", type=int, default=32)
    args = parser.parse_args(argv)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    old_scenes = list(bpy.data.scenes)
    mats = create_master_materials()
    fonts = load_fonts()
    scenes = build_all_master_scenes(mats, fonts, engine=args.engine, samples=args.samples)
    for os_sc in old_scenes:
        bpy.data.scenes.remove(os_sc)

    bpy.context.window.scene = scenes[0]
    os.makedirs(RENDER_DIR, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=BLEND_PATH)
    print(f"Saved master cinema project: {BLEND_PATH}")

    if args.mode == "preview":
        preview_frames = [60, 62, 60, 60, 65]
        for sc, fr in zip(scenes, preview_frames):
            t0 = time.time()
            bpy.context.window.scene = sc
            sc.frame_set(fr)
            sc.render.image_settings.media_type = "IMAGE"
            sc.render.image_settings.file_format = "PNG"
            sc.render.image_settings.color_mode = "RGBA"
            out_path = os.path.join(RENDER_DIR, f"master_{sc.name.lower()}.png")
            sc.render.filepath = out_path
            bpy.ops.render.render(write_still=True, scene=sc.name)
            print(f"Rendered {args.engine} 1080p still: {out_path} in {time.time() - t0:.2f}s")


if __name__ == "__main__":
    main()
