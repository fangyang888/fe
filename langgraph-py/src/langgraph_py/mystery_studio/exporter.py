"""`mystery_studio.exporter` — 暗黑历史阳谋 1080×1920 竖屏电影渲染 + 悬疑音效混音 + 暗金封面 + 抖音 4 件套打包。

技术亮点：
- 内置 HTTP `206 Partial Content` (`Range`) 本地静态文件服务，确保 Chromium 逐帧渲染时 `<video>.currentTime` 毫秒级精准移动，彻底杜绝画面静止；
- 使用系统 `channel="chrome"` + FFmpeg H.264 (`-crf 23`) 兼顾电影级画质与文件体积；
- 自动生成暗金电影感 9:16 竖屏封面 `cover.jpg`（含视频首帧融合 + 鎏金大字主副标题）、`subtitles.srt`、`douyin_post.txt`（兼容 `douyin_helper` 一键上传）和 `qa_report.json`。
"""

from __future__ import annotations

from collections.abc import Callable
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
from typing import Any
import wave

from PIL import Image, ImageDraw, ImageFont
from pydantic import BaseModel

from ..k12_tutor.tts import DEFAULT_AUDIO_CACHE_DIR, K12TTSService, build_default_tts
from ..k12_tutor.video.exporter import resolve_ffmpeg_bin
from ..story_studio.exporter import verify_exported_video
from .clip_generator import MysteryClipManager
from .schemas import (
    DEFAULT_MYSTERY_ASSETS_DIR,
    DEFAULT_MYSTERY_BGM_DIR,
    DEFAULT_MYSTERY_CLIPS_DIR,
    DEFAULT_MYSTERY_PUBLISH_DIR,
    DEFAULT_MYSTERY_SFX_DIR,
    MysteryDouyinCopy,
    MysteryEpisode,
    MysterySfxTag,
    get_director_style_spec,
    get_voice_preset_spec,
)
from .sfx_pack import ensure_mystery_bgm_wav, ensure_mystery_sfx_wav

STAGE_HTML_PATH = Path(__file__).resolve().parent / "stage.html"
ExportProgressCb = Callable[[int, int, str], None]


class MysteryExportResult(BaseModel):
    episode_id: str
    title: str
    width: int
    height: int
    fps: int
    duration_ms: int
    mp4_path: str
    bundle_dir: str
    cover_jpg: str = ""
    subtitles_srt: str = ""
    douyin_post_txt: str = ""
    qa_report_json: str = ""
    qa_passed: bool = True
    file_size_bytes: int = 0


def _probe_audio_duration_ms(audio_path: Path, ffmpeg_bin: str = "") -> int | None:
    if not audio_path.exists():
        return None
    if audio_path.suffix.lower() == ".wav":
        try:
            with wave.open(str(audio_path), "rb") as wf:
                frames = wf.getnframes()
                rate = wf.getframerate()
                if rate > 0:
                    return int(round(frames * 1000.0 / rate))
        except Exception:
            pass
    ff = ffmpeg_bin or resolve_ffmpeg_bin() or ""
    if ff:
        try:
            res = subprocess.run([ff, "-i", str(audio_path)], capture_output=True, text=True, timeout=10)
            m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", res.stderr or "")
            if m:
                h, mn, sec = int(m.group(1)), int(m.group(2)), float(m.group(3))
                return int(round((h * 3600 + mn * 60 + sec) * 1000))
        except Exception:
            pass
    return None


