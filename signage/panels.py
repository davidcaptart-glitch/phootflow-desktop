"""SIGNAGE STUDIO · Cómo se parte cada cara en paños, dicho en palabras (sin ventanas). El reparto es el de `production.panel_plan` con los ajustes de
`produce.settings`: aquí solo se cuenta cuántos salen, cuánto rollo gastan, dónde caen las uniones y qué cortan."""
from __future__ import annotations

import production as PR
from signage import placing as PL
from signage import produce as PD
from signage import sheet as SH

WAY = {"h": ("tumbado", "tumbados"), "v": ("de pie", "de pie")}


def plan(d: dict, st: dict, direction: str | None = None) -> dict:
    st = {**st, "overlap_mm": st.get("overlap_mm") or 0.0, "excess_mm": st.get("excess_mm") or 0.0}
    return PR.panel_plan(d["w"], d["h"], st if direction is None else {**st, "direction": direction})


def faces(cfg: str, doc: dict, variant: dict, v: dict) -> dict[str, dict]:
    """{cara: lámina} de las que tienen algo que imprimir."""
    return {f: d for f in SH.faces_of(v) if (d := SH.load_face(cfg, doc["id"], variant["id"], f)) and any(not e.get("hidden") for e in SH.art_elements(d))}


def roll_m(p: dict) -> float:
    """Metros de rollo: lo que miden los paños a lo largo."""
    return sum(x["h"] if p["direction"] == "v" else x["w"] for x in p["panels"]) / 1000


def meters(p: dict) -> str:
    return f"{roll_m(p):.1f}".replace(".", ",")


def count_text(p: dict) -> str:
    n = p["count"]
    return f"{n} {'paño' if n == 1 else 'paños'} {WAY[p['direction']][n > 1]}"


def joins(p: dict) -> list[float]:
    return [x["join_after"] for x in p["panels"] if x["join_after"] is not None]


def _cm(mm: float) -> str:
    return f"{mm / 10:.0f}"


def _and(xs: list[str], last: str = "y") -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + f" {last} " + xs[-1]


def join_says(d: dict, v: dict, face: str, p: dict, st: dict) -> tuple[str, str, str] | None:
    """(ok | warn, dónde caen las uniones, qué cortan) o None si no hay ninguna."""
    js = joins(p)
    if not js:
        return None
    flat = p["direction"] == "h"
    if flat and face != "top":
        at, where = sorted(SH._box(v, face)[3] - y for y in js), "del suelo"
    else:
        at, where = js, "del borde de arriba" if flat else "del borde izquierdo"
    head = ("La unión cae a " if len(js) == 1 else "Las uniones caen a ") + _and([_cm(x) for x in at]) + f" cm {where}"
    k, ov = (1 if flat else 0), float(st.get("overlap_mm") or 0)
    seen = [(PL.ink(e), PL.said(e)) for e in SH.art_elements(d) if PL.matters(e, d)]
    cut = list(dict.fromkeys(f"«{n}»" for y in js for b, n in seen if b[k] < y + ov and b[k + 2] > y))
    if cut:
        return "warn", head, f"Corta {_and(cut)}: muévelo o cambia el sentido de los paños."
    if len(js) == 1:
        before = max((x for x in seen if x[0][k + 2] <= js[0]), key=lambda x: x[0][k + 2], default=None)
        after = min((x for x in seen if x[0][k] >= js[0]), key=lambda x: x[0][k], default=None)
        if before and after:
            return "ok", head, f"Entre «{before[1]}» y «{after[1]}»: no corta ningún texto."
    return "ok", head, "No corta ningún texto ni logotipo."


def other_says(d: dict, p: dict, st: dict) -> tuple[str, str] | None:
    """Qué pasaría en el otro sentido."""
    if not p["ok"]:
        return None
    o = plan(d, st, "h" if p["direction"] == "v" else "v")
    if not o["ok"]:
        return None
    way, n, m = ("De pie" if o["direction"] == "v" else "Tumbados"), o["count"], p["count"]
    head = f"{way} {'también ' if n == m else ''}{'saldría' if n == 1 else 'saldrían'} {n} {'paño' if n == 1 else 'paños'}"
    if n > m:
        return head, "Más uniones, pero más fáciles de colocar. Decide el taller." if o["direction"] == "v" else "Más uniones, y paños más largos. Decide el taller."
    if n < m:
        return head, "Menos uniones. Decide el taller."
    return head, f"Con {meters(o)} m de rollo, en vez de {meters(p)}. Decide el taller."


def rows(cfg: str, doc: dict, variant: dict, v: dict, profile: dict) -> dict[str, dict]:
    """{cara: {"sheet", "st", "plan"}}"""
    out = {}
    for f, d in faces(cfg, doc, variant, v).items():
        st = PD.settings(doc, profile, f)
        out[f] = {"sheet": d, "st": st, "plan": plan(d, st)}
    return out
