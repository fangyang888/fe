"""Step 8：Milvus Lite 向量检索 + DocStore 父子回溯与占位符展开（让整套切片彻底活起来！）。

整个检索与组装闭环只有 3 个核心组件：
1. OpenAIEmbedder     -> 调 .env 里配好的 Embedding API（OpenAI 兼容协议），把 index_text 变成向量；
2. LocalDocStore      -> 存 Step 3 产出的全部 StructuredDocument（用于按 doc_id 回溯父章节 / 展开子表格代码）；
3. StructuredRetriever -> 串联 Milvus Lite 向量检索 + 父子双向展开 + 去重 + Token 预算控制。

最简 4 行用法：
    pipeline = DocumentChunkingPipeline()
    result = pipeline.process_file("产品手册.md")

    retriever = StructuredRetriever(db_path="./milvus.db", docstore_path="./docstore.json")
    retriever.index_result(result)
    ans = retriever.search("户外场景选哪款型号？", top_k=3)
    print(ans.assembled_context)   # 直接喂给大模型的完整上下文！
"""

import json
import os
from pathlib import Path
import re
from typing import Any

from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, Field
from pymilvus import MilvusClient

from .chunkers.base import REF_PLACEHOLDER_PATTERN
from .hybrid import BM25Retriever, BaseReranker, rrf_fuse_ranked_lists
from .pipeline import PipelineResult
from .schemas import NodeType, StructuredDocument
from .storage import SQLiteDocStore, SQLiteEmbeddingCache
from .tokenizer import TokenCounter


class RetrievalHit(BaseModel):
    """Milvus Lite 返回的单条原始命中记录。"""

    chunk_id: str
    doc_id: str
    kb_id: str = "default"
    file_id: str = ""
    parent_doc_id: str | None = None
    node_type: str
    chunk_index: int = 0
    score: float
    breadcrumbs: list[str] = Field(default_factory=list)
    content: str
    referenced_doc_ids: list[str] = Field(default_factory=list)
    retrieval_channel: str = "vector"  # 记录召回来源通道：vector / bm25 / vector+bm25 / ->rerank


class RetrievalResult(BaseModel):
    """检索 + 父子展开后的最终结果。"""

    query: str
    hits: list[RetrievalHit] = Field(default_factory=list)
    assembled_context: str = ""
    expansion_trace: list[str] = Field(default_factory=list)
    total_context_tokens: int = 0

    def to_markdown(self, clean_refs: bool = True, show_trace: bool = False) -> str:
        """生成适合人类阅读与 Jupyter 渲染的精美 Markdown 报告。

        参数说明：
            clean_refs: True 时自动隐藏正文里裸露的 {{REF:...}} 占位标记，排版更清爽
            show_trace: True 时在底部附上“父子展开轨迹”方便调试
        """
        header = (
            f"> **🔍 提问**：`{self.query}`  \n"
            f"> **📊 命中**：{len(self.hits)} 条 ｜ **总上下文**：{self.total_context_tokens} tokens"
        )
        body = self.assembled_context.strip()
        if clean_refs:
            body = REF_PLACEHOLDER_PATTERN.sub("", body)
            body = re.sub(r"\n{3,}", "\n\n", body).strip()

        parts = [header]
        if body:
            parts.append(body)
        else:
            parts.append("_（未检索到相关内容）_")

        if show_trace and self.expansion_trace:
            trace_lines = "\n".join(f"- {item}" for item in self.expansion_trace)
            parts.append(f"---\n**🧭 展开轨迹**\n{trace_lines}")

        return "\n\n".join(parts)

    def show(self, clean_refs: bool = True, show_trace: bool = False) -> None:
        """一键美观展示检索结果！

        - 在 Jupyter Notebook / IPython 中：自动渲染为带标题、分隔线、表格和彩色代码高亮的 Markdown；
        - 在普通终端命令行中：自动优雅降级为干净的 print 输出。
        """
        md_text = self.to_markdown(clean_refs=clean_refs, show_trace=show_trace)
        try:
            from IPython import get_ipython
            from IPython.display import Markdown, display

            if get_ipython() is not None:
                display(Markdown(md_text))
                return
        except Exception:
            pass
        print(md_text)


