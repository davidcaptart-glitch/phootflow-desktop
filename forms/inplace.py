"""Editar una pieza dentro de su ensamblaje (D-301, lámina «FormsEditar»), sin Qt.

Mientras se edita no se toca nada: ni el ensamblaje ni la pieza. Se trabaja en una carpeta aparte del ensamblaje,

    <ensamblaje>/editando/borrador.json     lo que se lleva hecho y de dónde se partió
                         /cuerpos/          lo importado que usa

que se guarda sola. `cancel` la quita y todo queda igual, byte a byte. Si PhootFlow se cierra a medias, `pending` la encuentra. `finish` es un solo
paso del ensamblaje: primero lo cambia en memoria, después guarda la pieza, luego el ensamblaje y al final quita el borrador; un corte en medio se
arregla volviendo a terminar. Si la pieza de FORMS ha cambiado mientras tanto en otro sitio, `Conflict`: no se pisa, se elige.

Lo importado (STEP, IGES) no se convierte en otra cosa: lo que se hace va encima, en la receta que guarda el ensamblaje, y el archivo no se toca.
"""
from __future__ import annotations

import copy
import json
import os
import re
import shutil
import time
from dataclasses import dataclass, field

from . import assembly as A
from . import doc as D
from . import importer as IM
from . import store as ST

FOLDER, FILE, VERSION = "editando", "borrador.json", 1
NEW, OVER = "new", "over"                                       # con la original cambiada: como pieza nueva, o encima de la otra


class Conflict(ValueError):
    """La pieza original no es la que era al empezar. `state` = changed | missing | damaged."""

    def __init__(self, state: str, name: str):
        self.state = state
        super().__init__(f"«{name}» " + {"changed": "se ha cambiado en otro sitio mientras la editabas aquí",
                                         "missing": "ya no está en FORMS", "damaged": "no se puede leer en FORMS"}[state] + ".")


@dataclass
class Done:
    """Lo que ha hecho `finish`. `part` = la pieza del ensamblaje que ha quedado."""
    changed: bool
    part: str = ""
    form: str = ""                                               # la pieza de FORMS que se ha guardado
    before: dict | None = None                                   # cómo estaba esa pieza; None si es nueva
    mine: str = ""
    copies: list[str] = field(default_factory=list)


def folder(cfg: str, aid: str) -> str:
    return os.path.join(A.STORE.project_dir(cfg, aid), FOLDER)


def _bodies(parts: list[dict]) -> list[str]:
    return [x for p in parts for f in p.get("features", ()) if f.get("type") in ("import", "stick") for x in IM.files(f)]


def _bring(names: list[str], src: str, dst: str) -> None:
    """Copia los cuerpos importados que falten, comprobando su huella."""
    for name in names:
        if not re.fullmatch(IM.BODIES + r"/[0-9a-f]{64}\.brep", name):
            raise ValueError("La pieza tiene un cuerpo importado mal apuntado")
        a, b = os.path.join(src, *name.split("/")), os.path.join(dst, *name.split("/"))
        if A._good(b):
            continue
        if not A._good(a):
            raise ValueError("A la pieza le falta un cuerpo importado, o está dañado")
        os.makedirs(os.path.dirname(b), exist_ok=True)
        shutil.copyfile(a, b + ".part")
        os.replace(b + ".part", b)


def _what(doc: dict) -> str:
    """La huella de una pieza de FORMS: todo menos cuándo se guardó."""
    return A._sig({k: v for k, v in doc.items() if k not in ("modified", "autosaved")})


def _shape(doc: dict) -> str:
    return A._sig(A._recipe(D.first(doc), doc["params"]))


def _now(cfg: str, fid: str) -> tuple[str, dict | None]:
    """(estado, documento) de una pieza de FORMS en el disco."""
    path = ST.STORE.path_of(cfg, fid)
    if not os.path.isfile(path):
        return "missing", None
    try:
        return "ok", ST.STORE.read(path)
    except (OSError, ValueError, TypeError, KeyError):
        return "damaged", None


# ---------------------------------------------------------------------------------------------- empezar
def copies(doc: dict, cid: str) -> list[str]:
    """Las copias de la misma pieza, esa incluida."""
    pid = A.item(doc, "copies", cid)["part"]
    return [c["id"] for c in doc["copies"] if c["part"] == pid]


