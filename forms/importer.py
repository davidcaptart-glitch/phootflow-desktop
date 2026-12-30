"""Traer un STEP, un IGES o una pieza de otro programa a un documento (§6.13; sin Qt ni OCCT).

`look` lo lee en el proceso del motor y dice qué trae: cada cuerpo con su nombre, medidas, si es válido, con qué
tolerancia se cosió y cuántos lados quedan abiertos. `bring` copia el elegido a `cuerpos/`, junto al documento, y añade la
operación «Importado». Si no es un sólido válido y cerrado solo puede entrar como referencia: se mira, no se corta.

El original se enlaza, nunca se toca. `state` dice si cambió y `refresh` devuelve **otra** pieza con el cuerpo al día; cada
cara igual que antes conserva su nombre, y lo que se apoyaba en una que cambió se para y se dice.

Lo de SolidWorks y Parasolid lo lee `cad_read.bridge`, que contesta lo mismo que aquí un STEP (D-517): `look` es la única puerta, así
que un ensamblaje y «Actualizar desde el original» también los abren. Qué se abre lo dice `cad_read.registry`.
"""
from __future__ import annotations

import copy
import hashlib
import math
import os
import shutil

from . import doc as D
from .engine import EngineError

FORMATS = {".step": "STEP", ".stp": "STEP", ".igs": "IGES", ".iges": "IGES", ".brep": "BREP", ".brp": "BREP"}
CAD_EXT = (".step", ".stp", ".igs", ".iges")
MAX_MB, SECONDS = 300, 900.0
BODIES = "cuerpos"


def _sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def extensions() -> tuple[str, ...]:
    """Lo que se abre hoy: STEP, IGES y las piezas de otros programas que se saben leer."""
    from cad_read import bridge
    return CAD_EXT + bridge.extensions()


def takes(path: str) -> bool:
    """También lo que aún no se sabe abrir de un programa conocido: `look` dice por qué."""
    if os.path.splitext(path)[1].lower() in CAD_EXT:
        return True
    from cad_read import bridge
    return bridge.takes(path)


def programs() -> str:
    """«STEP, IGES, SolidWorks y Parasolid», para el filtro de archivos."""
    from cad_read import bridge
    names = ["STEP", "IGES"] + [p.name for p in bridge.programs()]
    return ", ".join(names[:-1]) + " y " + names[-1]


def masks() -> str:
    return " ".join("*" + e for e in extensions())


def look(engine, path: str, progress=None, cancel=None) -> dict:
    """Lo que trae el archivo (`bodies`: los válidos primero, del más grande al más pequeño). `ValueError` si no vale."""
    kind = FORMATS.get(os.path.splitext(path)[1].lower())
    if kind is None:
        if takes(path):
            from cad_read import bridge
            return bridge.look(engine, path, progress, cancel)
        raise ValueError(f"FORMS abre {programs()}")
    path = os.path.abspath(path)
    mb = os.path.getsize(path) / 1e6
    if mb > MAX_MB:
        raise ValueError(f"El archivo ocupa {mb:.0f} MB: como mucho {MAX_MB}")
    sha = _sha(path)
    try:
        r = engine.call("import", {"path": path, "format": kind}, SECONDS, progress, cancel)
    except EngineError as e:
        if e.code != "crashed":
            raise
        # pasar las caras a su forma exacta puede tumbar OCCT: el cuerpo, tal como llegó
        r = engine.call("import", {"path": path, "format": kind, "exact": False}, SECONDS, progress, cancel)
    return {**r, "path": path, "format": kind, "source_sha": sha}


def size(b: dict) -> list[float]:
    return [z - a for a, z in zip(*b["bbox"])]


def dims(b: dict) -> str:
    return " × ".join(f"{round(v, 2):g}".replace(".", ",") for v in size(b)) + " mm"


def why(b: dict) -> str:
    """Por qué un cuerpo no es una pieza; vacío si lo es."""
    if b["valid"]:
        return ""
    return f"abierto por {b['free']} {'lado' if b['free'] == 1 else 'lados'}" if b["free"] else "cerrado, pero no es un sólido válido"


