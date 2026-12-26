"""独立可运行的 HarmonyOS 原生 UI 组件识别 MCP Server（与 H5 React 8768 完全分离）。

启动方式：
    # 本机 stdio 模式
    uv run python -m langgraph_py.ui_components.harmony_mcp_server

    # 局域网 Streamable HTTP 模式（默认端口 8769，与 dev_kb 8765 / H5 ui-components 8768 互不冲突）
    uv run python -m langgraph_py.ui_components.harmony_mcp_server --transport streamable-http --port 8769

    # 命令行直接刷新鸿蒙组件库或按鸿蒙原生组件库识别设计稿
    uv run python -m langgraph_py.ui_components.harmony_mcp_server --sync
    uv run python -m langgraph_py.ui_components.harmony_mcp_server --match /path/to/harmony_design.png
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from .harmony_sync import sync_harmony_ui_components
from .matcher import match_prototype_image
from .store import ComponentCatalogStore
from .tools import register_harmony_ui_component_mcp_tools


def create_harmony_ui_components_mcp_server(
    root_dir: str | Path | None = None,
    host: str = "127.0.0.1",
    port: int = 8769,
    stateless_http: bool = True,
) -> FastMCP:
    """构建独立的 HarmonyOS 原生组件识别 FastMCP 服务。"""
    store = ComponentCatalogStore(root_dir=root_dir, platform="harmony")
    security = (
        TransportSecuritySettings(enable_dns_rebinding_protection=False)
        if host not in ("127.0.0.1", "localhost", "::1")
        else None
    )
    mcp = FastMCP(
        "harmony-ui-components",
        instructions="公司 HarmonyOS Next (ArkUI / common/uikit + common/sdk) 原生组件检索与原型图视觉识别服务。",
        host=host,
        port=port,
        stateless_http=stateless_http,
        transport_security=security,
    )
    register_harmony_ui_component_mcp_tools(mcp, store=store)
    return mcp


def main() -> None:
    parser = argparse.ArgumentParser(description="HarmonyOS 原生组件库识别 MCP Server / CLI")
    parser.add_argument(
        "--transport",
        choices=("stdio", "streamable-http", "sse"),
        default="stdio",
    )
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=8769)
    parser.add_argument("--root-dir", default=None, help="鸿蒙组件库目录（默认 data/dev_kb_data/harmony_ui_components）")
    parser.add_argument("--sync", action="store_true", help="刷新鸿蒙原生组件目录（解析 .ets + 关联真机截图 + VLM 摘要）")
    parser.add_argument("--capture", action="store_true", help="配合 --sync 先从真机重新截图")
    parser.add_argument("--no-vision-caption", action="store_true", help="同步时跳过视觉摘要生成")
    parser.add_argument("--match", default=None, help="对指定设计稿/原型图执行鸿蒙原生组件复用识别")
    parser.add_argument("--hint", default="", help="配合 --match 使用的关注提示")
    args = parser.parse_args()

    store = ComponentCatalogStore(root_dir=args.root_dir, platform="harmony")

    if args.sync:
        rep = sync_harmony_ui_components(
            store=store,
            capture_from_device=args.capture,
            enable_vision_caption=not args.no_vision_caption,
        )
        print(rep.summary())
        return

    if args.match:
        report = match_prototype_image(
            image_path=args.match,
            store=store,
            platform="harmony",
            user_hint=args.hint,
        )
        print(report.to_markdown())
        return

    transport: Literal["stdio", "streamable-http", "sse"] = args.transport
    is_http = transport in ("streamable-http", "sse")
    host = args.host or ("0.0.0.0" if is_http else "127.0.0.1")

    server = create_harmony_ui_components_mcp_server(root_dir=args.root_dir, host=host, port=args.port)
    if is_http:
        path = "/mcp" if transport == "streamable-http" else "/sse"
        print(f"📱 harmony-ui-components MCP 服务端已启动 ({transport}) -> http://{host}:{args.port}{path}", flush=True)
    server.run(transport=transport)


if __name__ == "__main__":
    main()
