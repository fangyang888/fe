"""第 4 关手写练习（对应 Step 4：正文 Overlap 切分、正则抽引用、图片 Chunk 构造）。

本关直接拿 `step4_text_and_image_chunker.md` 里的例子 A 和例子 B 来让你亲手敲代码转换！
一共 3 道小练习：
  练习 4.1：用正则抽出正文里所有 {{REF:doc_id|...}} 的 ID（保序去重）+ 拼出 index_text；
  练习 4.2：亲手把例子 A 的 4 个段落打包成带 Overlap 重叠的 2 个文本块；
  练习 4.3：亲手把例子 B 的图片 StructuredDocument 转换成带 image_id 的 Chunk。

写完后运行下面命令自动判题：
    uv run python src/langgraph_py/doc_chunking/exercises/ex4_step4_doc_to_chunks.py
"""

import re

from langgraph_py.doc_chunking import (
    Chunk,
    NodeType,
    StructuredDocument,
    TokenCounter,
)


# =====================================================================
# 练习 4.1：提取占位符引用 ID + 拼装全模态 index_text
# =====================================================================
def extract_ref_ids(text: str) -> list[str]:
    """用正则抽出 text 里所有 {{REF:doc_id|...}} 中的 doc_id，并按首次出现顺序去重。

    示例输入：
        "前文 {{REF:doc_0003|类型=表格|摘要=参数}} 中间 {{REF:doc_0004|类型=图片|摘要=图}} 重复 {{REF:doc_0003|类型=表格|摘要=参数}}"
    预期输出：
        ["doc_0003", "doc_0004"]

    提示：
    - 正则表达式：r"\\{\\{REF:([^|}\\s]+)\\|[^}]*\\}\\}"
    - 保序去重一行写法：list(dict.fromkeys(found))
    """
    REF_PLACEHOLDER_PATTERN = re.compile(r"\{\{REF:([^|}\s]+)\|[^}]*\}\}")
    text =  "前文 {{REF:doc_0003|类型=表格|摘要=参数}} 中间 {{REF:doc_0004|类型=图片|摘要=图}} 重复 {{REF:doc_0003|类型=表格|摘要=参数}}"
    found = REF_PLACEHOLDER_PATTERN.findall(text)
    return list(dict.fromkeys(found))



def build_index_text(breadcrumbs: list[str], type_label: str, body: str, context: str = "") -> str:
    """按统一模板拼装增强检索文本 index_text：
        [路径] 产品手册 / 安装指南
        [类型] 图片
        [上下文] ...（注意：只有当 context 非空时才加这一行！）
        ---
        <body>
    """
    # TODO: 删除下面这行，拼装并返回 index_text
    raise NotImplementedError("请完成练习 4.1b：build_index_text")


# =====================================================================
# 练习 4.2：亲手实现“例子 A”的段落打包 + Overlap 重叠
# =====================================================================
def pack_paragraphs_with_overlap(
    paragraphs: list[str],
    max_tokens: int,
    overlap_tokens: int,
) -> list[str]:
    """把一组段落 paragraphs（每段本身都不超过 max_tokens）打包成多个文本块，
    块内段落之间用 "\\n\\n" 拼接，并在相邻块之间带上上一块末尾的完整重叠段落！

    提示（对照 step4 例子 A 的慢动作图示，核心只要 15~20 行）：
    1. counter = TokenCounter("cl100k_base")
    2. chunks: list[str] = []
       current: list[str] = []   # 当前块正在攒的段落列表
    3. 遍历 for para in paragraphs:
       - 试探：trial = "\\n\\n".join(current + [para])
       - 如果 not current 或者 counter.count(trial) <= max_tokens：
           直接 current.append(para)
       - 否则（放不下了！）：
           a) 先把当前块封包：chunks.append("\\n\\n".join(current))
           b) 算 Overlap：从 current 末尾往前尽量拿完整段落放进 overlap 列表，
              要求 counter.count("\\n\\n".join(overlap)) <= overlap_tokens
              并且 counter.count("\\n\\n".join(overlap + [para])) <= max_tokens
           c) 开启下一块：current = overlap + [para]
    4. 循环结束后，如果 current 非空，把最后一块封包进 chunks
    5. 返回 chunks
    """
    # TODO: 删除下面这行，亲手写出段落打包 + Overlap 逻辑
    raise NotImplementedError("请完成练习 4.2：pack_paragraphs_with_overlap")


