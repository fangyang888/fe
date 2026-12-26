"""知识库总管家（KnowledgeBaseManager）：SQLite 台账 + SHA-256 幂等去重 + 本地向量缓存 + Milvus Lite。

以后管理任意多篇文档、多个知识库，只需要记住这 1 个入口：

    from langgraph_py.doc_chunking import KnowledgeBaseManager

    with KnowledgeBaseManager(storage_dir="./my_kb_data") as kb:
        kb.add_file(kb_id="meiyou_uri", file_path="assets/美柚URI协议大全.md")
        kb.add_file(kb_id="frontend",   file_path="assets/JavaScript学习文档.md")
        ans = kb.search(kb_id="meiyou_uri", query="获取宝宝月龄用哪个协议？", top_k=3)
        ans.show()

核心省钱与防错保障：
1. 【三级隔离】：所有文档自动带 kb_id -> file_id -> {file_id}_doc_0001_chunk_000，绝不撞车；
2. 【SHA-256 幂等去重】：同一文件没改内容重复 add_file -> 0 费用秒跳过！改了内容重传 -> 自动先删旧版再入新版！
3. 【SQLite 本地向量缓存】：哪怕修改了一篇大文档里的其中 2 段话，其余未改动的几千个 Chunk 全部 0 费用命中本地缓存！
4. 【安全删除顺序】：delete_file 严格遵循“先删 Milvus -> 再删父子卡片 -> 最后删文件台账”，绝不留悬空脏数据；
5. 【with 自动释放锁】：用 `with KnowledgeBaseManager(...) as kb:` 结束自动关闭连接，告别 Milvus Lite 文件锁报错！
"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from .config import ChunkingConfig
from .hybrid import BaseReranker
from .parsers import BaseDocumentParser, create_parser
from .pipeline import DocumentChunkingPipeline
from .qa import QAResult, RAGAnswerer
from .retriever import OpenAIEmbedder, RetrievalResult, StructuredRetriever
from .schemas import TreeNode, generate_file_id
from .storage import FileRecord, SQLiteDocStore, SQLiteEmbeddingCache, compute_file_sha256, compute_text_sha256


class FileIngestReport(BaseModel):
    """单次文件入库的执行报告（一眼看清是新增、跳过还是更新，以及省了多少次向量 API！）。"""

    action: str  # "added" | "skipped" | "updated"
    kb_id: str
    file_id: str
    file_name: str
    content_hash: str
    doc_count: int = 0
    chunk_count: int = 0
    cache_hits: int = 0
    api_embedded: int = 0

    def summary(self) -> str:
        action_label = {
            "added": "🆕 新增入库",
            "skipped": "⏭️  指纹未变，0 费用秒跳过",
            "updated": "🔄 内容已变更，已清理旧版并更新入库",
        }.get(self.action, self.action)
        return (
            f"{action_label} | kb={self.kb_id} | file={self.file_name} ({self.file_id})\n"
            f"   文档卡片={self.doc_count} | 切片={self.chunk_count} | "
            f"向量缓存命中={self.cache_hits} | 实际调API={self.api_embedded}"
        )


class KnowledgeBaseManager:
    """多知识库一体化管理器（整合解析、切片、SQLite 台账/卡片/缓存与 Milvus Lite）。"""

    def __init__(
        self,
        storage_dir: str | Path = "./kb_storage",
        config: ChunkingConfig | None = None,
        parser: BaseDocumentParser | None = None,
        parser_provider: str | None = None,
        parser_kwargs: dict[str, Any] | None = None,
        embedder: Any = None,
        reranker: BaseReranker | None = None,
        answerer: RAGAnswerer | None = None,
        collection_name: str = "doc_chunks",
    ) -> None:
        self.storage_dir = Path(storage_dir)
        self.storage_dir.mkdir(parents=True, exist_ok=True)

        self.meta_db_path = self.storage_dir / "kb_meta.db"
        self.milvus_db_path = self.storage_dir / "kb_milvus.db"

        # 1) SQLite 单文件托管 4 张表：kb_files、kb_documents、kb_chunks(BM25)、embedding_cache
        self.docstore = SQLiteDocStore(self.meta_db_path)
        self.embed_cache = SQLiteEmbeddingCache(self.meta_db_path)

        # 2) 解析与切片流水线：支持 3 种方式自由切换解析器（显式 parser > parser_provider > .env DOC_PARSER_PROVIDER > 默认 docling）
        resolved_parser = parser or create_parser(parser_provider, **(parser_kwargs or {}))
        self.pipeline = DocumentChunkingPipeline(
            config=config,
            parser=resolved_parser,
        )

        # 3) 带本地向量缓存的 Embedder + Milvus/BM25 混合检索器 + 可选 Reranker + 懒加载大模型问答器
        self.embedder = embedder if embedder is not None else OpenAIEmbedder(cache=self.embed_cache)
        self.reranker = reranker
        self._answerer = answerer
        self.retriever = StructuredRetriever(
            db_path=self.milvus_db_path,
            docstore=self.docstore,
            collection_name=collection_name,
            embedder=self.embedder,
            token_counter=self.pipeline.token_counter,
        )

    @property
    def parser_name(self) -> str:
        """返回当前正在使用的解析器类名（如 'DoclingParser' 或 'AliyunDocMindParser'）。"""
        return type(self.pipeline.parser).__name__

    def switch_parser(
        self,
        provider: str | BaseDocumentParser,
        **kwargs: Any,
    ) -> str:
        """运行时一键热切换文档解析器！

        示例：
            kb.switch_parser("aliyun")                 # 随时切回阿里云文档解析（大模型版）
            kb.switch_parser("docling", enable_ocr=False)  # 切回本地免费 Docling（纯电子版提速）
            kb.switch_parser("markdown")               # 切回纯本地 Markdown
        """
        new_parser = provider if isinstance(provider, BaseDocumentParser) else create_parser(provider, **kwargs)
        self.pipeline.parser = new_parser
        return self.parser_name

    def add_file(
        self,
        kb_id: str,
        file_path: str | Path,
        page_title: str | None = None,
        force: bool = False,
    ) -> FileIngestReport:
        """幂等导入单篇文档（支持 .md / .txt / .pdf / .docx / .pptx / 图片）：
        - 同名文件且 SHA-256 一致且状态 ready（且 force=False） -> 直接跳过（0 费用）！
        - 同名文件但 SHA-256 变了（或 force=True）              -> 先删旧版再入新版！
        - 全新文件                                              -> 分配唯一 file_id 入库！
        """
        path = Path(file_path).resolve()
        if not path.exists():
            raise FileNotFoundError(f"找不到待导入文件: {path}")

        file_name = path.name
        content_hash = compute_file_sha256(path)
        existing = self.docstore.get_file_by_name(kb_id=kb_id, file_name=file_name)

        # 情况 1：一字未改重复上传 -> 0 费用秒跳过！
        if existing and existing.status == "ready" and existing.content_hash == content_hash and not force:
            return FileIngestReport(
                action="skipped",
                kb_id=kb_id,
                file_id=existing.file_id,
                file_name=file_name,
                content_hash=content_hash,
                doc_count=existing.doc_count,
                chunk_count=existing.chunk_count,
                cache_hits=0,
                api_embedded=0,
            )

        # 情况 2：内容更新（或上次失败重传 / 强制重跑）-> 先安全清理旧版本
        action = "added"
        if existing:
            self.delete_file(existing.file_id)
            action = "updated"

        # 情况 3：状态机写入 indexing -> 切片 -> 向量化入库 -> 标记 ready（异常则记 failed）
        new_file_id = generate_file_id()
        self.docstore.upsert_file_record(
            FileRecord(
                file_id=new_file_id,
                kb_id=kb_id,
                file_name=file_name,
                file_path=str(path),
                content_hash=content_hash,
                status="indexing",
            )
        )

        try:
            result = self.pipeline.process_file(
                file_path=path,
                page_title=page_title,
                kb_id=kb_id,
                file_id=new_file_id,
            )
            indexed_chunks = self.retriever.index_result(result)
            cache_hits = getattr(self.embedder, "last_cache_hits", 0)
            api_embedded = getattr(self.embedder, "last_api_embedded", indexed_chunks)

            self.docstore.upsert_file_record(
                FileRecord(
                    file_id=new_file_id,
                    kb_id=kb_id,
                    file_name=file_name,
                    file_path=str(path),
                    content_hash=content_hash,
                    status="ready",
                    doc_count=len(result.documents),
                    chunk_count=indexed_chunks,
                )
            )
            return FileIngestReport(
                action=action,
                kb_id=kb_id,
                file_id=new_file_id,
                file_name=file_name,
                content_hash=content_hash,
                doc_count=len(result.documents),
                chunk_count=indexed_chunks,
                cache_hits=cache_hits,
                api_embedded=api_embedded,
            )
        except Exception as exc:
            # 失败时记录清晰错误原因，方便排查与下次自动重试
            self.docstore.upsert_file_record(
                FileRecord(
                    file_id=new_file_id,
                    kb_id=kb_id,
                    file_name=file_name,
                    file_path=str(path),
                    content_hash=content_hash,
                    status="failed",
                    error_msg=f"{type(exc).__name__}: {exc}",
                )
            )
            raise

    def add_tree(
        self,
        kb_id: str,
        tree: TreeNode,
        file_name: str,
        content_hash: str | None = None,
        file_path: str = "",
        force: bool = False,
    ) -> FileIngestReport:
        """幂等导入已解析好的标准结构树 TreeNode（专为飞书云文档等远程结构化数据源设计）。

        与 `add_file` 共享完全相同的三级隔离、指纹幂等跳过、旧版自动清理与本地向量缓存机制：
        - 同 `kb_id` + `file_name` 且 `content_hash` 未变且状态 ready（且 force=False） -> 0 费用秒跳过；
        - `content_hash` 变更（或 force=True）                                        -> 先删旧版再入新版；
        - 全新文档                                                                    -> 分配唯一 `file_id` 入库。
        """
        resolved_hash = content_hash or compute_text_sha256(tree.model_dump_json())
        existing = self.docstore.get_file_by_name(kb_id=kb_id, file_name=file_name)

        if existing and existing.status == "ready" and existing.content_hash == resolved_hash and not force:
            return FileIngestReport(
                action="skipped",
                kb_id=kb_id,
                file_id=existing.file_id,
                file_name=file_name,
                content_hash=resolved_hash,
                doc_count=existing.doc_count,
                chunk_count=existing.chunk_count,
                cache_hits=0,
                api_embedded=0,
            )

        action = "added"
        if existing:
            self.delete_file(existing.file_id)
            action = "updated"

        new_file_id = generate_file_id()
        self.docstore.upsert_file_record(
            FileRecord(
                file_id=new_file_id,
                kb_id=kb_id,
                file_name=file_name,
                file_path=file_path or file_name,
                content_hash=resolved_hash,
                status="indexing",
            )
        )

        try:
            result = self.pipeline.process_tree(
                tree=tree,
                source_id=file_name,
                kb_id=kb_id,
                file_id=new_file_id,
            )
            indexed_chunks = self.retriever.index_result(result)
            cache_hits = getattr(self.embedder, "last_cache_hits", 0)
            api_embedded = getattr(self.embedder, "last_api_embedded", indexed_chunks)

            self.docstore.upsert_file_record(
                FileRecord(
                    file_id=new_file_id,
                    kb_id=kb_id,
                    file_name=file_name,
                    file_path=file_path or file_name,
                    content_hash=resolved_hash,
                    status="ready",
                    doc_count=len(result.documents),
                    chunk_count=indexed_chunks,
                )
            )
            return FileIngestReport(
                action=action,
                kb_id=kb_id,
                file_id=new_file_id,
                file_name=file_name,
                content_hash=resolved_hash,
                doc_count=len(result.documents),
                chunk_count=indexed_chunks,
                cache_hits=cache_hits,
                api_embedded=api_embedded,
            )
        except Exception as exc:
            self.docstore.upsert_file_record(
                FileRecord(
                    file_id=new_file_id,
                    kb_id=kb_id,
                    file_name=file_name,
                    file_path=file_path or file_name,
                    content_hash=resolved_hash,
                    status="failed",
                    error_msg=f"{type(exc).__name__}: {exc}",
                )
            )
            raise

    def add_folder(
        self,
        kb_id: str,
        folder_path: str | Path,
        extensions: tuple[str, ...] = (".md", ".txt", ".pdf", ".docx", ".pptx"),
        recursive: bool = False,
        force: bool = False,
    ) -> list[FileIngestReport]:
        """一键批量导入整个文件夹的文档（支持跳过未变更文件）。"""
        folder = Path(folder_path)
        if not folder.is_dir():
            raise NotADirectoryError(f"不是有效文件夹: {folder}")

        ext_set = {e.lower() for e in extensions}
        iterator = folder.rglob("*") if recursive else folder.iterdir()
        files = sorted(p for p in iterator if p.is_file() and p.suffix.lower() in ext_set)

        reports: list[FileIngestReport] = []
        for f in files:
            reports.append(self.add_file(kb_id=kb_id, file_path=f, force=force))
        return reports

    def list_files(self, kb_id: str | None = None) -> list[FileRecord]:
        """查看知识库里的文件台账清单。"""
        return self.docstore.list_files(kb_id=kb_id)

    def list_documents(
        self,
        kb_id: str | None = None,
        file_id: str | None = None,
        node_type: str | None = None,
    ) -> list[Any]:
        """按知识库/文件/节点类型列出逻辑文档卡片（便于读取教材章节目录与按节讲解）。"""
        return self.docstore.list_documents(kb_id=kb_id, file_id=file_id, node_type=node_type)

    def delete_file(self, file_id: str) -> bool:
        """安全删除单篇文档（黄金顺序：先删 Milvus -> 再删 SQLite 卡片 -> 最后删文件台账）。"""
        self.retriever.delete_by_file(file_id)
        return self.docstore.delete_file_record(file_id)

    def search(
        self,
        kb_id: str | None,
        query: str,
        top_k: int = 3,
        kb_ids: list[str] | None = None,
        file_id: str | None = None,
        node_type: str | None = None,
        search_mode: str = "hybrid",
        min_rerank_score: float | None = None,
        expand_parent: bool = True,
        expand_children: bool = True,
        max_context_tokens: int = 2500,
    ) -> RetrievalResult:
        """按知识库隔离检索（支持单库 kb_id、多库联查 kb_ids 或全库 None）+ 父子展开。"""
        return self.retriever.search(
            query=query,
            top_k=top_k,
            kb_id=kb_id,
            kb_ids=kb_ids,
            file_id=file_id,
            node_type=node_type,
            search_mode=search_mode,
            reranker=self.reranker,
            min_rerank_score=min_rerank_score,
            expand_parent=expand_parent,
            expand_children=expand_children,
            max_context_tokens=max_context_tokens,
        )

    def _get_answerer(self) -> RAGAnswerer:
        if self._answerer is None:
            self._answerer = RAGAnswerer()
        return self._answerer

    def ask(
        self,
        kb_id: str | None,
        question: str,
        top_k: int = 5,
        kb_ids: list[str] | None = None,
        file_id: str | None = None,
        search_mode: str = "hybrid",
        min_rerank_score: float | None = None,
        max_context_tokens: int = 3000,
    ) -> QAResult:
        """完整 RAG 问答闭环：混合检索 -> 可选 Rerank -> 父子展开 -> 大模型生成带出处的最终回答！"""
        retrieval = self.search(
            kb_id=kb_id,
            kb_ids=kb_ids,
            query=question,
            top_k=top_k,
            file_id=file_id,
            search_mode=search_mode,
            min_rerank_score=min_rerank_score,
            max_context_tokens=max_context_tokens,
        )
        return self._get_answerer().answer(question=question, retrieval=retrieval)

    def ask_stream(
        self,
        kb_id: str | None,
        question: str,
        top_k: int = 5,
        kb_ids: list[str] | None = None,
        file_id: str | None = None,
        search_mode: str = "hybrid",
        min_rerank_score: float | None = None,
        max_context_tokens: int = 3000,
    ) -> tuple[RetrievalResult, Iterator[str]]:
        """流式问答闭环：返回 `(检索结果, 流式文字生成器)`，方便前端打字机效果或终端实时打印。"""
        retrieval = self.search(
            kb_id=kb_id,
            kb_ids=kb_ids,
            query=question,
            top_k=top_k,
            file_id=file_id,
            search_mode=search_mode,
            min_rerank_score=min_rerank_score,
            max_context_tokens=max_context_tokens,
        )
        return retrieval, self._get_answerer().stream_answer(question=question, retrieval=retrieval)

    def cache_stats(self) -> dict[str, Any]:
        """查看本地 SQLite 向量缓存统计。"""
        return self.embed_cache.stats()

    def close(self) -> None:
        """关闭 Milvus Lite 与 SQLite 连接，释放所有文件锁。"""
        self.retriever.close()
        self.docstore.close()
        self.embed_cache.close()

    def __enter__(self) -> "KnowledgeBaseManager":
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()
