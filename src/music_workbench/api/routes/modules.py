# -*- coding: utf-8 -*-
"""模块路由：采集 / 出歌流水线 / 批量上传，统一以任务方式调度。"""
from __future__ import annotations

import os
import re
import time
import uuid

from fastapi import APIRouter, Body, HTTPException, Request
from pydantic import BaseModel, ValidationError

from ...config import AppPaths
from ...core import Job, manager
from ...core.process import ProcessResult
from ...core.upload_folder import inspect_folder, normalize_folder
from ...core.window_theme import foreground_hwnd, minimize_hwnd
from ...modules.collector import adapter as collector
from ...modules.collector.providers import (
    COLLECTOR_NOTICES,
    FETCH_ORDER,
    PROVIDERS,
    UNSUPPORTED_FETCH,
    ProfileConflict,
    build_field_meta,
    get_provider,
    profile_locks,
)
from ...modules.collector.providers.base import read_json
from ...modules.pipeline import adapter as pipeline_cli
from ...modules.uploader import adapter as uploader
from ...modules.uploader import session as uploader_session
from ...modules.uploader import tencent_provider
from ..schemas import (
    CollectorFetchIn,
    CollectorLoginIn,
    PipelineRunIn,
    TencentUploadConfigIn,
    UploaderInspectIn,
    UploaderListIn,
    UploaderLoginIn,
    UploaderUploadIn,
)

router = APIRouter()

# 记录已提前终结但浏览器仍打开的上传进程句柄，供关闭/重新上传时回收
_upload_handles: dict[str, list] = {}
# 当前上传浏览器顶层窗口句柄：启动时后台最小化，填完后自动弹出供人工核对
_browser_hwnd: int = 0
_BROWSER_HWND_RE = re.compile(r"=== 浏览器窗口句柄：(\d+) ===")


def _paths(request: Request) -> AppPaths:
    return request.app.state.paths


# ---------------- 数据采集 ----------------
_STATUS_CACHE: dict[str, tuple[float, list[dict]]] = {}
_STATUS_TTL = 10.0


def invalidate_status_cache(root: str | None = None) -> None:
    """登录态或报表变化后主动失效平台能力缓存。"""
    if root is None:
        _STATUS_CACHE.clear()
    else:
        _STATUS_CACHE.pop(root, None)


def _assert_profile_free(paths: AppPaths, platform: str) -> None:
    """同平台登录/采集/上传不可并发打开同一 profile；all 逐平台检查。"""
    platform = str(platform or "all").strip().lower()
    ids = list(PROVIDERS) if platform == "all" else [platform]
    for pid in ids:
        provider = PROVIDERS.get(pid)
        if provider is None or pid == "fanqie":
            continue
        key = provider.lock_key(paths)
        try:
            profile_locks.acquire(key, f"http:{pid}")
        except ProfileConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        finally:
            profile_locks.release(key, f"http:{pid}")


async def _collector_platform_info(paths: AppPaths) -> list[dict]:
    cached = _STATUS_CACHE.get(paths.root)
    if cached and time.monotonic() - cached[0] < _STATUS_TTL:
        return cached[1]
    from . import accounts as accounts_routes
    detected = accounts_routes._detect_cache.get(paths.root, {})
    items: list[dict] = []
    # 展示顺序固定，成员全部来自 L1 PROVIDERS 注册表
    for pid in ("fanqie", "qishui", "migu", "tencent"):
        provider = PROVIDERS.get(pid)
        if provider is None:
            continue
        caps = provider.capabilities()
        st = await provider.status(paths)
        logged_in = bool(st.get("logged_in"))
        name = str(st.get("name") or "")
        profile = str(st.get("profile") or provider.lock_key(paths))
        last_fetch = str(st.get("last_fetch") or provider.last_fetch(paths))
        # 昵称由账号探测结果补充，探测不到则保持空字符串
        if pid == "fanqie" and detected.get(pid):
            name = str(detected[pid])
        reason = str(st.get("reason") or UNSUPPORTED_FETCH.get(pid, ""))
        items.append({
            "id": pid,
            "label": provider.label,
            "capabilities": caps,
            "logged_in": logged_in,
            "name": name,
            "profile": profile,
            "last_fetch": last_fetch,
            "reason": reason,
        })
    _STATUS_CACHE[paths.root] = (time.monotonic(), items)
    return items


