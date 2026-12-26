# -*- coding: utf-8 -*-
"""批量生产编排（方案 A：工作台管计划/状态/预检，浏览器生成由豆包技能执行）。

设计原则
--------
- 批次计划是唯一新增的可变数据，存 ``data/workbench_batches.json``；不改动
  daily_tracks / history / meta 等既有中文 schema。
- 每首的真实进度不依赖内存状态，而是按 ``data/raw/<date>/seq_<N>/`` 下的
  标准文件与 ``exports/<date>/meta.json`` 推导，EXE 重启、断线后仍可恢复。
- 本模块只做 prepare 与 archive **dry-run**；任何 ``--apply`` 仍走
  ``services.apply_archive`` 的二次确认与 archive 自身备份/阻断逻辑。
- 批量作业在单后台线程内串行执行，避免并发重定向 stdout 与并发写同一日期台账。
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from datetime import datetime

from fastapi import APIRouter, Request
from pydantic import BaseModel

from ..config import (
    DayLayout,
    asset_file,
    data_dir,
    final_lyric_file,
    play_file,
    send_file,
    track_raw_dir,
)
from . import services

BATCHES_FILE = "workbench_batches.json"
SID_FILE = "sid.txt"
TRACK_RE = re.compile(r"^T\d{2,3}$")
TAIL_CHARS = 4000

router = APIRouter(prefix="/api/batches", tags=["batches"])
jobs_router = APIRouter(prefix="/api/batch-jobs", tags=["batch-jobs"])

# 进程内作业记录：job_id -> job dict；current_id 指向最近/正在运行的作业。
_JOBS: dict[str, dict] = {}
_JOB_LOCK = threading.Lock()
_CURRENT_ID: str | None = None

# 最近一次 dry-run 结果（仅内存，按 batch_id -> {seq: result}）。
_DRY_RUN: dict[str, dict[int, dict]] = {}


# --------------------------------------------------------------------------- #
# 批次计划持久化
# --------------------------------------------------------------------------- #
def _batches_path(root: str) -> str:
    return os.path.join(data_dir(root), BATCHES_FILE)


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def load_batches(root: str) -> dict:
    path = _batches_path(root)
    data = services.load_json(path, {"batches": []})
    if not isinstance(data, dict) or not isinstance(data.get("batches"), list):
        return {"batches": []}
    return data


def save_batches(root: str, data: dict) -> None:
    path = _batches_path(root)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _find_batch(root: str, batch_id: str) -> dict:
    for batch in load_batches(root)["batches"]:
        if batch.get("id") == batch_id:
            return batch
    raise FileNotFoundError(f"批次不存在：{batch_id}")


# --------------------------------------------------------------------------- #
# 状态推导（文件即状态）
# --------------------------------------------------------------------------- #
def _file_state(path: str) -> dict:
    if os.path.isfile(path):
        stat = os.stat(path)
        return {"exists": True, "bytes": stat.st_size, "mtime": stat.st_mtime}
    return {"exists": False, "bytes": 0, "mtime": 0}


def _read_sid(raw_dir: str) -> str:
    path = os.path.join(raw_dir, SID_FILE)
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read().strip()
    except OSError:
        return ""


def _read_asset_brief(raw_dir: str, seq: int) -> dict:
    """asset_N.json 存的是第 1 候选对象本身（顶层含 user_work_info）。"""
    path = asset_file(raw_dir, seq)
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return {"parse_error": True}

    info = data.get("user_work_info") if isinstance(data, dict) else None
    if not isinstance(info, dict):
        # 兼容误存整包响应的情况。
        assets = data.get("assets") if isinstance(data, dict) else None
        if isinstance(assets, list) and assets and isinstance(assets[0], dict):
            info = assets[0].get("user_work_info")
    if not isinstance(info, dict):
        return {}

    duration = info.get("Duration")
    try:
        duration_ms = int(duration) if duration not in (None, "") else None
    except (TypeError, ValueError):
        duration_ms = None
    return {
        "title": str(info.get("Title", "") or ""),
        "vid": str(info.get("VID", "") or ""),
        "work_id": str(info.get("WorkID", "") or ""),
        "duration_ms": duration_ms,
        "status": info.get("Status"),
    }


def _archived_map(root: str, date: str) -> dict[int, str]:
    layout = DayLayout(root, date)
    meta = services.load_json(layout.meta, {})
    songs = meta.get("歌曲", []) if isinstance(meta, dict) else []
    result: dict[int, str] = {}
    for song in songs:
        if not isinstance(song, dict):
            continue
        try:
            seq = int(song.get("序号"))
        except (TypeError, ValueError):
            continue
        result[seq] = str(song.get("标题", "") or "")
    return result


def derive_item(root: str, date: str, item: dict, archived: dict[int, str]) -> dict:
    seq = int(item["seq"])
    track = str(item.get("track", ""))
    raw_dir = track_raw_dir(root, date, seq)

    send = _file_state(send_file(raw_dir, seq))
    final = _file_state(final_lyric_file(raw_dir, seq))
    asset = _file_state(asset_file(raw_dir, seq))
    play = _file_state(play_file(raw_dir, seq))
    sid = _read_sid(raw_dir)
    asset_brief = _read_asset_brief(raw_dir, seq)

    archived_title = archived.get(seq, "")
    if archived_title:
        stage = "archived"
    elif asset["exists"] and play["exists"]:
        stage = "ready_archive"
    elif asset["exists"] or play["exists"] or sid:
        stage = "collecting"
    elif send["exists"] and final["exists"]:
        stage = "prepared"
    else:
        stage = "pending"

    return {
        "seq": seq,
        "track": track,
        "port": item.get("port"),
        "raw_dir": raw_dir,
        "stage": stage,
        "sid": sid,
        "files": {
            "send": send,
            "final": final,
            "asset": asset,
            "play": play,
        },
        "asset": asset_brief,
        "archived_title": archived_title,
    }


def enrich_batch(root: str, batch: dict, with_dry_run: bool = True) -> dict:
    date = batch["date"]
    archived = _archived_map(root, date)
    bid = batch.get("id", "")
    items = []
    counts: dict[str, int] = {}
    dry_map = _DRY_RUN.get(bid, {}) if with_dry_run else {}

    for raw_item in batch.get("items", []):
        view = derive_item(root, date, raw_item, archived)
        if with_dry_run:
            view["dry_run"] = dry_map.get(view["seq"])
        items.append(view)
        counts[view["stage"]] = counts.get(view["stage"], 0) + 1

    items.sort(key=lambda x: x["seq"])
    return {
        "id": bid,
        "date": date,
        "start_seq": batch.get("start_seq"),
        "port_base": batch.get("port_base"),
        "note": batch.get("note", ""),
        "created_at": batch.get("created_at", ""),
        "count": len(items),
        "stage_counts": counts,
        "items": items,
    }


# --------------------------------------------------------------------------- #
# 请求模型
# --------------------------------------------------------------------------- #
class CreateBatchIn(BaseModel):
    date: str
    start_seq: int = 1
    tracks: list[str]
    port_base: int = 8801
    note: str = ""
    allow_seq_overlap: bool = False


class SeqFilterIn(BaseModel):
    seqs: list[int] | None = None


# --------------------------------------------------------------------------- #
# 批次 CRUD
# --------------------------------------------------------------------------- #
def list_batches(root: str) -> dict:
    root = services.root_or_400(root)
    data = load_batches(root)
    return {
        "batches": [
            enrich_batch(root, batch) for batch in reversed(data["batches"])
        ]
    }


@router.get("")
def list_batches_route(request: Request):
    return list_batches(request.app.state.root)


def create_batch(root: str, body: CreateBatchIn):
    root = services.root_or_400(root)
    date = services.require_date(body.date)
    if body.start_seq < 1:
        raise ValueError("起始序号 start_seq 必须 >= 1")
    if not (1024 <= body.port_base <= 65000):
        raise ValueError("bridge 起始端口应在 1024-65000")

    tracks: list[str] = []
    for track in body.tracks:
        track = str(track or "").strip()
        if not TRACK_RE.fullmatch(track):
            raise ValueError(f"track 编号格式不正确：{track}")
        if track not in tracks:
            tracks.append(track)
    if not tracks:
        raise ValueError("至少选择一个曲目")

    data = load_batches(root)
    existing_seqs: dict[int, str] = {}
    for old in data["batches"]:
        if old.get("date") == date:
            for it in old.get("items", []):
                existing_seqs[int(it["seq"])] = old.get("id", "")

    raw_date_dir = os.path.join(root, "data", "raw", date)
    raw_seqs: set[int] = set()
    if os.path.isdir(raw_date_dir):
        for name in os.listdir(raw_date_dir):
            if name.startswith("seq_"):
                try:
                    raw_seqs.add(int(name.split("_", 1)[1]))
                except ValueError:
                    pass
    archived = _archived_map(root, date)

    items = []
    warnings: list[str] = []
    overlap_meta: list[int] = []
    overlap_raw: list[int] = []
    overlap_plan: list[int] = []
    for offset, track in enumerate(tracks):
        seq = body.start_seq + offset
        port = body.port_base + offset
        if port > 65535:
            raise ValueError("曲目过多导致端口超出 65535，请调小起始端口")
        items.append({"track": track, "seq": seq, "port": port})
        if seq in archived:
            overlap_meta.append(seq)
        if seq in raw_seqs:
            overlap_raw.append(seq)
        if seq in existing_seqs:
            overlap_plan.append(seq)

    if overlap_meta:
        warnings.append(f"序号已在 exports/{date}/meta.json 归档：{overlap_meta}")
    if overlap_raw:
        warnings.append(f"序号在 data/raw/{date} 已有采集目录：{overlap_raw}")
    if overlap_plan:
        warnings.append(f"序号已存在于同日其他批次计划：{overlap_plan}")
    if warnings and not body.allow_seq_overlap:
        raise RuntimeError(
            "；".join(warnings) + "。确认是续号/重跑后传 allow_seq_overlap=true 强制创建。"
        )

    batch = {
        "id": "B" + datetime.now().strftime("%Y%m%d%H%M%S") + uuid.uuid4().hex[:4],
        "date": date,
        "start_seq": body.start_seq,
        "port_base": body.port_base,
        "note": body.note,
        "created_at": _now(),
        "items": items,
    }
    data["batches"].append(batch)
    save_batches(root, data)
    result = enrich_batch(root, batch)
    result["warnings"] = warnings
    return result


@router.post("")
def create_batch_route(request: Request, body: CreateBatchIn):
    return create_batch(request.app.state.root, body)


def get_batch(root: str, batch_id: str) -> dict:
    root = services.root_or_400(root)
    batch = _find_batch(root, batch_id)
    return enrich_batch(root, batch)


@router.get("/{batch_id}")
def get_batch_route(request: Request, batch_id: str):
    return get_batch(request.app.state.root, batch_id)


# --------------------------------------------------------------------------- #
# 后台串行作业：批量 prepare / 批量 dry-run
# --------------------------------------------------------------------------- #
def _selected_items(batch: dict, seqs: list[int] | None) -> list[dict]:
    items = sorted(batch.get("items", []), key=lambda x: int(x["seq"]))
    if not seqs:
        return items
    wanted = {int(s) for s in seqs}
    return [it for it in items if int(it["seq"]) in wanted]


def _tail(text: str) -> str:
    text = text or ""
    return text[-TAIL_CHARS:] if len(text) > TAIL_CHARS else text


def _run_job(root: str, batch_id: str, kind: str, targets: list[dict]) -> None:
    job = _JOBS[_CURRENT_ID]  # type: ignore[index]
    batch = _find_batch(root, batch_id)
    date = batch["date"]
    results: list[dict] = []
    dry_map: dict[int, dict] = {}

    for index, item in enumerate(targets, start=1):
        seq = int(item["seq"])
        track = str(item["track"])
        job["done"] = index - 1
        job["current_seq"] = seq
        job["current_track"] = track
        started = time.time()

        try:
            if kind == "prepare":
                res = services.run_prepare(
                    root, {"date": date, "seq": seq, "track": track}
                )
            else:
                raw_dir = track_raw_dir(root, date, seq)
                sid = _read_sid(raw_dir)
                res = services.plan_archive(
                    root,
                    {
                        "date": date,
                        "seq": seq,
                        "track": track,
                        "raw": raw_dir,
                        "sid": sid,
                    },
                )
            entry = {
                "seq": seq,
                "track": track,
                "ok": bool(res.get("ok")),
                "code": res.get("code"),
                "elapsed_ms": int((time.time() - started) * 1000),
                "output": _tail(res.get("output", "")),
            }
        except Exception as exc:  # noqa: BLE001 - 单首失败不中断整批
            entry = {
                "seq": seq,
                "track": track,
                "ok": False,
                "code": -1,
                "elapsed_ms": int((time.time() - started) * 1000),
                "output": f"{type(exc).__name__}: {exc}",
            }

        results.append(entry)
        job["results"] = list(results)
        job["done"] = index
        if kind == "dry_run":
            dry_map[seq] = {
                "ok": entry["ok"],
                "code": entry["code"],
                "summary": _tail(entry["output"])[-1200:],
                "at": _now(),
            }
            _DRY_RUN.setdefault(batch_id, {}).update(dry_map)

    job["running"] = False
    job["finished_at"] = _now()
    job["current_seq"] = None
    job["ok_count"] = sum(1 for r in results if r["ok"])
    job["fail_count"] = len(results) - job["ok_count"]


def _start_job(root: str, batch_id: str, kind: str, seqs: list[int] | None) -> dict:
    global _CURRENT_ID

    with _JOB_LOCK:
        if _CURRENT_ID and _JOBS.get(_CURRENT_ID, {}).get("running"):
            raise RuntimeError("已有批量作业在运行，请等待完成或查看当前作业")

        batch = _find_batch(root, batch_id)
        targets = _selected_items(batch, seqs)
        if not targets:
            raise ValueError("没有选中的曲目")

        job_id = uuid.uuid4().hex[:12]
        job = {
            "id": job_id,
            "kind": kind,
            "batch_id": batch_id,
            "date": batch["date"],
            "running": True,
            "total": len(targets),
            "done": 0,
            "current_seq": None,
            "current_track": None,
            "results": [],
            "started_at": _now(),
            "finished_at": None,
            "ok_count": 0,
            "fail_count": 0,
        }
        _JOBS[job_id] = job
        _CURRENT_ID = job_id

        thread = threading.Thread(
            target=_run_job,
            args=(root, batch_id, kind, targets),
            name=f"batch-{kind}-{job_id}",
            daemon=True,
        )
        thread.start()
        return dict(job)


@router.post("/{batch_id}/prepare")
def batch_prepare(request: Request, batch_id: str, body: SeqFilterIn):
    root = services.root_or_400(request.app.state.root)
    _find_batch(root, batch_id)
    return _start_job(root, batch_id, "prepare", body.seqs)


@router.post("/{batch_id}/dry-run")
def batch_dry_run(request: Request, batch_id: str, body: SeqFilterIn):
    root = services.root_or_400(request.app.state.root)
    _find_batch(root, batch_id)
    return _start_job(root, batch_id, "dry_run", body.seqs)


@jobs_router.get("/current")
def current_job():
    if not _CURRENT_ID or _CURRENT_ID not in _JOBS:
        return {"job": None}
    return {"job": _JOBS[_CURRENT_ID]}


@jobs_router.get("/{job_id}")
def get_job(job_id: str):
    job = _JOBS.get(job_id)
    if not job:
        raise FileNotFoundError(f"作业不存在或已随进程重启清除：{job_id}")
    return {"job": job}
