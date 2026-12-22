"""Visor común de los módulos 3D (Qt): una escena de `render3d.scene` en «Solo 3D» o en «Cuatro vistas».

Un solo lienzo OpenGL pinta las cuatro (`views.ViewLayout` reparte; `pbr.SceneRenderer` pinta), así que comparten la
geometría y la sombra. No trae menús ni rótulos: la ventana de cada módulo pone los suyos con `layout.rects` y escucha
`activeChanged`, `layoutChanged`, `selectionChanged` y `picked`.

Ratón: izquierdo = elegir (Ctrl o Mayús añade o quita) y, arrastrando en la vista 3D, girar; en planta, alzado o perfil,
desplazar. Central o derecho = girar (en una vista plana, el central desplaza); con Mayús, siempre desplazar. Rueda = acercar hacia el cursor. El divisor se
arrastra; doble clic en una vista la amplía y otro la devuelve a las cuatro.
"""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QImage
from PySide6.QtOpenGLWidgets import QOpenGLWidget

from render3d import edges as ED
from render3d import gl as RG
from render3d import scene as SC
from render3d.pbr import SceneRenderer
from render3d.pick import pick_scene
from render3d.views import ViewLayout

EMPTY = (np.full(3, -100.0), np.full(3, 100.0))       # sin nada en la escena se encuadran 20 cm
DRAG = 4                                              # px antes de que un clic pase a ser arrastre


