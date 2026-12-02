# AI 接管文档

> 适用对象：零上下文的 AI 或新维护者。目标：30 分钟内定位入口、构建、运行、测试。
> 本文档基于 2026-12-02 对旧项目 `D:\Workbuddy\SmartScheduler` 的实际勘察生成；GUI 运行时相关结论本机无法验证，已标注「待确认」。

## 0. 30 秒速览

- **项目**：SmartScheduler 智能排课系统 — PySide6 + SQLite 的 Windows 桌面排课软件，PRD P0/P1/P2 全部实现。
- **技术栈**：Python 3.10+（实测 3.14）、PySide6 ≥6.6、openpyxl、reportlab、PyInstaller；无 Web 前端、无数据库服务器。
- **入口**：源码 `src/main.py`；打包产物 `dist/SmartScheduler.exe`（72.5 MB，免安装双击运行）。
- **核心模块**：`core/engine.py`（排课引擎）、`core/validator.py`（6 类硬约束）、`core/db.py`（SQLite）、`core/service.py`（版本/调课/发布）、`ui/`（13 页面）。
- **数据目录**：exe 同级 `data/`（源码态项目根 `data/`），可用 `SMART_SCHEDULER_HOME` 覆盖。
- **构建**：`tools\build.bat` → PyInstaller `--onefile --windowed`；`python -m compileall -q src` 做语法校验。
- **测试**：`python tests/selfcheck.py`（六场景静态）；`tests/_selftest.py`（23 项集成，需 GUI 依赖）。
- **版本**：`1.0.0`（2026-11-25），UI 三处 + `VERSION.md` 同步。
- **硬约束**：已发布版本禁止课表改动；强排必须留警告日志；大文件不入库；改代码前须获用户明确同意（项目协作约定）。

## 1. 文档来源与差异说明

| 文档 | 判定 | 处理 |
| --- | --- | --- |
| `README.md`（旧，14KB） | **部分可用，接近可用** | 迁移并适配路径为新位置；覆盖快速开始、目录结构、PRD 逐条实现位置、示例数据、自检结果、技术说明、v1.0.0 补充 |
| `需求文档.md`（PRD 原文） | 可用 | 迁移为 `docs/需求文档.md` 原样保留 |
| `使用说明书.pdf`（39 页） | 可用 | 迁移为 `docs/使用说明书.pdf`（含 13 张真实截图） |
| `Excel导入模板/模板使用说明.md` | 可用 | 迁移为 `assets/Excel导入模板/模板使用说明.md` |
| `版本控制/VERSION.md` | 可用 | 迁移为 `releases/v1.0.0/VERSION.md` |
| 缺口：`AI_HANDOFF.md` 入口、集中代码地图与调用链、构建/自检命令的预期结果集中列出、版本策略与发布流程、结构化决策记录、已知坑汇总、验收清单统一位置 | — | 由本文档与 `开发文档.md`、`版本总览.md`、`CHANGELOG.md` 补齐 |

**差异**：旧 README 中的路径 `D:\WorkBuddy\SmartScheduler` 已适配为 `D:\Project\smart-scheduler`；其余内容保留。

## 2. 业务硬约束（不能改 / 改前必须确认）

1. **改代码前须获用户明确同意**（项目协作约定，与用户长期要求一致）。不要擅自扩大改动范围；未实机联调的改动必须如实说明。
2. **已发布版本禁止改动**：`ScheduleService.publish()` 标记「已发布」后禁止一切课表改动；需改则先回滚或新建草稿。
3. **强排留痕**：强排允许冲突放置但必须写 `warn_log`，界面红色边框与警告日志不可省略。
4. **约束优先级**：6 类硬约束（教师/班级/教室冲突、课时守恒、容量、类型匹配）必须满足；软约束在可行解上优化。引擎构造期即校验。
5. **路径双态**：`resource_path()` 读只读资源（打包态 `_MEIPASS`、源码态 `src/`）；`data_dir()` 写可写数据（打包态 exe 同级 `data/`、源码态项目根 `data/`），支持 `SMART_SCHEDULER_HOME`。不要用绝对路径硬编码。
6. **版本四处同步**：`ui/main_window.py`、`ui/pages/dashboard.py`、`ui/pages/settings_page.py` 的 `v1.0.0` + `VERSION.md`；改版本须同步文档。
7. **Excel 模板一致性**：软件内「下载模板」与 `assets/Excel导入模板/` 外部副本内容一致，改动需同步。
8. **PDF 字体**：reportlab 内置 `STSong-Light` CID 字体，不需要用户安装字体；不要改成系统字体依赖。
9. **H5 只读**：内置服务绑定 `0.0.0.0`，只读无写接口；关闭页面或程序即停止。不要加写接口。
10. **大文件不入库**：`*.exe`/`*.pkg`/`*.pyz`/`__pycache__`/`data/*.db` 已由 `.gitignore` 排除，仅记 SHA-256。本地保留副本以维持可运行性。
11. **撤销与日志**：30 步撤销栈；调课日志记录操作人/时间/原位置/新位置/原因；学号与版本 ID 删除后不重用。
12. **版本只增不改**：禁止覆盖 `releases/vX.Y.Z/`；归档脚本同版本已存在时报错退出。
13. **旧项目零改动**：`D:\Workbuddy\SmartScheduler` 保持原样作为回退源。

