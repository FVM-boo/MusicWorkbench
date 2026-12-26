# -*- coding: utf-8 -*-
"""
番茄音频创作平台（novelfm.com）成品发行 - 批量自动填表上传脚本

用法（最省事：直接双击 run_upload.bat → 自动选 exports_root 下最新日期文件夹并填表；也可拖文件夹到 bat 上，或加 --pick-folder 弹窗手选）：
    python upload_songs.py "D:\\...\\导出_2026-12-23"      # 按资源管理器“名称升序”顺序填完整文件夹
    python upload_songs.py "D:\\...\\导出_2026-12-23" --list    # 只预演：按顺序列出识别到的歌曲，不上传
    python upload_songs.py "D:\\...\\导出_2026-12-23" --test 2  # 只填前 2 首，填完自动关（不提交）
    python upload_songs.py "D:\\...\\导出_2026-12-23" --range 3-6
    python upload_songs.py "D:\\...\\导出_2026-12-23" --next    # 填完自动点“下一步”（谨慎，默认不开；测试/部分填写时强制忽略）
    python upload_songs.py "D:\\...\\导出_2026-12-23" --headless --auto-close   # 无界面测试
    python upload_songs.py "D:\\...\\导出_2026-12-23" --cookie-file "D:\\...\\cookie.txt"  # 用 cookie 文件注入登录态

默认行为：只填表、不提交；全部填完后浏览器保持打开，人工核对无误后自己点“下一步”。
文件夹结构：音频/、封面/、歌词/（或 songs/covers/lyrics）三个子目录，同名文件自动配对；
英文歌名含空格时，封面/歌词文件用下划线命名（如 Basement_Show.jpeg）；歌词开头“歌名/曲风/日期”自动去掉。
顺序：默认与资源管理器按名称升序一致（中文拼音）；若想自定义，在歌曲文件夹放 顺序.txt，每行一首歌名。
首次使用请先运行 run_login.bat / python login.py 完成一次手机号登录；登录态保存在 edge-profile 目录；
也可以在 config.json 的 cookie_file 填 cookie.txt 路径（或命令行 --cookie-file）直接注入登录态。
"""
import argparse
import json
import os
import random
import re
import shutil
import sys
import time
import traceback
import uuid
from datetime import datetime
from pathlib import Path

# MusicWorkbench 迁移：工作目录可通过环境变量注入，实现「代码随工程、数据/登录态可配置」。
# 未设置时回退到脚本所在目录，保持原便携版行为不变。
BASE = Path(os.environ.get("UPLOADER_HOME", Path(__file__).resolve().parent))
PROFILE = BASE / "edge-profile"
CONFIG_PATH = BASE / "config.json"
LOG_DIR = BASE / "logs"
SHOT_DIR = BASE / "shots"
TMP_LYRIC = BASE / "tmp" / "lyrics"
UPLOAD_URL = "https://www.novelfm.com/creator/music/finished/ugc/uploadProduct"

DEFAULT_CONFIG = {
    "songs_dir": "",                     # 留空 = 每次双击都弹出文件夹选择框；一般不要手填
    "strip_lyric_header": True,          # 去掉歌词开头 “歌名 / 曲风 / 日期” 抬头，从 [verse]/[intro] 开始上传
    "song_type": "original",             # original=原创, cover=翻唱
    "ai_work": False,                    # 是否为AI作品
    "add_self_roles": ["lyricist", "composer", "producer", "singer"],  # 词作者 / 曲作者 / 制作人 / 歌手 点“添加自己”
    "click_next_step": False,            # 全部填完后是否自动点“下一步”（默认 False：人工核对后自己点）
    "headless": False,                   # 是否隐藏浏览器窗口
    "cookie_file": os.environ.get("UPLOADER_COOKIE", ""),  # 可选：登录态文件路径（由工作台统一配置注入）
    "auto_latest": True,                 # 双击且未指定目录时，自动选 exports_root 下最新的日期文件夹；失败才弹选择框
    # 素材导出根目录：由工作台通过 UPLOADER_EXPORTS_ROOT 注入；为空时按运行时候选解析
    "exports_root": os.environ.get("UPLOADER_EXPORTS_ROOT", ""),
    "auto_wait_login": True,             # 登录态失效时自动停在登录页等手动登录（最多 5 分钟），成功后继续
    "action_delay_min": 0.5,             # 每步操作之间的随机停顿下限（秒）
    "action_delay_max": 1.2,             # 每步操作之间的随机停顿上限（秒）
    "song_interval_min": 4.0,            # 两首歌之间的随机休息下限（秒）
    "song_interval_max": 9.0,            # 两首歌之间的随机休息上限（秒）
}

ROLE_NAMES = {"lyricist": "词作者", "composer": "曲作者", "producer": "制作人", "singer": "歌手"}
ROLE_CTRL = {
    "lyricist": "songs_%d_lyricist_id_list",
    "composer": "songs_%d_composer_id_list",
    "producer": "songs_%d_producers",
    "singer": "songs_%d_singer_id_list",
}
AUDIO_EXT = (".mp3", ".wav")
COVER_EXT = (".jpg", ".jpeg", ".png")


# ---------------------------------------------------------------- logging
class Logger:
    def __init__(self):
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        self.path = LOG_DIR / ("upload_%s.log" % datetime.now().strftime("%Y%m%d_%H%M%S"))
        self.fh = open(self.path, "a", encoding="utf-8")

    def __call__(self, msg):
        line = "[%s] %s" % (datetime.now().strftime("%H:%M:%S"), msg)
        print(line, flush=True)
        self.fh.write(line + "\n")
        self.fh.flush()


def safe_name(s):
    return re.sub(r'[\\/:*?"<>|\s]+', "_", s)[:60]


# ---------------------------------------------------------------- pacing（拟人化速度控制）
_PACE = {"action": (0.5, 1.2), "song": (4.0, 9.0)}


def configure_pace(cfg):
    _PACE["action"] = (float(cfg["action_delay_min"]), float(cfg["action_delay_max"]))
    _PACE["song"] = (float(cfg["song_interval_min"]), float(cfg["song_interval_max"]))


def _sleep_random(page, lo, hi):
    sec = random.uniform(lo, hi) if hi > 0 else 0.0
    if sec > 0:
        page.wait_for_timeout(int(sec * 1000))
    return sec


def human_pause(page, mult=1.0):
    """每步操作前的随机停顿，模仿真人操作节奏，避免请求过于密集触发平台风控。"""
    lo, hi = _PACE["action"]
    return _sleep_random(page, lo * mult, hi * mult)


# ---------------------------------------------------------------- assets
def norm_stem(s):
    """文件名归一化：下划线与空格视为相同、忽略大小写，用于音频/封面/歌词配对。"""
    return re.sub(r"[\s_]+", " ", s).strip().casefold()


def _find_asset_dir(songs_dir, candidates):
    for name in candidates:
        d = songs_dir / name
        if d.is_dir():
            return d
    return None


def strip_lyric_header(text, title=None):
    """去掉开头 歌名/曲风/日期 等抬头，从第一行 [xxx] 段落标记开始。
    若没有 [xxx] 标记（纯文本歌词，首行为歌名），则去掉与歌名相同的首行。"""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    start = None
    for idx, line in enumerate(lines):
        if line.strip().startswith("["):
            start = idx
            break
    if start is not None:
        lines = lines[start:]
    elif title:
        nonempty = [i for i, l in enumerate(lines) if l.strip()]
        if nonempty and norm_stem(lines[nonempty[0]]) == norm_stem(title):
            lines = lines[nonempty[0] + 1:]
    return "\n".join(lines).strip() + "\n"


def explorer_sort_names(names):
    """按 Windows 资源管理器“名称升序”的规则排序（中文按拼音，数字按自然序）。"""
    try:
        import ctypes
        import functools
        from ctypes import wintypes
        cmp = ctypes.windll.shlwapi.StrCmpLogicalW
        cmp.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
        cmp.restype = ctypes.c_int
        return sorted(names, key=functools.cmp_to_key(cmp))
    except Exception:
        return sorted(names)


