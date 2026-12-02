"""第 2 关手写练习（对应 Step 2：Markdown 解析的核心 2 个转换）。

Step 2 代码虽然长，但真正需要记住的核心就 2 件事：
  练习 2.1：用“标题栈 heading_stack”把平铺的标题/段落列表折叠成嵌套 TreeNode；
  练习 2.2：调用 markdown-it-py 的 API，从 Markdown 表格文本中抽出 headers 和 rows。

写完后运行下面命令自动判题：
    uv run python src/langgraph_py/doc_chunking/exercises/ex2_step2_markdown_to_tree.py
"""

from markdown_it import MarkdownIt

from langgraph_py.doc_chunking import NodeType, TreeNode
from langgraph_py.doc_chunking.parsers import format_tree


# =====================================================================
# 练习 2.1：亲手写“标题栈”算法（写过一次这辈子都忘不掉！）
# =====================================================================
def fold_items_into_tree(items: list[tuple[str, str]], page_title: str = "产品手册") -> TreeNode:
    """给定一个已经排好队的扁平列表 items，例如：
        [
            ("P",  "前言段落"),
            ("H1", "第一章 安装"),
            ("P",  "安装说明"),
            ("H2", "1.1 环境准备"),
            ("P",  "需要 Python 3.13"),
            ("H2", "1.2 下载代码"),
            ("H1", "第二章 排查"),
            ("P",  "检查网络"),
        ]

    请你用“标题栈”把它折叠成一棵嵌套的 TreeNode 返回：
    提示（核心就 10 行！）：
    1. 先创建根节点 page_node = TreeNode(node_id="n0", node_type=NodeType.PAGE, title=page_title, level=0)
    2. 初始化栈：heading_stack = [page_node]
    3. 遍历 for idx, (kind, text) in enumerate(items, start=1):
       - 如果是 "P"（普通段落）：
         创建 PARAGRAPH 节点，直接 append 到当前栈顶 heading_stack[-1].children 里！
       - 如果 kind 以 "H" 开头（如 "H1" / "H2" / "H3"）：
         a) 算出 level = int(kind[1:])
         b) 创建 HEADING 节点（title=text, level=level）
         c) 【最关键的一行 while】：
            while len(heading_stack) > 1 and heading_stack[-1].level >= level:
                heading_stack.pop()
         d) 挂到当前栈顶 heading_stack[-1].children.append(heading_node)
         e) 把新标题压入栈顶：heading_stack.append(heading_node)
    4. 最后返回 page_node
    """
    # TODO: 删除下面这行，亲手实现标题栈折叠逻辑
    raise NotImplementedError("请完成练习 2.1：fold_items_into_tree")


# =====================================================================
# 练习 2.2：亲手调 markdown-it-py 提取表格的 headers 和 rows
# =====================================================================
def extract_table_data(markdown_table: str) -> tuple[list[str], list[list[str]]]:
    """给定一段 Markdown 表格字符串（如 samples/04_table.md 里的表格），
    请你用 markdown-it-py 解析出 (headers, rows) 并返回！

    提示（API 回顾）：
    1. 创建解析器并开启表格支持：
       md = MarkdownIt("commonmark").enable("table")
       tokens = md.parse(markdown_table)
    2. 准备变量：
       headers: list[str] = []
       rows: list[list[str]] = []
       in_thead = False
       current_row: list[str] = []
    3. 遍历 for i, tok in enumerate(tokens):
       - tok.type == "thead_open"  -> in_thead = True
       - tok.type == "thead_close" -> in_thead = False
       - tok.type == "tr_open"     -> current_row = []
       - tok.type == "tr_close"    -> 如果 in_thead 则 headers = current_row，否则 rows.append(current_row)
       - tok.type in ("th_open", "td_open") -> 单元格文字在下一个 token tokens[i + 1].content.strip() 里，
         把它 append 进 current_row！
    4. 返回 (headers, rows)
    """
    # TODO: 删除下面这行，亲手调 markdown-it-py 提取表头和数据行
    raise NotImplementedError("请完成练习 2.2：extract_table_data")


# =====================================================================
# 下方是自动判题器（不用改，直接运行本文件即可验收！）
# =====================================================================
def _run_grader() -> None:
    print("开始批改 第 2 关（Step 2）...\n")

    # 批改 2.1
    sample_items = [
        ("P", "前言段落"),
        ("H1", "第一章 安装"),
        ("P", "安装说明"),
        ("H2", "1.1 环境准备"),
        ("P", "需要 Python 3.13"),
        ("H2", "1.2 下载代码"),
        ("H1", "第二章 排查"),
        ("P", "检查网络"),
    ]
    tree = fold_items_into_tree(sample_items, page_title="产品手册")
    assert tree.node_type == NodeType.PAGE and tree.title == "产品手册"
    assert len(tree.children) == 3, f"根节点下应该有 3 个节点（前言 + 2个H1），实际有 {len(tree.children)}"
    h1_first = tree.children[1]
    h1_second = tree.children[2]
    assert h1_first.title == "第一章 安装" and len(h1_first.children) == 3  # 说明 + 1.1 + 1.2
    assert h1_first.children[1].title == "1.1 环境准备" and len(h1_first.children[1].children) == 1
    assert h1_first.children[2].title == "1.2 下载代码" and len(h1_first.children[2].children) == 0
    assert h1_second.title == "第二章 排查" and len(h1_second.children) == 1
    print("  ✅ 练习 2.1 通过！你亲手折叠出的树形结构如下：\n")
    print(format_tree(tree))
    print()

    # 批改 2.2
    sample_md_table = """\
| 型号 | 功率 | 防护等级 |
| --- | --- | --- |
| A100 | 10 W | IP54 |
| A200 | 20 W | IP65 |
"""
    headers, rows = extract_table_data(sample_md_table)
    assert headers == ["型号", "功率", "防护等级"], f"表头不对: {headers}"
    assert rows == [["A100", "10 W", "IP54"], ["A200", "20 W", "IP65"]], f"数据行不对: {rows}"
    print(f"  ✅ 练习 2.2 通过！抽出 headers={headers}, rows={rows}")

    print("\n🎉 恭喜通关第 2 关！可以前往 ex3_step3_tree_to_documents.py！")


if __name__ == "__main__":
    try:
        _run_grader()
    except NotImplementedError as e:
        print(f"⏳ 尚未完成 -> {e}")
