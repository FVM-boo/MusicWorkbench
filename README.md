# 音乐生产工作台 · MusicWorkbench

把三个独立模块合并重构为**一个统一桌面工作台**，串成一条业务闭环：

> 出歌流水线（生成素材）→ 批量上传（发布到番茄音频）→ 数据采集（抓作品指数）→ 反馈提质

一个 EXE 入口，统一调度、统一配置、统一日志、统一看板。

> 合规声明：仅供个人学习与自有账号使用，请遵守各平台服务条款。

## 界面功能（卡片模块化风）

左侧导航按模块分组、连续排列且固定不随内容滚动；右侧工作区以独立卡片为基本单元，卡片间留白自然分隔，仅内容区滚动，新增功能只需新增卡片、不破坏原有结构。顶栏为自绘窗口栏（无边框窗口，颜色完全跟随应用主题，不受 Windows 系统标题栏深浅影响），提供纯图标「☾ 夜间 / ☀ 日间」切换及最小化/最大化/关闭按钮；窗口四边与四角有 8 个隐形拉伸热区，支持自由拖拽缩放（最小 1120×720），不产生任何系统白边；主题保存到统一配置 `Settings.theme`。

- **总览**：播放数据概览（近1天 / 近7天 / 近30天 / 近90天 四张指标卡，含变化趋势与覆盖天数）、快速操作、运行记录，各自独立成卡。
- **作品库**：一个大卡片，顶部日期下拉切换 + 「查找搜索音乐」按钮。作品按横向行展示：左侧封面、中间大号歌名与时长风格、右侧「播放」与「查看歌词」按钮（歌词弹窗大字展示）。默认限量 8 首，按需「加载更多」。
  - 查找搜索音乐：只读扫描用户选定目录下的 mp3/wav/flac/m4a，按歌名/关键词匹配，结果可直接播放；限制扫描深度与结果数，跳过系统/依赖目录，禁止越界访问。
- **创作**（作品库下方）：AI 写词 / 每日定稿 → 汽水妙响 AI 生成 → 自动导出音频、封面、歌词、报告。
  - 创作台采用紧凑单行参数区 + 左右双栏工作区：左栏任务队列与历史、累计统计，右栏当前任务进度、七项统计、曲目表与成品封面卡片；支持快捷方案一键套用、数量步进器、预览阶段编辑歌名与歌词。
  - 表单：数量、人声、歌词来源（每日定稿 / AI 写词）、主题类型、模式（正式 AI 写词+妙响 / 妙响直出 / 定稿直出）、妙响模型（Sway v5.5 等）、查重（标准/严格/关闭）、先预览选题；加入队列后后台串行执行，支持暂停/继续/停止。
  - 队列与历史：任务队列、历史任务下拉、删除记录、导出报告、清空已结束；顶部显示 AI API 与妙响登录状态，支持设置与打开成品文件夹。
  - 进度：紧凑四步状态 + 统计（总数、写词完成、在制、已导出、失败、已用时、创建时间）+ 逐首播放/歌词/编辑 + 底部播放条可切歌。
  - 成品：`exports/creator/<批次ID>/{songs,covers,lyrics,raw}` + `meta.json` + `report.txt`；登录态复用 `data/auth/qishui/state.json`（设置页「登录妙响」可续期）。AI API 支持各类 OpenAI 兼容接口，按接口地址与模型自动识别服务商（DeepSeek / OpenAI / Kimi / 通义千问 / 智谱等），Key 只保存本机并脱敏展示。
- **生产流程**：数据采集、出歌流水线、批量上传；**系统**：任务中心、设置。
  - 批量上传页将素材目录与上传设置合为一张卡，含「开始上传 / 挂起 / 继续上传 / 停止 / 登录」；点击「开始上传」自动展开下方等高左右双卡，左「上传进度」实时显示当前曲目、进度条与逐首「上传中/上传完成」状态，右「歌曲顺序」按序列出歌名，两卡均内部滚动不溢出。
  - **协作式挂起**：点「挂起」只写暂停旗标，上传进程与浏览器保持存活，当前这首填完后停在下一首前；点「继续上传」从断点接着跑，不重新登录、不从头开始。「停止」为强制终止兜底。
  - **后台运行**：点「开始上传」后工作台窗口自动退到后台，全部填完时自动弹出；浏览器保持打开供人工核对，核对后可点「关闭浏览器」释放进程。切换导出批次会自动清空旧歌名与旧进度，避免传错日期残留。
  - **任务中心**：支持删除单条已完成任务与「清空已完成」（同步清理持久化历史），便于重新上传前清理旧记录。

## 新增接口

- `GET /api/dashboard/playback`：近 1/7/30/90 天播放数据卡片
- `GET /api/library/days`：作品库可选日期与每日歌曲数
- `GET /api/library/songs?date=YYYY-MM-DD&offset=0&limit=8`：按天限量查询歌曲/歌词/封面
- `GET /api/library/search-music?q=&dir=&limit=`：只读搜索本地音频文件
- `GET /api/library/audio?path=`：受控音频流（扩展名白名单 + 路径归属校验）
- 创作：`GET /api/creator/options|status|settings`、`PUT /api/creator/settings`、`POST /api/creator/settings/test-deepseek`、`GET/POST /api/creator/batches`、`DELETE /api/creator/batches` 与 `/api/creator/batches/{id}`、`POST /api/creator/batches/{id}/pause|resume|stop|confirm|export-report`、`PUT /api/creator/batches/{id}/tracks/{index}`、`POST /api/creator/open-folder`；成品静态目录 `/creator-media`

---

## 一、快速开始

### 运行（源码模式）
```powershell
cd <project-root>
set PYTHONPATH=src
python -m music_workbench.main
```
程序会启动本机服务（127.0.0.1:8899）并打开桌面窗口；无 WebView2 时自动降级系统浏览器。

### 打包 EXE
```powershell
cd <project-root>\web && npm install && npm run build
cd <project-root>
python packaging\build_exe.py
```
产物在 `release/MusicWorkbench/MusicWorkbench.exe`（onedir，需保留同目录文件）。

