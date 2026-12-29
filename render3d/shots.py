"""Tomas: la cámara con su objetivo, su encuadre y su tamaño de salida, guardadas en `doc["shots"]` (sin Qt).

Como una cámara de fotograma completo: 36 mm en el lado largo. `focal` en mm, `fstop` = diafragma (0 = todo enfocado),
`focus` = el punto enfocado en mm de la escena, o None = lo que mira la cámara. `region` = [x0, y0, x1, y1] en partes del
encuadre desde arriba a la izquierda: la única zona que se renderiza, o None = todo. La vista (`view`) es la de
`views.ViewCamera.state`, así que girar y desplazar funciona igual que en el visor.
"""
from __future__ import annotations

import copy
import math

import numpy as np

from render3d import exploded as EX
from render3d import plate as PL
from render3d import scene as SC
from render3d.views import ViewCamera

SENSOR = 36.0
COC = 0.03                                   # mm: lo que se puede desenfocar un punto sin que se note
FOCALS = (24, 35, 50, 85, 105, 135, 200)
FSTOPS = (0, 1.4, 2, 2.8, 4, 5.6, 8, 11, 16)
RATIOS = {"4:5": (4, 5), "1:1": (1, 1), "3:4": (3, 4), "2:3": (2, 3), "9:16": (9, 16), "4:3": (4, 3), "3:2": (3, 2), "16:9": (16, 9)}
MIN_PX, MAX_PX = 16, 8192
SHOT = {"name": "Toma", "view": {}, "focal": 85.0, "fstop": 0.0, "focus": None, "size": [3000, 3750], "auto": True,
        "exposure": 0.0, "tone": "neutral", "transparent": False, "region": None}
MIRROR_BLUR = 20.0                           # lo que se difumina el reflejo del suelo, en %
GLOW_RADIUS = 30.0                           # en milésimas del lado largo, como en `night_fx`
MIN_REGION = 0.01                            # por lado, en partes del encuadre


def _num(v, lo, hi, default):
    return min(hi, max(lo, float(v))) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else default


def clean(s: dict) -> dict:
    """Completa y dentro de sus límites; lo que no conoce se conserva. Con `auto` la exposición se mide sola y
    `exposure` (EV) se suma; `tone` = «neutral» (colores fieles) o «filmic»."""
    s = {**copy.deepcopy(SHOT), "id": SC.new_id(), **(s if isinstance(s, dict) else {})}
    s["name"] = str(s["name"] or "Toma")[:120]
    s["focal"], s["fstop"] = _num(s["focal"], 8, 1200, 85.0), _num(s["fstop"], 0, 64, 0.0)
    f, z = s["focus"], s["size"]
    s["focus"] = [float(v) for v in f] if isinstance(f, (list, tuple)) and len(f) == 3 and all(_num(v, -1e9, 1e9, None) is not None for v in f) else None
    z = z if isinstance(z, (list, tuple)) and len(z) == 2 else SHOT["size"]
    s["size"] = [int(_num(v, MIN_PX, MAX_PX, d)) for v, d in zip(z, SHOT["size"])]
    s["exposure"], s["auto"], s["transparent"] = _num(s["exposure"], -10, 10, 0.0), bool(s["auto"]), bool(s["transparent"])
    s["tone"] = "filmic" if s["tone"] == "filmic" else "neutral"
    s["view"] = s["view"] if isinstance(s["view"], dict) else {}
    s["region"] = region(s["region"])
    EX.clean(s)                                          # el despiece y el corte (`render3d.exploded`); sin ellos no se escribe nada
    PL.clean(s)                                          # tu foto detrás y la sombra suelta (`render3d.plate`); sin ellas no se escribe nada
    glow = _num(s.get("glow"), 0, 100, 0.0)              # el halo de lo que pasa del blanco (`still.Still.image`); sin él no se escribe nada
    if glow > 0:
        s["glow"], s["glow_radius"] = glow, _num(s.get("glow_radius"), 1, 200, GLOW_RADIUS)
    else:
        s.pop("glow", None)
        s.pop("glow_radius", None)
    mirror = _num(s.get("mirror"), 0, 100, 0.0)          # el reflejo en el suelo (`render3d.reflection`)
    if mirror > 0:
        s["mirror"], s["mirror_blur"] = mirror, _num(s.get("mirror_blur"), 0, 100, MIRROR_BLUR)
    else:
        s.pop("mirror", None)
        s.pop("mirror_blur", None)
    return s


