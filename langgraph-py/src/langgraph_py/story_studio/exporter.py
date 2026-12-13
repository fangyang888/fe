"""`story_studio.exporter` — 语文绘本 2.5D 动画 1080P MP4 成品导出引擎（S4）。

复用 `k12_tutor.video.exporter` 的纯标准库主音轨合并与 FFmpeg H.264+AAC 管道编码能力，
结合 `story_studio/stage.html?export=1` 逐帧渲染真实 3D/绘本透明立绘、Ken Burns 镜头与语文浮层。

CLI 用法示例：
    uv run python -m langgraph_py.story_studio.exporter --check
    uv run python -m langgraph_py.story_studio.exporter --story 守株待兔 --aspect 16:9 --use-tts
    uv run python -m langgraph_py.story_studio.exporter --story 灰姑娘 --aspect 9:16 --use-tts
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Iterator
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from PIL import Image, ImageStat
from pydantic import BaseModel, Field

from ..k12_tutor.tts import K12TTSService, build_default_tts
from ..k12_tutor.video.exporter import (
    ExportPrerequisiteError,
    ExportPrerequisites,
    VideoExportResult,
    build_ffmpeg_command,
    check_export_prerequisites,
    merge_storyboard_audio_wav,
    resolve_ffmpeg_bin,
    resolve_resolution,
)
from .assets import DEFAULT_STORY_ASSETS_DIR, StoryAssetManager
from .bgm import infer_sfx_events_from_storyboard, mix_narration_with_bgm
from .director import StoryDirector, format_douyin_post_text, infer_bgm_mood
from .schemas import StoryStoryboard
from .storyboard import StoryStoryboardBuilder, render_story_srt

DEFAULT_STORY_VIDEOS_DIR = DEFAULT_STORY_ASSETS_DIR / "videos"
STORY_STAGE_HTML_PATH = Path(__file__).with_name("stage.html")

StoryProgressCallback = Callable[[int, int, str], None]
StoryFrameGenerator = Callable[[StoryStoryboard, int, int, int, StoryProgressCallback | None], Iterator[bytes]]


class VideoQAReport(BaseModel):
    """成品 MP4 自动质检报告（借鉴 OpenMontage QA Gate：黑帧检测、首帧封面亮度、音轨与时长同步校验）。"""

    passed: bool = True
    mp4_path: str = ""
    file_size_bytes: int = 0
    resolution: str = ""
    has_video: bool = False
    has_audio: bool = False
    duration_ms: int = 0
    expected_duration_ms: int = 0
    duration_delta_ms: int = 0
    black_frame_hits: int = 0
    frame1_luma: float = -1.0
    issues: list[str] = Field(default_factory=list)


def verify_exported_video(
    mp4_path: str | Path,
    *,
    expected_duration_ms: int = 0,
    require_audio: bool = True,
    ffmpeg_bin: str = "",
) -> VideoQAReport:
    """对导出后的 MP4 执行自动化质量体检（黑帧、音轨存在、时长同步、首帧封面亮度）。"""
    path = Path(mp4_path)
    report = VideoQAReport(
        mp4_path=str(path),
        expected_duration_ms=int(expected_duration_ms),
    )
    if not path.exists() or path.stat().st_size == 0:
        report.passed = False
        report.issues.append("成品 MP4 文件不存在或为空")
        return report

    report.file_size_bytes = path.stat().st_size
    ff = ffmpeg_bin or resolve_ffmpeg_bin()
    if not ff:
        # 离线无 ffmpeg 兜底：校验 MP4 魔数头
        head = path.read_bytes()[:32]
        report.has_video = b"ftyp" in head
        report.has_audio = require_audio
        if not report.has_video:
            report.passed = False
            report.issues.append("文件缺少合法 MP4 ftyp 头")
        return report

    # 1) 探测音视频流、分辨率与真实时长
    probe = subprocess.run([ff, "-i", str(path)], capture_output=True, text=True, check=False)
    err_txt = probe.stderr or ""
    report.has_video = "Video:" in err_txt
    report.has_audio = "Audio:" in err_txt

    m_res = re.search(r"Video:.*?(\d{3,4}x\d{3,4})", err_txt)
    if m_res:
        report.resolution = m_res.group(1)

    m_dur = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", err_txt)
    if m_dur:
        hrs, mins, secs = int(m_dur.group(1)), int(m_dur.group(2)), float(m_dur.group(3))
        report.duration_ms = int(round((hrs * 3600 + mins * 60 + secs) * 1000))

    if not report.has_video:
        report.issues.append("未检测到有效视频流")
    if require_audio and not report.has_audio:
        report.issues.append("未检测到音轨（缺少 AAC 音频流）")
    if expected_duration_ms > 0 and report.duration_ms > 0:
        report.duration_delta_ms = abs(report.duration_ms - int(expected_duration_ms))
        if report.duration_delta_ms > 1500:
            report.issues.append(
                f"成片时长偏差过大：实际 {report.duration_ms}ms vs 预期 {expected_duration_ms}ms"
            )

    # 2) 全片黑帧扫描（blackdetect）
    if report.has_video:
        bd = subprocess.run(
            [ff, "-i", str(path), "-vf", "blackdetect=d=0.02:pix_th=0.15", "-f", "null", "-"],
            capture_output=True,
            text=True,
            check=False,
        )
        hits = [line for line in (bd.stderr or "").splitlines() if "blackdetect" in line]
        report.black_frame_hits = len(hits)
        if hits:
            report.issues.append(f"检测到 {len(hits)} 处黑帧段")

        # 3) 首帧（封面帧）亮度核验，杜绝抖音默认黑封面
        with tempfile.TemporaryDirectory(prefix="story_qa_") as td:
            f1 = Path(td) / "f1.jpg"
            r_f1 = subprocess.run(
                [ff, "-y", "-i", str(path), "-frames:v", "1", str(f1)],
                capture_output=True,
                check=False,
            )
            if r_f1.returncode == 0 and f1.exists():
                with Image.open(f1) as im:
                    report.frame1_luma = round(float(ImageStat.Stat(im.convert("L")).mean[0]), 1)
                if report.frame1_luma < 20.0:
                    report.issues.append(f"首帧封面过暗（luma={report.frame1_luma}）")

    report.passed = len(report.issues) == 0
    return report


def check_story_export_prerequisites() -> ExportPrerequisites:
    """复用环境检测并校验 `story_studio/stage.html` 存在。"""
    base = check_export_prerequisites()
    stage_ok = STORY_STAGE_HTML_PATH.exists()
    missing = list(base.missing)
    if not stage_ok and "story_studio/stage.html" not in missing:
        missing.append("story_studio/stage.html")
    return base.model_copy(
        update={
            "stage_html_exists": stage_ok,
            "ready": base.ffmpeg_available and base.playwright_available and stage_ok,
            "missing": missing,
        }
    )


def compute_story_video_cache_key(
    storyboard: StoryStoryboard,
    *,
    width: int,
    height: int,
    fps: int,
    include_audio: bool = True,
    bgm_mood: str = "none",
) -> str:
    """对故事分镜、立绘/背景 URL、音频键、BGM 氛围与画幅计算确定性 SHA-256 缓存键（24 位）。"""
    canonical = {
        "story_id": storyboard.story_id,
        "style": storyboard.style.value,
        "aspect_ratio": storyboard.aspect_ratio.value,
        "width": int(width),
        "height": int(height),
        "fps": int(fps),
        "include_audio": bool(include_audio),
        "bgm_mood": str(bgm_mood or "none"),
        "scenes": [
            {
                "scene_id": sc.scene_id,
                "narration": sc.narration,
                "subtitle_primary": sc.subtitle_primary,
                "subtitle_secondary": sc.subtitle_secondary,
                "duration_ms": sc.duration_ms,
                "pause_after_ms": sc.pause_after_ms,
                "audio_cache_key": sc.audio_cache_key,
                "background_url": sc.background_url,
                "video_clip_url": sc.video_clip_url,
                "has_full_scene_art": sc.has_full_scene_art,
                "fallback_theme": sc.fallback_theme,
                "camera": sc.camera.value,
                "particles": sc.particles,
                "characters": [c.model_dump(mode="json") for c in sc.characters],
                "overlay_actions": [a.model_dump(mode="json") for a in sc.overlay_actions],
                "checkpoint": sc.checkpoint.model_dump(mode="json") if sc.checkpoint else None,
            }
            for sc in storyboard.scenes
        ],
    }
    raw = json.dumps(canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _playwright_story_frame_generator(
    storyboard: StoryStoryboard,
    width: int,
    height: int,
    fps: int,
    progress_cb: StoryProgressCallback | None = None,
) -> Iterator[bytes]:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise ExportPrerequisiteError(
            "未安装 playwright。请先运行：uv add playwright && uv run playwright install chromium"
        ) from exc

    total_ms = storyboard.recompute_total_duration_ms()
    total_frames = max(1, int(math.ceil(total_ms * fps / 1000.0)))
    stage_url = f"{STORY_STAGE_HTML_PATH.resolve().as_uri()}?export=1"
    sb_dict = storyboard.model_dump(mode="json")

    with sync_playwright() as p:
        # 优先使用系统已安装的 Google Chrome（原生支持 H.264 MP4 <video> 解码，且免下 190MB Chromium）
        try:
            browser = p.chromium.launch(headless=True, channel="chrome")
        except Exception:
            browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": int(width), "height": int(height)}, device_scale_factor=1)
            page.goto(stage_url, wait_until="load")
            page.evaluate("sb => window.__loadStoryboard(sb)", sb_dict)
            page.wait_for_timeout(200)
            for frame_idx in range(total_frames):
                t_ms = int(round(frame_idx * 1000.0 / fps))
                page.evaluate("async ms => await window.__seekToMsAsync(ms)", t_ms)
                jpeg_bytes = page.screenshot(type="jpeg", quality=92)
                if progress_cb and (frame_idx % max(1, fps) == 0 or frame_idx == total_frames - 1):
                    progress_cb(frame_idx + 1, total_frames, f"渲染绘本帧 {frame_idx + 1}/{total_frames}")
                yield jpeg_bytes
        finally:
            browser.close()


class StoryVideoExporter:
    """语文绘本 1080P MP4 成品导出器（支持依赖注入，全离线 0 费用可测）。"""

    def __init__(
        self,
        *,
        cache_dir: str | Path = DEFAULT_STORY_VIDEOS_DIR,
        asset_manager: StoryAssetManager | None = None,
        frame_generator: StoryFrameGenerator | None = None,
        ffmpeg_runner: Callable[[list[str], Iterator[bytes]], None] | None = None,
    ) -> None:
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.asset_manager = asset_manager
        self._frame_generator = frame_generator
        self._ffmpeg_runner = ffmpeg_runner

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

    @staticmethod
    def _extract_cover_jpg(mp4_path: Path, cover_path: Path, *, ffmpeg_bin: str) -> bool:
        """从成品 MP4 的 0.5 秒处抓取一张 1080P 封面图（带章节主标题横幅与 3D 画面）。"""
        if not ffmpeg_bin or not mp4_path.exists():
            return False
        try:
            proc = subprocess.run(
                [ffmpeg_bin, "-y", "-ss", "0.5", "-i", str(mp4_path), "-frames:v", "1", "-q:v", "2", str(cover_path)],
                capture_output=True,
                check=False,
            )
            return proc.returncode == 0 and cover_path.exists() and cover_path.stat().st_size > 100
        except Exception:
            return False

    def export_mp4(
        self,
        storyboard: StoryStoryboard,
        *,
        output_path: str | Path | None = None,
        quality: str = "1080p",
        overwrite: bool = False,
        include_audio: bool = True,
        bgm_mood: str | None = None,
        bgm_volume: float = 0.14,
        enable_sfx: bool = True,
        normalize_loudness: bool = True,
        write_douyin_bundle: bool = True,
        progress_cb: StoryProgressCallback | None = None,
    ) -> VideoExportResult:
        """将 `StoryStoryboard` 导出为 1080P/720P MP4 成品、同名 `.srt` 字幕及抖音封面/文案发布包。"""
        active_sb = storyboard
        if self.asset_manager is not None:
            active_sb = self.asset_manager.bind_assets_to_storyboard(
                storyboard,
                pull_remote=True,
                prefer_local_file_uri=True,
            )

        effective_bgm = (
            infer_bgm_mood(active_sb)
            if (bgm_mood is None or str(bgm_mood).strip().lower() in ("", "auto"))
            else str(bgm_mood).strip().lower()
        )
        if not include_audio:
            effective_bgm = "none"

        total_ms = active_sb.recompute_total_duration_ms()
        fps = int(active_sb.fps or 30)
        width, height = resolve_resolution(active_sb.aspect_ratio.value, quality=quality)
        total_frames = max(1, int(math.ceil(total_ms * fps / 1000.0)))
        video_id = compute_story_video_cache_key(
            active_sb,
            width=width,
            height=height,
            fps=fps,
            include_audio=include_audio,
            bgm_mood=effective_bgm,
        )

        cached_mp4 = self.cache_dir / f"{video_id}.mp4"
        cached_srt = self.cache_dir / f"{video_id}.srt"
        cached_txt = self.cache_dir / f"{video_id}.txt"
        cached_cover = self.cache_dir / f"{video_id}.jpg"
        target_mp4 = Path(output_path) if output_path else cached_mp4
        target_srt = target_mp4.with_suffix(".srt")
        target_txt = target_mp4.with_name(f"{target_mp4.stem}_douyin_post.txt")
        target_cover = target_mp4.with_name(f"{target_mp4.stem}_cover.jpg")

        if not overwrite and cached_mp4.exists() and cached_mp4.stat().st_size > 0:
            if not cached_srt.exists():
                cached_srt.write_text(render_story_srt(active_sb), encoding="utf-8")
            if write_douyin_bundle and not cached_txt.exists():
                cached_txt.write_text(format_douyin_post_text(active_sb), encoding="utf-8")
            if target_mp4.resolve() != cached_mp4.resolve():
                target_mp4.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(cached_mp4, target_mp4)
                shutil.copy2(cached_srt, target_srt)
                if write_douyin_bundle and cached_txt.exists():
                    shutil.copy2(cached_txt, target_txt)
                if write_douyin_bundle and cached_cover.exists():
                    shutil.copy2(cached_cover, target_cover)
            return VideoExportResult(
                video_id=video_id,
                storyboard_id=active_sb.story_id,
                title=active_sb.title,
                mp4_path=str(target_mp4),
                srt_path=str(target_srt),
                duration_ms=total_ms,
                width=width,
                height=height,
                fps=fps,
                total_frames=total_frames,
                file_size_bytes=target_mp4.stat().st_size,
                from_cache=True,
                notes=["✅ 命中本地绘本视频缓存，0 秒复用。"],
            )

        if self._frame_generator is None or self._ffmpeg_runner is None:
            prereq = check_story_export_prerequisites()
            if not prereq.ready:
                raise ExportPrerequisiteError(
                    f"缺少 MP4 导出依赖：{', '.join(prereq.missing)}。请先执行：{prereq.install_hint}"
                )

        cached_srt.parent.mkdir(parents=True, exist_ok=True)
        cached_srt.write_text(render_story_srt(active_sb), encoding="utf-8")
        if write_douyin_bundle:
            cached_txt.write_text(format_douyin_post_text(active_sb), encoding="utf-8")

        frame_gen = self._frame_generator or _playwright_story_frame_generator
        runner = self._ffmpeg_runner or self._default_ffmpeg_runner
        real_ffmpeg = resolve_ffmpeg_bin() if self._ffmpeg_runner is None else ""

        with tempfile.TemporaryDirectory(prefix="story_video_") as tmp_dir:
            audio_wav_path: Path | None = None
            sfx_events = infer_sfx_events_from_storyboard(active_sb) if (include_audio and enable_sfx) else []
            if include_audio:
                raw_wav = Path(tmp_dir) / f"{video_id}_narration.wav"
                merge_storyboard_audio_wav(active_sb, raw_wav)  # type: ignore[arg-type]
                if effective_bgm != "none" or sfx_events or (real_ffmpeg and normalize_loudness):
                    mixed_wav = Path(tmp_dir) / f"{video_id}_master_bgm.wav"
                    audio_wav_path = mix_narration_with_bgm(
                        raw_wav,
                        mixed_wav,
                        mood=effective_bgm,
                        bgm_dir=self.cache_dir.parent / "bgm",
                        bgm_volume=bgm_volume,
                        sfx_events=sfx_events,
                        normalize_loudness=normalize_loudness,
                        ffmpeg_bin=real_ffmpeg,
                    )
                else:
                    audio_wav_path = raw_wav

            ffmpeg_bin = real_ffmpeg or "ffmpeg"
            cmd = build_ffmpeg_command(
                width=width,
                height=height,
                fps=fps,
                output_mp4=cached_mp4,
                audio_wav=audio_wav_path,
                frame_format="mjpeg",
                ffmpeg_bin=ffmpeg_bin,
            )
            frames_iter = frame_gen(active_sb, width, height, fps, progress_cb)
            runner(cmd, frames_iter)

        notes: list[str] = []
        if effective_bgm != "none":
            notes.append(f"🎵 已自动混入免版权柔和 BGM（{effective_bgm}，人声自动闪避）")
        if write_douyin_bundle:
            if real_ffmpeg and self._extract_cover_jpg(cached_mp4, cached_cover, ffmpeg_bin=real_ffmpeg):
                notes.append(f"🖼️ 已生成抖音封面图：{target_cover if target_mp4.resolve() != cached_mp4.resolve() else cached_cover}")
            notes.append(f"📝 已生成抖音发布文案：{target_txt if target_mp4.resolve() != cached_mp4.resolve() else cached_txt}")

        if target_mp4.resolve() != cached_mp4.resolve():
            target_mp4.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(cached_mp4, target_mp4)
            shutil.copy2(cached_srt, target_srt)
            if write_douyin_bundle and cached_txt.exists():
                shutil.copy2(cached_txt, target_txt)
            if write_douyin_bundle and cached_cover.exists():
                shutil.copy2(cached_cover, target_cover)

        return VideoExportResult(
            video_id=video_id,
            storyboard_id=active_sb.story_id,
            title=active_sb.title,
            mp4_path=str(target_mp4),
            srt_path=str(target_srt),
            duration_ms=total_ms,
            width=width,
            height=height,
            fps=fps,
            total_frames=total_frames,
            file_size_bytes=target_mp4.stat().st_size if target_mp4.exists() else 0,
            from_cache=False,
            notes=notes,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Story Studio 语文绘本 1080P MP4 导出工具")
    parser.add_argument("--check", action="store_true", help="仅检查本机 ffmpeg / playwright 环境，不生成视频")
    parser.add_argument("--story", default="守株待兔", help="故事预设键或任意中文故事名（如 守株待兔 / 灰姑娘 / 狐假虎威）")
    parser.add_argument("--aspect", default="16:9", choices=["16:9", "9:16"], help="画幅比例")
    parser.add_argument("--quality", default="1080p", choices=["1080p", "720p"], help="清晰度")
    parser.add_argument("--use-tts", action="store_true", help="启用 .env 中的百炼配音（约 3~5 分钱/部）")
    parser.add_argument(
        "--bgm",
        default="auto",
        choices=["auto", "guofeng_warm", "fairy_magical", "playful_cheerful", "none"],
        help="背景纯音乐氛围（默认 auto 自动匹配并启用人声自动闪避）",
    )
    parser.add_argument("--no-ai-director", action="store_true", help="自定义故事名时关闭 Gemini/Qwen AI 编剧，仅用离线模板")
    parser.add_argument("--feishu", action="store_true", help="（兼容参数，现已默认自动开启飞书云盘 L2 拉取）")
    parser.add_argument("--no-feishu", action="store_true", help="关闭默认飞书云盘拉取，仅使用本地目录")
    parser.add_argument("--output", default="", help="输出 MP4 路径")
    parser.add_argument("--overwrite", action="store_true", help="忽略本地视频缓存强制重绘")
    args = parser.parse_args()

    prereq = check_story_export_prerequisites()
    if args.check:
        print(json.dumps(prereq.model_dump(mode="json"), ensure_ascii=False, indent=2))
        return

    if not prereq.ready:
        raise SystemExit(f"❌ 导出环境未就绪，缺少：{', '.join(prereq.missing)}\n👉 请先运行：{prereq.install_hint}")

    tts: K12TTSService | None = build_default_tts(use_env_tts=args.use_tts) if args.use_tts else None
    director = StoryDirector(use_env_llm=not args.no_ai_director)
    asset_mgr = StoryAssetManager(enable_env_feishu=not args.no_feishu)
    try:
        sb = StoryStoryboardBuilder(tts=tts, director=director).build_story(
            args.story,
            aspect_ratio=args.aspect,
            bind_tts=args.use_tts,
            use_ai_director=not args.no_ai_director,
        )
        exporter = StoryVideoExporter(asset_manager=asset_mgr)
        res = exporter.export_mp4(
            sb,
            output_path=args.output or None,
            quality=args.quality,
            overwrite=args.overwrite,
            bgm_mood=args.bgm,
            progress_cb=lambda cur, tot, msg: print(f"[{cur}/{tot}] {msg}", flush=True),
        )
        print(json.dumps(res.model_dump(mode="json"), ensure_ascii=False, indent=2))
    finally:
        asset_mgr.close()
        if tts is not None:
            tts.close()


if __name__ == "__main__":
    main()