class OpenAIEmbedder:
    """OpenAI 兼容协议的 Embedding 封装（支持 .env 自动读取 + SQLite 本地向量缓存）。"""

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        batch_size: int = 10,
        cache: SQLiteEmbeddingCache | None = None,
    ) -> None:
        load_dotenv()
        self.base_url = base_url or os.getenv("EDU_EMBED_BASE_URL") or os.getenv("OPENAI_BASE_URL")
        self.api_key = api_key or os.getenv("EDU_EMBED_API_KEY") or os.getenv("OPENAI_API_KEY")
        self.model = model or os.getenv("EDU_EMBED_MODEL") or "text-embedding-3-small"
        # 默认 batch_size=10：安全兼容阿里云百炼（限制 <=10 或 <=25）及绝大多数 OpenAI 兼容 Embedding API
        self.batch_size = max(1, batch_size)
        self.cache = cache

        # 统计本次实例运行期间的缓存命中与真实 API 调用条数，直观看到省了多少额度！
        self.last_cache_hits: int = 0
        self.last_api_embedded: int = 0

        if not self.api_key:
            raise ValueError("未找到 Embedding API Key，请检查 .env 中的 EDU_EMBED_API_KEY 或 OPENAI_API_KEY")

        # 【核心外部 API ①】：OpenAI 兼容客户端（换任何国内/开源模型只需改 base_url 和 model）
        self._client = OpenAI(base_url=self.base_url, api_key=self.api_key)

    def _embed_single_batch(self, batch: list[str]) -> list[list[float]]:
        """发送单批 Embedding 请求；若遇到服务商更严格的 batch size 上限，自动对半拆分重试。"""
        try:
            resp = self._client.embeddings.create(model=self.model, input=batch)
            ordered = sorted(resp.data, key=lambda item: item.index)
            return [item.embedding for item in ordered]
        except Exception as exc:
            # 自适应降级：如果报错提示 batch size 超限且当前批次 > 1，自动拆成两半重发
            if len(batch) > 1 and "batch size" in str(exc).lower():
                mid = len(batch) // 2
                return self._embed_single_batch(batch[:mid]) + self._embed_single_batch(batch[mid:])
            raise

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """批量把多段 index_text 转成向量（优先读本地缓存，只把未命中的发给 API！）。"""
        self.last_cache_hits = 0
        self.last_api_embedded = 0
        if not texts:
            return []

        # 未开启缓存：直接走原分批 API 逻辑
        if self.cache is None:
            vectors: list[list[float]] = []
            for start in range(0, len(texts), self.batch_size):
                batch = texts[start : start + self.batch_size]
                vectors.extend(self._embed_single_batch(batch))
            self.last_api_embedded = len(texts)
            return vectors

        # 开启 SQLite 向量缓存：1) 先批量查本地缓存
        cached_map = self.cache.get_many(self.model, texts)
        keys = [self.cache.make_key(self.model, t) for t in texts]

        # 2) 收集未命中缓存的唯一文本（同一批里如果出现完全相同的文本也只算 1 次！）
        missing_key_to_text: dict[str, str] = {}
        for key, text in zip(keys, texts):
            if key not in cached_map and key not in missing_key_to_text:
                missing_key_to_text[key] = text

        self.last_cache_hits = sum(1 for k in keys if k in cached_map)
        missing_texts = list(missing_key_to_text.values())

        # 3) 只把未命中的文本分批发给远端 Embedding API，并立刻落盘缓存
        if missing_texts:
            new_vectors: list[list[float]] = []
            for start in range(0, len(missing_texts), self.batch_size):
                batch = missing_texts[start : start + self.batch_size]
                new_vectors.extend(self._embed_single_batch(batch))

            pairs = list(zip(missing_texts, new_vectors))
            self.cache.put_many(self.model, pairs)
            for text, vec in pairs:
                cached_map[self.cache.make_key(self.model, text)] = vec
            self.last_api_embedded = len(missing_texts)

        return [cached_map[k] for k in keys]

    def embed_query(self, query: str) -> list[float]:
        """把单条用户提问转成向量。"""
        return self.embed_texts([query])[0]


