"""Páginas «Vista previa» y «Láser» de ENGRAVING STUDIO (Qt; lámina aprobada EngravingLaser, pantallas 1 a 4, D-341).

Lógica en `engraving.toolpath` (recorrido y avisos), `engraving.preview` (cómo se ve) y `engraving.gcode` (el archivo y su
comprobación). `Bench` calcula el recorrido una vez, en un hilo, para las dos páginas; solo vale lo último pedido.

- Vista previa: Resultado, Recorrido (se ve pasar el láser) y Solo el diseño; orden, tiempo calculado y un trozo de cerca.
- Láser: Revisión (lo que avisa y lo que lo impide) y Archivo (los datos de la máquina, escritos a mano y vacíos al empezar,
  dónde va la pieza y guardar).

**Aquí solo se guarda un archivo**: no hay conexión con ninguna máquina ni nada se pone en marcha."""
from __future__ import annotations

import copy
import json
import os
import time

import numpy as np
from PySide6.QtCore import QObject, QPointF, QRectF, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QMessageBox, QPlainTextEdit, QPushButton, QStackedWidget, QVBoxLayout, QWidget)

import icons as I
import theme
import workspaces.view_kit as VK
from engraving import design_stage as EDS
from engraving import gcode as GC
from engraving import machine as MC
from engraving import materials as MT
from engraving import model as EM
from engraving import preview as PV
from engraving import products as PR
from engraving import toolpath as TP
from engraving.image_page import to_qimage
from engraving.material_page import _set, _spin, _val
from textos import claro, coma

TITLE = "ENGRAVING STUDIO"
SPEEDS = (20, 60, 200, 1)
ZOOM_MM = (12.0, 7.0)
ZOOM_PX = 14                    # por mm
KIND_ICON = {"image": "image", "fill": "layers", "line": "pen", "cut": "crop"}
MACHINE_CODES = ("machine", "laser_mode")          # se arreglan en la pantalla del archivo: no impiden llegar a ella


def _rgb(c: str) -> tuple:
    q = QColor(c)
    return q.red(), q.green(), q.blue()


def _lab(text: str = "", kind: str = "", wrap: bool = True) -> QLabel:
    w = QLabel(text)
    if kind:
        w.setObjectName(kind)
    w.setWordWrap(wrap)
    return w


