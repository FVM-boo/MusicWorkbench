# -*- coding: utf-8 -*-
"""跨命令复用的纯函数：歌名/词元、时长与摘要、媒体校验、原子 IO。

注意：三处歌词清洗（归档去噪、词频去标签、ngram 切句）口径不同，本模块
**不合并**它们，避免改变历史词频/查重统计结果；这里只放完全一致的基础能力。
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.request
from urllib.error import HTTPError


# ---------------- 文本 / 命名 ----------------
def is_chinese(text: str | None) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", text or ""))


def aux_stem(name: str) -> str:
    """封面/歌词文件名词干：中文原样，英文空格转下划线。"""
    return name if is_chinese(name) else name.replace(" ", "_")


def chinese_chars(text: str | None) -> str:
    return "".join(re.findall(r"[\u4e00-\u9fff]", text or ""))


def en_tokens(text: str | None) -> list[str]:
    return re.findall(r"[a-z0-9']+", (text or "").lower())


def format_duration(ms) -> str:
    try:
        ms = int(ms or 0)
    except (TypeError, ValueError):
        ms = 0
    return f"{ms // 60000:02d}:{(ms % 60000) // 1000:02d}"


def sanitize_title(name: str | None) -> tuple[str, bool]:
    """净化为可作文件名且符合命名工艺的歌名；返回 (新名, 是否改动)。

    - 始终去除 Windows 非法字符与控制字符。
    - 含中文：中文名不带空格/标点，仅保留汉字、字母、数字。
    - 纯英文：允许词间空格，其余符号统一转空格（封面/歌词再由 aux_stem 转下划线）。
    """
    raw = (name or "").strip()
    text = re.sub(r'[\\/:*?"<>|\r\n\t]', "", raw)
    if is_chinese(text):
        text = re.sub(
            r"[\s，。！？、,.!?；;：:~～\"'“”‘’（）()\[\]【】_\-—…·#&]+",
            "",
            text,
        )
    else:
        text = re.sub(r"[^A-Za-z0-9 ]+", " ", text)
        text = re.sub(r"\s+", " ", text).strip()
    text = text.strip().rstrip(".")
    return (text or "未命名"), (text != raw)


def first_sentence(summary: str | None) -> str:
    """压缩空白并取首句；中文按中文句读，英文在「字母/数字 + . 空白」处切分。"""
    collapsed = re.sub(r"\s+", " ", summary or "").strip()
    if not collapsed:
        return ""
    first = re.split(r"[。！？!?]", collapsed, maxsplit=1)[0].strip()
    if first == collapsed:
        first = re.split(r"(?<=[A-Za-z0-9])\.\s+", collapsed, maxsplit=1)[0].strip()
    return (first + "。") if first else ""


# ---------------- 媒体校验 ----------------
def http_get(
    url: str,
    timeout: int = 120,
    retries: int = 3,
    backoff: float = 1.5,
) -> bytes:
    """下载 URL 全部字节；对瞬时网络错误与可重试状态码做有限指数退避。

    4xx（除 408/429）属于请求本身错误，不重试直接抛出。成功路径仍一次性
    返回 bytes，调用方的文件头/体积校验与原子写盘顺序保持不变。
    """
    retry_status = {408, 429, 500, 502, 503, 504}
    last_exc: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            request = urllib.request.Request(
                url, headers={"User-Agent": "Mozilla/5.0"}
            )
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read()
        except HTTPError as exc:
            last_exc = exc
            if exc.code not in retry_status or attempt == retries:
                raise
        except OSError as exc:
            # URLError / ConnectionResetError / socket.timeout 等均为 OSError 子类
            last_exc = exc
            if attempt == retries:
                raise
        time.sleep(backoff * (2 ** (attempt - 1)))
    if last_exc:
        raise last_exc
    raise RuntimeError("http_get 未知失败")


def is_mp3(data: bytes) -> bool:
    return data[:3] == b"ID3" or (
        len(data) >= 2 and data[0] == 0xFF and (data[1] & 0xE0) == 0xE0
    )


def image_info(data: bytes) -> tuple[int | None, int | None, str] | None:
    """返回 (宽, 高, 扩展名 jpeg/png)；无法识别返回 None。"""
    try:
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            width = int.from_bytes(data[16:20], "big")
            height = int.from_bytes(data[20:24], "big")
            return width, height, "png"
        if data[:2] == b"\xff\xd8":
            i = 2
            while i + 9 < len(data):
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3):
                    height = int.from_bytes(data[i + 5:i + 7], "big")
                    width = int.from_bytes(data[i + 7:i + 9], "big")
                    return width, height, "jpeg"
                if marker == 0xD9 or marker == 0xD8 or 0xD0 <= marker <= 0xD7:
                    i += 2
                    continue
                segment_len = int.from_bytes(data[i + 2:i + 4], "big")
                i += 2 + segment_len
    except Exception:
        return None
    return None


# ---------------- JSON / 原子写 ----------------
def load_json(path: str, default):
    if not os.path.isfile(path):
        return default
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def atomic_write_bytes(path: str, data: bytes) -> None:
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    tmp_path = path + ".tmp"
    with open(tmp_path, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp_path, path)


def atomic_write_text(path: str, text: str) -> None:
    atomic_write_bytes(path, text.encode("utf-8"))


def atomic_write_json(path: str, obj) -> None:
    atomic_write_bytes(
        path,
        json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8"),
    )
