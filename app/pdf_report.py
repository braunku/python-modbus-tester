"""PDF punch list / full results for a test run (ReportLab)."""
from __future__ import annotations

import io
import time
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.graphics.shapes import Drawing, Line, PolyLine, String
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

from . import settings as site
from . import storage

SERIES = colors.HexColor("#257de0")
INK = colors.HexColor("#1d2330")
MUTED = colors.HexColor("#6b7280")
GRID = colors.HexColor("#d5d9df")


def _fmt(v, digital=False):
    if v is None:
        return "-"
    if digital:
        return "ON" if v else "OFF"
    return f"{v:.0f}" if abs(v) >= 100 else f"{v:.2f}".rstrip("0").rstrip(".")


def fingerprint(trace: dict, settle: float = 0, width: float = 255 * mm, max_height: float = 95 * mm) -> Drawing:
    """Small multiples: one row per signal, own scale each, shared time axis.

    Row heights shrink to keep the whole drawing within max_height so a case stays on one page."""
    t, series = trace.get("t") or [], trace.get("series") or []
    lbl, val = 48 * mm, 30 * mm
    x0, x1 = lbl, width - val
    gap, axis_h = 1.5 * mm, 7 * mm
    n_an = sum(1 for s in series if not s.get("digital"))
    n_dg = len(series) - n_an
    unit = (max_height - axis_h - gap * len(series)) / max(1, n_an + 0.55 * n_dg)
    an_h = max(5 * mm, min(11 * mm, unit))
    dg_h = max(3.5 * mm, min(6 * mm, 0.55 * unit))
    rows_h = [dg_h if s.get("digital") else an_h for s in series]
    height = sum(rows_h) + gap * len(series) + axis_h
    d = Drawing(width, height)
    if not t or not series:
        return d
    tmax = max(t[-1], 0.001)

    def x(tt):
        return x0 + tt / tmax * (x1 - x0)
    top = height
    for s, h in zip(series, rows_h):
        y_base = top - h
        vals = [v for v in s["values"] if v is not None]
        refs = s.get("refs") or []
        lo, hi = (0, 1) if s.get("digital") else (min(vals + refs, default=0), max(vals + refs, default=1))
        if hi - lo < 1e-9:
            lo, hi = lo - 0.5, hi + 0.5
        pad = 0.12 * (hi - lo)
        lo, hi = lo - pad, hi + pad

        def y(v, lo=lo, hi=hi, y_base=y_base, h=h):
            return y_base + (v - lo) / (hi - lo) * h
        d.add(String(0, y_base + h / 2, s["label"][:34], fontName="Helvetica", fontSize=7, fillColor=INK))
        if s.get("unit"):
            d.add(String(0, y_base + h / 2 - 8, s["unit"], fontName="Helvetica", fontSize=6, fillColor=MUTED))
        d.add(Line(x0, y_base, x1, y_base, strokeColor=GRID, strokeWidth=0.5))
        for r in refs:
            d.add(Line(x0, y(r), x1, y(r), strokeColor=MUTED, strokeWidth=0.5, strokeDashArray=[2, 2]))
        pts, seg = [], []
        for tt, v in zip(t, s["values"]):
            if v is None:
                if len(seg) >= 4:
                    pts.append(seg)
                seg = []
                continue
            if s.get("digital") and seg:
                seg += [x(tt), seg[-1]]
            seg += [x(tt), y(v)]
        if len(seg) >= 4:
            pts.append(seg)
        for seg in pts:
            d.add(PolyLine(seg, strokeColor=SERIES, strokeWidth=1.2))
        last = next((v for v in reversed(s["values"]) if v is not None), None)
        d.add(String(width, y_base + h / 2, _fmt(last, s.get("digital")), fontName="Helvetica-Bold", fontSize=7,
                     fillColor=INK, textAnchor="end"))
        if vals and not s.get("digital"):
            d.add(String(width, y_base + h / 2 - 8, f"{_fmt(min(vals))}…{_fmt(max(vals))}", fontName="Helvetica",
                         fontSize=6, fillColor=MUTED, textAnchor="end"))
        top = y_base - gap
    ay = top
    d.add(Line(x0, ay, x1, ay, strokeColor=MUTED, strokeWidth=0.5))
    step = next((s for s in (0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300) if tmax / s <= 8), 600)
    tt = 0.0
    while tt <= tmax + 1e-9:
        d.add(Line(x(tt), ay, x(tt), ay - 2, strokeColor=MUTED, strokeWidth=0.5))
        d.add(String(x(tt), ay - 8, f"{tt:g} s", fontName="Helvetica", fontSize=6, fillColor=MUTED, textAnchor="middle"))
        tt += step
    if settle:
        d.add(Line(x(settle), ay, x(settle), height, strokeColor=MUTED, strokeWidth=0.5, strokeDashArray=[1, 2]))
    return d


