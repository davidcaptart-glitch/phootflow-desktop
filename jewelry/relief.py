"""El relieve hecho en SCULPT (sin Qt ni OCCT): la joya hecha figura, lo que ha cambiado y cómo se vuelve a poner sobre la pieza exacta (D-370, D-373).

La joya de FORMS nunca se cambia por la malla de SCULPT: se guarda **solo lo que se ha movido** cada punto, en `<cfg>/joyeria/manos/<huella>.npz`, y se pone sobre
la terminada y la fundida cada vez que se hacen, con las gemas, las garras y el hueco del dedo intactos. En otra talla el relieve va en el mismo ángulo: se estira
o se encoge con el aro a lo largo, y a lo ancho y en altura queda igual.
"""
from __future__ import annotations

import functools
import hashlib
import io
import json
import math
import os
from dataclasses import dataclass

import numpy as np

from sculpt import mesh as SM
from sculpt import remesh as RM

from . import heads as H
from . import pieces as PC
from . import rings as R

TRIS = 400_000                                                 # la figura que se lleva a SCULPT, como mucho
WORK = 0.13                                                    # mm: el lado de sus triángulos donde se esculpe
ROUGH = {"deflection": 0.03, "angle": 15.0, "f64": True}         # la malla de partida (`make.Job.rough`): la fina trae astillas que se multiplican al partir
EDGE = 0.10                                                    # mm: lo fina que va la joya donde hay relieve
SOFT = 0.3                                                     # mm de paso entre lo bloqueado y lo libre
FAR = 0.6                                                      # mm: más lejos de donde se esculpió no es ese sitio
CELL = 0.4


def up(p, ring: dict | None = None) -> np.ndarray:
    """De los ejes de la joya a los de SCULPT (Y arriba). Un colgante, unos pendientes o una pulsera ya se modelan de pie."""
    p = np.asarray(p, float)
    if ring is not None and PC.ours(ring):
        return p
    return np.stack([p[..., 0], p[..., 2], -p[..., 1]], axis=-1)


def down(p, ring: dict | None = None) -> np.ndarray:
    p = np.asarray(p, float)
    if ring is not None and PC.ours(ring):
        return p
    return np.stack([p[..., 0], -p[..., 2], p[..., 1]], axis=-1)


def hold(ring: dict, p: np.ndarray, cast: dict | None = None) -> np.ndarray:
    """Cuánto está bloqueado cada punto (1 = no se toca): el hueco del dedo y lo de alrededor de cada gema."""
    r = R.clean(ring)
    v, p = R.values(r, cast), np.asarray(p, float)
    if PC.ours(r):
        out, mine = PC.kept(r, v, p, SOFT), PC.stones(r)
    else:
        out, mine = np.clip(1 - (np.hypot(p[:, 0], p[:, 2]) - v["aro_dentro"] - 0.02) / SOFT, 0, 1), R.stones_at(r)
    hand = {g["id"] for g in r.get("extra") or ()}
    for s in mine:
        q = (p - s["at"]) @ s["m"].T
        most = s["stone"]["w"] / 2 + 0.35 if s["id"] in hand or s["setting"]["type"] == "beads" and PC.ours(r) else H.reach(s["stone"], s["setting"], True) + 0.35
        near = np.clip(1 - (np.hypot(q[:, 0], q[:, 1]) - most) / SOFT, 0, 1)
        out = np.maximum(out, np.where(q[:, 2] > -1.5 * s["stone"]["w"] - 1.0, near, 0))
    return out


def outer(ring: dict, cast: dict | None = None) -> float:
    """El radio del aro por fuera, que es lo que estira o encoge el relieve de una talla a otra. Las demás joyas no lo mueven."""
    return 10.0 if PC.ours(ring) else R.values(R.clean(ring), cast)["aro_fuera"]


def _under(ring: dict) -> str:
    """Lo que tiene debajo: si cambia, puede no encajar."""
    r = R.clean(ring)
    return json.dumps([r["base"], r["size"] if r["kind"] == "bracelet" else 0, r["body"]] if PC.ours(r) else r["band"], sort_keys=True)


