"""Los proyectos de VIDEO en disco (sin Qt): el almacén común, con autoguardado, recuperación, versiones y papelera.

    %APPDATA%\\PhootFlow\\video\\proyectos\\<id>\\proyecto.pfvideo      versiones\\<id>\\…      papelera\\…

Dentro solo va el montaje: las fotos y los vídeos siguen donde estaban."""
from __future__ import annotations

import video.model as M
from workspaces.project_store import ProjectStore


class _Store(ProjectStore):
    """En memoria los tiempos son fracciones; en el archivo, texto."""

    def save(self, cfg: str, doc: dict, version: bool = True) -> str:
        j = M.to_json(doc)
        path = super().save(cfg, j, version)
        doc["modified"] = j["modified"]
        return path

    def autosave(self, cfg: str, doc: dict) -> str:
        return super().autosave(cfg, M.to_json(doc))

    def snapshot(self, cfg: str, doc: dict, label: str = "", min_gap: float = 0.0):
        return super().snapshot(cfg, M.to_json(doc), label, min_gap)

    def duplicate(self, cfg: str, doc: dict, name=None, clean=None) -> dict:
        return super().duplicate(cfg, M.to_json(doc), name, clean)


STORE = _Store("video", M.EXT, M.normalize, M.new_project_id, summary=M.list_summary)
