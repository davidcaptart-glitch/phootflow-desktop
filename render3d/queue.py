"""La cola de salida de RENDER: varias tomas seguidas en su propio hilo, con progreso, cancelar y seguir tras un cierre.

    q = Queue(cfg, on_update=…)                     # en el hilo principal
    job = q.add(doc, [task(shot, carpeta)…])        # se queda con la escena como está ahora
    q.cancel(job.id); q.pending(); q.resume(id); q.discard(id)

Cada trabajo se guarda en `<cfg>/render/cola/<id>.json` con la escena y lo que lleva hecho. Si el programa se cierra a
medias, `pending` lo enseña y `resume` sigue por la primera salida que falte; nunca se reanuda solo (un vídeo a medias empieza de nuevo). Una salida se escribe
aparte y se cambia de nombre al acabar: no quedan archivos a medias, y nunca se pisa otro. Entre muestra y muestra se deja
descansar a la tarjeta gráfica (`REST`).
"""
from __future__ import annotations

import copy
import json
import os
import re
import threading
import time

from ai_core.jobs import CANCELLED, DONE, FAILED, Cancelled, Job, JobQueue

import flow_store as FS
from textos import claro
from render3d import layers as LY
from render3d import scene as SC
from render3d import scene_doc as SD
from render3d import still as ST

REST = 0.3                                   # lo que se descansa, en partes de lo que ha costado cada muestra
FORMATS = {"png": "PNG", "jpg": "JPG", "tif": "TIFF", "webp": "WebP"}
OUT = {**FORMATS, LY.EXT: LY.NAME}           # con qué sale una imagen: además, por capas para retocarla
KEEP = 60                                    # trabajos terminados que se recuerdan
_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def task(shot: dict, folder: str, quality: str = "normal", fmt: str = "png", name: str = "", kind: str = "image", **kw) -> dict:
    """Una salida. `kind`: «image», o las de `render3d.motion`."""
    return {"kind": kind, "shot": copy.deepcopy(shot), "folder": folder, "quality": quality, "format": fmt,
            "name": plain(name or shot["name"]) or "Toma", "path": "", "done": False, "error": "", **kw}


def plain(name: str) -> str:
    """Un nombre que vale para un archivo."""
    return _NAME.sub("_", name).strip(" .")[:120]


def free_path(folder: str, name: str, ext: str) -> str:
    """Un nombre que no existe todavía: «Toma.png», «Toma-2.png»…"""
    p, n = os.path.join(folder, f"{name}.{ext}"), 2
    while os.path.exists(p):
        p, n = os.path.join(folder, f"{name}-{n}.{ext}"), n + 1
    return p


def save_image(img, path: str, fmt: str) -> None:
    """Escribe aparte y cambia el nombre al final."""
    from PySide6.QtGui import QColorSpace, QImageWriter
    img.setColorSpace(QColorSpace(QColorSpace.SRgb))
    tmp = f"{path}.part"
    w = QImageWriter(tmp, {"tif": b"tiff"}.get(fmt, fmt.encode()))
    w.setQuality({"png": 60, "tif": -1}.get(fmt, 95))
    if fmt == "tif":
        w.setCompression(1)
    ok = w.write(img)
    err = w.errorString()
    del w
    if not ok:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise OSError(f"No se ha podido guardar «{os.path.basename(path)}»: {err}")
    os.rename(tmp, path)


class Run:
    """Lo que necesita una salida mientras se hace: el pintor, la escena y con qué avisar o parar."""

    def __init__(self, off, sc: dict, t: dict, check, progress, preview):
        self.off, self.sc, self.task, self.check, self.progress, self.preview = off, sc, t, check, progress, preview
        self._seen, self._owed = time.monotonic(), 0.0

    def whole(self, s, progress, show: bool = True) -> None:
        """Todas las muestras de una imagen, sin dejar al equipo sin tarjeta. Se puede parar entre muestra y muestra."""
        more = True
        while more:
            self.check()
            t = time.monotonic()
            more = s.step()
            now = time.monotonic()
            progress(s.k)
            if show and now - self._seen > 0.8:
                self._seen = now
                self.preview(s.image())
            self._owed += (now - t) * REST
            if self._owed > 0.03:                              # juntas: Windows redondea cada espera corta a 15 ms
                time.sleep(min(0.25, self._owed))
                self._owed = 0.0

    def stills(self, frames, n: int, samples: int, size=None):
        """Las imágenes de `n` pares (escena, toma), una a una. Se puede parar entre muestra y muestra."""
        s = None
        try:
            for i, (sc, shot) in enumerate(frames):
                self.check()
                if s is None:
                    s = ST.Still(self.off.r, sc, shot, samples, size)
                else:
                    s.again(sc, shot)
                self.whole(s, lambda k, i=i: self.progress(0.98 * (i + k / s.n) / n))
                img = s.image()
                if self.task.get("label"):                     # la marca puesta sobre algo que no existe: se dice en la imagen
                    from brand_core import mockups as MK
                    img = MK.label(img)
                yield img
        finally:
            if s is not None:
                s.release()


