"""El lienzo de SCULPT: el visor común de 3D más los pinceles.

El botón izquierdo esculpe sobre la figura y, fuera de ella, gira la vista; el central y el derecho la mueven siempre, como en SolidWorks (`render3d.nav`).
Mayús = suavizar con cualquier pincel; Ctrl = al revés (hundir, abrir, quitar máscara). A la tarjeta solo van los triángulos
que cambian: se escriben encima de los suyos, sin tocar `render3d`.
"""
from __future__ import annotations

import atexit
import time

import numpy as np
from PySide6.QtCore import QCoreApplication, QEvent, QLineF, QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPen

import brand_icons as BI
import sculpt_look as LK
import theme as T
from render3d import gizmo as GZ
from render3d import gl as RG
from render3d import scene as SC
from render3d.viewer import SceneViewer
from sculpt import brush as B
from sculpt import live as LV
from sculpt import place as PL
from sculpt import skin as SK
from sculpt import texture as TX
from sculpt import tube as TB
from sculpt import warp as WP

ACCENT = BI.ACCENT["sculpt"]
AXIS = QColor(T.DANGER)
VERTEX = 48                                   # bytes por esquina en `render3d.gl.upload`
MIN_PX, MAX_PX = 6, 400
COLOR_TOOLS = ("paint", "pick", "fill", "erase")
LINES = tuple(TB.KINDS)                       # tubo, mechón, cuerda, trenza y cuentas: se dibuja una línea y sale una pieza


WARPS = tuple(WP.KINDS)                       # doblar y retorcer: se toca por dónde y se arrastra


def _tidy_exit() -> None:
    """Al salir, lo que quedó por borrar (`deleteLater`) se borra con la QApplication aún en pie. Un visor 3D que siguiera vivo
    después aborta el proceso: Qt guarda por hilo lo que usa `QPainter` sobre OpenGL y, para soltarlo con su contexto aún vivo,
    crea una superficie cuando ya no hay aplicación («QPixmap: Must construct a QGuiApplication…», 0xC0000409)."""
    if QCoreApplication.instance() is not None:
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


atexit.register(_tidy_exit)              # va al revés: antes que la salida de PySide6, ya importado, que destruye la aplicación


def fixed(doc: dict, pid: str) -> bool:
    """La joya de FORMS: su relieve va encima de ella, así que no se puede mover de sitio."""
    j = doc.get("jewel")
    return isinstance(j, dict) and j.get("part") == pid


