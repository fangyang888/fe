"""离线自动化测试：验证 dev_kb 飞书同步、本地笔记同步、跨库检索与 OSS 预留接口（0 网络与 API 费用）。"""

from __future__ import annotations

import hashlib
import math
from pathlib import Path
import tempfile
from typing import Any

from langgraph_py.dev_kb import (
    DevKBConfig,
    DevKnowledgeBase,
    KBSourceConfig,
    SourceType,
    create_dev_kb_mcp_server,
    create_dev_kb_web_app,
    load_dev_kb_config,
    save_dev_kb_config,
)
from langgraph_py.doc_chunking import KnowledgeBaseManager, MarkdownParser


class _FakeEmbedder:
    def __init__(self) -> None:
        self.last_cache_hits = 0
        self.last_api_embedded = 0

    def _vec(self, text: str) -> list[float]:
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        raw = [(b / 127.5) - 1.0 for b in digest[:24]]
        norm = math.sqrt(sum(v * v for v in raw)) or 1.0
        return [v / norm for v in raw]

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        self.last_api_embedded = len(texts)
        return [self._vec(t) for t in texts]

    def embed_query(self, query: str) -> list[float]:
        return self._vec(query)


class _FakeFeishuClient:
    """模拟飞书知识空间 API（支持 list_spaces / list_wiki_nodes / get_document_blocks）。"""

    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True

    def list_spaces(self) -> list[dict[str, Any]]:
        return [{"space_id": "sp_company_001", "name": "公司研发知识库"}]

    def list_wiki_nodes(
        self,
        space_id: str,
        parent_node_token: str | None = None,
        recursive: bool = True,
    ) -> list[dict[str, Any]]:
        assert space_id == "sp_company_001"
        return [
            {
                "node_token": "nd_uri_001",
                "obj_token": "doc_uri_001",
                "obj_type": "docx",
                "title": "客户端 URI 协议规范",
                "wiki_path": "研发文档/客户端 URI 协议规范",
                "obj_edit_time": "1733800000",
            }
        ]

    def list_docx_blocks(self, document_id: str) -> list[dict[str, Any]]:
        assert document_id == "doc_uri_001"
        return [
            {
                "block_id": "p_root",
                "block_type": 1,
                "page": {"elements": [{"text_run": {"content": "客户端 URI 协议规范"}}]},
                "children": ["h_1", "para_1"],
            },
            {
                "block_id": "h_1",
                "block_type": 3,
                "heading1": {"elements": [{"text_run": {"content": "获取宝宝月龄协议"}}]},
            },
            {
                "block_id": "para_1",
                "block_type": 2,
                "text": {
                    "elements": [
                        {
                            "text_run": {
                                "content": "调用路径 tools/babyFeed/getBabyMonth，需传入 birthday 和 date 两个字符串参数。"
                            }
                        }
                    ]
                },
            },
        ]


def test_registry_config_and_source_uris() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        cfg = DevKBConfig(
            storage_dir=tmpdir,
            sources=[
                KBSourceConfig(
                    kb_id="company_feishu",
                    source_type=SourceType.FEISHU,
                    space_name="AI_REG",
                    description="公司协议库",
                ),
                KBSourceConfig(
                    kb_id="study_frontend_js",
                    source_type=SourceType.LOCAL,
                    local_path="notes/js",
                ),
                KBSourceConfig(
                    kb_id="company_oss_archive",
                    source_type=SourceType.OSS,
                    oss_bucket="fy-ag",
                    oss_prefix="company/docs/",
                    enabled=False,
                ),
            ],
        )
        saved = save_dev_kb_config(cfg)
        assert saved.exists()

        loaded = load_dev_kb_config(storage_dir=tmpdir)
        assert len(loaded.sources) == 3
        assert loaded.get_source("company_feishu").source_uri() == "feishu://wiki/AI_REG"
        assert loaded.get_source("study_frontend_js").source_uri() == "file://notes/js"
        assert loaded.get_source("company_oss_archive").source_uri() == "oss://fy-ag/company/docs/"