def before(cfg: str, doc: dict, cid: str) -> str:
    """¿Se puede editar la de FORMS tal cual? ok, o changed | missing | damaged: entonces se trae antes la de ahora o se hace una nueva."""
    p = A.item(doc, "parts", A.item(doc, "copies", cid)["part"])
    return A.state(cfg, p) if (p.get("link") or {}).get("kind") == "form" else "ok"


def start(cfg: str, doc: dict, cid: str, only: bool = False, name: str = "") -> dict:
    """El borrador para editar la pieza de esa copia. `only` = solo esa: será otra pieza, con `name`."""
    pid = A.item(doc, "copies", cid)["part"]
    p, home = A.item(doc, "parts", pid), A.STORE.project_dir(cfg, doc["id"])
    ln = p.get("link") or {"kind": "own"}
    if ln["kind"] == "form" and not only:
        st = before(cfg, doc, cid)
        if st != "ok":
            raise Conflict(st, p["name"])
        work, src = _now(cfg, ln["id"])[1], ST.STORE.project_dir(cfg, ln["id"])
        origin = _what(work)
    else:
        r = A.recipe(doc, home, pid)
        part = {k: v for k, v in copy.deepcopy(r["part"]).items() if k != "laser"}
        part.update(id="p1", name=name or p["name"])
        work = D.new_form(name or p["name"])
        work.update(params=copy.deepcopy(r["params"]), parts=[D.clean_part(part)])
        if "weld" in part:
            work["kind"] = "weld"
        work, src, origin = D.clean(work), home, ""
    dst = folder(cfg, doc["id"])
    shutil.rmtree(dst, True)
    _bring(_bodies(work["parts"]), src, dst)
    draft = {"v": VERSION, "asm": doc["id"], "copy": cid, "part": pid, "only": bool(only), "kind": ln["kind"], "link": copy.deepcopy(p.get("link")),
             "origin": origin, "first": work, "doc": copy.deepcopy(work), "steps": 0, "when": time.time()}
    keep(cfg, draft)
    return draft


