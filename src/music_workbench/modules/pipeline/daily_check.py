# -*- coding: utf-8 -*-
"""daily_tracks.json 每日曲目模板校验（只读，不修改原文件）。

定位
----
每日曲目从 10 首扩到 50 首后，人工核对 id、定稿块、歌名冲突与占位内容容易漏。
本模块只做“结构完整性 + 可发布性”检查：

- 顶层「每日数量」与「每日曲目」长度、id 唯一/格式/连续性、必填字段；
- 歌名（提示词中第一个《》）模板内重复、与 history.json「历史歌名」冲突；
- 歌词定稿块是否缺失、是否仍是待填占位、正文是否过短；
- 定稿是否混入日语假名/韩文等明确不允许的文字；
- 语种与「类型」声明的弱一致提示（英文曲含大量汉字、粤语曲无口语字等）。

歌词文学质量、黑名单意象与 ngram 查重仍分别走
``stats check`` / ``ngram``，本模块不重复实现那三套清洗口径。

默认只有结构性错误（ERROR）返回非零；``--strict`` 把“歌词尚未填好/过短/
非法文字/历史歌名冲突”等发布前问题也作为失败，供批量生成前门禁使用。
"""
from __future__ import annotations

import argparse
import json
import os
import re

from .common import load_json
from .config import daily_tracks_path, find_root, history_path

ID_RE = re.compile(r"^T(\d+)$")
TITLE_RE = re.compile(r"《([^《》\r\n]+)》")
FINAL_RE = re.compile(r"【[^】]*定稿[^】]*】([\s\S]*?)(?=【[^】]*】|$)")

# 用户尚未提供歌词/歌名时的占位标记（大小写不敏感）。
PLACEHOLDER_RE = re.compile(
    r"待提供|待填写|待命名|待补充|请替换|替换下方|替换为本|占位|暂定|"
    r"TODO|TBD|FILL\s*ME|PLACEHOLDER|YOUR[_ -]?LYRIC",
    re.IGNORECASE,
)

# 明确排除的文字系统：日语假名、韩文音节/字母、西里尔字母。
FORBIDDEN_SCRIPT_RE = re.compile(
    r"[\u3040-\u30ff\uac00-\ud7af\u1100-\u11ff\u0400-\u04ff]"
)

YUE_COLLOQUIAL = set("嘅咗啲唔冇喺嚟睇嗰咁佢哋咗咩嘢喎嘞噃")

# 与 config.LYRIC_MIN_BODY_CHARS 对齐；此处不 import 私有阈值以外的东西，
# 直接给默认值并允许参数覆盖，避免校验模块与归档阈值形成导入耦合。
DEFAULT_MIN_LYRIC_CHARS = 40


def extract_title(prompt: str) -> str:
    """取提示词中第一个《》歌名；没有则空串。"""
    match = TITLE_RE.search(prompt or "")
    return match.group(1).strip() if match else ""


def extract_final_lyric(prompt: str) -> str:
    """提取【歌词（定稿…）】块正文，口径与 prepare.py 保持一致。"""
    match = FINAL_RE.search(prompt or "")
    return match.group(1).strip() if match else ""


def is_placeholder_text(text: str) -> bool:
    return bool(text and PLACEHOLDER_RE.search(text))


def detect_forbidden_scripts(text: str) -> list[str]:
    """返回命中的非允许文字系统标签（去重）。"""
    hits: list[str] = []
    if re.search(r"[\u3040-\u30ff]", text or ""):
        hits.append("日文假名")
    if re.search(r"[\uac00-\ud7af\u1100-\u11ff]", text or ""):
        hits.append("韩文")
    if re.search(r"[\u0400-\u04ff]", text or ""):
        hits.append("西里尔字母")
    return hits


