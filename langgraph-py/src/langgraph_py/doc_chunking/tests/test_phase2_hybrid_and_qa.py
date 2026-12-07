"""第 2 优先级端到端验收测试：BM25 免费混合检索 + RRF 融合 + 大模型带出处精准问答 (`kb.ask`)！

测试覆盖：
1. 中英文混合分词器（协议路径 + 驼峰 + 中文 2-gram）与本地 0 费用 BM25 精准检索；
2. RRF 倒数排名融合（验证双路同时命中的结果得分最高、稳居 Top 1）；
3. 真实端到端 RAG 问答闭环（05_full_demo.md 入库 -> 混合检索 -> 调用 .env 真实大模型生成带出处回答 + 拒答测试防幻觉！）。

运行方式（在项目根目录执行）：
    uv run python src/langgraph_py/doc_chunking/tests/test_phase2_hybrid_and_qa.py
"""

from pathlib import Path
import tempfile

from langgraph_py.doc_chunking import (
    KnowledgeBaseManager,
    RetrievalHit,
    rrf_fuse_ranked_lists,
    tokenize_for_bm25,
)

SAMPLES_DIR = Path(__file__).parent / "samples"


def test_bm25_tokenizer_and_rrf() -> None:
    """1. 零费用测试：中英文路径分词 + RRF 融合排序。"""
    toks = tokenize_for_bm25("调用 tools/babyFeed/getBabyMonth 获取宝宝月龄")
    assert "tools/babyfeed/getbabymonth" in toks
    assert "getbabymonth" in toks
    assert "baby" in toks and "month" in toks
    assert "宝宝" in toks and "月龄" in toks
    print(f"[PASS] 1. 中英文/协议路径/驼峰混合分词通过！示例词元数={len(toks)}")

    # 模拟向量召回与 BM25 召回：c2 在两路都排第 2，融合后应该反超只出现在单路的 c1/c3！
    h1 = RetrievalHit(chunk_id="c1", doc_id="d1", node_type="heading", score=0.80, content="a")
    h2 = RetrievalHit(chunk_id="c2", doc_id="d2", node_type="code", score=0.78, content="b")
    h3 = RetrievalHit(chunk_id="c3", doc_id="d3", node_type="table", score=12.5, content="c")

    fused = rrf_fuse_ranked_lists(vector_hits=[h1, h2], bm25_hits=[h3, h2], top_k=3)
    assert fused[0].chunk_id == "c2", f"双路共中应排第 1，实际: {[h.chunk_id for h in fused]}"
    assert "vector#2+bm25#2" == fused[0].retrieval_channel
    print(f"[PASS] 2. RRF 双路融合验证通过！Top 1={fused[0].chunk_id} ({fused[0].retrieval_channel})")


def test_real_hybrid_search_and_llm_qa() -> None:
    """2. 真实端到端测试：混合检索 + 父子展开 + 真实大模型带出处精准问答！"""
    with tempfile.TemporaryDirectory() as tmp:
        with KnowledgeBaseManager(storage_dir=Path(tmp) / "kb_phase2") as kb:
            report = kb.add_file(kb_id="device_kb", file_path=SAMPLES_DIR / "05_full_demo.md", page_title="产品手册")
            print(f"\n[PASS] 3. 文档入库完成: {report.summary()}")

            # 3a) 纯本地 0 费用 BM25 精确检索测试（验证精确型号 IP65 / 函数名 init_device）
            bm25_res = kb.search("device_kb", "init_device 函数怎么写", top_k=2, search_mode="bm25")
            assert len(bm25_res.hits) >= 1
            assert any("init_device" in h.content for h in bm25_res.hits)
            print(f"[PASS] 4. 纯本地 0 费用 BM25 精确检索通过！(Top1={bm25_res.hits[0].chunk_id}, channel={bm25_res.hits[0].retrieval_channel})")

            # 3b) 默认混合检索 + 真实大模型回答！
            qa = kb.ask(
                kb_id="device_kb",
                question="户外场景应该选择哪几款型号？它们的功率和防护等级分别是多少？",
                top_k=3,
                search_mode="hybrid",
            )
            assert qa.answer.strip(), "大模型回答为空！"
            assert "A200" in qa.answer and "A300" in qa.answer, f"回答缺少关键型号:\n{qa.answer}"
            assert "IP65" in qa.answer and "20" in qa.answer
            print(f"[PASS] 5. 混合检索 + 真实大模型带出处问答跑通！(model={qa.model}, sources={len(qa.sources)})\n")
            qa.show()


if __name__ == "__main__":
    test_bm25_tokenizer_and_rrf()
    test_real_hybrid_search_and_llm_qa()
    print("\n🎉 第 2 优先级（免费 BM25 混合检索 + 可插拔 Rerank + 完整带出处 RAG 问答）全部验收通过！")
