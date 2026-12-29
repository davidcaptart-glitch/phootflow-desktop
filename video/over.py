"""Una animación de MOTION encima del vídeo (QtGui, sin ventanas).

El proyecto guarda **una copia fija** de la animación tal como estaba al traerla (`proyectos/<id>/animaciones/<huella>.pfmotion`), y se acuerda de cuál
salió. Así nada cambia solo: si el original cambia se avisa, y deshacer vuelve de verdad a la de antes. La pinta el mismo pintor de MOTION, a la
medida exacta en que se ve: nunca se amplía."""
from __future__ import annotations

import hashlib
import json
import os

import cv2
import numpy as np
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QImage, QPainter

import motion.model as MM
import video.model as M
from video.model import VideoError

FOLDER = "animaciones"
_read: dict = {}                       # copia fija → animación (no cambia nunca: se llama como su huella)


def sig(doc: dict) -> str:
    """La huella de lo que se ve: ni el nombre ni la hora en que se guardó."""
    j = {k: v for k, v in MM.to_json(doc).items() if k not in ("id", "name", "created", "modified", "set_aside")}
    return hashlib.sha256(json.dumps(j, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:20]


def read(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            return MM.normalize(json.load(f))
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise VideoError(f"No se puede leer la animación «{os.path.basename(path)}».") from e


def keep(folder: str, path: str) -> dict:
    """Guarda en `folder` la animación de `path` como está ahora. Devuelve su ficha para `ops.add_media`."""
    doc = read(path)
    if not MM.frames(doc):
        raise VideoError("Esa animación está vacía.")
    s = sig(doc)
    p = os.path.join(folder, s + MM.EXT)
    if not os.path.isfile(p):
        os.makedirs(folder, exist_ok=True)
        with open(p + ".part", "w", encoding="utf-8") as f:
            json.dump(MM.to_json(doc), f, ensure_ascii=False)
        os.replace(p + ".part", p)
    st = os.stat(p)
    return {"kind": "motion", "path": p, "own": s + MM.EXT, "orig": os.path.abspath(path), "sig": s, "name": doc["name"], "w": doc["w"], "h": doc["h"],
            "duration": MM.duration(doc), "size": st.st_size, "mtime": st.st_mtime}


_seen: dict = {}


def state(m: dict) -> str:
    """El original de esa copia: ok · changed · missing (no está o no se lee; la copia sigue valiendo)."""
    try:
        st = os.stat(m["orig"])
        key = (st.st_size, st.st_mtime_ns)
        got = _seen.get(m["orig"])
        if got is None or got[0] != key:
            got = _seen[m["orig"]] = (key, sig(read(m["orig"])))
        return "ok" if got[1] == m["sig"] else "changed"
    except (OSError, KeyError, VideoError):
        return "missing"


def load(m: dict) -> dict:
    if m["path"] not in _read:
        if len(_read) > 40:
            _read.clear()
        _read[m["path"]] = read(m["path"])
    return _read[m["path"]]


def photos(m: dict) -> list[str]:
    """Las fotos que la animación necesita: van por referencia, como en MOTION."""
    return [c["content"]["path"] for c in load(m)["layers"] if c["kind"] == "el" and c["content"]["type"] == "image" and c["content"].get("path")]


def lost(doc: dict) -> list[str]:
    """Las fotos de las animaciones puestas que no se encuentran."""
    out = []
    for mid in M.used_media(doc):
        m = doc["media"][mid]
        if m["kind"] == "motion" and M.media_state(m) == "ok":
            out += [p for p in photos(m) if not os.path.isfile(p) and p not in out]
    return out


def box(m: dict, place: dict, w: float, h: float) -> tuple[float, float, float, float]:
    """Dónde cae en un vídeo de `w`×`h`: entera y centrada, y desde ahí lo que diga `place`."""
    k = min(w / m["w"], h / m["h"]) * place["size"]
    a, b = m["w"] * k, m["h"] * k
    return w * place["x"] - a / 2, h * place["y"] - b / 2, a, b


def local(c: dict, t) -> float:
    return float(c["in"] + (t - c["start"]))


class Overlays:
    """Pinta las animaciones de un montaje. Uno por hilo, como `motion.paint.Painter`."""

    def __init__(self):
        self.painters: dict = {}
        self.photos = None                             # las mismas fotos para todas

    def painter(self, path: str):
        import motion.paint as MP
        if path not in self.painters:
            while len(self.painters) >= 4:
                self.painters.pop(next(iter(self.painters)))
            if self.photos is None:
                self.photos = MP.photo_cache()
            self.painters[path] = MP.Painter(self.photos)
        return self.painters[path]

    def put(self, a: np.ndarray, doc: dict, c: dict, t, k: float) -> np.ndarray:
        """`a` (BGR) con la animación encima; `k` = lo que lleva de su entrada o salida suave."""
        h, w = a.shape[:2]
        m = doc["media"][c["media"]]
        b = cv2.cvtColor(a, cv2.COLOR_BGR2BGRA)
        img = QImage(b.data, w, h, w * 4, QImage.Format.Format_RGB32)
        p = QPainter(img)
        try:
            self.paint(p, (w, h), m, c, t, k)
        finally:
            p.end()
        return cv2.cvtColor(b, cv2.COLOR_BGRA2BGR)

    def paint(self, p: QPainter, size: tuple[int, int], m: dict, c: dict, t, k: float = 1.0) -> None:
        if k <= 0:
            return
        mdoc, pt = load(m), self.painter(m["path"])
        x, y, rw, _rh = box(m, c["place"], *size)
        if k >= 1:
            pt.paint(p, size, mdoc, local(c, t), x, y, rw / mdoc["w"])
            return
        sheet = QImage(*size, QImage.Format.Format_ARGB32_Premultiplied)      # se apaga entera, no pieza a pieza
        sheet.fill(Qt.transparent)
        q = QPainter(sheet)
        pt.paint(q, size, mdoc, local(c, t), x, y, rw / mdoc["w"])
        q.end()
        p.setOpacity(k)
        p.drawImage(0, 0, sheet)
        p.setOpacity(1.0)

    def hit(self, m: dict, c: dict, t, r: QRectF, pos) -> bool:
        """¿Hay algo de la animación en ese punto? `r` = dónde se ve el vídeo."""
        mdoc = load(m)
        x, y, rw, _rh = box(m, c["place"], r.width(), r.height())
        k = rw / mdoc["w"]
        u, v = (pos.x() - r.x() - x) / k, (pos.y() - r.y() - y) / k
        if not (0 <= u <= mdoc["w"] and 0 <= v <= mdoc["h"]):
            return False
        return bool(mdoc["bg"]) or bool(self.painter(m["path"]).hit(mdoc, local(c, t), u, v, 4 / k))
