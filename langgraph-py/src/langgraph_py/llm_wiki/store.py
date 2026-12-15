"""LLM Wiki Markdown 文件仓管理（独立模块，对 dev_kb / doc_chunking / gitlab_code 零依赖）。

目录结构（默认落盘于项目根目录 `data/llm_wiki_data/`，可通过 `LLM_WIKI_DIR` 覆盖）：
    data/llm_wiki_data/
    ├── index.md              # 全局总导航目录（自动维护，人类和 Agent 一眼总览）
    ├── log.md                # 时间线变更日志
    ├── troubleshooting/      # 排障案例复盘（报错指纹 / 根因 / 修复方案）
    └── topics/               # 跨文档专题与最佳实践汇总
"""

from __future__ import annotations

from datetime import datetime
import hashlib
import os
from pathlib import Path
import re
from typing import Literal

from pydantic import BaseModel, Field

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_WIKI_DIR = _PROJECT_ROOT / "data" / "llm_wiki_data"

WikiCategory = Literal["troubleshooting", "topics"]
VALID_CATEGORIES: tuple[WikiCategory, ...] = ("troubleshooting", "topics")
CATEGORY_LABELS: dict[str, str] = {
    "troubleshooting": "排障案例（troubleshooting/）",
    "topics": "专题与规范（topics/）",
}

_WIKILINK_RE = re.compile(r"\[\[([^\[\]|\\]+?)(?:\\?\|[^\[\]]+)?\]\]")
_FRONTMATTER_RE = re.compile(r"^---\s*\n([\s\S]*?)\n---\s*\n?", re.MULTILINE)


class WikiPageMeta(BaseModel):
    """单篇 Wiki 页面的元信息摘要。"""

    rel_path: str
    slug: str
    category: str
    title: str
    summary: str = ""
    tags: list[str] = Field(default_factory=list)
    updated_at: str = ""
    wikilinks: list[str] = Field(default_factory=list)


def slugify_title(title: str) -> str:
    """将中英文标题转为稳定、可读的文件名 slug（保留中文字符与字母数字）。"""
    cleaned = re.sub(r"[^\w\u4e00-\u9fff-]+", "-", (title or "").strip().lower())
    cleaned = re.sub(r"-{2,}", "-", cleaned).strip("-_")
    if not cleaned:
        digest = hashlib.sha1((title or "note").encode("utf-8")).hexdigest()[:8]
        return f"note-{digest}"
    return cleaned[:64]


def extract_wikilinks(markdown: str) -> list[str]:
    """提取 Markdown 中的 `[[目标页]]` 双链列表（去重保序）。"""
    seen: set[str] = set()
    out: list[str] = []
    for m in _WIKILINK_RE.finditer(markdown or ""):
        target = m.group(1).strip()
        if target and target not in seen:
            seen.add(target)
            out.append(target)
    return out


def parse_frontmatter(markdown: str) -> tuple[dict[str, str], str]:
    """解析轻量 YAML 风格 Frontmatter（不引入 PyYAML 额外依赖）。"""
    m = _FRONTMATTER_RE.match(markdown or "")
    if not m:
        return {}, markdown or ""
    meta: dict[str, str] = {}
    for line in m.group(1).splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        key = k.strip().lower()
        val = v.strip().strip('"').strip("'")
        if key:
            meta[key] = val
    return meta, markdown[m.end() :]


def render_frontmatter(
    *,
    title: str,
    category: str,
    summary: str = "",
    tags: list[str] | None = None,
    updated_at: str | None = None,
    sources: list[str] | None = None,
) -> str:
    ts = updated_at or datetime.now().strftime("%Y-%m-%d %H:%M")
    tag_str = ", ".join(t.strip() for t in (tags or []) if t.strip())
    src_str = ", ".join(s.strip() for s in (sources or []) if s.strip())
    lines = [
        "---",
        f"title: {title.strip()}",
        f"category: {category}",
        f"updated_at: {ts}",
    ]
    if summary.strip():
        lines.append(f"summary: {summary.strip().replace(chr(10), ' ')}")
    if tag_str:
        lines.append(f"tags: {tag_str}")
    if src_str:
        lines.append(f"sources: {src_str}")
    lines.append("---\n")
    return "\n".join(lines)