### 测试
```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe tests\smoke_api.py
```

### 开源版快速开始

本仓库为脱敏干净版，不含私有 runtime、业务数据与登录态，首次运行请按以下步骤准备：

```powershell
pip install -e .                       # 安装 Python 依赖
cd web && npm install && npm run build # 构建前端静态产物
cd ..
python -m music_workbench.main         # 启动工作台（127.0.0.1:8899）
```

- **运行时**：可将自备的 Node / Python 放到 `<project-root>/runtime/node/`、`runtime/python/`，也可直接安装到系统 PATH；`AppPaths` 会依次查找包内 runtime、当前源码态解释器与系统 PATH。
- **业务根**：默认使用 `<project-root>`，也可通过 `MUSIC_WORKBENCH_ROOT` 或设置页指定；配置模板见 `config/settings.example.json`。
- **登录**：打开工作台「设置」页，按各平台引导使用**自有账号**登录；登录态与 Cookie 仅保存在本机业务根，绝不入库。
- **全量测试**：`python -m unittest discover -s tests -t . -v`，测试会自动在临时沙箱生成合成业务根，不依赖任何真实歌单、账号或凭据。

### 提交前自检

提交前请运行敏感信息自检，确保无凭据、图片、个人路径或旧历史对象泄漏：

```powershell
python scripts/check_sensitive.py --include-history
```

---

## 二、目录结构（与真实文件系统逐一对应）

以下目录树覆盖项目全部自有源码文件与业务目录，每行「#」后为该文件或目录的中文职责说明。项目源码文件一个不漏；运行时按日期、平台、批次或哈希增长的用户数据只说明目录约定，不逐一枚举。

