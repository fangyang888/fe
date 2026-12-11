# `dev_kb` — 公司研发 & 个人编程知识库使用与架构文档

> **定位**：基于 `doc_chunking` 底座构建的轻量级研发提效知识库。  
> **核心价值**：把飞书公司文档（协议/接口/规范）和个人编程学习笔记统一索引到本机 `data/dev_kb_data/`，通过 **本机手动启停的局域网 MCP 服务** 共享给同事在 IDE 里查文档——**`doc_chunking` 源码、飞书密钥、模型 API Key 全部留在你本机，0 泄露。**

---

## 1. 整体架构与关联关系

```mermaid
flowchart TD
    subgraph CLIENTS["使用端（本机 & 同局域网同事）"]
        C1["同事 IDE (Cursor / Antigravity / Claude Code)<br/>仅配 1 行 URL，0 代码 / 0 密钥"]
        C2["你本机 IDE / Notebook (协议.ipynb) / 终端 CLI"]
    end

    subgraph DEVKB["src/langgraph_py/dev_kb/（轻量业务门面，与 k12_tutor 零耦合）"]
        M["mcp_server.py<br/>Streamable HTTP / stdio 服务端<br/>进程内单例 + 线程锁"]
        S["service.py (DevKnowledgeBase)<br/>统一门面：飞书同步 / 本地导入 / 多库联查 / 问答"]
        R["registry.py<br/>多数据源注册表 (feishu / local / 预留 oss)"]
    end

    subgraph ENGINE["src/langgraph_py/doc_chunking/（共享通用引擎，纯底座）"]
        E1["KnowledgeBaseManager + FeishuWikiSyncer"]
        E2["结构化切片 + 4 层级联缓存"]
        E3["Milvus 向量 + BM25 + RRF + 父子展开"]
    end

    subgraph DATA["物理隔离数据目录（.gitignore 忽略，不入 Git）"]
        D1["data/dev_kb_data/sources.json（数据源配置）"]
        D2["data/dev_kb_data/kb_meta.db（台账/父子卡片/BM25/向量缓存）"]
        D3["data/dev_kb_data/kb_milvus.db（向量索引）"]
    end

    C1 -->|"HTTP /mcp"| M
    C2 --> M
    C2 -.->|"服务关闭时可直连"| S
    M --> S
    S --> R
    S -->|"单向 import 调用"| E1
    E1 --> E2 --> E3 --> DATA
```

### 1.1 与 `doc_chunking`、`k12_tutor` 的边界
- **单向依赖**：`dev_kb` 只在 [service.py](./service.py) 中 `import` 并委托调用 `doc_chunking`（`KnowledgeBaseManager`、`FeishuWikiSyncer`、`build_kb_agent`），未复制任何底层逻辑；升级 `doc_chunking` 后 `dev_kb` 自动受益。
- **物理隔离**：数据独立存放在项目根目录 `data/dev_kb_data/`，与 K12 产品的 `data/k12_kb_data/` 完全隔离，防止公司内部文档串库或误上云。
- **同池多库**：在 `data/dev_kb_data/` 内通过不同 `kb_id` 划分“公司飞书库（`company_feishu`）”与“个人学习笔记库（如 `study_frontend_js`）”，共享 `embedding_cache` 且支持跨库联查（`kb_ids=[...]`）。

---

## 2. 目录结构说明

```text
src/langgraph_py/dev_kb/
├── __init__.py          # 对外统一导出 DevKnowledgeBase / create_dev_kb_mcp_server 等
├── registry.py          # 多数据源配置模型（feishu / local / 预留 oss），自动锚定根目录 data/dev_kb_data
├── service.py           # 核心门面类 DevKnowledgeBase + 命令行 CLI
├── mcp_server.py        # MCP 服务端（支持局域网 streamable-http / sse / 本机 stdio）
├── agent_graph.py       # LangGraph Studio 专用图 dev_kb_agent（已注册到 langgraph.json）
├── web_app.py           # 局域网免登录演示 Chat 网页后端（Starlette + SSE 流式输出）
├── web_ui.html          # 单页 Chat 前端（内网零 CDN 依赖，含表格/代码高亮与原文卡片抽屉）
├── README.md            # 本文档
└── tests/
    ├── test_dev_kb.py   # 离线自动化单测（覆盖飞书同步、多库联查、并发锁、MCP、OSS 预留）
    └── 协议.ipynb       # Notebook 交互页（已拆分为“按需同步”和“日常秒查”两个 Cell）
```

---

## 3. 方式一：本机手动启动 MCP 服务，发给同事用（最常用）

### 第 1 步：在你的 Mac 终端手动启动

