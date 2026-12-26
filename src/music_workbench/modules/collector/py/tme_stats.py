#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
腾讯音乐人（y.tencentmusic.com）作品播放数据采集脚本
页面：https://y.tencentmusic.com/#/user/data/works

采集内容（页面实际调用的接口）：
  GET /openapi/musician/data/newestTime             最新数据日期
  GET /openapi/musician/data/song                   作品明细（platform / day / pageNo / pageSize / beginDate / endDate）
  GET /cd-gateway/musician/user/play/total          累计播放量（分平台）
  GET /cd-gateway/musician/user/play/trend          每日播放量趋势（startDay / endDay）
  GET /cd-gateway/musician/song/play/top7           近7日飙升最快歌曲

统计窗口：近 1 天 / 7 天 / 30 天 / 90 天（均以平台最新数据日期为截止日）

用法：
  python tme_stats.py import-browser        从本机 Edge/Chrome 已登录的会话中提取登录态（推荐，无需扫码）
  python tme_stats.py login                 打开 Edge 扫码登录，保存登录态到 .auth/auth.json
  python tme_stats.py collect               按 1/7/30/90 天窗口采集并导出 Excel
  python tme_stats.py run                   登录（如需）+ 采集
  python tme_stats.py status                检查登录态
  python tme_stats.py probe                 导出各接口原始 JSON，便于排查字段变化
  python tme_stats.py set-auth --token XXX --cookie "k=v; k2=v2"

