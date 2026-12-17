# `ui_components` — 公司 React 组件库抓取与原型图视觉识别模块

> **定位**：面向公司在线 Dumi React 组件库文档站（`React Mobile` 17 个 + `React MY` 8 个 = 25 个 H5 UI 组件），自动采集组件描述、Demo 源码、完整 Props API 表格及 2x 示例截图（含弹窗/弹层自动点击展开态），提供**原型图 → 区域拆解 → 候选召回 → 图对图视觉核验 → 严格 Props 校验与 TSX 代码生成**能力，并以松耦合方式无缝挂载到 `dev_kb` 的 **MCP Server / Web Chat 页面 / LangGraph Agent**。

---

## 1. 核心工作流

```text
[离线/按需同步]
在线组件文档站 (React Mobile + React MY)
  └─ Playwright 抓取文档 + 展开 Demo 源码 + 解析 API/Props 表
  └─ 手机视口 (390x844 @2x) 截静态块图 + 自动点击浮层触发按钮截展开态图
  └─ VLM 生成视觉外观特征与同义词（SHA-256 缓存，二次同步 0 费用）
  └─ 落盘 data/dev_kb_data/ui_components/ + 同步写入 dev_kb (kb_id="ui_components")

[在线原型图识别（3 步漏斗）]
原型图片 (本地路径 / Base64 / Web 上传粘贴)
  └─ Step 1: VLM 扫描整页拆解 UI 区域与 bbox_1000，OpenCV 裁出高清局部小图
  └─ Step 2: 融合 VLM 目录路由 + dev_kb 混合检索 + 本地同义词打分，召回 Top-3 候选
  └─ Step 3: 并发执行图对图核验（红框整页图 + 裁剪图 vs 候选文档示例图）
             + 严格校验推荐 Props 必须来自真实文档表，自动过滤幻觉 Prop
  └─ 输出结构化 JSON + Markdown 报告 + 可复制 TSX 代码 + 图对图对照卡片
```

---

## 2. 在 Antigravity / Cursor / Claude Code 中通过 MCP 使用

推荐直接启动 `dev_kb` 统一 MCP 服务（已自动挂载 `ui_components` 全部 5 个工具）：

```bash
uv run python -m langgraph_py.dev_kb.mcp_server --transport streamable-http --port 8765
```

在 IDE 的 MCP 配置中加入：

```json
{
  "mcpServers": {
    "dev-kb": {
      "url": "http://127.0.0.1:8765/mcp"
    }
  }
}
```

*(也可单独运行 `uv run python -m langgraph_py.ui_components.mcp_server --transport streamable-http --port 8768`，只暴露 5 个组件识别工具。)*

### 已暴露的 5 个 MCP 工具

| 工具名 | 作用 | 常用参数 |
| :--- | :--- | :--- |
| `list_ui_components` | 列出已抓取的全部 React Mobile / React MY 组件概览 | `section=""`（可选 `react-components` / `react-my`） |
| `get_ui_component_detail` | 查看单个组件完整 Props 表、视觉特征、Demo 源码与截图清单 | `component_id="react-components/button"` 或 `"NavBar"` |
| `search_ui_components` | 按外观描述、业务场景或 Prop 名检索组件 | `query="底部操作面板 取消按钮"` |
| `match_prototype_image` | **核心**：输入原型图本地路径或 Base64，输出逐区域复用判定、核验 Props 与 TSX 代码 | `image_path="/path/to/proto.png"`, `user_hint="重点看按钮和弹窗"` |
| `sync_ui_components` | 按需从在线文档站重新抓取刷新截图与文档，并同步写入 `dev_kb` | `sections="react-components,react-my"` |

---

## 3. 在 `dev_kb` 局域网 Web 页面使用

启动 `dev_kb` Web 应用：

```bash
uv run python -m langgraph_py.dev_kb.web_app --port 8080
```

打开 `http://127.0.0.1:8080` 后：
- **上传 / 粘贴原型图识别**：点击输入框左侧 `🖼️ 原型图`，或直接 **`Ctrl+V / Cmd+V` 粘贴截图**、拖拽图片进输入框，按 Enter 即可得到含「原型裁剪图 vs 组件示例图」视觉对照、核验 Props 表和可复制 TSX 代码的完整报告；
- **浏览公司组件库**：点击左下角 `🧩 组件库 (25)` 打开可视化画廊，可按板块/关键词检索、预览所有示例截图与 Props 表；点击 `↻ 抓取` 可在线刷新文档站。

---

## 4. 命令行 CLI 速查

```bash
# 全量抓取 React Mobile (17) + React MY (8) 组件、截图与视觉描述
uv run python -m langgraph_py.ui_components.mcp_server --sync

# 直接在命令行识别一张原型截图并打印 Markdown 报告
uv run python -m langgraph_py.ui_components.mcp_server --match /path/to/prototype.png --hint "重点看导航栏和按钮"
```
