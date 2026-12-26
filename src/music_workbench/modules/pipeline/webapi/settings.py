# -*- coding: utf-8 -*-
"""已废弃独立配置：统一读取工作台配置（%APPDATA%/MusicWorkbench/settings.json）。

保留 resolve_root / load_saved_root / save_root / valid_root 兼容旧调用，
不再维护独立的 %APPDATA%/MiaoxiangWorkbench/config.json，避免双份 root。
"""
from __future__ import annotations

import os

from .... import load_settings, save_settings
from ....config import ENV_ROOT, resolve_root as workbench_resolve_root


def load_saved_root() -> str | None:
    """读取工作台统一配置中的业务根。"""
    return load_settings().root or None


def save_root(root: str) -> str:
    """写入工作台统一配置中的业务根。"""
    root = os.path.abspath(root)
    settings = load_settings()
    settings.root = root
    save_settings(settings)
    return root


def valid_root(root: str | None) -> bool:
    return bool(root) and os.path.isdir(root)


def resolve_root(cli_root: str | None = None) -> str:
    """命令行显式参数 > 环境变量 > 工作台统一配置 > 自动探测。"""
    if cli_root and valid_root(cli_root):
        return os.path.abspath(cli_root)
    saved = os.environ.get(ENV_ROOT) or load_saved_root()
    return workbench_resolve_root(saved=saved)
