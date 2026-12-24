"""SPORTS STUDIO: «Imprimir para firmar» la autorización de caras (D-324). PDF A4 con una hoja por deportista:
lo que se acepta (`model.face_text`: el texto de PhootFlow o el del club), su versión y su huella, y huecos para el
fotógrafo, quién firma, qué es del deportista, la fecha y la firma. Con el texto de PhootFlow, cada hoja dice
`model.FACE_NOTE` (D-345: nadie lo ha revisado legalmente y no se dice otra cosa). Un texto largo sigue en otra hoja.

QtGui sin ventanas (`QPdfWriter`): hace falta una QGuiApplication, como en el resto de PDF de PhootFlow.
"""
from __future__ import annotations

from PySide6.QtCore import QMarginsF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPageLayout, QPageSize, QPainter, QPdfWriter, QPen

import sports.model as SM


def export(doc: dict, athletes: list[dict], path: str) -> str:
    """Escribe el PDF con una hoja por deportista (todos los de la lista, también sin permiso). Devuelve la ruta."""
    if not athletes:
        raise ValueError("No hay nadie a quien pedir el permiso.")
    w = QPdfWriter(path)
    w.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Portrait, QMarginsF(18, 18, 18, 18),
                                QPageLayout.Millimeter))
    w.setResolution(300)
    w.setTitle(f"Permiso de caras · {doc['name']}")
    w.setCreator("PhootFlow")
    p = QPainter(w)
    mm = w.resolution() / 25.4
    page = p.viewport()
    W, H = page.width(), page.height()
    who = ""

    def text(y, s, size=10.5, bold=False, color="#111111"):
        flags = Qt.TextWordWrap
        f = QFont("Segoe UI")
        f.setPointSizeF(size)
        f.setBold(bold)
        p.setFont(f)
        p.setPen(QColor(color))
        b = p.boundingRect(QRectF(0, y, W, 10 * H), flags, s)
        if y > 0 and y + b.height() > H:                 # no cabe: sigue en otra hoja, con el nombre arriba
            w.newPage()
            y = text(0, f"{who} · continúa", 9, color="#555555") + 3 * mm
            p.setFont(f)
            p.setPen(QColor(color))
        p.drawText(QRectF(0, y, W, b.height() + mm), flags, s)
        return y + b.height() + 2 * mm

    terms = SM.face_text(doc)
    season = SM.item(doc, "seasons", doc["current"]) if doc["current"] else None
    for i, a in enumerate(athletes):
        if i:
            w.newPage()
        who = a["name"]
        y = text(0, f"Permiso de caras · {doc['name']}", 18, True)
        y = text(y, f"{a['name']}" + (f" · dorsal {a['number']}" if a["number"] else "")
                 + (" · menor de edad" if a["minor"] else "")
                 + (f" · temporada {season['name']}" if season else ""), 11)
        y = text(y + 4 * mm, "Qué se acepta", 12, True)
        for t in terms["terms"]:
            y = text(y, "•  " + t, 10.5)
        y = text(y + 2 * mm, f"Versión del texto: {SM.text_mark(terms)}", 8.5, color="#555555")
        if not terms["own"]:
            y = text(y, SM.FACE_NOTE, 8.5, True, "#555555")
        y += 6 * mm
        if y > H - (128 if a["minor"] else 112) * mm:    # los huecos de la firma, juntos en la misma hoja
            w.newPage()
            y = text(0, f"{who} · continúa", 9, color="#555555") + 3 * mm
        rows = (("Fotógrafo (responsable de estos datos)", ""), ("Quién firma", ""),
                (f"Qué es de {a['name']}", "madre  ·  padre  ·  tutor legal" if a["minor"] else "él o ella mismo"),
                ("Fecha", ""), ("Firma", ""))
        pen = QPen(QColor("#333333"))
        pen.setWidthF(0.25 * mm)
        for label, hint in rows:
            y = text(y, label, 10, True)
            if hint:
                text(y - 1 * mm, hint, 8.5, color="#777777")
                y += 5 * mm
            y += (16 if label == "Firma" else 8) * mm
            p.setPen(pen)
            p.drawLine(0, int(y), int(W * 0.7), int(y))
            y += 5 * mm
        if a["minor"]:
            text(y + 2 * mm, f"{a['name']} es menor de edad: firma quien tenga su tutela. No vale su propia firma.",
                 9.5, color="#555555")
    p.end()
    return path
