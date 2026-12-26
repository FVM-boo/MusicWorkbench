#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Conventional Commits 提交信息校验工具（仅依赖 Python 标准库）。

同时作为 S06 提交合规检查的单一正则源，避免规则在脚本间漂移。

用法
----
    python scripts/check_commits.py
    python scripts/check_commits.py --root . --range HEAD~3..HEAD --json
    python scripts/check_commits.py --message "$1" --quiet
    python scripts/check_commits.py --subject "feat: add new option" --quiet
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

# 单一正则源：check_sensitive.py 复用本正则与 validate_message
CONVENTIONAL_RE = re.compile(
    r"^(build|chore|ci|docs|feat|fix|perf|refactor|revert|style|test)"
    r"(\([a-z0-9][a-z0-9._/-]*\))?!?: .{1,72}$"
)
MERGE_SUBJECT_RE = re.compile(r"^Merge\s+", re.IGNORECASE)
BREAKING_FOOTER_RE = re.compile(r"^(BREAKING CHANGE|BREAKING-CHANGE):\s+\S+")
MAX_SUBJECT_LENGTH = 72


@dataclass(frozen=True)
class CommitIssue:
    """单条提交信息校验问题。"""

    oid: str
    subject: str
    reason: str

    def to_dict(self) -> dict:
        return asdict(self)


def strip_comment_lines(message: str) -> str:
    """移除 commit-msg 模板中的 ``#`` 注释行。"""
    return "\n".join(
        line for line in message.replace("\r\n", "\n").splitlines()
        if not line.lstrip().startswith("#")
    )


def validate_message(message: str, allow_merge: bool = False) -> list[str]:
    """校验单条提交信息，返回错误原因列表；空列表代表合规。

    Args:
        message: 完整提交信息（可包含正文与 footer）。
        allow_merge: 仅用于本地审计时放宽 merge commit 限制。

    Returns:
        去重后的错误原因列表。
    """
    errors: list[str] = []
    lines = message.replace("\r\n", "\n").split("\n")
    while lines and not lines[-1].strip():
        lines.pop()
    if not lines or not lines[0].strip():
        return ["提交信息为空"]

    subject = lines[0]
    if MERGE_SUBJECT_RE.match(subject) and not allow_merge:
        errors.append("默认禁止 merge commit（线性历史要求 Squash Merge）")
    if len(subject) > MAX_SUBJECT_LENGTH:
        errors.append(f"标题超过 {MAX_SUBJECT_LENGTH} 字符（实际 {len(subject)}）")
    if subject != subject.rstrip():
        errors.append("标题存在尾随空白")
    if not CONVENTIONAL_RE.match(subject):
        errors.append("标题不符合 Conventional Commits 格式")

    if len(lines) > 1:
        if lines[1].strip():
            errors.append("正文与标题之间缺少空行")
        for lineno, line in enumerate(lines[2:], 3):
            if line != line.rstrip():
                errors.append(f"第 {lineno} 行存在尾随空白")
                break

    # BREAKING CHANGE / BREAKING-CHANGE footer 为显式允许的语义化页脚
    for line in lines[1:]:
        if BREAKING_FOOTER_RE.match(line):
            break

    return list(dict.fromkeys(errors))


def _git(root: Path, *args: str) -> tuple[bool, str, str]:
    """执行 git 命令，返回 (是否成功, stdout, stderr)。"""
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


