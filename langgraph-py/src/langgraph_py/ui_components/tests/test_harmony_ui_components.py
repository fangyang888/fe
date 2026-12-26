"""HarmonyOS UIKit 组件解析、H5/鸿蒙双轨物理隔离、页面形态判别与 Web API 离线自动化测试（0 网络、0 费用）。"""

from __future__ import annotations

import base64
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace

import cv2
import numpy as np
from starlette.testclient import TestClient

from langgraph_py.dev_kb.web_app import create_dev_kb_web_app
from langgraph_py.ui_components import (
    CatalogSnapshot,
    ComponentCatalogStore,
    ComponentProp,
    ComponentSpec,
    HARMONY_COMPONENT_DEFS,
    create_harmony_ui_component_langchain_tools,
    create_ui_component_langchain_tools,
    match_prototype_image,
    parse_harmony_component_def,
    render_component_markdown,
    sync_harmony_ui_components,
)


def _make_dummy_png_bytes(color_bgr: tuple[int, int, int]) -> bytes:
    img = np.full((120, 240, 3), color_bgr, dtype=np.uint8)
    cv2.rectangle(img, (20, 20), (220, 100), (255, 255, 255), -1)
    cv2.putText(img, "Demo", (60, 72), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (50, 50, 50), 2)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def _make_dummy_png(path: Path, color_bgr: tuple[int, int, int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_make_dummy_png_bytes(color_bgr))


class _FakeVisionClient:
    """确定性离线 VLM 桩：支持自定义 Step 1 的 detected_page_type，以及 Step 3 的真实与伪造 Prop 核验。"""

    def __init__(
        self,
        *,
        detected_page_type: str = "harmony_native",
        page_type_reason: str = "顶部为鸿蒙原生 MYTitleBar 且含原生底部安全区",
        target_component_id: str = "harmony-uikit/my-button",
    ) -> None:
        self.detected_page_type = detected_page_type
        self.page_type_reason = page_type_reason
        self.target_component_id = target_component_id
        self.calls: list[str] = []

    @property
    def chat(self) -> "_FakeVisionClient":
        return self

    @property
    def completions(self) -> "_FakeVisionClient":
        return self

    def create(self, *, messages: list[dict], **_kwargs: object) -> SimpleNamespace:
        sys_msg = str(messages[0].get("content") or "")
        self.calls.append(sys_msg)
        if len(self.calls) % 2 == 1:
            payload = {
                "detected_page_type": self.detected_page_type,
                "page_type_reason": self.page_type_reason,
                "page_summary": "测试页面",
                "regions": [
                    {
                        "region_id": "R1",
                        "name": "主提交按钮",
                        "ui_type": "button",
                        "visible_text": "立即提交",
                        "visual_description": "粉色圆角通栏主按钮",
                        "bbox_1000": [80, 700, 920, 820],
                        "preliminary_candidates": [self.target_component_id],
                    }
                ],
            }
        else:
            if self.target_component_id.startswith("harmony-"):
                payload = {
                    "reuse_decision": "direct_reuse",
                    "confidence": "high",
                    "matched_component_id": self.target_component_id,
                    "visual_match_reason": "外观与 MYButton primary x_large 一致",
                    "customization_notes": "",
                    "recommended_props": [
                        {"prop": "title", "value": "'立即提交'", "reason": "按钮主文案"},
                        {"prop": "buttonSize", "value": "'x_large'", "reason": "通栏大尺寸"},
                        {"prop": "width", "value": "'100%'", "reason": "ArkUI 通用链式属性"},
                        {"prop": "nonExistentMagicProp", "value": "true", "reason": "测试幻觉拦截"},
                    ],
                    "jsx_snippet": "import { MYButton } from 'uikit';\n\nMYButton({ title: '立即提交', buttonSize: 'x_large' }).width('100%')",
                    "candidate_evaluations": [
                        {"component_id": self.target_component_id, "visual_status": "match", "visual_reason": "高度匹配"}
                    ],
                }
            else:
                payload = {
                    "reuse_decision": "direct_reuse",
                    "confidence": "high",
                    "matched_component_id": self.target_component_id,
                    "visual_match_reason": "外观与 React Button 一致",
                    "customization_notes": "",
                    "recommended_props": [
                        {"prop": "color", "value": "'primary'", "reason": "按钮主题色"},
                        {"prop": "className", "value": "'submit-btn'", "reason": "通用透传属性"},
                    ],
                    "jsx_snippet": "import { Button } from '@meetyou/react-components';\n\n<Button color=\"primary\">立即提交</Button>",
                    "candidate_evaluations": [
                        {"component_id": self.target_component_id, "visual_status": "match", "visual_reason": "高度匹配"}
                    ],
                }
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload, ensure_ascii=False)))]
        )


