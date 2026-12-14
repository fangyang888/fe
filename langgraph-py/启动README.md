# 项目启动速查手册（启动 README）

本仓库包含 6 个独立 Web 应用模块，**默认端口互不冲突**，可以在不同终端同时启动。

## 一、一键启动总览

先进入项目根目录：

```bash
cd /Users/yang/fe/fe/langgraph-py
```

| 模块 | 用途 | 默认端口 | 访问地址 | 推荐启动命令 |
| --- | --- | :---: | --- | --- |
| **`idiom_studio`** | 历史名人成语由来工坊（60秒全年龄国风电影/四字书法拆解/成语档案卡/Flow/抖音草稿） | `8098` | http://127.0.0.1:8098/ | `uv run python -m langgraph_py.idiom_studio.web_app --port 8098` |
| **`mystery_studio`** | 暗黑历史阳谋 & 细思极恐冷知识工坊（40秒强钩子/暗黑水墨Flow/悬疑说书配音/抖音草稿） | `8096` | http://127.0.0.1:8096/ | `uv run python -m langgraph_py.mystery_studio.web_app --port 8096` |
| **`comedy_studio`** | 双人脱口秀与社会讽刺工坊（热点/双人配音/Flow 动画/观众互动/抖音草稿） | `8094` | http://127.0.0.1:8094/ | `uv run python -m langgraph_py.comedy_studio.web_app --port 8094` |
| **`story_studio`** | 语文绘本与 3D 卡通故事动画工坊（多角色配音/Flow 动画/飞书同步/抖音草稿） | `8092` | http://127.0.0.1:8092/ | `uv run python -m langgraph_py.story_studio.web_app --port 8092 --use-tts` |
| **`k12_tutor`** | K12 中小学数学/英语智能学伴（AI 辅导 + 语音讲解 + 错题本） | `8090` | http://127.0.0.1:8090/ | `uv run python -m langgraph_py.k12_tutor.web_app --port 8090 --use-llm --use-tts` |
| **`dev_kb`** | 研发 / 飞书公司知识库（Web 问答 + MCP 服务 + 同步 CLI） | `8080` | http://127.0.0.1:8080/ | `uv run python -m langgraph_py.dev_kb.web_app --port 8080` |

> **环境提示**：项目根目录 `.env` 已配置好 Gemini / 百炼 Qwen / 飞书等环境变量；依赖由 `uv` 自动管理，直接运行 `uv run ...` 即可。

---

## 二、各模块详细启动方式

### 0A. `idiom_studio` — 历史名人成语由来短视频工坊（端口 `8098`）

```bash
uv run python -m langgraph_py.idiom_studio.web_app --port 8098
```

- **访问地址**：http://127.0.0.1:8098/
- **常用参数**：
  - `--host 127.0.0.1`（默认仅本机；改为 `0.0.0.0` 可局域网访问）
  - `--port 8098`（默认 `8098`）
  - `--assets-dir data/idiom_studio_assets`（独立素材与产物目录）
  - `--no-llm`（离线模式，仅使用内置高质量样板剧本）
- **核心产物目录**：
  - 抖音 4 件套发布包（MP4 / 国风海报封面 / 爆款文案+置顶评论 / 字幕 / QA）：`data/idiom_studio_assets/publish/`
  - 剧集脚本缓存：`data/idiom_studio_assets/episodes/`
  - 主讲人通用动作库与单集 Flow 镜头：`data/idiom_studio_assets/host_clips/`、`data/idiom_studio_assets/clips/`

---

### 0. `mystery_studio` — 暗黑历史阳谋 & 细思极恐冷知识工坊（端口 `8096`）

```bash
uv run python -m langgraph_py.mystery_studio.web_app --port 8096
```

- **访问地址**：http://127.0.0.1:8096/
- **常用参数**：
  - `--host 127.0.0.1`（默认仅本机；改为 `0.0.0.0` 可局域网访问）
  - `--port 8096`（默认 `8096`）
  - `--assets-dir data/mystery_studio_assets`（独立素材与产物目录）
