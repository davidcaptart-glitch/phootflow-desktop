"""FLOW · STORY (sin interfaz): maquetar un álbum o una revista con una secuencia de fotos.

Las fotos (fichas de la biblioteca de Flow) se ordenan por la hora de la toma (EXIF; si no, el orden de la sesión de
Events o la fecha del archivo), se parten en **capítulos** donde hay un hueco de tiempo largo (preparativos,
ceremonia, banquete…) y se reparten en páginas con **plantillas de página** elegidas por la orientación de las
fotos, para recortar lo menos posible. Las mejores fotos (puntuación de Events o estrellas de la biblioteca) pueden
ir solas a página completa. Cada capítulo puede abrir con una página de título (`page["section"]` = su nombre, lo
que usa `{seccion}`).

Todo se coloca en marcos de foto normales (`FM.add_frame` con el recurso), dentro de los márgenes y con un hueco
común; después se puede cambiar como cualquier otra página. Nada toca los archivos de las fotos.
"""
from __future__ import annotations

import datetime as dt
import os

import flow_assets as FA
import flow_model as FM

# plantillas de página: celdas (x, y, w, h) en fracciones del área dentro de los márgenes
LAYOUTS: dict[int, list[tuple[str, list[tuple[float, float, float, float]]]]] = {
    1: [("Página completa", [(0, 0, 1, 1)])],
    2: [("Dos en columna", [(0, 0, .5, 1), (.5, 0, .5, 1)]),
        ("Dos en fila", [(0, 0, 1, .5), (0, .5, 1, .5)]),
        ("Grande y estrecha", [(0, 0, .66, 1), (.66, 0, .34, 1)])],
    3: [("Una arriba, dos abajo", [(0, 0, 1, .55), (0, .55, .5, .45), (.5, .55, .5, .45)]),
        ("Tres columnas", [(0, 0, 1 / 3, 1), (1 / 3, 0, 1 / 3, 1), (2 / 3, 0, 1 / 3, 1)]),
        ("Una a la izquierda, dos a la derecha", [(0, 0, .6, 1), (.6, 0, .4, .5), (.6, .5, .4, .5)]),
        ("Tres filas", [(0, 0, 1, 1 / 3), (0, 1 / 3, 1, 1 / 3), (0, 2 / 3, 1, 1 / 3)])],
    4: [("Cuadrícula", [(0, 0, .5, .5), (.5, 0, .5, .5), (0, .5, .5, .5), (.5, .5, .5, .5)]),
        ("Una grande y tres", [(0, 0, 1, .6), (0, .6, 1 / 3, .4), (1 / 3, .6, 1 / 3, .4), (2 / 3, .6, 1 / 3, .4)]),
        ("Cuatro columnas", [(k / 4, 0, .25, 1) for k in range(4)])],
}
DENSITY = {"airy": ("Aireado", (1, 2, 2)), "normal": ("Normal", (2, 3, 2, 4)), "dense": ("Muchas fotos", (3, 4, 4)),
           "fit": ("Repartir en las páginas en blanco", None)}
# «fit»: los grupos se eligen para llenar las páginas en blanco que ya hay (un álbum creado con sus páginas)
FIT_SIZES = ((1,), (1, 1, 2), (1, 2), (1, 2, 2), (2,), (2, 2, 3), (2, 3), (2, 3, 3), (3,), (3, 3, 4), (3, 4),
             (3, 4, 4), (4,))


# ------------------------------------------------------------------ datos de cada foto
def _exif_time(path: str) -> float | None:
    try:
        import exifread
        with open(path, "rb") as f:
            t = exifread.process_file(f, details=False, stop_tag="EXIF DateTimeOriginal")
        v = t.get("EXIF DateTimeOriginal") or t.get("Image DateTime")
        if v:
            return dt.datetime.strptime(str(v)[:19], "%Y:%m:%d %H:%M:%S").timestamp()
    except Exception:
        pass
    return None


def photo_info(recs: list[dict], size_of=None) -> list[dict]:
    """[{id, rec, aspect, time, score}] de las fichas que son fotos o imágenes. `size_of(path)` → (w, h); por
    defecto, el de Graphics (lee la cabecera o revela el RAW si hace falta)."""
    if size_of is None:
        import graphics_engine as G
        cache = G.ImageCache()
        size_of = cache.full_size
    out = []
    for r in recs:
        if r.get("kind") not in ("photo", "image") or not os.path.exists(r.get("path", "")):
            continue
        try:
            w, h = size_of(r["path"])
        except Exception:
            w, h = 3, 2
        meta = r.get("meta") or {}
        t = _exif_time(r["path"])
        if t is None:
            t = r.get("mtime") or 0.0
        score = float(meta.get("score") or 0.0) + float(r.get("rating") or 0) / 5 + (0.5 if r.get("favorite") else 0)
        out.append({"id": r["id"], "rec": r, "aspect": (w / h) if w and h else 1.5, "time": float(t),
                    "order": meta.get("order", 0), "score": score})
    return out


