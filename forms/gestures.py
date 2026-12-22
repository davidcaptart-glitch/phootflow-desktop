"""Gestos de FORMS sin Qt: empujar y tirar de una cara, dibujar en ella y redondear, cada uno como operación editable
(§6.11). Lo que se arrastra es una vista previa barata (`Push`): OCCT solo trabaja al soltar.
`doc` es siempre la pieza (`forms.doc.first`); `common`, los parámetros del documento.

Empujar o tirar de…
- la tapa de una extrusión, o el fondo de un corte: **cambia su distancia**, no añade nada;
- la cara que se acaba de empujar: suma a ese mismo empujón (y si vuelve a cero, lo quita);
- otra cara plana: una operación «Empujar cara»; una curva se rechaza diciéndolo.
"""
from __future__ import annotations

import copy
import math

import numpy as np

from sketch2d import model as M

from . import doc as D
from . import params as PA

ZUP = np.array([[1, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0], [0, 0, 0, 1]], float)      # la pieza (z arriba) en el visor (y arriba)


class GestureError(ValueError):
    pass


# ---------------------------------------------------------------------------------------------- caras de una malla
class Shown:
    """La malla del último sólido bueno, lista para el visor, y qué cara es cada triángulo."""

    def __init__(self, result: dict):
        import os
        self.result, self.faces = result, result["topology"]["faces"]
        head = result["mesh"]
        with open(os.path.join(result["dir"], head["file"]), "rb") as f:
            raw = f.read()
        pos, nrm, tri, face, n = [], [], [], [], 0
        for i, h in enumerate(head["faces"]):
            if h is None:
                continue
            k, t, at, w = h["nodes"], h["tris"], h["at"], 8 if head.get("f64") else 4
            pos.append(np.frombuffer(raw, f"<f{w}", k * 3, at).reshape(-1, 3))
            nrm.append(np.frombuffer(raw, f"<f{w}", k * 3, at + k * 3 * w).reshape(-1, 3))
            tri.append(np.frombuffer(raw, "<u4", t * 3, at + k * 6 * w).reshape(-1, 3).astype(np.int64) + n)
            face.append(np.full(t, i))
            n += k
        self.pos, self.nrm = np.vstack(pos).astype(float), np.vstack(nrm).astype(float)
        self.tri, self.face = np.vstack(tri), np.concatenate(face)

    def scene(self) -> tuple[dict, str]:
        from render3d import scene as SC
        sc = SC.new_scene()
        mat = SC.add_material(sc, SC.material())
        oid = SC.add_object(sc, SC.prim(self.pos, self.tri, self.nrm, mat=mat, face=self.face), "Pieza", ZUP)
        return sc, oid

    def prism(self, i: int) -> tuple[np.ndarray, np.ndarray]:
        """La cara `i` y su pared de alto 1 a lo largo de la normal: (puntos, triángulos). Para enseñar el empujón basta
        con estirarla (`stretch`): ni se rehace la malla ni se vuelve a subir."""
        t = self.tri[self.face == i]
        used, inv = np.unique(t.reshape(-1), return_inverse=True)
        p, t = self.pos[used], inv.reshape(-1, 3)
        n = np.array(self.faces[i]["frame"]["n"], float)
        e = np.vstack([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]])
        both = {tuple(x) for x in e.tolist()}
        rim = np.array([x for x in e.tolist() if (x[1], x[0]) not in both], np.int64).reshape(-1, 2)
        k = len(p)
        walls = np.vstack([np.c_[rim[:, 0], rim[:, 1], rim[:, 1] + k], np.c_[rim[:, 0], rim[:, 1] + k, rim[:, 0] + k]])
        pos, tri = np.vstack([p, p + n]), np.vstack([t[:, ::-1], t + k, walls])
        return pos[tri].reshape(-1, 3), np.arange(3 * len(tri)).reshape(-1, 3)      # sin compartir puntos: aristas vivas


