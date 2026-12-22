"""Sesiones de Events que cambian de sitio (sin Qt).

Una sesión se reconoce por su **contenido**, no por su carpeta: la huella sale de las fotos de su `analisis.json`
(nombre, firma del archivo —tamaño y fecha, que no cambian al mover— y hora de la toma). LIBRARY apunta la huella de cada sesión que lee (`biblioteca\\sesiones_huellas.json`).
Cuando una sesión conocida deja de estar en su sitio y aparece otra con la misma huella:

- la original **sigue** en su sitio → es una **copia**: dos sesiones, no se pasa nada;
- la original no está, su disco sí, y solo hay una candidata → se ha **movido**: lo hecho a mano (relaciones de la
  sesión y de sus fotos, etiquetas, estado, permisos) pasa a la nueva, en un paso que queda apuntado;
- su disco no está conectado (puede volver) o hay varias candidatas → **se propone** y decide la persona
  (`proposals`, `accept`, `reject`).

Nunca se borra nada: las fichas de la carpeta vieja se quedan (como «falta») y lo que no se ha podido pasar sigue
en ellas, por si la carpeta vuelve.
"""
from __future__ import annotations

import hashlib
import json
import os
import time

from library import catalog as C

FILE = "sesiones_huellas.json"
MIN_PHOTOS = 3                          # con menos fotos, una huella igual no dice nada
MOVED_LOG = 200
DEFAULT_PERMS = {"visibility": "private"}      # lo que tiene una ficha recién hecha: no es nada hecho a mano


def _path(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "biblioteca", FILE)


def load(cfg_dir: str) -> dict:
    try:
        with open(_path(cfg_dir), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {}
    d = d if isinstance(d, dict) else {}
    for k, empty in (("known", {}), ("moved", []), ("proposals", []), ("rejected", [])):
        if not isinstance(d.get(k), type(empty)):
            d[k] = empty
    return d


def save(cfg_dir: str, d: dict) -> None:
    p = _path(cfg_dir)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    d["moved"] = d["moved"][-MOVED_LOG:]
    tmp = p + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, p)


def fingerprint(folder: str) -> tuple[str, int] | None:
    """(huella, nº de fotos) de una sesión por su análisis, o None si no tiene."""
    from library import modules as M
    p = os.path.join(M.session_out(folder), ".phootflow", "analisis.json")
    try:
        with open(p, encoding="utf-8") as f:
            rows = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(rows, dict) or not rows:
        return None
    lines = []                                   # nombre + firma (tamaño y fecha del archivo) + hora de la toma:
    for k in sorted(rows):                       # dos bodas con la misma cámara repiten nombres, no esto
        r = rows[k] if isinstance(rows[k], dict) else {}
        d = r.get("data") if isinstance(r.get("data"), dict) else {}
        lines.append(f"{k}|{r.get('sig', '')}|{d.get('when', '')}")
    return hashlib.sha1("\n".join(lines).encode("utf-8")).hexdigest(), len(lines)


def _sig(folder: str) -> list:
    from library import modules as M
    p = os.path.join(M.session_out(folder), ".phootflow", "analisis.json")
    try:
        st = os.stat(p)
        return [st.st_size, int(st.st_mtime)]
    except OSError:
        return []


def _drive_there(folder: str) -> bool:
    """¿Está el disco (o la carpeta de red) de esa ruta? Si no, la carpeta puede volver al conectarlo."""
    drive, rest = os.path.splitdrive(os.path.abspath(folder))
    root = drive + os.sep if drive else os.sep
    if drive.startswith("\\\\"):                 # \\servidor\recurso
        root = drive + os.sep
    return os.path.exists(root)


