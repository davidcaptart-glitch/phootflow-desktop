"""SIGNAGE STUDIO · Página «Mover sobre el vehículo» (lámina aprobada SignageProduccion, 2): el 3D y la lámina, a la vez.

Lo que se arrastra en un lienzo se mueve en el otro, porque los dos enseñan la **misma** lámina: mover en el 3D cambia los mm del elemento en
su cara, y al soltar se guarda. El 3D no guarda nada suyo. Debajo, las medidas de lo elegido, en qué caras está y lo que cruza una junta o
pisa donde no se imprime (`signage.placing`). Deshacer y rehacer (Ctrl+Z, Ctrl+Y) valen para las láminas mientras se está en esta página."""
from __future__ import annotations

import copy

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QComboBox, QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

import graphics_engine as G
import theme as T
import workspaces.view_kit as VK
from signage import look_page as LP
from signage import mesh3d as M3
from signage import model as SM
from signage import page_kit as PK
from signage import placing as PL
from signage import sheet as SH
from signage import stage3d as S3

HANDLE = 9
CORNERS = ((0, 0), (1, 0), (1, 1), (0, 1))
LOCKED = "Esta propuesta está aprobada: haz una copia para cambiarla."


def listed(xs: list[str]) -> str:
    xs = list(dict.fromkeys(xs))
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " y " + xs[-1]


def draw_frame(p: QPainter, pts: list[QPointF], corners: list[QPointF], label: str = "", width: int = 0) -> None:
    """El marco de lo elegido, sus cuatro esquinas y su etiqueta."""
    c = QColor(PK.color())
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(255, 255, 255, 150), 3.5))
    p.drawPolygon(QPolygonF(pts))
    p.setPen(QPen(c, 1.8))
    p.drawPolygon(QPolygonF(pts))
    p.setBrush(QColor("white"))
    for q in corners:
        p.drawRect(QRectF(q.x() - HANDLE / 2, q.y() - HANDLE / 2, HANDLE, HANDLE))
    if label:
        f = QFont("Segoe UI")
        f.setPixelSize(12)
        f.setBold(True)
        w = QFontMetricsF(f).horizontalAdvance(label) + 16
        box = QPolygonF(pts).boundingRect()
        x = max(4.0, min(box.center().x() - w / 2, width - w - 4))
        r = QRectF(x, max(4.0, box.top() - 32), w, 22)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(14, 18, 28, 235))
        p.drawRoundedRect(r, 6, 6)
        p.setPen(QColor("white"))
        p.setFont(f)
        p.drawText(r, Qt.AlignCenter, label)


class _Drag:
    """Un arrastre en mm de la lámina: mover, o escalar desde una esquina."""

    def __init__(self, page, x: float, y: float, corner: int | None):
        self.page, self.x, self.y, self.corner = page, x, y, corner
        self.before = copy.deepcopy(page.d)
        self.start = copy.deepcopy(page.el)
        self.box = PL.ink(self.start)
        self.moved = False

    def to(self, x: float, y: float) -> None:
        el, dx, dy = self.page.el, x - self.x, y - self.y
        el.update(copy.deepcopy(self.start))
        if self.corner is None:
            el["x"], el["y"] = el["x"] + dx, el["y"] + dy
        else:
            cx, cy = CORNERS[self.corner]
            b, fx, fy = self.box, 1 - cx, 1 - cy
            w, h = b[2] - b[0], b[3] - b[1]
            k = max((w + dx * (1 if cx else -1)) / max(w, 1e-6), (h + dy * (1 if cy else -1)) / max(h, 1e-6))
            PL.scale(el, k, (fx, fy))
        self.moved = True
        self.page.live()


