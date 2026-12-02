# Step 1 ~ Step 4 手写代码闯关练习本

> **学习原则**：看 10 遍代码不如亲手敲 1 遍数据转换！  
> 每一关只聚焦 **1~2 个最核心的转换逻辑**（每题只需写 **10~25 行代码**），自带自动判题测试。

---

## 闯关顺序（推荐从第 1 关一路敲到第 4 关）

| 关卡 | 练习文件 | 练什么核心肌肉记忆？ | 自动判题运行命令 |
| :--- | :--- | :--- | :--- |
| **第 1 关 (Step 1)** | [ex1_step1_models_and_tokens.py](./ex1_step1_models_and_tokens.py) | 手建 `TreeNode`/`Chunk`、`index_text` 与 `content` 分离、`TokenCounter` 截尾、Pydantic 校验拦截 | `uv run python src/langgraph_py/doc_chunking/exercises/ex1_step1_models_and_tokens.py` |
| **第 2 关 (Step 2)** | [ex2_step2_markdown_to_tree.py](./ex2_step2_markdown_to_tree.py) | ① 亲手用 **标题栈 `heading_stack`** 把一维标题折叠成嵌套树<br>② 亲手调 `markdown-it-py` 提取表格 `headers` + `rows` | `uv run python src/langgraph_py/doc_chunking/exercises/ex2_step2_markdown_to_tree.py` |
| **第 3 关 (Step 3)** | [ex3_step3_tree_to_documents.py](./ex3_step3_tree_to_documents.py) | 亲手把设计文档 **第 4.2 节的迷你树** 拆平为 `list[StructuredDocument]`（含 `parent_id`、`{{REF:...}}`、`breadcrumbs`、`surrounding_context`、空壳过滤） | `uv run python src/langgraph_py/doc_chunking/exercises/ex3_step3_tree_to_documents.py` |
| **第 4 关 (Step 4)** | [ex4_step4_doc_to_chunks.py](./ex4_step4_doc_to_chunks.py) | ① 亲手用正则抽 `referenced_doc_ids` + 拼 `[路径]/[类型]`<br>② 亲手把 **例子 A 的 4 个段落** 打包成带 Overlap 的 2 个块<br>③ 图片 `Document` → `Chunk` | `uv run python src/langgraph_py/doc_chunking/exercises/ex4_step4_doc_to_chunks.py` |

---

## 怎么高效刷这 4 关？

1. 打开 `ex1_step1_models_and_tokens.py`，只看带 `# TODO` 的函数，按注释提示亲手填完；
2. 在终端跑一遍对应的 `uv run python ...` 命令看自动判题结果；
3. 如果某一步卡住超过 5~10 分钟，**不要硬扛**：
   - 可以先回头翻对应的复习文档（如 `docs/step3_structurer.md`）；
   - 或者直接告诉我 **“帮我看看我写的 ex2 哪儿不对”**，我直接带你改并给你点评！
