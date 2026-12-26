# -*- coding: utf-8 -*-
"""汽水 Provider 契约测试：全部使用临时业务根 + mock HTTP，绝不触碰真实登录态与报表。"""
from __future__ import annotations

import asyncio
import csv
import json
import os
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(PROJECT, "src"))

from music_workbench.api.routes.modules import collector_report  # noqa: E402
from music_workbench.config import AppPaths  # noqa: E402
from music_workbench.core.process import ProcessResult  # noqa: E402
from music_workbench.modules.collector.providers import (  # noqa: E402
    QishuiProvider,
    profile_locks,
    sanitize_output,
    sanitize_result,
)
from music_workbench.modules.collector.providers.base import read_json  # noqa: E402
from music_workbench.modules.collector.py import qishui_stats  # noqa: E402


USER_INFO = {
    "baseResp": {"errorCode": 0},
    "data": {"UserID": "USER_ID_PLACEHOLDER", "ShortID": "SHORT_ID_PLACEHOLDER", "NickName": "示例昵称"},
}
HOME_PREVIEW = {
    "baseResp": {"errorCode": 0},
    "data": {
        "lunavv": "0", "lunaPopularity": "0", "cv7Days": "0",
        "cvvv7Days": "0", "douyinPopularity": "0",
    },
}
SETTLEMENT = {
    "baseResp": {"errorCode": 0},
    "cumulativeIncome": "12.5",
    "withdrawableBalance": "0",
}


def _mock_request_json(url: str, headers=None, timeout=10.0):
    if "/studio_api/user/info" in url:
        return USER_INFO
    if "/api/statistics/disclosure/home-preview" in url:
        return HOME_PREVIEW
    if "/console/api/v1/song/list/v2" in url:
        return {"baseResp": {"errorCode": 10000, "errorMsg": "请求失败，请稍后重试"}}
    if "/console/api/v1/settlement/overview/v2" in url:
        return SETTLEMENT
    raise AssertionError(f"未预期的请求：{url}")


def _write_state(paths: AppPaths, cookie: str = "sessionid=abc123; sid_tt=xyz789; msToken=secret") -> None:
    auth = os.path.join(paths.data(), "auth", "qishui")
    os.makedirs(auth, exist_ok=True)
    state = {"cookies": [{"domain": ".douyin.com", "name": p.split("=", 1)[0],
                          "value": p.split("=", 1)[1]} for p in cookie.split("; ")]}
    with open(os.path.join(auth, "state.json"), "w", encoding="utf-8") as fh:
        json.dump(state, fh, ensure_ascii=False)


