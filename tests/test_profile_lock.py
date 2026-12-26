# -*- coding: utf-8 -*-
"""ProfileLock 互斥回归：登录预持锁同链路放行、异 owner 严格 409、引用计数释放。"""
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
from music_workbench.api.routes import modules as modules_routes  # noqa: E402
from music_workbench.config import AppPaths  # noqa: E402
from music_workbench.core.process import ProcessResult  # noqa: E402
from music_workbench.modules.collector.providers import (  # noqa: E402
    ProfileConflict,
    ProfileLock,
    get_provider,
    profile_locks,
)

_OK = ProcessResult(returncode=0, stdout="ok", stderr="")


async def post_json(app, path: str, payload: dict):
    """直接 ASGI POST JSON（不依赖 httpx/TestClient，也不触碰真实业务根）。"""
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": [(b"host", b"testserver"), (b"content-type", b"application/json")],
        "client": ("127.0.0.1", 12345),
        "server": ("testserver", 80),
        "root_path": "",
    }
    raw = json.dumps(payload).encode()
    sent = False

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": raw, "more_body": False}
        return {"type": "http.request", "body": b"", "more_body": False}

    messages = []

    async def send(message):
        messages.append(message)

    await app(scope, receive, send)
    status = next((m["status"] for m in messages if m["type"] == "http.response.start"), 0)
    chunks = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    return status, json.loads(chunks.decode("utf-8"))


def _run_command_target(platform: str) -> str:
    if platform == "qishui":
        return "music_workbench.modules.collector.providers.base.run_command"
    return f"music_workbench.modules.collector.providers.{platform}.run_command"


async def _wait_job(manager, job_id: str):
    for _ in range(200):
        job = manager.get(job_id)
        if job and job.status in ("succeeded", "failed", "cancelled"):
            return job
        await asyncio.sleep(0.01)
    return manager.get(job_id)


class TestProfileLockSemantics(unittest.TestCase):
    def test_same_owner_reentrant_refcount_and_isolation(self):
        lock = ProfileLock()
        profile = os.path.join(tempfile.gettempdir(), "mw_reentrant_probe")
        self.assertFalse(lock.is_locked(profile))
        self.assertEqual(lock.depth(profile), 0)

        lock.acquire(profile, "login:migu")
        self.assertEqual(lock.depth(profile), 1)
        lock.acquire(profile, "login:migu")
        self.assertEqual(lock.depth(profile), 2)
        self.assertEqual(lock.holder(profile), "login:migu")

        with self.assertRaises(ProfileConflict):
            lock.acquire(profile, "fetch:migu")
        self.assertEqual(lock.depth(profile), 2)

        lock.release(profile, "fetch:migu")  # 非持锁 owner 不影响引用计数
        self.assertEqual(lock.depth(profile), 2)
        lock.release(profile, "login:migu")
        self.assertTrue(lock.is_locked(profile))
        self.assertEqual(lock.depth(profile), 1)

        with self.assertRaises(ProfileConflict):
            lock.acquire(profile, "upload:tencent")
        lock.release(profile, "login:migu")
        self.assertFalse(lock.is_locked(profile))
        self.assertEqual(lock.holder(profile), None)
        lock.release(profile, "login:migu")  # 幂等释放
        self.assertFalse(lock.is_locked(profile))

    def test_different_owner_same_profile_still_conflicts(self):
        with tempfile.TemporaryDirectory(prefix="mw_lock_conflict_") as tmp:
            key = os.path.join(tmp, "auth", "tencent", "profile")
            profile_locks.acquire(key, "login:tencent")
            try:
                for owner in ("fetch:tencent", "upload:tencent", "http:tencent",
                              "api-upload:tencent", "api-login:tencent", "upload-login:tencent"):
                    with self.assertRaises(ProfileConflict):
                        profile_locks.acquire(key, owner)
                self.assertEqual(profile_locks.holder(key), "login:tencent")
            finally:
                profile_locks.release(key, "login:tencent")
            self.assertFalse(profile_locks.is_locked(key))


