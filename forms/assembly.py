"""Un ensamblaje: piezas que ya existen, cada una en su sitio (§6.16; sin Qt ni OCCT).

Es un documento de FORMS con `kind: "assembly"` (`.pfasm`). Cada pieza de `parts` lleva `link` en lugar de receta: {"kind": "form", "id"} o {"kind": "step" |
"iges", "path", "body", "source_sig"}, y en los dos `sig` = la huella de **cómo era cuando la aceptaste**. Eso se guarda una sola vez, por su
huella, junto al ensamblaje:

    <cfg>/forms/ensamblajes/proyectos/<id>/proyecto.pfasm
                                          /piezas/<sig>.json         la receta aceptada (la pieza y los parámetros comunes)
                                          /cuerpos/<sha256>.brep     lo importado que usan esas recetas

Así deshacer, rehacer y las versiones solo guardan huellas, y el montaje se sigue viendo si la pieza cambia, se daña o falta. La pieza
original nunca se toca y nada se actualiza solo: `states` lo dice y `refresh` lo hace cuando se pide. `copies` = los sitios: la misma pieza
puede estar muchas veces. Una pieza sin `link` lleva su receta dentro, como en el documento de una pieza.

`joints` = las uniones (`forms.joints`): {"id", "type", "a", "b"} con los extremos {"copy", "face" | "edge": referencia, "d": la dirección que
tenía en su pieza al elegirla}; `distance` o `angle` son números o cuentas con los parámetros del ensamblaje. Se guardan como en una operación, por
referencia y nunca por número de cara: si la cara se pierde o podría ser otra, esa unión se para y se dice. `m` de cada copia es siempre
la última posición buena. La unión «gear» (dos ruedas que engranan) está en `forms.gearing`.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
import shutil
import time
from dataclasses import dataclass, field, replace

from . import doc as D
from . import hardware as HW
from . import importer as IM
from . import joints as J
from . import kinds as K
from . import package as PK
from . import params as PA
from . import place as PL
from . import store as ST

KIND, PIECES = "assembly", "piezas"
MAX_COPIES = 2000
TOUCH = 0.01                                                    # mm³: con menos que esto en común, se tocan, no chocan
JOINTS = {"fixed": "Fija", "faces": "Cara con cara", "axes": "Eje con eje", "angle": "Ángulo", "gear": "Engrane"}
VALUE = {"faces": "distance", "angle": "angle"}                # dónde va la medida de cada una
KEEP = {**VALUE, "gear": "side"}                               # lo que una posición con nombre recuerda de cada unión
STATES = {"ok": "", "changed": "ha cambiado desde que la pusiste", "missing": "no está donde estaba", "damaged": "no se puede leer"}


def clean(data) -> dict:
    d = D.clean(data)
    if d.get("kind") != KIND:
        raise ValueError("Es una pieza de FORMS, no un ensamblaje.")
    for p in d["parts"]:
        ln = p.get("link")
        if ln is not None and (ln.get("kind") not in ("form", "step", "iges", "solidworks", "parasolid") or not re.fullmatch(r"[0-9a-f]{64}", str(ln.get("sig")))
                               or not isinstance(ln.get("id" if ln["kind"] == "form" else "path"), str)
                               or ln["kind"] == "form" and not re.fullmatch(r"[\w-]{1,64}", ln["id"])):
            raise ValueError(f"El archivo está dañado: no se sabe de dónde es la pieza {p['id']}.")
    here = {c["id"] for c in d["copies"]}
    for j in d["joints"]:
        if not all(isinstance(j.get(k), dict) and j[k].get("copy") in here for k in "ab"):
            raise ValueError(f"El archivo está dañado: la unión {j['id']} es de una copia que no está.")
    d.setdefault("accepted", [])
    if "poses" in d:                                           # las posiciones con nombre; una dañada se quita, no impide abrir
        d["poses"] = [q for q in d["poses"] if isinstance(q, dict) and isinstance(q.get("id"), str) and isinstance(q.get("name"), str) and isinstance(q.get("values"), dict)
                      and isinstance(q.get("at"), dict) and all(D.rigid(m) for m in q["at"].values())] if isinstance(d["poses"], list) else []
    return d


def _summary(d: dict) -> dict:
    return {"parts": len(d["parts"]), "copies": len(d["copies"])}


STORE = ST.FormStore(os.path.join("forms", "ensamblajes"), (K.KINDS[KIND].ext,), clean, _summary)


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
    return {"part": {k: v for k, v in part.items() if k not in ("id", "next", "laser")}, "params": common}      # lo del láser no es la pieza: cada ensamblaje guarda lo suyo


def _bodies(recipe: dict) -> list[str]:
    return [x for f in recipe["part"]["features"] if f.get("type") in ("import", "stick") for x in IM.files(f)]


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
    pid, base, n, used = _id(doc, "p"), name, 2, {p["name"] for p in doc["parts"]}
    while name in used:                                        # varios cuerpos de un IGES llegan con el mismo nombre: que se sepa cuál es
        name, n = f"{base} ({n})", n + 1
    if "name" in link:
        link["name"] = base
    doc["parts"].append({"id": pid, "name": name, "color": part["color"], "material": part["material"], "mats": part.get("mats") or {}, "link": link})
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


def add_joint(doc: dict, kind: str, a: dict, b: dict, value=None, **more) -> str:
    """`a` y `b`: {"copy", "face" | "edge", "d"}; en una fija, solo {"copy"}."""
    if kind not in JOINTS:
        raise ValueError(f"No conozco la unión «{kind}»")
    if a["copy"] == b["copy"]:
        raise ValueError("Una unión es entre dos piezas distintas")
    for e in (a, b):
        item(doc, "copies", e["copy"])
        if kind == "gear" and "gear" not in e:
            raise ValueError("Falta elegir un engranaje en cada pieza")
        if kind not in ("fixed", "gear") and not ("face" in e or "edge" in e):
            raise ValueError("Falta elegir una cara o una arista en cada pieza")
    j = {"id": _id(doc, "j"), "type": kind, "a": a, "b": b, **more}
    if kind in VALUE:
        j[VALUE[kind]] = 0.0 if value is None else value
    doc["joints"].append(j)
    return j["id"]


def _inside(j: dict, v: float) -> float:
    """La medida, sin pasarse de los topes de la unión."""
    return min(max(v, j.get("min", -math.inf)), j.get("max", math.inf))


def say_limits(j: dict) -> str:
    unit = " mm" if j["type"] == "faces" else "°"
    lo, hi = (D._num(j[k]) if k in j else "" for k in ("min", "max"))
    return f"va de {lo} a {hi}{unit}" if lo and hi else f"no baja de {lo}{unit}" if lo else f"no pasa de {hi}{unit}"


def set_limits(doc: dict, jid: str, lo: float | None, hi: float | None) -> None:
    """Hasta dónde llega una unión con medida (una bisagra, un cajón); None = sin ese tope. Si ahora está fuera, se queda en el tope."""
    j = item(doc, "joints", jid)
    if j["type"] not in VALUE:
        raise ValueError("Solo tienen topes las uniones con medida: «Cara con cara» y «Ángulo»")
    if None not in (lo, hi) and not lo < hi:
        raise ValueError("El tope de abajo tiene que ser menor que el de arriba")
    if j["type"] == "angle" and any(v is not None and not (-360 <= v <= 360 if j.get("turn") else 0 <= v <= 180) for v in (lo, hi)):
        raise ValueError("Los topes van de −360 a 360 grados" if j.get("turn") else "Los topes van de 0 a 180 grados")
    for k, v in (("min", lo), ("max", hi)):
        j.pop(k, None)
        if v is not None:
            j[k] = float(v)
    v = VALUE[j["type"]]
    if isinstance(j[v], (int, float)):
        j[v] = _inside(j, j[v])


# --- posiciones con nombre: «Abierto», «Cerrado»
def save_pose(doc: dict, name: str, pid: str = "") -> str:
    """Guarda cómo está todo ahora; con `pid`, en lugar de la que ya había."""
    name = name.strip()
    if not name:
        raise ValueError("Ponle un nombre")
    all_ = doc.setdefault("poses", [])
    if any(q["name"].casefold() == name.casefold() and q["id"] != pid for q in all_):
        raise ValueError(f"Ya hay una posición que se llama «{name}»")
    new = {"name": name, "at": {c["id"]: list(c["m"]) for c in doc["copies"]}, "values": {j["id"]: j[KEEP[j["type"]]] for j in doc["joints"] if j.get(KEEP.get(j["type"])) is not None}}
    if pid:
        item(doc, "poses", pid).update(new)
        return pid
    all_.append({"id": _id(doc, "v"), **new})
    return all_[-1]["id"]


def use_pose(doc: dict, pid: str) -> None:
    """Lo lleva todo a esa posición. Lo que se ha añadido después se queda donde está."""
    q = item(doc, "poses", pid)
    for c in doc["copies"]:
        c["m"] = list(q["at"].get(c["id"], c["m"]))
    for j in doc["joints"]:
        v = q["values"].get(j["id"])
        if v is not None and j["type"] in KEEP:
            j[KEEP[j["type"]]] = _inside(j, v) if isinstance(v, (int, float)) else copy.copy(v)


def remove_pose(doc: dict, pid: str) -> None:
    doc["poses"].remove(item(doc, "poses", pid))
    if not doc["poses"]:
        doc.pop("poses")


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
        fresh = {"color": r["part"]["color"], **({} if p.get("own_material") else {"material": r["part"]["material"], "mats": r["part"].get("mats") or {}})}
        if p["name"] == ln.get("name") != name:                       # si aquí le has puesto otro nombre, se queda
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


# ---------------------------------------------------------------------------------------------- uniones
@dataclass
class Report:
    poses: dict[str, list]
    failed: dict[str, str] = field(default_factory=dict)      # unión → por qué no se cumple
    clash: dict[str, list] = field(default_factory=dict)      # de esas, con cuáles choca
    free: dict[str, dict] = field(default_factory=dict)       # copia → lo que aún se mueve (`forms.joints`)
    extra: list[str] = field(default_factory=list)            # se cumplen, pero no añaden nada
    dof: int = 0
    loose: list[list[str]] = field(default_factory=list)


def _rows(m) -> list:
    return [m[0:4], m[4:8], m[8:12]]


def copy_names(doc: dict) -> dict[str, str]:
    """«Tornillo», o «Tornillo 2» si hay varias copias."""
    out, seen = {}, {}
    many = {p["id"]: sum(c["part"] == p["id"] for c in doc["copies"]) > 1 for p in doc["parts"]}
    for c in doc["copies"]:
        seen[c["part"]] = seen.get(c["part"], 0) + 1
        out[c["id"]] = item(doc, "parts", c["part"])["name"] + (f" {seen[c['part']]}" if many[c["part"]] else "")
    return out


def joint_names(doc: dict) -> dict[str, str]:
    """Su nombre, o «Eje con eje 1»: el número es suyo, no cambia al quitar otra."""
    return {j["id"]: j.get("name") or f"{JOINTS.get(j['type'], j['type'])} {j['id'][1:]}" for j in doc["joints"]}


def _joint(j: dict, ends: list[dict], vals: dict) -> J.Joint:
    kind = j["type"]
    if kind not in JOINTS:
        raise ValueError("Esta versión no conoce esa unión")
    if kind == "fixed":
        if not D.rigid(j.get("m")):
            raise ValueError("La unión está dañada")
        return J.Joint(j["id"], kind, j["a"]["copy"], j["b"]["copy"], rel=j["m"])
    for e in ends:
        if "error" in e:
            raise ValueError(e["error"])
    if kind == "faces" and any(e["kind"] != "plane" for e in ends):
        raise ValueError("Cara con cara necesita dos caras planas")
    if kind == "axes" and any(e["kind"] != "axis" for e in ends):
        raise ValueError("Eje con eje necesita dos cilindros, conos, círculos o aristas rectas")
    v = PA.number(j[VALUE[kind]], vals) if kind in VALUE else 0.0
    if not math.isfinite(v):
        raise ValueError("La medida no es un número")
    if _inside(j, v) != v:
        raise ValueError(f"Está en {D._num(v)} y {say_limits(j)}")
    if kind == "faces" and abs(v) > PL.FAR:
        raise ValueError("Demasiado lejos: como mucho 100 metros")
    if kind == "angle" and not (-360 <= v <= 360 if j.get("turn") else 0 <= v <= 180):
        raise ValueError("El ángulo va de −360 a 360 grados" if j.get("turn") else "El ángulo entre dos caras va de 0 a 180 grados")
    return J.Joint(j["id"], kind, j["a"]["copy"], j["b"]["copy"], tuple(ends[0]["p"]), tuple(ends[0]["n"]), tuple(ends[1]["p"]), tuple(ends[1]["n"]),
                   v, bool(j.get("flip")), tuple(j["turn"]) if j.get("turn") else None)


def _num(v: float) -> str:
    return f"{v:.3g}".replace(".", ",") if v < 100 else f"{v:.0f}"


def odd_threads(two: list) -> str:
    return f"Las roscas no son la misma: {two[0]} y {two[1]}"


def _volume(v: float) -> str:
    return _num(v / 1000) + " cm³" if v >= 1000 else _num(v) + " mm³"


def _say_clash(c: J.Clash, names: dict) -> str:
    gap = " y ".join(t for t in (f"{_num(c.mm)} mm" if c.mm > 1e-4 else "", f"{_num(c.deg)}°" if c.deg > 1e-4 else "") if t) or "muy poco"
    if not c.with_:
        return f"No se puede cumplir: las dos piezas están quietas y le faltan {gap}."
    w = [f"«{names[k]}»" for k in c.with_]
    w = w[0] if len(w) == 1 else ", ".join(w[:-1]) + " y " + w[-1]
    return f"Choca con {w}: le faltan {gap}. Cambia o quita una de ellas."


# ---------------------------------------------------------------------------------------------- abierto
class Assembly:
    """Un ensamblaje abierto: cambiar, deshacer y rehacer, y lo que miden sus piezas."""

    def __init__(self, engine, cfg: str, doc: dict | None = None, mesh: dict | None = None):
        self.engine, self.cfg, self.doc, self.mesh = engine, cfg, doc or new(), mesh
        self._undo: list[tuple[str, dict]] = []
        self._redo: list[tuple[str, dict]] = []
        self._info: dict[str, dict] = {}
        self._ends: dict[str, dict] = {}
        self._report: tuple[dict, Report] | None = None
        self._wheels: dict[tuple, object] = {}

    @property
    def folder(self) -> str:
        return STORE.project_dir(self.cfg, self.doc["id"])

    def change(self, name: str, fn, stop=None):
        """`fn(documento)` lo cambia en un paso que se deshace, con las piezas ya colocadas según sus uniones. Si algo falla (también el
        motor), no ha pasado nada. Devuelve lo que devuelva `fn`."""
        doc = copy.deepcopy(self.doc)
        out = fn(doc)
        if doc != self.doc:
            rep = self.solve(doc, stop)
            for c in doc["copies"]:
                c["m"] = rep.poses[c["id"]]
            self._undo.append((name, self.doc))
            self._redo.clear()
            self.doc, self._report = doc, (doc, rep)
        return out

    def look(self, name: str, doc: dict) -> bool:
        """Otra forma de ver lo mismo (`forms.section`): un paso que se deshace, sin recolocar nada."""
        if doc == self.doc:
            return False
        rep = self._report[1] if self._report and self._report[0] is self.doc else None
        self._undo.append((name, self.doc))
        self._redo.clear()
        self.doc = doc
        self._report = (doc, rep) if rep else None
        return True

    # ------------------------------------------------------------------ uniones
    @property
    def report(self) -> Report:
        """Cómo están las uniones de lo que hay ahora: qué falla, qué choca y qué queda libre."""
        if self._report is None or self._report[0] is not self.doc:
            self._report = (self.doc, self.solve(self.doc))
        return self._report[1]

    def ends(self, doc: dict, want: list[tuple[str, dict]]) -> list[dict]:
        """Dónde está ahora cada extremo, en los ejes de su pieza: {"kind": "plane" | "axis", "p", "n"} o {"error"}. `want` = [(pieza, extremo)]"""
        keys, todo, plans = [], {}, {}
        for pid, e in want:
            if pid not in plans:
                try:
                    r = recipe(doc, self.folder, pid)
                    plans[pid] = _sig(_recipe(r["part"], r["params"])), D.plan(r["part"], common=r["params"], files=self.folder)["steps"]
                except ValueError as x:
                    plans[pid] = "", str(x)
            sig, steps = plans[pid]
            if not sig:
                keys.append({"error": steps})
                continue
            key = sig + json.dumps(e, sort_keys=True)
            keys.append(key)
            if key not in self._ends:
                todo.setdefault(sig, (steps, {}))[1][key] = {k: v for k, v in e.items() if k in ("face", "edge", "d")}
        for steps, ends in todo.values():
            got = self.engine.call("ends", {"steps": steps, "ends": list(ends.values())})["ends"]
            self._ends.update(zip(ends, got))
        return [k if isinstance(k, dict) else self._ends[k] for k in keys]

    def solve(self, doc: dict, stop=None) -> Report:
        """Coloca las copias de `doc` según sus uniones, sin cambiarlo."""
        of = {c["id"]: c["part"] for c in doc["copies"]}
        js = [j for j in doc["joints"] if not j.get("off")]
        want = [(of[j[k]["copy"]], j[k]) for j in js if j["type"] not in ("fixed", "gear") for k in "ab"]
        got = iter(self.ends(doc, want))
        ready, bad = [], {}
        try:
            vals = PA.resolve(doc["params"])
        except PA.ParamError as e:
            vals, bad = {}, {j["id"]: f"Un parámetro no se puede calcular: {e}" for j in js if j["type"] in VALUE}
        for j in js:
            ends = [next(got), next(got)] if j["type"] not in ("fixed", "gear") else []
            try:
                x = self._gear(doc, j) if j["type"] == "gear" else _joint(j, ends, vals)
                if j["id"] not in bad:
                    ready.append(x)
            except (ValueError, KeyError, TypeError) as e:
                bad.setdefault(j["id"], str(e) if isinstance(e, ValueError) else "La unión está dañada")
        at, still = {c["id"]: c["m"] for c in doc["copies"]}, [c["id"] for c in doc["copies"] if c.get("fixed")]
        r = J.solve(at, still, ready, stop)
        if r.clash and any(x.side for x in ready):             # hacia dónde queda una rueda es lo primero que cede: si sus ejes ya van en otra pieza, mandan ellos
            free = J.solve(at, still, [replace(x, side=None) if x.side else x for x in ready], stop)
            r = free if len(free.clash) < len(r.clash) else r
        names = joint_names(doc)
        spun = self.train(doc).copies
        for k in spun:
            f = r.free.get(k)
            if f and not f["n"]:
                f["text"] = "Su eje no se mueve; gira con las que engrana"
        for c in r.clash:
            bad[c.joint] = _say_clash(c, names)
        return Report({k: [float(v) for v in m.ravel()] for k, m in r.poses.items()}, bad, {c.joint: c.with_ for c in r.clash}, r.free, r.extra,
                      r.dof, r.loose)

    def wheel(self, doc: dict, pid: str, fid: str) -> dict:
        """Un engranaje de una pieza, resuelto (`forms.gearing.wheel`). Se guarda por la huella de su receta."""
        from . import gearing
        key = ((item(doc, "parts", pid).get("link") or {}).get("sig"), fid)
        if key[0] is None or key not in self._wheels:
            try:
                r = recipe(doc, self.folder, pid)
                self._wheels[key] = gearing.wheel(r["part"], r["params"], fid)
            except ValueError as e:
                self._wheels[key] = e
        got = self._wheels[key]
        if isinstance(got, ValueError):
            raise got
        return got

    def train(self, doc: dict | None = None):
        from . import gearing
        doc = doc or self.doc
        return gearing.Train(doc, self.folder, lambda pid, fid: self.wheel(doc, pid, fid))

    def _gear(self, doc: dict, j: dict) -> J.Joint:
        from . import gearing
        a, b = (self.wheel(doc, item(doc, "copies", j[k]["copy"])["part"], j[k]["gear"]) for k in "ab")
        (pa, xa, na), (pb, xb, nb) = a["frame"], b["frame"]
        side = j.get("side")
        return J.Joint(j["id"], "gear", j["a"]["copy"], j["b"]["copy"], pa, na, pb, nb, xa=xa, xb=xb, mesh=gearing.mesh(a, b), side=tuple(map(float, side)) if side else None)

    def turn(self, cid: str, amount: float) -> None:
        """Gira una rueda esos grados (una cremallera, esos mm) y con ella todas las que engranan."""
        got = self.train().turn(cid, amount)
        self.change("Girar", lambda d: [item(d, "copies", k).update(m=m) for k, m in got.items()])

    def pick(self, cid: str, what: dict) -> dict:
        """El extremo de una unión: una copia y una de las caras o aristas de `info(pieza)["topology"]`. Guarda hacia dónde mira."""
        part = item(self.doc, "copies", cid)["part"]
        if not what.get("ref"):
            raise ValueError("Eso no tiene un nombre estable: elige otra cara o arista")
        e = {"copy": cid, "edge" if "faces" in what else "face": what["ref"]}
        got = self.ends(self.doc, [(part, e)])[0]
        if "error" in got:
            raise ValueError(got["error"])
        return {**e, "d": got["n"]}

    def join(self, kind: str, a: dict, b: dict, value=None, flip: bool | None = None) -> str:
        """Une dos extremos (`pick`; en una fija basta {"copy"}). Los ejes se quedan mirando como estén más cerca; sin medida, un ángulo se queda
        con el que tienen ahora. En una puerta (un ángulo entre dos piezas con un eje en común) el ángulo cuenta alrededor de ese eje."""
        def make(d):
            Ma, Mb = (item(d, "copies", e["copy"])["m"] for e in (a, b))
            more, v = {}, value
            if kind == "fixed":
                more["m"] = PL.between(Ma, Mb)
            elif kind != "faces":
                of = [(item(d, "copies", e["copy"])["part"], e) for e in (a, b)]
                ends = self.ends(d, of)
                if any("error" in e for e in ends):
                    raise ValueError(next(e["error"] for e in ends if "error" in e))
                na, nb = (J._turn(M, e["n"]) for M, e in zip((_rows(Ma), _rows(Mb)), ends))
                if kind == "axes":
                    more["flip"] = J._dot(na, nb) < 0
                else:
                    t = self._hinge(d, a["copy"], b["copy"], ends[0]["n"])
                    now = J.between(na, nb, J._turn(_rows(Ma), t) if t else None)
                    if t:
                        more["turn"] = t if now >= 0 else [-c for c in t]
                    v = round(abs(now), 9) if v is None else v
            if flip is not None and kind in ("faces", "axes"):
                more["flip"] = flip
            return add_joint(d, kind, a, b, v, **more)
        return self.change("Unir: " + JOINTS.get(kind, kind).lower(), make)

    def _hinge(self, doc: dict, a: str, b: str, n) -> list | None:
        """El eje que ya comparten las dos piezas, en la primera, si el ángulo se mide a su alrededor."""
        for j in doc["joints"]:
            if j["type"] == "axes" and not j.get("off") and {j["a"]["copy"], j["b"]["copy"]} == {a, b}:
                e = self.ends(doc, [(item(doc, "copies", a)["part"], j["a" if j["a"]["copy"] == a else "b"])])[0]
                if "error" not in e and abs(J._dot(e["n"], n)) < 1e-6:
                    return list(e["n"])
        return None

    def set_joint(self, jid: str, **values) -> None:
        j = item(self.doc, "joints", jid)
        v = values.get(VALUE.get(j["type"]))
        if isinstance(v, (int, float)) and _inside(j, v) != v:
            raise ValueError(f"Esa unión {say_limits(j)}")
        self.change("Cambiar la unión", lambda d: item(d, "joints", jid).update(values))

    def remove_joint(self, jid: str) -> None:
        self.change("Quitar la unión", lambda d: d["joints"].remove(item(d, "joints", jid)))

    def hold(self, cid: str, on: bool = True) -> None:
        """Dejarla quieta, o soltarla."""
        def go(d):
            c = item(d, "copies", cid)
            c.pop("fixed", None)
            if on:
                c["fixed"] = True
        self.change("Dejar quieta" if on else "Soltar", go)

    def dress(self, pid: str, m: dict | None) -> None:
        """El material de una pieza, puesto en el ensamblaje: manda sobre el que traiga la suya."""
        from . import materials

        def go(d):
            p = item(d, "parts", pid)
            materials.put(p, m)
            p.pop("own_material", None)
            if m:
                p["own_material"] = True
        self.change(f"Material {m['name']}" if m else "Quitar el material", go)

    def weigh(self, pid: str, kg, center=None, source: str = "") -> None:
        """El peso de una pieza, a mano (None lo quita)."""
        from . import mass

        def go(d):
            p = item(d, "parts", pid)
            mass.set_weight(p, kg, center)
            if kg is not None and source:
                p["weight"]["source"] = source
        self.change("Peso a mano" if kg is not None else "Quitar el peso a mano", go)

    def move(self, cid: str, m: list) -> None:
        """La lleva a `m`; si tiene uniones, se queda en el sitio más cercano que las cumple."""
        if not D.rigid(m):
            raise ValueError("Una copia solo puede girarse y moverse")
        if item(self.doc, "copies", cid).get("fixed"):
            raise ValueError("Está quieta: suéltala para moverla")

        def go(d):
            from . import gear_asm
            item(d, "copies", cid)["m"] = [float(v) for v in m]
            self._follow(d, cid)
            for j in d["joints"]:                              # una rueda se lleva alrededor de la otra
                if j["type"] == "gear" and j.get("side") and cid in (j["a"]["copy"], j["b"]["copy"]) and not item(d, "copies", j["b"]["copy"]).get("fixed"):
                    try:
                        j["side"] = gear_asm._side(d, self.folder, j["a"], j["b"])
                    except ValueError:
                        continue
        self.change("Mover", go)

    def _follow(self, d: dict, cid: str) -> None:
        """Las uniones con topes de una pieza que se mueve a mano toman la medida del sitio al que se lleva, sin pasarse."""
        js = [j for j in d["joints"] if ("min" in j or "max" in j) and j["type"] in VALUE and cid in (j["a"]["copy"], j["b"]["copy"]) and not j.get("off")
              and isinstance(j[VALUE[j["type"]]], (int, float))]
        ends = iter(self.ends(d, [(item(d, "copies", j[k]["copy"])["part"], j[k]) for j in js for k in "ab"]) if js else ())
        for j in js:
            a, b = next(ends), next(ends)
            if "error" in a or "error" in b:
                continue
            A, B = (_rows(item(d, "copies", j[k]["copy"])["m"]) for k in "ab")
            na, was = J._turn(A, a["n"]), float(j[VALUE[j["type"]]])
            if j["type"] == "faces":
                v = J._dot(J._side(J._put(B, b["p"]), J._put(A, a["p"]), -1.0), na)
            else:
                v = J.between(na, J._turn(B, b["n"]), J._turn(A, j["turn"]) if j.get("turn") else None)
                if j.get("turn"):                              # la vuelta más cercana a donde estaba
                    v += 360.0 * round((was - v) / 360.0)
            j[VALUE[j["type"]]] = round(_inside(j, float(v)), 6)

    def trial(self) -> "Assembly":
        """Otro igual para probar: lo que se le haga no toca este documento, ni su deshacer, ni el disco. Comparte lo ya medido."""
        t = Assembly(self.engine, self.cfg, copy.deepcopy(self.doc), self.mesh)
        t._info, t._ends, t._wheels = self._info, self._ends, self._wheels
        return t

    # ------------------------------------------------------------------ choques y lista
    def clashes(self, tol: float = TOUCH, progress=None, cancel=None, only=None) -> dict:
        """{pairs: [{a, b, volume, bbox, accepted, text}], failed: [texto]}: qué piezas se meten una en otra, de más a menos. Las roscas
        cuentan sin su hélice; un tornillo dentro de su misma rosca no choca: sale en `threads` ([{a, b, label}]). `only` = solo las parejas de esas copias."""
        doc, plans, screws, out = self.doc, {}, {}, {"pairs": [], "failed": [], "threads": []}
        for p in doc["parts"]:
            try:
                plans[p["id"]] = plan(doc, self.folder, p["id"])["steps"]
                part = recipe(doc, self.folder, p["id"])["part"]
                if D.skins(part):
                    out["failed"].append(f"«{p['name']}» no se ha mirado: está abierta, sin cerrar")
                own = HW.screw_of((p.get("link") or {}).get("id"), part)
                if own:
                    screws[p["id"]] = own
            except ValueError as e:
                out["failed"].append(str(e))
        r = self.engine.call("clash", {"parts": plans, "copies": doc["copies"], "tol": tol, "only": list(only or ()), "screws": screws}, 600.0, progress, cancel)
        names, ok = copy_names(doc), {frozenset(x["of"]): x["volume"] for x in doc["accepted"]}
        out["failed"] += [f"«{names[x['a']]}» y «{names[x['b']]}»: no se han podido comparar" for x in r["failed"]]
        for x in sorted(r["pairs"], key=lambda x: -x["volume"]):
            v = ok.get(frozenset((x["a"], x["b"])))
            x["accepted"] = v is not None and x["volume"] <= v * 1.01 + tol             # si después se meten más, vuelve a avisar
            x["text"] = f"«{names[x['a']]}» y «{names[x['b']]}» se meten una en otra: {_volume(x['volume'])} en común"
            if x.get("odd"):
                x["text"] += f". {odd_threads(x['odd'])}"
            out["pairs"].append(x)
        out["threads"] = r["threads"]
        return out

    def accept(self, pair: dict, on: bool = True) -> None:
        """Este choque es a propósito (un tornillo en su rosca); con `on` falso, vuelve a avisar."""
        of = sorted((pair["a"], pair["b"]))

        def go(d):
            d["accepted"] = [x for x in d["accepted"] if sorted(x["of"]) != of] + ([{"of": of, "volume": pair["volume"]}] if on else [])
        self.change("Aceptar el choque" if on else "Volver a avisar", go)

    def materials(self, errors: dict | None = None) -> list[dict]:
        """La lista de materiales, una fila por pieza: {part, name, count, size: [x, y, z] en mm, volume en mm³ de una, material, color, origin}.
        Las medidas son las de su caja en los ejes en que se dibujó. Si no se puede medir, `size` es None y `error` dice por qué
        (`errors` = las que ya se sabe que no, por pieza: no se vuelve a intentar)."""
        rows = []
        for p in self.doc["parts"]:
            ln = p.get("link")
            row = {"part": p["id"], "name": p["name"], "count": sum(c["part"] == p["id"] for c in self.doc["copies"]), "size": None, "volume": None,
                   "material": p["material"], "color": p["color"], "error": "",
                   "origin": "De este ensamblaje" if ln is None else f"FORMS · {ln.get('name', '')}" if ln["kind"] == "form" else os.path.basename(ln["path"])}
            try:
                if errors and p["id"] in errors:
                    raise ValueError(errors[p["id"]])
                b = self.info(p["id"])["body"]
                row.update(size=[z - a for a, z in zip(*b["bbox"])], volume=b["volume"])
            except ValueError as e:
                row["error"] = str(e)
            rows.append(row)
        return rows

    def lines(self) -> list[str]:
        """Todo lo que hay que decir de las uniones, en llano: primero lo que falla y después lo que queda libre."""
        r, names, who = self.report, joint_names(self.doc), copy_names(self.doc)
        out = [f"«{names[j]}»: {t}" for j, t in r.failed.items()]
        out += [f"«{who[g[0]]}» y lo unido a ella no tienen ninguna pieza quieta: se mueven enteras." for g in r.loose]
        return out + [f"«{who[k]}»: {f['text'][0].lower()}{f['text'][1:]}." for k, f in r.free.items() if f["n"]]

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


def is_assembly(path: str) -> bool:
    """¿Es de un ensamblaje, se llame como se llame? Lo que no se puede leer, no: que lo diga quien lo abra."""
    try:
        return PK.load_json(path).get("kind") == KIND
    except (OSError, ValueError, AttributeError):
        return False


def bring(cfg: str, path: str) -> tuple[dict, str]:
    """Un ensamblaje de fuera, con las piezas que lleva dentro (o al lado, si es una receta suelta): (documento, aviso). Las de FORMS que
    aquí no están se crean, para poder cambiarlas; las que están no se tocan: si son distintas, el ensamblaje lo dice."""
    doc, note = STORE.bring(cfg, path)
    folder, n = STORE.project_dir(cfg, doc["id"]), 0
    for p in doc["parts"]:
        ln = p.get("link") or {}
        if ln.get("kind") != "form" or os.path.isfile(ST.STORE.path_of(cfg, ln["id"])):
            continue
        try:
            r = recipe(doc, folder, p["id"])
        except ValueError:
            continue
        one = {**D.new_form(ln.get("name") or p["name"], {**r["part"], "id": "p1"}), "id": ln["id"], "params": r["params"]}
        to = ST.STORE.project_dir(cfg, ln["id"])
        _keep(to, r, folder)                                  # comprueba y copia sus cuerpos
        shutil.rmtree(os.path.join(to, PIECES), ignore_errors=True)
        ST.STORE.save(cfg, D.clean(one))
        n += 1
    if n:
        more = f"{n} de sus piezas no estaban aquí: ya las tienes en FORMS." if n > 1 else "Una de sus piezas no estaba aquí: ya la tienes en FORMS."
        note = f"{note} {more}".strip()
    return doc, note


def open_doc(cfg: str, aid: str) -> tuple[dict, str]:
    """(documento, aviso), como `forms.store.open`: si está dañado, lo último bueno, y se dice."""
    return ST.open(cfg, aid, STORE)
