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
import os

import numpy as np

from sketch2d import model as M

from . import colors as CO
from . import doc as D
from . import holes as HO
from . import params as PA

ZUP = np.array([[1, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0], [0, 0, 0, 1]], float)      # la pieza (z arriba) en el visor (y arriba)


class GestureError(ValueError):
    pass


# ---------------------------------------------------------------------------------------------- caras de una malla
def _read(folder: str, head: dict):
    """(puntos, normales, triángulos, cara de cada triángulo) de una malla del motor."""
    with open(os.path.join(folder, head["file"]), "rb") as f:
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
    return np.vstack(pos).astype(float), np.vstack(nrm).astype(float), np.vstack(tri), np.concatenate(face)


def _mesh(folder: str, head: dict):
    """La malla se lee una vez y se queda con su resultado: el motor solo guarda los archivos de sus últimas llamadas."""
    if "read" not in head:
        head["read"] = _read(folder, head)
    return head["read"]


def refs(result: dict, what: str = "refs") -> dict:
    """{operación: (puntos, normales, triángulos)} de los cuerpos que solo se miran (`ghosts`: las herramientas de una prueba)."""
    return {k: _mesh(result["dir"], h)[:3] for k, h in (result.get(what) or {}).items() if any(h["faces"])}


NONE = np.zeros((0, 3))


class Shown:
    """La malla del último sólido bueno, lista para el visor, y qué cara es cada triángulo."""

    def __init__(self, result: dict):
        self.result, self.faces, self.edges = result, result["topology"]["faces"], result["topology"]["edges"]
        self.lines = [ln or NONE for ln in result["mesh"].get("edges") or []]      # cada arista, como polilínea; entre dos trozos de la misma forma libre no hay nada que ver
        self.pos, self.nrm, self.tri, self.face = _mesh(result["dir"], result["mesh"])
        self.oid = "pieza"

    def colors(self, part: dict, piece: str = "") -> list[tuple[str, str]]:
        """El color de trabajo de cada cara y quién se lo da (`forms.colors`)."""
        return CO.of_faces(part, self.faces, self.result.get("painted"), piece)

    def scene(self, color: str | None = None, apart: bool = False, part: dict | None = None) -> tuple[dict, str]:
        """La escena. `apart` = cada cuerpo por separado («body-<id>»), para poder moverlos; `part` = la pieza, para verla con sus colores de trabajo
        y sin lo que tenga oculto. Va en una sola malla aunque haya varios colores: cada cara mira a su cuadro de una paleta."""
        from render3d import scene as SC
        sc = SC.new_scene()
        cols = [c for c, _ in self.colors(part, color or "")] if part else []
        kinds, uv, off = list(dict.fromkeys(cols)), None, CO.hidden(part, self.faces) if part else set()
        if len(kinds) > 1:
            mat = SC.add_material(sc, SC.material(color="#FFFFFF", maps={"base": SC.add_texture(sc, palette(kinds), "image/png", "Colores", "clamp")}))
            uv = np.zeros((len(self.pos), 2))
            uv[self.tri.reshape(-1), 0] = np.repeat((np.array([kinds.index(c) for c in cols]) + 0.5)[self.face] / len(kinds), 3)
            uv[:, 1] = 0.5
        else:
            color = kinds[0] if kinds else color
            mat = SC.add_material(sc, SC.material(**({"color": color} if color else {})))
        for b in dict.fromkeys(f["body"] for f in self.faces) if apart else (None,):
            tri, face, pos, nrm, st = self.tri, self.face, self.pos, self.nrm, uv
            if apart or off:
                on = np.array([(f["body"] == b or not apart) and i not in off for i, f in enumerate(self.faces)])[face]
                used, inv = np.unique(tri[on].reshape(-1), return_inverse=True)
                tri, face, pos, nrm, st = inv.reshape(-1, 3), face[on], pos[used], nrm[used], None if uv is None else uv[used]
                if not len(tri):
                    continue
            p = SC.prim(pos, tri, nrm, st, mat=mat, face=face)
            p["lines"] = np.array([q for e, ln in zip(self.edges, self.lines) if not apart or e["body"] == b for q in zip(ln, ln[1:])],
                                  float).reshape(-1, 2, 3)              # el alambre, sin los triángulos
            if any(e.get("soft") for e in self.edges):            # entre dos trozos de la misma forma libre no hay canto
                p["drawn"] = p["lines"]
            SC.add_object(sc, p, "Pieza", ZUP, oid=f"body-{b}" if apart else self.oid)
        return sc, self.oid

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


