"""Step 13：将知识库封装为标准 LangGraph / LangChain Agent 工具（Agentic RAG）。

对外提供 3 个互补的 `@tool` 工具（支持直接插进任意 LangGraph Agent 的 `ToolNode`）：
1. `list_knowledge_files`     -> 查知识库台账（知道有哪些 kb_id 和文件）
2. `search_knowledge_base`    -> 向量 + 免费 BM25 混合检索 + 父子展开
3. `read_knowledge_document`  -> Agentic RAG 核心武器！看到 `{{REF:doc_id|...}}` 占位符或
                                 `parent_doc_id` 时，让 Agent 自主按需点开完整表格/代码/章节！

设计亮点：
- 每次工具调用内部使用 `with KnowledgeBaseManager(...) as kb:` 随用随开随关，
  彻底避免 Milvus Lite 长连接文件锁冲突；
- 返回给 Agent 的内容同时附带 `doc_id`、`parent_doc_id` 与引用摘要，引导 Agent 自主多跳深挖！
"""

from pathlib import Path
import threading
from typing import Any

from langchain_core.tools import BaseTool, tool

from .kb_manager import KnowledgeBaseManager
from .schemas import NodeType


def create_kb_tools(
    storage_dir: str | Path = "./my_kb_data",
    default_kb_id: str | None = None,
    kb_kwargs: dict[str, Any] | None = None,
) -> list[BaseTool]:
    """创建绑定到指定知识库目录的 3 个标准 LangGraph Agent 工具。

    参数说明：
        storage_dir: 知识库本地存储目录（包含 kb_meta.db 和 kb_milvus.db）
        default_kb_id: 默认知识库 ID（Agent 未显式传 kb_id 时自动使用；为 None 则跨全部知识库查）
        kb_kwargs: 透传给 KnowledgeBaseManager 的额外参数（如 parser_provider、reranker 等）
    """
    resolved_dir = Path(storage_dir)
    extra_kwargs = dict(kb_kwargs or {})
    tool_lock = threading.RLock()

    def _open_kb() -> KnowledgeBaseManager:
        return KnowledgeBaseManager(storage_dir=resolved_dir, **extra_kwargs)

    @tool
    def list_knowledge_files(kb_id: str = "") -> str:
        """查看知识库中已入库的文档清单（包含所属 kb_id、file_id、文件名、状态与切片数）。

        当你不确定知识库里有哪些文档、或者不知道该传什么 kb_id 时，先调用此工具查看目录。
        参数：
            kb_id: 可选，指定要查看的知识库 ID；留空则列出全部知识库的文件。
        """
        target_kb = kb_id.strip() or None
        with tool_lock, _open_kb() as kb:
            records = kb.list_files(kb_id=target_kb)
        if not records:
            scope = f"知识库 '{target_kb}'" if target_kb else "当前知识库存储目录"
            return f"{scope} 中暂无已入库文档。"

        lines = [f"共找到 {len(records)} 份已入库文档："]
        for r in records:
            lines.append(
                f"- kb_id=`{r.kb_id}` | file_id=`{r.file_id}` | 文件名=`{r.file_name}` "
                f"| 状态={r.status} | 卡片={r.doc_count} | 切片={r.chunk_count}"
            )
        return "\n".join(lines)

    @tool
    def search_knowledge_base(
        query: str,
        kb_id: str = "",
        top_k: int = 5,
        search_mode: str = "hybrid",
    ) -> str:
        """在知识库中执行混合检索（向量语义 + BM25 关键词融合 + 父子展开），返回最相关的技术文档与出处。

        参数：
            query: 检索问题或关键词（可包含协议路径、参数名、函数名或自然语言描述）
            kb_id: 可选，限定在指定知识库内检索；留空则使用默认知识库（或全库）
            top_k: 返回条数，默认 5（建议 3~8）
            search_mode: 检索模式，默认 "hybrid"（推荐）；也可选 "bm25"（精确关键词）或 "vector"

        提示：
            如果返回内容中出现 `{{REF:doc_id|类型=...|摘要=...}}` 占位符，或者你想查看某条资料的
            父章节/关联子章节完整详情，请接着调用 `read_knowledge_document(doc_id)` 深入阅读！
        """
        target_kb = kb_id.strip() or default_kb_id
        safe_top_k = max(1, min(int(top_k), 12))
        mode = search_mode if search_mode in ("hybrid", "vector", "bm25") else "hybrid"

        with tool_lock, _open_kb() as kb:
            res = kb.search(
                kb_id=target_kb,
                query=query,
                top_k=safe_top_k,
                search_mode=mode,
            )

        if not res.hits:
            return f"未检索到与 `{query}` 相关的知识库记录（kb_id={target_kb or 'ALL'}, mode={mode}）。建议换个关键词或先调用 list_knowledge_files 查看已有文档。"

        header_lines = [
            f"检索完成（query=`{query}`, kb_id=`{target_kb or 'ALL'}`, mode=`{mode}`, 命中={len(res.hits)}条）：",
            "命中索引（如需读取某条的完整文档卡片或父节点，可把对应 doc_id 传给 read_knowledge_document）：",
        ]
        for idx, h in enumerate(res.hits, start=1):
            path = " / ".join(h.breadcrumbs) if h.breadcrumbs else h.doc_id
            header_lines.append(
                f"  [{idx}] doc_id=`{h.doc_id}` | parent_id=`{h.parent_doc_id or 'None'}` "
                f"| 类型={h.node_type} | 通道={h.retrieval_channel} | 得分={h.score} | 路径={path}"
            )

        return "\n".join(header_lines) + "\n\n---\n\n" + res.assembled_context

    @tool
    def read_knowledge_document(doc_id: str) -> str:
        """按 doc_id 读取单张完整逻辑文档卡片（完整章节正文 / 完整表格 / 完整代码 / 图片说明）。

        适用场景：
        1. 在检索结果里看到 `{{REF:doc_id|类型=子章节|摘要=...}}` 占位符，需要点开查看子章节详情；
        2. 想查看某条命中切片所属的父章节（`parent_id`）的完整上下文。
        参数：
            doc_id: 逻辑文档唯一 ID（如 `f_xxx_doc_0005`）
        """
        cleaned_id = doc_id.strip()
        with tool_lock, _open_kb() as kb:
            doc = kb.docstore.get(cleaned_id)

        if doc is None:
            return f"未找到 doc_id=`{cleaned_id}` 对应的文档卡片，请确认 ID 是否准确。"

        lines = [
            f"### 文档卡片 `{doc.doc_id}`",
            f"- **所属知识库**: `{doc.kb_id}` | **文件**: `{doc.source_id}` (`{doc.file_id}`)",
            f"- **路径**: {doc.breadcrumb_path()}",
            f"- **类型**: `{doc.node_type.value}` | **父节点 parent_id**: `{doc.parent_id or 'None'}`",
        ]
        if doc.surrounding_context:
            lines.append(f"- **紧邻前文**: {doc.surrounding_context}")

        body = doc.content
        if doc.node_type == NodeType.CODE and not body.lstrip().startswith("```"):
            lang = str(doc.meta.get("language", ""))
            body = f"```{lang}\n{body}\n```"

        lines.append("\n**正文内容**：\n" + body)

        if doc.child_refs:
            lines.append("\n**包含的子结构引用（可继续用 read_knowledge_document 展开）**：")
            for ref in doc.child_refs:
                lines.append(f"- `{ref.ref_doc_id}` ({ref.node_type.value}): {ref.summary}")

        return "\n".join(lines)

    return [list_knowledge_files, search_knowledge_base, read_knowledge_document]
