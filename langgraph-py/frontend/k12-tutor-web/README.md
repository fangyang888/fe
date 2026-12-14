# K12 智能学伴前端（`frontend/k12-tutor-web`）

基于 **Vite 6 + React 19 + TypeScript + Tailwind CSS v4 + shadcn/ui** 构建的 `k12_tutor` 独立前端工程，用于替代原 3,495 行的单文件 `web_ui.html`。

## 快速启动

> 要求：Node.js >= 20（如本机安装了 nvm，可先执行 `nvm use 22`），包管理器使用 `pnpm`（v10+，可通过 `corepack pnpm` 调用）。

### 1. 开发态前后端热更新联调（推荐开发时使用）

终端 1 —— 启动 Python 后端（默认端口 `8090`）：
```bash
uv run python -m langgraph_py.k12_tutor.web_app --port 8090
# 如需启用真实大模型与云端语音：
# uv run python -m langgraph_py.k12_tutor.web_app --port 8090 --use-llm --use-tts
```

终端 2 —— 启动前端 Vite Dev Server（自动代理 `/api` 与 `/video/stage` 到 `127.0.0.1:8090`）：
```bash
cd frontend/k12-tutor-web
corepack pnpm install
corepack pnpm dev
```
访问 `http://127.0.0.1:5173`（或同局域网手机/平板直连 `http://<本机IP>:5173`）。

### 2. 生产构建 & 单端口局域网部署（推荐日常辅导孩子使用）

```bash
cd frontend/k12-tutor-web
corepack pnpm build
```
构建生成 `frontend/k12-tutor-web/dist/` 后，直接启动 Python 后端即可自动托管新版 React 页面（单端口 `8090`）：
```bash
uv run python -m langgraph_py.k12_tutor.web_app --port 8090
```
如需临时切回旧版 `web_ui.html`，加上 `--legacy-ui` 即可。

## 常用脚本

```bash
corepack pnpm typecheck   # TypeScript 全量类型检查
corepack pnpm test        # Vitest 单元测试
corepack pnpm build       # 类型检查 + 生产构建（输出到 dist/）
```