def palette(kinds: list[str]) -> bytes:
    """Un PNG con un cuadro de cada color, en fila."""
    import cv2
    row = np.array([[[int(c[k:k + 2], 16) for k in (5, 3, 1)] for c in kinds]], np.uint8)
    return cv2.imencode(".png", row)[1].tobytes()


def by_color(prim: dict, cols: list[str]) -> list[tuple[str, dict]]:
    """La misma malla en trozos de un solo color: [(color, malla)]. Para guardar y para RENDER, donde cada color es un material."""
    out, at = [], np.array(cols)[prim["face"]]
    for c in dict.fromkeys(at.tolist()):
        used, inv = np.unique(prim["tri"][at == c].reshape(-1), return_inverse=True)
        out.append((c, {**prim, "tri": inv.reshape(-1, 3), "face": prim["face"][at == c], "pos": prim["pos"][used], "nrm": prim["nrm"][used], "uv": prim["uv"][used] * 0}))
    return out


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
    ends = [n for n in face["names"] if n.count("/") == 1 and n.endswith(("/end", "/start"))]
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
    name = (v if isinstance(v, str) else v.get("expr", "") if isinstance(v, dict) else "").strip()
    if "value" in doc["params"].get(name, {}):
        D.set_param(doc, name, _tidy(doc["params"][name]["value"] + delta))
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
            if D.uses(doc, f["id"]):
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
            raise GestureError(f"Como mucho {f'{abs(now):g}'.replace('.', ',')} mm: la cara llegaría al otro lado")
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


WORLD = {"XY": {"o": (0, 0, 0), "x": (1, 0, 0), "y": (0, 1, 0), "n": (0, 0, 1)},
         "XZ": {"o": (0, 0, 0), "x": (1, 0, 0), "y": (0, 0, 1), "n": (0, -1, 0)},
         "YZ": {"o": (0, 0, 0), "x": (0, 1, 0), "y": (0, 0, 1), "n": (1, 0, 0)}}


def frame_of(where) -> dict:
    """El plano donde se dibuja: el de una cara plana, o uno de los tres del mundo por su nombre."""
    return WORLD[where] if isinstance(where, str) else where["frame"]


def _plane(where):
    if isinstance(where, str):
        return where
    if where.get("helper"):
        return {"helper": where["helper"]}
    if where["kind"] != "plane" or where.get("ref") is None:
        raise GestureError("Solo se puede dibujar en una cara plana")
    return {"face": copy.deepcopy(where["ref"])}


def _on_face(doc: dict, face, sk: dict) -> str:
    return D.add(doc, "sketch", plane=_plane(face), sketch=sk)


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


def draw_polygon(doc: dict, face, c, corner, sides: int) -> str:
    """Polígono regular por su centro y una esquina. Sus lados son iguales; el tamaño lo da el radio."""
    r, a = math.dist(c, corner), math.atan2(corner[1] - c[1], corner[0] - c[0])
    if r < 1e-6 or not 3 <= sides <= 100:
        raise GestureError("Un polígono tiene entre 3 y 100 lados" if r >= 1e-6 else "El polígono no tiene tamaño")
    sk = M.new_sketch()
    o = M.add_point(sk, *c, construction=True)
    M.add_constraint(sk, "fixed", [o])
    k = M.add_circle(sk, o, r, construction=True)
    p = [M.add_point(sk, c[0] + r * math.cos(a + 2 * math.pi * i / sides), c[1] + r * math.sin(a + 2 * math.pi * i / sides))
         for i in range(sides)]
    ln = [M.add_line(sk, p[i], p[(i + 1) % sides]) for i in range(sides)]
    for q in p:
        M.add_constraint(sk, "point_on", [q, k])
    for x in ln[1:]:
        M.add_constraint(sk, "equal", [ln[0], x])
    M.add_dim(sk, "radius", [k], value=_tidy(r), driving=True)
    return _on_face(doc, face, sk)


