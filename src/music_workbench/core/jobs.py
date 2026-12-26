# -*- coding: utf-8 -*-
"""任务状态机与任务管理器：统一登记、异步执行、取消、查询、历史留痕。

所有模块操作（采集/出歌/上传）都作为 Job 执行，前端只需轮询/订阅同一套接口。
"""
from __future__ import annotations

import asyncio
import json
import os
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from typing import Any, Awaitable, Callable

from .process import ProcessHandle, ProcessResult
from .logbus import LOG_RETENTION_DAYS, bus, cleanup_logs

# 任务状态
QUEUED = "queued"
RUNNING = "running"
SUCCEEDED = "succeeded"
FAILED = "failed"
CANCELLED = "cancelled"

TERMINAL_STATES = {SUCCEEDED, FAILED, CANCELLED}

# 任务历史与运行日志按 30 天保留，成功/失败全部保存；单条日志仅设极高的安全上限
MAX_PERSISTED_LOGS = 20000
MAX_JOB_LOGS = 20000

JobRunner = Callable[["Job", Callable[[str], None], list[ProcessHandle]], Awaitable[ProcessResult]]


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _parse_date(text: str) -> datetime | None:
    try:
        return datetime.strptime(text[:19], "%Y-%m-%d %H:%M:%S")
    except (ValueError, TypeError):
        return None


def _is_expired(job: Job, cutoff: datetime) -> bool:
    """仅对明确早于保留期的任务判定过期；无法解析时间的记录一律保留。"""
    ts = _parse_date(job.finished_at) or _parse_date(job.created_at)
    return ts is not None and ts < cutoff


@dataclass
class Job:
    id: str
    module: str
    action: str
    params: dict[str, Any] = field(default_factory=dict)
    status: str = QUEUED
    created_at: str = ""
    started_at: str = ""
    finished_at: str = ""
    logs: list[str] = field(default_factory=list)
    result: dict[str, Any] = field(default_factory=dict)
    error: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    def append_log(self, line: str) -> None:
        self.logs.append(line)
        if len(self.logs) > MAX_JOB_LOGS:
            self.logs = self.logs[-MAX_JOB_LOGS:]


_JOB_FIELDS = set(Job.__dataclass_fields__)


