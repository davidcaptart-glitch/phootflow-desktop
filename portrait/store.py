"""Proyectos de PORTRAIT STUDIO en disco (sin Qt), con el almacén común de los workspaces.

    %APPDATA%\\PhootFlow\\portrait\\proyectos\\<id>\\proyecto.pfportrait   el proyecto
    %APPDATA%\\PhootFlow\\portrait\\versiones\\<id>\\                       versiones
    %APPDATA%\\PhootFlow\\portrait\\papelera\\<id>-<fecha>\\                proyectos eliminados (se pueden recuperar)

Las fotos no están aquí: viven en sus carpetas de sesión (enlazadas o importadas por copia). Eliminar un proyecto
lo lleva a la papelera de PORTRAIT STUDIO; las fotos no se tocan nunca.
"""
from __future__ import annotations

import portrait.model as RM
from workspaces.project_store import AUTOSAVE, ProjectStore  # noqa: F401

STORE = ProjectStore("portrait", RM.EXT, RM.normalize, new_id=lambda: RM.new_id("rp"), summary=RM.summary,
                     private=("privado",))


def _clean_copy(d: dict) -> None:
    """Una copia es otra sesión: sin fotos, sin consentimiento, sin registro, sin galerías ni entregas. La
    planificación (shot list, vestuario, fondos, luz, referencias) sí pasa: es lo que se quiere reutilizar."""
    d["sessions"] = []
    d["galleries"], d["deliveries"] = [], []
    d.pop("comp", None)                       # las medidas son de esa persona
    d["status"] = "planned"
    d["client"] = {k: "" for k in d["client"]}
    d["privacy"] = RM.normalize({"privacy": {"sensitive": d["privacy"]["sensitive"]}})["privacy"]
    for s in d["shots"]:
        s["status"] = "todo"


def duplicate(cfg_dir: str, doc: dict, name: str | None = None) -> dict:
    return STORE.duplicate(cfg_dir, doc, name, clean=_clean_copy)