class TestAccountLoginChain(unittest.TestCase):
    def test_accounts_prelock_and_provider_login_share_owner(self):
        """accounts.py 预持锁与 provider.login() 内部 acquire 同链路放行且不提前放行。"""
        for platform in ("migu", "tencent"):
            with self.subTest(platform=platform):
                with tempfile.TemporaryDirectory(prefix="mw_login_chain_") as tmp:
                    paths = AppPaths(tmp)
                    provider = get_provider(platform)
                    key = provider.lock_key(paths)
                    owner = provider.login_owner() + ":job1"
                    profile_locks.acquire(key, owner)
                    try:
                        self.assertEqual(profile_locks.depth(key), 1)
                        with patch(_run_command_target(platform), return_value=_OK):
                            result = asyncio.run(provider.login(paths, timeout=1, lock_owner=owner))
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertNotIn("该平台浏览器资料正在被其它任务使用", result.stderr)
                        # 内层 finally 已执行，但外层仍持锁，其余任务仍须 409
                        self.assertTrue(profile_locks.is_locked(key))
                        self.assertEqual(profile_locks.depth(key), 1)
                        with self.assertRaises(ProfileConflict):
                            profile_locks.acquire(key, f"fetch:{platform}")
                    finally:
                        profile_locks.release(key, owner)
                    self.assertFalse(profile_locks.is_locked(key))

    def test_api_accounts_login_job_succeeds_without_self_conflict(self):
        """从 /api/accounts/login 发起登录 Job，真实链路不产生 409。"""
        from music_workbench.core import manager

        async def scenario(platform: str) -> None:
            with tempfile.TemporaryDirectory(prefix="mw_api_login_") as tmp:
                app = create_app(root=tmp)
                paths = app.state.paths
                provider = get_provider(platform)
                key = provider.lock_key(paths)
                with patch(_run_command_target(platform), return_value=_OK):
                    with patch.object(provider, "status", return_value={"logged_in": True, "name": ""}):
                        status, data = await post_json(app, "/api/accounts/login", {"platform": platform})
                        self.assertEqual(status, 200, data)
                        job = await _wait_job(manager, data["job_id"])
                        self.assertIsNotNone(job)
                        self.assertEqual(job.status, "succeeded", job.error)
                        self.assertNotIn("该平台浏览器资料正在被其它任务使用", job.error or "")
                self.assertFalse(profile_locks.is_locked(key))
                modules_routes.invalidate_status_cache(paths.root)

        for platform in ("migu", "tencent", "qishui"):
            with self.subTest(platform=platform):
                asyncio.run(scenario(platform))

    def test_nested_release_on_exception_leaves_no_lock(self):
        """provider.login 内层抛异常时 finally 递减，外层 finally 完全释放。"""
        for platform in ("migu", "tencent"):
            with self.subTest(platform=platform):
                with tempfile.TemporaryDirectory(prefix="mw_login_exc_") as tmp:
                    paths = AppPaths(tmp)
                    provider = get_provider(platform)
                    key = provider.lock_key(paths)
                    owner = provider.login_owner() + ":job1"
                    profile_locks.acquire(key, owner)
                    try:
                        with patch(_run_command_target(platform), side_effect=RuntimeError("boom")):
                            with self.assertRaises(RuntimeError):
                                asyncio.run(provider.login(paths, timeout=1, lock_owner=owner))
                        self.assertEqual(profile_locks.depth(key), 1)
                        with self.assertRaises(ProfileConflict):
                            profile_locks.acquire(key, "fetch:" + platform)
                    finally:
                        profile_locks.release(key, owner)
                    self.assertFalse(profile_locks.is_locked(key))

    def test_api_two_concurrent_login_jobs_conflict_409(self):
        """不同登录任务并发同一 profile 仍严格返回 409（用户连点场景）。"""
        from music_workbench.core import manager

        async def scenario(platform: str) -> None:
            with tempfile.TemporaryDirectory(prefix="mw_api_login_race_") as tmp:
                app = create_app(root=tmp)
                paths = app.state.paths
                provider = get_provider(platform)
                key = provider.lock_key(paths)
                gate = asyncio.Event()
                first_id = ""

                async def slow_run(*args, **kwargs):
                    await gate.wait()
                    return _OK

                with patch(_run_command_target(platform), side_effect=slow_run):
                    with patch.object(provider, "status", return_value={"logged_in": True, "name": ""}):
                        try:
                            status, data = await post_json(app, "/api/accounts/login", {"platform": platform})
                            self.assertEqual(status, 200, data)
                            first_id = data["job_id"]
                            for _ in range(100):
                                if profile_locks.is_locked(key):
                                    break
                                await asyncio.sleep(0.01)
                            self.assertTrue(profile_locks.is_locked(key))
                            status2, data2 = await post_json(app, "/api/accounts/login", {"platform": platform})
                            self.assertEqual(status2, 409, data2)
                            self.assertIn("该平台浏览器资料正在被其它任务使用", str(data2))
                        finally:
                            gate.set()
                            if first_id:
                                await _wait_job(manager, first_id)
                self.assertFalse(profile_locks.is_locked(key))
                modules_routes.invalidate_status_cache(paths.root)

        for platform in ("migu", "tencent", "qishui"):
            with self.subTest(platform=platform):
                asyncio.run(scenario(platform))

    def test_submit_failure_releases_prelock(self):
        """accounts.py 在 manager.submit 抛异常时释放预持锁，不残留。"""
        async def scenario():
            with tempfile.TemporaryDirectory(prefix="mw_submit_exc_") as tmp:
                app = create_app(root=tmp)
                paths = app.state.paths
                provider = get_provider("migu")
                key = provider.lock_key(paths)
                with patch("music_workbench.api.routes.accounts.manager.submit",
                           side_effect=RuntimeError("submit failed")):
                    with self.assertRaises(RuntimeError):
                        await post_json(app, "/api/accounts/login", {"platform": "migu"})
                self.assertFalse(profile_locks.is_locked(key))
                modules_routes.invalidate_status_cache(paths.root)

        asyncio.run(scenario())


if __name__ == "__main__":
    unittest.main(verbosity=2)
