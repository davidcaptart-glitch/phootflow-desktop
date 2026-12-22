"""Acciones de Studio. Las funciones las pone `studio_actions.handlers(view)`; la ventana las enlaza e instala sus
teclas con `studio_actions.attach(view)` (Ctrl+K, recetas de Academy, «Hazlo por mí»).

Las teclas son las que tenía `StudioView` escritas a mano (`via="shortcut"`: las instala `AB.install_shortcuts`).
Intro y Esc del marco de recorte no están: solo valen con el marco a la vista y las enciende y apaga la ventana.
"""
from dataclasses import replace

from actions.registry import Action, register_all

E = "studio"


def _a(aid, name, keys=(), **kw):
    return Action("studio." + aid, E, name, keys=tuple(keys), **kw)


def _dev(aid, name, keys=(), **kw):
    """Cambia los ajustes de la foto y pasa por el historial (Ctrl+Z lo deshace)."""
    return _a(aid, name, keys, **{"effect": "document", "undo": "history", **kw})


UPRIGHT = (("level", "Perspectiva: nivel"), ("vertical", "Perspectiva: verticales"),
           ("full", "Perspectiva: completa"), ("off", "Perspectiva: quitar"))

ACTIONS = [
    # Archivo
    _a("file.export", "Exportar las fotos elegidas…", ("Ctrl+E",), effect="disk", keywords="guardar jpg"),
    _a("file.vectorize", "Versión ilustrada (vector)…", effect="disk", grant="ai.vectorization",
       keywords="ilustracion svg"),
    # Edición
    _dev("edit.undo", "Deshacer", ("Ctrl+Z",), undo="none", keywords="atras"),
    _dev("edit.redo", "Rehacer", ("Ctrl+Y",), undo="none"),
    _a("edit.copy_settings", "Copiar ajustes", ("Ctrl+Shift+C",), effect="none"),
    _dev("edit.paste_settings", "Pegar ajustes", ("Ctrl+Shift+V",), keywords="sincronizar aplicar"),
    _dev("edit.sync_selected", "Sincronizar las elegidas con esta", keywords="copiar ajustes varias"),
    # Foto
    _dev("photo.reset", "Restablecer los ajustes", keywords="borrar empezar"),
    _dev("photo.auto", "Ajuste automático", keywords="auto exposicion"),
    _a("photo.virtual_copy", "Crear copia virtual", ("Ctrl+'",), effect="disk", keywords="duplicar version"),
    _a("photo.snapshot", "Guardar una instantánea…", effect="disk", keywords="estado guardar version"),
    _a("photo.merge_hdr", "Combinar en HDR…", effect="disk", keywords="horquillado exposiciones unir fotos"),
    _a("photo.merge_pano", "Combinar en panorama…", effect="disk", keywords="panoramica unir coser fotos"),
    # Valorar
    _a("rate.pick", "Marcar como elegida", ("P",), effect="document", keywords="bandera"),
    _a("rate.reject", "Marcar como rechazada", ("X",), effect="document", keywords="bandera descartar"),
    _a("rate.unflag", "Quitar la bandera", ("U",), effect="document"),
    *[_a(f"rate.stars_{n}", f"{n} estrellas" if n != 1 else "1 estrella", (str(n),), effect="document",
         palette=n > 0, keywords="valorar") for n in range(6)],
    # Revelado
    _a("develop.crop", "Recortar y enderezar", ("R",), kind="toggle", keywords="marco girar"),
    _dev("develop.bw", "Blanco y negro", ("V",), kind="toggle", keywords="b/n monocromo"),
    _dev("develop.splash", "Color selectivo", ("C",), kind="toggle", keywords="un color b/n"),
    _dev("develop.straighten_auto", "Enderezar automáticamente", keywords="nivel horizonte"),
    *[_dev("geometry." + k, n, keywords="upright vertical arquitectura") for k, n in UPRIGHT],
    # Máscaras
    _a("mask.show", "Ver la zona de la máscara", ("O",), kind="toggle", keywords="superponer magenta"),
    _dev("mask.toggle", "Activar o desactivar la máscara", ("H",), kind="toggle"),
    # Vista
    _a("view.before", "Ver el antes", ("\\",), kind="toggle"),
    _a("view.split", "Antes / después", ("Y",), kind="toggle", keywords="comparar dividir"),
    _a("view.zoom_toggle", "Acercar al 100 % / encajar", ("Z",), keywords="zoom"),
    _a("view.survey", "Encuesta: las elegidas a la vez", ("N",), kind="toggle",
       keywords="comparar varias fotos elegir parecidas"),
    _a("view.softproof", "Prueba de color (ver como saldrá impresa)", kind="toggle",
       keywords="imprimir impresora perfil icc papel cmyk fuera de gama softproof"),
]

