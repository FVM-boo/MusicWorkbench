# -*- coding: utf-8 -*-
"""Windows 桌面窗口控制：无边框模式下由前端自绘标题栏，颜色完全跟随应用主题。

原生 DWM 标题栏跟随系统「SystemUsesLightTheme」，当系统标题栏为深色、应用为浅色时
无法通过 DWM 强制变白；改用 frameless + 自绘标题栏可彻底解决主题不一致问题。
"""
from __future__ import annotations

import os
import threading


def find_hwnd() -> int:
    if os.name != "nt":
        return 0
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    pid = os.getpid()
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        win_pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(win_pid))
        if win_pid.value == pid and user32.GetWindowTextLengthW(hwnd) > 0:
            found.append(hwnd)
            return False
        return True

    user32.EnumWindows(callback, 0)
    return found[0] if found else 0


def set_dark_titlebar(dark: bool) -> bool:
    """兼容保留：设置 DWM 深色标题栏（frameless 下无需调用）。"""
    if os.name != "nt":
        return False
    try:
        import ctypes

        hwnd = find_hwnd()
        if not hwnd:
            return False
        dwmapi = ctypes.windll.dwmapi
        value = ctypes.c_int(1 if dark else 0)
        for attr in (20, 19):
            if dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)) == 0:
                return True
        return False
    except Exception:
        return False


def geometry() -> list[int]:
    """返回当前窗口屏幕坐标与尺寸 [x, y, width, height]。"""
    if os.name != "nt":
        return [0, 0, 0, 0]
    try:
        import ctypes
        from ctypes import wintypes

        hwnd = find_hwnd()
        if not hwnd:
            return [0, 0, 0, 0]
        rect = wintypes.RECT()
        ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect))
        return [rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top]
    except Exception:
        return [0, 0, 0, 0]


def resize_window(x: int, y: int, width: int, height: int) -> bool:
    """按屏幕坐标调整窗口尺寸（供前端自绘拉伸热区调用，受最小尺寸约束）。"""
    if os.name != "nt":
        return False
    try:
        import ctypes

        hwnd = find_hwnd()
        if not hwnd:
            return False
        w = max(1120, int(width))
        h = max(720, int(height))
        return bool(
            ctypes.windll.user32.MoveWindow(hwnd, int(x), int(y), w, h, True)
        )
    except Exception:
        return False


_RESIZE_DIRS = {"n", "s", "e", "w", "nw", "ne", "sw", "se"}
_resizing = threading.Event()


def begin_resize(direction: str) -> bool:
    """启动无抖动的窗口拉伸：前端只在 mousedown 时调用一次。

    由 Python 后台线程用屏幕绝对坐标直接驱动 MoveWindow：
    - 不再依赖会随窗口缩放而变化的网页视口坐标；
    - 不存在异步 js_api 请求堆积/乱序回写；
    - 单一基准计算，最小尺寸约束下边缘不漂移。
    """
    if os.name != "nt" or direction not in _RESIZE_DIRS:
        return False
    if _resizing.is_set():
        return True
    hwnd = find_hwnd()
    if not hwnd:
        return False
    _resizing.set()
    threading.Thread(target=_resize_loop, args=(hwnd, direction), daemon=True).start()
    return True


def _resize_loop(hwnd: int, direction: str) -> None:
    import ctypes
    import time
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    min_w, min_h = 1120, 720
    vk_lbutton = 0x01
    try:
        # 最大化状态下拖动边缘，先还原为普通窗口再以还原后的几何为基准
        if user32.IsZoomed(hwnd):
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            time.sleep(0.08)

        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        x0, y0 = rect.left, rect.top
        w0, h0 = rect.right - rect.left, rect.bottom - rect.top
        cursor = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(cursor))
        cx0, cy0 = cursor.x, cursor.y
        last = (x0, y0, w0, h0)
        deadline = time.monotonic() + 90.0

        while user32.GetAsyncKeyState(vk_lbutton) & 0x8000 and time.monotonic() < deadline:
            user32.GetCursorPos(ctypes.byref(cursor))
            dx, dy = cursor.x - cx0, cursor.y - cy0
            x, y, w, h = x0, y0, w0, h0
            if "e" in direction:
                w = max(min_w, w0 + dx)
            if "s" in direction:
                h = max(min_h, h0 + dy)
            if "w" in direction:
                w = max(min_w, w0 - dx)
                x = x0 + (w0 - w)
            if "n" in direction:
                h = max(min_h, h0 - dy)
                y = y0 + (h0 - h)
            if (x, y, w, h) != last:
                user32.MoveWindow(hwnd, x, y, w, h, True)
                last = (x, y, w, h)
            time.sleep(0.012)
    except Exception:
        pass
    finally:
        _resizing.clear()


def minimize() -> bool:
    if os.name != "nt":
        return False
    try:
        import ctypes
        hwnd = find_hwnd()
        if not hwnd:
            return False
        ctypes.windll.user32.ShowWindow(hwnd, 6)  # SW_MINIMIZE
        return True
    except Exception:
        return False


def toggle_maximize() -> bool:
    if os.name != "nt":
        return False
    try:
        import ctypes
        hwnd = find_hwnd()
        if not hwnd:
            return False
        user32 = ctypes.windll.user32
        user32.ShowWindow(hwnd, 9 if user32.IsZoomed(hwnd) else 3)  # SW_RESTORE / SW_MAXIMIZE
        return True
    except Exception:
        return False


def foreground_hwnd(hwnd: int) -> bool:
    """还原并前置指定句柄的窗口（工作台或上传浏览器）。"""
    if os.name != "nt" or not hwnd:
        return False
    try:
        import ctypes

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        user32.ShowWindow(hwnd, 5)  # SW_SHOW
        fg = user32.GetForegroundWindow()
        cur_tid = kernel32.GetCurrentThreadId()
        fg_tid = user32.GetWindowThreadProcessId(fg, None) if fg else 0
        attached = bool(fg_tid and fg_tid != cur_tid)
        if attached:
            user32.AttachThreadInput(cur_tid, fg_tid, True)
        try:
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
        finally:
            if attached:
                user32.AttachThreadInput(cur_tid, fg_tid, False)
        return True
    except Exception:
        return False


def minimize_hwnd(hwnd: int) -> bool:
    """将指定窗口最小化到后台（不终止进程）。"""
    if os.name != "nt" or not hwnd:
        return False
    try:
        return bool(ctypes.windll.user32.ShowWindow(hwnd, 6))  # SW_MINIMIZE
    except Exception:
        return False


def foreground() -> bool:
    """还原并前置工作台窗口。"""
    return foreground_hwnd(find_hwnd())


def is_maximized() -> bool:
    """返回窗口当前是否最大化，供前端切换最大化/还原图标。"""
    if os.name != "nt":
        return False
    try:
        import ctypes

        hwnd = find_hwnd()
        return bool(hwnd and ctypes.windll.user32.IsZoomed(hwnd))
    except Exception:
        return False


def close() -> bool:
    if os.name != "nt":
        return False
    try:
        import ctypes
        hwnd = find_hwnd()
        if not hwnd:
            return False
        ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
        return True
    except Exception:
        return False