# ------------------------------------------------------------------ a SCULPT
def figure(ring: dict, solid, name: str, before: "Relief | None" = None):
    """La joya como figura de SCULPT (`sculpt.doc.Model`): el metal, con lo que no se toca bajo la máscara, y las gemas aparte y con candado."""
    from sculpt import doc as D

    from . import make as MK
    from . import metals as ME
    pos, tri = _whole(solid.pos, solid.tri)
    most = WORK
    while True:                                                # fina donde se puede esculpir; lo bloqueado, solo lo justo
        p, t = RM.split_long(pos, tri, lambda p, u: np.linalg.norm(p[u[:, 0]] - p[u[:, 1]], axis=1) > np.where(
            np.minimum(hold(ring, p[u[:, 0]]), hold(ring, p[u[:, 1]])) < 1, most, 0.8))
        if len(t) <= TRIS or most > 0.4:
            break
        most *= math.sqrt(len(t) / TRIS) * 1.05
    pos, tri = p, t
    layers = [{"name": "Joya", "color": "#D8A48A", "tex": None, "mesh": _mesh(up(pos, ring), tri, hold(ring, pos))}]
    gems, n = [], 0
    for _p, q, t in MK.stone_meshes(ring, one=True):
        q, t = _whole(q, t)
        gems.append((up(q, ring), t + n))
        n += len(q)
    if gems:
        q, t = np.vstack([g[0] for g in gems]), np.vstack([g[1] for g in gems])
        layers.append({"name": "Gemas", "color": "#B9D6E8", "tex": None, "mesh": _mesh(q, t, np.zeros(len(q)))})
    m = D.Model(D.new_doc(name))
    ids = m.add_models({"layers": layers})
    if before is not None:                                     # se sigue sobre lo ya esculpido
        x = m.mesh(ids[0])
        x["pos"] = up(before.on(ring, pos, tri), ring)
        x["shape"] = None
    for i in ids[1:]:
        D.get(m.doc, i)["locked"] = True
    m.doc["jewel"] = {"id": "", "name": name, "metal": ME.get(ring["metal"])["name"], "part": ids[0], "ring": json.loads(json.dumps(ring))}
    return m


def _mesh(pos, tri, mask) -> dict:
    return {"pos": pos, "tri": tri.astype(np.int64), "side": np.zeros(len(tri), np.uint8), "mask": mask}


def _form(ring: dict) -> dict:
    from . import hand as HD
    return HD.form(ring)


def _whole(pos, tri) -> tuple[np.ndarray, np.ndarray]:
    """La malla con sus puntos unidos, sin triángulos aplastados."""
    _u, first, inv = np.unique(np.round(pos, 7) + 0.0, axis=0, return_index=True, return_inverse=True)
    t = inv.reshape(-1)[tri]
    t = t[(t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 2] != t[:, 0])]
    return pos[first].astype(float), t


def floor(doc: dict, pid: str, rest: np.ndarray) -> np.ndarray | None:
    """La máscara que no se puede quitar en una figura que es una joya; None si esa parte no lo es."""
    j = doc.get("jewel")
    if not isinstance(j, dict) or j.get("part") != pid:
        return None
    try:
        return hold(j["ring"], down(rest - _ahead(doc, pid), j["ring"]))
    except (KeyError, TypeError, ValueError):
        return None


def _ahead(doc: dict, pid: str) -> list:
    """Lo que se ha adelantado esa parte entera con su regulador: no es relieve."""
    return [0.0, 0.0, float(next(p["depth"] for p in doc["parts"] if p["id"] == pid))]


