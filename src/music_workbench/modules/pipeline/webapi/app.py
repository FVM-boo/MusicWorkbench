# -*- coding: utf-8 -*-
"""妙响工作台 FastAPI 应用（仅本机）。

路由全部位于 ``/api``；``/media`` 只读挂载 exports 成品目录；
生产环境若存在前端构建产物 ``workbench/dist``，则挂载为静态站点。
"""
from __future__ import annotations

import os
import sys

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from ..config import exports_dir
from . import batches, services, settings


# --------------------------------------------------------------------------- #
# 请求模型
# --------------------------------------------------------------------------- #
class ExpectedIn(BaseModel):
    expected: int | None = 50
    strict: bool = False


class PrepareIn(BaseModel):
    date: str
    seq: int
    track: str
    allow_placeholder: bool = False


class ArchiveIn(BaseModel):
    date: str
    seq: int
    track: str = "T01"
    raw: str | None = None
    sid: str = ""
    name: str = ""
    overwrite: bool = False
    allow_seq_gap: bool = False
    allow_dup_name: bool = False
    confirm_new_date: bool = False
    confirm: bool = False
    confirm_overwrite: bool = False


class VerifyIn(BaseModel):
    date: str
    expected: int
    history_total: int = 0


class StatsIn(BaseModel):
    mode: str = "all"
    threshold: int = 20


class BridgeIn(BaseModel):
    date: str | None = None
    seq: int | None = None
    dir: str | None = None
    port: int = 8801


class OpenIn(BaseModel):
    target: str = "root"
    date: str | None = None
    seq: int | None = None
    select: bool = False


class RootIn(BaseModel):
    root: str


def _web_dist_dir(root: str) -> str | None:
    env_dir = os.environ.get("MIAOXIANG_WEB_DIST")
    if env_dir and os.path.isdir(env_dir):
        return env_dir

    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        packaged = os.path.join(meipass, "web")
        if os.path.isdir(packaged):
            return packaged

    # 源码/部署布局：<root>/workbench/dist
    candidate = os.path.join(root, "workbench", "dist")
    if os.path.isdir(candidate):
        return candidate
    return None


def create_app(root: str | None = None) -> FastAPI:
    initial_root = settings.resolve_root(root)

    app = FastAPI(title="妙响工作台 API", version="1.0.0")
    app.state.root = initial_root

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def current_root(request: Request) -> str:
        return request.app.state.root

    # ---- 统一业务异常为 4xx，前端直接展示 detail ----
    @app.exception_handler(ValueError)
    async def value_error_handler(_request: Request, exc: ValueError):
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.exception_handler(PermissionError)
    async def permission_error_handler(_request: Request, exc: PermissionError):
        return JSONResponse(status_code=403, content={"detail": str(exc)})

    @app.exception_handler(FileNotFoundError)
    async def not_found_handler(_request: Request, exc: FileNotFoundError):
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(RuntimeError)
    async def runtime_error_handler(_request: Request, exc: RuntimeError):
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    # ---- 健康检查 / 根目录 ----
    @app.get("/api/health")
    def health(request: Request):
        root = current_root(request)
        return {
            "ok": True,
            "root": root,
            "valid": settings.valid_root(root),
            "pid": os.getpid(),
        }

    @app.get("/api/root")
    def get_root(request: Request):
        root = current_root(request)
        return {"root": root, "valid": settings.valid_root(root)}

    @app.put("/api/root")
    def put_root(request: Request, body: RootIn):
        result = services.set_root(body.root)
        request.app.state.root = result["root"]
        return result

    # ---- 总览 / 每日模板 ----
    @app.get("/api/overview")
    def overview(request: Request):
        return services.get_overview(current_root(request))

    @app.get("/api/daily")
    def daily(request: Request, expected: int | None = None):
        return services.get_daily(current_root(request), expected)

    @app.post("/api/daily/check")
    def daily_check(request: Request, body: ExpectedIn):
        return services.run_daily_check(
            current_root(request), body.expected, body.strict
        )

    # ---- 生成前 / 归档 / 终检 / 统计 ----
    @app.post("/api/prepare")
    def prepare(request: Request, body: PrepareIn):
        return services.run_prepare(current_root(request), body.model_dump())

    @app.post("/api/archive/plan")
    def archive_plan(request: Request, body: ArchiveIn):
        return services.plan_archive(current_root(request), body.model_dump())

    @app.post("/api/archive/apply")
    def archive_apply(request: Request, body: ArchiveIn):
        return services.apply_archive(current_root(request), body.model_dump())

    @app.post("/api/verify")
    def verify(request: Request, body: VerifyIn):
        return services.run_verify(current_root(request), body.model_dump())

    @app.post("/api/stats")
    def stats(request: Request, body: StatsIn):
        return services.run_stats(current_root(request), body.model_dump())

    # ---- 作品库 / 原始采集 ----
    @app.get("/api/exports")
    def exports(request: Request):
        return services.list_exports(current_root(request))

    @app.get("/api/exports/{date}")
    def export_detail(request: Request, date: str):
        return services.export_detail(current_root(request), date)

    @app.get("/api/raw/{date}")
    def raw_list(request: Request, date: str):
        return services.list_raw(current_root(request), date)

    # ---- bridge 服务 ----
    @app.get("/api/bridges")
    def bridges():
        return services.bridge_list()

    @app.post("/api/bridges/start")
    def bridge_start(request: Request, body: BridgeIn):
        return services.bridge_start(current_root(request), body.model_dump())

    @app.delete("/api/bridges/{port}")
    def bridge_stop(port: int):
        return services.bridge_stop(port)

    # ---- 批量生产编排（计划 / 文件状态 / 批量 prepare / 批量预检）----
    app.include_router(batches.router)
    app.include_router(batches.jobs_router)

    # ---- 外部程序 / 浏览器 ----
    @app.post("/api/open-path")
    def open_path(request: Request, body: OpenIn):
        return services.open_external(current_root(request), body.model_dump())

    @app.post("/api/open-miaoxiang")
    def open_miaoxiang():
        return services.open_miaoxiang()

    # ---- 成品媒体只读静态目录 ----
    media_dir = exports_dir(initial_root)
    if os.path.isdir(media_dir):
        app.mount(
            "/media",
            StaticFiles(directory=media_dir),
            name="media",
        )

    # ---- 前端构建产物（最后挂载，避免吞掉 /api）----
    dist_dir = _web_dist_dir(initial_root)
    if dist_dir:
        app.mount(
            "/",
            StaticFiles(directory=dist_dir, html=True),
            name="workbench",
        )
    else:

        @app.get("/")
        def no_frontend():
            return JSONResponse(
                {
                    "ok": True,
                    "message": "后端已启动，但未找到 workbench/dist 前端构建产物；"
                    "开发模式请运行 npm run dev。",
                }
            )

    return app