仅依赖：openpyxl（导出 Excel）；login 需要 playwright + 本机 Edge
"""
import argparse
import datetime as dt
import json
import os
import random
import re
import shutil
import string
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

BASE = "https://y.tencentmusic.com"
ENV_HOME = "TME_STATS_HOME"
ENV_ROOT = "MUSIC_WORKBENCH_ROOT"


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
    return default_business_root() / "data" / "collector" / "platforms" / "tencent"


HOME = default_home()
AUTH_FILE = default_business_root() / "data" / "auth" / "tencent" / "auth.json"
PROFILE_DIR = default_business_root() / "data" / "auth" / "tencent" / "profile"
RAW_DIR = HOME / "raw"
OUT_DIR = HOME / "output"


def init_paths(
    home: str | Path | None = None,
    auth_file: str | Path | None = None,
    profile_dir: str | Path | None = None,
    raw_dir: str | Path | None = None,
    out_dir: str | Path | None = None,
) -> None:
    """统一初始化运行路径；运行数据绝不写入源码目录或 _MEIPASS。"""
    global HOME, AUTH_FILE, PROFILE_DIR, RAW_DIR, OUT_DIR
    root = default_business_root()
    HOME = Path(home).expanduser().resolve() if home else default_home()
    AUTH_FILE = Path(auth_file).expanduser().resolve() if auth_file else root / "data" / "auth" / "tencent" / "auth.json"
    PROFILE_DIR = Path(profile_dir).expanduser().resolve() if profile_dir else root / "data" / "auth" / "tencent" / "profile"
    RAW_DIR = Path(raw_dir).expanduser().resolve() if raw_dir else HOME / "raw"
    OUT_DIR = Path(out_dir).expanduser().resolve() if out_dir else HOME / "output"


_HOME_FLAGS = ("--home", "--auth-file", "--profile-dir", "--raw-dir", "--out-dir")


def apply_home_args(argv: list[str] | None) -> list[str]:
    """从任意位置提取路径覆盖参数，兼容子命令前后两种写法。"""
    src = list(sys.argv[1:] if argv is None else argv)
    overrides: dict[str, str] = {}
    rest: list[str] = []
    i = 0
    while i < len(src):
        item = src[i]
        flag = item.split("=", 1)[0]
        if flag in _HOME_FLAGS:
            if "=" in item:
                overrides[flag] = item.split("=", 1)[1]
            elif i + 1 < len(src):
                overrides[flag] = src[i + 1]
                i += 1
            else:
                rest.append(item)
            i += 1
            continue
        rest.append(item)
        i += 1
    init_paths(
        home=overrides.get("--home") or None,
        auth_file=overrides.get("--auth-file") or None,
        profile_dir=overrides.get("--profile-dir") or None,
        raw_dir=overrides.get("--raw-dir") or None,
        out_dir=overrides.get("--out-dir") or None,
    )
    return rest

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0"
)
AUTH_ERROR_CODES = {"090001", "040003", "100007", "040039"}
PLATFORMS = {
    "all": "全部平台",
    "qyin": "QQ音乐",
    "kugou": "酷狗音乐",
    "kuwo": "酷我音乐",
    "kge": "全民K歌",
}
DEFAULT_WINDOWS = [1, 7, 30, 90]
DEFAULT_PLATFORMS = ["all", "qyin", "kugou", "kuwo"]
JWT_RE = re.compile(rb"eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+")
BROWSER_DIRS = {
    "edge": lambda: Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Edge" / "User Data",
    "chrome": lambda: Path(os.environ.get("LOCALAPPDATA", "")) / "Google" / "Chrome" / "User Data",
}


class AuthError(Exception):
    pass


class ApiError(Exception):
    def __init__(self, msg, code="", payload=None):
        super().__init__(msg)
        self.code = code
        self.payload = payload


# --------------------------------------------------------------------------- #
# 基础工具
# --------------------------------------------------------------------------- #
def info(msg):
    print(msg, flush=True)


def pick(d, *keys, default=None):
    for k in keys:
        if isinstance(d, dict) and k in d and d[k] is not None:
            return d[k]
    return default


def to_num(v):
    """尽量转成 int / float，失败返回 None"""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return int(v) if float(v).is_integer() else v
    if isinstance(v, str):
        s = v.strip().replace(",", "")
        if not s or s in ("-", "--"):
            return None
        try:
            f = float(s)
            return int(f) if f.is_integer() else f
        except ValueError:
            return None
    return None


def trace_id():
    alphabet = string.ascii_lowercase + string.digits
    return "".join(random.choice(alphabet) for _ in range(32))


def ms_to_date(ms):
    return dt.datetime.fromtimestamp(float(ms) / 1000).date()


def norm_date(v):
    """把 20261220 / 2026-12-20 / 2026.12.20 / 时间戳 统一成 date；失败返回 None"""
    if v is None:
        return None
    if isinstance(v, (int, float)) and v > 10 ** 11:
        return ms_to_date(v)
    s = str(v).strip()
    if not s:
        return None
    if s.isdigit() and len(s) == 8:
        try:
            return dt.date(int(s[:4]), int(s[4:6]), int(s[6:8]))
        except ValueError:
            return None
    s2 = s.replace("/", "-").replace(".", "-")[:10]
    try:
        return dt.date.fromisoformat(s2)
    except ValueError:
        return None


# --------------------------------------------------------------------------- #
# 登录态
# --------------------------------------------------------------------------- #
def build_cookie_header(cookies):
    parts = []
    for c in cookies or []:
        name, value = c.get("name"), c.get("value")
        if name and value is not None:
            parts.append(f"{name}={value}")
    return "; ".join(parts)


def save_auth(token, cookies, user_agent, extra=None):
    AUTH_FILE.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "token": token,
        "cookies": cookies or [],
        "cookie_header": build_cookie_header(cookies),
        "user_agent": user_agent or DEFAULT_UA,
        "saved_at": dt.datetime.now().isoformat(timespec="seconds"),
    }
    if extra:
        data.update(extra)
    AUTH_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(AUTH_FILE, 0o600)
    except OSError:
        pass
    return data


def load_auth(required=True):
    if not AUTH_FILE.exists():
        if required:
            raise AuthError(f"未找到登录态文件 {AUTH_FILE}，请先在工作台完成腾讯登录")
        return None
    try:
        data = json.loads(AUTH_FILE.read_text(encoding="utf-8"))
    except Exception as e:
        raise AuthError(f"登录态文件损坏：{e}，请重新执行 python tme_stats.py login")
    if not data.get("token"):
        raise AuthError("登录态缺少 token，请重新执行：python tme_stats.py login")
    if not data.get("cookie_header"):
        data["cookie_header"] = build_cookie_header(data.get("cookies"))
    return data


# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #
def http_json(path, params=None, auth=None, timeout=30, retries=2):
    """GET 请求，返回 (http_status, json_or_None, raw_text)"""
    qs = urllib.parse.urlencode(
        {k: v for k, v in (params or {}).items() if v is not None and v != ""}
    )
    url = BASE + path + (("?" + qs) if qs else "")
    headers = {
        "Accept": "application/json, text/plain, */*",
        "Content-Type": "application/json;charset=utf-8",
        "tme-header-herf": "https://y.tencentmusic.com/",
        "tme-header-feferer": "",
        "tme-header-token": (auth or {}).get("token", ""),
        "tme-header-trace": trace_id(),
        "tme-source-platform": "0",
        "Origin": "https://y.tencentmusic.com",
        "Referer": "https://y.tencentmusic.com/",
        "User-Agent": (auth or {}).get("user_agent") or DEFAULT_UA,
    }
    cookie_header = (auth or {}).get("cookie_header") or ""
    if cookie_header:
        headers["Cookie"] = cookie_header

    last_err = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                status = resp.status
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", errors="replace") if e.fp else ""
            status = e.code
        except Exception as e:  # 网络异常，重试
            last_err = e
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise ApiError(f"网络请求失败 {path}: {e}")

        try:
            payload = json.loads(raw)
        except Exception:
            payload = None

        if status in (401, 403):
            raise AuthError(f"登录态已失效（HTTP {status}），请重新执行：python tme_stats.py login")
        if status >= 500 and attempt < retries:
            time.sleep(1.5 * (attempt + 1))
            continue
        if status >= 400 and payload is None:
            raise ApiError(f"HTTP {status} {path}: {raw[:200]}")
        return status, payload, raw

    raise ApiError(f"网络请求失败 {path}: {last_err}")


def api(path, params=None, auth=None, timeout=30):
    """调用接口，校验 code，返回完整 JSON（含 data）"""
    _, payload, raw = http_json(path, params, auth, timeout=timeout)
    if payload is None:
        raise ApiError(f"接口返回非 JSON：{path} -> {raw[:200]}")
    code = str(payload.get("code", "0"))
    if code != "0":
        msg = payload.get("message") or payload.get("msg") or ""
        if code in AUTH_ERROR_CODES:
            raise AuthError(f"登录态无效或已过期（code={code} {msg}），请重新执行：python tme_stats.py login")
        raise ApiError(f"接口报错 {path}: code={code} {msg}", code=code, payload=payload)
    return payload


def with_retry(fn, times=2, wait=1.2):
    """针对非鉴权类偶发错误重试"""
    last = None
    for i in range(times + 1):
        try:
            return fn()
        except AuthError:
            raise
        except ApiError as e:
            last = e
            if i < times:
                time.sleep(wait * (i + 1))
    raise last


# --------------------------------------------------------------------------- #
# 登录（Playwright + 本机 Edge）
# --------------------------------------------------------------------------- #
def extract_tokens_from_leveldb(leveldb_dir):
    """从 Chromium 系浏览器的 Local Storage leveldb 中提取 tmeHeaderToken（复制后扫描，避免文件占用）"""
    tokens = []
    tmp = tempfile.mkdtemp(prefix="tme_ls_")
    try:
        dst = os.path.join(tmp, "leveldb")
        shutil.copytree(leveldb_dir, dst)
        for fn in sorted(os.listdir(dst)):
            p = os.path.join(dst, fn)
            if not os.path.isfile(p):
                continue
            try:
                data = open(p, "rb").read()
            except OSError:
                continue
            for m in JWT_RE.finditer(data):
                # 站点会在 localStorage 里存 tmeHeaderToken / musicBuddyHeaderToken（值为 JWT）
                if b"HeaderToken" in data[max(0, m.start() - 96):m.start()]:
                    tok = m.group(0).decode("ascii", errors="ignore")
                    if tok not in tokens:
                        tokens.append(tok)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return tokens


def verify_token(token):
    """用最小请求验证 token 是否有效，返回 (ok, detail)"""
    auth = {"token": token, "cookie_header": "", "user_agent": DEFAULT_UA}
    try:
        r = with_retry(
            lambda: api("/openapi/musician/data/song", {"platform": "all", "day": 0, "pageNo": 1, "pageSize": 20}, auth),
            times=2,
        )
        content = (r.get("data") or {}).get("content") or []
        return True, f"接口校验通过，作品数（首页）= {len(content)}，作品总数 = {(r.get('data') or {}).get('totalCount')}"
    except (AuthError, ApiError) as e:
        return False, str(e)


def cmd_import_browser(args):
    """从本机常规浏览器（Edge/Chrome）已登录的会话中提取 tmeHeaderToken"""
    browser = (getattr(args, "browser", "") or "").strip().lower()
    names = [browser] if browser in BROWSER_DIRS else list(BROWSER_DIRS)
    candidates = []
    for name in names:
        base = BROWSER_DIRS[name]()
        if not base.is_dir():
            continue
        profiles = ["Default"] + sorted(p.name for p in base.glob("Profile *"))
        for prof in profiles:
            ls = base / prof / "Local Storage" / "leveldb"
            if ls.is_dir():
                for tok in extract_tokens_from_leveldb(ls):
                    candidates.append((name, prof, tok))
    if not candidates:
        info("未在本机 Edge / Chrome 的本地存储中找到腾讯音乐人登录信息。")
        info("请先用你平时的浏览器打开 https://y.tencentmusic.com/#/user/data/works 完成登录，再执行本命令。")
        return 1

    info(f"找到 {len(candidates)} 个候选登录凭证，正在验证...")
    for name, prof, tok in candidates:
        ok, detail = verify_token(tok)
        info(f"  [{name}/{prof}] {'✅ ' + detail if ok else '❌ ' + detail}")
        if ok:
            save_auth(tok, [], DEFAULT_UA, extra={"source": f"{name}/{prof}"})
            info(f"✅ 登录态已保存到 {AUTH_FILE}")
            return 0
    info("❌ 候选凭证均已失效。请在常规浏览器中重新登录 https://y.tencentmusic.com/#/user/data/works 后再执行 import-browser。")
    return 1


def _launch_browser(p, headless=False):
    kwargs = dict(
        user_data_dir=str(PROFILE_DIR),
        headless=headless,
        args=["--no-first-run", "--no-default-browser-check", "--disable-features=msEdgeFirstRunExperience"],
        locale="zh-CN",
    )
    errors = []
    try:
        return p.chromium.launch_persistent_context(channel="msedge", **kwargs)
    except Exception as e:
        errors.append(f"msedge: {e}")
    for exe in (
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    ):
        if Path(exe).exists():
            try:
                return p.chromium.launch_persistent_context(executable_path=exe, **kwargs)
            except Exception as e:
                errors.append(f"{exe}: {e}")
    try:
        return p.chromium.launch_persistent_context(**kwargs)
    except Exception as e:
        errors.append(f"chromium: {e}")
    raise RuntimeError("无法启动浏览器：\n  " + "\n  ".join(errors))


def cmd_login(args):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        info("当前环境缺少 playwright，无法使用扫码登录。")
        info("请改用常规浏览器登录后执行：python tme_stats.py import-browser（或双击「导入登录态.bat」）")
        return 2

    if args.fresh and PROFILE_DIR.exists():
        shutil.rmtree(PROFILE_DIR, ignore_errors=True)
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)

    info("正在打开浏览器窗口（Edge）...")
    with sync_playwright() as p:
        ctx = _launch_browser(p, headless=False)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        try:
            page.goto("https://y.tencentmusic.com/#/user/data/works", wait_until="domcontentloaded", timeout=60000)
        except Exception as e:
            info(f"页面打开较慢（{e}），继续等待...")

        info("=" * 64)
        info("请在弹出的浏览器窗口中完成登录（右上角「登录」→ 微信/QQ 扫码）。")
        info(f"登录成功后脚本会自动保存登录态，最长等待 {args.timeout} 秒...")
        info("提示：若登录时反复触发滑块/「操作过于频繁」验证，请关闭此窗口，改用你平时的浏览器")
        info("      打开 https://y.tencentmusic.com/#/user/data/works 登录后，执行：python tme_stats.py import-browser")
        info("=" * 64)

        token, closed = "", False
        deadline = time.time() + args.timeout
        while time.time() < deadline:
            try:
                if page.is_closed():
                    closed = True
                    break
                token = page.evaluate("() => localStorage.getItem('tmeHeaderToken') || ''") or ""
            except Exception:
                try:
                    closed = page.is_closed()
                except Exception:
                    closed = True
                if closed:
                    break
                token = ""
            if token:
                break
            try:
                page.wait_for_timeout(1500)
            except Exception:
                closed = True
                break

        if not token:
            if closed:
                info("浏览器窗口在登录完成前被关闭了，登录未完成。请重新执行 login，并在登录成功后保持窗口打开直到脚本自动关闭。")
            else:
                info("等待超时：未检测到登录成功（localStorage.tmeHeaderToken 为空）。")
            try:
                ctx.close()
            except Exception:
                pass
            return 1

        info("检测到登录成功，正在校验登录态...")
        # 进入作品数据页，确保页面完成一次业务请求
        try:
            page.goto("https://y.tencentmusic.com/#/user/data/works", wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(4000)
            token = page.evaluate("() => localStorage.getItem('tmeHeaderToken') || ''") or token
        except Exception:
            pass

        state = ctx.storage_state()
        cookies = state.get("cookies", [])
        try:
            ua = page.evaluate("() => navigator.userAgent")
        except Exception:
            ua = DEFAULT_UA
        auth = save_auth(token, cookies, ua)

        # 用纯 HTTP 校验 token + cookie 是否可用（最多重试 3 次）
        verified, detail = False, ""
        for _ in range(3):
            try:
                r = api(
                    "/openapi/musician/data/song",
                    {"platform": "all", "day": 0, "pageNo": 1, "pageSize": 20},
                    auth,
                )
                content = (r.get("data") or {}).get("content") or []
                verified, detail = True, f"接口校验通过，作品数（首页）= {len(content)}"
                break
            except AuthError as e:
                detail = str(e)
                time.sleep(2)
            except ApiError as e:
                detail = str(e)
                time.sleep(2)

        try:
            ctx.close()
        except Exception:
            pass

    if verified:
        info(f"✅ 登录成功，登录态已保存到 {AUTH_FILE}")
        info(f"   {detail}")
        return 0
    info(f"⚠️ 登录态已保存到 {AUTH_FILE}，但接口校验未通过：{detail}")
    info("   请稍后执行 python tme_stats.py status 检查；若仍失败请重新 login。")
    return 1


def cmd_set_auth(args):
    cookies = []
    for part in (args.cookie or "").split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            cookies.append({"name": k.strip(), "value": v.strip()})
    auth = save_auth(args.token.strip(), cookies, args.user_agent or DEFAULT_UA)
    info(f"已保存登录态到 {AUTH_FILE}（cookie 数：{len(auth['cookies'])}）")
    try:
        r = api("/openapi/musician/data/song", {"platform": "all", "day": 0, "pageNo": 1, "pageSize": 20}, auth)
        content = (r.get("data") or {}).get("content") or []
        info(f"✅ 接口校验通过，作品数（首页）= {len(content)}")
        return 0
    except (AuthError, ApiError) as e:
        info(f"❌ 接口校验未通过：{e}")
        return 1


def cmd_status(args):
    as_json = bool(getattr(args, "json", False))
    try:
        auth = load_auth()
    except AuthError as e:
        payload = {"logged_in": False, "name": "", "profile": str(PROFILE_DIR),
                   "auth_file": str(AUTH_FILE), "reason": str(e)}
        info("STATUS_JSON:" + json.dumps(payload, ensure_ascii=False) if as_json else f"❌ {e}")
        return 1
    if not as_json:
        info(f"登录态文件：{AUTH_FILE}（保存于 {auth.get('saved_at')}）")
    try:
        latest = api("/openapi/musician/data/newestTime", None, auth).get("data")
        data_date = ms_to_date(latest).isoformat()
        r = api("/openapi/musician/data/song", {"platform": "all", "day": 0, "pageNo": 1, "pageSize": 20}, auth)
        content = (r.get("data") or {}).get("content") or []
        if as_json:
            # 昵称无法从现有接口可靠获取，保持空字符串，不伪造
            info("STATUS_JSON:" + json.dumps({
                "logged_in": True, "name": "", "profile": str(PROFILE_DIR),
                "auth_file": str(AUTH_FILE), "data_date": data_date,
            }, ensure_ascii=False))
        else:
            info(f"最新数据日期：{data_date}")
            info(f"✅ 登录态有效，作品数（首页）= {len(content)}")
            if content:
                info("字段示例：" + ", ".join(list(content[0].keys())))
        return 0
    except AuthError as e:
        payload = {"logged_in": False, "name": "", "profile": str(PROFILE_DIR),
                   "auth_file": str(AUTH_FILE), "reason": str(e)}
        info("STATUS_JSON:" + json.dumps(payload, ensure_ascii=False) if as_json else f"❌ {e}")
        return 1
    except ApiError as e:
        payload = {"logged_in": False, "name": "", "profile": str(PROFILE_DIR),
                   "auth_file": str(AUTH_FILE), "reason": str(e)}
        info("STATUS_JSON:" + json.dumps(payload, ensure_ascii=False) if as_json else f"❌ 接口异常：{e}")
        return 1


# --------------------------------------------------------------------------- #
# 数据归一化
# --------------------------------------------------------------------------- #
def norm_work(it, platform_key, platform_label):
    """把 /openapi/musician/data/song 的单条作品转成统一结构（playNum 为所选区间播放量，totalPlayNum 为累计）"""
    song_id = pick(it, "songId", "id", "qySongId", default="")
    return {
        "平台": platform_label,
        "platformKey": platform_key,
        "歌曲ID": str(song_id) if song_id is not None else "",
        "歌曲名": pick(it, "songName", "name", default=""),
        "专辑": pick(it, "album", "albumName", default=""),
        "播放量": to_num(pick(it, "playNum", "playCnt")),
        "累计播放量": to_num(pick(it, "totalPlayNum")),
        "付费驱动指数": to_num(pick(it, "payDriveIndex")),
        "付费播放指数": to_num(pick(it, "vipPlayIndex")),
        "收藏量": to_num(pick(it, "collectNum", "collectCnt")),
        "分享量": to_num(pick(it, "shareNum", "shareCnt")),
        "下载量": to_num(pick(it, "downloadNum", "downloadCnt")),
        "评论数": to_num(pick(it, "commentNum", "commentCnt")),
        "Q音弹幕数": to_num(pick(it, "qmbarrageNum", "barrageNum")),
    }


def norm_trend(items):
    """每日播放趋势：兼容多种返回结构，输出 [{date, qyin, kugou, kuwo, total}]"""
    rows = {}
    for it in items or []:
        if not isinstance(it, dict):
            continue
        day = norm_date(pick(it, "statisDayStr", "statisDay", "day", "date", "statisDate", "dayformat"))
        if not day:
            continue
        row = rows.setdefault(day, {})
        for k in ("qyin", "kugou", "kuwo", "total", "kge", "moo", "yyt"):
            v = to_num(it.get(k))
            if v is not None:
                row[k] = v
        for nk in ("playCnt", "playNum", "play", "cnt", "num"):
            v = it.get(nk)
            if isinstance(v, dict):
                for k, val in v.items():
                    n = to_num(val)
                    if n is not None and k in ("qyin", "kugou", "kuwo", "total", "kge", "moo", "yyt"):
                        row[k] = n
            else:
                n = to_num(v)
                if n is not None:
                    row["total"] = n
        if "total" not in row:
            parts = [row.get(k) for k in ("qyin", "kugou", "kuwo") if row.get(k) is not None]
            if parts:
                row["total"] = sum(parts)
    return [dict(date=d.isoformat(), **rows[d]) for d in sorted(rows)]


def trend_agg(rows, end, days, key="total"):
    """返回 (区间合计, 实际有数据的天数)"""
    begin = end - dt.timedelta(days=days - 1)
    vals = [
        r[key]
        for r in rows
        if key in r and r[key] is not None and begin <= dt.date.fromisoformat(r["date"]) <= end
    ]
    return (sum(vals) if vals else None, len(vals))


def trend_sum(rows, end, days, key="total"):
    return trend_agg(rows, end, days, key)[0]


# --------------------------------------------------------------------------- #
# 采集
# --------------------------------------------------------------------------- #
def fetch_window(auth, platform, begin, end, page_size=100, max_pages=300):
    items, page = [], 1
    while page <= max_pages:
        params = {
            "platform": platform,
            "day": 0,
            "pageNo": page,
            "pageSize": page_size,
            "beginDate": begin.strftime("%Y%m%d"),
            "endDate": end.strftime("%Y%m%d"),
        }
        resp = with_retry(lambda: api("/openapi/musician/data/song", params, auth), times=4, wait=1.5)
        content = (resp.get("data") or {}).get("content") or []
        if not isinstance(content, list) or not content:
            break
        items.extend(content)
        if len(content) < page_size:
            break
        page += 1
        time.sleep(0.35 + random.random() * 0.25)
    return items


def cmd_collect(args):
    auth = load_auth()
    windows = [int(x) for x in str(args.windows).split(",") if str(x).strip()]
    platforms = [x.strip() for x in str(args.platforms).split(",") if x.strip() in PLATFORMS]
    if not windows:
        info("窗口参数为空")
        return 2
    if not platforms:
        platforms = list(DEFAULT_PLATFORMS)

    info(f"[1/5] 读取最新数据日期 ...")
    newest_ms = api("/openapi/musician/data/newestTime", None, auth).get("data")
    latest = ms_to_date(newest_ms)
    info(f"      最新数据日期：{latest}（数据每日 12:00 更新）")

    info("[2/5] 获取累计播放量 / 每日趋势 / 近7日飙升榜 ...")
    overview, trend_raw, top7 = {}, [], []
    try:
        overview = with_retry(lambda: api("/cd-gateway/musician/user/play/total", None, auth), times=3).get("data") or {}
    except AuthError:
        raise
    except ApiError as e:
        info(f"      ⚠️ 累计播放量获取失败：{e}")
    try:
        start = latest - dt.timedelta(days=89)
        resp = with_retry(
            lambda: api(
                "/cd-gateway/musician/user/play/trend",
                {"startDay": start.isoformat(), "endDay": latest.isoformat()},
                auth,
            ),
            times=3,
        )
        trend_raw = resp.get("data") or []
    except AuthError:
        raise
    except ApiError as e:
        info(f"      ⚠️ 每日趋势获取失败：{e}")
    try:
        top7 = with_retry(lambda: api("/cd-gateway/musician/song/play/top7", None, auth), times=3).get("data") or []
    except AuthError:
        raise
    except ApiError as e:
        info(f"      ⚠️ 近7日飙升榜获取失败：{e}")

    trend = norm_trend(trend_raw)
    info(f"      累计播放量：{json.dumps((overview.get('cumulativePlayCnt') or {}), ensure_ascii=False)[:160]}")
    if trend:
        info(f"      每日趋势：{len(trend)} 条（{trend[0]['date']} ~ {trend[-1]['date']}）")
    else:
        info("      每日趋势：0 条")

    info("[3/5] 按窗口拉取作品明细 ...")
    win_data = {}
    for days in windows:
        end = latest
        begin = latest - dt.timedelta(days=days - 1)
        win_data[str(days)] = {
            "days": days,
            "begin": begin.isoformat(),
            "end": end.isoformat(),
            "platforms": {},
        }
        for pf in platforms:
            try:
                raw_items = fetch_window(auth, pf, begin, end, page_size=args.page_size)
            except AuthError:
                raise
            except ApiError as e:
                info(f"      ⚠️ 近{days}天 / {PLATFORMS[pf]} 拉取失败：{e}")
                raw_items = []
            win_data[str(days)]["platforms"][pf] = [
                norm_work(it, pf, PLATFORMS[pf]) for it in raw_items if isinstance(it, dict)
            ]
            time.sleep(0.35 + random.random() * 0.25)
        counts = ", ".join(f"{PLATFORMS[p]}={len(win_data[str(days)]['platforms'][p])}" for p in platforms)
        info(f"      近{days}天（{begin} ~ {end}）：{counts}")

    # all 为空时用三平台合并兜底
    for days in windows:
        pdict = win_data[str(days)]["platforms"]
        if not pdict.get("all") and all(p in pdict for p in ("qyin", "kugou", "kuwo")):
            merged = {}
            for p in ("qyin", "kugou", "kuwo"):
                for row in pdict[p]:
                    key = row["歌曲ID"] or row["歌曲名"]
                    if key not in merged:
                        merged[key] = dict(row, 平台=PLATFORMS["all"], platformKey="all")
                    else:
                        for col in ("播放量", "收藏量", "分享量", "下载量", "评论数"):
                            if row.get(col) is not None:
                                merged[key][col] = (merged[key].get(col) or 0) + row[col]
            pdict["all"] = list(merged.values())
            info(f"      近{days}天 全部平台为空，已用 QQ/酷狗/酷我 合并计算（{len(pdict['all'])} 首）")

    run = {
        "collected_at": dt.datetime.now().isoformat(timespec="seconds"),
        "data_date": latest.isoformat(),
        "newest_time_ms": newest_ms,
        "windows": windows,
        "platforms": platforms,
        "overview": overview,
        "trend": trend,
        "trend_sums": {
            str(d): {
                "begin": (latest - dt.timedelta(days=d - 1)).isoformat(),
                "end": latest.isoformat(),
                "total": trend_sum(trend, latest, d, "total"),
                "qyin": trend_sum(trend, latest, d, "qyin"),
                "kugou": trend_sum(trend, latest, d, "kugou"),
                "kuwo": trend_sum(trend, latest, d, "kuwo"),
                "days_covered": trend_agg(trend, latest, d, "total")[1],
            }
            for d in windows
        },
        "trend_first": trend[0]["date"] if trend else None,
        "trend_last": trend[-1]["date"] if trend else None,
        "top7": top7,
        "data": win_data,
    }

    info("[4/5] 保存原始数据 ...")
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    raw_path = RAW_DIR / f"run_{stamp}.json"
    raw_path.write_text(json.dumps(run, ensure_ascii=False, indent=1), encoding="utf-8")
    info(f"      {raw_path}")

    info("[5/5] 导出 Excel ...")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = Path(args.out) if args.out else OUT_DIR / f"腾讯音乐人作品数据_{latest.strftime('%Y%m%d')}_{stamp}.xlsx"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    export_excel(run, out_path)
    info(f"      {out_path}")

    print_summary(run)
    return 0


# --------------------------------------------------------------------------- #
# Excel 导出
# --------------------------------------------------------------------------- #
def export_excel(run, out_path):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    thin = Side(style="thin", color="D9D9D9")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    hdr_fill = PatternFill("solid", fgColor="1F4E79")
    hdr_font = Font(bold=True, color="FFFFFF", size=10)
    title_font = Font(bold=True, size=14, color="1F1F1F")
    sec_font = Font(bold=True, size=11, color="1F4E79")
    bold = Font(bold=True)
    center = Alignment(horizontal="center", vertical="center")
    NUM_FMT = "#,##0"
    IDX_FMT = "0.00"

    def block(ws, top, headers, rows, num_cols=(), widths=None, idx_cols=(), center_cols=()):
        """写一个表块，返回下一个可用行号"""
        for i, h in enumerate(headers):
            c = ws.cell(row=top, column=1 + i, value=h)
            c.fill, c.font, c.alignment, c.border = hdr_fill, hdr_font, center, border
        ws.row_dimensions[top].height = 22
        for r, vals in enumerate(rows):
            for i, v in enumerate(vals):
                c = ws.cell(row=top + 1 + r, column=1 + i, value=v)
                c.border = border
                if i in num_cols and isinstance(v, (int, float)):
                    c.number_format = IDX_FMT if i in idx_cols else NUM_FMT
                elif i in center_cols:
                    c.alignment = center
        if widths:
            for i, w in enumerate(widths):
                cur = ws.column_dimensions[get_column_letter(1 + i)].width or 0
                ws.column_dimensions[get_column_letter(1 + i)].width = max(cur, w)
        return top + len(rows) + 3

    windows = run["windows"]
    data_date = run["data_date"]
    collected = run["collected_at"].replace("T", " ")
    win_rows = run["data"]
    platforms = run["platforms"]

    def wlabel(d):
        return f"近{d}天"

    def wrange(d):
        w = win_rows[str(d)]
        return f"{w['begin']} ~ {w['end']}"

    # ---------------- 汇总 ----------------
    wb = Workbook()
    ws = wb.active
    ws.title = "汇总"
    ws["A1"] = "腾讯音乐人 · 作品播放数据统计（1天 / 7天 / 30天 / 90天）"
    ws["A1"].font = title_font
    ws["A2"] = f"数据日期：{data_date}（平台最新数据日）    采集时间：{collected}"
    ws["A2"].font = Font(size=10, color="595959")

    row = 4
    ws.cell(row=row, column=1, value="一、累计播放量（截至数据日期）").font = sec_font
    row += 1
    cum = (run.get("overview") or {}).get("cumulativePlayCnt") or {}
    cum_rows = []
    if isinstance(cum, dict):
        for k, label in (("total", "合计"), ("qyin", "QQ音乐"), ("kugou", "酷狗音乐"), ("kuwo", "酷我音乐"), ("kge", "全民K歌")):
            if k in cum:
                cum_rows.append((label, to_num(cum[k])))
    row = block(ws, row, ["平台", "累计播放量"], cum_rows or [("暂无数据", None)], num_cols=(1,), widths=(16, 18))

    yday = (run.get("overview") or {}).get("yesterdayPlayCnt") or {}
    if isinstance(yday, dict) and yday:
        ws.cell(row=row, column=1, value=f"补充：最新数据日（{data_date}）单日新增播放量").font = sec_font
        row += 1
        y_rows = []
        for k, label in (("total", "合计"), ("qyin", "QQ音乐"), ("kugou", "酷狗音乐"), ("kuwo", "酷我音乐")):
            if k in yday:
                y_rows.append((label, to_num(yday[k])))
        row = block(ws, row, ["平台", "单日新增播放量"], y_rows, num_cols=(1,), widths=(16, 18))

    ws.cell(row=row, column=1, value="二、近N日新增播放量（按每日播放趋势汇总，含全部平台）").font = sec_font
    row += 1
    ts = run.get("trend_sums") or {}
    trend_rows = []
    for d in windows:
        item = ts.get(str(d)) or {}
        trend_rows.append((wlabel(d), wrange(d), item.get("total"), item.get("days_covered")))
    row = block(
        ws, row, ["统计窗口", "统计区间", "新增播放量", "趋势实际覆盖天数"], trend_rows,
        num_cols=(2, 3), widths=(16, 26, 18, 16),
    )
    if not run.get("trend"):
        ws.cell(row=row - 2, column=5, value="（未取到每日趋势数据）").font = Font(size=9, color="C00000")

    ws.cell(row=row, column=1, value="三、作品播放量合计（按作品明细汇总，全部平台）").font = sec_font
    row += 1
    detail_rows = []
    for d in windows:
        rows_all = win_rows[str(d)]["platforms"].get("all", [])
        detail_rows.append((
            wlabel(d),
            wrange(d),
            len(rows_all),
            sum(r.get("播放量") or 0 for r in rows_all) if rows_all else None,
            sum(r.get("收藏量") or 0 for r in rows_all) if rows_all else None,
            sum(r.get("分享量") or 0 for r in rows_all) if rows_all else None,
            sum(r.get("下载量") or 0 for r in rows_all) if rows_all else None,
        ))
    row = block(
        ws, row,
        ["统计窗口", "统计区间", "歌曲数", "播放量合计", "收藏量合计", "分享量合计", "下载量合计"],
        detail_rows, num_cols=(2, 3, 4, 5, 6), widths=(16, 26, 10, 16, 16, 16, 16),
    )
    tf, tl = run.get("trend_first"), run.get("trend_last")
    notes = [
        "1）数据来自腾讯音乐人「作品数据」页面接口，仅统计本人登录账号；数据每日 12:00 更新，最新数据日以平台返回为准。",
        "2）统计窗口均为「含截止日」的自然日区间：近1天=截止日当天，近7天=截止日前6天至截止日，近30天/90天以此类推。",
        "3）播放量、收藏量、分享量、下载量等来自 /openapi/musician/data/song，按所选日期区间统计；「累计播放量」为该作品历史累计值（totalPlayNum）。",
        "4）付费驱动指数 / 付费播放指数为平台指数值（0~1 区间），非整数计数。",
        f"5）每日播放趋势接口当前仅返回 {tf} ~ {tl}（共 {len(run.get('trend') or [])} 天）的数据，因此「二、新增播放量」在 30 天/90 天窗口的实际覆盖天数不足，请以「实际覆盖天数」为准；作品明细的区间播放量不受此限制。",
    ]
    ws.cell(row=row, column=1, value="说明：").font = bold
    for i, text in enumerate(notes, 1):
        ws.cell(row=row + i, column=1, value=text).font = Font(size=9, color="595959")

    # ---------------- 对比-播放量 ----------------
    ws2 = wb.create_sheet("对比-播放量")
    ws2["A1"] = f"各作品分窗口播放量对比（全部平台，数据日期 {data_date}）"
    ws2["A1"].font = title_font
    maps = {}
    meta = {}
    for d in windows:
        for r in win_rows[str(d)]["platforms"].get("all", []):
            key = r["歌曲ID"] or r["歌曲名"]
            maps.setdefault(key, {})[d] = r.get("播放量")
            if key not in meta:
                meta[key] = (r["歌曲名"], r["专辑"], r.get("累计播放量"))
            elif meta[key][2] is None and r.get("累计播放量") is not None:
                meta[key] = (meta[key][0], meta[key][1], r.get("累计播放量"))
    cmp_rows = []
    for key, vals in maps.items():
        name, album, total_cum = meta[key]
        rowvals = [key, name, album, total_cum]
        for d in windows:
            rowvals.append(vals.get(d))
        for d in (7, 30, 90):
            if d in windows:
                v = vals.get(d)
                rowvals.append(round(v / d, 1) if isinstance(v, (int, float)) else None)
        cmp_rows.append(rowvals)
    # 按最大窗口播放量降序
    big = max(windows)
    big_idx = 4 + windows.index(big)
    cmp_rows.sort(key=lambda x: (x[big_idx] is None, -(x[big_idx] or 0)))
    headers2 = ["歌曲ID", "歌曲名", "专辑", "累计播放量"] + [f"{wlabel(d)}播放量" for d in windows]
    for d in (7, 30, 90):
        if d in windows:
            headers2.append(f"{wlabel(d)}日均")
    ncols = len(headers2)
    row = 3
    row = block(
        ws2, row, headers2, cmp_rows,
        num_cols=tuple(range(3, ncols)),
        widths=[14, 26, 22, 13] + [13] * (ncols - 4),
        idx_cols=tuple(range(4 + len(windows), ncols)),
    )
    ws2.freeze_panes = "E4"

    # ---------------- 明细-N天 ----------------
    detail_headers = ["平台", "歌曲ID", "歌曲名", "专辑", "区间播放量", "累计播放量", "付费驱动指数", "付费播放指数", "收藏量", "分享量", "下载量", "评论数", "Q音弹幕数"]
    detail_keys = detail_headers
    for d in windows:
        wd = win_rows[str(d)]
        ws3 = wb.create_sheet(f"明细-{d}天")
        ws3["A1"] = f"{wlabel(d)}作品明细（{wd['begin']} ~ {wd['end']}）"
        ws3["A1"].font = title_font
        rows3 = []
        for pf in platforms:
            for r in wd["platforms"].get(pf, []):
                rows3.append([r.get(k) for k in detail_keys])
        ncols3 = len(detail_headers)
        block(
            ws3, 3, detail_headers, rows3,
            num_cols=tuple(range(4, ncols3)),
            idx_cols=(6, 7),
            widths=[12, 14, 26, 22, 13, 13, 12, 12, 11, 11, 11, 10, 11],
        )
        ws3.freeze_panes = "D4"
        ws3.auto_filter.ref = f"A3:{get_column_letter(ncols3)}{3 + max(len(rows3), 1)}"

    # ---------------- 每日趋势 ----------------
    ws4 = wb.create_sheet("每日趋势")
    ws4["A1"] = f"每日播放量趋势（{data_date} 往前 90 天）"
    ws4["A1"].font = title_font
    t_has = {k for r in run["trend"] for k in ("qyin", "kugou", "kuwo", "total") if r.get(k) is not None}
    th = ["日期"] + [lab for k, lab in (("total", "合计"), ("qyin", "QQ音乐"), ("kugou", "酷狗音乐"), ("kuwo", "酷我音乐")) if k in t_has]
    tk = ["date"] + [k for k in ("total", "qyin", "kugou", "kuwo") if k in t_has]
    trows = [[r.get(k) for k in tk] for r in run["trend"]]
    block(ws4, 3, th, trows, num_cols=tuple(range(1, len(th))), widths=[14] + [14] * (len(th) - 1))
    ws4.freeze_panes = "A4"

    # ---------------- 近7日飙升榜 ----------------
    if run.get("top7"):
        ws5 = wb.create_sheet("近7日飙升榜")
        ws5["A1"] = f"近7日飙升最快歌曲（数据日期 {data_date}）"
        ws5["A1"].font = title_font
        t7 = []
        for i, it in enumerate(run["top7"], 1):
            t7.append([
                i,
                pick(it, "songName", "name", default=""),
                pick(it, "album", "albumName", default=""),
                to_num(pick(it, "playNum", "playCnt")),
                to_num(pick(it, "riseRatio", "riseRate", "ratio")),
            ])
        block(ws5, 3, ["排名", "歌曲名", "专辑", "近7日播放量", "飙升比例"], t7,
              num_cols=(0, 3, 4), idx_cols=(4,), center_cols=(0,), widths=[8, 28, 24, 16, 14])
        ws5.freeze_panes = "A4"

    wb.save(out_path)


# --------------------------------------------------------------------------- #
# 控制台摘要
# --------------------------------------------------------------------------- #
def fmt_num(v):
    if v is None:
        return "-"
    if isinstance(v, float):
        return f"{v:,.2f}"
    return f"{v:,}"


def print_summary(run):
    info("")
    info("=" * 60)
    info(f"数据日期：{run['data_date']}    采集时间：{run['collected_at']}")
    cum = (run.get("overview") or {}).get("cumulativePlayCnt") or {}
    if isinstance(cum, dict) and cum:
        parts = []
        for k, lab in (("total", "合计"), ("qyin", "QQ音乐"), ("kugou", "酷狗音乐"), ("kuwo", "酷我音乐")):
            if k in cum:
                parts.append(f"{lab} {fmt_num(to_num(cum[k]))}")
        info("累计播放量：" + " | ".join(parts))
    for d in run["windows"]:
        ts = (run.get("trend_sums") or {}).get(str(d)) or {}
        rows_all = run["data"][str(d)]["platforms"].get("all", [])
        total_play = sum(r.get("播放量") or 0 for r in rows_all) if rows_all else None
        info(
            f"近{d}天（{run['data'][str(d)]['begin']} ~ {run['data'][str(d)]['end']}）："
            f"作品 {len(rows_all)} 首 | 播放量合计 {fmt_num(total_play)} | "
            f"每日趋势新增 {fmt_num(ts.get('total'))}（趋势覆盖 {ts.get('days_covered', 0)} 天）"
        )
    info("=" * 60)


# --------------------------------------------------------------------------- #
# probe：导出原始 JSON，便于字段排查
# --------------------------------------------------------------------------- #
def cmd_probe(args):
    auth = load_auth()
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    newest_ms = api("/openapi/musician/data/newestTime", None, auth).get("data")
    latest = ms_to_date(newest_ms)
    info(f"newestTime -> {latest} ({newest_ms})")
    calls = {
        "newestTime": ("/openapi/musician/data/newestTime", None),
        "song_all": ("/openapi/musician/data/song", {
            "platform": "all", "day": 0, "pageNo": 1, "pageSize": 20,
            "beginDate": (latest - dt.timedelta(days=6)).strftime("%Y%m%d"),
            "endDate": latest.strftime("%Y%m%d"),
        }),
        "play_total": ("/cd-gateway/musician/user/play/total", None),
        "play_trend": ("/cd-gateway/musician/user/play/trend", {
            "startDay": (latest - dt.timedelta(days=89)).isoformat(),
            "endDay": latest.isoformat(),
        }),
        "play_top7": ("/cd-gateway/musician/song/play/top7", None),
    }
    for name, (path, params) in calls.items():
        try:
            resp = api(path, params, auth)
            (RAW_DIR / f"probe_{name}.json").write_text(json.dumps(resp, ensure_ascii=False, indent=1), encoding="utf-8")
            data = resp.get("data")
            shape = type(data).__name__
            if isinstance(data, list):
                shape += f"[{len(data)}]"
                if data and isinstance(data[0], dict):
                    shape += " keys=" + ",".join(list(data[0].keys())[:20])
            elif isinstance(data, dict):
                shape += " keys=" + ",".join(list(data.keys())[:20])
            info(f"✅ {name}: {shape}")
        except AuthError as e:
            info(f"❌ {name}: {e}")
            return 1
        except ApiError as e:
            info(f"❌ {name}: {e}")
    return 0


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def build_parser():
    p = argparse.ArgumentParser(
        prog="tme_stats.py",
        description="腾讯音乐人作品播放数据采集（1天/7天/30天/90天）",
    )
    sub = p.add_subparsers(dest="cmd")

    sp = sub.add_parser("import-browser", help="从本机 Edge/Chrome 已登录会话提取登录态（推荐）")
    sp.add_argument("--browser", default="", help="edge / chrome，默认两者都扫描")
    sp.set_defaults(func=cmd_import_browser)

    sp = sub.add_parser("login", help="打开 Edge 扫码登录并保存登录态")
    sp.add_argument("--timeout", type=int, default=300, help="等待扫码登录的秒数（默认 300）")
    sp.add_argument("--fresh", action="store_true", help="清空本地浏览器配置目录后重新登录")
    sp.set_defaults(func=cmd_login)

    sp = sub.add_parser("set-auth", help="手动写入 token 与 Cookie")
    sp.add_argument("--token", required=True, help="localStorage.tmeHeaderToken")
    sp.add_argument("--cookie", default="", help="浏览器请求头里的 Cookie 整串")
    sp.add_argument("--user-agent", default="", help="可选，浏览器 UA")
    sp.set_defaults(func=cmd_set_auth)

    sp = sub.add_parser("status", help="检查登录态是否有效")
    sp.add_argument("--json", action="store_true", help="输出单行 STATUS_JSON（不含凭证）")
    sp.set_defaults(func=cmd_status)

    sp = sub.add_parser("probe", help="导出各接口原始 JSON")
    sp.set_defaults(func=cmd_probe)

    sp = sub.add_parser("collect", help="采集并导出 Excel")
    sp.add_argument("--windows", default="1,7,30,90", help="统计窗口（天），逗号分隔，默认 1,7,30,90")
    sp.add_argument("--platforms", default="all,qyin,kugou,kuwo", help="平台：all,qyin,kugou,kuwo，逗号分隔")
    sp.add_argument("--page-size", type=int, default=100, help="作品列表每页条数（默认 100，接口上限 100）")
    sp.add_argument("--out", default="", help="输出 Excel 路径（默认 output/ 下自动命名）")
    sp.set_defaults(func=cmd_collect)

    sp = sub.add_parser("run", help="登录（如需要）+ 采集")
    sp.add_argument("--windows", default="1,7,30,90")
    sp.add_argument("--platforms", default="all,qyin,kugou,kuwo")
    sp.add_argument("--page-size", type=int, default=100)
    sp.add_argument("--out", default="")
    sp.add_argument("--timeout", type=int, default=300)
    sp.set_defaults(func=cmd_run)

    return p


def cmd_run(args):
    """登录态校验失败即快速失败，不自动扫描系统浏览器、不自动进入扫码等待。"""
    ok = False
    try:
        auth = load_auth(required=False)
        if auth:
            try:
                api("/openapi/musician/data/newestTime", None, auth)
                api("/openapi/musician/data/song", {"platform": "all", "day": 0, "pageNo": 1, "pageSize": 20}, auth)
                ok = True
            except (AuthError, ApiError):
                ok = False
    except AuthError:
        ok = False
    if not ok:
        info("❌ 登录态不存在或已失效，请在工作台点击「登录」重新获取，或显式执行 import-browser。")
        return 1
    return cmd_collect(args)


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(apply_home_args(argv))
    if not getattr(args, "cmd", None):
        parser.print_help()
        return 0
    try:
        return args.func(args) or 0
    except AuthError as e:
        info(f"❌ {e}")
        return 1
    except ApiError as e:
        info(f"❌ {e}")
        return 1
    except KeyboardInterrupt:
        info("已取消")
        return 130


if __name__ == "__main__":
    sys.exit(main())
