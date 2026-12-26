#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
腾讯音乐人 · 原创作品批量上传助手（Playwright 自动化）

页面：https://y.tencentmusic.com/#/user/manage/add

脚本做的事（与页面实际操作一一对应）：
  1. 启动先弹窗让你选歌曲文件夹（记住上次选的），按资源管理器里的文件名顺序（数字 2 在 10 前、中文按拼音）读取歌曲。
        文件夹结构自动识别：
          · 导出式分目录：songs/音频（音频）+ lyrics/歌词（歌词）+ covers/封面（不用）
          · 扁平目录：音频与同名 .lrc/.txt 歌词放一起
        歌词名和音频名忽略空格/下划线/大小写差异；txt 开头的歌名行、曲风：xxx、日期：xxx 自动去掉
  2. 打开上传页（默认复用本机 Chrome/Edge 已登录你的音乐人账号的配置：新版浏览器禁止对默认配置目录
           开远程调试，所以启动时复制一份登录态（约 10MB，跳过缓存）到系统临时目录 tme_upload_profile_* 再打开；
           若该浏览器在运行，脚本会提示你先关掉它。想用独立窗口则设 use_system_browser=false，首次登录后复用 browser_profile/）
  3. 批量上传所选文件夹里的音频（按清单顺序、每批 3 个且上一批全部成功后再传下一批、单张专辑上限 50 首）
  4. 点「创建新专辑」：平台会自动填充专辑信息并自动生成专辑封面（脚本不自己生成/上传封面，
           只把平台没填的空项补上）
  5. 逐首展开「详情」，填写：
       歌曲版本 = 完整版
       曲风     = 流行
       语种     = 根据歌词自动判断（国语 / 粤语 / 英语）
       是否为AI音乐 = 否（config.json 的 song.ai_music；选「是」时才会填下面的生成工具和时间）
       AI生成工具 = 汽水妙响（仅 AI音乐=是 时）
       AI生成时间 = 当天（仅 AI音乐=是 时）
       歌词     = 同名 .lrc / .txt 文件内容（auto_upload 会清理成纯歌词）
  6. 填歌名 / 歌词时若页面出现「敏感词」提醒（如「检测到疑似敏感词」），自动把这首歌从上传列表删除再继续下一首；
           全部处理完后输出统计：计划多少首、成功上传多少首、敏感词删除多少首、失败多少首
  7. 全部填完后停在页面，由你人工检查并完成「下一步 / 提升歌曲收入 / 确认签约模式」

常用命令：
    python auto_upload.py                      # 启动弹窗选歌曲文件夹 → 自动上传
    python auto_upload.py --folder "D:\\歌曲"   # 不弹窗，直接用指定目录
    python auto_upload.py --no-dialog          # 不弹窗，用 config 的 songs_dir
    python auto_upload.py --album "专辑名称"     # 指定新专辑名（不指定则保留平台自动填的专辑名）
    python auto_upload.py --dry-run            # 弹窗选目录后只列清单、判断语种，不开浏览器
    python auto_upload.py --check              # 只检查浏览器登录状态
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from functools import cmp_to_key
from pathlib import Path
from typing import Callable, Optional

ENV_HOME = "TME_UPLOADER_HOME"
ENV_ROOT = "MUSIC_WORKBENCH_ROOT"
ENV_WORKBENCH = "TME_UPLOADER_WORKBENCH"


def default_business_root() -> Path:
    """与工作台一致的业务根解析：环境变量 > 向上探测 > 当前目录。"""
    env = os.environ.get(ENV_ROOT)
    if env and os.path.isdir(env):
        return Path(env).resolve()
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "pyproject.toml").is_file() and (parent / "data").is_dir():
            return parent
    return Path.cwd().resolve()


def default_home() -> Path:
    env = os.environ.get(ENV_HOME)
    if env and os.path.isdir(env):
        return Path(env).resolve()
    return default_business_root() / "data" / "uploader" / "tencent"


HOME = default_home()
CONFIG_FILE = HOME / "config.json"
# 与腾讯采集/登录统一内部 profile，绝不复制系统浏览器 profile
PROFILE_DIR = default_business_root() / "data" / "auth" / "tencent" / "profile"
DEBUG_DIR = HOME / "debug"
RAW_DIR = HOME / "raw"
AUTH_FILE = HOME / "auth.json"
DEBUG_FILE_LIMIT = 20


def workbench_mode() -> bool:
    """是否处于工作台协议模式（环境变量或 --workbench 置位）。"""
    return str(os.environ.get(ENV_WORKBENCH) or "").strip().lower() in ("1", "true", "yes")


def set_workbench_mode(enabled: bool) -> None:
    os.environ[ENV_WORKBENCH] = "1" if enabled else "0"
    if enabled:
        # 兜底禁止任何遗留 input() 调用在工作台模式下等待人工输入
        def _forbid_input(_prompt: str = "") -> str:
            raise RuntimeError("工作台模式禁止交互式输入")
        import builtins
        builtins.input = _forbid_input


def init_paths(
    home: str | Path | None = None,
    config: str | Path | None = None,
    profile_dir: str | Path | None = None,
    debug_dir: str | Path | None = None,
    raw_dir: str | Path | None = None,
    auth_file: str | Path | None = None,
) -> None:
    """统一初始化运行路径；运行数据绝不写入源码目录或 _MEIPASS。"""
    global HOME, CONFIG_FILE, PROFILE_DIR, DEBUG_DIR, RAW_DIR, AUTH_FILE
    HOME = Path(home).expanduser().resolve() if home else default_home()
    CONFIG_FILE = Path(config).expanduser().resolve() if config else HOME / "config.json"
    PROFILE_DIR = (
        Path(profile_dir).expanduser().resolve()
        if profile_dir
        else default_business_root() / "data" / "auth" / "tencent" / "profile"
    )
    DEBUG_DIR = Path(debug_dir).expanduser().resolve() if debug_dir else HOME / "debug"
    RAW_DIR = Path(raw_dir).expanduser().resolve() if raw_dir else HOME / "raw"
    AUTH_FILE = Path(auth_file).expanduser().resolve() if auth_file else HOME / "auth.json"

DEFAULT_CONFIG = {
    "url": "https://y.tencentmusic.com/#/user/manage/add",
    "songs_dir": "songs",
    "last_folder": "",           # 上次弹窗选择的文件夹（自动记住）
    "use_system_browser": True,     # True=直接复用本机 Chrome/Edge 已登录的账号（需先关掉那个浏览器）
    "browser_channel": "auto",      # auto / chrome / msedge（复用模式下 auto=自动挑最近在用的那个）
    "system_profile_dir": "",       # 复用哪个浏览器配置：留空=最近使用的（通常是 Default / Profile 1）
    "browser_profile": "browser_profile",  # use_system_browser=False 时的独立 profile 目录
    "headless": False,
    "upload_chunk": 3,              # 每批选择的文件数（最多 3 首，上一批全部成功后再传下一批）
    "upload_batch_pause": 5,        # 每批全部上传成功后，间隔多少秒再传下一批
    "max_songs": 50,                # 单张专辑上限
    "upload_timeout": 300,          # 等待上传完成的秒数
    "keep_open": True,              # 填完后保留浏览器，等你手动点下一步
    "album": {
        "name": "",                 # 留空则自动生成「AI音乐作品集 日期-时间」
        "intro": "本专辑收录了本批次上传的AI音乐作品，均由AI生成工具创作完成。",
        "type": "EP/Single",        # 专辑类型：EP/Single / 录音室专辑 / 合辑 ...
        "genre": "流行",
        "language": "auto",         # auto=按歌曲语种自动，或直接填 国语/粤语/英语
    },
    "song": {
        "version": "完整版",
        "genre": "流行",
        "language": "auto",         # auto=按歌词识别，或直接填 国语/粤语/英语
        "ai_music": "是",           # 工作台口径默认声明 AI 音乐
        "ai_tool": "汽水妙响"
    },
    "delete_sensitive": True,       # 敏感词提醒时自动删除该歌曲
    "test_count": 0,                # 测试首数（0 表示不限制）
    "allow_next_step": False,       # 工作台模式永不自动点「下一步」/提交
    "lang_map": {"国语": "国语", "粤语": "粤语", "英语": "英语"}
}

AUDIO_EXTS = {".mp3", ".wav", ".m4a"}
UNSUPPORTED_AUDIO_EXTS = {".flac", ".aac", ".ogg", ".wma"}
LYRIC_EXTS = [".lrc", ".txt"]
LANG_TAG_RE = re.compile(r"^(.*?)[@＠](国语|粤语|英语)$")
# 页面校验提示里出现这些词，视为歌名/歌词触发敏感词提醒（该歌曲会被删除）
SENSITIVE_RE = re.compile(r"敏感|违禁|违规")


def is_sensitive_text(text: str) -> bool:
    return bool(text and SENSITIVE_RE.search(str(text)))


QUIET = False


def log(msg: str) -> None:
    if not QUIET:
        print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def emit_marker(text: str) -> None:
    """工作台协议标记：始终输出（不受 QUIET 影响，仅 --list-json 不调用）。"""
    print(f"=== {text} ===", flush=True)


def safe_input(prompt: str = "") -> str:
    """工作台模式禁止交互式输入；独立运行保留原行为。"""
    if workbench_mode():
        raise RuntimeError("工作台模式禁止交互式输入")
    return input(prompt)


def wait_if_paused(flag_path: str) -> None:
    """协作式挂起：当前这首填完后停在下一首前，恢复后继续。"""
    if not flag_path:
        return
    warned = False
    while os.path.isfile(flag_path):
        if not warned:
            emit_marker("已挂起，等待继续")
            warned = True
        time.sleep(0.5)
    if warned:
        emit_marker("已继续上传")


def _browser_hwnds() -> set:
    """返回当前 Edge/Chrome 顶层窗口句柄（与番茄上传同口径）。"""
    if os.name != "nt":
        return set()
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    found = set()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _cb(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        try:
            h = kernel32.OpenProcess(0x1000, False, pid.value)
            if not h:
                return True
            try:
                buf = ctypes.create_unicode_buffer(260)
                size = wintypes.DWORD(260)
                if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                    if os.path.basename(buf.value).lower() in ("msedge.exe", "chrome.exe"):
                        found.add(int(hwnd))
            finally:
                kernel32.CloseHandle(h)
        except Exception:
            pass
        return True

    try:
        user32.EnumWindows(_cb, 0)
    except Exception:
        pass
    return found


def _new_browser_hwnd(before: set) -> int:
    candidates = _browser_hwnds() - set(before)
    if not candidates:
        return 0
    try:
        import ctypes
        from ctypes import wintypes
        def _area(hwnd):
            rect = wintypes.RECT()
            ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect))
            return max(0, rect.right - rect.left) * max(0, rect.bottom - rect.top)
        return max(candidates, key=_area)
    except Exception:
        return max(candidates)


def _minimize_hwnd(hwnd: int) -> bool:
    if not hwnd or os.name != "nt":
        return False
    try:
        import ctypes
        return bool(ctypes.windll.user32.ShowWindow(int(hwnd), 6))  # SW_MINIMIZE
    except Exception:
        return False


def _prune_debug(limit: int = DEBUG_FILE_LIMIT) -> None:
    """调试截图/HTML 数量上限，避免运行数据无限增长。"""
    if not DEBUG_DIR.is_dir():
        return
    try:
        files = [p for p in DEBUG_DIR.iterdir() if p.is_file() and p.suffix.lower() in (".png", ".html")]
        if len(files) <= limit:
            return
        files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        for old in files[limit:]:
            try:
                old.unlink()
            except OSError:
                pass
    except OSError:
        pass


