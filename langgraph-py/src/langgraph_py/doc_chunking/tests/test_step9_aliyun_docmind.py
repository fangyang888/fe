"""Step 9 验收测试：阿里云 DocMind 万能多格式解析器（离线验收 + 真实文件一键试跑）。

运行方式：
1) 离线全链路验收（无需配置 AK/SK，0 费用直接验证页眉去噪、合并表格展开、全链路切片）：
   uv run python src/langgraph_py/doc_chunking/tests/test_step9_aliyun_docmind.py

2) 拿你自己的真实 PDF / Word / PPT / 图片试跑（需先在 .env 配好 ALIBABA_CLOUD_ACCESS_KEY_ID/SECRET）：
   uv run python src/langgraph_py/doc_chunking/tests/test_step9_aliyun_docmind.py /path/to/你的文件.pdf
"""

from pathlib import Path
import sys

from langgraph_py.doc_chunking import (
    AliyunDocMindParser,
    DocumentChunkingPipeline,
    NodeType,
    format_tree,
)

SAMPLES_DIR = Path(__file__).parent / "samples"
OUTPUT_DIR = Path(__file__).parent / "output" / "docmind_demo"


def test_offline_docmind_layouts_to_chunks() -> None:
    """1. 用一份高度仿真的阿里云 DocMind layouts JSON，验证完整转换 + 切片链路！"""
    # 模拟阿里云 GetDocParserResult 返回的真实 layouts 结构：
    # 包含：页眉噪声 + 一级标题 + 正文 + 多级合并单元格 HTML 表格 + 二级标题 + 代码 + 图片
    mock_layouts = [
        {"type": "head", "pageNum": [1], "markdownContent": "XX科技 · 机密内部资料 第1页"},
        {"type": "title", "pageNum": [1], "markdownContent": "# 设备选型规格书"},
        {
            "type": "text",
            "pageNum": [1],
            "markdownContent": "以下对比表汇总了户外与室内两大系列的电气参数：",
        },
        {
            "type": "table",
            "pageNum": [1],
            "markdownContent": (
                "<table>"
                "<thead>"
                "<tr><th rowspan='2'>系列</th><th rowspan='2'>型号</th><th colspan='2'>电气参数</th></tr>"
                "<tr><th>功率</th><th>电压</th></tr>"
                "</thead>"
                "<tbody>"
                "<tr><td rowspan='2'>户外防水系列</td><td>A200</td><td>20 W</td><td>220 V</td></tr>"
                "<tr><td>A300</td><td>30 W</td><td>220 V</td></tr>"
                "<tr><td>室内标准系列</td><td>B100</td><td>10 W</td><td>12 V</td></tr>"
                "</tbody>"
                "</table>"
            ),
        },
        {"type": "foot", "pageNum": [1], "markdownContent": "版权所有 翻印必究"},
        {"type": "title", "pageNum": [2], "markdownContent": "## 接线与快速启动"},
        {
            "type": "figure",
            "pageNum": [2],
            "markdownContent": "![设备电源接线图](https://oss.example.com/doc/wiring_p2.png)",
        },
        {
            "type": "text",
            "pageNum": [2],
            "markdownContent": "接通电源后可执行如下检测脚本：",
        },
        {
            "type": "code",
            "pageNum": [2],
            "markdownContent": "```python\ndef check_health(ip: str) -> bool:\n    return True\n```",
        },
    ]

    parser = AliyunDocMindParser()
    tree = parser.layouts_to_tree(
        layouts=mock_layouts,
        source_id="设备选型规格书.pdf",
        page_title="设备选型规格书",
    )

    # 1) 验证页眉/页脚被干净剔除
    tree_str = format_tree(tree)
    assert "机密内部资料" not in tree_str
    assert "翻印必究" not in tree_str

    # 2) 无缝喂给咱们的总开关 Pipeline（下游一行代码没改！）
    pipeline = DocumentChunkingPipeline(parser=parser)
    result = pipeline.process_tree(tree, source_id="设备选型规格书.pdf")

    # 3) 验证 HTML rowspan/colspan 合并单元格已经被完美展开并压平！
    table_chunks = [c for c in result.chunks if c.node_type == NodeType.TABLE]
    assert len(table_chunks) == 1
    tc = table_chunks[0]
    assert tc.meta["headers"] == ["系列", "型号", "电气参数-功率", "电气参数-电压"], f"表头不对: {tc.meta['headers']}"
    assert "| 户外防水系列 | A300 | 30 W | 220 V |" in tc.content, f"rowspan 未正确填充:\n{tc.content}"
    assert tc.meta.get("page_num") == 1
    assert "[上下文] 以下对比表汇总了户外与室内两大系列的电气参数：" in tc.index_text

    # 4) 验证图片和代码均保留了物理页码 page_num=2 与全模态面包屑
    img_chunks = [c for c in result.chunks if c.node_type == NodeType.IMAGE]
    code_chunks = [c for c in result.chunks if c.node_type == NodeType.CODE]
    assert len(img_chunks) == 1 and img_chunks[0].meta.get("page_num") == 2
    assert len(code_chunks) == 1 and code_chunks[0].meta.get("page_num") == 2
    assert code_chunks[0].meta.get("language") == "python"

    print("[PASS] 1. 阿里云 DocMind layouts -> TreeNode -> 全链路切片验收通过！")
    print(result.summary())
    print("\n展开后的合并单元格 Markdown 表格预览：")
    print(tc.content)


def test_local_md_shortcut_zero_cost() -> None:
    """2. 验证用 AliyunDocMindParser 处理本地 .md 文件时自动走本地解析（0 云端调用、无需 AK/SK）。"""
    pipeline = DocumentChunkingPipeline(parser=AliyunDocMindParser())
    result = pipeline.process_file(SAMPLES_DIR / "05_full_demo.md", page_title="产品手册")
    assert len(result.chunks) == 8
    print("\n[PASS] 2. 万能入口本地 .md 零费用短路测试通过！(产出 8 个 Chunk)")


def run_real_file(file_path_str: str) -> None:
    """3. 用真实阿里云 DocMind API 解析用户指定的本地 PDF / Word / PPT / 图片！"""
    path = Path(file_path_str)
    print(f"正在调用阿里云文档解析（大模型版）处理真实文件: {path} ...")
    pipeline = DocumentChunkingPipeline(parser=AliyunDocMindParser())
    result = pipeline.process_file(path)
    docs_path, chunks_path = result.save_json(OUTPUT_DIR)
    print("\n[PASS] 真实文件解析 + 精细切片完成！")
    print(result.summary())
    print(f"  documents.json -> {docs_path}")
    print(f"  chunks.json    -> {chunks_path}")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        run_real_file(sys.argv[1])
    else:
        test_offline_docmind_layouts_to_chunks()
        test_local_md_shortcut_zero_cost()
        print("\n🎉 Step 9 离线验收全部通过！配置好 .env 里的 AK/SK 后，传入任意 PDF/Word/PPT 路径即可实测！")
