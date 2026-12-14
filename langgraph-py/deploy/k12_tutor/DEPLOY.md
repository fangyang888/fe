# `k12_tutor` 公网上线部署指南（2核4G 轻量服务器 · 5 分钟跑通 HTTPS）

## 1. 服务器选型速查
* **方案 A（推荐面向国内用户，低延迟、免折腾代理）**：阿里云 / 腾讯云 **中国大陆 2核4G 轻量应用服务器**
  * 配置 `.env.prod`：`K12_DEPLOY_REGION=cn` + `DASHSCOPE_API_KEY=...`（自动切阿里云百炼 Qwen + 语音主力，跳过直连不通的 Google Gemini，杜绝 45s 超时）。
  * 域名需完成 ICP 备案。
* **方案 B（免备案当天上线，或想白嫖 Gemini 免费层）**：香港 / 新加坡 **2核4G 轻量服务器**
  * 配置 `.env.prod`：`K12_DEPLOY_REGION=global` + `GEMINI_API_KEY=...` + `DASHSCOPE_API_KEY=...`（Gemini 触发 429 自动进入 60s 冷却熔断，无缝切百炼兜底）。

## 2. 域名解析（手机录音 & 拍照强依赖 HTTPS）
在域名服务商添加一条 `A` 记录：`tutor.yourdomain.com -> 你的服务器公网 IP`，并放行服务器防火墙 **80 / 443** 端口。

## 3. 同步代码与 44MB 教材索引库
只需上传代码、`data/k12_kb_data/`（44MB）与可选 `data/k12_audio/`（51MB）；**公网部署无需上传 520MB 的 `data/china_textbook/` 原版 PDF**。

```bash
# 本地同步教材索引库到服务器
rsync -avz data/k12_kb_data/ root@<你的服务器IP>:/opt/k12_tutor/data/k12_kb_data/
```

## 4. 一键配置并启动

```bash
cd /opt/k12_tutor/deploy/k12_tutor
cp .env.prod.example .env.prod
# 生成 64 位强随机密钥并填入 K12_AUTH_SECRET
openssl rand -hex 32
vim .env.prod

# 国内服务器构建可加速 pip：PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple/ docker compose up -d --build
docker compose up -d --build
```

## 5. 可选：对接已有 `fe/server` 统一账号体系
如果你已经部署了 `fe/server`（NestJS），只需在 `.env.prod` 中追加两行，即可让 `k12_tutor` 的 `/login` 与 `/register` 页面直接复用 `fe/server` 的用户表和 HS256 JWT（免跨域、与主站/小程序账号打通）：

```env
K12_AUTH_ENABLED=true
K12_EXTERNAL_AUTH_URL=http://127.0.0.1:3000
K12_EXTERNAL_JWT_SECRET=<与 fe/server 的 JWT_SECRET 完全一致>
```

> 留空 `K12_EXTERNAL_AUTH_URL` 时，`k12_tutor` 自动回退为内置 SQLite 独立账号模式，零外部依赖。

## 6. 上线自检清单
1. 访问 `https://tutor.yourdomain.com/api/health` 返回 `{"status": "ok", ...}`；
2. 浏览器打开 `https://tutor.yourdomain.com`，确认自动跳转至独立登录/注册页 `/login`（未登录直访 `/api/info` 返回 `401`）；
3. 手机浏览器登录后测试：**英语口语麦克风录音** + **拍照批改上传**（验证 HTTPS 生效）；
4. 访问 `/api/llm/stats` 查看大模型调用统计、429 冷却状态与当日额度余量；
5. 建议在服务器加一条每日定时备份 SQLite 学习档案：
   ```bash
   0 3 * * * docker exec k12-tutor-app python -c "import sqlite3; s=sqlite3.connect('/app/data/study/k12_study.db'); d=sqlite3.connect('/app/data/study/backup.db'); s.backup(d); d.close(); s.close()"
   ```
