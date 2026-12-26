"""UI 组件识别与知识库标准工具集（H5 React 与 HarmonyOS 原生彻底分离的两套工具）。

- H5 React 工具组（`UI_COMPONENT_TOOL_NAMES`）：只读写 `data/dev_kb_data/ui_components/`（`kb_id="ui_components"`）；
- 鸿蒙原生工具组（`HARMONY_UI_COMPONENT_TOOL_NAMES`）：只读写 `data/dev_kb_data/harmony_ui_components/`（`kb_id="harmony_ui_components"`）。
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from .crawler import DEFAULT_SECTIONS, crawl_component_site
from .harmony_sync import sync_harmony_ui_components as run_sync_harmony_ui_components
from .matcher import _call_kb_search, match_prototype_image as run_match_prototype_image
from .store import (
    ComponentCatalogStore,
    DEFAULT_DOCS_BASE_URL,
    render_component_markdown,
)

UI_COMPONENT_TOOL_NAMES = (
    "list_ui_components",
    "get_ui_component_detail",
    "search_ui_components",
    "match_prototype_image",
    "sync_ui_components",
)

HARMONY_UI_COMPONENT_TOOL_NAMES = (
    "list_harmony_ui_components",
    "get_harmony_ui_component_detail",
    "search_harmony_ui_components",
    "match_harmony_prototype_image",
    "sync_harmony_ui_components",
)


def _format_component_list(store: ComponentCatalogStore, *, platform: str, section: str) -> str:
    catalog = store.load_catalog()
    comps = [c for c in catalog.components if c.platform == platform]
    if section.strip():
        sec = section.strip().lower()
        comps = [c for c in comps if c.section.lower() == sec or c.section_label.lower() == sec]
    if not comps:
        if platform == "harmony":
            return (
                f"当前尚未入库鸿蒙原生 UI 组件（目录：`{store.root}`）。"
                "请先调用 `sync_harmony_ui_components` 解析鸿蒙 UIKit/SDK 组件并关联真机截图。"
            )
        return (
            f"当前尚未同步 H5 React UI 组件目录（目录：`{store.root}`）。"
            "请先调用 `sync_ui_components` 抓取公司 React 组件文档站。"
        )

    title = "鸿蒙原生 UI 组件（ArkUI）" if platform == "harmony" else "H5 React UI 组件"
    lines = [f"已入库 {title} 共 {len(comps)} 个（最近更新：{catalog.updated_at}）："]
    current_group = ""
    for c in comps:
        grp = f"{c.section_label} · {c.category or 'General'}"
        if grp != current_group:
            current_group = grp
            lines.append(f"\n### {grp}")
        brief = (c.visual_summary or c.overview or "").replace("\n", " ").strip()[:80]
        overlay_tag = " [浮层]" if c.is_overlay else ""
        pkg_tag = "模块" if platform == "harmony" else "包"
        lines.append(
            f"- `{c.component_id}` | **{c.display_title}**{overlay_tag} | "
            f"{pkg_tag}=`{c.package_name}` | Props={len(c.props)} | 截图={len(c.screenshots)}"
            + (f" | {brief}" if brief else "")
        )
    return "\n".join(lines)


def _format_component_search(
    store: ComponentCatalogStore,
    *,
    platform: str,
    query: str,
    section: str,
    top_k: int,
    kb_search_fn: Callable[..., list[str]] | None,
) -> str:
    catalog = store.load_catalog()
    scoped = [c for c in catalog.components if c.platform == platform]
    if not scoped:
        return (
            "鸿蒙原生组件目录为空，请先调用 `sync_harmony_ui_components`。"
            if platform == "harmony"
            else "H5 React 组件目录为空，请先调用 `sync_ui_components`。"
        )

    safe_k = max(1, min(int(top_k), 12))
    scoped_catalog = catalog.model_copy(update={"components": scoped})
    by_id = {c.component_id: c for c in scoped}
    merged: dict[str, tuple[float, list[str]]] = {}

    for comp, sc in store.search_local(
        query,
        top_k=safe_k * 2,
        section=section,
        platform=platform,
        catalog=scoped_catalog,
    ):
        merged[comp.component_id] = (sc, ["catalog_lexical"])

    if kb_search_fn is not None:
        try:
            kb_ids = _call_kb_search(kb_search_fn, query, safe_k, platform)
            for rank, cid in enumerate(kb_ids or []):
                comp = by_id.get(cid) or scoped_catalog.get(cid)
                if comp is None or comp.component_id not in by_id:
                    continue
                if section.strip():
                    sec = section.strip().lower()
                    if comp.section.lower() != sec and comp.section_label.lower() != sec:
                        continue
                bonus = max(2.0, 6.0 - rank * 0.8)
                old_sc, old_src = merged.get(comp.component_id, (0.0, []))
                merged[comp.component_id] = (
                    round(old_sc + bonus, 3),
                    list(dict.fromkeys([*old_src, "dev_kb_hybrid"])),
                )
        except Exception:
            pass

    ranked = sorted(merged.items(), key=lambda kv: (-kv[1][0], kv[0]))[:safe_k]
    detail_tool = "get_harmony_ui_component_detail" if platform == "harmony" else "get_ui_component_detail"
    list_tool = "list_harmony_ui_components" if platform == "harmony" else "list_ui_components"
    if not ranked:
        return f"未检索到与 `{query}` 相关的组件，可尝试换描述或调用 `{list_tool}` 查看全部组件。"

    label = "鸿蒙原生 UI 组件" if platform == "harmony" else "H5 React UI 组件"
    src_label = "源码" if platform == "harmony" else "文档"
    lines = [f"{label}检索结果（query=`{query}`，命中 {len(ranked)} 个）："]
    for idx, (cid, (sc, srcs)) in enumerate(ranked, start=1):
        c = by_id[cid]
        props_preview = ", ".join(p.name for p in c.props[:10])
        lines.append(
            f"\n[{idx}] **`{c.component_id}` · {c.display_title}**（score={sc} | 通道={'+'.join(srcs)}）\n"
            f"- 导入：`{c.import_statement}` | {src_label}：{c.doc_url}\n"
            f"- 外观/用途：{c.visual_summary or c.overview or '无'}\n"
            f"- 关键 Props：{props_preview or '见详情'}（共 {len(c.props)} 项，调用 `{detail_tool}` 查看完整表与代码）"
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 1. H5 React 组件库工具组（严格只操作 H5 目录 `ui_components/`）
# ---------------------------------------------------------------------------

def _make_h5_handlers(
    store_factory: Callable[[], ComponentCatalogStore],
    *,
    kb_search_fn: Callable[..., list[str]] | None = None,
    on_markdown_written: Callable[[Path], None] | None = None,
    vision_client: Any = None,
    vision_model: str = "",
) -> dict[str, Callable[..., str]]:
    def list_ui_components(section: str = "") -> str:
        """列出已入库的 **H5 React** 组件目录（React Mobile + React MY，不含鸿蒙组件）。

        参数：
            section: 可选，按板块过滤（`react-components` / `react-my`），留空返回全部 H5 组件。
        """
        try:
            return _format_component_list(store_factory(), platform="react", section=section)
        except Exception as exc:
            return f"列出 H5 UI 组件目录失败（{type(exc).__name__}）：{exc}"

    def get_ui_component_detail(component_id: str) -> str:
        """查看单个 **H5 React** 组件的完整规格（导入语句、视觉特征、Props 表、TSX Demo 与截图路径）。

        参数：
            component_id: H5 组件 ID（如 `react-components/button`、`react-my/nav-bar`）或组件名（如 `Button`、`NavBar`）。
        """
        try:
            store = store_factory()
            catalog = store.load_catalog()
            spec = catalog.get(component_id)
            if spec is None or spec.platform != "react":
                return (
                    f"未在 H5 React 组件库中找到 `{component_id}`。"
                    "请先调用 `list_ui_components` 查看 H5 组件；若查询鸿蒙组件请改用 `get_harmony_ui_component_detail`。"
                )
            return render_component_markdown(spec)
        except Exception as exc:
            return f"读取 H5 组件详情失败（{type(exc).__name__}）：{exc}"

    def search_ui_components(
        query: str,
        section: str = "",
        top_k: int = 5,
    ) -> str:
        """按外观、交互场景或 Prop 名检索 **H5 React** 组件库（仅限 H5，不混入鸿蒙组件）。

        参数：
            query: 描述或关键词（如 `底部操作菜单 取消按钮`、`顶部返回导航栏`、`plain 描边按钮`）
            section: 可选，限定板块（`react-components` 或 `react-my`）
            top_k: 返回条数，默认 5（1~12）
        """
        try:
            return _format_component_search(
                store_factory(),
                platform="react",
                query=query,
                section=section,
                top_k=top_k,
                kb_search_fn=kb_search_fn,
            )
        except Exception as exc:
            return f"检索 H5 UI 组件失败（{type(exc).__name__}）：{exc}"

    def match_prototype_image(
        image_path: str = "",
        image_base64: str = "",
        user_hint: str = "",
        max_regions: int = 10,
        verify_visual: bool = True,
    ) -> str:
        """针对 **H5 页面** 原型图/设计稿进行视觉识别与 React 组件复用匹配，输出核验后的 Props 表与可复制 TSX 代码。
        （若待分析的是鸿蒙原生页面，请改用 `match_harmony_prototype_image`！）

        参数：
            image_path: 本地原型图片绝对路径，与 `image_base64` 二选一
            image_base64: 可选，图片的 Base64 字符串或 DataURL
            user_hint: 可选，补充关注重点（如 `重点看顶部导航栏和底部弹窗`）
            max_regions: 最多拆解并核验的区域数，默认 10（1~16）
            verify_visual: 是否启用示例图视觉比对，默认 True
        """
        try:
            store = store_factory()
            report = run_match_prototype_image(
                image_path=image_path.strip() or None,
                image_base64=image_base64.strip() or None,
                store=store,
                platform="react",
                user_hint=user_hint,
                max_regions=max_regions,
                verify_visual=verify_visual,
                kb_search_fn=kb_search_fn,
                vision_client=vision_client,
                vision_model=vision_model,
            )
            md = report.to_markdown()
            return f"{md}\n\n> 运行存档 ID：`{report.run_id}`（完整 JSON/裁剪图目录：`{store.match_runs_dir / report.run_id}`）"
        except Exception as exc:
            return f"H5 原型图组件识别失败（{type(exc).__name__}）：{exc}"

    def sync_ui_components(
        sections: str = "react-components,react-my",
        enable_vision_caption: bool = True,
        base_url: str = DEFAULT_DOCS_BASE_URL,
    ) -> str:
        """从公司在线文档站增量刷新 **H5 React** 组件库（React Mobile + React MY）并写入 `dev_kb` (`ui_components`)。"""
        try:
            store = store_factory()
            sec_list = [s.strip() for s in (sections or "").replace("，", ",").split(",") if s.strip()]
            rep = crawl_component_site(
                store=store,
                base_url=base_url.strip() or DEFAULT_DOCS_BASE_URL,
                sections=sec_list or list(DEFAULT_SECTIONS),
                enable_vision_caption=enable_vision_caption,
                vision_model=vision_model,
                on_markdown_written=on_markdown_written,
            )
            return rep.summary()
        except Exception as exc:
            return f"同步 H5 组件文档站失败（{type(exc).__name__}）：{exc}"

    return {
        "list_ui_components": list_ui_components,
        "get_ui_component_detail": get_ui_component_detail,
        "search_ui_components": search_ui_components,
        "match_prototype_image": match_prototype_image,
        "sync_ui_components": sync_ui_components,
    }


# ---------------------------------------------------------------------------
# 2. 鸿蒙原生 UIKit/SDK 组件库工具组（严格只操作独立鸿蒙目录 `harmony_ui_components/`）
# ---------------------------------------------------------------------------

def _make_harmony_handlers(
    store_factory: Callable[[], ComponentCatalogStore],
    *,
    kb_search_fn: Callable[..., list[str]] | None = None,
    on_markdown_written: Callable[[Path], None] | None = None,
    vision_client: Any = None,
    vision_model: str = "",
) -> dict[str, Callable[..., str]]:
    def list_harmony_ui_components(section: str = "") -> str:
        """列出已入库的 **HarmonyOS 原生** UI 组件目录（`harmony-uikit` + `harmony-sdk`，与 H5 完全隔离）。

        参数：
            section: 可选，按板块过滤（`harmony-uikit` / `harmony-sdk`），留空返回全部鸿蒙组件。
        """
        try:
            return _format_component_list(store_factory(), platform="harmony", section=section)
        except Exception as exc:
            return f"列出鸿蒙 UI 组件目录失败（{type(exc).__name__}）：{exc}"

    def get_harmony_ui_component_detail(component_id: str) -> str:
        """查看单个 **HarmonyOS 原生** 组件的完整规格（`import` 语句、`.ets` 静态解析 Props 表、深色模式色值建议、ArkTS Demo 与真机截图路径）。

        参数：
            component_id: 鸿蒙组件 ID（如 `harmony-uikit/my-button`、`harmony-sdk/loader-image-view`）或组件名（如 `MYTitleBar`、`MyDialog`、`LoaderImageView`）。
        """
        try:
            store = store_factory()
            catalog = store.load_catalog()
            spec = catalog.get(component_id)
            if spec is None or spec.platform != "harmony":
                return (
                    f"未在鸿蒙原生组件库中找到 `{component_id}`。"
                    "请先调用 `list_harmony_ui_components` 查看全部鸿蒙组件；若查询 H5 组件请改用 `get_ui_component_detail`。"
                )
            return render_component_markdown(spec)
        except Exception as exc:
            return f"读取鸿蒙组件详情失败（{type(exc).__name__}）：{exc}"

    def search_harmony_ui_components(
        query: str,
        section: str = "",
        top_k: int = 5,
    ) -> str:
        """按视觉外观、交互场景或属性名检索 **HarmonyOS 原生** 组件库（`common/uikit` + `common/sdk`，不混入 H5 组件）。

        参数：
            query: 描述或关键词（如 `底部日期选择弹窗`、`顶部标题栏 更多按钮`、`圆形头像描边`、`骨架屏`）
            section: 可选，限定板块（`harmony-uikit` 或 `harmony-sdk`）
            top_k: 返回条数，默认 5（1~12）
        """
        try:
            return _format_component_search(
                store_factory(),
                platform="harmony",
                query=query,
                section=section,
                top_k=top_k,
                kb_search_fn=kb_search_fn,
            )
        except Exception as exc:
            return f"检索鸿蒙 UI 组件失败（{type(exc).__name__}）：{exc}"

    def match_harmony_prototype_image(
        image_path: str = "",
        image_base64: str = "",
        user_hint: str = "",
        max_regions: int = 10,
        verify_visual: bool = True,
    ) -> str:
        """针对 **HarmonyOS 原生页面** 原型图/设计稿进行视觉识别与鸿蒙 `common/uikit` + `common/sdk` 组件复用匹配，
        自动校验真实 `.ets` Props 表并输出符合项目规范的 ArkTS 声明式代码。
        （若待分析的是 H5 页面，请改用 `match_prototype_image`！）

        参数：
            image_path: 本地原型图片绝对路径，与 `image_base64` 二选一
            image_base64: 可选，图片的 Base64 字符串或 DataURL
            user_hint: 可选，补充关注重点（如 `重点看顶部标题栏、底部确认弹窗和主按钮`）
            max_regions: 最多拆解并核验的区域数，默认 10（1~16）
            verify_visual: 是否启用真机示例图视觉核验，默认 True
        """
        try:
            store = store_factory()
            report = run_match_prototype_image(
                image_path=image_path.strip() or None,
                image_base64=image_base64.strip() or None,
                store=store,
                platform="harmony",
                user_hint=user_hint,
                max_regions=max_regions,
                verify_visual=verify_visual,
                kb_search_fn=kb_search_fn,
                vision_client=vision_client,
                vision_model=vision_model,
            )
            md = report.to_markdown()
            return f"{md}\n\n> 运行存档 ID：`{report.run_id}`（完整 JSON/裁剪图目录：`{store.match_runs_dir / report.run_id}`）"
        except Exception as exc:
            return f"鸿蒙原型图组件识别失败（{type(exc).__name__}）：{exc}"

    def sync_harmony_ui_components(
        enable_vision_caption: bool = True,
        capture_from_device: bool = False,
        device_sn: str = "",
    ) -> str:
        """从本地 `HarmonyMeetYou` 仓库重新解析 `.ets` 组件 Props/Demo、关联真机截图并刷新鸿蒙组件库（`harmony_ui_components`）。

        参数：
            enable_vision_caption: 是否为真机截图生成视觉描述与同义词（SHA-256 缓存，未变 0 费用），默认 True
            capture_from_device: 是否同时连接真机重新自动遍历画廊截屏，默认 False（复用已有真机截图）
            device_sn: 可选，指定 hdc 设备序列号
        """
        try:
            store = store_factory()
            rep = run_sync_harmony_ui_components(
                store=store,
                capture_from_device=capture_from_device,
                device_sn=device_sn,
                enable_vision_caption=enable_vision_caption,
                vision_model=vision_model,
                vision_client=vision_client,
                on_markdown_written=on_markdown_written,
            )
            return rep.summary()
        except Exception as exc:
            return f"同步鸿蒙原生组件库失败（{type(exc).__name__}）：{exc}"

    return {
        "list_harmony_ui_components": list_harmony_ui_components,
        "get_harmony_ui_component_detail": get_harmony_ui_component_detail,
        "search_harmony_ui_components": search_harmony_ui_components,
        "match_harmony_prototype_image": match_harmony_prototype_image,
        "sync_harmony_ui_components": sync_harmony_ui_components,
    }


def create_ui_component_langchain_tools(
    root_dir: str | Path | None = None,
    store: ComponentCatalogStore | None = None,
    *,
    kb_search_fn: Callable[..., list[str]] | None = None,
    on_markdown_written: Callable[[Path], None] | None = None,
    vision_client: Any = None,
    vision_model: str = "",
) -> list[Any]:
    """构建 5 个 H5 React 组件库 LangChain/LangGraph `@tool`。"""
    from langchain_core.tools import tool

    resolved = store or ComponentCatalogStore(root_dir=root_dir, platform="react")
    handlers = _make_h5_handlers(
        lambda: resolved,
        kb_search_fn=kb_search_fn,
        on_markdown_written=on_markdown_written,
        vision_client=vision_client,
        vision_model=vision_model,
    )
    return [tool(handlers[name]) for name in UI_COMPONENT_TOOL_NAMES]


def register_ui_component_mcp_tools(
    mcp: Any,
    root_dir: str | Path | None = None,
    store: ComponentCatalogStore | None = None,
    *,
    kb_search_fn: Callable[..., list[str]] | None = None,
    on_markdown_written: Callable[[Path], None] | None = None,
    vision_client: Any = None,
    vision_model: str = "",
) -> list[str]:
    """将 5 个 H5 React 组件识别工具注册到 FastMCP 实例。"""
    resolved = store or ComponentCatalogStore(root_dir=root_dir, platform="react")
    handlers = _make_h5_handlers(
        lambda: resolved,
        kb_search_fn=kb_search_fn,
        on_markdown_written=on_markdown_written,
        vision_client=vision_client,
        vision_model=vision_model,
    )
    for name in UI_COMPONENT_TOOL_NAMES:
        mcp.tool()(handlers[name])
    return list(UI_COMPONENT_TOOL_NAMES)


def create_harmony_ui_component_langchain_tools(
    root_dir: str | Path | None = None,
    store: ComponentCatalogStore | None = None,
    *,
    kb_search_fn: Callable[..., list[str]] | None = None,
    on_markdown_written: Callable[[Path], None] | None = None,
    vision_client: Any = None,
    vision_model: str = "",
) -> list[Any]:
    """构建 5 个 HarmonyOS 原生组件库 LangChain/LangGraph `@tool`。"""
    from langchain_core.tools import tool

    resolved = store or ComponentCatalogStore(root_dir=root_dir, platform="harmony")
    handlers = _make_harmony_handlers(
        lambda: resolved,
        kb_search_fn=kb_search_fn,
        on_markdown_written=on_markdown_written,
        vision_client=vision_client,
        vision_model=vision_model,
    )
    return [tool(handlers[name]) for name in HARMONY_UI_COMPONENT_TOOL_NAMES]


def register_harmony_ui_component_mcp_tools(
    mcp: Any,
    root_dir: str | Path | None = None,
    store: ComponentCatalogStore | None = None,
    *,
    kb_search_fn: Callable[..., list[str]] | None = None,
    on_markdown_written: Callable[[Path], None] | None = None,
    vision_client: Any = None,
    vision_model: str = "",
) -> list[str]:
    """将 5 个 HarmonyOS 原生组件识别工具注册到 FastMCP 实例。"""
    resolved = store or ComponentCatalogStore(root_dir=root_dir, platform="harmony")
    handlers = _make_harmony_handlers(
        lambda: resolved,
        kb_search_fn=kb_search_fn,
        on_markdown_written=on_markdown_written,
        vision_client=vision_client,
        vision_model=vision_model,
    )
    for name in HARMONY_UI_COMPONENT_TOOL_NAMES:
        mcp.tool()(handlers[name])
    return list(HARMONY_UI_COMPONENT_TOOL_NAMES)


__all__ = [
    "HARMONY_UI_COMPONENT_TOOL_NAMES",
    "UI_COMPONENT_TOOL_NAMES",
    "create_harmony_ui_component_langchain_tools",
    "create_ui_component_langchain_tools",
    "register_harmony_ui_component_mcp_tools",
    "register_ui_component_mcp_tools",
]
