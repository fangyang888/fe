#!/usr/bin/env python3
"""
0 成本 AI 短剧/漫剧一键本地合成脚本（支持静图自动推拉运镜 + 关键镜视频优先 + 安全区中文字幕 + 配音/BGM 混音）
用法:
    uv run --with imageio-ffmpeg --with pillow assemble.py
"""

import json
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
SHOTS_JSON = ROOT / "shots.json"
TIMINGS_JSON = ROOT / "audio" / "timings.json"
SHOTS_DIR = ROOT / "shots"
AUDIO_DIR = ROOT / "audio"
OUTPUT_DIR = ROOT / "output"

VIDEO_EXTS = (".mp4", ".mov", ".mkv", ".webm")
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")


def find_chinese_font(size: int) -> ImageFont.FreeTypeFont:
    candidates = [
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/System/Library/Fonts/Supplemental/Songti.ttc",
        "/Library/Fonts/Arial Unicode.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def wrap_chinese_text(text: str, font: ImageFont.FreeTypeFont, max_width: int, draw: ImageDraw.ImageDraw) -> list[str]:
    lines: list[str] = []
    buf = ""
    for ch in text:
        test = buf + ch
        bbox = draw.textbbox((0, 0), test, font=font)
        if bbox[2] - bbox[0] <= max_width or not buf:
            buf = test
        else:
            lines.append(buf)
            buf = ch
    if buf:
        lines.append(buf)
    return lines


def create_placeholder_card(shot: dict, speaker_label: str, out_path: Path, width: int, height: int) -> None:
    """当对应分镜尚未放入真实图片/视频时，自动生成带构图提示的动态预演分镜卡。"""
    is_i2v = shot.get("mode") == "i2v"
    bg_top = (28, 18, 42) if is_i2v else (18, 24, 38)
    bg_bot = (62, 22, 34) if is_i2v else (26, 42, 68)

    img = Image.new("RGB", (width, height), bg_top)
    draw = ImageDraw.Draw(img)

    # 竖向渐变背景
    for y in range(height):
        ratio = y / height
        r = int(bg_top[0] * (1 - ratio) + bg_bot[0] * ratio)
        g = int(bg_top[1] * (1 - ratio) + bg_bot[1] * ratio)
        b = int(bg_top[2] * (1 - ratio) + bg_bot[2] * ratio)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    # 安全区参考框
    draw.rectangle([60, 180, width - 60, height - 380], outline=(110, 130, 170), width=3)

    font_tag = find_chinese_font(42)
    font_big = find_chinese_font(120)
    font_title = find_chinese_font(54)
    font_desc = find_chinese_font(42)

    badge_color = (220, 75, 55) if is_i2v else (52, 132, 210)
    badge_text = "建议免费图生视频 (I2V)" if is_i2v else "静图 + 自动推拉运镜 (0成本)"
    draw.rounded_rectangle([120, 260, width - 120, 350], radius=24, fill=badge_color)
    tb = draw.textbbox((0, 0), badge_text, font=font_tag)
    draw.text(((width - (tb[2] - tb[0])) // 2, 282), badge_text, font=font_tag, fill=(255, 255, 255))

    shot_id = shot["id"]
    sb = draw.textbbox((0, 0), shot_id, font=font_big)
    draw.text(((width - (sb[2] - sb[0])) // 2, 430), shot_id, font=font_big, fill=(255, 215, 110))

    meta = f"说话人：{speaker_label}   |   运镜：{shot.get('motion', 'zoom_in')}"
    mb = draw.textbbox((0, 0), meta, font=font_desc)
    draw.text(((width - (mb[2] - mb[0])) // 2, 600), meta, font=font_desc, fill=(205, 215, 235))

    # 画面摘要
    lines = wrap_chinese_text(f"画面：{shot['scene_summary']}", font_title, width - 220, draw)
    y_cursor = 760
    for line in lines:
        lb = draw.textbbox((0, 0), line, font=font_title)
        draw.text(((width - (lb[2] - lb[0])) // 2, y_cursor), line, font=font_title, fill=(255, 255, 255))
        y_cursor += 82

    tip = f"替换方式：将生成好的图片或视频放入 shots/{shot_id}.png (或 .mp4)"
    tip_lines = wrap_chinese_text(tip, font_desc, width - 220, draw)
    y_tip = 1120
    for line in tip_lines:
        lb = draw.textbbox((0, 0), line, font=font_desc)
        draw.text(((width - (lb[2] - lb[0])) // 2, y_tip), line, font=font_desc, fill=(160, 195, 230))
        y_tip += 62

    img.save(out_path)


def create_subtitle_overlay(text: str, speaker_label: str, out_path: Path, width: int, height: int) -> None:
    """生成透明 PNG 字幕层（位于抖音/小红书安全区，避开底部文案栏和右侧互动栏）。"""
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    font_sub = find_chinese_font(56)
    font_speaker = find_chinese_font(34)

    max_text_w = width - 220  # 右侧给抖音点赞栏留余量
    lines = wrap_chinese_text(text, font_sub, max_text_w, draw)

    line_h = 74
    total_h = len(lines) * line_h
    base_y = int(height * 0.72) - total_h // 2

    # 说话人小标签（旁白不加标签，角色台词显示姓名更易懂）
    if speaker_label and speaker_label != "旁白":
        sp_text = f"【{speaker_label}】"
        sb = draw.textbbox((0, 0), sp_text, font=font_speaker)
        sp_w = sb[2] - sb[0]
        sp_x = (width - sp_w) // 2 - 20
        draw.rounded_rectangle(
            [sp_x - 16, base_y - 60, sp_x + sp_w + 16, base_y - 12],
            radius=12,
            fill=(255, 196, 46, 235),
        )
        draw.text((sp_x, base_y - 56), sp_text, font=font_speaker, fill=(25, 20, 15, 255))

    # 字幕背景胶囊 + 粗黑描边金白文字
    pad_x = 30
    pad_y = 18
    max_line_w = max((draw.textbbox((0, 0), l, font=font_sub)[2] for l in lines), default=0)
    box_x1 = (width - max_line_w) // 2 - pad_x - 20
    box_x2 = box_x1 + max_line_w + pad_x * 2
    draw.rounded_rectangle(
        [box_x1, base_y - pad_y, box_x2, base_y + total_h + pad_y - 10],
        radius=20,
        fill=(0, 0, 0, 145),
    )

    y = base_y
    for line in lines:
        lb = draw.textbbox((0, 0), line, font=font_sub)
        lw = lb[2] - lb[0]
        x = (width - lw) // 2 - 20
        draw.text(
            (x, y),
            line,
            font=font_sub,
            fill=(255, 250, 235, 255),
            stroke_width=4,
            stroke_fill=(15, 15, 20, 255),
        )
        y += line_h

    img.save(out_path)


def locate_shot_asset(shot_id: str) -> tuple[Optional[Path], str]:
    """优先找视频文件(.mp4/.mov)，其次找图片(.png/.jpg/.webp)。"""
    for ext in VIDEO_EXTS:
        p = SHOTS_DIR / f"{shot_id}{ext}"
        if p.exists():
            return p, "video"
    for ext in IMAGE_EXTS:
        p = SHOTS_DIR / f"{shot_id}{ext}"
        if p.exists():
            return p, "image"
    return None, "placeholder"


def build_zoompan_expr(motion: str, frames: int, width: int, height: int) -> str:
    frames = max(frames, 2)
    if motion == "zoom_in_fast":
        z = f"min(1.0+0.16*on/{frames},1.18)"
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"
    elif motion == "zoom_out":
        z = f"max(1.14-0.14*on/{frames},1.0)"
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"
    elif motion == "pan_right":
        z = "1.12"
        x = f"(iw-iw/zoom)*on/{frames}"
        y = "ih/2-(ih/zoom/2)"
    elif motion == "pan_left":
        z = "1.12"
        x = f"(iw-iw/zoom)*(1-on/{frames})"
        y = "ih/2-(ih/zoom/2)"
    else:  # zoom_in
        z = f"min(1.0+0.10*on/{frames},1.12)"
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"
    return f"zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={width}x{height}:fps=30"


def run_ffmpeg(ffmpeg_exe: str, args: list[str]) -> None:
    proc = subprocess.run([ffmpeg_exe, "-y", *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg 执行失败:\n{proc.stderr[-1500:]}")


def main() -> None:
    if not TIMINGS_JSON.exists():
        raise FileNotFoundError("未找到 audio/timings.json，请先运行 generate_tts.py 生成免费配音！")

    config = json.loads(SHOTS_JSON.read_text(encoding="utf-8"))
    timings = json.loads(TIMINGS_JSON.read_text(encoding="utf-8"))
    timing_map = {s["id"]: s for s in timings["shots"]}

    width = int(config.get("width", 1080))
    height = int(config.get("height", 1920))
    fps = int(config.get("fps", 30))

    SHOTS_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()

    used_placeholders = 0
    used_real_video = 0
    used_real_image = 0

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        segment_files: list[Path] = []

        for shot in config["shots"]:
            shot_id = shot["id"]
            tinfo = timing_map[shot_id]
            dur = float(tinfo["shot_duration"])
            frames = max(int(round(dur * fps)), 15)
            audio_path = ROOT / tinfo["audio_file"]

            asset_path, asset_kind = locate_shot_asset(shot_id)
            if asset_kind == "placeholder":
                used_placeholders += 1
                asset_path = tmp_dir / f"{shot_id}_card.png"
                create_placeholder_card(shot, tinfo["speaker_label"], asset_path, width, height)
            elif asset_kind == "video":
                used_real_video += 1
            else:
                used_real_image += 1

            sub_png = tmp_dir / f"{shot_id}_sub.png"
            create_subtitle_overlay(tinfo["subtitle"], tinfo["speaker_label"], sub_png, width, height)

            seg_out = tmp_dir / f"{shot_id}_seg.mp4"
            print(f"[{shot_id}] 渲染镜头 ({asset_kind}, {dur:.2f}s)...")

            if asset_kind == "video":
                # 实拍/AI图生视频：按 9:16 居中裁切铺满 + 如素材偏短则末帧定格补齐 + 叠加字幕
                vf = (
                    f"[0:v]scale={width}:{height}:force_original_aspect_ratio=increase,"
                    f"crop={width}:{height},fps={fps},"
                    f"tpad=stop_mode=clone:stop_duration=10,trim=duration={dur:.3f},setpts=PTS-STARTPTS[base];"
                    f"[base][1:v]overlay=0:0:shortest=1,format=yuv420p[v]"
                )
                run_ffmpeg(
                    ffmpeg_exe,
                    [
                        "-i", str(asset_path),
                        "-loop", "1", "-t", f"{dur:.3f}", "-i", str(sub_png),
                        "-i", str(audio_path),
                        "-filter_complex", vf,
                        "-map", "[v]", "-map", "2:a",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                        "-af", f"apad=whole_dur={dur:.3f}",
                        "-t", f"{dur:.3f}",
                        str(seg_out),
                    ],
                )
            else:
                # 静图/分镜卡：先放大到 2x 画幅再做丝滑 Ken Burns 运镜 + 叠加字幕
                zp = build_zoompan_expr(shot.get("motion", "zoom_in"), frames, width, height)
                vf = (
                    f"[0:v]scale={width * 2}:{height * 2}:force_original_aspect_ratio=increase,"
                    f"crop={width * 2}:{height * 2},{zp},setpts=PTS-STARTPTS[base];"
                    f"[base][1:v]overlay=0:0:shortest=1,format=yuv420p[v]"
                )
                run_ffmpeg(
                    ffmpeg_exe,
                    [
                        "-loop", "1", "-t", f"{dur:.3f}", "-i", str(asset_path),
                        "-loop", "1", "-t", f"{dur:.3f}", "-i", str(sub_png),
                        "-i", str(audio_path),
                        "-filter_complex", vf,
                        "-map", "[v]", "-map", "2:a",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                        "-af", f"apad=whole_dur={dur:.3f}",
                        "-t", f"{dur:.3f}",
                        str(seg_out),
                    ],
                )

            segment_files.append(seg_out)

        concat_list = tmp_dir / "concat.txt"
        concat_list.write_text(
            "\n".join(f"file '{p.as_posix()}'" for p in segment_files),
            encoding="utf-8",
        )

        out_name = "ep01_animatic.mp4" if used_placeholders > 0 else "ep01_final.mp4"
        final_out = OUTPUT_DIR / out_name
        bgm_path = AUDIO_DIR / "bgm.mp3"

        if bgm_path.exists():
            print("🎵 检测到 audio/bgm.mp3，自动混入低音量背景音乐...")
            merged_tmp = tmp_dir / "merged_no_bgm.mp4"
            run_ffmpeg(
                ffmpeg_exe,
                ["-f", "concat", "-safe", "0", "-i", str(concat_list), "-c", "copy", str(merged_tmp)],
            )
            run_ffmpeg(
                ffmpeg_exe,
                [
                    "-i", str(merged_tmp),
                    "-stream_loop", "-1", "-i", str(bgm_path),
                    "-filter_complex", "[1:a]volume=0.14[bgm];[0:a][bgm]amix=inputs=2:duration=first:dropout_transition=2[a]",
                    "-map", "0:v", "-map", "[a]",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                    str(final_out),
                ],
            )
        else:
            run_ffmpeg(
                ffmpeg_exe,
                ["-f", "concat", "-safe", "0", "-i", str(concat_list), "-c", "copy", str(final_out)],
            )

    print(
        f"\n✅ 合成完成：{final_out}\n"
        f"   素材统计：真实视频 {used_real_video} 镜 | 真实静图 {used_real_image} 镜 | 预演占位卡 {used_placeholders} 镜"
    )


if __name__ == "__main__":
    main()
