"""P0 检索优化专项验收测试（零外部网络依赖、0 费用）。

验证 3 项 P0 落地能力：
1. 同文档多切片合并（表格重复表头去重 + 正文相邻 Overlap 去重 + 跨切片子引用展开）；
2. Rerank 异常自动降级为 RRF（且不误触发 Rerank 阈值过滤）+ 正常精排时的 `min_rerank_score` 防幻觉门槛；
3. BM25 轻量停用词过滤（含全停用词安全兜底）+ 向量/BM25 双路并发召回。

运行方式（在项目根目录执行）：
    uv run python src/langgraph_py/doc_chunking/tests/test_p0_retrieval_optimizations.py
"""

import hashlib
from pathlib import Path
import tempfile
import threading
import time
from typing import Any

from langgraph_py.doc_chunking import (
    BaseReranker,
    KnowledgeBaseManager,
    LocalDocStore,
    NodeType,
    RetrievalHit,
    SQLiteEmbeddingCache,
    StructuredDocument,
    StructuredRetriever,
    tokenize_for_bm25,
)


class _SleepMockEmbedder:
    """带人工延迟的确定性 Mock Embedder，用来验证向量与 BM25 双路并发召回。"""

    def __init__(self, cache: SQLiteEmbeddingCache, delay_sec: float = 0.0) -> None:
        self.cache = cache
        self.model = "mock-p0-embed"
        self.delay_sec = delay_sec
        self.last_cache_hits = 0
        self.last_api_embedded = 0
        self.embed_query_thread_id: int | None = None

    @staticmethod
    def _vec(text: str) -> list[float]:
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        raw = [b / 255.0 for b in digest[:16]]
        norm = sum(x * x for x in raw) ** 0.5 or 1.0
        return [x / norm for x in raw]

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        self.last_cache_hits = 0
        self.last_api_embedded = len(texts)
        return [self._vec(t) for t in texts]

    def embed_query(self, query: str) -> list[float]:
        self.embed_query_thread_id = threading.get_ident()
        if self.delay_sec > 0:
            time.sleep(self.delay_sec)
        return self._vec(query)


class _FailingReranker(BaseReranker):
    """模拟远端 Rerank 超时崩溃。"""

    def __init__(self, min_score: float | None = 0.5) -> None:
        self.min_score = min_score

    def rerank(self, query: str, hits: list[Any], top_k: int) -> list[Any]:
        raise TimeoutError("mock rerank upstream timeout")


class _FixedScoreReranker(BaseReranker):
    """按固定分数打分的 Mock Reranker，用于精确验证相关性门槛过滤。"""

    def __init__(self, score_map: dict[str, float], min_score: float | None = None) -> None:
        self.score_map = score_map
        self.min_score = min_score

    def rerank(self, query: str, hits: list[Any], top_k: int) -> list[Any]:
        scored = [
            h.model_copy(
                update={
                    "score": self.score_map.get(h.doc_id, 0.05),
                    "retrieval_channel": f"{h.retrieval_channel}->rerank",
                }
            )
            for h in hits
        ]
        scored.sort(key=lambda x: x.score, reverse=True)
        return scored[:top_k]


def test_bm25_stopwords_and_fallback() -> None:
    """1. 验证 BM25 轻量停用词过滤 + 全停用词兜底。"""
    toks_zh = tokenize_for_bm25("请问怎么获取宝宝的月龄需要什么参数？")
    assert "宝宝" in toks_zh and "月龄" in toks_zh and "参数" in toks_zh
    assert "怎么" not in toks_zh and "什么" not in toks_zh and "需要" not in toks_zh and "的" not in toks_zh

    toks_en = tokenize_for_bm25("how to use tools/babyFeed/getBabyMonth in the app")
    assert "tools/babyfeed/getbabymonth" in toks_en
    assert "baby" in toks_en and "month" in toks_en
    assert "how" not in toks_en and "the" not in toks_en and "to" not in toks_en

    # 极端兜底：全是停用词也不能返回空列表
    toks_all_stop = tokenize_for_bm25("是什么")
    assert len(toks_all_stop) > 0

    # 关闭停用词开关时完整保留
    toks_raw = tokenize_for_bm25("怎么查", remove_stopwords=False)
    assert "怎么" in toks_raw
    print("[PASS] 1. BM25 轻量停用词过滤 + 全停用词安全兜底通过！")


