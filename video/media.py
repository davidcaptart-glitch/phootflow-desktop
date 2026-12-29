"""Leer vídeos y fotos para VIDEO, sin Qt y sin tocar los archivos.

`probe(ruta)` = la ficha para el proyecto. `Reader(ruta).at(t)` = la imagen que se ve en el segundo `t` del archivo, por su
hora de verdad (los móviles graban con imágenes por segundo variables: contar imágenes no vale).

**Color:** OpenCV descodifica todo como BT.601 y los vídeos HD van en BT.709: un rojo 208,40,40 salía 190,17,37. `matrix_of` lee del
propio archivo cuál es (si no lo dice, HD = 709, como hacen los reproductores) y `Reader` lo corrige."""
from __future__ import annotations

import os
import struct
from fractions import Fraction as F

import cv2
import numpy as np

import video.model as M
from video.model import VideoError

VIDEO_EXT = (".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".mts", ".m2ts")
AUDIO_EXT = (".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".aif", ".aiff")
AHEAD = 1.5                 # s hacia delante que sale más barato leer seguido que saltar
EPS = 0.0005                # s: las horas del contenedor vienen redondeadas


def kind_of(path: str) -> str:
    """video · audio · photo · "" (no se puede poner en un vídeo)."""
    e = os.path.splitext(path)[1].lower()
    if e in VIDEO_EXT:
        return "video"
    if e in AUDIO_EXT:
        return "audio"
    import engine as E
    return "photo" if e in E.IMG_EXT or e in E.RAW_EXT else ""


def _moov(path: str) -> bytes:
    """El índice de un MP4 o MOV, sin leer el vídeo."""
    try:
        with open(path, "rb") as f:
            size = os.fstat(f.fileno()).st_size
            at = 0
            while at + 8 <= size:
                f.seek(at)
                h = f.read(16)
                n, kind = struct.unpack(">I4s", h[:8])
                if n == 1 and len(h) == 16:
                    n = struct.unpack(">Q", h[8:])[0]
                elif n == 0:
                    n = size - at
                if n < 8:
                    break
                if kind == b"moov":
                    f.seek(at)
                    return f.read(min(n, 64 << 20))
                at += n
    except (OSError, struct.error):
        pass
    return b""


def matrix_of(path: str, h: int) -> int:
    """601, 709 o 2020: cómo está escrito el color."""
    b = _moov(path)
    i = b.find(b"colr")
    if i > 0 and b[i + 4:i + 8] in (b"nclx", b"nclc") and len(b) >= i + 14:
        m = struct.unpack(">H", b[i + 12:i + 14])[0]
        if m in (1, 5, 6, 9):
            return {1: 709, 9: 2020}.get(m, 601)
    return 709 if h >= 720 else 601


def _to_rgb_fix(matrix: int) -> np.ndarray | None:
    """BGR leído como 601 → BGR de verdad."""
    if matrix == 601:
        return None
    kr, kb = {709: (0.2126, 0.0722), 2020: (0.2627, 0.0593)}[matrix]

    def enc(kr, kb):
        y = np.array([kr, 1 - kr - kb, kb])
        return np.stack([y, (np.array([0, 0, 1]) - y) / (2 * (1 - kb)), (np.array([1, 0, 0]) - y) / (2 * (1 - kr))])
    fix = np.linalg.inv(enc(kr, kb)) @ enc(0.299, 0.114)
    return fix[::-1, ::-1].astype(np.float32)


class Reader:
    """Un vídeo abierto. No se comparte entre hilos."""

    def __init__(self, path: str):
        self.path = path
        self.cap = cv2.VideoCapture(path)
        ok = self.cap.isOpened()
        self.fps = float(self.cap.get(cv2.CAP_PROP_FPS) or 0) if ok else 0.0
        self.fps = self.fps if 1 <= self.fps <= 1000 else 30.0
        self.count = max(0, int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)) if ok else 0
        self.cur = self.next = None                 # (hora, imagen)
        if ok:
            self._fill()
        if self.cur is None:
            self.cap.release()
            raise VideoError(f"No se puede leer «{os.path.basename(path)}». Puede estar dañado o ser de un tipo que este equipo no abre.")
        self.h, self.w = self.cur[1].shape[:2]
        self.first = self.cur[0]
        self.fix = _to_rgb_fix(matrix_of(path, min(self.w, self.h)))
        self._fixed = None                          # (hora, imagen con el color bueno)

    def close(self) -> None:
        self.cap.release()

    def _read(self):
        ok, a = self.cap.read()
        return (float(self.cap.get(cv2.CAP_PROP_POS_MSEC)) / 1000.0, a) if ok and a is not None else None

    def _fill(self) -> None:
        self.cur = self._read()
        self.next = self._read() if self.cur else None

    def _seek(self, t: float) -> None:
        back = 0.0
        while True:
            to = max(0.0, t - back)
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, int(to * self.fps + 0.01)))
            self._fill()
            if (self.cur is not None and self.cur[0] <= t + EPS) or to <= 0:
                break
            back = back * 3 + 0.5                   # se pasó (imágenes por segundo variables) o cayó tras el final
        if self.cur is None:                        # ni al principio: se vuelve a abrir
            self.cap.release()
            self.cap = cv2.VideoCapture(self.path)
            self._fill()

    def pos(self) -> float:
        return self.cur[0] - self.first if self.cur else 0.0

    def at(self, t: float) -> np.ndarray:
        """BGR de la imagen que se ve en `t` (s desde la primera). Pasado el final, la última. No se modifica."""
        t = float(t) + self.first
        if self.cur is None or t < self.cur[0] - EPS or t > self.cur[0] + AHEAD:
            if self.cur is None or t < self.cur[0] - EPS or self.next is not None:
                self._seek(t)
        while self.next is not None and self.next[0] <= t + EPS:
            self.cur, self.next = self.next, self._read()
        if self.cur is None:
            raise VideoError(f"«{os.path.basename(self.path)}» se ha dejado de poder leer.")
        if self.fix is None:
            return self.cur[1]
        if self._fixed is None or self._fixed[0] != self.cur[0]:
            self._fixed = (self.cur[0], cv2.transform(self.cur[1], self.fix))
        return self._fixed[1]


