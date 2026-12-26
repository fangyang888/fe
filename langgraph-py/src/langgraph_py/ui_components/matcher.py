"""原型图组件复用识别引擎（3 步漏斗：VLM 拆区裁剪 → 混合召回 → 视觉复核与 Props 严格核验）。"""

from __future__ import annotations

import base64
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
from pathlib import Path
import re
from typing import Any
import uuid

import cv2
import numpy as np
from openai import OpenAI

from .crawler import _parse_json_object, resolve_vision_config
from .models import (
    CandidateCheck,
    CatalogSnapshot,
    ComponentSpec,
    PrototypeMatchReport,
    PrototypeRegion,
    RecommendedProp,
    RegionMatch,
)
from .store import ComponentCatalogStore

# 允许在组件未显式列出但常见 React 组合中作为「透传/扩展」保留的标准属性
_REACT_COMMON_PROPS = {"children", "className", "style", "key", "ref"}
_DOM_EVENT_PROPS = {"onClick", "onTouchStart", "onTouchEnd", "onMouseDown", "onMouseUp"}
# HarmonyOS ArkUI 通用链式属性/事件（任何 @Component 均可直接链式调用）
_ARKUI_COMMON_ATTRS = {
    "width",
    "height",
    "size",
    "margin",
    "padding",
    "layoutWeight",
    "onClick",
    "visibility",
    "id",
    "backgroundColor",
    "borderRadius",
    "border",
    "opacity",
    "enabled",
    "zIndex",
    "alignSelf",
    "constraintSize",
    "position",
}

HARMONY_DECOMPOSE_SYSTEM_PROMPT = """你是资深 HarmonyOS Next (ArkUI / ArkTS) 移动端 UI 架构与设计稿审查专家。
请扫描用户提供的移动端原型图/设计稿截图，识别出页面中**所有清晰可见、独立的 UI 组件/功能区域**，供后续与公司鸿蒙 `common/uikit` + `common/sdk` 组件库逐一匹配。

要求：
1. 按从上到下、从外到内的顺序拆解（例如：顶部标题栏 `MYTitleBar`、安全区占位 `MYSafeAreaBar`/`MYSafeAreaBottom`、按钮 `MYButton`、开关 `MYSwitch`/`YNSwitch`、数字键盘 `KeyboardView`、弹窗 `MyDialog`/`WindowDialog`、底部确认半弹窗 `MyBottomConfirmDialog`、日期/时分选择器 `MyDatePickerDialog`/`MyHourMinutePickerDialog`、底部动作面板 `MyActionSheet`、吐司/加载 `Toast`/`showLoading`、缺省状态页 `MYStatusAlert`、骨架屏 `ShimmerLoadingView`、加载更多 `LoadMoreView`、下拉刷新 `PullToRefresh`、富文本 `RichTextPlusView`、表情文本 `EmojiText`、网络/圆角/圆形图片 `LoaderImageView` 等）。
2. 如果页面中有浮层/弹窗，既把弹窗主体作为一个区域，也可把弹窗内独立且明显的关键操作按钮拆出来（除非已属于该弹窗组件内置标准按钮）。
3. 对于纯业务定制的内容区（如 Banner 海报、复杂数据卡片、自定义图表），也可列出并把 `preliminary_candidates` 留空，以便明确告知研发“建议自研”。
4. `bbox_1000` 必须是 `[x1, y1, x2, y2]` 四个整数（范围 0~1000，左上角为 `[0, 0]`，右下角为 `[1000, 1000]`），准确框住该控件主体。
5. 参考提供的鸿蒙组件库目录，给每个区域填 0~3 个最可能匹配的 `preliminary_candidates`（必须使用目录里给出的精确 `component_id`）。
6. 只输出合法 JSON，不要输出任何额外文字。"""

HARMONY_VERIFY_SYSTEM_PROMPT = """你是严谨的 HarmonyOS Next (ArkUI / ArkTS) 组件库选型与编码规范核验专家。
你会收到：
1) 一张标有红框的原型整页上下文图 + 一张红框放大裁剪图；
2) 1~3 个候选鸿蒙组件的结构化文档（含从 `.ets` 源码静态解析的真实 Props API 表格）和它们的真机示例截图。

核验原则：
1. **看可见结构，不迷信文字名字**：重点对比轮廓形状、填充/描边形态、内外层级、图标与文字排布、弹层位置（居中弹窗 `MyDialog` vs 底部确认半弹窗 `MyBottomConfirmDialog` vs 底部动作面板 `MyActionSheet` vs 顶部标题栏 `MYTitleBar`）。允许业务文案、品牌主色和轻微尺寸缩放差异。
2. **宁缺毋滥**：如果所有候选组件与原型区域的可见结构或核心交互明显不符，必须返回 `"reuse_decision": "custom_build"` 且 `matched_component_id` 为空字符串，绝不强行推荐错误组件！
3. **Props 严格忠于 `.ets` 源码表**：`recommended_props` 中的每一个 `prop` 必须真实存在于所选组件的 Props API 表格中（或 ArkUI 通用链式属性如 `width`、`height`、`margin`、`padding`、`onClick`），严禁编造组件源码里不存在的属性名！
4. **ArkTS 规范代码生成**：`jsx_snippet` 字段请输出简洁、可直接复制到鸿蒙项目的 **ArkTS 声明式代码示例**，必须满足：
   - 使用正确的模块名导入（`import { ... } from 'uikit'` 或 `import { LoaderImageView } from 'sdk'`）；
   - `@Link` 属性注明需搭配 `@State` 并以 `$var` 传入；
   - 颜色优先使用深色模式语义资源（如 `$r('app.color.dm_black_a')`、`$r('app.color.dm_white_an')`、`$r('app.color.color_primary')`）；
   - 严禁出现 `any`、`var`、函数参数解构、Mapped Types 等 ArkTS 禁止写法。
5. 只输出合法 JSON，不要输出任何解释文字。"""


