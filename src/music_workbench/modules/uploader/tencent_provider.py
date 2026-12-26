# -*- coding: utf-8 -*-
"""腾讯音乐人上传 Provider：工作台协议适配与配置读写。

关键约束：
* 与腾讯采集/登录统一使用 <业务根>/data/auth/tencent/profile，复用 ProfileLock 互斥；
  绝不复制系统浏览器 profile。
* 工作台模式永不点「下一步」/提交，绝不调用 input()；未登录输出明确标记并快速失败。
* 子进程日志经脱敏后回传，签名播放链接/Token/Cookie 不进入日志与接口响应。
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Callable

from ...config import AppPaths, bundle_dir
from ...core.process import ProcessResult, run_command
from ..collector.providers.base import (
    ProfileConflict,
    ProfileLock,
    profile_locks,
    sanitize_output,
)
from ..collector.providers.tencent import tencent_auth_file, tencent_profile_dir
from . import adapter as fanqie_adapter

OutputCallback = Callable[[str, str], None]

AUTO_UPLOAD = str(bundle_dir() / "modules" / "uploader" / "tencent" / "auto_upload.py")
TME_STATS = str(bundle_dir() / "modules" / "collector" / "py" / "tme_stats.py")

CAPABILITIES = {
    "supports_start_count_range": False,
    "supports_pause": True,
    "supports_next_step": False,
    "supports_background": True,
    "needs_album_fields": True,
    "supports_creator_library": True,
    "supports_test": True,
    "timeout": 1800.0,
}

RE_BROWSER_HWND = re.compile(r"=== 浏览器窗口句柄：(\d+) ===")
RE_SONG_START = re.compile(r"=== 歌曲 (\d+)：(.+?) ===")
RE_SONG_DONE = re.compile(r"=== 歌曲 (\d+) 填写完成 ✓ ===")
RE_SONG_DELETED = re.compile(r"=== 歌曲 (\d+) 已删除（敏感词）：(.+?) ===")
RE_ALL_DONE = re.compile(r"=== 上传填写全部完成 ===")
RE_NOT_LOGGED_IN = re.compile(r"=== 腾讯上传未登录，请在【设置】页登录腾讯后重试 ===")
RE_PAUSED = re.compile(r"=== 已挂起，等待继续 ===")
RE_RESUMED = re.compile(r"=== 已继续上传 ===")


def home(paths: AppPaths) -> str:
    """腾讯上传运行数据根：<业务根>/data/uploader/tencent。"""
    return os.path.join(paths.uploader_data(), "tencent")


def config_path(paths: AppPaths) -> str:
    return os.path.join(home(paths), "config.json")


def profile(paths: AppPaths) -> str:
    """与腾讯采集/登录统一内部 profile。"""
    return tencent_profile_dir(paths)


def capabilities() -> dict[str, Any]:
    return dict(CAPABILITIES)


def default_config() -> dict[str, Any]:
    """专辑/歌曲字段全部来源于 <home>/config.json，来源可追溯。"""
    return {
        "album": {
            "name": "",
            "type": "EP/Single",
            "genre": "流行",
            "language": "auto",
            "intro": "本专辑收录了本批次上传的AI音乐作品，均由AI生成工具创作完成。",
        },
        "song": {
            "language": "auto",
            "genre": "流行",
            "version": "完整版",
            "ai_music": "是",
            "ai_tool": "汽水妙响",
        },
        "delete_sensitive": True,
        "test_count": 0,
        "allow_next_step": False,
        "click_next_step": False,
        "use_system_browser": False,
    }


def get_config(paths: AppPaths) -> dict[str, Any]:
    path = config_path(paths)
    data: dict[str, Any] = {}
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8-sig") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                data = loaded
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            data = {}
    merged = default_config()
    for key, val in data.items():
        if isinstance(val, dict) and isinstance(merged.get(key), dict):
            merged[key].update(val)
        else:
            merged[key] = val
    # 工作台硬约束：永不自动点下一步、永不复用系统浏览器 profile
    merged["allow_next_step"] = False
    merged["click_next_step"] = False
    merged["use_system_browser"] = False
    return merged


def save_config(paths: AppPaths, patch: dict[str, Any]) -> dict[str, Any]:
    """备份后原子写 config.json；禁止自动提交相关字段。"""
    cfg = get_config(paths)
    blocked = {"allow_next_step", "click_next_step", "use_system_browser"}
    simple_map = {
        "album_name": ("album", "name"),
        "album_type": ("album", "type"),
        "album_genre": ("album", "genre"),
        "album_language": ("album", "language"),
        "song_language": ("song", "language"),
        "song_genre": ("song", "genre"),
        "song_version": ("song", "version"),
        "ai_music": ("song", "ai_music"),
        "ai_tool": ("song", "ai_tool"),
    }
    for key, value in (patch or {}).items():
        if key in blocked:
            continue
        if key in simple_map:
            parent, child = simple_map[key]
            if key == "ai_music":
                value = "是" if str(value).strip().lower() in ("是", "true", "1", "yes") else "否"
            cfg.setdefault(parent, {})[child] = value
        elif key in ("delete_sensitive", "test_count"):
            cfg[key] = bool(value) if key == "delete_sensitive" else max(0, int(value or 0))
        elif key in ("album", "song") and isinstance(value, dict):
            cfg.setdefault(key, {}).update(value)
    cfg["allow_next_step"] = False
    cfg["click_next_step"] = False
    cfg["use_system_browser"] = False

    path = config_path(paths)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.isfile(path):
        try:
            with open(path, "rb") as src, open(path + ".bak", "wb") as bak:
                bak.write(src.read())
        except OSError:
            pass
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, path)
    return cfg


def parse_upload_line(line: str) -> dict[str, Any] | None:
    """解析工作台协议标记，返回结构化事件；普通日志返回 None。"""
    text = str(line or "")
    m = RE_BROWSER_HWND.search(text)
    if m:
        return {"kind": "browser_hwnd", "hwnd": int(m.group(1))}
    m = RE_SONG_START.search(text)
    if m:
        return {"kind": "song_start", "seq": int(m.group(1)), "title": m.group(2).strip()}
    m = RE_SONG_DONE.search(text)
    if m:
        return {"kind": "song_done", "seq": int(m.group(1))}
    m = RE_SONG_DELETED.search(text)
    if m:
        return {"kind": "song_deleted", "seq": int(m.group(1)), "reason": m.group(2).strip()}
    if RE_ALL_DONE.search(text):
        return {"kind": "all_done"}
    if RE_NOT_LOGGED_IN.search(text):
        return {"kind": "not_logged_in"}
    if RE_PAUSED.search(text):
        return {"kind": "paused"}
    if RE_RESUMED.search(text):
        return {"kind": "resumed"}
    return None


def _env(paths: AppPaths) -> dict[str, str]:
    env = {
        "TME_UPLOADER_HOME": home(paths),
        "TME_UPLOADER_WORKBENCH": "1",
        "UPLOADER_HOME": home(paths),
        "UPLOADER_PAUSE_FLAG": fanqie_adapter.pause_flag_path(paths),
        "UPLOADER_WORKBENCH": "1",
        "MUSIC_WORKBENCH_ROOT": paths.root,
        "TME_PROFILE_DIR": profile(paths),
        "PYTHONIOENCODING": "utf-8",
    }
    return env


def _safe_emit(on_output: OutputCallback | None) -> OutputCallback | None:
    if on_output is None:
        return None
    def wrapped(stream: str, line: str) -> None:
        on_output(stream, sanitize_output(line))
    return wrapped


def _slice(items: list[dict], start: int | None, count: int | None, test: int | None) -> list[dict]:
    out = items[max(1, int(start or 1)) - 1:]
    if test and test > 0:
        out = out[: int(test)]
    elif count and count > 0:
        out = out[: int(count)]
    return out


async def list_songs(
    paths: AppPaths,
    folder: str | None = None,
    start: int | None = None,
    count: int | None = None,
    test: int | None = None,
    on_output: OutputCallback | None = None,
) -> ProcessResult:
    """调用 auto_upload.py --list-json，与上传共用 scan_songs/explorer_sort。"""
    argv = [fanqie_adapter._python_exe(paths), AUTO_UPLOAD]
    if folder:
        argv += ["--folder", folder]
    argv += ["--home", home(paths), "--workbench", "--list-json"]
    return await run_command(
        argv,
        cwd=home(paths) if os.path.isdir(home(paths)) else paths.root,
        env=_env(paths),
        on_output=_safe_emit(on_output),
    )


def parse_song_list(stdout: str, start: int | None = None,
                    count: int | None = None, test: int | None = None) -> list[dict]:
    """解析 --list-json；兼容 SONGS_JSON: 前缀行。"""
    text = str(stdout or "").strip()
    for line in reversed(text.splitlines()):
        candidate = line.strip()
        if candidate.startswith("SONGS_JSON:"):
            candidate = candidate.split("SONGS_JSON:", 1)[1].strip()
        try:
            data = json.loads(candidate)
        except (json.JSONDecodeError, ValueError):
            continue
        if isinstance(data, dict) and isinstance(data.get("songs"), list):
            return _slice(data["songs"], start, count, test)
    raise RuntimeError("无法解析腾讯歌曲清单 JSON")


async def list_songs_sync(
    paths: AppPaths,
    folder: str | None = None,
    start: int | None = None,
    count: int | None = None,
    test: int | None = None,
) -> list[dict]:
    result = await list_songs(paths, folder, start, count, test)
    if not result.ok:
        raise RuntimeError(result.stderr.strip() or "列出腾讯歌曲失败")
    return parse_song_list(result.stdout, start, count, test)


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
    """启动腾讯上传子进程；复用 ProfileLock 与统一 profile。"""
    owner = "upload:tencent"
    try:
        profile_locks.acquire(profile(paths), owner)
    except ProfileConflict as exc:
        return ProcessResult(returncode=409, stdout="", stderr=str(exc))
    argv = [fanqie_adapter._python_exe(paths), AUTO_UPLOAD]
    if folder:
        argv += ["--folder", folder]
    argv += ["--home", home(paths), "--workbench", "--no-next-step"]
    if start is not None:
        argv += ["--start", str(start)]
    if count is not None:
        argv += ["--count", str(count)]
    if test is not None:
        argv += ["--limit", str(test)]
    try:
        return await run_command(
            argv,
            cwd=home(paths) if os.path.isdir(home(paths)) else paths.root,
            env=_env(paths),
            on_output=_safe_emit(on_output),
            timeout=float(timeout or CAPABILITIES["timeout"]),
            handle_holder=handle_holder,
        )
    finally:
        profile_locks.release(profile(paths), owner)


async def login(
    paths: AppPaths,
    switch: bool = False,
    on_output: OutputCallback | None = None,
    timeout: float | None = 360,
    handle_holder: list | None = None,
) -> ProcessResult:
    """腾讯统一 profile 登录（与采集共用 tme_stats.py login）。"""
    owner = "upload-login:tencent"
    try:
        profile_locks.acquire(profile(paths), owner)
    except ProfileConflict as exc:
        return ProcessResult(returncode=409, stdout="", stderr=str(exc))
    argv = [
        fanqie_adapter._python_exe(paths), TME_STATS,
        "--home", os.path.join(paths.collector_data(), "platforms", "tencent"),
        "--auth-file", tencent_auth_file(paths),
        "--profile-dir", profile(paths),
        "login", "--timeout", "300",
    ]
    try:
        return await run_command(
            argv,
            cwd=paths.root,
            env=_env(paths),
            on_output=_safe_emit(on_output),
            timeout=float(timeout or 360),
            handle_holder=handle_holder,
        )
    finally:
        profile_locks.release(profile(paths), owner)