class SculptViewer(SceneViewer):
    cad = left_turns = True                  # como SolidWorks; fuera de la figura, el izquierdo y el lápiz siguen girando
    strokeDone = Signal(object)               # el paso del historial
    said = Signal(str)
    touchedPart = Signal(str)                 # la parte sobre la que se empieza a pintar
    sizeWanted = Signal(int)                  # Ctrl+Alt+rueda
    colorPicked = Signal(str)                 # el cuentagotas
    paintWanted = Signal()                    # se quiere pintar una parte que aún no está preparada
    warpAt = Signal(str, object)              # doblar o retorcer: la parte y el punto que se ha tocado
    warpTurned = Signal(float)                # los grados, mientras se arrastra
    lineDrawn = Signal(object)                # una línea sobre la figura: {kind, line, up, w, width}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.model = None
        self.live = LV.Live()
        self.kind = ""                        # el pincel; «» = solo mirar y elegir
        self.dials = {False: [48, 0.35], True: [24, 0.75], "texture": [90, 1.0], "line": [30, 1.0]}          # tamaño y fuerza: los de esculpir, pintar, la textura y las líneas
        self.falls = {False: "soft", True: "flat"}                 # cómo se apaga: la textura llega entera casi hasta el borde
        self.relief = {"id": "scales", "stamp": False, "own": {}}   # «Textura»: cuál, cómo, y lo que se ha tocado de cada una
        self.cfg = ""
        self.color, self.edge = "#E86060", 0.4
        self.symmetry: float | None = 0.0
        self.free = True                      # False = la malla se está rehaciendo
        self.sculptors: dict[str, B.Sculptor] = {}
        self._stroke = None                   # {st, s, pid, cam, pane, plane}
        self._shade = ""                       # el color del módulo en el marco nuevo; lo pone él
        self.seam: np.ndarray | None = None   # por dónde se cortan dos partes: tramos (n, 2, 3) (`sculpt.cut.seam`)
        self.warp: dict | None = None         # lo que se está doblando: {"w", "pts"} (`sculpt.warp`); lo pone la ventana
        self._turning: tuple | None = None    # (dónde se agarró, grados que había, hacia dónde crecen en la pantalla)
        self._line: dict | None = None        # la línea que se está dibujando
        self._hit: dict | None = None
        self._at = (0.0, 0.0)
        self._mods = Qt.NoModifier
        self._pen = False                     # el lápiz manda: Qt repite cada gesto como ratón
        self._send: dict[int, list] = {}      # primitiva → trozos por escribir
        self._raw: dict[int, tuple] = {}      # primitiva → lo que hay en la tarjeta (para rellenar huecos)
        self._mask_dirty = False
        self.devices = None
        self.tint = False                     # enseñar qué parte es la elegida
        self.timing: dict = {}                # lo último que ha tardado cada cosa (medidas)
        self.select_by = "node"
        self.set_option("select", ACCENT)
        self.set_option("edges", False)
        LK.dress(self)
        self.setAttribute(Qt.WA_TabletTracking, True)

    @property
    def coloring(self) -> bool:
        return self.kind in COLOR_TOOLS

    @property
    def _dial(self) -> list:
        return self.dials["texture" if self.kind == "texture" else "line" if self.lining else self.coloring]

    @property
    def shade(self) -> str:
        return self._shade

    @shade.setter
    def shade(self, c: str) -> None:
        self._shade = c
        if self.tint:
            self.set_option("select", c or ACCENT)

    def theme_changed(self) -> None:
        """De noche a día con la figura abierta: el fondo, la cuadrícula y lo que marca la parte elegida."""
        LK.dress(self)
        self.set_option("select", (self.shade or ACCENT) if self.tint or not self.model else T.EDGE_HOVER)

    @property
    def ink(self) -> QColor:
        """El color de lo que se pinta encima de la figura: el de SCULPT o, con el marco nuevo, el suyo."""
        return QColor(self.shade or ACCENT)

    @property
    def lining(self) -> bool:
        return self.kind in LINES

    @property
    def falloff(self) -> str:
        return self.falls[self.kind == "texture"]

    @falloff.setter
    def falloff(self, k: str) -> None:
        self.falls[self.kind == "texture"] = k

    @property
    def px(self) -> int:
        return self._dial[0]

    @px.setter
    def px(self, v: int) -> None:
        self._dial[0] = v

    @property
    def strength(self) -> float:
        return self._dial[1]

    @strength.setter
    def strength(self, v: float) -> None:
        self._dial[1] = v

    # ------------------------------------------------------------------ textura
    def figure(self) -> float:
        """Lo más largo de la figura, en mm."""
        lo, hi = self.bbox()
        return max(float(np.max(hi - lo)), 1.0)

    def texture(self) -> dict:
        """La textura de ahora, con lo que no se ha tocado a la medida de la figura."""
        r = self.relief
        q, one = r["own"].get(r["id"], {}), TX.motifs(r["id"]) == 1
        size = q.get("size") or max(0.5, round(self.figure() / (4 if one else 14), 1))
        return {"id": r["id"], "stamp": r["stamp"], "size": size, "deep": q.get("deep") or max(0.05, round(size * (0.05 if one else 0.2), 2)), "turn": q.get("turn", 0.0)}

    def coarse(self, mm: float | None = None) -> bool:
        """¿La malla de la parte elegida es demasiado gruesa para este dibujo? `mm` = lo que mide al estamparlo."""
        m = self.model._mesh.get(next(iter(self.nodes), None)) if self.model else None
        if m is None or not len(m["tri"]):
            return False
        t, now = m["pos"][m["tri"][::max(1, len(m["tri"]) // 4000)]], self.texture()
        edge = float(np.median(np.linalg.norm(t[:, 1] - t[:, 0], axis=1)))
        if now["stamp"]:
            mm = mm or (2 * self.mm(self._hit) if self._hit else 0)
            return bool(mm) and edge * TX.few(now["id"]) > mm / TX.motifs(now["id"])
        return edge * TX.few(now["id"]) > now["size"]

    # ------------------------------------------------------------------ figura
    def show_model(self, model, refit: bool = False) -> None:
        if model is not self.model:
            self.relief["own"].clear()                 # otra figura, otras medidas
        self.model = model
        self._stroke = None
        self.sculptors = {k: s for k, s in self.sculptors.items() if model._mesh.get(k) is s.m}
        sc = self.live.scene(model)
        keep = {id(p) for me in sc["meshes"].values() for p in me["prims"]}
        self._raw = {k: v for k, v in {**self._raw, **self.live.packed()}.items() if k in keep}
        self._send = {k: v for k, v in self._send.items() if k in keep}
        self.set_scene(sc, refit)
        self._mask_dirty = True
        self._hit = None

    def _sculptor(self, pid: str) -> B.Sculptor:
        s = self.sculptors.get(pid)
        if s is None or s.m is not self.model._mesh.get(pid):
            s = self.sculptors[pid] = B.Sculptor(self.model, pid)
        return s

    def hit(self, x: float, y: float) -> dict | None:
        """Lo que hay debajo: punto, normal y parte. Con los índices del pincel, que siguen a la malla mientras cambia."""
        got = self.layout3d.ray(x, y, self.width(), self.height()) if self.model and self.free else None
        best = None
        for p in self.model.doc["parts"] if got else ():
            if not p["visible"] or p["id"] in self._hidden or p["id"] not in self.live.kept:
                continue
            h = self._sculptor(p["id"]).pick(got[1], got[2])
            if h and (best is None or h["dist"] < best["dist"]):
                best = {**h, "part": p["id"], "locked": p["locked"], "pane": got[0]}
        return best

    def mm(self, h: dict) -> float:
        """El radio del pincel en mm donde se pinta."""
        i = h["pane"]
        return max(self.px / 2 * GZ.mm_per_px(self.layout3d.cams[i], self._rect(i)[3], h["point"]), 1e-3)

    # ------------------------------------------------------------------ esculpir
    def set_tint(self, on: bool) -> None:
        """Con el acento, la parte elegida; esculpiendo solo se tiñe lo tapado por la máscara, en oscuro."""
        self.tint, self._mask_dirty = on, True
        self.set_option("select", (self.shade or ACCENT) if on else T.EDGE_HOVER)

    # --- el asa común (`render3d.gizmo`): mueve la parte elegida y lo que lleva encima
    def held(self) -> list[str]:
        p = next((p for p in self.model.doc["parts"] if p["id"] in self.nodes), None) if self.model and self.free and not self.kind else None
        if p is None or p["locked"] or not p["visible"] or fixed(self.model.doc, p["id"]):
            return []
        seen = {n["id"] for n in self.sc["nodes"]}
        return [p["id"], *(i for i in PL.riders(self.model.doc, p["id"]) if i in seen)]

    def pivot(self):
        return GZ.pivot(self.sc, self.held()[:1])

    def set_brush(self, kind: str) -> None:
        if kind:
            self.set_tool("select")
        self.kind = kind
        self.setCursor(Qt.CrossCursor if kind else Qt.ArrowCursor)
        self.update()

    def _brush(self, h: dict, mods, pressure: float | None = None) -> B.Brush:
        if self.coloring:
            return B.Brush("paint", self.mm(h), self.strength * (1.0 if pressure is None else pressure), invert=(self.kind == "erase") != bool(mods & Qt.ControlModifier),
                           color=self.color, edge=self.edge)
        kind = "smooth" if mods & Qt.ShiftModifier else self.kind
        if kind == "texture":
            q = self.texture()
            self.relief["own"][q["id"]] = {k: q[k] for k in ("size", "deep", "turn")}          # la figura crece al esculpir: la medida ya no se mueve sola
            return B.Brush(kind, self.mm(h), self.strength * (1.0 if pressure is None else pressure), self.falloff, bool(mods & Qt.ControlModifier),
                           tex=TX.height(q["id"], self.cfg), period=q["size"] * TX.motifs(q["id"]), deep=q["deep"], turn=q["turn"], stamp=q["stamp"])
        return B.Brush(kind, self.mm(h), self.strength * (1.0 if pressure is None else pressure), self.falloff,
                       bool(mods & Qt.ControlModifier) and kind != "smooth")

    def begin(self, x: float, y: float, mods=Qt.NoModifier, pressure: float | None = None) -> bool:
        """Empieza un trazo ahí. False si no hay figura debajo (o no se puede)."""
        h = self.hit(x, y) if self.kind else None
        if h is None:
            return False
        if self.kind == "pick" or self.coloring and mods & Qt.AltModifier:
            self.colorPicked.emit(SK.colour_at(self.model, h["part"], h))
            return True
        if self.kind in WARPS:
            self.set_active(h["pane"])
            self.warpAt.emit(h["part"], np.asarray(h["point"], float))
            if self.warp:
                self._turning = ((x, y), self.warp["w"]["angle"], self._way(h))
            self._hit = h
            self.update()
            return True
        if self.lining:                                # va encima, sin tocar lo de debajo: da igual el candado
            r = self.mm(h)
            self.set_active(h["pane"])
            self._line = {"kind": self.kind, "pane": h["pane"], "width": 2 * r, "line": [], "up": [], "w": [], "over": []}
            self._point(h["point"], h["normal"], pressure)
            self._hit = h
            self.update()
            return True
        if h["locked"]:
            self.said.emit("Esa parte está bloqueada: quítale el candado para " + ("pintarla" if self.coloring else "esculpirla"))
            return True
        if self.coloring and self.model.mesh(h["part"]).get("skin") is None:
            self.paintWanted.emit()
            return True
        self.set_active(h["pane"])
        s = self._sculptor(h["part"])
        if self.kind == "fill":
            self.touchedPart.emit(h["part"])
            step = SK.fill(s, h, self.color, symmetry=self.symmetry)
            if step:
                self.strokeDone.emit(step)
            self.update()
            return True
        b = self._brush(h, mods, pressure)
        st = s.stroke(b, h["point"], h["normal"], self.symmetry)
        self._stroke = {"st": st, "s": s, "pid": h["part"], "pane": h["pane"], "at": np.asarray(h["point"], float), "full": b.strength if pressure is None else self.strength}
        self.touchedPart.emit(h["part"])
        if b.kind != "grab":
            self._changed(h["part"], s, st.dirty, b.kind)
        self._hit = h
        self.update()
        return True

    def _point(self, at, up, pressure: float | None) -> None:
        q, at = self._line, np.asarray(at, float)
        if q["line"] and np.linalg.norm(at - q["line"][-1]) < 0.04 * q["width"]:
            return
        q["line"].append(at)
        q["up"].append(np.asarray(up, float))
        q["w"].append(1.0 if pressure is None else max(0.12, pressure))

    def _draw_line(self, x: float, y: float, pressure: float | None) -> None:
        """Sigue la línea: por la figura o, al salirse, por el aire a la misma distancia (un mechón que cuelga)."""
        q = self._line
        h = self.hit(x, y)
        if h is None or h["pane"] != q["pane"]:
            i, o, r = self._ray(q["pane"], x, y)
            n = self.layout3d.cams[i].axes()[2]
            if r @ n < -1e-6:
                self._point(o + r * (((q["line"][-1] - o) @ n) / (r @ n)), q["up"][-1], pressure)
            self._hit = None
        else:
            self._point(h["point"], h["normal"], pressure)
            self._hit = h
        self.update()

    def _way(self, h: dict) -> np.ndarray:
        """Hacia dónde hay que arrastrar en la pantalla para que los grados crezcan: hacia donde va lo que se dobla."""
        w = self.warp["w"]
        if w["kind"] == "twist":
            return np.array([1.0, 0.0])
        a, b, W, H = self._rect(h["pane"])
        at = np.asarray(w["at"], float)
        q, _ok = GZ.project(self.layout3d.cams[h["pane"]], W, H, [at, at + np.eye(3)[w["to"]] * max(w["zone"], 1e-3)])
        d = q[1] - q[0]
        return d / np.linalg.norm(d) if np.linalg.norm(d) > 6 else np.array([1.0, 0.0])              # viene hacia aquí: a la derecha

    def drag(self, x: float, y: float, pressure: float | None = None) -> None:
        if self._turning is not None:
            if self.warp:
                at, was, way = self._turning
                v = was + 0.5 * float((np.array([x, y]) - at) @ way)
                self.warpTurned.emit(round(v, 1) if self._mods & Qt.ControlModifier else 5.0 * round(v / 5))
            return
        if self._line is not None:
            self._draw_line(x, y, pressure)
            return
        d = self._stroke
        if d is None:
            return
        t0 = time.perf_counter()
        st = d["st"]
        if pressure is not None:
            st.b.strength = min(1.0, max(0.0, d["full"] * pressure))
        if st.b.kind == "grab" or st.b.stamp:         # va con el ratón en el plano de la pantalla
            i, o, r = self._ray(d["pane"], x, y)
            n = self.layout3d.cams[i].axes()[2]
            q = o + r * (((d["at"] - o) @ n) / min(-1e-9, r @ n) if r @ n < 0 else 0)
            ids = st.move(q)
            h = {**(self._hit or {}), "point": q}
        else:
            h = d["s"].pick(*self._ray(d["pane"], x, y)[1:])
            if h is None:                             # fuera de la parte: el trazo espera y sigue al volver a entrar
                d["out"] = True
                return
            if d.pop("out", False):
                st.last, st.normal = np.asarray(h["point"], np.float32), np.asarray(h["normal"], np.float32)
            h = {**h, "part": d["pid"], "locked": False, "pane": d["pane"]}
            ids = st.move(h["point"], h["normal"])
        t1 = time.perf_counter()
        self._hit = h
        self._changed(d["pid"], d["s"], ids, st.b.kind)
        self.timing = {"brush": t1 - t0, "points": len(ids), "pack": time.perf_counter() - t1}
        self.update()

    def finish(self, up: bool = True) -> None:
        """Acaba el trazo. `up`: se ha soltado; si no, es que hay que calcular algo, y lo que se dobla sigue en la mano."""
        if self._turning is not None:
            self._turning = None if up else self._turning
            self.update()
            return
        if self._line is not None:
            q, self._line = self._line, None
            self.update()
            self.lineDrawn.emit(q)
            return
        d, self._stroke = self._stroke, None
        if d is None:
            return
        step = d["st"].end()
        color = d["st"].b.kind == "paint"
        if not color:
            self.live.touched(d["pid"])
        self.update()
        if step:
            if not color:
                self._bounds()
            self.strokeDone.emit(step)

    def cancel(self) -> bool:
        """Deja a medias el trazo y lo devuelve como estaba."""
        if self._turning is not None:
            was, self._turning = self._turning[1], None
            self.warpTurned.emit(was)
            return True
        if self._line is not None:
            self._line = None
            self.update()
            return True
        d, self._stroke = self._stroke, None
        if d is None:
            return False
        step = d["st"].end()
        if step:
            if step["kind"] == "color":
                d["s"].m["skin"].put(step["ids"], step["before"])
            else:
                (d["s"].m["mask"] if step["kind"] == "mask" else d["s"].pos)[step["ids"]] = step["before"]
            self.apply_step(step, d["s"])
        return True

    def apply_step(self, step: dict, s=None) -> None:
        """Un trazo deshecho o rehecho: solo sus puntos vuelven a la tarjeta."""
        s = s or self._sculptor(step["part"])
        if step["kind"] == "color":                   # `put` ya ha dejado dicho qué trozos de la textura cambian
            self.update()
            return
        ids = step["ids"].astype(np.int64)
        if step["kind"] == "mask":
            self._changed(step["part"], s, ids, "mask")
        else:
            self._changed(step["part"], s, s.moved(ids), "")
            self._bounds()
        self.live.touched(step["part"])
        self.update()

    def _changed(self, pid: str, s, ids: np.ndarray, kind: str) -> None:
        if kind == "mask":
            self._mask_dirty = True
            return
        if kind == "paint":
            return
        for prim, faces, data in self.live.moved(pid, s, ids):
            self._send.setdefault(id(prim), []).append((prim, faces, data))

    def _bounds(self) -> None:
        """Las cajas de lo que ha cambiado: de ellas sale el sitio de las sombras."""
        for it in self.r.prims.values():
            lo, hi = it["prim"]["pos"].min(axis=0), it["prim"]["pos"].max(axis=0)
            it["center"] = (lo + hi) / 2
            it["corners"] = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])

    def _ray(self, pane: int, x: float, y: float):
        """El rayo del ratón en una vista, aunque se haya salido de ella."""
        a, b, w, h = self._rect(pane)
        o, d = self.layout3d.cams[pane].ray(x - a, y - b, w, h)
        return pane, np.asarray(o, float), np.asarray(d, float)

    # ------------------------------------------------------------------ tarjeta
    def _sync(self) -> None:
        self._mask_dirty |= self._sel_dirty
        if self._dirty and self.r.ok:
            self._seed()
        super()._sync()
        if self._send and self.r.ok:
            t0, sent = time.perf_counter(), 0
            for k, items in self._send.items():
                it = self.r.prims.get(k)
                if it is None or it["prim"] is not items[0][0]:
                    continue
                if it["wire"]:                        # el alambre se rehace al pedirlo
                    RG.destroy(it["wire"])
                    it["wire"] = None
                raw = self._raw.get(k)
                if raw is None:
                    p, t = it["prim"], it["prim"]["tri"].reshape(-1)
                    from render3d import uv as UV
                    raw = self._raw[k] = np.concatenate([p["pos"][t], p["nrm"][t], p["uv"][t], UV.tangents(p)[t]],
                                                        axis=1).astype(np.float32).reshape(-1, 3, 12)
                faces = []
                for _p, f, data in items:
                    raw[f, :, :6] = data
                    faces.append(f)
                it["buf"].bind()
                for a, b in LV.runs(np.unique(np.concatenate(faces)) if len(faces) > 1 else faces[0]):
                    data = raw[a:b].tobytes()
                    it["buf"].write(a * 3 * VERTEX, data, len(data))
                    sent += len(data)
                it["buf"].release()
            self._send = {}
            self.timing["upload"], self.timing["bytes"] = time.perf_counter() - t0, sent
        if self.r.ok:
            self._send_paint()
        if self._mask_dirty and self.r.ok and self.model:
            self._mask_dirty = False
            self.r.select(self.nodes if self.tint else (), self.live.masked(self.model))

    def _seed(self) -> None:
        """Las mallas grandes que ya vienen preparadas del otro hilo: se suben tal cual y `SceneRenderer` las encuentra hechas."""
        for me in (self.sc or {"meshes": {}})["meshes"].values():
            for p in me["prims"]:
                raw = self._raw.get(id(p))
                if raw is None or id(p) in self.r.prims:
                    continue
                one = np.zeros((1, 3))
                it = RG.upload(self.r.prog, one, one, one[:, :2], [[0, 0, 0]])      # el reparto de los datos, con un triángulo
                data = raw.tobytes()
                it["buf"].bind()
                it["buf"].allocate(data, len(data))
                it["buf"].release()
                lo, hi = p["pos"].min(axis=0), p["pos"].max(axis=0)
                it.update(prim=p, n=raw.shape[0] * 3, gem=None, edge=None, wire=None, turn=None, center=(lo + hi) / 2,
                          corners=np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]))
                self.r.prims[id(p)] = it

    def _send_paint(self) -> None:
        """Lo que ha cambiado de cada textura que se está pintando, encima de la que ya tiene la tarjeta."""
        f = None
        for tid, d in (self.sc or {"textures": {}})["textures"].items():
            k, (src, gt) = getattr(d, "skin", None), self.r.textures.get(tid, (None, None))
            if k is None or not k.pending or src is not d or gt is None:
                continue
            todo, k.pending = k.pending, []
            if gt.width() != k.w or gt.height() != k.h:           # la tarjeta la tiene reducida: entera otra vez
                self.r.textures.pop(tid)[1].destroy()
                self.r.set_scene(self.sc)
                continue
            f = f or self.context().functions()
            gt.bind()
            f.glPixelStorei(0x0CF5, 1)                            # GL_UNPACK_ALIGNMENT
            if sum((c - a) * (e - b) for a, b, c, e in todo) > k.w * k.h:
                todo = [(0, 0, k.w, k.h)]
            for a, b, c, e in todo:
                f.glTexSubImage2D(0x0DE1, 0, a, b, c - a, e - b, 0x1907, 0x1401, k.page[b:e, a:c].tobytes())       # RGB, bytes
            f.glPixelStorei(0x0CF5, 4)
            f.glGenerateMipmap(0x0DE1)
            gt.release()

    def _fresh(self):
        self._raw = {k: v for k, v in self._raw.items() if k not in self._send}      # lo que tenía cambios por mandar se rehace entero
        self._send, self._mask_dirty = {}, True
        return super()._fresh()

    # ------------------------------------------------------------------ ratón y lápiz
    def mousePressEvent(self, e) -> None:
        if self._pen or self._stroke or self._line or self._turning:
            return
        x, y = e.position().x(), e.position().y()
        if e.button() == Qt.LeftButton and self.kind and not self._press and not self._over_cube(x, y) \
                and not self.layout3d.splitter(x, y, self.width(), self.height()):
            if not self.free:
                self.said.emit("Espera un momento: la malla se está rehaciendo")
                return
            if self.begin(x, y, e.modifiers()):
                return
        super().mousePressEvent(e)

    def _over_cube(self, x: float, y: float) -> bool:
        from render3d import overlay as OV
        i = self.layout3d.at(x, y, self.width(), self.height())
        if i is None:
            return False
        a, b, w, h = self._rect(i)
        cam = self.layout3d.cams[i]
        return bool(self.cube and not cam.ortho and OV.cube_hit(cam, w, h, x - a + self.cube_off[0], y - b - self.cube_off[1]))

    def mouseMoveEvent(self, e) -> None:
        x, y = e.position().x(), e.position().y()
        self._at, self._mods = (x, y), e.modifiers()
        if self._pen:
            return
        if self._stroke or self._line or self._turning:
            self.drag(x, y)
            return
        super().mouseMoveEvent(e)
        if not self._press:
            self._look(x, y)

    def _look(self, x: float, y: float) -> None:
        old, self._hit = self._hit, self.hit(x, y) if self.kind else None
        if self.kind:
            self.setCursor(Qt.BlankCursor if self._hit else Qt.ArrowCursor)
        if old or self._hit:
            self.update()

    def mouseReleaseEvent(self, e) -> None:
        if (self._stroke or self._line or self._turning) and not self._pen:
            if e.button() == Qt.LeftButton:
                self.finish()
            return
        super().mouseReleaseEvent(e)

    def tabletEvent(self, e) -> None:
        """El lápiz: la presión cambia la fuerza y la punta de atrás hunde. Sin pincel, Qt lo convierte en ratón."""
        from draw import qt_input as QI
        x, y, t = e.position().x(), e.position().y(), e.type()
        if t == QEvent.TabletPress and e.button() == Qt.LeftButton and self.kind and self.free and not self._over_cube(x, y):
            mods = e.modifiers() ^ Qt.ControlModifier if QI.is_eraser(e) else e.modifiers()
            if self.begin(x, y, mods, self.pressure(e)):
                self._pen = True
                e.accept()
                return
        elif self._pen and t == QEvent.TabletMove:
            self._at = (x, y)
            self.drag(x, y, self.pressure(e))
            e.accept()
            return
        elif self._pen and t == QEvent.TabletRelease:
            self._pen = False
            self.finish()
            e.accept()
            return
        elif t == QEvent.TabletMove and self.kind and not e.buttons():
            self._at = (x, y)
            self._look(x, y)
        e.ignore()

    def pressure(self, e) -> float:
        """La presión con la curva de ese lápiz (Ajustes › Tableta y lápiz)."""
        from draw import qt_input as QI
        p = float(e.pressure())
        if self.devices is None:
            return p
        uid, name, kind, caps = QI.device_info(e.pointingDevice())
        try:
            return self.devices.get(uid, name, kind, caps).curve(p)
        except (AttributeError, TypeError, ValueError):
            return p

    def wheelEvent(self, e) -> None:
        if self.kind and e.modifiers() & Qt.AltModifier:
            dy = e.angleDelta().y() or e.angleDelta().x()          # con Alt, Windows la da de lado
            self.sizeWanted.emit(round(self.px * (1.12 if dy > 0 else 1 / 1.12)) + (1 if dy > 0 else -1))
            return
        super().wheelEvent(e)

    def leaveEvent(self, e) -> None:
        super().leaveEvent(e)
        if self._hit and not self._stroke:
            self._hit = None
            self.update()

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key_Escape and self.cancel():
            return
        self._mods = e.modifiers()
        self.update()
        super().keyPressEvent(e)

    def keyReleaseEvent(self, e) -> None:
        self._mods = e.modifiers()
        self.update()
        super().keyReleaseEvent(e)

    # ------------------------------------------------------------------ lo que se pinta encima
    def paint_over(self, p) -> None:
        if self.model is None or not self.model.doc["parts"]:
            return
        p.setRenderHint(p.RenderHint.Antialiasing)
        if self.symmetry is not None and self.kind:
            lo, hi = self.bbox()
            for i, (a, b, w, h) in self.layout3d.rects(self.width(), self.height()).items():
                cam = self.layout3d.cams[i]
                if abs(cam.axes()[0][0]) < 0.2:       # de perfil, el eje es un punto: no dice nada
                    continue
                g = (hi[1] - lo[1]) * 0.06
                z = hi[2]
                q, ok = GZ.project(cam, w, h, [[self.symmetry, lo[1] - g, z], [self.symmetry, hi[1] + g, z]])
                if ok.all():
                    p.setPen(QPen(AXIS, 1.2, Qt.DashLine))
                    p.drawLine(QPointF(a + q[0][0], b + q[0][1]), QPointF(a + q[1][0], b + q[1][1]))
        if self._line:
            self._paint_line(p)
        if self.warp:
            self._paint_warp(p)
        if self.seam is not None and len(self.seam):
            p.setPen(QPen(self.ink, 2.6))
            for i, (a, b, w, h) in self.layout3d.rects(self.width(), self.height()).items():
                q, ok = GZ.project(self.layout3d.cams[i], w, h, self.seam.reshape(-1, 3))
                p.drawLines([QLineF(a + u[0], b + u[1], a + z[0], b + z[1]) for u, z, k, j in zip(q[::2], q[1::2], ok[::2], ok[1::2]) if k and j])
        h = self._hit
        if not self.kind or h is None:
            return
        a, b, w, hh = self._rect(h["pane"])
        cam = self.layout3d.cams[h["pane"]]
        q, ok = GZ.project(cam, w, hh, h["point"])
        if not ok[0]:
            return
        c, r = QPointF(a + q[0][0], b + q[0][1]), 7 if self.kind in WARPS else self.px / 2
        off = h["locked"]
        p.setBrush(Qt.NoBrush)
        if self.kind in ("pick", "fill"):                             # un punto, y el color que se pondría o el que hay
            p.setPen(QPen(QColor(LK.STRONG), 2))
            p.setBrush(QColor(self.color if self.kind == "fill" else SK.colour_at(self.model, h["part"], h)))
            p.drawEllipse(QPointF(c.x() + 18, c.y() - 18), 9, 9)
            p.drawLine(QPointF(c.x() - 7, c.y()), QPointF(c.x() + 7, c.y()))
            p.drawLine(QPointF(c.x(), c.y() - 7), QPointF(c.x(), c.y() + 7))
            return
        p.setPen(QPen(QColor(T.FAINT) if off else QColor(LK.STRONG) if self.coloring else self.ink, 2.2))
        p.drawEllipse(c, r, r)
        if self.lining or self.kind in WARPS:
            return
        soft = QColor(LK.STRONG)
        soft.setAlpha(150)
        p.setPen(QPen(soft, 1.1))
        inner = r * (1 - self.edge / 2) if self.coloring else r * {"soft": 0.54, "linear": 0.5, "sharp": 0.3, "flat": 0.92}[self.falloff]          # donde hace la mitad
        p.drawEllipse(c, inner, inner)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(LK.STRONG))
        p.drawEllipse(c, 1.8, 1.8)
        if self.symmetry is not None:
            m = np.asarray(h["point"], float).copy()
            m[0] = 2 * self.symmetry - m[0]
            q, ok = GZ.project(cam, w, hh, m)
            if ok[0] and self.coloring:
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(self.ink, 2, Qt.DashLine))
                p.drawEllipse(QPointF(a + q[0][0], b + q[0][1]), r, r)
            elif ok[0]:
                p.setBrush(self.ink)
                p.drawEllipse(QPointF(a + q[0][0], b + q[0][1]), 3, 3)

    def _paint_warp(self, p) -> None:
        """El eje de lo que se dobla, los dos bordes de la zona que hace la curva y los grados."""
        w, pts = self.warp["w"], self.warp["pts"]
        i = self.layout3d.active
        a, b, W, H = self._rect(i)
        cam = self.layout3d.cams[i]

        def path(x, pen):
            q, ok = GZ.project(cam, W, H, x)
            p.setPen(pen)
            for k in range(1, len(q)):
                if ok[k] and ok[k - 1]:
                    p.drawLine(QPointF(a + q[k - 1][0], b + q[k - 1][1]), QPointF(a + q[k][0], b + q[k][1]))
            return q
        p.setBrush(Qt.NoBrush)
        q = path(WP.line(pts, w), QPen(self.ink, 2.2, Qt.DashLine))
        for ring in WP.ends(pts, w):
            path(ring, QPen(self.ink, 1.6))
        text = f"{w['angle']:g}°".replace(".", ",")
        f = p.font()
        f.setPixelSize(16)
        f.setBold(True)
        p.setFont(f)
        at = QPointF(a + q[-1][0] + 14, b + q[-1][1] - 14)
        box = p.fontMetrics().boundingRect(text)
        box.moveBottomLeft(at.toPoint())
        box.adjust(-8, -4, 8, 4)
        r = self.rect().adjusted(60, 70, -60, -120)                                               # que no lo tapen los grupos del marco
        box.moveCenter(QPointF(min(max(box.center().x(), r.left()), r.right()), min(max(box.center().y(), r.top()), r.bottom())).toPoint())
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.CHROME))
        p.drawRoundedRect(box, 7, 7)
        p.setPen(QColor(LK.STRONG))
        p.drawText(box, Qt.AlignCenter, text)

    def _paint_line(self, p) -> None:
        """Por dónde va la pieza y lo gorda que será, mientras se dibuja; y su reflejo."""
        q = self._line
        a, b, w, h = self._rect(q["pane"])
        cam, pts = self.layout3d.cams[q["pane"]], np.array(q["line"])
        both = [pts]
        if self.symmetry is not None:
            both.append(np.column_stack([2 * self.symmetry - pts[:, 0], pts[:, 1:]]))
        for k, line in enumerate(both):
            s, ok = GZ.project(cam, w, h, line)
            c = self.ink
            c.setAlpha(120 if k == 0 else 60)
            for i in range(1, len(s)):
                if ok[i] and ok[i - 1]:
                    px = q["width"] * q["w"][i] / GZ.mm_per_px(cam, h, line[i])
                    p.setPen(QPen(c, max(1.5, px), Qt.SolidLine, Qt.FlatCap))
                    p.drawLine(QPointF(a + s[i - 1][0], b + s[i - 1][1]), QPointF(a + s[i][0], b + s[i][1]))

    def bbox(self):
        got = SC.bbox(self.sc) if self.sc else None
        return got or (np.array([-60.0, 0, -60]), np.array([60.0, 90, 60]))
