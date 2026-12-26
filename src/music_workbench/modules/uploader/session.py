# -*- coding: utf-8 -*-
"""上传会话探测与进度同步（纯标准库，不派生子进程、不关闭浏览器）。

工作台重启后，上传子进程可能仍在孤儿状态运行或停留在 keep_open 等待人工核对。
本模块通过 ``session.json``（新脚本实时写入）与旧 ``result_*.json`` / ``upload_*.log``
（兼容历史孤儿）还原会话状态，供前端一键重连，绝不 kill 原进程或关闭浏览器。
"""
from __future__ import annotations

import ctypes
import glob
import json
import os
import re
import time
from datetime import datetime
from typing import Any

from ...config import AppPaths
from . import adapter

STILL_ACTIVE = 259
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_VM_READ = 0x0010


def pid_alive(pid: int | str | None) -> bool:
    """判断 PID 是否存活；仅用 ctypes，不派生子进程、不受宿主沙箱限制。"""
    try:
        value = int(pid or 0)
    except (TypeError, ValueError):
        return False
    if value <= 0:
        return False
    if os.name != "nt":
        try:
            os.kill(value, 0)
            return True
        except OSError:
            return False
    try:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, value)
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            if kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return code.value == STILL_ACTIVE
            return True
        finally:
            kernel32.CloseHandle(handle)
    except Exception:  # noqa: BLE001
        return False


# --------------------------------------------------------------------------- #
# 仅用 ctypes 枚举进程命令行（用于兼容无 session.json 的历史孤儿）
# --------------------------------------------------------------------------- #
class _PROCESS_BASIC_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("Reserved1", ctypes.c_void_p),
        ("PebBaseAddress", ctypes.c_void_p),
        ("Reserved2", ctypes.c_void_p * 2),
        ("UniqueProcessId", ctypes.c_void_p),
        ("InheritedFromUniqueProcessId", ctypes.c_void_p),
    ]


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", ctypes.c_ulong),
        ("cntUsage", ctypes.c_ulong),
        ("th32ProcessID", ctypes.c_ulong),
        ("th32DefaultHeapID", ctypes.c_void_p),
        ("th32ModuleID", ctypes.c_ulong),
        ("cntThreads", ctypes.c_ulong),
        ("th32ParentProcessID", ctypes.c_ulong),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", ctypes.c_ulong),
        ("szExeFile", ctypes.c_wchar * 260),
    ]


class _UNICODE_STRING(ctypes.Structure):
    _fields_ = [
        ("Length", ctypes.c_ushort),
        ("MaximumLength", ctypes.c_ushort),
        ("Buffer", ctypes.c_void_p),
    ]


def _read_mem(kernel32, handle: int, address: int, size: int) -> bytes | None:
    if not address:
        return None
    buf = ctypes.create_string_buffer(size)
    read = ctypes.c_size_t()
    kernel32.ReadProcessMemory.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t),
    ]
    if not kernel32.ReadProcessMemory(handle, ctypes.c_void_p(address), buf, size, ctypes.byref(read)):
        return None
    return buf.raw[: read.value]


def _cmdline_of(handle: int, peb_address: int) -> str:
    try:
        kernel32 = ctypes.windll.kernel32
        ptr = ctypes.c_void_p()
        if not _read_mem(kernel32, handle, peb_address + 0x20, 8):
            return ""
        ptr.value = int.from_bytes(_read_mem(kernel32, handle, peb_address + 0x20, 8) or b"", "little")
        params_addr = ptr.value  # RTL_USER_PROCESS_PARAMETERS
        us_raw = _read_mem(kernel32, handle, params_addr + 0x70, ctypes.sizeof(_UNICODE_STRING))
        if not us_raw:
            return ""
        us = _UNICODE_STRING.from_buffer_copy(us_raw)
        raw = _read_mem(kernel32, handle, us.Buffer or 0, us.Length)
        return (raw or b"").decode("utf-16-le", errors="replace") if raw else ""
    except Exception:  # noqa: BLE001
        return ""


