"""Informe en PDF de cualquier revisión de COLLABORATION (C4; QtGui sin ventanas). Es el de FLOW REVIEW
(`flow_review`) para `collab.review`: el mismo papel A4, una portada con el estado de cada elemento y una página por
elemento con su imagen, quién lo aprobó (y si está verificado), lo decidido en versiones anteriores y los hilos.

Sirve para una entrega de Events, una galería o una revisión de Flow y lo que llegue de los demás módulos: solo
necesita el `report` de la revisión. Las imágenes se leen del archivo del elemento; si no lo hay (una página
subida a Drive), `image_of(item)` puede dar una.
"""
from __future__ import annotations

import datetime as dt
import os

from collab import review as RV

COLOR = {RV.APPROVED: "#1F9D55", RV.FINAL: "#1F9D55", RV.CHANGES: "#D64545", RV.REJECTED: "#D64545",
         RV.IN_REVIEW: "#C98A0B", RV.READY: "#8A8FA3", RV.DRAFT: "#8A8FA3", RV.ARCHIVED: "#8A8FA3"}
INK, SOFT, FAINT, LINE = "#05070F", "#4A4F63", "#8A8FA3", "#D5D8E0"


def _when(t) -> str:
    try:
        return dt.datetime.fromtimestamp(float(t)).strftime("%d/%m/%Y %H:%M")
    except (TypeError, ValueError, OSError):
        return ""


def _image(item: dict, max_px: int = 1400):
    from PySide6.QtGui import QImage, QImageReader
    if not item.get("path") or not os.path.isfile(item["path"]):
        return None
    r = QImageReader(item["path"])
    r.setAutoTransform(True)
    sz = r.size()
    if sz.isValid() and max(sz.width(), sz.height()) > max_px:
        k = max_px / max(sz.width(), sz.height())
        r.setScaledSize(sz * k)
    img = r.read()
    return None if img.isNull() else QImage(img)


def export_pdf(rv: RV.Reviews, rid: str, path: str, image_of=None) -> int:
    """Escribe el informe A4. Devuelve cuántos elementos lleva."""
    from PySide6.QtCore import QMarginsF
    from PySide6.QtGui import QPageLayout, QPageSize, QPainter, QPdfWriter
    rep = rv.report(rid)
    pdf = QPdfWriter(path)
    pdf.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Portrait, QMarginsF(14, 14, 14, 14),
                                  QPageLayout.Millimeter))
    pdf.setResolution(150)
    pdf.setTitle(f"Revisión: {rep['title']}")
    pdf.setCreator("PhootFlow · Colaboración")
    p = QPainter(pdf)
    try:
        return _paint(p, pdf.width(), pdf.height(), pdf.newPage, rep, image_of or _image)
    finally:
        p.end()