def bind_mystery_tts(
    ep: MysteryEpisode,
    *,
    tts: K12TTSService | None = None,
    use_tts: bool = True,
) -> MysteryEpisode:
    """用暗黑悬疑说书人音色为每一幕合成配音并回填精准毫秒时长。"""
    updated = ep.model_copy(deep=True)
    if not use_tts:
        return updated
    provider = tts or build_default_tts(use_env_tts=True)
    if provider is None:
        return updated

    vspec = get_voice_preset_spec(updated.voice_preset)
    voice_key = str(vspec.get("tts_voice") or "mystery_narrator_deep")
    rate = float(vspec.get("rate") or 1.12)

    for sc in updated.scenes:
        if not sc.narration.strip():
            continue
        try:
            res = provider.synthesize(sc.narration, voice=voice_key, rate=rate)
            local_p = Path(res.file_path)
            if local_p.exists():
                sc.audio_path = str(local_p)
                try:
                    rel = local_p.resolve().relative_to(DEFAULT_AUDIO_CACHE_DIR.resolve()).as_posix()
                    sc.audio_url = f"/k12_audio/{rel}"
                except Exception:
                    sc.audio_url = f"/k12_audio/{local_p.name}"
                dur_ms = _probe_audio_duration_ms(local_p)
                if dur_ms and dur_ms > 400:
                    # 悬疑反转幕尾留 320ms 呼吸余韵
                    pad = 360 if sc.phase in ("hook", "verdict", "bait") else 240
                    sc.duration_ms = max(2000, min(28000, dur_ms + pad))
        except Exception:
            continue
    return updated


def format_mystery_douyin_post_txt(copy: MysteryDouyinCopy) -> str:
    tags = " ".join(t if t.startswith("#") else f"#{t}" for t in (copy.hashtags or []))
    lines = [
        "【视频标题】",
        copy.title.strip(),
        "",
        "【正文简介】",
        copy.description.strip(),
        "",
        "【话题标签】",
        tags,
        "",
        "【封面主副标题】",
        f"主标题：{copy.cover_headline.strip()}",
        f"副标题：{copy.cover_subheadline.strip()}",
        "",
        "【推荐置顶评论（发完立刻自己评论置顶，拉爆评论率）】",
        (copy.pinned_comment or "").strip(),
        "",
        "【合规提醒】",
        "画面由 AI 辅助生成，历史故事仅供趣味科普与人性思辨参考。",
    ]
    return "\n".join(lines).strip() + "\n"


def _fmt_srt_time(ms: int) -> str:
    ms = max(0, int(ms))
    h, rem = divmod(ms, 3600000)
    m, rem = divmod(rem, 60000)
    s, frac = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{frac:03d}"


def build_mystery_srt(ep: MysteryEpisode) -> str:
    blocks: list[str] = []
    cursor = 0
    for idx, sc in enumerate(ep.scenes, start=1):
        start = cursor
        end = cursor + max(1500, sc.duration_ms)
        cursor = end
        blocks.append(f"{idx}\n{_fmt_srt_time(start)} --> {_fmt_srt_time(end)}\n{sc.narration.strip()}\n")
    return "\n".join(blocks).strip() + "\n"