# ------------------------------------------------------------------ pasar lo hecho a mano
def migrate(cat, old_folder: str, new_folder: str, by: str = "") -> dict:
    """Pasa lo hecho a mano de la sesión de `old_folder` a la de `new_folder`. No borra nada."""
    from library import adapters as A
    old_ref, new_ref = A.session_ref(old_folder), A.session_ref(new_folder)
    on, nn = C.norm_path(old_folder), C.norm_path(new_folder)
    moved_rel = moved_assets = 0
    with cat._tx() as db:
        rows = db.execute("select id, subject, object from relation where subject=? or object=?",
                          (old_ref, old_ref)).fetchall()
        for rid, s, o in rows:
            moved_rel += _move_rel(db, rid, new_ref if s == old_ref else s, new_ref if o == old_ref else o)
        like = on.rstrip("\\/") + os.sep + "%"
        olds = db.execute("select id, path, npath, tags, status, perms, description, owner from asset "
                          "where npath like ?", (like,)).fetchall()
    refs = {C.asset_ref(r[0]): r for r in olds}
    rels: dict[str, list] = {}
    keys = list(refs)
    with cat._tx() as db:                        # las relaciones de todas sus fotos, por lotes (no una consulta por foto)
        for i in range(0, len(keys), 400):
            chunk = keys[i:i + 400]
            q = ",".join("?" * len(chunk))
            for rid, s_, o_ in db.execute(f"select id, subject, object from relation where source != 'workspace' "
                                          f"and (subject in ({q}) or object in ({q}))", chunk + chunk).fetchall():
                rels.setdefault(s_ if s_ in refs else o_, []).append((rid, s_, o_))
    for o_ref, (aid, path, npath, tags, status, perms, desc, owner) in refs.items():
        manual = (tags not in ("[]", "") or status != "active" or desc or owner
                  or json.loads(perms or "{}") not in ({}, DEFAULT_PERMS))
        rows = rels.get(o_ref, [])
        if not rows and not manual:
            continue
        new_path = os.path.join(new_folder, os.path.relpath(path, old_folder))
        if not os.path.exists(new_path):
            continue
        nid = C.asset_id(new_path)
        n_ref = C.asset_ref(nid)
        if not cat.asset(nid):
            try:
                cat.add_asset(new_path, fetch=False, by=by)
            except (OSError, C.CatalogError):
                continue
        with cat._tx() as db:
            for rid, s_, o_ in rows:
                moved_rel += _move_rel(db, rid, n_ref if s_ == o_ref else s_, n_ref if o_ == o_ref else o_)
        if manual:
            fields = {"perms": json.loads(perms or "{}"), "tags": json.loads(tags or "[]")}
            if status != "active":
                fields["status"] = status
            if desc:
                fields["description"] = desc
            if owner:
                fields["owner"] = owner
            cat.update_asset(nid, by=by, source="import", **fields)
        moved_assets += 1
    with cat._tx() as db:
        db.execute("insert into history (ref, action, detail, by, at) values (?,?,?,?,?)",
                   (new_ref, "moved", json.dumps({"from": old_folder, "to": new_folder}, ensure_ascii=False),
                    by, time.time()))
    return {"relations": moved_rel, "assets": moved_assets, "from": old_ref, "to": new_ref}


def _move_rel(db, rid: str, s: str, o: str) -> int:
    """Una relación a su nueva punta; si ya existía igual, la vieja se queda donde estaba (no se borra)."""
    try:
        db.execute("update relation set subject=?, object=? where id=?", (s, o, rid))
        return 1
    except Exception:                            # noqa: BLE001 — unique: ya está; la vieja se queda
        return 0


