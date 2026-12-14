# Stage 1: 构建 React + Vite 前端生产静态包（仅约 2.4MB）
FROM node:20-alpine AS frontend-builder
WORKDIR /web
RUN corepack enable && corepack prepare pnpm@latest --activate
COPY frontend/k12-tutor-web/package.json frontend/k12-tutor-web/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY frontend/k12-tutor-web/ ./
RUN pnpm build

# Stage 2: 精简 Python 运行时（不含 docling / milvus / playwright，镜像 < 350MB）
FROM python:3.13-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    K12_AUTH_ENABLED=true \
    K12_ALLOW_TEXTBOOK_PAGES=false \
    K12_ENABLE_VIDEO_EXPORT=false

WORKDIR /app

# 国内服务器构建时可在 docker build 传入 --build-arg PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple/
ARG PIP_INDEX_URL=""
COPY deploy/k12_tutor/requirements-k12.txt /tmp/requirements-k12.txt
RUN if [ -n "$PIP_INDEX_URL" ]; then \
      pip install --no-cache-dir -i "$PIP_INDEX_URL" -r /tmp/requirements-k12.txt; \
    else \
      pip install --no-cache-dir -r /tmp/requirements-k12.txt; \
    fi && rm -f /tmp/requirements-k12.txt

# 仅复制 k12_tutor 后端代码与前端构建产物（零耦合其他实验项目）
COPY src/langgraph_py/__init__.py /app/src/langgraph_py/__init__.py
COPY src/langgraph_py/k12_tutor /app/src/langgraph_py/k12_tutor
COPY --from=frontend-builder /web/dist /app/frontend/k12-tutor-web/dist

# 创建非 root 运行用户与持久化数据目录
RUN useradd -m -u 10001 k12user && \
    mkdir -p /app/data/k12_kb_data /app/data/k12_audio /app/data/k12_labs /app/data/k12_videos && \
    chown -R k12user:k12user /app

USER k12user
EXPOSE 8090

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8090/api/health', timeout=3)" || exit 1

CMD ["python", "-m", "langgraph_py.k12_tutor.web_app", "--host", "0.0.0.0", "--port", "8090", "--use-llm", "--use-tts"]