def test_arkts_parser_on_real_repo() -> None:
    """验证 ArkTS 解析器能准确提取 HarmonyMeetYou 19 组组件的 Props、联合类型、枚举与 Demo。"""
    repo = Path("/Users/yang/meiyou/HarmonyMeetYou")
    assert repo.exists(), "未找到本地 HarmonyMeetYou 仓库"

    by_slug = {c.slug: c for c in HARMONY_COMPONENT_DEFS}
    assert len(by_slug) == 19

    # 1) MYButton：检查联合类型 ButtonSize / ButtonType 自动展开
    btn_props, btn_demos, btn_notes = parse_harmony_component_def(by_slug["my-button"], repo_root=repo)
    btn_map = {p.name: p for p in btn_props}
    assert "title" in btn_map and "buttonSize" in btn_map and "plain" in btn_map
    assert "x_large" in btn_map["buttonSize"].type, f"未展开 ButtonSize: {btn_map['buttonSize'].type}"
    assert "primary" in btn_map["buttonType"].type, f"未展开 ButtonType: {btn_map['buttonType'].type}"
    assert len(btn_demos) >= 5
    assert any("dm_black_a" in n for n in btn_notes)

    # 2) MYStatusAlert：检查跨文件枚举 ALERT_STATUS_MAP 与 Size 自动展开
    sa_props, sa_demos, _ = parse_harmony_component_def(by_slug["my-status-alert"], repo_root=repo)
    sa_map = {p.name: p for p in sa_props}
    assert "status" in sa_map and "NO_NETWORK" in sa_map["status"].type
    assert "statusAlertSize" in sa_map and "small" in sa_map["statusAlertSize"].type
    assert len(sa_demos) >= 5

    # 3) LoaderImageView (sdk)
    img_props, img_demos, _ = parse_harmony_component_def(by_slug["loader-image-view"], repo_root=repo)
    img_names = {p.name for p in img_props}
    assert {"src", "imageWidth", "imageHeight", "radius", "isCircle", "mBorderWidth"}.issubset(img_names)
    assert len(img_demos) >= 2

    # 4) 函数式 Toast + WindowDialog.showLoading
    toast_props, _, _ = parse_harmony_component_def(by_slug["my-toast-loading"], repo_root=repo)
    toast_names = {p.name for p in toast_props}
    assert {"message", "centerShow", "context"}.issubset(toast_names)

    # 5) RichTextView / RichTextPlusView（允许 private content 被提取）
    rt_props, _, _ = parse_harmony_component_def(by_slug["my-rich-text"], repo_root=repo)
    assert any(p.name == "content" for p in rt_props)


