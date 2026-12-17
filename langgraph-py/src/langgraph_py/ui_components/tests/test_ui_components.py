"""`ui_components` 模块离线自动化单测（0 网络 / 0 API 费用）。

覆盖：
1. ComponentCatalogStore 持久化、Markdown 导出、路径安全校验与本地多字段检索；
2. 视觉描述生成与 SHA-256 缓存复用（二次调用 0 费用）；
3. 原型图加载、bbox 规范化裁剪、Props 防幻觉真值核验；
4. 3 步漏斗 `match_prototype_image` 端到端链路（拆区 → 召回 → 视觉核验 → 报告落盘）；
5. FastMCP 与 LangChain 工具注册与调用；
6. `dev_kb` Web App `/api/ui-components/*` 端点与 `dev_kb` MCP 自动松耦合挂载。
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import cv2
import numpy as np
from starlette.testclient import TestClient

from langgraph_py.dev_kb.mcp_server import create_dev_kb_mcp_server
from langgraph_py.dev_kb.web_app import create_dev_kb_web_app
from langgraph_py.ui_components import (
    ComponentCatalogStore,
    ComponentDemo,
    ComponentProp,
    ComponentScreenshot,
    ComponentSpec,
    CatalogSnapshot,
    UI_COMPONENT_TOOL_NAMES,
    create_ui_component_langchain_tools,
    create_ui_components_mcp_server,
    match_prototype_image,
    render_component_markdown,
)
from langgraph_py.ui_components.crawler import generate_visual_caption
from langgraph_py.ui_components.matcher import _sanitize_bbox_1000, _validate_recommended_props
from langgraph_py.ui_components.store import sha256_bytes


def _make_sample_png(width: int = 240, height: int = 420, bgr: tuple[int, int, int] = (255, 148, 71)) -> bytes:
    img = np.full((height, width, 3), 245, dtype=np.uint8)
    # 顶部导航条
    cv2.rectangle(img, (0, 0), (width, 54), (255, 255, 255), -1)
    cv2.line(img, (0, 54), (width, 54), (220, 220, 220), 2)
    # 底部蓝色胶囊按钮
    cv2.rectangle(img, (24, height - 76), (width - 24, height - 24), bgr, -1)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


class _FakeVisionClient:
    """确定性离线模拟多模态 OpenAI Client，按调用顺序返回预设 JSON。"""

    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        payload = self._responses.pop(0) if self._responses else {}
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload, ensure_ascii=False)))]
        )

    def close(self) -> None:
        return None


def _seed_store(tmp_path: Path) -> ComponentCatalogStore:
    store = ComponentCatalogStore(root_dir=tmp_path / "ui_components")
    store.ensure_dirs()

    btn_png = _make_sample_png(220, 80, (255, 148, 71))
    btn_rel = "screenshots/react-components/button/block_01.png"
    btn_abs = store.root / btn_rel
    btn_abs.parent.mkdir(parents=True, exist_ok=True)
    btn_abs.write_bytes(btn_png)

    nav_png = _make_sample_png(240, 64, (240, 240, 240))
    nav_rel = "screenshots/react-my/nav-bar/block_01.png"
    nav_abs = store.root / nav_rel
    nav_abs.parent.mkdir(parents=True, exist_ok=True)
    nav_abs.write_bytes(nav_png)

    button_spec = ComponentSpec(
        component_id="react-components/button",
        section="react-components",
        section_label="React Mobile",
        category="General",
        slug="button",
        name="Button",
        display_title="Button 按钮",
        package_name="@meetyou/react-components",
        import_statement="import { Button } from '@meetyou/react-components';",
        doc_url="https://static.seeyouyima.com/meetyou-react-packages/index.html#/react-components/general/button",
        overview="常用的操作按钮",
        is_overlay=False,
        props=[
            ComponentProp(name="type", description="按钮类型", type="enum('primary', 'regular', 'info')", default="'primary'"),
            ComponentProp(name="size", description="按钮大小", type="enum('large', 'medium', 'small', 'xsmall')", default="--"),
            ComponentProp(name="plain", description="是否是 plain 简约风格", type="boolean", default="false"),
            ComponentProp(name="radius", description="按钮圆角", type="number", default="--"),
            ComponentProp(name="disabled", description="是否禁用", type="boolean", default="false"),
        ],
        extra_notes=["除了默认配置项，div 可以接收的所有 props，都会作用到组件根节点，如 onClick"],
        demos=[
            ComponentDemo(
                index=1,
                title="按钮类型",
                description="Button 具有 3 种类型",
                code="import { Button } from '@meetyou/react-components';\nexport default () => <Button type=\"primary\">Primary</Button>;",
                screenshot_path=btn_rel,
            )
        ],
        screenshots=[
            ComponentScreenshot(
                screenshot_id="block_01",
                rel_path=btn_rel,
                kind="demo_block",
                label="按钮类型",
                sha256=sha256_bytes(btn_png),
                width=220,
                height=80,
            )
        ],
        visual_summary="胶囊圆角主操作按钮，支持蓝色 primary、粉色 regular、灰色 info 填充与 plain 描边风格。",
        ui_synonyms=["主按钮", "提交按钮", "确认按钮", "胶囊按钮", "CTA 按钮"],
        typical_scenarios=["表单底部提交", "确认操作"],
    )

    nav_spec = ComponentSpec(
        component_id="react-my/nav-bar",
        section="react-my",
        section_label="React MY",
        category="General",
        slug="nav-bar",
        name="NavBar",
        display_title="NavBar 导航栏",
        package_name="@meetyou/react-my",
        import_statement="import { NavBar } from '@meetyou/react-my';",
        doc_url="https://static.seeyouyima.com/meetyou-react-packages/index.html#/react-my/general/nav-bar",
        overview="页面顶部导航栏组件",
        is_overlay=False,
        props=[
            ComponentProp(name="backgroundColor", description="背景颜色", type="string", default="'#fff'"),
            ComponentProp(name="border", description="是否展示下边框", type="boolean", default="false"),
            ComponentProp(name="goBack", description="返回事件回调", type="() => void", default="--"),
        ],
        screenshots=[
            ComponentScreenshot(
                screenshot_id="block_01",
                rel_path=nav_rel,
                kind="demo_block",
                label="基本用法",
                sha256=sha256_bytes(nav_png),
                width=240,
                height=64,
            )
        ],
        visual_summary="页面顶部通栏导航栏，左侧带返回箭头，中间居中展示标题文字，可选底部细分割线。",
        ui_synonyms=["顶部导航栏", "返回栏", "标题栏", "Header"],
        typical_scenarios=["二级页面顶部导航"],
    )

    store.write_component_markdown(button_spec)
    store.write_component_markdown(nav_spec)
    store.save_catalog(CatalogSnapshot(base_url="https://example.com/docs", components=[button_spec, nav_spec]))
    return store


def test_store_markdown_and_local_search(tmp_path: Path) -> None:
    store = _seed_store(tmp_path)
    cat = store.load_catalog()
    assert len(cat.components) == 2
    btn = cat.get("Button")
    assert btn is not None and btn.component_id == "react-components/button"

    md = render_component_markdown(btn)
    assert "## Props / API 参数表" in md
    assert "`plain`" in md
    assert "import { Button } from '@meetyou/react-components';" in md

    hits = store.search_local("底部蓝色胶囊提交按钮 plain", top_k=2)
    assert hits and hits[0][0].component_id == "react-components/button"

    nav_hits = store.search_local("顶部返回标题栏", top_k=2)
    assert nav_hits and nav_hits[0][0].component_id == "react-my/nav-bar"

    # 路径穿越防护校验
    assert store.resolve_asset_path("../secret.txt") is None
    assert store.resolve_asset_path("screenshots/react-components/button/block_01.png") is not None


def test_caption_sha256_cache(tmp_path: Path) -> None:
    store = _seed_store(tmp_path)
    spec = store.load_catalog().get("Button")
    assert spec is not None
    spec.visual_summary = ""
    cache: dict[str, dict[str, Any]] = {}

    fake = _FakeVisionClient(
        [
            {
                "visual_summary": "蓝色圆角胶囊操作按钮，文字水平居中。",
                "ui_synonyms": ["主按钮", "胶囊按钮"],
                "typical_scenarios": ["底部提交"],
            }
        ]
    )
    ok1 = generate_visual_caption(spec, store, cache, vision_model="fake-vl", client=fake)
    assert ok1 is True
    assert len(fake.calls) == 1
    assert "胶囊" in spec.visual_summary

    # 二次调用命中缓存，不再请求视觉模型
    spec.visual_summary = ""
    ok2 = generate_visual_caption(spec, store, cache, vision_model="fake-vl", client=fake)
    assert ok2 is True
    assert len(fake.calls) == 1
    assert "胶囊" in spec.visual_summary


def test_props_grounding_and_bbox_sanitization(tmp_path: Path) -> None:
    store = _seed_store(tmp_path)
    btn = store.load_catalog().get("Button")
    assert btn is not None

    verified, removed = _validate_recommended_props(
        [
            {"prop": "type", "value": "'primary'", "reason": "蓝色主按钮"},
            {"prop": "onClick", "value": "handleSubmit", "reason": "透传点击事件"},
            {"prop": "hallucinatedLoadingSpinner", "value": "true", "reason": "模型编造的假属性"},
        ],
        btn,
    )
    names = [p.prop for p in verified]
    assert "type" in names
    assert "onClick" in names
    assert "hallucinatedLoadingSpinner" not in names
    assert removed == ["hallucinatedLoadingSpinner"]
    assert verified[0].verified_in_docs is True
    assert verified[1].verified_in_docs is False

    assert _sanitize_bbox_1000([0.1, 0.2, 0.9, 0.4]) == [100, 200, 900, 400]
    assert _sanitize_bbox_1000([-20, 50, 1200, 120]) == [0, 50, 1000, 120]
    assert _sanitize_bbox_1000([500, 500, 502, 502]) == []


def test_match_prototype_image_end_to_end(tmp_path: Path) -> None:
    store = _seed_store(tmp_path)
    proto_png = _make_sample_png(300, 520)

    fake_vlm = _FakeVisionClient(
        [
            # Step 1：拆解 2 个区域（底部主按钮 + 未知营销海报）
            {
                "page_summary": "示例支付确认页",
                "regions": [
                    {
                        "region_id": "R1",
                        "name": "底部确认按钮",
                        "ui_type": "button",
                        "visible_text": "立即开通",
                        "visual_description": "底部蓝色胶囊实心主操作按钮",
                        "bbox_1000": [80, 820, 920, 950],
                        "preliminary_candidates": ["react-components/button"],
                    },
                    {
                        "region_id": "R2",
                        "name": "活动插画 Banner",
                        "ui_type": "other",
                        "visible_text": "限时特惠",
                        "visual_description": "全宽渐变插画海报卡片",
                        "bbox_1000": [40, 150, 960, 460],
                        "preliminary_candidates": [],
                    },
                ],
            },
            # Step 3：核验 R1（R2 无召回候选直接判为 custom_build，不消耗 VLM）
            {
                "reuse_decision": "direct_reuse",
                "confidence": "high",
                "matched_component_id": "react-components/button",
                "visual_match_reason": "原型底部胶囊填充按钮与 Button primary 变体轮廓一致。",
                "customization_notes": "",
                "recommended_props": [
                    {"prop": "type", "value": "'primary'", "reason": "蓝色主按钮"},
                    {"prop": "size", "value": "'large'", "reason": "高 48px 通栏大按钮"},
                    {"prop": "fakeProp", "value": "123", "reason": "应被拦截"},
                ],
                "jsx_snippet": "import { Button } from '@meetyou/react-components';\n\n<Button type=\"primary\" size=\"large\">立即开通</Button>",
                "candidate_evaluations": [
                    {"component_id": "react-components/button", "visual_status": "match", "visual_reason": "结构一致"}
                ],
            },
        ]
    )

    report = match_prototype_image(
        image_bytes=proto_png,
        store=store,
        user_hint="重点看按钮",
        vision_client=fake_vlm,
        vision_model="fake-vl",
        max_workers=1,
    )
    assert report.total_regions == 2
    assert report.direct_reuse_count == 1
    assert report.custom_build_count == 1
    r1 = report.matches[0]
    assert r1.matched_component_id == "react-components/button"
    assert r1.unverified_props_removed == ["fakeProp"]
    assert [p.prop for p in r1.recommended_props] == ["type", "size"]
    assert r1.region.crop_rel_path and store.resolve_asset_path(r1.region.crop_rel_path) is not None

    md = report.to_markdown(asset_url_prefix="/api/ui-components/asset")
    assert "react-components/button" in md
    assert "立即开通" in md
    assert store.load_match_report(report.run_id) is not None


def test_mcp_langchain_and_dev_kb_web_integration(tmp_path: Path) -> None:
    store = _seed_store(tmp_path)
    proto_png = _make_sample_png(260, 440)
    proto_b64 = "data:image/png;base64," + base64.b64encode(proto_png).decode("ascii")

    # 1. LangChain 工具集
    lc_tools = create_ui_component_langchain_tools(store=store)
    assert [t.name for t in lc_tools] == list(UI_COMPONENT_TOOL_NAMES)
    list_out = lc_tools[0].invoke({"section": ""})
    assert "react-components/button" in list_out
    assert "react-my/nav-bar" in list_out

    # 2. 独立 MCP Server & dev_kb 联合 MCP Server 均成功挂载 5 个工具
    standalone_mcp = create_ui_components_mcp_server(root_dir=store.root)
    standalone_names = {t.name for t in standalone_mcp._tool_manager.list_tools()}
    assert set(UI_COMPONENT_TOOL_NAMES).issubset(standalone_names)

    dev_mcp = create_dev_kb_mcp_server(
        storage_dir=tmp_path / "dev_kb_data",
        ui_components_dir=store.root,
        include_gitlab_tools=False,
    )
    dev_tool_names = {t.name for t in dev_mcp._tool_manager.list_tools()}
    assert set(UI_COMPONENT_TOOL_NAMES).issubset(dev_tool_names)

    # 3. dev_kb Web App /api/ui-components/* 端到端 HTTP 验证
    fake_vlm = _FakeVisionClient(
        [
            {
                "page_summary": "简单按钮页",
                "regions": [
                    {
                        "region_id": "R1",
                        "name": "蓝色按钮",
                        "ui_type": "button",
                        "visible_text": "确定",
                        "visual_description": "圆角实心按钮",
                        "bbox_1000": [100, 760, 900, 940],
                        "preliminary_candidates": ["react-components/button"],
                    }
                ],
            },
            {
                "reuse_decision": "direct_reuse",
                "confidence": "high",
                "matched_component_id": "react-components/button",
                "visual_match_reason": "匹配 Button",
                "recommended_props": [{"prop": "type", "value": "'primary'", "reason": "主色调"}],
                "jsx_snippet": "<Button type=\"primary\">确定</Button>",
                "candidate_evaluations": [
                    {"component_id": "react-components/button", "visual_status": "match", "visual_reason": "一致"}
                ],
            },
        ]
    )

    app = create_dev_kb_web_app(
        storage_dir=tmp_path / "dev_kb_data",
        ui_components_dir=store.root,
        ui_vision_client=fake_vlm,
    )
    with TestClient(app) as client:
        info = client.get("/api/info")
        assert info.status_code == 200
        info_json = info.json()
        assert info_json["ui_components_enabled"] is True
        assert info_json["ui_component_count"] == 2

        cat_resp = client.get("/api/ui-components/catalog")
        assert cat_resp.status_code == 200
        assert cat_resp.json()["total_components"] == 2

        detail_resp = client.get("/api/ui-components/component/react-components/button")
        assert detail_resp.status_code == 200
        assert detail_resp.json()["component"]["name"] == "Button"

        asset_resp = client.get("/api/ui-components/asset/screenshots/react-components/button/block_01.png")
        assert asset_resp.status_code == 200
        assert asset_resp.headers["content-type"].startswith("image/")

        # 防止路径穿越
        bad_asset = client.get("/api/ui-components/asset/..%2Fcatalog.json")
        assert bad_asset.status_code == 404

        match_resp = client.post(
            "/api/ui-components/match",
            json={"image_base64": proto_b64, "user_hint": "检查按钮", "thread_id": "thr_test_ui"},
        )
        assert match_resp.status_code == 200
        mjson = match_resp.json()
        assert mjson["report"]["direct_reuse_count"] == 1
        assert mjson["report"]["matches"][0]["matched_component_id"] == "react-components/button"

        # 验证识别报告已写入该会话服务端持久化记忆
        thr_resp = client.get("/api/threads/thr_test_ui")
        assert thr_resp.status_code == 200
        assert len(thr_resp.json()["messages"]) == 2


if __name__ == "__main__":
    import tempfile

    for _fn in (
        test_store_markdown_and_local_search,
        test_caption_sha256_cache,
        test_props_grounding_and_bbox_sanitization,
        test_match_prototype_image_end_to_end,
        test_mcp_langchain_and_dev_kb_web_integration,
    ):
        with tempfile.TemporaryDirectory() as _tmp:
            _fn(Path(_tmp))
    print("✅ test_ui_components 全部断言通过！")