# ----------------------------------------------------------------------------
# 配置
# ----------------------------------------------------------------------------
def deep_merge(base: dict, extra: dict) -> dict:
    out = dict(base)
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config(path: Path) -> dict:
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    if path.exists():
        try:
            user_cfg = json.loads(path.read_text(encoding="utf-8-sig"))
        except Exception as e:
            raise SystemExit(f"config.json 格式有误：{e}")
        cfg = deep_merge(cfg, user_cfg)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return cfg


# ----------------------------------------------------------------------------
# 歌词 / 语种
# ----------------------------------------------------------------------------
TS_RE = re.compile(r"\[\d{1,3}:\d{1,2}(?:[.:]\d{1,3})?\]")
META_RE = re.compile(
    r"^\[(ti|ar|al|au|by|offset|re|ve|length|kana|hash|sign|qq|total|id|la|lang)\s*:.*\]$", re.I
)

# 粤语常用字（出现 2 个以上基本可判定为粤语歌词）
CANTONESE_CHARS = set("嘅咗啲唔佢喺冇咁嚟睇畀嘢嗰乜咩哋啱嗌")
# 严格只收「繁体专用字」（简体歌词里不会出现这些字形），用于区分繁体/简体歌词
TRAD_ONLY_CHARS = set(
    "這裡們來時說會對開關愛與為無還進過遠邊聽寫讀誰嗎讓麼樣點當經題風雲龍鳳夢見覺語書車東門間問聞陽長"
    "個後發現實體應該學習練話聲溫傷離歸記憶歲燈願戀歡淚擁親臉龐雙轉壞滿緒揮悶卻窩飄懷趕霧蹤闊變諒羈縱"
    "彎絕訊虛謝牽掛終認識腳給沒兒從將處請"
)


def read_text(path: Path) -> str:
    data = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "big5"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="ignore")


_KEY_JUNK_RE = re.compile(r"[\s_\-–—·・.,，。、:：;；'\"‘’“”`()（）\[\]【】《》<>!?！？/\\|~]+")
# 歌词 txt 头部常见的元信息行（只在正文开始前的前几行剔除）
LYRIC_HEADER_RE = re.compile(
    r"^(曲风|风格|流派|日期|时间|语种|语言|时长|类型|音色|歌手|演唱|作词|作曲|编曲|混音|母带|制作|制作人|"
    r"歌曲|标题|歌名|BPM|调式|节奏|情绪|主题)\s*[:：]",
    re.I,
)
# [intro] / [verse 1] / [chorus] 这类段落标记（平台歌词只要纯歌词）
SECTION_RE = re.compile(
    r"^\[(intro|verse|chorus|bridge|outro|hook|pre[- ]?chorus|interlude|solo|instrumental|break|drop|refrain|main|ending)[^\]]*\]$",
    re.I,
)


def _match_key(s: str) -> str:
    """文件名 / 歌名归一化：统一全半角、忽略大小写，去掉空格、下划线、标点。
    这样 `Cheer Squad.mp3` 能匹配 `Cheer_Squad.txt`，`Rock & Roll` 能匹配 `Rock_&_Roll`。"""
    s = unicodedata.normalize("NFKC", s).lower()
    return _KEY_JUNK_RE.sub("", s)


def extract_lyrics(raw: str, is_lrc: bool, title: str = "") -> str:
    """得到平台歌词输入框要的纯歌词文本。

    - .lrc：去掉时间轴和 [ti:] [ar:] 等标签
    - .txt：去掉开头重复的歌名行、`曲风：xxx` / `日期：xxx` 等头部元信息行，以及 [intro] 这类段落标记
    """
    raw = raw.replace("\r\n", "\n").replace("\r", "\n")
    title_key = _match_key(title) if title else ""
    lines: list[str] = []
    started = False
    seen = 0
    for line in raw.split("\n"):
        s = line.strip()
        if not s:
            continue
        if is_lrc:
            if META_RE.match(s):
                continue
            s = TS_RE.sub("", s).strip()
            if not s:
                continue
            lines.append(s)
            continue
        if not started and seen < 12:
            seen += 1
            # 开头与歌名相同的一行（很多导出工具会先写一遍歌名）
            if title_key and _match_key(s) == title_key:
                continue
            if LYRIC_HEADER_RE.match(s):
                continue
        started = True
        if SECTION_RE.match(s):
            continue
        lines.append(s)
    return "\n".join(lines)


def detect_language(lyrics: str) -> str:
    """根据歌词判断 国语 / 粤语 / 英语。"""
    cjk = [c for c in lyrics if "\u4e00" <= c <= "\u9fff"]
    letters = sum(1 for c in lyrics if "a" <= c.lower() <= "z")
    cant = sum(1 for c in cjk if c in CANTONESE_CHARS)
    trad = sum(1 for c in cjk if c in TRAD_ONLY_CHARS)

    if cant >= 2:
        return "粤语"
    if len(cjk) >= 10 and trad >= 3 and trad / len(cjk) >= 0.12:
        return "粤语"
    if letters >= 15 and letters > len(cjk) * 1.5:
        return "英语"
    return "国语"


@dataclass
class Song:
    audio: Path
    lyrics_path: Optional[Path]
    title: str
    lang: str = "国语"
    lang_from_tag: bool = False
    lyrics: str = ""
    problems: list = None
    lyrics_src: str = ""
    deleted: bool = False          # 因敏感词提醒被脚本从上传列表删除
    delete_reason: str = ""
    pure_music: bool = False       # 纯音乐（无歌词），不走「歌词少于 10 字跳过」

    def __post_init__(self):
        if self.problems is None:
            self.problems = []


_NUM_RE = re.compile(r"(\d+)")


def _natural_key(s: str):
    return [int(t) if t.isdigit() else t.lower() for t in _NUM_RE.split(s)]


def _explorer_cmp(a: str, b: str) -> int:
    """按 Windows 资源管理器的名称排序规则比较（数字按数值、忽略大小写、中文按系统语言拼音序）。"""
    try:
        import ctypes
        fn = ctypes.windll.kernel32.CompareStringEx
        fn.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_wchar_p, ctypes.c_int,
                       ctypes.c_wchar_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        fn.restype = ctypes.c_int
        # LINGUISTIC_IGNORECASE(0x10) | SORT_DIGITSASNUMBERS(0x8)；locale=None 用当前用户区域
        r = fn(None, 0x10 | 0x8, a, -1, b, -1, None, None, 0)
        if r in (1, 2, 3):  # CSTR_LESS_THAN / EQUAL / GREATER_THAN
            return r - 2
    except Exception:
        pass
    ka, kb = _natural_key(a), _natural_key(b)
    return (ka > kb) - (ka < kb)


def explorer_sort(files):
    """按资源管理器里看到的顺序排序文件（同名比较时用原名兜底，保证稳定）。"""
    return sorted(files, key=cmp_to_key(lambda x, y: _explorer_cmp(x.name, y.name) or (x.name > y.name) - (x.name < y.name)))


# 常见的导出文件夹结构（如 2026-12-21/{songs,lyrics,covers}、导出_xxx/{音频,歌词,封面}）
AUDIO_DIR_NAMES = {"songs", "song", "audio", "music", "mp3", "音频", "歌曲", "音频文件", "歌曲文件"}
LYRIC_DIR_NAMES = {"lyrics", "lyric", "lrc", "歌词", "歌词文件", "词", "text", "txt"}


def _audio_files_in(d: Path) -> list[Path]:
    try:
        return explorer_sort([p for p in d.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXTS])
    except Exception:
        return []


def _subdirs(d: Path) -> list[Path]:
    try:
        return explorer_sort([p for p in d.iterdir() if p.is_dir()])
    except Exception:
        return []


def _find_layout(folder: Path) -> tuple[Path, Path]:
    """识别所选文件夹的布局，返回 (音频目录, 根目录)。

    支持两种常见结构：
    1. 扁平：音频、歌词直接放在所选目录里（原来的用法）
    2. 分目录：所选目录下有 songs/音频 子目录放音频，lyrics/歌词 子目录放歌词；
       如果用户直接选中了 songs/音频 子目录，也会自动把上一级当作根目录去找歌词。
    """
    folder = folder.resolve()
    if _audio_files_in(folder):
        parent = folder.parent
        # 直接选了 songs / 音频 子目录：上一级若有 歌词 目录或 meta.json，则以上一级为根
        has_lyric_sub = any(d.name.lower() in LYRIC_DIR_NAMES for d in _subdirs(parent))
        if parent != folder and (has_lyric_sub or (parent / "meta.json").is_file()):
            return folder, parent
        return folder, folder

    subs = _subdirs(folder)
    # 先看明确命名的音频目录（songs / 音频 / audio ...）
    for d in subs:
        if d.name.lower() in AUDIO_DIR_NAMES and _audio_files_in(d):
            return d, folder
    # 再按“哪个子目录里音频最多”兜底
    best, best_n = None, 0
    for d in subs:
        n = len(_audio_files_in(d))
        if n > best_n:
            best, best_n = d, n
    if best is not None:
        return best, folder
    return folder, folder


def _lyric_dirs(audio_dir: Path, root: Path) -> list[Path]:
    """歌词候选目录：音频目录本身、根目录、以及根/音频目录下命名为 lyrics / 歌词 的子目录。"""
    dirs: list[Path] = []

    def add(d: Path):
        if d.is_dir() and d not in dirs:
            dirs.append(d)

    add(audio_dir)
    add(root)
    for base in (root, audio_dir):
        for d in _subdirs(base):
            if d.name.lower() in LYRIC_DIR_NAMES:
                add(d)
    return dirs


def _lyric_index(dirs: list[Path]) -> tuple[dict[str, Path], dict[str, Path]]:
    """建立 歌词文件名 -> 路径 的索引：exact=小写原名；norm=去空格/下划线/标点后的归一化名。"""
    exact: dict[str, Path] = {}
    norm: dict[str, Path] = {}
    rank = {e.lower(): i for i, e in enumerate(LYRIC_EXTS)}  # .lrc 优先于 .txt
    for d in dirs:
        try:
            files = explorer_sort([p for p in d.iterdir() if p.is_file() and p.suffix.lower() in rank])
        except Exception:
            continue
        files.sort(key=lambda p: rank[p.suffix.lower()])  # 稳定排序：同目录里 .txt 不会压过 .lrc
        for p in files:
            ek = p.stem.lower()
            nk = _match_key(p.stem)
            exact.setdefault(ek, p)
            if nk:
                norm.setdefault(nk, p)
    return exact, norm


def _load_meta_lyrics(root: Path) -> dict[str, str]:
    """歌词 txt 缺失时的兜底：从导出目录的 meta.json 里按歌名取歌词。
    兼容 {"歌曲":[{"标题","歌词"}]} 和 {"meta":[{"songs":[{"Title","Lyrics"}]}]} 两种格式。"""
    out: dict[str, str] = {}
    bases = [root]
    if root.parent != root:
        bases.append(root.parent)
    for base in bases:
        p = base / "meta.json"
        if not p.is_file():
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8-sig"))
        except Exception:
            continue
        pairs: list[tuple[str, str]] = []
        if isinstance(data, dict):
            for it in data.get("歌曲") or []:
                if isinstance(it, dict):
                    pairs.append((str(it.get("标题") or it.get("Title") or ""), str(it.get("歌词") or it.get("Lyrics") or "")))
            for grp in data.get("meta") or []:
                if isinstance(grp, dict):
                    for it in grp.get("songs") or []:
                        if isinstance(it, dict):
                            pairs.append((str(it.get("Title") or it.get("标题") or ""), str(it.get("Lyrics") or it.get("歌词") or "")))
        for title, lyrics in pairs:
            k = _match_key(title)
            if k and lyrics.strip() and k not in out:
                out[k] = lyrics
        if out:
            break
    return out


