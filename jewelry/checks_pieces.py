"""Los avisos de un colgante, unos pendientes o una pulsera (sin Qt ni OCCT): por dónde pasa la cadena, cómo cuelga, cuánto pesa en la oreja, si entra la mano.

`checks.ring` viene aquí con ellos; los engastes se miran allí, igual que en un anillo. Lo que solo sabe el usuario y no ha dicho sale «sin comprobar», nunca como bueno.
El peso y el equilibrio son cuentas: con el sólido del motor si ya está (`volume`), y si no con el dibujo rápido, que se pasa un poco en las uniones.
"""
from __future__ import annotations

import copy
import functools
import json
import math

import numpy as np

from textos import coma

from . import metals as ME
from . import pieces as P
from . import quick_pieces as QP
from . import stones as ST

LEAN = 3.0                                                     # grados que se inclina un colgante sin que se note: por encima, se dice
CARAT = 0.2                                                    # gramos


# ------------------------------------------------------------------ peso y equilibrio
def centre(pos, tri) -> tuple[float, np.ndarray]:
    """(volumen, centro) de una malla cerrada."""
    a, b, c = (pos[tri[:, k]] for k in range(3))
    v = np.einsum("ij,ij->i", a, np.cross(b, c)) / 6
    return float(v.sum()), ((a + b + c) / 4 * v[:, None]).sum(axis=0) / v.sum()


def dense(r: dict, alloy: float | None = None) -> float | None:
    """g/cm³ de su metal: el de tu aleación o, si no, el centro de lo publicado. None si no se sabe."""
    w = ME.weight(1000.0, r["metal"], alloy)
    return (w.low + w.high) / 2 if w.known else None


def grams(r: dict, volume: float | None = None, density: float | None = None) -> float | None:
    """Gramos de metal y piedras de **una** oreja, un colgante con su asa o la pulsera entera. None si no se sabe lo que pesa el metal. `volume` = el del sólido, de toda la joya."""
    d = dense(r, density)
    if d is None:
        return None
    if volume is None:
        volume = sum(n * _volume(r, k) for k, n in P.counts(r).items())
    pair = P.many(r) if r["kind"] == "earrings" else 1
    return d * volume / 1000 / pair + _stones(r) * (P.many(r) if r["kind"] == "bracelet" else 1)


def _stones(r: dict) -> float:
    return sum(sum(ct) / 2 * CARAT for ct in (ST.carats(p["stone"]) for p in P.stones(r)) if ct)


def _volume(r: dict, k: str) -> float:
    return sum(abs(centre(p, t)[0]) for p, t, _n in QP.pieces(r)[k].values())


def pivot(r: dict) -> tuple[float, float]:
    """De dónde cuelga la pieza: (y, z). Con anilla, de lo alto de su hueco; si no, de lo alto del hueco del asa, donde apoya la cadena."""
    from forms import params as PA
    v = P.values(r)
    if r["fit"]["type"] == "drop":
        return PA.number(P.ring_y(), v) + v["anilla"] / 2, PA.number(P.LEVEL["pendant"], v)
    y, z = P.bail_at(r)
    return PA.number(y, v) + P.hole(r) / 2, PA.number(z, v)


@functools.lru_cache(128)
def _lean(key: str) -> float:
    r = json.loads(key)
    dens = (dense(r) or 10.0) / 1000                           # solo reparte el peso entre el metal y la piedra
    parts = [(abs(v) * dens, c) for v, c in (centre(p, t) for p, t, _n in QP.pieces(r)[""].values())]
    for p in P.stones(r):
        ct = ST.carats(p["stone"])
        if ct:
            pos, tri, _n = ST.mesh(p["stone"], girdle=True)
            parts.append((sum(ct) / 2 * CARAT, centre(pos, tri)[1] @ p["m"] + p["at"]))
    c = sum(m * q for m, q in parts) / sum(m for m, _q in parts)
    y, z = pivot(r)
    return math.degrees(math.atan2(z - c[2], y - c[1]))


def lean(r: dict) -> float:
    """Los grados que se inclina un colgante al colgar: + si la cara queda mirando hacia arriba, − hacia abajo."""
    return _lean(json.dumps(r, sort_keys=True))


def straight(r: dict) -> dict:
    """El mismo colgante con el asa movida hacia delante o hacia atrás para que cuelgue derecho. `ValueError` si no llega."""
    out = copy.deepcopy(r)
    for _ in range(8):
        a = lean(out)
        if abs(a) < 0.1:
            break
        y, _z = pivot(out)
        out["fit"]["z"] = round(out["fit"]["z"] - math.tan(math.radians(a)) * max(y, 1.0), 3)
        out = P.clean(out)
    if abs(lean(out)) > LEAN:
        raise ValueError("Moviendo el asa no basta para que cuelgue derecho")
    return out