def _index_assets(folder, exts, label, log):
    """按归一化文件名建索引；归一化后重名时取文件名排序靠前的并告警。"""
    out = {}
    for p in sorted(folder.iterdir(), key=lambda x: x.name):
        if not p.is_file() or p.suffix.lower() not in exts:
            continue
        key = norm_stem(p.stem)
        if key in out:
            log("警告：%s 文件名归一化后重名：%s 与 %s，仅使用前者。" % (label, out[key].name, p.name))
            continue
        out[key] = p
    return out


def build_songs(songs_dir, strip_header, log, strict=True):
    songs_dir = Path(songs_dir)
    if not songs_dir.is_dir():
        raise RuntimeError("素材文件夹不存在：%s" % songs_dir.name)
    # 标准结构优先（音频/封面/歌词 或 songs/covers/lyrics）；
    # 用户自选的扁平文件夹（音频/封面/歌词直接在根目录）回退到根目录配对，不再强制要求三个子目录。
    audio_dir = _find_asset_dir(songs_dir, ("音频", "songs", "Songs", "audio")) or songs_dir
    cover_dir = _find_asset_dir(songs_dir, ("封面", "covers", "Covers", "cover")) or songs_dir
    lyric_dir = _find_asset_dir(songs_dir, ("歌词", "lyrics", "Lyrics", "lyric")) or songs_dir

    covers = _index_assets(cover_dir, COVER_EXT, "封面", log)
    lyrics = _index_assets(lyric_dir, (".txt",), "歌词", log)

    # 顺序：默认与资源管理器按“名称升序”看到的一致；如歌曲目录下存在 顺序.txt，则优先按其行顺序
    audio_files = {}
    for p in audio_dir.iterdir():
        if p.is_file() and p.suffix.lower() in AUDIO_EXT:
            audio_files[p.stem] = p
    if not audio_files:
        raise RuntimeError("音频目录里没有 mp3/wav 文件：%s" % audio_dir)
    ordered_stems = explorer_sort_names(list(audio_files.keys()))
    order_file = songs_dir / "顺序.txt"
    if order_file.exists():
        by_norm = {norm_stem(stem): stem for stem in audio_files}
        custom, unknown = [], []
        for line in order_file.read_text(encoding="utf-8-sig").splitlines():
            name = line.strip()
            if not name or name.startswith("#"):
                continue
            stem = Path(name).stem
            if stem not in audio_files:
                stem = by_norm.get(norm_stem(stem))
            if not stem:
                unknown.append(name)
            elif stem not in custom:
                custom.append(stem)
        if unknown:
            log("顺序.txt 中未找到对应音频的行（已忽略）：%s" % "、".join(unknown))
        if custom:
            ordered_stems = custom + [x for x in ordered_stems if x not in custom]
            log("使用自定义顺序文件：%s（%d 首）" % (order_file, len(custom)))

    songs, problems = [], []
    for stem in ordered_stems:
        f = audio_files[stem]
        key = norm_stem(stem)
        cover, lyric = covers.get(key), lyrics.get(key)
        if not cover:
            problems.append("%s：缺少同名封面" % stem)
            if strict:
                continue
        if not lyric:
            problems.append("%s：缺少同名歌词 txt" % stem)
            if strict:
                continue
        songs.append({"title": stem, "audio": f, "cover": cover, "lyric": lyric})

    skipped_lyrics = sorted(set(lyrics.values()) - {s["lyric"] for s in songs})
    if skipped_lyrics:
        log("忽略无对应音频的歌词文件：%s" % "、".join(p.name for p in skipped_lyrics))
    if problems:
        for p in problems:
            log("素材问题：" + p)
        if strict:
            raise RuntimeError("素材不完整，请先处理上面的问题")

    # 预检：格式/大小/分辨率/标题长度
    try:
        from PIL import Image
    except Exception:
        Image = None
        log("提示：当前环境缺少 Pillow，跳过封面分辨率预检（上传时由平台校验）。")

    TMP_LYRIC.mkdir(parents=True, exist_ok=True)
    # 仅列出歌曲顺序时跳过封面/歌词完整性与分辨率预检，避免自定义文件夹缺素材时无法查看清单
    if not strict:
        return songs
    for old in TMP_LYRIC.glob("*.txt"):
        old.unlink()
    for s in songs:
        title = s["title"]
        if not title.strip():
            raise RuntimeError("作品名称为空：%s" % s["audio"].name)
        if len(title) > 40:
            raise RuntimeError("作品名称超过 40 字（%d 字）：%s" % (len(title), title))
        if s["audio"].stat().st_size > 200 * 1024 * 1024:
            raise RuntimeError("音频超过 200MB：%s" % s["audio"].name)
        if s["cover"].stat().st_size > 10 * 1024 * 1024:
            raise RuntimeError("封面超过 10MB：%s" % s["cover"].name)
        if Image is not None:
            try:
                with Image.open(s["cover"]) as im:
                    w, h = im.size
            except Exception as e:
                raise RuntimeError("封面无法识别为图片：%s（%s）" % (s["cover"].name, e))
            if w < 1400 or h < 1400:
                raise RuntimeError("封面分辨率不足 1400x1400：%s (%dx%d)" % (s["cover"].name, w, h))
        try:
            body = s["lyric"].read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            raise RuntimeError("歌词不是 UTF-8 编码：%s（请另存为 UTF-8 后重试）" % s["lyric"].name)
        if strip_header:
            body = strip_lyric_header(body, title)
        if not body.strip():
            raise RuntimeError("歌词内容为空：%s" % s["lyric"].name)
        # 歌词上传文件名不能带空格（平台会静默拒收），统一与封面一致用下划线
        upload_name = re.sub(r"\s+", "_", title).strip("_") or "lyric"
        out = TMP_LYRIC / (upload_name + ".txt")
        out.write_text(body, encoding="utf-8", newline="\n")
        if out.stat().st_size > 1024 * 1024:
            raise RuntimeError("歌词超过 1MB：%s" % s["lyric"].name)
        s["lyric_upload"] = out
    return songs


# ---------------------------------------------------------------- browser helpers
COOKIE_URL = "https://www.novelfm.com"
COOKIE_SESSION_KEYS = ("sessionid", "sessionid_ss", "sid_guard", "sid_tt")
_BACKED_UP = set()


def _is_novelfm_cookie(c):
    d = str(c.get("domain") or "").lstrip(".").lower()
    return d == "novelfm.com" or d.endswith(".novelfm.com")


def resolve_cookie_source(path):
    """返回实际使用的登录态文件。
    若传入 cookie.txt 且同目录有更新的 storage-state.json（DataCollectionScript login.bat 产物），
    优先用更新的那个，避免登录后仍读到旧 cookie.txt。"""
    p = Path(path)
    if not p.is_file():
        return p
    if p.name.lower() == "cookie.txt":
        state = p.with_name("storage-state.json")
        try:
            if state.is_file() and state.stat().st_mtime > p.stat().st_mtime + 1:
                return state
        except OSError:
            pass
    return p


