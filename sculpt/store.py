"""Las figuras de SCULPT en disco: guardar, autoguardar, versiones, y qué pasa si algo se daña (sin Qt).

    <cfg>/sculpt/proyectos/<id>/proyecto.pfsculpt    las partes y sus recetas (JSON)
    <cfg>/sculpt/proyectos/<id>/mallas/<huella>.npz  las mallas; una que no cambia no se vuelve a escribir
    <cfg>/sculpt/proyectos/<id>/tex/<huella>.png     lo pintado en el dibujo
    <cfg>/sculpt/versiones/<id>/<fecha>.pfsculpt     versiones (usan las mismas mallas)

El nombre de una malla o textura es la huella de su contenido, y se comprueba al abrir. Primero se escriben las mallas y al
final el JSON: un corte a mitad deja lo de antes entero.

`open` no pierde más de lo que está roto. Si lo dañado es el JSON, se aparta y se abre lo último bueno. Si es la malla de una
parte, se aparta y esa parte vuelve con su última malla buena o, si no hay, recién hecha del dibujo. Siempre lo dice.
"""
from __future__ import annotations

import builtins
import copy
import hashlib
import io
import os
import re
import time
import zipfile

import cv2
import numpy as np

from workspaces import project_store as PS

from . import doc as D
from . import mesh as M
from .skin import Skin
from textos import claro

AUTOSAVE = PS.AUTOSAVE
MAX_BYTES = 1 << 30
_SHA = re.compile(r"[0-9a-f]{64}")
_BAD = (OSError, ValueError, TypeError, KeyError, AttributeError)
STORE = PS.ProjectStore("sculpt", D.EXT, D.normalize, D.new_id, lambda d: {"parts": len(d["parts"])})


# ------------------------------------------------------------------ mallas y texturas
def _blob(folder: str, sub: str, ext: str, data: bytes) -> str:
    sha = hashlib.sha256(data).hexdigest()
    path = os.path.join(folder, sub, sha + ext)
    if not (os.path.exists(path) and os.path.getsize(path) == len(data)):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = f"{path}.{os.getpid()}.part"
        with builtins.open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    return sha


def _load(folder: str, sub: str, ext: str, sha) -> tuple[bytes | None, str]:
    """(contenido comprobado, «» · «falta» · «dañado»)."""
    if not isinstance(sha, str) or not _SHA.fullmatch(sha):
        return None, "falta"
    path = os.path.join(folder, sub, sha + ext)
    try:
        if os.path.getsize(path) > MAX_BYTES:
            return None, "dañado"
        with builtins.open(path, "rb") as f:
            data = f.read()
    except OSError:
        return None, "falta"
    return (data, "") if hashlib.sha256(data).hexdigest() == sha else (None, "dañado")


def _aside(path: str) -> str:
    """Aparta un archivo dañado, sin borrarlo. Devuelve su nombre nuevo, o «» si no se ha podido."""
    to = f"{path}.dañado-{time.strftime('%Y%m%d-%H%M%S')}"
    try:
        os.replace(path, to)
    except OSError:
        return ""
    return os.path.basename(to)


def pack(m: dict) -> bytes:
    """Una malla en bytes. En coma flotante de 32 bits: a escala de una figura, milésimas de micra."""
    out = {"rest": m["rest"].astype("<f4"), "tri": m["tri"].astype("<i4"), "side": m["side"].astype("u1")}
    if D.Model.sculpted(m):
        out["pos"] = m["pos"].astype("<f4")
    if m["mask"].any():
        out["mask"] = m["mask"].astype("<f4")
    if m.get("skin") is not None and m["skin"].painted:
        out["skin_uvc"], out["skin"] = m["skin"].uvc.astype("<f4"), cv2.imencode(".png", m["skin"].px, [cv2.IMWRITE_PNG_COMPRESSION, 3])[1].reshape(-1)
    if m.get("uvc") is not None:
        out["uvc"] = m["uvc"].astype("<f4")
    if m.get("patch") is not None:                                        # los trozos de un corte: su arista se ve viva
        out["patch"] = m["patch"].astype("u1")
    buf = io.BytesIO()
    np.savez_compressed(buf, **out)
    return buf.getvalue()


