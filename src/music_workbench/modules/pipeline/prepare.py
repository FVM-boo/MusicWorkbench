# -*- coding: utf-8 -*-
"""单首生成前预处理：从 daily_tracks.json 取曲目提示词，拼接顶层“音色增强”，
写出实际发送稿 <seq>.txt，并提取定稿歌词块 lyric_final_<seq>.txt。

不修改原始 JSON。默认目录：
  data/raw/<date>/seq_<seq>/

用法：
  music-auto prepare --date 2026-12-18 --seq 23 --track T03
  python -m music_automation.prepare --date ... --seq ... --track ...
"""
from __future__ import annotations

import argparse
import json
import os
import re

from .config import (
    find_root,
    daily_tracks_path,
    track_raw_dir,
    send_file,
    final_lyric_file,
)
from .daily_check import is_placeholder_text


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="生成前取词与定稿提取")
    parser.add_argument("--root", default=None, help="项目根（默认自动解析）")
    parser.add_argument("--date", required=True)
    parser.add_argument("--seq", type=int, required=True)
    parser.add_argument("--track", required=True)
    parser.add_argument("--raw", default="", help="覆盖默认原始采集目录")
    parser.add_argument(
        "--allow-placeholder",
        action="store_true",
        help="定稿仍是待填占位时仍写出文件（默认拦截，避免把模板稿发送到平台）",
    )
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    root = find_root(args.root)

    raw_dir = args.raw or track_raw_dir(root, args.date, args.seq)
    os.makedirs(raw_dir, exist_ok=True)

    daily_path = daily_tracks_path(root)
    if not os.path.isfile(daily_path):
        raise SystemExit(f"缺少每日曲目文件：{daily_path}")
    with open(daily_path, encoding="utf-8") as handle:
        daily = json.load(handle)

    item = next(
        (x for x in daily.get("每日曲目", []) if x.get("id") == args.track),
        None,
    )
    if item is None:
        raise SystemExit(f"未找到曲目 {args.track}")

    prompt = item.get("提示词", "")
    extra = daily.get("音色增强", "") or ""
    send_text = prompt
    if extra and extra.strip() and extra.strip() not in send_text:
        send_text = send_text.rstrip() + "\n" + extra.strip()

    match = re.search(
        r"【[^】]*定稿[^】]*】([\s\S]*?)(?=【[^】]*】|$)", prompt
    )
    final_block = match.group(1).strip() if match else ""

    if (
        not item.get("纯音乐", False)
        and final_block
        and is_placeholder_text(final_block)
        and not args.allow_placeholder
    ):
        raise SystemExit(
            f"#{args.seq} {args.track} 定稿仍是待填占位，已阻止生成发送稿；"
            "请先在 daily_tracks.json 提供歌词，或显式加 --allow-placeholder。"
        )

    send_path = send_file(raw_dir, args.seq)
    with open(send_path, "w", encoding="utf-8") as handle:
        handle.write(send_text)

    final_path = final_lyric_file(raw_dir, args.seq)
    with open(final_path, "w", encoding="utf-8") as handle:
        handle.write(final_block)

    cn_count = len(re.findall(r"[\u4e00-\u9fff]", final_block))
    en_count = len(re.findall(r"[a-z0-9']+", final_block.lower()))
    print("=" * 64)
    print(f"#{args.seq} {args.track}  类型={item.get('类型', '')}")
    print(f"音色={item.get('音色', '')}  纯音乐={item.get('纯音乐', False)}")
    print(f"发送稿 {len(send_text)} 字符 -> {send_path}")
    print(f"定稿块 {len(final_block)} 字符（中文{cn_count}/英词{en_count}）-> {final_path}")
    print("发送稿开头:", send_text[:120].replace("\n", " / "))
    print("定稿开头:", final_block[:160].replace("\n", " / "))
    if not final_block:
        print("WARN: 未提取到【...定稿...】块，归档将依赖平台返回歌词")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
