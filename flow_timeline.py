"""FLOW · línea temporal visual (sin interfaz).

Con las fotos de la biblioteca (o de una sesión de Events) dibuja la jornada como una línea: los momentos son los
capítulos de STORY (`flow_story.chapters`: una pausa de más de `gap_min` minutos entre fotos abre otro), cada uno
con un hito en la línea, su hora y su nombre, y sus mejores fotos (puntuación de Events, estrellas, favoritas)
alternando arriba y abajo. Son elementos normales —forma, texto y marcos de foto enlazados a la biblioteca con
`flow_assets.place`— marcados `timeline` = id y agrupados por hito, así que se mueven, se editan y se exportan como
cualquier otro. En un documento de lienzo libre va todo en una página que se alarga; en los demás, `per_page` hitos
por página en páginas nuevas.
"""
from __future__ import annotations

import graphics_engine as G
import flow_assets as FA
import flow_model as FM
import flow_story as FS
import flow_text as FT

STYLE = {"line": "#1F2534", "dot": "#F50D8A", "line_w": 0.004, "dot_r": 0.012}


def moments(recs: list[dict], gap_min: float = 40, names: list[str] | None = None, size_of=None,
            info: dict | None = None) -> list[dict]:
    """[{name, start, end, photos (de mejor a peor)}] en orden de hora. Con `info` (`flow_moments.analyze`): paradas
    por momento con su nombre, la foto típica delante y las demás, distintas entre sí."""
    photos = FS.sort_photos(FS.photo_info(recs, size_of), "time")
    if info and photos:
        import flow_moments as FMO
        chs = FMO.chapters(photos, info, gap_min, names)
    else:
        chs = FS.chapters(photos, gap_min, names)
    out = []
    for ch in chs:
        ps = ch["photos"]
        best = sorted(ps, key=lambda p: -p["score"])
        if info:
            first = FMO.hero(ps, info, ch.get("moment", ""))
            pick = FMO.diverse(best, info, len(best), first)
            best = pick
        out.append({"name": ch["name"], "start": ps[0]["time"], "end": ps[-1]["time"],
                    "photos": best, "count": len(ps)})
    return out


def _hour(t: float) -> str:
    import datetime as dt
    return dt.datetime.fromtimestamp(t).strftime("%H:%M") if t else ""


def _stop(doc, j, tid, m, cx, axis_y, span, up, per_stop, style, area):
    """Un hito: punto en la línea, hora, nombre y fotos a un lado."""
    x0, y0, w, h = area
    gid = "tl" + G.new_id()[:10]
    r = style["dot_r"] * min(w, h)
    dot = FM.add_shape(doc, j, "ellipse", fill=style["dot"], stroke="#00000000", stroke_w=0.0)
    dot.update(x=cx - r, y=axis_y - r, w=2 * r, h=2 * r, timeline=tid, group=gid, name=f"Hito · {m['name']}")
    gap = FS.gap(doc)
    label_h = h * 0.06
    # hora y nombre al otro lado de las fotos
    ty = axis_y + r + gap / 2 if up else axis_y - r - gap / 2 - label_h * 1.6
    hour = FM.add_text(doc, j, _hour(m["start"]) or m["name"], "body")
    FT.set_para_style(doc, hour, "pie")
    hour.update(x=cx - span / 2, y=ty, w=span, align="center", timeline=tid, group=gid, bold=True)
    name = FM.add_text(doc, j, m["name"] if _hour(m["start"]) not in m["name"] else f"{m['count']} fotos", "body")
    FT.set_para_style(doc, name, "pie")
    FT.apply_styles(doc)
    name.update(x=cx - span / 2, y=ty + G.text_height(hour), w=span, align="center", timeline=tid, group=gid)
    # fotos: columna sobre (o bajo) el punto
    ps = m["photos"][:per_stop]
    if not ps:
        return
    room = (axis_y - r - gap - y0) if up else (y0 + h - axis_y - r - gap)
    fw = span - gap
    each = (room - gap * (len(ps) - 1)) / len(ps)
    for k, p in enumerate(ps):
        fh = min(each, fw / max(p["aspect"], 0.3))
        ww = min(fw, fh * p["aspect"])
        fy = (axis_y - r - gap - (k + 1) * fh - k * gap) if up else (axis_y + r + gap + k * (fh + gap))
        rec = p["rec"]
        FA.place(doc, rec)
        FM.add_frame(doc, j, cx - ww / 2, fy, ww, fh, asset=rec["id"], path=rec["path"], name=rec.get("name", ""),
                     timeline=tid, group=gid)


