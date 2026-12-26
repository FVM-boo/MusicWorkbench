# -*- coding: utf-8 -*-
"""每日定稿曲目三平台分类引擎（汽水音乐 / 番茄音乐 / 腾讯系）。

设计口径：
- 元数据 PLATFORMS 完整固化三平台人群、曲风、情绪、配额与统筹说明，供后端与前端共用；
- 分类基于「类型 + 提示词开头总纲 + 标题（提示词首个《》内）」的关键词与优先级判定，
  提示词后段属于通用制作口径，仅作弱信号，避免顶层音色增强总纲干扰分类；
- 优先级：汽水强信号 > 腾讯强信号 > 番茄强信号 > 默认番茄；
- 汽水命中超过 20 首时按规则分值与原顺序保留前 20 首，其余分流至次优平台。
本模块仅提供可解释的纯函数，不读写任何数据文件。
"""
from __future__ import annotations

import re
from typing import Any

TITLE_RE = re.compile(r"《([^《》\r\n]+)》")
SECTION_RE = re.compile(r"【[^】]*】")

PLATFORM_ORDER: tuple[str, ...] = ("qishui", "fanqie", "tencent")
QISHUI_DAILY_LIMIT: int = 20

PLATFORMS: dict[str, dict[str, Any]] = {
    "qishui": {
        "id": "qishui",
        "label": "汽水音乐",
        "quota": QISHUI_DAILY_LIMIT,
        "audience": "通勤戴耳机、下班开车、刷抖音顺手进来听歌的人",
        "styles": "情绪流行、粤语 / 两广口语情绪歌、前 8 秒进副歌的抓耳旋律",
        "emotions": "遗憾爆发、自我觉醒、逆袭燃向",
        "notes": "20 首日更上限；通勤 / 下班开车 / 刷抖音顺手听歌，重前 8 秒进副歌的抓耳旋律与情绪爆发",
    },
    "fanqie": {
        "id": "fanqie",
        "label": "番茄音乐",
        "quota": 40,
        "audience": "跳广场舞、在家外放、看番短剧顺带听歌的人",
        "styles": "广场舞强拍、怀旧质感原创、方言歌、原创 DJ 伴奏版、轻音乐、儿歌；粤语、桂柳话、强节奏四四拍",
        "emotions": "热闹喜庆、怀旧温情、轻松陪伴、亲子童趣",
        "notes": "40 首；面向广场音响与家庭外放，强节奏四四拍、旋律直白耐听，适配短剧与广场舞场景",
    },
    "tencent": {
        "id": "tencent",
        "label": "腾讯系",
        "quota": 40,
        "audience": "QQ 音乐 / 酷我 / 酷狗主动搜歌、细听编曲、追专辑的人；长途司机、干活外放、爱跟唱的人",
        "styles": "QQ 音乐：都市情感流行、R&B、国风、品质抒情大歌、粤语情绪歌；酷我 / 酷狗：网络情歌、伤感流行、DJ 版、广场舞、方言",
        "emotions": "细腻情感、品质抒情、伤感共情、跟唱解压",
        "sub_channels": {
            "QQ音乐": "都市情感流行、R&B、国风、品质抒情大歌、粤语情绪歌；重制作质感与编曲层次",
            "酷我酷狗": "网络情歌、伤感流行、DJ 版、广场舞、方言；重副歌直白、旋律好记",
        },
        "notes": "40 首；三平台统筹（与汽水音乐、番茄音乐共同编排每日曲目），兼顾主动搜歌细听与长途 / 干活外放跟唱",
    },
}

