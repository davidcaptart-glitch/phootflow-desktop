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
WIDE_FEET = 0.982                              # los pies, aquí (la pista de abajo se recorta)
WIDE_WORD_TOP = 0.195                          # arriba del cuerpo de las letras (la H), con o sin línea aparte
WIDE_CAP = (0.265, 0.325)                      # alto de la H: entre estos, según lo larga que sea la palabra
WIDE_WORD_W = 0.905                            # ancho de la palabra…
WIDE_WORD_W_ACCENT = 0.85                      # …algo menos si acaba en acento (no choca con la etiqueta)
WIDE_TRACK = 0.16                              # separación entre letras de más, como mucho (en em)
MIN_STRETCH = 0.6                              # con el alto fijado, la palabra se estrecha hasta aquí para caber
# vertical (historia, 4:5, cuadrado, A3): las medidas aprobadas por David en 1080 × 1920 px (D-425/D-426). En otra medida
# lo de arriba (escudo, etiqueta, palabra) escala con √(alto/1920) para que el equipo no quede pequeño.
TALL = {"crest": (55, 95, 245),                  # x, y, ancho del escudo
        "tag": (300, 40, 150),                   # ancho de la etiqueta, margen derecho, arriba
        "first": 415,                            # arriba de la palabra (el cuerpo de las letras), siempre
        "team_w": 988, "team_h": (1050, 945),    # el equipo casi de lado a lado; alto máximo sin / con línea aparte
        "feet": ((860, 205), (720, 270), (0, 410)),   # (si el equipo pasa de este alto, los pies a esto del borde)
        "word_w": 1005, "cap": (500, 430),       # ancho de la palabra; alto máximo de la H sin / con línea aparte
        "over": 0.5,                             # sin línea aparte, el equipo tapa la mitad de la palabra
        "line_h": 112, "gap": 34,                # hueco de la línea aparte; entre dos filas de la palabra
        "stretch": (0.41, 0.92), "stretch_line": 0.44,   # anchura de letra, mínima y máxima
        "rule": (150, 6, 34),                    # rayas de la línea aparte: ancho, grueso, separación
        "accent_gap": 10,                        # un acento nunca toca el escudo
        "feet_top": 768}                         # un equipo bajo sube, pero los pies nunca más arriba (del borde):
#                                                  algo por debajo del horizonte, sobre la pista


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


def mist_color(c: str) -> str:
    """El color de la neblina: el del club, más oscuro (sobre el fondo suma luz sin quemar)."""
    c = c.lstrip("#")
    r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4))
    m = 0.46 * 255 / max(1, r, g, b)
    return "#%02X%02X%02X" % tuple(int(round(v * m)) for v in (r, g, b))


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
    if any((e.get("champ") or {}).get("role") == "rule" for e in els):   # la plantilla de siempre en vertical
        return _arrange_tall(d, els, rgba, folder)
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


def _gap_runs(word: dict, spacing: float) -> None:
    """Un hueco mayor tras una letra (`champ["gap"]` = {after: n.º de letra, em}), para que quepa algo entre dos
    letras (el entrenador). Sigue siendo texto: la letra n lleva su propia separación (`ls`) en un tramo."""
    gap = (word.get("champ") or {}).get("gap") or {}
    n, em = int(gap.get("after") or 0), float(gap.get("em") or 0)
    word.pop("runs", None)
    t = word.get("text", "")
    if n <= 0 or em <= 0:
        return
    idx = [i for i, c in enumerate(t) if c != "\n"]
    if n >= len(idx):
        return
    i = idx[n - 1]
    word["runs"] = [r for r in ({"t": t[:i]}, {"t": t[i], "ls": round(spacing + em * 20, 3)}, {"t": t[i + 1:]})
                    if r["t"]]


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
    # la palabra: el cuerpo de las letras (la altura de una H) siempre igual y a la misma altura, por debajo del
    # escudo y la etiqueta (un acento sobresale por arriba); en palabras cortas, más separación entre letras
    wch = word.setdefault("champ", {})
    word["line"] = float(wch.get("line0") or 0.9)               # interlineado y separación de partida: los del estilo
    spacing0 = float(wch.get("spacing0") or 0.0)
    word["spacing"] = spacing0
    stretch = float(wch.get("letter_w") or 1.0)                 # «anchura de letra» de la fila (o del estilo)
    if abs(stretch - 1.0) > 0.005:
        word["stretch"] = round(stretch * 100, 1)
    else:
        word.pop("stretch", None)
    probe = dict(word, text="H")
    fit_word(probe, W, H)                                      # solo para medir la H a ese tamaño
    px0, py0, px1, py1 = _glyphs(probe)
    cap_k = (py1 - py0) / probe["size"]                        # alto de la H por punto de letra
    fit_word(word, W * 10, H)
    gx0, gy0, gx1, gy1 = _glyphs(word)
    w_k = (gx1 - gx0) / word["size"]                            # ancho de la palabra por punto de letra
    lines = max(1, word["text"].count("\n") + 1)
    last = word["text"].strip()[-1:] if word["text"].strip() else ""
    bw = W * (WIDE_WORD_W_ACCENT if last in "ÍÉÀÓÚ" and not wch.get("cap") else WIDE_WORD_W)   # con el alto fijado,
    # el acento sobresale por encima y la palabra llena el ancho de siempre
    _gap_runs(word, spacing0)
    wch.pop("too_wide", None)
    if wch.get("cap"):                                          # alto de la H fijado (estilo o fila): el alto manda
        size = float(wch["cap"]) * H / cap_k
        if size * w_k > bw:                                     # no cabe: más estrecha, nunca más baja ni cortada
            st = max(MIN_STRETCH, stretch * bw / (size * w_k))
            word["stretch"] = round(st * 100, 1)
            fit_word(word, W * 10, H)
            gx0, gy0, gx1, gy1 = _glyphs(word)
            w_k = (gx1 - gx0) / word["size"]
            if size * w_k > bw * 1.01:
                wch["too_wide"] = True                          # se avisa; la palabra sale entera
    else:
        hb = min(max(bw / w_k * cap_k, H * WIDE_CAP[0]), H * WIDE_CAP[1]) / lines
        size = hb / cap_k
        if size * w_k > bw:                                     # muy larga: cabe a lo ancho (la H, algo más baja)
            size = bw / w_k
    word.update(size=round(size, 1), size_max=round(size, 1), w=max(bw * 1.3, size * w_k * 1.1), x=0.0, y=0.0)
    n = len(max(word["text"].split("\n"), key=len))
    if size * w_k < bw * 0.97 and n > 1:
        extra = (bw - size * w_k) / (n - 1) / size              # en em
        word["spacing"] = round(spacing0 + (extra if wch.get("cap") else min(extra, WIDE_TRACK)) * 20, 2)
    _gap_runs(word, word["spacing"])
    if wch.get("cap") and n > 1:                                # con el alto fijado, al ancho justo: se mide y corrige
        for _ in range(2):
            word["h"] = G.text_height(word)
            gx0, _gy0, gx1, _gy1 = _glyphs(word)
            err = (bw - (gx1 - gx0)) / (n - 1) / size
            if abs(err) * size * (n - 1) < bw * 0.003:
                break
            word["spacing"] = round(word["spacing"] + err * 20, 3)
            _gap_runs(word, word["spacing"])
    word["h"] = G.text_height(word)
    word["fit_h"] = word["h"] + 0.5
    probe.update(size=word["size"], size_max=word["size"], x=0.0, y=0.0, spacing=word["spacing"])
    probe["h"] = G.text_height(probe)
    cap_top = _glyphs(probe)[1]                                  # dónde empieza la H dentro de la caja
    gx0, gy0, gx1, gy1 = _glyphs(word)
    word["x"] = W / 2 - (gx0 + gx1) / 2
    word["y"] = H * WIDE_WORD_TOP - cap_top
    gx0, gy0, gx1, gy1 = _glyphs(word)
    gh = gy1 - gy0
    if isinstance(word.get("tfx"), dict) and word["tfx"].get("type") == "mist":   # neblina: σ 30 y 75 px a 2048
        word["tfx"]["blur"] = round(min(100.0, 2 * 30 * W / 2048 / (word["size"] * 0.003)), 1)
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
    # el equipo: lo más grande que quepa, centrado, con los pies en el suelo; nivelado si está algo torcido
    if rgba is not None:
        rgba = CH.trim(CH.level(rgba))
        feet = CH.feet_line(rgba[..., 3])
        rh, rw = rgba.shape[:2]
        scale = min(H * WIDE_TEAM_H / max(1.0, rh * feet), W * WIDE_TEAM_W / rw)
    else:
        top_y = floor_y - H * WIDE_TEAM_H
        team.update(x=W * (1 - WIDE_TEAM_W) / 2, w=W * WIDE_TEAM_W, y=top_y, h=floor_y - top_y)
        return []
    want_w, want_h = rw * scale, rh * scale
    tx = (W - want_w) / 2 + float((team.get("champ") or {}).get("dx") or 0.0) * W     # «desplazar el equipo»
    team.update(x=tx, w=want_w, y=floor_y - want_h * feet, h=want_h * feet)
    under = CH.place_team(d, team, rgba, folder)
    team.update(x=tx, w=want_w, h=want_h, y=floor_y - want_h * feet)
    return under


