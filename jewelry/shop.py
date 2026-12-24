"""El perfil del taller (sin Qt): lo que solo sabe quien funde, engasta y pule.

De fábrica está **vacío** (D-355, JY-3): cada dato es {"value", "source", "date", "confirmed"} y lo que falta es None. `copy_references` rellena
los huecos con los de una fuente publicada (`assets/jewelry/referencias.json`), con su nombre y sin confirmar; nunca pisa lo que ya hay. El encogimiento no
tiene referencia que copiar: las cifras publicadas se contradicen y solo vale el que mide el taller.

    {"format": "phootflow-jewel-shop", "version": 1, "id", "name", "notes",
     "data": {clave de DATA: dato}, "metals": {metal: {"density", "shrink", "price"}: dato}, "tariffs": {clave de TARIFFS: dato}}

Las claves que no conoce se conservan.
"""
from __future__ import annotations

import copy
import functools
import json
import math
import os
import re
import time
import uuid

from . import checks as C
from . import metals as ME

FORMAT, VERSION = "phootflow-jewel-shop", 1
PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "jewelry", "referencias.json")
#          clave: (cómo se dice, de, a)
DATA = {**{k: (v, 0.0, 1.0 if k in ("seat", "cover") else 20.0) for k, v in C.LIMITS.items()},
        "polish_out": ("Metal que se quita por fuera al repasar y pulir (mm)", 0.0, 1.0), "polish_in": ("Metal que se quita por dentro del aro (mm)", 0.0, 1.0),
        "extra": ("Largo de más en garras y chatones, para doblar y recortar (mm)", 0.0, 5.0),
        "sprue": ("Bebedero y árbol, sobre el peso de la pieza (%)", 0.0, 500.0), "loss": ("Merma de metal que no se recupera (%)", 0.0, 50.0)}
SEATS = {"cut": "Con el asiento hecho", "leave": "Sin asiento: lo corta quien engasta"}
METAL = {"density": ("Densidad de tu aleación (g/cm³)", 1.0, 25.0), "shrink": ("Encogimiento al fundir (%)", 0.0, 10.0), "price": ("Precio por gramo", 0.0, 1e6)}
TARIFFS = {"cast": "Fundir", "clean": "Repasar", "set": "Engastar, por piedra", "polish": "Pulir", "plating": "Baño", "mark": "Contraste"}


@functools.lru_cache(1)
def _refs() -> list[dict]:
    with open(PATH, encoding="utf-8") as f:
        return json.load(f)["sources"]


def references() -> list[dict]:
    return copy.deepcopy(_refs())


def new(name: str = "Mi taller") -> dict:
    return {"format": FORMAT, "version": VERSION, "id": "taller-" + uuid.uuid4().hex[:12], "name": name, "notes": "",
            "data": {**dict.fromkeys(DATA), "seat_mode": None}, "metals": {}, "tariffs": dict.fromkeys(TARIFFS)}


def _fact(v, lo: float, hi: float) -> dict | None:
    if not isinstance(v, dict) or type(v.get("value")) not in (int, float) or not math.isfinite(v["value"]) or not lo <= v["value"] <= hi:
        return None
    return {**v, "value": float(v["value"]), "source": str(v.get("source") or ""), "date": str(v.get("date") or ""), "confirmed": v.get("confirmed") is True}


def clean(d) -> dict:
    """Un perfil leído de fuera; lo que no vale queda vacío (mejor sin dato que con uno malo)."""
    if not isinstance(d, dict) or d.get("format") != FORMAT:
        raise ValueError("No es un perfil de taller de Joyería")
    if type(d.get("version")) is not int or d["version"] > VERSION:
        raise ValueError("Este perfil es de una versión más nueva de PhootFlow")
    out = {**new(), **copy.deepcopy(d)}
    out["id"] = out["id"] if re.fullmatch(r"[\w-]{1,64}", str(out["id"])) else new()["id"]
    out["name"] = str(out["name"] or "Mi taller")
    part = lambda k: out[k] if isinstance(out[k], dict) else {}  # noqa: E731
    data = part("data")
    mode = data.get("seat_mode")
    out["data"] = {**data, **{k: _fact(data.get(k), lo, hi) for k, (_t, lo, hi) in DATA.items()},
                   "seat_mode": {**mode} if isinstance(mode, dict) and mode.get("value") in SEATS else None}
    out["metals"] = {m: {**v, **{k: _fact(v.get(k), lo, hi) for k, (_t, lo, hi) in METAL.items()}} for m, v in part("metals").items() if isinstance(v, dict)}
    out["tariffs"] = {**part("tariffs"), **{k: _fact(part("tariffs").get(k), 0.0, 1e6) for k in TARIFFS}}
    return out