def load_cookie_file(path):
    """读取登录态文件：支持 cookie.txt（一行 a=1; b=2）和 Playwright storage-state.json。"""
    p = Path(path)
    text = p.read_text(encoding="utf-8-sig")
    if text.lstrip().startswith("{"):
        try:
            data = json.loads(text)
        except Exception as e:
            raise RuntimeError("登录态 JSON 解析失败（%s）：%s" % (path, e))
        raw_cookies = data.get("cookies") if isinstance(data, dict) else None
        if not isinstance(raw_cookies, list):
            raise RuntimeError("登录态 JSON 缺少 cookies 字段：%s" % path)
        cookies, seen = [], set()
        for c in raw_cookies:
            if not isinstance(c, dict):
                continue
            name = str(c.get("name") or "").strip()
            value = str(c.get("value") or "")
            if not name or not value or name in seen:
                continue
            domain = str(c.get("domain") or "").lstrip(".").lower()
            if domain and not (domain == "novelfm.com" or domain.endswith(".novelfm.com")):
                continue
            item = {"name": name, "value": value}
            if c.get("domain"):
                item["domain"] = c["domain"]
                item["path"] = c.get("path") or "/"
            else:
                item["url"] = COOKIE_URL
            for k in ("expires", "httpOnly", "secure", "sameSite"):
                if c.get(k) is not None:
                    item[k] = c[k]
            seen.add(name)
            cookies.append(item)
        if not cookies:
            raise RuntimeError("登录态 JSON 中没有可用的 novelfm Cookie：%s" % path)
        return cookies

    # 旧格式：一行 Cookie 字符串
    cands = []
    for line in text.splitlines():
        line = line.strip()
        if not line or re.search(r"[\u4e00-\u9fff]", line) or "=" not in line:
            continue
        cands.append(line)
    if not cands:
        raise RuntimeError("Cookie 文件中未找到有效 Cookie：%s" % path)
    raw = max(cands, key=lambda s: s.count("="))
    cookies, seen = [], set()
    for part in raw.split(";"):
        name, sep, value = part.strip().partition("=")
        name, value = name.strip(), value.strip()
        if not sep or not name or not value or name in seen:
            continue
        seen.add(name)
        cookies.append({"name": name, "value": value, "url": COOKIE_URL})
    if not cookies:
        raise RuntimeError("Cookie 解析失败：%s" % path)
    return cookies


def sync_cookie_source(ctx, source, log):
    """把浏览器里最新的 novelfm Cookie 写回登录态文件（自动续期，思路同 DataCollectionScript）。
    仅在登录态有效（含会话 Cookie）时写回；写入前保留 .bak。返回 "updated"/"unchanged"/None。"""
    if not source:
        return None
    p = Path(source)
    try:
        cookies = [c for c in ctx.cookies(COOKIE_URL) if _is_novelfm_cookie(c)]
    except Exception as e:
        log("提示：读取浏览器 Cookie 失败，跳过续期：%s" % e)
        return None
    names = {c["name"] for c in cookies if c.get("value")}
    if not cookies or not (names & set(COOKIE_SESSION_KEYS)):
        log("提示：浏览器中登录态 Cookie 不完整，跳过写回（避免覆盖有效登录文件）。")
        return None
    if not p.is_file():
        log("提示：登录态文件不存在，无法写回：%s" % p)
        return None
    raw_old = p.read_text(encoding="utf-8-sig", errors="replace")
    is_json = raw_old.lstrip().startswith("{")
    old_data = None
    if is_json:
        try:
            old_data = json.loads(raw_old)
        except Exception:
            old_data = None
        if not isinstance(old_data, dict):
            log("提示：登录态 JSON 文件已损坏，未写回：%s" % p)
            return None
    try:
        old_map = {c["name"]: c["value"] for c in load_cookie_file(p)}
    except Exception:
        old_map = {}
    new_map = {c["name"]: c["value"] for c in cookies if c.get("value")}
    changed = sorted(n for n in new_map if old_map.get(n) != new_map[n])
    if not changed and set(old_map) == set(new_map):
        log("登录态有效：%s 已是最新（%d 项）" % (p.name, len(new_map)))
        return "unchanged"
    bak_path = p.with_name(p.name + ".bak")
    made_backup = False
    if str(p.resolve()) not in _BACKED_UP:
        try:
            shutil.copyfile(p, bak_path)
            _BACKED_UP.add(str(p.resolve()))
            made_backup = True
        except Exception:
            pass
    if is_json:
        new_list = []
        for c in cookies:
            item = {k: c[k] for k in ("name", "value", "domain", "path", "expires", "httpOnly", "secure", "sameSite")
                    if k in c}
            new_list.append(item)
        others = [c for c in (old_data.get("cookies") or []) if isinstance(c, dict) and not _is_novelfm_cookie(c)]
        old_data["cookies"] = others + new_list
        content = json.dumps(old_data, ensure_ascii=False, indent=2)
    else:
        seen, parts = set(), []
        for c in cookies:
            n = c["name"]
            if n in seen or not c.get("value"):
                continue
            seen.add(n)
            parts.append("%s=%s" % (n, c["value"]))
        content = "; ".join(parts) + "\n"
    try:
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(content, encoding="utf-8", newline="\n")
        tmp.replace(p)
    except Exception as e:
        log("提示：登录态写回失败（不影响本次上传）：%s" % e)
        return None
    detail = ""
    if changed:
        detail = "，%d 项值更新（%s%s）" % (len(changed), "、".join(changed[:5]), "等" if len(changed) > 5 else "")
    log("登录态已自动续期并写回 %s（共 %d 项%s）%s" % (
        p.name, len(new_map), detail, "，旧文件已备份为 %s" % bak_path.name if made_backup else ""))
    return "updated"


def browser_hwnds():
    """返回当前 Edge/Chrome 顶层浏览器窗口句柄集合，供工作台后台控制。"""
    if os.name != "nt":
        return set()
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    found = set()

    def _is_browser_proc(pid):
        try:
            h = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                return False
            try:
                buf = ctypes.create_unicode_buffer(260)
                size = wintypes.DWORD(260)
                if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                    return os.path.basename(buf.value).lower() in ("msedge.exe", "chrome.exe")
            finally:
                kernel32.CloseHandle(h)
        except Exception:
            return False

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _lparam):
        if user32.IsWindowVisible(hwnd) and user32.GetWindowTextLengthW(hwnd) > 0:
            cls = ctypes.create_unicode_buffer(128)
            user32.GetClassNameW(hwnd, cls, 128)
            if cls.value == "Chrome_WidgetWin_1":
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if _is_browser_proc(pid.value):
                    found.add(int(hwnd))
        return True

    user32.EnumWindows(cb, 0)
    return found


def new_browser_hwnd(before: set):
    """在启动前后窗口差分中挑出本次上传的浏览器窗口句柄。"""
    import ctypes
    from ctypes import wintypes

    candidates = browser_hwnds() - set(before)
    if not candidates:
        return 0

    def _area(hwnd):
        rect = wintypes.RECT()
        ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect))
        return max(0, rect.right - rect.left) * max(0, rect.bottom - rect.top)

    return max(candidates, key=_area)


def minimize_hwnd(hwnd):
    if not hwnd or os.name != "nt":
        return False
    try:
        import ctypes
        return bool(ctypes.windll.user32.ShowWindow(int(hwnd), 6))  # SW_MINIMIZE
    except Exception:
        return False


def launch_browser(p, headless, viewport, profile=None):
    """用本机已装的 Edge 打开专用 profile；没有 Edge 时退回 Chrome。
    profile 可指定为其他 Edge/Chrome 用户数据目录（如复用已登录的默认 Edge 配置）。"""
    args = ["--disable-blink-features=AutomationControlled", "--no-first-run", "--no-default-browser-check"]
    # 工作台模式：浏览器初始即最小化到后台，工作台窗口保持可见
    if (not headless) and os.environ.get("UPLOADER_WORKBENCH") and os.environ.get("UPLOADER_BROWSER_BACKGROUND", "1") != "0":
        args.append("--start-minimized")
    profile_dir = str(profile or PROFILE)
    errors = []
    for channel in ("msedge", "chrome"):
        try:
            return p.chromium.launch_persistent_context(
                user_data_dir=profile_dir,
                channel=channel,
                headless=headless,
                viewport=viewport,
                ignore_default_args=["--no-sandbox", "--enable-automation"],
                args=args,
            )
        except Exception as e:
            errors.append("%s: %s" % (channel, str(e).splitlines()[0][:120] if str(e) else type(e).__name__))
    raise RuntimeError(
        "无法启动浏览器（已依次尝试 Edge、Chrome）：%s\n"
        "请确认：1) 已安装 Microsoft Edge 或 Chrome；2) 若提示 user data directory is already in use，"
        "先关闭占用该配置目录的浏览器窗口（上传时脚本自己要独占该目录）。" % "；".join(errors)
    )