def plain(text: str) -> str:
    """Sin acentos (para medir el cuerpo de las letras: un acento sobresale por arriba)."""
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))


TALL_LONG = 9                                   # vertical: hasta estas letras, la palabra va en una fila


def word_rows(text: str, cut=None, has_sub: bool = False) -> list[str]:
    """La palabra en una o dos filas. `cut`: None = como venga mejor (larga, de más de `TALL_LONG` letras: por un
    espacio o un prefijo como PRE, nunca a mitad de palabra; con línea aparte, en una), 0 = en una, n = cortar tras
    la letra n (a mano)."""
    t = " ".join(text.upper().split())
    letters = [i for i, c in enumerate(t) if c != " "]
    if cut == 0 or not t:
        return [t]
    if isinstance(cut, int) and cut > 0:
        if cut >= len(letters):
            return [t]
        i = letters[cut - 1] + 1
        return [r for r in (t[:i].strip(), t[i:].strip()) if r]
    if has_sub or len(t.replace(" ", "")) <= TALL_LONG:
        return [t]
    if " " in t:
        a, b = t.split(" ", 1)
        return [a, b]
    if t.startswith("PRE") and len(t) > 8:
        return ["PRE", t[3:]]
    return [t]


def _ink(el: dict, text: str):
    """(ancho, alto, arriba, izquierda) del cuerpo de `text` con la letra de `el` (sin acentos ni varias líneas)."""
    import graphics_engine as G
    p = dict(el, text=plain(text), x=0.0, y=0.0, w=el["size"] * max(4, len(text)) * 2)
    p.pop("runs", None)
    p.pop("fit_h", None)
    p["h"] = G.text_height(p)
    x0, y0, x1, y1 = _glyphs(p)
    return x1 - x0, y1 - y0, y0, x0


def _fit_cap(el: dict, text: str, cap: float, width: float, lo: float, hi: float) -> float:
    """Letra y anchura para que el cuerpo de `text` mida `cap` de alto y llene `width` (anchura entre `lo` y `hi`;
    si ni con la mínima cabe, la H baja). Devuelve el alto conseguido."""
    el["size"] = el["size_max"] = 100.0
    el["stretch"] = 75.0
    for _ in range(4):
        w, h, _t, _l = _ink(el, text)
        kc = cap / max(1.0, h)
        st = el["stretch"] * width / max(1.0, w) / kc
        if st < lo * 100:
            kc *= st / (lo * 100)
            st = lo * 100
        el["size"] = el["size_max"] = round(el["size"] * kc, 2)
        el["stretch"] = round(min(st, hi * 100), 1)
    return _ink(el, text)[1]


