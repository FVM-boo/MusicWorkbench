#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""开源脱敏干净版敏感信息自检工具（规则 S01–S07）。

仅依赖 Python 标准库。默认扫描工作树；传入 ``--include-history`` 时追加扫描
git 对象库中的全部历史 blob、annotated tag 注解消息，并执行 S06 四项治理检查。

规则
----
S01 图片与二进制附件（png/jpg/.../exe/dll/...）不得入库
S02 真实凭据、API Key、JWT、会话 Cookie 与明文密钥不得出现
S03 Cookie / 登录态 / 本地用户配置文件不得入库
S04 真实账号身份信息（昵称、UserID、ShortID）不得出现
S05 个人盘符与旧外部项目路径不得出现
S06 git 历史对象必须干净、提交数与格式合规、旧提交在 refs 图中不可达（--include-history）
S07 运行时数据目录与私有业务目录不得出现在干净树中

用法
----
    python scripts/check_sensitive.py
    python scripts/check_sensitive.py --root . --max-commits 3 --json --strict
    python scripts/check_sensitive.py --include-history
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable

SELF_PATH = "scripts/check_sensitive.py"
SELF_BEGIN = "# --- RULE LITERALS BEGIN (self-exempt) ---"
SELF_END = "# --- RULE LITERALS END (self-exempt) ---"

# 复用提交校验规则的单一正则源，避免规则漂移
sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_commits import validate_message  # noqa: E402

DEFAULT_MAX_COMMITS = 3
MAX_COMMITS_UPPER = 100
LEGACY_COMMIT_SHA = "4933735"

# --- RULE LITERALS BEGIN (self-exempt) ---
# 精确占位符白名单：命中时仅移除这些确切字面量，不做模糊豁免
PLACEHOLDERS = (
    "USER_ID_PLACEHOLDER",
    "SHORT_ID_PLACEHOLDER",
    "sk-PLACEHOLDER-KEY-EXAMPLE",
    "C:\\EXAMPLE_ROOT",
    "C:/EXAMPLE_ROOT",
    "<project-root>",
    "示例昵称",
)
# 已确认的个人身份字面量（S04 精确拦截）
FORBIDDEN_IDENTITY_LITERALS = (
    "招尸墓想",
    "2013903829611640",
    "4098357731",
)
# 个人盘符与旧外部项目路径（S05 拦截）
PERSONAL_PATH_PATTERNS = (
    r"(?i)[A-Za-z]:[\\/]MusicWorkbench\b",
    r"(?i)[A-Za-z]:[\\/]MusicAutomationProcess\b",
    r"(?i)[A-Za-z]:[\\/]DataCollectionScript\b",
    r"(?i)[A-Za-z]:[\\/]DJ批量生成\b",
    r"(?i)[A-Za-z]:[\\/]腾讯音乐人数据采集\b",
    r"(?i)[A-Za-z]:[\\/]番茄歌曲批量上传_便携版\b",
    r"(?i)[A-Za-z]:[\\/][12](?:[\\/]|$)",
    r"(?i)[A-Za-z]:[\\/]Users[\\/]",
)
# --- RULE LITERALS END (self-exempt) ---

BINARY_EXTS = frozenset({
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".bmp", ".svg",
    ".pdf", ".zip", ".7z", ".rar", ".exe", ".dll", ".pyd", ".so", ".dylib",
})

SENSITIVE_FILE_RE = re.compile(
    r"(?i)(^|/)(state\.json|cookies?[^/]*\.txt|cookie\.txt|"
    r"storage[-_]state\.json|login_status\.txt|edge-profile[^/]*|"
    r"auth\.json|\.env(\..*)?|settings\.json|\.sensitive-scan\.json)$"
)

PRIVATE_DIR_RE = re.compile(
    r"(?i)(^|/)(data|exports|release|build|logs|reports|runtime|"
    r"node_modules|\.venv|\.workbuddy|\.qa-reports|tests/\.sandbox_root)(/|$)"
)

KEEP_FILES = frozenset({
    "runtime/.gitkeep",
    "exports/.gitkeep",
    "logs/.gitkeep",
    "reports/.gitkeep",
    "config/settings.example.json",
})