def test_same_doc_multi_chunk_merge() -> None:
    """2. 验证同一 doc_id 命中多个切片时：表格去重复表头合并 + 正文去 Overlap 合并 + 子引用展开。"""
    with tempfile.TemporaryDirectory() as tmp:
        docstore = LocalDocStore()
        # 构造一个被文本切片 2 引用的子表格，验证合并后子引用不会丢
        child_tbl = StructuredDocument(
            doc_id="f1_doc_0003",
            kb_id="kb1",
            file_id="f1",
            source_id="demo.md",
            node_type=NodeType.TABLE,
            parent_id="f1_doc_0002",
            breadcrumbs=["手册", "配置"],
            content="| 参数 | 类型 |\n| --- | --- |\n| timeout | int |",
        )
        docstore.put_many([child_tbl])

        retriever = StructuredRetriever(
            db_path=Path(tmp) / "m.db",
            docstore=docstore,
            embedder=_SleepMockEmbedder(SQLiteEmbeddingCache(Path(tmp) / "c.db")),
        )
        try:
            # 2a) 大表 2 个切片同时命中（故意让 chunk_index=1 排在 chunk_index=0 前面，验证自动按序合并）
            tbl_hit_1 = RetrievalHit(
                chunk_id="f1_doc_0010_chunk_001",
                doc_id="f1_doc_0010",
                node_type="table",
                chunk_index=1,
                score=0.92,
                breadcrumbs=["手册", "型号表"],
                content="| 型号 | 功率 |\n| --- | --- |\n| A300 | 30W |\n| A400 | 40W |",
            )
            tbl_hit_0 = RetrievalHit(
                chunk_id="f1_doc_0010_chunk_000",
                doc_id="f1_doc_0010",
                node_type="table",
                chunk_index=0,
                score=0.88,
                breadcrumbs=["手册", "型号表"],
                content="| 型号 | 功率 |\n| --- | --- |\n| A100 | 10W |\n| A200 | 20W |",
            )
            ctx_tbl, trace_tbl = retriever._assemble_context(
                hits=[tbl_hit_1, tbl_hit_0],
                expand_parent=False,
                expand_children=False,
                max_context_tokens=2000,
            )
            # 4 个型号必须全都在，且表头 `| 型号 | 功率 |` 只出现 1 次（已无缝拼成整表！）
            for model in ("A100", "A200", "A300", "A400"):
                assert model in ctx_tbl, f"合并表格缺失 {model}:\n{ctx_tbl}"
            assert ctx_tbl.count("| 型号 | 功率 |") == 1, f"表头未去重:\n{ctx_tbl}"
            assert ctx_tbl.index("A100") < ctx_tbl.index("A300"), "未按 chunk_index 升序拼接！"
            assert any("合并同文档 f1_doc_0010" in t for t in trace_tbl)

            # 2b) 正文 2 个相邻切片（带 Overlap 重叠句 + 第 2 块带 {{REF:...}}）
            overlap_sentence = "这一句是前后两个切片之间用于防语义断层的重叠内容。"
            txt_hit_0 = RetrievalHit(
                chunk_id="f1_doc_0002_chunk_000",
                doc_id="f1_doc_0002",
                node_type="heading",
                chunk_index=0,
                score=0.91,
                breadcrumbs=["手册", "配置"],
                content=f"第一段介绍配置背景。\n\n{overlap_sentence}",
                referenced_doc_ids=[],
            )
            txt_hit_1 = RetrievalHit(
                chunk_id="f1_doc_0002_chunk_001",
                doc_id="f1_doc_0002",
                node_type="heading",
                chunk_index=1,
                score=0.85,
                breadcrumbs=["手册", "配置"],
                content=f"{overlap_sentence}\n\n第二段说明具体参数表：\n\n{{{{REF:f1_doc_0003|类型=表格|摘要=参数表}}}}",
                referenced_doc_ids=["f1_doc_0003"],
            )
            ctx_txt, trace_txt = retriever._assemble_context(
                hits=[txt_hit_0, txt_hit_1],
                expand_parent=False,
                expand_children=True,
                max_context_tokens=2000,
            )
            assert "第一段介绍配置背景" in ctx_txt and "第二段说明具体参数表" in ctx_txt
            assert ctx_txt.count(overlap_sentence) == 1, f"Overlap 句重复出现:\n{ctx_txt}"
            assert "timeout" in ctx_txt, "第 2 个切片里的子表格引用未展开！"
            assert any("合并同文档 f1_doc_0002" in t for t in trace_txt)
            print("[PASS] 2. 同文档多切片合并（大表去重复表头 + 正文去 Overlap + 跨切片子引用展开）通过！")
        finally:
            retriever.close()


