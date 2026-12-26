# -*- coding: utf-8 -*-
"""采集 Provider 统一契约与公共工具。

所有平台（Node 番茄 / Python 咪咕 / Python 腾讯）通过同一接口暴露：
能力、登录态、登录、采集、报表、播放卡片、趋势、作品状态。
"""
from __future__ import annotations

import csv
import json
import os
import re
import sys
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Callable

from ....config import AppPaths, bundle_dir
from ....core.process import ProcessResult, run_command

OutputCallback = Callable[[str, str], None]

# 日志脱敏：签名播放链接、Token、Cookie、msToken 与 JWT 绝不进入日志或接口响应
_SENSITIVE_RE = re.compile(
    r"(?i)(playurl|signedurl|signature|sign=|msToken|sessionid|sid_tt|"
    r"x-web-signature|tme-header-token|user_id|userid|short_id|shortid|"
    r"token|cookie|auth)\s*[=:]\s*[^\s\"'}&,;，。；：、]*"
)
_JWT_RE = re.compile(r"eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+")


def sanitize_output(text: str) -> str:
    """清除子进程输出中的签名链接与凭证片段。"""
    cleaned = _SENSITIVE_RE.sub("[REDACTED]", str(text or ""))
    return _JWT_RE.sub("[REDACTED]", cleaned)


def sanitize_result(result: ProcessResult) -> ProcessResult:
    """返回脱敏后的 ProcessResult 副本，不影响原始进程执行。"""
    platform_results: list[dict[str, Any]] = []
    for item in result.platform_results or []:
        if isinstance(item, dict):
            platform_results.append({
                k: sanitize_output(v) if isinstance(v, str) else v
                for k, v in item.items()
            })
    return ProcessResult(
        returncode=result.returncode,
        stdout=sanitize_output(result.stdout),
        stderr=sanitize_output(result.stderr),
        cancelled=result.cancelled,
        timed_out=result.timed_out,
        platform_results=platform_results,
    )


def read_json(path: str | Path, default: Any = None) -> Any:
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return default


def write_json(path: str | Path, payload: Any) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, target)