def keep(cfg: str, draft: dict) -> None:
    """Lo que se lleva hecho, al disco, entero o nada."""
    path = os.path.join(folder(cfg, draft["asm"]), FILE)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".part", "w", encoding="utf-8") as f:
        json.dump(draft, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(path + ".part", path)


def pending(cfg: str, doc: dict) -> dict | None:
    """Lo que se quedó a medias en este ensamblaje, si se puede seguir."""
    path = os.path.join(folder(cfg, doc["id"]), FILE)
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        if d["v"] != VERSION or d["asm"] != doc["id"] or A.item(doc, "copies", d["copy"])["part"] != d["part"]:
            return None
        A.item(doc, "parts", d["part"])
        d["first"], d["doc"] = D.clean(d["first"]), D.clean(d["doc"])
        return d
    except (OSError, ValueError, KeyError, TypeError):
        return None


def changed(draft: dict) -> bool:
    a, b = draft["first"], draft["doc"]
    return _shape(a) != _shape(b) or a["name"] != b["name"] or D.first(a).get("groups") != D.first(b).get("groups")


def cancel(cfg: str, aid: str) -> None:
    shutil.rmtree(folder(cfg, aid), True)


# ---------------------------------------------------------------------------------------------- terminar
def finish(a: A.Assembly, draft: dict, how: str = "") -> Done:
    """Pone lo editado en el ensamblaje en un paso, y en la pieza de FORMS si es suya. `how` = qué hacer si la original ha cambiado."""
    cfg, doc = a.cfg, copy.deepcopy(draft["doc"])
    if not changed(draft):
        cancel(cfg, a.doc["id"])
        return Done(False, draft["part"])
    part, home, src = D.first(doc), a.folder, folder(cfg, a.doc["id"])
    if not D.has_body(part):
        raise ValueError("Así la pieza se queda sin volumen: no se puede terminar")
    form, old = draft["kind"] == "form", None
    fresh = form and (draft["only"] or how == NEW)               # otra pieza de FORMS
    if fresh:
        now = time.time()
        doc.update(id=D.new_id(), created=now)
        if not draft["only"]:                                    # la de FORMS se queda con su nombre
            doc["name"] = part["name"] = f"{doc['name']} ({a.doc['name']})"[:200]
    elif form:
        st, old = _now(cfg, doc["id"])
        if st == "ok" and _what(old) not in (draft["origin"], _what(doc)):
            st = "changed"
        if st != "ok" and how != OVER:
            raise Conflict(st, doc["name"])
    recipe, last = A._recipe(part, doc["params"]), a.doc
    A._keep(home, recipe, src)                                   # por su huella: si algo falla después, no estorba

    def go(d):
        p = A.item(d, "parts", draft["part"])
        sig = A._sig(recipe)
        same = draft["only"] or fresh                            # ¿sale una pieza aparte?
        if draft["kind"] == "own":
            new = {**copy.deepcopy(part), "id": p["id"], "name": p["name"]}
            if not same:
                d["parts"][d["parts"].index(p)] = new
                return p["id"]
            pid = A._id(d, "p")
            d["parts"].append({**new, "id": pid, "name": doc["name"]})
        else:
            link = {"kind": "form", "id": doc["id"], "name": doc["name"], "sig": sig} if form else {**p["link"], "sig": sig}
            look = {"color": part["color"], **({} if p.get("own_material") else {"material": part["material"], "mats": part.get("mats") or {}})}
            if not same:
                if form and p["name"] == p["link"].get("name") != doc["name"]:
                    look["name"] = doc["name"]
                p.update(look, link=link)
                return p["id"]
            pid = A._enter(d, doc["name"], part, link)
            q = A.item(d, "parts", pid)
            q.update({k: copy.deepcopy(p[k]) for k in ("laser", *(("own_material", "material", "mats") if p.get("own_material") else ())) if k in p})
        for c in d["copies"]:
            if c["id"] == draft["copy"] or c["part"] == p["id"] and not draft["only"]:
                c["part"] = pid
        if not any(c["part"] == p["id"] for c in d["copies"]):
            d["parts"].remove(p)
        return pid
    pid = a.change(f"Editar «{doc['name']}»", go)
    try:
        if form:
            to = ST.STORE.project_dir(cfg, doc["id"])
            _bring(_bodies(doc["parts"]), src, to)
            if old is not None:
                ST.STORE.snapshot(cfg, old, label=f"Antes de editarla en «{a.doc['name']}»")
            ST.STORE.save(cfg, doc)
        A.STORE.save(cfg, a.doc)
    except Exception:
        if a.doc is not last:                                    # sin guardar no hay cambio: el borrador sigue
            a.undo()
            a._redo.clear()
        raise
    cancel(cfg, a.doc["id"])
    return Done(True, pid, doc["id"] if form else "", old, _what(doc) if form else "", [c["id"] for c in a.doc["copies"] if c["part"] == pid])


def give_back(cfg: str, done: Done) -> bool:
    """«Deshacer el cambio» también en la pieza de FORMS. False si después la ha cambiado alguien: entonces no se toca."""
    if not done.form:
        return True
    st, now = _now(cfg, done.form)
    if st != "ok" or _what(now) != done.mine:
        return False
    if done.before is None:
        ST.STORE.delete(cfg, done.form)                          # a la papelera
    else:
        ST.STORE.save(cfg, copy.deepcopy(done.before))
    return True


# ---------------------------------------------------------------------------------------------- ¿sigue cuadrando?
def review(a: A.Assembly, done: Done, old: dict, progress=None, cancel=None) -> dict:
    """Lo que ha dejado de cuadrar por el cambio, mirando solo lo que toca a esa pieza: {joints: [{id, text}], good, clashes: [pareja], failed}.
    `old` = el ensamblaje de antes: lo que ya fallaba o chocaba no se cuenta otra vez. Nada se arregla solo."""
    mine = set(done.copies)
    was = a.solve(old).failed
    of = [j["id"] for j in a.doc["joints"] if mine & {j["a"]["copy"], j["b"]["copy"]}]
    bad = [{"id": j, "text": t} for j, t in a.report.failed.items() if j in of and j not in was]
    prev = A.Assembly(a.engine, a.cfg, old)
    seen = {frozenset((x["a"], x["b"])): x["volume"] for x in prev.clashes(only=done.copies, cancel=cancel)["pairs"]}
    got = a.clashes(only=done.copies, progress=progress, cancel=cancel)
    new = [x for x in got["pairs"] if not x["accepted"] and x["volume"] > seen.get(frozenset((x["a"], x["b"])), 0.0) * 1.01 + A.TOUCH]
    return {"joints": bad, "good": len(of) - sum(j in a.report.failed for j in of), "clashes": new, "failed": got["failed"]}
