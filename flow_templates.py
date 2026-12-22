"""FLOW · plantillas de documento (sin interfaz): documentos de partida ya maquetados, con estilos de texto, marcos
de foto vacíos (se rellenan arrastrando de la biblioteca o con «Maquetar con fotos») y textos de ejemplo.

Diseños propios. Todo se coloca en fracciones de la página, así que valen para el tamaño de su preajuste. Las que
llevan `{{Campo}}` están pensadas para «Combinar datos» (credenciales, diplomas).
"""
from __future__ import annotations

import flow_model as FM
import graphics_engine as G
import flow_story as ST
import flow_text as FT

GROUPS = ("Bodas y eventos", "Presentar y vender", "Imprenta", "Para combinar datos", "Cartelería y rotulación")
SAMPLE = ("Escribe aquí la historia del día: cómo empezó, los nervios de los preparativos, quién llegó primero, "
          "el momento en que todo el mundo se quedó en silencio. ")


# ------------------------------------------------------------------ ayudas
def _box(doc, i, fx, fy, fw, fh=None):
    w, h = FM.page_size(doc, doc["pages"][i])
    return fx * w, fy * h, fw * w, (fh * h if fh is not None else None)


def _text(doc, i, text, style, fx, fy, fw, fh=None, **over):
    """Texto con estilo de párrafo, en fracciones de la página; `over` = cambios sobre el estilo."""
    el = FM.add_text(doc, i, text, "title" if style in ("titulo", "subtitulo") else "body")
    x, y, w, h = _box(doc, i, fx, fy, fw, fh)
    el.update(x=x, y=y, w=w)
    FT.set_para_style(doc, el, style)
    for k, v in over.items():
        FT.set_text_prop(doc, el, k, v)
    FT.apply_styles(doc)
    el["h"] = G.text_height(el)                 # el alto del texto de verdad: sin restos de antes de su tamaño
    if h is not None:
        el["h"] = max(h, el["h"])
    return el


def _to_bleed(doc, el):
    """La forma que llega a un borde de corte entra en el sangrado (sin filo blanco al cortar)."""
    b = float(doc["layout"].get("bleed", 0.0))
    w, h = doc["w"], doc["h"]
    x0, y0, x1, y1 = el["x"], el["y"], el["x"] + el["w"], el["y"] + el["h"]
    x0, y0 = (-b if abs(x0) < 0.5 else x0), (-b if abs(y0) < 0.5 else y0)
    x1, y1 = (w + b if abs(x1 - w) < 0.5 else x1), (h + b if abs(y1 - h) < 0.5 else y1)
    el.update(x=x0, y=y0, w=x1 - x0, h=y1 - y0)
    return el


def _frame(doc, i, fx, fy, fw, fh, **kw):
    x, y, w, h = _box(doc, i, fx, fy, fw, fh)
    return FM.add_frame(doc, i, x, y, w, h, **kw)


def _rect(doc, i, fx, fy, fw, fh, **kw):
    x, y, w, h = _box(doc, i, fx, fy, fw, fh)
    return FM.add_shape(doc, i, "rect", x=x, y=y, w=w, h=h, **kw)


def _story(doc, i, text, fx, fy, fw, fh, style="cuerpo"):
    x, y, w, h = _box(doc, i, fx, fy, fw, fh)
    s, fr = FT.new_story(doc, i, text, x, y, w, h, pstyle=style)
    return s, fr


def _bleed_frame(doc, i):
    """Marco de foto que llena la página con el sangrado."""
    w, h = FM.page_size(doc, doc["pages"][i])
    b = float(doc["layout"].get("bleed") or 0.0)
    return FM.add_frame(doc, i, -b, -b, w + 2 * b, h + 2 * b, name="Foto de portada")


def _layout_frames(doc, i, n, which=0):
    """Marcos vacíos con una plantilla de página de STORY dentro de los márgenes."""
    x, y, w, h = ST.area(doc, i)
    g = ST.gap(doc)
    _, cells = ST.LAYOUTS[n][which % len(ST.LAYOUTS[n])]
    for cx, cy, cw, ch in cells:
        FM.add_frame(doc, i, x + cx * w + (g / 2 if cx > 0 else 0), y + cy * h + (g / 2 if cy > 0 else 0),
                     cw * w - (g / 2 if cx > 0 else 0) - (g / 2 if cx + cw < .999 else 0),
                     ch * h - (g / 2 if cy > 0 else 0) - (g / 2 if cy + ch < .999 else 0))