## 3. 代码地图

```
smart-scheduler/
├── README.md / CHANGELOG.md / requirements.txt / .gitignore
├── src/                         源码根（74 文件与旧源码逐字节一致）
│   ├── main.py                  入口（QApplication + 全局异常兜底）
│   ├── core/
│   │   ├── paths.py             resource_path / app_dir / data_dir / SMART_SCHEDULER_HOME
│   │   ├── db.py                SQLite 建表、CRUD、日志、示例数据
│   │   ├── domain.py            数据快照与领域模型
│   │   ├── engine.py            排课引擎：构造 → 修复 → 软约束优化
│   │   ├── validator.py         6 类硬约束 + 软约束校验
│   │   ├── service.py           版本/调课/撤销/发布回滚/统计业务层
│   │   ├── grid.py              课表网格、待排池、周次过滤
│   │   ├── excel_io.py          Excel 模板、批量导入、课表与报表导出
│   │   ├── pdf_export.py        A4 横向 PDF（内置中文字体）
│   │   └── h5.py                本地只读 H5 课表服务
│   ├── ui/                      theme.py / context.py / main_window.py / pages(13) / widgets
│   ├── assets/                  30+ SVG 图标 + app.ico/app.png
│   └── data/templates/          内置 Excel 导入模板
├── assets/Excel导入模板/         9 个模板外部副本 + 使用说明（用户/软件）
├── tools/build.bat              PyInstaller 一键打包（维护者）
├── tests/                       selfcheck.py / _selftest.py / selfcheck.json / screenshots(13)
├── dist/SmartScheduler.exe      免安装单文件（本地保留，Git 排除）
├── build/                       PyInstaller 中间物（本地保留，Git 排除大件）
├── docs/                        需求文档.md / 使用说明书.pdf / 开发文档.md / AI_HANDOFF.md / 版本总览.md
└── releases/v1.0.0/             源码快照 + 文档快照 + SHA256SUMS + 功能说明 + EXE + VERSION.md
```

### 调用链

`main.py` → `ui/main_window.py` → `ui/pages/*.py` → `ui/widgets/*.py` → `core/service.py` → `core/{db,engine,validator,excel_io,pdf_export,h5}.py`；资源经 `core/paths.py` 解析。

## 4. 完整规则（构建 / 运行 / 测试）

### 4.1 构建

```bash
python -m compileall -q src       # 语法校验，无需 GUI 依赖
tools\build.bat                   # PyInstaller --onefile --windowed → dist/SmartScheduler.exe
```

`build.bat` 步骤：检查 Python → 按需装依赖 → `compileall` → PyInstaller（ `--clean --onefile --windowed`、`--add-data assets`、`--add-data templates`、`--hidden-import PySide6.QtSvg` 等）→ 校验 EXE 存在。

### 4.2 运行（待确认：本机无 PySide6 等 GUI 依赖）

```bash
# 方式一：双击 dist/SmartScheduler.exe（无需 Python）
# 方式二：源码调试
cd D:\Project\smart-scheduler
python src/main.py
```

预期：首次启动自动建库并写入示例数据（6 班/12 教师/10 教室/72 计划/180 节）；首页「概览」显示开发者郗旺、QQ 2392901134、v1.0.0；13 个页面可切换。

### 4.3 测试

```bash
python tests/selfcheck.py         # 六场景静态自检（本机可执行）
python tests/_selftest.py         # 23 项集成自检（需 GUI 依赖，待确认）
```

六场景：① Python 语法与入口完整性 ② 路径引用可达 ③ 大文件哈希记录完整 ④ 敏感文件排除 ⑤ 版本号一致性 ⑥ 文档与归档完整性。预期 `6/6 PASS`。历史集成自检记录：`tests/selfcheck.json`（23/23）。

## 5. 决策记录

| # | 决策 | 依据 | 默认值 | 风险 |
| --- | --- | --- | --- | --- |
| 1 | 项目名/仓库名 `smart-scheduler` | 项目名 SmartScheduler 转小写连字符 | 同上 | 与现有 7 仓库无同名（已确认） |
| 2 | 版本 `1.0.0` | VERSION.md + UI 三处硬编码 + README 一致 | 1.0.0 | 低 |
| 3 | 源码零路径适配 | `paths.py` 兼容打包/源码双态，代码中无硬编码 D:\WorkBuddy | 原样复制 | 低 |
| 4 | 大文件本地保留、Git 排除、只记 SHA-256 | 216MB 大件 + GitHub 单文件 100MB 限制 | 排除并记哈希 | 中：clone 后需从旧目录或分发渠道取 EXE |
| 5 | `__pycache__` 保留本地、Git 排除 | 用户拒绝删除操作，未做任何删除 | `.gitignore` 排除 | 低 |
| 6 | 自检仅 compileall + 静态 | 用户选择不动全局 Python 环境 | GUI 集成标待确认 | 中：需在有依赖环境复跑 23 项 |
| 7 | 文档计划：部分可用 → 迁移适配 + 补缺口 | 旧 README 质量高但缺 AI 入口与结构化记录 | 新生成 `AI_HANDOFF.md` | 低 |
| 8 | 仓库私有、中文描述、个人账号 `wainiyc` | 用户确认稿；github-pat 连接器 | 私有 / 个人 | 低 |
| 9 | 自检脚本复用框架适配 | 用户确认 | 6 场景，版本 1.0.0 | 低 |