def declared_language(track: dict) -> str:
    """从「类型」字段粗判声明语种：yue / en / zh / unknown。"""
    kind = str(track.get("类型", ""))
    # 注意：中文/粤语类型同样含拉丁词 “Vocal”，必须先按中文语种关键字判定，
    # 最后才把“纯拉丁子风格名”兜底为英文。
    if "粤" in kind:
        return "yue"
    if "英" in kind:
        return "en"
    if "中" in kind or "普通话" in kind or "华语" in kind:
        return "zh"
    if re.search(r"[A-Za-z]", kind):
        return "en"
    return "unknown"


def _lyric_body_for_lang(final_block: str) -> str:
    """去掉段落标签与空白，只留可唱正文，用于语种弱检查。"""
    body = re.sub(r"〔[^〕]*〕|\[[^\]]*\]", "", final_block or "")
    return re.sub(r"\s+", "", body)


def language_hints(lang: str, final_block: str) -> list[str]:
    """语种与类型声明不一致时的建议（advisory，不参与 strict 失败）。"""
    hints: list[str] = []
    body = _lyric_body_for_lang(final_block)
    if not body:
        return hints

    han = len(re.findall(r"[\u4e00-\u9fff]", body))
    latin_words = len(re.findall(r"[A-Za-z]+(?:['’][A-Za-z]+)?", body))

    if lang == "en" and han >= 12 and han > latin_words:
        hints.append("声明英文曲，但定稿含较多汉字，确认是否误放中文歌词")
    elif lang in ("zh", "yue") and latin_words >= 20 and latin_words > han // 2:
        hints.append("声明中文/粤语曲，但英文词较多，确认是否混语种")

    if lang == "yue" and han >= 40:
        yue_hits = sum(1 for ch in body if ch in YUE_COLLOQUIAL)
        if yue_hits == 0:
            hints.append("声明粤语但未见粤语口语字（嘅/咗/啲/唔/冇/喺等），可能被唱成普通话")
    return hints


def load_history_titles(root: str) -> set[str]:
    history = load_json(history_path(root), {})
    titles = history.get("历史歌名", []) if isinstance(history, dict) else []
    if isinstance(titles, dict):
        titles = list(titles.keys())
    return {str(x).strip() for x in (titles or []) if str(x).strip()}


