"""第 3 关手写练习（对应 Step 3：把嵌套树 TreeNode 拆平成 StructuredDocument 数组）。

本关直接拿设计文档 `structured_document_chunking_design.md` 第 4.2 节的真实例子来练手！
输入是一棵小树（PAGE -> H1 安装指南 -> [前文段落, TABLE 表格, H2 注意事项 -> 段落]），
请你亲手把它转换成 4 张互相指路的 StructuredDocument 卡片！

写完后运行下面命令自动判题：
    uv run python src/langgraph_py/doc_chunking/exercises/ex3_step3_tree_to_documents.py
"""

from langgraph_py.doc_chunking import (
    ChildRef,
    NodeType,
    StructuredDocument,
    TreeNode,
    format_documents_summary,
)


# =====================================================================
# 练习 3.1：亲手把一棵树拆平成 list[StructuredDocument]
# =====================================================================
def simple_tree_to_documents(root: TreeNode, source_id: str = "产品手册.md") -> list[StructuredDocument]:
    """把一棵包含 PAGE / HEADING / PARAGRAPH / TABLE 的树，拆平为 list[StructuredDocument]。

    需要实现 Step 3 的 5 个核心规则：
    1. 每个 PAGE / HEADING / TABLE 分配唯一 doc_id（如 "doc_0001", "doc_0002"...）；
    2. 维护面包屑：每个节点把父级的 breadcrumbs 复制一份（list(...)），若是 PAGE/HEADING 再 append 自己的 title；
    3. 容器节点（PAGE / HEADING）遍历 children 时：
       - 遇到 PARAGRAPH：追加进 body_parts，记录 has_text = True，并更新 last_para = child.text.strip()；
       - 遇到 HEADING：递归处理子章节 -> 创建 ChildRef(ref_doc_id=..., node_type=HEADING, summary=child.title)
         -> 把 ref.to_placeholder() 追加进 body_parts，并清空 last_para = ""；
       - 遇到 TABLE：创建独立 TABLE 的 StructuredDocument（parent_id 指向自己，breadcrumbs 继承自己，
         surrounding_context=last_para，content=child.text）
         -> 创建 ChildRef(ref_doc_id=..., node_type=TABLE, summary="设备参数表")
         -> 把 ref.to_placeholder() 追加进 body_parts；
    4. 空壳过滤：容器节点如果 has_text is False，设置 indexable=False（但依然留在结果列表里！）；
    5. 顺序保持“爸爸在前、儿子在后”（提示：先 docs.append(None) 占坑，递归完再回填）。

    写完这 35 行左右，Step 3 的全部精髓就刻进脑子里了！
    """
    # TODO: 删除下面这行，亲手实现 simple_tree_to_documents
    raise NotImplementedError("请完成练习 3.1：simple_tree_to_documents")


# =====================================================================
# 构造设计文档第 4.2 节一模一样的输入树 + 自动判题器（不用改）
# =====================================================================
def _build_design_doc_sample_tree() -> TreeNode:
    return TreeNode(
        node_id="node_001",
        node_type=NodeType.PAGE,
        title="产品手册",
        level=0,
        children=[
            TreeNode(
                node_id="node_002",
                node_type=NodeType.HEADING,
                title="安装指南",
                level=1,
                children=[
                    TreeNode(
                        node_id="node_003",
                        node_type=NodeType.PARAGRAPH,
                        text="安装前请先核对设备功率参数：",
                    ),
                    TreeNode(
                        node_id="node_004",
                        node_type=NodeType.TABLE,
                        text="| 型号 | 功率 |\n| --- | --- |\n| A100 | 10 W |\n| A200 | 20 W |",
                        raw_meta={"headers": ["型号", "功率"], "rows": [["A100", "10 W"], ["A200", "20 W"]]},
                    ),
                    TreeNode(
                        node_id="node_005",
                        node_type=NodeType.HEADING,
                        title="注意事项",
                        level=2,
                        children=[
                            TreeNode(
                                node_id="node_006",
                                node_type=NodeType.PARAGRAPH,
                                text="请务必先断电再接线。",
                            ),
                        ],
                    ),
                ],
            )
        ],
    )


def _run_grader() -> None:
    print("开始批改 第 3 关（Step 3）...\n")

    tree = _build_design_doc_sample_tree()
    docs = simple_tree_to_documents(tree, source_id="产品手册.md")

    assert len(docs) == 4, f"预期拆出 4 张卡片 (PAGE, 安装指南, TABLE, 注意事项)，实际 {len(docs)} 张"
    d_page, d_install, d_table, d_note = docs

    # 1) 验证空壳 PAGE
    assert d_page.node_type == NodeType.PAGE
    assert d_page.parent_id is None
    assert d_page.indexable is False, "PAGE 下没有直接段落，应该标记为 indexable=False"
    assert d_page.breadcrumbs == ["产品手册"]
    assert f"{{{{REF:{d_install.doc_id}|" in d_page.content

    # 2) 验证“安装指南”父章节
    assert d_install.node_type == NodeType.HEADING
    assert d_install.parent_id == d_page.doc_id
    assert d_install.indexable is True
    assert d_install.breadcrumbs == ["产品手册", "安装指南"]
    assert "安装前请先核对设备功率参数：" in d_install.content
    assert f"{{{{REF:{d_table.doc_id}|" in d_install.content
    assert f"{{{{REF:{d_note.doc_id}|" in d_install.content

    # 3) 验证表格子卡片（全模态面包屑 + 紧邻前文）
    assert d_table.node_type == NodeType.TABLE
    assert d_table.parent_id == d_install.doc_id
    assert d_table.breadcrumbs == ["产品手册", "安装指南"]
    assert "核对设备功率参数" in d_table.surrounding_context

    # 4) 验证“注意事项”子章节
    assert d_note.node_type == NodeType.HEADING
    assert d_note.parent_id == d_install.doc_id
    assert d_note.breadcrumbs == ["产品手册", "安装指南", "注意事项"]
    assert d_note.content == "请务必先断电再接线。"

    print("  ✅ 练习 3.1 全部通过！你亲手拆出来的 4 张卡片如下：\n")
    print(format_documents_summary(docs))
    print("🎉 恭喜通关第 3 关！可以前往 ex4_step4_doc_to_chunks.py！")


if __name__ == "__main__":
    try:
        _run_grader()
    except NotImplementedError as e:
        print(f"⏳ 尚未完成 -> {e}")
