"""«Equipo de la temporada»: un cartel por equipo, todos de la misma serie (sin Qt).

La serie (`<diseños>/series/<id>.json`) guarda lo común —cancha (`kind`), escudo, temporada («26/27»), colores— y una
fila por equipo: foto recortada, categoría (la escribe quien la conoce; hasta entonces «EQUIPO n», nunca se adivina)
y colores propios si los tiene. Cada fila tiene su diseño de GRAPHICS, plantilla «Equipo de la temporada»
(`champions` + `graphics_templates.campeones`): se puede retocar suelto, porque al cambiar algo común solo se rehacen
las capas de la plantilla (`champ.role`: fondo, palabra, escudo, etiqueta y año, equipo con su sombra y reflejo),
nunca lo añadido a mano. Todos con la misma línea de suelo; las cabezas de la fila de atrás tapan la palabra hasta
media altura (`arrange`). La línea aparte (`sub`: femenino, masculino…) va más pequeña encima de la palabra; vacía
no se pinta ni deja hueco. `export_all` = un archivo por cartel con el nombre de la categoría (sin nombres de personas: puede
haber menores)."""
from __future__ import annotations

import copy
import json
import os
import re
import time
import uuid

import numpy as np

import champions as CH

TEMPLATE = "Equipo de la temporada"
WORDS = ("{category}", "CAMPEONES")            # lo grande: la categoría, o «Campeones»
WORD_W = 0.94                                  # la palabra llena este ancho
SIZES = {"wide": "Cartel 40 × 30 cm", "screen": "Pantalla 4:3", "square": "Instagram cuadrado",
         "portrait": "Instagram vertical 4:5", "story": "Story / Reel", "poster": "Póster A3"}
WIDE_TEAM_H = 0.75                             # apaisado: el equipo, hasta este alto del cartel…
WIDE_TEAM_W = 0.90                             # …y este ancho
WIDE_FEET = 0.98                               # los pies, aquí (la pista de abajo se recorta)
WIDE_WORD_TOP = 0.128                          # arriba de las letras de la palabra
WIDE_WORD_H = 0.27                             # su alto como mucho: las cabezas, en su tercio de abajo


def new(name: str = "Equipos de la temporada", season: str = "26/27", kind: str = "basket") -> dict:
    return {"id": uuid.uuid4().hex[:12], "name": name, "season": season, "kind": kind, "crest": "",
            "colors": list(CH.DEFAULT_COLORS), "word": "{category}", "size": "square", "items": [],
            "modified": time.time()}


def add_team(s: dict, cutout: str, category: str = "", source: str = "", sub: str = "", src: str = "",
             mask: str = "") -> dict:
    """Una fila nueva. `cutout` = PNG con transparencia del equipo; `source` = la foto de la que sale (solo el nombre
    del archivo de la cámara: nada de nombres de personas)."""
    it = {"id": uuid.uuid4().hex[:10], "cutout": cutout, "category": category.strip(), "sub": sub.strip(), "colors": None,
          "source": os.path.basename(source), "design": "", "src": src, "mask": mask, "trim": None, "light": None}
    s["items"].append(it)
    return it


def group_photos(folder: str, min_people: int = 5) -> list[str]:
    """Las fotos de grupo de una carpeta según el análisis de EVENTS (caras y personas de cuerpo entero), por hora;
    sin análisis, todas las fotos. Solo lee."""
    import engine as E
    for cand in (os.path.join(folder, "Editadas", ".phootflow", "analisis.json"),
                 os.path.join(folder, ".phootflow", "analisis.json")):
        try:
            with open(cand, encoding="utf-8") as f:
                rows = json.load(f)
            break
        except (OSError, ValueError):
            rows = None
    if not rows:
        exts = tuple(E.RAW_EXT) + tuple(E.IMG_EXT)
        return sorted(os.path.join(folder, n) for n in os.listdir(folder) if n.lower().endswith(exts))
    out = []
    for name, r in rows.items():
        d = (r or {}).get("data") or {}
        per = [o for o in d.get("objects") or [] if o[0] == "persona" and (o[4] - o[2]) * (o[5] - o[3]) > 0.004]
        p = os.path.join(folder, name)
        if (int(d.get("faces") or 0) >= min_people or len(per) >= min_people) and os.path.exists(p):
            out.append((d.get("when") or "", p))
    return [p for _, p in sorted(out)]


