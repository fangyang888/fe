#!/usr/bin/env bash
set -euo pipefail

# ==============================================================================
# k12_tutor 一键增量发布到现有阿里云 ECS（k12.fzmall.xyz，PM2 + Nginx）
#
# 用法：
#   ECS_USER=root ECS_HOST=47.106.103.79 ./deploy/k12_tutor/ecs/deploy-ecs.sh
#
# 可选参数：
#   --skip-build     跳过本地前端 pnpm build（复用已有 frontend/k12-tutor-web/dist）
#   --with-kb        强制同步 44MB 教材索引库 data/k12_kb_data（首次部署会自动同步）
#   --install-nginx  安装/更新 /etc/nginx/conf.d/k12.conf 并 reload Nginx（需已就绪 SSL 证书）
#
# 可选环境变量：
#   ECS_PORT=22                SSH 端口
#   SSHPASS=...                若未配 SSH 公钥，可通过 sshpass 免交互登录
#   REMOTE_DIR=/home/deploy/k12_tutor
#   PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple/
# ==============================================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../../.." && pwd)"
REMOTE_DIR="${REMOTE_DIR:-/home/deploy/k12_tutor}"
ECS_HOST="${ECS_HOST:-47.106.103.79}"
ECS_USER="${ECS_USER:-root}"
ECS_PORT="${ECS_PORT:-22}"
PIP_INDEX_URL="${PIP_INDEX_URL:-https://mirrors.aliyun.com/pypi/simple/}"

SKIP_BUILD=0
FORCE_KB=0
INSTALL_NGINX=0

for arg in "$@"; do
  case "$arg" in
    --skip-build) SKIP_BUILD=1 ;;
    --with-kb) FORCE_KB=1 ;;
    --install-nginx) INSTALL_NGINX=1 ;;
    -h|--help)
      sed -n '4,21p' "$0"
      exit 0
      ;;
    *)
      echo "未知参数: $arg" >&2
      exit 1
      ;;
  esac
done

SSH_TARGET="${ECS_USER}@${ECS_HOST}"
SSH_OPTS=(
  -p "$ECS_PORT"
  -o StrictHostKeyChecking=accept-new
  -o ConnectTimeout=20
  -o ServerAliveInterval=15
  -o ServerAliveCountMax=4
)
if [[ -n "${SSHPASS:-}" ]]; then
  SSH_CMD=(sshpass -e ssh "${SSH_OPTS[@]}")
else
  SSH_CMD=(ssh "${SSH_OPTS[@]}")
fi

echo "==> [1/5] 准备前端生产构建包"
if [[ "$SKIP_BUILD" -eq 0 ]]; then
  if [[ -d "${HOME}/.nvm/versions/node/v20.19.5/bin" ]]; then
    export PATH="${HOME}/.nvm/versions/node/v20.19.5/bin:${PATH}"
  fi
  (
    cd "${REPO_ROOT}/frontend/k12-tutor-web"
    pnpm build
  )
else
  echo "    已跳过构建（--skip-build）"
fi

if [[ ! -f "${REPO_ROOT}/frontend/k12-tutor-web/dist/index.html" ]]; then
  echo "错误：未找到前端构建产物 frontend/k12-tutor-web/dist/index.html" >&2
  exit 1
fi

