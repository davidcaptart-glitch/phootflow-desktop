"""Entrega de Events por Google Drive (C2, sin Qt).

Hace lo mismo que hacía `Worker.upload` (app.py) con Drive: carpeta de la sesión, «Editadas» con su árbol, el ZIP
de originales si se pidió y el enlace de la carpeta «Editadas». Además anota el enlace en COLLABORATION
(`collab.transport.drive`), con su caducidad, y qué archivo de Drive es cada foto (`drive_inbox.record_files`), para
que los comentarios del cliente lleguen a la bandeja con su foto.

La entrega es la **final** al cliente: se suben los JPG de Entrega tal cual, nunca con marca de agua ni reducidos
(perfil `delivery`). Si anotar el enlace falla, la entrega no falla.
"""
from __future__ import annotations

import os

from collab.transport import drive as LD

PROFILE = "delivery"


def publish_session(drive, session: str, out: str, tree, zip_path=None, originals: bool = False,
                    progress=None, folder_link: str = "", cfg_dir: str | None = None) -> str:
    """`tree` = [(carpeta, archivo)] bajo `out`; `progress(a, b, texto)`. Devuelve el enlace de «Editadas»."""
    import drive as gdrive
    emit = progress or (lambda *a: None)
    tree = list(tree)
    root = drive.ensure_folder(session, gdrive.folder_id_from(folder_link))
    edited = drive.ensure_folder("Editadas", root)
    cache = {".": edited}
    uploaded = []
    for j, (r, f) in enumerate(tree):
        rel, parent = os.path.relpath(r, out), edited
        acc = ""
        for part in rel.split(os.sep):
            acc = os.path.join(acc, part)
            if acc not in cache:
                cache[acc] = drive.ensure_folder(part, parent)
            parent = cache[acc]
        emit(j, len(tree), f"Subiendo a Drive {f} ({j + 1}/{len(tree)})")
        uploaded.append((drive.upload(os.path.join(r, f), parent), os.path.join(r, f)))
    if zip_path and originals:
        orig = drive.ensure_folder("Originales", root)
        drive.upload(zip_path, orig, lambda a, b: emit(
            int(a / 2 ** 20), int(b / 2 ** 20), "Subiendo originales comprimidos a Drive (MB)…"))
    link = drive.share_link(edited)
    try:
        links = LD.Links.for_cfg(cfg_dir or getattr(drive, "cfg", None))
        try:
            rec = links.record("events", os.path.normcase(os.path.abspath(out)), "delivery", session, edited, link,
                               "reader", PROFILE)
            from collab.transport import drive_inbox as DI
            DI.record_files(links.st, rec["id"], [(fid, p) for fid, p in uploaded if fid])   # qué foto es cada una
        finally:
            links.close()
    except Exception:  # noqa: BLE001 - el registro nunca tumba una entrega
        pass
    return link