def arc_by(a, b, q) -> tuple[tuple, float, bool] | None:
    """(centro, radio, antihorario) del arco de `a` a `b` que pasa por `q`; None si están en línea."""
    (ax, ay), (bx, by), (cx, cy) = a, b, q
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-9 * max(1.0, math.dist(a, b) ** 2):
        return None
    A, B, C = ax * ax + ay * ay, bx * bx + by * by, cx * cx + cy * cy
    o = ((A * (by - cy) + B * (cy - ay) + C * (ay - by)) / d, (A * (cx - bx) + B * (ax - cx) + C * (bx - ax)) / d)
    turn = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
    return o, math.dist(o, a), turn < 0


def draw_path(doc: dict, face, points: list, bends: list, closed: bool) -> str:
    """Líneas y arcos seguidos: `bends[i]` = por dónde pasa el arco del tramo `i`, o None si es recto."""
    n = len(points) if closed else len(points) - 1
    if n < 1 or (closed and n < 3 and not any(bends)):
        raise GestureError("Faltan puntos")
    sk = M.new_sketch()
    p = [M.add_point(sk, *q) for q in points]
    M.add_constraint(sk, "fixed", [p[0]])
    for i in range(n):
        a, b, q = p[i], p[(i + 1) % len(p)], bends[i]
        got = arc_by(points[i], points[(i + 1) % len(p)], q) if q else None
        if got:
            M.add_arc(sk, M.add_point(sk, *got[0]), a, b, ccw=got[2])
            continue
        ln = M.add_line(sk, a, b)
        (x0, y0), (x1, y1) = points[i], points[(i + 1) % len(p)]
        if abs(y1 - y0) < 1e-9:
            M.add_constraint(sk, "horizontal", [ln])
        elif abs(x1 - x0) < 1e-9:
            M.add_constraint(sk, "vertical", [ln])
    return _on_face(doc, face, sk)


def flat_edge(frame: dict, edge: dict, m) -> dict:
    """Una arista de otra pieza, con su sitio `m` (4 × 4) respecto a esta, vista de frente sobre un plano: {"line": (a, b)} | {"arc": (a, b, por
    dónde pasa, centro)} | {"circle": (centro, radio)}. `edge["path"]` = su recorrido, que dice si un círculo está de frente (sus extremos y su punto
    medio no bastan: pueden caer en línea). `GestureError` si no sale una de esas, o si queda de punta."""
    o, x, y, n = (np.array(frame[k], float) for k in "oxyn")
    m = np.asarray(m, float)

    def at(p) -> tuple[float, float]:
        w = m[:3, :3] @ np.array(p, float) + m[:3, 3] - o
        return round(float(w @ x), 9), round(float(w @ y), 9)
    a, b, mid = at(edge["ends"][0]), at(edge["ends"][1]), at(edge["mid"])
    if edge["kind"] == "line":
        if math.dist(a, b) < 1e-6:
            raise GestureError("Esa arista queda de punta: en esta cara es un punto")
        return {"line": (a, b)}
    if edge["kind"] == "circle":
        if np.abs((np.array(edge["path"], float) - edge["center"]) @ m[:3, :3].T @ n).max() < 1e-6 * max(1.0, float(edge["radius"])):
            c = at(edge["center"])
            whole = edge["ends"][0] == edge["ends"][1] or math.dist(a, b) < 1e-9
            return {"circle": (c, float(edge["radius"]))} if whole else {"arc": (a, b, mid, c)}
    raise GestureError("Solo se proyectan rectas, y círculos o arcos que se vean de frente")


