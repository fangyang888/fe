"""独立可运行的 GitLab 只读排障 MCP Server（剥离出主仓库后自带服务入口）。

启动方式：
    # 本机 stdio 模式
    uv run python -m langgraph_py.gitlab_code.mcp_server

    # 局域网 Streamable HTTP 模式（默认端口 8766，不与 dev_kb 的 8765 冲突）
    uv run python -m langgraph_py.gitlab_code.mcp_server --transport streamable-http --port 8766
"""

from __future__ import annotations

import argparse
from typing import Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from .client import GitLabReadOnlyClient
from .tools import register_gitlab_mcp_tools


def create_gitlab_code_mcp_server(
    client: GitLabReadOnlyClient | None = None,
    host: str = "127.0.0.1",
    port: int = 8766,
    stateless_http: bool = True,
) -> FastMCP:
    """构建独立的 GitLab 只读代码排障 FastMCP 服务（严格白名单、0 本地代码落盘）。"""
    security = (
        TransportSecuritySettings(enable_dns_rebinding_protection=False)
        if host not in ("127.0.0.1", "localhost", "::1")
        else None
    )
    mcp = FastMCP(
        "gitlab-code",
        instructions="GitLab 只读代码排障服务（严格仓库白名单、0 本地代码落盘，支持搜代码/读行号/列目录/查提交与 Diff）。",
        host=host,
        port=port,
        stateless_http=stateless_http,
        transport_security=security,
    )
    register_gitlab_mcp_tools(mcp, client=client)
    return mcp


def main() -> None:
    parser = argparse.ArgumentParser(description="启动独立的 GitLab 只读排障 MCP Server")
    parser.add_argument(
        "--transport",
        choices=("stdio", "streamable-http", "sse"),
        default="stdio",
    )
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()

    transport: Literal["stdio", "streamable-http", "sse"] = args.transport
    is_http = transport in ("streamable-http", "sse")
    host = args.host or ("0.0.0.0" if is_http else "127.0.0.1")

    server = create_gitlab_code_mcp_server(host=host, port=args.port)
    if is_http:
        path = "/mcp" if transport == "streamable-http" else "/sse"
        print(f"🚀 gitlab-code MCP 服务端已启动 ({transport}) -> http://{host}:{args.port}{path}", flush=True)
    server.run(transport=transport)


if __name__ == "__main__":
    main()
