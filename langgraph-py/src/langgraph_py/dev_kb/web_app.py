"""公司研发知识库局域网演示 Chat Web 应用（基于 Starlette + Uvicorn，零额外依赖）。

特点：
1. 局域网零登录直连（纯 HTTP 同源，彻底绕开 LangSmith 账号与浏览器 HTTPS->HTTP 混合内容拦截）；
2. 支持双模式切换：
   - 极速问答（流式 RAG）：秒出引用出处 + 打字机流式回答；
   - 深度 Agent（LangGraph）：实时展示每一步工具检索与展开轨迹；
3. 点击任意出处标签可弹出完整原文卡片抽屉（协议参数表 / 代码示例）；
4. 侧边栏支持一键增量同步飞书最新文档，进程内单例 + 线程锁防 Milvus Lite 并发冲突。

启动方式：
    uv run python -m langgraph_py.dev_kb.web_app --port 8080
"""

from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import json
from pathlib import Path
import queue
import socket
import threading
from typing import Any

from langchain_core.messages import AIMessageChunk
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, StreamingResponse
from starlette.routing import Route
import uvicorn

from langgraph_py.doc_chunking import SQLiteDocStore

from .agent_graph import build_dev_kb_agent
from .mcp_server import _ManagedDevKB, detect_lan_ip
from .registry import DEFAULT_COMPANY_KB_ID, DEFAULT_DEV_KB_DIR, load_dev_kb_config

_UI_HTML_PATH = Path(__file__).with_name("web_ui.html")


