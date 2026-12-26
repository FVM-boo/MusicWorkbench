# -*- coding: utf-8 -*-
"""腾讯上传 Provider 工作台协议测试（临时 home + mock，不触碰真实登录态/外部目录）。"""
from __future__ import annotations

import asyncio
import builtins
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(PROJECT, "src"))

from music_workbench.api.app import create_app  # noqa: E402
from music_workbench.config import AppPaths  # noqa: E402
from music_workbench.core.process import ProcessResult  # noqa: E402
from music_workbench.modules.collector.providers.base import profile_locks  # noqa: E402
from music_workbench.modules.uploader import tencent_provider  # noqa: E402
from smoke_api import call  # noqa: E402


async def call_json(app, method: str, path: str, body: dict | None = None):
    """带 application/json 头的 ASGI 调用（smoke_api.call 不带该头）。"""
    route_path, _, query = path.partition("?")
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
        "method": method, "scheme": "http", "path": route_path,
        "raw_path": route_path.encode(), "query_string": query.encode(),
        "headers": [(b"host", b"testserver"), (b"content-type", b"application/json")],
        "client": ("127.0.0.1", 12345), "server": ("testserver", 80), "root_path": "",
    }
    messages = []
    sent = False

    async def receive():
        nonlocal sent
        if not sent and body is not None:
            sent = True
            return {"type": "http.request", "body": json.dumps(body).encode(), "more_body": False}
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        messages.append(message)

    await app(scope, receive, send)
    status = next((m["status"] for m in messages if m["type"] == "http.response.start"), 0)
    chunks = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    return status, json.loads(chunks)


