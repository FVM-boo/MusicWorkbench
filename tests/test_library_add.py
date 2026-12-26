# -*- coding: utf-8 -*-
"""作品库添加歌曲全链路 API 集成测试（独立临时 root + 独立端口，绝不触碰真实数据）。

覆盖：POST /api/library/songs → GET /api/library/days → GET /api/library/songs
      → GET /media/<date>/... → DELETE /api/library/songs → 元数据与文件清理核对。
"""
from __future__ import annotations

import base64
import json
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "src"))

from music_workbench.api.app import create_app  # noqa: E402
from music_workbench.config import settings as app_settings  # noqa: E402


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _http(base: str, path: str, method: str = "GET", body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        base + path, data=data, method=method,
        headers={"Content-Type": "application/json"} if data is not None else {},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def _http_bytes(base: str, path: str) -> tuple[int, bytes]:
    url = base + urllib.parse.quote(path, safe="/")
    with urllib.request.urlopen(url, timeout=15) as resp:
        return resp.status, resp.read()


class TestLibraryAddHttp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mw_lib_add_http_")
        cls.old_appdata = os.environ.get("APPDATA")
        os.environ["APPDATA"] = cls.tmp
        cls.pdata = os.path.join(cls.tmp, "pipeline_data")
        cls.exports = os.path.join(cls.pdata, "exports")
        os.makedirs(cls.exports, exist_ok=True)
        cfg = app_settings.default_settings()
        cfg.modules["pipeline"].data_root = cls.pdata
        app_settings.save_settings(cfg)
        cls.wb_root = os.path.join(cls.tmp, "wb")
        os.makedirs(cls.wb_root, exist_ok=True)
        cls.port = _free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"

        import uvicorn
        app = create_app(root=cls.wb_root)
        config = uvicorn.Config(app, host="127.0.0.1", port=cls.port, log_level="error", access_log=False)
        cls.server = uvicorn.Server(config)
        cls.thread = threading.Thread(target=cls.server.run, daemon=True)
        cls.thread.start()
        deadline = time.time() + 12
        while time.time() < deadline:
            try:
                code, _ = _http(cls.base, "/api/health")
                if code == 200:
                    return
            except (OSError, urllib.error.URLError):
                time.sleep(0.1)
        raise RuntimeError("隔离测试服务启动超时")

    @classmethod
    def tearDownClass(cls):
        try:
            cls.server.should_exit = True
            cls.thread.join(timeout=8)
        finally:
            if cls.old_appdata is None:
                os.environ.pop("APPDATA", None)
            else:
                os.environ["APPDATA"] = cls.old_appdata

    @staticmethod
    def _item(stem: str, title: str = "", duration: str = ""):
        def enc(text: str) -> str:
            return base64.b64encode(text.encode("utf-8")).decode("ascii")
        return {
            "title": title,
            "duration": duration,
            "audio": {"name": stem + ".mp3", "data": enc("FAKE-MP3-" + stem)},
            "cover": {"name": stem + ".jpeg", "data": enc("FAKE-JPEG-" + stem)},
            "lyric": {"name": stem + ".txt", "data": enc("歌词正文\n第二行 " + stem)},
        }

    def test_full_add_read_media_delete_chain(self):
        date = "2026-12-28"
        items = [
            self._item("测试曲甲", "自定义标题甲", "02:05"),
            self._item("测试曲乙"),
        ]
        code, res = _http(self.base, "/api/library/songs", "POST", {"date": date, "items": items})
        self.assertEqual(code, 200, res)
        self.assertTrue(res["ok"])
        self.assertEqual(res["date"], date)
        self.assertEqual(res["total"], 2)
        self.assertEqual([a["seq"] for a in res["added"]], [1, 2])
        self.assertEqual(res["added"][0]["title"], "自定义标题甲")

        code, days = _http(self.base, "/api/library/days")
        self.assertEqual(code, 200)
        self.assertIn({"date": date, "count": 2}, days["days"])

        code, songs = _http(self.base, f"/api/library/songs?date={date}")
        self.assertEqual(code, 200)
        self.assertEqual(songs["total"], 2)
        first = songs["songs"][0]
        self.assertEqual(first["title"], "自定义标题甲")
        self.assertEqual(first["duration"], "02:05")
        self.assertEqual(first["status"], "OK")
        self.assertEqual(first["lyrics_chars"], 11)
        self.assertTrue(first["cover_url"].startswith(f"/media/{date}/covers/"))
        self.assertTrue(first["audio_url"].startswith(f"/media/{date}/songs/"))

        code, audio = _http_bytes(self.base, first["audio_url"])
        self.assertEqual(code, 200)
        self.assertEqual(audio, "FAKE-MP3-测试曲甲".encode("utf-8"))
        code, cover = _http_bytes(self.base, first["cover_url"])
        self.assertEqual(code, 200)
        self.assertEqual(cover, "FAKE-JPEG-测试曲甲".encode("utf-8"))

        # 删除第 1 首，核对元数据更新与文件清理
        code, dele = _http(self.base, "/api/library/songs", "DELETE",
                           {"date": date, "seq": first["seq"], "title": first["title"]})
        self.assertEqual(code, 200, dele)
        self.assertEqual(dele["files_removed"], 3)
        code, songs2 = _http(self.base, f"/api/library/songs?date={date}")
        self.assertEqual(songs2["total"], 1)
        self.assertEqual(songs2["songs"][0]["title"], "测试曲乙")
        self.assertEqual(songs2["songs"][0]["seq"], 1)

        # 删除剩余 1 首
        code, dele2 = _http(self.base, "/api/library/songs", "DELETE",
                            {"date": date, "seq": 1, "title": "测试曲乙"})
        self.assertEqual(code, 200, dele2)
        day_dir = os.path.join(self.exports, date)
        for sub in ("songs", "covers", "lyrics"):
            self.assertEqual(os.listdir(os.path.join(day_dir, sub)), [])
        with open(os.path.join(day_dir, "meta.json"), "r", encoding="utf-8") as fh:
            meta = json.load(fh)
        self.assertEqual(meta["歌曲"], [])
        self.assertEqual(meta["数量"], 0)

    def test_http_validation_errors(self):
        base_body = {"date": "2026-12-29", "items": [self._item("校验曲")]}
        cases = [
            {**base_body, "date": "bad-date"},
            {**base_body, "date": "2026-13-40"},
            {**base_body, "items": []},
            {**base_body, "items": [{"title": "无音频"}]},
            {**base_body, "items": [{**self._item("校验曲"), "duration": "xx"}]},
            {**base_body, "items": [{**self._item("校验曲"),
                                     "audio": {"name": "x.exe", "data": "YQ=="}}]},
            {**base_body, "items": [{**self._item("校验曲"),
                                     "audio": {"name": "x.mp3", "data": "!!!bad!!!"}}]},
        ]
        for body in cases:
            code, res = _http(self.base, "/api/library/songs", "POST", body)
            self.assertEqual(code, 400, (body, res))
            self.assertIn("detail", res)
        self.assertFalse(os.path.exists(os.path.join(self.exports, "2026-12-29")))


if __name__ == "__main__":
    unittest.main()
