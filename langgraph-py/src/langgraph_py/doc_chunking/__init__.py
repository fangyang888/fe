"""文档结构化与精细化切片模块。

最简生产级知识库用法（SQLite 台账 + SHA-256 幂等去重 + 本地向量缓存 + Milvus Lite）：
    from langgraph_py.doc_chunking import KnowledgeBaseManager

    with KnowledgeBaseManager(storage_dir="./my_kb_data") as kb:
        kb.add_file(kb_id="meiyou_uri", file_path="assets/美柚URI协议大全.md")
        ans = kb.search(kb_id="meiyou_uri", query="获取宝宝月龄用哪个协议？", top_k=3)
        ans.show()
"""

from .config import ChunkingConfig
from .kb_manager import FileIngestReport, KnowledgeBaseManager
from .parsers import AliyunDocMindParser, BaseDocumentParser, MarkdownParser, format_tree
from .pipeline import DocumentChunkingPipeline, PipelineResult
from .retriever import LocalDocStore, OpenAIEmbedder, RetrievalHit, RetrievalResult, StructuredRetriever
from .schemas import ChildRef, Chunk, NodeType, StructuredDocument, TreeNode, build_doc_id, generate_file_id
from .storage import (
    FileRecord,
    SQLiteDocStore,
    SQLiteEmbeddingCache,
    compute_file_sha256,
    compute_text_sha256,
)
from .structurer import DocumentStructurer, format_documents_summary
from .table_normalizer import (
    NormalizedTable,
    TableNormalizer,
    parse_markdown_table,
    render_markdown_table,
)
from .tokenizer import TokenCounter

__all__ = [
    "KnowledgeBaseManager",
    "FileIngestReport",
    "SQLiteDocStore",
    "SQLiteEmbeddingCache",
    "FileRecord",
    "compute_file_sha256",
    "compute_text_sha256",
    "DocumentChunkingPipeline",
    "PipelineResult",
    "BaseDocumentParser",
    "MarkdownParser",
    "AliyunDocMindParser",
    "format_tree",
    "StructuredRetriever",
    "LocalDocStore",
    "OpenAIEmbedder",
    "RetrievalHit",
    "RetrievalResult",
    "ChunkingConfig",
    "NodeType",
    "TreeNode",
    "ChildRef",
    "StructuredDocument",
    "Chunk",
    "build_doc_id",
    "generate_file_id",
    "TokenCounter",
    "DocumentStructurer",
    "format_documents_summary",
    "NormalizedTable",
    "TableNormalizer",
    "parse_markdown_table",
    "render_markdown_table",
]
