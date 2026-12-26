# -*- coding: utf-8 -*-
"""创作模块路由：创作台配置、任务队列、进度控制、预览编辑、报告与成品。"""
from __future__ import annotations

from fastapi import APIRouter, Body, HTTPException, Request
from pydantic import BaseModel, Field

from ...core import library_ops
from ...modules.creator import worker

router = APIRouter(prefix="/api/creator", tags=["creator"])


def _svc(request: Request):
    return request.app.state.creator


class CreateBatchIn(BaseModel):
    count: int = Field(5, ge=1, le=50)
    voice: str = "不限"
    theme: str = ""
    lyric_source: str = "ai"
    mode: str = "formal"
    model: str = "Sway v5.5"
    dedup: str = "standard"
    preview_first: bool = False
    daily_ids: list[str] = Field(default_factory=list, max_length=50)


class CreatorSettingsIn(BaseModel):
    deepseek_base_url: str | None = None
    deepseek_api_key: str | None = None
    deepseek_model: str | None = None
    miaoxiang_model: str | None = None
    auto_switch_model: bool | None = None
    headless: bool | None = None
    gen_timeout_sec: int | None = None


class TrackEditIn(BaseModel):
    title: str | None = Field(default=None, max_length=40)
    lyrics: str | None = Field(default=None, max_length=6000)
    prompt: str | None = Field(default=None, max_length=12000)


@router.get("/options")
def creator_options(request: Request):
    return _svc(request).options()


@router.get("/models")
def creator_models(request: Request, refresh: bool = False):
    """自动发现妙响官方当前可选模型并同步缓存/默认模型，附带今日额度标注。"""
    return _svc(request).discover_models(force=refresh)


class ResetQuotaIn(BaseModel):
    model: str | None = None


@router.post("/models/reset-quota")
def creator_reset_model_quota(request: Request, body: ResetQuotaIn = Body(default=ResetQuotaIn())):
    """手动清除今日模型额度标注（额度恢复/次日重置）。"""
    return _svc(request).reset_model_quota(body.model)


class SwitchModelIn(BaseModel):
    model: str
    allow_exhausted: bool = False


@router.post("/batches/{batch_id}/switch-model")
def creator_switch_batch_model(request: Request, batch_id: str, body: SwitchModelIn):
    """运行中任务手动切换妙响模型；额度耗尽待选模型时立即继续。"""
    try:
        return _svc(request).switch_batch_model(batch_id, body.model, body.allow_exhausted)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/daily-tracks")
def creator_daily_tracks(request: Request):
    """定稿曲库：每日定稿全部曲目，供创作台按曲点选。"""
    return {"tracks": _svc(request).list_daily_tracks()}


@router.get("/status")
def creator_status(request: Request, force: bool = False):
    return _svc(request).status(force=force)


@router.get("/settings")
def creator_get_settings(request: Request):
    return _svc(request).get_settings()


@router.put("/settings")
def creator_put_settings(request: Request, body: CreatorSettingsIn):
    try:
        return _svc(request).update_settings(body.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/settings/test-deepseek")
def creator_test_deepseek(request: Request):
    svc = _svc(request)
    cfg = worker.load_settings(svc.root)
    if not str(cfg.get("deepseek_api_key") or "").strip():
        raise HTTPException(status_code=400, detail="尚未配置 AI API Key")
    try:
        out = worker.deepseek_chat(cfg, [{"role": "user", "content": "请只输出 JSON：{\"ok\":true}"}], timeout=30)
        return {"ok": True, "reply": out[:120]}
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/batches")
def creator_batches(request: Request):
    return {"batches": _svc(request).list_batches()}


@router.post("/batches")
def creator_create_batch(request: Request, body: CreateBatchIn):
    try:
        batch = _svc(request).create_batch(body.model_dump())
        return {"ok": True, "batch": batch}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/batches")
def creator_clear_finished(request: Request):
    return _svc(request).clear_finished()


@router.get("/batches/{batch_id}")
def creator_get_batch(request: Request, batch_id: str):
    try:
        return _svc(request).get_batch(batch_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="任务不存在")


@router.delete("/batches/{batch_id}")
def creator_delete_batch(request: Request, batch_id: str):
    try:
        return _svc(request).delete_batch(batch_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="任务不存在")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/batches/{batch_id}/retry")
def creator_retry_batch(request: Request, batch_id: str):
    """复用原失败/已结束批次一键重试，不重建任务、不丢已写歌词与已导出曲目。"""
    try:
        return _svc(request).retry_batch(batch_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="任务不存在")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/batches/{batch_id}/pause")
def creator_pause(request: Request, batch_id: str):
    try:
        return _svc(request).pause(batch_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/batches/{batch_id}/resume")
def creator_resume(request: Request, batch_id: str):
    try:
        return _svc(request).resume(batch_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/batches/{batch_id}/stop")
def creator_stop(request: Request, batch_id: str):
    try:
        return _svc(request).stop(batch_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/batches/{batch_id}/sync-library")
def creator_sync_library(request: Request, batch_id: str, body: dict = Body(default={})):
    """把指定创作批次的已导出曲目同步到作品库（默认按今日日期）。"""
    try:
        return _svc(request).sync_batch_to_library(batch_id, date=body.get("date"))
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/batches/{batch_id}/confirm")
def creator_confirm(request: Request, batch_id: str):
    try:
        return _svc(request).confirm_preview(batch_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.put("/batches/{batch_id}/tracks/{index}")
def creator_update_track(request: Request, batch_id: str, index: int, body: TrackEditIn):
    try:
        batch = _svc(request).update_track(batch_id, index, {k: v for k, v in body.model_dump().items() if v is not None})
        return {"ok": True, "batch": batch}
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/library-song")
def creator_delete_library_song(request: Request, body: dict = Body(...)):
    """删除创作成品库一首歌（需前端二次确认），并同步作品库。"""
    try:
        return library_ops.delete_creator_exported_song(
            request.app.state.paths, _svc(request).root,
            str(body.get("batch_id") or ""), int(body.get("index") or 0),
        )
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/batches/{batch_id}/export-report")
def creator_export_report(request: Request, batch_id: str):
    try:
        res = _svc(request).export_report(batch_id)
        return res
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="任务不存在")