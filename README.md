# SmartScheduler 智能排课系统

基于 PySide6 + SQLite 的 Windows 桌面排课软件。PRD（P0 / P1 / P2）全部功能均已实现，提供源码与免安装单文件 EXE 两种运行方式。

> 本项目迁移自 `D:\Workbuddy\SmartScheduler`，源目录保持原样作为回退。文档中的路径已适配为新位置 `D:\Project\smart-scheduler`。

## 快速开始

| 方式 | 操作 |
|---|---|
| **直接运行（推荐）** | 双击 `dist\SmartScheduler.exe`。无需安装 Python 或任何依赖，无控制台黑窗。首次启动自动建库并生成示例课表。 |
| 源码调试 | `cd D:\Project\smart-scheduler` 后执行 `python src/main.py`（需 Python 3.10+ 与 `requirements.txt` 依赖）。 |
| 重新打包 | 双击 `tools\build.bat`：检查依赖 → 编译检查 → PyInstaller `--onefile --windowed` → 输出 `dist\SmartScheduler.exe`。 |

> 数据库、导出文件、日志写在 exe 同级的 `data\` 目录（源码运行时写在项目根 `data\`）。可通过环境变量 `SMART_SCHEDULER_HOME` 指定其他可写目录。

## 目录结构

| 路径 | 用途 |
|---|---|
| `src/` | 源码根：`main.py`、`core/`（引擎/校验/DB/Excel/PDF/H5）、`ui/`（13 页面+组件）、`assets/`（SVG/ICO）、`data/templates/` |
| `assets/Excel导入模板/` | 9 个 Excel 导入模板与使用说明（用户下载/软件内置模板） |
| `tools/build.bat` | 一键重新打包脚本（维护者） |
| `tests/` | 自检脚本 `selfcheck.py`、集成自检 `_selftest.py`、`selfcheck.json`、13 张界面截图 |
| `dist/` | `SmartScheduler.exe`（本地保留，Git 排除） |
| `build/` | PyInstaller 中间物（本地保留，Git 排除大件） |
| `docs/` | 需求文档、使用说明书 PDF、AI 接管文档、开发文档、版本总览 |
| `releases/v1.0.0/` | 版本快照源码/文档、校验和、EXE（Git 排除）、VERSION.md |

## 文档索引

- [AI 接管文档](docs/AI_HANDOFF.md) — 零上下文 AI 的入口与完整规则
- [开发文档](docs/开发文档.md) — 架构、模块职责、构建与自检
- [版本总览](docs/版本总览.md) / [CHANGELOG.md](CHANGELOG.md)
- [需求文档](docs/需求文档.md) — PRD 原文
- [使用说明书](docs/使用说明书.pdf) — 39 页图文说明书
- [模板使用说明](assets/Excel导入模板/模板使用说明.md)

## 功能概览（PRD P0/P1/P2 全部实现）

基础数据管理（学期/作息/年级班级教师学生/课程教室/教学计划/Excel 批量导入）、排课规则（6 类硬约束 + 禁排/预排/连堂/偏好/互斥）、自动排课引擎（构造→修复→软约束优化，50 班压力测试 11.3 秒）、课表查看与拖拽调课（冲突检测/强排/锁定/撤销/日志）、发布回滚与导出（Excel/PDF/批量/H5 移动端）、统计报表（教师课时/班级课时/教室使用率/冲突统计）。

## 自检

```bash
python tests/selfcheck.py
```

本机只做静态检查与 `compileall` 语法校验；GUI 集成自检需安装依赖后运行 `tests/_selftest.py`（详见 `docs/AI_HANDOFF.md`，当前标注待确认）。

## 大文件说明

`dist/SmartScheduler.exe`（72.5 MB）、`releases/v1.0.0/SmartScheduler-v1.0.0.exe`（72.5 MB）、`build/SmartScheduler.pkg`（72.2 MB）**在本地保留但被 `.gitignore` 排除**，不进 Git 仓库；其 SHA-256 记录在 `releases/v1.0.0/SHA256SUMS.txt` 与文档中。

## 版本

当前 `v1.0.0`（2026-11-25，作者郗旺）。详见 [版本总览](docs/版本总览.md)。