def _n(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _num(v: float, dec: int = 1) -> str:
    return f"{v:.{dec}f}".rstrip("0").rstrip(".").replace(".", ",") if dec else f"{v:.0f}"


def short_time(s: float) -> str:
    return TP.time_text(s).replace("Menos de 1 min", "< 1 min").replace("Unos ", "").replace("Unas ", "")


def clock(s: float) -> str:
    return f"{int(s // 60)} min" if s >= 60 else f"{int(s)} s"


def _tight(page: VK.Page) -> None:
    """Estas páginas tienen que verse enteras a 1366 × 768."""
    page.lay.setContentsMargins(26, 16, 26, 12)
    page.lay.setSpacing(12)
    page._cards.setSpacing(10)


@theme.picture
def _dash(color: str) -> QPixmap:
    """La raya de color de una leyenda."""
    pm = QPixmap(20, 4)
    pm.fill(QColor(color))
    return pm


class _Job(QThread):
    def __init__(self, fn):
        super().__init__()
        self.fn, self.stop, self.result, self.error = fn, False, None, None

    def run(self) -> None:
        try:
            self.result = self.fn(lambda: self.stop)
        except GC.Unsafe as e:
            self.error = "\n".join(e.reasons)
        except Exception as e:                                     # noqa: BLE001 — se enseña en la página
            self.error = claro(e)


class Bench(QObject):
    """El recorrido del trabajo, al día. `need()` lo pide; `changed` avisa cuando cambia lo que se sabe."""
    changed = Signal()

    def __init__(self, view):
        super().__init__(view)
        self.view, self.sync = view, False
        self.plan: TP.Plan | None = None
        self.track: PV.Track | None = None
        self.vd = None
        self.img: dict = {}
        self.error = ""
        self.key = None                  # de qué es el plan que se ve
        self._want = None                # lo último pedido
        self.job: _Job | None = None

    @property
    def busy(self) -> bool:
        return self.job is not None

    @property
    def fresh(self) -> bool:
        """¿Es lo que hay ahora en el trabajo?"""
        return self.plan is not None and self.key == self._want

    # ---------------------------------------------------------------- la máquina y el sitio
    def machine(self) -> dict:
        """El láser de este trabajo; si aún no se ha elegido, el último usado. {} = no hay ninguno."""
        d = self.view.doc
        if d and d.get("machine"):
            return d["machine"]
        ms = self.lib.all()
        last = self.view.qs.value("engraving/machine", "")
        return next((m for m in ms if m["id"] == last), ms[0] if len(ms) == 1 else {})

    @property
    def lib(self) -> MC.Library:
        return MC.Library(self.view.cfg)

    def place(self) -> tuple[float, float]:
        d = self.view.doc
        return tuple(d["place"]) if d.get("place") else TP.center(d, MC.clean(self.machine()))

    # ---------------------------------------------------------------- calcular
    def need(self) -> None:
        d = self.view.doc
        vd = self.view.sync_operations() if d is not None else None
        if vd is None:
            self._want = self.plan = self.track = self.key = self.vd = None
            self.img, self.error = {}, ""
            if self.job is not None:
                self.job.stop = True
            return self.changed.emit()
        st = os.stat(EM.design_path(d))
        mc, place = MC.clean(self.machine()), self.place()
        want = json.dumps([d["id"], d["name"], d["product"], d["operations"], d["images"], (d["material"] or {}).get("type"),
                           {k: v for k, v in mc.items() if k not in ("modified", "id")}, place, st.st_mtime_ns, st.st_size],
                          sort_keys=True, default=str)
        if want == self._want and (self.busy or self.key == want):
            return self.changed.emit()
        self._want = want
        if self.job is not None:                                   # al acabar se vuelve a pedir
            self.job.stop = True
            return self.changed.emit()
        doc = {k: copy.deepcopy(d[k]) for k in ("name", "product", "operations", "images", "material")}
        vd = copy.deepcopy(vd)
        j = self.job = _Job(lambda stop: self._work(doc, vd, mc, place, stop))
        if self.sync:
            j.run()
            self._done(j, want, vd)
        else:
            j.finished.connect(lambda: self._done(j, want, vd))
            j.start()
            self.changed.emit()

    @staticmethod
    def _work(doc, vd, mc, place, stop):
        plan = TP.build(doc, vd, mc, place, stop)
        if stop():
            return None
        track = PV.Track(plan)
        k = PV.scale_for(plan.size, 1300)
        mat = doc["material"]
        b = PV.burn(plan, k)
        img = {"burn": PV.paint(b, mat, k), "bare": PV.paint(b * 0, mat, k)}
        if stop():
            return None
        cut = PV.burn(plan, k, only="cut")
        if cut.any():
            c = np.clip(cut * 2, 0, 1)[..., None]
            img["cut"] = np.ascontiguousarray(img["burn"] * (1 - c) + np.array(_rgb(theme.DANGER)) * c).astype(np.uint8)
        return plan, track, img

    def _done(self, j: _Job, want: str, vd) -> None:
        self.job = None
        if want != self._want:
            return self.need()
        if j.error is not None:
            self.plan, self.track, self.error, self.key = None, None, j.error, want
        elif j.result is not None:
            (self.plan, self.track, self.img), self.error, self.key, self.vd = j.result, "", want, vd
        self.changed.emit()

    def stop(self) -> None:
        if self.job is not None:
            self.job.stop = True
            self.job.wait(8000)


# ====================================================================== piezas de la página
class Piece(QWidget):
    """La pieza a escala con lo que se le ponga encima. `picked(x, y)` en mm desde arriba a la izquierda."""
    picked = Signal(float, float)

    def __init__(self, minimum: QSize = QSize(320, 240)):
        super().__init__()
        self.setMinimumSize(minimum)
        self.product: dict | None = None
        self.pm: list = []               # [(QImage, opacidad)]
        self.over: np.ndarray | None = None
        self.head = self.ring = self.box = None
        self.note = self.tag = ""

    def put(self, product, layers=(), over=None, head=None, ring=None, box=None, note="", tag="") -> None:
        self.product, self.pm, self.over = product, list(layers), over
        self.head, self.ring, self.box, self.note, self.tag = head, ring, box, note, tag
        self.update()

    def rect_px(self) -> QRectF:
        w, h = PR.flat_size_mm(self.product) if self.product else (1, 1)
        s = min((self.width() - 40) / max(w, 1e-6), (self.height() - 40) / max(h, 1e-6))
        return QRectF((self.width() - w * s) / 2, (self.height() - h * s) / 2, w * s, h * s)

    def paintEvent(self, _e) -> None:
        g = QPainter(self)
        g.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        g.setPen(Qt.NoPen)
        g.setBrush(QColor(theme.SURFACE_3))
        g.drawRoundedRect(self.rect(), 10, 10)
        if self.product:
            r = self.rect_px()
            s = r.width() / PR.flat_size_mm(self.product)[0]
            path = QPainterPath()
            if self.product["shape"] == "circle":
                path.addEllipse(r)
            else:
                path.addRoundedRect(r, self.product["radius_mm"] * s, self.product["radius_mm"] * s)
            for x, y, d in self.product["holes"]:
                c = QPainterPath()
                c.addEllipse(QPointF(r.x() + x * s, r.y() + y * s), d * s / 2, d * s / 2)
                path = path.subtracted(c)
            g.save()
            g.setClipPath(path)
            for im, op in self.pm:
                g.setOpacity(op)
                g.drawImage(r, im)
            g.restore()
            if self.over is not None:                              # la carrerilla puede salirse de la pieza: sin recortar
                g.drawImage(r, to_qimage(self.over))

            def at(p):
                return QPointF(r.x() + p[0] * s, r.y() + p[1] * s)
            if self.box is not None:
                g.setPen(QPen(QColor(theme.TEXT_STRONG), 1.4))
                g.setBrush(Qt.NoBrush)
                g.drawRect(QRectF(at(self.box[:2]), QPointF(r.x() + (self.box[0] + self.box[2]) * s,
                                                            r.y() + (self.box[1] + self.box[3]) * s)))
            for p, rad, c in ((self.ring, 16, theme.WARN), (self.head, 6, theme.TEXT_STRONG)):
                if p is not None:
                    g.setBrush(Qt.NoBrush)
                    for width, col in ((5, theme.CHROME), (2.5, c)):   # con su sombra se ve sobre cualquier material
                        g.setPen(QPen(QColor(col), width))
                        g.drawEllipse(at(p), rad, rad)
        fm = g.fontMetrics()
        if self.tag:
            z = QRectF(10, 10, min(self.width() - 20, fm.horizontalAdvance(self.tag) + 18), 24)
            g.setPen(Qt.NoPen)
            g.setBrush(QColor(theme.CHROME))
            g.drawRoundedRect(z, 6, 6)
            g.setPen(QColor(theme.TEXT_STRONG))
            g.drawText(z, Qt.AlignCenter, fm.elidedText(self.tag, Qt.ElideRight, int(z.width()) - 8))
        if self.note:
            box, how = QRectF(self.rect()).adjusted(30, 20, -30, -20), int(Qt.AlignCenter | Qt.TextWordWrap)
            if self.product:                                       # sobre la madera o el cuero no se leería: con su placa
                g.setPen(Qt.NoPen)
                g.setBrush(QColor(theme.CHROME))
                g.drawRoundedRect(QRectF(g.boundingRect(box.toRect(), how, self.note)).adjusted(-14, -9, 14, 9), 8, 8)
            g.setPen(QColor(theme.TEXT_STRONG if self.product else theme.MUTED))
            g.drawText(box, how, self.note)

    def mousePressEvent(self, e) -> None:
        if self.product and e.button() == Qt.LeftButton:
            r, p = self.rect_px(), e.position()
            s = r.width() / PR.flat_size_mm(self.product)[0]
            if r.contains(p):
                self.picked.emit((p.x() - r.x()) / s, (p.y() - r.y()) / s)


class TimeBar(QWidget):
    """Por dónde va el grabado: arrastrar o flechas. Las marcas son los cambios de operación."""
    moved = Signal(float)

    def __init__(self, color: str):
        super().__init__()
        self.color, self.total, self.at, self.marks = color, 0.0, 0.0, []
        self.setFixedHeight(28)
        self.setMinimumWidth(200)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName("Momento del grabado")

    def set(self, total: float, at: float, marks=()) -> None:
        self.total, self.at, self.marks = total, at, list(marks)
        self.update()

    def _x(self, s: float) -> float:
        return 8 + (self.width() - 16) * (s / self.total if self.total else 0)

    def paintEvent(self, _e) -> None:
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        y = self.height() / 2
        g.setPen(Qt.NoPen)
        g.setBrush(QColor(theme.SURFACE_4))
        g.drawRoundedRect(QRectF(8, y - 3, self.width() - 16, 6), 3, 3)
        g.setBrush(QColor(self.color))
        g.drawRoundedRect(QRectF(8, y - 3, self._x(self.at) - 8, 6), 3, 3)
        g.setBrush(QColor(theme.TEXT_STRONG))
        for m in self.marks:
            g.drawRect(QRectF(self._x(m) - 1, y - 7, 2, 14))
        g.drawEllipse(QPointF(self._x(self.at), y), 7, 7)
        if self.hasFocus():
            g.setPen(QPen(QColor(self.color), 1))
            g.setBrush(Qt.NoBrush)
            g.drawEllipse(QPointF(self._x(self.at), y), 10, 10)

    def _to(self, x: float) -> None:
        self.moved.emit(min(1.0, max(0.0, (x - 8) / max(1, self.width() - 16))) * self.total)

    def mousePressEvent(self, e) -> None:
        self._to(e.position().x())

    def mouseMoveEvent(self, e) -> None:
        if e.buttons() & Qt.LeftButton:
            self._to(e.position().x())

    def keyPressEvent(self, e) -> None:
        d = {Qt.Key_Left: -.01, Qt.Key_Right: .01, Qt.Key_PageDown: .1, Qt.Key_PageUp: -.1}.get(e.key())
        if d is None:
            return super().keyPressEvent(e)
        self.moved.emit(min(self.total, max(0.0, self.at + d * self.total)))


def _chips(parent, items, fn) -> tuple[QHBoxLayout, dict]:
    h, out, grp = QHBoxLayout(), {}, QButtonGroup(parent)
    h.setSpacing(8)
    for k, t in items:
        b = QPushButton(t)
        b.setObjectName("chip")
        b.setCheckable(True)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda _=False, x=k: fn(x))
        grp.addButton(b)
        h.addWidget(b)
        out[k] = b
    return h, out


