"""教材索引库 `kb_meta.db` 远程同步模块（零重型依赖，支持飞书云盘 + 阿里云 OSS 一行配置无缝切换）。

优先级：
1. 若本地 `<kb_dir>/kb_meta.db` 已存在且表结构完好（未传 `--force`），直接跳过（0ms）；
2. 优先读取 `K12_KB_REMOTE_URL`（阿里云 OSS / 任意 HTTP(S) 直链，支持 `.db` 与 `.db.gz` 自动解压）；
3. 其次读取飞书云盘（`FEISHU_APP_ID` + `FEISHU_APP_SECRET` + `K12_KB_FEISHU_FILE_TOKEN` 或 `K12_KB_FEISHU_FOLDER_TOKEN`），
   自动识别 `kb_meta.db.gz`（约 10.8MB）或 `kb_meta.db` 并原子替换。

常用命令：
    # 1) 本地把 kb_meta.db 压缩上传到飞书云盘（约 10.8MB，远低于 20MB 限制）
    uv run python -m langgraph_py.k12_tutor.kb_sync upload-feishu --folder-token <你的飞书文件夹Token>

    # 2) 服务器端按需拉取（若本地已有则直接跳过；加 --force 强制覆盖更新）
    python -m langgraph_py.k12_tutor.kb_sync ensure --kb-dir /home/deploy/k12_tutor/data/k12_kb_data
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
from typing import Any

from dotenv import load_dotenv
import httpx

from .paper_grader import DEFAULT_K12_KB_DIR

FEISHU_API_BASE = "https://open.feishu.cn/open-apis"
DEFAULT_KB_FILENAMES: tuple[str, ...] = ("kb_meta.db.gz", "kb_meta.db")


def validate_kb_meta_db(db_path: str | Path) -> bool:
    """校验 SQLite 文件存在、非空且包含教材索引核心表 `kb_files` 与 `kb_documents`。"""
    p = Path(db_path)
    if not p.is_file() or p.stat().st_size < 1024:
        return False
    try:
        conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5.0)
        try:
            rows = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('kb_files', 'kb_documents')"
            ).fetchall()
            return len(rows) >= 2
        finally:
            conn.close()
    except Exception:
        return False


def _is_gzip_file(path: Path) -> bool:
    try:
        with path.open("rb") as f:
            return f.read(2) == b"\x1f\x8b"
    except Exception:
        return False


def _finalize_downloaded_db(tmp_raw: Path, dest_db: Path) -> Path:
    """自动识别 gzip 压缩包（按文件魔数）、解压、校验 SQLite 完整性并原子替换目标文件。"""
    dest_db.parent.mkdir(parents=True, exist_ok=True)
    unpacked = dest_db.with_name(f".{dest_db.name}.unpacked.{os.getpid()}.tmp")
    try:
        if _is_gzip_file(tmp_raw):
            with gzip.open(tmp_raw, "rb") as src, unpacked.open("wb") as dst:
                shutil.copyfileobj(src, dst, length=1024 * 1024)
            tmp_raw.unlink(missing_ok=True)
            candidate = unpacked
        else:
            candidate = tmp_raw

        if not validate_kb_meta_db(candidate):
            raise RuntimeError("下载的 kb_meta.db 校验失败（不是有效的教材索引 SQLite 数据库）")

        os.replace(candidate, dest_db)
        return dest_db
    except Exception:
        tmp_raw.unlink(missing_ok=True)
        unpacked.unlink(missing_ok=True)
        raise


def _parse_auth_header(raw_header: str) -> dict[str, str]:
    clean = (raw_header or "").strip()
    if not clean:
        return {}
    if ":" in clean and not clean.lower().startswith("bearer "):
        k, v = clean.split(":", 1)
        if k.strip() and v.strip():
            return {k.strip(): v.strip()}
    return {"Authorization": clean}


def download_kb_from_url(
    url: str,
    dest_db: str | Path,
    *,
    auth_header: str = "",
    timeout: float = 120.0,
    transport: httpx.BaseTransport | None = None,
) -> Path:
    """从阿里云 OSS / 任意 HTTP(S) 直链流式下载 `kb_meta.db` 或 `kb_meta.db.gz`。"""
    dest = Path(dest_db)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_raw = dest.with_name(f".{dest.name}.dl.{os.getpid()}.tmp")
    headers = _parse_auth_header(auth_header)

    with httpx.Client(timeout=timeout, follow_redirects=True, transport=transport) as client:
        with client.stream("GET", url, headers=headers) as resp:
            if resp.status_code >= 400:
                body = resp.read().decode("utf-8", errors="replace")[:300]
                raise RuntimeError(f"远程教材库下载失败 (HTTP {resp.status_code}): {body}")
            with tmp_raw.open("wb") as f:
                for chunk in resp.iter_bytes(chunk_size=256 * 1024):
                    if chunk:
                        f.write(chunk)

    return _finalize_downloaded_db(tmp_raw, dest)


class FeishuKBClient:
    """零外部依赖的精简飞书云盘客户端（仅基于 httpx，专用于教材库拉取与上传）。"""

    def __init__(
        self,
        *,
        app_id: str,
        app_secret: str,
        base_url: str = FEISHU_API_BASE,
        timeout: float = 120.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.app_id = app_id.strip()
        self.app_secret = app_secret.strip()
        if not self.app_id or not self.app_secret:
            raise ValueError("使用飞书云盘同步需配置 FEISHU_APP_ID 与 FEISHU_APP_SECRET")
        self.base_url = base_url.rstrip("/")
        self._client = httpx.Client(base_url=self.base_url, timeout=timeout, follow_redirects=True, transport=transport)
        self._token: str = ""

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "FeishuKBClient":
        return self

    def __exit__(self, *_args: Any) -> None:
        self.close()

    def get_tenant_access_token(self) -> str:
        if self._token:
            return self._token
        resp = self._client.post(
            "/auth/v3/tenant_access_token/internal",
            json={"app_id": self.app_id, "app_secret": self.app_secret},
        )
        data = resp.json()
        if resp.status_code >= 400 or int(data.get("code", -1)) != 0:
            raise RuntimeError(f"获取飞书 tenant_access_token 失败：{data}")
        self._token = str(data.get("tenant_access_token") or "").strip()
        if not self._token:
            raise RuntimeError("飞书未返回有效的 tenant_access_token")
        return self._token

    def find_file_token_in_folder(
        self,
        folder_token: str,
        *,
        candidate_names: tuple[str, ...] = DEFAULT_KB_FILENAMES,
    ) -> tuple[str, str]:
        """在指定飞书文件夹中按优先级查找教材库文件，返回 `(file_token, filename)`。"""
        token = self.get_tenant_access_token()
        headers = {"Authorization": f"Bearer {token}"}
        found: dict[str, str] = {}
        page_token: str | None = None
        while True:
            params: dict[str, Any] = {"folder_token": folder_token.strip(), "page_size": 200}
            if page_token:
                params["page_token"] = page_token
            resp = self._client.get("/drive/v1/files", headers=headers, params=params)
            payload = resp.json()
            if resp.status_code >= 400 or int(payload.get("code", -1)) != 0:
                raise RuntimeError(f"列出飞书文件夹失败：{payload}")
            data = payload.get("data") or {}
            for item in data.get("files") or []:
                name = str(item.get("name") or "").strip()
                ftok = str(item.get("token") or item.get("file_token") or "").strip()
                if name and ftok:
                    found[name] = ftok
            if not data.get("has_more"):
                break
            page_token = data.get("next_page_token") or data.get("page_token")
            if not page_token:
                break

        for cname in candidate_names:
            if cname in found:
                return found[cname], cname
        raise FileNotFoundError(
            f"飞书文件夹 {folder_token} 中未找到 {list(candidate_names)}，当前文件：{sorted(found.keys())[:20]}"
        )

    def download_kb(self, file_token: str, dest_db: str | Path) -> Path:
        """从飞书云盘流式下载教材索引库（自动解压 `.gz` 并校验 SQLite 完整性）。"""
        dest = Path(dest_db)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp_raw = dest.with_name(f".{dest.name}.feishu.{os.getpid()}.tmp")
        token = self.get_tenant_access_token()
        headers = {"Authorization": f"Bearer {token}"}

        with self._client.stream("GET", f"/drive/v1/files/{file_token.strip()}/download", headers=headers) as resp:
            ctype = (resp.headers.get("content-type") or "").lower()
            if resp.status_code >= 400 or "application/json" in ctype:
                body = resp.read().decode("utf-8", errors="replace")[:300]
                raise RuntimeError(f"飞书云盘下载失败 (HTTP {resp.status_code}): {body}")
            with tmp_raw.open("wb") as f:
                for chunk in resp.iter_bytes(chunk_size=256 * 1024):
                    if chunk:
                        f.write(chunk)

        return _finalize_downloaded_db(tmp_raw, dest)

    def upload_kb(
        self,
        src_db: str | Path,
        folder_token: str,
        *,
        compress_gzip: bool = True,
        file_name: str | None = None,
    ) -> dict[str, Any]:
        """将本地 `kb_meta.db`（默认 gzip 压缩至 ~10.8MB）上传到飞书云盘指定文件夹。"""
        src = Path(src_db)
        if not validate_kb_meta_db(src):
            raise FileNotFoundError(f"本地教材索引库不存在或无效：{src}")

        upload_name = (file_name or ("kb_meta.db.gz" if compress_gzip else "kb_meta.db")).strip()
        with tempfile.TemporaryDirectory() as tmp:
            if compress_gzip:
                packed = Path(tmp) / upload_name
                with src.open("rb") as f_in, gzip.open(packed, "wb", compresslevel=6) as f_out:
                    shutil.copyfileobj(f_in, f_out, length=1024 * 1024)
                raw_bytes = packed.read_bytes()
            else:
                raw_bytes = src.read_bytes()

        if len(raw_bytes) > 20 * 1024 * 1024:
            raise ValueError(
                f"待上传文件大小 {len(raw_bytes)} 字节超过飞书单次直传 20MB 上限，请开启 compress_gzip=True"
            )

        token = self.get_tenant_access_token()
        resp = self._client.post(
            "/drive/v1/files/upload_all",
            headers={"Authorization": f"Bearer {token}"},
            data={
                "file_name": upload_name,
                "parent_type": "explorer",
                "parent_node": folder_token.strip(),
                "size": str(len(raw_bytes)),
            },
            files={"file": (upload_name, raw_bytes, "application/octet-stream")},
        )
        payload = resp.json()
        if resp.status_code >= 400 or int(payload.get("code", -1)) != 0:
            raise RuntimeError(f"飞书云盘上传失败：{payload}")
        data = payload.get("data") or {}
        ftok = str(data.get("file_token") or data.get("token") or "").strip()
        return {
            "file_token": ftok,
            "file_name": upload_name,
            "uploaded_bytes": len(raw_bytes),
            "original_bytes": src.stat().st_size,
        }


def ensure_kb_meta_db(
    kb_dir: str | Path = DEFAULT_K12_KB_DIR,
    *,
    force: bool = False,
    remote_url: str | None = None,
    remote_auth_header: str | None = None,
    feishu_file_token: str | None = None,
    feishu_folder_token: str | None = None,
    feishu_app_id: str | None = None,
    feishu_app_secret: str | None = None,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    """确保 `<kb_dir>/kb_meta.db` 就绪：优先阿里云 OSS/HTTP 直链，其次飞书云盘，已有本地库则直接复用。"""
    load_dotenv(override=False)
    dest_db = Path(kb_dir) / "kb_meta.db"

    if not force and validate_kb_meta_db(dest_db):
        return {
            "status": "local_ok",
            "source": "local",
            "path": str(dest_db),
            "bytes": dest_db.stat().st_size,
        }

    eff_url = (remote_url if remote_url is not None else (os.getenv("K12_KB_REMOTE_URL") or "")).strip()
    eff_auth = (
        remote_auth_header if remote_auth_header is not None else (os.getenv("K12_KB_REMOTE_AUTH_HEADER") or "")
    ).strip()
    if eff_url:
        download_kb_from_url(eff_url, dest_db, auth_header=eff_auth, transport=transport)
        return {
            "status": "downloaded",
            "source": "remote_url",
            "url": eff_url,
            "path": str(dest_db),
            "bytes": dest_db.stat().st_size,
        }

    eff_app_id = (feishu_app_id if feishu_app_id is not None else (os.getenv("FEISHU_APP_ID") or "")).strip()
    eff_app_secret = (
        feishu_app_secret if feishu_app_secret is not None else (os.getenv("FEISHU_APP_SECRET") or "")
    ).strip()
    eff_file_tok = (
        feishu_file_token if feishu_file_token is not None else (os.getenv("K12_KB_FEISHU_FILE_TOKEN") or "")
    ).strip()
    eff_folder_tok = (
        feishu_folder_token
        if feishu_folder_token is not None
        else (os.getenv("K12_KB_FEISHU_FOLDER_TOKEN") or "")
    ).strip()

    if eff_app_id and eff_app_secret and (eff_file_tok or eff_folder_tok):
        with FeishuKBClient(app_id=eff_app_id, app_secret=eff_app_secret, transport=transport) as client:
            matched_name = ""
            if not eff_file_tok:
                eff_file_tok, matched_name = client.find_file_token_in_folder(eff_folder_tok)
            client.download_kb(eff_file_tok, dest_db)
        return {
            "status": "downloaded",
            "source": "feishu_drive",
            "file_token": eff_file_tok,
            "file_name": matched_name,
            "path": str(dest_db),
            "bytes": dest_db.stat().st_size,
        }

    return {
        "status": "skipped_no_source",
        "source": "none",
        "path": str(dest_db),
        "exists": dest_db.is_file(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="k12_tutor 教材索引库远程同步工具（飞书云盘 / 阿里云 OSS）")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ensure = sub.add_parser("ensure", help="确保本地 kb_meta.db 存在（缺失时从 OSS 或飞书拉取）")
    p_ensure.add_argument("--kb-dir", default=str(DEFAULT_K12_KB_DIR))
    p_ensure.add_argument("--force", action="store_true", help="强制重新拉取覆盖本地 kb_meta.db")

    p_up = sub.add_parser("upload-feishu", help="将本地 kb_meta.db 压缩上传至飞书云盘")
    p_up.add_argument("--kb-dir", default=str(DEFAULT_K12_KB_DIR))
    p_up.add_argument("--folder-token", default="", help="飞书目标文件夹 token（默认读 K12_KB_FEISHU_FOLDER_TOKEN）")
    p_up.add_argument("--raw", action="store_true", help="不压缩直接上传原始 kb_meta.db（默认 gzip 压缩至 ~10.8MB）")

    args = parser.parse_args()
    load_dotenv(override=False)

    if args.cmd == "ensure":
        res = ensure_kb_meta_db(kb_dir=args.kb_dir, force=bool(args.force))
        print(json.dumps(res, ensure_ascii=False))
        return

    if args.cmd == "upload-feishu":
        folder_tok = (args.folder_token or os.getenv("K12_KB_FEISHU_FOLDER_TOKEN") or "").strip()
        if not folder_tok:
            raise SystemExit("请传入 --folder-token 或在 .env 中设置 K12_KB_FEISHU_FOLDER_TOKEN")
        app_id = (os.getenv("FEISHU_APP_ID") or "").strip()
        app_secret = (os.getenv("FEISHU_APP_SECRET") or "").strip()
        with FeishuKBClient(app_id=app_id, app_secret=app_secret) as client:
            res = client.upload_kb(
                Path(args.kb_dir) / "kb_meta.db",
                folder_tok,
                compress_gzip=not args.raw,
            )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        print("\n请在 GitHub Secrets/Variables 或 ECS .env.prod 中配置：")
        print(f"  K12_KB_FEISHU_FILE_TOKEN={res['file_token']}")
        print("（以后切阿里云 OSS 时，只需配置 K12_KB_REMOTE_URL=https://<你的OSS地址>/kb_meta.db.gz，无需改代码）")


if __name__ == "__main__":
    main()
