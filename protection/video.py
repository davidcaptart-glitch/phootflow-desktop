"""Copia protegida de un vídeo, sin Qt: lo mismo que `renditions` hace con una imagen, fotograma a fotograma.

    out = render(src, perfil, "copia.mp4", fields={…}, progress=fn, check=fn)     # {path, width, height, frames, profile, marked}

Reducida al `max_px` del perfil (nunca ampliada) y con su marca quemada en cada fotograma; sin sonido ni metadatos. El
original no se toca y se escribe aparte: si algo falla o se para (`check` lanza), no queda nada a medias. No hay caché: la
borra quien la pide.
"""
from __future__ import annotations

import os

import numpy as np

from protection import watermark as WM
from protection.profiles import clean_profile
from protection.renditions import RenditionError

READABLE = (".mp4", ".mov", ".m4v")


def _size(w: int, h: int, max_px: int) -> tuple[int, int]:
    """Con lados pares, que es lo que admite el vídeo."""
    k = min(1.0, max_px / max(w, h)) if max_px else 1.0
    return tuple(max(2, int(v * k) // 2 * 2) for v in (w, h))


def _mark(size, marks, fields) -> tuple[np.ndarray, np.ndarray] | None:
    """(lo que suma la marca, lo que deja pasar) en BGR: se pinta una vez, sobre negro y sobre blanco, y vale para todos."""
    w, h = size
    black = np.zeros((h, w, 3), np.uint8)
    add = WM.apply(black, marks, fields)[..., ::-1]
    if not add.any() and not (WM.apply(black + 255, marks, fields) < 255).any():
        return None
    keep = WM.apply(black + 255, marks, fields)[..., ::-1].astype(np.float32) - add
    return add.astype(np.float32), np.clip(keep / 255.0, 0, 1)


def render(src: str, profile: dict, out: str, fields: dict | None = None, progress=None, check=None) -> dict:
    import cv2
    if not os.path.isfile(src):
        raise RenditionError("No existe el archivo.")
    profile = clean_profile(profile)
    f = dict(fields or {})
    if not str(f.get("studio") or "").strip():
        f["studio"] = "Vista previa"
    cap = cv2.VideoCapture(src)
    tmp, writer, n = out + ".part.mp4", None, 0
    try:
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) if cap.isOpened() else 0
        ok, a = cap.read()
        if not ok:
            raise RenditionError("No se puede leer el vídeo.")
        size = _size(a.shape[1], a.shape[0], profile["max_px"])
        mark = _mark(size, profile["marks"], f)
        if mark is None and any(m["mode"] != "none" and m["opacity"] > 0 for m in profile["marks"]):
            raise RenditionError("No se ha podido poner la marca en el vídeo.")          # nunca sale sin ella en silencio
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        fps = cap.get(cv2.CAP_PROP_FPS)
        writer = cv2.VideoWriter(tmp, cv2.VideoWriter_fourcc(*"mp4v"), fps if 1 <= fps <= 240 else 30.0, size)
        if not writer.isOpened():
            raise RenditionError("Este equipo no puede escribir vídeo MP4.")
        while ok:
            if check:
                check()
            if (a.shape[1], a.shape[0]) != size:
                a = cv2.resize(a, size, interpolation=cv2.INTER_AREA)
            if mark is not None:
                a = np.clip(a * mark[1] + mark[0] + 0.5, 0, 255).astype(np.uint8)
            writer.write(np.ascontiguousarray(a))
            n += 1
            if progress:
                progress(min(1.0, n / total) if total else 0.0)
            ok, a = cap.read()
        writer.release()
        writer = None
        if total and n < total * 0.98 or os.path.getsize(tmp) < 500:
            raise RenditionError("El vídeo no se ha podido copiar entero.")
        os.replace(tmp, out)
    finally:
        cap.release()
        if writer is not None:
            writer.release()
        if os.path.exists(tmp):
            os.remove(tmp)
    return {"path": out, "width": size[0], "height": size[1], "frames": n, "profile": profile["id"], "marked": mark is not None}
