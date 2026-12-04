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
from .pipeline import PipelineResult
from .schemas import NodeType, StructuredDocument
from .tokenizer import TokenCounter


class RetrievalHit(BaseModel):
    """Milvus Lite 返回的单条原始命中记录。"""

    chunk_id: str
    doc_id: str
    parent_doc_id: str | None = None
    node_type: str
    chunk_index: int = 0
    score: float
    breadcrumbs: list[str] = Field(default_factory=list)
    content: str
    referenced_doc_ids: list[str] = Field(default_factory=list)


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
    """OpenAI 兼容协议的 Embedding 封装（自动读取 .env 中的 EDU_EMBED_* 配置）。"""

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        batch_size: int = 10,
    ) -> None:
        load_dotenv()
        self.base_url = base_url or os.getenv("EDU_EMBED_BASE_URL") or os.getenv("OPENAI_BASE_URL")
        self.api_key = api_key or os.getenv("EDU_EMBED_API_KEY") or os.getenv("OPENAI_API_KEY")
        self.model = model or os.getenv("EDU_EMBED_MODEL") or "text-embedding-3-small"
        # 默认 batch_size=10：安全兼容阿里云百炼（限制 <=10 或 <=25）及绝大多数 OpenAI 兼容 Embedding API
        self.batch_size = max(1, batch_size)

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
        """批量把多段 index_text 转成向量（自动分批防止触发单次请求上限）。"""
        if not texts:
            return []
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self.batch_size):
            batch = texts[start : start + self.batch_size]
            vectors.extend(self._embed_single_batch(batch))
        return vectors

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
        collection_name: str = "doc_chunks",
        embedder: OpenAIEmbedder | None = None,
        token_counter: TokenCounter | None = None,
    ) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.collection_name = collection_name
        self.embedder = embedder or OpenAIEmbedder()
        self.token_counter = token_counter or TokenCounter()
        self.docstore = LocalDocStore(persist_path=docstore_path)

        # 【核心外部 API ②】：Milvus Lite 本地单文件客户端（零 Docker、零运维）
        self.client = MilvusClient(str(self.db_path))

    def index_result(self, result: PipelineResult, reset_collection: bool = False) -> int:
        """一键入库：StructuredDocument 进 DocStore，Chunk 向量化进 Milvus Lite。"""
        # 1) 完整父子逻辑文档全部写入 DocStore（包括空壳标题，保证树链条完整）
        self.docstore.put_many(result.documents)

        if not result.chunks:
            return 0

        # 2) 用 Chunk.index_text（含全模态面包屑 + 紧邻前文）计算向量！
        index_texts = [c.index_text for c in result.chunks]
        vectors = self.embedder.embed_texts(index_texts)
        dim = len(vectors[0])

        # 3) 按需重建或创建 Milvus Collection（使用余弦相似度 COSINE）
        if reset_collection and self.client.has_collection(self.collection_name):
            self.client.drop_collection(self.collection_name)

        if not self.client.has_collection(self.collection_name):
            self.client.create_collection(
                collection_name=self.collection_name,
                dimension=dim,
                auto_id=False,
                id_type="string",
                max_length=128,
                metric_type="COSINE",
            )

        # 4) 组装写入记录（Milvus 支持直接存额外元数据字段，检索时一起取回）
        records: list[dict[str, Any]] = []
        for chunk, vec in zip(result.chunks, vectors):
            records.append(
                {
                    "id": chunk.chunk_id,
                    "vector": vec,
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

    def search(
        self,
        query: str,
        top_k: int = 3,
        expand_parent: bool = True,
        expand_children: bool = True,
        max_context_tokens: int = 2500,
    ) -> RetrievalResult:
        """执行真实向量检索 + 父子双向展开 + 去重 + Token 预算控制。"""
        if not self.client.has_collection(self.collection_name):
            return RetrievalResult(query=query)

        # 重新打开已存在的本地 .db 文件时，Collection 默认处于 released 状态，
        # 搜索前先自动 load_collection 确保已加载到内存（已加载时调用无副作用）
        self.client.load_collection(self.collection_name)

        # 1) 把用户问题向量化，在 Milvus Lite 里检索 Top-K 切片
        query_vec = self.embedder.embed_query(query)
        raw_res = self.client.search(
            collection_name=self.collection_name,
            data=[query_vec],
            limit=top_k,
            output_fields=[
                "doc_id",
                "parent_doc_id",
                "node_type",
                "chunk_index",
                "breadcrumbs",
                "content",
                "referenced_doc_ids",
            ],
        )

        hits: list[RetrievalHit] = []
        for item in raw_res[0] if raw_res else []:
            ent = item.get("entity", {})
            hits.append(
                RetrievalHit(
                    chunk_id=str(item["id"]),
                    doc_id=str(ent.get("doc_id", "")),
                    parent_doc_id=ent.get("parent_doc_id") or None,
                    node_type=str(ent.get("node_type", "")),
                    chunk_index=int(ent.get("chunk_index", 0)),
                    score=round(float(item.get("distance", 0.0)), 4),
                    breadcrumbs=list(ent.get("breadcrumbs") or []),
                    content=str(ent.get("content", "")),
                    referenced_doc_ids=list(ent.get("referenced_doc_ids") or []),
                )
            )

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

            # ---- 向上回溯：命中代码/表格/图片时，补齐父章节背景说明 ----
            if expand_parent and hit.node_type in (NodeType.CODE.value, NodeType.TABLE.value, NodeType.IMAGE.value):
                parent_doc = self.docstore.get(hit.parent_doc_id)
                if parent_doc and parent_doc.content.strip():
                    # 把父章节中的占位符清掉并压缩多余空行，只保留干净文字说明做背景
                    parent_intro = REF_PLACEHOLDER_PATTERN.sub("", parent_doc.content)
                    parent_intro = re.sub(r"\n{3,}", "\n\n", parent_intro).strip()
                    if parent_intro:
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

    def close(self) -> None:
        """关闭 Milvus Lite 本地连接，释放文件句柄。"""
        self.client.close()
