# -*- coding: utf-8 -*-
"""创作模块后台工人：DeepSeek 写词 / 每日定稿读取 → 妙响 Agent 生成 → 自动导出。

独立脚本，可由 runtime/python（自带 playwright）直接执行：
    python worker.py --root <业务根> --batch <批次ID>

只依赖标准库 + playwright（仅在真正生成歌曲时导入）。批次进度全部落盘到
``<root>/data/creator/batches/<id>.json``，工作台重启后仍可查看；控制信号用
``<root>/data/creator/control/<id>.{pause,confirm,cancel}`` 旗标文件协作。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime

# 跨进程安全的批次状态读写（包内相对导入；独立脚本同目录直接导入）
# 随包便携 Python 通过 python313._pth 以隔离模式运行，sys.path 不含脚本所在目录，
# 因此独立脚本必须先把自身目录加入 sys.path，否则导入同目录模块会报 ModuleNotFoundError。
_WORKER_DIR = os.path.dirname(os.path.abspath(__file__))
if _WORKER_DIR not in sys.path:
    sys.path.insert(0, _WORKER_DIR)
try:
    from . import atomic_state, model_quota
except ImportError:  # pragma: no cover - 独立脚本无包上下文
    import atomic_state, model_quota

# 定稿三平台分类读取（工作台内运行时可精确兜底未分类曲目；独立脚本仅用文件字段）
try:
    from music_workbench.core.daily_platforms import classify_track as _classify_daily_track
except Exception:  # pragma: no cover - 独立脚本无包上下文时降级
    _classify_daily_track = None

PLATFORM_IDS = ("qishui", "fanqie", "tencent")


def _track_platform(raw: dict) -> str:
    pid = str(raw.get("平台") or "").strip()
    if pid in PLATFORM_IDS:
        return pid
    if _classify_daily_track:
        return _classify_daily_track(raw)["platform"]
    return "fanqie"


# --------------------------------------------------------------------------- #
# 常量与默认配置
# --------------------------------------------------------------------------- #
MIAOXIANG_MODELS = [
    "Sway v5.5",
    "Sodance v3.0",
    "MiniMax v2.6",
    "TemPolor v4.1a",
    "音潮 v3.0",
    "SeedMusic v1.0 preview",
    "TemPolor v4.0",
    "自动",
]
PLATFORM_HINTS = {
    "qishui": "汽水音乐：通勤戴耳机、下班开车、刷抖音顺手进来听歌；情绪流行、粤语 / 两广口语情绪歌、前 8 秒进副歌的抓耳旋律；遗憾爆发、自我觉醒、逆袭燃向；20 首日更上限",
    "fanqie": "番茄音乐：跳广场舞、在家外放、看番短剧顺带听歌；广场舞强拍、怀旧质感原创、方言歌、原创 DJ 伴奏版、轻音乐、儿歌；粤语、桂柳话、强节奏四四拍；40 首",
    "tencent": "腾讯系：QQ 音乐 / 酷我 / 酷狗主动搜歌、细听编曲、追专辑，及长途司机、干活外放、爱跟唱的人；QQ 音乐重制作质感与编曲层次，酷我 / 酷狗重副歌直白、旋律好记；40 首",
}

# AI 写词路线主题：保留全部旧 value 兼容历史批次，并按三平台定位扩展
AI_THEMES = [
    # 汽水音乐
    {"value": "情绪流行前8秒副歌", "label": "情绪流行（前8秒副歌）", "platform": "qishui",
     "desc": "汽水情绪流行，前 8 秒进副歌的抓耳旋律，通勤戴耳机、下班开车与顺手听歌适配，副歌情绪集中爆发"},
    {"value": "粤语两广口语情绪歌", "label": "粤语 / 两广口语情绪歌", "platform": "qishui",
     "desc": "粤语或两广口语情绪歌，用粤语口语字与两广生活语感演唱，情绪直给、副歌抓耳，不唱成普通话播音腔"},
    {"value": "遗憾爆发自我觉醒", "label": "遗憾爆发 · 自我觉醒", "platform": "qishui",
     "desc": "汽水情绪流行：遗憾爆发、自我觉醒主题，前 8 秒进副歌，情绪层层推高，适合耳机单曲循环"},
    {"value": "逆袭燃向", "label": "逆袭燃向", "platform": "qishui",
     "desc": "汽水逆袭燃向情绪歌，前 8 秒抓耳进副歌，鼓点推进、副歌有力量，下班开车与通勤场景适配"},
    # 番茄音乐（原主题全部保留）
    {"value": "广场舞强拍", "label": "广场舞强拍", "platform": "fanqie",
     "desc": "中文普通话广场舞强拍·四四拍，踏步与口令清晰，中老年跟跳友好，强拍鼓点、外放耐听"},
    {"value": "广场舞DJ", "label": "广场舞DJ", "platform": "fanqie",
     "desc": "中文广场舞 DJ 舞曲，电子音色+强拍低鼓，适合户外大音响集体跳"},
    {"value": "怀旧质感原创", "label": "怀旧质感原创", "platform": "fanqie",
     "desc": "怀旧质感原创歌曲，复古市井/城市民谣/老物件记忆，普通话，有年代温度"},
    {"value": "复古港风粤语", "label": "复古港风粤语", "platform": "fanqie",
     "desc": "复古港风粤语流行或舞曲，用粤语口语字演唱，市井烟火气"},
    {"value": "粤语儿歌", "label": "粤语儿歌", "platform": "fanqie",
     "desc": "粤语儿歌，童声自然不捏嗓，浅白上口，生活认知或游戏互动"},
    {"value": "桂柳话方言", "label": "桂柳话方言", "platform": "fanqie",
     "desc": "桂柳话（西南官话）市井流行/轻快舞曲，自然使用桂柳方言词与语气"},
    {"value": "轻音乐", "label": "轻音乐（纯音乐）", "platform": "fanqie",
     "desc": "纯音乐轻音乐，全曲无人声，钢琴/木吉他/弦乐等，安静耐听、留白充足"},
    {"value": "DJ伴奏纯音乐", "label": "DJ伴奏（纯音乐）", "platform": "fanqie",
     "desc": "纯音乐 DJ 伴奏版，四四拍强拍稳定、节奏清晰，全曲无人声"},
    # 腾讯系
    {"value": "都市情感流行", "label": "都市情感流行", "platform": "tencent",
     "desc": "QQ 音乐都市情感流行，重制作质感与编曲层次，主歌叙事细腻、副歌旋律好记耐跟唱"},
    {"value": "R&B律动", "label": "R&B 律动", "platform": "tencent",
     "desc": "华语 R&B 律动，切分节奏与和声层次细腻，适合主动搜歌细听与长途驾驶"},
    {"value": "国风品质抒情", "label": "国风品质抒情", "platform": "tencent",
     "desc": "国风品质抒情大歌，编曲层次丰富、旋律耐听，适合追专辑与细听编曲"},
    {"value": "网络伤感流行", "label": "网络伤感流行", "platform": "tencent",
     "desc": "酷我 / 酷狗网络情歌与伤感流行，副歌直白、旋律好记，干活外放与跟唱友好"},
    {"value": "酷我酷狗DJ版", "label": "酷我酷狗 DJ 版", "platform": "tencent",
     "desc": "酷我 / 酷狗 DJ 改编版，副歌直白好记、鼓点清晰，长途司机与外放场景适配"},
    # 兼容旧主题与随机混合
    {"value": "华语流行抒情", "label": "华语流行抒情", "platform": "tencent",
     "desc": "普通话华语流行抒情，主歌细腻、副歌抓耳，适合单曲循环"},
    {"value": "随机混合", "label": "随机混合", "platform": "",
     "desc": "从汽水情绪流行、番茄广场舞/怀旧/方言/轻音乐/儿歌/DJ伴奏、腾讯都市情感/R&B/国风/网络伤感中随机搭配"},
]
AI_THEME_MAP = {t["value"]: t for t in AI_THEMES}

DAILY_THEME_RULES = [
    ("广场舞强拍", lambda t: "广场舞强拍" in t),
    ("怀旧质感原创", lambda t: "怀旧质感" in t),
    ("DJ伴奏纯音乐", lambda t: "DJ" in t and ("伴奏" in t or "纯器乐" in t)),
    ("轻音乐", lambda t: "轻音乐" in t),
    ("粤语儿歌", lambda t: "粤语" in t and "儿歌" in t),
    ("桂柳话", lambda t: "桂柳话" in t),
    ("粤语", lambda t: "粤语" in t),
]

VOICES = ["不限", "男声", "女声"]
DEDUP_MODES = [
    {"value": "standard", "label": "标准"},
    {"value": "strict", "label": "严格"},
    {"value": "off", "label": "关闭"},
]
LYRIC_SOURCES = [
    {"value": "daily", "label": "每日定稿"},
    {"value": "ai", "label": "AI 写词（AI API）"},
]
MODES = [
    {"value": "formal", "label": "正式（AI 写词 + 妙响）"},
    {"value": "direct", "label": "妙响直出（自行写词）"},
]

AI_PROVIDER_RULES = [
    ("DeepSeek", ("deepseek",)),
    ("OpenAI", ("openai.com", "api.openai")),
    ("Kimi", ("moonshot", "kimi")),
    ("通义千问", ("dashscope", "qwen", "aliyuncs")),
    ("智谱", ("bigmodel", "glm")),
    ("豆包", ("volcengine", "ark.cn", "doubao")),
    ("硅基流动", ("siliconflow",)),
    ("MiniMax", ("minimax",)),
    ("OpenRouter", ("openrouter",)),
    ("Gemini", ("generativelanguage", "gemini")),
]


def detect_ai_provider(base_url: str, model: str) -> str:
    """按接口地址与模型名自动识别 AI 服务商（仅用于界面展示）。"""
    text = f"{base_url or ''} {model or ''}".lower()
    for name, keywords in AI_PROVIDER_RULES:
        if any(k in text for k in keywords):
            return name
    return "OpenAI 兼容"

DEFAULT_SETTINGS = {
    "deepseek_base_url": "https://api.deepseek.com",
    "deepseek_api_key": "",
    "deepseek_model": "deepseek-chat",
    "miaoxiang_model": "Sway v5.5",
    "auto_switch_model": True,
    "headless": True,
    "gen_timeout_sec": 900,
    "poll_interval_sec": 6,
}

TITLE_RE = re.compile(r"《([^《》\r\n]+)》")
LYRIC_BLOCK_RE = re.compile(r"【[^】]*定稿[^】]*】([\s\S]*?)(?=【[^】]*】|$)")
# 业务根由统一配置/路径解析给出，不再保留外部项目兜底
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0"
)


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# --------------------------------------------------------------------------- #
# 设置 / 路径
# --------------------------------------------------------------------------- #
def creator_dir(root: str) -> str:
    return os.path.join(root, "data", "creator")


def batches_dir(root: str) -> str:
    return os.path.join(creator_dir(root), "batches")


def control_dir(root: str) -> str:
    return os.path.join(creator_dir(root), "control")


def exports_dir(root: str) -> str:
    return os.path.join(root, "exports", "creator")


def settings_path(root: str) -> str:
    return os.path.join(creator_dir(root), "settings.json")


MODELS_CACHE_TTL = 6 * 3600


def models_cache_path(root: str) -> str:
    return os.path.join(creator_dir(root), "models.json")


def cached_models(root: str) -> dict:
    """读取已发现的妙响模型缓存；无缓存时返回空。"""
    try:
        with open(models_cache_path(root), "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict) and isinstance(data.get("models"), list):
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return {"models": [], "updated_at": 0, "source": "builtin"}


def available_models(root: str) -> list[str]:
    """内置模型 + 官方最新发现的模型（去重，保持官方顺序优先）。"""
    discovered = [str(m).strip() for m in cached_models(root).get("models") or [] if str(m).strip()]
    merged = list(dict.fromkeys(discovered + list(MIAOXIANG_MODELS)))
    return merged


def fetch_model_options(root: str, force: bool = False, timeout: float = 45.0) -> dict:
    """从妙响创作页实时读取当前可选模型，自动更新缓存与失效默认模型。

    官方调整模型列表时无需改代码：发现的新模型自动进入下拉框，已下线的默认模型自动切换。
    """
    cache = cached_models(root)
    age = time.time() - float(cache.get("updated_at") or 0)
    if not force and cache.get("models") and age < MODELS_CACHE_TTL:
        return {**cache, "source": "cache", "auto_switched": False}
    state_file = qishui_state_path(root)
    if not os.path.isfile(state_file):
        return {"models": available_models(root), "updated_at": cache.get("updated_at", 0),
                "source": "builtin", "auto_switched": False, "error": "未找到汽水登录态"}
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:  # noqa: BLE001
        return {"models": available_models(root), "updated_at": cache.get("updated_at", 0),
                "source": "builtin", "auto_switched": False, "error": str(exc)}

    browser = ctx = pw = None
    try:
        pw = sync_playwright().start()
        browser = pw.chromium.launch(
            channel="msedge", headless=True,
            args=["--no-sandbox", "--disable-blink-features=AutomationControlled", "--mute-audio"],
        )
        ctx = browser.new_context(
            storage_state=state_file, viewport={"width": 1440, "height": 900},
            locale="zh-CN", user_agent=USER_AGENT,
        )
        page = ctx.new_page()
        page.goto("https://music.douyin.com/studio", wait_until="domcontentloaded", timeout=60000)
        deadline = time.time() + min(timeout, 40)
        while time.time() < deadline:
            if page.evaluate("() => [...document.querySelectorAll('.ProseMirror')].filter(e=>e.offsetParent!==null).length>0"):
                break
            time.sleep(0.8)
        time.sleep(1.5)
        clicked = page.evaluate("""() => {
          const el = [...document.querySelectorAll('.ProseMirror')].filter(e=>e.offsetParent!==null)
            .sort((a,b)=>b.getBoundingClientRect().width-a.getBoundingClientRect().width)[0];
          if (!el) return false;
          let p = el; for (let i=0;i<5;i++) p = p.parentElement;
          const tools = [...p.querySelectorAll('button')].filter(b => (b.className||'').toString().includes('toolButton'));
          if (tools.length < 2) return false;
          tools[1].click(); return true;
        }""")
        if not clicked:
            raise RuntimeError("未找到模型选择入口")
        time.sleep(0.8)
        page.evaluate("""() => {
          const sw = document.querySelector('[class*=autoSwitch] input[role=switch], [class*=autoSwitch] [role=switch]');
          if (sw && sw.checked) sw.click();
        }""")
        time.sleep(0.8)
        names = page.evaluate("""() => {
          const out = [];
          document.querySelectorAll('[class*=modelName]').forEach(e => {
            if (e.offsetParent === null || e.children.length) return;
            const t = (e.textContent || '').trim();
            if (t && t.length < 60) out.push(t);
          });
          return [...new Set(out)];
        }""")
        names = [str(n).strip() for n in names if str(n).strip()]
        if not names:
            raise RuntimeError("未读取到平台模型选项")
        models = list(dict.fromkeys(names + [m for m in MIAOXIANG_MODELS if m != "自动"])) + ["自动"]
        updated = time.time()
        os.makedirs(creator_dir(root), exist_ok=True)
        cache_path = models_cache_path(root)
        atomic_state.write_json(cache_path, {
            "models": models, "platform_models": names, "updated_at": updated,
        }, raise_on_error=False)

        # 官方下线当前默认模型时自动切换到平台最新可选模型
        cfg = load_settings(root)
        auto_switched = False
        current = str(cfg.get("miaoxiang_model") or "")
        if current and current not in models:
            save_settings(root, {"miaoxiang_model": names[0]})
            auto_switched = True
        return {"models": models, "platform_models": names, "updated_at": updated,
                "source": "platform", "auto_switched": auto_switched}
    except Exception as exc:  # noqa: BLE001
        return {"models": available_models(root), "updated_at": cache.get("updated_at", 0),
                "source": "cache" if cache.get("models") else "builtin",
                "auto_switched": False, "error": str(exc)}
    finally:
        for obj in (ctx, browser):
            try:
                if obj:
                    obj.close()
            except Exception:  # noqa: BLE001
                pass
        try:
            if pw:
                pw.stop()
        except Exception:  # noqa: BLE001
            pass


def qishui_state_path(root: str) -> str:
    return os.path.join(root, "data", "auth", "qishui", "state.json")


def pipeline_root(root: str) -> str:
    """读取工作台统一配置里的 pipeline 数据根；未配置时优先尊重传入的 root。

    显式 MW_PIPELINE_ROOT 与已配置的 pipeline.data_root 优先；两者均未设置时，
    调用方（如 CreatorService._spawn）传入的业务根必须生效，绝不再绕过它去
    探测真实业务根，否则测试/临时根会被静默写到真实业务根。
    """
    env = os.environ.get("MW_PIPELINE_ROOT", "").strip()
    if env and os.path.isdir(env):
        return os.path.abspath(env)
    try:
        from ...config import load_settings
        settings = load_settings()
        module = settings.modules.get("pipeline")
        dr = str((module.data_root if module else "") or "").strip()
        if dr and os.path.isdir(dr):
            from ..pipeline.config import _looks_like_root
            if _looks_like_root(dr):
                return os.path.abspath(dr)
    except (ImportError, OSError, AttributeError):
        pass
    if root and os.path.isdir(root):
        return os.path.abspath(root)
    try:
        from ...config import resolve_root
        return resolve_root()
    except ImportError:
        return root


def load_settings(root: str) -> dict:
    cfg = dict(DEFAULT_SETTINGS)
    path = settings_path(root)
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            for k in DEFAULT_SETTINGS:
                if k in data:
                    cfg[k] = data[k]
    except (OSError, json.JSONDecodeError):
        pass
    return cfg


def save_settings(root: str, data: dict) -> dict:
    cfg = load_settings(root)
    for k in DEFAULT_SETTINGS:
        if k in data and data[k] is not None:
            cfg[k] = data[k]
    os.makedirs(creator_dir(root), exist_ok=True)
    atomic_state.write_json(settings_path(root), cfg, raise_on_error=False)
    return cfg


def mask_key(key: str) -> str:
    key = (key or "").strip()
    if not key:
        return ""
    if len(key) <= 8:
        return key[:2] + "****"
    return key[:5] + "****" + key[-4:]


# --------------------------------------------------------------------------- #
# 登录态检查
# --------------------------------------------------------------------------- #
def _qishui_cookie_header(root: str) -> str:
    state = qishui_state_path(root)
    try:
        with open(state, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return ""
    pairs = []
    for c in data.get("cookies") or []:
        if not isinstance(c, dict):
            continue
        domain = str(c.get("domain") or "")
        name = str(c.get("name") or "")
        if not name or "douyin" not in domain:
            continue
        pairs.append(f"{name}={c.get('value', '')}")
    return "; ".join(pairs)


def check_qishui_login(root: str, timeout: float = 8.0) -> dict:
    """用已保存的汽水登录态请求用户信息，返回登录状态与昵称。"""
    cookie = _qishui_cookie_header(root)
    if not cookie:
        return {"logged_in": False, "name": "", "error": "未找到汽水登录态，请先点「登录妙响」",
                "user_id": "", "short_id": ""}
    req = urllib.request.Request(
        "https://music.douyin.com/studio_api/user/info",
        headers={"Cookie": cookie, "User-Agent": USER_AGENT, "Referer": "https://music.douyin.com/studio"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        base = data.get("baseResp") or {}
        info = data.get("data") or {}
        if base.get("errorCode") == 0 and info:
            name = info.get("NickName") or (info.get("userInfo") or {}).get("nickName") or ""
            # UserID / ShortID 仅用于内部请求，不进入日志与接口响应
            return {
                "logged_in": True,
                "name": str(name),
                "error": "",
                "user_id": str(info.get("UserID") or ""),
                "short_id": str(info.get("ShortID") or ""),
            }
        return {"logged_in": False, "name": "", "error": str(base.get("errorMsg") or "登录已失效"),
                "user_id": "", "short_id": ""}
    except Exception as exc:  # noqa: BLE001
        return {"logged_in": False, "name": "", "error": f"检查登录态失败：{exc}",
                "user_id": "", "short_id": ""}


# --------------------------------------------------------------------------- #
# 每日定稿读取
# --------------------------------------------------------------------------- #
def daily_themes(tracks: list[dict]) -> list[dict]:
    groups = [{"value": "all", "label": "全部定稿", "count": len(tracks)}]
    for value, matcher in DAILY_THEME_RULES:
        count = sum(1 for t in tracks if matcher(t.get("type", "")))
        if count:
            label = value if value != "粤语" else "粤语（含粤语儿歌）"
            groups.append({"value": value, "label": label, "count": count})
    return groups


def load_daily_tracks(pipeline: str | None = None) -> list[dict]:
    root = pipeline or pipeline_root("")
    path = os.path.join(root, "data", "daily_tracks.json")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return []
    items = []
    for raw in data.get("每日曲目") or []:
        if not isinstance(raw, dict):
            continue
        prompt = str(raw.get("提示词", ""))
        m = TITLE_RE.search(prompt)
        lm = LYRIC_BLOCK_RE.search(prompt)
        items.append({
            "id": str(raw.get("id", "")),
            "title": m.group(1).strip() if m else "",
            "type": str(raw.get("类型", "")),
            "voice": str(raw.get("音色", "")),
            "pure_music": bool(raw.get("纯音乐", False)),
            "lyrics": (lm.group(1).strip() if lm else ""),
            "prompt": prompt,
            "platform": _track_platform(raw),
            "platform_reason": str(raw.get("平台依据") or ""),
        })
    return items


def filter_daily_tracks(tracks: list[dict], theme: str, platform: str = "") -> list[dict]:
    """按平台与主题过滤定稿；platform 优先且与定稿页三平台口径一致。"""
    pool = list(tracks)
    pid = str(platform or "").strip()
    if pid and pid != "all":
        pool = [t for t in pool if (t.get("platform") or _track_platform(t)) == pid]
    if not theme or theme in ("all", "全部定稿"):
        return pool
    for value, matcher in DAILY_THEME_RULES:
        if value == theme:
            return [t for t in pool if matcher(t.get("type", ""))]
    return [t for t in pool if theme in t.get("type", "")]


# --------------------------------------------------------------------------- #
# 查重
# --------------------------------------------------------------------------- #
def _norm_title(title: str) -> str:
    t = (title or "").strip().lower()
    return re.sub(r"[\s《》〈〉“”\"'·,，.。!！?？、:：;；\-—_()（）\[\]【】]", "", t)


def _load_history_titles(pipeline: str) -> list[str]:
    titles: list[str] = []
    try:
        with open(os.path.join(pipeline, "data", "history.json"), "r", encoding="utf-8") as fh:
            hist = json.load(fh).get("历史歌名") or []
        titles.extend(str(x).strip() for x in hist if str(x).strip())
    except (OSError, json.JSONDecodeError):
        pass
    txt = os.path.join(pipeline, "reports", "lyric_stats", "titles", "history_titles.txt")
    try:
        with open(txt, "r", encoding="utf-8") as fh:
            for line in fh:
                line = re.sub(r"^\s*\d+[.、)]\s*", "", line).strip()
                if not line or len(line) > 24:
                    continue
                if any(k in line for k in ("历史歌名", "生成时间", "统计", "合计")) or ":" in line or "：" in line or "_" in line:
                    continue
                if line not in titles:
                    titles.append(line)
    except OSError:
        pass
    return titles


def _load_shared_roots(pipeline: str, titles: list[str]) -> list[str]:
    roots: list[str] = []
    path = os.path.join(pipeline, "reports", "lyric_stats", "titles", "title_roots.json")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        for item in data.get("共享词根(≥2)") or []:
            word = str(item[0] if isinstance(item, (list, tuple)) else item).strip().lower()
            if word and len(word) >= 2:
                roots.append(word)
    except (OSError, json.JSONDecodeError, TypeError, IndexError):
        pass
    if not roots:
        # 兜底：从历史歌名自行统计出现 >=2 次的 2 字词根
        freq: dict[str, int] = {}
        for title in titles:
            t = _norm_title(title)
            for i in range(len(t) - 1):
                sub = t[i:i + 2]
                if re.fullmatch(r"[\u4e00-\u9fff]{2}", sub):
                    freq[sub] = freq.get(sub, 0) + 1
        roots = [w for w, c in freq.items() if c >= 2]
    return roots


def load_dedup_context(root: str, pipeline: str, exclude_batch: str = "", include_creator: bool = True) -> dict:
    titles = _load_history_titles(pipeline)
    # 创作模块历史批次已规划/已导出的歌名也纳入去重（每日定稿来自人工题库，不与此项冲突）
    bdir = batches_dir(root)
    if include_creator and os.path.isdir(bdir):
        for name in os.listdir(bdir):
            if not name.endswith(".json"):
                continue
            bid = name[:-5]
            if bid == exclude_batch:
                continue
            try:
                with open(os.path.join(bdir, name), "r", encoding="utf-8") as fh:
                    batch = json.load(fh)
                for tr in batch.get("tracks") or []:
                    title = str(tr.get("title") or "").strip()
                    if title and title not in titles:
                        titles.append(title)
            except (OSError, json.JSONDecodeError):
                continue
    shared_roots = _load_shared_roots(pipeline, titles)
    return {"titles": titles, "norm_titles": {_norm_title(t) for t in titles},
            "shared_roots": shared_roots}


def title_conflict(title: str, ctx: dict, rule: str, batch_titles: list[str] | None = None) -> str:
    """返回冲突原因（空串表示通过）。rule: standard / strict / off。"""
    title = (title or "").strip()
    if not title:
        return "歌名为空"
    batch_titles = batch_titles or []
    if rule == "off":
        return ""
    norm = _norm_title(title)
    if norm in ctx["norm_titles"]:
        return "歌名与历史歌名重复"
    for bt in batch_titles:
        if _norm_title(bt) == norm:
            return f"歌名与本批《{bt}》重复"
    low = title.lower()
    # 标准及以上：不得与历史共用高频 2 字词根
    for root in ctx["shared_roots"]:
        if len(root) == 2 and re.fullmatch(r"[\u4e00-\u9fff]{2}", root):
            if root in title:
                return f"与历史歌名共用高频词根「{root}」"
        elif len(root) >= 3 and root.isascii() and re.search(rf"\b{re.escape(root)}\b", low):
            return f"与历史歌名共用英文词根「{root}」"
    if rule == "strict":
        # 严格：任意 2 字子串不得与任意历史歌名重合（英文按单词）
        for other in ctx["titles"] + batch_titles:
            o = _norm_title(other)
            if len(o) >= 2:
                for i in range(len(norm) - 1):
                    sub = norm[i:i + 2]
                    if sub in o:
                        return f"与歌名《{other}》存在两字重合「{sub}」"
            for w in re.findall(r"[a-z]{3,}", other.lower()):
                if w in set(re.findall(r"[a-z]{3,}", low)):
                    return f"与歌名《{other}》共用英文词「{w}」"
    return ""


# --------------------------------------------------------------------------- #
# DeepSeek 写词
# --------------------------------------------------------------------------- #
def deepseek_chat(cfg: dict, messages: list[dict], timeout: float = 150.0) -> str:
    key = str(cfg.get("deepseek_api_key") or "").strip()
    if not key:
        raise ValueError("尚未配置 AI API Key，请点「设置」填写")
    base = str(cfg.get("deepseek_base_url") or "https://api.deepseek.com").strip().rstrip("/")
    if base.endswith("/chat/completions"):
        url = base
    else:
        url = base + "/chat/completions"
    key = str(cfg.get("deepseek_api_key") or "").strip()

    def _post(payload: dict) -> dict:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=data, method="POST", headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key}",
            "Accept": "application/json",
        })
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))

    payload = {
        "model": str(cfg.get("deepseek_model") or "deepseek-chat"),
        "messages": messages,
        "temperature": 1.15,
        "stream": False,
        "response_format": {"type": "json_object"},
    }
    try:
        try:
            body = _post(payload)
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", errors="replace")[:300]
            except Exception:  # noqa: BLE001
                pass
            # 兼容不支持 response_format 的 OpenAI 风格接口：去掉该字段重试一次
            if exc.code == 400 and ("response_format" in detail or "json_object" in detail):
                payload.pop("response_format", None)
                body = _post(payload)
            else:
                raise RuntimeError(f"AI 接口 HTTP {exc.code}：{detail or exc.reason}") from exc
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
        except Exception:  # noqa: BLE001
            pass
        raise RuntimeError(f"AI 接口 HTTP {exc.code}：{detail or exc.reason}") from exc
    except RuntimeError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"AI 接口请求失败：{exc}") from exc
    try:
        return str(body["choices"][0]["message"]["content"] or "")
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(f"AI 接口返回格式异常：{str(body)[:200]}") from exc


def _parse_json_object(text: str) -> dict:
    s = (text or "").strip()
    s = re.sub(r"^```(?:json)?\s*", "", s)
    s = re.sub(r"\s*```$", "", s)
    try:
        data = json.loads(s)
    except json.JSONDecodeError:
        m = re.search(r"\{[\s\S]*\}", s)
        if not m:
            raise ValueError("AI 未返回 JSON")
        data = json.loads(m.group(0))
    if not isinstance(data, dict):
        raise ValueError("AI 返回的不是 JSON 对象")
    return data


SYSTEM_PROMPT = (
    "你是番茄音乐 AI 歌曲策划与作词人，只输出合法 JSON 对象，不输出 Markdown 与解释。"
    "坚持原创：不逐字复制现成歌词，不使用现成歌名或核心 hook，不出现真实艺人名，不提及任何模型名。"
    "歌词要好唱、口语化、有画面感：中文每句 8-10 字（粤语/儿歌 6-9 字），一句一行，句尾押韵；"
    "全曲只保留一个 4-8 字短 hook；主歌 2 只加新细节不复述；结构包含〔主歌1〕〔预副歌〕〔副歌×2〕〔主歌2〕〔预副歌〕〔副歌×2〕。"
    "粤语曲必须自然使用粤语口语字（嘅、咗、啲、唔、冇、喺、嚟、睇、嗰、佢、咁、攞、畀），不写成普通话；"
    "桂柳话曲使用桂柳方言词与语气（克、哪凯、恁子、咩、啵、咧、嘞、娃仔），保留市井腔调；"
    "儿歌只用浅白字，童声自然。纯音乐曲目全曲无人声，歌词填（纯音乐，无歌词）。"
)


def deepseek_plan_track(cfg: dict, theme: str, voice_pref: str, index: int, total: int,
                        avoid_titles: list[str], shared_roots: list[str],
                        recent_ideas: list[str]) -> dict:
    theme_info = AI_THEME_MAP.get(theme) or {"label": theme, "desc": f"自定主题：{theme}"}
    theme_label, theme_desc = theme_info["label"], theme_info["desc"]
    platform_hint = PLATFORM_HINTS.get(theme_info.get("platform"), "")
    if theme == "随机混合":
        theme_label = "随机混合（本条请从 汽水：情绪流行前8秒副歌 / 粤语两广口语情绪歌 / 逆袭燃向；番茄：广场舞强拍 / 怀旧质感原创 / 粤语儿歌 / 桂柳话方言 / 轻音乐 / DJ伴奏纯音乐；腾讯：都市情感流行 / R&B律动 / 国风品质抒情 / 网络伤感流行 中任选一种，不要与本批前几首重复）"
        theme_desc = AI_THEMES[-1]["desc"]
    pure_hint = "轻音乐" in theme_label or "DJ伴奏" in theme_label or "纯音乐" in theme_label
    avoid_text = "、".join(avoid_titles[-420:]) if avoid_titles else "（暂无）"
    roots_text = "、".join([r for r in shared_roots if len(r) == 2][:120]) or "（暂无）"
    recent_text = "；".join(recent_ideas[-8:]) or "（暂无）"
    user = f"""请策划并写下第 {index}/{total} 首原创歌曲。主题类型：{theme_label}（{theme_desc}）。
{('面向平台定位：' + platform_hint + '。') if platform_hint else ''}
人声偏好：{voice_pref}。{'本首为纯音乐，请把 "纯音乐" 设为 true，类型写“中文纯器乐 ...”，歌词写（纯音乐，无歌词）。' if pure_hint else '本首为人声歌曲，请把 "纯音乐" 设为 false。'}

