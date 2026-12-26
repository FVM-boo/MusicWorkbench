# -*- coding: utf-8 -*-
"""歌词高频词统计与避重复工具（参数化 CLI）。

数据源（按项目根自动解析）：
  1) 实际演唱版：exports/<日期>/meta.json 每条「歌词」字段（平台实际唱出版，最权威）
  2) 定稿稿：data/daily_tracks.json 的【歌词（定稿…】块

输出到 reports/lyric_stats/：
  cumulative/blacklist.txt / .json   跨全部历史的高频黑名单 + 每日来源明细
  titles/history_titles.txt           全部历史歌名
  titles/title_roots.json             歌名词根分组（命名查重用）
  run_log.txt                         每次运行追加一条

用法：
  music-auto stats all
  music-auto stats blacklist [--threshold 20]
  music-auto stats names
  music-auto stats check "歌词文本"
  music-auto stats check --file a.txt
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import re
import time
from collections import Counter

from .config import (
    find_root,
    exports_dir,
    daily_tracks_path,
    history_path,
    lyric_stats_dir,
    DIR_CUMULATIVE,
    DIR_TITLES,
    FILE_BLACKLIST_JSON,
    FILE_BLACKLIST_TXT,
    FILE_TITLE_LIST_TXT,
    FILE_TITLE_ROOTS_JSON,
    FILE_RUN_LOG,
)

# ---------- 词表 ----------
CN_STOP = set(
    "的了是在我你他她它们这那有和就都也把被让给不没又还很将要个到说对能着过从向之于其而或以以为且但如则者所此已可若虽每各该等另再未曾尚仍仅只又更最很太"
)
EN_STOP = set(
    "the a an and or but if to of in on at is are was were be been being it its this "
    "that these those i you he she we they my your our their me him her us them not no "
    "so for with as from by do does did have has had will would can could should may "
    "might must into out up down over under again then than too very just dont im ive "
    "get got one two three"
)

# 意象单字（用户重点关注）
IMAGE_CHARS = list(
    "风雨海夜霓虹潮光星云月汽水霞冰沙浪街巷灯影心跳夏天车镜窗怀抱手泪雪枫萤稻麦橘姜醋糖盐茶粥炭炉檐瓦阶墙沙帆桥梦春"
)
# 意象词表（双字/三字固定搭配，直接命中更准）
IMAGE_WORDS = [
    "霓虹", "晚风", "夜风", "夜车", "天亮", "破晓", "退潮", "涨潮", "海风", "月光",
    "月亮", "星光", "星河", "汽水", "路灯", "街灯", "车窗", "天台", "背影", "影子",
    "心跳", "呼吸", "青春", "远方", "梦想", "眼泪", "便利店", "末班", "尾班", "渡轮",
    "贝壳", "灯塔", "纸船", "沙滩", "旧歌", "旧信", "旧照片", "易拉罐", "全场", "一起",
    "明天", "回头", "别问", "就现在", "别停下", "全场起立", "起立", "喊麦", "开麦",
]
# 英文套语词表
EN_PHRASES = [
    "same old", "all night", "let it", "going on", "one more",
    "come back", "hold on", "let go", "still here",
]


class StatsPaths:
    def __init__(self, root: str):
        self.base = lyric_stats_dir(root)
        self.cumulative = os.path.join(self.base, DIR_CUMULATIVE)
        self.titles = os.path.join(self.base, DIR_TITLES)
        self.log = os.path.join(self.base, FILE_RUN_LOG)
        self.blacklist_json = os.path.join(self.cumulative, FILE_BLACKLIST_JSON)
        self.blacklist_txt = os.path.join(self.cumulative, FILE_BLACKLIST_TXT)
        self.title_list = os.path.join(self.titles, FILE_TITLE_LIST_TXT)
        self.title_roots = os.path.join(self.titles, FILE_TITLE_ROOTS_JSON)

    def ensure(self) -> None:
        os.makedirs(self.cumulative, exist_ok=True)
        os.makedirs(self.titles, exist_ok=True)


# ---------- 歌词提取与清洗（统计口径，勿与归档清洗合并）----------
def clean_lyric(text: str | None) -> str:
    """剔除段落标签、说明段、分隔线，只留可唱正文。"""
    if not text:
        return ""
    text = re.sub(r"〔[^〕]*〕", "", text)
    text = re.sub(r"\[[^\]]{1,24}\]", "", text)
    text = re.sub(r"={3,}", "", text)
    text = re.sub(r"[【】]", "", text)
    return text


def draft_lyrics(path: str) -> list[tuple[str, str]]:
    """从 daily_tracks.json 抠定稿歌词块。"""
    try:
        with io.open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except Exception:  # noqa: BLE001
        return []
    out = []
    for track in data.get("每日曲目", []):
        prompt = track.get("提示词", "")
        match = re.search(r"【歌词（定稿[^】]*】(.*?)(?=【)", prompt, re.S)
        if match:
            out.append((track.get("类型", "?"), clean_lyric(match.group(1))))
    return out


def sung_lyrics(path: str) -> list[tuple[str, str]]:
    """从 exports/<日期>/meta.json 抠实际演唱版歌词。"""
    try:
        with io.open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except Exception:  # noqa: BLE001
        return []
    out = []
    for song in data.get("歌曲", []):
        lyric = clean_lyric(song.get("歌词", ""))
        if lyric.strip():
            out.append((song.get("标题", "?"), lyric))
    return out


# ---------- 统计 ----------
def chinese_grams(text: str, nlist=(2, 3)) -> list[str]:
    grams = []
    for segment in re.findall(r"[\u4e00-\u9fff]+", text):
        for n in nlist:
            for i in range(len(segment) - n + 1):
                gram = segment[i:i + n]
                if any(char in CN_STOP for char in gram):
                    continue
                grams.append(gram)
    return grams


def english_words(text: str) -> list[str]:
    return [
        word.lower()
        for word in re.findall(r"[A-Za-z]+", text)
        if word.lower() not in EN_STOP and len(word) > 1
    ]


def analyze(pairs: list[tuple[str, str]]) -> dict[str, Counter]:
    """pairs: [(标题, 歌词), ...] → 各维度 Counter。"""
    cn, chars, image_words, en, phrases = (
        Counter(), Counter(), Counter(), Counter(), Counter()
    )
    for _title, lyric in pairs:
        cn.update(chinese_grams(lyric))
        chars.update(char for char in lyric if char in IMAGE_CHARS)
        for word in IMAGE_WORDS:
            count = lyric.count(word)
            if count:
                image_words[word] += count
        en.update(english_words(lyric))
        lower = lyric.lower()
        for phrase in EN_PHRASES:
            count = lower.count(phrase)
            if count:
                phrases[phrase] += count
    return {
        "cn": cn,
        "ch": chars,
        "image_words": image_words,
        "en": en,
        "en_phrases": phrases,
    }


def render(title: str, result: dict[str, Counter], topn: int = 30, with_meta: str = "") -> str:
    lines = ["=" * 76, title]
    if with_meta:
        lines.append(with_meta)
    lines += [
        "=" * 76,
        "--- 意象单字（重点避让）---",
        "  " + "  ".join(f"{w}({n})" for w, n in result["ch"].most_common(topn)) or "  （无）",
        "--- 意象词表命中（固定搭配，最该避让）---",
        "  " + ("  ".join(f"{w}({n})" for w, n in result["image_words"].most_common(topn)) or "（无）"),
        "--- 中文高频实词（2-3字，已滤虚词）---",
        "  " + "  ".join(f"{w}({n})" for w, n in result["cn"].most_common(topn)) or "  （无）",
        "--- 英文高频词（已滤停用词）---",
        "  " + "  ".join(f"{w}({n})" for w, n in result["en"].most_common(topn)) or "  （无）",
        "--- 英文套语命中 ---",
        "  " + ("  ".join(f"{w}({n})" for w, n in result["en_phrases"].most_common()) or "（无）"),
    ]
    return "\n".join(lines) + "\n"


def write_text(path: str, content: str) -> None:
    with io.open(path, "w", encoding="utf-8") as handle:
        handle.write(content)


def append_log(paths: StatsPaths, message: str) -> None:
    with io.open(paths.log, "a", encoding="utf-8") as handle:
        handle.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {message}\n")


def iter_meta_files(exports_path: str) -> list[str]:
    return sorted(glob.glob(os.path.join(exports_path, "*", "meta.json")))


def daily_sources(exports_path: str):
    """返回 [(日期, 曲目数, 当日意象TOP)]，供累计报告「每日来源」节使用。"""
    rows = []
    for meta_path in iter_meta_files(exports_path):
        date = os.path.basename(os.path.dirname(meta_path))
        pairs = sung_lyrics(meta_path)
        if not pairs:
            continue
        result = analyze(pairs)
        top = result["image_words"].most_common(6)
        rows.append((date, len(pairs), "  ".join(f"{w}({n})" for w, n in top)))
    return rows


def collect_all_sung(exports_path: str) -> list[tuple[str, str]]:
    out = []
    for meta_path in iter_meta_files(exports_path):
        out += sung_lyrics(meta_path)
    return out


def cmd_blacklist(root: str, paths: StatsPaths, threshold: int = 20) -> str:
    """跨全部历史（实际演唱版 + 当前定稿）生成累计黑名单。"""
    exports_path = exports_dir(root)
    daily_path = daily_tracks_path(root)

    sung_pairs = collect_all_sung(exports_path)
    draft_pairs = draft_lyrics(daily_path)
    pairs = sung_pairs + draft_pairs
    result = analyze(pairs)

    blacklist = {
        "意象单字": [[w, n] for w, n in result["ch"].most_common() if n >= threshold],
        "意象词表": [[w, n] for w, n in result["image_words"].most_common() if n >= threshold],
        "中文实词": [[w, n] for w, n in result["cn"].most_common() if n >= threshold],
        "英文词": [[w, n] for w, n in result["en"].most_common() if n >= threshold],
        "英文套语": [[w, n] for w, n in result["en_phrases"].most_common() if n >= threshold],
    }

    source_rows = daily_sources(exports_path)
    data = {
        "统计时间": time.strftime("%Y-%m-%d %H:%M:%S"),
        "语料量": {"演唱版": len(sung_pairs), "定稿稿": len(draft_pairs)},
        "阈值": threshold,
        "黑名单": blacklist,
        "每日来源": [
            {"日期": date, "曲目数": count, "当日意象TOP": top}
            for date, count, top in source_rows
        ],
        "定稿稿来源": {"当前定稿": len(draft_pairs)},
        "全量": {key: counter.most_common(80) for key, counter in result.items()},
    }
    with io.open(paths.blacklist_json, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)

    lines = [
        "=" * 76,
        "累计歌词高频黑名单（写新歌词前先查，命中尽量避开）",
        "=" * 76,
        f"统计时间：{data['统计时间']} | 阈值 ≥{threshold} 次 | "
        f"演唱版 {len(sung_pairs)} 首 + 定稿 {len(draft_pairs)} 首",
    ]
    for key in ("意象单字", "意象词表", "中文实词", "英文词", "英文套语"):
        lines.append(f"\n--- {key}（≥{threshold}次，高危）---")
        lines.append("  " + ("  ".join(f"{w}({n})" for w, n in blacklist[key]) or "（无）"))

    lines += [
        "\n" + "=" * 76,
        "每日数据来源（演唱版歌词已全部并入上面的累计统计）",
        "=" * 76,
    ]
    for date, count, top in source_rows:
        lines.append(f"  {date}  {count}首 | 当日意象TOP: {top}")
    lines.append(f"  当前定稿稿 {len(draft_pairs)} 首")
    lines.append("\n--- 完整榜单见同目录 blacklist.json 的「全量」字段 ---")
    write_text(paths.blacklist_txt, "\n".join(lines) + "\n")

    top = "  ".join(f"{w}({n})" for w, n in result["ch"].most_common(12))
    message = (
        f"blacklist: 阈值{threshold}，意象单字高危 "
        f"{len(blacklist['意象单字'])} 个 | TOP: {top}"
    )
    print(message)
    append_log(paths, message)
    return message


def cmd_names(root: str, paths: StatsPaths) -> str:
    """合并 history.json 歌名 + 各 meta 标题，生成清单与词根分组。"""
    names: list[str] = []
    history_file = history_path(root)
    try:
        with io.open(history_file, encoding="utf-8") as handle:
            history = json.load(handle)
        names += history.get("历史歌名", [])
    except Exception:  # noqa: BLE001
        pass

    for meta_path in iter_meta_files(exports_dir(root)):
        try:
            with io.open(meta_path, encoding="utf-8") as handle:
                data = json.load(handle)
            names += [song.get("标题", "") for song in data.get("歌曲", [])]
        except Exception:  # noqa: BLE001
            pass

    names = [name.strip() for name in names if name and name.strip()]
    unique_names = sorted(set(names))

    write_text(
        paths.title_list,
        f"历史歌名合计 {len(unique_names)} 个（去重后）\n"
        f"生成时间：{time.strftime('%Y-%m-%d %H:%M:%S')}\n\n"
        + "\n".join(f"{i + 1}. {name}" for i, name in enumerate(unique_names))
        + "\n",
    )

    roots: Counter = Counter()
    for name in unique_names:
        for segment in re.findall(r"[\u4e00-\u9fff]+", name):
            for i in range(len(segment) - 1):
                gram = segment[i:i + 2]
                if not any(char in CN_STOP for char in gram):
                    roots[gram] += 1
        for word in re.findall(r"[A-Za-z]+", name.lower()):
            if word not in EN_STOP and len(word) > 2:
                roots[word] += 1

    shared = [[word, count] for word, count in roots.most_common() if count >= 2]
    with io.open(paths.title_roots, "w", encoding="utf-8") as handle:
        json.dump(
            {
                "歌名数": len(unique_names),
                "共享词根(≥2)": shared,
                "全部词根频次": roots.most_common(),
            },
            handle,
            ensure_ascii=False,
            indent=2,
        )

    message = f"names: 歌名 {len(unique_names)} 个，共享词根 {len(shared)} 个"
    print(message)
    append_log(paths, message)
    return message


def cmd_check(paths: StatsPaths, text: str | None = None, file: str | None = None) -> int:
    """检查一段歌词命中多少黑名单词。"""
    if file:
        with io.open(file, encoding="utf-8") as handle:
            text = handle.read()
    if not text:
        print('用法：check "歌词文本"  或  check --file 歌词.txt')
        return 2
    if not os.path.exists(paths.blacklist_json):
        print("黑名单不存在，请先运行：music-auto stats blacklist")
        return 1

    with io.open(paths.blacklist_json, encoding="utf-8") as handle:
        data = json.load(handle)
    body = clean_lyric(text)

    # 只检查人工 curated 的三个维度；中文实词是 n-gram 碎片，仅作累计参考。
    check_keys = ("意象单字", "意象词表", "英文套语")
    hits = []
    for key in check_keys:
        for word, base_count in data["黑名单"].get(key, []):
            if key == "英文套语":
                count = body.lower().count(word.lower())
            else:
                count = body.count(word)
            if count:
                hits.append((key, word, base_count, count))

    print(f"检查文本 {len(body)} 字，命中高危黑名单 {len(hits)} 处：")
    for key, word, base_count, count in sorted(hits, key=lambda item: -item[3]):
        print(f"  [{key}] {word}  本段{count}次 / 历史{base_count}次")
    if not hits:
        print("  （无命中，很干净）")

    en_hits = [
        (word, count)
        for word, count in data["黑名单"].get("英文词", [])
        if body.lower().count(word.lower()) > 0
    ]
    if en_hits:
        print(
            "  英文高频词命中（供参考）："
            + "  ".join(f"{w}(历史{n})" for w, n in en_hits[:15])
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="歌词高频词统计与避重复")
    parser.add_argument("--root", default=None)
    sub = parser.add_subparsers(dest="cmd")

    all_parser = sub.add_parser("all", help="跑全套（累计黑名单 + 歌名清单）")
    all_parser.add_argument("--threshold", type=int, default=20)

    blacklist_parser = sub.add_parser("blacklist", help="重建累计黑名单")
    blacklist_parser.add_argument("--threshold", type=int, default=20)

    sub.add_parser("names", help="重建歌名清单")

    check_parser = sub.add_parser("check", help="检查歌词命中黑名单")
    check_parser.add_argument("text", nargs="?", help="歌词文本")
    check_parser.add_argument("--file", help="从文件读取")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    root = find_root(args.root)
    paths = StatsPaths(root)
    command = args.cmd or "all"

    if command in ("all", "blacklist", "names"):
        paths.ensure()

    if command == "all":
        cmd_blacklist(root, paths, args.threshold)
        cmd_names(root, paths)
        append_log(paths, "all: 累计黑名单 + 歌名清单完成")
        print("完成。输出目录：", paths.base)
    elif command == "blacklist":
        cmd_blacklist(root, paths, args.threshold)
    elif command == "names":
        cmd_names(root, paths)
    elif command == "check":
        return cmd_check(paths, args.text, args.file)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
