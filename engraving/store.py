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
import shutil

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


def _within(path: str, folder: str) -> bool:
    return os.path.normcase(os.path.abspath(path)).startswith(os.path.normcase(os.path.abspath(folder)) + os.sep)


def _tail(path: str, name: str) -> str | None:
    """Lo que va detrás de la última carpeta `name` de la ruta («…/recursos/raster/x» → «raster/x»)."""
    parts = os.path.normpath(path).split(os.sep)
    low = [x.lower() for x in parts]
    if name not in low[:-1]:
        return None
    return os.sep.join(parts[len(low) - 1 - low[::-1].index(name) + 1:])


def rehome(cfg_dir: str, doc: dict) -> bool:
    """La carpeta de trabajo está en otro sitio que cuando se guardó (se movió, se copió o viene de otro equipo): el dibujo y las
    fotos que el trabajo tiene dentro de la suya son esos, no los de la ruta apuntada. True si ha cambiado algo."""
    root, changed = STORE.project_dir(cfg_dir, doc["id"]), False
    p = EM.design_path(doc)
    if p and not _within(p, root):
        mine = os.path.join(root, EM.DESIGN_DIR, os.path.basename(p))
        inside = os.path.basename(os.path.dirname(p)).lower() == EM.DESIGN_DIR
        if (inside or not os.path.isfile(p)) and os.path.isfile(mine):
            EM.set_design_file(doc, mine)
            doc.pop("design_outside", None)
            changed = True
    p = EM.design_path(doc)
    if not p or not _within(p, root) or not os.path.isfile(p):
        return changed
    try:
        vd = EM.load_design(doc)
    except (OSError, ValueError, KeyError):
        return changed
    moved = False
    for n in _walk(vd["root"]):
        key = {"image": "href", "raster": "src"}.get(n.get("type"))
        h = n.get(key) if key else None
        if not h or not os.path.isabs(str(h)) or _within(h, root):
            continue
        t = _tail(h, EM.ASSETS_DIR)
        if t and os.path.exists(os.path.join(root, EM.ASSETS_DIR, t)):
            n[key], moved = os.path.join(root, EM.ASSETS_DIR, t), True
    if moved:
        EM.save_design(doc, vd)
    return changed or moved


def import_file(cfg_dir: str, path: str) -> dict:
    """Un trabajo de fuera entra en la biblioteca con lo que lleva al lado: su dibujo y sus fotos."""
    src = os.path.dirname(os.path.abspath(path))
    doc = STORE.import_file(cfg_dir, path)
    root = STORE.project_dir(cfg_dir, doc["id"])
    if os.path.normcase(root) != os.path.normcase(src):
        for d in (EM.DESIGN_DIR, EM.ASSETS_DIR):
            if os.path.isdir(os.path.join(src, d)):
                shutil.copytree(os.path.join(src, d), os.path.join(root, d), dirs_exist_ok=True)
        if rehome(cfg_dir, doc):
            STORE.save(cfg_dir, doc, version=False)
    return doc


def repair(cfg_dir: str, pid: str) -> dict:
    """La última versión buena de un trabajo dañado. Si es de antes de tener dibujo, se enlaza el que hay en su carpeta."""
    doc = STORE.repair(cfg_dir, pid)
    d = os.path.join(STORE.project_dir(cfg_dir, pid), EM.DESIGN_DIR)
    found = [os.path.join(d, n) for n in os.listdir(d) if n.lower().endswith(".pfvector")] if os.path.isdir(d) else []
    if not doc.get("design") and found:
        EM.set_design_file(doc, max(found, key=os.path.getmtime))
        STORE.save(cfg_dir, doc, version=False)
    return doc


def duplicate(cfg_dir: str, doc: dict, name: str | None = None) -> dict:
    """Copia el trabajo con su carpeta; el diseño y lo importado de dentro pasan a apuntar a la copia."""
    new = STORE.duplicate(cfg_dir, doc, name, clean=lambda d: d.update(exports=[]))     # lo exportado es del otro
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
