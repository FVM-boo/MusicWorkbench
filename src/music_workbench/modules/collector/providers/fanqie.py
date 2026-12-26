# -*- coding: utf-8 -*-
"""番茄采集 Provider：完全保留既有 Node 采集器路径与列名口径。"""
from __future__ import annotations

import csv
import os
from typing import Any

from ....config import AppPaths
from ....core.process import ProcessResult
from ....core.process_env import child_env
from .base import (
    OutputCallback,
    Provider,
    delta_pct,
    platform_data_dir,
    read_csv_rows,
    to_float,
)
from .field_meta import build_field_meta

FANQIE_COLUMNS = [
    "统计日期", "运行时间", "近1天", "近7天", "近30天", "近90天",
    "覆盖1", "覆盖7", "覆盖30", "覆盖90", "累计作品指数",
]


def _node():
    from .. import adapter as node_adapter  # 延迟导入，避免循环依赖
    return node_adapter


def _fanqie_state_files(paths: AppPaths) -> list[str]:
    env = _node()._child_env(paths)
    platforms_dir = env.get("COLLECTOR_PLATFORMS_DIR", "")
    return [
        os.path.join(paths.data(), "auth", "fanqie", "state.json"),
        os.path.join(platforms_dir, "fanqie", "config", "storage-state.json"),
        os.path.join(platforms_dir, "fanqie", "config", "cookie.txt"),
    ]


class FanqieProvider(Provider):
    platform_id = "fanqie"
    label = "番茄"

    def capabilities(self) -> dict[str, Any]:
        return {
            "supports_status": True,
            "supports_login": True,
            "supports_fetch": True,
            "supports_works_status": True,
            "fetch_timeout": 300.0,
            "login_timeout": 600.0,
        }

    def field_meta(self, columns: list[str] | None = None) -> list[dict[str, Any]]:
        return build_field_meta(self.platform_id, columns)

    async def status(self, paths: AppPaths) -> dict[str, Any]:
        logged_in = any(os.path.isfile(p) for p in _fanqie_state_files(paths))
        return {
            "platform": self.platform_id,
            "label": self.label,
            "logged_in": logged_in,
            "name": "",
            "profile": os.path.join(paths.data(), "auth", "fanqie"),
            "last_fetch": self.last_fetch(paths),
            "capabilities": self.capabilities(),
            "reason": "" if logged_in else "番茄登录态不存在或已失效，请前往【设置】登录",
        }

    def login_command(self, paths: AppPaths) -> tuple[list[str], dict[str, str]]:
        node = _node()
        env = child_env({
            **node._child_env(paths),
            "MW_AUTH_DIR": os.path.join(paths.data(), "auth"),
        })
        return (
            [node._node_exe(paths), os.path.join(paths.collector_src(), "scripts", "login-user.js"), "fanqie"],
            env,
        )

    def fetch_command(self, paths: AppPaths) -> tuple[list[str], dict[str, str]]:
        node = _node()
        return (
            [node._node_exe(paths), os.path.join(paths.collector_src(), "scripts", "cli.js"), "fetch", "fanqie"],
            node._child_env(paths),
        )

    def normalize(self, paths: AppPaths) -> dict[str, Any]:
        """番茄 CSV 由 Node 采集器直接写出，此处只刷新 latest.json。"""
        rows = self.report(paths)["rows"]
        summary = {
            "platform": self.platform_id,
            "date": str(rows[-1].get("统计日期") or "") if rows else "",
            "updated_at": str(rows[-1].get("运行时间") or "") if rows else "",
            "columns": self.report(paths)["columns"],
            "rows": rows,
        }
        from .base import write_json
        write_json(self.latest_path(paths), summary)
        return summary

    async def login(
        self,
        paths: AppPaths,
        on_output: OutputCallback | None = None,
        handle_holder: list | None = None,
        timeout: float | None = None,
    ) -> ProcessResult:
        return await _node()._node_login(
            paths, platform="fanqie", on_output=on_output,
            timeout=float(timeout or self.capabilities()["login_timeout"]),
            handle_holder=handle_holder,
        )

    async def fetch(
        self,
        paths: AppPaths,
        on_output: OutputCallback | None = None,
        handle_holder: list | None = None,
        timeout: float | None = None,
    ) -> ProcessResult:
        return await _node()._node_fetch(
            paths, platform="fanqie", on_output=on_output,
            timeout=float(timeout or self.capabilities()["fetch_timeout"]),
            handle_holder=handle_holder,
        )

    def report(self, paths: AppPaths) -> dict[str, Any]:
        rows = _node().read_report(paths, "fanqie")
        columns = list(FANQIE_COLUMNS)
        path = self.report_path(paths)
        if os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8-sig", newline="") as fh:
                    header = next(csv.reader(fh), [])
                if header:
                    columns = list(header)
            except (OSError, csv.Error, StopIteration):
                pass
        return {"columns": columns, "rows": rows, "platform": self.platform_id}

    def playback(self, paths: AppPaths) -> dict[str, Any]:
        rows = _node().read_report(paths, "fanqie")
        latest = rows[-1] if rows else {}
        prev = rows[-2] if len(rows) >= 2 else {}

        def _delta(cur: float, old: float):
            if old == 0:
                return None
            return round((cur - old) / old * 100, 1)

        specs = [
            ("近1天", "近1天", "覆盖1"),
            ("近7天", "近7天", "覆盖7"),
            ("近30天", "近30天", "覆盖30"),
            ("近90天", "近90天", "覆盖90"),
        ]
        cards = []
        for label, field, cover_field in specs:
            cur = _to_float(latest.get(field))
            old = _to_float(prev.get(field))
            cards.append({
                "label": label,
                "value": cur,
                "delta": _delta(cur, old),
                "cover": latest.get(cover_field, ""),
            })
        return {
            "available": True,
            "cards": cards,
            "date": str(latest.get("统计日期", "")),
            "updated_at": str(latest.get("运行时间", "")),
        }

    def trend(self, paths: AppPaths) -> dict[str, Any]:
        rows = _node().read_report(paths, "fanqie")
        points = []
        for row in rows:
            try:
                points.append({
                    "date": row.get("统计日期", ""),
                    "d1": float(row.get("近1天", 0) or 0),
                    "d7": float(row.get("近7天", 0) or 0),
                    "d30": float(row.get("近30天", 0) or 0),
                    "cumulative": float(row.get("累计作品指数", 0) or 0),
                })
            except (TypeError, ValueError):
                continue
        return {"points": points}

    def works_status(self, paths: AppPaths) -> dict[str, Any]:
        data = _node().read_works_status(paths, "fanqie")
        return {
            "available": True,
            "platform": data.get("platform", "fanqie"),
            "date": data.get("date", ""),
            "updated_at": data.get("updated_at", ""),
            "all": int(data.get("all", 0) or 0),
            "待授权": int(data.get("待授权", 0) or 0),
            "statuses": [
                {"label": label, "count": int(data.get(label, 0) or 0)}
                for label in ("已上架", "未通过", "已下架", "审核中")
            ],
        }


def _to_float(value) -> float:
    return float(to_float(value, 0.0) or 0.0)