# ------------------------------------------------------------------ de SCULPT
@dataclass
class Relief:
    rest: np.ndarray                                           # en los ejes de la joya
    move: np.ndarray
    tri: np.ndarray
    outer: float                                               # radio del aro por fuera donde se esculpió
    height: float                                              # lo que más sobresale o se hunde (mm)
    band: str = ""                                             # el perfil del aro donde se esculpió

    def data(self) -> bytes:
        buf = io.BytesIO()
        np.savez_compressed(buf, rest=self.rest.astype("<f4"), move=self.move.astype("<f4"), tri=self.tri.astype("<i4"), outer=self.outer, height=self.height, band=self.band)
        return buf.getvalue()

    # --- ponerlo
    def _there(self, p: np.ndarray, outer: float) -> np.ndarray:
        """El mismo sitio en el aro donde se esculpió: el mismo ángulo, y la altura contada desde el lomo."""
        r = np.hypot(p[:, 0], p[:, 2])
        k = (r - outer + self.outer) / np.maximum(r, 1e-9)
        return np.stack([p[:, 0] * k, p[:, 1], p[:, 2] * k], axis=1)

    def _cells(self) -> np.ndarray:
        if not hasattr(self, "_near"):
            c = np.floor(np.vstack([self.rest, self.rest[self.tri].mean(axis=1)]) / CELL).astype(np.int64)
            c = np.unique(c, axis=0)
            box = np.stack(np.meshgrid(*[np.arange(-1, 2)] * 3, indexing="ij"), axis=-1).reshape(-1, 3)
            self._near = np.unique(_key((c[:, None] + box[None]).reshape(-1, 3)))
        return self._near

    def near(self, q: np.ndarray) -> np.ndarray:
        return np.isin(_key(np.floor(q / CELL).astype(np.int64)), self._cells())

    def refine(self, pos, tri, outer: float) -> tuple[np.ndarray, np.ndarray]:
        """La joya, más fina solo donde hay relieve."""
        def long(p, u):
            a, b = p[u[:, 0]], p[u[:, 1]]
            d = np.linalg.norm(a - b, axis=1)
            out = d > EDGE
            i = np.nonzero(out)[0]
            on = np.zeros(len(i), bool)
            for f in np.linspace(0, 1, 9):                     # un lado largo puede cruzar el relieve sin que sus puntas lo toquen
                on |= self.near(self._there(a[i] + (b[i] - a[i]) * f, outer))
            out[i] = on
            return out
        return RM.split_long(pos, tri, long, 24)

    def on(self, ring: dict, pos: np.ndarray, tri: np.ndarray, cast: dict | None = None) -> np.ndarray:
        """Los puntos de la joya con el relieve puesto; lo bloqueado se queda donde estaba."""
        q, out = self._there(pos, outer(ring, cast)), pos.copy()
        i = np.nonzero(self.near(q))[0]
        if not len(i):
            return out
        t, bar, d = _closest(self.rest, self.tri, q[i])
        n, face = SM.normals(pos, tri)[i], SM.face_normals(self.rest, self.tri)[t]
        face /= np.maximum(np.linalg.norm(face, axis=1, keepdims=True), 1e-300)
        ok = (d < FAR) & (np.einsum("ij,ij->i", n, face) > 0.2)
        k = (1 - hold(ring, pos[i], cast)) * ok
        out[i] += np.einsum("ij,ijk->ik", bar, self.move[self.tri[t]]) * k[:, None]
        return out


def _key(c: np.ndarray) -> np.ndarray:
    return ((c[:, 0] + 4096) << 40) + ((c[:, 1] + 4096) << 20) + c[:, 2] + 4096


def _closest(p: np.ndarray, tri: np.ndarray, q: np.ndarray):
    """(triángulo, baricéntricas, distancia) de lo más cercano, sin aproximar."""
    import cv2
    c, k = p[tri], min(8, len(tri))
    ix = cv2.flann.Index(c.mean(axis=1).astype(np.float32), {"algorithm": 4, "leaf_max_size": 12})
    T, B, L = np.empty(len(q), np.int64), np.empty((len(q), 3)), np.empty(len(q))
    for s in range(0, len(q), 60_000):
        x = q[s:s + 60_000]
        i = ix.knnSearch(x.astype(np.float32), k, params={"checks": -1, "sorted": True})[0].reshape(-1)
        y, v = np.repeat(x, k, axis=0), c[i]
        b = RM.on_triangle(y, v[:, 0], v[:, 1], v[:, 2])
        d = np.linalg.norm(np.einsum("ij,ijk->ik", b, v) - y, axis=1)
        best = d.reshape(-1, k).argmin(axis=1) + np.arange(len(x)) * k
        T[s:s + 60_000], B[s:s + 60_000], L[s:s + 60_000] = i[best], b[best], d[best]
    return T, B, L


def take(model) -> tuple[Relief | None, dict]:
    """Lo esculpido en la figura: (relieve o None si no hay, {"blocked" = mm que se movió lo bloqueado y no vuelve})."""
    j = model.doc["jewel"]
    m = model.mesh(j["part"])
    ring = R.clean(j["ring"])
    rest, move = down(m["rest"] - _ahead(model.doc, j["part"]), ring), down(m["pos"] - m["rest"], ring)
    if PC.ours(ring):
        from .quick_pieces import box
        other = not _form(ring) and np.abs(np.ptp(rest, axis=0) - np.ptp(box(ring), axis=0)).max() > 0.5
    else:
        other = abs(float(np.hypot(rest[:, 0], rest[:, 2]).min()) - R.values(ring)["aro_dentro"]) > 0.05
    if other:
        raise ValueError("En SCULPT se ha cambiado de tamaño la joya entera. Deshazlo allí: el tamaño se cambia aquí, con la talla")
    lock, size = hold(ring, rest), np.linalg.norm(move, axis=1)
    lost = float((size * (lock > 0.99)).max(initial=0))
    move = move * (1 - lock)[:, None]
    on = np.linalg.norm(move, axis=1) > 1e-4
    if not on.any():
        return None, {"blocked": lost}
    f = on[m["tri"]].any(axis=1)                               # lo movido y un anillo más, que está quieto: así acaba en nada
    ring2 = np.zeros(len(rest), bool)
    ring2[m["tri"][f]] = True
    tri = m["tri"][ring2[m["tri"]].any(axis=1)]
    ids, t = np.unique(tri, return_inverse=True)
    mv = move[ids]
    return Relief(rest[ids], mv, t.reshape(-1, 3), outer(ring), float(np.linalg.norm(mv, axis=1).max()), _under(ring)), {"blocked": lost}


