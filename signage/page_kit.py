"""SIGNAGE STUDIO · Lo común de las páginas de la vista 3D, las propuestas y la producción (Qt, sobre `workspaces.view_kit`).

- `WorkPage`: título, selector de propuesta arriba a la derecha y, si todavía no hay nada que enseñar, qué falta y un botón que lleva allí.
- `Cars`: los vehículos en 3D del proyecto, abiertos y puestos al día en un hilo; los comparten todas las páginas.
- `cap`, `Notice`, `check`: rótulo de apartado, aviso con color y casilla del color del espacio.
"""
from __future__ import annotations

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QSize, Qt, QThread, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
                               QStackedWidget, QVBoxLayout, QWidget)

import icons as I
import theme as T
import workspaces.view_kit as VK
from signage import catalog as C
from signage import model as SM
from signage import sheet as SH
from textos import claro

SIDE_W = 322
TINT = {"warn": T.WARN, "bad": T.DANGER, "ok": T.OK, "info": T.ICON}
ICON = {"warn": "warn", "bad": "x", "ok": "check", "info": "lock"}


def color() -> str:
    """El color del espacio."""
    return VK.space_color(VK._ws("signage"))


def cap(text: str) -> QLabel:
    lab = QLabel(text.upper())
    lab.setObjectName("cardTitle")
    lab.setAttribute(Qt.WA_TranslucentBackground)
    return lab


def text(t: str = "", color: str = T.TEXT, px: float = 13, bold: bool = False, wrap: bool = True) -> QLabel:
    lab = QLabel(t)
    lab.setWordWrap(wrap)
    lab.setStyleSheet(f"color: {color}; font-size: {px}px; font-weight: {600 if bold else 400}; background: transparent; border: none;")
    return lab


def check(label: str, on: bool = False, tip: str = "") -> QCheckBox:
    b = QCheckBox(label)
    b.setChecked(on)
    b.setToolTip(tip)
    c = color()
    b.setStyleSheet(f"QCheckBox {{ font-size: 13px; spacing: 8px; }} QCheckBox::indicator:checked {{ background: {c}; border-color: {c}; }}")
    return b


class Notice(QFrame):
    """Un aviso: icono y color según lo que pide, una frase en negrita, otra que la explica y, si hace falta, botones."""

    def __init__(self, kind: str, title: str, more: str = "", buttons=()):
        super().__init__()
        self.kind, self.title = kind, title
        q = QColor(TINT[kind])
        rgb = f"{q.red()}, {q.green()}, {q.blue()}"
        self.setObjectName("sgNotice")
        plain = kind == "info"
        self.setStyleSheet(f"QFrame#sgNotice {{ background: {T.SURFACE_2 if plain else f'rgba({rgb}, 0.10)'}; border-radius: 10px;"
                           f" border: 1px solid {T.LINE if plain else f'rgba({rgb}, 0.45)'}; }}")
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 9, 12, 9)
        h.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(I.pixmap(ICON[kind], 16, TINT[kind]))
        ic.setStyleSheet("background: transparent; border: none;")
        h.addWidget(ic, 0, Qt.AlignTop)
        v = QVBoxLayout()
        v.setSpacing(2)
        v.addWidget(text(title, T.TEXT_STRONG, 13, True))
        if more:
            v.addWidget(text(more, T.MUTED, 12))
        h.addLayout(v, 1)
        self.buttons = []
        for label, fn in buttons:
            b = VK.button(label, "ghost")
            b.clicked.connect(lambda _=False, f=fn: f())
            h.addWidget(b, 0, Qt.AlignVCenter)
            self.buttons.append(b)


