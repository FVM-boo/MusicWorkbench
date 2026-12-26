# -*- coding: utf-8 -*-
"""开发态启动：python -m music_automation.webapi [--port 8899]"""
from __future__ import annotations

import argparse

import uvicorn

from .app import create_app
from .settings import resolve_root


def main() -> int:
    parser = argparse.ArgumentParser(description="妙响工作台本地 API 服务")
    parser.add_argument("--root", default=None)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8899)
    args = parser.parse_args()

    root = resolve_root(args.root)
    app = create_app(root)
    print(f"妙响工作台 API: http://{args.host}:{args.port}  root={root}")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
