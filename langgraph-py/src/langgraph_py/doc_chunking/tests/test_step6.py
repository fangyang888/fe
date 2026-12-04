"""Step 6 验收测试脚本：验证表格预处理归一化（TableNormalizer）与表格切片器（TableChunker）。

测试覆盖 5 大核心场景：
1. 预处理归一化：多级表头压平（横向 colspan 填充 + 纵向拼接去重）+ 数据列合并单元格向下填充；
2. 分支 1（小表整留 <= 600t）：用 05_full_demo.md 实测，验证不拆行 + 全模态面包屑 + 紧邻前文；
3. 分支 2（大表多行打包 + 每块重复表头）：20 行产品参数表，验证自动按批打包且每块自带表头与行范围；
4. 分支 3（极端超宽单行兜底）：某一行单个单元格塞了 400 字长描述，自动转为 `列名: 值` KV 格式安全切分；
5. 纯 Markdown 兜底解析：即使 meta 里没传 headers/rows，也能从 content 字符串正确还原并切分。

运行方式（在项目根目录执行）：
    uv run python src/langgraph_py/doc_chunking/tests/test_step6.py
"""

import json
from pathlib import Path

from langgraph_py.doc_chunking import (
    ChunkingConfig,
    DocumentStructurer,
    NodeType,
    StructuredDocument,
    TableNormalizer,
)
from langgraph_py.doc_chunking.chunkers import TableChunker
from langgraph_py.doc_chunking.parsers import MarkdownParser

SAMPLES_DIR = Path(__file__).parent / "samples"
OUTPUT_DIR = Path(__file__).parent / "output"


def test_table_normalizer_multi_header_and_merged_cells() -> None:
    """1. 验证多级表头压平 + 数据列合并单元格向下填充。"""
    normalizer = TableNormalizer()
    table = normalizer.normalize(
        header_rows=[
            ["系列", "型号", "电气参数", ""],      # “电气参数”横向合并第 2、3 列
            ["系列", "型号", "功率", "电压"],
        ],
        rows=[
            ["户外防水系列", "A200", "20 W", "220 V"],
            ["",            "A300", "30 W", "220 V"],  # 第 0 列纵向合并留空
            ["室内标准系列", "B100", "10 W", "12 V"],
        ],
        forward_fill_cols=[0],
    )

    assert table.headers == ["系列", "型号", "电气参数-功率", "电气参数-电压"], f"压平失败: {table.headers}"
    assert table.rows[1][0] == "户外防水系列", f"纵向填充失败: {table.rows[1]}"
    assert table.rows[2][0] == "室内标准系列"
    print(f"[PASS] 1. 多级表头压平 & 合并单元格填充通过！表头={table.headers}")
    print(f"          第 2 行补全后={table.rows[1]}")


def test_small_table_keep_whole() -> None:
    """2. 用 05_full_demo.md 实测分支 1：小表整留 + 全模态面包屑 + 紧邻前文。"""
    parser = MarkdownParser()
    structurer = DocumentStructurer()
    table_chunker = TableChunker()

    tree = parser.parse_file(SAMPLES_DIR / "05_full_demo.md", page_title="产品手册")
    docs = structurer.structure(tree, source_id="05_full_demo.md")
    table_docs = [d for d in docs if d.node_type == NodeType.TABLE]
    assert len(table_docs) == 1

    chunks = table_chunker.chunk(table_docs[0])
    assert len(chunks) == 1
    c = chunks[0]
    assert c.meta["split_strategy"] == "keep_whole"
    assert c.meta["is_split_table"] is False
    assert c.meta["row_range"] == [1, 3]
    assert "[路径] 产品手册 / 安装指南" in c.index_text
    assert "[类型] 表格" in c.index_text
    assert "[上下文] 安装前请先确认供电环境和防护等级要求：" in c.index_text
    assert "A100" in c.content and "A200" in c.content and "A300" in c.content
    print(f"[PASS] 2. 小表整体保留通过！(共 3 行全部留在一块, token_count={c.token_count})")


