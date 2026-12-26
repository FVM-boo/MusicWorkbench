# -*- coding: utf-8 -*-
"""平台账号：只记录真实登录过的用户，用户名由登录态自动识别，不支持手填。

番茄通过采集器登录态自动识别昵称；点击「登录」会打开对应平台登录页，
登录成功后自动识别并写入当前账号与历史登录用户名，不保存密码或头像。
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ...config import AppPaths
from ...core import Job, manager
from ...core.process import run_command
from ...core.process_env import child_env
from ...modules.collector import adapter as collector
from ...modules.collector.providers import (
    ProfileConflict,
    get_provider,
    profile_locks,
)

router = APIRouter()

PLATFORMS = [
    {"id": "fanqie", "label": "番茄", "url": "https://www.novelfm.com/creator/dashboard/register"},
    {"id": "qishui", "label": "汽水", "url": "https://music.douyin.com/studio"},
    {"id": "migu", "label": "咪咕", "url": "https://poke.migu.cn/#/videoHome"},
    {"id": "tencent", "label": "腾讯", "url": "https://y.tencentmusic.com/#/home"},
]
PLATFORM_IDS = {p["id"] for p in PLATFORMS}

_detect_cache: dict[str, dict[str, str]] = {}  # root -> {platform: 上次检测到的昵称}
_login_states: dict[str, dict[str, bool]] = {}  # root -> {platform: 真实登录态（昵称可为空）}


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _accounts_file(paths: AppPaths) -> str:
    return os.path.join(paths.data(), "accounts.json")


def _load_data(paths: AppPaths) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    path = _accounts_file(paths)
    if not os.path.isfile(path):
        return [], []
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            return [], []
        accounts = [a for a in data.get("accounts", []) if isinstance(a, dict) and a.get("id")]
        history = [h for h in data.get("history", []) if isinstance(h, dict) and h.get("name")]
        # 兼容旧版：仅 accounts 时从自动识别记录生成历史
        if not history:
            history = [
                {"platform": a["platform"], "name": a["name"], "last_login": a.get("updated_at", "")}
                for a in accounts if a.get("source") == "auto" and a.get("platform") in PLATFORM_IDS
            ]
        return accounts, history
    except (OSError, json.JSONDecodeError):
        return [], []


def _load_deleted(paths: AppPaths) -> set[str]:
    """已手动删除的历史用户，避免下次刷新登录态时自动复活。"""
    path = _accounts_file(paths)
    if not os.path.isfile(path):
        return set()
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return set(data.get("deleted", [])) if isinstance(data, dict) else set()
    except (OSError, json.JSONDecodeError):
        return set()


def _save_data(
    paths: AppPaths,
    accounts: list[dict[str, Any]],
    history: list[dict[str, Any]],
    deleted: set[str] | None = None,
) -> None:
    path = _accounts_file(paths)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(
            {"accounts": accounts, "history": history, "deleted": sorted(deleted or [])},
            fh,
            ensure_ascii=False,
            indent=2,
        )
        fh.write("\n")
    os.replace(tmp, path)


def _record_login(paths: AppPaths, platform: str, name: str) -> None:
    """把一次真实登录识别到的用户名写入当前账号与历史列表。"""
    if platform not in PLATFORM_IDS or not name:
        return
    accounts, history = _load_data(paths)
    deleted = _load_deleted(paths) - {f"{platform}|{name}"}
    now = _now()
    # 当前登录态：每平台只保留一条自动识别记录，移除历史手动登记
    accounts = [a for a in accounts if not (a.get("platform") == platform)]
    accounts.append({
        "id": uuid.uuid4().hex[:12],
        "platform": platform,
        "name": name,
        "source": "auto",
        "updated_at": now,
    })
    # 历史用户名：同平台同名更新 last_login，不重复
    hit = next((h for h in history if h.get("platform") == platform and h.get("name") == name), None)
    if hit:
        hit["last_login"] = now
    else:
        history.append({"platform": platform, "name": name, "last_login": now})
    history = history[-200:]
    _save_data(paths, accounts, history, deleted)


def _auth_dir(paths: AppPaths) -> str:
    return os.path.join(paths.data(), "auth")


async def detect_platform_name(paths: AppPaths, platform: str) -> str:
    """读取指定平台持久登录态昵称；咪咕/腾讯/汽水走 Provider，拿不到昵称时返回空串。"""
    if platform in ("migu", "tencent", "qishui"):
        provider = get_provider(platform)
        if provider is None:
            return ""
        status = await provider.status(paths)
        _login_states.setdefault(paths.root, {})[platform] = bool(status.get("logged_in"))
        return str(status.get("name") or "")
    script = os.path.join(paths.collector_src(), "scripts", "detect-user.js")
    if not os.path.isfile(script):
        return ""
    argv = [collector._node_exe(paths), script, platform]
    env = child_env({
        **collector._child_env(paths),
        "MW_AUTH_DIR": _auth_dir(paths),
    })
    kwargs: dict[str, Any] = {}
    if os.name == "nt":
        kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=paths.collector_src(),
            env=env,
            **kwargs,
        )
        stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=30)
        for line in stdout.decode("utf-8", errors="replace").splitlines():
            line = line.strip()
            if line.startswith("{"):
                data = json.loads(line)
                return str(data.get("name", "")).strip()
    except (OSError, asyncio.TimeoutError, json.JSONDecodeError, ValueError):
        pass
    return ""


async def detect_fanqie_name(paths: AppPaths) -> str:
    """兼容接口：读取番茄当前登录态昵称。"""
    return await detect_platform_name(paths, "fanqie")


async def _sync_detected_accounts(paths: AppPaths) -> dict[str, str]:
    """并行探测四平台登录态并把识别到的用户写入当前账号与历史。"""
    platform_order = [p["id"] for p in PLATFORMS]
    names = await asyncio.gather(*(detect_platform_name(paths, pid) for pid in platform_order))
    detected = dict(zip(platform_order, names))
    states = _login_states.setdefault(paths.root, {})
    for pid, name in detected.items():
        if pid in ("migu", "tencent", "qishui"):
            continue  # 已由 Provider.status() 写入真实登录态
        states[pid] = bool(name)
    _detect_cache[paths.root] = detected
    deleted = _load_deleted(paths)
    accounts, _ = _load_data(paths)
    for pid, name in detected.items():
        if not name or f"{pid}|{name}" in deleted:
            continue
        if any(a.get("platform") == pid and a.get("name") == name for a in accounts):
            continue
        _record_login(paths, pid, name)
        accounts, _ = _load_data(paths)
    return detected


def _cleanup_login_browser(pid_file: str) -> None:
    """任务取消或异常时回收本次登录打开的浏览器进程树，避免残留孤儿窗口。"""
    if os.name != "nt" or not os.path.isfile(pid_file):
        return
    try:
        with open(pid_file, "r", encoding="utf-8") as fh:
            pid = int(fh.read().strip())
    except (OSError, ValueError):
        return
    if pid > 0:
        try:
            info = subprocess.check_output(
                ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                text=True,
                timeout=5,
                creationflags=0x08000000,
                env=child_env(),
            )
        except (OSError, subprocess.SubprocessError):
            info = ""
        if info and any(k in info.lower() for k in ("msedge.exe", "chrome.exe", "headless_shell.exe")):
            try:
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(pid)],
                    capture_output=True,
                    timeout=10,
                    creationflags=0x08000000,
                    env=child_env(),
                )
            except (OSError, subprocess.SubprocessError):
                pass
    try:
        os.remove(pid_file)
    except OSError:
        pass


@router.get("/api/accounts")
async def get_accounts(request: Request):
    paths = request.app.state.paths
    if paths.root not in _detect_cache:
        await _sync_detected_accounts(paths)
    accounts, history = _load_data(paths)
    return {
        "platforms": PLATFORMS,
        "accounts": accounts,
        "history": history,
        "platform_states": dict(_login_states.get(paths.root, {})),
    }


class LoginIn(BaseModel):
    platform: str = Field(..., pattern=r"^[A-Za-z0-9_-]{1,40}$")
    user: str = ""  # 历史登录过的用户名（仅作选择提示，不手填新增）


@router.post("/api/accounts/login")
async def login_account(request: Request, body: LoginIn):
    """启动对应平台的真实登录流程，登录成功后自动识别用户名。"""
    if body.platform not in PLATFORM_IDS:
        raise HTTPException(status_code=400, detail="未知平台")
    paths = request.app.state.paths

    if body.platform in ("migu", "tencent", "qishui"):
        provider = get_provider(body.platform)
        if provider is None:
            raise HTTPException(status_code=500, detail="平台 Provider 缺失")
        # 每个登录任务独占 owner：同链路嵌套 acquire 复用，不同任务仍严格互斥
        owner = f"{provider.login_owner()}:{uuid.uuid4().hex[:12]}"
        try:
            profile_locks.acquire(provider.lock_key(paths), owner)
        except ProfileConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

        async def provider_runner(job: Job, emit, handles):
            try:
                result = await provider.login(
                    paths, on_output=emit, handle_holder=handles, timeout=900,
                    lock_owner=owner,
                )
                if result.ok:
                    status = await provider.status(paths)
                    _login_states.setdefault(paths.root, {})[body.platform] = bool(
                        status.get("logged_in")
                    )
                    name = str(status.get("name") or "")
                    if name:
                        _record_login(paths, body.platform, name)
                    _detect_cache.pop(paths.root, None)
                return result
            finally:
                profile_locks.release(provider.lock_key(paths), owner)
                from . import modules as modules_routes
                modules_routes.invalidate_status_cache(paths.root)

        try:
            job = manager.submit(
                "collector", "login", provider_runner,
                {"platform": body.platform, "user": body.user},
            )
        except BaseException:
            profile_locks.release(provider.lock_key(paths), owner)
            raise
        return {"job_id": job.id}

    script = os.path.join(paths.collector_src(), "scripts", "login-user.js")
    if not os.path.isfile(script):
        raise HTTPException(status_code=500, detail="登录脚本缺失")
    env = child_env({
        **collector._child_env(paths),
        "MW_AUTH_DIR": _auth_dir(paths),
    })
    pid_file = os.path.join(paths.data(), "login_browser.pid")
    env["MW_LOGIN_PID_FILE"] = pid_file
    try:
        os.remove(pid_file)
    except OSError:
        pass

    async def runner(job: Job, emit, handles):
        try:
            result = await run_command(
                [collector._node_exe(paths), script, body.platform],
                cwd=paths.collector_src(),
                env=env,
                timeout=300,
                on_output=emit,
                handle_holder=handles,
            )
            name = ""
            for line in result.stdout.splitlines():
                line = line.strip()
                if line.startswith("{"):
                    try:
                        name = str(json.loads(line).get("name") or "").strip()
                    except json.JSONDecodeError:
                        pass
                elif "=== 登录成功：" in line:
                    name = line.split("=== 登录成功：", 1)[1].split("===", 1)[0].strip()
            if name:
                _record_login(paths, body.platform, name)
                _login_states.setdefault(paths.root, {})[body.platform] = True
            _detect_cache.pop(paths.root, None)
            return result
        finally:
            _cleanup_login_browser(pid_file)
            from . import modules as modules_routes
            modules_routes.invalidate_status_cache(paths.root)

    job = manager.submit("collector", "login", runner, {"platform": body.platform, "user": body.user})
    return {"job_id": job.id}


@router.delete("/api/accounts/history")
def delete_history(request: Request, platform: str, name: str):
    """删除某平台的一条历史登录用户（同时移除当前账号展示，且不自动复活）。"""
    if platform not in PLATFORM_IDS:
        raise HTTPException(status_code=400, detail="未知平台")
    paths = request.app.state.paths
    accounts, history = _load_data(paths)
    deleted = _load_deleted(paths) | {f"{platform}|{name}"}
    accounts = [a for a in accounts if not (a.get("platform") == platform and a.get("name") == name)]
    history = [h for h in history if not (h.get("platform") == platform and h.get("name") == name)]
    _save_data(paths, accounts, history, deleted)
    return {"ok": True, "accounts": accounts, "history": history}


@router.post("/api/accounts/detect")
async def redetect_accounts(request: Request):
    """刷新登录态：读取四平台持久登录态并识别用户，不打开登录窗口。"""
    paths = request.app.state.paths
    detected = await _sync_detected_accounts(paths)
    accounts, history = _load_data(paths)
    return {
        "ok": any(detected.values()) or any(_login_states.get(paths.root, {}).values()),
        "name": detected.get("fanqie", ""),
        "accounts": accounts,
        "history": history,
        "platform_states": dict(_login_states.get(paths.root, {})),
    }