def keep_open(page, log, prompt):
    """结束后保持浏览器打开，等待人工确认（按任意键）或直接把浏览器窗口关掉。"""
    print(prompt, flush=True)
    if not (sys.stdin and sys.stdin.isatty()):
        log("当前不是交互终端：浏览器窗口保持打开，直接关掉浏览器窗口即可结束脚本。")
        while True:
            try:
                page.wait_for_timeout(500)
            except Exception:
                return
    try:
        import msvcrt
        while True:
            try:
                page.wait_for_timeout(300)
            except Exception:
                return  # 用户已直接关闭浏览器窗口
            if msvcrt.kbhit():
                msvcrt.getwch()
                return
    except Exception:
        # 极端情况（无控制台 API）：退回阻塞等待
        try:
            input()
        except Exception:
            while True:
                try:
                    page.wait_for_timeout(1000)
                except Exception:
                    return


def wait_until(page, cond, timeout, interval=0.5):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if cond():
                return True
        except Exception:
            pass
        page.wait_for_timeout(int(interval * 1000))
    return False


LOGIN_EXPIRED_HINT = (
    "登录态已失效（Cookie 过期或被挤下线）。解决办法：\n"
    "  1) 在音乐生产工作台「设置」页点击对应平台登录（或在弹出窗口登录后按回车）；\n"
    "  2) 也可以运行本目录的 run_login.bat 登录；\n"
    "  3) 登录成功后重新运行本脚本即可，脚本会自动把新登录态写回 cookie 文件。"
)