def resolve_target_platform(platform: str = "react", user_hint: str = "") -> str:
    """规范化目标平台参数：`react` | `harmony` | `all`（支持 `auto` 按提示词自动推断）。"""
    cleaned = (platform or "").strip().lower()
    if cleaned in ("harmony", "harmonyos", "arkts", "arkui", "ohos", "hm"):
        return "harmony"
    if cleaned in ("react", "h5", "web"):
        return "react"
    if cleaned == "all":
        return "all"
    if cleaned == "auto":
        hint_low = (user_hint or "").lower()
        if any(k in hint_low for k in ("鸿蒙", "harmony", "arkts", "arkui", "ets", "uikit", "ohos")):
            return "harmony"
        return "react"
    return "react"


def _call_kb_search(
    kb_search_fn: Callable[..., list[str]] | None,
    query: str,
    top_k: int,
    platform: str,
) -> list[str]:
    if kb_search_fn is None:
        return []
    try:
        return kb_search_fn(query, top_k, platform)  # type: ignore[misc]
    except TypeError:
        return kb_search_fn(query, top_k)  # type: ignore[misc]

DECOMPOSE_SYSTEM_PROMPT = """你是资深移动端 UI 设计稿审查专家。
请扫描用户提供的移动端原型图/设计稿截图，识别出页面中**所有清晰可见、独立的 UI 组件/功能区域**，供后续与公司 React 组件库逐一匹配。

要求：
1. 按从上到下、从外到内的顺序拆解（例如：顶部导航栏、状态提示栏、输入框、开关、步进器、徽标、各类按钮、底部操作面板、确认对话框、抽屉、选择器、付款弹窗、数字键盘、加载更多条等）。
2. 如果页面中有浮层/弹窗（如 Dialog / ActionSheet / Drawer / PaymentPopup），请既把弹窗主体作为一个区域，也可以把弹窗内独立且明显的关键操作按钮拆出来（除非它已完全属于该弹窗组件的内置标准按钮）。
3. 对于明显属于纯业务定制的内容区（如 Banner 海报图、商品图文卡片、图表），也可以列出并把 `preliminary_candidates` 留空，以便报告明确告知研发“建议自研”。
4. `bbox_1000` 必须是 `[x1, y1, x2, y2]` 四个整数（范围 0~1000，左上角为 `[0, 0]`，右下角为 `[1000, 1000]`），准确框住该控件主体。
5. 参考提供的组件库目录，给每个区域填 0~3 个最可能匹配的 `preliminary_candidates`（必须使用目录里给出的精确 `component_id`）。
6. 只输出合法 JSON，不要输出任何额外文字。"""

VERIFY_SYSTEM_PROMPT = """你是严谨的前端组件库选型核验专家。
你会收到：
1) 一张标有红框的原型整页上下文图 + 一张红框放大裁剪图；
2) 1~3 个候选组件的结构化文档（含完整 Props API 表格）和它们的真实示例截图。

核验原则：
1. **看可见结构，不迷信文字名字**：重点对比轮廓形状、填充/描边形态、内外层级、图标与文字排布、弹层位置（居中弹窗 vs 底部抽屉/面板 vs 顶部导航）。允许业务文案、品牌主色和轻微尺寸缩放差异。
2. **宁缺毋滥**：如果所有候选组件与原型区域的可见结构或核心交互明显不符，必须返回 `"reuse_decision": "custom_build"` 且 `matched_component_id` 为空字符串，绝不强行推荐错误组件！
3. **Props 严格忠于文档**：`recommended_props` 中的每一个 `prop` 必须真实存在于所选组件的 Props API 表格中（或其说明明确允许透传的 DOM/React 属性如 `className`、`style`、`onClick`、`children`），严禁编造文档里没有的 Prop 名！
4. `jsx_snippet` 给出简洁、可直接复制到 React 项目的 TSX 用法示例（包含该组件正确的 `import` 语句和经过核验的 Props）。
5. 只输出合法 JSON，不要输出任何解释文字。"""


