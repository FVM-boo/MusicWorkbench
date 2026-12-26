# -*- coding: utf-8 -*-
"""API 请求模型：统一入口参数校验，防止非法输入进入子进程。"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class RootIn(BaseModel):
    root: str = Field(..., min_length=1)


class ModuleSettingIn(BaseModel):
    enabled: bool = True
    data_root: str = ""


class SettingsIn(BaseModel):
    root: str | None = None
    api_port: int | None = Field(None, ge=1, le=65535)
    bridge_port: int | None = Field(None, ge=1, le=65535)
    cookie_file: str | None = None
    exports_root: str | None = None
    theme: str | None = Field(None, pattern=r"^(day|night)$")
    modules: dict[str, ModuleSettingIn] | None = None
    pace: dict[str, float] | None = None


class CollectorFetchIn(BaseModel):
    platform: str = Field("all", pattern=r"^[A-Za-z0-9_-]{1,40}$")
    user: str = Field("", max_length=60)


class CollectorLoginIn(BaseModel):
    platform: str = Field("fanqie", pattern=r"^[A-Za-z0-9_-]{1,40}$")


class PipelineRunIn(BaseModel):
    command: Literal["prepare", "archive", "verify", "stats", "ngram", "bridge", "daily"]
    args: list[str] = Field(default_factory=list, max_length=50)


class UploaderInspectIn(BaseModel):
    platform: str = Field("fanqie", pattern=r"^[A-Za-z0-9_-]{1,40}$")
    folder: str = Field(..., max_length=500)


class UploaderListIn(BaseModel):
    platform: str = Field("fanqie", pattern=r"^[A-Za-z0-9_-]{1,40}$")
    folder: str | None = None
    start: int | None = Field(None, ge=1)
    count: int | None = Field(None, ge=1)
    test: int | None = Field(None, ge=1)


class UploaderUploadIn(BaseModel):
    platform: str = Field("fanqie", pattern=r"^[A-Za-z0-9_-]{1,40}$")
    folder: str | None = None
    start: int | None = Field(None, ge=1)
    count: int | None = Field(None, ge=1)
    test: int | None = Field(None, ge=1)
    range: str | None = Field(None, pattern=r"^\s*\d+\s*-\s*\d+\s*$")
    next_step: bool = False
    confirm: bool = False  # 二次确认：提交（点下一步）需显式确认


class UploaderLoginIn(BaseModel):
    platform: str = Field("fanqie", pattern=r"^[A-Za-z0-9_-]{1,40}$")
    switch: bool = False


class TencentUploadConfigIn(BaseModel):
    album_name: str = Field("", max_length=80)
    album_type: str = Field("EP/Single", max_length=40)
    album_genre: str = Field("流行", max_length=40)
    album_language: str = Field("auto", max_length=20)
    song_language: str = Field("auto", max_length=20)
    song_genre: str = Field("流行", max_length=40)
    song_version: str = Field("完整版", max_length=40)
    ai_music: bool = True
    ai_tool: str = Field("汽水妙响", max_length=60)
    delete_sensitive: bool = True
    test_count: int = Field(0, ge=0, le=200)