def sort_photos(photos: list[dict], by: str = "time") -> list[dict]:
    if by == "time":
        return sorted(photos, key=lambda p: (p["time"], p["order"]))
    if by == "order":
        return sorted(photos, key=lambda p: p["order"])
    return list(photos)


def chapters(photos: list[dict], gap_min: float = 40, names: list[str] | None = None) -> list[dict]:
    """Capítulos donde entre dos fotos seguidas pasa más de `gap_min` minutos. [{name, photos}]."""
    out: list[dict] = []
    for p in photos:
        if not out or (gap_min and p["time"] - out[-1]["photos"][-1]["time"] > gap_min * 60):
            out.append({"name": "", "photos": []})
        out[-1]["photos"].append(p)
    for n, c in enumerate(out):
        c["name"] = (names[n] if names and n < len(names) and names[n] else
                     _when(c["photos"][0]["time"]) or f"Capítulo {n + 1}")
    return out


def _when(t: float) -> str:
    if not t:
        return ""
    d = dt.datetime.fromtimestamp(t)
    part = "Noche" if d.hour < 6 or d.hour >= 20 else "Mañana" if d.hour < 13 else "Tarde"
    return f"{part} · {d:%H:%M}"


# ------------------------------------------------------------------ elegir plantillas
def _crop_loss(aspect: float, cell_aspect: float) -> float:
    """Parte de la foto que se pierde al llenar la celda (0 = nada)."""
    r = aspect / cell_aspect
    return 1 - (1 / r if r > 1 else r)


def best_layout(group: list[dict], area_aspect: float) -> tuple[str, list[tuple], float]:
    """La plantilla del número de fotos del grupo que menos recorta (las fotos en su orden). (nombre, celdas,
    pérdida media)."""
    best = None
    for name, cells in LAYOUTS[len(group)]:
        loss = sum(_crop_loss(p["aspect"], (c[2] * area_aspect) / c[3]) for p, c in zip(group, cells)) / len(group)
        if best is None or loss < best[2] - 1e-9:
            best = (name, cells, loss)
    return best


FIT_TOL = 0.6          # en «fit», lo que pesa cada foto de más o de menos frente al recorte (normal: 0,08)


def plan(photos: list[dict], area_aspect: float, density: str = "normal", heroes: float = 0.1,
         tol: float = 0.08) -> list[dict]:
    """Páginas para una secuencia: [{layout, cells, photos}]. Las del `heroes` mejor puntuadas (fracción) van solas;
    el resto, en grupos según la densidad, eligiendo para cada grupo el tamaño (±1) que menos recorta."""
    if not photos:
        return []
    sizes = density if isinstance(density, tuple) else (DENSITY.get(density) or DENSITY["normal"])[1] \
        or DENSITY["normal"][1]
    ranked = sorted((p["score"] for p in photos), reverse=True)
    cut = ranked[max(0, int(len(photos) * heroes) - 1)] if heroes > 0 and any(ranked) else None
    # destacadas = las `heroes` mejores; con empates en el corte, solo hasta completar la cuenta (por orden), no
    # todas las que empatan (si todas valen lo mismo, todas irían solas)
    hero_ids = set()
    if cut is not None:
        k = max(1, int(len(photos) * heroes))
        above = [p for p in photos if p["score"] > cut]
        ties = [p for p in photos if p["score"] == cut and p["score"] > 0]
        hero_ids = {id(p) for p in above + ties[:max(0, k - len(above))]}
    pages, i, k = [], 0, 0
    while i < len(photos):
        p = photos[i]
        if id(p) in hero_ids:
            name, cells, _ = best_layout([p], area_aspect)
            pages.append({"layout": name, "cells": cells, "photos": [p]})
            i += 1
            continue
        want = sizes[k % len(sizes)]
        k += 1
        options = []
        for n in {max(1, want - 1), want, min(4, want + 1)}:
            grp = photos[i:i + n]
            if not grp:
                continue
            if cut is not None:      # una destacada no se mete en un grupo: corta antes
                stop = next((j for j, q in enumerate(grp) if id(q) in hero_ids), len(grp))
                grp = grp[:max(1, stop)]
            name, cells, loss = best_layout(grp, area_aspect)
            options.append((loss + tol * abs(len(grp) - want), len(grp), name, cells))
        _, n, name, cells = min(options)
        pages.append({"layout": name, "cells": cells, "photos": photos[i:i + n]})
        i += n
    return pages


