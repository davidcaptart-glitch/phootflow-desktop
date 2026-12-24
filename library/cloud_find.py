"""«Buscarlos…» (lámina LibraryNube · 1): los archivos que no aparecen ni en este equipo ni en la nube, buscados en
la carpeta que elige el usuario. Sin Qt; lee el disco: llámalo en un hilo.

Se reconocen por **nombre, tamaño y fecha** (la fecha con 2 s de margen, lo que redondean las memorias FAT), así que
valen también los que el registro de STORAGE no conoce. Nunca se aplica solo: `propose` devuelve propuestas y la
persona confirma cada una (`accept`). Si hay dos candidatos iguales no se propone ninguno (dice cuáles).

Aceptar = la ficha de LIBRARY pasa a la ruta nueva con lo hecho a mano (relaciones, etiquetas, estado, permisos,
descripción); la ficha vieja, de un archivo que ya no está, se quita. El archivo no se toca. Si el registro de
STORAGE lo conocía, se le dice dónde está ahora (lo reconoce por su contenido).
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field

from library import catalog as C

DATE_SLACK = 2.0
MAX_FILES = 400_000


@dataclass
class Proposal:
    aid: str
    name: str
    old: str
    new: str | None
    size: int
    why: str
    others: list = field(default_factory=list)      # con dos o más candidatos, cuáles (y no se propone)


def _index(folder: str, names: set[str], cancel=None) -> dict[str, list[tuple[str, int, float]]]:
    out: dict[str, list] = {}
    n = 0
    for d, dirs, files in os.walk(folder):
        dirs[:] = [x for x in dirs if not x.startswith(".")]
        for f in files:
            n += 1
            if n > MAX_FILES or (cancel and cancel()):
                return out
            k = f.lower()
            if k in names:
                p = os.path.join(d, f)
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                out.setdefault(k, []).append((p, int(st.st_size), st.st_mtime))
    return out


def propose(cat: C.Catalog, aids, folder: str, cancel=None) -> list[Proposal]:
    """Una propuesta por cada ficha que falta (`aids`): dónde está ahora, o por qué no se propone nada."""
    assets = [a for a in (cat.asset(x) for x in aids) if a and a.get("path")]
    names = {os.path.basename(a["path"]).lower() for a in assets}
    idx = _index(folder, names, cancel)
    out = []
    for a in assets:
        name = os.path.basename(a["path"])
        cands = idx.get(name.lower(), [])
        size, mtime = a.get("size", -1), a.get("mtime", 0.0)
        same = [p for p, s, m in cands if s == size and (not mtime or abs(m - mtime) <= DATE_SLACK)
                and os.path.normcase(p) != os.path.normcase(a["path"])]
        if len(same) == 1:
            out.append(Proposal(a["id"], name, a["path"], same[0], size, "Mismo nombre, tamaño y fecha"))
        elif len(same) > 1:
            out.append(Proposal(a["id"], name, a["path"], None, size,
                                f"Hay {len(same)} iguales: no se elige ninguno", same))
        elif cands:
            out.append(Proposal(a["id"], name, a["path"], None, size,
                                "Hay uno con ese nombre, pero de otro tamaño o fecha"))
        else:
            out.append(Proposal(a["id"], name, a["path"], None, size, "No está en esa carpeta"))
    return out


def accept(cat: C.Catalog, p: Proposal, by: str = "", registry=None) -> str:
    """La ficha pasa a `p.new` con lo hecho a mano. Devuelve el id nuevo."""
    if not p.new or not os.path.isfile(p.new):
        raise C.CatalogError("Ese archivo ya no está donde se encontró.")
    old = cat.asset(p.aid)
    if not old:
        raise C.CatalogError("Esa ficha ya no está en Library.")
    from library import moves as MV
    nid = C.asset_id(p.new)
    if not cat.asset(nid):
        cat.add_asset(p.new, type=old["type"], fetch=False, by=by)
    o_ref, n_ref = C.asset_ref(p.aid), C.asset_ref(nid)
    with cat._tx() as db:
        for rid, s, o in db.execute("select id, subject, object from relation where subject=? or object=?",
                                    (o_ref, o_ref)).fetchall():
            MV._move_rel(db, rid, n_ref if s == o_ref else s, n_ref if o == o_ref else o)
    fields = {"perms": old.get("perms") or {}, "tags": old.get("tags") or []}
    for k in ("description", "owner", "org"):
        if old.get(k):
            fields[k] = old[k]
    if old.get("status") and old["status"] != "active":
        fields["status"] = old["status"]
    cat.update_asset(nid, by=by, source="import", **fields)
    cat.remove_asset(p.aid, by=by)                 # la ficha de un archivo que ya no está; el archivo, nunca
    with cat._tx() as db:
        db.execute("insert into history (ref, action, detail, by, at) values (?,?,?,?,?)",
                   (n_ref, "found", json.dumps({"from": p.old, "to": p.new}, ensure_ascii=False), by, time.time()))
    if registry is not None:
        try:
            registry.register(p.new)               # el registro lo reconoce por su contenido: mismo archivo
        except Exception:                          # noqa: BLE001 — Library ya está al día
            pass
    return nid
