"""独立离线单测：验证 gitlab_code 强白名单拦截、5 个只读工具、零落盘 Code 地图生成与独立 MCP（0 网络、0 费用）。"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import tempfile
from urllib.parse import unquote

import httpx

from langgraph_py.gitlab_code import (
    GITLAB_TOOL_NAMES,
    GitLabReadOnlyClient,
    create_gitlab_code_mcp_server,
    create_gitlab_langchain_tools,
    generate_repo_map,
    parse_gitlab_reference,
)


def _build_mock_transport(called_urls: list[str]) -> httpx.MockTransport:
    files: dict[str, str] = {
        "package.json": json.dumps(
            {
                "name": "node-tools",
                "scripts": {"start": "nodemon bin/www", "build": "node ./tools/build"},
            }
        ),
        "app.js": 'app.use(proxy("/data-api", { target: config.dataApi, changeOrigin: true }));',
        "routes/index.js": (
            'const babyFood = require("./baby-food");\n'
            'router.use("/baby-food", babyFood);\n'
        ),
        "routes/baby-food.js": "\n".join(f"const line{i} = {i};" for i in range(1, 61)),
        "AGENTS.md": "- `skills/generate-uri-bridge/SKILL.md`：生成客户端 JSBridge 协议代码。\n",
        "modules/baby-food/package.json": json.dumps(
            {
                "name": "baby-food",
                "description": "宝宝辅食查询工具",
                "dependencies": {"react": "^18.0.0", "typescript": "^5.0.0"},
            }
        ),
    }

    def handler(request: httpx.Request) -> httpx.Response:
        called_urls.append(str(request.url))
        path = request.url.raw_path.decode("utf-8").split("?", 1)[0]
        params = dict(request.url.params)

        if path == "/api/v4/projects/h5%2Fnode-tools":
            return httpx.Response(
                200,
                json={
                    "path_with_namespace": "h5/node-tools",
                    "default_branch": "master",
                    "description": "新版小工具代码仓库",
                    "web_url": "https://gitlab.meiyou.com/h5/node-tools",
                },
            )

        if path == "/api/v4/projects/h5%2Fnode-tools/repository/tree":
            sub = params.get("path", "")
            if sub == "":
                items = [
                    {"type": "tree", "name": "modules", "path": "modules"},
                    {"type": "tree", "name": "routes", "path": "routes"},
                    {"type": "tree", "name": "services", "path": "services"},
                    {"type": "blob", "name": "app.js", "path": "app.js"},
                    {"type": "blob", "name": "package.json", "path": "package.json"},
                    {"type": "blob", "name": "AGENTS.md", "path": "AGENTS.md"},
                ]
            elif sub == "routes":
                items = [
                    {"type": "blob", "name": "index.js", "path": "routes/index.js"},
                    {"type": "blob", "name": "baby-food.js", "path": "routes/baby-food.js"},
                ]
            elif sub == "services":
                items = [{"type": "blob", "name": "error.js", "path": "services/error.js"}]
            elif sub == "modules":
                items = [{"type": "tree", "name": "baby-food", "path": "modules/baby-food"}]
            elif sub == "modules/baby-food/src":
                items = [{"type": "blob", "name": "index.tsx", "path": "modules/baby-food/src/index.tsx"}]
            else:
                items = []
            return httpx.Response(200, json=items)

        prefix = "/api/v4/projects/h5%2Fnode-tools/repository/files/"
        if path.startswith(prefix) and path.endswith("/raw"):
            fp = unquote(path[len(prefix) : -len("/raw")])
            if fp in files:
                return httpx.Response(200, text=files[fp])
            return httpx.Response(404, text="Not Found")

        if path == "/api/v4/projects/h5%2Fnode-tools/search":
            return httpx.Response(
                200,
                json=[
                    {
                        "path": "routes/baby-food.js",
                        "ref": params.get("ref", "master"),
                        "startline": 12,
                        "data": "const line12 = 12;",
                    },
                    {
                        "path": "modules/baby-food/src/index.tsx",
                        "ref": params.get("ref", "master"),
                        "startline": 5,
                        "data": "export function getBabyFood() {}",
                    },
                ],
            )

        if path == "/api/v4/projects/h5%2Fnode-tools/repository/commits":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "abc1234567890",
                        "short_id": "abc12345",
                        "title": "fix(baby-food): 修复辅食空指针",
                        "author_name": "dev",
                        "committed_date": "2026-12-15T10:00:00+08:00",
                    }
                ],
            )

        if path == "/api/v4/projects/h5%2Fnode-tools/repository/commits/abc12345/diff":
            return httpx.Response(
                200,
                json=[
                    {
                        "old_path": "package-lock.json",
                        "new_path": "package-lock.json",
                        "diff": "+noisy lockfile diff",
                    },
                    {
                        "old_path": "routes/baby-food.js",
                        "new_path": "routes/baby-food.js",
                        "diff": "@@ -10,1 +10,2 @@\n+if (!req.query.id) return;",
                    },
                ],
            )

        return httpx.Response(404, text=f"unexpected path: {path}")

    return httpx.MockTransport(handler)


def test_url_parsing_and_strict_allowlist() -> None:
    ref = parse_gitlab_reference(
        "https://gitlab.meiyou.com/h5/node-tools/-/blob/release-1/routes/baby-food.js#L20-L35",
        base_url="https://gitlab.meiyou.com",
    )
    assert ref.project == "h5/node-tools"
    assert ref.ref == "release-1"
    assert ref.file_path == "routes/baby-food.js"
    assert ref.start_line == 20 and ref.end_line == 35

    api_ref = parse_gitlab_reference(
        "https://gitlab.meiyou.com/api/v4/projects/h5%2Fnode-tools",
        base_url="https://gitlab.meiyou.com",
    )
    assert api_ref.project == "h5/node-tools"

    called: list[str] = []
    # Fail-Closed：白名单为空时拒绝一切访问且 0 HTTP 请求
    empty_client = GitLabReadOnlyClient(
        base_url="https://gitlab.meiyou.com",
        token="fake-token",
        allowed_projects=[],
        http_client=httpx.Client(transport=_build_mock_transport(called)),
    )
    try:
        empty_client.get_project_info("h5/node-tools")
        raise AssertionError("空白名单必须拒绝访问")
    except PermissionError:
        assert not called

    # 单仓白名单：允许多种 URL 格式访问 h5/node-tools，拦截其他任意仓库且 0 HTTP 请求
    client = GitLabReadOnlyClient(
        base_url="https://gitlab.meiyou.com",
        token="fake-token",
        allowed_projects="h5/node-tools",
        http_client=httpx.Client(transport=_build_mock_transport(called)),
    )
    assert client.resolve_project("") == "h5/node-tools"
    assert client.resolve_project("https://gitlab.meiyou.com/h5/node-tools") == "h5/node-tools"
    assert client.resolve_project("https://gitlab.meiyou.com/api/v4/projects/h5%2Fnode-tools") == "h5/node-tools"
    assert client.resolve_project("git@gitlab.meiyou.com:h5/node-tools.git") == "h5/node-tools"

    for forbidden in (
        "h5/other-repo",
        "https://gitlab.meiyou.com/backend/payment",
        "https://evil.example.com/h5/node-tools",
    ):
        try:
            client.resolve_project(forbidden)
            raise AssertionError(f"应拦截非白名单仓库: {forbidden}")
        except PermissionError:
            pass
    assert not called


def test_readonly_operations_repo_map_tools_and_mcp() -> None:
    called: list[str] = []
    http_client = httpx.Client(transport=_build_mock_transport(called))
    client = GitLabReadOnlyClient(
        base_url="https://gitlab.meiyou.com",
        token="fake-token",
        allowed_projects=["h5/node-tools"],
        http_client=http_client,
    )

    try:
        # 1) 搜索（带 path_prefix 过滤）
        hits = client.search_code("baby", path_prefix="modules/baby-food")
        assert len(hits) == 1 and hits[0]["path"] == "modules/baby-food/src/index.tsx"

        # 2) 按完整 blob URL + 行号精准读文件
        f = client.read_file("https://gitlab.meiyou.com/h5/node-tools/-/blob/master/routes/baby-food.js#L25")
        assert f["file_path"] == "routes/baby-food.js"
        assert f["start_line"] == 10 and f["end_line"] == 60
        assert "25 | const line25 = 25;" in f["content"]

        # 3) Diff 自动过滤 package-lock.json
        diffs = client.commit_diff("abc12345")
        assert len(diffs) == 1 and diffs[0]["new_path"] == "routes/baby-food.js"

        # 4) 零落盘生成飞书 Code 地图（纯静态 0 费用）
        with tempfile.TemporaryDirectory() as tmpdir:
            out_md = Path(tmpdir) / "map.md"
            res = generate_repo_map(client, output_path=out_md, use_llm=False)
            assert out_md.exists()
            assert res.project == "h5/node-tools"
            assert res.module_count == 1 and res.route_count == 2 and res.service_count == 1
            assert "/data-api" in res.markdown
            assert "/baby-food" in res.markdown
            assert "宝宝辅食查询工具" in res.markdown
            assert "skills/generate-uri-bridge/SKILL.md" in res.markdown

        # 5) LangChain 工具集（含越权仓库软拦截提示）
        lc_tools = {t.name: t for t in create_gitlab_langchain_tools(client=client)}
        assert set(GITLAB_TOOL_NAMES) == set(lc_tools.keys())
        blocked_msg = lc_tools["gitlab_search_code"].invoke({"query": "test", "repo": "h5/forbidden"})
        assert "安全白名单拦截" in blocked_msg
        ok_msg = lc_tools["gitlab_recent_commits"].invoke({"file_path": "routes/baby-food.js"})
        assert "abc12345" in ok_msg

        # 6) 独立 MCP Server 端到端验证
        mcp = create_gitlab_code_mcp_server(client=client)

        async def _check_mcp() -> None:
            tools = await mcp.list_tools()
            assert set(GITLAB_TOOL_NAMES) <= {t.name for t in tools}
            _, r = await mcp.call_tool("gitlab_commit_diff", {"commit_sha": "abc12345"})
            assert "routes/baby-food.js" in str(r)

        asyncio.run(_check_mcp())
    finally:
        http_client.close()


if __name__ == "__main__":
    test_url_parsing_and_strict_allowlist()
    test_readonly_operations_repo_map_tools_and_mcp()
    print("✅ test_gitlab_code 全部断言通过！")
