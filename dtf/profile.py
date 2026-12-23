"""Perfil DTF del taller (sin Qt): la sección `dtf` de un perfil de `production.Profiles`.

El taller (o quien imprime) decide los valores. Lo que no ha dicho se queda en **None** en el perfil y PhootFlow trabaja
con un «punto de partida» (`START`), que se enseña siempre como tal: no es una norma ni la recomendación de nadie.
`value` devuelve el valor y de dónde sale (`SHOP` o `STARTING`); `unknown` dice lo que falta por preguntar.
`verified` solo lo marca quien ha hecho la prueba con su impresora y su RIP: PhootFlow no afirma compatibilidad con
ninguno.

No hay otro almacén: es el mismo archivo JSON que edita FLOW (`flow\\fabricantes\\<id>.json`), con claves planas en
`dtf` salvo `white` (las de `dtf.white.DEFAULTS`, solo las dichas).
"""
from __future__ import annotations

import copy
import math

import production_core as PC
from dtf import sheet as DSH
from dtf import white as DW

SHOP, STARTING = "taller", "partida"
UNKNOWN_TEXT = "El taller no lo ha dicho"

# clave: (grupo, texto, mínimo, máximo, paso, decimales, sufijo, punto de partida o None, ayuda)
NUMBERS = {
    "roll_width_mm": ("film", "Ancho útil del film", 20, 3000, 10, 1, " mm", DSH.DEFAULT["width_mm"],
                      "Lo que imprime la máquina de lado a lado"),
    "max_length_mm": ("film", "Largo máximo de una plancha", 20, 100000, 100, 0, " mm",
                      DSH.DEFAULT["max_length_mm"], "Lo que admite el taller en un solo archivo"),
    "margin_mm": ("film", "Margen sin imprimir", 0, 100, 0.5, 1, " mm", DSH.DEFAULT["margin_mm"],
                  "En cada borde de la plancha"),
    "gap_mm": ("film", "Separación entre diseños", 0, 100, 0.5, 1, " mm", DSH.DEFAULT["gap_mm"],
               "Para poder cortar o pelar"),
    "price_per_m": ("film", "Precio del metro de film", 0, 10000, 0.5, 2, "", None,
                    "Con él, las planchas enseñan su coste"),
    "dpi": ("file", "Resolución de la plancha", 72, 1440, 10, 0, " ppp", 300, "La del archivo que se entrega"),
    "min_dpi": ("file", "Resolución mínima de una imagen", 36, 1440, 10, 0, " ppp", 150,
                "Por debajo, el preflight da error"),
    "max_side_px": ("file", "Lado máximo del archivo", 1000, 1000000, 1000, 0, " px", None,
                    "Si el RIP no abre archivos más largos"),
    "semi_lo": ("file", "Alfa que ya cuenta como nada", 0, 126, 1, 0, "", 8,
                "De 0 a 255. Hasta aquí se toma por transparente"),
    "semi_hi": ("file", "Alfa que ya cuenta como sólido", 129, 255, 1, 0, "", 247,
                "De 0 a 255. Entre los dos es semitransparencia"),
    "cut_offset_mm": ("cut", "Distancia del corte al dibujo", 0, 50, 0.5, 2, " mm", 2.0, "Hacia fuera"),
    "cut_min_line_mm": ("cut", "Trazo más fino que se corta bien", 0, 20, 0.1, 2, " mm", 1.0,
                        "Un saliente más fino se avisa"),
    "cut_min_gap_mm": ("cut", "Hueco más estrecho que se corta bien", 0, 20, 0.1, 2, " mm", 1.0,
                       "Una entrada más estrecha se avisa"),
}
WHITE_KEYS = ("alpha_threshold", "semi", "lpi", "angle", "choke_mm", "min_line_mm", "density")
TEXTS = {"printer": "Impresora", "rip": "RIP", "film": "Film y polvo", "requirements": "Lo que pide el taller"}
MIRROR = {"file": "El archivo ya va en espejo", "rip": "Lo hace el RIP: el archivo va del derecho"}
MASK = {"light": "Blanco = tinta blanca", "dark": "Negro = tinta blanca"}
CHOICES = {"mirror": ("file", "Espejo", MIRROR, "rip"), "mask": ("file", "Máscara de blanco", MASK, "light")}
GROUPS = {"film": "Film y precio", "file": "Archivo", "white": "Tinta blanca", "cut": "Corte"}


