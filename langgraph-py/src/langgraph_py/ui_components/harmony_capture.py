"""HarmonyOS 真机 UIKit 组件示例画廊自动遍历与截图裁剪引擎。

工作原理：
1. 通过 `hdc` 驱动连接中的真机/模拟器，顺序遍历 `UIKitGalleryDemoPage` 中的 19 组公共组件；
2. 利用 `uitest dumpLayout` 读取精确的组件树 JSON，定位每个 `.id('demo_block_*')` 纯画布区域
   与 `.id('trigger_*')` 浮层触发按钮；
3. 对静态组件：自动滚动避开顶部标题栏与右下角浮窗，用 OpenCV 按精确像素坐标裁出干净单变体 PNG；
4. 对浮层/弹窗组件：自动点击触发按钮 → 等待动画结束并做像素差异校验 → 截取真实弹出态 → 自动关闭还原；
5. 输出标准化的 `capture_manifest.json` 供 `harmony_sync.py` 结合 ArkTS 源码解析生成完整组件库。

命令行用法：
    uv run python -m langgraph_py.ui_components.harmony_capture --device 2LQ0224125000749
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any

import cv2
import numpy as np

from .crawler import _image_diff_ratio, _is_mostly_blank
from .store import DEFAULT_HARMONY_UI_COMPONENTS_DIR, sha256_bytes

_BOUNDS_RE = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")

# 与 HarmonyMeetYou GalleryModels.ets 一一对应的 19 组组件顺序与元信息
HARMONY_GALLERY_ITEMS: list[dict[str, Any]] = [
    {"id": "my-titlebar", "section": "harmony-uikit", "is_overlay": False},
    {"id": "my-button", "section": "harmony-uikit", "is_overlay": False},
    {"id": "my-safe-area", "section": "harmony-uikit", "is_overlay": False},
    {"id": "my-switch", "section": "harmony-uikit", "is_overlay": False},
    {"id": "my-keyboard", "section": "harmony-uikit", "is_overlay": False},
    {"id": "my-dialog", "section": "harmony-uikit", "is_overlay": True},
    {"id": "my-bottom-confirm-dialog", "section": "harmony-uikit", "is_overlay": True},
    {"id": "my-date-picker-dialog", "section": "harmony-uikit", "is_overlay": True},
    {"id": "my-hour-minute-picker-dialog", "section": "harmony-uikit", "is_overlay": True},
    {"id": "my-action-sheet", "section": "harmony-uikit", "is_overlay": True},
    {"id": "my-toast-loading", "section": "harmony-uikit", "is_overlay": True},
    {"id": "my-status-alert", "section": "harmony-uikit", "is_overlay": False},
    {"id": "my-shimmer", "section": "harmony-uikit", "is_overlay": False},
    {"id": "my-loadmore", "section": "harmony-uikit", "is_overlay": False},
    {"id": "my-refresh", "section": "harmony-uikit", "is_overlay": False},
    {"id": "my-list", "section": "harmony-uikit", "is_overlay": False},
    {"id": "my-rich-text", "section": "harmony-uikit", "is_overlay": False},
    {"id": "my-emoji", "section": "harmony-uikit", "is_overlay": False},
    {"id": "loader-image-view", "section": "harmony-sdk", "is_overlay": False},
]

# 关闭弹窗/浮层的候选按钮文案（按安全优先级排序）
_DISMISS_TEXTS: tuple[str, ...] = (
    "取消",
    "暂不开启",
    "稍后再说",
    "关闭",
    "我知道了",
    "立即体验",
    "确认退出",
    "确定",
)


@dataclass
class UINode:
    node_id: str
    text: str
    node_type: str
    clickable: bool
    bounds: tuple[int, int, int, int]  # (x1, y1, x2, y2)

    @property
    def width(self) -> int:
        return max(0, self.bounds[2] - self.bounds[0])

    @property
    def height(self) -> int:
        return max(0, self.bounds[3] - self.bounds[1])

    @property
    def center(self) -> tuple[int, int]:
        return (
            (self.bounds[0] + self.bounds[2]) // 2,
            (self.bounds[1] + self.bounds[3]) // 2,
        )


def resolve_hdc_bin(explicit: str = "") -> str:
    """查找本机可用的 `hdc` 可执行路径。"""
    if explicit and Path(explicit).is_file():
        return explicit
    env_hdc = os.getenv("HDC_BIN", "").strip()
    if env_hdc and Path(env_hdc).is_file():
        return env_hdc
    found = shutil.which("hdc")
    if found:
        return found
    candidates = [
        "/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc",
        str(Path.home() / "Library/OpenHarmony/Sdk/toolchains/hdc"),
    ]
    for cand in candidates:
        if Path(cand).is_file():
            return cand
    raise FileNotFoundError("未找到 hdc 命令，请安装 DevEco Studio 或设置 HDC_BIN 环境变量。")


def _parse_bounds(raw: str) -> tuple[int, int, int, int] | None:
    m = _BOUNDS_RE.search(raw or "")
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))


def _flatten_nodes(tree: dict[str, Any]) -> list[UINode]:
    nodes: list[UINode] = []

    def _walk(node: dict[str, Any]) -> None:
        attrs = node.get("attributes") or {}
        b = _parse_bounds(str(attrs.get("bounds") or ""))
        if b is not None:
            nodes.append(
                UINode(
                    node_id=str(attrs.get("id") or "").strip(),
                    text=str(attrs.get("text") or "").strip(),
                    node_type=str(attrs.get("type") or "").strip(),
                    clickable=str(attrs.get("clickable") or "").lower() == "true",
                    bounds=b,
                )
            )
        for child in node.get("children") or []:
            if isinstance(child, dict):
                _walk(child)

    _walk(tree)
    return nodes


def _encode_png_resized(img: np.ndarray, *, max_width: int = 840) -> tuple[bytes, int, int]:
    """按上限宽度等比缩放并编码为 PNG，兼顾清晰度与体积极简。"""
    h, w = img.shape[:2]
    if w > max_width and max_width > 0:
        scale = float(max_width) / float(w)
        img = cv2.resize(img, (max_width, max(1, int(round(h * scale)))), interpolation=cv2.INTER_AREA)
        h, w = img.shape[:2]
    ok, buf = cv2.imencode(".png", img)
    if not ok:
        raise RuntimeError("PNG 编码失败")
    return buf.tobytes(), int(w), int(h)


class HdcGalleryDriver:
    """封装单台真机的 `hdc` UI 读取、点击、滑动与截屏操作。"""

    def __init__(self, device_sn: str = "", hdc_bin: str = "") -> None:
        self.hdc = resolve_hdc_bin(hdc_bin)
        self.device_sn = device_sn.strip() or self._pick_first_device()
        self._tmp_dir = Path(tempfile.mkdtemp(prefix="hm_uikit_cap_"))
        self._remote_ui = "/data/local/tmp/_uikit_gallery_ui.json"
        self._remote_img = "/data/local/tmp/_uikit_gallery_screen.jpeg"

    def close(self) -> None:
        shutil.rmtree(self._tmp_dir, ignore_errors=True)

    def _run(self, *args: str, timeout: float = 20.0) -> str:
        cmd = [self.hdc]
        if self.device_sn:
            cmd.extend(["-t", self.device_sn])
        cmd.extend(args)
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if proc.returncode != 0:
            raise RuntimeError(f"hdc 命令失败: {' '.join(cmd)}\nstdout={proc.stdout}\nstderr={proc.stderr}")
        return proc.stdout

    def _pick_first_device(self) -> str:
        out = subprocess.check_output([self.hdc, "list", "targets"], text=True, timeout=10)
        for line in out.splitlines():
            sn = line.strip()
            if sn and sn.lower() != "[empty]":
                return sn
        raise RuntimeError("未检测到已连接的 HarmonyOS 真机或模拟器，请检查 USB 连接。")

    def dump_nodes(self) -> list[UINode]:
        self._run("shell", f"uitest dumpLayout -p {self._remote_ui}")
        local_json = self._tmp_dir / "ui.json"
        self._run("file", "recv", self._remote_ui, str(local_json))
        raw = json.loads(local_json.read_text(encoding="utf-8"))
        return _flatten_nodes(raw)

    def capture_screen_bgr(self) -> tuple[np.ndarray, bytes]:
        self._run("shell", f"snapshot_display -f {self._remote_img}")
        local_img = self._tmp_dir / "screen.jpeg"
        self._run("file", "recv", self._remote_img, str(local_img))
        raw_bytes = local_img.read_bytes()
        arr = np.frombuffer(raw_bytes, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            raise RuntimeError("无法解码真机截图")
        ok, png_buf = cv2.imencode(".png", img)
        return img, (png_buf.tobytes() if ok else raw_bytes)

    def tap(self, x: int, y: int) -> None:
        self._run("shell", f"uitest uiInput click {int(x)} {int(y)}")

    def swipe(self, x1: int, y1: int, x2: int, y2: int, speed: int = 1200) -> None:
        self._run("shell", f"uitest uiInput swipe {int(x1)} {int(y1)} {int(x2)} {int(y2)} {int(speed)}")

    def key_back(self) -> None:
        self._run("shell", "uitest uiInput keyEvent Back")


def _find_by_id(nodes: list[UINode], node_id: str) -> UINode | None:
    for n in nodes:
        if n.node_id == node_id:
            return n
    return None


def _find_by_prefix(nodes: list[UINode], prefix: str) -> list[UINode]:
    out: list[UINode] = []
    seen: set[str] = set()
    for n in nodes:
        if n.node_id.startswith(prefix) and n.node_id not in seen:
            seen.add(n.node_id)
            out.append(n)
    return out


def _detect_current_component_id(nodes: list[UINode]) -> str:
    """从当前页存在的 `demo_block_<comp>_*` 节点推断当前展示的组件 ID。"""
    for item in HARMONY_GALLERY_ITEMS:
        cid = item["id"]
        prefix = f"demo_block_{cid}_"
        if any(n.node_id.startswith(prefix) for n in nodes):
            return cid
    return ""


def _label_from_block_id(comp_id: str, node_id: str) -> str:
    for prefix in (f"demo_block_{comp_id}_", f"trigger_{comp_id}_"):
        if node_id.startswith(prefix):
            return node_id[len(prefix) :]
    return node_id


def _dismiss_overlay(driver: HdcGalleryDriver, after_nodes: list[UINode], comp_id: str) -> None:
    """尝试稳妥关闭当前打开的弹窗/浮层，并确认已回到触发页。"""
    # 1) CustomAnswersSheet 专用关闭按钮 id="off"
    off_node = _find_by_id(after_nodes, "off")
    if off_node and off_node.width > 0 and off_node.height > 0:
        cx, cy = off_node.center
        driver.tap(cx, cy)
        time.sleep(0.55)
        return

    # 2) 按安全关闭文案查找（避开触发按钮自身的文案，只找非 trigger 节点或弹窗内短文案）
    for txt in _DISMISS_TEXTS:
        for n in after_nodes:
            if n.text == txt and not n.node_id.startswith("trigger_") and n.width > 0 and n.height > 0:
                cx, cy = n.center
                driver.tap(cx, cy)
                time.sleep(0.55)
                return

    # 3) 若未匹配到显式关闭按钮，点击上部半透明蒙层区域（避开标题栏）
    driver.tap(200, 320)
    time.sleep(0.5)

    # 4) 二次核验是否已恢复出 trigger 或 gallery_btn_next；若仍在弹窗中则发 Back 键
    check_nodes = driver.dump_nodes()
    if _detect_current_component_id(check_nodes) != comp_id or not _find_by_id(check_nodes, "gallery_btn_next"):
        driver.key_back()
        time.sleep(0.5)


def capture_harmony_gallery(
    *,
    root_dir: str | Path = DEFAULT_HARMONY_UI_COMPONENTS_DIR,
    device_sn: str = "",
    hdc_bin: str = "",
    only_ids: list[str] | None = None,
) -> dict[str, Any]:
    """在真机上遍历 `UIKitGalleryDemoPage` 并裁剪全部 19 组组件的参考截图。"""
    root = Path(root_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    only_set = {x.strip().lower() for x in (only_ids or []) if x.strip()}

    driver = HdcGalleryDriver(device_sn=device_sn, hdc_bin=hdc_bin)
    manifest: dict[str, Any] = {
        "device_sn": driver.device_sn,
        "captured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "components": {},
    }

    try:
        nodes = driver.dump_nodes()
        # 确保停留在详情态的第一个组件；如果停在目录页，自动点进第一项 `MYTitleBar`
        cur_id = _detect_current_component_id(nodes)
        if not cur_id:
            nav_first = _find_by_id(nodes, "gallery_nav_my-titlebar")
            if nav_first is None:
                # 兜底按文案查找目录首项
                for n in nodes:
                    if n.text.startswith("MYTitleBar"):
                        nav_first = n
                        break
            if nav_first is None:
                raise RuntimeError("当前真机不在 UIKit 组件库示例画廊页面，请先打开「UIKit 组件库示例画廊」。")
            cx, cy = nav_first.center
            driver.tap(cx, cy)
            time.sleep(0.6)
            nodes = driver.dump_nodes()
            cur_id = _detect_current_component_id(nodes)

        # 探测屏幕分辨率
        probe_img, _ = driver.capture_screen_bgr()
        screen_h, screen_w = probe_img.shape[:2]
        # 避开顶部标题栏 (y < 270) 与右下角浮窗小火箭 (y >= 2245) 以及底部切换栏 (y >= 2470)
        safe_top = int(round(screen_h * 0.102))  # ~277 on 2720
        safe_bottom_no_fab = int(round(screen_h * 0.823))  # ~2238 on 2720
        safe_bottom_scroll = int(round(screen_h * 0.905))  # ~2461 on 2720
        status_bar_h = int(round(screen_h * 0.046))  # ~125 on 2720

        visited: set[str] = set()
        max_steps = len(HARMONY_GALLERY_ITEMS) + 2

        for step in range(max_steps):
            nodes = driver.dump_nodes()
            cur_id = _detect_current_component_id(nodes)
            if not cur_id or cur_id in visited:
                if len(visited) >= len(HARMONY_GALLERY_ITEMS):
                    break
                # 尝试跳下一个
                nxt = _find_by_id(nodes, "gallery_btn_next")
                if not nxt:
                    break
                driver.tap(*nxt.center)
                time.sleep(0.55)
                continue

            visited.add(cur_id)
            item_meta = next((it for it in HARMONY_GALLERY_ITEMS if it["id"] == cur_id), None)
            if item_meta is None:
                continue

            section = str(item_meta["section"])
            is_overlay = bool(item_meta["is_overlay"])

            if not only_set or cur_id.lower() in only_set:
                print(
                    f"📸 [{len(visited)}/{len(HARMONY_GALLERY_ITEMS)}] 采集 `{section}/{cur_id}` "
                    f"({'浮层交互' if is_overlay else '静态变体'})...",
                    file=sys.stderr,
                    flush=True,
                )
                # 网络图片页多等 1.6s 让图片完整加载
                if cur_id == "loader-image-view":
                    time.sleep(1.8)
                else:
                    time.sleep(0.45)

                rel_prefix = f"screenshots/{section}/{cur_id}"
                out_dir = root / rel_prefix
                out_dir.mkdir(parents=True, exist_ok=True)
                shots: list[dict[str, Any]] = []

                # 1) 静态组件：按 demo_block_* 精准裁剪 + 采集整页概览图
                if not is_overlay:
                    full_img, _ = driver.capture_screen_bgr()
                    # 保存干净页面概览图（去掉系统状态栏与底部切页栏）
                    ov_crop = full_img[status_bar_h:safe_bottom_scroll, 0:screen_w]
                    ov_png, ow, oh = _encode_png_resized(ov_crop, max_width=780)
                    ov_rel = f"{rel_prefix}/overview.png"
                    (root / ov_rel).write_bytes(ov_png)
                    shots.append(
                        {
                            "screenshot_id": "overview",
                            "rel_path": ov_rel,
                            "kind": "overview",
                            "label": f"{cur_id} 概览",
                            "variant": "overview",
                            "sha256": sha256_bytes(ov_png),
                            "width": ow,
                            "height": oh,
                        }
                    )

                    captured_blocks: set[str] = set()
                    # 最多滚屏 5 次覆盖全部变体区块
                    for scroll_round in range(6):
                        cur_nodes = driver.dump_nodes()
                        blocks = _find_by_prefix(cur_nodes, f"demo_block_{cur_id}_")
                        cur_img, _ = driver.capture_screen_bgr()

                        need_scroll_down = False
                        for blk in blocks:
                            if blk.node_id in captured_blocks:
                                continue
                            x1, y1, x2, y2 = blk.bounds
                            # 判断是否完整可见（避开标题栏与右下角浮窗）
                            block_h = y2 - y1
                            tall_block = block_h > (safe_bottom_no_fab - safe_top)
                            fully_clear = (y1 >= safe_top and y2 <= safe_bottom_no_fab) or (
                                tall_block and y1 >= safe_top and y2 <= safe_bottom_scroll
                            )
                            # 若已经是最后一轮滚动且基本在可视区，兜底截取
                            last_chance = scroll_round >= 4 and y1 >= safe_top - 10 and y2 <= safe_bottom_scroll + 10
                            if not fully_clear and not last_chance:
                                if y2 > safe_bottom_no_fab:
                                    need_scroll_down = True
                                continue

                            cx1 = max(0, x1)
                            cy1 = max(safe_top, y1)
                            cx2 = min(screen_w, x2)
                            cy2 = min(safe_bottom_scroll, y2)
                            if cx2 - cx1 < 20 or cy2 - cy1 < 20:
                                continue
                            crop = cur_img[cy1:cy2, cx1:cx2]
                            png_bytes, cw, ch = _encode_png_resized(crop, max_width=840)
                            if _is_mostly_blank(png_bytes):
                                continue

                            variant = _label_from_block_id(cur_id, blk.node_id)
                            idx_num = len([s for s in shots if s["kind"] == "demo_block"]) + 1
                            sid = f"block_{idx_num:02d}_{variant}"
                            rel = f"{rel_prefix}/{sid}.png"
                            (root / rel).write_bytes(png_bytes)
                            shots.append(
                                {
                                    "screenshot_id": sid,
                                    "rel_path": rel,
                                    "kind": "demo_block",
                                    "label": variant,
                                    "variant": variant,
                                    "sha256": sha256_bytes(png_bytes),
                                    "width": cw,
                                    "height": ch,
                                }
                            )
                            captured_blocks.add(blk.node_id)
                            print(f"    ✓ 截取变体 {sid} ({cw}x{ch})", file=sys.stderr, flush=True)

                        # 若有区块仍在下方，向下滚动继续截取
                        if need_scroll_down or scroll_round < 2:
                            prev_bounds = [(b.node_id, b.bounds) for b in blocks]
                            driver.swipe(
                                screen_w // 2,
                                int(screen_h * 0.72),
                                screen_w // 2,
                                int(screen_h * 0.30),
                                speed=1400,
                            )
                            time.sleep(0.5)
                            after_blocks = _find_by_prefix(driver.dump_nodes(), f"demo_block_{cur_id}_")
                            after_bounds = [(b.node_id, b.bounds) for b in after_blocks]
                            if after_bounds == prev_bounds:
                                # 已经到底，补截任何仍未截到的底边块（最后一次避不开小火箭则容忍底边）
                                if any(b.node_id not in captured_blocks for b in after_blocks):
                                    fin_img, _ = driver.capture_screen_bgr()
                                    for blk in after_blocks:
                                        if blk.node_id in captured_blocks:
                                            continue
                                        x1, y1, x2, y2 = blk.bounds
                                        cx1, cy1 = max(0, x1), max(safe_top, y1)
                                        cx2, cy2 = min(screen_w, x2), min(safe_bottom_scroll, y2)
                                        if cx2 - cx1 < 20 or cy2 - cy1 < 20:
                                            continue
                                        png_bytes, cw, ch = _encode_png_resized(fin_img[cy1:cy2, cx1:cx2], max_width=840)
                                        variant = _label_from_block_id(cur_id, blk.node_id)
                                        idx_num = len([s for s in shots if s["kind"] == "demo_block"]) + 1
                                        sid = f"block_{idx_num:02d}_{variant}"
                                        rel = f"{rel_prefix}/{sid}.png"
                                        (root / rel).write_bytes(png_bytes)
                                        shots.append(
                                            {
                                                "screenshot_id": sid,
                                                "rel_path": rel,
                                                "kind": "demo_block",
                                                "label": variant,
                                                "variant": variant,
                                                "sha256": sha256_bytes(png_bytes),
                                                "width": cw,
                                                "height": ch,
                                            }
                                        )
                                        captured_blocks.add(blk.node_id)
                                        print(f"    ✓ 截取末尾变体 {sid} ({cw}x{ch})", file=sys.stderr, flush=True)
                                break
                        else:
                            break

                # 2) 浮层/弹窗组件：逐个点击 trigger_* 并截取展开态
                else:
                    captured_triggers: set[str] = set()
                    for scroll_round in range(4):
                        cur_nodes = driver.dump_nodes()
                        triggers = _find_by_prefix(cur_nodes, f"trigger_{cur_id}_")
                        for trig in triggers:
                            if trig.node_id in captured_triggers:
                                continue
                            x1, y1, x2, y2 = trig.bounds
                            if y1 < safe_top or y2 > safe_bottom_scroll - 20:
                                continue

                            variant = _label_from_block_id(cur_id, trig.node_id)
                            before_img, before_png = driver.capture_screen_bgr()
                            cx, cy = trig.center
                            driver.tap(cx, cy)

                            # Toast / Loading 显示快且自动消失，缩短等待时间抓准瞬间
                            if cur_id == "my-toast-loading":
                                time.sleep(0.42)
                            else:
                                time.sleep(0.75)

                            after_img, after_png = driver.capture_screen_bgr()
                            diff_ratio = _image_diff_ratio(before_png, after_png)
                            if diff_ratio < 0.004 and cur_id != "my-toast-loading":
                                time.sleep(0.55)
                                after_img, after_png = driver.capture_screen_bgr()
                                diff_ratio = _image_diff_ratio(before_png, after_png)

                            if diff_ratio >= 0.002:
                                # 去掉顶部系统状态栏，保留完整蒙层与浮层形态
                                crop = after_img[status_bar_h:screen_h, 0:screen_w]
                                png_bytes, cw, ch = _encode_png_resized(crop, max_width=780)
                                idx_num = len(shots) + 1
                                sid = f"interactive_{idx_num:02d}_{variant}"
                                rel = f"{rel_prefix}/{sid}.png"
                                (root / rel).write_bytes(png_bytes)
                                shots.append(
                                    {
                                        "screenshot_id": sid,
                                        "rel_path": rel,
                                        "kind": "interactive_state",
                                        "label": f"{trig.text or variant} (展开态)",
                                        "variant": variant,
                                        "sha256": sha256_bytes(png_bytes),
                                        "width": cw,
                                        "height": ch,
                                        "diff_ratio": round(diff_ratio, 4),
                                    }
                                )
                                print(
                                    f"    ✓ 截取展开态 {sid} ({cw}x{ch}, diff={diff_ratio:.3f})",
                                    file=sys.stderr,
                                    flush=True,
                                )
                            else:
                                print(
                                    f"    ⚠️ 触发器 {trig.node_id} 画面变化过小 (diff={diff_ratio:.4f})，跳过",
                                    file=sys.stderr,
                                    flush=True,
                                )

                            captured_triggers.add(trig.node_id)

                            # 关闭弹层或等待 Toast/Loading 自动消失
                            if cur_id == "my-toast-loading":
                                if "loading" in variant:
                                    # 纯 Loading / 文案 Loading 点击空白或等自动关闭
                                    driver.tap(200, 320)
                                    time.sleep(0.6)
                                else:
                                    # 等待系统 Toast 消失避免叠字
                                    time.sleep(3.1)
                            else:
                                after_nodes = driver.dump_nodes()
                                _dismiss_overlay(driver, after_nodes, cur_id)

                        # 检查是否还有隐藏在滚动区下方的触发器
                        prev_tids = [(t.node_id, t.bounds) for t in triggers]
                        driver.swipe(
                            screen_w // 2,
                            int(screen_h * 0.72),
                            screen_w // 2,
                            int(screen_h * 0.30),
                            speed=1400,
                        )
                        time.sleep(0.45)
                        after_triggers = _find_by_prefix(driver.dump_nodes(), f"trigger_{cur_id}_")
                        if [(t.node_id, t.bounds) for t in after_triggers] == prev_tids:
                            break

                manifest["components"][f"{section}/{cur_id}"] = {
                    "component_id": f"{section}/{cur_id}",
                    "section": section,
                    "slug": cur_id,
                    "is_overlay": is_overlay,
                    "screenshots": shots,
                }

            # 跳转到下一个组件
            if len(visited) >= len(HARMONY_GALLERY_ITEMS):
                break
            nav_nodes = driver.dump_nodes()
            nxt = _find_by_id(nav_nodes, "gallery_btn_next")
            if nxt is None:
                # 若意外被浮层挡住，发一次 Back 再找
                driver.key_back()
                time.sleep(0.5)
                nav_nodes = driver.dump_nodes()
                nxt = _find_by_id(nav_nodes, "gallery_btn_next")
            if nxt is None:
                print(f"⚠️ 未找到下一项按钮，提前结束于 {cur_id}", file=sys.stderr, flush=True)
                break
            driver.tap(*nxt.center)
            time.sleep(0.5)
    finally:
        driver.close()

    manifest_path = root / "harmony_capture_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"✅ 真机采集完成：共 {len(manifest['components'])} 组组件 -> {manifest_path}", file=sys.stderr, flush=True)
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="驱动 HarmonyOS 真机遍历 UIKit 画廊并自动截取组件参考图")
    parser.add_argument("--device", default="", help="指定 hdc 设备序列号（默认自动选取首个设备）")
    parser.add_argument("--hdc", default="", help="指定 hdc 可执行文件路径")
    parser.add_argument("--root-dir", default=str(DEFAULT_HARMONY_UI_COMPONENTS_DIR), help="鸿蒙截图输出根目录")
    parser.add_argument("--only", default="", help="仅采集指定组件 ID（逗号分隔，如 my-dialog,my-button）")
    args = parser.parse_args()

    only_ids = [s.strip() for s in (args.only or "").split(",") if s.strip()] or None
    capture_harmony_gallery(
        root_dir=args.root_dir,
        device_sn=args.device,
        hdc_bin=args.hdc,
        only_ids=only_ids,
    )


if __name__ == "__main__":
    main()
