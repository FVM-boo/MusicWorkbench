# -*- coding: utf-8 -*-
"""创作三层加固回归测试：浏览器驱动重试、启动期可重试保留、一键重试与子进程自检。"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import types
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "src"))

from fastapi import HTTPException  # noqa: E402
from music_workbench.api.routes import creator as creator_routes  # noqa: E402
from music_workbench.config import AppPaths  # noqa: E402
from music_workbench.modules.creator import atomic_state, worker  # noqa: E402
from music_workbench.modules.creator.service import CreatorService  # noqa: E402


class CreatorRecoveryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="mw_recovery_test_")
        self.svc = CreatorService(AppPaths(self.tmp))
        self.request = SimpleNamespace(
            app=SimpleNamespace(state=SimpleNamespace(creator=self.svc))
        )
        state_path = worker.qishui_state_path(self.tmp)
        os.makedirs(os.path.dirname(state_path), exist_ok=True)
        with open(state_path, "w", encoding="utf-8") as fh:
            fh.write("{}")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write_batch(self, bid: str, status: str = "failed", tracks=None, **extra):
        tracks = tracks if tracks is not None else [
            {"index": 1, "id": "T06", "title": "斗笠转圈", "lyrics": "词一", "prompt": "提示一",
             "status": "cancelled", "status_text": "已取消", "error": "驱动断开"},
            {"index": 2, "id": "T18", "title": "试音三声", "lyrics": "词二", "prompt": "提示二",
             "status": "cancelled", "status_text": "已取消", "error": "驱动断开"},
        ]
        batch = {
            "id": bid,
            "display": "测试批次",
            "status": status,
            "status_text": "失败",
            "error": "Exception: Connection closed while reading from the driver",
            "quota_limit": False,
            "await_model": None,
            "retryable": True,
            "summary": {"completed": [], "incomplete": ["斗笠转圈", "试音三声"]},
            "config": {"model": "Sway v5.5", "count": len(tracks), "preview_first": True},
            "stats": {"total": len(tracks), "planned": 0, "in_flight": 0, "exported": 0,
                      "failed": 0, "started_ts": 1, "finished_ts": 2, "current": 0, "current_title": ""},
            "tracks": tracks,
            "logs_tail": [],
            **extra,
        }
        path = os.path.join(worker.batches_dir(self.tmp), bid + ".json")
        atomic_state.write_json(path, batch)
        return batch

    def _fake_playwright_module(self, start_side_effect):
        fake_pw = mock.MagicMock()
        fake_playwright = mock.MagicMock()
        fake_playwright.start.side_effect = start_side_effect
        mod = types.ModuleType("playwright")
        sync_mod = types.ModuleType("playwright.sync_api")
        sync_mod.sync_playwright = lambda: fake_playwright
        mod.sync_api = sync_mod
        return {"playwright": mod, "playwright.sync_api": sync_mod}, fake_pw

    def test_browser_open_retries_driver_errors_then_succeeds(self):
        browser = worker.MiaoXiangBrowser(self.tmp, {"headless": True}, None)
        driver_err = Exception("Connection closed while reading from the driver")
        fake_pw = mock.MagicMock()
        modules, _ = self._fake_playwright_module([driver_err, driver_err, fake_pw])
        with mock.patch.dict(sys.modules, modules), mock.patch.object(worker.time, "sleep") as sleeper:
            browser.open()
        self.assertIsNotNone(browser.page)
        self.assertEqual(browser._pw, fake_pw)
        self.assertEqual(sleeper.call_count, 2)
        self.assertEqual([c.args[0] for c in sleeper.call_args_list], [2, 3])

    def test_browser_open_raises_clear_fatal_after_three_failures(self):
        browser = worker.MiaoXiangBrowser(self.tmp, {"headless": True}, None)
        err = Exception("Connection closed while reading from the driver")
        modules, _ = self._fake_playwright_module([err, err, err])
        with mock.patch.dict(sys.modules, modules), mock.patch.object(worker.time, "sleep"):
            with self.assertRaises(worker.FatalError) as ctx:
                browser.open()
        self.assertIn("妙响浏览器驱动启动失败", str(ctx.exception))
        self.assertIn("当前环境限制子进程", str(ctx.exception))
        self.assertIsNone(browser._pw)

    def test_browser_open_non_driver_error_fails_fast(self):
        browser = worker.MiaoXiangBrowser(self.tmp, {"headless": True}, None)
        modules, _ = self._fake_playwright_module([ValueError("bad storage_state")])
        with mock.patch.dict(sys.modules, modules):
            with self.assertRaises(worker.FatalError) as ctx:
                browser.open()
        self.assertIn("妙响浏览器启动失败", str(ctx.exception))

    def test_preserve_retryable_startup_tracks(self):
        bid = "20261225_000004_startup"
        b = self._write_batch(bid)
        state = worker.BatchState(self.tmp, bid)
        self.assertTrue(worker._preserve_retryable_startup_tracks(state))
        for tr in state.data["tracks"]:
            self.assertEqual(tr["status"], "planned")
            self.assertTrue(tr["lyrics"])
            self.assertEqual(tr["error"], "")

        # 一旦有曲目已导出，则不再视为启动期失败
        bid2 = "20261225_000005_startup"
        tracks = [
            {"index": 1, "status": "exported", "title": "已导出"},
            {"index": 2, "status": "cancelled", "title": "未生成", "lyrics": "词"},
        ]
        self._write_batch(bid2, tracks=tracks)
        state2 = worker.BatchState(self.tmp, bid2)
        self.assertFalse(worker._preserve_retryable_startup_tracks(state2))
        self.assertEqual(state2.data["tracks"][1]["status"], "cancelled")

    def test_retry_batch_restores_tracks_and_flags(self):
        bid = "20261225_000006_retry"
        tracks = [
            {"index": 1, "status": "exported", "title": "已导出", "lyrics": "词一"},
            {"index": 2, "status": "cancelled", "title": "转圈", "lyrics": "词二", "error": "驱动断开"},
            {"index": 3, "status": "blocked", "title": "上限", "lyrics": "词三", "error": "平台上限"},
            {"index": 4, "status": "failed", "title": "失败", "lyrics": "", "error": "偶发失败"},
        ]
        self._write_batch(bid, tracks=tracks, quota_limit=True,
                          await_model={"exhausted": "Sway v5.5"})
        for flag in ("pause", "confirm", "cancel"):
            self.svc._set_flag(bid, flag, True)

        res = self.svc.retry_batch(bid)
        self.assertTrue(res["ok"])
        self.assertEqual(res["restored"], 3)
        b = self.svc.get_batch(bid)
        self.assertEqual(b["status"], "queued")
        self.assertEqual(b["status_text"], "排队重试中")
        self.assertEqual(b["error"], "")
        self.assertFalse(b["quota_limit"])
        self.assertIsNone(b["await_model"])
        self.assertEqual(b["stats"]["finished_ts"], 0)
        self.assertEqual([t["status"] for t in b["tracks"]],
                         ["exported", "planned", "planned", "pending"])
        self.assertEqual(b["tracks"][1]["lyrics"], "词二")
        self.assertEqual(b["tracks"][1]["error"], "")
        for flag in ("pause", "confirm", "cancel"):
            self.assertFalse(os.path.exists(self.svc._flag_path(bid, flag)))

    def test_retry_batch_rejects_invalid_states(self):
        bid = "20261225_000007_retry"
        self._write_batch(bid, status="running")
        with self.assertRaises(ValueError):
            self.svc.retry_batch(bid)
        bid2 = "20261225_000008_retry"
        self._write_batch(bid2, status="done", tracks=[
            {"index": 1, "status": "exported", "title": "已导出", "lyrics": "词"}
        ])
        with self.assertRaises(ValueError):
            self.svc.retry_batch(bid2)
        with self.assertRaises(FileNotFoundError):
            self.svc.retry_batch("20261225_999999_missing")

    def test_retry_api_endpoint(self):
        bid = "20261225_000009_retryapi"
        self._write_batch(bid)
        res = creator_routes.creator_retry_batch(self.request, bid)
        self.assertTrue(res["ok"])
        self.assertEqual(res["batch"]["status"], "queued")
        with self.assertRaises(HTTPException) as ctx:
            creator_routes.creator_retry_batch(self.request, "20261225_999999_missing")
        self.assertEqual(ctx.exception.status_code, 404)
        self._write_batch("20261225_000010_retryapi", status="running")
        with self.assertRaises(HTTPException) as ctx:
            creator_routes.creator_retry_batch(self.request, "20261225_000010_retryapi")
        self.assertEqual(ctx.exception.status_code, 400)

    def test_status_reports_child_process_ok(self):
        status = self.svc.status()
        self.assertIn("child_process_ok", status)
        self.assertIs(status["child_process_ok"], True)

        with mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 5, b"", b"")):
            bad = self.svc.status(force=True)
        self.assertIs(bad["child_process_ok"], False)
        # 自检失败不缓存，恢复后再次强制检测应为 True
        self.assertIs(self.svc.status(force=True)["child_process_ok"], True)

    def test_child_probe_caches_success(self):
        with mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, b"1\n", b"")) as run_mock:
            self.svc._probe_child_process(force=True)
            self.svc.status()
            self.assertEqual(run_mock.call_count, 1)


if __name__ == "__main__":
    unittest.main()
