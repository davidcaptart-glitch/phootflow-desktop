"""Los proyectos de VIDEO en disco (sin Qt): el almacén común, con autoguardado, recuperación, versiones y papelera.

    %APPDATA%\\PhootFlow\\video\\proyectos\\<id>\\proyecto.pfvideo      versiones\\<id>\\…      papelera\\…

Dentro solo va el montaje: las fotos y los vídeos siguen donde estaban. Lo único que se guarda aquí es la voz que se graba, en `proyectos\\<id>\\voz`:
va con el proyecto al duplicarlo, a la papelera y al recuperarlo. Igual la copia fija de cada animación de MOTION, en `animaciones` (`video.over`)."""
from __future__ import annotations

import os

import video.model as M
from workspaces.project_store import ProjectStore


class _Store(ProjectStore):
    """En memoria los tiempos son fracciones; en el archivo, texto."""

    def voice_dir(self, cfg: str, pid: str) -> str:
        return os.path.join(self.project_dir(cfg, pid), "voz")

    def motion_dir(self, cfg: str, pid: str) -> str:
        return os.path.join(self.project_dir(cfg, pid), "animaciones")

    def song_dir(self, cfg: str, pid: str) -> str:
        return os.path.join(self.project_dir(cfg, pid), "canciones")

    def _own(self, cfg: str, doc: dict) -> dict:
        """Lo guardado con el proyecto se busca en la carpeta de este proyecto, esté donde esté."""
        for m in doc["media"].values():
            if m.get("own"):
                p = os.path.join((self.motion_dir if m["kind"] == "motion" else self.song_dir if m.get("song") else self.voice_dir)(cfg, doc["id"]), os.path.basename(str(m["own"])))
                if os.path.isfile(p) or not os.path.isfile(m["path"]):
                    m["path"] = p
        return doc

    def load(self, cfg: str, pid: str) -> dict:
        return self._own(cfg, super().load(cfg, pid))

    def recovery(self, cfg: str, pid: str) -> dict | None:
        d = super().recovery(cfg, pid)
        return d and self._own(cfg, d)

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
        return self._own(cfg, super().duplicate(cfg, M.to_json(doc), name, clean))


STORE = _Store("video", M.EXT, M.normalize, M.new_project_id, summary=M.list_summary)
