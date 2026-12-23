"""Proyectos de CELEBRATION STUDIO en disco (sin Qt): el almacén común de los workspaces.

    %APPDATA%\\PhootFlow\\celebration\\proyectos\\<id>\\proyecto.pfcelebration
    %APPDATA%\\PhootFlow\\celebration\\versiones\\<id>\\…    %APPDATA%\\PhootFlow\\celebration\\papelera\\…

`privado/` (documentos de consentimiento firmados, fase 6) no pasa nunca a una copia del proyecto.
"""
from __future__ import annotations

import celebration.model as CM
from workspaces.project_store import ProjectStore


def _clean_copy(doc: dict) -> None:
    """Una copia del proyecto es otro evento: los consentimientos son de las personas de este, no se copian."""
    for p in doc["participants"]:
        p["consent"] = CM._consent({})
    doc["privacy"]["face_recognition"] = False
    doc["status"] = "consulta"
    for m in doc["moments"]:
        m["status"] = "pendiente"
    for f in doc["group_shots"]:
        f["status"] = "pendiente"
    for k in ("sources", "albums", "galleries", "deliverables"):
        doc[k] = []
    doc["photo_moments"] = {}   # las fotos son de aquel evento
    doc["selection"] = {}
    doc["who"] = {}


STORE = ProjectStore("celebration", CM.EXT, CM.normalize, CM.new_project_id, summary=CM.list_summary,
                     private=("privado",))

read, save, autosave, recovery, discard_recovery = STORE.read, STORE.save, STORE.autosave, STORE.recovery, \
    STORE.discard_recovery
load, list_projects, import_file, snapshot, versions = STORE.load, STORE.list_projects, STORE.import_file, \
    STORE.snapshot, STORE.versions
restore_version, delete, deleted_projects, restore_deleted = STORE.restore_version, STORE.delete, \
    STORE.deleted_projects, STORE.restore_deleted
path_of, project_dir = STORE.path_of, STORE.project_dir


def duplicate(cfg_dir: str, doc: dict, name: str | None = None) -> dict:
    return STORE.duplicate(cfg_dir, doc, name, clean=_clean_copy)