# ====================================================================== 1 y 2: vista previa y recorrido
class PreviewPage(VK.Page):
    def __init__(self, view, bench: Bench):
        super().__init__("Vista previa", " ")
        _tight(self)
        self.view, self.bench = view, bench
        self.mode, self.point, self.now, self.speed = "result", None, 0.0, 0
        self.color = VK.space_color(view.frame.ws)
        self.top = QWidget()
        h, self.top_chips = _chips(self, (("result", "Resultado"), ("path", "Recorrido")), self.show_mode)
        h.setContentsMargins(0, 0, 0, 0)
        self.top.setLayout(h)
        self.head_row.addWidget(self.top, 0, Qt.AlignTop)
        self.b_next = self.primary("Revisar ›")
        self.b_next.clicked.connect(lambda: view.show_section("laser"))
        cols = QHBoxLayout()
        cols.setSpacing(16)
        self.stage = Piece(QSize(360, 300))
        self.stage.picked.connect(self._pick)
        cols.addWidget(self.stage, 1)
        self.side = QStackedWidget()
        self.side.setFixedWidth(360)
        self.side.addWidget(self._b_result())
        self.side.addWidget(self._b_path())
        cols.addWidget(self.side)
        self.add(cols, 1)
        self.fill()
        self.play_row = QWidget()
        p = QHBoxLayout(self.play_row)
        p.setContentsMargins(0, 0, 0, 0)
        p.setSpacing(10)
        self.b_play = VK.button("", "ghost", "play", "Ver pasar el láser")
        self.b_play.clicked.connect(self.toggle)
        self.t_now, self.t_all = _lab("", "", False), _lab("", "muted", False)
        self.t_now.setMinimumWidth(52)
        self.bar = TimeBar(self.color)
        self.bar.moved.connect(self.seek)
        self.b_speed = VK.button("", "ghost", None, "Cuánto más deprisa que de verdad")
        self.b_speed.clicked.connect(self._faster)
        for w, s in ((self.b_play, 0), (self.t_now, 0), (self.bar, 1), (self.t_all, 0), (self.b_speed, 0)):
            p.addWidget(w, s)
        self.add(self.play_row)
        self.source = self.add(VK.Notice("plain", "Ver", self._see_source, "sliders"))
        self.foot = self.add(_lab("", "muted"))
        self.timer = QTimer(self, interval=60, timeout=self._tick)
        self._last = 0.0
        self.b_speed.setText(f"{SPEEDS[0]}×")
        bench.changed.connect(self.refresh)
        self.show_mode("result")

    def _b_result(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        self.c_ops = VK.Card("Orden y tiempo")
        self.ops = QGridLayout()
        self.ops.setHorizontalSpacing(10)
        self.ops.setVerticalSpacing(3)
        self.ops.setColumnStretch(2, 1)
        self.c_ops.add(self.ops)
        v.addWidget(self.c_ops)
        self.total = _lab("", "h1", False)
        self.total.setTextFormat(Qt.RichText)
        v.addWidget(self.total)
        h, self.chips = _chips(self, (("result", "Resultado"), ("path", "Recorrido"), ("design", "Solo el diseño")), self.show_mode)
        h.addStretch(1)
        v.addLayout(h)
        self.zoom_cap = _lab(f"DE CERCA · {_num(ZOOM_MM[0])} × {_num(ZOOM_MM[1])} MM", "cardTitle")
        v.addWidget(self.zoom_cap)
        self.zoom = QLabel()
        self.zoom.setFixedSize(round(ZOOM_MM[0] * ZOOM_PX), round(ZOOM_MM[1] * ZOOM_PX))
        self.zoom.setToolTip("Pulsa en la pieza para mirar otro sitio")
        v.addWidget(self.zoom)
        v.addStretch(1)
        return w

    def _b_path(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        c = VK.Card("Qué es cada color")
        for col, t in ((theme.DANGER, "Ya grabado"), (theme.FAINT, "Lo que falta"),
                       (theme.TECH, "Frena y acelera con el láser apagado")):
            r = QHBoxLayout()
            r.setSpacing(10)
            dot = QLabel()
            dot.setPixmap(_dash(col))
            r.addWidget(dot)
            r.addWidget(_lab(t), 1)
            c.add(r)
        v.addWidget(c)
        self.c_part = VK.Card("Esta parte")
        self.part = QGridLayout()
        self.part.setVerticalSpacing(8)
        self.part.setColumnStretch(0, 1)
        self.c_part.add(self.part)
        self.part_note = self.c_part.add(_lab("", "muted"))
        v.addWidget(self.c_part)
        v.addStretch(1)
        return w

    # ---------------------------------------------------------------- estado
    def show_mode(self, mode: str) -> None:
        self.mode = mode
        for d in (self.chips, self.top_chips):
            if mode in d:
                d[mode].setChecked(True)
        path = mode == "path"
        self.h1.setText("Recorrido" if path else "Vista previa")
        self.top.setVisible(path)
        self.b_next.setVisible(not path)
        self.side.setCurrentIndex(int(path))
        if not path:
            self.timer.stop()
        self.refresh()

    def refresh(self) -> None:
        d, b = self.view.doc, self.bench
        if d is None:
            return
        plan = b.plan
        ready = plan is not None and bool(plan.legs)
        path = self.mode == "path"
        self.play_row.setVisible(path and ready)
        self.zoom_cap.setVisible(ready)
        self.zoom.setVisible(ready)
        self.b_next.setEnabled(plan is not None)
        size = f"{d['product']['name']} · {PR.describe(d['product'])}"
        self.sub.setText(("Calculando… " if b.busy else "") + ("Por dónde pasa el láser y cuándo" if path else size))
        self._f_ops(plan)
        self._f_source(d)
        self.foot.setText("El corte va siempre el último: así la pieza no se mueve mientras se graba." if path else
                          "El tono del dibujo es orientativo. Lo exacto es dónde se quema y dónde no.")
        if not ready:
            self.stage.put(d["product"] if plan is not None else None, [(_q(b.img["bare"]), 1.0)] if b.img else [],
                           note="Calculando el recorrido…" if b.busy else b.error or (
                               "Primero crea el diseño de la pieza, en «Diseño»." if plan is None else
                               "Aún no hay nada que ver: pon la potencia y la velocidad en «Operaciones»."))
            return
        if self.point is None or not (self.point[0] <= plan.size[0] and self.point[1] <= plan.size[1]):
            self.point = PV.spot(plan)
        if path:
            self.now = min(self.now, b.track.total)
            return self._f_path()
        w, h = ZOOM_MM
        box = (min(max(0, self.point[0] - w / 2), max(0, plan.size[0] - w)),
               min(max(0, self.point[1] - h / 2), max(0, plan.size[1] - h)), w, h)
        if self.mode == "design":
            im = QImage(b.img["bare"].shape[1], b.img["bare"].shape[0], QImage.Format_RGB32)
            im.fill(Qt.white)
            g = QPainter(im)
            g.drawImage(QRectF(im.rect()), EDS.render(b.vd, max(im.width(), im.height())))
            g.end()
            self.stage.put(d["product"], [(im, 1.0)], box=box)
        else:
            self.stage.put(d["product"], [(_q(b.img["burn"]), 1.0)], box=box,
                           tag="Simulación: el material de verdad cambia el tono")
        k = ZOOM_PX * self.devicePixelRatioF()
        pm = QPixmap.fromImage(_q(PV.paint(PV.burn(plan, k, box), d["material"], k)))
        pm.setDevicePixelRatio(self.devicePixelRatioF())
        self.zoom.setPixmap(pm)

    def _pick(self, x: float, y: float) -> None:
        if self.mode != "path":
            self.point = (x, y)
            self.refresh()

    def _f_ops(self, plan) -> None:
        VK.clear_layout(self.ops)
        legs = plan.legs if plan is not None else []
        for r, leg in enumerate(legs):
            o = leg.op
            self.ops.addWidget(_lab(str(r + 1), "muted", False), r, 0)
            ic = QLabel()
            ic.setPixmap(I.icon(KIND_ICON[o["kind"]], 18).pixmap(18, 18))
            self.ops.addWidget(ic, r, 1)
            passes = int(o.get("passes") or 1)
            kind = MT.KINDS[o["kind"]] + (f" · {passes} pasadas" if passes > 1 else "")
            for c, a, b in ((2, o["name"], kind), (3, f"{_num(o['power'])} %", f"{_num(o['speed'])} mm/min")):
                w = QWidget()
                v = QVBoxLayout(w)
                v.setContentsMargins(0, 0, 0, 0)
                v.setSpacing(0)
                for t, k in ((a, "" if c == 2 else "muted"), (b, "muted")):
                    lab = _lab("", k, False)
                    lab.setText(lab.fontMetrics().elidedText(t, Qt.ElideRight, 130) if c == 2 else t)
                    lab.setToolTip(t if c == 2 else "")
                    if c == 3:
                        lab.setAlignment(Qt.AlignRight)
                    v.addWidget(lab)
                self.ops.addWidget(w, r, c)
            t = _lab(short_time(leg.seconds), "", False)
            t.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.ops.addWidget(t, r, 4)
        self.c_ops.setVisible(bool(legs))
        note = "calculado, no medido" if legs and plan.exact_time else "o más: calculado, no medido"
        self.total.setText(f'{TP.time_text(plan.seconds)} <span style="color:{theme.MUTED}; font-size:12px; font-weight:400">'
                           f'&nbsp;{note}</span>' if legs else "")
        self.total.setVisible(bool(legs))
        self.total.setToolTip("Sin la aceleración de tu láser, el cálculo se queda corto" if legs and not plan.exact_time else "")

    def _f_source(self, d) -> None:
        live = [o for o in d["operations"] if o.get("enabled") and not o.get("missing")]
        lack = [o for o in live if not o.get("power") or not o.get("speed") or
                o["kind"] in MT.NEEDS_INTERVAL and not o.get("interval_mm")]
        name = d["material"]["name"] if d["material"] else ""
        if not live or self.mode == "path":
            return self.source.say("")
        self._source_to = "operations"
        if lack:
            self.source.say(f"Sin potencia o velocidad: {', '.join(o['name'] for o in lack[:3])}" + ("…" if len(lack) > 3 else ""),
                            "No sale en la vista ni en el archivo. PhootFlow no se lo inventa.")
        elif from_tests(d):
            self._source_to = "material"
            self.source.say(f"La potencia y la velocidad son las que elegiste tú en la rejilla de prueba de {name}.",
                            "PhootFlow no trae valores de fábrica: cada máquina y cada material son distintos.")
        else:
            self.source.say("La potencia y la velocidad las has puesto tú.",
                            "Si no salen de una prueba, haz antes una en un trozo que te sobre.")
        self.source.b.setText("Ver la prueba" if self._source_to == "material" else "Ponerlas" if lack else "Verlas")

    def _see_source(self) -> None:
        self.view.show_section(self._source_to)

    # ---------------------------------------------------------------- el recorrido
    def _f_path(self) -> None:
        b, d = self.bench, self.view.doc
        tr, plan = b.track, b.plan
        r = self.stage.rect_px() if self.stage.product else QRectF(0, 0, 900, 900 * plan.size[1] / plan.size[0])
        k = self.devicePixelRatioF()
        over = tr.draw(max(2, round(r.width() * k)), max(2, round(r.height() * k)), self.now,
                       {"done": _rgb(theme.DANGER), "todo": _rgb(theme.FAINT), "off": _rgb(theme.TECH)})
        self.stage.put(d["product"], [(_q(b.img["bare"]), 1.0), (_q(b.img["burn"]), .3)], over, tr.head(self.now))
        self.t_now.setText(clock(self.now))
        self.t_all.setText(clock(tr.total))
        self.bar.set(tr.total, self.now, tr.starts[1:])
        n = tr.leg_at(self.now)
        leg, f = plan.legs[n], TP.facts(plan)[n]
        self.c_part.title.setText(f"ESTA PARTE: {leg.op['name'].upper()}")
        VK.clear_layout(self.part)
        rows = [("Líneas" if leg.step else "Trazos", f"{f['lines']}")]
        rows += [("Entre línea y línea", f"{_num(f['step_mm'], 2)} mm")] if leg.step else []
        rows += [("Pasadas", str(leg.op["passes"]))] if int(leg.op.get("passes") or 1) > 1 else []
        rows += [("Recorrido", _length(f["travel_mm"])), ("Con el láser encendido", _length(f["lit_mm"]))]
        rows += [("De más a cada lado", f"{_num(f['overscan_mm'])} mm" if f["overscan_mm"] else "no se sabe")] if leg.step else []
        for i, (t, val) in enumerate(rows):
            self.part.addWidget(_lab(t, "muted", False), i, 0)
            lab = _lab(val, "", False)
            lab.setAlignment(Qt.AlignRight)
            self.part.addWidget(lab, i, 1)
        every = tr.every.get(leg.op["id"], 1)
        self.part_note.setText(f"Se dibuja una línea de cada {every} para que se vea." if every > 1 else "")
        self.part_note.setVisible(every > 1)

    def seek(self, s: float) -> None:
        self.now = s
        if self.bench.track is not None and self.bench.plan.legs:
            self._f_path()

    def toggle(self) -> None:
        if self.timer.isActive():
            self.timer.stop()
        elif self.bench.track is not None:
            if self.now >= self.bench.track.total:
                self.now = 0.0
            self._last = time.monotonic()
            self.timer.start()
        self._play_icon()

    def _play_icon(self) -> None:
        on = self.timer.isActive()
        self.b_play.setIcon(I.icon("pause" if on else "play", 16))
        self.b_play.setToolTip("Parar la vista" if on else "Ver pasar el láser")

    def _tick(self) -> None:
        t = time.monotonic()
        dt, self._last = t - self._last, t
        if not self.isVisible() or self.bench.track is None or not self.bench.plan.legs:
            self.timer.stop()
            return self._play_icon()
        self.now = min(self.bench.track.total, self.now + dt * SPEEDS[self.speed])
        if self.now >= self.bench.track.total:
            self.timer.stop()
            self._play_icon()
        self._f_path()

    def _faster(self) -> None:
        self.speed = (self.speed + 1) % len(SPEEDS)
        self.b_speed.setText(f"{SPEEDS[self.speed]}×")

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        if self.mode == "path" and self.bench.track is not None and self.bench.plan.legs:
            QTimer.singleShot(0, self._f_path)


def _q(a: np.ndarray) -> QImage:
    a = np.ascontiguousarray(a)
    return QImage(a.data, a.shape[1], a.shape[0], a.shape[1] * 3, QImage.Format_RGB888).copy()


def _length(mm: float) -> str:
    return f"{_num(mm / 1000, 0 if mm >= 10000 else 1)} m" if mm >= 1000 else f"{_num(mm, 0)} mm"


def from_tests(doc: dict) -> bool:
    """¿Todos los valores salen de una rejilla de prueba?"""
    live = [o for o in doc["operations"] if o.get("enabled") and not o.get("missing")]
    rec = (doc.get("material") or {}).get("recipes") or {}
    return bool(live) and all(o.get("source") == "test" or o.get("source") == "material" and
                              (rec.get(o["kind"]) or {}).get("source") == "test" for o in live)


# ====================================================================== 3: revisión
def review(doc: dict, plan: TP.Plan, centered: bool) -> list[dict]:
    """Las tarjetas de la revisión: [{kind error|warn|ok, title, text, button, do}], lo que lo impide primero.
    `do` = lo que hace el botón (lo entiende `LaserPage.act`)."""
    out = []
    todo = {"values": ("Ponerla", "op"), "speed": ("Ver", "op"), "near_cut": ("Ver", "show"), "open_cut": ("Ver el diseño", "design"),
            "outside": ("Ver el diseño", "design"), "photo": ("Ver la foto", "image"), "rotary": ("Sacar el SVG", "export"),
            "empty": ("Ir a Operaciones", "operations"), "accel": ("Ponerla", "file"), "machine": ("Ponerlos", "file"),
            "laser_mode": ("Ponerlo", "file"), "table": ("Centrarla", "center"), "piece": ("Centrarla", "center")}
    codes = {i["code"] for i in plan.issues}
    mat = MT.type_of((doc.get("material") or {}).get("type"))["laser"] if doc.get("material") else ""
    for i in plan.issues:
        if i["level"] == "info":
            continue
        b, do = todo.get(i["code"], ("", ""))
        if i["code"] == "material":
            b, do = {"no": ("Cambiar de material", "material"), "ok": ("Hacer una prueba", "material"),
                     "caution": ("Entendido", "seen")}.get(mat, ("Decirlo", "material"))
        if do == "center" and centered:                            # ya lo está: no cabe de ninguna manera
            b, do = "Ver la pieza", "piece"
        out.append({"kind": i["level"], "title": i["text"], "text": i["detail"], "button": b, "do": do, "issue": i})

    def ok(title, text=""):
        out.append({"kind": "ok", "title": title, "text": text, "button": "", "do": "", "issue": None})
    live = [o for o in doc["operations"] if o.get("enabled") and not o.get("missing")]
    if live and "values" not in codes:
        ok("La operación tiene potencia y velocidad" if len(live) == 1 else f"Las {len(live)} operaciones tienen potencia y velocidad",
           "Salen de tus pruebas." if from_tests(doc) else "Las has puesto tú.")
    mc = plan.machine
    if plan.legs and mc["w_mm"] and mc["h_mm"] and not codes & {"table", "piece", "outside"}:
        ok("Todo cabe en la mesa" + ("" if "accel" in codes else ", con lo que necesita para frenar"),
           f"Pieza de {_num(plan.size[0])} × {_num(plan.size[1])} mm en una mesa de {_num(mc['w_mm'])} × {_num(mc['h_mm'])}.")
    if any(x.op["kind"] == "cut" for x in plan.legs) and "open_cut" not in codes:
        ok("El corte va el último y está cerrado")
    return out


class LaserPage(QStackedWidget):
    """Revisión y archivo. `ask_path`, `ask_folder` y `ask` se sustituyen en las pruebas."""
    ask_path = ask_folder = None

    def __init__(self, view, bench: Bench):
        super().__init__()
        self.view, self.bench = view, bench
        self.sync = False
        self.seen: set = set()
        self.ring = None
        self.each = False
        self.check: dict | None = None         # la comprobación del archivo: {key, head, error}
        self.job: _Job | None = None
        self._loading = False
        self.p_review, self.p_file = self._b_review(), self._b_file()
        self.addWidget(self.p_review)
        self.addWidget(self.p_file)
        bench.changed.connect(self.refresh)

    # ---------------------------------------------------------------- construcción
    def _b_review(self) -> VK.Page:
        page = VK.Page("Revisión", " ")
        _tight(page)
        self.b_file = page.primary("Preparar el archivo ›")
        self.b_file.clicked.connect(lambda: self.go("file"))
        cols = QHBoxLayout()
        cols.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(10)
        left.addWidget(_lab("ANTES DE PREPARAR EL ARCHIVO", "cardTitle"))
        self.cards = QVBoxLayout()
        self.cards.setSpacing(10)
        left.addLayout(self.cards)
        left.addStretch(1)
        cols.addLayout(left, 2)
        right = QVBoxLayout()
        right.setSpacing(10)
        self.r_cap = _lab("", "cardTitle")
        right.addWidget(self.r_cap)
        self.r_stage = Piece(QSize(280, 240))
        right.addWidget(self.r_stage, 1)
        cols.addLayout(right, 3)
        page.add(cols, 1)
        page.fill()
        return page

    def _b_file(self) -> VK.Page:
        page = VK.Page("Archivo para el láser", "Para láseres de diodo con GRBL")
        _tight(page)
        b = VK.button("‹ Revisión", "ghost")
        b.clicked.connect(lambda: self.go("review"))
        page.head_row.addWidget(b, 0, Qt.AlignTop)
        self.m_pick = QComboBox()
        self.m_pick.setMinimumWidth(190)
        self.m_pick.setToolTip("Tus láseres")
        self.m_pick.activated.connect(self._pick_machine)
        page.head_row.addWidget(self.m_pick, 0, Qt.AlignTop)
        self.b_del = VK.button("", "ghost", "trash", "Quitar este láser…")
        self.b_del.setAccessibleName("Quitar este láser")
        self.b_del.clicked.connect(self._delete_machine)
        page.head_row.addWidget(self.b_del, 0, Qt.AlignTop)
        cols = QHBoxLayout()
        cols.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(10)
        c = VK.Card("Tu máquina")
        f = QGridLayout()
        f.setVerticalSpacing(7)
        f.setHorizontalSpacing(12)
        f.setColumnStretch(0, 1)
        self.m = {"name": QLineEdit()}
        self.m["name"].setPlaceholderText("Mi láser")
        self.m["name"].editingFinished.connect(lambda: self._machine("name", self.m["name"].text().strip()))

        def field(key, hi, suffix, tip=""):
            w = _spin(0, hi, 0, suffix)
            w.setToolTip(tip)
            w.valueChanged.connect(lambda _: self._machine(key, _val(w)))
            self.m[key] = w
            return w

        def pair(a, b, sep=""):
            t = QWidget()
            h = QHBoxLayout(t)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(6)
            h.addWidget(a, 1)
            if sep:
                h.addWidget(_lab(sep, "muted", False))
            h.addWidget(b, 1)
            return t

        def row(text, w, help_=""):
            t = QWidget()
            v = QVBoxLayout(t)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(0)
            v.addWidget(_lab(text, "", False))
            if help_:
                v.addWidget(_lab(help_, "muted"))
            w.setFixedWidth(230)
            f.addWidget(t, f.rowCount(), 0)
            f.addWidget(w, f.rowCount() - 1, 1, Qt.AlignVCenter)
        row("Nombre", self.m["name"])
        row("Mesa de trabajo", pair(field("w_mm", 5000, " mm", "Ancho"), field("h_mm", 5000, " mm", "Fondo"), "×"))
        row("Velocidad máxima", field("max_speed", 200000, " mm/min", "La más lenta de $110 y $111"))
        row("Potencia máxima", field("s_max", 100000, ""), "El número que tu máquina entiende como 100 % ($30)")
        row("Aceleración", field("accel", 50000, " mm/s²", "La más baja de $120 y $121"), "Para saber cuánto necesita al frenar")
        self.m_mode = QComboBox()
        for t, v in (("No lo sé", None), ("Encendido", True), ("Apagado", False)):
            self.m_mode.addItem(t, v)
        self.m_mode.activated.connect(lambda _: self._machine("laser_mode", self.m_mode.currentData()))
        row("Modo láser", self.m_mode, "Apaga el rayo cuando la máquina se para ($32 = 1)")
        row("Punto de partida", _lab("Abajo, izquierda", "", False))
        self.xy = []
        for tip in ("Desde el borde izquierdo de la mesa", "Desde el borde de abajo de la mesa"):
            w = _spin(0, 5000, 1, " mm", unset=False)
            w.setToolTip(tip)
            w.valueChanged.connect(lambda _: self._place())
            self.xy.append(w)
        row("Dónde pones la pieza", pair(*self.xy, "·"), "Su esquina de abajo a la izquierda, desde la de la mesa")
        self.b_center = VK.button("Centrarla", "ghost")
        self.b_center.clicked.connect(self.center)
        c.add(f)
        h = QHBoxLayout()
        h.addWidget(_lab("Están en el manual o en el programa de tu láser. PhootFlow no se los inventa ni cambia nada en tu máquina.",
                         "muted"), 1)
        h.addWidget(self.b_center)
        c.add(h)
        left.addWidget(c)
        left.addStretch(1)
        cols.addLayout(left, 1)
        right = QVBoxLayout()
        right.setSpacing(10)
        c = VK.Card("El archivo")
        h, self.each_chips = _chips(self, ((False, "Un archivo con todo"), (True, "Uno por operación")), self._set_each)
        self.each_chips[False].setChecked(True)
        h.addStretch(1)
        c.add(h)
        g = QGridLayout()
        g.setColumnStretch(1, 1)
        g.setVerticalSpacing(8)
        self.f_facts = {}
        for i, (k, t) in enumerate((("name", "Nombre"), ("in", "Dentro"), ("time", "Tiempo"))):
            g.addWidget(_lab(t, "muted", False), i, 0, Qt.AlignTop)
            self.f_facts[k] = _lab()
            self.f_facts[k].setAlignment(Qt.AlignRight)
            g.addWidget(self.f_facts[k], i, 1)
        c.add(g)
        self.code = QPlainTextEdit()
        self.code.setReadOnly(True)
        self.code.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.code.setFixedHeight(112)
        self.code.setFont(QFont("Consolas", 9))
        self.code.setAccessibleName("Principio del archivo")
        c.add(self.code)
        right.addWidget(c)
        self.n_ok, self.n_bad = VK.Notice("ok"), VK.Notice("error")
        right.addWidget(self.n_ok)
        right.addWidget(self.n_bad)
        n = VK.Notice("warn")
        n.say("La primera prueba, en un trozo que te sobre", "Estos archivos aún no se han probado en ninguna máquina. Ponte las "
              "gafas de tu láser, ten la extracción en marcha y no te vayas de delante.")
        self.n_first = n
        right.addWidget(n)
        right.addStretch(1)
        cols.addLayout(right, 1)
        page.add(cols)
        r = QHBoxLayout()
        r.setSpacing(12)
        c = VK.Card()
        h = QHBoxLayout()
        v = QVBoxLayout()
        v.addWidget(_lab("Guardar el archivo"))
        self.s_note = _lab("", "muted")
        v.addWidget(self.s_note)
        h.addLayout(v, 1)
        self.b_open = VK.button("Abrir la carpeta", "ghost", "folder")
        self.b_open.clicked.connect(self._open_folder)
        h.addWidget(self.b_open)
        self.b_save = VK.button("Guardar…", "primary")
        self.b_save.clicked.connect(lambda: self.save())
        h.addWidget(self.b_save)
        c.add(h)
        r.addWidget(c, 1)
        c = VK.Card()
        v = QVBoxLayout()
        v.addWidget(_lab("Enviarlo por USB · Próximamente", "muted"))
        v.addWidget(_lab("De momento, lleva el archivo con el programa de tu láser o en una tarjeta.", "faint"))
        c.add(v)
        r.addWidget(c, 1)
        page.add(r)
        return page

    # ---------------------------------------------------------------- moverse
    def go(self, key: str) -> None:
        self.setCurrentWidget(self.p_file if key == "file" else self.p_review)
        self.refresh()

    def enter(self) -> None:
        """Al llegar desde la navegación: siempre por la revisión."""
        self.ring = None
        self.setCurrentWidget(self.p_review)
        self.bench.need()

    def refresh(self) -> None:
        if self.view.doc is None or self.view.frame.current() != "laser":
            return
        self._f_review() if self.currentWidget() is self.p_review else self._f_file()

    # ---------------------------------------------------------------- revisión
    def _f_review(self) -> None:
        d, b = self.view.doc, self.bench
        VK.clear_layout(self.cards)
        plan = b.plan
        if plan is None or not b.fresh:
            self.p_review.sub.setText("Calculando…" if b.busy else b.error or "Primero crea el diseño de la pieza, en «Diseño».")
            self.b_file.setEnabled(False)
            self.r_stage.put(None)
            self.r_cap.setText("")
            return
        rows = [r for r in review(d, plan, not d.get("place")) if (d["id"], r["title"]) not in self.seen]
        err = [r for r in rows if r["kind"] == "error"]
        warn = [r for r in rows if r["kind"] == "warn"]
        bits = [_n(len(err), "cosa lo impide", "cosas lo impiden")] if err else []
        bits += [_n(len(warn), "aviso", "avisos")] if warn else []
        self.p_review.sub.setText(" · ".join(bits + ([] if err else ["nada impide seguir"])).capitalize())
        self.b_file.setEnabled(all(r["issue"]["code"] in MACHINE_CODES for r in err))
        self.b_file.setToolTip("" if self.b_file.isEnabled() else "Antes, arregla lo que está en rojo")
        for r in rows:
            n = VK.Notice(r["kind"], r["button"], (lambda x=r: self.act(x)) if r["do"] else None)
            n.say(r["title"], r["text"])
            self.cards.addWidget(n)
        cut = "cut" in b.img
        self.r_cap.setText("ASÍ QUEDA EL CORTE" if cut else "ASÍ QUEDA")
        self.r_stage.put(d["product"], [(_q(b.img["cut" if cut else "burn"]), 1.0)], ring=self.ring)

    def act(self, r: dict) -> None:
        do, i, v = r["do"], r["issue"], self.view
        if do == "seen":
            self.seen.add((v.doc["id"], r["title"]))
            self._f_review()
        elif do == "show":
            self.ring = i.get("at")
            self._f_review()
        elif do == "center":
            self.center()
        elif do == "file":
            self.go("file")
        elif do == "op":
            v.show_section("operations")
            v.ops_page._select(i["op"])
        else:
            v.show_section(do)

    def center(self) -> None:
        if self.view.doc.get("place"):
            self.view.doc["place"] = None
            self.view._changed("Centrar la pieza")
        self.bench.need()

    # ---------------------------------------------------------------- la máquina
    def _machine(self, key: str, value) -> None:
        if self._loading or self.view.doc is None:
            return
        v, cur = self.view, self.bench.machine()
        if cur.get(key) == value or key == "name" and not value:
            return
        self._use(dict(MC.clean(cur or {"name": self.m["name"].text().strip()}), **{key: value}), "Datos del láser", f"laser:{key}")

    def _use(self, m: dict, label: str, key: str | None = None) -> None:
        v = self.view
        try:
            m = self.bench.lib.save(m)
        except OSError as e:
            v.saved_lbl.setText(f"No se han podido guardar los datos del láser: {claro(e)}")
            m = MC.clean(m)
        v.doc["machine"] = m
        v.qs.setValue("engraving/machine", m["id"])
        v._changed(label, key)
        self.bench.need()

    def _pick_machine(self, _i) -> None:
        mid = self.m_pick.currentData()
        if mid == "new":
            n = sum(m["name"].startswith("Láser") for m in self.bench.lib.all()) + 1
            return self._use(MC.clean({"name": f"Láser {n}"}), "Añadir un láser")
        m = self.bench.lib.get(mid) if mid else None
        if m:
            self._use(m, "Elegir el láser")

    def _delete_machine(self) -> None:
        m = self.bench.machine()
        if not m or QMessageBox.question(self, TITLE, f"¿Quitar «{m['name']}» de tus láseres? Los archivos que ya has guardado "
                                         "se quedan.") != QMessageBox.Yes:
            return
        self.bench.lib.delete(m["id"])
        self.view.doc["machine"] = None
        self.view._changed("Quitar el láser")
        self.bench.need()

    def follow_undo(self) -> None:
        """Deshacer un dato del láser lo deshace también en la lista de láseres."""
        m = self.view.doc.get("machine")
        if m and self.bench.lib.get(m["id"]) != MC.clean(m):
            try:
                self.bench.lib.save(m)
            except OSError:
                pass

    def _place(self) -> None:
        if self._loading or self.view.doc is None:
            return
        self.view.doc["place"] = [w.value() for w in self.xy]
        self.view._changed("Mover la pieza", "laser:place")
        self.bench.need()

    # ---------------------------------------------------------------- el archivo
    def _set_each(self, on: bool) -> None:
        self.each = on
        self._f_file()

    def names(self) -> list[str]:
        base = EM._safe_name(self.view.doc["name"])
        return GC.each_names(self.bench.plan, base) if self.each else [base + GC.EXT]

    def _f_file(self) -> None:
        d, b = self.view.doc, self.bench
        mc, plan = b.machine(), b.plan
        self._loading = True
        self.m_pick.clear()
        for m in b.lib.all():
            self.m_pick.addItem(m["name"], m["id"])
        if not mc:
            self.m_pick.insertItem(0, "Sin láser todavía", None)
        self.m_pick.addItem("Añadir otro láser…" if mc else "Añadir un láser…", "new")
        self.m_pick.setCurrentIndex(max(0, self.m_pick.findData(mc.get("id")) if mc else 0))
        if not self.m["name"].hasFocus():
            self.m["name"].setText(mc.get("name") or "")
        for k in ("w_mm", "h_mm", "max_speed", "s_max", "accel"):
            _set(self.m[k], mc.get(k))
        self.m_mode.setCurrentIndex(next(i for i in range(3) if self.m_mode.itemData(i) is mc.get("laser_mode")))
        self.b_del.setVisible(bool(mc))
        for w, val in zip(self.xy, b.place()):
            _set(w, val)
        self.b_center.setEnabled(bool(d.get("place")))
        self._loading = False

        fresh = plan is not None and b.fresh
        why = GC.locked()
        err = [i for i in plan.issues if i["level"] == "error"] if fresh else []
        good = fresh and plan.ok
        if good and not why:
            self._verify()
        c = self.check if good and self.check and self.check["key"] == b.key else None
        names = self.names() if fresh and plan.legs else []
        self.f_facts["name"].setText("\n".join(names[:6]) + (f"\ny {len(names) - 6} más" if len(names) > 6 else ""))
        self.f_facts["in"].setText(", ".join(x.op["name"] for x in plan.legs) if fresh else "")
        self.f_facts["time"].setText(TP.time_text(plan.seconds) if fresh and plan.legs else "")
        self.code.setPlainText(c["head"] if c else "")
        self.code.setVisible(bool(c and c["head"]))
        self.n_ok.say("Comprobado: empieza y acaba con el láser apagado" if c and not c["error"] else "",
                      "Al terminar vuelve al punto de partida. PhootFlow lo ha leído entero y hace lo mismo que el dibujo.")
        self.n_bad.say("El archivo no ha pasado la comprobación: no se guarda" if c and c["error"] else
                       "No se puede preparar todavía" if err else "",
                       c["error"] if c and c["error"] else "\n".join(f"{i['text']}. {i['detail']}" for i in err[:4]))
        last = next((e for e in reversed(d["exports"]) if e.get("format") == "gcode"), None)
        self.b_open.setVisible(bool(last and os.path.isdir(os.path.dirname(last["path"]))))
        self.b_save.setEnabled(bool(c and not c["error"] and self.job is None and not why))
        self.b_save.setToolTip(why)
        self.s_note.setText(why or ("Guardando y comprobando…" if self.job is not None and self.job.saving else
                                    "Comprobando el archivo…" if good and c is None else
                                    "No pone nada en marcha: es solo un archivo. Lo abres con el programa de tu láser o lo llevas en una tarjeta."))

    def _run(self, fn, done, saving: bool = False) -> None:
        j = _Job(fn)
        j.saving = saving
        if self.sync:
            j.run()
            return done(j)
        self.job = j

        def fin():
            self.job = None
            done(j)
        j.finished.connect(fin)
        j.start()

    def _verify(self) -> None:
        """Escribe el archivo en memoria y lo lee con el lector propio, en un hilo: lo mismo que al guardar."""
        b = self.bench
        if self.job is not None or self.check and self.check["key"] == b.key:
            return
        plan, key, name = b.plan, b.key, self.view.doc["name"]

        def work(_stop):
            text = GC.write(plan, name)
            GC.check(text, plan)
            return "\n".join(text.split("\n", 16)[:16]) + "\n…"

        def done(j):
            self.check = {"key": key, "head": j.result or "", "error": j.error or ""}
            if not self.sync:
                self.refresh()
        self._run(work, done)

    def save(self) -> None:
        d, b = self.view.doc, self.bench
        self.bench.need()                                          # por si el diseño ha cambiado mientras tanto
        if self.job is not None or not b.fresh or not b.plan.ok:
            return
        qs, names = self.view.qs, self.names()
        last = qs.value("engraving/export_dir", os.path.expanduser("~"))
        if self.each:
            to = self.ask_folder() if self.ask_folder else QFileDialog.getExistingDirectory(self, "Dónde guardar los archivos", last)
            there = [n for n in names if to and os.path.exists(os.path.join(to, n))]
            if there and QMessageBox.question(self, TITLE, f"En esa carpeta ya {'está' if len(there) == 1 else 'están'} "
                                              f"{', '.join(there[:3])}. ¿Sustituir?") != QMessageBox.Yes:
                return
            folder = to
        else:
            to = self.ask_path() if self.ask_path else QFileDialog.getSaveFileName(
                self, "Guardar el archivo para el láser", os.path.join(last, names[0]), "Archivo para el láser (*.gcode *.nc *.gc)")[0]
            folder = os.path.dirname(to)
        if not to:
            return
        plan, did, each = b.plan, d["id"], self.each
        stub = {"name": d["name"], "exports": []}
        base = EM._safe_name(d["name"])

        def work(_stop):
            GC.save_each(stub, plan, to, base) if each else GC.save(stub, plan, to)
            return stub["exports"]

        def done(j):
            recs = stub["exports"]
            if recs:
                qs.setValue("engraving/export_dir", folder)
                self.view.note_exports(did, recs, dict(plan.machine))
            self.refresh()
            if j.error:
                QMessageBox.warning(self, TITLE, f"No se ha guardado{' todo' if recs else ''}:\n{j.error}")
        self._run(work, done, True)
        self.refresh()

    def _open_folder(self) -> None:
        last = next((e for e in reversed(self.view.doc["exports"]) if e.get("format") == "gcode"), None)
        if last:
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(last["path"])))

    def stop(self) -> None:
        if self.job is not None:
            self.job.wait(20000)
