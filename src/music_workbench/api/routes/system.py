# -*- coding: utf-8 -*-
"""系统路由：健康检查、配置读写、任务查询/取消。"""
from __future__ import annotations

import os

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from ...config import (
    MODULE_IDS,
    AppPaths,
    is_release_or_exe_root,
    load_settings,
    save_settings,
    update_settings,
)
from ...modules.pipeline.config import _looks_like_root
from ...core import bus, manager
from ...core.window_theme import set_dark_titlebar
from ..schemas import RootIn, SettingsIn

router = APIRouter()


def _validate_business_root(raw: str) -> str:
    """校验业务根：必须非空、存在、且不是发行包/exe 目录。"""
    val = str(raw or "").strip()
    if not val:
        raise HTTPException(status_code=400, detail="业务根不能为空")
    if not os.path.isdir(val):
        raise HTTPException(status_code=400, detail=f"业务根目录不存在：{val}")
    abs_val = os.path.abspath(val)
    if is_release_or_exe_root(abs_val):
        raise HTTPException(status_code=400, detail="业务根不能指向发行包或 exe 目录")
    return abs_val


def _validate_settings_paths(s) -> None:
    """校验模块数据根与顶层路径，避免 UI 与 CLI 读到两个目录。"""
    for mid, mod in s.modules.items():
        dr = str(mod.data_root or "").strip()
        if not dr:
            continue
        if not os.path.isdir(dr):
            raise HTTPException(status_code=400, detail=f"{mid} 数据目录不存在：{dr}")
        if mid == "pipeline" and not _looks_like_root(dr):
            raise HTTPException(status_code=400, detail="pipeline 数据根缺少 data/exports 等业务根标记")
        if mid == "collector" and not os.path.isdir(os.path.join(dr, "platforms")):
            raise HTTPException(status_code=400, detail="collector 数据根下缺少 platforms 目录")
        if mid == "uploader" and not (
            os.path.isfile(os.path.join(dr, "config.json"))
            or os.path.isdir(os.path.join(dr, "edge-profile"))
        ):
            raise HTTPException(status_code=400, detail="uploader 数据根下缺少 config.json 或 edge-profile")
    if s.cookie_file and not os.path.isfile(s.cookie_file):
        raise HTTPException(status_code=400, detail=f"登录态文件不存在：{s.cookie_file}")
    if s.exports_root and not os.path.isdir(s.exports_root):
        raise HTTPException(status_code=400, detail=f"素材导出目录不存在：{s.exports_root}")


def _ensure_root_switch_safe(request: Request, new_root: str) -> None:
    """切换业务根前确认没有进行中的创作批次/任务，避免跨根状态漂移。"""
    old_root = request.app.state.paths.root
    if os.path.normcase(os.path.abspath(new_root)) == os.path.normcase(os.path.abspath(old_root)):
        return
    creator = getattr(request.app.state, "creator", None)
    if creator is not None:
        active = [b.get("id") for b in creator.list_batches()
                  if b.get("status") in ("queued", "running", "paused", "preview")]
        if active:
            raise HTTPException(status_code=409, detail=f"存在进行中的创作批次（{', '.join(active[:3])}），请先停止后再切换业务根")
    running = [j.get("id") for j in manager.list(limit=1000)
               if j.get("status") in ("running", "queued")]
    if running:
        raise HTTPException(status_code=409, detail="存在运行中的任务，请先停止后再切换业务根")


def refresh_paths(request: Request, root: str | None = None) -> AppPaths:
    """运行期改根后同步 app.state.paths 与相关服务，使 /media 与创作服务立即指向新根。"""
    settings = load_settings()
    validated = _validate_business_root(root if root is not None else settings.root)
    paths = AppPaths(validated, saved=validated)
    paths.ensure_writable_dirs()
    request.app.state.paths = paths
    bus.log_dir = paths.logs()
    manager.set_persist_path(os.path.join(paths.logs(), "jobs.jsonl"))
    creator = getattr(request.app.state, "creator", None)
    if creator is not None:
        creator.paths = paths  # CreatorService.paths setter 同步 root 并清理旧根缓存
    return paths


@router.get("/api/health")
def health(request: Request):
    settings = load_settings()
    root = request.app.state.paths.root
    return {
        "ok": True,
        "root": root,
        "version": settings.app_version,
        "modules": list(MODULE_IDS),
    }


@router.get("/api/settings")
def get_settings():
    s = load_settings()
    return s.to_dict()


@router.put("/api/settings")
def put_settings(request: Request, body: SettingsIn):
    s = load_settings()
    if body.root is not None and body.root.strip():
        s.root = _validate_business_root(body.root)
    if body.api_port is not None:
        s.api_port = body.api_port
    if body.bridge_port is not None:
        s.bridge_port = body.bridge_port
    if body.cookie_file is not None:
        s.cookie_file = body.cookie_file.strip()
    if body.exports_root is not None:
        s.exports_root = body.exports_root.strip()
    if body.theme is not None:
        s.theme = body.theme
    if body.modules:
        for mid, mod in body.modules.items():
            if mid in s.modules:
                s.modules[mid].enabled = mod.enabled
                s.modules[mid].data_root = mod.data_root.strip()
    if body.pace:
        for key, val in body.pace.items():
            if hasattr(s.pace, key):
                setattr(s.pace, key, val)
    _validate_settings_paths(s)
    _ensure_root_switch_safe(request, s.root)
    save_settings(s)
    refresh_paths(request, s.root)
    if body.theme is not None:
        set_dark_titlebar(s.theme == "night")
    return s.to_dict()


@router.put("/api/root")
def put_root(request: Request, body: RootIn):
    root = _validate_business_root(body.root)
    _ensure_root_switch_safe(request, root)
    s = update_settings(root=root)
    refresh_paths(request, s.root)
    return s.to_dict()


@router.post("/api/system/open-logs")
def open_logs(request: Request):
    """在资源管理器中打开工作台本地日志目录（固定路径，不接受外部输入）。"""
    log_dir = request.app.state.paths.logs()
    if os.name == "nt" and os.path.isdir(log_dir):
        try:
            os.startfile(log_dir)  # noqa: S606
            return {"ok": True}
        except OSError:
            return {"ok": False}
    return {"ok": False}


@router.get("/api/jobs")
def list_jobs(module: str | None = None, limit: int = 1000):
    return {"jobs": manager.list(module=module, limit=max(1, min(limit, 2000)))}


@router.get("/api/jobs/{job_id}/log")
def get_job_log(job_id: str):
    return manager.read_log(job_id)


@router.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    job = manager.get(job_id)
    if not job:
        return {"error": "任务不存在"}
    return job.to_dict()


class CancelResult(BaseModel):
    ok: bool


@router.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id: str):
    return {"ok": manager.cancel(job_id)}


@router.delete("/api/jobs/{job_id}")
def delete_job(job_id: str):
    return {"ok": manager.delete(job_id)}


@router.delete("/api/jobs")
def clear_finished_jobs():
    return {"ok": True, "deleted": manager.clear_finished()}
