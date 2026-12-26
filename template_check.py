"""Revisión automática de plantillas de GRAPHICS (D-434/D-435): lo que se puede medir, medida por medida.

`review(d, recipe)` → lista de avisos {size, what, name, level, text}; `level` = "error" (no se publica) o "aviso".
Comprueba: que el texto cabe (el de ejemplo y uno largo), que no se pisa, contraste sobre lo que tiene detrás,
márgenes (en la historia, lo que tapa la aplicación), huecos de foto, letras que faltan (tildes, ñ, ¿, ¡, €),
letra incluida con el programa y sin negrita fingida. `twins` mide el parecido entre plantillas sin mirar el color.
No juzga si es bonita: eso, a ojo, en la hoja.
"""
from __future__ import annotations

import copy

import numpy as np

import graphics_engine as G
import graphics_versions as GV
import template_kit as K

SAFE = {"post": (36, 36), "square": (36, 36), "story": (250, 310), "a3": (36, 36)}           # arriba y abajo, en unidades de 1080 de ancho
SIDE = 36
SMALLEST = {"post": 22, "square": 22, "story": 22, "a3": 20}                                 # tamaño de letra mínimo que se lee
CONTRAST, BIG_CONTRAST, BIG = 4.5, 3.0, 48                                                   # WCAG AA; «grande» desde 48 unidades
LONGER = 1.6
SPANISH = "áéíóúüñÁÉÍÓÚÜÑ¿¡ºª€·–0123456789"
TWIN = 0.90


def longer(text: str, k: float = LONGER) -> str:
    """El mismo texto, más largo y con palabras de verdad."""
    extra = "de la Peña y Muñoz Ibáñez del Río".split()
    lines = text.split("\n")
    out, i = [], 0
    for t in lines:
        if any(c.isdigit() for c in t) and len(t) < 6 or len(t.strip()) < 2:                 # un número o un signo no crece
            out.append(t)
            continue
        goal = len(t) * k
        while len(t) < goal:
            t += " " + extra[i % len(extra)]
            i += 1
        out.append(t)
    return "\n".join(out)


def _lum(rgb) -> np.ndarray:
    c = np.asarray(rgb, float) / 255
    c = np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)
    return c @ np.array([.2126, .7152, .0722])


def ratio(a, b):
    a, b = _lum(a), _lum(b)
    return (np.maximum(a, b) + .05) / (np.minimum(a, b) + .05)


def _pixels(img) -> np.ndarray:
    from PySide6.QtGui import QImage
    img = img.convertToFormat(QImage.Format_RGB888)
    a = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())
    return a[:, :img.width() * 3].reshape(img.height(), img.width(), 3).copy()


def version(d: dict, size: str) -> dict:
    v = copy.deepcopy(d) if size == "post" else copy.deepcopy(GV.view(d, size))
    G.ensure_pages(v)
    return v


def ink(e: dict) -> tuple:
    """La caja de la letra pintada (no la del marco), en px de su medida, girada si el texto lo está."""
    r = G.text_outline(e).boundingRect()
    if e.get("rot"):
        from PySide6.QtGui import QTransform
        cx, cy = e["w"] / 2, e["h"] / 2
        r = QTransform().translate(cx, cy).rotate(e["rot"]).translate(-cx, -cy).mapRect(r)
    return e["x"] + r.left(), e["y"] + r.top(), r.width(), r.height()


def _lines(e: dict) -> int:
    return sum(lay.lineCount() for lay in G._text_layout(e)[0])


def _overlap(a, b) -> float:
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return max(w, 0) * max(h, 0)


def fits(v: dict, size: str, boxes: dict, long: bool = False) -> list:
    """Que cada texto cabe en su sitio, no se parte de más y no pisa a otro. Uno largo sí puede partirse: baja de letra. `boxes` = {id: líneas que admite}."""
    s, out, seen = v["w"] / K.UNIT, [], []
    tag = " con un texto largo" if long else ""
    top, bottom = SAFE[size]
    for e in v["elements"]:
        if e.get("hidden") or e["type"] != "text":
            continue
        x, y, w, h = ink(e)

        def say(text, level="error", e=e):
            out.append({"size": size, "what": "cabe", "name": e["name"], "level": level, "text": text + tag})
        if not e.get("rot") and x < e["x"] - 6 * s or not e.get("rot") and x + w > e["x"] + e["w"] + 6 * s:
            say("se sale de su caja a lo ancho")
        if e["h"] > e.get("fit_h", e["h"]) + 1:
            say("no cabe en su alto")
        if not long and _lines(e) > max(boxes.get(e["id"], 1), e["text"].count("\n") + 1):
            say(f"se parte en {_lines(e)} líneas")
        if x < SIDE * s - 1 or x + w > v["w"] - SIDE * s + 1:
            say("se acerca demasiado al borde de los lados")
        if y < top * s - 1 or y + h > v["h"] - bottom * s + 1:
            say("cae en la franja que tapa la aplicación" if size == "story" else "se acerca demasiado al borde")
        if e["size"] / s < SMALLEST[size]:
            say(f"queda muy pequeño ({e['size'] / s:.0f})", "aviso" if long else "error")
        for n, b in seen:
            if _overlap((x, y, w, h), b) > 1:
                say(f"pisa a «{n}»")
        seen.append((e["name"], (x, y, w, h)))
    return out


