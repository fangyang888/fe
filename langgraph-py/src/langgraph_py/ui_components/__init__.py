"""UI 组件文档抓取与原型图组件复用识别模块。"""

from .crawler import DEFAULT_SECTIONS, crawl_component_site, resolve_vision_config
from .matcher import load_prototype_image, match_prototype_image
from .mcp_server import create_ui_components_mcp_server
from .models import (
    CandidateCheck,
    CatalogSnapshot,
    ComponentDemo,
    ComponentProp,
    ComponentScreenshot,
    ComponentSpec,
    PrototypeMatchReport,
    PrototypeRegion,
    RecommendedProp,
    RegionMatch,
    SyncReport,
)
from .store import (
    DEFAULT_DOCS_BASE_URL,
    DEFAULT_UI_COMPONENTS_DIR,
    DEFAULT_UI_COMPONENTS_KB_ID,
    ComponentCatalogStore,
    render_component_markdown,
)
from .tools import (
    UI_COMPONENT_TOOL_NAMES,
    create_ui_component_langchain_tools,
    register_ui_component_mcp_tools,
)

__all__ = [
    "CandidateCheck",
    "CatalogSnapshot",
    "ComponentCatalogStore",
    "ComponentDemo",
    "ComponentProp",
    "ComponentScreenshot",
    "ComponentSpec",
    "DEFAULT_DOCS_BASE_URL",
    "DEFAULT_SECTIONS",
    "DEFAULT_UI_COMPONENTS_DIR",
    "DEFAULT_UI_COMPONENTS_KB_ID",
    "PrototypeMatchReport",
    "PrototypeRegion",
    "RecommendedProp",
    "RegionMatch",
    "SyncReport",
    "UI_COMPONENT_TOOL_NAMES",
    "crawl_component_site",
    "create_ui_component_langchain_tools",
    "create_ui_components_mcp_server",
    "load_prototype_image",
    "match_prototype_image",
    "register_ui_component_mcp_tools",
    "render_component_markdown",
    "resolve_vision_config",
]
