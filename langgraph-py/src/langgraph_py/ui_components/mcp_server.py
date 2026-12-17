"""独立可运行的 UI 组件识别 MCP Server（也可通过 dev_kb MCP 统一暴露）。

启动方式：
    # 本机 stdio 模式
    uv run python -m langgraph_py.ui_components.mcp_server

    # 局域网 Streamable HTTP 模式（默认端口 8768，不与 dev_kb 8765 / gitlab_code 8766 / llm_wiki 8767 冲突）
    uv run python -m langgraph_py.ui_components.mcp_server --transport streamable-http --port 8768

    # 命令行快速同步组件站或识别原型图
    uv run python -m langgraph_py.ui_components.mcp_server --sync
    uv run python -m langgraph_py.ui_components.mcp_server --match /path/to/prototype.png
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
    """构建独立的 UI 组件识别 FastMCP 服务。"""
    store = ComponentCatalogStore(root_dir=root_dir)
    security = (
        TransportSecuritySettings(enable_dns_rebinding_protection=False)
        if host not in ("127.0.0.1", "localhost", "::1")
        else None
    )
    mcp = FastMCP(
        "ui-components",
        instructions="公司 React 组件库检索与原型图视觉识别服务（示例图视觉核验 + 文档 Props 严格校验）。",
        host=host,
        port=port,
        stateless_http=stateless_http,
        transport_security=security,
    )
    register_ui_component_mcp_tools(mcp, store=store)
    return mcp


def main() -> None:
    parser = argparse.ArgumentParser(description="UI 组件库抓取与原型图识别 MCP Server / CLI")
    parser.add_argument(
        "--transport",
        choices=("stdio", "streamable-http", "sse"),
        default="stdio",
    )
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=8768)
    parser.add_argument("--root-dir", default=None, help="组件数据目录（默认 data/dev_kb_data/ui_components）")
    parser.add_argument("--sync", action="store_true", help="立即执行一次组件文档站全量抓取（不启动 MCP 服务）")
    parser.add_argument("--no-vision-caption", action="store_true", help="抓取时跳过视觉描述生成")
    parser.add_argument("--match", default=None, help="对指定本地原型图片执行一次组件复用识别并打印 Markdown 报告")
    parser.add_argument("--hint", default="", help="配合 --match 使用的关注提示")
    args = parser.parse_args()

    store = ComponentCatalogStore(root_dir=args.root_dir)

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