在项目根目录 `/Users/yang/fe/fe/langgraph-py` 执行：

```bash
uv run python -m langgraph_py.dev_kb.mcp_server --transport streamable-http
```

- 默认监听 `0.0.0.0:8765`，启动后终端会自动打印你的**局域网 IP**、**Mac `.local` 域名**和可直接发给同事复制的配置 JSON；
- 服务内置 **单实例 + 线程锁**，多人同时查不会触发 Milvus Lite 文件锁冲突，复用热连接后查询响应仅约 **200ms**；
- 想关闭服务时，直接在终端按 `Ctrl + C` 即可。

*(可选：如果白天长时间共享、不想 Mac 自动息屏休眠导致同事断连，可以在命令前加 `caffeinate -s`；平时不加也完全正常。)*

### 第 2 步：把配置 JSON 发给同局域网同事

让同事把以下内容粘进 **Cursor / Antigravity / Claude Code** 的 MCP 配置即可（同事端无需安装 Python，看不到任何源码和密钥）：

```json
{
  "mcpServers": {
    "dev-kb": {
      "url": "http://<启动日志打印的局域网IP>:8765/mcp"
    }
  }
}
```

- 如果内网路由器偶尔会变 IP，也可改用你的 Mac 局域网域名：`http://fangdeMacBook-Pro.local:8765/mcp`；
- **你自己本机写代码时**，推荐同样连 `http://127.0.0.1:8765/mcp`（避免与正在运行的服务抢占 `kb_milvus.db` 文件锁）。

### 第 3 步：MCP 暴露的 5 个工具

| 工具名 | 作用 | 常用参数 / 示例 |
| :--- | :--- | :--- |
| `list_dev_kbs` | 查看已配置的逻辑分库、文档数与切片统计 | 无参数 |
| `list_dev_files` | 列出已同步的全部文档清单 | `kb_id=""`（留空查全部） |
| `search_dev_kb` | 向量 + BM25 混合检索 + 父子上下文展开 | `query="获取宝宝月龄"`, `kb_ids="company_feishu"`, `search_mode="hybrid"`（或 `"bm25"` 精确搜协议名） |
| `read_dev_doc` | 按 `doc_id` 点开阅读完整参数表 / 代码块 / 父章节 | `doc_id="f_xxx_doc_0012"` |
| `sync_dev_feishu` | 飞书更新文档后，在线触发一次增量同步（0 费用跳过未改文档） | `kb_id="company_feishu"`, `delete_removed=True` |

---

## 4. 方式二：Notebook / Python 脚本使用（适合单人调试或未开 HTTP 服务时）

直接打开 [tests/协议.ipynb](./tests/协议.ipynb)（注意：**同步和提问分开跑**）：

- **Cell 1（仅在飞书新增/修改文档后点一次）**：
  ```python
  from langgraph_py.dev_kb import DevKnowledgeBase

  with DevKnowledgeBase() as dev_kb:
      report = dev_kb.sync_feishu(delete_removed=True)
      print(report.summary())
  ```
- **Cell 2（日常高频提问，1~3 秒出带出处和代码示例的答案）**：
  ```python
  from langgraph_py.dev_kb import DevKnowledgeBase

  with DevKnowledgeBase() as dev_kb:
      qa = dev_kb.ask("获取宝宝月龄用哪个协议？需要传什么参数？")
      qa.show()
  ```

---

## 5. 方式三：终端命令行 CLI 速查

```bash
# 查看飞书自建应用可见的知识空间
uv run python -m langgraph_py.dev_kb.service --list-spaces

# 从飞书增量同步最新公司文档
uv run python -m langgraph_py.dev_kb.service --sync

# 查看本地已入库文档与切片统计
uv run python -m langgraph_py.dev_kb.service --list-files

# 命令行直接提问（输出 Markdown）
uv run python -m langgraph_py.dev_kb.service --ask "获取宝宝月龄用哪个协议？需要传什么参数？"

# 仅执行混合检索查看召回原文与展开轨迹
uv run python -m langgraph_py.dev_kb.service --search "getBabyMonth"
```

---

## 5.5 方式四：在 LangGraph Studio 中可视化调试（`dev_kb_agent`）

已在项目根目录 [langgraph.json](../../../langgraph.json) 中注册为 **`dev_kb_agent`**。在 `/Users/yang/fe/fe/langgraph-py` 执行：

```bash
uv run langgraph dev
```

打开 Studio 页面后，左上角图下拉框选择 **`dev_kb_agent`** 即可直接对话并实时看到 `call_model` → `tools`（`list_dev_kbs` / `search_dev_kb` / `read_dev_doc` / `sync_dev_feishu`）的每一步调用与展开过程。