```text
MusicWorkbench/  # 项目根目录（Windows 单机桌面工作台，业务根默认项目根目录）
├── build/  # PyInstaller 构建中间目录与历史打包备份（不入库，不展开历史备份）
│   ├── MusicWorkbench.spec  # PyInstaller 打包规格文件（onedir 配置）
│   ├── MusicWorkbench/  # 当前构建中间产物（Analysis / COLLECT / EXE toc、PYZ、base_library.zip 等，不逐一列举）
│   └── MusicWorkbench_prev* / MusicWorkbench_old*_moved/  # 历史版本备份与暂存打包目录（仅作回滚，不展开）
├── config/  # 用户级本地配置目录（预留，当前为空；实际配置保存在 %APPDATA%\MusicWorkbench\settings.json）
├── data/  # 业务运行数据根：登录态、配置、任务历史与模块运行数据（不入库）
│   ├── _backups/  # 数据文件自动备份目录（按时间戳保存 .bak，不逐一列举）
│   ├── account_settings.json  # 平台账号相关设置
│   ├── accounts.json  # 已真实登录的平台账号历史（昵称由登录态自动识别）
│   ├── auth/  # 各平台登录态目录（本机私有，绝不入库）
│   │   └── qishui/  # 汽水音乐 / 妙响登录态目录
│   │       ├── cookie.txt  # 登录 Cookie 文件（本机私有，不在文档展示内容）
│   │       └── state.json  # Playwright 登录态快照，供设置页「登录妙响」复用续期
│   ├── collector/  # 数据采集模块运行数据根
│   │   └── platforms/  # 按平台 ID 隔离的运行时数据（config / data / src / 可选 raw，按平台增长）
│   │       ├── registry.json  # 运行时平台注册表副本
│   │       ├── _template/  # 新平台数据目录模板（config / data / src）
│   │       ├── fanqie/  # 番茄音频平台运行时数据
│   │       │   ├── config/  # 平台 Cookie 与登录态文件（不入库）
│   │       │   ├── data/  # 采集历史 CSV、报表 CSV 与作品状态 JSON
│   │       │   └── src/  # 运行时平台脚本副本
│   │       ├── qishui/  # 汽水平台运行时数据
│   │       │   └── data/  # 最新统计快照 latest.json 与报表 report.csv
│   │       └── <其他平台ID>/  # 按平台增长的平台数据目录（config / data / src / raw，不逐一列举）
│   ├── creator/  # AI 创作模块运行数据根
│   │   ├── batches/  # 批次状态 JSON、运行日志与原子写锁文件（按批次增长，不逐一列举）
│   │   ├── control/  # 批次控制信号旗标（pause / resume / confirm / cancel）
│   │   ├── settings.json  # 创作台设置（AI API Key 脱敏保存、默认参数）
│   │   ├── models.json  # 妙响模型清单与可选模型配置
│   │   ├── model_quota.json  # 妙响模型今日额度状态与自动切换记录
│   │   └── *.lock / _backups/  # 原子写临时锁与历史备份（不逐一列举）
│   ├── daily_tracks.json  # 每日定稿曲目与制作提示词总表
│   ├── history.json  # 任务与运行历史记录
│   ├── pipeline_state.json  # 出歌流水线状态快照
│   ├── raw/  # 出歌流水线原始素材工作台（按日期 / seq_N 增长，不逐一列举）
│   └── uploader/  # 批量上传模块数据与便携运行环境
│       ├── edge-profile/  # 持久化浏览器登录态目录（不入库、不逐一列举）
│       ├── logs/  # 上传结果 JSON（result_*.json，按时间增长，不逐一列举）
│       ├── shots/  # 上传过程截图（*_done.png 等，不逐一列举）
│       ├── runtime/  # 上传模块自带 Python 运行时（python/ 子目录，不逐一列举）
│       ├── tencent/  # 腾讯音乐人上传配置目录
│       │   └── config.json  # 腾讯音乐人上传配置
│       ├── tmp/  # 上传临时文件目录
│       │   └── lyrics/  # 歌词暂存目录
│       ├── config.json  # 上传模块默认配置
│       ├── run_login.bat / run_upload.bat / 切换账号.bat / _find_py.bat  # 便携登录、上传、切换账号与解释器查找批处理
│       ├── 使用说明.txt  # 上传模块便携版使用说明
│       └── .workbuddy/  # 上传模块辅助工作目录（不逐一列举）
├── docs/  # 项目文档目录（预留，当前为空）
├── exports/  # 成品素材导出根：按日期的出歌批次与按批次的 AI 创作成品
│   ├── <YYYY-MM-DD>/  # 按日期组织的出歌成品批次（按日期增长，不逐一列举）
│   │   ├── songs/  # 音频成品（.mp3）
│   │   ├── covers/  # 封面图片（.jpeg / .png）
│   │   ├── lyrics/  # 歌词文本（.txt）
│   │   ├── meta.json  # 本批次歌曲元数据总表
│   │   └── _backups/  # meta.json 自动备份目录（不逐一列举）
│   └── creator/  # AI 创作成品根目录，按批次 ID 分目录
│       └── <批次ID>/  # 单个创作批次目录（按批次增长，不逐一列举）
│           ├── songs/  # 生成音频成品
│           ├── covers/  # 生成封面图片
│           ├── lyrics/  # 生成歌词文本
│           ├── raw/  # 生成过程原始响应与中间素材
│           ├── meta.json  # 批次曲目与参数元数据
│           └── report.txt  # 批次生成报告
├── logs/  # 工作台统一日志根：按天分模块日志、任务流水与单次运行日志（按日期增长）
│   ├── YYYYMMDD_<module>.log  # 按天分模块日志（collector / pipeline / uploader，按日期增长，不逐一列举）
│   ├── jobs.jsonl  # 任务执行流水（JSON Lines）
│   ├── runs/  # 单次任务独立日志文件（按时间戳与任务 ID 命名，不逐一列举）
│   └── *.png  # 界面检查截图（历史调试产物，不逐一列举）
├── packaging/  # 打包脚本目录
│   └── build_exe.py  # PyInstaller 打包脚本：把工作台打成 onedir 桌面程序，输出到 release/MusicWorkbench
├── release/  # 最终分发目录：onedir 桌面程序及其依赖
│   └── MusicWorkbench/  # onedir 分发目录（整个目录需一起分发）
│       ├── MusicWorkbench.exe  # 桌面程序入口
│       └── _internal/  # 打包依赖（Python 解释器、playwright、pywebview、uvicorn、runtime、web 等，不逐一列举）
├── reports/  # 统计报告根：歌词词频与历史歌名避重复报表
│   └── lyric_stats/  # 歌词词频与避重复统计报表
│       ├── cumulative/  # 累计词频统计结果
│       ├── titles/  # 历史歌名与词根统计（blacklist.json / blacklist.txt / history_titles.txt / title_roots.json）
│       └── run_log.txt  # 统计任务运行日志
├── runtime/  # 自带运行时目录（node.exe + Python 解释器与依赖，子进程专用，体积大不入库）
│   ├── node/  # 自带 Node.js 运行时目录（子进程专用，体积大不入库）
│   │   └── node.exe  # Node.js 可执行文件，供采集模块 Node 脚本使用
│   └── python/  # 自带 Python 运行时目录（含 playwright 等依赖，供子进程使用）
│       ├── python.exe  # 自带 Python 解释器，避免依赖系统 Python
│       ├── Lib/  # 标准库与第三方依赖包目录（内含大量文件，不逐一列举）
│       ├── LICENSE.txt  # 自带 Python 运行时许可证
│       └── *.pyd / *.dll  # 解释器扩展模块与动态库（运行时自带，不逐一列举）
├── src/  # 后端 Python 源码根目录（源码运行时设置 PYTHONPATH=src）
│   └── music_workbench/  # 工作台主包：统一调度四个业务模块与桌面壳
│       ├── api/  # FastAPI 接口层：应用工厂、请求校验模型与全部 HTTP 路由
│       │   ├── routes/  # HTTP 路由集合：按系统、看板、作品库、账号、定稿、模块调度与创作分文件组织
│       │   │   ├── __init__.py  # 路由包声明
│       │   │   ├── accounts.py  # 平台账号路由（/api/accounts）：仅记录真实登录识别的账号，提供登录、昵称探测与历史清理
│       │   │   ├── creator.py  # 创作模块路由（/api/creator）：创作选项、模型与额度、设置与连通性测试、批次队列与暂停/继续/停止/重试、预览编辑、报告导出与同步作品库
│       │   │   ├── daily_tracks.py  # 每日定稿路由（/api/daily-tracks）：定稿曲目读取、修改、三平台分类与设置，写回前自动备份并原子替换
│       │   │   ├── dashboard.py  # 总览与作品库路由（/api/dashboard、/api/library）：播放指标卡、趋势与作品状态、按天限量查询及歌曲增删
│       │   │   ├── modules.py  # 三大执行模块路由（/api/collector、/api/pipeline、/api/uploader）：采集抓数/登录/报表、出歌流水线执行、上传清单/会话重连/挂起与后台窗口控制
│       │   │   ├── music_search.py  # 作品库只读音频搜索与受控播放（/api/library/search-music、/api/library/audio）：扩展名白名单 + 路径归属校验
│       │   │   └── system.py  # 系统路由（/api/health、/api/settings、/api/root、/api/jobs）：健康检查、配置读写、任务查询/日志/取消与历史清理
│       │   ├── __init__.py  # API 层包声明：导出 FastAPI 应用工厂与路由集合
│       │   ├── app.py  # FastAPI 应用工厂：仅绑定 127.0.0.1，统一挂载全部路由、创作成品静态目录与前端 dist
│       │   └── schemas.py  # Pydantic 请求模型：统一入口参数校验，防止非法输入进入子进程
│       ├── config/  # 统一配置中心：常量约定、源码/打包双布局路径解析与用户配置持久化
│       │   ├── __init__.py  # 配置层包声明：导出常量、路径解析 AppPaths 与用户配置接口
│       │   ├── constants.py  # 全局不可变约定：应用标识、模块 ID、目录与文件名常量（不解析路径、不读写文件）
│       │   ├── paths.py  # 统一路径解析 AppPaths：区分源码运行与 PyInstaller 打包布局，集中解析业务根与各模块数据/源码目录
│       │   └── settings.py  # 用户级可持久化配置（%APPDATA%\MusicWorkbench\settings.json）：模块路径、运行时、端口、上传节奏与主题，支持环境变量覆盖
│       ├── core/  # 公共核心能力层：子进程调度、任务状态机、日志总线、作品库与窗口主题
│       │   ├── __init__.py  # 核心能力层包声明：导出进程封装、任务状态机与日志总线接口
│       │   ├── daily_platforms.py  # 每日定稿曲目三平台分类引擎（汽水音乐 / 番茄音乐 / 腾讯系），按规则归类并输出分类结果
│       │   ├── jobs.py  # 任务状态机与任务管理器：统一登记、异步执行、取消、日志查询与持久化历史留痕
│       │   ├── library_ops.py  # 作品库与创作成品库统一读取统计与安全删除（双向同步），校验歌词字数与平台上限
│       │   ├── logbus.py  # 日志总线：汇集各模块运行日志，按天分模块落盘 logs/ 并写入 jobs.jsonl 与 runs/
│       │   ├── process.py  # 子进程统一封装：异步执行、超时、取消与实时输出回调，所有模块子进程由此调度
│       │   ├── process_env.py  # 子进程干净环境构造：过滤宿主 IDE / 沙箱注入变量，避免子进程异常退出
│       │   ├── single_instance.py  # 跨进程单实例锁（Windows 命名互斥体 + 用户目录文件锁兜底），防止重复打开工作台
│       │   ├── upload_folder.py  # 上传自定义文件夹：路径规范化、可读性与素材预检（只读，不修改用户目录）
│       │   └── window_theme.py  # Windows 无边框窗口主题控制：使 DWM 标题栏颜色跟随应用浅色/深色主题，消除系统白边
│       ├── modules/  # 业务模块层：pipeline / collector / uploader / creator 各自隔离、统一适配
│       │   ├── collector/  # 数据采集模块（原 DataCollectionScript）：Node 平台脚本 + Python Provider + 适配层
│       │   │   ├── core/  # Node 平台无关核心库：浏览器管理、错误诊断、平台加载与数据存储
│       │   │   │   ├── browser.js  # 浏览器与登录态管理：创建带 Cookie 的上下文、登录态保存与自动续期（平台无关）
│       │   │   │   ├── diagnose.js  # 统一错误诊断：把技术异常翻译为可读原因与处理步骤（平台无关）
│       │   │   │   ├── platform.js  # 平台配置加载器：发现平台、读取 platform.json 并解析各平台文件路径
│       │   │   │   └── storage.js  # 通用数据存储工具：CSV 读写、去重、排序与时间窗口计算（平台无关）
│       │   │   ├── platforms/  # 采集平台脚本与注册表：按平台 ID 隔离，新增平台只需复制 _template 并注册
│       │   │   │   ├── _template/  # 新平台脚本模板目录（复制后按平台实际情况改造）
│       │   │   │   │   ├── config/  # 新平台登录态目录占位（实际使用时生成）
│       │   │   │   │   ├── data/  # 新平台运行时数据目录占位（实际使用时生成）
│       │   │   │   │   ├── src/  # 模板脚本目录
│       │   │   │   │   │   └── fetch.js  # 新平台抓数脚本模板
│       │   │   │   │   └── platform.json  # 新平台元数据模板（id、名称、字段与接口约定占位）
│       │   │   │   ├── fanqie/  # 番茄音频平台 Node 采集实现
│       │   │   │   │   ├── config/  # 番茄平台运行时登录态占位（启动后生成）
│       │   │   │   │   ├── data/  # 番茄平台运行时采集数据占位（启动后生成）
│       │   │   │   │   ├── src/  # 番茄抓数、登录与接口探查脚本
│       │   │   │   │   │   ├── probes/  # 番茄接口探查脚本目录（定位真实数据接口用）
│       │   │   │   │   │   │   ├── probe-click.js  # 交互探查：依次点击时间周期按钮，捕获对应接口与参数
│       │   │   │   │   │   │   ├── probe-detail.js  # 详情探查：点击「查看详情」捕获详情接口与 1/7/30/90 天播放量
│       │   │   │   │   │   │   └── probe.js  # 页面探查：注入 Cookie 打开数据中心，记录全部网络请求与页面文本
│       │   │   │   │   │   ├── fetch.js  # 番茄音频抓数脚本：按时间周期抓取播放量并映射字段
│       │   │   │   │   │   └── login.js  # 番茄音频登录脚本：弹出有头浏览器，登录后保存登录态到本平台 config 目录
│       │   │   │   │   └── platform.json  # 番茄音频平台元数据（ID、名称、接口特征与字段口径）
│       │   │   │   └── registry.json  # 平台注册表：登记可用平台目录 ID，新增平台时复制 _template 并在此登记
│       │   │   ├── providers/  # 采集平台 Provider 注册表（L1 唯一事实源）
│       │   │   │   ├── __init__.py  # Provider 注册表：统一暴露各平台能力、状态、采集与报表元数据
│       │   │   │   ├── base.py  # Provider 统一契约与公共工具：定义采集接口、数据根目录与输出归一化规范
│       │   │   │   ├── fanqie.py  # 番茄采集 Provider：完全保留既有 Node 采集器路径与列名口径
│       │   │   │   ├── field_meta.py  # 采集报表字段释义与口径提示（唯一事实源），供前端「最近报表」展示
│       │   │   │   ├── migu.py  # 咪咕音乐采集 Provider：调用 py/migu_stats.py 并归一化输出
│       │   │   │   ├── qishui.py  # 汽水音乐人采集 Provider：真实登录态校验、统计快照落盘与字段元数据暴露
│       │   │   │   └── tencent.py  # 腾讯音乐人采集 Provider：调用 py/tme_stats.py 并归一化播放口径
│       │   │   ├── py/  # 内置 Python 平台采集脚本包（数据写入业务根 data/，不写源码目录）
│       │   │   │   ├── __init__.py  # Python 采集脚本包声明（咪咕 / 腾讯 / 汽水）
│       │   │   │   ├── migu_stats.py  # 咪咕音乐创作者平台「我发布的歌曲」播放数据抓取脚本
│       │   │   │   ├── qishui_stats.py  # 汽水音乐人统计采集客户端（纯标准库，可注入 mock 请求函数）
│       │   │   │   └── tme_stats.py  # 腾讯音乐人（y.tencentmusic.com）作品播放数据采集脚本
│       │   │   ├── scripts/  # Node 命令行入口与登录态工具脚本
│       │   │   │   ├── cli.js  # 统一命令行入口：所有批处理入口经此调度，新增平台无需改 bat
│       │   │   │   ├── detect-user.js  # 探测当前登录用户昵称（支持四平台），输出单行 JSON
│       │   │   │   ├── login-user.js  # 工作台平台账号登录：打开登录页、识别昵称并持久保存 state.json + cookie.txt
│       │   │   │   ├── set-task-time.js  # 交互式修改 Windows 定时任务触发时间（schtasks /Change）
│       │   │   │   └── user_identify.js  # 平台登录用户昵称识别（登录与刷新登录态共用），过滤错误码响应
│       │   │   └── adapter.py  # 数据采集适配层：按平台分发到 Provider，兼容既有 Node 采集接口并归一化输出
│       │   ├── creator/  # AI 创作模块：DeepSeek 写词 / 每日定稿 → 汽水妙响 AI 生成 → 自动导出成品
│       │   │   ├── __init__.py  # 创作模块包声明：DeepSeek 写词 + 汽水妙响 AI 生成 + 自动导出
│       │   │   ├── atomic_state.py  # 跨进程安全的批次状态 JSON 读写（主进程 + 独立工人进程共用，纯标准库 + 原子替换）
│       │   │   ├── model_quota.py  # 妙响模型今日额度状态与自动切换选路（按自然日隔离，复用 atomic_state）
│       │   │   ├── service.py  # 创作服务层：批次持久化、队列调度、控制信号、设置脱敏、模型管理与报告导出
│       │   │   └── worker.py  # 创作后台工人（可由自带 Python 独立执行）：AI 写词/每日定稿 → 妙响 Agent 生成 → 自动导出
│       │   ├── pipeline/  # 出歌流水线模块（原 MusicAutomationProcess）：生成前预处理、归档、终检与歌词统计
│       │   │   ├── webapi/  # 妙响工作台本地 Web API 包（仅 127.0.0.1，供历史桌面壳或浏览器访问）
│       │   │   │   ├── __init__.py  # 本地 Web API 包声明
│       │   │   │   ├── __main__.py  # 开发态启动入口：python -m ...webapi [--port 8899]
│       │   │   │   ├── app.py  # 独立 FastAPI 应用（仅本机）：/api 路由与 /media 只读成品目录挂载
│       │   │   │   ├── batches.py  # 批量生产编排：工作台管计划/状态/预检，浏览器侧执行生成
│       │   │   │   ├── bridges.py  # 多端口本地 bridge 线程化托管（8801-8804 并行采集）
│       │   │   │   ├── runner.py  # 在工作台进程内调用各 CLI main(argv) 并捕获输出与 SystemExit
│       │   │   │   ├── services.py  # 业务聚合：只读台账与受控调用现有 CLI（复用原命令校验与备份逻辑）
│       │   │   │   └── settings.py  # 已废弃独立配置，仅保留兼容旧调用，统一读取工作台 settings.json
│       │   │   ├── __init__.py  # 出歌流水线工具包声明（prepare / archive / verify 等子命令）
│       │   │   ├── __main__.py  # 支持 python -m music_workbench.modules.pipeline <command> 命令行调用
│       │   │   ├── adapter.py  # 流水线适配层：把 python -m ...pipeline 封装为工作台异步调用（零第三方依赖）
│       │   │   ├── archive.py  # 单首追加归档：从 --raw 读取素材 JSON，原子写并支持回滚
│       │   │   ├── bridge.py  # 单首/单批本地桥接服务：按 --dir 提供静态文件读取，供妙响页面 fetch 发送稿
│       │   │   ├── cli.py  # music-auto 统一命令入口，分发 prepare / archive / verify / stats 等子命令
│       │   │   ├── common.py  # 跨命令复用纯函数：歌名与词元、时长与摘要、媒体校验与原子 IO
│       │   │   ├── config.py  # 集中管理流水线目录布局、数据文件名与业务阈值
│       │   │   ├── daily_check.py  # daily_tracks.json 每日曲目模板只读校验（不修改原文件）
│       │   │   ├── lyric_stats.py  # 歌词高频词统计与避重复参数化 CLI
│       │   │   ├── ngram_check.py  # 歌词历史 ngram 查重（中文连续 12 字 / 英文连续 5 词，句内匹配）
│       │   │   ├── prepare.py  # 单首生成前预处理：取每日定稿提示词、拼接音色增强、写出发送稿与定稿歌词
│       │   │   └── verify.py  # 指定日期全量终检：三目录文件数、meta 必填字段、文件头/大小与歌词一致性
│       │   ├── uploader/  # 批量上传模块（原便携版）：番茄批量填表上传与腾讯音乐人上传 Provider
│       │   │   ├── logs/  # 上传模块历史运行日志目录（按时间戳 .log 增长，不逐一列举）
│       │   │   ├── tencent/  # 腾讯音乐人上传脚本包
│       │   │   │   ├── __init__.py  # 腾讯音乐人上传脚本包声明
│       │   │   │   └── auto_upload.py  # 腾讯音乐人原创作品批量上传助手（Playwright 自动化）
│       │   │   ├── adapter.py  # 批量上传适配层：封装 upload_songs.py / login.py 调度、协作式挂起与断点续传
│       │   │   ├── login.py  # 首次登录 / 绑定账号：打开专用小窗口，手机号+验证码登录并保存登录态
│       │   │   ├── session.py  # 上传会话探测与进度同步（纯标准库，不派生子进程、不关闭浏览器）
│       │   │   ├── tencent_provider.py  # 腾讯音乐人上传 Provider：工作台协议适配与配置读写
│       │   │   └── upload_songs.py  # 番茄音频创作平台（novelfm.com）成品发行批量自动填表上传脚本
│       │   └── __init__.py  # 业务模块层包声明
│       ├── services/  # 预留业务服务层占位目录（当前跨模块编排由 api/routes 与 core/ 实现）
│       │   └── __init__.py  # 业务服务层占位包声明（看板、跨模块编排）
│       ├── __init__.py  # 主包声明：定义业务闭环（出歌流水线 → 批量上传 → 数据采集 → 反馈提质）
│       └── main.py  # 桌面入口（PyInstaller 打包目标）：解析业务根、加单实例锁、后台启动本机 FastAPI、健康探活后用 pywebview 开窗
├── tests/  # 测试目录：单元测试、API 冒烟、端到端与沙箱集成测试（均使用临时目录，不触碰真实数据）
│   ├── smoke_api.py  # API 冒烟测试：直接 ASGI 调用，不依赖 httpx/TestClient
│   ├── smoke_pause.py  # 上传挂起/继续端到端验证（需工作台服务运行，手工执行）
│   ├── test_accounts.py  # 平台账号单测：仅真实登录写入、历史用户名去重与检测进程隐藏控制台
│   ├── test_atomic_state.py  # 跨进程批次状态原子读写与 WinError 5 根治验证
│   ├── test_config.py  # 配置层单元测试：不读写真实用户配置
│   ├── test_creator.py  # 创作模块单测：设置脱敏、定稿读取、查重、DeepSeek 写词（本地 mock）与预览编辑
│   ├── test_creator_recovery.py  # 创作三层加固回归测试：浏览器驱动重试、启动期可重试保留、一键重试与子进程自检
│   ├── test_daily_platforms.py  # 每日定稿三平台分类引擎与 API 回归测试（全部使用临时目录）
│   ├── test_daily_tracks.py  # 每日定稿歌曲：提示词解析与歌名替换口径单测（不改动真实数据）
│   ├── test_integration.py  # 集成测试：API 全端点与异步任务链路（只读/预演命令，需先启动服务）
│   ├── test_internal_paths.py  # 内部化约束回归测试：源码与 web/dist 不得出现外部项目路径兜底，业务根唯一
│   ├── test_jobs.py  # 任务状态机单元测试：不启动真实子进程
│   ├── test_library_add.py  # 作品库添加歌曲全链路 API 集成测试（独立临时 root + 独立端口）
│   ├── test_library_ops.py  # 作品库/创作成品库删除同步与歌词字数、平台上限检测单测（临时目录）
│   ├── test_model_quota.py  # 模型今日额度标注、自动切换与手动选择模型单测（仅临时业务根）
│   ├── test_process_env.py  # 子进程干净环境构造与宿主/沙箱变量过滤回归测试
│   ├── test_providers.py  # 三外部平台 Provider 归一化与隔离测试（临时 home，不触碰真实登录态）
│   ├── test_qishui_provider.py  # 汽水 Provider 契约测试（临时业务根 + mock HTTP，不触碰真实登录态与报表）
│   ├── test_single_instance.py  # 单实例锁回归测试（同进程内互斥体验证，不启动窗口或服务）
│   ├── test_tencent_uploader.py  # 腾讯上传 Provider 工作台协议测试（临时 home + mock）
│   ├── test_upload_folder.py  # 上传自定义文件夹：路径校验、素材预检与接口透传单测（仅临时目录）
│   └── test_uploader_reconnect.py  # 上传任务重连与进度同步回归测试（仅临时目录，不杀进程、不关浏览器）
├── web/  # Vue 3 前端工程（Vite 构建，产物由后端静态挂载）
│   ├── dist/  # 前端构建产物（npm run build 生成，由后端静态挂载；哈希文件名随构建变化，不逐一列举）
│   │   ├── assets/  # 打包后的 JS 与 CSS 资源（index-*.js / index-*.css，哈希文件名不逐一列举）
│   │   └── index.html  # 构建入口 HTML
│   ├── src/  # Vue 3 前端源码目录
│   │   ├── components/  # 通用 UI 组件目录
│   │   │   └── UiSelect.vue  # 自定义下拉选择组件（主题适配、键盘操作与点击外部关闭）
│   │   ├── api.js  # 统一 API 客户端：封装 fetch 请求与错误处理，对接后端全部 /api 接口
│   │   ├── App.vue  # 主界面单文件组件：自绘标题栏、侧边导航、卡片式工作区（总览/作品库/创作/生产流程/系统）与主题切换
│   │   └── main.js  # 前端入口：创建 Vue 应用并挂载 App.vue
│   ├── index.html  # Vite 前端 HTML 入口：挂载 Vue 应用
│   ├── package.json  # 前端依赖与脚本声明（Vue 3、Vite、@vitejs/plugin-vue；dev / build / preview）
│   └── vite.config.js  # Vite 配置：相对路径 base、输出到 dist、开发代理 /api 到 127.0.0.1:8899
├── .gitignore  # Git 忽略规则：排除虚拟环境、依赖目录、构建产物、运行时数据与登录态凭据，防止隐私入库
├── pyproject.toml  # Python 项目元数据与依赖声明（FastAPI / uvicorn / pydantic / pywebview），含 setuptools 包发现与 pytest 配置
└── README.md  # 项目说明文档：界面功能、快速开始、目录结构、设计原则、配置说明与已知限制
```

