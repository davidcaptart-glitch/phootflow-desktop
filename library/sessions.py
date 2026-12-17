"""La ficha de una sesión de Events en LIBRARY (sin Qt).

Decisión de David: en LIBRARY una sesión se ve por **lo editado** (las fotos de `Entrega/Color`, y aparte las de
`Entrega/Blanco y negro`). Las descartadas no salen nunca; los originales conservados solo cuando aún no hay nada
exportado. Tras trabajar la sesión, los RAW pueden quedar solo en `Originales.zip` (Events los archiva): la ficha dice
cuántos hay archivados, cuánto ocupa el ZIP y cuántos faltan en la carpeta, y `restore` los devuelve con
`engine.restore_originals` (con su fecha de antes, sin pisar nada).

Aquí se lee el ZIP solo por su índice (rápido también con 10 000 fotos) y sin importar `engine`: solo `restore` lo
necesita. Las rutas del ZIP son las de `engine.originals_zip` / `_existing_zip`.
"""
from __future__ import annotations

import os
import zipfile

from library import catalog as C

ZIP_NAME = "Originales.zip"
COLOR, BW = "Color", "Blanco y negro"


def zip_candidates(folder: str, out: str) -> list[str]:
    """Dónde puede estar el ZIP de originales: junto a «Editadas» (si la salida está dentro de la carpeta de la
    sesión) o dentro de la salida (versiones anteriores, o salida fuera de la carpeta). Como `engine._existing_zip`."""
    out = out or os.path.join(folder, "Editadas")
    paths = []
    if folder:
        a, b = os.path.normcase(os.path.abspath(out)), os.path.normcase(os.path.abspath(folder))
        if a.startswith(b.rstrip("\\/") + os.sep):
            paths.append(os.path.join(folder, ZIP_NAME))
    paths.append(os.path.join(out, ZIP_NAME))
    return paths


def archive_info(folder: str, out: str = "") -> dict:
    """{zip, count, size, missing, in_folder}: originales archivados en el ZIP, tamaño del ZIP en bytes, cuántos ya no
    están en la carpeta (ni en Descartadas) y cuántos siguen en ella. Sin ZIP: count 0 y zip ''."""
    info = {"zip": "", "count": 0, "size": 0, "missing": 0, "in_folder": 0}
    for p in zip_candidates(folder, out):
        if not os.path.isfile(p):
            continue
        try:
            with zipfile.ZipFile(p) as z:
                names = [n for n in z.namelist() if not n.endswith("/")]
        except (OSError, zipfile.BadZipFile):
            continue
        missing = sum(1 for n in names if not os.path.exists(os.path.join(folder, n))
                      and not os.path.exists(os.path.join(folder, "Descartadas", n)))
        info.update(zip=p, count=len(names), size=os.path.getsize(p), missing=missing,
                    in_folder=len(names) - missing)
        break
    return info


def size_text(n: int) -> str:
    for unit, k in (("GB", 1 << 30), ("MB", 1 << 20), ("KB", 1 << 10)):
        if n >= k:
            v = n / k
            return f"{v:.1f} {unit}".replace(".", ",") if v < 10 else f"{v:.0f} {unit}"
    return f"{n} B"


def archive_text(info: dict) -> str:
    """«Originales archivados (1.240, 31 GB)» y lo que falta en la carpeta."""
    if not info.get("count"):
        return "Sin originales archivados"
    n = f"{info['count']:,}".replace(",", ".")
    t = f"Originales archivados ({n}, {size_text(info['size'])})"
    if info["missing"]:
        m = f"{info['missing']:,}".replace(",", ".")
        t += f" · {m} solo en el ZIP" if info["in_folder"] else " · solo en el ZIP"
    else:
        t += " · también en la carpeta"
    return t


def sheet(cat: C.Catalog, ref: str) -> dict:
    """Lo que enseña la ficha: {edited, bw, originals, discarded, main, folder, out, archive}. `main` = lo que va
    delante: editadas en color, si no las de B/N, si no los originales conservados (sesión aún sin exportar)."""
    e = cat.entity(ref) or {}
    data = e.get("data") or {}
    folder, out = data.get("folder", ""), data.get("out", "")
    ids = cat.assets_of(ref, deep=False, predicates=("belongs_to",))
    edited, bw, originals, discarded = [], [], [], 0
    for a in cat.briefs(ids, meta={"delivery": "$.delivery", "events": "$.events", "kept": "$.events.kept"}):
        meta = a["meta"]
        d = meta.get("delivery")
        if d == COLOR:
            edited.append(a)
        elif d == BW:
            bw.append(a)
        elif meta.get("events") is not None:
            if meta.get("kept") in (None, 1, True):
                originals.append(a)
            else:
                discarded += 1
    for rows in (edited, bw, originals):
        rows.sort(key=lambda a: a["name"].lower())
    main = "edited" if edited else "bw" if bw else "originals"
    return {"edited": edited, "bw": bw, "originals": originals, "discarded": discarded, "main": main,
            "folder": folder, "out": out, "archive": archive_info(folder, out) if folder else archive_info("", "")}


def restore(folder: str, out: str, progress=None) -> int:
    """Devuelve a la carpeta los originales que solo están en el ZIP (`engine.restore_originals`). Nunca pisa."""
    import engine as E                         # pesado: solo al recuperar
    return E.restore_originals(folder, out or os.path.join(folder, "Editadas"), progress)
