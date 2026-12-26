# -*- coding: utf-8 -*-
"""配置层单元测试：不读写真实用户配置。"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "src"))

from music_workbench.config.constants import MODULE_IDS  # noqa: E402
from music_workbench.config.paths import AppPaths, _looks_like_root  # noqa: E402
from music_workbench.config.settings import (  # noqa: E402
    Settings,
    _fill_missing_defaults,
    _from_dict,
)


class TestPaths(unittest.TestCase):
    def test_root_absolute(self):
        p = AppPaths()
        self.assertTrue(os.path.isabs(p.root))

    def test_runtime_names(self):
        p = AppPaths()
        self.assertTrue(p.node_exe().endswith("node.exe"))
        self.assertTrue(p.python_exe().endswith("python.exe"))

    def test_module_validation(self):
        p = AppPaths()
        with self.assertRaises(ValueError):
            p.module("bogus")
        for mid in MODULE_IDS:
            self.assertIn(mid, p.module(mid))

    def test_looks_like_root(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertFalse(_looks_like_root(td))
            (Path(td) / "pyproject.toml").write_text("", encoding="utf-8")
            self.assertTrue(_looks_like_root(td))


class TestSettings(unittest.TestCase):
    def test_from_dict_ignores_unknown(self):
        s = _from_dict({"api_port": 9999, "unknown_key": 1})
        self.assertEqual(s.api_port, 9999)
        self.assertFalse(hasattr(s, "unknown_key"))

    def test_from_dict_invalid_port(self):
        s = _from_dict({"api_port": 70000})
        self.assertEqual(s.api_port, 8899)

    def test_fill_missing_defaults(self):
        s = Settings(modules={"pipeline": type("M", (), {"enabled": True, "data_root": ""})()})
        _fill_missing_defaults(s)
        for mid in MODULE_IDS:
            self.assertIn(mid, s.modules)

    def test_pace_type_check(self):
        s = _from_dict({"pace": {"action_delay_min": "bad"}})
        self.assertEqual(s.pace.action_delay_min, 0.5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
