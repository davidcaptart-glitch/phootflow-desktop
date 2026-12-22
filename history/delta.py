"""Diferencias JSON reversibles entre dos estados de un documento (sin Qt).

`diff(a, b)` → lista de operaciones; `apply(doc, ops)` lleva `a` a `b` y `revert(doc, ops)` `b` a `a`. Los estados son
lo que dan los historiales de los módulos (dict/list/str/números/bool/None, como json.loads). Nunca se modifica el
documento de entrada: se devuelve otro.

Operaciones (listas, para que el JSON sea corto):
    ["s", ruta, viejo, nuevo]                 poner una clave de un dict (viejo/nuevo = MISSING si no estaba)
    ["l", ruta, i, viejos, nuevos]            sustituir el tramo lista[i:i+len(viejos)] por `nuevos`
    ["r", viejo, nuevo]                       sustituir la raíz
La ruta es la lista de claves e índices hasta el contenedor. Las listas se comparan quitando lo igual del principio y
del final; si queda un solo elemento a cada lado y es del mismo tipo contenedor, se baja dentro (mover una capa en un
documento de 300 elementos cuesta lo que la capa, no la página).
"""
from __future__ import annotations

import copy

MISSING = {"$missing": 1}        # marca de «la clave no estaba» (se escribe tal cual en el JSON)


def _missing(v) -> bool:
    return isinstance(v, dict) and v == MISSING


def diff(a, b, path=None) -> list:
    path = [] if path is None else path
    out: list = []
    _diff(a, b, path, out)
    return out


def _diff(a, b, path, out) -> None:
    if a == b and type(a) is type(b):
        return
    if isinstance(a, dict) and isinstance(b, dict):
        for k in a:
            if k not in b:
                out.append(["s", path, k, a[k], MISSING])
        for k, v in b.items():
            if k not in a:
                out.append(["s", path, k, MISSING, v])
            elif not (a[k] == v and type(a[k]) is type(v)):
                if isinstance(v, (dict, list)) and type(a[k]) is type(v):
                    _diff(a[k], v, path + [k], out)
                else:
                    out.append(["s", path, k, a[k], v])
        return
    if isinstance(a, list) and isinstance(b, list):
        n = min(len(a), len(b))
        i = 0
        while i < n and a[i] == b[i] and type(a[i]) is type(b[i]):
            i += 1
        j = 0
        while j < n - i and a[-1 - j] == b[-1 - j] and type(a[-1 - j]) is type(b[-1 - j]):
            j += 1
        old, new = a[i:len(a) - j], b[i:len(b) - j]
        if len(old) == len(new) and old and all(isinstance(x, (dict, list)) and type(x) is type(y)
                                                for x, y in zip(old, new)) and len(old) <= 8:
            for k, (x, y) in enumerate(zip(old, new)):
                _diff(x, y, path + [i + k], out)
            return
        out.append(["l", path, i, old, new])
        return
    if not path:
        out.append(["r", a, b])
    else:   # tipos distintos bajo una clave/índice: lo resuelve quien llama (no llega aquí salvo en la raíz)
        out.append(["r", a, b])


def _at(doc, path):
    for k in path:
        doc = doc[k]
    return doc


def _run(doc, ops, forward: bool):
    doc = copy.deepcopy(doc)
    seq = ops if forward else list(reversed(ops))
    for op in seq:
        kind = op[0]
        if kind == "r":
            doc = copy.deepcopy(op[2] if forward else op[1])
            continue
        c = _at(doc, op[1])
        if kind == "s":
            v = op[4] if forward else op[3]
            if _missing(v):
                c.pop(op[2], None)
            else:
                c[op[2]] = copy.deepcopy(v)
        elif kind == "l":
            i, old, new = op[2], op[3], op[4]
            take, put = (old, new) if forward else (new, old)
            c[i:i + len(take)] = copy.deepcopy(put)
        else:
            raise ValueError(f"operación desconocida: {kind}")
    return doc


def apply(doc, ops):
    """El estado siguiente (`a` + ops = `b`)."""
    return _run(doc, ops, True)


def revert(doc, ops):
    """El estado anterior (`b` − ops = `a`)."""
    return _run(doc, ops, False)


# ---------------------------------------------------------------------------------------------- nombre por defecto
_NOISE = {"modified", "mtime", "updated", "saved", "version", "time", "page", "sel", "selected", "view", "zoom"}
_KINDS = (  # (claves, nombre): el primero cuyas claves contengan todas las cambiadas
    ({"x", "y", "dx", "dy", "tx", "ty", "left", "top", "cx", "cy", "pos", "offset", "u", "v"}, "Mover"),
    ({"x", "y", "w", "h", "width", "height", "size", "scale", "sx", "sy", "rx", "ry", "r", "cx", "cy", "u", "v",
      "matrix", "m", "quad", "crop"}, "Cambiar el tamaño"),
    ({"rot", "angle", "rotation", "x", "y", "matrix", "m"}, "Girar"),
    ({"text", "runs", "list", "html"}, "Editar el texto"),
    ({"font", "family", "weight", "bold", "italic", "size", "k", "spacing", "line"}, "Cambiar la fuente"),
    ({"color", "fill", "stroke", "c", "colors", "bg", "background", "grad", "palette"}, "Cambiar el color"),
    ({"opacity", "alpha"}, "Cambiar la opacidad"),
    ({"visible", "hidden", "show"}, "Mostrar u ocultar"),
    ({"locked", "lock"}, "Bloquear o desbloquear"),
    ({"name", "title"}, "Cambiar el nombre"),
)


def describe(ops: list) -> str:
    """Nombre corto de un cambio sin nombre (lo hecho con el ratón): «Mover», «Añadir», «Cambiar el color»…
    Lo que no se reconoce, «Editar»."""
    keys: set = set()
    added = removed = reordered = False
    for op in ops:
        if not op:
            continue
        if op[0] == "s":
            path, k = op[1], op[2]
            if k in _NOISE or any(p in _NOISE for p in path if isinstance(p, str)):
                continue
            old, new = op[3], op[4]
            if isinstance(k, str):
                if isinstance(old, dict) and old == MISSING and isinstance(new, dict) and len(new) > 1:
                    added = True
                elif isinstance(new, dict) and new == MISSING and isinstance(old, dict) and len(old) > 1:
                    removed = True
                else:
                    keys.add(k)
        elif op[0] == "l":
            olds, news = op[3], op[4]
            objs = any(isinstance(x, (dict, list)) for x in list(olds) + list(news))
            if len(news) > len(olds) and objs:
                added = True
            elif len(olds) > len(news) and objs:
                removed = True
            elif objs:
                reordered = True
            else:
                keys.add(op[1][-1] if op[1] else "")
        else:
            return "Editar"
    if added and not removed:
        return "Añadir"
    if removed and not added:
        return "Eliminar"
    if reordered and not keys:
        return "Ordenar"
    if added or removed or reordered or not keys:
        return "Editar"
    for allowed, name in _KINDS:
        if keys <= allowed:
            return name
    return "Editar"