- **核心产物目录**：
  - 抖音 4 件套发布包（MP4 / 暗金海报封面 / 爆款文案+置顶评论 / 字幕 / QA）：`data/mystery_studio_assets/publish/`
  - 剧集脚本缓存：`data/mystery_studio_assets/episodes/`
  - 每集 Flow 暗黑电影镜头：`data/mystery_studio_assets/clips/`

---

### 1. `comedy_studio` — 双人脱口秀与社会讽刺工坊（端口 `8094`）

```bash
uv run python -m langgraph_py.comedy_studio.web_app --port 8094
```

- **访问地址**：http://127.0.0.1:8094/
- **常用参数**：
  - `--host 127.0.0.1`（默认仅本机；改为 `0.0.0.0` 可局域网访问）
  - `--port 8094`（默认 `8094`）
- **核心产物目录**：
  - 抖音 4 件套发布包（MP4 / 封面 / 文案 / 字幕 / QA）：`data/comedy_studio_assets/publish/`
  - 主持人定妆与 Flow 动作片段：`data/comedy_studio_assets/hosts/`、`data/comedy_studio_assets/motion_clips/`
  - 观众互动切镜片段：`data/comedy_studio_assets/audience_clips/`
  - 金牌段子训练库：`data/comedy_studio_assets/kb/golden_scripts.json`

---

### 2. `story_studio` — 语文绘本与 3D 卡通故事工坊（端口 `8092`）

**推荐启动（开启 AI 编剧 + 多角色配音 + 默认飞书同步）：**

```bash
uv run python -m langgraph_py.story_studio.web_app --port 8092 --use-tts
```

**常用变体：**

```bash
# 关闭飞书云盘自动同步
uv run python -m langgraph_py.story_studio.web_app --port 8092 --use-tts --no-feishu

# 纯离线本地模板模式（不调 LLM、不调云端配音）
uv run python -m langgraph_py.story_studio.web_app --port 8092 --no-llm --no-feishu
```

- **访问地址**：http://127.0.0.1:8092/
- **常用参数**：
  - `--host 0.0.0.0`（默认 `0.0.0.0`）
  - `--port 8092`（默认 `8092`）
  - `--use-tts`：开启多角色配音（优先 Gemini 免费配音，失败回退）
  - `--no-llm`：禁用在线 LLM 编剧，仅用本地故事模板
  - `--no-feishu`：关闭默认飞书云盘同步
  - `--assets-dir data/story_studio_assets`：自定义素材输出目录
- **核心产物目录**：
  - 成品与抖音发布包：`data/story_studio_assets/publish/`

---

### 3. `k12_tutor` — K12 中小学数学 / 英语智能学伴（端口 `8090`）

**推荐启动（完整 AI 大模型 + 免费语音讲解）：**

```bash
uv run python -m langgraph_py.k12_tutor.web_app --port 8090 --use-llm --use-tts
```

**零成本纯本地模式（无需网络/配音 API）：**

```bash
uv run python -m langgraph_py.k12_tutor.web_app --port 8090
```

- **访问地址**：http://127.0.0.1:8090/（默认绑定 `0.0.0.0`，同一 Wi-Fi 下平板/手机可通过本机局域网 IP 访问）
- **常用参数**：
  - `--host 0.0.0.0`（默认 `0.0.0.0`）
  - `--port 8090`（默认 `8090`）
  - `--use-llm`：启用 AI 辅导（优先 Gemini，自动回退 Qwen）
  - `--use-tts`：启用语音朗读与讲解（优先 Gemini 免费配音）
  - `--kb-dir data/k12_kb_data`：知识库目录
  - `--study-db data/k12_study.db`：学习记录与错题本数据库

---

### 4. `dev_kb` — 研发 / 飞书公司知识库（端口 `8080` / MCP `8765`）

**Web 问答界面（默认 `8080`）：**