# Herramientas de la IA (D-164, primer lote de A1): ajustes de la foto que se deshacen con Ctrl+Z, lo que se ve y
# las marcas (valoración y bandera: sin Ctrl+Z propio, se preguntan). Fuera: deshacer y rehacer (lo hace el motor con
# su punto de control), copiar, pegar y sincronizar ajustes (portapapeles; sincronizar toca varias fotos), exportar,
# copias, instantáneas, HDR y panorama (disco y diálogos), recortar (marco con el ratón), color selectivo
# (cuentagotas) y la prueba de color (sin perfil abre un menú).
AI_TOOLS = (
    "studio.photo.auto", "studio.photo.reset", "studio.develop.bw", "studio.develop.straighten_auto",
    "studio.geometry.level", "studio.geometry.vertical", "studio.geometry.full", "studio.geometry.off",
    "studio.mask.toggle", "studio.mask.show",
    "studio.rate.pick", "studio.rate.reject", "studio.rate.unflag",
    "studio.rate.stars_0", "studio.rate.stars_1", "studio.rate.stars_2", "studio.rate.stars_3",
    "studio.rate.stars_4", "studio.rate.stars_5",
    "studio.view.before", "studio.view.split", "studio.view.zoom_toggle", "studio.view.survey",
)
ACTIONS = [replace(a, ai=True) if a.id in AI_TOOLS else a for a in ACTIONS]

# Herramientas para revelar con llamadas (D-249 a D-252; `studio_ai_core.py`): los mismos nombres, límites y unidades
# que los deslizadores (una prueba compara). Leer = effect none; cambiar = un paso con nombre de Ctrl+Z en cada foto que
# cambia, y el punto de control del entorno las cubre todas. Fuera: exportar, borrar, copias y «Mejorar con IA».
# Deslizadores: nombre y límites (sin ellos, de -100 a 100). Son los de `studio_ai_core` (= `studio_engine.PANELS` y
# `masks.ADJ`; lo comprueba tests/test_studio_ai_view.py), escritos aquí para que leer la lista de acciones no cargue el
# motor de imagen: el puente de agentes la pide nada más conectar.
LIGHT = {
    "exposure": ("Exposición", -5, 5), "contrast": ("Contraste",), "highlights": ("Altas luces",),
    "shadows": ("Sombras",), "whites": ("Blancos",), "blacks": ("Negros",),
}
COLOR = {
    "temp": ("Temperatura",), "tint": ("Matiz",), "vibrance": ("Intensidad",), "saturation": ("Saturación",),
}
PRESENCE = {
    "texture": ("Textura",), "clarity": ("Claridad",), "dehaze": ("Eliminar neblina",),
}
TONE_CURVE = {
    "curve_highlights": ("Iluminaciones",), "curve_lights": ("Claros",), "curve_darks": ("Oscuros",),
    "curve_shadows": ("Sombras",),
}
GRADE = {
    "grade_sh_hue": ("Sombras · tono", 0, 360), "grade_sh_sat": ("Sombras · saturación", 0, 100),
    "grade_mid_hue": ("Medios · tono", 0, 360), "grade_mid_sat": ("Medios · saturación", 0, 100),
    "grade_hi_hue": ("Luces · tono", 0, 360), "grade_hi_sat": ("Luces · saturación", 0, 100),
    "grade_blend": ("Fusión", 0, 100), "grade_balance": ("Equilibrio",),
}
CALIBRATION = {
    "cal_shadow_tint": ("Sombras · matiz",), "cal_red_hue": ("Rojo primario · tono",),
    "cal_red_sat": ("Rojo primario · saturación",), "cal_green_hue": ("Verde primario · tono",),
    "cal_green_sat": ("Verde primario · saturación",), "cal_blue_hue": ("Azul primario · tono",),
    "cal_blue_sat": ("Azul primario · saturación",),
}
DETAIL = {
    "sharpen": ("Nitidez", 0, 150), "sharpen_radius": ("Radio", 0.5, 3), "sharpen_detail": ("Detalle", 0, 100),
    "sharpen_mask": ("Máscara", 0, 100), "nr_luma": ("Reducción de ruido", 0, 100),
    "nr_color": ("Ruido de color", 0, 100),
}
EFFECTS = {
    "vignette": ("Viñeta",), "grain": ("Grano", 0, 100),
}
GEOMETRY = {
    "angle": ("Enderezar", -45, 45), "persp_v": ("Vertical",), "persp_h": ("Horizontal",),
    "lens_dist": ("Distorsión",), "persp_aspect": ("Aspecto",), "persp_scale": ("Escala", 50, 150),
    "persp_x": ("Desplazamiento X",), "persp_y": ("Desplazamiento Y",),
}
MASK_ADJ = {
    "exposure": ("Exposición", -3, 3), "contrast": ("Contraste",), "highlights": ("Altas luces",),
    "shadows": ("Sombras",), "temp": ("Temperatura",), "tint": ("Matiz",), "saturation": ("Saturación",),
    "clarity": ("Claridad",), "sharpness": ("Nitidez",),
}
BANDS = ("red", "orange", "yellow", "green", "aqua", "blue", "purple", "magenta")
CHANNELS = ("all", "red", "green", "blue")
RATIOS = ("Original", "Libre", "1:1", "4:5", "3:2", "4:3", "16:9", "5:7")
GEO_MODES = ("straighten", "horizon", "level", "vertical", "full", "off")
BW_STYLES = ("Editorial", "Alto contraste", "Suave mate", "Película clásica", "Filtro rojo", "Filtro verde",
             "Clave alta", "Noir", "Selenio", "Sepia")