def project_edge(doc: dict, face, flat: dict, piece: str) -> str:
    """Copia una arista de otra pieza (`flat_edge`) en un croquis, como línea de apoyo: si después se mueve la otra, esta no."""
    sk = M.new_sketch()
    if "circle" in flat:
        c, r = flat["circle"]
        ps = [M.add_point(sk, *c, construction=True)]
        M.add_circle(sk, ps[0], r, construction=True)
    elif "arc" in flat:
        a, b, q, c = flat["arc"]
        ps = [M.add_point(sk, *p, construction=True) for p in (c, a, b)]
        M.add_arc(sk, *ps, ccw=arc_by(a, b, q)[2], construction=True)
    else:
        ps = [M.add_point(sk, *p, construction=True) for p in flat["line"]]
        M.add_line(sk, *ps, construction=True)
    for p in ps:
        M.add_constraint(sk, "fixed", [p])
    fid = _on_face(doc, face, sk)
    n = sum("taken" in f for f in doc["features"]) + 1
    D.get(doc, fid).update(name=f"Arista proyectada {n}", taken=piece)
    return fid


def drill(doc: dict, face, c, diameter, depth=None, thread=None, head=None, insert=None) -> str:
    """Un taladro en un punto de una cara. `depth` None = pasante; rosca y cabeza, las de `forms.holes`."""
    if not D.has_body(doc) or isinstance(face, str):
        raise GestureError("El agujero va en una cara plana de la pieza")
    sk = M.new_sketch()
    o = M.add_point(sk, *c)
    M.add_constraint(sk, "fixed", [o])
    return D.add(doc, "hole", sketch=_on_face(doc, face, sk), diameter=diameter, depth=depth,
                 **{k: copy.deepcopy(v) for k, v in (("thread", thread), ("head", head), ("insert", insert)) if v})


def groove(doc: dict, face, a, b, width, depth=None) -> str:
    """Una ranura de `a` a `b` en una cara."""
    if not D.has_body(doc) or isinstance(face, str):
        raise GestureError("La ranura va en una cara plana de la pieza")
    if math.dist(a, b) < 1e-6:
        raise GestureError("La ranura no tiene largo")
    sk = M.new_sketch()
    p, q = M.add_point(sk, *a), M.add_point(sk, *b)
    M.add_constraint(sk, "fixed", [p])
    M.add_dim(sk, "linear", [M.add_line(sk, p, q)], value=_tidy(math.dist(a, b)), driving=True)
    return D.add(doc, "slot", sketch=_on_face(doc, face, sk), width=width, depth=depth)


def pull(doc: dict, sketch: str, d: float, pick: list | None = None, apart: bool = False) -> str:
    """Tirar de un contorno dibujado: hacia fuera suma; hacia dentro corta. `apart` = empieza otro cuerpo."""
    if abs(d) < 1e-9:
        raise GestureError("No se ha movido")
    first = not D.has_body(doc)
    on_face = isinstance(D.get(doc, sketch).get("plane"), dict)
    op = "new" if first or apart else "cut" if d < 0 and on_face else "add"
    return D.add(doc, "extrude", sketch=sketch, op=op, distance=_tidy(d), **({"pick": list(pick)} if pick else {}))


def spin(doc: dict, sketch: str, axis: str, angle=360, op: str = "add", pick: list | None = None) -> str:
    """Girar un contorno alrededor de una línea de su croquis, o de «X» o «Y» de su plano."""
    return D.add(doc, "revolve", sketch=sketch, axis=axis, angle=angle, op=op if D.has_body(doc) else "new",
                 **({"pick": list(pick)} if pick else {}))


def _edges(edges: list[dict]) -> list[dict]:
    refs = [copy.deepcopy(e["ref"]) for e in edges if e.get("ref")]
    if not refs or len(refs) != len(edges):
        raise GestureError("Esta arista no se puede seguir: elige otra" if edges else "Elige antes una arista")
    return refs