@router.get("/api/collector/platforms")
async def collector_platforms(request: Request):
    paths = _paths(request)
    env = collector._child_env(paths)
    data_dir = env.get("COLLECTOR_PLATFORMS_DIR", "")
    return {
        "platforms": collector.read_report_headers(paths),
        "platform_info": await _collector_platform_info(paths),
        "data_dir": data_dir,
        "data_dir_exists": bool(data_dir) and os.path.isdir(data_dir),
    }


@router.post("/api/collector/fetch")
async def collector_fetch(request: Request, body: CollectorFetchIn):
    paths = _paths(request)
    _assert_profile_free(paths, body.platform)

    async def runner(job: Job, emit, handles):
        try:
            result = await collector.fetch(
                paths, body.platform, on_output=emit, handle_holder=handles
            )
            _bridge_broadcast(job, result)
            return result
        finally:
            invalidate_status_cache(paths.root)

    job = manager.submit("collector", "fetch", runner, {"platform": body.platform, "user": body.user})
    return {"job_id": job.id}


@router.post("/api/collector/login")
async def collector_login(request: Request, body: CollectorLoginIn = CollectorLoginIn()):
    paths = _paths(request)
    _assert_profile_free(paths, body.platform)

    async def runner(job: Job, emit, handles):
        try:
            return await collector.login(
                paths, body.platform, on_output=emit, handle_holder=handles
            )
        finally:
            invalidate_status_cache(paths.root)

    job = manager.submit("collector", "login", runner, {"platform": body.platform})
    return {"job_id": job.id}


def _report_reason(paths: AppPaths, provider, data: dict) -> str:
    """透出 latest.json.reason（如 msToken 失效导致作品数未采集）。"""
    latest = read_json(provider.latest_path(paths), {}) or {}
    return str(latest.get("reason") or data.get("reason") or "")


@router.get("/api/collector/report")
def collector_report(request: Request, platform: str = "fanqie"):
    """分组报表：禁止 union 稀疏宽表，禁止跨平台合计。

    * platform=all -> {platform, schema_version:2, groups, rows(扁平拼接兼容), columns:[], notices}
    * 单平台 -> 保留旧顶层 columns/rows/platform，附加 groups/field_meta/notices
    """
    paths = _paths(request)
    platform = str(platform or "fanqie").strip().lower()
    notices = list(COLLECTOR_NOTICES)
    if platform == "all":
        groups: list[dict] = []
        flat_rows: list[dict] = []
        for pid in FETCH_ORDER:
            provider = PROVIDERS.get(pid)
            if provider is None:
                continue
            data = provider.report(paths)
            base_cols = [c for c in data["columns"] if c != "平台"]
            cols = ["平台", *base_cols]
            group_rows = [
                {"平台": provider.label, **{c: row.get(c, "") for c in base_cols}}
                for row in data["rows"]
            ]
            flat_rows.extend(group_rows)
            groups.append({
                "platform": pid,
                "label": provider.label,
                "columns": cols,
                "field_meta": provider.field_meta(cols),
                "rows": group_rows,
                "updated_at": provider.last_fetch(paths),
                "reason": _report_reason(paths, provider, data),
            })
        return {
            "platform": "all",
            "schema_version": 2,
            "groups": groups,
            "rows": flat_rows,
            "columns": [],
            "notices": notices,
        }
    cols = collector.read_report_columns(paths, platform)
    rows = collector.read_report(paths, platform)
    provider = PROVIDERS.get(platform)
    label = provider.label if provider else platform
    base_cols = [c for c in cols if c != "平台"]
    group_cols = ["平台", *base_cols]
    group_rows = [
        {"平台": label, **{c: row.get(c, "") for c in base_cols}}
        for row in rows
    ]
    group = {
        "platform": platform,
        "label": label,
        "columns": group_cols,
        "field_meta": (provider.field_meta(group_cols) if provider
                       else build_field_meta(platform, group_cols)),
        "rows": group_rows,
        "updated_at": provider.last_fetch(paths) if provider else "",
        "reason": _report_reason(paths, provider, {"columns": cols, "rows": rows})
                  if provider else "",
    }
    return {
        "columns": cols,
        "rows": rows,
        "platform": platform,
        "schema_version": 2,
        "groups": [group],
        "field_meta": (provider.field_meta(cols) if provider
                       else build_field_meta(platform, cols)),
        "notices": notices,
    }