def build(doc: dict, recs: list[dict], at: int | None = None, gap_min: float = 40, per_page: int = 5,
          per_stop: int = 2, title: str = "", names: list[str] | None = None, size_of=None,
          style: dict | None = None, info: dict | None = None) -> dict:
    """Añade la línea temporal detrás de la página `at` (al final si None). Devuelve {id, pages, moments, photos}."""
    st = dict(STYLE, **(style or {}))
    ms = moments(recs, gap_min, names, size_of, info)
    if not ms:
        return {"id": "", "pages": [], "moments": 0, "photos": 0}
    FT.ensure_styles(doc)
    tid = "t" + G.new_id()[:10]
    canvas = doc.get("kind") == FM.CANVAS
    groups = [ms] if canvas else [ms[k:k + per_page] for k in range(0, len(ms), max(1, per_page))]
    pos = len(doc["pages"]) if at is None else at + 1
    master = doc["pages"][min(pos - 1, len(doc["pages"]) - 1)].get("master") if doc["pages"] else None
    new = []
    for gi, grp in enumerate(groups):
        j = FM.add_page(doc, pos, master)
        pos += 1
        new.append(doc["pages"][j]["id"])
        pg = doc["pages"][j]
        pg["timeline_page"] = tid
        x, y, w, h = FS.area(doc, j)
        if canvas:                                   # el lienzo libre se alarga para que quepan todos
            pw, ph = FM.page_size(doc, pg)
            unit = h * 0.45
            need = unit * len(grp)
            if need > w:
                pg["w"] = pw + (need - w)
                x, y, w, h = FS.area(doc, j)
        if title and gi == 0:
            t = FM.add_text(doc, j, title, "title")
            FT.set_para_style(doc, t, "titulo")
            FT.apply_styles(doc)
            t.update(x=x, y=y, w=w, timeline=tid)
            th = G.text_height(t) + FS.gap(doc)
            y, h = y + th, h - th
        axis_y = y + h / 2
        line = FM.add_shape(doc, j, "rect", fill=st["line"], stroke="#00000000", stroke_w=0.0)
        lw = max(1.0, st["line_w"] * min(w, h))
        line.update(x=x, y=axis_y - lw / 2, w=w, h=lw, timeline=tid, name="Línea temporal")
        span = w / len(grp)
        for k, m in enumerate(grp):
            _stop(doc, j, tid, m, x + span * (k + 0.5), axis_y, span, k % 2 == 0, per_stop, st, (x, y, w, h))
    pages = [k for k, p in enumerate(doc["pages"]) if p["id"] in set(new)]
    return {"id": tid, "pages": pages, "moments": len(ms),
            "photos": sum(min(per_stop, m["count"]) for m in ms)}


def elements(doc: dict, tid: str) -> list[dict]:
    return [e for pg in doc["pages"] for e in pg["elements"] if e.get("timeline") == tid]


def remove(doc: dict, tid: str) -> int:
    """Quita la línea temporal (y sus páginas si se quedan vacías). Devuelve cuántos elementos quitó."""
    n = 0
    for pg in doc["pages"]:
        before = len(pg["elements"])
        pg["elements"] = [e for e in pg["elements"] if e.get("timeline") != tid]
        n += before - len(pg["elements"])
    keep = [pg for pg in doc["pages"] if not (pg.get("timeline_page") == tid and not pg["elements"])]
    doc["pages"] = keep or doc["pages"][:1]
    return n
