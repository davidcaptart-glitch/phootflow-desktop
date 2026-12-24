"""VECTOR: exportar a PDF (QtGui, sin ventanas).

Cada mesa de trabajo es una página a su tamaño real (el documento está en px a 96 por pulgada, como las
mesas «Tarjeta 85×55 mm»). Se pinta con el mismo pintor del lienzo (`vector_render.paint_document`), así que el PDF
es lo que se ve: formas, trazos y degradados quedan como vectores; el texto va en contornos (Vector lo dibuja
así: sin fuentes que incrustar ni licencias que revisar); las fotos, la pintura raster y lo que se compone aparte
(grupos con opacidad, máscaras, modos de fusión, efectos de apariencia) van como imagen a `res` ppp.

Imprenta: `bleed_mm` de sangrado alrededor del corte (se pinta lo que sale de la mesa, con el fondo de la mesa
extendido), marcas de corte fuera del sangrado con una línea de datos, y /TrimBox y /BleedBox en cada página
(`production.add_page_boxes`). Color en RGB por defecto; con `cmyk`, en CMYK de Qt (fórmula simple) y, con el perfil
de la imprenta (`icc`), convertido con él por `pdf_cmyk` (grises y negro del texto en solo K, OutputIntent; no es
PDF/X). Se escribe en `<ruta>.part` y se sustituye al terminar.
"""
from __future__ import annotations

import math
import os

from PySide6.QtCore import QLineF, QMarginsF, QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QImage, QPageLayout, QPageSize, QPainter, QPdfWriter, QPen

import vector_model as VM
import vector_render as VR
from textos import coma

PX_PER_IN = 96.0
MM_PER_IN = 25.4
PT_PER_MM = 72.0 / MM_PER_IN
MARK_SLUG = 8.0      # mm que se añaden fuera del sangrado para las marcas
MARK_LEN = 5.0       # largo de cada marca de corte (mm)
MARK_GAP = 3.0       # separación mínima entre el corte y el inicio de la marca (mm)


def px_to_mm(v: float) -> float:
    return float(v) * MM_PER_IN / PX_PER_IN


def mm_to_px(v: float) -> float:
    return float(v) * PX_PER_IN / MM_PER_IN


def pages_of(doc: dict, boards: list[int] | None = None) -> list[tuple[str, float, float, float, float, str | None]]:
    """(nombre, x, y, w, h, fondo) en px de cada página: las mesas pedidas (todas si None) o, sin mesas, lo
    dibujado."""
    abs_ = doc.get("artboards") or []
    if abs_:
        idx = range(len(abs_)) if boards is None else [i for i in boards if 0 <= i < len(abs_)]
        return [(abs_[i].get("name", f"Mesa {i + 1}"), float(abs_[i]["x"]), float(abs_[i]["y"]),
                 float(abs_[i]["w"]), float(abs_[i]["h"]), abs_[i].get("bg")) for i in idx]
    import vector_svg as VS
    b = VS.content_bbox(doc)
    if not b:
        return []
    return [(doc.get("name", "Diseño"), b[0], b[1], b[2] - b[0], b[3] - b[1], None)]


def _marks(p: QPainter, dev_mm: float, slug: float, tw: float, th: float, bleed: float, info: str) -> None:
    pen = QPen(QColor(0, 0, 0), 0.25 / 72 * dev_mm * MM_PER_IN)   # 0,25 pt
    p.setPen(pen)
    off = max(bleed, MARK_GAP)
    for cx in (slug, slug + tw):
        for cy in (slug, slug + th):
            sx = -1 if cx == slug else 1
            sy = -1 if cy == slug else 1
            p.drawLine(QLineF(QPointF((cx + sx * off) * dev_mm, cy * dev_mm),
                              QPointF((cx + sx * (off + MARK_LEN)) * dev_mm, cy * dev_mm)))
            p.drawLine(QLineF(QPointF(cx * dev_mm, (cy + sy * off) * dev_mm),
                              QPointF(cx * dev_mm, (cy + sy * (off + MARK_LEN)) * dev_mm)))
    if slug - bleed > 3:
        f = p.font()
        f.setPixelSize(max(1, int(2.0 * dev_mm)))
        p.setFont(f)
        p.drawText(QRectF((slug + 6) * dev_mm, 0.5 * dev_mm, max(1.0, tw - 12) * dev_mm,
                          (slug - bleed - 1) * dev_mm), Qt.AlignLeft | Qt.AlignVCenter, info)


def _page_pt(tw: float, th: float, slug: float) -> tuple[int, int]:
    """Tamaño de la página en puntos enteros (Qt los redondea): lo que sobra queda fuera, a la derecha y abajo."""
    return math.ceil((tw + 2 * slug) * PT_PER_MM - 1e-6), math.ceil((th + 2 * slug) * PT_PER_MM - 1e-6)


