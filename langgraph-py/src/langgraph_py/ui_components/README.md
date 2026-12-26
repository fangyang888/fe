# `ui_components` — 公司 UI 组件库视觉识别模块（H5 React 与 鸿蒙原生完全隔离）

> **核心原则**：**H5（React）与鸿蒙原生（HarmonyOS Next / ArkUI）是两套完全独立的技术栈**，在物理目录、知识库分库、MCP 工具、Web 画廊接口及原型图分析管线上均**严格隔离**，并在原型识别 Step 1 自动判别页面形态（`h5_web` / `harmony_native` / `mobile_generic`），发现跨端误选时主动预警。

---

## 1. H5 与 鸿蒙 双轨隔离架构

| 维度 | 🌐 H5 页面（React） | 📱 鸿蒙原生页面（HarmonyOS Next / ArkUI） |
| :--- | :--- | :--- |
| **物理数据目录** | `data/dev_kb_data/ui_components/` | `data/dev_kb_data/harmony_ui_components/` |
| **知识库 `kb_id`** | `ui_components` | `harmony_ui_components` |
| **组件来源** | Dumi 文档站（React Mobile 17 + React MY 8 = 25） | `HarmonyMeetYou` 真机截图 + ArkTS 静态解析（UIKit 18 + SDK 1 = 19） |
| **独立 MCP 端口** | `8768` (`langgraph_py.ui_components.mcp_server`) | `8769` (`langgraph_py.ui_components.harmony_mcp_server`) |
| **MCP / Agent 工具** | `list_ui_components` / `get_ui_component_detail` / `search_ui_components` / `match_prototype_image` / `sync_ui_components` | `list_harmony_ui_components` / `get_harmony_ui_component_detail` / `search_harmony_ui_components` / `match_harmony_prototype_image` / `sync_harmony_ui_components` |
| **Web 接口前缀** | `/api/ui-components/*` | `/api/harmony-ui/*` |
| **生成代码语言** | React TSX（`@meetyou/react-components` / `@meetyou/react-my`） | ArkTS（`'uikit'` / `'sdk'`） |

---

## 2. 核心工作流（双轨独立）

```text
[H5 离线同步]
在线组件文档站 (React Mobile + React MY)
  └─ Playwright 抓取文档 + 展开 Demo 源码 + 解析 API/Props 表 + 2x 截图
  └─ 落盘 data/dev_kb_data/ui_components/ + 写入 dev_kb (kb_id="ui_components")

[鸿蒙离线同步]
HarmonyMeetYou 真机示例画廊 + common/uikit & common/sdk .ets 源码
  └─ harmony_capture.py 通过 hdc 驱动真机自动遍历并裁剪 77 张静态/弹层真机参考图
  └─ harmony_parser.py 静态解析 @Component/@CustomDialog Props、枚举/联合类型与 Demo
  └─ harmony_sync.py 生成 VLM 视觉特征（SHA-256 缓存）并落盘 data/dev_kb_data/harmony_ui_components/
  └─ 写入 dev_kb (kb_id="harmony_ui_components")

[原型图 3 步漏斗识别（H5 与 鸿蒙分别独立运行）]
  └─ Step 1: 判别页面形态 (h5_web / harmony_native / mobile_generic) + 跨端误选提醒
             + VLM 拆解 UI 区域与 bbox_1000，OpenCV 裁出局部高清图
  └─ Step 2: 仅在目标端独立组件目录 + 对应 dev_kb 分库中混合召回 Top-3 候选
  └─ Step 3: 并发执行图对图核验 + 严格校验 Props 必须来自真实文档/源码，过滤幻觉 Prop
  └─ 输出对应端别报告（H5 输出 TSX / 鸿蒙输出 ArkTS）
```

---

## 3. 在 Antigravity / Cursor / Claude Code 中通过 MCP 使用

### 方式 A：统一接入 `dev_kb` MCP（自动暴露 H5 5 工具 + 鸿蒙 5 工具，共 10 个独立工具）

```bash
uv run python -m langgraph_py.dev_kb.mcp_server --transport streamable-http --port 8765
```

### 方式 B：按端别单独启动独立 MCP

```bash
# 仅 H5 React 组件识别 MCP（端口 8768）
uv run python -m langgraph_py.ui_components.mcp_server --transport streamable-http --port 8768

# 仅鸿蒙原生组件识别 MCP（端口 8769）
uv run python -m langgraph_py.ui_components.harmony_mcp_server --transport streamable-http --port 8769
```

---

## 4. 在 `dev_kb` 局域网 Web 页面使用

启动 `dev_kb` Web 应用：

```bash
uv run python -m langgraph_py.dev_kb.web_app --port 8080
```

打开 `http://127.0.0.1:8080` 后：
- **侧边栏双独立入口**：
  - `🌐 H5 组件库 (25)` + `↻ 抓取`（对应 `/api/ui-components/*`）
  - `📱 鸿蒙组件库 (19)` + `↻ 刷新`（对应 `/api/harmony-ui/*`）
- **上传 / 粘贴原型图双通道切换**：粘贴或上传原型图后，在预览栏直接点击切换 **`🌐 H5 页面 (React)`** 或 **`📱 鸿蒙原生 (ArkUI)`**，分别请求对应独立分析通道，报告顶部会明确展示**页面形态判别**与跨端提醒。

---

## 5. 命令行 CLI 速查

```bash
# ── H5 React ──
uv run python -m langgraph_py.ui_components.mcp_server --sync
uv run python -m langgraph_py.ui_components.mcp_server --match /path/to/h5_proto.png --hint "重点看按钮和弹窗"

# ── 鸿蒙原生 (HarmonyOS Next) ──
# 1) 驱动已连接鸿蒙真机重截组件画廊参考图
uv run python -m langgraph_py.ui_components.harmony_capture
# 2) 解析 ArkTS 源码 Props/Demo + 生成 VLM 视觉描述 + 写入独立目录与 harmony_ui_components 分库
uv run python -m langgraph_py.ui_components.harmony_sync --index-dev-kb
# 3) 命令行识别鸿蒙原生原型图并打印 ArkTS 报告
uv run python -m langgraph_py.ui_components.harmony_mcp_server --match /path/to/harmony_proto.png --hint "重点看标题栏、弹窗和按钮"
```