def _image(run: Run) -> str:
    t = run.task
    if t["format"] == LY.EXT:
        return LY.export(run)
    if t["format"] == "jpg":
        t["shot"]["transparent"] = False                       # un JPG no guarda transparencia
    (img,) = run.stills([(run.sc, t["shot"])], 1, ST.QUALITY[t["quality"]][1])
    run.preview(img)
    path = free_path(t["folder"], t["name"], t["format"])
    save_image(img, path, t["format"])
    return path


def _motion(run: Run) -> str:
    from render3d import motion
    return motion.export(run)


KINDS = {"image": _image, "turntable": _motion, "path": _motion}


class Queue:
    """La de RENDER. CINEMATICS (`cinematics.film`) hereda de ella y solo dice dónde se guarda (`home`), qué sabe hacer (`kinds`) y cómo se abre lo suyo."""
    home, kinds = "render", KINDS

    def __init__(self, cfg: str, on_update=None):
        from render3d import gl as RG
        self.cfg, self.on_update = cfg, on_update
        self.surface = RG.offscreen_surface()
        self.jobs = JobQueue(1, self.home)
        self._lock = threading.Lock()
        self._closing = False

    # --- en disco
    def _folder(self) -> str:
        return os.path.join(self.cfg, self.home, "cola")

    def _write(self, d: dict) -> None:
        os.makedirs(self._folder(), exist_ok=True)
        with self._lock:
            FS._write_json(os.path.join(self._folder(), d["id"] + ".json"), d, compact=True)

    def _read(self) -> list[dict]:
        out = []
        try:
            names = os.listdir(self._folder())
        except OSError:
            return out
        for n in names:
            if not n.endswith(".json"):
                continue
            try:
                with self._lock, open(os.path.join(self._folder(), n), encoding="utf-8") as f:    # abierto, no se puede sustituir
                    d = json.load(f)
                if d["id"] == n[:-5] and isinstance(d["tasks"], list) and isinstance(d["doc"], dict):
                    out.append(d)
            except (OSError, ValueError, KeyError, TypeError):
                continue                                       # a medias o dañado: no se puede seguir
        return sorted(out, key=lambda d: d.get("created", 0))

    def pending(self) -> list[dict]:
        """Lo que se quedó a medias al cerrar: [{"id", "name", "done", "total"}]."""
        return [{"id": d["id"], "name": d["doc"].get("name", ""), "done": sum(t["done"] for t in d["tasks"]), "total": len(d["tasks"])}
                for d in self._read() if d["status"] == "open" and self.jobs.get(d["id"]) is None]

    def discard(self, jid: str) -> None:
        job = self.jobs.get(jid)
        if job and not job.is_final:
            job.cancel()
            return
        p = os.path.join(self._folder(), os.path.basename(jid) + ".json")
        if os.path.exists(p):
            os.remove(p)

    def history(self, pid: str) -> list[dict]:
        """Los trabajos de una escena que han dado algo, el último primero, con la escena de entonces en `doc`."""
        return [d for d in reversed(self._read()) if d["doc"].get("id") == pid and any(t["done"] for t in d["tasks"])]

    def pause(self, jid: str, on: bool = True) -> None:
        job = self.jobs.get(jid)
        if job and not job.is_final:
            job.data["paused"] = bool(on)
            job.report()

    # --- trabajos
    def add(self, doc: dict, tasks: list[dict]) -> Job:
        d = {"id": f"{self.home}_{time.strftime('%Y%m%d_%H%M%S')}_{SC.new_id()[:6]}", "created": time.time(), "status": "open",
             "doc": copy.deepcopy(doc), "tasks": [copy.deepcopy(t) for t in tasks]}
        self._write(d)
        self._clean()
        return self._submit(d)

    def resume(self, jid: str) -> Job | None:
        d = next((x for x in self._read() if x["id"] == jid and x["status"] == "open"), None)
        return self._submit(d) if d and self.jobs.get(jid) is None else None

    def cancel(self, jid: str) -> None:
        job = self.jobs.get(jid)
        if job:
            job.cancel()
            if not job.started:
                self._final(job)

    def _clean(self) -> None:
        for d in [x for x in self._read() if x["status"] != "open"][:-KEEP]:
            self.discard(d["id"])

    def _submit(self, d: dict) -> Job:
        job = Job(self.home, d["id"], self.on_update)
        job.data.update(d=d, files=[t["path"] for t in d["tasks"] if t["done"]], preview=None, index=0)
        return self.jobs.submit(job, self._work, self._final)

    def _final(self, job: Job) -> None:
        d = job.data["d"]
        if self._closing and job.status == CANCELLED:
            return                                             # sigue abierto en el disco
        d["status"] = {DONE: "done", FAILED: "failed", CANCELLED: "cancelled"}.get(job.status, "open")
        self._write(d)

    def _open(self, d: dict) -> tuple[dict, SD.Blobs]:
        """El documento de un trabajo y dónde está su geometría."""
        doc = SD.normalize(d["doc"])
        return doc, SD.STORE.blobs(self.cfg, doc["id"])

    def _work(self, job: Job) -> list[str]:
        """En el hilo de la cola: su propio contexto de OpenGL, que se suelta al acabar."""
        from render3d.pbr import SceneOffscreen
        d, tasks = job.data["d"], job.data["d"]["tasks"]
        doc, blobs = self._open(d)
        sc, notes = SD.resolve(doc, blobs)
        for n in notes:
            job.warn(n)
        off = SceneOffscreen(self.surface)
        if not off.ok:
            raise RuntimeError(f"Este equipo no puede hacer la imagen: {off.err}")
        off.gl.make_current()

        def dressed(fid):
            """La escena con ese acabado; la geometría es la misma y no se vuelve a subir."""
            if not fid:
                return sc
            from render3d import finishes as FN
            one = copy.deepcopy(doc)
            FN.put(one, fid)
            return SD.resolve(one, blobs)[0]

        def check():
            job.check()
            while job.data.get("paused"):
                time.sleep(0.05)
                job.check()
        try:
            for i, t in enumerate(tasks):
                if t["done"]:
                    continue
                job.check()
                job.data["index"] = i
                job.report(i / len(tasks), t["name"])

                def progress(f, i=i):
                    job.report((i + f) / len(tasks))

                def preview(img):
                    job.data["preview"] = img
                    job.report()
                t0 = time.time()
                try:
                    os.makedirs(t["folder"], exist_ok=True)
                    t["path"] = self.kinds[t["kind"]](Run(off, dressed(t.get("finish")), t, check, progress, preview))
                except Cancelled:
                    raise
                except Exception as e:                         # una salida que falla no para las demás
                    t["error"] = claro(e)
                    job.warn(f"{t['name']}: {t['error']}")
                    continue
                t.update(done=True, error="", seconds=round(time.time() - t0, 2))
                job.data["files"].append(t["path"])
                self._write(d)
                if os.path.isfile(t["path"]):                  # de unas fotos de giro, la carpeta: no son un archivo más
                    self._note(t["path"], doc["id"])
        finally:
            off.gl.done()
            off.close()
        if not job.data["files"]:
            raise RuntimeError(job.warnings[-1] if job.warnings else "No había nada que hacer")
        return job.data["files"]

    def _note(self, path: str, pid: str) -> None:
        """A LIBRARY, como todo lo que se exporta."""
        import export_visible as XV
        XV.note_exports([path], SD.STORE.path_of(self.cfg, pid), "render")

    def shutdown(self) -> None:
        """Al cerrar el programa: para, y lo que falte queda para seguir."""
        self._closing = True
        live = [j for j in self.jobs.jobs() if not j.is_final]
        for j in live:
            j._listeners.clear()                               # la ventana ya se va
        self.jobs.shutdown()
        for j in live:
            if j.started:
                j.wait(5)
