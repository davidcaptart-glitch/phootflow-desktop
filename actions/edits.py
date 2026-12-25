"""Acciones de Edits. Las funciones las pone `edits_actions.handlers(view)`; la ventana las enlaza e instala sus teclas
con `edits_actions.attach(view)` (Ctrl+K, recetas de Academy, «Hazlo por mí», ayuda «?» de atajos).

Las teclas son las que tenía `EditsView` escritas a mano. `via="shortcut"`: las instala `AB.install_shortcuts`.
Las de solo menú (sin teclas) salen en Ctrl+K. «Mostrar u ocultar las fotos» (Ctrl+Alt+1) la instala la distribución
de la sesión de diseño (`edits_layout`): `via="host"`.
"""
from actions.registry import Action, register_all

E = "edits"


def _a(aid, name, keys=(), **kw):
    return Action("edits." + aid, E, name, keys=tuple(keys), **kw)


def _doc(aid, name, keys=(), **kw):
    """Cambia el retoque de la foto y pasa por el historial (Ctrl+Z lo deshace)."""
    return _a(aid, name, keys, **{"effect": "document", "undo": "history", **kw})


def _gesture(aid, text, name):
    return _a("gesture." + aid, name, (text,), kind="gesture", effect="none", palette=False)


# herramientas: (clave de edits.TOOLS, nombre, teclas, palabras). Mismo orden y teclas que edits.TOOLS (lo comprueba
# tests/test_edits_actions.py)
TOOLS = (
    ("move", "Mover", ("V",), "desplazar arrastrar"),
    ("marquee", "Marco rectangular o elíptico", ("M",), "seleccion rectangulo elipse"),
    ("lasso", "Lazo", ("L",), "seleccion mano alzada"),
    ("subject", "Selección de sujeto", ("W",), "seleccion persona ia"),
    ("wand", "Varita mágica", ("Shift+W",), "seleccion color"),
    ("eyedrop", "Cuentagotas", ("I",), "color tomar"),
    ("patch", "Parche", ("Shift+J",), "tapar retoque"),
    ("bucket", "Bote de pintura", ("Shift+G",), "rellenar color"),
    ("heal", "Pincel corrector puntual", ("J",), "granos manchas brillos retoque"),
    ("skin", "Pincel de máscara", ("Shift+B",), "mascara pintar piel"),
    ("clone", "Tampón de clonar", ("S",), "copiar clonar"),
    ("fill", "Relleno según contenido con IA", ("G",), "borrar quitar objetos personas cables"),
    ("brush", "Pincel", ("B",), "pintar tableta"),
    ("eraser", "Borrador", ("E",), "borrar pintura"),
    ("light", "Sobreexponer / subexponer", ("O",), "dodge burn aclarar oscurecer ojeras dientes"),
    ("liquify", "Licuar", ("Shift+Ctrl+X",), "empujar inflar encoger"),
    ("type", "Texto horizontal", ("T",), "escribir letra"),
    ("hand", "Mano", ("H",), "desplazar vista"),
    ("zoom", "Zoom", (), "acercar alejar"),
)

# capas nuevas sin diálogo: (tipo de EE.KINDS, nombre)
NEW_LAYERS = (
    ("retouch", "Capa de retoque (corrector, tampón, relleno)"), ("skin", "Suavizar piel"),
    ("light", "Luces y sombras (sobreexponer / subexponer)"), ("portrait", "Retrato automático (ojos, dientes, labios)"),
    ("liquify", "Licuar"), ("background", "Fondo: desenfocar o cambiar"), ("text", "Capa de texto"),
    ("logo", "Logo"), ("rays", "Rayos de luz"), ("particles", "Partículas (nieve, confeti, bokeh…)"),
    ("artistic", "Filtro artístico (acuarela, óleo, cómic…)"), ("speed", "Velocidad (barrido)"),
)