class SheetCanvas(QWidget):
    """La cara en plano, con la plantilla del vehículo encima."""

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.img = None
        self.drag: _Drag | None = None
        self.setMinimumHeight(240)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)

    def geom(self) -> tuple[float, float, float]:
        d = self.page.d
        k = min((self.width() - 32) / d["w"], (self.height() - 32) / d["h"])
        return k, (self.width() - d["w"] * k) / 2, (self.height() - d["h"] * k) / 2

    def mm(self, pos) -> tuple[float, float]:
        k, x0, y0 = self.geom()
        return (pos.x() - x0) / k, (pos.y() - y0) / k

    def px(self, x: float, y: float) -> QPointF:
        k, x0, y0 = self.geom()
        return QPointF(x0 + x * k, y0 + y * k)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 10, 10)
        p.fillPath(path, QColor(T.SURFACE_3))
        if self.page.d is None:
            return
        k, x0, y0 = self.geom()
        r = self.devicePixelRatioF()
        img = SH.render_face(self.page.d, self.page.car_v, self.page.face, k * r, guides=True, cache=self.page.v.gcache)
        p.drawImage(QRectF(x0, y0, self.page.d["w"] * k, self.page.d["h"] * k), img)
        if self.page.el is not None:
            b = PL.ink(self.page.el)
            pts = [self.px(*q) for q in ((b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3]))]
            draw_frame(p, pts, pts if self.page.editable else [])

    def corner(self, pos) -> int | None:
        if self.page.el is None or not self.page.editable:
            return None
        b = PL.ink(self.page.el)
        return next((i for i, (cx, cy) in enumerate(CORNERS)
                     if (self.px(b[0] + (b[2] - b[0]) * cx, b[1] + (b[3] - b[1]) * cy) - QPointF(pos)).manhattanLength() < 14), None)

    def mousePressEvent(self, e) -> None:
        if self.page.d is None or e.button() != Qt.LeftButton:
            return
        self.setFocus()
        self.drag = self.page.grab(*self.mm(e.position()), self.corner(e.position()))

    def mouseMoveEvent(self, e) -> None:
        if self.page.d is None:
            return
        if self.drag is not None:
            self.drag.to(*self.mm(e.position()))
            return
        c = self.corner(e.position())
        self.setCursor({0: Qt.SizeFDiagCursor, 2: Qt.SizeFDiagCursor, 1: Qt.SizeBDiagCursor, 3: Qt.SizeBDiagCursor}.get(
            c, Qt.SizeAllCursor if PL.at(self.page.d, *self.mm(e.position())) else Qt.ArrowCursor))

    def mouseReleaseEvent(self, _e) -> None:
        self.page.drop(self.drag)
        self.drag = None

    def keyPressEvent(self, e) -> None:
        if not self.page.nudge(e):
            super().keyPressEvent(e)


class MoveView(S3.CarView):
    """El 3D: arrastrar el elemento lo mueve por la chapa; fuera de él, gira el vehículo."""
    changedFace = Signal(str)

    def __init__(self, page, parent):
        super().__init__(parent)
        self.page = page
        self.drag: _Drag | None = None
        self.maps: dict = {}

    def show_car(self, car, scene=None) -> None:
        if car is not self.car:
            self.maps = {}
        super().show_car(car, scene)

    # de la lámina a la pantalla y al revés
    def _origin(self, face: str) -> tuple[float, float]:
        u0, _v0, _u1, v1 = SH._box(self.car.vehicle, face)
        return u0, v1

    def to_px(self, x: float, y: float) -> QPointF:
        import numpy as np
        f = self.page.face
        if f not in self.maps:
            self.maps[f] = S3.FaceMap(self.car, f)
        u0, v1 = self._origin(f)
        q = self.maps[f].world(u0 + x, v1 - y)
        w, h = max(1, self.width()), max(1, self.height())
        pr, vw = self.cam.matrices(w / h)
        c = pr @ vw @ np.append(q, 1.0)
        c = c[:3] / max(c[3], 1e-6)
        return QPointF((c[0] + 1) / 2 * w, (1 - c[1]) / 2 * h)

    def mm(self, pos) -> tuple[str, float, float] | None:
        got = self.face_at(pos.x(), pos.y())
        if got is None:
            return None
        u0, v1 = self._origin(got[0])
        return got[0], got[1] - u0, v1 - got[2]

    def _faces_me(self) -> bool:
        """¿Se ve de frente la cara en la que está lo elegido? Si está al otro lado, no se dibuja su marco."""
        import numpy as np
        n = {"left": (1, 0, 0), "right": (-1, 0, 0), "front": (0, 0, 1), "rear": (0, 0, -1), "top": (0, 1, 0)}[self.page.face]
        return float(np.dot(self.cam.eye() - self.cam.target, n)) > 0

    def frame(self) -> tuple[list[QPointF], list[QPointF]]:
        b, pts = PL.ink(self.page.el), []
        cs = [(b[0] + (b[2] - b[0]) * cx, b[1] + (b[3] - b[1]) * cy) for cx, cy in CORNERS]
        for (ax, ay), (bx, by) in zip(cs, cs[1:] + cs[:1]):
            pts += [self.to_px(ax + (bx - ax) * t / 6, ay + (by - ay) * t / 6) for t in range(6)]
        return pts, [pts[i] for i in (0, 6, 12, 18)]

    def paint_over(self, p) -> None:
        if self.page.el is None or self.car is None or not self._faces_me():
            return
        pts, cs = self.frame()
        m = PL.measures(self.page.el, self.page.d, self.page.face)[0]
        where = f"{PL.name(self.page.el)} · a {float(m[1].split()[0]) / 1000:.2f} m ".replace(".", ",") + \
            {"Desde el morro": "del morro", "Desde la izquierda": "de la izquierda"}[m[0]]
        draw_frame(p, pts, cs if self.page.editable else [], where, self.width())

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.LeftButton and self.car is not None and self.page.d is not None:
            c = None
            if self.page.el is not None and self.page.editable and self._faces_me():
                c = next((i for i, q in enumerate(self.frame()[1]) if (q - e.position()).manhattanLength() < 14), None)
            got = self.mm(e.position())
            if got and c is None and got[0] != self.page.face and self.page.has(got[0]) and self.page.peek(*got):
                self.page.set_face(got[0], turn=False)
            if got and got[0] == self.page.face:
                self.drag = self.page.grab(got[1], got[2], c)
                if self.drag is not None:
                    return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e) -> None:
        if self.drag is not None:
            got = self.mm(e.position())
            if got and got[0] == self.page.face:                 # si se sale de su cara, se queda donde estaba
                self.drag.to(got[1], got[2])
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e) -> None:
        if self.drag is not None:
            self.page.drop(self.drag)
            self.drag = None
            return
        super().mouseReleaseEvent(e)

    def keyPressEvent(self, e) -> None:
        if not self.page.nudge(e):
            super().keyPressEvent(e)


