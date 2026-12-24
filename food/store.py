"""Proyectos de COMIDA en disco (sin Qt), con el almacén común de los workspaces.

    %APPDATA%\\PhootFlow\\comida\\proyectos\\<id>\\proyecto.pffood     el proyecto (las fotos, por referencia)
    …\\versiones\\<id>\\ y …\\papelera\\ como en todos los workspaces (`workspaces.project_store`).
"""
from __future__ import annotations

import food.model as FM
from workspaces.project_store import AUTOSAVE, ProjectStore  # noqa: F401


def _summary(d: dict) -> dict:
    return {"photos": len(d["photos"]), "ready": sum(1 for p in d["photos"] if p["state"] == "ready")}


STORE = ProjectStore("comida", FM.EXT, FM.normalize, lambda: FM.new_id("fd"), summary=_summary)
