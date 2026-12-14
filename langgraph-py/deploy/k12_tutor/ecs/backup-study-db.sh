#!/usr/bin/env bash
set -euo pipefail

# SQLite WAL 模式在线热备脚本（建议加入 ECS crontab：每天凌晨 3 点执行）
#   0 3 * * * /home/deploy/k12_tutor/deploy/k12_tutor/ecs/backup-study-db.sh

APP_DIR="${K12_APP_DIR:-/home/deploy/k12_tutor}"
SRC_DB="${APP_DIR}/data/study/k12_study.db"
BACKUP_DIR="${APP_DIR}/backups"
KEEP_DAYS="${K12_BACKUP_KEEP_DAYS:-14}"

if [[ ! -f "$SRC_DB" ]]; then
  exit 0
fi

mkdir -p "$BACKUP_DIR"
STAMP="$(date +%Y%m%d_%H%M%S)"
DEST_DB="${BACKUP_DIR}/k12_study_${STAMP}.db"

"${APP_DIR}/.venv/bin/python" - "$SRC_DB" "$DEST_DB" <<'PY'
import sqlite3, sys

src_path, dst_path = sys.argv[1], sys.argv[2]
with sqlite3.connect(src_path, timeout=30.0) as src, sqlite3.connect(dst_path) as dst:
    src.backup(dst)
PY

gzip -f "$DEST_DB"
find "$BACKUP_DIR" -name 'k12_study_*.db.gz' -type f -mtime +"${KEEP_DAYS}" -delete
echo "[k12-backup] OK -> ${DEST_DB}.gz"
