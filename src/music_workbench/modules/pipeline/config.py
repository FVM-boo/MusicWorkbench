# -*- coding: utf-8 -*-
"""集中管理项目目录布局、数据文件名与业务阈值。

设计说明
--------
物理目录与文件名已统一为英文布局；但各 JSON **内部的中文字段名属于稳定数据
schema**（meta 的 17 个字段、历史账本的「记录/历史歌名」、每日曲目的
「每日曲目/提示词」等），为兼容全部历史归档而保持不变，因此不在此重命名。

根目录解析优先级：CLI ``--root`` > 环境变量 ``MUSIC_AUTO_ROOT`` >
从当前目录/本文件向上查找含 ``exports`` 或 ``data/daily_tracks.json`` 或
``pyproject.toml`` 的目录 > 包源码上两级（editable 安装时即项目根）。
"""
from __future__ import annotations

import os
from pathlib import Path

ENV_ROOT = "MUSIC_AUTO_ROOT"

# ---- 顶层目录 ----
DIR_DATA = "data"
DIR_EXPORTS = "exports"
DIR_RAW = os.path.join(DIR_DATA, "raw")
DIR_LYRIC_REPORTS = os.path.join("reports", "lyric_stats")
DIR_DOCS = "docs"

# ---- data 下的数据文件名 ----
FILE_DAILY_TRACKS = "daily_tracks.json"
FILE_HISTORY = "history.json"
FILE_ACCOUNT_SETTINGS = "account_settings.json"
FILE_PIPELINE_STATE = "pipeline_state.json"
FILE_PROCESS_SPEC = "process_spec.txt"

# ---- 单个归档日目录布局 ----
DIR_SONGS = "songs"
DIR_COVERS = "covers"
DIR_LYRICS = "lyrics"
FILE_META = "meta.json"
SUMMARY_PREFIX = "summary_"
SUMMARY_SUFFIX = ".txt"
DIR_BACKUPS = "_backups"

# 备份目录：exports/<date>/_backups/<时间戳>_seq<N>/
BACKUP_DIR_TEMPLATE = "{ts}_seq{seq}"
MAPPING_FILE_TEMPLATE = "mapping_{seq}_{ts}.json"

# ---- 原始采集目录 data/raw/<date>/seq_<N>/ ----
TRACK_DIR_TEMPLATE = "seq_{seq}"
SEND_FILE_TEMPLATE = "{seq}.txt"
FINAL_LYRIC_TEMPLATE = "lyric_final_{seq}.txt"
ASSET_FILE_TEMPLATE = "asset_{seq}.json"
PLAY_FILE_TEMPLATE = "play_urls_{seq}.json"

# ---- 词频报告目录 reports/lyric_stats/ ----
DIR_CUMULATIVE = "cumulative"
DIR_TITLES = "titles"
FILE_BLACKLIST_JSON = "blacklist.json"
FILE_BLACKLIST_TXT = "blacklist.txt"
FILE_TITLE_LIST_TXT = "history_titles.txt"
FILE_TITLE_ROOTS_JSON = "title_roots.json"
FILE_RUN_LOG = "run_log.txt"

# ---- 业务阈值（沿用重构前实现，未调整判定口径）----
COVER_MIN_SIDE = 1440          # 封面建议最短边
COVER_WARN_BYTES = 100 * 1024  # 封面小于该体积仅 WARN
COVER_VERIFY_MIN_BYTES = 100_000
MP3_MIN_BYTES = 200 * 1024     # 归档下载时的最小体积
MP3_VERIFY_MIN_BYTES = 1_000_000
LYRIC_MIN_BODY_CHARS = 40      # 归档时正文过短阻断
LYRIC_VERIFY_MIN_CHARS = 60    # 终检时正文过短失败
LYRIC_PLATFORM_MIN_TOKENS = 30
LYRIC_PLATFORM_RATIO = 0.7     # 平台歌词达到定稿 70% 才采用，否则定稿兜底
DURATION_WARN_MS = 150_000     # 短时长关注线（WARN）
DURATION_FAIL_MS = 90_000      # 极短时长失败线
DEFAULT_BRIDGE_PORT = 8801


def _looks_like_root(path: str) -> bool:
    return (
        os.path.isdir(os.path.join(path, DIR_EXPORTS))
        or os.path.isfile(os.path.join(path, DIR_DATA, FILE_DAILY_TRACKS))
        or os.path.isfile(os.path.join(path, "pyproject.toml"))
    )


