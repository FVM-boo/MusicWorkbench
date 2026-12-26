# -*- coding: utf-8 -*-
"""API 冒烟测试：直接 ASGI 调用，不依赖 httpx/TestClient。"""
from __future__ import annotations

import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "src"))

from music_workbench.api.app import create_app  # noqa: E402


async def call(app, method: str, path: str, body: dict | None = None):
    """构造最小 ASGI scope 直接调用 app（支持 query_string）。"""
    route_path, _, query = path.partition("?")
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": route_path,
        "raw_path": route_path.encode(),
        "query_string": query.encode(),
        "headers": [(b"host", b"testserver")],
        "client": ("127.0.0.1", 12345),
        "server": ("testserver", 80),
        "root_path": "",
    }
    messages = []
    received = False

    async def receive():
        nonlocal received
        if not received and body is not None:
            received = True
            return {"type": "http.request", "body": json.dumps(body).encode(), "more_body": False}
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        messages.append(message)

    await app(scope, receive, send)
    status = next((m["status"] for m in messages if m["type"] == "http.response.start"), 0)
    chunks = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    try:
        data = json.loads(chunks)
    except (json.JSONDecodeError, UnicodeDecodeError):
        data = chunks.decode("utf-8", errors="replace")
    return status, data


async def main() -> int:
    app = create_app()
    checks = [
        ("GET", "/api/health", None),
        ("GET", "/api/accounts", None),
        ("GET", "/api/settings", None),
        ("GET", "/api/collector/platforms", None),
        ("GET", "/api/collector/report", None),
        ("GET", "/api/uploader/folders", None),
        ("GET", "/api/uploader/pause", None),
        ("POST", "/api/uploader/close", {}),
        ("DELETE", "/api/jobs/nonexistent", None),
        ("GET", "/api/dashboard/overview", None),
        ("GET", "/api/dashboard/trend", None),
        ("GET", "/api/dashboard/playback", None),
        ("GET", "/api/dashboard/works-status", None),
        ("GET", "/api/library/days", None),
        ("GET", "/api/library/search-music?q=%E6%89%87%E5%AD%90&limit=3", None),
        ("GET", "/api/daily-tracks", None),
        ("GET", "/api/creator/options", None),
        ("GET", "/api/creator/daily-tracks", None),
        ("GET", "/api/creator/settings", None),
        ("GET", "/api/creator/batches", None),
        ("GET", "/api/jobs", None),
    ]
    failed = 0
    for method, path, body in checks:
        status, data = await call(app, method, path, body)
        ok = status == 200
        if ok and path == "/api/collector/report":
            st, grouped = await call(app, "GET", "/api/collector/report?platform=all")
            ok = (
                st == 200
                and grouped.get("schema_version") == 2
                and grouped.get("columns") == []
                and [g["platform"] for g in grouped.get("groups", [])]
                == ["fanqie", "migu", "tencent", "qishui"]
                and all(g["columns"][0] == "平台" and len(g["field_meta"]) == len(g["columns"])
                        for g in grouped.get("groups", []))
                and bool(grouped.get("notices"))
            )
        if not ok:
            failed += 1
        preview = str(data)[:120]
        print(f"{'OK ' if ok else 'FAIL'} {status} {method} {path} -> {preview}")
        if path == "/api/jobs" and isinstance(data, dict) and data.get("jobs"):
            log_path = f"/api/jobs/{data['jobs'][0]['id']}/log"
            st, ld = await call(app, "GET", log_path)
            ok = st == 200 and isinstance(ld, dict) and "lines" in ld
            if not ok:
                failed += 1
            print(f"{'OK ' if ok else 'FAIL'} {st} GET {log_path} -> {str(ld)[:120]}")
    print(f"\n结果：{len(checks) - failed}/{len(checks)} 通过")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
