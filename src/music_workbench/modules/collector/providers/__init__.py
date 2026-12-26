# -*- coding: utf-8 -*-
"""采集平台 Provider 注册表（L1 唯一事实源）。"""
from __future__ import annotations

from .base import (
    ProfileConflict,
    ProfileLock,
    Provider,
    profile_locks,
    sanitize_output,
    sanitize_result,
)
from .fanqie import FanqieProvider
from .field_meta import COLLECTOR_NOTICES, FIELD_GROUPS, build_field_meta
from .migu import MIGU_STATUS_MAP, MiguProvider, map_status
from .qishui import QishuiProvider
from .tencent import TencentProvider

PROVIDERS: dict[str, Provider] = {
    p.platform_id: p
    for p in (FanqieProvider(), MiguProvider(), TencentProvider(), QishuiProvider())
}

FETCH_ORDER = ("fanqie", "migu", "tencent", "qishui")

# 所有四平台均已接入采集；保留符号以兼容旧引用
UNSUPPORTED_FETCH: dict[str, str] = {}


def get_provider(platform: str) -> Provider | None:
    return PROVIDERS.get(str(platform or "").strip().lower())


__all__ = [
    "PROVIDERS", "FETCH_ORDER", "UNSUPPORTED_FETCH",
    "Provider", "ProfileLock", "ProfileConflict", "profile_locks",
    "FanqieProvider", "MiguProvider", "TencentProvider", "QishuiProvider",
    "MIGU_STATUS_MAP", "map_status", "sanitize_output", "sanitize_result",
    "FIELD_GROUPS", "COLLECTOR_NOTICES", "build_field_meta",
    "get_provider",
]
