"""Reconocer operaciones en una pieza traída de otro programa (D-530), sin Qt ni OCCT. Es una **propuesta de PhootFlow** a partir de la forma,
no la historia original del archivo.

`propose(engine, pieza, id, carpeta)` no toca la pieza: devuelve otra con el cuerpo sin sus detalles y, detrás, las operaciones hechas con los
gestos de siempre (croquis con sus cotas, redondeos y chaflanes en sus aristas), o ninguna si no sale exactamente la misma pieza.

Si lo que queda sin sus detalles son bloques y vaciados rectos en una dirección de los ejes, también sale de croquis acotados (`sketch_guess`) y la
operación «import» se queda apagada. Igual si da la vuelta a un eje (una revolución). Lo que está repetido en línea, en cuadrícula o alrededor de un eje, y lo
igual a los dos lados, va una vez y con su patrón o su simetría (`repeat_guess`); si así no sale la misma pieza, cada uno en su sitio.

El cuerpo tal como se trajo no se pierde: la operación «import» guarda en `original` su archivo y sus caras. `undo` lo devuelve entero, y
`undo_one` deshace una sola operación (se vuelve a reconocer sin ella).
"""
from __future__ import annotations

import contextlib
import copy
import hashlib
import json
import math
import os
import shutil
import tempfile
import threading
import time

from sketch2d import model as M

from . import doc as D
from . import gestures as G
from . import importer as I
from . import repeat_guess as RP
from . import sketch_guess as SG
from .engine import EngineError
from .sketch_guess import nice, tidy

SECONDS = 400                                     # lo que se deja al motor como mucho; él para antes por su cuenta
STALL = 8                                         # segundos sin acabar un intento: no va a acabar
TRIES = 9
LEAVE = 5                                         # operaciones que se dejan como forma antes de rendirse
NOPE = "Lo reconocido no rehace la misma pieza: se queda como estaba"
NEAR = 5e-3                                       # mm: es la misma arista
WORDS = {"extrude": ("extrusión", "extrusiones"), "revolve": ("revolución", "revoluciones"), "tube": ("tubo", "tubos"), "sweep": ("barrido", "barridos"),
         "loft": ("transición", "transiciones"), "cut": ("corte", "cortes"), "shell": ("vaciado", "vaciados"),
         "linear": ("repetición", "repeticiones"), "mirror": ("simetría", "simetrías"),
         "fillet": ("redondeo", "redondeos"), "chamfer": ("chaflán", "chaflanes"), "hole": ("agujero", "agujeros")}
LEAD = "Es una propuesta de PhootFlow a partir de la forma, no la historia original del archivo."


class Miss(ValueError):
    """Esa operación no se puede poner en la receta: se deja como forma y se sigue con las demás."""

    def __init__(self, key: str):
        super().__init__(NOPE)
        self.key = key


def _dot(a, b) -> float:
    return sum(x * y for x, y in zip(a, b))


def can(part: dict, fid: str) -> str:
    """Por qué no se puede reconocer esta pieza ahora; vacío si se puede."""
    f = next((x for x in part["features"] if x["id"] == fid), None)
    if f is None or f["type"] != "import":
        return "Solo se reconocen las operaciones de una pieza traída de otro programa"
    if f.get("ref"):
        return "Esta es solo una referencia, no una pieza"
    if f.get("op", "new") != "new":
        return "Está unida a otra pieza: solo se reconoce una traída aparte"
    if f.get("original"):
        return "Ya están reconocidas"
    if f.get("off"):
        return "Está desactivada: actívala antes"
    if part["features"][-1]["id"] != fid:
        return "Ya hay operaciones hechas encima: se reconoce antes de empezar a cambiarla"
    return ""


def target(part: dict) -> str:
    """La pieza traída de la que se puede pedir; vacío si no hay ninguna."""
    return next((f["id"] for f in reversed(part["features"]) if f["type"] == "import" and not can(part, f["id"])), "")


def found(part: dict) -> str:
    """La pieza traída que ya tiene operaciones reconocidas."""
    return next((f["id"] for f in part["features"] if f["type"] == "import" and f.get("original")), "")


def _count(ops: list[dict]) -> dict[str, int]:
    out: dict[str, int] = {}
    for o in ops:
        k = "linear" if o["type"] == "circular" else o["type"]
        out[k] = out.get(k, 0) + o["n"]
    return out