def test_feishu_sync_local_sync_isolation_and_oss_hook() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        base = Path(tmpdir)
        kb_dir = base / "dev_kb_data"
        notes_dir = base / "study_notes"
        notes_dir.mkdir(parents=True, exist_ok=True)
        (notes_dir / "js_closure.md").write_text(
            "# JavaScript 闭包\n\n闭包是指函数能够记住并访问其词法作用域，即使该函数在其词法作用域之外执行。\n",
            encoding="utf-8",
        )

        kb = KnowledgeBaseManager(
            storage_dir=kb_dir,
            parser=MarkdownParser(),
            embedder=_FakeEmbedder(),
        )
        fake_feishu = _FakeFeishuClient()

        try:
            with DevKnowledgeBase(storage_dir=kb_dir, kb=kb, feishu_client=fake_feishu) as dev_kb:
                # 1) 飞书空间列表 + 首次增量同步
                spaces = dev_kb.list_feishu_spaces()
                assert len(spaces) == 1 and spaces[0]["name"] == "公司研发知识库"

                r1 = dev_kb.sync_feishu(kb_id="company_feishu")
                assert r1.added == 1 and r1.skipped == 0 and not r1.failed

                # 2) 二次重复同步应 0 费用跳过
                r2 = dev_kb.sync_feishu(kb_id="company_feishu")
                assert r2.added == 0 and r2.skipped == 1

                # 3) 同一物理池内同步个人编程学习笔记（不同 kb_id 逻辑隔离）
                local_reports = dev_kb.sync_local(kb_id="study_frontend_js", folder_path=notes_dir)
                assert len(local_reports) == 1 and local_reports[0].action == "added"

                # 4) 验证单库精准检索 + 跨库联合检索
                res_company = dev_kb.search("getBabyMonth 参数", kb_id="company_feishu", top_k=3)
                assert res_company.hits and all(h.kb_id == "company_feishu" for h in res_company.hits)
                assert "getBabyMonth" in res_company.assembled_context

                res_study = dev_kb.search("词法作用域 闭包", kb_id="study_frontend_js", top_k=3)
                assert res_study.hits and all(h.kb_id == "study_frontend_js" for h in res_study.hits)

                # 4.5) 验证多库联查 kb_ids=["company_feishu", "study_frontend_js"] 排除第 3 库
                other_dir = base / "other_notes"
                other_dir.mkdir(parents=True, exist_ok=True)
                (other_dir / "secret.md").write_text("# 财务报销\n\n报销 getBabyMonth 测试隔离文档。\n", encoding="utf-8")
                dev_kb.sync_local(kb_id="other_finance", folder_path=other_dir)

                res_multi = dev_kb.search(
                    "getBabyMonth 闭包",
                    kb_ids=["company_feishu", "study_frontend_js"],
                    top_k=5,
                )
                assert res_multi.hits
                assert all(h.kb_id in {"company_feishu", "study_frontend_js"} for h in res_multi.hits)
                assert any(h.kb_id == "company_feishu" for h in res_multi.hits)

                doc = dev_kb.read_document(res_company.hits[0].doc_id)
                assert doc is not None and doc.kb_id == "company_feishu"

                # 5) 验证阿里云 OSS 预留入口返回清晰提示
                oss_src = KBSourceConfig(
                    kb_id="company_oss",
                    source_type=SourceType.OSS,
                    oss_bucket="fy-ag",
                    oss_prefix="company/",
                )
                try:
                    dev_kb.sync_source(oss_src)
                    raise AssertionError("OSS 预留接口应抛出 NotImplementedError")
                except NotImplementedError as exc:
                    assert "oss://fy-ag/company/" in str(exc)
        finally:
            kb.close()

        # 6) 验证 MCP Server（含 persistent_kb 单例 + 线程锁 + 局域网 Host 放行）端到端可调用
        import asyncio
        from concurrent.futures import ThreadPoolExecutor

        from langgraph_py.dev_kb.mcp_server import format_lan_startup_banner

        banner = format_lan_startup_banner("0.0.0.0", 8765, "streamable-http", kb_dir)
        assert "http://" in banner and "/mcp" in banner and '"dev-kb"' in banner

        mcp = create_dev_kb_mcp_server(
            storage_dir=kb_dir,
            kb_kwargs={"parser": MarkdownParser(), "embedder": _FakeEmbedder()},
            host="0.0.0.0",
            port=8765,
            persistent_kb=True,
        )

        async def _verify_mcp() -> None:
            tools = await mcp.list_tools()
            names = {t.name for t in tools}
            assert {"list_dev_kbs", "list_dev_files", "search_dev_kb", "read_dev_doc", "sync_dev_feishu"} <= names

            _, r_kbs = await mcp.call_tool("list_dev_kbs", {})
            assert "company_feishu" in str(r_kbs)

            _, r_search = await mcp.call_tool(
                "search_dev_kb",
                {"query": "getBabyMonth", "kb_ids": "company_feishu,study_frontend_js", "search_mode": "bm25"},
            )
            assert "getBabyMonth" in str(r_search)
            assert "other_finance" not in str(r_search)

        try:
            asyncio.run(_verify_mcp())

            # 并发读写锁验证：多线程同时访问同一单例不报错
            mgr = mcp._dev_kb_manager  # type: ignore[attr-defined]

            def _worker(i: int) -> int:
                with mgr.acquire() as inst:
                    return len(inst.search("getBabyMonth", search_mode="bm25").hits)

            with ThreadPoolExecutor(max_workers=4) as pool:
                counts = list(pool.map(_worker, range(8)))
            assert all(c > 0 for c in counts)
        finally:
            mcp._dev_kb_manager.close()  # type: ignore[attr-defined]