def evaluate_daily(
    daily: dict,
    history_titles: set[str] | None = None,
    expected: int | None = None,
    min_lyric_chars: int = DEFAULT_MIN_LYRIC_CHARS,
) -> dict:
    """对已解析的 daily JSON 做纯函数校验，返回结构化结果。

    每条 issue：{"level": "ERROR"|"WARN", "code": str, "id": str, "msg": str}。
    ``blocking_warns`` 是 strict 模式下应导致失败的 WARN 代码集合。
    """
    history_titles = history_titles or set()
    errors: list[dict] = []
    warnings: list[dict] = []
    pending_lyrics: list[str] = []
    pending_titles: list[str] = []
    history_hits: dict[str, list[str]] = {}
    lang_dist: dict[str, int] = {}

    def err(code: str, track_id: str, msg: str) -> None:
        errors.append({"level": "ERROR", "code": code, "id": track_id, "msg": msg})

    def warn(code: str, track_id: str, msg: str) -> None:
        warnings.append({"level": "WARN", "code": code, "id": track_id, "msg": msg})

    if not isinstance(daily, dict):
        err("SCHEMA", "-", "daily_tracks.json 顶层不是对象")
        return _result(errors, warnings, [], [], {}, {}, 0, expected)

    tracks = daily.get("每日曲目")
    if not isinstance(tracks, list):
        err("SCHEMA", "-", "缺少「每日曲目」数组")
        return _result(errors, warnings, [], [], {}, {}, 0, expected)

    declared_count = daily.get("每日数量")
    count = len(tracks)

    if expected is not None and count != expected:
        err("COUNT_EXPECTED", "-", f"期望 {expected} 首，实际 {count} 首")
    if isinstance(declared_count, int) and declared_count != count:
        err("COUNT_FIELD", "-", f"顶层「每日数量」={declared_count} 与数组长度 {count} 不一致")

    seen_ids: dict[str, int] = {}
    seen_numbers: set[int] = set()
    title_to_ids: dict[str, list[str]] = {}

    for index, track in enumerate(tracks, start=1):
        fallback_id = f"#{index}"
        if not isinstance(track, dict):
            err("ITEM_TYPE", fallback_id, "曲目项不是对象")
            continue

        track_id = str(track.get("id", "")).strip() or fallback_id
        prompt = str(track.get("提示词", "") or "")
        kind = str(track.get("类型", "") or "")
        voice = str(track.get("音色", "") or "")
        instrumental = bool(track.get("纯音乐", False))

        id_match = ID_RE.match(track_id)
        number: int | None = None
        if not track.get("id"):
            err("ID_MISSING", track_id, "缺少 id")
        elif not id_match:
            err("ID_FORMAT", track_id, "id 应为 T+数字，如 T01/T50")
        else:
            number = int(id_match.group(1))
            if track_id in seen_ids:
                err("ID_DUPLICATE", track_id, f"id 重复（首次出现于第 {seen_ids[track_id]} 项）")
            else:
                seen_ids[track_id] = index
            if number in seen_numbers:
                err("ID_NUMBER_DUPLICATE", track_id, f"id 数字 {number} 重复")
            seen_numbers.add(number)

        if not prompt.strip():
            err("PROMPT_MISSING", track_id, "缺少「提示词」或内容为空")
            continue

        if not kind.strip():
            warn("TYPE_MISSING", track_id, "缺少「类型」，归档 meta 类型将为空")
        if not voice.strip():
            warn("VOICE_MISSING", track_id, "缺少「音色」，归档 meta 音色将为空")

        lang = declared_language(track)
        lang_dist[lang] = lang_dist.get(lang, 0) + 1

        title = extract_title(prompt)
        if not title:
            warn("TITLE_MISSING", track_id, "提示词中未找到《歌名》")
        elif is_placeholder_text(title) or title in {"待提供", "待命名", "歌名"}:
            pending_titles.append(track_id)
            warn("TITLE_PENDING", track_id, f"歌名仍是占位：《{title}》")
        else:
            title_to_ids.setdefault(title, []).append(track_id)
            if title in history_titles:
                history_hits.setdefault(title, []).append(track_id)
                warn("TITLE_HISTORY", track_id, f"歌名《{title}》已存在于 history 历史歌名")

        final_block = extract_final_lyric(prompt)
        if instrumental:
            continue

        if not final_block:
            # 无定稿块不一定致命：平台返回歌词足够时 archive 可直接采用，
            # 但批量模板阶段通常意味着歌词尚未就位。
            warn("LYRIC_BLOCK_MISSING", track_id, "未提取到【歌词（定稿…）】块")
            pending_lyrics.append(track_id)
            continue

        if is_placeholder_text(final_block):
            # 占位说明本身是中文模板文字，不再做长度/语种/非法文字检查，避免噪声。
            pending_lyrics.append(track_id)
            warn("LYRIC_PENDING", track_id, "定稿块仍是待填占位，歌词提供前不要 prepare/发送")
            continue

        if len(re.sub(r"\s+", "", final_block)) < min_lyric_chars:
            warn("LYRIC_TOO_SHORT", track_id,
                 f"定稿正文少于 {min_lyric_chars} 字符，归档可能触发歌词长度阻断或兜底")

        forbidden = detect_forbidden_scripts(final_block)
        if forbidden:
            warn("FORBIDDEN_SCRIPT", track_id, "定稿含不允许的文字：" + "、".join(forbidden))

        for hint in language_hints(lang, final_block):
            warn("LANG_MISMATCH", track_id, hint)

    # id 连续性只提示，不阻断（允许自定义编号/多批共用文件）。
    if seen_numbers:
        expected_numbers = set(range(min(seen_numbers), max(seen_numbers) + 1))
        missing = sorted(expected_numbers - seen_numbers)
        if missing and len(missing) <= 20:
            warn("ID_GAPS", "-", "id 数字不连续，缺少：" + ",".join(f"T{n:02d}" for n in missing))

    for title, ids in sorted(title_to_ids.items()):
        if len(ids) > 1:
            err("TITLE_DUPLICATE", ",".join(ids), f"模板内歌名《{title}》重复：{', '.join(ids)}")

    return _result(
        errors, warnings, pending_lyrics, pending_titles,
        history_hits, lang_dist, count, expected,
    )