# =====================================================================
# 练习 4.3：亲手把图片 StructuredDocument 转成 Chunk（对应例子 B）
# =====================================================================
def convert_image_doc_to_chunk(doc: StructuredDocument) -> Chunk:
    """把一张普通图片 StructuredDocument 整体保留为 1 个 Chunk：
    - index_text 复用你上面写的 build_index_text(..., type_label="图片", context=doc.surrounding_context)
    - content 直接放干净的 doc.content.strip()
    - token_count 用 TokenCounter().count(index_text)
    - meta 里保留原 doc.meta，并额外加上 "image_id": doc.doc_id
    """
    # TODO: 删除下面这行，亲手组装并返回图片 Chunk
    raise NotImplementedError("请完成练习 4.3：convert_image_doc_to_chunk")


# =====================================================================
# 下方是自动判题器（不用改，直接运行本文件即可验收！）
# =====================================================================
def _run_grader() -> None:
    print("开始批改 第 4 关（Step 4）...\n")

    # 批改 4.1a
    ref_sample = (
        "前文 {{REF:doc_0003|类型=表格|摘要=参数表}} "
        "中间 {{REF:doc_0004|类型=图片|摘要=接线图}} "
        "重复 {{REF:doc_0003|类型=表格|摘要=参数表}}"
    )
    ids = extract_ref_ids(ref_sample)
    assert ids == ["doc_0003", "doc_0004"], f"提取结果不对: {ids}"
    print(f"  ✅ 练习 4.1a 通过：提取并去重得到 {ids}")

    # 批改 4.1b
    idx_no_ctx = build_index_text(["产品手册", "安装指南"], "章节", "正文内容")
    assert idx_no_ctx == "[路径] 产品手册 / 安装指南\n[类型] 章节\n---\n正文内容", f"格式不匹配:\n{idx_no_ctx}"
    idx_with_ctx = build_index_text(["产品手册", "安装指南"], "图片", "接线图", context="户外请选IP65")
    assert idx_with_ctx == "[路径] 产品手册 / 安装指南\n[类型] 图片\n[上下文] 户外请选IP65\n---\n接线图"
    print("  ✅ 练习 4.1b 通过：全模态 index_text 拼接格式完全正确！")

    # 批改 4.2（直接用例子 A 的 4 个段落！）
    example_a_paragraphs = [
        "第一步：打开包装箱核对配件。",
        "第二步：接通220V电源观察指示灯。",
        "{{REF:doc_0003|类型=图片|摘要=指示灯说明图}}",
        "第三步：连接网线完成初始化。",
    ]
    packed = pack_paragraphs_with_overlap(example_a_paragraphs, max_tokens=60, overlap_tokens=30)
    assert len(packed) == 2, f"预期切出 2 块，实际切出 {len(packed)} 块: {packed}"
    assert "第一步" in packed[0] and "第二步" in packed[0] and "{{REF:doc_0003|" in packed[0]
    assert "{{REF:doc_0003|" in packed[1] and "第三步" in packed[1]
    assert "第一步" not in packed[1]
    print("  ✅ 练习 4.2 通过！你亲手切出的例子 A 两块结果：")
    for i, piece in enumerate(packed):
        print(f"     chunk_{i:03d}: {piece.replace(chr(10), ' ↵ ')}")

    # 批改 4.3（直接用例子 B 的图片文档！）
    img_doc = StructuredDocument(
        doc_id="doc_0004",
        source_id="产品手册.md",
        node_type=NodeType.IMAGE,
        parent_id="doc_0002",
        breadcrumbs=["产品手册", "安装指南"],
        content="设备接线示意图 - 标准接线图",
        surrounding_context="> 注意：户外场景请至少选择 IP65 及以上型号。",
        meta={"url": "images/wiring.png", "alt": "设备接线示意图"},
    )
    img_chunk = convert_image_doc_to_chunk(img_doc)
    assert img_chunk.chunk_id == "doc_0004_chunk_000"
    assert img_chunk.parent_doc_id == "doc_0002"
    assert img_chunk.content == "设备接线示意图 - 标准接线图"
    assert "[路径] 产品手册 / 安装指南" in img_chunk.index_text
    assert "[上下文] > 注意：户外场景请至少选择 IP65 及以上型号。" in img_chunk.index_text
    assert img_chunk.meta["image_id"] == "doc_0004"
    assert img_chunk.meta["url"] == "images/wiring.png"
    assert img_chunk.token_count == TokenCounter().count(img_chunk.index_text)
    print(f"  ✅ 练习 4.3 通过！图片 Chunk 转换正确 (token_count={img_chunk.token_count})")

    print("\n🎉 恭喜你全部通关 Step 1 ~ Step 4 手写实战练习！")


if __name__ == "__main__":
    try:
        _run_grader()
    except NotImplementedError as e:
        print(f"⏳ 尚未完成 -> {e}")