### 不展开的内容与原因

- `.venv/`：Python 虚拟环境，本机依赖副本，体积大且随环境变化，不入库。
- `src/music_workbench/modules/collector/node_modules/`：采集模块自包含的 Node 第三方依赖（playwright 等），不逐一列举。
- `**/__pycache__/`：Python 字节码缓存，运行时自动重建。
- `build/MusicWorkbench_prev*`、`build/MusicWorkbench_old*_moved/`：历史版本备份与暂存打包目录，仅供回滚，不属于当前源码。
- `logs/`、`data/`、`exports/`、`reports/` 中按日期、平台、批次增长的运行日志、采集产物、登录态与成品文件：属于用户运行时数据，含本机凭据，不入库也不逐一枚举。
- `runtime/node/`、`runtime/python/`、`release/MusicWorkbench/_internal/`：自带运行时与打包依赖，仅说明顶层结构与用途。

### 顶层目录职责总表

| 路径 | 类型 | 职责 |
| --- | --- | --- |
| `src/music_workbench/` | 后端源码 | 工作台主包：`main.py` 桌面入口 + `api/` 接口 + `config/` 配置 + `core/` 公共能力 + `modules/` 四大业务模块 + `services/` 预留占位 |
| `web/` | 前端工程 | Vue 3 + Vite 单页应用，卡片式工作区与自绘标题栏；`dist/` 为打包后由后端静态挂载的产物 |
| `tests/` | 测试 | 22 个单元测试、API 冒烟、端到端与沙箱集成测试，全部使用临时目录或 mock，不触碰真实数据 |
| `packaging/` | 构建脚本 | `build_exe.py` 调用 PyInstaller 生成 onedir 桌面程序 |
| `runtime/` | 自带运行时 | 自带 `node.exe` 与 Python 解释器及依赖，供采集/上传等子进程使用，避免依赖系统环境 |
| `config/` | 本地配置目录 | 预留空目录；实际用户配置保存在 `%APPDATA%\MusicWorkbench\settings.json` |
| `docs/` | 文档目录 | 预留空目录，存放后续补充的项目文档 |
| `data/` | 运行数据 | 登录态（`auth/`）、账号与任务历史、各模块运行数据（`collector/`、`creator/`、`uploader/`）与流水线原始素材（`raw/`） |
| `exports/` | 成品导出 | 按日期的歌曲/封面/歌词成品批次，以及 `creator/<批次ID>/` AI 创作成品 |
| `reports/` | 统计报表 | `lyric_stats/` 歌词词频统计、历史歌名与词根黑名单 |
| `logs/` | 统一日志 | 按天分模块日志、`jobs.jsonl` 任务流水、`runs/` 单次任务日志与历史界面检查截图 |
| `build/` | 构建中间产物 | PyInstaller 规格文件与当前构建缓存；历史 `MusicWorkbench_prev*` 备份不展开 |
| `release/` | 分发产物 | `MusicWorkbench/MusicWorkbench.exe` 与 `_internal/` 依赖，需整目录分发 |
| `.gitignore` | 版本控制 | 排除依赖、构建产物、运行时数据与登录态凭据 |
| `pyproject.toml` | 项目元数据 | Python 依赖、控制台入口、包发现与 pytest 配置 |
| `README.md` | 项目文档 | 界面功能、快速开始、目录结构、设计原则、配置说明与已知限制 |

