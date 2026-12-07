"""Step 11 验收测试：验证免费开源 DoclingParser 本地解析 HTML / DOCX / PDF / Markdown！

运行方式：
1) 默认运行（自动测试本地 .md 秒通 + HTML 表格/标题解析 + 缓存复用，零云端费用）：
   uv run python src/langgraph_py/doc_chunking/tests/test_docling_parser.py

2) 拿你自己的真实 PDF / Word / PPT / Excel 试跑（导出转换后的 Markdown 与切片结果）：
   uv run python src/langgraph_py/doc_chunking/tests/test_docling_parser.py /path/to/你的文件.pdf
"""

from pathlib import Path
import sys
import tempfile

from langgraph_py.doc_chunking import (
    AliyunDocMindParser,
    DoclingParser,
    DocumentChunkingPipeline,
    KnowledgeBaseManager,
    MarkdownParser,
    NodeType,
    create_parser,
)

SAMPLES_DIR = Path(__file__).parent / "samples"
OUTPUT_DIR = Path(__file__).parent / "output" / "docling_demo"


def test_docling_md_and_html_end_to_end() -> None:
    """1. 测试本地 .md 零模型直通 + 2. 用 Docling 真实解析带标题和表格的 HTML 文档（无需下载大模型即可极快验证）！"""
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        cache_dir = tmp_path / "cache"
        parser = DoclingParser(cache_dir=cache_dir)

        # 1) 测试 .md 文件走本地快速直通
        pipeline = DocumentChunkingPipeline(parser=parser)
        res_md = pipeline.process_file(SAMPLES_DIR / "05_full_demo.md", kb_id="demo")
        assert len(res_md.chunks) == 8
        print(f"[PASS] 1. DoclingParser 处理 .md 本地秒通！(产出 {len(res_md.chunks)} 块)")

        # 2) 构造一份带多级标题 + 表格的真实 HTML，实测 Docling DocumentConverter 解析 + 全链路切片！
        html_file = tmp_path / "产品规格书.html"
        html_file.write_text(
            """<!DOCTYPE html>
<html>
<head><meta charset="utf-8"><title>产品规格书</title></head>
<body>
  <h1>工业网关产品规格书</h1>
  <p>本文档介绍工业网关的核心电气参数与防护等级要求。</p>
  <h2>型号对比表</h2>
  <p>选型前请核对下表中的功率与防护指标：</p>
  <table>
    <thead>
      <tr><th>型号</th><th>功率</th><th>防护等级</th></tr>
    </thead>
    <tbody>
      <tr><td>G100</td><td>10 W</td><td>IP54</td></tr>
      <tr><td>G200</td><td>20 W</td><td>IP65</td></tr>
    </tbody>
  </table>
</body>
</html>
""",
            encoding="utf-8",
        )

        res_html = pipeline.process_file(html_file, kb_id="demo")
        assert res_html.tree.raw_meta.get("parser") == "docling"
        table_chunks = [c for c in res_html.chunks if c.node_type == NodeType.TABLE]
        assert len(table_chunks) == 1
        assert "G200" in table_chunks[0].content and "IP65" in table_chunks[0].content
        assert "选型前请核对" in table_chunks[0].index_text

        # 验证本地 SHA-256 缓存已生成
        cached_files = list(cache_dir.glob("*.md"))
        assert len(cached_files) == 1, "预期生成 1 份本地 Docling Markdown 缓存！"
        print(f"[PASS] 2. Docling 真实转换 HTML + 表格提取 + 切片全部通过！(缓存已生成: {cached_files[0].name})")
        print(res_html.summary())

        # 3) 验证统一解析器切换接口（create_parser + KnowledgeBaseManager.switch_parser）
        assert isinstance(create_parser("docling"), DoclingParser)
        assert isinstance(create_parser("aliyun"), AliyunDocMindParser)
        assert isinstance(create_parser("markdown"), MarkdownParser)

        with KnowledgeBaseManager(storage_dir=tmp_path / "kb_switch_test", parser_provider="docling") as kb:
            assert kb.parser_name == "DoclingParser"
            assert kb.switch_parser("aliyun") == "AliyunDocMindParser"
            assert kb.switch_parser("docling", enable_ocr=False) == "DoclingParser"
            assert kb.pipeline.parser.enable_ocr is False  # type: ignore[attr-defined]
        print("\n[PASS] 3. 解析器一键切换接口验证通过（docling <-> aliyun <-> markdown 自由无缝热切换）！")


def run_real_file(file_path_str: str) -> None:
    """用本地免费 Docling 解析任意真实 PDF / DOCX / PPTX / XLSX / HTML 文件！"""
    path = Path(file_path_str)
    print(f"正在使用本地开源 Docling 解析: {path}（首次解析 PDF 可能需要自动下载本地版面模型）...")
    parser = DoclingParser()
    md_text = parser.convert_to_markdown(path)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    md_out = OUTPUT_DIR / f"{path.stem}.md"
    md_out.write_text(md_text, encoding="utf-8")

    result = DocumentChunkingPipeline(parser=parser).process_file(path, kb_id="docling_test")
    docs_path, chunks_path = result.save_json(OUTPUT_DIR)

    print("\n[PASS] 本地 Docling 解析 + 结构化精细切片完成！")
    print(result.summary())
    print(f"  转换后的 Markdown -> {md_out}")
    print(f"  documents.json    -> {docs_path}")
    print(f"  chunks.json       -> {chunks_path}")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        run_real_file(sys.argv[1])
    else:
        test_docling_md_and_html_end_to_end()
        print("\n🎉 Step 11（Docling 本地免费全格式解析器）验收通过！")
