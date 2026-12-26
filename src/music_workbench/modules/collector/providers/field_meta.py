# -*- coding: utf-8 -*-
"""采集报表字段释义与口径提示（唯一事实源）。

前端「最近报表」通过 /api/collector/report 的 field_meta / notices 展示：
* field_meta 与 columns 等长同序，逐列给出通俗释义、单位、来源与口径；
* notices 给出跨口径不可加总等全局提示；
* 所有字段只描述真实采集口径，缺失值统一以「—」展示，绝不伪造 0。
"""
from __future__ import annotations

from typing import Any

# 各平台默认列顺序（与 report.csv 一致；「平台」列由 L3 在分组响应首列注入）
PLATFORM_COLUMNS: dict[str, list[str]] = {
    "fanqie": [
        "统计日期", "运行时间", "近1天", "近7天", "近30天", "近90天",
        "历史天数", "覆盖1", "覆盖7", "覆盖30", "覆盖90", "累计作品指数",
    ],
    "migu": [
        "统计日期", "运行时间", "作品数量", "总播放量", "总点赞量",
        "总收藏量", "总评论量", "总分享量",
    ],
    "tencent": [
        "统计日期", "运行时间", "近1天", "近7天", "近30天", "近90天",
        "累计播放", "昨日播放", "近1天作品播放", "近7天作品播放",
        "近30天作品播放", "近90天作品播放",
    ],
    "qishui": [
        "统计日期", "运行时间", "作品数量", "近7天汽水播放量", "汽水热度指数",
        "抖音投稿量", "抖音视频播放量", "douyinPopularity",
    ],
}