MASK_KINDS = ("subject", "background", "sky", "face", "skin", "hair", "clothes")
GROUPS_DEFAULT = "light, color, detail, effects, profile"

DEVELOP_AI = False    # se abren a la IA (ai=True) cuando tests/test_ai_tools_views.py las liste (sesión de IA)
_PHOTO = {"photo": {"type": "str", "max_len": 260, "help": "id de la foto (studio.photos.list); sin él, la abierta"}}
_REL = {"relative": {"type": "bool", "default": False, "help": "sumar a los valores de ahora en vez de ponerlos"}}
_ANS = {"photo": "id de la foto", "changed": "si ha cambiado algo", "step": "nombre del paso en el historial"}
_SEARCH = {"search": {"type": "str", "max_len": 80, "help": "solo los que lleven este texto"}}


def _read(aid, name, doc, params=None, result=None):
    return _a(aid, name, effect="none", palette=False, ai=DEVELOP_AI, ai_doc=doc, params=params or {},
              result=result or {}, keywords="ia herramienta leer")


def _edit(aid, name, doc, params=None, result=None, photo=True):
    return _dev(aid, name, palette=False, ai=DEVELOP_AI, ai_doc=doc, params={**(params or {}), **(_PHOTO if photo else {})},
                result={**_ANS, **(result or {})} if photo else result, keywords="ia herramienta")


def _num(spec, help_=""):
    label, lo, hi = (*spec, -100, 100)[:3]
    return {"type": "number", "label": label, "min": lo, "max": hi, **({"help": help_} if help_ else {})}


def _sliders(keys, relative=True, **helps):
    return {**{k: _num(c, helps.get(k, "")) for k, c in keys.items()}, **(_REL if relative else {})}


def _choice(values, **kw):
    return {"type": "choice", "choices": list(values), **kw}


_SET = {"set": "lo que se ha puesto"}
_MASK_ADJ = {**{k: _num(c) for k, c in MASK_ADJ.items()},
             "amount": {"type": "number", "min": 0, "max": 100, "help": "fuerza de toda la máscara"},
             "invert": {"type": "bool", "help": "coger lo de fuera"}}
_INDEX = {"index": {"type": "int", "required": True, "min": 0, "max": 99, "help": "su número (studio.photo.read)"}}
_LIST = {"photos": {"type": "str", "required": True, "max_len": 8000, "help": "ids separados por «;», o «all»"},
         "source": {"type": "str", "max_len": 260, "help": "la foto de la que se parte; sin ella, la abierta"}}
_MANY = {"source": "", "changed": "cuántas han cambiado", "photos": "[{photo, changed…}]"}

