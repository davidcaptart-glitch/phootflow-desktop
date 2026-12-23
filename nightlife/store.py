"""Eventos de NIGHTLIFE STUDIO en disco (sin Qt), con el almacén común de los workspaces.

    %APPDATA%\\PhootFlow\\nightlife\\proyectos\\<id>\\proyecto.pfnight   el evento
    %APPDATA%\\PhootFlow\\nightlife\\versiones\\<id>\\<fecha>.pfnight     versiones
    %APPDATA%\\PhootFlow\\nightlife\\papelera\\<id>-<fecha>\\             eventos eliminados (se pueden recuperar)

Las fotos no están aquí: viven en sus carpetas de sesión (enlazadas o importadas por copia).
"""
from __future__ import annotations

import nightlife.model as NM
from workspaces.project_store import AUTOSAVE, ProjectStore  # noqa: F401

STORE = ProjectStore("nightlife", NM.EXT, NM.normalize, new_id=lambda: NM.new_id("ne"), summary=NM.summary,
                     private=("registro.jsonl",))