# ------------------------------------------------------------------ reconocer
def reconcile(cat, cfg_dir: str, folders: list[str], by: str = "") -> dict:
    """Mira las sesiones que lee LIBRARY (`folders`, las que existen) contra las que conocía. Pasa lo de las movidas,
    propone lo dudoso y apunta las huellas. {moved: [...], proposed: n}."""
    from library import modules as M
    d = load(cfg_dir)
    known, changed = d["known"], False
    present = {C.norm_path(f): f for f in folders}
    before = set(known)
    for n, f in present.items():                 # huellas de lo que está (solo se recalculan si cambió el análisis)
        k = known.get(n)
        sig = _sig(f)
        if k and k.get("sig") == sig:
            continue
        fp = fingerprint(f)
        if fp:
            known[n] = {"folder": f, "fp": fp[0], "n": fp[1], "sig": sig, "seen": time.time()}
            changed = True
    lost = {n: k for n, k in known.items() if n not in present and not os.path.isdir(k["folder"])}
    out = {"moved": [], "proposed": 0}
    rejected = {(p["old"], p["new"]) for p in d["rejected"]}
    pending = {(p["old"], p["new"]) for p in d["proposals"]}
    for n, k in list(lost.items()):
        if k.get("n", 0) < MIN_PHOTOS:
            continue
        same = [m for m in present if known.get(m, {}).get("fp") == k["fp"]]
        new = [present[m] for m in same if m not in before]          # aparecida ahora
        old = [present[m] for m in same if m in before]              # ya era otra sesión (¿copia anterior?)
        cands = new + old
        if not cands:
            continue
        if len(new) == 1 and not old and _drive_there(k["folder"]):
            r = migrate(cat, k["folder"], cands[0], by)
            d["moved"].append({"old": k["folder"], "new": cands[0], "at": time.time(), "how": "auto", **r})
            M.remove_session(cfg_dir, k["folder"])
            M.add_session(cfg_dir, cands[0])
            del known[n]
            out["moved"].append(r)
            changed = True
            continue
        why = ("El disco de la carpeta original no está conectado: puede ser una copia." if not _drive_there(k["folder"])
               else "Hay varias carpetas con las mismas fotos." if len(cands) > 1
               else "Esa carpeta ya era otra sesión: puede ser una copia que se ha quedado sola.")
        for f in cands:
            if (k["folder"], f) in rejected or (k["folder"], f) in pending:
                continue
            d["proposals"].append({"id": hashlib.sha1(f"{k['folder']}|{f}".encode()).hexdigest()[:12],
                                   "old": k["folder"], "new": f, "photos": k["n"], "why": why, "at": time.time()})
            out["proposed"] += 1
            changed = True
    # una propuesta deja de tener sentido si la carpeta original ha vuelto (era una copia)
    keep = [p for p in d["proposals"] if not os.path.isdir(p["old"]) and os.path.isdir(p["new"])]
    if len(keep) != len(d["proposals"]):
        d["proposals"], changed = keep, True
    if changed:
        save(cfg_dir, d)
    return out


def proposals(cfg_dir: str) -> list[dict]:
    return list(load(cfg_dir)["proposals"])


def accept(cat, cfg_dir: str, pid: str, by: str = "") -> dict:
    """La persona dice que sí: es la misma sesión movida."""
    from library import modules as M
    d = load(cfg_dir)
    p = next((x for x in d["proposals"] if x["id"] == pid), None)
    if p is None:
        raise KeyError(pid)
    r = migrate(cat, p["old"], p["new"], by)
    d["moved"].append({"old": p["old"], "new": p["new"], "at": time.time(), "how": "manual", **r})
    d["proposals"] = [x for x in d["proposals"] if x["old"] != p["old"]]
    d["known"].pop(C.norm_path(p["old"]), None)
    M.remove_session(cfg_dir, p["old"])
    M.add_session(cfg_dir, p["new"])
    save(cfg_dir, d)
    return r


def reject(cfg_dir: str, pid: str) -> None:
    """La persona dice que no (son dos sesiones distintas): no se vuelve a proponer."""
    d = load(cfg_dir)
    p = next((x for x in d["proposals"] if x["id"] == pid), None)
    if p is None:
        return
    d["proposals"] = [x for x in d["proposals"] if x["id"] != pid]
    d["rejected"].append({"old": p["old"], "new": p["new"], "at": time.time()})
    save(cfg_dir, d)