def _paint(p, W, H, new_page, rep: dict, image_of) -> int:
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QPen
    mm = 150 / 25.4

    def font(pt, bold=False, italic=False):
        f = QFont("Segoe UI")
        f.setPointSizeF(pt)
        f.setBold(bold)
        f.setItalic(italic)
        p.setFont(f)

    def text(x, y, w, s, flags=Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignTop) -> float:
        r = p.boundingRect(QRectF(x, y, w, 10_000), flags, s)
        p.drawText(QRectF(x, y, w, r.height()), flags, s)
        return r.height()

    state = {"y": 0.0}

    def para(s, pt=10, bold=False, color=INK, ind=0.0, after=1.0, italic=False):
        font(pt, bold, italic)
        h = p.boundingRect(QRectF(ind, 0, W - ind, 10_000), Qt.TextWordWrap, s).height()
        if state["y"] + h > H:
            new_page()
            state["y"] = 0.0
            font(pt, bold, italic)
        p.setPen(QColor(color))
        state["y"] += text(ind, state["y"], W - ind, s) + after * mm

    # portada
    para(rep["title"], 22, True, after=4)
    n_ok = sum(1 for it in rep["items"] if it["status"] == RV.APPROVED)
    para(f"{RV.STATES[rep['status']]} · {len(rep['items'])} elementos · {n_ok} aprobados · "
         f"{RV.MODES[rep['mode']].lower()}" + (f" ({rep['quorum']})" if rep["mode"] == "quorum" else ""),
         11, color=SOFT, after=2)
    people = ", ".join(f"{x['principal']} ({RV.ROLES[x['role']].lower()})" for x in rep["participants"])
    if people:
        para(f"Participan: {people}", 10, color=SOFT, after=2)
    para(f"Informe del {dt.datetime.now():%d/%m/%Y %H:%M}", 10, color=SOFT, after=6)
    font(10)
    for it in rep["items"]:
        if state["y"] > H - 8 * mm:
            new_page()
            state["y"] = 0.0
        y = state["y"]
        p.setPen(QColor(COLOR[it["status"]]))
        p.drawText(QRectF(0, y, 42 * mm, 6 * mm), Qt.AlignLeft | Qt.AlignVCenter, RV.STATES[it["status"]])
        p.setPen(QColor(INK))
        n = sum(1 + len(c["replies"]) for c in it["threads"])
        p.drawText(QRectF(44 * mm, y, W - 44 * mm, 6 * mm), Qt.AlignLeft | Qt.AlignVCenter,
                   it["title"] + (f"  ·  {n} comentario{'s' if n != 1 else ''}" if n else ""))
        state["y"] += 6 * mm
    if rep["general"]:
        state["y"] += 4 * mm
        para("Comentarios generales", 12, True, after=2)
        _threads(para, rep["general"], mm)

    # un elemento por página
    for it in rep["items"]:
        new_page()
        state["y"] = 0.0
        font(14, True)
        p.setPen(QColor(INK))
        h = text(0, 0, W * 0.68, it["title"])
        tag = QRectF(W - 48 * mm, 0, 48 * mm, 8 * mm)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(COLOR[it["status"]]))
        p.drawRoundedRect(tag, 4 * mm, 4 * mm)
        font(10, True)
        p.setPen(QColor("#FFFFFF"))
        p.drawText(tag, Qt.AlignCenter, RV.STATES[it["status"]])
        state["y"] = max(h, 10 * mm) + 2 * mm
        para(f"Versión {it['round']} · huella {it['version'][:12] or '—'}", 8.5, color=FAINT, after=3)
        img = image_of(it)
        box_h = H * (0.5 if (it["threads"] or it["history"]) else 0.8)
        if img is not None and not img.isNull():
            sc = min(W / img.width(), box_h / img.height())
            iw, ih = img.width() * sc, img.height() * sc
            dst = QRectF((W - iw) / 2, state["y"], iw, ih)
            p.drawImage(dst, img)
            p.setPen(QPen(QColor(LINE), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRect(dst)
            state["y"] += ih + 5 * mm
        else:
            para("(sin vista previa: no hay archivo de este equipo para este elemento)", 10, color=FAINT,
                 after=5, italic=True)
        if it["approved_by"]:
            who = ", ".join(x + (" (sin verificar)" if x in it["unverified"] else "") for x in it["approved_by"])
            para(f"Aprobado por: {who}", 10, True, after=2)
        cur, old = [], []
        for d in it["history"]:
            (cur if d["version"] == it["version"] else old).append(d)
        for title, rows in (("Decisiones", cur), ("En versiones anteriores", old)):
            if not rows:
                continue
            para(title, 11, True, after=1.5)
            for d in rows:
                para(f"{d['principal']} · {RV.DECISIONS[d['decision']].lower()} · {_when(d['at'])}"
                     + ("" if d["verified"] else " · sin verificar") + (f" — {d['note']}" if d["note"] else ""),
                     9.5, color=SOFT if title != "Decisiones" else INK, ind=3 * mm, after=1)
            state["y"] += 2 * mm
        if it["threads"]:
            para("Comentarios", 11, True, after=1.5)
            _threads(para, it["threads"], mm)
    return len(rep["items"])


def _threads(para, threads, mm) -> None:
    for c in threads:
        tags = (" · de una versión anterior" if c.get("old") else "") + (" · resuelto" if c["status"] == "resolved"
                                                                          else "")
        para(f"{c['author']} · {_when(c['created'])}{tags}", 8.5, True, SOFT, after=0.5)
        para(c["body"], 10, after=1)
        for r in c["replies"]:
            para(f"{r['author']}: {r['body']}", 9.5, color=SOFT, ind=6 * mm, after=1)
        para("", 4, after=1)