def _encode_cv_image(img: np.ndarray, *, max_edge: int = 1280, quality: int = 88) -> str:
    """将 OpenCV BGR 图像按需等比缩放后编码为 data URL（减小 VLM 传输体积）。"""
    h, w = img.shape[:2]
    scale = min(1.0, float(max_edge) / float(max(h, w, 1)))
    if scale < 1.0:
        resized = cv2.resize(img, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
    else:
        resized = img
    ok, buf = cv2.imencode(".jpg", resized, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        ok, buf = cv2.imencode(".png", resized)
        mime = "image/png"
    else:
        mime = "image/jpeg"
    b64 = base64.b64encode(buf.tobytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _encode_file_image(path: Path, *, max_edge: int = 768) -> str | None:
    raw = path.read_bytes()
    img = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return None
    return _encode_cv_image(img, max_edge=max_edge, quality=88)


def load_prototype_image(
    *,
    image_path: str | Path | None = None,
    image_bytes: bytes | None = None,
    image_base64: str | None = None,
) -> tuple[np.ndarray, bytes]:
    """统一读取本地路径、原始字节或 Base64/DataURL 格式的原型图，返回 (BGR 图像, 规范 PNG 字节)。"""
    raw: bytes | None = None
    if image_bytes:
        raw = bytes(image_bytes)
    elif image_base64:
        cleaned = image_base64.strip()
        if cleaned.startswith("data:") and "," in cleaned:
            cleaned = cleaned.split(",", 1)[1]
        raw = base64.b64decode(cleaned)
    elif image_path:
        p = Path(image_path).expanduser()
        if not p.exists() or not p.is_file():
            raise FileNotFoundError(f"原型图片文件不存在：{p}")
        raw = p.read_bytes()
    else:
        raise ValueError("必须提供 image_path、image_bytes 或 image_base64 之一。")

    arr = np.frombuffer(raw, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None or img.shape[0] < 16 or img.shape[1] < 16:
        raise ValueError("无法解析图片内容，请提供有效的 PNG / JPG / WebP 原型截图。")
    ok, png_buf = cv2.imencode(".png", img)
    if not ok:
        raise ValueError("图片转码 PNG 失败。")
    return img, png_buf.tobytes()


def _sanitize_bbox_1000(raw_bbox: Any) -> list[int]:
    if not isinstance(raw_bbox, (list, tuple)) or len(raw_bbox) != 4:
        return []
    try:
        vals = [int(round(float(v))) for v in raw_bbox]
    except Exception:
        return []
    x1, y1, x2, y2 = vals
    # 若模型误用 0..1 浮点坐标，自动放大到 0..1000
    if max(abs(x1), abs(y1), abs(x2), abs(y2)) <= 1:
        try:
            vals = [int(round(float(v) * 1000)) for v in raw_bbox]
            x1, y1, x2, y2 = vals
        except Exception:
            return []
    x1 = max(0, min(999, x1))
    y1 = max(0, min(999, y1))
    x2 = max(x1 + 1, min(1000, x2))
    y2 = max(y1 + 1, min(1000, y2))
    if (x2 - x1) < 10 or (y2 - y1) < 8:
        return []
    return [x1, y1, x2, y2]


def _crop_region(
    img: np.ndarray,
    bbox_1000: list[int],
    *,
    pad_ratio: float = 0.08,
) -> np.ndarray | None:
    if len(bbox_1000) != 4:
        return None
    h, w = img.shape[:2]
    x1 = int(round(bbox_1000[0] / 1000.0 * w))
    y1 = int(round(bbox_1000[1] / 1000.0 * h))
    x2 = int(round(bbox_1000[2] / 1000.0 * w))
    y2 = int(round(bbox_1000[3] / 1000.0 * h))
    bw = max(1, x2 - x1)
    bh = max(1, y2 - y1)
    pad_x = max(8, int(round(bw * pad_ratio)))
    pad_y = max(8, int(round(bh * pad_ratio)))
    cx1 = max(0, x1 - pad_x)
    cy1 = max(0, y1 - pad_y)
    cx2 = min(w, x2 + pad_x)
    cy2 = min(h, y2 + pad_y)
    if cx2 - cx1 < 12 or cy2 - cy1 < 12:
        return None
    return img[cy1:cy2, cx1:cx2]


def _draw_region_highlight(img: np.ndarray, bbox_1000: list[int]) -> np.ndarray:
    annotated = img.copy()
    if len(bbox_1000) != 4:
        return annotated
    h, w = annotated.shape[:2]
    x1 = max(0, min(w - 1, int(round(bbox_1000[0] / 1000.0 * w))))
    y1 = max(0, min(h - 1, int(round(bbox_1000[1] / 1000.0 * h))))
    x2 = max(x1 + 1, min(w, int(round(bbox_1000[2] / 1000.0 * w))))
    y2 = max(y1 + 1, min(h, int(round(bbox_1000[3] / 1000.0 * h))))
    thickness = max(3, int(round(max(w, h) / 260.0)))
    cv2.rectangle(annotated, (x1, y1), (x2, y2), (38, 38, 235), thickness)  # BGR 鲜红框
    return annotated


def _component_allows_dom_passthrough(spec: ComponentSpec) -> bool:
    blob = " ".join(spec.extra_notes + [spec.overview]).lower()
    return any(k in blob for k in ("所有 props", "div", "透传", "html", "onmousedown", "onclick"))


def _validate_recommended_props(
    raw_props: Any,
    spec: ComponentSpec,
) -> tuple[list[RecommendedProp], list[str]]:
    """根据抓取到的真实组件 API 表格校验模型输出的 Props，拦截幻觉字段。"""
    if not isinstance(raw_props, list):
        return [], []
    doc_props = spec.prop_names()
    doc_props_lower = {p.lower(): p for p in doc_props}
    if spec.platform == "harmony":
        allows_dom = False
        allowed_passthrough = set(_ARKUI_COMMON_ATTRS)
    else:
        allows_dom = _component_allows_dom_passthrough(spec)
        allowed_passthrough = set(_REACT_COMMON_PROPS)
        if allows_dom:
            allowed_passthrough |= _DOM_EVENT_PROPS

    verified: list[RecommendedProp] = []
    removed: list[str] = []
    seen: set[str] = set()

    for item in raw_props:
        if not isinstance(item, dict):
            continue
        raw_name = str(item.get("prop") or item.get("name") or "").strip()
        if not raw_name:
            continue
        value = str(item.get("value") if item.get("value") is not None else "").strip()
        reason = str(item.get("reason") or "").strip()

        if raw_name in doc_props or raw_name.lower() in doc_props_lower:
            canonical = doc_props_lower.get(raw_name.lower(), raw_name)
            if canonical in seen:
                continue
            seen.add(canonical)
            verified.append(
                RecommendedProp(prop=canonical, value=value, reason=reason, verified_in_docs=True)
            )
        elif raw_name in allowed_passthrough or (allows_dom and raw_name.startswith(("on", "data-", "aria-"))):
            if raw_name in seen:
                continue
            seen.add(raw_name)
            verified.append(
                RecommendedProp(prop=raw_name, value=value, reason=reason, verified_in_docs=False)
            )
        else:
            if raw_name not in removed:
                removed.append(raw_name)

    return verified, removed


def _format_candidate_context(spec: ComponentSpec) -> str:
    """为 Step 3 核验构造精炼但完整的候选组件文档卡片（含真实 Props 表格）。"""
    is_harmony = spec.platform == "harmony"
    code_fence = "arkts" if is_harmony else "tsx"
    lines = [
        f"### 候选组件 `{spec.component_id}` — {spec.display_title}",
        f"- 平台: {'HarmonyOS ArkUI (ArkTS)' if is_harmony else 'React H5'} | 导出名: `{spec.name}` | 模块/包: `{spec.package_name}` | 导入: `{spec.import_statement}`",
        f"- 形态: {'浮层/弹窗类组件' if spec.is_overlay else '常规内嵌组件'}",
        f"- 简介: {spec.overview or '无'}",
    ]
    if spec.visual_summary:
        lines.append(f"- 视觉特征: {spec.visual_summary}")
    if spec.props:
        lines.append("- 源码/文档 API Props 表格（仅允许从此表选用 Prop）：")
        for p in spec.props[:40]:
            lines.append(f"  - `{p.name}` | 类型: `{p.type}` | 默认: `{p.default or '--'}` | 说明: {p.description}")
    if spec.extra_notes:
        lines.append("- 补充说明: " + " ; ".join(spec.extra_notes[:4]))
    # 附带 1~2 个简短示例源码片段，帮助准确书写代码
    code_demos = [d for d in spec.demos if d.code][:2]
    if code_demos:
        lines.append("- 代表调用示例：")
        for d in code_demos:
            snippet = d.code.strip()[:450]
            lines.append(f"  [{d.title}]\n  ```{code_fence}\n  {snippet}\n  ```")
    return "\n".join(lines)


def _salvage_regions_from_truncated_json(raw: str) -> list[dict[str, Any]]:
    """当视觉模型输出因长度被截断导致整体 JSON 不合法时，尽力抢救已闭合的 region 对象。"""
    marker = '"regions"'
    pos = (raw or "").find(marker)
    if pos == -1:
        return []
    arr_start = raw.find("[", pos)
    if arr_start == -1:
        return []
    salvaged: list[dict[str, Any]] = []
    depth = 0
    obj_start = -1
    in_str = False
    esc = False
    for idx in range(arr_start + 1, len(raw)):
        ch = raw[idx]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
            continue
        if ch == "{":
            if depth == 0:
                obj_start = idx
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and obj_start != -1:
                snippet = raw[obj_start : idx + 1]
                try:
                    obj = json.loads(snippet)
                    if isinstance(obj, dict) and (obj.get("name") or obj.get("bbox_1000")):
                        salvaged.append(obj)
                except Exception:
                    pass
                obj_start = -1
    return salvaged


def _decompose_prototype(
    client: Any,
    model: str,
    img: np.ndarray,
    catalog: CatalogSnapshot,
    *,
    platform: str = "react",
    user_hint: str = "",
    max_regions: int = 10,
) -> tuple[list[PrototypeRegion], str, str]:
    """Step 1：VLM 判别页面形态（H5 vs 鸿蒙原生）并拆解 UI 区域清单与归一化边界框。"""
    is_harmony = platform == "harmony"
    catalog_lines = [c.compact_catalog_line() for c in catalog.components]
    hint_block = f"\n用户额外关注重点：{user_hint.strip()}\n" if user_hint.strip() else ""
    sample_id = catalog.components[0].component_id if catalog.components else (
        "harmony-uikit/my-button" if is_harmony else "react-components/button"
    )
    lib_label = "公司鸿蒙原生 ArkUI 组件库（common/uikit + common/sdk）" if is_harmony else "公司 H5 React 组件库"
    prompt_text = (
        f"请先判断下方移动端设计稿/截图的页面形态是【H5 Web 页面 (`h5_web`)】、【鸿蒙原生页面 (`harmony_native`)】还是【通用移动端原型 (`mobile_generic`)】，"
        f"再拆解出最多 {max_regions} 个主要 UI 组件/交互区域。{hint_block}\n"
        f"可用{lib_label}目录（`component_id | 组件名 | 外观与用途 | 别名`）：\n"
        + "\n".join(f"- {line}" for line in catalog_lines)
        + "\n\n请返回如下 JSON 结构：\n"
        '{\n'
        '  "detected_page_type": "h5_web | harmony_native | mobile_generic",\n'
        '  "page_type_reason": "一句话说明为何判定为 H5 Web / 鸿蒙原生 / 通用原型（结合状态栏、标题栏、弹窗、滚轮、WebView 特征）",\n'
        '  "page_summary": "一句话概述原型页面",\n'
        '  "regions": [\n'
        '    {\n'
        '      "region_id": "R1",\n'
        '      "name": "控件或区域名称（简短中文）",\n'
        '      "ui_type": "button|navigation|input|switch|stepper|badge|dialog|action_sheet|drawer|toast|picker|popup|keyboard|load_more|status_alert|shimmer|refresh|rich_text|image|other",\n'
        '      "visible_text": "该区域可见文案",\n'
        '      "visual_description": "客观描述轮廓、颜色填充/描边、排布、位置、图标与层级",\n'
        '      "bbox_1000": [x1, y1, x2, y2],\n'
        f'      "preliminary_candidates": ["{sample_id}"]\n'
        '    }\n'
        '  ]\n'
        '}'
    )

    sys_prompt = HARMONY_DECOMPOSE_SYSTEM_PROMPT if is_harmony else DECOMPOSE_SYSTEM_PROMPT
    raw_regions: list[Any] = []
    detected_page_type = "unknown"
    page_type_reason = ""
    for attempt, edge in enumerate((1024, 860), start=1):
        proto_data_url = _encode_cv_image(img, max_edge=edge, quality=85)
        extra_note = (
            ""
            if attempt == 1
            else "\n注意：直接输出完整紧凑 JSON，不要附加多余思考文字，确保 regions 数组完整闭合。"
        )
        resp = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": sys_prompt},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt_text + extra_note},
                        {"type": "image_url", "image_url": {"url": proto_data_url}},
                    ],
                },
            ],
            max_tokens=4096,
            temperature=0.1,
        )
        raw_content = resp.choices[0].message.content or ""
        parsed = _parse_json_object(raw_content)
        raw_pt = str(parsed.get("detected_page_type") or "").strip().lower()
        if raw_pt in ("h5_web", "harmony_native", "mobile_generic"):
            detected_page_type = raw_pt
        if parsed.get("page_type_reason"):
            page_type_reason = str(parsed.get("page_type_reason") or "").strip()[:240]
        cand_regions = parsed.get("regions") if isinstance(parsed.get("regions"), list) else []
        if not cand_regions and raw_content:
            cand_regions = _salvage_regions_from_truncated_json(raw_content)
        if cand_regions:
            raw_regions = cand_regions
            break

    valid_ids = {c.component_id for c in catalog.components}
    regions: list[PrototypeRegion] = []
    for idx, item in enumerate(raw_regions[:max_regions], start=1):
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or f"区域 {idx}").strip()
        rid = re.sub(r"[^a-zA-Z0-9_-]", "", str(item.get("region_id") or f"R{idx}")) or f"R{idx}"
        bbox = _sanitize_bbox_1000(item.get("bbox_1000"))
        prelim: list[str] = []
        for cand in item.get("preliminary_candidates") or []:
            cs = str(cand).strip()
            if cs in valid_ids and cs not in prelim:
                prelim.append(cs)
            else:
                found = catalog.get(cs)
                if found and found.component_id not in prelim:
                    prelim.append(found.component_id)
        regions.append(
            PrototypeRegion(
                region_id=rid,
                name=name,
                ui_type=str(item.get("ui_type") or "other").strip(),
                visible_text=str(item.get("visible_text") or "").strip(),
                visual_description=str(item.get("visual_description") or "").strip(),
                bbox_1000=bbox,
                preliminary_candidates=prelim[:3],
            )
        )
    return regions, detected_page_type, page_type_reason