def _canvas(v: dict, k: float):
    """La página con su fondo y nada más, y la función que pinta piezas encima (lo mismo que `G.render_image`, por partes)."""
    from PySide6.QtGui import QPainter
    img = G.render_image({**{x: y for x, y in v.items() if x != "pages"}, "elements": []}, G.ImageCache(), k, True)

    def add(img, els, cache):
        p = QPainter(img)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
        p.scale(k, k)
        for e in els:
            p.save()
            p.setTransform(G.element_transform(e), True)
            G.paint_element(p, e, cache, editing=False, img_px=k, max_img=8000)
            p.restore()
        p.end()
        return img
    return img, add


def contrast(v: dict, size: str, cache, scale_to: int = 1080) -> list:
    """El contraste de cada texto con lo que tiene detrás de verdad (foto incluida): el peor décimo de sus píxeles."""
    from PySide6.QtGui import QColor
    out, s = [], v["w"] / K.UNIT
    k = scale_to / v["w"]
    order = [e for e in v["elements"] if not e.get("hidden")]
    img, add = _canvas(v, k)                                                                 # se va pintando encima: cada pieza, una sola vez
    done = 0
    for i, e in enumerate(order):
        if e["type"] != "text" or e.get("role") == "free":                                   # «free» = adorno (un eco del título): no hay que leerlo
            continue
        add(img, order[done:i], cache)
        done = i
        x, y, w, h = (q * k for q in ink(e))
        x0, y0, x1, y1 = max(int(x), 0), max(int(y), 0), min(int(x + w) + 1, img.width()), min(int(y + h) + 1, img.height())
        if x1 <= x0 or y1 <= y0:
            continue
        a = _pixels(img.copy(x0, y0, x1 - x0, y1 - y0)).astype(np.float32)
        import cv2
        a = cv2.blur(a, (9, 9))                                                              # la trama se ve como un gris, no como puntos
        c = QColor(e["color"][:7])
        q = float(np.percentile(ratio(a.reshape(-1, 3), (c.red(), c.green(), c.blue())), 10))
        need = BIG_CONTRAST if e["size"] / s >= BIG else CONTRAST
        if q < need:
            out.append({"size": size, "what": "contraste", "name": e["name"], "level": "error", "text": f"contraste {q:.1f}, hace falta {need:g}"})
        after = [p for p in order[i + 1:] if p["type"] == "image" and p.get("role") == "person"]
        if after:                                                                            # lo que la figura tapa de la letra
            bg = _pixels(img).astype(int)
            full = add(img.copy(), [e], cache)
            f, o = _pixels(full).astype(int), _pixels(add(full.copy(), after, cache)).astype(int)
            letter = np.abs(f - bg).sum(-1) > 60
            hid = float((np.abs(f - o).sum(-1) > 60)[letter].mean()) if letter.any() else 0.0
            if hid > .38:
                out.append({"size": size, "what": "tapado", "name": e["name"], "level": "error", "text": f"la foto tapa el {hid:.0%} de la letra"})
    return out


def slots(v: dict, size: str, recipe: dict) -> list:
    """Los huecos: existen si la receta trae foto, están vacíos en el archivo, se ven y tienen un tamaño digno."""
    out = []
    im = [e for e in v["elements"] if e["type"] == "image" and not e.get("hidden")]

    def say(name, text):
        out.append({"size": size, "what": "hueco", "name": name, "level": "error", "text": text})
    several = sum(e.get("slot") == "photo" for e in im)
    if bool(recipe.get("photo") or "photo" in (recipe.get("logos") or {})) != bool(several):
        say("Foto", "la receta trae foto y no hay hueco, o al revés")
    for e in im:
        if e.get("path"):
            say(e["name"], "lleva una foto dentro: en la plantilla va vacío")
        r = (max(e["x"], 0), max(e["y"], 0), min(e["x"] + e["w"], v["w"]) - max(e["x"], 0), min(e["y"] + e["h"], v["h"]) - max(e["y"], 0))
        if r[2] * r[3] < .86 * e["w"] * e["h"]:
            say(e["name"], "se sale mucho de la página")
        if r[2] * r[3] < (.03 if e.get("slot") == "logo" or several > 1 else .08) * v["w"] * v["h"]:
            say(e["name"], "es demasiado pequeño")
    return out


