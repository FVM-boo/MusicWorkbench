# -*- coding: utf-8 -*-
"""子进程统一封装：异步执行、超时、取消、实时输出回调。

三模块（node 采集 / python 流水线 / python 上传）都通过这里调度，
统一 stdin/stdout/stderr 处理、编码兜底与取消语义。
"""
from __future__ import annotations

import asyncio
import os
import sys

from .process_env import child_env
from dataclasses import dataclass, field
from typing import Any, Callable

# Windows 下隐藏子进程的控制台窗口
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


@dataclass
class ProcessResult:
    returncode: int
    stdout: str
    stderr: str
    cancelled: bool = False
    timed_out: bool = False
    # 逐平台采集结果（platform='all' 时填充；默认空列表，兼容旧构造）
    platform_results: list[dict[str, Any]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.cancelled and not self.timed_out


@dataclass
class ProcessHandle:
    """运行中进程句柄，支持取消。"""
    process: asyncio.subprocess.Process
    _cancelled: bool = False

    def cancel(self) -> None:
        if self.process.returncode is None:
            self._cancelled = True
            try:
                self.process.terminate()
            except ProcessLookupError:
                pass


OutputCallback = Callable[[str, str], None]  # (stream, line) -> None


def _decode(chunk: bytes) -> str:
    for enc in ("utf-8", "gbk", "cp936"):
        try:
            return chunk.decode(enc)
        except UnicodeDecodeError:
            continue
    return chunk.decode("utf-8", errors="replace")


async def run_command(
    argv: list[str],
    *,
    cwd: str | None = None,
    env: dict[str, str] | None = None,
    timeout: float | None = None,
    on_output: OutputCallback | None = None,
    handle_holder: list[ProcessHandle] | None = None,
) -> ProcessResult:
    """执行命令并收集输出。

    * on_output 每收到一行就回调（stream 为 'stdout'/'stderr'），用于实时日志。
    * handle_holder 传入一个空列表，可用于异步取消：handle_holder[0].cancel()。
    * timeout 超时后终止进程并标记 timed_out。
    """
    # 统一从干净环境出发，避免宿主/沙箱注入变量令便携 Python / Node 子进程异常退出
    full_env = child_env(env)
    kwargs: dict = dict(
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=cwd,
        env=full_env,
    )
    if os.name == "nt":
        kwargs["creationflags"] = CREATE_NO_WINDOW

    try:
        proc = await asyncio.create_subprocess_exec(*argv, **kwargs)
    except (OSError, ValueError) as exc:
        return ProcessResult(returncode=-1, stdout="", stderr=f"启动进程失败：{exc}")

    handle = ProcessHandle(proc)
    if handle_holder is not None:
        handle_holder.clear()
        handle_holder.append(handle)

    out_lines: list[str] = []
    err_lines: list[str] = []

    async def pump(stream: asyncio.StreamReader, name: str, sink: list[str]) -> None:
        while True:
            line = await stream.readline()
            if not line:
                break
            text = _decode(line).rstrip("\r\n")
            sink.append(text)
            if on_output:
                try:
                    on_output(name, text)
                except Exception:
                    pass

    pump_out = asyncio.create_task(pump(proc.stdout, "stdout", out_lines))
    pump_err = asyncio.create_task(pump(proc.stderr, "stderr", err_lines))

    timed_out = False
    try:
        if timeout is not None:
            await asyncio.wait_for(proc.wait(), timeout=timeout)
        else:
            await proc.wait()
    except asyncio.TimeoutError:
        timed_out = True
        try:
            proc.kill()
        except ProcessLookupError:
            pass
        await proc.wait()
    finally:
        await asyncio.gather(pump_out, pump_err, return_exceptions=True)

    return ProcessResult(
        returncode=proc.returncode if proc.returncode is not None else -1,
        stdout="\n".join(out_lines),
        stderr="\n".join(err_lines),
        cancelled=handle._cancelled,
        timed_out=timed_out,
    )


def python_exe() -> str:
    """返回当前 Python 解释器路径（用于调度同环境的子模块 CLI）。"""
    return sys.executable
