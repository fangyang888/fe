"""文档结构化与精细化切片模块。

最简端到端用法（支持 .md / .pdf / .docx / .pptx / 图片等全格式）：
    from langgraph_py.doc_chunking import (
        AliyunDocMindParser,
        DocumentChunkingPipeline,
        StructuredRetriever,
    )

    pipeline = DocumentChunkingPipeline(parser=AliyunDocMindParser())
    result = pipeline.process_file("你的文档.pdf")
"""

from .config import ChunkingConfig
from .parsers import AliyunDocMindParser, BaseDocumentParser, MarkdownParser, format_tree
from .pipeline import DocumentChunkingPipeline, PipelineResult
from .retriever import LocalDocStore, OpenAIEmbedder, RetrievalHit, RetrievalResult, StructuredRetriever
from .schemas import ChildRef, Chunk, NodeType, StructuredDocument, TreeNode
from .structurer import DocumentStructurer, format_documents_summary
from .table_normalizer import (
    NormalizedTable,
    TableNormalizer,
    parse_markdown_table,
    render_markdown_table,
)
from .tokenizer import TokenCounter

__all__ = [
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
    "TokenCounter",
    "DocumentStructurer",
    "format_documents_summary",
    "NormalizedTable",
    "TableNormalizer",
    "parse_markdown_table",
    "render_markdown_table",
]