def collect_issues(
    root: Path,
    rev_range: str = "--all",
    allow_merge: bool = False,
) -> tuple[list[CommitIssue], int, str]:
    """遍历指定范围内的提交并收集全部不合规项。

    Returns:
        (问题列表, 提交总数, 致命错误信息)
    """
    ok, rev_out, err = _git(root, "rev-list", rev_range)
    if not ok:
        return [], 0, f"git rev-list {rev_range} 失败：{err or 'unknown error'}"
    oids = rev_out.splitlines()

    ok, merge_out, merge_err = _git(root, "rev-list", "--merges", rev_range)
    if not ok:
        return [], len(oids), f"git rev-list --merges {rev_range} 失败：{merge_err or 'unknown error'}"
    merges = set(merge_out.splitlines())

    issues: list[CommitIssue] = []
    for oid in oids:
        ok, message, err = _git(root, "log", "-1", "--format=%B", oid)
        if not ok:
            issues.append(CommitIssue(oid, "", f"git log -1 {oid} 失败：{err or 'unknown error'}"))
            continue
        lines = message.splitlines()
        subject = lines[0] if lines else ""
        reasons = validate_message(message, allow_merge=allow_merge)
        if oid in merges and not allow_merge:
            reasons.insert(0, "检测到 merge commit（线性历史要求 Squash Merge）")
        for reason in dict.fromkeys(reasons):
            issues.append(CommitIssue(oid, subject, reason))
    return issues, len(oids), ""


def main(argv: list[str] | None = None) -> int:
    """CLI 入口：退出码 0 合规、1 不合规、2 参数/仓库错误。"""
    parser = argparse.ArgumentParser(description="Conventional Commits 提交信息校验")
    parser.add_argument("--root", default=".", help="仓库根目录（默认当前目录）")
    parser.add_argument("--range", dest="rev_range", default="--all",
                        help="git rev-list 范围（默认 --all，即全历史）")
    parser.add_argument("--message",
                        help="校验提交信息文本或信息文件路径（供 commit-msg 钩子使用）")
    parser.add_argument("--subject", help="仅校验给定标题文本")
    parser.add_argument("--json", action="store_true", dest="as_json", help="以 JSON 输出报告")
    parser.add_argument("--quiet", action="store_true", help="仅输出结论，不逐条打印问题")
    parser.add_argument("--allow-merge", action="store_true",
                        help="允许 merge commit（仅本地审计用途）")
    args = parser.parse_args(argv)

    if args.message is not None and args.subject is not None:
        parser.error("--message 与 --subject 不能同时使用")

    root = Path(args.root).resolve()
    issues: list[CommitIssue] = []
    commit_count = 0
    fatal = ""
    if args.message is not None:
        mode = "message"
        message_text = args.message
        # git commit-msg 钩子传入的是 COMMIT_EDITMSG 文件路径
        message_file = Path(args.message)
        if message_file.is_file():
            try:
                message_text = message_file.read_text(encoding="utf-8", errors="replace")
            except OSError as exc:
                print(f"错误：无法读取提交信息文件：{exc}", file=sys.stderr)
                return 2
        cleaned = strip_comment_lines(message_text)
        subject = cleaned.splitlines()[0] if cleaned.splitlines() else ""
        for reason in validate_message(cleaned, allow_merge=args.allow_merge):
            issues.append(CommitIssue("", subject, reason))
        commit_count = 1
    elif args.subject is not None:
        mode = "subject"
        for reason in validate_message(args.subject, allow_merge=args.allow_merge):
            issues.append(CommitIssue("", args.subject, reason))
        commit_count = 1
    else:
        mode = "history"
        if not root.is_dir():
            print(f"错误：目录不存在：{root}", file=sys.stderr)
            return 2
        issues, commit_count, fatal = collect_issues(root, args.rev_range, args.allow_merge)
        if fatal:
            print(f"错误：{fatal}", file=sys.stderr)
            return 2

    ok = not issues
    report = {
        "ok": ok,
        "mode": mode,
        "root": str(root),
        "range": args.rev_range if mode == "history" else "",
        "commit_count": commit_count,
        "issue_count": len(issues),
        "issues": [issue.to_dict() for issue in issues],
    }
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        if not args.quiet:
            for issue in issues:
                loc = f"{issue.oid[:8]} " if issue.oid else ""
                print(f"[COMMIT] {loc}{issue.reason}"
                      + (f" | {issue.subject}" if issue.subject else ""))
        print("提交信息校验：" + ("PASS" if ok else "FAIL")
              + f"（{commit_count} 条提交，{len(issues)} 项问题）")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