def _arrange_tall(d: dict, els: list, rgba=None, folder: str | None = None) -> list:
    """Vertical con el estilo del apaisado: escudo arriba a la izquierda, la temporada a la derecha y la palabra justo
    debajo (siempre a la misma altura); el equipo casi de lado a lado con los pies en el suelo (los equipos bajos,
    más arriba) y su sombra más fuerte cuanto más grande. Sin línea aparte la palabra va detrás del equipo, que tapa
    la mitad; con ella, la línea va justo debajo de la palabra con sus rayas y el equipo es algo más pequeño. Una
    palabra larga, en dos filas solo por un corte natural (o donde se diga, `champ["cut"]`). `d["series_safe"]` =
    zona segura (fracción de arriba y de abajo que no se usa)."""
    import graphics_engine as G
    W, H = d["w"], d["h"]
    u = W / 1080.0
    f = min(1.0, (H / u / 1920.0) ** 0.5)
    v = u * f                                         # unidad de lo de arriba
    by = {(e.get("champ") or {}).get("role"): e for e in els}
    rules = [e for e in els if (e.get("champ") or {}).get("role") == "rule"]
    crest, word, sub, team = by.get("crest"), by["word"], by.get("sub"), by["team"]
    tag, year, shade = by.get("tag"), by.get("year"), by.get("shade")
    safe = d.get("series_safe") or {}
    top_k = max(0.0, float(safe.get("top") or 0) * H - TALL["crest"][1] * v)    # todo lo de arriba, más abajo
    bottom_lim = H * (1 - float(safe.get("bottom") or 0))
    # escudo, su oscurecido y la etiqueta
    cx, cy, cw = TALL["crest"]
    crest_box = (cx * u, cy * v + top_k, cw * v, cw * v)
    if crest is not None:
        ratio = (crest["h"] / crest["w"]) if crest.get("w") else 1.0
        crest.update(x=crest_box[0], y=crest_box[1], w=cw * v, h=cw * v * ratio)
        crest_box = (crest["x"], crest["y"], crest["w"], crest["h"])
    if shade is not None:
        shade["path"] = CH.shade_png(int(W), int(H), (0, 0, crest_box[0] + crest_box[2] * 1.35,
                                                       crest_box[1] + crest_box[3] * 1.3))
        shade.update(x=0, y=0, w=W, h=H)
    if tag is not None:
        tw, mr, ty = TALL["tag"]
        th = tw * v * 0.45
        tag.update(x=W - mr * u - tw * v, y=ty * v + top_k, w=tw * v, h=th, radius=th * 0.08)
        if year is not None:
            year.update(x=tag["x"], y=tag["y"], w=tag["w"], h=th, size=round(th * 0.62, 1),
                        size_max=round(th * 0.62, 1), fit_h=th + 0.5)   # cabe en su etiqueta: si es más larga, baja
            G.fit_text(year)
    first = TALL["first"] * v + top_k
    has_sub = bool(sub is not None and sub.get("text", "").strip())
    # el equipo
    tw_max = TALL["team_w"] * u
    wch0 = word.get("champ") or {}
    two = len(word_rows(" ".join(word.get("text", "").split()), wch0.get("cut"), has_sub)) > 1
    th_max = TALL["team_h"][1 if (has_sub or two) else 0] * v
    feet_rule = TALL["feet"]
    dx = float((team.get("champ") or {}).get("dx") or 0.0) * W
    if rgba is not None:
        rgba = CH.trim(CH.level(rgba))
        feet = CH.feet_line(rgba[..., 3])
        rh, rw = rgba.shape[:2]
    else:
        feet, rh, rw = 1.0, 0.55, 1.0
    want_w = tw_max
    want_h = want_w * rh / rw
    if want_h > th_max:
        want_h = th_max
        want_w = want_h * rw / rh
    # sitio para la palabra antes que para el equipo: sin línea aparte, la mitad de la H que se ve; con ella, la H y
    # la línea (en historia sale justo lo aprobado; en 4:5, cuadrado o A3 el equipo es algo más pequeño)
    story_room = 1920 - TALL["feet"][0][1] - TALL["first"]          # 1300: de la palabra a los pies, en historia
    share = (story_room - TALL["team_h"][1 if (has_sub or two) else 0]) / story_room   # lo que deja el equipo
    #                                                                  aprobado (dos filas: lo mismo que con línea)
    hv = H / u / 1920.0 * u                             # los pies, a su distancia del borde según el alto

    def tier_of(h):
        return min(H - next(m for lim, m in feet_rule if h > lim * v) * hv, bottom_lim)
    for _ in range(3):                                  # el suelo depende del alto del equipo (los bajos, arriba)
        room_feet = (tier_of(want_h) - first) * (1 - share)
        if want_h * feet <= room_feet or room_feet <= 0:
            break
        k = room_feet / (want_h * feet)
        want_w, want_h = want_w * k, want_h * k
    tx = (W - want_w) / 2 + dx
    tier_floor = tier_of(want_h)
    team_top = tier_floor - want_h * feet               # lo más abajo que puede ir: la palabra se mide con esto
    # la palabra
    wch = word.setdefault("champ", {})
    text = " ".join(word.get("text", "").split())
    rows = word_rows(text, wch.get("cut"), has_sub)
    word.pop("runs", None)
    word.update(align="center", spacing=float(wch.get("spacing0") or 0.0), x=0.0, y=0.0, w=W * 3,
                line=float(wch.get("line0") or 0.9))
    lo, hi = (TALL["stretch_line"] if has_sub else TALL["stretch"][0]), TALL["stretch"][1]
    lw = float(wch.get("letter_w") or 1.0)
    width = TALL["word_w"] * u
    ov = TALL["over"]
    lh = TALL["line_h"] * v
    fixed = float(wch["cap"]) * H if wch.get("cap") else None
    wch.pop("too_wide", None)
    if len(rows) == 1:
        if has_sub:
            cap = min(TALL["cap"][1] * v, team_top - first - lh)
        else:
            cap = min(TALL["cap"][0] * v, 2 * (team_top - first))
        cap = fixed or max(cap, 80 * v)                 # nunca negativa (medidas muy bajas)
        got = _fit_cap(word, rows[0], cap, width, lo, hi)
        if got < cap * 0.98:
            wch["too_wide"] = True
        if abs(lw - 1) > 0.005:
            word["stretch"] = round(max(lo * 100, min(hi * 100 * 1.5, word["stretch"] * lw)), 1)
        cap = got
        want_top = first + cap + lh if has_sub else first + (1 - ov) * cap   # donde el equipo deja la palabra
        word["text"] = rows[0]
        c1, c2 = cap, None
    else:
        room = team_top - first
        gap = TALL["gap"] * v
        c2 = fixed or min(TALL["cap"][1] * v, room * 0.62)
        got2 = _fit_cap(word, rows[1], c2, width, TALL["stretch"][0], hi)
        if got2 < c2 * 0.98:
            wch["too_wide"] = True
        c2 = got2
        size2 = word["size"]
        c1 = min(TALL["cap"][1] * v, room + ov * c2 - gap - c2)
        w1, h1, _t, _l = _ink(word, rows[0])
        k1 = min(c1 / max(1.0, h1), width / max(1.0, w1))
        c1 = h1 * k1
        word["text"] = rows[0] + "\n" + rows[1]
        word["runs"] = [{"t": rows[0] + "\n", "k": round(k1, 4)}, {"t": rows[1]}]
        want_top = first + c1 + gap + (1 - ov) * c2
        target = c1 + gap + c2                     # del cuerpo de la 1.ª fila al pie de la 2.ª
        pl = dict(word, text=plain(word["text"]),
                  runs=[{"t": plain(rows[0]) + "\n", "k": round(k1, 4)}, {"t": plain(rows[1])}])

        def total(line):
            pl["line"] = line
            pl["h"] = G.text_height(pl)
            return _glyphs(pl)[3] - _glyphs(pl)[1]
        a, b = 0.7, 1.1
        ta, tb = total(a), total(b)
        for _ in range(3):
            if abs(tb - ta) < 1e-6:
                break
            c = b + (target - tb) * (b - a) / (tb - ta)
            a, ta, b, tb = b, tb, c, total(c)
        word["line"] = round(b, 4)
        word["size"] = word["size_max"] = size2
    # la palabra empieza siempre arriba; el equipo, donde la tapa como toca, sin pasar de su altura de pies (los
    # bajos suben, D-426) ni despegarse del suelo (`feet_top`)
    top = first
    feet_h = want_h * feet
    floor_y = max(H - TALL["feet_top"] * hv, min(want_top + feet_h, tier_floor))
    team_top = floor_y - feet_h
    # en su sitio: el cuerpo de la primera fila en `top`, centrado; un acento no toca el escudo
    word["h"] = G.text_height(word)
    probe = dict(word, text=plain(word["text"]))
    if word.get("runs"):
        probe["runs"] = [dict(r, t=plain(r["t"])) for r in word["runs"]]
    probe["h"] = G.text_height(probe)
    px0, py0, px1, py1 = _glyphs(probe)
    word["y"] = top - py0
    word["x"] = W / 2 - (px0 + px1) / 2
    probe.update(x=word["x"], y=word["y"])
    for e in (crest, tag):                           # un acento nunca toca el escudo ni la etiqueta
        if e is None:
            continue
        gx0, gy0, gx1, gy1 = _glyphs(word)
        if gx0 < e["x"] + e["w"] and e["x"] < gx1:
            clear = e["y"] + e["h"] + TALL["accent_gap"] * v
            if gy0 < clear:
                word["y"] += clear - gy0
                top += clear - gy0
    word["fit_h"] = word["h"] + 0.5
    if isinstance(word.get("tfx"), dict) and word["tfx"].get("type") == "mist":
        word["tfx"]["blur"] = round(min(100.0, 2 * 30 * W / 2048 / (word["size"] * 0.003)), 1)
    # la línea aparte, justo debajo de la palabra, con sus rayas
    if sub is not None:
        if has_sub:
            sub.update(x=0.0, w=W * 3, align="center")
            sub.pop("fit_h", None)
            stext = sub["text"].strip()
            sub["size"] = sub["size_max"] = 100.0
            _w, sh0, _t, _l = _ink(sub, stext)
            sub["size"] = sub["size_max"] = round(100.0 * lh * 0.42 / max(1.0, sh0), 2)
            sub["h"] = G.text_height(sub)
            sx0, sy0, sx1, sy1 = _glyphs(dict(sub, text=plain(stext)))
            y0 = top + c1 + (lh - (sy1 - sy0)) / 2
            sub["y"] += y0 - sy0
            sub["x"] += W / 2 - (sx0 + sx1) / 2
            sub["fit_h"] = sub["h"] + 0.5
            rw_, rh_, rg = TALL["rule"]
            half = (sx1 - sx0) / 2
            for q, r in zip((-1, 1), rules):
                r.update(hidden=False, w=rw_ * u, h=max(2.0, rh_ * u), y=y0 + (sy1 - sy0) / 2 - rh_ * u / 2,
                         x=W / 2 + q * (half + rg * u) - (rw_ * u if q < 0 else 0))
        else:
            # vacía no se pinta, pero si se escribe en ella en GRAPHICS cabe una línea legible encima de la
            # palabra (como en el cuadrado), en vez de un hueco de 1 px donde la letra se haría diminuta
            sub["h"] = G.text_height(sub)
            sub.update(x=W * 0.4, w=W * 0.2, y=word["y"] - sub["h"] - 1, fit_h=sub["h"] + 0.5)
            for r in rules:
                r["hidden"] = True
    # el equipo en su sitio, con la sombra del apaisado más fuerte cuanto más grande
    if rgba is None:
        team.update(x=tx, w=want_w, y=team_top, h=want_h * feet)
        return []
    team.update(x=tx, w=want_w, y=team_top, h=want_h * feet)
    boost = 0.6 * max(0.4, min(1.0, want_h / (TALL["team_h"][0] * v)))
    under = CH.place_team(d, team, rgba, folder, landscape=True, shadow_boost=boost)
    team.update(x=tx, w=want_w, h=want_h, y=team_top)
    return under


def mirror_from_design(it: dict, d: dict | None) -> bool:
    """La fila sigue al recorte vigente de su cartel: si en el cartel se repasó (o se deshizo un repaso), su máscara
    y su recorte pasan a la fila. Una sola fuente: lo que diga el cartel guardado. Devuelve si cambió algo."""
    if not d:
        return False
    els = d.get("elements") or [e for pg in d.get("pages", []) for e in pg.get("elements", [])]
    cur = next((e for e in els if (e.get("champ") or {}).get("role") == "team"), None)
    ch = (cur or {}).get("champ") or {}
    if not ch.get("cutout") or not os.path.exists(ch["cutout"]) or not ch.get("mask") or not os.path.exists(ch["mask"]):
        return False
    new = {"cutout": ch["cutout"], "mask": ch["mask"], "trim": ch.get("trim"), "light": ch.get("light")}
    if ch.get("src"):
        new["src"] = ch["src"]
    if all(it.get(k) == v for k, v in new.items()):
        return False
    it.update(new)
    return True