def _find_cjk_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/System/Library/Fonts/Songti.ttc",
        "/Library/Fonts/Arial Unicode.ttf",
    ]
    for fp in candidates:
        if os.path.exists(fp):
            try:
                return ImageFont.truetype(fp, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def generate_dark_poster_cover(
    ep: MysteryEpisode,
    *,
    video_mp4: Path,
    out_cover_jpg: Path,
    ffmpeg_bin: str,
) -> Path:
    """从成品视频抽取高光帧并叠加暗黑鎏金电影海报标题，生成高点击率 9:16 竖屏封面。"""
    w, h = 1080, 1920
    base: Image.Image | None = None
    tmp_frame = out_cover_jpg.parent / "_tmp_cover_frame.jpg"
    try:
        seek_sec = min(1.8, max(0.3, ep.total_duration_sec * 0.08))
        subprocess.run(
            [
                ffmpeg_bin,
                "-y",
                "-ss",
                f"{seek_sec:.2f}",
                "-i",
                str(video_mp4),
                "-frames:v",
                "1",
                "-q:v",
                "2",
                str(tmp_frame),
            ],
            capture_output=True,
            timeout=20,
        )
        if tmp_frame.exists() and tmp_frame.stat().st_size > 2048:
            base = Image.open(tmp_frame).convert("RGB").resize((w, h))
    except Exception:
        base = None
    finally:
        if tmp_frame.exists():
            tmp_frame.unlink(missing_ok=True)

    if base is None:
        base = Image.new("RGB", (w, h), (14, 11, 14))

    # 暗黑电影压暗渐变遮罩，让大字封面在抖音信息流一眼炸出来
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    for y in range(h):
        # 上部与中部适度压暗确保鎏金大字极高对比度
        frac = y / h
        if frac < 0.45:
            alpha = int(175 - frac * 110)
        elif frac < 0.72:
            alpha = int(125 + (frac - 0.45) * 200)
        else:
            alpha = 185
        od.line([(0, y), (w, y)], fill=(6, 5, 9, max(60, min(215, alpha))))

    img = Image.alpha_composite(base.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(img)

    spec = get_director_style_spec(ep.director_style)
    accent = spec.get("accent_hex", "#f5c451")
    danger = spec.get("danger_hex", "#e11d48")

    # 顶部细暗金装饰线
    draw.rectangle([(180, 290), (w - 180, 296)], fill=accent)

    headline = (ep.douyin_copy.cover_headline or ep.title)[:12]
    sub = (ep.douyin_copy.cover_subheadline or "细思极恐的历史真相")[:18]

    # 主标题居中大字（带深黑描边投影）
    font_main = _find_cjk_font(112 if len(headline) <= 8 else 92)
    bbox = draw.textbbox((0, 0), headline, font=font_main)
    tw = bbox[2] - bbox[0]
    tx = (w - tw) // 2
    ty = 345
    for dx, dy in ((-4, 4), (4, 4), (0, 8), (-3, -3), (3, -3)):
        draw.text((tx + dx, ty + dy), headline, font=font_main, fill=(0, 0, 0))
    draw.text((tx, ty), headline, font=font_main, fill=accent)

    # 暗红副标题横条
    font_sub = _find_cjk_font(48)
    sb = draw.textbbox((0, 0), sub, font=font_sub)
    sw, sh = sb[2] - sb[0], sb[3] - sb[1]
    pad_x, pad_y = 44, 22
    rx0 = max(60, (w - sw) // 2 - pad_x)
    rx1 = min(w - 60, (w + sw) // 2 + pad_x)
    ry0 = ty + 155
    ry1 = ry0 + sh + pad_y * 2
    draw.rounded_rectangle([(rx0, ry0), (rx1, ry1)], radius=18, fill=danger)
    draw.text(((w - sw) // 2, ry0 + pad_y - 4), sub, font=font_sub, fill="#fffaf0")

    out_cover_jpg.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_cover_jpg, format="JPEG", quality=92)
    return out_cover_jpg


def mix_mystery_audio_track(
    ep: MysteryEpisode,
    *,
    out_wav: Path,
    ffmpeg_bin: str,
    sfx_dir: Path | str = DEFAULT_MYSTERY_SFX_DIR,
    bgm_dir: Path | str = DEFAULT_MYSTERY_BGM_DIR,
) -> Path:
    """将每幕悬疑配音 + 卡点电影音效 + 暗黑古琴/心跳 BGM 混音并做 `-14 LUFS` 响度标准化。"""
    total_sec = max(1.0, ep.total_duration_ms / 1000.0)
    inputs: list[str] = []
    filter_parts: list[str] = []
    mix_labels: list[str] = []

    # 0 号输入：暗黑循环氛围 BGM（自动压低到 -17dB 左右，绝不盖过低沉人声）
    bgm_path = ensure_mystery_bgm_wav(ep.bgm_style, bgm_dir=bgm_dir)
    inputs.extend(["-stream_loop", "-1", "-i", str(bgm_path)])
    filter_parts.append(f"[0:a]atrim=0:{total_sec:.3f},volume=0.20,afade=t=in:st=0:d=0.4,afade=t=out:st={max(0.1, total_sec-0.8):.3f}:d=0.7[bgm]")
    mix_labels.append("[bgm]")

    idx = 1
    cursor_ms = 0
    for sc in ep.scenes:
        dur_ms = max(1500, sc.duration_ms)
        # 人声轨道
        if sc.audio_path and Path(sc.audio_path).exists():
            inputs.extend(["-i", str(sc.audio_path)])
            delay = max(0, cursor_ms + 80)
            lbl = f"[v{idx}]"
            filter_parts.append(f"[{idx}:a]aresample=48000,volume=1.18,adelay={delay}|{delay}{lbl}")
            mix_labels.append(lbl)
            idx += 1

        # 电影悬疑音效（卡在每幕入场瞬间，形成强烈情绪冲击）
        sfx_wav = ensure_mystery_sfx_wav(sc.sfx, sfx_dir=sfx_dir)
        if sfx_wav and sfx_wav.exists():
            inputs.extend(["-i", str(sfx_wav)])
            delay = max(0, cursor_ms)
            lbl = f"[s{idx}]"
            filter_parts.append(f"[{idx}:a]aresample=48000,volume=0.58,adelay={delay}|{delay}{lbl}")
            mix_labels.append(lbl)
            idx += 1

        cursor_ms += dur_ms

    # 若没有任何人声（纯静音离线测试），补一段底噪静音保证时长精准
    inputs.extend(["-f", "lavfi", "-t", f"{total_sec:.3f}", "-i", "anullsrc=r=48000:cl=stereo"])
    filter_parts.append(f"[{idx}:a]volume=0.0[sil]")
    mix_labels.append("[sil]")

    n_mix = len(mix_labels)
    filter_parts.append(
        f"{''.join(mix_labels)}amix=inputs={n_mix}:duration=first:dropout_transition=0:normalize=0,"
        f"atrim=0:{total_sec:.3f},loudnorm=I=-14:TP=-1.5:LRA=11[aout]"
    )

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg_bin,
        "-y",
        *inputs,
        "-filter_complex",
        ";".join(filter_parts),
        "-map",
        "[aout]",
        "-ar",
        "48000",
        "-ac",
        "2",
        str(out_wav),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if res.returncode != 0:
        raise RuntimeError(f"暗黑悬疑音轨混音失败：{res.stderr[-500:]}")
    return out_wav


class _RangeStaticHandler(SimpleHTTPRequestHandler):
    """支持 HTTP `Range` / `206 Partial Content` 的本地文件服务（Chromium 视频 seek 必备）。"""

    def log_message(self, format: str, *args: Any) -> None:
        return

    def send_head(self) -> Any:
        path = self.translate_path(self.path)
        if os.path.isdir(path) or not os.path.exists(path):
            return super().send_head()
        ctype = self.guess_type(path)
        f = open(path, "rb")
        fs = os.fstat(f.fileno())
        file_len = fs.st_size
        range_hdr = self.headers.get("Range")
        if range_hdr and range_hdr.startswith("bytes="):
            try:
                spec = range_hdr.split("=", 1)[1].split(",", 1)[0].strip()
                s_str, e_str = spec.split("-", 1)
                start = int(s_str) if s_str else 0
                end = int(e_str) if e_str else file_len - 1
                start = max(0, min(start, file_len - 1))
                end = max(start, min(end, file_len - 1))
                length = end - start + 1
                self.send_response(206)
                self.send_header("Content-Type", ctype)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Range", f"bytes {start}-{end}/{file_len}")
                self.send_header("Content-Length", str(length))
                self.end_headers()
                f.seek(start)
                self._range_remaining = length  # type: ignore[attr-defined]
                return f
            except Exception:
                pass
        self._range_remaining = None  # type: ignore[attr-defined]
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(file_len))
        self.end_headers()
        return f

    def copyfile(self, source: Any, outputfile: Any) -> None:
        rem = getattr(self, "_range_remaining", None)
        if rem is None:
            shutil.copyfileobj(source, outputfile)
            return
        chunk = 65536
        while rem > 0:
            data = source.read(min(chunk, rem))
            if not data:
                break
            outputfile.write(data)
            rem -= len(data)


class MysteryVideoExporter:
    """1080×1920 暗黑历史电影短视频渲染与抖音 4 件套打包器。"""

    def __init__(
        self,
        *,
        publish_dir: Path | str = DEFAULT_MYSTERY_PUBLISH_DIR,
        clips_dir: Path | str = DEFAULT_MYSTERY_CLIPS_DIR,
        sfx_dir: Path | str = DEFAULT_MYSTERY_SFX_DIR,
        bgm_dir: Path | str = DEFAULT_MYSTERY_BGM_DIR,
    ) -> None:
        self.publish_dir = Path(publish_dir)
        self.publish_dir.mkdir(parents=True, exist_ok=True)
        self.clip_manager = MysteryClipManager(clips_dir=clips_dir)
        self.sfx_dir = Path(sfx_dir)
        self.bgm_dir = Path(bgm_dir)

    def export(
        self,
        ep: MysteryEpisode,
        *,
        width: int = 1080,
        height: int = 1920,
        fps: int = 24,
        progress_cb: ExportProgressCb | None = None,
    ) -> MysteryExportResult:
        ffmpeg_bin = resolve_ffmpeg_bin()
        if not ffmpeg_bin:
            raise RuntimeError("未找到可用的 ffmpeg，请检查 imageio-ffmpeg 或系统 ffmpeg 安装")

        ep = self.clip_manager.bind_existing_clips(ep)
        bundle_dir = self.publish_dir / f"{ep.episode_id}_9x16"
        bundle_dir.mkdir(parents=True, exist_ok=True)
        video_mp4 = bundle_dir / "video.mp4"
        cover_jpg = bundle_dir / "cover.jpg"
        subtitles_srt = bundle_dir / "subtitles.srt"
        douyin_post_txt = bundle_dir / "douyin_post.txt"
        qa_report_json = bundle_dir / "qa_report.json"

        with tempfile.TemporaryDirectory(prefix="mystery_render_") as tmp_s:
            tmp_dir = Path(tmp_s)
            # 1. 混音暗黑电影音轨
            if progress_cb:
                progress_cb(5, 100, "🎧 正在混音悬疑说书人配音 + 重低音音效 + 暗黑古琴 BGM…")
            mixed_wav = tmp_dir / "mixed.wav"
            mix_mystery_audio_track(
                ep,
                out_wav=mixed_wav,
                ffmpeg_bin=ffmpeg_bin,
                sfx_dir=self.sfx_dir,
                bgm_dir=self.bgm_dir,
            )

            # 2. 准备本地静态舞台目录（stage.html + 拷贝用到的 Flow MP4 与主讲人高清定妆图）
            shutil.copy2(STAGE_HTML_PATH, tmp_dir / "stage.html")
            render_ep = ep.model_copy(deep=True)
            copied_imgs: dict[str, str] = {}
            for sc in render_ep.scenes:
                if sc.clip_path and Path(sc.clip_path).exists():
                    local_name = f"clip_{sc.scene_id}.mp4"
                    shutil.copy2(sc.clip_path, tmp_dir / local_name)
                    sc.clip_url = f"/{local_name}"
                    sc.image_url = ""
                elif sc.image_path and Path(sc.image_path).exists():
                    src_img = str(Path(sc.image_path).resolve())
                    if src_img not in copied_imgs:
                        ext = Path(sc.image_path).suffix or ".jpg"
                        img_name = f"portrait_{len(copied_imgs)}{ext}"
                        shutil.copy2(sc.image_path, tmp_dir / img_name)
                        copied_imgs[src_img] = f"/{img_name}"
                    sc.clip_url = ""
                    sc.image_url = copied_imgs[src_img]
                else:
                    sc.clip_url = ""
                    sc.image_url = ""

            handler_cls = type(
                "BoundRangeHandler",
                (_RangeStaticHandler,),
                {"__init__": lambda s, *a, **kw: _RangeStaticHandler.__init__(s, *a, directory=str(tmp_dir), **kw)},
            )
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
            port = server.server_address[1]
            srv_thread = threading.Thread(target=server.serve_forever, daemon=True)
            srv_thread.start()

            total_ms = max(2000, render_ep.total_duration_ms)
            total_frames = max(1, int(round((total_ms / 1000.0) * fps)))
            silent_mp4 = tmp_dir / "silent.mp4"

            try:
                from playwright.sync_api import sync_playwright

                if progress_cb:
                    progress_cb(12, 100, f"🎥 启动 1080×1920 暗黑电影渲染引擎（共 {total_frames} 帧 @ {fps}fps）…")

                ff_proc = subprocess.Popen(
                    [
                        ffmpeg_bin,
                        "-y",
                        "-f",
                        "image2pipe",
                        "-vcodec",
                        "mjpeg",
                        "-r",
                        str(fps),
                        "-i",
                        "-",
                        "-c:v",
                        "libx264",
                        "-preset",
                        "veryfast",
                        "-crf",
                        "23",
                        "-pix_fmt",
                        "yuv420p",
                        "-movflags",
                        "+faststart",
                        str(silent_mp4),
                    ],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                )

                with sync_playwright() as pw:
                    browser = pw.chromium.launch(
                        channel="chrome",
                        headless=True,
                        args=["--autoplay-policy=no-user-gesture-required", "--mute-audio"],
                    )
                    try:
                        page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
                        page.goto(f"http://127.0.0.1:{port}/stage.html", wait_until="load", timeout=20000)
                        page.evaluate("ep => window.__MYSTERY_STAGE__.loadEpisode(ep)", render_ep.model_dump())

                        assert ff_proc.stdin is not None
                        report_step = max(1, total_frames // 10)
                        for f_idx in range(total_frames):
                            t_ms = int(round((f_idx * 1000.0) / fps))
                            page.evaluate("t => window.__MYSTERY_STAGE__.renderAt(t, { livePreview: false })", t_ms)
                            jpg_bytes = page.screenshot(type="jpeg", quality=90)
                            ff_proc.stdin.write(jpg_bytes)
                            if progress_cb and (f_idx % report_step == 0 or f_idx == total_frames - 1):
                                pct = 15 + int(round((f_idx + 1) / total_frames * 70))
                                progress_cb(pct, 100, f"🎞️ 渲染电影帧 {f_idx + 1}/{total_frames}（{pct}%）")
                    finally:
                        browser.close()

                assert ff_proc.stdin is not None
                ff_proc.stdin.close()
                _, ff_err = ff_proc.communicate(timeout=180)
                if ff_proc.returncode != 0:
                    raise RuntimeError(f"FFmpeg 视频编码失败：{ff_err.decode('utf-8', 'ignore')[-400:]}")
            finally:
                server.shutdown()
                server.server_close()

            # 3. 音画合成最终成片
            if progress_cb:
                progress_cb(88, 100, "🔊 正在合成为最终 1080p H.264 + AAC 成片…")
            mux_res = subprocess.run(
                [
                    ffmpeg_bin,
                    "-y",
                    "-i",
                    str(silent_mp4),
                    "-i",
                    str(mixed_wav),
                    "-c:v",
                    "copy",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "160k",
                    "-shortest",
                    "-movflags",
                    "+faststart",
                    str(video_mp4),
                ],
                capture_output=True,
                text=True,
                timeout=120,
            )
            if mux_res.returncode != 0:
                raise RuntimeError(f"音画合成失败：{mux_res.stderr[-400:]}")

        # 4. 生成暗金海报封面 + SRT 字幕 + 抖音文案 + QA 质检
        if progress_cb:
            progress_cb(94, 100, "🖼️ 正在绘制暗黑鎏金封面并生成抖音 4 件套发布包…")
        generate_dark_poster_cover(ep, video_mp4=video_mp4, out_cover_jpg=cover_jpg, ffmpeg_bin=ffmpeg_bin)
        subtitles_srt.write_text(build_mystery_srt(ep), encoding="utf-8")
        douyin_post_txt.write_text(format_mystery_douyin_post_txt(ep.douyin_copy), encoding="utf-8")

        qa = verify_exported_video(
            mp4_path=video_mp4,
            expected_duration_ms=ep.total_duration_ms,
            require_audio=True,
            ffmpeg_bin=ffmpeg_bin,
        )
        qa_report_json.write_text(qa.model_dump_json(indent=2), encoding="utf-8")

        if progress_cb:
            progress_cb(100, 100, f"✅ 成片已就绪（{video_mp4.stat().st_size / 1024 / 1024:.1f} MB，QA={'通过' if qa.passed else '警告'}）")

        return MysteryExportResult(
            episode_id=ep.episode_id,
            title=ep.title,
            width=width,
            height=height,
            fps=fps,
            duration_ms=ep.total_duration_ms,
            mp4_path=str(video_mp4),
            bundle_dir=str(bundle_dir),
            cover_jpg=str(cover_jpg),
            subtitles_srt=str(subtitles_srt),
            douyin_post_txt=str(douyin_post_txt),
            qa_report_json=str(qa_report_json),
            qa_passed=bool(qa.passed),
            file_size_bytes=video_mp4.stat().st_size if video_mp4.exists() else 0,
        )
