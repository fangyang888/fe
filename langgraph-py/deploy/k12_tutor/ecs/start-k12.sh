#!/usr/bin/env bash
set -euo pipefail

APP_DIR="/home/deploy/k12_tutor"
ENV_FILE="${K12_ENV_FILE:-${APP_DIR}/.env.prod}"

cd "$APP_DIR"
mkdir -p "${APP_DIR}/data/study" "${APP_DIR}/data/k12_audio" "${APP_DIR}/data/k12_labs" "${APP_DIR}/backups"

if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a
fi

export PYTHONPATH="${APP_DIR}/src${PYTHONPATH:+:${PYTHONPATH}}"
export PYTHONUNBUFFERED=1

exec "${APP_DIR}/.venv/bin/python" -m langgraph_py.k12_tutor.web_app \
  --host 127.0.0.1 \
  --port "${K12_PORT:-8090}" \
  --kb-dir "${APP_DIR}/data/k12_kb_data" \
  --study-db "${APP_DIR}/data/study/k12_study.db" \
  --frontend-dist "${APP_DIR}/frontend/k12-tutor-web/dist" \
  --use-llm \
  --use-tts
