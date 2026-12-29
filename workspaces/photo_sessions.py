"""Sesiones de Events enlazadas a un proyecto de workspace (sin Qt).

Los workspaces de fotografía (NIGHTLIFE el primero; CELEBRATION, SPORTS o PORTRAIT cuando enlacen fotos) no
guardan fotos: enlazan **carpetas de sesión de Events** (las fotos y su salida «Editadas»). Este módulo es lo común:

- `clean`/`link`: la ficha de una sesión enlazada {id, folder, out, label, photographer, added, origin}. Enlazar no
  copia ni mueve nada.
- `stats`/`totals`: lo que Events sabe de la sesión, leído de su caché sin abrir fotos ni Qt — fotos en la carpeta
  (`engine.list_photos`), analizadas (`<salida>/.phootflow/analisis.json`), revisadas y conservadas
  (`revision.json`: conservar/descartar no va en la caché de análisis) y exportadas (`exportadas.txt`).
- `import_photos`: copia fotos de una tarjeta o carpeta a una carpeta nueva. **Nunca mueve ni borra** el origen
  (regla de PhootFlow); salta lo que ya está idéntico y no pisa nada.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import time
import uuid
from textos import claro

SIDECARS = (".xmp",)          # se copian con su foto al importar
ORIGINS = ("link", "import")


def _sid(v) -> str:
    return v if isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9_-]{3,40}", v) else "s" + uuid.uuid4().hex[:10]


def clean(s) -> dict | None:
    """Sanea la ficha de una sesión leída de disco; None si no vale (sin carpeta)."""
    if not isinstance(s, dict) or not isinstance(s.get("folder"), str) or not s["folder"].strip():
        return None
    from storage import paths as SP
    folder = os.path.normpath(SP.find(s["folder"]))     # la sesión en este equipo (D-437)
    out = s.get("out") if isinstance(s.get("out"), str) and s["out"].strip() else ""
    try:
        added = float(s.get("added"))
    except (TypeError, ValueError):
        added = time.time()
    return {"id": _sid(s.get("id")), "folder": folder, "out": os.path.normpath(out) if out else "",
            "label": str(s.get("label") or "").strip()[:120] or os.path.basename(folder),
            "photographer": str(s.get("photographer") or "").strip()[:120], "added": added,
            "origin": s.get("origin") if s.get("origin") in ORIGINS else "link"}


def link(sessions: list, folder: str, label: str = "", photographer: str = "", out: str = "",
         origin: str = "link") -> dict:
    """Añade la carpeta a `sessions` (no se copia ni se toca). Si ya estaba, devuelve la que había."""
    folder = os.path.normpath(os.path.abspath(folder))
    if not os.path.isdir(folder):
        raise ValueError(f"No existe la carpeta: {folder}")
    for s in sessions:
        if os.path.normcase(s["folder"]) == os.path.normcase(folder):
            return s
    s = clean({"folder": folder, "out": out, "label": label, "photographer": photographer, "origin": origin})
    sessions.append(s)
    return s


def relink(sessions: list, s: dict, folder: str) -> dict:
    """La carpeta de `s` se ha movido a `folder`: cambia solo el enlace (y la salida, si estaba dentro de la de antes)."""
    folder = os.path.normpath(os.path.abspath(folder))
    if not os.path.isdir(folder):
        raise ValueError(f"No existe la carpeta: {folder}")
    if any(x is not s and os.path.normcase(x["folder"]) == os.path.normcase(folder) for x in sessions):
        raise ValueError("Esa carpeta ya está enlazada en este evento.")
    if not stats(dict(s, folder=folder, out=""))["photos"]:
        raise ValueError("En esa carpeta no hay fotos. Elige la que tiene las fotos de la sesión.")
    old = s["folder"]
    if s["out"] and os.path.normcase(s["out"]).startswith(os.path.normcase(old) + os.sep):
        s["out"] = os.path.join(folder, os.path.relpath(s["out"], old))
    s["folder"] = folder
    return s


def rebase(path: str, old: str, new: str) -> str:
    """`path` en la carpeta nueva, si estaba dentro de la de antes y allí ya no está."""
    if not path or not os.path.normcase(path).startswith(os.path.normcase(old) + os.sep) or os.path.exists(path):
        return path
    return os.path.join(new, os.path.relpath(path, old))


def short(path: str, n: int = 2) -> str:
    """Una carpeta para leerla en pantalla: sus últimos nombres («… › Boda › Tarjeta 1»). La ruta entera va en el globo de ayuda."""
    ends = [x for x in os.path.normpath(path).split(os.sep) if x] if path else []
    return path if len(ends) <= n else "… › " + " › ".join(ends[-n:])


def default_out(folder: str) -> str:
    """Carpeta de salida de una sesión: la de su archivo «.phootflow» si lo tiene; si no, «Editadas»."""
    import session_file as SF
    f = SF.find(folder)
    if f:
        try:
            return SF.read(f)[1]
        except (OSError, ValueError):
            pass
    return os.path.join(folder, "Editadas")


def out_dir(s: dict) -> str:
    return s["out"] or default_out(s["folder"])


def open_target(s: dict) -> str:
    """Lo que hay que abrir en Events (`Shell.open_session_file`): su «.phootflow» si lo tiene, si no la carpeta."""
    import session_file as SF
    return SF.find(s["folder"]) or s["folder"]


def stats(s: dict) -> dict:
    """Lo que dice Events de la sesión. Una carpeta que ya no existe da `exists` False y ceros."""
    st = {"exists": os.path.isdir(s["folder"]), "photos": 0, "analyzed": 0, "kept": 0, "reviewed": 0,
          "exported": 0, "out": out_dir(s)}
    if not st["exists"]:
        return st
    import engine as E
    try:
        st["photos"] = len(E.list_photos(s["folder"]))
    except OSError:
        pass
    work = os.path.join(st["out"], ".phootflow")
    try:
        with open(os.path.join(work, "analisis.json"), encoding="utf-8") as f:
            rows = json.load(f)
        if isinstance(rows, dict):
            st["analyzed"] = len(rows)
    except (OSError, ValueError):
        pass
    try:  # conservar/descartar no va en la caché: sale de la revisión que guarda Events
        with open(os.path.join(work, "revision.json"), encoding="utf-8") as f:
            rows = json.load(f)
        rows = [r for k, r in rows.items() if k != "_meta" and isinstance(r, dict)] if isinstance(rows, dict) else []
        st["kept"] = sum(1 for r in rows if r.get("keep", True))
        st["reviewed"] = sum(1 for r in rows if r.get("reviewed"))
    except (OSError, ValueError):
        pass
    st["exported"] = len(E.exported_names(st["out"]))
    return st


def totals(all_stats: list[dict]) -> dict:
    out = {"sessions": len(all_stats), "missing": 0, "photos": 0, "analyzed": 0, "kept": 0, "reviewed": 0,
           "exported": 0}
    for st in all_stats:
        out["missing"] += not st["exists"]
        for k in ("photos", "analyzed", "kept", "reviewed", "exported"):
            out[k] += st[k]
    return out


# ------------------------------------------------------------------ importar fotos (copia)
def _photo_exts() -> set:
    import engine as E
    return set(E.RAW_EXT) | set(E.IMG_EXT)


def _same(a: str, b: str) -> bool:
    if os.path.getsize(a) != os.path.getsize(b):
        return False
    with open(a, "rb") as fa, open(b, "rb") as fb:
        while True:
            x, y = fa.read(1 << 20), fb.read(1 << 20)
            if x != y:
                return False
            if not x:
                return True


def import_candidates(sources) -> list[str]:
    """Fotos (y sus .xmp) de una lista de archivos y carpetas, con las subcarpetas de una tarjeta (DCIM/…).
    Se saltan las carpetas ocultas y las de PhootFlow (`.phootflow`)."""
    exts = _photo_exts() | set(SIDECARS)
    found = []
    for src in [sources] if isinstance(sources, str) else list(sources):
        if os.path.isfile(src):
            if os.path.splitext(src)[1].lower() in exts:
                found.append(os.path.abspath(src))
            continue
        for root, dirs, files in os.walk(src):
            dirs[:] = sorted(x for x in dirs if not x.startswith("."))
            found += [os.path.join(root, f) for f in sorted(files) if os.path.splitext(f)[1].lower() in exts]
    seen, out = set(), []
    for p in found:
        k = os.path.normcase(os.path.abspath(p))
        if k not in seen:
            seen.add(k)
            out.append(os.path.abspath(p))
    return out


def import_photos(sources, dest: str, progress=None, cancel=lambda: False) -> dict:
    """Copia las fotos de `sources` a `dest` (sin subcarpetas: como las quiere Events). Nunca mueve ni borra nada
    del origen. Lo que ya está idéntico se salta; un nombre ocupado por otra foto entra con «-2», «-3»… (la foto y
    su .xmp con el mismo nombre nuevo). `progress(hechas, total)`.
    Devuelve {copied, skipped, renamed, errors, dest, total}."""
    files = import_candidates(sources)
    import disco
    new = [p for p in files if not os.path.exists(os.path.join(dest, os.path.basename(p)))]
    disco.require(dest, sum(disco._size(p) for p in new), "la copia de las fotos")
    os.makedirs(dest, exist_ok=True)
    dest_key = os.path.normcase(os.path.abspath(dest))
    rep = {"copied": 0, "skipped": 0, "renamed": 0, "errors": [], "dest": dest, "total": len(files)}
    stems: dict = {}   # (carpeta de origen, nombre de origen) -> nombre en el destino: el .xmp sigue a su foto
    order = sorted(files, key=lambda p: os.path.splitext(p)[1].lower() in SIDECARS)  # fotos antes que .xmp
    for i, src in enumerate(order):
        if cancel():
            break
        base, ext = os.path.splitext(os.path.basename(src))
        key = (os.path.normcase(os.path.dirname(src)), base.lower())
        try:
            if os.path.normcase(os.path.dirname(src)) == dest_key:
                rep["skipped"] += 1
                continue
            stem = stems.get(key)
            if stem is None:
                stem, n = base, 2
                while os.path.exists(os.path.join(dest, stem + ext)) and \
                        not _same(src, os.path.join(dest, stem + ext)):
                    stem, n = f"{base}-{n}", n + 1
                stems[key] = stem
            target = os.path.join(dest, stem + ext)
            if os.path.exists(target) and _same(src, target):
                rep["skipped"] += 1
                continue
            if os.path.exists(target):   # un .xmp distinto con el nombre de la foto: no se pisa
                rep["errors"].append(f"{os.path.basename(src)}: ya hay otro archivo con ese nombre")
                continue
            tmp = target + ".part"
            try:
                shutil.copy2(src, tmp)
                os.replace(tmp, target)
            except OSError:
                if os.path.exists(tmp):
                    os.remove(tmp)                     # media foto no se queda; la de la tarjeta, intacta
                raise
            rep["copied"] += 1
            rep["renamed"] += stem != base
        except OSError as e:
            rep["errors"].append(f"{os.path.basename(src)}: {claro(e)}")
        finally:
            if progress:
                progress(i + 1, len(order))
    return rep
