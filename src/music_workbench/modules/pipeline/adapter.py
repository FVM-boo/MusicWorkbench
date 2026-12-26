# -*- coding: utf-8 -*-
"""出歌流水线模块适配层：把 python -m music_workbench.modules.pipeline 封装为异步调用。

CLI 零第三方依赖，使用工作台当前 Python 解释器即可；子命令参数由 API 层
校验后透传，均来自可信的 UI 操作，不接受任意 shell 字符串。
"""
from __future__ import annotations

import os
import sys
from typing import Callable

from ...config import AppPaths, load_settings
from ...core.process import ProcessResult, run_command
from ...core.process_env import child_env

OutputCallback = Callable[[str, str], None]

ALLOWED_COMMANDS = {
    "prepare", "archive", "verify", "stats", "ngram", "bridge", "daily"
}

MODULE_PACKAGE = "music_workbench.modules.pipeline"


def _src_root() -> str:
    # adapter.py 位于 src/music_workbench/modules/pipeline/
    # 上溯 4 级得到 src/
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))


async def run_async(
    command: str,
    args: list[str],
    paths: AppPaths,
    on_output: OutputCallback | None = None,
    handle_holder: list | None = None,
    timeout: float | None = None,
) -> ProcessResult:
    if command not in ALLOWED_COMMANDS:
        return ProcessResult(-1, "", f"不允许的命令：{command}")

    env = child_env()
    # 打包后流水线以顶层包 pipeline 运行，统一由 MUSIC_AUTO_ROOT 注入业务根
    try:
        settings = load_settings()
        module_root = settings.modules.get("pipeline")
        if module_root and module_root.data_root:
            env["MUSIC_AUTO_ROOT"] = module_root.data_root
    except (AttributeError, OSError):
        pass

    if getattr(sys, "frozen", False):
        # 冻结状态下 sys.executable 是 MusicWorkbench.exe，不能用作子进程解释器；
        # 随包便携 Python 以隔离模式运行（忽略 PYTHONPATH），需用 -c 注入模块路径。
        python_exe = paths.python_exe()
        pkg_root = os.path.dirname(paths.module("pipeline"))
        data_root = env.get("MUSIC_AUTO_ROOT") or paths.root
        bootstrap = (
            "import sys, os\n"
            f"sys.path.insert(0, {pkg_root!r})\n"
            f"os.environ.setdefault('MUSIC_AUTO_ROOT', {data_root!r})\n"
            "from pipeline.cli import main\n"
            "raise SystemExit(main())\n"
        )
        argv = [python_exe, "-c", bootstrap, command, *args]
    else:
        env["PYTHONPATH"] = (
            _src_root() + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        )
        argv = [sys.executable, "-m", MODULE_PACKAGE, command, *args]
    return await run_command(
        argv,
        cwd=paths.root,
        env=env,
        on_output=on_output,
        timeout=timeout,
        handle_holder=handle_holder,
    )