class SceneViewer(QOpenGLWidget):
    selectionChanged = Signal(list, list)             # objetos, caras [(objeto, primitiva, nº de cara)]
    picked = Signal(object)                           # lo que devuelve `pick_scene`, o None
    activeChanged = Signal(int)
    layoutChanged = Signal()
    cameraChanged = Signal(int)
    glFailed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFormat(RG.surface_format(4))
        self.r = SceneRenderer()
        self.layout3d = ViewLayout()
        self.sc: dict | None = None
        self.pane_opts: dict[int, dict] = {}          # opciones propias de cada vista, p. ej. {0: {"mode": "hidden"}}
        self.select_by = "object"                     # object | face
        self.nodes: list[str] = []
        self.faces: list[tuple] = []
        self._groups: dict = {}
        self._dirty = self._sel_dirty = self._fit = False
        self._press = None
        self.setMinimumSize(320, 240)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)

    # --- escena
    def set_scene(self, sc: dict | None, refit: bool = True) -> None:
        """Pone la escena, o avisa de que ha cambiado. Lo elegido se conserva si sigue existiendo."""
        self.sc = sc
        live = {id(p) for me in (sc or {"meshes": {}})["meshes"].values() for p in me["prims"]}
        self._groups = {k: v for k, v in self._groups.items() if k in live and v[0] is not None}
        ids = {n["id"] for n in (sc or {"nodes": []})["nodes"]}
        nodes = [n for n in self.nodes if n in ids]
        faces = [f for f in self.faces if f[0] in ids and self._group(f[0], f[1]) is not None]
        if (nodes, faces) != (self.nodes, self.faces):
            self.select(nodes, faces)
        self._dirty = self._sel_dirty = True
        if refit:
            self.fit()
        self.update()

    def set_option(self, key: str, value, pane: int | None = None) -> None:
        """Una opción de `pbr.OPTS`, para todas las vistas o solo para una."""
        if pane is None:
            self.r.opts[key] = value
        else:
            self.pane_opts.setdefault(pane, {})[key] = value
        self.update()

    def set_hidden(self, ids) -> None:
        self.r.hidden = set(ids)
        self.update()

    def bbox(self):
        return (SC.bbox(self.sc) if self.sc else None) or EMPTY

    # --- vistas
    def fit(self, only: int | None = None) -> None:
        """Encuadra todas las vistas o una. Antes de enseñarse no hay tamaño: se hace al primer dibujo."""
        self._fit = not self.isVisible()
        self.layout3d.fit(self.bbox(), self.width(), self.height(), only)
        self.update()

    def set_mode(self, mode: str) -> None:
        """«single» (Solo 3D) o «quad» (Cuatro vistas)."""
        self.layout3d.set_mode(mode)
        self.layoutChanged.emit()
        self.activeChanged.emit(self.layout3d.active)
        self.fit()

    def set_order(self, order: str) -> None:
        """Orden de las cuatro vistas (`views.ORDERS`); las opciones propias de cada una la siguen."""
        moved = self.layout3d.set_order(order)
        self.pane_opts = {moved[i]: o for i, o in self.pane_opts.items() if i in moved}
        self.layoutChanged.emit()
        self.activeChanged.emit(self.layout3d.active)
        self.fit()

    def set_view(self, name: str, pane: int | None = None) -> None:
        """Pone una vista con nombre (`views.VIEWS`) en un hueco; sin decir cuál, en el activo."""
        i = self.layout3d.active if pane is None else pane
        self.layout3d.cams[i].set_view(name)
        self.fit(i)
        self.cameraChanged.emit(i)

    def set_active(self, i: int) -> None:
        if i != self.layout3d.active:
            self.layout3d.active = i
            self.activeChanged.emit(i)

    # --- selección
    def _group(self, nid: str, prim: int):
        """Número de cara de cada triángulo de una primitiva (guardado), o None si ya no existe."""
        nd = SC.node(self.sc, nid) if self.sc else None
        me = self.sc["meshes"].get(nd["mesh"]) if nd else None
        if me is None or prim >= len(me["prims"]):
            return None
        p = me["prims"][prim]
        got = self._groups.get(id(p))
        if got is None or got[0] is not p:
            got = self._groups[id(p)] = (p, ED.face_groups(p))
        return got[1]

    def select(self, nodes=(), faces=()) -> None:
        self.nodes, self.faces = list(nodes), list(faces)
        self._sel_dirty = True
        self.selectionChanged.emit(self.nodes, self.faces)
        self.update()

    def pick(self, x: float, y: float) -> dict | None:
        """Lo que hay bajo el cursor (px del visor), con su número de cara en `face`."""
        got = self.layout3d.ray(x, y, self.width(), self.height()) if self.sc else None
        hit = pick_scene(self.sc, got[1], got[2], self.r.hidden) if got else None
        if hit:
            hit["face"] = int(self._group(hit["node"], hit["prim"])[hit["tri"]])
        return hit

    def _click(self, x: float, y: float, add: bool) -> None:
        hit = self.pick(x, y)
        face = self.select_by == "face"
        old = self.faces if face else self.nodes
        new = [] if hit is None else [(hit["node"], hit["prim"], hit["face"]) if face else hit["node"]]
        if add:                                       # Ctrl o Mayús: añade, o quita si ya estaba
            new = [v for v in old if v not in new] + [v for v in new if v not in old]
        if new != old:
            self.select(*(([], new) if face else (new, [])))
        self.picked.emit(hit)

    # --- GL
    def initializeGL(self) -> None:
        self.r = self._fresh()
        if not self.r.init(self.context()):
            self.glFailed.emit(self.r.err or "OpenGL 3.3 no disponible")

    def _fresh(self) -> SceneRenderer:
        """Al pasar a otra ventana Qt estrena contexto: se vuelve a subir todo, con las mismas opciones."""
        r = SceneRenderer()
        r.opts, r.hidden = self.r.opts, self.r.hidden
        self._dirty = self._sel_dirty = True
        return r

    def _sync(self) -> None:
        """Lleva a la GPU lo pendiente (contexto activo)."""
        if self._dirty:
            self.r.set_scene(self.sc)
            self._dirty = False
        if self._sel_dirty:
            masks = [(n, k, self._group(n, k) == g) for n, k, g in self.faces if self._group(n, k) is not None]
            self.r.select(self.nodes, masks)
            self._sel_dirty = False

    def _panes(self, w: int, h: int) -> list:
        return [(self.layout3d.cams[i], r, self.pane_opts.get(i)) for i, r in self.layout3d.rects(w, h).items()]

    def paintGL(self) -> None:
        if not self.r.ok:
            return
        if self._fit:
            self._fit = False
            self.layout3d.fit(self.bbox(), self.width(), self.height())
        self._sync()
        k = self.devicePixelRatioF()
        w, h = round(self.width() * k), round(self.height() * k)
        self.r.draw(self._panes(w, h), w, h, self.defaultFramebufferObject())

    def release_gl(self) -> None:
        """Al cerrar la ventana del módulo."""
        if self.r.ok and self.context() is not None:
            self.makeCurrent()
            self.r.release()
            self.doneCurrent()
            self._dirty = self._sel_dirty = True

    def grab_image(self, scale: float = 2.0, pane: int | None = None) -> QImage:
        """Lo que se ve a `scale` veces su tamaño, o una sola vista (se vuelve a dibujar: no es una captura)."""
        if not self.r.ok:
            return QImage()
        w, h = round(self.width() * scale), round(self.height() * scale)
        panes = self._panes(w, h)
        if pane is not None:
            _x, _y, w, h = self.layout3d.rects(w, h).get(pane, (0, 0, w, h))
            panes = [(self.layout3d.cams[pane], (0, 0, w, h), self.pane_opts.get(pane))]
        self.makeCurrent()
        try:
            self._sync()
            return RG.render_to_image(lambda fbo: self.r.draw(panes, w, h, fbo), w, h)
        finally:
            self.doneCurrent()

    # --- ratón
    def mousePressEvent(self, e) -> None:
        if self._press:                               # otro botón a mitad de un arrastre
            return
        x, y, lay = e.position().x(), e.position().y(), self.layout3d
        split = lay.splitter(x, y, self.width(), self.height()) if e.button() == Qt.LeftButton else ""
        i = None if split else lay.at(x, y, self.width(), self.height())
        if i is not None:
            self.set_active(i)
        if split or i is not None:
            self._press = {"split": split, "pane": i, "x": x, "y": y, "at": (x, y), "button": e.button(),
                           "mods": e.modifiers(), "moved": bool(split)}

    def mouseMoveEvent(self, e) -> None:
        x, y, lay, p = e.position().x(), e.position().y(), self.layout3d, self._press
        if not p:
            s = lay.splitter(x, y, self.width(), self.height())
            self.setCursor({"x": Qt.SplitHCursor, "y": Qt.SplitVCursor, "xy": Qt.SizeAllCursor}.get(s, Qt.ArrowCursor))
            return
        if p["split"]:
            lay.drag(p["split"], x, y, self.width(), self.height())
            self.layoutChanged.emit()
            self.update()
            return
        if not p["moved"]:
            if abs(x - p["at"][0]) + abs(y - p["at"][1]) < DRAG:
                return
            p["moved"] = True
        cam = lay.cams[p["pane"]]
        pan = p["mods"] & Qt.ShiftModifier or (cam.ortho and p["button"] != Qt.RightButton)
        if pan:
            cam.pan(x - p["x"], y - p["y"], lay.rects(self.width(), self.height())[p["pane"]][3])
        else:
            cam.orbit(x - p["x"], y - p["y"])
        p["x"], p["y"] = x, y
        self.cameraChanged.emit(p["pane"])
        self.update()

    def mouseReleaseEvent(self, e) -> None:
        p = self._press
        if not p or e.button() != p["button"]:
            return
        self._press = None
        if not p["moved"] and p["button"] == Qt.LeftButton:
            self._click(*p["at"], bool(p["mods"] & (Qt.ControlModifier | Qt.ShiftModifier)))

    def mouseDoubleClickEvent(self, e) -> None:
        lay, x, y = self.layout3d, e.position().x(), e.position().y()
        if e.button() != Qt.LeftButton or lay.mode != "quad" or lay.splitter(x, y, self.width(), self.height()):
            return
        i = lay.at(x, y, self.width(), self.height())
        if i is not None:
            lay.toggle_big(i)
            self.layoutChanged.emit()
            self.update()

    def wheelEvent(self, e) -> None:
        lay, x, y = self.layout3d, e.position().x(), e.position().y()
        i = lay.at(x, y, self.width(), self.height())
        if i is None or not e.angleDelta().y():
            return
        a, b, w, h = lay.rects(self.width(), self.height())[i]
        lay.cams[i].zoom(0.88 ** (e.angleDelta().y() / 120), x - a, y - b, w, h)
        self.cameraChanged.emit(i)
        self.update()

    # --- guardar
    def state(self) -> dict:
        return self.layout3d.to_dict()

    def restore(self, d) -> None:
        self.layout3d, self._fit = ViewLayout.from_dict(d), False
        self.layoutChanged.emit()
        self.activeChanged.emit(self.layout3d.active)
        self.update()