def region(r) -> list[float] | None:
    """La zona ordenada y dentro del encuadre; None si no vale, es una raya o es el encuadre entero."""
    if not isinstance(r, (list, tuple)) or len(r) != 4 or any(_num(v, 0, 1, None) is None for v in r):
        return None
    (x0, x1), (y0, y1) = (sorted(_num(v, 0, 1, 0) for v in r[k::2]) for k in (0, 1))
    if x1 - x0 < MIN_REGION or y1 - y0 < MIN_REGION or (x0, y0, x1, y1) == (0, 0, 1, 1):
        return None
    return [x0, y0, x1, y1]


def region_px(r, w: int, h: int) -> tuple[int, int, int, int]:
    """(x, y, ancho, alto) de la zona en una imagen de w×h, en píxeles enteros. Sin zona, la imagen entera."""
    if not r:
        return 0, 0, int(w), int(h)
    x, y = min(int(w) - 1, round(r[0] * w)), min(int(h) - 1, round(r[1] * h))
    return x, y, max(1, min(int(w), round(r[2] * w)) - x), max(1, min(int(h), round(r[3] * h)) - y)


def fov(focal: float, size) -> float:
    """El ángulo vertical de ese objetivo con esa proporción, en grados."""
    w, h = size
    return math.degrees(2 * math.atan(SENSOR * min(1.0, h / w) / 2 / focal))


def new(sc: dict, name: str = "", size=None, focal: float = 85.0, view: dict | None = None, hidden=()) -> dict:
    """Una toma que encuadra toda la escena (sin el fondo), o desde la vista dada."""
    s = clean({"name": name or "Toma", "focal": focal, "size": size or SHOT["size"]})
    c = ViewCamera()
    c.restore(view)
    if not view:
        c.pitch = 10.0
    c.fov, c.ortho, c.view = fov(s["focal"], s["size"]), False, "persp"
    box = SC.bbox(sc, {n["id"] for n in SC.visible_nodes(sc, set(hidden)) if n.get("role") != "backdrop"})
    if not view and box is not None:
        c.fit(box, s["size"][0] / s["size"][1])
    s["view"] = c.state()
    return s


def add(doc: dict, shot: dict) -> str:
    names, base, n = {x.get("name") for x in doc["shots"]}, shot["name"], 2
    while shot["name"] in names:
        shot["name"] = f"{base} {n}"
        n += 1
    doc["shots"].append(shot)
    return shot["id"]


def get(doc: dict, sid: str) -> dict | None:
    return next((s for s in doc["shots"] if s["id"] == sid), None)


def camera(s: dict) -> ViewCamera:
    """La cámara de la toma, con el ángulo de su objetivo."""
    c = ViewCamera()
    c.restore(s["view"])
    if not c.ortho:
        c.fov = fov(s["focal"], s["size"])
    return c


def set_focal(s: dict, focal: float, keep: bool = True) -> None:
    """Cambia de objetivo. Con `keep`, la cámara se acerca o se aleja y lo que se mira queda del mismo tamaño."""
    c, s["focal"] = camera(s), _num(focal, 8, 1200, s["focal"])
    half = c.half
    c.fov = fov(s["focal"], s["size"])
    if keep:
        c.dist = half / math.tan(math.radians(c.fov) / 2)
    s["view"] = c.state()


def _seen(s: dict) -> list:
    """Desde dónde mira la toma, redondeado: para saber si alguien la ha movido."""
    c = camera(s)
    return [f"{v:.5g}" for v in (*c.eye(), *c.axes()[2], c.dist, s["focal"])]