def _taken(path: str) -> float | None:
    import engine as E
    ph = E.Photo(path=path)
    E.read_meta(ph)                                 # sin fecha se ordena detrás
    return ph.when.timestamp() if ph.when else None


def _video_taken(path: str) -> float | None:
    """La fecha de grabación que guarda el propio MP4 (cuenta desde 1904, en hora universal)."""
    b = _moov(path)
    i = b.find(b"mvhd")
    if i < 0 or len(b) < i + 20:
        return None
    v = struct.unpack(">Q", b[i + 8:i + 16])[0] if b[i + 4] == 1 else struct.unpack(">I", b[i + 8:i + 12])[0]
    v -= 2082844800
    return float(v) if v > 631152000 else None      # antes de 1990 es que no lo puso


def probe(path: str) -> dict:
    """La ficha del archivo para `ops.add_media`. Lanza `VideoError` si no se puede usar."""
    path = os.path.abspath(path)
    kind = kind_of(path)
    if not kind:
        raise VideoError(f"«{os.path.basename(path)}» no es un vídeo, una foto ni un sonido.")
    try:
        st = os.stat(path)
    except OSError:
        raise VideoError(f"No se encuentra «{os.path.basename(path)}».") from None
    rec = {"kind": kind, "path": path, "name": os.path.basename(path), "size": st.st_size, "mtime": st.st_mtime,
           "duration": F(0)}
    if kind == "video":
        r = Reader(path)
        try:
            last = None
            if r.count:
                r.at(max(0.0, (r.count - 1) / r.fps))
                while r.next is not None:
                    r.cur, r.next = r.next, r._read()
                last = r.pos()
            if last is None:
                raise VideoError(f"«{rec['name']}» no dice cuánto dura.")
            rec.update(w=r.w, h=r.h, fps=round(r.fps, 3), duration=M.near(last + 1 / r.fps), taken=_video_taken(path))
        finally:
            r.close()
    elif kind == "photo":
        a = load_photo(path, 512)
        rec.update(w=int(a.shape[1]), h=int(a.shape[0]), taken=_taken(path))
    return rec


def load_photo(path: str, side: int) -> np.ndarray:
    """La foto (también RAW, revelada como en Graphics) en BGR, con su lado mayor ≤ `side`."""
    import graphics_engine as G
    a = G.load_rgb(path, side)
    if a is None:
        raise VideoError(f"No se puede leer la foto «{os.path.basename(path)}».")
    if a.shape[2] == 4:
        k = a[..., 3:].astype(np.uint16)
        a = ((a[..., :3] * k + 127) // 255).astype(np.uint8)       # lo transparente, negro
    return cv2.cvtColor(np.ascontiguousarray(a), cv2.COLOR_RGB2BGR)
