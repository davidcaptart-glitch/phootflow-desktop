"""IMPRESIÓN 3D en el registro común (D-381). Lo que hacen está en `print3d/assist.py`; lo enlaza la ventana al crearse.

La IA lee las fichas y **propone** datos: los deja escritos sin guardar, con quién los dio, y los guarda la persona. Lo que no
sabe se queda en blanco. Imprimir, guardar archivos y quitar fichas son siempre un clic de la persona.
"""
from __future__ import annotations

from actions.registry import Action, register_all
from print3d import cards as K

E = "ws:print3d"
_WHO = ("me", "maker", "test")
_ID = {"type": "str", "required": True, "max_len": 40, "help": "id de la ficha"}
_BLANK = " Lo que no te conste, no lo pongas: se queda en blanco."


def _a(name: str, label: str, **kw) -> Action:
    return Action(f"print3d.{name}", E, label, **kw)


def _ai(name: str, label: str, doc: str, params: dict | None = None, effect: str = "none", **kw) -> Action:
    return _a(name, label, effect=effect, ai=True, ai_doc=doc, params=params or {}, palette=False, undo="history" if effect == "document" else "none", **kw)


def _numbers(ranges: dict, whole: tuple, words: dict) -> dict:
    return {k: {"type": "int" if k in whole else "number", "min": lo, "max": hi, "help": words[k]} for k, (lo, hi) in ranges.items()}


def _card(ranges: dict, whole: tuple, words: dict, who: tuple) -> dict:
    """Los datos de una ficha y, obligatorio, quién los dio."""
    return {"card": {"type": "str", "default": "", "max_len": 40, "help": "id de la ficha que se completa; vacío = una nueva"},
            "name": {"type": "str", "default": "", "max_len": 80, "help": "nombre de la ficha"},
            "kind": {"type": "choice", "choices": K.KINDS, "help": "resin = resina, filament = filamento"},
            **_numbers(ranges, whole, words),
            "who": {"type": "choice", "choices": who, "required": True, "help": "quién da estos datos: me = la persona, maker = el fabricante, test = una prueba suya"
                    + (", table = una tabla publicada" if "table" in who else "")},
            "source": {"type": "str", "default": "", "max_len": 300, "help": "la página https:// de donde salen; obligatoria si no los da la persona"}}


PRINTER = _card(K.PRINTER, ("px_x", "px_y"), {
    "x_mm": "ancho que imprime, en mm", "y_mm": "fondo que imprime, en mm", "z_mm": "alto que imprime, en mm", "margin_mm": "margen sin usar por los lados, en mm",
    "layer_mm": "altura de capa, en mm", "min_wall_mm": "pared mínima, en mm", "overhang_deg": "ángulo desde la vertical que aguanta sin soportes (filamento)",
    "nozzle_mm": "boquilla, en mm (filamento)", "lift_s": "segundos entre capa y capa, sin la luz (resina)", "px_x": "puntos de la pantalla a lo ancho (resina)",
    "px_y": "puntos de la pantalla a lo largo (resina)", "watts": "consumo, en vatios", "hour_price": "precio por hora que pone la persona, en euros",
    "kwh_price": "precio de la luz por kWh, en euros"}, _WHO)

PRINTERS = [
    _a("printer.open", "Mi impresora", kind="navigate", keywords="ficha maquina medidas resina filamento"),
    _ai("printer.list", "Ver mis impresoras", "Las fichas de impresora: id, nombre, tipo, si es la del trabajo y qué datos faltan.", result={"printers": "las fichas"}),
    _ai("printer.read", "Leer una impresora", "Los datos de una ficha de impresora, quién dio cada uno y lo que falta.", {"card": _ID}, result={"values": "los datos", "missing": "lo que falta"}),
    _ai("printer.known", "Impresoras con medidas de su fabricante", "Las pocas máquinas cuyas medidas ya se leyeron en la web de su fabricante, con el enlace. Si no está, pregunta a la persona o usa la web del fabricante.",
        result={"printers": "nombre, medidas y enlace"}),
    _ai("printer.propose", "Proponer datos de una impresora", "Escribe datos en la ficha sin guardarla: la persona los revisa y pulsa Guardar." + _BLANK, PRINTER, "view", result={"proposed": "lo escrito", "missing": "lo que falta"}),
    _ai("printer.use", "Usar una impresora en el trabajo", "Pone esa ficha de impresora en el trabajo abierto. Se deshace.", {"card": _ID}, "document"),
]