ACTIONS = [
    # Archivo
    _a("file.new_canvas", "Nuevo lienzo en blanco…", ("Ctrl+N",), effect="none", keywords="crear documento"),
    _a("file.open_psd", "Abrir un PSD de Photoshop…", effect="none", keywords="psb photoshop importar capas"),
    _a("file.save_psd", "Guardar como PSD con capas…", effect="disk", keywords="psb photoshop exportar capas"),
    _a("file.export", "Exportar esta foto", ("Ctrl+E",), effect="disk", keywords="guardar jpg png"),
    _a("file.export_selected", "Exportar las seleccionadas", effect="disk"),
    _doc("file.place_image", "Colocar imagen…", keywords="fotomontaje importar capa imagen"),
    _a("file.reset_photo", "Descartar el retoque de esta foto…", effect="destructive", keywords="borrar empezar"),
    # Edición
    _doc("edit.undo", "Deshacer", ("Ctrl+Z",), undo="none", keywords="atras"),
    _doc("edit.redo", "Rehacer", ("Ctrl+Y", "Ctrl+Shift+Z"), undo="none"),
    _doc("edit.transform", "Transformación libre", ("Ctrl+T",), keywords="escalar girar deformar"),
    _doc("edit.reset_transform", "Quitar la transformación"),
    _doc("edit.fill", "Rellenar la selección según contenido", ("Shift+Delete", "Shift+Backspace"),
         keywords="borrar quitar ia"),
    _doc("edit.delete", "Borrar la selección o la capa", ("Delete",), palette=False),
    _doc("edit.remove_click", "Quitar con un clic…", keywords="borrar eliminar objeto persona ia lama limpiar"),
    _doc("edit.remove_background", "Quitar fondo (recortar a PNG)", keywords="recortar transparente"),
    # Capas
    _doc("layer.duplicate", "Duplicar capa", ("Ctrl+J",)),
    _doc("layer.group", "Agrupar capas", ("Ctrl+G",)),
    _doc("layer.ungroup", "Desagrupar", ("Ctrl+Shift+G",)),
    _doc("layer.delete", "Eliminar capa", keywords="borrar quitar"),
    _doc("layer.place_vector", "Colocar un dibujo de VECTOR o SVG…", keywords="pfvector svg logo ilustracion enlazado"),
    _a("layer.edit_in_vector", "Editar el dibujo en VECTOR", effect="none", keywords="pfvector enlazado"),
    _doc("layer.smart_update", "Actualizar objetos inteligentes", keywords="enlace original imagen cambiada"),
    _a("layer.save_preset", "Guardar ajustes de capa…", effect="disk", keywords="reutilizar preset conjunto"),
    _doc("layer.apply_preset", "Aplicar ajustes guardados…", keywords="reutilizar preset conjunto"),
    _a("layer.apply_preset_photos", "Aplicar ajustes guardados a las fotos elegidas…", effect="disk",
       keywords="reutilizar preset otras fotos lote"),
    _doc("layer.up", "Traer adelante", ("Ctrl+]",), keywords="orden subir"),
    _doc("layer.down", "Enviar atrás", ("Ctrl+[",), keywords="orden bajar"),
    _doc("layer.clip", "Crear o soltar máscara de recorte", ("Ctrl+Alt+G",), keywords="recortar a la de debajo"),
    _doc("layer.mask_from_selection", "Máscara de capa: de la selección"),
    _doc("layer.mask_invert", "Máscara de capa: invertir"),
    _doc("layer.mask_delete", "Máscara de capa: eliminar"),
    _doc("layer.paint", "Nueva capa de pintura (pincel)"),
    _doc("layer.enhance", "Nueva capa: Mejorar con IA (enfocar, ruido, caras)", keywords="ia enfocar"),
    _doc("layer.double_exposure", "Doble exposición…"),
    _doc("layer.vectorize", "Convertir en vector (ilustración)…", grant="ai.vectorization"),
    *[_doc("layer.new." + k, "Nueva capa: " + n) for k, n in NEW_LAYERS],
    # Selección
    _a("select.all", "Seleccionar todo", ("Ctrl+A",)),
    _a("select.none", "Deseleccionar", ("Ctrl+D", "Escape")),
    _a("select.invert", "Invertir la selección", ("Ctrl+Shift+I",)),
    _a("select.feather", "Calar la selección…", ("Shift+F6",), keywords="suavizar borde"),
    _a("select.subject", "Seleccionar el sujeto", keywords="persona ia"),
    # Filtros de retrato
    _doc("filter.portrait_one_click", "Retoque de retrato en un clic", keywords="piel ojos dientes automatico"),
    _doc("filter.auto_blemishes", "Quitar imperfecciones (automático)", keywords="granos manchas"),
    # Color
    _a("color.swap", "Intercambiar colores frontal y de fondo", ("X",)),
    _a("color.reset", "Restablecer colores (negro y blanco)", ("D",)),
    # Pincel
    _a("brush.smaller", "Pincel más pequeño", ("[",), repeat=True, palette=False),
    _a("brush.larger", "Pincel más grande", ("]",), repeat=True, palette=False),
    # Vista
    _a("view.before", "Ver el antes", ("\\",), kind="toggle"),
    _a("view.split", "Antes / después", ("Y",), kind="toggle", keywords="comparar dividir"),
    _a("view.fit", "Encajar en pantalla", ("Ctrl+0",)),
    _a("view.actual", "Zoom al 100 %", ("Ctrl+1",)),
    _a("view.zoom_in", "Acercar", ("Ctrl++", "Ctrl+=")),
    _a("view.zoom_out", "Alejar", ("Ctrl+-",)),
    _a("view.zoom_toggle", "Acercar donde está el ratón / encajar", ("Z",), palette=False),
    _a("view.toggle_left", "Mostrar u ocultar las fotos de la sesión", ("Ctrl+Alt+1",), via="host"),
    _a("help.shortcuts", "Atajos de teclado de Edits", effect="none"),
    # herramientas
    *[_a("tool." + k, n, keys, kind="tool", keywords="herramienta " + kw) for k, n, keys, kw in TOOLS],
    # gestos (solo ayuda)
    _gesture("pan", "Espacio + arrastrar", "Mano mientras se mantiene"),
    _gesture("wheel", "Rueda", "Zoom"),
    _gesture("pick_color", "Alt+clic (pincel)", "Tomar el color de la foto"),
    _gesture("clone_source", "Alt+clic (tampón)", "Elegir el origen del tampón"),
    _gesture("multi_layers", "Ctrl+clic en Capas", "Elegir varias capas"),
]