# 强信号规则（按优先级分组，先汽水、再腾讯、后番茄）。
# keywords: 命中任一即为该规则命中；requires: 需额外命中任一；excludes: 命中任一则该规则不生效。
_RULES: tuple[dict[str, Any], ...] = (
    {
        "platform": "qishui",
        "keywords": (
            "情绪流行", "前 8 秒进副歌", "8秒进副歌", "前8秒进副歌", "8 秒进副歌",
            "抓耳旋律", "遗憾爆发", "自我觉醒", "逆袭燃向", "两广口语",
            "通勤", "下班开车", "刷抖音",
        ),
        "reason": "汽水强信号：情绪流行 / 前 8 秒抓耳副歌 / 遗憾觉醒逆袭",
        "weight": 12,
    },
    {
        "platform": "qishui",
        "keywords": ("粤语", "桂柳话", "两广"),
        "requires": ("流行", "情绪歌", "轻快流行", "城市民谣", "温情"),
        "excludes": (
            "儿歌", "童谣", "广场舞", "DJ 伴奏版", "DJ伴奏版",
            "轻音乐", "健身操", "秧歌", "舞曲",
        ),
        "reason": "汽水强信号：粤语 / 两广口语流行情绪歌",
        "weight": 11,
    },
    {
        "platform": "tencent",
        "keywords": (
            "都市情感", "R&B", "国风", "品质抒情", "抒情大歌",
            "编曲层次", "制作质感", "追专辑", "主动搜歌",
        ),
        "reason": "腾讯强信号：QQ 音乐品质制作 / 编曲层次",
        "weight": 11,
    },
    {
        "platform": "tencent",
        "keywords": ("网络情歌", "伤感流行", "长途司机", "爱跟唱", "副歌直白"),
        "reason": "腾讯强信号：酷我 / 酷狗网络情歌与跟唱",
        "weight": 10,
    },
    {
        "platform": "tencent",
        "keywords": ("DJ 版", "DJ版"),
        "excludes": ("DJ 伴奏版", "DJ伴奏版", "原创 DJ 伴奏", "原创DJ伴奏"),
        "reason": "腾讯强信号：DJ 版（非原创 DJ 伴奏版）",
        "weight": 9,
    },
    {
        "platform": "fanqie",
        "keywords": (
            "广场舞强拍", "强节奏四四拍", "健身操", "秧歌", "广场舞",
            "舞曲", "广场音响", "外放", "跳广场舞",
        ),
        "reason": "番茄强信号：广场舞强拍 / 家庭外放 / 强节奏四四拍",
        "weight": 10,
    },
    {
        "platform": "fanqie",
        "keywords": ("怀旧质感", "复古", "怀旧"),
        "reason": "番茄强信号：怀旧质感原创",
        "weight": 9,
    },
    {
        "platform": "fanqie",
        "keywords": ("原创 DJ 伴奏版", "DJ 伴奏版", "原创 DJ 伴奏", "DJ伴奏版"),
        "reason": "番茄强信号：原创 DJ 伴奏版",
        "weight": 10,
    },
    {
        "platform": "fanqie",
        "keywords": ("轻音乐", "器乐小品", "纯器乐"),
        "reason": "番茄强信号：轻音乐 / 纯器乐小品",
        "weight": 9,
    },
    {
        "platform": "fanqie",
        "keywords": ("儿歌", "童谣", "亲子律动"),
        "reason": "番茄强信号：儿歌 / 童谣",
        "weight": 10,
    },
    {
        "platform": "fanqie",
        "keywords": ("方言歌", "桂柳话", "方言", "粤语"),
        "reason": "番茄强信号：方言歌 / 桂柳话 / 粤语口语",
        "weight": 8,
    },
)


def _title_of(track: dict[str, Any]) -> str:
    """从提示词第一个《》提取标题。"""
    m = TITLE_RE.search(str(track.get("提示词", "")))
    return m.group(1).strip() if m else ""


_BOILERPLATE_RE = re.compile(r"(可借鉴当代舞曲|不逐字复制现成歌词|不采样、不翻唱)")


def _split_prompt(prompt: str) -> tuple[str, str]:
    """把提示词切成「风格锚定总纲」与后续段落，剔除通用免责口径，降低误判。"""
    m = SECTION_RE.search(prompt)
    header = prompt[:m.start()] if m else prompt
    body = prompt[m.end():] if m else ""
    cut = _BOILERPLATE_RE.search(header)
    if cut:
        body = header[cut.start():] + body
        header = header[:cut.start()]
    return header, body


def _rule_hits(rule: dict[str, Any], primary: str) -> list[str]:
    """返回主判定文本中命中的关键词；不满足 requires / excludes 时返回空列表。"""
    if any(ex in primary for ex in rule.get("excludes", ())):
        return []
    hits = [kw for kw in rule["keywords"] if kw in primary]
    if not hits:
        return []
    requires = rule.get("requires", ())
    req_hits = [req for req in requires if req in primary]
    if requires and not req_hits:
        return []
    return hits + [req for req in req_hits if req not in hits]