def _n(v):
    if isinstance(v, bool):
        return None
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def clean(d) -> dict:
    """La sección saneada: todas las claves, con None en lo que el taller no ha dicho. Conserva las desconocidas."""
    d = copy.deepcopy(d) if isinstance(d, dict) else {}
    for k, row in NUMBERS.items():
        v = _n(d.get(k))
        if v is not None:
            v = min(max(v, row[2]), row[3])
            v = round(v, row[5]) if row[5] else int(round(v))
        d[k] = v
    for k, (_, _, opts, _) in CHOICES.items():
        d[k] = d.get(k) if d.get(k) in opts else None
    for k in TEXTS:
        d[k] = str(d.get(k) or "")[:2000]
    d["verified"] = bool(d.get("verified", False))
    w = DW.clean(d.get("white"), partial=True)
    d["white"] = {k: w[k] for k in WHITE_KEYS if k in w}
    return d


def section(profile: dict | None) -> dict:
    return clean((profile or {}).get("dtf"))


def value(profile: dict | None, key: str) -> tuple:
    """(valor, `SHOP` | `STARTING`). El valor es None si no lo ha dicho nadie y no hay punto de partida (precio…)."""
    s = section(profile)
    if key in DW.DEFAULTS:
        return (s["white"][key], SHOP) if key in s["white"] else (DW.DEFAULTS[key], STARTING)
    if s[key] is not None:
        return s[key], SHOP
    if key in CHOICES:
        return CHOICES[key][3], STARTING
    if key == "dpi" and _n((profile or {}).get("rec_dpi")):         # los ppp generales del perfil de imprenta
        return int(profile["rec_dpi"]), STARTING
    if key == "min_dpi" and _n((profile or {}).get("min_dpi")):
        return int(profile["min_dpi"]), STARTING
    return NUMBERS[key][7], STARTING


def get(profile: dict | None, key: str):
    return value(profile, key)[0]


def label(key: str) -> str:
    if key in NUMBERS:
        return NUMBERS[key][1]
    if key in CHOICES:
        return CHOICES[key][1]
    return {"alpha_threshold": "Umbral de alfa del blanco", "semi": "Semitransparencias", "lpi": "Lineatura",
            "angle": "Ángulo de la trama", "choke_mm": "Encoger el blanco", "min_line_mm": "Trazos que no se encogen",
            "density": "Densidad del blanco"}[key]


def unknown(profile: dict | None) -> list[str]:
    """Claves que el taller no ha dicho."""
    s = section(profile)
    return [k for k in (*NUMBERS, *CHOICES) if s[k] is None] + [k for k in WHITE_KEYS if k not in s["white"]]


def verified(profile: dict | None) -> bool:
    return section(profile)["verified"]


def describe(profile: dict | None) -> str:
    """Una frase para la interfaz: cuánto ha dicho el taller y si está comprobado."""
    total = len(NUMBERS) + len(CHOICES) + len(WHITE_KEYS)
    said = total - len(unknown(profile))
    state = "Comprobado con una prueba del taller." if verified(profile) else \
        "Sin comprobar con una impresora y un RIP reales."
    if not said:
        return "El taller no ha dicho ningún valor de DTF: todo es punto de partida. " + state
    rest = "" if said == total else "; el resto es punto de partida"
    return f"El taller ha dicho {said} de {total} valores de DTF{rest}. " + state


# ------------------------------------------------------------------ para el resto del espacio
def dpi(profile: dict | None) -> float:
    return float(get(profile, "dpi"))


def semi(profile: dict | None) -> tuple[int, int]:
    return int(get(profile, "semi_lo")), int(get(profile, "semi_hi"))


def white(profile: dict | None) -> dict:
    """Lo que el taller ha dicho del blanco (solo eso): va debajo de los ajustes del trabajo."""
    return dict(section(profile)["white"])


def sheet(profile: dict | None) -> dict:
    """Ajustes de una plancha nueva: solo lo que ha dicho el taller."""
    s = section(profile)
    out = {"width_mm": s["roll_width_mm"], "max_length_mm": s["max_length_mm"], "margin_mm": s["margin_mm"],
           "gap_mm": s["gap_mm"]}
    return {k: v for k, v in out.items() if v is not None}


def for_issues(profile: dict | None) -> dict:
    """El perfil como lo lee `dtf.prep.issues`: ppp y umbrales ya resueltos."""
    return dict(profile or {}, min_dpi=get(profile, "min_dpi"), rec_dpi=get(profile, "dpi"), semi=semi(profile))


def conflicts(profile: dict | None) -> list[dict]:
    """Lo que no cuadra dentro del propio perfil (formato de production_core)."""
    out = []
    if get(profile, "min_dpi") > get(profile, "dpi"):
        out.append(PC.issue(PC.WARNING, "profile_dpi", "El perfil pide como mínimo más ppp de los que tiene la plancha.",
                            where="Perfil del taller", why="Todas las imágenes darían error.",
                            fix="Revisa los dos valores con el taller."))
    return out
