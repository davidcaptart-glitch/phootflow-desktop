"""Una foto que llega: comprobar que está entera y quitarle la ubicación y todo lo que no hace falta (sin Qt).

    data, info = clean(bytes)       # JPEG con los mismos píxeles; solo quedan la orientación, la focal y la hora

De un JPEG no se vuelve a comprimir nada: se copian sus trozos de imagen y se dejan fuera los demás (EXIF, XMP, notas del fabricante y el vídeo
que algunos móviles pegan detrás, que también puede llevar la ubicación).
"""
from __future__ import annotations

import io

import cv2
import numpy as np

from scan.cameras import ScanError

LEAST = 640                                  # px del lado largo
MOST_BYTES = 80_000_000
KEEP_IFD0, KEEP_EXIF = (0x0112,), (0xA405, 0x920A, 0x9003)       # orientación; focal equivalente, focal y hora
EXTS = (".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".heic", ".heif", ".hif")


class BadPhoto(ScanError):
    pass


def segments(b: bytes) -> list[tuple[int, int, int]]:
    """(marca, desde, hasta) de cada trozo del JPEG, hasta el final de la imagen. Los datos van dentro de su SOS."""
    if b[:2] != b"\xff\xd8":
        raise BadPhoto("no es un JPEG")
    out, i, n = [], 2, len(b)
    while True:
        while i < n and b[i] == 0xFF and i + 1 < n and b[i + 1] == 0xFF:
            i += 1
        if i + 4 > n and not (i + 2 <= n and b[i:i + 2] == b"\xff\xd9"):
            raise BadPhoto("está cortada")
        if b[i] != 0xFF:
            raise BadPhoto("está dañada")
        m = b[i + 1]
        if m == 0xD9:
            out.append((m, i, i + 2))
            return out
        size = int.from_bytes(b[i + 2:i + 4], "big")
        j = i + 2 + size
        if size < 2 or j > n:
            raise BadPhoto("está cortada")
        if m == 0xDA:
            while True:
                j = b.find(b"\xff", j)
                if j < 0 or j + 1 >= n:
                    raise BadPhoto("está cortada")
                if b[j + 1] == 0 or 0xD0 <= b[j + 1] <= 0xD7:
                    j += 2
                elif b[j + 1] == 0xFF:
                    j += 1
                else:
                    break
        out.append((m, i, j))
        i = j


def _exif(im) -> bytes:
    from PIL import Image
    try:
        old = im.getexif()
        new = Image.Exif()
        for t in KEEP_IFD0:
            if t in old:
                new[t] = old[t]
        sub = {t: v for t, v in old.get_ifd(0x8769).items() if t in KEEP_EXIF}
        if sub:
            new.get_ifd(0x8769).update(sub)
        return new.tobytes() if len(new) or sub else b""
    except Exception:  # noqa: BLE001 — unos datos raros no estropean la foto: se quedan fuera
        return b""


def clean(data: bytes) -> tuple[bytes, dict]:
    """La foto limpia y sus datos {"w", "h", "f35"}. Lanza `BadPhoto` con el motivo si no sirve."""
    from PIL import Image
    if not data:
        raise BadPhoto("está vacía")
    if len(data) > MOST_BYTES:
        raise BadPhoto("es demasiado grande")
    if data[4:8] == b"ftyp":
        try:
            import pillow_heif
            pillow_heif.register_heif_opener()
        except ImportError:
            raise BadPhoto("es HEIC y este equipo no lo lee; en el móvil, elige «Más compatible»") from None
    try:
        im = Image.open(io.BytesIO(data))
        kind = im.format
        if kind not in ("JPEG", "MPO", "PNG", "WEBP", "TIFF", "HEIF", "AVIF"):
            raise BadPhoto("no es una foto")
        if im.width * im.height > 250_000_000:
            raise BadPhoto("es demasiado grande")
        exif = _exif(im)
        if kind in ("JPEG", "MPO"):
            keep = [data[a:b] for m, a, b in segments(data) if not (0xE1 <= m <= 0xEF and m != 0xEE) and m != 0xFE]      # JFIF y Adobe se quedan: dicen cómo leer el color
            app = b"Exif\0\0" + exif.removeprefix(b"Exif\0\0") if exif else b""
            head = b"\xff\xe1" + (len(app) + 2).to_bytes(2, "big") + app if app else b""
            out = b"\xff\xd8" + head + b"".join(keep)
        else:
            f = io.BytesIO()
            im.convert("RGB").save(f, "JPEG", quality=96, subsampling=0, exif=exif)
            out = f.getvalue()
    except BadPhoto:
        raise
    except Exception:  # noqa: BLE001 — Pillow lanza de todo con un archivo roto
        raise BadPhoto("no se puede abrir") from None
    a = cv2.imdecode(np.frombuffer(out, np.uint8), cv2.IMREAD_REDUCED_COLOR_4)               # leerla entera: una cortada a mitad también se nota aquí
    if a is None:
        raise BadPhoto("no se puede abrir")
    with Image.open(io.BytesIO(out)) as im:
        w, h = im.size
        f35 = im.getexif().get_ifd(0x8769).get(0xA405) or 0
    if max(w, h) < LEAST:
        raise BadPhoto("es demasiado pequeña")
    return out, {"w": w, "h": h, "f35": float(f35)}