def test_strict_h5_and_harmony_isolation_and_page_type_detection() -> None:
    """验证 H5 与鸿蒙物理目录、工具集完全隔离，以及页面形态判别 + 跨端误选预警 + Props 幻觉过滤。"""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        react_store = ComponentCatalogStore(root_dir=root / "ui_components", platform="react")
        harmony_store = ComponentCatalogStore(root_dir=root / "harmony_ui_components", platform="harmony")
        react_store.ensure_dirs()
        harmony_store.ensure_dirs()

        # 1) H5 独立目录只放 React 组件
        react_spec = ComponentSpec(
            component_id="react-components/button",
            platform="react",
            section="react-components",
            section_label="React Mobile",
            category="General",
            slug="button",
            name="Button",
            display_title="Button 按钮",
            package_name="@meetyou/react-components",
            import_statement="import { Button } from '@meetyou/react-components';",
            doc_url="https://example.com/button",
            props=[ComponentProp(name="color", type="string", description="颜色")],
        )
        react_store.save_catalog(
            CatalogSnapshot(base_url="https://example.com", sections=["react-components"], components=[react_spec])
        )

        # 2) 鸿蒙独立目录只放 HarmonyOS 组件
        _make_dummy_png(
            harmony_store.root / "screenshots" / "harmony-uikit" / "my-button" / "block_01_types.png",
            (136, 77, 255),
        )
        written_mds: list[Path] = []
        rep = sync_harmony_ui_components(
            store=harmony_store,
            only_slugs=["my-button", "my-titlebar"],
            enable_vision_caption=False,
            on_markdown_written=written_mds.append,
        )
        assert rep.crawled_count == 2
        assert len(written_mds) == 2

        # 验证目录物理隔离：两套 catalog 绝不互相污染
        react_cat = react_store.load_catalog()
        harmony_cat = harmony_store.load_catalog()
        assert {c.component_id for c in react_cat.components} == {"react-components/button"}
        assert {c.component_id for c in harmony_cat.components} == {"harmony-uikit/my-button", "harmony-uikit/my-titlebar"}

        # 验证 LangChain 工具集双轨隔离
        h5_tools = {t.name: t for t in create_ui_component_langchain_tools(store=react_store)}
        hm_tools = {t.name: t for t in create_harmony_ui_component_langchain_tools(store=harmony_store)}
        assert "list_ui_components" in h5_tools and "list_harmony_ui_components" not in h5_tools
        assert "list_harmony_ui_components" in hm_tools and "list_ui_components" not in hm_tools

        h5_list_text = h5_tools["list_ui_components"].invoke({})
        hm_list_text = hm_tools["list_harmony_ui_components"].invoke({})
        assert "react-components/button" in h5_list_text and "harmony-uikit/my-button" not in h5_list_text
        assert "harmony-uikit/my-button" in hm_list_text and "react-components/button" not in hm_list_text

        hm_btn = harmony_cat.get("harmony-uikit/my-button")
        assert hm_btn is not None and hm_btn.platform == "harmony"
        md = render_component_markdown(hm_btn)
        assert "HarmonyOS Next" in md and "```arkts" in md

        # 3) 鸿蒙独立匹配：正常命中 harmony_native（无跨端告警）+ 严格校验 Props
        proto_path = root / "proto.png"
        _make_dummy_png(proto_path, (240, 240, 245))
        match_rep = match_prototype_image(
            image_path=proto_path,
            store=harmony_store,
            platform="harmony",
            user_hint="匹配鸿蒙主按钮",
            verify_visual=True,
            vision_client=_FakeVisionClient(detected_page_type="harmony_native"),
            vision_model="fake-vlm",
        )
        assert match_rep.platform == "harmony"
        assert match_rep.detected_page_type == "harmony_native"
        assert not match_rep.warnings, f"同端匹配不应触发告警: {match_rep.warnings}"
        assert match_rep.catalog_component_count == 2
        assert match_rep.direct_reuse_count == 1
        m0 = match_rep.matches[0]
        assert m0.matched_component_id == "harmony-uikit/my-button"
        verified_names = [p.prop for p in m0.recommended_props if p.verified_in_docs]
        passthrough_names = [p.prop for p in m0.recommended_props if not p.verified_in_docs]
        assert "title" in verified_names and "buttonSize" in verified_names
        assert "width" in passthrough_names
        assert "nonExistentMagicProp" in m0.unverified_props_removed
        report_md = match_rep.to_markdown()
        assert "鸿蒙原生 ArkUI 原型图组件复用识别报告" in report_md
        assert "鸿蒙原生页面" in report_md
        assert "```arkts" in report_md

        # 4) 跨端误选检测：用鸿蒙通道分析被判别为 h5_web 的页面 -> 必须发出跨端预警
        mismatch_hm = match_prototype_image(
            image_path=proto_path,
            store=harmony_store,
            platform="harmony",
            verify_visual=True,
            vision_client=_FakeVisionClient(
                detected_page_type="h5_web",
                page_type_reason="顶部可见浏览器地址栏与 Web 分享按钮",
            ),
            vision_model="fake-vlm",
        )
        assert mismatch_hm.detected_page_type == "h5_web"
        assert any("H5 Web" in w for w in mismatch_hm.warnings), f"缺失 H5 跨端预警: {mismatch_hm.warnings}"

        # 5) 跨端误选检测：用 H5 通道分析被判别为 harmony_native 的页面 -> 必须发出跨端预警
        mismatch_h5 = match_prototype_image(
            image_path=proto_path,
            store=react_store,
            platform="react",
            verify_visual=True,
            vision_client=_FakeVisionClient(
                detected_page_type="harmony_native",
                page_type_reason="包含鸿蒙原生 MYTitleBar 与系统底部手势条",
                target_component_id="react-components/button",
            ),
            vision_model="fake-vlm",
        )
        assert mismatch_h5.platform == "react"
        assert mismatch_h5.detected_page_type == "harmony_native"
        assert any("鸿蒙原生" in w for w in mismatch_h5.warnings), f"缺失鸿蒙跨端预警: {mismatch_h5.warnings}"
        assert "H5 React 原型图组件复用识别报告" in mismatch_h5.to_markdown()
        assert "```tsx" in mismatch_h5.to_markdown()


