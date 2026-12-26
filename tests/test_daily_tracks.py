# -*- coding: utf-8 -*-
"""每日定稿歌曲：提示词解析与歌名替换口径单测（不改动真实数据文件）。"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "src"))

from fastapi import HTTPException

from music_workbench.api.routes import daily_tracks as dt  # noqa: E402
from music_workbench.api.routes.daily_tracks import (  # noqa: E402
    TITLE_RE,
    DailyDeleteIn,
    DailySettingsIn,
    _parse_prompt,
    _replace_title,
    delete_daily_tracks,
    get_daily_tracks,
    update_daily_settings,
)


def make_sample_data(count: int = 5) -> dict:
    """构造与真实 daily_tracks.json 同口径的临时定稿数据（不触碰真实文件）。"""
    tracks = []
    for i in range(1, count + 1):
        tid = f"T{i:02d}"
        tracks.append({
            "id": tid,
            "类型": "广场舞强拍",
            "音色": "中文女声",
            "纯音乐": False,
            "提示词": f"全自动创作，歌名《样本{tid}》。\n【歌词】甲\n【歌词（定稿）】\n歌词{tid}\n",
        })
    return {"每日数量": count, "随机戏腔": False, "站点": "", "音色增强": "", "每日曲目": tracks}


class TestDailyTracks(unittest.TestCase):
    def test_parse_prompt_keeps_all_sections_and_whitespace(self):
        prompt = (
            "全自动创作中文普通话 Vocal，歌名《扇子一抖》，风格锚定：社区广场扇子舞。\n"
            "【歌词】扇骨、绸边\n"
            "【节拍律动】126-130 BPM，四四拍\n"
            "【歌词（定稿，逐字演唱，不增删不改写）】\n〔主歌1〕\n扇骨捏稳 腕子一翻\n"
            "【曲风制作与时长】成品时长 2:00-5:00。"
        )
        header, sections = _parse_prompt(prompt)
        self.assertIn("歌名《扇子一抖》", header)
        self.assertEqual([s["label"] for s in sections], [
            "【歌词】", "【节拍律动】", "【歌词（定稿，逐字演唱，不增删不改写）】", "【曲风制作与时长】",
        ])
        self.assertEqual(header + "".join(s["label"] + s["body"] for s in sections), prompt)

    def test_replace_title_preserves_sections(self):
        prompt = "全自动创作，歌名《扇子一抖》。\n【节拍律动】126-130 BPM\n【歌词（定稿）】\n扇骨捏稳\n"
        updated = _replace_title(prompt, "红绸转个圈")
        self.assertIn("歌名《红绸转个圈》", updated)
        self.assertNotIn("《扇子一抖》", updated)
        self.assertIn("【节拍律动】126-130 BPM", updated)
        self.assertIn("扇骨捏稳", updated)
        self.assertEqual(TITLE_RE.search(updated).group(1), "红绸转个圈")

    def test_replace_title_appends_when_missing(self):
        updated = _replace_title("【节拍律动】120 BPM", "新歌")
        self.assertTrue(updated.startswith("歌名《新歌》"))
        self.assertIn("【节拍律动】120 BPM", updated)

    def test_settings_adjust_count_and_custom_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "daily_tracks.json")
            data = {
                "站点": "https://music.douyin.com/studio/create",
                "每日数量": 2,
                "随机戏腔": False,
                "音色增强": "原本总纲",
                "每日曲目": [
                    {"id": "T01", "类型": "广场舞", "音色": "女声", "纯音乐": False,
                     "提示词": "全自动创作，歌名《第一首》。\n【歌词】甲\n【歌词（定稿）】\n甲\n"},
                    {"id": "T02", "类型": "轻音乐", "音色": "器乐", "纯音乐": True,
                     "提示词": "全自动创作，歌名《第二首》。\n【歌词】乙\n【歌词（定稿）】\n乙\n"},
                ],
            }
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False)
            orig = dt._daily_path
            dt._daily_path = lambda request: __import__("pathlib").Path(path)
            try:
                req = SimpleNamespace()
                res = update_daily_settings(req, DailySettingsIn(
                    每日数量=4, 随机戏腔=True, 站点="https://example.com/create", 音色增强="新总纲"
                ))
                self.assertEqual(res["每日数量"], 4)
                got = get_daily_tracks(req)
                self.assertEqual(len(got["tracks"]), 4)
                self.assertEqual([t["id"] for t in got["tracks"]], ["T01", "T02", "T03", "T04"])
                self.assertEqual(got["tracks"][0]["标题"], "第一首")
                self.assertEqual(got["tracks"][2]["标题"], "新定稿 T03")
                self.assertTrue(got["随机戏腔"])
                self.assertEqual(got["站点"], "https://example.com/create")
                self.assertEqual(got["音色增强"], "新总纲")
                self.assertTrue(os.path.isdir(os.path.join(tmp, "_backups")))

                update_daily_settings(req, DailySettingsIn(每日数量=2))
                got2 = get_daily_tracks(req)
                self.assertEqual([t["id"] for t in got2["tracks"]], ["T01", "T02"])
                self.assertEqual(got2["每日数量"], 2)
                with open(path, "r", encoding="utf-8") as fh:
                    raw = json.load(fh)
                self.assertEqual(raw["每日数量"], len(raw["每日曲目"]))
            finally:
                dt._daily_path = orig

    def test_delete_batch_keeps_ids_and_creates_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "daily_tracks.json")
            data = make_sample_data(5)
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False, indent=2)
            orig_content = Path(path).read_text(encoding="utf-8")
            orig = dt._daily_path
            dt._daily_path = lambda request: Path(path)
            try:
                req = SimpleNamespace()
                res = delete_daily_tracks(req, DailyDeleteIn(ids=["T02", "T04"]))
                self.assertEqual(res["deleted"], 2)
                self.assertEqual(res["remaining"], 3)
                self.assertEqual(res["每日数量"], 3)
                got = get_daily_tracks(req)
                self.assertEqual(got["每日数量"], 3)
                self.assertEqual([t["id"] for t in got["tracks"]], ["T01", "T03", "T05"])
                self.assertEqual([t["标题"] for t in got["tracks"]], ["样本T01", "样本T03", "样本T05"])
                self.assertIn("歌词T05", got["tracks"][2]["提示词"])
                backups = sorted((Path(tmp) / "_backups").glob("daily_tracks_*.json.bak"))
                self.assertEqual(len(backups), 1)
                self.assertEqual(backups[0].read_text(encoding="utf-8"), orig_content)
                with open(path, "r", encoding="utf-8") as fh:
                    raw = json.load(fh)
                self.assertEqual(raw["每日数量"], len(raw["每日曲目"]))
            finally:
                dt._daily_path = orig

    def test_delete_rejects_empty_and_unknown_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "daily_tracks.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(make_sample_data(3), fh, ensure_ascii=False, indent=2)
            before = Path(path).read_text(encoding="utf-8")
            orig = dt._daily_path
            dt._daily_path = lambda request: Path(path)
            try:
                req = SimpleNamespace()
                with self.assertRaises(HTTPException) as ctx:
                    delete_daily_tracks(req, DailyDeleteIn(ids=[]))
                self.assertEqual(ctx.exception.status_code, 400)
                with self.assertRaises(HTTPException) as ctx:
                    delete_daily_tracks(req, DailyDeleteIn(ids=["T01", "T99"]))
                self.assertEqual(ctx.exception.status_code, 404)
                self.assertIn("T99", str(ctx.exception.detail))
                self.assertEqual(Path(path).read_text(encoding="utf-8"), before)
                self.assertFalse((Path(tmp) / "_backups").exists())
            finally:
                dt._daily_path = orig

    def test_add_after_delete_reuses_free_id_without_collision(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "daily_tracks.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(make_sample_data(3), fh, ensure_ascii=False, indent=2)
            orig = dt._daily_path
            dt._daily_path = lambda request: Path(path)
            try:
                req = SimpleNamespace()
                delete_daily_tracks(req, DailyDeleteIn(ids=["T02"]))
                res = update_daily_settings(req, DailySettingsIn(每日数量=4))
                self.assertEqual(res["曲目数"], 4)
                got = get_daily_tracks(req)
                ids = [t["id"] for t in got["tracks"]]
                self.assertEqual(len(ids), len(set(ids)))
                self.assertEqual(ids, ["T01", "T03", "T02", "T04"])
                self.assertEqual(got["每日数量"], 4)
                self.assertEqual(got["tracks"][2]["标题"], "新定稿 T02")
                self.assertEqual(got["tracks"][3]["标题"], "新定稿 T04")
            finally:
                dt._daily_path = orig

    def test_delete_all_then_add_starts_from_t01(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "daily_tracks.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(make_sample_data(2), fh, ensure_ascii=False, indent=2)
            orig = dt._daily_path
            dt._daily_path = lambda request: Path(path)
            try:
                req = SimpleNamespace()
                res = delete_daily_tracks(req, DailyDeleteIn(ids=["T01", "T02"]))
                self.assertEqual(res["remaining"], 0)
                self.assertEqual(get_daily_tracks(req)["每日数量"], 0)
                update_daily_settings(req, DailySettingsIn(每日数量=2))
                self.assertEqual([t["id"] for t in get_daily_tracks(req)["tracks"]], ["T01", "T02"])
            finally:
                dt._daily_path = orig


if __name__ == "__main__":
    unittest.main(verbosity=2)
