# -*- coding: utf-8 -*-
"""上传自定义文件夹：路径规范化、可读性与素材预检（只读，不修改用户目录）。"""
from __future__ import annotations

import os

AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".flac"}
LYRIC_EXTS = {".txt", ".lrc"}
COVER_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
MAX_PATH_LEN = 500


def normalize_folder(raw: str) -> str:
    """校验并规范化用户选择的文件夹路径；非法时抛 ValueError。"""
    val = str(raw or "").strip().strip('"').strip("'")
    if not val:
        raise ValueError("请选择文件夹路径")
    if "\0" in val or any(ord(c) < 32 for c in val):
        raise ValueError("文件夹路径包含非法字符")
    if len(val) > MAX_PATH_LEN:
        raise ValueError("文件夹路径过长")
    if not os.path.isabs(val):
        raise ValueError("请提供完整的文件夹绝对路径")
    path = os.path.abspath(val)
    # 禁止磁盘根目录 / 系统根，防止误选整盘造成大规模扫描
    if os.path.dirname(path) == path:
        raise ValueError("不能选择磁盘根目录，请定位到具体的歌曲文件夹")
    if not os.path.isdir(path):
        raise ValueError("所选文件夹不存在或不可访问，请重新选择")
    try:
        os.listdir(path)
    except OSError:
        raise ValueError("无法读取所选文件夹，请检查访问权限") from None
    return path


def _scan_media(base: str) -> tuple[list[dict], int, int]:
    """只扫描一层目录，避免误扫整棵目录树。"""
    audio: list[dict] = []
    lyrics = covers = 0
    try:
        entries = os.listdir(base)
    except OSError:
        return audio, lyrics, covers
    for name in entries:
        full = os.path.join(base, name)
        if not os.path.isfile(full):
            continue
        ext = os.path.splitext(name)[1].lower()
        try:
            size = os.path.getsize(full)
        except OSError:
            size = 0
        if ext in AUDIO_EXTS:
            audio.append({"name": name, "subdir": os.path.basename(base), "size": size})
        elif ext in LYRIC_EXTS:
            lyrics += 1
        elif ext in COVER_EXTS:
            covers += 1
    return audio, lyrics, covers


def inspect_folder(raw: str) -> dict:
    """预检自定义文件夹，返回素材统计与提示；无音频时抛 ValueError。"""
    path = normalize_folder(raw)
    audio_files: list[dict] = []
    lyric_count = cover_count = 0
    for base in (path, os.path.join(path, "songs"), os.path.join(path, "音频")):
        aud, lyr, cov = _scan_media(base)
        audio_files.extend(aud)
        lyric_count += lyr
        cover_count += cov
    if not audio_files:
        raise ValueError(
            "该文件夹内没有可上传的音频文件（支持 mp3/wav/m4a/flac，"
            "可放在文件夹根目录或 songs/音频 子目录）"
        )
    # 按主文件名归一化配对，提示番茄上传所需的同名封面/歌词是否齐备
    import re
    def _stem(name: str) -> str:
        return re.sub(r"[\s_]+", " ", os.path.splitext(name)[0]).strip().casefold()

    audio_stems = {_stem(a["name"]) for a in audio_files}
    cover_stems: set[str] = set()
    lyric_stems: set[str] = set()
    roots = (path, os.path.join(path, "songs"), os.path.join(path, "音频"))
    dirs: list[str] = []
    for base in roots:
        dirs.append(base)
        for sub in ("covers", "封面", "lyrics", "歌词"):
            dirs.append(os.path.join(base, sub))
    for d in dirs:
        if not os.path.isdir(d):
            continue
        try:
            for name in os.listdir(d):
                ext = os.path.splitext(name)[1].lower()
                if ext in COVER_EXTS:
                    cover_stems.add(_stem(name))
                elif ext in LYRIC_EXTS:
                    lyric_stems.add(_stem(name))
        except OSError:
            pass
    missing_cover = len(audio_stems - cover_stems)
    missing_lyric = len(audio_stems - lyric_stems)

    warnings: list[str] = []
    if lyric_count == 0:
        warnings.append("未发现歌词文件；腾讯上传除纯音乐外通常需要同名歌词")
    if cover_count == 0:
        warnings.append("未发现封面文件")
    if missing_cover:
        warnings.append(f"番茄上传需每首配齐同名封面：{missing_cover} 首缺少封面")
    if missing_lyric:
        warnings.append(f"番茄上传需每首配齐同名歌词：{missing_lyric} 首缺少歌词 txt")
    return {
        "ok": True,
        "folder": path,
        "name": os.path.basename(path),
        "audio_count": len(audio_files),
        "lyric_count": lyric_count,
        "cover_count": cover_count,
        "missing_cover": missing_cover,
        "missing_lyric": missing_lyric,
        "warnings": warnings,
    }
