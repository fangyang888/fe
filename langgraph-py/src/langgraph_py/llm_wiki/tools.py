"""LLM Wiki 标准工具集（同时支持 LangChain/LangGraph `@tool` 与 FastMCP 注册）。

独立模块：不依赖 `dev_kb` / `doc_chunking` / `gitlab_code`，可独立运行或松耦合挂载。
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from .compiler import distill_qa_to_wiki, lint_wiki
from .store import WikiStore

WIKI_TOOL_NAMES = (
    "wiki_read_index",
    "wiki_read_page",
    "wiki_save_note",
    "wiki_lint",
)


def _make_handlers(
    store_factory: Callable[[], WikiStore],
    on_saved: Callable[[Path], None] | None = None,
) -> dict[str, Callable[..., str]]:
    def wiki_read_index() -> str:
        """读取团队 LLM Wiki 总导航目录（`index.md`），快速查看已沉淀的排障案例与业务专题。"""
        try:
            store = store_factory()
            return store.read_index()
        except Exception as exc:
            return f"读取 Wiki 目录失败（{type(exc).__name__}）：{exc}"

    def wiki_read_page(page_path: str) -> str:
        """按相对路径（如 `troubleshooting/xxx.md`）、slug 或标题读取完整 Wiki 页面内容。"""
        try:
            store = store_factory()
            found = store.read_page(page_path)
            if found is None:
                return f"未找到 Wiki 页面 `{page_path}`，请先调用 `wiki_read_index` 查看可用目录。"
            rel, content = found
            return f"### Wiki 页面 `{rel}`\n\n{content}"
        except Exception as exc:
            return f"读取 Wiki 页面失败（{type(exc).__name__}）：{exc}"

    def wiki_save_note(
        title: str,
        content: str,
        category: str = "troubleshooting",
        summary: str = "",
        tags: str = "",
        sources: str = "",
    ) -> str:
        """将已验证的排障复盘或跨文档业务专题沉淀到 LLM Wiki（自动更新 `index.md` 与 `log.md`）。

        参数：
            title: 简洁中文标题（如 `宝宝辅食接口空指针排障复盘`）
            content: 结构化 Markdown 正文（建议包含现象、根因、涉及文件行号、修复方案）
            category: `troubleshooting`（排障案例，默认）或 `topics`（业务专题）
            summary: 可选，一句话摘要
            tags: 可选，逗号分隔标签（如 `node-tools,baby-food`）
            sources: 可选，逗号分隔引用来源
        """
        try:
            store = store_factory()
            cat = category if category in ("troubleshooting", "topics") else "topics"
            tag_list = [t.strip() for t in (tags or "").replace("，", ",").split(",") if t.strip()]
            src_list = [s.strip() for s in (sources or "").replace("，", ",").split(",") if s.strip()]
            rel, abs_path, action = store.write_page(
                title=title,
                body_markdown=content,
                category=cat,  # type: ignore[arg-type]
                summary=summary,
                tags=tag_list,
                sources=src_list,
                log_action="SAVE",
            )
            if on_saved is not None:
                try:
                    on_saved(abs_path)
                except Exception:
                    pass
            return f"✅ 已沉淀到 LLM Wiki：`{rel}`（{action}），并已同步更新 `index.md` 与 `log.md`。"
        except Exception as exc:
            return f"写入 Wiki 页面失败（{type(exc).__name__}）：{exc}"

    def wiki_lint(auto_fix_index: bool = False) -> str:
        """执行 LLM Wiki 结构体检（检查断链、孤儿页、重复标题与超期排障案例，0 LLM 费用）。"""
        try:
            store = store_factory()
            report = lint_wiki(store, auto_fix_index=auto_fix_index, use_llm=False)
            return report.to_markdown()
        except Exception as exc:
            return f"Wiki 巡检失败（{type(exc).__name__}）：{exc}"

    return {
        "wiki_read_index": wiki_read_index,
        "wiki_read_page": wiki_read_page,
        "wiki_save_note": wiki_save_note,
        "wiki_lint": wiki_lint,
    }


def create_wiki_langchain_tools(
    wiki_dir: str | Path | None = None,
    store: WikiStore | None = None,
    on_saved: Callable[[Path], None] | None = None,
) -> list[Any]:
    """构建 4 个标准 LangChain/LangGraph `@tool`。"""
    from langchain_core.tools import tool

    resolved = store or WikiStore(wiki_dir=wiki_dir)
    handlers = _make_handlers(lambda: resolved, on_saved=on_saved)
    return [tool(handlers[name]) for name in WIKI_TOOL_NAMES]


def register_wiki_mcp_tools(
    mcp: Any,
    wiki_dir: str | Path | None = None,
    store: WikiStore | None = None,
    on_saved: Callable[[Path], None] | None = None,
) -> list[str]:
    """将 4 个 LLM Wiki 工具注册到任意 FastMCP 实例。"""
    resolved = store or WikiStore(wiki_dir=wiki_dir)
    handlers = _make_handlers(lambda: resolved, on_saved=on_saved)
    for name in WIKI_TOOL_NAMES:
        mcp.tool()(handlers[name])
    return list(WIKI_TOOL_NAMES)


__all__ = [
    "WIKI_TOOL_NAMES",
    "create_wiki_langchain_tools",
    "distill_qa_to_wiki",
    "register_wiki_mcp_tools",
]
