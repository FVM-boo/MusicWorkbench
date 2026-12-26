# -*- coding: utf-8 -*-
"""创作模块单元测试：设置脱敏、定稿读取、查重、DeepSeek 写词（本地 mock）、预览编辑。"""
from __future__ import annotations

import http.server
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "src"))

from music_workbench.config import AppPaths  # noqa: E402
from music_workbench.modules.creator import worker  # noqa: E402
from music_workbench.modules.creator.service import CreatorService  # noqa: E402


class _MockDeepSeek(http.server.BaseHTTPRequestHandler):
    reply = {}
    calls: list = []

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        _MockDeepSeek.calls.append(body)
        payload = json.dumps({
            "choices": [{"message": {"content": json.dumps(_MockDeepSeek.reply, ensure_ascii=False)}}]
        }).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):  # noqa: D401
        pass


class CreatorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="mw_creator_test_")
        # 把真实定稿题库只读复制到临时业务根，保证测试全隔离、不读写真实数据
        os.makedirs(os.path.join(self.tmp, "data"), exist_ok=True)
        real_daily = os.path.join(AppPaths().data(), "daily_tracks.json")
        if os.path.isfile(real_daily):
            shutil.copy2(real_daily, os.path.join(self.tmp, "data", "daily_tracks.json"))
        self.svc = CreatorService(AppPaths(self.tmp))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_settings_mask_and_roundtrip(self):
        cfg = worker.save_settings(self.tmp, {"deepseek_api_key": "sk-PLACEHOLDER-KEY-EXAMPLE"})
        self.assertEqual(cfg["deepseek_api_key"], "sk-PLACEHOLDER-KEY-EXAMPLE")
        s = self.svc.get_settings()
        self.assertTrue(s["deepseek_api_key_set"])
        self.assertEqual(s["deepseek_api_key_masked"], "sk-PL****MPLE")
        self.assertNotIn("deepseek_api_key", s)
        # 空 key 不改动已存值
        self.svc.update_settings({"deepseek_api_key": "", "miaoxiang_model": "Sodance v3.0"})
        self.assertEqual(worker.load_settings(self.tmp)["deepseek_api_key"], "sk-PLACEHOLDER-KEY-EXAMPLE")
        self.assertEqual(self.svc.get_settings()["miaoxiang_model"], "Sodance v3.0")
        # AI 服务商自动识别（界面只显示 AI API + 服务商名）
        self.assertEqual(worker.detect_ai_provider("https://api.deepseek.com", "deepseek-chat"), "DeepSeek")
        self.assertEqual(worker.detect_ai_provider("https://api.moonshot.cn/v1", "kimi-k2"), "Kimi")
        self.assertEqual(worker.detect_ai_provider("https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen-plus"), "通义千问")
        self.assertEqual(worker.detect_ai_provider("http://127.0.0.1:8000/v1", "local-model"), "OpenAI 兼容")

    def test_daily_tracks_and_themes(self):
        root = worker.pipeline_root(AppPaths().root)
        daily = worker.load_daily_tracks(root)
        self.assertGreaterEqual(len(daily), 40)
        themes = {t["value"]: t["count"] for t in worker.daily_themes(daily)}
        self.assertEqual(themes["all"], len(daily))
        for value, matcher in worker.DAILY_THEME_RULES:
            expected = sum(1 for t in daily if matcher(t.get("type", "")))
            if expected:
                self.assertEqual(themes[value], expected)
            else:
                self.assertNotIn(value, themes)
        pure = worker.filter_daily_tracks(daily, "轻音乐")
        self.assertEqual(len(pure), themes.get("轻音乐", 0))
        self.assertTrue(all(t["pure_music"] for t in pure))
        if pure:
            self.assertIn("（纯音乐，无歌词）", pure[0]["lyrics"])
        self.assertIn("全自动创作", daily[0]["prompt"])

    def test_dedup_rules(self):
        root = worker.pipeline_root(AppPaths().root)
        ctx = worker.load_dedup_context(self.tmp, root)
        self.assertGreater(len(ctx["titles"]), 600)
        self.assertIn("心跳发烫", ctx["titles"])
        self.assertEqual(worker.title_conflict("毽子飞过墙", ctx, "off"), "")
        self.assertEqual(worker.title_conflict("毽子飞过墙", ctx, "standard"), "")
        self.assertIn("飞过", worker.title_conflict("毽子飞过墙", ctx, "strict"))
        # 历史精确同名在标准模式下拦截
        self.assertIn("重复", worker.title_conflict(ctx["titles"][0], ctx, "standard"))

    def test_compose_prompt(self):
        plan = worker.normalize_plan({
            "歌名": "扇面一开", "类型": "中文 Vocal 广场舞强拍·扇子舞", "人声": "中文女声·清亮亲切",
            "风格锚定": "社区广场扇子舞，强拍清晰", "歌词": "〔主歌1〕\n扇面一开 彩绸摇摆\n风从耳边 慢慢吹来\n左脚点地 右手抬起来\n〔副歌×2〕\n扇面一开 笑逐颜开\n一进一退 花样出来",
            "旋律": "短句上行", "乐器编排": "鼓组+竹笛", "节拍律动": "124 BPM 四四拍", "封面": "广场红扇 无文字无水印",
            "不要": "英文歌词", "纯音乐": False,
        }, "广场舞强拍", "女声")
        self.assertEqual(worker.validate_plan(plan), "")
        prompt = worker.compose_prompt(plan)
        self.assertIn("《扇面一开》", prompt)
        self.assertIn("【歌词（定稿，逐字演唱，不增删不改写）】", prompt)
        self.assertIn("扇面一开 彩绸摇摆", prompt)
        self.assertNotIn("Sway", prompt)
        pure = worker.normalize_plan({"歌名": "午后白汽", "纯音乐": True, "歌词": "（纯音乐，无歌词）"}, "轻音乐", "不限")
        self.assertTrue(pure["pure_music"])
        self.assertIn("全曲为纯音乐", worker.compose_prompt(pure))

    def test_ai_planning_with_mock_deepseek(self):
        _MockDeepSeek.reply = {
            "歌名": "扇面一开", "类型": "中文 Vocal 广场舞强拍·四四拍扇子舞", "人声": "中文女声·清亮亲切",
            "风格锚定": "社区广场扇子舞", "歌词": "〔主歌1〕\n扇面一开 彩绸摇摆\n风从耳边 慢慢吹来\n左脚点地 右手抬起来\n〔副歌×2〕\n扇面一开 笑逐颜开\n一进一退 花样出来\n左转一圈 彩扇排成排",
            "旋律": "短句上行", "乐器编排": "鼓组加竹笛", "节拍律动": "124 BPM 四四拍", "封面": "广场红扇 无文字无水印",
            "不要": "英文歌词、现成歌名", "纯音乐": False,
        }
        _MockDeepSeek.calls.clear()
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _MockDeepSeek)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            worker.save_settings(self.tmp, {
                "deepseek_base_url": f"http://127.0.0.1:{port}", "deepseek_api_key": "sk-test",
                "deepseek_model": "deepseek-chat",
            })
            batch = self.svc.create_batch({
                "count": 1, "voice": "女声", "theme": "广场舞强拍", "lyric_source": "ai",
                "mode": "formal", "model": "Sway v5.5", "dedup": "standard", "preview_first": True,
            })
            bid = batch["id"]
            path = os.path.join(worker.batches_dir(self.tmp), f"{bid}.json")
            data = json.load(open(path, encoding="utf-8"))
            data["status"] = "running"
            json.dump(data, open(path, "w", encoding="utf-8"), ensure_ascii=False)
            st = worker.BatchState(self.tmp, bid)
            worker.plan_tracks(st, data["config"])
            tr = st.data["tracks"][0]
            self.assertEqual(tr["title"], "扇面一开")
            self.assertEqual(tr["status"], "planned")
            self.assertIn("【歌词（定稿", tr["prompt"])
            self.assertGreater(len(_MockDeepSeek.calls), 0)
            # 预览编辑：改歌名与歌词后提示词同步更新
            self.svc._read = lambda b: json.load(open(os.path.join(worker.batches_dir(self.tmp), f"{b}.json"), encoding="utf-8"))
            data = json.load(open(path, encoding="utf-8"))
            data["status"] = "preview"
            json.dump(data, open(path, "w", encoding="utf-8"), ensure_ascii=False)
            updated = self.svc.update_track(bid, 1, {"title": "扇面摇红", "lyrics": "〔主歌1〕\n扇面摇红 彩绸摇摆\n风从耳边 慢慢吹来\n〔副歌×2〕\n扇面摇红 笑逐颜开\n一进一出 花样出来"})
            tr2 = updated["tracks"][0]
            self.assertEqual(tr2["title"], "扇面摇红")
            self.assertIn("《扇面摇红》", tr2["prompt"])
            self.assertIn("扇面摇红 彩绸摇摆", tr2["prompt"])
            self.assertNotIn("扇面一开", tr2["prompt"])
        finally:
            server.shutdown()

    def test_create_batch_validation(self):
        with self.assertRaises(ValueError):
            self.svc.create_batch({"count": 1, "theme": "广场舞强拍", "lyric_source": "ai", "mode": "formal"})
        with self.assertRaises(ValueError):
            self.svc.create_batch({"count": 50, "theme": "粤语儿歌", "lyric_source": "daily"})
        batch = self.svc.create_batch({"count": 2, "theme": "粤语儿歌", "lyric_source": "daily", "mode": "formal", "preview_first": True})
        self.assertEqual(batch["status"], "queued")
        self.assertEqual(len(batch["tracks"]), 2)
        self.assertEqual(batch["status_label"], "排队中")
        # 定稿曲库 + 指定 daily_ids 选曲
        daily = self.svc.list_daily_tracks()
        self.assertGreaterEqual(len(daily), 40)
        self.assertTrue(all("lyrics_chars" in t for t in daily))
        # 歌名从当前定稿数据动态取得，换题后不依赖任何固定曲目名
        by_id = {t["id"]: t["title"] for t in daily}
        picked_ids = ["T05", "T01", "T05", "T12"]
        unique_ids = ["T05", "T01", "T12"]
        picked = self.svc.create_batch({
            "count": 99, "theme": "全部定稿", "lyric_source": "daily", "mode": "formal",
            "preview_first": True, "daily_ids": picked_ids,
        })
        self.assertEqual(picked["display"], "、".join(f"{tid}《{by_id[tid]}》" for tid in unique_ids))
        self.assertEqual(picked["source_label"], f"T05《{by_id['T05']}》等 3 首")
        self.assertEqual(picked["config"]["daily_ids"], unique_ids)
        self.assertEqual(len(picked["tracks"]), 3)
        # 执行定稿取稿阶段：按所选顺序取对应定稿
        with open(os.path.join(worker.batches_dir(self.tmp), f"{picked['id']}.json"), encoding="utf-8") as fh:
            data = json.load(fh)
        data["status"] = "running"
        with open(os.path.join(worker.batches_dir(self.tmp), f"{picked['id']}.json"), "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False)
        st = worker.BatchState(self.tmp, picked["id"])
        worker.plan_tracks(st, data["config"])
        got = [(t["id"], t["source_track_id"], t["title"]) for t in st.data["tracks"]]
        self.assertEqual(got, [(f"T{i + 1:02d}", tid, by_id[tid]) for i, tid in enumerate(unique_ids)])
        with self.assertRaises(ValueError):
            self.svc.create_batch({"lyric_source": "daily", "theme": "all", "daily_ids": ["T__NOPE__"]})

    def test_lrc_enrich_from_raw_asset(self):
        batch = self.svc.create_batch({"count": 1, "theme": "广场舞强拍", "lyric_source": "daily", "mode": "formal"})
        bid = batch["id"]
        path = os.path.join(worker.batches_dir(self.tmp), f"{bid}.json")
        data = json.load(open(path, encoding="utf-8"))
        data["status"] = "done"
        tr = data["tracks"][0]
        tr.update({"status": "exported", "title": "测试歌", "duration": "02:00", "mp3_file": "测试歌.mp3",
                   "lrc": "", "lyric_file": "测试歌.txt", "cover_file": "", "exported_at": "2026-12-24 12:00:00"})
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False)
        raw_dir = os.path.join(worker.exports_dir(self.tmp), bid, "raw")
        os.makedirs(raw_dir, exist_ok=True)
        with open(os.path.join(raw_dir, "asset_T01.json"), "w", encoding="utf-8") as fh:
            json.dump({"user_work_info": {"LyricsDetail": {"Lrc": "[00:01.00]测试歌词\n[00:03.50]第二句"}}}, fh, ensure_ascii=False)
        got = self.svc.get_batch(bid)
        self.assertIn("[00:03.50]第二句", got["tracks"][0]["lrc"])
        self.assertIn("/creator-media/", got["tracks"][0]["audio_url"])

    def test_worker_script_resolution_frozen(self):
        """打包态需从 _internal/modules/creator 找到 worker.py，否则后台创作进程会直接退出。"""
        here = os.path.join(self.tmp, "_internal", "music_workbench", "modules", "creator")
        meipass = os.path.join(self.tmp, "_internal")
        exe = os.path.join(self.tmp, "MusicWorkbench.exe")
        target = os.path.join(meipass, "modules", "creator", "worker.py")
        candidates = CreatorService.worker_script_candidates(here, True, meipass, exe)
        self.assertIn(target, candidates)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8") as fh:
            fh.write("# worker\n")
        self.assertEqual(next((p for p in candidates if os.path.isfile(p)), ""), target)

    def test_available_models_merges_discovered_with_builtin(self):
        import time
        cache = os.path.join(worker.creator_dir(self.tmp), "models.json")
        os.makedirs(os.path.dirname(cache), exist_ok=True)
        with open(cache, "w", encoding="utf-8") as fh:
            json.dump({"models": ["Sway v6.0", "Sway v5.5", "自动"], "updated_at": time.time()}, fh, ensure_ascii=False)
        models = worker.available_models(self.tmp)
        self.assertEqual(models[0], "Sway v6.0")
        self.assertIn("Sodance v3.0", models)
        self.assertEqual(len(models), len(set(models)))

    def test_daily_reuse_ignores_history_dedup(self):
        """每日定稿来自人工题库，历史已生成过同名曲目仍应允许再次制作。

        必须把 MW_PIPELINE_ROOT 隔离到临时目录，绝不能污染真实 data/history.json。
        """
        from unittest.mock import patch
        with patch.dict(os.environ, {"MW_PIPELINE_ROOT": self.tmp}):
            pipeline = worker.pipeline_root(self.tmp)
            self.assertEqual(pipeline, self.tmp)
            os.makedirs(os.path.join(pipeline, "data"), exist_ok=True)
            with open(os.path.join(pipeline, "data", "daily_tracks.json"), "w", encoding="utf-8") as fh:
                json.dump({"每日曲目": [{
                    "id": "T01",
                    "类型": "中文 Vocal 广场舞强拍",
                    "音色": "中文女声",
                    "提示词": "《手绢生风》\n【定稿】\n手绢一甩风起啦",
                }]}, fh, ensure_ascii=False)
            with open(os.path.join(pipeline, "data", "history.json"), "w", encoding="utf-8") as fh:
                json.dump({"历史歌名": ["手绢生风"]}, fh, ensure_ascii=False)
            batch = self.svc.create_batch({
                "count": 1, "lyric_source": "daily", "daily_ids": ["T01"],
                "dedup": "standard", "preview_first": False,
            })
            st = worker.BatchState(self.tmp, batch["id"])
            worker.plan_tracks(st, batch["config"])
            self.assertEqual(st.data["tracks"][0]["status"], "planned")
            self.assertEqual(st.data["tracks"][0]["title"], "手绢生风")


    def _write_platform_fixture(self):
        """写入 4 首固定定稿（2 汽水 + 2 番茄），脱离真实数据。"""
        items = [
            ("T01", "中文 Vocal 广场舞强拍·四四拍手绢秧歌", "手绢生风"),
            ("T02", "中文 Vocal 广场舞强拍·四四拍毽子健身操", "毽子上墙头"),
            ("T03", "粤语 Vocal 温情流行慢板·四四拍归家亲情", "留碗热汤"),
            ("T04", "粤语 Vocal 市井轻快流行·四四拍茶餐厅下午茶", "菠萝油"),
        ]
        tracks = [{
            "id": tid, "类型": kind, "音色": "中文女声", "纯音乐": False,
            "提示词": f"全自动创作 {kind}，歌名《{title}》，风格锚定：原创。\n【歌词】测试\n",
            "平台": "qishui" if tid in ("T03", "T04") else "fanqie",
            "平台依据": "测试夹具",
        } for tid, kind, title in items]
        with open(os.path.join(self.tmp, "data", "daily_tracks.json"), "w", encoding="utf-8") as fh:
            json.dump({"每日数量": 4, "每日曲目": tracks}, fh, ensure_ascii=False)

    def test_daily_tracks_include_platform_and_filter_by_platform(self):
        """创作台定稿读取与筛选必须与定稿页三平台口径一致。"""
        from unittest.mock import patch
        self._write_platform_fixture()
        with patch.dict(os.environ, {"MW_PIPELINE_ROOT": self.tmp}):
            tracks = worker.load_daily_tracks(self.tmp)
            self.assertEqual(len(tracks), 4)
            self.assertEqual([t["platform"] for t in tracks], ["fanqie", "fanqie", "qishui", "qishui"])
            self.assertEqual([t["title"] for t in worker.filter_daily_tracks(tracks, "all", platform="qishui")],
                             ["留碗热汤", "菠萝油"])
            self.assertEqual(len(worker.filter_daily_tracks(tracks, "all", platform="fanqie")), 2)
            self.assertEqual(worker.filter_daily_tracks(tracks, "all", platform="tencent"), [])
            listed = self.svc.list_daily_tracks()
            self.assertEqual([t["platform"] for t in listed], [t["platform"] for t in tracks])
            opts = self.svc.options()
            self.assertEqual([p["value"] for p in opts["platforms"]],
                             ["all", "qishui", "fanqie", "tencent"])

    def test_create_batch_respects_platform_and_persists_it(self):
        from unittest.mock import patch
        self._write_platform_fixture()
        with patch.dict(os.environ, {"MW_PIPELINE_ROOT": self.tmp}):
            batch = self.svc.create_batch({
                "count": 2, "lyric_source": "daily", "platform": "qishui", "theme": "all",
                "dedup": "standard", "preview_first": False,
            })
            self.assertEqual(batch["config"]["platform"], "qishui")
            self.assertEqual([t["id"] for t in batch["config"]["source_tracks"]], ["T03", "T04"])
            st = worker.BatchState(self.tmp, batch["id"])
            worker.plan_tracks(st, batch["config"])
            self.assertEqual([t["title"] for t in st.data["tracks"]], ["留碗热汤", "菠萝油"])
            self.assertEqual({t["platform"] for t in st.data["tracks"]}, {"qishui"})
            with self.assertRaises(ValueError):
                self.svc.create_batch({
                    "count": 1, "lyric_source": "daily", "platform": "unknown", "theme": "all",
                })


    def test_ai_themes_cover_three_platforms_and_keep_legacy_values(self):
        """AI 写词路线主题覆盖三平台，且保留旧主题值兼容历史批次。"""
        from unittest.mock import patch
        legacy = {"广场舞强拍", "广场舞DJ", "怀旧质感原创", "复古港风粤语", "粤语儿歌",
                  "桂柳话方言", "轻音乐", "DJ伴奏纯音乐", "华语流行抒情", "随机混合"}
        values = {t["value"] for t in worker.AI_THEMES}
        self.assertTrue(legacy.issubset(values))
        self.assertEqual(set(worker.PLATFORM_HINTS), {"qishui", "fanqie", "tencent"})
        by_platform = self.svc.options()["ai_themes_by_platform"]
        self.assertEqual(set(by_platform), {"qishui", "fanqie", "tencent"})
        for pid in by_platform:
            self.assertGreaterEqual(len(by_platform[pid]), 4)
            self.assertTrue(all(t.get("platform") == pid for t in by_platform[pid]))
        for t in worker.AI_THEMES:
            self.assertIn(t.get("platform", ""), ("", "qishui", "fanqie", "tencent"))
            self.assertTrue(t.get("desc"))

    def test_ai_prompts_inject_platform_positioning(self):
        from unittest.mock import patch
        captured = []

        def fake_chat(cfg, messages, timeout=150.0):
            captured.append(messages[-1]["content"])
            return '{"歌名":"测试曲"}'

        with patch.object(worker, "deepseek_chat", side_effect=fake_chat):
            worker.deepseek_plan_track({}, "情绪流行前8秒副歌", "不限", 1, 1, [], [], [])
            worker.deepseek_plan_track({}, "都市情感流行", "不限", 1, 1, [], [], [])
        self.assertIn("汽水音乐", captured[0])
        self.assertIn("前 8 秒进副歌", captured[0])
        self.assertIn("腾讯系", captured[1])
        self.assertIn("QQ 音乐", captured[1])
        self.assertIn("汽水音乐", worker.build_direct_prompt("逆袭燃向", "不限"))
        self.assertIn("番茄音乐", worker.build_direct_prompt("广场舞强拍", "不限"))

    def test_daily_platform_ignores_legacy_theme(self):
        from unittest.mock import patch
        self._write_platform_fixture()
        with patch.dict(os.environ, {"MW_PIPELINE_ROOT": self.tmp}):
            batch = self.svc.create_batch({
                "count": 2, "lyric_source": "daily", "platform": "qishui",
                "theme": "广场舞强拍", "dedup": "standard", "preview_first": False,
            })
            # 旧主题不应与平台叠加过滤：汽水 2 首全部入选，不因 广场舞强拍 变为 0
            self.assertEqual([t["id"] for t in batch["config"]["source_tracks"]], ["T03", "T04"])
            batch["config"]["daily_ids"] = []
            st = worker.BatchState(self.tmp, batch["id"])
            worker.plan_tracks(st, batch["config"])
            self.assertEqual([t["title"] for t in st.data["tracks"]], ["留碗热汤", "菠萝油"])


    def test_session_capture_ignores_stale_assets_and_wait_rejects_old_sid(self):
        """首页水合/旧会话 /assets 轮询不得污染新会话 ID，防止逐首错位一首。"""
        from types import SimpleNamespace
        old_sid = "01a2ab6d-4c01-790f-818b-f0e6548786a3"
        new_sid = "01a2ab6e-c15d-7b0d-b64e-8134f7d454d8"
        br = object.__new__(worker.MiaoXiangBrowser)
        br._net_sid = ""
        br._sid_capture_enabled = False
        br.page = SimpleNamespace(url="https://music.douyin.com/studio", evaluate=lambda _: "https://music.douyin.com/studio")
        br.state = SimpleNamespace(check_cancel=lambda: None)

        resp = SimpleNamespace(
            url=f"https://music.douyin.com/music-agent/chat/session/assets?session_id={old_sid}&limit=50",
            request=SimpleNamespace(method="GET", post_data="", text=lambda: ""),
        )
        # 发送前：全部忽略
        br._on_response(resp)
        self.assertEqual(br._net_sid, "")
        # 发送后：/assets 轮询仍忽略（旧会话）
        br._sid_capture_enabled = True
        br._on_response(resp)
        self.assertEqual(br._net_sid, "")
        # 发送后：新会话创建响应被捕获
        br._on_response(SimpleNamespace(
            url="https://music.douyin.com/music-agent/chat/session/create",
            text=lambda: f'{{"session_id":"{new_sid}"}}',
            request=SimpleNamespace(method="POST", post_data=""),
        ))
        self.assertEqual(br._net_sid, new_sid)

        # 即使 URL 或 _net_sid 先出现旧会话，也必须等到新会话
        br._net_sid = old_sid
        br.page.url = f"https://music.douyin.com/studio?session_id={old_sid}"
        def flip_url(_):
            br.page.url = f"https://music.douyin.com/studio?session_id={new_sid}"
            return br.page.url
        br.page.evaluate = flip_url
        with unittest.mock.patch.object(worker.time, "sleep", lambda _: None):
            self.assertEqual(br._wait_session_id(timeout=2, exclude=old_sid), new_sid)


if __name__ == "__main__":
    unittest.main()