def cut_photo(path: str, folder: str, side: int = 3000) -> tuple[str, str, dict] | None:
    """Recorta una foto de grupo sin ventana (para hacer varias seguidas y revisarlas luego): (PNG, máscara,
    cifras) en `folder`, o None si no se abre."""
    import numpy as np
    import group_cutout as GC
    import team_light as TL
    rgb = GC.load(path, side)
    if rgb is None:
        return None
    objs = GC.detect(rgb)
    a = GC.alpha(rgb, objs)
    rgba = np.dstack([GC.decontaminate(rgb, a), np.clip(a * 255 + 0.5, 0, 255).astype(np.uint8)])
    base = os.path.join(folder, os.path.splitext(os.path.basename(path))[0] + "_equipo")
    png, k = base + ".png", 2
    while os.path.exists(png):
        png, k = f"{base}-{k}.png", k + 1
    TL._save(png, np.ascontiguousarray(rgba), "RGBA")
    mp = os.path.splitext(png)[0] + "_mascara.png"
    TL._save(mp, rgba[..., 3].copy(), "L")
    return png, mp, GC.measure(a, objs)


def bg_warning(path: str, size: str) -> str:
    """Aviso si una imagen de fondo es pequeña para la medida del cartel ("" si vale)."""
    import graphics_engine as G
    from PIL import Image
    try:
        with Image.open(path) as im:
            iw, ih = im.size
    except OSError:
        return "No se puede abrir esa imagen."
    d = G.design_from_preset(SIZES.get(size, SIZES["wide"]))
    need = max(d["w"] / iw, d["h"] / ih) * 1.10
    if need <= 1.25:
        return ""
    mm = ""
    if d.get("unit") == "mm":
        ppi = 300 / need
        mm = f" A esa medida saldría a unos {ppi:.0f} ppp."
    return (f"La imagen mide {iw} × {ih} px y el cartel {d['w']:.0f} × {d['h']:.0f} px: se amplía ×{need:.1f}.{mm} "
            "En pantalla se verá bien; para imprimir, mejor una más grande.")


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


def _glyphs(el: dict):
    """(izquierda, arriba, derecha, abajo) de las letras de un texto, en coordenadas del diseño."""
    import graphics_engine as G
    r = G.text_outline(el).boundingRect()
    return el["x"] + r.left(), el["y"] + r.top(), el["x"] + r.right(), el["y"] + r.bottom()


def fit_word(el: dict, width: float, box_h: float) -> dict:
    """La letra con la que las letras (no la caja) llenan `width` sin pasar de `box_h` de alto. Los acentos de las
    mayúsculas (Í, Ú, È) cuentan en el alto: no se cortan."""
    import graphics_engine as G
    el.pop("fit_h", None)
    el.update(size=100.0, size_max=100.0, w=width * 3, x=0.0, y=0.0)
    el["h"] = G.text_height(el)
    x0, y0, x1, y1 = _glyphs(el)
    k = min(width / max(1.0, x1 - x0), box_h / max(1.0, y1 - y0))
    size = round(100.0 * k, 1)
    el.update(size=size, size_max=size, w=width * 1.08)
    el["h"] = G.text_height(el)
    el["fit_h"] = el["h"] + 0.5                     # autoajuste de GRAPHICS: si se escribe más, la letra baja
    return el