class JobManager:
    """任务管理器：进程内调度 + 可选 JSONL 历史落盘（跨重启保留）。"""

    def __init__(self, persist_path: str | None = None) -> None:
        self._jobs: dict[str, Job] = {}
        self._handles: dict[str, list[ProcessHandle]] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._persist_path: str | None = None
        if persist_path:
            self.set_persist_path(persist_path)

    def set_persist_path(self, path: str | None) -> None:
        """设置历史落盘路径并加载 30 天内记录；path=None 表示纯内存模式。"""
        self._persist_path = path
        if path:
            log_dir = os.path.dirname(path)
            if log_dir:
                bus.log_dir = log_dir
                os.makedirs(os.path.join(log_dir, "runs"), exist_ok=True)
                cleanup_logs(log_dir)
        if not path or not os.path.isfile(path):
            return
        cutoff = datetime.now() - timedelta(days=LOG_RETENTION_DAYS)
        records: dict[str, Job] = {}
        kept_lines: list[str] = []
        total_lines = 0
        try:
            with open(path, "r", encoding="utf-8") as fh:
                for line in fh:
                    total_lines += 1
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        data = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(data, dict) or not data.get("id"):
                        continue
                    job = Job(**{k: v for k, v in data.items() if k in _JOB_FIELDS})
                    if _is_expired(job, cutoff):
                        continue
                    kept_lines.append(line)
                    if job.status in (RUNNING, QUEUED):
                        job.status = FAILED
                        job.error = "工作台重启，上次任务已中断"
                        job.finished_at = job.finished_at or _now()
                    records[job.id] = job
            ordered = sorted(records.values(), key=lambda j: j.created_at, reverse=True)
            self._jobs.update({j.id: j for j in ordered})
            if len(kept_lines) < total_lines:
                tmp = path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as fh:
                    for line in kept_lines:
                        fh.write(line + "\n")
                os.replace(tmp, path)
        except OSError:
            pass

    def _rewrite_persist(self, keep_ids: set[str]) -> None:
        """按保留 ID 重写历史文件，使删除操作在重启后同样生效。"""
        if not self._persist_path or not os.path.isfile(self._persist_path):
            return
        try:
            kept: list[str] = []
            with open(self._persist_path, "r", encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        data = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(data, dict) and data.get("id") in keep_ids:
                        kept.append(line)
            tmp = self._persist_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                for line in kept:
                    fh.write(line + "\n")
            os.replace(tmp, self._persist_path)
        except OSError:
            pass

    def _persist(self, job: Job) -> None:
        """追加一条任务快照（提交时与终态时各写一次，避免高频 IO）。"""
        if not self._persist_path:
            return
        try:
            data = job.to_dict()
            if len(data.get("logs", [])) > MAX_PERSISTED_LOGS:
                data["logs"] = data["logs"][-MAX_PERSISTED_LOGS:]
            directory = os.path.dirname(self._persist_path)
            if directory:
                os.makedirs(directory, exist_ok=True)
            with open(self._persist_path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(data, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def submit(
        self,
        module: str,
        action: str,
        runner: JobRunner,
        params: dict[str, Any] | None = None,
    ) -> Job:
        job = Job(
            id=uuid.uuid4().hex[:12],
            module=module,
            action=action,
            params=params or {},
            created_at=_now(),
        )
        self._jobs[job.id] = job
        self._handles[job.id] = []
        bus.init_run_log(job.id, job.module, job.action, job.created_at)
        self._persist(job)
        task = asyncio.create_task(self._execute(job, runner))
        self._tasks[job.id] = task
        return job

    async def _execute(self, job: Job, runner: JobRunner) -> None:
        job.status = RUNNING
        job.started_at = _now()

        def emit(stream: str, line: str) -> None:
            """适配 run_command 的 on_output(stream, line) 双参数签名。"""
            job.append_log(line)
            bus.append_run_log(job.id, line)
            bus.emit(job.module, stream, line)

        early_finished = False
        try:
            result = await runner(job, emit, self._handles[job.id])
            if job.status in TERMINAL_STATES:
                # 运行中已提前终结（如填表完成但浏览器仍开着），保留终态与结果
                early_finished = True
                return
            job.result = {
                "returncode": result.returncode,
                "ok": result.ok,
                "timed_out": result.timed_out,
                "cancelled": result.cancelled,
                "platform_results": result.platform_results,
            }
            if result.ok:
                job.status = SUCCEEDED
            elif result.cancelled:
                job.status = CANCELLED
            else:
                job.status = FAILED
                job.error = result.stderr.strip()[-2000:] or f"进程退出码 {result.returncode}"
        except asyncio.CancelledError:
            if job.status in TERMINAL_STATES:
                early_finished = True
                return
            job.status = CANCELLED
            job.error = "任务已取消"
        except Exception as exc:  # noqa: BLE001
            if job.status in TERMINAL_STATES:
                early_finished = True
                return
            job.status = FAILED
            job.error = f"{type(exc).__name__}: {exc}"
            job.append_log(job.error)
            bus.append_run_log(job.id, job.error)
        finally:
            self._tasks.pop(job.id, None)
            if not early_finished:
                job.finished_at = _now()
                bus.finish_run_log(job.id, job.status, job.error)
                self._persist(job)

    def cancel(self, job_id: str) -> bool:
        job = self._jobs.get(job_id)
        if not job or job.status in TERMINAL_STATES:
            return False
        for handle in self._handles.get(job_id, []):
            handle.cancel()
        task = self._tasks.get(job_id)
        if task and not task.done():
            task.cancel()
        job.status = CANCELLED
        job.finished_at = _now()
        bus.finish_run_log(job.id, job.status, job.error)
        self._persist(job)
        return True

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def read_log(self, job_id: str) -> dict[str, Any]:
        """返回任务完整运行日志：优先读取本地落盘文件（不受内存截断影响）。"""
        job = self._jobs.get(job_id)
        disk_lines = bus.read_run_log(job_id)
        lines = disk_lines if disk_lines else (job.logs if job else [])
        return {
            "job_id": job_id,
            "status": job.status if job else "unknown",
            "module": job.module if job else "",
            "action": job.action if job else "",
            "error": job.error if job else "",
            "lines": lines,
            "source": "file" if disk_lines else "memory",
        }

    def list(self, module: str | None = None, limit: int = 50) -> list[dict]:
        jobs = [j for j in self._jobs.values() if module is None or j.module == module]
        jobs.sort(key=lambda j: j.created_at, reverse=True)
        return [j.to_dict() for j in jobs[:limit]]

    def register_external(self, job: Job, log_lines: list[str] | None = None) -> Job:
        """登记外部仍存活的孤儿任务（不派生新进程、不接管终止、不关闭浏览器）。"""
        self._jobs[job.id] = job
        self._handles[job.id] = []
        bus.init_run_log(job.id, job.module, job.action, job.created_at)
        for line in (log_lines or []):
            bus.append_run_log(job.id, line)
        self._persist(job)
        return job

    def finish_early(self, job_id: str, result: dict[str, Any]) -> bool:
        """提前终结任务（如填表已完成但浏览器仍保持打开供人工核对）。"""
        job = self._jobs.get(job_id)
        if not job or job.status in TERMINAL_STATES:
            return False
        job.status = SUCCEEDED
        job.result = result
        job.finished_at = _now()
        bus.finish_run_log(job.id, job.status)
        self._persist(job)
        return True

    def terminate_processes(self, job_id: str) -> bool:
        """仅终止仍存活的子进程句柄，不改变已终结的任务状态。"""
        handles = self._handles.get(job_id, [])
        if not handles:
            return False
        for handle in handles:
            try:
                handle.cancel()
            except Exception:
                pass
        return True

    def delete(self, job_id: str) -> bool:
        """删除一条已结束的任务（运行中/排队中不允许删除），同步清理历史文件。"""
        job = self._jobs.get(job_id)
        if not job or job.status not in TERMINAL_STATES:
            return False
        self._jobs.pop(job_id, None)
        self._handles.pop(job_id, None)
        self._tasks.pop(job_id, None)
        self._rewrite_persist(set(self._jobs.keys()))
        return True

    def clear_finished(self) -> int:
        finished = [j for j in self._jobs.values() if j.status in TERMINAL_STATES]
        for job in finished:
            self._jobs.pop(job.id, None)
        if finished:
            self._rewrite_persist(set(self._jobs.keys()))
        return len(finished)


# 全局单例（由 api 层注入）
manager = JobManager()