def untouched(sc: dict, s: dict) -> bool:
    """¿Sigue como la puso el programa, encuadrando toda la escena `sc`? Entonces nadie la ha elegido y se puede volver a encuadrar."""
    was = s.get("fit")
    if not (isinstance(was, dict) and was.get("view") == _seen(s)):
        return _seen(s) == _seen(new(sc, "", s["size"], s["focal"], hidden=s.get("hidden") or ()))
    t = new(sc, "", was["size"], s["focal"], hidden=s.get("hidden") or ())       # solo se ha cambiado la proporción
    if abs(camera(t).half - float(was["half"])) > 1e-4 * camera(t).half:
        return False
    set_size(t, *s["size"])
    return _seen(t) == _seen(s)


def set_size(s: dict, w: int, h: int) -> None:
    """Cambia la proporción sin dejar fuera lo que se veía en el centro: se conserva el lado que se queda corto.
    El encuadre de partida se recuerda en `fit` mientras nadie mueva la cámara: probar formatos no la aleja cada vez más."""
    c, (w0, h0), was = camera(s), s["size"], s.get("fit")
    half = c.half
    if isinstance(was, dict) and was.get("view") == _seen(s):
        half, (w0, h0) = float(was["half"]), was["size"]
    start = {"half": half, "size": [w0, h0]}
    s["size"] = clean({"size": [w, h]})["size"]
    a0, a = w0 / h0, s["size"][0] / s["size"][1]
    c.fov = fov(s["focal"], s["size"]) if not c.ortho else c.fov
    c.dist = half * max(1.0, a0 / a) / math.tan(math.radians(c.fov) / 2)
    s["view"] = c.state()
    s["fit"] = {**start, "view": _seen(s)}


def ratio_size(ratio: str, long: int = 3750) -> list[int]:
    a, b = RATIOS[ratio]
    k = long / max(a, b)
    return [round(a * k), round(b * k)]


# ------------------------------------------------------------------ enfoque
def lens(s: dict) -> tuple[float, float]:
    """(radio de la abertura, distancia enfocada) en mm. Radio 0 = todo enfocado."""
    c = camera(s)
    d = c.dist if s["focus"] is None else float((c.eye() - np.array(s["focus"])) @ c.axes()[2])
    d = max(d, s["focal"] * 1.05, c.dist * 1e-3)
    return (s["focal"] / (2 * s["fstop"]) if s["fstop"] > 0 and not c.ortho else 0.0), d


def depth_of_field(s: dict) -> tuple[float, float] | None:
    """(desde, hasta) en mm desde la cámara: lo que sale nítido. None = todo; el segundo puede ser infinito."""
    r, d = lens(s)
    if r <= 0:
        return None
    f = s["focal"]
    hyper = f * f / (s["fstop"] * COC) + f
    return hyper * d / (hyper + d - f), hyper * d / (hyper - d + f) if d < hyper else math.inf


# ------------------------------------------------------------------ el marco en el visor
def frame_rect(w: int, h: int, size, margin: float = 0.06, clear=(0, 0)) -> tuple[float, float, float, float]:
    """(x, y, ancho, alto) en px del encuadre dentro de una vista de w×h. `clear` = lo que tapa por cada lado (x, y) lo que flota encima."""
    a = size[0] / size[1]
    mx, my = (max(v * margin, min(c, v * .4)) for v, c in ((w, clear[0]), (h, clear[1])))
    fh = min(h - my * 2, (w - mx * 2) / a)
    return (w - fh * a) / 2, (h - fh) / 2, fh * a, fh


def view_fov(s: dict, w: int, h: int, clear=(0, 0)) -> float:
    """El ángulo que necesita la vista entera para que en el marco se vea justo la toma."""
    k = h / frame_rect(w, h, s["size"], clear=clear)[3]
    return min(150.0, math.degrees(2 * math.atan(math.tan(math.radians(fov(s["focal"], s["size"])) / 2) * k)))


def thirds(x: float, y: float, w: float, h: float) -> list[tuple[float, float, float, float]]:
    return [(x + w * k / 3, y, x + w * k / 3, y + h) for k in (1, 2)] + [(x, y + h * k / 3, x + w, y + h * k / 3) for k in (1, 2)]
