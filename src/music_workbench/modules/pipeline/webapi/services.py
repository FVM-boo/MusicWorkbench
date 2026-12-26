# -*- coding: utf-8 -*-
"""工作台业务聚合：只读台账 + 受控调用现有 CLI。

写操作（prepare / archive --apply）全部复用原命令的校验与备份逻辑，
本层不另起一套归档规则；archive 执行必须由路由层校验二次确认。
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import webbrowser
from pathlib import Path

from .. import archive, daily_check, lyric_stats, prepare, verify
from ..config import (
    DEFAULT_BRIDGE_PORT,
    DayLayout,
    daily_tracks_path,
    exports_dir,
    history_path,
    pipeline_state_path,
    raw_date_dir,
    track_raw_dir,
)
from .bridges import BridgeManager
from .runner import invoke
from . import settings

BRIDGES = BridgeManager()
MIAOXIANG_STUDIO_URL = "https://music.douyin.com/studio"
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TRACK_ID_RE = re.compile(r"^T\d{2,3}$")


# --------------------------------------------------------------------------- #
# 基础工具
# --------------------------------------------------------------------------- #
def load_json(path: str, default):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError):
        return default


def require_date(date: str) -> str:
    if not date or not DATE_RE.fullmatch(date):
        raise ValueError("日期格式应为 YYYY-MM-DD")
    return date


def ensure_within_root(root: str, target: str) -> str:
    """把可被前端影响的路径限制在项目根内，防止任意文件读写。"""
    root_real = Path(root).resolve()
    target_real = Path(target).resolve()
    try:
        target_real.relative_to(root_real)
    except ValueError as exc:
        raise ValueError("路径超出项目根目录范围") from exc
    return str(target_real)


def root_or_400(root: str) -> str:
    if not settings.valid_root(root):
        raise ValueError(f"项目根无效或缺少 data/exports/pyproject 标识：{root}")
    return root


# --------------------------------------------------------------------------- #
# 总览 / 每日模板
# --------------------------------------------------------------------------- #
def _daily_evaluation(root: str, expected: int | None = None) -> dict:
    daily = load_json(daily_tracks_path(root), {})
    history_titles = daily_check.load_history_titles(root)
    if expected is None and isinstance(daily, dict):
        expected = daily.get("每日数量")
    return daily_check.evaluate_daily(daily, history_titles, expected=expected)


def get_overview(root: str) -> dict:
    root = root_or_400(root)
    state = load_json(pipeline_state_path(root), {})
    history = load_json(history_path(root), {})
    evaluation = _daily_evaluation(root)

    daily_brief = {
        key: evaluation.get(key)
        for key in (
            "count",
            "expected",
            "pending_lyrics",
            "pending_titles",
            "language_distribution",
            "strict_failure_count",
        )
    }
    daily_brief["error_count"] = len(evaluation.get("errors", []))
    daily_brief["warning_count"] = len(evaluation.get("warnings", []))

    return {
        "root": root,
        "updated": state.get("更新日期", ""),
        "business_date": state.get("归档业务日期", ""),
        "stage": state.get("当前阶段", ""),
        "day_progress": state.get("当日进度", {}),
        "history_total": len(history.get("历史歌名", []) or []),
        "state_history_total": state.get("历史歌名总数"),
        "title_list_count": state.get("词频歌名清单数"),
        "shared_roots": state.get("词频共享词根数"),
        "daily": daily_brief,
        "exports": list_exports(root),
    }


def _track_row(index: int, track: dict) -> dict:
    prompt = str(track.get("提示词", "") or "")
    title = daily_check.extract_title(prompt)
    final_block = daily_check.extract_final_lyric(prompt)
    lang = daily_check.declared_language(track)
    voice = str(track.get("音色", "") or "")
    gender = "女声" if "女" in voice else ("男声" if "男" in voice else "")

    if not title:
        title_status = "missing"
    elif daily_check.is_placeholder_text(title) or title in {"待提供", "待命名", "歌名"}:
        title_status = "pending"
    else:
        title_status = "ready"

    instrumental = bool(track.get("纯音乐", False))
    if instrumental:
        lyric_status = "instrumental"
    elif not final_block:
        lyric_status = "missing"
    elif daily_check.is_placeholder_text(final_block):
        lyric_status = "pending"
    else:
        lyric_status = "ready"

    lyric_chars = len(re.sub(r"\s+", "", final_block or ""))
    return {
        "index": index,
        "id": str(track.get("id", "") or f"#{index}"),
        "kind": str(track.get("类型", "") or ""),
        "voice": voice,
        "gender": gender,
        "language": lang,
        "instrumental": instrumental,
        "title": title,
        "title_status": title_status,
        "lyric_status": lyric_status,
        "lyric_chars": lyric_chars,
    }


def get_daily(root: str, expected: int | None = None) -> dict:
    root = root_or_400(root)
    daily = load_json(daily_tracks_path(root), {})
    if not isinstance(daily, dict):
        raise ValueError("daily_tracks.json 顶层不是对象或无法解析")

    evaluation = _daily_evaluation(root, expected)
    tracks = [
        _track_row(index, track)
        for index, track in enumerate(daily.get("每日曲目", []) or [], start=1)
        if isinstance(track, dict)
    ]
    return {
        "path": daily_tracks_path(root),
        "declared_count": daily.get("每日数量"),
        "voice_enhancement": daily.get("音色增强", ""),
        "result": evaluation,
        "tracks": tracks,
    }


def run_daily_check(root: str, expected: int | None, strict: bool) -> dict:
    root = root_or_400(root)
    argv = ["--root", root]
    if expected is not None:
        argv += ["--expected", str(expected)]
    if strict:
        argv.append("--strict")
    argv.append("--json")
    result = invoke(daily_check.main, argv)
    # --json 成功时 stdout 是 JSON；解析后一并返回，失败则保留文本输出。
    parsed = None
    if result.get("stdout"):
        try:
            parsed = json.loads(result["stdout"])
        except json.JSONDecodeError:
            parsed = None
    result["data"] = parsed
    return result


# --------------------------------------------------------------------------- #
# prepare / archive / verify / stats
# --------------------------------------------------------------------------- #
def run_prepare(root: str, payload: dict) -> dict:
    root = root_or_400(root)
    date = require_date(str(payload.get("date", "")))
    seq = int(payload.get("seq"))
    track = str(payload.get("track", "")).strip()
    if not TRACK_ID_RE.fullmatch(track):
        raise ValueError("track 应为 T01 形式")

    argv = [
        "--root", root,
        "--date", date,
        "--seq", str(seq),
        "--track", track,
    ]
    if payload.get("allow_placeholder"):
        argv.append("--allow-placeholder")
    return invoke(prepare.main, argv)


def _archive_argv(root: str, payload: dict, apply: bool) -> list[str]:
    date = require_date(str(payload.get("date", "")))
    seq = int(payload.get("seq"))
    track = str(payload.get("track", "T01") or "T01")
    raw = (payload.get("raw") or "").strip() or track_raw_dir(root, date, seq)
    raw = ensure_within_root(root, raw)

    argv = [
        "--root", root,
        "--date", date,
        "--seq", str(seq),
        "--raw", raw,
        "--track", track,
    ]
    sid = str(payload.get("sid", "") or "").strip()
    name = str(payload.get("name", "") or "").strip()
    if sid:
        argv += ["--sid", sid]
    if name:
        argv += ["--name", name]

    flag_map = [
        ("overwrite", "--overwrite"),
        ("allow_seq_gap", "--allow-seq-gap"),
        ("allow_dup_name", "--allow-dup-name"),
        ("confirm_new_date", "--confirm-new-date"),
    ]
    for key, flag in flag_map:
        if payload.get(key):
            argv.append(flag)

    if apply:
        argv.append("--apply")
    return argv


def plan_archive(root: str, payload: dict) -> dict:
    root = root_or_400(root)
    argv = _archive_argv(root, payload, apply=False)
    return invoke(archive.main, argv)


def apply_archive(root: str, payload: dict) -> dict:
    root = root_or_400(root)
    if not payload.get("confirm"):
        raise PermissionError("执行归档（--apply）必须显式二次确认")
    if payload.get("overwrite") and not payload.get("confirm_overwrite"):
        raise PermissionError("覆盖已存在歌曲需要单独确认 overwrite 风险")
    argv = _archive_argv(root, payload, apply=True)
    return invoke(archive.main, argv)


def run_verify(root: str, payload: dict) -> dict:
    root = root_or_400(root)
    date = require_date(str(payload.get("date", "")))
    expected = int(payload.get("expected"))
    history_total = int(payload.get("history_total") or 0)
    argv = [
        "--root", root,
        "--date", date,
        "--expected", str(expected),
        "--history-total", str(history_total),
    ]
    return invoke(verify.main, argv)


def run_stats(root: str, payload: dict) -> dict:
    root = root_or_400(root)
    mode = str(payload.get("mode", "all"))
    if mode not in {"all", "blacklist", "names"}:
        raise ValueError("stats 仅支持 all / blacklist / names")
    argv = ["--root", root, mode]
    if mode in {"all", "blacklist"} and payload.get("threshold"):
        argv += ["--threshold", str(int(payload["threshold"]))]
    return invoke(lyric_stats.main, argv)


# --------------------------------------------------------------------------- #
# 作品库 / 原始采集
# --------------------------------------------------------------------------- #
def list_exports(root: str) -> list[dict]:
    root = root_or_400(root)
    base = exports_dir(root)
    if not os.path.isdir(base):
        return []
    result = []
    for date in sorted(os.listdir(base), reverse=True):
        day = os.path.join(base, date)
        if not os.path.isdir(day) or not DATE_RE.fullmatch(date):
            continue
        layout = DayLayout(root, date)
        meta = load_json(layout.meta, {})
        songs = meta.get("歌曲", []) if isinstance(meta, dict) else []
        result.append(
            {
                "date": date,
                "count": meta.get("数量", len(songs)) if isinstance(meta, dict) else 0,
                "has_summary": os.path.isfile(layout.summary),
                "has_meta": os.path.isfile(layout.meta),
            }
        )
    return result


def export_detail(root: str, date: str) -> dict:
    root = root_or_400(root)
    require_date(date)
    layout = DayLayout(root, date)
    if not os.path.isdir(layout.day):
        raise FileNotFoundError(f"归档日期目录不存在：{date}")
    meta = load_json(layout.meta, None)
    if meta is None:
        raise FileNotFoundError(f"meta.json 不存在或损坏：{date}")
    summary = ""
    if os.path.isfile(layout.summary):
        with open(layout.summary, encoding="utf-8") as handle:
            summary = handle.read()
    return {
        "date": date,
        "day_dir": layout.day,
        "songs_dir": layout.songs,
        "covers_dir": layout.covers,
        "lyrics_dir": layout.lyrics,
        "meta": meta,
        "summary": summary,
    }


def list_raw(root: str, date: str) -> dict:
    root = root_or_400(root)
    require_date(date)
    base = raw_date_dir(root, date)
    if not os.path.isdir(base):
        return {"date": date, "dir": base, "exists": False, "items": []}

    items = []
    for name in sorted(os.listdir(base)):
        seq_dir = os.path.join(base, name)
        if not (os.path.isdir(seq_dir) and name.startswith("seq_")):
            continue
        try:
            seq = int(name.split("_", 1)[1])
        except (IndexError, ValueError):
            continue

        def file_state(filename: str) -> dict:
            path = os.path.join(seq_dir, filename)
            if os.path.isfile(path):
                stat = os.stat(path)
                return {"exists": True, "bytes": stat.st_size, "mtime": stat.st_mtime}
            return {"exists": False}

        items.append(
            {
                "seq": seq,
                "dir": seq_dir,
                "send": file_state(f"{seq}.txt"),
                "final_lyric": file_state(f"lyric_final_{seq}.txt"),
                "asset": file_state(f"asset_{seq}.json"),
                "play": file_state(f"play_urls_{seq}.json"),
            }
        )
    items.sort(key=lambda x: x["seq"])
    return {"date": date, "dir": base, "exists": True, "items": items}


# --------------------------------------------------------------------------- #
# bridge / 外部程序
# --------------------------------------------------------------------------- #
def bridge_start(root: str, payload: dict) -> dict:
    root = root_or_400(root)
    port = int(payload.get("port") or DEFAULT_BRIDGE_PORT)
    if not (1024 <= port <= 65535):
        raise ValueError("端口应在 1024-65535")

    directory = (payload.get("dir") or "").strip()
    if not directory:
        date = require_date(str(payload.get("date", "")))
        seq = int(payload.get("seq"))
        directory = track_raw_dir(root, date, seq)
    directory = ensure_within_root(root, directory)
    return BRIDGES.start(directory, port)


def bridge_stop(port: int) -> dict:
    return {"stopped": BRIDGES.stop(int(port)), "port": int(port)}


def bridge_list() -> list[dict]:
    return BRIDGES.list()


def open_external(root: str, payload: dict) -> dict:
    root = root_or_400(root)
    target = str(payload.get("target", "root"))
    date = payload.get("date")
    seq = payload.get("seq")

    if target == "root":
        path = root
    elif target == "daily":
        path = daily_tracks_path(root)
    elif target == "exports":
        path = exports_dir(root)
    elif target == "reports":
        path = os.path.join(root, "reports", "lyric_stats")
    elif target == "docs":
        path = os.path.join(root, "docs")
    elif target == "day" and date:
        require_date(str(date))
        path = DayLayout(root, str(date)).day
    elif target == "raw_date" and date:
        require_date(str(date))
        path = raw_date_dir(root, str(date))
    elif target == "raw_seq" and date and seq is not None:
        require_date(str(date))
        path = track_raw_dir(root, str(date), int(seq))
    else:
        raise ValueError(f"不支持的打开目标：{target}")

    path = ensure_within_root(root, path)
    if not os.path.exists(path):
        # 目录类目标允许尚未创建（如未来日期的 raw seq），先创建再打开。
        if target in {"raw_date", "raw_seq", "day"}:
            os.makedirs(path, exist_ok=True)
        else:
            raise FileNotFoundError(path)

    select = bool(payload.get("select")) and os.path.isfile(path)
    if sys.platform == "win32":
        if select:
            subprocess.Popen(f'explorer /select,"{path}"')  # noqa: S602 - 本机受控路径
        else:
            os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])
    return {"opened": path, "select": select}


def open_miaoxiang() -> dict:
    webbrowser.open(MIAOXIANG_STUDIO_URL)
    return {"url": MIAOXIANG_STUDIO_URL}


def set_root(root: str) -> dict:
    if not settings.valid_root(root):
        raise ValueError("该目录不像项目根（缺少 data/daily_tracks.json、exports 或 pyproject.toml）")
    saved = settings.save_root(root)
    return {"root": saved, "need_restart": True}