def _case_story(run_id: int, full: bool, h2, small, meta) -> list:
    cases = storage.get_cases(run_id)
    if not cases:
        return []
    story = [PageBreak(), Paragraph("Test cases", ParagraphStyle("h1b", fontName="Helvetica-Bold", fontSize=16,
                                                                    spaceAfter=6))]
    cycles = max(c["cycle"] for c in cases)
    if cycles > 1:
        story.append(Paragraph(f"Burn-in: {cycles} cycles of the test case list.", meta))
    by_node: dict = {}
    for c in cases:
        by_node.setdefault((c["node_id"], c["node_name"], c["address"]), []).append(c)
    for (nid, name, addr), lst in by_node.items():
        passed = sum(1 for c in lst if c["status"] == "PASS")
        story.append(Paragraph(escape(f"{name}  ({addr}) – {passed}/{len(lst)} test case runs passed"), h2))
        names = sorted({(c["idx"], c["name"]) for c in lst})
        if cycles > 1:
            head = ["Case"] + [str(i) for i in range(1, cycles + 1)] + ["Passed"]
            data = [head]
            style = [("FONTSIZE", (0, 0), (-1, -1), 7), ("GRID", (0, 0), (-1, -1), 0.3, GRID),
                     ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eceef2")), ("ALIGN", (1, 0), (-1, -1), "CENTER")]
            for r, (idx, cname) in enumerate(names, start=1):
                row = [f"#{idx} {cname}"[:40]]
                ok = 0
                for cy in range(1, cycles + 1):
                    c = next((c for c in lst if c["idx"] == idx and c["cycle"] == cy), None)
                    row.append("" if not c else ("P" if c["status"] == "PASS" else "F"))
                    if c:
                        ok += c["status"] == "PASS"
                        style.append(("TEXTCOLOR", (cy, r), (cy, r), STATUS_COLOR[c["status"]]))
                        style.append(("FONTNAME", (cy, r), (cy, r), "Helvetica-Bold"))
                row.append(f"{ok}/{cycles}")
                data.append(row)
            cw = min(8 * mm, (200 * mm) / max(cycles, 1))
            story.append(Table(data, colWidths=[55 * mm] + [cw] * cycles + [14 * mm], hAlign="LEFT", repeatRows=1))
            story[-1].setStyle(TableStyle(style))
            story.append(Paragraph("P = pass, F = fail.", meta))
        # case details
        if full:
            chosen = lst
        else:
            firsts = {c["idx"]: c for c in sorted(lst, key=lambda c: c["cycle"]) if c["cycle"] == 1}
            fails = [c for c in lst if c["status"] == "FAIL" and c["cycle"] != 1][:12]
            chosen = sorted(list(firsts.values()) + fails, key=lambda c: (c["cycle"], c["idx"]))
        for c in chosen:
            row = storage.get_cases(run_id, with_trace=True, case_id=c["id"])[0]
            d = row["detail"]
            block = [Paragraph(escape(f"#{c['idx']} {c['name']}" + (f" – cycle {c['cycle']}" if cycles > 1 else "")
                                      + f" – {c['status']}"),
                               ParagraphStyle("ct", fontName="Helvetica-Bold", fontSize=10, spaceBefore=8, spaceAfter=2,
                                              textColor=STATUS_COLOR[c["status"]]))]
            acts = "; ".join(d.get("actions") or []) or "-"
            block.append(Paragraph(escape(f"Set: {acts} · hold {d.get('hold_s')} s"), small))
            if d.get("error"):
                block.append(Paragraph(escape("Error: " + d["error"]), small))
            exp = [["Point", "Expected", "Measured", "Result"]] + [
                [Paragraph(escape(e["point"]), small), Paragraph(escape(f"{e['expected']} ({e['when']})"), small),
                 Paragraph(escape(e["actual"]), small), e["status"]] for e in d.get("expectations") or []]
            if len(exp) > 1:
                t = Table(exp, colWidths=[60 * mm, 70 * mm, 90 * mm, 18 * mm], hAlign="LEFT")
                st = [("FONTSIZE", (0, 0), (-1, -1), 7), ("GRID", (0, 0), (-1, -1), 0.3, GRID),
                      ("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
                      ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eceef2")), ("VALIGN", (0, 0), (-1, -1), "TOP")]
                for i, e in enumerate(d.get("expectations") or [], start=1):
                    st += [("TEXTCOLOR", (3, i), (3, i), STATUS_COLOR[e["status"]]), ("FONTNAME", (3, i), (3, i), "Helvetica-Bold")]
                t.setStyle(TableStyle(st))
                block.append(t)
            if row["trace"].get("t"):
                block.append(Spacer(1, 3))
                block.append(fingerprint(row["trace"], d.get("settle_s") or 0))
            story.append(KeepTogether(block))
    return story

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
    head = ["Nodes", "Nodes passed", "Nodes with faults", "Failures", "Warnings", "Sensor faults"]
    vals = [s.get("nodes", "-"), s.get("nodes_ok", "-"), s.get("nodes_failed", "-"),
            s.get("fail", "-"), s.get("warn", "-"), s.get("sensor_faults", "-")]
    if s.get("cases_run"):
        head.append("Test cases passed" + (f" ({s.get('burn_in_cycles')} cycles)" if (s.get("burn_in_cycles") or 1) > 1 else ""))
        vals.append(f"{s['cases_run'] - s.get('cases_failed', 0)}/{s['cases_run']}")
    summ = Table([head, vals], hAlign="LEFT")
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

    story += _case_story(run["id"], full, h2, small, meta)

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
