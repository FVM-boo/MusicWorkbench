# -*- coding: utf-8 -*-
"""上传任务重连与进度同步回归测试（仅临时目录，不杀进程、不关浏览器）。"""
from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from fastapi import HTTPException  # noqa: E402
from music_workbench.api.routes import modules as module_routes  # noqa: E402
from music_workbench.config import AppPaths  # noqa: E402
from music_workbench.core.jobs import JobManager  # noqa: E402
from music_workbench.modules.uploader import session as uploader_session  # noqa: E402


def _load_upload_script():
    path = os.path.join(ROOT, "src", "music_workbench", "modules", "uploader", "upload_songs.py")
    spec = importlib.util.spec_from_file_location("mw_upload_songs_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class UploaderReconnectTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="mw_upload_reconnect_")
        self.home = os.path.join(self.tmp, "uploader")
        self.logs = os.path.join(self.home, "logs")
        os.makedirs(self.logs, exist_ok=True)
        self.paths = AppPaths(self.tmp)
        self.request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(paths=self.paths)))

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_pid_alive(self):
        self.assertTrue(uploader_session.pid_alive(os.getpid()))
        self.assertFalse(uploader_session.pid_alive(999999999))
        self.assertFalse(uploader_session.pid_alive(None))
        self.assertFalse(uploader_session.pid_alive("abc"))

    def test_detect_session_from_session_json(self):
        payload = {
            "pid": os.getpid(), "folder": "2026-12-25", "total": 3, "start": 1, "end": 3,
            "done": 2, "results": [{"title": "甲", "ok": True}, {"title": "乙", "ok": False}],
            "status": "running", "log_file": os.path.join(self.logs, "upload_x.log"),
            "started_at": "2026-12-25 17:36:06", "updated_at": "2026-12-25 18:00:00",
        }
        with open(os.path.join(self.home, "session.json"), "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False)
        with mock.patch("music_workbench.modules.uploader.session.adapter._uploader_home", return_value=self.home):
            info = uploader_session.sync_session(self.paths)
        self.assertEqual(info["source"], "session.json")
        self.assertTrue(info["can_reconnect"])
        self.assertTrue(info["alive"])
        self.assertEqual(info["done"], 1)
        self.assertEqual(info["total"], 3)
        self.assertEqual(info["songs"], [{"title": "甲", "ok": True}, {"title": "乙", "ok": False}])
        self.assertIn("1/3", info["message"])

    def test_detect_legacy_result_and_log(self):
        results = [{"title": "歌%02d" % i, "ok": True, "seconds": 10.0} for i in range(1, 41)]
        result_path = os.path.join(self.logs, "result_20261225_181234.json")
        log_path = os.path.join(self.logs, "upload_20261225_173606.log")
        with open(result_path, "w", encoding="utf-8") as fh:
            json.dump(results, fh, ensure_ascii=False)
        with open(log_path, "w", encoding="utf-8") as fh:
            fh.write("[17:36:06] 共发现 40 首可上传歌曲（目录：2026-12-25）\n")
            fh.write("[17:36:07] 本次填写：第 1 ~ 40 首，共 40 首\n")
            fh.write("[18:12:34] 本次结果：成功 40 首，失败 0 首\n")
            fh.write("[18:12:34] === 上传填写全部完成 ===\n")
        with mock.patch("music_workbench.modules.uploader.session.adapter._uploader_home", return_value=self.home), \
             mock.patch("music_workbench.modules.uploader.session._find_uploader_pid", return_value=os.getpid()):
            info = uploader_session.sync_session(self.paths)
        self.assertEqual(info["source"], "legacy-result")
        self.assertTrue(info["can_reconnect"])
        self.assertEqual(info["done"], 40)
        self.assertEqual(info["total"], 40)
        self.assertEqual(len(info["songs"]), 40)
        self.assertEqual(info["status"], "done")
        self.assertEqual(info["songs"], [{"title": "歌%02d" % i, "ok": True} for i in range(1, 41)])
        self.assertIn("40/40", info["message"])
        self.assertEqual(info["log_file"], log_path)

    def test_upload_script_session_recorder_and_active_guard(self):
        script = _load_upload_script()
        orig_base = script.BASE
        script.BASE = __import__("pathlib").Path(self.home)
        try:
            class _Log:
                pass
            rec = script.SessionRecorder(
                _Log(), folder="2026-12-25", total=2, start=1, end=2,
                log_file=os.path.join(self.logs, "upload_x.log"), workbench=True,
            )
            rec.update(done=1, results=[{"title": "甲", "ok": True}])
            with open(os.path.join(self.home, "session.json"), encoding="utf-8") as fh:
                data = json.load(fh)
            self.assertEqual(data["done"], 1)
            self.assertEqual(data["results"], [{"title": "甲", "ok": True}])
            self.assertEqual(data["status"], "running")

            data["pid"] = 12345  # 模拟另一个仍存活的上传进程
            with open(os.path.join(self.home, "session.json"), "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False)
            with mock.patch.object(script, "pid_alive", return_value=True):
                warning = script.active_session_warning(_Log())
            self.assertIn("避免重复填表", warning)
        finally:
            script.BASE = orig_base

    def test_reconnect_api_registers_job_without_killing(self):
        fake = {
            "active": True, "can_reconnect": True, "pid": os.getpid(), "alive": True,
            "status": "done", "folder": "2026-12-25", "total": 40, "done": 40,
            "songs": [{"title": "歌%02d" % i, "ok": True} for i in range(1, 41)],
            "browser_open": True, "message": "浏览器仍打开，请人工核对后点下一步（已同步 40/40 首）",
            "log_file": "", "source": "legacy-result", "updated_at": "2026-12-25 18:12:34",
        }
        fresh_manager = JobManager()
        with mock.patch("music_workbench.api.routes.modules.manager", fresh_manager), \
             mock.patch("music_workbench.api.routes.modules.uploader_close") as close_mock, \
             mock.patch("music_workbench.api.routes.modules.uploader_session.sync_session", return_value=fake):
            res = module_routes.uploader_reconnect(self.request)
            self.assertTrue(res["ok"])
            self.assertEqual(res["session"]["done"], 40)
            job = res["job"]
            self.assertEqual(job["status"], "succeeded")
            self.assertEqual(job["result"]["done"], 40)
            self.assertEqual(job["result"]["songs"], fake["songs"])
            self.assertIsNotNone(fresh_manager.get(job["id"]))
            close_mock.assert_not_called()
            self.assertFalse(fresh_manager.terminate_processes(job["id"]))

    def test_reconnect_api_rejects_inactive(self):
        fake = {"can_reconnect": False, "message": "未检测到可重连的上传任务"}
        with mock.patch("music_workbench.api.routes.modules.uploader_session.sync_session", return_value=fake):
            with self.assertRaises(HTTPException) as ctx:
                module_routes.uploader_reconnect(self.request)
        self.assertEqual(ctx.exception.status_code, 400)

    def test_start_upload_blocked_when_session_active(self):
        fake = {"can_reconnect": True, "message": "上次上传任务仍在运行"}
        body = module_routes.UploaderUploadIn(platform="fanqie")
        with mock.patch("music_workbench.api.routes.modules.uploader_session.sync_session", return_value=fake):
            with self.assertRaises(HTTPException) as ctx:
                asyncio.run(module_routes.uploader_upload(self.request, body))
        self.assertEqual(ctx.exception.status_code, 409)

    def test_frontend_reconnect_ui_wiring(self):
        with open(os.path.join(ROOT, "web", "src", "App.vue"), encoding="utf-8") as fh:
            app = fh.read()
        with open(os.path.join(ROOT, "web", "src", "api.js"), encoding="utf-8") as fh:
            api = fh.read()
        for token in ("uploaderSession", "canReconnectUpload", "reconnectUpload",
                      "重新连接任务", "检测到上次上传任务仍在运行/浏览器仍打开",
                      "已有上传任务仍在运行，请先重新连接"):
            self.assertIn(token, app)
        self.assertIn("uploaderSession: () => request('/api/uploader/session')", api)
        self.assertIn("uploaderReconnect: () => request('/api/uploader/reconnect'", api)


if __name__ == "__main__":
    unittest.main()
