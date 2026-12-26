# -*- coding: utf-8 -*-
"""首次登录 / 绑定账号：打开专用小窗口，用手机号+验证码登录，成功后自动保存登录态并关闭窗口。
用法：
    python login.py             正常登录（当前账号）
    python login.py --switch    换账号：先把旧的 edge-profile 改名备份，再打开登录窗口登录新账号
登录态保存在 UPLOADER_HOME/edge-profile（默认 <业务根>/data/uploader/edge-profile），
与 upload_songs.py 共用同一 profile，之后上传直接复用，不用再登录。
"""
from playwright.sync_api import sync_playwright
import json
import os
import sys
import time
import pathlib
import shutil
from datetime import datetime


def _default_home() -> pathlib.Path:
    """登录态根目录：优先 UPLOADER_HOME，其次 <业务根>/data/uploader。"""
    env = os.environ.get("UPLOADER_HOME", "").strip()
    if env:
        return pathlib.Path(env).expanduser().resolve()
    try:
        from music_workbench.config import resolve_root
        return pathlib.Path(resolve_root()) / "data" / "uploader"
    except Exception:
        pass
    # 源码直跑兜底：从脚本位置向上寻找含 data/ 与 exports/ 的业务根
    for parent in pathlib.Path(__file__).resolve().parents:
        if (parent / "data").is_dir() and (parent / "exports").is_dir():
            return parent / "data" / "uploader"
    return pathlib.Path(__file__).resolve().parent


BASE = _default_home()
PROFILE = BASE / "edge-profile"
STATUS = BASE / "login_status.txt"
CONFIG_FILE = BASE / "config.json"
LOGIN_URL = "https://www.novelfm.com/creator/music/login"
BASE.mkdir(parents=True, exist_ok=True)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def log(msg):
    try:
        print(msg, flush=True)
    except Exception:
        pass
    try:
        STATUS.write_text(msg, encoding="utf-8")
    except Exception:
        pass


def launch_login_browser(p):
    """用本机已装的 Edge 打开专用 profile；没有 Edge 时退回 Chrome。"""
    args = ["--disable-blink-features=AutomationControlled", "--no-first-run", "--no-default-browser-check",
            "--window-size=536,860", "--window-position=980,120"]
    last_err = None
    for channel in ("msedge", "chrome"):
        try:
            return p.chromium.launch_persistent_context(
                user_data_dir=str(PROFILE),
                channel=channel,
                headless=False,
                viewport={"width": 520, "height": 780},
                ignore_default_args=["--no-sandbox", "--enable-automation"],
                args=args,
            )
        except Exception as e:
            last_err = e
    raise RuntimeError("无法启动浏览器：请确认这台电脑装了 Microsoft Edge 或 Chrome。（%s）" % str(last_err).splitlines()[0][:160])


def configured_cookie_file(argv):
    """--cookie-file > UPLOADER_COOKIE > HOME/config.json（与 upload_songs.py 同口径）。"""
    for i, a in enumerate(argv):
        if a == "--cookie-file" and i + 1 < len(argv):
            return argv[i + 1].strip().strip('"')
    env_cookie = os.environ.get("UPLOADER_COOKIE", "").strip()
    if env_cookie:
        return env_cookie
    try:
        cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig"))
        return (cfg.get("cookie_file") or "").strip()
    except Exception:
        return ""


def sync_cookie_after_login(ctx, argv):
    """把刚登录得到的 Cookie 写回配置的登录态文件，免得下次上传仍读到旧文件。"""
    target = configured_cookie_file(argv)
    if not target:
        return
    try:
        from upload_songs import resolve_cookie_source, sync_cookie_source
        src = resolve_cookie_source(target)
        if not src.is_file():
            print("提示：cookie_file 指向的文件不存在，未同步：%s" % target, flush=True)
            return
        if src != pathlib.Path(target):
            print("检测到更新的登录态文件：%s" % src, flush=True)
        sync_cookie_source(ctx, str(src), lambda msg: print(msg, flush=True))
    except Exception as e:
        print("提示：同步 cookie 文件失败（不影响本次登录）：%s" % e, flush=True)


def main():
    switch = "--switch" in sys.argv[1:]
    if STATUS.exists():
        try:
            STATUS.unlink()
        except Exception:
            pass

    if switch and PROFILE.exists():
        backup = BASE / ("edge-profile_旧账号_%s" % datetime.now().strftime("%Y%m%d_%H%M%S"))
        try:
            shutil.move(str(PROFILE), str(backup))
            print("已把旧的登录态改名备份为：%s" % backup.name, flush=True)
        except Exception as e:
            log("换账号失败：旧登录态正在被占用（请先关掉上传用的 Edge 窗口再试）：%s" % e)
            return

    print("正在打开登录小窗口，请在弹出的 Edge 窗口里用手机号 + 验证码登录……", flush=True)
    with sync_playwright() as p:
        try:
            ctx = launch_login_browser(p)
        except Exception as e:
            log("LOGIN_FAILED %s" % e)
            return
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        try:
            page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
        except Exception as e:
            log("ERR nav: %s" % e)
        log("WAITING_LOGIN")
        ok = False
        for _ in range(600):  # 最多等 10 分钟
            time.sleep(1)
            try:
                if not ctx.pages:
                    break
                page = ctx.pages[0]
                logged = "/login" not in page.url and "novelfm.com" in page.url
                if not logged:
                    try:
                        logged = page.get_by_text("发布作品").count() > 0
                    except Exception:
                        logged = False
                if logged:
                    page.wait_for_timeout(4000)
                    ok = True
                    break
            except Exception:
                try:
                    if len(ctx.pages) == 0:
                        break
                except Exception:
                    break
        if ok:
            try:
                ctx.storage_state(path=str(BASE / "storage_state.json"))
                page.screenshot(path=str(BASE / "login_ok.png"))
                log("LOGIN_OK " + page.url)
                print("登录成功！登录态已保存到 %s。" % PROFILE, flush=True)
                print("请关闭这个黑色窗口，然后在工作台「上传」页开始上传歌曲。", flush=True)
            except Exception as e:
                log("LOGIN_OK_BUT_SAVE_FAIL %s" % e)
            sync_cookie_after_login(ctx, sys.argv[1:])
        else:
            log("LOGIN_CANCELLED_OR_TIMEOUT")
            print("没有检测到登录成功（窗口被关闭或等待超时）。请重新双击 run_login.bat 再试一次。", flush=True)
        try:
            ctx.close()
        except Exception:
            pass


if __name__ == "__main__":
    main()
