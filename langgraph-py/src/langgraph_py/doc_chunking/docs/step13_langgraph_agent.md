# Step 13 使用说明书：把知识库接入 LangGraph Agent（Agentic RAG）

> **对应代码**：
> - 3 个标准 `@tool` 工具：[agent_tools.py](../agent_tools.py)
> - 开箱即用 LangGraph 图：[agent_graph.py](../agent_graph.py)（已注册进根目录 `langgraph.json` 的 `doc_kb_agent`）
> - 端到端验收测试：[test_agent_graph.py](../tests/test_agent_graph.py)

---

## 1. 给 Agent 装上了哪 3 个武器？

| 工具名 | 干嘛用 | 为什么比普通 RAG 强？ |
| :--- | :--- | :--- |
| **`list_knowledge_files`** | 查看知识库里有哪些文档和 `kb_id` | Agent 不盲搜，先看目录再查 |
| **`search_knowledge_base`** | 向量 + 免费 BM25 混合检索 + 父子展开 | 复杂问题时，Agent 可以自己换关键词多搜几次！ |
| **`read_knowledge_document`** | 按 `doc_id` 点开读完整章节/表格/代码 | 看到 `{{REF:doc_id|...}}` 占位符时按需展开深读，省 Token 又精准！ |

---

## 2. 三种最常用接法（任选其一）

### 接法 A：在 Notebook 里 3 行直接跟知识库 Agent 对话
```python
from IPython.display import Markdown, display
from langgraph_py.doc_chunking import build_kb_agent

agent = build_kb_agent(storage_dir="./my_kb_data", default_kb_id="meiyou_uri")
res = agent.invoke({"messages": [("user", "获取宝宝月龄用哪个协议？需要传哪些参数？")]})
display(Markdown(res["messages"][-1].content))
```

### 接法 B：把这 3 个工具塞进你项目里【任何已有的 LangGraph Agent】
```python
from langgraph_py.doc_chunking import create_kb_tools

kb_tools = create_kb_tools(storage_dir="./my_kb_data", default_kb_id="meiyou_uri")
# 直接拼进你已有的 tools 列表：
all_tools = [*my_existing_tools, *kb_tools]
```

### 接法 C：用 `langgraph dev` 在可视化 Studio 网页里聊天调试！
已在项目根目录 `langgraph.json` 注册为 **`doc_kb_agent`**。  
在 `.env` 里配一下你的知识库目录（如 `KB_STORAGE_DIR=你的my_kb_data绝对路径`），运行 `langgraph dev` 就能在 Studio 图形界面里一边发消息一边实时观看 Agent 每一步调了哪个知识库工具！
