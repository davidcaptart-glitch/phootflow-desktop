"""Crear en 3D con IA: de una imagen a una figura para esculpir, en este equipo (sin Qt).

    ensure_model(progress)                       # TripoSR, 1,68 GB, una vez; solo si el usuario lo pide
    pic = picture(ruta)                          # el sujeto sin fondo: {"rgba", "notes"}
    d = figure(pic, height=120)                  # {"layers", "notes", "seen"}, como `bring.objects`
    model.add_models(d)

- **Lo de detrás se lo inventa.** La IA ve una sola cara. `seen` es la parte de la superficie que salía en la imagen (0..1) y se queda
  guardada con la parte (`own["ai"]`, `told`): la ventana tiene que decirlo. Es una base para esculpir, no una copia.
- **Limpia:** una malla cerrada y pareja, de pie (Y arriba, mirando a +Z), con el alto pedido, sin motas sueltas ni huecos escondidos.
- **Color** en una textura. Lo que se veía en la imagen lleva la propia imagen, nítida; lo demás, los colores de la red, corregidos con ella.
- La imagen no sale del equipo. Tarda unos 50 s sin tarjeta gráfica. Va en un hilo: cede el paso a la ventana y se para entre capas, en
  un segundo más o menos, si `progress.watching` lanza `Cancelled`.
"""
from __future__ import annotations

import hashlib
import math
import os
import threading
import urllib.request

import cv2
import numpy as np

from . import mesh as M
from . import progress as P
from . import remesh as RM
from . import skin as SK
from .atlas import pixels, sample
from .progress import tick

MODEL_URL = "https://huggingface.co/stabilityai/TripoSR/resolve/main/model.ckpt"
MODEL_SHA256 = "429e2c6b22a0923967459de24d67f05962b235f79cde6b032aa7ed2ffcd970ee"
MODEL_SIZE = 1_677_246_742
MODEL_MB = 1677
MODEL_FILE = "triposr.ckpt"
MODEL_LICENSE = "MIT (TripoSR, Tripo AI y Stability AI)"
NEEDS_GB = 2.5                               # memoria libre; usa unas 1,2 GB suyas y el modelo se mira en el disco
RES = 256
TARGET = 118_000
FITS = 0.8                                   # desde aquí la silueta se parece bastante para ponerle la imagen por delante
FILL = 0.85                                  # lo que ocupa el sujeto en la imagen que ve la red
CAMERA, FOV = 1.9, math.radians(40)          # desde donde se supone hecha la imagen
DUST = 0.04                                  # un trozo suelto más corto que esto, respecto a la figura, es una mota
TOLD = "La IA solo ha visto {seen} % de la figura: el resto, sobre todo la espalda, se lo ha inventado. Es una base para esculpir."
_S = {"dir": "", "net": None, "lock": threading.Lock()}


class NoFigure(ValueError):
    """En la imagen no se distingue una figura, o no sale ninguna."""


class ModelMissing(RuntimeError):
    """El modelo no está descargado."""


# ------------------------------------------------------------------ el modelo
def configure(model_dir: str) -> None:
    _S["dir"], _S["net"] = model_dir, None


def model_path() -> str:
    if not _S["dir"]:
        import fx_engine as FX
        return os.path.join(FX.models_dir(), MODEL_FILE)
    return os.path.join(_S["dir"], MODEL_FILE)


def model_ready() -> bool:
    p = model_path()
    return os.path.isfile(p) and os.path.getsize(p) == MODEL_SIZE


