"""Sacar un rodaje: la cola de RENDER (`render3d.queue`) con lo de aquí. Cada imagen se hace con la calidad de RENDER y va a un MP4, a su medida y a sus
imágenes por segundo. Es otra cola, en `<cfg>/cinematics/cola`: lo que se quedó a medias al cerrar se ofrece al volver.

    q = FilmQueue(cfg); Export(q, doc, carpeta, nombre, "normal", sid="").start()      `sid` = solo ese plano"""
from __future__ import annotations

import os
from fractions import Fraction as F

import cinematics.anim as A
import cinematics.camera as C
import cinematics.model as M
import cinematics.to_video as TV
from ai_core.jobs import CANCELLED, DONE, FAILED
from cinematics.store import STORE
from render3d import motion as MO
from render3d import queue as Q
from render3d import scene_doc as SD

QUALITY = {"draft": "Borrador", "normal": "Normal"}
SAMPLES = {"draft": MO.SAMPLES["draft"], "normal": MO.SAMPLES["normal"]}
BLUR = {"draft": 48, "normal": 96}                                  # con desenfoque hacen falta más: con pocas, el borde de lo desenfocado sale doble


def times(doc: dict, sid: str = "") -> list[F]:
    """El instante de cada imagen: de todo, o de un plano."""
    a, dur = (M.start(doc, sid), M.find(doc, sid)["dur"]) if sid else (F(0), M.duration(doc))
    one = M.frame_dur(doc)
    return [a + one * i for i in range(round(dur / one))]


def takes(doc: dict, sc: dict, ts):
    """(escena, toma) en cada uno de esos instantes, sin fondo transparente: un vídeo no lo guarda."""
    for t in ts:
        now = A.pose(doc, sc, t)
        yield now, {**C.at(doc, t, now), "transparent": False, "region": None}


def _film(run: Q.Run) -> str:
    doc, t = run.doc, run.task
    ts = times(doc, t["sid"])
    size = MO.video_size([doc["w"], doc["h"]])
    return MO.write_mp4(Q.free_path(t["folder"], t["name"], "mp4"), run.stills(takes(doc, run.sc, ts), len(ts), samples(doc, t["quality"], t["sid"]), size), len(ts), size, float(M.fps_of(doc)))


def _one_shot(run: Q.Run) -> str:
    """Un plano para VIDEO, en su sitio y con su nombre. Si ya estaba hecho, ese."""
    c = run.task["card"]
    if TV.made(c):
        return c["path"]
    got = _film(run)
    os.replace(got, c["path"])
    return c["path"]


class FilmQueue(Q.Queue):
    home = "cinematics"

    def __init__(self, cfg: str, on_update=None):
        self._film = None
        self.kinds = {**Q.KINDS, "film": self._shoot, "shot": self._shoot}
        super().__init__(cfg, on_update)

    def _shoot(self, run: Q.Run) -> str:
        run.doc = self._film
        return (_one_shot if run.task["kind"] == "shot" else _film)(run)

    def _open(self, d: dict) -> tuple[dict, SD.Blobs]:
        self._film = M.normalize(d["doc"])                         # hay un solo trabajo a la vez
        return self._film["scene"], STORE.blobs(self.cfg, self._film["id"])

    def _note(self, path: str, pid: str) -> None:
        if os.path.dirname(path) == TV.folder(self.cfg, pid):
            return                                                  # no es algo que se saque: es material del vídeo
        import export_visible as XV
        XV.note_exports([path], STORE.path_of(self.cfg, pid), "cinematics")


def _as_it_is(doc: dict, now: dict) -> dict:
    """Los objetos y las luces, donde están en ese instante."""
    at, lit = {n["id"]: n["matrix"] for n in now["nodes"]}, {li["id"]: li for li in now["lights"]}
    return {"nodes": [{**n, "matrix": M.clone(at[n["id"]])} if n["id"] in at else n for n in doc["scene"]["nodes"]],
            "lights": [{**li, **{k: lit[li["id"]][k] for k in ("on", "ev") if k in lit.get(li["id"], {})}} for li in doc["scene"]["lights"]]}


