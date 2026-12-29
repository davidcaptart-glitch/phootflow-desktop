"""Sacar el vídeo en MP4 (H.264 y AAC, hasta 1080p), sin Qt en este lado.

El trabajo lo hace **otro proceso** (`export_child`): el codificador del sistema puede cerrarse de golpe y Python no lo
puede atrapar. Aquí se lanza, se sigue y se comprueba. El vídeo se escribe con un nombre provisional; al acabar se
**cuentan sus imágenes** —el grabador puede perder alguna sin decir nada— y solo entonces recibe el suyo, que nunca pisa
otro archivo. Si algo falla, se para o se cierra PhootFlow, no queda un vídeo a medias que parezca bueno.

    e = Export(doc, "C:/Vídeos/Boda.mp4", cfg);  e.start()
    e.progress  0…1      e.stage  «Preparando el sonido»…      e.state  running · done · failed · cancelled
    e.cancel()           e.wait()                e.path  (puede ser «Boda (2).mp4»)      e.error"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from fractions import Fraction as F

import free_export as FE
import video.model as M
from video.model import VideoError

FLAG = "--video-sacar"              # el mismo programa, para sacar un vídeo (también en el .exe)
NEWS = "estado.jsonl"
STALL_S = 120                       # sin noticias en este tiempo, se da por parado
VIDEO_BPS, AUDIO_BPS = 16_000_000, 192_000
RUNNING, DONE, FAILED, CANCELLED = "running", "done", "failed", "cancelled"


def jobs_dir(cfg: str) -> str:
    d = os.path.join(cfg, "video", "sacando")
    os.makedirs(d, exist_ok=True)
    return d


def check(doc: dict) -> list[str]:
    """Por qué no se puede sacar ahora mismo; vacío = adelante."""
    out = []
    if not M.frames(doc) or not any(c.get("media") for t in doc["tracks"] if t["kind"] != "audio" for c in t["clips"]):
        out.append("El vídeo está vacío: añade una foto o un vídeo.")
    gone = [m["name"] if m.get("name") else os.path.basename(m["path"]) for m in M.missing(doc)]
    if any(m["kind"] == "motion" for m in doc["media"].values()):
        import video.over as OV
        gone += [os.path.basename(p) for p in OV.lost(doc)]
    if gone:
        out.append("No se encuentra " + ", ".join(f"«{n}»" for n in gone[:5]) + (f" y {len(gone) - 5} más" if len(gone) > 5 else "") + ".")
    return out


def allowed(size: tuple[int, int]) -> tuple[int, int]:
    """La medida que deja la versión gratuita (D-274, D-289), en números pares: se pinta ya a esa, sin comprimir dos veces."""
    top = FE.policy("video").max_px
    if not top or max(size) <= top:
        return size
    return tuple(max(2, int(x * top / max(size)) // 2 * 2) for x in size)


def verify(path: str, n: int, size: tuple[int, int], fps: F) -> str:
    """Lo que le pasa al vídeo terminado; "" = está entero. Cuenta las imágenes que dice su índice y abre tres."""
    import cv2
    cap = cv2.VideoCapture(path)
    try:
        if not cap.isOpened():
            return "no se puede abrir"
        got = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if got != n:
            return f"tiene {got} imágenes de {n}"
        if abs(cap.get(cv2.CAP_PROP_FPS) - float(fps)) > 0.05:
            return "no va a su velocidad"
        for k in sorted({0, n // 2, n - 1}):
            cap.set(cv2.CAP_PROP_POS_FRAMES, k)
            ok, a = cap.read()
            if not ok or (a.shape[1], a.shape[0]) != tuple(size):
                return "le falta una parte"
    finally:
        cap.release()
    return ""


def place(tmp: str, out: str) -> str:
    """Le da al archivo su nombre sin pisar nada: si ya hay uno, «(2)», «(3)»… Devuelve el que ha quedado."""
    base, ext = os.path.splitext(out)
    k = 1
    while True:
        p = out if k == 1 else f"{base} ({k}){ext}"
        try:
            os.close(os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY))       # el sitio es nuestro, en Windows y en Mac
        except FileExistsError:
            k += 1
            continue
        try:
            os.replace(tmp, p)
        except OSError:
            os.remove(p)
            raise
        return p


def _drop(path: str) -> None:
    """Fuera ese archivo o carpeta. Windows tarda a veces un momento en soltar lo de un proceso que se acaba de parar."""
    for _ in range(30):
        try:
            shutil.rmtree(path) if os.path.isdir(path) else os.remove(path)
            return
        except FileNotFoundError:
            return
        except OSError:
            time.sleep(0.1)


def clean_leftovers(cfg: str) -> int:
    """Quita lo provisional de los vídeos que se estaban sacando cuando se cerró todo de golpe. Solo lo que apuntamos
    nosotros y ya no lleva nadie."""
    import temporales
    n, root = 0, jobs_dir(cfg)
    for name in os.listdir(root):
        d = os.path.join(root, name)
        try:
            with open(os.path.join(d, "job.json"), encoding="utf-8") as f:
                job = json.load(f)
            pid, part = int(job["pid"]), str(job["part"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if temporales._started(pid) is not None and pid != os.getpid():
            continue
        if pid == os.getpid() and name in _LIVE:
            continue
        if re.search(r"\.[0-9a-f]{8}\.part(\.mp4|\.mov)?$", part):
            _drop(part)
        _drop(d)
        n += 1
    return n


_LIVE: set[str] = set()


def command(job: str) -> tuple[list[str], str]:
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if getattr(sys, "frozen", False):
        return [sys.executable, FLAG, job], os.path.dirname(sys.executable)
    return [sys.executable, "-m", "video.export_child", job], root


class Export:
    ext = ".mp4"

    def __init__(self, doc: dict, out: str, cfg: str, short: int = 1080, on_change=None):
        self.doc, self.cfg, self.on_change = M.clone(doc), cfg, on_change
        self._plan(self.doc, short)
        self.out = out if out.lower().endswith(self.ext) else out + self.ext
        self.state, self.stage, self.progress, self.error, self.path = RUNNING, "Preparando", 0.0, "", ""
        self._stop = threading.Event()
        self._proc: subprocess.Popen | None = None
        self._thread = threading.Thread(target=self._run, name="video-sacar", daemon=True)

    # ------------------------------------------------------------- mandos
    def start(self) -> "Export":
        self._thread.start()
        return self

    def cancel(self) -> None:
        self._stop.set()
        p = self._proc
        if p is not None and p.poll() is None:
            p.kill()

    def wait(self, timeout: float | None = None) -> str:
        self._thread.join(timeout)
        return self.state

    def _tell(self, **kw) -> None:
        self.__dict__.update(kw)
        if self.on_change:
            self.on_change(self)

    # ------------------------------------------------------------- lo propio de cada módulo (`motion.export` lo cambia)
    def _plan(self, doc: dict, short: int) -> None:
        self.size, self.n, self.fps = allowed(M.size_for(doc["format"], short)), M.frames(doc), M.fps_of(doc)

    def _check(self) -> list[str]:
        return check(self.doc)

    def _need(self) -> float:
        """Lo que puede ocupar, en bytes."""
        return (VIDEO_BPS + AUDIO_BPS) / 8 * float(self.n / self.fps) * 1.1 + 50e6

    def _order(self) -> dict:
        return {"doc": M.to_json(self.doc)}

    def _verify(self, part: str) -> str:
        return verify(part, self.n, self.size, self.fps)

    def _outputs(self, part: str) -> list[str]:
        """Los archivos que tiene que mirar la versión gratuita."""
        return [part]

    def _finish(self, part: str) -> str:
        return place(part, self.out)

    # ------------------------------------------------------------- el trabajo
    def _run(self) -> None:
        try:
            why = self._check()
            if why:
                raise VideoError(" ".join(why))
            folder = os.path.dirname(os.path.abspath(self.out))
            os.makedirs(folder, exist_ok=True)
            need = self._need()
            if shutil.disk_usage(folder).free < need:
                raise VideoError(f"No hay sitio en el disco: hacen falta unos {need / 1e9:.1f} GB libres.".replace(".", ",", 1))
            for turn in (1, 2):                             # si se pierde alguna imagen, se repite una vez
                bad = self._once()
                if not bad:
                    break
            else:
                raise VideoError(f"El vídeo no ha salido entero ({bad}) y no se ha guardado. Vuelve a intentarlo.")
            self._tell(state=DONE, progress=1.0, stage="")
        except Exception as e:  # noqa: BLE001 - se dice en la ventana
            if self._stop.is_set():
                self._tell(state=CANCELLED, stage="")
            else:
                text = str(e) if isinstance(e, VideoError) else f"No se ha podido guardar el vídeo: {getattr(e, 'strerror', None) or e}."
                self._tell(state=FAILED, stage="", error=text)

    def _once(self) -> str:
        jid = uuid.uuid4().hex[:8]
        d = os.path.join(jobs_dir(self.cfg), jid)
        part = f"{self.out[:-len(self.ext)] if self.ext else self.out}.{jid}.part{self.ext}"
        _LIVE.add(jid)
        try:
            os.makedirs(d)
            job = os.path.join(d, "job.json")
            with open(job, "w", encoding="utf-8") as f:
                json.dump({"pid": os.getpid(), "part": part, "cfg": self.cfg, "size": self.size, "vbps": VIDEO_BPS,
                           "abps": AUDIO_BPS, **self._order()}, f, ensure_ascii=False)
            self._child(job)
            if self._stop.is_set():
                raise VideoError("Cancelado.")
            self._tell(stage="Comprobando el vídeo")
            bad = self._verify(part)
            if bad:
                return bad
            if self._stop.is_set():
                raise VideoError("Cancelado.")
            FE.finish("video", self._outputs(part))         # la puerta de todos: si aún no cabe, lo reduce o no sale
            self.path = self._finish(part)
            return ""
        finally:
            _drop(part)
            _drop(d)
            _LIVE.discard(jid)

    def _child(self, job: str) -> None:
        """Lanza el otro proceso y lee lo que va diciendo en `estado.jsonl`: el .exe sin consola no tiene salida que leer."""
        cmd, cwd = command(job)
        d = os.path.dirname(job)
        news = os.path.join(d, NEWS)
        env = dict(os.environ, PYTHONUTF8="1")
        with open(news, "wb"), open(os.path.join(d, "salida.txt"), "wb") as log:
            p = self._proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        done, error, stalled, last, rest = False, "", False, time.monotonic(), b""
        try:
            with open(news, "rb") as f:
                while True:
                    over = p.poll() is not None             # antes de leer: lo último que dijo también cuenta
                    got = f.read()
                    if got:
                        last = time.monotonic()
                        *lines, rest = (rest + got).split(b"\n")
                        for line in lines:
                            msg = json.loads(line)
                            error, done = str(msg.get("error") or error), done or bool(msg.get("done"))
                            if "stage" in msg:
                                self._tell(stage=msg["stage"], progress=float(msg["progress"]))
                    if over:
                        break
                    if time.monotonic() - last > STALL_S:
                        stalled = True
                        p.kill()
                    self._stop.wait(0.1)
                    if self._stop.is_set():
                        p.kill()
                        p.wait()
        finally:
            if p.poll() is None:
                p.kill()
            p.wait()                                        # hasta que no acaba, Windows no deja borrar lo suyo
        if self._stop.is_set():
            return
        if error:
            raise VideoError(error)
        if stalled:
            raise VideoError("El vídeo se ha quedado parado y no se ha guardado. Vuelve a intentarlo.")
        if p.returncode or not done:
            raise VideoError("La parte que saca el vídeo se ha cerrado sola y no se ha guardado nada. Vuelve a intentarlo.")
