# -*- coding: utf-8 -*-
"""每日定稿三平台分类引擎与 API 回归测试（全部使用临时目录，不触碰真实数据）。"""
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
    ClassifyIn,
    DailySettingsIn,
    TrackEditIn,
    _load,
    classify_daily_tracks,
    get_daily_tracks,
    update_daily_settings,
    update_daily_track,
)
from music_workbench.core.daily_platforms import (  # noqa: E402
    PLATFORMS,
    QISHUI_DAILY_LIMIT,
    classify_all,
    classify_track,
    platform_summary,
)

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REAL_DAILY = os.path.join(PROJECT, "data", "daily_tracks.json")
ORIGINAL_FIELDS = ("id", "类型", "音色", "纯音乐", "提示词")


def make_track(gen: str, prompt: str = "", tid: str = "T01") -> dict:
    """构造单首定稿曲目，类型与提示词开头总纲为分类主信号。"""
    text = prompt or f"全自动创作 {gen}，歌名《测试{tid}》，风格锚定：{gen}；旋律编曲原创；歌词按下方定稿逐字演唱。"
    return {"id": tid, "类型": gen, "音色": "中文女声", "纯音乐": False, "提示词": text}


def make_fixture_40() -> dict:
    """构造与真实定稿同构的 40 首固定测试夹具（汽水 4 / 番茄 36 / 腾讯 0），不依赖真实数据。"""
    groups = [
        (1, 10, "中文 Vocal 广场舞强拍·四四拍手绢秧歌"),
        (11, 16, "中文 Vocal 怀旧质感·复古城市民谣流行"),
        (17, 24, "中文纯器乐 DJ 伴奏版·四四拍开场强拍"),
        (25, 30, "中文纯器乐轻音乐·四四拍钢琴木吉他小品"),
        (31, 35, "粤语 Vocal 儿歌·四四拍早茶童谣"),
        (36, 36, "中文方言（桂柳话）Vocal 市井舞曲·四四拍螺蛳粉夜市"),
        (37, 37, "中文方言（桂柳话）Vocal 轻快流行·四四拍收工兜风"),
        (38, 38, "中文方言（桂柳话）Vocal 城市民谣慢板·四四拍潮湿季"),
        (39, 39, "粤语 Vocal 市井轻快流行·四四拍茶餐厅下午茶"),
        (40, 40, "粤语 Vocal 温情流行慢板·四四拍归家亲情"),
    ]
    tracks = []
    for first, last, kind in groups:
        for idx in range(first, last + 1):
            title = "手绢生风" if idx == 1 else f"定稿曲{idx:02d}"
            prompt = (
                f"全自动创作 {kind}，歌名《{title}》，风格锚定：原创。\n"
                "【歌词】测试\n【歌词（定稿，逐字演唱，不增删不改写）】\n测试歌词\n"
            )
            tracks.append({
                "id": f"T{idx:02d}", "类型": kind, "音色": "中文女声·中音明亮",
                "纯音乐": False, "提示词": prompt,
            })
    return {"站点": "https://music.douyin.com/studio/create", "每日数量": 40,
            "随机戏腔": False, "音色增强": "测试总纲", "每日曲目": tracks}


