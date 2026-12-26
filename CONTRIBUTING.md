# 贡献指南

本项目采用 Trunk-Based 开发与线性历史，所有变更经 Pull Request 合入 `main`。

## 分支策略

- 主干：`main` 始终可构建、可发布，禁止直接向 `main` 推送提交。
- 分支命名：`<type>/<slug>`，其中 `<type>` 限 `feat|fix|docs|chore|release|hotfix`，`<slug>` 使用小写字母、数字与短横线。
- 短生命周期：分支建议 2 天内合入，避免长期并行分支；合入前先同步 `main`。
- 合并方式：统一使用 **Squash Merge** 合入 `main`，保证线性历史与单一提交对应单一变更。
- 审批要求：**单人维护模式**下 `required_approving_review_count = 0`，禁止直推 `main`、强制 PR + CI 四门禁全绿 + 线性历史，维护者可自合并；未来增加维护者时将审批数提升为 1。

## 提交规范

提交信息遵循 Conventional Commits：

```
<type>(<scope>): <subject>

<body>

BREAKING CHANGE: <migration notes>
```

- `<type>` 限 `build|chore|ci|docs|feat|fix|perf|refactor|revert|style|test`。
- `<subject>` 不超过 72 字符，无尾随空白；正文与标题之间保留空行。
- 默认禁止 merge commit；`BREAKING CHANGE:` footer 用于说明不兼容变更。
- 校验入口：`python scripts/check_commits.py --json`。

## 本地钩子

启用仓库内置钩子（首次克隆后执行一次）：

```sh
git config core.hooksPath .githooks
```

- `pre-commit`：执行 `python scripts/check_sensitive.py --root . --max-commits 20 --include-history --strict --quiet`。
- `commit-msg`：执行 `python scripts/check_commits.py --message "$1" --quiet`。

## CI 四门禁

| 门禁 | 检查内容 |
| --- | --- |
| `python-tests` | `pip install -e ".[dev]"` 后运行 `python -m unittest discover -s tests -t . -v` |
| `sensitive-scan` | 全工作树与历史对象脱敏扫描，冻结 `--max-commits 20` 发布基线（仅约束 HEAD 发布线提交数，全 refs 由检查 2/3/4 覆盖） |

审批记录：v1.0.0 发布后经 CODEOWNERS 审批将发布基线提交上限由 2→3→4（容纳 CI Windows 兼容与 cp1252 输出修复），再由 4→5（2026-12-26 审批，容纳将 S06 检查 1 作用域收敛至 HEAD 发布线的修复提交；附全量敏感扫描零命中证明，不放宽全 refs 敏感/合规/旧 SHA 检查），再由 5→20（2026-12-26 经 CODEOWNERS 审批，为后续平台迭代解锁；S06 检查 1 仍仅约束 HEAD 发布线，检查 2/3/4 继续全量覆盖 --all，不放宽敏感/合规/旧 SHA 门禁）。
| `web-build` | 存在 `web/package-lock.json` 时用 `npm ci`，否则降级 `npm install`，随后 `npm run build` |
| `commit-lint` | 全历史 Conventional Commits 校验；tag 触发时校验版本与 `pyproject.toml`、`web/package.json` 一致 |

## 脱敏红线

提交前必须确认不包含个人姓名、昵称、账号 handle、个人邮箱、个人盘符路径、Cookie、登录态与 API Key。
文档与配置中的路径一律使用 `<project-root>` 或裸目录名，不得写入本机绝对路径。

## 发布前检查清单

1. `python -m unittest discover -s tests -t . -v` 全量通过。
2. `python scripts/check_sensitive.py --root . --max-commits 20 --include-history --strict --json` 零命中、notes 为空。
3. `python scripts/check_commits.py --json` 全历史合规。
4. 确认 `pyproject.toml` 与 `web/package.json` 版本一致，且 CI 四门禁全绿。
5. 确认 `web/package-lock.json` 已提交且不含 `node_modules`。
6. 仅创建 annotated tag，不强制推送、不改写历史；推送由维护者执行。
7. **后续 PR 须 CODEOWNERS 审批提升 CI `--max-commits` 上限，并附全量敏感扫描通过证明**，不得绕过 S06 检查。

## GitHub 仓库设置清单

分支保护（`main`）：

- Require a pull request before merging，且 require approvals = 0（单人维护模式；未来增加维护者可提升为 1）。
- Dismiss stale pull request approvals when new commits are pushed。
- Require linear history，禁止 force push 与分支删除。
- Require status checks to pass：`python-tests`、`sensitive-scan`、`web-build`、`commit-lint`。
- Include administrators 同样受保护规则约束。

安全能力：

- 启用 Secret Scanning 与 Push Protection，阻止凭据直接推送。
- 启用 Private Vulnerability Reporting（见 `SECURITY.md`）。
- 启用 Dependabot weekly 依赖更新（`pip` 根目录与 `npm` 的 `web` 目录）。
