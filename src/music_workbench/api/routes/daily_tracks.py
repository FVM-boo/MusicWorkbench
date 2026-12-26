# -*- coding: utf-8 -*-
"""每日定稿歌曲：查看与修改 daily_tracks.json 的完整制作详情。

写回前自动备份原文件，原子替换，保持既有 JSON schema 与提示词结构不变。
"""
from __future__ import annotations

import json
import os
import re
import shutil
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ...core.daily_platforms import (
    PLATFORMS,
    PLATFORM_ORDER,
    classify_all,
    classify_track,
    platform_summary,
)

router = APIRouter()

TITLE_RE = re.compile(r"《([^《》\r\n]+)》")
SECTION_RE = re.compile(r"(【[^】]*】)")


def _daily_path(request: Request) -> Path:
    """与 pipeline.daily_check / prepare 完全一致的数据根解析。"""
    try:
        from ...modules.pipeline.config import daily_tracks_path, find_root
        return Path(daily_tracks_path(find_root()))
    except Exception:
        paths = request.app.state.paths
        return Path(paths.data()) / "daily_tracks.json"


def _load(path: Path) -> dict:
    if not path.is_file():
        raise HTTPException(status_code=404, detail="缺少每日曲目文件")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError):
        raise HTTPException(status_code=500, detail="读取每日曲目失败：文件格式异常")
    if not isinstance(data, dict) or not isinstance(data.get("每日曲目"), list):
        raise HTTPException(status_code=500, detail="每日曲目文件格式异常")
    return data


def _replace_title(prompt: str, title: str) -> str:
    new_title = title.strip()
    if not new_title:
        return prompt
    if TITLE_RE.search(prompt):
        return TITLE_RE.sub(f"《{new_title}》", prompt, count=1)
    return f"歌名《{new_title}》\n" + prompt


def _parse_prompt(prompt: str) -> tuple[str, list[dict]]:
    """把提示词拆成开头说明 + 有序的【标签】块，完整保留原始换行与措辞。"""
    parts = SECTION_RE.split(prompt or "")
    header = parts[0] if parts else ""
    sections = [
        {"label": parts[i], "body": parts[i + 1]}
        for i in range(1, len(parts) - 1, 2)
    ]
    return header, sections


def _lyric_chars(sections: list[dict]) -> int:
    """统计定稿歌词区字数（不含标签与空白），供定稿列表展示。"""
    body = ""
    for s in sections:
        if "定稿" in s.get("label", "") and "歌词" in s.get("label", ""):
            body = s.get("body", "")
            break
    if not body:
        for s in sections:
            if s.get("label", "").startswith("【歌词】"):
                body = s.get("body", "")
                break
    return len(re.sub(r"\s+", "", body))


def _parse_track(track: dict) -> dict:
    prompt = str(track.get("提示词", ""))
    m = TITLE_RE.search(prompt)
    header, sections = _parse_prompt(prompt)
    # 缺分类字段时读时临时计算，不静默写盘；已人工指定时保留人工值。
    computed = classify_track(track)
    platform = str(track.get("平台") or computed["platform"])
    reason = str(track.get("平台依据") or computed["reason"])
    return {
        "id": str(track.get("id", "")),
        "标题": m.group(1).strip() if m else "",
        "类型": str(track.get("类型", "")),
        "音色": str(track.get("音色", "")),
        "纯音乐": bool(track.get("纯音乐", False)),
        "歌词字数": _lyric_chars(sections),
        "提示词": prompt,
        "header": header,
        "sections": sections,
        "平台": platform,
        "平台依据": reason,
    }


def _atomic_write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    backup_dir = path.parent / "_backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup = backup_dir / f"daily_tracks_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json.bak"
    shutil.copy2(path, backup)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, path)


def _platform_options() -> list[dict]:
    """三平台元数据，供前端选择框与配额展示。"""
    return [
        {
            "id": pid,
            "value": pid,
            "label": PLATFORMS[pid]["label"],
            "quota": PLATFORMS[pid]["quota"],
            "audience": PLATFORMS[pid]["audience"],
            "styles": PLATFORMS[pid]["styles"],
            "emotions": PLATFORMS[pid]["emotions"],
            "notes": PLATFORMS[pid]["notes"],
            **({"sub_channels": PLATFORMS[pid]["sub_channels"]} if "sub_channels" in PLATFORMS[pid] else {}),
        }
        for pid in PLATFORM_ORDER
    ]