# 各平台字段元数据：column / label / group / unit / source / desc / note
# 图3 10 字段（咪咕 作品数量、总点赞量、总收藏量、总评论量、总分享量、总播放量；
# 腾讯 累计播放、昨日播放、近1天作品播放、近7天作品播放）均在此完整覆盖。
FIELD_GROUPS: dict[str, list[dict[str, str]]] = {
    "fanqie": [
        {"column": "统计日期", "label": "统计日期", "group": "基础信息", "unit": "日期",
         "source": "番茄创作者后台", "desc": "数据对应的统计日期", "note": ""},
        {"column": "运行时间", "label": "运行时间", "group": "基础信息", "unit": "时间",
         "source": "本地采集任务", "desc": "本次采集完成时间", "note": ""},
        {"column": "近1天", "label": "近1天", "group": "作品指数", "unit": "指数",
         "source": "番茄创作者后台作品指数", "desc": "近 1 天作品热度指数", "note": "指数非播放量，不可与播放量相加"},
        {"column": "近7天", "label": "近7天", "group": "作品指数", "unit": "指数",
         "source": "番茄创作者后台作品指数", "desc": "近 7 天作品热度指数", "note": "指数非播放量，不可与播放量相加"},
        {"column": "近30天", "label": "近30天", "group": "作品指数", "unit": "指数",
         "source": "番茄创作者后台作品指数", "desc": "近 30 天作品热度指数", "note": "指数非播放量，不可与播放量相加"},
        {"column": "近90天", "label": "近90天", "group": "作品指数", "unit": "指数",
         "source": "番茄创作者后台作品指数", "desc": "近 90 天作品热度指数", "note": "指数非播放量，不可与播放量相加"},
        {"column": "历史天数", "label": "历史天数", "group": "作品指数", "unit": "天",
         "source": "番茄创作者后台作品指数", "desc": "当前账号已累计统计的天数", "note": ""},
        {"column": "覆盖1", "label": "覆盖1", "group": "覆盖数", "unit": "个",
         "source": "番茄创作者后台作品指数", "desc": "近 1 天有指数记录的作品数", "note": "覆盖数为作品数量，不是播放量"},
        {"column": "覆盖7", "label": "覆盖7", "group": "覆盖数", "unit": "个",
         "source": "番茄创作者后台作品指数", "desc": "近 7 天有指数记录的作品数", "note": "覆盖数为作品数量，不是播放量"},
        {"column": "覆盖30", "label": "覆盖30", "group": "覆盖数", "unit": "个",
         "source": "番茄创作者后台作品指数", "desc": "近 30 天有指数记录的作品数", "note": "覆盖数为作品数量，不是播放量"},
        {"column": "覆盖90", "label": "覆盖90", "group": "覆盖数", "unit": "个",
         "source": "番茄创作者后台作品指数", "desc": "近 90 天有指数记录的作品数", "note": "覆盖数为作品数量，不是播放量"},
        {"column": "累计作品指数", "label": "累计作品指数", "group": "作品指数", "unit": "指数",
         "source": "番茄创作者后台作品指数", "desc": "全部作品累计热度指数", "note": "指数非播放量，不可与播放量相加"},
    ],
    "migu": [
        {"column": "统计日期", "label": "统计日期", "group": "基础信息", "unit": "日期",
         "source": "咪咕音乐人后台", "desc": "数据对应的统计日期", "note": ""},
        {"column": "运行时间", "label": "运行时间", "group": "基础信息", "unit": "时间",
         "source": "本地采集任务", "desc": "本次采集完成时间", "note": ""},
        {"column": "作品数量", "label": "作品数量", "group": "作品规模", "unit": "首",
         "source": "咪咕音乐人作品列表", "desc": "当前账号下已发布作品总数", "note": ""},
        {"column": "总播放量", "label": "总播放量", "group": "播放趋势", "unit": "次",
         "source": "咪咕作品统计", "desc": "全部作品累计播放次数", "note": "仅可与本平台同口径列比较"},
        {"column": "总点赞量", "label": "总点赞量", "group": "互动累计", "unit": "次",
         "source": "咪咕作品统计", "desc": "全部作品累计点赞次数", "note": ""},
        {"column": "总收藏量", "label": "总收藏量", "group": "互动累计", "unit": "次",
         "source": "咪咕作品统计", "desc": "全部作品累计收藏次数", "note": ""},
        {"column": "总评论量", "label": "总评论量", "group": "互动累计", "unit": "条",
         "source": "咪咕作品统计", "desc": "全部作品累计评论条数", "note": ""},
        {"column": "总分享量", "label": "总分享量", "group": "互动累计", "unit": "次",
         "source": "咪咕作品统计", "desc": "全部作品累计分享次数", "note": ""},
    ],
    "tencent": [
        {"column": "统计日期", "label": "统计日期", "group": "基础信息", "unit": "日期",
         "source": "腾讯音乐人后台", "desc": "数据对应的统计日期", "note": ""},
        {"column": "运行时间", "label": "运行时间", "group": "基础信息", "unit": "时间",
         "source": "本地采集任务", "desc": "本次采集完成时间", "note": ""},
        {"column": "近1天", "label": "近1天", "group": "趋势播放", "unit": "次",
         "source": "腾讯音乐人每日趋势窗口", "desc": "近 1 天全平台趋势播放合计",
         "note": "与「近1天作品播放」口径不同，请勿混用"},
        {"column": "近7天", "label": "近7天", "group": "趋势播放", "unit": "次",
         "source": "腾讯音乐人每日趋势窗口", "desc": "近 7 天全平台趋势播放合计",
         "note": "与「近7天作品播放」口径不同，请勿混用"},
        {"column": "近30天", "label": "近30天", "group": "趋势播放", "unit": "次",
         "source": "腾讯音乐人每日趋势窗口", "desc": "近 30 天全平台趋势播放合计", "note": ""},
        {"column": "近90天", "label": "近90天", "group": "趋势播放", "unit": "次",
         "source": "腾讯音乐人每日趋势窗口", "desc": "近 90 天全平台趋势播放合计", "note": ""},
        {"column": "累计播放", "label": "累计播放", "group": "播放趋势", "unit": "次",
         "source": "腾讯音乐人总览 cumulativePlayCnt", "desc": "账号历史累计播放次数", "note": ""},
        {"column": "昨日播放", "label": "昨日播放", "group": "播放趋势", "unit": "次",
         "source": "腾讯音乐人总览 yesterdayPlayCnt", "desc": "昨日单日播放次数", "note": ""},
        {"column": "近1天作品播放", "label": "近1天作品播放", "group": "播放趋势", "unit": "次",
         "source": "腾讯音乐人作品明细窗口", "desc": "近 1 天按作品明细汇总的播放次数",
         "note": "与「近1天」口径不同，请勿混用"},
        {"column": "近7天作品播放", "label": "近7天作品播放", "group": "播放趋势", "unit": "次",
         "source": "腾讯音乐人作品明细窗口", "desc": "近 7 天按作品明细汇总的播放次数",
         "note": "与「近7天」口径不同，请勿混用"},
        {"column": "近30天作品播放", "label": "近30天作品播放", "group": "作品明细", "unit": "次",
         "source": "腾讯音乐人作品明细窗口", "desc": "近 30 天按作品明细汇总的播放次数", "note": ""},
        {"column": "近90天作品播放", "label": "近90天作品播放", "group": "作品明细", "unit": "次",
         "source": "腾讯音乐人作品明细窗口", "desc": "近 90 天按作品明细汇总的播放次数", "note": ""},
    ],
    "qishui": [
        {"column": "平台", "label": "平台", "group": "基础信息", "unit": "",
         "source": "工作台分组", "desc": "数据所属平台中文标签", "note": ""},
        {"column": "统计日期", "label": "统计日期", "group": "基础信息", "unit": "日期",
         "source": "汽水音乐人工作台", "desc": "数据对应的统计日期", "note": ""},
        {"column": "运行时间", "label": "运行时间", "group": "基础信息", "unit": "时间",
         "source": "本地采集任务", "desc": "本次采集完成时间", "note": ""},
        {"column": "作品数量", "label": "作品数量", "group": "汽水统计", "unit": "首",
         "source": "/console/api/v1/song/list/v2", "desc": "汽水工作台已发布作品总数",
         "note": "需要有效 msToken；缺失或请求失败时显示「—」（未采集），不会填 0"},
        {"column": "近7天汽水播放量", "label": "近7天汽水播放量", "group": "汽水统计", "unit": "次",
         "source": "/api/statistics/disclosure/home-preview (lunavv)", "desc": "近 7 天汽水侧播放量", "note": ""},
        {"column": "汽水热度指数", "label": "汽水热度指数", "group": "汽水统计", "unit": "指数",
         "source": "/api/statistics/disclosure/home-preview (lunaPopularity)", "desc": "汽水热度指数",
         "note": "指数非播放量"},
        {"column": "抖音投稿量", "label": "抖音投稿量", "group": "抖音联动", "unit": "条",
         "source": "/api/statistics/disclosure/home-preview (cv7Days)", "desc": "近 7 天抖音侧投稿条数", "note": ""},
        {"column": "抖音视频播放量", "label": "抖音视频播放量", "group": "抖音联动", "unit": "次",
         "source": "/api/statistics/disclosure/home-preview (cvvv7Days)", "desc": "近 7 天抖音侧视频播放量", "note": ""},
        {"column": "douyinPopularity", "label": "douyinPopularity", "group": "抖音联动", "unit": "指数",
         "source": "/api/statistics/disclosure/home-preview (douyinPopularity)", "desc": "抖音侧热度指数",
         "note": "指数非播放量"},
    ],
}

