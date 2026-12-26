# -*- coding: utf-8 -*-
"""音乐生产工作台桌面入口（PyInstaller 打包目标，也可源码直接运行）。

流程：解析业务根 -> 后台线程启动本机 FastAPI -> 健康探活 -> pywebview 打开窗口；
无 WebView2 时降级系统浏览器。
"""
from __future__ import annotations

import os
import socket
import sys
import threading
import time
import urllib.request

_HERE = os.path.dirname(os.path.abspath(__file__))
_PARENT = os.path.dirname(_HERE)
_SRC = os.path.dirname(_PARENT)
if os.path.isdir(_SRC) and _SRC not in sys.path:
    sys.path.insert(0, _SRC)

# PyInstaller 以顶层脚本方式执行本文件，无父包上下文，必须使用绝对导入。
# 源码运行时 _SRC 已加入 sys.path；打包后包位于 _MEIPASS 并自动在 sys.path。
from music_workbench.api.app import create_app  # noqa: E402
from music_workbench.config import (  # noqa: E402
    APP_DISPLAY_NAME,
    is_release_or_exe_root,
    load_settings,
    resolve_root,
    save_settings,
    user_config_dir,
)
from music_workbench.config.constants import ENV_ROOT  # noqa: E402
from music_workbench.core.single_instance import (  # noqa: E402
    acquire_single_instance,
    release_single_instance,
)

# 窗口模式下 stdout/stderr 可能为 None，重定向到用户日志
if sys.stdout is None or sys.stderr is None:
    try:
        log_dir = user_config_dir()
        log_dir.mkdir(parents=True, exist_ok=True)
        log_file = open(os.path.join(log_dir, "desktop.log"), "a", encoding="utf-8")
        if sys.stdout is None:
            sys.stdout = log_file
        if sys.stderr is None:
            sys.stderr = log_file
    except Exception:
        pass

import uvicorn  # noqa: E402


def find_free_port(preferred: int) -> int:
    candidates = [preferred] + list(range(preferred + 1, preferred + 30))
    for port in candidates:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.bind(("127.0.0.1", port))
            return port
        except OSError:
            continue
        finally:
            sock.close()
    return preferred


def wait_health(port: int, timeout: float = 25.0) -> bool:
    deadline = time.time() + timeout
    url = f"http://127.0.0.1:{port}/api/health"
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.3)
    return False


def alert(text: str) -> None:
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, text, APP_DISPLAY_NAME, 0x10)
    except Exception:
        pass


class WindowApi:
    """暴露给前端的无边框窗口控制（自绘标题栏按钮调用）。"""

    @staticmethod
    def ping() -> bool:
        """供前端确认 js_api 已就绪。"""
        try:
            from music_workbench.config import user_config_dir
            (user_config_dir() / "window_api.ok").write_text("ok", encoding="utf-8")
        except Exception:
            pass
        return True

    @staticmethod
    def begin_resize(direction: str) -> bool:
        from music_workbench.core.window_theme import begin_resize
        return begin_resize(direction)

    @staticmethod
    def geometry() -> list[int]:
        from music_workbench.core.window_theme import geometry
        return geometry()

    @staticmethod
    def resize(x: int, y: int, width: int, height: int) -> bool:
        from music_workbench.core.window_theme import resize_window
        return resize_window(x, y, width, height)

    @staticmethod
    def minimize() -> bool:
        from music_workbench.core.window_theme import minimize
        return minimize()

    @staticmethod
    def foreground() -> bool:
        from music_workbench.core.window_theme import foreground
        return foreground()

    @staticmethod
    def is_maximized() -> bool:
        from music_workbench.core.window_theme import is_maximized
        return is_maximized()

    @staticmethod
    def toggle_maximize() -> bool:
        from music_workbench.core.window_theme import toggle_maximize
        return toggle_maximize()

    @staticmethod
    def close() -> bool:
        from music_workbench.core.window_theme import close
        return close()

    @staticmethod
    def choose_folder(initial: str = "") -> str:
        """打开系统原生文件夹选择框，返回绝对路径；取消或不可用时返回空串。"""
        try:
            import webview
            if not webview.windows:
                return ""
            kwargs = {
                "action": webview.FOLDER_DIALOG,
                "allow_multiple": False,
                "title": "选择要上传的歌曲文件夹",
            }
            if initial and os.path.isdir(initial):
                kwargs["directory"] = initial
            chosen = webview.windows[0].create_file_dialog(**kwargs)
            if isinstance(chosen, (list, tuple)):
                return str(chosen[0]) if chosen else ""
            return str(chosen or "")
        except Exception:
            return ""


def ensure_business_root(settings) -> None:
    """纠正空 root 或指向发行包/exe 目录的残留 root，不覆盖显式环境变量。"""
    if os.environ.get(ENV_ROOT) and os.path.isdir(os.environ[ENV_ROOT]):
        return
    if settings.root and not is_release_or_exe_root(settings.root):
        return
    saved = "" if is_release_or_exe_root(settings.root or "") else settings.root
    candidate = resolve_root(saved=saved)
    if candidate and (not settings.root or not is_release_or_exe_root(candidate)):
        settings.root = candidate
        save_settings(settings)


def main() -> int:
    # 单实例锁必须最先获取：重复启动时仅前置已有窗口，绝不新起服务与窗口
    if not acquire_single_instance(APP_DISPLAY_NAME):
        return 0
    try:
        return _run()
    finally:
        release_single_instance()


def _run() -> int:
    settings = load_settings()
    ensure_business_root(settings)
    app = create_app()
    port = find_free_port(settings.api_port)

    config = uvicorn.Config(
        app, host="127.0.0.1", port=port, log_level="warning", access_log=False
    )
    server = uvicorn.Server(config)
    server_thread = threading.Thread(target=server.run, name="api-server", daemon=True)
    server_thread.start()

    if not wait_health(port):
        alert("本地服务启动失败，请检查端口占用或配置。")
        server.should_exit = True
        return 1

    url = f"http://127.0.0.1:{port}/"
    try:
        import webview
        webview.create_window(
            APP_DISPLAY_NAME,
            url,
            width=1440,
            height=900,
            min_size=(1120, 720),
            frameless=True,
            easy_drag=False,
            draggable=True,
            background_color="#f5f6f8",
            js_api=WindowApi(),
        )
        webview.start()
    except Exception:
        import webbrowser
        webbrowser.open(url)
        try:
            while server_thread.is_alive():
                time.sleep(1)
        except KeyboardInterrupt:
            pass
    finally:
        server.should_exit = True
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
