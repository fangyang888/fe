"""UI 组件文档抓取与原型图组件复用识别模块。"""

from .crawler import DEFAULT_SECTIONS, crawl_component_site, resolve_vision_config
from .harmony_capture import capture_harmony_gallery
from .harmony_mcp_server import create_harmony_ui_components_mcp_server
from .harmony_parser import DEFAULT_HARMONY_REPO, HARMONY_COMPONENT_DEFS, parse_harmony_component_def
from .harmony_sync import HARMONY_SECTIONS, sync_harmony_ui_components
from .matcher import load_prototype_image, match_prototype_image, resolve_target_platform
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
    DEFAULT_HARMONY_UI_COMPONENTS_DIR,
    DEFAULT_HARMONY_UI_COMPONENTS_KB_ID,
    DEFAULT_UI_COMPONENTS_DIR,
    DEFAULT_UI_COMPONENTS_KB_ID,
    ComponentCatalogStore,
    render_component_markdown,
)
from .tools import (
    HARMONY_UI_COMPONENT_TOOL_NAMES,
    UI_COMPONENT_TOOL_NAMES,
    create_harmony_ui_component_langchain_tools,
    create_ui_component_langchain_tools,
    register_harmony_ui_component_mcp_tools,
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
    "DEFAULT_HARMONY_REPO",
    "DEFAULT_HARMONY_UI_COMPONENTS_DIR",
    "DEFAULT_HARMONY_UI_COMPONENTS_KB_ID",
    "DEFAULT_SECTIONS",
    "DEFAULT_UI_COMPONENTS_DIR",
    "DEFAULT_UI_COMPONENTS_KB_ID",
    "HARMONY_COMPONENT_DEFS",
    "HARMONY_SECTIONS",
    "HARMONY_UI_COMPONENT_TOOL_NAMES",
    "PrototypeMatchReport",
    "PrototypeRegion",
    "RecommendedProp",
    "RegionMatch",
    "SyncReport",
    "UI_COMPONENT_TOOL_NAMES",
    "capture_harmony_gallery",
    "crawl_component_site",
    "create_harmony_ui_component_langchain_tools",
    "create_harmony_ui_components_mcp_server",
    "create_ui_component_langchain_tools",
    "create_ui_components_mcp_server",
    "load_prototype_image",
    "match_prototype_image",
    "parse_harmony_component_def",
    "register_harmony_ui_component_mcp_tools",
    "register_ui_component_mcp_tools",
    "render_component_markdown",
    "resolve_target_platform",
    "resolve_vision_config",
    "sync_harmony_ui_components",
]