def round_edges(doc: dict, edges: list[dict], r) -> str:
    return D.add(doc, "fillet", radius=r, edges=_edges(edges))


def bevel(doc: dict, edges: list[dict], d) -> str:
    return D.add(doc, "chamfer", distance=d, edges=_edges(edges))


def hollow(doc: dict, faces: list[dict], t) -> str:
    """Vaciar la pieza, abierta por esas caras (ninguna = hueca y cerrada)."""
    if any(f.get("ref") is None for f in faces):
        raise GestureError("Esta cara no se puede seguir: elige otra")
    return D.add(doc, "shell", thickness=t, open=[copy.deepcopy(f["ref"]) for f in faces])


def skim(doc: dict, face: dict, d) -> str:
    """Refrentar: dejar lisa toda la pieza por el lado de esa cara, quitando `d` mm."""
    if face["kind"] != "plane":
        raise GestureError("Solo se refrenta una cara plana: esta es curva")
    if face.get("ref") is None:
        raise GestureError("Esta cara no se puede seguir: elige otra")
    return D.add(doc, "skim", face=copy.deepcopy(face["ref"]), distance=d)


def braid(doc: dict, strands: int, diameter: float, turns: float, plane="XY", offset=0) -> list[str]:
    """Una trenza plana: un cabo (`tube`) por cuerpo, colocados para pasar unos por encima de otros sin pisarse."""
    from . import helix
    b = helix.braid(strands, diameter)
    return [D.add(doc, "tube", op="new", diameter=diameter, plane=copy.deepcopy(plane), offset=offset,
                  helix={"braid": {"wide": b["wide"], "deep": b["deep"]}, "pitch": b["pitch"], "turns": turns, "phase": round(360 * i / strands, 6)}) for i in range(strands)]


def split(doc: dict, plane, offset=0, body: str = "", keep: str = "both", pieces: bool = False, pegs: dict | None = None) -> str:
    """Partir un cuerpo por un plano: «XY», una cara plana o un auxiliar. `pegs` = con encajes para volver a unirlo (`{"count": None}` = los propuestos). El trozo nuevo lleva el material y el color del cuerpo del que sale."""
    if isinstance(plane, dict) and "kind" in plane:            # una cara de `topology`
        if plane["kind"] != "plane":
            raise GestureError("Se parte por un plano: esa cara es curva")
        if plane.get("ref") is None:
            raise GestureError("Esta cara no se puede seguir: elige otra")
        plane = {"face": copy.deepcopy(plane["ref"])}
    have = D.alive(doc)
    if not have:
        raise GestureError("No hay nada que partir")
    home = body or have[0]
    fid = D.add(doc, "split", plane=plane, offset=offset, keep=keep, **({"body": body} if body else {}), **({"pieces": True} if pieces else {}), **({"pegs": pegs} if pegs else {}))
    if keep == "both":
        for box in (doc.get("materials"), (doc.get("paint") or {}).get("bodies")):
            if box and home in box:
                box[fid] = box[home]
    return fid


def fit(doc: dict, body: str, to: str, gap=HO.GAP, lead=0, way: dict | str | None = None) -> str:
    """El ajuste de `body` en `to`: holgura por cada lado y, si se pide, entrada en la boca. La holgura de partida es la de las roscas impresas."""
    have = D.alive(doc)
    if body == to or body not in have or to not in have:
        raise GestureError("Elige las dos piezas que encajan")
    return D.add(doc, "fit", body=body, to=to, gap=gap, lead=lead, **({"dir": way} if way else {}))


def along(edge: dict) -> dict:
    """La dirección de una arista recta, para un patrón."""
    if edge["kind"] != "line" or edge.get("ref") is None:
        raise GestureError("La dirección tiene que ser una arista recta")
    a, b = (np.array(p, float) for p in edge["ends"])
    d = (b - a) / np.linalg.norm(b - a)
    return {"edge": copy.deepcopy(edge["ref"]), "d": [float(x) for x in d]}
