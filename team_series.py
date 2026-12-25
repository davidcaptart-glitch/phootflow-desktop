"""«Equipo de la temporada»: un cartel por equipo, todos de la misma serie (sin Qt).

La serie (`<diseños>/series/<id>.json`) guarda lo común —cancha (`kind`), escudo, temporada («26/27»), colores— y una
fila por equipo: foto recortada, categoría (la escribe quien la conoce; hasta entonces «EQUIPO n», nunca se adivina)
y colores propios si los tiene. Cada fila tiene su diseño de GRAPHICS, plantilla «Equipo de la temporada»
(`champions` + `graphics_templates.campeones`): se puede retocar suelto, porque al cambiar algo común solo se rehacen
las capas de la plantilla (`champ.role`: fondo, palabra, escudo, etiqueta y año, equipo con su sombra y reflejo),
nunca lo añadido a mano. Todos con la misma línea de suelo y el equipo con la misma altura (`TEAM_H`), para que se
vean como serie. `export_all` = un archivo por cartel con el nombre de la categoría (sin nombres de personas: puede
haber menores)."""
from __future__ import annotations

import copy
import json
import os
import re
import time
import uuid

import champions as CH

TEMPLATE = "Equipo de la temporada"
WORDS = ("{category}", "CAMPEONES")            # lo grande: la categoría, o «Campeones»
TEAM_H = 0.42                                  # alto del equipo (de las cabezas a los pies) en fracción del alto
WORD_W = 0.94                                  # la palabra llena este ancho
SIZES = {"square": "Instagram cuadrado", "portrait": "Instagram vertical 4:5", "story": "Story / Reel",
         "poster": "Póster A3"}


def new(name: str = "Equipos de la temporada", season: str = "26/27", kind: str = "basket") -> dict:
    return {"id": uuid.uuid4().hex[:12], "name": name, "season": season, "kind": kind, "crest": "",
            "colors": list(CH.DEFAULT_COLORS), "word": "{category}", "size": "square", "items": [],
            "modified": time.time()}


def add_team(s: dict, cutout: str, category: str = "", source: str = "") -> dict:
    """Una fila nueva. `cutout` = PNG con transparencia del equipo; `source` = la foto de la que sale (solo el nombre
    del archivo de la cámara: nada de nombres de personas)."""
    it = {"id": uuid.uuid4().hex[:10], "cutout": cutout, "category": category.strip(), "colors": None,
          "source": os.path.basename(source), "design": ""}
    s["items"].append(it)
    return it


def label(s: dict, it: dict) -> str:
    """La categoría o, sin ella, «EQUIPO n»."""
    return it.get("category") or f"EQUIPO {s['items'].index(it) + 1}"


def word_of(s: dict, it: dict) -> str:
    w = s.get("word") or "{category}"
    return label(s, it) if w == "{category}" else w


def split_word(text: str, max_one: int = 11) -> str:
    """En una línea si es corta; si no, en dos, por el espacio que más iguala las dos mitades."""
    t = " ".join(text.upper().split())
    if len(t) <= max_one or " " not in t:
        return t
    best, cut = None, None
    for m in re.finditer(" ", t):
        a, b = t[:m.start()], t[m.end():]
        d = abs(len(a) - len(b))
        if best is None or d < best:
            best, cut = d, (a, b)
    return "\n".join(cut)


def fit_word(el: dict, width: float, box_h: float) -> dict:
    """La letra que hace que la línea más ancha llene `width` sin pasar de `box_h` de alto."""
    import graphics_engine as G
    from PySide6.QtGui import QFont, QFontMetricsF
    lines = el["text"].split("\n")
    f = QFont(el.get("font", "Impact"))
    f.setPixelSize(100)
    fm = QFontMetricsF(f)
    wmax = max(fm.horizontalAdvance(ln) for ln in lines) or 1.0
    size = 100.0 * width / wmax
    el.update(size=round(size, 1), size_max=round(size, 1), w=width)
    el.pop("fit_h", None)
    el["h"] = G.text_height(el)
    while el["h"] > box_h and el["size"] > 8:
        el["size"] = round(el["size"] * 0.95, 1)
        el["size_max"] = el["size"]
        el["h"] = G.text_height(el)
    return el


def _colors(s, it):
    return list(it.get("colors") or s.get("colors") or CH.DEFAULT_COLORS)


ROLES = ("bg", "word", "crest", "tag", "year", "team", "shadow", "reflection")


