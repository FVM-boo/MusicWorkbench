# -*- coding: utf-8 -*-
"""腾讯音乐人采集 Provider：调用 py/tme_stats.py 并归一化播放口径。"""
from __future__ import annotations

import json
import os
from typing import Any

from ....config import AppPaths
from ....core.process import ProcessResult, run_command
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

TENCENT_COLUMNS = [
    "统计日期", "运行时间", "近1天", "近7天", "近30天", "近90天",
    "累计播放", "昨日播放", "近1天作品播放", "近7天作品播放",
    "近30天作品播放", "近90天作品播放",
]

WINDOWS = (1, 7, 30, 90)
SCRIPT = python_script("collector/py/tme_stats.py")


def _home(paths: AppPaths) -> str:
    return platform_data_dir(paths, "tencent")


def tencent_auth_file(paths: AppPaths) -> str:
    return os.path.join(paths.data(), "auth", "tencent", "auth.json")


def tencent_profile_dir(paths: AppPaths) -> str:
    return os.path.join(paths.data(), "auth", "tencent", "profile")


def _env(paths: AppPaths) -> dict[str, str]:
    return {
        "TME_STATS_HOME": _home(paths),
        "MUSIC_WORKBENCH_ROOT": paths.root,
        "TME_AUTH_FILE": tencent_auth_file(paths),
        "TME_PROFILE_DIR": tencent_profile_dir(paths),
        "PYTHONIOENCODING": "utf-8",
    }


def _common_argv(paths: AppPaths) -> list[str]:
    return [
        "--home", _home(paths),
        "--auth-file", tencent_auth_file(paths),
        "--profile-dir", tencent_profile_dir(paths),
        "--raw-dir", os.path.join(_home(paths), "raw"),
        "--out-dir", os.path.join(_home(paths), "output"),
    ]


def _num(value: Any) -> float | int | str:
    if value is None or value == "":
        return ""
    num = to_float(value)
    if num is None:
        return ""
    return int(num) if float(num).is_integer() else num


def _detail_sum(run: dict[str, Any], days: int) -> float | int | str:
    win = (run.get("data") or {}).get(str(days)) or {}
    items = (win.get("platforms") or {}).get("all") or []
    if not items:
        return ""
    total = sum(float(to_float(r.get("播放量"), 0) or 0) for r in items)
    return int(total) if float(total).is_integer() else total


def _window_value(run: dict[str, Any], days: int) -> float | int | str:
    """优先取每日趋势窗口合计；缺失时用作品明细合计兜底，绝不填 0。"""
    ts = (run.get("trend_sums") or {}).get(str(days)) or {}
    val = ts.get("total")
    if val is not None and val != "":
        return _num(val)
    return _detail_sum(run, days)


def _run_files(paths: AppPaths) -> list[str]:
    raw_dir = os.path.join(_home(paths), "raw")
    if not os.path.isdir(raw_dir):
        return []
    files = [
        os.path.join(raw_dir, name)
        for name in sorted(os.listdir(raw_dir))
        if name.startswith("run_") and name.endswith(".json")
    ]
    return files


