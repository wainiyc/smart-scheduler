"""PDF 导出（reportlab）。使用内置 CID 中文字体 STSong-Light，无需外部字体文件。"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .domain import DAY_NAMES, DataSnapshot
from .grid import build_grid, cell_lines

_FONT = "STSong-Light"
_registered = False


def _ensure_font() -> str:
    global _registered
    if not _registered:
        try:
            pdfmetrics.registerFont(UnicodeCIDFont(_FONT))
            _registered = True
        except Exception:
            return "Helvetica"
    return _FONT


def _tint(hex_color: str, ratio: float = 0.86):
    try:
        h = hex_color.lstrip("#")
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except Exception:
        r, g, b = 91, 143, 249
    return colors.Color((r + (255 - r) * ratio) / 255,
                        (g + (255 - g) * ratio) / 255,
                        (b + (255 - b) * ratio) / 255)


def export_timetable_pdf(path: str | Path, snap: DataSnapshot, entries: list[dict], mode: str,
                         target_id: int | None, week: int, template: dict,
                         title: str, subtitle: str) -> Path:
    """导出单个课表为 PDF（A4 横向）。"""
    font = _ensure_font()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    doc = SimpleDocTemplate(
        str(path), pagesize=landscape(A4),
        leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm, bottomMargin=10 * mm,
        title=title, author="SmartScheduler",
    )
    styles = {
        "title": ParagraphStyle("t", fontName=font, fontSize=16, leading=20,
                                alignment=1, textColor=colors.HexColor("#1F2937")),
        "sub": ParagraphStyle("s", fontName=font, fontSize=9, leading=13,
                              alignment=1, textColor=colors.HexColor("#6B7280")),
        "cell": ParagraphStyle("c", fontName=font, fontSize=8, leading=10.5, alignment=1),
        "head": ParagraphStyle("h", fontName=font, fontSize=9.5, leading=12,
                               alignment=1, textColor=colors.white),
        "side": ParagraphStyle("d", fontName=font, fontSize=8.5, leading=11, alignment=1),
    }
    story = [Paragraph(title, styles["title"]), Spacer(1, 3), Paragraph(subtitle, styles["sub"]),
             Spacer(1, 8)]

    grid = build_grid(snap, entries, mode, target_id, week)
    show_teacher = template.get("show_teacher", True)
    show_room = template.get("show_room", True)
    show_class = template.get("show_class", False)

    head = [Paragraph("节次", styles["head"])] + [
        Paragraph(DAY_NAMES[d - 1], styles["head"]) for d in snap.days]
    data = [head]
    style_cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#24405C")),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D6DEE8")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("BACKGROUND", (0, 1), (0, -1), colors.HexColor("#EDF2FA")),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    for i, per in enumerate(range(1, snap.period_count + 1), start=1):
        st, et = snap.period_times.get(per, ("", ""))
        name = snap.period_names.get(per, f"第{per}节")
        row = [Paragraph(f"<b>{name}</b><br/>{st}-{et}", styles["side"])]
        for j, day in enumerate(snap.days, start=1):
            cell_entries = grid.get((day, per), [])
            if cell_entries:
                e = cell_entries[0]
                txt = "<br/>".join(cell_lines(snap, e, mode, show_teacher, show_room, show_class))
                row.append(Paragraph(txt, styles["cell"]))
                style_cmds.append(
                    ("BACKGROUND", (j, i), (j, i), _tint(snap.course_color(e["course_id"]))))
            else:
                row.append(Paragraph("", styles["cell"]))
        data.append(row)

    table = Table(data, colWidths=[26 * mm] + [46 * mm] * len(snap.days), repeatRows=1)
    table.setStyle(TableStyle(style_cmds))
    story.append(table)
    story.append(Spacer(1, 6))
    footer = template.get("footer", "")
    story.append(Paragraph(f"{footer}　导出时间：{datetime.now():%Y-%m-%d %H:%M}",
                           styles["sub"]))
    doc.build(story)
    return path
