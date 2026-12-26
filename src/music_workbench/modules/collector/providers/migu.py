# -*- coding: utf-8 -*-
"""咪咕音乐采集 Provider：调用 py/migu_stats.py 并归一化输出。"""
from __future__ import annotations

import json
import os
from typing import Any

from ....config import AppPaths
from ....core.process import ProcessResult, run_command
from ..py import migu_stats
from .base import (
    OutputCallback,
    ProfileConflict,
    Provider,
    delta_pct,
    platform_data_dir,
    profile_locks,
    python_argv,
    python_script,
    read_csv_rows,
    read_json,
    sanitize_result,
    to_float,
    write_csv,
    write_json,
)
from .field_meta import build_field_meta

MIGU_STATUS_MAP = {
    "发布成功": "已上架",
    "发布中": "审核中",
    "发布失败": "未通过",
    "隐藏作品": "已下架",
}

MIGU_COLUMNS = [
    "统计日期", "运行时间", "作品数量", "总播放量", "总点赞量",
    "总收藏量", "总评论量", "总分享量",
]

SCRIPT = python_script("collector/py/migu_stats.py")


def map_status(raw: str) -> str:
    """咪咕原始状态 -> 工作台统一状态；未知值原样保留，不伪造。"""
    text = str(raw or "").strip()
    return MIGU_STATUS_MAP.get(text, text)


def _home(paths: AppPaths) -> str:
    return platform_data_dir(paths, "migu")


def _out_dir(paths: AppPaths) -> str:
    return os.path.join(_home(paths), "data")


def _env(paths: AppPaths) -> dict[str, str]:
    return {
        "MIGU_HOME": _home(paths),
        "MUSIC_WORKBENCH_ROOT": paths.root,
        "MIGU_PROFILE_DIR": migu_profile_dir(paths),
        "MIGU_OUT_DIR": _out_dir(paths),
        "MIGU_RAW_DIR": os.path.join(_out_dir(paths), "raw"),
        "MIGU_AUTH_FILE": os.path.join(_home(paths), "auth.json"),
        "PYTHONIOENCODING": "utf-8",
    }


def migu_profile_dir(paths: AppPaths) -> str:
    return os.path.join(paths.data(), "auth", "migu", "profile")


def _common_argv(paths: AppPaths) -> list[str]:
    return [
        "--home", _home(paths),
        "--profile-dir", migu_profile_dir(paths),
        "--out-dir", _out_dir(paths),
        "--raw-dir", os.path.join(_out_dir(paths), "raw"),
        "--auth-file", os.path.join(_home(paths), "auth.json"),
    ]


async def _call_script(args: list[str], timeout: float = 60.0) -> ProcessResult:
    return await run_command(
        args,
        cwd=os.path.dirname(SCRIPT),
        env={"PYTHONIOENCODING": "utf-8"},
        timeout=timeout,
    )


