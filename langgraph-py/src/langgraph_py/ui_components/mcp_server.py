"""独立可运行的 H5 React UI 组件识别 MCP Server（鸿蒙原生请使用 `harmony_mcp_server.py`）。

启动方式：
    # 本机 stdio 模式
    uv run python -m langgraph_py.ui_components.mcp_server

    # 局域网 Streamable HTTP 模式（默认端口 8768；鸿蒙独立服务默认 8769）
    uv run python -m langgraph_py.ui_components.mcp_server --transport streamable-http --port 8768

    # 命令行快速同步 H5 React 组件站或识别 H5 原型图
    uv run python -m langgraph_py.ui_components.mcp_server --sync
    uv run python -m langgraph_py.ui_components.mcp_server --match /path/to/h5_prototype.png
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from .crawler import DEFAULT_SECTIONS, crawl_component_site
from .matcher import match_prototype_image
from .store import ComponentCatalogStore, DEFAULT_DOCS_BASE_URL
from .tools import register_ui_component_mcp_tools


def create_ui_components_mcp_server(
    root_dir: str | Path | None = None,
    host: str = "127.0.0.1",
    port: int = 8768,
    stateless_http: bool = True,
) -> FastMCP:
    """构建独立的 H5 React UI 组件识别 FastMCP 服务。"""
    store = ComponentCatalogStore(root_dir=root_dir, platform="react")
    security = (
        TransportSecuritySettings(enable_dns_rebinding_protection=False)
        if host not in ("127.0.0.1", "localhost", "::1")
        else None
    )
    mcp = FastMCP(
        "ui-components",
        instructions="公司 H5 React 组件库（React Mobile / React MY）检索与 H5 原型图视觉识别服务，不处理鸿蒙原生组件。",
        host=host,
        port=port,
        stateless_http=stateless_http,
        transport_security=security,
    )
    register_ui_component_mcp_tools(mcp, store=store)
    return mcp


def main() -> None:
    parser = argparse.ArgumentParser(description="H5 React UI 组件库抓取与原型图识别 MCP Server / CLI")
    parser.add_argument(
        "--transport",
        choices=("stdio", "streamable-http", "sse"),
        default="stdio",
    )
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=8768)
    parser.add_argument("--root-dir", default=None, help="H5 组件数据目录（默认 data/dev_kb_data/ui_components）")
    parser.add_argument("--sync", action="store_true", help="立即执行一次 H5 React 组件文档站全量抓取（不启动 MCP 服务）")
    parser.add_argument("--no-vision-caption", action="store_true", help="抓取时跳过视觉描述生成")
    parser.add_argument("--match", default=None, help="对指定本地 H5 原型图片执行一次 React 组件复用识别并打印 Markdown 报告")
    parser.add_argument("--hint", default="", help="配合 --match 使用的关注提示")
    args = parser.parse_args()

    store = ComponentCatalogStore(root_dir=args.root_dir, platform="react")

    if args.sync:
        rep = crawl_component_site(
            store=store,
            base_url=DEFAULT_DOCS_BASE_URL,
            sections=list(DEFAULT_SECTIONS),
            enable_vision_caption=not args.no_vision_caption,
        )
        print(rep.summary())
        return

    if args.match:
        report = match_prototype_image(
            image_path=args.match,
            store=store,
            platform="react",
            user_hint=args.hint,
        )
        print(report.to_markdown())
        return

    transport: Literal["stdio", "streamable-http", "sse"] = args.transport
    is_http = transport in ("streamable-http", "sse")
    host = args.host or ("0.0.0.0" if is_http else "127.0.0.1")

    server = create_ui_components_mcp_server(root_dir=args.root_dir, host=host, port=args.port)
    if is_http:
        path = "/mcp" if transport == "streamable-http" else "/sse"
        print(f"🧩 ui-components MCP 服务端已启动 ({transport}) -> http://{host}:{args.port}{path}", flush=True)
    server.run(transport=transport)


if __name__ == "__main__":
    main()
