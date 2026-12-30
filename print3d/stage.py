"""El visor 3D de Impresión 3D: la cama y las piezas encima, sobre el visor común `render3d.viewer.SceneViewer` (Qt).

    prims = shown(pos, tri, kinds)                 # en otro hilo: lo que se sube a la tarjeta, por colores
    stage.show_pieces([{"node", "prims", "rot", "at": (x, y, z)}], bed=(220, 220), lit="taza:0")       # lo de `plate.pose`

Las piezas llegan con Z arriba, en mm; la escena común lleva Y arriba: `up` y `down` van y vuelven.
- Con `movable`, arrastrar una pieza la desliza sobre la cama (`moved(nodo, dx, dy)` al soltar); en el vacío, gira la vista.
- `mode` = "face": un clic da la cara tocada (`faced(normal, punto)`).
- `grip`: los aros para girar una pieza y la flecha para subirla (`turned(nodo, [adelante, de lado, sobre sí])`, `raised(nodo, mm)` al soltar).
- `dots`: puntos rojos donde dos piezas se tocan.
- `marks` = [(texto, color, [punto…])]: números encima de la pieza; un clic avisa con `marked(i)`.
"""
from __future__ import annotations

import cv2
import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF

import theme as T
from render3d import gizmo as GZ
from render3d import scene as SC
from render3d.viewer import SceneViewer
from sculpt import mesh as M

GREY = "#DDE1EA"
BED, LINE, BOLD = T.either("#39435C", "EDGE"), T.either("#5A6788", "FACE_3"), T.either("#7F8DB0", "SURFACE_4")      # la cama y sus rayas
FAIL, HANG = "#F0503C", "#F0A030"
THEME_FIXED = ("GREY", "FAIL", "HANG", "RINGS")                                                # el plástico, los avisos y los aros: igual de noche y de día
KINDS = ("fine", "hang", "fail")
MARK = 13
RINGS = ("#FF6B6B", "#4FD18B", "#5B9DFF")                              # adelante, de lado, sobre sí
UP = np.array([[1.0, 0, 0], [0, 0, 1], [0, -1, 0]])                    # de Z arriba a Y arriba: up(p) = UP · p


def up(p) -> np.ndarray:
    p = np.asarray(p, float)
    return np.stack([p[..., 0], p[..., 2], -p[..., 1]], axis=-1)


def down(p) -> np.ndarray:
    p = np.asarray(p, float)
    return np.stack([p[..., 0], -p[..., 2], p[..., 1]], axis=-1)


def angles(r) -> list[float]:
    """Un giro como [adelante, de lado, sobre sí], en grados: primero hacia delante, luego de lado y al final sobre la cama."""
    r = np.asarray(r, float)
    b = np.arcsin(np.clip(-r[2, 0], -1, 1))
    if abs(np.cos(b)) < 1e-6:                                             # de canto: los otros dos son el mismo giro
        return [0.0, float(np.degrees(b)), float(np.degrees(np.arctan2(-r[0, 1], r[1, 1])))]
    return [float(np.degrees(v)) for v in (np.arctan2(r[2, 1], r[2, 2]), b, np.arctan2(r[1, 0], r[0, 0]))]


def _around(k: int, deg: float) -> np.ndarray:
    a = np.radians(deg)
    c, s = np.cos(a), np.sin(a)
    if deg % 90 == 0:
        c, s = np.round(c), np.round(s)
    m = np.eye(3)
    i, j = (k + 1) % 3, (k + 2) % 3
    m[i, i], m[i, j], m[j, i], m[j, j] = c, -s, s, c
    return m


def rotation(deg) -> np.ndarray:
    return _around(2, deg[2]) @ _around(1, deg[1]) @ _around(0, deg[0])


def ring_axes(deg) -> np.ndarray:
    """Filas: alrededor de qué gira cada uno de los tres."""
    z, y = _around(2, deg[2]), _around(1, deg[1])
    return np.stack([z @ y @ [1.0, 0, 0], z @ [0, 1.0, 0], [0, 0, 1.0]])