def arrange(d: dict, els: list, rgba=None, folder: str | None = None) -> list:
    """Coloca escudo, línea aparte, palabra y equipo: las letras llenan el ancho y las cabezas de la fila de atrás
    tapan la palabra más o menos hasta media altura de su última línea. Con `rgba` (el recorte) coloca también al
    equipo con los pies en el suelo y devuelve su sombra y reflejo (van debajo); si el equipo es muy ancho y queda
    más bajo, la palabra baja con él."""
    W, H = d["w"], d["h"]
    if CH.wide(W, H):
        return _arrange_wide(d, els, rgba, folder)
    by = {(e.get("champ") or {}).get("role"): e for e in els}
    hz, fl = CH.layout(W, H)
    crest, word, sub, team = by.get("crest"), by["word"], by.get("sub"), by["team"]
    nxt = (crest["y"] + crest["h"] * 1.04) if crest else H * 0.05
    sub_h = 0.0
    if sub is not None and sub.get("text", "").strip():
        import graphics_engine as G
        sub.update(x=W * 0.1, w=W * 0.8, y=nxt)
        sub["h"] = G.text_height(sub)
        sx0, sy0, sx1, sy1 = _glyphs(sub)
        sub["y"] += nxt - sy0                                  # las letras justo debajo del escudo
        sub["fit_h"] = sub["h"] + 0.5
        sub_h = (sy1 - sy0) + H * 0.014
    word["line"] = 0.9                                        # mayúsculas: las dos líneas, juntas
    room = H * (hz + 0.12) - nxt - sub_h                       # el equipo tapa la parte de abajo: puede bajar
    fit_word(word, W * WORD_W, max(H * 0.1, room))
    word["x"], word["y"] = (W - word["w"]) / 2, 0.0
    gx0, gy0, gx1, gy1 = _glyphs(word)
    word["x"] += W / 2 - (gx0 + gx1) / 2                       # las letras centradas, no la caja
    word["y"] = nxt + sub_h - gy0
    if sub is not None:
        if sub_h:                                              # cajas sin pisarse: las letras, algo más separadas
            word["y"] = max(word["y"], sub["y"] + sub["h"])
        else:
            import graphics_engine as G
            sub["h"] = G.text_height(sub)
            sub.update(fit_h=sub["h"] + 0.5, y=word["y"] - sub["h"] - 1, x=W * 0.4, w=W * 0.2)
    gx0, gy0, gx1, gy1 = _glyphs(word)
    lines = max(1, word["text"].count("\n") + 1)
    line_h = (gy1 - gy0) / lines
    target = gy1 - line_h * (0.5 if lines == 1 else 0.75)      # media palabra (en dos líneas, algo más arriba)
    floor_y = H * fl
    team.update(x=W * 0.01, w=W * 0.98, y=target, h=floor_y - target)
    if rgba is None:
        return []
    rgba = CH.trim(rgba)
    feet = CH.feet_line(rgba[..., 3])
    th, tw = rgba.shape[:2]
    want_h = (floor_y - target) / max(feet, 1e-3)
    want_w = want_h * tw / th
    if want_w > W * 0.98:                                      # muy ancho: cabe a lo ancho y baja la palabra
        want_w = W * 0.98
        want_h = want_w * th / tw
        drop = (floor_y - want_h * feet) - target
        for e in (word, sub):
            if e is not None:
                e["y"] += drop
    team.update(x=(W - want_w) / 2, w=want_w, y=floor_y - want_h * feet, h=want_h * feet)
    under = CH.place_team(d, team, rgba, folder)
    team.update(x=(W - want_w) / 2, w=want_w, h=want_h, y=floor_y - want_h * feet)
    return under


