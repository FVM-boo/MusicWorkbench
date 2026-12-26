# -*- coding: utf-8 -*-
"""数据采集模块适配层：按平台分发到 Provider，兼容既有 Node 采集接口。"""
from __future__ import annotations

import csv
import json
import os
from typing import Callable

from ...config import AppPaths, load_settings
from ...core.process import ProcessResult, run_command
from .providers import FETCH_ORDER, UNSUPPORTED_FETCH, get_provider

OutputCallback = Callable[[str, str], None]


def _node_exe(paths: AppPaths) -> str:
    settings = load_settings()
    configured = settings.runtime.node
    exe = configured if configured and os.path.isfile(configured) else paths.node_exe()
    if os.path.isfile(exe):
        return exe
    # 兜底：只使用系统 PATH 中的 node，不回退任何外部项目目录
    return "node"


def _cli_path(paths: AppPaths) -> str:
    return os.path.join(paths.collector_src(), "scripts", "cli.js")


def _child_env(paths: AppPaths) -> dict[str, str]:
    """子进程环境：始终指向内部平台数据目录，目录缺失时明确报错/空态。

    绝不回退包内 modules/collector/platforms 样例数据。
    """
    settings = load_settings()
    module = settings.modules.get("collector")
    platforms_dir = ""
    if module and module.data_root:
        candidate = os.path.join(module.data_root, "platforms")
        if os.path.isdir(candidate):
            platforms_dir = candidate
    if not platforms_dir:
        data_root = getattr(paths, "collector_data", None)
        if callable(data_root):
            data_root = data_root()
        if not data_root:
            data_root = os.path.join(getattr(paths, "root", ""), "data", "collector")
        platforms_dir = os.path.join(data_root, "platforms")
    return {"COLLECTOR_PLATFORMS_DIR": platforms_dir}


async def list_platforms(
    paths: AppPaths,
    on_output: OutputCallback | None = None,
) -> ProcessResult:
    return await run_command(
        [_node_exe(paths), _cli_path(paths), "list"],
        cwd=os.path.dirname(os.path.dirname(_cli_path(paths))),
        env=_child_env(paths),
        on_output=on_output,
    )


async def _node_fetch(
    paths: AppPaths,
    platform: str,
    on_output: OutputCallback | None = None,
    timeout: float | None = 300,
    handle_holder: list | None = None,
) -> ProcessResult:
    return await run_command(
        [_node_exe(paths), _cli_path(paths), "fetch", platform],
        cwd=os.path.dirname(os.path.dirname(_cli_path(paths))),
        env=_child_env(paths),
        on_output=on_output,
        timeout=timeout,
        handle_holder=handle_holder,
    )


async def _node_login(
    paths: AppPaths,
    platform: str = "fanqie",
    on_output: OutputCallback | None = None,
    timeout: float | None = 600,
    handle_holder: list | None = None,
) -> ProcessResult:
    return await run_command(
        [_node_exe(paths), _cli_path(paths), "login", platform],
        cwd=os.path.dirname(os.path.dirname(_cli_path(paths))),
        env=_child_env(paths),
        on_output=on_output,
        timeout=timeout,
        handle_holder=handle_holder,
    )


