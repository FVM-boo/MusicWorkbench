# -*- coding: utf-8 -*-
"""汽水音乐人采集 Provider：真实登录态校验 + 统计快照落盘。

L1 唯一事实源：能力、状态、采集、报表字段元数据均由此 Provider 暴露。
登录态沿用 <业务根>/data/auth/qishui/state.json 与 cookie.txt；
Cookie / msToken / UserID / ShortID 绝不进入日志、报表列或接口响应。
"""
from __future__ import annotations

import os
from typing import Any

from ....config import AppPaths
from ....core.process import ProcessResult
from ..py import qishui_stats
from .base import (
    OutputCallback,
    ProfileConflict,
    Provider,
    platform_data_dir,
    profile_locks,
    python_argv,
    python_script,
    read_csv_rows,
    sanitize_output,
    to_float,
)

LOGIN_GUIDE = "汽水登录态不存在或已失效，请前往【设置】→「登录妙响」重新登录"
USER_INFO_URL = qishui_stats.QISHUI_BASE + "/studio_api/user/info"


def _node():
    from .. import adapter as node_adapter  # 延迟导入，避免循环依赖
    return node_adapter


def _from_core_env(paths: AppPaths, overrides: dict[str, str] | None = None) -> dict[str, str]:
    from ....core.process_env import child_env
    return child_env(overrides or {})


