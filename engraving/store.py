"""Trabajos de ENGRAVING STUDIO en disco (sin Qt), con el almacén común de los workspaces.

    %APPDATA%\\PhootFlow\\engraving\\proyectos\\<id>\\proyecto.pfengrave   el trabajo
    %APPDATA%\\PhootFlow\\engraving\\proyectos\\<id>\\diseno\\             su documento de Vector (.pfvector)
    %APPDATA%\\PhootFlow\\engraving\\proyectos\\<id>\\recursos\\           copias de las imágenes importadas
    %APPDATA%\\PhootFlow\\engraving\\versiones\\<id>\\                     versiones del trabajo
    %APPDATA%\\PhootFlow\\engraving\\papelera\\<id>-<fecha>\\             trabajos eliminados (se recuperan)
    %APPDATA%\\PhootFlow\\engraving\\plantillas\\*.json                   plantillas de producto propias

Guardar, autoguardar, recuperar, versiones, duplicar y papelera: `workspaces.project_store.ProjectStore`. Al
duplicar se copia la carpeta y el diseño enlazado pasa a apuntar a la copia.
"""
from __future__ import annotations

import os

from engraving import model as EM
from workspaces.project_store import AUTOSAVE, ProjectStore  # noqa: F401  (AUTOSAVE: lo usan las pruebas)


def _summary(d: dict) -> dict:
    return {"product": d["product"]["name"], "has_design": bool(d.get("design"))}


STORE = ProjectStore("engraving", EM.EXT, EM.normalize, lambda: EM.new_id("ep"), summary=_summary)

project_dir = STORE.project_dir
path_of = STORE.path_of
read = STORE.read
save = STORE.save
autosave = STORE.autosave
recovery = STORE.recovery
discard_recovery = STORE.discard_recovery
load = STORE.load
list_projects = STORE.list_projects


def duplicate(cfg_dir: str, doc: dict, name: str | None = None) -> dict:
    """Copia el trabajo con su carpeta; el diseño y lo importado de dentro pasan a apuntar a la copia."""
    new = STORE.duplicate(cfg_dir, doc, name)
    old_root = os.path.normcase(os.path.abspath(STORE.project_dir(cfg_dir, doc["id"]))) + os.sep
    dst = STORE.project_dir(cfg_dir, new["id"])
    moved = False
    for rec in new["assets"].values():
        p = os.path.abspath(rec["path"])
        if os.path.normcase(p).startswith(old_root):
            rec["path"] = os.path.join(dst, p[len(old_root):])
            moved = True
    if moved and new.get("design"):
        # el id de la ficha depende de la ruta: se vuelve a enlazar el diseño copiado
        path = new["assets"].pop(new["design"])["path"]
        new["design"] = None
        EM.set_design_file(new, path)
        _relink_images(new, old_root, dst)
        STORE.save(cfg_dir, new, version=False)
    return new


def _relink_images(doc: dict, old_root: str, new_root: str) -> None:
    """Las imágenes del diseño copiado que apuntaban a `recursos/` del original pasan a las de la copia."""
    vd = EM.load_design(doc)
    changed = False
    for n in _walk(vd["root"]):
        key = {"image": "href", "raster": "src"}.get(n.get("type"))
        h = n.get(key) if key else None
        if h and os.path.normcase(os.path.abspath(h)).startswith(old_root):
            n[key] = os.path.join(new_root, os.path.abspath(h)[len(old_root):])
            changed = True
    if changed:
        EM.save_design(doc, vd)


def _walk(n):
    yield n
    if isinstance(n.get("mask"), dict):
        yield n["mask"]
    for c in n.get("children", ()):
        yield from _walk(c)


delete = STORE.delete
deleted_projects = STORE.deleted_projects
restore_deleted = STORE.restore_deleted
snapshot = STORE.snapshot
versions = STORE.versions
restore_version = STORE.restore_version