def test_rerank_fallback_threshold_and_parallel_hybrid() -> None:
    """3. 验证 Rerank 超时降级 + 相关性阈值拒答 + 向量/BM25 双路并发召回。"""
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        storage_dir = tmp_path / "kb_p0"
        doc_path = tmp_path / "uri_demo.md"
        doc_path.write_text(
            "# 协议文档\n\n"
            "## 获取宝宝月龄\n\n"
            "调用协议 `tools/babyFeed/getBabyMonth`，返回宝宝当前月龄。\n\n"
            "## 差旅报销\n\n"
            "一线城市住宿标准每晚不超过 600 元。\n",
            encoding="utf-8",
        )

        cache = SQLiteEmbeddingCache(storage_dir / "kb_meta.db")
        embedder = _SleepMockEmbedder(cache=cache, delay_sec=0.05)

        # 3a) Rerank 抛 TimeoutError -> 自动降级回 RRF，且绝不误拿 min_rerank_score 过滤 RRF 分数！
        with KnowledgeBaseManager(
            storage_dir=storage_dir,
            embedder=embedder,
            reranker=_FailingReranker(min_score=0.5),
        ) as kb:
            kb.add_file(kb_id="demo_kb", file_path=doc_path)

            res_fallback = kb.search(
                kb_id="demo_kb",
                query="tools/babyFeed/getBabyMonth",
                top_k=2,
                search_mode="hybrid",
                min_rerank_score=0.5,
            )
            assert len(res_fallback.hits) >= 1, "Rerank 降级后结果被误清空！"
            assert "rerank_fallback" in res_fallback.hits[0].retrieval_channel
            assert "vector#" in res_fallback.hits[0].retrieval_channel and "bm25#" in res_fallback.hits[0].retrieval_channel
            assert any("自动降级" in t for t in res_fallback.expansion_trace)
            # 验证双路并发确实是在工作线程中调用了 embed_query
            assert embedder.embed_query_thread_id != threading.get_ident(), "hybrid 模式未启用双路并发！"
            print(f"[PASS] 3. 双路并发 + Rerank 超时自动降级 RRF 通过！(channel={res_fallback.hits[0].retrieval_channel})")

            # 3b) Rerank 正常返回高/低分 -> 按 min_rerank_score 过滤低分噪声，全低于阈值时触发空结果防幻觉
            docs = kb.list_documents(kb_id="demo_kb", node_type="heading")
            baby_doc = next(d for d in docs if "getBabyMonth" in d.content)
            hr_doc = next(d for d in docs if "600 元" in d.content)

            kb.reranker = _FixedScoreReranker(
                score_map={baby_doc.doc_id: 0.91, hr_doc.doc_id: 0.06},
                min_score=0.15,
            )
            res_filtered = kb.search(kb_id="demo_kb", query="获取宝宝月龄", top_k=2, search_mode="hybrid")
            assert len(res_filtered.hits) == 1
            assert res_filtered.hits[0].doc_id == baby_doc.doc_id
            assert any("相关性门槛过滤" in t for t in res_filtered.expansion_trace)

            # 全部低于门槛 -> 返回空结果，上游 RAGAnswerer 直接诚实拒答
            res_reject = kb.search(
                kb_id="demo_kb",
                query="火星移民政策是什么？",
                top_k=2,
                search_mode="hybrid",
                min_rerank_score=0.95,
            )
            assert len(res_reject.hits) == 0 and res_reject.assembled_context == ""
            print("[PASS] 4. Rerank 相关性最低门槛过滤 & 零匹配拒答保护通过！")

        cache.close()


if __name__ == "__main__":
    test_bm25_stopwords_and_fallback()
    test_same_doc_multi_chunk_merge()
    test_rerank_fallback_threshold_and_parallel_hybrid()
    print("\n🎉 全部 3 项 P0 检索优化专项验收通过！")