### 关键模块说明

#### 1. `api/routes/*.py` —— HTTP 路由（8 个文件）

| 文件 | 主要路径前缀 | 职责 |
| --- | --- | --- |
| `accounts.py` | `/api/accounts` | 平台账号：仅保存真实登录识别的昵称，提供登录、昵称探测与历史清理 |
| `creator.py` | `/api/creator` | 创作台：选项/模型/额度、设置与连通性测试、批次队列、暂停/继续/停止/重试、预览编辑、报告与同步作品库 |
| `daily_tracks.py` | `/api/daily-tracks` | 每日定稿：曲目与提示词读写、三平台分类、设置；写回前自动备份并原子替换 |
| `dashboard.py` | `/api/dashboard`、`/api/library` | 总览播放指标卡、趋势与作品状态；作品库按天限量查询与歌曲增删 |
| `modules.py` | `/api/collector`、`/api/pipeline`、`/api/uploader` | 采集抓数/登录/报表、出歌流水线执行、上传清单/会话重连/挂起/后台窗口控制 |
| `music_search.py` | `/api/library/search-music`、`/api/library/audio` | 作品库只读歌曲搜索与受控音频流（扩展名白名单 + 路径归属校验） |
| `system.py` | `/api/health`、`/api/settings`、`/api/root`、`/api/jobs` | 健康检查、配置读写、任务查询/日志/取消与历史清理 |
| `__init__.py` | — | 路由包声明 |