def ensure_model(progress=None) -> str:
    """Descarga el modelo comprobando su SHA-256. `progress(hecho, total)`; para cancelar, que lance. Lo ya bajado se aprovecha."""
    path = model_path()
    if model_ready():
        return path
    import net
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp, h, done = path + ".part", hashlib.sha256(), 0
    if os.path.isfile(tmp) and os.path.getsize(tmp) <= MODEL_SIZE:
        with open(tmp, "rb") as f:
            while chunk := f.read(1 << 22):
                h.update(chunk)
                done += len(chunk)
    if done < MODEL_SIZE:
        req = urllib.request.Request(MODEL_URL, headers={"User-Agent": "PhootFlow", **({"Range": f"bytes={done}-"} if done else {})})
        with net.urlopen(req, timeout=60) as r:
            if done and r.status != 206:                  # el servidor empieza otra vez desde el principio
                h, done = hashlib.sha256(), 0
            with open(tmp, "ab" if done else "wb") as out:
                while chunk := r.read(1 << 20):
                    out.write(chunk)
                    h.update(chunk)
                    done += len(chunk)
                    if done > MODEL_SIZE:
                        break
                    if progress:
                        progress(done, MODEL_SIZE)
    if done < MODEL_SIZE:
        raise RuntimeError("La descarga se ha cortado: al volver a pedirla sigue por donde iba")
    if h.hexdigest() != MODEL_SHA256:
        os.remove(tmp)
        raise RuntimeError("El modelo descargado no supera la verificación SHA-256")
    os.replace(tmp, path)
    return path


def release() -> None:
    """Suelta el modelo (y su archivo)."""
    with _S["lock"]:
        _S["net"] = None


def free_gb() -> float:
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("load", ctypes.c_uint32)] + [(k, ctypes.c_uint64) for k in ("total", "free", "a", "b", "c", "d", "e")]
    s = Status(ctypes.sizeof(Status))
    try:
        return s.free / 1e9 if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)) else math.inf
    except (AttributeError, OSError):
        return math.inf


def _net():
    with _S["lock"]:
        if _S["net"] is None:
            if not model_ready():
                raise ModelMissing("Falta el modelo de «Crear en 3D con IA»: hay que descargarlo antes")
            if free_gb() < NEEDS_GB:
                raise MemoryError("Ahora mismo no queda memoria para la IA: cierra otros programas y vuelve a probar")
            from ai_core.triposr import TripoSR
            _S["net"] = TripoSR(model_path())
        return _S["net"]


# ------------------------------------------------------------------ la imagen
def _subject(rgb: np.ndarray) -> tuple[np.ndarray, str]:
    """(alfa 0..1, aviso)."""
    import product.cutout as CO
    if CO.model_ready():
        a = CO.predict(rgb)
        return cv2.resize(a, rgb.shape[1::-1], interpolation=cv2.INTER_LINEAR), ""
    small = CO._fit(rgb, 1024)
    a = CO.classic(small)
    return cv2.resize(a, rgb.shape[1::-1], interpolation=cv2.INTER_LINEAR), "El fondo se ha quitado sin IA: mira que no falte ni sobre nada"


def picture(src, cut: bool = True) -> dict:
    """El sujeto de una imagen (ruta o píxeles RGB(A) uint8), sin fondo y centrado: {"rgba": n × n × 4 en 0..1, "name", "size", "notes"}.
    `cut` False = la imagen entera, con la transparencia que traiga."""
    name, notes, size = "Figura", [], None
    if isinstance(src, (str, os.PathLike)):
        from PIL import Image, ImageOps
        name = os.path.splitext(os.path.basename(src))[0]
        try:
            with Image.open(src) as im:
                im = ImageOps.exif_transpose(im)
                size = im.size
                im.thumbnail((2048, 2048))
                src = np.asarray(im.convert("RGBA"))
        except (OSError, ValueError, Image.DecompressionBombError) as e:
            raise ValueError("No se puede leer la imagen") from e
    im = np.ascontiguousarray(src)
    if im.ndim != 3 or im.shape[2] not in (3, 4) or min(im.shape[:2]) < 32:
        raise ValueError("La imagen es demasiado pequeña o no es una imagen")
    if im.shape[2] == 4 and (im[..., 3] < 128).mean() > 0.01:
        a = im[..., 3].astype(np.float32) / 255
    elif not cut:
        a = np.ones(im.shape[:2], np.float32)
    else:
        a, note = _subject(im[..., :3])
        notes += [note] if note else []
    ys, xs = np.nonzero(a > 0.5)
    if len(ys) < 0.002 * a.size:
        raise NoFigure("No se distingue ninguna figura en la imagen")
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    edges = [t for t, cut in (("arriba", y0 == 0), ("abajo", y1 == len(a)), ("un lado", x0 == 0 or x1 == a.shape[1])) if cut]
    if edges and cut:
        notes.append("La figura toca el borde de la imagen (" + ", ".join(edges) + "): lo que falte se lo inventará")
    if max(y1 - y0, x1 - x0) < 256:
        notes.append("La figura es muy pequeña en la imagen: saldrá con poco detalle")
    n = math.ceil(max(y1 - y0, x1 - x0) / FILL)
    out = np.zeros((n, n, 4), np.float32)
    y, x = (n - (y1 - y0)) // 2, (n - (x1 - x0)) // 2
    out[y:y + y1 - y0, x:x + x1 - x0] = np.dstack([im[y0:y1, x0:x1, :3].astype(np.float32) / 255, a[y0:y1, x0:x1]])
    return {"rgba": out, "name": name, "size": size or im.shape[1::-1], "notes": notes}


