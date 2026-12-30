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
PART = " (sin acabar)"
FILL = .98                                                          # hasta dónde llega el avance con todos los fotogramas (`render3d.queue.Run.stills`)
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


def _photos(run: Q.Run) -> str:
    """Una carpeta con cada fotograma en PNG, numerados desde 1. Hasta que están todas lleva otro nombre: no se confunde una a medias con una buena."""
    import shutil
    doc, t = run.doc, run.task
    ts, name = times(doc, t["sid"]), Q.plain(t["name"]) or "Cinematics"
    out, n = os.path.join(t["folder"], name), 2
    while os.path.exists(out) or os.path.exists(out + PART):
        out, n = os.path.join(t["folder"], f"{name}-{n}"), n + 1
    os.makedirs(out + PART)
    try:
        for i, img in enumerate(run.stills(takes(doc, run.sc, ts), len(ts), samples(doc, t["quality"], t["sid"]), MO.video_size([doc["w"], doc["h"]])), 1):
            Q.save_image(img, os.path.join(out + PART, f"{name}_{i:04d}.png"), "png")
        os.rename(out + PART, out)
    except BaseException:
        shutil.rmtree(out + PART, ignore_errors=True)               # solo lo que ha escrito este trabajo
        raise
    return out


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
        self.kinds = {**Q.KINDS, "image": self._still, "film": self._shoot, "shot": self._shoot, "photos": self._shoot}
        super().__init__(cfg, on_update)

    def _still(self, run: Q.Run) -> str:
        run.sc = A.pose(self._film, run.sc, 0)                     # las figuras, en su postura; lo demás ya viene en su sitio
        return Q.KINDS["image"](run)

    def _shoot(self, run: Q.Run) -> str:
        run.doc = self._film
        return {"shot": _one_shot, "photos": _photos}.get(run.task["kind"], _film)(run)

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


def _limbs(doc: dict, t) -> list[dict]:
    """Las posturas de ese instante, quietas."""
    return [{**{k: v for k, v in tr.items() if k != "until"}, "keys": [A.clean_key({"t": 0, **A.value(tr, t)}, "bone")]} for tr in doc["tracks"] if tr["what"] == "bone"]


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
            if kind != "image":
                self.task = {"kind": kind, "shot": {"name": name}, "sid": sid, "folder": folder, "quality": quality, "format": "mp4" if kind == "film" else "png", "name": Q.plain(name) or "Cinematics",
                             "path": "", "done": False, "error": ""}
            else:
                sc, _n = SD.resolve(doc["scene"], STORE.blobs(queue.cfg, doc["id"]))
                now = A.pose(doc, sc, t)
                self.task = Q.task(C.at(doc, t, now), folder, quality, fmt, name)
                self.doc = {**doc, "scene": {**doc["scene"], **_as_it_is(doc, now)}, "tracks": _limbs(doc, t)}      # la foto es de ese momento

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
            self.stage = "En pausa" if self.paused else "Haciendo el vídeo" if j.progress else "Preparando"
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

    @property
    def paused(self) -> bool:
        return self.job is not None and bool(self.job.data.get("paused"))

    def pause(self, on: bool) -> None:
        if self.job is not None:
            self.q.pause(self.job.id, on)

    def shots(self) -> dict:
        """{plano: (fotogramas hechos, los que tiene)} de lo que está haciendo; un plano sin empezar, con 0."""
        d = self.job.data["d"] if self.job is not None else {"tasks": []}
        ts = d["tasks"]
        if not ts or ts[0]["kind"] not in ("film", "photos", "shot"):
            return {}
        doc, out = self._made_of(d), {}
        if ts[0]["kind"] == "shot":
            here, part = self.job.data.get("index", 0), self.progress * len(ts)
            for i, t in enumerate(ts):
                n = len(times(doc, t["sid"]))
                out[t["sid"]] = (n if t["done"] else min(n, int(n * (part - i) / FILL + 1e-6)) if i == here and part > i else 0, n)
            return out
        sids = [ts[0]["sid"]] if ts[0]["sid"] else [s["id"] for s in doc["shots"]]
        ns = [len(times(doc, i)) for i in sids]
        done = int(sum(ns) * self.progress / FILL + 1e-6)
        for i, n in zip(sids, ns):
            out[i] = (max(0, min(n, done)), n)
            done -= n
        return out

    def _made_of(self, d: dict) -> dict:
        """El rodaje tal como estaba al empezar: puede haber cambiado desde entonces."""
        if self._was is None:
            self._was = M.normalize(M.clone(d["doc"]))
        return self._was

    _was = None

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
