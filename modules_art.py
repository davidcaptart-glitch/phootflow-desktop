"""Dibujos de «¿Qué hace cada módulo?» (sin Qt): un antes → después por módulo y la escena de «Diferencias».

Son los de la lámina aprobada («¿Qué hace cada módulo?», lienzo del estilo común), como SVG en texto: los pinta
`modules_help_ui` con QtSvg (sin <svg> anidados ni recortes, que QtSvg no lee). Colores de ilustración, no de interfaz.
`scene(módulo, después, w, h)` y `diff_scene(módulo, w, h)` devuelven el SVG entero; `wrap` pone la cabecera."""
from __future__ import annotations


def wrap(w: float, h: float, inner: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.0f}" height="{h:.0f}" '
            f'viewBox="0 0 {w:.0f} {h:.0f}">{inner}</svg>')


def _iso(x, y, z, s=1.0, ox=0, oy=0):
    return ox + (x - y) * 0.866 * s, oy + (x + y) * 0.5 * s - z * s


def _poly(pts, fill, stroke="#0B0E15", sw=1.2):
    d = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    return f'<polygon points="{d}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'


def _dim(hexa: str, k: float) -> str:
    r, g, b = int(hexa[1:3], 16), int(hexa[3:5], 16), int(hexa[5:7], 16)
    return "#%02X%02X%02X" % (int(r * k), int(g * k), int(b * k))


def photo(w, h, uid="p", dark=False, bg=True) -> str:
    """Una foto pequeña: cielo, colinas, sol y una persona («oscura» = sin revelar)."""
    k = .38 if dark else 1.0
    c = lambda x: _dim(x, k)  # noqa: E731
    out = (f'<defs><linearGradient id="s{uid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c("#8EC5FF")}"/>'
           f'<stop offset="1" stop-color="{c("#FDE3B5")}"/></linearGradient></defs>')
    if bg:
        out += (f'<rect width="{w}" height="{h}" fill="url(#s{uid})"/>'
                f'<circle cx="{w * .78}" cy="{h * .28}" r="{h * .1}" fill="{c("#FFF3C4")}"/>'
                f'<path d="M0 {h * .72} Q{w * .3} {h * .5} {w * .6} {h * .68} T{w} {h * .62} V{h} H0Z" fill="{c("#6FA86A")}"/>'
                f'<path d="M0 {h * .84} Q{w * .4} {h * .7} {w} {h * .82} V{h} H0Z" fill="{c("#3F7A4A")}"/>')
    px, py = w * .38, h * .42
    out += (f'<circle cx="{px}" cy="{py}" r="{h * .08}" fill="{c("#E9B48F")}"/>'
            f'<path d="M{px - h * .14} {h} Q{px - h * .13} {py + h * .12} {px} {py + h * .1} '
            f'Q{px + h * .13} {py + h * .12} {px + h * .14} {h}Z" fill="{c("#C2185B")}"/>')
    return out


