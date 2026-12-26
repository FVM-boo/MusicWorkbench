# -*- coding: utf-8 -*-
"""FastAPI 应用工厂：仅绑定 127.0.0.1，统一挂载所有路由与静态前端。"""
from __future__ import annotations

import os

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from ..config import APP_DISPLAY_NAME, APP_VERSION, AppPaths, load_settings
from ..core import bus, library_ops, manager
from ..modules.creator import worker as creator_worker
from ..modules.creator.service import CreatorService
from ..modules.uploader import adapter as uploader_adapter
from .routes import accounts, creator, daily_tracks, dashboard, modules, music_search, system


def create_app(root: str | None = None) -> FastAPI:
    # 业务根唯一来源：显式参数 > 环境变量 > 用户配置 settings.root > 探测；
    # 打包版从 release 目录启动时也必须回到用户选定的唯一业务根。
    settings = load_settings()
    paths = AppPaths(root, saved=settings.root)
    paths.ensure_writable_dirs()
    # 日志总线落盘到工作台 logs/
    bus.log_dir = paths.logs()
    # 任务历史落盘，重启后仍可在任务中心查看
    manager.set_persist_path(os.path.join(paths.logs(), "jobs.jsonl"))
    # 启动时清理上次异常退出残留的挂起旗标
    uploader_adapter.set_paused(paths, False)

    app = FastAPI(title=f"{APP_DISPLAY_NAME} API", version=APP_VERSION)
    app.state.paths = paths
    # 创作模块服务：批次持久化 + 后台队列调度
    creator_service = CreatorService(paths)
    creator_service.start()
    app.state.creator = creator_service

    @app.on_event("shutdown")
    def _shutdown_creator() -> None:
        try:
            creator_service.stop()
        except Exception:
            pass

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # 统一业务异常 -> 4xx，前端直接展示 detail
    @app.exception_handler(ValueError)
    async def value_error_handler(_request: Request, exc: ValueError):
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.exception_handler(FileNotFoundError)
    async def not_found_handler(_request: Request, exc: FileNotFoundError):
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    app.include_router(system.router)
    app.include_router(accounts.router)
    app.include_router(modules.router)
    app.include_router(dashboard.router)
    app.include_router(daily_tracks.router)
    app.include_router(music_search.router)
    app.include_router(creator.router)

    def _serve_media(root: str, rel_path: str) -> FileResponse:
        """按当前业务根动态提供只读媒体文件，保持 /media/<date>/... URL 形式。"""
        base = os.path.abspath(root)
        target = os.path.abspath(os.path.join(base, rel_path))
        if target != base and not target.startswith(base + os.sep):
            raise HTTPException(status_code=403, detail="文件路径超出允许范围")
        if not os.path.isfile(target):
            raise HTTPException(status_code=404, detail="文件不存在")
        return FileResponse(target)

    # 成品媒体动态路由：改根后立即生效，不再依赖启动时静态挂载的目录
    @app.api_route("/media/{file_path:path}", methods=["GET", "HEAD"], name="media")
    def media_file(request: Request, file_path: str):
        return _serve_media(library_ops.exports_root(request.app.state.paths), file_path)

    @app.api_route("/creator-media/{file_path:path}", methods=["GET", "HEAD"], name="creator-media")
    def creator_media_file(request: Request, file_path: str):
        return _serve_media(creator_worker.exports_dir(request.app.state.paths.root), file_path)

    dist = paths.web_dist()
    if dist:
        app.mount("/", StaticFiles(directory=dist, html=True), name="web")
    else:
        @app.get("/")
        def no_frontend():
            return {
                "ok": True,
                "message": "后端已启动，未找到前端构建产物（web/dist）。开发模式请用 Vite。",
            }

    return app
