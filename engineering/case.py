"""Un caso de resistencia: la pieza, su material, dónde se sujeta, qué fuerzas lleva y dónde va a estar (D-552, D-553). Solo datos: se guarda en el proyecto. Sin Qt.

Cada cifra es un dato `{v, unit, source, ok}`: el valor, de dónde sale y si la persona lo ha confirmado. Lo que falta o no está confirmado **se pide** (`missing`);
nunca se rellena solo ni entra en el cálculo. `entorno` ya tiene su sitio, pero el cálculo aún no lo usa: `unused` lo dice para el informe."""
from __future__ import annotations

import copy
import math

VERSION = 1
MATERIAL = {"young": ("la rigidez del material", "MPa"), "poisson": ("cuánto se estrecha al estirarse (Poisson)", ""), "limit": ("hasta dónde aguanta sin quedarse deformado", "MPa"),
            "density": ("la densidad", "g/cm³"), "expansion": ("cuánto se estira con el calor", "1/°C")}
NEEDED = ("young", "poisson", "limit")
ENTORNO = {"t_min": ("la temperatura más baja", "°C"), "t_max": ("la temperatura más alta", "°C"), "t_mount": ("la temperatura al montarla", "°C"),
           "t_sun": ("lo que la calienta el sol por encima del aire", "°C"), "wind": ("el viento", "Pa"), "snow": ("la nieve", "Pa"),
           "water": ("el agua que se queda encima", "l"), "ice": ("el hielo pegado", "kg")}
# `entorno["combos"]` = [{on, with: [claves de ENTORNO]}]: los peores casos que se calculan juntos. Los propone el programa y la persona los marca o los quita.
# El acabado. Solo protege: ninguno suma resistencia. `look` = el acabado de RENDER con el que se ve; es un enlace y de él no se saca ninguna propiedad.
FINISH = {"thickness": ("el grueso del acabado", "µm"), "t_max": ("la temperatura que aguanta el acabado", "°C")}
FINISHES = ("", "pintura", "lacado", "cincado", "galvanizado", "anodizado", "lijado")
PLACES = ("", "interior", "exterior", "fabrica", "mar", "frio", "vehiculo")


def datum(v=None, unit: str = "", source: str = "", ok: bool = False) -> dict:
    return {"v": v, "unit": unit, "source": source, "ok": ok}


def _number(v) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    try:
        v = float(v)
    except OverflowError:
        return None
    return v if math.isfinite(v) else None


def new() -> dict:
    return clean({})


def _data(d, table: dict) -> dict:
    """Cada cifra con su forma; lo que no se conoce se conserva tal cual. Sin valor o sin decir de dónde sale, no puede estar confirmada."""
    d = d if isinstance(d, dict) else {}
    out = {k: v for k, v in d.items() if k not in table}
    for k, (_name, unit) in table.items():
        x = d.get(k) if isinstance(d.get(k), dict) else {}
        v, src = _number(x.get("v")), str(x.get("source") or "").strip()
        out[k] = {**x, "v": v, "unit": unit, "source": src, "ok": x.get("ok") is True and v is not None and bool(src)}
    return out


def _combo(x: dict) -> dict:
    """Uno propuesto y sin marcar no cuenta: `on` solo lo pone la persona."""
    w = x.get("with") if isinstance(x.get("with"), list) else []
    return {**x, "on": x.get("on") is True, "with": [k for k in w if isinstance(k, str)]}


def clean(c) -> dict:
    c = copy.deepcopy(c) if isinstance(c, dict) else {}
    m, e, f = (c.get(k) if isinstance(c.get(k), dict) else {} for k in ("material", "entorno", "finish"))
    return {**c, "v": max(VERSION, c["v"]) if type(c.get("v")) is int else VERSION, "part": str(c.get("part") or ""),
            "material": {**m, "name": str(m.get("name") or ""), "state": str(m.get("state") or "").strip(), "values": _data(m.get("values"), MATERIAL)},
            "finish": {**f, "kind": f.get("kind") if f.get("kind") in FINISHES else "", "color": str(f.get("color") or ""), "look": str(f.get("look") or ""),
                       "values": _data(f.get("values"), FINISH)},
            "holds": [h for h in c.get("holds") or [] if isinstance(h, dict)] if isinstance(c.get("holds"), list) else [],
            "forces": [f for f in c.get("forces") or [] if isinstance(f, dict)] if isinstance(c.get("forces"), list) else [],
            "entorno": {**e, "place": e.get("place") if e.get("place") in PLACES else "", "zone": str(e.get("zone") or "").strip(), "values": _data(e.get("values"), ENTORNO),
                        "combos": [_combo(x) for x in e["combos"] if isinstance(x, dict)] if isinstance(e.get("combos"), list) else []}}


def put(c: dict, group: str, key: str, v, source: str = "", ok: bool = False) -> dict:
    """Otro caso con esa cifra. Cambiar el valor quita la confirmación de antes. `group`: «material», «entorno» o «finish»."""
    table = {"material": MATERIAL, "entorno": ENTORNO, "finish": FINISH}[group]
    if key not in table:
        raise KeyError(key)
    c = clean(c)
    c[group]["values"][key] = {**c[group]["values"][key], **datum(v, table[key][1], source, ok)}
    return clean(c)


def choose(c: dict, name: str, state: str = "") -> dict:
    """Otro caso con ese material y su estado («6061», «T6»). El límite cambia con el tratamiento: al cambiar cualquiera de los dos hay que confirmar todo otra vez."""
    c = clean(c)
    m = c["material"]
    if (m["name"], m["state"]) != (name, state.strip()):
        m.update(name=name, state=state.strip(), values={k: {**x, "ok": False} if k in MATERIAL else x for k, x in m["values"].items()})
    return c


def value(c: dict, group: str, key: str) -> float | None:
    """La cifra, solo si está confirmada: lo demás no entra en el cálculo."""
    d = c[group]["values"][key]
    return d["v"] if d["ok"] else None


def missing(c: dict) -> list[str]:
    """Lo que hay que pedir antes de calcular, en palabras."""
    out = [] if c["part"] else ["qué pieza"]
    out += [MATERIAL[k][0] for k in NEEDED if value(c, "material", k) is None]
    e, n = value(c, "material", "young"), value(c, "material", "poisson")
    if e is not None and e <= 0:
        out.append("una rigidez mayor que cero")
    if n is not None and not 0 <= n < .5:
        out.append("un Poisson entre 0 y 0,5")
    if (value(c, "material", "limit") or 1) <= 0:
        out.append("un límite del material mayor que cero")
    return out + ([] if c["holds"] else ["dónde se sujeta"]) + ([] if c["forces"] else ["qué fuerza lleva"])


def unused(c: dict) -> list[str]:
    """Lo que la persona ha puesto del sitio y del acabado y el cálculo todavía no tiene en cuenta: el informe lo dice."""
    e = c["entorno"]
    said = [name for k, (name, _u) in ENTORNO.items() if e["values"][k]["v"] is not None]
    if not said and (e["place"] or e["zone"]):
        said = ["dónde va a estar"]
    f = c["finish"]
    out = [f"Este cálculo no tiene en cuenta {w}." for w in said]
    if f["kind"]:
        out.append("El acabado no suma resistencia, y este cálculo no tiene en cuenta el material que quita." if f["kind"] == "lijado" else
                   "El acabado protege, pero no suma resistencia. Este cálculo no tiene en cuenta su grueso.")
    return out
