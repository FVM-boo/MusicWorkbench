# -*- coding: utf-8 -*-
"""MusicWorkbench 开源干净版测试包。

导入本包即完成隔离合成业务根引导，使 ``python -m unittest discover -s tests -t .``
与 pytest 均能独立运行全量测试，无需任何私有业务数据。
"""
from __future__ import annotations

from .conftest import bootstrap_tests

__all__ = ["bootstrap_tests"]