class TestClassificationRules(unittest.TestCase):
    def test_platforms_metadata_is_complete(self):
        self.assertEqual(set(PLATFORMS), {"qishui", "fanqie", "tencent"})
        self.assertEqual([PLATFORMS[p]["label"] for p in ("qishui", "fanqie", "tencent")],
                         ["汽水音乐", "番茄音乐", "腾讯系"])
        self.assertEqual([PLATFORMS[p]["quota"] for p in ("qishui", "fanqie", "tencent")], [20, 40, 40])
        self.assertIn("通勤戴耳机", PLATFORMS["qishui"]["audience"])
        self.assertIn("前 8 秒进副歌", PLATFORMS["qishui"]["styles"])
        self.assertIn("遗憾爆发", PLATFORMS["qishui"]["emotions"])
        self.assertIn("跳广场舞", PLATFORMS["fanqie"]["audience"])
        self.assertIn("原创 DJ 伴奏版", PLATFORMS["fanqie"]["styles"])
        self.assertIn("桂柳话", PLATFORMS["fanqie"]["styles"])
        self.assertIn("长途司机", PLATFORMS["tencent"]["audience"])
        self.assertIn("三平台统筹", PLATFORMS["tencent"]["notes"])
        self.assertIn("QQ音乐", PLATFORMS["tencent"]["sub_channels"])
        self.assertIn("酷我酷狗", PLATFORMS["tencent"]["sub_channels"])
        self.assertIn("编曲层次", PLATFORMS["tencent"]["sub_channels"]["QQ音乐"])
        self.assertIn("副歌直白", PLATFORMS["tencent"]["sub_channels"]["酷我酷狗"])

    def test_qishui_strong_signals(self):
        cases = [
            "中文 Vocal 情绪流行",
            "中文 Vocal 前 8 秒进副歌抓耳旋律",
            "中文 Vocal 遗憾爆发情绪歌",
            "中文 Vocal 自我觉醒流行",
            "中文 Vocal 逆袭燃向流行",
            "中文 Vocal 两广口语情绪歌",
            "中文 Vocal 通勤戴耳机情绪流行",
            "中文 Vocal 下班开车抓耳旋律",
        ]
        for gen in cases:
            with self.subTest(gen=gen):
                res = classify_track(make_track(gen))
                self.assertEqual(res["platform"], "qishui")
                self.assertIn("汽水", res["reason"])

    def test_qishui_cantonese_and_guangxi_popular_with_exclusions(self):
        for gen in (
            "粤语 Vocal 轻快流行",
            "粤语 Vocal 温情流行慢板",
            "中文方言（桂柳话）Vocal 城市民谣慢板",
            "中文方言（桂柳话）Vocal 轻快流行",
        ):
            with self.subTest(gen=gen):
                self.assertEqual(classify_track(make_track(gen))["platform"], "qishui")
        for excluded in (
            "粤语 Vocal 儿歌·四四拍早茶童谣",
            "粤语 Vocal 广场舞强拍·四四拍",
            "粤语 Vocal 原创 DJ 伴奏版",
            "粤语 Vocal 轻音乐·钢琴小品",
            "中文方言（桂柳话）Vocal 市井舞曲",
        ):
            with self.subTest(excluded=excluded):
                self.assertNotEqual(classify_track(make_track(excluded))["platform"], "qishui")

    def test_fanqie_strong_signals(self):
        cases = [
            "中文 Vocal 广场舞强拍·四四拍手绢秧歌",
            "中文 Vocal 强节奏四四拍健身操",
            "中文 Vocal 怀旧质感·复古城市民谣流行",
            "中文纯器乐 DJ 伴奏版·四四拍开场强拍",
            "中文纯器乐轻音乐·四四拍钢琴木吉他小品",
            "粤语 Vocal 儿歌·四四拍早茶童谣",
            "中文方言（桂柳话）Vocal 方言歌",
            "中文 Vocal 广场音响外放舞曲",
        ]
        for gen in cases:
            with self.subTest(gen=gen):
                res = classify_track(make_track(gen))
                self.assertEqual(res["platform"], "fanqie")
                self.assertIn("番茄", res["reason"])

    def test_tencent_strong_signals(self):
        cases = [
            "中文 Vocal 都市情感流行",
            "中文 Vocal R&B 抒情",
            "中文 Vocal 国风雅韵",
            "中文 Vocal 品质抒情大歌",
            "中文 Vocal 编曲层次丰富",
            "中文 Vocal 制作质感精良",
            "中文 Vocal 网络情歌",
            "中文 Vocal 伤感流行",
            "中文 Vocal DJ 版",
            "中文 Vocal 长途司机跟唱",
            "中文 Vocal 爱跟唱副歌直白",
        ]
        for gen in cases:
            with self.subTest(gen=gen):
                res = classify_track(make_track(gen))
                self.assertEqual(res["platform"], "tencent")
                self.assertIn("腾讯", res["reason"])

    def test_dj_ban_version_vs_dj_remix_distinction(self):
        self.assertEqual(classify_track(make_track("中文纯器乐 原创 DJ 伴奏版·四四拍"))["platform"], "fanqie")
        self.assertEqual(classify_track(make_track("中文 Vocal 伤感 DJ 版"))["platform"], "tencent")

    def test_priority_qishui_over_tencent_over_fanqie(self):
        self.assertEqual(
            classify_track(make_track("情绪流行 都市情感 广场舞强拍"))["platform"], "qishui"
        )
        self.assertEqual(
            classify_track(make_track("都市情感 广场舞强拍"))["platform"], "tencent"
        )

    def test_default_fanqie_and_title_extraction(self):
        track = {
            "id": "T99", "类型": "轻快小调", "音色": "女声", "纯音乐": False,
            "提示词": "全自动创作，歌名《遗憾爆发的前奏》，风格锚定：平实小调。",
        }
        res = classify_track(track)
        self.assertEqual(res["platform"], "qishui")
        self.assertIn("遗憾爆发", res["reason"])
        plain = make_track("轻快小调", "全自动创作，歌名《平常心》，风格锚定：平实小调。")
        self.assertEqual(classify_track(plain)["platform"], "fanqie")

    def test_qishui_daily_cap_20_diverts_overflow(self):
        tracks = []
        for i in range(25):
            gen = "中文 Vocal 情绪流行"
            if i >= 20:
                gen += " 都市情感" if i % 2 == 0 else " 广场舞强拍"
            tracks.append(make_track(gen, tid=f"T{i + 1:02d}"))
        results = classify_all(tracks)
        self.assertEqual(len(results), 25)
        self.assertEqual(sum(r["platform"] == "qishui" for r in results), QISHUI_DAILY_LIMIT)
        # 前 20 首均为汽水且顺序保持；溢出曲目分流并在依据中注明上限
        self.assertTrue(all(r["platform"] == "qishui" for r in results[:20]))
        for i in range(20, 25):
            self.assertIn("汽水日更上限 20 首，已分流", results[i]["reason"])
            self.assertEqual(results[i]["platform"], "tencent" if i % 2 == 0 else "fanqie")
        summary = platform_summary(tracks)
        self.assertEqual(summary["counts"], {"qishui": 20, "tencent": 3, "fanqie": 2})

    def test_platform_summary_reports_quota_and_notes(self):
        tracks = [make_track("中文 Vocal 情绪流行", tid="T01"),
                  make_track("中文 Vocal 都市情感流行", tid="T02"),
                  make_track("中文 Vocal 广场舞强拍", tid="T03")]
        summary = platform_summary(tracks)
        self.assertEqual(summary["total"], 3)
        self.assertEqual(summary["counts"], {"qishui": 1, "fanqie": 1, "tencent": 1})
        by_id = {p["id"]: p for p in summary["platforms"]}
        self.assertEqual(by_id["qishui"]["quota"], 20)
        self.assertEqual(by_id["qishui"]["count"], 1)
        self.assertEqual(by_id["tencent"]["sub_channels"]["QQ音乐"], PLATFORMS["tencent"]["sub_channels"]["QQ音乐"])