PURE_MUSIC_MARK = "纯音乐"


def pure_music_meta_flags(root: Path) -> dict[str, bool]:
    """从 meta.json 读取「纯音乐」布尔标记（键为归一化标题）。"""
    meta_path = root / "meta.json"
    if not meta_path.is_file():
        return {}
    try:
        data = json.loads(meta_path.read_text(encoding="utf-8-sig"))
    except Exception:
        return {}
    out: dict[str, bool] = {}
    items = data.get("歌曲") if isinstance(data, dict) else None
    if isinstance(items, list):
        for item in items:
            if not isinstance(item, dict):
                continue
            key = _match_key(str(item.get("标题") or ""))
            if key and is_pure_music(item.get("纯音乐", item.get("pure_music", False))):
                out[key] = True
    return out


def is_pure_music(text: object) -> bool:
    """识别「纯音乐」布尔或「（纯音乐，无歌词）」等文本标注。"""
    if isinstance(text, bool):
        return text
    if text is None:
        return False
    if isinstance(text, (int, float)):
        return bool(text)
    s = str(text).strip().lower()
    return s in ("true", "1", "yes", "y") or PURE_MUSIC_MARK in s


def scan_songs(folder: Path, limit: int) -> list[Song]:
    if not folder.exists():
        raise SystemExit(f"歌曲目录不存在：{folder}")
    audio_dir, root = _find_layout(folder)
    audio_files = _audio_files_in(audio_dir)
    if not audio_files:
        return []
    ldirs = _lyric_dirs(audio_dir, root)
    exact, norm = _lyric_index(ldirs)

    # 统计一下所选目录里被忽略的 flac 等（只提示直接放在音频目录里的）
    try:
        for p in explorer_sort(list(audio_dir.iterdir())):
            if p.is_file() and p.suffix.lower() in UNSUPPORTED_AUDIO_EXTS:
                log(f"[跳过] {p.name}：平台仅支持 mp3 / wav / m4a")
    except Exception:
        pass

    meta: Optional[dict[str, str]] = None
    pure_flags = pure_music_meta_flags(root)
    songs: list[Song] = []
    for audio in audio_files:
        stem = audio.stem
        tag_lang = None
        m = LANG_TAG_RE.match(stem)
        if m:
            stem, tag_lang = m.group(1).strip(), m.group(2)

        # 先按原名（忽略大小写）找，再按归一化名找（空格 ↔ 下划线、中英文标点差异）
        lyric_path = None
        for key in (audio.stem.lower(), stem.lower()):
            lyric_path = exact.get(key)
            if lyric_path:
                break
        if lyric_path is None:
            for key in (_match_key(audio.stem), _match_key(stem)):
                lyric_path = norm.get(key)
                if lyric_path:
                    break

        stem_pure = is_pure_music(stem)
        if stem_pure:
            stem = re.sub(
                r"[@＠]纯音乐|（纯音乐[，,]\s*无歌词）|\(纯音乐[^)]*\)",
                "", stem,
            ).strip() or stem
        song = Song(audio=audio, lyrics_path=lyric_path, title=stem)
        text: Optional[str] = None
        pure = (
            stem_pure
            or is_pure_music(audio.stem)
            or pure_flags.get(_match_key(stem) or "", False)
            or pure_flags.get(_match_key(audio.stem) or "", False)
        )
        if lyric_path is not None:
            raw = read_text(lyric_path)
            if is_pure_music(raw):
                pure = True
            else:
                text = extract_lyrics(raw, is_lrc=lyric_path.suffix.lower() == ".lrc", title=stem)
                song.lyrics_src = lyric_path.name
        else:
            if meta is None:
                meta = _load_meta_lyrics(root)
            mk = _match_key(audio.stem) or _match_key(stem)
            if meta and mk in meta:
                if is_pure_music(meta[mk]):
                    pure = True
                else:
                    text = extract_lyrics(meta[mk], is_lrc=False, title=stem)
                    song.lyrics_src = "meta.json"
                    log(f"[提示] {audio.name}：没找到同名歌词文件，已改用 meta.json 里的歌词")

        if pure:
            # 纯音乐：允许无歌词，不套用「歌词少于 10 字跳过」规则
            song.pure_music = True
            song.lyrics = ""
            song.lang = tag_lang or "国语"
            song.lang_from_tag = bool(tag_lang)
        elif text is None:
            song.problems.append("缺少同名歌词文件（.lrc 或 .txt）")
        else:
            body = text.strip()
            if len(body) < 10:
                song.problems.append(f"歌词内容过短（{len(body)} 字，平台要求 10-20000 字）")
            if len(text) > 20000:
                song.problems.append(f"歌词超过 20000 字（{len(text)} 字），请精简后重试")
            song.lyrics = text
            if tag_lang:
                song.lang, song.lang_from_tag = tag_lang, True
            else:
                song.lang = detect_language(text)
        if song.problems:
            log(f"[跳过] {audio.name}：{'；'.join(song.problems)}")
            continue
        songs.append(song)

    if len(songs) > limit:
        log(f"[提示] 共 {len(songs)} 首可上传，本次只处理前 {limit} 首（单张专辑上限 {limit} 首）")
        songs = songs[:limit]
    return songs


# ----------------------------------------------------------------------------
# Playwright 页面操作
# ----------------------------------------------------------------------------
def first_visible(loc):
    try:
        n = loc.count()
    except Exception:
        return None
    for i in range(min(n, 12)):
        el = loc.nth(i)
        try:
            if el.is_visible():
                return el
        except Exception:
            continue
    return None


def wait_visible(loc, timeout: float = 8.0):
    end = time.time() + timeout
    while time.time() < end:
        el = first_visible(loc)
        if el is not None:
            return el
        time.sleep(0.2)
    return None


def form_item(root, label: str):
    """按标签文字精确定位一个 BaseFormItem 行容器。"""
    pat = re.compile(r"^\s*" + re.escape(label) + r"\s*$")
    labels = root.locator(".base-form-item__label").filter(has_text=pat)
    try:
        n = labels.count()
    except Exception:
        n = 0
    for i in range(n):
        lab = labels.nth(i)
        try:
            if lab.is_visible():
                return lab.locator(
                    "xpath=ancestor::div[contains(concat(' ', normalize-space(@class), ' '), ' base-form-item ')][1]"
                )
        except Exception:
            continue
    return None


