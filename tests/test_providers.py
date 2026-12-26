# -*- coding: utf-8 -*-
"""三外部平台 Provider 归一化与隔离测试（全部使用临时 home，不触碰真实登录态）。"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(PROJECT, "src"))
sys.path.insert(0, os.path.join(PROJECT, "tests"))

from music_workbench.api.app import create_app  # noqa: E402
from music_workbench.api.routes.modules import invalidate_status_cache  # noqa: E402
from music_workbench.config import AppPaths  # noqa: E402
from music_workbench.core.process import ProcessResult  # noqa: E402
from music_workbench.modules.collector import adapter as collector  # noqa: E402
from music_workbench.modules.collector.providers import (  # noqa: E402
    MIGU_STATUS_MAP,
    ProfileConflict,
    get_provider,
    map_status,
    profile_locks,
    sanitize_output,
)
from smoke_api import call  # noqa: E402


def _write_json(path: str, payload: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False)


class TestProviders(unittest.TestCase):
    def test_migu_status_mapping(self):
        self.assertEqual(MIGU_STATUS_MAP["发布成功"], "已上架")
        self.assertEqual(MIGU_STATUS_MAP["发布中"], "审核中")
        self.assertEqual(MIGU_STATUS_MAP["发布失败"], "未通过")
        self.assertEqual(MIGU_STATUS_MAP["隐藏作品"], "已下架")
        self.assertEqual(map_status("未知态"), "未知态")

    def test_migu_normalize_from_raw_snapshots(self):
        with tempfile.TemporaryDirectory(prefix="mw_migu_") as tmp:
            paths = AppPaths(tmp)
            provider = get_provider("migu")
            raw_dir = os.path.join(paths.collector_data(), "platforms", "migu", "data", "raw")
            _write_json(os.path.join(raw_dir, "2026-12-23.json"), {
                "date": "2026-12-23", "fetchedAt": "2026-12-23T10:00:00",
                "audio": [{"audioId": "1", "audioName": "歌A", "worksStatus": "1",
                           "audioStatistics": {"playNum": 100, "thumbNum": 5}}],
                "video": [],
            })
            _write_json(os.path.join(raw_dir, "2026-12-24.json"), {
                "date": "2026-12-24", "fetchedAt": "2026-12-24T10:00:00",
                "audio": [
                    {"audioId": "1", "audioName": "歌A", "worksStatus": "1",
                     "audioStatistics": {"playNum": 150, "thumbNum": 8, "keepNum": 2, "commentNum": 1, "shareNum": 3}},
                    {"audioId": "2", "audioName": "歌B", "worksStatus": "0",
                     "audioStatistics": {"playNum": 20, "thumbNum": 1}},
                    {"audioId": "3", "audioName": "歌C", "worksStatus": "2",
                     "audioStatistics": {"playNum": 0}},
                    {"audioId": "4", "audioName": "歌D", "worksStatus": "4",
                     "audioStatistics": {"playNum": 0}},
                ],
                "video": [],
            })
            summary = provider.normalize(paths)
            self.assertEqual(len(summary["rows"]), 2)
            self.assertEqual(summary["rows"][-1]["总播放量"], 170)
            self.assertEqual(summary["status_counts"], {"已上架": 1, "审核中": 1, "未通过": 1, "已下架": 1})
            rep = provider.report(paths)
            self.assertIn("统计日期", rep["columns"])
            self.assertEqual(rep["rows"][-1]["统计日期"], "2026-12-24")
            pb = provider.playback(paths)
            self.assertTrue(pb["available"])
            self.assertEqual([c["label"] for c in pb["cards"]], ["总播放量", "总点赞量", "总收藏量", "总分享量"])
            ws = provider.works_status(paths)
            self.assertTrue(ws["available"])
            self.assertEqual(ws["all"], 4)
            self.assertEqual({s["label"]: s["count"] for s in ws["statuses"]},
                             {"已上架": 1, "未通过": 1, "已下架": 1, "审核中": 1})

    def test_migu_normalize_from_history_csv(self):
        with tempfile.TemporaryDirectory(prefix="mw_miguhist_") as tmp:
            paths = AppPaths(tmp)
            out_dir = os.path.join(paths.collector_data(), "platforms", "migu", "data")
            os.makedirs(out_dir, exist_ok=True)
            with open(os.path.join(out_dir, "历史记录.csv"), "w", encoding="utf-8-sig", newline="") as fh:
                fh.write("日期,类型,作品ID,歌曲名称,状态,播放量,点赞量,收藏量,评论量,分享量\n")
                fh.write("2026-12-24,音频,1,歌A,发布成功,88,3,1,0,0\n")
            summary = get_provider("migu").normalize(paths)
            self.assertEqual(summary["rows"][-1]["总播放量"], 88)
            self.assertEqual(summary["status_counts"]["已上架"], 1)

    def test_tencent_normalize_from_raw_runs(self):
        with tempfile.TemporaryDirectory(prefix="mw_tme_") as tmp:
            paths = AppPaths(tmp)
            raw_dir = os.path.join(paths.collector_data(), "platforms", "tencent", "raw")
            _write_json(os.path.join(raw_dir, "run_20261224_100000.json"), {
                "collected_at": "2026-12-24T10:00:00", "data_date": "2026-12-24",
                "overview": {"cumulativePlayCnt": {"total": 9000}, "yesterdayPlayCnt": {"total": 120}},
                "trend_sums": {
                    "1": {"total": 120}, "7": {"total": 800},
                    "30": {"total": 3100}, "90": {"total": 8900},
                },
                "trend": [{"date": "2026-12-23", "total": 110, "qyin": 60},
                          {"date": "2026-12-24", "total": 120, "qyin": 70}],
                "data": {"1": {"platforms": {"all": [{"播放量": 120}]}}},
            })
            provider = get_provider("tencent")
            summary = provider.normalize(paths)
            self.assertEqual(len(summary["rows"]), 1)
            row = summary["rows"][0]
            self.assertEqual(row["近1天"], 120)
            self.assertEqual(row["近7天"], 800)
            self.assertEqual(row["近30天"], 3100)
            self.assertEqual(row["近90天"], 8900)
            self.assertEqual(row["累计播放"], 9000)
            self.assertEqual(row["昨日播放"], 120)
            pb = provider.playback(paths)
            self.assertTrue(pb["available"])
            self.assertEqual([c["label"] for c in pb["cards"]], ["近1天", "近7天", "近30天", "近90天"])
            self.assertEqual(pb["cumulative"], 9000)
            self.assertEqual(len(provider.trend(paths)["points"]), 2)
            ws = provider.works_status(paths)
            self.assertFalse(ws["available"])
            self.assertEqual(ws["reason"], "腾讯采集暂不提供作品状态")
            self.assertEqual(ws["statuses"], [])

    def test_tencent_missing_token_fails_fast(self):
        with tempfile.TemporaryDirectory(prefix="mw_tmeauth_") as tmp:
            paths = AppPaths(tmp)
            provider = get_provider("tencent")
            status = asyncio.run(provider.status(paths))
            self.assertFalse(status["logged_in"])
            self.assertEqual(status["name"], "")
            result = asyncio.run(provider.fetch(paths))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("重新登录", result.stderr)
            self.assertNotIn("import-browser", result.stderr)

    def test_migu_missing_profile_fails_fast(self):
        with tempfile.TemporaryDirectory(prefix="mw_miguauth_") as tmp:
            paths = AppPaths(tmp)
            provider = get_provider("migu")
            result = asyncio.run(provider.fetch(paths))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("咪咕登录态", result.stderr)

    def test_sanitize_output_removes_signed_links(self):
        raw = ('playUrl=https://x.cn/a.mp3?sign=abc token=eyJhbGciOiJIUzI1NiJ9.eyJhIjoxfQ.xyz '
               'msToken=abc123 sessionid=zzz sid_tt=yyy x-web-signature=sig99 cookie=sessionid=zzz')
        cleaned = sanitize_output(raw)
        for leak in ("sign=abc", "eyJhbGci", "abc123", "sessionid=zzz", "sid_tt=yyy", "sig99"):
            self.assertNotIn(leak, cleaned)
        self.assertIn("[REDACTED]", cleaned)

    def test_profile_lock_conflict(self):
        with tempfile.TemporaryDirectory(prefix="mw_lock_") as tmp:
            profile_locks.acquire(tmp, "owner-a")
            try:
                self.assertTrue(profile_locks.is_locked(tmp))
                with self.assertRaises(ProfileConflict):
                    profile_locks.acquire(tmp, "owner-b")
            finally:
                profile_locks.release(tmp, "owner-a")
            self.assertFalse(profile_locks.is_locked(tmp))

    def test_fetch_all_isolates_platform_errors(self):
        with tempfile.TemporaryDirectory(prefix="mw_all_") as tmp:
            paths = AppPaths(tmp)
            ok_result = ProcessResult(returncode=0, stdout="ok", stderr="")
            bad_result = ProcessResult(returncode=1, stdout="", stderr="boom")
            outcomes = {"fanqie": ok_result, "migu": bad_result,
                        "tencent": ok_result, "qishui": ok_result}
            calls = []

            async def fake_fetch(self, paths, on_output=None, handle_holder=None, timeout=None):
                calls.append(self.platform_id)
                return outcomes[self.platform_id]

            with patch("music_workbench.modules.collector.providers.fanqie.FanqieProvider.fetch", fake_fetch), \
                 patch("music_workbench.modules.collector.providers.migu.MiguProvider.fetch", fake_fetch), \
                 patch("music_workbench.modules.collector.providers.tencent.TencentProvider.fetch", fake_fetch), \
                 patch("music_workbench.modules.collector.providers.qishui.QishuiProvider.fetch", fake_fetch):
                result = asyncio.run(collector.fetch(paths, "all"))
            self.assertEqual(calls, ["fanqie", "migu", "tencent", "qishui"])
            self.assertEqual(result.returncode, 0)
            self.assertIn("boom", result.stderr)
            self.assertIn("=== 逐平台结果 ===", result.stdout)
            self.assertEqual([p["platform"] for p in result.platform_results], calls)
            self.assertFalse(result.platform_results[1]["ok"])

    def test_api_report_keeps_top_level_rows_and_columns(self):
        app = create_app()
        status, data = asyncio.run(call(app, "GET", "/api/collector/report"))
        self.assertEqual(status, 200)
        self.assertIn("rows", data)
        self.assertIn("columns", data)
        self.assertEqual(data["platform"], "fanqie")
        self.assertIn("groups", data)
        self.assertIn("field_meta", data)
        self.assertIn("notices", data)
        self.assertEqual(len(data["field_meta"]), len(data["columns"]))
        self.assertEqual(data["groups"][0]["columns"][0], "平台")
        self.assertEqual(len(data["groups"][0]["field_meta"]), len(data["groups"][0]["columns"]))
        invalidate_status_cache()

    def test_api_report_all_is_grouped_without_union_columns(self):
        app = create_app()
        status, data = asyncio.run(call(app, "GET", "/api/collector/report?platform=all"))
        self.assertEqual(status, 200)
        self.assertEqual(data["platform"], "all")
        self.assertEqual(data["schema_version"], 2)
        self.assertEqual(data["columns"], [])
        self.assertEqual([g["platform"] for g in data["groups"]],
                         ["fanqie", "migu", "tencent", "qishui"])
        for group in data["groups"]:
            self.assertEqual(group["columns"][0], "平台")
            self.assertEqual(len(group["field_meta"]), len(group["columns"]))
            for row in group["rows"]:
                self.assertEqual(row["平台"], group["label"])
        self.assertEqual(len(data["rows"]), sum(len(g["rows"]) for g in data["groups"]))
        self.assertTrue(data["notices"])
        invalidate_status_cache()

    def test_provider_field_meta_covers_figure3_ten_fields(self):
        from music_workbench.modules.collector.providers import build_field_meta
        migu = {m["column"] for m in build_field_meta("migu")}
        tencent = {m["column"] for m in build_field_meta("tencent")}
        self.assertTrue({"作品数量", "总点赞量", "总收藏量", "总评论量", "总分享量", "总播放量"} <= migu)
        self.assertTrue({"累计播放", "昨日播放", "近1天作品播放", "近7天作品播放"} <= tencent)
        qishui = {m["column"]: m for m in build_field_meta("qishui", ["平台", "抖音投稿量", "douyinPopularity"])}
        self.assertEqual(qishui["抖音投稿量"]["group"], "抖音联动")
        self.assertEqual(qishui["douyinPopularity"]["group"], "抖音联动")

    def test_api_dashboard_tencent_works_status_unavailable(self):
        app = create_app()
        status, data = asyncio.run(call(app, "GET", "/api/dashboard/works-status?platform=tencent"))
        self.assertEqual(status, 200)
        self.assertFalse(data["available"])
        self.assertEqual(data["reason"], "腾讯采集暂不提供作品状态")
        self.assertEqual(data["statuses"], [])
        status, data = asyncio.run(call(app, "GET", "/api/dashboard/playback?platform=tencent"))
        self.assertEqual(status, 200)
        self.assertIn("cards", data)

    def test_api_collector_platforms_exposes_four_capabilities(self):
        app = create_app()
        status, data = asyncio.run(call(app, "GET", "/api/collector/platforms"))
        self.assertEqual(status, 200)
        self.assertIn("platforms", data)  # 兼容既有断言
        info = {p["id"]: p for p in data["platform_info"]}
        self.assertEqual(set(info), {"fanqie", "qishui", "migu", "tencent"})
        self.assertTrue(info["qishui"]["capabilities"]["supports_fetch"])
        self.assertTrue(info["migu"]["capabilities"]["supports_fetch"])
        self.assertTrue(info["tencent"]["capabilities"]["supports_fetch"])
        self.assertTrue(info["tencent"]["capabilities"]["supports_works_status"] is False)
        invalidate_status_cache()


if __name__ == "__main__":
    unittest.main(verbosity=2)
