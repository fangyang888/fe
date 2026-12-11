"""文档结构化与精细化切片模块（完整多格式 RAG 知识库引擎）。

最简生产级完整问答闭环（免费 Docling/可切阿里云 + SQLite/缓存 + 向量/BM25混合检索 + 大模型带出处回答）：
    from langgraph_py.doc_chunking import KnowledgeBaseManager

    with KnowledgeBaseManager(storage_dir="./my_kb_data") as kb:
        kb.add_file(kb_id="meiyou_uri", file_path="assets/美柚URI协议大全.md")
        qa = kb.ask(kb_id="meiyou_uri", question="获取宝宝月龄用哪个协议？需要传什么参数？")
        qa.show()
"""

from .agent_graph import DEFAULT_AGENT_SYSTEM_PROMPT, build_kb_agent
from .agent_tools import create_kb_tools
from .config import ChunkingConfig
from .feishu_sync import FeishuSyncSummary, FeishuWikiSyncer
from .textbook_sync import (
    ChinaTextbookSyncer,
    PRIMARY_CORE_PREFIXES,
    RemotePart,
    TextbookEntry,
    TextbookIngestSummary,
    TextbookManifest,
    TextbookSyncSummary,
    group_remote_blobs,
    parse_textbook_metadata,
)
from .hybrid import BM25Retriever, BaseReranker, HTTPReranker, rrf_fuse_ranked_lists, tokenize_for_bm25
from .kb_manager import FileIngestReport, KnowledgeBaseManager
from .parsers import (
    AliyunDocMindParser,
    BaseDocumentParser,
    DoclingParser,
    FeishuAPIError,
    FeishuClient,
    FeishuDocParser,
    MarkdownParser,
    ParserProvider,
    create_parser,
    extract_wiki_node_token,
    format_tree,
    resolve_parser_provider,
)
from .pipeline import DocumentChunkingPipeline, PipelineResult
from .qa import DEFAULT_RAG_SYSTEM_PROMPT, QAResult, QASource, RAGAnswerer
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
    "build_kb_agent",
    "create_kb_tools",
    "DEFAULT_AGENT_SYSTEM_PROMPT",
    "KnowledgeBaseManager",
    "FileIngestReport",
    "FeishuWikiSyncer",
    "FeishuSyncSummary",
    "ChinaTextbookSyncer",
    "PRIMARY_CORE_PREFIXES",
    "RemotePart",
    "TextbookEntry",
    "TextbookIngestSummary",
    "TextbookManifest",
    "TextbookSyncSummary",
    "group_remote_blobs",
    "parse_textbook_metadata",
    "FeishuClient",
    "FeishuAPIError",
    "FeishuDocParser",
    "extract_wiki_node_token",
    "RAGAnswerer",
    "QAResult",
    "QASource",
    "DEFAULT_RAG_SYSTEM_PROMPT",
    "BM25Retriever",
    "BaseReranker",
    "HTTPReranker",
    "rrf_fuse_ranked_lists",
    "tokenize_for_bm25",
    "SQLiteDocStore",
    "SQLiteEmbeddingCache",
    "FileRecord",
    "compute_file_sha256",
    "compute_text_sha256",
    "DocumentChunkingPipeline",
    "PipelineResult",
    "BaseDocumentParser",
    "MarkdownParser",
    "DoclingParser",
    "AliyunDocMindParser",
    "ParserProvider",
    "create_parser",
    "resolve_parser_provider",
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
