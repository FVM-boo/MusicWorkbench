# -*- coding: utf-8 -*-
"""作品库/创作成品库删除同步与歌词字数、平台上限检测单测（全部使用临时目录）。"""
from __future__ import annotations

import base64
import json
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "src"))

from music_workbench.api.routes import daily_tracks as dt  # noqa: E402
from music_workbench.core import library_ops  # noqa: E402
from music_workbench.modules.creator import worker  # noqa: E402


class TestLibraryOps(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="mw_lib_ops_")
        self.paths = SimpleNamespace(root=self.tmp)
        self.exports = os.path.join(self.tmp, "exports")
        self.day_dir = os.path.join(self.exports, "2026-12-24")
        for sub in ("songs", "covers", "lyrics"):
            os.makedirs(os.path.join(self.day_dir, sub), exist_ok=True)
        self.meta_path = os.path.join(self.day_dir, "meta.json")
        self.songs = [
            {"序号": 1, "标题": "手绢生风", "VID": "v1", "歌词": "手绢生风 脚步生风\n一甩一绕 格外轻松",
             "MP3文件": "手绢生风.mp3", "封面文件": "手绢生风.jpeg", "歌词文件": "手绢生风.txt"},
            {"序号": 2, "标题": "毽子上墙头", "VID": "v2", "歌词": "踢起毽子 上墙头",
             "MP3文件": "毽子上墙头.mp3", "封面文件": "", "歌词文件": ""},
        ]
        with open(self.meta_path, "w", encoding="utf-8") as fh:
            json.dump({"歌曲": self.songs, "数量": 2}, fh, ensure_ascii=False)
        for name in ("手绢生风.mp3", "手绢生风.jpeg", "手绢生风.txt", "毽子上墙头.mp3"):
            sub = "songs" if name.endswith(".mp3") else "covers" if name.endswith(".jpeg") else "lyrics"
            with open(os.path.join(self.day_dir, sub, name), "wb") as fh:
                fh.write(b"x" * 2048)

    def test_lyric_chars_and_daily_lyrics_count(self):
        self.assertEqual(library_ops.lyric_chars("手绢生风 脚步生风\n一甩一绕"), 12)
        self.assertEqual(dt._lyric_chars([
            {"label": "【歌词】", "body": "忽略"},
            {"label": "【歌词（定稿，逐字演唱）】", "body": "八角手绢 红得鲜亮\n腕子一翻"},
        ]), 12)

    def test_delete_library_song_and_sync_creator(self):
        bdir = os.path.join(self.tmp, "data", "creator", "batches")
        os.makedirs(bdir, exist_ok=True)
        batch = {
            "id": "20261224_130000_abcd", "created_at": "2026-12-24 13:00:00",
            "tracks": [{"index": 1, "title": "手绢生风", "vid": "v1", "status": "exported",
                        "mp3_file": "手绢生风.mp3", "cover_file": "手绢生风.jpeg", "lyric_file": "手绢生风.txt"}],
        }
        bpath = os.path.join(bdir, batch["id"] + ".json")
        with open(bpath, "w", encoding="utf-8") as fh:
            json.dump(batch, fh, ensure_ascii=False)
        cout = os.path.join(self.tmp, "exports", "creator", batch["id"], "songs")
        os.makedirs(cout, exist_ok=True)
        with open(os.path.join(cout, "手绢生风.mp3"), "wb") as fh:
            fh.write(b"x" * 2048)

        orig = library_ops.exports_root
        library_ops.exports_root = lambda paths: self.exports
        try:
            res = library_ops.delete_library_song(self.paths, "2026-12-24", 1, "手绢生风")
            self.assertTrue(res["ok"])
            self.assertEqual(res["removed"], "手绢生风")
            self.assertEqual(res["files_removed"], 3)
            with open(self.meta_path, "r", encoding="utf-8") as fh:
                meta = json.load(fh)
            self.assertEqual(meta["数量"], 1)
            self.assertEqual(meta["歌曲"][0]["序号"], 1)
            self.assertEqual(meta["歌曲"][0]["标题"], "毽子上墙头")
            synced = library_ops.sync_creator_delete(self.paths, self.tmp, "手绢生风", "2026-12-24", "v1")
            self.assertEqual(len(synced), 1)
            with open(bpath, "r", encoding="utf-8") as fh:
                b2 = json.load(fh)
            self.assertEqual(b2["tracks"][0]["status"], "deleted")
            self.assertEqual(b2["tracks"][0]["mp3_file"], "")
        finally:
            library_ops.exports_root = orig

    def test_delete_creator_song_syncs_library(self):
        bdir = os.path.join(self.tmp, "data", "creator", "batches")
        os.makedirs(bdir, exist_ok=True)
        batch = {
            "id": "20261224_130001_abcd", "created_at": "2026-12-24 13:00:00",
            "tracks": [{"index": 1, "title": "毽子上墙头", "vid": "v2", "status": "exported",
                        "mp3_file": "毽子上墙头.mp3", "cover_file": "", "lyric_file": ""}],
        }
        bpath = os.path.join(bdir, batch["id"] + ".json")
        with open(bpath, "w", encoding="utf-8") as fh:
            json.dump(batch, fh, ensure_ascii=False)
        orig = library_ops.exports_root
        library_ops.exports_root = lambda paths: self.exports
        try:
            res = library_ops.delete_creator_exported_song(self.paths, self.tmp, batch["id"], 1)
            self.assertTrue(res["ok"])
            self.assertEqual(res["library_deleted"], ["毽子上墙头"])
        finally:
            library_ops.exports_root = orig

    def test_delete_creator_song_cross_date_does_not_delete_same_title(self):
        """创作批次跨日期命中时按实际命中日期删除，不误删其他日期同名作品。"""
        bdir = os.path.join(self.tmp, "data", "creator", "batches")
        os.makedirs(bdir, exist_ok=True)
        batch = {
            "id": "20261222_130001_abcd", "created_at": "2026-12-22 13:00:00",
            "tracks": [{"index": 1, "title": "手绢生风", "vid": "v1", "status": "exported",
                        "mp3_file": "手绢生风.mp3", "cover_file": "手绢生风.jpeg", "lyric_file": "手绢生风.txt"}],
        }
        bpath = os.path.join(bdir, batch["id"] + ".json")
        with open(bpath, "w", encoding="utf-8") as fh:
            json.dump(batch, fh, ensure_ascii=False)
        # 作品库中 2026-12-24 存在同名但不同 VID 的作品，2026-12-22 才有真正目标
        with open(self.meta_path, "w", encoding="utf-8") as fh:
            json.dump({"歌曲": [{"序号": 1, "标题": "手绢生风", "VID": "v-different",
                                 "MP3文件": "手绢生风.mp3", "封面文件": "", "歌词文件": ""}], "数量": 1},
                      fh, ensure_ascii=False)
        other_dir = os.path.join(self.exports, "2026-12-22")
        os.makedirs(os.path.join(other_dir, "songs"), exist_ok=True)
        other_meta = os.path.join(other_dir, "meta.json")
        with open(other_meta, "w", encoding="utf-8") as fh:
            json.dump({"歌曲": [{"序号": 1, "标题": "手绢生风", "VID": "v1",
                                 "MP3文件": "手绢生风.mp3", "封面文件": "", "歌词文件": ""}], "数量": 1},
                      fh, ensure_ascii=False)
        with open(os.path.join(other_dir, "songs", "手绢生风.mp3"), "wb") as fh:
            fh.write(b"x" * 2048)

        orig = library_ops.exports_root
        library_ops.exports_root = lambda paths: self.exports
        try:
            res = library_ops.delete_creator_exported_song(self.paths, self.tmp, batch["id"], 1)
            self.assertEqual(res["library_deleted"], ["手绢生风"])
            with open(other_meta, "r", encoding="utf-8") as fh:
                self.assertEqual(json.load(fh)["歌曲"], [])
            with open(self.meta_path, "r", encoding="utf-8") as fh:
                meta = json.load(fh)
            self.assertEqual(meta["数量"], 1)
            self.assertEqual(meta["歌曲"][0]["VID"], "v-different")
        finally:
            library_ops.exports_root = orig

    def test_quota_detection(self):
        browser = worker.MiaoXiangBrowser.__new__(worker.MiaoXiangBrowser)
        with self.assertRaises(worker.QuotaExceeded):
            browser._check_fatal_text("今日免费生成次数已达上限，请明日再试", strict=True)
        with self.assertRaises(worker.QuotaExceeded):
            browser._check_fatal_text("当前免费额度已用完")
        browser._check_fatal_text("欢迎开通会员享受更多权益", strict=True)  # 页面宣传语不误判


