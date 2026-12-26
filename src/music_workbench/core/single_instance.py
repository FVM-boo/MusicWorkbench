# -*- coding: utf-8 -*-
"""跨进程单实例锁（Windows 命名互斥体 + 用户目录文件锁兜底）。

同一台机器、同一用户会话下，无论从桌面快捷方式、release 目录还是其它副本
启动 EXE，都只允许一个工作台窗口；重复启动时把已有窗口还原并置前，不新起
FastAPI、不新开窗口。互斥体随进程退出自动释放，无残留锁文件问题。
"""
from __future__ import annotations

import ctypes
import os
from ctypes import wintypes

MUTEX_NAME = r"Local\MusicWorkbench_SingleInstance"
ERROR_ALREADY_EXISTS = 183
SW_RESTORE = 9
SW_SHOW = 5

_handle = None
_file_lock = None


def find_window_by_title(title: str) -> int:
    """枚举所有可见顶层窗口，精确匹配标题（避免误匹配资源管理器同名目录）。"""
    if os.name != "nt" or not title:
        return 0
    user32 = ctypes.windll.user32
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length > 0:
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            if buf.value == title:
                found.append(hwnd)
                return False
        return True

    user32.EnumWindows(callback, 0)
    return found[0] if found else 0


def bring_existing_window(title: str) -> bool:
    """还原并前置已存在的工作台窗口。"""
    hwnd = find_window_by_title(title)
    if not hwnd:
        return False
    try:
        from .window_theme import foreground_hwnd
        return foreground_hwnd(hwnd)
    except Exception:  # noqa: BLE001
        try:
            user32 = ctypes.windll.user32
            user32.ShowWindow(hwnd, SW_RESTORE)
            user32.ShowWindow(hwnd, SW_SHOW)
            user32.SetForegroundWindow(hwnd)
            return True
        except Exception:
            return False


def _acquire_mutex() -> tuple[bool, object]:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if not handle:
        return False, None
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(handle)
        return False, None
    return True, handle


def _acquire_file_lock() -> tuple[bool, object]:
    """非 Windows 或互斥体不可用时的兜底：用户目录独占文件锁。"""
    import msvcrt
    from ..config import user_config_dir
    folder = user_config_dir()
    folder.mkdir(parents=True, exist_ok=True)
    fh = open(folder / ".instance.lock", "a+b")
    try:
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        return True, fh
    except OSError:
        fh.close()
        return False, None


def acquire_single_instance(title: str) -> bool:
    """返回 True 表示本进程是唯一实例；False 表示已有实例并已尝试前置其窗口。"""
    global _handle, _file_lock
    if os.name == "nt":
        try:
            ok, handle = _acquire_mutex()
            if ok:
                _handle = handle
                return True
            bring_existing_window(title)
            return False
        except Exception:  # noqa: BLE001
            pass
    ok, fh = _acquire_file_lock()
    if ok:
        _file_lock = fh
        return True
    bring_existing_window(title)
    return False


def release_single_instance() -> None:
    """释放锁（进程退出时 OS 也会自动释放）。"""
    global _handle, _file_lock
    if _handle and os.name == "nt":
        try:
            ctypes.windll.kernel32.CloseHandle(_handle)
        except Exception:  # noqa: BLE001
            pass
    _handle = None
    if _file_lock:
        try:
            import msvcrt
            _file_lock.seek(0)
            msvcrt.locking(_file_lock.fileno(), msvcrt.LK_UNLCK, 1)
            _file_lock.close()
        except Exception:  # noqa: BLE001
            pass
    _file_lock = None
