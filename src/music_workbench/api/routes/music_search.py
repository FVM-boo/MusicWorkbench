# -*- coding: utf-8 -*-
"""作品库歌曲只读搜索与受控播放。

默认只搜索本程序作品库（exports/<date>/meta.json 中登记的歌曲），
不扫描整块磁盘，不修改/移动/删除任何文件。
"""
from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse

from ...core import library_ops

router = APIRouter()

AUDIO_EXTS = {".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg"}
MAX_RESULTS = 100


def _exports_root(request: Request) -> Path:
    """与作品库完全一致的导出根目录（统一来自 request.app.state.paths）。"""
    return Path(library_ops.exports_root(request.app.state.paths))


def _audio_root(request: Request) -> Path:
    """受控播放允许的根目录：与作品库导出根同源，防止路径越界。"""
    return _exports_root(request).resolve().parent


def _matches(text: str, keyword: str) -> bool:
    if not keyword:
        return True
    lowered = text.lower()
    return all(tok.lower() in lowered for tok in keyword.split() if tok.strip())


@router.get("/api/library/search-music")
def search_music(
    request: Request,
    q: str = Query(..., min_length=1, max_length=80),
    limit: int = Query(40, ge=1, le=MAX_RESULTS),
):
    """按关键词搜索本程序作品库中的歌曲（标题/类型/音色）。"""
    root = _exports_root(request)
    keyword = q.strip()
    results = []
    if not root.is_dir():
        return {"files": results, "total": 0, "truncated": False}

    for day_dir in sorted(root.iterdir(), reverse=True):
        if not day_dir.is_dir():
            continue
        meta_path = day_dir / "meta.json"
        if not meta_path.is_file():
            continue
        try:
            with open(meta_path, "r", encoding="utf-8") as fh:
                meta = json.load(fh)
        except (OSError, json.JSONDecodeError):
            continue
        songs = meta.get("歌曲", [])
        if not isinstance(songs, list):
            continue
        date = day_dir.name
        for song in songs:
            if not isinstance(song, dict):
                continue
            title = str(song.get("标题", ""))
            genre = str(song.get("类型", ""))
            voice = str(song.get("音色", ""))
            if not (_matches(title, keyword) or _matches(genre, keyword) or _matches(voice, keyword)):
                continue
            mp3_file = str(song.get("MP3文件", ""))
            cover_file = str(song.get("封面文件", ""))
            results.append({
                "name": title,
                "date": date,
                "genre": genre,
                "voice": voice,
                "duration": str(song.get("时长", "")),
                "path": str(day_dir / "songs" / mp3_file) if mp3_file else "",
                "cover_url": f"/media/{date}/covers/{cover_file}" if cover_file else "",
                "play_url": f"/media/{date}/songs/{quote(mp3_file)}" if mp3_file else "",
            })
            if len(results) >= limit:
                return {"files": results, "total": len(results), "truncated": True}
    return {"files": results, "total": len(results), "truncated": False}


@router.get("/api/library/audio")
def audio(request: Request, path: str = Query(..., min_length=1)):
    """受控播放本程序歌曲：白名单扩展名 + 必须位于允许根内。"""
    target = Path(path).resolve()
    if target.suffix.lower() not in AUDIO_EXTS:
        raise HTTPException(status_code=400, detail="仅支持音频文件")
    try:
        target.relative_to(_audio_root(request))
    except ValueError:
        raise HTTPException(status_code=403, detail="文件路径超出允许范围")
    if not target.is_file():
        raise HTTPException(status_code=404, detail="文件不存在")
    return FileResponse(str(target), media_type="audio/mpeg")
