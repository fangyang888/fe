"""LLM Wiki 核心三闭环引擎：Distill（问答沉淀）/ Ingest（按需编译）/ Lint（巡检治理）。

独立模块，对 `dev_kb` / `doc_chunking` / `gitlab_code` 零依赖。

命令行用法：
    uv run python -m langgraph_py.llm_wiki.compiler --index
    uv run python -m langgraph_py.llm_wiki.compiler --lint --fix
    uv run python -m langgraph_py.llm_wiki.compiler --ingest /path/to/note.md --category topics
"""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import re
from typing import Any, Callable, Literal

from dotenv import load_dotenv
from pydantic import BaseModel, Field

from .store import VALID_CATEGORIES, WikiCategory, WikiStore, extract_wikilinks

_TROUBLESHOOT_HINT_RE = re.compile(
    r"(报错|异常|崩溃|失败|500|502|504|403|404|timeout|error|exception|undefined|null|stack|排查|定位|修复|bug|坑)",
    re.IGNORECASE,
)


class WikiDistillResult(BaseModel):
    """问答沉淀或单篇编译的产出结果。"""

    rel_path: str
    abs_path: str
    title: str
    category: str
    summary: str
    tags: list[str] = Field(default_factory=list)
    action: str  # added | updated
    used_llm: bool = False


class WikiLintIssue(BaseModel):
    severity: Literal["warning", "error", "info"] = "warning"
    kind: str
    page: str
    message: str


class WikiLintReport(BaseModel):
    wiki_dir: str
    total_pages: int
    issues: list[WikiLintIssue] = Field(default_factory=list)
    index_rebuilt: bool = False
    llm_audit: str = ""

    def to_markdown(self) -> str:
        lines = [
            "### 🩺 LLM Wiki 巡检报告",
            f"- **目录**：`{self.wiki_dir}`",
            f"- **页面总数**：{self.total_pages} 篇",
            f"- **发现问题**：{len(self.issues)} 项" + ("（已自动重建 `index.md`）" if self.index_rebuilt else ""),
        ]
        if not self.issues:
            lines.append("\n✅ 结构健康：未发现断链、孤儿页、重复标题或超期页面。")
        else:
            lines.append("")
            for idx, it in enumerate(self.issues, start=1):
                icon = "❌" if it.severity == "error" else ("⚠️" if it.severity == "warning" else "ℹ️")
                lines.append(f"{idx}. {icon} **[{it.kind}]** `{it.page}`：{it.message}")
        if self.llm_audit:
            lines.extend(["", "#### 🤖 LLM 语义巡检建议", self.llm_audit.strip()])
        return "\n".join(lines)


def _default_llm_call(system_prompt: str, user_prompt: str) -> str:
    load_dotenv()
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("未配置 OPENAI_API_KEY")
    from openai import OpenAI

    client = OpenAI(base_url=os.getenv("OPENAI_BASE_URL"), api_key=api_key)
    model = os.getenv("OPENAI_DEFAULT_MODEL") or "gpt-4o-mini"
    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.1,
        max_tokens=2400,
    )
    return (resp.choices[0].message.content or "").strip()


def _parse_json_object(raw: str) -> dict[str, Any] | None:
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", (raw or "").strip(), flags=re.IGNORECASE | re.DOTALL).strip()
    m = re.search(r"\{[\s\S]*\}", text)
    if m:
        text = m.group(0)
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _guess_category(text: str, requested: str = "auto") -> WikiCategory:
    if requested in VALID_CATEGORIES:
        return requested  # type: ignore[return-value]
    if _TROUBLESHOOT_HINT_RE.search(text or ""):
        return "troubleshooting"
    return "topics"