def _import_auto_upload():
    import importlib.util
    path = os.path.join(PROJECT, "src", "music_workbench", "modules", "uploader",
                        "tencent", "auto_upload.py")
    spec = importlib.util.spec_from_file_location("mw_tencent_auto_upload_test", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


AUTO = _import_auto_upload()


class TestTencentUploader(unittest.TestCase):
    def test_capabilities(self):
        caps = tencent_provider.capabilities()
        self.assertFalse(caps["supports_start_count_range"])
        self.assertTrue(caps["supports_pause"])
        self.assertFalse(caps["supports_next_step"])
        self.assertTrue(caps["supports_background"])
        self.assertTrue(caps["needs_album_fields"])
        self.assertTrue(caps["supports_creator_library"])
        self.assertEqual(caps["timeout"], 1800.0)

    def test_protocol_marker_parsing(self):
        cases = [
            ("=== 浏览器窗口句柄：12345 ===", {"kind": "browser_hwnd", "hwnd": 12345}),
            ("=== 歌曲 3：测试歌名 ===", {"kind": "song_start", "seq": 3, "title": "测试歌名"}),
            ("=== 歌曲 3 填写完成 ✓ ===", {"kind": "song_done", "seq": 3}),
            ("=== 歌曲 4 已删除（敏感词）：检测到疑似敏感词 ===",
             {"kind": "song_deleted", "seq": 4, "reason": "检测到疑似敏感词"}),
            ("=== 上传填写全部完成 ===", {"kind": "all_done"}),
            ("=== 腾讯上传未登录，请在【设置】页登录腾讯后重试 ===", {"kind": "not_logged_in"}),
            ("普通日志行", None),
        ]
        for line, expected in cases:
            self.assertEqual(tencent_provider.parse_upload_line(line), expected, line)

    def test_pure_music_not_filtered_and_short_lyric_song_skipped(self):
        with tempfile.TemporaryDirectory(prefix="mw_tencentscan_") as tmp:
            songs = os.path.join(tmp, "songs")
            lyrics = os.path.join(tmp, "lyrics")
            os.makedirs(songs)
            os.makedirs(lyrics)
            for name in ("01_正常歌.mp3", "02_纯音乐Demo@纯音乐.mp3", "03_元信息纯音乐.mp3",
                         "04_短歌词.mp3", "05_标记纯音乐.mp3"):
                open(os.path.join(songs, name), "wb").close()
            with open(os.path.join(lyrics, "01_正常歌.txt"), "w", encoding="utf-8") as fh:
                fh.write("这是一首正常歌曲的歌词内容，足够长以通过平台校验。\n")
            with open(os.path.join(lyrics, "03_元信息纯音乐.txt"), "w", encoding="utf-8") as fh:
                fh.write("（纯音乐，无歌词）\n")
            with open(os.path.join(lyrics, "04_短歌词.txt"), "w", encoding="utf-8") as fh:
                fh.write("太短\n")
            with open(os.path.join(tmp, "meta.json"), "w", encoding="utf-8") as fh:
                json.dump({"歌曲": [{"标题": "05_标记纯音乐", "纯音乐": True}]}, fh, ensure_ascii=False)
            found = AUTO.scan_songs(__import__("pathlib").Path(tmp), 50)
            titles = [s.title for s in found]
            self.assertIn("01_正常歌", titles)
            self.assertIn("02_纯音乐Demo", titles)
            self.assertIn("03_元信息纯音乐", titles)
            self.assertIn("05_标记纯音乐", titles)
            self.assertNotIn("04_短歌词", titles)
            for s in found:
                if s.title != "01_正常歌":
                    self.assertTrue(s.pure_music)
                    self.assertEqual(s.lyrics, "")

    def test_workbench_forbids_input_and_list_json(self):
        with tempfile.TemporaryDirectory(prefix="mw_wb_") as tmp:
            os.environ["TME_UPLOADER_WORKBENCH"] = "1"
            try:
                AUTO.set_workbench_mode(True)
                with self.assertRaises(RuntimeError):
                    AUTO.safe_input("不应等待")
                with self.assertRaises(RuntimeError):
                    builtins.input("不应等待")
                songs = os.path.join(tmp, "songs")
                os.makedirs(songs)
                open(os.path.join(songs, "纯音测试@纯音乐.mp3"), "wb").close()
                buf = io.StringIO()
                with patch.dict(os.environ, {"MUSIC_WORKBENCH_ROOT": tmp}), redirect_stdout(buf):
                    rc = AUTO.main([
                        "--home", os.path.join(tmp, "tme"),
                        "--workbench", "--list-json", "--folder", tmp,
                    ])
                self.assertEqual(rc, 0)
                data = json.loads(buf.getvalue().strip())
                self.assertEqual(data["total"], 1)
                self.assertTrue(data["songs"][0]["pure_music"])
            finally:
                os.environ.pop("TME_UPLOADER_WORKBENCH", None)
                builtins.input = self._orig_input

    _orig_input = staticmethod(builtins.input)

    def test_filler_emits_sensitive_deletion_marker(self):
        with tempfile.TemporaryDirectory(prefix="mw_del_") as tmp:
            os.environ["TME_UPLOADER_WORKBENCH"] = "1"
            try:
                cfg = json.loads(json.dumps(AUTO.DEFAULT_CONFIG))
                filler = AUTO.Filler.__new__(AUTO.Filler)
                filler.cfg = cfg
                filler.page = None
                filler.deleted_songs = []
                filler._sens_started = 0
                filler._sens_seen = 0
                filler._sens_last = 0.0
                filler._sens_hooked = True
                filler.upload_audio = lambda songs: None
                filler.row_for = lambda idx, song: idx
                filler.expand_row = lambda row: row
                filler.fill_song = lambda exp, song: ["敏感词提醒: 检测到疑似敏感词"]
                filler.delete_row = lambda row, song: (True, "ok")
                filler.collapse_row = lambda row: None
                filler.shot = lambda name: None
                filler.dump_html = lambda name: None
                filler.setup_album = lambda *a, **kw: []
                song = AUTO.Song(audio=__import__("pathlib").Path(tmp) / "a.mp3",
                                 lyrics_path=None, title="敏感歌")
                buf = io.StringIO()
                with redirect_stdout(buf):
                    filler.run([song], "测试专辑", "国语", progress=AUTO._workbench_progress)
                out = buf.getvalue()
                self.assertIn("=== 歌曲 1：敏感歌 ===", out)
                self.assertIn("=== 歌曲 1 已删除（敏感词）：检测到疑似敏感词 ===", out)
                self.assertEqual(len(filler.deleted_songs), 1)
            finally:
                os.environ.pop("TME_UPLOADER_WORKBENCH", None)

    def test_config_save_backup_and_forbidden_next_step(self):
        with tempfile.TemporaryDirectory(prefix="mw_cfg_") as tmp:
            paths = AppPaths(tmp)
            cfg = tencent_provider.save_config(paths, {
                "album_name": "测试专辑", "song_genre": "国风", "ai_music": True,
                "ai_tool": "汽水妙响", "delete_sensitive": True, "test_count": 3,
                "allow_next_step": True, "click_next_step": True,
            })
            self.assertEqual(cfg["album"]["name"], "测试专辑")
            self.assertEqual(cfg["song"]["genre"], "国风")
            self.assertEqual(cfg["song"]["ai_music"], "是")
            self.assertEqual(cfg["test_count"], 3)
            self.assertFalse(cfg["allow_next_step"])
            self.assertFalse(cfg["click_next_step"])
            self.assertFalse(cfg["use_system_browser"])
            tencent_provider.save_config(paths, {"album_genre": "国风"})
            self.assertTrue(os.path.isfile(tencent_provider.config_path(paths) + ".bak"))
            self.assertEqual(tencent_provider.get_config(paths)["album"]["name"], "测试专辑")

    def test_profile_lock_conflict_returns_409_result(self):
        with tempfile.TemporaryDirectory(prefix="mw_tlock_") as tmp:
            paths = AppPaths(tmp)
            profile_locks.acquire(tencent_provider.profile(paths), "collect:tencent")
            try:
                result = asyncio.run(tencent_provider.upload(paths, folder=tmp))
                self.assertEqual(result.returncode, 409)
                self.assertIn("其它任务", result.stderr)
            finally:
                profile_locks.release(tencent_provider.profile(paths), "collect:tencent")

    def test_list_songs_parses_json(self):
        raw = json.dumps({"songs": [
            {"seq": 1, "title": "A", "pure_music": False},
            {"seq": 2, "title": "B", "pure_music": True},
        ]}, ensure_ascii=False)
        got = tencent_provider.parse_song_list("日志\n" + raw)
        self.assertEqual([s["title"] for s in got], ["A", "B"])
        self.assertEqual([s["title"] for s in tencent_provider.parse_song_list(raw, start=2)], ["B"])

    def test_api_uploader_platforms_and_config(self):
        from music_workbench.api.routes import modules as modules_routes
        with tempfile.TemporaryDirectory(prefix="mw_api_cfg_") as tmp:
            paths = AppPaths(tmp)
            app = create_app()
            with patch.object(modules_routes, "_paths", return_value=paths):
                status, data = asyncio.run(call(app, "GET", "/api/uploader/platforms"))
                self.assertEqual(status, 200)
                by_id = {p["id"]: p for p in data["platforms"]}
                self.assertEqual(set(by_id), {"fanqie", "tencent", "qishui", "migu"})
                self.assertFalse(by_id["tencent"]["capabilities"]["supports_next_step"])
                self.assertIn("tencent_config", data)
                status, cfg = asyncio.run(call_json(app, "PUT", "/api/uploader/tencent/config", {
                    "album_name": "接口测试专辑", "ai_music": True,
                }))
                self.assertEqual(status, 200)
                self.assertEqual(cfg["album"]["name"], "接口测试专辑")
                self.assertFalse(cfg["allow_next_step"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