class Shot(QAbstractButton):
    """Una miniatura con su nombre debajo; la elegida, con el marco del color del espacio."""

    def __init__(self, name: str, h: int = 92):
        super().__init__()
        self.setText(name)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(name)
        self.pix = QPixmap()
        self.h = h
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFixedHeight(h + 24)

    def set_image(self, img) -> None:
        self.pix = QPixmap.fromImage(img) if img is not None else QPixmap()
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(120, self.h + 24)

    def paintEvent(self, _e) -> None:
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QPainterPath
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r = QRectF(1.5, 1.5, self.width() - 3, self.h - 3)
        path = QPainterPath()
        path.addRoundedRect(r, 8, 8)
        p.fillPath(path, QColor(T.SURFACE_2))
        if not self.pix.isNull():
            p.save()
            p.setClipPath(path)
            k = max(r.width() / self.pix.width(), r.height() / self.pix.height())
            w, h = self.pix.width() * k, self.pix.height() * k
            p.drawPixmap(QRectF(r.center().x() - w / 2, r.center().y() - h / 2, w, h), self.pix, QRectF(self.pix.rect()))
            p.restore()
        p.setPen(QPen(QColor(color() if self.isChecked() else T.EDGE_HOVER if self.underMouse() else T.LINE),
                      2.5 if self.isChecked() else 1))
        p.drawPath(path)
        p.setPen(QColor(T.TEXT_STRONG if self.isChecked() else T.MUTED))
        f = p.font()
        f.setPixelSize(12)
        p.setFont(f)
        p.drawText(QRectF(2, self.h, self.width() - 4, 22), Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(self.text(), Qt.ElideRight, self.width() - 4))


class _Load(QThread):
    def __init__(self, fn, parent):
        super().__init__(parent)
        self.fn, self.out, self.err = fn, None, ""

    def run(self) -> None:
        try:
            self.out = self.fn()
        except Exception as e:  # noqa: BLE001 — se dice en la página
            self.err = claro(e).strip("'")


class Cars(QObject):
    """`want(variante)` abre su vehículo en 3D, o repinta solo lo que haya cambiado, y avisa con `ready(variante, Car | None, error)`."""
    ready = Signal(str, object, str)

    def __init__(self, view):
        super().__init__(view)
        self.v = view
        self.cars: dict = {}
        self.sync = not view.ask                     # en las pruebas, sin hilos
        self.job: _Load | None = None
        self.queue: list[str] = []

    @property
    def busy(self) -> bool:
        return self.job is not None

    def want(self, vid: str) -> None:
        if vid not in self.queue:
            self.queue.append(vid)
        if self.job is None:
            self._next()

    def _next(self) -> None:
        if not self.queue or self.v.doc is None:
            self.queue = []
            return
        vid, pid, cfg = self.queue.pop(0), self.v.doc["id"], self.v.cfg
        self.v.save_now()                            # se lee del disco
        key, car = (pid, vid), self.cars.get((pid, vid))

        def work():
            from signage import stage3d as S3
            from signage import vehicle3d as V3
            c = car
            if c is None:
                c = V3.open_car(cfg, pid, vid)
            else:
                c.refresh()
            S3.dress(c)
            return c
        self.job = _Load(work, self)
        if self.sync:
            self.job.run()
            self._done(key)
        else:
            self.job.finished.connect(lambda: self._done(key))
            self.job.start()

    def _done(self, key) -> None:
        j, self.job = self.job, None
        if j is None:
            return
        self.cars = {k: c for k, c in self.cars.items() if k[0] == key[0]}         # de otros proyectos no se guarda nada
        if j.out is not None:
            self.cars[key] = j.out
        else:
            self.cars.pop(key, None)
        j.deleteLater()
        if self.v.doc is not None and self.v.doc["id"] == key[0]:
            self.ready.emit(key[1], j.out, j.err)
        if self.job is None:
            self._next()

    def stop(self) -> None:
        self.queue = []
        if self.job is not None:
            self.job.wait()
            self.job = None


class Group(QStackedWidget):
    """Varias páginas dentro de una misma sección de la navegación, con sus pestañas arriba de cada una."""

    def __init__(self, tabs: list[tuple[str, str]], go=None):
        super().__init__()
        self.go = go
        self.tabs = tabs
        self.of: dict[str, WorkPage] = {}

    def add(self, key: str, page: "WorkPage") -> "WorkPage":
        self.of[key] = page
        self.addWidget(page)
        add_tabs(page, self.tabs, key, self.go)
        return page


def add_tabs(page, tabs, mine: str, go) -> None:
    bar = QFrame()
    bar.setObjectName("segBar")
    h = QHBoxLayout(bar)
    h.setContentsMargins(2, 2, 2, 2)
    h.setSpacing(2)
    for key, label in tabs:
        b = QPushButton(label)
        b.setObjectName("seg")
        b.setCheckable(True)
        b.setChecked(key == mine)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda _=False, k=key, b=b, on=key == mine: (b.setChecked(on), go(k)))
        h.addWidget(b)
    page.head_row.insertWidget(1, bar, 0, Qt.AlignTop)


