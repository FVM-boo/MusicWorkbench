# -*- coding: utf-8 -*-
"""数据看板路由：总览播放数据 + 作品库按天查询。

数据来源均为既有产物，不新增数据源：
* 播放数据 -> platforms/fanqie/data/report.csv
* 作品库   -> exports/<date>/meta.json + songs/covers/lyrics
"""
from __future__ import annotations

import json
import os
import re

from fastapi import APIRouter, Body, HTTPException, Request
from pydantic import ValidationError

from ...config import AppPaths
from ...core import library_ops
from ...modules.collector import adapter as collector
from ...modules.collector.providers import get_provider
from ...modules.uploader import adapter as uploader

router = APIRouter()


@router.get("/api/dashboard/overview")
def overview(request: Request, platform: str = "fanqie"):
    paths: AppPaths = request.app.state.paths
    provider = get_provider(platform)
    rows = provider.report(paths)["rows"] if provider else []
    folders = uploader.list_export_folders(paths)
    return {
        "collector": {
            "days": len(rows),
            "latest": rows[-1] if rows else None,
            "platform": platform,
            "playback": provider.playback(paths) if provider else {"available": False, "cards": []},
        },
        "exports": {
            "count": len(folders),
            "latest": folders[0] if folders else None,
        },
    }


@router.get("/api/dashboard/trend")
def trend(request: Request, platform: str = "fanqie"):
    """按平台返回趋势数据（按统计日期升序）。"""
    paths: AppPaths = request.app.state.paths
    provider = get_provider(platform)
    if provider is None:
        return {"points": [], "platform": platform, "available": False,
                "reason": f"未知采集平台：{platform}"}
    data = provider.trend(paths)
    return {"platform": platform, **data}


@router.get("/api/dashboard/playback")
def playback(request: Request, platform: str = "fanqie"):
    """总览播放数据卡片：按平台 Provider 口径返回，不伪造缺失数据。"""
    paths: AppPaths = request.app.state.paths
    provider = get_provider(platform)
    if provider is None:
        return {"available": False, "reason": f"未知采集平台：{platform}", "cards": [],
                "date": "", "updated_at": "", "platform": platform}
    data = provider.playback(paths)
    return {"platform": platform, **data}


@router.get("/api/dashboard/works-status")
def works_status(request: Request, platform: str = "fanqie"):
    """作品状态统计；不可用的平台明确返回 available=false，不伪造 0 数据。"""
    provider = get_provider(platform)
    if provider is None:
        return {
            "available": False,
            "reason": f"未知采集平台：{platform}，暂不提供作品状态",
            "platform": platform,
            "statuses": [],
        }
    data = provider.works_status(request.app.state.paths)
    return {"platform": platform, **data}


# --------------------------------------------------------------------------- #
# 作品库
# --------------------------------------------------------------------------- #
def _exports_root(paths: AppPaths) -> str:
    """导出根目录：与 library_ops / music_search / pipeline.config 统一口径。"""
    return library_ops.exports_root(paths)


@router.get("/api/library/days")
def library_days(request: Request):
    """作品库可选日期列表（含每日歌曲数），新到旧。"""
    root = _exports_root(request.app.state.paths)
    if not os.path.isdir(root):
        return {"days": []}
    days = []
    for name in sorted(os.listdir(root), reverse=True):
        full = os.path.join(root, name)
        if not os.path.isdir(full) or not os.path.isfile(os.path.join(full, "meta.json")):
            continue
        count = 0
        try:
            with open(os.path.join(full, "meta.json"), "r", encoding="utf-8") as fh:
                meta = json.load(fh)
            songs = meta.get("歌曲", [])
            if isinstance(songs, list):
                count = len(songs)
        except (OSError, json.JSONDecodeError):
            pass
        days.append({"date": name, "count": count})
    return {"days": days}


@router.get("/api/library/songs")
def library_songs(request: Request, date: str, offset: int = 0, limit: int = 12):
    """某天作品库：限量返回歌曲卡片（含封面/歌词/时长），避免一次铺全部。

    date 仅允许 YYYY-MM-DD，防路径穿越。offset/limit 做分页。
    """
    import re
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="日期格式应为 YYYY-MM-DD")
    if offset < 0 or limit < 1 or limit > 60:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="offset/limit 超出范围")

    root = _exports_root(request.app.state.paths)
    day_dir = os.path.join(root, date)
    meta_path = os.path.join(day_dir, "meta.json")
    if not os.path.isfile(meta_path):
        return {"songs": [], "total": 0, "offset": offset, "has_more": False}

    try:
        with open(meta_path, "r", encoding="utf-8") as fh:
            meta = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return {"songs": [], "total": 0, "offset": offset, "has_more": False}

    songs = meta.get("歌曲", [])
    if not isinstance(songs, list):
        songs = []
    total = len(songs)
    page = songs[offset:offset + limit]

    items = []
    for song in page:
        if not isinstance(song, dict):
            continue
        title = str(song.get("标题", ""))
        cover_file = str(song.get("封面文件", ""))
        lyric_file = str(song.get("歌词文件", ""))
        mp3_file = str(song.get("MP3文件", ""))
        lyric = str(song.get("歌词", ""))
        if not lyric and lyric_file:
            try:
                with open(os.path.join(day_dir, "lyrics", lyric_file), "r", encoding="utf-8") as lf:
                    lyric = lf.read()
            except OSError:
                pass
        items.append({
            "seq": song.get("序号", 0),
            "title": title,
            "genre": str(song.get("类型", "")),
            "voice": str(song.get("音色", "")),
            "duration": str(song.get("时长", "")),
            "cover_url": f"/media/{date}/covers/{cover_file}" if cover_file else "",
            "audio_url": f"/media/{date}/songs/{mp3_file}" if mp3_file else "",
            "lyric": lyric[:400],           # 预览截断，不传全文
            "lyrics_chars": library_ops.lyric_chars(lyric),
            "created_at": library_ops.song_created_at(day_dir, song),
            "date": date,
            "lyric_file": lyric_file,
            "status": str(song.get("下载状态", "")),
        })

    return {
        "songs": items,
        "total": total,
        "offset": offset,
        "has_more": (offset + limit) < total,
    }


@router.post("/api/library/songs")
def add_library_songs_route(request: Request, body: dict = Body(...)):
    """批量添加作品库歌曲（JSON + base64，不依赖 multipart）。"""
    paths: AppPaths = request.app.state.paths
    try:
        payload = library_ops.AddLibrarySongsRequest.model_validate(body)
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", payload.date):
            raise ValueError("日期格式应为 YYYY-MM-DD")
        return library_ops.add_library_songs(
            paths, payload.date, [item.model_dump() for item in payload.items]
        )
    except ValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc.errors()[0].get("msg", "请求参数无效")))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/api/library/songs")
def delete_library_song_route(request: Request, body: dict = Body(...)):
    """删除作品库一首歌（需前端二次确认），并同步创作成品库对应曲目。"""
    paths: AppPaths = request.app.state.paths
    try:
        res = library_ops.delete_library_song(
            paths, str(body.get("date") or ""), int(body.get("seq") or 0), str(body.get("title") or "")
        )
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    root = getattr(request.app.state, "creator", None)
    if root is not None:
        res["creator_synced"] = library_ops.sync_creator_delete(
            paths, root.root, res["removed"], res["date"], res["vid"]
        )
    return res