def _recall_candidates_for_region(
    region: PrototypeRegion,
    store: ComponentCatalogStore,
    catalog: CatalogSnapshot,
    *,
    platform: str = "react",
    kb_search_fn: Callable[..., list[str]] | None = None,
    top_k: int = 3,
) -> list[tuple[ComponentSpec, float, list[str]]]:
    """Step 2：融合 VLM 路由 + dev_kb 混合检索 + 本地词法同义词检索，召回 Top-K 候选。"""
    scores: dict[str, float] = {}
    sources: dict[str, list[str]] = {}
    by_id = {c.component_id: c for c in catalog.components}

    def _add(cid: str, delta: float, src: str) -> None:
        if cid not in by_id:
            return
        scores[cid] = scores.get(cid, 0.0) + delta
        sources.setdefault(cid, [])
        if src not in sources[cid]:
            sources[cid].append(src)

    # 通道 1：VLM Step 1 目录路由候选
    for rank, cid in enumerate(region.preliminary_candidates):
        _add(cid, max(1.5, 4.2 - rank * 1.0), "vlm_route")

    query = " ".join(
        p for p in (region.name, region.ui_type, region.visual_description, region.visible_text) if p
    )

    # 通道 2：dev_kb 混合检索（Milvus 向量 + BM25），可选注入
    if kb_search_fn is not None and query.strip():
        try:
            kb_cids = _call_kb_search(kb_search_fn, query, 5, platform)
            for rank, raw_id in enumerate(kb_cids or []):
                comp = by_id.get(raw_id) or catalog.get(raw_id)
                if comp and comp.component_id in by_id:
                    _add(comp.component_id, max(1.0, 3.6 - rank * 0.6), "dev_kb_hybrid")
        except Exception:
            pass

    # 通道 3：本地同义词/视觉特征/Props 关键词打分
    local_hits = store.search_local(query, top_k=5, platform=platform, catalog=catalog)
    if local_hits:
        top_score = max(local_hits[0][1], 1.0)
        for comp, raw_s in local_hits:
            norm = (raw_s / top_score) * 3.0
            if norm >= 0.6:
                _add(comp.component_id, norm, "catalog_lexical")

    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    return [(by_id[cid], round(sc, 3), sources[cid]) for cid, sc in ranked[:top_k]]


