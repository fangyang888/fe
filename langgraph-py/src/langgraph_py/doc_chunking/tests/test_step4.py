"""Step 4 验收测试脚本：验证正文（页面/章节）与图片精细化切片器。

测试覆盖 6 大场景：
1. 空壳标题过滤：indexable=False 的文档返回空列表 []；
2. 短章节整体保留 + 占位符引用提取：验证 referenced_doc_ids 准确提取且去重；
3. 超长章节三级切分 + Overlap + 面包屑继承：亲眼观察 chunk 1 / 2 / 3 的重叠衔接；
4. 极端无标点超长句兜底切分：验证不死循环、不超限、不出现中文乱码 ''；
5. 普通图片整体保留：验证全模态面包屑 + 紧邻前文 + image_id；
6. 超长截图 OCR 描述拆分：验证切出的多个子 Chunk 共享同一 image_id 与 url。

运行方式（在项目根目录执行）：
    uv run python src/langgraph_py/doc_chunking/tests/test_step4.py
"""

import json
from pathlib import Path

from langgraph_py.doc_chunking import (
    ChunkingConfig,
    DocumentStructurer,
    NodeType,
    StructuredDocument,
)
from langgraph_py.doc_chunking.chunkers import ImageChunker, TextChunker
from langgraph_py.doc_chunking.parsers import MarkdownParser

SAMPLES_DIR = Path(__file__).parent / "samples"
OUTPUT_DIR = Path(__file__).parent / "output"


def test_empty_shell_skipped() -> None:
    """1. 验证空壳标题（indexable=False）不会产出 Chunk。"""
    shell_doc = StructuredDocument(
        doc_id="doc_0001",
        source_id="demo.md",
        node_type=NodeType.HEADING,
        breadcrumbs=["产品手册", "第一部分"],
        content="{{REF:doc_0002|类型=子章节|摘要=1.1 详情}}",
        indexable=False,
    )
    chunks = TextChunker().chunk(shell_doc)
    assert chunks == []
    print("[PASS] 1. 空壳标题自动跳过，返回 []")