MATERIAL = _card(K.MATERIAL, ("bottom_layers",), {
    "density": "densidad, en g/cm³", "price": "lo que le costó a la persona, en euros", "min_wall_mm": "pared mínima, en mm", "exposure_s": "segundos de luz por capa (resina); dependen de la impresora",
    "bottom_exposure_s": "segundos de luz de las primeras capas (resina)", "bottom_layers": "cuántas primeras capas (resina)", "shrink_pct": "lo que encoge, en %"}, (*_WHO, "table"))
MATERIAL["per"] = {"type": "choice", "choices": ("kg", "l"), "help": "si el precio es por kilo o por litro"}

MATERIALS = [
    _a("material.open", "Mis materiales", kind="navigate", keywords="ficha resina filamento precio densidad"),
    _ai("material.list", "Ver mis materiales", "Las fichas de material: id, nombre, tipo, si es el del trabajo y qué datos faltan.", result={"materials": "las fichas"}),
    _ai("material.read", "Leer un material", "Los datos de una ficha de material, quién dio cada uno, lo que falta y lo que gasta la bandeja abierta.", {"card": _ID},
        result={"values": "los datos", "missing": "lo que falta", "this_tray": "gasto y coste calculados"}),
    _ai("material.starters", "Plásticos con su densidad", "Plásticos con la densidad de una tabla publicada, con su fuente. No traen precio ni límites.", result={"materials": "nombre, densidad y fuente"}),
    _ai("material.propose", "Proponer datos de un material", "Escribe datos en la ficha sin guardarla: la persona los revisa y pulsa Guardar." + _BLANK, MATERIAL, "view", result={"proposed": "lo escrito", "missing": "lo que falta"}),
    _ai("material.use", "Usar un material en el trabajo", "Pone ese material en el trabajo abierto; tiene que ser del tipo de la impresora. Se deshace.", {"card": _ID}, "document"),
]

_TRAY = {"type": "int", "min": 1, "max": 500, "required": True, "help": "número de la bandeja, desde 1"}
RESULTS = [
    _a("result.open", "Resultado", kind="navigate", keywords="capas coste tiempo bandeja"),
    _ai("result.read", "Leer el resultado de la bandeja", "Material, coste, tiempo, capas, lo que falta para calcular y lo que impide imprimir la bandeja abierta. Son cálculos sin soportes, "
        "no medidas. Con filamento, las horas solo las sabe el programa de la persona.", result={"calculated": "las cifras", "missing": "datos que faltan", "stops": "qué arreglar antes de imprimir"}),
    _ai("result.tray", "Ver otra bandeja", "Enseña en Resultado la bandeja con ese número.", {"tray": _TRAY}, "view"),
    _ai("result.layer", "Ver una capa", "Con resina, enseña lo que ilumina la pantalla en esa capa.", {"layer": {"type": "int", "min": 1, "max": 200000, "required": True, "help": "número de capa, desde 1"}}, "view",
        result={"layer": "la capa", "height_mm": "su altura"}),
    _ai("result.propose", "Escribir lo que dijo tu programa", "Con filamento, escribe en sus casillas las horas y los gramos que la persona ha leído en su programa. Nunca los calcules ni los supongas. Los guarda ella.",
        {"hours": {"type": "number", "min": 0, "max": 10000, "default": 0, "help": "horas que dice su programa"},
         "grams": {"type": "number", "min": 0, "max": 1000000, "default": 0, "help": "gramos que dice su programa"}}, "view", result={"proposed": "lo escrito"}),
    _a("result.save_layers", "Guardar las capas como imágenes…", effect="disk", keywords="zip png resina exportar"),
]

ACTIONS = PRINTERS + MATERIALS + RESULTS
AI_ACTIONS = [a for a in ACTIONS if a.ai]
register_all(ACTIONS)
