"""La mezcla de sonido de VIDEO, sin Qt: 48 kHz, dos canales. La usan la vista y el vídeo que se saca.

El sonido de cada archivo se saca una vez (`sound_qt.decode`) a una copia sin comprimir en la caché del programa
(`cache_path`); `Mixer.render` coge de ahí las muestras justas de cada instante, así que cortar o mover no obliga a nada."""
from __future__ import annotations

import hashlib
import os
from fractions import Fraction as F

import numpy as np

import video.model as M

RATE = 48000
CACHE_MB = 4000


def at(t) -> int:
    """La muestra del instante `t`."""
    return int((M.T(t) * RATE + F(1, 2)) // 1)


def cache_dir(cfg: str) -> str:
    d = os.path.join(cfg, "video", "cache", "sonido")
    os.makedirs(d, exist_ok=True)
    return d


def cache_path(cfg: str, path: str) -> str:
    """Dónde va el sonido de ese archivo. Si el archivo cambia, es otro. Vacío = se ha mirado y no tiene sonido."""
    return os.path.join(cache_dir(cfg), name_of(path) + ".pcm")


def name_of(path: str) -> str:
    """El nombre en la caché: cambia si cambia el archivo."""
    st = os.stat(path)
    k = f"{os.path.normcase(os.path.abspath(path))}|{st.st_size}|{st.st_mtime_ns}"
    return hashlib.sha256(k.encode("utf-8")).hexdigest()[:32]


def prune(cfg: str, keep=(), limit_mb: float = CACHE_MB, d: str = "") -> None:
    """Quita lo que hace más que no se usa, hasta caber. Es caché: se vuelve a sacar del archivo."""
    d = d or cache_dir(cfg)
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
        if total <= limit_mb * 1e6:
            break
        if os.path.normcase(p) not in keep:
            try:
                os.remove(p)
                total -= size
            except OSError:
                pass


def needed(doc: dict) -> list[dict]:
    """Los archivos cuyo sonido se oye en el vídeo (una vez cada uno)."""
    ids = []
    for t in doc["tracks"]:
        if t["kind"] == "title" or t["mute"] or not t["volume"]:
            continue
        for c in t["clips"]:
            if doc["media"][c["media"]]["kind"] != "photo" and c["volume"] > 0 and c["media"] not in ids:
                ids.append(c["media"])
    return [doc["media"][i] for i in ids]


PEAKS = 100                 # picos por segundo de la onda
DUCK, RAMP = 0.25, F(2, 5)  # a cuánto baja la música cuando se habla (−12 dB) y en cuánto tiempo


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


def talks(doc: dict) -> list[tuple[int, int]]:
    """Dónde se habla, en muestras: los trozos marcados «Aquí se habla» y las voces añadidas."""
    out = []
    for t in doc["tracks"]:
        if t["kind"] == "title" or t["mute"] or not t["volume"]:
            continue
        for c in t["clips"]:
            if (c.get("voice") or c.get("role") == "voice") and c["volume"] > 0 and doc["media"][c["media"]]["kind"] != "photo":
                out.append((at(c["start"]), at(M.end(c))))
    return out


def duck(k: np.ndarray, spans: list[tuple[int, int]]) -> np.ndarray | float:
    """Lo que baja la música en las muestras `k`: ya está abajo cuando se empieza a hablar."""
    r, down = at(RAMP), None
    for a, b in spans:
        if a - r < k[-1] and b + r > k[0]:
            v = np.clip(np.minimum((k - (a - r)) / r, ((b + r) - k) / r), 0, 1)
            down = v if down is None else np.maximum(down, v)
    return 1.0 if down is None else (1 - (1 - DUCK) * down).astype(np.float32)


class Mixer:
    """`pcm(ficha)` → int16 (n, 2) del archivo entero, o None si no tiene sonido o aún no está."""

    def __init__(self, pcm):
        self.pcm = pcm

    @classmethod
    def cached(cls, cfg: str) -> "Mixer":
        """Con lo que ya hay en la caché, sin cargarlo entero en memoria."""
        got: dict = {}

        def pcm(m):
            try:
                p = cache_path(cfg, m["path"])
                if p not in got:
                    n = os.path.getsize(p) // 4
                    a = np.memmap(p, np.int16, "r", shape=(n, 2)) if n else None
                    got[p] = a
                return got[p]
            except OSError:
                return None
        return cls(pcm)

    def render(self, doc: dict, a: int, n: int) -> np.ndarray:
        """`n` muestras desde la `a`: int16 (n, 2). Pedirlo a trozos o de una vez da lo mismo."""
        out = np.zeros((n, 2), np.float32)
        spans = talks(doc)
        for t in doc["tracks"]:
            if t["kind"] == "title" or t["mute"] or not t["volume"]:
                continue
            steps = M.transitions(t) if t.get("magnetic") else [F(0)] * len(t["clips"])
            for i, c in enumerate(t["clips"]):
                m = doc["media"][c["media"]]
                s0, s1 = at(c["start"]), at(M.end(c))
                x0, x1 = max(a, s0), min(a + n, s1)
                if x1 <= x0 or m["kind"] == "photo" or c["volume"] <= 0:
                    continue
                src = self.pcm(m)
                if src is None:
                    continue
                p0 = at(c["in"]) + x0 - s0
                part = np.asarray(src[p0:p0 + x1 - x0], np.float32)
                if not len(part):
                    continue
                k = np.arange(x0, x0 + len(part))
                g = np.full(len(part), c["volume"] * t["volume"], np.float32)
                if spans and c.get("role") == "music":
                    g *= duck(k, spans)
                fi, fo = at(c["fade_in"]), at(c["fade_out"])
                if fi:
                    g *= np.clip((k - s0) / fi, 0, 1)
                if fo:
                    g *= np.clip((s1 - k) / fo, 0, 1)
                if steps[i]:                                         # el paso: uno sube y el otro baja sin hundirse
                    g *= np.sin(np.clip((k - s0) / at(steps[i]), 0, 1) * np.pi / 2)
                if i + 1 < len(steps) and steps[i + 1]:
                    g *= np.sin(np.clip((s1 - k) / at(steps[i + 1]), 0, 1) * np.pi / 2)
                out[x0 - a:x0 - a + len(part)] += part * g[:, None]
        return limit(out)


def limit(x: np.ndarray) -> np.ndarray:
    """A 16 bits sin que la suma de varios sonidos cruja: por encima del 80 % se aplasta suave."""
    top = 32767.0
    y = np.abs(x) / top
    if y.max(initial=0) > 0.8:
        x = np.where(y > 0.8, np.sign(x) * top * (0.8 + 0.2 * np.tanh((y - 0.8) / 0.2)), x)
    return np.clip(np.rint(x), -32768, 32767).astype(np.int16)