def test_web_app_h5_and_harmony_routes_isolated() -> None:
    """验证 Web 应用 /api/ui-components/*（H5）与 /api/harmony-ui/*（鸿蒙）完全独立。"""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        kb_dir = root / "dev_kb_data"
        react_dir = kb_dir / "ui_components"
        harmony_dir = kb_dir / "harmony_ui_components"

        react_store = ComponentCatalogStore(root_dir=react_dir, platform="react")
        harmony_store = ComponentCatalogStore(root_dir=harmony_dir, platform="harmony")
        react_store.ensure_dirs()
        harmony_store.ensure_dirs()

        react_store.save_catalog(
            CatalogSnapshot(
                base_url="https://example.com",
                sections=["react-components"],
                components=[
                    ComponentSpec(
                        component_id="react-components/button",
                        platform="react",
                        section="react-components",
                        section_label="React Mobile",
                        category="General",
                        slug="button",
                        name="Button",
                        display_title="Button 按钮",
                        package_name="@meetyou/react-components",
                        import_statement="import { Button } from '@meetyou/react-components';",
                        doc_url="https://example.com/button",
                        props=[ComponentProp(name="color", type="string")],
                    )
                ],
            )
        )
        _make_dummy_png(
            harmony_dir / "screenshots" / "harmony-uikit" / "my-button" / "block_01_types.png",
            (136, 77, 255),
        )
        sync_harmony_ui_components(
            store=harmony_store,
            only_slugs=["my-button", "my-titlebar"],
            enable_vision_caption=False,
        )

        fake_vlm = _FakeVisionClient(detected_page_type="harmony_native")
        app = create_dev_kb_web_app(
            storage_dir=kb_dir,
            ui_components_dir=react_dir,
            harmony_ui_components_dir=harmony_dir,
            ui_vision_client=fake_vlm,
        )
        with TestClient(app) as client:
            # 1) /api/info 独立返回 H5 和 鸿蒙统计
            info = client.get("/api/info").json()
            assert info["ui_components_enabled"] is True
            assert info["ui_component_count"] == 1
            assert info["harmony_ui_enabled"] is True
            assert info["harmony_ui_component_count"] == 2

            # 2) /api/ui-components/catalog 只有 H5 React，/api/harmony-ui/catalog 只有鸿蒙
            h5_cat = client.get("/api/ui-components/catalog").json()
            hm_cat = client.get("/api/harmony-ui/catalog").json()
            assert h5_cat["platform"] == "react" and h5_cat["total_components"] == 1
            assert all(c["platform"] == "react" for c in h5_cat["components"])
            assert hm_cat["platform"] == "harmony" and hm_cat["total_components"] == 2
            assert all(c["platform"] == "harmony" for c in hm_cat["components"])

            # 3) 跨端详情查询互相 404，保证不会越权查到另一端组件
            assert client.get("/api/harmony-ui/component/harmony-uikit/my-button").status_code == 200
            assert client.get("/api/ui-components/component/harmony-uikit/my-button").status_code == 404
            assert client.get("/api/ui-components/component/react-components/button").status_code == 200
            assert client.get("/api/harmony-ui/component/react-components/button").status_code == 404

            # 4) 鸿蒙独立截图资产路由可访问
            asset_resp = client.get("/api/harmony-ui/asset/screenshots/harmony-uikit/my-button/block_01_types.png")
            assert asset_resp.status_code == 200
            assert len(asset_resp.content) > 100

            # 5) 鸿蒙独立原型图识别接口 /api/harmony-ui/match
            proto_b64 = "data:image/png;base64," + base64.b64encode(_make_dummy_png_bytes((240, 240, 245))).decode("ascii")
            match_resp = client.post(
                "/api/harmony-ui/match",
                json={"image_base64": proto_b64, "user_hint": "鸿蒙主按钮"},
            )
            assert match_resp.status_code == 200, match_resp.text
            payload = match_resp.json()
            assert payload["asset_prefix"] == "/api/harmony-ui/asset"
            assert payload["report"]["platform"] == "harmony"
            assert payload["report"]["detected_page_type"] == "harmony_native"
            assert payload["report"]["direct_reuse_count"] == 1


if __name__ == "__main__":
    test_arkts_parser_on_real_repo()
    test_strict_h5_and_harmony_isolation_and_page_type_detection()
    test_web_app_h5_and_harmony_routes_isolated()
    print("✅ test_harmony_ui_components 全部断言通过（含 H5/鸿蒙物理隔离、跨端检测与 Web 双轨 API）！")