def _arrange_wide(d: dict, els: list, rgba=None, folder: str | None = None) -> list:
    """Apaisado. El equipo, lo más grande que quepa (`WIDE_TEAM_H` del alto, `WIDE_TEAM_W` del ancho) con los pies
    en `WIDE_FEET`; la palabra, de lado a lado sin tocar escudo ni etiqueta y con las cabezas tapando solo su tercio
    de abajo: si no cabe así, el equipo baja un poco. La línea aparte, arriba del todo, con su raya a cada lado."""
    import graphics_engine as G
    W, H = d["w"], d["h"]
    by = {(e.get("champ") or {}).get("role"): e for e in els}
    rules = [e for e in els if (e.get("champ") or {}).get("role") == "rule"]
    crest, word, sub, team, tag = by.get("crest"), by["word"], by.get("sub"), by["team"], by.get("tag")
    floor_y = H * WIDE_FEET
    has_sub = bool(sub is not None and sub.get("text", "").strip())
    # línea aparte
    if sub is not None:
        sub.update(x=W * 0.2, w=W * 0.6, y=H * 0.026)
        sub["h"] = G.text_height(sub)
        sub["fit_h"] = sub["h"] + 0.5
        if has_sub:
            sx0, sy0, sx1, sy1 = _glyphs(sub)
            sub["x"] += W / 2 - (sx0 + sx1) / 2
            sx0, sy0, sx1, sy1 = _glyphs(sub)
            mid = (sy0 + sy1) / 2
            for q, r in zip((-1, 1), rules):
                gap = W * 0.0195
                r.update(y=mid - r["h"] / 2, hidden=False,
                         x=(sx0 - gap - r["w"]) if q < 0 else (sx1 + gap))
        for r in rules if not has_sub else ():
            r["hidden"] = True
    # la palabra, entre escudo y etiqueta (o debajo de ellos, a todo el ancho, si así sale más grande); el tope de
    # las cabezas es el mismo en toda la serie: las letras más altas quedan tapadas en su tercio de abajo
    word["line"] = 0.9
    top = H * WIDE_WORD_TOP
    head_y = top + WIDE_WORD_H * H * 2 / 3
    side_l = (crest["x"] + crest["w"]) if crest else 0.0
    side_r = tag["x"] if tag else W
    margin = W * 0.012
    blocked = max(side_l, W - side_r) + margin
    under_side = max((crest["y"] + crest["h"]) if crest else 0, (tag["y"] + tag["h"] * 1.15) if tag else 0) + H * 0.01
    best = None
    for y_top, width in ((top, W - 2 * blocked), (max(top, under_side), W * 0.93)):
        box_h = max(H * 0.08, min(H * WIDE_WORD_H, 1.5 * (head_y - y_top)))
        width = min(width, W * 0.93)
        fit_word(word, width, box_h)
        gx0, gy0, gx1, gy1 = _glyphs(word)
        area = (gx1 - gx0) * (gy1 - gy0)
        if best is None or area > best[0] * 1.05:
            best = (area, y_top, width, box_h)
    _, y_top, width, box_h = best
    fit_word(word, width, box_h)
    word["x"], word["y"] = (W - word["w"]) / 2, 0.0
    gx0, gy0, gx1, gy1 = _glyphs(word)
    word["x"] += W / 2 - (gx0 + gx1) / 2
    word["y"] = y_top - gy0
    gh = gy1 - gy0
    h0, w0, cx = word["h"], word["w"], word["x"] + word["w"] / 2     # caja ceñida a las letras: no pisa la etiqueta
    for k in (1.03, 1.06, 1.12):
        nw = (gx1 - gx0) * k
        word.update(w=nw, x=cx - nw / 2)
        if G.text_height(word) <= h0 + 0.5:
            break
    else:
        word.update(w=w0, x=cx - w0 / 2)
    if sub is not None and not has_sub:                        # vacía: una caja estrecha que no pisa nada
        sub.update(x=W * 0.4, w=W * 0.2, h=min(sub["h"], max(1.0, word["y"] - sub["y"] - 1)))
        sub["fit_h"] = sub["h"]
    elif sub is not None and sub["y"] + sub["h"] > word["y"]:
        sub["h"] = sub["fit_h"] = max(1.0, word["y"] - sub["y"] - 1)
    # el equipo: cabezas en `head_y`, pies en el suelo; si es muy ancho, más pequeño (y la palabra se tapa menos)
    if rgba is not None:
        rgba = CH.trim(rgba)
        feet = CH.feet_line(rgba[..., 3])
        rh, rw = rgba.shape[:2]
        scale = min((floor_y - head_y) / max(1.0, rh * feet), H * WIDE_TEAM_H / max(1.0, rh * feet),
                    W * WIDE_TEAM_W / rw)
    else:
        team.update(x=W * (1 - WIDE_TEAM_W) / 2, w=W * WIDE_TEAM_W, y=head_y, h=floor_y - head_y)
        return []
    want_w, want_h = rw * scale, rh * scale
    head = floor_y - want_h * feet                             # si la palabra queda por encima de las cabezas,
    word["y"] += max(0.0, head + gh / 3 - (y_top + gh))        # baja: tapada en su tercio de abajo
    team.update(x=(W - want_w) / 2, w=want_w, y=floor_y - want_h * feet, h=want_h * feet)
    under = CH.place_team(d, team, rgba, folder)
    team.update(x=(W - want_w) / 2, w=want_w, h=want_h, y=floor_y - want_h * feet)
    return under


