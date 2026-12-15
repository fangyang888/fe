"""独立轻量 LLM Wiki 模块（按需沉淀式团队维基百科：Distill / Ingest / Lint）。

本包与 `dev_kb` / `doc_chunking` / `gitlab_code` / `k12_tutor` 完全零耦合，后续可直接整包剥离。
"""

from .compiler import (
    WikiDistillResult,
    WikiLintIssue,
    WikiLintReport,
    distill_qa_to_wiki,
    ingest_markdown_to_wiki,
    lint_wiki,
)
from .mcp_server import create_llm_wiki_mcp_server
from .store import (
    DEFAULT_WIKI_DIR,
    VALID_CATEGORIES,
    WikiCategory,
    WikiPageMeta,
    WikiStore,
    extract_wikilinks,
    slugify_title,
)
from .tools import (
    WIKI_TOOL_NAMES,
    create_wiki_langchain_tools,
    register_wiki_mcp_tools,
)

__all__ = [
    "DEFAULT_WIKI_DIR",
    "VALID_CATEGORIES",
    "WIKI_TOOL_NAMES",
    "WikiCategory",
    "WikiDistillResult",
    "WikiLintIssue",
    "WikiLintReport",
    "WikiPageMeta",
    "WikiStore",
    "create_llm_wiki_mcp_server",
    "create_wiki_langchain_tools",
    "distill_qa_to_wiki",
    "extract_wikilinks",
    "ingest_markdown_to_wiki",
    "lint_wiki",
    "register_wiki_mcp_tools",
    "slugify_title",
]
