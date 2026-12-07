"""PDF punch list / full results for a test run (ReportLab)."""
from __future__ import annotations

import io
import time
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

from . import settings as site

STATUS_COLOR = {"FAIL": colors.HexColor("#b3261e"), "WARN": colors.HexColor("#a15c00"),
                "PASS": colors.HexColor("#1e7b34"), "INFO": colors.HexColor("#555555")}


def _logo_flowable(max_w=45 * mm, max_h=16 * mm):
    p = site.logo_path()
    if not p or p.suffix.lower() not in (".png", ".jpg", ".jpeg"):
        return None
    try:
        img = Image(str(p))
        ratio = min(max_w / img.imageWidth, max_h / img.imageHeight)
        img.drawWidth, img.drawHeight = img.imageWidth * ratio, img.imageHeight * ratio
        return img
    except Exception:
        return None


def build(run: dict, rows: list[dict], full: bool) -> bytes:
    buf = io.BytesIO()
    cfg = site.load()
    title = "Full test results" if full else "Punch list"
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=12 * mm, bottomMargin=14 * mm,
                            title=f"Run {run['id']} {title}", author=cfg.get("site_name") or "WAGO Node Tester")
    ss = getSampleStyleSheet()
    small = ParagraphStyle("small", parent=ss["BodyText"], fontSize=8, leading=10)
    meta = ParagraphStyle("meta", parent=ss["BodyText"], fontSize=9, textColor=colors.HexColor("#444444"))
    h1 = ParagraphStyle("h1", parent=ss["Title"], alignment=0, fontSize=18, spaceAfter=2)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], fontSize=12, spaceBefore=10, spaceAfter=4)

    story = []
    heading = [Paragraph(escape(f"Run #{run['id']} – {title}"), h1)]
    if cfg.get("site_name"):
        heading.append(Paragraph(escape(cfg["site_name"]), meta))
    logo = _logo_flowable()
    head_tbl = Table([[heading, logo or ""]], colWidths=[None, 50 * mm])
    head_tbl.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("ALIGN", (1, 0), (1, 0), "RIGHT"),
                                  ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    story.append(head_tbl)

    s = run.get("summary") or {}
    started = time.strftime("%Y-%m-%d %H:%M", time.localtime(run["started"])) if run.get("started") else "-"
    story.append(Paragraph(escape(
        f"Started {started} · Operator: {run.get('operator') or '-'} · Profile: {run.get('profile_name') or '-'} · "
        f"Status: {run.get('status')}"), meta))
    story.append(Spacer(1, 4))
    summ = Table([["Nodes", "Nodes passed", "Nodes with faults", "Failures", "Warnings", "Sensor faults"],
                  [s.get("nodes", "-"), s.get("nodes_ok", "-"), s.get("nodes_failed", "-"),
                   s.get("fail", "-"), s.get("warn", "-"), s.get("sensor_faults", "-")]], hAlign="LEFT")
    summ.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, 0), 8), ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#666666")),
        ("FONTSIZE", (0, 1), (-1, 1), 14), ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
        ("TEXTCOLOR", (2, 1), (3, 1), STATUS_COLOR["FAIL"] if s.get("fail") else STATUS_COLOR["PASS"]),
        ("TEXTCOLOR", (5, 1), (5, 1), STATUS_COLOR["FAIL"] if s.get("sensor_faults") else STATUS_COLOR["PASS"]),
        ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#cccccc")),
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f5f6f8")),
        ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 14)]))
    story.append(summ)
    if run.get("notes"):
        story.append(Paragraph(escape(run["notes"]), meta))

    if not rows:
        story.append(Spacer(1, 12))
        story.append(Paragraph("No problems found. All nodes passed.", h2))

    widths = [11 * mm, 15 * mm, 28 * mm, 62 * mm, 40 * mm, 45 * mm, None]
    groups: dict[str, list] = {}
    for r in rows:
        groups.setdefault((r["node_name"], r["address"]), []).append(r)
    for (name, addr), items in groups.items():
        data = [["Done", "Status", "Step", "Item", "Expected", "Actual", "Problem / note"]]
        for r in items:
            data.append(["", r["status"], r["step"], Paragraph(escape(r["item"]), small),
                         Paragraph(escape(r["expected"] or ""), small), Paragraph(escape(r["actual"] or ""), small),
                         Paragraph(escape(r["message"] or ""), small)])
        t = Table(data, colWidths=widths, repeatRows=1)
        style = [
            ("FONTSIZE", (0, 0), (-1, -1), 8), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eceef2")),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c8ccd2")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]
        for i, r in enumerate(items, start=1):
            style.append(("TEXTCOLOR", (1, i), (1, i), STATUS_COLOR.get(r["status"], colors.black)))
            style.append(("FONTNAME", (1, i), (1, i), "Helvetica-Bold"))
        t.setStyle(TableStyle(style))
        fails = sum(1 for r in items if r["status"] == "FAIL")
        warns = sum(1 for r in items if r["status"] == "WARN")
        label = f"{name}  ({addr})" + (f" – {fails} failure(s), {warns} warning(s)" if not full else "")
        story.append(KeepTogether([Paragraph(escape(label), h2), t]) if len(items) < 15
                     else Paragraph(escape(label), h2))
        if len(items) >= 15:
            story.append(t)

    def footer(canvas, d):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#777777"))
        canvas.drawString(12 * mm, 7 * mm, f"Run #{run['id']} {title} · generated "
                          f"{time.strftime('%Y-%m-%d %H:%M')}")
        canvas.drawRightString(landscape(A4)[0] - 12 * mm, 7 * mm, f"Page {d.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