# 报表全局口径提示（前端「最近报表」以可见提示条呈现）
COLLECTOR_NOTICES: list[dict[str, str]] = [
    {"id": "no_cross_platform_sum", "level": "warn",
     "text": "各平台统计口径不同，跨平台数据不可加总；「全部平台」按平台分块展示，不提供跨平台合计。"},
    {"id": "three_state_empty", "level": "info",
     "text": "「—」表示未采集或平台不提供，「0」是平台真实返回值；请勿将「—」当作 0。"},
    {"id": "tencent_caliber", "level": "warn",
     "text": "腾讯「近1天/近7天」为趋势窗口口径，「近1天作品播放/近7天作品播放」为作品明细口径，两者不同，不可混用。"},
    {"id": "fanqie_index", "level": "info",
     "text": "番茄「近1天/近7天/近30天/近90天/累计作品指数」与「覆盖N」为作品指数/覆盖作品数，不是播放量。"},
    {"id": "qishui_works", "level": "info",
     "text": "汽水「作品数量」仅在获取有效 msToken 时采集；缺失或未采集时留空并提示原因，不以结算数据或 0 兜底。"},
    {"id": "qishui_douyin", "level": "info",
     "text": "汽水「抖音投稿量 / 抖音视频播放量 / douyinPopularity」属抖音联动指标，单独分组展示。"},
]

_COLUMN_META: dict[str, dict[str, list[dict[str, str]]]] = {
    pid: {item["column"]: item for item in items}
    for pid, items in FIELD_GROUPS.items()
}


def build_field_meta(platform: str, columns: list[str] | None = None) -> list[dict[str, Any]]:
    """按列顺序返回字段元数据；未知列补安全默认，保证与 columns 等长同序。"""
    pid = str(platform or "").strip().lower()
    fallback_columns = list(PLATFORM_COLUMNS.get(pid, []))
    if pid == "qishui" and "平台" not in fallback_columns:
        fallback_columns = ["平台", *fallback_columns]
    cols = list(columns) if columns is not None else fallback_columns
    meta_map = _COLUMN_META.get(pid, {})
    out: list[dict[str, Any]] = []
    for col in cols:
        item = meta_map.get(str(col))
        if item is not None:
            out.append(dict(item))
        else:
            out.append({
                "column": str(col),
                "label": str(col),
                "group": "其它",
                "unit": "",
                "source": "",
                "desc": str(col),
                "note": "",
            })
    return out


__all__ = ["FIELD_GROUPS", "COLLECTOR_NOTICES", "PLATFORM_COLUMNS", "build_field_meta"]
