"""FLOW · índice de contenidos (sin interfaz).

Las entradas salen de lo que ya tiene el documento: el nombre de sección de las páginas (`page["section"]`, el que
usa `{seccion}` y el que pone STORY a cada capítulo) y los textos con estilo de párrafo de título o subtítulo. El
índice son elementos de texto normales marcados `toc` (título a la izquierda con sangría por nivel, número de página
a la derecha), así que se ve, se exporta y se edita como cualquier texto; `update` lo rehace en su sitio cuando
cambian las páginas. Si no cabe, sigue en páginas nuevas detrás. `doc["toc"]` recuerda dónde está y qué niveles usa.
"""
from __future__ import annotations

import graphics_engine as G
import flow_model as FM
import flow_text as FT

LEVELS = {"section": 1, "titulo": 2, "subtitulo": 3}
LEVEL_NAMES = {"section": "Secciones", "titulo": "Títulos", "subtitulo": "Subtítulos"}


def entries(doc: dict, levels: tuple[str, ...] = ("section", "titulo")) -> list[dict]:
    """[{text, level, page (índice), number}] en el orden del documento, sin repetir lo mismo en la misma página."""
    out, last_section, seen = [], None, set()
    for i, pg in enumerate(doc["pages"]):
        sec = (pg.get("section") or "").strip()
        if "section" in levels and sec and sec != last_section:
            out.append({"text": sec, "level": LEVELS["section"], "page": i})
        last_section = sec or last_section
        if not any(k in levels for k in ("titulo", "subtitulo")):
            continue
        texts = [e for e in pg["elements"] if e.get("type") == "text" and not e.get("toc") and not e.get("hidden")]
        for e in sorted(texts, key=lambda e: (e["y"], e["x"])):
            sid = e.get("pstyle")
            if e.get("story"):           # en un artículo, el estilo es el de la historia: solo su primer marco
                st = FT.stories(doc).get(e["story"], {})
                if not st.get("frames") or st["frames"][0] != e["id"]:
                    continue
                sid = st.get("pstyle")
            if sid in levels and sid in LEVELS:
                text = " ".join((e.get("text") or "").split())
                if text and (i, text) not in seen and not (sid != "section" and text == sec and out and
                                                           out[-1]["page"] == i and out[-1]["text"] == text):
                    seen.add((i, text))
                    out.append({"text": text[:160], "level": LEVELS[sid], "page": i})
    for en in out:
        en["number"] = FM.page_number(doc, en["page"])
        en["page_id"] = doc["pages"][en["page"]]["id"]
    return out


def remove(doc: dict) -> int:
    """Quita el índice generado (no toca nada más). Devuelve cuántos elementos quitó."""
    ids = [e["id"] for pg in doc["pages"] for e in pg["elements"] if e.get("toc")]
    for pg in doc["pages"]:
        pg["elements"] = [e for e in pg["elements"] if not e.get("toc")]
    # las páginas que añadió el índice y se han quedado vacías, fuera
    doc["pages"] = [pg for pg in doc["pages"] if not (pg.get("toc_page") and not pg["elements"])]
    return len(ids)


