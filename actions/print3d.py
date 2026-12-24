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

# Las de los encargos (D-381): `print3d/ai_core.py` + `ai_system/print3d_host.py`, sobre un trabajo nuevo que la persona se queda o no.
_PIECE = {"type": "str", "required": True, "max_len": 40, "help": "id de la pieza (print3d.doc.read)"}
_COPIES = {"type": "int", "min": 1, "max": 500, "help": "cuántas copias"}
_HOLLOW = {"piece": _PIECE, "wall_mm": {"type": "number", "min": 0, "max": 50, "default": 0, "help": "pared que se deja, en mm; 0 = la mínima de su ficha, y 2 o más"},
           "hole_mm": {"type": "number", "min": 0, "max": 50, "default": 0, "help": "ancho de los agujeros de salida, en mm; 0 = 3"},
           "brace": {"type": "choice", "choices": ("none", "diagonal", "columns"), "default": "none", "help": "refuerzo por dentro"}}
_DONE = {"piece": "cómo queda"}


def _do(name: str, label: str, doc: str, params: dict | None = None, result: dict | None = None) -> Action:
    return _ai(name, label, doc, params, "document", result=result or _DONE)


ERRANDS = [
    _ai("doc.new", "Trabajo de impresión nuevo (IA)", "Crea el trabajo del encargo. Con printer y material pones sus fichas (print3d.printer.list, print3d.material.list); si la persona solo tiene una "
        "impresora, se pone sola.", {"name": {"type": "str", "default": "", "max_len": 80}, "printer": {"type": "str", "default": "", "max_len": 40, "help": "id de la ficha"},
                                     "material": {"type": "str", "default": "", "max_len": 40, "help": "id de la ficha"}}, "view", kind="navigate", result={"document": "como print3d.doc.read"}),
    _ai("doc.read", "Leer el trabajo", "Impresora, material, cada pieza (medidas, copias, postura, si va vaciada) y las bandejas.", result={"document": "el trabajo"}),
    _ai("doc.check", "Comprobar el trabajo", "Mira cada pieza y cada bandeja: malla abierta, paredes finas, zonas que empiezan en el aire, resina atrapada, si cabe, si se tocan y qué queda sin sitio. "
        "Los error hay que arreglarlos; los warn, arréglalos o cuéntaselos a la persona.", result={"issues": "los avisos, con la herramienta que los arregla", "not_checked": "lo que no se ha podido mirar y por qué"}),
    _ai("piece.sources", "Piezas que hay", "Las piezas de la persona que se pueden usar: de FORMS, de SCULPT y de otros trabajos de impresión. No se puede diseñar una pieza aquí.", result={"pieces": "id, nombre y de dónde"}),
    _do("piece.add", "Añadir una pieza", "Trae una copia de esa pieza al trabajo; la original no cambia.", {"source": {"type": "str", "required": True, "max_len": 40, "help": "id de print3d.piece.sources"},
                                                                                                     "copies": dict(_COPIES, default=1)}, {"ids": "las nuevas", "pieces": "cómo son"}),
    _do("piece.copies", "Cuántas copias", "Cambia cuántas copias se imprimen de esa pieza. Luego colócalas.", {"piece": _PIECE, "copies": dict(_COPIES, required=True)}),
    _do("piece.take_out", "Sacar una pieza del trabajo", "La quita de este trabajo; la original sigue donde estaba.", {"piece": _PIECE}, {"left": "las que quedan"}),
    _do("piece.repair", "Arreglar la malla", "Cierra la malla y pone las caras hacia fuera. one_skin = además, una sola piel de lo que se mete uno en otro: cambia algo la superficie. Quita el vaciado.",
        {"piece": _PIECE, "one_skin": {"type": "bool", "default": False}}, {"piece": "cómo queda", "notes": "lo que ha cambiado"}),
    _ai("piece.postures", "Posturas propuestas", "Prueba muchas posturas y propone la que pide menos soportes y la más rápida, con sus datos calculados.", {"piece": _PIECE}, result={"postures": "las propuestas"}),
    _do("piece.posture", "Ponerla en una postura", "Usa una de las propuestas de print3d.piece.postures. Si estaba vaciada, se quita el vaciado: la postura va antes que vaciar.",
        {"piece": _PIECE, "option": {"type": "int", "min": 1, "max": 3, "required": True, "help": "número de la propuesta"}}),
    _do("piece.spin", "Girarla sobre la cama", "La gira de pie sobre la cama, sin cambiar en qué cara se apoya.", {"piece": _PIECE, "degrees": {"type": "number", "min": -360, "max": 360, "required": True}}),
    _ai("piece.try_hollow", "Probar a vaciarla", "Con resina: cuánto se ahorra vaciándola y si toda la resina puede salir. No cambia nada.", _HOLLOW, result={"saved_cm3": "resina que se ahorra", "usable": "si se puede usar"}),
    _do("piece.hollow", "Vaciar la pieza", "Con resina: la deja hueca, con agujeros de salida. Si queda resina atrapada, no la usa.", _HOLLOW),
    _do("piece.solid", "Dejarla maciza", "Quita el vaciado.", {"piece": _PIECE}),
    _ai("piece.fills", "Paredes y rellenos", "Con filamento: cuánto plástico lleva con cada número de paredes y cada relleno.", {"piece": _PIECE}, result={"fills": "las combinaciones"}),
    _do("piece.fill", "Elegir paredes y relleno", "Con filamento: con qué paredes y relleno se calcula. La persona lo pone igual en su programa.",
        {"piece": _PIECE, "walls": {"type": "int", "min": 1, "max": 50, "required": True}, "infill_pct": {"type": "number", "min": 0, "max": 100, "required": True}}),
    _ai("tray.ways", "Formas de colocarlas", "Compara poner todas en la cama con aprovechar la altura: cuántas caben, bandejas y tiempo. No cambia nada.",
        {"tilt": {"type": "bool", "default": False, "help": "dejar que las gire para encajarlas"}}, result={"flat": "todas en la cama", "high": "aprovechando la altura"}),
    _do("tray.place", "Colocar las piezas", "Reparte todas las copias en una o más bandejas sin que se toquen. high = aprovechando la altura: pide soportes.",
        {"way": {"type": "choice", "choices": ("flat", "high"), "default": "flat"}, "gap_mm": {"type": "number", "min": -1, "max": 200, "default": -1, "help": "separación entre piezas; -1 = la que ya tiene"},
         "tilt": {"type": "bool", "default": False, "help": "dejar que las gire para encajarlas"}}, {"placed": "cómo queda"}),
    _do("tray.separate", "Apartar las que se tocan", "Mueve lo justo las piezas de esa bandeja que se tocan o van demasiado juntas.", {"tray": dict(_TRAY, required=False, default=1)}, {"without_room": "las que no caben ahí"}),
]

ACTIONS = PRINTERS + MATERIALS + RESULTS + ERRANDS
AI_ACTIONS = [a for a in ACTIONS if a.ai]
register_all(ACTIONS)
