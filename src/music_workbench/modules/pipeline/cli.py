# -*- coding: utf-8 -*-
"""music-auto 统一命令入口。

子命令与模块：
  prepare  -> music_automation.prepare
  archive  -> music_automation.archive
  verify   -> music_automation.verify
  stats    -> music_automation.lyric_stats（别名 freq）
  ngram    -> music_automation.ngram_check
  bridge   -> music_automation.bridge

各模块保留独立 argparse 与 ``main(argv)``，本入口只做一级分发并透传剩余参数。
"""
from __future__ import annotations

import sys

from . import (
    archive,
    bridge,
    daily_check,
    lyric_stats,
    ngram_check,
    prepare,
    verify,
)

COMMANDS = {
    "prepare": prepare.main,
    "archive": archive.main,
    "verify": verify.main,
    "stats": lyric_stats.main,
    "freq": lyric_stats.main,
    "ngram": ngram_check.main,
    "bridge": bridge.main,
    "daily": daily_check.main,
}

HELP = """music-auto —— DJ/妙响批量生成流水线

用法:
  music-auto <command> [options]

命令:
  prepare   生成前取词、音色增强、提取定稿
  archive   单首下载校验并归档（默认 dry-run，--apply 执行）
  verify    指定日期全量终检
  stats     歌词高频词/歌名词根统计（all/blacklist/names/check）
  ngram     历史歌词 n-gram 查重
  bridge    浏览器取稿/回传 JSON 的本地桥接服务
  daily     校验 daily_tracks.json 数量/id/歌名/定稿占位/语种（--expected 50 --strict）

示例:
  music-auto prepare --date 2026-12-18 --seq 23 --track T03
  music-auto archive --date 2026-12-18 --seq 23 --track T03 --raw <seq目录> --sid <SID>
  music-auto verify  --date 2026-12-18 --expected 23 --history-total <历史歌名数>
  music-auto stats all
"""


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help"):
        print(HELP)
        return 0 if args else 2

    command = args[0]
    handler = COMMANDS.get(command)
    if handler is None:
        print(f"未知命令: {command}\n")
        print(HELP)
        return 2

    result = handler(args[1:])
    return int(result or 0)


if __name__ == "__main__":
    raise SystemExit(main())