class _FakeAgentLLM:
    """离线模拟带 bind_tools 的 ChatModel，用于验证 SqliteSaver 服务端多轮记忆与窗口裁剪。"""

    def __init__(self) -> None:
        self.seen_calls: list[list[tuple[str, str]]] = []

    def bind_tools(self, _tools: Any) -> "_FakeAgentLLM":
        return self

    def invoke(self, messages: list[Any]) -> Any:
        from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

        recorded: list[tuple[str, str]] = []
        human_texts: list[str] = []
        for m in messages:
            if isinstance(m, SystemMessage):
                recorded.append(("system", str(m.content)))
            elif isinstance(m, HumanMessage):
                recorded.append(("user", str(m.content)))
                human_texts.append(str(m.content))
            elif isinstance(m, AIMessage):
                recorded.append(("assistant", str(m.content)))
        self.seen_calls.append(recorded)
        return AIMessage(content=f"已记住 {len(human_texts)} 条用户提问：{' | '.join(human_texts)}")


class _FakeRAGAnswerer:
    """离线模拟 RAGAnswerer，记录收到的带历史上下文问题并流式输出。"""

    def __init__(self) -> None:
        self.received_questions: list[str] = []

    def stream_answer(self, question: str, retrieval: Any) -> Any:
        self.received_questions.append(question)
        yield f"RAG回答({len(retrieval.hits)}条命中)："
        yield question.splitlines()[-1]