#### 2. `core/*.py` —— 公共核心能力（10 个文件）

| 文件 | 职责 |
| --- | --- |
| `__init__.py` | 核心能力层包声明，导出进程封装、任务状态机与日志总线公共接口 |
| `daily_platforms.py` | 每日定稿曲目三平台分类引擎（汽水音乐 / 番茄音乐 / 腾讯系） |
| `jobs.py` | 任务状态机与任务管理器：登记、异步执行、取消、日志查询与历史留痕 |
| `library_ops.py` | 作品库与创作成品库统一读取统计与安全删除（双向同步），歌词字数与平台上限检测 |
| `logbus.py` | 日志总线：汇集各模块运行日志，按天分模块落盘并写入 `jobs.jsonl` 与 `runs/` |
| `process.py` | 子进程统一封装：异步执行、超时、取消与实时输出回调 |
| `process_env.py` | 子进程干净环境构造：过滤宿主 IDE / 沙箱注入变量 |
| `single_instance.py` | 跨进程单实例锁（Windows 命名互斥体 + 用户目录文件锁兜底） |
| `upload_folder.py` | 上传自定义文件夹路径规范化、可读性与素材预检（只读） |
| `window_theme.py` | Windows 无边框窗口主题控制，使 DWM 标题栏跟随应用深浅色 |

