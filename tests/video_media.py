"""Vídeos, fotos y sonidos dibujados para las pruebas de VIDEO: nada de personas ni de archivos de nadie."""
import os
import struct
import wave

import cv2
import numpy as np


def number(a) -> int:
    """El número de imagen que lleva pintado arriba en 12 cuadros."""
    h, w = a.shape[:2]
    b = w / 12
    return sum(int(a[int(h * 0.02):int(h * 0.08), int(i * b + b * 0.3):int(i * b + b * 0.7)].mean() > 127) << i for i in range(12))


def draw(k: int, w: int, h: int, color=(60, 90, 160)):
    a = np.full((h, w, 3), color, np.uint8)
    a[:, :, 1] = np.linspace(40, 200, w, dtype=np.uint8)
    b = w / 12
    for i in range(12):
        a[0:int(h * 0.1), int(i * b):int((i + 1) * b)] = 255 if k >> i & 1 else 0
    return a


def video(path: str, n: int = 50, fps: float = 25, size=(320, 180), color=(60, 90, 160)) -> str:
    wr = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
    assert wr.isOpened()
    for k in range(n):
        wr.write(draw(k, *size, color))
    wr.release()
    return path


def photo(path: str, w: int = 640, h: int = 480, color=(200, 60, 40)) -> str:
    from PIL import Image
    Image.new("RGB", (w, h), color).save(path, quality=95)
    return path


def tone(path: str, seconds: float = 2.0, hz: float = 440, level: float = 0.5, rate: int = 48000) -> str:
    x = np.sin(np.arange(int(seconds * rate)) * 2 * np.pi * hz / rate) * level * 32767
    with wave.open(path, "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes(np.repeat(x.astype("<i2")[:, None], 2, 1).tobytes())
    return path


def with_colr(path: str, matrix: int) -> str:
    """Le añade al MP4 la nota de con qué matriz va el color (como la ponen las cámaras), solo para leerla."""
    out = path[:-4] + f"_m{matrix}.mp4"
    with open(path, "rb") as f:
        b = f.read()
    i = b.index(b"moov") - 4
    n = struct.unpack(">I", b[i:i + 4])[0]
    box = struct.pack(">I4s4sHHHB", 19, b"colr", b"nclx", 1, 1, matrix, 0)
    with open(out, "wb") as f:
        f.write(b[:i] + struct.pack(">I", n + len(box)) + b[i + 4:i + n] + box + b[i + n:])
    return out


def folder(*p) -> str:
    os.makedirs(os.path.join(*p), exist_ok=True)
    return os.path.join(*p)