@router.get("/api/daily-tracks")
def get_daily_tracks(request: Request):
    path = _daily_path(request)
    data = _load(path)
    tracks = [t for t in data["每日曲目"] if isinstance(t, dict)]
    return {
        "path": str(path),
        "每日数量": data.get("每日数量", 0),
        "随机戏腔": bool(data.get("随机戏腔", False)),
        "站点": str(data.get("站点", "")),
        "音色增强": str(data.get("音色增强", "")),
        "tracks": [_parse_track(t) for t in tracks],
        "平台汇总": platform_summary(tracks),
        "平台选项": _platform_options(),
    }


class DailySettingsIn(BaseModel):
    每日数量: int = Field(ge=0, le=100)
    平台: str | None = Field(default=None, max_length=20)
    随机戏腔: bool | None = None
    站点: str | None = Field(default=None, max_length=500)
    音色增强: str | None = Field(default=None, max_length=20000)


def _next_track_index(tracks: list[dict]) -> int:
    """返回未被占用的最小 Txx 编号（从 1 起），避免删除后新增曲目撞号。"""
    used = {str(t.get("id", "")) for t in tracks if isinstance(t, dict)}
    idx = 1
    while f"T{idx:02d}" in used:
        idx += 1
    return idx


def _track_platform(track: dict) -> str:
    """读取曲目所属平台；缺字段时按规则临时归属，保证与 GET 口径一致。"""
    pid = str(track.get("平台") or "").strip()
    if pid in PLATFORM_ORDER:
        return pid
    return classify_track(track)["platform"]


def _platform_default_track(platform: str) -> dict:
    """某平台暂无曲目时新增所用的风格模板，贴合该平台定位。"""
    defaults = {
        "qishui": (
            "中文 Vocal 情绪流行·前8秒进副歌",
            "中文女声·中音清亮有叙事感，副歌情绪爆发",
            "全自动创作 中文 Vocal 情绪流行·前8秒进副歌，歌名《新定稿》，风格锚定：通勤戴耳机与开车场景适配，前 8 秒抓耳进副歌，遗憾爆发、自我觉醒或逆袭燃向，两广口语情绪表达自然；旋律编曲原创；歌词按下方定稿逐字演唱。\n"
            "【歌词】请在下方定稿区填写主题意象\n"
            "【旋律】前 8 秒进副歌，抓耳记忆点，情绪层层推进\n"
            "【人声】中文女声中音清亮，咬字细腻，副歌爆发\n"
            "【乐器编排】现代流行编曲，副歌铺开不喧宾夺主\n"
            "【节拍律动】96-118 BPM，四四拍\n"
            "【封面】情绪氛围感，无文字无水印\n"
            "【歌词（定稿，逐字演唱，不增删不改写）】\n〔主歌1〕\n请在此填写定稿歌词\n"
            "【曲风制作与时长】成品时长 2:00-5:00，结尾渐弱完整收束。\n"
            "【不要】慢板说教、英文歌词、现成歌名、硬切结尾。",
        ),
        "tencent": (
            "中文 Vocal 都市情感流行·品质抒情",
            "中文女声·中音温润细腻，副歌旋律好记耐跟唱",
            "全自动创作 中文 Vocal 都市情感流行·品质抒情，歌名《新定稿》，风格锚定：QQ 音乐与酷我酷狗主动搜歌场景，重制作质感与编曲层次，副歌直白、旋律好记、适合长途与跟唱；旋律编曲原创；歌词按下方定稿逐字演唱。\n"
            "【歌词】请在下方定稿区填写主题意象\n"
            "【旋律】主歌叙事、副歌上扬，朗朗上口\n"
            "【人声】中文女声中音温润，气口自然，细节耐听\n"
            "【乐器编排】层次分明，钢琴弦乐与轻打击乐铺底\n"
            "【节拍律动】88-112 BPM，四四拍\n"
            "【封面】品质质感，无文字无水印\n"
            "【歌词（定稿，逐字演唱，不增删不改写）】\n〔主歌1〕\n请在此填写定稿歌词\n"
            "【曲风制作与时长】成品时长 2:00-5:00，结尾渐弱完整收束。\n"
            "【不要】口水编曲、英文歌词、现成歌名、硬切结尾。",
        ),
    }
    kind, voice, prompt = defaults.get(platform, defaults["tencent"])
    return {"类型": kind, "音色": voice, "提示词": prompt}


