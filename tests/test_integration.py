# -*- coding: utf-8 -*-
"""集成测试：API 全端点 + 异步任务链路（只读/预演命令，不上传、不写真实数据）。

用法：需先启动服务（uvicorn 或 EXE）。
    python tests/test_integration.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "src"))

BASE = os.environ.get("WB_BASE", "http://127.0.0.1:8899")


def get(path: str):
    with urllib.request.urlopen(BASE + path, timeout=10) as r:
        return json.loads(r.read())


def post(path: str, body: dict):
    data = json.dumps(body).encode()
    req = urllib.request.Request(
        BASE + path, data=data, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def delete(path: str):
    req = urllib.request.Request(BASE + path, method="DELETE")
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


def wait_job(job_id: str, timeout: int = 60) -> dict:
    import time
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = get(f"/api/jobs/{job_id}")
        if job.get("status") in ("succeeded", "failed", "cancelled"):
            return job
        time.sleep(0.5)
    raise TimeoutError(f"任务超时：{job_id}")


def main() -> int:
    def grouped_report_ok() -> bool:
        data = get("/api/collector/report?platform=all")
        groups = data.get("groups") or []
        return (
            data.get("schema_version") == 2
            and data.get("columns") == []
            and [g["platform"] for g in groups] == ["fanqie", "migu", "tencent", "qishui"]
            and all(g["columns"][0] == "平台" and len(g["field_meta"]) == len(g["columns"])
                    for g in groups)
            and len(data.get("notices") or []) > 0
        )

    checks = [
        ("health", lambda: get("/api/health")["ok"] is True),
        ("settings", lambda: "modules" in get("/api/settings")),
        ("platforms", lambda: "platforms" in get("/api/collector/platforms")),
        ("report", lambda: "rows" in get("/api/collector/report") and grouped_report_ok()),
        ("folders", lambda: "folders" in get("/api/uploader/folders")),
        ("overview", lambda: "collector" in get("/api/dashboard/overview")),
        ("trend", lambda: "points" in get("/api/dashboard/trend")),
        ("playback", lambda: len(get("/api/dashboard/playback")["cards"]) == 4),
        ("library-days", lambda: len(get("/api/library/days")["days"]) > 0),
        ("music-search", lambda: "files" in get("/api/library/search-music?q=%E6%89%87%E5%AD%90&limit=3")),
        ("uploader-songs", lambda: "songs" in post("/api/uploader/list", {})),
        ("uploader-pause", lambda: "paused" in get("/api/uploader/pause")),
        ("uploader-close", lambda: post("/api/uploader/close", {})["ok"] is True),
        ("jobs", lambda: "jobs" in get("/api/jobs")),
        ("creator-options", lambda: len(get("/api/creator/options")["models"]) > 0),
        ("creator-daily", lambda: len(get("/api/creator/daily-tracks")["tracks"]) >= 40),
        ("creator-status", lambda: "qishui" in get("/api/creator/status")),
        ("creator-batches", lambda: isinstance(get("/api/creator/batches")["batches"], list)),
    ]
    passed = 0
    for name, fn in checks:
        try:
            ok = fn()
        except Exception as e:
            ok = False
            print(f"  {name}: ERROR {e}")
        print(f"{'OK ' if ok else 'FAIL'} {name}")
        passed += 1 if ok else 0

    # 异步任务链路：采集 list（只读，验证任务调度+日志）
    try:
        jid = post("/api/collector/fetch", {"platform": "fanqie"})["job_id"]
        job = wait_job(jid)
        ok = job["status"] == "succeeded" and len(job["logs"]) > 0
        print(f"{'OK ' if ok else 'FAIL'} async-job (status={job['status']}, logs={len(job['logs'])})")
        passed += 1 if ok else 0
    except Exception as e:
        print(f"FAIL async-job: {e}")

    # 删除已完成任务（验证内存与持久化双清）
    try:
        deleted = delete(f"/api/jobs/{jid}")["ok"]
        gone = "error" in get(f"/api/jobs/{jid}")
        ok = deleted and gone
        print(f"{'OK ' if ok else 'FAIL'} delete-job (deleted={deleted}, gone={gone})")
        passed += 1 if ok else 0
    except Exception as e:
        print(f"FAIL delete-job: {e}")

    total = len(checks) + 2
    print(f"\n集成测试：{passed}/{total} 通过")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
