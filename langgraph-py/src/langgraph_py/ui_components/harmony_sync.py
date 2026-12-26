"""HarmonyOS UIKit 组件库入库与增量同步引擎（真机截图 + ArkTS 源码解析 + VLM 视觉摘要 + dev_kb 索引）。

核心职责：
1. 可选驱动真机（`harmony_capture.capture_harmony_gallery`）自动截取最新组件截图，
   或直接复用 `data/dev_kb_data/ui_components/harmony_capture_manifest.json`（及截图目录）中的真机截图；
2. 调用 `harmony_parser.parse_harmony_component_def` 按 ArkTS 语法静态解析 19 组高频组件的真实 Props、
   展开联合类型/枚举、绑定画廊 Demo 源码并注入深色模式 `dm_*` 规范；
3. 调用共享的 VLM `generate_visual_caption` 为每个鸿蒙组件生成外观特征与同义词（SHA-256 缓存，二次同步 0 费用）；
4. 合并写入 `data/dev_kb_data/ui_components/catalog.json`（完整保留现有 25 个 React 组件不覆盖），
   同时导出结构化 Markdown 并索引入 `dev_kb` 独立逻辑分库 `kb_id="harmony_ui_components"`。

命令行用法：
    # 仅解析源码 + 复用已有真机截图 + 生成视觉特征 + 写入 dev_kb
    uv run python -m langgraph_py.ui_components.harmony_sync --index-dev-kb

    # 先连真机重新自动截图，再完整解析入库
    uv run python -m langgraph_py.ui_components.harmony_sync --capture --device 2LQ0224125000749 --index-dev-kb
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
import json
from pathlib import Path
import sys
import time
from typing import Any

from openai import OpenAI

from .crawler import _png_dimensions, generate_visual_caption, resolve_vision_config
from .harmony_capture import capture_harmony_gallery
from .harmony_parser import (
    DEFAULT_HARMONY_REPO,
    HARMONY_COMPONENT_DEFS,
    HarmonyComponentDef,
    parse_harmony_component_def,
)
from .models import CatalogSnapshot, ComponentScreenshot, ComponentSpec, SyncReport
from .store import (
    ComponentCatalogStore,
    DEFAULT_HARMONY_UI_COMPONENTS_DIR,
    DEFAULT_HARMONY_UI_COMPONENTS_KB_ID,
    sha256_bytes,
    sha256_text,
)

HARMONY_SECTIONS: tuple[str, ...] = ("harmony-uikit", "harmony-sdk")


def _load_screenshots_for_component(
    cdef: HarmonyComponentDef,
    store: ComponentCatalogStore,
    manifest_components: dict[str, Any],
) -> tuple[list[ComponentScreenshot], dict[str, str]]:
    """优先从 `harmony_capture_manifest.json` 读取组件截图，缺失时自动回退扫描磁盘目录。"""
    comp_id = f"{cdef.section}/{cdef.slug}"
    entry = manifest_components.get(comp_id) or {}
    raw_shots = entry.get("screenshots") or []

    shots: list[ComponentScreenshot] = []
    shots_by_variant: dict[str, str] = {}

    if raw_shots:
        for item in raw_shots:
            rel_path = str(item.get("rel_path") or "").strip()
            abs_p = store.resolve_asset_path(rel_path)
            if not abs_p:
                continue
            raw_bytes = abs_p.read_bytes()
            w = int(item.get("width") or 0)
            h = int(item.get("height") or 0)
            if w <= 0 or h <= 0:
                w, h = _png_dimensions(raw_bytes)
            kind = str(item.get("kind") or "demo_block")
            if kind not in ("overview", "demo_block", "interactive_state"):
                kind = "demo_block"
            shot = ComponentScreenshot(
                screenshot_id=str(item.get("screenshot_id") or abs_p.stem),
                rel_path=rel_path,
                kind=kind,  # type: ignore[arg-type]
                label=str(item.get("label") or abs_p.stem),
                sha256=str(item.get("sha256") or sha256_bytes(raw_bytes)),
                width=w,
                height=h,
            )
            shots.append(shot)
            variant = str(item.get("variant") or "").strip()
            if variant and variant not in shots_by_variant:
                shots_by_variant[variant] = rel_path
    else:
        # 兜底：直接扫描 screenshots/<section>/<slug>/*.png
        shot_dir = store.root / "screenshots" / cdef.section / cdef.slug
        if shot_dir.exists():
            for png in sorted(shot_dir.glob("*.png")):
                rel_path = f"screenshots/{cdef.section}/{cdef.slug}/{png.name}"
                raw_bytes = png.read_bytes()
                w, h = _png_dimensions(raw_bytes)
                stem = png.stem
                if stem == "overview":
                    kind = "overview"
                    variant = "overview"
                elif stem.startswith("interactive_"):
                    kind = "interactive_state"
                    parts = stem.split("_", 2)
                    variant = parts[2] if len(parts) >= 3 else stem
                else:
                    kind = "demo_block"
                    parts = stem.split("_", 2)
                    variant = parts[2] if len(parts) >= 3 else stem
                shots.append(
                    ComponentScreenshot(
                        screenshot_id=stem,
                        rel_path=rel_path,
                        kind=kind,  # type: ignore[arg-type]
                        label=variant,
                        sha256=sha256_bytes(raw_bytes),
                        width=w,
                        height=h,
                    )
                )
                if variant and variant not in shots_by_variant:
                    shots_by_variant[variant] = rel_path

    return shots, shots_by_variant


def sync_harmony_ui_components(
    store: ComponentCatalogStore | None = None,
    *,
    repo_root: str | Path = DEFAULT_HARMONY_REPO,
    capture_from_device: bool = False,
    device_sn: str = "",
    hdc_bin: str = "",
    only_slugs: list[str] | None = None,
    enable_vision_caption: bool = True,
    vision_model: str = "",
    vision_client: Any = None,
    on_markdown_written: Callable[[Path], None] | None = None,
    progress_cb: Callable[[str], None] | None = None,
) -> SyncReport:
    """解析鸿蒙源码 + 关联真机截图 + 生成 VLM 视觉摘要 + 落盘到独立的鸿蒙组件库目录（与 H5 物理隔离）。"""
    t0 = time.monotonic()
    target_store = store or ComponentCatalogStore(platform="harmony")
    target_store.ensure_dirs()
    repo = Path(repo_root).resolve()

    def _log(msg: str) -> None:
        if progress_cb:
            progress_cb(msg)
        else:
            print(msg, file=sys.stderr, flush=True)

    if capture_from_device:
        _log("📱 正在连接真机自动采集 Harmony UIKit 组件画廊截图...")
        capture_harmony_gallery(
            root_dir=target_store.root,
            device_sn=device_sn,
            hdc_bin=hdc_bin,
            only_ids=only_slugs,
        )

    manifest_path = target_store.root / "harmony_capture_manifest.json"
    manifest_components: dict[str, Any] = {}
    if manifest_path.exists():
        try:
            raw_m = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(raw_m, dict) and isinstance(raw_m.get("components"), dict):
                manifest_components = raw_m["components"]
        except Exception:
            pass

    slug_filter = {s.strip().lower() for s in (only_slugs or []) if s.strip()}
    targets = [c for c in HARMONY_COMPONENT_DEFS if not slug_filter or c.slug.lower() in slug_filter]

    existing_catalog = target_store.load_catalog()
    captions_cache = target_store.load_captions_cache()
    resolved_model, resolved_base_url, resolved_api_key = resolve_vision_config()
    eff_vision_model = vision_model or resolved_model

    own_client = False
    api_client = vision_client
    if api_client is None and enable_vision_caption and eff_vision_model and resolved_api_key:
        api_client = OpenAI(
            base_url=resolved_base_url,
            api_key=resolved_api_key,
            timeout=50,
            max_retries=1,
        )
        own_client = True

    report = SyncReport(
        base_url=str(repo),
        sections=list(HARMONY_SECTIONS),
        total_discovered=len(targets),
        catalog_path=str(target_store.catalog_path),
    )

    new_harmony_specs: dict[str, ComponentSpec] = {}
    try:
        for idx, cdef in enumerate(targets, start=1):
            comp_id = f"{cdef.section}/{cdef.slug}"
            _log(f"🧩 [{idx}/{len(targets)}] 解析鸿蒙组件 `{comp_id}` ({cdef.name})...")
            try:
                shots, shots_by_variant = _load_screenshots_for_component(cdef, target_store, manifest_components)
                props, demos, extra_notes = parse_harmony_component_def(
                    cdef,
                    repo_root=repo,
                    shots_by_variant=shots_by_variant,
                )
                primary_src = cdef.source_targets[0][0] if cdef.source_targets else ""
                spec = ComponentSpec(
                    component_id=comp_id,
                    platform="harmony",
                    section=cdef.section,
                    section_label=cdef.section_label,
                    category=cdef.category,
                    slug=cdef.slug,
                    name=cdef.name,
                    display_title=cdef.display_title,
                    package_name=cdef.package_name,
                    import_statement=cdef.import_statement,
                    doc_url=primary_src,
                    demo_url=cdef.demo_source[0],
                    overview=cdef.overview,
                    is_overlay=cdef.is_overlay,
                    demos=demos,
                    props=props,
                    extra_notes=extra_notes,
                    screenshots=shots,
                )

                if enable_vision_caption and shots and api_client is not None:
                    if generate_visual_caption(
                        spec,
                        target_store,
                        captions_cache,
                        vision_model=eff_vision_model,
                        client=api_client,
                    ):
                        report.captioned_count += 1
                        target_store.save_captions_cache(captions_cache)

                spec.content_hash = sha256_text(
                    json.dumps(
                        {
                            "component_id": spec.component_id,
                            "props": [p.model_dump() for p in spec.props],
                            "demos": [d.model_dump() for d in spec.demos],
                            "shots": [s.sha256 for s in spec.screenshots],
                            "visual_summary": spec.visual_summary,
                        },
                        ensure_ascii=False,
                        sort_keys=True,
                    )
                )

                md_path = target_store.write_component_markdown(spec)
                if on_markdown_written is not None:
                    on_markdown_written(md_path)
                    report.indexed_count += 1

                new_harmony_specs[comp_id] = spec
                report.crawled_count += 1
                report.screenshot_count += len(shots)
                _log(
                    f"    ✓ Props={len(props)} | Demos={len(demos)} | 截图={len(shots)} "
                    f"| 视觉摘要={'✅' if spec.visual_summary else '—'}"
                )
            except Exception as exc:
                msg = f"{comp_id}: {type(exc).__name__}: {exc}"
                report.failed.append(msg)
                _log(f"    ❌ 失败: {msg}")
    finally:
        if own_client and api_client is not None:
            try:
                api_client.close()
            except Exception:
                pass

    # 写入独立的鸿蒙 catalog.json（只包含 harmony 组件，绝不混入 H5 React 组件）
    merged: dict[str, ComponentSpec] = {
        c.component_id: c for c in existing_catalog.components if c.platform == "harmony"
    }
    if not slug_filter:
        merged = {}
    merged.update(new_harmony_specs)

    harmony_catalog = CatalogSnapshot(
        base_url=str(repo),
        sections=list(HARMONY_SECTIONS),
        vision_model=eff_vision_model or existing_catalog.vision_model,
        components=sorted(merged.values(), key=lambda c: (c.section, c.slug)),
    )
    target_store.save_catalog(harmony_catalog)
    report.duration_seconds = round(time.monotonic() - t0, 2)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="构建/增量更新独立的 HarmonyOS UIKit 视觉匹配组件库")
    parser.add_argument("--repo", default=str(DEFAULT_HARMONY_REPO), help="HarmonyMeetYou 仓库根目录")
    parser.add_argument("--root-dir", default=str(DEFAULT_HARMONY_UI_COMPONENTS_DIR), help="鸿蒙组件库独立存储目录")
    parser.add_argument("--capture", action="store_true", help="先连接真机自动抓取最新组件截图")
    parser.add_argument("--device", default="", help="指定 hdc 设备序列号")
    parser.add_argument("--only", default="", help="仅处理指定 slug（逗号分隔）")
    parser.add_argument("--no-vision-caption", action="store_true", help="跳过 VLM 视觉摘要生成")
    parser.add_argument("--index-dev-kb", action="store_true", help="同时将组件 Markdown 写入 dev_kb (harmony_ui_components)")
    args = parser.parse_args()

    store = ComponentCatalogStore(root_dir=args.root_dir, platform="harmony")
    only_slugs = [s.strip() for s in (args.only or "").split(",") if s.strip()] or None

    dev_kb_ctx = None
    on_md_written = None
    if args.index_dev_kb:
        from langgraph_py.dev_kb import DevKnowledgeBase

        dev_kb_ctx = DevKnowledgeBase()
        dev_kb_instance = dev_kb_ctx.__enter__()

        def _index_md(md_path: Path) -> None:
            dev_kb_instance.kb.add_file(kb_id=DEFAULT_HARMONY_UI_COMPONENTS_KB_ID, file_path=md_path)

        on_md_written = _index_md

    try:
        rep = sync_harmony_ui_components(
            store=store,
            repo_root=args.repo,
            capture_from_device=args.capture,
            device_sn=args.device,
            only_slugs=only_slugs,
            enable_vision_caption=not args.no_vision_caption,
            on_markdown_written=on_md_written,
        )
        print(rep.summary())
    finally:
        if dev_kb_ctx is not None:
            dev_kb_ctx.__exit__(None, None, None)


if __name__ == "__main__":
    main()