def _result(errors, warnings, pending_lyrics, pending_titles,
            history_hits, lang_dist, count, expected) -> dict:
    blocking_codes = {
        "LYRIC_PENDING", "LYRIC_BLOCK_MISSING", "LYRIC_TOO_SHORT",
        "FORBIDDEN_SCRIPT", "TITLE_PENDING", "TITLE_HISTORY",
    }
    strict_failures = [
        item for item in warnings if item["code"] in blocking_codes
    ]
    return {
        "count": count,
        "expected": expected,
        "errors": errors,
        "warnings": warnings,
        "pending_lyrics": pending_lyrics,
        "pending_titles": pending_titles,
        "history_hits": history_hits,
        "language_distribution": lang_dist,
        "strict_failure_count": len(errors) + len(strict_failures),
    }


def format_report(result: dict, strict: bool = False) -> str:
    lines: list[str] = []
    expected = result.get("expected")
    head = f"daily 校验：{result['count']} 首"
    if expected is not None:
        head += f" / 期望 {expected}"
    lines.append(head)

    lang_dist = result.get("language_distribution", {})
    if lang_dist:
        lang_name = {"zh": "普通话", "en": "英文", "yue": "粤语", "unknown": "未声明"}
        dist = "、".join(f"{lang_name.get(k, k)} {v}" for k, v in sorted(lang_dist.items()))
        lines.append("语种分布：" + dist)

    for item in result["errors"]:
        lines.append(f"ERROR [{item['code']}] {item['id']}: {item['msg']}")
    for item in result["warnings"]:
        lines.append(f"WARN  [{item['code']}] {item['id']}: {item['msg']}")

    pending_lyrics = result.get("pending_lyrics", [])
    pending_titles = result.get("pending_titles", [])
    if pending_lyrics:
        lines.append("待提供歌词：" + ",".join(pending_lyrics))
    if pending_titles:
        lines.append("待命名：" + ",".join(pending_titles))

    e_count = len(result["errors"])
    w_count = len(result["warnings"])
    if e_count == 0 and w_count == 0:
        lines.append("结果：全部通过")
    else:
        lines.append(f"结果：ERROR {e_count} / WARN {w_count}"
                     + ("（strict 下存在发布前问题）" if strict and result.get("strict_failure_count") else ""))
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="校验 daily_tracks.json 每日曲目模板")
    parser.add_argument("--root", default=None, help="项目根（默认自动解析）")
    parser.add_argument("--expected", type=int, default=None, help="期望曲目数，如 50")
    parser.add_argument("--strict", action="store_true",
                        help="歌词占位/过短/非法文字/历史歌名冲突等也返回非零")
    parser.add_argument("--json", action="store_true", help="输出 JSON 结果而非文本")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    root = find_root(args.root)
    path = daily_tracks_path(root)
    if not os.path.isfile(path):
        print(f"缺少每日曲目文件：{path}")
        return 2

    daily = load_json(path, None)
    if daily is None:
        print(f"JSON 解析失败或为空：{path}")
        return 2

    history_titles = load_history_titles(root)
    result = evaluate_daily(daily, history_titles, expected=args.expected)

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("=" * 64)
        print(format_report(result, strict=args.strict))

    if result["errors"]:
        return 1
    if args.strict and result["strict_failure_count"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
