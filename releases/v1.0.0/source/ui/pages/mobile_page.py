"""移动端预览：本地 H5 服务 + 手机端样式预览。"""
from __future__ import annotations

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLabel, QLineEdit, QTextBrowser,
                               QVBoxLayout, QWidget)

from core.domain import DAY_NAMES
from core.grid import build_grid
from core.h5 import H5Server, build_html
from ui import theme
from ui.pages.base import Page
from ui.widgets.common import Card, Toast, button, divider, muted


def _blend(hex_color: str, ratio: float = 0.85) -> str:
    """课程色与白色混合得到浅底色（QTextBrowser 不支持 #RRGGBBAA）。"""
    try:
        h = hex_color.lstrip("#")
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except Exception:
        r, g, b = 91, 143, 249
    mix = lambda c: int(c + (255 - c) * ratio)
    return f"#{mix(r):02X}{mix(g):02X}{mix(b):02X}"


class MobilePage(Page):
    title = "移动端预览"
    subtitle = "教师 / 学生用手机查看个人课表（本地 H5 页面）"

    def build(self) -> None:
        self.server = H5Server()

        split_row = QHBoxLayout()
        split_row.setSpacing(16)

        # ---- 控制面板 ----
        left = QVBoxLayout()
        left.setSpacing(16)
        card = Card("H5 预览服务", "在本机启动一个只读的本地网页服务")
        opt = QHBoxLayout()
        opt.setSpacing(8)
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("教师课表", "teacher")
        self.mode_combo.addItem("班级课表", "class")
        self.mode_combo.currentIndexChanged.connect(self._fill_targets)
        self.target_combo = QComboBox()
        self.target_combo.currentIndexChanged.connect(lambda _: self._render_preview())
        opt.addWidget(self.mode_combo)
        opt.addWidget(self.target_combo, 1)
        card.add_layout(opt)

        card.add(divider())
        self.url_edit = QLineEdit()
        self.url_edit.setReadOnly(True)
        self.url_edit.setPlaceholderText("服务未启动")
        card.add(self.url_edit)
        self.lan_edit = QLineEdit()
        self.lan_edit.setReadOnly(True)
        self.lan_edit.setPlaceholderText("同一 WiFi 下手机访问地址")
        card.add(self.lan_edit)

        btns = QHBoxLayout()
        btns.setSpacing(8)
        self.btn_start = button("启动预览服务", "primary", "play", self._start)
        self.btn_stop = button("停止", "secondary", "close", self._stop)
        self.btn_stop.setEnabled(False)
        btns.addWidget(self.btn_start)
        btns.addWidget(self.btn_stop)
        btns.addStretch(1)
        card.add_layout(btns)

        btns2 = QHBoxLayout()
        btns2.setSpacing(8)
        btns2.addWidget(button("在浏览器打开", "secondary", "eye", self._open_browser))
        btns2.addWidget(button("复制链接", "secondary", "copy", self._copy_link))
        btns2.addStretch(1)
        card.add_layout(btns2)
        left.addWidget(card)

        help_card = Card("使用方式")
        help_card.add(muted("1. 点击「启动预览服务」，系统会生成一个可访问的课表网页；\n"
                            "2. 手机与电脑连接同一 WiFi 后，在手机浏览器输入上方「局域网地址」；\n"
                            "3. 页面上可切换「教师课表 / 班级课表」、切换单双周，并统计本周课时；\n"
                            "4. 页面为只读视图，数据在启动时生成，课表修改后请重新启动服务。"))
        left.addWidget(help_card)
        left.addStretch(1)

        # ---- 预览 ----
        right = Card("手机端效果预览", "下方为静态预览，实际页面在浏览器中运行")
        self.preview = QTextBrowser()
        self.preview.setStyleSheet(
            f"border: 1px solid {theme.c('border')}; border-radius: 10px;"
            f" background: {theme.c('card')};")
        right.add(self.preview, 1)

        holder_l = QWidget()
        holder_l.setLayout(left)
        split_row.addWidget(holder_l, 2)
        split_row.addWidget(right, 3)
        self.root.addLayout(split_row, 1)
        self._fill_targets()

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        self._fill_targets()

    def _fill_targets(self) -> None:
        snap = self.ctx.snapshot()
        self.target_combo.blockSignals(True)
        self.target_combo.clear()
        if self.mode_combo.currentData() == "teacher":
            for t in snap.teachers.values():
                self.target_combo.addItem(f'{t["name"]}（{t["subject"] or "—"}）', t["id"])
        else:
            for c in snap.classes.values():
                self.target_combo.addItem(c["name"], c["id"])
        self.target_combo.blockSignals(False)
        self._render_preview()

    def _render_preview(self) -> None:
        from pathlib import Path

        snap = self.ctx.snapshot()
        vid = self.ctx.current_version_id
        entries = self.ctx.service.entries(vid) if vid else []
        mode = self.mode_combo.currentData()
        target = self.target_combo.currentData()
        grid = build_grid(snap, entries, mode, target, 0)
        name = self.target_combo.currentText()
        total = sum(len(v) for v in grid.values())

        rows = ""
        for per in range(1, snap.period_count + 1):
            st, et = snap.period_times.get(per, ("", ""))
            cells = ""
            for day in snap.days:
                lst = grid.get((day, per), [])
                if lst:
                    e = lst[0]
                    sub = (snap.class_name(e["class_id"]) if mode == "teacher"
                           else snap.teacher_name(e.get("teacher_id")))
                    cells += (f'<td style="padding:6px;border:1px solid #E4E8EF;'
                              f'background:{_blend(snap.course_color(e["course_id"]))};'
                              f'font-size:12px;" align="center">'
                              f'<b>{snap.course_name(e["course_id"])}</b><br/>'
                              f'<span style="color:#6B7280">{sub}</span></td>')
                else:
                    cells += ('<td style="padding:6px;border:1px solid #E4E8EF;'
                              'background:#FBFCFE"></td>')
            rows += (f'<tr><td style="padding:6px;border:1px solid #E4E8EF;background:#EDF2FA;'
                     f'font-size:11px;text-align:center"><b>{snap.period_names.get(per, "")}</b>'
                     f'<br/>{st}-{et}</td>{cells}</tr>')
        head = "".join(f'<th style="padding:6px;background:#24405C;color:#fff;font-size:12px">'
                       f'{DAY_NAMES[d - 1]}</th>' for d in snap.days)
        html = f"""
        <div style="font-family:'Microsoft YaHei';">
          <div style="background:#5B8FF9;color:#fff;padding:12px 14px;border-radius:10px;">
            <div style="font-size:15px;font-weight:700;">智能课表 · {name}</div>
            <div style="font-size:11px;opacity:.9;margin-top:2px;">
              {snap.term['name']}　本周共 {total} 节课</div>
          </div>
          <table cellspacing="0" cellpadding="0" style="margin-top:10px;border-collapse:collapse;"
                 width="100%">
            <tr><th style="padding:6px;background:#24405C;color:#fff;font-size:12px">节次</th>
                {head}</tr>
            {rows}
          </table>
        </div>"""
        self.preview.setHtml(html)

    # ------------------------------------------------------------------
    def _start(self) -> None:
        snap = self.ctx.snapshot()
        vid = self.ctx.current_version_id
        entries = self.ctx.service.entries(vid) if vid else []
        if not entries:
            Toast.show(self, "当前没有课表数据", "error")
            return
        html = build_html(snap, entries, 0)
        try:
            url = self.server.start(html)
        except Exception as exc:
            Toast.show(self, f"启动失败：{exc}", "error")
            return
        self.url_edit.setText(url)
        self.lan_edit.setText(self.server.lan_url())
        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(True)
        Toast.show(self, "预览服务已启动", "success")
        self._open_browser()

    def _stop(self) -> None:
        self.server.stop()
        self.url_edit.clear()
        self.lan_edit.clear()
        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)
        Toast.show(self, "预览服务已停止", "info")

    def _open_browser(self) -> None:
        if not self.server.running:
            Toast.show(self, "请先启动预览服务", "error")
            return
        QDesktopServices.openUrl(QUrl(self.url_edit.text()))

    def _copy_link(self) -> None:
        text = self.lan_edit.text() or self.url_edit.text()
        if not text:
            Toast.show(self, "请先启动预览服务", "error")
            return
        QGuiApplication.clipboard().setText(text)
        Toast.show(self, "链接已复制到剪贴板", "success")

    def cleanup(self) -> None:
        self.server.stop()
