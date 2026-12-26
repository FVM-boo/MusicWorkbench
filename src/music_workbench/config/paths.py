# -*- coding: utf-8 -*-
"""统一路径解析：区分「源码运行」与「PyInstaller 打包」两种布局。

设计要点
--------
* 业务根（root）不再写死盘符：显式参数 > 环境变量 > 用户配置 > 向上探测 > 兜底。
* 打包后 ``__file__`` 位于临时解包目录，包内只读资源（前端 dist、node 运行时）
  通过 ``bundle_dir`` 定位；可写数据仍落在业务根。
* 所有路径都以 ``str`` 返回，兼容老模块中 os.path.join 的用法。
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from .constants import (
    APP_DIR_NAME,
    APP_NAME,
    DIR_COLLECTOR_DATA,
    DIR_CONFIG,
    DIR_DATA,
    DIR_EXPORTS,
    DIR_LOGS,
    DIR_MODULES,
    DIR_REPORTS,
    DIR_RUNTIME,
    DIR_UPLOADER_DATA,
    DIR_WEB,
    ENV_ROOT,
    FILE_DAILY_TRACKS,
    MOD_COLLECTOR,
    MOD_PIPELINE,
    MOD_UPLOADER,
)


def bundle_dir() -> Path:
    """只读资源根目录：源码布局为包目录，打包后为 _MEIPASS。"""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass)
    return Path(__file__).resolve().parents[1]  # src/music_workbench


def user_config_dir() -> Path:
    """用户级可写配置目录（%APPDATA%/MusicWorkbench）。"""
    base = os.environ.get("APPDATA") or str(Path.home())
    path = Path(base) / APP_DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def _looks_like_root(path: str) -> bool:
    """判定一个目录是否像工作台业务根。"""
    if not path or not os.path.isdir(path):
        return False
    return (
        os.path.isfile(os.path.join(path, "pyproject.toml"))
        or os.path.isdir(os.path.join(path, DIR_DATA))
        or os.path.isdir(os.path.join(path, DIR_EXPORTS))
        or os.path.isfile(os.path.join(path, DIR_DATA, FILE_DAILY_TRACKS))
    )


def is_release_or_exe_root(path: str) -> bool:
    """判定路径是否为发行包/exe 所在目录（不可作为可写业务根）。"""
    if not path:
        return False
    norm = os.path.normcase(os.path.abspath(path)).rstrip("\\/")
    markers = [os.path.normcase(os.path.join("release", APP_NAME))]
    if getattr(sys, "frozen", False):
        markers.append(os.path.normcase(os.path.abspath(sys.executable)))
        markers.append(os.path.normcase(os.path.dirname(os.path.abspath(sys.executable))))
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        meipass_abs = os.path.normcase(os.path.abspath(meipass))
        markers.append(meipass_abs)
        markers.append(os.path.normcase(os.path.dirname(meipass_abs)))
    return any(norm == m or norm.endswith(os.sep + m) for m in markers if m)


def _candidate_roots() -> list[str]:
    candidates: list[str] = []
    cur = os.getcwd()
    for _ in range(6):
        candidates.append(cur)
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    here = Path(__file__).resolve()
    for up in range(1, 7):
        try:
            candidates.append(str(here.parents[up]))
        except IndexError:
            break
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(meipass)
        candidates.append(str(Path(meipass).parent))
    return candidates


def resolve_root(explicit: str | None = None, saved: str | None = None) -> str:
    """解析业务根绝对路径。

    优先级：显式参数 > 环境变量 > 用户配置(saved) > 向上探测 > 当前目录。
    """
    # 显式参数 / 环境变量 / 用户配置视为可信：只要路径存在即采用，
    # 不强制要求含 pyproject.toml 等标记（打包版 exe 目录初次运行时没有这些）。
    for candidate in (
        explicit,
        os.environ.get(ENV_ROOT),
        saved,
    ):
        if candidate and os.path.isdir(candidate) and not is_release_or_exe_root(candidate):
            return os.path.abspath(candidate)
    for candidate in _candidate_roots():
        if _looks_like_root(candidate):
            return os.path.abspath(candidate)
    return os.getcwd()


class AppPaths:
    """围绕业务根的统一路径解析器。"""

    def __init__(self, root: str | None = None, saved: str | None = None):
        if saved is None:
            # 裸 AppPaths() 也遵循用户配置的唯一业务根，不依赖恰好位于源码目录
            try:
                from .settings import load_settings
                saved = load_settings().root
            except (ImportError, OSError, AttributeError):
                saved = None
        self.root = os.path.abspath(resolve_root(root, saved))

    # ---- 顶层 ----
    def data(self) -> str:
        return os.path.join(self.root, DIR_DATA)

    def exports(self) -> str:
        return os.path.join(self.root, DIR_EXPORTS)

    def reports(self) -> str:
        return os.path.join(self.root, DIR_REPORTS)

    def collector_data(self) -> str:
        """采集模块内部数据根（platforms/ 所在目录）。"""
        return os.path.join(self.root, DIR_COLLECTOR_DATA)

    def uploader_data(self) -> str:
        """上传模块内部数据根（config.json / edge-profile/ 所在目录）。"""
        return os.path.join(self.root, DIR_UPLOADER_DATA)

    def logs(self) -> str:
        return os.path.join(self.root, DIR_LOGS)

    def config(self) -> str:
        return os.path.join(self.root, DIR_CONFIG)

    def modules(self) -> str:
        return os.path.join(self.root, DIR_MODULES)

    def web_dist(self) -> str | None:
        """前端静态产物：优先包内 web，其次源码布局 web/dist。"""
        packaged = bundle_dir() / "web"
        if packaged.is_dir():
            return str(packaged)
        candidate = os.path.join(self.root, DIR_WEB, "dist")
        return candidate if os.path.isdir(candidate) else None

    # ---- 模块源码目录（位于包内，随代码走；打包后从 bundle 提取）----
    def module(self, module_id: str) -> str:
        if module_id not in (MOD_PIPELINE, MOD_COLLECTOR, MOD_UPLOADER):
            raise ValueError(f"未知模块：{module_id}")
        # 源码布局：src/music_workbench/modules/<id>
        # 打包布局：_MEIPASS/modules/<id>（由 build_exe.py --add-data 纳入）
        return str(bundle_dir() / DIR_MODULES / module_id)

    def pipeline_src(self) -> str:
        return self.module(MOD_PIPELINE)

    def collector_src(self) -> str:
        # core/ platforms/ scripts/ 直接位于 collector 模块根下
        return self.module(MOD_COLLECTOR)

    def uploader_src(self) -> str:
        return self.module(MOD_UPLOADER)

    # ---- 运行时 ----
    def runtime_dir(self) -> str:
        """运行时优先取包内 bundle，源码布局取业务根 runtime。"""
        packaged = bundle_dir() / DIR_RUNTIME
        if packaged.is_dir():
            return str(packaged)
        return os.path.join(self.root, DIR_RUNTIME)

    def _runtime_exe(self, name: str, subdir: str) -> str:
        """解析运行时可执行文件，支持源码态解释器与系统 PATH 回退。

        优先级：包内 bundled → 源码态 ``sys.executable``（仅当与请求解释器
        同名且非 frozen）→ ``shutil.which()`` → 原 bundled 路径（保持既有
        「文件不存在」的报错语义）。
        """
        bundled = os.path.join(self.runtime_dir(), subdir, name)
        if os.path.isfile(bundled):
            return bundled
        stem = os.path.splitext(name)[0].lower()
        if not getattr(sys, "frozen", False):
            current = os.path.basename(sys.executable).lower()
            if current in (name.lower(), stem) and os.path.isfile(sys.executable):
                return sys.executable
        found = shutil.which(stem)
        if found and os.path.basename(found).lower() in (name.lower(), stem):
            return os.path.join(os.path.dirname(found), name)
        return bundled

    def node_exe(self) -> str:
        name = "node.exe" if os.name == "nt" else "node"
        return self._runtime_exe(name, "node")

    def python_exe(self) -> str:
        name = "python.exe" if os.name == "nt" else "python"
        return self._runtime_exe(name, "python")

    # ---- 数据文件 ----
    def daily_tracks(self) -> str:
        return os.path.join(self.data(), FILE_DAILY_TRACKS)

    def cookie_file(self) -> str:
        return os.path.join(self.data(), "cookie.txt")

    def ensure_writable_dirs(self) -> None:
        for d in (self.data(), self.exports(), self.reports(), self.logs(), self.config()):
            os.makedirs(d, exist_ok=True)
