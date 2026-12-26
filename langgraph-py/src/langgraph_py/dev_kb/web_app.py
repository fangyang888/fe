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
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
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


def _format_agent_progress(
    search_count: int,
    read_count: int,
    other_count: int,
    *,
    done: bool,
    code_search_count: int = 0,
    code_read_count: int = 0,
    wiki_count: int = 0,
) -> str:
    stats: list[str] = []
    if wiki_count:
        stats.append(f"查 Wiki {wiki_count} 次")
    if search_count:
        stats.append(f"搜索文档 {search_count} 次")
    if read_count:
        stats.append(f"精读 {read_count} 份文档")
    if code_search_count:
        stats.append(f"查代码 {code_search_count} 次")
    if code_read_count:
        stats.append(f"读源码 {code_read_count} 处")
    if other_count and not stats:
        stats.append(f"查询 {other_count} 次")
    suffix = f"（{' · '.join(stats)}）" if stats else ""
    if done:
        return f"🧠 深度排查完成{suffix}"
    return f"🧠 深度排查中{suffix}..."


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
        code_search_count = 0
        code_read_count = 0
        wiki_count = 0
        other_count = 0

        def _flush_ai() -> None:
            nonlocal ai_parts, ai_sources, ai_tool_summary
            nonlocal search_count, read_count, code_search_count, code_read_count, wiki_count, other_count
            if ai_parts:
                item: dict[str, Any] = {
                    "role": "assistant",
                    "content": "\n\n".join(ai_parts),
                }
                if ai_sources:
                    item["sources"] = ai_sources
                if ai_tool_summary:
                    item["tool_summary"] = ai_tool_summary
                elif search_count or read_count or code_search_count or code_read_count or wiki_count or other_count:
                    item["tool_summary"] = _format_agent_progress(
                        search_count,
                        read_count,
                        other_count,
                        done=True,
                        code_search_count=code_search_count,
                        code_read_count=code_read_count,
                        wiki_count=wiki_count,
                    )
                ui_messages.append(item)
            ai_parts = []
            ai_sources = []
            ai_tool_summary = ""
            search_count = 0
            read_count = 0
            code_search_count = 0
            code_read_count = 0
            wiki_count = 0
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
                    elif name in ("gitlab_search_code", "gitlab_list_tree", "gitlab_recent_commits"):
                        code_search_count += 1
                    elif name in ("gitlab_read_file", "gitlab_commit_diff"):
                        code_read_count += 1
                    elif name.startswith("wiki_"):
                        wiki_count += 1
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
    gitlab_client: Any = None,
    repo_map_dir: str | Path | None = None,
    wiki_dir: str | Path | None = None,
    wiki_llm_fn: Any = None,
    ui_components_dir: str | Path | None = None,
    harmony_ui_components_dir: str | Path | None = None,
    ui_vision_client: Any = None,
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
    if gitlab_client is not None and "gitlab_client" not in extra_agent_kwargs:
        extra_agent_kwargs["gitlab_client"] = gitlab_client
    if wiki_dir is not None and "wiki_dir" not in extra_agent_kwargs:
        extra_agent_kwargs["wiki_dir"] = wiki_dir
    if ui_components_dir is not None and "ui_components_dir" not in extra_agent_kwargs:
        extra_agent_kwargs["ui_components_dir"] = ui_components_dir
    if harmony_ui_components_dir is not None and "harmony_ui_components_dir" not in extra_agent_kwargs:
        extra_agent_kwargs["harmony_ui_components_dir"] = harmony_ui_components_dir
    if ui_vision_client is not None and "ui_vision_client" not in extra_agent_kwargs:
        extra_agent_kwargs["ui_vision_client"] = ui_vision_client

    def _gitlab_status() -> tuple[bool, list[str]]:
        try:
            from langgraph_py.gitlab_code import GitLabReadOnlyClient

            if gitlab_client is not None:
                return bool(gitlab_client.is_configured), list(gitlab_client.allowed_projects)
            with GitLabReadOnlyClient() as probe:
                return bool(probe.is_configured), list(probe.allowed_projects)
        except Exception:
            return False, []

    def _get_wiki_store() -> Any | None:
        try:
            from langgraph_py.llm_wiki import WikiStore

            return WikiStore(wiki_dir=wiki_dir)
        except ImportError:
            return None

    def _get_ui_store() -> Any | None:
        try:
            from langgraph_py.ui_components import ComponentCatalogStore

            target = Path(ui_components_dir) if ui_components_dir else (resolved_dir / "ui_components")
            return ComponentCatalogStore(root_dir=target, platform="react")
        except ImportError:
            return None

    def _get_harmony_ui_store() -> Any | None:
        try:
            from langgraph_py.ui_components import ComponentCatalogStore

            target = (
                Path(harmony_ui_components_dir)
                if harmony_ui_components_dir
                else (resolved_dir / "harmony_ui_components")
            )
            return ComponentCatalogStore(root_dir=target, platform="harmony")
        except ImportError:
            return None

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
        gitlab_enabled, gitlab_projects = _gitlab_status()
        wiki_store = _get_wiki_store()
        wiki_enabled = wiki_store is not None
        wiki_page_count = len(wiki_store.list_pages()) if wiki_store is not None else 0
        ui_store = _get_ui_store()
        ui_components_enabled = ui_store is not None
        ui_component_count = 0
        ui_components_updated_at = ""
        if ui_store is not None:
            try:
                cat = ui_store.load_catalog()
                ui_component_count = len(cat.components)
                ui_components_updated_at = cat.updated_at if cat.components else ""
            except Exception:
                pass
        harmony_store = _get_harmony_ui_store()
        harmony_ui_enabled = harmony_store is not None
        harmony_ui_component_count = 0
        harmony_ui_updated_at = ""
        if harmony_store is not None:
            try:
                hm_cat = harmony_store.load_catalog()
                harmony_ui_component_count = len(hm_cat.components)
                harmony_ui_updated_at = hm_cat.updated_at if hm_cat.components else ""
            except Exception:
                pass
        return JSONResponse(
            {
                "storage_dir": str(resolved_dir.resolve()),
                "lan_url": lan_url,
                "total_files": len(files),
                "total_chunks": sum(f.chunk_count for f in files),
                "kbs": kbs,
                "files": [f.model_dump() for f in files],
                "gitlab_enabled": gitlab_enabled,
                "gitlab_projects": gitlab_projects,
                "wiki_enabled": wiki_enabled,
                "wiki_page_count": wiki_page_count,
                "ui_components_enabled": ui_components_enabled,
                "ui_component_count": ui_component_count,
                "ui_components_updated_at": ui_components_updated_at,
                "harmony_ui_enabled": harmony_ui_enabled,
                "harmony_ui_component_count": harmony_ui_component_count,
                "harmony_ui_updated_at": harmony_ui_updated_at,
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
            code_search_count = 0
            code_read_count = 0
            wiki_count = 0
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
                                elif name in ("gitlab_search_code", "gitlab_list_tree", "gitlab_recent_commits"):
                                    code_search_count += 1
                                elif name in ("gitlab_read_file", "gitlab_commit_diff"):
                                    code_read_count += 1
                                elif name.startswith("wiki_"):
                                    wiki_count += 1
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
                                    search_count,
                                    read_count,
                                    other_count,
                                    done=False,
                                    code_search_count=code_search_count,
                                    code_read_count=code_read_count,
                                    wiki_count=wiki_count,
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
                        search_count,
                        read_count,
                        other_count,
                        done=True,
                        code_search_count=code_search_count,
                        code_read_count=code_read_count,
                        wiki_count=wiki_count,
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

    async def api_refresh_repo_map(request: Request) -> JSONResponse:
        try:
            body = await request.json() if (await request.body()) else {}
        except Exception:
            body = {}
        repo = str(body.get("repo") or "").strip()
        kb_id = str(body.get("kb_id") or "repo_maps").strip() or "repo_maps"
        use_llm = bool(body.get("use_llm", True))

        def _do_refresh() -> dict[str, Any]:
            try:
                from langgraph_py.gitlab_code import GitLabReadOnlyClient, generate_repo_map
            except ImportError as exc:
                raise RuntimeError("未安装独立模块 gitlab_code，无法刷新代码地图") from exc

            def _run_batch(gl: Any) -> list[Any]:
                if repo and repo.lower() != "all":
                    targets = [gl.resolve_project(repo)]
                else:
                    if not gl.allowed_projects:
                        raise PermissionError(
                            "安全白名单未配置（GITLAB_ALLOWED_PROJECTS 为空），默认拒绝访问任意 GitLab 仓库。"
                        )
                    targets = list(gl.allowed_projects)

                outputs: list[Any] = []
                for proj in targets:
                    out_file = None
                    if repo_map_dir is not None:
                        out_file = Path(repo_map_dir) / f"{proj.replace('/', '__')}_code_map.md"
                    outputs.append(generate_repo_map(gl, repo=proj, output_path=out_file, use_llm=use_llm))
                return outputs

            if gitlab_client is not None:
                results = _run_batch(gitlab_client)
            else:
                with GitLabReadOnlyClient() as gl:
                    results = _run_batch(gl)

            warning = ""
            items: list[dict[str, Any]] = []
            for res in results:
                indexed = False
                ingest_action = ""
                if not warning:
                    try:
                        with manager.acquire() as dev_kb:
                            report = dev_kb.kb.add_file(kb_id=kb_id, file_path=res.output_path)
                            indexed = True
                            ingest_action = report.action
                    except Exception as exc:
                        if "Open local milvus failed" in str(exc) or "lock" in str(exc).lower():
                            warning = "代码地图文件已更新，但本地 Milvus 锁被其他服务占用，暂未写入向量索引。"
                        else:
                            raise
                items.append(
                    {
                        "project": res.project,
                        "ref": res.ref,
                        "output_path": res.output_path,
                        "module_count": res.module_count,
                        "route_count": res.route_count,
                        "service_count": res.service_count,
                        "used_llm": res.used_llm,
                        "indexed": indexed,
                        "ingest_action": ingest_action,
                    }
                )

            first = items[0]
            return {
                "count": len(items),
                "projects": [it["project"] for it in items],
                "project": first["project"],
                "ref": first["ref"],
                "output_path": first["output_path"],
                "module_count": sum(it["module_count"] for it in items),
                "route_count": sum(it["route_count"] for it in items),
                "service_count": sum(it["service_count"] for it in items),
                "used_llm": any(it["used_llm"] for it in items),
                "kb_id": kb_id,
                "indexed": all(it["indexed"] for it in items),
                "ingest_action": first["ingest_action"],
                "warning": warning,
                "results": items,
            }

        try:
            data = await asyncio.to_thread(_do_refresh)
            return JSONResponse(data)
        except PermissionError as exc:
            return JSONResponse({"error": str(exc)}, status_code=403)
        except Exception as exc:
            return JSONResponse({"error": f"{type(exc).__name__}: {exc}"}, status_code=500)

    async def api_wiki_pages(_request: Request) -> JSONResponse:
        store = _get_wiki_store()
        if store is None:
            return JSONResponse({"error": "未安装独立模块 llm_wiki"}, status_code=404)
        pages = await asyncio.to_thread(store.list_pages)
        index_md = await asyncio.to_thread(store.read_index)
        return JSONResponse(
            {
                "wiki_dir": str(store.root),
                "total_pages": len(pages),
                "pages": [p.model_dump() for p in pages],
                "index_md": index_md,
            }
        )

    async def api_wiki_page(request: Request) -> JSONResponse:
        store = _get_wiki_store()
        if store is None:
            return JSONResponse({"error": "未安装独立模块 llm_wiki"}, status_code=404)
        page_ref = request.path_params["page_path"].strip()
        found = await asyncio.to_thread(store.read_page, page_ref)
        if found is None:
            return JSONResponse({"error": f"未找到 Wiki 页面: {page_ref}"}, status_code=404)
        rel_path, content = found
        return JSONResponse({"rel_path": rel_path, "content": content})

    async def api_wiki_distill(request: Request) -> JSONResponse:
        store = _get_wiki_store()
        if store is None:
            return JSONResponse({"error": "未安装独立模块 llm_wiki"}, status_code=404)
        try:
            body = await request.json() if (await request.body()) else {}
        except Exception:
            body = {}
        question = str(body.get("question") or "").strip()
        answer = str(body.get("answer") or "").strip()
        category = str(body.get("category") or "auto").strip()
        title = str(body.get("title") or "").strip()
        raw_sources = body.get("sources") or []
        sources = [str(s).strip() for s in raw_sources if str(s).strip()] if isinstance(raw_sources, list) else []
        use_llm = bool(body.get("use_llm", True))
        kb_id = str(body.get("kb_id") or "dev_wiki").strip() or "dev_wiki"

        if not answer:
            return JSONResponse({"error": "回答内容为空，无法沉淀到 Wiki"}, status_code=400)

        def _do_distill() -> dict[str, Any]:
            from langgraph_py.llm_wiki import distill_qa_to_wiki

            res = distill_qa_to_wiki(
                store,
                question=question,
                answer=answer,
                category=category,
                title=title,
                sources=sources,
                use_llm=use_llm,
                llm_fn=wiki_llm_fn,
            )
            indexed = False
            warning = ""
            try:
                with manager.acquire() as dev_kb:
                    dev_kb.kb.add_file(kb_id=kb_id, file_path=res.abs_path)
                    indexed = True
            except Exception as exc:
                if "Open local milvus failed" in str(exc) or "lock" in str(exc).lower():
                    warning = "已写入 Markdown Wiki 文件，但本地 Milvus 锁被其他服务占用，暂未写入向量索引。"
                else:
                    raise

            return {
                **res.model_dump(),
                "kb_id": kb_id,
                "indexed": indexed,
                "warning": warning,
            }

        try:
            data = await asyncio.to_thread(_do_distill)
            return JSONResponse(data)
        except Exception as exc:
            return JSONResponse({"error": f"{type(exc).__name__}: {exc}"}, status_code=500)

    async def api_wiki_lint(request: Request) -> JSONResponse:
        store = _get_wiki_store()
        if store is None:
            return JSONResponse({"error": "未安装独立模块 llm_wiki"}, status_code=404)
        try:
            body = await request.json() if (await request.body()) else {}
        except Exception:
            body = {}
        auto_fix = bool(body.get("auto_fix_index", True))
        use_llm = bool(body.get("use_llm", False))

        def _do_lint() -> dict[str, Any]:
            from langgraph_py.llm_wiki import lint_wiki

            report = lint_wiki(store, auto_fix_index=auto_fix, use_llm=use_llm, llm_fn=wiki_llm_fn)
            return {
                **report.model_dump(),
                "markdown": report.to_markdown(),
            }

        try:
            data = await asyncio.to_thread(_do_lint)
            return JSONResponse(data)
        except Exception as exc:
            return JSONResponse({"error": f"{type(exc).__name__}: {exc}"}, status_code=500)

    async def _serve_catalog_for_store(store: Any | None, *, asset_prefix: str, platform_label: str) -> JSONResponse:
        if store is None:
            return JSONResponse({"error": f"未安装独立模块 ui_components ({platform_label})"}, status_code=404)
        catalog = await asyncio.to_thread(store.load_catalog)
        items = []
        for c in catalog.components:
            reps = c.representative_screenshots(limit=2)
            items.append(
                {
                    "component_id": c.component_id,
                    "platform": c.platform,
                    "section": c.section,
                    "section_label": c.section_label,
                    "category": c.category,
                    "slug": c.slug,
                    "name": c.name,
                    "display_title": c.display_title,
                    "package_name": c.package_name,
                    "import_statement": c.import_statement,
                    "doc_url": c.doc_url,
                    "overview": c.overview,
                    "visual_summary": c.visual_summary,
                    "ui_synonyms": c.ui_synonyms,
                    "is_overlay": c.is_overlay,
                    "props_count": len(c.props),
                    "demos_count": len(c.demos),
                    "screenshots_count": len(c.screenshots),
                    "preview_urls": [f"{asset_prefix}/{s.rel_path}" for s in reps],
                }
            )
        return JSONResponse(
            {
                "platform": store.platform,
                "base_url": catalog.base_url,
                "sections": catalog.sections,
                "updated_at": catalog.updated_at,
                "vision_model": catalog.vision_model,
                "total_components": len(items),
                "components": items,
            }
        )

    async def _serve_component_detail_for_store(
        store: Any | None,
        comp_ref: str,
        *,
        asset_prefix: str,
        platform_label: str,
    ) -> JSONResponse:
        if store is None:
            return JSONResponse({"error": f"未安装独立模块 ui_components ({platform_label})"}, status_code=404)
        catalog = await asyncio.to_thread(store.load_catalog)
        spec = catalog.get(comp_ref)
        if spec is None:
            return JSONResponse({"error": f"未找到 {platform_label} 组件: {comp_ref}"}, status_code=404)
        from langgraph_py.ui_components import render_component_markdown

        return JSONResponse(
            {
                "platform": store.platform,
                "component": spec.model_dump(),
                "markdown": render_component_markdown(spec),
                "screenshot_urls": [
                    {
                        "screenshot_id": s.screenshot_id,
                        "kind": s.kind,
                        "label": s.label,
                        "url": f"{asset_prefix}/{s.rel_path}",
                    }
                    for s in spec.screenshots
                ],
            }
        )

    def _serve_asset_for_store(store: Any | None, rel_path: str, *, platform_label: str) -> FileResponse | JSONResponse:
        if store is None:
            return JSONResponse({"error": f"未安装独立模块 ui_components ({platform_label})"}, status_code=404)
        abs_path = store.resolve_asset_path(rel_path)
        if abs_path is None:
            return JSONResponse({"error": "资源不存在或路径非法"}, status_code=404)
        return FileResponse(abs_path, headers={"Cache-Control": "public, max-age=3600"})

    async def _handle_match_for_store(
        request: Request,
        *,
        store: Any | None,
        target_platform: str,
        kb_id: str,
        asset_prefix: str,
        turn_prefix: str,
        platform_label: str,
    ) -> JSONResponse:
        if store is None:
            return JSONResponse({"error": f"未安装独立模块 ui_components ({platform_label})"}, status_code=404)

        image_bytes: bytes | None = None
        image_base64: str | None = None
        user_hint = ""
        max_regions = 10
        verify_visual = True
        thread_id = ""

        content_type = (request.headers.get("content-type") or "").lower()
        if "multipart/form-data" in content_type:
            form = await request.form()
            up = form.get("image")
            if up is not None and hasattr(up, "read"):
                image_bytes = await up.read()  # type: ignore[assignment]
            user_hint = str(form.get("user_hint") or "").strip()
            thread_id = _sanitize_thread_id(form.get("thread_id")) if form.get("thread_id") else ""
            try:
                max_regions = int(form.get("max_regions") or 10)
            except Exception:
                max_regions = 10
            verify_visual = str(form.get("verify_visual") or "true").lower() not in ("0", "false", "no")
        else:
            try:
                body = await request.json()
            except Exception:
                return JSONResponse({"error": "请求体必须是合法 JSON 或 multipart/form-data"}, status_code=400)
            image_base64 = str(body.get("image_base64") or "").strip() or None
            user_hint = str(body.get("user_hint") or "").strip()
            thread_id = _sanitize_thread_id(body.get("thread_id")) if body.get("thread_id") else ""
            try:
                max_regions = int(body.get("max_regions") or 10)
            except Exception:
                max_regions = 10
            verify_visual = bool(body.get("verify_visual", True))

        if not image_bytes and not image_base64:
            return JSONResponse({"error": "请上传或粘贴原型截图（image / image_base64）"}, status_code=400)

        def _do_match() -> dict[str, Any]:
            from langgraph_py.ui_components import match_prototype_image

            def _kb_search(query: str, top_k: int) -> list[str]:
                try:
                    with manager.acquire() as dev_kb:
                        res = dev_kb.search(
                            query=query,
                            kb_ids=[kb_id],
                            top_k=top_k,
                            search_mode="hybrid",
                        )
                    cids: list[str] = []
                    for hit in res.hits:
                        src = Path(str(hit.source_id or "")).stem
                        cid = src.replace("__", "/") if "__" in src else src
                        if cid and cid not in cids:
                            cids.append(cid)
                    return cids
                except Exception:
                    return []

            report = match_prototype_image(
                image_bytes=image_bytes,
                image_base64=image_base64,
                store=store,
                platform=target_platform,
                user_hint=user_hint,
                max_regions=max_regions,
                verify_visual=verify_visual,
                kb_search_fn=_kb_search,
                vision_client=ui_vision_client,
            )
            md = report.to_markdown(asset_url_prefix=asset_prefix)
            if thread_id:
                user_q = f"{turn_prefix}{' ' + user_hint if user_hint else ''}"
                summary_label = (
                    f"{platform_label} 原型图识别完成（检测 {report.total_regions} 区域 · "
                    f"可直接复用 {report.direct_reuse_count} · 微调复用 {report.reuse_with_customization_count} · "
                    f"自研 {report.custom_build_count}）"
                )
                try:
                    memory_store.append_rag_turn(
                        thread_id=thread_id,
                        question=user_q,
                        answer=md,
                        sources=[],
                        tool_summary=summary_label,
                    )
                except Exception:
                    pass
            return {
                "report": report.model_dump(),
                "markdown": md,
                "asset_prefix": asset_prefix,
            }

        try:
            data = await asyncio.to_thread(_do_match)
            return JSONResponse(data)
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        except Exception as exc:
            return JSONResponse({"error": f"{type(exc).__name__}: {exc}"}, status_code=500)

    # ── H5 React 组件库独立 API（/api/ui-components/*）──

    async def api_ui_catalog(_request: Request) -> JSONResponse:
        return await _serve_catalog_for_store(
            _get_ui_store(),
            asset_prefix="/api/ui-components/asset",
            platform_label="H5 React",
        )

    async def api_ui_component_detail(request: Request) -> JSONResponse:
        return await _serve_component_detail_for_store(
            _get_ui_store(),
            request.path_params["component_id"].strip(),
            asset_prefix="/api/ui-components/asset",
            platform_label="H5 React",
        )

    async def api_ui_asset(request: Request) -> FileResponse | JSONResponse:
        return _serve_asset_for_store(
            _get_ui_store(),
            request.path_params["asset_path"].strip(),
            platform_label="H5 React",
        )

    async def api_ui_sync(request: Request) -> JSONResponse:
        ui_store = _get_ui_store()
        if ui_store is None:
            return JSONResponse({"error": "未安装独立模块 ui_components (H5 React)"}, status_code=404)
        try:
            body = await request.json() if (await request.body()) else {}
        except Exception:
            body = {}
        sections = body.get("sections") or ["react-components", "react-my"]
        if isinstance(sections, str):
            sections = [s.strip() for s in sections.replace("，", ",").split(",") if s.strip()]
        enable_vision = bool(body.get("enable_vision_caption", True))

        def _do_ui_sync() -> dict[str, Any]:
            from langgraph_py.ui_components import (
                DEFAULT_UI_COMPONENTS_KB_ID,
                HARMONY_SECTIONS,
                crawl_component_site,
            )

            lock_warn = {"msg": ""}

            def _index_md(md_path: Path) -> None:
                if lock_warn["msg"]:
                    return
                try:
                    with manager.acquire() as dev_kb:
                        dev_kb.kb.add_file(kb_id=DEFAULT_UI_COMPONENTS_KB_ID, file_path=md_path)
                except Exception as exc:
                    if "Open local milvus failed" in str(exc) or "lock" in str(exc).lower():
                        lock_warn["msg"] = "H5 组件文档与截图已更新，但本地 Milvus 锁被其他服务占用，暂未写入向量索引。"
                    else:
                        raise

            react_secs = [s for s in sections if s not in HARMONY_SECTIONS] or ["react-components", "react-my"]
            rep = crawl_component_site(
                store=ui_store,
                sections=react_secs,
                enable_vision_caption=enable_vision,
                on_markdown_written=_index_md,
            )
            return {
                **rep.model_dump(),
                "summary": rep.summary(),
                "warning": lock_warn["msg"],
            }

        try:
            data = await asyncio.to_thread(_do_ui_sync)
            return JSONResponse(data)
        except Exception as exc:
            return JSONResponse({"error": f"{type(exc).__name__}: {exc}"}, status_code=500)

    async def api_ui_match(request: Request) -> JSONResponse:
        from langgraph_py.ui_components import DEFAULT_UI_COMPONENTS_KB_ID

        return await _handle_match_for_store(
            request,
            store=_get_ui_store(),
            target_platform="react",
            kb_id=DEFAULT_UI_COMPONENTS_KB_ID,
            asset_prefix="/api/ui-components/asset",
            turn_prefix="[H5 原型图识别]",
            platform_label="🌐 H5 React",
        )

    # ── HarmonyOS 鸿蒙原生组件库独立 API（/api/harmony-ui/*）──

    async def api_harmony_ui_catalog(_request: Request) -> JSONResponse:
        return await _serve_catalog_for_store(
            _get_harmony_ui_store(),
            asset_prefix="/api/harmony-ui/asset",
            platform_label="鸿蒙原生",
        )

    async def api_harmony_ui_component_detail(request: Request) -> JSONResponse:
        return await _serve_component_detail_for_store(
            _get_harmony_ui_store(),
            request.path_params["component_id"].strip(),
            asset_prefix="/api/harmony-ui/asset",
            platform_label="鸿蒙原生",
        )

    async def api_harmony_ui_asset(request: Request) -> FileResponse | JSONResponse:
        return _serve_asset_for_store(
            _get_harmony_ui_store(),
            request.path_params["asset_path"].strip(),
            platform_label="鸿蒙原生",
        )

    async def api_harmony_ui_sync(request: Request) -> JSONResponse:
        hm_store = _get_harmony_ui_store()
        if hm_store is None:
            return JSONResponse({"error": "未安装独立模块 ui_components (鸿蒙原生)"}, status_code=404)
        try:
            body = await request.json() if (await request.body()) else {}
        except Exception:
            body = {}
        enable_vision = bool(body.get("enable_vision_caption", True))
        only_slugs = body.get("only_slugs") or None
        if isinstance(only_slugs, str):
            only_slugs = [s.strip() for s in only_slugs.replace("，", ",").split(",") if s.strip()]

        def _do_harmony_sync() -> dict[str, Any]:
            from langgraph_py.ui_components import (
                DEFAULT_HARMONY_UI_COMPONENTS_KB_ID,
                sync_harmony_ui_components,
            )

            lock_warn = {"msg": ""}

            def _index_md(md_path: Path) -> None:
                if lock_warn["msg"]:
                    return
                try:
                    with manager.acquire() as dev_kb:
                        dev_kb.kb.add_file(kb_id=DEFAULT_HARMONY_UI_COMPONENTS_KB_ID, file_path=md_path)
                except Exception as exc:
                    if "Open local milvus failed" in str(exc) or "lock" in str(exc).lower():
                        lock_warn["msg"] = "鸿蒙组件文档与截图已更新，但本地 Milvus 锁被其他服务占用，暂未写入向量索引。"
                    else:
                        raise

            rep = sync_harmony_ui_components(
                store=hm_store,
                only_slugs=only_slugs,
                capture_from_device=False,
                enable_vision_caption=enable_vision,
                on_markdown_written=_index_md,
            )
            return {
                **rep.model_dump(),
                "summary": rep.summary(),
                "warning": lock_warn["msg"],
            }

        try:
            data = await asyncio.to_thread(_do_harmony_sync)
            return JSONResponse(data)
        except Exception as exc:
            return JSONResponse({"error": f"{type(exc).__name__}: {exc}"}, status_code=500)

    async def api_harmony_ui_match(request: Request) -> JSONResponse:
        from langgraph_py.ui_components import DEFAULT_HARMONY_UI_COMPONENTS_KB_ID

        return await _handle_match_for_store(
            request,
            store=_get_harmony_ui_store(),
            target_platform="harmony",
            kb_id=DEFAULT_HARMONY_UI_COMPONENTS_KB_ID,
            asset_prefix="/api/harmony-ui/asset",
            turn_prefix="[鸿蒙原型图识别]",
            platform_label="📱 鸿蒙原生",
        )

    routes = [
        Route("/", index, methods=["GET"]),
        Route("/api/info", api_info, methods=["GET"]),
        Route("/api/doc/{doc_id:path}", api_doc, methods=["GET"]),
        Route("/api/sync", api_sync, methods=["POST"]),
        Route("/api/repo-map/refresh", api_refresh_repo_map, methods=["POST"]),
        Route("/api/wiki/pages", api_wiki_pages, methods=["GET"]),
        Route("/api/wiki/page/{page_path:path}", api_wiki_page, methods=["GET"]),
        Route("/api/wiki/distill", api_wiki_distill, methods=["POST"]),
        Route("/api/wiki/lint", api_wiki_lint, methods=["POST"]),
        Route("/api/ui-components/catalog", api_ui_catalog, methods=["GET"]),
        Route("/api/ui-components/component/{component_id:path}", api_ui_component_detail, methods=["GET"]),
        Route("/api/ui-components/asset/{asset_path:path}", api_ui_asset, methods=["GET"]),
        Route("/api/ui-components/sync", api_ui_sync, methods=["POST"]),
        Route("/api/ui-components/match", api_ui_match, methods=["POST"]),
        Route("/api/harmony-ui/catalog", api_harmony_ui_catalog, methods=["GET"]),
        Route("/api/harmony-ui/component/{component_id:path}", api_harmony_ui_component_detail, methods=["GET"]),
        Route("/api/harmony-ui/asset/{asset_path:path}", api_harmony_ui_asset, methods=["GET"]),
        Route("/api/harmony-ui/sync", api_harmony_ui_sync, methods=["POST"]),
        Route("/api/harmony-ui/match", api_harmony_ui_match, methods=["POST"]),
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