#### 3. `collector/providers/*.py` —— 采集平台 Provider（7 个文件）

| 文件 | 对应平台 / 职责 |
| --- | --- |
| `__init__.py` | Provider 注册表（L1 唯一事实源），统一暴露平台能力、状态、采集与报表元数据 |
| `base.py` | Provider 统一契约与公共工具：采集接口、数据根目录与输出归一化规范 |
| `fanqie.py` | 番茄音频：保留既有 Node 采集器路径与列名口径 |
| `field_meta.py` | 采集报表字段释义与口径提示（唯一事实源），供前端「最近报表」展示 |
| `migu.py` | 咪咕音乐：调用 `py/migu_stats.py` 并归一化输出 |
| `qishui.py` | 汽水音乐人：真实登录态校验、统计快照落盘与字段元数据暴露 |
| `tencent.py` | 腾讯音乐人：调用 `py/tme_stats.py` 并归一化播放口径 |

#### 4. `modules/` 四大业务模块对照

| 模块 | 适配入口 | 主要子目录 | 数据落点 |
| --- | --- | --- | --- |
| `pipeline/` | `adapter.py`、`cli.py` | `webapi/`（历史独立本地 Web API） | `data/`、`data/raw/`、`exports/<日期>/`、`reports/lyric_stats/` |
| `collector/` | `adapter.py`、`providers/` | `core/`、`platforms/`、`py/`、`scripts/` | `data/collector/platforms/<平台ID>/`、`data/auth/` |
| `uploader/` | `adapter.py`、`session.py`、`tencent_provider.py` | `tencent/` | `data/uploader/`、`data/auth/` |
| `creator/` | `service.py`、`worker.py` | 无（单包内按职责分文件） | `data/creator/`、`exports/creator/<批次ID>/` |