def test_web_app_server_side_memory_and_threads() -> None:
    """验证 Web 后端 SqliteSaver 服务端记忆：多轮续接、跨用户隔离、重启持久化、RAG 共享与删除清理。"""
    import json

    from starlette.testclient import TestClient

    from langgraph_py.dev_kb.agent_graph import _trim_messages_by_turns
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

    # 1) 验证滑动窗口按 HumanMessage 边界裁剪，不拆散 tool_calls + ToolMessage
    raw_msgs = [
        HumanMessage(content="turn-1"),
        AIMessage(content="", tool_calls=[{"id": "c1", "name": "search_dev_kb", "args": {"query": "a"}}]),
        ToolMessage(content="res-1", tool_call_id="c1"),
        AIMessage(content="ans-1"),
        HumanMessage(content="turn-2"),
        AIMessage(content="ans-2"),
        HumanMessage(content="turn-3"),
        AIMessage(content="ans-3"),
    ]
    trimmed = _trim_messages_by_turns(raw_msgs, max_turns=2)
    assert isinstance(trimmed[0], HumanMessage) and trimmed[0].content == "turn-2"
    assert len(trimmed) == 4

    def _parse_sse(text: str) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        for frame in text.split("\n\n"):
            for line in frame.splitlines():
                if line.startswith("data:"):
                    events.append(json.loads(line[5:].strip()))
        return events

    with tempfile.TemporaryDirectory() as tmpdir:
        base = Path(tmpdir)
        kb_dir = base / "dev_kb_data"
        notes_dir = base / "notes"
        notes_dir.mkdir(parents=True, exist_ok=True)
        (notes_dir / "uri.md").write_text(
            "# 宝宝月龄协议\n\n调用路径 `tools/babyFeed/getBabyMonth`，参数为 `birthday` 和 `date`。\n",
            encoding="utf-8",
        )

        # 先灌入一份本地测试文档
        with DevKnowledgeBase(
            storage_dir=kb_dir,
            kb_kwargs={"parser": MarkdownParser(), "embedder": _FakeEmbedder()},
        ) as dev_kb:
            dev_kb.sync_local(kb_id="company_feishu", folder_path=notes_dir)

        fake_llm = _FakeAgentLLM()
        fake_answerer = _FakeRAGAnswerer()
        app1 = create_dev_kb_web_app(
            storage_dir=kb_dir,
            kb_kwargs={
                "parser": MarkdownParser(),
                "embedder": _FakeEmbedder(),
                "answerer": fake_answerer,
            },
            agent_kwargs={"llm": fake_llm, "max_history_turns": 5},
        )

        with TestClient(app1) as client:
            # 2) 验证前端 HTML 已切换为 localStorage thread_id 持久化
            html = client.get("/").text
            assert "dev_kb_thread_id" in html and "localStorage" in html and "/api/threads/" in html

            # 3) Agent 模式同一 thread_id 连续两轮提问（客户端不再传 history）
            r1 = client.post(
                "/api/chat/stream",
                json={"question": "宝宝月龄用哪个协议？", "mode": "agent", "thread_id": "thr_alice"},
            )
            assert r1.status_code == 200
            ev1 = _parse_sse(r1.text)
            assert any(e.get("type") == "thread" and e.get("thread_id") == "thr_alice" for e in ev1)
            ans1 = "".join(e.get("text", "") for e in ev1 if e.get("type") == "delta")
            assert "已记住 1 条用户提问" in ans1

            r2 = client.post(
                "/api/chat/stream",
                json={"question": "参数有哪些？", "mode": "agent", "thread_id": "thr_alice", "kb_id": "company_feishu"},
            )
            assert r2.status_code == 200
            ev2 = _parse_sse(r2.text)
            ans2 = "".join(e.get("text", "") for e in ev2 if e.get("type") == "delta")
            assert "已记住 2 条用户提问" in ans2
            assert "宝宝月龄用哪个协议？" in ans2 and "参数有哪些？" in ans2
            # kb_id 通过 configurable 注入 SystemMessage，不污染 HumanMessage 文本
            assert any("company_feishu" in content for role, content in fake_llm.seen_calls[-1] if role == "system")

            # 4) 不同 thread_id 严格隔离
            r_bob = client.post(
                "/api/chat/stream",
                json={"question": "你好", "mode": "agent", "thread_id": "thr_bob"},
            )
            ans_bob = "".join(e.get("text", "") for e in _parse_sse(r_bob.text) if e.get("type") == "delta")
            assert "已记住 1 条用户提问：你好" in ans_bob

            # 5) 同一 thread_id 切到 RAG 模式，既能吃到前序历史也能写回 SqliteSaver（含 sources）
            r_rag = client.post(
                "/api/chat/stream",
                json={"question": "给个调用示例", "mode": "rag", "thread_id": "thr_alice"},
            )
            assert r_rag.status_code == 200
            ev_rag = _parse_sse(r_rag.text)
            assert any(e.get("type") == "sources" and e.get("sources") for e in ev_rag)
            assert fake_answerer.received_questions and "宝宝月龄用哪个协议？" in fake_answerer.received_questions[-1]

            # 6) 查询线程历史：应包含 2 轮 Agent + 1 轮 RAG 共 6 条消息，且 RAG 回复带 sources
            hist = client.get("/api/threads/thr_alice").json()
            assert hist["thread_id"] == "thr_alice"
            assert len(hist["messages"]) == 6
            assert hist["messages"][0] == {"role": "user", "content": "宝宝月龄用哪个协议？"}
            assert hist["messages"][-1]["role"] == "assistant"
            assert hist["messages"][-1].get("sources")

        # 7) 模拟服务重启：重建全新 Web App 实例（指向同一 storage_dir/chat_memory.db），验证记忆不丢
        fake_llm_2 = _FakeAgentLLM()
        app2 = create_dev_kb_web_app(
            storage_dir=kb_dir,
            kb_kwargs={"parser": MarkdownParser(), "embedder": _FakeEmbedder()},
            agent_kwargs={"llm": fake_llm_2},
        )
        with TestClient(app2) as client2:
            restored = client2.get("/api/threads/thr_alice").json()
            assert len(restored["messages"]) == 6

            # 重启后继续追问，Agent 应看到包含之前 Agent + RAG 在内的全部 4 条用户提问
            r4 = client2.post(
                "/api/chat/stream",
                json={"question": "总结一下", "mode": "agent", "thread_id": "thr_alice"},
            )
            ans4 = "".join(e.get("text", "") for e in _parse_sse(r4.text) if e.get("type") == "delta")
            assert "已记住 4 条用户提问" in ans4 and "给个调用示例" in ans4

            # 8) DELETE /api/threads/{thread_id} 彻底清空，不影响其他同事 thread
            del_res = client2.delete("/api/threads/thr_alice")
            assert del_res.status_code == 200 and del_res.json()["deleted"] is True
            assert client2.get("/api/threads/thr_alice").json()["messages"] == []
            assert len(client2.get("/api/threads/thr_bob").json()["messages"]) == 2


if __name__ == "__main__":
    test_registry_config_and_source_uris()
    test_feishu_sync_local_sync_isolation_and_oss_hook()
    test_web_app_server_side_memory_and_threads()
    print("✅ test_dev_kb 全部断言通过！")
