# -*- coding: utf-8 -*-
"""单实例锁回归测试（同进程内互斥体验证，不启动窗口或服务）。"""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "src"))

from music_workbench.core import single_instance  # noqa: E402


class TestSingleInstance(unittest.TestCase):
    def tearDown(self):
        single_instance.release_single_instance()

    def test_acquire_is_exclusive_and_released(self):
        self.assertTrue(single_instance.acquire_single_instance("音乐生产工作台"))
        try:
            self.assertFalse(single_instance.acquire_single_instance("音乐生产工作台"))
        finally:
            single_instance.release_single_instance()
        self.assertTrue(single_instance.acquire_single_instance("音乐生产工作台"))

    def test_find_window_does_not_crash(self):
        self.assertIsInstance(single_instance.find_window_by_title("音乐生产工作台"), int)


if __name__ == "__main__":
    unittest.main()
