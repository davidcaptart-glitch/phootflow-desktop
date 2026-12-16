"""FLOW · exportar a EPUB 3 de diseño fijo (sin interfaz).

Cada página del documento es una página del libro tal cual se ve (imagen JPEG pintada con `flow_render`, el mismo
pintor que el PDF), con el texto de la página encima en una capa transparente para que el lector pueda buscar,
seleccionar y leer en voz alta. El índice del libro sale del índice de contenidos (`flow_toc.entries`: secciones y
títulos) o, sin ellos, de las páginas. Con dobles páginas, el lector las enseña enfrentadas (`rendition:spread`).
Los vídeos de la página (`flow_media`, MP4 o WebM) van encima de su cartel como `<video>`.
No es un EPUB «refluible»: para eso haría falta otro maquetado, y en álbumes y revistas manda el diseño.
"""
from __future__ import annotations

import datetime as dt
import html
import os
import uuid
import zipfile

import flow_model as FM
import flow_render as FR

MAX_SIDE = 2400        # px del lado largo de cada página
QUALITY = 88


def _esc(s: str) -> str:
    return html.escape(s or "", quote=True)


def _page_texts(doc: dict, i: int) -> list[dict]:
    out = []
    for e in FM.flat_elements(doc, i):
        if e.get("type") == "text" and not e.get("hidden") and (e.get("text") or "").strip() and not e.get("guide"):
            out.append({"text": FM.text_value(doc, i, e["text"]), "x": e["x"], "y": e["y"], "w": e["w"],
                        "h": max(e.get("h", 0), 1.0), "size": float(e.get("size", 24)), "align": e.get("align", "left")})
    return out


def _page_xhtml(doc: dict, i: int, W: int, H: int, img: str, title: str, vids: list[dict] | None = None) -> str:
    w, h = FM.page_size(doc, doc["pages"][i])
    sx, sy = W / w, H / h
    spans = []
    for t in _page_texts(doc, i):
        style = (f"left:{t['x'] * sx:.1f}px;top:{t['y'] * sy:.1f}px;width:{t['w'] * sx:.1f}px;"
                 f"font-size:{max(1.0, t['size'] * sy):.1f}px;text-align:{t['align'] if t['align'] in ('left', 'center', 'right', 'justify') else 'left'}")
        body = "<br/>".join(_esc(line) for line in t["text"].split("\n"))
        spans.append(f'<div class="t" style="{style}">{body}</div>')
    for v in vids or []:              # vídeos encima de su cartel (que ya va pintado en la página)
        style = (f"left:{v['x'] * sx:.1f}px;top:{v['y'] * sy:.1f}px;width:{v['w'] * sx:.1f}px;"
                 f"height:{v['h'] * sy:.1f}px")
        attrs = "".join(f' {a}="{a}"' for a in ("controls", "loop", "muted", "autoplay") if v.get(a))
        spans.append(f'<video class="v" style="{style}" src="{v["src"]}" poster="{v["poster"]}"{attrs}>'
                     f'{_esc(v.get("name", ""))}</video>')
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="es" xml:lang="es">
<head><meta charset="UTF-8"/><title>{_esc(title)}</title>
<meta name="viewport" content="width={W}, height={H}"/>
<link rel="stylesheet" type="text/css" href="estilo.css"/></head>
<body style="width:{W}px;height:{H}px"><div class="p" style="width:{W}px;height:{H}px">
<img src="{img}" alt="Página {FM.page_number(doc, i)}" width="{W}" height="{H}"/>
{chr(10).join(spans)}
</div></body></html>
"""


CSS = """html, body { margin: 0; padding: 0; }
.p { position: relative; overflow: hidden; }
.p img { position: absolute; left: 0; top: 0; }
.v { position: absolute; object-fit: cover; }
.t { position: absolute; color: transparent; line-height: 1.15; white-space: normal; font-family: sans-serif; }
"""


def _nav(entries: list[dict], files: list[str], numbers: list[int]) -> str:
    items = "\n".join(f'<li><a href="{files[e["page"]]}">{_esc(e["text"])}</a></li>' for e in entries)
    pages = "\n".join(f'<li><a href="{f}">{num}</a></li>' for f, num in zip(files, numbers))
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="es" xml:lang="es">
<head><meta charset="UTF-8"/><title>Índice</title></head>
<body>
<nav epub:type="toc" id="toc"><h1>Índice</h1><ol>
{items}
</ol></nav>
<nav epub:type="page-list" hidden=""><ol>
{pages}
</ol></nav>
</body></html>
"""


def toc_entries(doc: dict) -> list[dict]:
    try:
        import flow_toc as TOC
        ens = TOC.entries(doc, ("section", "titulo"))
    except Exception:
        ens = []
    if not ens:
        ens = [{"text": f"Página {FM.page_number(doc, k)}", "page": k} for k in range(len(doc["pages"]))]
    return ens