# ------------------------------------------------------------------ en disco
def _path(cfg: str, sha: str) -> str:
    return os.path.join(cfg, "joyeria", "manos", sha + ".npz")


def save(cfg: str, r: Relief) -> str:
    data = r.data()
    sha = hashlib.sha256(data).hexdigest()
    path = _path(cfg, sha)
    if not os.path.isfile(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".part", "wb") as f:
            f.write(data)
        os.replace(path + ".part", path)
    return sha


def load(cfg: str, sha: str) -> Relief:
    """`ValueError` si falta o no es el que era."""
    try:
        with open(_path(cfg, sha), "rb") as f:
            data = f.read()
    except OSError:
        raise ValueError("Falta el archivo del relieve hecho en SCULPT. Vuelve a una versión anterior, o hazlo otra vez") from None
    if hashlib.sha256(data).hexdigest() != sha:
        raise ValueError("El archivo del relieve hecho en SCULPT está dañado. Vuelve a una versión anterior, o hazlo otra vez")
    with np.load(io.BytesIO(data), allow_pickle=False) as z:
        return Relief(z["rest"].astype(float), z["move"].astype(float), z["tri"].astype(np.int64), float(z["outer"]), float(z["height"]), str(z["band"]))


def over(ring: dict, r: Relief) -> list[str]:
    """Las gemas que ahora caen encima del relieve (al cambiar de talla se acercan o se alejan): sus nombres."""
    big, out = outer(ring), []
    moved = r.rest[np.linalg.norm(r.move, axis=1) > 0.05]
    if not len(moved):
        return out
    rr = np.hypot(moved[:, 0], moved[:, 2])
    k = (rr - r.outer + big) / np.maximum(rr, 1e-9)
    here = np.stack([moved[:, 0] * k, moved[:, 1], moved[:, 2] * k], axis=1)
    for s in PC.stones(ring) if PC.ours(ring) else R.stones_at(ring):
        q = (here - s["at"]) @ s["m"].T
        if ((np.hypot(q[:, 0] / s["stone"]["l"], q[:, 1] / s["stone"]["w"]) < 0.5) & (np.abs(q[:, 2]) < 2.0)).any():
            out.append(s["id"])
    return out




def issues(ring: dict, shop: dict, cfg: str) -> list:
    """Lo que se sabe del relieve de esa joya (`checks.Issue`). Se mide sobre la malla."""
    from textos import coma

    from . import checks as C
    from . import hand as HD
    from . import shop as SH
    if not HD.relief(ring):
        return []
    try:
        r = _read(cfg, HD.relief(ring))
    except ValueError as e:
        return [C.Issue("relief_lost", C.STOP, "Relieve", "Falta el relieve de SCULPT", str(e))]
    out, cut = [], SH.get(shop, "polish_out")
    if cut:
        out.append(C.Issue("relief", C.ASK, "Relieve", "El relieve se suavizará al pulir",
                           f"Sobresale {coma(r.height):.2f} mm como mucho y tu taller quita {coma(cut):.2f}. Lo más fino puede perderse", r.height))
    hit = over(ring, r)
    if hit:
        out.append(C.Issue("relief_over", C.ASK, "Relieve", f"{'Una gema pisa' if len(hit) == 1 else f'{len(hit)} gemas pisan'} el relieve",
                           "Con este tamaño de aro han quedado encima: míralo de cerca o ajústalo en SCULPT", float(len(hit))))
    if r.band and r.band != _under(ring):
        out.append(C.Issue("relief_fit", C.ASK, "Relieve", ("La pieza" if PC.ours(ring) else "El aro") + " ha cambiado debajo del relieve", "Se esculpió sobre otro ancho, grosor o forma. Puede no encajar en los bordes", 1.0))
    return out


def place(cfg: str, ring: dict) -> tuple | None:
    """Dónde sobresale más, en la joya de ahora."""
    from . import hand as HD
    try:
        r = _read(cfg, HD.relief(ring))
    except ValueError:
        return None
    p = r.rest[int(np.linalg.norm(r.move, axis=1).argmax())]
    if PC.ours(ring):
        _k, m, at = PC.layout(ring)[0]
        return tuple(float(x) for x in p @ m + at)
    k = outer(ring) / r.outer
    return float(p[0] * k), float(p[1]), float(p[2] * k)


@functools.lru_cache(4)
def _read(cfg: str, sha: str) -> Relief:
    return load(cfg, sha)