def _verify_and_map_region(
    client: Any,
    model: str,
    full_img: np.ndarray,
    region: PrototypeRegion,
    crop_img: np.ndarray | None,
    candidates: list[tuple[ComponentSpec, float, list[str]]],
    store: ComponentCatalogStore,
    *,
    platform: str = "react",
    verify_visual: bool = True,
) -> RegionMatch:
    """Step 3：图对图视觉核验 + 严格对照文档 API 表生成 Props 建议与 TSX 代码。"""
    if not candidates:
        return RegionMatch(
            region=region,
            reuse_decision="custom_build",
            confidence="medium",
            visual_match_reason="未在当前组件库中召回相似组件，建议按设计稿自定义开发。",
        )

    cand_map = {spec.component_id: spec for spec, _, _ in candidates}
    base_checks = {
        spec.component_id: CandidateCheck(
            component_id=spec.component_id,
            name=spec.name,
            package_name=spec.package_name,
            recall_score=sc,
            recall_sources=srcs,
        )
        for spec, sc, srcs in candidates
    }

    content: list[dict[str, Any]] = [
        {
            "type": "text",
            "text": (
                f"## 待核验原型区域：{region.region_id} · {region.name}\n"
                f"- 类型：{region.ui_type}\n"
                f"- 原型文案：{region.visible_text or '无'}\n"
                f"- 原型外观描述：{region.visual_description or '无'}\n"
                f"- 归一化位置：{region.bbox_1000}\n\n"
                "请仔细对比下方原型区域（整页红框位置 + 局部放大图）与各候选组件的文档 Props 及真实示例截图，"
                "判断是否可复用并输出严格核验后的 JSON。"
            ),
        }
    ]

    # 附带红框标记的整页缩略图，保留位置上下文
    highlighted = _draw_region_highlight(full_img, region.bbox_1000)
    content.append({"type": "text", "text": "【图 A：原型整页上下文（红框为当前目标区域）】"})
    content.append({"type": "image_url", "image_url": {"url": _encode_cv_image(highlighted, max_edge=560)}})

    if crop_img is not None:
        content.append({"type": "text", "text": "【图 B：目标原型区域局部放大图】"})
        content.append({"type": "image_url", "image_url": {"url": _encode_cv_image(crop_img, max_edge=640)}})

    for idx, (spec, _, _) in enumerate(candidates, start=1):
        content.append({"type": "text", "text": f"\n--- 候选 {idx} ---\n" + _format_candidate_context(spec)})
        if verify_visual:
            reps = spec.representative_screenshots(limit=2)
            for shot in reps:
                abs_p = store.resolve_asset_path(shot.rel_path)
                if not abs_p:
                    continue
                url = _encode_file_image(abs_p, max_edge=640)
                if url:
                    content.append(
                        {
                            "type": "text",
                            "text": f"候选 `{spec.component_id}` 示例图（{shot.label or shot.screenshot_id}）",
                        }
                    )
                    content.append({"type": "image_url", "image_url": {"url": url}})

    is_harmony = platform == "harmony"
    snippet_instruction = (
        "含 `import { ... } from 'uikit'` 或 `'sdk'` 的可复制 HarmonyOS ArkTS 声明式代码片段（custom_build 时留空）"
        if is_harmony
        else "含 import 语句的可复制 TSX 片段（custom_build 时留空）"
    )
    customize_instruction = (
        "若需 ArkUI 链式修饰符、@State/$var 绑定、$r('app.color.dm_*') 深色适配或存在能力缺口请说明，否则留空"
        if is_harmony
        else "若需 style/className/children 调整或存在能力缺口请说明，否则留空"
    )
    content.append(
        {
            "type": "text",
            "text": (
                "\n请输出严格 JSON：\n"
                "{\n"
                '  "reuse_decision": "direct_reuse | reuse_with_customization | custom_build",\n'
                '  "confidence": "high | medium | low",\n'
                '  "matched_component_id": "若可复用填精确 component_id，否则留空字符串",\n'
                '  "visual_match_reason": "简述结构对比依据（为何匹配或不匹配）",\n'
                f'  "customization_notes": "{customize_instruction}",\n'
                '  "recommended_props": [\n'
                '    {"prop": "必须来自该组件 API 表的真实属性名", "value": "推荐值", "reason": "对应原型哪个视觉/交互特征"}\n'
                '  ],\n'
                f'  "jsx_snippet": "{snippet_instruction}",\n'
                '  "candidate_evaluations": [\n'
                '    {"component_id": "...", "visual_status": "match|partial|mismatch|uncertain", "visual_reason": "简短依据"}\n'
                '  ]\n'
                "}"
            ),
        }
    )

    sys_prompt = HARMONY_VERIFY_SYSTEM_PROMPT if is_harmony else VERIFY_SYSTEM_PROMPT
    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": content},
        ],
        max_tokens=6144,
        temperature=0.1,
    )
    parsed = _parse_json_object(resp.choices[0].message.content or "")

    # 填充候选逐项核验结果
    for ev in parsed.get("candidate_evaluations") or []:
        if not isinstance(ev, dict):
            continue
        cid = str(ev.get("component_id") or "").strip()
        if cid in base_checks:
            status = str(ev.get("visual_status") or "uncertain").strip()
            if status not in ("match", "partial", "mismatch", "uncertain", "skipped"):
                status = "uncertain"
            base_checks[cid].visual_status = status  # type: ignore[assignment]
            base_checks[cid].visual_reason = str(ev.get("visual_reason") or "").strip()[:300]
            base_checks[cid].matched_screenshots = [
                s.rel_path for s in cand_map[cid].representative_screenshots(limit=2)
            ]

    decision = str(parsed.get("reuse_decision") or "custom_build").strip()
    if decision not in ("direct_reuse", "reuse_with_customization", "custom_build"):
        decision = "custom_build"
    confidence = str(parsed.get("confidence") or "medium").strip()
    if confidence not in ("high", "medium", "low"):
        confidence = "medium"

    matched_id = str(parsed.get("matched_component_id") or "").strip()
    matched_spec = cand_map.get(matched_id)
    if decision != "custom_build" and matched_spec is None:
        # 兜底：按组件名查找候选
        for spec in cand_map.values():
            if spec.name.lower() == matched_id.lower() or spec.slug.lower() == matched_id.lower():
                matched_spec = spec
                matched_id = spec.component_id
                break
        if matched_spec is None:
            decision = "custom_build"
            matched_id = ""

    if decision == "custom_build" or matched_spec is None:
        return RegionMatch(
            region=region,
            reuse_decision="custom_build",
            confidence=confidence,  # type: ignore[arg-type]
            visual_match_reason=str(parsed.get("visual_match_reason") or "候选组件与该原型区域结构不符，建议自研。").strip(),
            customization_notes=str(parsed.get("customization_notes") or "").strip(),
            candidates_checked=list(base_checks.values()),
        )

    verified_props, removed_props = _validate_recommended_props(parsed.get("recommended_props"), matched_spec)
    matched_shots = [s.rel_path for s in matched_spec.representative_screenshots(limit=2)]

    return RegionMatch(
        region=region,
        reuse_decision=decision,  # type: ignore[arg-type]
        confidence=confidence,  # type: ignore[arg-type]
        matched_component_id=matched_spec.component_id,
        matched_component_name=matched_spec.name,
        matched_display_title=matched_spec.display_title,
        package_name=matched_spec.package_name,
        import_statement=matched_spec.import_statement,
        doc_url=matched_spec.doc_url,
        visual_match_reason=str(parsed.get("visual_match_reason") or "").strip(),
        customization_notes=str(parsed.get("customization_notes") or "").strip(),
        recommended_props=verified_props,
        unverified_props_removed=removed_props,
        jsx_snippet=str(parsed.get("jsx_snippet") or "").strip(),
        matched_screenshots=matched_shots,
        candidates_checked=list(base_checks.values()),
    )


