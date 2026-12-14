#!/usr/bin/env bash
set -euo pipefail

# ==============================================================================
# GitHub Actions 专用：增量上传 k12_tutor 精简发布包到 ECS (/home/deploy/k12_tutor)
# 复用 fe/deploy/upload-ecs.sh 风格，优先 rsync 校验增量同步，无 rsync 时自动回退 tar。
# ==============================================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LANGGRAPH_ROOT="$(cd "${SCRIPT_DIR}/../../.." && pwd)"
REMOTE_DIR="${REMOTE_DIR:-/home/deploy/k12_tutor}"

: "${ECS_HOST:?ECS_HOST is required}"
: "${ECS_USER:?ECS_USER is required}"

if ! command -v sshpass >/dev/null 2>&1 && [[ -n "${SSHPASS:-}" ]]; then
  sudo apt-get update -qq && sudo apt-get install -y -qq sshpass
fi

SSH_TARGET="${ECS_USER}@${ECS_HOST}"
SSH_OPTS=(
  -o StrictHostKeyChecking=accept-new
  -o ConnectTimeout=30
  -o ServerAliveInterval=15
  -o ServerAliveCountMax=4
)
if [[ -n "${SSHPASS:-}" ]]; then
  SSH_CMD=(sshpass -e ssh "${SSH_OPTS[@]}")
else
  SSH_CMD=(ssh "${SSH_OPTS[@]}")
fi

release_files=(
  "src/langgraph_py/__init__.py"
  "src/langgraph_py/k12_tutor"
  "frontend/k12-tutor-web/dist"
  "deploy/k12_tutor/requirements-k12.txt"
  "deploy/k12_tutor/ecs"
)
if [[ -s "${LANGGRAPH_ROOT}/data/k12_kb_data/kb_meta.db" ]]; then
  release_files+=("data/k12_kb_data/kb_meta.db")
fi

transport=$("${SSH_CMD[@]}" -- "$SSH_TARGET" "
  mkdir -p '${REMOTE_DIR}' '${REMOTE_DIR}/data/k12_kb_data' '${REMOTE_DIR}/data/study' '${REMOTE_DIR}/data/k12_audio' '${REMOTE_DIR}/data/k12_labs' '${REMOTE_DIR}/backups' || exit 1
  if command -v rsync >/dev/null 2>&1; then printf rsync; else printf tar; fi
")

cd "$LANGGRAPH_ROOT"
case "$transport" in
  rsync)
    RSYNC_SSH=$(printf '%q ' "${SSH_CMD[@]}")
    echo "Uploading k12_tutor release via rsync (checksum-based incremental)..."
    exec rsync -rltz --relative --executability --omit-dir-times --checksum --delay-updates \
      --stats --timeout=120 \
      --exclude='__pycache__/' \
      --exclude='*.pyc' \
      --exclude='src/langgraph_py/k12_tutor/tests/' \
      --exclude='*.db-shm' \
      --exclude='*.db-wal' \
      -e "$RSYNC_SSH" \
      "${release_files[@]}" "${SSH_TARGET}:${REMOTE_DIR}/"
    ;;
  tar)
    echo "ECS has no rsync; uploading k12_tutor release via compressed tar over SSH..."
    tar -czf - \
      --exclude='__pycache__' \
      --exclude='*.pyc' \
      --exclude='src/langgraph_py/k12_tutor/tests' \
      --exclude='*.db-shm' \
      --exclude='*.db-wal' \
      "${release_files[@]}" | "${SSH_CMD[@]}" -- "$SSH_TARGET" "tar -xzmf - --no-same-owner -C '${REMOTE_DIR}'"
    echo "tar upload completed."
    ;;
  *)
    echo "Unable to determine ECS upload method: $transport" >&2
    exit 1
    ;;
esac
