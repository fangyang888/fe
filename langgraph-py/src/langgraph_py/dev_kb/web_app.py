"""公司研发知识库局域网演示 Chat Web 应用（基于 Starlette + Uvicorn，零额外依赖）。

特点：
1. 局域网零登录直连（纯 HTTP 同源，彻底绕开 LangSmith 账号与浏览器 HTTPS->HTTP 混合内容拦截）；
2. 服务端 SQLite 持久化记忆（`SqliteSaver` -> `chat_memory.db`）：按浏览器 `localStorage` 中的 `thread_id` 隔离并持久保存多轮对话，刷新页面自动恢复；
3. 支持双模式切换（共用同一 `thread_id` 记忆）：
   - 极速问答（流式 RAG）：秒出引用出处 + 打字机流式回答；
   - 深度 Agent（LangGraph）：实时展示每一步工具检索与展开轨迹；
4. 点击任意出处标签可弹出完整原文卡片抽屉（协议参数表 / 代码示例）；
5. 侧边栏支持一键增量同步飞书最新文档，进程内单例 + 线程锁防 Milvus Lite 并发冲突。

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
import re
import socket
import sqlite3
import threading
from typing import Any
import uuid

from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, MessagesState, StateGraph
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
_THREAD_ID_RE = re.compile(r"[^a-zA-Z0-9_.:-]")
_RAG_FOLLOWUP_RE = re.compile(
    r"(它|这个|那个|上面|刚才|继续|详细|参数|示例|返回|字段|怎么用|代码|举例|展开|具体|报错|区别|还有|呢$)"
)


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


def _sanitize_thread_id(raw: Any) -> str:
    """规范化前端传入的 thread_id；为空或非法时生成新会话 ID。"""
    cleaned = _THREAD_ID_RE.sub("", str(raw or "").strip())[:128]
    return cleaned or f"thr_{uuid.uuid4().hex[:12]}"


def _build_rag_inputs(question: str, recent_turns: list[dict[str, str]]) -> tuple[str, str]:
    """结合服务端历史轮次构造 RAG 检索查询与问答上下文。"""
    if not recent_turns:
        return question, question

    history_lines: list[str] = []
    last_user_q = ""
    for item in recent_turns:
        role = item.get("role")
        text = str(item.get("content") or "").strip()
        if not text:
            continue
        if role == "user":
            last_user_q = text
            history_lines.append(f"用户：{text[:300]}")
        elif role == "assistant":
            snippet = text[:400] + ("..." if len(text) > 400 else "")
            history_lines.append(f"助手：{snippet}")

    search_query = question
    if last_user_q and len(question) <= 24 and _RAG_FOLLOWUP_RE.search(question):
        search_query = f"{last_user_q} {question}"

    if not history_lines:
        return search_query, question

    answer_question = (
        "【本会话最近对话历史（仅供参考指代消解）】\n"
        + "\n".join(history_lines)
        + f"\n\n【当前用户问题】\n{question}"
    )
    return search_query, answer_question


class _DevKBMemoryStore:
    """基于 LangGraph `SqliteSaver` 的服务端会话记忆存储（WAL 模式，线程安全）。

    Agent 模式与 RAG 模式共用同一张 `chat_memory.db` 与同一 `thread_id`：
    - Agent 模式由 LangGraph 自动读写 Checkpoint；
    - RAG 模式与页面刷新恢复通过轻量 `MessagesState` 图直读/追加状态，无需初始化 LLM。
    """

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.execute("PRAGMA busy_timeout=30000;")
        self.checkpointer = SqliteSaver(self._conn)
        self.checkpointer.setup()
        self._close_lock = threading.Lock()
        self._closed = False

        # 与 dev_kb_agent 同节点名（call_model）的轻量状态图，用于无 LLM 依赖地读写 thread 状态
        sg = StateGraph(MessagesState)
        sg.add_node("call_model", lambda _state: {})
        sg.add_edge(START, "call_model")
        sg.add_edge("call_model", END)
        self._state_graph = sg.compile(checkpointer=self.checkpointer)

    def get_messages(self, thread_id: str) -> list[dict[str, Any]]:
        """读取指定 thread_id 的完整前端展示消息列表（自动聚合同一轮的思考/工具统计与出处）。"""
        state = self._state_graph.get_state({"configurable": {"thread_id": thread_id}})
        raw_messages = list((state.values or {}).get("messages") or [])

        ui_messages: list[dict[str, Any]] = []
        ai_parts: list[str] = []
        ai_sources: list[dict[str, Any]] = []
        ai_tool_summary = ""
        search_count = 0
        read_count = 0
        other_count = 0

        def _flush_ai() -> None:
            nonlocal ai_parts, ai_sources, ai_tool_summary, search_count, read_count, other_count
            if ai_parts:
                item: dict[str, Any] = {
                    "role": "assistant",
                    "content": "\n\n".join(ai_parts),
                }
                if ai_sources:
                    item["sources"] = ai_sources
                if ai_tool_summary:
                    item["tool_summary"] = ai_tool_summary
                elif search_count or read_count or other_count:
                    item["tool_summary"] = _format_agent_progress(
                        search_count, read_count, other_count, done=True
                    )
                ui_messages.append(item)
            ai_parts = []
            ai_sources = []
            ai_tool_summary = ""
            search_count = 0
            read_count = 0
            other_count = 0

        for msg in raw_messages:
            if isinstance(msg, HumanMessage):
                _flush_ai()
                text = _extract_chunk_text(msg.content).strip()
                if text:
                    ui_messages.append({"role": "user", "content": text})
            elif isinstance(msg, AIMessage):
                tcs = getattr(msg, "tool_calls", None) or []
                for tc in tcs:
                    name = tc.get("name", "") if isinstance(tc, dict) else getattr(tc, "name", "")
                    if name == "search_dev_kb":
                        search_count += 1
                    elif name == "read_dev_doc":
                        read_count += 1
                    else:
                        other_count += 1

                text = _extract_chunk_text(msg.content).strip()
                if text:
                    ai_parts.append(text)

                extra = getattr(msg, "additional_kwargs", None) or {}
                if isinstance(extra.get("sources"), list) and extra["sources"]:
                    ai_sources = extra["sources"]
                if isinstance(extra.get("tool_summary"), str) and extra["tool_summary"]:
                    ai_tool_summary = extra["tool_summary"]

        _flush_ai()
        return ui_messages

    def get_recent_turns(self, thread_id: str, max_turns: int = 3) -> list[dict[str, str]]:
        """提取最近 N 轮对话（用于 RAG 模式指代消解）。"""
        msgs = self.get_messages(thread_id)
        tail = msgs[-(max_turns * 2) :] if max_turns > 0 else []
        return [{"role": m["role"], "content": str(m["content"])} for m in tail]

    def append_rag_turn(
        self,
        thread_id: str,
        question: str,
        answer: str,
        sources: list[dict[str, Any]] | None = None,
        tool_summary: str = "",
    ) -> None:
        """将 RAG 模式问答同步写入同一个 SqliteSaver thread，保证跨模式与刷新后记忆一致。"""
        if not answer.strip():
            return
        self._state_graph.update_state(
            {"configurable": {"thread_id": thread_id}},
            {
                "messages": [
                    HumanMessage(content=question),
                    AIMessage(
                        content=answer,
                        additional_kwargs={
                            "sources": sources or [],
                            "tool_summary": tool_summary,
                            "mode": "rag",
                        },
                    ),
                ]
            },
            as_node="call_model",
        )

    def delete_thread(self, thread_id: str) -> None:
        """彻底清理指定 thread_id 在 SQLite 中的全部 Checkpoint 与写入记录。"""
        self.checkpointer.delete_thread(thread_id)

    def close(self) -> None:
        with self._close_lock:
            if not self._closed:
                self._conn.close()
                self._closed = True


def create_dev_kb_web_app(
    storage_dir: str | Path = DEFAULT_DEV_KB_DIR,
    host: str = "0.0.0.0",
    port: int = 8080,
    kb_kwargs: dict[str, Any] | None = None,
    agent_kwargs: dict[str, Any] | None = None,
) -> Starlette:
    """构建 dev_kb 局域网演示 Chat Web 应用（Starlette ASGI）。"""
    resolved_dir = Path(storage_dir)
    manager = _ManagedDevKB(storage_dir=resolved_dir, kb_kwargs=kb_kwargs, persistent=True)
    memory_store = _DevKBMemoryStore(resolved_dir / "chat_memory.db")
    lan_ip = detect_lan_ip() if host in ("0.0.0.0", "::", "") else host
    lan_url = f"http://{lan_ip}:{port}"
    ui_html = _UI_HTML_PATH.read_text(encoding="utf-8")

    # 懒加载深度 Agent（复用同一 storage_dir、同一 Milvus 单例锁与同一 SQLite Checkpointer）
    agent_holder: dict[str, Any] = {"graph": None}
    agent_lock = threading.Lock()
    extra_agent_kwargs = dict(agent_kwargs or {})

    def _get_agent() -> Any:
        with agent_lock:
            if agent_holder["graph"] is None:
                # 关键并发修复：将同一个 manager.acquire 注入 Agent，
                # 让 RAG 模式、Agent 模式与同步操作共用同一个 Milvus 实例和同一把线程锁，绝不互抢文件锁！
                agent_holder["graph"] = build_dev_kb_agent(
                    storage_dir=resolved_dir,
                    kb_kwargs=kb_kwargs,
                    kb_acquire=manager.acquire,
                    checkpointer=memory_store.checkpointer,
                    **extra_agent_kwargs,
                )
            return agent_holder["graph"]

    @asynccontextmanager
    async def lifespan(_app: Starlette) -> AsyncIterator[None]:
        try:
            yield
        finally:
            manager.close()
            memory_store.close()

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

    async def api_get_thread(request: Request) -> JSONResponse:
        thread_id = _sanitize_thread_id(request.path_params["thread_id"])
        messages = await asyncio.to_thread(memory_store.get_messages, thread_id)
        return JSONResponse({"thread_id": thread_id, "messages": messages})

    async def api_delete_thread(request: Request) -> JSONResponse:
        thread_id = _sanitize_thread_id(request.path_params["thread_id"])
        await asyncio.to_thread(memory_store.delete_thread, thread_id)
        return JSONResponse({"deleted": True, "thread_id": thread_id})

    async def api_chat_stream(request: Request) -> StreamingResponse:
        body = await request.json()
        question = str(body.get("question") or "").strip()
        mode = str(body.get("mode") or "agent").strip().lower()
        kb_id = body.get("kb_id") or None
        thread_id = _sanitize_thread_id(body.get("thread_id"))

        if not question:
            return StreamingResponse(
                iter([_sse_event({"type": "error", "message": "问题不能为空"})]),
                media_type="text/event-stream",
            )

        ev_queue: queue.Queue[dict[str, Any] | None] = queue.Queue()
        ev_queue.put({"type": "thread", "thread_id": thread_id})

        def _run_agent_mode() -> None:
            # 共用同一个 manager.acquire 与 SqliteSaver Checkpointer，按 thread_id 自动续接服务端历史记忆
            agent = _get_agent()
            ev_queue.put(
                {
                    "type": "tool",
                    "id": "agent_status",
                    "status": "running",
                    "label": "🧠 Agent 正在规划检索步骤...",
                }
            )

            run_config: dict[str, Any] = {"configurable": {"thread_id": thread_id}}
            if kb_id:
                run_config["configurable"]["kb_id"] = kb_id

            search_count = 0
            read_count = 0
            other_count = 0
            streamed_in_round = False
            needs_paragraph_break = False
            generating_announced = False
            fallback_text = ""

            for stream_mode, payload in agent.stream(
                {"messages": [HumanMessage(content=question)]},
                config=run_config,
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
                    # 极速流式 RAG 模式（关键并发修复 + 服务端记忆联动）：
                    # 阶段 1：仅在检索（~200ms）期间短暂持有 manager 锁，拿到 retrieval + answerer 后立刻释放锁！
                    # 阶段 2：大模型流式生成（耗时数秒~十几秒）完全在锁外真并发执行，完成后同步写入 SqliteSaver！
                    try:
                        recent_turns = memory_store.get_recent_turns(thread_id, max_turns=3)
                        search_query, answer_question = _build_rag_inputs(question, recent_turns)

                        with manager.acquire() as dev_kb:
                            retrieval = dev_kb.search(
                                query=search_query,
                                kb_id=kb_id,
                                top_k=5,
                            )
                            answerer = dev_kb.kb._get_answerer()

                        tool_label = f"🔍 混合检索命中 {len(retrieval.hits)} 条 ({retrieval.total_context_tokens} tokens)"
                        ev_queue.put(
                            {
                                "type": "tool",
                                "status": "done",
                                "label": tool_label,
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
                        answer_chunks: list[str] = []
                        for piece in answerer.stream_answer(question=answer_question, retrieval=retrieval):
                            if piece:
                                answer_chunks.append(piece)
                                ev_queue.put({"type": "delta", "text": piece})

                        full_answer = "".join(answer_chunks).strip()
                        if full_answer:
                            memory_store.append_rag_turn(
                                thread_id=thread_id,
                                question=question,
                                answer=full_answer,
                                sources=sources,
                                tool_summary=tool_label,
                            )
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
        Route("/api/threads/{thread_id}", api_get_thread, methods=["GET"]),
        Route("/api/threads/{thread_id}", api_delete_thread, methods=["DELETE"]),
        Route("/api/chat/stream", api_chat_stream, methods=["POST"]),
    ]
    app = Starlette(routes=routes, lifespan=lifespan)
    app.state.dev_kb_manager = manager
    app.state.dev_kb_memory = memory_store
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