# Herramientas para retocar y montar con llamadas (D-249 a D-252; `edits_ai_core.py`): `edits.photo.read` lee,
# `edits.photo.check` comprueba y las demás cambian el documento de la foto abierta en **un paso** de Ctrl+Z. Sin exportar,
# borrar ni licuar. Los nombres y límites se escriben aquí (una prueba los compara con el motor) para que leer la lista de
# acciones no cargue OpenCV: el puente de agentes la pide nada más conectar.
CUTS = ("none", "color", "object", "person")
BLENDS = ("normal", "multiply", "screen", "overlay", "soft_light", "hard_light", "darken", "lighten",
          "color_dodge", "color_burn", "difference", "hue", "saturation", "color", "luminosity",
          "linear_dodge", "linear_burn", "vivid_light", "linear_light", "pin_light", "hard_mix", "exclusion", "subtract",
          "divide", "darker_color", "lighter_color")
ANCHORS = ("lt", "mt", "rt", "lm", "mm", "rm", "lb", "mb", "rb")
ZONES = ("all", "subject", "background", "face", "skin", "hair", "clothes", "beard", "lips", "teeth", "eyes",
         "iris", "brows", "rect", "ellipse")
ADJUSTS = ("brightness", "levels", "curves", "exposure", "vibrance", "hue_sat", "color_balance", "black_white",
           "invert", "solid", "photo_filter", "posterize", "threshold", "clarity", "dehaze", "grain", "relight",
           "look", "sharpen", "vignette", "hair")
LOOKS = ("neo_noir", "golden", "teal_orange", "pastel", "faded", "winter", "sunset", "bw_drama", "matte",
         "night")
