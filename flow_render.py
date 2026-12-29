"""FLOW: pintar páginas (lienzo, miniaturas y exportación). Usa Qt, pero no ventanas.

Una página se pinta con el pintor de Graphics (`G.paint_element`) más dos cosas propias:

- Los recursos de VECTOR (`.pfvector`), los SVG y los diseños de GRAPHICS se pintan COMO VECTORES dentro del
  marco del elemento (con `vector_render.paint_document`, `QSvgRenderer` o `G.paint_design`): en el PDF siguen
  siendo trazados, sin rasterizar, y conservan la transparencia. Se leen una vez por (ruta, fecha).
- La maestra va debajo y los textos con `{pagina}`… salen numerados (`FM.flat_elements`).

Las fotos usan la caché de Graphics (la base se decodifica una vez; los RAW se revelan una vez).
"""
from __future__ import annotations

import json
import os
from functools import lru_cache

import flow_model as FM
import graphics_engine as G


# ------------------------------------------------------------------ recursos vectoriales enlazados

@lru_cache(maxsize=64)
def _load_linked(path: str, mtime: float):
    """(tipo, objeto, (x, y, w, h) de su contenido) de un recurso vectorial, o None."""
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext == ".pfvector":
            import vector_model as VM
            doc = VM.load(path)
            ab = doc["artboards"][0] if doc.get("artboards") else None
            box = (ab["x"], ab["y"], ab["w"], ab["h"]) if ab else (0, 0, 100, 100)
            return "vector", doc, box
        if ext == ".svg":
            from PySide6.QtSvg import QSvgRenderer
            r = QSvgRenderer(path)
            if not r.isValid():
                return None
            vb = r.viewBoxF()
            return "svg", r, (vb.x(), vb.y(), vb.width() or 100, vb.height() or 100)
        if ext == ".json":
            d = G.load(path)
            return "design", d, (0, 0, d["w"], d["h"])
    except Exception:
        return None
    return None


def linked(path: str):
    try:
        return _load_linked(path, os.path.getmtime(path))
    except OSError:
        return None


def is_vector_asset(doc: dict, el: dict) -> bool:
    rec = doc.get("assets", {}).get(el.get("asset") or "")
    return bool(rec) and rec.get("kind") in ("vector", "design")


def _paint_linked(p, el: dict, rec: dict, cache, img_px: float) -> bool:
    """Pinta un recurso vectorial encajado (contain) en el marco del elemento. False si no se pudo."""
    from PySide6.QtCore import QRectF
    hit = linked(rec.get("path", ""))
    if not hit:
        return False
    kind, obj, (x, y, w, h) = hit
    s = min(el["w"] / max(w, 1e-6), el["h"] / max(h, 1e-6))
    p.save()
    p.setOpacity(p.opacity() * float(el.get("opacity", 1.0)))
    p.translate((el["w"] - w * s) / 2, (el["h"] - h * s) / 2)
    p.scale(s, s)
    p.translate(-x, -y)
    if kind == "vector":
        import vector_render as VR
        p.setClipRect(QRectF(x, y, w, h))
        VR.paint_document(p, obj)
    elif kind == "svg":
        obj.render(p, QRectF(x, y, w, h))
    else:
        d = G.ensure_pages(obj)
        p.setClipRect(QRectF(0, 0, w, h))
        G.paint_design(p, d, cache, img_px=img_px * s)
    p.restore()
    return True


def _paint_missing(p, el: dict, text: str) -> None:
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QPen
    r = QRectF(0, 0, el["w"], el["h"])
    p.save()
    p.fillRect(r, QColor(229, 72, 77, 40))
    p.setPen(QPen(QColor("#e5484d"), 0))
    p.drawRect(r)
    p.drawLine(r.topLeft(), r.bottomRight())
    p.drawLine(r.topRight(), r.bottomLeft())
    f = p.font()
    f.setPixelSize(max(8, int(min(el["w"], el["h"]) * 0.06)))
    p.setFont(f)
    p.drawText(r, Qt.AlignCenter | Qt.TextWordWrap, text)
    p.restore()


# ------------------------------------------------------------------ páginas

def paint_element(p, doc: dict, el: dict, cache, img_px: float = 1.0, max_img: int = 8000, wait: bool = True,
                  editing: bool = False) -> None:
    """Un elemento en sus coordenadas locales (quien llama aplica `G.element_transform`)."""
    if el.get("hidden"):
        return
    rec = doc.get("assets", {}).get(el.get("asset") or "")
    if rec and rec.get("kind") in ("vector", "design"):
        if not _paint_linked(p, el, rec, cache, img_px):
            _paint_missing(p, el, "Falta: " + rec.get("name", ""))
        return
    if rec and el.get("type") == "image" and rec.get("path") and not os.path.exists(rec["path"]):
        _paint_missing(p, el, "Falta: " + rec.get("name", ""))
        return
    G.paint_element(p, el, cache, editing=editing, img_px=img_px, max_img=max_img, wait=wait)


