"""Step 8 真实端到端演示：切片 -> 真实 Embedding API -> Milvus Lite -> 父子双向展开检索！

运行方式（在项目根目录执行）：
    uv run python src/langgraph_py/doc_chunking/tests/test_step8_milvus_retrieval.py
"""

from pathlib import Path

from langgraph_py.doc_chunking import DocumentChunkingPipeline, StructuredRetriever

SAMPLES_DIR = Path(__file__).parent / "samples"
OUTPUT_DIR = Path(__file__).parent / "output" / "milvus_demo"


def run_live_milvus_demo() -> None:
    """用 05_full_demo.md 跑通真实向量化 + Milvus Lite 检索 + 父子展开全流程！"""
    # ---------------------------------------------------------
    # 第 1 步：用总开关 2 行代码切好整篇文档
    # ---------------------------------------------------------
    pipeline = DocumentChunkingPipeline()
    result = pipeline.process_file(SAMPLES_DIR / "05_full_demo.md", page_title="产品手册")
    print(result.summary())

    # ---------------------------------------------------------
    # 第 2 步：一键向量化入库（Milvus Lite 单文件 + LocalDocStore JSON）
    # ---------------------------------------------------------
    db_path = OUTPUT_DIR / "chunks_milvus.db"
    docstore_path = OUTPUT_DIR / "docstore.json"

    retriever = StructuredRetriever(db_path=db_path, docstore_path=docstore_path)
    try:
        count = retriever.index_result(result, reset_collection=True)
        print(f"\n[PASS] 已成功写入 Milvus Lite ({db_path.name}): {count} 条 Chunk 向量 + {len(retriever.docstore)} 张 DocStore 卡片！\n")

        # ---------------------------------------------------------
        # 第 3 步：提 3 个真实问题，观察“向量命中 -> 父子双向展开”的效果！
        # ---------------------------------------------------------
        questions = [
            "户外场景应该选什么防护等级的型号？对应功率是多少？",
            "怎么用 Python 代码初始化设备？",
            "安装前需要确认哪些要求？有没有接线图和参数表？",
        ]

        for idx, q in enumerate(questions, start=1):
            print("=" * 72)
            print(f"【真实提问 {idx}】{q}")
            print("=" * 72)

            ans = retriever.search(q, top_k=2, expand_parent=True, expand_children=True)
            assert len(ans.hits) > 0, "未检索到任何切片！"
            assert ans.assembled_context.strip(), "组装上下文为空！"

            print("① Milvus Lite 原始 Top-2 命中：")
            for h in ans.hits:
                print(f"   - {h.chunk_id} | 类型={h.node_type:<7} | 相关度={h.score:.4f} | 路径={' / '.join(h.breadcrumbs)}")

            print("\n② 父子展开轨迹（这就是前面 parent_id 和 {{REF:...}} 发挥的威力！）：")
            if ans.expansion_trace:
                for step in ans.expansion_trace:
                    print(f"   * {step}")
            else:
                print("   * 命中纯文本章节且无子占位，直接使用原切片")

            print(f"\n③ 最终组装好、可直接塞给大模型的上下文（共 {ans.total_context_tokens} tokens）：")
            print("-" * 72)
            print(ans.assembled_context)
            print()

    finally:
        retriever.close()


if __name__ == "__main__":
    run_live_milvus_demo()
    print("🎉 Step 8 真实 Milvus Lite 检索 + 父子展开全流程跑通！")