## 6. 已知坑

1. **已发布版本锁定**：改动前必须回滚或新建草稿，否则所有课表操作被拒。
2. **强排留痕**：强排会留下警告与日志，不能跳过。
3. **浏览器缓存类比（界面）**：`Ctrl+F5` 在旧 README 中针对 Web，桌面端改代码后需重启程序；QSS 缓存可能导致样式不刷新。
4. **H5 防火墙**：绑定 `0.0.0.0`，同网手机访问可能被系统防火墙拦截，需允许 Python/SmartScheduler 访问专用网络。
5. **数据目录**：exe 运行数据在 exe 同级 `data/`，源码运行在项目根 `data/`；找不到数据时先确认运行方式。
6. **恢复初始状态**：关闭程序后删除 `data/scheduler.db`（exe 运行时为 `dist/data/scheduler.db`），再次启动重建。
7. **示例数据不含大量学生**：避免与真实名单混淆，需自行录入或 Excel 导入。
8. **版本四处同步**：改版本漏改任一处会导致界面显示不一致。
9. **Excel 模板同步**：软件内置模板与外部 `assets/Excel导入模板/` 副本需一致。
10. **大文件不入库**：clone 后 EXE 不在仓库，需从旧目录或分发渠道获取；本地副本已保留。
11. **`__pycache__` 保留**：用户拒绝删除，本地有 5 个缓存目录，已 Git 排除，不影响运行。
12. **本机验证缺口**：无 PySide6 依赖，未跑 GUI 集成自检，标注待确认。

## 7. 常见任务 Recipe

| 任务 | 步骤 |
| --- | --- |
| 新增功能页面 | 在 `src/ui/pages/` 新建页面模块 → `ui/main_window.py` 注册导航 → `ui/context.py` 刷新信号 |
| 修改排课算法 | `core/engine.py` 构造/修复/软约束三段；改动后跑 `tests/_selftest.py` 23 项回归 |
| 调整硬约束 | `core/validator.py` 6 类校验；注意引擎构造期即校验，改动影响排课结果 |
| 新增导入模板 | `src/data/templates/` 增模板 + `assets/Excel导入模板/` 同步外部副本 + `core/excel_io.py` 映射 |
| 重新打包 | 双击 `tools/build.bat`，确认 `dist/SmartScheduler.exe` 更新 |
| 恢复初始数据 | 关闭程序 → 删除 `data/scheduler.db` → 重启自动重建示例 |
| 发布新版本 | 先获用户批准 → 四处版本号同步 → 更新 CHANGELOG/版本总览/本文档 → `python tests/selfcheck.py --archive X.Y.Z` → 跑自检 → 提交推送 |
| 接手检查 | 读本文件 0–2 节 → 跑 `python tests/selfcheck.py` → 核对 `docs/使用说明书.pdf` |

## 8. 验收清单

- [x] `src/` 与旧源码逐字节一致（74 文件，排除 pycache）
- [x] 9 个 Excel 模板、13 张截图、23 项自检记录全部迁移
- [x] 两份 EXE 与 PyInstaller pkg 本地保留，SHA-256 记录
- [x] `docs/AI_HANDOFF.md` 存在且覆盖 9 个必备章节
- [x] 旧 README/PRD/PDF 全部迁移，给出可用性判定与缺口
- [x] 六场景静态自检可执行（结果见执行报告）
- [x] `compileall` 语法校验通过（结果见执行报告）
- [ ] GUI 集成自检 23 项（待确认：本机无 PySide6 依赖）
- [x] 版本号 `1.0.0` 一致
- [x] `*.exe`/`*.pkg`/`__pycache__`/`data/*.db` 已由 `.gitignore` 排除
- [x] 归档目录 `releases/v1.0.0/` 已生成且含校验和
- [x] 旧项目基线校验和未变

## 9. 交接清单

- [x] 项目目标、技术栈、目录地图、模块职责已记录
- [x] 构建/运行/测试命令及预期结果已记录（GUI 运行时待确认）
- [x] 改代码前须批准、未实机联调须声明的约定已显化
- [x] 业务硬约束、已知坑、不能改的地方已记录
- [x] 版本策略（四处同步）与发布流程已记录
- [x] 决策记录（依据/默认值/风险）已记录
- [ ] 接手人需在有 PySide6 等依赖的环境复跑 23 项集成自检与 GUI 冒烟，回填结果
- [ ] `__pycache__` 目录因用户拒绝删除而保留本地，如需清理须用户明确授权