class TestQishuiProvider(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="mw_qishui_")
        self.paths = AppPaths(self.tmp.name)
        self.provider = QishuiProvider()
        _write_state(self.paths)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_status_uses_real_user_info_and_hides_ids(self):
        with patch.object(qishui_stats, "request_json", side_effect=_mock_request_json):
            st = asyncio.run(self.provider.status(self.paths))
        self.assertTrue(st["logged_in"])
        self.assertEqual(st["name"], "示例昵称")
        self.assertEqual(st["reason"], "")
        self.assertTrue(st["capabilities"]["supports_fetch"])
        payload = json.dumps(st, ensure_ascii=False)
        for secret in ("USER_ID_PLACEHOLDER", "SHORT_ID_PLACEHOLDER", "sessionid", "sid_tt", "msToken"):
            self.assertNotIn(secret, payload)

        def expired_info(url, headers=None, timeout=10.0):
            if "/studio_api/user/info" in url:
                return {"baseResp": {"errorCode": 2179, "errorMsg": "登录已失效"}, "data": None}
            return _mock_request_json(url, headers, timeout)

        with patch.object(qishui_stats, "request_json", side_effect=expired_info):
            st = asyncio.run(self.provider.status(self.paths))
        self.assertFalse(st["logged_in"])
        self.assertEqual(st["name"], "")
        self.assertIn("【设置】→「登录妙响」", st["reason"])

    def test_partial_metrics_success_keeps_works_count_empty_not_zero(self):
        # 写入 cookie.txt 让 msToken 可见，但仍因接口 10000 失败，不得填 0
        with open(os.path.join(self.paths.data(), "auth", "qishui", "cookie.txt"),
                  "w", encoding="utf-8") as fh:
            fh.write("msToken=secret-token-value; sessionid=abc123")
        with patch.object(qishui_stats, "request_json", side_effect=_mock_request_json):
            res = asyncio.run(self.provider.fetch(self.paths))
        self.assertEqual(res.returncode, 0)
        self.assertIn("10000", res.stderr)
        self.assertIn("未填 0", res.stderr)

        report_path = self.provider.report_path(self.paths)
        with open(report_path, "r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            self.assertEqual(reader.fieldnames, qishui_stats.QISHUI_COLUMNS)
            rows = list(reader)
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["作品数量"], "")
        self.assertEqual(row["近7天汽水播放量"], "0")
        self.assertEqual(row["汽水热度指数"], "0")
        self.assertEqual(row["douyinPopularity"], "0")

        latest = read_json(self.provider.latest_path(self.paths), {})
        self.assertTrue(latest["reason"])
        self.assertEqual(latest["settlement"]["cumulativeIncome"], "12.5")
        all_text = json.dumps(latest, ensure_ascii=False) + res.stdout + res.stderr
        for secret in ("secret-token-value", "sessionid", "sid_tt", "USER_ID_PLACEHOLDER", "SHORT_ID_PLACEHOLDER"):
            self.assertNotIn(secret, all_text)

    def test_grouped_report_surfaces_reason_and_field_meta(self):
        with patch.object(qishui_stats, "request_json", side_effect=_mock_request_json):
            asyncio.run(self.provider.fetch(self.paths))
        request = types.SimpleNamespace(
            app=types.SimpleNamespace(state=types.SimpleNamespace(paths=self.paths))
        )
        data = collector_report(request, "all")
        self.assertEqual(data["schema_version"], 2)
        self.assertEqual(data["columns"], [])
        self.assertEqual([g["platform"] for g in data["groups"]],
                         ["fanqie", "migu", "tencent", "qishui"])
        qishui_group = data["groups"][3]
        self.assertEqual(qishui_group["columns"][0], "平台")
        self.assertEqual(len(qishui_group["field_meta"]), len(qishui_group["columns"]))
        meta = {m["column"]: m for m in qishui_group["field_meta"]}
        self.assertEqual(meta["抖音投稿量"]["group"], "抖音联动")
        self.assertEqual(meta["抖音视频播放量"]["group"], "抖音联动")
        self.assertEqual(meta["douyinPopularity"]["group"], "抖音联动")
        self.assertEqual(len(qishui_group["rows"]), 1)
        row = qishui_group["rows"][0]
        self.assertEqual(row["平台"], "汽水")
        self.assertEqual(row["作品数量"], "")
        self.assertEqual(row["近7天汽水播放量"], "0")
        self.assertTrue(qishui_group["reason"])
        self.assertTrue(any(n["id"] == "no_cross_platform_sum" for n in data["notices"]))

        single = collector_report(request, "qishui")
        self.assertEqual(single["platform"], "qishui")
        self.assertEqual(single["columns"], qishui_stats.QISHUI_COLUMNS)
        self.assertEqual(len(single["field_meta"]), len(single["columns"]))
        self.assertEqual(single["groups"][0]["columns"][0], "平台")

    def test_fetch_conflicts_with_accounts_login_profile_lock(self):
        owner = "accounts-login:qishui"
        profile_locks.acquire(self.provider.lock_key(self.paths), owner)
        try:
            res = asyncio.run(self.provider.fetch(self.paths))
            self.assertEqual(res.returncode, 409)
            self.assertIn("正在被其它任务使用", res.stderr)
        finally:
            profile_locks.release(self.provider.lock_key(self.paths), owner)

    def test_normalize_rows_never_fills_zero_for_missing_works_count(self):
        snap = {
            "统计日期": "2026-12-25", "运行时间": "2026-12-25 10:00:00",
            "作品数量": "", "近7天汽水播放量": 0, "汽水热度指数": 0,
            "抖音投稿量": 0, "抖音视频播放量": 0, "douyinPopularity": 0,
            "settlement": {"cumulativeIncome": "1.0"},
        }
        rows = qishui_stats.normalize_rows(snap)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["作品数量"], "")
        self.assertEqual(rows[0]["近7天汽水播放量"], 0)
        self.assertNotIn("cumulativeIncome", rows[0])

    def test_sanitize_result_keeps_platform_results_and_redacts_secrets(self):
        res = ProcessResult(
            returncode=0,
            stdout="msToken=abc123 sessionid=zzz sid_tt=yyy x-web-signature=sig",
            stderr="",
            platform_results=[{"platform": "qishui", "stderr": "msToken=secret"}],
        )
        cleaned = sanitize_result(res)
        self.assertEqual(len(cleaned.platform_results), 1)
        self.assertNotIn("abc123", cleaned.stdout)
        self.assertNotIn("zzz", cleaned.stdout)
        self.assertNotIn("yyy", cleaned.stdout)
        self.assertNotIn("sig", cleaned.stdout)
        self.assertNotIn("secret", cleaned.platform_results[0]["stderr"])
        self.assertEqual(sanitize_output("UserID=USER_ID_PLACEHOLDER"), "[REDACTED]")


if __name__ == "__main__":
    unittest.main(verbosity=2)