def distill_qa_to_wiki(
    store: WikiStore,
    *,
    question: str,
    answer: str,
    category: str = "auto",
    title: str = "",
    sources: list[str] | None = None,
    use_llm: bool = True,
    llm_fn: Callable[[str, str], str] | None = None,
) -> WikiDistillResult:
    """将一轮高价值问答/排障结论提炼为结构化 Markdown Wiki 页，更新 index.md 与 log.md。"""
    q = (question or "").strip()
    a = (answer or "").strip()
    if not a:
        raise ValueError("回答内容为空，无法沉淀到 Wiki")

    inferred_cat = _guess_category(f"{q}\n{a}", category)
    existing_pages = store.list_pages()
    existing_catalog = [f"- `{p.rel_path}`: {p.title} ({p.summary})" for p in existing_pages[:40]]

    final_title = title.strip() or (q[:40] if q else "未命名知识笔记")
    final_cat: WikiCategory = inferred_cat
    final_summary = q[:80] if q else final_title
    final_tags: list[str] = []
    final_body = ""
    used_llm = False

    if use_llm:
        caller = llm_fn or _default_llm_call
        sys_prompt = (
            "你是严谨的团队技术 Wiki 维护者。请将研发问答/排障结论提炼为可长期复用的精炼 Markdown 页面。\n"
            "严格只返回 JSON 对象，字段如下：\n"
            '{"title": "简洁中文标题(6~28字)", "category": "troubleshooting 或 topics", '
            '"summary": "一句话摘要(12~50字)", "tags": ["标签1", "标签2"], '
            '"body_markdown": "结构化正文 Markdown（不含 frontmatter；保留精确协议路径、参数名、仓库与文件行号；可引用已有页面 [[rel_path|标题]]）"}\n'
            "注意：不要编造原文中没有出现的接口、字段或代码路径。"
        )
        user_prompt = (
            f"【指定分类提示】{category}（auto 表示由你判断 troubleshooting 或 topics）\n"
            + (f"【已有 Wiki 目录参考（避免重复，可建立双链）】\n" + "\n".join(existing_catalog) + "\n\n" if existing_catalog else "")
            + f"【用户提问】\n{q or '（无）'}\n\n"
            + f"【已验证回答/排障结论】\n{a}\n"
            + (f"\n【引用来源】{', '.join(sources)}\n" if sources else "")
        )
        try:
            raw = caller(sys_prompt, user_prompt)
            parsed = _parse_json_object(raw)
            if parsed and str(parsed.get("body_markdown") or "").strip():
                if not title.strip() and parsed.get("title"):
                    final_title = str(parsed["title"]).strip()
                cat_val = str(parsed.get("category") or "").strip()
                if category == "auto" and cat_val in VALID_CATEGORIES:
                    final_cat = cat_val  # type: ignore[assignment]
                if parsed.get("summary"):
                    final_summary = str(parsed["summary"]).strip()
                raw_tags = parsed.get("tags")
                if isinstance(raw_tags, list):
                    final_tags = [str(t).strip() for t in raw_tags if str(t).strip()][:6]
                final_body = str(parsed["body_markdown"]).strip()
                used_llm = True
        except Exception:
            used_llm = False

    if not final_body:
        # 确定性兜底模板（0 LLM 费用或离线可用）
        if final_cat == "troubleshooting":
            final_body = (
                f"## 问题现象\n\n{q or '（待补充）'}\n\n"
                f"## 根因与解决方案\n\n{a}\n"
            )
            final_tags = final_tags or ["排障复盘"]
        else:
            final_body = (
                f"## 背景问题\n\n{q or '（待补充）'}\n\n"
                f"## 核心结论\n\n{a}\n"
            )
            final_tags = final_tags or ["专题笔记"]

    rel_path, abs_path, action = store.write_page(
        title=final_title,
        body_markdown=final_body,
        category=final_cat,
        summary=final_summary,
        tags=final_tags,
        sources=sources,
        log_action="DISTILL",
    )
    return WikiDistillResult(
        rel_path=rel_path,
        abs_path=str(abs_path),
        title=final_title,
        category=final_cat,
        summary=final_summary,
        tags=final_tags,
        action=action,
        used_llm=used_llm,
    )


def ingest_markdown_to_wiki(
    store: WikiStore,
    *,
    source_path: str | Path,
    category: str = "topics",
    title: str = "",
    use_llm: bool = True,
    llm_fn: Callable[[str, str], str] | None = None,
) -> WikiDistillResult:
    """按需将单篇本地 Markdown 文档编译沉淀为一篇结构化 Wiki 专题页。"""
    p = Path(source_path).resolve()
    if not p.exists():
        raise FileNotFoundError(f"源文件不存在: {p}")
    content = p.read_text(encoding="utf-8")
    inferred_title = title.strip() or p.stem
    return distill_qa_to_wiki(
        store,
        question=f"整理并提炼文档《{inferred_title}》的核心知识与排障导航要点",
        answer=content[:12000],
        category=category,
        title=inferred_title,
        sources=[p.name],
        use_llm=use_llm,
        llm_fn=llm_fn,
    )