class Export:
    """Un trabajo de la cola con los mandos que espera la ventana (`video.room.Room.run_job`)."""
    noted = True                                                    # la cola ya lo apunta en Library, y pasa por la versión gratuita

    def __init__(self, queue: FilmQueue, doc: dict | None = None, folder: str = "", name: str = "", quality: str = "normal", sid: str = "", kind: str = "film",
                 t=0, fmt: str = "png", resume: str = "", cards: list[dict] | None = None):
        self.q, self.error, self.path, self.stage, self.resume = queue, "", "", "Preparando", resume
        self.job, self.doc, self.tasks = None, doc, []
        if cards is not None:
            self.tasks = [TV.task(c, cards) for c in cards if not TV.made(c)]
        elif doc is not None:
            if kind == "film":
                self.task = {"kind": "film", "shot": {"name": name}, "sid": sid, "folder": folder, "quality": quality, "format": "mp4", "name": Q.plain(name) or "Cinematics",
                             "path": "", "done": False, "error": ""}
            else:
                sc, _n = SD.resolve(doc["scene"], STORE.blobs(queue.cfg, doc["id"]))
                now = A.pose(doc, sc, t)
                self.task = Q.task(C.at(doc, t, now), folder, quality, fmt, name)
                self.doc = {**doc, "scene": {**doc["scene"], **_as_it_is(doc, now)}, "tracks": []}      # la foto es de ese momento

    def start(self) -> "Export":
        self.job = self.q.resume(self.resume) if self.resume else self.q.add(M.to_json(self.doc), self.tasks or [self.task])
        return self

    @property
    def cards(self) -> list[dict]:
        """Los planos que iban a VIDEO y ya están hechos, en orden; también al seguir lo que quedó a medias."""
        ts = self.job.data["d"]["tasks"] if self.job is not None else []
        return [c for c in ts[0].get("every", []) if TV.made(c)] if ts else []

    @property
    def state(self) -> str:
        j = self.job
        if j is None:
            return "failed"
        if not j.is_final:
            self.stage = "Haciendo el vídeo" if j.progress else "Preparando"
            return "running"
        if j.status == DONE:
            self.path = j.data["files"][-1]
            return "done"
        if j.status == FAILED:
            self.error = next(iter(j.warnings), "") or str(j.error or "No se ha podido hacer.")
        return "cancelled" if j.status == CANCELLED else "failed"

    @property
    def progress(self) -> float:
        return self.job.progress if self.job is not None else 0.0

    def cancel(self) -> None:
        if self.job is not None:
            self.q.cancel(self.job.id)

    def wait(self, timeout: float | None = None) -> None:
        if self.job is not None:
            self.job.wait(timeout)


def samples(doc: dict, quality: str, sid: str = "") -> int:
    """Las muestras de cada fotograma de ese plano, o de todo el rodaje."""
    blur = any(k["fstop"] for s in doc["shots"] if sid in ("", s["id"]) for k in s["keys"])
    return (BLUR if blur else SAMPLES)[quality]


def left(cfg: str, quality: str, doc: dict, sid: str = "") -> float:
    """Una idea de lo que tarda, en segundos: con lo que costaron los últimos, o lo medido en el equipo de referencia (1080p)."""
    import json
    n = len(times(doc, sid)) * doc["w"] * doc["h"] / (1920 * 1080)
    each = {"draft": .2, "normal": .9}[quality] * samples(doc, quality, sid) / SAMPLES[quality]
    folder = os.path.join(cfg, "cinematics", "cola")
    try:
        names = sorted(os.listdir(folder), reverse=True)[:8]
    except OSError:
        names = []
    for f in names:
        try:
            with open(os.path.join(folder, f), encoding="utf-8") as h:
                d = json.load(h)
            old = M.normalize(d["doc"])
            for t in d["tasks"]:
                if t["kind"] == "film" and t["done"] and t["quality"] == quality:
                    return n * t["seconds"] / (len(times(old, t["sid"])) * old["w"] * old["h"] / (1920 * 1080)) * samples(doc, quality, sid) / samples(old, quality, t["sid"])
        except (OSError, ValueError, KeyError, TypeError, ZeroDivisionError):
            continue
    return n * each