def _make_track(idx: int, template: dict | None, platform: str | None = None) -> dict:
    """新增定稿曲目：沿用模板结构与口径，ID 连续、歌名可直接修改。

    platform 指定时仅克隆同平台模板（否则用该平台专属风格模板），
    并强制写入所属平台，避免新增曲目被规则重新分到别的平台。
    """
    tid = f"T{idx:02d}"
    if platform and platform in PLATFORM_ORDER and (
        not isinstance(template, dict) or _track_platform(template) != platform
    ):
        template = _platform_default_track(platform)
    base = dict(template) if isinstance(template, dict) else {}
    prompt = str(base.get("提示词") or "")
    if not prompt:
        prompt = (
            "全自动创作 中文 Vocal 广场舞强拍·四四拍，歌名《新定稿》，风格锚定：强拍清晰、外放耐听、旋律编曲原创。\n"
            "【歌词】请在下方定稿区填写主题意象\n"
            "【旋律】主歌平稳、副歌上扬，易唱易记\n"
            "【人声】中文女声中音明亮自然\n"
            "【乐器编排】强拍 Kick 与拍手打底，主奏清晰\n"
            "【节拍律动】120-128 BPM，四四拍\n"
            "【封面】明亮开阔、无文字无水印\n"
            "【歌词（定稿，逐字演唱，不增删不改写）】\n〔主歌1〕\n请在此填写定稿歌词\n"
            "【曲风制作与时长】成品时长 2:00-5:00，结尾渐弱完整收束。\n"
            "【不要】慢板抒情、英文歌词、现成歌名、硬切结尾。"
        )
    prompt = _replace_title(prompt, f"新定稿 {tid}")
    track = {
        "id": tid,
        "类型": str(base.get("类型") or "中文 Vocal 广场舞强拍·四四拍"),
        "音色": str(base.get("音色") or "中文女声·中音明亮爽朗"),
        "纯音乐": False,
        "提示词": prompt,
    }
    cls = classify_track(track)
    track["平台"] = platform if platform in PLATFORM_ORDER else cls["platform"]
    track["平台依据"] = "按平台手动新增" if platform in PLATFORM_ORDER else cls["reason"]
    return track


@router.put("/api/daily-tracks/settings")
def update_daily_settings(request: Request, body: DailySettingsIn):
    """修改每日数量（全量或指定平台）与顶层自定义设置；写回前自动备份。

    平台为空或 all：沿用全量口径，维护顶层「每日数量」= 目标数量；
    平台为 qishui/fanqie/tencent：仅在该平台内增删曲目，其它平台与 ID 不变，
    顶层「每日数量」自动重算为全量曲目总数。
    """
    scope = (body.平台 or "").strip()
    if scope and scope != "all" and scope not in PLATFORM_ORDER:
        raise HTTPException(status_code=400, detail="平台仅支持 all / qishui / fanqie / tencent")
    path = _daily_path(request)
    data = _load(path)
    tracks = data["每日曲目"]
    target = body.每日数量
    if scope and scope != "all":
        scoped = [t for t in tracks if isinstance(t, dict) and _track_platform(t) == scope]
        current = len(scoped)
        if target > current:
            template = scoped[-1] if scoped else (tracks[-1] if tracks else None)
            for _ in range(target - current):
                if len(tracks) >= 100:
                    raise HTTPException(status_code=400, detail="每日定稿总数量上限为 100 首")
                tracks.append(_make_track(_next_track_index(tracks), template, platform=scope))
        elif target < current:
            remove_ids = {
                str(t.get("id", "")) for t in scoped[target:]
            }
            tracks[:] = [t for t in tracks if not (isinstance(t, dict) and str(t.get("id", "")) in remove_ids)]
        platform_count = sum(1 for t in tracks if isinstance(t, dict) and _track_platform(t) == scope)
        data["每日数量"] = len(tracks)
    else:
        while len(tracks) > target:
            tracks.pop()
        template = tracks[-1] if tracks else None
        while len(tracks) < target:
            tracks.append(_make_track(_next_track_index(tracks), template))
        data["每日数量"] = target
    if body.随机戏腔 is not None:
        data["随机戏腔"] = bool(body.随机戏腔)
    if body.站点 is not None:
        data["站点"] = body.站点.strip()
    if body.音色增强 is not None:
        data["音色增强"] = body.音色增强
    _atomic_write(path, data)
    return {
        "ok": True,
        "每日数量": len(tracks),
        "平台": scope or "all",
        "平台数量": sum(1 for t in tracks if isinstance(t, dict) and _track_platform(t) == scope) if scope and scope != "all" else len(tracks),
        "随机戏腔": bool(data.get("随机戏腔", False)),
        "站点": str(data.get("站点", "")),
        "音色增强": str(data.get("音色增强", "")),
        "曲目数": len(tracks),
    }