class QishuiProvider(Provider):
    platform_id = "qishui"
    label = "汽水"

    def capabilities(self) -> dict[str, Any]:
        return {
            "supports_status": True,
            "supports_login": True,
            "supports_fetch": True,
            "supports_works_status": False,
            "fetch_timeout": 180.0,
            "login_timeout": 600.0,
        }

    def profile_dir(self, paths: AppPaths) -> str:
        return os.path.join(paths.data(), "auth", "qishui")

    def lock_key(self, paths: AppPaths) -> str:
        return self.profile_dir(paths)

    def field_meta(self, columns: list[str] | None = None) -> list[dict[str, Any]]:
        from .field_meta import build_field_meta
        return build_field_meta(self.platform_id, columns)

    async def status(self, paths: AppPaths) -> dict[str, Any]:
        """以 /studio_api/user/info 真实返回判定登录态，不凭文件存在。"""
        base = {
            "platform": self.platform_id,
            "label": self.label,
            "logged_in": False,
            "name": "",
            "profile": self.profile_dir(paths),
            "last_fetch": self.last_fetch(paths),
            "capabilities": self.capabilities(),
            "reason": LOGIN_GUIDE,
        }
        cookie = qishui_stats.read_cookie_header(paths.root)
        if not cookie:
            return base
        try:
            payload = await _async_user_info(cookie)
        except Exception:  # noqa: BLE001
            return base
        resp = payload.get("baseResp") or {}
        info = payload.get("data")
        try:
            code = int(resp.get("errorCode")) if resp.get("errorCode") not in (None, "") else -1
        except (TypeError, ValueError):
            code = -1
        if code != 0 or not isinstance(info, dict) or not info:
            return base
        name = info.get("NickName") or (info.get("userInfo") or {}).get("nickName") or ""
        return {
            **base,
            "logged_in": True,
            "name": str(name),
            "reason": "",
        }

    def login_command(self, paths: AppPaths) -> tuple[list[str], dict[str, str]]:
        node = _node()
        return (
            [node._node_exe(paths), os.path.join(paths.collector_src(), "scripts", "login-user.js"), "qishui"],
            _from_core_env(paths, {
                **node._child_env(paths),
                "MW_AUTH_DIR": os.path.join(paths.data(), "auth"),
            }),
        )

    def fetch_command(self, paths: AppPaths) -> tuple[list[str], dict[str, str]]:
        """CLI 兜底：独立脚本直接采集并落盘；常规路径由 fetch() 持锁调用。"""
        return (
            [*python_argv(paths, python_script("collector/py/qishui_stats.py")),
             "--root", paths.root, "collect"],
            {"PYTHONIOENCODING": "utf-8", "MUSIC_WORKBENCH_ROOT": paths.root},
        )

    def normalize(
        self,
        paths: AppPaths,
        snapshot: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """写 report.csv（8 列）与 latest.json（含 reason、settlement）。"""
        if snapshot is None:
            snapshot = qishui_stats.collect_snapshot(
                cookie_header=qishui_stats.read_cookie_header(paths.root),
                ms_token=qishui_stats.read_ms_token(paths.root),
            )
        report_path = self.report_path(paths)
        existing = read_csv_rows(report_path)
        return qishui_stats.write_snapshot(report_path, self.latest_path(paths), snapshot, existing)

    async def fetch(
        self,
        paths: AppPaths,
        on_output: OutputCallback | None = None,
        handle_holder: list | None = None,
        timeout: float | None = None,
    ) -> ProcessResult:
        owner = f"fetch:{self.platform_id}"
        try:
            profile_locks.acquire(self.lock_key(paths), owner)
        except ProfileConflict as exc:
            return ProcessResult(returncode=409, stdout="", stderr=str(exc))
        try:
            status = await self.status(paths)
            if not status["logged_in"]:
                return ProcessResult(returncode=1, stdout="", stderr=status["reason"])
            if on_output:
                on_output("stdout", "=== 平台 汽水 开始采集 ===")
            snapshot = qishui_stats.collect_snapshot(
                cookie_header=qishui_stats.read_cookie_header(paths.root),
                ms_token=qishui_stats.read_ms_token(paths.root),
                timeout=float(timeout or 10.0),
            )
            summary = self.normalize(paths, snapshot)
            reason = str(summary.get("reason") or "")
            stdout = "=== 汽水统计快照采集完成 ==="
            if on_output:
                on_output("stdout", stdout)
                if reason:
                    on_output("stderr", sanitize_output(reason))
            return ProcessResult(
                returncode=0 if snapshot.get("stats_ok") else 1,
                stdout=stdout,
                stderr=sanitize_output(reason),
            )
        finally:
            profile_locks.release(self.lock_key(paths), owner)

    def report(self, paths: AppPaths) -> dict[str, Any]:
        rows = read_csv_rows(self.report_path(paths))
        return {
            "columns": list(qishui_stats.QISHUI_COLUMNS),
            "rows": rows,
            "platform": self.platform_id,
            "reason": str((_read_latest(paths)).get("reason") or ""),
        }

    def playback(self, paths: AppPaths) -> dict[str, Any]:
        rows = read_csv_rows(self.report_path(paths))
        if not rows:
            return {"available": False, "reason": "汽水暂无采集数据", "cards": [],
                    "date": "", "updated_at": ""}
        latest, prev = rows[-1], rows[-2] if len(rows) >= 2 else {}
        specs = [
            ("近7天汽水播放量", "近7天汽水播放量"),
            ("汽水热度指数", "汽水热度指数"),
            ("抖音投稿量", "抖音投稿量"),
            ("抖音视频播放量", "抖音视频播放量"),
        ]
        cards = [
            {"label": label, "value": to_float(latest.get(field)), "delta": None, "cover": ""}
            for label, field in specs
        ]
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
                "total": to_float(r.get("近7天汽水播放量")),
                "lunaPopularity": to_float(r.get("汽水热度指数")),
                "douyinPopularity": to_float(r.get("douyinPopularity")),
            }
            for r in rows
        ]
        return {"points": points}

    def works_status(self, paths: AppPaths) -> dict[str, Any]:
        return {
            "available": False,
            "reason": "汽水采集暂不提供作品状态",
            "platform": self.platform_id,
            "statuses": [],
        }


async def _async_user_info(cookie: str) -> dict[str, Any]:
    """实际请求 /studio_api/user/info；默认可经 patch qishui_stats.request_json 替换。"""
    import asyncio
    return await asyncio.to_thread(
        qishui_stats.request_json,
        USER_INFO_URL,
        headers=qishui_stats._headers(cookie),
        timeout=8.0,
    )


def _read_latest(paths: AppPaths) -> dict[str, Any]:
    from .base import read_json
    return read_json(os.path.join(platform_data_dir(paths, "qishui"), "data", "latest.json"), {}) or {}
