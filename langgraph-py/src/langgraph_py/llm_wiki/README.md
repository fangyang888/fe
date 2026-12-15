# `llm_wiki` — 独立轻量 LLM Wiki 模块（按需沉淀 + 导航 + 巡检）

> **定位**：与 `dev_kb` / `doc_chunking` / `gitlab_code` **完全解耦**的轻量 Markdown 维基百科引擎，后续可直接整包迁出为独立仓库或独立 MCP 服务。  
> **落地原则**：**按需沉淀，不盲目全量烧 Token**——把高价值排障结论、跨文档业务专题沉淀为人类可读的 Markdown 文件，自动维护 `index.md` 总目录与 `log.md` 变更日志，支持定期 Lint 体检。

---

## 1. 目录结构

```text
src/langgraph_py/llm_wiki/
├── __init__.py       # 统一对外导出
├── store.py          # WikiStore（index.md / log.md / troubleshooting/ / topics/ 读写与双链解析）
├── compiler.py       # 三闭环引擎：distill_qa_to_wiki / ingest_markdown_to_wiki / lint_wiki + CLI
├── tools.py          # 4 个标准工具（LangChain @tool 工厂 + FastMCP 注册器）
├── mcp_server.py     # 可独立运行的 MCP Server（默认端口 8767 / stdio）
├── README.md         # 本文档
└── tests/
    └── test_llm_wiki.py  # 独立离线单测（0 网络、0 费用）
```

默认数据落盘目录：`data/llm_wiki_data/`（已入 `.gitignore`，可通过环境变量 `LLM_WIKI_DIR` 自定义）。

---

## 2. 常用命令

```bash
# 查看 Wiki 总导航目录
uv run python -m langgraph_py.llm_wiki.compiler --index

# 执行 0 费用结构体检（加 --fix 自动重建 index.md，加 --llm-audit 启用 LLM 冲突审计）
uv run python -m langgraph_py.llm_wiki.compiler --lint --fix

# 按需将单篇本地 Markdown 文档编译成 Wiki 专题页
uv run python -m langgraph_py.llm_wiki.compiler --ingest /path/to/note.md --category topics

# 独立启动 MCP Server（剥离后可单独使用）
uv run python -m langgraph_py.llm_wiki.mcp_server --transport streamable-http --port 8767
```

---

## 3. 暴露的 4 个标准工具

| 工具名 | 作用 |
| :--- | :--- |
| `wiki_read_index` | 读取 `index.md` 总导航目录，快速定位已有排障案例与业务专题 |
| `wiki_read_page` | 按相对路径、slug 或标题读取完整 Wiki 页面 |
| `wiki_save_note` | 将已验证的排障复盘或专题写入 Wiki，自动更新 `index.md` 与 `log.md` |
| `wiki_lint` | 执行结构体检（断链、孤儿页、重复标题、超期案例） |

---

## 4. 后续如何一键剥离

1. 直接将 `src/langgraph_py/llm_wiki/` 拷贝到新项目即可；包内仅使用相对导入，**不依赖 `langgraph_py` 内任何其他模块**。
2. 最小依赖仅需：`pydantic`、`python-dotenv`（按需加 `openai`、`langchain-core`、`mcp`）。
3. `dev_kb` 中采用 `try/except ImportError` 松耦合挂载，移除本目录后 `dev_kb` 自动隐藏 Wiki 按钮与工具，零报错。