class DailyDeleteIn(BaseModel):
    ids: list[str] = Field(default_factory=list, max_length=100)


@router.delete("/api/daily-tracks")
def delete_daily_tracks(request: Request, body: DailyDeleteIn):
    """按 id 批量移除每日定稿曲目，不重排剩余编号，写回前备份并原子替换。"""
    ids = list(dict.fromkeys(str(x).strip() for x in body.ids if str(x).strip()))
    if not ids:
        raise HTTPException(status_code=400, detail="请提供要删除的曲目 id")
    path = _daily_path(request)
    data = _load(path)
    tracks = data["每日曲目"]
    existing = {str(t.get("id", "")) for t in tracks if isinstance(t, dict)}
    missing = [tid for tid in ids if tid not in existing]
    if missing:
        raise HTTPException(status_code=404, detail=f"未找到曲目：{', '.join(missing)}")
    target = set(ids)
    remaining = [t for t in tracks if not (isinstance(t, dict) and str(t.get("id", "")) in target)]
    deleted = len(tracks) - len(remaining)
    if deleted == 0:
        raise HTTPException(status_code=404, detail="未找到可删除的曲目")
    data["每日曲目"] = remaining
    data["每日数量"] = len(remaining)
    _atomic_write(path, data)
    return {
        "ok": True,
        "deleted": deleted,
        "remaining": len(remaining),
        "每日数量": len(remaining),
        "ids": ids,
    }


class TrackEditIn(BaseModel):
    标题: str = Field(default="", max_length=120)
    提示词: str = Field(default="", max_length=60000)
    类型: str | None = Field(default=None, max_length=200)
    音色: str | None = Field(default=None, max_length=300)
    纯音乐: bool | None = None
    平台: str | None = Field(default=None, max_length=40)


class ClassifyIn(BaseModel):
    force: bool = False


@router.post("/api/daily-tracks/classify")
def classify_daily_tracks(request: Request, body: ClassifyIn | None = None):
    """按三平台规则批量补齐分类字段；写前备份并原子替换，不改写任何原有曲目字段。"""
    force = bool(body.force) if body is not None else False
    path = _daily_path(request)
    data = _load(path)
    tracks = [t for t in data["每日曲目"] if isinstance(t, dict)]
    results = classify_all(tracks)
    updated = 0
    for track, result in zip(tracks, results):
        if force or not track.get("平台"):
            track["平台"] = result["platform"]
            track["平台依据"] = result["reason"]
            updated += 1
    if updated:
        _atomic_write(path, data)
    summary = platform_summary(tracks)
    return {
        "ok": True,
        "updated": updated,
        "force": force,
        "counts": summary["counts"],
        "平台汇总": summary,
    }


@router.put("/api/daily-tracks/{track_id}")
def update_daily_track(request: Request, track_id: str, body: TrackEditIn):
    if body.平台 is not None and body.平台 not in PLATFORMS:
        raise HTTPException(status_code=400, detail="平台仅支持 qishui / fanqie / tencent")
    path = _daily_path(request)
    data = _load(path)
    for track in data["每日曲目"]:
        if not isinstance(track, dict) or str(track.get("id", "")) != track_id:
            continue
        if body.类型 is not None:
            track["类型"] = body.类型
        if body.音色 is not None:
            track["音色"] = body.音色
        if body.纯音乐 is not None:
            track["纯音乐"] = body.纯音乐
        prompt = body.提示词 or str(track.get("提示词", ""))
        track["提示词"] = _replace_title(prompt, body.标题)
        if body.平台 is not None:
            track["平台"] = body.平台
            track["平台依据"] = "手动指定"
        _atomic_write(path, data)
        return {"ok": True, "track": _parse_track(track)}
    raise HTTPException(status_code=404, detail=f"未找到曲目 {track_id}")
