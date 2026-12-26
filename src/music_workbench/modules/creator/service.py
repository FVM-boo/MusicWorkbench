# -*- coding: utf-8 -*-
"""创作模块服务层：批次持久化、队列调度、控制信号、设置与报告。"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import urllib.parse
from datetime import datetime

from ...config import AppPaths
from ...core.process_env import child_env
from . import atomic_state, model_quota, worker

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
ACTIVE_STATES = ("queued", "running", "paused", "preview")
STATUS_LABELS = {
    "queued": "排队中",
    "running": "运行中",
    "paused": "已暂停",
    "preview": "待确认选题",
    "done": "已完成",
    "failed": "失败",
    "cancelled": "已取消",
}
TRACK_STATUS_LABELS = {
    "pending": "等待中",
    "planning": "写词中",
    "planned": "已写词",
    "submitting": "提交中",
    "generating": "妙响生成中",
    "exporting": "导出中",
    "exported": "已导出",
    "failed": "失败",
    "cancelled": "已取消",
}


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _atomic_write(path: str, data: dict) -> None:
    atomic_state.write_json(path, data)


class CreatorService:
    def __init__(self, paths: AppPaths):
        self._paths = paths
        self._stop = threading.Event()
        self._lock = threading.RLock()
        self._proc: subprocess.Popen | None = None
        self._proc_batch: str = ""
        self._proc_started: float = 0.0
        self._thread: threading.Thread | None = None
        self._login_cache: dict = {"ts": 0.0, "value": None}
        self._child_probe: dict = {"ts": 0.0, "ok": True}
        self._lrc_cache: dict[tuple[str, str], str] = {}
        self._ensure_dirs()

    @property
    def paths(self) -> AppPaths:
        return self._paths

    @paths.setter
    def paths(self, value: AppPaths) -> None:
        """运行期改根：同步服务根、清理与旧根绑定的缓存并建立新目录。"""
        self._paths = value
        self._login_cache = {"ts": 0.0, "value": None}
        self._lrc_cache.clear()
        self._ensure_dirs()

    @property
    def root(self) -> str:
        return self._paths.root

    @root.setter
    def root(self, value: str) -> None:
        from ...config import AppPaths
        self.paths = AppPaths(value)

    # ---- dirs ----
    def _ensure_dirs(self) -> None:
        for d in (worker.creator_dir(self.root), worker.batches_dir(self.root),
                  worker.control_dir(self.root), worker.exports_dir(self.root)):
            os.makedirs(d, exist_ok=True)

    def _batch_path(self, bid: str) -> str:
        if not bid or any(c not in "0123456789abcdefghijklmnopqrstuvwxyz_-" for c in bid):
            raise ValueError("非法批次 ID")
        return os.path.join(worker.batches_dir(self.root), f"{bid}.json")

    # ---- dispatcher ----
    def start(self) -> None:
        self._recover_stale()
        atomic_state.cleanup_stale_tmps(worker.batches_dir(self.root))
        self._thread = threading.Thread(target=self._loop, name="creator-dispatcher", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            if self._proc and self._proc.poll() is None:
                try:
                    self._proc.terminate()
                except Exception:  # noqa: BLE001
                    pass

    def _recover_stale(self) -> None:
        """上次异常退出遗留的 running/queued（已有进程写入 running）标记为失败。"""
        for b in self._load_all():
            if b.get("status") == "running":
                b["status"] = "failed"
                b["status_text"] = "上次运行中断"
                b["error"] = "工作台重启或进程异常退出，任务已中断"
                b["stats"]["finished_ts"] = time.time()
                b["stats"]["current"] = 0
                b["stats"]["current_title"] = ""
                for tr in b.get("tracks") or []:
                    if tr.get("status") in ("planning", "submitting", "generating", "exporting"):
                        tr["status"] = "failed"
                        tr["status_text"] = "已中断"
                        tr["error"] = tr.get("error") or "工作台重启或进程异常退出"
                _atomic_write(self._batch_path(b["id"]), b)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:  # noqa: BLE001
                pass
            self._stop.wait(0.8)

    def tick(self) -> None:
        with self._lock:
            if self._proc is not None:
                rc = self._proc.poll()
                if rc is None:
                    # 停止时若工人迟迟未退出，超时强制回收
                    if self._proc_batch:
                        try:
                            b = self._read(self._proc_batch)
                        except Exception:  # noqa: BLE001
                            b = None
                        if b and b.get("status") in ("cancelled",) and time.time() - self._proc_started > 15:
                            try:
                                self._proc.terminate()
                            except Exception:  # noqa: BLE001
                                pass
                    return
                bid = self._proc_batch
                self._proc = None
                self._proc_batch = ""
                if bid:
                    try:
                        b = self._read(bid)
                        if b and b.get("status") in ("queued", "running", "paused", "preview"):
                            b["status"] = "failed"
                            b["status_text"] = "异常退出"
                            b["error"] = f"创作进程异常退出（退出码 {rc}），请查看日志"
                            b["stats"]["finished_ts"] = time.time()
                            b["stats"]["current"] = 0
                            _atomic_write(self._batch_path(bid), b)
                        if b and any(t.get("status") == "exported" for t in (b.get("tracks") or [])):
                            self.sync_batch_to_library(bid)
                    except Exception:  # noqa: BLE001
                        pass
            # 找最早的排队任务
            queued = [b for b in self._load_all() if b.get("status") == "queued"]
            if not queued:
                return
            queued.sort(key=lambda b: b.get("created_ts") or 0)
            batch = queued[0]
            self._spawn(batch["id"])

    def sync_batch_to_library(self, batch_id: str, date: str | None = None) -> dict:
        """批次完成后按今日日期把已导出曲目同步到作品库（幂等）。"""
        from ...core import library_ops
        res = library_ops.sync_creator_batch_to_library(self.paths, self.root, batch_id, date=date)
        if res.get("added"):
            try:
                b = self._read(batch_id)
                b.setdefault("logs_tail", []).append(
                    f"[{_now()}] 已按 {res['date']} 同步 {len(res['added'])} 首到作品库（跳过 {res['skipped']} 首）"
                )
                _atomic_write(self._batch_path(batch_id), b)
            except Exception:  # noqa: BLE001
                pass
        return res

    def _worker_python(self) -> str:
        candidates = [self.paths.python_exe()]
        try:
            from ...config import load_settings
            cfg = load_settings()
            if cfg.runtime.python:
                candidates.insert(0, cfg.runtime.python)
        except Exception:  # noqa: BLE001
            pass
        candidates.append(sys.executable)
        for exe in candidates:
            if exe and os.path.isfile(exe):
                return exe
        return sys.executable

    def _probe_child_process(self, force: bool = False) -> bool:
        """极轻量子进程能力自检：成功结果缓存 60 秒，失败时下次立即复检。"""
        now = time.time()
        if not force and self._child_probe["ok"] and now - self._child_probe["ts"] < 60:
            return True
        try:
            proc = subprocess.run(
                [self._worker_python(), "-c", "print(1)"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                timeout=5, creationflags=CREATE_NO_WINDOW,
                env=child_env({"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}),
            )
            ok = proc.returncode == 0 and (proc.stdout or b"").strip() == b"1"
        except Exception:  # noqa: BLE001
            ok = False
        self._child_probe = {"ts": now, "ok": ok}
        return ok

    @staticmethod
    def worker_script_candidates(here: str, frozen: bool = False,
                                 meipass: str = "", exe: str = "") -> list[str]:
        """创作工人脚本候选路径：源码态取同目录，打包态取 _internal/modules/creator。"""
        candidates = [os.path.join(here, "worker.py")]
        if frozen:
            if meipass:
                candidates.append(os.path.join(meipass, "modules", "creator", "worker.py"))
            if exe:
                candidates.append(os.path.join(os.path.dirname(exe), "_internal",
                                               "modules", "creator", "worker.py"))
        return [p for p in candidates if p]

    def _worker_script(self) -> str:
        candidates = self.worker_script_candidates(
            os.path.dirname(os.path.abspath(__file__)),
            frozen=bool(getattr(sys, "frozen", False)),
            meipass=str(getattr(sys, "_MEIPASS", "") or ""),
            exe=sys.executable,
        )
        return next((p for p in candidates if os.path.isfile(p)), "")

    def _model_quota_fields(self, models: list[str]) -> dict:
        quota = model_quota.load_quota(self.root)
        return {
            "model_options": model_quota.annotated_options(self.root, models),
            "exhausted_models": list(quota["exhausted"].keys()),
            "quota_date": quota["date"],
            "auto_switch_model": bool(worker.load_settings(self.root).get("auto_switch_model", True)),
        }

    def discover_models(self, force: bool = False) -> dict:
        """通过便携 Python 子进程运行模型发现（EXE 主进程不含 playwright）。"""
        script = self._worker_script()
        if not script:
            models = worker.available_models(self.root)
            return {"models": models, "source": "builtin", "auto_switched": False,
                    **self._model_quota_fields(models)}
        cmd = [self._worker_python(), script, "--models", "--root", self.root]
        if force:
            cmd.append("--force")
        try:
            proc = subprocess.run(
                cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=90, creationflags=CREATE_NO_WINDOW,
                env=child_env({
                    "PYTHONUTF8": "1",
                    "PYTHONIOENCODING": "utf-8",
                    "MW_PIPELINE_ROOT": worker.pipeline_root(self.root),
                }),
            )
            for line in (proc.stdout or "").splitlines():
                if line.startswith("MODELS_JSON:"):
                    res = json.loads(line[len("MODELS_JSON:"):])
                    res.update(self._model_quota_fields(res.get("models") or []))
                    return res
            raise RuntimeError((proc.stderr or proc.stdout or "无输出").strip()[:200])
        except Exception as exc:  # noqa: BLE001
            cache = worker.cached_models(self.root)
            models = worker.available_models(self.root)
            return {
                "models": models,
                "updated_at": cache.get("updated_at", 0),
                "source": "cache" if cache.get("models") else "builtin",
                "auto_switched": False,
                "error": str(exc),
                **self._model_quota_fields(models),
            }

    def _spawn(self, bid: str) -> None:
        script = self._worker_script()
        if not script:
            raise FileNotFoundError("找不到创作工人脚本 worker.py")
        env = child_env({
            "PYTHONUTF8": "1",
            "PYTHONIOENCODING": "utf-8",
            "MW_PIPELINE_ROOT": worker.pipeline_root(self.root),
        })
        out_path = os.path.join(worker.batches_dir(self.root), f"{bid}.out.log")
        try:
            out = open(out_path, "a", encoding="utf-8")
        except OSError:
            out = subprocess.DEVNULL
        try:
            self._proc = subprocess.Popen(
                [self._worker_python(), script, "--root", self.root, "--batch", bid],
                cwd=self.root,
                env=env,
                stdout=out,
                stderr=subprocess.STDOUT,
                creationflags=CREATE_NO_WINDOW,
            )
        finally:
            try:
                if out is not subprocess.DEVNULL:
                    out.close()
            except Exception:  # noqa: BLE001
                pass
        self._proc_batch = bid
        self._proc_started = time.time()

    # ---- batches ----
    def _load_all(self) -> list[dict]:
        bdir = worker.batches_dir(self.root)
        items: list[dict] = []
        if not os.path.isdir(bdir):
            return items
        for name in os.listdir(bdir):
            if not name.endswith(".json"):
                continue
            data = atomic_state.read_json(os.path.join(bdir, name))
            if data and data.get("id"):
                items.append(data)
        items.sort(key=lambda b: b.get("created_ts") or 0, reverse=True)
        return items

    def _read(self, bid: str) -> dict:
        path = self._batch_path(bid)
        data = atomic_state.read_json(path)
        if data is None:
            raise FileNotFoundError(f"批次状态文件不存在或损坏：{path}")
        return data

    def _enrich(self, batch: dict) -> dict:
        b = json.loads(json.dumps(batch, ensure_ascii=False))
        bid = b.get("id", "")
        cfg = b.get("config") or {}
        stats = b.setdefault("stats", {})
        tracks = b.get("tracks") or []
        total = len(tracks)
        stats["total"] = total
        stats["planned"] = sum(1 for t in tracks if t.get("lyrics") or t.get("status") in ("planned", "submitting", "generating", "exporting", "exported"))
        stats["in_flight"] = sum(1 for t in tracks if t.get("status") in ("submitting", "generating", "exporting"))
        stats["exported"] = sum(1 for t in tracks if t.get("status") == "exported")
        stats["failed"] = sum(1 for t in tracks if t.get("status") == "failed")
        started = float(stats.get("started_ts") or 0)
        finished = float(stats.get("finished_ts") or 0)
        stats["elapsed"] = int((finished or time.time()) - started) if started else 0
        b["percent"] = int(round(stats["exported"] / total * 100)) if total else 0
        b["status_label"] = STATUS_LABELS.get(b.get("status", ""), b.get("status", ""))
        if cfg.get("lyric_source") == "daily":
            b["mode_label"] = "定稿直出"
            st = cfg.get("source_tracks") or []
            if not st:
                by_id = {t["id"]: t for t in worker.load_daily_tracks(worker.pipeline_root(self.root))}
                for tr in tracks:
                    sid = str(tr.get("source_track_id") or "")
                    m = worker.TITLE_RE.search(str(by_id.get(sid, {}).get("prompt") or ""))
                    title = str(tr.get("title") or (m.group(1).strip() if m else ""))
                    if sid or title:
                        st.append({"id": sid, "title": title})
                cfg["source_tracks"] = st
            if st:
                first = st[0]
                head = f"{first['id']}《{first['title'] or '未命名'}》" if first.get("id") else f"《{first['title'] or '未命名'}》"
                b["source_label"] = head if len(st) == 1 else f"{head}等 {len(st)} 首"
                if "《全部定稿》" in str(b.get("display") or ""):
                    b["display"] = b["source_label"] if len(st) == 1 else f"{head}等 {len(st)} 首定稿"
        else:
            b["mode_label"] = "妙响直出" if cfg.get("mode") == "direct" else "正式（AI 写词 + 妙响）"
        b["folder"] = os.path.join(worker.exports_dir(self.root), bid)
        b["pause_requested"] = os.path.isfile(self._flag_path(bid, "pause"))
        for tr in tracks:
            tr["status_label"] = TRACK_STATUS_LABELS.get(tr.get("status", ""), tr.get("status", ""))
            mp3 = tr.get("mp3_file") or ""
            cover = tr.get("cover_file") or ""
            tr["audio_url"] = f"/creator-media/{bid}/songs/{urllib.parse.quote(mp3)}" if mp3 and tr.get("status") == "exported" else ""
            tr["cover_url"] = f"/creator-media/{bid}/covers/{urllib.parse.quote(cover)}" if cover and tr.get("status") == "exported" else ""
            if tr.get("status") == "exported" and not tr.get("lrc"):
                key = (bid, str(tr.get("id") or ""))
                if key not in self._lrc_cache:
                    self._lrc_cache[key] = self._read_lrc_from_raw(bid, tr.get("id") or "")
                tr["lrc"] = self._lrc_cache[key]
        return b

    def _read_lrc_from_raw(self, bid: str, track_id: str) -> str:
        """从导出时的原始 asset JSON 中取平台逐字时间轴歌词（旧批次也兼容）。"""
        path = os.path.join(worker.exports_dir(self.root), bid, "raw", f"asset_{track_id}.json")
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            uwi = data.get("user_work_info") if isinstance(data, dict) else None
            for holder in (uwi, data):
                if isinstance(holder, dict):
                    detail = holder.get("LyricsDetail")
                    if isinstance(detail, dict) and detail.get("Lrc"):
                        return str(detail.get("Lrc") or "")
        except (OSError, json.JSONDecodeError):
            pass
        return ""

    def list_daily_tracks(self) -> list[dict]:
        """定稿曲库：返回每日定稿全部曲目（供创作台按曲选择）。"""
        items = []
        for t in worker.load_daily_tracks(worker.pipeline_root(self.root)):
            items.append({
                "id": t["id"], "title": t["title"], "type": t["type"], "voice": t["voice"],
                "pure_music": t["pure_music"],
                "lyrics_chars": len((t["lyrics"] or "").replace("\n", "").replace(" ", "")),
                "lyrics": t["lyrics"] or "",
                "platform": t.get("platform", ""),
                "platform_reason": t.get("platform_reason", ""),
            })
        return items

    # ---- public API ----
    def list_batches(self) -> list[dict]:
        items = []
        for b in self._load_all():
            enriched = self._enrich(b)
            # 列表轮询不返回大段提示词，日志只留末尾便于排查
            for tr in enriched.get("tracks") or []:
                tr.pop("prompt", None)
            enriched["logs_tail"] = (enriched.get("logs_tail") or [])[-80:]
            items.append(enriched)
        return items

    def get_batch(self, bid: str) -> dict:
        return self._enrich(self._read(bid))

    def options(self) -> dict:
        daily = worker.load_daily_tracks(worker.pipeline_root(self.root))
        cfg = worker.load_settings(self.root)
        models = worker.available_models(self.root)
        return {
            "models": models,
            **self._model_quota_fields(models),
            "ai_themes": worker.AI_THEMES,
            "ai_themes_by_platform": {
                pid: [t for t in worker.AI_THEMES if t.get("platform") == pid]
                for pid in worker.PLATFORM_IDS
            },
            "daily_themes": worker.daily_themes(daily),
            "daily_total": len(daily),
            "platforms": [
                {"value": pid, "label": label}
                for pid, label in (("all", "全部平台"), ("qishui", "汽水音乐"),
                                   ("fanqie", "番茄音乐"), ("tencent", "腾讯系"))
            ],
            "history_title_count": len(worker._load_history_titles(worker.pipeline_root(self.root))),
            "voices": worker.VOICES,
            "dedup_modes": worker.DEDUP_MODES,
            "lyric_sources": worker.LYRIC_SOURCES,
            "modes": worker.MODES,
            "defaults": {
                "count": 5,
                "voice": "不限",
                "lyric_source": "ai",
                "theme_ai": "广场舞强拍",
                "theme_daily": "all",
                "mode": "formal",
                "model": cfg.get("miaoxiang_model", "Sway v5.5"),
                "dedup": "standard",
                "preview_first": True,
            },
        }

    def status(self, force: bool = False) -> dict:
        now = time.time()
        if force or not self._login_cache["value"] or now - self._login_cache["ts"] > 25:
            self._login_cache["value"] = worker.check_qishui_login(self.root)
            self._login_cache["ts"] = now
        cfg = worker.load_settings(self.root)
        # 仅暴露前端所需字段；UserID / ShortID / Cookie / msToken 不进接口响应
        raw_qishui = self._login_cache["value"] or {}
        qishui = {
            "logged_in": bool(raw_qishui.get("logged_in")),
            "name": str(raw_qishui.get("name") or ""),
            "error": str(raw_qishui.get("error") or ""),
        }
        base_url = str(cfg.get("deepseek_base_url") or "https://api.deepseek.com")
        model = str(cfg.get("deepseek_model") or "deepseek-chat")
        return {
            "qishui": qishui,
            "deepseek": {
                "configured": bool(str(cfg.get("deepseek_api_key") or "").strip()),
                "masked_key": worker.mask_key(str(cfg.get("deepseek_api_key") or "")),
                "model": model,
                "base_url": base_url,
                "provider": worker.detect_ai_provider(base_url, model),
            },
            "miaoxiang_model": cfg.get("miaoxiang_model", "Sway v5.5"),
            "child_process_ok": self._probe_child_process(force=force),
        }

    def get_settings(self) -> dict:
        cfg = worker.load_settings(self.root)
        base_url = str(cfg.get("deepseek_base_url") or "https://api.deepseek.com")
        model = str(cfg.get("deepseek_model") or "deepseek-chat")
        return {
            "deepseek_base_url": base_url,
            "deepseek_model": model,
            "deepseek_api_key_set": bool(str(cfg.get("deepseek_api_key") or "").strip()),
            "deepseek_api_key_masked": worker.mask_key(str(cfg.get("deepseek_api_key") or "")),
            "ai_provider": worker.detect_ai_provider(base_url, model),
            "miaoxiang_model": cfg.get("miaoxiang_model", "Sway v5.5"),
            "auto_switch_model": bool(cfg.get("auto_switch_model", True)),
            "headless": bool(cfg.get("headless", True)),
            "gen_timeout_sec": int(cfg.get("gen_timeout_sec") or 900),
        }

    def update_settings(self, body: dict) -> dict:
        data: dict = {}
        if body.get("deepseek_base_url") is not None:
            url = str(body["deepseek_base_url"]).strip()
            if url and not url.startswith(("http://", "https://")):
                raise ValueError("AI 接口地址需以 http:// 或 https:// 开头")
            data["deepseek_base_url"] = url or "https://api.deepseek.com"
        if body.get("deepseek_model") is not None:
            data["deepseek_model"] = str(body["deepseek_model"]).strip() or "deepseek-chat"
        if body.get("miaoxiang_model") is not None:
            model = str(body["miaoxiang_model"]).strip()
            if model and model not in worker.available_models(self.root):
                raise ValueError("不支持的妙响模型")
            data["miaoxiang_model"] = model or "Sway v5.5"
        if body.get("auto_switch_model") is not None:
            data["auto_switch_model"] = bool(body["auto_switch_model"])
        if body.get("headless") is not None:
            data["headless"] = bool(body["headless"])
        if body.get("gen_timeout_sec") is not None:
            try:
                t = int(body["gen_timeout_sec"])
            except (TypeError, ValueError):
                raise ValueError("生成超时需为整数秒")
            if t < 120 or t > 3600:
                raise ValueError("生成超时范围 120-3600 秒")
            data["gen_timeout_sec"] = t
        key = body.get("deepseek_api_key")
        if key is not None and str(key).strip():
            k = str(key).strip()
            if k == "__clear__":
                data["deepseek_api_key"] = ""
            else:
                data["deepseek_api_key"] = k
        worker.save_settings(self.root, data)
        return self.get_settings()

    def create_batch(self, payload: dict) -> dict:
        cfg_worker = worker.load_settings(self.root)
        count = int(payload.get("count") or 5)
        source = str(payload.get("lyric_source") or "ai")
        mode = str(payload.get("mode") or "formal")
        voice = str(payload.get("voice") or "不限")
        theme = str(payload.get("theme") or "").strip()
        model = str(payload.get("model") or cfg_worker.get("miaoxiang_model") or "Sway v5.5")
        dedup = str(payload.get("dedup") or "standard")
        preview_first = bool(payload.get("preview_first", False))
        platform = str(payload.get("platform") or "").strip()
        if platform and platform != "all" and platform not in worker.PLATFORM_IDS:
            raise ValueError("平台仅支持 all / qishui / fanqie / tencent")

        if source not in ("daily", "ai"):
            raise ValueError("歌词来源仅支持 每日定稿 / AI 写词")
        if source == "ai":
            if count < 1 or count > 20:
                raise ValueError("AI 写词数量范围 1-20 首")
            if mode not in ("formal", "direct"):
                raise ValueError("未知模式")
            if mode == "formal" and not str(cfg_worker.get("deepseek_api_key") or "").strip():
                raise ValueError("AI 写词需要先配置 AI API Key，请点右上角「设置」填写")
            if not theme:
                raise ValueError("请选择主题类型")
            if theme not in worker.AI_THEME_MAP and len(theme) > 30:
                raise ValueError("主题过长")
        else:
            mode = "formal"
            all_daily = worker.load_daily_tracks(worker.pipeline_root(self.root))
            by_id = {t["id"]: t for t in all_daily}
            raw_ids = payload.get("daily_ids") or []
            daily_ids: list[str] = []
            for x in raw_ids:
                sid = str(x).strip()
                if sid and sid not in daily_ids:
                    daily_ids.append(sid)
            if daily_ids:
                missing = [i for i in daily_ids if i not in by_id]
                if missing:
                    raise ValueError("所选曲目不存在：" + "、".join(missing))
                if len(daily_ids) > 50:
                    raise ValueError("每日定稿数量范围 1-50 首")
                count = len(daily_ids)
                pool = [by_id[i] for i in daily_ids]
            else:
                if count < 1 or count > 50:
                    raise ValueError("每日定稿数量范围 1-50 首")
                # 定稿路线由平台分组，忽略旧主题避免叠加过滤
                pool = worker.filter_daily_tracks(
                    all_daily, "all" if platform and platform != "all" else (theme or "all"),
                    platform=platform,
                )
            if not pool:
                raise ValueError("所选定稿分组没有曲目")
            if not daily_ids and len(pool) < count:
                raise ValueError(f"该分组只有 {len(pool)} 首定稿，不足 {count} 首")
            pool = pool[:count]
        if voice not in worker.VOICES:
            voice = "不限"
        if model not in worker.available_models(self.root):
            raise ValueError("不支持的妙响模型")
        if dedup not in ("standard", "strict", "off"):
            raise ValueError("未知查重规则")

        # 批次显示名：明确标出对应的定稿曲目，避免只显示「全部定稿」看不出是哪一首
        source_tracks: list[dict] = []
        if source == "daily":
            for t in pool:
                m = worker.TITLE_RE.search(str(t.get("prompt") or ""))
                source_tracks.append({
                    "id": str(t.get("id") or ""),
                    "title": m.group(1).strip() if m else "",
                })
            if len(source_tracks) == 1:
                st = source_tracks[0]
                display = f"{st['id']}《{st['title'] or '未命名'}》"
            elif len(source_tracks) <= 3:
                display = "、".join(f"{s['id']}《{s['title'] or '未命名'}》" for s in source_tracks)
            else:
                first = source_tracks[0]
                display = f"{first['id']}《{first['title'] or '未命名'}》等 {len(source_tracks)} 首定稿"
        else:
            display = f"《{theme or '自定义'}》· {count} 首"

        created_ts = time.time()
        bid = datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid4_short()
        tracks = []
        for i in range(1, count + 1):
            tracks.append({
                "index": i, "id": f"T{i:02d}", "title": "", "type": "", "voice": "",
                "pure_music": False, "lyrics": "", "prompt": "", "source_track_id": "",
                "status": "pending", "status_text": "等待中", "stage": "", "error": "",
                "sid": "", "vid": "", "work_id": "", "duration": "", "duration_ms": "",
                "mp3_file": "", "cover_file": "", "lyric_file": "", "exported_at": "", "lrc": "",
            })
        batch = {
            "id": bid,
            "created_at": _now(),
            "created_ts": created_ts,
            "updated_at": _now(),
            "status": "queued",
            "status_text": "排队中",
            "error": "",
            "config": {
                "count": count, "voice": voice, "theme": theme, "platform": platform,
                "daily_ids": daily_ids if source == "daily" else [],
                "lyric_source": source, "mode": mode, "model": model,
                "dedup": dedup, "preview_first": preview_first,
                "source_tracks": source_tracks,
            },
            "display": display,
            "stats": {
                "total": count, "planned": 0, "in_flight": 0, "exported": 0, "failed": 0,
                "started_ts": 0, "finished_ts": 0, "elapsed": 0, "current": 0, "current_title": "",
            },
            "tracks": tracks,
            "logs_tail": [],
        }
        _atomic_write(self._batch_path(bid), batch)
        return self.get_batch(bid)

    def _flag_path(self, bid: str, name: str) -> str:
        return os.path.join(worker.control_dir(self.root), f"{bid}.{name}")

    def _set_flag(self, bid: str, name: str, on: bool) -> None:
        self._batch_path(bid)  # 校验 bid
        path = self._flag_path(bid, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if on:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("1\n")
        elif os.path.isfile(path):
            try:
                os.remove(path)
            except OSError:
                pass

    def pause(self, bid: str) -> dict:
        b = self._read(bid)
        if b.get("status") not in ("running", "queued"):
            raise ValueError("只有运行中的任务可以暂停")
        self._set_flag(bid, "pause", True)
        return {"ok": True, "paused": True}

    def resume(self, bid: str) -> dict:
        self._set_flag(bid, "pause", False)
        return {"ok": True, "paused": False}

    def stop(self, bid: str) -> dict:
        b = self._read(bid)
        if b.get("status") in ("done", "failed", "cancelled"):
            return {"ok": True}
        self._set_flag(bid, "cancel", True)
        self._set_flag(bid, "pause", False)
        if b.get("status") == "queued":
            b["status"] = "cancelled"
            b["status_text"] = "已取消"
            b["stats"]["finished_ts"] = time.time()
            _atomic_write(self._batch_path(bid), b)
        return {"ok": True}

    def confirm_preview(self, bid: str) -> dict:
        b = self._read(bid)
        if b.get("status") != "preview":
            raise ValueError("当前任务不在待确认选题状态")
        self._set_flag(bid, "confirm", True)
        return {"ok": True}

    def retry_batch(self, bid: str) -> dict:
        """复用原批次一键重试：保留已导出与已写词曲目，仅重排未导出曲目。"""
        path = self._batch_path(bid)
        with self._lock:
            b = self._read(bid)
            if b.get("status") not in ("failed", "done"):
                raise ValueError("仅失败或已结束且有未完成曲目的任务可以重试")
            tracks = b.get("tracks") or []
            restored = 0
            for tr in tracks:
                if tr.get("status") == "exported":
                    continue
                has_lyrics = bool(str(tr.get("lyrics") or "").strip() or str(tr.get("prompt") or "").strip())
                tr["status"] = "planned" if has_lyrics else "pending"
                tr["status_text"] = "已写词（待重试）" if has_lyrics else "等待中"
                tr["error"] = ""
                restored += 1
            if not restored:
                raise ValueError("全部曲目已导出，无需重试")
            b["status"] = "queued"
            b["status_text"] = "排队重试中"
            b["error"] = ""
            b["quota_limit"] = False
            b["await_model"] = None
            b["retryable"] = False
            b["summary"] = {}
            stats = b.setdefault("stats", {})
            stats["finished_ts"] = 0
            stats["current"] = 0
            stats["current_title"] = ""
            stats["failed"] = 0
            for flag in ("pause", "confirm", "cancel"):
                self._set_flag(bid, flag, False)
            b.setdefault("logs_tail", []).append(
                f"[{_now()}] 一键重试：恢复 {restored} 首待生成曲目（保留已写歌词与已导出成品）"
            )
            _atomic_write(path, b)
        return {"ok": True, "restored": restored, "batch": self.get_batch(bid)}

    def reset_model_quota(self, model: str | None = None) -> dict:
        """手动清除今日模型额度标注（额度恢复/次日重置）。"""
        quota = model_quota.clear_exhausted(self.root, model)
        return {"ok": True, "quota_date": quota["date"],
                "exhausted_models": list(quota["exhausted"].keys())}

    def switch_batch_model(self, bid: str, model: str, allow_exhausted: bool = False) -> dict:
        """运行中/待选模型任务手动切换妙响模型，下一首生效；待选模型时立即继续。"""
        path = self._batch_path(bid)
        model = str(model or "").strip()
        if not model or model not in worker.available_models(self.root):
            raise ValueError("不支持的妙响模型")
        if model != "自动" and not allow_exhausted and model_quota.is_exhausted(self.root, model):
            raise ValueError(f"{model} 今日额度已用完，请选择其他模型")
        with self._lock:
            b = self._read(bid)
            if b.get("status") not in ("queued", "running", "paused", "preview"):
                raise ValueError("仅进行中的任务可以切换模型")
            prev = str(b.get("active_model") or (b.get("config") or {}).get("model") or "")
            b["active_model"] = model
            b.setdefault("config", {})["model"] = model
            b.setdefault("model_switches", []).append({
                "from": prev, "to": model, "at": _now(),
                "reason": "用户手动选择", "auto": False,
            })
            was_awaiting = bool(b.get("await_model"))
            if was_awaiting:
                b["await_model"] = None
                b["status_text"] = "妙响生成中"
            b.setdefault("logs_tail", []).append(f"[{_now()}] 手动切换妙响模型：{prev} → {model}")
            _atomic_write(path, b)
            if was_awaiting:
                self._set_flag(bid, "confirm", True)
        return {"ok": True, "model": model, "batch": self.get_batch(bid)}

    def update_track(self, bid: str, index: int, body: dict) -> dict:
        b = self._read(bid)
        if b.get("status") != "preview":
            raise ValueError("仅待确认选题阶段可以修改曲目")
        for tr in b.get("tracks") or []:
            if tr.get("index") == int(index):
                if body.get("title") is not None:
                    title = str(body["title"]).strip().strip("《》")
                    if not title or len(title) > 20:
                        raise ValueError("歌名需为 1-20 个字")
                    tr["title"] = title
                    tr["prompt"] = _replace_title_in_prompt(tr.get("prompt") or "", title)
                if body.get("lyrics") is not None:
                    lyrics = str(body["lyrics"]).replace("\r\n", "\n").strip()
                    if not lyrics:
                        raise ValueError("歌词不能为空")
                    tr["lyrics"] = lyrics
                    tr["prompt"] = _replace_lyrics_in_prompt(tr.get("prompt") or "", lyrics)
                if body.get("prompt") is not None:
                    tr["prompt"] = str(body["prompt"])
                b["updated_at"] = _now()
                _atomic_write(self._batch_path(bid), b)
                return self.get_batch(bid)
        raise ValueError("曲目不存在")

    def delete_batch(self, bid: str) -> dict:
        b = self._read(bid)
        if b.get("status") in ("running", "paused", "preview"):
            raise ValueError("运行中的任务请先停止，再移除")
        if b.get("status") == "queued":
            self._set_flag(bid, "cancel", True)
        try:
            os.remove(self._batch_path(bid))
        except OSError:
            pass
        for suffix in (".log", ".out.log"):
            try:
                os.remove(os.path.join(worker.batches_dir(self.root), bid + suffix))
            except OSError:
                pass
        return {"ok": True}

    def clear_finished(self) -> dict:
        removed = 0
        for b in self._load_all():
            if b.get("status") in ("done", "failed", "cancelled"):
                try:
                    self.delete_batch(b["id"])
                    removed += 1
                except Exception:  # noqa: BLE001
                    pass
        return {"ok": True, "removed": removed}

    def export_report(self, bid: str) -> dict:
        b = self._read(bid)
        path = worker.write_report(self.root, self._enrich(b))
        # 同步写入批次记录中的更新报告
        return {"ok": True, "path": path}


def uuid4_short() -> str:
    import uuid
    return uuid.uuid4().hex[:4]


def _replace_title_in_prompt(prompt: str, title: str) -> str:
    if worker.TITLE_RE.search(prompt):
        return worker.TITLE_RE.sub(f"《{title}》", prompt, count=1)
    return f"歌名《{title}》\n" + prompt


def _replace_lyrics_in_prompt(prompt: str, lyrics: str) -> str:
    m = worker.LYRIC_BLOCK_RE.search(prompt)
    if not m:
        return prompt
    start = m.start(1)
    end = m.end(1)
    return prompt[:start] + "\n" + lyrics + "\n" + prompt[end:].lstrip("\n")