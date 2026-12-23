"""SPORTS STUDIO: «Imprimir para firmar» la autorización de caras (D-324). PDF A4 con una hoja por deportista:
lo que se acepta (`model.FACE_TERMS`), la versión del texto, y huecos para quién firma, qué es del deportista, la
fecha y la firma. El texto es un **borrador** hasta la revisión legal (§6.5): cada hoja lo dice en grande.

QtGui sin ventanas (`QPdfWriter`): hace falta una QGuiApplication, como en el resto de PDF de PhootFlow.
"""
from __future__ import annotations

from PySide6.QtCore import QMarginsF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPageLayout, QPageSize, QPainter, QPdfWriter, QPen

import sports.model as SM

DRAFT = "TEXTO EN BORRADOR · sin validez hasta la revisión legal"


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
    W = page.width()

    def text(y, s, size=10.5, bold=False, color="#111111", h=None, flags=Qt.TextWordWrap):
        f = QFont("Segoe UI")
        f.setPointSizeF(size)
        f.setBold(bold)
        p.setFont(f)
        p.setPen(QColor(color))
        r = QRectF(0, y, W, h or 40 * mm)
        b = p.boundingRect(r, flags, s)
        p.drawText(r, flags, s)
        return y + b.height() + 2 * mm

    season = SM.item(doc, "seasons", doc["current"]) if doc["current"] else None
    for i, a in enumerate(athletes):
        if i:
            w.newPage()
        p.save()                                  # borrador, en diagonal y muy claro
        p.translate(W / 2, page.height() / 2)
        p.rotate(-35)
        f = QFont("Segoe UI")
        f.setPointSizeF(54)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(220, 220, 220))
        p.drawText(QRectF(-W, -60 * mm, 2 * W, 120 * mm), Qt.AlignCenter, "BORRADOR")
        p.restore()
        y = text(0, DRAFT, 9, True, "#b00020")
        y = text(y + 2 * mm, f"Permiso de caras · {doc['name']}", 18, True)
        y = text(y, f"{a['name']}" + (f" · dorsal {a['number']}" if a["number"] else "")
                 + (" · menor de edad" if a["minor"] else "")
                 + (f" · temporada {season['name']}" if season else ""), 11)
        y = text(y + 4 * mm, "Qué se acepta", 12, True)
        for t in SM.FACE_TERMS:
            y = text(y, "•  " + t, 10.5)
        y = text(y + 2 * mm, f"Versión del texto: {SM.FACE_TEXT}", 8.5, color="#555555")
        y += 8 * mm
        rows = (("Quién firma", ""),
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