class WorkPage(VK.Page):
    """`need` = lo que hace falta para que la página tenga algo: "vehicle" o "sheet"."""

    def __init__(self, view, title: str, sub: str = "", need: str = "vehicle", picker: bool = True):
        super().__init__(title, sub)
        self.v, self.need = view, need
        self.lay.setContentsMargins(24, 18, 24, 16)
        self.lay.setSpacing(12)
        self.pick = None
        if picker:
            self.pick = QComboBox()
            self.pick.setMinimumWidth(170)
            self.pick.setToolTip("La propuesta que se está mirando")
            self.pick.activated.connect(lambda _i: self.v.activate_variant(self.pick.currentData()))
            self.head_row.addWidget(self.pick, 0, Qt.AlignTop)
        self.lack = QWidget()
        lv = QHBoxLayout(self.lack)
        lv.setContentsMargins(0, 0, 0, 0)
        self.lack_text = VK.note("", "empty")
        lv.addWidget(self.lack_text, 1)
        self.lack_go = VK.button("", "ghost")
        self.lack_go.clicked.connect(lambda: self.v.show_section(self._go))
        lv.addWidget(self.lack_go)
        self.add(self.lack)
        self.body = QWidget()
        self.add(self.body, 1)
        self.lay.setStretch(self.lay.count() - 1, 0)
        self.lay.setStretchFactor(self._cards, 1)
        self._go = "project"

    # --- qué hay
    @property
    def doc(self) -> dict | None:
        return self.v.doc

    @property
    def var(self) -> dict | None:
        return SM.active_variant(self.doc) if self.doc else None

    def lacking(self) -> tuple[str, str, str]:
        """(qué falta, texto del botón, sección) o ("", "", "")."""
        if self.doc is None:
            return "Abre o crea un proyecto para empezar.", "Ir a Panel", "panel"
        if self.v._project_vehicle() is None:
            return ("Este proyecto todavía no tiene vehículo." if not self.doc["vehicle"] else
                    "El vehículo del proyecto ya no está en el catálogo: vuelve a elegirlo."), "Elegir el vehículo", "vehicle"
        if self.need == "sheet" and not self.var["sheet"]:
            return f"«{self.var['name']}» todavía no tiene lámina: créala y pon el rótulo.", "Ir a Diseño", "design"
        if self.var["sheet"] and (bad := SH.damaged(self.v.cfg, self.doc, self.var)):
            return f"La lámina «{C.FACES[bad[0]]}» de «{self.var['name']}» está dañada y no se puede leer.", "Recuperarla en Diseño", "design"
        return "", "", ""

    def refresh(self) -> None:
        why, label, self._go = self.lacking()
        self.lack.setVisible(bool(why))
        self.body.setVisible(not why)
        self.lack_text.setText(why)
        self.lack_go.setText(label)
        if self.pick is not None:
            self.pick.setVisible(not why)
            self.pick.clear()
            for x in self.doc["variants"] if self.doc else []:
                self.pick.addItem(I.icon("lock", 14) if SM.is_locked(x) else QIcon(), x["name"], x["id"])
            if self.doc:
                self.pick.setCurrentIndex(self.pick.findData(self.doc["active_variant"]))
        if self._primary is not None:
            self._primary.setVisible(not why)
        if not why:
            self.fill_page()
        self.settle()

    def settle(self) -> None:
        """Coloca ya lo que se acaba de poner. Qt lo deja para unas vueltas después, y si en medio se monta la vista 3D (casi un segundo la
        primera vez) la página se queda ese rato pintada con el alto de antes: las tarjetas encima del vehículo y los avisos cortados."""
        if not self.isVisible() or self.body.isHidden() or self.body.layout() is None:
            return
        for w in self.body.findChildren(QWidget):
            if w.isHidden() and not w.isWindow() and not w.testAttribute(Qt.WA_WState_ExplicitShowHide):
                w.show()                                     # lo recién añadido no ocupa sitio hasta que se enseña
        self.body.updateGeometry()
        QCoreApplication.sendEvent(self.widget(), QEvent(QEvent.LayoutRequest))        # el alto de la hoja
        for w in (self.widget(), self.body):
            w.layout().activate()

    def fill_page(self) -> None:
        """Lo que hereda pinta aquí lo suyo: hay proyecto y lo que pide `need`."""
