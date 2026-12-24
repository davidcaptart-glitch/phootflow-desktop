"""De unas fotos dando la vuelta a un objeto a su modelo 3D con color y en milímetros (sin Qt). El método que funcionó con un objeto real.

    m = reconstruct(fotos, trabajo, measure={"what": "height", "mm": 95})
    m.size_mm(), m.report, m.glb(ruta)         # m.report["weak"]: dónde faltan fotos, y al lado de cuál

1. El objeto se separa del fondo en cada foto (`masks`). 2. COLMAP sitúa las cámaras con el objeto **tapado** (`colmap`). 3. Las cámaras
se afinan con las siluetas y sale el volumen (`hull`). 4. Una medida conocida da el tamaño. 5. El color sale de las fotos (`color`).

En `trabajo` quedan las fotos reducidas (sin GPS ni otros datos), las siluetas y las cámaras: repetir con las mismas fotos sigue desde ahí, y al
añadir fotos solo se trabaja con las nuevas.
Las originales no se tocan. Las fotos no salen de este equipo.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import shutil
import zipfile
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
VERSION = 2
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

    def trim(self, mm: float) -> float:
        """Con el tamaño puesto por otra medida, aplana la tapa abombada que sale cuando ninguna foto ve el borde de arriba de canto. Devuelve
        cuántos mm ha quitado. Solo quita: a un modelo bajo no le añade nada, y si sobra más de un 10 % es que algo está mal y no lo tapa."""
        if self.unit is None:
            raise ScanError("Primero hace falta una medida.")
        top, was = mm / self.unit, float(self.P[:, 1].max())
        if not (np.isfinite(mm) and mm > 0) or not 1.002 < was / top < 1.10:
            return 0.0
        self.P = np.c_[self.P[:, 0], np.minimum(self.P[:, 1], top), self.P[:, 2]]
        self.N = SF.normals(self.P, self.Q)
        self.report["trimmed_mm"] = round((was - top) * self.unit, 2)
        return (was - top) * self.unit

    def check(self, m: dict) -> float:
        """Una segunda medida, para comprobar: cuánto se equivoca el modelo, en tanto por uno (+ = sale grande)."""
        if self.unit is None:
            raise ScanError("Primero hace falta una medida.")
        return self._length(m) * self.unit / float(m["mm"]) - 1

    def size_mm(self) -> tuple[float, float, float] | None:
        """Ancho, alto y fondo de su caja."""
        return None if self.unit is None else tuple(float(v) * self.unit for v in np.ptp(self.P, axis=0))

    # ------------------------------------------------------------------ guardar
    def dump(self) -> bytes:
        """Todo menos el tamaño, para poder poner otra medida sin repetir nada."""
        ok, data = cv2.imencode(".png", self.image[..., ::-1])
        if not ok:
            raise ScanError("No se ha podido guardar el color.")
        f = io.BytesIO()
        np.savez_compressed(f, P=self.P.astype(np.float32), Q=self.Q.astype(np.int32), N=self.N.astype(np.float32), uv=self.uv.astype(np.float32), image=data,
                            report=np.frombuffer(json.dumps(self.report, ensure_ascii=False).encode(), np.uint8))
        return f.getvalue()

    @staticmethod
    def load(data: bytes) -> "Model":
        try:
            with np.load(io.BytesIO(data), allow_pickle=False) as z:
                im = cv2.imdecode(z["image"], cv2.IMREAD_COLOR)
                r = json.loads(z["report"].tobytes().decode())
                return Model(z["P"].astype(float), z["Q"].astype(int), z["N"].astype(float), z["uv"].astype(float), im[..., ::-1].copy(), None, dict(r, scaled=False))
        except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile):
            raise ScanError("El modelo guardado está dañado. Vuelve a hacerlo: las fotos siguen ahí.") from None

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


def _sha(path: str) -> str:
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for b in iter(lambda: f.read(1 << 20), b""):
                h.update(b)
    except OSError:
        raise ScanError(f"No se puede leer «{os.path.basename(path)}».") from None
    return h.hexdigest()


def _prepare(photos: list[str], work: str, net, tell, cancelled) -> dict:
    """Las fotos reducidas y recortadas. Lo hecho con una foto vale mientras la foto sea la misma, esté donde esté."""
    st = _state(work)
    if st.get("version") != VERSION or st.get("side") != SIDE or not all(isinstance(st.get(k), dict) for k in ("names", "sizes", "focals", "sha")):
        for d in ("fotos", "siluetas", "tapas", "situadas"):
            shutil.rmtree(os.path.join(work, d), ignore_errors=True)
        CM.forget(work)
        st = {"version": VERSION, "side": SIDE, "names": {}, "sizes": {}, "focals": {}, "sha": {}, "located": ""}
    for d in ("fotos", "siluetas", "tapas"):
        os.makedirs(os.path.join(work, d), exist_ok=True)
    want = {}
    for p in photos:
        cancelled()
        want.setdefault(_sha(p), p)                                                          # la misma foto dos veces no aporta nada
    gone = [n for n, h in st["sha"].items() if h not in want]
    if gone:                                                                                 # sin una de antes, los emparejamientos ya no valen; los recortes, sí
        for n in gone:
            for d, e in (("fotos", ""), ("siluetas", ".png"), ("tapas", ".png")):
                with contextlib.suppress(FileNotFoundError):
                    os.remove(os.path.join(work, d, n + e))
            for k in ("names", "sizes", "focals", "sha"):
                st[k].pop(n, None)
        CM.forget(work)
        st["located"] = ""
        _keep(work, st)
    have, n = {h: k for k, h in st["sha"].items()}, max((int(k[:4]) for k in st["sha"]), default=0)
    new = [(h, p) for h, p in want.items() if h not in have]
    for h, k in have.items():
        st["names"][k] = want[h]
    for i, (h, p) in enumerate(new):
        cancelled()
        tell(i / len(new), "Separando el objeto del fondo")
        n += 1
        k = f"{n:04d}.jpg"
        a = _load(p)
        m = M.find(a[..., ::-1], net)
        _write(os.path.join(work, "fotos", k), a, cv2.IMWRITE_JPEG_QUALITY, 96)
        _write(os.path.join(work, "siluetas", k + ".png"), np.round(m * 255).astype(np.uint8))
        _write(os.path.join(work, "tapas", k + ".png"), M.cover(m))
        st["names"][k], st["sizes"][k], st["focals"][k], st["sha"][k], st["located"] = p, [a.shape[1], a.shape[0]], round(_focal(p, max(a.shape[:2])), 2), h, ""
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


def _volume(shots, sd, ax: C.Axes, box, points: int, cancelled=None) -> tuple[np.ndarray, list, float, tuple]:
    """El volumen, sus puntos, el paso y la caja. Si el objeto llega a una pared, la caja se agranda por ahí y se repite: con las cámaras aún sin
    afinar, un asa fina no aparece, y con la primera caja saldría después cortada por un plano."""
    lo, hi = (np.array(v, float) for v in box)
    for last in (*[False] * 8, True):
        step = float((hi - lo).max()) / points
        g = H.grid(lo - 3 * step, hi + 3 * step, step)
        V = H.field(shots, sd, ax, g, _skip(len(shots)), cancelled)
        more = 0.2 * float((hi - lo).max())
        grown = False
        for k in range(3):
            W = np.moveaxis(V, k, 0)
            if (W[0] > 0).any() and not (k == 2 and ax.table):
                lo[k], grown = lo[k] - more, True
            if (W[-1] > 0).any():
                hi[k], grown = hi[k] + more, True
        if last or not grown:
            return H.solid(V, g, step, ax.table), g, step, (lo, hi)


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
    box = _box(shots, sd, ax)
    for r in range(rounds):
        use = [s for s in shots if good[s.name] > (0.75 if r < 2 else GOOD)] or shots
        if len(use) < FEW // 2:
            use = sorted(shots, key=lambda s: -good[s.name])[:max(3, len(shots) // 2)]
        V, g, step, box = _volume(use, sd, ax, box, COARSE, cancelled)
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
    return shots, good, box


LAPS = ((0, "a la altura del objeto"), (35, "desde media altura"), (62, "casi desde arriba"))
GAP = 50.0                                   # grados sin fotos, en una vuelta, que ya se notan


def weak(use, ax: C.Axes, names: dict, bad=()) -> list[dict]:
    """Dónde conviene hacer más fotos: {"why": "gap" | "lap" | "bad", "text", "near" (la foto que sirve de guía), "turn" (grados; + = a tu derecha), "tilt"}.

    La guía es una foto ya hecha: «ponte como en esta y muévete a tu derecha» lo entiende cualquiera; «a 130° de azimut», nadie."""
    E = np.array([ax.local(s.eye) for s in use])
    el = np.degrees(np.arcsin(np.clip(E[:, 2] / np.linalg.norm(E, axis=1), -1, 1)))
    az = np.degrees(np.arctan2(E[:, 1], E[:, 0])) % 360
    lap = np.array([0 if e < 22 else 1 if e < 50 else 2 for e in el], int)
    file = lambda i: os.path.basename(names[use[i].name])                                    # noqa: E731
    out = []
    for k, (tilt, say) in enumerate(LAPS):
        i = np.nonzero(lap == k)[0]
        if len(i) < 3:
            j = int(np.argmin(np.abs(el - tilt)))
            out.append({"why": "lap", "text": f"Falta la vuelta {say}: unas {'8' if k == 2 else '16'} fotos.", "near": file(j), "turn": 0.0, "tilt": round(tilt - float(el[j]), 1)})
            continue
        if k == 2:                                                                           # desde arriba con unas pocas basta
            continue
        i = i[np.argsort(az[i])]
        d = np.diff(np.r_[az[i], az[i[0]] + 360])
        for g in np.argsort(-d)[:3]:
            if d[g] > GAP:
                out.append({"why": "gap", "text": f"Falta un lado, {say}: unas {int(np.ceil(d[g] / 18)) - 1} fotos.", "near": file(i[g]), "turn": round(float(d[g]) / 2, 1), "tilt": 0.0})
    out += [{"why": "bad", "text": "Esta foto no ha servido: repítela desde el mismo sitio.", "near": os.path.basename(names[n]), "turn": 0.0, "tilt": 0.0} for n in list(bad)[:6]]
    return out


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
            located = CM.locate(work, "fotos", "tapas", tool, {n: (*st["sizes"][n], st["focals"][n]) for n in st["sizes"]}, part(0.3, 0.6), stop)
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
    V, g, step, _box_ = _volume(use, sd, ax, box, FINE, stop)
    P, Q = SF.nets(SF.untie(V), g)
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
                "bad": [os.path.basename(st["names"][s.name]) for s in shots if good[s.name] < GOOD], "table": ax.table, "lowest_deg": round(float(low), 1), "weak": weak(use, ax, st["names"], [s.name for s in shots if good[s.name] < GOOD]), "loose": loose, "unseen": round(paint["unseen"], 4),
                "faces": len(Q), "notes": notes, "engine": "siluetas", "version": VERSION, "scaled": False}
    m.measure(measure)
    return m