def _made(value, source: str, confirmed: bool, date: str = "") -> dict:
    return {"value": value, "source": source, "date": date or time.strftime("%Y-%m-%d"), "confirmed": confirmed}


def put(shop: dict, key: str, value, metal: str = "", date: str = "", source: str = "") -> None:
    """Escribe un dato del taller (None lo quita); `source` = quién lo ha dicho, si no el taller. `key` de `DATA`, `TARIFFS`, «seat_mode», o de `METAL` con su `metal`."""
    if metal:
        ME.get(metal)
        box, spec = shop["metals"].setdefault(metal, dict.fromkeys(METAL)), METAL.get(key)
    elif key in TARIFFS:
        box, spec = shop["tariffs"], (TARIFFS[key], 0.0, 1e6)
    else:
        box, spec = shop["data"], DATA.get(key)
    if key == "seat_mode" and not metal:
        if value is not None and value not in SEATS:
            raise ValueError("El asiento va hecho o lo corta quien engasta")
        box[key] = None if value is None else _made(value, source or shop["name"], True, date)
        return
    if spec is None:
        raise KeyError(key)
    if value is None:
        box[key] = None
        return
    if type(value) not in (int, float) or not spec[1] <= value <= spec[2]:
        raise ValueError(f"«{spec[0]}» va de {spec[1]:g} a {spec[2]:g}".replace(".", ","))
    box[key] = _made(float(value), source or shop["name"], True, date)


def get(shop: dict, key: str, metal: str = ""):
    """El valor, o None si el taller no lo ha dado."""
    box = shop["metals"].get(metal, {}) if metal else shop["tariffs"] if key in TARIFFS else shop["data"]
    return (box.get(key) or {}).get("value")


def fact(shop: dict, key: str, metal: str = "") -> dict | None:
    """El dato entero: valor, quién lo dio, cuándo y si está confirmado."""
    return (shop["metals"].get(metal, {}) if metal else shop["tariffs"] if key in TARIFFS else shop["data"]).get(key)


def copy_values(shop: dict, pairs) -> list[str]:
    """Copia los datos elegidos, [(fuente, clave)], sin confirmar. Nunca pisa lo que ya hay. Devuelve qué claves ha puesto."""
    by, done = {s["id"]: s for s in _refs()}, []
    for sid, k in pairs:
        src = by[sid]
        if shop["data"].get(k) is None:
            shop["data"][k] = {**_made(float(src["values"][k]), src["name"], False), "url": src["url"], "note": src["notes"].get(k, "")}
            done.append(k)
    return done


def copy_references(shop: dict, source: str) -> list[str]:
    """Rellena los huecos con los de una fuente, sin confirmar. Devuelve qué claves ha puesto."""
    src = next((s for s in _refs() if s["id"] == source), None)
    if src is None:
        raise KeyError(source)
    return copy_values(shop, [(source, k) for k in src["values"]])


def confirm(shop: dict, key: str) -> None:
    """El taller lo da por bueno: sigue diciendo de dónde salió."""
    f = shop["data"].get(key)
    if not f:
        raise ValueError("No hay nada que confirmar")
    f.update(confirmed=True, date=time.strftime("%Y-%m-%d"))


def limits(shop: dict) -> dict:
    """Para `checks.ring`: cada límite con de quién es."""
    return {k: {"value": f["value"], "source": f["source"] + ("" if f["confirmed"] else " · sin confirmar por tu taller")} for k in C.LIMITS if (f := shop["data"].get(k))}


def unconfirmed(shop: dict) -> list[str]:
    return [k for k, f in shop["data"].items() if f and not f.get("confirmed")]