def _paint_page(p: QPainter, doc: dict, page: tuple, n: int, total: int, bleed: float, marks: bool,
                dev_mm: float, background: bool, color: str = "RGB") -> None:
    """Una página en un dispositivo con `dev_mm` unidades por mm y el origen en la esquina de la página."""
    name, x, y, pw_px, ph_px, bg = page
    slug = bleed + (MARK_SLUG if marks else 0.0)
    tw, th = px_to_mm(pw_px), px_to_mm(ph_px)
    bpx = mm_to_px(bleed)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
    p.save()
    p.translate(slug * dev_mm, slug * dev_mm)
    p.scale(dev_mm * MM_PER_IN / PX_PER_IN, dev_mm * MM_PER_IN / PX_PER_IN)
    p.translate(-x, -y)
    area = QRectF(x - bpx, y - bpx, pw_px + 2 * bpx, ph_px + 2 * bpx)
    p.setClipRect(area)
    if background and bg:
        p.fillRect(area, VR.qcolor(bg))
    VR.paint_document(p, doc)
    p.restore()
    if marks:
        info = (f"{doc.get('name', '')} · {name} · pág. {n + 1}/{total} · {coma(tw):.1f}×{coma(th):.1f} mm"
                f" · sangrado {coma(bleed):g} mm · {color}")
        _marks(p, dev_mm, slug, tw, th, bleed, info)


def export_pdf(doc: dict, path: str, boards: list[int] | None = None, bleed_mm: float = 0.0,
               marks: bool = False, res: int = 300, background: bool = True, cmyk: bool = False,
               icc: str = "") -> dict:
    """Escribe el PDF (en CMYK con `cmyk`, convertido con el perfil `icc` si es CMYK) y devuelve la inspección del archivo (`production.inspect_pdf`: páginas, tamaños en pt,
    TrimBox/BleedBox, fuentes…) más `pages_mm` = [(ancho, alto) del corte]. Lanza ValueError sin páginas."""
    import production as PR
    pages = pages_of(doc, boards)
    if not pages:
        raise ValueError("No hay nada que exportar: el documento está vacío")
    bleed = max(0.0, float(bleed_mm))
    slug = bleed + (MARK_SLUG if marks else 0.0)
    res = int(max(72, min(1200, res)))
    tmp = path + ".part"
    w = QPdfWriter(tmp)
    w.setResolution(res)
    w.setCreator("PhootFlow Vector")
    w.setTitle(doc.get("name", ""))
    if cmyk:
        w.setColorModel(QPdfWriter.ColorModel.CMYK)
    boxes, sizes = [], []
    p = None
    try:
        for n, page in enumerate(pages):
            tw, th = px_to_mm(page[3]), px_to_mm(page[4])
            W, H = _page_pt(tw, th, slug)
            w.setPageLayout(QPageLayout(QPageSize(QSizeF(W, H), QPageSize.Point, "", QPageSize.ExactMatch),
                                        QPageLayout.Portrait, QMarginsF(0, 0, 0, 0), QPageLayout.Point))
            if n == 0:
                p = QPainter(w)
            else:
                w.newPage()
            _paint_page(p, doc, page, n, len(pages), bleed, marks, res / MM_PER_IN, background,
                        "CMYK" if cmyk else "RGB")
            pt = PT_PER_MM   # cajas del PDF: y desde abajo
            boxes.append(((slug - bleed) * pt, H - (slug + th + bleed) * pt, (slug + tw + bleed) * pt,
                          H - (slug - bleed) * pt, slug * pt, H - (slug + th) * pt, (slug + tw) * pt, H - slug * pt))
            sizes.append((round(tw, 3), round(th, 3)))
    except BaseException:
        if p is not None and p.isActive():
            p.end()
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    if p is not None and p.isActive():
        p.end()
    PR.add_page_boxes(tmp, boxes)
    import color_cmyk as CC
    import pdf_cmyk as _PC
    _PC.fix_gradient_alpha(tmp)            # opacidad de los degradados (fallo de Qt), también en RGB
    note = ""
    if cmyk and CC.is_cmyk_profile(icc):
        import pdf_cmyk
        note = pdf_cmyk.safe_apply(tmp, icc)
    os.replace(tmp, path)
    rep = PR.inspect_pdf(path)
    rep["pages_mm"] = sizes
    rep["cmyk_note"] = note
    return rep


def preview(doc: dict, n: int = 0, boards: list[int] | None = None, bleed_mm: float = 0.0, marks: bool = False,
            px_per_mm: float = 4.0, background: bool = True) -> QImage:
    """La página `n` tal como sale en el PDF, como imagen (blanco = papel), para la vista previa y las pruebas."""
    pages = pages_of(doc, boards)
    if not 0 <= n < len(pages):
        raise ValueError("No hay esa página")
    bleed = max(0.0, float(bleed_mm))
    slug = bleed + (MARK_SLUG if marks else 0.0)
    W, H = _page_pt(px_to_mm(pages[n][3]), px_to_mm(pages[n][4]), slug)
    img = QImage(max(1, round(W / PT_PER_MM * px_per_mm)), max(1, round(H / PT_PER_MM * px_per_mm)),
                 QImage.Format_ARGB32_Premultiplied)
    img.fill(QColor("#FFFFFF"))
    p = QPainter(img)
    _paint_page(p, doc, pages[n], n, len(pages), bleed, marks, px_per_mm, background)
    p.end()
    return img


def has_raster(doc: dict) -> bool:
    """¿Hay algo visible que irá como imagen (fotos, pintura, grupos con opacidad, máscaras o fusión)?"""
    for lay in VM.out_layers(doc):
        if not lay.get("visible", True):
            continue
        for n, _, _ in VM.walk(lay):
            if not n.get("visible", True):
                continue
            if n.get("type") in ("image", "raster") or n.get("mask") or (n.get("blend") or "normal") != "normal":
                return True
            if n.get("type") == "group" and float(n.get("opacity", 1.0)) < 0.999:
                return True
            if n.get("fx"):
                import vector_effects as VFX
                if VFX.active(n):
                    return True
    return False