class MiguProvider(Provider):
    platform_id = "migu"
    label = "咪咕"

    def capabilities(self) -> dict[str, Any]:
        return {
            "supports_status": True,
            "supports_login": True,
            "supports_fetch": True,
            "supports_works_status": True,
            "fetch_timeout": 900.0,
            "login_timeout": 900.0,
        }

    def profile_dir(self, paths: AppPaths) -> str:
        return migu_profile_dir(paths)

    def field_meta(self, columns: list[str] | None = None) -> list[dict[str, Any]]:
        return build_field_meta(self.platform_id, columns)

    async def status(self, paths: AppPaths) -> dict[str, Any]:
        result = await _call_script(
            [*python_argv(paths, migu_stats_path()), *_common_argv(paths), "status", "--json"],
            timeout=30,
        )
        payload: dict[str, Any] = {}
        for line in result.stdout.splitlines():
            if line.startswith("STATUS_JSON:"):
                try:
                    payload = json.loads(line.split("STATUS_JSON:", 1)[1])
                except json.JSONDecodeError:
                    payload = {}
                break
        logged_in = bool(payload.get("logged_in", False))
        return {
            "platform": self.platform_id,
            "label": self.label,
            "logged_in": logged_in,
            "name": str(payload.get("name") or ""),
            "profile": migu_profile_dir(paths),
            "home": _home(paths),
            "last_fetch": self.last_fetch(paths),
            "capabilities": self.capabilities(),
            "reason": "" if logged_in else "咪咕登录态不存在或已失效，请前往【设置】登录",
        }

    def login_command(self, paths: AppPaths) -> tuple[list[str], dict[str, str]]:
        return (
            [*python_argv(paths, migu_stats_path()), *_common_argv(paths), "login", "--wait-login", "600"],
            _env(paths),
        )

    def fetch_command(self, paths: AppPaths) -> tuple[list[str], dict[str, str]]:
        # wait-login 仅 20 秒：后台采集不得卡在 600 秒登录等待
        return (
            [*python_argv(paths, migu_stats_path()), *_common_argv(paths), "collect", "--wait-login", "20"],
            _env(paths),
        )

    async def login(
        self,
        paths: AppPaths,
        on_output: OutputCallback | None = None,
        handle_holder: list | None = None,
        timeout: float | None = None,
        lock_owner: str | None = None,
    ) -> ProcessResult:
        owner = lock_owner or self.login_owner()
        try:
            profile_locks.acquire(migu_profile_dir(paths), owner)
        except ProfileConflict as exc:
            return ProcessResult(returncode=409, stdout="", stderr=str(exc))
        try:
            argv, env = self.login_command(paths)
            result = await run_command(
                argv,
                cwd=os.path.dirname(argv[0]),
                env=env,
                timeout=float(timeout or self.capabilities()["login_timeout"]),
                on_output=on_output,
                handle_holder=handle_holder,
            )
            return sanitize_result(result)
        finally:
            profile_locks.release(migu_profile_dir(paths), owner)

    async def fetch(
        self,
        paths: AppPaths,
        on_output: OutputCallback | None = None,
        handle_holder: list | None = None,
        timeout: float | None = None,
    ) -> ProcessResult:
        owner = f"fetch:{self.platform_id}"
        try:
            profile_locks.acquire(migu_profile_dir(paths), owner)
        except ProfileConflict as exc:
            return ProcessResult(returncode=409, stdout="", stderr=str(exc))
        try:
            status = await self.status(paths)
            if not status["logged_in"]:
                return ProcessResult(
                    returncode=1, stdout="",
                    stderr="咪咕登录态不存在或已失效，请先在工作台完成咪咕登录",
                )
            argv, env = self.fetch_command(paths)
            result = await run_command(
                argv,
                cwd=os.path.dirname(argv[0]),
                env=env,
                timeout=float(timeout or self.capabilities()["fetch_timeout"]),
                on_output=on_output,
                handle_holder=handle_holder,
            )
            if result.ok:
                self.normalize(paths)
            return sanitize_result(result)
        finally:
            profile_locks.release(migu_profile_dir(paths), owner)

    def normalize(self, paths: AppPaths) -> dict[str, Any]:
        """由 raw/*.json 快照（或历史记录.csv）组装 report.csv 与 latest.json。"""
        out_dir = _out_dir(paths)
        raw_dir = os.path.join(out_dir, "raw")
        snapshots = []
        if os.path.isdir(raw_dir):
            for name in sorted(os.listdir(raw_dir)):
                if not name.endswith(".json"):
                    continue
                snap = read_json(os.path.join(raw_dir, name), {})
                if isinstance(snap, dict):
                    snapshots.append(snap)
        snapshots.sort(key=lambda s: str(s.get("date") or ""))

        rows: list[dict[str, Any]] = []
        status_counts: dict[str, int] = {}
        if snapshots:
            for snap in snapshots:
                worked = migu_stats.normalize_all(
                    snap.get("audio") or [], snap.get("video") or []
                )
                totals = {
                    "作品数量": len(worked),
                    "总播放量": sum(int(r.get("播放量") or 0) for r in worked),
                    "总点赞量": sum(int(r.get("点赞量") or 0) for r in worked),
                    "总收藏量": sum(int(r.get("收藏量") or 0) for r in worked),
                    "总评论量": sum(int(r.get("评论量") or 0) for r in worked),
                    "总分享量": sum(int(r.get("分享量") or 0) for r in worked),
                }
                rows.append({
                    "统计日期": str(snap.get("date") or ""),
                    "运行时间": str(snap.get("fetchedAt") or ""),
                    **totals,
                })
                status_counts = {}
                for r in worked:
                    key = map_status(r.get("状态", ""))
                    status_counts[key] = status_counts.get(key, 0) + 1
        else:
            # 兜底：仅存在历史记录.csv 时按日期聚合
            hist = read_csv_rows(os.path.join(out_dir, "历史记录.csv"))
            by_date: dict[str, list[dict]] = {}
            for item in hist:
                by_date.setdefault(str(item.get("日期") or ""), []).append(item)
            for date in sorted(by_date):
                group = by_date[date]
                rows.append({
                    "统计日期": date,
                    "运行时间": "",
                    "作品数量": len(group),
                    "总播放量": sum(int(to_float(r.get("播放量"), 0) or 0) for r in group),
                    "总点赞量": sum(int(to_float(r.get("点赞量"), 0) or 0) for r in group),
                    "总收藏量": sum(int(to_float(r.get("收藏量"), 0) or 0) for r in group),
                    "总评论量": sum(int(to_float(r.get("评论量"), 0) or 0) for r in group),
                    "总分享量": sum(int(to_float(r.get("分享量"), 0) or 0) for r in group),
                })
                status_counts = {}
                for r in group:
                    key = map_status(r.get("状态", ""))
                    status_counts[key] = status_counts.get(key, 0) + 1

        write_csv(self.report_path(paths), rows, MIGU_COLUMNS)
        latest = rows[-1] if rows else {}
        summary = {
            "platform": self.platform_id,
            "date": latest.get("统计日期", ""),
            "updated_at": latest.get("运行时间", ""),
            "columns": MIGU_COLUMNS,
            "rows": rows,
            "status_counts": status_counts,
        }
        write_json(self.latest_path(paths), summary)
        return summary

    def report(self, paths: AppPaths) -> dict[str, Any]:
        rows = read_csv_rows(self.report_path(paths))
        return {"columns": list(MIGU_COLUMNS), "rows": rows, "platform": self.platform_id}

    def playback(self, paths: AppPaths) -> dict[str, Any]:
        rows = read_csv_rows(self.report_path(paths))
        if not rows:
            return {"available": False, "reason": "咪咕暂无采集数据", "cards": [], "date": "", "updated_at": ""}
        latest, prev = rows[-1], rows[-2] if len(rows) >= 2 else {}
        specs = [
            ("总播放量", "总播放量"),
            ("总点赞量", "总点赞量"),
            ("总收藏量", "总收藏量"),
            ("总分享量", "总分享量"),
        ]
        cards = []
        for label, field in specs:
            cur = to_float(latest.get(field))
            old = to_float(prev.get(field))
            cards.append({"label": label, "value": cur or 0.0, "delta": delta_pct(cur, old), "cover": ""})
        return {
            "available": True,
            "cards": cards,
            "date": str(latest.get("统计日期") or ""),
            "updated_at": str(latest.get("运行时间") or ""),
        }

    def trend(self, paths: AppPaths) -> dict[str, Any]:
        rows = read_csv_rows(self.report_path(paths))
        points = [
            {
                "date": str(r.get("统计日期") or ""),
                "total": to_float(r.get("总播放量"), 0.0),
                "likes": to_float(r.get("总点赞量"), 0.0),
                "favorites": to_float(r.get("总收藏量"), 0.0),
            }
            for r in rows
        ]
        return {"points": points}

    def works_status(self, paths: AppPaths) -> dict[str, Any]:
        latest = read_json(self.latest_path(paths), {}) or {}
        counts = latest.get("status_counts") or {}
        if not counts:
            return {"available": False, "reason": "咪咕暂无采集数据",
                    "platform": self.platform_id, "statuses": []}
        labels = ("已上架", "未通过", "已下架", "审核中")
        return {
            "available": True,
            "platform": self.platform_id,
            "date": str(latest.get("date") or ""),
            "updated_at": str(latest.get("updated_at") or ""),
            "all": sum(int(counts.get(k, 0) or 0) for k in labels) + int(counts.get("未知", 0) or 0),
            "待授权": 0,
            "statuses": [{"label": k, "count": int(counts.get(k, 0) or 0)} for k in labels],
        }


def migu_stats_path() -> str:
    return SCRIPT
