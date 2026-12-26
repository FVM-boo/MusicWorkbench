# -*- coding: utf-8 -*-
"""统一配置层：常量 / 路径解析 / 用户配置持久化。"""
from .constants import (
    APP_NAME,
    APP_DISPLAY_NAME,
    APP_VERSION,
    MODULE_IDS,
    MODULE_LABELS,
    MOD_COLLECTOR,
    MOD_PIPELINE,
    MOD_UPLOADER,
)
from .paths import AppPaths, is_release_or_exe_root, resolve_root, user_config_dir, bundle_dir
from .settings import (
    Settings,
    default_settings,
    load_settings,
    save_settings,
    settings_file,
    update_settings,
)

__all__ = [
    "APP_NAME", "APP_DISPLAY_NAME", "APP_VERSION",
    "MODULE_IDS", "MODULE_LABELS", "MOD_COLLECTOR", "MOD_PIPELINE", "MOD_UPLOADER",
    "AppPaths", "is_release_or_exe_root", "resolve_root", "user_config_dir", "bundle_dir",
    "Settings", "default_settings", "load_settings", "save_settings",
    "settings_file", "update_settings",
]
