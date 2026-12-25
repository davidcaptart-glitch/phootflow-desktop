"""Lo retocado en GRAPHICS vuelve al pack (D-406). Sin ventanas.

Al abrir una pieza en GRAPHICS se guarda su diseño y, en el pack, lo que se abrió (`link`: ruta y elementos tal como
salieron). Al volver (`pull`):

- un texto cambiado en un hueco de texto pasa a ser «a mano» en ese hueco (`engine.set_hand`): vale en las tres
  medidas y un dato nuevo de SPORTS ya no lo pisa;
- cualquier otro cambio (mover, color, letra, formas añadidas o quitadas, otra foto) deja esa pieza en esa medida
  con el diseño retocado (`free`). Lo que el usuario no tocó de ella se sigue poniendo al día con los datos
  (`apply`). Con otro estilo no se ve (se pinta con el nuevo) y vuelve al elegir otra vez aquel; `drop` lo quita.

Lo único que no vuelve: páginas nuevas añadidas en GRAPHICS (la pieza es una página). Se dice antes de abrir
(`BEFORE_OPEN`).
"""
from __future__ import annotations

import copy
import os

import graphics_engine as G
from packs import engine as PE

BEFORE_OPEN = ("Lo que cambies en esta pieza vuelve al pack. Los textos que cambies quedan «a mano» en las tres "
               "medidas y un dato nuevo de SPORTS ya no los cambia. Si cambias otra cosa (sitio, color, formas, otra "
               "foto), esta medida se queda con tu diseño y los datos le siguen llegando; con otro estilo no se ve, y vuelve "
               "si eliges otra vez este. "
               "Una página nueva que añadas en GRAPHICS no vuelve.")
_KEEP = ("text", "path", "fx", "fy")               # lo que se pone al día con los datos si el usuario no lo tocó
_SKIP = {"id", "pack", "modified"}


def key(pid: str, size: str) -> str:
    return f"{pid}/{size}"


def entries(pack: dict) -> dict:
    return pack.setdefault("graphics", {})


def entry(pack: dict, pid: str, size: str) -> dict | None:
    return entries(pack).get(key(pid, size))


def link(pack: dict, pid: str, size: str, path: str) -> dict:
    """Apunta la pieza abierta en GRAPHICS (llamar justo después de guardar su diseño)."""
    d = G.load(path)
    old = entry(pack, pid, size) or {}
    e = {"path": path, "style": pack.get("style", ""), "base": copy.deepcopy(d["elements"]),
         "seen": os.path.getmtime(path), "free": bool(old.get("free")) and old.get("path") == path}
    entries(pack)[key(pid, size)] = e
    return e


def _tag(el: dict) -> dict:
    return el.get("pack") or {}


def _same(a: dict, b: dict) -> bool:
    """Igual salvo lo que no cuenta: el id, la etiqueta y claves vacías que GRAPHICS añade al abrir."""
    for k in set(a) | set(b):
        if k in _SKIP:
            continue
        va, vb = a.get(k), b.get(k)
        if va != vb and not (k not in a and not vb) and not (k not in b and not va):
            return False
    return True


def _text_slot(st: dict, piece: str, size: str, el: dict) -> str | None:
    """El hueco de texto de un elemento si un texto nuevo cabe como «a mano» en él (capa de texto sin más datos)."""
    from packs import styles as ST
    t = _tag(el)
    if not t.get("slot") or el.get("type") != "text":
        return None
    layers, _ = ST.layers(st, piece, size)
    i = t.get("layer")
    if not isinstance(i, int) or i >= len(layers):
        return None
    L = layers[i]
    if L.get("type") != "text" or L.get("format", "{value}").replace("{value}", "") or L.get("text"):
        return None
    return t["slot"]