# ------------------------------------------------------------------ colocar en el documento
def area(doc: dict, i: int) -> tuple[float, float, float, float]:
    w, h = FM.page_size(doc, doc["pages"][i])
    t, r, b, l = FM.margins(doc, i)
    return l, t, w - l - r, h - t - b


def gap(doc: dict) -> float:
    return float(doc["layout"].get("gutter") or 0.0) or (doc["w"] * 0.015)


def cell_box(doc: dict, i: int, cell) -> tuple[float, float, float, float]:
    """(x, y, w, h) de una celda de plantilla en la página i, con el hueco común."""
    x, y, w, h = area(doc, i)
    g, (cx, cy, cw, chh) = gap(doc), cell
    return (x + cx * w + (g / 2 if cx > 0 else 0), y + cy * h + (g / 2 if cy > 0 else 0),
            cw * w - (g / 2 if cx > 0 else 0) - (g / 2 if cx + cw < 0.999 else 0),
            chh * h - (g / 2 if cy > 0 else 0) - (g / 2 if cy + chh < 0.999 else 0))


def empty_frames(doc: dict, start: int = 0) -> list[tuple[int, dict]]:
    """Marcos de foto vacíos (sin foto ni recurso) de las páginas desde `start`, en orden de lectura."""
    out = []
    for i in range(start, len(doc["pages"])):
        els = [e for e in doc["pages"][i]["elements"] if e.get("type") == "image" and not e.get("path")
               and not e.get("asset") and not e.get("field") and not e.get("locked")]
        out += [(i, e) for e in sorted(els, key=lambda e: (round(e["y"] / max(doc["h"] * 0.05, 1)), e["x"]))]
    return out


def fill_frames(doc: dict, photos: list[dict], start: int = 0, window: int = 4) -> list[dict]:
    """Rellena los marcos vacíos con las fotos en su orden; para cada marco elige, entre las `window` siguientes,
    la que menos se recorta en él. Devuelve las que no han cabido."""
    left = list(photos)
    for _, el in empty_frames(doc, start):
        if not left:
            break
        cand = left[:window]
        best = min(cand, key=lambda p: _crop_loss(p["aspect"], el["w"] / max(el["h"], 1e-6)))
        left.remove(best)
        rec = best["rec"]
        FA.place(doc, rec)
        el.update(asset=rec["id"], path=rec["path"], name=rec.get("name", el.get("name", "")), fx=0.5, fy=0.5,
                  zoom=1.0)
    return left


def _fit_density(doc: dict, chs: list[dict], pos: int, named: bool, chapter_pages: bool, heroes: float):
    """Los grupos por página (de `FIT_SIZES`) con los que las fotos ocupan las páginas en blanco desde `pos`
    sin pasarse; si no caben ni con 4 por página, los más llenos. Sin páginas en blanco, «normal»."""
    blank = blank_after(doc, pos - 1)
    if not blank:
        return "normal"
    titles = len(chs) if (chapter_pages and named) else 0
    _, _, aw, ah = area(doc, max(0, pos - 1))
    best = None
    for sizes in FIT_SIZES:
        n = titles + sum(len(plan(ch["photos"], aw / ah, sizes, heroes, FIT_TOL)) for ch in chs)
        key = (n > blank, abs(blank - n))
        if best is None or key < best[0]:
            best = (key, sizes)
    return best[1]


def blank_after(doc: dict, i: int) -> int:
    """Páginas en blanco seguidas detrás de la página i."""
    n = 0
    for pg in doc["pages"][i + 1:]:
        if not _blank(pg):
            break
        n += 1
    return n


def _blank(pg: dict) -> bool:
    """Página sin nada propio (ni elementos, ni cubierta, ni sección): la de un documento recién creado."""
    return not pg.get("elements") and not pg.get("cover") and not pg.get("section") and not pg.get("name")


