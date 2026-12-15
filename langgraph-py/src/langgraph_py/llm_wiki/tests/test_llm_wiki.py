"""独立离线单测：验证 llm_wiki 存储、Distill 问答沉淀、单篇编译、Lint 巡检、路径安全与独立 MCP（0 网络、0 费用）。"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import tempfile

from langgraph_py.llm_wiki import (
    WIKI_TOOL_NAMES,
    WikiStore,
    create_llm_wiki_mcp_server,
    create_wiki_langchain_tools,
    distill_qa_to_wiki,
    ingest_markdown_to_wiki,
    lint_wiki,
)


def test_store_distill_ingest_lint_and_security() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        base = Path(tmpdir)
        wiki_dir = base / "wiki"
        store = WikiStore(wiki_dir=wiki_dir)

        # 1) 初始化自动生成 index.md 与 log.md
        assert (wiki_dir / "index.md").exists()
        assert (wiki_dir / "log.md").exists()

        # 2) 路径穿越防护
        for bad in ("../secret.md", "/etc/passwd", "topics/../../evil.md"):
            try:
                store._safe_resolve(bad)
                raise AssertionError(f"应拦截非法路径: {bad}")
            except ValueError:
                pass

        # 3) 用 Fake LLM 验证 Distill 自动分类 + 双链 + index/log 联动
        def _fake_llm(_sys: str, _usr: str) -> str:
            return json.dumps(
                {
                    "title": "宝宝辅食接口空指针排查",
                    "category": "troubleshooting",
                    "summary": "routes/baby-food.js 缺少 id 判空导致 500 报错",
                    "tags": ["node-tools", "baby-food"],
                    "body_markdown": "## 现象\n\n请求 `/foods/detail` 返回 500。\n\n## 根因\n\n`routes/baby-food.js` 第 42 行未对 `req.query.id` 判空。",
                },
                ensure_ascii=False,
            )

        r1 = distill_qa_to_wiki(
            store,
            question="foods/detail 500 报错怎么回事？",
            answer="排查发现 routes/baby-food.js L42 未判空。",
            sources=["h5/node-tools:routes/baby-food.js"],
            use_llm=True,
            llm_fn=_fake_llm,
        )
        assert r1.used_llm is True
        assert r1.category == "troubleshooting"
        assert r1.action == "added"
        assert Path(r1.abs_path).exists()
        assert r1.rel_path in store.read_index()
        assert "DISTILL" in store.read_log()

        # 4) 确定性 0 费用模板兜底（use_llm=False）+ 单篇本地 Markdown 编译
        raw_note = base / "uri_guide.md"
        raw_note.write_text("# 客户端 URI 封装指南\n\n统一通过 `callNative` 封装 Promise。\n", encoding="utf-8")
        r2 = ingest_markdown_to_wiki(store, source_path=raw_note, category="topics", use_llm=False)
        assert r2.used_llm is False
        assert r2.category == "topics"
        assert len(store.list_pages()) == 2

        # 5) 构造断链、孤儿页、超期排障页，验证 Lint 全部精准检出且 auto_fix_index 自动修复
        broken_page = wiki_dir / "troubleshooting" / "old_broken.md"
        broken_page.write_text(
            "---\ntitle: 旧版登录超时\ncategory: troubleshooting\nupdated_at: 2024-01-01 10:00\n---\n\n"
            "# 旧版登录超时\n\n参考 [[not-exist-page]]。\n",
            encoding="utf-8",
        )
        rep = lint_wiki(store, stale_days=90, auto_fix_index=False)
        kinds = {i.kind for i in rep.issues}
        assert "orphan_page" in kinds
        assert "broken_link" in kinds
        assert "stale_case" in kinds

        rep_fixed = lint_wiki(store, stale_days=90, auto_fix_index=True)
        assert rep_fixed.index_rebuilt is True
        assert "troubleshooting/old_broken.md" in store.read_index()


def test_tools_and_standalone_mcp() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        wiki_dir = Path(tmpdir) / "wiki"
        saved_paths: list[Path] = []
        lc_tools = {
            t.name: t
            for t in create_wiki_langchain_tools(wiki_dir=wiki_dir, on_saved=saved_paths.append)
        }
        assert set(WIKI_TOOL_NAMES) == set(lc_tools.keys())

        save_msg = lc_tools["wiki_save_note"].invoke(
            {
                "title": "柚币兑换回调超时复盘",
                "content": "## 根因\n\n`h5/nodejs-user` 中 `/coin` 代理超时未配置重试。",
                "category": "troubleshooting",
                "summary": "nodejs-user 柚币代理超时排查",
                "tags": "nodejs-user,coin",
            }
        )
        assert "✅" in save_msg
        assert len(saved_paths) == 1 and saved_paths[0].exists()

        idx_text = lc_tools["wiki_read_index"].invoke({})
        assert "柚币兑换回调超时复盘" in idx_text

        page_text = lc_tools["wiki_read_page"].invoke({"page_path": "柚币兑换回调超时复盘"})
        assert "代理超时" in page_text

        lint_text = lc_tools["wiki_lint"].invoke({"auto_fix_index": False})
        assert "结构健康" in lint_text

        # 独立 MCP Server 端到端验证
        mcp = create_llm_wiki_mcp_server(wiki_dir=wiki_dir)

        async def _verify_mcp() -> None:
            tools = await mcp.list_tools()
            assert set(WIKI_TOOL_NAMES) <= {t.name for t in tools}
            _, res = await mcp.call_tool("wiki_read_index", {})
            assert "柚币兑换回调超时复盘" in str(res)

        asyncio.run(_verify_mcp())


if __name__ == "__main__":
    test_store_distill_ingest_lint_and_security()
    test_tools_and_standalone_mcp()
    print("✅ test_llm_wiki 全部断言通过！")
