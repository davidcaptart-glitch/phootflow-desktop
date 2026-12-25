"""Arreglar un aviso con un clic (sin Qt ni OCCT): cambia **solo** la medida de la que habla, hasta el límite del taller, y lo comprueba.

Lo que no tiene un arreglo claro (dos garras que se juntan: ¿menos, o más finas?) no se ofrece: decide quien diseña.
"""
from __future__ import annotations

import copy
import math

from . import checks as C
from . import checks_pieces as CP
from . import gems as G
from . import pieces as PC
from . import rings as R

#       aviso: (parte, medida)
FIELD = {"band": ("band", "thick"), "prong": ("setting", "prong"), "wall": ("setting", "wall"), "seat": ("setting", "cut"), "cover": ("setting", "cover"),
         "air": ("setting", "air"), "culet": ("setting", "air"), "between": ("", "gap")}


def _up(v: float) -> float:
    return math.ceil(v * 100 - 1e-6) / 100


def _gone(ring: dict, code: str, limits: dict) -> bool:
    return not any(i.code == code and i.level != C.MISSING for i in C.ring(ring, limits))


def home(code: str) -> str:
    """En qué parte de la joya vive la medida de ese aviso."""
    k = C.base(code)[0]
    return CP.SPEC[k][0] if k in CP.SPEC else "body" if k == "band" else FIELD.get(k, ("",))[0]


def field(ring: dict, code: str) -> tuple[dict, str] | None:
    """(dónde está dentro de ese anillo, qué medida) de lo que habla el aviso; None si no es una sola medida."""
    k, gid = C.base(code)
    if PC.ours(ring) and k in CP.SPEC:
        part, key = CP.SPEC[k]
        return ring[part], key
    if PC.ours(ring) and k == "band":
        return ring["body"], "thick"
    if k not in FIELD or gid.startswith("x") or (k == "culet" and gid and G.group(ring, gid)["kind"] == "row"):
        return None
    part, key = FIELD[k]
    box = G.group(ring, gid) if gid else ring
    return (box[part] if part else box), key


def put(ring: dict, code: str, value: float) -> dict:
    """El anillo con esa medida. `ValueError` si no puede ser. Los grupos de alrededor guardan su distancia."""
    r = R.clean(ring)
    if PC.ours(r):
        box, key = field(r, code)
        box[key] = value
        return R.clean(r)
    keep = G.rooms(r)
    box, key = field(r, code)
    box[key] = value
    gid = C.base(code)[1]
    return R.clean(G.tidy(r, gid, keep) if gid and all(v >= 0 for v in keep.values()) else r)


def options(ring: dict, issue: C.Issue, limits: dict) -> list[tuple[str, dict]]:
    """Dos grupos que se tocan, o gemas que no caben en el aro: [(lo que se hace, el anillo)]. Vacío si ninguna salida vale."""
    k, who = C.base(issue.code)
    if PC.ours(ring):
        return []
    if k not in ("touch", "rim", "culet") or not who or "x" in who:                              # lo de FORMS se arregla en FORMS
        return []
    r, out = R.clean(ring), []
    gid = who.split("+")[-1]
    if k != "touch":
        if G.group(r, gid)["kind"] != "row":
            return []
        s = G.group(r, gid)["stone"]
        for w in range(math.ceil(s["w"] * 10) - 1, 4, -1):
            s.update(w=w / 10, l=w / 10)
            if _gone(r, issue.code, limits):
                return [(f"Poner {C.coma(w / 10):g} mm", R.clean(G.tidy(r, gid)))]
        return []
    if (w := G.most(r, gid)) is not None:
        small = copy.deepcopy(r)
        G.group(small, gid)["stone"].update(w=w, l=w)
        out.append((f"Poner {C.coma(w):g} mm", R.clean(small)))
    if G.group(r, gid)["kind"] == "halo" and gid != who.split("+")[0]:                          # demasiado pegado a la central
        far = copy.deepcopy(r)
        G.group(far, gid)["far"] = None
        far = R.clean(far)
        return [*out, ("Separarlo", far)] if _gone(far, issue.code, limits) else out
    if who.split("+")[0] == gid:                               # la hilera se muerde la cola: menos gemas
        g = G.group(r, gid)
        for n in range(g["count"] - 1, 0, -1):
            few = copy.deepcopy(r)
            G.group(few, gid)["count"] = n
            few = R.clean(few)
            if _gone(few, issue.code, limits):
                return [(f"Dejar {n}" + (" por lado" if G.many(r, g) == 2 * g["count"] else ""), few), *out]
        return out
    far, pairs = R.clean(G.apart(r, gid)), lambda x: {(t["a"], t["b"]) for t in G.touching(x)}  # noqa: E731
    if _gone(far, issue.code, limits) and pairs(far) < pairs(r):
        out.append(("Separarlas", far))
    return out


def fix(ring: dict, issue: C.Issue, limits: dict) -> tuple[dict, float | None] | None:
    """(anillo, medida nueva) con ese aviso resuelto; None si no se sabe o no se puede. Si no es una sola medida, la primera salida y None."""
    r = R.clean(ring)
    if issue.level == C.MISSING:
        return None
    if PC.ours(r) and issue.code in CP.SPEC:
        got = CP.fix(r, issue.code)
        return got if got and _gone(got[0], issue.code, limits) else None
    at = field(r, issue.code)
    if at is None:
        got = options(r, issue, limits)
        return (got[0][1], None) if got else None
    code, now, (lo, hi) = C.base(issue.code)[0], at[0][at[1]], (PC.ranges(r)["body", "thick"][1:3] if PC.ours(r) and at[1] == "thick" else R.RANGES[at[1]][:2])
    if code in ("band", "prong", "wall"):
        tries = [_up(issue.limit)]
    elif code == "seat":
        tries = [math.floor(issue.limit * 100 + 1e-6) / 100]
    elif code == "culet":
        tries = [R.START["prongs"]["air"]]
    elif code in ("air", "between"):
        v = _up(now + issue.limit - issue.value)
        tries = [v, v + 0.01]
    else:                                                      # lo que tapa la garra: se sube poco a poco
        tries = [x / 100 for x in range(math.ceil(now * 100), round(hi * 100) + 1)]
    for v in tries:
        if not lo <= v <= hi:
            continue
        try:
            got = put(r, issue.code, v)
        except ValueError:
            continue
        if _gone(got, issue.code, limits):
            return got, v
    return None


def fix_all(ring: dict, limits: dict, skip=()) -> dict:
    """Resuelve los que se puedan. Si arreglar uno estropea otro que estaba bien, ese no se toca."""
    r = R.clean(ring)
    for _ in range(2 * len(FIELD) * (1 + len(r["groups"]))):
        todo = [i for i in C.ring(r, limits) if i.level != C.MISSING and i.code not in skip]
        before = {i.code for i in todo}
        for i in todo:
            got = fix(r, i, limits)
            if got and {x.code for x in C.ring(got[0], limits) if x.level != C.MISSING} - set(skip) < before:
                r = got[0]
                break
        else:
            break
    return r
