"""FLOW · informe de revisión en PDF (sin ventana; usa QtGui para pintar).

De una compartición de `flow_share` (galería o revisión de páginas) saca un PDF A4 para leerlo, imprimirlo o mandarlo:
portada con el resumen y, por cada archivo, su imagen (la página del documento ahora mismo o la foto), su estado con
color y los comentarios del cliente con sus respuestas, en orden. `only` filtra por estado («changes» = solo lo que
pide cambios). No toca la compartición ni Drive.
"""
from __future__ import annotations

import datetime as dt
import os

import flow_share as SH

STATUS_COLOR = {"approved": "#1F9D55", "changes": "#D64545", "noted": "#C98A0B", "pending": "#8A8FA3"}


def entries(doc: dict, s: dict, only: tuple[str, ...] | None = None) -> list[dict]:
    """[{item, status, label, comments}] en el orden de la compartición (filtrados por estado si `only`)."""
    out = []
    for it in s["items"]:
        st = SH.item_status(s, it)
        if only and st not in only:
            continue
        cs = sorted(SH.item_comments(s, it), key=_order)
        out.append({"item": it, "status": st, "label": SH.status_label(s, st), "comments": cs})
    return out


def _when(t) -> str:
    """Fecha de Drive (ISO 8601, en UTC) o marca de tiempo → «dd/mm/aaaa hh:mm» en hora local."""
    try:
        if isinstance(t, (int, float)):
            d = dt.datetime.fromtimestamp(float(t))
        else:
            d = dt.datetime.fromisoformat(str(t).replace("Z", "+00:00")).astimezone()
        return d.strftime("%d/%m/%Y %H:%M")
    except Exception:
        return ""


def _order(c) -> str:
    t = c.get("time", "")
    return f"{float(t):020.3f}" if isinstance(t, (int, float)) else str(t)


def _item_image(doc: dict, it: dict, cache, max_px: int = 1400):
    from PySide6.QtGui import QImage
    import flow_render as FR
    if it.get("page") is not None:
        i = SH.page_index(doc, it)
        if i < 0:
            return None
        w = max(doc["w"], 1)
        return FR.render_page(doc, i, cache, min(1.0, max_px / w), opaque=True)
    src = it.get("src", "")
    img = QImage(src)
    if img.isNull():
        try:
            img = cache.get(src, max_px)       # RAW y formatos que Qt no abre, como en el lienzo
        except Exception:
            return None
    if img is None or img.isNull():
        return None
    return img.scaled(max_px, max_px, aspectRatioMode=1, mode=1) if max(img.width(), img.height()) > max_px else img


def export_pdf(doc: dict, s: dict, path: str, cache, only: tuple[str, ...] | None = None) -> int:
    """Escribe el informe en PDF A4. Devuelve el número de archivos incluidos."""
    from PySide6.QtCore import QMarginsF
    from PySide6.QtGui import QPageLayout, QPageSize, QPainter, QPdfWriter

    pdf = QPdfWriter(path)
    pdf.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Portrait, QMarginsF(14, 14, 14, 14),
                                  QPageLayout.Millimeter))
    pdf.setResolution(150)
    pdf.setTitle(f"{SH.KINDS[s['kind']]}: {s['name']}")
    pdf.setCreator("PhootFlow · Flow")
    p = QPainter(pdf)
    try:
        return _paint(p, pdf.width(), pdf.height(), pdf.newPage, doc, s, cache, only)
    finally:
        p.end()