def set_row_cutout(it: dict, rgba: np.ndarray, folder: str) -> None:
    """Un repaso hecho en la ventana de la serie: recorte y máscara en archivos NUEVOS (el cartel puede deshacer a
    los de antes) y el cartel guardado apuntando a ellos, para que siga habiendo una sola fuente."""
    import hashlib
    import team_light as TL
    import graphics_engine as G
    key = hashlib.sha1(rgba[::5, ::5].tobytes()).hexdigest()[:12]
    cp = os.path.join(folder, f"recorte_{key}.png")
    mp = os.path.join(folder, f"mascara_{key}.png")
    TL._save(cp, np.ascontiguousarray(rgba), "RGBA")
    TL._save(mp, np.ascontiguousarray(rgba[..., 3]), "L")
    ys, xs = np.nonzero(rgba[..., 3] > 8)
    trim = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1] if len(ys) else None
    it.update(cutout=cp, mask=mp, trim=trim, light=TL.signature(it["src"]) if it.get("src") else None, review=False)
    if it.get("design") and os.path.exists(it["design"]):
        d = G.load(it["design"])
        for e in d.get("elements") or [e for pg in d.get("pages", []) for e in pg.get("elements", [])]:
            if (e.get("champ") or {}).get("role") == "team":
                e["champ"].update(cutout=cp, mask=mp, trim=trim, light=it["light"])
        G.save(d, os.path.dirname(it["design"]))


def _colors(s, it):
    return list(it.get("colors") or s.get("colors") or CH.DEFAULT_COLORS)


ROLES = ("bg", "shade", "word", "sub", "rule", "crest", "tag", "year", "team", "shadow", "reflection")
# lo que se toca a mano en GRAPHICS y la serie no vuelve a pisar
MANUAL = ("x", "y", "w", "h", "rot", "text", "runs", "size", "size_max", "fit_h", "color", "grad", "font", "bold",
          "italic", "upper", "align", "line", "list", "stretch", "spacing", "tfx", "outline", "outline_w", "shadow",
          "curve", "stroke", "stroke_w", "fill", "radius", "opacity", "blend", "hidden", "locked", "flip_x", "flip_y",
          "adj", "path", "zoom", "fx", "fy")


def manual(e: dict) -> dict:
    """Lo cambiado a mano en una capa de la plantilla: lo que ya no es como la dejó la serie."""
    made = (e.get("champ") or {}).get("made")
    if not isinstance(made, dict):
        return {}
    return {k: copy.deepcopy(e.get(k)) for k in MANUAL if k in made and e.get(k) != made[k]}


# ---------------------------------------------------------------------------------------------------------- estilo
# `s["style"]` = {papel: {clave: valor}}: lo que vale para todos los carteles de la serie. Orden de mando: plantilla →
# estilo → excepción de la fila (`letter_w`, `team_dx`…) → lo hecho a mano en ese cartel. Medidas relativas al
# cartel (fracción del ancho o del alto), para que valga en otra medida. Nunca el texto de cada equipo ni lo de su
# foto. Sin `style`, todo como siempre.
STYLE_TEXT = ("font", "bold", "italic", "upper", "color", "grad", "outline", "outline_w", "shadow", "tfx", "curve",
              "align", "line", "spacing", "stretch", "size", "wave")
STYLE_SHAPE = ("fill", "stroke", "stroke_w", "radius")
STYLE_COMMON = ("opacity", "blend", "hidden", "rot", "x", "y", "w", "h")
REL_W = ("x", "w")                            # se guardan como fracción del ancho…
REL_H = ("y", "h", "size", "outline_w", "stroke_w", "radius")   # …o del alto
STYLE_ROLES = {
    # la palabra: alto de la H (`cap`, fracción del alto), centro (`cx`) y arriba (`y`); el ancho se ajusta a cada una
    "word": tuple(k for k in STYLE_TEXT if k not in ("size", "line", "spacing", "stretch"))
    + ("cap", "line", "spacing", "letter_w", "cx", "y", "opacity", "blend", "hidden", "rot"),
    "sub": STYLE_TEXT + STYLE_COMMON, "year": STYLE_TEXT + STYLE_COMMON,
    "tag": STYLE_SHAPE + STYLE_COMMON, "rule": STYLE_SHAPE + ("opacity", "blend", "hidden", "h"),
    "crest": STYLE_COMMON, "shade": ("opacity", "blend", "hidden"), "bg": ("opacity", "blend"),
    "team": ("opacity", "blend", "hidden"), "shadow": ("opacity", "hidden"), "reflection": ("opacity", "hidden"),
}
STYLE_NAMES = {"word": "la palabra", "sub": "la línea aparte", "rule": "las rayas", "tag": "la etiqueta",
               "year": "el año", "crest": "el escudo", "team": "el equipo", "shade": "el degradado",
               "bg": "el fondo", "shadow": "la sombra", "reflection": "el reflejo"}
PRE_WORD = ("font", "bold", "italic", "upper", "color", "grad", "outline", "outline_w", "shadow", "tfx", "curve",
            "align", "opacity", "blend", "hidden", "rot", "wave")


def _rel(k: str, v, W: float, H: float, to_rel: bool):
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return v
    f = W if k in REL_W else H if k in REL_H else None
    if f is None:
        return v
    return round(v / f, 6) if to_rel else v * f


def _style_pre(by: dict, st: dict, W: float, H: float) -> None:
    """Lo del estilo que cambia cómo se mide la palabra va antes de colocarla."""
    w = by.get("word")
    ws = st.get("word") or {}
    if w is None or not ws:
        return
    for k in PRE_WORD:
        if k in ws:
            w[k] = copy.deepcopy(ws[k])
    ch = w.setdefault("champ", {})
    for k, ck in (("cap", "cap"), ("line", "line0"), ("spacing", "spacing0")):
        if k in ws:
            ch[ck] = ws[k]
    if "letter_w" in ws and abs(float(ch.get("letter_w") or 1.0) - 1.0) < 0.005:   # la fila manda
        ch["letter_w"] = float(ws["letter_w"])


def _style_post(els: list, st: dict, W: float, H: float) -> None:
    """Lo demás del estilo, después de colocar: sitio, tamaño, color… de cada capa de la plantilla."""
    import graphics_engine as G
    for e in els:
        r = (e.get("champ") or {}).get("role")
        es = st.get(r) or {}
        if not es:
            continue
        if r == "word":
            if "cx" in es or "y" in es:
                gx0, gy0, gx1, gy1 = _glyphs(e)
                if "cx" in es:
                    e["x"] += es["cx"] * W - (gx0 + gx1) / 2
                if "y" in es:
                    e["y"] = es["y"] * H
            continue
        for k in STYLE_ROLES.get(r, ()):
            if k in es:
                e[k] = copy.deepcopy(_rel(k, es[k], W, H, False))
        if e.get("type") == "text" and any(k in es for k in ("size", "font", "bold", "italic", "line", "spacing")):
            if "size" in es:
                e["size_max"] = e["size"]
            e["h"] = G.text_height(e)
            e["fit_h"] = e["h"] + 0.5


def _cap_of(e: dict, W: float, H: float) -> float:
    """Alto de la H de esta palabra, en fracción del alto del cartel."""
    probe = dict(e, text="H", x=0.0, y=0.0, w=W * 3)
    import graphics_engine as G
    probe["h"] = G.text_height(probe)
    _x0, y0, _x1, y1 = _glyphs(probe)
    return round((y1 - y0) / H, 6)