class Filler:
    def __init__(self, page, cfg: dict):
        self.page = page
        self.cfg = cfg
        self.deleted_songs: list[tuple[Song, str]] = []
        # 记录敏感词校验请求（/sensitive/word）的发出与完成，用于等异步校验返回
        self._sens_started = 0
        self._sens_seen = 0
        self._sens_last = 0.0
        self._sens_hooked = False
        self._hook_sensitive_requests()

    def _hook_sensitive_requests(self) -> None:
        if self._sens_hooked:
            return
        self._sens_hooked = True

        def on_start(req):
            try:
                if "sensitive" in (req.url or "").lower():
                    self._sens_started += 1
            except Exception:
                pass

        def on_done(_req):
            try:
                if "sensitive" in (_req.url or "").lower():
                    self._sens_seen += 1
                    self._sens_last = time.time()
            except Exception:
                pass

        try:
            self.page.on("request", on_start)
            self.page.on("requestfinished", on_done)
            self.page.on("requestfailed", on_done)
        except Exception:
            pass

    # ---------- 调试留档 ----------
    def shot(self, name: str) -> None:
        try:
            DEBUG_DIR.mkdir(parents=True, exist_ok=True)
            self.page.screenshot(path=str(DEBUG_DIR / f"{name}.png"), full_page=True)
            _prune_debug()
        except Exception:
            pass

    def dump_html(self, name: str) -> None:
        try:
            DEBUG_DIR.mkdir(parents=True, exist_ok=True)
            (DEBUG_DIR / f"{name}.html").write_text(self.page.content(), encoding="utf-8")
            _prune_debug()
        except Exception:
            pass

    def page_error(self) -> Optional[str]:
        loc = self.page.locator(".el-message--error:visible")
        try:
            if loc.count():
                return loc.first.inner_text().strip()
        except Exception:
            pass
        return None

    def collect_errors(self, root, limit: int = 8) -> list[str]:
        """收集表单里当前可见的红色校验提示。"""
        out: list[str] = []
        try:
            loc = root.locator(".base-form-item__error")
            n = loc.count()
            for i in range(min(n, limit * 3)):
                el = loc.nth(i)
                try:
                    if el.is_visible():
                        t = el.inner_text().strip()
                        if t and t not in out:
                            out.append(t)
                except Exception:
                    continue
        except Exception:
            pass
        return out[:limit]

    # ---------- 基础控件 ----------
    def select_radio(self, root, text: str, timeout: float = 6.0) -> bool:
        end = time.time() + timeout
        while time.time() < end:
            labels = root.locator("label.el-radio")
            try:
                n = labels.count()
            except Exception:
                n = 0
            for i in range(min(n, 30)):
                el = labels.nth(i)
                try:
                    if not el.is_visible():
                        continue
                    if el.inner_text().strip() != text:
                        continue
                    cls = el.get_attribute("class") or ""
                    if "is-checked" in cls:
                        return True
                    if "is-disabled" in cls:
                        return False
                    el.scroll_into_view_if_needed(timeout=1000)
                    el.click(timeout=2000)
                    time.sleep(0.25)
                    if "is-checked" in (el.get_attribute("class") or ""):
                        return True
                    # 兜底：点可见的 radio 圆圈
                    circle = el.locator(".el-radio__inner")
                    if circle.count():
                        circle.first.click(timeout=1500)
                        time.sleep(0.2)
                        if "is-checked" in (el.get_attribute("class") or ""):
                            return True
                except Exception:
                    continue
            time.sleep(0.2)
        return False

    def choose_radio_in_item(self, root, item_label: str, radio_text: str) -> bool:
        item = form_item(root, item_label)
        if item is not None:
            if self.select_radio(item, radio_text, timeout=5):
                return True
        # 兜底：局部范围直接找 radio
        return self.select_radio(root, radio_text, timeout=3)

    def select_dropdown(self, root, placeholder: str, option: str, timeout: float = 8.0,
                        only_if_empty: bool = False) -> tuple[bool, str]:
        inp = wait_visible(root.locator(f"input[placeholder='{placeholder}']"), timeout=min(timeout, 6))
        if inp is None:
            return False, f"未找到下拉框[{placeholder}]"
        if only_if_empty:
            try:
                cur0 = inp.input_value().strip()
            except Exception:
                cur0 = ""
            if cur0:
                return True, cur0
        try:
            inp.scroll_into_view_if_needed(timeout=1500)
            inp.click(timeout=2000)
        except Exception as e:
            return False, f"点击下拉框[{placeholder}]失败: {e}"
        time.sleep(0.35)

        clicked = False
        end = time.time() + timeout
        while time.time() < end and not clicked:
            items = self.page.locator(".el-select-dropdown:visible .el-select-dropdown__item")
            try:
                n = items.count()
            except Exception:
                n = 0
            for i in range(n):
                it = items.nth(i)
                try:
                    if it.inner_text().strip() != option:
                        continue
                    if "is-disabled" in (it.get_attribute("class") or ""):
                        continue
                    it.scroll_into_view_if_needed(timeout=1000)
                    it.click(timeout=2000)
                    clicked = True
                    break
                except Exception:
                    continue
            if not clicked:
                # 兜底：页面可见的精确文本（比如「最近选择」里的快捷标签）
                cand = self.page.get_by_text(option, exact=True)
                try:
                    m = cand.count()
                except Exception:
                    m = 0
                for i in range(m - 1, -1, -1):
                    el = cand.nth(i)
                    try:
                        if el.is_visible():
                            el.click(timeout=1500)
                            clicked = True
                            break
                    except Exception:
                        continue
            if not clicked:
                time.sleep(0.25)

        if not clicked:
            try:
                self.page.keyboard.press("Escape")
            except Exception:
                pass
            return False, f"下拉框[{placeholder}]没有选项「{option}」"
        time.sleep(0.3)
        try:
            val = inp.input_value().strip()
        except Exception:
            val = ""
        if val and val != option:
            return False, f"下拉框[{placeholder}]选完后显示为「{val}」，期望「{option}」"
        return True, val or option

    def fill_input(self, root, placeholder: str, value: str, only_if_empty: bool = False,
                   timeout: float = 5.0) -> tuple[bool, str]:
        inp = wait_visible(root.locator(f"input[placeholder='{placeholder}']"), timeout=timeout)
        if inp is None:
            return False, f"未找到输入框[{placeholder}]"
        try:
            cur = inp.input_value()
        except Exception:
            cur = ""
        if only_if_empty and cur.strip():
            return True, cur.strip()
        if cur == value:
            return True, value
        inp.scroll_into_view_if_needed(timeout=1500)
        inp.click(timeout=2000)
        inp.fill(value, timeout=3000)
        time.sleep(0.15)
        return True, inp.input_value()

    def fill_textarea(self, root, placeholder: str, value: str, timeout: float = 5.0,
                      only_if_empty: bool = False) -> tuple[bool, str]:
        ta = wait_visible(root.locator(f"textarea[placeholder='{placeholder}']"), timeout=timeout)
        if ta is None:
            return False, f"未找到文本框[{placeholder}]"
        if only_if_empty:
            try:
                cur0 = ta.input_value().strip()
            except Exception:
                cur0 = ""
            if cur0:
                return True, f"保留已有内容 {len(cur0)} 字"
        ta.scroll_into_view_if_needed(timeout=1500)
        ta.click(timeout=2000)
        ta.fill(value, timeout=5000)
        time.sleep(0.2)
        cur = ta.input_value()
        return (cur.strip() == value.strip()), f"已输入 {len(cur)} 字"

    # ---------- 登录 ----------
    def wait_ready(self, timeout: float = 15.0) -> bool:
        """上传页就绪标志：上传区域或顶部上传 input 出现（文件 input 通常被 CSS 隐藏）。"""
        end = time.time() + timeout
        while time.time() < end:
            try:
                if first_visible(self.page.locator(".upload-song__box")) is not None:
                    return True
                if self.page.locator("input.upload-content-input.is-top").count() > 0:
                    return True
            except Exception:
                pass
            time.sleep(0.4)
        return False

    # ---------- 上传 ----------
    # 上传页的 songUploader 要等 /openapi/musician/production/query 返回后才创建；
    # 之前点上传只会弹「数据加载中，请稍后上传」且不传文件。这里读 Vue 实例判断真正就绪。
    _UPLOADER_JS = r"""
    () => {
      const box = document.querySelector('.upload-song__box');
      const inp = document.querySelector('.upload-content-input.is-top');
      const el = box || inp;
      const app = document.querySelector('#app');
      const isVue = !!(window.Vue || (el && el.__vue__) || (app && app.__vue__) ||
                       document.querySelector('[data-v-app]'));
      if (!el) return {is_vue: isVue, present: false, ready: false};
      let vm = el.__vue__, hops = 0, holder = null;
      while (vm && hops < 15) {
        if ('songUploader' in vm || 'songUploaderReady' in vm) { holder = vm; break; }
        vm = vm.$parent; hops++;
      }
      return {is_vue: isVue, present: true,
              ready: !!(holder && holder.songUploader),
              disposed: !!(holder && holder.songUploaderDisposed)};
    }
    """

    def uploader_state(self) -> dict:
        try:
            return self.page.evaluate(self._UPLOADER_JS) or {}
        except Exception:
            return {}

    def uploader_loading_toast(self) -> bool:
        """上传组件未就绪时，平台会弹出 el-message：数据加载中，请稍后上传。"""
        try:
            msgs = self.page.locator(".el-message")
            for i in range(min(msgs.count(), 6)):
                try:
                    if "数据加载中" in msgs.nth(i).inner_text():
                        return True
                except Exception:
                    continue
        except Exception:
            pass
        return False

    def wait_uploader_ready(self, timeout: float = 30.0) -> bool:
        """等上传组件 songUploader 初始化完成；非 Vue 页面（模拟测试页）直接放行。"""
        end = time.time() + timeout
        while time.time() < end:
            st = self.uploader_state()
            if not st.get("is_vue"):
                return True
            if st.get("ready"):
                return True
            time.sleep(0.4)
        return False

    def set_audio_files(self, files: list[str]) -> None:
        """往顶部上传区塞文件（input 可能是隐藏的，直接 set_input_files 即可触发 change）。"""
        page = self.page
        inp = page.locator("input.upload-content-input.is-top")
        try:
            if inp.count() == 0:
                inp = page.locator("input[type=file][accept*='audio']")
            if inp.count() > 0:
                inp.first.set_input_files(files)
                return
        except Exception:
            pass
        # 兜底：点击上传区 -> 系统文件选择器
        with page.expect_file_chooser(timeout=8000) as fc:
            page.locator(".upload-song__box").first.click()
        fc.value.set_files(files)

    def song_upload_states(self):
        """读取真实页面的 songList 状态（模拟测试页没有 Vue 时返回 None）。"""
        js = r"""
        () => {
          const starts = ['.upload-song__box', '.upload-content-input.is-top', '.upload-song__row'];
          let holder = null;
          for (const s of starts) {
            const el = document.querySelector(s);
            if (!el) continue;
            let vm = el.__vue__, hops = 0;
            while (vm && hops < 20) {
              if (Array.isArray(vm.songList) && ('songUploader' in vm || 'songUploaderReady' in vm)) {
                holder = vm; break;
              }
              vm = vm.$parent; hops++;
            }
            if (holder) break;
          }
          if (!holder) return null;
          return holder.songList.map(s => ({
            status: s.uploadStatus || '',
            err: s.uploadErrorMsg || '',
            name: s.fileName || s.songName || s.name || '',
            progress: typeof s.progress === 'number' ? s.progress : null
          }));
        }
        """
        try:
            data = self.page.evaluate(js)
        except Exception:
            return None
        return data if isinstance(data, list) else None

    def wait_upload_done(self, expected: int) -> None:
        timeout = float(self.cfg.get("upload_timeout", 300))
        end = time.time() + timeout
        last_note = 0.0
        toast_since = None
        while time.time() < end:
            err = self.page_error()
            if err:
                raise RuntimeError(f"上传过程报错：{err}")
            rows = self.page.locator(".upload-song__row")
            try:
                n = rows.count()
            except Exception:
                n = 0
            if n < expected:
                if self.uploader_loading_toast():
                    if toast_since is None:
                        toast_since = time.time()
                    elif time.time() - toast_since > 8:
                        raise RuntimeError("平台一直提示「数据加载中，请稍后上传」，音频没有开始上传")
                else:
                    toast_since = None
            if n >= expected:
                states = self.song_upload_states()
                if states is not None and len(states) >= expected:
                    # 真实页面：以 Vue 的 uploadStatus 为准（ing 上传中 / checking 检测中 / success 完成）
                    busy = False
                    bad = []
                    for i, st in enumerate(states[:expected]):
                        s = st.get("status") or ""
                        if s in ("ing", "checking", ""):
                            busy = True
                            break
                        if s == "exception":
                            bad.append(f"{st.get('name') or ('第%d首' % (i + 1))}：{st.get('err') or '上传失败'}")
                        elif s == "stop":
                            bad.append(f"{st.get('name') or ('第%d首' % (i + 1))}：上传中断/已暂停")
                    if not busy:
                        if bad:
                            raise RuntimeError("音频上传失败：" + " | ".join(bad))
                        return
                else:
                    # 模拟测试页 / 读不到 Vue：退回页面上可见文字判断
                    busy = False
                    bad = []
                    for i in range(n):
                        try:
                            txt = rows.nth(i).inner_text()
                        except Exception:
                            continue
                        if ("上传中" in txt) or ("检测中" in txt):
                            busy = True
                            break
                        if ("重新上传" in txt) or ("继续上传" in txt):
                            bad.append(txt.replace("\n", " ")[:60])
                    if not busy:
                        if bad:
                            raise RuntimeError("音频上传失败：" + " | ".join(bad))
                        return
            if time.time() - last_note > 15:
                log(f"    上传中… 已出现 {n}/{expected} 个曲目")
                last_note = time.time()
            time.sleep(0.8)
        raise RuntimeError(f"等待音频上传超时（{timeout:.0f}s），当前出现 {self.page.locator('.upload-song__row').count()}/{expected} 个曲目")

    def upload_audio(self, songs: list[Song]) -> None:
        page = self.page
        # 每批最多 3 首：上一批 3 首全部上传成功后再传下一批，降低同时上传导致失败的概率
        chunk = max(1, min(int(self.cfg.get("upload_chunk", 3)), 3))
        pause = max(0.0, float(self.cfg.get("upload_batch_pause", 5)))
        log(f"  每批最多 {chunk} 首，等这一批全部上传成功后再传下一批…")
        log("  等待上传组件初始化…")
        if not self.wait_uploader_ready(60):
            self.shot("uploader_not_ready")
            raise RuntimeError("上传组件长时间未就绪（页面可能一直提示「数据加载中」），请检查网络后重试")
        for start in range(0, len(songs), chunk):
            batch = songs[start:start + chunk]
            if start > 0:
                # 上一批传完后上传区仍在（文案变为「继续上传歌曲」），等它恢复可点
                wait_visible(page.locator(".upload-song__box"), timeout=10)
                self.wait_uploader_ready(20)
            files = [str(s.audio) for s in batch]
            picked = False
            for attempt in range(1, 4):
                self.set_audio_files(files)
                time.sleep(0.7)
                if not self.uploader_loading_toast():
                    picked = True
                    break
                log(f"  页面提示「数据加载中，请稍后上传」，等上传组件就绪后重试（第 {attempt} 次）…")
                self.wait_uploader_ready(30)
                time.sleep(1.0)
            if not picked:
                self.shot("uploader_still_loading")
                raise RuntimeError("文件已选择但平台仍提示「数据加载中，请稍后上传」，上传组件未就绪，请稍后重试")
            log(f"  已选择 {len(batch)} 个文件：{', '.join(s.audio.name for s in batch)}")
            self.wait_upload_done(start + len(batch))
            log(f"  本批 {len(batch)} 首全部上传成功（累计 {start + len(batch)}/{len(songs)}）")
            if start + len(batch) < len(songs):
                if pause > 0:
                    log(f"  等待 {pause:.0f} 秒后再传下一批…")
                time.sleep(pause)

    # ---------- 歌曲行 ----------
    def row_for(self, idx: int, song: Song):
        rows = self.page.locator(".upload-song__row")
        try:
            n = rows.count()
        except Exception:
            n = 0
        # 上传顺序与文件顺序一致，优先按序号取行；若平台没按顺序排列，再按歌名/文件名找
        if idx < n:
            cand = rows.nth(idx)
            try:
                txt = cand.inner_text()
                if song.title in txt or song.audio.stem in txt or song.audio.name in txt:
                    return cand
            except Exception:
                return cand
        for key in (song.title, song.audio.stem, song.audio.name):
            try:
                alt = rows.filter(has_text=key)
                if alt.count():
                    return alt.first
            except Exception:
                continue
        if idx < n:
            log(f"  [提示] 第 {idx + 1} 行文字里没看到「{song.title}」，仍按上传顺序取第 {idx + 1} 行")
            return rows.nth(idx)
        raise RuntimeError(f"找不到曲目行：{song.title}（当前页面共 {n} 行）")

    def expand_row(self, row):
        box = row.locator("xpath=..")
        exp = box.locator(".upload-song__expand").first
        try:
            if exp.is_visible():
                return exp
        except Exception:
            pass
        btn = row.locator(".upload-song__column.detail .btn")
        btn.scroll_into_view_if_needed(timeout=2000)
        btn.click(timeout=3000)
        exp.wait_for(state="visible", timeout=8000)
        time.sleep(0.35)
        return exp

    def collapse_row(self, row) -> None:
        try:
            btn = row.locator(".upload-song__column.detail .btn")
            if btn.count() and btn.first.is_visible():
                btn.first.click(timeout=2000)
                time.sleep(0.15)
        except Exception:
            pass

    # ---------- 敏感词提醒 / 删除歌曲 ----------
    def sensitive_notices(self, exp) -> list[str]:
        """当前展开的歌曲里出现的敏感词提醒（表单红字 / 全局 toast / 弹窗）。"""
        found: list[str] = []

        def add(text: str) -> None:
            t = (text or "").strip()
            if t and is_sensitive_text(t) and t not in found:
                found.append(t)

        try:
            for t in self.collect_errors(exp, limit=12):
                add(t)
        except Exception:
            pass
        for sel in (".el-message", ".el-message-box", ".el-notification"):
            try:
                loc = self.page.locator(sel)
                n = loc.count()
                for i in range(min(n, 8)):
                    el = loc.nth(i)
                    if el.is_visible():
                        add(el.inner_text())
            except Exception:
                continue
        return found

    def wait_sensitive_check(self, exp, mark: tuple[int, int], max_wait: float = 3.0) -> list[str]:
        """等歌名/歌词的异步敏感词校验返回；发现提醒立即返回，没有提醒则等请求安静后返回空。"""
        mark_started, mark_seen = mark
        start = time.time()
        while True:
            hits = self.sensitive_notices(exp)
            if hits:
                return hits
            now = time.time()
            if now - start >= max_wait:
                return []
            if self._sens_started > mark_started:
                # 已发出敏感词校验请求：等所有请求结束并静默 0.7s
                if self._sens_seen >= self._sens_started and now - self._sens_last >= 0.7:
                    return self.sensitive_notices(exp)
            elif now - start >= 0.6:
                # 没观察到敏感词请求（校验未触发或页面结构不同）：短等后返回
                return []
            self.page.wait_for_timeout(120)

    def delete_row(self, row, song: Song) -> tuple[bool, str]:
        """点歌曲行的「删除」并在确认框里确认，等该行从列表消失。"""
        page = self.page
        try:
            before = page.locator(".upload-song__row").count()
        except Exception:
            before = 0

        btn = None
        # 删除按钮要等文件 sha1 生成后才出现，稍等重试
        end = time.time() + 5.0
        while time.time() < end:
            try:
                cand = row.locator(".upload-song__column.delete .btn")
                if cand.count() and cand.first.is_visible():
                    btn = cand.first
                    break
            except Exception:
                pass
            try:
                alt = row.locator(".btn").filter(has_text=re.compile(r"删除"))
                if alt.count() and alt.first.is_visible():
                    btn = alt.first
                    break
            except Exception:
                pass
            page.wait_for_timeout(150)
        if btn is None:
            return False, "找不到该歌曲的「删除」按钮"

        try:
            btn.scroll_into_view_if_needed(timeout=1500)
            btn.click(timeout=3000)
        except Exception as e:
            return False, f"点击删除失败: {e}"

        box = wait_visible(page.locator(".el-message-box"), timeout=5)
        clicked = False
        if box is not None:
            try:
                btns = box.locator(".el-message-box__btns button")
                n = btns.count()
            except Exception:
                n = 0
            for i in range(n):
                b = btns.nth(i)
                try:
                    if b.is_visible() and "删除" in b.inner_text():
                        b.click(timeout=2000)
                        clicked = True
                        break
                except Exception:
                    continue
            if not clicked:
                try:
                    b = box.locator(".el-message-box__btns .el-button--primary").first
                    if b.is_visible():
                        b.click(timeout=2000)
                        clicked = True
                except Exception:
                    pass
        if not clicked:
            # 兜底：确认框默认焦点在「删除」上，回车确认
            try:
                page.keyboard.press("Enter")
                clicked = True
            except Exception:
                pass

        end = time.time() + 4.0
        while time.time() < end:
            page.wait_for_timeout(120)
            try:
                now_n = page.locator(".upload-song__row").count()
            except Exception:
                now_n = before
            if before > 0 and now_n < before:
                # 等确认框关闭动画结束
                try:
                    wait_gone = time.time() + 1.5
                    while time.time() < wait_gone and first_visible(page.locator(".el-message-box")) is not None:
                        page.wait_for_timeout(100)
                except Exception:
                    pass
                return True, ""
        return False, "确认删除后列表里的歌曲行数没有减少"

    # ---------- 单首歌表单 ----------
    def fill_song(self, exp, song: Song) -> list[str]:
        errs: list[str] = []
        scfg = self.cfg["song"]
        lang_pref = str(scfg.get("language") or "auto").strip()
        base_lang = song.lang if lang_pref.lower() == "auto" else lang_pref
        lang_name = self.cfg.get("lang_map", {}).get(base_lang, base_lang)
        mark = (self._sens_started, self._sens_seen)

        # 1) 歌曲名（正常情况下上传后自动带入，为空才补；补完 / 已带入都触发一次失焦校验以便发现敏感词）
        ok, detail = self.fill_input(exp, "请输入歌曲名称，最多60字", song.title, only_if_empty=True)
        if not ok:
            errs.append(f"歌曲名: {detail}")
        else:
            name_el = first_visible(exp.locator("input[placeholder='请输入歌曲名称，最多60字']"))
            if name_el is not None:
                try:
                    name_el.scroll_into_view_if_needed(timeout=1500)
                    name_el.click(timeout=2000)
                    name_el.press("Tab")
                    time.sleep(0.15)
                except Exception:
                    pass

        # 2) 歌曲版本
        if not self.choose_radio_in_item(exp, "歌曲版本", scfg["version"]):
            errs.append(f"歌曲版本「{scfg['version']}」未选中")

        # 3) 曲风
        ok, detail = self.select_dropdown(exp, "请选择曲风", scfg["genre"])
        if not ok:
            errs.append(f"曲风: {detail}")

        # 4) 语种
        ok, detail = self.select_dropdown(exp, "请选择语种", lang_name)
        if not ok:
            errs.append(f"语种: {detail}")

        # 5) 是否为AI音乐（当前配置：是 / 否）
        if not self.choose_radio_in_item(exp, "是否为AI音乐", scfg["ai_music"]):
            errs.append(f"是否为AI音乐「{scfg['ai_music']}」未选中")

        ai_yes = str(scfg.get("ai_music", "否")).strip().lower() in ("是", "true", "1", "yes", "y")
        # 6/7) AI生成工具 / 生成时间：只有「是否为AI音乐 = 是」时平台才显示这两项并校验必填
        if ai_yes:
            # 6) AI生成工具（是选完后才出现）
            tool_inp = wait_visible(exp.locator("input[placeholder='请选择或填写您的生成工具名称']"), timeout=8)
            if tool_inp is None:
                errs.append("AI生成工具输入框未出现")
            else:
                try:
                    tool_inp.scroll_into_view_if_needed(timeout=1500)
                    tool_inp.click(timeout=2000)
                    tool_inp.fill(scfg["ai_tool"], timeout=3000)
                    time.sleep(0.6)
                    chosen = False
                    # 等联想下拉出现并点选
                    end = time.time() + 5
                    while time.time() < end and not chosen:
                        for sel in (".ai-tool-autocomplete-popper:visible li",
                                    ".el-autocomplete-suggestion:visible li"):
                            items = self.page.locator(sel)
                            try:
                                n = items.count()
                            except Exception:
                                n = 0
                            for i in range(n):
                                it = items.nth(i)
                                try:
                                    if scfg["ai_tool"] in it.inner_text():
                                        it.click(timeout=1500)
                                        chosen = True
                                        break
                                except Exception:
                                    continue
                            if chosen:
                                break
                        if not chosen:
                            time.sleep(0.25)
                    if not chosen:
                        # 兜底：键盘回车（触发 handleAiToolEnter）+ 失焦提交手填值
                        tool_inp.press("ArrowDown")
                        tool_inp.press("Enter")
                        time.sleep(0.3)
                    cur = tool_inp.input_value().strip()
                    if cur != scfg["ai_tool"]:
                        tool_inp.click(timeout=2000)
                        tool_inp.fill(scfg["ai_tool"], timeout=3000)
                        tool_inp.press("Tab")
                        time.sleep(0.3)
                        cur = tool_inp.input_value().strip()
                    if cur != scfg["ai_tool"]:
                        errs.append(f"AI生成工具显示为「{cur}」，期望「{scfg['ai_tool']}」")
                except Exception as e:
                    errs.append(f"AI生成工具填写异常: {e}")

            # 7) AI生成时间 = 当天
            time_inp = wait_visible(exp.locator("input[placeholder='请选择生成时间']"), timeout=8)
            if time_inp is None:
                errs.append("AI生成时间输入框未出现")
            else:
                try:
                    time_inp.scroll_into_view_if_needed(timeout=1500)
                    time_inp.click(timeout=2000)
                    panel = wait_visible(self.page.locator(".el-picker-panel.el-date-picker:visible"), timeout=5)
                    if panel is None:
                        errs.append("日期面板未弹出")
                    else:
                        cell = first_visible(panel.locator("td.available.today"))
                        if cell is None:
                            cell = first_visible(panel.locator("td.today"))
                        if cell is None:
                            errs.append("日期面板里找不到今天")
                        else:
                            cell.click(timeout=2000)
                            time.sleep(0.4)
                        val = time_inp.input_value().strip()
                        today = datetime.now().strftime("%Y-%m-%d")
                        if val != today:
                            errs.append(f"AI生成时间显示为「{val}」，期望「{today}」")
                except Exception as e:
                    errs.append(f"AI生成时间选择异常: {e}")

        # 8) 歌词（纯音乐无需填写，也不触发「歌词少于 10 字」平台校验）
        if song.pure_music:
            log(f"    《{song.title}》为纯音乐，跳过歌词填写")
        else:
            try:
                ta = wait_visible(exp.locator("textarea[placeholder*='歌词内容需要']"), timeout=5)
                if ta is None:
                    ta = first_visible(exp.locator(".dynamic-lyric-input textarea"))
                if ta is None:
                    errs.append("找不到歌词输入框")
                else:
                    ta.scroll_into_view_if_needed(timeout=1500)
                    ta.click(timeout=2000)
                    ta.fill(song.lyrics, timeout=5000)
                    ta.press("Tab")
                    time.sleep(0.6)
                    got = ta.input_value()
                    if got.strip() != song.lyrics.strip():
                        errs.append(f"歌词写入不一致（写入 {len(song.lyrics)} 字，框内 {len(got)} 字）")
                    # 歌词错别字提示弹层：选择忽略，不自动改词
                    tip = first_visible(self.page.locator(".lyric-typos_wrapper:visible"))
                    if tip is not None:
                        ignore = first_visible(tip.get_by_role("button", name="忽略"))
                        if ignore is not None:
                            ignore.click()
                            log("    出现疑似错别字提示，已点「忽略」")
            except Exception as e:
                errs.append(f"歌词填写异常: {e}")

        # 等异步校验（重名、敏感词、歌词检测等）返回后收集页面上的红色提示 / 敏感词提醒
        hits = self.wait_sensitive_check(exp, mark)
        for t in self.collect_errors(exp):
            if not any(t in e for e in errs):
                errs.append(f"页面校验: {t}")
        for t in hits:
            if not any(t in e or e in t for e in errs):
                errs.append(f"敏感词提醒: {t}")

        return errs

    # ---------- 专辑 ----------
    def setup_album(self, album_name: str, album_lang: str, force_name: bool = False) -> list[str]:
        page = self.page
        errs: list[str] = []
        acfg = self.cfg["album"]
        card = page.locator(".upload-album-card").first
        card.wait_for(state="visible", timeout=10000)
        time.sleep(0.3)

        name_inp = card.locator("input[placeholder='请输入专辑名称，最多60字符']")
        created_now = False
        if first_visible(name_inp) is None:
            btn = first_visible(card.locator(".album-search-create"))
            if btn is None:
                # 先点开搜索框，展开下拉里的「创建新专辑」
                srch = first_visible(card.locator("input[placeholder='选择已发布专辑']"))
                if srch is not None:
                    try:
                        srch.click()
                        time.sleep(0.6)
                    except Exception:
                        pass
                btn = first_visible(card.locator(".search-result-item-create"))
            if btn is None:
                return ["找不到「创建新专辑」按钮"]
            btn.click(timeout=3000)
            created_now = True
            time.sleep(1.0)

        if wait_visible(name_inp, timeout=10) is None:
            return ["新建专辑表单没有展开"]

        # 点击「创建新专辑」后平台会自动填充专辑信息并自动生成封面：
        # 脚本不覆盖平台填好的内容、也不自己上传封面，只补空项。先给平台一点时间把自动填充落下来。
        if created_now:
            end = time.time() + 3.0
            while time.time() < end:
                try:
                    el = first_visible(name_inp)
                    filled = bool(el.input_value().strip()) if el is not None else False
                except Exception:
                    filled = False
                if filled or first_visible(card.locator(".album-avatar img")) is not None:
                    break
                time.sleep(0.3)

        # 专辑名称：只有明确指定了名字才覆盖；否则保留平台自动填的，平台没填才用默认名
        try:
            name_el = first_visible(name_inp)
            cur = name_el.input_value().strip()
            if cur and not force_name:
                log(f"  专辑名：保留平台自动填充的「{cur}」")
            else:
                name_el.scroll_into_view_if_needed(timeout=1500)
                name_el.click(timeout=2000)
                name_el.fill(album_name, timeout=3000)
                time.sleep(0.2)
                if name_el.input_value().strip() != album_name:
                    errs.append("专辑名称写入失败")
        except Exception as e:
            errs.append(f"专辑名称异常: {e}")

        # 专辑类型 / 流派 / 语种（平台已选好的保留，没选的才补）
        ok, detail = self.select_dropdown(card, "请选择专辑类型", acfg["type"], only_if_empty=True)
        if not ok:
            errs.append(f"专辑类型: {detail}")
        ok, detail = self.select_dropdown(card, "请选择流派", acfg["genre"], only_if_empty=True)
        if not ok:
            errs.append(f"专辑流派: {detail}")
        ok, detail = self.select_dropdown(card, "请选择语种", album_lang, only_if_empty=True)
        if not ok:
            errs.append(f"专辑语种: {detail}")

        # 发行时间（若为空则点「此刻」）
        try:
            pt = first_visible(card.locator("input[placeholder='审核通过，立即发布']"))
            if pt is not None and not pt.input_value().strip():
                pt.scroll_into_view_if_needed(timeout=1500)
                pt.click(timeout=2000)
                panel = wait_visible(page.locator(".el-picker-panel:visible"), timeout=5)
                if panel is not None:
                    now_btn = first_visible(panel.get_by_text("此刻", exact=True))
                    if now_btn is None:
                        now_btn = first_visible(panel.get_by_text("今天", exact=True))
                    if now_btn is not None:
                        now_btn.click(timeout=2000)
                        time.sleep(0.4)
                    if first_visible(panel) is not None:
                        confirm = first_visible(panel.get_by_text("确定", exact=True))
                        if confirm is not None:
                            confirm.click(timeout=2000)
                            time.sleep(0.3)
                val = pt.input_value().strip()
                if not val:
                    errs.append("专辑发行时间为空，且自动选择失败（可手动点一下发行时间）")
        except Exception as e:
            errs.append(f"专辑发行时间异常: {e}")

        # 专辑简介（平台已填写的保留，空的才补）
        ok, detail = self.fill_textarea(card, "请输入10-2000字", acfg["intro"], only_if_empty=True)
        if not ok:
            errs.append(f"专辑简介: {detail}")

        # 专辑封面：平台创建新专辑时自动生成，脚本只确认状态，不上传也不自己生成
        img = None
        end = time.time() + 10
        while time.time() < end:
            img = first_visible(card.locator(".album-avatar img"))
            if img is not None:
                break
            time.sleep(0.4)
        if img is not None:
            log("  专辑封面：平台已自动生成 ✓")
        else:
            log("  专辑封面：暂未看到平台自动生成的封面（可能稍后生成，不影响流程）")

        time.sleep(0.5)
        for t in self.collect_errors(card):
            if not any(t in e for e in errs):
                errs.append(f"页面校验: {t}")

        return errs

    # ---------- 完整流程 ----------
    def run(self, songs: list[Song], album_name: str, album_lang: str,
            force_album_name: bool = False,
            progress: Optional[Callable[[str, int, Song, str], None]] = None,
            pause_flag: str = "") -> tuple[bool, list[tuple[Song, list[str]]]]:
        result: list[tuple[Song, list[str]]] = []
        self.deleted_songs = []
        log(f"共 {len(songs)} 首歌，开始上传音频…")
        self.upload_audio(songs)

        log("填写歌曲信息…")
        all_ok = True
        deleted_offset = 0
        delete_sensitive = bool(self.cfg.get("delete_sensitive", True))
        for idx, song in enumerate(songs):
            # 挂起点位于两首之间：当前这首填完后停在下一首前
            wait_if_paused(pause_flag)
            if progress:
                progress("start", idx + 1, song, "")
            errs: list[str] = []
            try:
                # 前面有歌曲被删除后，后面歌曲在列表里的位置会前移
                row = self.row_for(idx - deleted_offset, song)
                exp = self.expand_row(row)
                errs = self.fill_song(exp, song)
                sens = [e for e in errs if is_sensitive_text(e)]
                if sens and delete_sensitive:
                    reason = re.sub(r"^(?:页面校验|敏感词提醒)\s*[:：]\s*", "", sens[0]).strip()
                    ok_del, del_detail = self.delete_row(row, song)
                    if ok_del:
                        song.deleted = True
                        song.delete_reason = reason
                        self.deleted_songs.append((song, reason))
                        deleted_offset += 1
                        log(f"  [{idx + 1}/{len(songs)}] {song.title}（{song.lang}）⚠ 出现敏感词提醒，已删除该歌曲：{reason}")
                        if progress:
                            progress("deleted", idx + 1, song, reason)
                        continue
                    self.collapse_row(row)
                    errs.append(f"敏感词歌曲自动删除失败: {del_detail}")
                else:
                    self.collapse_row(row)
            except Exception as e:
                errs.append(f"异常: {e}")
                self.shot(f"error_song_{idx + 1}")
            result.append((song, errs))
            if errs:
                all_ok = False
                log(f"  [{idx + 1}/{len(songs)}] {song.title}（{song.lang}）✗ {'; '.join(errs)}")
            else:
                log(f"  [{idx + 1}/{len(songs)}] {song.title}（{song.lang}，歌词 {len(song.lyrics)} 字）✓")
                if progress:
                    progress("done", idx + 1, song, "")

        if all_ok and workbench_mode():
            emit_marker("上传填写全部完成")

        if songs and len(self.deleted_songs) >= len(songs):
            log("所有歌曲均因敏感词提醒被删除，跳过创建专辑")
            album_errs: list[str] = []
        else:
            log("点击「创建新专辑」…")
            album_errs = self.setup_album(album_name, album_lang, force_name=force_album_name)
            for e in album_errs:
                log(f"  [专辑] ✗ {e}")
            if album_errs:
                all_ok = False
                self.shot("error_album")

        ok_count = sum(1 for _, e in result if not e)
        failed_count = len(result) - ok_count
        log(f"统计：计划 {len(songs)} 首，成功上传 {ok_count} 首，敏感词删除 {len(self.deleted_songs)} 首，失败 {failed_count} 首")
        for s, reason in self.deleted_songs:
            log(f"  已删除《{s.title}》：{reason}")

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.shot(f"filled_{stamp}")
        if not all_ok:
            self.dump_html(f"filled_{stamp}")
        return all_ok, result


