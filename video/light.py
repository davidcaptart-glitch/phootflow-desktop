"""Copias ligeras de los vídeos grandes (4K) o en HDR, para verlos con soltura mientras se montan. Sin Qt.

Son caché (`<datos>/video/cache/ligeras`): misma duración y mismas horas, 1280 px como mucho y el color ya arreglado. **Al sacar el vídeo
se usa siempre el original**, y con la imagen parada también."""
from __future__ import annotations

import os

import cv2

import video.media as MD
import video.sound as S
from video.model import VideoError

SIDE, FPS, CACHE_MB = 1280, 30.5, 8000
BIG = 1920 * 1088 * 1.1


def folder(cfg: str) -> str:
    d = os.path.join(cfg, "video", "cache", "ligeras")
    os.makedirs(d, exist_ok=True)
    return d


def worth(m: dict) -> bool:
    return m["kind"] == "video" and ((m.get("w") or 0) * (m.get("h") or 0) > BIG or bool(m.get("hdr")))


def path_of(cfg: str, m: dict) -> str:
    return os.path.join(folder(cfg), S.name_of(m["path"]) + ".mp4")


def ready(cfg: str, m: dict) -> str:
    """La copia, si está hecha; si no, «»."""
    if not worth(m):
        return ""
    try:
        p = path_of(cfg, m)
    except OSError:
        return ""
    return p if os.path.isfile(p) else ""


def make(cfg: str, m: dict, stop=lambda: False) -> bool:
    """Hace la copia. `stop()` se pregunta en cada imagen (y puede hacer esperar): True = dejarlo, sin restos."""
    out = path_of(cfg, m)
    part = out[:-4] + f".{os.getpid()}.part.mp4"
    r = MD.Reader(m["path"])
    w = None
    try:
        fps = r.fps
        while fps > FPS:
            fps /= 2
        k = min(1.0, SIDE / max(r.w, r.h))
        size = (max(2, round(r.w * k / 2) * 2), max(2, round(r.h * k / 2) * 2))
        w = cv2.VideoWriter(part, cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
        if not w.isOpened():
            raise VideoError("No se puede preparar la copia ligera.")
        for i in range(max(1, round(float(m["duration"]) * fps))):
            if stop():
                return False
            w.write(cv2.resize(r.at(i / fps), size, interpolation=cv2.INTER_AREA))
        w.release()
        w = None
        MD.Reader(part).close()                        # se lee: vale
        os.replace(part, out)
        S.prune(cfg, [out], CACHE_MB, folder(cfg))
        return True
    finally:
        r.close()
        if w is not None:
            w.release()
        if os.path.isfile(part):
            os.remove(part)


def clean(cfg: str) -> None:
    """Restos de un cierre brusco."""
    for n in os.listdir(folder(cfg)):
        if n.endswith(".part.mp4") and f".{os.getpid()}." not in n:
            try:
                os.remove(os.path.join(folder(cfg), n))
            except OSError:
                pass