def style_from(d: dict, role: str) -> dict:
    """Del cartel retocado `d`, lo que cambió a mano en la capa `role` respecto a como la dejó la serie, como estilo
    (relativo al cartel). Nunca el texto ni lo propio de la foto. {} si no cambió nada que valga para todos."""
    W, H = d["w"], d["h"]
    els = [e for e in d["elements"] if (e.get("champ") or {}).get("role") == role]
    if not els:
        return {}
    e = els[0]
    hand = manual(e)
    allowed = STYLE_ROLES.get(role, ())
    out = {}
    if role == "word":
        made = e["champ"]["made"]
        for k in PRE_WORD:
            if k in hand and k in allowed:
                out[k] = copy.deepcopy(hand[k])
        if "size" in hand:
            out["cap"] = _cap_of(e, W, H)
        if "stretch" in hand:
            out["letter_w"] = round(float(hand["stretch"] or 100) / 100, 3)
        if "line" in hand:
            out["line"] = hand["line"]
        if "spacing" in hand:
            out["spacing"] = hand["spacing"]
        if "x" in hand or "w" in hand or "size" in hand or "spacing" in hand or "stretch" in hand:
            gx0, _gy0, gx1, _gy1 = _glyphs(e)
            m = dict(e, **{k: made[k] for k in ("x", "w", "size", "spacing", "stretch") if k in made})
            mx0, _my0, mx1, _my1 = _glyphs(m)
            if abs((gx0 + gx1) / 2 - (mx0 + mx1) / 2) > W * 0.002:
                out["cx"] = round((gx0 + gx1) / 2 / W, 6)
        if "y" in hand:
            out["y"] = round(e["y"] / H, 6)
        return out
    for k, v in hand.items():
        if k in allowed:
            out[k] = copy.deepcopy(_rel(k, v, W, H, True))
    return out


def merge_style(base: dict | None, part: dict) -> dict:
    """`part` = {papel: {clave: valor}} sobre el estilo `base` (sin tocarlo). None en un valor = quitarlo del estilo."""
    st = copy.deepcopy(base or {})
    for r, kv in (part or {}).items():
        cur = st.setdefault(r, {})
        for k, v in kv.items():
            if v is None:
                cur.pop(k, None)
            elif k in STYLE_ROLES.get(r, ()):
                cur[k] = copy.deepcopy(v)
        if not cur:
            st.pop(r)
    return st


def _role_els(d: dict) -> dict:
    out: dict = {}
    for e in d.get("elements") or []:
        r = (e.get("champ") or {}).get("role")
        if r in ROLES:
            out.setdefault(r, []).append(e)
    return out


def _design_of(it: dict):
    import graphics_engine as G
    if it.get("design") and os.path.exists(it["design"]):
        try:
            return G.load(it["design"])
        except (OSError, ValueError):
            return None
    return None


def _hand_keys(e: dict, role: str, part_keys) -> list[str]:
    """De las claves del estilo que cambian, cuáles tiene este cartel cambiadas a mano."""
    hand = manual(e)
    m = set()
    for k in part_keys:
        src = {"cap": ("size",), "cx": ("x", "w"), "letter_w": ("stretch",)}.get(k, (k,)) if role == "word" else (k,)
        if any(x in hand for x in src):
            m.add(k)
    return sorted(m)


class Cancelled(Exception):
    """Se canceló a mitad: no ha cambiado nada."""


def _tick(progress, cancel, i: int, n: int, text: str) -> None:
    if cancel is not None and cancel():
        raise Cancelled()
    if progress is not None:
        progress(i, n, text)


def _drops(it: dict, keep_hand, equalize, source) -> bool:
    """¿Se iguala lo hecho a mano en este cartel? (`source` siempre: lo suyo ya es el estilo)."""
    return it["id"] == source or not keep_hand or it["id"] in (equalize or ())


def poster_issues(d: dict) -> list[dict]:
    """Lo que no queda bien en un cartel montado, para la pantalla: [{kind narrow|crest, title, text, old}]
    (`old` = la frase de `poster_warnings`)."""
    out = []
    by = _role_els(d)
    w = (by.get("word") or [None])[0]
    if w is None:
        return out
    name = w.get("text", "").replace("\n", " ")
    letters = sum(1 for ch in name if ch.isalnum())
    if (w.get("champ") or {}).get("too_wide"):
        out.append({"kind": "narrow", "title": "La letra queda muy estrecha",
                    "text": f"Son {letters} letras y no caben a su ancho normal.",
                    "old": f"«{name}» no cabe a ese alto: sale entera, más estrecha de lo pedido"})
    c = (by.get("crest") or [None])[0]
    if c is not None and not c.get("hidden") and c.get("path") and not w.get("hidden"):
        gx0, gy0, gx1, gy1 = _glyphs(w)
        if gx0 < c["x"] + c["w"] and c["x"] < gx1 and gy0 < c["y"] + c["h"] and c["y"] < gy1:
            chars = [ch for ch in name if ch.isalnum()] or ["?"]
            ch = chars[0] if c["x"] + c["w"] / 2 < (gx0 + gx1) / 2 else chars[-1]
            how = "Con ese alto y esa curva" if abs(float(w.get("curve") or 0)) >= 1 else "Con ese alto"
            out.append({"kind": "crest", "title": "Pisa el escudo", "text": f"{how}, la {ch} tapa el escudo.",
                        "old": f"«{name}» pisa el escudo"})
    return out


def poster_warnings(d: dict) -> list[str]:
    """Lo que no queda bien en un cartel montado: la palabra no cabe a su alto, o pisa el escudo."""
    return [x["old"] for x in poster_issues(d)]


def style_preview(s: dict, part: dict, cfg_dir: str, keep_hand: bool = True, source: str | None = None,
                  equalize=None, progress=None, cancel=None, items=None) -> list[dict]:
    """Qué cambiaría en cada cartel al llevar `part` al estilo de la serie, sin tocar nada: por cartel
    {item, label, changes: [{role, key, before, after}], hand: [{role, keys}], warn: [...]}. `hand` = lo que ese
    cartel tiene cambiado a mano en esas claves (con `keep_hand` se queda como está, salvo las filas de `equalize`).
    `source` = la fila del cartel del que sale el estilo: lo suyo pasa a ser el estilo y no cuenta como hecho a mano.
    Cada fila trae también `before` y `after` (los diseños, para verlos) y `progress(i, n, texto)`/`cancel()`.
    `items` = solo esas filas (por id)."""
    import graphics_engine as G
    s2 = dict(s, style=merge_style(s.get("style"), part))
    rec = os.path.join(G.designs_dir(cfg_dir), "recortes")
    out = []
    rows = [it for it in s["items"] if items is None or it["id"] in items]
    n = len(rows)
    for i, it in enumerate(rows):
        _tick(progress, cancel, i, n, label(s, it))
        d = _design_of(it)
        it2 = copy.deepcopy(it)
        old = copy.deepcopy(d) if d else None
        cur = copy.deepcopy(d) if d else None
        hand = []
        if cur is not None:
            for r, kv in part.items():
                for e in _role_els(cur).get(r, [])[:1]:
                    ks = _hand_keys(e, r, kv.keys())
                    if ks and it["id"] == source:
                        _drop_hand(cur, r, ks)
                    elif ks:
                        hand.append({"role": r, "keys": ks})
                        if _drops(it, keep_hand, equalize, source):
                            _drop_hand(cur, r, ks)
        new = build(s2, it2, cur, rec)
        changes = []
        before = _role_els(old) if old else {}
        for r, els in _role_els(new).items():
            for i, e in enumerate(els):
                o = (before.get(r) or [None] * (i + 1))[i] if len(before.get(r) or []) > i else None
                for k in MANUAL:
                    if k in ("path", "fit_h", "size_max", "h") or o is None:
                        continue
                    if o.get(k) != e.get(k):
                        changes.append({"role": r, "key": k, "before": o.get(k), "after": e.get(k)})
        out.append({"item": it["id"], "label": label(s, it), "changes": changes, "hand": hand,
                    "warn": poster_warnings(new), "before": old, "after": new})
    if progress is not None:
        progress(n, n, "")
    return out