def pull(pack: dict, pid: str, size: str, st: dict, force: bool = False) -> dict:
    """Trae lo retocado. Devuelve {"changed", "hand": [huecos], "free", "missing"}; sin cambios nuevos, nada."""
    out = {"changed": False, "hand": [], "free": False, "missing": False}
    e = entry(pack, pid, size)
    if not e:
        return out
    if not os.path.exists(e["path"]):
        out["missing"] = True
        return out
    mt = os.path.getmtime(e["path"])
    if not force and mt <= e.get("seen", 0):
        out["free"] = bool(e.get("free"))
        return out
    try:
        d2 = G.load(e["path"])
    except (OSError, ValueError):
        out["missing"] = True
        return out
    e["seen"] = mt
    base = {b["id"]: b for b in e["base"]}
    now = {x["id"]: x for x in d2["elements"]}
    free = bool(e.get("free"))
    for bid, b in base.items():
        x = now.get(bid)
        if x is None:
            free = True                                            # quitado
            continue
        if _same(b, x):
            continue
        only_text = _same(dict(b, text=x.get("text")), x)
        sid = _text_slot(st, pid, size, b) if only_text else None
        if sid:
            if PE.value(pack, pid, sid) != x.get("text") and str(PE.value(pack, pid, sid)).upper() != x.get("text"):
                PE.set_hand(pack, pid, sid, x.get("text", ""))
                out["hand"].append(sid)
            b["text"] = x.get("text")                              # absorbido: ya no cuenta como cambio
        else:
            free = True
    if any(i not in base for i in now):
        free = True                                                # añadido
    e["free"] = free
    out.update(changed=bool(out["hand"]) or free, free=free)
    PE._touch(pack)
    return out


def pull_all(pack: dict, style_of) -> list[tuple[str, str, dict]]:
    """Todas las piezas abiertas en GRAPHICS que cambiaron desde la última vez."""
    out = []
    for k in list(entries(pack)):
        pid, size = k.split("/", 1)
        if pid in pack.get("pieces", {}):
            r = pull(pack, pid, size, style_of(entries(pack)[k].get("style") or pack.get("style")))
            if r["changed"] or r["missing"]:
                out.append((pid, size, r))
    return out


def retouched(pack: dict, pid: str, size: str) -> bool:
    e = entry(pack, pid, size)
    return bool(e and e.get("free") and os.path.exists(e["path"]))


def apply(pack: dict, pid: str, size: str, fresh: dict) -> dict | None:
    """El diseño retocado de esa pieza y medida, puesto al día: lo que el usuario no tocó (textos, fotos) toma lo de
    `fresh` (la pieza recién pintada con los datos de ahora). None si no hay retoque que valga (otro estilo, sin
    archivo)."""
    e = entry(pack, pid, size)
    if not (e and e.get("free")) or e.get("style") != pack.get("style") or not os.path.exists(e["path"]):
        return None
    try:
        d2 = G.load(e["path"])
    except (OSError, ValueError):
        return None
    base = {b["id"]: b for b in e["base"]}

    def by_layer(els):
        seen, out = {}, {}
        for x in els:
            t = _tag(x)
            if "layer" not in t:
                continue
            n = seen.get(t["layer"], 0)
            seen[t["layer"]] = n + 1
            out[x["id"]] = (t["layer"], n)
        return out
    bpos = by_layer(e["base"])
    fpos = by_layer(fresh["elements"])
    fmap = {fpos[x["id"]]: x for x in fresh["elements"] if x["id"] in fpos}
    gone: set[str] = set()
    for x in d2["elements"]:
        b = base.get(x["id"])
        if not b or x["id"] not in bpos:
            continue
        f = fmap.get(bpos[x["id"]])
        if f is None:
            if x.get("path") and x["path"] == b.get("path"):
                gone.add(x["id"])                              # la pieza ya no lleva esa foto
            continue
        for k in _KEEP:
            if k in x and x.get(k) == b.get(k) and k in f:
                x[k] = f[k]
    no = {os.path.normcase(x) for kv in (pack.get("blocked") or {}).items() for x in kv if x}     # sin permiso, hoy
    d2["elements"] = [x for x in d2["elements"] if x["id"] not in gone
                      and not (x.get("path") and os.path.normcase(str(x["path"])) in no)]
    d2["pack"] = fresh.get("pack")
    G.sync_page(d2)
    return d2


def drop(pack: dict, pid: str, size: str) -> None:
    """«Volver a como era»: la pieza en esa medida vuelve a pintarse con el estilo (los textos a mano siguen)."""
    entries(pack).pop(key(pid, size), None)
    PE._touch(pack)
