"""Familias de marcas: marca madre, submarcas y herencia (sin Qt).

Una submarca (`parent` + `relation`) puede **heredar** partes de su madre (`b["inherit"]`, claves de
`model.INHERIT`): colores y paletas, tipografía, logotipos, voz, datos de contacto y reglas de coherencia. Lo
heredado no se copia en el archivo: `store.load` devuelve la marca **efectiva** (`effective`), con esas partes
tomadas de la madre (que a su vez puede heredar de la suya), y marca lo heredado en `_inherited` / `_from` / `_sig`.
Así un cambio en la madre llega a sus submarcas y sus documentos se ven desfasados (la huella es la de la marca
efectiva); nada se reaplica solo.

Al guardar (`own`): una parte heredada que no se tocó vuelve a quedar vacía en el archivo (sigue heredando); si se
cambió desde la submarca, pasa a ser **suya** (deja de heredar esa parte, como «desvincular» en otros programas).
Quitar una parte de `inherit` conserva lo que se veía como copia propia. Los manuales, aplicaciones y recursos
son siempre de cada marca.
"""
from __future__ import annotations

import copy
import hashlib
import json
from typing import Callable

from brand_core import model as BM

MAX_DEPTH = 8
# dónde vive cada parte heredable en la marca (rutas de claves)
FIELDS = {"colors": (("colors",), ("palettes",)), "typography": (("typography",),), "logos": (("logos",),),
          "voice": (("voice",),), "contact": (("identity", "contact"),), "rules": (("rules",),)}
EMPTY = {("colors",): [], ("palettes",): [], ("typography",): {}, ("logos",): [], ("voice",): {},
         ("identity", "contact"): {}, ("rules",): []}
PRIVATE = ("_inherited", "_from", "_sig")

Loader = Callable[[str], "dict | None"]


def _get(d: dict, path: tuple):
    for k in path:
        d = d.get(k) if isinstance(d, dict) else None
    return d


def _put(d: dict, path: tuple, value) -> None:
    for k in path[:-1]:
        if not isinstance(d.get(k), dict):
            d[k] = {}
        d = d[k]
    d[path[-1]] = value


def _hash(b: dict, area: str) -> str:
    vals = [_get(b, p) for p in FIELDS[area]]
    return hashlib.sha1(json.dumps(vals, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]


def strip(b: dict) -> dict:
    """Copia sin las marcas de la herencia (lo que se guarda cuando no hay madre que consultar)."""
    out = copy.deepcopy(b)
    for k in PRIVATE:
        out.pop(k, None)
    return out


def ancestors(b: dict, loader: Loader) -> list[dict]:
    """Madre, abuela… (crudas, la más cercana primero). Se para en un ciclo, en una que falta o a MAX_DEPTH."""
    out, seen, cur = [], {b.get("id")}, b
    while cur.get("parent") and len(out) < MAX_DEPTH:
        pid = cur["parent"]
        if pid in seen:
            break
        p = loader(pid)
        if p is None:
            break
        out.append(p)
        seen.add(pid)
        cur = p
    return out


def would_cycle(bid: str, parent_id: str, loader: Loader) -> bool:
    """¿Poner `parent_id` como madre de `bid` haría un ciclo (o es ella misma)?"""
    if not parent_id:
        return False
    if parent_id == bid:
        return True
    p = loader(parent_id)
    return p is not None and any(a.get("id") == bid for a in [p] + ancestors(p, loader))


def effective(b: dict, loader: Loader, _depth: int = 0) -> dict:
    """La marca con lo heredado de su madre. `loader(id)` = la marca cruda (sin herencia) o None."""
    out = strip(b)
    inh = [a for a in b.get("inherit") or [] if a in FIELDS]
    if not out.get("parent") or not inh or _depth >= MAX_DEPTH:
        return out
    chain = ancestors(b, loader)
    if not chain:
        return out
    par = effective(chain[0], loader, _depth + 1)
    if par.get("id") == b.get("id"):
        return out
    for a in inh:
        for p in FIELDS[a]:
            val = _get(par, p)
            _put(out, p, copy.deepcopy(val) if val is not None else copy.deepcopy(EMPTY[p]))
    out["_inherited"] = inh
    out["_from"] = {"id": par["id"], "name": par.get("name", "")}
    out["_sig"] = {a: _hash(out, a) for a in inh}
    return out


def own(b: dict, disk: dict | None) -> dict:
    """Lo que se guarda de una marca efectiva: lo heredado sin tocar vuelve a lo del archivo (`disk`, la marca cruda
    guardada; vacío si no hay); lo heredado que se cambió pasa a ser propio y deja de heredarse."""
    out = strip(b)
    taken, sig = b.get("_inherited") or [], b.get("_sig") or {}
    inherit = list(out.get("inherit") or [])
    for a in taken:
        if a not in inherit:          # se dejó de heredar: lo que se veía queda como copia propia
            continue
        if _hash(b, a) != sig.get(a):  # cambiado desde la submarca: ahora es suyo
            inherit.remove(a)
            continue
        for p in FIELDS[a]:
            val = _get(disk, p) if disk else None
            _put(out, p, copy.deepcopy(val) if val is not None else copy.deepcopy(EMPTY[p]))
    out["inherit"] = inherit
    return out


def inherited(b: dict) -> list[str]:
    """Partes que esta marca (efectiva) toma ahora de su madre."""
    return list(b.get("_inherited") or [])


def source(b: dict) -> dict:
    """{"id", "name"} de la madre de la que hereda, o {}."""
    return dict(b.get("_from") or {})


def default_inherit(b: dict) -> list[str]:
    """Al dar madre a una marca: hereda lo que aún no tiene (una marca nueva, todo)."""
    out = []
    for a, paths in FIELDS.items():
        empty = True
        for p in paths:
            v = _get(b, p)
            if a == "typography":
                v = (v or {}).get("families")
            elif a == "voice":
                v = [x for x in (v or {}).values() if x]
            if v:
                empty = False
        if empty:
            out.append(a)
    return out


def set_inherit(b: dict, area: str, on: bool) -> bool:
    """Activa o quita la herencia de una parte. Devuelve si cambió."""
    if area not in BM.INHERIT or not b.get("parent"):
        return False
    cur = list(b.get("inherit") or [])
    if on == (area in cur):
        return False
    b["inherit"] = cur + [area] if on else [a for a in cur if a != area]
    return True


def tree(rows: list[dict]) -> list[tuple[int, dict]]:
    """Las marcas (resúmenes de `store.list_brands`) en árbol: [(profundidad, fila)], madres antes que hijas."""
    ids = {r["id"] for r in rows}
    by: dict[str, list] = {}
    for r in rows:
        by.setdefault(r.get("parent") if r.get("parent") in ids else "", []).append(r)
    out, seen = [], set()

    def add(pid: str, depth: int) -> None:
        for r in sorted(by.get(pid, []), key=lambda r: r["name"].lower()):
            if r["id"] in seen:
                continue
            seen.add(r["id"])
            out.append((depth, r))
            add(r["id"], depth + 1)
    add("", 0)
    out += [(0, r) for r in rows if r["id"] not in seen]   # ciclos guardados a mano: al final, sin perderlas
    return out
