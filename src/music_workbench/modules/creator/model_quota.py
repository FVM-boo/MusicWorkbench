# -*- coding: utf-8 -*-
"""妙响模型今日额度状态与自动切换选路（主进程 + 独立工人进程共用）。

纯标准库，复用 ``atomic_state`` 的跨进程原子读写。额度状态按自然日隔离：
``<root>/data/creator/model_quota.json``::

    {"date": "2026-12-25", "exhausted": {"Sodance v3.0": {"at": "14:22:36", "reason": "..."}}}
"""
from __future__ import annotations

import os
import sys
import time
from datetime import datetime

# 随包便携 Python 以隔离模式运行时 sys.path 不含脚本目录，显式注入以便独立导入
_QUOTA_DIR = os.path.dirname(os.path.abspath(__file__))
if _QUOTA_DIR not in sys.path:
    sys.path.insert(0, _QUOTA_DIR)
try:
    from . import atomic_state
except ImportError:  # pragma: no cover - 独立脚本无包上下文
    import atomic_state


def quota_path(root: str) -> str:
    return os.path.join(root, "data", "creator", "model_quota.json")


def today_str() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def load_quota(root: str) -> dict:
    """读取今日额度标注；跨日自动清空，不残留昨日状态。"""
    today = today_str()
    data = atomic_state.read_json(quota_path(root))
    if not data or str(data.get("date") or "") != today:
        return {"date": today, "exhausted": {}}
    exhausted = data.get("exhausted")
    if not isinstance(exhausted, dict):
        exhausted = {}
    return {"date": today, "exhausted": exhausted}


def is_exhausted(root: str, model: str) -> bool:
    return bool(model) and str(model) in load_quota(root)["exhausted"]


def mark_exhausted(root: str, model: str, reason: str = "") -> dict:
    """标注某模型今日额度已用完（跨进程安全）。"""
    model = str(model or "").strip()
    if not model:
        return load_quota(root)
    data = load_quota(root)
    data["exhausted"][model] = {
        "at": now_str(),
        "reason": str(reason or "")[:200],
        "ts": time.time(),
    }
    atomic_state.write_json(quota_path(root), data, raise_on_error=False)
    return data


def clear_exhausted(root: str, model: str | None = None) -> dict:
    """清除今日额度标注（全部或单个模型；用于额度恢复/充值后手动重置）。"""
    data = load_quota(root)
    if model:
        data["exhausted"].pop(str(model), None)
    else:
        data["exhausted"].clear()
    atomic_state.write_json(quota_path(root), data, raise_on_error=False)
    return data


def pick_next_model(root: str, current: str, candidates: list[str],
                    tried: list[str] | None = None) -> str:
    """从候选模型中挑一个今日未用尽、且非当前模型的可用模型。"""
    skip = {str(current or "")}
    for m in (tried or []):
        skip.add(str(m))
    exhausted = set(load_quota(root)["exhausted"].keys())
    for m in candidates:
        name = str(m or "").strip()
        if not name or name == "自动" or name in skip or name in exhausted:
            continue
        return name
    return ""


def annotated_options(root: str, models: list[str]) -> list[dict]:
    """给模型下拉框加今日额度标注；仅当仍有可用模型时禁用已用尽项。"""
    names = [str(m).strip() for m in models if str(m).strip()]
    exhausted = set(load_quota(root)["exhausted"].keys())
    has_available = any(m not in exhausted and m != "自动" for m in names)
    out = []
    for m in names:
        hit = m in exhausted
        out.append({
            "value": m,
            "label": f"{m} · 今日额度已用完" if hit else m,
            "disabled": bool(hit and has_available),
            "exhausted": hit,
        })
    return out
