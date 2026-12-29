"""La mezcla de sonido de VIDEO, sin Qt: 48 kHz, dos canales. La usan la vista y el vídeo que se saca.

El sonido de cada archivo se saca una vez (`sound_qt.decode`) a una copia sin comprimir en la caché del programa
(`cache_path`); `Mixer.render` coge de ahí las muestras justas de cada instante, así que cortar o mover no obliga a nada."""
from __future__ import annotations

import hashlib
import json
import os
from fractions import Fraction as F

import numpy as np

import sound_core.clean as SC
import sound_core.levels as SL
import video.model as M
from sound_core import RATE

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


def heard(doc: dict) -> list[dict]:
    """Las pistas que suenan: si alguna está en «Solo», solo esas; las calladas, nunca."""
    got = [t for t in doc["tracks"] if t["kind"] != "title"]
    if any(t.get("solo") for t in got):
        got = [t for t in got if t.get("solo")]
    return [t for t in got if not t["mute"] and t["volume"]]


def needed(doc: dict) -> list[dict]:
    """Los archivos cuyo sonido se oye en el vídeo (una vez cada uno)."""
    ids = []
    for t in heard(doc):
        for c in t["clips"]:
            if doc["media"][c["media"]]["kind"] != "photo" and c["volume"] > 0 and c["media"] not in ids:
                ids.append(c["media"])
    return [doc["media"][i] for i in ids]


def to_clean(doc: dict) -> list[tuple[dict, dict]]:
    """(ficha, ajustes) de lo que hay que limpiar para oír este vídeo, una vez cada pareja."""
    out = {}
    for t in heard(doc):
        for c in t["clips"]:
            m = doc["media"][c["media"]]
            if c.get("clean") and m["kind"] != "photo" and c["volume"] > 0:
                out[m["id"], SC.key(c["clean"])] = (m, c["clean"])
    return list(out.values())


def clean_path(cfg: str, path: str, how: dict) -> str:
    """Dónde va la copia limpia de ese archivo con esos ajustes. Es caché: el archivo no se toca."""
    return os.path.join(cache_dir(cfg), f"{name_of(path)}-{SC.key(how)}.pcm")


def make_clean(cfg: str, path: str, how: dict, progress=None, cancelled=None) -> str:
    """Hace la copia limpia si no está; el sonido del archivo ya tiene que estar sacado."""
    out, src = clean_path(cfg, path, how), cache_path(cfg, path)
    if os.path.exists(out):
        try:
            os.utime(out)
        except OSError:
            pass
        return out
    n = os.path.getsize(src) // 4
    tmp = f"{out}.{os.getpid()}.part"
    try:
        SC.clean(np.memmap(src, np.int16, "r", shape=(n, 2)) if n else np.zeros((0, 2), np.int16), tmp, how, progress, cancelled)
        os.replace(tmp, out)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
    return out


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
    for t in heard(doc):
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
    """`pcm(ficha)` → int16 (n, 2) del archivo entero, o None si no tiene sonido o aún no está; `pcm.clean(ficha, ajustes)`, si existe, su copia limpia.
    `raw` = oír el antes: sin limpiar ni igualar."""

    def __init__(self, pcm, clean=None):
        self.pcm, self.cleaned, self.raw = pcm, clean, False
        self.skip: tuple = ()                                        # trozos que no se oyen (la toma que se está repitiendo)
        self._master = None

    @classmethod
    def cached(cls, cfg: str) -> "Mixer":
        """Con lo que ya hay en la caché, sin cargarlo entero en memoria."""
        got: dict = {}

        def read(p):
            try:
                if p not in got:
                    n = os.path.getsize(p) // 4
                    got[p] = np.memmap(p, np.int16, "r", shape=(n, 2)) if n else None
                return got[p]
            except OSError:
                return None

        def pcm(m):
            try:
                return read(cache_path(cfg, m["path"]))
            except OSError:
                return None

        def clean(m, how):
            try:
                return read(clean_path(cfg, m["path"], how))
            except OSError:
                return None
        return cls(pcm, clean)

    def _source(self, m: dict, c: dict):
        if c.get("clean") and self.cleaned and not self.raw:
            got = self.cleaned(m, c["clean"])
            if got is not None:                                      # mientras se limpia, suena como estaba
                return got
        return self.pcm(m)

    def tracks(self, doc: dict, a: int, n: int):
        """(pista, muestras) de cada una que suena ahí, sin sumar: float32 (n, 2), a escala de 16 bits."""
        spans = talks(doc)
        for t in heard(doc):
            steps = M.transitions(t) if t.get("magnetic") else [F(0)] * len(t["clips"])
            out = None
            for i, c in enumerate(t["clips"]):
                m = doc["media"][c["media"]]
                s0, s1 = at(c["start"]), at(M.end(c))
                x0, x1 = max(a, s0), min(a + n, s1)
                if x1 <= x0 or m["kind"] == "photo" or c["volume"] <= 0 or c["id"] in self.skip:
                    continue
                src = self._source(m, c)
                if src is None:
                    continue
                p0 = at(c["in"]) + x0 - s0
                part = np.asarray(src[p0:p0 + x1 - x0], np.float32)
                if not len(part):
                    continue
                k = np.arange(x0, x0 + len(part))
                g = np.full(len(part), c["volume"] * t["volume"] * (1.0 if self.raw else c.get("even", 1.0)), np.float32)
                if c.get("points"):
                    g *= SL.envelope(c["points"], np.arange(p0, p0 + len(part)) / RATE)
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
                if out is None:
                    out = np.zeros((n, 2), np.float32)
                out[x0 - a:x0 - a + len(part)] += part * g[:, None]
            if out is not None:
                if t.get("pan"):
                    out *= np.array(SL.balance(t["pan"]), np.float32)
                yield t, out

    def mix(self, doc: dict, a: int, n: int) -> np.ndarray:
        """Todo sumado, de −1 a 1, sin limitar."""
        out = np.zeros((n, 2), np.float32)
        for _t, x in self.tracks(doc, a, n):
            out += x
        return out / 32768

    def render(self, doc: dict, a: int, n: int, gain: float | None = None) -> np.ndarray:
        """`n` muestras desde la `a`: int16 (n, 2). Pedirlo a trozos o de una vez da lo mismo. `gain` = los dB del nivel final (`settle`)."""
        if gain is None or not doc.get("final"):
            return limit(self.mix(doc, a, n) * 32768)
        k = (id(doc), gain, self.raw)
        if self._master is None or self._master[0] != k:
            self._master = (k, SL.Master(lambda a, n: self.mix(doc, a, n), gain, TARGETS[doc["final"]["target"]][1]), doc)
        return np.clip(np.rint(self._master[1].read(a, n) * 32768), -32768, 32767).astype(np.int16)

    def levels(self, doc: dict, a: int, n: int) -> dict:
        """El pico de cada lado de cada pista, 0–1 (más de 1 = se pasa), y el de todo junto en «»."""
        out, every = {}, np.zeros((n, 2), np.float32)
        for t, x in self.tracks(doc, a, n):
            out[t["id"]] = tuple(float(v) for v in np.abs(x).max(0) / 32768)
            every += x
        out[""] = tuple(float(v) for v in np.abs(every).max(0) / 32768) if n else (0.0, 0.0)
        return out


