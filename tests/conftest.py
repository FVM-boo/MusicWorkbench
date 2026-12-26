# -*- coding: utf-8 -*-
"""pytest / unittest 共享测试引导：自动注入隔离合成业务根。

仅当未显式设置 MUSIC_WORKBENCH_ROOT 时自动创建沙箱，避免影响用户在
自己业务根上手动执行的场景；引导代码只作用于测试进程，不改生产行为。
"""
from __future__ import annotations

import os
from pathlib import Path

try:
    from tests.fixtures.bootstrap import ENV_ROOT, bootstrap_environment
except ImportError:  # 以独立模块方式加载 conftest 时
    from .fixtures.bootstrap import ENV_ROOT, bootstrap_environment

_sandbox_root: Path | None = None


def bootstrap_tests() -> Path:
    """幂等初始化测试沙箱，返回业务根路径。"""
    global _sandbox_root
    explicit = os.environ.get(ENV_ROOT, "").strip()
    if explicit and os.path.isdir(explicit):
        _sandbox_root = Path(explicit).resolve()
        return _sandbox_root
    if _sandbox_root is None or not _sandbox_root.is_dir():
        _sandbox_root = bootstrap_environment()
    return _sandbox_root


bootstrap_tests()
