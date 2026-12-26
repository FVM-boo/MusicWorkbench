# -*- coding: utf-8 -*-
"""子进程 argv 回归：绝不以 .py 直接作为 argv[0]，打包态走解释器 + 隔离模式 bootstrap。"""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(PROJECT, "src"))

from music_workbench.config import AppPaths  # noqa: E402
from music_workbench.core.process import ProcessResult, run_command  # noqa: E402
from music_workbench.modules.collector.providers import get_provider  # noqa: E402
from music_workbench.modules.collector.providers import migu, tencent  # noqa: E402


def _assert_interpreter_plus_script(test: unittest.TestCase, argv: list[str], paths: AppPaths) -> None:
    """校验 argv[0] 为真实可执行文件且 argv[1] 为存在的 .py 脚本（源码态）。"""
    test.assertGreaterEqual(len(argv), 2)
    exe, script = argv[0], argv[1]
    test.assertFalse(exe.lower().endswith(".py"), f"argv[0] 不得为 .py：{exe}")
    test.assertTrue(os.path.isfile(exe), f"解释器不存在：{exe}")
    test.assertTrue(os.access(exe, os.X_OK), f"解释器不可执行：{exe}")
    test.assertTrue(script.lower().endswith(".py"), f"argv[1] 应为 .py 脚本：{script}")
    test.assertTrue(os.path.isfile(script), f"脚本不存在：{script}")


class TestSubprocessArgv(unittest.TestCase):
    def test_login_and_fetch_commands_use_interpreter_plus_script(self):
        with tempfile.TemporaryDirectory(prefix="mw_argv_") as tmp:
            paths = AppPaths(tmp)
            commands = []
            for pid in ("migu", "tencent"):
                provider = get_provider(pid)
                commands.append((f"{pid}.login_command", provider.login_command(paths)[0]))
                commands.append((f"{pid}.fetch_command", provider.fetch_command(paths)[0]))
            commands.append(("qishui.fetch_command", get_provider("qishui").fetch_command(paths)[0]))
            commands.append(("tencent.import_browser_command",
                             get_provider("tencent").import_browser_command(paths)[0]))
            for name, argv in commands:
                with self.subTest(command=name):
                    _assert_interpreter_plus_script(self, argv, paths)
            # Node 路径登录/采集保持 node.exe + .js，不直接执行 .py
            for name, argv in (
                ("qishui.login_command", get_provider("qishui").login_command(paths)[0]),
                ("fanqie.login_command", get_provider("fanqie").login_command(paths)[0]),
                ("fanqie.fetch_command", get_provider("fanqie").fetch_command(paths)[0]),
            ):
                with self.subTest(command=name):
                    self.assertFalse(argv[0].lower().endswith(".py"))
                    self.assertTrue(argv[1].lower().endswith(".js"))

    def test_status_calls_use_interpreter_plus_script(self):
        with tempfile.TemporaryDirectory(prefix="mw_argv_status_") as tmp:
            paths = AppPaths(tmp)
            for pid, module in (("migu", migu), ("tencent", tencent)):
                with self.subTest(provider=pid):
                    captured = []

                    async def fake_run(argv, **kwargs):
                        captured.append(argv)
                        return ProcessResult(returncode=0, stdout="", stderr="")

                    with patch.object(module, "run_command", side_effect=fake_run):
                        asyncio.run(get_provider(pid).status(paths))
                    self.assertEqual(len(captured), 1)
                    _assert_interpreter_plus_script(self, captured[0], paths)

    def test_frozen_mode_uses_portable_python_and_runpy_bootstrap(self):
        """打包态：argv[0]=便携 Python，argv[1]=-c，bootstrap 注入脚本目录并 runpy.run_path。"""
        with tempfile.TemporaryDirectory(prefix="mw_argv_frozen_") as tmp:
            paths = AppPaths(tmp)
            fake_python = os.path.join(tmp, "python.exe")
            with open(fake_python, "wb") as fh:
                fh.write(b"")
            with patch("sys.frozen", True, create=True), \
                 patch.object(AppPaths, "python_exe", return_value=fake_python):
                commands = []
                for pid in ("migu", "tencent"):
                    provider = get_provider(pid)
                    commands.append((f"{pid}.login_command", provider.login_command(paths)[0]))
                    commands.append((f"{pid}.fetch_command", provider.fetch_command(paths)[0]))
                commands.append(("qishui.fetch_command", get_provider("qishui").fetch_command(paths)[0]))
                commands.append(("tencent.import_browser_command",
                                 get_provider("tencent").import_browser_command(paths)[0]))
                for name, argv in commands:
                    with self.subTest(command=name):
                        self.assertEqual(argv[0], fake_python)
                        self.assertEqual(argv[1], "-c")
                        bootstrap = argv[2]
                        self.assertIn("sys.path.insert(0,", bootstrap)
                        self.assertIn("runpy.run_path(", bootstrap)
                        self.assertIn("run_name='__main__'", bootstrap)
                        self.assertIn(".py'", bootstrap)
                        self.assertTrue(any(a.endswith(("status", "login", "collect", "import-browser"))
                                            for a in argv[3:]))

    def test_portable_python_bootstrap_executes_script_cleanly(self):
        """真实便携 Python（带 python313._pth 隔离模式）+ runpy bootstrap 可执行脚本。"""
        portable = os.path.join(PROJECT, "runtime", "python",
                                "python.exe" if os.name == "nt" else "python")
        if not os.path.isfile(portable):
            self.skipTest("便携 Python 运行时不可用")
        with tempfile.TemporaryDirectory(prefix="mw_argv_boot_") as tmp:
            script = os.path.join(tmp, "probe_script.py")
            with open(script, "w", encoding="utf-8") as fh:
                fh.write("import sys; print('MW_BOOT_OK', sys.argv[0], __file__)\n")
            bootstrap = (
                "import runpy, sys\n"
                f"sys.path.insert(0, {os.path.dirname(script)!r})\n"
                f"runpy.run_path({script!r}, run_name='__main__')\n"
            )
            result = asyncio.run(run_command([portable, "-c", bootstrap, "--probe=1"], timeout=15))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("MW_BOOT_OK", result.stdout)
            self.assertIn("probe_script.py", result.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
