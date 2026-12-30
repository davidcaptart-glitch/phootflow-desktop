"""El sonido de los archivos, ya sacado y guardado en la caché, sin Qt: dónde está, su onda y limpiar lo que no se usa. Quien lo saca es `sound_core.read_qt`.
La caché es una sola para VIDEO, MUSIC y PODCAST: un archivo que está en dos sitios se lee una vez."""
from __future__ import annotations

import hashlib
import os

import numpy as np

from sound_core import RATE

CACHE_MB = 4000
READ = "2"                  # cambia si cambia la forma de leer: lo de antes se vuelve a sacar (1 → 2: lo de un solo canal salía 3 dB más bajo)
PEAKS = 100                 # picos por segundo de la onda


class SoundError(ValueError):
    """Lo que no se puede leer, dicho para la persona."""


def cache_dir(cfg: str) -> str:
    d = os.path.join(cfg, "video", "cache", "sonido")
    os.makedirs(d, exist_ok=True)
    return d


def cache_path(cfg: str, path: str) -> str:
    """Dónde va el sonido de ese archivo. Si el archivo cambia, es otro. Vacío = se ha mirado y no tiene sonido."""
    return os.path.join(cache_dir(cfg), stem(path) + ".pcm")


def name_of(path: str) -> str:
    """El nombre en la caché: cambia si cambia el archivo."""
    st = os.stat(path)
    k = f"{os.path.normcase(os.path.abspath(path))}|{st.st_size}|{st.st_mtime_ns}"
    return hashlib.sha256(k.encode("utf-8")).hexdigest()[:32]


def stem(path: str) -> str:
    """El principio del nombre de lo que se saca del sonido de ese archivo: también cambia si cambia la forma de leerlo."""
    return f"r{READ}-{name_of(path)}"


def settle(tmp: str, out: str) -> None:
    """Lo recién sacado, a su sitio. La ventana y el proceso que exporta pueden leer el mismo archivo a la vez: si el otro ha acabado antes y ya lo usa,
    Windows no deja sustituirlo; es lo mismo, y vale el suyo."""
    try:
        os.replace(tmp, out)
    except PermissionError:
        if not os.path.exists(out) or os.path.getsize(out) != os.path.getsize(tmp):
            raise


def prune(cfg: str, keep=(), limit_mb: float = CACHE_MB, d: str = "") -> None:
    """Quita lo que hace más que no se usa, hasta caber, y lo leído de una forma anterior. Es caché: se vuelve a sacar del archivo."""
    sound, d = not d, d or cache_dir(cfg)
    keep = {os.path.normcase(p) for p in keep}
    files = []
    for n in os.listdir(d):
        p = os.path.join(d, n)
        try:
            st = os.stat(p)
        except OSError:
            continue
        files.append((max(st.st_mtime, st.st_atime), st.st_size, p))
    total = sum(f[1] for f in files)
    for _w, size, p in sorted(files):
        old = sound and not os.path.basename(p).startswith(f"r{READ}-")
        if total <= limit_mb * 1e6 and not old:
            continue
        if os.path.normcase(p) not in keep:
            try:
                os.remove(p)
                total -= size
            except OSError:
                pass


def peaks(path: str) -> np.ndarray:
    """La onda de un sonido ya sacado: el pico de cada centésima, 0–1."""
    n = os.path.getsize(path) // 4
    if not n:
        return np.zeros(0, np.float32)
    a, step = np.memmap(path, np.int16, "r", shape=(n, 2)), RATE // PEAKS
    out = np.empty(-(-n // step), np.float32)
    for i in range(0, len(out), 6000):                       # un minuto cada vez
        b = np.abs(np.asarray(a[i * step:(i + 6000) * step], np.int32)).max(1)
        m = -(-len(b) // step)
        out[i:i + m] = np.maximum.reduceat(b, np.arange(m) * step)
    return out / 32768