class TencentProvider(Provider):
    platform_id = "tencent"
    label = "腾讯"

    def capabilities(self) -> dict[str, Any]:
        return {
            "supports_status": True,
            "supports_login": True,
            "supports_fetch": True,
            "supports_works_status": False,
            "fetch_timeout": 1800.0,
            "login_timeout": 360.0,
        }

    def profile_dir(self, paths: AppPaths) -> str:
        return tencent_profile_dir(paths)

    def field_meta(self, columns: list[str] | None = None) -> list[dict[str, Any]]:
        return build_field_meta(self.platform_id, columns)

    async def status(self, paths: AppPaths) -> dict[str, Any]:
        result = await run_command(
            [*python_argv(paths, SCRIPT), *_common_argv(paths), "status", "--json"],
            cwd=os.path.dirname(SCRIPT),
            env=_env(paths),
            timeout=30,
        )
        payload: dict[str, Any] = {}
        for line in sanitize_result(result).stdout.splitlines():
            if line.startswith("STATUS_JSON:"):
                try:
                    payload = json.loads(line.split("STATUS_JSON:", 1)[1])
                except json.JSONDecodeError:
                    payload = {}
                break
        # 昵称无法从接口可靠获取，始终为空，不伪造账号名
        logged_in = bool(payload.get("logged_in", False))
        return {
            "platform": self.platform_id,
            "label": self.label,
            "logged_in": logged_in,
            "name": "",
            "profile": tencent_profile_dir(paths),
            "auth_file": tencent_auth_file(paths),
            "data_date": str(payload.get("data_date") or ""),
            "last_fetch": self.last_fetch(paths),
            "capabilities": self.capabilities(),
            "reason": "" if logged_in else "腾讯登录态不存在或已失效，请前往【设置】重新登录",
        }

    def login_command(self, paths: AppPaths) -> tuple[list[str], dict[str, str]]:
        return (
            [*python_argv(paths, SCRIPT), *_common_argv(paths), "login", "--timeout", "300"],
            _env(paths),
        )

    def import_browser_command(self, paths: AppPaths) -> tuple[list[str], dict[str, str]]:
        """显式可选：从本机 Edge/Chrome 导入 Token（绝不自动调用）。"""
        return ([*python_argv(paths, SCRIPT), *_common_argv(paths), "import-browser"], _env(paths))

    def fetch_command(self, paths: AppPaths) -> tuple[list[str], dict[str, str]]:
        return ([*python_argv(paths, SCRIPT), *_common_argv(paths), "collect"], _env(paths))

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
            profile_locks.acquire(tencent_profile_dir(paths), owner)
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
            profile_locks.release(tencent_profile_dir(paths), owner)

    async def fetch(
        self,
        paths: AppPaths,
        on_output: OutputCallback | None = None,
        handle_holder: list | None = None,
        timeout: float | None = None,
    ) -> ProcessResult:
        owner = f"fetch:{self.platform_id}"
        try:
            profile_locks.acquire(tencent_profile_dir(paths), owner)
        except ProfileConflict as exc:
            return ProcessResult(returncode=409, stdout="", stderr=str(exc))
        try:
            status = await self.status(paths)
            if not status["logged_in"]:
                return ProcessResult(
                    returncode=1, stdout="",
                    stderr="腾讯登录态不存在或已失效，请重新登录（不会自动扫描系统浏览器）",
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
            profile_locks.release(tencent_profile_dir(paths), owner)

    def normalize(self, paths: AppPaths) -> dict[str, Any]:
        """由 raw/run_*.json 组装 1/7/30/90 天播放量、累计播放、昨日播放。"""
        runs = []
        for path in _run_files(paths):
            data = read_json(path, {})
            if isinstance(data, dict) and data.get("data_date"):
                runs.append(data)
        runs.sort(key=lambda r: (str(r.get("collected_at") or ""), str(r.get("data_date") or "")))

        rows: list[dict[str, Any]] = []
        for run in runs:
            overview = run.get("overview") or {}
            cum = (overview.get("cumulativePlayCnt") or {}).get("total")
            yday = (overview.get("yesterdayPlayCnt") or {}).get("total")
            rows.append({
                "统计日期": str(run.get("data_date") or ""),
                "运行时间": str(run.get("collected_at") or ""),
                "近1天": _window_value(run, 1),
                "近7天": _window_value(run, 7),
                "近30天": _window_value(run, 30),
                "近90天": _window_value(run, 90),
                "累计播放": _num(cum),
                "昨日播放": _num(yday),
                "近1天作品播放": _detail_sum(run, 1),
                "近7天作品播放": _detail_sum(run, 7),
                "近30天作品播放": _detail_sum(run, 30),
                "近90天作品播放": _detail_sum(run, 90),
            })

        write_csv(self.report_path(paths), rows, TENCENT_COLUMNS)
        latest = rows[-1] if rows else {}
        last_run = runs[-1] if runs else {}
        summary = {
            "platform": self.platform_id,
            "date": latest.get("统计日期", ""),
            "updated_at": latest.get("运行时间", ""),
            "columns": TENCENT_COLUMNS,
            "rows": rows,
            "trend": last_run.get("trend") or [],
        }
        write_json(self.latest_path(paths), summary)
        return summary

    def report(self, paths: AppPaths) -> dict[str, Any]:
        rows = read_csv_rows(self.report_path(paths))
        return {"columns": list(TENCENT_COLUMNS), "rows": rows, "platform": self.platform_id}

    def playback(self, paths: AppPaths) -> dict[str, Any]:
        rows = read_csv_rows(self.report_path(paths))
        if not rows:
            return {"available": False, "reason": "腾讯暂无采集数据", "cards": [], "date": "", "updated_at": ""}
        latest, prev = rows[-1], rows[-2] if len(rows) >= 2 else {}
        cards = []
        for days in WINDOWS:
            field = f"近{days}天"
            cur = to_float(latest.get(field))
            old = to_float(prev.get(field))
            cards.append({
                "label": field,
                "value": cur or 0.0,
                "delta": delta_pct(cur, old),
                "cover": "",
            })
        return {
            "available": True,
            "cards": cards,
            "date": str(latest.get("统计日期") or ""),
            "updated_at": str(latest.get("运行时间") or ""),
            "cumulative": _num(latest.get("累计播放")),
            "yesterday": _num(latest.get("昨日播放")),
        }

    def trend(self, paths: AppPaths) -> dict[str, Any]:
        latest = read_json(self.latest_path(paths), {}) or {}
        points = []
        for item in latest.get("trend") or []:
            if not isinstance(item, dict):
                continue
            points.append({
                "date": str(item.get("date") or ""),
                "total": _num(item.get("total")),
                "qyin": _num(item.get("qyin")),
                "kugou": _num(item.get("kugou")),
                "kuwo": _num(item.get("kuwo")),
            })
        return {"points": points}

    def works_status(self, paths: AppPaths) -> dict[str, Any]:
        return {
            "available": False,
            "reason": "腾讯采集暂不提供作品状态",
            "platform": self.platform_id,
            "statuses": [],
        }