# ----------------------------------------------------------------------------
# 主流程
# ----------------------------------------------------------------------------
BROWSER_LABEL = {"chrome": "Chrome", "msedge": "Edge"}


def _browser_exe(ch: str) -> str:
    return "chrome.exe" if ch == "chrome" else "msedge.exe"


def _process_running(exe: str) -> bool:
    """tasklist 里是否还有对应浏览器进程。"""
    try:
        r = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {exe}", "/NH"],
            capture_output=True, text=True, errors="ignore",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return exe.lower() in (r.stdout or "").lower()
    except Exception:
        return False


def system_browser_candidates() -> list[tuple[str, Path]]:
    """本机已安装 Chrome / Edge 且存在用户数据目录的候选列表。"""
    local = Path(os.environ.get("LOCALAPPDATA", ""))
    out: list[tuple[str, Path]] = []
    for ch, rel in (("chrome", r"Google\Chrome\User Data"), ("msedge", r"Microsoft\Edge\User Data")):
        d = local / rel
        if (d / "Default").is_dir() and (d / "Local State").exists():
            out.append((ch, d))
    return out


def _profile_activity(user_data: Path) -> float:
    """用关键文件的修改时间粗略判断哪个浏览器最近还在用。"""
    stamps: list[float] = []
    for rel in ("Local State", r"Default\History", r"Default\Network\Cookies", "Default"):
        try:
            stamps.append((user_data / rel).stat().st_mtime)
        except OSError:
            pass
    return max(stamps) if stamps else 0.0