def preview_text(rows: list[dict]) -> str:
    """La lista de `style_preview` en palabras."""
    lines = []
    n_hand: dict = {}
    for row in rows:
        roles = sorted({STYLE_NAMES.get(c["role"], c["role"]) for c in row["changes"]})
        lines.append(f"{row['label']}: " + (", ".join(roles) if roles else "nada cambia"))
        for h in row["hand"]:
            n_hand[h["role"]] = n_hand.get(h["role"], 0) + 1
        lines += ["  " + w for w in row["warn"]]
    for r, n in n_hand.items():
        lines.append(f"{n} cartel{'es tienen' if n > 1 else ' tiene'} cambiado a mano {STYLE_NAMES.get(r, r)}")
    return "\n".join(lines)


def _drop_hand(d: dict, role: str, keys) -> None:
    """Iguala: las claves `keys` de esa capa vuelven a lo que dejó la serie (lo hecho a mano en ellas se olvida)."""
    src = {"cap": ("size", "size_max", "h", "fit_h"), "cx": ("x", "w"), "letter_w": ("stretch",)}
    for e in _role_els(d).get(role, []):
        made = (e.get("champ") or {}).get("made") or {}
        for k in keys:
            for x in (src.get(k, (k,)) if role == "word" else (k,)):
                if x in made:
                    e[x] = copy.deepcopy(made[x])


# ------------------------------------------------------------------ excepciones, un cartel, estilos guardados
def set_own(it: dict, role: str, key: str, value) -> None:
    """«Propio»: este equipo tiene su valor para esa clave, sobre el estilo de todos (`it["style"]`)."""
    if key not in STYLE_ROLES.get(role, ()):
        raise ValueError(f"«{key}» no es del estilo de {STYLE_NAMES.get(role, role)}")
    it.setdefault("style", {}).setdefault(role, {})[key] = copy.deepcopy(value)


def back_to_all(it: dict, role: str | None = None, key: str | None = None) -> None:
    """«Volver al de todos»: quita lo propio de este equipo (una clave, una capa o todo)."""
    st = it.get("style") or {}
    if role is None:
        it.pop("style", None)
        return
    if key is None:
        st.pop(role, None)
    else:
        (st.get(role) or {}).pop(key, None)
        if not st.get(role):
            st.pop(role, None)
    if not st:
        it.pop("style", None)


def own_keys(it: dict) -> dict:
    """Lo propio de este equipo: {papel: [claves]}."""
    return {r: sorted(kv) for r, kv in (it.get("style") or {}).items() if kv}


ROW_OWN = (("team_dx", "mover"), ("letter_w", "letra"), ("cap", "alto"), ("gap", "hueco"), ("cut", "filas"),
           ("colors", "colores"))


def row_own(it: dict) -> list[str]:
    """Lo propio de una fila, en palabras («mover», «letra», «alto», «hueco», «colores» y lo de su estilo)."""
    neutral = {"letter_w": 1.0, "team_dx": 0.0, "cap": 0.0}
    out = []
    for k, w in ROW_OWN:
        v = it.get(k)
        if v in (None, "", [], {}) or (k in neutral and float(v or 0) == neutral[k]):
            continue
        out.append(w)
    for r, ks in own_keys(it).items():
        for k in ks:
            out.append(f"{k} de {STYLE_NAMES.get(r, r)}")
    return out


def clear_own(it: dict) -> None:
    """«Volver al de todos»: la fila deja lo propio (mover, letra, alto, hueco, colores y su estilo)."""
    for k, _w in ROW_OWN:
        it.pop(k, None)
    it.pop("style", None)


def series_of(d: dict, cfg_dir: str):
    """(serie, fila) del cartel `d`, o None si no es de una serie (o ya no está en ella)."""
    ref = d.get("series") if isinstance(d, dict) else None
    if not isinstance(ref, dict) or not ref.get("id"):
        return None
    p = os.path.join(folder_of(cfg_dir), f"{ref['id']}.json")
    if not os.path.exists(p):
        return None
    try:
        s = load(p)
    except (OSError, ValueError):
        return None
    it = next((x for x in s["items"] if x.get("id") == ref.get("item")), None)
    return (s, it) if it is not None else None


def hand_roles(d: dict) -> dict:
    """Lo cambiado a mano en cada capa de la plantilla de este cartel: {papel: [claves]}."""
    out = {}
    for r, els in _role_els(d).items():
        ks = sorted({k for e in els for k in manual(e) if not (r == "team" and k == "path")})
        if ks:
            out[r] = ks
    return out


def reset_poster(s: dict, it: dict, cfg_dir: str, roles=None) -> str | None:
    """«Volver a la serie»: este cartel olvida lo hecho a mano en las capas de la plantilla (`roles`, o todas) y
    queda como el estilo de todos. Lo añadido a mano (capas nuevas) se queda. Si está abierto en GRAPHICS, le llega
    como un paso de su Ctrl+Z."""
    import graphics_engine as G
    d = _design_of(it)
    if d is None:
        return None
    with _OpenPosters({"items": [it]}, "Vuelto a la serie"):
        for r, ks in hand_roles(d).items():
            if roles is None or r in roles:
                for e in _role_els(d).get(r, []):
                    made = (e.get("champ") or {}).get("made") or {}
                    for k in ks:
                        if k in made:
                            e[k] = copy.deepcopy(made[k])
        d = build(s, it, d, os.path.join(G.designs_dir(cfg_dir), "recortes"))
        it["design"] = G.save(d, G.designs_dir(cfg_dir))
        save(s, cfg_dir)
    return it["design"]


COLOR_KEYS = ("color", "fill", "stroke", "outline", "c1", "c2")


def _tokens(v, cols: list, to_token: bool):
    """Los colores del club en un estilo, como «@club0»… (para guardarlo) o al revés (para usarlo en otro club)."""
    if isinstance(v, dict):
        return {k: (_one(x, cols, to_token) if k in COLOR_KEYS else _tokens(x, cols, to_token)) for k, x in v.items()}
    if isinstance(v, list):
        return [_tokens(x, cols, to_token) for x in v]
    return v


def _one(c, cols: list, to_token: bool):
    if not isinstance(c, str):
        return _tokens(c, cols, to_token)
    if to_token:
        for i, x in enumerate(cols):
            if isinstance(x, str) and x.lower() == c.lower():
                return f"@club{i}"
        return c
    if c.startswith("@club"):
        try:
            return cols[int(c[5:])]
        except (ValueError, IndexError):
            return cols[0] if cols else "#FFFFFF"
    return c


def _styles_dir(cfg_dir: str) -> str:
    p = os.path.join(folder_of(cfg_dir), "estilos")
    os.makedirs(p, exist_ok=True)
    return p


# estilos «de fábrica»: la plantilla tal cual (neblina) y uno clásico, en blanco y con serifa
BUILTIN = {"Neblina": {},
           "Clásico": {"word": {"font": "Georgia", "bold": True, "color": "#FFFFFF", "grad": False,
                                "tfx": {"type": "none"}, "curve": 0.0}}}


def save_named(cfg_dir: str, name: str, s: dict, club_colors: bool = True) -> str:
    """Guarda el estilo de la serie con nombre, para otra temporada u otro club. Con `club_colors` los colores que son
    los del club se guardan como «el color n.º i del club» y en otra serie toman los suyos; sin él, siempre estos."""
    name = safe_name(name)
    st = s.get("style") or {}
    rec = {"name": name, "style": _tokens(st, _colors(s, {}), True) if club_colors else copy.deepcopy(st),
           "club_colors": club_colors, "saved": time.time()}
    p = os.path.join(_styles_dir(cfg_dir), f"{name}.json")
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False, indent=1)
    os.replace(p + ".tmp", p)
    return p


def named_styles(cfg_dir: str) -> list[str]:
    """Los estilos guardados por ti (sin los de fábrica)."""
    return sorted(os.path.splitext(n)[0] for n in os.listdir(_styles_dir(cfg_dir)) if n.endswith(".json"))


def style_list(cfg_dir: str) -> list[tuple[str, str]]:
    """Los de fábrica y los tuyos: [(nombre, "factory" | "mine")]; uno tuyo con el nombre de uno de fábrica manda."""
    mine = named_styles(cfg_dir)
    return [(n, "factory") for n in BUILTIN if safe_name(n) not in mine] + [(n, "mine") for n in mine]


def delete_named(cfg_dir: str, name: str) -> None:
    p = os.path.join(_styles_dir(cfg_dir), f"{safe_name(name)}.json")
    if os.path.exists(p):
        os.remove(p)


