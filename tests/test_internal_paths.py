# -*- coding: utf-8 -*-
"""内部化约束回归测试：源码不得再出现外部项目路径兜底，业务根唯一。"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(PROJECT, "src"))

from music_workbench.api.app import create_app  # noqa: E402
from music_workbench.config import AppPaths, load_settings  # noqa: E402
from music_workbench.modules.collector import adapter as collector  # noqa: E402
from music_workbench.modules.creator import worker  # noqa: E402
from music_workbench.modules.uploader import adapter as uploader  # noqa: E402

EXTERNAL_LITERALS = (
    r"C:\EXAMPLE_ROOT\LegacyProjectA",
    r"C:/EXAMPLE_ROOT/LegacyProjectA",
    r"C:\EXAMPLE_ROOT\LegacyProjectB",
    r"C:/EXAMPLE_ROOT/LegacyProjectB",
    r"C:\EXAMPLE_ROOT\LegacyProjectC",
    r"C:/EXAMPLE_ROOT/LegacyProjectC",
    r"C:/EXAMPLE_ROOT/LegacyProjectD",
    r"C:\EXAMPLE_ROOT\LegacyProjectE",
    r"C:/EXAMPLE_ROOT/LegacyProjectE",
    r"C:\EXAMPLE_ROOT\LegacyProjectF",
    r"C:/EXAMPLE_ROOT/LegacyProjectF/",
    r"C:\EXAMPLE_ROOT\LegacyProjectG",
    r"C:/EXAMPLE_ROOT/LegacyProjectG/",
)


def _external_hits(text: str) -> list[str]:
    # JSON 中反斜杠常写成双反斜杠转义，归一化后再匹配，避免测试盲区
    normalized = text.replace("\\\\", "\\")
    return [lit for lit in EXTERNAL_LITERALS if lit in text or lit in normalized]


class TestInternalPaths(unittest.TestCase):
    def test_no_external_path_literals_in_source(self):
        src_root = os.path.join(PROJECT, "src", "music_workbench")
        hits = []
        for dirpath, dirnames, filenames in os.walk(src_root):
            dirnames[:] = [d for d in dirnames if d != "__pycache__"]
            for name in filenames:
                if not name.endswith(".py"):
                    continue
                full = os.path.join(dirpath, name)
                with open(full, "r", encoding="utf-8", errors="replace") as fh:
                    text = fh.read()
                for lit in _external_hits(text):
                    hits.append(f"{os.path.relpath(full, src_root)}: {lit}")
        self.assertEqual(hits, [], "源码中仍存在外部项目路径：" + "; ".join(hits))

    def test_frontend_hides_internal_code_directory(self):
        """前端界面文案不得直接展示项目代码目录绝对路径。"""
        app_vue = os.path.join(PROJECT, "web", "src", "App.vue")
        with open(app_vue, "r", encoding="utf-8") as fh:
            text = fh.read()
        self.assertEqual(_external_hits(text), [])
        self.assertNotIn(r"C:\EXAMPLE_ROOT", text)
        self.assertNotIn("C:/EXAMPLE_ROOT", text)

    def test_no_external_path_literals_in_runtime_files(self):
        """data/uploader 脚本/bat/备份、pipeline_state.json 与测试均不得残留旧外部路径。"""
        hits: list[str] = []
        uploader_data = os.path.join(PROJECT, "data", "uploader")
        if os.path.isdir(uploader_data):
            for name in sorted(os.listdir(uploader_data)):
                if not name.endswith((".py", ".bat", ".bak")):
                    continue
                full = os.path.join(uploader_data, name)
                if not os.path.isfile(full):
                    continue
                with open(full, "r", encoding="utf-8", errors="replace") as fh:
                    for lit in _external_hits(fh.read()):
                        hits.append(f"data/uploader/{name}: {lit}")
        state = os.path.join(PROJECT, "data", "pipeline_state.json")
        if os.path.isfile(state):
            with open(state, "r", encoding="utf-8", errors="replace") as fh:
                for lit in _external_hits(fh.read()):
                    hits.append(f"data/pipeline_state.json: {lit}")
        tests = os.path.join(PROJECT, "tests")
        for name in sorted(os.listdir(tests)):
            # 本文件含用于匹配的外部路径字面量常量，跳过自身
            if not name.endswith(".py") or name == "test_internal_paths.py":
                continue
            with open(os.path.join(tests, name), "r", encoding="utf-8", errors="replace") as fh:
                for lit in _external_hits(fh.read()):
                    hits.append(f"tests/{name}: {lit}")
        self.assertEqual(hits, [], "运行时文件仍存在外部项目路径：" + "; ".join(hits))

    def test_release_bundle_has_no_login_state_or_sample_data(self):
        """发行包内不得包含 edge-profile、登录状态文件与采集样例报表。"""
        uploader_dir = os.path.join(
            PROJECT, "release", "MusicWorkbench", "_internal", "modules", "uploader"
        )
        if os.path.isdir(uploader_dir):
            self.assertFalse(os.path.exists(os.path.join(uploader_dir, "edge-profile")))
            for name in ("login_status.txt", "storage_state.json", "login_ok.png"):
                self.assertFalse(os.path.exists(os.path.join(uploader_dir, name)))
        sample_report = os.path.join(
            PROJECT, "release", "MusicWorkbench", "_internal", "modules",
            "collector", "platforms", "fanqie", "data", "report.csv",
        )
        self.assertFalse(os.path.isfile(sample_report))
        src_sample = os.path.join(
            PROJECT, "src", "music_workbench", "modules", "collector",
            "platforms", "fanqie", "data", "report.csv",
        )
        self.assertFalse(os.path.isfile(src_sample))
        # 新增 Python Provider 脚本不得把运行数据/登录态打进发行包
        internal = os.path.join(PROJECT, "release", "MusicWorkbench", "_internal", "modules")
        for mod_dir in ("collector/py", "uploader/tencent"):
            base = os.path.join(internal, *mod_dir.split("/"))
            if not os.path.isdir(base):
                continue
            for d in ("raw", "output", "debug", "browser_profile", "auth", "data", ".auth"):
                self.assertFalse(os.path.exists(os.path.join(base, d)), f"{mod_dir}/{d} 不应进入发行包")
            for f in ("auth.json", "config.json", "storage_state.json", "cookies.txt"):
                self.assertFalse(os.path.isfile(os.path.join(base, f)), f"{mod_dir}/{f} 不应进入发行包")

    def test_build_filter_excludes_provider_runtime_artifacts(self):
        """打包过滤规则须排除三脚本的运行时目录与登录态/个人配置。"""
        sys.path.insert(0, os.path.join(PROJECT, "packaging"))
        import build_exe
        with tempfile.TemporaryDirectory(prefix="mw_filter_") as tmp:
            for rel in (
                "collector/py/raw", "collector/py/output", "collector/py/debug",
                "uploader/tencent/browser_profile", "uploader/tencent/auth",
                "uploader/tencent/data", "uploader/tencent/debug",
            ):
                os.makedirs(os.path.join(tmp, rel), exist_ok=True)
            for rel in (
                "collector/py/auth.json", "collector/py/storage_state.json",
                "uploader/tencent/config.json", "uploader/tencent/cookies.txt",
                "uploader/tencent/debug/filled_1.png",
            ):
                p = os.path.join(tmp, rel)
                os.makedirs(os.path.dirname(p), exist_ok=True)
                with open(p, "w", encoding="utf-8") as fh:
                    fh.write("runtime")
            py_dir = os.path.join(tmp, "collector", "py")
            ignored = build_exe._ignore_runtime_data(py_dir, os.listdir(py_dir))
            for name in ("raw", "output", "debug", "auth.json", "storage_state.json"):
                self.assertIn(name, ignored)
            sub_dir = os.path.join(tmp, "uploader", "tencent")
            sub = build_exe._ignore_runtime_data(sub_dir, os.listdir(sub_dir))
            for name in ("browser_profile", "auth", "data", "debug", "config.json", "cookies.txt"):
                self.assertIn(name, sub)
            # 合法的模板配置目录不得被误杀
            self.assertNotIn("config", build_exe._ignore_runtime_data(
                os.path.join(tmp, "collector", "platforms", "fanqie"), ["config", "platform.json"]))

    def test_unique_root_and_internal_module_dirs(self):
        settings = load_settings()
        self.assertTrue(settings.root)
        self.assertEqual(os.path.normpath(settings.root), os.path.normpath(AppPaths().root))
        app = create_app()
        paths = app.state.paths
        self.assertEqual(paths.root, AppPaths().root)
        self.assertTrue(os.path.isfile(os.path.join(paths.data(), "daily_tracks.json")))
        self.assertTrue(os.path.isdir(os.path.join(paths.exports(), "2026-12-24")))
        self.assertTrue(os.path.isfile(os.path.join(paths.reports(), "lyric_stats", "titles", "history_titles.txt")))
        self.assertTrue(os.path.isfile(os.path.join(paths.collector_data(), "platforms", "registry.json")))
        self.assertTrue(os.path.isfile(os.path.join(paths.uploader_data(), "config.json")))
        self.assertEqual(worker.pipeline_root(paths.root), paths.root)
        self.assertEqual(uploader._uploader_home(paths), paths.uploader_data())
        env = collector._child_env(paths)
        self.assertEqual(env["COLLECTOR_PLATFORMS_DIR"], os.path.join(paths.collector_data(), "platforms"))

    def test_pipeline_root_respects_passed_root(self):
        """未设 MW_PIPELINE_ROOT / pipeline.data_root 时，必须尊重传入 root。"""
        with tempfile.TemporaryDirectory(prefix="mw_root_") as tmp:
            with patch.dict(os.environ, {"MW_PIPELINE_ROOT": ""}):
                self.assertEqual(worker.pipeline_root(tmp), os.path.abspath(tmp))

    def test_root_resolution_independent_of_cwd(self):
        """在任意 cwd 下用子进程调用 AppPaths()，仍应取 settings.root。"""
        expected = os.path.normpath(load_settings().root)
        with tempfile.TemporaryDirectory(prefix="mw_cwd_") as tmp:
            code = (
                "import os, json; "
                "from music_workbench.config import AppPaths, load_settings; "
                "print(json.dumps({'root': AppPaths().root, 'saved': load_settings().root}))"
            )
            env = os.environ.copy()
            env["PYTHONPATH"] = os.path.join(PROJECT, "src")
            env.pop("MUSIC_WORKBENCH_ROOT", None)
            out = subprocess.check_output(
                [sys.executable, "-c", code], cwd=tmp, env=env, text=True, encoding="utf-8"
            )
            data = json.loads(out.strip().splitlines()[-1])
            self.assertEqual(os.path.normpath(data["root"]), expected)
            self.assertEqual(os.path.normpath(data["saved"]), expected)

    def test_login_uses_uploader_home(self):
        """login.py 必须使用 UPLOADER_HOME 的 profile/status，与 upload_songs.py 同源。"""
        script = os.path.join(PROJECT, "src", "music_workbench", "modules", "uploader", "login.py")
        with tempfile.TemporaryDirectory(prefix="mw_login_") as tmp:
            cfg = os.path.join(tmp, "config.json")
            with open(cfg, "w", encoding="utf-8") as fh:
                json.dump({"cookie_file": os.path.join(tmp, "from_config.txt")}, fh, ensure_ascii=False)
            env_cookie = os.path.join(tmp, "from_env.txt")
            real_tmp = os.path.realpath(tmp)
            with patch.dict(os.environ, {"UPLOADER_HOME": real_tmp, "UPLOADER_COOKIE": env_cookie}):
                spec = importlib.util.spec_from_file_location("mw_uploader_login_test", script)
                module = importlib.util.module_from_spec(spec)
                assert spec.loader is not None
                spec.loader.exec_module(module)
                self.assertEqual(os.path.normpath(str(module.BASE)), os.path.normpath(real_tmp))
                self.assertEqual(os.path.normpath(str(module.PROFILE)), os.path.normpath(os.path.join(real_tmp, "edge-profile")))
                self.assertEqual(os.path.normpath(str(module.STATUS)), os.path.normpath(os.path.join(real_tmp, "login_status.txt")))
                self.assertEqual(module.configured_cookie_file([]), env_cookie)
                self.assertEqual(module.configured_cookie_file(["--cookie-file", "C:\\a.txt"]), "C:\\a.txt")
                module.log("WAITING_LOGIN")
                self.assertEqual(module.STATUS.read_text(encoding="utf-8"), "WAITING_LOGIN")
            with patch.dict(os.environ, {"UPLOADER_HOME": real_tmp}, clear=False):
                os.environ.pop("UPLOADER_COOKIE", None)
                self.assertEqual(
                    os.path.normpath(module.configured_cookie_file([])),
                    os.path.normpath(os.path.join(tmp, "from_config.txt")),
                )

    def test_real_history_json_not_polluted_by_tests(self):
        """真实 data/history.json 必须保留完整历史歌名，不得被单测覆盖。"""
        path = os.path.join(AppPaths().root, "data", "history.json")
        with open(path, "r", encoding="utf-8") as fh:
            titles = json.load(fh).get("历史歌名") or []
        self.assertGreater(len(titles), 1000)
        self.assertEqual(len(titles), len(set(titles)))

    def test_history_has_daily_ledger_records(self):
        """data/history.json 必须包含按日账本「记录」，供 pipeline verify 校验。"""
        path = os.path.join(AppPaths().root, "data", "history.json")
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        records = data.get("记录") or {}
        self.assertGreaterEqual(len(records), 14)
        self.assertGreater(sum(len(v) for v in records.values()), 600)
        self.assertIn("2026-12-24", records)

    def test_creator_service_root_syncs_with_paths(self):
        """CreatorService.paths 更新后 root 必须同步，避免 worker 仍用旧根。"""
        from music_workbench.modules.creator.service import CreatorService
        svc = CreatorService(AppPaths())
        with tempfile.TemporaryDirectory(prefix="mw_croot_") as tmp:
            svc.paths = AppPaths(tmp)
            self.assertEqual(os.path.normpath(svc.root), os.path.normpath(os.path.abspath(tmp)))
            self.assertEqual(svc._login_cache["ts"], 0.0)
            self.assertTrue(os.path.isdir(os.path.join(tmp, "data", "creator")))

    def test_business_root_validation_rejects_bad_paths(self):
        from fastapi import HTTPException
        from music_workbench.api.routes.system import _validate_business_root, _validate_settings_paths
        with tempfile.TemporaryDirectory(prefix="mw_badroot_") as tmp:
            with self.assertRaises(HTTPException):
                _validate_business_root("")
            with self.assertRaises(HTTPException):
                _validate_business_root(os.path.join(tmp, "does_not_exist"))
            with self.assertRaises(HTTPException):
                _validate_business_root(os.path.join(PROJECT, "release", "MusicWorkbench"))
            self.assertEqual(
                os.path.normpath(_validate_business_root(tmp)),
                os.path.normpath(os.path.abspath(tmp)),
            )
            s = load_settings()
            s.modules["pipeline"].data_root = os.path.join(PROJECT, "data")
            with self.assertRaises(HTTPException):
                _validate_settings_paths(s)

    def test_bare_app_paths_reads_settings_root_from_isolated_appdata(self):
        """裸 AppPaths() 必须读用户配置 settings.root，而不是恰好探测到源码目录。"""
        with tempfile.TemporaryDirectory(prefix="mw_appdata_") as tmp:
            cfg_dir = os.path.join(tmp, "MusicWorkbench")
            biz_root = os.path.join(tmp, "bizroot")
            os.makedirs(cfg_dir, exist_ok=True)
            os.makedirs(biz_root, exist_ok=True)
            with open(os.path.join(cfg_dir, "settings.json"), "w", encoding="utf-8") as fh:
                json.dump({"root": biz_root, "modules": {}}, fh, ensure_ascii=False)
            code = (
                "import json; "
                "from music_workbench.config import AppPaths; "
                "print(json.dumps({'root': AppPaths().root}))"
            )
            env = os.environ.copy()
            env["APPDATA"] = tmp
            env["PYTHONPATH"] = os.path.join(PROJECT, "src")
            env.pop("MUSIC_WORKBENCH_ROOT", None)
            out = subprocess.check_output(
                [sys.executable, "-c", code], cwd=os.path.join(tmp, "elsewhere") if os.path.isdir(os.path.join(tmp, "elsewhere")) else tmp,
                env=env, text=True, encoding="utf-8"
            )
            self.assertEqual(os.path.normpath(json.loads(out.strip().splitlines()[-1])["root"]),
                             os.path.normpath(biz_root))

    def test_uploader_home_rejects_invalid_custom_data_root(self):
        paths = AppPaths()
        settings = load_settings()
        with tempfile.TemporaryDirectory(prefix="mw_uhome_") as tmp:
            settings.modules["uploader"].data_root = tmp
            with patch.object(uploader, "load_settings", return_value=settings):
                self.assertEqual(os.path.normpath(uploader._uploader_home(paths)), os.path.normpath(paths.uploader_data()))
                with open(os.path.join(tmp, "config.json"), "w", encoding="utf-8") as fh:
                    fh.write("{}")
                self.assertEqual(os.path.normpath(uploader._uploader_home(paths)), os.path.normpath(tmp))


if __name__ == "__main__":
    unittest.main(verbosity=2)