def write_csv(path: str | Path, rows: list[dict], columns: list[str]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def read_csv_rows(path: str | Path) -> list[dict]:
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as fh:
            return list(csv.DictReader(fh))
    except (OSError, csv.Error, UnicodeDecodeError):
        return []


def to_float(value: Any, default: float | None = None) -> float | None:
    """把数值转成 float；空值/非数字返回 default，绝不伪造 0。"""
    if value is None or value == "":
        return default
    try:
        return float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return default


def delta_pct(cur: float | None, old: float | None) -> float | None:
    if cur is None or old is None or old == 0:
        return None
    return round((cur - old) / old * 100, 1)


def platform_data_dir(paths: AppPaths, platform_id: str) -> str:
    """平台采集数据根目录：<业务根>/data/collector/platforms/<id>。"""
    return os.path.join(paths.collector_data(), "platforms", platform_id)


def python_script(relative: str) -> str:
    """定位包内 Python 脚本（源码布局与 _MEIPASS 布局通用）。"""
    return str(bundle_dir() / "modules" / relative)


def python_argv(paths: AppPaths, script: str) -> list[str]:
    """构造「解释器 + 脚本」argv，兼容源码态与打包态便携 Python 隔离模式。

    Windows CreateProcess 不能直接执行 .py；打包态 sys.executable 指向主程序 exe，
    且便携 Python 带 python313._pth 以隔离模式运行，不自动把脚本目录加入 sys.path，
    故以 -c bootstrap 注入脚本目录后经 runpy.run_path 执行（保留 __file__ 与 sys.argv）。
    """
    script_path = str(script)
    if getattr(sys, "frozen", False):
        bootstrap = (
            "import runpy, sys\n"
            f"sys.path.insert(0, {os.path.dirname(script_path)!r})\n"
            f"runpy.run_path({script_path!r}, run_name='__main__')\n"
        )
        return [paths.python_exe(), "-c", bootstrap]
    return [sys.executable, script_path]


class ProfileConflict(RuntimeError):
    """同一 profile 被登录/采集/上传并发占用。"""


class ProfileLock:
    """按 profile 路径互斥的进程内可重入锁（同一 owner 引用计数）。

    同链路预持锁（如 API 层）与 provider 内部持锁必须使用同一 owner：
    嵌套 acquire 递增引用计数，内层 release 只递减，只有最外层 release
    把计数归零时才真正放行其它任务；不同 owner 仍严格 409 互斥。
    """

    def __init__(self) -> None:
        self._holders: dict[str, tuple[str, int]] = {}

    @staticmethod
    def key(profile: str) -> str:
        return os.path.normcase(os.path.abspath(str(profile or "")))

    def acquire(self, profile: str, owner: str) -> None:
        key = self.key(profile)
        entry = self._holders.get(key)
        if entry and entry[0] != owner:
            raise ProfileConflict("该平台浏览器资料正在被其它任务使用，请等待完成后重试")
        self._holders[key] = (owner, entry[1] + 1 if entry else 1)

    def release(self, profile: str, owner: str) -> None:
        key = self.key(profile)
        entry = self._holders.get(key)
        if not entry or entry[0] != owner:
            return
        depth = entry[1] - 1
        if depth <= 0:
            self._holders.pop(key, None)
        else:
            self._holders[key] = (owner, depth)

    def is_locked(self, profile: str) -> bool:
        return self.key(profile) in self._holders

    def holder(self, profile: str) -> str | None:
        """返回当前持锁 owner；未被占用时返回 None。"""
        entry = self._holders.get(self.key(profile))
        return entry[0] if entry else None

    def depth(self, profile: str) -> int:
        """返回当前持锁嵌套层数；未被占用时返回 0。"""
        entry = self._holders.get(self.key(profile))
        return entry[1] if entry else 0


profile_locks = ProfileLock()


class Provider(ABC):
    """平台采集 Provider 抽象基类。"""

    platform_id: str = ""
    label: str = ""

    def capabilities(self) -> dict[str, Any]:
        return {
            "supports_status": True,
            "supports_login": True,
            "supports_fetch": True,
            "supports_works_status": False,
            "fetch_timeout": 900.0,
            "login_timeout": 600.0,
        }

    def data_dir(self, paths: AppPaths) -> str:
        return platform_data_dir(paths, self.platform_id)

    def report_path(self, paths: AppPaths) -> str:
        return os.path.join(self.data_dir(paths), "data", "report.csv")

    def latest_path(self, paths: AppPaths) -> str:
        return os.path.join(self.data_dir(paths), "data", "latest.json")

    def last_fetch(self, paths: AppPaths) -> str:
        latest = read_json(self.latest_path(paths), {}) or {}
        return str(latest.get("updated_at") or "")

    def profile_dir(self, paths: AppPaths) -> str:
        return os.path.join(paths.data(), "auth", self.platform_id, "profile")

    def lock_key(self, paths: AppPaths) -> str:
        return self.profile_dir(paths)

    def login_owner(self) -> str:
        """登录任务的锁归属前缀；API 层须附加任务唯一后缀，避免并发登录互相放行。"""
        return f"login:{self.platform_id}"

    def field_meta(self, columns: list[str] | None = None) -> list[dict[str, Any]]:
        """返回与报表列等长同序的字段释义；各平台覆写以标注真实口径。"""
        from .field_meta import build_field_meta
        return build_field_meta(self.platform_id, columns)

    @abstractmethod
    def status(self, paths: AppPaths) -> dict[str, Any]:
        """返回 {logged_in, name, profile, last_fetch, reason, ...}。

        契约：logged_in 必须来自真实登录态校验（不得仅凭文件存在）；
        reason 用通俗中文说明不可用原因与引导路径，且不得含 Cookie/Token/UserID/ShortID。
        拿不到昵称时 name 为空。
        """

    @abstractmethod
    def login_command(self, paths: AppPaths) -> tuple[list[str], dict[str, str]]:
        """返回登录进程 argv 与环境变量。"""

    async def login(
        self,
        paths: AppPaths,
        on_output: OutputCallback | None = None,
        handle_holder: list | None = None,
        timeout: float | None = None,
        lock_owner: str | None = None,
    ) -> ProcessResult:
        """启动登录进程；lock_owner 为同链路预持锁的 owner（默认使用平台前缀）。"""
        argv, env = self.login_command(paths)
        result = await run_command(
            argv,
            cwd=os.path.dirname(argv[0]) if os.path.isfile(argv[0]) else None,
            env=env,
            timeout=float(timeout or self.capabilities().get("login_timeout") or 600),
            on_output=on_output,
            handle_holder=handle_holder,
        )
        return sanitize_result(result)

    @abstractmethod
    def fetch_command(self, paths: AppPaths) -> tuple[list[str], dict[str, str]]:
        """返回采集进程 argv 与环境变量。"""

    @abstractmethod
    def normalize(self, paths: AppPaths) -> dict[str, Any]:
        """从原始产物组装 report.csv / latest.json，返回归一化摘要。"""

    async def fetch(
        self,
        paths: AppPaths,
        on_output: OutputCallback | None = None,
        handle_holder: list | None = None,
        timeout: float | None = None,
    ) -> ProcessResult:
        argv, env = self.fetch_command(paths)
        result = await run_command(
            argv,
            cwd=os.path.dirname(argv[0]) if os.path.isfile(argv[0]) else None,
            env=env,
            timeout=float(timeout or self.capabilities().get("fetch_timeout") or 900),
            on_output=on_output,
            handle_holder=handle_holder,
        )
        if result.ok:
            self.normalize(paths)
        return sanitize_result(result)

    @abstractmethod
    def report(self, paths: AppPaths) -> dict[str, Any]:
        """返回 {columns: [...], rows: [...]}。"""

    def playback(self, paths: AppPaths) -> dict[str, Any]:
        return {"available": False, "reason": f"{self.label}播放数据不可用", "cards": []}

    def trend(self, paths: AppPaths) -> dict[str, Any]:
        return {"points": []}

    def works_status(self, paths: AppPaths) -> dict[str, Any]:
        return {"available": False, "reason": f"{self.label}暂不提供作品状态", "statuses": []}
