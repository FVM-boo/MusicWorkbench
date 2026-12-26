# -*- coding: utf-8 -*-
"""歌词历史 ngram 查重（句内匹配，避免跨句拼接误报）。

中文连续 12 字 / 英文连续 5 词，与 exports/*/meta.json 全部演唱歌词比对。

用法：
  music-auto ngram --file 歌词.txt
  music-auto ngram --track T01            # daily_tracks.json 指定曲目，可逗号多个
  music-auto ngram --all
  可选 --strict：有命中或提取为空时以退出码 1 结束（供批量门禁）；默认仅报告 exit 0。

仅报告，不改写；用户明确“逐字定稿”时命中只作提示。
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys

from .config import find_root, exports_dir, daily_tracks_path
from .common import chinese_chars as cn, en_tokens as en


def clean_tags(text: str) -> str:
    text = re.sub(r"〔[^〕]*〕", " ", text or "")
    text = re.sub(r"\[[^\]]{0,24}\]", " ", text)
    text = re.sub(r"【[^】]*】", " ", text)
    return text


def sentences(text: str) -> list[str]:
    """按换行/分句标点/定稿斜杠切成句，避免跨句边界拼成 ngram。"""
    text = clean_tags(text)
    parts = re.split(r"[\n/。！？!?；;，,、~～]+", text)
    return [part.strip() for part in parts if part and part.strip()]


def final_block(prompt: str) -> str:
    match = re.search(
        r"【[^】]*定稿[^】]*】([\s\S]*?)(?=【[^】]*】|$)", prompt or ""
    )
    return match.group(1) if match else ""


def chinese_ngrams(text: str, n: int = 12) -> set[str]:
    out: set[str] = set()
    for segment in sentences(text):
        chars = cn(segment)
        if len(chars) >= n:
            out.update(chars[i:i + n] for i in range(len(chars) - n + 1))
    return out


def english_ngrams(text: str, n: int = 5) -> set[tuple[str, ...]]:
    out: set[tuple[str, ...]] = set()
    for segment in sentences(text):
        words = en(segment)
        if len(words) >= n:
            out.update(tuple(words[i:i + n]) for i in range(len(words) - n + 1))
    return out


def load_history(exports_path: str):
    history = []
    pattern = os.path.join(exports_path, "20*", "meta.json")
    for meta_path in glob.glob(pattern):
        date = os.path.basename(os.path.dirname(meta_path))
        try:
            with open(meta_path, encoding="utf-8") as handle:
                data = json.load(handle)
        except Exception as exc:  # noqa: BLE001
            print("读取失败", meta_path, exc)
            continue
        for item in data.get("歌曲") or []:
            lyric = item.get("歌词", "")
            history.append(
                (
                    date,
                    item.get("标题", ""),
                    chinese_ngrams(lyric),
                    english_ngrams(lyric),
                )
            )
    return history


def check_one(label: str, lyric: str, history) -> tuple[int, bool]:
    cn_grams = chinese_ngrams(lyric)
    en_grams = english_ngrams(lyric)
    n_cn = len(cn(lyric))
    n_en = len(en(lyric))
    empty = (n_cn + n_en) == 0
    aggregated: dict[tuple[str, str], tuple[list[str], list[str]]] = {}

    for date, title, hist_cn, hist_en in history:
        cn_hits = cn_grams & hist_cn
        en_hits = en_grams & hist_en
        if cn_hits or en_hits:
            aggregated[(date, title)] = (
                sorted(cn_hits),
                sorted(" ".join(gram) for gram in en_hits),
            )

    print(f"\n[{label}] 中文字{n_cn} 英词{n_en}")
    if empty:
        print("   WARN 未提取到任何歌词 token：请检查定稿标记/JSON结构，不能视为无重复！")
    if not aggregated:
        print("   OK 无中文12字/英文5词重合" + ("（但提取为空）" if empty else ""))
        return 0, empty

    hits = 0
    for (date, title), (cn_list, en_list) in sorted(aggregated.items()):
        hits += len(cn_list) + len(en_list)
        print(f"   HIT {date}《{title}》 中文{len(cn_list)} 英文{len(en_list)}")
        for sample in cn_list[:4]:
            print("      CN:", sample)
        for sample in en_list[:6]:
            print("      EN:", sample)
    return hits, empty


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="歌词历史 ngram 查重")
    parser.add_argument("--root", default=None)
    parser.add_argument("--file", help="直接检查歌词文本文件")
    parser.add_argument("--track", help="daily JSON 曲目 id，逗号分隔，如 T01,T02")
    parser.add_argument("--all", action="store_true", help="daily JSON 全部曲目")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="有命中或提取为空时退出码 1（默认仅报告，exit 0）",
    )
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    root = find_root(args.root)

    if not (args.file or args.track or args.all):
        print("请显式指定 --file / --track T01 / --all（不再隐式默认 T01）")
        return 2

    history = load_history(exports_dir(root))
    print(f"历史歌词: {len(history)} 条")
    total_hits = 0
    empty_count = 0

    if args.file:
        with open(args.file, encoding="utf-8") as handle:
            lyric = handle.read()
        hits, is_empty = check_one(os.path.basename(args.file), lyric, history)
        total_hits += hits
        empty_count += int(is_empty)
    else:
        daily_path = daily_tracks_path(root)
        with open(daily_path, encoding="utf-8") as handle:
            daily = json.load(handle)
        items = daily["每日曲目"]
        if args.track:
            wanted = {x.strip() for x in args.track.split(",") if x.strip()}
            items = [it for it in items if it.get("id") in wanted]
        for item in items:
            lyric = final_block(item.get("提示词", ""))
            label = f"{item.get('id')} {item.get('类型', '').split('·')[-1]}"
            hits, is_empty = check_one(label, lyric, history)
            total_hits += hits
            empty_count += int(is_empty)

    print("\n总命中片段数:", total_hits, " 空提取:", empty_count)
    if args.strict and (total_hits > 0 or empty_count > 0):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
