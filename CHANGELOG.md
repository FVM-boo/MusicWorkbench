# Changelog

本项目所有重要变更记录于此，格式参考 Keep a Changelog，版本号遵循 Semantic Versioning。

## [1.0.0] - 2026-12-26

### Added

- 开源干净版初始发布：应用源码、前端工程、打包脚本与测试套件。
- 企业级 Git 治理规范：Conventional Commits 校验、本地钩子、CI 四门禁与仓库自动化配置。
- 治理文档：贡献指南、安全策略、许可证与变更日志。
- 敏感信息自检工具 S06 历史治理检查，支持提交数上限、历史 blob 与 tag 注解扫描及旧提交可达性校验。

### Security

- 全工作树与全历史脱敏扫描，禁止图片与二进制附件、凭据、登录态、真实账号身份信息与个人盘符路径入库。
- GitHub Secret Scanning / Push Protection 与 CODEOWNERS 审批基线。
