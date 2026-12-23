"""De un vídeo dando la vuelta a un objeto, los fotogramas que sirven para reconstruirlo: nítidos y repartidos (OpenCV, sin Qt).

    r = select(vídeo)                  # qué fotogramas, dónde faltan y los avisos; no escribe nada
    r = extract(vídeo, carpeta)        # lo mismo, y los guarda en JPG a su tamaño

Se reparten por **lo que se ha movido la imagen**, no por el tiempo: quedarse quieto no da fotos repetidas y correr no deja huecos sin
avisar. El movimiento se mide siguiendo puntos desde la última posición buena, así que el temblor de la mano no suma. De cada
tramo se queda el más nítido; una foto movida no se da por buena.

Lo que no sabe: si la cámara da la vuelta de verdad o solo gira en el sitio, ni si el objeto está entero. Eso lo dice la
reconstrucción.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field

import cv2
import numpy as np

STEP = 0.05                 # lo que se mueve la imagen entre dos fotos, en anchos: ≈ 25 por vuelta con el objeto llenando media imagen
MOST = 200                  # tope de fotos: con más vueltas, más separadas
FEW = 20                    # con menos no se intenta
SHARP = 0.40                # nitidez mínima, comparada con la de las mejores fotos de alrededor
JUMP = 2.2                  # separación (en pasos) desde la que se avisa de un hueco
WIDE, TRACK = 960, 480      # px del lado largo para medir la nitidez y para seguir puntos
AROUND = 2.0                # s a cada lado para comparar la nitidez


class VideoError(ValueError):
    pass


class Cancelled(Exception):
    pass


@dataclass
class Frame:
    index: int
    time: float             # s
    sharp: float            # 1 = como las mejores de alrededor
    path: str = ""


@dataclass
class Selection:
    frames: list[Frame] = field(default_factory=list)
    gaps: list[dict] = field(default_factory=list)          # {"from", "to" en s, "why": "fast" | "blur" | "cut"}
    notes: list[str] = field(default_factory=list)
    size: tuple[int, int] = (0, 0)
    seconds: float = 0.0
    read: int = 0           # fotogramas leídos
    travel: float = 0.0     # anchos de imagen recorridos
    enough: bool = False


def _open(path: str) -> cv2.VideoCapture:
    if not os.path.isfile(path):
        raise VideoError("Ese vídeo ya no está.")
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        raise VideoError("Este vídeo no se puede leer. Prueba con MP4 o MOV.")
    return cap


def _small(g: np.ndarray, side: int) -> np.ndarray:
    k = side / max(g.shape)
    return g if k >= 1 else cv2.resize(g, (max(1, round(g.shape[1] * k)), max(1, round(g.shape[0] * k))), interpolation=cv2.INTER_AREA)


def sharpness(gray: np.ndarray) -> float:
    """Detalle fino respecto al contraste de la imagen: así no manda lo que se ve, sino lo enfocado que está. El ruido se quita antes."""
    f = cv2.GaussianBlur(gray, (0, 0), 1.0).astype(np.float32)
    return float(cv2.Laplacian(f, cv2.CV_32F).var() / (f.var() + 25.0))


class Travel:
    """Cuánto ha avanzado la vista, en anchos de imagen. `add` con cada fotograma (gris, `TRACK` px) da el total, que nunca baja."""

    LK = {"winSize": (21, 21), "maxLevel": 4, "criteria": (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 20, 0.03)}

    def __init__(self, step: float = STEP):
        self.step, self.done, self.here = step / 2, 0.0, 0.0
        self.prev = self.start = self.now = None

    def _anchor(self, g) -> None:
        p = cv2.goodFeaturesToTrack(g, 400, 0.01, 7)
        self.start = self.now = np.zeros((0, 1, 2), np.float32) if p is None else p
        self.first = len(self.start)
        self.done, self.here = self.done + self.here, 0.0

    def add(self, g: np.ndarray) -> tuple[float, bool]:
        """(total, si se ha perdido el hilo: un corte o un movimiento demasiado brusco)."""
        if self.prev is None or self.prev.shape != g.shape:
            self.prev = g
            self._anchor(g)
            return self.done, False
        lost = False
        if self.first < 12:                                                                  # nada en que fijarse
            self.prev = g
            self._anchor(g)
            return self.done, False
        q, ok, _e = cv2.calcOpticalFlowPyrLK(self.prev, g, self.now, None, **self.LK)
        back, ok2, _e = cv2.calcOpticalFlowPyrLK(g, self.prev, q, None, **self.LK)
        ok = (ok.reshape(-1) > 0) & (ok2.reshape(-1) > 0) & (np.abs(back - self.now).reshape(-1, 2).max(axis=1) < 1.5)
        before = len(self.now)
        self.start, self.now = self.start[ok], q[ok]
        self.prev = g
        if len(self.now) < max(8, 0.4 * before):
            self.here = max(self.here, self.step)
            self._anchor(g)
            lost = True
        else:
            d = np.linalg.norm((self.now - self.start).reshape(-1, 2), axis=1)
            self.here = max(self.here, float(np.median(d)) / g.shape[1])
            if self.here >= self.step or len(self.now) < 0.5 * self.first:
                self._anchor(g)
        return self.done + self.here, lost


def _measure(path: str, step: float, progress, cancelled):
    cap = _open(path)
    try:
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = cap.get(cv2.CAP_PROP_FPS)
        fps = fps if 1 <= fps <= 1000 else 30.0
        tr, t, s, light, way, cuts, size, last = Travel(step), [], [], [], [], [], (0, 0), -1.0
        while True:
            ok, im = cap.read()
            if not ok:
                break
            if cancelled and cancelled():
                raise Cancelled
            ms = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000                                       # los móviles no graban a ritmo fijo
            last = ms if ms > last else last + 1 / fps
            size = im.shape[1::-1]
            g = _small(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), WIDE)
            w, lost = tr.add(_small(g, TRACK))
            if lost:
                cuts.append(len(t))
            t.append(last)
            s.append(sharpness(g))
            light.append(float(g.mean()))
            way.append(w)
            if progress and len(t) % 10 == 0:
                progress(min(len(t) / max(total, 1), 1.0))
    finally:
        cap.release()
    if not t:
        raise VideoError("Este vídeo no tiene imágenes que se puedan leer.")
    return np.array(t) - t[0], np.array(s), np.array(light), np.array(way), cuts, size


def _relative(t: np.ndarray, s: np.ndarray) -> np.ndarray:
    """La nitidez de cada uno frente a las mejores de alrededor y, para que un trozo movido entero no se dé por bueno, a las del vídeo."""
    lo, hi = np.searchsorted(t, t - AROUND), np.searchsorted(t, t + AROUND, side="right")
    near = np.array([np.percentile(s[a:b], 90) for a, b in zip(lo, hi)])
    return s / np.maximum(np.maximum(near, 0.6 * np.median(near)), 1e-9)


def pick(t: np.ndarray, sharp: np.ndarray, way: np.ndarray, cuts=(), step: float = STEP, most: int = MOST) -> tuple[list[int], list[dict]]:
    """Qué fotogramas y qué huecos, con lo ya medido: tiempo, nitidez relativa y recorrido de cada uno."""
    step = max(step, float(way[-1]) / most)
    n = max(1, round(float(way[-1]) / step))
    at = np.minimum((way / max(float(way[-1]), 1e-9) * n).astype(int), n - 1)
    mid = np.abs(way / max(float(way[-1]), 1e-9) * n - at - 0.5)                              # 0 en el centro del tramo, 0.5 en sus bordes
    out = []
    for b in range(n):
        i = np.nonzero((at == b) & (sharp >= SHARP))[0]
        if len(i):
            out.append(int(i[np.argmax(sharp[i] * (1 - 0.4 * mid[i]))]))                      # nítido y, a igualdad, en su sitio
    gaps = []
    for a, b in zip(out, out[1:]):
        cut = [c for c in cuts if a < c <= b]
        far = way[b] - way[a] > JUMP * step
        if cut or far:
            why = "cut" if cut else "blur" if (b - a > 1 and np.median(sharp[a + 1:b]) < SHARP) else "fast"
            gaps.append({"from": round(float(t[a]), 2), "to": round(float(t[b]), 2), "why": why})
    return out, gaps


WHY = {"fast": "vas demasiado deprisa", "blur": "la imagen está movida", "cut": "hay un corte o un movimiento brusco"}


def _clock(v: float) -> str:
    return f"{int(v) // 60}:{int(v) % 60:02d}"


def _notes(r: Selection, light: np.ndarray, sharp: np.ndarray) -> list[str]:
    out = []
    if r.travel < 5 * STEP:
        out.append("La cámara casi no se mueve: hay que dar la vuelta al objeto.")
    elif not r.enough:
        out.append(f"Solo salen {len(r.frames)} fotos útiles. Hacen falta al menos {FEW}: graba más despacio y da la vuelta entera.")
    for g in r.gaps[:5]:
        out.append(f"Entre {_clock(g['from'])} y {_clock(g['to'])} falta un trozo: {WHY[g['why']]}.")
    if len(r.gaps) > 5:
        out.append(f"Y {len(r.gaps) - 5} huecos más.")
    if (sharp < SHARP).mean() > 0.3:
        out.append("Buena parte del vídeo está movida. Ve más despacio o con más luz.")
    if np.median(light) < 45:
        out.append("Está muy oscuro.")
    if max(r.size) < 1900:
        out.append("El vídeo es pequeño: graba en 4K o, al menos, en Full HD.")
    return out


def select(path: str, step: float = STEP, most: int = MOST, progress=None, cancelled=None) -> Selection:
    """Mide el vídeo entero y elige. `progress(0..1)`, `cancelled()` → True para parar (`Cancelled`)."""
    t, s, light, way, cuts, size = _measure(path, step, progress, cancelled)
    rel = _relative(t, s)
    ids, gaps = pick(t, rel, way, cuts, step, most)
    if way[-1] < step:                                                                       # no se ha movido: una foto basta
        ids = ids[:1]
    r = Selection([Frame(i, round(float(t[i]), 3), round(float(rel[i]), 3)) for i in ids], gaps, [], size, float(t[-1]), len(t), float(way[-1]))
    r.enough = len(ids) >= FEW
    r.notes = _notes(r, light, rel)
    return r


def extract(path: str, folder: str, step: float = STEP, most: int = MOST, progress=None, cancelled=None) -> Selection:
    """Elige y guarda las fotos en una carpeta nueva o vacía. Nunca pisa nada; si se cancela o falla, no deja las suyas a medias."""
    if os.path.isdir(folder) and os.listdir(folder):
        raise VideoError("Esa carpeta ya tiene archivos: elige una vacía.")
    r = select(path, step, most, (lambda v: progress(v * 0.6)) if progress else None, cancelled)
    os.makedirs(folder, exist_ok=True)
    want = {f.index: n for n, f in enumerate(r.frames)}
    stem = os.path.splitext(os.path.basename(path))[0]
    cap, made = _open(path), []
    try:
        for i in range(max(want, default=-1) + 1):
            if cancelled and cancelled():
                raise Cancelled
            if not cap.grab():
                raise VideoError("El vídeo se ha cortado a mitad de la lectura.")
            if i not in want:
                continue
            ok, im = cap.retrieve()
            ok, data = cv2.imencode(".jpg", im, [cv2.IMWRITE_JPEG_QUALITY, 96]) if ok else (False, None)
            if not ok:
                raise VideoError("Un fotograma no se puede leer.")
            f = r.frames[want[i]]
            f.path = os.path.join(folder, f"{stem}_{want[i] + 1:04d}.jpg")
            made.append(f.path)
            with open(f.path, "xb") as h:
                h.write(data.tobytes())
            if progress:
                progress(0.6 + 0.4 * len(made) / len(want))
    except BaseException:
        for p in made:
            if os.path.exists(p):
                os.remove(p)
        raise
    finally:
        cap.release()
    return r


def main(argv=None) -> int:
    """`python -m scan.frames vídeo carpeta`"""
    import sys
    a = sys.argv[1:] if argv is None else argv
    if len(a) != 2:
        print("Uso: python -m scan.frames <vídeo> <carpeta vacía>")
        return 2
    try:
        r = extract(*a)
    except VideoError as e:
        print(e)
        return 1
    print(f"{len(r.frames)} fotos de {r.read} fotogramas ({r.seconds:.0f} s, {r.size[0]} × {r.size[1]}).")
    print("\n".join(r.notes))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