# ------------------------------------------------------------------ los avisos
def thin(r: dict) -> tuple[str, float]:
    """Lo más fino que se funde, sin contar los engastes, que tienen sus avisos: (cómo se llama, mm)."""
    b, f, out = r["body"], r["fit"], []
    out += [(t, b[k]) for k, t in (("wire", "El hilo"), ("t", "La chapa"), ("w", "La barra") if r["base"] in ("bar", "long") else ("", "")) if k in b]
    if r["kind"] == "pendant":
        out.append(("El asa", f["t"]))
        if f["type"] == "drop":
            out.append(("La anilla", P.values(r)["anilla_hilo"]))
    if r["kind"] == "earrings":
        out.append(({"post": "El palillo", "hook": "El gancho", "hoop": "La aguja"}[f["type"]], f["wire"]))
    return min(out or [("El aro", b["thick"])], key=lambda x: x[1])


def look(r: dict, limit, out: list, Issue, volume: float | None = None, density: float | None = None) -> None:
    """Añade los avisos de esta joya a `out`. `limit` = la función de `checks.ring` que mira un límite del taller."""
    from .checks import ASK, MISSING, STOP, _mm
    f = r["fit"]
    if r["kind"] == "bracelet" and r["base"] in P.RIGID:
        limit("band", r["body"]["thick"], "Aro", "El aro tiene", "Un aro fino se dobla con el uso, y el pulido lo adelgaza más")
        _on(r, out, Issue, ASK, MISSING, STOP)
    else:
        name, mm = thin(r)
        limit("thin", mm, name, name + " tiene", "Lo fino no se llena bien al fundir y se dobla")
    if r["kind"] == "pendant":
        free = P.hole(r)
        if f["chain"] is None:
            out.append(Issue("chain", MISSING, "Asa", "Sin comprobar: falta el grosor de tu cadena", "Si no pasa por el asa, no se puede poner", free))
        elif f["chain"] > free:
            out.append(Issue("chain", STOP, "Asa", f"Tu cadena no pasa: mide {_mm(f['chain'])} y el hueco del asa, {_mm(free)}", "No se podría colgar", free, f["chain"]))
        elif f["end"] is not None and f["end"] > free:
            out.append(Issue("end", ASK, "Asa", f"El cierre de tu cadena no pasa: mide {_mm(f['end'])} y el hueco, {_mm(free)}", "La cadena se pone antes de cerrar el asa, y ya no se puede cambiar", free, f["end"]))
        a = lean(r)
        if abs(a) > LEAN:
            out.append(Issue("lean", ASK, "Asa", f"Cuelga inclinado, unos {abs(a):.0f}°", f"La cara mira un poco hacia {'arriba' if a > 0 else 'abajo'}", a, LEAN))
    elif r["kind"] == "earrings":
        g = grams(r, volume, density)
        if f["most"] is None:
            out.append(Issue("weight", MISSING, "Peso", "Sin comprobar: falta tu tope de peso en cada oreja", "Un pendiente pesado tira del lóbulo", g))
        elif g is not None and g > f["most"]:
            out.append(Issue("weight", ASK, "Peso", f"Cada oreja lleva {coma(g):.2f} g y tu tope es {coma(f['most']):.2f}", "Un pendiente pesado tira del lóbulo", g, f["most"]))


def _on(r: dict, out: list, Issue, ASK, MISSING, STOP) -> None:
    """¿Se puede poner una pulsera rígida?"""
    if r["base"] == "open":
        thick, gap = 2 * P.wrist(r["size"])[1], r["body"]["gap"]
        if gap < thick:
            out.append(Issue("wrist", ASK, "Abertura", f"Hay que abrirla para ponérsela: la muñeca mide unos {thick:.0f} mm de canto y la abertura, {coma(gap):g}", "Al doblarla una y otra vez el metal se cansa. Pregunta a tu taller si aguanta", gap, thick))
        return
    room, hand = P.around(r), r["fit"]["hand"]
    if hand is None:
        out.append(Issue("hand", MISSING, "Mano", "Sin comprobar: falta el contorno de la mano", "Una pulsera cerrada entra por la mano, que es más ancha que la muñeca", room))
    elif hand > room:
        out.append(Issue("hand", STOP, "Mano", f"No entra la mano: mide {coma(hand):g} mm de contorno y la pulsera, {coma(room):.0f} por dentro", "Dale más holgura o hazla abierta", room, hand))


# ------------------------------------------------------------------ arreglarlos
SPEC = {"chain": ("fit", "h"), "end": ("fit", "h"), "wrist": ("body", "gap"), "hand": ("body", "ease"), "lean": ("fit", "z")}


def fix(r: dict, code: str) -> tuple[dict, float | None] | None:
    """(la joya, la medida nueva) con ese aviso resuelto, o None si lo tiene que decidir quien diseña."""
    out = copy.deepcopy(r)
    f, b = out["fit"], out["body"]
    up = lambda v: math.ceil(v * 10 - 1e-6) / 10  # noqa: E731
    try:
        if code == "lean":
            return straight(r), None
        if code in ("chain", "end"):
            need = f[code] + 2 * P.PLAY
            f["h"] = v = up(need / 0.42 if f["type"] == "drop" else need + 2 * f["t"])
        elif code == "wrist":
            b["gap"] = v = up(2 * P.wrist(r["size"])[1])
        elif code == "hand":
            b["ease"] = v = up((f["hand"] + 2 - r["size"]) / (2 * math.pi))
        else:
            return None
        return P.clean(out), v
    except ValueError:
        return None