def preview_pages(doc: dict, s: dict, cache, only: tuple[str, ...] | None = None, width: int = 620) -> list:
    """Las mismas páginas como QImage (para ver el informe sin abrir el PDF)."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter
    margin = round(width * 14 / 210)
    W, H = width - 2 * margin, round(width * 297 / 210) - 2 * margin
    pages: list = []
    state = {"p": None}

    def new_page():
        if state["p"] is not None:
            state["p"].end()
        img = QImage(W + 2 * margin, H + 2 * margin, QImage.Format_RGB32)
        img.fill(Qt.white)
        img.setDotsPerMeterX(5906)       # 150 ppp, como el PDF: los puntos de letra miden lo mismo
        img.setDotsPerMeterY(5906)
        pages.append(img)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(margin, margin)
        p.scale(W / 1157.0, W / 1157.0)      # mismas unidades que el PDF (A4 a 150 ppp menos márgenes)
        state["p"] = p
        return True

    new_page()
    # el pintor cambia con cada página: se le pasa un intermediario
    class _P:
        def __getattr__(self, k):
            return getattr(state["p"], k)
    _paint(_P(), 1157.0, 1157.0 * H / W, new_page, doc, s, cache, only)
    state["p"].end()
    return pages


def _paint(p, W, H, new_page, doc, s, cache, only) -> int:
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QPen

    rows = entries(doc, s, only)
    mm = 150 / 25.4

    def font(pt, bold=False, italic=False):
        f = QFont("Segoe UI")
        f.setPointSizeF(pt)
        f.setBold(bold)
        f.setItalic(italic)
        p.setFont(f)
        return f

    def text(x, y, w, s_, flags=Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignTop) -> float:
        r = p.boundingRect(QRectF(x, y, w, 10_000), flags, s_)
        p.drawText(QRectF(x, y, w, r.height()), flags, s_)
        return r.height()

    # portada
    p.setPen(QColor("#05070F"))
    font(22, True)
    y = text(0, 0, W, s["name"]) + 4 * mm
    font(11)
    p.setPen(QColor("#4A4F63"))
    y += text(0, y, W, f"{SH.KINDS[s['kind']]} · {SH.summary_text(s)}") + 2 * mm
    if doc.get("name"):
        y += text(0, y, W, f"Documento: {doc['name']}") + 2 * mm
    if s.get("link"):
        y += text(0, y, W, f"Enlace: {s['link']}") + 2 * mm
    y += text(0, y, W, f"Informe del {dt.datetime.now():%d/%m/%Y %H:%M}") + 6 * mm
    if only:
        y += text(0, y, W, "Solo: " + ", ".join(SH.status_label(s, k) for k in only)) + 4 * mm
    font(10)
    for r in rows:                                            # índice
        if y > H - 8 * mm:
            new_page()
            y = 0
        p.setPen(QColor(STATUS_COLOR[r["status"]]))
        p.drawText(QRectF(0, y, 40 * mm, 6 * mm), Qt.AlignLeft | Qt.AlignVCenter, r["label"])
        p.setPen(QColor("#05070F"))
        n = len(r["comments"])
        p.drawText(QRectF(42 * mm, y, W - 42 * mm, 6 * mm), Qt.AlignLeft | Qt.AlignVCenter,
                   os.path.splitext(r["item"]["name"])[0] + (f"  ·  {n} comentario{'s' if n != 1 else ''}" if n else ""))
        y += 6 * mm

    # un archivo por página (los comentarios largos siguen en la siguiente)
    for r in rows:
        new_page()
        it = r["item"]
        p.setPen(QColor("#05070F"))
        font(14, True)
        y = text(0, 0, W * 0.7, os.path.splitext(it["name"])[0])
        col = QColor(STATUS_COLOR[r["status"]])
        font(10, True)
        tag = QRectF(W - 45 * mm, 0, 45 * mm, 8 * mm)
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        p.drawRoundedRect(tag, 4 * mm, 4 * mm)
        p.setPen(QColor("#FFFFFF"))
        p.drawText(tag, Qt.AlignCenter, r["label"])
        y = max(y, 10 * mm) + 3 * mm
        img = _item_image(doc, it, cache)
        box_h = H * (0.55 if r["comments"] else 0.85)
        if img is not None and not img.isNull():
            sc = min(W / img.width(), box_h / img.height())
            iw, ih = img.width() * sc, img.height() * sc
            dst = QRectF((W - iw) / 2, y, iw, ih)
            p.drawImage(dst, img)
            p.setPen(QPen(QColor("#D5D8E0"), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRect(dst)
            y += ih + 5 * mm
        else:
            font(10, italic=True)
            p.setPen(QColor("#8A8FA3"))
            y += text(0, y, W, "(sin vista previa: el archivo o la página ya no está)") + 5 * mm
        for c in r["comments"]:
            parts = [(f"{c['author'] or 'Cliente'} · {_when(c['time'])}"
                      + {"approve": " · aprueba", "change": " · pide cambios"}.get(c.get("verdict"), "")
                      + (" · resuelto" if c.get("resolved") else ""), 8.5, True, "#4A4F63", 0),
                     (c["text"], 10, False, "#05070F", 0)]
            parts += [(f"{'Tú' if rp.get('me') else rp.get('author') or 'Cliente'}: {rp['text']}", 9.5, False,
                       "#4A4F63", 6 * mm) for rp in c.get("replies", [])]
            for s_, pt, bold, color, ind in parts:
                font(pt, bold)
                h = p.boundingRect(QRectF(ind, 0, W - ind, 10_000), Qt.TextWordWrap, s_).height()
                if y + h > H:
                    new_page()
                    y = 0
                    font(pt, bold)
                p.setPen(QColor(color))
                y += text(ind, y, W - ind, s_) + 1 * mm
            y += 3 * mm
    return len(rows)
