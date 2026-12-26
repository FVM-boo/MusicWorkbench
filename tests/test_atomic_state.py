# -*- coding: utf-8 -*-
"""跨进程批次状态原子读写与 WinError 5 根治验证。"""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "src"))

from music_workbench.config import AppPaths  # noqa: E402
from music_workbench.modules.creator import atomic_state, worker  # noqa: E402


def _win_error_5(*args, **kwargs):
    raise ctypes.WinError(5)


class AtomicStateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="mw_atomic_test_")
        self.path = os.path.join(self.tmp, "batch.json")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_write_read_and_unique_tmp(self):
        payload = {"id": "b1", "tracks": [{"index": 1, "title": "测"}]}
        self.assertTrue(atomic_state.write_json(self.path, payload))
        self.assertEqual(atomic_state.read_json(self.path), payload)
        self.assertTrue(os.path.isfile(self.path + ".lock"))
        self.assertFalse([n for n in os.listdir(self.tmp) if n.endswith(".tmp")])

    def test_retry_on_transient_winerror(self):
        real_replace = os.replace
        seen = {"count": 0}

        def flaky_replace(src, dst):
            seen["count"] += 1
            if seen["count"] <= 3:
                raise ctypes.WinError(5)
            return real_replace(src, dst)

        with mock.patch("os.replace", side_effect=flaky_replace):
            self.assertTrue(atomic_state.write_json(self.path, {"ok": 1}))
        self.assertEqual(seen["count"], 4)
        self.assertEqual(atomic_state.read_json(self.path), {"ok": 1})
        self.assertFalse([n for n in os.listdir(self.tmp) if n.endswith(".tmp")])

    def test_suppressed_failure_keeps_old_file_and_no_tmp(self):
        atomic_state.write_json(self.path, {"version": 1})
        with mock.patch("os.replace", side_effect=_win_error_5):
            self.assertFalse(atomic_state.write_json(self.path, {"version": 2}, raise_on_error=False))
        self.assertEqual(atomic_state.read_json(self.path), {"version": 1})
        self.assertFalse([n for n in os.listdir(self.tmp) if n.endswith(".tmp")])

    def test_batch_state_save_never_raises_on_lock_error(self):
        bid = "20261225_999999_test"
        bdir = worker.batches_dir(self.tmp)
        os.makedirs(bdir, exist_ok=True)
        batch = {
            "id": bid, "status": "running", "stats": {"started_ts": 0, "finished_ts": 0},
            "tracks": [{"index": 1, "title": "测试歌", "status": "submitting"}],
            "logs_tail": [],
        }
        atomic_state.write_json(os.path.join(bdir, bid + ".json"), batch)
        state = worker.BatchState(self.tmp, bid)
        state.set_track(1, status="generating")
        self.assertEqual(atomic_state.read_json(state.path)["tracks"][0]["status"], "generating")
        with mock.patch("os.replace", side_effect=_win_error_5):
            state.set_track(1, status="exporting")  # 写盘失败不得抛出、不得误判曲目失败
        self.assertIn("写盘暂时失败", "\n".join(state.data["logs_tail"]))

    def test_batch_state_dirty_check_skips_identical_save(self):
        bid = "20261225_999998_test"
        bdir = worker.batches_dir(self.tmp)
        os.makedirs(bdir, exist_ok=True)
        batch = {
            "id": bid, "status": "running", "stats": {"started_ts": 0, "finished_ts": 0},
            "tracks": [{"index": 1, "title": "测试歌", "status": "submitting"}],
            "logs_tail": [],
        }
        atomic_state.write_json(os.path.join(bdir, bid + ".json"), batch)
        state = worker.BatchState(self.tmp, bid)
        state.save()
        first = os.path.getmtime(state.path)
        state.save()
        self.assertEqual(os.path.getmtime(state.path), first)

    def test_concurrent_process_writes(self):
        """模拟主进程与工人进程反复并发写同一状态文件，不得损坏或抛 WinError 5。"""
        code = (
            "import sys, json\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "from music_workbench.modules.creator import atomic_state\n"
            "path = sys.argv[2]; tag = sys.argv[3]\n"
            "for i in range(20):\n"
            "    ok = atomic_state.write_json(path, {'tag': tag, 'i': i, 'pad': 'x' * 4000}, raise_on_error=False)\n"
            "    assert ok, tag\n"
            "    d = atomic_state.read_json(path)\n"
            "    assert isinstance(d, dict) and 'tag' in d, (tag, d)\n"
        )
        src = os.path.join(os.path.dirname(os.path.dirname(__file__)), "src")
        procs = [
            subprocess.Popen([sys.executable, "-c", code, src, self.path, f"p{n}"],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            for n in range(4)
        ]
        for proc in procs:
            out, err = proc.communicate(timeout=60)
            self.assertEqual(proc.returncode, 0, err or out)
        final = atomic_state.read_json(self.path)
        self.assertIn(final["tag"], {"p0", "p1", "p2", "p3"})
        self.assertFalse([n for n in os.listdir(self.tmp) if n.endswith(".tmp")])

    def test_cleanup_stale_tmps(self):
        old = self.path + ".123.456.abcdef.tmp"
        with open(old, "w", encoding="utf-8") as fh:
            fh.write("{}")
        os.utime(old, (1, 1))
        recent = self.path + ".999.888.abcdef.tmp"
        with open(recent, "w", encoding="utf-8") as fh:
            fh.write("{}")
        self.assertEqual(atomic_state.cleanup_stale_tmps(self.tmp, max_age_sec=600), 1)
        self.assertFalse(os.path.exists(old))
        self.assertTrue(os.path.exists(recent))

    def test_worker_standalone_imports_under_isolated_python(self):
        """回归：隔离模式便携 Python（python313._pth）不把脚本目录放进 sys.path。

        工人脚本以独立进程启动时必须能导入同目录 atomic_state / model_quota，
        否则批次在阶段 1 之前即退出码 1 崩溃。
        """
        root = os.path.dirname(os.path.dirname(__file__))
        script = os.path.join(root, "src", "music_workbench", "modules", "creator", "worker.py")
        # -I 会忽略 PYTHONUTF8 / PYTHONIOENCODING，Windows cp1252 控制台打印中文帮助会崩溃；
        # -X utf8 不受隔离模式影响，保证子进程始终以 UTF-8 输出。
        interpreters = [[sys.executable, "-I", "-X", "utf8", script]]
        portable = os.path.join(root, "runtime", "python",
                                "python.exe" if os.name == "nt" else "python")
        if os.path.isfile(portable):
            interpreters.append([portable, "-X", "utf8", script])
        for argv in interpreters:
            with self.subTest(python=os.path.basename(argv[0])):
                proc = subprocess.run(
                    argv + ["--help"], cwd=root,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                    encoding="utf-8", errors="replace", timeout=60,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
                self.assertIn("usage: worker.py", proc.stdout)


if __name__ == "__main__":
    unittest.main()
