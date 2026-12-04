"""Step 7：文档结构化与精细化切片总装流水线（唯一对外入口）。

设计目标：
把前面十几个内部文件全部藏在后台，对外只暴露一个极简总开关 `DocumentChunkingPipeline`！
以后你只需要记住这 3 行代码，就能处理任意 Markdown 文档：

    from langgraph_py.doc_chunking import DocumentChunkingPipeline

    pipeline = DocumentChunkingPipeline()
    result = pipeline.process_file("你的文档.md")
    result.save_json("./output")   # 生成 documents.json 和 chunks.json
"""

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from .chunkers import BaseChunker, CodeChunker, ImageChunker, TableChunker, TextChunker
from .config import ChunkingConfig
from .parsers import BaseDocumentParser, MarkdownParser
from .schemas import Chunk, NodeType, StructuredDocument, TreeNode, generate_file_id
from .structurer import DocumentStructurer
from .tokenizer import TokenCounter


class PipelineResult(BaseModel):
    """流水线单篇文档的处理结果（同时包含 3 个阶段的产物，按需取用）。"""

    source_id: str
    kb_id: str = "default"
    file_id: str = ""
    tree: TreeNode
    documents: list[StructuredDocument] = Field(default_factory=list)
    chunks: list[Chunk] = Field(default_factory=list)

    def stats(self) -> dict[str, Any]:
        """快速统计本篇文档的拆解与切片情况。"""
        by_type: dict[str, int] = {}
        for c in self.chunks:
            key = c.node_type.value
            by_type[key] = by_type.get(key, 0) + 1

        indexable_docs = sum(1 for d in self.documents if d.indexable)
        skipped_shells = len(self.documents) - indexable_docs
        max_tokens = max((c.token_count for c in self.chunks), default=0)

        return {
            "source_id": self.source_id,
            "kb_id": self.kb_id,
            "file_id": self.file_id,
            "total_documents": len(self.documents),
            "indexable_documents": indexable_docs,
            "skipped_empty_shells": skipped_shells,
            "total_chunks": len(self.chunks),
            "chunks_by_type": by_type,
            "max_chunk_tokens": max_tokens,
        }

    def summary(self) -> str:
        """返回人类一眼能看懂的处理结果摘要。"""
        s = self.stats()
        type_str = ", ".join(f"{k}={v}" for k, v in s["chunks_by_type"].items())
        id_tag = f" [kb={s['kb_id']} | file={s['file_id']}]" if s["file_id"] else ""
        return (
            f"📄 文档: {s['source_id']}{id_tag}\n"
            f"  ├─ 逻辑文档 (DocStore): 共 {s['total_documents']} 张 "
            f"(可检索 {s['indexable_documents']} / 空壳跳过 {s['skipped_empty_shells']})\n"
            f"  └─ 精细切片 (向量库)  : 共 {s['total_chunks']} 块 "
            f"[{type_str}] | 最大块 {s['max_chunk_tokens']} tokens"
        )

    def save_json(self, output_dir: str | Path) -> tuple[Path, Path]:
        """一键把 documents 和 chunks 导出为标准 JSON 文件。"""
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)

        docs_path = out / "documents.json"
        chunks_path = out / "chunks.json"

        docs_path.write_text(
            json.dumps([d.model_dump(mode="json") for d in self.documents], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        chunks_path.write_text(
            json.dumps([c.model_dump(mode="json") for c in self.chunks], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return docs_path, chunks_path


class DocumentChunkingPipeline:
    """文档结构化与精细化切片一键流水线。

    内部自动串联 3 个黑盒：
        黑盒 1: Parser (默认 MarkdownParser)     -> TreeNode
        黑盒 2: DocumentStructurer               -> list[StructuredDocument]
        黑盒 3: 4 类模态 Chunker (按类型自动分发)  -> list[Chunk]
    """

    def __init__(
        self,
        config: ChunkingConfig | None = None,
        parser: BaseDocumentParser | None = None,
    ) -> None:
        self.config = config or ChunkingConfig()
        self.token_counter = TokenCounter(self.config.encoding_name)

        # 黑盒 1：文档解析器（以后接 PDF，只需传 parser=PDFParser()，其他零改动！）
        self.parser: BaseDocumentParser = parser or MarkdownParser()

        # 黑盒 2：结构化拆解器
        self.structurer = DocumentStructurer(
            config=self.config,
            token_counter=self.token_counter,
        )

        # 黑盒 3：按节点类型自动路由的 4 个精细化切片器
        text_chunker = TextChunker(config=self.config, token_counter=self.token_counter)
        self._chunker_map: dict[NodeType, BaseChunker] = {
            NodeType.PAGE: text_chunker,
            NodeType.HEADING: text_chunker,
            NodeType.IMAGE: ImageChunker(config=self.config, token_counter=self.token_counter),
            NodeType.CODE: CodeChunker(config=self.config, token_counter=self.token_counter),
            NodeType.TABLE: TableChunker(config=self.config, token_counter=self.token_counter),
        }

    def process_tree(
        self,
        tree: TreeNode,
        source_id: str = "untitled.md",
        kb_id: str = "default",
        file_id: str | None = None,
    ) -> PipelineResult:
        """从标准结构树 TreeNode 出发，执行黑盒 2（结构化）+ 黑盒 3（精细切片）。

        三级隔离保障：
        如果外部未指定 file_id，自动生成全局唯一的 `f_xxxxxxxxxxxx`，
        确保同一知识库导入成百上千篇文档时，doc_id 和 chunk_id 绝对不会撞车！
        """
        resolved_file_id = file_id if file_id is not None else generate_file_id()

        # 2) 黑盒 2：拆解成带父引用、子占位、面包屑、紧邻前文与三级隔离 ID 的逻辑文档列表
        documents = self.structurer.structure(
            tree,
            source_id=source_id,
            kb_id=kb_id,
            file_id=resolved_file_id,
        )

        # 3) 黑盒 3：把每张卡片按自身类型发给对应的精细切片器
        chunks: list[Chunk] = []
        for doc in documents:
            if not doc.indexable:
                continue
            chunker = self._chunker_map.get(doc.node_type)
            if chunker is not None:
                chunks.extend(chunker.chunk(doc))

        return PipelineResult(
            source_id=source_id,
            kb_id=kb_id,
            file_id=resolved_file_id,
            tree=tree,
            documents=documents,
            chunks=chunks,
        )

    def process_text(
        self,
        content: str,
        source_id: str = "untitled.md",
        page_title: str | None = None,
        kb_id: str = "default",
        file_id: str | None = None,
    ) -> PipelineResult:
        """输入文档字符串，一步产出带三级隔离 ID 的 tree + documents + chunks。"""
        tree = self.parser.parse(content=content, source_id=source_id, page_title=page_title)
        return self.process_tree(tree=tree, source_id=source_id, kb_id=kb_id, file_id=file_id)

    def process_file(
        self,
        file_path: str | Path,
        page_title: str | None = None,
        encoding: str = "utf-8",
        kb_id: str = "default",
        file_id: str | None = None,
    ) -> PipelineResult:
        """输入本地文件路径（支持 .md / .pdf / .docx / .pptx / 图片等任意格式），一步产出结果。

        关键设计：
        直接把文件路径交给 `self.parser.parse_file(...)`，不再强行做 UTF-8 文本读取，
        这样二进制文件（PDF / Word / PPT / 图片）就能无缝接入！
        """
        path = Path(file_path)
        resolved_title = page_title or path.stem
        tree = self.parser.parse_file(
            file_path=path,
            page_title=resolved_title,
            encoding=encoding,
        )
        return self.process_tree(
            tree=tree,
            source_id=path.name,
            kb_id=kb_id,
            file_id=file_id,
        )