def describe(b: dict, k: int = 0) -> str:
    """«Tapa · 40 × 30 × 10 mm · sólido» o por qué solo sirve de referencia."""
    what = "sólido" + (" (reparado al leerlo)" if b["repaired"] else "") if b["valid"] else why(b) + ": solo como referencia"
    sew = f" · cosido a {b['tol']:g} mm".replace(".", ",") if b["tol"] else ""
    return f"{b['name'] or f'Cuerpo {k + 1}'} · {dims(b)} · {what}{sew}"


def notes(r: dict) -> list[str]:
    """Lo que hay que decir antes de elegir."""
    out, n = [], len(r["bodies"])
    if n > 1:
        out.append(f"El archivo trae {n} cuerpos. FORMS trabaja con una pieza: elige cuál entra.")
        if r["format"] == "IGES":
            out.append("Un IGES no dice de qué pieza es cada cara: dos piezas que se tocan pueden salir unidas. "
                       "Para un conjunto, mejor un STEP.")
    big = max(range(n), key=lambda k: r["bodies"][k]["area"]) if n else 0
    if n > 1 and why(r["bodies"][big]):
        b = r["bodies"][big]
        out.append(f"El más grande ({b['name'] or f'Cuerpo {big + 1}'}, {dims(b)}) está {why(b)}: solo puede entrar como referencia.")
    tols = [b["tol"] for b in r["bodies"] if b["tol"]]
    if tols and max(tols) >= 1e-2:
        out.append(f"Las caras estaban separadas: se han cosido a {max(tols):g} mm".replace(".", ",") + ". Las medidas pueden "
                   "variar en eso.")
    return out


def bring(part: dict, r: dict, i: int, folder: str, op: str | None = None, ref: bool = False) -> str:
    """Copia el cuerpo `i` a la carpeta del documento y lo añade a la pieza. Devuelve el id de la operación."""
    b = r["bodies"][i]
    ref = ref or not b["valid"]
    op = op or ("add" if D.has_body(part) else "new")
    file = _keep(r, b, folder)
    sid = f"s{1 + max([int(s['id'][1:]) for s in part['sources'] if s['id'][1:].isdigit()], default=0)}"
    part["sources"].append({"id": sid, "kind": r["format"].lower(), "path": r["path"], "sig": r["source_sha"],
                            "body": i, "name": b["name"], "tol": b["tol"], "unit": r["unit"], "why": why(b)})
    n = len(b["faces"])
    f = {"source": sid, "file": file, "op": op, "faces": list(range(1, n + 1)), "face_next": n + 1}
    if b["name"]:
        f["name"] = b["name"]
    if ref:
        f["ref"] = True
    return D.add(part, "import", **f)


def files(f: dict) -> list[str]:
    """Los cuerpos guardados que usa una operación «import»: el de ahora y, si se han reconocido sus operaciones, el que se trajo."""
    return [str(x.get("file")) for x in (f, f.get("original")) if x and x.get("file")]


def _keep(r: dict, b: dict, folder: str) -> str:
    name = f"{BODIES}/{b['sha256']}.brep"
    dst = os.path.join(folder, BODIES, f"{b['sha256']}.brep")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if not os.path.isfile(dst) or _sha(dst) != b["sha256"]:
        tmp = dst + ".part"
        shutil.copyfile(os.path.join(r["dir"], b["file"]), tmp)
        if _sha(tmp) != b["sha256"]:
            os.remove(tmp)
            raise ValueError("El cuerpo no se ha copiado bien")
        os.replace(tmp, dst)
    return name


def state(src: dict) -> str:
    """ok | modified | missing"""
    if not os.path.isfile(src["path"]):
        return "missing"
    return "ok" if _sha(src["path"]) == src["sig"] else "modified"


