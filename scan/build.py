"""De unas fotos dando la vuelta a un objeto a su modelo 3D con color y en milímetros (sin Qt). El método que funcionó con un objeto real.

    m = reconstruct(fotos, trabajo, measure={"what": "height", "mm": 95})
    m.size_mm(), m.report, m.glb(ruta)

1. El objeto se separa del fondo en cada foto (`masks`). 2. COLMAP sitúa las cámaras con el objeto **tapado** (`colmap`). 3. Las cámaras
se afinan con las siluetas y sale el volumen (`hull`). 4. Una medida conocida da el tamaño. 5. El color sale de las fotos (`color`).

En `trabajo` quedan las fotos reducidas (sin GPS ni otros datos), las siluetas y las cámaras: repetir con las mismas fotos sigue desde ahí.
Las originales no se tocan. Las fotos no salen de este equipo.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from dataclasses import dataclass, field

import cv2
import numpy as np

from scan import cameras as C
from scan import color as K
from scan import colmap as CM
from scan import hull as H
from scan import masks as M
from scan import surface as SF
from scan.cameras import ScanError

SIDE = 2040                                  # px del lado largo con los que se trabaja
SHAPE_SIDE = 1280                            # px para la forma
FEW = 12                                     # fotos situadas con las que se intenta
COARSE, FINE = 60, 150                       # puntos del volumen a lo largo del objeto: al afinar y al final
GOOD = 0.90                                  # acuerdo mínimo de una foto para dar forma
WHAT = {"height": "alto", "width": "ancho máximo visto desde arriba"}
VERSION = 1
WORK_BYTES = 12_000_000                     # por foto, a lo alto: la reducida, su silueta, su tapa y los puntos de COLMAP


class Cancelled(Exception):
    pass


@dataclass
class Model:
    """La malla en el espacio del objeto: Y hacia arriba, apoyada en y = 0. `unit` = mm por unidad; None si no se ha dado ninguna medida."""
    P: np.ndarray
    Q: np.ndarray
    N: np.ndarray
    uv: np.ndarray
    image: np.ndarray
    unit: float | None = None
    report: dict = field(default_factory=dict)

    # ------------------------------------------------------------------ tamaño
    def _long(self, what: str) -> float:
        if what == "height":
            return float(np.ptp(self.P[:, 1]))
        if what == "width":                                                                  # la mayor distancia en planta, en cualquier dirección
            a = np.radians(np.arange(0, 180, 1.0))
            return float(np.ptp(self.P[:, [0, 2]] @ np.array([np.cos(a), np.sin(a)]), axis=0).max())
        raise ScanError("Esa medida no se conoce.")

    def _length(self, m: dict) -> float:
        if m.get("points") is not None:
            a, b = np.asarray(m["points"], float)
            return float(np.linalg.norm(a - b))
        return self._long(m.get("what", "height"))

    def measure(self, m: dict | None) -> None:
        """Pone el tamaño con una medida: {"what": "height" | "width", "mm"} o {"points": [a, b], "mm"} en el espacio del objeto."""
        if not m:
            self.unit = None
        else:
            mm, was = float(m["mm"]), self._length(m)
            if not (np.isfinite(mm) and mm > 0) or was <= 1e-9:
                raise ScanError("La medida tiene que ser mayor que cero, entre dos puntos distintos.")
            self.unit = mm / was
        self.report["scaled"] = self.unit is not None

    def check(self, m: dict) -> float:
        """Una segunda medida, para comprobar: cuánto se equivoca el modelo, en tanto por uno (+ = sale grande)."""
        if self.unit is None:
            raise ScanError("Primero hace falta una medida.")
        return self._length(m) * self.unit / float(m["mm"]) - 1

    def size_mm(self) -> tuple[float, float, float] | None:
        """Ancho, alto y fondo de su caja."""
        return None if self.unit is None else tuple(float(v) * self.unit for v in np.ptp(self.P, axis=0))

    # ------------------------------------------------------------------ guardar
    def scene(self, name: str = "Escaneo") -> dict:
        from render3d import scene as SC
        if self.unit is None:
            raise ScanError("Falta una medida: sin ella el modelo no tiene tamaño real.")
        ok, data = cv2.imencode(".jpg", self.image[..., ::-1], [cv2.IMWRITE_JPEG_QUALITY, 93])
        if not ok:
            raise ScanError("No se ha podido guardar el color.")
        sc = SC.new_scene()
        t = SC.add_texture(sc, data.tobytes(), "image/jpeg", name)
        mat = SC.add_material(sc, SC.material(name=name, color="#FFFFFF", roughness=0.7, maps={"base": t}))
        v = self.Q.ravel()
        q = np.arange(len(v)).reshape(-1, 4)
        SC.add_object(sc, SC.prim(self.P[v] * self.unit, SF.triangles(q), self.N[v], self.uv.reshape(-1, 2), mat), name)
        return sc

    def glb(self, path: str, name: str = "Escaneo") -> None:
        from render3d import scene_glb as SG
        SG.export(path, self.scene(name), name)


# ------------------------------------------------------------------ las fotos
def _focal(path: str, side: int) -> float:
    """px, por los datos de la foto; 0 si no lo dice."""
    try:
        from PIL import Image
        with Image.open(path) as im:
            f35 = float(im.getexif().get_ifd(0x8769).get(0xA405) or 0)
            a, b = im.size
    except (OSError, ValueError, TypeError):
        return 0.0
    return f35 / np.hypot(36, 24) * np.hypot(a, b) * side / max(a, b) if f35 > 0 else 0.0


def _load(path: str) -> np.ndarray:
    a = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)                          # la endereza sola
    if a is None:
        raise ScanError(f"No se puede leer «{os.path.basename(path)}».")
    k = SIDE / max(a.shape[:2])
    return cv2.resize(a, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else a


def _write(path: str, a: np.ndarray, *opts) -> None:
    ok, data = cv2.imencode(os.path.splitext(path)[1], a, list(opts))
    if not ok:
        raise ScanError("No se ha podido guardar una foto de trabajo.")
    data.tofile(path)


def _read(path: str, mode: int = cv2.IMREAD_COLOR) -> np.ndarray:
    a = cv2.imdecode(np.fromfile(path, np.uint8), mode)
    if a is None:
        raise ScanError("Una foto de trabajo está dañada. Vacía la carpeta de trabajo y repite.")
    return a


def _state(work: str) -> dict:
    try:
        with open(os.path.join(work, "estado.json"), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _keep(work: str, d: dict) -> None:
    p = os.path.join(work, "estado.json")
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(p + ".tmp", p)


def _prepare(photos: list[str], work: str, net, tell, cancelled) -> dict:
    sig = hashlib.sha256(json.dumps([VERSION, SIDE, [(os.path.abspath(p), os.path.getsize(p), os.stat(p).st_mtime_ns) for p in photos]]).encode()).hexdigest()
    st = _state(work)
    if st.get("sig") != sig:                                                                 # otras fotos: lo de antes no vale
        for d in ("fotos", "siluetas", "tapas", "situadas"):
            shutil.rmtree(os.path.join(work, d), ignore_errors=True)
        st = {"sig": sig, "names": {}, "sizes": {}, "located": ""}
    for d in ("fotos", "siluetas", "tapas"):
        os.makedirs(os.path.join(work, d), exist_ok=True)
    for i, p in enumerate(photos):
        cancelled()
        tell(i / len(photos), "Separando el objeto del fondo")
        n = f"{i + 1:04d}.jpg"
        if st["names"].get(n) == p:
            continue
        a = _load(p)
        m = M.find(a[..., ::-1], net)
        _write(os.path.join(work, "fotos", n), a, cv2.IMWRITE_JPEG_QUALITY, 96)
        _write(os.path.join(work, "siluetas", n + ".png"), np.round(m * 255).astype(np.uint8))
        _write(os.path.join(work, "tapas", n + ".png"), M.cover(m))
        st["names"][n], st["sizes"][n] = p, [a.shape[1], a.shape[0]]
        _keep(work, st)
    return st


# ------------------------------------------------------------------ la forma
def _middle(m: np.ndarray, size) -> tuple[float, float] | None:
    y, x = np.nonzero(m > 0.5)
    if len(x) < 0.0005 * m.size:
        return None
    a = size[0] / m.shape[1]
    return (float(x.mean() + 0.5) * a, float(y.mean() + 0.5) * a)


def _box(shots, sd, ax: C.Axes) -> tuple[np.ndarray, np.ndarray]:
    """Dónde buscar el objeto: primero una caja amplia, después la justa."""
    r = 0.0
    for s in shots:
        y, x = np.nonzero(sd[s.name] > 0)
        z = float(np.linalg.norm(s.eye - ax.O))
        r = max(r, float(np.hypot(np.ptp(x), np.ptp(y))) / s.f * z)
    lo, hi = np.array([-r, -r, -0.02 * r if ax.table else -r]), np.array([r, r, 1.3 * r])
    for n in (40, 56):
        step = float((hi - lo).max()) / n
        g = H.grid(lo - step, hi + step, step)
        V = H.field(shots, sd, ax, g, _skip(len(shots)))
        w = np.argwhere(V > -0.5 * step)
        if not len(w):
            raise ScanError("Las siluetas de las fotos no coinciden entre sí. Comprueba que el objeto no se ha movido entre foto y foto.")
        lo, hi = (np.array([g[k][i[k]] for k in range(3)]) for i in (w.min(0), w.max(0)))
        lo, hi = lo - step, hi + step
        if ax.table:
            lo[2] = max(lo[2], -0.02 * r)
    return lo, hi


def _footprint(shots, sd, ax: C.Axes, box) -> tuple[np.ndarray, float]:
    """El centro y el radio de su planta, a media altura."""
    lo, hi = box
    step = float((hi - lo).max()) / 40
    g = H.grid(lo - step, hi + step, step)
    o = H.field(shots, sd, ax, g, _skip(len(shots))) > 0
    k = np.nonzero(o.any((0, 1)))[0]
    w = np.argwhere(o[:, :, k[len(k) // 2]])
    if not len(w):
        return (lo[:2] + hi[:2]) / 2, float((hi - lo)[:2].min()) / 2
    return np.array([g[0][w[:, 0]].mean(), g[1][w[:, 1]].mean()]), step * float(np.sqrt(len(w) / np.pi))


def _skip(n: int) -> int:
    """Cuántas siluetas pueden equivocarse sin llevarse un trozo."""
    return 0 if n < 14 else 1 if n < 30 else 2


def _align(shots: list, alphas, sd, ax, net, photo, tell, cancelled, rounds: int = 4) -> tuple[list, dict, tuple]:
    """Volumen y cámaras, por turnos. Las fotos cuya silueta no cuadra se vuelven a recortar mirando solo donde está el objeto."""
    good, first = {s.name: 1.0 for s in shots}, list(shots)
    lo, hi = _box(shots, sd, ax)
    for r in range(rounds):
        use = [s for s in shots if good[s.name] > (0.75 if r < 2 else GOOD)] or shots
        if len(use) < FEW // 2:
            use = sorted(shots, key=lambda s: -good[s.name])[:max(3, len(shots) // 2)]
        step = float((hi - lo).max()) / COARSE
        g = H.grid(lo - 3 * step, hi + 3 * step, step)
        V = H.solid(H.field(use, sd, ax, g, _skip(len(use)), cancelled), g, step, ax.table)
        X = ax.world(SF.nets(V, g)[0])                                                       # la superficie exacta: con los puntos de dentro, el objeto encoge en cada vuelta
        if len(X) < 50:
            raise ScanError("Las siluetas de las fotos no coinciden entre sí. Comprueba que el objeto no se ha movido entre foto y foto.")
        for i, s in enumerate(shots):
            cancelled()
            tell((r + i / len(shots)) / rounds, "Afinando las cámaras con el objeto")
            a = H.agree(s, X, step, sd[s.name])
            if r == 1 and a < GOOD and photo is not None:                                    # quizá la silueta es la mala: el modelo había mirado otra cosa
                x, y, _z = s.project(X)
                q = 0.12 * max(np.ptp(x), np.ptp(y))
                im = photo(s.name)
                k = im.shape[1] / s.size[0]
                m = M.inside(im, np.array([x.min() - q, y.min() - q, x.max() + q, y.max() + q]) * k, net)
                d = M.distance(cv2.resize(m, s.size, interpolation=cv2.INTER_AREA))
                b = H.agree(s, X, step, d)
                if b > a:
                    alphas[s.name], sd[s.name], a = m, d, b
            if a > 0.7:                                                                      # con una silueta que no es la del objeto, mejor no tocarla
                t = H.fit(s, X, step, sd[s.name], first[i])
                b = H.agree(t, X, step, sd[s.name])
                if b > a:
                    shots[i], a = t, b
            good[s.name] = a
    return shots, good, (lo, hi)


def reconstruct(photos: list[str], work: str, measure: dict | None = None, net=M.default_net, tool=None, located: str = "", progress=None, cancelled=None,
                tile: int = K.TILE) -> Model:
    """El modelo con su informe. `tool`: el programa COLMAP (`colmap.find()` si no se dice); `located`: una carpeta ya situada, para no
    usarlo. `cancelled()` → bool. Lanza `ScanError` con lo que ha pasado y qué hacer."""
    photos = [os.path.abspath(p) for p in photos]
    if len(photos) < FEW:
        raise ScanError(f"Hacen falta al menos {FEW} fotos dando la vuelta al objeto; mejor entre 40 y 60.")
    tool = tool or ("" if located else CM.find())
    if not tool and not located:
        raise ScanError(CM.MISSING)
    import disco
    try:
        disco.require(work, WORK_BYTES * len(photos), "el escaneo")
    except disco.NoCabe as e:
        raise ScanError(str(e)) from None
    os.makedirs(work, exist_ok=True)

    def stop():
        if cancelled is not None and cancelled():
            raise Cancelled()

    def part(a, b):
        return lambda x, text: progress(a + (b - a) * x, text) if progress is not None else None

    st = _prepare(photos, work, net, part(0, 0.3), stop)
    if not located:
        located = os.path.join(work, st["located"]) if st["located"] else ""
        if not (located and os.path.isfile(os.path.join(located, "images.txt"))):
            n = next(iter(st["sizes"]))
            located = CM.locate(work, "fotos", "tapas", tool, _focal(st["names"][n], max(st["sizes"][n])), st["sizes"][n], part(0.3, 0.6), stop)
            st["located"] = os.path.relpath(located, work)
            _keep(work, st)
    cams = C.read(located)
    tell = part(0.6, 0.8)
    alphas, mid = {}, {}
    for n, s in cams.shots.items():
        a = _read(os.path.join(work, "siluetas", n + ".png"), cv2.IMREAD_GRAYSCALE) / np.float32(255)
        c = _middle(a, s.size)
        if c is not None:
            alphas[n], mid[n] = a, c
    if len(alphas) < FEW:
        raise ScanError(f"Solo se han podido situar {len(alphas)} de {len(photos)} fotos. Faltan fotos entre medias o dibujo alrededor del objeto.")
    ax = C.axes(cams, mid)
    shots = [cams.shots[n].scaled(min(SHAPE_SIDE, max(cams.shots[n].size))) for n in sorted(alphas)]
    sd = {s.name: M.distance(cv2.resize(alphas[s.name], s.size, interpolation=cv2.INTER_AREA)) for s in shots}
    rgb = lambda n: np.ascontiguousarray(_read(os.path.join(work, "fotos", n))[..., ::-1])   # noqa: E731
    ax = C.support(cams, ax, *_footprint(shots, sd, ax, _box(shots, sd, ax)))
    shots, good, box = _align(shots, alphas, sd, ax, net, rgb, tell, stop)
    use = [s for s in shots if good[s.name] >= GOOD]
    if len(use) < FEW:
        raise ScanError("Las siluetas de las fotos no coinciden entre sí. Comprueba que el objeto no se ha movido entre foto y foto.")
    tell(1.0, "Sacando la forma")
    lo, hi = box
    step = float((hi - lo).max()) / FINE
    g = H.grid(lo - 3 * step, hi + 3 * step, step)
    P, Q = SF.nets(H.solid(H.field(use, sd, ax, g, _skip(len(use)), stop), g, step, ax.table), g)
    if not len(Q):
        raise ScanError("No ha salido ninguna forma. Las fotos no dan la vuelta al objeto.")
    P, Q, loose = SF.biggest(P, Q)
    P = SF.smooth(P, Q)
    N = SF.normals(P, Q)
    # las fotos, al tamaño con el que se han afinado sus cámaras: cuadran igual
    big = {s.name: s.scaled(max(cams.shots[s.name].size)) for s in use}
    sd_big = {n: M.distance(alphas[n]) for n in big}
    under = (P[Q].mean(1)[:, 2] < 2 * step) & (N[Q].mean(1)[:, 2] < -0.5) if ax.table else None   # apoyado en la mesa: no hay foto que lo vea
    paint = K.paint(list(big.values()), rgb, sd_big, ax, P, Q, N, step, tile, stop, under)
    if progress is not None:
        progress(1.0, "Terminado")
    A = np.array([[1.0, 0, 0], [0, 0, 1.0], [0, -1.0, 0]])                                   # Z arriba → Y arriba, sin espejo
    m = Model(P @ A.T, Q, N @ A.T, paint["uv"], paint["image"])
    flat = m.P.min(0) + np.ptp(m.P, axis=0) / 2
    m.P -= [flat[0], m.P[:, 1].min(), flat[2]]
    notes = []
    if not ax.table:
        notes.append("No se ha encontrado la mesa: la parte de abajo y la vertical son aproximadas.")
    low = min(np.degrees(np.arcsin(np.clip((ax.local(s.eye) / np.linalg.norm(ax.local(s.eye)))[2], -1, 1))) for s in use)
    if low > 15:
        notes.append("Faltan fotos a la altura del objeto: la parte de arriba puede salir abombada y el alto, de más. Para poner el tamaño, mejor un ancho.")
    if len(use) < 24:
        notes.append(f"Solo {len(use)} fotos han servido para la forma. Con 40 o más sale mejor.")
    if paint["unseen"] > 0.05:
        notes.append(f"El {paint['unseen'] * 100:.0f} % de la superficie no sale en ninguna foto; su color es el de lo que tiene al lado.")
    notes.append("Los huecos hacia dentro, como el interior de una taza, salen macizos.")
    m.report = {"photos": len(photos), "located": len(cams.shots), "used": len(use), "agree": round(float(np.median([good[s.name] for s in use])), 4),
                "bad": [os.path.basename(st["names"][s.name]) for s in shots if good[s.name] < GOOD], "table": ax.table, "lowest_deg": round(float(low), 1), "loose": loose, "unseen": round(paint["unseen"], 4),
                "faces": len(Q), "notes": notes, "engine": "siluetas", "version": VERSION, "scaled": False}
    m.measure(measure)
    return m