def _last_used_profile(user_data: Path, override: str = "") -> str:
    """取 Local State 里记录的最近使用配置目录（Default / Profile 1 ...）。"""
    if override:
        return override
    try:
        data = json.loads((user_data / "Local State").read_text(encoding="utf-8", errors="ignore"))
        name = (data.get("profile") or {}).get("last_used")
        if name and (user_data / name).is_dir():
            return name
    except Exception:
        pass
    return "Default"


def _ensure_browser_closed(ch: str) -> None:
    """复用系统浏览器前必须让它的进程全部退出，否则用户数据目录被锁住。"""
    exe = _browser_exe(ch)
    label = BROWSER_LABEL[ch]
    while _process_running(exe):
        print(f"\n⚠️  {label} 正在运行，复用它的登录状态需要先完全关闭它。")
        print(f"   请关闭所有 {label} 窗口（右下角托盘图标也要右键退出），然后按回车重试；")
        print(f"   或输入 k 回车 = 由脚本直接结束 {exe} 进程（未保存的网页内容会丢失）。", flush=True)
        try:
            ans = safe_input("   > ").strip().lower()
        except EOFError:
            raise SystemExit(f"请先完全退出 {label} 再运行脚本（否则用户数据目录被占用）。")
        if ans == "k":
            subprocess.run(
                ["taskkill", "/IM", exe, "/F"],
                capture_output=True, text=True, errors="ignore",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            time.sleep(2.0)
    time.sleep(0.6)  # 等文件锁释放


# 复制日常浏览器配置时跳过的大体积缓存/会话目录（只保留登录态相关数据）
PROFILE_COPY_SKIP = {
    "Cache", "Code Cache", "GPUCache", "DawnGraphiteCache", "DawnWebGPUCache",
    "GrShaderCache", "ShaderCache", "Service Worker", "Crashpad", "BrowserMetrics",
    "File System", "Sessions", "component_crx_cache", "extensions_crx_cache",
    "Safe Browsing", "CertificateRevocation", "optimization_guide_hint_cache_store",
    "Current Session", "Current Tabs", "Last Session", "Last Tabs",
    "lockfile", "SingletonLock", "SingletonCookie", "SingletonSocket",
}


def _prepare_profile_copy(user_data: Path, profile_dir: str, ch: str) -> Path:
    """把日常浏览器配置里的登录态复制到脚本自己的工作目录。

    新版 Edge/Chrome 禁止对默认用户数据目录开启远程调试
    （"DevTools remote debugging requires a non-default data directory"），
    所以不能直接把 Playwright 指向日常配置目录，只能复制一份来用。
    """
    t0 = time.time()
    dest = Path(tempfile.gettempdir()) / f"tme_upload_profile_{ch}"
    if dest.exists():
        shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True, exist_ok=True)
    for name in ("Local State", "Last Version"):
        src = user_data / name
        if src.is_file():
            shutil.copy2(src, dest / name)

    def _ignore(_d, names):
        return {n for n in names
                if n in PROFILE_COPY_SKIP or n.endswith(".tmp") or n.endswith(".log")}

    shutil.copytree(user_data / profile_dir, dest / profile_dir, ignore=_ignore, dirs_exist_ok=True)
    mb = sum(f.stat().st_size for f in dest.rglob("*") if f.is_file()) / 1048576
    log(f"已复制 {BROWSER_LABEL[ch]} 登录状态副本（{mb:.0f}MB，用时 {time.time() - t0:.1f}s）")
    return dest