class LocalDocStore:
    """本地轻量文档存储（存全部 StructuredDocument，支持父子 ID 秒查和 JSON 持久化）。"""

    def __init__(self, persist_path: str | Path | None = None) -> None:
        self.persist_path = Path(persist_path) if persist_path else None
        self._docs: dict[str, StructuredDocument] = {}
        if self.persist_path and self.persist_path.exists():
            self.load()

    def put_many(self, docs: list[StructuredDocument]) -> None:
        """批量写入（按 doc_id 覆盖更新）并自动持久化。"""
        for doc in docs:
            self._docs[doc.doc_id] = doc
        if self.persist_path:
            self.save()

    def get(self, doc_id: str | None) -> StructuredDocument | None:
        """按 doc_id 取出完整逻辑文档卡片。"""
        if not doc_id:
            return None
        return self._docs.get(doc_id)

    def delete_by_file(self, file_id: str) -> int:
        """按 file_id 精准删除某篇文档对应的全部逻辑卡片。"""
        to_remove = [did for did, doc in self._docs.items() if doc.file_id == file_id]
        for did in to_remove:
            del self._docs[did]
        if to_remove and self.persist_path:
            self.save()
        return len(to_remove)

    def clear(self) -> None:
        """清空所有文档记录（仅在 reset_collection=True 重建全库时使用）。"""
        self._docs.clear()
        if self.persist_path:
            self.save()

    def save(self) -> None:
        if not self.persist_path:
            return
        self.persist_path.parent.mkdir(parents=True, exist_ok=True)
        payload = [doc.model_dump(mode="json") for doc in self._docs.values()]
        self.persist_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def load(self) -> None:
        if not self.persist_path or not self.persist_path.exists():
            return
        raw = json.loads(self.persist_path.read_text(encoding="utf-8"))
        self._docs = {item["doc_id"]: StructuredDocument.model_validate(item) for item in raw}

    def __len__(self) -> int:
        return len(self._docs)


