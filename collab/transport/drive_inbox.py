"""COLLABORATION C3b: recoger de Google Drive lo que escribió el cliente y dejarlo en la bandeja (sin Qt).

Solo lee y propone (`collab.inbox.Inbox.propose`): nunca aplica nada (D-20). Cada comentario y cada respuesta de
otros (las tuyas no) entra una sola vez, por sus ids de Drive; volver a recoger no duplica nada.

- **Entregas de Events** (enlaces `drive_link` de origen «events»): `publish_session` anota qué archivo de Drive es
  cada foto (`drive_file`, con la huella MD5 de lo subido, la misma que da Drive). Las entregas subidas antes de C3
  se reconocen recorriendo la carpeta de Drive y casando la ruta con la carpeta de salida de la sesión.
- **Galerías y revisiones de Flow**: Flow ya sincroniza los comentarios en el documento (`flow_share.sync`);
  `from_flow` los pasa a la bandeja. En una galería la foto es la de origen del elemento; en una revisión (páginas)
  no hay foto de este equipo: se puede leer y descartar, no aplicar (eso es la revisión de C4).
"""
from __future__ import annotations

import os
import time

from collab import inbox as IB
from collab.store import Store
from collab.transport import drive as LD

_DDL = """
create table if not exists drive_file (
    file_id text primary key, link_id text not null, path text not null, md5 text not null default '',
    uploaded real not null);
create index if not exists drive_file_link on drive_file (link_id);
"""


def _ready(store: Store) -> None:
    with store._lock:
        store._db.executescript(_DDL)


def record_files(store: Store, link_id: str, pairs) -> int:
    """Anota [(file_id, ruta local)] subidos con un enlace (sustituye lo que hubiera de ese archivo)."""
    _ready(store)
    now, n = time.time(), 0
    with store.tx() as db:
        for fid, path in pairs:
            db.execute("insert into drive_file (file_id, link_id, path, md5, uploaded) values (?,?,?,?,?) "
                       "on conflict (file_id) do update set link_id = excluded.link_id, path = excluded.path, "
                       "md5 = excluded.md5, uploaded = excluded.uploaded",
                       (fid, link_id, os.path.abspath(path), IB.file_version(path), now))
            n += 1
    return n


def files_of(store: Store, link_id: str) -> list[dict]:
    _ready(store)
    return store.q("select * from drive_file where link_id = ? order by path", (link_id,))


def _walk(drive, folder: str, rel: str = ""):
    """(file_id, ruta relativa, md5) de todo lo que hay bajo una carpeta de Drive."""
    for f in drive.children(folder):
        r = os.path.join(rel, f["name"]) if rel else f["name"]
        if f.get("mimeType") == "application/vnd.google-apps.folder" or f.get("folder"):
            yield from _walk(drive, f["id"], r)
        else:
            yield f["id"], r, f.get("md5Checksum", "")


def _propose_comments(box: IB.Inbox, drive_comments, origin: str, link_id: str, file_id: str, path: str,
                      version: str | None) -> int:
    n = 0
    for c in drive_comments:
        if c.get("deleted"):
            continue
        author = c.get("author") or {}
        if not author.get("me") and box.propose(
                origin, file_id, c["id"], c.get("content", ""), link_id=link_id, path=path,
                author=author.get("displayName", ""), at=c.get("createdTime", ""), version=version):
            n += 1
        for r in c.get("replies", []):
            ra = r.get("author") or {}
            if r.get("deleted") or ra.get("me") or not r.get("id") or not (r.get("content") or "").strip():
                continue                       # las tuyas no; «resolver» sin texto tampoco
            if box.propose(origin, file_id, c["id"], r.get("content", ""), reply_id=r["id"], link_id=link_id,
                           path=path, author=ra.get("displayName", ""), at=r.get("createdTime", ""),
                           version=version):
                n += 1
    return n


def from_events(drive, box: IB.Inbox, link: dict) -> int:
    """Una entrega de Events: los comentarios de cada foto subida. Devuelve cuántas propuestas nuevas."""
    files = files_of(box.st, link["id"])
    if files:
        rows = [(f["file_id"], f["path"], f["md5"] or None) for f in files]
    else:                                   # subida antes de C3: por la ruta bajo la carpeta de salida
        rows = []
        for fid, rel, md5 in _walk(drive, link["folder_id"]):
            local = os.path.join(link["origin_ref"], rel)
            rows.append((fid, os.path.realpath(local) if os.path.exists(local) else "", md5 or None))  # con sus mayúsculas
        record_files(box.st, link["id"], [(fid, p) for fid, p, _ in rows if p])
    n = 0
    for fid, path, md5 in rows:
        n += _propose_comments(box, drive.comments(fid), "events", link["id"], fid, path, md5)
    return n


def from_flow(box: IB.Inbox, doc: dict) -> int:
    """Lo ya sincronizado por Flow (`flow_share.sync`) en las comparticiones de un documento: a la bandeja."""
    import flow_share as FS
    n = 0
    for s in FS.shares(doc):
        by_file = {it.get("file_id"): it for it in s.get("items", []) if it.get("file_id")}
        for fid, cs in (s.get("comments") or {}).items():
            it = by_file.get(fid, {})
            path = it.get("src") or ""
            raw = [{"id": c["id"], "content": c.get("text", ""), "createdTime": c.get("time", ""),
                    "author": {"displayName": c.get("author", "")},
                    "replies": [{"id": r.get("id", ""), "content": r.get("text", ""), "createdTime": r.get("time", ""),
                                 "author": {"displayName": r.get("author", ""), "me": r.get("me", False)}}
                                for r in c.get("replies", [])]} for c in cs]
            n += _propose_comments(box, raw, "flow", s["id"], fid, path, None if path else "")
            if not path and it.get("name"):
                with box.st.tx() as db:            # sin foto: que al menos se vea qué página o elemento era
                    db.execute("update inbox_item set title = ? where file_id = ? and title = ''", (it["name"], fid))
    return n


def collect(drive, cfg_dir: str | None = None, flow_docs=(), now: float | None = None) -> dict:
    """Recoge todo: entregas de Events con el enlace vivo y los documentos de Flow dados (ya sincronizados).
    Devuelve {new, links, errors}; un enlace que falla no para los demás."""
    links = LD.Links.for_cfg(cfg_dir)
    box = IB.Inbox(links.st)
    out = {"new": 0, "links": 0, "errors": []}
    try:
        for ln in links.all(active_only=True):
            if ln["origin"] != "events" or not ln.get("folder_id"):
                continue
            try:
                out["new"] += from_events(drive, box, ln)
                out["links"] += 1
            except Exception as e:  # noqa: BLE001 - Drive puede fallar en uno y seguir con los demás
                out["errors"].append(f"{ln.get('title') or ln['id']}: {e}")
        for doc in flow_docs:
            try:
                out["new"] += from_flow(box, doc)
            except Exception as e:  # noqa: BLE001
                out["errors"].append(f"{doc.get('name', 'Flow')}: {e}")
        with links.st.tx() as db:
            links.st.log(db, "inbox.collect", "", "owner", "", f"{out['new']} nuevas · {out['links']} entregas")
    finally:
        links.close()
    return out