DEVELOP = [
    # leer
    _read("photos.list", "Leer las fotos de la carpeta", "Las fotos abiertas en Studio con su id, cuál está a la vista, "
          "si tienen ajustes, estrellas y bandera.", {}, {"photos": "[{id, open, edited, rating, flag}]"}),
    _read("photo.read", "Leer los ajustes de una foto", "Los ajustes de la foto: deslizadores fuera de su neutro, "
          "curvas, B/N, LUT, recorte, máscaras y tamaño.", _PHOTO, {"settings": "lo que no sale está en su neutro"}),
    _read("photo.measure", "Medir una foto", "Medidas de la foto tal como queda, sin verla: luz por zonas y en cuadrícula "
          "3x3, quemado y empastado (%), dominante con la temperatura y el matiz que la quitan y su confianza, giro que "
          "falta, ruido, nitidez, tamaño y cómo se ve la piel.", _PHOTO, {"measures": "size, tone, color, tilt, noise, "
                                                                                  "sharpness, faces, iso"}),
    _read("photo.check", "Comprobar qué ha empeorado", "Compara la foto de ahora con la foto sin revelar o con la de hace "
          "unos pasos y dice qué ha empeorado: luces, sombras, color, piel, ruido, giro, bordes, tamaño.",
          {**_PHOTO, "steps": {"type": "int", "min": 0, "max": 100, "default": 0,
                               "help": "comparar con hace estos pasos; 0 = la foto sin revelar"}},
          {"worse": "si hay algo que arreglar", "issues": "[{rule, severity error|warn|info, text, before, after}]"}),
    _read("presets.list", "Leer los presets", "Los nombres de los presets que hay: los tuyos y los incluidos.", _SEARCH,
          {"presets": "nombres"}),
    _read("luts.list", "Leer los LUT", "Los nombres de los LUT que hay.", _SEARCH, {"luts": "nombres"}),
    # deslizadores
    _edit("light.set", "Cambiar la luz", "Exposición (en pasos EV), contraste, altas luces, sombras, blancos y negros. Solo "
          "cambia lo que se dé.", _sliders(LIGHT, exposure="en pasos (EV)"), _SET),
    _edit("color.set", "Cambiar el color y el balance", "Temperatura (+ más cálida), matiz (+ más magenta), intensidad y "
          "saturación.", _sliders(COLOR, temp="+ más cálida", tint="+ más magenta",
                                  vibrance="satura sobre todo lo apagado"), _SET),
    _edit("presence.set", "Cambiar la presencia", "Textura, claridad y eliminar neblina.", _sliders(PRESENCE), _SET),
    _edit("curve.tone", "Cambiar la curva tonal", "La curva por zonas: iluminaciones, claros, oscuros y sombras.",
          _sliders(TONE_CURVE), _SET),
    _edit("curve.set", "Dibujar una curva de puntos", "Curva de puntos de toda la foto o de un canal: «entrada:salida» de 0 "
          "a 100 separados por comas, p. ej. «0:0, 25:20, 75:82, 100:100». Vacía = la recta.",
          {"points": {"type": "str", "max_len": 300, "default": ""},
           "channel": _choice(CHANNELS, default="all")}, {"points": "como queda"}),
    _edit("color.hsl", "Cambiar un color (HSL)", "Tono, saturación y luminancia de un color de la foto.",
          {"band": _choice(BANDS, required=True), **{k: {"type": "number", "min": -100, "max": 100}
                                                         for k in ("hue", "saturation", "luminance")}, **_REL}, _SET),
    _edit("color.grade", "Cambiar la gradación de color", "Color de las sombras (sh), los medios (mid) y las luces (hi): "
          "tono en grados y saturación; fusión y equilibrio.", _sliders(GRADE, False), _SET),
    _edit("color.calibrate", "Cambiar la calibración de cámara", "Tono y saturación de los primarios de la cámara y matiz "
          "de las sombras.", _sliders(CALIBRATION), _SET),
    _edit("detail.set", "Cambiar el detalle", "Nitidez (cantidad, radio, detalle, máscara) y reducción de ruido de luz y de "
          "color.", _sliders(DETAIL, False), _SET),
    _edit("effects.set", "Cambiar viñeta y grano", "Viñeta (− oscurece las esquinas) y grano.",
          _sliders(EFFECTS, False), _SET),
    # encuadre
    _edit("crop.set", "Recortar", "El marco más grande de esa proporción (÷ zoom) centrado donde se diga, o a mano con box "
          "sobre la foto ya girada. La foto original no cambia.",
          {"ratio": _choice(RATIOS, default="Original"),
           "orientation": _choice(("auto", "horizontal", "vertical"), default="auto"),
           "center_x": {"type": "number", "min": 0, "max": 1, "default": 0.5, "help": "0 izquierda, 1 derecha"},
           "center_y": {"type": "number", "min": 0, "max": 1, "default": 0.5, "help": "0 arriba, 1 abajo"},
           "zoom": {"type": "number", "min": 1, "max": 10, "default": 1},
           "box": {"type": "str", "max_len": 80, "default": "", "help": "izquierda, arriba, derecha, abajo; de 0 a 1"}},
          {"crop": "el recorte", "output_width": "", "output_height": ""}),
    _edit("crop.reset", "Quitar el recorte", "La foto vuelve a verse entera."),
    _edit("geometry.set", "Cambiar el giro y la perspectiva", "Giro en grados (+ en contra de las agujas del reloj), "
          "perspectiva vertical y horizontal, distorsión, aspecto, escala y desplazamiento.",
          _sliders(GEOMETRY, False, angle="grados, + en contra del reloj"), _SET),
    _edit("geometry.auto", "Enderezar o corregir la perspectiva", "Con las líneas de la foto: straighten (verticales), "
          "horizon (horizonte), level, vertical, full u off (quitar la perspectiva). Si no hay líneas claras no cambia "
          "nada y dice por qué.", {"mode": _choice(GEO_MODES, required=True)}, {**_SET, "why": "qué ha hecho"}),
    # estilo
    _edit("bw.set", "Poner o quitar el blanco y negro", "Blanco y negro con uno de los estilos de PhootFlow, o vuelta al "
          "color.", {"on": {"type": "bool", "default": True}, "style": _choice(BW_STYLES)}, {"bw": "", "bw_style": ""}),
    _edit("preset.apply", "Aplicar un preset", "Un preset por su nombre (studio.presets.list). No toca la exposición, el "
          "recorte ni las estrellas; sus máscaras se añaden.",
          {"name": {"type": "str", "required": True, "max_len": 120}}, {"preset": "el aplicado"}),
    _edit("lut.set", "Poner un LUT", "Un LUT por su nombre (studio.luts.list) y su intensidad; none lo quita.",
          {"name": {"type": "str", "max_len": 160, "default": ""}, "strength": {"type": "number", "min": 0, "max": 100}},
          {"lut": "", "strength": ""}),
    # máscaras
    _edit("mask.add", "Ajustar solo una zona", "Crea una máscara del sujeto, el fondo, el cielo, la cara, la piel, el pelo o "
          "la ropa con sus ajustes. Si no se encuentra en la foto, no la crea.",
          {"target": _choice(MASK_KINDS, required=True), **_MASK_ADJ},
          {"mask": "índice y ajustes", "area": "% de la foto que coge"}),
    _edit("mask.set", "Cambiar una máscara", "Los ajustes, la fuerza o el encendido de una máscara de la foto.",
          {**_INDEX, **_MASK_ADJ, "on": {"type": "bool", "help": "encenderla o apagarla"}, **_REL}, {"mask": ""}),
    _edit("mask.remove", "Quitar una máscara", "Quita una máscara de la foto por su número.", _INDEX,
          {"removed": "", "masks": "cuántas quedan"}),
    # varias fotos
    _edit("photos.apply", "Aplicar los ajustes a otras fotos", "Copia grupos de ajustes de una foto a una lista: light, "
          "exposure, color, detail, effects, profile (LUT y B/N), splash, masks, lens, geometry (recorte y giro).",
          {**_LIST, "groups": {"type": "str", "max_len": 200, "default": GROUPS_DEFAULT}}, _MANY, photo=False),
    _edit("photos.match", "Dejar parecidas varias fotos", "Mueve la exposición, la temperatura y el matiz de cada foto de la "
          "lista para que se parezcan a la de partida. No toca nada más.",
          {**_LIST, "light": {"type": "bool", "default": True}, "color": {"type": "bool", "default": True}},
          {**_MANY, "limited": "lo que se ha quedado en el tope"}, photo=False),
]
ACTIONS += DEVELOP

register_all(ACTIONS)