def _iter_processes() -> list[tuple[int, str, str]]:
    """返回 [(pid, 进程名, 命令行)]；只读内存，不创建任何新进程。"""
    if os.name != "nt":
        return []
    out: list[tuple[int, str, str]] = []
    try:
        kernel32 = ctypes.windll.kernel32
        ntdll = ctypes.windll.ntdll
        ntdll.NtQueryInformationProcess.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p,
            ctypes.c_ulong, ctypes.c_void_p,
        ]
        snap = kernel32.CreateToolhelp32Snapshot(0x2, 0)
        if snap == -1:
            return out
        try:
            entry = _PROCESSENTRY32W()
            entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
            ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
            while ok:
                pid = int(entry.th32ProcessID)
                name = str(entry.szExeFile)
                cmdline = ""
                handle = kernel32.OpenProcess(
                    PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, False, pid
                )
                if handle:
                    try:
                        pbi = _PROCESS_BASIC_INFORMATION()
                        st = ntdll.NtQueryInformationProcess(
                            handle, 0, ctypes.byref(pbi), ctypes.sizeof(pbi), None
                        )
                        if st == 0 and pbi.PebBaseAddress:
                            cmdline = _cmdline_of(handle, pbi.PebBaseAddress)
                    finally:
                        kernel32.CloseHandle(handle)
                out.append((pid, name, cmdline))
                ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
        finally:
            kernel32.CloseHandle(snap)
    except Exception:  # noqa: BLE001
        pass
    return out


def _find_uploader_pid(home: str) -> int:
    """从进程列表中定位仍在运行的 upload_songs.py 进程。"""
    fallback = 0
    home_lower = os.path.normcase(os.path.abspath(home or ""))
    for pid, name, cmdline in _iter_processes():
        if name.lower() not in ("python.exe", "pythonw.exe"):
            continue
        if "upload_songs.py" not in cmdline:
            continue
        if home_lower in os.path.normcase(cmdline):
            return pid
        fallback = fallback or pid
    return fallback


def _edge_browser_open(home: str) -> bool:
    """检查使用同一 edge-profile 的浏览器进程是否仍开着。"""
    if not home:
        return False
    marker = os.path.normcase(os.path.join(os.path.basename(home.rstrip("\\/")), "edge-profile"))
    for _, name, cmdline in _iter_processes():
        if name.lower() in ("msedge.exe", "chrome.exe") and marker in os.path.normcase(cmdline):
            return True
    return False


# --------------------------------------------------------------------------- #
# 会话读取与进度同步
# --------------------------------------------------------------------------- #
def _read_json(path: str):
    if not path or not os.path.isfile(path):
        return None
    for _ in range(3):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                return json.loads(fh.read())
        except (OSError, ValueError):
            time.sleep(0.02)
    return None


def _normalize_results(raw: Any) -> list[dict]:
    if not isinstance(raw, list):
        return []
    out: list[dict] = []
    for item in raw:
        if not isinstance(item, dict) or not item.get("title"):
            continue
        out.append({"title": str(item["title"]), "ok": bool(item.get("ok"))})
    return out


def _read_lines(path: str) -> list[str]:
    if not path or not os.path.isfile(path):
        return []
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read().splitlines()
    except OSError:
        return []