class TestAddLibrarySongs(unittest.TestCase):
    """新增作品库歌曲：全部在临时目录隔离，不触碰真实作品库。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="mw_lib_add_")
        self.paths = SimpleNamespace(root=self.tmp)
        self.exports = os.path.join(self.tmp, "exports")
        self.date = "2026-12-25"
        self.day_dir = os.path.join(self.exports, self.date)
        orig = library_ops.exports_root
        library_ops.exports_root = lambda paths: self.exports
        self.addCleanup(setattr, library_ops, "exports_root", orig)

    @staticmethod
    def _item(stem="测试曲", audio_ext=".mp3", cover=True, lyric=True, title="", duration=""):
        def enc(text):
            return base64.b64encode(text.encode("utf-8")).decode("ascii")
        return {
            "title": title,
            "duration": duration,
            "audio": {"name": stem + audio_ext, "data": enc("AUDIO-DATA")},
            "cover": {"name": stem + ".JPEG", "data": enc("COVER-DATA")} if cover else None,
            "lyric": {"name": stem + ".txt", "data": enc("歌词第一行\n歌词第二行")} if lyric else None,
        }

    def _call(self, date, items):
        return library_ops.add_library_songs(self.paths, date, items)

    def test_date_and_item_validation(self):
        for bad_date in ("", "2026/12/25", "2026-13-40", "../../etc"):
            with self.assertRaises(ValueError):
                self._call(bad_date, [self._item()])
        with self.assertRaises(ValueError):
            self._call(self.date, [])
        with self.assertRaises(ValueError):
            self._call(self.date, [self._item(f"曲{n}") for n in range(21)])
        with self.assertRaises(ValueError):
            self._call(self.date, [{"title": "无音频"}])
        with self.assertRaises(ValueError):
            self._call(self.date, [{**self._item(), "duration": "2分05秒"}])

    def test_extension_size_and_base64_validation(self):
        with self.assertRaises(ValueError):
            self._call(self.date, [self._item(audio_ext=".exe")])
        with self.assertRaises(ValueError):
            self._call(self.date, [{**self._item(),
                "cover": {"name": "c.gif", "data": "YQ=="}}])
        with self.assertRaises(ValueError):
            self._call(self.date, [{**self._item(),
                "lyric": {"name": "l.doc", "data": "YQ=="}}])
        with self.assertRaises(ValueError):
            self._call(self.date, [{**self._item(),
                "audio": {"name": "a.mp3", "data": "!!!非法base64!!!"}}])
        with self.assertRaises(ValueError):
            self._call(self.date, [{**self._item(),
                "audio": {"name": "a.mp3", "data": base64.b64encode(
                    b"x" * (library_ops.MAX_AUDIO_BYTES + 1)).decode("ascii")}}])
        with self.assertRaises(ValueError):
            self._call(self.date, [{**self._item(),
                "cover": {"name": "c.png", "data": base64.b64encode(
                    b"x" * (library_ops.MAX_COVER_BYTES + 1)).decode("ascii")}}])
        with self.assertRaises(ValueError):
            self._call(self.date, [{**self._item(),
                "lyric": {"name": "l.txt", "data": base64.b64encode(
                    b"x" * (library_ops.MAX_LYRIC_BYTES + 1)).decode("ascii")}}])
        # 全部失败不得留下任何日期目录或文件
        self.assertFalse(os.path.exists(self.day_dir))

    def test_filename_sanitization_and_no_overwrite(self):
        songs_dir = os.path.join(self.day_dir, "songs")
        os.makedirs(songs_dir, exist_ok=True)
        existing = os.path.join(songs_dir, "我的歌_2.mp3")
        with open(existing, "wb") as fh:
            fh.write(b"ORIGINAL")
        item = self._item(stem="../我的歌:测试_2")
        res = self._call(self.date, [item, item])
        self.assertEqual(res["added"], [{"seq": 1, "title": "我的歌_测试_2"},
                                        {"seq": 2, "title": "我的歌_测试_2"}])
        names = sorted(os.listdir(songs_dir))
        self.assertEqual(names, ["我的歌_2.mp3", "我的歌_测试_2.mp3", "我的歌_测试_2_2.mp3"])
        with open(existing, "rb") as fh:
            self.assertEqual(fh.read(), b"ORIGINAL")

    def test_lyric_encoding_backup_and_sequential_seq(self):
        meta_path = os.path.join(self.day_dir, "meta.json")
        os.makedirs(os.path.join(self.day_dir, "songs"), exist_ok=True)
        with open(os.path.join(self.day_dir, "songs", "旧歌.mp3"), "wb") as fh:
            fh.write(b"OLD")
        with open(meta_path, "w", encoding="utf-8") as fh:
            json.dump({"歌曲": [{"序号": 3, "标题": "旧歌", "MP3文件": "旧歌.mp3"}], "数量": 1},
                      fh, ensure_ascii=False)
        gbk_lyric = "月儿明 风儿静\n树叶儿遮窗棂".encode("gbk")
        utf8_item = self._item(stem="新歌甲", title="自定义歌名", duration="02:05")
        gbk_item = {**self._item(stem="新歌乙", cover=False),
                    "lyric": {"name": "新歌乙.lrc", "data": base64.b64encode(gbk_lyric).decode("ascii")}}
        res = self._call(self.date, [utf8_item, gbk_item])
        self.assertTrue(res["ok"])
        self.assertEqual(res["total"], 3)
        self.assertEqual([a["seq"] for a in res["added"]], [4, 5])
        with open(meta_path, "r", encoding="utf-8") as fh:
            meta = json.load(fh)
        self.assertEqual(meta["数量"], 3)
        self.assertEqual([s["序号"] for s in meta["歌曲"]], [3, 4, 5])
        self.assertEqual(meta["歌曲"][1]["标题"], "自定义歌名")
        self.assertEqual(meta["歌曲"][1]["时长"], "02:05")
        self.assertEqual(meta["歌曲"][1]["下载状态"], "OK")
        self.assertEqual(meta["歌曲"][1]["歌词"], "歌词第一行\n歌词第二行")
        self.assertEqual(meta["歌曲"][2]["歌词"], "月儿明 风儿静\n树叶儿遮窗棂")
        self.assertEqual(meta["歌曲"][2]["封面文件"], "")
        backups = os.listdir(os.path.join(self.day_dir, "_backups"))
        self.assertTrue(any("meta" in b for b in backups))
        with open(os.path.join(self.day_dir, "lyrics", "新歌乙.txt"), "r", encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "月儿明 风儿静\n树叶儿遮窗棂")

    def test_add_then_delete_roundtrip_is_clean(self):
        res = self._call(self.date, [self._item(stem="来去自如")])
        seq = res["added"][0]["seq"]
        self.assertEqual(seq, 1)
        meta_path = os.path.join(self.day_dir, "meta.json")
        self.assertTrue(os.path.isfile(meta_path))
        with open(meta_path, "r", encoding="utf-8") as fh:
            meta = json.load(fh)
        song = meta["歌曲"][0]
        self.assertNotIn("SID", song)
        self.assertNotIn("VID", song)
        self.assertNotIn("WorkID", song)
        self.assertNotIn("MP3", song)
        deleted = library_ops.delete_library_song(self.paths, self.date, seq, song["标题"])
        self.assertEqual(deleted["files_removed"], 3)
        with open(meta_path, "r", encoding="utf-8") as fh:
            meta = json.load(fh)
        self.assertEqual(meta["歌曲"], [])
        self.assertEqual(meta["数量"], 0)
        for sub in ("songs", "covers", "lyrics"):
            self.assertEqual(os.listdir(os.path.join(self.day_dir, sub)), [])


class TestCreatorToLibrarySync(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="mw_sync_lib_")
        self.paths = SimpleNamespace(root=self.tmp)
        self.batch_id = "20261225_120000_abc1"
        self.batch_dir = os.path.join(self.tmp, "data", "creator", "batches")
        os.makedirs(self.batch_dir, exist_ok=True)
        self.out = os.path.join(self.tmp, "exports", "creator", self.batch_id)
        for sub in ("songs", "covers", "lyrics"):
            os.makedirs(os.path.join(self.out, sub), exist_ok=True)
        self.tracks = []
        for i, title in enumerate(("测试甲", "测试乙"), 1):
            for sub, ext in (("songs", ".mp3"), ("covers", ".jpeg"), ("lyrics", ".txt")):
                with open(os.path.join(self.out, sub, f"{title}{ext}"), "w", encoding="utf-8") as fh:
                    fh.write("x" * 1024 if ext == ".mp3" else ("歌词正文" if ext == ".txt" else "x"))
            self.tracks.append({
                "index": i, "title": title, "status": "exported",
                "type": "中文 Vocal 广场舞强拍", "voice": "中文女声",
                "duration": "02:00", "duration_ms": 120000,
                "sid": f"sid-{i}", "vid": f"v{i}", "work_id": f"w{i}",
                "lyrics": "歌词正文", "mp3_file": f"{title}.mp3",
                "cover_file": f"{title}.jpeg", "lyric_file": f"{title}.txt",
            })
        self.batch = {"id": self.batch_id, "created_at": "2026-12-25 12:00:00",
                      "status": "done", "tracks": self.tracks}
        with open(os.path.join(self.batch_dir, f"{self.batch_id}.json"), "w", encoding="utf-8") as fh:
            json.dump(self.batch, fh, ensure_ascii=False)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_sync_by_today_and_idempotent_and_delete_roundtrip(self):
        res = library_ops.sync_creator_batch_to_library(self.paths, self.tmp, self.batch_id)
        self.assertEqual(res["added"], ["测试甲", "测试乙"])
        day = res["date"]
        self.assertEqual(day, __import__("datetime").datetime.now().strftime("%Y-%m-%d"))
        day_dir = os.path.join(self.tmp, "exports", day)
        with open(os.path.join(day_dir, "meta.json"), encoding="utf-8") as fh:
            meta = json.load(fh)
        self.assertEqual(meta["数量"], 2)
        self.assertEqual([s["序号"] for s in meta["歌曲"]], [1, 2])
        self.assertEqual([s["标题"] for s in meta["歌曲"]], ["测试甲", "测试乙"])
        self.assertTrue(all(s["下载状态"] == "OK" and s["歌词"] == "歌词正文" for s in meta["歌曲"]))
        for sub in ("songs", "covers", "lyrics"):
            self.assertEqual(len(os.listdir(os.path.join(day_dir, sub))), 2)
        # 幂等
        again = library_ops.sync_creator_batch_to_library(self.paths, self.tmp, self.batch_id, date=day)
        self.assertEqual(again["added"], [])
        self.assertEqual(again["skipped"], 2)
        self.assertEqual(again["total"], 2)
        # 创作端删除应同步移除作品库对应曲目
        deleted = library_ops.delete_creator_exported_song(self.paths, self.tmp, self.batch_id, 1)
        self.assertEqual(deleted["library_deleted"], ["测试甲"])
        with open(os.path.join(day_dir, "meta.json"), encoding="utf-8") as fh:
            meta2 = json.load(fh)
        self.assertEqual([s["标题"] for s in meta2["歌曲"]], ["测试乙"])
        self.assertEqual(meta2["数量"], 1)


if __name__ == "__main__":
    unittest.main()
