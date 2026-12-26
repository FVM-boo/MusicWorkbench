# -*- coding: utf-8 -*-
"""上传挂起/继续端到端验证（需工作台服务运行）。

用法：WB_BASE=http://127.0.0.1:8904 python tests/smoke_pause.py
"""
from __future__ import annotations

import json
import os
import time
import urllib.request

BASE = os.environ.get("WB_BASE", "http://127.0.0.1:8899")


def get(path: str) -> dict:
    with urllib.request.urlopen(BASE + path, timeout=15) as r:
        return json.loads(r.read())


def post(path: str, body: dict) -> dict:
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read())


def wait_for(predicate, timeout=240, interval=1.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(interval)
    raise TimeoutError("等待超时")


def main() -> None:
    assert post("/api/uploader/pause", {"paused": False})["paused"] is False
    job_id = post("/api/uploader/upload", {"test": 3})["job_id"]
    print("任务已启动:", job_id)

    # 立即挂起：脚本会在当前歌曲边界等待，不终止进程
    assert post("/api/uploader/pause", {"paused": True})["paused"] is True
    print("已发送挂起指令")

    def paused_in_logs():
        job = get(f"/api/jobs/{job_id}")
        logs = job.get("logs", [])
        if any("=== 已挂起，等待继续 ===" in line for line in logs):
            return job
        return None

    job = wait_for(paused_in_logs, timeout=120)
    print("日志确认已挂起, status =", job["status"])
    assert job["status"] == "running", "挂起不应终止任务进程"

    # 保持挂起 3 秒，确认进程仍存活、状态未变
    time.sleep(3)
    still = get(f"/api/jobs/{job_id}")
    assert still["status"] == "running", still["status"]
    assert get("/api/uploader/pause")["paused"] is True
    print("挂起期间任务保持 running，旗标为 true")

    # 继续
    assert post("/api/uploader/pause", {"paused": False})["paused"] is False
    print("已发送继续指令")

    def all_songs_filled():
        job = get(f"/api/jobs/{job_id}")
        logs = job.get("logs", [])
        if any("=== 上传填写全部完成 ===" in line for line in logs):
            return job
        return None

    final = wait_for(all_songs_filled, timeout=300)
    logs = final.get("logs", [])
    assert any("=== 已挂起，等待继续 ===" in line for line in logs), "缺少挂起日志"
    assert any("=== 已继续上传 ===" in line for line in logs), "缺少继续日志"
    assert any("=== 上传填写全部完成 ===" in line for line in logs), "缺少填写完成标记"
    done = [line for line in logs if "=== 歌曲 " in line and "填写完成" in line]
    assert len(done) == 3, f"期望完成 3 首，实际 {len(done)}"
    # 填完后工作台应提前终结任务（浏览器仍开着供人工核对），以便自动弹出窗口
    final = wait_for(lambda: get(f"/api/jobs/{job_id}") if get(f"/api/jobs/{job_id}").get("status") == "succeeded" else None, timeout=20)
    assert final.get("result", {}).get("fill_done") is True, "提前终结结果缺少 fill_done 标记"
    print("继续后已完成:", len(done), "首，任务提前终结为 succeeded，日志行数:", len(logs))
    # 关闭仍保持打开的上传浏览器进程
    closed = post("/api/uploader/close", {})
    assert closed["ok"] is True
    assert post("/api/uploader/pause", {"paused": False})["paused"] is False
    print("PASS: 挂起不终止进程，继续后从断点完成，填完提前终结并弹窗")


if __name__ == "__main__":
    main()