# (LUFS, pico real máximo). De dónde sale cada cifra: docs/video_sonido.md
TARGETS = {"social": (-14.0, -1.0), "voice": (-16.0, -1.0), "tv": (-23.0, -1.0)}


def total(doc: dict) -> int:
    return at(M.frames(doc) / M.fps_of(doc))


def settle(mix: Mixer, doc: dict, cancelled=None, tell=None) -> dict | None:
    """El nivel final de este vídeo (`sound_core.levels.settle`); None = tal como está."""
    f = doc.get("final")
    return SL.settle(lambda a, n: mix.mix(doc, a, n), total(doc), *TARGETS[f["target"]], cancelled, tell) if f else None


def signature(doc: dict) -> str:
    """Cambia si cambia algo de lo que se oye."""
    keep = [{k: v for k, v in t.items() if k not in ("clips", "name")} | {"clips": [{k: v for k, v in c.items() if k not in ("color", "frame", "takes")} for c in t["clips"]]}
            for t in doc["tracks"] if t["kind"] != "title"]
    return hashlib.sha256(json.dumps([M.to_json(keep), doc.get("final"), str(total(doc))], sort_keys=True).encode()).hexdigest()


def check(mix: Mixer, doc: dict, cancelled=None) -> dict:
    """Cómo suena y cómo saldrá, para enseñarlo: lo de `settle`; tal como está, `gain` = None."""
    got = settle(mix, doc, cancelled)
    if got is None:
        a, b = SL.measure(lambda a, n: mix.mix(doc, a, n), total(doc), cancelled)
        got = {"gain": None, "before": a, "before_peak": b, "after": a, "after_peak": min(b, 0.0)}
    return got


def loudness(mix: Mixer, doc: dict, cid: str, cancelled=None) -> float:
    """Los LUFS de un trozo por sí solo, con su limpieza y sin su volumen."""
    c = M.find(doc, cid)[2]
    src = mix._source(doc["media"][c["media"]], c)
    if src is None:
        return -120.0
    p0, p1 = at(c["in"]), min(at(c["in"] + c["dur"]), len(src))
    return SL.measure(lambda a, n: np.asarray(src[p0 + a:p0 + a + n], np.float32) / 32768, max(0, p1 - p0), cancelled)[0]


def alike(mix: Mixer, doc: dict, ids: list[str], cancelled=None) -> dict:
    """`{trozo: cuánto}` para que esos suenen igual de fuertes: el del medio manda. Lo que casi no suena se deja."""
    got = {i: loudness(mix, doc, i, cancelled) for i in ids}
    ok = [v for v in got.values() if v > SL.QUIET]
    if len(ok) < 2:
        return {}
    aim = float(np.median(ok))
    return {i: SL.lin(min(12.0, max(-12.0, aim - v))) for i, v in got.items() if v > SL.QUIET}


def limit(x: np.ndarray) -> np.ndarray:
    """A 16 bits sin que la suma de varios sonidos cruja: por encima del 80 % se aplasta suave."""
    top = 32767.0
    y = np.abs(x) / top
    if y.max(initial=0) > 0.8:
        x = np.where(y > 0.8, np.sign(x) * top * (0.8 + 0.2 * np.tanh((y - 0.8) / 0.2)), x)
    return np.clip(np.rint(x), -32768, 32767).astype(np.int16)