def test_short_heading_and_ref_extraction() -> None:
    """2. 用 05_full_demo.md 跑通“解析 -> 结构化 -> 正文/图片切片”，验证引用提取与面包屑。"""
    parser = MarkdownParser()
    structurer = DocumentStructurer()
    text_chunker = TextChunker()
    image_chunker = ImageChunker()

    tree = parser.parse_file(SAMPLES_DIR / "05_full_demo.md", page_title="产品手册")
    docs = structurer.structure(tree, source_id="05_full_demo.md")

    all_chunks = []
    for doc in docs:
        if doc.node_type in (NodeType.PAGE, NodeType.HEADING):
            all_chunks.extend(text_chunker.chunk(doc))
        elif doc.node_type == NodeType.IMAGE:
            all_chunks.extend(image_chunker.chunk(doc))

    # 找到“安装指南”章节的 Chunk，验证它提取到了 3 个子引用（表格、图片、子章节）
    install_chunks = [c for c in all_chunks if c.breadcrumbs == ["产品手册", "安装指南"] and c.node_type == NodeType.HEADING]
    assert len(install_chunks) == 1
    assert len(install_chunks[0].referenced_doc_ids) == 3
    assert "[路径] 产品手册 / 安装指南" in install_chunks[0].index_text
    assert "[类型] 章节" in install_chunks[0].index_text

    # 找到图片的 Chunk，验证全模态面包屑 + 紧邻前文 + image_id
    image_chunks = [c for c in all_chunks if c.node_type == NodeType.IMAGE]
    assert len(image_chunks) == 1
    img_chunk = image_chunks[0]
    assert img_chunk.breadcrumbs == ["产品手册", "安装指南"]
    assert "[路径] 产品手册 / 安装指南" in img_chunk.index_text
    assert "[类型] 图片" in img_chunk.index_text
    assert "[上下文]" in img_chunk.index_text and "IP65" in img_chunk.index_text
    assert img_chunk.meta["image_id"] == img_chunk.doc_id
    assert img_chunk.meta["is_split_description"] is False

    # 导出 JSON 方便肉眼查看
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_file = OUTPUT_DIR / "step4_chunks.json"
    out_file.write_text(
        json.dumps([c.model_dump(mode="json") for c in all_chunks], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"[PASS] 2. 05_full_demo.md 正文+图片切片通过！共产出 {len(all_chunks)} 个 Chunk")
    print(f"          结果已导出至: {out_file}")


def test_long_text_with_overlap() -> None:
    """3. 验证超长正文触发 段落->句子->控长 + Overlap + 面包屑继承。"""
    # 故意把阈值调小（max=90, overlap=25），方便用一小段话直观看到切出 3 个 Chunk 的重叠效果
    cfg = ChunkingConfig(text_max_tokens=90, text_overlap_tokens=25)
    chunker = TextChunker(config=cfg)

    long_content = (
        "第一步：打开设备包装箱，核对主机、电源适配器、网线和保修卡是否齐全。"
        "如果发现外观破损或配件缺失，请先拍照留存并联系售后客服处理。\n\n"
        "第二步：将设备平稳放置在通风干燥的桌面或机架上，远离高温热源与强磁干扰。"
        "接着接通标准 220V 电源，观察正面状态指示灯是否在 10 秒内由红转绿。\n\n"
        "{{REF:doc_0003|类型=图片|摘要=设备指示灯状态说明图}}\n\n"
        "第三步：使用网线连接设备 LAN 口与电脑，在浏览器输入默认管理地址完成初始化向导。"
        "初始化完成后务必第一时间修改默认管理员密码，避免设备暴露在局域网风险中。"
    )
    doc = StructuredDocument(
        doc_id="doc_0010",
        source_id="产品手册.md",
        node_type=NodeType.HEADING,
        parent_id="doc_0001",
        breadcrumbs=["产品手册", "安装指南"],
        content=long_content,
    )

    chunks = chunker.chunk(doc)
    assert len(chunks) >= 3, f"预期至少切出 3 块，实际切出 {len(chunks)} 块"

    print(f"\n[PASS] 3. 超长正文切分通过（max=90t, overlap=25t），共切出 {len(chunks)} 块：")
    for c in chunks:
        assert c.breadcrumbs == ["产品手册", "安装指南"]
        assert "[路径] 产品手册 / 安装指南" in c.index_text
        assert "\ufffd" not in c.content
        body_tokens = chunker.token_counter.count(c.content)
        assert body_tokens <= cfg.text_max_tokens, f"正文超出上限: {body_tokens} > {cfg.text_max_tokens}"
        print(f"  - {c.chunk_id} (正文={body_tokens}t, 含头部总计={c.token_count}t, refs={c.referenced_doc_ids})")
        print(f"    内容: {c.content.replace(chr(10), ' ↵ ')}")


def test_hard_split_no_punctuation() -> None:
    """4. 验证极端情况：一整段完全没有标点的超长中文，触发第 3 级 Token 安全硬切且无乱码。"""
    cfg = ChunkingConfig(text_max_tokens=50, text_overlap_tokens=10)
    chunker = TextChunker(config=cfg)

    no_punc_text = "这是一段完全没有任何标点符号也没有换行的超长测试文字用来验证第三级强制长度控制逻辑" * 4
    doc = StructuredDocument(
        doc_id="doc_0011",
        source_id="edge.md",
        node_type=NodeType.HEADING,
        breadcrumbs=["边界测试"],
        content=no_punc_text,
    )
    chunks = chunker.chunk(doc)
    assert len(chunks) >= 3
    for c in chunks:
        assert "\ufffd" not in c.content, f"硬切出现乱码: {c.content!r}"
        assert chunker.token_counter.count(c.content) <= cfg.text_max_tokens
    print(f"\n[PASS] 4. 无标点极端长句兜底硬切通过！切出 {len(chunks)} 块，全部无乱码且 <= 50t")


def test_long_image_ocr_split() -> None:
    """5. 验证超长截图 OCR 描述拆分后，所有子块共享同一个 image_id 与 url。"""
    cfg = ChunkingConfig(image_desc_max_tokens=100, text_overlap_tokens=20)
    img_chunker = ImageChunker(config=cfg)

    long_ocr = (
        "界面顶部导航栏包含概览、设备管理、告警中心与系统设置四个入口。"
        "左侧菜单展开了固件升级、日志导出和网络诊断功能。\n\n"
        "中间监控面板实时展示当前 CPU 负载 23%、内存占用 48%、磁盘剩余 120GB。"
        "下方告警列表显示最近 24 小时共发生 2 条高温预警，均已自动恢复。\n\n"
        "右下角弹窗提示检测到新版本固件 v2.4.1，建议在业务低峰期点击立即升级按钮完成更新。"
    )
    img_doc = StructuredDocument(
        doc_id="doc_0020",
        source_id="运维手册.md",
        node_type=NodeType.IMAGE,
        parent_id="doc_0019",
        breadcrumbs=["运维手册", "监控大盘"],
        content=long_ocr,
        surrounding_context="下图展示了系统监控主界面的各个功能区域：",
        meta={"url": "images/dashboard_full.png", "alt": "监控大盘完整截图"},
    )

    chunks = img_chunker.chunk(img_doc)
    assert len(chunks) >= 2
    for idx, c in enumerate(chunks):
        assert c.meta["image_id"] == "doc_0020"
        assert c.meta["url"] == "images/dashboard_full.png"
        assert c.meta["is_split_description"] is True
        assert "[路径] 运维手册 / 监控大盘" in c.index_text
        assert "[上下文] 下图展示了系统监控主界面的各个功能区域：" in c.index_text
        assert c.chunk_index == idx

    print(f"[PASS] 5. 超长截图 OCR 描述拆分通过！切出 {len(chunks)} 块，全部共享 image_id='doc_0020'")


if __name__ == "__main__":
    test_empty_shell_skipped()
    test_short_heading_and_ref_extraction()
    test_long_text_with_overlap()
    test_hard_split_no_punctuation()
    test_long_image_ocr_split()
    print("\n🎉 Step 4 全部验证通过！")