def _list(xs: list[str]) -> str:
    return ", ".join(xs[:-1]) + " y " + xs[-1] if len(xs) > 1 else "".join(xs)


def say(ops: list[dict]) -> str:
    """«4 agujeros, 1 chaflán y 6 redondeos»."""
    c = _count(ops)
    return _list([f"{c[k]} {WORDS[k][c[k] > 1]}" for k in ("extrude", "revolve", "tube", "sweep", "loft", "cut", "shell", "hole", "chamfer", "fillet", "linear", "mirror") if c.get(k)])


def scan(engine, part: dict, fid: str, folder: str, cancel=None) -> str:
    """Lo que se ve a primera vista, sin tocar nada: «6 agujeros y 4 redondeos»; vacío si nada."""
    got = engine.call("recognize", {"path": os.path.join(folder, *D.get(part, fid)["file"].split("/")), "scan": True}, 60, None, cancel)
    some = say([{"type": k, "n": n} for k, n in got["left"].items() if n])
    way = "" if got.get("form") or got.get("path") == "loft" and got.get("turned") else got.get("path")
    body = {"tube": "un tubo", "sweep": "un barrido", "loft": "una transición"}[way] if way else "una revolución" if got.get("turned") else "extrusiones" if got.get("form") else ""
    if way in ("tube", "sweep"):                               # va entero: lo que parecen agujeros es su hueco
        some = ""
    return " ".join(x for x in (body, "con" if body and some else "", some) if x)


def left(got: dict) -> str:
    """Lo que se parece a un detalle y se queda como forma."""
    n = {k: v for k, v in (got.get("left") or {}).items() if v}
    if not n:
        return ""
    return f"Se quedan como forma: {_list([f'{v} {WORDS[k][v > 1]}' for k, v in n.items()])}, porque al rehacerlos no sale lo mismo."


# ---------------------------------------------------------------------------------------------- proponer
def propose(engine, part: dict, fid: str, folder: str, skip=(), progress=None, cancel=None, common: dict | None = None) -> dict:
    """{part, ops, left}: `ops` vacío (y `part` None) si no hay nada que reconocer. ValueError si lo reconocido no rehace la misma pieza."""
    why = can(part, fid)
    if why:
        raise ValueError(why)
    f = D.get(part, fid)
    src = os.path.join(folder, *f["file"].split("/"))
    tell = progress or (lambda *_: None)
    drop: list[str] = ["whole"] if _named(part, fid) else []   # sus colores o su material se apoyan en ese cuerpo: se queda, con sus detalles aparte
    avoid: list[str] = []                                      # lo que ya se sabe que el motor no acaba
    for _ in range(LEAVE + 1):
        got = _look(engine, {"path": src, "faces": f.get("faces"), "face_next": f.get("face_next", 1), "skip": [*skip, *drop]}, tell, cancel, avoid)
        if not got["ops"] and not got.get("whole"):
            return {"part": None, "ops": [], "left": got["left"]}
        try:
            return _put(engine, part, fid, folder, got, skip, src, tell, cancel, common)
        except Miss as e:
            drop.append(e.key)
    raise ValueError(NOPE)


def _named(part: dict, fid: str) -> bool:
    """¿Algo de la pieza, fuera de sus operaciones, nombra ese cuerpo o una de sus caras (un color, un material, un grupo)?"""
    def look(x) -> bool:
        if isinstance(x, dict):
            return any(look(k) or look(v) for k, v in x.items())
        if isinstance(x, (list, tuple)):
            return any(map(look, x))
        return isinstance(x, str) and (x == fid or x.startswith(fid + "/"))
    return any(look(v) for k, v in part.items() if k not in ("features", "id", "sources", "sizes"))


