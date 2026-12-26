# -*- coding: utf-8 -*-
"""跨进程安全的批次状态 JSON 读写（工作台主进程 + 独立工人进程共用）。

纯标准库实现，工人脚本可直接 ``import atomic_state``，主进程用
``from . import atomic_state``。解决 Windows 上两进程同时写同一批次文件时
``os.replace(tmp, path)`` 抛 WinError 5 / 32 的问题：

1. 每份状态文件配独立 ``<path>.lock``，用 msvcrt 字节锁（POSIX 用 flock）
   做跨进程互斥；锁文件永不替换/删除，避免把所保护的目标一起换掉。
2. 临时文件带 PID + 线程 ID + 随机串，杜绝两进程共用 ``.json.tmp`` 互踩。
3. ``os.replace`` 遇到 Windows 瞬态占用（拒绝访问 / 文件被占用）时短退避重试。
4. 读侧同样重试并容忍瞬时锁或半截 JSON；异常时返回默认值而非直接崩溃。
"""
from __future__ import annotations

import contextlib
import errno
import json
import os
import random
import threading
import time
import uuid

try:
    import msvcrt  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - 非 Windows
    msvcrt = None
try:
    import fcntl  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - Windows
    fcntl = None

# Windows 文件瞬态占用：ERROR_ACCESS_DENIED / ERROR_SHARING_VIOLATION / ERROR_LOCK_VIOLATION
_TRANSIENT_WINERR = {5, 32, 33}
_TRANSIENT_ERRNO = {errno.EACCES, errno.EPERM, errno.EBUSY, errno.EAGAIN}

_DEFAULT_LOCK_RETRIES = 100
_DEFAULT_LOCK_INTERVAL = 0.05
_DEFAULT_REPLACE_RETRIES = 8
_DEFAULT_READ_RETRIES = 5


def _is_transient(exc: OSError) -> bool:
    winerr = getattr(exc, "winerror", None)
    if winerr is not None:
        return int(winerr) in _TRANSIENT_WINERR
    return exc.errno in _TRANSIENT_ERRNO


@contextlib.contextmanager
def file_lock(path: str, retries: int = _DEFAULT_LOCK_RETRIES,
              interval: float = _DEFAULT_LOCK_INTERVAL):
    """对状态文件加跨进程排他锁；锁文件本身不会被替换或删除。

    Windows 上并发 ``open(lock_path)`` 与 ``msvcrt.locking`` 都可能遇到
    瞬态 WinError 5/32/33，因此打开与加锁两步都做退避重试。
    """
    lock_path = str(path) + ".lock"
    os.makedirs(os.path.dirname(lock_path) or ".", exist_ok=True)
    last_exc: OSError | None = None
    fh = None
    for attempt in range(retries):
        try:
            fh = open(lock_path, "a+b")
            if os.fstat(fh.fileno()).st_size == 0:
                fh.write(b"0")
                fh.flush()
            break
        except OSError as exc:  # noqa: BLE001
            if fh is not None:
                fh.close()
                fh = None
            if not _is_transient(exc):
                raise
            last_exc = exc
            time.sleep(interval + random.random() * 0.02)
    if fh is None:
        raise TimeoutError(f"打开状态文件锁超时：{lock_path}（{last_exc}）")
    try:
        fh.seek(0)
        acquired = False
        for attempt in range(retries):
            try:
                if msvcrt is not None:
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                elif fcntl is not None:  # pragma: no cover - POSIX
                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
                break
            except OSError as exc:  # noqa: BLE001
                if not _is_transient(exc):
                    raise
                last_exc = exc
                time.sleep(interval + random.random() * 0.02)
        if not acquired:
            raise TimeoutError(f"获取状态文件锁超时：{lock_path}（{last_exc}）")
        try:
            yield
        finally:
            try:
                fh.seek(0)
                if msvcrt is not None:
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                elif fcntl is not None:  # pragma: no cover - POSIX
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
    finally:
        fh.close()


def _unique_tmp(path: str) -> str:
    return (f"{path}.{os.getpid()}.{threading.get_ident()}."
            f"{uuid.uuid4().hex[:8]}.tmp")


def write_json(path: str, data: dict, *, retries: int = _DEFAULT_REPLACE_RETRIES,
               raise_on_error: bool = True) -> bool:
    """跨进程原子写入 JSON；成功返回 True，失败按 raise_on_error 决定抛错或返回 False。"""
    path = str(path)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
    last_exc: OSError | None = None
    try:
        with file_lock(path):
            for attempt in range(retries):
                tmp = _unique_tmp(path)
                try:
                    with open(tmp, "wb") as fh:
                        fh.write(payload)
                        fh.flush()
                        os.fsync(fh.fileno())
                    os.replace(tmp, path)
                    return True
                except OSError as exc:
                    if not _is_transient(exc):
                        raise
                    last_exc = exc
                    time.sleep(0.04 * (attempt + 1) + random.random() * 0.03)
                finally:
                    try:
                        if os.path.exists(tmp):
                            os.remove(tmp)
                    except OSError:
                        pass
    except TimeoutError:
        if raise_on_error:
            raise
        return False
    if raise_on_error:
        raise last_exc or OSError("状态文件写入失败")
    return False


def read_json(path: str, *, retries: int = _DEFAULT_READ_RETRIES,
              default=None):
    """带短重试的 JSON 读取；目标不存在或反复读取失败时返回 default。"""
    path = str(path)
    for attempt in range(retries):
        try:
            with open(path, "rb") as fh:
                data = json.loads(fh.read().decode("utf-8"))
            return data if isinstance(data, dict) else default
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            if isinstance(exc, OSError) and not _is_transient(exc) and exc.errno != errno.ENOENT:
                return default
            time.sleep(0.02 * (attempt + 1))
    return default


def cleanup_stale_tmps(directory: str, max_age_sec: float = 600) -> int:
    """清理崩溃遗留的唯一临时文件（不动正在进行中的文件）。"""
    removed = 0
    now = time.time()
    try:
        names = os.listdir(directory)
    except OSError:
        return 0
    for name in names:
        if not name.endswith(".tmp") or not (".json." in name or name.endswith(".json.tmp")):
            continue
        full = os.path.join(directory, name)
        try:
            if now - os.path.getmtime(full) > max_age_sec:
                os.remove(full)
                removed += 1
        except OSError:
            pass
    return removed
