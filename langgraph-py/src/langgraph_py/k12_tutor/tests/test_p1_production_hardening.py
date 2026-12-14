"""生产上线加固全量离线单测（0 API 费用）：

覆盖上线前 4 个工程坑 + 3 个现实坑：
1. 鉴权登录、邀请码注册、HttpOnly Cookie、账号隔离（防越权伪造 student_id）；
2. 每日配额限流（429）与请求体体积上限（413）；
3. FallbackK12LLM 429 冷却熔断器 + 国内(cn)/海外(global)线路一键切换；
4. 运行时会话跨重启持久化（英语情景对话、费曼实况课堂、视频导出任务）；
5. 版权合规开关（`allow_textbook_pages=False`）与轻量机 MP4 开关（`enable_video_export=False`）；
6. 精简生产部署套件文件完整性验证（Dockerfile / docker-compose / Caddyfile / requirements-k12）。
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import hmac
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch

import httpx
from starlette.testclient import TestClient

from langgraph_py.k12_tutor import (
    EnglishSpeakingCoach,
    ExternalFeServerAuthClient,
    FallbackK12LLM,
    FeishuKBClient,
    K12SecurityConfig,
    K12StudyStore,
    LiveClassroomService,
    MockK12LLM,
    build_default_llm,
    create_k12_web_app,
    ensure_kb_meta_db,
    validate_kb_meta_db,
    verify_fe_server_jwt,
)
from langgraph_py.k12_tutor.llm import OpenAIK12LLM


def _sign_fe_server_jwt(payload: dict, secret: str) -> str:
    """与 fe/server/src/auth/token.service.ts 完全一致的 3 段式 HS256 JWT 签发工具。"""

    def _b64u(raw: bytes) -> str:
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")

    header_b64 = _b64u(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8"))
    body_b64 = _b64u(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing = f"{header_b64}.{body_b64}"
    sig = _b64u(hmac.new(secret.encode("utf-8"), signing.encode("ascii"), hashlib.sha256).digest())
    return f"{signing}.{sig}"


class TestProductionHardening(unittest.TestCase):
    def test_auth_invite_isolation_quota_and_body_size_limit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            store = K12StudyStore(tmp_dir / "study.db")
            sec_cfg = K12SecurityConfig.from_env(
                auth_enabled=True,
                invite_codes=["VIP-2026"],
                max_body_mb=1,
                allow_textbook_pages=False,
                enable_video_export=False,
                quota_limits={"llm": 2, "photo": 1},
            )
            app = create_k12_web_app(
                kb_dir=tmp_dir / "empty_kb",
                store=store,
                audio_cache_dir=tmp_dir / "audio",
                video_cache_dir=tmp_dir / "videos",
                lab_cache_dir=tmp_dir / "labs",
                security_config=sec_cfg,
                use_env_llm=False,
                use_env_tts=False,
            )
            with TestClient(app) as client:
                # 1) 健康检查与 /api/auth/me 公开可用；业务接口未登录返回 401
                r_health = client.get("/api/health")
                self.assertEqual(r_health.status_code, 200)
                self.assertTrue(r_health.json()["auth_enabled"])

                r_me0 = client.get("/api/auth/me")
                self.assertEqual(r_me0.status_code, 200)
                self.assertFalse(r_me0.json()["authenticated"])
                self.assertTrue(r_me0.json()["invite_required"])

                self.assertEqual(client.get("/api/info").status_code, 401)
                self.assertEqual(client.get("/api/mistakes").status_code, 401)

                # 2) 错误邀请码被拒（403），正确邀请码注册并签发 HttpOnly Cookie
                r_bad_inv = client.post(
                    "/api/auth/register",
                    json={"username": "alice", "password": "secret123", "invite_code": "WRONG"},
                )
                self.assertEqual(r_bad_inv.status_code, 403)

                r_reg = client.post(
                    "/api/auth/register",
                    json={
                        "username": "alice",
                        "password": "secret123",
                        "display_name": "爱丽丝同学",
                        "invite_code": "VIP-2026",
                    },
                )
                self.assertEqual(r_reg.status_code, 200)
                self.assertEqual(r_reg.json()["user"]["student_id"], "stu_alice")

                # 3) 账号隔离：前端故意伪造 student_id=other_kid，后端必须强制锁回 stu_alice
                r_info = client.get("/api/info?student_id=other_kid")
                self.assertEqual(r_info.status_code, 200)
                self.assertEqual(r_info.json()["student_id"], "stu_alice")
                self.assertFalse(r_info.json()["features"]["allow_textbook_pages"])
                self.assertFalse(r_info.json()["features"]["enable_video_export"])

                # 4) 版权开关与轻量 MP4 开关生效（返回 403）
                self.assertEqual(client.get("/api/textbook/page/f1/1").status_code, 403)
                r_vid = client.post("/api/video/render", json={"subject": "数学"})
                self.assertEqual(r_vid.status_code, 403)
                self.assertEqual(r_vid.json()["code"], "VIDEO_EXPORT_DISABLED")

                # 5) 每日额度限流：llm 限 2 次，第 3 次返回 429
                for _ in range(2):
                    r_ok = client.post(
                        "/api/tutor/ask",
                        json={"question": "1/8 + 3/8 等于多少？", "subject": "数学"},
                    )
                    self.assertEqual(r_ok.status_code, 200)
                r_429 = client.post(
                    "/api/tutor/ask",
                    json={"question": "再来一题", "subject": "数学"},
                )
                self.assertEqual(r_429.status_code, 429)
                self.assertEqual(r_429.json()["code"], "DAILY_QUOTA_EXCEEDED")

                # 6) 请求体大小门禁（> 1MB 返回 413）
                huge_payload = {"question": "A" * (1024 * 1024 + 2048)}
                r_413 = client.post("/api/tutor/ask", json=huge_payload)
                self.assertEqual(r_413.status_code, 413)

                # 7) 退出登录并重新登录验证密码校验
                self.assertEqual(client.post("/api/auth/logout").status_code, 200)
                self.assertEqual(client.get("/api/info").status_code, 401)
                self.assertEqual(
                    client.post("/api/auth/login", json={"username": "alice", "password": "wrong"}).status_code,
                    401,
                )
                self.assertEqual(
                    client.post("/api/auth/login", json={"username": "alice", "password": "secret123"}).status_code,
                    200,
                )
                self.assertEqual(client.get("/api/info").status_code, 200)
            store.close()

    def test_llm_429_cooldown_circuit_breaker_and_cn_vs_global_routing(self) -> None:
        # 1) 429 冷却熔断器：主引擎抛 429 后进入冷却窗口，第 2 次请求直接跳过主引擎零延迟走兜底
        primary = MockK12LLM(responses=[RuntimeError("Error 429: RESOURCE_EXHAUSTED")])
        backup = MockK12LLM(default_response="qwen_ok")
        router = FallbackK12LLM([("gemini", primary), ("qwen", backup)], cooldown_seconds=60.0)

        r1 = router.complete([{"role": "user", "content": "hi"}])
        self.assertEqual(r1.content, "qwen_ok")
        self.assertEqual(r1.provider, "qwen")
        self.assertEqual(len(primary.calls), 1)
        self.assertEqual(len(backup.calls), 1)

        r2 = router.complete([{"role": "user", "content": "hi again"}])
        self.assertEqual(r2.content, "qwen_ok")
        # 冷却期间主引擎不再被调用，避免重复等 429
        self.assertEqual(len(primary.calls), 1)
        self.assertEqual(len(backup.calls), 2)
        stats = router.get_stats()
        self.assertGreaterEqual(stats["cooldown_skip_count"], 1)
        self.assertIn("gemini", stats["active_cooldowns"])

        # 2) 国内 vs 海外路由切换验证
        env_both = {
            "GEMINI_API_KEY": "fake-gemini-key",
            "DASHSCOPE_API_KEY": "fake-dashscope-key",
            "OPENAI_API_KEY": "",
            "K12_ALLOW_GEMINI_IN_CN": "false",
        }
        with patch.dict(os.environ, env_both, clear=False):
            llm_cn = build_default_llm(deploy_region="cn")
            self.assertIsInstance(llm_cn, OpenAIK12LLM)
            assert isinstance(llm_cn, OpenAIK12LLM)
            self.assertEqual(llm_cn.provider_name, "qwen")

            llm_global = build_default_llm(deploy_region="global")
            self.assertIsInstance(llm_global, FallbackK12LLM)
            assert isinstance(llm_global, FallbackK12LLM)
            self.assertEqual(llm_global.provider_names, ["gemini", "qwen"])

    def test_runtime_sessions_persist_across_service_restarts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "study.db"
            # 模拟进程 1 开启情景对话、费曼课堂与视频任务
            with K12StudyStore(db_path) as store1:
                coach1 = EnglishSpeakingCoach(store=store1, llm=None)
                rp0 = coach1.start_roleplay(student_id="stu_p", scenario_id="food_order", grade=3)

                cls1 = LiveClassroomService(store=store1, kb_dir=Path(tmp) / "empty_kb", llm=None)
                cl0 = cls1.start_classroom(student_id="stu_p", subject="数学", grade=3)

                store1.save_runtime_session(
                    "vjob_test_1",
                    "video_job",
                    "stu_p",
                    {"job_id": "vjob_test_1", "status": "done", "message": "ok"},
                )

            # 模拟完全重启进程 2（全新内存实例），验证无缝续接会话与查询视频任务
            with K12StudyStore(db_path) as store2:
                coach2 = EnglishSpeakingCoach(store=store2, llm=None)
                rp1 = coach2.submit_roleplay_turn(
                    session_id=rp0.session_id,
                    student_id="stu_p",
                    scenario_id="food_order",
                    student_reply="I'd like some cake, please.",
                )
                self.assertEqual(rp1.session_id, rp0.session_id)
                self.assertEqual(rp1.turn_index, 2)

                cls2 = LiveClassroomService(store=store2, kb_dir=Path(tmp) / "empty_kb", llm=None)
                cl1 = cls2.submit_student_explanation(
                    session_id=cl0.session_id,
                    student_id="stu_p",
                    explanation=f"因为{cl0.correct_key_idea}",
                )
                self.assertTrue(cl1.resolved)

                app = create_k12_web_app(
                    kb_dir=Path(tmp) / "empty_kb",
                    store=store2,
                    use_env_llm=False,
                    use_env_tts=False,
                )
                with TestClient(app) as client:
                    r_job = client.get("/api/video/jobs/vjob_test_1")
                    self.assertEqual(r_job.status_code, 200)
                    self.assertEqual(r_job.json()["status"], "done")

    def test_fe_server_hs256_jwt_verification_and_role_mapping(self) -> None:
        secret = "fe-server-shared-jwt-secret"
        now = int(time.time())
        stu_token = _sign_fe_server_jwt(
            {"userId": 42, "openid": "web_xiaoming", "roles": [], "permissions": [], "iat": now, "exp": now + 3600},
            secret,
        )
        user = verify_fe_server_jwt(stu_token, secret, now_ts=now + 10)
        self.assertIsNotNone(user)
        assert user is not None
        self.assertEqual(user["user_id"], "fe_42")
        self.assertEqual(user["username"], "xiaoming")
        self.assertEqual(user["student_id"], "fe_u42")
        self.assertEqual(user["role"], "student")
        self.assertEqual(user["source"], "fe_server")

        admin_token = _sign_fe_server_jwt(
            {
                "userId": 1,
                "openid": "admin_boss",
                "roles": ["admin"],
                "permissions": ["*"],
                "iat": now,
                "exp": now + 3600,
            },
            secret,
        )
        admin = verify_fe_server_jwt(admin_token, secret, now_ts=now + 10)
        self.assertIsNotNone(admin)
        assert admin is not None
        self.assertEqual(admin["role"], "admin")
        self.assertEqual(admin["username"], "boss")

        # 过期与错误密钥均须拒签
        self.assertIsNone(verify_fe_server_jwt(stu_token, secret, now_ts=now + 4000))
        self.assertIsNone(verify_fe_server_jwt(stu_token, "wrong-secret", now_ts=now + 10))

    def test_fe_server_auth_proxy_register_login_profile_and_errors(self) -> None:
        secret = "fe-server-bridge-secret-2026"
        now = int(time.time())
        db_users: dict[str, dict] = {}
        next_id = [77]

        def _mock_fe_server(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path == "/api/auth/register" and request.method == "POST":
                body = json.loads(request.content.decode("utf-8"))
                uname = body.get("username", "")
                if uname in db_users:
                    return httpx.Response(400, json={"statusCode": 400, "message": "账号已存在"})
                uid = next_id[0]
                next_id[0] += 1
                info = {
                    "id": uid,
                    "openid": f"web_{uname}",
                    "username": uname,
                    "nickname": body.get("nickname") or uname,
                    "roles": [],
                    "_pw": body.get("password", ""),
                }
                db_users[uname] = info
                tok = _sign_fe_server_jwt(
                    {"userId": uid, "openid": info["openid"], "roles": [], "permissions": [], "iat": now, "exp": now + 7200},
                    secret,
                )
                return httpx.Response(201, json={"token": tok, "userInfo": {k: v for k, v in info.items() if k != "_pw"}})

            if path == "/api/auth/admin-login" and request.method == "POST":
                body = json.loads(request.content.decode("utf-8"))
                info = db_users.get(body.get("username", ""))
                if not info or info["_pw"] != body.get("password"):
                    return httpx.Response(401, json={"statusCode": 401, "message": "账号或密码错误"})
                tok = _sign_fe_server_jwt(
                    {"userId": info["id"], "openid": info["openid"], "roles": [], "permissions": [], "iat": now, "exp": now + 7200},
                    secret,
                )
                return httpx.Response(201, json={"token": tok, "userInfo": {k: v for k, v in info.items() if k != "_pw"}})

            if path == "/api/user/profile" and request.method == "GET":
                auth_hdr = request.headers.get("authorization", "")
                tok = auth_hdr[7:] if auth_hdr.lower().startswith("bearer ") else ""
                verified = verify_fe_server_jwt(tok, secret, now_ts=now + 5)
                if not verified:
                    return httpx.Response(401, json={"statusCode": 401, "message": "token 无效"})
                for info in db_users.values():
                    if f"fe_{info['id']}" == verified["user_id"]:
                        return httpx.Response(200, json={k: v for k, v in info.items() if k != "_pw"})
                return httpx.Response(404, json={"statusCode": 404, "message": "用户不存在"})

            if path == "/api/auth/logout" and request.method == "POST":
                return httpx.Response(201, json={"ok": True})

            return httpx.Response(404, json={"message": f"unexpected {path}"})

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            store = K12StudyStore(tmp_dir / "study.db")
            ext_client = ExternalFeServerAuthClient(
                "http://fe-server.test",
                transport=httpx.MockTransport(_mock_fe_server),
            )
            sec_cfg = K12SecurityConfig.from_env(
                auth_enabled=True,
                external_auth_url="http://fe-server.test",
                external_jwt_secret=secret,
            )
            app = create_k12_web_app(
                kb_dir=tmp_dir / "empty_kb",
                store=store,
                security_config=sec_cfg,
                external_auth_client=ext_client,
                use_env_llm=False,
                use_env_tts=False,
            )
            with TestClient(app) as client:
                # 1) 未登录状态明确报告 auth_provider=fe_server
                r_me0 = client.get("/api/auth/me")
                self.assertEqual(r_me0.status_code, 200)
                self.assertEqual(r_me0.json()["auth_provider"], "fe_server")
                self.assertFalse(r_me0.json()["authenticated"])
                self.assertEqual(client.get("/api/info").status_code, 401)

                # 2) 注册自动代理到 fe/server，返回标准 3 段 JWT 并写 HttpOnly Cookie
                r_reg = client.post(
                    "/api/auth/register",
                    json={"username": "kid_fe", "password": "Password123", "display_name": "乐乐同学"},
                )
                self.assertEqual(r_reg.status_code, 200)
                reg_body = r_reg.json()
                self.assertEqual(reg_body["auth_provider"], "fe_server")
                self.assertEqual(reg_body["token"].count("."), 2)
                self.assertEqual(reg_body["user"]["student_id"], "fe_u77")
                self.assertEqual(reg_body["user"]["display_name"], "乐乐同学")

                # 3) 重复注册透传 400 中文错误信息
                r_dup = client.post(
                    "/api/auth/register",
                    json={"username": "kid_fe", "password": "Password123"},
                )
                self.assertEqual(r_dup.status_code, 400)
                self.assertIn("账号已存在", r_dup.json()["error"])

                # 4) 刷新会话 /api/auth/me 保留昵称，且 /api/info 强制锁定 student_id=fe_u77
                r_me1 = client.get("/api/auth/me")
                self.assertTrue(r_me1.json()["authenticated"])
                self.assertEqual(r_me1.json()["user"]["display_name"], "乐乐同学")

                r_info = client.get("/api/info?student_id=someone_else")
                self.assertEqual(r_info.status_code, 200)
                self.assertEqual(r_info.json()["student_id"], "fe_u77")
                self.assertEqual(r_info.json()["features"]["auth_provider"], "fe_server")

                # 5) 退出登录 + 密码错误 401 + 正确密码重新登录
                self.assertEqual(client.post("/api/auth/logout").status_code, 200)
                self.assertEqual(client.get("/api/info").status_code, 401)
                self.assertEqual(
                    client.post("/api/auth/login", json={"username": "kid_fe", "password": "wrong"}).status_code,
                    401,
                )
                r_login = client.post("/api/auth/login", json={"username": "kid_fe", "password": "Password123"})
                self.assertEqual(r_login.status_code, 200)
                self.assertEqual(r_login.json()["user"]["student_id"], "fe_u77")

                # 6) 即使不配 K12_EXTERNAL_JWT_SECRET，也能通过 /api/user/profile 兜底校验 Bearer Token
                tok = r_login.json()["token"]

            ext_client2 = ExternalFeServerAuthClient(
                "http://fe-server.test",
                transport=httpx.MockTransport(_mock_fe_server),
            )
            sec_cfg_no_secret = K12SecurityConfig.from_env(
                auth_enabled=True,
                external_auth_url="http://fe-server.test",
                external_jwt_secret="",
            )
            app2 = create_k12_web_app(
                kb_dir=tmp_dir / "empty_kb",
                store=store,
                security_config=sec_cfg_no_secret,
                external_auth_client=ext_client2,
                use_env_llm=False,
                use_env_tts=False,
            )
            with TestClient(app2) as client2:
                r_bearer = client2.get("/api/info", headers={"Authorization": f"Bearer {tok}"})
                self.assertEqual(r_bearer.status_code, 200)
                self.assertEqual(r_bearer.json()["student_id"], "fe_u77")

            ext_client.close()
            ext_client2.close()
            store.close()

    def test_kb_sync_feishu_drive_and_oss_url_priority(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            # 1) 构造最小合法的 kb_meta.db 与其 gzip 压缩包
            src_db = tmp_dir / "src_kb_meta.db"
            with sqlite3.connect(src_db) as conn:
                conn.execute("CREATE TABLE kb_files (file_id TEXT PRIMARY KEY, kb_id TEXT, chunk_count INT)")
                conn.execute("CREATE TABLE kb_documents (doc_id TEXT PRIMARY KEY, kb_id TEXT, node_type TEXT, doc_json TEXT)")
                conn.execute("INSERT INTO kb_files VALUES ('f1', 'k12_primary_math_concepts', 3)")
                conn.execute("INSERT INTO kb_documents VALUES ('d1', 'k12_primary_math_concepts', 'chunk', '{\"content\":\"分数\"}')")
                conn.commit()
            self.assertTrue(validate_kb_meta_db(src_db))
            gz_bytes = gzip.compress(src_db.read_bytes())

            feishu_store: dict[str, bytes] = {}

            def _mock_handler(request: httpx.Request) -> httpx.Response:
                url_str = str(request.url)
                if url_str.startswith("https://oss.example.test/k12/kb_meta.db.gz"):
                    if request.headers.get("authorization") != "Bearer oss-secret":
                        return httpx.Response(403, text="Forbidden")
                    return httpx.Response(200, content=gz_bytes)
                if request.url.path == "/open-apis/auth/v3/tenant_access_token/internal":
                    return httpx.Response(200, json={"code": 0, "tenant_access_token": "t_fake_token"})
                if request.url.path == "/open-apis/drive/v1/files/upload_all":
                    feishu_store["file_tok_kb_gz"] = gz_bytes
                    return httpx.Response(200, json={"code": 0, "data": {"file_token": "file_tok_kb_gz"}})
                if request.url.path == "/open-apis/drive/v1/files":
                    return httpx.Response(
                        200,
                        json={
                            "code": 0,
                            "data": {
                                "files": [{"name": "kb_meta.db.gz", "token": "file_tok_kb_gz"}],
                                "has_more": False,
                            },
                        },
                    )
                if request.url.path == "/open-apis/drive/v1/files/file_tok_kb_gz/download":
                    return httpx.Response(
                        200,
                        content=feishu_store["file_tok_kb_gz"],
                        headers={"content-type": "application/octet-stream"},
                    )
                return httpx.Response(404, json={"code": 404, "msg": f"unexpected {url_str}"})

            transport = httpx.MockTransport(_mock_handler)

            # 2) 上传到飞书（自动 gzip 压缩）
            with FeishuKBClient(app_id="cli_a", app_secret="sec_b", transport=transport) as fc:
                up = fc.upload_kb(src_db, "fld_k12_kb", compress_gzip=True)
                self.assertEqual(up["file_token"], "file_tok_kb_gz")
                self.assertEqual(up["file_name"], "kb_meta.db.gz")

            # 3) 从飞书文件夹自动按名发现并拉取解压 -> 自动通过 SQLite 校验
            kb_dir_feishu = tmp_dir / "kb_feishu"
            r_fs = ensure_kb_meta_db(
                kb_dir_feishu,
                remote_url="",
                feishu_app_id="cli_a",
                feishu_app_secret="sec_b",
                feishu_folder_token="fld_k12_kb",
                feishu_file_token="",
                transport=transport,
            )
            self.assertEqual(r_fs["status"], "downloaded")
            self.assertEqual(r_fs["source"], "feishu_drive")
            self.assertTrue(validate_kb_meta_db(kb_dir_feishu / "kb_meta.db"))

            # 4) 再次调用（未传 force）直接命中本地 0ms 跳过
            r_skip = ensure_kb_meta_db(
                kb_dir_feishu,
                remote_url="https://oss.example.test/k12/kb_meta.db.gz",
                transport=transport,
            )
            self.assertEqual(r_skip["status"], "local_ok")

            # 5) 切换阿里云 OSS URL（优先于飞书）+ 自定义鉴权头 + --force 覆盖刷新
            r_oss = ensure_kb_meta_db(
                kb_dir_feishu,
                force=True,
                remote_url="https://oss.example.test/k12/kb_meta.db.gz",
                remote_auth_header="Bearer oss-secret",
                feishu_app_id="cli_a",
                feishu_app_secret="sec_b",
                feishu_folder_token="fld_k12_kb",
                transport=transport,
            )
            self.assertEqual(r_oss["status"], "downloaded")
            self.assertEqual(r_oss["source"], "remote_url")
            self.assertTrue(validate_kb_meta_db(kb_dir_feishu / "kb_meta.db"))

    def test_deploy_kit_files_exist(self) -> None:
        repo_root = Path(__file__).resolve().parents[4]
        deploy_dir = repo_root / "deploy" / "k12_tutor"
        for fname in (
            "Dockerfile",
            "docker-compose.yml",
            "Caddyfile",
            "requirements-k12.txt",
            ".env.prod.example",
            "DEPLOY.md",
            "ecs/nginx-k12.conf",
            "ecs/k12.config.cjs",
            "ecs/start-k12.sh",
            "ecs/.env.ecs.example",
            "ecs/deploy-ecs.sh",
            "ecs/upload-k12-ecs.sh",
            "ecs/backup-study-db.sh",
        ):
            self.assertTrue((deploy_dir / fname).is_file(), f"missing deploy file: {fname}")


if __name__ == "__main__":
    unittest.main()
