"""`comedy_studio.exporter` — 双人脱口秀 1080×1920 竖屏视频渲染 + 综艺音效精准卡点混音 + 抖音 4 件套打包。

复用本仓已验证的底层能力：
- `k12_tutor.tts.build_default_tts()`（Gemini 3.8 Flash Lite TTS 免费双音色优先 → 百炼兜底）
- `k12_tutor.video.exporter.resolve_ffmpeg_bin()` + Playwright 逐帧流式管道直写 FFmpeg H.264/AAC
- `story_studio.exporter.verify_exported_video()`（自动黑帧/封面亮度/音画时长 QA 门禁）
"""

from __future__ import annotations

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
from typing import Any, Callable
import wave

from pydantic import BaseModel

from ..k12_tutor.tts import DEFAULT_AUDIO_CACHE_DIR, K12TTSService, build_default_tts
from ..k12_tutor.video.exporter import resolve_ffmpeg_bin
from ..story_studio.exporter import VideoQAReport, verify_exported_video
from .audience_library import DEFAULT_AUDIENCE_CLIPS_DIR, AudienceReactionLibrary
from .host_library import DEFAULT_HOST_CLIPS_DIR, HostMotionLibrary
from .lipsync import build_episode_lipsync_map
from .schemas import (
    DEFAULT_COMEDY_ASSETS_DIR,
    AudienceReactionType,
    ComedyDouyinCopy,
    ComedyEpisode,
    ComedySfxTag,
    MotionClipSlot,
    get_host_duo_preset,
)
from .sfx_pack import (
    DEFAULT_COMEDY_BGM_DIR,
    DEFAULT_COMEDY_SFX_DIR,
    ensure_audience_crowd_wav,
    ensure_comedy_bgm_wav,
    ensure_comedy_sfx_wav,
)

DEFAULT_COMEDY_VIDEOS_DIR = DEFAULT_COMEDY_ASSETS_DIR / "videos"
DEFAULT_COMEDY_PUBLISH_DIR = DEFAULT_COMEDY_ASSETS_DIR / "publish"
STAGE_HTML_PATH = Path(__file__).resolve().parent / "stage.html"
STAGE_3D_HTML_PATH = Path(__file__).resolve().parent / "stage_3d.html"
VENDOR_DIR = Path(__file__).resolve().parent / "vendor"

ExportProgressCallback = Callable[[int, int, str], None]


class ComedyExportResult(BaseModel):
    episode_id: str
    title: str
    aspect_ratio: str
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
            import re

            m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", res.stderr or "")
            if m:
                h, mn, sec = int(m.group(1)), int(m.group(2)), float(m.group(3))
                return int(round((h * 3600 + mn * 60 + sec) * 1000))
        except Exception:
            pass
    return None


def bind_comedy_tts(
    episode: ComedyEpisode,
    *,
    tts: K12TTSService | None = None,
    use_tts: bool = True,
) -> ComedyEpisode:
    """为脱口秀每一拍合成对应角色的双人音色配音并回填精准毫秒时长。"""
    ep = episode.model_copy(deep=True)
    if not use_tts:
        return ep
    provider = tts or build_default_tts(use_env_tts=True)
    if provider is None:
        return ep

    for beat in ep.beats:
        if not beat.line.strip():
            continue
        try:
            res = provider.synthesize(beat.line, voice=beat.tts_voice or "kid_boy", rate=1.08)
            local_p = Path(res.file_path)
            if local_p.exists():
                beat.audio_path = str(local_p)
                try:
                    rel = local_p.resolve().relative_to(DEFAULT_AUDIO_CACHE_DIR.resolve()).as_posix()
                    beat.audio_url = f"/k12_audio/{rel}"
                except Exception:
                    beat.audio_url = f"/k12_audio/{local_p.name}"
                dur_ms = _probe_audio_duration_ms(local_p)
                if dur_ms and dur_ms > 500:
                    # 甩包袱音效额外预留 380ms 笑点停顿
                    extra = 380 if beat.sfx in (
                        ComedySfxTag.RIMSHOT,
                        ComedySfxTag.VINE_BOOM,
                        ComedySfxTag.CROW,
                        ComedySfxTag.LAUGH,
                    ) else 180
                    beat.audio_duration_ms = max(1200, dur_ms + extra)
        except Exception:
            continue
    return ep


