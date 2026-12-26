# -*- coding: utf-8 -*-
"""平台账号：仅真实登录写入、历史用户名去重、检测进程隐藏控制台。"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "src"))

from music_workbench.api.routes import accounts  # noqa: E402


def _fake_paths(root: str):
    return types.SimpleNamespace(
        root=root,
        data=lambda: root,
        collector_src=lambda: os.path.join(root, "collector"),
        node_exe=lambda: "node.exe",
    )


class FakeProc:
    async def communicate(self):
        return (b'{"name": "\xe6\xb2\xa3\xe4\xbf\xae"}\n', b"")


class TestAccounts(unittest.TestCase):
    def test_record_login_keeps_current_and_history_unique(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = _fake_paths(tmp)
            accounts._record_login(paths, "fanqie", "沣修")
            accounts._record_login(paths, "fanqie", "沣修")
            accounts._record_login(paths, "fanqie", "二号账号")
            cur, hist = accounts._load_data(paths)
            self.assertEqual([a["name"] for a in cur if a["platform"] == "fanqie"], ["二号账号"])
            self.assertEqual([h["name"] for h in hist], ["沣修", "二号账号"])
            self.assertTrue(all(a["source"] == "auto" for a in cur))

    def test_detect_fanqie_hides_console_on_windows(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = _fake_paths(tmp)
            script = os.path.join(paths.collector_src(), "scripts", "detect-user.js")
            os.makedirs(os.path.dirname(script), exist_ok=True)
            with open(script, "w", encoding="utf-8") as fh:
                fh.write("// stub\n")
            captured = {}

            async def fake_exec(*argv, **kwargs):
                captured.update(kwargs)
                return FakeProc()

            with patch.object(accounts.asyncio, "create_subprocess_exec", side_effect=fake_exec):
                name = asyncio.run(accounts.detect_fanqie_name(paths))
            self.assertEqual(name, "沣修")
            if os.name == "nt":
                self.assertEqual(captured.get("creationflags"), 0x08000000)

    def test_sync_detected_accounts_keeps_platform_order(self):
        async def fake_detect(paths, platform):
            return {"fanqie": "番茄用户", "qishui": "汽水用户", "tencent": "腾讯用户"}.get(platform, "")

        with tempfile.TemporaryDirectory() as tmp:
            paths = _fake_paths(tmp)
            with patch.object(accounts, "detect_platform_name", side_effect=fake_detect):
                detected = asyncio.run(accounts._sync_detected_accounts(paths))
            self.assertEqual(detected["fanqie"], "番茄用户")
            self.assertEqual(detected["qishui"], "汽水用户")
            self.assertEqual(detected["tencent"], "腾讯用户")
            cur, hist = accounts._load_data(paths)
            self.assertEqual({(a["platform"], a["name"]) for a in cur}, {
                ("fanqie", "番茄用户"), ("qishui", "汽水用户"), ("tencent", "腾讯用户"),
            })
            self.assertEqual(len(hist), 3)

    def test_platform_labels_and_login_urls(self):
        by_id = {p["id"]: p for p in accounts.PLATFORMS}
        self.assertEqual([p["label"] for p in accounts.PLATFORMS], ["番茄", "汽水", "咪咕", "腾讯"])
        self.assertEqual(by_id["fanqie"]["url"], "https://www.novelfm.com/creator/dashboard/register")
        self.assertEqual(by_id["qishui"]["url"], "https://music.douyin.com/studio")
        self.assertEqual(by_id["migu"]["url"], "https://poke.migu.cn/#/videoHome")
        self.assertEqual(by_id["tencent"]["url"], "https://y.tencentmusic.com/#/home")

    def test_deleted_user_stays_deleted_until_real_login(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = _fake_paths(tmp)
            accounts._record_login(paths, "qishui", "session_expired")
            cur, hist = accounts._load_data(paths)
            key = "qishui|session_expired"
            cur = [a for a in cur if not (a["platform"] == "qishui" and a["name"] == "session_expired")]
            hist = [h for h in hist if not (h["platform"] == "qishui" and h["name"] == "session_expired")]
            accounts._save_data(paths, cur, hist, accounts._load_deleted(paths) | {key})
            self.assertIn(key, accounts._load_deleted(paths))
            self.assertEqual(accounts._load_data(paths)[1], [])
            # 重新登录成功时清除删除标记
            accounts._record_login(paths, "qishui", "session_expired")
            self.assertNotIn(key, accounts._load_deleted(paths))
            self.assertEqual([h["name"] for h in accounts._load_data(paths)[1]], ["session_expired"])

    def test_no_manual_add_endpoint(self):
        by_path = {r.path: r for r in accounts.router.routes}
        self.assertEqual(by_path["/api/accounts"].methods, {"GET"})
        self.assertIn("/api/accounts/login", by_path)
        self.assertIn("/api/accounts/detect", by_path)
        self.assertIn("/api/accounts/history", by_path)


if __name__ == "__main__":
    unittest.main()