def match_prototype_image(
    *,
    image_path: str | Path | None = None,
    image_bytes: bytes | None = None,
    image_base64: str | None = None,
    store: ComponentCatalogStore | None = None,
    platform: str = "react",
    user_hint: str = "",
    max_regions: int = 10,
    verify_visual: bool = True,
    kb_search_fn: Callable[..., list[str]] | None = None,
    vision_client: Any = None,
    vision_model: str = "",
    max_workers: int = 4,
) -> PrototypeMatchReport:
    """端到端原型图组件复用识别：页面端别判别 → 拆区裁剪 → 独立端组件召回 → 视觉复核与 Props 映射（H5 与鸿蒙物理隔离）。"""
    resolved_platform = resolve_target_platform(platform, user_hint)
    if resolved_platform not in ("react", "harmony"):
        resolved_platform = "react"
    target_store = store or ComponentCatalogStore(platform=resolved_platform)
    full_catalog = target_store.load_catalog()
    scoped_components = [c for c in full_catalog.components if c.platform == resolved_platform]

    if not scoped_components:
        if resolved_platform == "harmony":
            raise RuntimeError(
                f"鸿蒙组件库索引为空（目录：{target_store.root}）。请先运行 `harmony_sync` 或调用 `sync_harmony_ui_components` 入库。"
            )
        raise RuntimeError(
            f"H5 组件库索引为空（目录：{target_store.root}）。请先运行 `sync_ui_components` 抓取 React 组件站后再识别原型图。"
        )
    catalog = full_catalog.model_copy(update={"components": scoped_components})

    resolved_model, resolved_base_url, resolved_api_key = resolve_vision_config()
    model = vision_model or resolved_model
    if not model or (vision_client is None and not resolved_api_key):
        raise RuntimeError("未配置支持图像输入的视觉模型（请在 .env 中配置 OPENAI_API_KEY / OPENAI_DEFAULT_MODEL）。")

    img, png_bytes = load_prototype_image(
        image_path=image_path,
        image_bytes=image_bytes,
        image_base64=image_base64,
    )
    h, w = img.shape[:2]
    run_id = f"run_{uuid.uuid4().hex[:10]}"
    run_dir = target_store.match_runs_dir / run_id
    regions_dir = run_dir / "regions"
    regions_dir.mkdir(parents=True, exist_ok=True)

    proto_rel = f"match_runs/{run_id}/prototype.png"
    (target_store.root / proto_rel).write_bytes(png_bytes)

    safe_max_regions = max(1, min(int(max_regions), 16))
    own_client = vision_client is None
    client = vision_client or OpenAI(
        base_url=resolved_base_url,
        api_key=resolved_api_key,
        timeout=90,
        max_retries=1,
    )

    warnings: list[str] = []
    detected_page_type = "unknown"
    page_type_reason = ""
    try:
        # Step 1：VLM 判别页面端别并拆解原型图 UI 区域
        regions, detected_page_type, page_type_reason = _decompose_prototype(
            client=client,
            model=model,
            img=img,
            catalog=catalog,
            platform=resolved_platform,
            user_hint=user_hint,
            max_regions=safe_max_regions,
        )
        # 端别错配预警：提醒用户区分 H5 页面与鸿蒙原生页面
        if resolved_platform == "react" and detected_page_type == "harmony_native":
            warnings.append(
                f"页面形态判别偏向【鸿蒙原生页面】（{page_type_reason or '含原生导航/弹窗特征'}），当前按 H5 React 组件库分析；如需鸿蒙 ArkTS 复用方案请切换至「📱 鸿蒙原生页面」分析。"
            )
        elif resolved_platform == "harmony" and detected_page_type == "h5_web":
            warnings.append(
                f"页面形态判别偏向【H5 Web 页面】（{page_type_reason or '含 H5 网页特征'}），当前按鸿蒙原生组件库分析；如需 React TSX 复用方案请切换至「🌐 H5 页面」分析。"
            )

        # 为每个区域裁图落盘
        region_crops: dict[str, np.ndarray | None] = {}
        for r in regions:
            crop = _crop_region(img, r.bbox_1000)
            region_crops[r.region_id] = crop
            if crop is not None:
                ok, crop_buf = cv2.imencode(".png", crop)
                if ok:
                    crop_rel = f"match_runs/{run_id}/regions/{r.region_id}.png"
                    (target_store.root / crop_rel).write_bytes(crop_buf.tobytes())
                    r.crop_rel_path = crop_rel

        # Step 2：为每个区域混合召回候选组件
        region_candidates = {
            r.region_id: _recall_candidates_for_region(
                r,
                store=target_store,
                catalog=catalog,
                platform=resolved_platform,
                kb_search_fn=kb_search_fn,
                top_k=3,
            )
            for r in regions
        }

        # Step 3：并发执行视觉核验与 Props 精确映射
        matches_by_id: dict[str, RegionMatch] = {}
        workers = max(1, min(int(max_workers), len(regions) or 1))
        if workers == 1 or len(regions) <= 1:
            for r in regions:
                try:
                    matches_by_id[r.region_id] = _verify_and_map_region(
                        client=client,
                        model=model,
                        full_img=img,
                        region=r,
                        crop_img=region_crops.get(r.region_id),
                        candidates=region_candidates.get(r.region_id, []),
                        store=target_store,
                        platform=resolved_platform,
                        verify_visual=verify_visual,
                    )
                except Exception as exc:
                    warnings.append(f"区域 {r.region_id}({r.name}) 核验异常: {type(exc).__name__}: {exc}")
                    matches_by_id[r.region_id] = RegionMatch(
                        region=r,
                        reuse_decision="custom_build",
                        confidence="low",
                        visual_match_reason=f"核验过程发生异常：{exc}",
                    )
        else:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                future_map = {
                    pool.submit(
                        _verify_and_map_region,
                        client,
                        model,
                        img,
                        r,
                        region_crops.get(r.region_id),
                        region_candidates.get(r.region_id, []),
                        target_store,
                        platform=resolved_platform,
                        verify_visual=verify_visual,
                    ): r
                    for r in regions
                }
                for fut in as_completed(future_map):
                    r = future_map[fut]
                    try:
                        matches_by_id[r.region_id] = fut.result()
                    except Exception as exc:
                        warnings.append(f"区域 {r.region_id}({r.name}) 核验异常: {type(exc).__name__}: {exc}")
                        matches_by_id[r.region_id] = RegionMatch(
                            region=r,
                            reuse_decision="custom_build",
                            confidence="low",
                            visual_match_reason=f"核验过程发生异常：{exc}",
                        )

        ordered_matches = [matches_by_id[r.region_id] for r in regions if r.region_id in matches_by_id]
    finally:
        if own_client:
            try:
                client.close()
            except Exception:
                pass

    report = PrototypeMatchReport(
        run_id=run_id,
        platform=resolved_platform,
        detected_page_type=detected_page_type,  # type: ignore[arg-type]
        page_type_reason=page_type_reason,
        prototype_image_rel_path=proto_rel,
        prototype_width=int(w),
        prototype_height=int(h),
        user_hint=user_hint.strip(),
        vision_model=model,
        catalog_component_count=len(catalog.components),
        total_regions=len(ordered_matches),
        direct_reuse_count=sum(1 for m in ordered_matches if m.reuse_decision == "direct_reuse"),
        reuse_with_customization_count=sum(
            1 for m in ordered_matches if m.reuse_decision == "reuse_with_customization"
        ),
        custom_build_count=sum(1 for m in ordered_matches if m.reuse_decision == "custom_build"),
        matches=ordered_matches,
        warnings=warnings,
    )
    target_store.save_match_report(report)
    return report
