# -*- coding: utf-8 -*-
"""作品库与创作成品库的统一读取统计与安全删除（双向同步）。

作品库数据源：<pipeline_root>/exports/<YYYY-MM-DD>/meta.json + songs/covers/lyrics。
创作成品库数据源：<root>/data/creator/batches/<batch>.json + <root>/exports/creator/<batch>/。
删除均需调用方先做二次确认；写回前自动备份 meta.json / 批次文件。
"""
from __future__ import annotations

import base64
import binascii
import json
import os
import re
import shutil
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, Field

DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
DURATION_RE = re.compile(r"\d{1,2}:\d{2}")
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".flac"}
COVER_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
LYRIC_EXTS = {".txt", ".lrc"}
MAX_AUDIO_BYTES = 30 * 1024 * 1024
MAX_COVER_BYTES = 8 * 1024 * 1024
MAX_LYRIC_BYTES = 200 * 1024
MAX_NAME_LEN = 80
MAX_TITLE_LEN = 120


class LibraryUploadFile(BaseModel):
    """单个上传文件：原始文件名 + base64 内容（不依赖 multipart）。"""

    name: str = ""
    data: str = ""


class LibrarySongItem(BaseModel):
    """待添加的一首作品：音频必填，封面与歌词可选。"""

    title: str = ""
    audio: LibraryUploadFile
    cover: LibraryUploadFile | None = None
    lyric: LibraryUploadFile | None = None
    duration: str = ""


class AddLibrarySongsRequest(BaseModel):
    """批量添加作品库歌曲请求体。"""

    date: str
    items: list[LibrarySongItem] = Field(min_length=1, max_length=20)


def exports_root(paths) -> str:
    """导出根唯一口径：与 dashboard / music_search / pipeline.config.find_root 一致。

    对 pipeline.data_root 要求 _looks_like_root，避免误设成 <业务根>/data
    导致 UI 与 CLI 读取两个不同目录。
    """
    try:
        from ..config import load_settings
        from ..modules.pipeline.config import _looks_like_root
        settings = load_settings()
        # 用户显式设置的 exports_root 对作品库/总览/媒体/上传统一生效，避免两套目录
        if settings.exports_root and os.path.isdir(settings.exports_root):
            return os.path.abspath(settings.exports_root)
        module = settings.modules.get("pipeline")
        if module and module.data_root and _looks_like_root(module.data_root):
            return os.path.join(module.data_root, "exports")
    except (ImportError, AttributeError, OSError):
        pass
    return os.path.join(paths.root, "exports")


def lyric_chars(text: str) -> int:
    return len(re.sub(r"\s+", "", text or ""))


def song_created_at(day_dir: str, song: dict) -> str:
    """优先取音频文件落盘时间作为入库时间，缺失时取当日日期。"""
    mp3 = os.path.join(day_dir, "songs", str(song.get("MP3文件") or ""))
    if song.get("MP3文件") and os.path.isfile(mp3):
        try:
            return datetime.fromtimestamp(os.path.getmtime(mp3)).strftime("%Y-%m-%d %H:%M")
        except OSError:
            pass
    return os.path.basename(day_dir)


def _atomic_json(path: str, data: dict) -> None:
    parent = os.path.dirname(path)
    os.makedirs(parent, exist_ok=True)
    backup_dir = os.path.join(parent, "_backups")
    os.makedirs(backup_dir, exist_ok=True)
    backup = os.path.join(backup_dir, Path(path).stem + "_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".json.bak")
    if os.path.isfile(path):
        shutil.copy2(path, backup)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, path)


def _size_label(max_bytes: int) -> str:
    """大小上限的可读文案。"""
    return f"{max_bytes // (1024 * 1024)}MB" if max_bytes >= 1024 * 1024 else f"{max_bytes // 1024}KB"


def _safe_stem(name: str) -> str:
    """清洗主文件名：去路径分隔符与 ..，仅留中文/字母/数字/下划线/连字符/空格。"""
    base = os.path.basename(str(name or "").replace("\\", "/"))
    stem = os.path.splitext(base)[0].replace("..", "")
    stem = re.sub(r"[^\w\u4e00-\u9fff\- ]", "_", stem, flags=re.UNICODE)
    stem = re.sub(r"\s+", " ", stem).strip(" ._")
    return stem[:MAX_NAME_LEN].strip(" ._") or "未命名"