def _sse_event(payload: dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _extract_chunk_text(content: Any) -> str:
    """兼容字符串与 content-block 列表格式的流式文本提取。"""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and item.get("type") in ("text", "output_text"):
                text = item.get("text")
                if isinstance(text, str):
                    parts.append(text)
        return "".join(parts)
    return ""


def _format_agent_progress(search_count: int, read_count: int, other_count: int, *, done: bool) -> str:
    stats: list[str] = []
    if search_count:
        stats.append(f"搜索 {search_count} 次")
    if read_count:
        stats.append(f"精读 {read_count} 份文档")
    if other_count and not stats:
        stats.append(f"查询 {other_count} 次")
    suffix = f"（{' · '.join(stats)}）" if stats else ""
    if done:
        return f"🧠 深度检索完成{suffix}"
    return f"🧠 深度检索中{suffix}..."


def create_dev_kb_web_app(
    storage_dir: str | Path = DEFAULT_DEV_KB_DIR,
    host: str = "0.0.0.0",
    port: int = 8080,
    kb_kwargs: dict[str, Any] | None = None,
) -> Starlette:
    """构建 dev_kb 局域网演示 Chat Web 应用（Starlette ASGI）。"""
    resolved_dir = Path(storage_dir)
    manager = _ManagedDevKB(storage_dir=resolved_dir, kb_kwargs=kb_kwargs, persistent=True)
    lan_ip = detect_lan_ip() if host in ("0.0.0.0", "::", "") else host
    lan_url = f"http://{lan_ip}:{port}"
    ui_html = _UI_HTML_PATH.read_text(encoding="utf-8")

    # 懒加载深度 Agent（复用同一 storage_dir）
    agent_holder: dict[str, Any] = {"graph": None}
    agent_lock = threading.Lock()

    def _get_agent() -> Any:
        with agent_lock:
            if agent_holder["graph"] is None:
                # 关键并发修复：将同一个 manager.acquire 注入 Agent，
                # 让 RAG 模式、Agent 模式与同步操作共用同一个 Milvus 实例和同一把线程锁，绝不互抢文件锁！
                agent_holder["graph"] = build_dev_kb_agent(
                    storage_dir=resolved_dir,
                    kb_kwargs=kb_kwargs,
                    kb_acquire=manager.acquire,
                )
            return agent_holder["graph"]

    @asynccontextmanager
    async def lifespan(_app: Starlette) -> AsyncIterator[None]:
        try:
            yield
        finally:
            manager.close()

    async def index(_request: Request) -> HTMLResponse:
        return HTMLResponse(content=ui_html)

    async def api_info(_request: Request) -> JSONResponse:
        cfg = load_dev_kb_config(storage_dir=resolved_dir)
        # 直接读 SQLiteDocStore 获取台账清单，毫秒级响应且不受 Milvus Lite 文件锁影响
        docstore = SQLiteDocStore(resolved_dir / "kb_meta.db")
        try:
            files = docstore.list_files()
        finally:
            docstore.close()

        file_counts = Counter(f.kb_id for f in files)
        chunk_counts: Counter[str] = Counter()
        for f in files:
            chunk_counts[f.kb_id] += f.chunk_count

        kb_ids = list(dict.fromkeys([s.kb_id for s in cfg.sources] + list(file_counts.keys())))
        kbs = [
            {
                "kb_id": kid,
                "file_count": file_counts.get(kid, 0),
                "chunk_count": chunk_counts.get(kid, 0),
            }
            for kid in kb_ids
        ]
        return JSONResponse(
            {
                "storage_dir": str(resolved_dir.resolve()),
                "lan_url": lan_url,
                "total_files": len(files),
                "total_chunks": sum(f.chunk_count for f in files),
                "kbs": kbs,
                "files": [f.model_dump() for f in files],
            }
        )

    async def api_doc(request: Request) -> JSONResponse:
        doc_id = request.path_params["doc_id"].strip()
        # 原文卡片存放在 SQLite 中，直读无需抢占 Milvus 锁
        docstore = SQLiteDocStore(resolved_dir / "kb_meta.db")
        try:
            doc = docstore.get(doc_id)
        finally:
            docstore.close()
        if doc is None:
            return JSONResponse({"error": f"未找到文档卡片: {doc_id}"}, status_code=404)
        return JSONResponse(
            {
                "doc_id": doc.doc_id,
                "kb_id": doc.kb_id,
                "source_id": doc.source_id,
                "node_type": doc.node_type.value,
                "path": doc.breadcrumb_path(),
                "language": str(doc.meta.get("language", "")),
                "content": doc.content,
                "child_refs": [r.model_dump() for r in doc.child_refs],
            }
        )

    async def api_sync(request: Request) -> JSONResponse:
        try:
            body = await request.json() if (await request.body()) else {}
        except Exception:
            body = {}
        kb_id = str(body.get("kb_id") or DEFAULT_COMPANY_KB_ID)

        def _do_sync() -> dict[str, Any]:
            with manager.acquire() as dev_kb:
                report = dev_kb.sync_feishu(kb_id=kb_id, delete_removed=True)
            return {
                "kb_id": report.kb_id,
                "space_name": report.space_name,
                "added": report.added,
                "updated": report.updated,
                "skipped": report.skipped,
                "deleted": report.deleted,
                "failed": report.failed,
                "summary": report.summary(),
            }

        try:
            data = await asyncio.to_thread(_do_sync)
            return JSONResponse(data)
        except Exception as exc:
            return JSONResponse({"error": f"{type(exc).__name__}: {exc}"}, status_code=500)

    async def api_chat_stream(request: Request) -> StreamingResponse:
        body = await request.json()
        question = str(body.get("question") or "").strip()
        mode = str(body.get("mode") or "agent").strip().lower()
        kb_id = body.get("kb_id") or None
        history = body.get("history") or []

        if not question:
            return StreamingResponse(
                iter([_sse_event({"type": "error", "message": "问题不能为空"})]),
                media_type="text/event-stream",
            )

        ev_queue: queue.Queue[dict[str, Any] | None] = queue.Queue()

        def _run_agent_mode() -> None:
            # 共用同一个 manager.acquire，严禁在此处 manager.close()（否则会打断并发中的其他用户请求！）
            agent = _get_agent()
            ev_queue.put(
                {
                    "type": "tool",
                    "id": "agent_status",
                    "status": "running",
                    "label": "🧠 Agent 正在规划检索步骤...",
                }
            )

            messages: list[tuple[str, str]] = []
            for item in history[-6:]:
                role = item.get("role")
                content = item.get("content")
                if role in ("user", "assistant") and content:
                    messages.append((role, str(content)))
            scoped_q = f"[限定知识库 kb_id={kb_id}] {question}" if kb_id else question
            messages.append(("user", scoped_q))

            search_count = 0
            read_count = 0
            other_count = 0
            streamed_in_round = False
            needs_paragraph_break = False
            generating_announced = False
            fallback_text = ""

            for stream_mode, payload in agent.stream(
                {"messages": messages},
                stream_mode=["messages", "updates"],
            ):
                if stream_mode == "messages":
                    msg_chunk, meta = payload
                    if meta.get("langgraph_node") != "call_model":
                        continue
                    if not isinstance(msg_chunk, AIMessageChunk):
                        continue
                    piece = _extract_chunk_text(msg_chunk.content)
                    if not piece:
                        continue
                    if not generating_announced:
                        generating_announced = True
                        ev_queue.put(
                            {
                                "type": "tool",
                                "id": "agent_status",
                                "status": "running",
                                "label": "🧠 正在生成回答...",
                            }
                        )
                    if needs_paragraph_break:
                        ev_queue.put({"type": "delta", "text": "\n\n"})
                        needs_paragraph_break = False
                    ev_queue.put({"type": "delta", "text": piece})
                    streamed_in_round = True
                elif stream_mode == "updates" and isinstance(payload, dict) and "call_model" in payload:
                    ai_msgs = payload["call_model"].get("messages") or []
                    round_had_tools = False
                    for m in ai_msgs:
                        tcs = getattr(m, "tool_calls", None) or []
                        if tcs:
                            round_had_tools = True
                            for tc in tcs:
                                name = tc.get("name", "")
                                if name == "search_dev_kb":
                                    search_count += 1
                                elif name == "read_dev_doc":
                                    read_count += 1
                                else:
                                    other_count += 1
                        else:
                            text = _extract_chunk_text(getattr(m, "content", ""))
                            if text:
                                fallback_text = text

                    if round_had_tools:
                        if streamed_in_round:
                            needs_paragraph_break = True
                            streamed_in_round = False
                        generating_announced = False
                        ev_queue.put(
                            {
                                "type": "tool",
                                "id": "agent_status",
                                "status": "running",
                                "label": _format_agent_progress(
                                    search_count, read_count, other_count, done=False
                                ),
                            }
                        )
                    else:
                        # 兜底：若底层模型未触发 token 流式块，仍确保完整输出回答
                        if not streamed_in_round and fallback_text:
                            if needs_paragraph_break:
                                ev_queue.put({"type": "delta", "text": "\n\n"})
                                needs_paragraph_break = False
                            ev_queue.put({"type": "delta", "text": fallback_text})
                        streamed_in_round = False

            ev_queue.put(
                {
                    "type": "tool",
                    "id": "agent_status",
                    "status": "done",
                    "label": _format_agent_progress(
                        search_count, read_count, other_count, done=True
                    ),
                }
            )

        def _worker() -> None:
            try:
                if mode == "agent":
                    _run_agent_mode()
                else:
                    # 极速流式 RAG 模式（关键并发修复）：
                    # 阶段 1：仅在检索（~200ms）期间短暂持有 manager 锁，拿到 retrieval + answerer 后立刻释放锁！
                    # 阶段 2：大模型流式生成（耗时数秒~十几秒）完全在锁外真并发执行，多人同时提问互不阻塞！
                    try:
                        with manager.acquire() as dev_kb:
                            retrieval = dev_kb.search(
                                query=question,
                                kb_id=kb_id,
                                top_k=5,
                            )
                            answerer = dev_kb.kb._get_answerer()

                        ev_queue.put(
                            {
                                "type": "tool",
                                "status": "done",
                                "label": f"🔍 混合检索命中 {len(retrieval.hits)} 条 ({retrieval.total_context_tokens} tokens)",
                            }
                        )
                        sources = [
                            {
                                "rank": idx,
                                "doc_id": h.doc_id,
                                "path": " / ".join(h.breadcrumbs) if h.breadcrumbs else h.doc_id,
                                "channel": h.retrieval_channel,
                                "score": h.score,
                            }
                            for idx, h in enumerate(retrieval.hits, start=1)
                        ]
                        ev_queue.put({"type": "sources", "sources": sources})
                        for piece in answerer.stream_answer(question=question, retrieval=retrieval):
                            if piece:
                                ev_queue.put({"type": "delta", "text": piece})
                    except Exception as exc:
                        if "Open local milvus failed" in str(exc) or "lock" in str(exc).lower():
                            ev_queue.put(
                                {
                                    "type": "tool",
                                    "status": "done",
                                    "label": "🔀 检测到 8765 MCP 服务运行中，已自动复用该服务检索",
                                }
                            )
                            _run_agent_mode()
                        else:
                            raise
            except Exception as exc:
                ev_queue.put({"type": "error", "message": f"{type(exc).__name__}: {exc}"})
            finally:
                ev_queue.put(None)

        threading.Thread(target=_worker, daemon=True).start()

        async def _event_gen() -> AsyncIterator[str]:
            import asyncio

            loop = asyncio.get_running_loop()
            while True:
                item = await loop.run_in_executor(None, ev_queue.get)
                if item is None:
                    break
                yield _sse_event(item)

        return StreamingResponse(
            _event_gen(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    routes = [
        Route("/", index, methods=["GET"]),
        Route("/api/info", api_info, methods=["GET"]),
        Route("/api/doc/{doc_id:path}", api_doc, methods=["GET"]),
        Route("/api/sync", api_sync, methods=["POST"]),
        Route("/api/chat/stream", api_chat_stream, methods=["POST"]),
    ]
    app = Starlette(routes=routes, lifespan=lifespan)
    app.state.dev_kb_manager = manager
    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="启动 dev_kb 局域网在线演示 Chat 网页服务")
    parser.add_argument("--host", default="0.0.0.0", help="监听地址（默认 0.0.0.0 支持同局域网访问）")
    parser.add_argument("--port", type=int, default=8080, help="监听端口（默认 8080）")
    parser.add_argument("--storage-dir", default=str(DEFAULT_DEV_KB_DIR), help="知识库目录（默认 data/dev_kb_data）")
    args = parser.parse_args()

    lan_ip = detect_lan_ip() if args.host in ("0.0.0.0", "::", "") else args.host
    hostname = socket.gethostname()
    bonjour = f"{hostname}.local" if not hostname.endswith(".local") else hostname

    print(
        "\n".join(
            [
                "=" * 66,
                "💬 dev_kb 局域网演示 Chat 页面已启动！",
                f"   本机打开   : http://127.0.0.1:{args.port}",
                f"   局域网分享 : http://{lan_ip}:{args.port}",
                f"   Mac 域名   : http://{bonjour}:{args.port}",
                "-" * 66,
                "✨ 同事直接在浏览器打开局域网地址即可零登录提问、查参数表并点开原文卡片！",
                "=" * 66,
            ]
        ),
        flush=True,
    )

    app = create_dev_kb_web_app(storage_dir=args.storage_dir, host=args.host, port=args.port)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
