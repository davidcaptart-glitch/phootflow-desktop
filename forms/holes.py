"""El agujero de FORMS: liso, con rosca o para la cabeza de un tornillo (sin Qt ni OCCT). Medidas en mm.

Lo que guarda la operación `hole`, además de `diameter` y `depth` (None = pasante):
- `thread`: {kind, size, pitch, hand: "right" | "left", depth (None = todo el agujero), make: "tap" | "model", gap}.
  «tap» (para el taller) = el agujero de la broca y la rosca apuntada: **no está en la geometría**. «model» = la hélice de
  verdad, con `gap` mm más en el diámetro para imprimirla. El diámetro sale de la tabla (`forms.threads`), no de `diameter`:
  ahí queda la broca, que es lo que haría una versión de PhootFlow que no conozca las roscas.
- `head`: {type: "bore" | "sink", d, h, angle}: cajeado (ancho y hondo) o avellanado (ancho y ángulo).

Todas las profundidades se miden desde la cara. Las medidas de cabeza de `threads.SCREWS` son orientativas: se pueden cambiar.
"""
from __future__ import annotations

import copy
import math

from . import params as PA
from . import threads as TH

GAP = 0.2                                     # holgura de partida para imprimir: cada impresora pide la suya
SHOWN = ("M", "G", "UNC", "UNF", "Tr")        # la métrica fina se elige por el paso
HEADS = ("bore", "sink", "nut", "bearing")                # cajeado, avellanado, hueco de tuerca y alojamiento de rodamiento


def num(v: float) -> str:
    return (f"{v:.3f}".rstrip("0").rstrip(".") or "0").replace(".", ",")


def plain(diameter=6.0, depth=None) -> dict:
    return {"diameter": diameter, "depth": depth, "thread": None, "head": None}


def of(f: dict) -> dict:
    """Lo del agujero que hay en una operación, aparte."""
    return copy.deepcopy({"diameter": f.get("diameter", 6.0), "depth": f.get("depth"), "thread": f.get("thread"), "head": f.get("head"), "insert": f.get("insert")})


def with_insert(h: dict, size: str) -> dict:
    """El agujero de un inserto que se mete en caliente: el diámetro que da su fabricante y, de fondo, su largo."""
    from .hardware import INSERTS
    d, long, _wall = INSERTS[size]
    return {"diameter": d, "depth": long, "thread": None, "head": None, "insert": size}


def pitches(kind: str, size: str) -> list[dict]:
    """Los pasos de una medida, el habitual primero; en métrica, también los finos."""
    kinds = ("M", "MF") if kind in ("M", "MF") else (kind,)
    return [r for k in kinds for r in TH.ROWS if (r["kind"], r["size"]) == (k, size)]


def row(t: dict) -> dict:
    return TH.find(t["kind"], t["size"], t.get("pitch"))


def label(t: dict) -> str:
    """«M6», «M6 × 0,75», «G 1/2», «Tr20 × 4», con «izquierda» si lo es."""
    r = row(t)
    return r["label"].replace(".", ",") + (" izquierda" if t.get("hand") == "left" else "")


def with_thread(h: dict, kind: str, size: str, pitch: float | None = None, **more) -> dict:
    """El agujero con esa rosca; lo que ya se había elegido (mano, cómo se hace, profundidad) sigue."""
    h, old = copy.deepcopy(h), h.get("thread") or {}
    r = TH.find(kind, size, pitch)
    h["thread"] = {"hand": "right", "depth": None, "make": "tap", "gap": GAP, **old, "kind": kind, "size": size, "pitch": r["pitch"], **more}
    h["diameter"], h["insert"] = r["drill"], None
    if (h.get("head") or {}).get("type") in ("nut", "bearing"):
        h["head"] = None                                         # no van con rosca
    if h.get("head"):
        h = with_head(h, h["head"]["type"], keep=False)          # la cabeza es la del tornillo nuevo
    return h


def without_thread(h: dict) -> dict:
    return {**copy.deepcopy(h), "thread": None, "insert": None}


def with_head(h: dict, kind: str, screw: str | None = None, keep: bool = True) -> dict:
    """La cabeza para un tornillo de `screw` (el de la rosca; sin rosca, el más parecido y el agujero pasa a ser su pasante). Si no
    tengo la cabeza de esa rosca (`screw` None), sale una de tamaño provisional que hay que medir."""
    h = copy.deepcopy(h)
    if kind not in HEADS:
        return {**h, "head": None}
    if kind == "bearing":
        from .hardware import BEARINGS, lip
        name = screw if screw in BEARINGS else (h.get("head") or {}).get("bearing") or "608"
        _d, wide, b = BEARINGS[name]
        return {**h, "thread": None, "insert": None, "diameter": lip(name), "head": {"type": kind, "screw": None, "bearing": name, "d": round(wide + GAP, 3), "h": float(b), "angle": 90.0}}
    if kind == "nut" and h.get("thread"):                        # la tuerca es del mismo tornillo; la rosca ya no hace falta
        screw, h["thread"] = screw or (h["thread"]["size"] if h["thread"]["size"] in TH.SCREWS else None), None
    h["insert"] = None
    if screw is None:
        t = h.get("thread")
        screw = (h.get("head") or {}).get("screw") if keep else None
        if not screw and t:
            screw = t["size"] if t["kind"] in ("M", "MF") and t["size"] in TH.SCREWS else None
            if not screw:
                d = row(t)["d"]
                h["head"] = {"type": kind, "screw": None, "d": round(1.7 * d, 1), "h": round(d, 1), "angle": 90.0}
                return h
        elif not screw:
            d = h["diameter"] if isinstance(h["diameter"], (int, float)) else 6
            screw = min(TH.SCREWS, key=lambda k: abs(TH.SCREWS[k][0] - d))
    through, wide, deep, sink = TH.SCREWS[screw]
    if kind == "nut":
        from .hardware import NUTS
        flats, high = NUTS[screw]
        return {**h, "diameter": through, "head": {"type": kind, "screw": screw, "d": round(flats + GAP, 3), "h": high, "angle": 90.0, "turn": 0}}
    h["head"] = {"type": kind, "screw": screw, "d": wide if kind == "bore" else sink, "h": deep, "angle": 90.0}
    if not h.get("thread"):
        h["diameter"] = through
    return h