echo "==> [2/5] 探测 ECS 远端状态 (${SSH_TARGET}:${REMOTE_DIR})"
REMOTE_INFO=$("${SSH_CMD[@]}" "$SSH_TARGET" "
  mkdir -p '${REMOTE_DIR}' '${REMOTE_DIR}/data/k12_kb_data' '${REMOTE_DIR}/data/study' '${REMOTE_DIR}/data/k12_audio' '${REMOTE_DIR}/data/k12_labs' '${REMOTE_DIR}/backups'
  has_rsync=0
  command -v rsync >/dev/null 2>&1 && has_rsync=1
  has_kb=0
  [[ -s '${REMOTE_DIR}/data/k12_kb_data/kb_meta.db' ]] && has_kb=1
  printf '%s %s\n' \"\$has_rsync\" \"\$has_kb\"
")
read -r REMOTE_HAS_RSYNC REMOTE_HAS_KB <<< "$REMOTE_INFO"

SYNC_PATHS=(
  "src/langgraph_py/__init__.py"
  "src/langgraph_py/k12_tutor"
  "frontend/k12-tutor-web/dist"
  "deploy/k12_tutor/requirements-k12.txt"
  "deploy/k12_tutor/ecs"
)
if [[ "$FORCE_KB" -eq 1 || "$REMOTE_HAS_KB" -eq 0 ]]; then
  if [[ -d "${REPO_ROOT}/data/k12_kb_data" ]]; then
    SYNC_PATHS+=("data/k12_kb_data")
    echo "    本次同步包含 44MB 教材索引库 data/k12_kb_data"
  else
    echo "    警告：本地未找到 data/k12_kb_data，跳过教材索引库同步"
  fi
else
  echo "    ECS 已有教材索引库，本次仅增量同步代码与前端（如需重传请加 --with-kb）"
fi

echo "==> [3/5] 增量上传精简发布包（不含 520MB 教材原版 PDF）"
if [[ "$REMOTE_HAS_RSYNC" -eq 1 ]] && command -v rsync >/dev/null 2>&1; then
  RSYNC_SSH=$(printf '%q ' "${SSH_CMD[@]}")
  (
    cd "$REPO_ROOT"
    rsync -rltz --relative --checksum --delete \
      --exclude='__pycache__/' \
      --exclude='*.pyc' \
      --exclude='src/langgraph_py/k12_tutor/tests/' \
      --exclude='*.db-shm' \
      --exclude='*.db-wal' \
      -e "$RSYNC_SSH" \
      "${SYNC_PATHS[@]}" "${SSH_TARGET}:${REMOTE_DIR}/"
  )
else
  echo "    远端未安装 rsync，自动改用 tar over SSH 传输"
  (
    cd "$REPO_ROOT"
    tar -czf - \
      --exclude='__pycache__' \
      --exclude='*.pyc' \
      --exclude='src/langgraph_py/k12_tutor/tests' \
      --exclude='*.db-shm' \
      --exclude='*.db-wal' \
      "${SYNC_PATHS[@]}"
  ) | "${SSH_CMD[@]}" "$SSH_TARGET" "tar -xzf - -C '${REMOTE_DIR}'"
fi

echo "==> [4/5] 在 ECS 安装轻量 Python 依赖、初始化 .env.prod 并重启 PM2(k12-tutor)"
"${SSH_CMD[@]}" "$SSH_TARGET" "REMOTE_DIR='${REMOTE_DIR}' PIP_INDEX_URL='${PIP_INDEX_URL}' INSTALL_NGINX='${INSTALL_NGINX}' bash -s" <<'REMOTE_EOF'
set -euo pipefail
cd "$REMOTE_DIR"
chmod +x deploy/k12_tutor/ecs/start-k12.sh deploy/k12_tutor/ecs/backup-study-db.sh

# 1) 隔离 Python 虚拟环境（优先复用同机 fe 已带上去的 uv，其次 python3 -m venv）
UV_BIN=""
if [[ -x "/home/deploy/fe/python-agent/.deploy-bin/uv" ]]; then
  UV_BIN="/home/deploy/fe/python-agent/.deploy-bin/uv"
elif command -v uv >/dev/null 2>&1; then
  UV_BIN="$(command -v uv)"
fi

REQ_FILE="deploy/k12_tutor/requirements-k12.txt"
REQ_HASH_FILE=".venv/.requirements.sha256"
CUR_REQ_HASH="$(sha256sum "$REQ_FILE" | awk '{print $1}')"

if [[ ! -x ".venv/bin/python" ]]; then
  echo "    创建 .venv 虚拟环境..."
  if [[ -n "$UV_BIN" ]]; then
    "$UV_BIN" venv .venv
  else
    python3 -m venv .venv
  fi
fi

OLD_REQ_HASH="$(cat "$REQ_HASH_FILE" 2>/dev/null || true)"
if [[ "$CUR_REQ_HASH" != "$OLD_REQ_HASH" ]]; then
  echo "    安装精简依赖 requirements-k12.txt ..."
  if [[ -n "$UV_BIN" ]]; then
    "$UV_BIN" pip install --python .venv/bin/python -i "$PIP_INDEX_URL" -r "$REQ_FILE"
  else
    .venv/bin/pip install --no-cache-dir -i "$PIP_INDEX_URL" -r "$REQ_FILE"
  fi
  printf '%s\n' "$CUR_REQ_HASH" > "$REQ_HASH_FILE"
else
  echo "    requirements-k12.txt 无变化，跳过 pip 安装"
fi

# 2) 首次部署自动初始化 .env.prod（不覆盖已有配置，且自动同步同机 fe/server 的 JWT_SECRET）
if [[ ! -f ".env.prod" ]]; then
  cp deploy/k12_tutor/ecs/.env.ecs.example .env.prod
  chmod 600 .env.prod
  .venv/bin/python - <<'PY_INIT'
import pathlib, re, secrets

env_path = pathlib.Path(".env.prod")
text = env_path.read_text(encoding="utf-8")
text = text.replace("replace-with-random-64-hex", secrets.token_hex(32))

fe_env = pathlib.Path("/home/deploy/fe/server/.env")
if fe_env.is_file():
    m = re.search(r"^JWT_SECRET=(.+)$", fe_env.read_text(encoding="utf-8", errors="ignore"), re.M)
    if m:
        jwt_val = m.group(1).strip().strip('"').strip("'")
        if jwt_val:
            text = text.replace("replace-with-fe-server-jwt-secret", jwt_val)
            print("    已自动从 /home/deploy/fe/server/.env 同步 K12_EXTERNAL_JWT_SECRET")

env_path.write_text(text, encoding="utf-8")
PY_INIT
  echo "    ⚠️ 已初始化 .env.prod，请记得编辑填入真实 DASHSCOPE_API_KEY 后执行：pm2 restart k12-tutor"
fi

if grep -q "sk-replace-with-your-dashscope-key" .env.prod 2>/dev/null; then
  echo "    ⚠️ 提醒：.env.prod 中的 DASHSCOPE_API_KEY 还是占位符，请及时填入你的百炼 Key！"
fi

# 3) 仅重启 k12-tutor 进程，完全不碰 fe-server / python-agent / wv-agent-mcp
pm2 delete ecosystem.k12 k12-tutor >/dev/null 2>&1 || true
pm2 start deploy/k12_tutor/ecs/k12.config.cjs
pm2 save

# 4) 健康检查与鉴权桥接探活
if ! HEALTH_JSON=$(curl --fail --silent --show-error --max-time 15 --retry 10 --retry-delay 2 --retry-connrefused http://127.0.0.1:8090/api/health); then
  pm2 status || true
  pm2 logs k12-tutor --lines 80 --nostream || true
  exit 1
fi
AUTH_ME_JSON=$(curl --fail --silent --show-error --max-time 10 http://127.0.0.1:8090/api/auth/me)
echo "    /api/health  => ${HEALTH_JSON}"
echo "    /api/auth/me => ${AUTH_ME_JSON}"

# 5) 可选安装/重载独立 Nginx 配置 /etc/nginx/conf.d/k12.conf
if [[ "$INSTALL_NGINX" -eq 1 ]]; then
  if sudo test -s /etc/nginx/ssl/k12.fzmall.xyz/k12.fzmall.xyz.pem && sudo test -s /etc/nginx/ssl/k12.fzmall.xyz/k12.fzmall.xyz.key; then
    BACKUP=$(mktemp /tmp/k12-nginx-backup.XXXXXX)
    if sudo test -f /etc/nginx/conf.d/k12.conf; then
      sudo cp /etc/nginx/conf.d/k12.conf "$BACKUP"
    else
      rm -f "$BACKUP"
      BACKUP=""
    fi
    sudo cp deploy/k12_tutor/ecs/nginx-k12.conf /etc/nginx/conf.d/k12.conf
    if sudo nginx -t && sudo systemctl reload nginx; then
      echo "    ✅ 已安装并重载 /etc/nginx/conf.d/k12.conf"
      [[ -n "$BACKUP" ]] && rm -f "$BACKUP"
    else
      if [[ -n "$BACKUP" ]]; then
        sudo cp "$BACKUP" /etc/nginx/conf.d/k12.conf
        rm -f "$BACKUP"
      else
        sudo rm -f /etc/nginx/conf.d/k12.conf
      fi
      sudo nginx -t && sudo systemctl reload nginx || true
      echo "    ❌ Nginx 校验失败，已自动回滚" >&2
      exit 1
    fi
  else
    echo "    ⚠️ 未检测到证书 /etc/nginx/ssl/k12.fzmall.xyz/k12.fzmall.xyz.{pem,key}，已跳过 Nginx 安装"
    exit 1
  fi
fi
REMOTE_EOF

echo "==> [5/5] 发布完成！可在 ECS 查看日志：pm2 logs k12-tutor"
