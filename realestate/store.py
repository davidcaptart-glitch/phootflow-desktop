"""Propiedades de REAL ESTATE STUDIO en disco (sin Qt), con el almacén común de los workspaces.

    %APPDATA%\\PhootFlow\\inmobiliaria\\proyectos\\<id>\\proyecto.pfproperty   la propiedad
    %APPDATA%\\PhootFlow\\inmobiliaria\\proyectos\\<id>\\resultados\\          lo que se genera (HDR, perspectiva…)
    …\\versiones\\<id>\\ y …\\papelera\\ como en todos los workspaces (`workspaces.project_store`).

Los originales nunca están aquí: se enlazan donde estén.
"""
from __future__ import annotations

import os

import realestate.model as RM
from workspaces.project_store import AUTOSAVE, ProjectStore  # noqa: F401

RESULTS = "resultados"


def _summary(d: dict) -> dict:
    return {"type": d["type"], "status": d["status"], "address": d["address"], "agency": d["client"]["agency"],
            "photos": len(RM.items(d, "photo"))}


STORE = ProjectStore("inmobiliaria", RM.EXT, RM.normalize, lambda: RM.new_id("re"), summary=_summary)


def results_dir(cfg: str, pid: str) -> str:
    d = os.path.join(STORE.project_dir(cfg, pid), RESULTS)
    os.makedirs(d, exist_ok=True)
    return d


def unique_path(folder: str, base: str, ext: str) -> str:
    """Ruta libre en `folder` (nunca pisa un archivo: «salon_hdr.tif», «salon_hdr 2.tif»…)."""
    base = "".join(c for c in base if c.isalnum() or c in " -_.").strip() or "resultado"
    p, n = os.path.join(folder, base + ext), 2
    while os.path.exists(p):
        p, n = os.path.join(folder, f"{base} {n}{ext}"), n + 1
    return p


def duplicate(cfg: str, doc: dict, name: str | None = None) -> dict:
    """Copia la propiedad; los resultados que estaban dentro pasan a apuntar a la copia."""
    old_root = os.path.normcase(os.path.abspath(STORE.project_dir(cfg, doc["id"]))) + os.sep
    new = STORE.duplicate(cfg, doc, name)
    dst = STORE.project_dir(cfg, new["id"])
    for rec in new["assets"].values():
        p = os.path.abspath(rec["path"])
        if os.path.normcase(p).startswith(old_root):
            rec["path"] = os.path.join(dst, p[len(old_root):])
    RM.log(new, f"Copia de «{doc['name']}»")
    STORE.save(cfg, new, version=False)
    return new
