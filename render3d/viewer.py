"""Visor común de los módulos 3D (Qt): una escena de `render3d.scene` en «Solo 3D» o en «Cuatro vistas».

Un solo lienzo OpenGL pinta las cuatro (`views.ViewLayout` reparte; `pbr.SceneRenderer` pinta), así que comparten la
geometría y la sombra. No trae menús ni rótulos: la ventana de cada módulo pone los suyos con `layout.rects` y escucha
`activeChanged`, `layoutChanged`, `selectionChanged` y `picked`.

Ratón: izquierdo = elegir (Ctrl o Mayús añade o quita) y, arrastrando en la vista 3D, girar; en planta, alzado o perfil,
desplazar. Central o derecho = girar (en una vista plana, el central desplaza); con Mayús, siempre desplazar. Rueda = acercar hacia el cursor. El divisor se
arrastra; doble clic en una vista la amplía y otro la devuelve a las cuatro.

Con `cad` (FORMS, SCULPT y RENDER) se mueve como SolidWorks: `render3d.nav`, el único sitio donde se decide.

Herramientas (`set_tool`): `select`; `move`, `rotate` y `scale`, con el asa de `render3d.gizmo` (Ctrl suspende el imán; las
cifras escritas durante el arrastre o justo después, con Intro, ponen la medida exacta; Esc lo deja como estaba) y
`measure`, dos clics. Mover cambia la `matrix` en la propia escena y avisa con `transformed`: el módulo lo apunta en su
historial. El asa, las medidas y el cubo de orientación se pintan encima (`render3d.overlay`) y no salen en `grab_image`.
"""
from __future__ import annotations

import atexit
import math

import numpy as np
from PySide6.QtCore import QCoreApplication, QEvent, Qt, Signal
from PySide6.QtGui import QCursor, QImage, QPainter
from PySide6.QtOpenGLWidgets import QOpenGLWidget

from render3d import edges as ED
from render3d import gizmo as GZ
from render3d import gl as RG
from render3d import nav as NV
from render3d import overlay as OV
from render3d import scene as SC
from render3d import shots as SH
from render3d.camera import Camera
from render3d.pbr import SceneRenderer, grid_step
from render3d.pick import pick_scene
from render3d.views import VIEWS, ViewLayout

EMPTY = (np.full(3, -100.0), np.full(3, 100.0))       # sin nada en la escena se encuadran 20 cm
DRAG = 4                                              # px antes de que un clic pase a ser arrastre


def _tidy_exit() -> None:
    """Al salir, lo que quedó por borrar (`deleteLater`) se borra con la QApplication aún en pie. Un visor 3D que siguiera vivo
    después aborta el proceso: Qt guarda por hilo lo que usa `QPainter` sobre OpenGL y, para soltarlo con su contexto aún vivo,
    crea una superficie cuando ya no hay aplicación («QPixmap: Must construct a QGuiApplication…», 0xC0000409)."""
    if QCoreApplication.instance() is not None:
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


atexit.register(_tidy_exit)              # va al revés: antes que la salida de PySide6, ya importado, que destruye la aplicación


def between(a, b) -> dict | None:
    """Lo que hay entre dos caras planas: {"angle": los grados por donde se abren} o {"gap": lo que las separa, si son paralelas}."""
    if a is None or b is None:
        return None
    (p, n), (q, m) = ([np.array(x, float) for x in f] for f in (a, b))
    k = float(np.clip(n @ m / np.linalg.norm(n) / np.linalg.norm(m), -1, 1))
    if abs(k) > 1 - 1e-9:
        return {"gap": abs(float((q - p) @ n / np.linalg.norm(n)))}
    return {"angle": 180 - float(np.degrees(np.arccos(k)))}


