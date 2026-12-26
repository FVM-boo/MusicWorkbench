# -*- coding: utf-8 -*-
"""上传自定义文件夹：路径校验、素材预检与接口透传单测（仅临时目录）。"""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "src"))

from fastapi import HTTPException  # noqa: E402
from music_workbench.api.routes import modules as module_routes  # noqa: E402
from music_workbench.core.upload_folder import inspect_folder, normalize_folder  # noqa: E402


class TestUploadFolder(unittest.TestCase):
    def test_normalize_folder_rejects_invalid(self):
        for bad in ("", "relative/path", "C:\\" if os.name == "nt" else "/",
                    "D:\\__mw_no_such_folder__", "C:\\a\\b\0c", "x" * 600):
            with self.subTest(bad=repr(bad)[:60]):
                with self.assertRaises(ValueError):
                    normalize_folder(bad)

    def test_error_messages_do_not_expose_internal_paths(self):
        with tempfile.TemporaryDirectory(prefix="mw_nopath_") as tmp:
            missing = os.path.join(tmp, "not_here")
            with self.assertRaises(ValueError) as ctx:
                normalize_folder(missing)
            self.assertNotIn(missing, str(ctx.exception))
            self.assertNotIn("MusicWorkbench", str(ctx.exception))
            self.assertIn("不存在", str(ctx.exception))

    def test_inspect_folder_counts_songs_subdir_and_warnings(self):
        with tempfile.TemporaryDirectory(prefix="mw_upfolder_") as tmp:
            songs = os.path.join(tmp, "songs")
            os.makedirs(songs)
            for name in ("a.mp3", "b.wav", "a.txt", "a.jpeg", "b.txt", "b.jpeg"):
                with open(os.path.join(songs, name), "wb") as fh:
                    fh.write(b"x")
            info = inspect_folder(tmp)
            self.assertEqual(info["folder"], os.path.abspath(tmp))
            self.assertEqual(info["audio_count"], 2)
            self.assertEqual(info["lyric_count"], 2)
            self.assertEqual(info["cover_count"], 2)
            self.assertEqual(info["missing_cover"], 0)
            self.assertEqual(info["missing_lyric"], 0)
            self.assertEqual(info["warnings"], [])
            os.remove(os.path.join(songs, "b.jpeg"))
            partial = inspect_folder(tmp)
            self.assertEqual(partial["missing_cover"], 1)
            self.assertTrue(any("缺少封面" in w for w in partial["warnings"]))

    def test_inspect_folder_direct_audio_and_empty(self):
        with tempfile.TemporaryDirectory(prefix="mw_upempty_") as tmp:
            with self.assertRaises(ValueError):
                inspect_folder(tmp)
            with open(os.path.join(tmp, "only.mp3"), "wb") as fh:
                fh.write(b"x")
            info = inspect_folder(tmp)
            self.assertEqual(info["audio_count"], 1)
            self.assertTrue(info["warnings"])  # 无歌词与封面提示

    def test_inspect_folder_endpoint_normalizes_and_lists(self):
        with tempfile.TemporaryDirectory(prefix="mw_upendpoint_") as tmp:
            with open(os.path.join(tmp, "track.mp3"), "wb") as fh:
                fh.write(b"x")
            req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(paths=object())))
            body = SimpleNamespace(platform="fanqie", folder=tmp)
            async def fake_list(paths, platform, folder, **kwargs):
                self.assertEqual(platform, "fanqie")
                self.assertEqual(folder, os.path.abspath(tmp))
                return [{"seq": 1, "title": "track"}]
            with patch.object(module_routes, "_list_upload_songs", side_effect=fake_list):
                res = asyncio.run(module_routes.uploader_inspect_folder(req, body))
            self.assertTrue(res["ok"])
            self.assertEqual(res["total"], 1)
            self.assertEqual(res["songs"][0]["title"], "track")

    def test_upload_rejects_invalid_folder_before_job(self):
        req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(paths=object())))
        body = SimpleNamespace(
            platform="fanqie", folder="D:\\__mw_no_such_folder__", start=None,
            count=None, test=None, range=None, next_step=False, confirm=False,
            model_dump=lambda: {"platform": "fanqie", "folder": "D:\\__mw_no_such_folder__"},
        )
        with patch.object(module_routes.manager, "list", return_value=[]):
            with self.assertRaises(HTTPException) as ctx:
                asyncio.run(module_routes.uploader_upload(req, body))
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertIn("不存在", ctx.exception.detail)


if __name__ == "__main__":
    unittest.main(verbosity=2)