def resolve(f: dict, vals: dict) -> dict:
    """Todo en números, para el motor. `ValueError` con lo que no cuadra."""
    depth = None if f.get("depth") is None else PA.number(f["depth"], vals)
    out = {"diameter": 0.0, "depth": depth, "thread": None, "head": None}
    t, hd = f.get("thread"), f.get("head")
    if depth is not None and depth <= 0:
        raise ValueError("El agujero necesita un diámetro y una profundidad mayores que cero")
    if t:
        r, make = row(t), t.get("make", "tap")
        if make not in ("tap", "model") or t.get("hand", "right") not in ("right", "left"):
            raise ValueError("La rosca está mal apuntada")
        gap = PA.number(t.get("gap") or 0, vals) if make == "model" else 0.0
        if not 0 <= gap <= r["pitch"]:
            raise ValueError(f"La holgura va de 0 a {num(r['pitch'])} mm (el paso)")
        deep = None if t.get("depth") is None else PA.number(t["depth"], vals)
        if deep is not None and deep <= 0:
            raise ValueError("La rosca necesita una profundidad mayor que cero")
        if deep is not None and depth is not None and deep > depth + 1e-9:
            raise ValueError(f"La rosca ({num(deep)} mm) es más honda que el agujero ({num(depth)} mm)")
        out["diameter"] = r["drill"] if make == "tap" else r["minor"] + gap
        out["thread"] = {"label": label(t), "make": make, "left": t.get("hand") == "left", "depth": deep, "pitch": r["pitch"],
                         "angle": r["angle"], "minor": r["minor"] + gap, "major": r["major"] + gap, "drill": r["drill"],
                         "mid": middle(r) + gap}
    else:
        out["diameter"] = PA.number(f["diameter"], vals)
        if out["diameter"] <= 0:
            raise ValueError("El agujero necesita un diámetro y una profundidad mayores que cero")
    if hd:
        d, h, a = PA.number(hd["d"], vals), PA.number(hd.get("h") or 0, vals), PA.number(hd.get("angle") or 90, vals)
        wide = max(out["diameter"], (out["thread"] or {}).get("major", 0))
        if hd.get("type") not in HEADS:
            raise ValueError("No conozco esa cabeza de tornillo")
        if d <= wide + 1e-9:
            raise ValueError(f"La cabeza (Ø {num(d)}) tiene que ser más ancha que el agujero (Ø {num(wide)})")
        if hd["type"] == "sink":
            if not 30 <= a <= 150:
                raise ValueError("El ángulo del avellanado va de 30 a 150 grados")
            h = (d - out["diameter"]) / 2 / math.tan(math.radians(a) / 2)
        if h <= 0:
            raise ValueError("El hueco de la cabeza necesita una profundidad mayor que cero")
        if depth is not None and h >= depth - 1e-9:
            raise ValueError("La cabeza es más honda que el agujero")
        if out["thread"] and out["thread"]["depth"] is not None and h >= out["thread"]["depth"] - 1e-9:
            raise ValueError("La cabeza es más honda que la rosca")
        out["head"] = {"type": hd["type"], "d": d, "h": h}
        if hd["type"] == "nut":
            out["head"]["turn"] = PA.number(hd.get("turn") or 0, vals)
    return out


def middle(r: dict) -> float:
    """El diámetro donde hueco y material miden medio paso cada uno (el «de paso»)."""
    p = r["pitch"]
    return r["d"] - {60: 0.75 * math.sqrt(3) / 2 * p, 55: 0.640327 * p, 30: p / 2}[int(r["angle"])]


def width(t: dict, r: float) -> float:
    """El ancho del hueco de la rosca a `r` mm del eje (flancos rectos; en la G, crestas planas en vez de redondas)."""
    return t["pitch"] / 2 - 2 * (r - t["mid"] / 2) * math.tan(math.radians(t["angle"] / 2))


def removed(t: dict, length: float) -> float:
    """El volumen que quita una rosca modelada en `length` mm, contando el núcleo (para comprobar el sólido)."""
    a, b, k = t["minor"] / 2, t["major"] / 2, 2 * math.tan(math.radians(t["angle"] / 2))
    c = width(t, 0)
    return math.pi * a * a * length + 2 * math.pi * length / t["pitch"] * (c * (b * b - a * a) / 2 - k * (b ** 3 - a ** 3) / 3)


def hints(f: dict) -> list[str]:
    """Lo que conviene saber de este agujero, sin ser un fallo."""
    out, t = [], f.get("thread")
    if f.get("insert"):
        from .hardware import INSERTS
        row_ = INSERTS.get(f["insert"])
        if row_:
            out.append(f"Deja al menos {num(row_[2])} mm de pared alrededor: es lo que pide el fabricante. Si el tornillo asoma por detrás del inserto, dale más fondo.")
    if t and t.get("make", "tap") == "tap" and f.get("depth") is not None and (t.get("depth") is None or t["depth"] == f["depth"]):
        out.append("Un macho no llega a roscar hasta el fondo: deja la broca más honda que la rosca.")
    return out
