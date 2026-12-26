# -*- coding: utf-8 -*-
"""批量上传模块适配层：封装 upload_songs.py / login.py 的调度。

关键约束：
* 上传脚本依赖 playwright，优先用工作台自带 runtime/python/python.exe，
  本地 .venv 或用户配置的 Python 也可用；绝不回退外部便携版目录。
* edge-profile 登录态设备绑定，UPLOADER_HOME 指向业务根内 data/uploader，
  与工作台同目录复用登录态，不再依赖外部便携版目录。
"""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Callable

from ...config import AppPaths, load_settings
from ...core.process import ProcessResult, run_command

OutputCallback = Callable[[str, str], None]


def _uploader_home(paths: AppPaths) -> str:
    default = paths.uploader_data()
    settings = load_settings()
    module = settings.modules.get("uploader")
    custom = str((module.data_root if module else "") or "").strip()
    if custom and os.path.isdir(custom):
        # 自定义 data_root 必须已有上传配置或登录态，否则视为无效并回退内部默认
        if os.path.isfile(os.path.join(custom, "config.json")) or os.path.isdir(
            os.path.join(custom, "edge-profile")
        ):
            return custom
        print(f"[uploader] 自定义 data_root 缺少 config.json 或 edge-profile，已回退 {default}：{custom}")
    return default


def _python_exe(paths: AppPaths) -> str:
    settings = load_settings()
    configured = settings.runtime.python
    candidates = [
        configured if configured and os.path.isfile(configured) else "",
        paths.python_exe(),
        os.path.join(_uploader_home(paths), "runtime", "python", "python.exe"),
    ]
    for exe in candidates:
        if exe and os.path.isfile(exe):
            return exe
    return "python"


def _script(paths: AppPaths, name: str) -> str:
    return os.path.join(paths.uploader_src(), name)


def pause_flag_path(paths: AppPaths) -> str:
    """协作式挂起旗标路径（由工作台固定的 data 目录，不接受外部输入）。"""
    return os.path.join(paths.data(), "uploader_pause.flag")


def is_paused(paths: AppPaths) -> bool:
    return os.path.isfile(pause_flag_path(paths))


def set_paused(paths: AppPaths, paused: bool) -> bool:
    flag = pause_flag_path(paths)
    os.makedirs(os.path.dirname(flag), exist_ok=True)
    if paused:
        with open(flag, "w", encoding="utf-8") as fh:
            fh.write("paused\n")
    elif os.path.isfile(flag):
        os.remove(flag)
    return is_paused(paths)


def _child_env(paths: AppPaths) -> dict[str, str]:
    settings = load_settings()
    home = _uploader_home(paths)
    env: dict[str, str] = {
        "UPLOADER_HOME": home,
        "UPLOADER_PAUSE_FLAG": pause_flag_path(paths),
        "UPLOADER_WORKBENCH": "1",
    }
    cookie = settings.cookie_file
    # 未配置 cookie 时使用内部采集平台的登录态文件（不再回退外部路径）
    if not cookie:
        cookie = os.path.join(
            paths.collector_data(), "platforms", "fanqie", "config", "cookie.txt"
        )
    if cookie and os.path.isfile(cookie):
        env["UPLOADER_COOKIE"] = cookie
    # 与作品库 / 总览 / /media 共用唯一导出根口径
    from ...core.library_ops import exports_root as resolve_exports_root
    env["UPLOADER_EXPORTS_ROOT"] = os.path.abspath(resolve_exports_root(paths))
    pace = settings.pace
    env["UPLOADER_ACTION_DELAY_MIN"] = str(pace.action_delay_min)
    env["UPLOADER_ACTION_DELAY_MAX"] = str(pace.action_delay_max)
    env["UPLOADER_SONG_INTERVAL_MIN"] = str(pace.song_interval_min)
    env["UPLOADER_SONG_INTERVAL_MAX"] = str(pace.song_interval_max)
    return env


