"""Playwright 自动化抓取器：采集 Meetyou Dumi 组件文档站（React Mobile + React MY）。

能力：
1. 自动从侧边栏发现目标板块（默认 `react-components` 17 个 + `react-my` 8 个）的所有组件路由；
2. 提取每页完整信息：组件名、NPM 包名、import 语句、概述、所有 Demo 标题/说明/展开的源码、完整 API/Props 表格与补充说明；
3. 打开同源手机模拟器页面（`#/~demos/...`）以 2x 视网膜分辨率采集清晰示例截图：
   - 对常规组件按 `.my-demo-block` 逐块精准截图 + 整屏概览图；
   - 对浮层/弹窗/选择器/键盘类交互组件（Pop、Dialog、ActionSheet、Drawer、Toast、Picker、DatePicker、PaymentPopup、NumberKeyboard 等），自动点击触发按钮、等待弹层出现并用像素差异校验后截出真实弹出形态！
4. 可选调用视觉模型为每个组件生成标准化视觉外观特征与原型同义词（按 SHA-256 缓存，二次同步 0 费用）；
5. 导出结构化 Markdown 并支持通过回调同步写入 `dev_kb`（`kb_id="ui_components"`）。
"""

from __future__ import annotations

import base64
from collections.abc import Callable
import json
import os
from pathlib import Path
import re
import sys
import time
from typing import Any
from urllib.parse import urljoin

import cv2
from dotenv import load_dotenv
import numpy as np
from openai import OpenAI
from playwright.sync_api import Page, sync_playwright

from .models import (
    CatalogSnapshot,
    ComponentDemo,
    ComponentProp,
    ComponentScreenshot,
    ComponentSpec,
    SyncReport,
    utc_now_iso,
)
from .store import (
    ComponentCatalogStore,
    DEFAULT_DOCS_BASE_URL,
    sha256_bytes,
    sha256_text,
)

DEFAULT_SECTIONS: tuple[str, ...] = ("react-components", "react-my")

SECTION_META: dict[str, dict[str, str]] = {
    "react-components": {
        "label": "React Mobile",
        "default_package": "@meetyou/react-components",
    },
    "react-my": {
        "label": "React MY",
        "default_package": "@meetyou/react-my",
    },
}

# 非组件指引文档，自动跳过
NON_COMPONENT_SLUGS: set[str] = {
    "quick-start",
    "log",
    "global-config",
    "theme",
    "changelog",
    "introduce",
    "guide",
}

# 需要点击触发按钮才能看到真实弹层形态的组件 slug
OVERLAY_COMPONENT_SLUGS: set[str] = {
    "pop",
    "dialog",
    "action-sheet",
    "drawer",
    "toast",
    "picker",
    "date-picker",
    "payment-popup",
    "number-keyboard",
}

# 当动态发现异常时的兜底 25 组件清单
FALLBACK_ROUTES: dict[str, list[dict[str, str]]] = {
    "react-components": [
        {"category": "General", "slug": "button", "route": "#/react-components/general/button"},
        {"category": "Basic", "slug": "pop", "route": "#/react-components/basic/pop"},
        {"category": "Basic", "slug": "safe-area-bar", "route": "#/react-components/basic/safe-area-bar"},
        {"category": "Basic", "slug": "safe-area-bottom", "route": "#/react-components/basic/safe-area-bottom"},
        {"category": "Data", "slug": "badge", "route": "#/react-components/data/badge"},
        {"category": "Data", "slug": "date-picker", "route": "#/react-components/data/date-picker"},
        {"category": "Data", "slug": "date-picker-view", "route": "#/react-components/data/date-picker-view"},
        {"category": "Data", "slug": "input", "route": "#/react-components/data/input"},
        {"category": "Data", "slug": "picker", "route": "#/react-components/data/picker"},
        {"category": "Data", "slug": "picker-view", "route": "#/react-components/data/picker-view"},
        {"category": "Data", "slug": "stepper", "route": "#/react-components/data/stepper"},
        {"category": "Data", "slug": "switch", "route": "#/react-components/data/switch"},
        {"category": "Data", "slug": "textarea", "route": "#/react-components/data/textarea"},
        {"category": "Feedback", "slug": "action-sheet", "route": "#/react-components/feedback/action-sheet"},
        {"category": "Feedback", "slug": "dialog", "route": "#/react-components/feedback/dialog"},
        {"category": "Feedback", "slug": "drawer", "route": "#/react-components/feedback/drawer"},
        {"category": "Feedback", "slug": "toast", "route": "#/react-components/feedback/toast"},
    ],
    "react-my": [
        {"category": "General", "slug": "status-alert", "route": "#/react-my/general/status-alert"},
        {"category": "General", "slug": "legacy-status-alert", "route": "#/react-my/general/legacy-status-alert"},
        {"category": "General", "slug": "nav-bar", "route": "#/react-my/general/nav-bar"},
        {"category": "General", "slug": "number-keyboard", "route": "#/react-my/general/number-keyboard"},
        {"category": "Business", "slug": "subscription-button", "route": "#/react-my/business/subscription-button"},
        {"category": "Business", "slug": "payment-popup", "route": "#/react-my/business/payment-popup"},
        {"category": "Business", "slug": "load-more", "route": "#/react-my/business/load-more"},
        {"category": "Business", "slug": "load-more-layout", "route": "#/react-my/business/load-more-layout"},
    ],
}

