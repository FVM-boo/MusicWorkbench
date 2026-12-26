# -*- coding: utf-8 -*-
"""在工作台进程内调用各 CLI ``main(argv)`` 并捕获输出。

现有子命令统一用 ``print`` 输出、用 ``SystemExit`` 表达参数/阻断退出，
这里把它们转成结构化结果，避免为每个子命令起子进程（PyInstaller 打包后
也没有独立 ``python -m`` 解释器）。
"""
from __future__ import annotations

import contextlib
import io
import traceback
from typing import Callable, Sequence


def invoke(main_fn: Callable, argv: Sequence[str] | None = None) -> dict:
    stdout = io.StringIO()
    stderr = io.StringIO()
    code = 0

    try:
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            ret = main_fn(list(argv) if argv is not None else [])
        code = int(ret or 0)
    except SystemExit as exc:
        # raise SystemExit("消息") 时消息不会被 print，需要在这里收进 stderr。
        if isinstance(exc.code, str):
            stderr.write(exc.code + "\n")
            code = 1
        elif exc.code is None:
            code = 0
        else:
            try:
                code = int(exc.code)
            except (TypeError, ValueError):
                code = 1
    except Exception:  # noqa: BLE001 - 工作台需把完整异常展示在日志面板
        stderr.write(traceback.format_exc())
        code = 1

    out_text = stdout.getvalue()
    err_text = stderr.getvalue()
    return {
        "code": code,
        "ok": code == 0,
        "stdout": out_text,
        "stderr": err_text,
        "output": out_text + (("\n" + err_text) if err_text else ""),
    }