class SceneViewer(QOpenGLWidget):
    selectionChanged = Signal(list, list)             # objetos, caras [(objeto, primitiva, nº de cara)]
    picked = Signal(object)                           # lo que devuelve `pick_scene`, o None
    activeChanged = Signal(int)
    layoutChanged = Signal()
    cameraChanged = Signal(int)
    glFailed = Signal(str)
    transformed = Signal(object)                      # lo que devuelve `gizmo.Drag.result`
    measured = Signal(object)                         # {"a", "b", "d" (vector), "mm"} o None
    typing = Signal(str)                              # la medida que se está escribiendo
    toolChanged = Signal(str)
    cad = False                                       # se mueve como SolidWorks (`render3d.nav`)
    left_turns = False                                # con `cad`, el izquierdo también gira donde no hace otra cosa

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
        self.tool = "select"                          # select | move | rotate | scale | measure
        self.nav = "" if self.cad else "orbit"
        self.env = ""                                 # el módulo, para leer sus atajos (`nav.install`)
        self.around_point: np.ndarray | None = None   # alrededor de qué se gira; None = el centro de la vista
        self.magnet, self.step, self.local = True, 0.0, False      # step 0 = el de la cuadrícula
        self.clear = (0, 0)                          # px por lado que el encuadre de la toma deja libres: lo que flota encima no lo tapa
        self.cube, self.cube_off = True, (0, 0)       # lo que se aparta el cubo de su esquina, si algo flota encima
        self.shot: dict | None = None                 # la toma que se encuadra (`render3d.shots`), en la vista 3D
        self.thirds = True
        self.points: list[np.ndarray] = []            # lo que se mide
        self._drag: GZ.Drag | None = None             # el arrastre en curso o el último, para escribir la medida
        self._live = False
        self._text = ""
        self._hidden: set = set()
        self._only: set | None = None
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
        if self._drag is not None and not self._live and any(SC.node(sc, i) is not n for i, n in zip(self._drag.ids, self._drag.nodes)):
            self._drag = None                         # otro documento (deshacer, abrir): esos objetos ya no son estos
            self._type("")
        self._hide()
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
        self._hidden = set(ids)
        self._hide()

    def isolate(self, ids=None) -> None:
        """Enseña solo esos objetos; con nada, vuelve a enseñar todo."""
        self._only = set(ids) if ids else None
        self._hide()

    @property
    def isolated(self) -> bool:
        return self._only is not None

    def _hide(self) -> None:
        self.r.hidden = self._hidden | (GZ.isolate(self.sc, self._only) if self._only and self.sc else set())
        self.update()

    # --- herramientas
    def set_tool(self, tool: str) -> None:
        if tool != self.tool and (tool in GZ.TOOLS or tool in ("select", "measure")):
            self._end_drag()
            self.tool, self.points, self.nav = tool, [], "" if self.cad else "orbit"
            self.toolChanged.emit(tool)
            self.update()

    def set_nav(self, nav: str) -> None:
        """Qué hace arrastrar con el botón izquierdo: «orbit», «pan», «zoom» o «» (con `cad`, nada: queda para elegir). La rueda y los otros botones, igual."""
        self.set_tool("select")
        self.nav = nav if nav in ("pan", "zoom") else "" if self.cad and not nav else "orbit"

    def upright(self) -> bool:
        """¿La vertical no se inclina al girar? Con la cámara de una foto delante, sí."""
        return self.shot is not None

    def straight(self):
        """Hacia dónde mira la cara elegida o, si no hay, la que está bajo el cursor (mundo); None si no hay ninguna."""
        if self.faces:
            nid, prim, k = self.faces[0]
            tri = np.nonzero(self._group(nid, prim) == k)[0]
        else:
            q = self.mapFromGlobal(QCursor.pos())
            hit = self.pick(q.x(), q.y()) if self.rect().contains(q) else None
            if hit is None:
                return None
            nid, prim, tri = hit["node"], hit["prim"], [hit["tri"]]
        pr, m = self.sc["meshes"][SC.node(self.sc, nid)["mesh"]]["prims"][prim], SC.world_matrices(self.sc)[nid]
        q = np.asarray(pr["pos"], float)[np.asarray(pr["tri"])[tri]] @ m[:3, :3].T
        n = np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]).sum(axis=0)
        return n / np.linalg.norm(n) if np.linalg.norm(n) > 1e-12 else None

    def _end_drag(self) -> None:
        if self._live:
            self._drag.cancel()
        self._drag, self._live, self._press = None, False, None
        self._type("")

    def _type(self, text: str) -> None:
        if text != self._text:
            self._text = text
            self.typing.emit(text)
            self.update()

    # qué se mueve, dónde va el asa y hacia dónde miran sus ejes (cada módulo puede decir otra cosa)
    def held(self) -> list[str]:
        return self.nodes

    def pivot(self):
        return GZ.pivot(self.sc, self.held())

    def basis(self) -> np.ndarray:
        return GZ.basis(self.sc, self.held(), self.local)

    def handles(self, i: int) -> list[dict]:
        """El asa en una vista (px de esa vista)."""
        if self.tool not in GZ.TOOLS or not self.sc or not self.held():
            return []
        at = self.pivot()
        if at is None:
            return []
        _x, _y, w, h = self.layout3d.rects(self.width(), self.height())[i]
        return GZ.handles(self.layout3d.cams[i], w, h, at, self.basis(), self.tool)

    def _grab(self, i: int, x: float, y: float) -> bool:
        a, b, w, h = self.layout3d.rects(self.width(), self.height())[i]
        got = GZ.hit(self.handles(i), x - a, y - b)
        if not got:
            return False
        cam = self.layout3d.cams[i]
        step = self.step or grid_step(GZ.mm_per_px(cam, h, self.pivot()))
        self._drag = GZ.Drag(self.sc, self.held(), self.tool, got, cam, w, h, x - a, y - b, self.basis(), step, self.pivot())
        self._live = True
        self._type("")
        return True

    def type_amount(self, text: str) -> bool:
        """Pone la medida exacta al arrastre en curso o al último. False si no se entiende o no hay ninguno."""
        d = self._drag
        if d is None or not d.typed(text):
            return False
        self._live, self._press = False, None
        self._type("")
        self.transformed.emit({**d.result(), "again": not d.live_first})
        d.live_first = False
        self.update()
        return True

    def keyPressEvent(self, e) -> None:
        d, t = self._drag, e.text()
        if d is not None and e.key() == Qt.Key_Escape and (self._live or self._text):
            if self._live:
                self._end_drag()
            self._type("")
        elif d is not None and self._text and e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.type_amount(self._text)
        elif d is not None and self._text and e.key() == Qt.Key_Backspace:
            self._type(self._text[:-1])
        elif d is not None and t and (t in "0123456789,.-" or self._text and t == "%" or d.tool == "scale" and t in "xX") \
                and not e.modifiers() & (Qt.ControlModifier | Qt.AltModifier):
            self._type(self._text + t)
        elif self.tool == "measure" and e.key() == Qt.Key_Escape and self.points:
            self.points = []
            self.measured.emit(None)
            self.update()
        else:
            super().keyPressEvent(e)

    def _measure(self, x: float, y: float) -> None:
        h = self.pick(x, y)
        if h is None:
            return
        i = self.layout3d.at(x, y, self.width(), self.height())
        a, b, w, hh = self.layout3d.rects(self.width(), self.height())[i]
        v = GZ.nearest_vertex(self.sc, h, self.layout3d.cams[i], w, hh, x - a, y - b)
        go_on = len(self.points) == 1
        self.points = (self.points if go_on else []) + [h["point"] if v is None else v]
        self._flats = (self._flats if go_on else []) + [self.flat_of(h)]
        if go_on:
            d = self.points[1] - self.points[0]
            self.measured.emit({"a": self.points[0].tolist(), "b": self.points[1].tolist(), "d": d.tolist(), "mm": float(np.linalg.norm(d)), "faces": between(*self._flats)})
        self.update()

    def flat_of(self, hit: dict):
        """(un punto, hacia dónde mira) de la cara plana tocada, si quien lleva el lienzo sabe que lo es."""
        return None

    def bbox(self):
        return (SC.bbox(self.sc) if self.sc else None) or EMPTY

    # --- vistas
    def fit(self, only: int | None = None) -> None:
        """Encuadra todas las vistas o una. Antes de enseñarse no hay tamaño: se hace al primer dibujo."""
        self._fit = not self.isVisible()
        self.around_point = None
        self._fit_views(only)
        self.update()

    def _fit_views(self, only: int | None = None) -> None:
        self.layout3d.fit(self.bbox(), self.width(), self.height(), only)
        m = self.layout3d.main
        if self.shot and only in (None, m):           # que quepa en el marco, no en toda la vista
            cam, (w, h) = self.layout3d.cams[m], self._rect(m)[2:]
            fw, fh = SH.frame_rect(w, h, self.shot["size"], clear=self.clear)[2:]
            cam.fov = SH.fov(self.shot["focal"], self.shot["size"])
            cam.fit(self.bbox(), fw / fh)

    def _rect(self, i: int) -> tuple:
        """El hueco de una vista; si ahora no se ve, el lienzo entero."""
        return self.layout3d.rects(self.width(), self.height()).get(i, (0, 0, self.width(), self.height()))

    # --- encuadrar una toma
    def set_shot(self, shot: dict | None) -> None:
        """Mira por la cámara de una toma, con su marco; None = vuelve a la vista libre."""
        self.shot = shot
        cam = self.layout3d.cams[self.layout3d.main]
        if shot:
            cam.restore(shot["view"])
            self._fit = False
        elif not cam.ortho:
            half = cam.half                           # lo que se mira no salta
            cam.fov = Camera().fov
            cam.dist = half / math.tan(math.radians(cam.fov) / 2)
        self.update()

    def _frame(self) -> None:
        cam = self.layout3d.cams[self.layout3d.main]
        if self.shot and not cam.ortho:
            cam.fov = SH.view_fov(self.shot, *self._rect(self.layout3d.main)[2:], self.clear)

    def shot_view(self) -> dict:
        """La cámara de ahora como `view` de la toma: el módulo la guarda cuando llega `cameraChanged`."""
        s = self.layout3d.cams[self.layout3d.main].state()
        return {**s, "fov": SH.fov(self.shot["focal"], self.shot["size"])} if self.shot and not s["ortho"] else s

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
        if list(nodes) != self.nodes and not self._live:
            self._drag = None
            self._type("")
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
        RG.before_gone(self.context(), self.r)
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
            self._fit_views()
        self._frame()
        self._sync()
        k = self.devicePixelRatioF()
        w, h = round(self.width() * k), round(self.height() * k)
        self.r.draw(self._panes(w, h), w, h, self.defaultFramebufferObject())
        p = QPainter(self)
        try:
            self.paint_under(p)
            OV.paint(p, self)
            self.paint_over(p)
        finally:
            p.end()

    def paint_under(self, p: QPainter) -> None:
        """Para el módulo: encima de la escena y debajo de las asas."""

    def paint_over(self, p: QPainter) -> None:
        """Para el módulo: encima de todo."""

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
            if e.button() == Qt.LeftButton and self._cube_click(i, x, y):
                return
            if e.button() == Qt.LeftButton and self._grab(i, x, y):
                self._press = {"split": "", "pane": i, "x": x, "y": y, "at": (x, y), "button": e.button(), "mods": e.modifiers(),
                               "moved": True, "gizmo": True}
                return
        if split or i is not None:
            self._press = {"split": split, "pane": i, "x": x, "y": y, "at": (x, y), "button": e.button(), "hand": self.cad and NV.by_hand(e),
                           "mods": e.modifiers(), "moved": bool(split)}

    def _cube_click(self, i: int, x: float, y: float) -> bool:
        a, b, w, h = self.layout3d.rects(self.width(), self.height())[i]
        cam = self.layout3d.cams[i]
        got = OV.cube_hit(cam, w, h, x - a + self.cube_off[0], y - b - self.cube_off[1]) if self.cube and not cam.ortho else None
        if got:                                       # se mira desde ese lado, sin salir del 3D
            _t, cam.yaw, cam.pitch, _o = VIEWS[got]
            cam.roll = 0.0
            self.cameraChanged.emit(i)
            self.update()
        return bool(got)

    def mouseMoveEvent(self, e) -> None:
        x, y, lay, p = e.position().x(), e.position().y(), self.layout3d, self._press
        if not p:
            s = lay.splitter(x, y, self.width(), self.height())
            self.setCursor({"x": Qt.SplitHCursor, "y": Qt.SplitVCursor, "xy": Qt.SizeAllCursor}.get(s, Qt.ArrowCursor))
            return
        if p.get("gizmo"):
            a, b, _w, _h = lay.rects(self.width(), self.height())[p["pane"]]
            self._drag.to(x - a, y - b, self.magnet and not e.modifiers() & Qt.ControlModifier)
            self.update()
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
        if self.cad:
            if NV.drag(self, p, x, y, e.modifiers()):
                self.cameraChanged.emit(p["pane"])
                self.update()
            p["x"], p["y"] = x, y
            return
        cam = lay.cams[p["pane"]]
        nav = self.nav if p["button"] == Qt.LeftButton else ""
        pan = nav == "pan" or p["mods"] & Qt.ShiftModifier or (cam.ortho and p["button"] != Qt.RightButton)
        if nav == "zoom":
            cam.zoom(1.01 ** (y - p["y"]))
        elif pan:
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
        if p.get("gizmo"):
            self._live = False
            if self._drag.changed:
                self._drag.live_first = False
                self.transformed.emit({**self._drag.result(), "again": False})
            self.update()
        elif not p["moved"] and p["button"] == Qt.LeftButton and self.tool == "measure":
            self._measure(*p["at"])
        elif not p["moved"] and p["button"] == Qt.LeftButton:
            self._click(*p["at"], bool(p["mods"] & (Qt.ControlModifier | Qt.ShiftModifier)))
        elif self.cad and not p["moved"] and p["button"] == Qt.MiddleButton:
            NV.touch_point(self, *p["at"])

    def mouseDoubleClickEvent(self, e) -> None:
        lay, x, y = self.layout3d, e.position().x(), e.position().y()
        if self.cad and e.button() == Qt.MiddleButton:                 # encajar
            i = lay.at(x, y, self.width(), self.height())
            if i is not None:
                self.set_active(i)
                self.fit(i)
                self.cameraChanged.emit(i)
            return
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
        lay.cams[i].zoom(NV.wheel(self, e), x - a, y - b, w, h)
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
