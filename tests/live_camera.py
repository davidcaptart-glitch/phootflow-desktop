"""Simulador de cámara para las pruebas de `live/`: hace RAW y JPG sintéticos y los escribe como una cámara de verdad
(a trozos, en ráfaga, con cortes o reservando el tamaño final). El RAW es un DNG mínimo que LibRaw lee; lleva la
extensión que se pida (.ARW, .NEF) porque LibRaw mira el contenido. Nada de fotos reales."""
import datetime as dt
import io
import os
import struct
import time

import numpy as np
from PIL import Image

T0 = dt.datetime(2026, 5, 1, 18, 0, 0)


def scene(seed: int, w: int, h: int, blur: float = 0.0, dark: float = 1.0) -> np.ndarray:
    """Imagen sintética con detalle (RGB 0..1): fondo en degradado, manchas y grano; cambia con `seed`."""
    import cv2
    r = np.random.default_rng(seed)
    a = np.empty((h, w, 3), np.float32)
    a[:] = np.linspace(0.15, 0.55, w, dtype=np.float32)[None, :, None] * r.uniform(0.6, 1.0, 3).astype(np.float32)
    for _ in range(14):
        c = tuple(float(x) for x in r.uniform(0.05, 0.95, 3))
        p = (int(r.integers(0, w)), int(r.integers(0, h)))
        cv2.circle(a, p, int(r.integers(max(4, h // 30), h // 5)), c, -1)
    a += r.normal(0, 0.01, a.shape).astype(np.float32)
    if blur:
        a = cv2.GaussianBlur(a, (0, 0), blur)
    return np.clip(a * dark, 0, 1)


def share_develops(case) -> None:
    """Las cámaras de una prueba y de la siguiente hacen las mismas fotos: cada RAW se revela una vez y se da una copia. La
    clave es el contenido y todo lo que cambia el revelado, así que una foto distinta se revela de verdad."""
    import hashlib
    from unittest import mock
    import engine as E
    real = E._develop_raw

    def develop(path, half, rebuild, src="", clip=True):
        try:
            with open(path, "rb") as f:
                key = hashlib.sha256(f.read()).digest(), half, rebuild, src and os.path.splitext(src)[1], clip, E.CAMERA_PROFILE
        except OSError:
            return real(path, half, rebuild, src, clip)
        got = _DEVELOPED.get(key)
        if got is None:
            if len(_DEVELOPED) >= 1500:
                _DEVELOPED.clear()
            got = _DEVELOPED[key] = real(path, half, rebuild, src, clip).copy()
        return got.copy()

    clean = E._nlm                      # la limpieza de ruido: no toca lo que recibe

    def denoise(a, *args, **kw):
        key = hashlib.sha256(np.ascontiguousarray(a)).digest(), a.shape, a.dtype.str, repr((args, sorted(kw.items())))
        got = _DEVELOPED.get(key)
        if got is None:
            if len(_DEVELOPED) >= 1500:
                _DEVELOPED.clear()
            got = _DEVELOPED[key] = clean(a, *args, **kw).copy()
        return got.copy()
    for name, fn in (("_develop_raw", develop), ("_nlm", denoise)):
        p = mock.patch.object(E, name, fn)
        p.start()
        case.addCleanup(p.stop)


_DEVELOPED: dict = {}


def _exif(make, model, when, iso=400):
    ex = Image.Exif()
    ex[0x010F], ex[0x0110], ex[0x0132] = make, model, when.strftime("%Y:%m:%d %H:%M:%S")
    e = ex.get_ifd(0x8769)
    e[0x9003], e[0x9291], e[0x8827] = when.strftime("%Y:%m:%d %H:%M:%S"), f"{when.microsecond // 1000:03d}", iso
    e[0x829A], e[0x829D] = 0.005, 2.8
    return ex


def jpeg(img, make="SONY", model="ILCE-6700", when=T0, quality=88) -> bytes:
    b = io.BytesIO()
    Image.fromarray((img * 255).astype(np.uint8)).save(b, "JPEG", quality=quality, exif=_exif(make, model, when))
    return b.getvalue()


def raw(img, make="SONY", model="ILCE-6700", when=T0, iso=400) -> bytes:
    """DNG sin comprimir, mosaico RGGB de 16 bits, con sus EXIF."""
    lin = np.clip(img, 0, 1) ** 2.2
    h, w = lin.shape[0] // 2 * 2, lin.shape[1] // 2 * 2
    m = np.empty((h, w), np.float32)
    m[0::2, 0::2], m[0::2, 1::2] = lin[0:h:2, 0:w:2, 0], lin[0:h:2, 1:w:2, 1]
    m[1::2, 0::2], m[1::2, 1::2] = lin[1:h:2, 0:w:2, 1], lin[1:h:2, 1:w:2, 2]
    data = (512 + m * 15000).astype("<u2").tobytes()
    A = lambda s: (2, s.encode() + b"\0")                                            # noqa: E731
    S = lambda *v: (3, struct.pack(f"<{len(v)}H", *v))                               # noqa: E731
    L = lambda *v: (4, struct.pack(f"<{len(v)}I", *v))                               # noqa: E731
    R = lambda *v: (5, b"".join(struct.pack("<II", int(x * 10000), 10000) for x in v))   # noqa: E731
    SR = lambda *v: (10, b"".join(struct.pack("<ii", int(x * 10000), 10000) for x in v))  # noqa: E731
    size = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 10: 8}

    def ifd(tags, at):
        body, extra = b"", b""
        off = at + 2 + 12 * len(tags) + 4
        for t in sorted(tags):
            typ, v = tags[t]
            n = len(v) // size[typ]
            if len(v) <= 4:
                body += struct.pack("<HHI", t, typ, n) + v.ljust(4, b"\0")
            else:
                body += struct.pack("<HHII", t, typ, n, off + len(extra))
                extra += v + b"\0" * (len(v) % 2)
        return struct.pack("<H", len(tags)) + body + b"\0\0\0\0" + extra

    d = when.strftime("%Y:%m:%d %H:%M:%S")
    exif = ifd({0x829A: R(0.005), 0x829D: R(2.8), 0x8827: S(iso), 0x9003: A(d),
                0x9291: A(f"{when.microsecond // 1000:03d}")}, 8)
    at = 8 + len(exif)
    tags = {254: L(0), 256: L(w), 257: L(h), 258: S(16), 259: S(1), 262: S(32803), 271: A(make), 272: A(model),
            273: L(0), 274: S(1), 277: S(1), 278: L(h), 279: L(len(data)), 306: A(d), 33421: S(2, 2),
            33422: (1, bytes([0, 1, 1, 2])), 34665: L(8), 50706: (1, bytes([1, 4, 0, 0])), 50708: A(f"{make} {model}"),
            50714: S(512), 50717: L(15512), 50721: SR(0.7, -0.2, -0.05, -0.4, 1.2, 0.2, -0.05, 0.15, 0.6),
            50728: R(1, 1, 1), 50778: S(21)}
    off = at + len(ifd(tags, at))
    tags[273] = L(off)
    return struct.pack("<2sHI", b"II", 42, at) + exif + ifd(tags, at) + data


def write(path, data: bytes, chunks: int = 1, delay: float = 0.0, stop_at: float = 1.0, prealloc: bool = False,
          keep_open=None) -> None:
    """Escribe a trozos. `stop_at` < 1 = se corta ahí. `prealloc` = reserva antes el tamaño final (ceros), como el
    Explorador. `keep_open` = función que se llama con el archivo aún abierto."""
    n = len(data)
    with open(path, "wb") as f:
        if prealloc:
            f.truncate(n)
        for i in range(chunks):
            a, b = n * i // chunks, n * (i + 1) // chunks
            b = min(b, int(n * stop_at))
            if a >= b:
                break
            f.write(data[a:b])
            f.flush()
            if delay:
                time.sleep(delay)
        if keep_open:
            keep_open()


class Camera:
    """Una cámara: numeración propia, reloj propio y RAW + JPG con sus EXIF."""

    def __init__(self, folder, make="SONY", model="ILCE-6700", ext=".ARW", prefix="DSC", start=1, size=(960, 640),
                 seed=0, clock=T0):
        self.folder, self.make, self.model, self.ext = str(folder), make, model, ext
        self.prefix, self.n, self.size, self.seed, self.clock = prefix, start, size, seed, clock

    def shoot(self, gap: float = 10.0, blur: float = 0.0, dark: float = 1.0, same=False, raw_file=True,
              jpg_file=True) -> dict:
        """Una foto sin escribir: {name, when, raw, jpg}. `same` = el mismo encuadre que la anterior (ráfaga)."""
        if not same:
            self.seed += 1
        self.clock += dt.timedelta(seconds=gap)
        img = scene(self.seed, *self.size, blur=blur, dark=dark)
        name = f"{self.prefix}{self.n:05d}"
        self.n += 1
        return {"name": name, "when": self.clock,
                "raw": raw(img, self.make, self.model, self.clock) if raw_file else None,
                "jpg": jpeg(img, self.make, self.model, self.clock) if jpg_file else None}

    def paths(self, s: dict) -> tuple[str, str]:
        return os.path.join(self.folder, s["name"] + self.ext), os.path.join(self.folder, s["name"] + ".JPG")

    def save(self, s: dict, **kw) -> list[str]:
        """La deja en la carpeta (RAW y JPG, los que lleve)."""
        out = []
        for p, k in zip(self.paths(s), ("raw", "jpg")):
            if s[k] is not None:
                write(p, s[k], **kw)
                out.append(p)
        return out

    def take(self, **kw) -> list[str]:
        return self.save(self.shoot(**kw))
