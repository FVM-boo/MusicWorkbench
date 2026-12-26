# -*- coding: utf-8 -*-
"""任务状态机单元测试：不启动真实子进程。"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "src"))

from music_workbench.core.jobs import JobManager  # noqa: E402
from music_workbench.core.logbus import LogBus, cleanup_logs  # noqa: E402
from music_workbench.core.process import ProcessResult  # noqa: E402


class TestJobManager(unittest.TestCase):
    def test_submit_success(self):
        async def run():
            jm = JobManager()

            async def runner(job, emit, handles):
                emit("stdout", "hello")
                return ProcessResult(0, "ok", "")

            job = jm.submit("collector", "list", runner)
            await asyncio.sleep(0.05)
            final = jm.get(job.id)
            self.assertEqual(final.status, "succeeded")
            self.assertIn("hello", final.logs)
            self.assertTrue(final.result["ok"])

        asyncio.run(run())

    def test_submit_failure(self):
        async def run():
            jm = JobManager()

            async def runner(job, emit, handles):
                return ProcessResult(1, "", "something failed")

            job = jm.submit("uploader", "upload", runner)
            await asyncio.sleep(0.05)
            final = jm.get(job.id)
            self.assertEqual(final.status, "failed")
            self.assertIn("something failed", final.error)

        asyncio.run(run())

    def test_exception_captured(self):
        async def run():
            jm = JobManager()

            async def runner(job, emit, handles):
                raise RuntimeError("boom")

            job = jm.submit("pipeline", "daily", runner)
            await asyncio.sleep(0.05)
            final = jm.get(job.id)
            self.assertEqual(final.status, "failed")
            self.assertIn("boom", final.error)

        asyncio.run(run())

    def test_filter_and_clear(self):
        async def run():
            jm = JobManager()

            async def ok(job, emit, handles):
                return ProcessResult(0, "", "")

            jm.submit("collector", "a", ok)
            jm.submit("uploader", "b", ok)
            await asyncio.sleep(0.05)
            self.assertEqual(len(jm.list(module="collector")), 1)
            self.assertEqual(jm.clear_finished(), 2)
            self.assertEqual(len(jm.list()), 0)

        asyncio.run(run())

    def test_persistence_roundtrip(self):
        async def run():
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "jobs.jsonl")
                jm = JobManager(path)

                async def runner(job, emit, handles):
                    emit("stdout", "persisted line")
                    return ProcessResult(0, "ok", "")

                job = jm.submit("collector", "fetch", runner)
                await asyncio.sleep(0.05)
                self.assertEqual(jm.get(job.id).status, "succeeded")

                # 模拟工作台重启
                reloaded = JobManager(path)
                restored = reloaded.get(job.id)
                self.assertIsNotNone(restored)
                self.assertEqual(restored.status, "succeeded")
                self.assertIn("persisted line", restored.logs)

        asyncio.run(run())

    def test_persistence_interrupted_job(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "jobs.jsonl")
            stale = {
                "id": "abc123", "module": "uploader", "action": "upload",
                "status": "running", "created_at": "2026-12-23 10:00:00",
                "logs": ["old"], "error": "",
            }
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(stale, ensure_ascii=False) + "\n")

            jm = JobManager(path)
            restored = jm.get("abc123")
            self.assertEqual(restored.status, "failed")
            self.assertIn("工作台重启", restored.error)


    def test_delete_persists_after_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "jobs.jsonl")
            jm = JobManager(path)

            async def runner(job, emit, handles):
                emit("stdout", "done")
                return ProcessResult(0, "ok", "")

            async def run():
                j1 = jm.submit("uploader", "upload", runner)
                j2 = jm.submit("uploader", "upload", runner)
                await asyncio.sleep(0.05)
                self.assertEqual(jm.get(j1.id).status, "succeeded")
                self.assertTrue(jm.delete(j1.id))
                self.assertIsNone(jm.get(j1.id))
                return j1.id, j2.id

            deleted_id, kept_id = asyncio.run(run())
            # 重启后 deleted_id 不能复活，kept_id 保留
            reloaded = JobManager(path)
            self.assertIsNone(reloaded.get(deleted_id))
            self.assertIsNotNone(reloaded.get(kept_id))
            self.assertEqual(reloaded.clear_finished(), 1)
            self.assertEqual(len(JobManager(path).list()), 0)

    def test_finish_early_keeps_terminal_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "jobs.jsonl")
            jm = JobManager(path)

            async def runner(job, emit, handles):
                emit("stdout", "=== 上传填写全部完成 ===")
                jm.finish_early(job.id, {"fill_done": True, "ok": True})
                return ProcessResult(0, "ok", "")

            async def run():
                job = jm.submit("uploader", "upload", runner)
                await asyncio.sleep(0.05)
                final = jm.get(job.id)
                self.assertEqual(final.status, "succeeded")
                self.assertTrue(final.result.get("fill_done"))
                self.assertEqual(final.finished_at, job.finished_at)

            asyncio.run(run())

    def test_run_log_saved_for_success_and_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "jobs.jsonl")
            jm = JobManager(path)

            async def ok(job, emit, handles):
                emit("stdout", "成功日志内容")
                return ProcessResult(0, "ok", "")

            async def fail(job, emit, handles):
                emit("stderr", "失败日志内容")
                return ProcessResult(1, "", "boom failure")

            async def run():
                j1 = jm.submit("collector", "fetch", ok)
                j2 = jm.submit("uploader", "upload", fail)
                await asyncio.sleep(0.05)
                return j1.id, j2.id

            ok_id, fail_id = asyncio.run(run())
            ok_log = jm.read_log(ok_id)
            fail_log = jm.read_log(fail_id)
            self.assertEqual(ok_log["source"], "file")
            self.assertEqual(fail_log["source"], "file")
            self.assertIn("成功日志内容", "\n".join(ok_log["lines"]))
            self.assertIn("状态 succeeded", "\n".join(ok_log["lines"]))
            self.assertIn("失败日志内容", "\n".join(fail_log["lines"]))
            self.assertIn("状态 failed", "\n".join(fail_log["lines"]))
            self.assertIn("boom failure", "\n".join(fail_log["lines"]))

    def test_30_day_retention_cleanup(self):
        with tempfile.TemporaryDirectory() as tmp:
            runs = os.path.join(tmp, "runs")
            os.makedirs(runs)
            old_dt = datetime.now() - timedelta(days=31)
            old_day = old_dt.strftime("%Y%m%d")
            old_iso = old_dt.strftime("%Y-%m-%d")
            today = datetime.now().strftime("%Y%m%d")
            today_iso = datetime.now().strftime("%Y-%m-%d")
            old_files = [
                os.path.join(tmp, f"{old_day}_collector.log"),
                os.path.join(runs, f"{old_day}_abc123_collector_fetch.log"),
            ]
            recent = os.path.join(runs, f"{today}_def456_uploader_upload.log")
            for p in old_files + [recent]:
                with open(p, "w", encoding="utf-8") as fh:
                    fh.write("line\n")
            LogBus(tmp)
            self.assertTrue(all(not os.path.exists(p) for p in old_files))
            self.assertTrue(os.path.exists(recent))
            self.assertEqual(cleanup_logs(tmp), 0)

            # 30 天以前的任务记录同样在重启加载时清理
            jobs_path = os.path.join(tmp, "jobs.jsonl")
            old_job = {"id": "old111111111", "module": "collector", "action": "fetch",
                       "status": "succeeded", "created_at": f"{old_iso} 10:00:00",
                       "finished_at": f"{old_iso} 10:01:00", "logs": [], "error": ""}
            new_job = {"id": "new222222222", "module": "collector", "action": "fetch",
                       "status": "succeeded", "created_at": f"{today_iso} 10:00:00",
                       "finished_at": f"{today_iso} 10:01:00", "logs": [], "error": ""}
            with open(jobs_path, "w", encoding="utf-8") as fh:
                for rec in (old_job, new_job):
                    fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            jm = JobManager(jobs_path)
            self.assertIsNone(jm.get("old111111111"))
            self.assertIsNotNone(jm.get("new222222222"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