class MovePage(PK.WorkPage):
    def __init__(self, view):
        super().__init__(view, "Mover sobre el vehículo", "Lo que mueves en un sitio se mueve en el otro", need="sheet")
        self.b_undo = self.ghost("Deshacer", "undo", "Deshacer lo último que se ha movido (Ctrl+Z)")
        self.b_undo.clicked.connect(lambda: self.v.undo())
        self.b_graphics = self.ghost("Abrir en GRAPHICS", tip="Esta cara, para cambiar textos, colores o añadir algo")
        self.b_graphics.clicked.connect(lambda: self.v.open_face(self.face))
        self.b_graphics.setVisible(hasattr(view.host, "borrow_view") or hasattr(view.host, "open_in"))
        self.face, self.vid, self.d, self.el = "left", "", None, None
        self.sheets: dict[str, dict] = {}
        self.car = None
        self.view: MoveView | None = None
        self.past: list = []                 # [(propuesta, {cara: lámina de antes}, {cara: la de después})]
        self.future: list = []
        self.other: dict = {}
        self.key_t = QTimer(self, singleShot=True, interval=700, timeout=self._keys_done)
        self.key_d: _Drag | None = None
        b = QVBoxLayout(self.body)
        b.setContentsMargins(0, 0, 0, 0)
        b.setSpacing(12)
        two = QHBoxLayout()
        two.setSpacing(22)
        left, right = QVBoxLayout(), QVBoxLayout()
        for c in (left, right):
            c.setSpacing(8)
            two.addLayout(c, 1)
        left.addWidget(PK.cap("Sobre el vehículo"))
        self.stage = QWidget()
        self.stage.setMinimumHeight(240)
        self.stage_lay = QVBoxLayout(self.stage)
        self.stage_lay.setContentsMargins(0, 0, 0, 0)
        self.wait = VK.note("Preparando el vehículo…", "empty")
        self.wait.setAlignment(Qt.AlignCenter)
        self.stage_lay.addWidget(self.wait)
        left.addWidget(self.stage, 1)
        head = QHBoxLayout()
        head.addWidget(PK.cap("En la lámina, a tamaño real"), 1)
        self.faces = QComboBox()
        self.faces.setToolTip("El lado que se está mirando")
        self.faces.activated.connect(lambda _i: self.set_face(self.faces.currentData()))
        left.itemAt(0).widget().setFixedHeight(34)          # como la lista de lados: los dos dibujos, a la misma altura
        self.faces.setFixedHeight(34)
        self.faces.setMinimumWidth(160)
        head.addWidget(self.faces)
        right.addLayout(head)
        self.canvas = SheetCanvas(self)
        right.addWidget(self.canvas, 1)
        b.addLayout(two, 1)
        cards = QHBoxLayout()
        cards.setSpacing(16)
        self.c_meas, self.c_in = VK.Card("Medidas"), VK.Card("Está en")
        self.meas_title = self.c_meas.findChild(type(PK.cap("")), "cardTitle")
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(24)
        self.grid.setVerticalSpacing(6)
        self.c_meas.lay.addLayout(self.grid)
        self.c_meas.lay.addStretch(1)
        self.in_lay = QVBoxLayout()
        self.in_lay.setSpacing(6)
        self.c_in.lay.addLayout(self.in_lay)
        cards.addWidget(self.c_meas, 7)
        cards.addWidget(self.c_in, 3)
        b.addLayout(cards)
        self.notes = QVBoxLayout()
        self.notes.setSpacing(10)
        b.addLayout(self.notes)
        b.addWidget(VK.note("La lámina manda. El 3D solo la enseña: nada para imprimir o cortar sale de él.", "muted"))
        self.said: list[PK.Notice] = []
        view.cars.ready.connect(self._ready)

    # --- al día
    @property
    def car_v(self) -> dict:
        return self.v._project_vehicle()

    @property
    def editable(self) -> bool:
        return bool(self.var) and not SM.is_locked(self.var)

    def has(self, face: str) -> bool:
        return self.sheets.get(face) is not None

    def fill_page(self) -> None:
        var, v = self.var, self.car_v
        keep = self.el["id"] if self.el is not None and self.vid == var["id"] else None
        self.vid = var["id"]
        self.sheets = {f: SH.load_face(self.v.cfg, self.doc["id"], var["id"], f) for f in SH.faces_of(v)}
        if not self.has(self.face):
            self.face = next((f for f in self.sheets if self.has(f)), "left")
        self.d = self.sheets.get(self.face)
        self.faces.clear()
        for f in sorted(self.sheets, key=list(S3.SIDES).index):
            if self.has(f):
                self.faces.addItem(S3.SIDES[f], f)
        self.faces.setCurrentIndex(self.faces.findData(self.face))
        es = PL.movable(self.d) if self.d else []
        self.el = next((e for e in es if e["id"] == keep), None) or next((e for e in es if PL.matters(e, self.d)), None)
        self._facts()
        if self.view is None:
            self.wait.setText("Preparando el vehículo…")
        self.v.cars.want(self.vid)

    def _ready(self, vid: str, car, err: str) -> None:
        if vid != self.vid or not self.isVisibleTo(self.v):
            return
        self.car = car
        if car is None:
            self.wait.setText(f"No se ha podido preparar el vehículo: {err}")
            return
        if self.view is None:
            self.view = MoveView(self, self.stage)
            self.view.view_key = self._side()
            self.view.glFailed.connect(lambda _w: (self.view.hide(), self.wait.setText(LP.NO_GL), self.wait.show()))
            self.stage_lay.addWidget(self.view)
        self.wait.hide()
        self.view.show()
        self.view.show_car(car)

    def _side(self) -> str:
        return self.face

    def set_face(self, face: str, turn: bool = True) -> None:
        if not self.has(face):
            return
        self.face, self.d = face, self.sheets[face]
        self.faces.setCurrentIndex(self.faces.findData(face))
        was = self.el
        self.el = PL.twin(was, self.d) if was is not None else None
        if self.el is None:
            self.el = next((e for e in PL.movable(self.d) if PL.matters(e, self.d)), None)
        if turn and self.view is not None:
            self.view.look(self._side())
        self._facts()

    def peek(self, face: str, x: float, y: float) -> bool:
        return PL.at(self.sheets[face], x, y) is not None

    # --- medidas y avisos
    def _facts(self) -> None:
        self.canvas.update()
        if self.view is not None:
            self.view.update()
        self._measures()
        self._where()
        self._warnings()
        self.b_undo.setEnabled(bool(self.past))
        self.v._refresh_actions()

    def _measures(self) -> None:
        VK.clear_layout(self.grid)
        self.meas_title.setText(("Medidas de " + PL.name(self.el) if self.el else "Medidas").upper())
        if self.el is None:
            self.grid.addWidget(VK.note("Pulsa un elemento para moverlo.", "muted"), 0, 0)
            return
        for i, (k, val) in enumerate(PL.measures(self.el, self.d, self.face)):
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 2, 0, 2)
            h.addWidget(PK.text(k, T.TEXT_SOFT, wrap=False), 1)
            h.addWidget(PK.text(val, T.TEXT_STRONG, 13, True, wrap=False))
            self.grid.addWidget(row, i // 2, i % 2)

    def _where(self) -> None:
        VK.clear_layout(self.in_lay)
        self.other = {}
        if self.el is None:
            return
        for f in ("left", "right", "rear", "front"):
            if not self.has(f) or f == "front" and PL.twin(self.el, self.sheets[f]) is None:
                continue
            side = {self.face, f} == {"left", "right"} and self.el.get("type") == "text"
            c = PK.check(S3.SIDES[f] + (", sin invertir las letras" if side else ""), PL.twin(self.el, self.sheets[f]) is not None)
            c.setEnabled(self.editable and f != self.face)
            c.toggled.connect(lambda on, f=f: self.put(f, on))
            self.in_lay.addWidget(c)
            self.other[f] = c

    def problems(self) -> dict[str, dict]:
        """{cara: {"cross": [(elemento, junta)], "hits": [...]}} de las que tienen rótulo."""
        return {f: {"cross": PL.crosses(d, self.car_v, f), "hits": PL.hits(d, self.car_v, f)}
                for f, d in self.sheets.items() if d is not None and any(PL.matters(e, d) for e in SH.art_elements(d))}

    def _warnings(self) -> None:
        VK.clear_layout(self.notes)
        self.said, clean = [], []
        for f, p in sorted(self.problems().items(), key=lambda x: x[0] != self.face):
            side = S3.SIDES[f]
            where = f"En el {side.lower()}" if side.startswith("Lado") else f"En {'el' if f in ('front', 'top') else 'la'} {side.lower()}"
            if p["cross"]:
                es = [PL.said(e) for e, _g in p["cross"]]
                tel = next((e for e, _g in p["cross"] if "tel" in PL.name(e).lower()), p["cross"][0][0])
                who = "el teléfono" if "tel" in PL.name(tel).lower() else f"«{PL.said(tel)}»"
                rest = [f"«{x}»" for x in dict.fromkeys(es) if x != PL.said(tel)]
                g = next(g for e, g in p["cross"] if e is tel)
                more = ("Al abrir la puerta se corta por la mitad." if g["opens"] else "La junta se verá en mitad de las letras.") + \
                    (f" Pasa también con {listed(rest)}." if rest else "")
                self._say("warn", f"{where}, {who} cruza {g['name']}", more,
                          [("Ver", lambda f=f, e=tel: self.show_el(f, e))] + ([("Apartarlos de la junta" if rest else "Apartarlo de la junta",
                                                                                lambda f=f: self.apart(f))] if self.editable else []))
            if p["hits"]:
                h = p["hits"][0]
                rest = [f"«{PL.said(x['el'])}» pisa {x['what']}" for x in p["hits"][1:3]]
                self._say("warn", f"{where}, «{PL.said(h['el'])}» pisa {h['what']}",
                          ("Ahí no se ve entero." if h["zone"] == "obstacle" else
                           f"{max(h['dm2'], 0.1):.1f} dm² caen donde no se imprime.".replace(".", ",", 1))
                          + (f" También {listed(rest)}." if rest else ""),
                          [("Ver", lambda f=f, e=h["el"]: self.show_el(f, e))])
            if not p["cross"] and not p["hits"]:
                clean.append(side)
        if clean:
            self._say("ok", f"{listed(clean)}: ningún texto cruza una junta ni pisa un cristal")
        if not self.editable:
            self._say("info", LOCKED)

    def _say(self, *a) -> None:
        n = PK.Notice(*a)
        self.said.append(n)
        self.notes.addWidget(n)

    def show_el(self, face: str, e: dict) -> None:
        self.set_face(face)
        self.el = next((x for x in self.d["elements"] if x["id"] == e["id"]), self.el)
        self._facts()

    # --- mover
    def grab(self, x: float, y: float, corner: int | None = None) -> _Drag | None:
        self._keys_done()
        if corner is None:
            hit = PL.at(self.d, x, y)
            if hit is None:
                return None
            if self.el is None or hit["id"] != self.el["id"]:
                self.el = hit
                self._facts()
        return _Drag(self, x, y, corner) if self.editable else None

    def live(self) -> None:
        """Mientras se arrastra: los dos lienzos y las medidas; los avisos, al soltar."""
        self.canvas.update()
        self._measures()
        if self.view is not None and self.car is not None and self.view.r.ok:
            S3.repaint(self.car, self.face, self.d, M3.body_color(self.sheets, self.var), self.v.gcache)
            self.view.set_scene(self.car.scene, refit=False)

    def drop(self, drag: _Drag | None) -> None:
        if drag is None or not drag.moved:
            return
        self._commit({self.face: drag.before})

    def _commit(self, before: dict) -> None:
        """Guarda las caras cambiadas; `before` = cómo estaban."""
        self.past.append((self.vid, before, {f: copy.deepcopy(self.sheets[f]) for f in before}))
        del self.past[:-60]
        self.future.clear()
        self._save(before)

    def _save(self, faces) -> None:
        for f in faces:
            G.sync_page(self.sheets[f])
            SH.save_face(self.v.cfg, self.doc["id"], self.vid, self.sheets[f])
        self._facts()
        self.v.saved_lbl.setText("Lámina guardada")
        self.v.cars.want(self.vid)

    def _go_back(self, a: list, b: list, i: int) -> bool:
        self._keys_done()
        while a and a[-1][0] != self.vid:                       # de otra propuesta: ya no toca aquí
            a.pop()
        if not a or not self.editable:
            return False
        step = a.pop()
        b.append(step)
        for f, d in step[i].items():
            self.sheets[f] = copy.deepcopy(d)
        keep = self.el["id"] if self.el else ""
        if self.face not in step[i]:
            self.face = next(iter(step[i]))
            self.faces.setCurrentIndex(self.faces.findData(self.face))
            if self.view is not None:
                self.view.look(self._side())
        self.d = self.sheets[self.face]
        self.el = next((e for e in PL.movable(self.d) if e["id"] == keep), None)
        self._save(step[i])
        return True

    def undo(self) -> bool:
        return self._go_back(self.past, self.future, 1)

    def redo(self) -> bool:
        return self._go_back(self.future, self.past, 2)

    def nudge(self, e) -> bool:
        """Las flechas: 1 mm; con Mayús, 10. Varias seguidas son un solo paso de deshacer."""
        m = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0), Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1)}.get(e.key())
        if m is None or self.el is None or not self.editable:
            return False
        k = 10 if e.modifiers() & Qt.ShiftModifier else 1
        if self.key_d is None:
            self.key_d = _Drag(self, 0, 0, None)
            self.key_at = [0, 0]
        self.key_at = [self.key_at[0] + m[0] * k, self.key_at[1] + m[1] * k]
        self.key_d.to(*self.key_at)
        self.key_t.start()
        return True

    def _keys_done(self) -> None:
        self.key_t.stop()
        d, self.key_d = self.key_d, None
        self.drop(d)

    # --- otras caras y juntas
    def put(self, face: str, on: bool) -> None:
        if self.el is None or not self.editable or face == self.face:
            return
        before = {face: copy.deepcopy(self.sheets[face])}
        if on:
            PL.copy_to(self.el, self.d, self.face, self.sheets[face], face)
        elif not PL.take_off(self.el, self.sheets[face]):
            return
        QTimer.singleShot(0, lambda: self._commit(before)) if self.v.ask else self._commit(before)

    def apart(self, face: str) -> list[str]:
        self.set_face(face)
        before = {face: copy.deepcopy(self.d)}
        left = PL.apart(self.d, self.car_v, face)
        if self.d["elements"] != before[face]["elements"]:
            self._commit(before)
        if left:
            self.v._warn(f"No hay sitio para apartar {listed([f'«{x}»' for x in left])} con ese tamaño: hazlo más pequeño o muévelo a mano.")
        return left

    def hideEvent(self, e) -> None:
        self._keys_done()
        super().hideEvent(e)

    def release(self) -> None:
        if self.view is not None:
            self.view.release_gl()