def named_part(cfg_dir: str, name: str, s: dict) -> dict:
    """El estilo guardado `name` como `part` para `apply_style` sobre la serie `s`: sustituye al que tenga (lo que no
    trae se quita) y con los colores de su club."""
    p = os.path.join(_styles_dir(cfg_dir), f"{safe_name(name)}.json")
    if not os.path.exists(p) and name in BUILTIN:
        st = copy.deepcopy(BUILTIN[name])
    else:
        with open(p, encoding="utf-8") as f:
            st = _tokens(json.load(f).get("style") or {}, _colors(s, {}), False)
    part = {r: {k: None for k in kv} for r, kv in (s.get("style") or {}).items()}
    for r, kv in st.items():
        part.setdefault(r, {}).update(kv)
    return part


def _undo_dir(cfg_dir: str, sid: str) -> str:
    return os.path.join(folder_of(cfg_dir), ".deshacer", sid)


UNDO_KEEP = 10                                 # pasos de «aplicar a todos» que se pueden deshacer


def apply_style(s: dict, part: dict, cfg_dir: str, keep_hand: bool = True, source: str | None = None,
                equalize=None, progress=None, cancel=None, open_posters: bool = True, hold=None) -> str:
    """Lleva `part` al estilo de la serie y pone al día los carteles, en UN paso: antes guarda la serie y todos sus
    carteles tal cual, y `undo_style` los devuelve. Con `keep_hand` lo retocado a mano en un cartel se queda; sin él
    se iguala; `equalize` = las filas en que se iguala (las demás se quedan). En `source`, el cartel del que sale,
    siempre: lo suyo ya es el estilo. `hold` = filas que no cambian nada («Dejarlo como está»: guardan como propio lo
    que tienen; `open_posters=False` = las vistas abiertas las atiende quien llama). Cancelar a mitad (`cancel()`) lo
    deja todo como estaba y lanza `Cancelled`. Devuelve el paso."""
    if not open_posters:                                   # quien llama ya se ocupó de las vistas abiertas
        return _apply_style(s, part, cfg_dir, keep_hand, source, equalize, progress, cancel, hold)
    with _OpenPosters(s, "Estilo de la serie aplicado"):     # lo abierto en GRAPHICS, guardado antes de la copia
        return _apply_style(s, part, cfg_dir, keep_hand, source, equalize, progress, cancel, hold)


