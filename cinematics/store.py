"""Los proyectos de CINEMATICS en disco: el almacén común, con autoguardado, recuperación, versiones y papelera (sin Qt).

    %APPDATA%\\PhootFlow\\cinematics\\proyectos\\<id>\\proyecto.pfcinema      …\\geo   …\\tex      lo mismo que guarda RENDER, por su huella
"""
from __future__ import annotations

import os
import shutil

import cinematics.model as M
from render3d import scene_doc as SD
from workspaces.project_store import ProjectStore


class _Store(ProjectStore):
    """En memoria los tiempos son fracciones; en el archivo, texto."""

    def blobs(self, cfg: str, pid: str) -> SD.Blobs:
        return SD.Blobs(self.project_dir(cfg, pid))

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

    def import_file(self, cfg: str, path: str) -> dict:
        """Uno de fuera, con la geometría y las texturas que tenga al lado."""
        doc = super().import_file(cfg, path)
        src, dst = os.path.dirname(os.path.abspath(path)), self.project_dir(cfg, doc["id"])
        if os.path.normcase(src) != os.path.normcase(os.path.abspath(dst)):
            for sub in ("geo", "tex"):
                if os.path.isdir(os.path.join(src, sub)):
                    os.makedirs(os.path.join(dst, sub), exist_ok=True)
                    for f in os.listdir(os.path.join(src, sub)):
                        a, b = os.path.join(src, sub, f), os.path.join(dst, sub, f)
                        if SD._SHA.match(f.partition(".")[0]) and os.path.isfile(a) and not os.path.exists(b):
                            shutil.copyfile(a, b)
        return doc


STORE = _Store("cinematics", M.EXT, M.normalize, M.new_project_id, summary=M.list_summary)