CHANNELS = ("all", "red", "green", "blue")
TONES = ("shadows", "midtones", "highlights")
ADJ_RANGES = {
    "brightness": (-150, 150), "contrast": (-50, 100), "black": (0, 253), "gamma": (0.01, 9.99),
    "white": (2, 255), "exposure": (-5, 5), "offset": (-0.5, 0.5), "vibrance": (-100, 100),
    "saturation": (-100, 100), "hue": (-180, 180), "lightness": (-100, 100), "red": (-100, 100),
    "green": (-100, 100), "blue": (-100, 100), "density": (0, 100), "levels": (2, 255), "level": (1, 255),
    "amount": (-100, 200), "radius": (0.3, 120), "size": (0.4, 4), "rough": (0, 100), "x": (0, 1), "y": (0, 1),
    "intensity": (0, 200), "ambient": (-100, 100), "relief": (0, 100), "threshold": (0, 20),
    "midpoint": (0, 100), "roundness": (-100, 100), "feather": (0, 100), "smooth": (0, 100), "shine": (0, 100),
    "define": (0, 100),
}
SKIN_MAX, TEXTURE_MIN = 60, 40
LEVELS = ("natural", "editorial", "beauty", "off")
FACE_CAPS = {"teeth": 50, "eyes": 45, "whites": 40, "lips": 15, "even": 40, "sculpt": 45, "undereye": 45}
MODES = ("blur", "bw", "color", "studio", "transparent")
SUBJECTS = ("person", "object", "color")
BACKDROPS = ("gris_estudio", "blanco", "negro", "corporativo", "calido", "old_master")

RETOUCH_AI = True     # abiertas a la IA (ai=True); tests/test_ai_tools_views.py las cuenta


def _n(lo, hi, help_="", **kw):
    return {"type": "number", "min": lo, "max": hi, **({"help": help_} if help_ else {}), **kw}


def _s(help_="", n=200, **kw):
    return {"type": "str", "max_len": n, **({"help": help_} if help_ else {}), **kw}


def _c(values, **kw):
    return {"type": "choice", "choices": list(values), **kw}


def _b(help_="", **kw):
    return {"type": "bool", **({"help": help_} if help_ else {}), **kw}


_ID = {"id": _s("id de la capa (edits.photo.read)", 40, required=True)}
_ANS = {"photo": "nombre de la foto", "changed": "si ha cambiado algo", "step": "nombre del paso en el historial",
        "layer": "cómo queda la capa, con su id"}
_BOX = "izquierda, arriba, derecha, abajo; de 0 a 1 sobre la foto como se ve"
_COLOR = "color como «#1A2B3C»"
_ABOVE = {"above": _s("id de la capa que queda justo debajo; vacío = arriba del todo", 40, default="")}
_AREA = {"box": _s("con zone rect o ellipse: " + _BOX, 80, default=""), "invert": _b("todo menos eso", default=False),
         "edge": _n(0, 10, "borde suave, en % del lado largo", default=0)}
_ADJ = {**{k: _n(*v) for k, v in ADJ_RANGES.items()}, "color": _s(_COLOR, 7), "look": _c(LOOKS),
        "points": _s("curves: «entrada:salida» de 0 a 100, p. ej. «0:0, 25:20, 100:100»", 300, default=""),
        "channel": _c(CHANNELS, default="all"), "tone": _c(TONES, default="midtones", help="color_balance: qué tonos")}


def _read(aid, name, doc, params=None, result=None):
    return _a(aid, name, effect="none", palette=False, ai=RETOUCH_AI, ai_doc=doc, params=params or {}, result=result or {},
              keywords="ia herramienta leer")


def _edit(aid, name, doc, params=None, result=None):
    return _doc(aid, name, palette=False, ai=RETOUCH_AI, ai_doc=doc, params=params or {}, result={**_ANS, **(result or {})},
                keywords="ia herramienta")