def test_large_table_row_batch_repeat_header() -> None:
    """3. 验证分支 2：大表按多行打包，且每一块都重复携带首行表头与行范围。"""
    # 调小阈值方便用 12 行表格清晰演示分批打包效果（整留上限=180t，每批目标=140t）
    cfg = ChunkingConfig(
        table_keep_whole_max_tokens=180,
        table_chunk_target_tokens=140,
    )
    chunker = TableChunker(config=cfg)

    headers = ["型号", "功率", "防护等级", "适用场景"]
    rows = [
        [f"M{100 + i * 10}", f"{10 + i * 5} W", "IP65" if i % 2 == 0 else "IP67", f"工业厂房/户外走廊区域-{i:02d}"]
        for i in range(1, 13)
    ]
    normalizer = TableNormalizer()
    full_md = normalizer.normalize(headers=headers, rows=rows).to_markdown()

    doc = StructuredDocument(
        doc_id="doc_0040",
        source_id="设备选型手册.md",
        node_type=NodeType.TABLE,
        parent_id="doc_0039",
        breadcrumbs=["设备选型手册", "全系列参数对比"],
        content=full_md,
        surrounding_context="下表汇总了 2026 款全部 12 个工业网关型号的核心电气与防护参数：",
        meta={"headers": headers, "rows": rows},
    )

    chunks = chunker.chunk(doc)
    assert len(chunks) >= 3, f"预期打包成 >= 3 块，实际 {len(chunks)} 块"

    print(f"\n[PASS] 3. 大表多行打包 + 表头重复通过！12 行表格共打包成 {len(chunks)} 块：")
    covered_rows = 0
    for c in chunks:
        assert c.meta["split_strategy"] == "row_batch_repeat_header"
        assert c.meta["is_split_table"] is True
        # 核心断言：每一块都必须以重复表头开头！
        assert c.content.startswith("| 型号 | 功率 | 防护等级 | 适用场景 |")
        assert "[路径] 设备选型手册 / 全系列参数对比" in c.index_text
        assert "[上下文] 下表汇总了" in c.index_text
        body_tokens = chunker.token_counter.count(c.content)
        assert body_tokens <= cfg.table_chunk_target_tokens
        start_r, end_r = c.meta["row_range"]
        covered_rows += end_r - start_r + 1
        print(f"  - {c.chunk_id} (part={c.meta['table_part']}, 行范围={start_r}-{end_r}, 正文={body_tokens}t, 总计={c.token_count}t)")

    assert covered_rows == 12, f"总覆盖行数应为 12，实际 {covered_rows}"

    # 导出真实结果 JSON 方便打开对照看
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_file = OUTPUT_DIR / "step6_chunks.json"
    out_file.write_text(
        json.dumps([c.model_dump(mode="json") for c in chunks], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"          结果已导出至: {out_file}")


def test_wide_row_kv_fallback() -> None:
    """4. 验证分支 3：极端超宽单行自动转为 `列名: 值` 键值对并安全切分。"""
    cfg = ChunkingConfig(
        table_keep_whole_max_tokens=150,
        table_chunk_target_tokens=120,
        text_overlap_tokens=20,
    )
    chunker = TableChunker(config=cfg)

    long_desc = (
        "该旗舰型号支持双路冗余供电、宽温运行（-40°C 至 +85°C）以及硬件级国密加密传输。"
        "内置边缘计算单元可直接运行异常检测模型，断网期间支持本地缓存 30 天历史数据，恢复联网后自动断点续传。"
        "安装时建议使用标准 35mm DIN 导轨固定，并确保接地电阻小于 4 欧姆以获得最佳防雷保护效果。"
    )
    headers = ["型号", "详细功能与安装规范"]
    rows = [
        ["A100", "标准入门款。"],
        ["X999", long_desc],  # 这一行自己就远超 120 tokens！
        ["A200", "增强防水款。"],
    ]
    doc = StructuredDocument(
        doc_id="doc_0041",
        source_id="旗舰参数.md",
        node_type=NodeType.TABLE,
        breadcrumbs=["旗舰参数", "详细说明表"],
        content=TableNormalizer().normalize(headers=headers, rows=rows).to_markdown(),
        meta={"headers": headers, "rows": rows},
    )

    chunks = chunker.chunk(doc)
    kv_chunks = [c for c in chunks if c.meta["split_strategy"] == "wide_row_kv"]
    normal_chunks = [c for c in chunks if c.meta["split_strategy"] == "row_batch_repeat_header"]

    assert len(normal_chunks) == 2  # A100 和 A200 各自保持正常 Markdown 表格
    assert len(kv_chunks) >= 2      # 超宽行 X999 被转成 KV 清单并切成了多块
    assert "第 2 行记录" in kv_chunks[0].content
    assert "- 型号: X999" in kv_chunks[0].content
    for c in chunks:
        assert chunker.token_counter.count(c.content) <= cfg.table_chunk_target_tokens
    print(f"\n[PASS] 4. 超宽单行转 KV 兜底通过！(正常表格块={len(normal_chunks)}, KV切分块={len(kv_chunks)})")


def test_raw_markdown_fallback_without_meta() -> None:
    """5. 验证即使 doc.meta 里没传 headers/rows，也能直接从纯 Markdown 表格字符串解析切分。"""
    raw_md = "| 字段 | 类型 | 必填 |\n| --- | --- | --- |\n| order_id | string | 是 |\n| amount | int | 是 |"
    doc = StructuredDocument(
        doc_id="doc_0042",
        source_id="api.md",
        node_type=NodeType.TABLE,
        breadcrumbs=["API文档", "下单参数"],
        content=raw_md,
        meta={},  # 故意不传 headers/rows！
    )
    chunks = TableChunker().chunk(doc)
    assert len(chunks) == 1
    assert chunks[0].meta["headers"] == ["字段", "类型", "必填"]
    assert chunks[0].meta["num_rows"] == 2
    print("[PASS] 5. 纯 Markdown 无 meta 兜底解析通过！")


if __name__ == "__main__":
    test_table_normalizer_multi_header_and_merged_cells()
    test_small_table_keep_whole()
    test_large_table_row_batch_repeat_header()
    test_wide_row_kv_fallback()
    test_raw_markdown_fallback_without_meta()
    print("\n🎉 Step 6 全部验证通过！")