CONTENT_RULES: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    ("S02", "疑似真实 API Key", re.compile(r"(?i)\bsk-[A-Za-z0-9]{16,}\b")),
    ("S02", "疑似 JWT 凭据", re.compile(
        r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")),
    ("S02", "疑似真实会话 Cookie", re.compile(
        r"(?i)\b(sessionid|sid_tt|msToken|passport_csrf_token|odin_tt)\s*=\s*[A-Za-z0-9_\-%]{20,}")),
    ("S02", "疑似明文密钥赋值", re.compile(
        r"(?i)\b(api[_-]?key|access[_-]?token|secret[_-]?key|password)\b"
        r"\s*[\"']?\s*[:=]\s*[\"']?[A-Za-z0-9_\-]{20,}")),
    ("S04", "疑似真实 UserID", re.compile(
        r"(?i)\bUserID\s*[\"']?\s*[:=]\s*[\"']?\d{10,}")),
    ("S04", "疑似真实 ShortID", re.compile(
        r"(?i)\bShortID\s*[\"']?\s*[:=]\s*[\"']?\d{8,}")),
    ("S04", "疑似真实昵称", re.compile(
        r"(?i)\bNickName\s*[\"']?\s*[:=]\s*[\"'][^\"']{2,}")),
)

COMPILED_PATH_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p) for p in PERSONAL_PATH_PATTERNS
)


@dataclass(frozen=True)
class Finding:
    """单条敏感信息命中记录。"""

    rule: str
    path: str
    line: int
    reason: str
    snippet: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def _posix(rel: str) -> str:
    return rel.replace("\\", "/")


def _strip_self_exempt(text: str, rel: str) -> str:
    """仅对检查器自身的规则字面量区块做精确豁免，其余文本照常扫描。"""
    if _posix(rel) != SELF_PATH:
        return text
    lines = text.splitlines()
    out: list[str] = []
    skipping = False
    for line in lines:
        if SELF_BEGIN in line:
            skipping = True
            out.append("")
            continue
        if SELF_END in line:
            skipping = False
            out.append("")
            continue
        out.append("" if skipping else line)
    return "\n".join(out)


def _remove_placeholders(text: str) -> str:
    for placeholder in PLACEHOLDERS:
        text = text.replace(placeholder, "")
    return text


def _snippet(line: str) -> str:
    return line.strip()[:160]


def check_path(rel: str) -> list[Finding]:
    """按路径执行 S01 / S03 / S07 规则。"""
    posix = _posix(rel)
    name = posix.rsplit("/", 1)[-1]
    findings: list[Finding] = []
    if name.startswith("."):
        pass
    if os.path.splitext(name)[1].lower() in BINARY_EXTS:
        findings.append(Finding("S01", posix, 0, "图片或二进制附件不得入库"))
    if SENSITIVE_FILE_RE.search(posix) and posix not in KEEP_FILES:
        findings.append(Finding("S03", posix, 0, "Cookie/登录态/本地配置文件不得入库"))
    if PRIVATE_DIR_RE.search(posix) and posix not in KEEP_FILES:
        findings.append(Finding("S07", posix, 0, "私有运行时数据目录不得入库"))
    return findings


def check_content(text: str, rel: str) -> list[Finding]:
    """按内容执行 S02 / S04 / S05 规则。"""
    posix = _posix(rel)
    cleaned = _remove_placeholders(_strip_self_exempt(text, posix))
    findings: list[Finding] = []
    for lineno, line in enumerate(cleaned.splitlines(), 1):
        for literal in FORBIDDEN_IDENTITY_LITERALS:
            if literal in line:
                findings.append(Finding(
                    "S04", posix, lineno, "命中个人身份字面量", _snippet(line)))
        for rule, reason, pattern in CONTENT_RULES:
            if pattern.search(line):
                findings.append(Finding(rule, posix, lineno, reason, _snippet(line)))
        for pattern in COMPILED_PATH_PATTERNS:
            if pattern.search(line):
                findings.append(Finding(
                    "S05", posix, lineno, "命中个人盘符或旧外部项目路径", _snippet(line)))
    return findings


def iter_worktree(root: Path) -> Iterable[tuple[str, Path]]:
    """遍历工作树，跳过 .git 与字节缓存， Yield (相对 POSIX 路径, 绝对路径)。"""
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(
            d for d in dirnames if d not in (".git", "__pycache__", ".pytest_cache")
        )
        for name in sorted(filenames):
            full = Path(dirpath) / name
            rel = _posix(full.relative_to(root).as_posix())
            yield rel, full


def scan_worktree(root: Path, skip_binary_read: bool = True) -> list[Finding]:
    """扫描工作树全部文件（可读取的文本执行内容规则）。"""
    findings: list[Finding] = []
    for rel, full in iter_worktree(root):
        findings.extend(check_path(rel))
        if skip_binary_read and os.path.splitext(rel)[1].lower() in BINARY_EXTS:
            continue
        try:
            text = full.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        findings.extend(check_content(text, rel))
    return findings


def _git_checked(root: Path, *args: str) -> tuple[bool, str, str]:
    """执行 git 命令并返回 (是否成功, stdout, stderr)，失败时不吞掉错误。"""
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError as exc:
        return False, "", str(exc)
    return proc.returncode == 0, proc.stdout.strip(), proc.stderr.strip()


