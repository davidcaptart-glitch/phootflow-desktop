"""Los trabajos de PODCAST en disco (sin Qt), con el almacén de VIDEO:

    %APPDATA%\\PhootFlow\\podcast\\proyectos\\<id>\\proyecto.pfpodcast

Las charlas hechas cuando Podcast era una parte de VIDEO siguen en su carpeta y salen en la lista: al abrir una, se copia aquí con su mismo id y su mezcla. El
trabajo de VIDEO no se cambia."""
from __future__ import annotations

import os
import shutil

import video.model as M
from podcast import EXT
from video.store import STORE as VIDEO, _Store


def share(src: str, dst: str) -> None:
    """La mezcla, en otro proyecto sin ocupar el doble. Una mezcla no se reescribe nunca: si el disco deja, los dos nombres son del mismo archivo."""
    if os.path.exists(dst):
        return
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    try:
        os.link(src, dst)
    except OSError:
        tmp = dst + ".part"
        shutil.copyfile(src, tmp)
        os.replace(tmp, dst)


class _Podcasts(_Store):
    def _there(self, cfg: str, pid: str) -> bool:
        return os.path.isfile(os.path.join(self.projects_dir(cfg), pid, self.project_file))

    def adopt(self, cfg: str, pid: str) -> None:
        """Una charla de VIDEO, aquí."""
        doc = VIDEO.recovery(cfg, pid) or VIDEO.load(cfg, pid)
        for m in doc["media"].values():
            if m.get("own") and m["kind"] == "audio" and not m.get("song") and os.path.isfile(m["path"]):
                share(m["path"], os.path.join(self.voice_dir(cfg, pid), os.path.basename(str(m["own"]))))
        only_talk(doc)
        self.save(cfg, doc, version=False)

    def load(self, cfg: str, pid: str) -> dict:
        if not self._there(cfg, pid) and pid in {r["id"] for r in old(cfg)}:
            self.adopt(cfg, pid)
        return super().load(cfg, pid)

    def list_projects(self, cfg: str) -> list[dict]:
        mine = super().list_projects(cfg)
        ids = {r["id"] for r in mine}
        return sorted([*mine, *(r for r in old(cfg) if r["id"] not in ids)], key=lambda r: -r["modified"])


def only_talk(doc: dict) -> None:
    """Fuera el montaje que se hizo con ella: es de VIDEO."""
    doc["tracks"] = [M.new_track("video")]
    doc["final"] = None
    doc["podcast"].pop("built", None)
    used = M.used_media(doc)
    doc["media"] = {k: m for k, m in doc["media"].items() if k in used or k == doc["podcast"].get("sound")}


def old(cfg: str) -> list[dict]:
    """Los trabajos de VIDEO que llevan una charla."""
    return [r for r in VIDEO.list_projects(cfg) if r.get("talk")]


def summary(d: dict) -> dict:
    p = d.get("podcast") or {}
    return {"cams": len(p.get("cams") or ()), "mics": len(p.get("mics") or ()), "shots": len(p.get("shots") or ())}


STORE = _Podcasts("podcast", EXT, M.normalize, M.new_project_id, summary=summary)
