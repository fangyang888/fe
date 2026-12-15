"""独立可运行的 LLM Wiki MCP Server（剥离出主仓库后自带服务入口）。

启动方式：
    # 本机 stdio 模式
    uv run python -m langgraph_py.llm_wiki.mcp_server

    # 局域网 Streamable HTTP 模式（默认端口 8767，不与 dev_kb 8765 / gitlab_code 8766 冲突）
    uv run python -m langgraph_py.llm_wiki.mcp_server --transport streamable-http --port 8767
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from .store import WikiStore
from .tools import register_wiki_mcp_tools


def create_llm_wiki_mcp_server(
    wiki_dir: str | Path | None = None,
    host: str = "127.0.0.1",
    port: int = 8767,
    stateless_http: bool = True,
) -> FastMCP:
    """构建独立的 LLM Wiki FastMCP 服务。"""
    store = WikiStore(wiki_dir=wiki_dir)
    security = (
        TransportSecuritySettings(enable_dns_rebinding_protection=False)
        if host not in ("127.0.0.1", "localhost", "::1")
        else None
    )
    mcp = FastMCP(
        "llm-wiki",
        instructions="团队研发 LLM Wiki 服务（总目录导航 / 排障复盘沉淀 / 业务专题维护 / 结构巡检）。",
        host=host,
        port=port,
        stateless_http=stateless_http,
        transport_security=security,
    )
    register_wiki_mcp_tools(mcp, store=store)
    return mcp


def main() -> None:
    parser = argparse.ArgumentParser(description="启动独立的 LLM Wiki MCP Server")
    parser.add_argument(
        "--transport",
        choices=("stdio", "streamable-http", "sse"),
        default="stdio",
    )
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=8767)
    parser.add_argument("--wiki-dir", default=None, help="Wiki 目录（默认 data/llm_wiki_data）")
    args = parser.parse_args()

    transport: Literal["stdio", "streamable-http", "sse"] = args.transport
    is_http = transport in ("streamable-http", "sse")
    host = args.host or ("0.0.0.0" if is_http else "127.0.0.1")

    server = create_llm_wiki_mcp_server(wiki_dir=args.wiki_dir, host=host, port=args.port)
    if is_http:
        path = "/mcp" if transport == "streamable-http" else "/sse"
        print(f"🚀 llm-wiki MCP 服务端已启动 ({transport}) -> http://{host}:{args.port}{path}", flush=True)
    server.run(transport=transport)


if __name__ == "__main__":
    main()
