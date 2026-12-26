# -*- coding: utf-8 -*-
"""指定日期全量终检（参数化，可对临时副本 --root 运行）。

检查：三目录文件数、meta 必填字段、文件头/大小、歌词首行空行且正文与 meta 一致、
汇总块、账本键、历史歌名去重、标题唯一、与最近备份中旧记录的业务字段一致。
封面分辨率不足、历史“下载状态”为空只 WARN。

用法：
  music-auto verify --date 2026-12-18 --expected 22 [--history-total 413]
  music-auto verify --root <临时副本> --date 2026-12-18 --expected 24
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re

from .config import (
    find_root,
    history_path,
    DayLayout,
    DIR_SONGS,
    DIR_COVERS,
    DIR_LYRICS,
    COVER_MIN_SIDE,
    COVER_VERIFY_MIN_BYTES,
    MP3_VERIFY_MIN_BYTES,
    LYRIC_VERIFY_MIN_CHARS,
    DURATION_WARN_MS,
    DURATION_FAIL_MS,
)
from .common import is_chinese, image_info

IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png")  # 工艺只认 JPG/JPEG/PNG，webp 不合格

# 与最近备份比对时排除会因重新签名变化的 MP3/封面 URL；含下载状态。
COMPARE_FIELDS = [
    "标题", "类型", "音色", "SID", "VID", "WorkID", "时长ms", "时长",
    "Summary", "歌词", "MP3文件", "封面文件", "歌词文件", "下载状态",
]

REQUIRED_FIELDS = [
    "标题", "类型", "音色", "SID", "VID", "WorkID", "时长ms", "时长",
    "MP3", "封面", "Summary", "歌词", "MP3文件", "封面文件", "歌词文件",
]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="单日归档全量终检")
    parser.add_argument("--root", default=None)
    parser.add_argument("--date", required=True)
    parser.add_argument("--expected", type=int, required=True)
    parser.add_argument("--history-total", type=int, default=0)
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    root = find_root(args.root)
    layout = DayLayout(root, args.date)

    failures: list[str] = []
    warnings: list[str] = []
    passed = 0

    def check(condition: bool, message: str) -> None:
        nonlocal passed
        if condition:
            passed += 1
        else:
            failures.append(message)

    def warn(message: str) -> None:
        warnings.append(message)

    # ---- 致命缺失：无法继续遍历，直接失败退出（不抛原始异常栈）----
    if not os.path.isdir(layout.day):
        print(f"FAIL: 日期目录不存在：{layout.day}")
        return 1
    if not os.path.isfile(layout.meta):
        print(f"FAIL: meta.json 不存在：{layout.meta}")
        return 1
    hist_file = history_path(root)
    if not os.path.isfile(hist_file):
        print(f"FAIL: 历史账本不存在：{hist_file}")
        return 1

    with open(layout.meta, encoding="utf-8") as handle:
        meta = json.load(handle)
    songs = meta.get("歌曲", [])
    with open(hist_file, encoding="utf-8") as handle:
        history = json.load(handle)
    history_names = history.get("历史歌名", [])
    day_map = (history.get("记录", {}) or {}).get(args.date, {})
    summary_text = ""
    if os.path.isfile(layout.summary):
        with open(layout.summary, encoding="utf-8") as handle:
            summary_text = handle.read()
    else:
        failures.append(f"汇总文件不存在：{layout.summary}")

    song_dir, cover_dir, lyric_dir = layout.songs, layout.covers, layout.lyrics

    check(
        meta.get("数量") == args.expected and len(songs) == args.expected,
        f"meta数量 {meta.get('数量')}/{len(songs)} != {args.expected}",
    )
    seqs = [song.get("序号") for song in songs]
    check(
        seqs == list(range(1, args.expected + 1)),
        f"序号非1..N连续: {seqs[:3]}...{seqs[-3:]}",
    )

    for directory, ext, label in (
        (song_dir, ".mp3", "歌曲"),
        (lyric_dir, ".txt", "歌词"),
    ):
        if not os.path.isdir(directory):
            failures.append(f"{label}目录不存在：{directory}")
            continue
        files = [
            name
            for name in os.listdir(directory)
            if os.path.isfile(os.path.join(directory, name))
            and name.lower().endswith(ext)
        ]
        check(len(files) == args.expected, f"{label}目录 {len(files)} 个{ext} != {args.expected}")

    if os.path.isdir(cover_dir):
        all_files = [
            name
            for name in os.listdir(cover_dir)
            if os.path.isfile(os.path.join(cover_dir, name))
        ]
        images = [name for name in all_files if name.lower().endswith(IMAGE_EXTENSIONS)]
        other = [name for name in all_files if not name.lower().endswith(IMAGE_EXTENSIONS)]
        check(len(images) == args.expected, f"封面目录图片 {len(images)} != {args.expected}")
        if other:
            warn("封面目录存在非图片文件: " + ",".join(other[:5]))
    else:
        failures.append(f"封面目录不存在：{cover_dir}")

    titles: list[str] = []
    vids: list[str] = []
    referenced = {DIR_SONGS: set(), DIR_COVERS: set(), DIR_LYRICS: set()}

    for song in songs:
        seq = song.get("序号")
        title = song.get("标题", "")
        titles.append(title)
        if str(song.get("VID", "")).strip():
            vids.append(str(song["VID"]).strip())

        for key, bucket in (
            ("MP3文件", DIR_SONGS),
            ("封面文件", DIR_COVERS),
            ("歌词文件", DIR_LYRICS),
        ):
            filename = str(song.get(key, "")).strip()
            if filename:
                referenced[bucket].add(filename)

        for key in REQUIRED_FIELDS:
            check(bool(str(song.get(key, "")).strip()), f"#{seq}《{title}》字段空: {key}")

        if is_chinese(title):
            check(
                song.get("MP3文件") == f"{title}.mp3"
                and song.get("歌词文件") == f"{title}.txt",
                f"#{seq} 中文命名不一致",
            )
            check(
                song.get("封面文件") in (f"{title}.jpeg", f"{title}.png"),
                f"#{seq} 中文封面命名不一致: {song.get('封面文件')}",
            )
            check(
                not re.search(r"[，。！？、,.!?_]", title),
                f"#{seq} 中文标题含标点/下划线: {title}",
            )
        else:
            stem = title.replace(" ", "_")
            check(song.get("MP3文件") == f"{title}.mp3", f"#{seq} 英文MP3应保留空格")
            check(
                song.get("封面文件") in (f"{stem}.jpeg", f"{stem}.png"),
                f"#{seq} 英文封面应下划线",
            )
            check(song.get("歌词文件") == f"{stem}.txt", f"#{seq} 英文歌词应下划线")

        mp3_path = os.path.join(song_dir, song.get("MP3文件", ""))
        if os.path.isfile(mp3_path):
            check(
                os.path.getsize(mp3_path) > MP3_VERIFY_MIN_BYTES,
                f"#{seq} MP3过小 {os.path.getsize(mp3_path)}",
            )
            with open(mp3_path, "rb") as handle:
                header = handle.read(3)
            check(
                header[:3] == b"ID3"
                or (header[0] == 0xFF and (header[1] & 0xE0) == 0xE0),
                f"#{seq} MP3头异常 {header.hex()}",
            )
        else:
            failures.append(f"#{seq} 缺MP3 {song.get('MP3文件')}")

        cover_path = os.path.join(cover_dir, song.get("封面文件", ""))
        if os.path.isfile(cover_path):
            cover_size = os.path.getsize(cover_path)
            check(cover_size > COVER_VERIFY_MIN_BYTES, f"#{seq} 封面过小 {cover_size}")
            with open(cover_path, "rb") as handle:
                raw_image = handle.read()
            check(
                raw_image[:2] == b"\xff\xd8"
                or raw_image[:8] == b"\x89PNG\r\n\x1a\n",
                f"#{seq} 封面格式异常",
            )
            info = image_info(raw_image)
            if info:
                width, height, _ext = info
                if width and height and (
                    width < COVER_MIN_SIDE or height < COVER_MIN_SIDE
                ):
                    warn(
                        f"#{seq}《{title}》封面分辨率 {width}x{height} "
                        f"低于{COVER_MIN_SIDE}"
                    )
        else:
            failures.append(f"#{seq} 缺封面 {song.get('封面文件')}")

        lyric_path = os.path.join(lyric_dir, song.get("歌词文件", ""))
        if os.path.isfile(lyric_path):
            with open(lyric_path, encoding="utf-8") as handle:
                raw_lyric = handle.read()
            lines = raw_lyric.split("\n")
            check(lines[0] == title, f"#{seq} 歌词首行 {lines[0]!r} != {title!r}")
            check(
                len(lines) >= 3 and lines[1] == "" and lines[2] == "",
                f"#{seq} 标题后未空两行",
            )
            check("====" not in raw_lyric, f"#{seq} 含 ====")
            body_file = "\n".join(lines[3:]).strip()
            # 纯音乐按 process_spec 仅落“（纯音乐，无歌词）”标注，豁免正文长度。
            instrumental_body = "纯音乐" in body_file and "无歌词" in body_file
            if not instrumental_body:
                check(len(body_file) >= LYRIC_VERIFY_MIN_CHARS, f"#{seq} 歌词正文过短")
            check(
                body_file == str(song.get("歌词", "")).strip(),
                f"#{seq} 歌词TXT正文与meta不一致",
            )
        else:
            failures.append(f"#{seq} 缺歌词 {song.get('歌词文件')}")

        try:
            duration_ms = int(song.get("时长ms", 0))
            check(duration_ms > DURATION_FAIL_MS, f"#{seq} 时长极短 {duration_ms}")
            if duration_ms < DURATION_WARN_MS:
                warn(
                    f"#{seq}《{title}》时长偏短 {song.get('时长')}"
                    f"（关注线{DURATION_WARN_MS // 1000}秒，不判失败）"
                )
        except (TypeError, ValueError):
            failures.append(f"#{seq} 时长非法")

    # 反向核对：成品目录内文件必须都被 meta 引用；非成品残留仅 WARN。
    for directory, bucket, extensions in (
        (song_dir, DIR_SONGS, (".mp3",)),
        (cover_dir, DIR_COVERS, IMAGE_EXTENSIONS),
        (lyric_dir, DIR_LYRICS, (".txt",)),
    ):
        if not os.path.isdir(directory):
            continue
        actual = {
            name
            for name in os.listdir(directory)
            if os.path.isfile(os.path.join(directory, name))
        }
        products = {name for name in actual if name.lower().endswith(extensions)}
        extra = sorted(products - referenced[bucket])
        check(not extra, f"{bucket}目录存在未入 meta 的成品文件: {extra[:5]}")
        junk = sorted(
            name for name in actual if name not in products and not name.startswith(".")
        )
        if junk:
            warn(f"{bucket}目录存在非成品/临时文件: {junk[:5]}")

    check(
        len(vids) == len(set(vids)),
        f"VID 存在重复（{len(vids)} 个非空 / {len(set(vids))} 个唯一）",
    )

    blocks = re.findall(r"(?m)^\d+\. 《(.+?)》", summary_text)
    check(len(blocks) == args.expected, f"汇总块 {len(blocks)} != {args.expected}")
    check(f"共 {args.expected} 首" in summary_text, "汇总未写正确总数")
    for song in songs:
        title = song["标题"]
        check(f"《{title}》" in summary_text, f"汇总缺标题 {title}")
        check(
            song["MP3文件"] in summary_text and song["歌词文件"] in summary_text,
            f"汇总缺文件名 {title}",
        )

    check(len(day_map) == args.expected, f"账本当日键 {len(day_map)} != {args.expected}")
    check(set(day_map.keys()) == set(titles), "账本键与标题不一致")
    check(len(history_names) == len(set(history_names)), "历史歌名有重复")
    if args.history_total:
        check(
            len(history_names) == args.history_total,
            f"历史歌名 {len(history_names)} != {args.history_total}",
        )
    for title in titles:
        check(title in history_names, f"历史歌名缺 {title}")
    check(len(set(titles)) == len(titles), "本批标题内部重复")

    empty_download = [
        song.get("序号")
        for song in songs
        if not str(song.get("下载状态", "")).strip()
    ]
    if empty_download:
        warn(
            f"{len(empty_download)} 首“下载状态”为空（历史记录不阻断；新归档自动写 OK）："
            + ",".join(str(x) for x in empty_download[:25])
        )

    # 与最近一次备份中的旧记录比对。仅覆盖/改名重跑才产生备份；被 mapping 标记
    # 触及的序号是授权变更前快照，跳过其旧字段一致性，其余序号不得被改动。
    if os.path.isdir(layout.backups):
        backup_dirs = sorted(
            path for path in glob.glob(os.path.join(layout.backups, "*"))
            if os.path.isdir(path)
        )
    else:
        backup_dirs = []

    if backup_dirs:
        latest_backup = backup_dirs[-1]
        touched: set = set()
        for mapping_path in glob.glob(os.path.join(latest_backup, "mapping_*.json")):
            try:
                with open(mapping_path, encoding="utf-8") as handle:
                    mapping_data = json.load(handle)
                for item in (
                    mapping_data if isinstance(mapping_data, list) else [mapping_data]
                ):
                    if isinstance(item, dict) and item.get("seq") is not None:
                        touched.add(item["seq"])
            except Exception:  # noqa: BLE001 - mapping 损坏不应影响其它校验
                pass

        backup_meta = os.path.join(latest_backup, "meta.json")
        if os.path.isfile(backup_meta):
            with open(backup_meta, encoding="utf-8") as handle:
                old_songs = {
                    item["序号"]: item
                    for item in json.load(handle).get("歌曲", [])
                }
            skipped = []
            for song in songs:
                seq = song["序号"]
                if seq not in old_songs or seq in touched:
                    if seq in touched:
                        skipped.append(seq)
                    continue
                for field in COMPARE_FIELDS:
                    check(
                        song.get(field) == old_songs[seq].get(field),
                        f"旧记录#{seq}字段{field}被改动",
                    )
            if skipped:
                warn(
                    "最新备份为授权变更序号 "
                    + ",".join(map(str, skipped))
                    + " 的变更前快照，跳过其旧字段一致性比对"
                )
    else:
        warn("无备份目录（纯新增不产生快照，覆盖/改名重跑时才备份），跳过旧记录一致性比对")

    print(f"PASS {passed}  WARN {len(warnings)}  FAIL {len(failures)}")
    for message in warnings:
        print("WARN:", message)
    for message in failures:
        print("FAIL:", message)
    print("结果:", "全部通过" if not failures else "存在失败")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