def shown(p: np.ndarray, t: np.ndarray, kinds: np.ndarray | None = None) -> list[dict]:
    """[{"kind", "pos", "tri", "nrm"}] ya con Y arriba: liso donde la superficie es lisa y vivo en los cantos (más de 35°)."""
    q, t = up(p), np.asarray(t, np.int64)
    n = M.face_normals(q, t)
    unit = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-300)
    m = len(t)
    # cada triángulo trae sus tres esquinas; las de los dos lados de una arista suave son la misma
    a, b = np.concatenate([t[:, k] for k in range(3)]), np.concatenate([t[:, (k + 1) % 3] for k in range(3)])
    ca, cb = np.arange(3 * m), np.concatenate([(k + 1) % 3 * m + np.arange(m) for k in range(3)])
    key = np.minimum(a, b) * len(q) + np.maximum(a, b)
    o = np.argsort(key, kind="stable")
    o1, o2 = o[:-1], o[1:]
    ok = (key[o1] == key[o2]) & (np.einsum("ij,ij->i", unit[o1 % m], unit[o2 % m]) > 0.82)
    o1, o2 = o1[ok], o2[ok]
    same = a[o1] == a[o2]
    links = np.concatenate([np.column_stack([ca[o1], np.where(same, ca[o2], cb[o2])]), np.column_stack([cb[o1], np.where(same, cb[o2], ca[o2])])])
    _n, lab = M.components(np.column_stack([links, links[:, 1]]), 3 * m)
    _u, lab = np.unique(lab, return_inverse=True)
    lab, size = lab.reshape(-1), int(lab.max()) + 1
    pos = np.empty((size, 3))
    pos[lab] = q[t.T.reshape(-1)]
    nrm = np.stack([np.bincount(lab, np.tile(n[:, c], 3), size) for c in range(3)], axis=1)
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-300)
    tri = lab.reshape(3, m).T
    out = []
    for i, k in enumerate(KINDS):
        s = tri if kinds is None and i == 0 else tri[kinds == i] if kinds is not None else tri[:0]
        if len(s):
            use = np.zeros(size, bool)
            use[s.reshape(-1)] = True
            new = np.cumsum(use) - 1
            out.append({"kind": k, **SC.prim(pos[use], new[s], nrm[use])})
    return out


def kinds(p: np.ndarray, t: np.ndarray, degrees: float, spots: list, reach: float) -> np.ndarray:
    """0 bien, 1 pedirá soportes (más inclinada que `degrees` desde la vertical), 2 a menos de `reach` mm de un aviso."""
    n = M.face_normals(p, t)
    n = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-300)
    c = p[t].mean(axis=1)
    out = ((n[:, 2] < -np.sin(np.radians(degrees)) - 1e-9) & (p[t][:, :, 2].min(axis=1) > 0.05)).astype(np.int8)
    for s in spots:
        out[((c - np.asarray(s)) ** 2).sum(axis=1) < reach * reach] = 2
    return out


def cut(prims: list[dict], rot, h: float) -> list[dict]:
    """Lo de `shown` por debajo de la altura `h` (de la pieza ya girada con `rot`); los triángulos que cruzan, partidos. Sin tapa: la pone `cap`."""
    up3 = np.asarray(rot, float)[2] @ UP.T                                    # la altura de un punto de la escena
    out = []
    for q in prims:
        pos, tri, nrm = np.asarray(q["pos"], float), np.asarray(q["tri"], np.int64), np.asarray(q["nrm"], float)
        z = pos @ up3 - h
        over = z[tri] > 0
        n = over.sum(axis=1)
        keep, new = [tri[n == 0]], []
        base = len(pos)
        for k, one_over in ((1, True), (2, False)):                            # uno por encima: queda un cuadrilátero; dos: un triángulo
            t = tri[n == k]
            if not len(t):
                continue
            i = np.arange(len(t))
            a = (over[n == k] if one_over else ~over[n == k]).argmax(axis=1)
            a, b, c = t[i, a], t[i, (a + 1) % 3], t[i, (a + 2) % 3]
            s, u = (z[a] / (z[a] - z[b]))[:, None], (z[a] / (z[a] - z[c]))[:, None]
            m = len(t)
            new.append((pos[a] + (pos[b] - pos[a]) * s, nrm[a]))
            new.append((pos[a] + (pos[c] - pos[a]) * u, nrm[a]))
            p1, p2 = base + np.arange(m), base + m + np.arange(m)
            keep += [np.column_stack([p1, b, c]), np.column_stack([p1, c, p2])] if one_over else [np.column_stack([a, p1, p2])]
            base += 2 * m
        t = np.concatenate(keep)
        if not len(t):
            continue
        pos = np.concatenate([pos, *(p for p, _n in new)])
        nrm = np.concatenate([nrm, *(v for _p, v in new)])
        use = np.zeros(len(pos), bool)
        use[t.reshape(-1)] = True
        idx = np.cumsum(use) - 1
        out.append({"kind": q["kind"], **SC.prim(pos[use], idx[t], nrm[use])})
    return out