def ensure_login(page, headed, log, wait_login=False):
    page.goto(UPLOAD_URL, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(random.randint(2500, 4000))
    if "/login" in page.url:
        if not (headed and wait_login):
            raise RuntimeError(LOGIN_EXPIRED_HINT)
        log("登录态已失效：请在弹出的 Edge 窗口里用手机号+验证码登录（最多等 5 分钟）……")
        t0 = time.time()
        while time.time() - t0 < 300:
            page.wait_for_timeout(1500)
            if "/login" not in page.url and "novelfm.com" in page.url:
                break
        if "/login" in page.url:
            raise RuntimeError("等待登录超时（5 分钟）。" + LOGIN_EXPIRED_HINT)
        # 登录后无论落在哪个页面，都回到上传页
        page.goto(UPLOAD_URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(random.randint(1800, 3000))
        if "/login" in page.url:
            raise RuntimeError(LOGIN_EXPIRED_HINT)
    ready = wait_until(page, lambda: page.locator("text=点击添加歌曲").count() > 0, 20)
    if not ready:
        raise RuntimeError("上传页未加载完成（当前地址：%s）。请检查网络/登录态后重试。" % page.url)
    log("已进入上传页：%s" % page.title())


def ensure_session(page):
    """每首歌开始前检查是否被踢回登录页；避免中途失效后报一堆看不懂的元素超时。"""
    if "/login" in page.url:
        raise RuntimeError("填写过程中" + LOGIN_EXPIRED_HINT)


def wait_if_paused(flag_path, log):
    """协作式挂起：旗标文件存在时在当前歌曲边界等待，不终止进程与浏览器。"""
    if not flag_path or not os.path.isfile(flag_path):
        return
    log("=== 已挂起，等待继续 ===")
    while os.path.isfile(flag_path):
        time.sleep(0.5)
    log("=== 已继续上传 ===")


def shot(page, name):
    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    path = SHOT_DIR / ("%s_%s.png" % (datetime.now().strftime("%H%M%S"), safe_name(name)))
    try:
        page.screenshot(path=str(path))
    except Exception:
        pass
    return path


def add_song_block(page, i, log):
    """点击底部“点击添加歌曲”，等待歌曲 i+1 的表单出现（i 为 0 基下标）。"""
    add = page.locator("text=点击添加歌曲").last
    add.scroll_into_view_if_needed()
    human_pause(page, 1.3)
    add.click()
    ok = wait_until(page, lambda: page.locator("#songs_%d_name_input" % i).count() > 0, 20)
    if not ok:
        raise RuntimeError("点击“点击添加歌曲”后未出现歌曲 %d 表单" % (i + 1))
    page.wait_for_timeout(random.randint(1000, 1800))
    log("已添加歌曲 %d 表单" % (i + 1))


def pick_file(page, trigger, path):
    """点击 trigger 触发文件选择框并塞入文件。"""
    human_pause(page, 0.9)
    with page.expect_file_chooser(timeout=10000) as fc:
        trigger.click()
    fc.value.set_files(str(path))
    human_pause(page, 0.5)


def upload_audio(page, i, path, log):
    box = page.locator("#songs_%d_songFile" % i)
    box.scroll_into_view_if_needed()
    human_pause(page, 0.7)
    if "上传完成" in box.inner_text() and path.name in box.inner_text():
        log("  音频已上传过，跳过")
        return
    log("  上传音频：%s (%.1fMB)" % (path.name, path.stat().st_size / 1048576))
    pick_file(page, box.locator(".common-file-upload-wrapper"), path)
    ok = wait_until(page, lambda: "上传完成" in box.inner_text() or "失败" in box.inner_text(), 240)
    txt = box.inner_text().replace("\n", " | ")
    if not ok or "上传完成" not in txt:
        raise RuntimeError("音频上传失败：%s" % (txt[:120] or "超时无提示"))
    human_pause(page, 0.5)
    log("  ✓ 音频：%s" % txt)


def upload_lyric(page, i, path, log):
    box = page.locator("#songs_%d_lyricFile" % i)
    box.scroll_into_view_if_needed()
    human_pause(page, 0.7)
    log("  上传歌词：%s" % path.name)
    pick_file(page, box.locator(".common-file-upload-wrapper"), path)
    ok = wait_until(page, lambda: "上传完成" in box.inner_text() or "失败" in box.inner_text(), 60)
    txt = box.inner_text().replace("\n", " | ")
    if not ok or "上传完成" not in txt:
        raise RuntimeError("歌词上传失败（%s）：%s" % (path.name, txt[:120] or "超时无提示"))
    human_pause(page, 0.5)
    log("  ✓ 歌词：%s" % txt)


def upload_cover(page, i, path, log):
    box = page.locator("#songs_%d_coverImage" % i)
    box.scroll_into_view_if_needed()
    human_pause(page, 0.8)
    if box.locator("img").count() > 0:
        log("  封面已上传过，跳过")
        return
    log("  上传封面：%s" % path.name)
    pick_file(page, box.locator(".image-upload-input-btn"), path)
    modal = page.locator(".arco-modal").filter(has_text="裁剪图片")
    if not wait_until(page, lambda: modal.count() > 0, 15, 0.4):
        raise RuntimeError("封面裁剪弹窗未出现")
    page.wait_for_timeout(random.randint(800, 1500))
    confirm = modal.first.locator("button", has_text="确定").first
    if not wait_until(page, lambda: confirm.is_enabled(), 5, 0.3):
        raise RuntimeError("封面裁剪弹窗的“确定”按钮不可用")
    human_pause(page, 1.0)
    confirm.click()
    ok = wait_until(
        page,
        lambda: box.locator("img").count() > 0 and modal.count() == 0
        and "上传中" not in box.inner_text() and "失败" not in box.inner_text(),
        60,
    )
    if not ok:
        tip = box.inner_text().strip()
        if "失败" in tip:
            raise RuntimeError("封面处理失败：%s" % tip[:80])
        raise RuntimeError("封面确认后未完成上传（当前状态：%s）" % (tip[:80] or "无提示"))
    human_pause(page, 0.8)
    log("  ✓ 封面已上传并确认裁剪")


def add_self(page, i, role, log):
    cid = ROLE_CTRL[role] % i
    box = page.locator("#" + cid)
    box.scroll_into_view_if_needed()
    human_pause(page, 0.7)
    if box.inner_text().strip() != "添加自己":
        log("  %s 已有艺人，跳过" % ROLE_NAMES[role])
        return
    btn = box.locator(".add-self-inside").first
    human_pause(page, 0.8)
    btn.click(timeout=8000)
    ok = wait_until(page, lambda: box.inner_text().strip() != "添加自己", 8, 0.4)
    page.keyboard.press("Escape")
    page.wait_for_timeout(random.randint(350, 750))
    if not ok:
        raise RuntimeError("%s 点击“添加自己”后未出现艺人标签" % ROLE_NAMES[role])
    log("  ✓ %s：%s" % (ROLE_NAMES[role], box.inner_text().replace("\n", " ").strip()))


def set_radio(page, cid, label_text, log, what):
    box = page.locator("#" + cid)
    box.scroll_into_view_if_needed()
    human_pause(page, 1.0)
    box.locator("label.arco-radio", has_text=label_text).first.click()
    page.wait_for_timeout(random.randint(500, 1000))
    log("  ✓ %s：%s" % (what, label_text))


def fill_song(page, i, song, cfg, log):
    title = song["title"]
    log("=== 歌曲 %d：%s ===" % (i + 1, title))
    page.locator("#songs_%d_name_input" % i).wait_for(state="attached", timeout=15000)
    page.locator("#songs_%d_name_input" % i).scroll_into_view_if_needed()
    human_pause(page, 1.0)

    # 音乐类型（默认原创）
    if cfg.get("song_type", "original") == "cover":
        set_radio(page, "songs_%d_type" % i, "翻唱", log, "音乐类型")

    # 作品名称先填，方便肉眼核对（逐字输入，节奏随机，避免瞬间填完）
    name_input = page.locator("#songs_%d_name_input" % i)
    name_input.click()
    human_pause(page, 0.5)
    if title.isascii():
        name_input.fill("")
        name_input.press_sequentially(title, delay=random.randint(45, 105))
    else:
        name_input.fill(title)
    human_pause(page, 0.7)
    if name_input.input_value() != title:
        raise RuntimeError("作品名称填写失败")

    # 完整歌曲 / 歌词
    human_pause(page, 0.6)
    upload_audio(page, i, song["audio"], log)
    human_pause(page, 0.5)
    upload_lyric(page, i, song["lyric_upload"], log)

    # 词作者 / 曲作者 / 歌手 -> 添加自己
    human_pause(page, 0.5)
    for role in cfg.get("add_self_roles", []):
        if role in ROLE_NAMES:
            add_self(page, i, role, log)

    # 是否为AI作品
    ai_box = page.locator("#songs_%d_ai_usage_type" % i)
    ai_box.scroll_into_view_if_needed()
    human_pause(page, 0.8)
    want_val = "1" if cfg.get("ai_work", False) else ""
    cur = ai_box.locator("input[type=radio]:checked").first.get_attribute("value")
    if cur != want_val:
        set_radio(page, "songs_%d_ai_usage_type" % i, "是" if want_val == "1" else "否", log, "是否为AI作品")
        cur = ai_box.locator("input[type=radio]:checked").first.get_attribute("value")
        if cur != want_val:
            raise RuntimeError("是否为AI作品选中状态不对")
    else:
        log("  ✓ 是否为AI作品：%s（已是目标值）" % ("是" if want_val == "1" else "否"))

    # 封面（上传后要确认裁剪弹窗）
    human_pause(page, 0.7)
    upload_cover(page, i, song["cover"], log)

    # 校验
    checks = []
    checks.append(("作品名称", name_input.input_value() == title))
    checks.append(("完整歌曲", "上传完成" in page.locator("#songs_%d_songFile" % i).inner_text()))
    checks.append(("歌词", "上传完成" in page.locator("#songs_%d_lyricFile" % i).inner_text()))
    for role in cfg.get("add_self_roles", []):
        if role in ROLE_NAMES:
            checks.append((ROLE_NAMES[role], page.locator("#" + ROLE_CTRL[role] % i).inner_text().strip() != "添加自己"))
    cover_box = page.locator("#songs_%d_coverImage" % i)
    checks.append(("歌曲封面", cover_box.locator("img").count() > 0
                   and "上传中" not in cover_box.inner_text() and "失败" not in cover_box.inner_text()))
    checks.append(("AI状态", ai_box.locator("input[type=radio]:checked").first.get_attribute("value") == want_val))
    bad = [n for n, ok in checks if not ok]
    if bad:
        raise RuntimeError("以下字段校验未通过：" + "、".join(bad))
    shot(page, "%02d_%s_done" % (i + 1, title))
    log("=== 歌曲 %d 填写完成 ✓ ===" % (i + 1))


# ---------------------------------------------------------------- folder picker
def _native_pick_folder(title, initial=None):
    """Windows 原生“浏览文件夹”对话框（纯 ctypes，不依赖 tkinter）。取消返回 None。"""
    import ctypes
    from ctypes import wintypes

    shell32 = ctypes.windll.shell32
    ole32 = ctypes.windll.ole32
    user32 = ctypes.windll.user32

    ole32.CoInitialize(None)
    shell32.SHBrowseForFolderW.restype = ctypes.c_void_p
    shell32.SHBrowseForFolderW.argtypes = [ctypes.c_void_p]
    shell32.SHGetPathFromIDListW.restype = wintypes.BOOL
    shell32.SHGetPathFromIDListW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR]
    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    user32.SendMessageW.restype = ctypes.c_ssize_t
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.SetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPCWSTR]
    kernel32 = ctypes.windll.kernel32
    kernel32.GetConsoleWindow.restype = wintypes.HWND

    BIF_RETURNONLYFSDIRS = 0x0001
    BIF_EDITBOX = 0x0010
    BIF_NEWDIALOGSTYLE = 0x0040
    BFFM_INITIALIZED = 1
    BFFM_SETSELECTIONW = 0x0400 + 103

    class BROWSEINFOW(ctypes.Structure):
        _fields_ = [
            ("hwndOwner", wintypes.HWND),
            ("pidlRoot", ctypes.c_void_p),
            ("pszDisplayName", wintypes.LPWSTR),
            ("lpszTitle", wintypes.LPCWSTR),
            ("ulFlags", wintypes.UINT),
            ("lpfn", ctypes.c_void_p),
            ("lParam", wintypes.LPARAM),
            ("iImage", ctypes.c_int),
        ]

    CALLBACK = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HWND, wintypes.UINT, ctypes.c_ssize_t, ctypes.c_ssize_t)
    init_path = initial or ""

    def _cb(hwnd, msg, lparam, data):
        if msg == BFFM_INITIALIZED:
            try:
                user32.SetWindowTextW(hwnd, title)  # 对话框窗口标题
            except Exception:
                pass
            if init_path:
                buf = ctypes.create_unicode_buffer(init_path)
                user32.SendMessageW(hwnd, BFFM_SETSELECTIONW, 1, ctypes.cast(buf, ctypes.c_void_p).value or 0)
        return 0

    cb = CALLBACK(_cb)
    disp = ctypes.create_unicode_buffer(260)
    bi = BROWSEINFOW()
    owner = user32.GetForegroundWindow() or kernel32.GetConsoleWindow()
    bi.hwndOwner = owner
    bi.pszDisplayName = ctypes.cast(disp, ctypes.c_void_p).value  # 可写缓冲区
    bi.lpszTitle = title
    bi.ulFlags = BIF_RETURNONLYFSDIRS | BIF_NEWDIALOGSTYLE | BIF_EDITBOX
    bi.lpfn = ctypes.cast(cb, ctypes.c_void_p)
    bi.lParam = 0

    pidl = shell32.SHBrowseForFolderW(ctypes.byref(bi))
    if not pidl:
        return None
    out = ctypes.create_unicode_buffer(32768)
    ok = shell32.SHGetPathFromIDListW(ctypes.c_void_p(pidl), out)
    ole32.CoTaskMemFree(ctypes.c_void_p(pidl))
    return out.value if (ok and out.value) else None


def _native_msgbox(text, caption="提示", flags=0x30):
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    user32.MessageBoxW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT]
    user32.MessageBoxW.restype = ctypes.c_int
    return user32.MessageBoxW(None, text, caption, flags)