def stretch(frame: dict, d: float) -> np.ndarray:
    """Matriz que lleva el prisma de alto 1 al de alto `d` (en la pieza)."""
    n, o = np.array(frame["n"], float), np.array(frame["o"], float)
    m = np.eye(4)
    m[:3, :3] += (d - 1.0) * np.outer(n, n)
    m[:3, 3] = o - m[:3, :3] @ o
    return m


# ---------------------------------------------------------------------------------------------- empujar y tirar
def _owner(doc: dict, face: dict) -> tuple[dict | None, str]:
    """La operación que manda en la posición de esa cara (tapa de una extrusión, fondo de un corte) y su papel."""
    ends = [n for n in face["names"] if n.endswith(("/end", "/start"))]
    for n in ends:
        fid, role = n.split("/")
        f = next((x for x in doc["features"] if x["id"] == fid), None)
        if f and f["type"] == "push" and role == "end":
            return f, "push"
    if len(ends) == 1 and len(face["names"]) == 1 and ends[0].endswith("/end"):
        f = next((x for x in doc["features"] if x["id"] == ends[0].split("/")[0]), None)
        if f and f["type"] == "extrude" and not f.get("through"):
            return f, f.get("op", "new")
    return None, ""


def _add_to(doc: dict, f: dict, key: str, delta: float) -> None:
    """Suma a una medida. Si es un parámetro con número, cambia el parámetro; si es una cuenta, añade la suma."""
    v = f[key]
    if isinstance(v, str) and "value" in doc["params"].get(v.strip(), {}):
        D.set_param(doc, v.strip(), _tidy(doc["params"][v.strip()]["value"] + delta))
    elif isinstance(v, (str, dict)):
        text = v if isinstance(v, str) else v["expr"]
        f[key] = f"({text}) {'+' if delta >= 0 else '-'} {_tidy(abs(delta))!r}"
    else:
        f[key] = _tidy(v + delta)


def _tidy(v: float) -> float:
    """Sin restos de sumar decimales: 0.1 + 0.2 = 0.3 (a la billonésima de mm)."""
    return round(v, 12) + 0.0


def push(doc: dict, face: dict, d: float, common: dict | None = None) -> str:
    """Empuja (d < 0) o tira (d > 0) `d` mm de una cara de `topology["faces"]`. Cambia la receta; devuelve el nombre."""
    if face["kind"] != "plane":
        raise GestureError("Solo se puede empujar una cara plana: esta es curva")
    if not math.isfinite(d) or abs(d) < 1e-9:
        raise GestureError("No se ha movido")
    if face.get("ref") is None:
        raise GestureError("Esta cara no se puede seguir: elige otra")
    values = D.values(doc, common)
    f, role = _owner(doc, face)
    if role == "push":
        now = PA.number(f["distance"], values)
        if abs(now + d) < 1e-9:
            if any(f"{f['id']}/" in D.json.dumps(x) for x in doc["features"] if x is not f):
                raise GestureError("Hay operaciones que se apoyan en este empujón: quítalas antes")
            doc["features"].remove(f)
            return "Quitar el empujón"
        if now * (now + d) > 0:
            _add_to(doc, f, "distance", d)
            return "Empujar cara"
    elif role:
        now = PA.number(f["distance"], values)
        # la tapa de lo que suma mira hacia donde crece; el fondo de un corte mira al revés
        step = math.copysign(1.0, now) * (d if role != "cut" else -d)
        if now * (now + step) <= 1e-12:
            raise GestureError(f"Como mucho {abs(now):g} mm: la cara llegaría al otro lado")
        _add_to(doc, f, "distance", step)
        return "Cambiar la distancia"
    D.add(doc, "push", face=copy.deepcopy(face["ref"]), distance=_tidy(d))
    return "Empujar cara"


def limit(doc: dict, face: dict, common: dict | None = None) -> float:
    """Cuánto se puede empujar hacia dentro como mucho, si se sabe (mm negativos)."""
    f, role = _owner(doc, face)
    if role in ("new", "add"):
        return -abs(PA.number(f["distance"], D.values(doc, common)))
    return -math.inf


