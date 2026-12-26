"""UI 组件知识库本地存储、Markdown 导出、视觉描述缓存与离线关键词检索。"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any

from .models import CatalogSnapshot, ComponentSpec, PrototypeMatchReport, utc_now_iso

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_UI_COMPONENTS_DIR = _PROJECT_ROOT / "data" / "dev_kb_data" / "ui_components"
DEFAULT_HARMONY_UI_COMPONENTS_DIR = _PROJECT_ROOT / "data" / "dev_kb_data" / "harmony_ui_components"
DEFAULT_UI_COMPONENTS_KB_ID = "ui_components"
DEFAULT_HARMONY_UI_COMPONENTS_KB_ID = "harmony_ui_components"
DEFAULT_DOCS_BASE_URL = "https://static.seeyouyima.com/meetyou-react-packages/index.html"

_TOKEN_RE = re.compile(r"[a-zA-Z0-9_-]+|[\u4e00-\u9fff]{1,4}")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def render_component_markdown(spec: ComponentSpec) -> str:
    """将组件结构化定义渲染为适合 `dev_kb`（`doc_chunking`）切片与检索的 Markdown 文档。"""
    is_harmony = spec.platform == "harmony"
    pkg_label = "所属 HAR 模块" if is_harmony else "NPM 包名"
    doc_label = "源码路径" if is_harmony else "在线文档"
    code_fence = "arkts" if is_harmony else "tsx"
    lines = [
        f"# {spec.display_title}（`{spec.name}`）",
        "",
        f"- **组件 ID**: `{spec.component_id}`",
        f"- **目标平台**: {'HarmonyOS Next (ArkTS / ArkUI)' if is_harmony else 'React H5'}",
        f"- **所属板块**: {spec.section_label} / {spec.category or 'General'}",
        f"- **{pkg_label}**: `{spec.package_name}`",
        f"- **导入语句**: `{spec.import_statement or f'import {{ {spec.name} }} from {spec.package_name!r};'}`",
        f"- **组件形态**: {'交互浮层/弹窗类组件（触发后弹出）' if spec.is_overlay else '页面内嵌展示/交互组件'}",
        f"- **{doc_label}**: {spec.doc_url}",
    ]
    if spec.demo_url:
        lines.append(f"- **Demo 模拟器**: {spec.demo_url}")

    if spec.overview:
        lines.extend(["", "## 概述", "", spec.overview.strip()])

    if spec.visual_summary or spec.ui_synonyms or spec.typical_scenarios:
        lines.extend(["", "## 视觉特征与原型识别线索", ""])
        if spec.visual_summary:
            lines.append(f"**外观与结构特征**：{spec.visual_summary.strip()}")
        if spec.ui_synonyms:
            lines.append(f"\n**常见原型叫法 / 同义词**：{'、'.join(spec.ui_synonyms)}")
        if spec.typical_scenarios:
            lines.append("\n**典型复用场景**：")
            for sc in spec.typical_scenarios:
                lines.append(f"- {sc}")

    if spec.screenshots:
        lines.extend(["", "## 示例截图清单", ""])
        for shot in spec.screenshots:
            label = shot.label or shot.screenshot_id
            lines.append(
                f"- `{shot.screenshot_id}` ({shot.kind}): {label} — `{shot.rel_path}` ({shot.width}x{shot.height})"
            )

    if spec.props:
        lines.extend(["", "## Props / API 参数表", ""])
        # 按 API 子章节分组输出完整表格
        grouped: dict[str, list] = {}
        for p in spec.props:
            grouped.setdefault(p.section or "API", []).append(p)
        for sec_name, prop_list in grouped.items():
            if len(grouped) > 1 or sec_name != "API":
                lines.extend([f"### {sec_name}", ""])
            lines.append("| 参数 | 说明 | 类型 | 默认值 |")
            lines.append("| :--- | :--- | :--- | :--- |")
            for p in prop_list:
                name = p.name.replace("|", "\\|")
                desc = p.description.replace("|", "\\|").replace("\n", " ")
                typ = p.type.replace("|", "\\|").replace("\n", " ")
                default = (p.default or "--").replace("|", "\\|").replace("\n", " ")
                lines.append(f"| `{name}` | {desc} | `{typ}` | `{default}` |")
            lines.append("")

    if spec.extra_notes:
        lines.extend(["## 补充说明与透传能力", ""])
        for note in spec.extra_notes:
            lines.append(f"- {note.strip()}")

    if spec.demos:
        lines.extend(["", "## 用法示例（Demos）", ""])
        for demo in spec.demos:
            title = demo.title or f"示例 {demo.index}"
            lines.append(f"### {title}")
            if demo.description:
                lines.extend(["", demo.description.strip()])
            if demo.screenshot_path:
                lines.append(f"\n- 对应示例截图：`{demo.screenshot_path}`")
            if demo.code:
                lines.extend(["", f"```{code_fence}", demo.code.strip(), "```"])
            lines.append("")

    return "\n".join(lines).strip() + "\n"


def _tokenize(text: str) -> set[str]:
    low = (text or "").lower()
    tokens: set[str] = set()
    for m in _TOKEN_RE.findall(low):
        tokens.add(m)
        if len(m) >= 2 and all("\u4e00" <= ch <= "\u9fff" for ch in m):
            # 添加中文二字切分，提升模糊匹配召回
            for i in range(len(m) - 1):
                tokens.add(m[i : i + 2])
    return tokens


class ComponentCatalogStore:
    """管理独立组件库数据目录（H5 默认 `data/dev_kb_data/ui_components/`，鸿蒙默认 `data/dev_kb_data/harmony_ui_components/`）。"""

    def __init__(self, root_dir: str | Path | None = None, *, platform: str = "react") -> None:
        self.platform = "harmony" if (platform or "").strip().lower() == "harmony" else "react"
        if root_dir:
            target = Path(root_dir)
        elif self.platform == "harmony":
            env_hm = os.getenv("HARMONY_UI_COMPONENTS_DIR", "").strip()
            target = Path(env_hm) if env_hm else DEFAULT_HARMONY_UI_COMPONENTS_DIR
        else:
            env_dir = os.getenv("UI_COMPONENTS_DIR", "").strip()
            target = Path(env_dir) if env_dir else DEFAULT_UI_COMPONENTS_DIR
        if not target.is_absolute():
            target = (_PROJECT_ROOT / target).resolve()
        self.root = target
        self.screenshots_dir = self.root / "screenshots"
        self.markdown_dir = self.root / "markdown"
        self.match_runs_dir = self.root / "match_runs"
        self.catalog_path = self.root / "catalog.json"
        self.captions_cache_path = self.root / "captions_cache.json"

    def ensure_dirs(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.screenshots_dir.mkdir(parents=True, exist_ok=True)
        self.markdown_dir.mkdir(parents=True, exist_ok=True)
        self.match_runs_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Catalog 持久化
    # ------------------------------------------------------------------
    def load_catalog(self) -> CatalogSnapshot:
        if not self.catalog_path.exists():
            return CatalogSnapshot(base_url=DEFAULT_DOCS_BASE_URL)
        return CatalogSnapshot.model_validate_json(self.catalog_path.read_text(encoding="utf-8"))

    def save_catalog(self, snapshot: CatalogSnapshot) -> Path:
        self.ensure_dirs()
        snapshot.updated_at = utc_now_iso()
        tmp = self.catalog_path.with_suffix(".json.tmp")
        tmp.write_text(snapshot.model_dump_json(indent=2), encoding="utf-8")
        tmp.replace(self.catalog_path)
        return self.catalog_path

    def write_component_markdown(self, spec: ComponentSpec) -> Path:
        self.ensure_dirs()
        filename = f"{spec.section}__{spec.slug}.md"
        rel = f"markdown/{filename}"
        abs_path = self.root / rel
        md = render_component_markdown(spec)
        abs_path.write_text(md, encoding="utf-8")
        spec.markdown_rel_path = rel
        return abs_path

    def list_markdown_files(self) -> list[Path]:
        if not self.markdown_dir.exists():
            return []
        return sorted(p for p in self.markdown_dir.glob("*.md") if p.is_file())

    # ------------------------------------------------------------------
    # 视觉描述缓存（按截图+模型哈希复用，二次同步 0 费用）
    # ------------------------------------------------------------------
    def load_captions_cache(self) -> dict[str, dict[str, Any]]:
        if not self.captions_cache_path.exists():
            return {}
        try:
            data = json.loads(self.captions_cache_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def save_captions_cache(self, cache: dict[str, dict[str, Any]]) -> None:
        self.ensure_dirs()
        tmp = self.captions_cache_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.captions_cache_path)

    # ------------------------------------------------------------------
    # 资产路径解析（含防路径穿越校验，供 Web API 静态图片输出）
    # ------------------------------------------------------------------
    def resolve_asset_path(self, rel_path: str) -> Path | None:
        cleaned = (rel_path or "").strip().lstrip("/")
        if not cleaned or ".." in Path(cleaned).parts:
            return None
        candidate = (self.root / cleaned).resolve()
        root_resolved = self.root.resolve()
        if candidate == root_resolved or root_resolved not in candidate.parents:
            return None
        if not candidate.exists() or not candidate.is_file():
            return None
        return candidate

    def save_match_report(self, report: PrototypeMatchReport) -> Path:
        run_dir = self.match_runs_dir / report.run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        report_json = run_dir / "report.json"
        report_md = run_dir / "report.md"
        report_json.write_text(report.model_dump_json(indent=2), encoding="utf-8")
        report_md.write_text(report.to_markdown(), encoding="utf-8")
        return report_json

    def load_match_report(self, run_id: str) -> PrototypeMatchReport | None:
        safe_id = re.sub(r"[^a-zA-Z0-9_-]", "", run_id or "")
        if not safe_id:
            return None
        p = self.match_runs_dir / safe_id / "report.json"
        if not p.exists():
            return None
        return PrototypeMatchReport.model_validate_json(p.read_text(encoding="utf-8"))

    # ------------------------------------------------------------------
    # 本地零依赖多字段检索引擎（无需 Milvus 锁也可毫秒检索）
    # ------------------------------------------------------------------
    def search_local(
        self,
        query: str,
        *,
        top_k: int = 5,
        section: str = "",
        platform: str = "",
        catalog: CatalogSnapshot | None = None,
    ) -> list[tuple[ComponentSpec, float]]:
        snap = catalog or self.load_catalog()
        comps = snap.components
        if platform and platform.strip().lower() in ("react", "harmony"):
            plat = platform.strip().lower()
            comps = [c for c in comps if c.platform == plat]
        if section:
            sec = section.strip().lower()
            comps = [c for c in comps if c.section.lower() == sec or c.section_label.lower() == sec]
        if not comps:
            return []

        q_low = (query or "").strip().lower()
        q_tokens = _tokenize(q_low)
        if not q_tokens:
            return [(c, 0.0) for c in comps[:top_k]]

        scored: list[tuple[ComponentSpec, float]] = []
        for comp in comps:
            score = 0.0
            # 1. 组件名/slug/标题精确或子串加权
            name_blob = f"{comp.component_id} {comp.name} {comp.slug} {comp.display_title} {comp.category}".lower()
            if comp.slug.lower() in q_low or comp.name.lower() in q_low:
                score += 10.0
            for t in q_tokens:
                if t in name_blob:
                    score += 3.5

            # 2. 同义词强加权
            syn_blob = " ".join(comp.ui_synonyms).lower()
            syn_tokens = _tokenize(syn_blob)
            score += 3.0 * len(q_tokens & syn_tokens)
            for syn in comp.ui_synonyms:
                s_low = syn.strip().lower()
                if s_low and s_low in q_low:
                    score += 5.0

            # 3. 视觉描述 + 概述 + 场景
            visual_blob = " ".join(
                [comp.overview, comp.visual_summary, " ".join(comp.typical_scenarios)]
            )
            visual_tokens = _tokenize(visual_blob)
            score += 1.5 * len(q_tokens & visual_tokens)

            # 4. Props 名称与说明
            props_blob = " ".join(f"{p.name} {p.description}" for p in comp.props)
            props_tokens = _tokenize(props_blob)
            score += 1.2 * len(q_tokens & props_tokens)

            # 5. Demo 标题与说明
            demo_blob = " ".join(f"{d.title} {d.description}" for d in comp.demos)
            demo_tokens = _tokenize(demo_blob)
            score += 0.8 * len(q_tokens & demo_tokens)

            if score > 0:
                scored.append((comp, round(score, 3)))

        scored.sort(key=lambda item: (-item[1], item[0].component_id))
        return scored[: max(1, top_k)]