def export(doc: dict, path: str, cache=None, pages: list[int] | None = None, max_side: int = MAX_SIDE,
           author: str = "", progress=None) -> dict:
    """Escribe el EPUB. Devuelve {pages, bytes}. `progress(n, total)` por página."""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    pages = list(range(len(doc["pages"]))) if pages is None else pages
    if not pages:
        raise ValueError("No hay páginas que exportar")
    title = doc.get("name") or "Documento"
    book_id = doc.get("epub_id") or f"urn:uuid:{uuid.uuid4()}"
    doc["epub_id"] = book_id                     # el mismo libro al volver a exportar
    files, manifest, spine = [], [], []
    import flow_media as FMD
    page_vids: dict[int, list] = {}
    for i, el in FMD.videos(doc):
        vp = FMD.video_path(doc, el)
        ext = os.path.splitext(vp)[1].lower()
        if i in pages and ext in FMD.EPUB_VIDEO and os.path.isfile(vp) and os.path.isfile(el.get("path", "")):
            page_vids.setdefault(i, []).append((el, vp, ext))
    stored: set[str] = set()
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
<rootfiles><rootfile full-path="OEBPS/libro.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>""", compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/estilo.css", CSS, compress_type=zipfile.ZIP_DEFLATED)
        first_size = None
        for n, i in enumerate(pages):
            if progress:
                progress(n, len(pages))
            w, h = FM.page_size(doc, doc["pages"][i])
            scale = max_side / max(w, h)
            img = FR.render_page(doc, i, cache, scale, True)
            W, H = img.width(), img.height()
            first_size = first_size or (W, H)
            ba = QByteArray()
            buf = QBuffer(ba)
            buf.open(QIODevice.WriteOnly)
            img.save(buf, "JPG", QUALITY)
            buf.close()
            name = f"p{n + 1:04d}"
            z.writestr(f"OEBPS/img/{name}.jpg", bytes(ba), compress_type=zipfile.ZIP_STORED)
            vids = []
            for el, vp, ext in page_vids.get(i, []):
                aid = el["asset"]
                if aid not in stored:
                    stored.add(aid)
                    z.write(vp, f"OEBPS/video/{aid}{ext}", compress_type=zipfile.ZIP_STORED)
                    manifest.append(f'<item id="v{aid}" href="video/{aid}{ext}" media-type="{FMD.EPUB_VIDEO[ext]}"/>')
                pid = f"{aid}_{el['id']}"
                z.write(el["path"], f"OEBPS/video/{pid}.png", compress_type=zipfile.ZIP_STORED)
                manifest.append(f'<item id="c{pid}" href="video/{pid}.png" media-type="image/png"/>')
                vids.append(dict(el["video"], x=el["x"], y=el["y"], w=el["w"], h=el["h"], name=el.get("name", ""),
                                 src=f"video/{aid}{ext}", poster=f"video/{pid}.png"))
            z.writestr(f"OEBPS/{name}.xhtml", _page_xhtml(doc, i, W, H, f"img/{name}.jpg", f"{title} · {n + 1}", vids),
                       compress_type=zipfile.ZIP_DEFLATED)
            files.append(f"{name}.xhtml")
            props = ' properties="cover-image"' if n == 0 else ""
            manifest.append(f'<item id="i{name}" href="img/{name}.jpg" media-type="image/jpeg"{props}/>')
            manifest.append(f'<item id="{name}" href="{name}.xhtml" media-type="application/xhtml+xml"/>')
            side = ""
            if doc["layout"].get("spreads"):
                right = (n % 2 == 0) == bool(doc["layout"].get("first_right", True))
                side = f' properties="page-spread-{"right" if right else "left"}"'
            spine.append(f'<itemref idref="{name}"{side}/>')
        # índice: solo entradas de las páginas exportadas, con el archivo de cada una
        where = {i: k for k, i in enumerate(pages)}
        ens = [dict(e, page=where[e["page"]]) for e in toc_entries(doc) if e["page"] in where]
        z.writestr("OEBPS/nav.xhtml", _nav(ens, files, [FM.page_number(doc, i) for i in pages]), compress_type=zipfile.ZIP_DEFLATED)
        manifest.append('<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>')
        manifest.append('<item id="css" href="estilo.css" media-type="text/css"/>')
        now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        W, H = first_size
        spread = "landscape" if doc["layout"].get("spreads") else "none"
        opf = f"""<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid" xml:lang="es">
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:identifier id="bookid">{_esc(book_id)}</dc:identifier>
<dc:title>{_esc(title)}</dc:title>
<dc:language>es</dc:language>
{f'<dc:creator>{_esc(author)}</dc:creator>' if author else ''}
<meta property="dcterms:modified">{now}</meta>
<meta property="rendition:layout">pre-paginated</meta>
<meta property="rendition:orientation">auto</meta>
<meta property="rendition:spread">{spread}</meta>
<meta name="original-resolution" content="{W}x{H}"/>
</metadata>
<manifest>
{chr(10).join(manifest)}
</manifest>
<spine>
{chr(10).join(spine)}
</spine>
</package>"""
        z.writestr("OEBPS/libro.opf", opf, compress_type=zipfile.ZIP_DEFLATED)
    if progress:
        progress(len(pages), len(pages))
    return {"pages": len(pages), "bytes": os.path.getsize(path)}
