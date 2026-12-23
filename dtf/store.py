"""Trabajos de DTF PRODUCTION en disco (sin Qt), con el almacén común de los workspaces.

    %APPDATA%\\PhootFlow\\dtf\\proyectos\\<id>\\proyecto.pfdtf   el trabajo
    %APPDATA%\\PhootFlow\\dtf\\proyectos\\<id>\\salida\\         lo exportado (fase 7)
    %APPDATA%\\PhootFlow\\dtf\\versiones\\<id>\\<fecha>.pfdtf     versiones
    %APPDATA%\\PhootFlow\\dtf\\papelera\\<id>-<fecha>\\           trabajos eliminados (se pueden recuperar)
"""
from __future__ import annotations

import os

import dtf.model as DM
from workspaces.project_store import ProjectStore

STORE = ProjectStore("dtf", DM.EXT, DM.normalize, new_id=DM.new_id, summary=DM.summary)


def save_whole(path: str, write, cancelled=lambda: False) -> str:
    """Escribe con `write(ruta provisional)` y le da su nombre al final: si falla o se cancela, no queda a medias."""
    part = path + ".part"
    try:
        if cancelled():
            raise InterruptedError
        write(part)
        if cancelled():
            raise InterruptedError
        os.replace(part, path)
    finally:
        if os.path.exists(part):
            os.remove(part)
    return path


def output_dir(cfg_dir: str, pid: str) -> str:
    return os.path.join(STORE.project_dir(cfg_dir, pid), "salida")