def _git(root: Path, *args: str) -> str:
    ok, out, _ = _git_checked(root, *args)
    return out if ok else ""


def _check_annotated_tag_messages(root: Path) -> list[Finding]:
    """S06 检查 2 补充：扫描 annotated tag 的注解消息。"""
    findings: list[Finding] = []
    ok, out, err = _git_checked(
        root, "for-each-ref", "--format=%(refname) %(objectname) %(objecttype)", "refs/tags"
    )
    if not ok:
        return [Finding("S06", ".git", 0, f"git for-each-ref 读取 tag 失败：{err or 'unknown error'}")]
    for line in out.splitlines():
        parts = line.split()
        if len(parts) != 3 or parts[2] != "tag":
            continue
        ref, oid, _obj_type = parts
        ok, content, err = _git_checked(root, "cat-file", "tag", oid)
        if not ok:
            findings.append(Finding("S06", ref, 0, f"git cat-file tag 失败：{err or 'unknown error'}"))
            continue
        _header, sep, message = content.partition("\n\n")
        if not sep:
            message = ""
        findings.extend(check_content(message, ref))
    return findings


def _check_legacy_unreachability(root: Path) -> list[Finding]:
    """S06 检查 4：仅按可达性判断旧提交是否泄漏，绝不按对象存在性判断。"""
    findings: list[Finding] = []
    ok, revs_out, err = _git_checked(root, "rev-list", "--all")
    if not ok:
        return [Finding("S06", ".git", 0, f"git rev-list --all 失败：{err or 'unknown error'}")]
    ok, refs_out, err = _git_checked(
        root, "for-each-ref", "--format=%(objectname) %(*objectname)"
    )
    if not ok:
        return [Finding("S06", ".git", 0, f"git for-each-ref 失败：{err or 'unknown error'}")]

    nodes = set(revs_out.splitlines())
    for line in refs_out.splitlines():
        nodes.update(tok for tok in line.split() if tok)
    for node in nodes:
        if node.startswith(LEGACY_COMMIT_SHA):
            findings.append(Finding(
                "S06", ".git", 0, f"旧提交 {LEGACY_COMMIT_SHA} 在 refs 图中可达"))
            break

    try:
        proc = subprocess.run(
            ["git", "-C", str(root), "merge-base", "--is-ancestor", LEGACY_COMMIT_SHA, "HEAD"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError as exc:
        return findings + [Finding(
            "S06", ".git", 0, f"git merge-base --is-ancestor 失败：{exc}")]

    if proc.returncode == 0:
        findings.append(Finding(
            "S06", ".git", 0, f"旧提交 {LEGACY_COMMIT_SHA} 为 HEAD 祖先"))
    elif proc.returncode != 1:
        stderr = proc.stderr.strip()
        # 全新克隆中旧对象不存在时该命令返回 128；对象不存在即不可达，属于预期状态
        absent_markers = ("Not a valid object name", "bad revision", "unknown revision")
        if not any(marker.lower() in stderr.lower() for marker in absent_markers):
            findings.append(Finding(
                "S06", ".git", 0,
                f"git merge-base --is-ancestor 失败：{stderr or proc.returncode}"))
    return findings


def scan_history(root: Path, max_commits: int = DEFAULT_MAX_COMMITS) -> tuple[list[Finding], list[str]]:
    """扫描 git 对象库中的全部 blob，并执行 S06 四项治理检查。"""
    findings: list[Finding] = []
    notes: list[str] = []
    if not (root / ".git").exists():
        notes.append("未发现 git 仓库，--include-history 仅扫描工作树")
        return findings, notes

    # S06 检查 1：HEAD 与 --all 可达提交数均不得超过上限
    ok, head_count, err = _git_checked(root, "rev-list", "--count", "HEAD")
    if not ok:
        findings.append(Finding("S06", ".git", 0, f"git rev-list --count HEAD 失败：{err or 'unknown error'}"))
    elif not head_count.isdigit() or int(head_count) > max_commits:
        findings.append(Finding(
            "S06", ".git", 0, f"HEAD 可达提交数 {head_count} 超过上限 {max_commits}"))
    ok, all_count, err = _git_checked(root, "rev-list", "--count", "--all")
    if not ok:
        findings.append(Finding("S06", ".git", 0, f"git rev-list --count --all 失败：{err or 'unknown error'}"))
    elif not all_count.isdigit() or int(all_count) > max_commits:
        findings.append(Finding(
            "S06", ".git", 0, f"--all 可达提交数 {all_count} 超过上限 {max_commits}"))

    # S06 检查 2：既有 rev-list --objects --all 全 blob 扫描 + annotated tag 注解消息
    ok, objects_out, err = _git_checked(root, "rev-list", "--objects", "--all")
    if not ok:
        findings.append(Finding("S06", ".git", 0, f"git rev-list --objects --all 失败：{err or 'unknown error'}"))
    else:
        objects_text = objects_out
        for line in objects_text.splitlines():
            parts = line.split(None, 1)
            if len(parts) != 2:
                continue
            oid, rel = parts[0], _posix(parts[1])
            obj_type = _git(root, "cat-file", "-t", oid)
            if obj_type != "blob":
                continue
            findings.extend(check_path(rel))
            content = subprocess.run(
                ["git", "-C", str(root), "cat-file", "blob", oid],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                check=False,
            ).stdout.decode("utf-8", errors="replace")
            findings.extend(check_content(content, rel))
        findings.extend(_check_annotated_tag_messages(root))

    # S06 检查 3：全提交 Conventional Commits 合规（复用 check_commits.validate_message）
    ok, revs_out, err = _git_checked(root, "rev-list", "--all")
    if not ok:
        findings.append(Finding("S06", ".git", 0, f"git rev-list --all 失败：{err or 'unknown error'}"))
    else:
        for oid in revs_out.splitlines():
            ok, message, err = _git_checked(root, "log", "-1", "--format=%B", oid)
            if not ok:
                findings.append(Finding(
                    "S06", ".git", 0, f"git log -1 {oid} 失败：{err or 'unknown error'}"))
                continue
            errors = validate_message(message)
            if errors:
                lines = message.splitlines()
                subject = lines[0] if lines else ""
                findings.append(Finding(
                    "S06", ".git", 0,
                    f"提交 {oid[:8]} 不符合 Conventional Commits：{'；'.join(errors)}",
                    _snippet(subject),
                ))

    # S06 检查 4：旧提交可达性
    findings.extend(_check_legacy_unreachability(root))
    return findings, notes


def _configure_utf8_stdio() -> None:
    """强制标准流使用 UTF-8，避免 Windows cp1252 控制台打印中文时崩溃。"""
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")


def main(argv: list[str] | None = None) -> int:
    """CLI 入口：退出码 0 通过、1 命中、2 参数错误、3 内部异常。"""
    _configure_utf8_stdio()
    parser = argparse.ArgumentParser(
        description="开源脱敏干净版敏感信息自检（S01–S07）"
    )
    parser.add_argument("--root", default=".", help="待检查根目录（默认当前目录）")
    parser.add_argument("--json", action="store_true", dest="as_json",
                        help="以 JSON 格式输出报告")
    parser.add_argument("--include-history", action="store_true",
                        help="追加扫描 git 对象库中的全部历史 blob 并执行 S06 检查")
    parser.add_argument("--max-commits", type=int, default=DEFAULT_MAX_COMMITS,
                        help="S06 允许的最大可达提交数（1..100，默认 3）")
    parser.add_argument("--strict", action="store_true",
                        help="严格模式：历史不可扫描等提示也视为失败")
    parser.add_argument("--quiet", action="store_true", help="仅输出结论，不逐条打印命中")
    args = parser.parse_args(argv)

    if not 1 <= args.max_commits <= MAX_COMMITS_UPPER:
        parser.error("--max-commits 必须为 1..100 之间的整数")

    root = Path(args.root).resolve()
    if not root.is_dir():
        print(f"错误：目录不存在：{root}", file=sys.stderr)
        return 2

    findings = scan_worktree(root)
    notes: list[str] = []
    if args.include_history:
        hist_findings, notes = scan_history(root, args.max_commits)
        findings.extend(hist_findings)

    # 同一规则/路径/行去重，避免多条同义正则重复计数
    unique = list(dict.fromkeys(findings))
    ok = not unique and (not args.strict or not notes)
    report = {
        "ok": ok,
        "root": str(root),
        "rules": ["S01", "S02", "S03", "S04", "S05", "S06", "S07"],
        "include_history": args.include_history,
        "max_commits": args.max_commits,
        "finding_count": len(unique),
        "findings": [f.to_dict() for f in unique],
        "notes": notes,
    }
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        if not args.quiet:
            for f in unique:
                loc = f"{f.path}:{f.line}" if f.line else f.path
                print(f"[{f.rule}] {loc} — {f.reason}" + (f" | {f.snippet}" if f.snippet else ""))
            for note in notes:
                print(f"[NOTE] {note}")
        print("敏感信息自检：" + ("PASS" if ok else "FAIL") +
              f"（命中 {len(unique)} 条）")
    return 0 if ok else 1


if __name__ == "__main__":
    _configure_utf8_stdio()
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001
        print(f"内部错误：{exc}", file=sys.stderr)
        raise SystemExit(3)
