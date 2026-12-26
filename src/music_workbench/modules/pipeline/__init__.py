"""Music Automation Process —— 妙响批量生成流水线工具包。

模块：
  prepare      生成前取词、音色增强、提取定稿
  archive      单首下载校验、命名、meta/汇总/历史账本原子归档
  verify       指定日期全量终检
  lyric_stats  歌词高频词/歌名词根统计
  ngram_check  历史歌词 n-gram 查重
  bridge       浏览器取稿/回传 JSON 的本地只读桥接服务
"""

__version__ = "1.0.0"
