# -*- coding: utf-8 -*-
"""音乐生产工作台（MusicWorkbench）。

一条业务闭环的统一调度台：出歌流水线 -> 批量上传 -> 数据采集 -> 反馈提质。
"""
from .config import APP_NAME, APP_DISPLAY_NAME, APP_VERSION

__all__ = ["APP_NAME", "APP_DISPLAY_NAME", "APP_VERSION"]