CALLS = [
    # leer y comprobar
    _read("photo.read", "Leer las capas de la foto", "La foto abierta en EDITS: tamaño y capas de abajo arriba con su id, "
          "valores, sitio y máscara.", {}, {"layers": "[{id, kind, name, opacity, blend, box…}]"}),
    _read("photo.measure", "Medir la foto con sus capas", "Medidas sin ver la foto: dónde hay caras y personas (no reconoce a "
          "nadie), sitios libres para un texto con el color que se lee, luz, color y qué pide retoque.", {},
          {"faces": "[{box, lightness…}]", "zones": "del más libre al menos", "retouch": "granos, ojeras, dientes",
           "models": "qué modelos locales hay", "skin_texture": "textura de piel que queda (1 = toda)"}),
    _read("photo.check", "Comprobar el montaje y el retoque", "Capas fuera de la foto o que tapan una cara, texto que no se lee, "
          "imágenes perdidas o agrandadas, retoque pasado (piel de plástico) y luces perdidas.", {},
          {"ok": "si no hay errores", "issues": "[{rule, severity error|warn|info, text, layer}]"}),
    _read("fonts.list", "Leer las fuentes", "Las fuentes que hay en el equipo.", {"search": _s("solo las que lleven esto", 80)},
          {"fonts": "nombres"}),
    _read("images.list", "Leer las imágenes de la carpeta", "Las imágenes de la carpeta de la foto que se pueden poner como "
          "capa.", {}, {"images": "«carpeta:<archivo>»"}),
    # montar
    _edit("image.add", "Poner una imagen encima", "Una imagen como capa, centrada en x, y. Se copia: su original no se toca. Las "
          "referencias «Solo referencia» no se pueden poner.",
          {"source": _s("«carpeta:<archivo>» o un id de LIBRARY", 260, required=True),
           "x": _n(-0.5, 1.5, "0 izquierda, 1 derecha", default=0.5), "y": _n(-0.5, 1.5, "0 arriba, 1 abajo", default=0.5),
           "width": _n(1, 150, "% del ancho de la foto", default=40), "angle": _n(-180, 180, "grados, + en contra del reloj",
                                                                                 default=0),
           "cut": _c(CUTS, default="none", help="quitarle el fondo"), "harmonize": _n(0, 100, "igualar su luz y color con la "
                                                                                     "foto", default=0), **_ABOVE}),
    _edit("image.set", "Cambiar una imagen", "Quitarle el fondo, igualarla con la foto o ponerle sombra.",
          {**_ID, "cut": _c(CUTS), "harmonize": _n(0, 100), "shadow": _n(0, 100, "opacidad; 0 la quita"),
           "shadow_size": _n(0, 8), "shadow_distance": _n(0, 10), "shadow_angle": _n(-180, 180)}),
    _edit("text.add", "Escribir un texto", "Un texto sobre la foto. Mira antes los sitios libres (edits.photo.measure) y "
          "después edits.photo.check.",
          {"text": _s("con saltos de línea si hacen falta", 500, required=True), "x": _n(0, 1, default=0.5),
           "y": _n(0, 1, default=0.9), "size": _n(0.5, 20, "% del alto de la foto", default=6),
           "font": _s("edits.fonts.list", 80, default="Arial"), "color": _s(_COLOR, 7, default="#ffffff"),
           "anchor": _c(ANCHORS, default="mm", help="qué punto del texto va en x, y: l/m/r + t/m/b"),
           "shadow": _b(default=True), "curve": _n(-100, 100, "en arco; 0 recto", default=0)}),
    _edit("text.set", "Cambiar un texto", "Lo que dice un texto, su tamaño, fuente, color, sombra o arco.",
          {**_ID, "text": _s("", 500), "size": _n(0.5, 20, "% del alto"), "font": _s("", 80), "color": _s(_COLOR, 7),
           "shadow": _b(), "curve": _n(-100, 100)}),
    _edit("layer.place", "Mover, agrandar o girar una capa", "El sitio de una imagen, un logo o un texto.",
          {**_ID, "x": _n(-0.5, 1.5), "y": _n(-0.5, 1.5), "width": _n(1, 150, "% del ancho (no en textos)"),
           "angle": _n(-180, 180), "flip": _b("espejo"), "anchor": _c(ANCHORS)}),
    _edit("layer.set", "Cambiar una capa", "Opacidad, fusión, nombre, y verla u ocultarla (ocultar es la forma de quitarla: "
          "aquí no se borra nada).", {**_ID, "opacity": _n(0, 100), "blend": _c(BLENDS), "visible": _b(), "name": _s("", 80)}),
    _edit("layer.order", "Ordenar una capa", "Sube o baja una capa. Los textos van siempre encima.",
          {**_ID, "to": _c(("up", "down", "top", "bottom"), required=True)}),
    _edit("layer.clip_to", "Recortar una capa a la de debajo", "Un ajuste o una imagen solo se ve donde está la imagen de "
          "debajo.", {**_ID, "on": _b(default=True)}),
    _edit("mask.set", "Poner una máscara", "La capa solo actúa en una zona: sujeto, fondo, piel, pelo, ropa… (modelos locales), "
          "un rectángulo o una elipse.", {**_ID, "zone": _c(ZONES, required=True), **_AREA}),
    _edit("mask.clear", "Quitar la máscara", "La capa vuelve a actuar en toda la foto.", _ID),
    _edit("adjust.add", "Añadir un ajuste", "Un ajuste de toda la foto o de una zona. Cada uno usa sus valores (exposure: "
          "exposure, offset, gamma; vibrance: vibrance, saturation; curves: points…); si se da uno que no es suyo, dice cuáles "
          "valen.", {"adjust": _c(ADJUSTS, required=True), "zone": _c(ZONES, default="all"), **_AREA, **_ABOVE, **_ADJ}),
    _edit("adjust.set", "Cambiar un ajuste", "Los valores de un ajuste ya puesto. Solo cambia lo que se dé.", {**_ID, **_ADJ}),
    # retocar
    _edit("retouch.portrait", "Retocar el retrato", "Retoque completo en un nivel: natural, editorial o beauty; off lo quita. Se "
          "puede volver a llamar para cambiarlo.", {"level": _c(LEVELS, default="natural"),
                                                    "blemishes": _b("quitar granos; sin él, lo del nivel")},
          {"skin_texture": "textura que queda", "limited": "si ha bajado la cantidad"}),
    _edit("retouch.skin", "Suavizar la piel", "Suaviza la piel conservando al menos el 65 % de su textura.",
          {"amount": _n(0, SKIN_MAX, default=30), "texture": _n(TEXTURE_MIN, 100, "textura fina que se devuelve", default=70)},
          {"skin_texture": "textura que queda", "limited": "si ha bajado la cantidad"}),
    _edit("retouch.face", "Retocar ojos, dientes y ojeras", "Solo luz y color en las caras: dientes, iris, blanco del ojo, "
          "labios, ojeras, tono de la piel y volumen. Ni formas ni colores nuevos.",
          {k: _n(0, v) for k, v in FACE_CAPS.items()}),
    _edit("retouch.blemishes", "Quitar imperfecciones de la piel", "Granos y rojeces pequeñas de las caras, con el corrector. "
          "Los lunares y las manchas grandes se dejan.", {},
          {"found": "cuántas"}),
    _edit("retouch.remove", "Quitar algo de la foto", "Quita un objeto (o una persona entera) por un punto o una caja y rellena "
          "el hueco en este equipo. Un punto no coge la sombra: con box, sí. Nunca una parte de una persona.",
          {"x": _n(0, 1), "y": _n(0, 1), "box": _s(_BOX, 80, default="")}, {"what": "qué era", "area": "% de la foto"}),
    _edit("retouch.background", "Cambiar el fondo", "Desenfocarlo, en B/N, de un color, de estudio o transparente.",
          {"mode": _c(MODES, default="blur"), "amount": _n(0, 100, "blur: cuánto", default=40),
           "color": _s("color: " + _COLOR, 7, default="#ffffff"), "backdrop": _c(BACKDROPS, default="gris_estudio", help="studio"),
           "shadow": _n(0, 100, "studio: sombra de contacto", default=40),
           "subject": _c(SUBJECTS, default="person", help="qué se queda; color = quitar un fondo liso")},
          {"subject": "% de la foto que se queda"}),
    _edit("retouch.light", "Iluminar la cara", "fill levanta el lado en sombra; rim simula una luz de contorno.",
          {"kind": _c(("fill", "rim"), default="fill"), "amount": _n(0, 70, default=40)},
          {"nature": "Ajuste fotográfico o Simulación"}),
]
ACTIONS += CALLS

register_all(ACTIONS)
