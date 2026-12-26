# -*- coding: utf-8 -*-
"""用户级可持久化配置：模块路径、运行时、服务端口、上传节奏等。

配置文件只存「用户可能改的项」，目录布局等约定由 paths.AppPaths 决定。
读写均为原子操作，损坏时自动备份并回退默认值。
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from .constants import (
    APP_VERSION,
    DEFAULT_API_PORT,
    DEFAULT_BRIDGE_PORT,
    ENV_ROOT,
    SCHEMA_VERSION,
    USER_SETTINGS_FILE,
)
from .paths import is_release_or_exe_root, resolve_root, user_config_dir

# 旧版外部项目目录名（只匹配目录名，不写入完整盘符路径）
EXTERNAL_PROJECT_DIR_NAMES = (
    "MusicAutomationProcess",
    "DataCollectionScript",
    "番茄歌曲批量上传_便携版",
)


@dataclass
class ModuleSetting:
    enabled: bool = True
    # 模块内数据根；留空表示使用工作台统一业务根
    data_root: str = ""


@dataclass
class RuntimeSetting:
    node: str = ""   # 留空 -> AppPaths.node_exe()
    python: str = "" # 留空 -> AppPaths.python_exe()


@dataclass
class PaceSetting:
    """上传速度控制，非法值由 uploader 侧回退默认。"""
    action_delay_min: float = 0.5
    action_delay_max: float = 1.2
    song_interval_min: float = 4.0
    song_interval_max: float = 9.0


@dataclass
class Settings:
    schema_version: int = SCHEMA_VERSION
    app_version: str = APP_VERSION
    # 业务根；留空 -> 自动探测
    root: str = ""
    modules: dict[str, ModuleSetting] = field(default_factory=dict)
    runtime: RuntimeSetting = field(default_factory=RuntimeSetting)
    api_port: int = DEFAULT_API_PORT
    bridge_port: int = DEFAULT_BRIDGE_PORT
    pace: PaceSetting = field(default_factory=PaceSetting)
    # 登录态文件路径；留空 -> <root>/data/cookie.txt
    cookie_file: str = ""
    # 上传素材目录；留空 -> 自动取 exports 下最新日期目录
    exports_root: str = ""
    # 界面主题：day / night（夜间护眼）
    theme: str = "day"

    def to_dict(self) -> dict:
        return asdict(self)


def settings_file() -> Path:
    return user_config_dir() / USER_SETTINGS_FILE


def default_settings() -> Settings:
    """默认配置：全部数据落在业务根内部，不依赖外部目录。

    模块数据根留空时按各自约定解析：
    * pipeline -> 业务根（data/、exports/、reports/）
    * collector -> <业务根>/data/collector（platforms/）
    * uploader  -> <业务根>/data/uploader（config.json、edge-profile/）
    """
    from .constants import MODULE_IDS
    return Settings(modules={mid: ModuleSetting() for mid in MODULE_IDS})


def _from_dict(data: dict) -> Settings:
    """宽松解析：逐字段校验，忽略未知项，损坏字段回退默认。"""
    s = default_settings()
    if not isinstance(data, dict):
        return s
    if isinstance(data.get("root"), str):
        s.root = data["root"].strip()
    if isinstance(data.get("cookie_file"), str):
        s.cookie_file = data["cookie_file"].strip()
    if isinstance(data.get("exports_root"), str):
        s.exports_root = data["exports_root"].strip()
    if data.get("theme") in ("day", "night"):
        s.theme = data["theme"]
    for key in ("api_port", "bridge_port"):
        val = data.get(key)
        if isinstance(val, int) and 1 <= val <= 65535:
            setattr(s, key, val)
    modules = data.get("modules")
    if isinstance(modules, dict):
        for mid, m in modules.items():
            if mid in s.modules and isinstance(m, dict):
                if isinstance(m.get("enabled"), bool):
                    s.modules[mid].enabled = m["enabled"]
                if isinstance(m.get("data_root"), str):
                    s.modules[mid].data_root = m["data_root"].strip()
    runtime = data.get("runtime")
    if isinstance(runtime, dict):
        for key in ("node", "python"):
            if isinstance(runtime.get(key), str):
                setattr(s.runtime, key, runtime[key].strip())
    pace = data.get("pace")
    if isinstance(pace, dict):
        for key in ("action_delay_min", "action_delay_max", "song_interval_min", "song_interval_max"):
            val = pace.get(key)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                setattr(s.pace, key, float(val))
    return s


def load_settings() -> Settings:
    path = settings_file()
    if not path.is_file():
        s = default_settings()
        save_settings(s)
        return s
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        bak = path.with_name(
            f"{path.stem}.bad_{datetime.now().strftime('%Y%m%d_%H%M%S')}{path.suffix}"
        )
        try:
            path.replace(bak)
        except OSError:
            pass
        s = default_settings()
        s.app_version = f"{APP_VERSION} (recovered from bad config: {exc})"
        save_settings(s)
        return s
    loaded = _from_dict(data)
    _fill_missing_defaults(loaded)
    return loaded


def _is_external_data_root(path: str) -> bool:
    """判断模块 data_root 是否仍指向旧版外部项目目录。"""
    norm = os.path.normcase(str(path or ""))
    return any(os.path.normcase(name) in norm for name in EXTERNAL_PROJECT_DIR_NAMES)


def _backup_before_migrate() -> None:
    """迁移前备份原 settings.json，便于随时回退。"""
    path = settings_file()
    if not path.is_file():
        return
    bak = path.with_name(
        f"{path.stem}.pre_migrate_{datetime.now().strftime('%Y%m%d_%H%M%S')}{path.suffix}.bak"
    )
    try:
        bak.write_bytes(path.read_bytes())
    except OSError:
        pass


def _fill_missing_defaults(settings: Settings) -> None:
    """配置升级：补齐缺省值，并迁移旧版外部项目路径与发行包 root。

    保留用户主题/端口/节奏/合法自定义路径；仅清理指向外部项目的 data_root
    与指向 release/MusicWorkbench 的 root，迁移前先备份原配置文件。
    """
    defaults = default_settings()
    for mid, default_mod in defaults.modules.items():
        current = settings.modules.get(mid)
        if current is None:
            settings.modules[mid] = default_mod
            continue
        if not current.data_root and default_mod.data_root:
            current.data_root = default_mod.data_root
    if not settings.cookie_file and defaults.cookie_file:
        settings.cookie_file = defaults.cookie_file

    migrated = False
    for mod in settings.modules.values():
        if mod.data_root and _is_external_data_root(mod.data_root):
            mod.data_root = ""
            migrated = True
    # 顶层路径同样不得残留旧外部项目或发行包/exe 目录
    for attr in ("root", "cookie_file", "exports_root"):
        val = str(getattr(settings, attr) or "")
        if val and (_is_external_data_root(val) or is_release_or_exe_root(val)):
            setattr(settings, attr, "")
            migrated = True
    if migrated:
        _backup_before_migrate()
        if not settings.root and not os.environ.get(ENV_ROOT):
            candidate = resolve_root(saved=None)
            if candidate and not is_release_or_exe_root(candidate):
                settings.root = candidate
        save_settings(settings)


def save_settings(settings: Settings) -> bool:
    """原子写入：先写临时文件再替换，避免中途崩溃留下半截配置。"""
    path = settings_file()
    tmp = path.with_suffix(".json.tmp")
    try:
        tmp.write_text(
            json.dumps(settings.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(tmp, path)
        return True
    except OSError:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        return False


def update_settings(**kwargs) -> Settings:
    """按字段更新并持久化；未知字段忽略。"""
    s = load_settings()
    for key, val in kwargs.items():
        if hasattr(s, key):
            setattr(s, key, val)
    save_settings(s)
    return s