```bash
uv run python -m langgraph_py.dev_kb.web_app --port 8080
```

- **访问地址**：http://127.0.0.1:8080/
- **常用参数**：
  - `--host 0.0.0.0`（默认 `0.0.0.0`）
  - `--port 8080`（默认 `8080`）
  - `--storage-dir data/dev_kb_data`（知识库索引存储目录）

**可选：启动 MCP Server（给 IDE / AI 客户端调用，端口 `8765`）：**

```bash
uv run python -m langgraph_py.dev_kb.mcp_server --transport streamable-http --host 0.0.0.0 --port 8765
```

**可选：命令行同步飞书文档 / 直接提问：**

```bash
# 从飞书同步并更新本地知识库索引
uv run python -m langgraph_py.dev_kb.service --sync

# 命令行直接向知识库提问
uv run python -m langgraph_py.dev_kb.service --ask "项目发版流程是什么？"
```

---

## 三、Chrome 直连 Google Flow & 抖音草稿（`8092` / `8094` / `8096` / `8098` 共用）

`story_studio`、`comedy_studio`、`mystery_studio` 和 `idiom_studio` 如果需要使用 **Google Flow 自动出片** 或 **一键填好抖音草稿**，启动服务后只需做一次连接：

1. 在你平时已登录的 **Google Chrome** 地址栏打开 `chrome://inspect/#remote-debugging`，勾选 **Allow remote debugging**。
2. 在同一个 Chrome 里打开并确认已登录以下两个页面：
   - Google Flow：https://flow.google.com/
   - 抖音创作者上传页：https://creator.douyin.com/creator-micro/content/upload
3. 在 `story_studio`（8092）或 `comedy_studio`（8094）页面右上角点击 **「🔗 连接我当前 Chrome」**，Chrome 弹出调试授权提示时点一次 **允许**。
4. 状态变为绿灯（`已直连 Chrome | Flow ✅ | 抖音 ✅`）后即可一键生成或一键上传抖音草稿（脚本只自动上传视频与填文案，**不会自动点发布**，最后由你核对后手动点发布）。

---

## 四、常用运维与排障命令

### 1. 停止服务
- 前台运行的终端直接按 **`Ctrl + C`**。
- 若需按模块强停：

```bash
pkill -f "langgraph_py.idiom_studio.web_app"
pkill -f "langgraph_py.mystery_studio.web_app"
pkill -f "langgraph_py.comedy_studio.web_app"
pkill -f "langgraph_py.story_studio.web_app"
pkill -f "langgraph_py.k12_tutor.web_app"
pkill -f "langgraph_py.dev_kb.web_app"
```

### 2. 查看端口是否被占用

```bash
lsof -i :8098 -i :8096 -i :8094 -i :8092 -i :8090 -i :8080
```

### 3. 后台常驻运行（关闭终端不退出）

```bash
nohup uv run python -m langgraph_py.idiom_studio.web_app --port 8098 > /tmp/idiom_studio.log 2>&1 &
nohup uv run python -m langgraph_py.mystery_studio.web_app --port 8096 > /tmp/mystery_studio.log 2>&1 &
nohup uv run python -m langgraph_py.comedy_studio.web_app --port 8094 > /tmp/comedy_studio.log 2>&1 &
nohup uv run python -m langgraph_py.story_studio.web_app --port 8092 --use-tts > /tmp/story_studio.log 2>&1 &
nohup uv run python -m langgraph_py.k12_tutor.web_app --port 8090 --use-llm --use-tts > /tmp/k12_tutor.log 2>&1 &
nohup uv run python -m langgraph_py.dev_kb.web_app --port 8080 > /tmp/dev_kb.log 2>&1 &
```

### 4. 运行单元测试验证环境

```bash
uv run python -m unittest tests.test_idiom_studio tests.test_mystery_studio langgraph_py.k12_tutor.tests.test_e6_gemini_tts_fallback langgraph_py.comedy_studio.tests.test_c1_comedy_writer_and_compliance
```