def cap(img: np.ndarray, size, h: float, most: int = 420) -> dict | None:
    """La cara de arriba de lo que ha crecido: los tramos encendidos de la capa (`raster.Stack.image`, sin espejo) a la altura `h`."""
    k = max(1, max(img.shape) // most)
    on = np.pad(img[k // 2::k, k // 2::k] > 0, ((0, 0), (1, 1))).astype(np.int8)
    d = np.diff(on, axis=1)
    r, a = np.nonzero(d == 1)
    if not len(r):
        return None
    b = np.nonzero(d == -1)[1]
    px, py = size[0] * k / img.shape[1], size[1] * k / img.shape[0]
    x1, x2, y1 = a * px, np.minimum(b * px, size[0]), size[1] - r * py
    y0, z, m = np.maximum(y1 - py, 0), np.full(len(r), h), len(r)
    pos = up(np.concatenate([np.column_stack(c) for c in ((x1, y0, z), (x2, y0, z), (x2, y1, z), (x1, y1, z))]))
    i = np.arange(m)
    return {"kind": "fine", **SC.prim(pos, np.concatenate([np.column_stack([i, i + m, i + 2 * m]), np.column_stack([i, i + 2 * m, i + 3 * m])]), np.tile([0.0, 1, 0], (4 * m, 1)))}


def bed_prim(sc: dict, w: float, d: float) -> dict:
    """La cama, con una raya cada 10 mm y otra más clara cada 50."""
    k = min(8.0, 2048 / max(w, d))
    W, H = max(8, round(w * k)), max(8, round(d * k))
    rgb = lambda c: tuple(int(c[i:i + 2], 16) for i in (5, 3, 1))  # noqa: E731 — BGR
    img = np.full((H, W, 3), rgb(BED), np.uint8)
    for step, col, wide in ((10, LINE, 1), (50, BOLD, 2)):
        for x in np.arange(0, w + 0.1, step):
            cv2.line(img, (round(x * k), 0), (round(x * k), H), rgb(col), wide, cv2.LINE_AA)
        for y in np.arange(0, d + 0.1, step):
            cv2.line(img, (0, H - 1 - round(y * k)), (W, H - 1 - round(y * k)), rgb(col), wide, cv2.LINE_AA)
    tex = SC.add_texture(sc, cv2.imencode(".png", img)[1].tobytes(), name="Cama", wrap="clamp")
    mat = SC.add_material(sc, SC.material(name="Cama", color="#FFFFFF", roughness=0.95, maps={"base": tex}, double_sided=True))
    pos = up(np.array([[0, 0, 0], [w, 0, 0], [w, d, 0], [0, d, 0]], float)) - [0, 0.05, 0]
    return SC.prim(pos, [[0, 1, 2], [0, 2, 3]], np.tile([0.0, 1, 0], (4, 1)), [[0, 1], [1, 1], [1, 0], [0, 0]], mat)


class Stage(SceneViewer):
    moved = Signal(str, float, float)
    chosen = Signal(str)
    faced = Signal(object, object)
    marked = Signal(int)
    turned = Signal(str, object)
    raised = Signal(str, float)
    grabbed = Signal(object)                                  # mientras se arrastra: los grados o los mm de ahora

    def __init__(self, color: str, parent=None):
        super().__init__(parent)
        self.color, self.home = color, None                   # `home`: la página en la que está puesto
        self.cube = False
        self.r.opts.update(grid=False, edges=False, bg=T.BG)
        self.movable, self.mode, self.lit = False, "", ""
        self.fixed: set[str] = set()                          # con «No mover»
        self.marks: list[tuple] = []
        self.caption = ""
        self.free: tuple | None = None                        # (ancho, alto) de lo que se ve, si hay algo flotando encima
        self.dots: list = []
        self.grip: dict | None = None                         # {"node", "what": "turn" | "up", "deg", "rings": cuáles, "center", "radius", "low"}
        self._hold: dict | None = None
        self._slide: dict | None = None
        self._bed = None
        self._sig = None

    def theme_changed(self) -> None:
        """De noche a día con las piezas puestas: el fondo y el dibujo de la cama, sin tocar nada más de la escena."""
        self.set_option("bg", T.BG)
        if self._bed:
            keep = SC.new_scene()
            bed_prim(keep, *self._bed[0])
            new, tex = next(iter(keep["textures"].values())), self._bed[2]["textures"]
            for k in tex:
                tex[k] = new
                if self.sc and k in self.sc["textures"]:
                    self.sc["textures"][k] = new
            self.set_scene(self.sc, refit=False)

    # ------------------------------------------------------------------ escena
    def show_pieces(self, items: list[dict], bed=None, lit: str = "", refit: bool | None = None) -> None:
        """`items`: [{"node", "prims": lo de `shown`[, "rot", "at"]}]. Encuadra solo si cambia lo que se mira (`refit` manda)."""
        sc = SC.new_scene()
        if bed:
            if self._bed is None or self._bed[0] != tuple(bed):
                keep = SC.new_scene()
                self._bed = (tuple(bed), bed_prim(keep, *bed), keep)
            _k, prim, keep = self._bed
            sc["materials"].update(keep["materials"])
            sc["textures"].update(keep["textures"])
            SC.add_object(sc, [prim], "Cama", oid="bed")
        tone = {"fine": GREY, "hang": HANG, "fail": FAIL}
        meshes: dict[int, str] = {}
        for i in items:
            pid = i["node"].split(":")[0]
            if i.get("color"):                                 # una pieza de ayuda, con su propio color
                SC.add_material(sc, SC.material(name=pid, color=i["color"], roughness=0.6), f"{pid}/own")
            for k, c in tone.items():
                if f"{pid}/{k}" not in sc["materials"]:
                    SC.add_material(sc, SC.material(name=k, color=c, roughness=0.42), f"{pid}/{k}")
            for q in i["prims"]:
                q["mat"] = f"{pid}/own" if i.get("color") else f"{pid}/{q['kind']}"
            m = np.eye(4)
            if i.get("rot") is not None:
                m[:3, :3] = UP @ np.asarray(i["rot"], float) @ UP.T
            m[:3, 3] = up(i.get("at", (0.0, 0.0, 0.0)))
            if id(i["prims"]) in meshes:                       # otra copia: la misma malla en la tarjeta
                SC.add_node(sc, meshes[id(i["prims"])], i["node"], m, oid=i["node"])
            else:
                SC.add_object(sc, i["prims"], i["node"], m, oid=i["node"])
                meshes[id(i["prims"])] = SC.node(sc, i["node"])["mesh"]
        sig = (tuple(bed) if bed else None, None if bed else tuple(sorted(id(i["prims"]) for i in items)))
        if refit is None:
            refit = sig != self._sig
        self._sig = sig
        self.set_scene(sc, refit=False)
        self.light(lit)
        if refit:
            self.look()

    def light(self, node: str) -> None:
        """El color del espacio en la pieza elegida."""
        self.lit = node
        pid = node.split(":")[0]
        for k, m in (self.sc or {"materials": {}})["materials"].items():
            if k.endswith("/fine"):
                m["color"] = self.color if pid and k == pid + "/fine" else GREY
        self.update()

    @property
    def cam(self):
        return self.layout3d.cams[self.layout3d.main]

    def look(self, yaw: float = -32, pitch: float = 30) -> None:
        c = self.cam
        if c.ortho:
            c.set_view("persp")
        c.yaw, c.pitch = yaw, pitch
        self.fit()

    def from_top(self) -> None:
        self.set_view("top")

    def _fit_views(self, only=None) -> None:
        super()._fit_views(only)
        if self.free and self.width() > 1:
            w, h = self.free
            self.cam.fit(self.bbox(), w / h)
            self.cam.dist *= self.height() / h

    def go_to(self, point) -> None:
        """Acerca la vista a un punto de la pieza, por el lado desde el que se ve."""
        c, q = self.cam, up(point)
        lo, hi = self.bbox()
        out = q - (np.asarray(lo) + hi) / 2
        if c.ortho:
            c.set_view("persp")
        self.fit()
        c.yaw = float(np.degrees(np.arctan2(out[0], out[2]))) if np.hypot(out[0], out[2]) > 1e-3 else c.yaw
        c.pitch = float(np.clip(np.degrees(np.arctan2(out[1], np.hypot(out[0], out[2]))), -50, 60))
        c.target = q
        c.dist *= 0.45
        self.update()

    # ------------------------------------------------------------------ ratón
    def _floor(self, x: float, y: float):
        got = self.layout3d.ray(x, y, self.width(), self.height())
        if got is None or abs(got[2][1]) < 1e-9:
            return None
        s = -got[1][1] / got[2][1]
        return down(got[1] + s * got[2])[:2] if s > 0 or self.cam.ortho else None

    def mark_at(self, x: float, y: float) -> int | None:
        for i, xy in reversed(self._spots()):
            if (xy[0] - x) ** 2 + (xy[1] - y) ** 2 <= (MARK + 2) ** 2:
                return i
        return None

    def mousePressEvent(self, e) -> None:
        x, y = e.position().x(), e.position().y()
        if e.button() == Qt.LeftButton and not self._press:
            if self.grip and (got := self._grip_at(x, y)) is not None:
                self._hold = got
                return
            if (i := self.mark_at(x, y)) is not None:
                self.marked.emit(i)
                return
            if self.movable and (hit := self.pick(x, y)) and hit["node"] != "bed":
                self.chosen.emit(hit["node"])
                if hit["node"] not in self.fixed:
                    self._slide = {"node": hit["node"], "from": self._floor(x, y), "m": np.array(SC.node(self.sc, hit["node"])["matrix"], float), "d": (0.0, 0.0), "px": (x, y)}
                return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e) -> None:
        if self._hold is not None:
            self._pull(e.position().x(), e.position().y())
            return
        s = self._slide
        if s is None:
            super().mouseMoveEvent(e)
            return
        x, y = e.position().x(), e.position().y()
        now = self._floor(x, y)
        if now is None or s["from"] is None or s["d"] == (0.0, 0.0) and abs(x - s["px"][0]) + abs(y - s["px"][1]) < 4:
            return
        s["d"] = tuple(float(v) for v in now - s["from"])
        m = s["m"].copy()
        m[:3, 3] += up([*s["d"], 0.0])
        SC.node(self.sc, s["node"])["matrix"] = m.tolist()
        self.update()

    def mouseReleaseEvent(self, e) -> None:
        if self._hold is not None:
            h, self._hold = self._hold, None
            if h["moved"]:
                self.turned.emit(self.grip["node"], h["deg"]) if h["ring"] is not None else self.raised.emit(self.grip["node"], h["z"])
            self.update()
            return
        s, self._slide = self._slide, None
        if s is None:
            super().mouseReleaseEvent(e)
        elif s["d"] != (0.0, 0.0):
            self.moved.emit(s["node"], *s["d"])

    def _click(self, x: float, y: float, add: bool) -> None:
        hit = self.pick(x, y)
        if hit is None or hit["node"] == "bed":
            return
        if self.mode == "face":
            nd = SC.node(self.sc, hit["node"])
            q = self.sc["meshes"][nd["mesh"]]["prims"][hit["prim"]]
            a, b, c = q["pos"][q["tri"][hit["tri"]]]
            n = np.cross(b - a, c - a)
            self.faced.emit(down(n / max(np.linalg.norm(n), 1e-300)), down(np.asarray(hit["point"]) - np.array(nd["matrix"], float)[:3, 3]))
        else:
            self.chosen.emit(hit["node"])

    # ------------------------------------------------------------------ girar y subir
    def _xy(self, pts) -> np.ndarray:
        return GZ.project(self.cam, self.width(), self.height(), up(pts))[0]

    def _ring(self, i: int, deg=None) -> np.ndarray:
        """El aro i en px, un punto por grado, en el sentido en que crece el giro."""
        g = self.grip
        a = ring_axes(g["deg"] if deg is None else deg)[i]
        u = np.cross(a, [0.0, 0, 1] if abs(a[2]) < 0.9 else [1.0, 0, 0])
        u /= np.linalg.norm(u)
        t = np.radians(np.arange(360))[:, None]
        return self._xy(np.asarray(g["center"]) + g["radius"] * (np.cos(t) * u + np.sin(t) * np.cross(a, u)))

    def _arrow(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """La flecha de subir, en px: el pie en la base, el tirador a la altura de la pieza y lo que se mueve por mm."""
        g = self.grip
        c, z = np.array(g["center"], float), (self._hold or {}).get("z", g["low"])
        c[0] += g["beside"]
        p = self._xy([[c[0], c[1], 0], [c[0], c[1], z], [c[0], c[1], z + 1]])
        return p[0], p[1], p[2] - p[1]

    def _grip_at(self, x: float, y: float) -> dict | None:
        g = self.grip
        if g["what"] == "up":
            _foot, tip, one = self._arrow()
            ok = np.hypot(*(tip - (x, y))) < 20
            return {"ring": None, "z": g["low"], "from": g["low"], "px": (x, y), "one": one, "moved": False} if ok else None
        best = None
        for i in g["rings"]:
            d = np.hypot(*(self._ring(i) - (x, y)).T)
            k = int(d.argmin())
            if d[k] < 10 and (best is None or d[k] < best[0]):
                best = float(d[k]), i, k
        return best and {"ring": best[1], "at": best[2], "sum": 0.0, "deg": list(g["deg"]), "from": list(g["deg"]), "path": self._ring(best[1]), "moved": False}

    def _pull(self, x: float, y: float) -> None:
        h, g = self._hold, self.grip
        nd = SC.node(self.sc, g["node"])
        if nd is None:
            return
        if "m" not in h:
            h["m"] = np.array(nd["matrix"], float)
        m = h["m"].copy()
        if h["ring"] is None:
            one = h["one"]
            h["z"] = float(np.clip(round(h["from"] + float(np.dot(np.subtract((x, y), h["px"]), one)) / max(float(one @ one), 1e-9), 1), 0, g["most"]))
            m[:3, 3] += up([0.0, 0.0, h["z"] - h["from"]])
            h["moved"] = h["z"] != h["from"]
            self.grabbed.emit(h["z"])
        else:
            k = int(np.hypot(*(h["path"] - (x, y)).T).argmin())
            d = (k - h["at"] + 180) % 360 - 180
            h["at"], h["sum"] = k, h["sum"] + d
            v = h["from"][h["ring"]] + h["sum"]
            near = round(v / 15) * 15                          # se queda solo en los múltiplos de 15
            v = near if abs(v - near) < 2.5 else round(v)
            h["deg"][h["ring"]] = float((v + 180) % 360 - 180)
            h["moved"] = h["deg"] != h["from"]
            old, new = m[:3, :3].copy(), UP @ rotation(h["deg"]) @ UP.T
            c = up(g["center"])
            m[:3, 3] = c - new @ np.linalg.solve(old, c - m[:3, 3])
            m[:3, :3] = new
            self.grabbed.emit(h["deg"])
        nd["matrix"] = m.tolist()
        self.update()

    def _paint_grip(self, p: QPainter) -> None:
        g, h = self.grip, self._hold
        p.setBrush(Qt.NoBrush)
        if g["what"] == "turn":
            deg = h["deg"] if h else g["deg"]
            for i in g["rings"]:
                xy = self._ring(i, deg)
                on = h is not None and h["ring"] == i
                p.setPen(QPen(QColor(RINGS[i]), 4 if on else 2.4))
                p.drawPolygon(QPolygonF([QPointF(*v) for v in xy]))
                if on:
                    self._tag(p, *xy[h["at"]], f"{deg[i]:.0f}°", RINGS[i])
            return
        foot, tip, _one = self._arrow()
        z = h["z"] if h else g["low"]
        p.setPen(QPen(QColor(T.ICON), 1.5, Qt.DashLine))
        p.drawLine(QPointF(*foot), QPointF(*tip))
        p.setPen(QPen(QColor(T.WHITE), 2))
        p.setBrush(QColor(self.color))
        p.drawEllipse(QPointF(*tip), 13, 13)
        p.setPen(QPen(QColor(T.BG), 2))
        for s in (-1, 1):
            p.drawPolyline(QPolygonF([QPointF(tip[0] - 4, tip[1] + s * 3), QPointF(tip[0], tip[1] + s * 7), QPointF(tip[0] + 4, tip[1] + s * 3)]))
        self._tag(p, tip[0] + 62, tip[1], f"{z:.1f}".replace(".0", "").replace(".", ",") + " mm", T.CHROME)

    @staticmethod
    def _tag(p: QPainter, x: float, y: float, text: str, color: str) -> None:
        w = p.fontMetrics().horizontalAdvance(text) + 16
        r = QRectF(x - w / 2, y - 12, w, 24)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawRoundedRect(r, 6, 6)
        p.setPen(QColor(T.WHITE))
        p.drawText(r, Qt.AlignCenter, text)

    # ------------------------------------------------------------------ encima
    def _spots(self) -> list[tuple[int, np.ndarray]]:
        out = []
        for i, (_t, _c, pts) in enumerate(self.marks):
            if len(pts):
                xy, ok = GZ.project(self.cam, self.width(), self.height(), up(pts))
                out += [(i, q) for q, on in zip(xy, ok) if on]
        return out

    def paint_over(self, p: QPainter) -> None:
        p.setRenderHint(QPainter.Antialiasing)
        f = QFont(p.font())
        f.setPixelSize(13)
        f.setBold(True)
        p.setFont(f)
        if self.dots:
            xy, ok = GZ.project(self.cam, self.width(), self.height(), up(np.asarray(self.dots, float)))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.DANGER))
            for q in xy[ok]:
                p.drawEllipse(QPointF(*q), 4, 4)
        if self.grip and SC.node(self.sc, self.grip["node"]) is not None:
            self._paint_grip(p)
        for i, (x, y) in self._spots():
            text, color, _pts = self.marks[i]
            p.setPen(QPen(QColor(T.WHITE), 2))
            p.setBrush(QColor(color))
            p.drawEllipse(QPointF(x, y), MARK, MARK)
            p.drawText(QRectF(x - MARK, y - MARK, 2 * MARK, 2 * MARK), Qt.AlignCenter, text)
        if self.caption:
            f.setBold(False)
            f.setPixelSize(12)
            p.setFont(f)
            w = p.fontMetrics().horizontalAdvance(self.caption) + 18
            a, b = self.free or (self.width(), self.height())
            r = QRectF((self.width() - a) / 2 + 12, (self.height() + b) / 2 - 36, w, 24)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.CHROME))
            p.drawRoundedRect(r, 6, 6)
            p.setPen(QColor(T.TEXT_STRONG))
            p.drawText(r, Qt.AlignCenter, self.caption)