> **双开无冲突**：`agent_graph.py` 内置了进程内线程锁 + 运行中 8765 HTTP MCP 透明转发——即使你同时在另一个终端开着 `mcp_server` 给同事用，LangGraph Studio 也能正常检索、不会触发 Milvus Lite 文件锁报错！

---

## 5.6 方式五：局域网免登录演示 Chat 网页（分享给同事直接打开浏览器用）

无需登录 LangSmith，也不受浏览器 HTTPS 混合内容拦截，在项目根目录执行：

```bash
uv run python -m langgraph_py.dev_kb.web_app --port 8080
```

启动后把终端打印的局域网地址（如 `http://192.168.255.10:8080`）发给同事即可：
- 支持切换 **⚡ 极速问答（流式 RAG）** 和 **🧠 深度 Agent（多跳深读）**；
- 点击回答底部的**出处标签**直接滑出完整原文卡片抽屉（协议参数表 / 代码示例）；
- 侧边栏支持一键增量同步飞书最新文档。

---

## 6. 扩展配置指南（个人学习笔记 / 多飞书空间 / 阿里云 OSS 预留）

### 6.1 加入自己的本地编程学习笔记（支持跨库联查）

```python
from langgraph_py.dev_kb import DevKnowledgeBase

with DevKnowledgeBase() as dev_kb:
    # 导入到独立 kb_id，与公司库同池但逻辑隔离
    dev_kb.sync_local(kb_id="study_frontend_js", folder_path="/你的本地笔记目录")

    # 单库精准查
    dev_kb.search("Promise 微任务队列", kb_id="study_frontend_js")

    # 多库联查：同时结合公司协议 + 前端笔记
    qa = dev_kb.ask(
        "如何把公司 callNative 协议封装成 Promise？",
        kb_ids=["company_feishu", "study_frontend_js"],
    )
    qa.show()
```

### 6.2 多数据源注册表与阿里云 OSS 预留（`data/dev_kb_data/sources.json`）

可在 `data/dev_kb_data/sources.json` 中统一声明多路来源（已预留 `oss` 类型与 `oss://bucket/prefix` URI 契约）：

```json
{
  "storage_dir": "/Users/yang/fe/fe/langgraph-py/data/dev_kb_data",
  "parser_provider": "docling",
  "enable_ocr": false,
  "sources": [
    {
      "kb_id": "company_feishu",
      "source_type": "feishu",
      "space_name": "AI_REG",
      "description": "公司飞书研发协议库",
      "delete_removed": true
    },
    {
      "kb_id": "study_frontend_js",
      "source_type": "local",
      "local_path": "/你的前端笔记路径",
      "description": "个人前端学习笔记"
    },
    {
      "kb_id": "company_oss_docs",
      "source_type": "oss",
      "oss_bucket": "fy-ag",
      "oss_prefix": "company/docs/",
      "enabled": false,
      "description": "预留：阿里云 OSS 归档文档"
    }
  ]
}
```

---

## 7. 常见问题排查（FAQ）

1. **为什么启动了 HTTP 服务后，不要同时在 Notebook 里直接 `DevKnowledgeBase()`？**
   - Milvus Lite 是单进程本地文件锁；HTTP 服务运行期间已独占打开 `kb_milvus.db`。此时你自己也直接通过 IDE 连 `http://127.0.0.1:8765/mcp` 即可，不会冲突。如需跑 Notebook，先 `Ctrl + C` 停掉 HTTP 服务。
2. **飞书更新了文档怎么让同事立刻查到最新版？**
   - 无需停服！直接让你（或同事）在 IDE 对话里调用一次 `sync_dev_feishu` 工具即可在线增量更新；未改动的文档与切片全部命中本地缓存（0 费用秒跳过）。
3. **同事连不上 `http://<你的IP>:8765/mcp` 怎么办？**
   - ① 确认同事与你在同一个公司局域网/Wi-Fi；
   - ② 首次启动时若 macOS 弹窗询问“是否允许 Python 接受传入网络连接”，请点击**允许**（或在“系统设置 → 网络 → 防火墙”中放行）；
   - ③ 确认你的 Mac 没有休眠且终端服务仍在运行；
   - ④ 让同事在浏览器或终端测试 `curl -i http://<你的IP>:8765/mcp` 是否能通（有 HTTP 响应即代表网络已通）。
4. **以后如果要对外开放或加权限控制怎么升级？**
   - 只需在 [mcp_server.py](./mcp_server.py) 加上 Bearer Token 校验中间件与 `--readonly`（隐藏 `sync_dev_feishu`）开关即可，无需改动 `service.py` 和 `doc_chunking`。
