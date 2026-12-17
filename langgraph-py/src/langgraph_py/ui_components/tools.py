"""UI 组件识别与知识库标准工具集（同时支持 LangGraph `@tool` 与 FastMCP 注册）。

独立松耦合模块：不强制依赖 `dev_kb` / `doc_chunking`，通过可选回调接入 `dev_kb` 向量库。
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from .crawler import DEFAULT_SECTIONS, crawl_component_site
from .matcher import match_prototype_image as run_match_prototype_image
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


def _make_handlers(
    store_factory: Callable[[], ComponentCatalogStore],
    *,
    kb_search_fn: Callable[[str, int], list[str]] | None = None,
    on_markdown_written: Callable[[Path], None] | None = None,
    vision_client: Any = None,
    vision_model: str = "",
) -> dict[str, Callable[..., str]]:
    def list_ui_components(section: str = "") -> str:
        """列出已抓取入库的 UI 组件目录（默认包含 React Mobile 17 个 + React MY 8 个组件）。

        参数：
            section: 可选，按板块过滤（`react-components` / `react-my` / `React Mobile` / `React MY`），留空返回全部。
        """
        try:
            store = store_factory()
            catalog = store.load_catalog()
            comps = catalog.components
            if section.strip():
                sec = section.strip().lower()
                comps = [c for c in comps if c.section.lower() == sec or c.section_label.lower() == sec]
            if not comps:
                return (
                    f"当前尚未同步 UI 组件目录（目录：`{store.root}`）。"
                    "请先调用 `sync_ui_components` 抓取公司组件文档站。"
                )

            lines = [
                f"已入库 UI 组件共 {len(comps)} 个（最近更新：{catalog.updated_at}，文档站：{catalog.base_url}）："
            ]
            current_group = ""
            for c in comps:
                grp = f"{c.section_label} · {c.category or 'General'}"
                if grp != current_group:
                    current_group = grp
                    lines.append(f"\n### {grp}")
                brief = (c.visual_summary or c.overview or "").replace("\n", " ").strip()[:80]
                overlay_tag = " [浮层]" if c.is_overlay else ""
                lines.append(
                    f"- `{c.component_id}` | **{c.display_title}**{overlay_tag} | "
                    f"包=`{c.package_name}` | Props={len(c.props)} | 截图={len(c.screenshots)}"
                    + (f" | {brief}" if brief else "")
                )
            return "\n".join(lines)
        except Exception as exc:
            return f"列出 UI 组件目录失败（{type(exc).__name__}）：{exc}"

    def get_ui_component_detail(component_id: str) -> str:
        """查看单个 UI 组件的完整规格文档（导入语句、视觉外观特征、完整 Props API 表格、Demo 代码与示例截图路径）。

        参数：
            component_id: 组件 ID（如 `react-components/button`、`react-my/nav-bar`）或组件名（如 `Button`、`NavBar`、`Dialog`）。
        """
        try:
            store = store_factory()
            catalog = store.load_catalog()
            spec = catalog.get(component_id)
            if spec is None:
                return (
                    f"未找到组件 `{component_id}`。"
                    "请先调用 `list_ui_components` 查看所有已入库组件的精确 ID。"
                )
            return render_component_markdown(spec)
        except Exception as exc:
            return f"读取组件详情失败（{type(exc).__name__}）：{exc}"

    def search_ui_components(
        query: str,
        section: str = "",
        top_k: int = 5,
    ) -> str:
        """按视觉外观、业务交互场景、组件名称或 Prop 属性名检索可复用的公司 UI 组件。

        参数：
            query: 描述或关键词（如 `底部操作菜单 取消按钮`、`顶部返回导航栏`、`plain 描边按钮 radius`）
            section: 可选，限定板块（`react-components` 或 `react-my`）
            top_k: 返回条数，默认 5（1~12）
        """
        try:
            store = store_factory()
            catalog = store.load_catalog()
            if not catalog.components:
                return "UI 组件目录为空，请先调用 `sync_ui_components` 抓取组件库文档。"

            safe_k = max(1, min(int(top_k), 12))
            by_id = {c.component_id: c for c in catalog.components}
            merged: dict[str, tuple[float, list[str]]] = {}

            # 1. 本地多字段词法与同义词打分
            for comp, sc in store.search_local(query, top_k=safe_k * 2, section=section, catalog=catalog):
                merged[comp.component_id] = (sc, ["catalog_lexical"])

            # 2. 若已注入 dev_kb 混合检索回调，融合向量语义召回
            if kb_search_fn is not None:
                try:
                    kb_ids = kb_search_fn(query, safe_k)
                    for rank, cid in enumerate(kb_ids or []):
                        comp = by_id.get(cid) or catalog.get(cid)
                        if comp is None:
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
            if not ranked:
                return f"未检索到与 `{query}` 相关的 UI 组件，可尝试换描述或调用 `list_ui_components` 查看全部组件。"

            lines = [f"组件检索结果（query=`{query}`，命中 {len(ranked)} 个）："]
            for idx, (cid, (sc, srcs)) in enumerate(ranked, start=1):
                c = by_id[cid]
                props_preview = ", ".join(p.name for p in c.props[:10])
                lines.append(
                    f"\n[{idx}] **`{c.component_id}` · {c.display_title}**（score={sc} | 通道={'+'.join(srcs)}）\n"
                    f"- 导入：`{c.import_statement}` | 文档：{c.doc_url}\n"
                    f"- 外观/用途：{c.visual_summary or c.overview or '无'}\n"
                    f"- 关键 Props：{props_preview or '见详情'}（共 {len(c.props)} 项，调用 `get_ui_component_detail` 查看完整表与代码）"
                )
            return "\n".join(lines)
        except Exception as exc:
            return f"检索 UI 组件失败（{type(exc).__name__}）：{exc}"

    def match_prototype_image(
        image_path: str = "",
        image_base64: str = "",
        user_hint: str = "",
        max_regions: int = 10,
        verify_visual: bool = True,
    ) -> str:
        """上传/指定一张产品原型图或 UI 设计截图，自动拆解页面控件并通过「示例图视觉比对 + Props 文档真值核验」输出组件复用方案与可复制 TSX 代码。

        参数：
            image_path: 本地原型图片绝对路径（如 `/Users/.../prototype.png`），与 `image_base64` 二选一
            image_base64: 可选，图片的 Base64 字符串或 `data:image/png;base64,...` DataURL
            user_hint: 可选，补充关注重点（如 `重点看顶部导航栏和底部弹窗`）
            max_regions: 最多拆解并核验的区域数，默认 10（1~16）
            verify_visual: 是否启用示例截图图对图视觉复核，默认 True（推荐开启）
        """
        try:
            store = store_factory()
            report = run_match_prototype_image(
                image_path=image_path.strip() or None,
                image_base64=image_base64.strip() or None,
                store=store,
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
            return f"原型图组件识别失败（{type(exc).__name__}）：{exc}"

    def sync_ui_components(
        sections: str = "react-components,react-my",
        enable_vision_caption: bool = True,
        base_url: str = DEFAULT_DOCS_BASE_URL,
    ) -> str:
        """按需从公司组件库在线文档站抓取/增量刷新组件文档、Props 表、示例截图与视觉描述，并同步索引到 `dev_kb`（`ui_components` 分库）。

        参数：
            sections: 逗号分隔的板块名，默认 `react-components,react-my`（对应 React Mobile 17 个 + React MY 8 个组件）
            enable_vision_caption: 是否为组件截图生成视觉外观描述与同义词（带 SHA-256 缓存，未变截图 0 费用），默认 True
            base_url: 组件库文档站首页地址
        """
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
            return f"同步组件文档站失败（{type(exc).__name__}）：{exc}"

    return {
        "list_ui_components": list_ui_components,
        "get_ui_component_detail": get_ui_component_detail,
        "search_ui_components": search_ui_components,
        "match_prototype_image": match_prototype_image,
        "sync_ui_components": sync_ui_components,
    }


def create_ui_component_langchain_tools(
    root_dir: str | Path | None = None,
    store: ComponentCatalogStore | None = None,
    *,
    kb_search_fn: Callable[[str, int], list[str]] | None = None,
    on_markdown_written: Callable[[Path], None] | None = None,
    vision_client: Any = None,
    vision_model: str = "",
) -> list[Any]:
    """构建 5 个标准 LangChain/LangGraph `@tool`。"""
    from langchain_core.tools import tool

    resolved = store or ComponentCatalogStore(root_dir=root_dir)
    handlers = _make_handlers(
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
    kb_search_fn: Callable[[str, int], list[str]] | None = None,
    on_markdown_written: Callable[[Path], None] | None = None,
    vision_client: Any = None,
    vision_model: str = "",
) -> list[str]:
    """将 5 个 UI 组件识别工具注册到任意 FastMCP 实例。"""
    resolved = store or ComponentCatalogStore(root_dir=root_dir)
    handlers = _make_handlers(
        lambda: resolved,
        kb_search_fn=kb_search_fn,
        on_markdown_written=on_markdown_written,
        vision_client=vision_client,
        vision_model=vision_model,
    )
    for name in UI_COMPONENT_TOOL_NAMES:
        mcp.tool()(handlers[name])
    return list(UI_COMPONENT_TOOL_NAMES)


__all__ = [
    "UI_COMPONENT_TOOL_NAMES",
    "create_ui_component_langchain_tools",
    "register_ui_component_mcp_tools",
]
