"""Proyectos de SIGNAGE STUDIO en disco (sin Qt), con el almacén común de los workspaces.

    %APPDATA%\\PhootFlow\\signage\\proyectos\\<id>\\proyecto.pfsignage   el proyecto
    %APPDATA%\\PhootFlow\\signage\\proyectos\\<id>\\laminas\\            láminas de las variantes (una por cara)
    %APPDATA%\\PhootFlow\\signage\\proyectos\\<id>\\salida\\             lo exportado (fase 7)
    %APPDATA%\\PhootFlow\\signage\\versiones\\<id>\\<fecha>.pfsignage     versiones
    %APPDATA%\\PhootFlow\\signage\\papelera\\<id>-<fecha>\\               proyectos eliminados (se pueden recuperar)
    %APPDATA%\\PhootFlow\\signage\\vehiculos\\<id>\\                      vehículos propios (signage.catalog)
"""
from __future__ import annotations

import os

import signage.model as SM
from workspaces.project_store import AUTOSAVE, ProjectStore  # noqa: F401

STORE = ProjectStore("signage", SM.EXT, SM.normalize, new_id=SM.new_id, summary=SM.summary, private=("salida",))


def sheets_dir(cfg_dir: str, pid: str) -> str:
    return os.path.join(STORE.project_dir(cfg_dir, pid), "laminas")


def output_dir(cfg_dir: str, pid: str) -> str:
    return os.path.join(STORE.project_dir(cfg_dir, pid), "salida")
