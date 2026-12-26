# -*- coding: utf-8 -*-
"""模型今日额度标注、自动切换与手动选择模型单测（仅临时业务根）。"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "src"))

from fastapi import HTTPException  # noqa: E402
from types import SimpleNamespace  # noqa: E402
from music_workbench.api.routes import creator as creator_routes  # noqa: E402
from music_workbench.config import AppPaths  # noqa: E402
from music_workbench.modules.creator import atomic_state, model_quota, worker  # noqa: E402
from music_workbench.modules.creator.service import CreatorService  # noqa: E402


class ModelQuotaTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="mw_quota_test_")
        self.svc = CreatorService(AppPaths(self.tmp))
        self.request = SimpleNamespace(
            app=SimpleNamespace(state=SimpleNamespace(creator=self.svc))
        )

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _call(self, fn, *args, **kwargs):
        try:
            return fn(self.request, *args, **kwargs)
        except HTTPException as exc:
            return {"status_code": exc.status_code, "detail": exc.detail}

    def _batch(self, bid="20261225_000001_test", model="Sodance v3.0", status="running", **extra):
        bdir = worker.batches_dir(self.tmp)
        os.makedirs(bdir, exist_ok=True)
        batch = {
            "id": bid, "status": status, "status_text": "妙响生成中",
            "active_model": model, "await_model": None, "model_switches": [],
            "config": {"model": model, "count": 3},
            "stats": {"total": 3, "exported": 0, "failed": 0, "started_ts": 0, "finished_ts": 0},
            "tracks": [
                {"index": 1, "id": "T01", "title": "甲", "status": "exported"},
                {"index": 2, "id": "T02", "title": "乙", "status": "planned"},
                {"index": 3, "id": "T03", "title": "丙", "status": "failed",
                 "error": "点击生成后未检测到在制任务（可能未提交成功或被限流）"},
            ],
            "logs_tail": [],
        }
        batch.update(extra)
        atomic_state.write_json(os.path.join(bdir, bid + ".json"), batch)
        return batch

    def test_quota_mark_and_next_day_reset(self):
        model_quota.mark_exhausted(self.tmp, "Sodance v3.0", reason="已达上限")
        self.assertTrue(model_quota.is_exhausted(self.tmp, "Sodance v3.0"))
        self.assertEqual(model_quota.load_quota(self.tmp)["exhausted"]["Sodance v3.0"]["reason"], "已达上限")
        # 模拟昨日标注：跨日自动清空
        atomic_state.write_json(model_quota.quota_path(self.tmp), {
            "date": "2020-01-01", "exhausted": {"Sodance v3.0": {"at": "00:00:00"}},
        })
        self.assertFalse(model_quota.is_exhausted(self.tmp, "Sodance v3.0"))
        model_quota.mark_exhausted(self.tmp, "Sodance v3.0")
        model_quota.clear_exhausted(self.tmp, "Sodance v3.0")
        self.assertEqual(model_quota.load_quota(self.tmp)["exhausted"], {})

    def test_pick_next_and_annotated_options(self):
        models = ["Sodance v3.0", "Sway v5.5", "MiniMax v2.6", "自动"]
        model_quota.mark_exhausted(self.tmp, "Sodance v3.0")
        self.assertEqual(
            model_quota.pick_next_model(self.tmp, "Sodance v3.0", models, tried=["Sway v5.5"]),
            "MiniMax v2.6",
        )
        opts = model_quota.annotated_options(self.tmp, models)
        self.assertEqual(opts[0]["label"], "Sodance v3.0 · 今日额度已用完")
        self.assertTrue(opts[0]["disabled"])
        self.assertFalse(opts[1]["disabled"])
        # 全部模型用尽时不再禁用，允许用户手动重试
        for m in ("Sway v5.5", "MiniMax v2.6"):
            model_quota.mark_exhausted(self.tmp, m)
        self.assertFalse(any(o["disabled"] for o in model_quota.annotated_options(self.tmp, models)))

    def test_handle_model_quota_auto_switch_and_recover(self):
        self._batch()
        st = worker.BatchState(self.tmp, "20261225_000001_test")
        cfg = {"model": "Sodance v3.0"}
        action = worker._handle_model_quota(
            self.tmp, st, cfg, st.data["tracks"][1], worker.QuotaExceeded("已达上限"),
        )
        self.assertEqual(action, "switch")
        self.assertEqual(cfg["model"], "Sway v5.5")
        self.assertEqual(st.data["active_model"], "Sway v5.5")
        self.assertEqual(st.data["tracks"][1]["status"], "planned")
        self.assertEqual(st.data["tracks"][2]["status"], "planned")  # 疑似额度失败的曲目一并补跑
        self.assertTrue(model_quota.is_exhausted(self.tmp, "Sodance v3.0"))
        self.assertEqual(len(st.data["model_switches"]), 1)
        # 其余模型也全部用尽 → stop
        for m in worker.MIAOXIANG_MODELS:
            model_quota.mark_exhausted(self.tmp, m)
        action2 = worker._handle_model_quota(
            self.tmp, st, cfg, st.data["tracks"][1], worker.QuotaExceeded("已达上限"),
        )
        self.assertEqual(action2, "stop")

    def test_handle_model_quota_manual_await(self):
        self._batch()
        worker.save_settings(self.tmp, {"auto_switch_model": False})
        st = worker.BatchState(self.tmp, "20261225_000001_test")
        action = worker._handle_model_quota(
            self.tmp, st, {"model": "Sodance v3.0"}, st.data["tracks"][1],
            worker.QuotaExceeded("已达上限"),
        )
        self.assertEqual(action, "await")
        self.assertEqual(st.data["await_model"]["exhausted"], "Sodance v3.0")
        self.assertIn("待选择模型", st.data["status_text"])

    def test_settings_auto_switch_roundtrip(self):
        self.assertTrue(worker.load_settings(self.tmp)["auto_switch_model"])
        worker.save_settings(self.tmp, {"auto_switch_model": False})
        self.assertFalse(worker.load_settings(self.tmp)["auto_switch_model"])
        r = self._call(creator_routes.creator_put_settings,
                       creator_routes.CreatorSettingsIn(auto_switch_model=True))
        self.assertTrue(r["auto_switch_model"])

    def test_options_and_models_include_quota_annotation(self):
        model_quota.mark_exhausted(self.tmp, "Sodance v3.0")
        opts = self._call(creator_routes.creator_options)
        self.assertIn("Sodance v3.0", opts["exhausted_models"])
        self.assertTrue(any(o["exhausted"] and "今日额度已用完" in o["label"] for o in opts["model_options"]))
        models = self._call(creator_routes.creator_models)
        self.assertIn("Sodance v3.0", models["exhausted_models"])
        self.assertEqual(models["auto_switch_model"], True)

    def test_switch_batch_model_api_and_reset_quota(self):
        self._batch(await_model={"exhausted": "Sodance v3.0", "reason": "已达上限"})
        # 已用尽模型不可选
        model_quota.mark_exhausted(self.tmp, "Sodance v3.0")
        r = self._call(creator_routes.creator_switch_batch_model, "20261225_000001_test",
                       creator_routes.SwitchModelIn(model="Sodance v3.0"))
        self.assertEqual(r["status_code"], 400)
        # 选择可用模型：立即清除等待态并置 confirm 旗标
        r = self._call(creator_routes.creator_switch_batch_model, "20261225_000001_test",
                       creator_routes.SwitchModelIn(model="MiniMax v2.6"))
        self.assertEqual(r["model"], "MiniMax v2.6")
        self.assertIsNone(r["batch"]["await_model"])
        self.assertTrue(os.path.isfile(os.path.join(worker.control_dir(self.tmp), "20261225_000001_test.confirm")))
        # 手动重置额度标注
        r = self._call(creator_routes.creator_reset_model_quota, creator_routes.ResetQuotaIn())
        self.assertTrue(r["ok"])
        self.assertEqual(r["exhausted_models"], [])

    def test_switch_batch_model_rejects_finished(self):
        self._batch(status="done")
        r = self._call(creator_routes.creator_switch_batch_model, "20261225_000001_test",
                       creator_routes.SwitchModelIn(model="Sway v5.5"))
        self.assertEqual(r["status_code"], 400)

    def test_model_quota_imports_under_isolated_python(self):
        """隔离模式便携 Python 直接导入 model_quota 也应能解析同目录 atomic_state。"""
        import subprocess
        root = os.path.dirname(os.path.dirname(__file__))
        dir_path = os.path.join(root, "src", "music_workbench", "modules", "creator")
        code = (
            "import model_quota, sys\n"
            "assert model_quota.atomic_state is not None\n"
            "print('QUOTA_OK')\n"
        )
        env_code = (
            "import sys, os\n"
            f"sys.path.insert(0, {dir_path!r})\n"
            + code
        )
        interpreters = [[sys.executable, "-I", "-c", env_code]]
        portable = os.path.join(root, "runtime", "python", "python.exe")
        if os.path.isfile(portable):
            interpreters.append([portable, "-c", env_code])
        for argv in interpreters:
            with self.subTest(python=os.path.basename(argv[0])):
                proc = subprocess.run(
                    argv, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    text=True, encoding="utf-8", errors="replace", timeout=60,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertIn("QUOTA_OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
