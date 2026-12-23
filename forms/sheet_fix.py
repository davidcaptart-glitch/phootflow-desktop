"""Arreglar una chapa con lo que propone `sheet_check`, sin Qt (D-276). Trabaja sobre una pieza de FORMS: cada arreglo es una operación
`fix` que se ve en el árbol, se deshace sola y recuerda qué medía antes y qué mide ahora. El archivo traído no cambia.
"""
from __future__ import annotations

import math

from . import doc as D
from . import sheet_check as C

PASSES = 6                                                     # un arreglo puede destapar otro (un pliegue en pico, lo que hay detrás)


def review(engine, plan: dict, mins: dict | None = None, body: str = "", rule: dict | None = None, seconds: float = 60, cancel=None, progress=None) -> dict:
    """Lee, despliega y revisa. `ValueError` con una frase si no es una chapa o tarda demasiado."""
    from .engine import EngineError
    try:
        return engine.call("review", {**plan, "body": body, "mins": mins or {}, "rule": rule or {}}, seconds, progress, cancel)
    except EngineError as e:
        if e.code == "timeout":
            raise ValueError(f"Revisar esta pieza tarda más de {C.num(seconds)} segundos y se ha parado") from None
        if e.code != "failed":
            raise
        raise ValueError(e.detail.removeprefix("ValueError: ")) from None


def key(x: dict) -> tuple:
    """Para reconocer lo mismo en otra revisión: qué es y dónde."""
    return x["code"], [[round(v, 3) for v in p] for p in x["at3"]]


def same(a: tuple, b: tuple, near: float = 2.0) -> bool:
    return a[0] == b[0] and bool(a[1]) == bool(b[1]) and (not a[1] or any(math.dist(p, q) <= near for p in a[1] for q in b[1]))


def apply(part: dict, x: dict, option: str = "", body: str = "") -> str:
    """Añade el arreglo de una cosa a la receta (`option` = lo que ha elegido el usuario) y devuelve su operación."""
    o = x if x["group"] == "safe" else next((o for o in x.get("options", ()) if o["id"] == option), None)
    if o is None or not o.get("fix"):
        raise ValueError("Esto no se puede arreglar solo" if x["group"] == "no" else "Elige qué hacer")
    gone = option.startswith("remove") or option == "join"
    return D.add(part, "fix", name=x["what"], code=x["code"], what=x["what"], option=option, now=x["now"], want=None if gone else x["want"], count=len(x["fix"]) if x["code"] == "relief" else 0,
                 deep=x.get("deep"), at3=x["at3"], steps=o["fix"], **({"body": body} if body else {}))


def safe(engine, part: dict, plan, mins: dict | None = None, body: str = "", skip=(), cancel=None, progress=None) -> tuple[list[str], dict]:
    """Hace en `part` (una copia) todos los arreglos seguros menos los de `skip` (claves de `key`), revisando otra vez después de cada
    vuelta. `plan(part)` = la receta en números. → (operaciones añadidas, última revisión)."""
    done, last = [], review(engine, plan(part), mins, body, cancel=cancel)
    for n in range(PASSES):
        todo = [x for x in last["items"] if x["group"] == "safe" and not any(same(key(x), k) for k in skip)]
        if not todo:
            break
        first = min(C.SAFE_ORDER.index(x["code"]) for x in todo)
        added = [apply(part, x, body=body) for x in todo if C.SAFE_ORDER.index(x["code"]) == first]
        p = plan(part)
        bad = {f["feature"] for f in engine.call("rebuild", {**p, "topology": False}, None, None, cancel)["failed"]} & set(added)
        if bad:                                                # uno estorba a otro: se queda el que sale y se vuelve a mirar
            part["features"] = [f for f in part["features"] if f["id"] not in bad]
        done += [f for f in added if f not in bad]
        if len(bad) == len(added):
            break
        last = review(engine, plan(part), mins, body, cancel=cancel)
        if progress:
            progress((n + 1) / PASSES, "")
    return done, last


def done(part: dict) -> list[dict]:
    """Los arreglos que lleva la pieza, para la tabla: [{id, what, before, after, safe}]."""
    out = []
    for f in part["features"]:
        if f["type"] != "fix" or f.get("off"):
            continue
        now, want = f.get("now"), f.get("want")
        mm = (lambda v: C.num(v) + " mm")
        if f["code"] == "relief":
            before, after = "No había", f"{f['count']} de {C.num(want)} × {C.num(f['deep'])} mm"
        else:
            before, after = mm(now or 0), "Quitado" if str(f.get("option", "")).startswith("remove") else "Juntos" if f.get("option") == "join" else mm(want or 0)
        out.append({"id": f["id"], "what": f["what"], "before": before, "after": after, "safe": f["code"] in C.SAFE_ORDER})
    return out


def compare(before: dict, after: dict) -> dict:
    """Qué ha cambiado entre dos revisiones: medida abierta, medida por fuera doblada y lo que queda por revisar."""
    size = [r["unfold"]["size"] if r["unfold"] else None for r in (before, after)]
    out = [[b - a for a, b in zip(r["sheet"]["box"][:3], r["sheet"]["box"][3:])] for r in (before, after)]
    return {"open": size, "outside": out, "same_outside": max(abs(a - b) for a, b in zip(before["sheet"]["box"], after["sheet"]["box"])) < 1e-3,
            "left": [x for x in after["items"]], "fixed": [x for x in before["items"] if not any(same(key(x), key(y)) for y in after["items"])]}