def _decode_upload(up: dict | LibraryUploadFile | None,
                   exts: set[str], max_bytes: int, label: str) -> tuple[str, str, bytes] | None:
    """校验扩展名、大小与 base64，返回 (安全文件名, 主文件名, 解码字节)。"""
    if up is None:
        return None
    if isinstance(up, LibraryUploadFile):
        up = up.model_dump()
    if not isinstance(up, dict):
        raise ValueError(f"{label}格式无效")
    base = os.path.basename(str(up.get("name") or "").replace("\\", "/"))
    ext = os.path.splitext(base)[1].lower()
    if ext not in exts:
        raise ValueError(f"{label}仅支持 {', '.join(sorted(exts))} 格式")
    raw = str(up.get("data") or "").strip()
    if raw.startswith("data:"):
        raw = raw.split(",", 1)[-1] if "," in raw else ""
    raw = re.sub(r"\s+", "", raw)
    if not raw:
        raise ValueError(f"{label}内容为空")
    try:
        blob = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError(f"{label}base64 编码无效") from exc
    if not blob:
        raise ValueError(f"{label}内容为空")
    if len(blob) > max_bytes:
        raise ValueError(f"{label}超过大小上限（{_size_label(max_bytes)}）")
    stem = _safe_stem(base)
    return stem + ext, stem, blob


def _decode_lyric_text(blob: bytes) -> str:
    """歌词文本 UTF-8 优先，回退 GBK，再回退替换字符。"""
    for enc in ("utf-8", "gbk"):
        try:
            return blob.decode(enc)
        except UnicodeDecodeError:
            continue
    return blob.decode("utf-8", errors="replace")


def _unique_name(day_dir: str, sub: str, filename: str,
                 used: set[tuple[str, str]]) -> str:
    """避免覆盖目标目录任何现有文件以及同批次已分配的文件名。"""
    stem, ext = os.path.splitext(filename)
    candidate = filename
    n = 2
    while (sub, candidate.lower()) in used or os.path.isfile(os.path.join(day_dir, sub, candidate)):
        candidate = f"{stem}_{n}{ext}"
        n += 1
    used.add((sub, candidate.lower()))
    return candidate


