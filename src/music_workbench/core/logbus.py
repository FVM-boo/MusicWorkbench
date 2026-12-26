# -*- coding: utf-8 -*-
"""日志总线：统一汇集三模块运行日志，落盘到工作台 logs 目录。

* 按天分模块日志：logs/YYYYMMDD_<module>.log
* 每个任务的完整运行日志：logs/runs/YYYYMMDD_<job_id>_<module>_<action>.log
  成功与失败都会完整保留，超过 30 天后由启动时/写入时的清理逻辑自动删除。
"""
from __future__ import annotations

import os
import re
import threading
import time
from datetime import datetime, timedelta
from typing import Callable

Subscriber = Callable[[str, str, str], None]  # (module, level, line) -> None

LOG_RETENTION_DAYS = 30
_CLEANUP_INTERVAL = 3600  # 最多每小时检查一次过期日志
_DATE_PREFIX = re.compile(r"^(\d{8})_")


def _expired_by_name(path: str, cutoff: datetime) -> bool:
    """按文件名 YYYYMMDD 前缀判断日志是否过期；无日期前缀则回退到修改时间。"""
    name = os.path.basename(path)
    match = _DATE_PREFIX.match(name)
    if match:
        try:
            day = datetime.strptime(match.group(1), "%Y%m%d")
            return day < cutoff
        except ValueError:
            pass
    try:
        return datetime.fromtimestamp(os.path.getmtime(path)) < cutoff
    except OSError:
        return False


def cleanup_logs(log_dir: str | None, days: int = LOG_RETENTION_DAYS) -> int:
    """清理 log_dir 及其 runs/ 子目录中超过 days 天的 .log 文件，返回删除数量。"""
    if not log_dir or not os.path.isdir(log_dir):
        return 0
    cutoff = datetime.now() - timedelta(days=days)
    removed = 0
    targets = [log_dir, os.path.join(log_dir, "runs")]
    for folder in targets:
        if not os.path.isdir(folder):
            continue
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            if not name.endswith(".log"):
                continue
            path = os.path.join(folder, name)
            if not os.path.isfile(path):
                continue
            if _expired_by_name(path, cutoff):
                try:
                    os.remove(path)
                    removed += 1
                except OSError:
                    pass
    return removed


class LogBus:
    def __init__(self, log_dir: str | None = None) -> None:
        self.log_dir = log_dir
        self._subscribers: list[Subscriber] = []
        self._lock = threading.Lock()
        self._last_cleanup = 0.0
        if log_dir:
            os.makedirs(log_dir, exist_ok=True)
            os.makedirs(os.path.join(log_dir, "runs"), exist_ok=True)
            cleanup_logs(log_dir)

    def subscribe(self, fn: Subscriber) -> None:
        with self._lock:
            if fn not in self._subscribers:
                self._subscribers.append(fn)

    def unsubscribe(self, fn: Subscriber) -> None:
        with self._lock:
            if fn in self._subscribers:
                self._subscribers.remove(fn)

    def emit(self, module: str, level: str, line: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        formatted = f"[{ts}] [{module}] {line}"
        with self._lock:
            subscribers = list(self._subscribers)
        for fn in subscribers:
            try:
                fn(module, level, formatted)
            except Exception:
                pass
        self._write(module, formatted)

    def _write(self, module: str, formatted: str) -> None:
        if not self.log_dir:
            return
        try:
            path = os.path.join(
                self.log_dir, f"{datetime.now().strftime('%Y%m%d')}_{module}.log"
            )
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(formatted + "\n")
        except OSError:
            pass
        self._maybe_cleanup()

    def _maybe_cleanup(self) -> None:
        now = time.monotonic()
        if now - self._last_cleanup < _CLEANUP_INTERVAL:
            return
        self._last_cleanup = now
        cleanup_logs(self.log_dir)

    # ---- 单任务完整运行日志（30 天自动清理）----

    def _run_log_path(self, job_id: str, module: str | None = None, action: str | None = None) -> str | None:
        if not self.log_dir or not re.fullmatch(r"[0-9a-f]{12}", job_id or ""):
            return None
        runs_dir = os.path.join(self.log_dir, "runs")
        os.makedirs(runs_dir, exist_ok=True)
        if module is not None and action is not None:
            safe_mod = re.sub(r"[^a-zA-Z0-9_-]", "_", module)[:32]
            safe_act = re.sub(r"[^a-zA-Z0-9_-]", "_", action)[:32]
            return os.path.join(
                runs_dir, f"{datetime.now().strftime('%Y%m%d')}_{job_id}_{safe_mod}_{safe_act}.log"
            )
        try:
            for name in os.listdir(runs_dir):
                if f"_{job_id}_" in name and name.endswith(".log"):
                    return os.path.join(runs_dir, name)
        except OSError:
            pass
        return None

    def init_run_log(self, job_id: str, module: str, action: str, created_at: str) -> None:
        path = self._run_log_path(job_id, module, action)
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(f"=== 任务 {job_id} | {module} / {action} | 开始 {created_at} ===\n")
        except OSError:
            pass

    def append_run_log(self, job_id: str, line: str) -> None:
        path = self._run_log_path(job_id)
        if not path:
            return
        try:
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except OSError:
            pass

    def finish_run_log(self, job_id: str, status: str, error: str = "") -> None:
        path = self._run_log_path(job_id)
        if not path:
            return
        try:
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(f"=== 任务结束 | 状态 {status} | {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ===\n")
                if error:
                    fh.write(f"错误：{error}\n")
        except OSError:
            pass
        self._maybe_cleanup()

    def read_run_log(self, job_id: str) -> list[str]:
        path = self._run_log_path(job_id)
        if not path:
            return []
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                return fh.read().splitlines()
        except OSError:
            return []


bus = LogBus()
