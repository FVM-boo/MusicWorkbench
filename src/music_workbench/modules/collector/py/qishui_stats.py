# -*- coding: utf-8 -*-
"""汽水音乐人统计采集客户端（纯标准库，可注入 mock 请求函数）。

数据源与口径：
* 作品数量 -> /console/api/v1/song/list/v2（需 msToken；缺失/失败留空，绝不填 0）
* 近7天汽水播放量 / 汽水热度指数 / 抖音投稿量 / 抖音视频播放量 / douyinPopularity
  -> /api/statistics/disclosure/home-preview
  (lunavv / lunaPopularity / cv7Days / cvvv7Days / douyinPopularity)
* 收益 -> /console/api/v1/settlement/overview/v2，仅写入 latest.json.settlement

所有 Cookie / msToken / UserID / ShortID 仅用于请求头，绝不进入日志、报表或响应。
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from typing import Any, Callable

QISHUI_BASE = "https://music.douyin.com"
HOME_PREVIEW_URL = QISHUI_BASE + "/api/statistics/disclosure/home-preview"
SONG_LIST_URL = QISHUI_BASE + "/console/api/v1/song/list/v2"
SETTLEMENT_URL = QISHUI_BASE + "/console/api/v1/settlement/overview/v2"
REFERER = QISHUI_BASE + "/studio"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0"
)

QISHUI_COLUMNS = [
    "统计日期", "运行时间", "作品数量", "近7天汽水播放量", "汽水热度指数",
    "抖音投稿量", "抖音视频播放量", "douyinPopularity",
]

# home-preview 字段 -> 报表列
HOME_PREVIEW_MAP = {
    "lunavv": "近7天汽水播放量",
    "lunaPopularity": "汽水热度指数",
    "cv7Days": "抖音投稿量",
    "cvvv7Days": "抖音视频播放量",
    "douyinPopularity": "douyinPopularity",
}

_SENSITIVE_RE = re.compile(
    r"(?i)(msToken|sessionid|sid_tt|x-web-signature|signature|sign=|"
    r"user_id|userid|short_id|shortid|token|cookie|auth|playurl)"
    r"\s*[=:]\s*[^\s\"'}&,;，。；：、]*"
)
_JWT_RE = re.compile(r"eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+")


def sanitize_text(text: Any) -> str:
    """清除任意凭证片段，保证日志与 reason 不泄露登录态。"""
    cleaned = _SENSITIVE_RE.sub("[REDACTED]", str(text or ""))
    return _JWT_RE.sub("[REDACTED]", cleaned)


def request_json(
    url: str,
    headers: dict[str, str] | None = None,
    timeout: float = 10.0,
) -> dict[str, Any]:
    """标准库 GET JSON；异常信息经脱敏处理后抛出 RuntimeError。"""
    req = urllib.request.Request(str(url), headers=headers or {}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=float(timeout)) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        payload = json.loads(raw)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code}") from None
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise RuntimeError(sanitize_text(type(exc).__name__)) from None
    if not isinstance(payload, dict):
        raise RuntimeError("响应不是 JSON 对象")
    return payload


def _error_code(payload: dict[str, Any]) -> int:
    base = payload.get("baseResp") or {}
    for candidate in (base.get("errorCode"), payload.get("errorCode"), payload.get("statusCode")):
        if candidate is None or candidate == "":
            continue
        try:
            return int(candidate)
        except (TypeError, ValueError):
            return -1
    return 0


def _error_message(payload: dict[str, Any]) -> str:
    base = payload.get("baseResp") or {}
    for candidate in (base.get("errorMsg"), payload.get("errMsg"), payload.get("message")):
        if candidate:
            return sanitize_text(candidate)
    return ""


def _to_cell(value: Any) -> str | int | float:
    """真实 0 保留为 0；None / 空 / 非数字留空，绝不伪造 0。"""
    if value is None or value == "":
        return ""
    try:
        num = float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return ""
    return int(num) if num.is_integer() else num


def _extract_works_count(payload: dict[str, Any]) -> str | int | float:
    """从 song/list/v2 响应提取作品总数；只认接口明确给出的总数或列表长度。"""
    data = payload.get("data")
    if isinstance(data, list):
        return len(data)
    if not isinstance(data, dict):
        return ""
    for key in ("total", "totalCount", "total_num", "totalNum", "count", "songCount"):
        if key in data and data[key] not in (None, ""):
            cell = _to_cell(data[key])
            if cell != "":
                return cell
    for key in ("list", "songs", "items", "data"):
        val = data.get(key)
        if isinstance(val, list):
            return len(val)
        if isinstance(val, dict):
            nested = _extract_works_count({"data": val})
            if nested != "":
                return nested
    return ""


def _settlement_summary(payload: dict[str, Any]) -> dict[str, Any]:
    """结算收益只记 latest.json.settlement，不进报表列；保留接口原字符串避免精度损失。"""
    data = payload if isinstance(payload, dict) else {}
    keys = ("cumulativeIncome", "withdrawableBalance", "withdrawnAmount", "lastPeriodIncome", "lastPeriodTime")
    return {k: sanitize_text(data[k]) if data.get(k) not in (None, "") else ""
            for k in keys}


def _headers(cookie_header: str) -> dict[str, str]:
    return {
        "Cookie": str(cookie_header or ""),
        "User-Agent": USER_AGENT,
        "Referer": REFERER,
        "Accept": "application/json",
    }


def collect_snapshot(
    cookie_header: str = "",
    ms_token: str = "",
    timeout: float = 10.0,
    fetcher: Callable[..., dict[str, Any]] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """采集一次汽水快照。

    fetcher 可注入测试 mock；未注入时始终从模块全局取 request_json，
    方便 tests 用 patch('...qishui_stats.request_json') 替换。
    """
    call = fetcher if fetcher is not None else globals()["request_json"]
    headers = _headers(cookie_header)
    reasons: list[str] = []
    stats_ok = False
    stats_data: dict[str, Any] = {}

    try:
        payload = call(HOME_PREVIEW_URL, headers=headers, timeout=timeout)
        code = _error_code(payload)
        if code != 0:
            reasons.append(f"统计接口返回错误码 {code}：{_error_message(payload) or '未采集'}")
        else:
            stats_data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
            stats_ok = True
    except Exception as exc:  # noqa: BLE001
        reasons.append(f"统计接口请求失败：{sanitize_text(exc)}")

    # 作品数量只来自 song/list/v2；msToken 缺失或失败均留空，不用 settlement 兜底
    works_count: str | int | float = ""
    token = str(ms_token or "").strip()
    if not token:
        reasons.append("作品数量未采集：缺少有效 msToken，未填 0")
    else:
        url = SONG_LIST_URL + "?msToken=" + urllib.parse.quote(token, safe="")
        try:
            payload = call(url, headers=headers, timeout=timeout)
            code = _error_code(payload)
            if code != 0:
                reasons.append(
                    f"作品数量未采集：/console/api/v1/song/list/v2 返回错误码 {code}"
                    f"{('：' + _error_message(payload)) if _error_message(payload) else ''}，未填 0"
                )
            else:
                works_count = _extract_works_count(payload)
                if works_count == "":
                    reasons.append("作品数量未采集：接口未返回作品总数，未填 0")
        except Exception as exc:  # noqa: BLE001
            reasons.append(f"作品数量未采集：请求失败（{sanitize_text(exc)}），未填 0")

    settlement: dict[str, Any] = {}
    try:
        sp = call(SETTLEMENT_URL, headers=headers, timeout=timeout)
        if _error_code(sp) == 0:
            settlement = _settlement_summary(sp)
    except Exception:  # noqa: BLE001
        settlement = {}

    stamp = now or datetime.now()
    snapshot: dict[str, Any] = {
        "统计日期": stamp.strftime("%Y-%m-%d"),
        "运行时间": stamp.strftime("%Y-%m-%d %H:%M:%S"),
        "作品数量": works_count,
        "reason": sanitize_text("；".join(reasons)),
        "settlement": settlement,
        "stats_ok": stats_ok,
    }
    for src_key, col in HOME_PREVIEW_MAP.items():
        snapshot[col] = _to_cell(stats_data.get(src_key)) if stats_ok else ""
    return snapshot


def normalize_rows(
    snapshot: dict[str, Any],
    existing_rows: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """把快照归一为 CSV 行；同日期同运行时间覆盖，按统计日期/运行时间升序返回。"""
    def _cell(col: str, value: Any) -> Any:
        if col in ("统计日期", "运行时间"):
            return str(value or "")
        return _to_cell(value)

    row = {col: _cell(col, snapshot.get(col)) for col in QISHUI_COLUMNS}
    key = (str(row.get("统计日期") or ""), str(row.get("运行时间") or ""))
    merged: list[dict[str, Any]] = []
    replaced = False
    for old in existing_rows or []:
        if not isinstance(old, dict):
            continue
        old_key = (str(old.get("统计日期") or ""), str(old.get("运行时间") or ""))
        if old_key == key:
            if not replaced:
                merged.append(row)
                replaced = True
            continue
        merged.append({col: _cell(col, old.get(col)) for col in QISHUI_COLUMNS})
    if not replaced:
        merged.append(row)
    merged.sort(key=lambda r: (str(r.get("统计日期") or ""), str(r.get("运行时间") or "")))
    return merged


def write_snapshot(
    report_path: str,
    latest_path: str,
    snapshot: dict[str, Any],
    existing_rows: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """写入 report.csv（8 列）与 latest.json（含 reason、settlement）。"""
    rows = normalize_rows(snapshot, existing_rows)
    os.makedirs(os.path.dirname(report_path), exist_ok=True)
    with open(report_path, "w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=QISHUI_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    latest = rows[-1] if rows else {}
    summary = {
        "platform": "qishui",
        "date": latest.get("统计日期", ""),
        "updated_at": latest.get("运行时间", ""),
        "columns": list(QISHUI_COLUMNS),
        "rows": rows,
        "reason": sanitize_text(snapshot.get("reason", "")),
        "settlement": snapshot.get("settlement") or {},
    }
    os.makedirs(os.path.dirname(latest_path), exist_ok=True)
    tmp = latest_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, latest_path)
    return summary


def read_cookie_header(root: str) -> str:
    """从 <业务根>/data/auth/qishui 读取 Cookie 头（仅内部使用）。"""
    auth_dir = os.path.join(root, "data", "auth", "qishui")
    try:
        from music_workbench.modules.creator import worker  # type: ignore
        header = worker._qishui_cookie_header(root)
    except ImportError:
        import sys as _sys
        creator_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "creator"
        )
        if creator_dir not in _sys.path:
            _sys.path.insert(0, creator_dir)
        import worker as standalone_worker  # type: ignore
        header = standalone_worker._qishui_cookie_header(root)
    if header:
        return header
    # cookie.txt 兜底（与 state.json 同源，仅取本地保存的 Cookie）
    cookie_file = os.path.join(auth_dir, "cookie.txt")
    try:
        with open(cookie_file, "r", encoding="utf-8-sig") as fh:
            line = fh.readline().strip()
        return "; ".join(p.strip() for p in line.split(";") if p.strip() and "=" in p)
    except OSError:
        return ""


def read_ms_token(root: str) -> str:
    """按 msToken.txt → cookie.txt → state.json 优先级读取本地 msToken；不存在时返回空串。"""
    auth_dir = os.path.join(root, "data", "auth", "qishui")
    token_file = os.path.join(auth_dir, "msToken.txt")
    try:
        with open(token_file, "r", encoding="utf-8-sig") as fh:
            token = fh.readline().strip()
        if token:
            return token
    except OSError:
        pass
    candidates = [os.path.join(auth_dir, "cookie.txt")]
    for name in candidates:
        try:
            text = open(name, "r", encoding="utf-8-sig").read()
            for part in text.split(";"):
                if "=" in part:
                    k, v = part.strip().split("=", 1)
                    if k.strip().lower() == "mstoken":
                        return v.strip()
        except OSError:
            pass
    state_path = os.path.join(auth_dir, "state.json")
    try:
        with open(state_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        for c in data.get("cookies") or []:
            if isinstance(c, dict) and str(c.get("name") or "").lower() == "mstoken":
                return str(c.get("value") or "").strip()
    except (OSError, ValueError):
        pass
    return ""


def main(argv: list[str] | None = None) -> int:
    """CLI 兜底入口：python qishui_stats.py --root <业务根> collect。"""
    parser = argparse.ArgumentParser(description="汽水音乐人统计采集")
    parser.add_argument("--root", required=True, help="业务根路径")
    parser.add_argument("command", choices=("collect",), help="采集一次快照")
    args = parser.parse_args(argv)
    root = os.path.abspath(args.root)
    snapshot = collect_snapshot(
        cookie_header=read_cookie_header(root),
        ms_token=read_ms_token(root),
    )
    base = os.path.join(root, "data", "collector", "platforms", "qishui", "data")
    existing = []
    report_path = os.path.join(base, "report.csv")
    if os.path.isfile(report_path):
        try:
            with open(report_path, "r", encoding="utf-8-sig", newline="") as fh:
                existing = list(csv.DictReader(fh))
        except (OSError, csv.Error):
            existing = []
    summary = write_snapshot(report_path, os.path.join(base, "latest.json"), snapshot, existing)
    print("=== 汽水统计快照采集完成 ===")
    if summary.get("reason"):
        print("提示：" + sanitize_text(summary["reason"]))
    return 0 if snapshot.get("stats_ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