def _classify_detail(track: dict[str, Any]) -> dict[str, Any]:
    """内部详细判定：返回平台、依据、分值、顺序与次优平台。"""
    gen = str(track.get("类型", ""))
    prompt = str(track.get("提示词", ""))
    title = _title_of(track)
    header, body = _split_prompt(prompt)
    primary = " ".join((gen, header, title))
    body_text = " ".join((body, title))

    scores: dict[str, int] = {pid: 0 for pid in PLATFORM_ORDER}
    reasons: dict[str, list[str]] = {pid: [] for pid in PLATFORM_ORDER}
    for rule in _RULES:
        pid = rule["platform"]
        hits = _rule_hits(rule, primary)
        if hits:
            scores[pid] += int(rule["weight"]) + len(hits)
            reasons[pid].append(f"{rule['reason']}（命中：{'、'.join(hits[:3])}）")
        elif any(kw in body_text for kw in rule["keywords"]):
            # 提示词后段（如通用总纲）仅作为弱参考，不单独触发强信号。
            scores[pid] += 1

    # 优先级：汽水强信号 > 腾讯强信号 > 番茄强信号 > 默认番茄
    priority = ("qishui", "tencent", "fanqie")
    chosen = "fanqie"
    for pid in priority:
        if scores[pid] >= 10:
            chosen = pid
            break
    else:
        if any(scores[pid] >= 2 for pid in priority):
            chosen = max(priority, key=lambda p: (scores[p], -priority.index(p)))

    if reasons[chosen]:
        reason = "；".join(reasons[chosen][:2])
    elif chosen == "fanqie":
        reason = "默认番茄：未命中汽水 / 腾讯强信号，按番茄音乐日常外放口径归类"
    else:
        reason = f"{PLATFORMS[chosen]['label']}：按提示词弱信号归类"

    # 次优平台：腾讯优先，否则番茄（汽水 20 首上限分流时使用）。
    alt = "tencent" if scores["tencent"] >= scores["fanqie"] else "fanqie"
    return {
        "platform": chosen,
        "reason": reason,
        "score": scores[chosen],
        "scores": scores,
        "alt": alt,
    }


def classify_track(track: dict[str, Any]) -> dict[str, str]:
    """对单首曲目返回 {"platform": ..., "reason": ...}，不改动入参。"""
    detail = _classify_detail(track or {})
    return {"platform": detail["platform"], "reason": detail["reason"]}


def classify_all(tracks: list[dict[str, Any]]) -> list[dict[str, str]]:
    """逐首分类并执行汽水 20 首日更上限保护，返回与入参等长同序的结果列表。"""
    details = [_classify_detail(t if isinstance(t, dict) else {}) for t in tracks]
    qishui_idx = [i for i, d in enumerate(details) if d["platform"] == "qishui"]
    if len(qishui_idx) > QISHUI_DAILY_LIMIT:
        # 规则分值高者优先，同分保持原列表顺序。
        keep = set(sorted(qishui_idx, key=lambda i: (-details[i]["score"], i))[:QISHUI_DAILY_LIMIT])
        for i in qishui_idx:
            if i in keep:
                continue
            detail = details[i]
            alt = detail["alt"]
            detail["platform"] = alt
            detail["reason"] = (
                f"{detail['reason']}；汽水日更上限 20 首，已分流至{PLATFORMS[alt]['label']}"
            )
    return [{"platform": d["platform"], "reason": d["reason"]} for d in details]


def platform_summary(tracks: list[dict[str, Any]]) -> dict[str, Any]:
    """统计各平台数量、上限与定位说明，供前端展示「三平台统筹」配额。

    若曲目已显式写入合法「平台」字段（人工指定），统计时优先尊重人工指定；
    其余曲目按 classify_all 的规则与汽水 20 首上限计算。
    """
    clean = [t if isinstance(t, dict) else {} for t in tracks]
    auto = classify_all(clean)
    counts = {pid: 0 for pid in PLATFORM_ORDER}
    for track, result in zip(clean, auto):
        manual = track.get("平台")
        pid = manual if manual in PLATFORMS else result["platform"]
        counts[pid] += 1
    return {
        "total": len(clean),
        "counts": counts,
        "platforms": [
            {
                "id": pid,
                "label": PLATFORMS[pid]["label"],
                "quota": PLATFORMS[pid]["quota"],
                "count": counts[pid],
                "audience": PLATFORMS[pid]["audience"],
                "styles": PLATFORMS[pid]["styles"],
                "emotions": PLATFORMS[pid]["emotions"],
                "notes": PLATFORMS[pid]["notes"],
                **({"sub_channels": PLATFORMS[pid]["sub_channels"]} if "sub_channels" in PLATFORMS[pid] else {}),
            }
            for pid in PLATFORM_ORDER
        ],
        "统筹说明": "三平台统筹：汽水音乐 20 首日更上限，番茄音乐 40 首，腾讯系 40 首（QQ 音乐 / 酷我 / 酷狗）",
    }
