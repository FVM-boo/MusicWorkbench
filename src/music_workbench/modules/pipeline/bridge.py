# -*- coding: utf-8 -*-
"""单首/单批本地桥接服务（参数化目录）。

GET  /<file>            读取 --dir 内静态文件（如 23.txt），供妙响页面 fetch 发送稿
POST /save/<name>.json  接收浏览器回传的 JSON（asset / 播放地址等）原子落盘到 --dir

带 CORS 与 Private Network Access 头，仅绑定 127.0.0.1。

用法：
  music-auto bridge --dir "D:\\...\\data\\raw\\2026-12-18\\seq_23" --port 8801
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote

from .config import DEFAULT_BRIDGE_PORT

SAFE_NAME = re.compile(r"^[A-Za-z0-9_\-\u4e00-\u9fff.]+\.(json|txt)$")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="本地取稿/回传桥接服务")
    parser.add_argument("--dir", required=True, help="当首原始采集目录")
    parser.add_argument("--port", type=int, default=DEFAULT_BRIDGE_PORT)
    return parser


def build_server(serve_dir: str, port: int, log_sink=None):
    """构造绑定 127.0.0.1 的桥接 HTTP 服务（尚未开始服务）。

    返回 ``(httpd, log)``，既可由 CLI ``main`` 直接 ``serve_forever``，
    也可由桌面工作台放到后台线程并在停止时 ``shutdown()``。
    ``log_sink`` 为可选的单行日志回调（如推送到前端）。
    """
    serve_dir = os.path.abspath(serve_dir)
    os.makedirs(serve_dir, exist_ok=True)

    def log(message: str) -> None:
        line = f"[{datetime.datetime.now():%H:%M:%S}] {message}"
        if log_sink is not None:
            try:
                log_sink(line)
            except Exception:  # noqa: BLE001 - 日志回调失败不影响桥接
                pass
        else:
            print(line, flush=True)

    class Handler(BaseHTTPRequestHandler):
        def _cors(self) -> None:
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "*")
            self.send_header("Access-Control-Allow-Private-Network", "true")

        def do_OPTIONS(self) -> None:  # noqa: N802 - http.server 命名
            self.send_response(204)
            self._cors()
            self.end_headers()

        def do_GET(self) -> None:  # noqa: N802
            rel = unquote(self.path.lstrip("/").split("?")[0])
            if (
                not rel
                or "/" in rel
                or "\\" in rel
                or ".." in rel
                or not SAFE_NAME.fullmatch(rel)
            ):
                self.send_response(403)
                self._cors()
                self.end_headers()
                return
            file_path = os.path.join(serve_dir, rel)
            if not os.path.isfile(file_path):
                self.send_response(404)
                self._cors()
                self.end_headers()
                self.wfile.write(b"not found")
                return
            with open(file_path, "rb") as handle:
                data = handle.read()
            self.send_response(200)
            self._cors()
            if file_path.endswith(".txt"):
                content_type = "text/plain; charset=utf-8"
            else:
                content_type = "application/json; charset=utf-8"
            self.send_header("Content-Type", content_type)
            self.end_headers()
            self.wfile.write(data)
            log(f"GET {rel} {len(data)}B")

        def do_POST(self) -> None:  # noqa: N802
            try:
                name = unquote(self.path.lstrip("/").split("?")[0])
                if name.startswith("save/"):
                    name = name[5:]
                if not SAFE_NAME.fullmatch(name):
                    self.send_response(403)
                    self._cors()
                    self.end_headers()
                    self.wfile.write(b"forbidden name")
                    return

                length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(length)
                json.loads(body.decode("utf-8"))  # 必须是合法 JSON

                file_path = os.path.join(serve_dir, name)
                tmp_path = file_path + ".part"
                with open(tmp_path, "wb") as handle:
                    handle.write(body)
                os.replace(tmp_path, file_path)

                self.send_response(200)
                self._cors()
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.end_headers()
                self.wfile.write(
                    json.dumps(
                        {"ok": True, "name": name, "bytes": len(body)}
                    ).encode("utf-8")
                )
                log(f"POST {name} {len(body)}B")
            except Exception as exc:  # noqa: BLE001 - 本地服务需把错误回传页面
                self.send_response(500)
                self._cors()
                self.end_headers()
                self.wfile.write(("err: " + repr(exc)).encode("utf-8"))
                log("ERROR " + repr(exc))

        def log_message(self, *args) -> None:  # 静默默认访问日志
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    return httpd, log


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    httpd, log = build_server(args.dir, args.port)
    log(f"bridge on http://127.0.0.1:{args.port} dir={os.path.abspath(args.dir)}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