def format_comedy_douyin_post_txt(copy: ComedyDouyinCopy) -> str:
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
        "【置顶评论区互动钩子】",
        copy.comment_bait.strip(),
        "",
        "【合规提醒】",
        copy.ai_disclosure.strip(),
        "",
    ]
    return "\n".join(lines)


def _format_srt_time(ms: int) -> str:
    ms = max(0, int(ms))
    h = ms // 3600000
    ms %= 3600000
    m = ms // 60000
    ms %= 60000
    s = ms // 1000
    rem = ms % 1000
    return f"{h:02d}:{m:02d}:{s:02d},{rem:03d}"


def build_comedy_srt(episode: ComedyEpisode) -> str:
    cursor = 0
    blocks: list[str] = []
    for idx, beat in enumerate(episode.beats, start=1):
        dur = max(1200, int(beat.audio_duration_ms))
        start_ms = cursor
        end_ms = cursor + dur - 60
        blocks.append(
            f"{idx}\n{_format_srt_time(start_ms)} --> {_format_srt_time(end_ms)}\n{beat.speaker_name}：{beat.line}\n"
        )
        cursor += dur
    return "\n".join(blocks)


def mix_comedy_audio_track(
    episode: ComedyEpisode,
    out_wav: Path,
    *,
    ffmpeg_bin: str = "",
    sfx_dir: Path | str = DEFAULT_COMEDY_SFX_DIR,
    bgm_dir: Path | str = DEFAULT_COMEDY_BGM_DIR,
    enable_sfx: bool = True,
    normalize_loudness: bool = True,
) -> Path | None:
    """将双人配音轨 + 精准卡点综艺音效 + 自动闪避喜剧 BGM 混音为单条 -14 LUFS 音轨。"""
    ff = ffmpeg_bin or resolve_ffmpeg_bin()
    if not ff:
        return None
    total_ms = max(1500, episode.total_duration_ms)
    total_sec = total_ms / 1000.0
    out_wav.parent.mkdir(parents=True, exist_ok=True)

    inputs: list[str] = []
    filter_parts: list[str] = []
    voice_labels: list[str] = []
    sfx_labels: list[str] = []
    in_idx = 0

    # 1) 基准静音底轨，保证精确时长
    inputs.extend(["-f", "lavfi", "-t", f"{total_sec:.3f}", "-i", "anullsrc=r=44100:cl=stereo"])
    base_idx = in_idx
    in_idx += 1

    # 2) 按节拍时间戳精确铺入双人配音 + 综艺音效
    cursor_ms = 0
    for beat in episode.beats:
        dur_ms = max(1200, int(beat.audio_duration_ms))
        ap = Path(beat.audio_path) if beat.audio_path else None
        if ap and ap.exists():
            inputs.extend(["-i", str(ap)])
            lbl = f"v{in_idx}"
            filter_parts.append(
                f"[{in_idx}:a]aresample=44100,aformat=channel_layouts=stereo,adelay={cursor_ms}|{cursor_ms},volume=1.12[{lbl}]"
            )
            voice_labels.append(f"[{lbl}]")
            in_idx += 1

        if enable_sfx and beat.sfx != ComedySfxTag.NONE:
            sfx_p = ensure_comedy_sfx_wav(beat.sfx, sfx_dir=sfx_dir)
            if sfx_p and sfx_p.exists():
                sfx_offset = cursor_ms + 60 if beat.sfx_timing == "start" else max(cursor_ms, cursor_ms + dur_ms - 620)
                inputs.extend(["-i", str(sfx_p)])
                slbl = f"s{in_idx}"
                filter_parts.append(
                    f"[{in_idx}:a]aresample=44100,aformat=channel_layouts=stereo,adelay={sfx_offset}|{sfx_offset},volume=0.72[{slbl}]"
                )
                sfx_labels.append(f"[{slbl}]")
                in_idx += 1

        # 若该拍带台下观众互动反应且主音效未重复播放同类笑声，叠加现场观众席起哄/鼓掌/倒吸气声
        if enable_sfx and beat.audience_reaction != AudienceReactionType.NONE:
            skip_dup = (
                (beat.audience_reaction == AudienceReactionType.LAUGH and beat.sfx == ComedySfxTag.LAUGH)
                or (beat.audience_reaction == AudienceReactionType.CONFUSED and beat.sfx == ComedySfxTag.CROW)
            )
            if not skip_dup:
                crowd_p = ensure_audience_crowd_wav(beat.audience_reaction.value, sfx_dir=sfx_dir)
                if crowd_p and crowd_p.exists():
                    c_offset = max(cursor_ms, cursor_ms + dur_ms - 1050)
                    inputs.extend(["-i", str(crowd_p)])
                    clbl = f"c{in_idx}"
                    filter_parts.append(
                        f"[{in_idx}:a]aresample=44100,aformat=channel_layouts=stereo,adelay={c_offset}|{c_offset},volume=0.55[{clbl}]"
                    )
                    sfx_labels.append(f"[{clbl}]")
                    in_idx += 1
        cursor_ms += dur_ms

    # 合并纯人声总线（仅在有真实配音轨时构建，供 BGM 触发自动闪避）
    if voice_labels:
        v_mix_in = f"[{base_idx}:a]" + "".join(voice_labels)
        filter_parts.append(f"{v_mix_in}amix=inputs={len(voice_labels) + 1}:duration=first:normalize=0[voice_bus]")

    # 合并音效总线
    if sfx_labels:
        s_mix_in = f"[{base_idx}:a]" + "".join(sfx_labels)
        filter_parts.append(f"{s_mix_in}amix=inputs={len(sfx_labels) + 1}:duration=first:normalize=0[sfx_bus]")
    else:
        filter_parts.append(f"[{base_idx}:a]anull[sfx_bus]")

    # 3) 喜剧 BGM 循环铺底 + 人声自动闪避（sidechaincompress）
    bgm_wav = ensure_comedy_bgm_wav(episode.bgm_mood, duration_sec=20.0, bgm_dir=bgm_dir)
    if bgm_wav and bgm_wav.exists():
        inputs.extend(["-stream_loop", "-1", "-t", f"{total_sec:.3f}", "-i", str(bgm_wav)])
        bgm_idx = in_idx
        in_idx += 1
        filter_parts.append(
            f"[{bgm_idx}:a]aresample=44100,aformat=channel_layouts=stereo,volume=0.20[bgm_raw]"
        )
        if voice_labels:
            filter_parts.append("[voice_bus]asplit=2[v_sc][v_main]")
            filter_parts.append(
                "[bgm_raw][v_sc]sidechaincompress=threshold=0.025:ratio=6:attack=15:release=240[bgm_duck]"
            )
            filter_parts.append("[v_main][bgm_duck][sfx_bus]amix=inputs=3:duration=first:normalize=0[pre_norm]")
        else:
            filter_parts.append("[bgm_raw][sfx_bus]amix=inputs=2:duration=first:normalize=0[pre_norm]")
    elif voice_labels:
        filter_parts.append("[voice_bus][sfx_bus]amix=inputs=2:duration=first:normalize=0[pre_norm]")
    else:
        filter_parts.append("[sfx_bus]anull[pre_norm]")

    if normalize_loudness:
        filter_parts.append("[pre_norm]loudnorm=I=-14:TP=-1.5:LRA=11[aout]")
    else:
        filter_parts.append("[pre_norm]anull[aout]")

    cmd = [
        ff,
        "-y",
        *inputs,
        "-filter_complex",
        ";".join(filter_parts),
        "-map",
        "[aout]",
        "-t",
        f"{total_sec:.3f}",
        "-c:a",
        "pcm_s16le",
        str(out_wav),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if res.returncode != 0 or not out_wav.exists():
        raise RuntimeError(f"脱口秀混音失败：{res.stderr[-360:]}")
    return out_wav


class _QuietHandler(SimpleHTTPRequestHandler):
    """支持 HTTP 206 Partial Content (Range) 的本地静态文件服，确保 Chromium <video>.currentTime 逐帧精准 seek！"""

    def log_message(self, format: str, *args: Any) -> None:
        return

    def send_head(self):  # type: ignore[override]
        path = Path(self.translate_path(self.path))
        if not path.is_file():
            return super().send_head()
        range_hdr = self.headers.get("Range")
        ctype = self.guess_type(str(path))
        size = path.stat().st_size
        if not range_hdr or not range_hdr.startswith("bytes="):
            f = path.open("rb")
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(size))
            self.send_header("Accept-Ranges", "bytes")
            self.end_headers()
            self._range_end = None
            return f

        try:
            spec = range_hdr.replace("bytes=", "", 1).split(",")[0].strip()
            s_str, _, e_str = spec.partition("-")
            start = int(s_str) if s_str else 0
            end = int(e_str) if e_str else (size - 1)
            start = max(0, min(start, size - 1))
            end = max(start, min(end, size - 1))
        except Exception:
            start, end = 0, size - 1

        f = path.open("rb")
        f.seek(start)
        length = end - start + 1
        self.send_response(206)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Content-Length", str(length))
        self.end_headers()
        self._range_end = end
        return f

    def copyfile(self, source, outputfile) -> None:  # type: ignore[override]
        end = getattr(self, "_range_end", None)
        if end is None:
            super().copyfile(source, outputfile)
            return
        remaining = end - source.tell() + 1
        while remaining > 0:
            chunk = source.read(min(65536, remaining))
            if not chunk:
                break
            outputfile.write(chunk)
            remaining -= len(chunk)