def is_songs_folder(folder):
    p = Path(folder)
    if not p.is_dir():
        return False
    return (all((p / n).is_dir() for n in ("音频", "封面", "歌词"))
            or all((p / n).is_dir() for n in ("songs", "covers", "lyrics")))


def _has_audio_file(folder):
    folder = Path(folder)
    for name in ("音频", "songs", "Songs", "audio"):
        d = folder / name
        if d.is_dir():
            try:
                return any(p.is_file() and p.suffix.lower() in AUDIO_EXT for p in d.iterdir())
            except OSError:
                return False
    return False


def find_latest_songs_folder(root):
    """在导出根目录下找名称最大的日期文件夹（YYYY-MM-DD），且素材结构完整、含至少 1 个音频；找不到返回 None。"""
    try:
        p = Path(root)
        if not p.is_dir():
            return None
        subs = sorted([d for d in p.iterdir() if d.is_dir()], key=lambda x: x.name, reverse=True)
        for d in subs:
            if is_songs_folder(d) and _has_audio_file(d):
                return str(d)
    except Exception:
        pass
    return None


def choose_songs_folder(cfg, log):
    """弹出文件夹选择框让用户选当天的歌曲文件夹；选错会提示重选，取消返回 None。"""
    log("请在弹出的窗口里选择当天导出的歌曲文件夹……")
    guess = ""
    for k in ("last_dir", "songs_dir"):
        g = cfg.get(k) or ""
        if g and Path(g).is_dir():
            guess = g
            break
    if not guess:
        cands = []
        env_root = cfg.get("exports_root") or ""
        if env_root:
            cands.append(Path(env_root))
        cands += [
            BASE / "exports",
            Path.home() / "Desktop",
            Path.home() / "OneDrive" / "Desktop",
        ]
        for cand in cands:
            if not cand.is_dir():
                continue
            subs = sorted([d for d in cand.iterdir() if d.is_dir()], key=lambda x: x.name)
            guess = str(subs[-1]) if subs else str(cand)
            break
    title = "请选择当天导出的歌曲文件夹（里面有 音频、封面、歌词 或 songs、covers、lyrics）"
    while True:
        folder = _native_pick_folder(title, guess)
        if not folder:
            log("已取消，未上传任何内容。")
            return None
        folder = folder.rstrip("\\/")
        if is_songs_folder(folder):
            return folder
        _native_msgbox("这个文件夹里没有素材子目录：\n\n%s\n\n需要 音频、封面、歌词 三个子文件夹（或 songs、covers、lyrics）。\n请选择当天导出的那个文件夹（例如 2026-12-22）。" % folder,
                       "文件夹不对", 0x30)
        g = Path(folder)
        guess = str(g.parent) if g.parent == g else str(g)

# ---------------------------------------------------------------- config / cli helpers
def load_config(log):
    """读取 config.json；损坏时备份并用默认值，非法字段回退并提示。"""
    cfg = dict(DEFAULT_CONFIG)
    if not CONFIG_PATH.exists():
        save_config(cfg, log)
        log("已生成默认配置：%s" % CONFIG_PATH)
        return cfg
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            raise ValueError("顶层不是 JSON 对象")
        cfg.update(data)
    except Exception as e:
        bak = CONFIG_PATH.with_name("config.bad_%s.json" % datetime.now().strftime("%Y%m%d_%H%M%S"))
        try:
            shutil.copyfile(CONFIG_PATH, bak)
            log("配置文件解析失败（%s），已备份为 %s，本次使用默认配置。" % (e, bak.name))
        except Exception:
            log("配置文件解析失败（%s），本次使用默认配置。" % e)
    # 工作台统一配置优先于便携版 config.json，防止旧路径覆盖统一配置
    if os.environ.get("UPLOADER_WORKBENCH"):
        for key, env_key in (("exports_root", "UPLOADER_EXPORTS_ROOT"), ("cookie_file", "UPLOADER_COOKIE")):
            raw = os.environ.get(env_key)
            if raw:
                cfg[key] = raw
        for key, env_key in (
            ("action_delay_min", "UPLOADER_ACTION_DELAY_MIN"),
            ("action_delay_max", "UPLOADER_ACTION_DELAY_MAX"),
            ("song_interval_min", "UPLOADER_SONG_INTERVAL_MIN"),
            ("song_interval_max", "UPLOADER_SONG_INTERVAL_MAX"),
        ):
            raw = os.environ.get(env_key)
            if raw:
                try:
                    cfg[key] = float(raw)
                except ValueError:
                    pass
    if cfg.get("song_type") not in ("original", "cover"):
        log("配置 song_type=%r 无效，按 original（原创）处理。" % (cfg.get("song_type"),))
        cfg["song_type"] = "original"
    roles = cfg.get("add_self_roles")
    if not isinstance(roles, list):
        log("配置 add_self_roles 不是列表，按默认四个角色处理。")
        cfg["add_self_roles"] = list(DEFAULT_CONFIG["add_self_roles"])
    else:
        unknown = [r for r in roles if r not in ROLE_NAMES]
        if unknown:
            log("配置 add_self_roles 含未知角色 %s，已忽略。" % "、".join(map(str, unknown)))
            cfg["add_self_roles"] = [r for r in roles if r in ROLE_NAMES]
    if not isinstance(cfg.get("songs_dir"), str):
        cfg["songs_dir"] = ""
    for k in ("auto_latest", "auto_wait_login"):
        if not isinstance(cfg.get(k), bool):
            log("配置 %s 不是 true/false，已回退默认 %s。" % (k, DEFAULT_CONFIG[k]))
            cfg[k] = DEFAULT_CONFIG[k]
    if not isinstance(cfg.get("exports_root"), str) or not cfg["exports_root"].strip():
        cfg["exports_root"] = DEFAULT_CONFIG["exports_root"]
    # 速度参数校验：非法/倒挂时回退默认值并提示
    for lo_key, hi_key, dlo, dhi in (
        ("action_delay_min", "action_delay_max", 0.5, 1.2),
        ("song_interval_min", "song_interval_max", 4.0, 9.0),
    ):
        try:
            lo, hi = float(cfg.get(lo_key)), float(cfg.get(hi_key))
        except (TypeError, ValueError):
            log("配置 %s/%s 不是数字，已回退默认 %.1f~%.1f 秒。" % (lo_key, hi_key, dlo, dhi))
            lo, hi = dlo, dhi
        if lo < 0 or hi < lo or hi > 120:
            log("配置 %s/%s 超出合理范围（要求 0≤下限≤上限≤120），已回退默认 %.1f~%.1f 秒。" % (
                lo_key, hi_key, dlo, dhi))
            lo, hi = dlo, dhi
        cfg[lo_key], cfg[hi_key] = lo, hi
    return cfg


def save_config(cfg, log=None):
    """原子写入 config.json（先写临时文件再替换）。"""
    try:
        tmp = CONFIG_PATH.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(CONFIG_PATH)
        return True
    except Exception as e:
        if log:
            log("提示：写入 config.json 失败（%s），不影响本次上传。" % e)
        return False


def resolve_selection(args, total):
    """计算要填写的 0 基半开区间 [start, end)；参数非法时抛 ValueError。"""
    start, end = 0, total
    if args.test is not None:
        if args.test < 1:
            raise ValueError("--test 需要正整数，实际：%s" % args.test)
        end = min(args.test, total)
    if args.range_:
        m = re.fullmatch(r"\s*(\d+)\s*-\s*(\d+)\s*", args.range_)
        if not m:
            raise ValueError("--range 格式应为 a-b（例如 3-6），实际：%s" % args.range_)
        a, b = int(m.group(1)), int(m.group(2))
        if a < 1 or b < a:
            raise ValueError("--range 要求 1 ≤ a ≤ b，实际：%s" % args.range_)
        start, end = min(a - 1, total), min(b, total)
    if args.start is not None:
        if args.start < 1:
            raise ValueError("--start 需要 ≥1 的整数，实际：%s" % args.start)
        start = min(args.start - 1, total)
        if args.count is None:
            end = total
        else:
            if args.count < 1:
                raise ValueError("--count 需要正整数，实际：%s" % args.count)
            end = min(start + args.count, total)
    elif args.count is not None:
        raise ValueError("--count 需要和 --start 一起使用")
    return start, end