def detect_session(home: str) -> dict:
    """优先读 session.json；无则兼容旧 result_*.json + upload_*.log 推断。"""
    info: dict[str, Any] = {
        "pid": 0, "folder": "", "total": 0, "start": 1, "end": 0,
        "done": 0, "current_title": "", "results": [], "status": "",
        "log_file": "", "started_at": "", "updated_at": "", "workbench": False,
        "message": "", "source": "",
    }
    data = _read_json(os.path.join(home, "session.json"))
    if isinstance(data, dict):
        for key in ("pid", "folder", "total", "start", "end", "done", "current_title",
                    "status", "log_file", "started_at", "updated_at", "workbench", "message"):
            if key in data:
                info[key] = data.get(key) or info[key]
        info["results"] = _normalize_results(data.get("results"))
        info["source"] = "session.json"
        return info

    logs_dir = os.path.join(home, "logs")
    if not os.path.isdir(logs_dir):
        return info
    results = sorted(glob.glob(os.path.join(logs_dir, "result_*.json")),
                     key=os.path.getmtime, reverse=True)
    if not results:
        return info
    latest = results[0]
    info["results"] = _normalize_results(_read_json(latest))
    if not info["results"]:
        return info
    info["source"] = "legacy-result"
    info["updated_at"] = datetime.fromtimestamp(os.path.getmtime(latest)).strftime("%Y-%m-%d %H:%M:%S")
    stem = os.path.basename(latest)[len("result_"):-len(".json")]
    log_path = os.path.join(logs_dir, "upload_%s.log" % stem)
    if not os.path.isfile(log_path):
        logs = sorted(glob.glob(os.path.join(logs_dir, "upload_*.log")),
                      key=os.path.getmtime, reverse=True)
        log_path = logs[0] if logs else ""
    info["log_file"] = log_path
    text = "\n".join(_read_lines(log_path))
    m = re.search(r"共发现 (\d+) 首可上传歌曲(?:（目录：(.+?)）)?", text)
    if m:
        info["total"] = int(m.group(1))
        if m.group(2):
            info["folder"] = m.group(2)
    m = re.search(r"本次填写：第 (\d+) ~ (\d+) 首，共 (\d+) 首", text)
    if m:
        info["start"] = int(m.group(1))
        info["end"] = int(m.group(2))
        info["total"] = info["total"] or int(m.group(3))
    info["total"] = max(int(info["total"] or 0), len(info["results"]))
    if "=== 上传填写全部完成 ===" in text or "全部填完：请人工核对" in text:
        info["status"] = "done"
    elif "运行出错：" in text or "启动浏览器失败：" in text:
        info["status"] = "failed"
    else:
        info["status"] = "running"
    m = re.search(r"本次结果：成功 (\d+) 首，失败 (\d+) 首", text)
    if m and int(m.group(2)) > 0:
        info["status"] = "failed"
    info["pid"] = _find_uploader_pid(home)
    return info


def sync_session(paths: AppPaths) -> dict:
    """返回当前上传会话状态与逐条进度，供前端重连与同步。"""
    home = adapter._uploader_home(paths)
    info = detect_session(home)
    alive = pid_alive(info.get("pid"))
    songs = info["results"]
    done = sum(1 for s in songs if s["ok"])
    total = max(int(info.get("total") or 0), len(songs))
    status = str(info.get("status") or "")
    can_reconnect = bool(alive and status in ("running", "done", "failed"))
    browser_open = bool(alive or _edge_browser_open(home))
    active = bool(songs or can_reconnect)
    if can_reconnect:
        if status == "done":
            message = f"浏览器仍打开，请人工核对后点下一步（已同步 {done}/{total} 首）"
        elif status == "running":
            message = f"上次上传任务仍在运行（已同步 {done}/{total} 首）"
        else:
            message = f"上次上传任务仍开着浏览器，需人工处理（已同步 {done}/{total} 首）"
    else:
        message = "未检测到可重连的上传任务"
    return {
        "active": active,
        "can_reconnect": can_reconnect,
        "pid": info.get("pid") or 0,
        "alive": alive,
        "status": status,
        "folder": info.get("folder") or "",
        "total": total,
        "done": done,
        "songs": songs,
        "browser_open": browser_open,
        "message": message,
        "log_file": info.get("log_file") or "",
        "source": info.get("source") or "",
        "updated_at": info.get("updated_at") or "",
    }
