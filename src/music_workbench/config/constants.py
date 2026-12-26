# -*- coding: utf-8 -*-
"""全局常量：应用标识、模块标识、目录与文件名约定。

本模块只存放「不可变的约定」，不解析路径、不读写文件。路径解析见 paths.py，
可持久化配置见 settings.py。
"""
from __future__ import annotations

APP_NAME = "MusicWorkbench"
APP_DISPLAY_NAME = "音乐生产工作台"
APP_DIR_NAME = "MusicWorkbench"
APP_VERSION = "1.0.0"

# 环境变量：显式指定业务根，优先级仅次于函数参数
ENV_ROOT = "MUSIC_WORKBENCH_ROOT"
# 用户级配置文件名（位于 %APPDATA%/MusicWorkbench/ 下）
USER_SETTINGS_FILE = "settings.json"
SCHEMA_VERSION = 1

# ---- 模块标识 ----
MOD_PIPELINE = "pipeline"    # 出歌流水线（原 MusicAutomationProcess）
MOD_COLLECTOR = "collector"  # 数据采集（原 DataCollectionScript）
MOD_UPLOADER = "uploader"    # 番茄批量上传（原 番茄歌曲批量上传_便携版）
MODULE_IDS = (MOD_PIPELINE, MOD_COLLECTOR, MOD_UPLOADER)
MODULE_LABELS = {
    MOD_PIPELINE: "出歌流水线",
    MOD_COLLECTOR: "数据采集",
    MOD_UPLOADER: "批量上传",
}

# ---- 目录约定（相对业务根）----
DIR_DATA = "data"
DIR_EXPORTS = "exports"
DIR_REPORTS = "reports"
DIR_LOGS = "logs"
DIR_MODULES = "modules"
DIR_RUNTIME = "runtime"
DIR_CONFIG = "config"
DIR_WEB = "web"
# 三模块数据根在业务根内的相对位置（各自目录结构不同，不能共用同一层）
DIR_COLLECTOR_DATA = "data/collector"   # 其下放 platforms/
DIR_UPLOADER_DATA = "data/uploader"     # 其下放 config.json / edge-profile/ 等

# ---- 数据文件名（沿用历史 schema，中文字段名不重命名）----
FILE_DAILY_TRACKS = "daily_tracks.json"
FILE_HISTORY = "history.json"
FILE_PIPELINE_STATE = "pipeline_state.json"
FILE_ACCOUNT_SETTINGS = "account_settings.json"
FILE_COOKIE = "cookie.txt"
FILE_STORAGE_STATE = "storage-state.json"
FILE_UPLOADER_CONFIG = "uploader_config.json"

# ---- 默认服务端口 ----
DEFAULT_API_PORT = 8899
DEFAULT_BRIDGE_PORT = 8801
