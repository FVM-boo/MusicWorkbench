# -*- coding: utf-8 -*-
"""单首追加归档（参数化、可回滚、原子写）。

从 --raw 目录读取 asset_<seq>.json / play_urls_<seq>.json（可选
lyric_final_<seq>.txt），下载 MP3/封面/歌词到：

  <root>/exports/<date>/{songs,covers,lyrics}

upsert meta、重建 summary、追加历史账本。仅在授权覆盖/改名重跑时，把旧
meta、汇总、历史账本与将被替换的成品复制到
``exports/<date>/_backups/<时间戳>_seq<seq>/`` 并保存 mapping；纯新增不产生快照。

默认 dry-run，只校验不下载不写盘；--apply 才执行。

安全参数：
  --root PATH          项目根（默认自动解析）；测试可指向临时副本
  --overwrite          允许覆盖已存在的同序号记录/成品（旧成品先备份）
  --allow-seq-gap      允许序号不是 max+1
  --allow-dup-name     允许与其它序号同名
  --confirm-new-date   目标日期目录不存在时，apply 必须显式带此参数

例：
  music-auto archive --date 2026-12-18 --seq 23 --track T03 \
    --raw "<业务根>\\data\\raw\\2026-12-18\\seq_23" --sid <SID>
  music-auto archive ... --apply
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import time

from .config import (
    find_root,
    daily_tracks_path,
    history_path,
    DayLayout,
    asset_file,
    play_file,
    final_lyric_file,
    COVER_MIN_SIDE,
    COVER_WARN_BYTES,
    MP3_MIN_BYTES,
    LYRIC_MIN_BODY_CHARS,
    LYRIC_PLATFORM_MIN_TOKENS,
    LYRIC_PLATFORM_RATIO,
)
from .common import (
    is_chinese,
    aux_stem,
    chinese_chars,
    en_tokens,
    format_duration,
    sanitize_title,
    first_sentence,
    http_get,
    is_mp3,
    image_info,
    load_json,
    atomic_write_bytes,
    atomic_write_text,
    atomic_write_json,
)


def clean_lyric(text: str | None) -> str:
    """归档歌词清洗：去时间戳/段落标签、定稿斜杠还原换行、去按钮噪声。"""
    text = text or ""
    text = re.sub(r"\[\d{1,2}:\d{2}(?:[.:]\d{1,3})?\]", "", text)
    text = re.sub(r"【[^】]*】", "\n", text)
    text = re.sub(r"〔[^〕]*〕", "\n", text)
    text = re.sub(r"\[[^\]]{0,24}\]", "\n", text)
    # 仅转换两侧带空白的 “ / ”，避免误伤 and/or 紧贴写法
    text = re.sub(r"\s+/\s+", "\n", text)
    noise = {
        "编辑", "发行全曲", "重新生成", "下载", "删除", "分享", "保存", "收藏",
        "歌词", "展开", "收起", "复制", "改编", "编辑器",
    }
    lines = []
    for line in text.splitlines():
        stripped = line.strip().strip("/").strip()
        if stripped and stripped not in noise:
            lines.append(stripped)
    return "\n".join(lines)


def platform_lyrics(info: dict) -> str:
    """优先 Lyrics 字符串；为空时兜底 LyricsDetail.Lrc（字符串或逐行列表）。"""
    lyric = info.get("Lyrics") or ""
    if str(lyric).strip():
        return str(lyric)
    detail = info.get("LyricsDetail")
    lrc = detail.get("Lrc") if isinstance(detail, dict) else ""
    if isinstance(lrc, list):
        rows = []
        for item in lrc:
            if isinstance(item, dict):
                rows.append(
                    str(item.get("text") or item.get("lyric") or item.get("content") or "")
                )
            else:
                rows.append(str(item))
        lrc = "\n".join(row for row in rows if row.strip())
    return str(lrc or "")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="单首下载、命名、归档与账本追加")
    parser.add_argument("--root", default=None)
    parser.add_argument("--date", required=True)
    parser.add_argument("--seq", type=int, required=True)
    parser.add_argument("--raw", required=True)
    parser.add_argument("--track", default="T01")
    parser.add_argument("--sid", default="")
    parser.add_argument("--name", default="")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--allow-seq-gap", action="store_true")
    parser.add_argument("--allow-dup-name", action="store_true")
    parser.add_argument("--confirm-new-date", action="store_true")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    root = find_root(args.root)
    layout = DayLayout(root, args.date)
    song_dir, cover_dir, lyric_dir = layout.songs, layout.covers, layout.lyrics

    # ---------------- 载入采集数据 ----------------
    blockers: list[str] = []
    warnings: list[str] = []

    asset_path = asset_file(args.raw, args.seq)
    play_path = play_file(args.raw, args.seq)
    if not os.path.isfile(asset_path):
        blockers.append(f"缺少 {asset_path}")
        asset: dict = {}
    else:
        asset = load_json(asset_path, {})
    if not os.path.isfile(play_path):
        blockers.append(f"缺少 {play_path}")
        play: dict = {}
    else:
        play = load_json(play_path, {})

    work_info = asset.get("user_work_info") or {}
    # 平台不同接口/时期可能返回 VID 或 Vid，二者等价，做一次兼容兜底。
    vid = work_info.get("VID") or work_info.get("Vid") or ""

    mp3_url = ""
    mp3_map = {}
    try:
        mp3_map = (
            ((play.get("data") or {}).get("VideoInfos") or {})
            .get("Mp3PlayUrls") or {}
        )
        mp3_url = mp3_map.get(vid, "")
        # 兜底：个别响应以其它 id 为键；仅当全表只有一个非空 URL 时采用，避免选错候选。
        if not mp3_url and isinstance(mp3_map, dict):
            only_urls = [
                value for value in mp3_map.values()
                if isinstance(value, str) and value.strip()
            ]
            if len(only_urls) == 1:
                mp3_url = only_urls[0]
    except Exception:  # noqa: BLE001 - 结构异常统一按缺 URL 阻断
        mp3_url = ""

    daily = load_json(daily_tracks_path(root), {})
    items = daily.get("每日曲目", [])
    track_item = next((x for x in items if x.get("id") == args.track), None)
    if track_item is None:
        warnings.append(f"daily JSON 未找到 {args.track}，类型/音色留空")
        track_item = {}

    history = load_json(history_path(root), {"记录": {}, "历史歌名": []})
    history_names = history.get("历史歌名", [])
    meta0 = load_json(layout.meta, {"歌曲": [], "数量": 0})
    old_songs = meta0.get("歌曲", [])
    by_seq = {song.get("序号"): song for song in old_songs}
    old_record = by_seq.get(args.seq)

    platform_title = work_info.get("Title") or ""
    name_source = "参数" if args.name else "平台"
    final_name, renamed = sanitize_title(args.name or platform_title)
    if not final_name or final_name == "未命名":
        blockers.append("歌名为空（平台 Title 与 --name 均无有效值）")

    platform_lyric = clean_lyric(platform_lyrics(work_info))

    final_lyric_path = final_lyric_file(args.raw, args.seq)
    final_raw = ""
    if os.path.isfile(final_lyric_path):
        with open(final_lyric_path, encoding="utf-8") as handle:
            final_text = handle.read()
        match = re.search(
            r"【[^】]*定稿[^】]*】([\s\S]*?)(?=【[^】]*】|$)", final_text
        )
        final_raw = clean_lyric(match.group(1) if match else final_text)

    n_platform = len(chinese_chars(platform_lyric)) + len(en_tokens(platform_lyric))
    n_final = len(chinese_chars(final_raw)) + len(en_tokens(final_raw))
    if n_platform >= max(
        LYRIC_PLATFORM_MIN_TOKENS, int(LYRIC_PLATFORM_RATIO * n_final)
    ):
        lyric_body, lyric_source = platform_lyric, f"平台({n_platform})"
    else:
        lyric_body = final_raw or platform_lyric
        lyric_source = f"定稿兜底(平台{n_platform}/定稿{n_final})"
    # 纯音乐：平台无歌词资产、定稿仅为“（纯音乐，无歌词）”标注属正常
    # （process_spec 第八节：纯音乐 txt 标注无歌词，无歌词文件属正常），
    # 不套用歌词正文最小长度门禁，并统一落规范标注文案。
    instrumental_flag = bool(track_item.get("纯音乐", False))
    instrumental_mark = "纯音乐" in lyric_body and "无歌词" in lyric_body
    if instrumental_flag and (
        instrumental_mark or len(lyric_body.strip()) < LYRIC_MIN_BODY_CHARS
    ):
        lyric_body = "（纯音乐，无歌词）"
        lyric_source = "纯音乐标注"
    elif len(lyric_body.strip()) < LYRIC_MIN_BODY_CHARS:
        blockers.append(f"歌词正文过短（{len(lyric_body.strip())} 字符）")

    # 封面只取 CoverInfo.Large 高清原图，不静默回退缩略图 Cover/Thumb。
    cover_url = (work_info.get("CoverInfo") or {}).get("Large") or ""
    summary = re.sub(r"\s+", " ", work_info.get("Summary") or "").strip()
    sid = args.sid or asset.get("session_id") or ""

    mp3_filename = f"{final_name}.mp3"
    aux_stem_name = aux_stem(final_name)
    lyric_filename = f"{aux_stem_name}.txt"
    # 封面扩展名下载后按魔数确定，先给默认值
    cover_filename = f"{aux_stem_name}.jpeg"

    record = {
        "序号": args.seq,
        "标题": final_name,
        "类型": track_item.get("类型", ""),
        "音色": track_item.get("音色", ""),
        "SID": sid,
        "VID": vid,
        "WorkID": str(work_info.get("WorkID") or ""),
        "时长ms": int(work_info.get("Duration") or 0),
        "时长": format_duration(work_info.get("Duration")),
        "MP3": mp3_url,
        "封面": cover_url,
        "Summary": summary,
        "歌词": lyric_body,
        "MP3文件": mp3_filename,
        "封面文件": cover_filename,
        "歌词文件": lyric_filename,
        "下载状态": "",
    }

    # ---------------- 校验 ----------------
    if work_info.get("Status") != 3:
        blockers.append(f"平台 Status={work_info.get('Status')}（归档要求为3）")
    if not vid:
        blockers.append("缺少 VID")
    if not mp3_url:
        blockers.append("缺少 MP3 播放地址")
    if not cover_url:
        blockers.append("缺少封面地址")
    if not sid:
        warnings.append("未提供/解析到 SID")

    seqs = sorted(by_seq.keys())
    max_seq = max(seqs) if seqs else 0
    rerun = old_record is not None
    if rerun and not args.overwrite:
        blockers.append(
            f"序号 {args.seq} 已存在（《{old_record.get('标题')}》）；"
            "确认重跑请加 --overwrite（旧成品与账本会先备份）"
        )
    if not rerun and args.seq != max_seq + 1 and not args.allow_seq_gap:
        blockers.append(
            f"序号 {args.seq} 不是 max+1（当前最大 {max_seq}，期望 {max_seq + 1}）；"
            f"跳号请加 --allow-seq-gap"
        )

    for song in old_songs:
        if (
            song.get("序号") != args.seq
            and song.get("标题") == final_name
            and not args.allow_dup_name
        ):
            blockers.append(
                f"歌名与序号 {song.get('序号')}《{final_name}》重复；"
                "确认请加 --allow-dup-name"
            )

    for directory, filename in (
        (song_dir, mp3_filename),
        (cover_dir, cover_filename),
        (lyric_dir, lyric_filename),
    ):
        if os.path.isfile(os.path.join(directory, filename)) and not args.overwrite:
            blockers.append(
                f"目标文件已存在且未允许覆盖："
                f"{os.path.relpath(os.path.join(directory, filename), root)}"
            )

    date_is_new = not os.path.isdir(layout.day)
    if date_is_new and args.apply and not args.confirm_new_date:
        blockers.append(
            f"日期目录不存在将新建：{layout.day}；确认请加 --confirm-new-date"
        )

    if final_name in history_names and not any(
        song.get("标题") == final_name for song in old_songs
    ):
        warnings.append(
            f"历史歌名（其它日期）已存在《{final_name}》，归档层仅提示；生成前查重应已覆盖"
        )

    # ---------------- 报告 ----------------
    print("=" * 72)
    print(f"{'APPLY' if args.apply else 'DRY-RUN'}  root={root}")
    print(
        f"系统日期 {time.strftime('%Y-%m-%d')}  业务归档日 {args.date}"
        f"{'（新建目录）' if date_is_new else ''}"
    )
    print(
        f"#{args.seq} [{args.track}] {platform_title!r} -> {final_name!r}"
        f"（{name_source}命名{'，已净化' if renamed else ''}）"
    )
    print(
        f"时长 {record['时长']}  VID …{vid[-6:] if vid else '无'}  "
        f"SID {'有' if sid else '无'}"
    )
    print(
        f"歌词 {len(lyric_body)}字符 [{lyric_source}]  "
        f"封面URL {'Y' if cover_url else 'N'}  MP3 URL {'Y' if mp3_url else 'N'}"
    )
    print("歌词预览:", lyric_body[:140].replace("\n", " / "))
    if old_record:
        print(f"重跑模式：旧标题《{old_record.get('标题')}》，旧文件将备份")
    print("阻断:", blockers or "无")
    print("提示:", warnings or "无")

    if not args.apply:
        print("[DRY-RUN] 未下载未写盘；无阻断后加 --apply 执行。")
        return 2 if blockers else 0
    if blockers:
        print("存在阻断，拒绝 apply。")
        return 2

    # ---------------- 先下载并校验到内存，失败不建备份 ----------------
    mp3_bytes = http_get(mp3_url)
    if not is_mp3(mp3_bytes):
        raise RuntimeError(f"MP3 文件头异常：{mp3_bytes[:3].hex()}")
    if len(mp3_bytes) < MP3_MIN_BYTES:
        raise RuntimeError(f"MP3 体积过小：{len(mp3_bytes)} 字节")

    image_bytes = http_get(cover_url)
    image_info_result = image_info(image_bytes)
    if not image_info_result:
        raise RuntimeError(f"封面格式无法识别：{image_bytes[:8].hex()}")
    cover_width, cover_height, cover_ext = image_info_result
    cover_filename = f"{aux_stem_name}.{cover_ext}"
    record["封面文件"] = cover_filename
    if cover_width and cover_height and (
        cover_width < COVER_MIN_SIDE or cover_height < COVER_MIN_SIDE
    ):
        warnings.append(
            f"封面分辨率 {cover_width}x{cover_height} 低于建议 {COVER_MIN_SIDE}"
            "（仅警告，已按 Large 原图保存）"
        )
    if len(image_bytes) < COVER_WARN_BYTES:
        warnings.append(f"封面体积偏小：{len(image_bytes) // 1024}KB")

    lyric_text = final_name + "\n\n\n" + lyric_body + "\n"

    # ---------------- 备份（仅授权覆盖/改名，或目标文件已存在时）----------------
    final_targets = [
        os.path.join(song_dir, mp3_filename),
        os.path.join(cover_dir, cover_filename),
        os.path.join(lyric_dir, lyric_filename),
    ]
    old_extension_files: list[tuple[str, str]] = []
    if rerun and old_record:
        for key, directory in (
            ("MP3文件", song_dir),
            ("封面文件", cover_dir),
            ("歌词文件", lyric_dir),
        ):
            old_filename = old_record.get(key)
            new_filename = record.get(key)
            if old_filename and old_filename != new_filename:
                old_extension_files.append((directory, old_filename))

    need_backup = (
        rerun
        or any(os.path.isfile(path) for path in final_targets)
        or any(os.path.isfile(os.path.join(d, f)) for d, f in old_extension_files)
    )

    backup_dir = None
    timestamp = None
    if need_backup:
        # 毫秒后缀：避免脚本化快速重跑同一序号时同秒备份目录互相覆盖。
        timestamp = time.strftime("%Y%m%d_%H%M%S") + (
            f"_{int(time.time() * 1000) % 1000:03d}"
        )
        backup_dir = layout.backup_dir(timestamp, args.seq)
        os.makedirs(os.path.join(backup_dir, "files"), exist_ok=True)

        for source in (layout.meta, layout.summary, history_path(root)):
            if os.path.isfile(source):
                shutil.copy2(
                    source,
                    os.path.join(backup_dir, os.path.basename(source)),
                )

        mapping = [
            {
                "seq": args.seq,
                "platform_title": platform_title,
                "final": final_name,
                "renamed_by_sanitize": renamed,
                "rerun": rerun,
                "mp3": mp3_filename,
                "cover": cover_filename,
                "lyric": lyric_filename,
                "old_title": old_record.get("标题") if old_record else None,
            }
        ]
        atomic_write_json(
            layout.mapping_file(backup_dir, args.seq, timestamp), mapping
        )

        def backup_existing(path: str) -> None:
            if os.path.isfile(path):
                shutil.copy2(
                    path,
                    os.path.join(backup_dir, "files", os.path.basename(path)),
                )

        for path in final_targets:
            backup_existing(path)
        # 封面扩展名可能变化（jpeg<->png）或改名，旧文件名也备份。
        for directory, old_filename in old_extension_files:
            backup_existing(os.path.join(directory, old_filename))

    # ---------------- 原子写成品 ----------------
    atomic_write_bytes(os.path.join(song_dir, mp3_filename), mp3_bytes)
    atomic_write_bytes(os.path.join(cover_dir, cover_filename), image_bytes)
    atomic_write_text(os.path.join(lyric_dir, lyric_filename), lyric_text)

    # MP3/封面/歌词均已成功落盘（任一失败会在前面抛异常，不会走到这里）
    record["下载状态"] = "OK"

    # 授权重跑且改名/换扩展名：新文件已落盘，移除活跃目录旧名文件。
    # 旧文件此前已复制进本次备份目录，可回滚；此处只删本序号旧路径。
    if rerun and old_record:
        for key, directory in (
            ("MP3文件", song_dir),
            ("封面文件", cover_dir),
            ("歌词文件", lyric_dir),
        ):
            old_filename = old_record.get(key)
            new_filename = record.get(key)
            if old_filename and old_filename != new_filename:
                stale_path = os.path.join(directory, old_filename)
                if os.path.isfile(stale_path):
                    os.remove(stale_path)

    # ---------------- meta upsert + 汇总重建 ----------------
    merged = {song.get("序号"): song for song in old_songs}
    merged[args.seq] = record
    songs = [merged[key] for key in sorted(merged)]
    atomic_write_json(layout.meta, {"歌曲": songs, "数量": len(songs)})

    summary_lines = [
        "抖音音乐批量生成导出汇总  " + args.date,
        "=" * 40,
        f"共 {len(songs)} 首",
        "",
    ]
    for song in songs:
        summary_lines += [
            f"{song.get('序号')}. 《{song.get('标题')}》  "
            f"[{song.get('类型', '')}]  {song.get('时长', '')}",
            f"   VID: {song.get('VID', '')}",
            f"   MP3: {song.get('MP3文件', '')}",
            f"   封面: {song.get('封面文件', '')}",
            f"   歌词: {song.get('歌词文件', '')}",
            f"   创作说明: {song.get('Summary', '')}",
            "",
        ]
    atomic_write_text(
        layout.summary, "\n".join(summary_lines).rstrip() + "\n"
    )

    # ---------------- 历史账本（含改名键迁移） ----------------
    history.setdefault("记录", {}).setdefault(args.date, {})
    day_map = history["记录"][args.date]
    old_title = (
        old_record.get("标题") if (rerun and old_record) else None
    )
    summary_first = first_sentence(summary)

    if rerun and old_title and old_title != final_name:
        # 授权重跑且改名：迁移旧键主题到新名；目标键已存在时不覆盖其现有值。
        old_value = day_map.pop(old_title, None)
        if final_name not in day_map:
            day_map[final_name] = old_value or summary_first
    elif rerun and old_title == final_name:
        # 同名授权重跑：Summary 可能更新，刷新当日主题首句。
        day_map[final_name] = summary_first or day_map.get(final_name, "")
    else:
        # 新增：不覆盖可能已存在的同名键（跨序号重名正常已被前面 blocker 拦截）。
        day_map.setdefault(final_name, summary_first)

    # 历史歌名保序去重；改名时旧名保留为曾用名，避免日后撞回旧平台名。
    names = list(history_names)
    candidate_names = (
        [old_title] if old_title and old_title != final_name else []
    ) + [final_name]
    for name in candidate_names:
        if name and name not in names:
            names.append(name)
    history["历史歌名"] = names
    atomic_write_json(history_path(root), history)

    print(
        f"OK 《{final_name}》 MP3 {len(mp3_bytes) / 1e6:.2f}MB "
        f"封面 {cover_width}x{cover_height} {cover_ext} "
        f"{len(image_bytes) / 1e3:.0f}KB"
    )
    print(
        f"meta {len(songs)} 条；汇总 {len(songs)} 块；"
        f"账本当日 {len(day_map)} 键；历史歌名 {len(names)}"
    )
    print(f"备份目录 {backup_dir}" if backup_dir else "纯新增，未创建备份快照")
    for warning in warnings:
        print("WARN:", warning)
    print(
        "[RESULT] "
        + json.dumps(
            {
                "ok": True,
                "seq": args.seq,
                "title": final_name,
                "mp3": mp3_filename,
                "cover": cover_filename,
                "lyric": lyric_filename,
                "duration": record["时长"],
                "meta_count": len(songs),
                "history_count": len(names),
                "backup": backup_dir,
                "warnings": warnings,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
