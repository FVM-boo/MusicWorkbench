# -*- coding: utf-8 -*-
"""
咪咕音乐创作者平台 - 我发布的歌曲数据抓取
==========================================
自动扫描「创作中心 -> 我发布的(音频)」列表，整理每首歌曲的
播放量 / 点赞量 / 收藏量 / 评论量 / 分享量，导出 CSV + Excel，
并保留每日快照用于对比"较上次的变化"。

用法：
    python migu_stats.py                 # 常规运行（会弹出浏览器窗口）
    python migu_stats.py --include-video # 同时抓取"视频"作品
    python migu_stats.py --headless      # 无窗口运行（首次登录不建议）

说明：
  * 脚本使用独立浏览器资料目录，默认位于 <业务根>/data/auth/migu/profile。
    第一次运行需要在弹出的窗口里扫码/手机号登录一次，
    之后每天运行会自动复用登录状态，无需重复登录。
  * 所有运行数据默认保存在 <业务根>/data/collector/platforms/migu/data/，
    绝不写入源码目录或打包解包目录（_MEIPASS）。
  * 可通过 --home / MIGU_HOME 指定运行数据根，并用 --profile-dir / --out-dir /
    --raw-dir 分别覆盖子目录。
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

ENV_HOME = "MIGU_HOME"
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
    return default_business_root() / "data" / "collector" / "platforms" / "migu"


HOME = default_home()
DEFAULT_OUT = HOME / "data"
PROFILE_DIR = default_business_root() / "data" / "auth" / "migu" / "profile"
RAW_DIR = DEFAULT_OUT / "raw"
AUTH_FILE = HOME / "auth.json"


def init_paths(
    home: str | Path | None = None,
    profile_dir: str | Path | None = None,
    out_dir: str | Path | None = None,
    raw_dir: str | Path | None = None,
    auth_file: str | Path | None = None,
) -> None:
    """统一初始化运行路径；任何运行数据都不落源码目录。"""
    global HOME, DEFAULT_OUT, PROFILE_DIR, RAW_DIR, AUTH_FILE
    HOME = Path(home).expanduser().resolve() if home else default_home()
    DEFAULT_OUT = Path(out_dir).expanduser().resolve() if out_dir else HOME / "data"
    PROFILE_DIR = (
        Path(profile_dir).expanduser().resolve()
        if profile_dir
        else default_business_root() / "data" / "auth" / "migu" / "profile"
    )
    RAW_DIR = Path(raw_dir).expanduser().resolve() if raw_dir else DEFAULT_OUT / "raw"
    AUTH_FILE = Path(auth_file).expanduser().resolve() if auth_file else HOME / "auth.json"


_SENSITIVE_RE = re.compile(
    r"(?i)(playurl|signedurl|signature|sign=|[?&](?:token|cookie|auth)=)[^\s\"'}]*"
)


def redact(text: object) -> str:
    """日志脱敏：移除签名播放链接与凭证片段。"""
    return _SENSITIVE_RE.sub("[REDACTED]", str(text or ""))

TARGET_URL = "https://poke.migu.cn/#/home/videoTalent/publish"
API_AUDIO = "https://poke.migu.cn/poke/vrbt/u/audio/works/listPage"
API_VIDEO = "https://poke.migu.cn/poke/vrbt/u/video/query-video-tone"

# 常见浏览器安装位置（优先 Chrome，其次 Edge）
CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
]
EDGE_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]

# 状态码 -> 中文（取值来自平台前端源码）
AUDIO_STATUS = {"0": "发布中", "1": "发布成功", "2": "发布失败", "4": "隐藏作品"}
VIDEO_STATUS = {"1": "发布成功", "2": "发布中", "3": "发布失败", "5": "隐藏作品"}

# 报表固定列
BASE_COLS = [
    "序号", "类型", "歌曲名称", "状态", "播放量", "点赞量", "收藏量", "评论量", "分享量",
    "热度值", "提交发布时间", "有效版本成功时间", "作者", "所属专辑", "作品ID", "备注",
]

FETCH_JS = """
async ({url, body, headers}) => {
  const h = Object.assign({"Content-Type": "application/json"}, headers || {});
  try {
    const resp = await fetch(url, {
      method: "POST",
      credentials: "include",
      headers: h,
      body: JSON.stringify(body),
    });
    const text = await resp.text();
    let json = null;
    try { json = JSON.parse(text); } catch (e) {}
    return {status: resp.status, json, text: json ? "" : text.slice(0, 300)};
  } catch (e) {
    return {status: -1, json: null, text: String(e)};
  }
}
"""


# --------------------------------------------------------------------------- #
# 浏览器启动
# --------------------------------------------------------------------------- #
def _real_browser(exe: str | None) -> bool:
    """排除仅 3MB 的启动器/更新器桩程序（真实浏览器主程序 >5MB）。"""
    if not exe or not os.path.exists(exe):
        return False
    try:
        return os.path.getsize(exe) > 5_000_000
    except Exception:
        return False


def find_browser_channel() -> str | None:
    for path in CHROME_CANDIDATES:
        if _real_browser(path):
            return "chrome"
    for path in EDGE_CANDIDATES:
        if _real_browser(path):
            return "msedge"
    return None


def launch_browser(p, headless: bool):
    channel = find_browser_channel()
    kwargs = dict(
        user_data_dir=str(PROFILE_DIR),
        headless=headless,
        viewport={"width": 1440, "height": 900},
        args=[
            "--disable-blink-features=AutomationControlled",
            "--no-first-run",
            "--no-default-browser-check",
            "--start-maximized",
        ],
        ignore_default_args=["--enable-automation"],
    )
    if channel:
        kwargs["channel"] = channel
    try:
        return p.chromium.launch_persistent_context(**kwargs)
    except Exception as exc:
        msg = str(exc)
        if "Executable doesn't exist" in msg or "distribution 'chrome'" in msg or "distribution 'msedge'" in msg:
            kwargs.pop("channel", None)
            try:
                return p.chromium.launch_persistent_context(**kwargs)
            except Exception as exc2:
                msg = str(exc2)
        raise SystemExit(
            "[错误] 无法启动浏览器：\n  " + msg.replace("\n", "\n  ") +
            "\n\n可能原因：\n  1) 上一次运行留下的抓取浏览器窗口还开着 —— 请先关闭它再运行；\n"
            "  2) 系统没有安装 Chrome / Edge —— 安装其一即可。"
        )


def pick_page(ctx):
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    return page


# --------------------------------------------------------------------------- #
# 接口调用
# --------------------------------------------------------------------------- #
def extract_page(json_obj):
    """从响应中取出 (content列表, totalCount)；不是列表响应则返回 None"""
    if not isinstance(json_obj, dict):
        return None
    data = json_obj.get("data", json_obj)
    if isinstance(data, dict) and isinstance(data.get("content"), list):
        return data.get("content"), data.get("totalCount")
    return None


def call_list_api(page, url, body, headers):
    try:
        res = page.evaluate(FETCH_JS, {"url": url, "body": body, "headers": headers})
    except Exception as exc:  # 页面被关闭 / 正在跳转
        return {"error": str(exc)}
    return res


def robust_list_call(page, url, body, headers, retries=6, gentle=True):
    """调用列表接口：遇到"系统繁忙"(code 199999)、限流或网络抖动时自动退避重试。
    接口对连续请求较敏感，因此每次调用前后都留出间隔。"""
    last = None
    for i in range(retries):
        if i:
            time.sleep(2.5 * i + 1)  # 3.5s, 6s, 8.5s, 11s, 13.5s 逐次加长
        elif gentle:
            time.sleep(1.2)
        res = call_list_api(page, url, body, headers)
        last = res
        if res and not res.get("error"):
            j = res.get("json")
            if isinstance(j, dict):
                ext = extract_page(j)
                code = str(j.get("code", ""))
                if ext is not None and code in ("", "000000", "0", "200"):
                    return res
                if ext is None and code != "199999":
                    if os.environ.get("MIGU_DEBUG_CALL"):
                        print(redact(f"  [debug] 第{i+1}次 返回 code={code} info={j.get('info')} keys={list(j.keys())}"))
                    return res  # 明确的业务返回（如未登录/无权限），不必重试
                if os.environ.get("MIGU_DEBUG_CALL"):
                    print(redact(f"  [debug] 第{i+1}次 返回 code={code} info={j.get('info')} ext={'ok' if ext else None} body={json.dumps(body, ensure_ascii=False)[:90]}"))
            elif os.environ.get("MIGU_DEBUG_CALL"):
                print(redact(f"  [debug] 第{i+1}次 非JSON status={res.get('status')} text={(res.get('text') or '')[:120]!r}"))
        elif os.environ.get("MIGU_DEBUG_CALL"):
            print(redact(f"  [debug] 第{i+1}次 调用异常 {str(res)[:150]}"))
    return last


def build_headers(captured: dict) -> dict:
    allow = {"token", "channel", "accept", "accept-language", "x-requested-with", "content-type"}
    out = {}
    for k, v in (captured or {}).items():
        if k.lower() in allow:
            out[k] = v
    return out


# --------------------------------------------------------------------------- #
# 抓取主流程
# --------------------------------------------------------------------------- #
def scrape(include_video: bool, headless: bool, wait_login: int, page_size: int, login_only: bool = False):
    from playwright.sync_api import sync_playwright

    # 说明：实测只靠登录 Cookie 即可调用列表接口，无需抓取页面请求头，
    # 因此不挂 request 监听（挂了会拖慢事件循环，且容易和页面自身请求叠加触发限流）。
    headers: dict = {}

    with sync_playwright() as p:
        ctx = launch_browser(p, headless)
        page = pick_page(ctx)

        try:
            page.goto(TARGET_URL, wait_until="domcontentloaded", timeout=90_000)
        except Exception as exc:
            print(f"[警告] 打开页面较慢：{exc}")

        # 等页面自身首屏请求结束再探测：接口对并发/连续请求敏感，抢跑会触发"系统繁忙"(199999)
        try:
            page.wait_for_timeout(5500)
        except Exception:
            raise SystemExit("[结束] 浏览器窗口被关闭，任务已退出；下次运行会重新打开。")

        # ---------- 等待登录 & 接口可用 ----------
        deadline = time.time() + wait_login
        hinted = False
        status_candidates = ["", "-1", "0"]  # 音频列表"全部"的取值，自动探测
        api_audio = API_AUDIO
        ok_status = None

        def probe(status_value: str, size: int = 5):
            body = {
                "audioStatus": status_value,
                "audioName": "",
                "userId": "",
                "audioType": "0",
                "pageNumber": 1,
                "pageSize": size,
            }
            res = robust_list_call(page, api_audio, body, headers)
            if not res or "error" in res or not isinstance(res.get("json"), dict):
                return None
            ext = extract_page(res["json"])
            if ext is None:
                return None
            content, total = ext
            return content, int(total or 0)

        while True:
            try:
                on_site = page.url.startswith("https://poke.migu.cn")
            
            except Exception:
                raise SystemExit("[错误] 浏览器窗口被关闭，任务终止。")
            if on_site:
                for sv in status_candidates:
                    got = probe(sv)
                    if got is not None:
                        ok_status = sv
                        break
                if ok_status is not None:
                    break
            if ok_status is not None and login_only:
                print("[完成] 登录态有效，已保存浏览器资料目录：" + str(PROFILE_DIR))
                try:
                    ctx.close()
                except Exception:
                    pass
                return [], []
            if not hinted:
                print("\n" + "=" * 60)
                print("  请在弹出的浏览器窗口中登录咪咕账号（扫码 / 手机号均可）")
                print("  登录成功后不需要任何操作，脚本会自动继续…")
                print("=" * 60 + "\n")
                hinted = True
            if time.time() > deadline:
                raise SystemExit(
                    "[超时] 等待登录超时。请重新运行脚本，并在浏览器窗口里完成登录。"
                )
            try:
                page.wait_for_timeout(3000)
            except Exception:
                raise SystemExit("[结束] 浏览器窗口被关闭，任务已退出；下次运行会重新打开。")

        # 说明：实测仅凭登录 Cookie 即可调用列表接口，不再刷新页面（刷新会触发页面自身请求，易被限流"系统繁忙"）
        page.wait_for_timeout(1500)

        # ---------- 拉取全部作品 ----------
        def fetch_all(url, make_body, size: int):
            first_body = make_body(1, size)
            res = robust_list_call(page, url, first_body, headers)
            if not res or not isinstance(res.get("json"), dict):
                raise RuntimeError(f"列表接口无响应：{(res or {}).get('text') or res}")
            ext = extract_page(res["json"])
            if ext is None:
                raise RuntimeError(f"列表接口返回异常：{str(res['json'])[:300]}")
            items, total = ext
            total = int(total or 0)
            all_items = list(items)
            pn = 1
            while len(all_items) < total and items:
                pn += 1
                if pn > 200:
                    break
                r2 = robust_list_call(page, url, make_body(pn, size), headers)
                if not r2 or not isinstance(r2.get("json"), dict):
                    break
                ext2 = extract_page(r2["json"])
                if ext2 is None:
                    break
                batch, _ = ext2
                if not batch:
                    break
                all_items.extend(batch)
                items = batch
                time.sleep(1.5)
            return all_items, total

        def audio_body(pn, size):
            return {
                "audioStatus": ok_status,
                "audioName": "",
                "userId": "",
                "audioType": "0",
                "pageNumber": pn,
                "pageSize": size,
            }

        audio_items, audio_total = fetch_all(api_audio, audio_body, page_size)
        print(f"[完成] 音频作品：抓到 {len(audio_items)} 条（接口总数 {audio_total}）")

        video_items: list = []
        if include_video:
            def video_body(pn, size):
                return {
                    "publishStatus": "",
                    "videoToneName": "",
                    "userId": "",
                    "pageNumber": pn,
                    "pageSize": size,
                }

            try:
                video_items, video_total = fetch_all(API_VIDEO, video_body, page_size)
                print(f"[完成] 视频作品：抓到 {len(video_items)} 条（接口总数 {video_total}）")
            except Exception as exc:
                print(f"[警告] 视频作品抓取失败（不影响音频数据）：{exc}")

        try:
            ctx.close()
        except Exception:
            pass

    return audio_items, video_items


# --------------------------------------------------------------------------- #
# 数据标准化
# --------------------------------------------------------------------------- #
CONSUMED_KEYS = {
    "audioStatistics",
    "videoStatistics",
}


def _to_int(v):
    if v is None or v == "":
        return 0
    try:
        return int(float(str(v).replace(",", "")))
    except Exception:
        return 0


def _text(v) -> str:
    if v is None:
        return ""
    return str(v).strip()


def normalize_item(idx: int, it: dict, kind: str) -> dict:
    """把接口返回的一条作品转成一行报表数据（字段名来自接口实测）"""
    stats = it.get("audioStatistics") or it.get("videoStatistics") or {}
    if not isinstance(stats, dict):
        stats = {}

    name = it.get("audioName") or it.get("videoToneName") or it.get("name") or it.get("title") or ""
    wid = it.get("audioId") or it.get("videoToneId") or it.get("id") or ""

    if kind == "audio":
        raw_status = it.get("worksStatus", it.get("publishStatus", ""))
        status_map = AUDIO_STATUS
    else:
        raw_status = it.get("publishStatus", it.get("worksStatus", ""))
        status_map = VIDEO_STATUS
    raw_s = "" if raw_status is None else str(raw_status)
    status = status_map.get(raw_s, raw_s or ("未知" if it.get("worksStatus") is None else raw_s))

    # 音频：publishTime=提交发布时间；publishSuccessTime(或 songOnlineTime)=有效版本成功时间
    submit_time = _text(it.get("publishTime") or it.get("submitTime"))
    success_time = _text(it.get("publishSuccessTime") or it.get("songOnlineTime") or it.get("videoOnlineTime"))

    albums = it.get("albumNames")
    album_str = "、".join(str(a) for a in albums) if isinstance(albums, list) else _text(albums)

    notes = []
    for k in ("failResult", "offlineReason", "latestUpdateFailureReason"):
        v = _text(it.get(k))
        if v:
            notes.append(v)

    return {
        "序号": idx,
        "类型": "音频" if kind == "audio" else "视频",
        "歌曲名称": _text(name),
        "状态": status,
        "播放量": _to_int(stats.get("playNum")),
        "点赞量": _to_int(stats.get("thumbNum")),
        "收藏量": _to_int(stats.get("keepNum")),
        "评论量": _to_int(stats.get("commentNum")),
        "分享量": _to_int(stats.get("shareNum")),
        "热度值": _to_int(stats.get("heatingNum")),
        "提交发布时间": submit_time,
        "有效版本成功时间": success_time,
        "作者": _text(it.get("author")),
        "所属专辑": album_str,
        "作品ID": _text(wid),
        "备注": "；".join(notes),
    }


def normalize_all(audio_items, video_items):
    rows = []
    for i, it in enumerate(audio_items, 1):
        if isinstance(it, dict):
            rows.append(normalize_item(i, it, "audio"))
    for i, it in enumerate(video_items, 1):
        if isinstance(it, dict):
            rows.append(normalize_item(i, it, "video"))
    return rows


# --------------------------------------------------------------------------- #
# 快照与历史
# --------------------------------------------------------------------------- #
def snapshot_path(out_dir: Path, date_str: str, raw_dir: Path | None = None) -> Path:
    return (raw_dir or RAW_DIR) / f"{date_str}.json"


def load_snapshots(out_dir: Path, raw_dir: Path | None = None):
    target = raw_dir or RAW_DIR
    if not target.exists():
        return []
    snaps = []
    for f in sorted(target.glob("*.json")):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            snaps.append(data)
        except Exception:
            continue
    return snaps


def save_snapshot(out_dir: Path, date_str: str, payload: dict, raw_dir: Path | None = None):
    p = snapshot_path(out_dir, date_str, raw_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    # 原始数据仅写本地 raw 目录，绝不进入日志或接口响应
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")


# --------------------------------------------------------------------------- #
# 输出：CSV / Excel
# --------------------------------------------------------------------------- #
def write_csv(path: Path, rows: list[dict], columns: list[str]):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def _disp_width(s: str) -> int:
    return sum(2 if ord(ch) > 127 else 1 for ch in str(s))


def write_excel(path: Path, sheets: list[tuple[str, list[list]]], title_note: str = ""):
    """sheets: [(sheet名, 二维列表)]，每个 sheet 第一行为表头（带样式），自动列宽/冻结/筛选。"""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    wb.remove(wb.active)

    header_fill = PatternFill("solid", fgColor="7B2FF2")
    header_font = Font(name="微软雅黑", size=10, bold=True, color="FFFFFF")
    body_font = Font(name="微软雅黑", size=10)
    title_font = Font(name="微软雅黑", size=13, bold=True)
    thin = Side(style="thin", color="D9D9E3")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    for sheet_name, data in sheets:
        ws = wb.create_sheet(title=sheet_name)
        if not data:
            continue
        # 汇总类 sheet：不是表格，直接逐行写入
        if sheet_name == "汇总":
            ws.column_dimensions["A"].width = 16
            ws.column_dimensions["B"].width = 22
            ws.column_dimensions["C"].width = 16
            for r_idx, row in enumerate(data, 1):
                for c_idx, val in enumerate(row, 1):
                    cell = ws.cell(row=r_idx, column=c_idx, value=val)
                    cell.font = title_font if (r_idx == 1 and c_idx == 1) else body_font
            continue

        header = data[0]
        widths = [_disp_width(str(h)) for h in header]
        for r_idx, row in enumerate(data[1:], 2):
            for c_idx, val in enumerate(row, 1):
                cell = ws.cell(row=r_idx, column=c_idx, value=val)
                cell.font = body_font
                cell.border = border
                if isinstance(val, (int, float)) and not isinstance(val, bool):
                    cell.alignment = Alignment(horizontal="right", vertical="center")
                else:
                    cell.alignment = Alignment(vertical="center", wrap_text=False)
                widths[c_idx - 1] = max(widths[c_idx - 1], _disp_width(str(val if val is not None else "")))
        for c_idx, h in enumerate(header, 1):
            cell = ws.cell(row=1, column=c_idx, value=h)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.border = border
        for c_idx, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(c_idx)].width = min(max(w + 4, 8), 50)
        ws.freeze_panes = "A2"
        if len(data) > 1:
            ws.auto_filter.ref = f"A1:{get_column_letter(len(header))}{len(data)}"
        ws.row_dimensions[1].height = 22

    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def table_from_rows(rows: list[dict]) -> list[list]:
    # 固定列在前，其余列按首次出现顺序追加
    cols = list(BASE_COLS)
    for r in rows:
        for k in r.keys():
            if k not in cols:
                cols.append(k)
    data = [cols]
    for r in rows:
        data.append([r.get(c, "") for c in cols])
    return data


def cols_of(rows: list[dict]) -> list[str]:
    cols = list(BASE_COLS)
    for r in rows:
        for k in r.keys():
            if k not in cols:
                cols.append(k)
    return cols


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def _profile_has_login_state() -> bool:
    """不打开浏览器，基于持久 profile 的 Cookie 文件判断是否存在登录态。"""
    for rel in ("Default/Network/Cookies", "Default/Cookies"):
        cookie = PROFILE_DIR / rel
        if cookie.is_file() and cookie.stat().st_size > 0:
            return True
    return False


def cmd_status(as_json: bool = False) -> int:
    """只读检查登录态；昵称无法从持久 profile 可靠获取，保持为空字符串。"""
    logged_in = _profile_has_login_state()
    payload = {
        "logged_in": logged_in,
        "name": "",
        "profile": str(PROFILE_DIR),
        "home": str(HOME),
        "auth_file": str(AUTH_FILE),
    }
    if as_json:
        print("STATUS_JSON:" + json.dumps(payload, ensure_ascii=False))
    else:
        print(f"登录态：{'已检测到浏览器资料' if logged_in else '未登录'}")
        print(f"资料目录：{PROFILE_DIR}")
    return 0 if logged_in else 1


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="咪咕音乐创作者平台 - 我的作品数据抓取")
    ap.add_argument("--home", default="", help="运行数据根（默认：环境变量 MIGU_HOME 或 <业务根>/data/collector/platforms/migu）")
    ap.add_argument("--profile-dir", default="", help="浏览器资料目录覆盖")
    ap.add_argument("--out-dir", "--out", dest="out_dir", default="", help="输出目录覆盖")
    ap.add_argument("--raw-dir", default="", help="原始快照目录覆盖")
    ap.add_argument("--auth-file", default="", help="登录态文件覆盖（预留）")
    ap.add_argument("--include-video", action="store_true", help="同时抓取视频作品（默认只抓音频/歌曲）")
    ap.add_argument("--headless", action="store_true", help="无窗口运行（首次登录不建议）")
    ap.add_argument("--wait-login", type=int, default=0, help="等待手动登录的秒数（collect 默认 20，login 默认 600）")
    ap.add_argument("--page-size", type=int, default=50, help="每页数量（默认 50）")
    ap.add_argument("--json", action="store_true", help="status 子命令输出 JSON 行")
    ap.add_argument("command", nargs="?", choices=("status", "login", "collect"), default="collect",
                    help="子命令：status 检查登录态 / login 仅登录 / collect 采集（默认）")
    return ap


def main(argv=None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    init_paths(
        home=args.home or None,
        profile_dir=args.profile_dir or None,
        out_dir=args.out_dir or None,
        raw_dir=args.raw_dir or None,
        auth_file=args.auth_file or None,
    )
    if args.command == "status":
        return cmd_status(as_json=args.json)
    wait_login = args.wait_login or (600 if args.command == "login" else 20)
    login_only = args.command == "login"
    out_dir = DEFAULT_OUT
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"[启动] 正在打开咪咕创作者平台…（资料目录：{PROFILE_DIR}）")
    audio_items, video_items = scrape(
        include_video=args.include_video,
        headless=args.headless,
        wait_login=wait_login,
        page_size=args.page_size,
        login_only=login_only,
    )
    if login_only:
        return 0

    now = datetime.now()
    date_str = now.strftime("%Y-%m-%d")
    rows = normalize_all(audio_items, video_items)

    # 保存今日快照（同一天重复运行会覆盖当天快照）
    save_snapshot(
        out_dir,
        date_str,
        {
            "date": date_str,
            "fetchedAt": now.isoformat(timespec="seconds"),
            "audioCount": len(audio_items),
            "videoCount": len(video_items),
            "audio": audio_items,
            "video": video_items,
        },
    )

    # ---------- 载入上一份快照做对比 ----------
    prev_snap = None
    for s in load_snapshots(out_dir):
        if s.get("date") and s["date"] < date_str:
            prev_snap = s
    prev_rows, prev_date = [], ""
    if prev_snap:
        prev_rows = normalize_all(prev_snap.get("audio", []), prev_snap.get("video", []))
        prev_date = prev_snap["date"]

    def key_of(r):
        return r.get("作品ID") or r.get("歌曲名称")

    prev_map = {key_of(r): r for r in prev_rows}
    cur_map = {key_of(r): r for r in rows}

    # ---------- 汇总 ----------
    def total(rs, k):
        return sum(int(r.get(k) or 0) for r in rs)

    totals = {
        "作品数量": len(rows),
        "总播放量": total(rows, "播放量"),
        "总点赞量": total(rows, "点赞量"),
        "总收藏量": total(rows, "收藏量"),
        "总评论量": total(rows, "评论量"),
        "总分享量": total(rows, "分享量"),
    }
    prev_totals = None
    if prev_rows:
        prev_totals = {
            "作品数量": len(prev_rows),
            "总播放量": total(prev_rows, "播放量"),
            "总点赞量": total(prev_rows, "点赞量"),
            "总收藏量": total(prev_rows, "收藏量"),
            "总评论量": total(prev_rows, "评论量"),
            "总分享量": total(prev_rows, "分享量"),
        }

    def delta_str(cur, prev, unit=""):
        d = cur - prev
        return f"{d:+d}{unit}"

    summary_rows = [
        ["咪咕音乐创作者平台 · 作品数据汇总"],
        ["统计时间", now.strftime("%Y-%m-%d %H:%M:%S")],
        ["对比基准", prev_date if prev_date else "（首次运行，暂无历史数据）"],
        [""],
        ["指标", "本次数值", "较上次变化" if prev_totals else ""],
    ]
    for k, v in totals.items():
        d = delta_str(v, prev_totals[k]) if prev_totals else ""
        summary_rows.append([k, v, d])

    # ---------- 较上次变化明细 ----------
    change_table = []
    if prev_rows:
        header = ["歌曲名称", "状态", "播放量", "播放量变化", "点赞量", "点赞量变化", "收藏量", "收藏量变化",
                  "评论量", "评论量变化", "分享量", "分享量变化", "备注"]
        change_table.append(header)
        # 按播放量变化从大到小排序
        records = []
        for key, r in cur_map.items():
            p = prev_map.get(key)
            if p is None:
                records.append((r, None))
            else:
                records.append((r, p))
        records.sort(key=lambda x: (x[1] is None, -int(x[0].get("播放量") or 0)))
        for r, p in records:
            if p is None:
                change_table.append([
                    r["歌曲名称"], r["状态"], r["播放量"], "新增作品", r["点赞量"], "", r["收藏量"], "",
                    r["评论量"], "", r["分享量"], "", "新增"
                ])
            else:
                change_table.append([
                    r["歌曲名称"], r["状态"],
                    r["播放量"], int(r["播放量"]) - int(p["播放量"]),
                    r["点赞量"], int(r["点赞量"]) - int(p["点赞量"]),
                    r["收藏量"], int(r["收藏量"]) - int(p["收藏量"]),
                    r["评论量"], int(r["评论量"]) - int(p["评论量"]),
                    r["分享量"], int(r["分享量"]) - int(p["分享量"]),
                    "",
                ])

    # ---------- 每日汇总（由全部快照重建） ----------
    snaps = load_snapshots(out_dir)
    daily_rows = []
    prev_day_totals = None
    metric_to_col = {
        "总播放量": "播放量",
        "总点赞量": "点赞量",
        "总收藏量": "收藏量",
        "总评论量": "评论量",
        "总分享量": "分享量",
    }
    for s in snaps:
        d = s.get("date", "")
        rs = normalize_all(s.get("audio", []), s.get("video", []))
        t = {"作品数量": len(rs)}
        for mk, col in metric_to_col.items():
            t[mk] = total(rs, col)
        if prev_day_totals is None:
            daily_rows.append([d, t["作品数量"], t["总播放量"], t["总点赞量"], t["总收藏量"], t["总评论量"], t["总分享量"], "", "", ""])
        else:
            daily_rows.append([
                d, t["作品数量"], t["总播放量"], t["总点赞量"], t["总收藏量"], t["总评论量"], t["总分享量"],
                t["总播放量"] - prev_day_totals["总播放量"],
                t["总点赞量"] - prev_day_totals["总点赞量"],
                t["总收藏量"] - prev_day_totals["总收藏量"],
            ])
        prev_day_totals = t
    daily_table = [["日期", "作品数", "总播放量", "总点赞量", "总收藏量", "总评论量", "总分享量",
                    "播放较前日", "点赞较前日", "收藏较前日"]] + daily_rows

    # ---------- 历史明细（长表，方便透视/趋势分析） ----------
    hist_rows = []
    for s in snaps:
        d = s.get("date", "")
        for r in normalize_all(s.get("audio", []), s.get("video", [])):
            hist_rows.append({
                "日期": d, "类型": r["类型"], "作品ID": r["作品ID"], "歌曲名称": r["歌曲名称"],
                "状态": r["状态"], "播放量": r["播放量"], "点赞量": r["点赞量"], "收藏量": r["收藏量"],
                "评论量": r["评论量"], "分享量": r["分享量"],
            })

    # ---------- 写出文件 ----------
    day_csv = out_dir / f"作品数据_{date_str}.csv"
    write_csv(day_csv, rows, cols_of(rows))

    day_xlsx = out_dir / f"作品数据_{date_str}.xlsx"
    sheets = [
        ("汇总", summary_rows),
        ("最新数据", table_from_rows(rows)),
    ]
    if change_table:
        sheets.append(("较上次变化", change_table))
    sheets.append(("每日汇总", daily_table))
    write_excel(day_xlsx, sheets)

    hist_csv = out_dir / "历史记录.csv"
    write_csv(hist_csv, hist_rows, ["日期", "类型", "作品ID", "歌曲名称", "状态", "播放量", "点赞量", "收藏量", "评论量", "分享量"])

    # ---------- 控制台输出 ----------
    print("\n" + "=" * 62)
    print(f"  统计时间：{now.strftime('%Y-%m-%d %H:%M:%S')}    作品数：{len(rows)}")
    for k, v in totals.items():
        if k == "作品数量":
            continue
        line = f"  {k}：{v:,}"
        if prev_totals:
            line += f"   （较上次 {delta_str(v, prev_totals[k])}）"
        print(line)
    print("=" * 62)

    # 简单预览前 15 名（按播放量排序）
    top = sorted(rows, key=lambda r: -int(r.get("播放量") or 0))[:15]
    if top:
        print("\n播放量前 15 的作品：")
        print(f"{'歌曲名称':<24}{'播放':>8}{'点赞':>8}{'收藏':>8}{'评论':>8}{'分享':>8}")
        for r in top:
            nm = r["歌曲名称"]
            w = _disp_width(nm)
            nm_pad = nm + " " * max(0, 24 - w)
            print(f"{nm_pad}{r['播放量']:>8}{r['点赞量']:>8}{r['收藏量']:>8}{r['评论量']:>8}{r['分享量']:>8}")

    print("\n已保存文件：")
    print(f"  Excel 报表 : {day_xlsx}")
    print(f"  CSV 报表   : {day_csv}")
    print(f"  历史明细   : {hist_csv}")
    print(f"  今日原始数据: {snapshot_path(out_dir, date_str)}")
    return 0


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        print(redact(f"\n[出错] {type(e).__name__}: {e}"))
        if os.environ.get("MIGU_DEBUG"):
            raise
        sys.exit(1)
