# -*- coding: utf-8 -*-
"""隔离合成业务根夹具生成器。

为开源干净版提供同构但完全合成的运行时业务数据，使公开用户在没有任何
真实歌单、账号、Cookie 或私有 runtime 的情况下也能独立跑通全量测试。
所有生成内容仅写入系统临时目录，绝不触碰用户主目录或仓库工作树。
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

ENV_ROOT = "MUSIC_WORKBENCH_ROOT"
LEDGER_DAYS = 16
LEDGER_PER_DAY = 45
HISTORY_TITLE_COUNT = 1200
LEDGER_END_DATE = "2026-12-24"

# 供既有公开测试断言使用的固定标题字面量（已在受控测试代码中出现，非私有业务数据）
ASSERTED_TITLES = ("心跳发烫", "合成飞过凌晨")


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _build_daily_tracks() -> dict:
    """构造 40 首同构定稿：广场舞强拍 10、粤语儿歌 5、轻音乐纯音乐 6。"""
    groups = (
        (10, "中文 Vocal 广场舞强拍·四四拍合成节奏", "强拍", False),
        (5, "粤语 Vocal 儿歌·四四拍合成童谣", "儿歌", False),
        (6, "中文纯器乐轻音乐·四四拍合成钢琴小品", "轻音", True),
        (6, "中文 Vocal 怀旧质感·复古合成民谣流行", "怀旧", False),
        (5, "中文纯器乐 DJ 伴奏版·四四拍合成开场", "伴奏", False),
        (4, "中文方言（桂柳话）Vocal 市井舞曲·四四拍合成夜市", "方言", False),
        (4, "粤语 Vocal 市井轻快流行·四四拍合成街景", "粤流", False),
    )
    tracks: list[dict] = []
    idx = 0
    for count, kind, tag, pure in groups:
        for _ in range(count):
            idx += 1
            title = f"合成{tag}{idx:04d}"
            lyrics = "（纯音乐，无歌词）" if pure else "合成歌词第一行\n合成歌词第二行"
            prompt = (
                f"全自动创作 {kind}，歌名《{title}》，风格锚定：合成测试样例。\n"
                f"【歌词（定稿，逐字演唱，不增删不改写）】\n{lyrics}\n"
            )
            platform = "qishui" if kind.startswith("粤语") else (
                "fanqie" if idx % 2 else "tencent"
            )
            tracks.append({
                "id": f"T{idx:02d}",
                "类型": kind,
                "音色": "中文女声·合成样例",
                "纯音乐": pure,
                "提示词": prompt,
                "平台": platform,
                "平台依据": "合成夹具",
            })
    return {"每日数量": len(tracks), "每日曲目": tracks}


def _build_history_titles() -> list[str]:
    """返回 >1000 个唯一合成歌名，并附带测试断言所需的固定字面量。"""
    titles = [f"合成样例曲{i:04d}" for i in range(1, HISTORY_TITLE_COUNT + 1)]
    for title in ASSERTED_TITLES:
        if title not in titles:
            titles.append(title)
    return titles


def _day_key(offset: int) -> str:
    from datetime import date, timedelta

    start = date.fromisoformat(LEDGER_END_DATE) - timedelta(days=LEDGER_DAYS - 1)
    return (start + timedelta(days=offset)).isoformat()


def _build_ledger() -> dict[str, dict[str, dict]]:
    """构造 16 天、每天 45 条、共 720 条合成按日账本记录。"""
    ledger: dict[str, dict[str, dict]] = {}
    for day in range(LEDGER_DAYS):
        key = _day_key(day)
        rows: dict[str, dict] = {}
        for seq in range(1, LEDGER_PER_DAY + 1):
            rows[f"{seq:03d}"] = {
                "序号": seq,
                "歌名": f"合成样例曲{day * LEDGER_PER_DAY + seq:04d}",
                "下载状态": "OK",
                "来源": "合成夹具",
            }
        ledger[key] = rows
    return ledger


def create_sandbox_root() -> Path:
    """在临时目录生成完整同构业务根，并设置隔离的用户配置目录。

    写入内容：
    * data/daily_tracks.json、data/history.json
    * data/collector/platforms/registry.json、data/uploader/config.json
    * exports/2026-12-24/、reports/lyric_stats/titles/*
    * <sandbox>/_appdata/MusicWorkbench/settings.json（隔离 APPDATA）

    Returns:
        合成业务根绝对路径。
    """
    root = Path(tempfile.mkdtemp(prefix="mw_oss_sandbox_")).resolve()
    data = root / "data"
    for sub in ("", "collector/platforms", "uploader", "creator/batches"):
        (data / sub).mkdir(parents=True, exist_ok=True)
    for sub in ("exports/2026-12-24", "reports/lyric_stats/titles", "logs", "config"):
        (root / sub).mkdir(parents=True, exist_ok=True)

    titles = _build_history_titles()
    _write_json(data / "daily_tracks.json", _build_daily_tracks())
    _write_json(data / "history.json", {
        "历史歌名": titles,
        "记录": _build_ledger(),
    })
    _write_json(data / "collector" / "platforms" / "registry.json", {
        "version": 1,
        "description": "合成夹具平台注册表",
        "default": "fanqie",
        "platforms": ["fanqie"],
    })
    _write_json(data / "uploader" / "config.json", {
        "cookie_file": "",
        "exports_root": "",
        "paused": False,
        "songs": [],
    })
    _write_json(root / "exports" / "2026-12-24" / "batch_manifest.json", {
        "date": LEDGER_END_DATE,
        "songs": [],
        "source": "synthetic-fixture",
    })
    (root / "reports" / "lyric_stats" / "titles" / "history_titles.txt").write_text(
        "\n".join(titles) + "\n", encoding="utf-8"
    )
    _write_json(root / "reports" / "lyric_stats" / "titles" / "title_roots.json", {
        "共享词根(≥2)": [],
    })

    appdata = root / "_appdata"
    (appdata / "MusicWorkbench").mkdir(parents=True, exist_ok=True)
    _write_json(appdata / "MusicWorkbench" / "settings.json", {
        "root": str(root),
        "modules": {},
    })
    return root


def bootstrap_environment() -> Path:
    """注入测试期环境变量，指向隔离合成业务根（仅影响当前进程与子进程）。"""
    root = create_sandbox_root()
    os.environ[ENV_ROOT] = str(root)
    os.environ["APPDATA"] = str(root / "_appdata")
    os.environ.pop("MW_PIPELINE_ROOT", None)
    return root
