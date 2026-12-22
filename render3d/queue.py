"""La cola de salida de RENDER: varias tomas seguidas en su propio hilo, con progreso, cancelar y seguir tras un cierre.

    q = Queue(cfg, on_update=…)                     # en el hilo principal
    job = q.add(doc, [task(shot, carpeta)…])        # se queda con la escena como está ahora
    q.cancel(job.id); q.pending(); q.resume(id); q.discard(id)

Cada trabajo se guarda en `<cfg>/render/cola/<id>.json` con la escena y lo que lleva hecho. Si el programa se cierra a
medias, `pending` lo enseña y `resume` sigue por la primera salida que falte; nunca se reanuda solo. Una salida se escribe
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
from render3d import scene as SC
from render3d import scene_doc as SD
from render3d import still as ST

REST = 0.3                                   # lo que se descansa, en partes de lo que ha costado cada muestra
FORMATS = {"png": "PNG", "jpg": "JPG", "tif": "TIFF", "webp": "WebP"}
KEEP = 20                                    # trabajos terminados que se recuerdan
_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def task(shot: dict, folder: str, quality: str = "normal", fmt: str = "png", name: str = "", kind: str = "image", **kw) -> dict:
    """Una salida. `kind`: «image», o las de `render3d.motion`."""
    return {"kind": kind, "shot": copy.deepcopy(shot), "folder": folder, "quality": quality, "format": fmt,
            "name": _NAME.sub("_", name or shot["name"]).strip(" .")[:120] or "Toma", "path": "", "done": False, "error": "", **kw}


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

    def still(self, sc: dict, shot: dict, samples: int, size=None, lo: float = 0.0, hi: float = 1.0, show: bool = True):
        """Una imagen con sus muestras, entre dos puntos del progreso. Se puede parar entre muestra y muestra."""
        s = ST.Still(self.off.r, sc, shot, samples, size)
        try:
            seen = time.monotonic()
            while True:
                self.check()
                t = time.monotonic()
                more = s.step()
                now = time.monotonic()
                self.progress(lo + (hi - lo) * s.k / s.n)
                if show and now - seen > 0.8:
                    seen = now
                    self.preview(s.image())
                if not more:
                    return s.image(), s.exposure
                time.sleep(min(0.25, (now - t) * REST))
        finally:
            s.release()


def _image(run: Run) -> str:
    t = run.task
    if t["format"] == "jpg":
        t["shot"]["transparent"] = False                       # un JPG no guarda transparencia
    img, _ev = run.still(run.sc, t["shot"], ST.QUALITY[t["quality"]][1], hi=0.97)
    run.preview(img)
    path = free_path(t["folder"], t["name"], t["format"])
    save_image(img, path, t["format"])
    return path


KINDS = {"image": _image}


class Queue:
    def __init__(self, cfg: str, on_update=None):
        from render3d import gl as RG
        self.cfg, self.on_update = cfg, on_update
        self.surface = RG.offscreen_surface()
        self.jobs = JobQueue(1, "render")
        self._lock = threading.Lock()
        self._closing = False

    # --- en disco
    def _folder(self) -> str:
        return os.path.join(self.cfg, "render", "cola")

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
                with open(os.path.join(self._folder(), n), encoding="utf-8") as f:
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

    # --- trabajos
    def add(self, doc: dict, tasks: list[dict]) -> Job:
        d = {"id": f"render_{time.strftime('%Y%m%d_%H%M%S')}_{SC.new_id()[:6]}", "created": time.time(), "status": "open",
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
        job = Job("render", d["id"], self.on_update)
        job.data.update(d=d, files=[t["path"] for t in d["tasks"] if t["done"]], preview=None, index=0)
        return self.jobs.submit(job, self._work, self._final)

    def _final(self, job: Job) -> None:
        d = job.data["d"]
        if self._closing and job.status == CANCELLED:
            return                                             # sigue abierto en el disco
        d["status"] = {DONE: "done", FAILED: "failed", CANCELLED: "cancelled"}.get(job.status, "open")
        self._write(d)

    def _work(self, job: Job) -> list[str]:
        """En el hilo de la cola: su propio contexto de OpenGL, que se suelta al acabar."""
        from render3d.pbr import SceneOffscreen
        d, tasks = job.data["d"], job.data["d"]["tasks"]
        doc = SD.normalize(d["doc"])
        sc, notes = SD.resolve(doc, SD.STORE.blobs(self.cfg, doc["id"]))
        for n in notes:
            job.warn(n)
        off = SceneOffscreen(self.surface)
        if not off.ok:
            raise RuntimeError(f"Este equipo no puede hacer la imagen: {off.err}")
        off.gl.make_current()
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
                    t["path"] = KINDS[t["kind"]](Run(off, sc, t, job.check, progress, preview))
                except Cancelled:
                    raise
                except Exception as e:                         # una salida que falla no para las demás
                    t["error"] = str(e) or type(e).__name__
                    job.warn(f"{t['name']}: {t['error']}")
                    continue
                t.update(done=True, error="", seconds=round(time.time() - t0, 2))
                job.data["files"].append(t["path"])
                self._write(d)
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
