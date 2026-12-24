"""Las capas de resina como imágenes (numpy + OpenCV, sin Qt): qué puntos de la pantalla se encienden en cada una.

    st = Stack(malla_o_mallas, impresora)       # ya en su sitio de la cama; st.count, st.image(k), st.z(k)
    write("cuba.zip", st, material)             # 00001.png… y capas.json; una carpeta comprimida normal, no el formato de ninguna impresora
    compare("cuba.zip", malla_o_mallas)         # lo escrito, medido contra la pieza

Un punto se enciende si su centro está dentro de la pieza a media altura de la capa, contando vueltas: dos cuerpos que se meten uno en
otro dan un macizo. `aa` = 2 o 4: bordes suavizados con grises (la parte del punto que queda dentro, en cuartos o dieciseisavos).

La imagen se ve **desde arriba**, con el fondo de la cama arriba; en espejo si la ficha lo pide (`mirror`). Si la ficha no lo dice, sale sin
espejo y se avisa: impresa al revés, una pieza con texto o con lado bueno no vale. Nada de esto se ha probado aún en una impresora.
"""
from __future__ import annotations

import collections
import concurrent.futures as cf
import json
import math
import os
import zipfile

import cv2
import numpy as np

from sculpt import mesh as M
from sculpt.progress import beat, tick

from . import cards as K
from .check import _buried, open_edges
from .layers import Exact
from .piece import join

GROUP = 32                                  # capas que se preparan juntas
THREADS = 4
MAX_LAYERS = 100_000
FORMAT, VERSION = "phootflow-resin-layers", 1


