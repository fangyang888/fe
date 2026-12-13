"""`k12_tutor.video.exporter` — 确定性逐帧 1080P MP4 成品视频导出引擎（V3）。

借鉴 `wy51ai/edulab` 的「无头浏览器确定性逐帧步进 + FFmpeg 管道混流」架构：
1. **永不掉帧、永不音画漂移**：不是实时录屏，而是按精确帧率逐帧调用 `stage.html?export=1` 的
   `window.__seekToMs(t_ms)` 截图并通过 `stdin` 管道流式喂给 `ffmpeg`（零海量临时图片落盘）；
2. **纯标准库主音轨合成**：使用 `wave` + `struct` 按每幕真实 `duration_ms` 与 `pause_after_ms`
   精确拼接整节 WAV 主音轨（自动修复流式头、自动将不同采样率/声道重采样统一为 16-bit 单声道 PCM）；
3. **SHA-256 本地缓存 + 飞书云盘可选备份**：相同分镜与画幅自动命中 `data/k12_videos/<hash>.mp4`；
4. **优雅依赖检测**：V1/V2 网页互动播放无需任何额外工具；导出 MP4 前通过 `check_export_prerequisites()`
   明确告知 `ffmpeg` / `playwright` 安装状态与一行安装命令。

CLI 用法示例（先检查环境，确认就绪后再导出）：
    uv run python -m langgraph_py.k12_tutor.video.exporter --check
    uv run python -m langgraph_py.k12_tutor.video.exporter --subject 数学 --topic 08_分数加减法 --use-tts
    uv run python -m langgraph_py.k12_tutor.video.exporter --subject 英语 --unit-hint "Unit 1" --aspect 9:16 --use-tts
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Iterator
import hashlib
import importlib.util
import io
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
from typing import Any, Protocol
import wave

from pydantic import BaseModel, Field

from ..tts import (
    FeishuDriveAudioCache,
    K12TTSService,
    build_default_tts,
    repair_streaming_wav_header,
)
from .schemas import VideoAspectRatio, VideoStoryboard
from .storyboard import StoryboardGenerator, render_srt

DEFAULT_VIDEO_CACHE_DIR = Path("data/k12_videos")
STAGE_HTML_PATH = Path(__file__).with_name("stage.html")


class ExportPrerequisiteError(RuntimeError):
    """缺少本机 MP4 导出依赖（ffmpeg / playwright / chromium）时抛出的友好异常。"""


class ExportPrerequisites(BaseModel):
    """本机 MP4 导出环境检查结果。"""

    ffmpeg_available: bool = False
    ffmpeg_path: str = ""
    playwright_available: bool = False
    stage_html_exists: bool = False
    ready: bool = False
    missing: list[str] = Field(default_factory=list)
    install_hint: str = ""


class VideoExportResult(BaseModel):
    """1080P MP4 成品导出结果。"""

    video_id: str
    storyboard_id: str
    title: str
    mp4_path: str
    srt_path: str
    duration_ms: int
    width: int
    height: int
    fps: int
    total_frames: int
    file_size_bytes: int = 0
    from_cache: bool = False
    remote_file_token: str = ""
    notes: list[str] = Field(default_factory=list)


class IntroClipProvider(Protocol):
    """二期可扩展接口：片头 5 秒高光视频插件协议（如阿里云百炼 wan2.2-s2v）。"""

    def get_intro_clip_path(self, storyboard: VideoStoryboard) -> Path | None: ...


ProgressCallback = Callable[[int, int, str], None]
FrameGenerator = Callable[[VideoStoryboard, int, int, int, ProgressCallback | None], Iterator[bytes]]


def resolve_resolution(
    aspect_ratio: VideoAspectRatio | str,
    *,
    quality: str = "1080p",
) -> tuple[int, int]:
    """根据画幅（16:9 / 9:16）与清晰度档位（1080p / 720p）返回精确像素宽高。"""
    ratio = aspect_ratio.value if isinstance(aspect_ratio, VideoAspectRatio) else str(aspect_ratio)
    q = (quality or "1080p").strip().lower()
    is_portrait = ratio == VideoAspectRatio.PORTRAIT_9_16.value
    if q == "720p":
        return (720, 1280) if is_portrait else (1280, 720)
    return (1080, 1920) if is_portrait else (1920, 1080)


def resolve_ffmpeg_bin() -> str:
    """优先使用系统 PATH 中的 `ffmpeg`，未安装 Homebrew 时自动回退 `imageio-ffmpeg` 内置静态二进制。"""
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).exists():
            return str(exe)
    except Exception:
        pass
    return ""


def check_export_prerequisites() -> ExportPrerequisites:
    """检查本机 `ffmpeg`、`playwright` 与 `video/stage.html` 就绪状态，给出精确安装指引。"""
    ffmpeg_path = resolve_ffmpeg_bin()
    ffmpeg_ok = bool(ffmpeg_path)
    pw_ok = importlib.util.find_spec("playwright") is not None
    stage_ok = STAGE_HTML_PATH.exists()

    missing: list[str] = []
    cmds: list[str] = []
    if not ffmpeg_ok:
        missing.append("ffmpeg")
        cmds.append("uv add imageio-ffmpeg")
    if not pw_ok:
        missing.append("playwright")
        cmds.append("uv add playwright && uv run playwright install chromium")
    if not stage_ok:
        missing.append("video/stage.html")

    return ExportPrerequisites(
        ffmpeg_available=ffmpeg_ok,
        ffmpeg_path=ffmpeg_path,
        playwright_available=pw_ok,
        stage_html_exists=stage_ok,
        ready=ffmpeg_ok and pw_ok and stage_ok,
        missing=missing,
        install_hint=" && ".join(cmds) if cmds else "✅ 导出环境已就绪，可直接导出 1080P MP4。",
    )


def compute_storyboard_cache_key(
    storyboard: VideoStoryboard,
    *,
    width: int,
    height: int,
    fps: int,
    include_audio: bool = True,
) -> str:
    """对分镜核心内容、音频缓存键、画幅与帧率计算确定性 SHA-256 缓存键（24 位十六进制）。"""
    canonical = {
        "storyboard_id": storyboard.storyboard_id,
        "layout": storyboard.layout.value,
        "aspect_ratio": storyboard.aspect_ratio.value,
        "width": int(width),
        "height": int(height),
        "fps": int(fps),
        "include_audio": bool(include_audio),
        "scenes": [
            {
                "scene_id": sc.scene_id,
                "narration": sc.narration,
                "subtitle_primary": sc.subtitle_primary,
                "subtitle_secondary": sc.subtitle_secondary,
                "duration_ms": sc.duration_ms,
                "pause_after_ms": sc.pause_after_ms,
                "audio_cache_key": sc.audio_cache_key,
                "backdrop": sc.backdrop,
                "avatars": [a.model_dump(mode="json") for a in sc.avatars],
                "board_actions": [b.model_dump(mode="json") for b in sc.board_actions],
                "checkpoint": sc.checkpoint.model_dump(mode="json") if sc.checkpoint else None,
            }
            for sc in storyboard.scenes
        ],
    }
    raw = json.dumps(canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _decode_wav_to_mono_pcm16(wav_bytes: bytes, target_sr: int) -> bytes:
    """将任意合法 8/16-bit 单/双声道 WAV 解码并线性重采样为目标采样率的 16-bit 单声道 PCM。"""
    fixed = repair_streaming_wav_header(wav_bytes)
    with wave.open(io.BytesIO(fixed), "rb") as wf:
        ch = max(1, wf.getnchannels())
        sw = wf.getsampwidth()
        sr = max(1, wf.getframerate())
        raw = wf.readframes(wf.getnframes())

    if sw == 2:
        total_samples = len(raw) // 2
        if total_samples == 0:
            return b""
        samples = struct.unpack(f"<{total_samples}h", raw[: total_samples * 2])
    elif sw == 1:
        samples = tuple((b - 128) * 256 for b in raw)
    else:
        return b""

    # 多声道折合为单声道
    if ch > 1:
        mono: list[int] = []
        frame_count = len(samples) // ch
        for i in range(frame_count):
            base = i * ch
            mono.append(sum(samples[base : base + ch]) // ch)
    else:
        mono = list(samples)

    if not mono:
        return b""

    # 采样率不一致时做线性插值重采样（纯标准库，零额外依赖）
    if sr != target_sr:
        out_len = max(1, int(round(len(mono) * target_sr / sr)))
        ratio = (len(mono) - 1) / max(1, out_len - 1) if out_len > 1 else 0.0
        resampled: list[int] = []
        last_idx = len(mono) - 1
        for i in range(out_len):
            pos = i * ratio
            i0 = int(pos)
            i1 = min(last_idx, i0 + 1)
            frac = pos - i0
            val = int(round(mono[i0] * (1.0 - frac) + mono[i1] * frac))
            resampled.append(max(-32768, min(32767, val)))
        mono = resampled

    return struct.pack(f"<{len(mono)}h", *mono)


def merge_storyboard_audio_wav(
    storyboard: VideoStoryboard,
    output_wav_path: Path | None = None,
    *,
    sample_rate: int = 24000,
) -> bytes:
    """按 `storyboard.scene_timings()` 精确拼接整节课程的 16-bit 单声道主音轨 WAV。

    - 若某幕已绑定本地 WAV 文件，自动修复流式头并重采样至 `sample_rate`，精确对齐该幕 `duration_ms`；
    - 若某幕无音频文件（例如离线纯字幕试看导出），自动填充等长静音，保证音画总时长完全一致；
    - 幕间停顿严格按 `pause_after_ms`（末幕最多 600ms）补静音。
    """
    pcm_chunks: list[bytes] = []
    scenes = storyboard.scenes
    for idx, sc in enumerate(scenes):
        target_samples = max(1, int(round(sample_rate * max(300, int(sc.duration_ms)) / 1000.0)))
        scene_pcm = b""
        if sc.audio_file_path:
            ap = Path(sc.audio_file_path)
            if ap.exists() and ap.is_file():
                try:
                    raw_wav = ap.read_bytes()
                    if raw_wav[:4] == b"RIFF":
                        scene_pcm = _decode_wav_to_mono_pcm16(raw_wav, sample_rate)
                except Exception:
                    scene_pcm = b""

        # 对齐到本幕精确 duration_ms（不足补静音，略长截断以杜绝累积漂移）
        target_bytes = target_samples * 2
        if len(scene_pcm) < target_bytes:
            scene_pcm += b"\x00" * (target_bytes - len(scene_pcm))
        elif len(scene_pcm) > target_bytes:
            scene_pcm = scene_pcm[:target_bytes]
        pcm_chunks.append(scene_pcm)

        pause_ms = int(sc.pause_after_ms) if idx < len(scenes) - 1 else min(600, int(sc.pause_after_ms))
        if pause_ms > 0:
            pause_samples = int(round(sample_rate * pause_ms / 1000.0))
            pcm_chunks.append(b"\x00\x00" * pause_samples)

    out_buf = io.BytesIO()
    with wave.open(out_buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"".join(pcm_chunks))

    wav_bytes = out_buf.getvalue()
    if output_wav_path is not None:
        output_wav_path.parent.mkdir(parents=True, exist_ok=True)
        output_wav_path.write_bytes(wav_bytes)
    return wav_bytes


def build_ffmpeg_command(
    *,
    width: int,
    height: int,
    fps: int,
    output_mp4: Path,
    audio_wav: Path | None = None,
    frame_format: str = "mjpeg",
    crf: int = 20,
    preset: str = "medium",
    ffmpeg_bin: str = "ffmpeg",
) -> list[str]:
    """构造兼容性拉满的 H.264 + AAC 管道编码 FFmpeg 命令（支持微信/iOS/安卓/平板直放）。"""
    vcodec_in = "png" if frame_format.lower() == "png" else "mjpeg"
    cmd: list[str] = [
        ffmpeg_bin,
        "-y",
        "-loglevel",
        "error",
        "-f",
        "image2pipe",
        "-vcodec",
        vcodec_in,
        "-framerate",
        str(int(fps)),
        "-i",
        "pipe:0",
    ]
    if audio_wav is not None:
        cmd.extend(["-i", str(audio_wav)])

    cmd.extend(
        [
            "-vf",
            f"scale={int(width)}:{int(height)}:flags=lanczos,format=yuv420p",
            "-c:v",
            "libx264",
            "-profile:v",
            "high",
            "-level",
            "4.1",
            "-preset",
            preset,
            "-crf",
            str(int(crf)),
            "-r",
            str(int(fps)),
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
        ]
    )
    if audio_wav is not None:
        cmd.extend(["-c:a", "aac", "-b:a", "128k", "-shortest"])
    else:
        cmd.append("-an")

    cmd.append(str(output_mp4))
    return cmd


def _playwright_frame_generator(
    storyboard: VideoStoryboard,
    width: int,
    height: int,
    fps: int,
    progress_cb: ProgressCallback | None = None,
) -> Iterator[bytes]:
    """使用无头 Chromium 确定性逐帧步进 `video/stage.html?export=1`，产出 JPEG 字节流。"""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise ExportPrerequisiteError(
            "未安装 playwright。请先运行：uv add playwright && uv run playwright install chromium"
        ) from exc

    total_ms = storyboard.recompute_total_duration_ms()
    total_frames = max(1, int(math.ceil(total_ms * fps / 1000.0)))
    stage_url = f"{STAGE_HTML_PATH.resolve().as_uri()}?export=1"
    sb_dict = storyboard.model_dump(mode="json")

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(headless=True, channel="chrome")
        except Exception:
            browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": int(width), "height": int(height)}, device_scale_factor=1)
            page.goto(stage_url, wait_until="load")
            page.evaluate("sb => window.__loadStoryboard(sb)", sb_dict)
            for frame_idx in range(total_frames):
                t_ms = int(round(frame_idx * 1000.0 / fps))
                page.evaluate("ms => window.__seekToMs(ms)", t_ms)
                jpeg_bytes = page.screenshot(type="jpeg", quality=92)
                if progress_cb and (frame_idx % max(1, fps) == 0 or frame_idx == total_frames - 1):
                    progress_cb(frame_idx + 1, total_frames, f"渲染帧 {frame_idx + 1}/{total_frames}")
                yield jpeg_bytes
        finally:
            browser.close()


class K12VideoExporter:
    """K12 动画微课 1080P MP4 成品导出器（支持依赖注入，方便 0 费用离线单测）。"""

    def __init__(
        self,
        *,
        cache_dir: str | Path = DEFAULT_VIDEO_CACHE_DIR,
        frame_generator: FrameGenerator | None = None,
        ffmpeg_runner: Callable[[list[str], Iterator[bytes]], None] | None = None,
        intro_provider: IntroClipProvider | None = None,
    ) -> None:
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._frame_generator = frame_generator
        self._ffmpeg_runner = ffmpeg_runner
        self.intro_provider = intro_provider

    @staticmethod
    def _default_ffmpeg_runner(cmd: list[str], frames: Iterator[bytes]) -> None:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        assert proc.stdin is not None
        try:
            for frame_bytes in frames:
                proc.stdin.write(frame_bytes)
            proc.stdin.close()
        except BrokenPipeError:
            pass
        _, stderr_bytes = proc.communicate()
        if proc.returncode != 0:
            err = stderr_bytes.decode("utf-8", errors="ignore").strip()
            raise RuntimeError(f"FFmpeg 编码失败（exit {proc.returncode}）：{err or '未知错误'}")

    def _try_backup_to_feishu(self, mp4_path: Path, filename: str) -> tuple[str, str]:
        """可选将 <= 20MB 的成品 MP4 备份到飞书云盘（失败不影响本地导出）。"""
        folder_token = (
            os.getenv("FEISHU_VIDEO_FOLDER_TOKEN")
            or os.getenv("FEISHU_AUDIO_FOLDER_TOKEN")
            or ""
        ).strip()
        if not folder_token:
            return "", "未配置 FEISHU_VIDEO_FOLDER_TOKEN / FEISHU_AUDIO_FOLDER_TOKEN，跳过云盘备份"
        size = mp4_path.stat().st_size if mp4_path.exists() else 0
        if size > 19 * 1024 * 1024:
            return "", f"视频大小 {size / (1024 * 1024):.1f}MB 接近飞书单文件 20MB 限制，已仅保留本地缓存"
        try:
            cache = FeishuDriveAudioCache(folder_token=folder_token)
            try:
                token = cache.upload_file(mp4_path, filename)
                return token, f"已同步备份至飞书云盘（file_token={token}）"
            finally:
                cache.close()
        except Exception as exc:
            return "", f"飞书云盘备份跳过：{exc}"

    def export_mp4(
        self,
        storyboard: VideoStoryboard,
        *,
        output_path: str | Path | None = None,
        quality: str = "1080p",
        overwrite: bool = False,
        include_audio: bool = True,
        backup_to_feishu: bool = False,
        progress_cb: ProgressCallback | None = None,
    ) -> VideoExportResult:
        """将 `VideoStoryboard` 导出为 1080P/720P MP4 成品视频与同名字幕 `.srt`。"""
        total_ms = storyboard.recompute_total_duration_ms()
        fps = int(storyboard.fps or 30)
        width, height = resolve_resolution(storyboard.aspect_ratio, quality=quality)
        total_frames = max(1, int(math.ceil(total_ms * fps / 1000.0)))
        video_id = compute_storyboard_cache_key(
            storyboard,
            width=width,
            height=height,
            fps=fps,
            include_audio=include_audio,
        )

        cached_mp4 = self.cache_dir / f"{video_id}.mp4"
        cached_srt = self.cache_dir / f"{video_id}.srt"
        target_mp4 = Path(output_path) if output_path else cached_mp4
        target_srt = target_mp4.with_suffix(".srt")
        notes: list[str] = []

        # 1) 缓存命中直接秒返回
        if not overwrite and cached_mp4.exists() and cached_mp4.stat().st_size > 0:
            if not cached_srt.exists():
                cached_srt.write_text(render_srt(storyboard), encoding="utf-8")
            if target_mp4.resolve() != cached_mp4.resolve():
                target_mp4.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(cached_mp4, target_mp4)
                shutil.copy2(cached_srt, target_srt)
            notes.append("✅ 命中本地视频缓存，0 秒复用。")
            return VideoExportResult(
                video_id=video_id,
                storyboard_id=storyboard.storyboard_id,
                title=storyboard.title,
                mp4_path=str(target_mp4),
                srt_path=str(target_srt),
                duration_ms=total_ms,
                width=width,
                height=height,
                fps=fps,
                total_frames=total_frames,
                file_size_bytes=target_mp4.stat().st_size,
                from_cache=True,
                notes=notes,
            )

        # 2) 使用真实导出器前校验依赖（注入了 mock frame_generator + ffmpeg_runner 时允许离线单测）
        if self._frame_generator is None or self._ffmpeg_runner is None:
            prereq = check_export_prerequisites()
            if not prereq.ready:
                raise ExportPrerequisiteError(
                    f"缺少 MP4 导出依赖：{', '.join(prereq.missing)}。请先执行：{prereq.install_hint}"
                )

        # 3) 写入配套 SRT 字幕
        srt_text = render_srt(storyboard)
        cached_srt.parent.mkdir(parents=True, exist_ok=True)
        cached_srt.write_text(srt_text, encoding="utf-8")

        # 4) 合并整节 WAV 主音轨 + 逐帧管道喂入 FFmpeg
        frame_gen = self._frame_generator or _playwright_frame_generator
        runner = self._ffmpeg_runner or self._default_ffmpeg_runner

        with tempfile.TemporaryDirectory(prefix="k12_video_") as tmp_dir:
            audio_wav_path: Path | None = None
            if include_audio:
                audio_wav_path = Path(tmp_dir) / f"{video_id}_master.wav"
                merge_storyboard_audio_wav(storyboard, audio_wav_path)

            ffmpeg_bin = resolve_ffmpeg_bin() or "ffmpeg"
            cmd = build_ffmpeg_command(
                width=width,
                height=height,
                fps=fps,
                output_mp4=cached_mp4,
                audio_wav=audio_wav_path,
                frame_format="mjpeg",
                ffmpeg_bin=ffmpeg_bin,
            )
            frames_iter = frame_gen(storyboard, width, height, fps, progress_cb)
            runner(cmd, frames_iter)

        if target_mp4.resolve() != cached_mp4.resolve():
            target_mp4.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(cached_mp4, target_mp4)
            shutil.copy2(cached_srt, target_srt)

        remote_token = ""
        if backup_to_feishu:
            remote_token, bk_note = self._try_backup_to_feishu(cached_mp4, f"{video_id}.mp4")
            notes.append(bk_note)

        file_size = target_mp4.stat().st_size if target_mp4.exists() else 0
        return VideoExportResult(
            video_id=video_id,
            storyboard_id=storyboard.storyboard_id,
            title=storyboard.title,
            mp4_path=str(target_mp4),
            srt_path=str(target_srt),
            duration_ms=total_ms,
            width=width,
            height=height,
            fps=fps,
            total_frames=total_frames,
            file_size_bytes=file_size,
            from_cache=False,
            remote_file_token=remote_token,
            notes=notes,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="K12 卡通动画微课 1080P MP4 导出工具（Playwright + FFmpeg）")
    parser.add_argument("--check", action="store_true", help="仅检查本机 ffmpeg / playwright 环境状态，不生成视频")
    parser.add_argument("--subject", default="数学", help="学科：数学 | 英语")
    parser.add_argument("--topic", default="08_分数加减法", help="数学知识点关键词（如 08_分数加减法 / 18_平面图形与周长）")
    parser.add_argument("--unit-hint", default="Unit 1", help="英语单元提示（如 Unit 1）")
    parser.add_argument("--grade", type=int, default=3, help="年级（1~6，英语建议 3~6）")
    parser.add_argument("--semester", default="上册", help="学期：上册 | 下册")
    parser.add_argument("--aspect", default="16:9", choices=["16:9", "9:16"], help="输出画幅")
    parser.add_argument("--quality", default="1080p", choices=["1080p", "720p"], help="分辨率档位")
    parser.add_argument("--use-tts", action="store_true", help="启用 .env 中的阿里云百炼 TTS 合成真实配音")
    parser.add_argument("--output", default="", help="输出 MP4 路径（默认存入 data/k12_videos/<hash>.mp4）")
    parser.add_argument("--overwrite", action="store_true", help="强制重新渲染，忽略本地缓存")
    parser.add_argument("--backup-feishu", action="store_true", help="导出后尝试备份至飞书云盘")
    args = parser.parse_args()

    prereq = check_export_prerequisites()
    if args.check:
        print(json.dumps(prereq.model_dump(mode="json"), ensure_ascii=False, indent=2))
        return

    if not prereq.ready:
        raise SystemExit(f"❌ 导出环境未就绪，缺少：{', '.join(prereq.missing)}\n👉 请先运行：{prereq.install_hint}")

    tts: K12TTSService | None = build_default_tts(use_env_tts=args.use_tts) if args.use_tts else None
    try:
        gen = StoryboardGenerator(tts=tts)
        if "英语" in args.subject or "english" in args.subject.lower():
            sb = gen.generate_english_storyboard(
                unit_hint=args.unit_hint,
                grade=args.grade,
                semester=args.semester,
                aspect_ratio=args.aspect,
                bind_tts=args.use_tts,
            )
        else:
            sb = gen.generate_math_storyboard(
                topic=args.topic,
                grade=args.grade,
                semester=args.semester,
                aspect_ratio=args.aspect,
                bind_tts=args.use_tts,
            )

        exporter = K12VideoExporter()
        res = exporter.export_mp4(
            sb,
            output_path=args.output or None,
            quality=args.quality,
            overwrite=args.overwrite,
            backup_to_feishu=args.backup_feishu,
            progress_cb=lambda cur, tot, msg: print(f"[{cur}/{tot}] {msg}", flush=True),
        )
        print(json.dumps(res.model_dump(mode="json"), ensure_ascii=False, indent=2))
    finally:
        if tts is not None:
            tts.close()


if __name__ == "__main__":
    main()
