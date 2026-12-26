## 变更摘要

<!-- 用一两句话说明本次变更的目的与影响 -->

## 变更类型

- [ ] feat：新功能
- [ ] fix：缺陷修复
- [ ] docs：文档
- [ ] chore / ci / build：工程与治理
- [ ] refactor / perf / style / test：重构、性能、格式或测试

## 自检清单

- [ ] 提交信息符合 Conventional Commits，且使用 Squash Merge 保持线性历史
- [ ] `python -m unittest discover -s tests -t . -v` 通过
- [ ] `python scripts/check_sensitive.py --root . --max-commits 2 --include-history --strict --json` 零命中
- [ ] `python scripts/check_commits.py --json` 通过
- [ ] 未提交 `node_modules`、二进制附件、运行时数据或个人路径

## 脱敏提示

<!-- 请勿粘贴 Cookie、Token、API Key、真实账号或本机绝对路径；示例统一使用 <project-root> -->

## 关联 Issue

<!-- 如有，填写 Close #编号 -->
