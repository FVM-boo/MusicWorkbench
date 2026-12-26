# -*- coding: utf-8 -*-
"""PyInstaller 打包脚本：把工作台打成 onedir 桌面程序。

前置：先构建前端（web/dist）。
用法：python packaging/build_exe.py

打包内容：
* 主程序（FastAPI + pywebview + CLI 核心）
* web/dist -> web（前端静态产物）
* src/music_workbench/modules -> modules（三模块源码 + 采集 node_modules）
* runtime -> runtime（node.exe + python，供采集/上传子进程使用）
"""
from __future__ import annotations

import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
WEB_DIST = os.path.join(ROOT, "web", "dist")
MODULES = os.path.join(SRC, "music_workbench", "modules")
RUNTIME = os.path.join(ROOT, "runtime")
RELEASE = os.environ.get("MW_RELEASE_DIR") or os.path.join(ROOT, "release")
BUILD = os.path.join(ROOT, "build")
LAUNCHER = os.path.join(ROOT, "src", "music_workbench", "main.py")
APP_NAME = "MusicWorkbench"


def check_prereqs() -> str | None:
    if not os.path.isdir(WEB_DIST):
        return f"缺少前端产物：{WEB_DIST}\n请先在 web 目录执行 npm run build"
    if not os.path.isdir(MODULES):
        return f"缺少模块目录：{MODULES}"
    if not os.path.isdir(RUNTIME):
        return f"缺少运行时目录：{RUNTIME}"
    return None


# 仅随代码分发；运行时登录态/缓存/日志/采集产物必须留在业务根 data/ 下，绝不打进发行包
RUNTIME_DATA_DIRS = {
    "edge-profile", "__pycache__",
    "raw", "output", "debug",
    "browser_profile", "browser_profile_edge", "browser_profile_chromium",
    ".auth", "auth", ".migu_browser_profile",
}
RUNTIME_DATA_PREFIXES = (
    "edge-profile_", "browser_profile_", "storage_state", "storage-state",
    "tme_upload_profile_",
)
RUNTIME_DATA_FILES = {
    "login_status.txt", "storage_state.json", "login_ok.png",
    "storage-state.json", "cookie.txt", "cookies.txt",
    "auth.json", "config.json", "report.csv", "历史记录.csv", "works_status.json",
}
RUNTIME_DATA_SUFFIXES = (".log", ".bak", ".tmp", ".pid", ".cookie", ".xlsx")


def _ignore_runtime_data(dirpath: str, names: list[str]) -> list[str]:
    """过滤模块目录中的运行时数据、登录态、个人配置与采集样例数据。"""
    ignored: list[str] = []
    is_platform_dir = os.path.isfile(os.path.join(dirpath, "platform.json"))
    norm_dir = os.path.abspath(dirpath).replace("\\", "/")
    is_script_dir = norm_dir.endswith(("/collector/py", "/uploader/tencent"))
    for name in names:
        full = os.path.join(dirpath, name)
        if os.path.isdir(full):
            if (
                name in RUNTIME_DATA_DIRS
                or name.startswith(RUNTIME_DATA_PREFIXES)
                or name.startswith(".")
                or (name == "data" and (is_platform_dir or is_script_dir))
            ):
                ignored.append(name)
            continue
        if (
            name in RUNTIME_DATA_FILES
            or name.endswith(RUNTIME_DATA_SUFFIXES)
            or name.startswith(("storage_state", "storage-state"))
        ):
            ignored.append(name)
    return ignored


def stage_modules() -> str:
    """构造不含运行时登录态的模块临时目录，供 PyInstaller --add-data 使用。

    使用带时间戳的新目录，避免批量删除触发安全拦截；旧暂存目录留在 build/（已 gitignore）。
    """
    from datetime import datetime
    stage = os.path.join(BUILD, "modules_stage_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
    shutil.copytree(MODULES, stage, ignore=_ignore_runtime_data)
    return stage


def main() -> int:
    err = check_prereqs()
    if err:
        print(f"[build] {err}")
        return 2

    import PyInstaller.__main__ as pyi

    sep = os.pathsep
    staged_modules = stage_modules()
    args = [
        LAUNCHER,
        "--noconfirm",
        "--name", APP_NAME,
        "--onedir",
        "--windowed",
        "--paths", SRC,
        "--add-data", f"{WEB_DIST}{sep}web",
        "--add-data", f"{staged_modules}{sep}modules",
        "--add-data", f"{RUNTIME}{sep}runtime",
        "--distpath", RELEASE,
        "--workpath", BUILD,
        "--specpath", BUILD,
        "--collect-all", "uvicorn",
        "--collect-all", "webview",
        "--collect-submodules", "music_workbench",
        "--hidden-import", "email.mime.multipart",
        "--hidden-import", "email.mime.text",
    ]
    print("[build] PyInstaller args:", " ".join(args))
    pyi.run(args)

    exe = os.path.join(RELEASE, APP_NAME, f"{APP_NAME}.exe")
    if os.path.isfile(exe):
        print(f"[build] 完成：{exe}")
        return 0
    print("[build] 未找到预期 exe，请检查上方日志")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