# ---------------- 出歌流水线 ----------------
@router.post("/api/pipeline/run")
async def pipeline_run(request: Request, body: PipelineRunIn):
    paths = _paths(request)
    cmd = body.command
    args = body.args

    async def runner(job: Job, emit, handles):
        return await pipeline_cli.run_async(cmd, args, paths, on_output=emit, handle_holder=handles)

    job = manager.submit("pipeline", cmd, runner, {"args": args})
    return {"job_id": job.id}


@router.get("/api/pipeline/exports")
def pipeline_exports(request: Request):
    return {"folders": uploader.list_export_folders(_paths(request))}


# ---------------- 批量上传 ----------------
@router.get("/api/uploader/folders")
def uploader_folders(request: Request):
    return {"folders": uploader.list_export_folders(_paths(request))}


@router.get("/api/uploader/platforms")
def uploader_platforms(request: Request):
    """上传平台能力与腾讯当前配置。"""
    paths = _paths(request)
    fanqie_caps = {
        "supports_start_count_range": True,
        "supports_pause": True,
        "supports_next_step": True,
        "supports_background": True,
        "needs_album_fields": False,
        "supports_creator_library": True,
        "supports_test": True,
        "timeout": 1800.0,
    }
    items = [
        {"id": "fanqie", "label": "番茄", "capabilities": fanqie_caps, "reason": ""},
        {"id": "qishui", "label": "汽水", "capabilities": {}, "reason": "汽水上传尚未接入"},
        {"id": "migu", "label": "咪咕", "capabilities": {}, "reason": "咪咕上传尚未接入"},
        {"id": "tencent", "label": "腾讯", "capabilities": tencent_provider.capabilities(), "reason": ""},
    ]
    return {"platforms": items, "tencent_config": tencent_provider.get_config(paths)}


@router.get("/api/uploader/tencent/config")
def get_tencent_upload_config(request: Request):
    return tencent_provider.get_config(_paths(request))


@router.put("/api/uploader/tencent/config")
def put_tencent_upload_config(request: Request, body: dict = Body(...)):
    """保存腾讯上传配置到 <业务根>/data/uploader/tencent/config.json；禁止自动提交。"""
    try:
        validated = TencentUploadConfigIn.model_validate(body)
    except ValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc.errors()[0].get("msg", "配置参数无效")))
    payload = validated.model_dump()
    payload["ai_music"] = "是" if validated.ai_music else "否"
    return tencent_provider.save_config(_paths(request), payload)


async def _list_upload_songs(
    paths: AppPaths,
    platform: str,
    folder: str | None = None,
    start: int | None = None,
    count: int | None = None,
    test: int | None = None,
) -> list[dict]:
    """按平台列出歌曲，与上传脚本共用扫描与排序口径。"""
    checked = normalize_folder(folder) if folder else None
    if platform == "tencent":
        return await tencent_provider.list_songs_sync(
            paths, checked, start=start, count=count, test=test
        )
    if platform == "fanqie":
        return await uploader.list_songs_sync(paths, checked)
    raise HTTPException(status_code=400, detail=f"{platform} 上传尚未接入")


@router.post("/api/uploader/inspect-folder")
async def uploader_inspect_folder(request: Request, body: UploaderInspectIn):
    """校验用户自选文件夹并列出歌曲（只读），供前端选择文件夹时反馈。"""
    try:
        info = inspect_folder(body.folder)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    try:
        songs = await _list_upload_songs(_paths(request), body.platform, info["folder"])
    except HTTPException:
        raise
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {**info, "songs": songs, "total": len(songs)}