def build(s: dict, it: dict, d: dict | None = None, folder: str | None = None) -> dict:
    """El diseño de la fila: nuevo, o `d` (ya retocado) con las capas de la plantilla al día y lo demás intacto."""
    import graphics_engine as G
    import graphics_templates as GT
    size = SIZES.get(s.get("size", "square"), SIZES["square"])
    fresh = G.design_from_preset(size)
    fresh["elements"] = GT.campeones(fresh, s.get("kind", "basket"))
    W, H = fresh["w"], fresh["h"]
    cols = _colors(s, it)
    by = {(e.get("champ") or {}).get("role"): e for e in fresh["elements"]}
    CH.recolor(fresh, cols, s.get("kind", "basket"))
    # palabra: la categoría llenando el ancho, en una o dos líneas; se lee aunque el equipo tape la parte de abajo
    w = by["word"]
    w["text"] = split_word(word_of(s, it))
    top = by["crest"]["y"] + by["crest"]["h"] * 1.02
    hz, fl = CH.layout(W, H)
    room = H * (hz + 0.02) - top
    fit_word(w, W * WORD_W, room)
    w["x"] = (W - w["w"]) / 2
    w["y"] = top + max(0.0, (room - w["h"]) * 0.35)
    by["year"]["text"] = s.get("season") or "26/27"
    if s.get("crest") and os.path.exists(s["crest"]):
        by["crest"]["path"] = s["crest"]
    # el equipo: mismo suelo y misma altura en toda la serie
    team = by["team"]
    under = []
    if it.get("cutout") and os.path.exists(it["cutout"]):
        import numpy as np
        from PIL import Image
        with Image.open(it["cutout"]) as im:
            rgba = np.asarray(im.convert("RGBA"))
        rgba = CH.trim(rgba)
        feet = CH.feet_line(rgba[..., 3])
        th, tw = rgba.shape[:2]
        want_h = TEAM_H * H / max(feet, 1e-3)              # alto del recorte para que el equipo mida TEAM_H
        want_w = want_h * tw / th
        if want_w > W * 0.98:                              # muy ancho: cabe a lo ancho (personas algo menores)
            want_w = W * 0.98
            want_h = want_w * th / tw
        floor_y = H * fl
        team.update(x=(W - want_w) / 2, w=want_w, y=floor_y - want_h * feet, h=want_h * feet)
        under = CH.place_team(fresh, team, rgba, folder)
        team.update(x=(W - want_w) / 2, w=want_w, h=want_h, y=floor_y - want_h * feet)
        i = fresh["elements"].index(team)
        fresh["elements"][i:i] = under
    fresh["name"] = f"{TEMPLATE} · {label(s, it)}"
    fresh["series"] = {"id": s["id"], "item": it["id"]}
    if d is None:
        G.sync_page(fresh)
        return fresh
    # ya existía: se cambian solo las capas de la plantilla, en su sitio; lo añadido a mano se queda
    old = [e for e in d["elements"] if (e.get("champ") or {}).get("role") not in ROLES]
    keep_pos = {}
    for e in d["elements"]:
        r = (e.get("champ") or {}).get("role")
        if r in ("crest", "tag", "year") and e.get("moved"):
            keep_pos[r] = {k: e[k] for k in ("x", "y", "w", "h", "rot") if k in e}
    new_els = []
    for e in fresh["elements"]:
        r = (e.get("champ") or {}).get("role")
        if r in keep_pos:
            e.update(keep_pos[r])
        new_els.append(e)
    d["elements"] = new_els + old
    d["w"], d["h"], d["unit"] = fresh["w"], fresh["h"], fresh.get("unit", d.get("unit"))
    d["name"], d["series"] = fresh["name"], fresh["series"]
    G.sync_page(d)
    return d


def folder_of(cfg_dir: str) -> str:
    p = os.path.join(cfg_dir, "diseños", "series")
    os.makedirs(p, exist_ok=True)
    return p


def save(s: dict, cfg_dir: str) -> str:
    s["modified"] = time.time()
    p = os.path.join(folder_of(cfg_dir), f"{s['id']}.json")
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=1)
    os.replace(p + ".tmp", p)
    return p


def load(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        s = json.load(f)
    s.setdefault("items", [])
    return s


def update_all(s: dict, cfg_dir: str) -> list[str]:
    """Rehace las capas de la plantilla de todos los carteles (tras cambiar algo común) y los guarda."""
    import graphics_engine as G
    ddir = G.designs_dir(cfg_dir)
    rec = os.path.join(ddir, "recortes")
    os.makedirs(rec, exist_ok=True)
    out = []
    for it in s["items"]:
        d = None
        if it.get("design") and os.path.exists(it["design"]):
            try:
                d = G.load(it["design"])
            except (OSError, ValueError):
                d = None
        d = build(s, it, d, rec)
        it["design"] = G.save(d, ddir)
        out.append(it["design"])
    save(s, cfg_dir)
    return out


def safe_name(text: str) -> str:
    t = re.sub(r'[\\/:*?"<>|\n]+', " ", text).strip()
    return re.sub(r"\s+", " ", t)[:60] or "Equipo"


def export_all(s: dict, cfg_dir: str, folder: str, ext: str = ".jpg", scale: float = 1.0) -> list[str]:
    """Un archivo por cartel, con el nombre de la categoría (nunca pisa)."""
    import graphics_engine as G
    os.makedirs(folder, exist_ok=True)
    cache = G.ImageCache()
    files = []
    for it in s["items"]:
        if not it.get("design") or not os.path.exists(it["design"]):
            update_all(s, cfg_dir)
        d = G.load(it["design"])
        base = os.path.join(folder, safe_name(label(s, it)))
        p, k = base + ext, 2
        while os.path.exists(p):
            p, k = f"{base} ({k}){ext}", k + 1
        G.export_raster(d, p, cache, scale)
        files.append(p)
    try:
        import export_visible as EV
        EV.note_exports(files, s.get("name", TEMPLATE), "graphics")
    except Exception:
        pass
    return files