# ------------------------------------------------------------------ la figura
def _clean(p, t) -> tuple[np.ndarray, np.ndarray, int]:
    """(puntos, triángulos, motas quitadas): fuera las motas y los huecos encerrados."""
    n, lab = M.components(t, len(p))
    of = lab[t[:, 0]]
    a, b, c = (p[t[:, k]] for k in range(3))
    vol = np.bincount(of, np.einsum("ij,ij->i", a, np.cross(b, c)) / 6, n)
    lo, hi = np.full((n, 3), np.inf), np.full((n, 3), -np.inf)
    np.minimum.at(lo, lab, p)
    np.maximum.at(hi, lab, p)
    size = (hi - lo).max(axis=1)
    keep = (vol > 0) & (size >= DUST * np.ptp(p, axis=0).max())       # un pie o una antena sueltos se quedan
    t = t[keep[of]]
    ids, inv = np.unique(t, return_inverse=True)
    return p[ids], inv.reshape(-1, 3), int((~keep & (vol > 0)).sum())


def _smooth(p, t, rounds: int = 10) -> np.ndarray:
    """Quita las estrías finas que deja la red, sin encoger (Taubin: un paso adentro y otro afuera)."""
    e = M.edges(t)
    deg = np.maximum(np.bincount(e.reshape(-1), minlength=len(p)), 1)[:, None]
    for k in range(2 * rounds):
        P.beat()
        mean = np.stack([np.bincount(e[:, 0], p[e[:, 1], j], len(p)) + np.bincount(e[:, 1], p[e[:, 0], j], len(p)) for j in range(3)], axis=1) / deg
        p = p + (mean - p) * (0.52 if k % 2 == 0 else -0.55)
    return p


