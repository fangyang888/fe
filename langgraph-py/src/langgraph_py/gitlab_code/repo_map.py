"""零本地克隆生成适合上传飞书知识库的精炼 Code 地图 Markdown。

独立模块：只依赖同包 `client.py`，默认落盘于 `data/gitlab_code_data/repo_maps/`，可随时整体剥离。

命令行用法：
    uv run python -m langgraph_py.gitlab_code.repo_map --generate
    uv run python -m langgraph_py.gitlab_code.repo_map --generate --no-llm
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
import os
from pathlib import Path
import re
from typing import Any

from pydantic import BaseModel, Field

from .client import GitLabReadOnlyClient

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_GITLAB_DATA_DIR = _PROJECT_ROOT / "data" / "gitlab_code_data"


class RepoMapResult(BaseModel):
    """Code 地图生成结果。"""

    project: str
    ref: str
    output_path: str
    module_count: int = 0
    route_count: int = 0
    service_count: int = 0
    used_llm: bool = False
    markdown: str = Field(default="")


def _extract_proxies_from_app_js(app_js: str) -> list[tuple[str, str]]:
    """从 Express app.js 中提取 proxy('/prefix', { target: ... }) 规则（按路径前缀去重）。"""
    proxies: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for m in re.finditer(
        r'proxy\(\s*["\']([^"\']+)["\']\s*,\s*\{([\s\S]*?)\}\s*\)',
        app_js,
    ):
        prefix = m.group(1)
        body = m.group(2)
        tm = re.search(r"target\s*:\s*([^,\n}]+)", body)
        target = tm.group(1).strip() if tm else ""
        key = (prefix, target)
        if key not in seen:
            seen.add(key)
            proxies.append(key)
    return proxies


def _extract_route_mounts(routes_index_js: str) -> list[tuple[str, str]]:
    """从 routes/index.js 中提取 Express 路由挂载关系。"""
    requires: dict[str, str] = {}
    for m in re.finditer(
        r'(?:const|let|var)\s+(\w+)\s*=\s*require\(\s*["\']([^"\']+)["\']\s*\)',
        routes_index_js,
    ):
        requires[m.group(1)] = m.group(2)

    mounts: list[tuple[str, str]] = []
    for m in re.finditer(
        r'(?:app|router)\.(?:use|get|post|all)\(\s*["\']([^"\']+)["\']\s*,\s*([\w.]+)',
        routes_index_js,
    ):
        url_prefix = m.group(1)
        handler = m.group(2)
        if handler == "function":
            src = "routes/index.js (内联处理)"
        else:
            src = requires.get(handler.split(".")[0], handler)
        mounts.append((url_prefix, src))
    return mounts


def _extract_skill_bullets(agents_md: str) -> list[str]:
    lines: list[str] = []
    for line in agents_md.splitlines():
        s = line.strip()
        if s.startswith("- `skills/") or s.startswith("* `skills/"):
            lines.append(s)
    return lines


def _infer_tech_stack(pkg: dict[str, Any]) -> str:
    deps = {**dict(pkg.get("dependencies") or {}), **dict(pkg.get("devDependencies") or {})}
    tags: list[str] = []
    if "react" in deps:
        tags.append("React")
    if "vue" in deps:
        tags.append("Vue")
    if "typescript" in deps:
        tags.append("TS")
    if "vite" in deps:
        tags.append("Vite")
    elif "webpack" in deps or any("webpack" in k for k in deps):
        tags.append("Webpack")
    if "taro" in deps or any(k.startswith("@tarojs/") for k in deps):
        tags.append("Taro")
    if "antd-mobile" in deps or "antd" in deps:
        tags.append("Antd")
    if "tailwindcss" in deps:
        tags.append("Tailwind")
    return " / ".join(tags) or "Node / JS"


def _inspect_submodule(
    client: GitLabReadOnlyClient,
    project: str,
    ref: str,
    container: str,
    mod_name: str,
) -> dict[str, Any]:
    mod_path = f"{container}/{mod_name}"
    pkg_raw = client.read_raw_optional(f"{mod_path}/package.json", repo=project, ref=ref)
    readme_raw = client.read_raw_optional(f"{mod_path}/README.md", repo=project, ref=ref)

    pkg_name = ""
    pkg_desc = ""
    tech = ""
    scripts: list[str] = []
    if pkg_raw:
        try:
            pkg = json.loads(pkg_raw)
            pkg_name = str(pkg.get("name") or "")
            pkg_desc = str(pkg.get("description") or "").strip()
            tech = _infer_tech_stack(pkg)
            scripts = list((pkg.get("scripts") or {}).keys())[:4]
        except Exception:
            pass

    readme_hint = ""
    if readme_raw:
        for line in readme_raw.splitlines():
            clean = line.strip().lstrip("#").strip()
            if clean and not clean.startswith(("```", "![", "http", "---")):
                readme_hint = clean[:120]
                break

    src_entries: list[str] = []
    try:
        src_tree = client.list_tree(repo=project, path=f"{mod_path}/src", ref=ref, max_items=30)
        src_entries = [x["name"] for x in src_tree[:10]]
    except Exception:
        try:
            mod_tree = client.list_tree(repo=project, path=mod_path, ref=ref, max_items=20)
            src_entries = [x["name"] for x in mod_tree[:8]]
        except Exception:
            pass

    return {
        "name": mod_name,
        "path": mod_path,
        "pkg_name": pkg_name,
        "description": pkg_desc or readme_hint,
        "tech": tech or "H5",
        "scripts": scripts,
        "src_entries": src_entries,
    }


def _enrich_module_summaries_with_llm(
    project: str,
    modules: list[dict[str, Any]],
) -> tuple[dict[str, str], bool]:
    """可选调用一次轻量 LLM，为缺少中文说明的子模块补充简短业务职责推断（仅补充说明，绝不改路径）。"""
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key or not modules:
        return {}, False

    try:
        from openai import OpenAI

        client = OpenAI(
            base_url=os.getenv("OPENAI_BASE_URL"),
            api_key=api_key,
        )
        model = os.getenv("OPENAI_DEFAULT_MODEL") or "gpt-4o-mini"

        brief_items = [
            {
                "name": m["name"],
                "pkg_name": m["pkg_name"],
                "desc": "" if m["description"].lower() in ("a ctrm module", "ctrm module") else m["description"],
                "src": m["src_entries"][:8],
            }
            for m in modules
        ]
        prompt = (
            f"下面是前端/Node 仓库 `{project}` 下的 {len(modules)} 个业务子模块元数据（JSON）。\n"
            "请为每个模块输出一句简洁准确的中文业务职责说明（8~24字，结合模块英文名、desc 和 src 子目录客观推断，绝不编造不存在的路径或功能）。\n"
            "严格只返回 JSON 对象：`{\"模块name\": \"中文说明\"}`，不要输出多余解释。\n\n"
            + json.dumps(brief_items, ensure_ascii=False)
        )
        resp = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": "你是严谨的前端架构师，只输出合法 JSON 对象，不要包含 Markdown 代码块或任何解释。"},
                {"role": "user", "content": prompt},
            ],
            temperature=0.1,
            max_tokens=4000,
        )
        raw = (resp.choices[0].message.content or "").strip()
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE | re.DOTALL).strip()
        jm = re.search(r"\{[\s\S]*\}", raw)
        if jm:
            raw = jm.group(0)
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return {str(k): str(v).strip() for k, v in parsed.items() if str(v).strip()}, True
    except Exception:
        pass
    return {}, False


def generate_repo_map(
    client: GitLabReadOnlyClient,
    repo: str = "",
    ref: str | None = None,
    output_path: str | Path | None = None,
    use_llm: bool = True,
    max_workers: int = 8,
) -> RepoMapResult:
    """零本地克隆，通过 GitLab 只读 API 生成适合上传飞书的精炼 Code 地图 Markdown。"""
    project = client.resolve_project(repo)
    info = client.get_project_info(project)
    resolved_ref = (ref or "").strip() or info["default_branch"]

    root_tree = client.list_tree(repo=project, path="", ref=resolved_ref, max_items=150)
    root_dirs = [x["name"] for x in root_tree if x["type"] == "tree"]
    root_files = [x["name"] for x in root_tree if x["type"] == "blob"]

    pkg_raw = client.read_raw_optional("package.json", repo=project, ref=resolved_ref)
    readme_raw = client.read_raw_optional("README.md", repo=project, ref=resolved_ref)
    agents_raw = client.read_raw_optional("AGENTS.md", repo=project, ref=resolved_ref)
    app_js_raw = client.read_raw_optional("app.js", repo=project, ref=resolved_ref)
    routes_index_raw = client.read_raw_optional("routes/index.js", repo=project, ref=resolved_ref)
    proxies_js_raw = (
        client.read_raw_optional("service/proxies.js", repo=project, ref=resolved_ref)
        or client.read_raw_optional("services/proxies.js", repo=project, ref=resolved_ref)
        or ""
    )

    root_pkg: dict[str, Any] = {}
    if pkg_raw:
        try:
            root_pkg = json.loads(pkg_raw)
        except Exception:
            pass

    routes_list = (
        [x["path"] for x in client.list_tree(repo=project, path="routes", ref=resolved_ref, max_items=100)]
        if "routes" in root_dirs
        else []
    )
    service_dir = next((d for d in ("services", "service") if d in root_dirs), "")
    services_list = (
        [x["path"] for x in client.list_tree(repo=project, path=service_dir, ref=resolved_ref, max_items=100)]
        if service_dir
        else []
    )
    config_list = (
        [x["path"] for x in client.list_tree(repo=project, path="config", ref=resolved_ref, max_items=100)]
        if "config" in root_dirs
        else []
    )

    module_container = next((d for d in ("modules", "packages", "apps") if d in root_dirs), "")
    modules: list[dict[str, Any]] = []
    if module_container:
        sub_tree = client.list_tree(repo=project, path=module_container, ref=resolved_ref, max_items=200)
        mod_names = sorted(x["name"] for x in sub_tree if x["type"] == "tree")
        if mod_names:
            with ThreadPoolExecutor(max_workers=max(1, min(max_workers, len(mod_names)))) as pool:
                futures = [
                    pool.submit(_inspect_submodule, client, project, resolved_ref, module_container, name)
                    for name in mod_names
                ]
                modules = [f.result() for f in futures]

    llm_summaries: dict[str, str] = {}
    used_llm = False
    if use_llm and modules:
        llm_summaries, used_llm = _enrich_module_summaries_with_llm(project, modules)

    proxies = _extract_proxies_from_app_js((app_js_raw or "") + "\n" + proxies_js_raw)
    route_mounts = _extract_route_mounts(routes_index_raw or "")
    skill_bullets = _extract_skill_bullets(agents_raw or "")
    recent = client.recent_commits(repo=project, ref=resolved_ref, limit=5)

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    lines: list[str] = [
        f"# `{project}` 仓库 Code 地图（排障导航）",
        "",
        f"> **仓库地址**：{info['web_url']}  ",
        f"> **GitLab 标识**：`{project}` ｜ **默认分支**：`{resolved_ref}` ｜ **说明**：{info['description'] or '无'}  ",
        f"> **生成时间**：{now_str}（基于 GitLab 只读 API 零落盘生成，配合 `gitlab_*` 工具实时精确定位源码行号与最近提交）",
        "",
        "---",
        "",
        "## 1. 顶层目录与核心入口",
        "",
        f"- **顶层目录**：{', '.join(f'`{d}/`' for d in root_dirs)}",
        f"- **关键配置文件**：{', '.join(f'`{f}`' for f in root_files if f in ('app.js', 'package.json', 'README.md', 'AGENTS.md', '.gitlab-ci.yml', 'process.json')) or '无'}",
    ]

    scripts = root_pkg.get("scripts") or {}
    if scripts:
        script_preview = " ｜ ".join(f"`npm run {k}` (`{v}`)" for k, v in list(scripts.items())[:8])
        lines.append(f"- **常用脚本**：{script_preview}")

    if services_list:
        lines.append(f"- **公共服务层（`{service_dir}/`）**：{', '.join(f'`{s}`' for s in services_list)}")
    if config_list:
        lines.append(f"- **配置目录（`config/`）**：{', '.join(f'`{c}`' for c in config_list)}")

    if proxies:
        proxy_src = f"`{service_dir}/proxies.js`" if proxies_js_raw else "`app.js`"
        lines.extend(["", f"### 反向代理入口（{proxy_src}）", "", "| 路径前缀 | 转发目标 |", "| :--- | :--- |"])
        for prefix, target in proxies:
            lines.append(f"| `{prefix}` | `{target}` |")

    if routes_list or route_mounts:
        lines.extend(["", "---", "", "## 2. 服务端路由地图（`routes/`）", ""])
        if route_mounts:
            lines.extend(["| 路由路径 | 对应模块 |", "| :--- | :--- |"])
            for url_prefix, src in route_mounts:
                lines.append(f"| `{url_prefix}` | `{src}` |")
            lines.append("")
        if routes_list:
            lines.append("**全部路由文件**：" + "、".join(f"`{r}`" for r in routes_list))

    if modules:
        lines.extend(
            [
                "",
                "---",
                "",
                f"## 3. 业务子模块地图（`{module_container}/`，共 {len(modules)} 个）",
                "",
                "| 模块目录 | 业务职责说明 | 技术栈 | 核心子目录 / 入口 |",
                "| :--- | :--- | :--- | :--- |",
            ]
        )
        for m in modules:
            desc = llm_summaries.get(m["name"]) or m["description"] or m["pkg_name"] or "-"
            desc = desc.replace("|", "\\|").replace("\n", " ")
            entries = ", ".join(f"`{e}`" for e in m["src_entries"][:5]) or "-"
            lines.append(f"| `{m['path']}/` | {desc} | {m['tech']} | {entries} |")

    if skill_bullets:
        lines.extend(["", "---", "", "## 4. 仓库内置规范与协作技能（`AGENTS.md`）", ""])
        lines.extend(skill_bullets)
    elif readme_raw:
        snippet = "\n".join(readme_raw.splitlines()[:25]).strip()
        if snippet:
            lines.extend(["", "---", "", "## 4. README 摘录", "", snippet])

    if recent:
        lines.extend(["", "---", "", "## 5. 生成时最近提交快照", ""])
        for c in recent:
            date_part = c["committed_date"][:10]
            lines.append(f"- `{c['short_id']}` ({date_part}, {c['author_name']}): {c['title']}")

    lines.extend(
        [
            "",
            "---",
            "",
            "## 6. 报错精准定位指引（供 Agent 与研发参考）",
            "",
            f"1. **先按上表锁模块/路由**：根据报错 URL、页面名或报错堆栈锁定 `{module_container}/<模块名>/` 或 `routes/<路由>.js`；",
            f"2. **实时搜代码**：调用 `gitlab_search_code(query=\"报错关键字\", path_prefix=\"{module_container}/<模块名>\")`；",
            "3. **精准读行号**：调用 `gitlab_read_file(file_path=\"...\", start_line=..., end_line=...)` 查看真实源码；",
            "4. **抓回归改动**：调用 `gitlab_recent_commits(file_path=\"...\")` + `gitlab_commit_diff(commit_sha=\"...\")` 核对近期提交；",
            "5. **对照飞书规范**：若涉及客户端 URI 协议或埋点，调用 `search_dev_kb` 交叉核对飞书协议/埋点文档。",
            "",
        ]
    )

    markdown = "\n".join(lines)
    safe_name = project.replace("/", "__")
    default_out_dir = Path(os.getenv("GITLAB_CODE_OUTPUT_DIR") or (DEFAULT_GITLAB_DATA_DIR / "repo_maps"))
    out_file = Path(output_path) if output_path else (default_out_dir / f"{safe_name}_code_map.md")
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(markdown, encoding="utf-8")

    return RepoMapResult(
        project=project,
        ref=resolved_ref,
        output_path=str(out_file.resolve()),
        module_count=len(modules),
        route_count=len(routes_list),
        service_count=len(services_list),
        used_llm=used_llm,
        markdown=markdown,
    )


def _cli() -> None:
    parser = argparse.ArgumentParser(description="GitLab 只读排障与飞书 Code 地图生成 CLI（严格白名单）")
    parser.add_argument("--repo", default="", help="目标仓库路径或 URL（留空默认取唯一白名单仓库）")
    parser.add_argument("--ref", default=None, help="分支 / Tag / Commit（留空用默认分支）")
    parser.add_argument("--generate", action="store_true", help="生成适合上传飞书的精炼 Code 地图 Markdown")
    parser.add_argument("--output", default=None, help="Code 地图输出路径")
    parser.add_argument("--no-llm", action="store_true", help="不调用 LLM 补全中文说明（0 费用纯静态提取）")
    parser.add_argument("--search", default=None, help="在白名单仓库中搜索代码关键字")
    parser.add_argument("--path-prefix", default="", help="搜索路径前缀过滤（如 modules/baby-food）")
    parser.add_argument("--read", default=None, help="读取指定文件路径或 GitLab blob 链接")
    parser.add_argument("--start-line", type=int, default=1)
    parser.add_argument("--end-line", type=int, default=100)
    parser.add_argument("--commits", action="store_true", help="查看最近提交记录")
    parser.add_argument("--file-path", default="", help="过滤提交记录的文件路径")
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()

    with GitLabReadOnlyClient() as client:
        if args.generate:
            target_repos = [args.repo] if args.repo.strip() else list(client.allowed_projects)
            if not target_repos:
                raise PermissionError("GITLAB_ALLOWED_PROJECTS 白名单为空，无法生成 Code 地图。")
            for repo_item in target_repos:
                res = generate_repo_map(
                    client=client,
                    repo=repo_item,
                    ref=args.ref,
                    output_path=args.output if len(target_repos) == 1 else None,
                    use_llm=not args.no_llm,
                )
                print(
                    f"✅ Code 地图已生成：{res.output_path}\n"
                    f"   仓库={res.project} | 分支={res.ref} | 模块={res.module_count} | 路由={res.route_count} | LLM补全={res.used_llm}"
                )
            return

        if args.search:
            hits = client.search_code(
                query=args.search,
                repo=args.repo,
                ref=args.ref,
                path_prefix=args.path_prefix,
            )
            print(f"命中 {len(hits)} 条代码记录：")
            for idx, h in enumerate(hits, start=1):
                print(f"[{idx}] {h['path']}:{h['startline']}\n{h['snippet']}\n---")

        if args.read:
            data = client.read_file(
                file_path=args.read,
                repo=args.repo,
                ref=args.ref,
                start_line=args.start_line,
                end_line=args.end_line,
            )
            print(
                f"### {data['project']}@{data['ref']} `{data['file_path']}` "
                f"(L{data['start_line']}-L{data['end_line']} / 共 {data['total_lines']} 行)\n"
                + data["content"]
            )

        if args.commits:
            commits = client.recent_commits(
                repo=args.repo,
                file_path=args.file_path,
                ref=args.ref,
                limit=args.limit,
            )
            for c in commits:
                print(f"- {c['short_id']} | {c['committed_date'][:19]} | {c['author_name']} | {c['title']}")


if __name__ == "__main__":
    _cli()