def launch_system_browser(pw, cfg: dict):
    """直接复用本机 Chrome/Edge 的日常用户目录（带着你已登录的账号）。"""
    cands = system_browser_candidates()
    want = (cfg.get("browser_channel") or "auto").lower()
    if want not in ("auto", ""):
        cands = [c for c in cands if c[0] == want]
    if not cands:
        raise SystemExit(
            "没找到可复用的本机 Chrome/Edge 用户目录。\n"
            "可把 config.json 的 use_system_browser 改成 false，改用脚本独立 profile（需在弹窗里登录一次）。"
        )
    # 按最近使用时间排序，优先复用你平时在用的那个浏览器；启动失败再换下一个
    cands.sort(key=lambda c: _profile_activity(c[1]), reverse=True)
    headless = bool(cfg.get("headless", False))
    errors: list[str] = []
    for ch, user_data in cands:
        label = BROWSER_LABEL[ch]
        profile_dir = _last_used_profile(user_data, (cfg.get("system_profile_dir") or "").strip())
        if headless:
            if _process_running(_browser_exe(ch)):
                errors.append(f"{label} 正在运行（先完全退出 {label} 再试）")
                log(f"{label} 正在运行，跳过")
                continue
        else:
            _ensure_browser_closed(ch)

        args = [
            "--disable-blink-features=AutomationControlled",
            "--start-maximized",
            "--no-sandbox",
            "--no-first-run",
            "--no-default-browser-check",
            "--hide-crash-restore-bubble",
            f"--profile-directory={profile_dir}",
        ]
        try:
            work_dir = _prepare_profile_copy(user_data, profile_dir, ch)
            ctx = pw.chromium.launch_persistent_context(
                user_data_dir=str(work_dir),
                channel=ch,
                headless=headless,
                args=args,
                no_viewport=True,
                timeout=60000,
            )
        except Exception as e:
            errors.append(f"{label}: {str(e).splitlines()[0]}")
            log(f"用 {label} 的用户目录启动失败，换下一个…")
            continue
        log(f"已复用本机 {label} 的登录状态（配置 {profile_dir}）")
        return ctx
    raise SystemExit(
        "无法复用本机浏览器：\n  " + "\n  ".join(errors) +
        "\n请确认对应浏览器已完全退出；若仍不行，把 config.json 的 use_system_browser 改为 false 改用独立 profile。"
    )


def launch_browser(pw, cfg: dict):
    wb = workbench_mode()
    if wb and cfg.get("use_system_browser", True):
        log("工作台模式：已忽略 config.json 的 use_system_browser=true，统一使用内部 data/auth/tencent/profile")
        cfg["use_system_browser"] = False
    if cfg.get("use_system_browser", True):
        return launch_system_browser(pw, cfg)

    ch_cfg = cfg.get("browser_channel", "auto")
    channels = [ch_cfg] if ch_cfg not in ("auto", "", None) else ["chrome", "msedge", None]
    last_err = None
    for ch in channels:
        # 工作台模式统一使用同一个内部 profile（与采集/登录一致）；独立模式按内核分目录
        if wb:
            profile = PROFILE_DIR
        else:
            sub = {"chrome": "", "msedge": "_edge", None: "_chromium"}.get(ch, f"_{ch}")
            profile = PROFILE_DIR.parent / (PROFILE_DIR.name + sub)
        profile.mkdir(parents=True, exist_ok=True)
        args = ["--disable-blink-features=AutomationControlled", "--start-maximized", "--no-sandbox",
                "--no-first-run", "--no-default-browser-check"]
        if wb and os.environ.get("UPLOADER_BROWSER_BACKGROUND", "1") != "0":
            args.append("--start-minimized")
        kwargs = dict(
            user_data_dir=str(profile),
            headless=bool(cfg.get("headless", False)),
            args=args,
            no_viewport=True,
        )
        if ch:
            kwargs["channel"] = ch
        try:
            ctx = pw.chromium.launch_persistent_context(**kwargs)
            log(f"浏览器已启动（{ch or 'bundled chromium'}）")
            return ctx
        except Exception as e:
            last_err = e
            log(f"启动 {ch or 'chromium'} 失败，换下一个…")
    raise SystemExit(f"无法启动浏览器：{last_err}")


def pick_work_page(ctx):
    """复用真实浏览器时会恢复用户原来的标签页，这里只挑 Playwright 新建的空白页（没有就新开）。"""
    for p in ctx.pages:
        try:
            if p.url in ("about:blank", ""):
                return p
        except Exception:
            continue
    return ctx.new_page()


def open_add_page(ctx, cfg: dict, allow_login_wait: bool = True):
    page = pick_work_page(ctx)
    filler = Filler(page, cfg)
    page.goto(cfg["url"], wait_until="domcontentloaded", timeout=60000)
    if filler.wait_ready(15):
        return page, filler

    if not allow_login_wait:
        return page, filler

    log("看起来还没有登录腾讯音乐人。")
    print(">>> 请在打开的浏览器窗口中完成登录（扫码或账号密码）。")
    print(">>> 登录成功、能看到页面上传区后，回到这里按回车继续…", flush=True)
    try:
        safe_input()
    except EOFError:
        pass
    page.goto(cfg["url"], wait_until="domcontentloaded", timeout=60000)
    if not filler.wait_ready(25):
        page.goto("https://y.tencentmusic.com/", wait_until="domcontentloaded", timeout=60000)
        page.goto(cfg["url"], wait_until="domcontentloaded", timeout=60000)
        if not filler.wait_ready(25):
            raise RuntimeError("等待上传页加载超时（可能仍未登录成功）")
    return page, filler