def _new(name, preset, pages=1, **layout):
    kind = next(p[1] for p in FM.PRESETS if p[0] == preset)
    doc = FM.new_document(name, kind, preset_name=preset, pages=pages)
    doc["layout"].update(layout)
    FT.ensure_styles(doc)
    return doc


# ------------------------------------------------------------------ plantillas
def wedding_magazine(name="Revista de boda"):
    d = _new(name, "Revista A4", pages=4, columns=2)
    _bleed_frame(d, 0)
    _text(d, 0, "Ana & Luis", "titulo", .1, .68, .8, align="center", color="#FFFFFF", size=FT._pt(d, 54))
    _text(d, 0, "14 · septiembre · 2027", "subtitulo", .1, .8, .8, align="center", color="#FFFFFF")
    _text(d, 1, "El día", "titulo", .08, .07, .84)
    _story(d, 1, SAMPLE * 6, .08, .2, .84, .72)
    _frame(d, 2, .08, .06, .84, .62)
    _text(d, 2, "Pie de foto: quién, dónde y qué estaba pasando.", "pie", .08, .7, .84)
    _layout_frames(d, 3, 4)
    return d


def wedding_album(name="Álbum de boda"):
    d = _new(name, "Álbum 30×30 cm", pages=8)
    _text(d, 0, "Ana & Luis", "titulo", .1, .4, .8, align="center", size=FT._pt(d, 40))
    _text(d, 0, "14 · 09 · 2027", "subtitulo", .1, .54, .8, align="center")
    for i, (n, k) in enumerate(((1, 0), (2, 0), (3, 0), (1, 0), (4, 1), (2, 2), (3, 2)), start=1):
        _layout_frames(d, i, n, k)
    return d


def proposal(name="Propuesta para el cliente"):
    d = _new(name, "Presentación 16:9", pages=4)
    _frame(d, 0, 0, 0, .55, 1)
    _text(d, 0, "Fotografía de boda", "titulo", .6, .26, .35)
    _text(d, 0, "Propuesta para Ana y Luis", "subtitulo", .6, .6, .35)
    _text(d, 1, "Cómo trabajo", "titulo", .06, .1, .5)
    _story(d, 1, "Natural, sin posados largos y atento a lo que pasa. " * 4, .06, .28, .44, .6)
    _frame(d, 1, .56, .1, .38, .8)
    _text(d, 2, "Paquetes", "titulo", .06, .08, .88)
    for k, (title, txt) in enumerate((("Esencial", "Ceremonia y banquete\n300 fotos editadas\nGalería online"),
                                      ("Completo", "Todo el día\n600 fotos editadas\nÁlbum 30×30"),
                                      ("Premium", "Todo el día + preboda\n800 fotos editadas\nÁlbum y copias"))):
        x = .06 + k * .3
        _rect(d, 2, x, .28, .27, .6, fill="#F3F4F8", stroke="#00000000", radius=24)
        _text(d, 2, title, "subtitulo", x + .02, .32, .23, align="center")
        _text(d, 2, txt, "cuerpo", x + .02, .45, .23, align="center")
    _text(d, 3, "Hablemos", "titulo", .1, .38, .8, align="center")
    _text(d, 3, "correo@ejemplo.com · 600 000 000", "subtitulo", .1, .55, .8, align="center")
    return d


def trifold(name="Folleto tríptico"):
    d = _new(name, "Catálogo A4 horizontal", pages=2, columns=3)
    # cara exterior: solapa interior, contraportada, portada
    _text(d, 0, "Quiénes somos", "subtitulo", .04, .08, .27)
    _story(d, 0, "Un estudio pequeño que cuida cada sesión. " * 10, .04, .2, .27, .7)
    _text(d, 0, "Contacto", "subtitulo", .37, .7, .27, align="center")
    _frame(d, 0, .7, .08, .26, .55)
    _text(d, 0, "Tu estudio", "titulo", .7, .7, .26, align="center")
    # cara interior: tres paneles
    for k, t in enumerate(("Bodas", "Retratos", "Eventos")):
        x = .04 + k * .3333
        _frame(d, 1, x, .08, .26, .4)
        _text(d, 1, t, "subtitulo", x, .52, .26)
        _story(d, 1, "Cuenta aquí qué incluye y para quién es. " * 5, x, .6, .26, .3)
    return d