def lint_wiki(
    store: WikiStore,
    *,
    stale_days: int = 90,
    auto_fix_index: bool = False,
    use_llm: bool = False,
    llm_fn: Callable[[str, str], str] | None = None,
) -> WikiLintReport:
    """执行 LLM Wiki 体检：0 费用结构巡检（断链/孤儿页/重名/超期）+ 可选 LLM 冲突审计。"""
    store.ensure_initialized()
    pages = store.list_pages()
    issues: list[WikiLintIssue] = []

    # 1) 检查 index.md 是否遗漏页面（孤儿页）
    index_text = store.read_index()
    for p in pages:
        if p.rel_path not in index_text and p.slug not in index_text:
            issues.append(
                WikiLintIssue(
                    severity="warning",
                    kind="orphan_page",
                    page=p.rel_path,
                    message="未在 `index.md` 中登记（开启 auto_fix_index 可自动修复）",
                )
            )

    # 2) 检查 [[双链]] 断链
    for p in pages:
        for link in p.wikilinks:
            if store.resolve_page_path(link) is None:
                issues.append(
                    WikiLintIssue(
                        severity="error",
                        kind="broken_link",
                        page=p.rel_path,
                        message=f"存在断链 `[[{link}]]`，目标页面不存在",
                    )
                )

    # 3) 检查 index.md 中的断链
    for link in extract_wikilinks(index_text):
        if store.resolve_page_path(link) is None:
            issues.append(
                WikiLintIssue(
                    severity="error",
                    kind="broken_index_link",
                    page="index.md",
                    message=f"索引目录指向不存在的页面 `[[{link}]]`",
                )
            )

    # 4) 检查重复标题与空白内容
    title_counts = Counter(p.title.strip().lower() for p in pages)
    cutoff = datetime.now() - timedelta(days=max(1, int(stale_days)))
    for p in pages:
        if title_counts[p.title.strip().lower()] > 1:
            issues.append(
                WikiLintIssue(
                    severity="warning",
                    kind="duplicate_title",
                    page=p.rel_path,
                    message=f"标题 `{p.title}` 与其他页面重复，建议合并",
                )
            )
        if p.category == "troubleshooting" and p.updated_at:
            try:
                dt = datetime.strptime(p.updated_at[:16], "%Y-%m-%d %H:%M")
                if dt < cutoff:
                    issues.append(
                        WikiLintIssue(
                            severity="info",
                            kind="stale_case",
                            page=p.rel_path,
                            message=f"超过 {stale_days} 天未更新（上次 `{p.updated_at}`），建议核验是否仍适用当前代码",
                        )
                    )
            except ValueError:
                pass

    index_rebuilt = False
    if auto_fix_index:
        store.rebuild_index()
        store.append_log("LINT", f"自动巡检并重建 index.md（发现 {len(issues)} 项提示）")
        index_rebuilt = True

    llm_audit = ""
    if use_llm and pages:
        caller = llm_fn or _default_llm_call
        catalog = "\n".join(f"- `{p.rel_path}` | 标题={p.title} | 摘要={p.summary}" for p in pages[:60])
        try:
            llm_audit = caller(
                "你是技术知识库质量审计员，请用简洁要点指出以下 Wiki 目录中可能重复、冲突或可合并的页面（如无明显问题直接说明健康）。",
                catalog,
            )
        except Exception:
            llm_audit = ""

    return WikiLintReport(
        wiki_dir=str(store.root),
        total_pages=len(pages),
        issues=issues,
        index_rebuilt=index_rebuilt,
        llm_audit=llm_audit,
    )


def _cli() -> None:
    parser = argparse.ArgumentParser(description="独立 LLM Wiki CLI（查看索引 / 巡检 / 单篇编译）")
    parser.add_argument("--wiki-dir", default=None, help="Wiki 目录（默认 data/llm_wiki_data）")
    parser.add_argument("--index", action="store_true", help="打印 index.md 总目录")
    parser.add_argument("--lint", action="store_true", help="执行 Wiki 巡检")
    parser.add_argument("--fix", action="store_true", help="巡检时自动重建 index.md")
    parser.add_argument("--llm-audit", action="store_true", help="巡检时启用 LLM 语义去重/冲突审计")
    parser.add_argument("--ingest", default=None, help="按需编译单篇本地 Markdown 到 Wiki")
    parser.add_argument("--category", default="topics", choices=("topics", "troubleshooting"))
    parser.add_argument("--no-llm", action="store_true", help="不调 LLM（0 费用确定性模板）")
    args = parser.parse_args()

    store = WikiStore(wiki_dir=args.wiki_dir)
    if args.index:
        print(store.read_index())
        return
    if args.ingest:
        res = ingest_markdown_to_wiki(
            store,
            source_path=args.ingest,
            category=args.category,
            use_llm=not args.no_llm,
        )
        print(f"✅ 已编译入 Wiki：{res.rel_path} ({res.action}, llm={res.used_llm})")
        return
    if args.lint:
        report = lint_wiki(store, auto_fix_index=args.fix, use_llm=args.llm_audit)
        print(report.to_markdown())
        return
    print(store.read_index())


if __name__ == "__main__":
    _cli()
