"""GitLab 只读 REST API v4 客户端（零本地代码落盘 + 强白名单 Fail-Closed）。

独立模块，对 `dev_kb` / `doc_chunking` 零依赖，可整体迁出为独立包或服务。
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re
from typing import Any
from urllib.parse import quote, unquote, urlparse

from dotenv import load_dotenv
import httpx

_BLOB_OR_TREE_RE = re.compile(r"^/(?P<project>.+?)/-/(?P<kind>blob|tree)/(?P<rest>.+)$")
_API_PROJECT_RE = re.compile(r"^/api/v4/projects/(?P<project>[^/]+)")
_SSH_REPO_RE = re.compile(r"^git@(?P<host>[^:]+):(?P<project>.+?)(?:\.git)?$")
_LINE_ANCHOR_RE = re.compile(r"^L(?P<start>\d+)(?:-L?(?P<end>\d+))?$", re.IGNORECASE)
_LOCKFILE_NAMES = {
    "package-lock.json",
    "yarn.lock",
    "yarn_bk.lock",
    "pnpm-lock.yaml",
    "uv.lock",
    "poetry.lock",
}


@dataclass(frozen=True)
class GitLabRef:
    """解析后的 GitLab 仓库与可选分支/文件/行号定位信息。"""

    project: str
    ref: str | None = None
    file_path: str | None = None
    start_line: int | None = None
    end_line: int | None = None


def parse_gitlab_reference(raw: str, base_url: str = "") -> GitLabRef:
    """将任意 GitLab 链接/路径规范化为 `GitLabRef`。

    支持格式：
    - `h5/node-tools` / `h5/node-tools.git`
    - `https://gitlab.meiyou.com/h5/node-tools`
    - `https://gitlab.meiyou.com/api/v4/projects/h5%2Fnode-tools`
    - `https://gitlab.meiyou.com/h5/node-tools/-/blob/master/routes/baby-food.js#L10-50`
    - `git@gitlab.meiyou.com:h5/node-tools.git`
    """
    text = (raw or "").strip()
    if not text:
        return GitLabRef(project="")

    expected_host = urlparse(base_url).netloc.lower() if base_url else ""

    ssh_m = _SSH_REPO_RE.match(text)
    if ssh_m:
        host = ssh_m.group("host").lower()
        if expected_host and host != expected_host:
            raise PermissionError(f"安全拦截：不允许访问非配置的 GitLab 主机 `{host}`（仅允许 `{expected_host}`）")
        return GitLabRef(project=ssh_m.group("project").strip("/"))

    if text.startswith(("http://", "https://")):
        parsed = urlparse(text)
        host = parsed.netloc.lower()
        if expected_host and host != expected_host:
            raise PermissionError(f"安全拦截：不允许访问非配置的 GitLab 主机 `{host}`（仅允许 `{expected_host}`）")

        path = parsed.path.rstrip("/")
        start_line: int | None = None
        end_line: int | None = None
        if parsed.fragment:
            lm = _LINE_ANCHOR_RE.match(parsed.fragment.strip())
            if lm:
                start_line = int(lm.group("start"))
                end_line = int(lm.group("end")) if lm.group("end") else start_line

        api_m = _API_PROJECT_RE.match(path)
        if api_m:
            proj = unquote(api_m.group("project")).strip("/")
            if proj.endswith(".git"):
                proj = proj[:-4]
            return GitLabRef(project=proj)

        blob_m = _BLOB_OR_TREE_RE.match(path)
        if blob_m:
            proj = unquote(blob_m.group("project")).strip("/")
            rest = unquote(blob_m.group("rest")).strip("/")
            parts = rest.split("/", 1)
            ref = parts[0] if parts else None
            file_path = parts[1] if len(parts) > 1 else None
            return GitLabRef(
                project=proj,
                ref=ref,
                file_path=file_path,
                start_line=start_line,
                end_line=end_line,
            )

        proj = unquote(path).strip("/")
        if proj.endswith(".git"):
            proj = proj[:-4]
        return GitLabRef(project=proj)

    proj = unquote(text).strip("/")
    if proj.endswith(".git"):
        proj = proj[:-4]
    return GitLabRef(project=proj)


def normalize_gitlab_project(raw: str, base_url: str = "") -> str:
    return parse_gitlab_reference(raw, base_url=base_url).project


def _parse_allowed_projects(raw: str | list[str] | tuple[str, ...] | set[str] | None) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        items = [p.strip() for p in raw.replace("，", ",").split(",") if p.strip()]
    else:
        items = [str(p).strip() for p in raw if str(p).strip()]
    normalized: list[str] = []
    seen: set[str] = set()
    for item in items:
        proj = normalize_gitlab_project(item)
        key = proj.lower()
        if proj and key not in seen:
            seen.add(key)
            normalized.append(proj)
    return normalized


class GitLabReadOnlyClient:
    """严格白名单受限的 GitLab REST API v4 只读客户端（0 本地代码落盘）。"""

    def __init__(
        self,
        base_url: str | None = None,
        token: str | None = None,
        allowed_projects: str | list[str] | tuple[str, ...] | set[str] | None = None,
        timeout: float = 20.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        load_dotenv()
        resolved_base = (base_url or os.getenv("GITLAB_BASE_URL") or "").strip().rstrip("/")
        if resolved_base.endswith("/api/v4"):
            resolved_base = resolved_base[:-7]
        self.base_url = resolved_base
        self.api_base = f"{self.base_url}/api/v4" if self.base_url else ""
        self.token = (token or os.getenv("GITLAB_TOKEN") or "").strip()

        raw_allowed = (
            allowed_projects
            if allowed_projects is not None
            else os.getenv("GITLAB_ALLOWED_PROJECTS", "")
        )
        self.allowed_projects: list[str] = _parse_allowed_projects(raw_allowed)
        self._allowed_lookup: dict[str, str] = {p.lower(): p for p in self.allowed_projects}
        self._default_branches: dict[str, str] = {}

        self._owns_client = http_client is None
        self._client = http_client or httpx.Client(timeout=timeout)

    @property
    def is_configured(self) -> bool:
        return bool(self.base_url and self.token and self.allowed_projects)

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> "GitLabReadOnlyClient":
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()

    def _headers(self) -> dict[str, str]:
        if not self.token:
            raise ValueError("未配置 GITLAB_TOKEN，请先在 .env 中设置带 read_api 权限的只读 Token。")
        return {"PRIVATE-TOKEN": self.token}

    def resolve_project(self, repo: str = "") -> str:
        """解析并强校验仓库白名单（Fail-Closed：未配置或不在白名单内一律拒绝）。"""
        if not self.allowed_projects:
            raise PermissionError(
                "安全白名单未配置（GITLAB_ALLOWED_PROJECTS 为空），默认拒绝访问任意 GitLab 仓库。"
            )
        cleaned = (repo or "").strip()
        if not cleaned:
            if len(self.allowed_projects) == 1:
                return self.allowed_projects[0]
            raise ValueError(
                f"当前白名单包含多个仓库 {self.allowed_projects}，请明确指定目标仓库名称。"
            )

        parsed = parse_gitlab_reference(cleaned, base_url=self.base_url)
        canonical = self._allowed_lookup.get(parsed.project.lower())
        if canonical is None:
            raise PermissionError(
                f"安全白名单拦截：当前仅允许读取仓库 {self.allowed_projects}，拒绝访问 `{parsed.project or cleaned}`。"
            )
        return canonical

    def _get_json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        if not self.api_base:
            raise ValueError("未配置 GITLAB_BASE_URL，请在 .env 中设置如 https://gitlab.meiyou.com")
        resp = self._client.get(
            f"{self.api_base}{path}",
            headers=self._headers(),
            params={k: v for k, v in (params or {}).items() if v is not None and v != ""},
        )
        if resp.status_code == 403:
            raise PermissionError(f"GitLab API 拒绝访问 (403)：{resp.text[:240]}")
        if resp.status_code == 404:
            raise FileNotFoundError(f"GitLab 目标不存在 (404)：{path}")
        resp.raise_for_status()
        return resp.json()

    def _get_text(self, path: str, params: dict[str, Any] | None = None) -> str:
        if not self.api_base:
            raise ValueError("未配置 GITLAB_BASE_URL，请在 .env 中设置如 https://gitlab.meiyou.com")
        resp = self._client.get(
            f"{self.api_base}{path}",
            headers=self._headers(),
            params={k: v for k, v in (params or {}).items() if v is not None and v != ""},
        )
        if resp.status_code == 403:
            raise PermissionError(f"GitLab API 拒绝访问 (403)：{resp.text[:240]}")
        if resp.status_code == 404:
            raise FileNotFoundError(f"GitLab 文件不存在 (404)：{path}")
        resp.raise_for_status()
        return resp.text

    def get_project_info(self, repo: str = "") -> dict[str, Any]:
        project = self.resolve_project(repo)
        encoded = quote(project, safe="")
        data = self._get_json(f"/projects/{encoded}")
        default_branch = str(data.get("default_branch") or "master")
        self._default_branches[project] = default_branch
        return {
            "project": str(data.get("path_with_namespace") or project),
            "default_branch": default_branch,
            "description": str(data.get("description") or ""),
            "web_url": str(data.get("web_url") or f"{self.base_url}/{project}"),
            "last_activity_at": str(data.get("last_activity_at") or ""),
        }

    def get_default_branch(self, repo: str = "") -> str:
        project = self.resolve_project(repo)
        if project not in self._default_branches:
            self.get_project_info(project)
        return self._default_branches[project]

    def read_raw_optional(self, file_path: str, repo: str = "", ref: str | None = None) -> str | None:
        """读取文件原始全文；文件不存在时返回 None（仍严格校验白名单）。"""
        project = self.resolve_project(repo)
        resolved_ref = (ref or "").strip() or self.get_default_branch(project)
        encoded_proj = quote(project, safe="")
        encoded_path = quote(file_path.lstrip("/"), safe="")
        try:
            return self._get_text(
                f"/projects/{encoded_proj}/repository/files/{encoded_path}/raw",
                params={"ref": resolved_ref},
            )
        except FileNotFoundError:
            return None

    def list_tree(
        self,
        repo: str = "",
        path: str = "",
        ref: str | None = None,
        recursive: bool = False,
        max_items: int = 100,
    ) -> list[dict[str, Any]]:
        project = self.resolve_project(repo)
        resolved_ref = (ref or "").strip() or self.get_default_branch(project)
        encoded = quote(project, safe="")
        safe_max = max(1, min(int(max_items), 300))

        items: list[dict[str, Any]] = []
        page = 1
        while len(items) < safe_max:
            per_page = min(100, safe_max - len(items))
            batch = self._get_json(
                f"/projects/{encoded}/repository/tree",
                params={
                    "path": path.strip("/") or None,
                    "ref": resolved_ref,
                    "recursive": "true" if recursive else None,
                    "per_page": per_page,
                    "page": page,
                },
            )
            if not batch:
                break
            items.extend(batch)
            if len(batch) < per_page:
                break
            page += 1

        return [
            {
                "type": str(it.get("type", "")),
                "name": str(it.get("name", "")),
                "path": str(it.get("path", "")),
            }
            for it in items[:safe_max]
        ]

    def read_file(
        self,
        file_path: str,
        repo: str = "",
        ref: str | None = None,
        start_line: int = 1,
        end_line: int = 120,
        max_chars: int = 18000,
    ) -> dict[str, Any]:
        """按文件路径（或完整 GitLab blob URL）精准读取带行号的源码片段。"""
        raw_fp = (file_path or "").strip()
        resolved_repo = repo
        resolved_ref = (ref or "").strip() or None
        s_line = max(1, int(start_line))
        e_line = max(s_line, int(end_line))

        if raw_fp.startswith(("http://", "https://")):
            parsed = parse_gitlab_reference(raw_fp, base_url=self.base_url)
            resolved_repo = resolved_repo or parsed.project
            resolved_ref = resolved_ref or parsed.ref
            if not parsed.file_path:
                raise ValueError(f"无法从链接中解析文件路径: {raw_fp}")
            raw_fp = parsed.file_path
            if parsed.start_line is not None and start_line == 1 and end_line == 120:
                s_line = max(1, parsed.start_line - 15)
                e_line = max(parsed.end_line or parsed.start_line, parsed.start_line) + 35

        project = self.resolve_project(resolved_repo)
        final_ref = resolved_ref or self.get_default_branch(project)
        clean_path = raw_fp.lstrip("/")
        if not clean_path:
            raise ValueError("file_path 不能为空")

        e_line = min(e_line, s_line + 249)

        encoded_proj = quote(project, safe="")
        encoded_path = quote(clean_path, safe="")
        text = self._get_text(
            f"/projects/{encoded_proj}/repository/files/{encoded_path}/raw",
            params={"ref": final_ref},
        )
        all_lines = text.splitlines()
        total_lines = len(all_lines)
        actual_start = min(s_line, max(1, total_lines))
        actual_end = min(e_line, total_lines)
        selected = all_lines[actual_start - 1 : actual_end]

        numbered_lines = [f"{idx:>5} | {line}" for idx, line in enumerate(selected, start=actual_start)]
        rendered = "\n".join(numbered_lines)
        truncated = False
        if len(rendered) > max_chars:
            rendered = rendered[:max_chars] + "\n... (内容过长已截断，请缩小行号范围重试)"
            truncated = True

        return {
            "project": project,
            "ref": final_ref,
            "file_path": clean_path,
            "start_line": actual_start,
            "end_line": actual_end,
            "total_lines": total_lines,
            "truncated": truncated,
            "content": rendered,
        }

    def search_code(
        self,
        query: str,
        repo: str = "",
        ref: str | None = None,
        path_prefix: str = "",
        max_results: int = 15,
    ) -> list[dict[str, Any]]:
        """在允许的白名单仓库内执行 GitLab 全文代码搜索（scope=blobs）。"""
        q = (query or "").strip()
        if not q:
            return []
        project = self.resolve_project(repo)
        resolved_ref = (ref or "").strip() or self.get_default_branch(project)
        encoded = quote(project, safe="")
        safe_max = max(1, min(int(max_results), 30))
        prefix = path_prefix.strip("/")

        hits: list[dict[str, Any]] = []
        max_pages = 3 if prefix else 1
        for page in range(1, max_pages + 1):
            batch = self._get_json(
                f"/projects/{encoded}/search",
                params={
                    "scope": "blobs",
                    "search": q,
                    "ref": resolved_ref,
                    "per_page": 20,
                    "page": page,
                },
            )
            if not batch:
                break
            for item in batch:
                path = str(item.get("path") or item.get("filename") or "")
                if prefix and not path.startswith(prefix):
                    continue
                snippet = str(item.get("data") or "").strip()
                if len(snippet) > 500:
                    snippet = snippet[:500] + "\n..."
                hits.append(
                    {
                        "project": project,
                        "ref": str(item.get("ref") or resolved_ref),
                        "path": path,
                        "startline": int(item.get("startline") or 1),
                        "snippet": snippet,
                    }
                )
                if len(hits) >= safe_max:
                    return hits
            if len(batch) < 20:
                break
        return hits

    def recent_commits(
        self,
        repo: str = "",
        file_path: str = "",
        ref: str | None = None,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        """查询仓库或指定文件/目录的最近提交记录。"""
        project = self.resolve_project(repo)
        resolved_ref = (ref or "").strip() or self.get_default_branch(project)
        encoded = quote(project, safe="")
        safe_limit = max(1, min(int(limit), 30))

        batch = self._get_json(
            f"/projects/{encoded}/repository/commits",
            params={
                "ref_name": resolved_ref,
                "path": file_path.strip("/") or None,
                "per_page": safe_limit,
            },
        )
        return [
            {
                "sha": str(c.get("id") or ""),
                "short_id": str(c.get("short_id") or str(c.get("id") or "")[:8]),
                "title": str(c.get("title") or ""),
                "author_name": str(c.get("author_name") or ""),
                "committed_date": str(c.get("committed_date") or ""),
            }
            for c in batch[:safe_limit]
        ]

    def commit_diff(
        self,
        commit_sha: str,
        repo: str = "",
        file_path: str = "",
        max_chars: int = 12000,
    ) -> list[dict[str, Any]]:
        """查询指定 Commit 的代码 Diff（默认过滤噪音锁文件并做长度保护）。"""
        sha = (commit_sha or "").strip()
        if not sha:
            raise ValueError("commit_sha 不能为空")
        project = self.resolve_project(repo)
        encoded = quote(project, safe="")
        target_path = file_path.strip("/")

        batch = self._get_json(f"/projects/{encoded}/repository/commits/{quote(sha, safe='')}/diff")
        diffs: list[dict[str, Any]] = []
        used_chars = 0

        for item in batch:
            new_path = str(item.get("new_path") or "")
            old_path = str(item.get("old_path") or "")
            if target_path and target_path not in (new_path, old_path) and not new_path.startswith(target_path):
                continue
            if not target_path and Path(new_path).name in _LOCKFILE_NAMES:
                continue

            diff_text = str(item.get("diff") or "")
            remaining = max_chars - used_chars
            if remaining <= 0:
                break
            if len(diff_text) > remaining:
                diff_text = diff_text[:remaining] + "\n... (Diff 过长已截断，可传 file_path 单独查看)"
            used_chars += len(diff_text)

            diffs.append(
                {
                    "old_path": old_path,
                    "new_path": new_path,
                    "new_file": bool(item.get("new_file")),
                    "deleted_file": bool(item.get("deleted_file")),
                    "renamed_file": bool(item.get("renamed_file")),
                    "diff": diff_text,
                }
            )
        return diffs