def lost(part: dict, folder: str) -> list[dict]:
    """Las operaciones cuyo cuerpo no está en la carpeta del documento, o está dañado."""
    out = []
    for f in part["features"]:
        if f["type"] == "import" and not f.get("off"):
            p = os.path.join(folder, *f["file"].split("/"))
            if not os.path.isfile(p) or _sha(p) != os.path.splitext(os.path.basename(p))[0]:
                out.append(f)
    return out


def mend(engine, part: dict, folder: str, package: str = "", progress=None, cancel=None) -> int:
    """Vuelve a poner los cuerpos perdidos, los mismos: del archivo guardado fuera (`package`) o leyendo otra vez el original, si no ha cambiado.
    De la
    receta solo cambia el nombre del archivo (el motor no lo escribe dos veces igual). Devuelve cuántos ha recuperado."""
    from . import package as PK
    bad = lost(part, folder)
    if bad and package and os.path.isfile(package):
        try:
            got = PK.read(package, ("files",))["files"]
            PK.put({f["file"]: got[f["file"]] for f in bad if f["file"] in got}, folder)
        except (OSError, ValueError, KeyError):
            pass
    seen = {}
    for f in lost(part, folder):
        src = next((s for s in part["sources"] if s["id"] == f.get("source")), None)
        if src is None or state(src) != "ok":
            continue
        r = seen.get(src["path"]) or seen.setdefault(src["path"], look(engine, src["path"], progress, cancel))
        b = r["bodies"][src["body"]] if src["body"] < len(r["bodies"]) else None
        if b and len(b["faces"]) == len(f.get("faces") or b["faces"]) and b["name"] == src.get("name"):      # el mismo archivo, leído igual
            f["file"] = _keep(r, b, folder)
    return len(bad) - len(lost(part, folder))


def _match(old: list[dict], new: list[dict]) -> list[int | None]:
    """Para cada cara nueva, qué cara de antes es: la misma clase, superficie y sitio. Si hay dos iguales, ninguna."""
    def same(a, b):
        return (a["kind"] == b["kind"] and abs(a["area"] - b["area"]) <= 1e-6 * max(a["area"], b["area"])
                and math.dist(a["center"], b["center"]) <= 1e-5)
    got = [[k for k, a in enumerate(old) if same(a, b)] for b in new]
    used = [k for g in got for k in g]
    return [g[0] if len(g) == 1 and used.count(g[0]) == 1 else None for g in got]


def refresh(engine, part: dict, fid: str, folder: str, r: dict | None = None, i: int | None = None, progress=None,
            cancel=None) -> tuple[dict, dict]:
    """(otra pieza con el cuerpo al día, {same, new, gone}). Sin `r` se vuelve a leer el original."""
    out = copy.deepcopy(part)
    f = D.get(out, fid)
    src = next(s for s in out["sources"] if s["id"] == f["source"])
    if r is None:
        r = look(engine, src["path"], progress, cancel)
    if i is None:
        named = [k for k, b in enumerate(r["bodies"]) if b["name"] and b["name"] == src.get("name")]
        i = named[0] if len(named) == 1 else src["body"] if len(r["bodies"]) > src["body"] else None
        if i is None or len(r["bodies"]) > 1 and len(named) != 1:
            raise ValueError("El archivo ha cambiado y no se sabe cuál de sus cuerpos es: elígelo")
    b = r["bodies"][i]
    if not b["valid"] and not f.get("ref"):
        raise ValueError("El cuerpo de ahora no es un sólido válido y cerrado: no se cambia")
    old = engine.call("faces", {"path": os.path.join(folder, *f["file"].split("/"))})["faces"]
    ids, nxt = f.get("faces") or list(range(1, len(old) + 1)), f.get("face_next", len(old) + 1)
    names, same = [], 0
    for k in _match(old, b["faces"]):
        if k is None:
            names.append(nxt)
            nxt += 1
        else:
            names.append(ids[k])
            same += 1
    f.update(file=_keep(r, b, folder), faces=names, face_next=nxt)
    src.update(sig=r["source_sha"], body=i, name=b["name"], tol=b["tol"], unit=r["unit"], why=why(b))
    return out, {"same": same, "new": len(names) - same, "gone": len(old) - same}