def _sha(path: str) -> str | None:
    """Huella del contenido de un diseño, sin la fecha de guardado: poner al día sin cambiar nada no cuenta como
    tocarlo."""
    import hashlib
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    if isinstance(d, dict):
        d.pop("modified", None)
    return hashlib.sha256(json.dumps(d, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _apply_style(s, part, cfg_dir, keep_hand, source, equalize=None, progress=None, cancel=None, hold=None) -> str:
    import shutil
    import uuid
    import graphics_engine as G
    step = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
    bdir = os.path.join(_undo_dir(cfg_dir, s["id"]), step)
    os.makedirs(bdir)
    files = {}
    for i, it in enumerate(s["items"]):
        if it.get("design") and os.path.exists(it["design"]):
            dst = os.path.join(bdir, f"{i}.json")
            shutil.copy2(it["design"], dst)
            files[it["design"]] = dst
    rec = {"series": copy.deepcopy(s), "files": files}
    try:
        _hold(s, part, hold)
        _apply_files(s, part, cfg_dir, keep_hand, source, equalize, progress, cancel, rec, bdir, files)
    except BaseException:
        for dst, src in files.items():                        # a mitad (cancelado o un error): todo como estaba
            shutil.copy2(src, dst)
        _restore_in_place(s, rec["series"])
        save(s, cfg_dir)
        shutil.rmtree(bdir, ignore_errors=True)
        raise
    steps = sorted(os.listdir(_undo_dir(cfg_dir, s["id"])))
    for old in steps[:-UNDO_KEEP]:
        shutil.rmtree(os.path.join(_undo_dir(cfg_dir, s["id"]), old), ignore_errors=True)
    return step


def _restore_in_place(s: dict, old: dict) -> None:
    """La serie como `old`, conservando los mismos diccionarios de cada fila (la ventana los tiene en la mano)."""
    rows = {it.get("id"): it for it in s.get("items", [])}
    items = []
    for o in old.get("items", []):
        it = rows.get(o.get("id"))
        if it is None:
            it = {}
        it.clear()
        it.update(copy.deepcopy(o))
        items.append(it)
    s.clear()
    s.update(copy.deepcopy({k: v for k, v in old.items() if k != "items"}))
    s["items"] = items


def style_now(d: dict, role: str) -> dict:
    """Todo lo que tiene ahora la capa `role` del cartel, como estilo (no solo lo cambiado a mano)."""
    W, H = d["w"], d["h"]
    els = [e for e in d["elements"] if (e.get("champ") or {}).get("role") == role]
    if not els:
        return {}
    e = els[0]
    allowed = STYLE_ROLES.get(role, ())
    if role != "word":
        return {k: copy.deepcopy(_rel(k, e[k], W, H, True)) for k in allowed if e.get(k) is not None}
    out = {k: copy.deepcopy(e[k]) for k in PRE_WORD if k in allowed and e.get(k) is not None}
    out["cap"] = _cap_of(e, W, H)
    out["letter_w"] = round(float(e.get("stretch") or 100) / 100, 3)
    for k in ("line", "spacing"):
        if e.get(k) is not None:
            out[k] = e[k]
    gx0, _gy0, gx1, _gy1 = _glyphs(e)
    out["cx"] = round((gx0 + gx1) / 2 / W, 6)
    out["y"] = round(e["y"] / H, 6)
    return {k: v for k, v in out.items() if k in allowed}


def _hold(s: dict, part: dict, hold) -> None:
    """«Dejarlo como está»: esas filas guardan como propio lo que tienen ahora en las claves que se llevan, así el
    cartel no cambia (y «Volver al de todos» lo iguala otro día)."""
    for it in s["items"]:
        if it["id"] not in (hold or ()):
            continue
        d = _design_of(it)
        if d is None:
            continue
        for r, kv in part.items():
            now = style_now(d, r)
            for k in kv:
                if now.get(k) is not None:
                    set_own(it, r, k, now[k])


def _apply_files(s, part, cfg_dir, keep_hand, source, equalize, progress, cancel, rec, bdir, files) -> None:
    import graphics_engine as G
    s["style"] = merge_style(s.get("style"), part)
    for it in s["items"]:
        if not _drops(it, keep_hand, equalize, source):
            continue
        d = _design_of(it)
        if d is None:
            continue
        for r, kv in part.items():
            for e in _role_els(d).get(r, [])[:1]:
                ks = _hand_keys(e, r, kv.keys())
                if ks:
                    _drop_hand(d, r, ks)
        G.save(d, os.path.dirname(it["design"]))
    _update_all(s, cfg_dir, progress, cancel)
    rec["after"] = {p: _sha(p) for p in files}              # cómo quedó cada cartel: deshacer sabe si se tocó luego
    with open(os.path.join(bdir, "paso.json"), "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False)


def undo_style(s: dict, cfg_dir: str, step: str) -> dict:
    """Deshace un «aplicar a todos», sin perder lo hecho después. Los carteles que nadie tocó desde entonces vuelven
    tal cual estaban (byte a byte); los que se tocaron luego (retoque, recorte repasado…) se rehacen con el estilo de
    antes y conservan lo posterior; un equipo añadido después se queda. Devuelve {series, restored, kept, text}:
    `kept` = las filas que no volvieron tal cual (para decirlo)."""
    import shutil
    bdir = os.path.join(_undo_dir(cfg_dir, s["id"]), step)
    with open(os.path.join(bdir, "paso.json"), encoding="utf-8") as f:
        rec = json.load(f)
    old = rec["series"]
    old_items = {it["id"]: it for it in old["items"]}
    out = copy.deepcopy(s)
    if old.get("style"):
        out["style"] = old["style"]
    else:
        out.pop("style", None)
    restored, kept = [], []
    by_design = {it.get("design"): it for it in out["items"]}
    with _OpenPosters(out, "Estilo de la serie deshecho"):
        for dst, src in rec["files"].items():
            it = by_design.get(dst)
            if _sha(dst) == (rec.get("after") or {}).get(dst):
                shutil.copy2(src, dst)
                if it is not None and it["id"] in old_items:
                    was = copy.deepcopy(old_items[it["id"]])
                    it.clear()
                    it.update(was)
                restored.append(label(out, it) if it else os.path.basename(dst))
            elif it is not None:
                kept.append(it["id"])
        import graphics_engine as G
        rec_dir = os.path.join(G.designs_dir(cfg_dir), "recortes")
        for it in out["items"]:
            if it["id"] in kept or it["id"] not in old_items:   # tocados después o nuevos: estilo de antes, lo demás igual
                d = _design_of(it)
                d = build(out, it, d, rec_dir)
                it["design"] = G.save(d, G.designs_dir(cfg_dir))
    save(out, cfg_dir)
    shutil.rmtree(bdir, ignore_errors=True)
    names = [label(out, it) for it in out["items"] if it["id"] in kept]
    text = ("" if not names else
            f"{len(names)} cartel{'es' if len(names) > 1 else ''} se tocaron después: vuelven al estilo de antes y "
            f"conservan lo hecho luego ({', '.join(names)})")
    return {"series": out, "restored": restored, "kept": kept, "text": text}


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
    if any((e.get("champ") or {}).get("role") == "rule" for e in fresh["elements"]):   # línea aparte y rayas del
        for e in fresh["elements"]:                                                       # color del club
            if (e.get("champ") or {}).get("role") in ("sub", "rule"):
                e["fill" if e.get("type") == "shape" else "color"] = cols[0]
            elif (e.get("champ") or {}).get("role") == "word" and isinstance(e.get("tfx"), dict):
                e["tfx"]["color"] = mist_color(cols[0])
    by["word"]["text"] = split_word(word_of(s, it))
    by["sub"]["text"] = (it.get("sub") or "").strip().upper()
    by["year"]["text"] = s.get("season") or "26/27"
    if s.get("crest") and os.path.exists(s["crest"]):
        by["crest"]["path"] = s["crest"]
    team = by["team"]
    mirror_from_design(it, d)                                 # el recorte vigente es el del cartel (repasos, deshacer)
    by["word"]["champ"]["letter_w"] = float(it.get("letter_w") or 1.0)   # lo de cada fila, siempre desde la fila
    team["champ"]["dx"] = float(it.get("team_dx") or 0.0)
    style = merge_style(s.get("style"), it.get("style") or {})   # el de todos y lo propio de este equipo
    _style_pre(by, style, W, H)
    wch = by["word"]["champ"]
    if it.get("cap"):                                         # excepciones de la fila sobre el estilo
        wch["cap"] = float(it["cap"])
    if it.get("gap"):
        wch["gap"] = dict(it["gap"])
    if it.get("cut") is not None:                             # vertical: una fila, dos, o dónde cortar
        wch["cut"] = int(it["cut"])
    if s.get("safe"):
        fresh["series_safe"] = dict(s["safe"])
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
        team["champ"].update(src=it["src"], mask=it["mask"], trim=it["trim"], light=it["light"], cutout=it["cutout"])
        if TL.stale(team):
            TL.refresh(team, folder)
            it["light"] = team["champ"]["light"]
            it["cutout"] = team["champ"]["cutout"] = team["path"]   # la próxima vez, ya con la luz nueva
            from PIL import Image
            with Image.open(team["path"]) as im:
                rgba = np.asarray(im.convert("RGBA"))
            under = arrange(fresh, fresh["elements"], rgba, folder)
            team.pop("adj", None)                                # la luz es la de STUDIO, sin acercarla al fondo
    fresh.pop("series_safe", None)
    if under:
        i = fresh["elements"].index(team)
        fresh["elements"][i:i] = under
    _style_post(fresh["elements"], style, W, H)
    for e in fresh["elements"]:
        if (e.get("champ") or {}).get("role") in ROLES:
            e["champ"]["made"] = {k: copy.deepcopy(e.get(k)) for k in MANUAL}
    fresh["name"] = f"{TEMPLATE} · {label(s, it)}"
    fresh["series"] = {"id": s["id"], "item": it["id"]}
    if d is None:
        G.sync_page(fresh)
        return fresh
    # ya existía: se cambian solo las capas de la plantilla, en su sitio; lo añadido a mano se queda, y lo cambiado a
    # mano en una capa de la plantilla (sitio, tamaño, texto, letra, color…) también: cada capa recuerda cómo la dejó
    # la serie (`made`) y lo que ya no coincide es de quien lo tocó
    old = [e for e in d["elements"] if (e.get("champ") or {}).get("role") not in ROLES]
    prev: dict = {}
    for e in d["elements"]:
        r = (e.get("champ") or {}).get("role")
        if r in ROLES:
            prev.setdefault(r, []).append(e)
    seen: dict = {}
    new_els = []
    team_new = next((e for e in fresh["elements"] if (e.get("champ") or {}).get("role") == "team"), None)
    team_box = dict(team_new) if team_new else None
    for e in fresh["elements"]:
        r = (e.get("champ") or {}).get("role")
        k = seen.get(r, 0)
        seen[r] = k + 1
        o = (prev.get(r) or [None] * (k + 1))[k] if len(prev.get(r) or []) > k else None
        if o is not None and o.get("id"):
            e["id"] = o["id"]                            # la misma capa: el mismo id (selección, historial, deshacer)
        if o is not None and r not in ("shadow", "reflection"):
            hand = manual(o)
            if r == "team" and "path" in hand:
                hand.pop("path")                         # la imagen la pone la serie (luz de STUDIO, recorte)
            e.update(hand)
        new_els.append(e)
    if team_new and team_box and any(team_new[k] != team_box[k] for k in ("x", "y", "w", "h")):
        kx = team_new["w"] / max(1e-6, team_box["w"])    # el equipo movido o escalado a mano: su sombra y reflejo, con él
        ky = team_new["h"] / max(1e-6, team_box["h"])
        for e in new_els:
            if (e.get("champ") or {}).get("role") in ("shadow", "reflection"):
                e["x"] = team_new["x"] + (e["x"] - team_box["x"]) * kx
                e["y"] = team_new["y"] + (e["y"] - team_box["y"]) * ky
                e["w"] *= kx
                e["h"] *= ky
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


class _OpenPosters:
    """Carteles abiertos en GRAPHICS mientras la serie los reescribe: antes se guarda lo que tengan sin guardar
    (así lo hecho ahí cuenta como hecho a mano) y después se vuelven a leer como un paso de su historial."""

    def __init__(self, s: dict, why: str):
        import graphics_engine as G
        self.views = G.open_views_for([it.get("design") for it in s["items"]])
        self.why = why

    def __enter__(self):
        for v in self.views:
            v.save_now()                           # solo escribe si tiene algo sin guardar
        return self

    def __exit__(self, *exc):
        for v in self.views:
            try:
                v.reload_from_disk(self.why)
            except RuntimeError:                   # la vista se cerró entre medias
                pass
        return False


def open_posters(s: dict, why: str) -> _OpenPosters:
    """Para quien hace lo pesado en un hilo: `__enter__` antes (en el hilo principal) y `__exit__` al acabar."""
    return _OpenPosters(s, why)


def update_all(s: dict, cfg_dir: str, why: str = "Puesto al día con la serie", progress=None) -> list[str]:
    """Rehace las capas de la plantilla de todos los carteles (tras cambiar algo común) y los guarda. Un cartel
    abierto en GRAPHICS se guarda antes y se vuelve a leer después (un paso de su Ctrl+Z)."""
    with _OpenPosters(s, why):
        return _update_all(s, cfg_dir, progress)


def _update_all(s: dict, cfg_dir: str, progress=None, cancel=None) -> list[str]:
    import graphics_engine as G
    ddir = G.designs_dir(cfg_dir)
    rec = os.path.join(ddir, "recortes")
    os.makedirs(rec, exist_ok=True)
    out = []
    n = len(s["items"])
    for i, it in enumerate(s["items"]):
        _tick(progress, cancel, i, n, label(s, it))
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
    if progress is not None:
        progress(n, n, "")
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