def unpack(data: bytes) -> dict:
    """La malla de esos bytes. `ValueError` si no es una malla entera y cerrada."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_BYTES:
                raise ValueError("demasiado grande")
        with np.load(io.BytesIO(data), allow_pickle=False) as z:
            a = {k: z[k] for k in z.files}
        rest, tri, side = a["rest"].astype(float), a["tri"].astype(np.int64), a["side"].astype(np.uint8)
        pos = a["pos"].astype(float) if "pos" in a else rest.copy()
        mask = a["mask"].astype(float) if "mask" in a else np.zeros(len(rest))
        uvc = a["uvc"].astype(float) if "uvc" in a else np.zeros((len(tri), 3, 2))
        patch = a["patch"].astype(np.uint8) if "patch" in a and a["patch"].shape == (len(tri),) else None      # sin él solo cambia la luz
        skin = None
        if "skin" in a:
            px, on = cv2.imdecode(a["skin"], cv2.IMREAD_UNCHANGED), a["skin_uvc"]
            if px is None or px.ndim != 3 or px.shape[2] != 4 or on.shape != (len(tri), 3, 2) or not np.isfinite(on).all() or on.min() < 0 or on.max() > 1:
                raise ValueError("lo pintado no se lee")
            skin = Skin(on, px.shape[1], px.shape[0], px)
    except (zipfile.BadZipFile, KeyError, OSError, EOFError, cv2.error) as e:
        raise ValueError(f"malla ilegible ({claro(e)})") from None
    if (rest.ndim != 2 or rest.shape[1] != 3 or pos.shape != rest.shape or mask.shape != (len(rest),) or tri.ndim != 2 or tri.shape[1] != 3
            or side.shape != (len(tri),) or not len(tri) or tri.min() < 0 or tri.max() >= len(rest)
            or uvc.shape != (len(tri), 3, 2) or not all(np.isfinite(x).all() for x in (rest, pos, mask, uvc)) or not M.closed(tri)):
        raise ValueError("la malla no cuadra")
    return {"pos": pos, "rest": rest, "tri": tri, "side": side, "xy": rest[:, :2].copy(), "mask": np.clip(mask, 0, 1),
            **({"uvc": uvc} if "uvc" in a else {}), **({"skin": skin} if skin else {}),
            **({"patch": patch} if patch is not None else {})}


def _written(model: D.Model, folder: str) -> dict:
    """El documento con las huellas de sus mallas, ya escritas."""
    parts, used = [], set()
    for p in model.doc["parts"]:
        m = model.mesh(p["id"])
        h = hashlib.sha256()
        for k in ("pos", "rest", "mask", "tri"):
            h.update(m[k].tobytes())
        if m.get("skin") is not None and m["skin"].painted:
            h.update(m["skin"].px.tobytes())
        old = m.get("saved")
        if old is None or old[0] != h.digest() or not os.path.exists(os.path.join(folder, "mallas", old[1] + ".npz")):
            m["saved"] = old = h.digest(), _blob(folder, "mallas", ".npz", pack(m))
        parts.append({**p, "geo": {"sha": old[1], "stamp": m["stamp"], "rev": m["rev"], "sculpted": bool(p["own"]) or D.Model.sculpted(m)}})
        used.add(p["tex"])
    for sha in used - {None}:
        if sha in model.textures and _blob(folder, "tex", ".png", model.textures[sha]) != sha:
            raise ValueError("Una textura no coincide con su huella")
    return {**model.doc, "parts": parts}


def save(cfg: str, model: D.Model, version: bool = True) -> str:
    d = _written(model, STORE.project_dir(cfg, model.doc["id"]))
    for wait in (0.1, 0.2, 0.4, 0.8, None):
        try:
            path = STORE.save(cfg, d, False)
            break
        except PermissionError:              # RENDER, LIBRARY o el antivirus lo están leyendo justo ahora: Windows no deja cambiarlo
            if wait is None:
                raise
            time.sleep(wait)
    if version:
        STORE.snapshot(cfg, d)               # pedida a mano: siempre se guarda, aunque haya otra de hace un momento
    model.doc["modified"] = d["modified"]
    model.written = {k: v for k, v in d.items() if k != "modified"}          # lo guardado, para el historial
    return path


def autosave(cfg: str, model: D.Model) -> str:
    return STORE.autosave(cfg, _written(model, STORE.project_dir(cfg, model.doc["id"])))


# ------------------------------------------------------------------ abrir
def _try(path: str) -> dict | None:
    try:
        d = STORE.read(path)
    except _BAD:
        return None
    for k in ("autosaved", "version_label"):
        d.pop(k, None)
    return d


def _others(cfg: str, pid: str):
    """(documento, cuándo, qué es) legibles aparte del archivo principal, del más reciente al más antiguo."""
    a = STORE.path_of(cfg, pid) + AUTOSAVE
    got = [(a, os.path.getmtime(a), "el autoguardado")] if os.path.exists(a) else []
    got += [(v["path"], v["when"], "la versión") for v in STORE.versions(cfg, pid)]
    for path, when, kind in sorted(got, key=lambda g: -g[1]):
        if (d := _try(path)) is not None:
            yield d, when, kind


def _when(t: float) -> str:
    return time.strftime("%d/%m a las %H:%M", time.localtime(t))


def _mesh(folder: str, geo) -> tuple[dict | None, str]:
    geo = geo if isinstance(geo, dict) else {}
    data, why = _load(folder, "mallas", ".npz", geo.get("sha"))
    if data is None:
        return None, why
    try:
        return {**unpack(data), "stamp": str(geo.get("stamp")), "rev": int(geo.get("rev") or 0)}, ""
    except (ValueError, TypeError):
        return None, "dañado"


def _model(cfg: str, d: dict) -> tuple[D.Model, list[str]]:
    folder, notes, meshes, tex = STORE.project_dir(cfg, d["id"]), [], {}, {}
    for p in list(d["parts"]):
        geo, p["geo"] = p["geo"], None
        m, why = _mesh(folder, geo)
        if m is None and why == "dañado":
            _aside(os.path.join(folder, "mallas", geo["sha"] + ".npz"))
        geo = geo if isinstance(geo, dict) else {}
        if m is None and (p["own"] or geo.get("sculpted")):
            for o, when, kind in _others(cfg, d["id"]):
                q = next((q for q in o["parts"] if q["id"] == p["id"]), None)
                if q and isinstance(q["geo"], dict) and q["geo"].get("sha") != geo.get("sha") and (m := _mesh(folder, q["geo"])[0]):
                    p["own"] = q.get("own")
                    notes.append(f"Lo esculpido en «{p['name']}» estaba dañado: vuelve como estaba en {kind} del {_when(when)}.")
                    break
            else:
                if p["own"] and p["own"]["kind"] != "mesh":
                    d["parts"].remove(p)
                    notes.append(f"La malla de «{p['name']}» estaba dañada y no hay otra copia: la parte se ha quitado. Vuelve a traerla.")
                    continue
                p["own"] = None
                notes.append(f"Lo esculpido en «{p['name']}» estaba dañado y no hay otra copia: la parte vuelve recién hecha del dibujo.")
        if m is not None:
            meshes[p["id"]] = m
        if p["tex"] and p["tex"] not in tex:
            data, why = _load(folder, "tex", ".png", p["tex"])
            if data is not None:
                tex[p["tex"]] = data
            else:
                if why == "dañado":
                    _aside(os.path.join(folder, "tex", p["tex"] + ".png"))
                notes.append(f"El dibujo de «{p['name']}» estaba dañado: se queda en un color liso hasta traerlo otra vez.")
    model = D.Model(d, tex, meshes)
    for p in d["parts"]:
        model.mesh(p["id"])
    out = notes + model.notes
    model.notes = []
    return model, out


def open(cfg: str, pid: str) -> tuple[D.Model, str]:  # noqa: A001
    """(figura, aviso). El aviso va vacío si todo está bien. `ValueError` si no se puede abrir de ninguna forma."""
    path = STORE.path_of(cfg, pid)
    try:
        d, notes = STORE.load(cfg, pid), []
    except D.Newer:
        raise
    except _BAD as e:
        good = next(_others(cfg, pid), None)
        if good is None:
            raise ValueError(f"No se puede abrir y no hay ninguna versión buena guardada ({claro(e)}).") from None
        d, when, kind = good
        there = os.path.exists(path)
        aside = _aside(path) if there else ""
        notes = [f"El archivo {'estaba dañado' if there else 'no estaba'}: se ha abierto {kind} del {_when(when)}."
                 + (f" El dañado se ha dejado aparte como «{aside}»." if aside else "")]
    d["id"] = pid
    written = copy.deepcopy(d)
    model, more = _model(cfg, d)
    if notes or more:
        save(cfg, model, version=False)
    else:
        model.written = {k: v for k, v in written.items() if k != "modified"}
    return model, " ".join(notes + more)


def bring(cfg: str, path: str) -> tuple[str, str]:
    """Una figura de fuera: (su id aquí, aviso). Si a su lado están sus mallas y sus dibujos (la carpeta entera, de otro PC), vienen con ella."""
    src = os.path.dirname(os.path.abspath(path))
    d = STORE.import_file(cfg, path)
    to, lost = STORE.project_dir(cfg, d["id"]), []
    for p in d["parts"]:
        geo = p["geo"] if isinstance(p["geo"], dict) else {}
        for sub, ext, sha in (("mallas", ".npz", geo.get("sha")), ("tex", ".png", p["tex"])):
            if not sha or _load(to, sub, ext, sha)[0] is not None:
                continue
            data = _load(src, sub, ext, sha)[0]
            if data is not None:
                _blob(to, sub, ext, data)
            elif p["name"] not in lost and (sub == "tex" or p["own"] or geo.get("sculpted")):
                lost.append(p["name"])
    return d["id"], "" if not lost else (
        "Este archivo ha venido sin sus mallas, que van en la carpeta de al lado: lo esculpido y lo pintado no están en "
        + ", ".join(f"«{n}»" for n in lost[:6]) + (f" y {len(lost) - 6} partes más" if len(lost) > 6 else "") + ". Copia la carpeta entera de la figura y ábrela otra vez.")


def recovery(cfg: str, pid: str) -> D.Model | None:
    """El autoguardado si es más nuevo que lo guardado (la app se cerró de golpe): para preguntar si se quiere."""
    d = STORE.recovery(cfg, pid)
    if d is None:
        return None
    return _model(cfg, d)[0]


def restore_version(cfg: str, path: str) -> tuple[D.Model, str]:
    m, notes = _model(cfg, STORE.restore_version(path))
    return m, " ".join(notes)


def duplicate(cfg: str, model: D.Model, name: str | None = None) -> D.Model:
    save(cfg, model, version=False)
    d = STORE.duplicate(cfg, _written(model, STORE.project_dir(cfg, model.doc["id"])), name)
    return _model(cfg, d)[0]


def listing(cfg: str) -> list[dict]:
    """Todas, la última que se tocó primero; también las dañadas y las que solo tienen autoguardado (`state`)."""
    out = []
    for pid in os.listdir(STORE.projects_dir(cfg)):
        p = STORE.path_of(cfg, pid)
        there = os.path.exists(p)
        if not (there or os.path.exists(p + AUTOSAVE)):
            continue
        row = {"id": pid, "path": p}
        try:
            d = STORE.read(p)
            out.append({**row, "name": d["name"], "modified": d["modified"], "parts": len(d["parts"]), "state": "ok"})
            continue
        except D.Newer as e:
            out.append({**row, "name": str(e), "modified": os.path.getmtime(p), "state": "newer"})
            continue
        except _BAD:
            good = next(_others(cfg, pid), None)
        out.append({**row, "name": good[0]["name"] if good else pid, "modified": good[1] if good else os.path.getmtime(p if there else p + AUTOSAVE),
                    "state": "damaged" if there else "unsaved"})
    return sorted(out, key=lambda r: -r["modified"])


def from_state(cfg: str, d: dict) -> tuple[D.Model, str]:
    """La figura tal como se guardó en ese momento (`model.written`), con sus mallas del disco."""
    m, notes = _model(cfg, D.normalize(copy.deepcopy(d)))
    return m, " ".join(notes)


def tidy(cfg: str, pid: str, older: float = 86400.0) -> int:
    """Quita las mallas y texturas que ya no usa ni el archivo ni el autoguardado ni ninguna versión. Con algo ilegible, nada."""
    folder, used = STORE.project_dir(cfg, pid), set()
    v = STORE.versions_dir(cfg, pid)
    files = [os.path.join(f, n) for f in (folder, v) if os.path.isdir(f) for n in os.listdir(f) if os.path.isfile(os.path.join(f, n))]
    for path in files:
        d = _try(path)
        if d is None:
            return 0
        for p in d["parts"]:
            used |= {p["tex"], (p["geo"] or {}).get("sha")}
    n = 0
    for sub, ext in (("mallas", ".npz"), ("tex", ".png")):
        f = os.path.join(folder, sub)
        for name in os.listdir(f) if os.path.isdir(f) else ():
            path = os.path.join(f, name)
            if name.endswith(ext) and _SHA.fullmatch(name[:-4]) and name[:-4] not in used and time.time() - os.path.getmtime(path) > older:
                os.remove(path)
                n += 1
    return n