def _remember_folder(cfg_path: Optional[Path], folder: Path) -> None:
    """记住上次选的歌曲文件夹，下次弹窗直接定位到那里。"""
    if cfg_path is None:
        return
    try:
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
        if raw.get("last_folder") == str(folder):
            return
        raw["last_folder"] = str(folder)
        cfg_path.write_text(json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception:
        pass


_PS_FOLDER_DIALOG = r'''
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$owner = New-Object System.Windows.Forms.Form
$owner.TopMost = $true
$owner.StartPosition = "Manual"
$owner.Location = New-Object System.Drawing.Point(-3200, -3200)
$owner.Size = New-Object System.Drawing.Size(1, 1)
$owner.ShowInTaskbar = $false
$owner.Show()
$dlg = New-Object System.Windows.Forms.FolderBrowserDialog
$dlg.Description = $env:TME_PICK_TITLE
if ($env:TME_PICK_INIT -and (Test-Path -LiteralPath $env:TME_PICK_INIT)) { $dlg.SelectedPath = $env:TME_PICK_INIT }
$dlg.ShowNewFolderButton = $false
$res = $dlg.ShowDialog($owner)
$picked = $dlg.SelectedPath
$owner.Close()
if ($res -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $picked }
'''


def _pick_folder_tk(initial: Path, title: str) -> Optional[str]:
    """有 tkinter 时用它弹文件夹选择框；没有则抛 ImportError 交给 PowerShell 兜底。"""
    import tkinter as tk
    from tkinter import filedialog
    root = tk.Tk()
    try:
        root.withdraw()
        try:
            root.attributes("-topmost", True)
        except Exception:
            pass
        root.update_idletasks()
        return filedialog.askdirectory(parent=root, initialdir=str(initial), mustexist=True, title=title) or ""
    finally:
        try:
            root.destroy()
        except Exception:
            pass


def _pick_folder_powershell(initial: Path, title: str) -> Optional[str]:
    """用 Windows 自带的 PowerShell + WinForms 弹系统文件夹选择框（标准 Python 没带 tkinter 时用）。"""
    if os.name != "nt":
        return None
    enc = base64.b64encode(_PS_FOLDER_DIALOG.encode("utf-16-le")).decode("ascii")
    env = dict(os.environ)
    env["TME_PICK_TITLE"] = title
    env["TME_PICK_INIT"] = str(initial)
    # 直接按绝对路径找系统自带的 PowerShell（精简 PATH 下也能找到）
    win_root = Path(os.environ.get("SystemRoot") or r"C:\Windows")
    candidates = [
        win_root / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe",
        Path(r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"),
    ]
    exe = next((str(p) for p in candidates if p.is_file()), "powershell.exe")
    try:
        r = subprocess.run(
            [exe, "-NoProfile", "-STA", "-WindowStyle", "Hidden", "-EncodedCommand", enc],
            capture_output=True, env=env, timeout=3600,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as e:
        log(f"PowerShell 文件夹选择框启动失败：{e}")
        return None
    out = (r.stdout or b"").decode("utf-8", errors="ignore").strip()
    lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
    return lines[-1] if lines else ""


def pick_songs_folder(cfg: dict, cfg_path: Optional[Path] = None) -> Optional[Path]:
    """弹出系统文件夹选择窗口让用户挑歌曲文件夹；取消返回 None。"""
    init = cfg.get("last_folder") or cfg.get("songs_dir") or "songs"
    init_path = Path(init).expanduser()
    if not init_path.is_absolute():
        init_path = (HOME / init_path).resolve()
    if not init_path.is_dir():
        init_path = HOME

    title = "请选择歌曲文件夹（音频 + 同名歌词）"
    chosen: Optional[str] = None
    try:
        chosen = _pick_folder_tk(init_path, title)
    except ImportError:
        chosen = None          # 没有 tkinter → 走系统自带窗口
    except Exception as e:
        log(f"tkinter 文件夹窗口不可用（{e}），换用系统窗口…")
        chosen = None
    if chosen is None:
        try:
            chosen = _pick_folder_powershell(init_path, title)
        except Exception as e:
            log(f"文件夹选择窗口打开失败：{e}")
            chosen = ""

    if not chosen:
        return None
    folder = Path(chosen).resolve()
    _remember_folder(cfg_path, folder)
    return folder


def _workbench_progress(event: str, seq: int, song: Song, reason: str) -> None:
    """工作台协议：逐首状态与敏感词删除原因。"""
    if event == "start":
        emit_marker(f"歌曲 {seq}：{song.title}")
    elif event == "done":
        emit_marker(f"歌曲 {seq} 填写完成 ✓")
    elif event == "deleted":
        emit_marker(f"歌曲 {seq} 已删除（敏感词）：{reason}")


def _has_tencent_login() -> bool:
    """内部 profile 或采集登录态任一存在即视为已登录，不扫描系统浏览器。"""
    for rel in ("Default/Network/Cookies", "Default/Cookies"):
        p = PROFILE_DIR / rel
        if p.is_file() and p.stat().st_size > 0:
            return True
    auth = default_business_root() / "data" / "auth" / "tencent" / "auth.json"
    return auth.is_file() and auth.stat().st_size > 0


def main(argv=None) -> int:
    global QUIET
    parser = argparse.ArgumentParser(description="腾讯音乐人原创作品批量上传助手")
    parser.add_argument("--home", default="", help="运行数据根（默认：环境变量 TME_UPLOADER_HOME 或 <业务根>/data/uploader/tencent）")
    parser.add_argument("--config", default="", help="配置文件路径（默认：<home>/config.json）")
    parser.add_argument("--profile-dir", default="", help="浏览器资料目录覆盖（默认：<业务根>/data/auth/tencent/profile）")
    parser.add_argument("--debug-dir", default="", help="调试产物目录覆盖（默认：<home>/debug）")
    parser.add_argument("--raw-dir", default="", help="原始数据目录覆盖（默认：<home>/raw）")
    parser.add_argument("--auth-file", default="", help="登录态文件覆盖（默认：<home>/auth.json）")
    parser.add_argument("--folder", help="歌曲目录（不传则启动时弹窗选择文件夹）")
    parser.add_argument("--no-dialog", action="store_true", help="不弹文件夹选择窗口，直接用 config 的 songs_dir")
    parser.add_argument("--album", help="指定新专辑名（不指定则保留平台自动填充的专辑名）")
    parser.add_argument("--limit", type=int, help="最多处理多少首（不超过 50）")
    parser.add_argument("--start", type=int, default=1, help="从第 N 首开始（1 基，工作台模式）")
    parser.add_argument("--count", type=int, default=0, help="从 start 起连续处理 N 首（工作台模式）")
    parser.add_argument("--no-next-step", action="store_true", help="永不自动点「下一步」/提交")
    parser.add_argument("--workbench", action="store_true", help="工作台协议模式（无交互、输出协议标记）")
    parser.add_argument("--list-json", action="store_true", help="输出机器可解析歌曲清单 JSON 后退出")
    parser.add_argument("--headless", action="store_true", help="无头模式（仅调试用）")
    parser.add_argument("--auto-close", action="store_true", help="填完后自动关闭浏览器（默认保留窗口等你手动继续）")
    parser.add_argument("--dry-run", action="store_true", help="只扫描歌曲与歌词，不打开浏览器")
    parser.add_argument("--check", action="store_true", help="只检查登录状态（复用本机浏览器时需先关闭它）")
    parser.add_argument("--isolated", action="store_true", help="不复用本机浏览器登录态，改用脚本独立的 browser_profile（需在弹窗里登录）")
    args = parser.parse_args(argv)

    wb = workbench_mode() or args.workbench
    if wb:
        set_workbench_mode(True)
    QUIET = bool(args.list_json)
    init_paths(
        home=args.home or None,
        config=args.config or None,
        profile_dir=args.profile_dir or None,
        debug_dir=args.debug_dir or None,
        raw_dir=args.raw_dir or None,
        auth_file=args.auth_file or None,
    )
    cfg_path = CONFIG_FILE

    cfg = load_config(cfg_path)
    if args.headless:
        cfg["headless"] = True
    if args.isolated or wb:
        cfg["use_system_browser"] = False
    if wb or args.no_next_step:
        cfg["click_next_step"] = False
        cfg["allow_next_step"] = False
    if args.check:
        cfg["headless"] = True

    # 歌曲目录：命令行 --folder > 弹窗选择（默认）> config.songs_dir（--no-dialog / --check / workbench）
    if args.folder:
        songs_dir = Path(args.folder).expanduser()
        if not songs_dir.is_absolute():
            songs_dir = (HOME / songs_dir).resolve()
    elif args.check or args.no_dialog or wb:
        songs_dir = Path(cfg["songs_dir"]).expanduser()
        if not songs_dir.is_absolute():
            songs_dir = (HOME / songs_dir).resolve()
    else:
        picked = pick_songs_folder(cfg, cfg_path)
        if picked is None:
            print("没有选择歌曲文件夹，已退出。")
            return 2
        songs_dir = picked
        log(f"歌曲文件夹：{songs_dir}")

    if args.folder and not songs_dir.exists():
        print(f"歌曲目录不存在：{songs_dir}")
        return 2

    explicit_album = (args.album or cfg["album"].get("name") or "").strip()
    album_name = explicit_album or f"AI音乐作品集 {datetime.now():%Y-%m-%d %H%M}"
    max_songs = int(cfg.get("max_songs", 50))
    limits = [max_songs]
    if args.limit and args.limit > 0:
        limits.append(args.limit)
    if wb and cfg.get("test_count", 0):
        limits.append(int(cfg["test_count"]))
    max_songs = min(limits)

    # ---------- 扫描歌曲（--list-json 与上传共用 scan_songs + explorer_sort）----------
    songs: list[Song] = []
    if not args.check:
        if not songs_dir.exists():
            if args.folder or args.no_dialog or wb:
                print(f"歌曲目录不存在：{songs_dir}")
                return 2
            print(f"所选文件夹不存在：{songs_dir}")
            return 2
        songs = scan_songs(songs_dir, max_songs)
        if args.list_json:
            payload = {
                "songs": [
                    {
                        "seq": i,
                        "title": s.title,
                        "audio": str(s.audio),
                        "lyrics": s.lyrics_path.name if s.lyrics_path else (s.lyrics_src or ""),
                        "lyrics_chars": len(s.lyrics),
                        "pure_music": bool(s.pure_music),
                        "lang": s.lang,
                    }
                    for i, s in enumerate(songs, 1)
                ],
                "total": len(songs),
                "folder": str(songs_dir),
            }
            print(json.dumps(payload, ensure_ascii=False))
            return 0
        if not songs:
            print("没有可上传的歌曲：所选文件夹里没找到 mp3/wav/m4a 音频，")
            print("或音频缺少同名 .lrc/.txt 歌词（也支持 songs/音频 + lyrics/歌词 这种分目录结构）。")
            return 2
        if wb:
            start = max(1, int(args.start or 1))
            count = int(args.count or 0)
            songs = songs[start - 1: start - 1 + count] if count > 0 else songs[start - 1:]
            if not songs:
                print(f"起始序号 {start} 超出歌曲清单范围（共 {len(scan_songs(songs_dir, max_songs))} 首）")
                return 2
            emit_marker(f"本次填写：第 {start} ~ {start + len(songs) - 1} 首，共 {len(songs)} 首")
        else:
            print(f"\n待上传清单（按音频文件名排序，与资源管理器里一致，上传也按这个顺序）：")
            print(f"{'#':>2}  {'歌曲':<24} {'语种':<4} {'歌词字数':>6}  歌词文件 / 音频文件")
            for i, s in enumerate(songs, 1):
                print(f"{i:>2}  {s.title[:24]:<24} {s.lang:<4} {len(s.lyrics):>6}  {s.lyrics_src or '?'} / {s.audio.name}")
            print(f"专辑：{('指定名「' + album_name + '」') if explicit_album else '由平台自动填充（名称 / 封面自动生成）'}（共 {len(songs)} 首）")
            print()

    if args.dry_run:
        return 0

    album_lang_cfg = cfg["album"].get("language", "auto")
    album_lang = album_lang_cfg
    if album_lang == "auto":
        langs = [s.lang for s in songs] if not args.check else []
        album_lang = max(set(langs), key=langs.count) if langs else "国语"
    album_lang = cfg.get("lang_map", {}).get(album_lang, album_lang)

    # 工作台模式：未登录快速失败，绝不进入扫码等待或 input()
    if wb and not _has_tencent_login():
        emit_marker("腾讯上传未登录，请在【设置】页登录腾讯后重试")
        return 2

    from playwright.sync_api import sync_playwright

    exit_code = 0
    page = None
    filler = None
    with sync_playwright() as pw:
        hwnds_before = _browser_hwnds() if wb else set()
        ctx = launch_browser(pw, cfg)
        try:
            page, filler = open_add_page(ctx, cfg, allow_login_wait=(not wb and not args.check))
            if wb:
                for _ in range(20):
                    hwnd = _new_browser_hwnd(hwnds_before)
                    if hwnd:
                        _minimize_hwnd(hwnd)
                        emit_marker(f"浏览器窗口句柄：{hwnd}")
                        break
                    page.wait_for_timeout(150)
                if not filler.wait_ready(10):
                    emit_marker("腾讯上传未登录，请在【设置】页登录腾讯后重试")
                    return 2
            if args.check:
                ready = filler.wait_ready(5)
                print("登录状态：" + ("已登录，上传页可用 ✅" if ready else "未登录或页面未就绪 ❌"))
                return 0 if ready else 1

            ok, result = filler.run(
                songs, album_name, album_lang,
                force_album_name=bool(explicit_album),
                progress=_workbench_progress if wb else None,
                pause_flag=os.environ.get("UPLOADER_PAUSE_FLAG", "") if wb else "",
            )

            print("\n================ 填写结果 ================")
            failed = 0
            for song, errs in result:
                if errs:
                    failed += 1
                    print(f"✗ {song.title}（{song.lang}）: {'; '.join(errs)}")
                else:
                    print(f"✓ {song.title}（{song.lang}，歌词 {len(song.lyrics)} 字）")
            for song, reason in filler.deleted_songs:
                print(f"⚠ 已删除（敏感词）《{song.title}》: {reason}")

            ok_count = len(result) - failed
            print("\n================ 上传统计 ================")
            print(f"计划上传：{len(songs)} 首")
            print(f"成功上传：{ok_count} 首")
            print(f"敏感词删除：{len(filler.deleted_songs)} 首")
            print(f"上传失败：{failed} 首")
            print(f"专辑信息：{'✓ 已就绪' if ok else '存在未完成项，见上方日志'}")
            print("=========================================")

            if not ok:
                exit_code = 1
                print(f"排查文件：debug/filled_*.png 与 debug/filled_*.html")

            if cfg.get("keep_open", True) and not args.auto_close:
                print("\n已停止在填写完成状态，不会自动点「下一步」。")
                print("请在浏览器里检查歌曲信息和平台自动生成的专辑封面，确认无误后自己点「下一步」并完成后续签约等操作。")
                if wb:
                    # 工作台模式禁止 input()：保持浏览器与进程存活，由 /api/uploader/close 统一回收进程树
                    print("核对完毕后请在工作台点击「关闭浏览器」。", flush=True)
                    while True:
                        time.sleep(1)
                print("全部弄完后，回到这里按回车关闭浏览器…", flush=True)
                try:
                    safe_input()
                except EOFError:
                    time.sleep(1)
        except Exception as e:
            exit_code = 1
            log(f"执行失败：{e}")
            try:
                if page is not None:
                    filler = filler or Filler(page, cfg)
                    filler.shot("error_fatal")
                    filler.dump_html("error_fatal")
            except Exception:
                pass
            if not args.auto_close:
                print("浏览器先保留方便你查看原因。按回车关闭…", flush=True)
                if wb:
                    while True:
                        time.sleep(1)
                try:
                    safe_input()
                except EOFError:
                    time.sleep(1)
        finally:
            try:
                ctx.close()
            except Exception:
                pass
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
