"""`story_studio.video_providers` — 三引擎动画自动生成队列（A2）。

核心架构（可插拔 `BaseVideoClipProvider` + 防浪费缓存保护 + 单幕重绘重试）：
1. **引擎 A（3D 电影级主力 · 耗 Google AI Pro 积分）：`ChromeFlowClipProvider`**
   - 通过本机 Chrome 远程调试端口（CDP `http://127.0.0.1:9222`）直连你已登录的 Google Flow；
   - **彻底绕开 MCP 文件沙盒限制**，用 Playwright `set_input_files()` 自动上传主角定妆照参考图 → 自动选画幅
     （`9:16` / `16:9`）与模型（`Omni 1.2 Flash` / `Veo 3.1 Lite`）→ 逐幕提交 → 自动提取视频直链下载入库；
2. **引擎 B（0 视频积分无限日更 · 借鉴 `lemo-animi`）：`StopMotionSpriteProvider`**
   - 不耗任何视频模型积分！调用 `BaseStoryImageProvider` 结合主角参考图生成 `2×2`（4 帧连贯动作）分格图，
     用 Pillow 精确切片并经 FFmpeg 合成 6fps 手作粘土/剪纸/3D 定格动画 MP4；
3. **引擎 C（可选商业批量起量）：`BailianWanVideoProvider`**
   - 阿里云百炼 Wan 图生/文生视频异步 HTTP API（默认关闭，显式 `--provider wan` 才调用）；
4. **队列编排器 `generate_story_clips()`**：
   - L1/L2 已有缓存自动跳过（防浪费积分）、支持 `regenerate_scenes` + `review_notes` 单幕热修、单幕失败自动重试、
     生成完自动通过 `StoryAssetManager.import_video_clip()` 入库本地与飞书云盘。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
import argparse
import base64
from collections.abc import Callable
from concurrent.futures import Future
import io
import json
import os
from pathlib import Path
import queue
import re
import subprocess
import tempfile
import threading
import time
from typing import Any

from dotenv import load_dotenv
from PIL import Image, ImageOps
from pydantic import BaseModel, Field

from ..k12_tutor.tts import resolve_dashscope_api_key
from ..k12_tutor.video.exporter import resolve_ffmpeg_bin, resolve_resolution
from .assets import (
    DEFAULT_STORY_ASSETS_DIR,
    BaseStoryImageProvider,
    MockImageProvider,
    StoryAssetManager,
)
from .image_providers import build_default_image_provider
from .schemas import StoryAspectRatio, StoryScene, StoryStoryboard
from .styles import StyleRecipe, apply_recipe_to_flow_prompt, get_style_recipe

DEFAULT_CHROME_CDP_URL = "chrome"
DEFAULT_DEDICATED_CDP_URL = "http://127.0.0.1:9223"
DEFAULT_FLOW_HOME_URL = "https://flow.google.com/"
DEFAULT_FLOW_MODEL = "Omni 1.2 Flash"
DEFAULT_WAN_I2V_MODEL = "wan2.6-i2v"
DEFAULT_WAN_T2V_MODEL = "wan2.6-t2v"

ClipProgressCallback = Callable[[int, int, str, str], None]


class ClipGenerationResult(BaseModel):
    """单幕动画片段的生成结果。"""

    scene_id: str
    seq_no: int
    clip_asset_key: str
    local_path: str = ""
    status: str = Field(description="cached | generated | failed | skipped")
    provider: str = ""
    attempts: int = 0
    credits_used: int = 0
    prompt_used: str = ""
    error: str = ""


class StoryClipsBatchReport(BaseModel):
    """整部故事全部幕动画片段的批量生成汇总报告。"""

    story_id: str
    provider: str
    style_recipe: str
    aspect_ratio: str
    items: list[ClipGenerationResult] = Field(default_factory=list)
    generated_count: int = 0
    cached_count: int = 0
    failed_count: int = 0
    estimated_credits_used: int = 0
    remaining_credits_hint: str = ""


def build_chrome_cdp_launch_command(
    *,
    port: int = 9223,
    profile_dir: str | Path = "~/Library/Application Support/StoryStudioChrome",
) -> str:
    """生成 macOS 一键启动带 CDP 调试端口的 Google Chrome 命令（用于无沙盒自动驱动 Flow 与抖音助手）。"""
    return (
        f'/Applications/Google\\ Chrome.app/Contents/MacOS/Google\\ Chrome '
        f'--remote-debugging-port={int(port)} '
        f'--user-data-dir="{profile_dir}"'
    )


def launch_story_studio_chrome(
    *,
    port: int = 9223,
    profile_dir: str | Path = "~/Library/Application Support/StoryStudioChrome",
    open_urls: tuple[str, ...] = (
        "https://flow.google.com/",
        "https://creator.douyin.com/creator-micro/content/upload",
    ),
) -> dict[str, Any]:
    """一键在后台拉起带独立调试端口（默认 9223）的 Chrome 并自动打开 Flow 与抖音创作者中心，免手敲终端命令。"""
    cdp_url = f"http://127.0.0.1:{int(port)}"
    status = check_chrome_cdp_ready(cdp_url, timeout_sec=1.0)
    if status.get("ready"):
        return {"ok": True, "already_running": True, **status}

    chrome_bin = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    if not chrome_bin.exists():
        return {
            "ok": False,
            "error": "未在 /Applications 找到 Google Chrome.app",
            "launch_hint": build_chrome_cdp_launch_command(port=port, profile_dir=profile_dir),
        }

    resolved_profile = Path(os.path.expanduser(str(profile_dir)))
    resolved_profile.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(chrome_bin),
        f"--remote-debugging-port={int(port)}",
        f"--user-data-dir={resolved_profile}",
        "--no-first-run",
        "--new-window",
        *list(open_urls),
    ]
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    for _ in range(12):
        time.sleep(0.5)
        st = check_chrome_cdp_ready(cdp_url, timeout_sec=0.8)
        if st.get("ready"):
            return {"ok": True, "already_running": False, **st}
    return {
        "ok": True,
        "already_running": False,
        "ready": False,
        "cdp_url": cdp_url,
        "message": "已拉起专用 Chrome 窗口，请稍等 2 秒刷新状态并登录 Google Flow / 抖音创作者中心。",
    }


class SharedChromeSession:
    """单例长连接 Chrome CDP 工作线程（确保整个服务生命周期只弹一次「允许远程调试」，后续 6 幕/多部故事/抖音填表 0 弹窗复用）。

    Playwright Sync API 要求同一 Browser 实例只能在创建它的专属线程上调用，
    因此本类维护单个后台守护线程接收任务并复用同一条 CDP WebSocket 连接。
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._queue: queue.Queue[tuple[str, Callable[[Any], Any], float, Future[Any]] | None] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._pw_ctx: Any = None
        self._pw: Any = None
        self._browser: Any = None
        self._connected_url: str = ""

    def _ensure_worker(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._thread = threading.Thread(
                target=self._worker_loop,
                daemon=True,
                name="story_studio_chrome_cdp",
            )
            self._thread.start()

    def _reset_browser(self) -> None:
        self._browser = None
        self._connected_url = ""

    def _get_or_connect_browser(self, cdp_url: str, timeout_sec: float) -> Any:
        if self._browser is not None and self._connected_url == cdp_url:
            try:
                if self._browser.is_connected():
                    return self._browser
            except Exception:
                pass
            self._reset_browser()

        if self._pw is None:
            from playwright.sync_api import sync_playwright

            self._pw_ctx = sync_playwright()
            self._pw = self._pw_ctx.__enter__()

        browser = self._pw.chromium.connect_over_cdp(cdp_url, timeout=max(10000, int(timeout_sec * 1000)))
        self._browser = browser
        self._connected_url = cdp_url
        return browser

    def _worker_loop(self) -> None:
        while True:
            item = self._queue.get()
            if item is None:
                break
            cdp_url, fn, timeout_sec, fut = item
            try:
                browser = self._get_or_connect_browser(cdp_url, timeout_sec)
                res = fn(browser)
                fut.set_result(res)
            except Exception as exc:
                # 仅在连接本身断开时重置缓存；普通 DOM 超时保留长连接避免重弹授权框
                err_low = str(exc).lower()
                if any(k in err_low for k in ("closed", "disconnected", "target page", "connect_over_cdp", "eof")):
                    self._reset_browser()
                fut.set_exception(exc)

    def run(self, cdp_url: str, fn: Callable[[Any], Any], *, timeout_sec: float = 30.0) -> Any:
        """在专属工作线程上复用长连接执行 `fn(browser)` 并返回结果。"""
        self._ensure_worker()
        fut: Future[Any] = Future()
        self._queue.put((cdp_url, fn, timeout_sec, fut))
        return fut.result()

    @property
    def is_connected(self) -> bool:
        try:
            return self._browser is not None and bool(self._browser.is_connected())
        except Exception:
            return False


_SHARED_CHROME_SESSION = SharedChromeSession()


def get_shared_chrome_session() -> SharedChromeSession:
    """获取进程级共享 Chrome CDP 长连接管理器（一次授权，全程复用不重复弹窗）。"""
    return _SHARED_CHROME_SESSION


def _default_chrome_active_port_file() -> Path:
    """返回 macOS 官方 Google Chrome 远程调试端口文件路径（chrome://inspect/#remote-debugging）。"""
    return Path.home() / "Library" / "Application Support" / "Google" / "Chrome" / "DevToolsActivePort"


def check_chrome_cdp_ready(
    cdp_url: str = DEFAULT_CHROME_CDP_URL,
    *,
    probe_tabs: bool = False,
    timeout_sec: float = 2.0,
) -> dict[str, Any]:
    """检测本机 Chrome 远程调试连接状态（优先支持直连用户日常已登录的 Chrome `"chrome"` 通道）。

    - `probe_tabs=False`：轻量无打扰探测，不弹 Chrome 授权框；
    - `probe_tabs=True`：实际通过 Playwright 官方 `connect_over_cdp("chrome")` 连接并读取已打开的 Flow / 抖音标签页状态。
    """
    import httpx

    clean = (cdp_url or DEFAULT_CHROME_CDP_URL).strip()
    if clean.lower() == "chrome":
        port_file = _default_chrome_active_port_file()
        detected = port_file.exists()
        if not detected:
            return {
                "ready": False,
                "mode": "user_chrome",
                "chrome_detected": False,
                "cdp_url": "chrome",
                "flow_ready": False,
                "douyin_ready": False,
                "error": "当前 Chrome 未开启远程调试。请在地址栏打开 chrome://inspect/#remote-debugging 并勾选 Allow remote debugging。",
                "launch_hint": build_chrome_cdp_launch_command(port=9223),
            }
        if not probe_tabs and not get_shared_chrome_session().is_connected:
            return {
                "ready": True,
                "mode": "user_chrome",
                "chrome_detected": True,
                "verified_tabs": False,
                "cdp_url": "chrome",
                "flow_ready": False,
                "douyin_ready": False,
                "message": "已检测到你当前登录的 Chrome！点击「🔗 检测我的 Chrome」授权一次即可显示 Flow 与抖音连接状态。",
            }

        try:
            def _inspect_tabs(browser: Any) -> dict[str, Any]:
                urls = [pg.url or "" for ctx in browser.contexts for pg in ctx.pages]
                flow_url = next((u for u in urls if "flow.google.com" in u), "")
                douyin_url = next((u for u in urls if "creator.douyin.com" in u or "douyin.com" in u), "")
                return {
                    "ready": True,
                    "mode": "user_chrome",
                    "chrome_detected": True,
                    "verified_tabs": True,
                    "cdp_url": "chrome",
                    "open_tabs": len(urls),
                    "flow_ready": bool(flow_url),
                    "flow_url": flow_url,
                    "douyin_ready": bool(douyin_url),
                    "douyin_url": douyin_url,
                }

            return get_shared_chrome_session().run("chrome", _inspect_tabs, timeout_sec=max(15.0, timeout_sec))
        except Exception as exc:
            return {
                "ready": False,
                "mode": "user_chrome",
                "chrome_detected": True,
                "verified_tabs": False,
                "cdp_url": "chrome",
                "flow_ready": False,
                "douyin_ready": False,
                "error": f"连接你当前 Chrome 超时或未点允许：{str(exc)[:200]}",
            }

    base = clean.rstrip("/")
    try:
        with httpx.Client(trust_env=False, timeout=timeout_sec) as client:
            r = client.get(f"{base}/json/version")
            if r.status_code == 200:
                data = r.json()
                pages_r = client.get(f"{base}/json/list")
                pages = pages_r.json() if pages_r.status_code == 200 else []
                urls = [str(pg.get("url") or "") for pg in pages if isinstance(pg, dict)]
                flow_url = next((u for u in urls if "flow.google.com" in u), "")
                douyin_url = next((u for u in urls if "creator.douyin.com" in u or "douyin.com" in u), "")
                return {
                    "ready": True,
                    "mode": "dedicated_cdp",
                    "chrome_detected": True,
                    "verified_tabs": True,
                    "cdp_url": base,
                    "browser": data.get("Browser", ""),
                    "open_tabs": len(urls),
                    "flow_ready": bool(flow_url),
                    "flow_url": flow_url,
                    "douyin_ready": bool(douyin_url),
                    "douyin_url": douyin_url,
                    "launch_hint": "",
                }
            err = f"HTTP {r.status_code}"
    except Exception as exc:
        err = str(exc)

    port = 9223
    m = re.search(r":(\d+)", base)
    if m:
        port = int(m.group(1))
    return {
        "ready": False,
        "mode": "dedicated_cdp",
        "chrome_detected": False,
        "verified_tabs": False,
        "cdp_url": base,
        "flow_ready": False,
        "douyin_ready": False,
        "error": err,
        "launch_hint": build_chrome_cdp_launch_command(port=port),
    }


def _compose_scene_prompt(
    scene: StoryScene,
    recipe: StyleRecipe,
    *,
    aspect_ratio: StoryAspectRatio,
    review_note: str = "",
) -> str:
    base = scene.flow_prompt.strip() or (
        f"Expressive cinematic animation for scene {scene.seq_no} ({scene.title}): {scene.narration}"
    )
    if review_note.strip():
        base = f"{base} Director revision note: {review_note.strip()}."
    return apply_recipe_to_flow_prompt(base, recipe, aspect_ratio=aspect_ratio)


# =============================================================================
# 1. 动画视频片段生成抽象基类与离线 Mock 引擎
# =============================================================================
class BaseVideoClipProvider(ABC):
    """单幕动画视频片段生成提供方抽象基类。"""

    provider_name: str = "base"
    credits_per_clip: int = 0

    def query_remaining_credits(self) -> str:
        """可选：返回当前引擎剩余积分提示（默认空字符串）。"""
        return ""

    @abstractmethod
    def generate_clip(
        self,
        scene: StoryScene,
        *,
        output_path: Path,
        aspect_ratio: StoryAspectRatio = StoryAspectRatio.PORTRAIT_9_16,
        style_recipe: StyleRecipe | str | None = None,
        reference_images: list[Path] | None = None,
        review_note: str = "",
    ) -> tuple[Path, str]:
        """生成单幕动画 MP4 到 `output_path`，返回 `(output_path, prompt_used)`。"""


class MockVideoClipProvider(BaseVideoClipProvider):
    """0 费用离线单测与演练用动画片段生成器（支持模拟单幕临时失败以验证自动重试）。"""

    provider_name = "mock_clip"
    credits_per_clip = 0

    def __init__(
        self,
        *,
        fail_times_by_seq: dict[int, int] | None = None,
        remaining_credits_hint: str = "978 (mock)",
    ) -> None:
        self.fail_times_by_seq: dict[int, int] = dict(fail_times_by_seq or {})
        self._remaining_hint = remaining_credits_hint
        self.calls: list[dict[str, Any]] = []

    def query_remaining_credits(self) -> str:
        return self._remaining_hint

    def generate_clip(
        self,
        scene: StoryScene,
        *,
        output_path: Path,
        aspect_ratio: StoryAspectRatio = StoryAspectRatio.PORTRAIT_9_16,
        style_recipe: StyleRecipe | str | None = None,
        reference_images: list[Path] | None = None,
        review_note: str = "",
    ) -> tuple[Path, str]:
        recipe = style_recipe if isinstance(style_recipe, StyleRecipe) else get_style_recipe(style_recipe)
        prompt = _compose_scene_prompt(scene, recipe, aspect_ratio=aspect_ratio, review_note=review_note)
        self.calls.append(
            {
                "scene_id": scene.scene_id,
                "seq_no": scene.seq_no,
                "aspect_ratio": aspect_ratio.value,
                "recipe": recipe.recipe_id,
                "ref_count": len(reference_images or []),
                "review_note": review_note,
                "prompt": prompt,
            }
        )
        rem_fails = self.fail_times_by_seq.get(scene.seq_no, 0)
        if rem_fails > 0:
            self.fail_times_by_seq[scene.seq_no] = rem_fails - 1
            raise RuntimeError(f"Mock transient generation error on scene {scene.seq_no}")

        output_path.parent.mkdir(parents=True, exist_ok=True)
        tag = f"MOCK_CLIP_{scene.scene_id}_{aspect_ratio.value}".encode("utf-8")
        output_path.write_bytes(b"\x00\x00\x00\x18ftypmp42" + tag)
        return output_path, prompt


# =============================================================================
# 2. 引擎 B（0 视频积分无限日更）：2×2 动作格定格动画切片引擎（借鉴 lemo-animi）
# =============================================================================
def slice_sprite_sheet_2x2(
    sheet_image_or_bytes: Image.Image | bytes,
    *,
    trim_border_ratio: float = 0.025,
) -> list[Image.Image]:
    """将一张 2×2 四格动作图按「左上→右上→左下→右下」顺序精确裁切为 4 帧并去除分割细边。"""
    if isinstance(sheet_image_or_bytes, (bytes, bytearray)):
        with Image.open(io.BytesIO(sheet_image_or_bytes)) as raw:
            sheet = ImageOps.exif_transpose(raw).convert("RGB")
    else:
        sheet = ImageOps.exif_transpose(sheet_image_or_bytes).convert("RGB")

    w, h = sheet.size
    half_w, half_h = max(1, w // 2), max(1, h // 2)
    dx = int(round(half_w * max(0.0, min(0.12, trim_border_ratio))))
    dy = int(round(half_h * max(0.0, min(0.12, trim_border_ratio))))

    boxes = [
        (dx, dy, max(dx + 1, half_w - dx), max(dy + 1, half_h - dy)),
        (half_w + dx, dy, max(half_w + dx + 1, w - dx), max(dy + 1, half_h - dy)),
        (dx, half_h + dy, max(dx + 1, half_w - dx), max(half_h + dy + 1, h - dy)),
        (half_w + dx, half_h + dy, max(half_w + dx + 1, w - dx), max(half_h + dy + 1, h - dy)),
    ]
    return [sheet.crop(b) for b in boxes]


def encode_stopmotion_frames_to_mp4(
    frames: list[Image.Image],
    output_path: Path,
    *,
    width: int = 720,
    height: int = 1280,
    duration_sec: float = 4.0,
    hold_fps: int = 4,
    output_fps: int = 24,
    subtle_ken_burns: bool = True,
    ffmpeg_bin: str = "",
) -> Path:
    """将 4 帧手作定格画面循环并叠加微缓镜头推进，用 FFmpeg 编码为可直接播放的 H.264 MP4。"""
    if not frames:
        raise ValueError("frames 不能为空")
    ff = ffmpeg_bin or resolve_ffmpeg_bin()
    if not ff:
        raise RuntimeError("未找到 ffmpeg，无法编码定格动画 MP4（请确认已安装 imageio-ffmpeg）。")

    # 预先将 4 帧按目标画幅等比填满裁切（高质 LANCZOS），并预留 6% 边供轻微 Ken Burns 镜头推进
    overscan = 1.06 if subtle_ken_burns else 1.0
    ow = max(width, int(round(width * overscan)))
    oh = max(height, int(round(height * overscan)))
    fitted = [ImageOps.fit(f.convert("RGB"), (ow, oh), method=Image.Resampling.LANCZOS) for f in frames]

    total_frames = max(output_fps, int(round(duration_sec * output_fps)))
    frames_per_pose = max(1, int(round(output_fps / max(1, hold_fps))))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ff,
        "-y",
        "-f",
        "image2pipe",
        "-vcodec",
        "mjpeg",
        "-framerate",
        str(output_fps),
        "-i",
        "-",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        "-an",
        str(output_path),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for idx in range(total_frames):
            # 乒乓往返（0,1,2,3,2,1...）让短循环动作更自然不跳帧
            cycle_len = max(1, (len(fitted) * 2 - 2) if len(fitted) > 2 else len(fitted))
            pose_step = (idx // frames_per_pose) % cycle_len
            pose_idx = pose_step if pose_step < len(fitted) else (cycle_len - pose_step)
            base_im = fitted[pose_idx]

            if subtle_ken_burns and (ow > width or oh > height):
                p = idx / max(1, total_frames - 1)
                crop_w = int(round(ow - (ow - width) * p))
                crop_h = int(round(oh - (oh - height) * p))
                left = max(0, (ow - crop_w) // 2)
                top = max(0, (oh - crop_h) // 2)
                frame_im = base_im.crop((left, top, left + crop_w, top + crop_h)).resize(
                    (width, height), Image.Resampling.BILINEAR
                )
            else:
                frame_im = base_im if base_im.size == (width, height) else base_im.resize((width, height))

            buf = io.BytesIO()
            frame_im.save(buf, format="JPEG", quality=90)
            proc.stdin.write(buf.getvalue())
        proc.stdin.close()
    except BrokenPipeError:
        pass
    _, err = proc.communicate()
    if proc.returncode != 0 or not output_path.exists():
        raise RuntimeError(f"定格动画 MP4 编码失败：{err.decode('utf-8', errors='ignore').strip()[:300]}")
    return output_path


class StopMotionSpriteProvider(BaseVideoClipProvider):
    """0 视频积分定格动画切片引擎（借鉴 `lemo-animi`：生成 2×2 动作格 → Python 切片 → 合成 MP4）。"""

    provider_name = "stopmotion_sprite"
    credits_per_clip = 0

    def __init__(
        self,
        *,
        image_provider: BaseStoryImageProvider | None = None,
        duration_sec: float = 4.0,
        hold_fps: int = 4,
        quality: str = "720p",
    ) -> None:
        self.image_provider = image_provider or build_default_image_provider(allow_mock_fallback=True) or MockImageProvider()
        self.duration_sec = float(duration_sec)
        self.hold_fps = int(hold_fps)
        self.quality = quality

    def generate_clip(
        self,
        scene: StoryScene,
        *,
        output_path: Path,
        aspect_ratio: StoryAspectRatio = StoryAspectRatio.PORTRAIT_9_16,
        style_recipe: StyleRecipe | str | None = None,
        reference_images: list[Path] | None = None,
        review_note: str = "",
    ) -> tuple[Path, str]:
        recipe = style_recipe if isinstance(style_recipe, StyleRecipe) else get_style_recipe(style_recipe)
        base_prompt = _compose_scene_prompt(scene, recipe, aspect_ratio=aspect_ratio, review_note=review_note)
        grid_prompt = f"{recipe.stopmotion_grid_hint_en}. Scene action: {base_prompt}"

        ref_path = reference_images[0] if reference_images else None
        width, height = resolve_resolution(aspect_ratio.value, quality=self.quality)
        # 2x2 网格图使用方图或高分辨率，切片后仍保持清晰
        sheet_size = "1024*1024"
        sheet_bytes = self.image_provider.generate_image(
            grid_prompt,
            kind="background",
            size=sheet_size,
            reference_image_path=ref_path,
        )
        frames = slice_sprite_sheet_2x2(sheet_bytes)
        mp4 = encode_stopmotion_frames_to_mp4(
            frames,
            output_path,
            width=width,
            height=height,
            duration_sec=self.duration_sec,
            hold_fps=self.hold_fps,
        )
        return mp4, grid_prompt


# =============================================================================
# 3. 引擎 A（3D 主力 · 耗 Pro 积分）：本机 Chrome CDP 全自动驱动 Google Flow
# =============================================================================
class ChromeFlowClipProvider(BaseVideoClipProvider):
    """通过本机 Chrome 远程调试端口（CDP 9222）全自动驱动 Google Flow 生成 3D 动画 MP4。

    优势：
    - 直接复用你已登录的 Google AI Pro 账号，**0 额外现金成本**；
    - 本地 Playwright 无 MCP 文件沙盒限制，可直接上传角色定妆照（Ingredients）锁定 6 幕一致性；
    - 完成后自动从 `<video>.currentSrc` 提取签名 CDN 直链下载，不依赖 macOS `~/Downloads` 权限。
    """

    provider_name = "google_flow_cdp"
    credits_per_clip = 12  # Omni 1.2 Flash 默认 12 积分/条（Veo 3.1 Lite 为 10 积分/条）

    def __init__(
        self,
        *,
        cdp_url: str | None = None,
        project_url: str | None = None,
        model_name: str | None = None,
        poll_timeout_sec: float = 180.0,
        poll_interval_sec: float = 4.0,
    ) -> None:
        load_dotenv(override=False)
        self.cdp_url = (cdp_url or os.getenv("FLOW_CHROME_CDP_URL") or DEFAULT_CHROME_CDP_URL).strip()
        self.project_url = (project_url or os.getenv("FLOW_PROJECT_URL") or DEFAULT_FLOW_HOME_URL).strip()
        self.model_name = (model_name or os.getenv("FLOW_MODEL_NAME") or DEFAULT_FLOW_MODEL).strip()
        self.credits_per_clip = 10 if "veo" in self.model_name.lower() else 12
        self.poll_timeout_sec = float(poll_timeout_sec)
        self.poll_interval_sec = float(poll_interval_sec)
        self._last_credits_hint = ""

    def query_remaining_credits(self) -> str:
        return self._last_credits_hint

    def _ensure_cdp_or_raise(self) -> None:
        info = check_chrome_cdp_ready(self.cdp_url, probe_tabs=False)
        if not info.get("ready"):
            if self.cdp_url.lower() == "chrome":
                raise RuntimeError(info.get("error") or "未检测到已开启远程调试的 Chrome。")
            raise RuntimeError(
                f"未检测到本机 Chrome 调试端口（{self.cdp_url}）：{info.get('error', '')}。\n"
                f"👉 请先在终端启动带调试端口的 Chrome 并登录 Google Flow：\n{info.get('launch_hint', '')}"
            )

    @staticmethod
    def _extract_credits_from_page(page: Any) -> str:
        try:
            text = page.evaluate("() => document.body ? document.body.innerText.slice(0, 4000) : ''") or ""
            m = re.search(r"([0-9][0-9,]{0,6})\s*(?:AI\s*)?credits?", text, re.IGNORECASE)
            if m:
                return m.group(1)
        except Exception:
            pass
        return ""

    @staticmethod
    def _normalize_flow_media_key(url: str) -> str:
        """将 Flow 的缩略图 URL 与视频流 URL 归一化为同一媒体主键（忽略 =mm,22,15 / =dv 与 ?authuser）。"""
        raw = (url or "").strip()
        if "flow.google.com/asb/" not in raw:
            return raw
        base_part = raw.split("?", 1)[0]
        return base_part.split("=", 1)[0]

    @staticmethod
    def _build_flow_video_download_urls(url: str) -> list[str]:
        """将 Flow 媒体直链/缩略图直链展开为可下载 MP4 的候选地址（优先原画 =dv，其次流媒体 =mm,22,15）。"""
        raw = (url or "").strip()
        if not raw:
            return []
        if "flow.google.com/asb/" not in raw:
            return [raw]
        base_part, _, query_part = raw.partition("?")
        canonical = base_part.split("=", 1)[0]
        q = f"?{query_part}" if query_part else ""
        candidates = [
            f"{canonical}=dv{q}",
            f"{canonical}=mm,22,15{q}",
            raw,
        ]
        dedup: list[str] = []
        for c in candidates:
            if c not in dedup:
                dedup.append(c)
        return dedup

    @classmethod
    def _collect_video_urls(cls, page: Any, *, top_only: int = 0) -> dict[str, str]:
        """同时采集 Flow 媒体库里新生成的缩略图（img[alt='Generated video thumbnail']）与 <video> 节点。

        Google Flow 画廊采用虚拟滚动，新生成视频永远插在最顶部（前 1~2 位）；
        传 `top_only=2` 可防止画廊滚动时把旧项目（如《曹冲称象》）重新卷入 DOM 误判成新视频！
        """
        try:
            urls = page.evaluate(
                """(topLimit) => {
                    const out = [];
                    const imgs = Array.from(document.querySelectorAll('img[alt="Generated video thumbnail"]'));
                    const picked = topLimit > 0 ? imgs.slice(0, topLimit) : imgs;
                    for (const img of picked) {
                        const u = img.currentSrc || img.src || '';
                        if (u && u.startsWith('http')) out.push(u);
                    }
                    if (topLimit <= 0) {
                        for (const v of document.querySelectorAll('video')) {
                            const u = v.currentSrc || v.src || '';
                            if (u && u.startsWith('http')) out.push(u);
                        }
                    }
                    return out;
                }""",
                int(top_only),
            )
            mapped: dict[str, str] = {}
            for u in urls or []:
                key = cls._normalize_flow_media_key(str(u))
                if key and key not in mapped:
                    mapped[key] = str(u)
            return mapped
        except Exception:
            return {}

    @staticmethod
    def _download_via_flow_ui_menu(page: Any, target_media_key: str) -> bytes:
        """兜底下载：通过 Chrome 自身代理与登录态点击卡片「More options → Download → 720p Original size」。"""
        try:
            page.evaluate("() => document.querySelectorAll('.cdk-overlay-backdrop').forEach(b => b.click())")
            page.wait_for_timeout(150)
            clicked = page.evaluate(
                """(targetKey) => {
                    const imgs = Array.from(document.querySelectorAll('img[alt="Generated video thumbnail"]'));
                    let targetImg = imgs.find(i => (i.src || '').startsWith(targetKey)) || imgs[0];
                    if (!targetImg) return false;
                    let card = targetImg.parentElement;
                    for (let k = 0; k < 6 && card; k++) {
                        const btn = card.querySelector('button[aria-label="More options"]');
                        if (btn) { btn.click(); return true; }
                        card = card.parentElement;
                    }
                    return false;
                }""",
                target_media_key,
            )
            if not clicked:
                return b""
            page.wait_for_timeout(300)
            dl_item = page.locator('[role="menuitem"]:has-text("Download")').first
            dl_item.wait_for(state="visible", timeout=3000)
            dl_item.hover()
            dl_item.click()
            page.wait_for_timeout(350)
            opt_720 = page.locator('[role="menuitem"]:has-text("720p")').first
            opt_720.wait_for(state="visible", timeout=3000)
            with page.expect_download(timeout=60000) as dl_info:
                opt_720.click()
            dl_path = dl_info.value.path()
            if dl_path:
                data = Path(dl_path).read_bytes()
                if len(data) > 4096 and b"ftyp" in data[:64]:
                    return data
        except Exception:
            pass
        finally:
            try:
                page.evaluate("() => document.querySelectorAll('.cdk-overlay-backdrop').forEach(b => b.click())")
            except Exception:
                pass
        return b""

    @staticmethod
    def _auto_approve_flow_confirmation(page: Any) -> bool:
        """自动点击 Google Flow Agent 侧边栏的扣分确认卡片（优先「Always approve in project」）。"""
        for sel in (
            '[role="radio"][aria-label="Always approve in project"][aria-disabled="false"]',
            '[role="radio"][aria-label="Approve"][aria-disabled="false"]',
            'button:has-text("Always approve in project"):visible',
            'button:has-text("Approve"):visible',
        ):
            try:
                loc = page.locator(sel).last
                if loc.is_visible(timeout=200):
                    loc.click(timeout=1500)
                    return True
            except Exception:
                continue
        return False

    @staticmethod
    def _upload_reference_files(page: Any, ref_paths: list[Path]) -> int:
        valid_paths = [p.resolve() for p in ref_paths if p.exists()]
        if not valid_paths:
            return 0
        valid = [str(p) for p in valid_paths[:2]]

        # 方式 1：页面已有隐藏/可见 <input type="file">
        try:
            file_inputs = page.locator('input[type="file"]')
            if file_inputs.count() > 0:
                file_inputs.first.set_input_files(valid)
                page.wait_for_timeout(1400)
                return len(valid)
        except Exception:
            pass

        # 方式 2：点击 Flow 右侧聊天框底部的「+」或添加/上传按钮（兼容中英文界面 + 二级菜单）
        plus_selectors = (
            'button[aria-label*="Add" i]:visible',
            'button[aria-label*="Upload" i]:visible',
            'button[aria-label*="Attach" i]:visible',
            'button[aria-label*="添加"]:visible',
            'button[aria-label*="上传"]:visible',
            'button[aria-label*="媒体"]:visible',
            'button:has-text("add"):visible',
            'button:has-text("+"):visible',
        )
        for sel in plus_selectors:
            try:
                btn = page.locator(sel).last
                if not btn.is_visible(timeout=400):
                    continue
                # 先尝试直接触发文件选择器
                try:
                    with page.expect_file_chooser(timeout=1800) as fc_info:
                        btn.click(timeout=1500)
                    fc_info.value.set_files(valid)
                    page.wait_for_timeout(1500)
                    return len(valid)
                except Exception:
                    # 点击「+」后可能弹出了菜单（如「上传 / Upload / 从设备上传」）或动态插入了 input[type=file]
                    page.wait_for_timeout(350)
                    dyn_inputs = page.locator('input[type="file"]')
                    if dyn_inputs.count() > 0:
                        dyn_inputs.first.set_input_files(valid)
                        page.wait_for_timeout(1500)
                        return len(valid)
                    for menu_sel in (
                        '[role="menuitem"]:has-text("上传"):visible',
                        '[role="menuitem"]:has-text("Upload"):visible',
                        'button:has-text("上传"):visible',
                        'button:has-text("Upload"):visible',
                        'button:has-text("从设备"):visible',
                    ):
                        try:
                            mbtn = page.locator(menu_sel).first
                            if mbtn.is_visible(timeout=500):
                                with page.expect_file_chooser(timeout=2200) as fc_info2:
                                    mbtn.click(timeout=1500)
                                fc_info2.value.set_files(valid)
                                page.wait_for_timeout(1500)
                                return len(valid)
                        except Exception:
                            continue
            except Exception:
                continue

        # 方式 3：通过浏览器原生 DataTransfer ClipboardEvent('paste') 直接把参考图粘贴进 Flow 提示词输入框
        try:
            first_p = valid_paths[0]
            mime = "image/png" if first_p.suffix.lower() == ".png" else "image/jpeg"
            b64 = base64.b64encode(first_p.read_bytes()).decode("ascii")
            pasted = page.evaluate(
                """([b64, name, mime]) => {
                    const box = document.querySelector('[role="textbox"][contenteditable="true"]')
                        || document.querySelector('[contenteditable="true"]')
                        || document.querySelector('textarea:not([name*="recaptcha"])');
                    if (!box) return false;
                    box.focus();
                    const bin = atob(b64);
                    const arr = new Uint8Array(bin.length);
                    for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
                    const file = new File([arr], name, { type: mime });
                    const dt = new DataTransfer();
                    dt.items.add(file);
                    const evt = new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true });
                    box.dispatchEvent(evt);
                    return true;
                }""",
                [b64, first_p.name, mime],
            )
            if pasted:
                page.wait_for_timeout(1400)
                # 检查输入框附近或页面是否确实挂载了预览图（blob: / data:image）
                attached = page.evaluate(
                    """() => {
                        const imgs = Array.from(document.querySelectorAll('img'));
                        return imgs.some(i => {
                            const src = i.getAttribute('src') || '';
                            const alt = (i.getAttribute('alt') || '').toLowerCase();
                            return (src.startsWith('blob:') || src.startsWith('data:image/'))
                                && !alt.includes('avatar') && i.width >= 24;
                        });
                    }"""
                )
                if attached:
                    return 1
        except Exception:
            pass
        return 0

    def generate_clip(
        self,
        scene: StoryScene,
        *,
        output_path: Path,
        aspect_ratio: StoryAspectRatio = StoryAspectRatio.PORTRAIT_9_16,
        style_recipe: StyleRecipe | str | None = None,
        reference_images: list[Path] | None = None,
        review_note: str = "",
    ) -> tuple[Path, str]:
        import httpx

        self._ensure_cdp_or_raise()
        recipe = style_recipe if isinstance(style_recipe, StyleRecipe) else get_style_recipe(style_recipe)
        prompt = _compose_scene_prompt(scene, recipe, aspect_ratio=aspect_ratio, review_note=review_note)

        def _drive_flow(browser: Any) -> bytes:
            context = browser.contexts[0] if browser.contexts else browser.new_context()
            flow_page = None
            for pg in context.pages:
                if "flow.google.com" in (pg.url or ""):
                    flow_page = pg
                    break
            if flow_page is None:
                flow_page = context.new_page()
                flow_page.goto(self.project_url, wait_until="domcontentloaded", timeout=30000)
                flow_page.wait_for_timeout(2000)

            flow_page.bring_to_front()
            credits = self._extract_credits_from_page(flow_page)
            if credits:
                self._last_credits_hint = credits

            before_urls = self._collect_video_urls(flow_page)

            # 1) 若提供主角定妆参考图，尝试上传锁定一致性；若未能成功挂载，自动去掉“参考图”措辞避免 Flow 助手停下来反问索图
            uploaded_refs = 0
            if reference_images:
                uploaded_refs = self._upload_reference_files(flow_page, reference_images)

            effective_prompt = prompt
            if reference_images and uploaded_refs == 0:
                effective_prompt = re.sub(
                    r"\([^)]*reference\s*(?:image|host)[^)]*\)",
                    "",
                    effective_prompt,
                    flags=re.IGNORECASE,
                )
                effective_prompt = re.sub(
                    r"Keep exact face and ancient costume of reference host[^.]*\.",
                    "",
                    effective_prompt,
                    flags=re.IGNORECASE,
                ).strip()
                effective_prompt = (
                    f"{effective_prompt} "
                    "Generate this vertical 9:16 video directly from this text description right now without asking for any reference image."
                )

            # 2) 先自动关闭可能遮挡输入框的浮层弹窗（例如右上角查看积分的账号面板 flow-account-panel-overlay 或右键菜单）
            try:
                flow_page.evaluate(
                    """() => {
                        document.querySelectorAll('.cdk-overlay-backdrop').forEach(b => b.click());
                    }"""
                )
                flow_page.keyboard.press("Escape")
                flow_page.wait_for_timeout(150)
            except Exception:
                pass
            # 注意：若刚刚成功挂载了参考图，不要点「Clear prompt」，避免把附件一起清空！
            if uploaded_refs == 0:
                try:
                    clear_btn = flow_page.locator('button[aria-label="Clear prompt"]').first
                    if clear_btn.is_visible(timeout=500) and clear_btn.is_enabled():
                        clear_btn.click()
                        flow_page.wait_for_timeout(150)
                except Exception:
                    pass
            box = flow_page.locator(
                '[role="textbox"][contenteditable="true"]:visible, '
                '[contenteditable="true"]:visible, '
                'textarea:not([name*="recaptcha"]):visible'
            ).first
            box.wait_for(state="visible", timeout=15000)
            box.click()
            flow_page.wait_for_timeout(200)
            flow_page.keyboard.press("Meta+A")
            flow_page.keyboard.press("Backspace")
            # 使用 insert_text 瞬间写入完整英文提示词，稳定触发 Slate/React 启用「Start generation」按钮
            try:
                flow_page.keyboard.insert_text(effective_prompt)
            except Exception:
                flow_page.keyboard.type(effective_prompt, delay=2)
            flow_page.wait_for_timeout(400)

            # 3) 点击 Google Flow 官方生成按钮（aria-label="Start generation" / arrow_forward）
            submitted = False
            for sel in (
                'button[aria-label="Start generation"]',
                'button[aria-label*="generation" i]',
                'button:has-text("arrow_forward")',
                'button:has-text("Create")',
                'button:has-text("Generate")',
            ):
                try:
                    btn = flow_page.locator(sel).last
                    if btn.is_visible(timeout=1500) and btn.is_enabled():
                        btn.click()
                        submitted = True
                        break
                except Exception:
                    continue
            if not submitted:
                flow_page.keyboard.press("Enter")

            # 4) 轮询等待新视频出现：只检查画廊最顶部前 2 个卡片，彻底防止虚拟滚动把历史旧视频（如其他故事）误抓进来！
            deadline = time.monotonic() + self.poll_timeout_sec
            new_video_url = ""
            while time.monotonic() < deadline:
                flow_page.wait_for_timeout(int(self.poll_interval_sec * 1000))
                self._auto_approve_flow_confirmation(flow_page)
                after_map = self._collect_video_urls(flow_page, top_only=2)
                diff_keys = [k for k in after_map if k not in before_urls]
                if diff_keys:
                    new_video_url = after_map[diff_keys[0]]
                    break
            if not new_video_url:
                raise RuntimeError(
                    f"Google Flow 等待 {int(self.poll_timeout_sec)} 秒仍未检测到新生成的视频直链（第 {scene.seq_no} 幕）。"
                )

            # 5) 下载真实 MP4（两级防坑策略，彻底避开 Playwright Node.js 忽略 macOS 系统代理导致 180s 假死！）
            #    引擎 1：从 Chrome 实时读取已登录 Google Cookie + 走 Python httpx（自动继承 macOS 系统代理如 127.0.0.1:7897，~1 秒下完）
            raw_mp4 = b""
            dl_candidates = self._build_flow_video_download_urls(new_video_url)
            try:
                chrome_cookies = flow_page.context.cookies(
                    [
                        "https://flow.google.com",
                        "https://google.com",
                        "https://accounts.google.com",
                        "https://googlevideo.com",
                    ]
                )
            except Exception:
                chrome_cookies = []

            jar = httpx.Cookies()
            for ck in chrome_cookies:
                name = ck.get("name")
                val = ck.get("value")
                if not name or val is None:
                    continue
                domain = ck.get("domain") or "flow.google.com"
                path = ck.get("path") or "/"
                try:
                    jar.set(name, val, domain=domain, path=path)
                except Exception:
                    continue

            try:
                ua = str(flow_page.evaluate("() => navigator.userAgent") or "")
            except Exception:
                ua = ""
            dl_headers = {"Referer": "https://flow.google.com/"}
            if ua:
                dl_headers["User-Agent"] = ua

            with httpx.Client(cookies=jar, headers=dl_headers, follow_redirects=True, timeout=45.0) as client:
                for cand_url in dl_candidates:
                    try:
                        dl = client.get(cand_url)
                        if dl.status_code == 200 and dl.content and len(dl.content) > 4096 and b"ftyp" in dl.content[:64]:
                            raw_mp4 = dl.content
                            break
                    except Exception:
                        continue

            #    引擎 2 兜底：若直链下载失败，直接驱动 Chrome 原生菜单（More options → Download → 720p Original size）
            if not raw_mp4:
                raw_mp4 = self._download_via_flow_ui_menu(flow_page, self._normalize_flow_media_key(new_video_url))

            if not raw_mp4:
                raise RuntimeError(f"下载 Google Flow 视频失败或返回非 MP4 内容：{new_video_url[:140]}")
            return raw_mp4

        # 复用进程级长连接（全流程只弹一次「允许」，6 幕之间不再重复弹窗！）
        video_bytes = get_shared_chrome_session().run(self.cdp_url, _drive_flow, timeout_sec=30.0)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(video_bytes)
        return output_path, prompt


# =============================================================================
# 4. 引擎 C（可选商业起量）：阿里云百炼 Wan HTTP 异步图生/文生视频 API
# =============================================================================
class BailianWanVideoProvider(BaseVideoClipProvider):
    """阿里云百炼 Wan 2.6 异步图生/文生视频 API（免开浏览器，适合夜间无人值守批产；默认关闭）。"""

    provider_name = "bailian_wan_video"
    credits_per_clip = 0

    def __init__(
        self,
        *,
        api_key: str | None = None,
        i2v_model: str = DEFAULT_WAN_I2V_MODEL,
        t2v_model: str = DEFAULT_WAN_T2V_MODEL,
        poll_timeout_sec: float = 240.0,
        poll_interval_sec: float = 5.0,
        http_post: Any | None = None,
        http_get: Any | None = None,
    ) -> None:
        self.api_key = resolve_dashscope_api_key(api_key)
        if not self.api_key:
            raise ValueError("未检测到 DASHSCOPE_API_KEY，无法启用 BailianWanVideoProvider。")
        self.i2v_model = i2v_model
        self.t2v_model = t2v_model
        self.poll_timeout_sec = float(poll_timeout_sec)
        self.poll_interval_sec = float(poll_interval_sec)
        self._http_post = http_post
        self._http_get = http_get

    def generate_clip(
        self,
        scene: StoryScene,
        *,
        output_path: Path,
        aspect_ratio: StoryAspectRatio = StoryAspectRatio.PORTRAIT_9_16,
        style_recipe: StyleRecipe | str | None = None,
        reference_images: list[Path] | None = None,
        review_note: str = "",
    ) -> tuple[Path, str]:
        import httpx

        recipe = style_recipe if isinstance(style_recipe, StyleRecipe) else get_style_recipe(style_recipe)
        prompt = _compose_scene_prompt(scene, recipe, aspect_ratio=aspect_ratio, review_note=review_note)

        ref_path = reference_images[0] if (reference_images and reference_images[0].exists()) else None
        use_i2v = ref_path is not None
        size = "720*1280" if aspect_ratio == StoryAspectRatio.PORTRAIT_9_16 else "1280*720"
        input_obj: dict[str, Any] = {"prompt": prompt}
        if use_i2v and ref_path is not None:
            b64 = base64.b64encode(ref_path.read_bytes()).decode("ascii")
            mime = "image/jpeg" if ref_path.suffix.lower() in (".jpg", ".jpeg") else "image/png"
            input_obj["img_url"] = f"data:{mime};base64,{b64}"

        submit_url = "https://dashscope.aliyuncs.com/api/v1/services/aigc/video-generation/video-synthesis"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "X-DashScope-Async": "enable",
        }
        body = {
            "model": self.i2v_model if use_i2v else self.t2v_model,
            "input": input_obj,
            "parameters": {"size": size, "duration": 5},
        }
        post_fn = self._http_post or httpx.post
        get_fn = self._http_get or httpx.get

        resp = post_fn(submit_url, headers=headers, json=body, timeout=30.0)
        if resp.status_code != 200:
            raise RuntimeError(f"百炼 Wan 提交任务失败 HTTP {resp.status_code}: {resp.text[:240]}")
        task_id = ((resp.json().get("output") or {}).get("task_id") or "").strip()
        if not task_id:
            raise RuntimeError(f"百炼 Wan 未返回 task_id：{resp.text[:200]}")

        poll_url = f"https://dashscope.aliyuncs.com/api/v1/tasks/{task_id}"
        deadline = time.monotonic() + self.poll_timeout_sec
        video_url = ""
        while time.monotonic() < deadline:
            pr = get_fn(poll_url, headers={"Authorization": f"Bearer {self.api_key}"}, timeout=20.0)
            if pr.status_code == 200:
                out = pr.json().get("output") or {}
                status = str(out.get("task_status") or "").upper()
                if status == "SUCCEEDED":
                    video_url = str(out.get("video_url") or "").strip()
                    break
                if status in ("FAILED", "CANCELED"):
                    raise RuntimeError(f"百炼 Wan 任务失败（{task_id}）：{out.get('message') or status}")
            time.sleep(self.poll_interval_sec)

        if not video_url:
            raise RuntimeError(f"百炼 Wan 任务超时（{task_id}）未返回 video_url。")

        dl = get_fn(video_url, timeout=60.0)
        if dl.status_code != 200 or not dl.content:
            raise RuntimeError(f"下载百炼 Wan 视频失败 HTTP {dl.status_code}")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(dl.content)
        return output_path, prompt


# =============================================================================
# 5. 引擎工厂 & 整部故事批量队列编排器（防浪费保护 + 失败重试 + 单幕热修）
# =============================================================================
def build_video_clip_provider(
    provider_kind: str = "flow",
    *,
    image_provider: BaseStoryImageProvider | None = None,
    cdp_url: str | None = None,
    flow_model: str | None = None,
) -> BaseVideoClipProvider:
    """按名称构造动画视频生成引擎：`flow` | `stopmotion` | `wan` | `mock`。"""
    key = (provider_kind or "flow").strip().lower()
    if key in ("mock", "offline"):
        return MockVideoClipProvider()
    if key in ("stopmotion", "stop_motion", "sprite", "clay"):
        return StopMotionSpriteProvider(image_provider=image_provider)
    if key in ("wan", "bailian", "dashscope"):
        return BailianWanVideoProvider()
    return ChromeFlowClipProvider(cdp_url=cdp_url, model_name=flow_model)


def generate_story_clips(
    storyboard: StoryStoryboard,
    asset_manager: StoryAssetManager,
    provider: BaseVideoClipProvider,
    *,
    style_recipe: StyleRecipe | str | None = None,
    reference_images: list[str | Path] | None = None,
    regenerate_scenes: set[int] | list[int] | None = None,
    review_notes: dict[int, str] | None = None,
    overwrite: bool = False,
    max_retries: int = 2,
    upload_remote: bool = True,
    progress_cb: ClipProgressCallback | None = None,
) -> StoryClipsBatchReport:
    """为整部故事自动补齐全部幕的动画 MP4 片段并入库 `StoryAssetManager`（缓存跳过、失败重试、单幕热修）。"""
    recipe = (
        style_recipe
        if isinstance(style_recipe, StyleRecipe)
        else get_style_recipe(style_recipe or storyboard.style_recipe or storyboard.style)
    )
    regen_set = {int(s) for s in (regenerate_scenes or [])}
    notes_map = {int(k): str(v) for k, v in (review_notes or {}).items()}
    refs = [Path(p) for p in (reference_images or []) if p and Path(p).exists()]

    report = StoryClipsBatchReport(
        story_id=storyboard.story_id,
        provider=provider.provider_name,
        style_recipe=recipe.recipe_id,
        aspect_ratio=storyboard.aspect_ratio.value,
        remaining_credits_hint=provider.query_remaining_credits(),
    )

    total = len(storyboard.scenes)
    for sc in storyboard.scenes:
        clip_key = sc.clip_asset_key or f"{storyboard.story_id}/clip_s{sc.seq_no}"
        force_this = overwrite or (sc.seq_no in regen_set)

        # 1) 防浪费保护：已有 L1/L2 缓存且未要求重绘时 0 积分直接跳过
        if not force_this:
            existing = asset_manager.resolve_asset(clip_key, kind="clip", pull_remote=True)
            if existing is not None and existing.exists():
                report.items.append(
                    ClipGenerationResult(
                        scene_id=sc.scene_id,
                        seq_no=sc.seq_no,
                        clip_asset_key=clip_key,
                        local_path=str(existing),
                        status="cached",
                        provider="cache",
                    )
                )
                report.cached_count += 1
                if progress_cb:
                    progress_cb(sc.seq_no, total, "cached", f"第 {sc.seq_no}/{total} 幕命中已有 MP4 缓存，跳过")
                continue

        # 2) 执行生成（最多重试 max_retries 次）
        note = notes_map.get(sc.seq_no, "")
        last_err = ""
        prompt_used = ""
        succeeded = False
        attempts = 0

        for attempt in range(1, max(1, int(max_retries)) + 2):
            attempts = attempt
            if progress_cb:
                progress_cb(
                    sc.seq_no,
                    total,
                    "running",
                    f"第 {sc.seq_no}/{total} 幕生成中（{provider.provider_name}，尝试 {attempt}）...",
                )
            with tempfile.TemporaryDirectory(prefix=f"clip_s{sc.seq_no}_") as td:
                tmp_mp4 = Path(td) / f"s{sc.seq_no}.mp4"
                try:
                    out_mp4, prompt_used = provider.generate_clip(
                        sc,
                        output_path=tmp_mp4,
                        aspect_ratio=storyboard.aspect_ratio,
                        style_recipe=recipe,
                        reference_images=refs,
                        review_note=note,
                    )
                    rec = asset_manager.import_video_clip(
                        out_mp4,
                        clip_key,
                        upload_remote=upload_remote,
                    )
                    report.items.append(
                        ClipGenerationResult(
                            scene_id=sc.scene_id,
                            seq_no=sc.seq_no,
                            clip_asset_key=rec.asset_key,
                            local_path=rec.local_path,
                            status="generated",
                            provider=provider.provider_name,
                            attempts=attempts,
                            credits_used=provider.credits_per_clip,
                            prompt_used=prompt_used,
                        )
                    )
                    report.generated_count += 1
                    report.estimated_credits_used += provider.credits_per_clip
                    succeeded = True
                    if progress_cb:
                        progress_cb(sc.seq_no, total, "generated", f"第 {sc.seq_no}/{total} 幕动画已入库")
                    break
                except Exception as exc:
                    last_err = str(exc)
                    # 积分保护：若 Flow 视频已生成但仅下载环节失败，绝不重复提交扣分重生成！
                    if provider.provider_name == "google_flow_cdp" and "下载 Google Flow 视频失败" in last_err:
                        break

        if not succeeded:
            report.items.append(
                ClipGenerationResult(
                    scene_id=sc.scene_id,
                    seq_no=sc.seq_no,
                    clip_asset_key=clip_key,
                    status="failed",
                    provider=provider.provider_name,
                    attempts=attempts,
                    prompt_used=prompt_used,
                    error=last_err,
                )
            )
            report.failed_count += 1
            if progress_cb:
                progress_cb(sc.seq_no, total, "failed", f"第 {sc.seq_no}/{total} 幕失败：{last_err[:120]}")

    latest_hint = provider.query_remaining_credits()
    if latest_hint:
        report.remaining_credits_hint = latest_hint
    return report


def _cli() -> None:
    from .director import StoryDirector
    from .storyboard import StoryStoryboardBuilder

    parser = argparse.ArgumentParser(description="Story Studio A2：三引擎动画片段自动生成队列")
    parser.add_argument("--check-cdp", action="store_true", help="仅检测本机 Chrome CDP 9222 端口是否就绪")
    parser.add_argument("--story", default="狐假虎威", help="故事名（如 守株待兔 / 狐假虎威）")
    parser.add_argument("--aspect", default="9:16", choices=["9:16", "16:9"], help="画幅比例（默认 9:16 抖音竖屏）")
    parser.add_argument("--style", default="pixar_3d_warm", help="风格配方 ID")
    parser.add_argument(
        "--provider",
        default="flow",
        choices=["flow", "stopmotion", "wan", "mock"],
        help="动画引擎：flow (Pro积分3D) | stopmotion (0积分定格切片) | wan (百炼API) | mock",
    )
    parser.add_argument("--mock-images", action="store_true", help="stopmotion 模式下用离线 Mock 网格图演练")
    parser.add_argument("--scenes", default="", help="仅重绘指定幕序号（逗号分隔，如 2,4）")
    parser.add_argument("--overwrite", action="store_true", help="忽略本地缓存强制全部重绘")
    parser.add_argument("--no-feishu", action="store_true", help="关闭飞书云盘同步")
    args = parser.parse_args()

    if args.check_cdp:
        print(json.dumps(check_chrome_cdp_ready(), ensure_ascii=False, indent=2))
        return

    recipe = get_style_recipe(args.style)
    aspect = StoryAspectRatio(args.aspect)
    director = StoryDirector(use_env_llm=True)
    sb = StoryStoryboardBuilder(director=director).build_story(
        args.story,
        aspect_ratio=aspect,
        style_recipe=recipe,
    )
    regen = [int(x.strip()) for x in args.scenes.split(",") if x.strip().isdigit()]
    img_prov = MockImageProvider() if args.mock_images else None
    provider = build_video_clip_provider(args.provider, image_provider=img_prov)
    mgr = StoryAssetManager(assets_dir=DEFAULT_STORY_ASSETS_DIR, enable_env_feishu=not args.no_feishu)
    try:
        rep = generate_story_clips(
            sb,
            mgr,
            provider,
            style_recipe=recipe,
            regenerate_scenes=regen,
            overwrite=args.overwrite,
            upload_remote=not args.no_feishu,
            progress_cb=lambda cur, tot, st, msg: print(f"[{cur}/{tot}][{st}] {msg}", flush=True),
        )
        print(json.dumps(rep.model_dump(mode="json"), ensure_ascii=False, indent=2))
    finally:
        mgr.close()


if __name__ == "__main__":
    _cli()