_IMPORT_RE = re.compile(
    r"import\s+\{([^}]+)\}\s+from\s+['\"](@meetyou/[^'\"]+|[^'\"]+)['\"]",
    re.MULTILINE,
)


def resolve_vision_config() -> tuple[str, str | None, str | None]:
    """统一解析视觉多模态模型配置（优先专用环境变量，默认复用 OPENAI_*）。"""
    load_dotenv()
    model = (
        os.getenv("UI_COMPONENT_VISION_MODEL")
        or os.getenv("COMPONENT_VISION_MODEL")
        or os.getenv("OPENAI_DEFAULT_MODEL")
        or ""
    ).strip()
    base_url = (
        os.getenv("UI_COMPONENT_VISION_BASE_URL")
        or os.getenv("COMPONENT_VISION_BASE_URL")
        or os.getenv("OPENAI_BASE_URL")
        or None
    )
    api_key = (
        os.getenv("UI_COMPONENT_VISION_API_KEY")
        or os.getenv("COMPONENT_VISION_API_KEY")
        or os.getenv("OPENAI_API_KEY")
        or None
    )
    return model, base_url, api_key


def slug_to_pascal(slug: str) -> str:
    return "".join(part.capitalize() for part in re.split(r"[-_]+", slug) if part)


def _png_dimensions(png_bytes: bytes) -> tuple[int, int]:
    arr = np.frombuffer(png_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        return 0, 0
    h, w = img.shape[:2]
    return int(w), int(h)


def _image_diff_ratio(before_bytes: bytes, after_bytes: bytes) -> float:
    """计算两张同尺寸 PNG 像素变化的比例（0.0 ~ 1.0），用于判断点击是否弹出了浮层。"""
    a = cv2.imdecode(np.frombuffer(before_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
    b = cv2.imdecode(np.frombuffer(after_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
    if a is None or b is None or a.shape != b.shape:
        return 1.0
    diff = np.abs(a.astype(np.int16) - b.astype(np.int16)).max(axis=2)
    changed = int(np.count_nonzero(diff > 14))
    return changed / float(diff.size or 1)


def _is_mostly_blank(png_bytes: bytes) -> bool:
    img = cv2.imdecode(np.frombuffer(png_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None or img.shape[0] < 12 or img.shape[1] < 12:
        return True
    std = float(np.std(img))
    return std < 2.5


def _extract_import_info(
    demos: list[ComponentDemo],
    slug: str,
    default_package: str,
) -> tuple[str, str, str]:
    """从 Demo 源码里解析真实包名、组件导出名和 import 语句。"""
    guessed_name = slug_to_pascal(slug)
    best_pkg = default_package
    best_name = guessed_name
    for demo in demos:
        if not demo.code:
            continue
        for match in _IMPORT_RE.finditer(demo.code):
            symbols_raw = match.group(1)
            pkg = match.group(2).strip()
            if not pkg.startswith("@meetyou/") and "react" not in pkg:
                continue
            symbols = [s.strip().split(" as ")[0].strip() for s in symbols_raw.split(",") if s.strip()]
            for sym in symbols:
                if sym.lower() == guessed_name.lower():
                    best_pkg = pkg
                    best_name = sym
                    return best_pkg, best_name, f"import {{ {best_name} }} from '{best_pkg}';"
            if symbols and pkg.startswith("@meetyou/"):
                best_pkg = pkg
                # 选择最像组件名（PascalCase 且不是 Toast/Button 辅助组件除非自身就是）的符号
                for sym in symbols:
                    if sym and sym[0].isupper() and guessed_name.lower() in sym.lower():
                        best_name = sym
                        return best_pkg, best_name, f"import {{ {best_name} }} from '{best_pkg}';"
    return best_pkg, best_name, f"import {{ {best_name} }} from '{best_pkg}';"


def _discover_section_routes(page: Page, base_url: str, section: str) -> list[dict[str, str]]:
    """打开 Dumi 板块首页，从左侧导航树提取该板块全部组件路由。"""
    entry_url = f"{base_url}#/{section}"
    page.goto(entry_url, wait_until="domcontentloaded", timeout=30000)
    page.wait_for_selector(".__dumi-default-menu-list", timeout=15000)
    page.wait_for_timeout(500)

    raw_items = page.evaluate(
        """(section) => {
            const results = [];
            const seen = new Set();
            const menuRoot = document.querySelector('.__dumi-default-menu-list');
            if (!menuRoot) return results;

            const topItems = Array.from(menuRoot.children);
            for (const li of topItems) {
                const directLink = li.querySelector(':scope > a, :scope > span');
                const groupTitle = directLink ? (directLink.textContent || '').trim() : '';
                const subLinks = Array.from(li.querySelectorAll('ul:not([role="slug-list"]) a[href]'));
                if (subLinks.length > 0) {
                    for (const a of subLinks) {
                        if (a.closest('ul[role="slug-list"]')) continue;
                        const href = a.getAttribute('href') || '';
                        if (!href.includes(`#/${section}/`)) continue;
                        const rawHash = href.slice(href.indexOf('#'));
                        // 去掉页内二级锚点，如 #/react-my/business/subscription-button#api -> #/react-my/business/subscription-button
                        const hash = '#' + rawHash.slice(1).split('#')[0].split('?')[0];
                        if (seen.has(hash)) continue;
                        seen.add(hash);
                        results.push({
                            category: groupTitle,
                            route: hash,
                            label: (a.textContent || '').trim(),
                        });
                    }
                } else if (directLink && directLink.tagName === 'A') {
                    const href = directLink.getAttribute('href') || '';
                    if (!href.includes(`#/${section}/`)) continue;
                    const rawHash = href.slice(href.indexOf('#'));
                    const hash = '#' + rawHash.slice(1).split('#')[0].split('?')[0];
                    if (seen.has(hash)) continue;
                    seen.add(hash);
                    results.push({
                        category: '',
                        route: hash,
                        label: groupTitle,
                    });
                }
            }
            return results;
        }""",
        section,
    )

    parsed: list[dict[str, str]] = []
    seen_slugs: set[str] = set()
    for item in raw_items or []:
        raw_route = str(item.get("route") or "").strip()
        route = "#" + raw_route.lstrip("#").split("#", 1)[0].split("?", 1)[0]
        # 过滤仅含 2 段的顶层指引，如 #/react-components/quick-start
        parts = [p for p in route.lstrip("#/").split("/") if p]
        if len(parts) < 3:
            continue
        slug = parts[-1].strip().lower()
        if not slug or "#" in slug or slug in NON_COMPONENT_SLUGS or slug in seen_slugs:
            continue
        seen_slugs.add(slug)
        category = str(item.get("category") or parts[1].capitalize()).strip()
        parsed.append({"category": category, "slug": slug, "route": route})

    if parsed:
        return parsed
    return list(FALLBACK_ROUTES.get(section, []))


def _extract_doc_page(page: Page, doc_url: str) -> dict[str, Any]:
    """打开组件文档页（桌面端视口），展开所有 Demo 源码并解析标题、概述、Demo 与 API 表格。"""
    page.goto(doc_url, wait_until="domcontentloaded", timeout=30000)
    page.wait_for_selector("article .markdown", timeout=15000)
    page.wait_for_timeout(600)

    # 展开所有 .__dumi-default-previewer 的源码面板，确保提取完整 JSX/TSX 示例
    source_btns = page.locator(".__dumi-default-previewer button[role='source']")
    btn_count = source_btns.count()
    for i in range(btn_count):
        try:
            btn = source_btns.nth(i)
            # 仅在当前卡片还没展开 code-block 时点击
            card = btn.locator("xpath=ancestor::div[contains(@class,'__dumi-default-previewer')][1]")
            if card.locator(".__dumi-default-code-block").count() == 0:
                btn.click(timeout=2000)
        except Exception:
            continue
    if btn_count > 0:
        page.wait_for_timeout(300)

    data = page.evaluate(
        """() => {
            const art = document.querySelector('article');
            if (!art) return {};

            const clean = (s) => (s || '').replace(/\\u00a0/g, ' ').replace(/\\s+\\n/g, '\\n').trim();
            const headingText = (el) => {
                if (!el) return '';
                const clone = el.cloneNode(true);
                clone.querySelectorAll('a.anchor, svg').forEach(n => n.remove());
                return clean(clone.textContent);
            };

            // 扁平化 article 下所有直接节点：展开 .markdown 与 .__dumi-default-phone-previewer 内的子元素，保持原始文档顺序
            const flatNodes = [];
            for (const child of Array.from(art.children)) {
                if (child.classList.contains('markdown')) {
                    for (const sub of Array.from(child.children)) {
                        flatNodes.push(sub);
                    }
                } else if (child.classList.contains('__dumi-default-phone-previewer')) {
                    const prev = child.querySelector('.__dumi-default-previewer');
                    flatNodes.push(prev || child);
                } else {
                    flatNodes.push(child);
                }
            }

            let title = '';
            const overviewParts = [];
            const demos = [];
            const props = [];
            const extraNotes = [];
            let seenFirstSection = false;
            let currentHeading = '';
            let currentDescParts = [];
            let inApiZone = false;

            for (const el of flatNodes) {
                const tag = el.tagName;
                if (tag === 'H1' && !title) {
                    title = headingText(el);
                    continue;
                }

                if (['H2', 'H3', 'H4'].includes(tag)) {
                    seenFirstSection = true;
                    const text = headingText(el);
                    currentHeading = text;
                    currentDescParts = [];
                    if (/^(api|props|属性|参数|方法|事件|类型|返回值)/i.test(text) || text.toLowerCase().includes('props')) {
                        inApiZone = true;
                    }
                    continue;
                }

                if (
                    el.classList.contains('__dumi-default-previewer') ||
                    el.classList.contains('__dumi-default-phone-previewer')
                ) {
                    seenFirstSection = true;
                    const codeEl = el.querySelector('.__dumi-default-code-block pre, .__dumi-default-code-block code, pre');
                    const code = codeEl ? (codeEl.innerText || codeEl.textContent || '').trim() : '';
                    const descEl = el.querySelector('.__dumi-default-previewer-desc');
                    const metaTitle = clean(descEl?.getAttribute('data-title') || '');
                    const metaDesc = clean(descEl?.innerText || '');
                    demos.push({
                        index: demos.length + 1,
                        title: metaTitle || currentHeading || `示例 ${demos.length + 1}`,
                        description: [metaDesc, ...currentDescParts].filter(Boolean).join('\\n'),
                        code,
                    });
                    currentDescParts = [];
                    continue;
                }

                if (el.classList.contains('__dumi-default-code-block') || tag === 'PRE') {
                    seenFirstSection = true;
                    const code = (el.innerText || el.textContent || '').trim();
                    if (code && !inApiZone) {
                        demos.push({
                            index: demos.length + 1,
                            title: currentHeading || `代码示例 ${demos.length + 1}`,
                            description: currentDescParts.join('\\n'),
                            code,
                        });
                        currentDescParts = [];
                    } else if (code && inApiZone) {
                        extraNotes.push('```ts\\n' + code + '\\n```');
                    }
                    continue;
                }

                const table = tag === 'TABLE' ? el : el.querySelector('table');
                if (table) {
                    seenFirstSection = true;
                    const rows = Array.from(table.querySelectorAll('tbody tr'));
                    if (rows.length > 0) {
                        inApiZone = true;
                        const sectionName = currentHeading || 'API';
                        for (const tr of rows) {
                            const cells = Array.from(tr.querySelectorAll('td')).map(td => clean(td.innerText));
                            if (!cells.length || !cells[0]) continue;
                            props.push({
                                name: cells[0] || '',
                                description: cells[1] || '',
                                type: cells[2] || '',
                                default: cells[3] || '',
                                section: sectionName,
                            });
                        }
                    }
                    continue;
                }

                const txt = clean(el.innerText || el.textContent);
                if (!txt) continue;
                if (!seenFirstSection) {
                    overviewParts.push(txt);
                } else if (inApiZone) {
                    extraNotes.push(txt);
                } else {
                    currentDescParts.push(txt);
                }
            }

            const iframe = document.querySelector('iframe[title="dumi-previewer"], .__dumi-default-device iframe');
            const demoSrc = iframe ? (iframe.getAttribute('src') || iframe.src || '') : '';

            return {
                title,
                overview: overviewParts.join('\\n\\n'),
                demos,
                props,
                extra_notes: extraNotes,
                demo_src: demoSrc,
            };
        }"""
    )
    return data if isinstance(data, dict) else {}


def _capture_demo_screenshots(
    mobile_page: Page,
    demo_url: str,
    save_dir: Path,
    rel_prefix: str,
    slug: str,
    is_overlay: bool,
    max_block_shots: int = 8,
    max_interactive_shots: int = 4,
) -> tuple[list[ComponentScreenshot], dict[int, str]]:
    """在 390x844 2x 移动端视口下打开 `#/~demos/...`，抓取整屏概览、Demo 块截图与弹窗交互态截图。"""
    save_dir.mkdir(parents=True, exist_ok=True)
    screenshots: list[ComponentScreenshot] = []
    block_shot_map: dict[int, str] = {}
    seen_hashes: set[str] = set()

    if not demo_url:
        return screenshots, block_shot_map

    def _save_shot(
        shot_id: str,
        png_bytes: bytes,
        kind: str,
        label: str,
    ) -> ComponentScreenshot | None:
        if not png_bytes or _is_mostly_blank(png_bytes):
            return None
        digest = sha256_bytes(png_bytes)
        if digest in seen_hashes:
            return None
        w, h = _png_dimensions(png_bytes)
        if w < 16 or h < 16:
            return None
        seen_hashes.add(digest)
        filename = f"{shot_id}.png"
        abs_path = save_dir / filename
        abs_path.write_bytes(png_bytes)
        shot = ComponentScreenshot(
            screenshot_id=shot_id,
            rel_path=f"{rel_prefix}/{filename}",
            kind=kind,  # type: ignore[arg-type]
            label=label,
            sha256=digest,
            width=w,
            height=h,
        )
        screenshots.append(shot)
        return shot

    try:
        mobile_page.goto(demo_url, wait_until="domcontentloaded", timeout=30000)
        mobile_page.wait_for_timeout(900)
    except Exception:
        return screenshots, block_shot_map

    # 1. 首屏整屏概览图
    try:
        overview_bytes = mobile_page.screenshot(full_page=False, type="png")
        _save_shot("overview", overview_bytes, "overview", f"{slug} 首屏概览")
    except Exception:
        overview_bytes = b""

    # 2. 按 .my-demo-block / .my-nav-block（兼容 React Mobile 与 React MY）精准截取各静态变体块
    block_selector = ".my-demo-block, .my-nav-block"
    blocks = mobile_page.locator(block_selector)
    block_count = blocks.count()

    if not is_overlay and block_count > 0:
        for idx in range(min(block_count, max_block_shots)):
            blk = blocks.nth(idx)
            try:
                blk.scroll_into_view_if_needed(timeout=2500)
                mobile_page.wait_for_timeout(120)
                box = blk.bounding_box()
                if not box or box["width"] < 20 or box["height"] < 16:
                    continue
                label = ""
                try:
                    title_el = blk.locator(".my-demo-block__title, .my-nav-block__title, h2, h3, h4").first
                    if title_el.count() > 0:
                        label = (title_el.inner_text(timeout=800) or "").strip()
                except Exception:
                    pass
                png = blk.screenshot(type="png", timeout=4000)
                shot = _save_shot(
                    f"block_{idx + 1:02d}",
                    png,
                    "demo_block",
                    label or f"示例块 {idx + 1}",
                )
                if shot is not None:
                    block_shot_map[idx + 1] = shot.rel_path
            except Exception:
                continue

    # 若页面较长且非弹窗组件没有识别到 demo block，则补一张整页长图
    if not is_overlay and block_count == 0:
        try:
            full_png = mobile_page.screenshot(full_page=True, type="png")
            _save_shot("full_page", full_png, "overview", f"{slug} 完整示例页")
        except Exception:
            pass

    # 3. 对浮层/弹窗/选择器/键盘等交互类组件，自动点击触发按钮并捕获展开后的真实形态
    if is_overlay:
        # 收集页面上可点击的触发元素（每个 demo block 优先取前 1-2 个不同文案按钮）
        trigger_metas = mobile_page.evaluate(
            """() => {
                const items = [];
                const seenText = new Set();
                const blocks = Array.from(document.querySelectorAll('.my-demo-block, .my-nav-block'));
                const containers = blocks.length ? blocks : [document.body];
                containers.forEach((container, bIdx) => {
                    const titleEl = container.querySelector('.my-demo-block__title, .my-nav-block__title, h2, h3, h4');
                    const blockTitle = titleEl ? (titleEl.innerText || '').trim() : `示例 ${bIdx + 1}`;
                    const candidates = Array.from(
                        container.querySelectorAll('button, .my-button, .ant-btn, [role="button"], .my-cell, input, a')
                    ).filter(el => {
                        const rect = el.getBoundingClientRect();
                        if (rect.width < 24 || rect.height < 18) return false;
                        // 排除顶部 navbar 返回箭头和 rtl 切换按钮
                        if (rect.top < 46 && container === document.body) return false;
                        const txt = (el.innerText || el.getAttribute('placeholder') || '').trim();
                        if (!txt || txt.length > 40) return false;
                        if (['ltr', 'rtl', '<'].includes(txt.toLowerCase())) return false;
                        return true;
                    });
                    let pickedInBlock = 0;
                    for (const el of candidates) {
                        const txt = (el.innerText || el.getAttribute('placeholder') || '').trim();
                        const key = `${blockTitle}::${txt}`;
                        if (seenText.has(key)) continue;
                        seenText.add(key);
                        items.push({
                            blockIndex: bIdx,
                            blockTitle,
                            text: txt,
                        });
                        pickedInBlock += 1;
                        if (pickedInBlock >= 2) break;
                    }
                });
                return items;
            }"""
        )

        captured_interactive = 0
        for t_idx, meta in enumerate(trigger_metas or []):
            if captured_interactive >= max_interactive_shots:
                break
            btn_text = str(meta.get("text") or "").strip()
            block_title = str(meta.get("blockTitle") or f"交互态 {t_idx + 1}").strip()
            block_idx = int(meta.get("blockIndex") or 0)
            if not btn_text:
                continue

            try:
                # 每次点击前回到干净初始态，避免上一个弹层遮挡
                if t_idx > 0:
                    mobile_page.goto(demo_url, wait_until="domcontentloaded", timeout=20000)
                    mobile_page.wait_for_timeout(500)

                before_png = mobile_page.screenshot(full_page=False, type="png")

                # 在对应 demo block 中定位按钮点击
                scope = (
                    mobile_page.locator(block_selector).nth(block_idx)
                    if mobile_page.locator(block_selector).count() > block_idx
                    else mobile_page
                )
                target = scope.get_by_text(btn_text, exact=True).first
                if target.count() == 0:
                    target = scope.get_by_text(btn_text).first
                if target.count() == 0:
                    target = scope.locator(f"input[placeholder='{btn_text}']").first
                target.scroll_into_view_if_needed(timeout=2000)
                target.click(timeout=3000)
                # Toast 持续时间可能较短，短等 320ms；其他弹窗等 520ms 动画结束
                mobile_page.wait_for_timeout(320 if slug == "toast" else 600)

                after_png = mobile_page.screenshot(full_page=False, type="png")
                diff_ratio = _image_diff_ratio(before_png, after_png)
                if diff_ratio >= 0.015:
                    captured_interactive += 1
                    shot = _save_shot(
                        f"interactive_{captured_interactive:02d}",
                        after_png,
                        "interactive_state",
                        f"{block_title}（点击「{btn_text}」展开态）",
                    )
                    if shot is not None and (block_idx + 1) not in block_shot_map:
                        block_shot_map[block_idx + 1] = shot.rel_path
            except Exception:
                continue

        # 也保留首屏若干 block 截图作为补充（如 NumberKeyboard 输入框触发区）
        if captured_interactive == 0 and block_count > 0:
            try:
                mobile_page.goto(demo_url, wait_until="domcontentloaded", timeout=20000)
                mobile_page.wait_for_timeout(400)
                for idx in range(min(block_count, 3)):
                    blk = mobile_page.locator(block_selector).nth(idx)
                    png = blk.screenshot(type="png", timeout=3000)
                    _save_shot(f"block_{idx + 1:02d}", png, "demo_block", f"示例块 {idx + 1}")
            except Exception:
                pass

    return screenshots, block_shot_map


def _parse_json_object(raw: str) -> dict[str, Any]:
    text = (raw or "").strip()
    if text.startswith("```"):
        text = text.partition("\n")[2]
        if text.endswith("```"):
            text = text[:-3]
        text = text.strip()
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else {}
    except Exception:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            try:
                data = json.loads(text[start : end + 1])
                return data if isinstance(data, dict) else {}
            except Exception:
                return {}
        return {}


def generate_visual_caption(
    spec: ComponentSpec,
    store: ComponentCatalogStore,
    cache: dict[str, dict[str, Any]],
    *,
    vision_model: str = "",
    vision_base_url: str | None = None,
    vision_api_key: str | None = None,
    client: Any = None,
) -> bool:
    """调用视觉模型为组件代表截图生成标准化外观特征与同义词（按 SHA-256 缓存）。"""
    reps = spec.representative_screenshots(limit=3)
    if not reps:
        return False

    resolved_model, resolved_base_url, resolved_api_key = resolve_vision_config()
    model = vision_model or resolved_model
    base_url = vision_base_url or resolved_base_url
    api_key = vision_api_key or resolved_api_key
    if not model or (client is None and not api_key):
        return False

    cache_key = sha256_text(
        f"{model}|{spec.component_id}|" + "|".join(s.sha256 or s.rel_path for s in reps)
    )
    if cache_key in cache:
        hit = cache[cache_key]
        spec.visual_summary = str(hit.get("visual_summary") or "")
        spec.ui_synonyms = [str(x) for x in (hit.get("ui_synonyms") or []) if str(x).strip()]
        spec.typical_scenarios = [str(x) for x in (hit.get("typical_scenarios") or []) if str(x).strip()]
        return bool(spec.visual_summary)

    platform_label = "HarmonyOS ArkUI (ArkTS)" if spec.platform == "harmony" else "React"
    content: list[dict[str, Any]] = [
        {
            "type": "text",
            "text": (
                f"请分析移动端 {platform_label} 组件 `{spec.name}`（{spec.display_title}，所属模块/包 `{spec.package_name}`）的示例截图。\n"
                f"组件简介：{spec.overview or '无'}\n"
                f"核心 Props：{', '.join(p.name for p in spec.props[:18])}\n"
                "请严格返回 JSON，包含三个字段：\n"
                '1. "visual_summary": 用 60~150 字中文客观描述该组件在移动端界面中的可见结构、外形轮廓、边框/填充变体、元素排列和弹层位置（不夸大未展示的效果）；\n'
                '2. "ui_synonyms": 6~10 个中文或英文原型常见叫法/同义词字符串数组（供原型图检索召回）；\n'
                '3. "typical_scenarios": 3~5 个常见移动端页面复用场景简短字符串数组。'
            ),
        }
    ]
    for shot in reps:
        abs_p = store.resolve_asset_path(shot.rel_path)
        if not abs_p:
            continue
        b64 = base64.b64encode(abs_p.read_bytes()).decode("ascii")
        content.append({"type": "text", "text": f"示例图：{shot.label or shot.screenshot_id} ({shot.kind})"})
        content.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}})

    if len(content) <= 1:
        return False

    own_client = client is None
    api_client = client or OpenAI(base_url=base_url, api_key=api_key, timeout=45, max_retries=1)
    try:
        resp = api_client.chat.completions.create(
            model=model,
            messages=[
                {
                    "role": "system",
                    "content": "你是资深移动端 UI 设计系统与前端组件库专家。仅输出合法 JSON 对象，不要附加额外解释。",
                },
                {"role": "user", "content": content},
            ],
            max_tokens=4096,
            temperature=0.1,
        )
        raw = resp.choices[0].message.content or ""
        parsed = _parse_json_object(raw)
        summary = str(parsed.get("visual_summary") or "").strip()
        synonyms = [str(x).strip() for x in (parsed.get("ui_synonyms") or []) if str(x).strip()]
        scenarios = [str(x).strip() for x in (parsed.get("typical_scenarios") or []) if str(x).strip()]
        if summary:
            spec.visual_summary = summary
            spec.ui_synonyms = synonyms[:12]
            spec.typical_scenarios = scenarios[:6]
            cache[cache_key] = {
                "visual_summary": spec.visual_summary,
                "ui_synonyms": spec.ui_synonyms,
                "typical_scenarios": spec.typical_scenarios,
                "model": model,
                "updated_at": utc_now_iso(),
            }
            return True
    except Exception as exc:
        print(f"[ui_components] 视觉描述生成失败 ({spec.component_id}): {exc}", file=sys.stderr, flush=True)
    finally:
        if own_client:
            try:
                api_client.close()
            except Exception:
                pass
    return False


def _launch_chromium(playwright: Any) -> Any:
    """弹性启动 Chromium：优先默认 Playwright 内核，不可用时自动降级到本机 Chrome 或已有缓存内核。"""
    try:
        return playwright.chromium.launch(headless=True)
    except Exception:
        pass
    try:
        return playwright.chromium.launch(headless=True, channel="chrome")
    except Exception:
        pass
    cache_roots = [
        Path.home() / "Library" / "Caches" / "ms-playwright",
        Path.home() / ".cache" / "ms-playwright",
    ]
    for root in cache_roots:
        if not root.exists():
            continue
        for pattern in ("**/chrome-headless-shell", "**/Google Chrome for Testing", "**/chrome"):
            for exe in sorted(root.glob(pattern), reverse=True):
                if exe.is_file() and os.access(exe, os.X_OK):
                    try:
                        return playwright.chromium.launch(headless=True, executable_path=str(exe))
                    except Exception:
                        continue
    return playwright.chromium.launch(headless=True)


def crawl_component_site(
    store: ComponentCatalogStore | None = None,
    *,
    base_url: str = DEFAULT_DOCS_BASE_URL,
    sections: tuple[str, ...] | list[str] = DEFAULT_SECTIONS,
    only_slugs: list[str] | None = None,
    enable_vision_caption: bool = True,
    vision_model: str = "",
    on_markdown_written: Callable[[Path], None] | None = None,
    progress_cb: Callable[[str], None] | None = None,
) -> SyncReport:
    """抓取组件文档站并产出完整结构化目录、截图、视觉描述和 Markdown 文档。"""
    t0 = time.monotonic()
    target_store = store or ComponentCatalogStore()
    target_store.ensure_dirs()

    def _log(msg: str) -> None:
        if progress_cb:
            progress_cb(msg)
        else:
            print(msg, file=sys.stderr, flush=True)

    section_list = [s.strip() for s in sections if s.strip()] or list(DEFAULT_SECTIONS)
    slug_filter = {s.strip().lower() for s in (only_slugs or []) if s.strip()}
    captions_cache = target_store.load_captions_cache()
    existing_catalog = target_store.load_catalog()
    existing_map = {c.component_id: c for c in existing_catalog.components}

    resolved_model, resolved_base_url, resolved_api_key = resolve_vision_config()
    eff_vision_model = vision_model or resolved_model

    report = SyncReport(
        base_url=base_url,
        sections=section_list,
        catalog_path=str(target_store.catalog_path),
    )

    specs: list[ComponentSpec] = []
    # 始终保留不在本次抓取板块集合中的其他端组件（例如 harmony-uikit / harmony-sdk），防止同步 React 时误清空鸿蒙库
    sec_set = {s.lower() for s in section_list}
    for cid, old in existing_map.items():
        if old.section.lower() not in sec_set:
            specs.append(old)
        elif slug_filter and old.slug.lower() not in slug_filter:
            specs.append(old)

    vision_client: OpenAI | None = None
    if enable_vision_caption and eff_vision_model and resolved_api_key:
        vision_client = OpenAI(
            base_url=resolved_base_url,
            api_key=resolved_api_key,
            timeout=45,
            max_retries=1,
        )

    try:
        with sync_playwright() as p:
            browser = _launch_chromium(p)
            try:
                desktop_ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
                mobile_ctx = browser.new_context(
                    viewport={"width": 390, "height": 844},
                    device_scale_factor=2,
                    is_mobile=True,
                    has_touch=True,
                )
                desktop_page = desktop_ctx.new_page()
                mobile_page = mobile_ctx.new_page()

                all_targets: list[dict[str, str]] = []
                for sec in section_list:
                    _log(f"🔍 正在发现板块 `{sec}` 的组件清单...")
                    found = _discover_section_routes(desktop_page, base_url, sec)
                    for item in found:
                        if slug_filter and item["slug"].lower() not in slug_filter:
                            continue
                        all_targets.append({"section": sec, **item})

                report.total_discovered = len(all_targets)
                _log(f"📦 共发现 {len(all_targets)} 个待抓取组件，开始采集文档与示例截图...")

                for idx, target in enumerate(all_targets, start=1):
                    sec = target["section"]
                    slug = target["slug"]
                    route = target["route"]
                    category = target.get("category", "")
                    comp_id = f"{sec}/{slug}"
                    doc_url = f"{base_url}{route}" if route.startswith("#") else urljoin(base_url, route)
                    sec_info = SECTION_META.get(sec, {"label": sec, "default_package": f"@meetyou/{sec}"})

                    _log(f"  [{idx}/{len(all_targets)}] 抓取 {comp_id} ({doc_url})")
                    try:
                        doc_data = _extract_doc_page(desktop_page, doc_url)
                        demos = [
                            ComponentDemo(
                                index=int(d.get("index") or i + 1),
                                title=str(d.get("title") or "").strip(),
                                description=str(d.get("description") or "").strip(),
                                code=str(d.get("code") or "").strip(),
                            )
                            for i, d in enumerate(doc_data.get("demos") or [])
                        ]
                        props = [
                            ComponentProp(
                                name=str(pr.get("name") or "").strip(),
                                description=str(pr.get("description") or "").strip(),
                                type=str(pr.get("type") or "").strip(),
                                default=str(pr.get("default") or "").strip(),
                                section=str(pr.get("section") or "API").strip(),
                            )
                            for pr in (doc_data.get("props") or [])
                            if str(pr.get("name") or "").strip()
                        ]
                        extra_notes = [
                            str(n).strip() for n in (doc_data.get("extra_notes") or []) if str(n).strip()
                        ]

                        pkg_name, comp_name, import_stmt = _extract_import_info(
                            demos, slug, sec_info["default_package"]
                        )
                        display_title = str(doc_data.get("title") or "").strip() or comp_name
                        overview = str(doc_data.get("overview") or "").strip()

                        demo_src = str(doc_data.get("demo_src") or "").strip()
                        if demo_src and not demo_src.startswith("http"):
                            demo_url = urljoin(base_url, demo_src)
                        else:
                            demo_url = demo_src

                        is_overlay = slug in OVERLAY_COMPONENT_SLUGS
                        rel_prefix = f"screenshots/{sec}/{slug}"
                        shot_dir = target_store.root / rel_prefix
                        shots, block_shot_map = _capture_demo_screenshots(
                            mobile_page,
                            demo_url=demo_url,
                            save_dir=shot_dir,
                            rel_prefix=rel_prefix,
                            slug=slug,
                            is_overlay=is_overlay,
                        )
                        for d in demos:
                            if d.index in block_shot_map:
                                d.screenshot_path = block_shot_map[d.index]

                        spec = ComponentSpec(
                            component_id=comp_id,
                            section=sec,
                            section_label=sec_info["label"],
                            category=category,
                            slug=slug,
                            name=comp_name,
                            display_title=display_title,
                            package_name=pkg_name,
                            import_statement=import_stmt,
                            doc_url=doc_url,
                            demo_url=demo_url,
                            overview=overview,
                            is_overlay=is_overlay,
                            demos=demos,
                            props=props,
                            extra_notes=extra_notes,
                            screenshots=shots,
                        )

                        # 视觉特征总结（带缓存）
                        if enable_vision_caption and vision_client is not None and shots:
                            if generate_visual_caption(
                                spec,
                                target_store,
                                captions_cache,
                                vision_model=eff_vision_model,
                                client=vision_client,
                            ):
                                report.captioned_count += 1
                                target_store.save_captions_cache(captions_cache)

                        spec.content_hash = sha256_text(
                            spec.model_dump_json(exclude={"crawled_at", "content_hash", "markdown_rel_path"})
                        )
                        md_path = target_store.write_component_markdown(spec)
                        specs.append(spec)
                        report.crawled_count += 1
                        report.screenshot_count += len(shots)

                        if on_markdown_written is not None:
                            try:
                                on_markdown_written(md_path)
                                report.indexed_count += 1
                            except Exception as exc:
                                _log(f"    ⚠️ 同步写入 dev_kb 索引失败 ({comp_id}): {exc}")

                    except Exception as exc:
                        err = f"{comp_id}: {type(exc).__name__}: {exc}"
                        report.failed.append(err)
                        _log(f"    ❌ 抓取失败 {err}")

                desktop_ctx.close()
                mobile_ctx.close()
            finally:
                browser.close()
    finally:
        if vision_client is not None:
            try:
                vision_client.close()
            except Exception:
                pass

    specs.sort(key=lambda c: (0 if c.section == "react-components" else 1, c.category, c.slug))
    snapshot = CatalogSnapshot(
        base_url=base_url,
        sections=section_list,
        vision_model=eff_vision_model if enable_vision_caption else "",
        components=specs,
    )
    target_store.save_catalog(snapshot)
    target_store.save_captions_cache(captions_cache)

    report.duration_seconds = round(time.monotonic() - t0, 2)
    return report
