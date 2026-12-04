"""三级数据隔离（kb_id -> file_id -> doc_id / chunk_id）端到端验收测试！

验证 4 大核心目标：
1. 【消灭多文档 ID 撞车】：同一个知识库（kb_id="tech_docs"）导入 2 篇不同文档，
   所有 doc_id / chunk_id 都自动带上各自唯一的 `{file_id}_` 前缀，互不覆盖！
2. 【跨知识库完全隔离】：在同一个 Milvus Collection 里同时存 `tech_docs` 和 `hr_policy`，
   按 `kb_id="tech_docs"` 搜绝对搜不到报销制度；按 `kb_id="hr_policy"` 搜绝对搜不到设备手册！
3. 【单文件精准检索】：传 `file_id=...` 可以限定只在某 1 篇文件里检索！
4. 【按文件安全删除】：调用 `delete_by_file(file_id)` 后，目标文档从 Milvus 和 DocStore 全部清空，
   同知识库里的另一篇文档丝毫不受影响！

运行方式（在项目根目录执行）：
    uv run python src/langgraph_py/doc_chunking/tests/test_kb_isolation.py
"""

from pathlib import Path
import tempfile

from langgraph_py.doc_chunking import DocumentChunkingPipeline, StructuredRetriever

SAMPLES_DIR = Path(__file__).parent / "samples"


def test_three_level_isolation_end_to_end() -> None:
    pipeline = DocumentChunkingPipeline()

    # 1) 准备 3 篇文档：
    #    - 知识库 "tech_docs" 里放 2 篇文档（验证同库多文件不撞车！）
    #    - 知识库 "hr_policy" 里放 1 篇报销制度（验证跨库不串台！）
    res_device = pipeline.process_file(
        SAMPLES_DIR / "05_full_demo.md",
        page_title="设备产品手册",
        kb_id="tech_docs",
    )
    res_api = pipeline.process_text(
        content=(
            "# 网关 API 鉴权指南\n\n"
            "所有接口请求必须在 HTTP Header 中携带 `X-API-Token`。\n\n"
            "```python\n"
            "headers = {'X-API-Token': 'secret_demo_token'}\n"
            "```\n"
        ),
        source_id="鉴权指南.md",
        page_title="网关API鉴权",
        kb_id="tech_docs",
    )
    res_hr = pipeline.process_text(
        content=(
            "# 差旅与餐补报销制度\n\n"
            "员工出差住宿标准为一线城市每晚不超过 600 元，餐费补贴每日 120 元。\n\n"
            "报销需在出差结束后 15 个工作日内通过 OA 系统提交电子发票。\n"
        ),
        source_id="报销制度.md",
        page_title="公司报销制度",
        kb_id="hr_policy",
    )

    # --- 断言 1：三级 ID 全部带唯一前缀，绝对零撞车 ---
    assert res_device.file_id != res_api.file_id != res_hr.file_id
    all_doc_ids = [d.doc_id for d in (res_device.documents + res_api.documents + res_hr.documents)]
    all_chunk_ids = [c.chunk_id for c in (res_device.chunks + res_api.chunks + res_hr.chunks)]
    assert len(all_doc_ids) == len(set(all_doc_ids)), "发现重复 doc_id！"
    assert len(all_chunk_ids) == len(set(all_chunk_ids)), "发现重复 chunk_id！"

    # 检查父引用和占位符全部自动带上了 `{file_id}_` 前缀
    for d in res_device.documents:
        assert d.kb_id == "tech_docs"
        assert d.file_id == res_device.file_id
        assert d.doc_id.startswith(f"{res_device.file_id}_doc_")
        if d.parent_id:
            assert d.parent_id.startswith(f"{res_device.file_id}_doc_")

    print("[PASS] 1. 三级 ID 全局唯一校验通过（零撞车）：")
    print(" ", res_device.summary().splitlines()[0])
    print(" ", res_api.summary().splitlines()[0])
    print(" ", res_hr.summary().splitlines()[0])

    # 2) 把 3 篇文档全部写入【同一个】Milvus Collection + 同一个 DocStore！
    with tempfile.TemporaryDirectory() as tmp:
        retriever = StructuredRetriever(
            db_path=Path(tmp) / "multi_kb.db",
            docstore_path=Path(tmp) / "docstore.json",
        )
        try:
            n1 = retriever.index_result(res_device, reset_collection=True)
            n2 = retriever.index_result(res_api)
            n3 = retriever.index_result(res_hr)
            total_expected_docs = len(res_device.documents) + len(res_api.documents) + len(res_hr.documents)
            assert len(retriever.docstore) == total_expected_docs
            print(f"\n[PASS] 2. 3 篇文档全部写入同一个 Milvus 表！(共 {n1 + n2 + n3} 条切片, {len(retriever.docstore)} 张卡片)")

            # --- 断言 2：跨知识库检索彻底隔离 ---
            ans_hr_in_tech = retriever.search("出差住宿报销标准多少钱？", top_k=3, kb_id="tech_docs")
            assert all(h.kb_id == "tech_docs" for h in ans_hr_in_tech.hits)
            assert "600 元" not in ans_hr_in_tech.assembled_context

            ans_hr_in_hr = retriever.search("出差住宿报销标准多少钱？", top_k=3, kb_id="hr_policy")
            assert len(ans_hr_in_hr.hits) >= 1
            assert all(h.kb_id == "hr_policy" for h in ans_hr_in_hr.hits)
            assert "600 元" in ans_hr_in_hr.assembled_context
            print("[PASS] 3. 跨知识库过滤隔离通过（tech_docs 绝不串出 hr_policy 的报销制度）！")

            # --- 断言 3：同知识库内按 file_id 精准限定单文件检索 ---
            ans_only_api = retriever.search(
                "HTTP Header 怎么鉴权？",
                top_k=3,
                kb_id="tech_docs",
                file_id=res_api.file_id,
            )
            assert len(ans_only_api.hits) >= 1
            assert all(h.file_id == res_api.file_id for h in ans_only_api.hits)
            assert "X-API-Token" in ans_only_api.assembled_context
            print(f"[PASS] 4. 单文件精准检索通过 (仅搜 file_id={res_api.file_id})！")

            # --- 断言 4：按 file_id 安全删除 1 篇文档，另一篇完好无损！ ---
            removed_docs = retriever.delete_by_file(res_api.file_id)
            assert removed_docs == len(res_api.documents)
            # 再搜被删掉的鉴权文档 -> 0 命中！
            ans_after_del = retriever.search("X-API-Token", top_k=3, file_id=res_api.file_id)
            assert len(ans_after_del.hits) == 0
            # 同库另一篇设备手册依然完好可搜！
            ans_device_still_ok = retriever.search("户外选什么防护等级？", top_k=2, kb_id="tech_docs")
            assert len(ans_device_still_ok.hits) >= 1
            assert all(h.file_id == res_device.file_id for h in ans_device_still_ok.hits)
            print(f"[PASS] 5. 按 file_id 安全删除通过（已清空 {res_api.file_id}，同库另一篇设备手册完好无损）！")
        finally:
            retriever.close()


if __name__ == "__main__":
    test_three_level_isolation_end_to_end()
    print("\n🎉 三级数据隔离（kb_id -> file_id -> doc_id / chunk_id）全部验收通过！")