def find_root(cli_root: str | None = None) -> str:
    """返回项目数据根的绝对路径。

    优先级：``--root`` 参数 > 环境变量 MUSIC_AUTO_ROOT > 工作台统一配置
    (pipeline.data_root / workbench root) > 向上探测 > 源码根兜底。

    迁移到 MusicWorkbench 后，数据根默认由统一配置给出；未配置时回退唯一
    业务根（由 config.paths.resolve_root 解析），不再指向任何外部项目目录。
    """
    if cli_root:
        return os.path.abspath(cli_root)

    env_root = os.environ.get(ENV_ROOT)
    if env_root:
        return os.path.abspath(env_root)

    # 统一配置层：工作台为每个模块保存独立 data_root
    try:
        from ...config import load_settings
        settings = load_settings()
        module_root = settings.modules.get("pipeline")
        if module_root and module_root.data_root and _looks_like_root(module_root.data_root):
            return os.path.abspath(module_root.data_root)
        if settings.root and _looks_like_root(settings.root):
            return os.path.abspath(settings.root)
    except (ImportError, AttributeError, OSError):
        pass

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

    for candidate in candidates:
        if _looks_like_root(candidate):
            return os.path.abspath(candidate)

    # 唯一业务根兜底（不再静默回退任何外部项目目录）
    try:
        from ...config import resolve_root
        return resolve_root()
    except ImportError:
        return str(Path(__file__).resolve().parents[2])


# ---- 顶层路径 ----
def data_dir(root: str) -> str:
    return os.path.join(root, DIR_DATA)


def exports_dir(root: str) -> str:
    return os.path.join(root, DIR_EXPORTS)


def raw_date_dir(root: str, date: str) -> str:
    return os.path.join(root, DIR_RAW, date)


def track_raw_dir(root: str, date: str, seq: int) -> str:
    return os.path.join(raw_date_dir(root, date), TRACK_DIR_TEMPLATE.format(seq=seq))


def lyric_stats_dir(root: str) -> str:
    return os.path.join(root, DIR_LYRIC_REPORTS)


def daily_tracks_path(root: str) -> str:
    return os.path.join(data_dir(root), FILE_DAILY_TRACKS)


def history_path(root: str) -> str:
    return os.path.join(data_dir(root), FILE_HISTORY)


def pipeline_state_path(root: str) -> str:
    return os.path.join(data_dir(root), FILE_PIPELINE_STATE)


# ---- 单首原始采集文件 ----
def send_file(raw_dir_path: str, seq: int) -> str:
    return os.path.join(raw_dir_path, SEND_FILE_TEMPLATE.format(seq=seq))


def final_lyric_file(raw_dir_path: str, seq: int) -> str:
    return os.path.join(raw_dir_path, FINAL_LYRIC_TEMPLATE.format(seq=seq))


def asset_file(raw_dir_path: str, seq: int) -> str:
    return os.path.join(raw_dir_path, ASSET_FILE_TEMPLATE.format(seq=seq))


def play_file(raw_dir_path: str, seq: int) -> str:
    return os.path.join(raw_dir_path, PLAY_FILE_TEMPLATE.format(seq=seq))


class DayLayout:
    """一个归档日期目录下的全部标准路径。"""

    def __init__(self, root: str, date: str):
        self.root = root
        self.date = date
        self.day = os.path.join(exports_dir(root), date)
        self.songs = os.path.join(self.day, DIR_SONGS)
        self.covers = os.path.join(self.day, DIR_COVERS)
        self.lyrics = os.path.join(self.day, DIR_LYRICS)
        self.meta = os.path.join(self.day, FILE_META)
        self.summary = os.path.join(self.day, f"{SUMMARY_PREFIX}{date}{SUMMARY_SUFFIX}")
        self.backups = os.path.join(self.day, DIR_BACKUPS)

    def backup_dir(self, timestamp: str, seq: int) -> str:
        return os.path.join(
            self.backups, BACKUP_DIR_TEMPLATE.format(ts=timestamp, seq=seq)
        )

    def mapping_file(self, backup_dir: str, seq: int, timestamp: str) -> str:
        return os.path.join(
            backup_dir, MAPPING_FILE_TEMPLATE.format(seq=seq, ts=timestamp)
        )