def letters(d: dict) -> list:
    """Que la letra venga con el programa, tenga las del español y no lleve negrita fingida."""
    from PySide6.QtGui import QFontMetricsF
    out, mine = [], set(K.register_fonts())
    for e in d["elements"]:
        if e["type"] != "text":
            continue

        def say(text, e=e):
            out.append({"size": "", "what": "letra", "name": e["name"], "level": "error", "text": text})
        if e["font"] not in mine:
            say(f"«{e['font']}» no viene con el programa")
            continue
        if e.get("bold") or e.get("italic"):
            say(f"«{e['font']}» trae un solo grueso: la negrita sería fingida")
        fm = QFontMetricsF(G.text_font(e, 1.0))
        miss = [c for c in dict.fromkeys(SPANISH + e["text"].replace("\n", "")) if not fm.inFontUcs4(ord(c))]
        if miss:
            say(f"a «{e['font']}» le faltan: {' '.join(miss)}")
    return out


def review(recipe: dict, comps=None, styles=None, cache=None, sizes=None) -> list:
    """Todo, en las cuatro medidas (o en las de `sizes`)."""
    comps, styles = comps or K.load("composiciones"), styles or K.load("estilos")
    cache = cache or G.ImageCache()
    parts = {f"{recipe['id']}-{p['id']}": p for p in comps[recipe["composition"]]["parts"]}
    d = K.build(recipe, comps, styles)
    out = letters(d)
    unlocked = [e["name"] for e in d["elements"] if e.get("locked")]
    if unlocked:
        out.append({"size": "", "what": "bloqueo", "name": ", ".join(unlocked), "level": "error", "text": "hay piezas bloqueadas"})
    big = K.build(recipe, comps, styles, {k: longer(t) for k, t in recipe["texts"].items()})
    shown = K.with_examples(d, recipe)
    for size in sizes or K.SIZES:
        lines = {i: int((K._boxes(p, size) or {}).get("lines", 1)) for i, p in parts.items()}
        out += fits(version(d, size), size, lines) + fits(version(big, size), size, lines, True)
        out += slots(version(d, size), size, recipe) + contrast(version(shown, size), size, cache)
    return out


# ------------------------------------------------------------------ parecido entre plantillas
def footprint(v: dict, n: int = 24) -> np.ndarray:
    """La composición sin su color: qué clase de pieza hay en cada casilla (fondo, forma, dibujo, foto, título, texto)."""
    kinds = np.zeros((5, n, n), np.float32)
    for e in v["elements"]:
        if e.get("hidden") or e.get("role") == "bg" and e["type"] != "image":
            continue
        x, y, w, h = ink(e) if e["type"] == "text" else (e["x"], e["y"], e["w"], e["h"])
        k = {"shape": 0, "vector": 1, "image": 2}.get(e["type"], 3 if e.get("role") == "title" else 4)
        x0, x1 = (min(max(q / v["w"] * n, 0), n) for q in (x, x + w))
        y0, y1 = (min(max(q / v["h"] * n, 0), n) for q in (y, y + h))
        gx = np.clip(np.minimum(np.arange(n) + 1, x1) - np.maximum(np.arange(n), x0), 0, 1)
        gy = np.clip(np.minimum(np.arange(n) + 1, y1) - np.maximum(np.arange(n), y0), 0, 1)
        kinds[k] = np.maximum(kinds[k], np.outer(gy, gx))
    return kinds


def alike(a: np.ndarray, b: np.ndarray) -> float:
    """0 = nada que ver, 1 = la misma composición."""
    return float(np.minimum(a, b).sum() / max(np.maximum(a, b).sum(), 1e-6))


def twins(designs: dict, limit: float = TWIN) -> list:
    """Parejas con la misma composición y la misma letra: cambiar solo el color o el texto no hace otra plantilla."""
    f = {i: (footprint(version(d, "post")), tuple(sorted({e["font"] for e in d["elements"] if e["type"] == "text"}))) for i, d in designs.items()}
    ids = list(f)
    out = []
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            q = alike(f[a][0], f[b][0])
            if q >= limit and f[a][1] == f[b][1]:
                out.append((a, b, round(q, 2)))
    return out