class ComedyVideoExporter:
    """渲染 9:16 1080P 双人脱口秀视频并自动生成抖音 4 件套发布包。"""

    def __init__(
        self,
        *,
        host_library: HostMotionLibrary | None = None,
        audience_library: AudienceReactionLibrary | None = None,
        videos_dir: Path | str = DEFAULT_COMEDY_VIDEOS_DIR,
        publish_root: Path | str = DEFAULT_COMEDY_PUBLISH_DIR,
        ffmpeg_bin: str = "",
        mock_render: bool = False,
    ) -> None:
        self.host_library = host_library or HostMotionLibrary(DEFAULT_HOST_CLIPS_DIR)
        self.audience_library = audience_library or AudienceReactionLibrary(DEFAULT_AUDIENCE_CLIPS_DIR)
        self.videos_dir = Path(videos_dir)
        self.publish_root = Path(publish_root)
        self.ffmpeg_bin = ffmpeg_bin or (resolve_ffmpeg_bin() or "")
        self.mock_render = mock_render

    def build_media_map_for_episode(self, episode: ComedyEpisode, *, url_prefix: str = "") -> dict[str, Any]:
        duo = get_host_duo_preset(episode.duo_preset_id)
        host_img = Path(duo.reference_image_path)
        host_img_url = f"{url_prefix}/hosts/{host_img.name}" if host_img.exists() else ""
        slot_clips: dict[str, str] = {}
        for slot in MotionClipSlot:
            p = self.host_library.resolve_slot_clip(duo.preset_id, slot)
            if p and p.exists():
                rel = p.relative_to(self.host_library.clips_root)
                slot_clips[slot.value] = f"{url_prefix}/host_clips/{rel.as_posix()}"
        audience_clips: dict[str, str] = {}
        for r in (
            AudienceReactionType.LAUGH,
            AudienceReactionType.SHOCK,
            AudienceReactionType.CONFUSED,
            AudienceReactionType.CHEER,
        ):
            ap = self.audience_library.resolve_clip(r)
            if ap and ap.exists():
                audience_clips[r.value] = f"{url_prefix}/audience_clips/{ap.name}"
        return {
            "host_image": host_img_url,
            "slot_clips": slot_clips,
            "beat_clips": {},
            "audience_clips": audience_clips,
            "lipsync": build_episode_lipsync_map(episode, fps=max(15, int(episode.fps or 30))),
        }

    def export_mp4(
        self,
        episode: ComedyEpisode,
        *,
        quality: str = "1080p",
        render_mode: str = "3d_talkinghead",
        enable_sfx: bool = True,
        normalize_loudness: bool = True,
        progress_cb: ExportProgressCallback | None = None,
    ) -> ComedyExportResult:
        from .writer import ensure_episode_audience_interactions

        episode = ensure_episode_audience_interactions(episode)
        is_portrait = episode.aspect_ratio != "16:9"
        if quality == "720p":
            width, height = (720, 1280) if is_portrait else (1280, 720)
        else:
            width, height = (1080, 1920) if is_portrait else (1920, 1080)
        fps = max(15, int(episode.fps or 30))
        duration_ms = max(1500, episode.total_duration_ms)

        ratio_slug = "9x16" if is_portrait else "16x9"
        bundle_dir = self.publish_root / f"{episode.episode_id}_{ratio_slug}"
        bundle_dir.mkdir(parents=True, exist_ok=True)
        video_mp4 = bundle_dir / "video.mp4"
        cover_jpg = bundle_dir / "cover.jpg"
        srt_path = bundle_dir / "subtitles.srt"
        post_txt = bundle_dir / "douyin_post.txt"
        qa_json = bundle_dir / "qa_report.json"

        srt_path.write_text(build_comedy_srt(episode), encoding="utf-8")
        post_txt.write_text(format_comedy_douyin_post_txt(episode.douyin_copy), encoding="utf-8")

        if self.mock_render:
            # 单元测试轻模式：写入合法 ftyp 假 MP4 与封面
            video_mp4.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 8192)
            duo = get_host_duo_preset(episode.duo_preset_id)
            ref = Path(duo.reference_image_path)
            if ref.exists():
                shutil.copy2(ref, cover_jpg)
            else:
                cover_jpg.write_bytes(b"\xff\xd8\xff\xe0MOCK_JPG")
            qa = VideoQAReport(
                passed=True,
                mp4_path=str(video_mp4),
                file_size_bytes=video_mp4.stat().st_size,
                resolution=f"{width}x{height}",
                has_video=True,
                has_audio=True,
                duration_ms=duration_ms,
                expected_duration_ms=duration_ms,
                duration_delta_ms=0,
                black_frame_hits=0,
                frame1_luma=145.0,
                issues=[],
            )
            qa_json.write_text(qa.model_dump_json(indent=2), encoding="utf-8")
            return ComedyExportResult(
                episode_id=episode.episode_id,
                title=episode.title,
                aspect_ratio=episode.aspect_ratio,
                width=width,
                height=height,
                fps=fps,
                duration_ms=duration_ms,
                mp4_path=str(video_mp4),
                bundle_dir=str(bundle_dir),
                cover_jpg=str(cover_jpg),
                subtitles_srt=str(srt_path),
                douyin_post_txt=str(post_txt),
                qa_report_json=str(qa_json),
                qa_passed=True,
                file_size_bytes=video_mp4.stat().st_size,
            )

        ff = self.ffmpeg_bin or resolve_ffmpeg_bin()
        if not ff:
            raise RuntimeError("缺少 FFmpeg，无法导出脱口秀 MP4。")

        with tempfile.TemporaryDirectory(prefix="comedy_export_") as td:
            td_path = Path(td)
            mixed_wav = mix_comedy_audio_track(
                episode,
                td_path / "mixed_audio.wav",
                ffmpeg_bin=ff,
                enable_sfx=enable_sfx,
                normalize_loudness=normalize_loudness,
            )

            # 启动临时静态文件服供无头 Chromium 渲染 3D/2D 舞台及静态图/循环视频/Three.js
            serve_root = td_path / "www"
            serve_root.mkdir(parents=True, exist_ok=True)
            use_3d = (render_mode or "3d_talkinghead").strip().lower() in ("3d", "3d_talkinghead", "talkinghead")
            target_html_name = "stage_3d.html" if use_3d else "stage.html"
            shutil.copy2(STAGE_HTML_PATH, serve_root / "stage.html")
            if STAGE_3D_HTML_PATH.exists():
                shutil.copy2(STAGE_3D_HTML_PATH, serve_root / "stage_3d.html")
            if VENDOR_DIR.exists():
                (serve_root / "vendor").symlink_to(VENDOR_DIR.resolve())
            hosts_src = DEFAULT_COMEDY_ASSETS_DIR / "hosts"
            if hosts_src.exists():
                (serve_root / "hosts").symlink_to(hosts_src.resolve())
            if self.host_library.clips_root.exists():
                (serve_root / "host_clips").symlink_to(self.host_library.clips_root.resolve())
            if self.audience_library.clips_root.exists():
                (serve_root / "audience_clips").symlink_to(self.audience_library.clips_root.resolve())

            handler = partial(_QuietHandler, directory=str(serve_root))
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
            port = httpd.server_address[1]
            t = threading.Thread(target=httpd.serve_forever, daemon=True)
            t.start()

            try:
                from playwright.sync_api import sync_playwright

                total_frames = max(1, int(round(duration_ms / 1000.0 * fps)))
                ff_cmd = [
                    ff,
                    "-y",
                    "-f",
                    "image2pipe",
                    "-vcodec",
                    "mjpeg",
                    "-r",
                    str(fps),
                    "-i",
                    "-",
                ]
                if mixed_wav and mixed_wav.exists():
                    ff_cmd.extend(["-i", str(mixed_wav)])
                ff_cmd.extend(
                    [
                        "-c:v",
                        "libx264",
                        "-pix_fmt",
                        "yuv420p",
                        "-preset",
                        "medium",
                        "-crf",
                        "23",
                        "-movflags",
                        "+faststart",
                    ]
                )
                if mixed_wav and mixed_wav.exists():
                    ff_cmd.extend(["-c:a", "aac", "-b:a", "128k", "-shortest"])
                ff_cmd.append(str(video_mp4))

                proc = subprocess.Popen(ff_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
                media_map = self.build_media_map_for_episode(episode, url_prefix="")

                try:
                    with sync_playwright() as p:
                        launch_args = ["--enable-webgl", "--ignore-gpu-blocklist"]
                        try:
                            browser = p.chromium.launch(headless=True, channel="chrome", args=launch_args)
                        except Exception:
                            browser = p.chromium.launch(headless=True, args=launch_args)
                        page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
                        page.goto(f"http://127.0.0.1:{port}/{target_html_name}?export=1", wait_until="networkidle", timeout=30000)
                        page.wait_for_function("() => typeof window.__loadComedyEpisode === 'function'", timeout=15000)
                        page.evaluate(
                            "([ep, mm]) => window.__loadComedyEpisode(ep, mm)",
                            [episode.model_dump(mode="json"), media_map],
                        )
                        for f_idx in range(total_frames):
                            cur_ms = int(round(f_idx * 1000.0 / fps))
                            page.evaluate("ms => window.__seekToMsAsync(ms)", cur_ms)
                            jpg_bytes = page.screenshot(type="jpeg", quality=88)
                            if f_idx == 0:
                                cover_jpg.write_bytes(jpg_bytes)
                            assert proc.stdin is not None
                            proc.stdin.write(jpg_bytes)
                            if progress_cb and (f_idx == 0 or (f_idx + 1) % max(1, total_frames // 10) == 0 or f_idx + 1 == total_frames):
                                progress_cb(f_idx + 1, total_frames, f"渲染第 {f_idx + 1}/{total_frames} 帧")
                        browser.close()
                finally:
                    if proc.stdin:
                        proc.stdin.close()
                    _, err_bytes = proc.communicate(timeout=180)
                    if proc.returncode != 0:
                        raise RuntimeError(f"FFmpeg 编码失败：{err_bytes.decode('utf-8', 'ignore')[-360:]}")
            finally:
                httpd.shutdown()

        qa = verify_exported_video(
            video_mp4,
            expected_duration_ms=duration_ms,
            require_audio=True,
            ffmpeg_bin=ff,
        )
        qa_json.write_text(qa.model_dump_json(indent=2), encoding="utf-8")

        return ComedyExportResult(
            episode_id=episode.episode_id,
            title=episode.title,
            aspect_ratio=episode.aspect_ratio,
            width=width,
            height=height,
            fps=fps,
            duration_ms=duration_ms,
            mp4_path=str(video_mp4),
            bundle_dir=str(bundle_dir),
            cover_jpg=str(cover_jpg),
            subtitles_srt=str(srt_path),
            douyin_post_txt=str(post_txt),
            qa_report_json=str(qa_json),
            qa_passed=qa.passed,
            file_size_bytes=video_mp4.stat().st_size,
        )