def _colors(s, it):
    return list(it.get("colors") or s.get("colors") or CH.DEFAULT_COLORS)


ROLES = ("bg", "shade", "word", "sub", "rule", "crest", "tag", "year", "team", "shadow", "reflection")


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
    bgi = it.get("bg_image") or s.get("bg_image")             # una imagen propia de fondo (común o de esa fila)
    if bgi and os.path.exists(bgi):
        by["bg"]["path"] = CH.image_background(bgi, int(W), int(H), float(s.get("bg_zoom", 1.10)))
        by["bg"]["champ"].update(painted=False, image=bgi)
    if CH.wide(W, H):                                         # apaisado: línea aparte y rayas del color del club
        for e in fresh["elements"]:
            if (e.get("champ") or {}).get("role") in ("sub", "rule"):
                e["fill" if e.get("type") == "shape" else "color"] = cols[0]
            elif (e.get("champ") or {}).get("role") == "word" and isinstance(e.get("tfx"), dict):
                e["tfx"]["color"] = cols[0]
    by["word"]["text"] = split_word(word_of(s, it))
    by["sub"]["text"] = (it.get("sub") or "").strip().upper()
    by["year"]["text"] = s.get("season") or "26/27"
    if s.get("crest") and os.path.exists(s["crest"]):
        by["crest"]["path"] = s["crest"]
    team = by["team"]
    rgba = None
    import numpy as np
    if it.get("cutout") and os.path.exists(it["cutout"]):
        from PIL import Image
        with Image.open(it["cutout"]) as im:
            rgba = np.asarray(im.convert("RGBA"))
    under = arrange(fresh, fresh["elements"], rgba, folder)
    if rgba is not None and it.get("src") and it.get("mask"):     # «Editar la luz en STUDIO» sin perder el recorte
        import team_light as TL
        if it.get("trim") is None:
            a8 = TL._read_l(it["mask"])
            ys, xs = np.nonzero(a8 > 8)
            it["trim"] = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1] if len(ys) else None
            it["light"] = TL.signature(it["src"])
        team["champ"].update(src=it["src"], mask=it["mask"], trim=it["trim"], light=it["light"])
        if TL.stale(team):
            TL.refresh(team, folder)
            it["light"] = team["champ"]["light"]
            it["cutout"] = team["path"]                          # la próxima vez, ya con la luz nueva
            from PIL import Image
            with Image.open(team["path"]) as im:
                rgba = np.asarray(im.convert("RGBA"))
            under = arrange(fresh, fresh["elements"], rgba, folder)
            team.pop("adj", None)                                # la luz es la de STUDIO, sin acercarla al fondo
    if under:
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
        base = os.path.join(folder, safe_name(" ".join(x for x in (label(s, it), it.get("sub") or "") if x)))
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