def write_results(results, log):
    try:
        out = LOG_DIR / ("result_%s.json" % datetime.now().strftime("%Y%m%d_%H%M%S"))
        out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        log("结果已保存：%s" % out)
    except Exception as e:
        log("提示：结果文件保存失败：%s" % e)


def pid_alive(pid):
    """仅用 ctypes 判断 PID 是否存活；不派生子进程、不受宿主沙箱限制。"""
    if not pid or int(pid) <= 0:
        return False
    if os.name != "nt":
        try:
            os.kill(int(pid), 0)
            return True
        except OSError:
            return False
    try:
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        try:
            code = ctypes.c_ulong()
            if k.GetExitCodeProcess(h, ctypes.byref(code)):
                return code.value == 259  # STILL_ACTIVE
            return True
        finally:
            k.CloseHandle(h)
    except Exception:
        return False


class SessionRecorder:
    """实时会话状态：每首填写完成即原子落盘，供工作台重启后重连与进度同步。"""

    def __init__(self, log, *, folder, total, start, end, log_file, workbench):
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.path = BASE / "session.json"
        self.data = {
            "pid": os.getpid(),
            "folder": str(folder),
            "total": int(total),
            "start": int(start),
            "end": int(end),
            "done": 0,
            "current_title": "",
            "results": [],
            "status": "running",
            "log_file": str(log_file),
            "started_at": now,
            "updated_at": now,
            "workbench": bool(workbench),
            "message": "",
        }
        self.write()

    def update(self, **fields):
        self.data.update(fields)
        self.data["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.write()

    def write(self):
        tmp = self.path.with_name(
            "%s.%d.%s.tmp" % (self.path.name, os.getpid(), uuid.uuid4().hex[:8])
        )
        try:
            tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, self.path)
        except Exception:
            try:
                tmp.unlink()
            except OSError:
                pass


def active_session_warning(log):
    """若同一上传目录已有活跃会话，提示并避免重复填表。"""
    path = BASE / "session.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    if not isinstance(data, dict) or data.get("status") != "running":
        return ""
    pid = data.get("pid")
    if pid == os.getpid() or not pid_alive(pid):
        return ""
    return "检测到已有上传任务仍在运行（PID %s，进度 %s/%s），请先重新连接或等待完成，避免重复填表" % (
        pid, data.get("done", 0), data.get("total", 0)
    )