def paint_page(p, doc: dict, i: int, cache, img_px: float = 1.0, bleed: float = 0.0, max_img: int = 8000,
               wait: bool = True, elements: list | None = None, skip: set | None = None, sample: bool = False) -> None:
    """Fondo (también en el sangrado), maestra y elementos de la página i en coordenadas de página. Con `sample`, los
    huecos de foto vacíos llevan el dibujo de muestra de las plantillas (miniaturas del inicio; nunca al exportar)."""
    from PySide6.QtCore import QRectF
    w, h = FM.page_size(doc, doc["pages"][i])
    p.fillRect(QRectF(-bleed, -bleed, w + 2 * bleed, h + 2 * bleed), G.qcolor(doc["pages"][i].get("bg", "#FFFFFF")))
    for el in elements if elements is not None else FM.flat_elements(doc, i):
        if skip and el.get("id") in skip:
            continue
        p.save()
        p.setTransform(G.element_transform(el), True)
        if sample and el.get("type") == "image" and not el.get("asset") and not el.get("path"):
            G.paint_placeholder(p, el, sum(map(ord, str(el.get("id", "")))))
        else:
            paint_element(p, doc, el, cache, img_px=img_px, max_img=max_img, wait=wait)
        p.restore()


def render_page(doc: dict, i: int, cache, scale: float = 1.0, opaque: bool = False, max_img: int = 8000,
                sample: bool = False):
    """La página como QImage a `scale` veces su tamaño (transparente salvo `opaque`)."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter
    w, h = FM.page_size(doc, doc["pages"][i])
    W, H = max(1, round(w * scale)), max(1, round(h * scale))
    if W * H > 20000 * 20000:
        raise ValueError("La imagen sería demasiado grande: baja la escala")
    img = QImage(W, H, QImage.Format_RGB32 if opaque else QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.white if opaque else Qt.transparent)
    dpm = round(doc.get("dpi", G.SCREEN_DPI) * scale / G.MM_PER_IN * 1000)
    img.setDotsPerMeterX(dpm)
    img.setDotsPerMeterY(dpm)
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
    p.scale(scale, scale)
    paint_page(p, doc, i, cache, img_px=scale, max_img=max_img, sample=sample)
    p.end()
    return img


def thumbnail(doc: dict, i: int, cache, side: int = 200, sample: bool = False):
    w, h = FM.page_size(doc, doc["pages"][i])
    return render_page(doc, i, cache, side / max(w, h), opaque=True, max_img=512, sample=sample)


def export_raster(doc: dict, i: int, path: str, cache, scale: float = 1.0, quality: int = 92,
                  cmyk: bool = False, icc: str = "") -> str:
    """Una página a JPG/PNG/WebP/TIFF… (formato por extensión). PNG/WebP/TIFF conservan la transparencia del
    fondo si la página no tiene fondo opaco. Con `icc` (perfil CMYK del fabricante) convierte con LittleCMS."""
    import export_formats as EF
    ext = os.path.splitext(path)[1].lower()
    opaque = ext in (".jpg", ".jpeg", ".bmp") or cmyk
    arr = EF.qimage_to_array(render_page(doc, i, cache, scale, opaque))
    dpi = doc.get("dpi", G.SCREEN_DPI) * scale
    if icc:
        import production as PR
        PR.save_icc_raster(arr, path, icc, dpi=dpi, quality=quality)
        return path
    EF.save_raster(arr, path, quality=quality, dpi=dpi, cmyk=cmyk)
    return path


def export_svg(doc: dict, i: int, path: str, cache) -> str:
    """Página a SVG: textos, formas y recursos vectoriales siguen siendo vectores; las fotos van incrustadas."""
    from PySide6.QtCore import QRect, QRectF, QSize
    from PySide6.QtGui import QPainter
    from PySide6.QtSvg import QSvgGenerator
    w, h = FM.page_size(doc, doc["pages"][i])
    g = QSvgGenerator()
    g.setFileName(path)
    g.setSize(QSize(round(w), round(h)))
    g.setViewBox(QRect(0, 0, round(w), round(h)))
    g.setResolution(round(doc.get("dpi", G.SCREEN_DPI)))
    g.setTitle(doc.get("name", ""))
    g.setDescription("PhootFlow Flow")
    p = QPainter(g)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    p.setClipRect(QRectF(0, 0, w, h))
    paint_page(p, doc, i, cache, max_img=2400)
    p.end()
    return path


def document_json_size(doc: dict) -> int:
    return len(json.dumps(doc, ensure_ascii=False, separators=(",", ":")))


# ------------------------------------------------------------------ entrega para pantalla (DELIVERY)
# Perfiles de pantalla (no de imprenta: para eso está production.py). «size» = lienzo exacto de la red;
# «long» = lado largo, manteniendo la proporción de la página; «max_kb» = peso máximo (baja la calidad hasta
# cumplirlo, sin pasar de 60).
DELIVERY = {
    "web": {"name": "Web (2048 px, ≤ 900 KB)", "long": 2048, "quality": 88, "max_kb": 900},
    "web_hd": {"name": "Web HD (3840 px)", "long": 3840, "quality": 90},
    "ig_post": {"name": "Instagram publicación 4:5 (1080×1350)", "size": (1080, 1350), "quality": 90},
    "ig_square": {"name": "Instagram cuadrada (1080×1080)", "size": (1080, 1080), "quality": 90},
    "story": {"name": "Historias y Reels 9:16 (1080×1920)", "size": (1080, 1920), "quality": 90},
    "link": {"name": "Facebook / LinkedIn / enlace (1200×630)", "size": (1200, 630), "quality": 88},
    "whatsapp": {"name": "WhatsApp (1600 px)", "long": 1600, "quality": 85},
    "email": {"name": "Correo (1200 px, ≤ 400 KB)", "long": 1200, "quality": 85, "max_kb": 400},
}


def delivery_size(doc: dict, i: int, prof: dict) -> tuple[int, int]:
    if prof.get("size"):
        return tuple(prof["size"])
    w, h = FM.page_size(doc, doc["pages"][i])
    k = prof["long"] / max(w, h)
    return max(1, round(w * k)), max(1, round(h * k))


def _srgb_icc() -> bytes:
    from PIL import ImageCms
    return ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()


def export_delivery(doc: dict, i: int, path: str, cache, prof: dict, fit: str = "contain") -> dict:
    """Una página como JPEG sRGB (perfil incrustado) para pantalla. `fit`: contain (entera, sobre el color de
    fondo de la página) o cover (llena el formato recortando lo que sobra, centrado). Devuelve tamaño, calidad y
    peso finales."""
    import io

    from PIL import Image
    import export_formats as EF
    W, H = delivery_size(doc, i, prof)
    pw, ph = FM.page_size(doc, doc["pages"][i])
    k = (max if fit == "cover" else min)(W / pw, H / ph)
    img = render_page(doc, i, cache, k * 1.5, opaque=True)        # algo más grande: Lanczos lo afina
    im = Image.fromarray(EF.qimage_to_array(img)).convert("RGB")
    tw, th = max(1, round(pw * k)), max(1, round(ph * k))
    im = im.resize((tw, th), Image.LANCZOS)
    if (tw, th) != (W, H):
        bg = G.qcolor(doc["pages"][i].get("bg", "#FFFFFF"))
        canvas = Image.new("RGB", (W, H), (bg.red(), bg.green(), bg.blue()))
        canvas.paste(im, ((W - tw) // 2, (H - th) // 2))       # cover: coordenadas negativas = recorte
        im = canvas
    icc = _srgb_icc()
    q = int(prof.get("quality", 90))
    limit = prof.get("max_kb")
    import jpeg_out
    while True:
        buf = io.BytesIO()
        jpeg_out.save(im, buf, quality=q, optimize=True, progressive=True, icc_profile=icc, subsampling=0 if q >= 90 else 2)
        if not limit or buf.tell() <= limit * 1024 or q <= 60:
            break
        q -= 5
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "wb") as f:
        f.write(buf.getvalue())
    return {"path": path, "w": W, "h": H, "quality": q, "kb": round(buf.tell() / 1024, 1),
            "over": bool(limit and buf.tell() > limit * 1024)}


def export_delivery_set(doc: dict, pages: list[int], folder: str, cache, profiles: list[str],
                        fit: str = "contain", progress=None) -> list[dict]:
    """Varias páginas × varios perfiles: <carpeta>/<perfil>/<documento>_p001.jpg."""
    base = "".join(c if c.isalnum() or c in " -_" else "_" for c in doc.get("name") or "documento").strip() or "documento"
    out, n, total = [], 0, len(pages) * len(profiles)
    for key in profiles:
        prof = DELIVERY[key]
        for i in pages:
            if progress:
                progress(n, total, f"{prof['name']} · página {i + 1}")
            r = export_delivery(doc, i, os.path.join(folder, key, f"{base}_p{i + 1:03d}.jpg"), cache, prof, fit)
            r["profile"] = key
            r["page"] = i
            out.append(r)
            n += 1
    return out
