"""第 1 关手写练习（对应 Step 1：数据模型、配置校验、TokenCounter）。

本关有 3 道小练习，每道只需要写 5~15 行代码。
写完后运行下面命令自动判题：
    uv run python src/langgraph_py/doc_chunking/exercises/ex1_step1_models_and_tokens.py
"""

from pydantic import ValidationError

from langgraph_py.doc_chunking import (
    Chunk,
    ChunkingConfig,
    NodeType,
    TokenCounter,
    TreeNode,
)


# =====================================================================
# 练习 1.1：亲手组装一棵 2 层迷你结构树 (TreeNode)
# =====================================================================
def build_mini_tree() -> TreeNode:
    """目标：手动构造下面这棵树并返回根节点（PAGE）：

    [PAGE] title="入门手册", node_id="n1", level=0
      └─ [HEADING] title="快速安装", node_id="n2", level=1
           ├─ [PARAGRAPH] text="请先安装 Python 3.13。", node_id="n3"
           └─ [CODE] text="uv sync", node_id="n4", raw_meta={"language": "bash"}

    提示：
    - 从叶子节点（n3、n4）往根节点（n2、n1）组装会最直观；
    - node_type 记得用枚举：NodeType.PAGE / NodeType.HEADING / NodeType.PARAGRAPH / NodeType.CODE。
    """
    # TODO: 删除下面这行，亲手构造并返回 page_node
    n3 = TreeNode(node_id="n3", node_type=NodeType.PARAGRAPH, title="请先安装 Python 3.13。")
    n4 = TreeNode(node_id="n4", node_type=NodeType.CODE, title="uv sync", raw_meta={"language": "bash"})
    n2 = TreeNode(node_id="n2", node_type=NodeType.HEADING, title="快速安装",level=1,children=[n3,n4])
    n1 = TreeNode(node_id="n1", node_type=NodeType.PAGE, title="入门手册",level=0,children=[n2])

    return n1;


# =====================================================================
# 练习 1.2：亲手使用 TokenCounter 截取尾部上下文
# =====================================================================
def extract_tail_context(text: str, max_tokens: int) -> tuple[int, str]:
    """目标：
    1. 用 TokenCounter("cl100k_base") 算出 text 原本一共有多少个 token（orig_count）；
    2. 调用 counter.take_tail(text, max_tokens=max_tokens) 截取尾部文本（tail_text）；
    3. 返回元组 (orig_count, tail_text)。
    """
    counter = TokenCounter("cl100k_base")
    origin_token = counter.count(text);
    tail_text = counter.take_tail(text, max_tokens=max_tokens)
    return (origin_token,tail_text)


# =====================================================================
# 练习 1.3：亲手构造一个 “index_text 与 content 分离” 的表格 Chunk
# =====================================================================
def build_table_chunk() -> Chunk:
    """目标：把下面这份原始表格信息，组装成一个 Chunk 对象返回：
    - chunk_id: "doc_0003_chunk_000"
    - doc_id: "doc_0003"
    - parent_doc_id: "doc_0002"
    - source_id: "产品手册.md"
    - node_type: NodeType.TABLE
    - chunk_index: 0
    - breadcrumbs: ["产品手册", "安装指南"]
    - content（干净展示文本）: "| 型号 | 功率 |\\n| --- | --- |\\n| A100 | 10 W |"
    - index_text（增强检索文本）:
        "[路径] 产品手册 / 安装指南\\n[类型] 表格\\n[上下文] 功率参数如下：\\n---\\n" + content
    - token_count: 用 TokenCounter().count(index_text) 算出来！
    """
    index_text="[路径] 产品手册 / 安装指南\\n[类型] 表格\\n[上下文] 功率参数如下：\\n---\\n | 型号 | 功率 |\\n| --- | --- |\\n| A100 | 10 W |"
    return Chunk(chunk_id="doc_0003_chunk_000",doc_id="doc_0003",parent_doc_id="doc_0002",source_id="产品手册.md",
                 node_type=NodeType.TABLE,chunk_index=0,breadcrumbs=["产品手册", "安装指南"],content="| 型号 | 功率 |\\n| --- | --- |\\n| A100 | 10 W |",index_text=index_text,token_count=TokenCounter().count(index_text))


# =====================================================================
# 练习 1.4：亲手触发并捕获 ChunkingConfig 的非法配置拦截
# =====================================================================
def trigger_config_error() -> bool:
    """目标：
    用 try ... except ValidationError 包裹一次非法 ChunkingConfig(...) 创建
    （例如 text_max_tokens=100, text_overlap_tokens=100）；
    如果成功捕获到了 ValidationError，返回 True；否则返回 False。
    """
    try:
        ChunkingConfig(text_max_tokens=100,text_overlap_tokens=100)
        return False
    except ValidationError:
        return True


# =====================================================================
# 下方是自动判题器（不用改，直接运行本文件即可验收！）
# =====================================================================
def _run_grader() -> None:
    print("开始批改 第 1 关（Step 1）...\n")

    # 批改 1.1
    tree = build_mini_tree()
    assert tree.node_type == NodeType.PAGE and tree.title == "入门手册" and tree.node_id == "n1"
    assert len(tree.children) == 1
    h1 = tree.children[0]
    assert h1.node_type == NodeType.HEADING and h1.title == "快速安装" and h1.level == 1
    assert len(h1.children) == 2
    assert h1.children[0].node_type == NodeType.PARAGRAPH and "Python 3.13" in h1.children[0].text
    assert h1.children[1].node_type == NodeType.CODE and h1.children[1].raw_meta.get("language") == "bash"
    print("  ✅ 练习 1.1 通过：TreeNode 嵌套树构造正确！")

    # 批改 1.2
    sample = "安装前请先确认供电环境、电源规格与防护等级要求。"
    orig_count, tail = extract_tail_context(sample, max_tokens=8)
    counter = TokenCounter("cl100k_base")
    assert orig_count == counter.count(sample)
    assert 0 < counter.count(tail) <= 8
    assert "\ufffd" not in tail
    print(f"  ✅ 练习 1.2 通过：原文 {orig_count} tokens，截尾结果 -> {tail!r}")

    # 批改 1.3
    chunk = build_table_chunk()
    assert chunk.chunk_id == "doc_0003_chunk_000"
    assert chunk.parent_doc_id == "doc_0002"
    assert chunk.node_type == NodeType.TABLE
    assert chunk.breadcrumbs == ["产品手册", "安装指南"]
    assert "[路径] 产品手册 / 安装指南" in chunk.index_text
    assert "[类型] 表格" in chunk.index_text
    assert "[上下文] 功率参数如下：" in chunk.index_text
    assert "[路径]" not in chunk.content
    assert chunk.token_count == counter.count(chunk.index_text)
    print(f"  ✅ 练习 1.3 通过：表格 Chunk 构造正确 (token_count={chunk.token_count})！")

    # 批改 1.4
    assert trigger_config_error() is True
    print("  ✅ 练习 1.4 通过：成功触发并捕获了 Pydantic ValidationError！")

    print("\n🎉 恭喜通关第 1 关！可以前往 ex2_step2_markdown_to_tree.py！")


if __name__ == "__main__":
    try:
        _run_grader()
    except NotImplementedError as e:
        print(f"⏳ 尚未完成 -> {e}")