async def fetch(
    paths: AppPaths,
    platform: str = "all",
    on_output: OutputCallback | None = None,
    timeout: float | None = None,
    handle_holder: list | None = None,
) -> ProcessResult:
    """按平台分发采集；platform='all' 依次执行，单平台失败记录错误但继续。"""
    platform = str(platform or "all").strip().lower()
    if platform == "all":
        outs, errs, codes = [], [], []
        platform_results: list[dict] = []
        for pid in FETCH_ORDER:
            provider = get_provider(pid)
            if provider is None:
                continue
            if on_output:
                on_output("stdout", f"=== 平台 {provider.label} 开始采集 ===")
            res = await fetch(paths, pid, on_output=on_output, timeout=timeout, handle_holder=handle_holder)
            outs.append(f"[{provider.label}] {res.stdout}".strip())
            if not res.ok:
                errs.append(f"[{provider.label}] {res.stderr or res.stdout or '采集失败'}".strip())
                if on_output:
                    on_output("stderr", errs[-1])
            codes.append(res.returncode)
            platform_results.append({
                "platform": pid,
                "label": provider.label,
                "ok": res.ok,
                "returncode": res.returncode,
                "stdout": res.stdout,
                "stderr": res.stderr,
            })
        summary_lines = ["=== 逐平台结果 ==="]
        for item in platform_results:
            state = "成功" if item["ok"] else "失败"
            line = f"[{item['label']}] {state}" + (f"：{item['stderr']}" if item["stderr"] else "")
            summary_lines.append(line)
            if on_output:
                on_output("stdout" if item["ok"] else "stderr", line)
        if on_output:
            on_output("stdout", summary_lines[0])
        outs.extend(summary_lines)
        return ProcessResult(
            returncode=0 if any(c == 0 for c in codes) else 1,
            stdout="\n".join(outs),
            stderr="\n".join(errs),
            platform_results=platform_results,
        )
    if platform in UNSUPPORTED_FETCH:
        return ProcessResult(returncode=1, stdout="", stderr=UNSUPPORTED_FETCH[platform])
    provider = get_provider(platform)
    if provider is None:
        return ProcessResult(returncode=1, stdout="", stderr=f"未知采集平台：{platform}")
    return await provider.fetch(
        paths, on_output=on_output, handle_holder=handle_holder, timeout=timeout
    )


async def login(
    paths: AppPaths,
    platform: str = "fanqie",
    on_output: OutputCallback | None = None,
    timeout: float | None = None,
    handle_holder: list | None = None,
) -> ProcessResult:
    """按平台分发登录；番茄保持 Node 路径不变。"""
    platform = str(platform or "fanqie").strip().lower()
    provider = get_provider(platform)
    if provider is None:
        return ProcessResult(returncode=1, stdout="", stderr=f"未知登录平台：{platform}")
    return await provider.login(
        paths, on_output=on_output, handle_holder=handle_holder, timeout=timeout
    )


def read_report_headers(paths: AppPaths) -> list[str]:
    """从注册表读取已接入平台 ID 列表。"""
    env = _child_env(paths)
    platforms_dir = env.get("COLLECTOR_PLATFORMS_DIR")
    registry = os.path.join(platforms_dir, "registry.json")
    try:
        with open(registry, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return list(data.get("platforms", []))
    except (OSError, json.JSONDecodeError):
        return []


def read_works_status(paths: AppPaths, platform: str = "fanqie") -> dict:
    """读取平台作品状态统计；番茄保持原口径，Python 平台走 Provider。"""
    provider = get_provider(platform)
    if provider is not None and platform != "fanqie":
        return provider.works_status(paths)
    env = _child_env(paths)
    platforms_dir = env.get("COLLECTOR_PLATFORMS_DIR")
    status_file = os.path.join(platforms_dir, platform, "data", "works_status.json")
    empty = {"platform": platform, "updated_at": "", "all": 0, "待授权": 0,
             "已上架": 0, "未通过": 0, "已下架": 0, "审核中": 0}
    if not os.path.isfile(status_file):
        return empty
    try:
        with open(status_file, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return empty
    return {"platform": platform, **data}


def read_report(paths: AppPaths, platform: str = "fanqie") -> list[dict]:
    """读取平台汇总报表 CSV，返回字典列表（供看板使用）。"""
    provider = get_provider(platform)
    if provider is not None and platform != "fanqie":
        return provider.report(paths)["rows"]
    env = _child_env(paths)
    platforms_dir = env.get("COLLECTOR_PLATFORMS_DIR")
    report = os.path.join(platforms_dir, platform, "data", "report.csv")
    if not os.path.isfile(report):
        return []
    with open(report, "r", encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def read_report_columns(paths: AppPaths, platform: str = "fanqie") -> list[str]:
    """读取平台报表列名；番茄保持既有列名，新平台返回归一化列名。"""
    provider = get_provider(platform)
    if provider is not None and platform != "fanqie":
        return provider.report(paths)["columns"]
    env = _child_env(paths)
    platforms_dir = env.get("COLLECTOR_PLATFORMS_DIR")
    report = os.path.join(platforms_dir, platform, "data", "report.csv")
    if not os.path.isfile(report):
        return []
    try:
        with open(report, "r", encoding="utf-8-sig", newline="") as fh:
            return next(csv.reader(fh), [])
    except (OSError, csv.Error, StopIteration):
        return []