def _put(engine, part, fid, folder, got, skip, src, tell, cancel, common) -> dict:
    base = got["base"]
    file = f"{I.BODIES}/{base['sha256']}.brep"
    dst = os.path.join(folder, *file.split("/"))
    if not os.path.isfile(dst) or I._sha(dst) != base["sha256"]:
        shutil.copyfile(os.path.join(got["dir"], os.path.basename(base["file"])), dst + ".part")
        os.replace(dst + ".part", dst)
    few = _together(got["ops"])
    for k, ops_ in enumerate([few] if few == got["ops"] else [few, got["ops"]]):       # juntas las de la misma medida; si así no sale, como se encontraron
        try:
            with contextlib.suppress(ValueError):              # lo repetido, una vez y con su patrón; si así no sale, cada uno en su sitio
                new, done = _build(engine, part, fid, folder, base, ops_, got.get("whole") or [], skip, src, tell, cancel, common, True, got.get("box"))
                return {"part": new, "ops": done, "left": got["left"]}
            new, done = _build(engine, part, fid, folder, base, ops_, got.get("whole") or [], skip, src, tell, cancel, common)
            return {"part": new, "ops": done, "left": got["left"]}
        except ValueError as e:
            alone = isinstance(e, Miss) and sum(o["key"] == e.key for o in got["ops"]) == 1      # no era por haberlas juntado
            if k or few == got["ops"] or alone:
                raise
    raise AssertionError


def _together(found_: list[dict]) -> list[dict]:
    """Los redondeos o los chaflanes seguidos de la misma medida, en una sola operación."""
    out: list[dict] = []
    for o in found_:
        if out and o["type"] in ("fillet", "chamfer") and (out[-1]["type"], out[-1]["size"]) == (o["type"], o["size"]):
            out[-1] = {**out[-1], "edges": out[-1]["edges"] + o["edges"], "n": out[-1]["n"] + o["n"]}
        else:
            out.append(o)
    return out


def _build(engine, part, fid, folder, base, found_, whole, skip, src, tell, cancel, common, rep: bool = False, box=None) -> tuple[dict, list[dict]]:
    """(la pieza con esas operaciones, lo que son), comprobada contra la original."""
    new, f, body = copy.deepcopy(part), D.get(part, fid), fid
    file = f"{I.BODIES}/{base['sha256']}.brep"
    g = D.get(new, fid)
    g["original"] = {k: copy.deepcopy(f[k]) for k in ("file", "faces", "face_next") if k in f}
    if skip:
        g["skip"] = list(skip)
    g.update(file=file, faces=base["faces"], face_next=base["face_next"])
    done = []
    if whole:                                                   # la forma entera sale de croquis: la que se trajo se guarda, pero ya no hace falta
        g["off"] = True
        for op in whole:
            n = len(new["features"])
            try:
                if op["type"] in ("tube", "sweep", "loft"):
                    _write_path(new, op)
                    sid = ""
                else:
                    sk, sid = _sketch(new, op, op.get("axis"))
                if not sid:
                    pass
                elif op["type"] == "revolve":
                    D.add(new, "revolve", sketch=sid, op="new", axis=SG.on_axis(sk, op["axis"]), angle=360)
                else:
                    D.add(new, "extrude", sketch=sid, op=op["op"], distance=nice(op["distance"]))
            except ValueError:
                raise Miss("whole") from None
            for x in new["features"][n:]:
                x["found"] = True
            new["features"][-1]["seen"] = "whole"
            done.append({"id": new["features"][-1]["id"], "type": op["type"], "size": nice(op["size"]), "n": 1})
        body = done[0]["id"]
    twins = RP.pairs([o if "mir " + o["key"] not in skip else {**o, "type": ""} for o in found_], box) if rep else {}
    for i, op in enumerate(found_):
        if i in twins:                                         # la pone la simetría de la otra
            continue
        tell(0.8 + 0.18 * i / len(found_), "Escribir las operaciones")
        r = engine.call("rebuild", {"steps": D.plan(new, common=common, files=folder)["steps"], "topology": True}, SECONDS, None, cancel)
        if r["failed"]:
            raise Miss(found_[i - 1]["key"]) if i else Miss("whole") if whole else ValueError(NOPE)
        n = len(new["features"])
        try:
            more = RP.within(op, r["topology"], box) if rep and "rep " + op["key"] not in skip else None
            _write(new, _first(op, more), r["topology"], fid)
        except (ValueError, G.GestureError):
            raise Miss(op["key"]) from None
        last = new["features"][-1]
        last["seen"] = op["key"]
        flip = next((m for a, m in twins.values() if a == i), None)
        done.append({"id": last["id"], "type": "extrude" if op["type"] == "add" else op["type"], "size": op["size"], "n": op["n"] * (2 if flip else 1)})
        of = [last["id"]]
        for m, key in ((more, "rep "), (flip, "mir ")):
            if m:
                of.append(D.add(new, m["type"], of=list(of), **{k: v for k, v in m.items() if k not in ("type", "first", "center")}))
                new["features"][-1]["seen"] = key + op["key"]
                done.append({"id": of[-1], "type": m["type"], "size": m.get("count", 2), "n": 1})
        for x in new["features"][n:]:
            x["found"] = True
    tell(0.98, "Comparar con la original")
    r = engine.call("compare", {"steps": D.plan(new, common=common, files=folder)["steps"], "body": body, "path": src}, SECONDS, None, cancel)
    if r["failed"]:                                            # la última no se había probado
        raise Miss(found_[-1]["key"] if found_ else "whole")
    if not r["same"]:
        raise Miss("whole") if whole else ValueError(NOPE)
    D.get(new, fid)["mark"] = _mark(new)
    return new, done


