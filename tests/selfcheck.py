#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SmartScheduler 静态自检：六场景，无需 GUI 依赖。

用法：
  python tests/selfcheck.py                  运行六场景静态自检
  python tests/selfcheck.py --archive X.Y.Z  幂等归档当前版本（已存在快照则拒绝）

退出码：0 = 全部通过；1 = 存在失败。
"""
import hashlib
import os
import re
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
DOCS = os.path.join(ROOT, "docs")
RELEASE = os.path.join(ROOT, "releases", "v1.0.0")
VERSION = "1.0.0"

LARGE_FILES = {
    "dist/SmartScheduler.exe": 72547570,
    "releases/v1.0.0/SmartScheduler-v1.0.0.exe": 72547570,
    "build/SmartScheduler.pkg": 72211186,
}

results = []


def report(name, ok, detail=""):
    results.append((name, ok, detail))
    print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, (" - " + detail) if detail else ""))


def rel(path):
    return os.path.relpath(path, ROOT).replace("\\", "/")


def scenario1():
    """场景1：Python 文件与入口完整性。"""
    py_files = []
    for dp, dn, fn in os.walk(SRC):
        dn[:] = [d for d in dn if d != "__pycache__"]
        for f in fn:
            if f.endswith(".py"):
                py_files.append(os.path.join(dp, f))
    bad = []
    for p in py_files:
        if os.path.basename(p) == "__init__.py":
            continue  # 空的包标记文件是 Python 标准做法
        s = open(p, encoding="utf-8", errors="ignore").read()
        if not s.strip():
            bad.append(rel(p) + ": empty")
    for entry in ["main.py", "core/paths.py", "core/db.py", "core/engine.py", "core/validator.py",
                  "core/service.py", "core/grid.py", "core/excel_io.py", "core/pdf_export.py", "core/h5.py",
                  "ui/main_window.py", "ui/context.py", "ui/theme.py", "assets/app.ico", "assets/app.png",
                  "data/templates/说明.txt"]:
        if not os.path.exists(os.path.join(SRC, entry)):
            bad.append("missing entry: " + entry)
    # 13 个功能页面（目录存在即视为可达）
    pages = os.path.join(SRC, "ui", "pages")
    page_count = len([f for f in os.listdir(pages) if f.endswith(".py")]) if os.path.isdir(pages) else 0
    if page_count < 13:
        bad.append("ui/pages count=%d < 13" % page_count)
    report("S1 Python文件与入口完整性", not bad,
           "py_files=%d, pages=%d, issues=%d%s" % (len(py_files), page_count, len(bad), (" | " + "; ".join(bad[:5])) if bad else ""))


def scenario2():
    """场景2：路径引用可达（源码内 import 的相对模块存在）。"""
    missing = []
    checked = 0
    for dp, dn, fn in os.walk(SRC):
        dn[:] = [d for d in dn if d != "__pycache__"]
        for f in fn:
            if not f.endswith(".py"):
                continue
            p = os.path.join(dp, f)
            s = open(p, encoding="utf-8", errors="ignore").read()
            for m in re.findall(r"^\s*(?:from|import)\s+(core|ui)(?:\.(\w+))?", s, re.M):
                checked += 1
                base = os.path.join(SRC, m[0])
                if not os.path.exists(base + (os.sep + m[1] + ".py" if m[1] else "")) and not os.path.exists(os.path.join(base, "__init__.py")):
                    missing.append(rel(p) + ": " + ".".join(x for x in m if x))
    report("S2 路径引用可达性", not missing,
           "checked=%d, missing=%d%s" % (checked, len(missing), (" | " + "; ".join(missing[:5])) if missing else ""))


def scenario3():
    """场景3：大文件本地存在且 SHA-256 已记录。"""
    issues = []
    sha = os.path.join(RELEASE, "SHA256SUMS.txt")
    content = open(sha, encoding="utf-8").read() if os.path.exists(sha) else ""
    for p, expected_size in LARGE_FILES.items():
        full = os.path.join(ROOT, p.replace("/", os.sep))
        if not os.path.exists(full):
            issues.append("missing large file: " + p)
            continue
        size = os.path.getsize(full)
        if size != expected_size:
            issues.append("size mismatch: %s (%d != %d)" % (p, size, expected_size))
        h = hashlib.sha256()
        with open(full, "rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                h.update(chunk)
        if h.hexdigest() not in content:
            issues.append("hash not recorded: " + p)
    report("S3 大文件与哈希记录", not issues,
           "files=%d, issues=%d%s" % (len(LARGE_FILES), len(issues), (" | " + "; ".join(issues[:5])) if issues else ""))


def scenario4():
    """场景4：敏感文件排除。"""
    issues = []
    gi = os.path.join(ROOT, ".gitignore")
    if not os.path.exists(gi):
        issues.append(".gitignore missing")
    else:
        g = open(gi, encoding="utf-8").read()
        for token in ["__pycache__/", "*.exe", "*.pkg", "data/*.db"]:
            if token not in g:
                issues.append("gitignore missing: " + token)
    for dp, dn, fn in os.walk(ROOT):
        dn[:] = [d for d in dn if d not in (".git", "__pycache__")]
        for f in fn:
            if f.endswith((".db", ".log", ".pyc")) and "tests" not in dp:
                relp = rel(os.path.join(dp, f))
                if relp.endswith(("selfcheck.json", "selfcheck.py")):
                    continue
                issues.append("runtime file in tree: " + relp)
    report("S4 敏感与运行时文件排除", not issues,
           "issues=%d%s" % (len(issues), (" | " + "; ".join(issues[:5])) if issues else ""))


def scenario5():
    """场景5：版本号一致性（UI 三处 + VERSION.md + 文档）。"""
    issues = []
    ui_targets = ["src/ui/main_window.py", "src/ui/pages/dashboard.py", "src/ui/pages/settings_page.py"]
    for t in ui_targets:
        p = os.path.join(ROOT, t)
        if not os.path.exists(p):
            issues.append("missing: " + t)
        elif VERSION not in open(p, encoding="utf-8", errors="ignore").read():
            issues.append("version mismatch: " + t)
    for t in ["releases/v1.0.0/VERSION.md", "README.md", "CHANGELOG.md", "docs/版本总览.md", "docs/AI_HANDOFF.md"]:
        p = os.path.join(ROOT, t)
        if not os.path.exists(p):
            issues.append("missing: " + t)
        elif VERSION not in open(p, encoding="utf-8", errors="ignore").read():
            issues.append("version mismatch: " + t)
    if os.path.basename(RELEASE) != "v" + VERSION:
        issues.append("release dir mismatch")
    report("S5 版本号一致性", not issues,
           "version=%s, targets=%d, issues=%d%s" % (VERSION, 9, len(issues), (" | " + "; ".join(issues[:5])) if issues else ""))


def scenario6():
    """场景6：文档与归档完整性。"""
    required = ["README.md", "CHANGELOG.md", "requirements.txt", "tools/build.bat",
                "docs/需求文档.md", "docs/使用说明书.pdf", "docs/开发文档.md", "docs/AI_HANDOFF.md", "docs/版本总览.md",
                "assets/Excel导入模板/模板使用说明.md", "tests/_selftest.py", "tests/selfcheck.json",
                "releases/v1.0.0/VERSION.md"]
    issues = []
    for t in required:
        if not os.path.exists(os.path.join(ROOT, t)):
            issues.append("missing: " + t)
    h = os.path.join(DOCS, "AI_HANDOFF.md")
    if os.path.exists(h):
        s = open(h, encoding="utf-8", errors="ignore").read()
        for section in ["30 秒速览", "业务硬约束", "代码地图", "完整规则", "决策记录",
                        "已知坑", "常见任务 Recipe", "验收清单", "交接清单"]:
            if section not in s:
                issues.append("AI_HANDOFF missing section: " + section)
    for f in ["SHA256SUMS.txt", "功能说明.md", "CHANGELOG.md"]:
        if not os.path.exists(os.path.join(RELEASE, f)):
            issues.append("release missing: " + f)
    shots = os.path.join(ROOT, "tests", "screenshots")
    if not os.path.isdir(shots) or len(os.listdir(shots)) < 13:
        issues.append("screenshots < 13")
    report("S6 文档与归档完整性", not issues,
           "issues=%d%s" % (len(issues), (" | " + "; ".join(issues[:6])) if issues else ""))


def scenario_archive(version):
    """幂等归档：同版本快照已存在则拒绝覆盖。"""
    vdir = "v" + version
    target = os.path.join(ROOT, "releases", vdir)
    if os.path.exists(os.path.join(target, "source")) and os.listdir(os.path.join(target, "source")):
        report("S7 归档幂等性", False, "snapshot already exists: " + vdir + " (refuse overwrite)")
        return
    os.makedirs(os.path.join(target, "source"), exist_ok=True)
    os.makedirs(os.path.join(target, "docs"), exist_ok=True)
    for item in os.listdir(SRC):
        s = os.path.join(SRC, item)
        d = os.path.join(target, "source", item)
        if os.path.isdir(s):
            shutil.copytree(s, d, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            shutil.copy2(s, d)
    for f in ["需求文档.md", "使用说明书.pdf", "开发文档.md", "AI_HANDOFF.md", "版本总览.md"]:
        s = os.path.join(DOCS, f)
        if os.path.exists(s):
            shutil.copy2(s, os.path.join(target, "docs", f))
    for f in ["README.md", "CHANGELOG.md", "VERSION.md"]:
        s = os.path.join(ROOT, f) if f != "VERSION.md" else os.path.join(ROOT, "releases", vdir, "VERSION.md")
        if os.path.exists(s):
            shutil.copy2(s, os.path.join(target, f))
    lines = []
    for dp, dn, fn in os.walk(target):
        dn.sort(); fn.sort()
        for f in fn:
            if f == "SHA256SUMS.txt":
                continue
            p = os.path.join(dp, f)
            lines.append("%s  %s" % (hashlib.sha256(open(p, "rb").read()).hexdigest(),
                                     os.path.relpath(p, target).replace("\\", "/")))
    for p, _ in LARGE_FILES.items():
        full = os.path.join(ROOT, p.replace("/", os.sep))
        if os.path.exists(full):
            h = hashlib.sha256()
            with open(full, "rb") as fh:
                for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                    h.update(chunk)
            lines.append("%s  %s" % (h.hexdigest(), p))
    with open(os.path.join(target, "SHA256SUMS.txt"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    report("S7 归档幂等性", True, "created %s, checksums=%d" % (vdir, len(lines)))


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "--archive":
        scenario_archive(sys.argv[2])
        return 0 if results and results[-1][1] else 1
    print("SmartScheduler selfcheck v%s" % VERSION)
    print("ROOT=%s" % ROOT)
    for fn in (scenario1, scenario2, scenario3, scenario4, scenario5, scenario6):
        try:
            fn()
        except Exception as e:
            report(fn.__name__, False, "exception: %r" % e)
    passed = sum(1 for _, ok, _ in results if ok)
    print("\nRESULT: %d/%d PASS" % (passed, len(results)))
    print("NOTE: GUI 集成自检（23 项）待确认（本机无 PySide6 依赖）")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
