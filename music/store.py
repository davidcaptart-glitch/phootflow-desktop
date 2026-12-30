"""Las canciones en disco (sin Qt), con el almacén común: autoguardado, recuperación, versiones y papelera.

    %APPDATA%\\PhootFlow\\music\\proyectos\\<id>\\proyecto.pfmusic      versiones\\<id>\\…      papelera\\…"""
from __future__ import annotations

import music.model as M
from workspaces.project_store import ProjectStore

STORE = ProjectStore("music", M.EXT, M.normalize, M.new_project_id, summary=M.list_summary)