#### 5. `tests/*.py` —— 测试清单（22 个文件）

| 文件 | 覆盖内容 |
| --- | --- |
| `smoke_api.py` | API 冒烟测试：直接 ASGI 调用，不依赖 httpx/TestClient |
| `smoke_pause.py` | 上传挂起/继续端到端验证（需工作台服务运行，手工执行） |
| `test_accounts.py` | 平台账号：仅真实登录写入、历史用户名去重与检测进程隐藏控制台 |
| `test_atomic_state.py` | 跨进程批次状态原子读写与 WinError 5 根治验证 |
| `test_config.py` | 配置层单元测试：不读写真实用户配置 |
| `test_creator.py` | 创作模块：设置脱敏、定稿读取、查重、DeepSeek 写词（本地 mock）与预览编辑 |
| `test_creator_recovery.py` | 创作三层加固：浏览器驱动重试、启动期可重试保留、一键重试与子进程自检 |
| `test_daily_platforms.py` | 每日定稿三平台分类引擎与 API 回归测试（临时目录） |
| `test_daily_tracks.py` | 每日定稿提示词解析与歌名替换口径单测（不改动真实数据） |
| `test_integration.py` | 集成测试：API 全端点与异步任务链路（只读/预演命令，需先启动服务） |
| `test_internal_paths.py` | 内部化约束回归：源码与 `web/dist` 不得出现外部项目路径兜底，业务根唯一 |
| `test_jobs.py` | 任务状态机单元测试：不启动真实子进程 |
| `test_library_add.py` | 作品库添加歌曲全链路 API 集成测试（独立临时 root + 独立端口） |
| `test_library_ops.py` | 作品库/创作成品库删除同步与歌词字数、平台上限检测单测 |
| `test_model_quota.py` | 模型今日额度标注、自动切换与手动选择模型单测 |
| `test_process_env.py` | 子进程干净环境构造与宿主/沙箱变量过滤回归测试 |
| `test_providers.py` | 三外部平台 Provider 归一化与隔离测试（临时 home） |
| `test_qishui_provider.py` | 汽水 Provider 契约测试（临时业务根 + mock HTTP） |
| `test_single_instance.py` | 单实例锁回归测试（同进程内互斥体验证） |
| `test_tencent_uploader.py` | 腾讯上传 Provider 工作台协议测试（临时 home + mock） |
| `test_upload_folder.py` | 上传自定义文件夹：路径校验、素材预检与接口透传单测 |
| `test_uploader_reconnect.py` | 上传任务重连与进度同步回归测试（仅临时目录，不杀进程、不关浏览器） |

---

## 三、设计原则

1. **公共能力下沉**：进程调度、任务状态、日志、配置集中在 `core/` 和 `config/`，四个业务模块（pipeline / collector / uploader / creator）复用。
2. **模块隔离**：四模块源码各自独立目录，pipeline / collector / uploader 通过 `adapter.py`（creator 通过 `service.py` / `worker.py`）对接工作台，互不侵入。
3. **数据全部内部化**：业务根与各模块数据根统一落在 `<project-root>` 内（`data/`、`data/collector/`、`data/creator/`、`data/uploader/`、`exports/`、`exports/creator/`、`reports/`），不再依赖外部项目目录或静默回退。
4. **配置驱动**：所有硬编码盘符收敛到统一配置中心，支持用户级持久化 + 环境变量覆盖。
5. **安全**：采集/流水线/上传参数白名单校验；自动提交需显式确认；Cookie 不入库。

---

## 四、配置说明

用户配置位于 `%APPDATA%\MusicWorkbench\settings.json`：
- `root`：业务根（默认 `<project-root>`）
- `modules.<id>.data_root`：各模块数据根（留空则使用业务根内部约定目录）
- `runtime.node` / `runtime.python`：运行时路径（留空用自带 runtime）
- `cookie_file`：登录态文件（默认 `<root>\data\cookie.txt`）
- `exports_root`：素材导出根（默认取 pipeline 的 exports）
- `pace.*`：上传速度控制

环境变量（优先级高于配置）：
- `MUSIC_WORKBENCH_ROOT`：业务根
- `COLLECTOR_PLATFORMS_DIR`：采集模块平台目录
- `UPLOADER_HOME` / `UPLOADER_COOKIE` / `UPLOADER_EXPORTS_ROOT`：上传模块路径注入

---

## 五、已知限制

- 上传模块依赖 playwright 的浏览器内核（系统 `%LOCALAPPDATA%\ms-playwright`），目标机器需预先安装；工作台自带 Python 运行时含 playwright 包，但浏览器内核需单独装或用系统 Edge/Chrome。
- 采集/上传涉及真实平台登录，Cookie 过期需在工作台点「重新登录」。
- 打包为 onedir（非单文件），`release/MusicWorkbench/` 整个目录需一起分发。