只输出如下 JSON 对象（所有字段必填）：
{{
  "歌名": "2 到 7 个字、有画面感的原创中文歌名",
  "类型": "如：中文 Vocal 广场舞强拍·四四拍手绢秧歌 / 粤语 Vocal 儿歌·四四拍xxx / 中文纯器乐 DJ 伴奏版·四四拍xxx",
  "人声": "具体音色与唱法，如 中文女声·中音清亮亲切；纯音乐写 纯音乐无人声",
  "风格锚定": "一句场景+风格锚定，说明旋律编曲原创、歌词按定稿逐字演唱",
  "歌词": "完整逐字歌词，含段落标签；纯音乐填（纯音乐，无歌词）",
  "旋律": "主歌/预副歌/副歌旋律走向与 hook 设计，50 字左右",
  "乐器编排": "配器与层次、频段处理，50 字左右",
  "节拍律动": "BPM 范围、四四拍强弱拍与律动说明，40 字左右",
  "封面": "封面画面描述，明确高清写实插画风、无文字无水印、无真人肖像特写，50 字左右",
  "不要": "顿号分隔的禁忌，如 慢板抒情、英文歌词、土嗨喊麦、人声盖过鼓、整首唱满、现成歌名、真实艺人名、硬切结尾",
  "纯音乐": false
}}

