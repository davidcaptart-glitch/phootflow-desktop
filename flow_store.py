"""FLOW: guardar, autoguardar, recuperar y versiones (sin Qt).

Dónde (todo en el equipo, como el resto de PhootFlow):

    %APPDATA%\\PhootFlow\\flow\\documentos\\<id>.pfflow            documento guardado
    %APPDATA%\\PhootFlow\\flow\\documentos\\<id>.pfflow.autosave   autoguardado (cada pocos segundos con cambios)
    %APPDATA%\\PhootFlow\\flow\\versiones\\<id>\\<fecha>.pfflow     versiones (al guardar, como mucho una cada
                                                                  `VERSION_EVERY` s; se guardan `KEEP_VERSIONS`)

Las escrituras son atómicas (archivo temporal + `os.replace`): un corte de luz deja el documento anterior o el
nuevo, nunca uno a medias. El autoguardado va aparte para no pisar lo guardado a mano: si al abrir hay un
autoguardado más nuevo que el documento (la app se cerró sin guardar), `recovery()` lo ofrece.
"""
from __future__ import annotations

import json
import os
import shutil
import time

import flow_model as FM

KEEP_VERSIONS = 30
VERSION_EVERY = 300.0
AUTOSAVE = ".autosave"


def root(cfg_dir: str) -> str:
    d = os.path.join(cfg_dir, "flow")
    os.makedirs(d, exist_ok=True)
    return d


def docs_dir(cfg_dir: str) -> str:
    d = os.path.join(root(cfg_dir), "documentos")
    os.makedirs(d, exist_ok=True)
    return d


def versions_dir(cfg_dir: str, doc_id: str) -> str:
    return os.path.join(root(cfg_dir), "versiones", doc_id)


def doc_path(cfg_dir: str, doc_id: str) -> str:
    return os.path.join(docs_dir(cfg_dir), doc_id + FM.EXT)


def _write_json(path: str, data, compact: bool = True) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        if compact:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        else:
            json.dump(data, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def read(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    from storage import paths as SP
    SP.fix_doc(d)                       # rutas de otro equipo, solo en memoria (D-437)
    return FM.normalize(d)


def save(cfg_dir: str, doc: dict, path: str | None = None, version: bool = True) -> str:
    """Guarda el documento (en su sitio de la biblioteca o en `path`), borra su autoguardado y, si toca, deja
    una versión."""
    doc["modified"] = time.time()
    path = path or doc_path(cfg_dir, doc["id"])
    _write_json(path, doc)
    try:
        os.remove(path + AUTOSAVE)
    except OSError:
        pass
    if version:
        snapshot(cfg_dir, doc, min_gap=VERSION_EVERY)
    try:                                   # copia de seguridad (D-428/D-429): solo si la regla lo pide; nunca falla
        import storage.hooks as SHK
        SHK.after_save([path], "flow", cfg_dir=cfg_dir)
    except Exception:
        pass
    return path


def autosave(cfg_dir: str, doc: dict, path: str | None = None) -> str:
    path = (path or doc_path(cfg_dir, doc["id"])) + AUTOSAVE
    _write_json(path, dict(doc, autosaved=time.time()))
    return path


def recovery(path: str) -> dict | None:
    """El autoguardado de `path` si es más nuevo que el documento guardado (o si este no existe)."""
    a = path + AUTOSAVE
    if not os.path.exists(a):
        return None
    if os.path.exists(path) and os.path.getmtime(path) >= os.path.getmtime(a):
        return None
    try:
        doc = read(a)
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    doc.pop("autosaved", None)
    return doc


def discard_recovery(path: str) -> None:
    try:
        os.remove(path + AUTOSAVE)
    except OSError:
        pass


def pending_recoveries(cfg_dir: str) -> list[str]:
    """Documentos de la biblioteca con un autoguardado pendiente (cierres inesperados)."""
    d = docs_dir(cfg_dir)
    out = []
    for n in os.listdir(d):
        if n.endswith(FM.EXT + AUTOSAVE):
            p = os.path.join(d, n[: -len(AUTOSAVE)])
            if recovery(p) is not None:
                out.append(p)
    return out


def list_documents(cfg_dir: str) -> list[tuple[str, dict]]:
    """(ruta, documento) de la biblioteca, el último modificado primero. Los que solo tienen autoguardado
    (nunca guardados a mano) también salen, para no perderlos."""
    d = docs_dir(cfg_dir)
    seen, out = set(), []
    for n in os.listdir(d):
        if n.endswith(FM.EXT):
            p = os.path.join(d, n)
        elif n.endswith(FM.EXT + AUTOSAVE) and not os.path.exists(os.path.join(d, n[: -len(AUTOSAVE)])):
            p = os.path.join(d, n[: -len(AUTOSAVE)])
        else:
            continue
        if p in seen:
            continue
        seen.add(p)
        try:
            doc = read(p) if os.path.exists(p) else recovery(p)
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        if doc:
            out.append((p, doc))
    return sorted(out, key=lambda t: -float(t[1].get("modified", 0)))


def delete(cfg_dir: str, path: str) -> None:
    """Quita un documento de la biblioteca: va a la papelera de versiones (no se borra su historial)."""
    for p in (path, path + AUTOSAVE):
        if os.path.exists(p):
            try:
                doc_id = os.path.basename(path)[: -len(FM.EXT)]
                vd = versions_dir(cfg_dir, doc_id)
                os.makedirs(vd, exist_ok=True)
                shutil.move(p, os.path.join(vd, f"borrado-{int(time.time())}{os.path.basename(p)[len(doc_id):]}"))
            except OSError:
                pass


def duplicate(cfg_dir: str, doc: dict, name: str | None = None) -> dict:
    import copy
    d = copy.deepcopy(doc)
    d["id"] = FM.new_id()
    d["name"] = name or (doc.get("name", "") + " (copia)")
    d["created"] = d["modified"] = time.time()
    save(cfg_dir, d, version=False)
    return d


# ------------------------------------------------------------------ versiones

def snapshot(cfg_dir: str, doc: dict, label: str = "", min_gap: float = 0.0) -> str | None:
    """Guarda una versión del documento. Con `min_gap` no guarda si la última es más reciente que eso."""
    vd = versions_dir(cfg_dir, doc["id"])
    vs = versions(cfg_dir, doc["id"])
    now = time.time()
    if min_gap and vs and now - vs[0]["time"] < min_gap:
        return None
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now)) + f"-{int(now * 1000) % 1000:03d}"
    path = os.path.join(vd, stamp + FM.EXT)
    _write_json(path, dict(doc, version_label=label, version_time=now))
    for old in vs[KEEP_VERSIONS - 1:]:
        if not old.get("label"):   # las versiones con nombre no se tiran
            try:
                os.remove(old["path"])
            except OSError:
                pass
    return path


def versions(cfg_dir: str, doc_id: str) -> list[dict]:
    """Versiones guardadas, la más nueva primero: {path, time, label, pages}."""
    vd = versions_dir(cfg_dir, doc_id)
    out = []
    if not os.path.isdir(vd):
        return out
    for n in os.listdir(vd):
        if not n.endswith(FM.EXT) or n.startswith("borrado-"):
            continue
        p = os.path.join(vd, n)
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        out.append({"path": p, "time": float(d.get("version_time", os.path.getmtime(p))),
                    "label": d.get("version_label", ""), "pages": len(d.get("pages", []))})
    return sorted(out, key=lambda v: -v["time"])


def restore_version(path: str) -> dict:
    doc = read(path)
    doc.pop("version_label", None)
    doc.pop("version_time", None)
    return doc