def add_library_songs(paths, date: str, items: list[dict]) -> dict:
    """批量上传音频/封面/歌词到指定日期作品库，全程不覆盖现有文件。

    分两阶段执行：先完成全部解码与校验（任一失败不写盘），再落盘并原子更新 meta.json；
    落盘异常时清理本次新建文件后向上抛错。
    """
    date = str(date or "")
    if not DATE_RE.fullmatch(date):
        raise ValueError("日期格式应为 YYYY-MM-DD")
    try:
        datetime.strptime(date, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError("日期不是有效日历日期") from exc
    if not isinstance(items, list) or not (1 <= len(items) <= 20):
        raise ValueError("一次需添加 1 至 20 首歌曲")

    day_dir = os.path.join(exports_root(paths), date)
    used: set[tuple[str, str]] = set()
    prepared: list[dict] = []

    # 阶段 1：全部解码、校验并分配不冲突的文件名
    for idx, item in enumerate(items, 1):
        if not isinstance(item, dict):
            raise ValueError(f"第 {idx} 首歌曲数据无效")
        audio = _decode_upload(item.get("audio"), AUDIO_EXTS, MAX_AUDIO_BYTES, f"第 {idx} 首音频")
        if audio is None:
            raise ValueError(f"第 {idx} 首缺少音频文件")
        cover = _decode_upload(item.get("cover"), COVER_EXTS, MAX_COVER_BYTES, f"第 {idx} 首封面")
        lyric = _decode_upload(item.get("lyric"), LYRIC_EXTS, MAX_LYRIC_BYTES, f"第 {idx} 首歌词")

        title = str(item.get("title") or "").strip() or audio[1]
        title = title[:MAX_TITLE_LEN].strip() or "未命名"
        duration = str(item.get("duration") or "").strip()
        if duration and (not DURATION_RE.fullmatch(duration) or int(duration.split(":")[1]) > 59):
            raise ValueError(f"第 {idx} 首时长格式应为 mm:ss")

        lyric_text = _decode_lyric_text(lyric[2]) if lyric is not None else ""
        prepared.append({
            "title": title,
            "duration": duration,
            "audio_name": _unique_name(day_dir, "songs", audio[0], used),
            "audio_bytes": audio[2],
            "cover_name": _unique_name(day_dir, "covers", cover[0], used) if cover else "",
            "cover_bytes": cover[2] if cover else b"",
            "lyric_name": _unique_name(day_dir, "lyrics", lyric[1] + ".txt", used) if lyric else "",
            "lyric_text": lyric_text,
        })

    # 阶段 2：读取现有元数据（不存在则初始化）
    meta_path = os.path.join(day_dir, "meta.json")
    meta = {"歌曲": [], "数量": 0}
    if os.path.isfile(meta_path):
        try:
            with open(meta_path, "r", encoding="utf-8") as fh:
                loaded = json.load(fh)
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError("该日期的作品库元数据损坏，无法添加") from exc
        if not isinstance(loaded, dict) or not isinstance(loaded.get("歌曲"), list):
            raise ValueError("该日期的作品库元数据格式无效，无法添加")
        meta = loaded
    songs = meta["歌曲"]
    next_seq = max([int(s.get("序号") or 0) for s in songs if isinstance(s, dict)] or [0]) + 1

    created: list[str] = []
    added: list[dict] = []
    try:
        for sub in ("songs", "covers", "lyrics"):
            os.makedirs(os.path.join(day_dir, sub), exist_ok=True)
        for p in prepared:
            for sub, fname, blob in (
                ("songs", p["audio_name"], p["audio_bytes"]),
                ("covers", p["cover_name"], p["cover_bytes"]),
                ("lyrics", p["lyric_name"], p["lyric_text"].encode("utf-8")),
            ):
                if not fname:
                    continue
                full = os.path.join(day_dir, sub, fname)
                with open(full, "wb") as fh:
                    fh.write(blob)
                created.append(full)
            songs.append({
                "序号": next_seq,
                "标题": p["title"],
                "类型": "",
                "音色": "",
                "时长": p["duration"],
                "MP3文件": p["audio_name"],
                "封面文件": p["cover_name"],
                "歌词文件": p["lyric_name"],
                "歌词": p["lyric_text"],
                "下载状态": "OK",
            })
            added.append({"seq": next_seq, "title": p["title"]})
            next_seq += 1
        meta["歌曲"] = songs
        meta["数量"] = len(songs)
        _atomic_json(meta_path, meta)
    except Exception:
        for full in created:
            try:
                if os.path.isfile(full):
                    os.remove(full)
            except OSError:
                pass
        raise
    return {"ok": True, "date": date, "added": added, "total": len(songs)}


def _remove_song_files(day_dir: str, song: dict) -> list[str]:
    removed = []
    for key, sub in (("MP3文件", "songs"), ("封面文件", "covers"), ("歌词文件", "lyrics")):
        name = str(song.get(key) or "").strip()
        if not name or "/" in name or "\\" in name or name in (".", ".."):
            continue
        full = os.path.join(day_dir, sub, name)
        try:
            if os.path.isfile(full):
                os.remove(full)
                removed.append(full)
        except OSError:
            pass
    return removed


def delete_library_song(paths, date: str, seq: int, title: str = "") -> dict:
    """从作品库中删除指定曲目（校验日期与序号，备份后写回并清理文件）。"""
    if not DATE_RE.fullmatch(str(date or "")):
        raise ValueError("日期格式应为 YYYY-MM-DD")
    day_dir = os.path.join(exports_root(paths), str(date))
    meta_path = os.path.join(day_dir, "meta.json")
    if not os.path.isfile(meta_path):
        raise FileNotFoundError("未找到该日期的作品库")
    with open(meta_path, "r", encoding="utf-8") as fh:
        meta = json.load(fh)
    songs = meta.get("歌曲") or []
    idx = None
    for i, s in enumerate(songs):
        if isinstance(s, dict) and int(s.get("序号") or 0) == int(seq):
            if title and str(s.get("标题") or "") != title:
                continue
            idx = i
            break
    if idx is None:
        raise FileNotFoundError("未找到该歌曲")
    target = songs.pop(idx)
    for i, s in enumerate(songs, 1):
        if isinstance(s, dict):
            s["序号"] = i
    meta["歌曲"] = songs
    meta["数量"] = len(songs)
    _atomic_json(meta_path, meta)
    removed = _remove_song_files(day_dir, target)
    return {
        "ok": True, "date": date, "seq": seq,
        "removed": str(target.get("标题") or ""),
        "vid": str(target.get("VID") or ""),
        "work_id": str(target.get("WorkID") or ""),
        "files_removed": len(removed),
    }


def _batch_dir(root: str) -> str:
    return os.path.join(root, "data", "creator", "batches")


def _remove_creator_track_files(root: str, batch_id: str, track: dict) -> int:
    out = os.path.join(root, "exports", "creator", batch_id)
    removed = 0
    for key, sub in (("mp3_file", "songs"), ("cover_file", "covers"), ("lyric_file", "lyrics")):
        name = str(track.get(key) or "").strip()
        if not name or "/" in name or "\\" in name:
            continue
        full = os.path.join(out, sub, name)
        try:
            if os.path.isfile(full):
                os.remove(full)
                removed += 1
        except OSError:
            pass
    return removed


def _copy_unique_asset(src: str, day_dir: str, sub: str, filename: str, used: set[str]) -> str:
    """把创作成品文件复制到作品库日期目录，自动防重名，返回落盘文件名。"""
    if not filename or "/" in filename or "\\" in filename:
        return ""
    source = os.path.join(src, sub, filename)
    if not os.path.isfile(source):
        return ""
    stem, ext = os.path.splitext(filename)
    base = _safe_stem(stem) or "作品"
    target = f"{base}{ext}".lower()
    n = 2
    while target in used:
        target = f"{base}_{n}{ext}".lower()
        n += 1
    dest_dir = os.path.join(day_dir, sub)
    os.makedirs(dest_dir, exist_ok=True)
    shutil.copy2(source, os.path.join(dest_dir, target))
    used.add(target)
    return target


def sync_creator_batch_to_library(paths, root: str, batch_id: str,
                                  date: str | None = None) -> dict:
    """把创作批次已导出曲目同步到作品库（默认按今日日期 <YYYY-MM-DD>）。

    - 幂等：按 VID 或（来源批次 + 标题）跳过已同步曲目，重复调用不重复入库；
    - 复制 mp3/cover/lyric 到日期目录并防重名，meta.json 写前备份+原子替换；
    - 字段与作品库原有 schema 一致，兼容播放、歌词「词」、删除双向同步与终检。
    """
    if not re.fullmatch(r"[0-9a-z_-]+", str(batch_id or "")):
        raise ValueError("非法批次 ID")
    day = str(date or "").strip() or datetime.now().strftime("%Y-%m-%d")
    if not DATE_RE.fullmatch(day):
        raise ValueError("日期格式应为 YYYY-MM-DD")
    batch_path = os.path.join(_batch_dir(root), f"{batch_id}.json")
    if not os.path.isfile(batch_path):
        raise FileNotFoundError("未找到创作批次")
    with open(batch_path, "r", encoding="utf-8") as fh:
        batch = json.load(fh)
    if not isinstance(batch, dict):
        raise ValueError("创作批次文件格式异常")

    exported = [t for t in (batch.get("tracks") or []) if isinstance(t, dict) and t.get("status") == "exported" and t.get("mp3_file")]
    if not exported:
        return {"ok": True, "date": day, "batch_id": batch_id, "added": [], "skipped": 0, "total": 0}

    day_dir = os.path.join(exports_root(paths), day)
    for sub in ("songs", "covers", "lyrics"):
        os.makedirs(os.path.join(day_dir, sub), exist_ok=True)
    meta_path = os.path.join(day_dir, "meta.json")
    if os.path.isfile(meta_path):
        with open(meta_path, "r", encoding="utf-8") as fh:
            meta = json.load(fh)
        if not isinstance(meta, dict) or not isinstance(meta.get("歌曲"), list):
            raise ValueError("作品库 meta.json 格式异常")
    else:
        meta = {"歌曲": [], "数量": 0}
    songs = meta["歌曲"]

    used_names: set[str] = set()
    for sub in ("songs", "covers", "lyrics"):
        folder = os.path.join(day_dir, sub)
        if os.path.isdir(folder):
            for name in os.listdir(folder):
                if os.path.isfile(os.path.join(folder, name)):
                    used_names.add(name.lower())

    batch_src = os.path.join(root, "exports", "creator", batch_id)
    seq = max((int(s.get("序号") or 0) for s in songs if isinstance(s, dict)), default=0)
    added: list[str] = []
    skipped = 0
    for tr in exported:
        title = str(tr.get("title") or "").strip() or "未命名"
        vid = str(tr.get("vid") or "").strip()
        dup = any(
            (vid and str(s.get("VID") or "") == vid)
            or (str(s.get("来源批次") or "") == batch_id and str(s.get("标题") or "") == title)
            for s in songs if isinstance(s, dict)
        )
        if dup:
            skipped += 1
            continue
        mp3 = _copy_unique_asset(batch_src, day_dir, "songs", str(tr.get("mp3_file") or ""), used_names)
        if not mp3:
            continue
        cover = _copy_unique_asset(batch_src, day_dir, "covers", str(tr.get("cover_file") or ""), used_names)
        lyric_file = _copy_unique_asset(batch_src, day_dir, "lyrics", str(tr.get("lyric_file") or ""), used_names)
        lyric = ""
        if lyric_file:
            try:
                with open(os.path.join(day_dir, "lyrics", lyric_file), "r", encoding="utf-8") as lf:
                    lyric = lf.read()
            except OSError:
                pass
        if not lyric:
            lyric = str(tr.get("lyrics") or "")
        duration = str(tr.get("duration") or "")
        kind = str(tr.get("type") or "")
        voice = str(tr.get("voice") or "")
        seq += 1
        songs.append({
            "序号": seq,
            "标题": title,
            "类型": kind,
            "音色": voice,
            "SID": str(tr.get("sid") or ""),
            "VID": vid,
            "WorkID": str(tr.get("work_id") or ""),
            "时长ms": int(tr.get("duration_ms") or 0),
            "时长": duration,
            "MP3": "",
            "封面": "",
            "Summary": f"{kind}；{voice}；{duration}".strip("；"),
            "歌词": lyric,
            "MP3文件": mp3,
            "封面文件": cover,
            "歌词文件": lyric_file,
            "下载状态": "OK",
            "来源批次": batch_id,
        })
        added.append(title)
    meta["数量"] = len(songs)
    if added:
        _atomic_json(meta_path, meta)
    return {"ok": True, "date": day, "batch_id": batch_id,
            "added": added, "skipped": skipped, "total": len(songs)}


def sync_creator_delete(paths, root: str, title: str, date: str = "", vid: str = "") -> list[str]:
    """作品库删除后，同步把创作批次中对应已导出曲目标记为已删除。"""
    if not title:
        return []
    updated = []
    bdir = _batch_dir(root)
    if not os.path.isdir(bdir):
        return updated
    for name in os.listdir(bdir):
        if not name.endswith(".json"):
            continue
        path = os.path.join(bdir, name)
        try:
            with open(path, "r", encoding="utf-8") as fh:
                batch = json.load(fh)
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(batch, dict):
            continue
        changed = False
        bdate = str(batch.get("created_at") or "")[:10]
        for tr in batch.get("tracks") or []:
            if not isinstance(tr, dict) or tr.get("status") != "exported":
                continue
            same_vid = bool(vid and tr.get("vid") and str(tr.get("vid")) == vid)
            same_title = str(tr.get("title") or "") == title and (not date or bdate == date)
            if not (same_vid or same_title):
                continue
            removed = _remove_creator_track_files(root, batch.get("id", ""), tr)
            tr.update({
                "status": "deleted", "status_text": "已删除", "stage": "已删除",
                "mp3_file": "", "cover_file": "", "lyric_file": "", "lrc": "", "error": "",
            })
            changed = True
            updated.append(f"{title}（批次 {batch.get('id')}，清理 {removed} 个文件）")
        if changed:
            _atomic_json(path, batch)
    return updated


def delete_creator_exported_song(paths, root: str, batch_id: str, index: int) -> dict:
    """删除创作成品库中一首已导出歌曲，并同步作品库对应曲目。"""
    if not re.fullmatch(r"[0-9a-z_-]+", str(batch_id or "")):
        raise ValueError("非法批次 ID")
    path = os.path.join(_batch_dir(root), f"{batch_id}.json")
    if not os.path.isfile(path):
        raise FileNotFoundError("未找到创作批次")
    with open(path, "r", encoding="utf-8") as fh:
        batch = json.load(fh)
    target = None
    for tr in batch.get("tracks") or []:
        if isinstance(tr, dict) and int(tr.get("index") or 0) == int(index):
            target = tr
            break
    if target is None or target.get("status") != "exported":
        raise FileNotFoundError("该曲目未处于已导出状态")
    title = str(target.get("title") or "")
    vid = str(target.get("vid") or "")
    date = str(batch.get("created_at") or "")[:10]
    removed = _remove_creator_track_files(root, batch_id, target)
    target.update({
        "status": "deleted", "status_text": "已删除", "stage": "已删除",
        "mp3_file": "", "cover_file": "", "lyric_file": "", "lrc": "", "error": "",
    })
    _atomic_json(path, batch)
    # 同步作品库
    lib_deleted = []
    eroot = exports_root(paths)
    dates = (
        sorted((d for d in os.listdir(eroot) if DATE_RE.fullmatch(d)), reverse=True)
        if os.path.isdir(eroot) else []
    )
    hit = None
    lib_date = ""
    # 优先用 VID 跨日期精确定位；无 VID 时仅按标题 + 创作批次日期匹配，
    # 避免误删不同日期同名作品。
    if vid:
        for d in dates:
            found = find_library_song(paths, d, title, vid, match="vid")
            if found:
                hit, lib_date = found, d
                break
    if not hit and date:
        found = find_library_song(paths, date, title, "", match="title")
        if found:
            hit, lib_date = found, date
    if hit:
        seq, _ = hit
        try:
            res = delete_library_song(paths, lib_date, seq, title)
            lib_deleted.append(res["removed"])
        except (ValueError, FileNotFoundError):
            pass
    return {"ok": True, "removed": title, "batch_id": batch_id,
            "files_removed": removed, "library_deleted": lib_deleted}


def find_library_song(
    paths, date: str, title: str, vid: str = "", match: str = "vid_or_title"
) -> tuple[int, dict] | None:
    """在指定日期作品中定位曲目。

    match: ``vid`` 仅按 VID；``title`` 仅按标题；``vid_or_title`` 兼容旧行为。
    """
    if not DATE_RE.fullmatch(str(date or "")) or (match != "vid" and not title):
        return None
    if match == "vid" and not vid:
        return None
    meta_path = os.path.join(exports_root(paths), str(date), "meta.json")
    if not os.path.isfile(meta_path):
        return None
    try:
        with open(meta_path, "r", encoding="utf-8") as fh:
            meta = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return None
    for s in meta.get("歌曲") or []:
        if not isinstance(s, dict):
            continue
        if match == "vid":
            matched = str(s.get("VID") or "") == vid
        elif match == "title":
            matched = str(s.get("标题") or "") == title
        else:
            matched = (bool(vid) and str(s.get("VID") or "") == vid) or str(s.get("标题") or "") == title
        if matched:
            return int(s.get("序号") or 0), s
    return None