硬性要求：
1. 歌名必须与以下已有歌名明显不同，不得同名、近义或只改一两个字；不得使用以下任何词根：{roots_text}
2. 已有歌名（禁止重复）：{avoid_text}
3. 本批已写过的方向（必须换新场景、新意象、新歌名）：{recent_text}
4. 歌词押韵顺口，副歌短句好记；不写英文单词；不使用真实艺人名与现成歌名。"""
    content = deepseek_chat(cfg, [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ])
    return _parse_json_object(content)


def normalize_plan(raw: dict, theme: str, voice_pref: str) -> dict:
    title = str(raw.get("歌名") or "").strip().strip("《》\"'“”")
    pure = bool(raw.get("纯音乐", False))
    if theme in ("轻音乐", "DJ伴奏纯音乐"):
        pure = True
    lyrics = str(raw.get("歌词") or "").replace("\r\n", "\n").strip()
    if pure and (not lyrics or lyrics.strip("（）() ") in ("", "纯音乐，无歌词") or "纯音乐" in lyrics):
        lyrics = "（纯音乐，无歌词）"
    type_text = str(raw.get("类型") or "").strip()
    if not type_text:
        type_text = ("中文纯器乐 " if pure else "中文 Vocal ") + str(theme)
    voice = str(raw.get("人声") or "").strip() or ("纯音乐无人声" if pure else voice_pref)
    return {
        "title": title,
        "type": type_text,
        "voice": voice,
        "pure_music": pure,
        "lyrics": lyrics,
        "anchor": str(raw.get("风格锚定") or "").strip(),
        "melody": str(raw.get("旋律") or "").strip(),
        "instrument": str(raw.get("乐器编排") or "").strip(),
        "rhythm": str(raw.get("节拍律动") or "").strip(),
        "cover": str(raw.get("封面") or "").strip(),
        "dont": str(raw.get("不要") or "慢板抒情、英文歌词、土嗨喊麦、人声盖过鼓、整首唱满、现成歌名、真实艺人名、硬切结尾").strip(),
    }


def validate_plan(plan: dict) -> str:
    if not plan["title"] or len(plan["title"]) > 14:
        return "歌名为空或过长"
    if not plan["lyrics"]:
        return "歌词为空"
    if not plan["pure_music"]:
        cleaned = re.sub(r"\s+", "", plan["lyrics"])
        if len(cleaned) < 40:
            return "歌词过短"
    return ""


def compose_prompt(plan: dict) -> str:
    """把策划字段组装成妙响 Agent 可稳定识别的全自动创作提示词。"""
    title, pure = plan["title"], plan["pure_music"]
    anchor = plan["anchor"] or f"{plan['type']} 原创"
    if pure:
        head = (f"全自动创作 {plan['type']}，歌名《{title}》，风格锚定：{anchor}；旋律编曲原创，"
                f"全曲为纯音乐，无人声、无歌词、不插哼唱或人声采样，不使用现成歌名或核心 hook，不出现真实艺人名，不采样、不翻唱原曲。")
    else:
        head = (f"全自动创作 {plan['type']}，歌名《{title}》，风格锚定：{anchor}；旋律编曲原创；歌词按下方定稿逐字演唱。"
                f"可借鉴当代舞曲、流行与民谣的律动、曲式、配器和经典意象写法，但不逐字复制现成歌词，"
                f"不使用现成歌名或核心 hook，不出现真实艺人名，不采样、不翻唱原曲。")
    lines = [
        head,
        f"【歌词】围绕歌名与主题展开，画面具体、口语自然，副歌短句反复。",
        f"【旋律】{plan['melody'] or '主歌平稳叙事，预副歌上行蓄力，副歌短 hook 抓耳好记。'}",
        f"【人声】{plan['voice']}" + ("；纯音乐全曲无人声，不插哼唱、不喊麦、不插人声切片或语音采样。" if pure else "。"),
        f"【乐器编排】{plan['instrument'] or '配器层次清楚，中频不糊，外放耐听。'}",
        f"【节拍律动】{plan['rhythm'] or '四四拍，强弱拍清楚，律动稳定。'}",
        f"【封面】{plan['cover'] or '主题场景插画，构图干净、色调统一，高清写实插画，无文字无水印。'}",
        "【歌词（定稿，逐字演唱，不增删不改写）】",
        plan["lyrics"],
        "【曲风制作与时长】成品时长 2:00-5:00，优先 2:30-3:40。段级能量：主歌收、预副歌蓄力、副歌满、间奏抽空再推回，"
        "器乐间奏、Solo、Break、尾奏不唱（纯音乐全曲无人声）；短歌词只用前奏、间奏、Drop、Solo、Break、尾奏及定稿已有重复句延展，"
        "不新增歌词；结尾渐弱完整收束，不硬切、不突然静音。混音保证 Kick 与 Bass 错开、中频不糊、高频不刺，手机外放与广场音响均清晰耐听。",
        f"【不要】{plan['dont']}；无杂音、无人声失真、无混音糊底、无跑调、风格纯正不混杂。",
    ]
    return "\n".join(lines)


def build_direct_prompt(theme: str, voice_pref: str) -> str:
    theme_info = AI_THEME_MAP.get(theme) or {"label": theme, "desc": theme}
    platform_hint = PLATFORM_HINTS.get(theme_info.get("platform"), "")
    voice = "纯音乐无人声" if theme in ("轻音乐", "DJ伴奏纯音乐") else f"{voice_pref}（如不限由你决定男女声）"
    return (
        f"全自动创作，主题类型：{theme_info['label']}（{theme_info['desc']}），人声：{voice}。"
        f"{('面向平台定位：' + platform_hint + '。') if platform_hint else ''}"
        f"请自行拟定一个原创歌名（不得与现成歌曲同名或相近），写完整原创歌词并按定稿逐字演唱，旋律与编曲必须原创，"
        f"不采样、不翻唱、不使用现成歌名或核心 hook、不出现真实艺人名；四四拍，成品时长 2:00-5:00，优先 2:30-3:40，"
        f"结构完整、结尾渐弱收束不硬切；不要慢板抒情、英文歌词、土嗨喊麦、人声盖过鼓、整首唱满。"
    )


# --------------------------------------------------------------------------- #
# 批次状态文件
# --------------------------------------------------------------------------- #
class BatchCancelled(Exception):
    pass


class TrackError(Exception):
    pass


class FatalError(Exception):
    pass


class QuotaExceeded(FatalError):
    """妙响平台免费生成次数/额度已达上限，需停止后续生成并汇总已落盘成果。"""
    pass


QUOTA_STRICT = (
    "已达上限", "达到上限", "次数不足", "次数已用完", "次数用尽",
    "额度已用完", "免费额度用尽", "免费次数", "今日生成次数", "余额不足", "积分不足",
)
QUOTA_LOOSE = QUOTA_STRICT + ("免费版", "请升级", "开通会员", "配额", "上限")


class BatchState:
    def __init__(self, root: str, batch_id: str):
        self.root = root
        self.batch_id = batch_id
        self.path = os.path.join(batches_dir(root), f"{batch_id}.json")
        self.log_path = os.path.join(batches_dir(root), f"{batch_id}.log")
        loaded = atomic_state.read_json(self.path)
        if loaded is None:
            raise FileNotFoundError(f"批次状态文件不存在或损坏：{self.path}")
        self.data = loaded
        self._last_signature: str = ""

    def _state_signature(self) -> str:
        """忽略每次写盘都会变的字段，用于避免无变化时的重复落盘。"""
        snap = dict(self.data)
        snap.pop("updated_at", None)
        stats = dict(snap.get("stats") or {})
        stats.pop("elapsed", None)
        snap["stats"] = stats
        return json.dumps(snap, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

    def save(self) -> None:
        stats = self.data.setdefault("stats", {})
        started = float(stats.get("started_ts") or 0)
        finished = float(stats.get("finished_ts") or 0)
        if started:
            stats["elapsed"] = int((finished or time.time()) - started)
        self._refresh_stats()
        sig = self._state_signature()
        if sig == self._last_signature:
            return
        self.data["updated_at"] = now_str()
        # 跨进程锁 + 唯一临时文件 + 重试；写盘失败只记日志，绝不中断生成流程
        if not atomic_state.write_json(self.path, self.data, raise_on_error=False):
            self.log("⚠ 批次状态写盘暂时失败（已重试），将在下次状态变更时补写")
            return
        self._last_signature = sig

    def _refresh_stats(self) -> None:
        tracks = self.data.get("tracks") or []
        st = self.data["stats"]
        st["total"] = len(tracks)
        st["planned"] = sum(1 for t in tracks if t.get("lyrics") or t.get("status") in ("planned", "submitting", "generating", "exporting", "exported"))
        st["in_flight"] = sum(1 for t in tracks if t.get("status") in ("submitting", "generating", "exporting"))
        st["exported"] = sum(1 for t in tracks if t.get("status") == "exported")
        st["failed"] = sum(1 for t in tracks if t.get("status") == "failed")

    def log(self, msg: str) -> None:
        line = f"[{datetime.now().strftime('%H:%M:%S')}] {msg}"
        tail = self.data.setdefault("logs_tail", [])
        tail.append(line)
        if len(tail) > 200:
            del tail[:-200]
        try:
            os.makedirs(os.path.dirname(self.log_path), exist_ok=True)
            with open(self.log_path, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except OSError:
            pass
        try:
            print(line, flush=True)
        except Exception:  # noqa: BLE001
            pass

    def flag(self, name: str) -> bool:
        return os.path.isfile(os.path.join(control_dir(self.root), f"{self.batch_id}.{name}"))

    def clear_flag(self, name: str) -> None:
        p = os.path.join(control_dir(self.root), f"{self.batch_id}.{name}")
        try:
            os.remove(p)
        except OSError:
            pass

    def set_track(self, index: int, **fields) -> dict:
        for tr in self.data["tracks"]:
            if tr.get("index") == index:
                tr.update(fields)
                self.save()
                return tr
        raise KeyError(index)

    def wait_if_paused(self) -> None:
        if not self.flag("pause"):
            return
        prev_status = self.data.get("status")
        self.data["status"] = "paused"
        self.log("已暂停，等待继续…")
        self.save()
        while self.flag("pause"):
            if self.flag("cancel"):
                self.data["status"] = prev_status if prev_status in ("running",) else "running"
                raise BatchCancelled()
            time.sleep(0.8)
        self.data["status"] = prev_status if prev_status in ("running",) else "running"
        self.log("已继续执行")
        self.save()

    def check_cancel(self) -> None:
        if self.flag("cancel"):
            raise BatchCancelled()


# --------------------------------------------------------------------------- #
# 导出文件（meta / report）
# --------------------------------------------------------------------------- #
def _safe_name(name: str) -> str:
    s = re.sub(r'[\\/:*?"<>|\r\n\t]', "_", (name or "").strip())
    return s.strip(". ") or "未命名"


def _unique_name(name: str, used: set[str]) -> str:
    base = _safe_name(name)
    cand = base
    i = 2
    while cand.lower() in used:
        cand = f"{base}_{i}"
        i += 1
    used.add(cand.lower())
    return cand


def _duration_text(ms) -> str:
    try:
        sec = int(float(ms) / 1000)
    except (TypeError, ValueError):
        return ""
    return f"{sec // 60:02d}:{sec % 60:02d}"


def _download(url: str, dest: str, min_bytes: int = 1024) -> int:
    last_err = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Referer": "https://music.douyin.com/studio"})
            tmp = dest + ".part"
            with urllib.request.urlopen(req, timeout=90) as resp, open(tmp, "wb") as fh:
                shutil.copyfileobj(resp, fh, length=1024 * 256)
            size = os.path.getsize(tmp)
            if size < min_bytes:
                os.remove(tmp)
                raise IOError(f"文件过小（{size} 字节）")
            os.replace(tmp, dest)
            return size
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            time.sleep(2 + attempt * 2)
    raise IOError(f"下载失败：{last_err}")


def write_meta(root: str, batch: dict) -> None:
    bid = batch.get("id") or ""
    out_dir = os.path.join(exports_dir(root), bid)
    if not os.path.isdir(out_dir):
        return
    songs = []
    for tr in sorted(batch.get("tracks") or [], key=lambda x: x.get("index", 0)):
        if tr.get("status") != "exported":
            continue
        songs.append({
            "序号": tr.get("index"),
            "曲目ID": tr.get("id", f"T{int(tr.get('index', 0)):02d}"),
            "标题": tr.get("title", ""),
            "类型": tr.get("type", ""),
            "音色": tr.get("voice", ""),
            "时长": tr.get("duration", ""),
            "MP3文件": tr.get("mp3_file", ""),
            "封面文件": tr.get("cover_file", ""),
            "歌词文件": tr.get("lyric_file", ""),
            "SID": tr.get("sid", ""),
            "VID": tr.get("vid", ""),
            "WorkID": tr.get("work_id", ""),
            "导出时间": tr.get("exported_at", ""),
        })
    meta = {
        "批次": bid,
        "主题": (batch.get("config") or {}).get("theme", ""),
        "歌词来源": (batch.get("config") or {}).get("lyric_source", ""),
        "生成时间": batch.get("created_at", ""),
        "歌曲": songs,
    }
    tmp = os.path.join(out_dir, "meta.json.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, os.path.join(out_dir, "meta.json"))


def report_text(batch: dict) -> str:
    cfg = batch.get("config") or {}
    stats = batch.get("stats") or {}
    mode_label = "定稿直出" if cfg.get("lyric_source") == "daily" else next(
        (m["label"] for m in MODES if m["value"] == cfg.get("mode")), str(cfg.get("mode", "")))
    lines = [
        f"创作任务报告 · {batch.get('id', '')}",
        f"主题：{cfg.get('theme', '')}    数量：{cfg.get('count', 0)} 首    歌词来源：{next((s['label'] for s in LYRIC_SOURCES if s['value'] == cfg.get('lyric_source')), '')}",
        f"模式：{mode_label}    妙响模型：{cfg.get('model', '')}    查重：{next((d['label'] for d in DEDUP_MODES if d['value'] == cfg.get('dedup')), '')}",
        f"状态：{batch.get('status_text') or batch.get('status', '')}    已导出 {stats.get('exported', 0)}/{stats.get('total', 0)}    失败 {stats.get('failed', 0)}    用时 {stats.get('elapsed', 0)} 秒",
    ]
    if batch.get("quota_limit"):
        summary = batch.get("summary") or {}
        lines.extend([
            "",
            f"⚠ 妙响平台免费生成已达上限：{batch.get('error', '')}",
            f"已完成（已落盘，{len(summary.get('completed') or [])} 首）：" + ("、".join(summary.get("completed") or []) or "无"),
            f"未完成（{len(summary.get('incomplete') or [])} 首）：" + ("、".join(summary.get("incomplete") or []) or "无"),
        ])
    lines.append("")
    for tr in sorted(batch.get("tracks") or [], key=lambda x: x.get("index", 0)):
        lines.append(f"{tr.get('id', '')}《{tr.get('title') or '未命名'}》  [{tr.get('status_text') or tr.get('status', '')}]")
        lines.append(f"  类型：{tr.get('type', '')}    音色：{tr.get('voice', '')}    时长：{tr.get('duration', '') or '—'}")
        if tr.get("sid"):
            lines.append(f"  SID：{tr.get('sid')}    VID：{tr.get('vid', '')}    WorkID：{tr.get('work_id', '')}")
        if tr.get("mp3_file"):
            lines.append(f"  文件：songs/{tr.get('mp3_file')} · covers/{tr.get('cover_file', '')} · lyrics/{tr.get('lyric_file', '')}")
        if tr.get("error"):
            lines.append(f"  错误：{tr.get('error')}")
        lyrics = (tr.get("lyrics") or "").strip()
        if lyrics:
            lines.append("  歌词：")
            lines.extend("    " + ln for ln in lyrics.splitlines())
        lines.append("")
    logs = batch.get("logs_tail") or []
    if logs:
        lines.append("—— 运行日志（末尾）——")
        lines.extend(logs[-60:])
    return "\n".join(lines) + "\n"


def write_report(root: str, batch: dict) -> str:
    bid = batch.get("id") or ""
    out_dir = os.path.join(exports_dir(root), bid)
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "report.txt")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(report_text(batch))
    return path


# --------------------------------------------------------------------------- #
# 妙响浏览器自动化
# --------------------------------------------------------------------------- #
class MiaoXiangBrowser:
    """通过 Playwright 驱动本机 Edge 操作妙响 AI 创作页。

    关键口径（沿用已验证流程）：
    * 每次整页 goto /studio 开干净会话；向最宽可见 .ProseMirror 注入发送稿后点发送。
    * 仅点击对话流 y 最小的可用「生成歌曲」按钮一次；以 assets 出现新 asset_type=1 作为已提交凭据。
    * 轮询 /music-agent/chat/session/assets，取第 1 候选；Status 3 且 VID 可用为完成。
    * 播放地址走 /studio_api/video/get-vid-play-info（Vids 数组、Type=0）。
    """

    def __init__(self, root: str, settings: dict, state: BatchState):
        self.root = root
        self.cfg = settings
        self.state = state
        self._pw = None
        self.browser = None
        self.ctx = None
        self.page = None
        self._net_sid = ""
        self._sid_capture_enabled = False

    # ---- lifecycle ----
    def open(self) -> None:
        """启动 Playwright 驱动与妙响浏览器；驱动级异常最多重试 3 次。

        在受限进程树环境下（例如宿主沙箱拦截 node 驱动子进程），
        ``sync_playwright().start()`` / ``chromium.launch`` 会抛出
        ``Connection closed while reading from the driver`` 等异常；
        重试并清理残留后可规避偶发启动失败，最终失败给出可操作提示。
        """
        state_file = qishui_state_path(self.root)
        if not os.path.isfile(state_file):
            raise FatalError("未找到汽水登录态，请先点「登录妙响」完成登录")
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:  # noqa: BLE001
            raise FatalError(f"当前 Python 运行时缺少 playwright：{exc}")

        driver_markers = (
            "connection closed while reading from the driver",
            "target closed",
            "-browserType.launch",
            "browser has been closed",
            "driver exited",
            "pipe closed",
        )
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                self._pw = sync_playwright().start()
                self.browser = self._pw.chromium.launch(
                    channel="msedge",
                    headless=bool(self.cfg.get("headless", True)),
                    args=["--no-sandbox", "--disable-blink-features=AutomationControlled", "--mute-audio"],
                )
                self.ctx = self.browser.new_context(
                    storage_state=state_file, viewport={"width": 1440, "height": 900},
                    locale="zh-CN", user_agent=USER_AGENT,
                )
                self.page = self.ctx.new_page()
                self.page.on("response", self._on_response)
                return
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                self.close()
                msg = str(exc).lower()
                if not any(marker in msg for marker in driver_markers):
                    raise FatalError(f"妙响浏览器启动失败：{exc}") from exc
                if attempt < 2:
                    time.sleep(2 if attempt == 0 else 3)
        raise FatalError(
            "妙响浏览器驱动启动失败（当前环境限制子进程，请从桌面正常启动工作台后重试）: "
            f"{last_exc}"
        ) from last_exc

    def close(self) -> None:
        try:
            if self.ctx:
                self.ctx.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            if self.browser:
                self.browser.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            if self._pw:
                self._pw.stop()
        except Exception:  # noqa: BLE001
            pass
        self.page = self.ctx = self.browser = self._pw = None

    def _on_response(self, resp) -> None:
        try:
            # 只在点击发送之后捕获新会话；首页水合与旧会话 /assets 轮询
            # 会携带上一首的 session_id，若一并捕获会导致逐首错位一首。
            if not self._sid_capture_enabled:
                return
            url = resp.url or ""
            if "music-agent" not in url or "/assets" in url:
                return
            m = re.search(r"session_id=([0-9a-fA-F\-]{36})", url)
            if m:
                self._net_sid = m.group(1)
                return
            req = resp.request
            try:
                post = req.post_data or ""
            except Exception:  # noqa: BLE001
                post = ""
            if post:
                m2 = re.search(r'"session_id"\s*:\s*"([0-9a-fA-F\-]{36})"', post)
                if m2:
                    self._net_sid = m2.group(1)
                    return
            # 新建会话的响应体会返回 session_id；仅对非流式、非列表接口尝试读取
            if req.method == "POST" and "/assets" not in url and "/list" not in url:
                try:
                    text = resp.text()
                    m3 = re.search(r'"session_id"\s*:\s*"([0-9a-fA-F\-]{36})"', text or "")
                    if m3:
                        self._net_sid = m3.group(1)
                except Exception:  # noqa: BLE001
                    pass
        except Exception:  # noqa: BLE001
            pass

    # ---- helpers ----
    def _check_fatal_text(self, body: str, strict: bool = False) -> None:
        body = body or ""
        for kw in QUOTA_STRICT if strict else QUOTA_LOOSE:
            if kw in body:
                raise QuotaExceeded(f"妙响平台免费生成次数已达上限（提示「{kw}」），已停止后续生成")
        for kw in ("登录已失效", "请先登录", "重新登录", "验证码", "安全验证", "账号异常"):
            if kw in body:
                raise FatalError(f"妙响平台提示「{kw}」，任务已停止，请人工处理后重试")

    def _wait_composer(self, timeout: float = 40.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            self.state.check_cancel()
            ready = self.page.evaluate("""() => {
              const els = [...document.querySelectorAll('.ProseMirror')].filter(e => e.offsetParent !== null);
              return els.length > 0;
            }""")
            if ready:
                return
            time.sleep(0.8)
        raise TrackError("妙响创作页未出现输入框（页面可能改版或加载失败）")

    def _select_model(self, model: str) -> None:
        if not model or model == "自动":
            return
        try:
            # 找到输入区内的模型选择按钮（toolButton 中第 2 个：附件 / 模型 / 技能）
            clicked = self.page.evaluate("""() => {
              const el = [...document.querySelectorAll('.ProseMirror')].filter(e=>e.offsetParent!==null)
                .sort((a,b)=>b.getBoundingClientRect().width-a.getBoundingClientRect().width)[0];
              if (!el) return false;
              let p = el; for (let i=0;i<5;i++) p = p.parentElement;
              const tools = [...p.querySelectorAll('button')].filter(b => (b.className||'').toString().includes('toolButton'));
              if (tools.length < 2) return false;
              tools[1].click(); return true;
            }""")
            if not clicked:
                self.state.log(f"未找到模型选择入口，沿用平台默认模型（目标 {model}）")
                return
            time.sleep(0.8)
            # 关闭「自动」开关
            self.page.evaluate("""() => {
              const sw = document.querySelector('[class*=autoSwitch] input[role=switch], [class*=autoSwitch] [role=switch]');
              if (sw && sw.checked) sw.click();
            }""")
            time.sleep(0.6)
            target = self.page.locator(f"text={model}").last
            if target.count() == 0 or not target.is_visible():
                self.state.log(f"模型列表未找到 {model}，沿用平台默认模型")
            else:
                target.click()
                time.sleep(0.5)
                self.state.log(f"已选择妙响模型：{model}")
            try:
                self.page.keyboard.press("Escape")
            except Exception:  # noqa: BLE001
                pass
            self.page.mouse.click(720, 420)
            time.sleep(0.3)
        except Exception as exc:  # noqa: BLE001
            self.state.log(f"选择模型时出现异常（忽略，沿用默认）：{exc}")

    def _inject_prompt(self, text: str) -> None:
        res = self.page.evaluate("""(text) => {
          const els = [...document.querySelectorAll('.ProseMirror')].filter(e => e.offsetParent !== null);
          if (!els.length) return {ok: false, reason: 'no editor'};
          els.sort((a,b) => b.getBoundingClientRect().width - a.getBoundingClientRect().width);
          const el = els[0];
          el.focus();
          const range = document.createRange();
          range.selectNodeContents(el);
          range.collapse(false);
          const sel = window.getSelection();
          sel.removeAllRanges();
          sel.addRange(range);
          document.execCommand('insertText', false, text);
          return {ok: true, len: (el.innerText || '').length};
        }""", text)
        if not res or not res.get("ok"):
            raise TrackError("无法定位妙响输入框")
        want = len(re.sub(r"\s+", "", text))
        got = len(re.sub(r"\s+", "", self.page.evaluate("""() => {
          const el = [...document.querySelectorAll('.ProseMirror')].filter(e=>e.offsetParent!==null)
            .sort((a,b)=>b.getBoundingClientRect().width-a.getBoundingClientRect().width)[0];
          return el ? (el.innerText || '') : '';
        }""")))
        if want and got < want * 0.85:
            raise TrackError(f"发送稿注入不完整（{got}/{want} 字），已中止提交")

    def _click_send(self) -> None:
        ok = self.page.evaluate("""() => {
          const el = [...document.querySelectorAll('.ProseMirror')].filter(e=>e.offsetParent!==null)
            .sort((a,b)=>b.getBoundingClientRect().width-a.getBoundingClientRect().width)[0];
          if (!el) return false;
          let p = el; for (let i=0;i<5;i++) p = p.parentElement;
          const btns = [...p.querySelectorAll('button')].filter(b => b.offsetParent !== null && !b.disabled);
          if (!btns.length) return false;
          btns[btns.length - 1].click();
          return true;
        }""")
        if not ok:
            raise TrackError("未找到发送按钮")

    def _wait_session_id(self, timeout: float = 45.0, exclude: str = "") -> str:
        """等待本首发送后产生的**新** session_id，拒绝沿用上一首的旧会话。"""
        deadline = time.time() + timeout
        while time.time() < deadline:
            self.state.check_cancel()
            candidates = []
            m = re.search(r"session_id=([0-9a-fA-F\-]{36})", self.page.url)
            if m:
                candidates.append(m.group(1))
            if self._net_sid:
                candidates.append(self._net_sid)
            try:
                href = self.page.evaluate("() => location.href")
                m = re.search(r"session_id=([0-9a-fA-F\-]{36})", href or "")
                if m:
                    candidates.append(m.group(1))
            except Exception:  # noqa: BLE001
                pass
            for sid in candidates:
                if sid and sid != exclude:
                    return sid
            time.sleep(0.6)
        raise TrackError("发送后未获取到新的 session_id")

    def _visible_buttons(self) -> list[dict]:
        return self.page.evaluate("""() => [...document.querySelectorAll('button')].filter(b => b.offsetParent !== null)
          .map(b => { const r = b.getBoundingClientRect(); return {
            text: (b.innerText || '').trim(), disabled: !!b.disabled || (b.className||'').toString().includes('disabled'),
            y: r.top + window.scrollY, cls: (b.className||'').toString() }; }).filter(b => b.text)""")

    def _wait_confirmation_card(self, title: str, timeout: float = 180.0) -> None:
        deadline = time.time() + timeout
        clicked_expand = False
        while time.time() < deadline:
            self.state.check_cancel()
            body = self.page.inner_text("body")
            self._check_fatal_text(body)
            for kw in ("内容过长", "超出长度限制", "字数超限"):
                if kw in body:
                    raise TrackError(f"妙响提示「{kw}」")
            btns = self._visible_buttons()
            if not clicked_expand:
                expand = [b for b in btns if b["text"] == "去创作歌曲" and not b["disabled"]]
                if expand:
                    self.page.evaluate("""() => {
                      const b = [...document.querySelectorAll('button')].filter(x => x.offsetParent!==null && (x.innerText||'').trim()==='去创作歌曲' && !x.disabled)[0];
                      if (b) b.click();
                    }""")
                    clicked_expand = True
                    self.state.log("已点击「去创作歌曲」，等待歌曲参数确认卡…")
                    time.sleep(2.5)
                    continue
            gens = [b for b in btns if b["text"] == "生成歌曲" and not b["disabled"]]
            if gens:
                if title and title not in body:
                    # 确认卡尚未渲染完或标题未回显，再等等
                    time.sleep(2.0)
                    body2 = self.page.inner_text("body")
                    if title not in body2:
                        raise TrackError(f"确认卡未见目标歌名《{title}》，已中止提交")
                return
            time.sleep(1.8)
        raise TrackError("等待妙响歌曲参数确认卡超时")

    def _click_generate(self) -> None:
        ok = self.page.evaluate("""() => {
          const list = [...document.querySelectorAll('button')].filter(b => b.offsetParent!==null && (b.innerText||'').trim()==='生成歌曲' && !b.disabled && !(b.className||'').toString().includes('disabled'));
          if (!list.length) return false;
          list.sort((a,b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top);
          list[0].click();
          return true;
        }""")
        if not ok:
            raise TrackError("未找到可用的「生成歌曲」按钮")

    def _fetch_assets(self, sid: str) -> list[dict]:
        res = self.page.evaluate("""async (sid) => {
          try {
            const r = await fetch(`/music-agent/chat/session/assets?session_id=${sid}&limit=50&offset=0`,
              {headers: {'x-httpclient': 'json'}, credentials: 'include'});
            return await r.json();
          } catch (e) { return {error: String(e)}; }
        }""", sid)
        if not isinstance(res, dict):
            return []
        assets = res.get("assets")
        if assets is None and isinstance(res.get("data"), dict):
            assets = res["data"].get("assets")
        return assets if isinstance(assets, list) else []

    @staticmethod
    def _asset_key(a: dict) -> str:
        if not isinstance(a, dict):
            return ""
        return str(a.get("business_id") or a.get("message_id") or "") + "|" + str(a.get("asset_type"))

    def _poll_generation(self, sid: str, baseline: set[str], track: dict) -> tuple[dict, dict]:
        timeout = float(self.cfg.get("gen_timeout_sec") or 900)
        poll = max(3.0, float(self.cfg.get("poll_interval_sec") or 6))
        start = time.time()
        clicked = start
        last_status = None
        retry_sent = False
        # 点击生成后尽早检测额度上限提示，避免每首白等 4 分钟
        time.sleep(5)
        self._check_fatal_text(self.page.inner_text("body"), strict=True)
        while time.time() - start < timeout:
            self.state.check_cancel()
            assets = self._fetch_assets(sid)
            news = [a for a in assets if isinstance(a, dict) and a.get("asset_type") == 1 and self._asset_key(a) not in baseline]
            if news:
                cand = news[0]
                info = cand.get("user_work_info") or {}
                status = info.get("Status")
                self.state.set_track(track["index"], sid=sid, status="generating", vid=str(info.get("VID") or ""), work_id=str(info.get("WorkID") or ""))
                if status != last_status:
                    self.state.log(f"《{track.get('title') or ''}》妙响任务状态：Status={status}" + ("（生成中）" if status == 2 else "（已完成）" if status == 3 else ""))
                    last_status = status
                if status == 3 and info.get("VID"):
                    return cand, info
                if status not in (2, 3) and status is not None and time.time() - start > 25:
                    raise TrackError(f"平台生成失败（Status={status}）")
            else:
                # 未出现新任务：检查限流提示，必要时原会话补发重试指令
                if time.time() - clicked > 90 and not retry_sent:
                    body = ""
                    try:
                        body = self.page.inner_text("body")
                    except Exception:  # noqa: BLE001
                        pass
                    self._check_fatal_text(body)
                    if "任务过多" in body or "请求过于频繁" in body:
                        self.state.log("平台提示任务过多，等待 120 秒后在原会话补发重试指令…")
                        for _ in range(120):
                            self.state.check_cancel()
                            time.sleep(1)
                        try:
                            self._inject_prompt("请继续为刚才确认的歌曲生成。")
                            self._click_send()
                        except Exception as exc:  # noqa: BLE001
                            self.state.log(f"补发重试指令失败：{exc}")
                        retry_sent = True
                        clicked = time.time()
                if time.time() - clicked > 240:
                    raise TrackError("点击生成后未检测到在制任务（可能未提交成功或被限流）")
            time.sleep(poll)
        raise TrackError("妙响生成超时")

    def _play_info(self, vid: str) -> dict:
        for attempt in range(4):
            res = self.page.evaluate("""async (vid) => {
              try {
                const r = await fetch('/studio_api/video/get-vid-play-info', {
                  method: 'POST',
                  headers: {'Content-Type': 'application/json', 'x-httpclient': 'json'},
                  credentials: 'include',
                  body: JSON.stringify({Vids: [vid], Type: 0, IsDownload: true, DownloadFilename: 'song'})
                });
                return await r.json();
              } catch (e) { return {error: String(e)}; }
            }""", vid)
            data = (res or {}).get("data") or {}
            mp3map = ((data.get("VideoInfos") or {}).get("Mp3PlayUrls") or {})
            mp3 = mp3map.get(vid) or (list(mp3map.values())[0] if mp3map else "")
            if mp3:
                return res
            time.sleep(3)
        raise TrackError("获取播放地址失败")

    # ---- 主流程：生成并导出一首 ----
    def generate_and_export(self, track: dict, cfg: dict) -> dict:
        index = track["index"]
        title = (track.get("title") or "").strip()
        prompt = track.get("prompt") or ""
        if not prompt:
            raise TrackError("缺少发送稿")
        self._net_sid = ""
        self._sid_capture_enabled = False
        # 上一首使用过的会话 ID：本首必须拿到不同的新会话
        sid_before = ""
        for prev in reversed(self.state.data.get("tracks") or []):
            if prev.get("sid"):
                sid_before = str(prev["sid"])
                break
        self.page.goto("https://music.douyin.com/studio", wait_until="domcontentloaded", timeout=60000)
        self._wait_composer(40)
        # 等首页水合稳定
        time.sleep(2.0)
        self._check_fatal_text(self.page.inner_text("body"), strict=True)
        self._select_model(str(cfg.get("model") or ""))
        self.state.log(f"《{title or track.get('id')}》注入发送稿（{len(prompt)} 字）")
        self._inject_prompt(prompt)
        self.state.set_track(index, status="submitting", stage="已发送，等待确认卡")
        self._net_sid = ""
        self._sid_capture_enabled = True
        self._click_send()
        try:
            sid = self._wait_session_id(50, exclude=sid_before)
        finally:
            self._sid_capture_enabled = False
        self.state.set_track(index, sid=sid)
        self.state.log(f"《{title or track.get('id')}》会话 SID={sid}，等待歌曲参数确认卡…")
        self._wait_confirmation_card(title, timeout=200)
        # 点击前先记录已有资产，避免误取旧任务
        baseline = {self._asset_key(a) for a in self._fetch_assets(sid) if isinstance(a, dict)}
        self.state.log(f"《{title}》确认卡就绪，点击「生成歌曲」")
        self._click_generate()
        self.state.set_track(index, stage="已点击生成，等待平台受理")
        cand, info = self._poll_generation(sid, baseline, track)
        vid = str(info.get("VID") or "")
        work_id = str(info.get("WorkID") or cand.get("business_id") or "")
        plat_title = str(info.get("Title") or "").strip()
        final_title = title or plat_title or f"未命名{index}"
        if not title and plat_title:
            self.state.set_track(index, title=plat_title)
        self.state.log(f"《{final_title}》妙响生成完成，VID={vid}，开始导出…")
        self.state.set_track(index, status="exporting", stage="下载音频与封面")
        play = self._play_info(vid)
        data = (play or {}).get("data") or {}
        mp3 = ((data.get("VideoInfos") or {}).get("Mp3PlayUrls") or {}).get(vid) or ""
        if not mp3:
            mp3map = ((data.get("VideoInfos") or {}).get("Mp3PlayUrls") or {})
            mp3 = list(mp3map.values())[0] if mp3map else ""
        cover = ""
        for holder in (info, cand):
            ci = holder.get("CoverInfo") if isinstance(holder, dict) else None
            if isinstance(ci, dict) and ci.get("Large"):
                cover = ci["Large"]
                break
        if not cover and isinstance(info.get("Cover"), str):
            cover = info["Cover"]

        out_dir = os.path.join(exports_dir(self.root), self.state.batch_id)
        for sub in ("songs", "covers", "lyrics", "raw"):
            os.makedirs(os.path.join(out_dir, sub), exist_ok=True)
        used = set()
        for tr in self.state.data.get("tracks") or []:
            if tr.get("status") == "exported" and tr.get("mp3_file"):
                used.add(os.path.splitext(tr["mp3_file"])[0].lower())
        base = _unique_name(final_title, used)
        mp3_file = f"{base}.mp3"
        cover_file = f"{base}.jpeg"
        lyric_file = f"{base}.txt"
        _download(mp3, os.path.join(out_dir, "songs", mp3_file), min_bytes=50 * 1024)
        if cover:
            try:
                _download(cover, os.path.join(out_dir, "covers", cover_file), min_bytes=1024)
            except Exception as exc:  # noqa: BLE001
                self.state.log(f"封面下载失败（不阻断）：{exc}")
                cover_file = ""
        else:
            cover_file = ""
        with open(os.path.join(out_dir, "lyrics", lyric_file), "w", encoding="utf-8") as fh:
            fh.write((track.get("lyrics") or "").strip() + "\n")
        with open(os.path.join(out_dir, "raw", f"asset_{track.get('id')}.json"), "w", encoding="utf-8") as fh:
            json.dump(cand, fh, ensure_ascii=False, indent=2)
        with open(os.path.join(out_dir, "raw", f"play_info_{track.get('id')}.json"), "w", encoding="utf-8") as fh:
            json.dump(play, fh, ensure_ascii=False, indent=2)
        duration = _duration_text(info.get("Duration"))
        lrc = str((info.get("LyricsDetail") or {}).get("Lrc") or (cand.get("LyricsDetail") or {}).get("Lrc") or "")
        fields = {
            "title": final_title,
            "type": track.get("type") or plat_title or "",
            "voice": track.get("voice") or "",
            "duration": duration,
            "duration_ms": info.get("Duration") or "",
            "lrc": lrc,
            "mp3_file": mp3_file,
            "cover_file": cover_file,
            "lyric_file": lyric_file,
            "vid": vid,
            "work_id": work_id,
            "sid": sid,
            "exported_at": now_str(),
            "status": "exported",
            "status_text": "已导出",
            "stage": "已导出",
            "error": "",
        }
        self.state.set_track(index, **fields)
        write_meta(self.root, self.state.data)
        self.state.log(f"《{final_title}》已导出（{duration or '—'}）：songs/{mp3_file}")
        return fields


# --------------------------------------------------------------------------- #
# 规划阶段
# --------------------------------------------------------------------------- #
def plan_tracks(st: BatchState, cfg: dict) -> None:
    root, pipeline = st.root, pipeline_root(st.root)
    tracks = st.data["tracks"]
    source = cfg.get("lyric_source") or "ai"
    if source == "daily":
        all_daily = load_daily_tracks(pipeline)
        chosen_ids = [str(x).strip() for x in (cfg.get("daily_ids") or []) if str(x).strip()]
        if chosen_ids:
            by_id = {t["id"]: t for t in all_daily}
            missing = [i for i in chosen_ids if i not in by_id]
            if missing:
                raise FatalError("定稿选曲包含不存在的曲目：" + "、".join(missing))
            pool = [by_id[i] for i in chosen_ids]
        else:
            platform = str(cfg.get("platform") or "").strip()
            theme_for_daily = "all" if platform and platform != "all" else (cfg.get("theme") or "all")
            pool = filter_daily_tracks(all_daily, theme_for_daily, platform=platform)
        if len(pool) < len(tracks):
            raise FatalError(f"每日定稿选曲不足：已选 {len(pool)} 首，需要 {len(tracks)} 首")
        for i, tr in enumerate(tracks):
            st.wait_if_paused()
            st.check_cancel()
            src = pool[i]
            tr.update({
                "title": src["title"], "type": src["type"], "voice": src["voice"],
                "pure_music": src["pure_music"], "lyrics": src["lyrics"], "prompt": src["prompt"],
                "platform": src.get("platform", ""),
                "source_track_id": src["id"], "status": "planned", "status_text": "已取稿", "stage": "每日定稿",
            })
            if cfg.get("dedup") in ("standard", "strict"):
                # 每日定稿来自人工定稿题库，允许跨批次复用；只校验本批内是否重复选曲
                seen = [t.get("title") for t in tracks[:i] if t.get("title")]
                conflict = "本批重复选择了同一首定稿" if src["title"] in seen else ""
                if conflict:
                    tr.update({"status": "failed", "status_text": "查重未通过", "error": conflict})
                    st.log(f"{tr.get('id')}《{src['title']}》查重未通过：{conflict}")
            st.data["stats"]["current"] = i + 1
            st.data["stats"]["current_title"] = tr.get("title", "")
            st.save()
            if tr.get("status") == "planned":
                st.log(f"{tr.get('id')} 取每日定稿（{src['id']}）《{tr.get('title')}》")
        return

    # AI 写词
    mode = cfg.get("mode") or "formal"
    total = len(tracks)
    if mode == "direct":
        for i, tr in enumerate(tracks):
            st.wait_if_paused()
            st.check_cancel()
            prompt = build_direct_prompt(cfg.get("theme") or "", cfg.get("voice") or "不限")
            tr.update({
                "title": "", "type": cfg.get("theme") or "", "voice": cfg.get("voice") or "",
                "lyrics": "", "prompt": prompt, "status": "planned", "status_text": "妙响直出", "stage": "由妙响拟题写词",
            })
            st.log(f"{tr.get('id')} 已生成妙响直出提示词，等待生成")
            st.save()
        return

    ctx = load_dedup_context(root, pipeline, exclude_batch=st.batch_id)
    avoid_titles = list(ctx["titles"])
    recent: list[str] = []
    for i, tr in enumerate(tracks):
        st.wait_if_paused()
        st.check_cancel()
        tr.update({"status": "planning", "status_text": "写词中"})
        st.data["stats"]["current"] = i + 1
        st.data["stats"]["current_title"] = ""
        st.save()
        st.log(f"{tr.get('id')} 开始用 AI 写词规划选题与写词（第 {i + 1}/{total} 首）…")
        last_err = ""
        plan = None
        for attempt in range(3):
            try:
                raw = deepseek_plan_track(
                    load_settings(root), cfg.get("theme") or "", cfg.get("voice") or "不限",
                    i + 1, total, avoid_titles, ctx["shared_roots"], recent,
                )
                cand = normalize_plan(raw, cfg.get("theme") or "", cfg.get("voice") or "不限")
                verr = validate_plan(cand)
                if verr:
                    last_err = verr
                    continue
                batch_titles = [t.get("title") for t in tracks[:i] if t.get("title")]
                conflict = title_conflict(cand["title"], ctx, cfg.get("dedup") or "standard", batch_titles)
                if conflict:
                    last_err = conflict
                    avoid_titles.append(cand["title"])
                    st.log(f"AI 拟名《{cand['title']}》{conflict}，重新生成…")
                    continue
                plan = cand
                break
            except Exception as exc:  # noqa: BLE001
                last_err = str(exc)
                st.log(f"AI 写词失败（第 {attempt + 1} 次）：{exc}")
                time.sleep(2)
        if not plan:
            tr.update({"status": "failed", "status_text": "写词失败", "error": last_err or "AI 写词失败"})
            st.log(f"{tr.get('id')} 写词失败：{last_err}")
            st.save()
            continue
        prompt = compose_prompt(plan)
        tr.update({
            "title": plan["title"], "type": plan["type"], "voice": plan["voice"],
            "pure_music": plan["pure_music"], "lyrics": plan["lyrics"], "prompt": prompt,
            "status": "planned", "status_text": "已写词", "stage": "AI 写词", "error": "",
        })
        avoid_titles.append(plan["title"])
        recent.append(f"《{plan['title']}》{plan['type']}")
        char_count = len(re.sub(r"\s+", "", plan["lyrics"]))
        st.log(f"{tr.get('id')} 写词完成《{plan['title']}》（{char_count} 字）")
        st.save()


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def _mark_cancelled_remaining(st: BatchState) -> None:
    for tr in st.data.get("tracks") or []:
        if tr.get("status") in ("pending", "planning", "planned", "submitting", "generating", "exporting"):
            tr["status"] = "cancelled"
            tr["status_text"] = "已取消"


def _preserve_retryable_startup_tracks(st: BatchState) -> bool:
    """启动期失败时保留已规划/已写词曲目，避免用户被迫重建整批任务。

    若尚无任何曲目进入生成/导出/单曲失败阶段，则把被取消的曲目恢复为
    ``planned``（保留歌词与 prompt）或 ``pending``，供前端一键重试同一批次。
    """
    stats = st.data.get("stats") or {}
    if int(stats.get("exported") or 0) > 0:
        return False
    tracks = st.data.get("tracks") or []
    for tr in tracks:
        if tr.get("status") in ("exporting", "generating", "submitting", "exported", "failed"):
            return False
    for tr in tracks:
        if tr.get("status") == "cancelled":
            has_lyrics = bool(str(tr.get("lyrics") or "").strip() or str(tr.get("prompt") or "").strip())
            tr["status"] = "planned" if has_lyrics else "pending"
            tr["status_text"] = "已写词（待重试）" if has_lyrics else "等待中"
            tr["error"] = ""
    return True


def _handle_model_quota(root: str, st: BatchState, cfg: dict,
                        tr: dict, exc: QuotaExceeded) -> str:
    """模型今日额度耗尽：标注 + 自动切换 / 等待用户选择 / 全部用尽后停止。

    返回 ``switch``（已切换模型，当前曲目需重跑）、``await``（等待用户选择模型）、
    ``stop``（所有可用模型均用尽，按平台上限结束）。
    """
    exhausted = str(st.data.get("active_model") or cfg.get("model") or "")
    model_quota.mark_exhausted(root, exhausted, reason=str(exc))
    switches = st.data.setdefault("model_switches", [])
    auto = bool(load_settings(root).get("auto_switch_model", True))
    # 当前曲目退回待生成，换模型后在本任务内直接补跑
    tr.update({"status": "planned", "status_text": "已写词（待换模型重生成）", "error": ""})
    # 同一模型在额度临界点常先报「未检测到在制任务」而失败，一并补跑，避免漏曲
    recovered = []
    for item in st.data.get("tracks") or []:
        if item.get("status") == "failed" and "未检测到在制任务" in str(item.get("error") or ""):
            item.update({"status": "planned", "status_text": "已写词（待换模型重生成）", "error": ""})
            recovered.append(item.get("title") or item.get("id"))
    if recovered:
        st.log(f"将 {len(recovered)} 首疑似受额度影响的失败曲目退回待生成")
    if auto:
        next_model = model_quota.pick_next_model(
            root, exhausted, available_models(root),
            tried=[str(s.get("from") or "") for s in switches],
        )
        if next_model:
            switches.append({
                "from": exhausted, "to": next_model, "at": now_str(),
                "reason": str(exc), "auto": True,
            })
            st.data["active_model"] = next_model
            cfg["model"] = next_model
            st.data["status_text"] = "妙响生成中"
            st.log(f"⚠ {exhausted} 今日额度已用完，自动切换为 {next_model}，"
                   f"继续生成第 {tr.get('index')} 首《{tr.get('title') or ''}》")
            st.save()
            return "switch"
        st.log(f"⚠ {exhausted} 今日额度已用完，其余可用模型也已用尽，停止后续生成")
        st.save()
        return "stop"
    st.data["await_model"] = {
        "exhausted": exhausted, "reason": str(exc), "at": now_str(),
    }
    st.data["status_text"] = "模型今日额度已用完 · 待选择模型"
    st.log(f"⚠ {exhausted} 今日额度已用完（{exc}），等待用户选择其他模型继续生成")
    st.save()
    return "await"


def run_batch(root: str, batch_id: str) -> int:
    st = BatchState(root, batch_id)
    cfg = st.data.get("config") or {}
    st.data["status"] = "running"
    st.data["status_text"] = "写词规划中"
    st.data.setdefault("active_model", str(cfg.get("model") or "Sway v5.5"))
    st.data.setdefault("model_switches", [])
    st.data["await_model"] = None
    cfg["model"] = st.data["active_model"]
    st.data["stats"]["started_ts"] = time.time()
    st.data["stats"]["finished_ts"] = 0
    st.save()
    st.log(f"创作任务开始：{st.data.get('display') or batch_id}")

    browser = None
    try:
        # 1) 规划与写词
        st.log("—— 阶段 1：规划与写词 ——")
        plan_tracks(st, cfg)
        if st.data["status"] == "cancelled":
            raise BatchCancelled()

        # 2) 先预览选题：等待人工确认
        tracks = st.data["tracks"]
        planned = [t for t in tracks if t.get("status") == "planned"]
        if not planned:
            raise FatalError("没有任何曲目通过写词/取稿阶段，请查看错误信息")

        if cfg.get("preview_first") and (cfg.get("lyric_source") == "daily" or cfg.get("mode") != "direct"):
            st.data["status"] = "preview"
            st.data["status_text"] = "待确认选题"
            st.save()
            st.log("选题预览已就绪，等待确认开始生成…")
            while not st.flag("confirm") and not st.flag("cancel"):
                time.sleep(0.8)
            if st.flag("cancel"):
                raise BatchCancelled()
            st.clear_flag("confirm")
            st.data["status"] = "running"
            st.data["status_text"] = "妙响生成中"
            st.log("已确认选题，开始妙响生成")
            st.save()

        # 3) 妙响生成 + 自动导出
        st.log("—— 阶段 2：妙响生成与自动导出 ——")
        st.data["status"] = "running"
        st.data["status_text"] = "妙响生成中"
        st.save()
        browser = MiaoXiangBrowser(root, load_settings(root), st)
        browser.open()
        for tr in tracks:
            if tr.get("status") != "planned":
                continue
            active_model = str(st.data.get("active_model") or cfg.get("model") or "Sway v5.5")
            cfg["model"] = active_model
            st.wait_if_paused()
            st.check_cancel()
            st.data["stats"]["current"] = tr.get("index", 0)
            st.data["stats"]["current_title"] = tr.get("title") or ""
            tr.update({"status": "submitting", "status_text": "提交中", "stage": "妙响生成",
                       "error": "", "model": active_model})
            st.save()
            st.log(f"—— 开始第 {tr.get('index')} 首《{tr.get('title') or '待拟题'}》 · {active_model} ——")
            try:
                browser.generate_and_export(tr, cfg)
            except BatchCancelled:
                tr.update({"status": "cancelled", "status_text": "已取消"})
                st.save()
                raise
            except QuotaExceeded as exc:
                action = _handle_model_quota(root, st, cfg, tr, exc)
                if action == "switch":
                    time.sleep(2)
                    continue
                if action == "await":
                    while not st.flag("confirm") and not st.flag("cancel"):
                        time.sleep(0.8)
                    if st.flag("cancel"):
                        raise BatchCancelled()
                    st.clear_flag("confirm")
                    picked = str(st.data.get("active_model") or "")
                    await_info = st.data.get("await_model") or {}
                    st.data["await_model"] = None
                    if not picked or picked == str(await_info.get("exhausted") or ""):
                        st.data["await_model"] = await_info
                        st.data["status_text"] = "模型今日额度已用完 · 待选择模型"
                        st.save()
                        st.log("未切换到其他模型，继续等待用户选择")
                        continue
                    cfg["model"] = picked
                    st.data["status_text"] = "妙响生成中"
                    st.log(f"已按用户选择切换模型为 {picked}，继续生成第 {tr.get('index')} 首")
                    st.save()
                    time.sleep(2)
                    continue
                raise
            except FatalError:
                raise
            except Exception as exc:  # noqa: BLE001
                tr.update({"status": "failed", "status_text": "生成失败", "error": str(exc)})
                st.save()
                st.log(f"✗ 第 {tr.get('index')} 首《{tr.get('title') or ''}》失败：{exc}")
        st.data["status_text"] = "收尾中"
        st.save()
    except BatchCancelled:
        _mark_cancelled_remaining(st)
        st.data["status"] = "cancelled"
        st.data["status_text"] = "已取消"
        st.data["stats"]["finished_ts"] = time.time()
        st.data["stats"].setdefault("current_title", "")
        st.log("任务已停止/取消")
    except QuotaExceeded as exc:
        _mark_cancelled_remaining(st)
        for tr in st.data.get("tracks") or []:
            if tr.get("status") == "cancelled":
                tr["status"] = "blocked"
                tr["status_text"] = "未生成（平台上限）"
                tr["error"] = str(exc)
        st.data["status"] = "done"
        st.data["status_text"] = "已达平台上限 · 部分完成"
        st.data["quota_limit"] = True
        st.data["error"] = str(exc)
        st.data["stats"]["finished_ts"] = time.time()
        st.log(f"⚠ {exc}；已导出曲目已全部落盘，后续曲目未生成")
    except FatalError as exc:
        retryable = _preserve_retryable_startup_tracks(st)
        if not retryable:
            _mark_cancelled_remaining(st)
        st.data["status"] = "failed"
        st.data["status_text"] = "失败（可重试）" if retryable else "失败"
        st.data["retryable"] = retryable
        st.data["error"] = str(exc)
        st.data["stats"]["finished_ts"] = time.time()
        st.log(f"任务失败：{exc}")
    except Exception as exc:  # noqa: BLE001
        retryable = _preserve_retryable_startup_tracks(st)
        if not retryable:
            _mark_cancelled_remaining(st)
        st.data["status"] = "failed"
        st.data["status_text"] = "失败（可重试）" if retryable else "失败"
        st.data["retryable"] = retryable
        st.data["error"] = f"{type(exc).__name__}: {exc}"
        st.data["stats"]["finished_ts"] = time.time()
        st.log(f"任务异常终止：{type(exc).__name__}: {exc}")
    finally:
        if browser:
            browser.close()
        tracks = st.data.get("tracks") or []
        st.data["stats"]["finished_ts"] = st.data["stats"].get("finished_ts") or time.time()
        exported = sum(1 for t in tracks if t.get("status") == "exported")
        failed = sum(1 for t in tracks if t.get("status") == "failed")
        if st.data.get("status") not in ("cancelled", "failed"):
            if exported == 0 and failed > 0:
                st.data["status"] = "failed"
                st.data["status_text"] = "失败"
            elif failed > 0:
                st.data["status"] = "done"
                st.data["status_text"] = "已完成（部分失败）"
            else:
                st.data["status"] = "done"
                st.data["status_text"] = "已完成"
        else:
            if st.data.get("status") == "cancelled":
                st.data["status_text"] = "已取消"
            elif st.data.get("retryable"):
                st.data["status_text"] = "失败（可重试）"
            else:
                st.data["status_text"] = "失败"
        st.data["stats"]["current"] = 0
        st.data["stats"]["current_title"] = ""
        completed = [str(t.get("title") or t.get("id") or "") for t in tracks if t.get("status") == "exported"]
        incomplete = [str(t.get("title") or t.get("id") or "") for t in tracks if t.get("status") != "exported"]
        st.data["summary"] = {
            "completed": completed, "incomplete": incomplete,
            "quota_limit": bool(st.data.get("quota_limit")),
        }
        st.log(f"任务结束：{st.data.get('status_text')}，已导出 {exported}/{len(tracks)} 首，失败 {failed} 首")
        if st.data.get("quota_limit"):
            st.log(f"已完成 {len(completed)} 首：" + ("、".join(completed[:20]) + ("…" if len(completed) > 20 else "")))
            st.log(f"未生成 {len(incomplete)} 首：" + ("、".join(incomplete[:20]) + ("…" if len(incomplete) > 20 else "")))
        st.save()
        try:
            write_meta(root, st.data)
            write_report(root, st.data)
        except Exception:  # noqa: BLE001
            pass
        for f in ("pause", "confirm", "cancel"):
            st.clear_flag(f)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MusicWorkbench 创作任务工人")
    parser.add_argument("--root", required=True)
    parser.add_argument("--batch", default="")
    parser.add_argument("--models", action="store_true", help="自动发现妙响官方当前模型并输出 JSON")
    parser.add_argument("--force", action="store_true", help="强制刷新模型缓存")
    args = parser.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    if args.models:
        res = fetch_model_options(os.path.abspath(args.root), force=args.force)
        print("MODELS_JSON:" + json.dumps(res, ensure_ascii=False), flush=True)
        return 0
    if not args.batch:
        parser.error("需要 --batch 或 --models")
    return run_batch(os.path.abspath(args.root), args.batch)


if __name__ == "__main__":
    raise SystemExit(main())