def _look(engine, data: dict, tell, cancel, avoid: list[str]) -> dict:
    """Lo que se reconoce. Con algunas formas el motor entra en un bucle del que no sale, o se cae: si lleva `STALL` segundos con lo mismo, se
    vuelve a empezar sin eso (y a la segunda, sin nada de esa medida)."""
    fd, log = tempfile.mkstemp(suffix=".txt")
    os.close(fd)
    slow = STALL + len(data.get("faces") or ()) / 40
    try:
        for _ in range(TRIES):
            open(log, "w").close()
            stop, done, last = threading.Event(), threading.Event(), [time.monotonic(), ""]

            def watch():
                while not done.wait(0.1):
                    try:
                        with open(log, encoding="utf-8") as f:
                            now = f.read()
                    except OSError:
                        continue
                    if now != last[1]:
                        last[:] = time.monotonic(), now
                    if cancel is not None and cancel.is_set() or now and time.monotonic() - last[0] > slow:
                        stop.set()
                        return
            t = threading.Thread(target=watch, daemon=True)
            t.start()
            try:
                return engine.call("recognize", {**data, "avoid": avoid, "log": log}, SECONDS, lambda v, t="": tell(0.8 * v, t), stop)
            except EngineError as e:
                with open(log, encoding="utf-8") as f:
                    at = f.read() or (last[1] if stop.is_set() else "")      # pudo acabar ese intento justo al pararlo
                if cancel is not None and cancel.is_set() or e.code not in ("cancelled", "crashed") or not at:
                    raise
                key = at.rsplit(" ", 1)[0]
                avoid.append(key if sum(x.startswith(key + " ") for x in avoid) else at)
            finally:
                done.set()
                t.join()
        raise ValueError("El motor no puede con los detalles de esta pieza: se queda como estaba")
    finally:
        with contextlib.suppress(OSError):
            os.remove(log)


def _first(op: dict, more: dict | None) -> dict:
    """La operación con solo la primera de las repetidas; las demás las pone su patrón."""
    if more is None:
        return op
    if op["type"] != "hole":
        return {**op, "loops": [op["loops"][more["first"]]]}
    return {**op, "at": [op["at"][more["first"]]], "hub": more.get("center")}