@router.post("/api/uploader/list")
async def uploader_list(request: Request, body: UploaderListIn):
    """同步列出歌曲，本页直接渲染顺序歌名。"""
    try:
        songs = await _list_upload_songs(
            _paths(request), body.platform, body.folder, body.start, body.count, body.test
        )
    except HTTPException:
        raise
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"songs": songs, "total": len(songs)}


@router.get("/api/uploader/session")
def uploader_session_state(request: Request):
    """读取上传会话状态与逐条进度（兼容重启后的孤儿任务）。"""
    return uploader_session.sync_session(_paths(request))


@router.post("/api/uploader/reconnect")
def uploader_reconnect(request: Request):
    """重新登记仍存活的上传孤儿任务，仅同步进度，绝不 kill 进程或关闭浏览器。"""
    info = uploader_session.sync_session(_paths(request))
    if not info["can_reconnect"]:
        raise HTTPException(status_code=400, detail=info["message"] or "未检测到可重连的上传任务")
    log_lines: list[str] = []
    if info["log_file"] and os.path.isfile(info["log_file"]):
        try:
            with open(info["log_file"], "r", encoding="utf-8", errors="replace") as fh:
                log_lines = fh.read().splitlines()[-20000:]
        except OSError:
            log_lines = []
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    existing = next(
        (j for j in manager.list(module="uploader", limit=100)
         if j["action"] == "upload" and "工作台重启" in (j.get("error") or "")),
        None,
    )
    job = Job(
        id=existing["id"] if existing else uuid.uuid4().hex[:12],
        module="uploader",
        action="upload",
        params={"reconnected": True, "pid": info["pid"], "folder": info["folder"]},
        status="running" if info["status"] == "running" else "succeeded",
        created_at=existing["created_at"] if existing else now,
        started_at=existing["started_at"] if existing else now,
        finished_at="" if info["status"] == "running" else now,
        logs=log_lines,
        result={
            "reconnected": True,
            "pid": info["pid"],
            "done": info["done"],
            "total": info["total"],
            "songs": info["songs"],
            "fill_done": info["status"] == "done",
            "ok": info["status"] == "done",
            "log_file": info["log_file"],
        },
        error="",
    )
    manager.register_external(job, log_lines)
    return {"ok": True, "job": job.to_dict(), "session": info}


@router.post("/api/uploader/upload")
async def uploader_upload(request: Request, body: UploaderUploadIn):
    # 安全闸：自动点"下一步"必须显式确认
    if body.next_step and not body.confirm:
        raise HTTPException(status_code=400, detail="自动提交需 confirm=true 显式确认")

    # 安全闸：同一时刻只允许一个上传任务，避免多个脚本争抢同一浏览器 profile
    active = manager.list(module="uploader", limit=100)
    if any(j["action"] == "upload" and j["status"] in ("running", "queued") for j in active):
        raise HTTPException(status_code=409, detail="已有上传任务在运行，请先完成或停止当前任务")

    paths = _paths(request)
    if body.platform not in ("fanqie", "tencent"):
        raise HTTPException(status_code=400, detail=f"{body.platform} 上传尚未接入")
    try:
        checked_folder = normalize_folder(body.folder) if body.folder else None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if uploader_session.sync_session(paths)["can_reconnect"]:
        raise HTTPException(status_code=409, detail="已有上传任务仍在运行，请先重新连接任务（不要关闭浏览器）")

    # 启动新任务前回收上次「已填完但仍开着浏览器」的残留进程，避免 profile 被占用
    for old in active:
        if old["action"] == "upload" and old["id"] in _upload_handles:
            manager.terminate_processes(old["id"])
            _upload_handles.pop(old["id"], None)
    if body.platform == "tencent":
        # 腾讯上传与采集/登录共用 profile，冲突返回 409
        try:
            profile_locks.acquire(
                tencent_provider.profile(paths), f"api-upload:{body.platform}"
            )
        except ProfileConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        finally:
            profile_locks.release(
                tencent_provider.profile(paths), f"api-upload:{body.platform}"
            )

    async def runner(job: Job, emit, handles):
        _upload_handles[job.id] = handles
        done_signaled = False

        def wrapped_emit(stream: str, line: str) -> None:
            global _browser_hwnd
            nonlocal done_signaled
            emit(stream, line)
            m = _BROWSER_HWND_RE.search(line)
            if m:
                _browser_hwnd = int(m.group(1))
            if not done_signaled and "=== 上传填写全部完成 ===" in line:
                done_signaled = True
                manager.finish_early(job.id, {"fill_done": True, "ok": True})
                foreground_hwnd(_browser_hwnd)  # 全部填完后弹出浏览器供核对

        try:
            if body.platform == "tencent":
                return await tencent_provider.upload(
                    paths,
                    checked_folder,
                    start=body.start,
                    count=body.count,
                    test=body.test,
                    range_=body.range,
                    next_step=body.next_step,
                    on_output=wrapped_emit,
                    handle_holder=handles,
                )
            return await uploader.upload(
                paths,
                checked_folder,
                start=body.start,
                count=body.count,
                test=body.test,
                range_=body.range,
                next_step=body.next_step,
                on_output=wrapped_emit,
                handle_holder=handles,
            )
        finally:
            _upload_handles.pop(job.id, None)

    job = manager.submit("uploader", "upload", runner, {**body.model_dump(), "folder": checked_folder})
    return {"job_id": job.id}