class TestDailyPlatformsApi(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "daily_tracks.json"
        # 固定 40 首夹具（未分类），完全不依赖真实数据，避免真实定稿增删影响断言
        self.real = make_fixture_40()
        self._write(json.loads(json.dumps(self.real)))
        self.orig_daily_path = dt._daily_path
        dt._daily_path = lambda request: self.path
        self.req = SimpleNamespace()

    def tearDown(self):
        dt._daily_path = self.orig_daily_path
        self.tmp.cleanup()

    def _write(self, data: dict) -> None:
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")

    def _read(self) -> dict:
        with open(self.path, "r", encoding="utf-8") as fh:
            return json.load(fh)

    def test_get_adds_platform_fields_and_keeps_all_legacy_keys(self):
        before = self.path.read_text(encoding="utf-8")
        got = get_daily_tracks(self.req)
        for key in ("path", "每日数量", "随机戏腔", "站点", "音色增强", "tracks"):
            self.assertIn(key, got)
        self.assertEqual(got["每日数量"], 40)
        self.assertEqual(len(got["tracks"]), 40)
        self.assertEqual(got["平台选项"][0]["value"], "qishui")
        self.assertEqual([o["quota"] for o in got["平台选项"]], [20, 40, 40])
        self.assertEqual(got["平台汇总"]["counts"], {"qishui": 4, "fanqie": 36, "tencent": 0})
        for track in got["tracks"]:
            self.assertIn(track["平台"], PLATFORMS)
            self.assertTrue(track["平台依据"])
        # 读时临时计算，不静默写盘
        self.assertEqual(self.path.read_text(encoding="utf-8"), before)

    def test_manual_platform_override_and_invalid_value(self):
        before = self.path.read_text(encoding="utf-8")
        res = update_daily_track(
            self.req, "T01", TrackEditIn(标题="手绢生风改", 平台="tencent")
        )
        self.assertEqual(res["track"]["平台"], "tencent")
        self.assertEqual(res["track"]["平台依据"], "手动指定")
        self.assertEqual(res["track"]["标题"], "手绢生风改")
        raw = self._read()
        t01 = next(t for t in raw["每日曲目"] if t["id"] == "T01")
        self.assertEqual(t01["平台"], "tencent")
        self.assertEqual(t01["平台依据"], "手动指定")
        self.assertIn("手绢生风改", t01["提示词"])
        # 不传平台则保留已有分类字段
        res2 = update_daily_track(self.req, "T01", TrackEditIn(音色="中文女声微调"))
        self.assertEqual(res2["track"]["平台"], "tencent")
        self.assertEqual(res2["track"]["平台依据"], "手动指定")
        # 非法平台值 400 且不写盘
        snapshot = self.path.read_text(encoding="utf-8")
        with self.assertRaises(HTTPException) as ctx:
            update_daily_track(self.req, "T01", TrackEditIn(平台="unknown"))
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual(self.path.read_text(encoding="utf-8"), snapshot)
        self.assertNotEqual(before, snapshot)

    def test_classify_endpoint_backup_and_preserves_original_fields(self):
        before_bytes = self.path.read_bytes()
        backups_dir = self.path.parent / "_backups"
        res = classify_daily_tracks(self.req, ClassifyIn(force=False))
        self.assertEqual(res["updated"], 40)
        self.assertEqual(res["counts"], {"qishui": 4, "fanqie": 36, "tencent": 0})
        backups = sorted(backups_dir.glob("daily_tracks_*.json.bak"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_bytes(), before_bytes)
        after = self._read()
        self.assertEqual(len(after["每日曲目"]), 40)
        for orig, new in zip(self.real["每日曲目"], after["每日曲目"]):
            for field in ORIGINAL_FIELDS:
                self.assertEqual(new[field], orig[field], f"{orig['id']}.{field} 被改写")
            self.assertEqual(new["平台"], classify_track(orig)["platform"])
            self.assertTrue(new["平台依据"])
        for key in ("站点", "每日数量", "随机戏腔", "音色增强"):
            self.assertEqual(after[key], self.real[key])
        # 非 force 不再改写已有分类
        self.assertEqual(classify_daily_tracks(self.req, ClassifyIn(force=False))["updated"], 0)
        # force 全量重算，并尊重人工指定时仅覆盖分类字段
        after["每日曲目"][0]["平台"] = "tencent"
        after["每日曲目"][0]["平台依据"] = "手动指定"
        self._write(after)
        forced = classify_daily_tracks(self.req, ClassifyIn(force=True))
        self.assertEqual(forced["updated"], 40)
        final = self._read()
        self.assertEqual(final["每日曲目"][0]["平台"], "fanqie")
        self.assertEqual(final["每日曲目"][0]["提示词"], self.real["每日曲目"][0]["提示词"])
        self.assertGreaterEqual(len(list(backups_dir.glob("daily_tracks_*.json.bak"))), 1)

    def test_classify_respects_manual_override_when_not_forced(self):
        data = self._read()
        data["每日曲目"][0]["平台"] = "tencent"
        data["每日曲目"][0]["平台依据"] = "手动指定"
        self._write(data)
        res = classify_daily_tracks(self.req, ClassifyIn(force=False))
        self.assertEqual(res["updated"], 39)
        final = self._read()
        self.assertEqual(final["每日曲目"][0]["平台"], "tencent")
        self.assertEqual(final["每日曲目"][0]["平台依据"], "手动指定")
        self.assertEqual(res["counts"]["tencent"], 1)

    def test_new_tracks_are_auto_classified(self):
        res = update_daily_settings(self.req, DailySettingsIn(每日数量=42))
        self.assertEqual(res["曲目数"], 42)
        tracks = get_daily_tracks(self.req)["tracks"]
        for track in tracks[-2:]:
            self.assertIn(track["平台"], PLATFORMS)
            self.assertTrue(track["平台依据"])

    def test_scoped_count_add_remove_isolates_other_platforms(self):
        classify_daily_tracks(self.req, ClassifyIn(force=True))
        base = self._read()
        base_fanqie = [t["id"] for t in base["每日曲目"] if t["平台"] == "fanqie"]
        base_qishui = [t["id"] for t in base["每日曲目"] if t["平台"] == "qishui"]

        res = update_daily_settings(self.req, DailySettingsIn(每日数量=6, 平台="qishui"))
        self.assertEqual(res["平台数量"], 6)
        self.assertEqual(res["每日数量"], 42)
        got = self._read()
        self.assertEqual(len(got["每日曲目"]), 42)
        self.assertEqual(got["每日数量"], 42)
        qishui = [t for t in got["每日曲目"] if t["平台"] == "qishui"]
        fanqie = [t for t in got["每日曲目"] if t["平台"] == "fanqie"]
        self.assertEqual(len(qishui), 6)
        self.assertEqual([t["id"] for t in fanqie], base_fanqie)
        self.assertEqual([t["id"] for t in qishui[:len(base_qishui)]], base_qishui)
        self.assertEqual(len({t["id"] for t in got["每日曲目"]}), 42)
        self.assertTrue(os.path.isdir(os.path.join(self.tmp.name, "_backups")))

        res2 = update_daily_settings(self.req, DailySettingsIn(每日数量=2, 平台="qishui"))
        self.assertEqual(res2["平台数量"], 2)
        self.assertEqual(res2["每日数量"], 38)
        got2 = self._read()
        self.assertEqual([t["id"] for t in got2["每日曲目"] if t["平台"] == "fanqie"], base_fanqie)
        self.assertEqual([t["id"] for t in got2["每日曲目"] if t["平台"] == "qishui"], base_qishui[:2])

    def test_scoped_count_tencent_from_zero_and_back(self):
        classify_daily_tracks(self.req, ClassifyIn(force=True))
        base_ids = [t["id"] for t in self._read()["每日曲目"]]
        res = update_daily_settings(self.req, DailySettingsIn(每日数量=2, 平台="tencent"))
        self.assertEqual(res["平台数量"], 2)
        self.assertEqual(res["每日数量"], 42)
        tracks = self._read()["每日曲目"]
        added = [t for t in tracks if t["平台"] == "tencent"]
        self.assertEqual(len(added), 2)
        self.assertEqual(added[0]["平台依据"], "按平台手动新增")
        self.assertIn("都市情感", added[0]["类型"])
        self.assertEqual([t["id"] for t in tracks[:len(base_ids)]], base_ids)
        self.assertEqual(len({t["id"] for t in tracks}), 42)
        res2 = update_daily_settings(self.req, DailySettingsIn(每日数量=0, 平台="tencent"))
        self.assertEqual(res2["平台数量"], 0)
        self.assertEqual(res2["每日数量"], 40)
        self.assertEqual([t["id"] for t in self._read()["每日曲目"]], base_ids)

    def test_scoped_count_rejects_invalid_platform(self):
        classify_daily_tracks(self.req, ClassifyIn(force=True))
        before = self.path.read_text(encoding="utf-8")
        with self.assertRaises(HTTPException) as ctx:
            update_daily_settings(self.req, DailySettingsIn(每日数量=3, 平台="unknown"))
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual(self.path.read_text(encoding="utf-8"), before)

    def test_missing_file_and_bad_json_do_not_leak_absolute_path(self):
        missing = Path(self.tmp.name) / "missing.json"
        with self.assertRaises(HTTPException) as ctx:
            _load(missing)
        self.assertEqual(ctx.exception.status_code, 404)
        self.assertNotIn("D:", str(ctx.exception.detail))
        self.assertNotIn(self.tmp.name, str(ctx.exception.detail))
        bad = Path(self.tmp.name) / "bad.json"
        bad.write_text("{not-json", encoding="utf-8")
        with self.assertRaises(HTTPException) as ctx:
            _load(bad)
        self.assertEqual(ctx.exception.status_code, 500)
        self.assertNotIn("D:", str(ctx.exception.detail))
        self.assertNotIn(self.tmp.name, str(ctx.exception.detail))


if __name__ == "__main__":
    unittest.main(verbosity=2)
