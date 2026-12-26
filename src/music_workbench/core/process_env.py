# -*- coding: utf-8 -*-
"""子进程干净环境构造：隔离宿主 IDE / 沙箱注入变量，避免子进程异常退出。

某些宿主（例如 WorkBuddy 桌面端沙箱）启动工作台 EXE 时会向进程环境注入
``LSBOX_*``、``SANDBOX_*``、``CODEBUDDY_*``、``WORKBUDDY_*`` 以及指向宿主 shim
的 ``PYTHONPATH`` / ``NODE_OPTIONS`` 等变量。工作台后续用便携 Python / Node
派生任意子进程时，这些变量会导致子进程零输出直接退出（Windows 退出码 5），
甚至令便携 Python 进入非预期初始化路径。

本模块提供统一的 ``child_env``，所有子进程启动点均从干净环境出发，再合并
业务显式注入的变量（如 ``MW_PIPELINE_ROOT``、``PYTHONUTF8``、``UPLOADER_HOME``）。
"""
from __future__ import annotations

import os
from typing import Mapping

# 明确排除的宿主 / 沙箱 / IDE 注入变量前缀（大小写敏感，与环境实际命名一致）
_DROP_PREFIXES = (
    "LSBOX_",
    "SANDBOX_",
    "WORKBUDDY_",
    "CODEBUDDY_",
    "GENIE_",
    "CLAUDE_",
    "WBNET_",
    "EDITOR_SDK_",
    "AI_DOC_",
    "TENCENT_DOCX_",
    "TENCENT_DOCS_ENGINE_",
    "TENCENT_DOCS_LOCAL_",
    "PLAYWRIGHT_MCP_",
    "AGENT_BROWSER_",
    "BROWSER_USE_",
    "CBC_ENABLE_",
    "_PYI_",
)

# 明确排除的单变量：干扰便携 Python 初始化或宿主 shell/node 钩子
_DROP_NAMES = frozenset({
    "PYTHONHOME",
    "PYTHONPATH",
    "PYTHONSTARTUP",
    "PYTHONINSPECT",
    "PYTHONUSERBASE",
    "PYTHONEXECUTABLE",
    "NODE_OPTIONS",
    "NODE_EXTRA_CA_CERTS",
    "ELECTRON_RUN_AS_NODE",
    "BASH_ENV",
    "BAGGAGE",
    "TRACEPARENT",
    "IN_DOCKER",
    "CBC_ENABLE_FUNCTION_HOOKS",
})

def _is_host_injected(name: str) -> bool:
    """按变量名判断是否为宿主 IDE / 沙箱注入。

    仅按名称过滤，绝不因变量值含宿主路径而误删 ``PATH`` 等系统必需变量
    （宿主常在 PATH 中插入自身 shim 目录）。
    """
    return name in _DROP_NAMES or name.startswith(_DROP_PREFIXES)


def child_env(extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """返回用于派生业务子进程的干净环境副本。

    保留系统运行与业务协作变量（``PATH``、``SYSTEMROOT``、``APPDATA``、
    ``TEMP``/``TMP``、``USERPROFILE``、``MW_*``、``UPLOADER_*`` 等），
    剔除宿主 / 沙箱 IPC 及解释器初始化劫持变量，最后合并 ``extra``。

    Args:
        extra: 业务显式注入的环境变量；其键不会被清洗（由调用方负责正确性）。

    Returns:
        可直接传给 ``subprocess.Popen`` / ``run`` / ``create_subprocess_exec`` 的字典。
    """
    env = {
        k: v for k, v in os.environ.items()
        if not _is_host_injected(k)
    }
    if extra:
        env.update(extra)
    return env