def moodboard(name="Moodboard"):
    d = _new(name, "Moodboard")
    _text(d, 0, "Moodboard", "titulo", .04, .05, .5)
    cells = ((.04, .18, .3, .5), (.36, .18, .2, .24), (.36, .44, .2, .24), (.58, .18, .38, .36),
             (.58, .56, .18, .34), (.78, .56, .18, .34), (.04, .7, .3, .2))
    for c in cells:
        _frame(d, 0, *c)
    w, h = FM.page_size(d, d["pages"][0])
    for k, col in enumerate(("#F5E6D3", "#C9A227", "#7A5C3E", "#2E3A2F", "#F50D8A")):
        FM.add_shape(d, 0, "ellipse", x=w * (.36 + k * .045), y=h * .72, w=w * .035, h=w * .035, fill=col,
                     stroke="#00000000")
    return d


def badges(name="Credenciales (combinar datos)"):
    """2 × 4 credenciales en A4: el diseño de una va en la primera celda; «Combinar datos» con 2 × 4 las repite."""
    d = _new(name, "Dossier A4", columns=1)
    d["layout"]["bleed"] = round(G.mm_to_px(3.0), 2)           # la hoja se corta: el sangrado de siempre
    x, y, w, h = ST.area(d, 0)
    cw, ch = w / 2, h / 4
    g = ST.gap(d) / 2
    FM.add_shape(d, 0, "rect", x=x + g, y=y + g, w=cw - 2 * g, h=ch - 2 * g, fill="#FFFFFF", stroke="#05070F",
                 stroke_w=2, radius=12)
    f = FM.add_frame(d, 0, x + g * 3, y + g * 3, ch * .55, ch - 6 * g, name="Foto")
    f["field"] = "Foto"
    for txt, st, fy in (("{{Nombre}}", "subtitulo", .2), ("{{Cargo}}", "cuerpo", .5)):
        el = FM.add_text(d, 0, txt, "body")
        el.update(x=x + g * 4 + ch * .55, y=y + ch * fy, w=cw - ch * .55 - g * 7)
        FT.set_para_style(d, el, st)
    return d


def diploma(name="Diploma (combinar datos)"):
    d = _new(name, "Catálogo A4 horizontal", columns=1)
    _rect(d, 0, .04, .06, .92, .88, fill="#00000000", stroke="#C9A227", stroke_w=6)
    _text(d, 0, "Diploma", "titulo", .1, .16, .8, align="center", color="#8F7316")   # oro que se lee en blanco
    _text(d, 0, "Se concede a", "cuerpo", .1, .34, .8, align="center")
    _text(d, 0, "{{Nombre}}", "titulo", .1, .42, .8, align="center")
    _text(d, 0, "por {{Motivo}}", "subtitulo", .1, .58, .8, align="center")
    for fx, who in ((.15, "Firma"), (.6, "Fecha: {{Fecha}}")):
        _rect(d, 0, fx, .8, .25, .002, fill="#05070F", stroke="#00000000")
        _text(d, 0, who, "pie", fx, .82, .25, align="center")
    return d


def menu(name="Menú de boda"):
    d = _new(name, "Fanzine A5", pages=1, columns=1, spreads=False)
    _text(d, 0, "Menú", "titulo", .1, .08, .8, align="center")
    _text(d, 0, "Ana & Luis · 14 de septiembre", "pie", .1, .2, .8, align="center")
    y = .3
    for sec, dish in (("Entrantes", "Crema de calabaza\nCroquetas caseras"), ("Principal", "Lubina al horno"),
                      ("Postre", "Tarta nupcial")):
        _text(d, 0, sec, "subtitulo", .1, y, .8, align="center")
        _text(d, 0, dish, "cuerpo", .1, y + .06, .8, align="center")
        y += .2
    return d


# ------------------------------------------------------------------ cartelería y rotulación
# Documentos de imprenta (`production.new_print_document`) a la medida del producto: lo grande va a escala 1:10.
# Los textos son de ejemplo y van a tamaño de lectura; «Distancia de lectura…» lo comprueba.

def _print_doc(name, product, view_m=None):
    import production as PR
    cat = PR.product(product)[0]
    doc = PR.new_print_document(product, name=name, scale=10.0 if cat == "Gran formato" else 1.0)
    if view_m:
        PR.spec(doc)["view_m"] = view_m
    FT.ensure_styles(doc)
    return doc