class Stack:
    def __init__(self, meshes, printer: dict, aa: int = 1, layer_mm: float | None = None, px: tuple[int, int] | None = None):
        """`meshes`: (pos, tri) o una lista. `px`: otra cantidad de puntos, para mirar sin tanto detalle."""
        lack = [K.NAMES[k] for k in ("x_mm", "y_mm", "z_mm") + (() if px else ("px_x", "px_y")) + (() if layer_mm else ("layer_mm",)) if not printer.get(k)]
        if lack:
            raise ValueError("Falta en la ficha: " + ", ".join(lack))
        if aa not in (1, 2, 4):
            raise ValueError("El suavizado es 1, 2 o 4")
        meshes = [meshes] if isinstance(meshes, tuple) else list(meshes)
        self.p, self.t = join([{"pos": np.asarray(p, float), "tri": t} for p, t in meshes])
        if not len(self.t) or len(open_edges(self.p, self.t)):
            raise ValueError("Antes de cortarla en capas hay que arreglar la malla")
        self.w, self.h = (int(px[0]), int(px[1])) if px else (int(printer["px_x"]), int(printer["px_y"]))
        self.size = float(printer["x_mm"]), float(printer["y_mm"])
        self.pitch = self.size[0] / self.w, self.size[1] / self.h
        self.layer, self.aa, self.mirror = float(layer_mm or printer["layer_mm"]), aa, printer.get("mirror")
        lo, hi = self.p.min(axis=0), self.p.max(axis=0)
        if lo.min() < -1e-6 or hi[0] > self.size[0] + 1e-6 or hi[1] > self.size[1] + 1e-6 or hi[2] > printer["z_mm"] + 1e-6:
            raise ValueError("Se sale de la zona de impresión")
        self.count = max(1, math.ceil(hi[2] / self.layer - 1e-6))
        if self.count > MAX_LAYERS:
            raise ValueError("Son demasiadas capas: revisa la altura de capa")
        z = self.p[self.t][:, :, 2]
        # capas cuyo plano puede cortarla, con una de más a cada lado: quien decide es `segments`, o un punto justo en el plano dejaría un lado suelto
        self.first = np.ceil(z.min(axis=1) / self.layer - 0.5).astype(np.int64) - 1
        self.last = np.ceil(z.max(axis=1) / self.layer - 0.5).astype(np.int64) + 1
        # la caja de lo que hay, en puntos: lo demás es negro y no se toca
        s = np.array([self.w * aa / self.size[0], self.h * aa / self.size[1]])
        a, b = np.floor(lo[:2] * s).astype(int) // aa * aa, -(np.floor(-hi[:2] * s).astype(int) // aa) * aa
        self.x0, self.y0 = np.clip(a, 0, None)
        self.x1, self.y1 = min(int(b[0]) + aa, self.w * aa), min(int(b[1]) + aa, self.h * aa)
        self._kept: tuple = (-1, None)

    def z(self, k: int) -> float:
        """A media altura de la capa: donde se mira."""
        return (k + 0.5) * self.layer

    def _tris(self, k: int) -> np.ndarray:
        g = k // GROUP
        got, ids = self._kept
        if got != g:
            ids = np.nonzero((self.first < (g + 1) * GROUP) & (self.last > g * GROUP))[0]
            self._kept = g, ids
        return ids[(self.first[ids] <= k) & (self.last[ids] > k)]

    def segments(self, k: int) -> np.ndarray:
        """Los cortes de la capa en mm, (n, 2, 2), con la pieza a la izquierda. Dos caras vecinas dan el mismo punto, bit a bit."""
        t = self.t[self._tris(k)]
        if not len(t):
            return np.zeros((0, 2, 2))
        h = self.z(k)
        up = self.p[t, 2] > h
        n = up.sum(axis=1)
        t, up, n = t[(n == 1) | (n == 2)], up[(n == 1) | (n == 2)], n[(n == 1) | (n == 2)]
        one = np.where(n[:, None] == 1, up, ~up).argmax(axis=1)                            # el que está solo a su lado
        i = np.arange(len(t))
        a, b, c = t[i, one], t[i, (one + 1) % 3], t[i, (one + 2) % 3]

        def cross(u, v):
            u, v = np.minimum(u, v), np.maximum(u, v)
            pu, pv = self.p[u], self.p[v]
            s = (h - pu[:, 2]) / (pv[:, 2] - pu[:, 2])
            return pu[:, :2] + (pv[:, :2] - pu[:, :2]) * s[:, None]
        ab, ca = cross(a, b), cross(c, a)
        alone_up = (n == 1)[:, None]
        return np.stack([np.where(alone_up, ab, ca), np.where(alone_up, ca, ab)], axis=1)

    def _turns(self, k: int) -> np.ndarray:
        """Cuántos cuerpos hay en cada punto de la caja (y, x), a la resolución fina, con y hacia el fondo."""
        W, H, a = self.x1 - self.x0, self.y1 - self.y0, self.aa
        acc = np.zeros((H, W + 1), np.int16)
        g = self.segments(k)
        if len(g):
            q = g / (self.pitch[0] / a, self.pitch[1] / a) - (self.x0 + 0.5, self.y0 + 0.5)          # el centro del punto (i, j) está en (i, j)
            (x1, y1), (x2, y2) = q[:, 0].T, q[:, 1].T
            r1, r2 = np.ceil(y1).astype(np.int64), np.ceil(y2).astype(np.int64)
            lo, num = np.minimum(r1, r2), np.abs(r2 - r1)
            on = np.nonzero(num)[0]
            f = np.repeat(on, num[on])
            row = np.arange(len(f)) - np.repeat(np.cumsum(num[on]) - num[on], num[on]) + lo[f]
            x = x1[f] + (row - y1[f]) * (x2[f] - x1[f]) / (y2[f] - y1[f])
            col = np.clip(np.ceil(x), 0, W).astype(np.int64)
            ok = (row >= 0) & (row < H)
            np.add.at(acc, (row[ok], col[ok]), np.where(r2 > r1, -1, 1)[f][ok].astype(np.int16))
        return np.cumsum(acc, axis=1, dtype=np.int16, out=acc)[:, :-1]

    def _box(self, k: int) -> np.ndarray:
        return (self._turns(k) > 0).view(np.uint8)

    def image(self, k: int) -> np.ndarray:
        """La capa entera (px_y, px_x), 0 a 255, vista desde arriba con el fondo de la cama arriba."""
        a, box = self.aa, self._box(k)
        if a > 1:
            H, W = box.shape
            box = box.reshape(H // a, a, W // a, a).sum(axis=(1, 3), dtype=np.uint16)
            box = (box * 255 // (a * a)).astype(np.uint8)
        else:
            box = box * np.uint8(255)
        out = np.zeros((self.h, self.w), np.uint8)
        y0, x0 = self.y0 // a, self.x0 // a
        out[y0:y0 + box.shape[0], x0:x0 + box.shape[1]] = box
        out = out[::-1]
        return np.ascontiguousarray(out[:, ::-1] if self.mirror else out)

    def area(self, k: int) -> float:
        """mm² exactos del corte, por sus lados (si nada se mete en otra cosa)."""
        g = self.segments(k)
        return float((g[:, 0, 0] * g[:, 1, 1] - g[:, 1, 0] * g[:, 0, 1]).sum() / 2)


def look(meshes, printer: dict, px_mm: float = 0.2) -> dict:
    """Islas, ventosas y huecos con las capas de verdad (`layers.look`), mirando la pantalla en puntos de `px_mm`."""
    from . import layers as L
    st = Stack(meshes, printer, px=(max(1, round(printer["x_mm"] / px_mm)), max(1, round(printer["y_mm"] / px_mm))))
    W, H = st.x1 - st.x0, st.y1 - st.y0
    if W * H * st.count > 1_500_000_000:
        raise ValueError("Es demasiado grande para mirarla con ese detalle")
    grid = np.zeros((W + 2, H + 2, st.count), bool)
    for k in range(st.count):
        beat()
        grid[1:-1, 1:-1, k] = st._box(k).T
    org = np.array([(st.x0 - 0.5) * st.pitch[0], (st.y0 - 0.5) * st.pitch[1], st.layer / 2])
    if abs(st.pitch[0] - st.pitch[1]) > 0.02 * st.pitch[0]:
        raise ValueError("Los puntos tienen que ser cuadrados para mirar las islas")
    return L.look({"in": grid, "org": org, "v": st.pitch[0], "vz": st.layer})


def _png(img: np.ndarray, two: bool) -> bytes:
    ok, buf = cv2.imencode(".png", img, [cv2.IMWRITE_PNG_COMPRESSION, 1, cv2.IMWRITE_PNG_STRATEGY, cv2.IMWRITE_PNG_STRATEGY_RLE] + ([cv2.IMWRITE_PNG_BILEVEL, 1] if two else []))
    if not ok:
        raise OSError("No se ha podido escribir la capa")
    return buf.tobytes()


def missing(printer: dict) -> list[str]:
    """Lo que falta en la ficha para cortar en capas."""
    return [K.NAMES[k] for k in ("x_mm", "y_mm", "z_mm", "px_x", "px_y", "layer_mm") if not printer.get(k)]


def write(path: str, st: Stack, material: dict | None = None, overwrite: bool = False, threads: int = THREADS) -> dict:
    """Todas las capas en un .zip. Nunca hay más de unas pocas en memoria. {"path", "layers", "bytes", "lit_mm3", "most_mm2", "notes"}."""
    if os.path.exists(path) and not overwrite:
        raise ValueError("Ya hay un archivo con ese nombre")
    mt, dot, part = material or {}, st.pitch[0] * st.pitch[1], path + ".part"
    notes = [] if st.mirror is not None else ["La ficha no dice si tu impresora pide las imágenes en espejo: compruébalo antes de imprimir"]
    lack = [K.NAMES[k] for k in ("exposure_s", "bottom_exposure_s", "bottom_layers") if mt.get(k) is None]
    if lack:
        notes.append("Los segundos de luz van vacíos. Falta en la ficha: " + ", ".join(lack))

    def one(k):
        img = st.image(k)
        return _png(img, st.aa == 1), float(img.sum(dtype=np.uint64)) / 255 * dot
    lit = []
    try:
        with zipfile.ZipFile(part, "w", zipfile.ZIP_STORED, allowZip64=True) as z, cf.ThreadPoolExecutor(threads) as ex:
            wait: collections.deque = collections.deque()
            try:
                for k in range(st.count):
                    st._tris(k)                            # el grupo de caras lo prepara este hilo: los demás solo lo leen
                    wait.append(ex.submit(one, k))
                    if len(wait) >= threads * 2 or (k + 1) % GROUP == 0 or k == st.count - 1:
                        while wait and (len(wait) >= threads * 2 or (k + 1) % GROUP == 0 or k == st.count - 1):
                            b, a = wait.popleft().result()
                            z.writestr(f"{len(lit) + 1:05d}.png", b)
                            lit.append(a)
                            tick(len(lit) / st.count)
            finally:
                for f in wait:
                    f.cancel()
            low = mt.get("bottom_layers")
            z.writestr("capas.json", json.dumps({
                "format": FORMAT, "version": VERSION, "layers": st.count, "layer_mm": st.layer, "px": [st.w, st.h], "size_mm": st.size, "antialias": st.aa,
                "view": "desde arriba, con el fondo de la cama arriba", "mirror": st.mirror, "exposure_s": mt.get("exposure_s"),
                "bottom_exposure_s": mt.get("bottom_exposure_s"), "bottom_layers": None if low is None else int(low), "area_mm2": [round(a, 4) for a in lit]},
                ensure_ascii=False, indent=1))
        os.replace(part, path)
    finally:
        if os.path.exists(part):
            os.remove(part)
    return {"path": path, "layers": st.count, "bytes": os.path.getsize(path), "lit_mm3": sum(lit) * st.layer, "most_mm2": max(lit), "notes": notes}


def compare(path: str, meshes, samples: int = 20_000, spots: int = 40) -> dict:
    """Lo que hay **en el archivo** contra la pieza: volumen, superficie de cada capa y, en `samples` puntos de la piel, qué falta y qué sobra.

    {"volume": [pieza, capas], "off": diferencia en tanto por uno, "worst_layer": {"k", "mm2", "want"}, "step_mm": lo que puede desviarse una
     piel por el tamaño de punto y de capa, "overlap": hay cuerpos metidos uno en otro (sin volumen que comparar), "missing": {"share", "at"}, "extra": {"share", "at"}, "ok"}

    `missing`: piel sin nada encendido a menos de `step_mm`: un detalle más fino que un punto. `extra`: encendido más allá de `step_mm`, por fuera.
    """
    meshes = [meshes] if isinstance(meshes, tuple) else list(meshes)
    p, t = join([{"pos": np.asarray(q, float), "tri": f} for q, f in meshes])
    with zipfile.ZipFile(path) as z:
        d = json.loads(z.read("capas.json"))
        n, (w, h), size, lay = d["layers"], d["px"], d["size_mm"], d["layer_mm"]
        px = np.array([size[0] / w, size[1] / h, lay])
        step = float(np.linalg.norm(px)) * 1.001
        # puntos al azar por superficie, y su entorno de un paso
        f = M.face_normals(p, t)
        a = np.linalg.norm(f, axis=1)
        rng = np.random.default_rng(4)
        k = rng.choice(len(t), samples, p=a / a.sum())
        u = np.sqrt(rng.random(samples))[:, None]
        v = rng.random(samples)[:, None]
        q = p[t[k, 0]] * (1 - u) + p[t[k, 1]] * u * (1 - v) + p[t[k, 2]] * u * v
        out = q + f[k] / a[k, None] * step
        near, wrong = np.zeros(samples, bool), np.zeros(samples, bool)
        lq, lo = np.floor(q[:, 2] / lay).astype(np.int64), np.floor(out[:, 2] / lay).astype(np.int64)
        by_q, by_o = np.argsort(lq, kind="stable"), np.argsort(lo, kind="stable")
        area, flat = np.zeros(n), Stack((p, t), {"x_mm": size[0], "y_mm": size[1], "z_mm": n * lay + lay, "layer_mm": lay}, px=(w, h))
        worst = {"k": 0, "mm2": 0.0, "want": 0.0}

        def dots(x):
            return np.floor(x[:, 0] / px[0]).astype(np.int64), np.floor(x[:, 1] / px[1]).astype(np.int64)
        for i in range(n):
            tick(i / n)
            img = cv2.imdecode(np.frombuffer(z.read(f"{i + 1:05d}.png"), np.uint8), cv2.IMREAD_GRAYSCALE)
            if img is None or img.shape != (h, w):
                raise ValueError(f"La capa {i + 1} no se lee")
            img = (img[:, ::-1] if d["mirror"] else img)[::-1]
            area[i] = float(img.sum(dtype=np.uint64)) / 255 * px[0] * px[1]
            want = flat.area(i)
            if abs(area[i] - want) > abs(worst["mm2"] - worst["want"]):
                worst = {"k": i, "mm2": float(area[i]), "want": want}
            s = by_q[np.searchsorted(lq[by_q], i - 1):np.searchsorted(lq[by_q], i + 1, "right")]     # su capa y las de al lado
            x, y = dots(q[s])
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    X, Y = x + dx, y + dy
                    ok = (X >= 0) & (X < w) & (Y >= 0) & (Y < h)
                    near[s[ok]] |= img[Y[ok], X[ok]] > 0
            s = by_o[np.searchsorted(lo[by_o], i):np.searchsorted(lo[by_o], i, "right")]
            x, y = dots(out[s])
            ok = (x >= 0) & (x < w) & (y >= 0) & (y < h)
            wrong[s[ok]] = img[y[ok], x[ok]] > 0
    k = np.nonzero(wrong)[0]
    if len(k):                                             # el centro de ese punto, contra toda la pieza: en un rincón o una ranura es de la cara de al lado
        c = (np.floor(out[k] / px) + 0.5) * px
        wrong[k] = ~_buried(p, t, c) & (Exact(p, t, max(4 * step, (a.sum() / 2 / 200_000) ** 0.5)).at(c, k=10)[2] > step)
    # dos cuerpos metidos uno en otro: la suma de sus volúmenes no es lo que se imprime
    small = Stack((p, t), {"x_mm": size[0], "y_mm": size[1], "z_mm": n * lay + lay, "layer_mm": lay}, px=(max(w // 8, 1), max(h // 8, 1)))
    both = M.components(t, len(p))[0] > 1 and any(small._turns(i).max(initial=0) > 1 for i in range(0, n, max(1, n // 200)))
    vol = M.volume(p, t)
    lit = float(area.sum() * lay)
    return {"volume": [None if both else vol, lit], "off": None if both else lit / vol - 1, "worst_layer": None if both else worst, "step_mm": step, "overlap": both,
            "missing": {"share": float((~near).mean()), "at": q[~near][:spots].tolist()}, "extra": {"share": float(wrong.mean()), "at": q[wrong][:spots].tolist()},
            "ok": bool(near.all() and not wrong.any())}
