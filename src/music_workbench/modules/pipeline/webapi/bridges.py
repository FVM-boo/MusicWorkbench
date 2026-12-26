# -*- coding: utf-8 -*-
"""多端口本地 bridge 的线程化托管（8801-8804 并行采集）。"""
from __future__ import annotations

import collections
import os
import threading
import time

from ..bridge import build_server


class BridgeManager:
    def __init__(self, max_logs: int = 800):
        self._servers: dict[int, dict] = {}
        self._lock = threading.Lock()
        self.max_logs = max_logs

    def start(self, directory: str, port: int) -> dict:
        port = int(port)
        directory = os.path.abspath(directory)
        if not os.path.isdir(directory):
            # build_server 会创建目录；这里仅规范化，不阻断新 seq 目录。
            pass

        with self._lock:
            if port in self._servers:
                raise RuntimeError(f"端口 {port} 已有 bridge 在运行")

            logs: collections.deque[str] = collections.deque(maxlen=self.max_logs)

            def sink(line: str) -> None:
                logs.append(line)

            httpd, log_fn = build_server(directory, port, sink)
            thread = threading.Thread(
                target=httpd.serve_forever,
                name=f"miaoxiang-bridge-{port}",
                daemon=True,
            )
            thread.start()
            log_fn(f"bridge started dir={directory}")

            self._servers[port] = {
                "httpd": httpd,
                "thread": thread,
                "dir": directory,
                "logs": logs,
                "started_at": time.time(),
            }
            return self.info(port)  # type: ignore[return-value]

    def stop(self, port: int) -> bool:
        port = int(port)
        with self._lock:
            item = self._servers.pop(port, None)
        if item is None:
            return False
        try:
            item["httpd"].shutdown()
            item["httpd"].server_close()
        finally:
            item["thread"].join(timeout=3)
        return True

    def info(self, port: int) -> dict | None:
        item = self._servers.get(int(port))
        if item is None:
            return None
        thread: threading.Thread = item["thread"]
        return {
            "port": int(port),
            "dir": item["dir"],
            "started_at": item["started_at"],
            "running": thread.is_alive(),
            "logs": list(item["logs"]),
        }

    def list(self) -> list[dict]:
        return [self.info(port) for port in sorted(self._servers)]  # type: ignore[list-item]

    def stop_all(self) -> None:
        for port in list(self._servers):
            self.stop(port)