class StructuredRetriever:
    """基于 Milvus Lite + LocalDocStore 的结构化检索与父子展开组装器。"""

    def __init__(
        self,
        db_path: str | Path,
        docstore_path: str | Path | None = None,
        docstore: LocalDocStore | SQLiteDocStore | None = None,
        collection_name: str = "doc_chunks",
        embedder: Any = None,
        token_counter: TokenCounter | None = None,
    ) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.collection_name = collection_name
        self.embedder = embedder or OpenAIEmbedder()
        self.token_counter = token_counter or TokenCounter()
        self.docstore: LocalDocStore | SQLiteDocStore = (
            docstore if docstore is not None else LocalDocStore(persist_path=docstore_path)
        )

        # 【核心外部 API ②】：Milvus Lite 本地单文件客户端（零 Docker、零运维）
        self.client = MilvusClient(str(self.db_path))

    def index_result(self, result: PipelineResult, reset_collection: bool = False) -> int:
        """一键入库：StructuredDocument 进 DocStore，Chunk 向量化进 Milvus Lite（自带 kb_id / file_id 隔离）。"""
        if reset_collection:
            self.docstore.clear()
            if self.client.has_collection(self.collection_name):
                self.client.drop_collection(self.collection_name)

        # 1) 完整父子逻辑文档全部写入 DocStore（若为 SQLiteDocStore，同时把切片原文写入 kb_chunks 供免费 BM25 检索！）
        self.docstore.put_many(result.documents)
        if isinstance(self.docstore, SQLiteDocStore):
            self.docstore.put_chunks(result.chunks)

        if not result.chunks:
            return 0

        # 2) 用 Chunk.index_text（含全模态面包屑 + 紧邻前文）计算向量！
        index_texts = [c.index_text for c in result.chunks]
        vectors = self.embedder.embed_texts(index_texts)
        dim = len(vectors[0])

        # 3) 按需创建 Milvus Collection（使用余弦相似度 COSINE，所有知识库共用 1 张表）
        if not self.client.has_collection(self.collection_name):
            self.client.create_collection(
                collection_name=self.collection_name,
                dimension=dim,
                auto_id=False,
                id_type="string",
                max_length=128,
                metric_type="COSINE",
            )

        # 4) 组装写入记录（带上 kb_id 和 file_id，支持多知识库过滤检索与按文件精准删除！）
        records: list[dict[str, Any]] = []
        for chunk, vec in zip(result.chunks, vectors):
            records.append(
                {
                    "id": chunk.chunk_id,
                    "vector": vec,
                    "kb_id": chunk.kb_id,
                    "file_id": chunk.file_id,
                    "doc_id": chunk.doc_id,
                    "parent_doc_id": chunk.parent_doc_id or "",
                    "source_id": chunk.source_id,
                    "node_type": chunk.node_type.value,
                    "chunk_index": chunk.chunk_index,
                    "breadcrumbs": chunk.breadcrumbs,
                    "content": chunk.content,
                    "referenced_doc_ids": chunk.referenced_doc_ids,
                }
            )

        # upsert：相同 chunk_id 重复入库自动覆盖，不产生重复脏数据
        self.client.upsert(collection_name=self.collection_name, data=records)
        return len(records)

    def delete_by_file(self, file_id: str) -> int:
        """安全删除某篇文件的全部数据（黄金顺序：先删 Milvus 入口 -> 再删 DocStore 明细）。"""
        if not file_id:
            return 0
        if self.client.has_collection(self.collection_name):
            self.client.load_collection(self.collection_name)
            self.client.delete(
                collection_name=self.collection_name,
                filter=f'file_id == "{self._escape_filter_val(file_id)}"',
            )
        return self.docstore.delete_by_file(file_id)

    def search(
        self,
        query: str,
        top_k: int = 3,
        kb_id: str | None = None,
        kb_ids: list[str] | None = None,
        file_id: str | None = None,
        node_type: str | None = None,
        search_mode: str = "hybrid",
        reranker: BaseReranker | None = None,
        expand_parent: bool = True,
        expand_children: bool = True,
        max_context_tokens: int = 2500,
    ) -> RetrievalResult:
        """执行混合检索（向量 + 免费本地 BM25 RRF 融合 + 可选 Rerank）+ 父子双向展开 + 去重。

        参数 search_mode 可选值：
        - "hybrid"（默认，最推荐！）：向量语义 + SQLite 本地 BM25 关键词双路召回，用 RRF 融合；
          （若使用的是旧 JSON DocStore 无 BM25 表，会自动优雅降级为纯向量）
        - "vector"：仅 Milvus 向量语义检索
        - "bm25"  ：仅本地免费 BM25 关键词检索（0 API 费用，断网也能搜！）
        """
        mode = (search_mode or "hybrid").strip().lower()
        if mode not in ("hybrid", "vector", "bm25"):
            raise ValueError(f"search_mode 必须为 'hybrid' / 'vector' / 'bm25'，收到: {search_mode!r}")

        # 候选池放大（混合融合或 Rerank 前先各捞更多候选，避免漏掉真正的高分项）
        recall_k = max(top_k * 3, 12) if (mode == "hybrid" or reranker is not None) else top_k

        vector_hits: list[RetrievalHit] = []
        bm25_hits: list[RetrievalHit] = []

        # 路 1：Milvus 向量语义检索
        if mode in ("hybrid", "vector") and self.client.has_collection(self.collection_name):
            self.client.load_collection(self.collection_name)
            filter_expr = self._build_filter_expr(
                kb_id=kb_id,
                kb_ids=kb_ids,
                file_id=file_id,
                node_type=node_type,
            )
            query_vec = self.embedder.embed_query(query)
            search_kwargs: dict[str, Any] = {
                "collection_name": self.collection_name,
                "data": [query_vec],
                "limit": recall_k,
                "output_fields": [
                    "kb_id",
                    "file_id",
                    "doc_id",
                    "parent_doc_id",
                    "node_type",
                    "chunk_index",
                    "breadcrumbs",
                    "content",
                    "referenced_doc_ids",
                ],
            }
            if filter_expr:
                search_kwargs["filter"] = filter_expr

            raw_res = self.client.search(**search_kwargs)
            for item in raw_res[0] if raw_res else []:
                ent = item.get("entity", {})
                vector_hits.append(
                    RetrievalHit(
                        chunk_id=str(item["id"]),
                        doc_id=str(ent.get("doc_id", "")),
                        kb_id=str(ent.get("kb_id", "default")),
                        file_id=str(ent.get("file_id", "")),
                        parent_doc_id=ent.get("parent_doc_id") or None,
                        node_type=str(ent.get("node_type", "")),
                        chunk_index=int(ent.get("chunk_index", 0)),
                        score=round(float(item.get("distance", 0.0)), 4),
                        breadcrumbs=list(ent.get("breadcrumbs") or []),
                        content=str(ent.get("content", "")),
                        referenced_doc_ids=list(ent.get("referenced_doc_ids") or []),
                        retrieval_channel="vector",
                    )
                )

        # 路 2：SQLite 本地免费 BM25 关键词检索
        if mode in ("hybrid", "bm25") and isinstance(self.docstore, SQLiteDocStore):
            candidates = self.docstore.load_chunks(
                kb_id=kb_id,
                kb_ids=kb_ids,
                file_id=file_id,
                node_type=node_type,
            )
            bm25_raw = BM25Retriever().search(query=query, candidates=candidates, top_k=recall_k)
            for cand, b_score in bm25_raw:
                bm25_hits.append(
                    RetrievalHit(
                        chunk_id=cand["chunk_id"],
                        doc_id=cand["doc_id"],
                        kb_id=cand["kb_id"],
                        file_id=cand["file_id"],
                        parent_doc_id=cand["parent_doc_id"],
                        node_type=cand["node_type"],
                        chunk_index=cand["chunk_index"],
                        score=b_score,
                        breadcrumbs=cand["breadcrumbs"],
                        content=cand["content"],
                        referenced_doc_ids=cand["referenced_doc_ids"],
                        retrieval_channel="bm25",
                    )
                )

        # 合并与精排
        if mode == "bm25":
            hits = bm25_hits[: recall_k if reranker else top_k]
        elif mode == "vector" or not bm25_hits:
            hits = vector_hits[: recall_k if reranker else top_k]
        else:
            hits = rrf_fuse_ranked_lists(
                vector_hits=vector_hits,
                bm25_hits=bm25_hits,
                top_k=recall_k if reranker else top_k,
            )

        # 可选重排器（如开启硅基流动/百炼 Rerank）
        if reranker is not None and hits:
            hits = reranker.rerank(query=query, hits=hits, top_k=top_k)
        else:
            hits = hits[:top_k]

        # 2) 父子双向展开与上下文组装（核心！）
        assembled, trace = self._assemble_context(
            hits=hits,
            expand_parent=expand_parent,
            expand_children=expand_children,
            max_context_tokens=max_context_tokens,
        )

        return RetrievalResult(
            query=query,
            hits=hits,
            assembled_context=assembled,
            expansion_trace=trace,
            total_context_tokens=self.token_counter.count(assembled),
        )

    def _assemble_context(
        self,
        hits: list[RetrievalHit],
        expand_parent: bool,
        expand_children: bool,
        max_context_tokens: int,
    ) -> tuple[str, list[str]]:
        """把召回的 Top-K 切片升级为完整、去重、带父子联动的 LLM 上下文。

        两条黄金展开规则：
        - 向上回溯（命中 code/table/image）：查 parent_doc_id，带回所属章节的前后说明；
        - 向下展开（命中 page/heading 且含 {{REF:...}}）：把占位符替换成真实表格/代码/图片内容；
        - 全局去重（seen_doc_ids）：同一个 doc_id（无论来自 overlap 还是父子交叉命中）绝不重复拼接两遍！
        """
        sections: list[str] = []
        trace: list[str] = []
        seen_doc_ids: set[str] = set()
        used_tokens = 0

        def try_append(block_text: str) -> bool:
            nonlocal used_tokens
            cost = self.token_counter.count(block_text)
            if used_tokens + cost > max_context_tokens and sections:
                return False
            sections.append(block_text)
            used_tokens += cost
            return True

        for rank, hit in enumerate(hits, start=1):
            path_str = " / ".join(hit.breadcrumbs) if hit.breadcrumbs else hit.doc_id

            # 如果该 doc 刚才已经被作为父节点或子占位完整展开过，跳过避免重复
            if hit.doc_id in seen_doc_ids:
                trace.append(f"#{rank} 跳过重复命中 {hit.chunk_id} (doc={hit.doc_id} 已在上下文中)")
                continue

            seen_doc_ids.add(hit.doc_id)
            block_lines = [f"### 资料 {rank}（路径: {path_str} | 类型: {hit.node_type} | 相关度: {hit.score}）"]

            # ---- 向上回溯：命中代码/表格/图片时，补齐父章节背景说明（限长保护防巨型章节撑爆上下文） ----
            if expand_parent and hit.node_type in (NodeType.CODE.value, NodeType.TABLE.value, NodeType.IMAGE.value):
                parent_doc = self.docstore.get(hit.parent_doc_id)
                if parent_doc and parent_doc.content.strip():
                    # 把父章节中的占位符清掉并压缩多余空行，只保留干净文字说明做背景
                    parent_intro = REF_PLACEHOLDER_PATTERN.sub("", parent_doc.content)
                    parent_intro = re.sub(r"\n{3,}", "\n\n", parent_intro).strip()
                    if parent_intro:
                        if self.token_counter.count(parent_intro) > 300:
                            parent_intro = self.token_counter.truncate_head(parent_intro, 300).strip() + " ..."
                        block_lines.append(f"> **所属章节背景**：{parent_intro}")
                        trace.append(
                            f"#{rank} 命中 {hit.node_type}({hit.doc_id}) -> 向上回溯父章节 {parent_doc.doc_id}({parent_doc.breadcrumb_path()})"
                        )

            # ---- 格式化主体内容（代码块自动包上 ```language 围栏，Notebook 渲染带语法高亮！） ----
            body_text = hit.content
            if hit.node_type == NodeType.CODE.value and not body_text.lstrip().startswith("```"):
                code_doc = self.docstore.get(hit.doc_id)
                lang = str(code_doc.meta.get("language", "")) if code_doc else ""
                body_text = f"```{lang}\n{body_text}\n```"

            # ---- 向下展开：正文含 {{REF:doc_id|...}} 时，按预算替换成真实子内容 ----
            if expand_children and hit.referenced_doc_ids:
                expanded_parts: list[str] = []
                for ref_id in hit.referenced_doc_ids:
                    if ref_id in seen_doc_ids:
                        trace.append(f"#{rank} 占位符 {ref_id} 已展开过，自动去重跳过")
                        continue
                    child_doc = self.docstore.get(ref_id)
                    if not child_doc or not child_doc.content.strip():
                        continue
                    # 优先展开表格、代码、图片这类高密度信息子节点（避免把整本子章节无限递归展开撑爆预算）
                    if child_doc.node_type in (NodeType.TABLE, NodeType.CODE, NodeType.IMAGE):
                        seen_doc_ids.add(ref_id)
                        child_body = child_doc.content
                        if child_doc.node_type == NodeType.CODE and not child_body.lstrip().startswith("```"):
                            lang = str(child_doc.meta.get("language", ""))
                            child_body = f"```{lang}\n{child_body}\n```"
                        expanded_parts.append(
                            f"\n**📎 自动展开引用 `{ref_id}` ({child_doc.node_type.value})**\n\n{child_body}"
                        )
                        trace.append(
                            f"#{rank} 命中 {hit.node_type}({hit.doc_id}) -> 向下展开占位符 {ref_id}({child_doc.node_type.value})"
                        )
                if expanded_parts:
                    body_text = body_text + "\n" + "\n".join(expanded_parts)

            block_lines.append(body_text)
            if not try_append("\n\n".join(block_lines)):
                trace.append(f"#{rank} 达到 max_context_tokens={max_context_tokens} 预算上限，停止追加")
                break

        return "\n\n---\n\n".join(sections), trace

    @staticmethod
    def _escape_filter_val(val: str) -> str:
        """转义 Milvus filter 字符串中的反斜杠与双引号，避免语法破坏。"""
        return val.replace("\\", "\\\\").replace('"', '\\"')

    @classmethod
    def _build_filter_expr(
        cls,
        kb_id: str | None = None,
        kb_ids: list[str] | None = None,
        file_id: str | None = None,
        node_type: str | None = None,
    ) -> str:
        """将 kb_id / kb_ids / file_id / node_type 拼装为 Milvus filter 表达式。"""
        conds: list[str] = []
        clean_kb_ids = [k.strip() for k in (kb_ids or []) if k and k.strip()]
        if clean_kb_ids:
            quoted = ", ".join(f'"{cls._escape_filter_val(k)}"' for k in clean_kb_ids)
            conds.append(f"kb_id in [{quoted}]")
        elif kb_id:
            conds.append(f'kb_id == "{cls._escape_filter_val(kb_id)}"')
        if file_id:
            conds.append(f'file_id == "{cls._escape_filter_val(file_id)}"')
        if node_type:
            conds.append(f'node_type == "{cls._escape_filter_val(node_type)}"')
        return " and ".join(conds)

    def close(self) -> None:
        """关闭 Milvus Lite 本地连接，释放文件句柄。"""
        self.client.close()