class WikiStore:
    """人类可读的 Markdown LLM Wiki 文件仓。"""

    def __init__(self, wiki_dir: str | Path | None = None) -> None:
        raw_dir = wiki_dir or os.getenv("LLM_WIKI_DIR") or DEFAULT_WIKI_DIR
        self.root = Path(raw_dir).resolve()
        self.ensure_initialized()

    def ensure_initialized(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        for cat in VALID_CATEGORIES:
            (self.root / cat).mkdir(parents=True, exist_ok=True)

        index_path = self.root / "index.md"
        if not index_path.exists():
            self.rebuild_index()

        log_path = self.root / "log.md"
        if not log_path.exists():
            now = datetime.now().strftime("%Y-%m-%d %H:%M")
            log_path.write_text(
                f"# LLM Wiki 变更日志\n\n- `{now}` [INIT] 初始化 LLM Wiki 目录结构（`troubleshooting/`、`topics/`）。\n",
                encoding="utf-8",
            )

    def _safe_resolve(self, rel_path: str) -> Path:
        raw = (rel_path or "").strip()
        if not raw or raw.startswith(("/", "\\")) or Path(raw).is_absolute():
            raise ValueError(f"非法 Wiki 路径: {rel_path!r}")
        if ".." in Path(raw).parts:
            raise ValueError(f"非法 Wiki 路径: {rel_path!r}")
        full = (self.root / raw).resolve()
        if full != self.root and self.root not in full.parents:
            raise ValueError(f"路径越界: {rel_path!r}")
        return full

    def list_pages(self, category: str | None = None) -> list[WikiPageMeta]:
        """列出所有内容页（`troubleshooting/*.md` 与 `topics/*.md`），按更新时间倒序。"""
        cats = [category] if category in VALID_CATEGORIES else list(VALID_CATEGORIES)
        pages: list[WikiPageMeta] = []
        for cat in cats:
            folder = self.root / cat
            if not folder.exists():
                continue
            for md_file in sorted(folder.glob("*.md")):
                text = md_file.read_text(encoding="utf-8")
                meta, body = parse_frontmatter(text)
                title = meta.get("title") or ""
                if not title:
                    for line in body.splitlines():
                        s = line.strip()
                        if s.startswith("# "):
                            title = s[2:].strip()
                            break
                title = title or md_file.stem
                summary = meta.get("summary") or ""
                if not summary:
                    for line in body.splitlines():
                        s = line.strip()
                        if s and not s.startswith(("#", ">", "---", "|", "```")):
                            summary = s[:100]
                            break
                tags = [t.strip() for t in meta.get("tags", "").replace("，", ",").split(",") if t.strip()]
                updated_at = meta.get("updated_at") or datetime.fromtimestamp(md_file.stat().st_mtime).strftime(
                    "%Y-%m-%d %H:%M"
                )
                pages.append(
                    WikiPageMeta(
                        rel_path=f"{cat}/{md_file.name}",
                        slug=md_file.stem,
                        category=cat,
                        title=title,
                        summary=summary,
                        tags=tags,
                        updated_at=updated_at,
                        wikilinks=extract_wikilinks(body),
                    )
                )
        pages.sort(key=lambda p: (p.updated_at, p.rel_path), reverse=True)
        return pages

    def read_index(self) -> str:
        self.ensure_initialized()
        return (self.root / "index.md").read_text(encoding="utf-8")

    def read_log(self) -> str:
        self.ensure_initialized()
        return (self.root / "log.md").read_text(encoding="utf-8")

    def resolve_page_path(self, page_ref: str) -> str | None:
        """支持按相对路径（`troubleshooting/foo.md`）、裸 slug（`foo`）或标题查找页面。"""
        cleaned = (page_ref or "").strip().lstrip("/")
        if not cleaned:
            return None
        if cleaned in ("index.md", "log.md"):
            return cleaned
        candidate = cleaned if cleaned.endswith(".md") else f"{cleaned}.md"
        try:
            full = self._safe_resolve(candidate)
            if full.exists() and full.is_file():
                return str(full.relative_to(self.root)).replace("\\", "/")
        except ValueError:
            pass

        lower_ref = cleaned.removesuffix(".md").lower()
        for page in self.list_pages():
            if page.slug.lower() == lower_ref or page.title.lower() == lower_ref:
                return page.rel_path
        return None

    def read_page(self, page_ref: str) -> tuple[str, str] | None:
        resolved = self.resolve_page_path(page_ref)
        if not resolved:
            return None
        full = self._safe_resolve(resolved)
        if not full.exists():
            return None
        return resolved, full.read_text(encoding="utf-8")

    def write_page(
        self,
        *,
        title: str,
        body_markdown: str,
        category: WikiCategory = "troubleshooting",
        summary: str = "",
        tags: list[str] | None = None,
        sources: list[str] | None = None,
        slug: str | None = None,
        log_action: str = "DISTILL",
    ) -> tuple[str, Path, str]:
        """写入或覆盖一篇 Wiki 页面，并自动刷新 `index.md` 与追加 `log.md`。"""
        if category not in VALID_CATEGORIES:
            category = "topics"
        final_slug = slugify_title(slug or title)
        rel_path = f"{category}/{final_slug}.md"
        full_path = self._safe_resolve(rel_path)
        action = "updated" if full_path.exists() else "added"

        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        clean_body = body_markdown.strip()
        # 如果 body 已包含 frontmatter，先剥离避免重复
        _, clean_body = parse_frontmatter(clean_body)
        if not clean_body.lstrip().startswith("# "):
            clean_body = f"# {title.strip()}\n\n{clean_body}"

        full_md = (
            render_frontmatter(
                title=title.strip(),
                category=category,
                summary=summary.strip(),
                tags=tags,
                updated_at=now,
                sources=sources,
            )
            + "\n"
            + clean_body.strip()
            + "\n"
        )
        full_path.parent.mkdir(parents=True, exist_ok=True)
        full_path.write_text(full_md, encoding="utf-8")

        self.rebuild_index()
        self.append_log(log_action, f"`{rel_path}` — {title.strip()}" + (f"（{summary.strip()}）" if summary.strip() else ""))
        return rel_path, full_path, action

    def rebuild_index(self) -> Path:
        """基于当前磁盘上的所有 Wiki 页面确定性重建 `index.md`（0 LLM 费用，永不遗漏）。"""
        pages = self.list_pages()
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        lines = [
            "# LLM Wiki 总导航目录（`index.md`）",
            "",
            f"> 共沉淀 **{len(pages)}** 篇知识页 ｜ 最近更新：`{now}`  ",
            "> 用法：排障或查跨文档业务时先看本目录，点击/读取对应页面；新排查出的结论可一键沉淀回本库。",
            "",
        ]

        for cat in VALID_CATEGORIES:
            cat_pages = [p for p in pages if p.category == cat]
            lines.append(f"## {CATEGORY_LABELS[cat]}（{len(cat_pages)}）")
            lines.append("")
            if not cat_pages:
                lines.append("_暂无页面，可在 Web 聊天回复下方点击「📌 沉淀到 Wiki」或调用 `wiki_save_note` 沉淀。_")
                lines.append("")
                continue
            lines.append("| 标题 | 页面 | 摘要 | 标签 | 更新时间 |")
            lines.append("| :--- | :--- | :--- | :--- | :--- |")
            for p in cat_pages:
                safe_title = p.title.replace("|", "｜")
                safe_summary = (p.summary or "-").replace("|", "｜")
                safe_tags = ", ".join(f"`{t}`" for t in p.tags[:4]) or "-"
                lines.append(f"| {safe_title} | [[{p.rel_path}]] | {safe_summary} | {safe_tags} | `{p.updated_at}` |")
            lines.append("")

        index_path = self.root / "index.md"
        index_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
        return index_path

    def append_log(self, action: str, detail: str) -> None:
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        log_path = self.root / "log.md"
        if not log_path.exists():
            log_path.write_text("# LLM Wiki 变更日志\n\n", encoding="utf-8")
        with log_path.open("a", encoding="utf-8") as f:
            f.write(f"- `{now}` [{action.upper()}] {detail}\n")