class Push:
    """Un empujón en curso: del rayo del ratón a milímetros, con imán a `step` o la medida escrita."""

    def __init__(self, face: dict, point, step: float = 1.0):
        self.face, self.step = face, step
        self.p = np.asarray(point, float)                            # en la pieza
        self.n = np.array(face["frame"]["n"], float)
        self.d = 0.0

    def to(self, origin, direction, magnet: bool = True) -> float:
        """El punto de la recta de la normal más cercano al rayo."""
        o, u = np.asarray(origin, float), np.asarray(direction, float)
        u = u / np.linalg.norm(u)
        c = float(u @ self.n)
        k = 1 - c * c
        if k < 1e-4:                                                 # se mira de frente: no se puede saber
            return self.d
        w = self.p - o
        self.d = (c * float(u @ w) - float(self.n @ w)) / k
        if magnet and self.step > 0:
            self.d = round(self.d / self.step) * self.step
        return self.d


# ---------------------------------------------------------------------------------------------- dibujar en una cara
def on_plane(frame: dict, origin, direction) -> tuple[float, float] | None:
    """Donde un rayo corta el plano, en mm del plano."""
    o, u, n = (np.asarray(x, float) for x in (origin, direction, frame["n"]))
    k = float(u @ n)
    if abs(k) < 1e-9:
        return None
    q = o + u * float((np.array(frame["o"]) - o) @ n) / k - np.array(frame["o"])
    return float(q @ np.array(frame["x"])), float(q @ np.array(frame["y"]))


def _on_face(doc: dict, face: dict, sk: dict) -> str:
    if face["kind"] != "plane" or face.get("ref") is None:
        raise GestureError("Solo se puede dibujar en una cara plana")
    return D.add(doc, "sketch", plane={"face": copy.deepcopy(face["ref"])}, sketch=sk)


def draw_rect(doc: dict, face: dict, a, b) -> str:
    """Rectángulo de esquina a esquina, con sus cotas de ancho y alto."""
    (x0, x1), (y0, y1) = sorted((a[0], b[0])), sorted((a[1], b[1]))
    if x1 - x0 < 1e-6 or y1 - y0 < 1e-6:
        raise GestureError("El rectángulo no tiene superficie")
    sk = M.new_sketch()
    p = [M.add_point(sk, *q) for q in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    ln = [M.add_line(sk, p[i], p[(i + 1) % 4]) for i in range(4)]
    M.add_constraint(sk, "fixed", [p[0]])
    for i in (0, 2):
        M.add_constraint(sk, "horizontal", [ln[i]])
        M.add_constraint(sk, "vertical", [ln[i + 1]])
    M.add_dim(sk, "linear", [ln[0]], value=_tidy(x1 - x0), driving=True)
    M.add_dim(sk, "linear", [ln[1]], value=_tidy(y1 - y0), driving=True)
    return _on_face(doc, face, sk)


def draw_circle(doc: dict, face: dict, c, r: float) -> str:
    if r < 1e-6:
        raise GestureError("El círculo no tiene radio")
    sk = M.new_sketch()
    o = M.add_point(sk, *c)
    M.add_constraint(sk, "fixed", [o])
    k = M.add_circle(sk, o, r)
    M.add_dim(sk, "diameter", [k], value=_tidy(2 * r), driving=True)
    return _on_face(doc, face, sk)


def pull(doc: dict, sketch: str, d: float) -> str:
    """Tirar de un contorno dibujado: hacia fuera suma; hacia dentro corta."""
    if abs(d) < 1e-9:
        raise GestureError("No se ha movido")
    first = not any(f["type"] == "extrude" for f in doc["features"])
    return D.add(doc, "extrude", sketch=sketch, op="new" if first else "add" if d > 0 else "cut", distance=_tidy(d))


def round_edges(doc: dict, edges: list[dict], r: float) -> str:
    refs = [copy.deepcopy(e["ref"]) for e in edges if e.get("ref")]
    if not refs or len(refs) != len(edges):
        raise GestureError("Esta arista no se puede seguir: elige otra")
    return D.add(doc, "fillet", radius=_tidy(r), edges=refs)
