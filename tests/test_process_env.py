# -*- coding: utf-8 -*-
"""子进程干净环境构造与宿主/沙箱变量过滤回归测试。"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from music_workbench.config import AppPaths  # noqa: E402
from music_workbench.core.process import run_command  # noqa: E402
from music_workbench.core.process_env import child_env  # noqa: E402
from music_workbench.modules.creator import service as creator_service  # noqa: E402

# 宿主 IDE / 沙箱注入变量样本（仅用于构造 child_env 输入，不伪造父进程沙箱令牌）
HOST_POISON = {
    "LSBOX_SHMEM_NAME": r"Local\LiteSandbox_24428_f17c0a08_test",
    "LSBOX_AUDIT_SHMEM": r"Local\LiteSandbox_audit",
    "SANDBOX_CENTER_IPC_ADDRESS": r"\\.\pipe\WorkBuddy_SandboxCenter_test",
    "WORKBUDDY_APP_PATH": r"C:\Apps\WorkBuddy\app.asar",
    "CODEBUDDY_MCP_CONFIG": '{"mcpServers": {}}',
    "BASH_ENV": r"C:\shim\safe-delete-bash-env.sh",
    "BAGGAGE": "sandbox=1",
    "TRACEPARENT": "00-abc-def-01",
    "PYTHONHOME": r"C:\WorkBuddy\runtime\python",
    "PYTHONPATH": r"C:\WorkBuddy\shim",
    "PYTHONSTARTUP": r"C:\WorkBuddy\startup.py",
    "PYTHONINSPECT": "1",
    "NODE_OPTIONS": '--require="C:/WorkBuddy/shim/node-language-shim.cjs"',
    "NODE_EXTRA_CA_CERTS": r"C:\WorkBuddy\system-ca-bundle.pem",
    "ELECTRON_RUN_AS_NODE": "1",
    "_PYI_ARCHIVE_FILE": r"C:\EXAMPLE_ROOT\MusicWorkbench\release\MusicWorkbench\MusicWorkbench.exe",
    "_PYI_PARENT_PROCESS_LEVEL": "1",
}

BUSINESS_ENV = {
    "MW_PIPELINE_ROOT": r"C:\EXAMPLE_ROOT\MusicWorkbench\release\MusicWorkbench\_internal\modules\pipeline",
    "MW_PIPELINE_BRANCH": "main",
    "UPLOADER_HOME": r"C:\EXAMPLE_ROOT\MusicWorkbench\data\uploader",
    "MUSIC_AUTO_ROOT": r"C:\EXAMPLE_ROOT\MusicWorkbench",
    "PYTHONUTF8": "1",
    "PYTHONIOENCODING": "utf-8",
    "PYTHONDONTWRITEBYTECODE": "1",
}


class ProcessEnvTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="mw_env_test_")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_child_env_drops_host_and_sandbox_vars(self):
        with mock.patch.dict(os.environ, {**HOST_POISON, **BUSINESS_ENV}):
            env = child_env()
        for key in HOST_POISON:
            self.assertNotIn(key, env, f"宿主变量未被剔除：{key}")
        for key, value in BUSINESS_ENV.items():
            self.assertEqual(env.get(key), value, f"业务变量被误删：{key}")
        # 系统必需变量保留
        for key in ("PATH", "SYSTEMROOT", "TEMP", "TMP", "APPDATA", "USERPROFILE"):
            self.assertTrue(any(k.upper() == key and v for k, v in env.items()),
                            f"系统变量缺失：{key}")

    def test_child_env_merges_extra_and_does_not_mutate_parent(self):
        # 自注入宿主变量，不依赖 CI runner 或宿主环境是否预先存在 LSBOX_SHMEM_NAME
        injected = {**HOST_POISON, "PYTHONUTF8": "1"}
        parent_before = dict(os.environ)
        with mock.patch.dict(os.environ, injected):
            env = child_env({"PYTHONUTF8": "0", "MW_CUSTOM": "ok"})
            self.assertEqual(os.environ["PYTHONUTF8"], "1")
            self.assertEqual(os.environ["LSBOX_SHMEM_NAME"], HOST_POISON["LSBOX_SHMEM_NAME"])
            self.assertEqual(os.environ.get("MW_CUSTOM"), parent_before.get("MW_CUSTOM"))
        self.assertEqual(env["PYTHONUTF8"], "0")
        self.assertEqual(env["MW_CUSTOM"], "ok")
        self.assertNotIn("LSBOX_SHMEM_NAME", env)
        self.assertNotIn("PYTHONPATH", env)
        self.assertEqual(os.environ, parent_before)

    def test_run_command_sanitizes_inherited_env(self):
        """核心子进程封装必须过滤宿主/沙箱注入变量后再派生子进程。"""
        fake_proc = mock.MagicMock()
        fake_proc.returncode = 0
        fake_proc.communicate = mock.AsyncMock(return_value=(b"", b""))
        fake_proc.wait = mock.AsyncMock(return_value=0)
        with mock.patch.dict(os.environ, HOST_POISON), \
             mock.patch("asyncio.create_subprocess_exec", return_value=fake_proc) as spawn:
            asyncio.run(run_command([sys.executable, "-c", "pass"], env={"MW_EXTRA": "1"}))
        passed_env = spawn.call_args.kwargs["env"]
        for key in HOST_POISON:
            self.assertNotIn(key, passed_env)
        self.assertEqual(passed_env["MW_EXTRA"], "1")
        self.assertTrue(any(k.upper() == "PATH" for k in passed_env))

    def test_worker_cli_runs_with_cleaned_child_env(self):
        """创作工人子进程在清洗后的 child_env 下可正常执行（--help）。"""
        script = os.path.join(ROOT, "src", "music_workbench", "modules", "creator", "worker.py")
        portable = os.path.join(ROOT, "runtime", "python", "python.exe")
        # -I 忽略 child_env 提供的 PYTHONUTF8 / PYTHONIOENCODING，需以 -X utf8 强制 UTF-8 输出
        interpreters = [[sys.executable, "-I", "-X", "utf8", script]]
        if os.path.isfile(portable):
            interpreters.append([portable, "-X", "utf8", script])
        base = child_env({"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})
        # 即使父环境混入宿主 shim 变量，child_env 也要把它们从子进程环境中剔除
        for key in ("PYTHONHOME", "PYTHONPATH", "NODE_OPTIONS", "CODEBUDDY_MCP_CONFIG"):
            self.assertNotIn(key, base)
        for argv in interpreters:
            with self.subTest(python=os.path.basename(argv[0])):
                proc = subprocess.run(
                    argv + ["--root", self.tmp, "--help"],
                    cwd=ROOT,
                    env=base,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                    encoding="utf-8", errors="replace", timeout=60,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
                self.assertIn("usage: worker.py", proc.stdout)

    def test_discover_models_uses_clean_env(self):
        """模型发现子进程（--models）也必须继承干净环境。"""
        svc = creator_service.CreatorService(AppPaths(self.tmp))
        fake = subprocess.CompletedProcess(
            args=[], returncode=0,
            stdout="MODELS_JSON:" + json.dumps({"models": ["MiniMax v2.6"], "source": "platform"}),
            stderr="",
        )
        with mock.patch.dict(os.environ, HOST_POISON), \
             mock.patch("subprocess.run", return_value=fake) as run_mock:
            res = svc.discover_models(force=True)
        self.assertEqual(res["models"], ["MiniMax v2.6"])
        self.assertEqual(res["source"], "platform")
        called_env = run_mock.call_args.kwargs["env"]
        for key in HOST_POISON:
            self.assertNotIn(key, called_env)
        self.assertEqual(called_env["PYTHONUTF8"], "1")
        self.assertTrue(called_env["MW_PIPELINE_ROOT"])

    def test_spawn_uses_clean_env(self):
        """批次工人 _spawn 也必须继承干净环境。"""
        svc = creator_service.CreatorService(AppPaths(self.tmp))
        with mock.patch.dict(os.environ, HOST_POISON), \
             mock.patch("subprocess.Popen") as popen:
            svc._spawn("20261225_999999_envtest")
        called_env = popen.call_args.kwargs["env"]
        for key in HOST_POISON:
            self.assertNotIn(key, called_env)
        self.assertEqual(called_env["PYTHONUTF8"], "1")
        self.assertEqual(called_env["PYTHONIOENCODING"], "utf-8")
        self.assertTrue(called_env["MW_PIPELINE_ROOT"])
