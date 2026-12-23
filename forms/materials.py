"""De qué está hecha una pieza (D-293), sin Qt ni OCCT. La biblioteca es la de los tres módulos 3D (`render3d.materials`); aquí, ponerlo.

En la receta, un material es su **nombre** (`part["material"]`, `part["materials"][cuerpo]` y el de cada trozo y placa de una soldada): los archivos de
antes se abren tal cual. `part["mats"]` = {nombre: {"lib", "density", "source", "look"}} es lo que se sabía al ponerlo: con eso, un archivo con un
material tuyo pesa lo mismo en otro equipo. Si la biblioteca de aquí tiene esa ficha, manda la biblioteca. Lo que no se sabe es None y la
pieza queda sin peso: nunca se supone una densidad.
"""
from __future__ import annotations

import math

from render3d import materials as MT


def card(m: dict) -> dict:
    """Lo que se guarda con la pieza de una ficha de la biblioteca."""
    d = MT.fact(m, "density")
    return {"lib": m["id"], "density": d["value"] if d else None, "source": d["source"] if d else "", "look": m["id"] if not m["mine"] else m.get("base") or ""}


def clean(mats) -> dict:
    """Las fichas guardadas, sin nada que no valga."""
    out = {}
    for name, c in mats.items() if isinstance(mats, dict) else ():
        if isinstance(c, dict) and isinstance(name, str) and name:
            v = c.get("density")
            ok = type(v) in (int, float) and math.isfinite(v) and 0 < v <= MT.MAX_DENSITY
            out[name] = {**c, "lib": str(c.get("lib") or ""), "density": float(v) if ok else None, "source": str(c.get("source") or "")[:300], "look": str(c.get("look") or "")}
    return out


def used(part: dict) -> list[str]:
    """Los materiales que lleva, sin repetir y en orden; «» = algo que no lo tiene."""
    w = part.get("weld")
    if w:
        return list(dict.fromkeys(x.get("material") or "" for k in ("members", "plates") for x in w[k]))
    return list(dict.fromkeys([part.get("material") or "", *(v for v in (part.get("materials") or {}).values() if v)]))


def put(part: dict, m: dict | None, bodies=None) -> None:
    """Pone un material de la biblioteca (o lo quita, None) a toda la pieza o solo a esos cuerpos, trozos o placas."""
    name, w = m["name"] if m else "", part.get("weld")
    if w:
        for k in ("members", "plates"):
            for x in w[k]:
                if bodies is None or x["id"] in bodies:
                    x["material"] = name
        now = {x.get("material") or "" for x in w["members"]}
        part["material"] = now.pop() if len(now) == 1 else ""
    elif bodies is None:
        part["material"] = name
        part.pop("materials", None)
    else:
        part["materials"] = {**(part.get("materials") or {}), **{b: name for b in bodies}}
    if m:
        note(part, m)
    keep = set(used(part))
    part["mats"] = {k: v for k, v in (part.get("mats") or {}).items() if k in keep}


def note(part: dict, m: dict) -> None:
    part["mats"] = {**(part.get("mats") or {}), m["name"]: card(m)}


def refresh(part: dict, lib: MT.Library) -> None:
    """Apunta lo que la biblioteca de aquí sabe de lo que lleva la pieza: se llama al guardar."""
    have = {m["name"]: m for m in reversed(lib.all())}
    for name in used(part):
        if name in have:
            note(part, have[name])


def skin(lib: MT.Library, part: dict, name: str) -> tuple[dict, dict] | None:
    """(material, texturas) con que se ve: el de la biblioteca o, si aquí no está, aquel al que se parecía."""
    m = lib.named(name)
    look = m["id"] if m else (part.get("mats") or {}).get(name, {}).get("look")
    try:
        return lib.load(look) if look else None
    except (KeyError, OSError):
        return None


def densities(lib: MT.Library | None = None, *parts: dict) -> dict[str, float]:
    """{nombre: kg/m³} de lo que se sabe: la biblioteca y, para lo que ella no tenga, lo que traen esas piezas."""
    known = {n: c["density"] for p in parts for n, c in clean(p.get("mats")).items() if c["density"]}
    if lib is None:
        return {**MT.builtin_densities(), **{n: v for n, v in known.items() if n not in MT.builtin_densities()}}
    here = {}
    for m in lib.all():
        here.setdefault(m["name"], (MT.fact(m, "density") or {}).get("value"))
    return {n: v for n, v in {**known, **here}.items() if v}