@router.post("/api/uploader/foreground")
def uploader_foreground():
    """把上传浏览器窗口从后台弹出（填完或任务终结时调用）。"""
    return {"ok": foreground_hwnd(_browser_hwnd), "hwnd": _browser_hwnd}


@router.post("/api/uploader/background")
def uploader_background():
    """把上传浏览器窗口最小化到后台，工作台保持可见。"""
    return {"ok": minimize_hwnd(_browser_hwnd), "hwnd": _browser_hwnd}


@router.post("/api/uploader/close")
def uploader_close():
    """关闭已完成核对、仍保持打开的上传浏览器进程（不改任务历史）。"""
    count = 0
    for job_id in list(_upload_handles.keys()):
        if manager.terminate_processes(job_id):
            count += 1
        _upload_handles.pop(job_id, None)
    return {"ok": True, "closed": count}


class PauseIn(BaseModel):
    paused: bool


@router.get("/api/uploader/pause")
def uploader_pause_state(request: Request):
    """查询上传挂起旗标状态。"""
    return {"paused": uploader.is_paused(_paths(request))}


@router.post("/api/uploader/pause")
def uploader_pause(request: Request, body: PauseIn):
    """挂起（paused=true）或继续（paused=false），不终止上传进程与浏览器。"""
    return {"paused": uploader.set_paused(_paths(request), body.paused)}


@router.post("/api/uploader/login")
async def uploader_login(request: Request, body: UploaderLoginIn):
    paths = _paths(request)
    if body.platform not in ("fanqie", "tencent"):
        raise HTTPException(status_code=400, detail=f"{body.platform} 登录尚未接入")
    if body.platform == "tencent":
        try:
            profile_locks.acquire(
                tencent_provider.profile(paths), f"api-login:{body.platform}"
            )
        except ProfileConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        finally:
            profile_locks.release(
                tencent_provider.profile(paths), f"api-login:{body.platform}"
            )

    async def runner(job: Job, emit, handles):
        if body.platform == "tencent":
            return await tencent_provider.login(
                paths, switch=body.switch, on_output=emit, handle_holder=handles
            )
        return await uploader.login(
            paths, switch=body.switch, on_output=emit, handle_holder=handles
        )

    job = manager.submit("uploader", "login", runner, body.model_dump())
    return {"job_id": job.id}


def _bridge_broadcast(job: Job, result: ProcessResult) -> None:
    """预留：结果推送钩子（当前由 /api/jobs 轮询）。"""
    pass