async def list_songs(
    paths: AppPaths,
    folder: str | None = None,
    on_output: OutputCallback | None = None,
) -> ProcessResult:
    """预演：列出识别到的歌曲，不上传、不启动浏览器。"""
    argv = [_python_exe(paths), _script(paths, "upload_songs.py")]
    if folder:
        argv.append(folder)
    argv.append("--list")
    return await run_command(
        argv, cwd=_uploader_home(paths), env=_child_env(paths), on_output=on_output
    )


def parse_song_list(stdout: str) -> list[dict]:
    """解析 --list 输出中的「01. 歌名」行，按原始顺序返回。"""
    import re
    items = []
    for line in stdout.splitlines():
        # Logger 输出带 [HH:MM:SS] 前缀
        m = re.match(r"^(?:\[[\d:]+\]\s*)?(\d{2,})\.\s+(.+?)\s*$", line)
        if m:
            items.append({"seq": int(m.group(1)), "title": m.group(2)})
    return items


async def list_songs_sync(paths: AppPaths, folder: str | None = None) -> list[dict]:
    """同步列出歌曲名（供页面直接渲染，不走任务队列）。"""
    result = await list_songs(paths, folder)
    if not result.ok:
        raise RuntimeError(result.stderr.strip() or "列出歌曲失败")
    return parse_song_list(result.stdout)


async def upload(
    paths: AppPaths,
    folder: str | None = None,
    *,
    start: int | None = None,
    count: int | None = None,
    test: int | None = None,
    range_: str | None = None,
    next_step: bool = False,
    on_output: OutputCallback | None = None,
    timeout: float | None = None,
    handle_holder: list | None = None,
) -> ProcessResult:
    """执行批量填表上传。默认只填表、不提交，需人工核对。"""
    argv = [_python_exe(paths), _script(paths, "upload_songs.py")]
    if folder:
        argv.append(folder)
    if test is not None:
        argv += ["--test", str(test)]
    if range_:
        argv += ["--range", range_]
    if start is not None:
        argv += ["--start", str(start)]
    if count is not None:
        argv += ["--count", str(count)]
    if next_step:
        argv.append("--next")
    return await run_command(
        argv,
        cwd=_uploader_home(paths),
        env=_child_env(paths),
        on_output=on_output,
        timeout=timeout,
        handle_holder=handle_holder,
    )


async def login(
    paths: AppPaths,
    switch: bool = False,
    on_output: OutputCallback | None = None,
    timeout: float | None = 700,
    handle_holder: list | None = None,
) -> ProcessResult:
    """登录 / 换账号（有头浏览器，需人工验证码）。"""
    argv = [_python_exe(paths), _script(paths, "login.py")]
    if switch:
        argv.append("--switch")
    return await run_command(
        argv,
        cwd=_uploader_home(paths),
        env=_child_env(paths),
        on_output=on_output,
        timeout=timeout,
        handle_holder=handle_holder,
    )


def list_export_folders(paths: AppPaths) -> list[dict]:
    """列出可作为上传素材的导出日期目录与创作成品批次。"""
    env = _child_env(paths)
    root = env.get("UPLOADER_EXPORTS_ROOT", "")
    if not root or not os.path.isdir(root):
        return []
    items = []
    for name in sorted(os.listdir(root), reverse=True):
        full = os.path.join(root, name)
        if not os.path.isdir(full):
            continue
        songs = os.path.join(full, "songs")
        alt = os.path.join(full, "音频")
        if os.path.isdir(songs) or os.path.isdir(alt):
            items.append({"name": name, "path": full})
    # 创作模块成品：<exports_root>/creator/<批次>/songs，走同样的上传流程
    creator_root = os.path.join(root, "creator")
    if os.path.isdir(creator_root):
        for name in sorted(os.listdir(creator_root), reverse=True):
            full = os.path.join(creator_root, name)
            if os.path.isdir(full) and (
                os.path.isdir(os.path.join(full, "songs"))
                or os.path.isdir(os.path.join(full, "音频"))
            ):
                items.append({"name": f"创作·{name}", "path": full})
    return items