def build(doc: dict, i: int, x: float | None = None, y: float | None = None, w: float | None = None,
          levels: tuple[str, ...] = ("section", "titulo"), title: str = "Índice") -> dict:
    """Pone el índice en la página i (dentro de los márgenes si no se dan x, y, w). Si ya había uno, lo sustituye.
    Devuelve {entries, pages: [índices de las páginas que ocupa]}."""
    page_id = doc["pages"][i]["id"]
    remove(doc)
    i = next(k for k, pg in enumerate(doc["pages"]) if pg["id"] == page_id)
    FT.ensure_styles(doc)
    pw, ph = FM.page_size(doc, doc["pages"][i])
    t, r, b, l = FM.margins(doc, i)
    x = l if x is None else x
    y = t if y is None else y
    w = (pw - l - r) if w is None else w
    doc["toc"] = {"page": page_id, "x": x, "y": y, "w": w, "levels": list(levels), "title": title}
    # las entradas se cuentan sin el índice: un índice de varias páginas desplaza lo de detrás, se recalcula abajo
    ens = entries(doc, levels)
    body = FT.resolve_para(doc, "cuerpo")
    size = float(body.get("size") or 12)
    num_w = size * 4
    indent = size * 1.6
    pages = [i]

    def text(k, s, sid, **kw):
        el = FM.add_text(doc, k, s, "body")
        FT.set_para_style(doc, el, sid)
        # negrita y alineación como cambios sobre el estilo (al aplicar los estilos se conservan)
        el["over"] = {kk: kw.pop(kk) for kk in list(kw) if kk in FT.PARA_KEYS}
        el.update(toc=True, **kw)
        FT._fmt_of(el).update(el["over"])
        el["h"] = G.text_height(el)                 # su alto de verdad: el de antes de tener estilo sobraba
        return el

    cur, cy = i, y
    if title:
        el = text(cur, title, "titulo", x=x, y=cy, w=w)
        FT.apply_styles(doc)
        cy += G.text_height(el) + size

    for en in ens:
        lv = en["level"] - min(LEVELS[k] for k in levels)
        tx = x + indent * lv
        bottom = ph - b
        a = text(cur, en["text"], "cuerpo", x=tx, y=cy, w=max(size * 4, w - (tx - x) - num_w - size),
                 bold=en["level"] == 1, align="left", toc_ref=en["page_id"])
        FT.apply_styles(doc)
        h = G.text_height(a)
        if cy + h > bottom and cy > y:              # no cabe: página nueva detrás
            doc["pages"][cur]["elements"].remove(a)
            cur = FM.add_page(doc, cur + 1, doc["pages"][cur].get("master"))
            doc["pages"][cur]["toc_page"] = True
            pages.append(cur)
            t2, _, b2, _ = FM.margins(doc, cur)
            cy, bottom = t2, ph - b2
            a = text(cur, en["text"], "cuerpo", x=tx, y=cy, w=max(size * 4, w - (tx - x) - num_w - size),
                     bold=en["level"] == 1, align="left", toc_ref=en["page_id"])
            FT.apply_styles(doc)
            h = G.text_height(a)
        text(cur, "", "cuerpo", x=x + w - num_w, y=cy, w=num_w, align="right",
                 toc_ref=en["page_id"], toc_num=True)

        cy += h + size * (0.6 if en["level"] == 1 else 0.25)
    _renumber(doc)
    FT.apply_styles(doc)
    return {"entries": len(ens), "pages": pages}


def _renumber(doc: dict) -> None:
    """Pone en cada número del índice la página actual de su entrada (por id: sobrevive a mover páginas)."""
    where = {pg["id"]: k for k, pg in enumerate(doc["pages"])}
    for pg in doc["pages"]:
        for e in pg["elements"]:
            if e.get("toc_num"):
                k = where.get(e.get("toc_ref"))
                e["text"] = "" if k is None else str(FM.page_number(doc, k))
                e.pop("runs", None)


def update(doc: dict) -> dict | None:
    """Rehace el índice donde estaba, con los mismos niveles (None si el documento no tiene)."""
    info = doc.get("toc")
    if not info:
        return None
    k = next((k for k, pg in enumerate(doc["pages"]) if pg["id"] == info["page"]), None)
    if k is None:
        doc.pop("toc", None)
        remove(doc)
        return None
    return build(doc, k, info["x"], info["y"], info["w"], tuple(info["levels"]), info.get("title", "Índice"))


def outdated(doc: dict) -> bool:
    """¿Ha cambiado algo desde que se hizo (entradas o números)?"""
    info = doc.get("toc")
    if not info:
        return False
    want = [(e["text"], e["page_id"]) for e in entries(doc, tuple(info["levels"]))]
    where = {pg["id"]: k for k, pg in enumerate(doc["pages"])}
    have, nums_ok = [], True
    for pg in doc["pages"]:
        for e in sorted(pg["elements"], key=lambda e: (e["y"], e["x"])):
            if e.get("toc") and e.get("toc_ref") and not e.get("toc_num"):
                have.append((e["text"], e["toc_ref"]))
            if e.get("toc_num"):
                k = where.get(e.get("toc_ref"))
                nums_ok &= k is not None and e.get("text") == str(FM.page_number(doc, k))
    return want != have or not nums_ok