def _write(part: dict, op: dict, tp: dict, fid: str) -> None:
    """La operación en la receta, con los gestos de siempre y lo que se ve en la pieza de ese momento."""
    if op["type"] in ("fillet", "chamfer"):
        got = []
        for mid, _long in op["edges"]:
            near = [e for e in tp["edges"] if math.dist(e["mid"], mid) < NEAR] or [e for e in tp["edges"] if _on(e, mid)]
            if len(near) != 1 or (near[0].get("ref") or {}).get("twins"):      # hay otra igual: después no se sabría cuál era
                raise ValueError(NOPE)
            if near[0] not in got:
                got.append(near[0])
        (G.round_edges if op["type"] == "fillet" else G.bevel)(part, got, nice(op["size"]))
        return
    n, at = op["normal"], op["at"]
    flat = [f for f in tp["faces"] if f.get("frame") and f.get("ref") and _dot(f["frame"]["n"], n) > 1 - 1e-4
            and abs(_dot([a - b for a, b in zip(f["frame"]["o"], at[0])], n)) < NEAR]
    if not flat:
        raise ValueError(NOPE)
    face = max(flat, key=lambda f: f["area"])
    if op["type"] == "shell":
        face = min(flat, key=lambda f: math.dist(f["center"], at[0]))
        if math.dist(face["center"], at[0]) > NEAR:
            raise ValueError(NOPE)
        G.hollow(part, [face], nice(op["size"]))
        return
    if op["type"] in ("add", "cut"):                           # lo que sale o entra de esa cara
        sk = SG.relate(SG.draw([[_moved(s, op["frame"], face["frame"]) for s in lp] for lp in op["loops"]]))
        deep = op["distance"]
        D.add(part, "extrude", sketch=D.add(part, "sketch", plane=G._plane(face), sketch=sk), op=op["type"], **({"distance": -1.0, "through": True} if deep is None else {"distance": nice(deep)}))
        return
    fr, sk = face["frame"], M.new_sketch()
    ps = [[tidy(_dot([a - b for a, b in zip(p, fr["o"])], fr[k])) for k in "xy"] for p in ([op["hub"]] if op.get("hub") else []) + list(at)]      # en un círculo, su centro: la distancia a él se cambia
    ids = [M.add_point(sk, *p, construction=bool(op.get("hub")) and not i) for i, p in enumerate(ps)]
    M.add_constraint(sk, "fixed", [ids[0]])
    for i, p in zip(ids[1:], ps[1:]):                          # las demás, a su distancia de la primera: cotas que se pueden cambiar
        for kind, line, c in (("horizontal", "vertical", 0), ("vertical", "horizontal", 1)):
            if abs(p[c] - ps[0][c]) < 1e-6:
                M.add_constraint(sk, line, [ids[0], i])
            else:
                M.add_dim(sk, kind, [ids[0], i], at=((p[0] + ps[0][0]) / 2, (p[1] + ps[0][1]) / 2), driving=True)
    D.add(part, "hole", sketch=D.add(part, "sketch", plane=G._plane(face), sketch=sk), diameter=nice(op["size"]),
          depth=None if op["depth"] is None else nice(op["depth"]), **({"centers": ids[1:]} if op.get("hub") else {}))


def _sketch(part: dict, x: dict, axis=None) -> tuple[dict, str]:
    """(el croquis acotado de esos contornos, su operación)"""
    sk = SG.relate(SG.draw(x["loops"], axis))
    return sk, D.add(part, "sketch", plane=x["plane"], sketch=sk, **({"offset": nice(x["offset"])} if abs(x["offset"]) > 1e-9 else {}))


def _write_path(part: dict, op: dict) -> None:
    """Un tubo, un barrido o una transición (tanda 4)."""
    if op["type"] == "loft":
        D.add(part, "loft", op="new", ruled=True, sections=[{"sketch": _sketch(part, x)[1]} for x in op["sections"]])
    elif op["type"] == "sweep":
        D.add(part, "sweep", op="new", profile={"sketch": _sketch(part, op)[1]}, sketch=_sketch(part, op["path"])[1])
    else:
        size = {"diameter": nice(op["size"]), **({"wall": nice(op["wall"])} if op["wall"] else {})}
        if op.get("loops"):
            D.add(part, "tube", op="new", sketch=_sketch(part, op)[1], **size)
            return
        rs = [nice(r) for r in op["bends"]]
        base = max(rs, key=rs.count)
        D.add(part, "tube", op="new", points=[[nice(c) for c in p] for p in op["points"]], bend=base, bends={str(k): r for k, r in enumerate(rs, 2) if r != base}, **size)


def _on(e: dict, p) -> bool:
    """¿Pasa la arista por ese punto? (la misma, en más o menos tramos)"""
    a, b = e["ends"]
    if e["kind"] == "line":
        return abs(math.dist(a, p) + math.dist(p, b) - math.dist(a, b)) < 1e-6
    if e["kind"] == "circle" and math.dist(a, b) < 1e-6:       # entera
        v, w = [x - y for x, y in zip(a, e["center"])], [x - y for x, y in zip(e["mid"], e["center"])]
        q = [x - y for x, y in zip(p, e["center"])]
        r = e["radius"]
        k = [v[1] * w[2] - v[2] * w[1], v[2] * w[0] - v[0] * w[2], v[0] * w[1] - v[1] * w[0]]
        return abs(math.sqrt(_dot(q, q)) - r) < NEAR and math.dist(v, [-x for x in w]) < NEAR and abs(_dot(k, q)) < 1 + r and abs(sum(
            (x - (_dot(q, v) / r / r) * y) ** 2 for x, y in zip(q, v)) - (r * r - (_dot(q, v) / r) ** 2)) < NEAR * r
    return False