# ---------------------------------------------------------------- main
def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    ap = argparse.ArgumentParser(description="番茄音频创作平台 批量上传歌曲")
    ap.add_argument("folder", nargs="?", help="歌曲素材目录（可把文件夹直接拖到 run_upload.bat 上）")
    ap.add_argument("--dir", help="歌曲素材目录（默认取 config.json 的 songs_dir）")
    ap.add_argument("--list", action="store_true", help="只按顺序列出识别到的歌曲，不上传")
    ap.add_argument("--test", type=int, help="只填前 N 首")
    ap.add_argument("--range", dest="range_", help="只填第 a-b 首，如 3-6（含两端）")
    ap.add_argument("--start", type=int, help="从第 N 首开始（1 基）")
    ap.add_argument("--count", type=int, help="从 start 起连续填 N 首")
    ap.add_argument("--headless", action="store_true", help="隐藏浏览器窗口")
    ap.add_argument("--browser-profile", help="浏览器用户数据目录（默认用本目录的 edge-profile）")
    ap.add_argument("--cookie-file", help="cookie.txt 或 storage-state.json 路径（默认取工作台内部采集登录态）")
    ap.add_argument("--wait-login", action="store_true", help="登录态失效时停在登录页等手动登录（默认已开启，可用 --no-wait-login 关闭）")
    ap.add_argument("--no-wait-login", action="store_true", help="登录态失效时立即报错退出，不等待手动登录")
    ap.add_argument("--pick-folder", action="store_true", help="强制弹出文件夹选择框（忽略 auto_latest 自动选择）")
    ap.add_argument("--auto-close", action="store_true", help="填完自动关闭浏览器（不提交，仅用于测试）")
    ap.add_argument("--next", action="store_true", help="全部填完后自动点击“下一步”")
    args = ap.parse_args()

    log = Logger()
    cfg = load_config(log)
    if args.folder:
        cfg["songs_dir"] = args.folder.strip().strip('"')
    if args.dir:
        cfg["songs_dir"] = args.dir.strip().strip('"')
    picked_by_dialog = False
    if args.pick_folder and not (args.folder or args.dir):
        cfg["songs_dir"] = ""  # --pick-folder：忽略 config 里的 songs_dir，强制弹窗手选
    if not cfg["songs_dir"] and not args.pick_folder and cfg.get("auto_latest"):
        latest = find_latest_songs_folder(cfg.get("exports_root") or "")
        if latest:
            cfg["songs_dir"] = latest
            log("自动选择最新素材目录：%s（如需手选，拖文件夹到 bat 或加 --pick-folder）" % Path(latest).name)
            saved = dict(cfg)
            saved["last_dir"] = latest
            saved["songs_dir"] = ""
            save_config(saved, log)
    if not cfg["songs_dir"]:
        picked = choose_songs_folder(cfg, log)
        if not picked:
            sys.exit(0)
        cfg["songs_dir"] = picked
        picked_by_dialog = True
    if picked_by_dialog or args.folder or args.dir:
        saved = dict(cfg)
        saved["last_dir"] = str(Path(cfg["songs_dir"]))
        saved["songs_dir"] = ""  # 只记住上次位置(last_dir)，不记住文件夹，保证下次双击仍然弹窗选择
        save_config(saved, log)

    # 安全闸：测试 / 部分填写 / 自动关闭模式一律不允许自动点“下一步”
    partial = bool(args.auto_close or args.test is not None or args.range_ or args.start is not None or args.count is not None)
    if args.next:
        if partial:
            log("提示：测试/部分填写模式下忽略 --next，不会自动点“下一步”。")
        else:
            cfg["click_next_step"] = True
    if partial and cfg.get("click_next_step"):
        log("提示：测试/部分填写模式已强制禁用自动点“下一步”，填完请人工核对后自己点。")
        cfg["click_next_step"] = False
    headless = bool(args.headless or cfg.get("headless"))

    try:
        songs = build_songs(cfg["songs_dir"], bool(cfg.get("strip_lyric_header", True)), log, strict=not args.list)
    except RuntimeError as e:
        log("出错：%s" % e)
        log("请选择「当天导出的歌曲文件夹」（里面有 音频/封面/歌词 或 songs/covers/lyrics 子文件夹），不要选上一层目录。")
        sys.exit(1)
    log("共发现 %d 首可上传歌曲（目录：%s）" % (len(songs), Path(cfg["songs_dir"]).name))
    if args.list:
        for k, s in enumerate(songs, 1):
            log("%02d. %s" % (k, s["title"]))
        log("（仅列出顺序，未上传）")
        return

    try:
        start, end = resolve_selection(args, len(songs))
    except ValueError as e:
        log("参数错误：%s" % e)
        sys.exit(2)
    todo = songs[start:end]
    if not todo:
        log("没有需要填写的歌曲（区间为空，共 %d 首）" % len(songs))
        return
    log("本次填写：第 %d ~ %d 首，共 %d 首" % (start + 1, end, len(todo)))
    configure_pace(cfg)
    log("速度控制：操作间隔 %.2f~%.2f 秒、歌曲间隔 %.1f~%.1f 秒（随机波动，可在 config.json 调整）" % (
        cfg["action_delay_min"], cfg["action_delay_max"], cfg["song_interval_min"], cfg["song_interval_max"]))
    if cfg.get("click_next_step"):
        log("注意：已开启填完自动点“下一步”；如需人工核对后提交，请把 config.json 的 click_next_step 改为 false。")
    elif not args.auto_close:
        log("填完后不会自动提交：浏览器保持打开，人工核对无误后自己点“下一步”。")

    wait_login = args.wait_login or (cfg.get("auto_wait_login", True) and not args.no_wait_login)
    cookie_file = args.cookie_file or cfg.get("cookie_file") or ""
    cookie_source = ""
    if cookie_file:
        if not Path(cookie_file).is_file():
            local = BASE / "cookie.txt"
            if local.is_file():
                log("提示：配置的登录态文件不存在（%s），改用项目内 cookie.txt" % cookie_file)
                cookie_file = str(local)
            else:
                log("提示：cookie 文件不存在，跳过注入：%s" % cookie_file)
                cookie_file = ""
    if cookie_file:
        src = resolve_cookie_source(cookie_file)
        if src != Path(cookie_file):
            log("检测到更新的登录态文件，改用：%s" % src)
        cookie_source = str(src)

    warning = active_session_warning(log)
    if warning:
        log(warning)
        sys.exit(1)

    from playwright.sync_api import sync_playwright

    recorder = SessionRecorder(
        log, folder=cfg["songs_dir"], total=len(todo), start=start + 1, end=end,
        log_file=log.path, workbench=os.environ.get("UPLOADER_WORKBENCH"),
    )
    results, failed, fatal = [], None, None
    page = None
    login_ok = False
    with sync_playwright() as p:
        hwnds_before = browser_hwnds() if os.environ.get("UPLOADER_WORKBENCH") else set()
        try:
            ctx = launch_browser(p, headless, {"width": 1440, "height": 1000}, args.browser_profile)
        except Exception as e:
            log("启动浏览器失败：%s" % e)
            recorder.update(status="failed", message="启动浏览器失败：%s" % e)
            write_results(results, log)
            sys.exit(1)
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.set_default_timeout(20000)
            if hwnds_before:
                # 浏览器窗口一出现就立刻最小化到后台，工作台窗口保持可见
                for _ in range(20):
                    browser_hwnd = new_browser_hwnd(hwnds_before)
                    if browser_hwnd:
                        minimize_hwnd(browser_hwnd)
                        log("=== 浏览器窗口句柄：%d ===" % browser_hwnd)
                        break
                    page.wait_for_timeout(150)
            if cookie_source:
                cookies = load_cookie_file(cookie_source)
                ctx.add_cookies(cookies)
                log("已从登录态文件注入：%d 项（%s）" % (len(cookies), cookie_source))
            ensure_login(page, not headless, log, wait_login)
            if hwnds_before:
                minimize_hwnd(new_browser_hwnd(hwnds_before) or 0)
            login_ok = True
            if cookie_source:
                sync_cookie_source(ctx, cookie_source, log)
            human_pause(page, 2.0)

            # 一律从空页面开始：先建第 1 个歌曲块
            if page.locator("#songs_0_name_input").count() == 0:
                add_song_block(page, 0, log)
            if start > 0 and page.locator("#songs_%d_name_input" % start).count() == 0:
                # 非首段填写需要先补齐前面的空歌曲块（页面表单是顺序渲染的）
                for k in range(1, start + 1):
                    if page.locator("#songs_%d_name_input" % k).count() == 0:
                        add_song_block(page, k, log)

            for idx, song in enumerate(todo):
                i = start + idx
                ensure_session(page)
                # 挂起点放在歌曲边界、随机休息之前：点挂起后当前这首填完即停，不再多等
                wait_if_paused(os.environ.get("UPLOADER_PAUSE_FLAG", ""), log)
                if idx > 0:
                    gap = _sleep_random(page, *_PACE["song"])
                    log("  随机休息 %.1f 秒后继续下一首……" % gap)
                ensure_session(page)
                if page.locator("#songs_%d_name_input" % i).count() == 0:
                    add_song_block(page, i, log)
                t0 = time.time()
                try:
                    fill_song(page, i, song, cfg, log)
                    results.append({"title": song["title"], "ok": True, "seconds": round(time.time() - t0, 1)})
                    recorder.update(done=sum(1 for r in results if r["ok"]),
                                    current_title=song["title"], results=list(results))
                except Exception as e:
                    log("✗ 歌曲 %d《%s》失败：%s" % (i + 1, song["title"], e))
                    log(traceback.format_exc())
                    try:
                        shot(page, "%02d_%s_FAILED" % (i + 1, song["title"]))
                    except Exception:
                        pass
                    results.append({"title": song["title"], "ok": False, "error": str(e)})
                    recorder.update(done=sum(1 for r in results if r["ok"]),
                                    current_title=song["title"], results=list(results))
                    failed = (i, song)
                    break

            try:
                page.evaluate(
                    """() => { const els=[...document.querySelectorAll('div')].filter(d=>d.scrollHeight>d.clientHeight+100 && d.clientHeight>250); els.forEach(d=>{ if (d.closest('.upload-form')) d.scrollTop = 0; }); }"""
                )
                page.wait_for_timeout(600)
                shot(page, "final_page")
            except Exception:
                pass

            if failed is None and cfg.get("click_next_step"):
                log("全部填写完成，点击“下一步”（提交到下一步骤）……")
                page.locator("button.next-button").first.click()
                page.wait_for_timeout(5000)
                shot(page, "after_next_step")
                log("当前地址：%s" % page.url)
        except Exception as e:
            fatal = e
            log("运行出错：%s" % e)
            log(traceback.format_exc())
            if page is not None:
                try:
                    shot(page, "fatal_error")
                except Exception:
                    pass

        # 收尾再续期一次：登录后/填写过程中刷新的 Cookie 写回登录态文件
        if login_ok and cookie_source:
            try:
                sync_cookie_source(ctx, cookie_source, log)
            except Exception as e:
                log("提示：登录态续期写回失败（不影响本次上传）：%s" % e)

        ok_n = sum(1 for r in results if r["ok"])
        bad_n = len(results) - ok_n
        log("本次结果：成功 %d 首，失败 %d 首" % (ok_n, bad_n))
        if fatal is not None:
            log("异常中断：未提交任何内容。")
        elif failed is not None:
            log("中途停止在第 %d 首《%s》：请在浏览器窗口里人工处理这一首。" % (failed[0] + 1, failed[1]["title"]))
        elif cfg.get("click_next_step"):
            log("已自动点击“下一步”，请人工核对第 2 步内容后继续。")
        elif args.auto_close:
            log("测试模式（--auto-close）：已结束，未点击“下一步”、未提交。")
        else:
            log("全部填完：请人工核对，确认无误后自己点“下一步”提交。")

        write_results(results, log)
        final_status = "failed" if (fatal is not None or failed is not None) else "done"
        final_msg = (
            "异常中断：%s" % fatal if fatal is not None else
            "第 %d 首《%s》填写失败，浏览器保持打开" % (failed[0] + 1, failed[1]["title"]) if failed is not None else
            "浏览器仍打开，请人工核对后点下一步"
        )
        recorder.update(status=final_status, done=sum(1 for r in results if r["ok"]),
                        current_title="", results=list(results), message=final_msg)
        if fatal is None and failed is None and os.environ.get("UPLOADER_WORKBENCH"):
            # 工作台据此判定「填表已完成」，即使浏览器仍保持打开供人工核对，也能结束任务并弹出窗口
            log("=== 上传填写全部完成 ===")

        if args.auto_close:
            try:
                ctx.close()
            except Exception:
                pass
        elif fatal is not None:
            keep_open(page, log, ">>> 出错，浏览器保持打开供排查；处理完毕后按任意键关闭……")
        elif failed is not None:
            keep_open(page, log, ">>> 中途停止，浏览器保持打开；处理完毕后按任意键关闭……")
        else:
            keep_open(page, log, ">>> 核对完毕后按任意键关闭浏览器（直接关窗口也可以）……")

    sys.exit(1 if (fatal is not None or failed is not None) else 0)


if __name__ == "__main__":
    main()
