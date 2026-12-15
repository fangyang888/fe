# `gitlab_code` — 独立 GitLab 只读代码排障 & 飞书 Code 地图模块

> **定位**：与 `dev_kb` / `doc_chunking` / `k12_tutor` **完全解耦**的轻量独立模块，后续可直接整包剥离为独立仓库或独立 MCP 服务。  
> **安全边界**：本机 **0 业务代码落盘**；采用 **Fail-Closed 仓库白名单**（仅允许读取 `GITLAB_ALLOWED_PROJECTS` 中明确列出的仓库，其他任意仓库在发 HTTP 请求前即拦截）。

---

## 1. 目录结构

```text
src/langgraph_py/gitlab_code/
├── __init__.py       # 对外统一导出
├── client.py         # GitLabReadOnlyClient（REST API v4 只读 + 强白名单 + URL 解析）
├── repo_map.py       # 零克隆飞书 Code 地图生成器 + CLI
├── tools.py          # 5 个标准只读工具（LangChain @tool 工厂 + FastMCP 注册器）
├── mcp_server.py     # 可独立运行的 MCP Server（默认端口 8766 / stdio）
├── README.md         # 本文档
└── tests/
    └── test_gitlab_code.py  # 独立离线单测（0 网络、0 费用）
```

---

## 2. 环境变量配置（`.env`）

```dotenv
GITLAB_BASE_URL=https://gitlab.meiyou.com
GITLAB_TOKEN=你的_read_api_只读Token
GITLAB_ALLOWED_PROJECTS=h5/node-tools
```

> 如需放行多个仓库，用逗号分隔（如 `h5/node-tools,h5/other-repo`）；留空则默认拒绝全部仓库。

---

## 3. 常用命令

```bash
# 1) 零克隆一键生成适合上传飞书的 Code 地图（输出到 data/gitlab_code_data/repo_maps/）
uv run python -m langgraph_py.gitlab_code.repo_map --generate

# 仅静态提取（0 LLM 费用）
uv run python -m langgraph_py.gitlab_code.repo_map --generate --no-llm

# 2) 命令行实时搜代码 / 读行号 / 查提交
uv run python -m langgraph_py.gitlab_code.repo_map --search "getBabyMonth" --path-prefix "modules/baby-food"
uv run python -m langgraph_py.gitlab_code.repo_map --read "routes/baby-food.js" --start-line 1 --end-line 80
uv run python -m langgraph_py.gitlab_code.repo_map --commits --limit 5

# 3) 独立启动 MCP Server（剥离后可单独使用）
uv run python -m langgraph_py.gitlab_code.mcp_server --transport streamable-http --port 8766
```

---

## 4. 暴露的 5 个只读工具

| 工具名 | 作用 |
| :--- | :--- |
| `gitlab_search_code` | 在白名单仓库实时全文搜索关键字/报错文案（支持 `path_prefix` 与 `ref`） |
| `gitlab_read_file` | 按文件路径或浏览器带行号 blob 链接读取带行号源码片段 |
| `gitlab_list_tree` | 浏览仓库或子模块目录结构 |
| `gitlab_recent_commits` | 查看仓库或单文件最近提交历史 |
| `gitlab_commit_diff` | 查看具体 Commit 的精简 Diff（自动跳过锁文件） |

---

## 5. 后续如何一键剥离为独立项目

1. 直接将 `src/langgraph_py/gitlab_code/` 拷贝到新仓库即可；包内仅使用相对导入，**不依赖 `langgraph_py` 内任何其他模块**。
2. 最小依赖仅需：`httpx`、`pydantic`、`python-dotenv`（按需加 `langchain-core`、`mcp`、`openai`）。
3. `dev_kb` 中采用 `try/except ImportError` 松耦合挂载，移除本目录后 `dev_kb` 不受任何影响。