def build(doc: dict, recs: list[dict], at: int | None = None, density: str = "normal", heroes: float = 0.1,
          by: str = "time", gap_min: float = 40, chapter_pages: bool = True, names: list[str] | None = None,
          size_of=None, title_role: str = "title", fill: bool = True, info: dict | None = None,
          given: list[dict] | None = None, chapter_page=None, reuse_blank: bool = True) -> dict:
    """Añade al documento las páginas del álbum detrás de la página `at` (al final si None). Devuelve
    {pages: [índices nuevos], chapters: n, photos: n, filled: en marcos que ya había, loss: pérdida media}.
    Con `fill`, primero rellena los marcos vacíos desde la página `at` (una plantilla) y maqueta el resto.
    Con `info` (`flow_moments.analyze`), capítulos por momento con su nombre y la foto que abre cada uno, sola.
    Con `given` = [{name, recs, …}] los capítulos son esos, en ese orden y con las fotos como vienen (`recs`, `by`,
    `gap_min`, `names`, `fill` e `info` no cuentan); cada uno abre con su página aunque sea el único, y el resultado
    lleva además `chapter_of` = {id de página: n.º de capítulo}. `chapter_page(doc, i, capítulo)` pinta esa página en
    lugar del título de siempre.
    Con `reuse_blank`, las páginas en blanco que ya había detrás de `at` (las de un álbum recién creado con sus
    páginas) se usan antes de añadir otras; `blank_left` = las que siguen en blanco."""
    if given is not None:
        fill, photos = False, []
    else:
        photos = sort_photos(photo_info(recs, size_of), by)
    filled = 0
    if fill:
        rest = fill_frames(doc, photos, 0 if at is None else at)
        filled = len(photos) - len(rest)
        photos = rest
    if given is not None:
        chs = [dict(c, photos=photo_info(c["recs"], size_of)) for c in given]
        photos = [p for c in chs for p in c["photos"]]
    elif info and photos:
        import flow_moments as FMO
        chs = FMO.boost(FMO.chapters(photos, info, gap_min if by == "time" else 0, names), info)
    else:
        chs = chapters(photos, gap_min if by == "time" else 0, names) if photos else []
    pos = len(doc["pages"]) if at is None else at + 1
    tol = 0.08
    if density == "fit":
        density = _fit_density(doc, chs, pos, given is not None or len(chs) > 1, chapter_pages, heroes)
        tol = FIT_TOL if isinstance(density, tuple) else tol
    master = doc["pages"][min(at if at is not None else len(doc["pages"]) - 1, len(doc["pages"]) - 1)].get("master") \
        if doc["pages"] else None
    new_pages, losses, chapter_of = [], [], {}
    named = len(chs) > 1 or given is not None
    reused = []

    def take(at_pos: int) -> int:
        if reuse_blank and at_pos < len(doc["pages"]) and _blank(doc["pages"][at_pos]):
            reused.append(at_pos)
            return at_pos
        return FM.add_page(doc, at_pos, master)
    for n, ch in enumerate(chs):
        if chapter_pages and named:
            j = take(pos)
            pos += 1
            new_pages.append(j)
            doc["pages"][j]["section"] = ch["name"]
            chapter_of[doc["pages"][j]["id"]] = n
            if chapter_page is not None:
                chapter_page(doc, j, ch)
            else:
                x, y, w, h = area(doc, j)
                t = FM.add_text(doc, j, ch["name"], title_role)
                t.update(x=x, w=w, y=y + h * 0.42, align="center")
        _, _, aw, ah = area(doc, max(0, pos - 1))
        for pg in plan(ch["photos"], aw / ah, density, heroes, tol):
            j = take(pos)
            pos += 1
            new_pages.append(j)
            chapter_of[doc["pages"][j]["id"]] = n
            doc["pages"][j]["section"] = ch["name"] if named else doc["pages"][j].get("section", "")
            for p, cell in zip(pg["photos"], pg["cells"]):
                fx, fy, fw, fh = cell_box(doc, j, cell)
                rec = p["rec"]
                FA.place(doc, rec)
                FM.add_frame(doc, j, fx, fy, fw, fh, asset=rec["id"], path=rec["path"], name=rec.get("name", ""))
                losses.append(_crop_loss(p["aspect"], fw / max(fh, 1e-6)))
    # las páginas añadidas antes de otras desplazan los índices: devolver los finales
    ids = {doc["pages"][j]["id"] for j in new_pages}
    final = [i for i, pg in enumerate(doc["pages"]) if pg["id"] in ids]
    res = {"pages": final, "chapters": len(chs), "photos": len(photos) + filled, "filled": filled,
           "loss": sum(losses) / len(losses) if losses else 0.0, "reused": len(reused),
           "blank_left": sum(1 for pg in doc["pages"][(0 if at is None else at + 1):] if _blank(pg))}
    return res if given is None else dict(res, chapter_of=chapter_of)