def _moved(s: dict, a: dict, b: dict) -> dict:
    """Un tramo de contorno, de las medidas de un plano a las de otro con el mismo lado de fuera."""
    def go(p):
        w = [a["o"][k] + p[0] * a["x"][k] + p[1] * a["y"][k] - b["o"][k] for k in range(3)]
        return _dot(w, b["x"]), _dot(w, b["y"])
    return {**s, **{k: go(s[k]) for k in ("a", "b", "c") if k in s}}


# ---------------------------------------------------------------------------------------------- deshacer
def _mine(part: dict) -> list[dict]:
    return [f for f in part["features"] if f.get("found")]


def ops(part: dict) -> list[dict]:
    """Las reconocidas que siguen en la receta: [{id, type, size, n}]."""
    out = []
    for f in _mine(part):
        if f["type"] in WORDS or f["type"] == "circular":
            n = len(f.get("centers") or [e for e in D.get(part, f["sketch"])["sketch"]["entities"] if e["type"] == "point"]) if f["type"] == "hole" else len(f.get("edges") or "1")
            for x in _mine(part):
                if x["type"] in ("linear", "circular", "mirror") and x["of"][0] == f["id"]:
                    n *= x["count"] * x.get("count2", 1) if x["type"] != "mirror" else 2
            out.append({"id": f["id"], "type": "cut" if f.get("op") == "cut" else f["type"], "size": f.get("diameter", f.get("radius", f.get("distance", f.get("thickness", f.get("count"))))), "n": n})
    return out


def is_repeat(f: dict) -> bool:
    """¿Es la repetición o la simetría de otras reconocidas? Deshacerla las deja a todas, cada una en su sitio."""
    return str(f.get("seen", "")).startswith(("rep ", "mir "))


def _mark(part: dict) -> str:
    return hashlib.sha1(json.dumps(_mine(part), sort_keys=True).encode()).hexdigest()[:16]


def touched(part: dict) -> bool:
    """¿Se ha cambiado algo de lo reconocido (una medida, un croquis, una operación quitada)? Al deshacer se pierde: se avisa."""
    fid = found(part)
    return bool(fid) and D.get(part, fid).get("mark") != _mark(part)


def later(part: dict, fid: str) -> list[dict]:
    """Lo que has hecho tú encima de lo reconocido: deshacerlo todo lo quitaría."""
    k = next(i for i, f in enumerate(part["features"]) if f["id"] == fid)
    return [f for f in part["features"][k + 1:] if not f.get("found")]


def undo(part: dict, fid: str) -> None:
    """La pieza, otra vez tal como se trajo. Lo hecho encima se apoyaría en caras que ya no están: por eso no se deja si lo hay."""
    f = D.get(part, fid)
    if not f.get("original"):
        raise ValueError("Esta pieza no tiene operaciones reconocidas")
    if later(part, fid):
        raise ValueError("Has hecho operaciones encima. Quítalas antes, o usa Ctrl+Z")
    part["features"] = [x for x in part["features"] if not x.get("found")]
    f.update(f.pop("original"))
    for k in ("skip", "mark", "off"):
        f.pop(k, None)


def undo_one(engine, part: dict, one: str, folder: str, progress=None, cancel=None, common: dict | None = None, package: str = "") -> dict:
    """Como `propose`, sin esa operación: vuelve a ser forma y las demás siguen."""
    fid = found(part)
    f = D.get(part, one)
    if not fid or not f.get("seen"):
        raise ValueError("Esa no es una operación reconocida")
    skip = [*D.get(part, fid).get("skip", []), f["seen"]]
    new = copy.deepcopy(part)
    undo(new, fid)                                             # como se trajo; si su cuerpo guardado se ha perdido, se recupera
    I.mend(engine, new, folder, package, cancel=cancel)
    got = propose(engine, new, fid, folder, skip, progress, cancel, common)
    if got["part"] is None:                                    # era la única: queda la pieza como se trajo
        got["part"] = new
    return got
