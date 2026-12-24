"""Avisos antes de fabricar (sin Qt ni OCCT): qué pasa, dónde, por qué importa y de quién es el límite.

Los límites son **del taller** y no vienen puestos: `limits` = {clave: número o {"value", "source"}} con las claves de `LIMITS`. Sin él, no se comprueba y
sale un aviso `missing` que lo dice. Solo es rojo (`stop`) lo que no puede ser con ningún taller; pasar un límite es ámbar (`ask`): se pregunta.

Se miran las medidas de la receta, que son exactas, y lo que mide el motor en el sólido (`solid`). Todo es de la joya terminada: que el modelo aguante la
fundición no se comprueba aquí todavía.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from forms import doc as D
from textos import coma

from . import rings as R
from . import stones as ST

STOP, ASK, MISSING = "stop", "ask", "missing"
LIMITS = {"band": "Grosor mínimo del aro (mm)", "gap": "Hueco mínimo entre garras (mm)", "prong": "Garra mínima (mm)", "wall": "Pared mínima del chatón (mm)", "seat": "Cuánto se puede cortar una garra, como mucho (%)",
          "air": "De la punta de la piedra al dedo, mínimo (mm)", "cover": "Cuánto tiene que tapar la garra de la parte de arriba de la piedra, como poco (%)"}


@dataclass(frozen=True)
class Issue:
    code: str
    level: str
    where: str
    text: str
    why: str = ""
    value: float | None = None
    limit: float | None = None
    source: str = ""


def _mm(v: float) -> str:
    return f"{coma(v):.2f} mm"


def _pct(v: float) -> str:
    return f"{100 * v:.0f} %"


def _limit(limits: dict, k: str) -> tuple[float, str] | None:
    v = limits.get(k)
    v, source = (v.get("value"), str(v.get("source") or "")) if isinstance(v, dict) else (v, "")
    if v is None:
        return None
    if type(v) not in (int, float) or not math.isfinite(v) or v < 0 or (k in ("seat", "cover") and v > 1):
        raise ValueError(f"«{LIMITS[k]}» no vale: {v}")
    return float(v), source


def cover(ring: dict) -> float:
    """Qué parte de la corona tapa de verdad cada garra, a lo largo de su bisel."""
    v = D.values(R.build(ring))
    tip = v["punta"] > 0.1 * v["garra"]
    r = (0.475 if tip else 0.5) * v["garra"]
    return ((v["punta"] if tip else 0) + math.sqrt(max(r * r - v["fuera"] ** 2, 0))) / v["bisel"]


def ring(ring: dict, limits: dict | None = None) -> list[Issue]:
    """Los avisos de un anillo, primero lo que lo impide."""
    r, limits = R.clean(ring), limits or {}
    unknown = set(limits) - set(LIMITS)
    if unknown:
        raise ValueError(f"No conozco el límite «{sorted(unknown)[0]}»")
    st, out = r["setting"], []

    def look(k, value, where, what, why, show=_mm, most=False):
        got = _limit(limits, k)
        if got is None:
            out.append(Issue(k, MISSING, where, f"Sin comprobar: falta el dato de tu taller «{LIMITS[k]}»", why, value))
        elif value > got[0] + 1e-9 if most else value < got[0] - 1e-9:
            out.append(Issue(k, ASK, where, f"{what} {show(value)} y tu límite es {show(got[0])}", why, value, *got))
    look("band", r["band"]["thick"], "Aro", "El aro tiene", "Un aro fino se dobla con el uso, y el pulido lo adelgaza más")
    if not r["stone"]:
        return out
    if st["air"] <= 0:
        out.append(Issue("culet", STOP, "Piedra", "La punta de la piedra llega al dedo", "Pincha y se rompe: sube la piedra", st["air"]))
    else:
        v = D.values(R.build(r))
        look("air", v["alto"] + ST.heights(r["stone"])["culet"] - v["radio"], "Piedra", "De la punta de la piedra al dedo hay", "Si asoma, pincha y se puede romper")
    if st["type"] == "prongs":
        look("prong", st["prong"], "Garras", "La garra mide", "Una garra fina no se llena bien al fundir o se abre con un golpe")
        look("seat", st["cut"], "Garras", "El asiento corta la garra un", "Cuanto más se corta, menos metal sujeta la piedra", _pct, most=True)
        look("cover", cover(r), "Garras", "La garra tapa de la corona un", "Si tapa poco, la piedra se suelta", _pct)
        look("gap", R.prong_gap(r), "Garras", "Entre garras, por abajo, quedan", "Por un hueco estrecho el yeso se rompe al fundir y la garra sale sucia")
    else:
        look("wall", st["wall"], "Chatón", "La pared mide", "Una pared fina no se llena bien al fundir y se dobla")
    return sorted(out, key=lambda i: (STOP, ASK, MISSING).index(i.level))


def solid(result: dict) -> list[Issue]:
    """Lo que dice el motor (`Engine.call("rebuild", …)`): ¿ha salido entero, válido y de una pieza?"""
    out = [Issue("engine", STOP, str(f.get("feature") or ""), f["message"], "La pieza no está completa") for f in result["failed"]]
    b = result.get("body")
    if not b or not b["volume"] > 0:
        return [*out, Issue("empty", STOP, "Pieza", "No hay ninguna pieza que fabricar")]
    if not b["valid"]:
        out.append(Issue("invalid", STOP, "Pieza", "El sólido no es válido", "La impresora podría dejar huecos"))
    if b["solids"] != 1 or len(result.get("bodies") or [b]) != 1:
        out.append(Issue("loose", STOP, "Pieza", "Hay trozos sueltos", "Al fundir saldrían piezas separadas"))
    return out