def event_poster(name="Cartel de evento 50×70"):
    d = _print_doc(name, "Póster 50×70", view_m=1.5)
    _bleed_frame(d, 0)
    band = _rect(d, 0, 0, .62, 1, .38, fill="#101018", opacity=0.85, name="Banda")
    _to_bleed(d, band)
    _text(d, 0, "NOMBRE DEL EVENTO", "titulo", .07, .66, .86, align="center", size=d["w"] * .07,
          color="#FFFFFF")
    _text(d, 0, "Sábado 14 de junio · 21:00", "subtitulo", .07, .8, .86, align="center", size=d["w"] * .045,
          color="#FFFFFF")
    _text(d, 0, "Lugar · entradas en tuweb.com", "cuerpo", .07, .89, .86, align="center", size=d["w"] * .04,
          color="#FFFFFF")
    return d


def banner(name="Lona 300×100"):
    d = _print_doc(name, "Lona PVC 300×100", view_m=8)
    _to_bleed(d, _rect(d, 0, 0, 0, 1, 1, fill="#F5F5F0", name="Fondo"))
    _frame(d, 0, .04, .12, .28, .76)
    _text(d, 0, "TU MARCA", "titulo", .36, .14, .6, size=d["h"] * .22)
    _text(d, 0, "Lo que ofreces, en una frase", "subtitulo", .36, .5, .6, size=d["h"] * .1)
    _text(d, 0, "tuweb.com · 600 000 000", "cuerpo", .36, .72, .6, size=d["h"] * .1)
    return d


def rollup(name="Roll-up 85×200"):
    d = _print_doc(name, "Roll-up 85×200", view_m=3)
    _to_bleed(d, _rect(d, 0, 0, 0, 1, 1, fill="#FFFFFF", name="Fondo"))
    _text(d, 0, "TU MARCA", "titulo", .08, .05, .84, align="center", size=d["w"] * .12)
    _frame(d, 0, .08, .2, .84, .42)
    _text(d, 0, "Tres razones para elegirte", "subtitulo", .08, .66, .84, align="center", size=d["w"] * .06)
    _text(d, 0, "tuweb.com", "cuerpo", .08, .8, .84, align="center", size=d["w"] * .055)
    # la parte de abajo la tapa la base del roll-up: sin nada importante
    _to_bleed(d, _rect(d, 0, 0, .92, 1, .08, fill="#E8E8EE", name="Zona de la base (no poner nada importante)"))
    return d


TEMPLATES = [
    ("revista_boda", "Revista de boda", GROUPS[0], "Portada a sangre, artículo en columnas, foto con pie y cuadrícula",
     wedding_magazine),
    ("album_boda", "Álbum de boda 30×30", GROUPS[0], "Portada y 7 páginas con marcos de 1 a 4 fotos", wedding_album),
    ("menu", "Menú de boda A5", GROUPS[0], "Título, platos por secciones", menu),
    ("propuesta", "Propuesta para el cliente", GROUPS[1], "Presentación 16:9: portada, cómo trabajas, paquetes y "
     "contacto", proposal),
    ("moodboard", "Moodboard", GROUPS[1], "Collage de referencias con paleta de color", moodboard),
    ("triptico", "Folleto tríptico A4", GROUPS[2], "Dos caras a tres paneles, con artículos y fotos", trifold),
    ("credenciales", "Credenciales 2×4", GROUPS[3], "Foto, {{Nombre}} y {{Cargo}}: combina con 2 × 4 por página",
     badges),
    ("diploma", "Diploma", GROUPS[3], "A4 horizontal con {{Nombre}}, {{Motivo}} y {{Fecha}}", diploma),
    ("cartel_evento", "Cartel de evento 50×70", GROUPS[4], "Foto a sangre, banda con el nombre, fecha y lugar; se "
     "mira a 1,5 m", event_poster),
    ("lona", "Lona 300×100", GROUPS[4], "Foto, marca, frase y contacto a tamaño de lectura a 8 m", banner),
    ("rollup", "Roll-up 85×200", GROUPS[4], "Marca arriba, foto, mensaje y la zona de la base marcada", rollup),
]


def create(tid: str, name: str = "") -> dict:
    t = next(t for t in TEMPLATES if t[0] == tid)
    doc = t[4](name or t[1])
    FT.apply_styles(doc)
    return doc
