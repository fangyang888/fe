"""UI 组件知识库与原型图识别数据模型（Pydantic v2）。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ComponentProp(BaseModel):
    """单个组件属性（从文档 API 表格解析）。"""

    name: str
    description: str = ""
    type: str = ""
    default: str = ""
    required: bool = False
    section: str = "API"


class ComponentDemo(BaseModel):
    """单个组件示例块（标题、说明与展开的 JSX/TSX 源码）。"""

    index: int
    title: str = ""
    description: str = ""
    code: str = ""
    screenshot_path: str = ""  # 相对于 ui_components 根目录的截图路径


class ComponentScreenshot(BaseModel):
    """组件示例截图元数据。"""

    screenshot_id: str
    rel_path: str  # 相对于 ui_components 根目录，如 screenshots/react-components/button/block_01.png
    kind: Literal["overview", "demo_block", "interactive_state"] = "demo_block"
    label: str = ""
    sha256: str = ""
    width: int = 0
    height: int = 0


class ComponentSpec(BaseModel):
    """单个组件的结构化知识条目（兼容 React H5 与 HarmonyOS ArkUI 双端）。"""

    component_id: str  # 唯一键，如 react-components/button 或 harmony-uikit/my-button
    platform: Literal["react", "harmony"] = "react"  # 目标端别，默认 react 保持历史快照兼容
    section: str  # react-components | react-my | harmony-uikit | harmony-sdk
    section_label: str  # React Mobile | React MY | Harmony UIKit | Harmony SDK
    category: str = ""  # General | Basic | Data | Feedback | Business
    slug: str  # button | switch | nav-bar ...
    name: str  # 组件导出名，如 Button / NavBar
    display_title: str  # 文档标题，如 "Button 按钮"
    package_name: str  # @meetyou/react-components | @meetyou/react-my
    import_statement: str = ""
    doc_url: str
    demo_url: str = ""
    overview: str = ""
    is_overlay: bool = False
    demos: list[ComponentDemo] = Field(default_factory=list)
    props: list[ComponentProp] = Field(default_factory=list)
    extra_notes: list[str] = Field(default_factory=list)
    screenshots: list[ComponentScreenshot] = Field(default_factory=list)
    visual_summary: str = ""
    ui_synonyms: list[str] = Field(default_factory=list)
    typical_scenarios: list[str] = Field(default_factory=list)
    markdown_rel_path: str = ""
    content_hash: str = ""
    crawled_at: str = Field(default_factory=utc_now_iso)

    def prop_names(self) -> set[str]:
        return {p.name.strip() for p in self.props if p.name.strip()}

    def representative_screenshots(self, limit: int = 3) -> list[ComponentScreenshot]:
        """挑选最具代表性的截图用于视觉核验（弹窗类优先 interactive_state）。"""
        if not self.screenshots:
            return []
        if self.is_overlay:
            order = {"interactive_state": 0, "overview": 1, "demo_block": 2}
        else:
            order = {"demo_block": 0, "overview": 1, "interactive_state": 2}
        ranked = sorted(
            self.screenshots,
            key=lambda s: (order.get(s.kind, 9), s.screenshot_id),
        )
        # 若有 interactive_state 且足够，优先返回；否则按顺序补齐
        seen_hashes: set[str] = set()
        picked: list[ComponentScreenshot] = []
        for item in ranked:
            key = item.sha256 or item.rel_path
            if key in seen_hashes:
                continue
            seen_hashes.add(key)
            picked.append(item)
            if len(picked) >= limit:
                break
        return picked

    def compact_catalog_line(self) -> str:
        """用于 Step 1 页面拆解与候选路由的超精简目录行。"""
        synonyms = "、".join(self.ui_synonyms[:6]) if self.ui_synonyms else ""
        visual = self.visual_summary.replace("\n", " ").strip()[:110]
        desc = visual or self.overview.replace("\n", " ").strip()[:80]
        parts = [
            f"`{self.component_id}`",
            f"{self.display_title}",
            f"({self.package_name} · {self.category or self.section_label})",
        ]
        if desc:
            parts.append(f"外观/用途: {desc}")
        if synonyms:
            parts.append(f"别名: {synonyms}")
        return " | ".join(parts)


class CatalogSnapshot(BaseModel):
    """组件库抓取快照索引（持久化在 catalog.json）。"""

    base_url: str
    sections: list[str] = Field(default_factory=lambda: ["react-components", "react-my"])
    updated_at: str = Field(default_factory=utc_now_iso)
    vision_model: str = ""
    components: list[ComponentSpec] = Field(default_factory=list)

    def get(self, component_id_or_name: str) -> ComponentSpec | None:
        key = component_id_or_name.strip().lower()
        if not key:
            return None
        for c in self.components:
            if c.component_id.lower() == key or c.slug.lower() == key or c.name.lower() == key:
                return c
        for c in self.components:
            if key in c.display_title.lower():
                return c
        return None


class SyncReport(BaseModel):
    """组件文档站抓取与同步结果。"""

    base_url: str
    sections: list[str]
    total_discovered: int = 0
    crawled_count: int = 0
    screenshot_count: int = 0
    captioned_count: int = 0
    indexed_count: int = 0
    failed: list[str] = Field(default_factory=list)
    catalog_path: str = ""
    duration_seconds: float = 0.0

    def summary(self) -> str:
        lines = [
            f"✅ 组件文档站同步完成：{self.crawled_count}/{self.total_discovered} 个组件",
            f"- 覆盖板块：{', '.join(self.sections)}",
            f"- 抓取截图：{self.screenshot_count} 张 | 视觉特征描述：{self.captioned_count} 个组件 | 写入 dev_kb 索引：{self.indexed_count} 份",
            f"- 耗时：{self.duration_seconds:.1f}s | 清单：{self.catalog_path}",
        ]
        if self.failed:
            lines.append(f"- 失败项（{len(self.failed)}）：" + "；".join(self.failed[:10]))
        return "\n".join(lines)


class PrototypeRegion(BaseModel):
    """Step 1 从原型图中拆解出的单个 UI 区域。"""

    region_id: str
    name: str
    ui_type: str = "other"
    visible_text: str = ""
    visual_description: str = ""
    bbox_1000: list[int] = Field(default_factory=list)  # [x1, y1, x2, y2], 0..1000
    preliminary_candidates: list[str] = Field(default_factory=list)
    crop_rel_path: str = ""


class RecommendedProp(BaseModel):
    """核验后的组件 Prop 建议（经过 API 表格真值校验）。"""

    prop: str
    value: str
    reason: str = ""
    verified_in_docs: bool = True


class CandidateCheck(BaseModel):
    """单个候选组件的召回与视觉核验记录。"""

    component_id: str
    name: str
    package_name: str
    recall_score: float = 0.0
    recall_sources: list[str] = Field(default_factory=list)
    visual_status: Literal["match", "partial", "mismatch", "uncertain", "skipped"] = "skipped"
    visual_reason: str = ""
    matched_screenshots: list[str] = Field(default_factory=list)


class RegionMatch(BaseModel):
    """单个原型区域的最终组件复用建议。"""

    region: PrototypeRegion
    reuse_decision: Literal["direct_reuse", "reuse_with_customization", "custom_build"] = "custom_build"
    confidence: Literal["high", "medium", "low"] = "low"
    matched_component_id: str = ""
    matched_component_name: str = ""
    matched_display_title: str = ""
    package_name: str = ""
    import_statement: str = ""
    doc_url: str = ""
    visual_match_reason: str = ""
    customization_notes: str = ""
    recommended_props: list[RecommendedProp] = Field(default_factory=list)
    unverified_props_removed: list[str] = Field(default_factory=list)
    jsx_snippet: str = ""
    matched_screenshots: list[str] = Field(default_factory=list)
    candidates_checked: list[CandidateCheck] = Field(default_factory=list)


class PrototypeMatchReport(BaseModel):
    """整张原型图的完整组件识别与复用报告。"""

    run_id: str
    platform: str = "react"
    detected_page_type: Literal["h5_web", "harmony_native", "mobile_generic", "unknown"] = "unknown"
    page_type_reason: str = ""
    created_at: str = Field(default_factory=utc_now_iso)
    prototype_image_rel_path: str = ""
    prototype_width: int = 0
    prototype_height: int = 0
    user_hint: str = ""
    vision_model: str = ""
    catalog_component_count: int = 0
    total_regions: int = 0
    direct_reuse_count: int = 0
    reuse_with_customization_count: int = 0
    custom_build_count: int = 0
    matches: list[RegionMatch] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    def to_markdown(self, asset_url_prefix: str = "") -> str:
        """渲染成面向研发实战的 Markdown 报告（同时适用于 MCP 与 Web UI，兼容 React TSX 与 Harmony ArkTS）。"""
        reusable = self.direct_reuse_count + self.reuse_with_customization_count
        ratio = f"{(reusable / self.total_regions * 100):.0f}%" if self.total_regions else "0%"
        is_harmony = self.platform == "harmony"
        title = "## 鸿蒙原生 ArkUI 原型图组件复用识别报告" if is_harmony else "## H5 React 原型图组件复用识别报告"
        pkg_header = "模块" if is_harmony else "包名"
        code_fence = "arkts" if is_harmony else "tsx"
        page_type_labels = {
            "h5_web": "🌐 H5 Web 页面",
            "harmony_native": "📱 鸿蒙原生页面",
            "mobile_generic": "📲 通用移动端原型（H5 / 原生均可实现）",
            "unknown": "未判别",
        }
        lines = [
            title,
            "",
            f"- **分析目标端别**：{'📱 HarmonyOS 原生 (ArkTS / UIKit)' if is_harmony else '🌐 H5 页面 (React / TSX)'} | "
            f"**检测区域数**：{self.total_regions} 个 | "
            f"**可直接复用**：{self.direct_reuse_count} | "
            f"**微调可复用**：{self.reuse_with_customization_count} | "
            f"**建议自研**：{self.custom_build_count}（可复用率 **{ratio}**）",
            f"- **组件库规模**：{self.catalog_component_count} 个已入库组件 | **视觉模型**：`{self.vision_model or 'N/A'}`",
        ]
        if self.detected_page_type and self.detected_page_type != "unknown":
            pt_label = page_type_labels.get(self.detected_page_type, self.detected_page_type)
            reason_suffix = f"（{self.page_type_reason}）" if self.page_type_reason else ""
            lines.append(f"- **页面形态判别**：{pt_label}{reason_suffix}")
        if self.user_hint:
            lines.append(f"- **关注重点**：{self.user_hint}")
        if self.warnings:
            lines.append("- **提示**：" + "；".join(self.warnings))

        if not self.matches:
            lines.append("\n未在原型图中检测到可分析的 UI 组件区域。")
            return "\n".join(lines)

        decision_badge = {
            "direct_reuse": "✅ 可直接复用",
            "reuse_with_customization": "🛠️ 微调样式后复用",
            "custom_build": "🧱 建议自研（无匹配组件）",
        }

        lines.append("\n### 总览清单\n")
        lines.append(f"| 区域 | 原型元素 | 判定 | 推荐组件 | {pkg_header} | 置信度 |")
        lines.append("| :--- | :--- | :--- | :--- | :--- | :--- |")
        for m in self.matches:
            comp_col = (
                f"`{m.matched_component_name}` ({m.matched_display_title})"
                if m.matched_component_id
                else "—"
            )
            pkg_col = f"`{m.package_name}`" if m.package_name else "—"
            lines.append(
                f"| `{m.region.region_id}` | {m.region.name} | "
                f"{decision_badge.get(m.reuse_decision, m.reuse_decision)} | "
                f"{comp_col} | {pkg_col} | `{m.confidence}` |"
            )

        lines.append("\n### 逐区域详细核验与 Props 建议")
        for m in self.matches:
            badge = decision_badge.get(m.reuse_decision, m.reuse_decision)
            lines.append(f"\n#### {m.region.region_id} · {m.region.name} — {badge}")
            if m.region.visible_text:
                lines.append(f"- **原型文案**：{m.region.visible_text}")
            if m.region.visual_description:
                lines.append(f"- **原型视觉特征**：{m.region.visual_description}")
            if m.region.bbox_1000 and len(m.region.bbox_1000) == 4:
                lines.append(f"- **区域位置（0~1000 归一化）**：`{m.region.bbox_1000}`")

            if m.matched_component_id:
                lines.append(
                    f"- **推荐组件**：`{m.matched_component_name}`（`{m.matched_component_id}`） · 文档：{m.doc_url}"
                )
                if m.import_statement:
                    lines.append(f"- **导入方式**：`{m.import_statement}`")
                if m.visual_match_reason:
                    lines.append(f"- **视觉核验依据**：{m.visual_match_reason}")
                if m.customization_notes:
                    lines.append(f"- **微调/注意事项**：{m.customization_notes}")

                if m.recommended_props:
                    lines.append("\n| Prop | 建议值 | 说明 | 文档核验 |")
                    lines.append("| :--- | :--- | :--- | :--- |")
                    for p in m.recommended_props:
                        flag = "✅ 已核验" if p.verified_in_docs else "⚠️ 透传/扩展"
                        lines.append(f"| `{p.prop}` | `{p.value}` | {p.reason} | {flag} |")

                if m.unverified_props_removed:
                    lines.append(
                        "- **已自动过滤未在文档声明的 Props**："
                        + ", ".join(f"`{x}`" for x in m.unverified_props_removed)
                    )

                if m.jsx_snippet:
                    lines.append(f"\n```{code_fence}\n{m.jsx_snippet.strip()}\n```")

                if m.matched_screenshots and asset_url_prefix:
                    shots = ", ".join(f"{asset_url_prefix}/{s.lstrip('/')}" for s in m.matched_screenshots)
                    lines.append(f"- **对照示例图**：{shots}")
            else:
                if m.visual_match_reason:
                    lines.append(f"- **不复用原因**：{m.visual_match_reason}")
                if m.candidates_checked:
                    checked = "；".join(
                        f"`{c.component_id}`({c.visual_status}: {c.visual_reason or '已比对'})"
                        for c in m.candidates_checked
                    )
                    lines.append(f"- **已核验候选**：{checked}")

        return "\n".join(lines)