def _thumbs(w, h, good):
    out = f'<rect width="{w}" height="{h}" fill="#141824"/>'
    cw, ch = (w - 16) / 3, (h - 16) / 3
    cols = ("#6C7690", "#9AA3B8", "#4A5166", "#B8A27A", "#5E667C", "#8C7A9A", "#6C7690", "#A3907A", "#59607A")
    for i in range(9):
        x, y = 4 + (i % 3) * (cw + 4), 4 + (i // 3) * (ch + 4)
        if good:
            if i in (2, 5, 7):
                continue
            out += (f'<rect x="{x}" y="{y}" width="{cw}" height="{ch}" rx="2" fill="#E8B77A"/>'
                    f'<rect x="{x}" y="{y + ch * .6}" width="{cw}" height="{ch * .4}" rx="1" fill="#C9874E"/>')
        else:
            out += f'<rect x="{x}" y="{y}" width="{cw}" height="{ch}" rx="2" fill="{cols[i]}"/>'
            if i in (2, 5, 7):
                out += (f'<path d="M{x + 4} {y + 4}l{cw - 8} {ch - 8}M{x + cw - 4} {y + 4}l{-cw + 8} {ch - 8}" '
                        f'stroke="#E5484D" stroke-width="2"/>')
    return out


def _pixel_blob(w, h, cell):
    out = f'<rect width="{w}" height="{h}" fill="#F4F2EE"/>'
    cx, cy, r = w / 2, h / 2, min(w, h) * .32
    y = 0
    while y < h:
        x = 0
        while x < w:
            d = ((x + cell / 2 - cx) ** 2 + (y + cell / 2 - cy) ** 2) ** .5
            if d < r:
                out += f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" fill="#7B2FF7"/>'
            elif d < r + cell * .8:
                out += f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" fill="#B99BEF"/>'
            x += cell
        y += cell
    return out


def _vector_blob(w, h):
    cx, cy, r = w / 2, h / 2, min(w, h) * .32
    out = f'<rect width="{w}" height="{h}" fill="#F4F2EE"/><circle cx="{cx}" cy="{cy}" r="{r}" fill="#7B2FF7"/>'
    for ax, ay in ((cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)):
        out += f'<rect x="{ax - 3}" y="{ay - 3}" width="6" height="6" fill="#fff" stroke="#4CC38A" stroke-width="1.4"/>'
    return out + (f'<path d="M{cx - r * .55} {cy - r} H{cx + r * .55}" stroke="#4CC38A" stroke-width="1"/>'
                  f'<circle cx="{cx - r * .55}" cy="{cy - r}" r="2.5" fill="#4CC38A"/>'
                  f'<circle cx="{cx + r * .55}" cy="{cy - r}" r="2.5" fill="#4CC38A"/>')


def _shirt(w, h, done):
    cx = w / 2
    if not done:
        return f'<rect width="{w}" height="{h}" fill="#1B1F2A"/><circle cx="{cx}" cy="{h / 2}" r="{h * .22}" fill="#7B2FF7"/>'
    return (f'<rect width="{w}" height="{h}" fill="#1B1F2A"/>'
            f'<path d="M{cx - w * .16} {h * .12} L{cx - w * .36} {h * .26} L{cx - w * .28} {h * .42} L{cx - w * .22} {h * .38} '
            f'V{h * .9} H{cx + w * .22} V{h * .38} L{cx + w * .28} {h * .42} L{cx + w * .36} {h * .26} L{cx + w * .16} {h * .12} '
            f'Q{cx} {h * .24} {cx - w * .16} {h * .12}Z" fill="#2E3548" stroke="#4A5370"/>'
            f'<circle cx="{cx}" cy="{h * .5}" r="{h * .1}" fill="#7B2FF7"/>')


def _album(w, h, done):
    out = f'<rect width="{w}" height="{h}" fill="#141824"/>'
    if not done:
        for x, y, a in ((.12, .18, -8), (.4, .3, 6), (.6, .12, -3), (.22, .5, 10), (.55, .55, -6)):
            out += (f'<rect x="{w * x}" y="{h * y}" width="{w * .3}" height="{h * .3}" fill="#E8B77A" stroke="#fff" '
                    f'stroke-width="2" transform="rotate({a} {w * x + w * .15} {h * y + h * .15})"/>')
        return out
    return out + (f'<rect x="{w * .08}" y="{h * .16}" width="{w * .84}" height="{h * .68}" fill="#F4F2EE"/>'
                  f'<line x1="{w / 2}" y1="{h * .16}" x2="{w / 2}" y2="{h * .84}" stroke="#C9C3B8"/>'
                  f'<rect x="{w * .13}" y="{h * .24}" width="{w * .33}" height="{h * .52}" fill="#E8B77A"/>'
                  f'<rect x="{w * .54}" y="{h * .24}" width="{w * .15}" height="{h * .24}" fill="#C9874E"/>'
                  f'<rect x="{w * .72}" y="{h * .24}" width="{w * .15}" height="{h * .24}" fill="#E8B77A"/>'
                  f'<rect x="{w * .54}" y="{h * .54}" width="{w * .33}" height="{h * .05}" fill="#8A90A2"/>'
                  f'<rect x="{w * .54}" y="{h * .64}" width="{w * .24}" height="{h * .04}" fill="#B9BECB"/>')


def _files(w, h, done):
    out = f'<rect width="{w}" height="{h}" fill="#141824"/>'
    cols = ("#F50D8A", "#4C8DF6", "#4CC38A", "#F2CF3A", "#B57BEB", "#E5484D")
    if not done:
        for i, (x, y) in enumerate(((.1, .15), (.45, .1), (.7, .3), (.2, .55), (.5, .6), (.78, .62))):
            out += f'<rect x="{w * x}" y="{h * y}" width="{w * .16}" height="{h * .22}" rx="2" fill="{cols[i]}"/>'
        return out
    for j in range(2):
        y = h * (.12 + j * .44)
        out += (f'<rect x="{w * .08}" y="{y}" width="{w * .84}" height="{h * .36}" rx="4" fill="#1F2534"/>'
                f'<rect x="{w * .08}" y="{y}" width="{w * .3}" height="{h * .08}" rx="2" fill="#2A3144"/>')
        for i in range(3):
            out += (f'<rect x="{w * (.14 + i * .25)}" y="{y + h * .12}" width="{w * .18}" height="{h * .2}" rx="2" '
                    f'fill="{cols[i + 3 * j]}"/>')
    return out


def _part(w, h, done):
    if not done:
        return (f'<rect width="{w}" height="{h}" fill="#F4F2EE"/><rect x="{w * .22}" y="{h * .3}" width="{w * .56}" '
                f'height="{h * .4}" fill="none" stroke="#3A4258" stroke-width="1.5" stroke-dasharray="4 3"/>'
                f'<path d="M{w * .22} {h * .2}h{w * .56}M{w * .22} {h * .16}v8M{w * .78} {h * .16}v8" stroke="#E5484D"/>')
    s = min(w, h) / 120
    ox, oy = w / 2, h * .62
    p = lambda pts, f: _poly([_iso(x, y, z, s, ox, oy) for x, y, z in pts], f)  # noqa: E731
    return (f'<rect width="{w}" height="{h}" fill="#1B1E25"/>'
            + p([(0, 0, 30), (60, 0, 30), (60, 40, 30), (0, 40, 30)], "#C8EC4E")
            + p([(60, 0, 0), (60, 40, 0), (60, 40, 30), (60, 0, 30)], "#7FAE1E")
            + p([(0, 40, 0), (60, 40, 0), (60, 40, 30), (0, 40, 30)], "#9BCB2F"))


def _head(cx, cy, s):
    return (f'<defs><radialGradient id="clay" cx=".38" cy=".3" r=".8"><stop offset="0" stop-color="#E9DCCF"/>'
            f'<stop offset=".55" stop-color="#B59A86"/><stop offset="1" stop-color="#5E4A3E"/></radialGradient></defs>'
            f'<path d="M{cx - 110 * s} {cy + 205 * s} C{cx - 105 * s} {cy + 120 * s} {cx - 60 * s} {cy + 95 * s} '
            f'{cx - 38 * s} {cy + 80 * s} L{cx + 38 * s} {cy + 80 * s} C{cx + 60 * s} {cy + 95 * s} {cx + 105 * s} '
            f'{cy + 120 * s} {cx + 110 * s} {cy + 205 * s} Z" fill="url(#clay)"/>'
            f'<ellipse cx="{cx}" cy="{cy}" rx="{82 * s}" ry="{100 * s}" fill="url(#clay)"/>')


def _sketch(w, h, done):
    if done:
        return f'<rect width="{w}" height="{h}" fill="#1B1E25"/>' + _head(w / 2, h * .42, min(w, h) / 560)
    return (f'<rect width="{w}" height="{h}" fill="#F4F2EE"/><circle cx="{w / 2}" cy="{h * .42}" r="{h * .22}" '
            f'fill="none" stroke="#3A4258" stroke-width="1.6"/><path d="M{w * .3} {h * .9}q{w * .2} -{h * .26} {w * .4} 0" '
            f'fill="none" stroke="#3A4258" stroke-width="1.6"/>')


def _ring(cx, cy, r, gold=("#F7D98B", "#B8862E"), stone=True):
    out = (f'<defs><linearGradient id="gold" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{gold[0]}"/>'
           f'<stop offset=".55" stop-color="{gold[1]}"/><stop offset="1" stop-color="{gold[0]}"/></linearGradient></defs>'
           f'<ellipse cx="{cx}" cy="{cy}" rx="{r}" ry="{r * .9}" fill="none" stroke="url(#gold)" stroke-width="{r * .22:.0f}"/>')
    if stone:   # cabujón de cerámica: RENDER v1 no hace refracción
        out += (f'<ellipse cx="{cx}" cy="{cy - r * .98}" rx="{r * .2:.1f}" ry="{r * .17:.1f}" fill="#F2EFE9" '
                f'stroke="#A39D92" stroke-width="1"/>')
    return out


def _ringscene(w, h, done):
    if not done:
        return f'<rect width="{w}" height="{h}" fill="#1B1E25"/>' + _ring(w / 2, h * .55, min(w, h) * .26,
                                                                         ("#B9BECB", "#5A6278"), False)
    return f'<rect width="{w}" height="{h}" fill="#E4E0D8"/>' + _ring(w / 2, h * .55, min(w, h) * .26)


def _inset(w, h, x, y, iw, ih, inner_fn) -> str:
    """Una foto dentro de una pieza (sin <svg> anidado: escala con un grupo)."""
    return f'<g transform="translate({x:.1f} {y:.1f}) scale({iw / w:.4f} {ih / h:.4f})">{inner_fn(w, h)}</g>'


def _post(w, h, done):
    if not done:
        return photo(w, h, "po")
    return (f'<rect width="{w}" height="{h}" fill="#F4F2EE"/>'
            + _inset(w, h, w * .1, h * .08, w * .8, h * .56, lambda a, b: photo(a, b, "pp"))
            + f'<rect x="{w * .1}" y="{h * .7}" width="{w * .6}" height="{h * .08}" rx="2" fill="#C2185B"/>'
            f'<rect x="{w * .1}" y="{h * .82}" width="{w * .42}" height="{h * .05}" rx="2" fill="#8A90A2"/>')


def _cutout(w, h, done):
    if not done:
        return (photo(w, h, "cu") + f'<rect x="{w * .1}" y="{h * .55}" width="{w * .18}" height="{h * .3}" fill="#8C6A4A"/>'
                f'<rect x="{w * .6}" y="{h * .5}" width="{w * .22}" height="{h * .35}" fill="#6B5A7A"/>')
    return (f'<rect width="{w}" height="{h}" fill="#F7D3E0"/><circle cx="{w * .7}" cy="{h * .3}" r="{h * .18}" fill="#FDE3B5"/>'
            + photo(w, h, "cc", bg=False))


ART = {
    "events": lambda w, h, d: _thumbs(w, h, d),
    "studio": lambda w, h, d: photo(w, h, "st", dark=not d),
    "edits": lambda w, h, d: _cutout(w, h, d),
    "graphics": lambda w, h, d: _post(w, h, d),
    "vector": lambda w, h, d: _vector_blob(w, h) if d else _pixel_blob(w, h, max(4, int(w / 14))),
    "flow": lambda w, h, d: _album(w, h, d),
    "fashion": lambda w, h, d: _shirt(w, h, d),
    "library": lambda w, h, d: _files(w, h, d),
    "forms": lambda w, h, d: _part(w, h, d),
    "sculpt": lambda w, h, d: _sketch(w, h, d),
    "render": lambda w, h, d: _ringscene(w, h, d),
}


def scene(module: str, done: bool, w: float, h: float) -> str:
    """El antes (`done` False) o el después de un módulo, como SVG entero. Un módulo sin dibujo da un recuadro."""
    fn = ART.get(module)
    inner = fn(w, h, done) if fn else f'<rect width="{w}" height="{h}" fill="#141824"/>'
    return wrap(w, h, inner)


# ------------------------------------------------------------------ «Diferencias»: la misma escena de cuatro maneras
DIFF = ("studio", "edits", "vector", "graphics")


def _vector_scene(w, h):
    px, py = w * .38, h * .42
    out = (f'<rect width="{w}" height="{h}" fill="#BFE3FF"/><circle cx="{w * .78}" cy="{h * .28}" r="{h * .1}" fill="#FFE27A"/>'
           f'<path d="M0 {h * .72} Q{w * .3} {h * .5} {w * .6} {h * .68} T{w} {h * .62} V{h} H0Z" fill="#7CC36E"/>'
           f'<path d="M0 {h * .84} Q{w * .4} {h * .7} {w} {h * .82} V{h} H0Z" fill="#2F8A4A"/>'
           f'<circle cx="{px}" cy="{py}" r="{h * .08}" fill="#F2B48A"/>'
           f'<path d="M{px - h * .14} {h} Q{px - h * .13} {py + h * .12} {px} {py + h * .1} Q{px + h * .13} {py + h * .12} '
           f'{px + h * .14} {h}Z" fill="#E0247A" stroke="#4CC38A" stroke-width="1.4"/>')
    for ax, ay in ((px - h * .14, h), (px, py + h * .1), (px + h * .14, h)):
        out += f'<rect x="{ax - 3.5}" y="{ay - 3.5}" width="7" height="7" fill="#fff" stroke="#4CC38A" stroke-width="1.5"/>'
    return out


def _vector_clean(w, h):
    """La misma ilustración sin nodos (para ampliar el borde: lo que sale de verdad)."""
    px, py = w * .38, h * .42
    return (f'<rect width="{w}" height="{h}" fill="#BFE3FF"/><circle cx="{w * .78}" cy="{h * .28}" r="{h * .1}" '
            f'fill="#FFE27A"/><path d="M0 {h * .72} Q{w * .3} {h * .5} {w * .6} {h * .68} T{w} {h * .62} V{h} H0Z" '
            f'fill="#7CC36E"/><path d="M0 {h * .84} Q{w * .4} {h * .7} {w} {h * .82} V{h} H0Z" fill="#2F8A4A"/>'
            f'<circle cx="{px}" cy="{py}" r="{h * .08}" fill="#F2B48A"/>'
            f'<path d="M{px - h * .14} {h} Q{px - h * .13} {py + h * .12} {px} {py + h * .1} Q{px + h * .13} {py + h * .12} '
            f'{px + h * .14} {h}Z" fill="#E0247A"/>')


def _edits_scene(w, h):
    out = _cutout(w, h, True)
    for i, t in enumerate(("Persona", "Sol", "Fondo nuevo")):
        out += (f'<rect x="{w - 92}" y="{10 + i * 22}" width="82" height="18" rx="3" fill="#0D1018" fill-opacity=".9"/>'
                f'<text x="{w - 86}" y="{23 + i * 22}" font-size="10" font-family="Segoe UI" fill="#D9DCE6">{t}</text>')
    return out


def _graphics_scene(w, h, title="", sub=""):
    return (f'<rect width="{w}" height="{h}" fill="#F4F2EE"/>'
            + _inset(w, h, w * .08, h * .06, w * .84, h * .6, lambda a, b: photo(a, b, "gp"))
            + f'<text x="{w * .08}" y="{h * .78}" font-family="Segoe UI" font-weight="bold" font-size="{h * .066:.0f}" '
              f'fill="#C2185B">{title}</text><text x="{w * .08}" y="{h * .88}" font-family="Segoe UI" '
              f'font-size="{h * .05:.0f}" fill="#555B6E">{sub}</text>')


def diff_scene(module: str, w: float, h: float, clean: bool = False, title: str = "", sub: str = "") -> str:
    """La escena de «Diferencias» de cada uno de los cuatro. Studio son dos (antes y después, `diff_studio`); `clean` en
    Vector quita los nodos (para ampliar el borde de verdad)."""
    if module == "vector":
        return wrap(w, h, _vector_clean(w, h) if clean else _vector_scene(w, h))
    if module == "edits":
        return wrap(w, h, _cutout(w, h, True) if clean else _edits_scene(w, h))
    if module == "graphics":
        return wrap(w, h, _graphics_scene(w, h, title, sub))
    return wrap(w, h, photo(w, h, "ds"))


def diff_studio(w: float, h: float) -> tuple[str, str]:
    """Studio: la misma foto sin revelar y revelada (la cortina las parte por la mitad)."""
    return wrap(w, h, photo(w, h, "d0", dark=True)), wrap(w, h, photo(w, h, "d1"))


def zoom_point(module: str, w: float, h: float) -> tuple[float, float]:
    """Dónde se amplía el borde: un punto del hombro derecho de la persona, contra el cielo (en los cuatro, el mismo
    sitio de la escena; en Graphics, dentro de la foto de la pieza)."""
    x, y = w * .38 + h * .067, h * .572      # la curva del hombro a t = 0,3 (ver `photo`)
    if module == "graphics":
        return w * .08 + x * .84, h * .06 + y * .6
    return x, y
