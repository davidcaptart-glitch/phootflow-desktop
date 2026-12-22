"""Un ensamblaje: piezas que ya existen, cada una en su sitio (§6.16; sin Qt ni OCCT).

Es un `.pfform` con `kind: "assembly"`. Cada pieza de `parts` lleva `link` en lugar de receta: {"kind": "form", "id"} o {"kind": "step" |
"iges", "path", "body", "source_sig"}, y en los dos `sig` = la huella de **cómo era cuando la aceptaste**. Eso se guarda una sola vez, por su
huella, junto al ensamblaje:

    <cfg>/forms/ensamblajes/proyectos/<id>/proyecto.pfform
                                          /piezas/<sig>.json         la receta aceptada (la pieza y los parámetros comunes)
                                          /cuerpos/<sha256>.brep     lo importado que usan esas recetas

Así deshacer, rehacer y las versiones solo guardan huellas, y el montaje se sigue viendo si la pieza cambia, se daña o falta. La pieza
original nunca se toca y nada se actualiza solo: `states` lo dice y `refresh` lo hace cuando se pide. `copies` = los sitios: la misma pieza
puede estar muchas veces. Una pieza sin `link` lleva su receta dentro, como en el documento de una pieza.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shutil
import time

from workspaces import project_store as PS

from . import doc as D
from . import importer as IM
from . import store as ST

KIND, PIECES = "assembly", "piezas"
MAX_COPIES = 2000
STATES = {"ok": "", "changed": "ha cambiado desde que la pusiste", "missing": "no está donde estaba", "damaged": "no se puede leer"}


def clean(data) -> dict:
    d = D.clean(data)
    if d.get("kind") != KIND:
        raise ValueError("Es una pieza de FORMS, no un ensamblaje.")
    for p in d["parts"]:
        ln = p.get("link")
        if ln is not None and (ln.get("kind") not in ("form", "step", "iges") or not re.fullmatch(r"[0-9a-f]{64}", str(ln.get("sig")))
                               or not isinstance(ln.get("id" if ln["kind"] == "form" else "path"), str)
                               or ln["kind"] == "form" and not re.fullmatch(r"[\w-]{1,64}", ln["id"])):
            raise ValueError(f"El archivo está dañado: no se sabe de dónde es la pieza {p['id']}.")
    here = {c["id"] for c in d["copies"]}
    for j in d["joints"]:
        if not all(isinstance(j.get(k), dict) and j[k].get("copy") in here for k in "ab"):
            raise ValueError(f"El archivo está dañado: la unión {j['id']} es de una copia que no está.")
    d.setdefault("accepted", [])
    return d


def _summary(d: dict) -> dict:
    return {"parts": len(d["parts"]), "copies": len(d["copies"])}


STORE = PS.ProjectStore(os.path.join("forms", "ensamblajes"), D.EXT, clean, D.new_id, _summary)


def new(name: str = "Ensamblaje") -> dict:
    now = time.time()
    return {"format": D.FORMAT, "version": D.VERSION, "kind": KIND, "units": "mm", "id": D.new_id(), "name": name, "created": now,
            "modified": now, "next": 1, "params": {}, "parts": [], "copies": [], "joints": [], "accepted": [], "engine": {"name": "occt"}}


def item(doc: dict, what: str, i: str) -> dict:
    """`what`: parts, copies o joints."""
    for x in doc[what]:
        if x["id"] == i:
            return x
    raise KeyError(i)


def _id(doc: dict, letter: str) -> str:
    n = doc["next"]
    doc["next"] = n + 1
    return f"{letter}{n}"


# ---------------------------------------------------------------------------------------------- lo aceptado
def _sig(recipe: dict) -> str:
    return hashlib.sha256(json.dumps(recipe, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _recipe(part: dict, common: dict) -> dict:
    return {"part": {k: v for k, v in part.items() if k not in ("id", "next")}, "params": common}


def _bodies(recipe: dict) -> list[str]:
    return [str(f.get("file")) for f in recipe["part"]["features"] if f.get("type") == "import"]


def _good(path: str) -> bool:
    return os.path.isfile(path) and IM._sha(path) == os.path.basename(path)[:64]


def _keep(folder: str, recipe: dict, src: str) -> str:
    """Guarda la receta y los cuerpos importados que usa (`src` = la carpeta de donde salen). Devuelve su huella."""
    for name in _bodies(recipe):
        if not re.fullmatch(IM.BODIES + r"/[0-9a-f]{64}\.brep", name):
            raise ValueError("La pieza tiene un cuerpo importado mal apuntado")
        a, b = os.path.join(src, *name.split("/")), os.path.join(folder, *name.split("/"))
        if _good(b):
            continue
        if not _good(a):
            raise ValueError("A la pieza le falta un cuerpo importado, o está dañado")
        os.makedirs(os.path.dirname(b), exist_ok=True)
        shutil.copyfile(a, b + ".part")
        os.replace(b + ".part", b)
    sig = _sig(recipe)
    path = os.path.join(folder, PIECES, sig + ".json")
    if _read(path, sig) is None:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".part", "w", encoding="utf-8") as f:
            json.dump(recipe, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(path + ".part", path)
    return sig


def _read(path: str, sig: str) -> dict | None:
    """Lo guardado, si está entero: tras un corte de luz puede haber quedado a medias."""
    try:
        with open(path, encoding="utf-8") as f:
            r = json.load(f)
        return r if _sig(r) == sig else None
    except (OSError, ValueError):
        return None


def recipe(doc: dict, folder: str, pid: str) -> dict:
    """{part, params} de una pieza, tal como se aceptó."""
    p = item(doc, "parts", pid)
    if "link" not in p:
        return {"part": p, "params": doc["params"]}
    r = _read(os.path.join(folder, PIECES, p["link"]["sig"] + ".json"), p["link"]["sig"])
    if r is None:
        raise ValueError(f"Lo guardado de «{p['name']}» está dañado: actualízala desde su original.")
    return {"part": D.clean_part(r["part"]), "params": r["params"]}


def plan(doc: dict, folder: str, pid: str) -> dict:
    r = recipe(doc, folder, pid)
    return D.plan(r["part"], common=r["params"], files=folder)


# ---------------------------------------------------------------------------------------------- de dónde vienen
def _form(cfg: str, fid: str) -> tuple[dict, str, str]:
    """(receta, carpeta, nombre) de una pieza de FORMS, sin tocarla. `FileNotFoundError` si no está; `ValueError` si no se puede leer."""
    path = ST.STORE.path_of(cfg, fid)
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    d = ST.STORE.read(path)
    part = copy.deepcopy(D.first(d))
    if not D.has_body(part):
        raise ValueError(f"«{d['name']}» aún no tiene volumen")
    return _recipe(part, d["params"]), os.path.dirname(path), d["name"]


_SHAS: dict[tuple, str] = {}


def _file_sig(path: str) -> str:
    st = os.stat(path)
    key = (path, st.st_mtime_ns, st.st_size)
    if key not in _SHAS:
        _SHAS[key] = IM._sha(path)
    return _SHAS[key]


def state(cfg: str, part: dict) -> str:
    """ok | changed | missing | damaged, mirando el original."""
    ln = part.get("link")
    if ln is None:
        return "ok"
    try:
        now = _sig(_form(cfg, ln["id"])[0]) if ln["kind"] == "form" else _file_sig(ln["path"])
    except FileNotFoundError:
        return "missing"
    except (OSError, ValueError, TypeError, KeyError):
        return "damaged"
    return "ok" if now == ln["sig" if ln["kind"] == "form" else "source_sig"] else "changed"


def say_state(doc: dict, pid: str, st: str) -> str:
    """El aviso en llano; vacío si no hay nada que decir."""
    if st == "ok":
        return ""
    p, n = item(doc, "parts", pid), sum(c["part"] == pid for c in doc["copies"])
    where = "" if p["link"]["kind"] == "form" else f" ({os.path.basename(p['link']['path'])})"
    then = {"changed": "Actualízala cuando quieras.", "missing": "Búscala en su sitio nuevo, o sigue con la que hay."}.get(st, "La original no se ha tocado.")
    return (f"«{p['name']}»{where} {STATES[st]}. {'Sus ' + str(n) + ' copias siguen' if n > 1 else 'Sigue'} aquí como la última vez. " + then)


def _same(doc: dict, **link) -> dict | None:
    return next((p for p in doc["parts"] if all((p.get("link") or {}).get(k) == v for k, v in link.items())), None)


def _enter(doc: dict, name: str, part: dict, link: dict) -> str:
    pid = _id(doc, "p")
    doc["parts"].append({"id": pid, "name": name, "color": part["color"], "material": part["material"], "link": link})
    return pid


def add_form(cfg: str, doc: dict, folder: str, fid: str) -> str:
    """Enlaza una pieza de FORMS y pone una copia; si ya estaba, solo otra copia. Devuelve la copia."""
    p = _same(doc, kind="form", id=fid)
    if p is None:
        try:
            r, src, name = _form(cfg, fid)
        except FileNotFoundError:
            raise ValueError("Esa pieza ya no está") from None
        pid = _enter(doc, name, r["part"], {"kind": "form", "id": fid, "name": name, "sig": _keep(folder, r, src)})
    return add_copy(doc, p["id"] if p else pid)


def add_file(engine, doc: dict, folder: str, path: str, body: int | None = None, look: dict | None = None, progress=None, cancel=None) -> str:
    """Enlaza un cuerpo de un STEP o un IGES y pone una copia. `look` = lo que dijo `importer.look`, si ya se ha leído."""
    path = os.path.abspath(path)
    r = look or IM.look(engine, path, progress, cancel)
    if body is None:
        if len(r["bodies"]) > 1:
            raise ValueError(f"El archivo trae {len(r['bodies'])} cuerpos: elige cuál entra")
        body = 0
    p = _same(doc, kind=r["format"].lower(), path=path, body=body)
    if p is None:
        b = r["bodies"][body]
        if not b["valid"]:
            raise ValueError(f"No es un sólido cerrado y válido ({IM.why(b)}): no puede entrar en un ensamblaje")
        part = D.new_part(b["name"] or os.path.splitext(os.path.basename(path))[0])
        IM.bring(part, r, body, folder)
        if b.get("color"):
            part["color"] = b["color"]
        p = item(doc, "parts", _enter(doc, part["name"], part, {
            "kind": r["format"].lower(), "path": path, "body": body, "source_sig": r["source_sha"], "sig": _keep(folder, _recipe(part, {}), folder)}))
    return add_copy(doc, p["id"])


def add_copy(doc: dict, pid: str, m: list | None = None) -> str:
    """Otra copia de una pieza que ya está. La primera de todas se queda quieta: es la base."""
    item(doc, "parts", pid)
    if len(doc["copies"]) >= MAX_COPIES:
        raise ValueError(f"Como mucho {MAX_COPIES} piezas en un ensamblaje")
    c = {"id": _id(doc, "c"), "part": pid, "m": [float(v) for v in m or D.HERE]}
    if not D.rigid(c["m"]):
        raise ValueError("Una copia solo puede girarse y moverse: más grande, más pequeña o reflejada es otra pieza")
    if not doc["copies"]:
        c["fixed"] = True
    doc["copies"].append(c)
    return c["id"]


def remove_copy(doc: dict, cid: str) -> list[str]:
    """Quita una copia y sus uniones (las devuelve). La pieza sale del ensamblaje con su última copia; el original no se toca."""
    c = item(doc, "copies", cid)
    gone = [j["id"] for j in doc["joints"] if cid in (j["a"]["copy"], j["b"]["copy"])]
    doc["copies"].remove(c)
    doc["joints"] = [j for j in doc["joints"] if j["id"] not in gone]
    doc["accepted"] = [x for x in doc.get("accepted", ()) if cid not in x["of"]]
    if not any(x["part"] == c["part"] for x in doc["copies"]):
        doc["parts"].remove(item(doc, "parts", c["part"]))
    return gone


def refresh(engine, cfg: str, doc: dict, folder: str, pid: str, path: str = "", body: int | None = None, look: dict | None = None) -> None:
    """Trae la pieza como está ahora: cambian todas sus copias. `path` = dónde está ahora el archivo, si se ha movido. Si no se puede,
    `ValueError` y no cambia nada."""
    p = item(doc, "parts", pid)
    ln = p["link"]
    try:
        old = recipe(doc, folder, pid)["part"]
    except ValueError:
        old = None                                            # lo guardado está dañado: se rehace desde el original
    if ln["kind"] == "form":
        try:
            r, src, name = _form(cfg, ln["id"])
        except FileNotFoundError:
            raise ValueError(f"«{p['name']}» ya no está en FORMS") from None
        link = {**ln, "sig": _keep(folder, r, src), "name": name}
        fresh = {"color": r["part"]["color"], "material": r["part"]["material"]}
        if p["name"] == ln.get("name"):                       # si aquí le has puesto otro nombre, se queda
            fresh["name"] = name
    else:
        path = os.path.abspath(path or ln["path"])
        if not os.path.isfile(path):
            raise ValueError(f"No está «{os.path.basename(path)}»: dime dónde está ahora")
        r = look or IM.look(engine, path)
        if old is None:
            now = D.new_part(p["name"])
            IM.bring(now, r, ln["body"] if body is None else body, folder)
        else:
            now, _ = IM.refresh(engine, old, old["features"][0]["id"], folder, r, body)
            now["sources"][0]["path"] = path
        link = {**ln, "path": path, "body": now["sources"][0]["body"], "source_sig": r["source_sha"], "sig": _keep(folder, _recipe(now, {}), folder)}
        fresh = {}
    p.update(fresh, link=link)


# ---------------------------------------------------------------------------------------------- abierto
class Assembly:
    """Un ensamblaje abierto: cambiar, deshacer y rehacer, y lo que miden sus piezas."""

    def __init__(self, engine, cfg: str, doc: dict | None = None, mesh: dict | None = None):
        self.engine, self.cfg, self.doc, self.mesh = engine, cfg, doc or new(), mesh
        self._undo: list[tuple[str, dict]] = []
        self._redo: list[tuple[str, dict]] = []
        self._info: dict[str, dict] = {}

    @property
    def folder(self) -> str:
        return STORE.project_dir(self.cfg, self.doc["id"])

    def change(self, name: str, fn):
        """`fn(documento)` lo cambia en un paso que se deshace. Si falla, no ha pasado nada. Devuelve lo que devuelva `fn`."""
        doc = copy.deepcopy(self.doc)
        out = fn(doc)
        if doc != self.doc:
            self._undo.append((name, self.doc))
            self._redo.clear()
            self.doc = doc
        return out

    def _move(self, a: list, b: list) -> str:
        if not a:
            return ""
        name, doc = a.pop()
        b.append((name, self.doc))
        self.doc = doc
        return name

    def undo(self) -> str:
        return self._move(self._undo, self._redo)

    def redo(self) -> str:
        return self._move(self._redo, self._undo)

    def save(self, label: str | None = None) -> None:
        """Guarda; con `label`, deja además una versión con ese nombre."""
        STORE.save(self.cfg, self.doc)
        if label is not None:
            STORE.snapshot(self.cfg, self.doc, label=label)

    # ------------------------------------------------------------------ piezas
    def add_form(self, fid: str) -> str:
        return self.change("Añadir pieza", lambda d: add_form(self.cfg, d, self.folder, fid))

    def add_file(self, path: str, body: int | None = None, **k) -> str:
        return self.change("Añadir pieza", lambda d: add_file(self.engine, d, self.folder, path, body, **k))

    def add_copy(self, pid: str, m: list | None = None) -> str:
        return self.change("Otra copia", lambda d: add_copy(d, pid, m))

    def remove(self, cid: str) -> list[str]:
        return self.change("Quitar", lambda d: remove_copy(d, cid))

    def refresh(self, pid: str, **k) -> None:
        self.change("Actualizar pieza", lambda d: refresh(self.engine, self.cfg, d, self.folder, pid, **k))

    def states(self) -> dict[str, str]:
        return {p["id"]: state(self.cfg, p) for p in self.doc["parts"]}

    def warnings(self) -> list[str]:
        return [t for pid, s in self.states().items() if (t := say_state(self.doc, pid, s))]

    def info(self, pid: str) -> dict:
        """Lo que dice el motor de la pieza (medidas, caras y, con `mesh`, triángulos), una vez por pieza aunque tenga cien copias."""
        r = recipe(self.doc, self.folder, pid)
        key = _sig(_recipe(r["part"], r["params"]))
        if key not in self._info:
            out = self.engine.call("rebuild", {**D.plan(r["part"], common=r["params"], files=self.folder), "topology": True, "mesh": self.mesh, "simple": True})
            if not out["body"]:
                raise ValueError(f"«{item(self.doc, 'parts', pid)['name']}» no tiene volumen: " + "; ".join(f["message"] for f in out["failed"]))
            self._info[key] = out
        return self._info[key]


def open_doc(cfg: str, aid: str) -> tuple[dict, str]:
    """(documento, aviso), como `forms.store.open`: si está dañado, lo último bueno, y se dice."""
    return ST.open(cfg, aid, STORE)
