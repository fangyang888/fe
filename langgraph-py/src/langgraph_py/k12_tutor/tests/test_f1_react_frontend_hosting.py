"""F1 React + Vite 独立前端 SPA 托管、CORS 与路由回退集成单测。"""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from starlette.testclient import TestClient

from langgraph_py.k12_tutor import K12StudyStore, create_k12_web_app
from langgraph_py.k12_tutor.web_app import DEFAULT_FRONTEND_DIST_DIR


class TestReactFrontendHosting(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.store = K12StudyStore(self.tmp_dir / "study.db")

        # 构造模拟 Vite dist 产物
        self.fake_dist = self.tmp_dir / "dist"
        (self.fake_dist / "assets").mkdir(parents=True)
        (self.fake_dist / "index.html").write_text(
            '<!doctype html><html><head><title>K12 React SPA</title></head><body><div id="root"></div></body></html>',
            encoding="utf-8",
        )
        (self.fake_dist / "assets" / "app.js").write_text(
            'console.log("k12_tutor_react_bundle");',
            encoding="utf-8",
        )

        self.app = create_k12_web_app(
            kb_dir=self.tmp_dir / "empty_kb",
            store=self.store,
            frontend_dist=self.fake_dist,
            use_env_llm=False,
            use_env_tts=False,
        )
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.client.close()
        self.store.close()
        self._tmp.cleanup()

    def test_root_and_spa_history_routes_return_react_index(self) -> None:
        for route in ("/", "/lessons", "/lessons/math_g3_u8_s1", "/exam", "/mistakes", "/video"):
            resp = self.client.get(route)
            self.assertEqual(resp.status_code, 200, f"route {route} failed")
            self.assertIn("K12 React SPA", resp.text)

    def test_assets_and_video_stage_and_api_coexist(self) -> None:
        # 1) 静态资源正常托管
        r_js = self.client.get("/assets/app.js")
        self.assertEqual(r_js.status_code, 200)
        self.assertIn("k12_tutor_react_bundle", r_js.text)

        # 2) /video/stage 仍指向后端 video/stage.html（MP4 导出与 iframe 零回归）
        r_stage = self.client.get("/video/stage?embed=1")
        self.assertEqual(r_stage.status_code, 200)
        self.assertIn("window.__seekToMs", r_stage.text)
        self.assertIn("STAGE_READY", r_stage.text)

        # 3) /api/info 返回 JSON 且携带 CORS 响应头
        r_info = self.client.get("/api/info", headers={"Origin": "http://localhost:5173"})
        self.assertEqual(r_info.status_code, 200)
        self.assertEqual(r_info.headers.get("access-control-allow-origin"), "*")
        self.assertIn("topics", r_info.json())

        # 4) 未知 /api/* 返回 404 JSON，不误返回 SPA index.html
        r_bad_api = self.client.get("/api/does_not_exist")
        self.assertEqual(r_bad_api.status_code, 404)
        self.assertIn("error", r_bad_api.json())

        # 5) 路径穿越不能读取 dist 之外的文件
        r_trav = self.client.get("/..%2Fstudy.db")
        self.assertEqual(r_trav.status_code, 200)
        self.assertIn("K12 React SPA", r_trav.text)

    def test_default_frontend_dist_path_points_to_repo_frontend(self) -> None:
        self.assertEqual(
            DEFAULT_FRONTEND_DIST_DIR.parts[-3:],
            ("frontend", "k12-tutor-web", "dist"),
        )


if __name__ == "__main__":
    unittest.main()
