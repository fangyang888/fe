"""k12_tutor 生产级轻量鉴权、邀请码注册、请求体大小门禁与配额配置（零第三方安全库依赖）。

安全特性：
1. 密码哈希：Python 标准库 `hashlib.scrypt`（随机 16 字节盐 + 常量时间 `hmac.compare_digest`）；
2. 无状态签名 Token：`base64url(payload).base64url(HMAC-SHA256)`，支持 `HttpOnly` Cookie 与 `Bearer` Header；
3. 账号隔离：启用 `K12_AUTH_ENABLED=true` 后，后端强制使用登录态中的 `student_id`（防止前端伪造 `student_id` 越权看他人档案）；
4. 邀请码注册：配置 `K12_INVITE_CODES=CODE1,CODE2` 后仅凭邀请码可注册；
5. 环境变量统一配置：CORS 白名单、请求体上限（默认 10MB）、人教版原页版权开关、视频导出开关、国内外部署区域及每日限流额度。
"""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from typing import Any

import httpx

from .store import K12StudyStore

SESSION_COOKIE_NAME = "k12_session"


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    pad = "=" * ((4 - len(text) % 4) % 4)
    return base64.urlsafe_b64decode((text + pad).encode("ascii"))


def hash_password(password: str, *, salt: bytes | None = None) -> str:
    """使用标准库 scrypt 生成加盐密码哈希。"""
    if not password or len(password) < 4:
        raise ValueError("密码长度不能少于 4 位")
    raw_salt = salt if salt is not None else secrets.token_bytes(16)
    derived = hashlib.scrypt(password.encode("utf-8"), salt=raw_salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${raw_salt.hex()}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """常量时间校验明文密码与已存 scrypt 哈希。"""
    try:
        scheme, salt_hex, expected_hex = (stored_hash or "").split("$", 2)
        if scheme != "scrypt":
            return False
        raw_salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(expected_hex)
        actual = hashlib.scrypt(password.encode("utf-8"), salt=raw_salt, n=2**14, r=8, p=1, dklen=len(expected))
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


@dataclass(frozen=True)
class K12SecurityConfig:
    """生产部署统一安全与功能开关配置。"""

    auth_enabled: bool = False
    auth_secret: str = field(default_factory=lambda: secrets.token_hex(32))
    token_ttl_seconds: int = 7 * 86400
    invite_codes: tuple[str, ...] = ()
    admin_username: str = ""
    admin_password: str = ""
    external_auth_url: str = ""             # 如 http://127.0.0.1:3000，对接 fe/server 统一账号中心
    external_jwt_secret: str = ""           # 与 fe/server 的 JWT_SECRET 一致，用于零延迟本地验签
    cors_origins: tuple[str, ...] = ("*",)
    max_body_bytes: int = 10 * 1024 * 1024  # 默认 10MB（防止大图/长录音打爆内存）
    allow_textbook_pages: bool = True       # 公网商用请设为 False（规避教材扫描页版权风险）
    enable_video_export: bool = True        # 轻量服务器无 Playwright/FFmpeg 时可设为 False
    deploy_region: str = "global"           # cn（国内百炼主力） | global（海外 Gemini 优先）
    quota_llm_daily: int = 0                # 0 表示本地开发不限；生产可设 80
    quota_photo_daily: int = 0              # 生产可设 15
    quota_tts_daily: int = 0                # 生产可设 120
    quota_video_daily: int = 0              # 生产可设 5

    @property
    def auth_provider(self) -> str:
        return "fe_server" if self.external_auth_url else "local"

    @classmethod
    def from_env(
        cls,
        *,
        auth_enabled: bool | None = None,
        allow_textbook_pages: bool | None = None,
        enable_video_export: bool | None = None,
        max_body_mb: int | None = None,
        invite_codes: list[str] | tuple[str, ...] | None = None,
        quota_limits: dict[str, int] | None = None,
        external_auth_url: str | None = None,
        external_jwt_secret: str | None = None,
    ) -> "K12SecurityConfig":
        raw_secret = (os.getenv("K12_AUTH_SECRET") or "").strip()
        raw_invites = (
            tuple(str(c).strip() for c in invite_codes if str(c).strip())
            if invite_codes is not None
            else tuple(c.strip() for c in (os.getenv("K12_INVITE_CODES") or "").split(",") if c.strip())
        )
        raw_cors = tuple(
            o.strip() for o in (os.getenv("K12_CORS_ORIGINS") or "*").split(",") if o.strip()
        ) or ("*",)
        mb = max_body_mb if max_body_mb is not None else _env_int("K12_MAX_BODY_MB", 10)
        q_map = quota_limits or {}
        eff_auth = auth_enabled if auth_enabled is not None else _env_bool("K12_AUTH_ENABLED", False)
        eff_ext_url = (
            external_auth_url
            if external_auth_url is not None
            else (os.getenv("K12_EXTERNAL_AUTH_URL") or "")
        ).strip().rstrip("/")
        eff_ext_secret = (
            external_jwt_secret
            if external_jwt_secret is not None
            else (os.getenv("K12_EXTERNAL_JWT_SECRET") or os.getenv("JWT_SECRET") or "")
        ).strip()
        return cls(
            auth_enabled=eff_auth,
            auth_secret=raw_secret or secrets.token_hex(32),
            token_ttl_seconds=max(300, _env_int("K12_TOKEN_TTL_SECONDS", 7 * 86400)),
            invite_codes=raw_invites,
            admin_username=(os.getenv("K12_ADMIN_USERNAME") or "").strip().lower(),
            admin_password=(os.getenv("K12_ADMIN_PASSWORD") or "").strip(),
            external_auth_url=eff_ext_url,
            external_jwt_secret=eff_ext_secret,
            cors_origins=raw_cors,
            max_body_bytes=max(1, mb) * 1024 * 1024,
            allow_textbook_pages=(
                allow_textbook_pages
                if allow_textbook_pages is not None
                else _env_bool("K12_ALLOW_TEXTBOOK_PAGES", True)
            ),
            enable_video_export=(
                enable_video_export
                if enable_video_export is not None
                else _env_bool("K12_ENABLE_VIDEO_EXPORT", True)
            ),
            deploy_region=(os.getenv("K12_DEPLOY_REGION") or "global").strip().lower() or "global",
            quota_llm_daily=int(q_map.get("llm", _env_int("K12_QUOTA_LLM_DAILY", 0))),
            quota_photo_daily=int(q_map.get("photo", _env_int("K12_QUOTA_PHOTO_DAILY", 0))),
            quota_tts_daily=int(q_map.get("tts", _env_int("K12_QUOTA_TTS_DAILY", 0))),
            quota_video_daily=int(q_map.get("video", _env_int("K12_QUOTA_VIDEO_DAILY", 0))),
        )

    def quota_for_group(self, group: str) -> int:
        return {
            "llm": self.quota_llm_daily,
            "photo": self.quota_photo_daily,
            "tts": self.quota_tts_daily,
            "video": self.quota_video_daily,
        }.get(group, 0)


class K12AuthManager:
    """用户注册、登录校验与签名会话管理器。"""

    def __init__(self, store: K12StudyStore, config: K12SecurityConfig) -> None:
        self.store = store
        self.config = config
        self._bootstrap_admin()

    def _bootstrap_admin(self) -> None:
        if self.config.admin_username and self.config.admin_password:
            existing = self.store.get_user_by_username(self.config.admin_username)
            if existing is None:
                try:
                    self.store.create_user(
                        username=self.config.admin_username,
                        password_hash=hash_password(self.config.admin_password),
                        display_name="管理员",
                        student_id=f"admin_{self.config.admin_username}",
                        role="admin",
                    )
                except Exception:
                    pass

    @staticmethod
    def public_user(raw: dict[str, Any]) -> dict[str, Any]:
        return {
            "user_id": str(raw["user_id"]),
            "username": str(raw["username"]),
            "display_name": str(raw.get("display_name") or raw["username"]),
            "student_id": str(raw["student_id"]),
            "role": str(raw.get("role") or "student"),
        }

    def register(
        self,
        *,
        username: str,
        password: str,
        display_name: str = "",
        invite_code: str = "",
    ) -> dict[str, Any]:
        uname = (username or "").strip().lower()
        if len(uname) < 2 or len(uname) > 32:
            raise ValueError("用户名长度需在 2~32 个字符之间")
        if self.config.invite_codes:
            if (invite_code or "").strip() not in self.config.invite_codes:
                raise PermissionError("邀请码无效或已过期，请向管理员获取内测邀请码")
        if self.store.get_user_by_username(uname) is not None:
            raise ValueError("该用户名已被注册，请直接登录或更换用户名")
        pw_hash = hash_password(password)
        raw = self.store.create_user(
            username=uname,
            password_hash=pw_hash,
            display_name=(display_name or uname).strip()[:32],
            student_id=f"stu_{uname}",
            role="student",
        )
        return self.public_user(raw)

    def authenticate(self, username: str, password: str) -> dict[str, Any] | None:
        raw = self.store.get_user_by_username(username)
        if raw is None:
            return None
        if not verify_password(password, str(raw["password_hash"])):
            return None
        return self.public_user(raw)

    def issue_token(self, user: dict[str, Any], *, now_ts: float | None = None) -> str:
        iat = int(now_ts if now_ts is not None else time.time())
        payload = {
            "uid": user["user_id"],
            "username": user["username"],
            "display_name": user.get("display_name", user["username"]),
            "student_id": user["student_id"],
            "role": user.get("role", "student"),
            "iat": iat,
            "exp": iat + self.config.token_ttl_seconds,
        }
        payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
        sig = hmac.new(self.config.auth_secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256).digest()
        return f"{payload_b64}.{_b64url_encode(sig)}"

    def verify_token(self, token: str, *, now_ts: float | None = None) -> dict[str, Any] | None:
        raw = (token or "").strip()
        if "." not in raw:
            return None
        # 支持对接 fe/server 的标准 3 段式 HS256 JWT（header.payload.signature）
        if raw.count(".") == 2:
            if self.config.external_jwt_secret:
                return verify_fe_server_jwt(raw, self.config.external_jwt_secret, now_ts=now_ts)
            return None
        try:
            payload_b64, sig_b64 = raw.split(".", 1)
            expected_sig = hmac.new(
                self.config.auth_secret.encode("utf-8"),
                payload_b64.encode("ascii"),
                hashlib.sha256,
            ).digest()
            actual_sig = _b64url_decode(sig_b64)
            if not hmac.compare_digest(actual_sig, expected_sig):
                return None
            payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
            if not isinstance(payload, dict):
                return None
            cur_ts = float(now_ts if now_ts is not None else time.time())
            if float(payload.get("exp", 0)) < cur_ts:
                return None
            return {
                "user_id": str(payload["uid"]),
                "username": str(payload["username"]),
                "display_name": str(payload.get("display_name") or payload["username"]),
                "student_id": str(payload["student_id"]),
                "role": str(payload.get("role") or "student"),
                "source": "local",
            }
        except Exception:
            return None


def normalize_fe_server_user(raw: dict[str, Any]) -> dict[str, Any]:
    """将 `fe/server` 的 JWT 载荷或 userInfo / profile 规范化为 k12_tutor 统一用户对象。"""
    raw_id = raw.get("id") if raw.get("id") is not None else raw.get("userId")
    if raw_id is None or str(raw_id).strip() == "":
        raise ValueError("fe/server 用户载荷缺少 id / userId")

    openid = str(raw.get("openid") or "").strip()
    username = str(raw.get("username") or "").strip()
    if not username and openid:
        for prefix in ("web_", "admin_", "user_"):
            if openid.startswith(prefix) and len(openid) > len(prefix):
                username = openid[len(prefix) :]
                break
        if not username:
            username = openid
    if not username:
        username = f"user_{raw_id}"

    display_name = str(raw.get("nickname") or raw.get("display_name") or username).strip() or username
    roles_raw = raw.get("roles") or []
    role_codes: set[str] = set()
    if isinstance(roles_raw, (list, tuple)):
        for r in roles_raw:
            if isinstance(r, dict) and r.get("code"):
                role_codes.add(str(r["code"]).strip().lower())
            elif isinstance(r, str) and r.strip():
                role_codes.add(r.strip().lower())
    role = "admin" if "admin" in role_codes else "student"

    user: dict[str, Any] = {
        "user_id": f"fe_{raw_id}",
        "username": username,
        "display_name": display_name,
        "student_id": f"fe_u{raw_id}",
        "role": role,
        "source": "fe_server",
    }
    if raw.get("avatar"):
        user["avatar"] = str(raw["avatar"])
    return user


def verify_fe_server_jwt(token: str, secret: str, *, now_ts: float | None = None) -> dict[str, Any] | None:
    """离线校验 `fe/server` (`TokenService`) 签发的 3 段式 HS256 JWT。"""
    raw = (token or "").strip()
    if not secret or raw.count(".") != 2:
        return None
    try:
        enc_header, enc_body, sig_b64 = raw.split(".", 2)
        signing_input = f"{enc_header}.{enc_body}".encode("ascii")
        expected_sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
        actual_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(actual_sig, expected_sig):
            return None
        header = json.loads(_b64url_decode(enc_header).decode("utf-8"))
        if not isinstance(header, dict) or header.get("alg") != "HS256":
            return None
        payload = json.loads(_b64url_decode(enc_body).decode("utf-8"))
        if not isinstance(payload, dict):
            return None
        cur_ts = float(now_ts if now_ts is not None else time.time())
        if payload.get("exp") is not None and float(payload["exp"]) < cur_ts:
            return None
        return normalize_fe_server_user(payload)
    except Exception:
        return None


class ExternalAuthError(RuntimeError):
    """对接外部账号中心（如 `fe/server`）时透传给前端的业务或网关异常。"""

    def __init__(self, message: str, *, status_code: int = 502) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = int(status_code)


def _extract_nest_error(resp: httpx.Response, fallback: str) -> str:
    try:
        data = resp.json()
        if isinstance(data, dict):
            msg = data.get("message") or data.get("error")
            if isinstance(msg, list):
                joined = "；".join(str(x) for x in msg if x)
                if joined:
                    return joined
            elif isinstance(msg, str) and msg.strip():
                return msg.strip()
    except Exception:
        pass
    return fallback


class ExternalFeServerAuthClient:
    """对接 sibling NestJS 后端 `fe/server` 的认证代理客户端（支持登录、注册、资料查询与短期缓存）。"""

    def __init__(
        self,
        base_url: str,
        *,
        timeout: float = 8.0,
        cache_ttl_seconds: float = 60.0,
        transport: httpx.BaseTransport | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.strip().rstrip("/")
        self.cache_ttl_seconds = max(0.0, float(cache_ttl_seconds))
        self._owns_client = client is None
        self._client = (
            client
            if client is not None
            else httpx.Client(base_url=self.base_url, timeout=timeout, transport=transport)
        )
        self._lock = threading.Lock()
        self._token_cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self._user_cache: dict[str, tuple[float, dict[str, Any]]] = {}

    @staticmethod
    def _token_key(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    def _remember(self, token: str, user: dict[str, Any]) -> None:
        now = time.monotonic()
        with self._lock:
            if token and self.cache_ttl_seconds > 0:
                self._token_cache[self._token_key(token)] = (now + self.cache_ttl_seconds, dict(user))
            uid = str(user.get("user_id") or "")
            if uid:
                self._user_cache[uid] = (now + max(self.cache_ttl_seconds, 300.0), dict(user))

    def enrich_user(self, user: dict[str, Any]) -> dict[str, Any]:
        """用近期缓存的昵称/头像补全纯 JWT 载荷（JWT 内不含 nickname 字段）。"""
        uid = str(user.get("user_id") or "")
        if not uid:
            return user
        now = time.monotonic()
        with self._lock:
            entry = self._user_cache.get(uid)
        if not entry or entry[0] < now:
            return user
        cached = entry[1]
        merged = dict(user)
        if cached.get("display_name"):
            merged["display_name"] = cached["display_name"]
        if cached.get("username"):
            merged["username"] = cached["username"]
        if cached.get("avatar"):
            merged["avatar"] = cached["avatar"]
        return merged

    def login(self, username: str, password: str) -> tuple[dict[str, Any], str]:
        try:
            resp = self._client.post(
                "/api/auth/admin-login",
                json={"username": (username or "").strip(), "password": password or ""},
            )
        except httpx.HTTPError as exc:
            raise ExternalAuthError(f"无法连接认证服务 ({self.base_url})：{exc}", status_code=502) from exc

        if resp.status_code not in (200, 201):
            raise ExternalAuthError(
                _extract_nest_error(resp, "账号或密码错误"),
                status_code=resp.status_code if 400 <= resp.status_code < 500 else 502,
            )

        data = resp.json()
        token = str(data.get("token") or "").strip()
        user_info = data.get("userInfo") or {}
        if not token or not isinstance(user_info, dict):
            raise ExternalAuthError("认证服务返回格式异常（缺少 token 或 userInfo）", status_code=502)
        user = normalize_fe_server_user(user_info)
        self._remember(token, user)
        return user, token

    def register(
        self,
        *,
        username: str,
        password: str,
        display_name: str = "",
        invite_code: str = "",
    ) -> tuple[dict[str, Any], str]:
        payload: dict[str, Any] = {
            "username": (username or "").strip(),
            "password": password or "",
        }
        if display_name.strip():
            payload["nickname"] = display_name.strip()
        if invite_code.strip():
            payload["inviteCode"] = invite_code.strip()

        try:
            resp = self._client.post("/api/auth/register", json=payload)
        except httpx.HTTPError as exc:
            raise ExternalAuthError(f"无法连接认证服务 ({self.base_url})：{exc}", status_code=502) from exc

        if resp.status_code not in (200, 201):
            raise ExternalAuthError(
                _extract_nest_error(resp, "注册失败，请检查输入信息"),
                status_code=resp.status_code if 400 <= resp.status_code < 500 else 502,
            )

        data = resp.json()
        token = str(data.get("token") or "").strip()
        user_info = data.get("userInfo") or {}
        if not token or not isinstance(user_info, dict):
            raise ExternalAuthError("认证服务返回格式异常（缺少 token 或 userInfo）", status_code=502)
        user = normalize_fe_server_user(user_info)
        self._remember(token, user)
        return user, token

    def fetch_profile(self, token: str, *, use_cache: bool = True) -> dict[str, Any] | None:
        raw = (token or "").strip()
        if not raw:
            return None
        tk = self._token_key(raw)
        now = time.monotonic()
        if use_cache and self.cache_ttl_seconds > 0:
            with self._lock:
                entry = self._token_cache.get(tk)
            if entry and entry[0] >= now:
                return dict(entry[1])

        try:
            resp = self._client.get(
                "/api/user/profile",
                headers={"Authorization": f"Bearer {raw}"},
            )
        except httpx.HTTPError:
            return None

        if resp.status_code in (401, 403):
            with self._lock:
                self._token_cache.pop(tk, None)
            return None
        if resp.status_code != 200:
            return None
        try:
            user = normalize_fe_server_user(resp.json())
        except Exception:
            return None
        self._remember(raw, user)
        return user

    def logout(self, token: str) -> None:
        raw = (token or "").strip()
        if not raw:
            return
        with self._lock:
            self._token_cache.pop(self._token_key(raw), None)
        try:
            self._client.post("/api/auth/logout", headers={"Authorization": f"Bearer {raw}"})
        except httpx.HTTPError:
            pass

    def close(self) -> None:
        if self._owns_client:
            self._client.close()