def _shot(p: np.ndarray, n: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(columna, fila, distancia) de cada punto en la imagen de n × n."""
    d = CAMERA - p[:, 2]
    k = n / 2 / math.tan(FOV / 2)
    return p[:, 0] / d * k + n / 2 - 0.5, n / 2 - 0.5 - p[:, 1] / d * k, d


def _seen(p, t, step: float) -> tuple[np.ndarray, np.ndarray]:
    """(qué puntos se veían desde donde está hecha la imagen, la silueta)."""
    n = 256
    q = RM.soup(p, t, step)[0].mean(axis=1)
    x, y, d = _shot(q, n)
    near = np.full((n, n), np.inf)
    ij = np.clip(np.round(y), 0, n - 1).astype(int), np.clip(np.round(x), 0, n - 1).astype(int)
    np.minimum.at(near, ij, d)
    x, y, d = _shot(p, n)
    first = cv2.erode(near.astype(np.float32), np.ones((3, 3), np.uint8))
    ij = np.clip(np.round(y), 0, n - 1).astype(int), np.clip(np.round(x), 0, n - 1).astype(int)
    out = [0, 0, CAMERA] - p
    face = np.einsum("ij,ij->i", M.normals(p, t), out) / np.linalg.norm(out, axis=1)
    return (d <= first[ij] + step * (2 + 1.5 / np.clip(face, 0.1, 1))) * np.clip(face, 0, 1), np.isfinite(near)


def _likeness(rgba: np.ndarray, shape: np.ndarray) -> float:
    """Cuánto coincide la silueta de la figura con la de la imagen (0..1)."""
    b = cv2.resize((rgba[..., 3] > 0.5).astype(np.uint8), shape.shape[::-1], interpolation=cv2.INTER_AREA) > 0
    return float((b & shape).sum() / max((b | shape).sum(), 1))


class _Drawing:
    """La imagen, para ponérsela por delante a la figura. Con el color de dentro hasta un poco más allá del borde: así el fondo no mancha."""

    def __init__(self, rgba: np.ndarray):
        n = self.n = len(rgba)
        self.move = None
        a = (rgba[..., 3] > 0.5).astype(np.uint8)
        r = max(1, round(n * 0.006))
        core = cv2.erode(a, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1)), borderValue=0)
        d, near = cv2.distanceTransformWithLabels(1 - core, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
        of = np.zeros(int(near.max()) + 1, np.int64)
        i = np.nonzero(core.reshape(-1))[0]
        of[near.reshape(-1)[i]] = i
        self.im = rgba[..., :3].reshape(-1, 3)[of[near]].astype(np.float32)
        self.core = np.clip(1.5 - d / (1.5 * r), 0, 1).astype(np.float32)

    def fit(self, p, t, seen, col) -> None:
        """Casa la imagen con la figura: la IA no deja las cosas exactamente en su sitio y, sin esto, el pantalón se pinta en el zapato.
        Se mira cómo se vería la figura con sus colores y se corre la imagen lo justo (como mucho, un 4 %)."""
        n = 384
        x, y, d = _shot(p, n)
        c = np.dstack([x, y])[0][t]
        ok = np.nonzero((seen[t] > 0.05).all(axis=1))[0]
        see, deep = np.zeros((n * n, 3), np.float32), np.full(n * n, np.inf)
        for f, at, b in pixels(np.clip(c[ok], 0, n - 1) + 0.5, n):
            z = np.einsum("ij,ij->i", b, d[t[ok[f]]])
            i = np.argsort(-z, kind="stable")
            f, at, b, z = f[i], at[i], b[i], z[i]
            i = z <= deep[at]
            see[at[i]] = np.einsum("ij,ijk->ik", b[i], col[t[ok[f[i]]]])
            deep[at[i]] = z[i]
        mask = np.isfinite(deep).reshape(n, n)
        im = cv2.resize(self.im, (n, n), interpolation=cv2.INTER_AREA)
        see = np.where(mask[..., None], see.reshape(n, n, 3), im)
        total, flow = np.full((n, n), 1e-4, np.float32), np.zeros((n, n, 2), np.float32)
        for k in range(3):
            a, b = (np.clip(cv2.GaussianBlur(v[..., k], (0, 0), 1.2) * 255, 0, 255).astype(np.uint8) for v in (see, im))
            dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
            dis.setVariationalRefinementAlpha(40.0)
            w = cv2.GaussianBlur(np.hypot(cv2.Sobel(a, cv2.CV_32F, 1, 0), cv2.Sobel(a, cv2.CV_32F, 0, 1)), (0, 0), n * 0.012)
            flow += dis.calc(a, b, None) * w[..., None]
            total += w
        flow = cv2.GaussianBlur(flow, (0, 0), n * 0.012) / cv2.GaussianBlur(total, (0, 0), n * 0.012)[..., None]
        size = np.linalg.norm(flow, axis=2, keepdims=True)
        self.move = (flow * np.minimum(1, 0.04 * n / np.maximum(size, 1e-6)) / n).astype(np.float32)

    def at(self, p: np.ndarray, seen: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """(color, cuánto vale 0..1) de esos puntos, según lo de cara que quedaban."""
        x, y, _d = _shot(p, self.n)
        if self.move is not None:
            by = sample(self.move, *_shot(p, len(self.move))[:2]) * self.n
            x, y = x + by[:, 0], y + by[:, 1]
        w = np.clip((seen - 0.2) / 0.2, 0, 1) * sample(self.core, x, y)
        return sample(self.im, x, y), w * w * (3 - 2 * w)


def _alike(p: np.ndarray, t: np.ndarray, col: np.ndarray, img: np.ndarray, w: np.ndarray) -> np.ndarray:
    """Los colores de la red (con sombras y manchas), corregidos con lo que se aprende donde sí se ve la imagen: lo que allí se parece
    y está cerca dice cuánto se equivoca. Lo que no se parece a nada de lo visto se queda como está."""
    e = M.edges(t)
    edge = np.zeros(len(p))                                # lejos de donde la imagen cambia de color, y sin contar lo que no casa
    d = np.abs(img[e[:, 0]] - img[e[:, 1]]).max(axis=1)
    for k in (0, 1):
        np.maximum.at(edge, e[:, k], d)
    for _ in range(3):
        d = edge[e].max(axis=1)
        for k in (0, 1):
            np.maximum.at(edge, e[:, k], d)
    known = np.nonzero((w > 0.95) & (edge < 0.05) & (np.abs(img - col).max(axis=1) < 0.35))[0]
    if len(known) < 200:
        return col
    known = known[:: max(1, len(known) // 20_000)]
    place = np.column_stack([col * 3, p]).astype(np.float32)
    k = 24
    i, d = cv2.flann.Index(place[known], {"algorithm": 1, "trees": 4}).knnSearch(place, k, params={"checks": 64})
    far = np.linalg.norm(col[known][i] - col[:, None], axis=2)
    g = np.exp(-(far / 0.12) ** 2)
    off = np.sum((img - col)[known][i] * g[..., None], axis=1) / np.maximum(g.sum(axis=1, keepdims=True), 1e-9)
    return np.clip(col + off * np.clip(g.mean(axis=1, keepdims=True) * 1.5, 0, 1), 0, 1)


def _texture(rgba, p, t, seen, col, tick_) -> tuple[np.ndarray, dict]:
    """(uv de cada esquina, {con el dibujo en el frente: PNG, solo con la IA: PNG})."""
    uvc, w, h = SK.lay(p, t, SK.density(SK.area(p, t)))
    k, draw = SK.Skin(uvc, w, h), _Drawing(rgba)
    if seen.any():
        draw.fit(p, t, seen, col)
    img, wp = draw.at(p, seen)
    fixed = _alike(p, t, col, img, wp)
    src, out = k.map()[3], {True: np.zeros((h * w, 3), np.uint8), False: np.zeros((h * w, 3), np.uint8)}
    for s in range(0, len(t), 60_000):
        tick_(s / len(t))
        f, at, b = k.of(np.arange(s, min(len(t), s + 60_000)))
        c = t[f]

        def mean(v):
            return np.einsum("ij,ij...->i...", b, v[c])
        im, a = draw.at(mean(p), mean(seen))
        out[False][at] = np.round(np.clip(mean(col), 0, 1) * 255)
        out[True][at] = np.round(np.clip(mean(fixed) * (1 - a[:, None]) + im * a[:, None], 0, 1) * 255)
    return uvc, {n: cv2.imencode(".png", x.reshape(h, w, 3)[..., ::-1].reshape(-1, 3)[src], [cv2.IMWRITE_PNG_COMPRESSION, 4])[1].tobytes() for n, x in out.items()}


def make(pic: dict, height: float = 100.0, target: int = TARGET, net=None) -> dict:
    """La figura de `picture`, con lo que se puede elegir antes de quedársela (`layer`): dibujo en el frente y alisada."""
    rgba, notes = pic["rgba"], list(pic["notes"])
    tick(0.0, "Preparar la IA")
    net = net or _net()
    see = rgba[..., :3] * rgba[..., 3:] + 0.5 * (1 - rgba[..., 3:])
    code = net.encode(cv2.resize(see, (512, 512), interpolation=cv2.INTER_AREA), lambda v: tick(0.28 * v, "Imaginar la figura"))
    f = net.field(code, RES, lambda v: tick(0.28 + 0.08 * v, "Sacar la forma"))
    if not (f > 0).any():
        raise NoFigure("De esta imagen no sale ninguna figura: prueba con otra más clara, con el cuerpo entero y sin fondo")
    from ai_core.triposr import RADIUS
    step = 2 * RADIUS / (RES - 1)
    f = np.transpose(f, (1, 2, 0))                        # la red mira hacia +X con Z arriba: aquí, hacia +Z con Y arriba
    tick(0.36, "Limpiar la figura")
    p, t, dust = _clean(*RM.level(f, (-RADIUS,) * 3, step))
    if dust:
        notes.append(f"Se han quitado {dust} motas sueltas" if dust > 1 else "Se ha quitado una mota suelta")
    many = M.components(t, len(p))[0]
    if many > 1:
        notes.append(f"La figura sale en {many} trozos sueltos")
    p, t = _even(p, t, step, target)
    tick(0.84, "Poner el color")
    seen, shape = _seen(p, t, step)
    fit = _likeness(rgba, shape)
    uvc, tex = _texture(rgba, p, t, seen if fit > FITS else seen * 0, np.clip(net.colours(code, p[:, [2, 0, 1]]), 0, 1), lambda v: tick(0.87 + 0.11 * v, "Poner el color"))
    if fit <= FITS:
        notes.append("La figura no encaja bien con tu imagen: por delante lleva los colores de la IA")
        tex[True] = tex[False]
    area = np.linalg.norm(M.face_normals(p, t), axis=1)
    share = float((area * (seen[t] > 0.1).mean(axis=1)).sum() / area.sum())
    even = _calm(p, t)
    lo, hi = even.min(axis=0), even.max(axis=0)
    k = float(height) / (hi[1] - lo[1])
    tick(1.0)
    return {"name": pic["name"], "pos": {True: (even - (lo + hi) / 2) * k, False: (p - (lo + hi) / 2) * k}, "tri": t, "uvc": uvc, "tex": tex, "seen": share,
            "fit": fit, "many": many, "notes": notes}


def _most(im: np.ndarray) -> str:
    """El color que más sitio ocupa en una imagen BGR."""
    px = im[::4, ::4].reshape(-1, 3)
    key = (px // 32).astype(np.int32) @ [64, 8, 1]
    c = px[key == np.bincount(key).argmax()].mean(axis=0)
    return "#%02X%02X%02X" % tuple(int(x) for x in c[::-1])


def layer(got: dict, front: bool = True, smooth: bool = True) -> dict:
    """Lo elegido, para `Model.add_models`: {"layers", "notes", "seen"}."""
    p, png = got["pos"][smooth], got["tex"][front]
    im = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    m = {"pos": p.copy(), "rest": p.copy(), "tri": got["tri"], "side": np.zeros(len(got["tri"]), np.uint8), "mask": np.zeros(len(p)), "uvc": got["uvc"]}
    own = {"kind": "model", "ai": {"tool": "TripoSR", "seen": round(got["seen"], 3)}}
    return {"layers": [{"name": got["name"], "mesh": m, "color": _most(im), "tex": png, "own": own}],
            "notes": got["notes"] + [told(own)], "seen": got["seen"]}


def figure(pic: dict, height: float = 100.0, target: int = TARGET, net=None) -> dict:
    return layer(make(pic, height, target, net))


def _calm(p, t, rounds: int = 30) -> np.ndarray:
    """Alisar: quita los escalones que deja la IA, más anchos que un triángulo, sin encoger."""
    e = M.edges(t)
    deg = np.maximum(np.bincount(e.reshape(-1), minlength=len(p)), 1)[:, None]
    for k in range(2 * rounds):
        if k % 8 == 0:
            P.beat()
        mean = np.stack([np.bincount(e[:, 0], p[e[:, 1], j], len(p)) + np.bincount(e[:, 1], p[e[:, 0], j], len(p)) for j in range(3)], axis=1) / deg
        p = p + (mean - p) * (0.6 if k % 2 == 0 else -0.62)
    return p


def _even(p, t, step: float, target: int) -> tuple[np.ndarray, np.ndarray]:
    p = _smooth(p, t)
    top = [0.0]

    def on(v, _name):                                     # cada paso cuenta por su lado: el avance nunca vuelve atrás
        top[0] = max(top[0], v)
        outer(0.38 + 0.45 * top[0], "Limpiar la figura")
    outer = getattr(P._here, "fn", None)
    with P.watching(on if outer else None):
        return RM.even(p, t, RM.Surface(p, t, step), step, target)


def told(own: dict | None) -> str:
    """Lo que hay que decir de una parte hecha con IA; «» si no lo es."""
    ai = (own or {}).get("ai")
    return TOLD.format(seen=round(100 * ai["seen"])) if ai else ""
