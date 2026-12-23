"""La ventana del Visor (lámina aprobada, D-284): la foto o el modelo, una barra abajo y nada más. Solo mira."""
from __future__ import annotations

import html
import os
import sys

from PySide6.QtCore import QPoint, QRectF, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QStackedWidget,
                               QToolButton, QVBoxLayout, QWidget)

import icons
import theme as T
from settings_link import tr
from visor import files as F
from visor.canvas import Canvas
from visor.loader import Loader

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
WAIT_MS = 350                                  # antes de enseñar «Abriendo…»: lo rápido no parpadea

QSS = f"""
QWidget#visor, QWidget#vBar {{ background: {T.CHROME}; }}
QLabel#vName {{ color: {T.TEXT_STRONG}; font-weight: 600; }}
QLabel#vLook, QLabel#vKey {{ color: {T.MUTED}; background: transparent; }}
QLabel#vValue {{ color: {T.TEXT}; background: transparent; }}
QWidget#vBar QPushButton {{ background: transparent; border: 1px solid transparent; border-radius: 6px; padding: 6px 10px; color: {T.TEXT_SOFT}; }}
QWidget#vBar QPushButton:hover {{ background: {T.SURFACE_3}; color: {T.TEXT_STRONG}; }}
QWidget#vBar QPushButton:focus {{ border-color: {T.VIOLET_LIGHT}; }}
QWidget#vBar QPushButton:checked {{ background: {T.SURFACE_3}; border-color: {T.ACCENT}; color: {T.TEXT_STRONG}; }}
QWidget#vBar QPushButton:disabled {{ color: {T.FAINT}; }}
QWidget#vBar QPushButton#primary {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {T.ACCENT}, stop:1 {T.VIOLET}); color: {T.WHITE};
                                    font-weight: 600; padding: 7px 14px; }}
QLabel#vZoom {{ color: {T.TEXT_STRONG}; font-weight: 600; }}
QToolButton#vArrow {{ background: {T.SURFACE}; border: 1px solid {T.EDGE}; border-radius: 21px; }}
QToolButton#vArrow:hover {{ background: {T.SURFACE_3}; border-color: {T.EDGE_HOVER}; }}
QToolButton#vArrow:focus {{ border-color: {T.VIOLET_LIGHT}; }}
QFrame#vData {{ background: {T.SURFACE}; border-left: 1px solid {T.LINE}; }}
QLabel#vPill {{ background: {T.SURFACE}; border: 1px solid {T.EDGE}; border-radius: 6px; padding: 6px 11px; color: {T.TEXT}; }}
QLabel#vPill[warn="true"] {{ border-color: {T.WARN}; color: {T.WARN}; }}
QLabel#vHead {{ color: {T.TEXT_STRONG}; font-size: 14pt; font-weight: 600; background: transparent; }}
QLabel#vText {{ color: {T.TEXT_SOFT}; background: transparent; }}
"""


def dress(app) -> None:
    app.setApplicationName("PhootFlow Visor")
    app.setStyle("Fusion")
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark)        # los botones de Windows, claros sobre oscuro
    app.setStyleSheet(T.QSS + QSS)
    app.setWindowIcon(QIcon(os.path.join(ASSETS, "icon.ico")))
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PhootFlow.Visor")


def settings() -> QSettings:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return QSettings(os.path.join(base, "PhootFlow", "visor.ini"), QSettings.IniFormat)


def tint(win) -> None:
    """La cabecera es la de Windows (se arrastra, se acopla y la lee un lector de pantalla), con el color de PhootFlow."""
    if sys.platform != "win32" or QGuiApplication.platformName() != "windows":
        return
    import ctypes
    c = QColor(T.CHROME)
    v = ctypes.c_uint(c.red() | c.green() << 8 | c.blue() << 16)
    ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(int(win.winId())), 35, ctypes.byref(v), 4)     # solo Windows 11


class Spinner(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(56, 56)
        self.angle = 0
        self.timer = QTimer(self, interval=30, timeout=self._turn)

    def _turn(self):
        self.angle = (self.angle - 9) % 360
        self.update()

    def showEvent(self, _e):
        self.timer.start()

    def hideEvent(self, _e):
        self.timer.stop()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(6, 6, 44, 44)
        p.setPen(QPen(QColor(T.EDGE), 4))
        p.drawEllipse(r)
        p.setPen(QPen(QColor(T.ACCENT), 4, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(r, self.angle * 16, 90 * 16)


class Card(QWidget):
    """Lo que se dice en lugar de la foto: cargando, dañado, falta un motor o nada abierto."""

    def __init__(self):
        super().__init__(objectName="visor")
        self.icon, self.spin = QLabel(alignment=Qt.AlignCenter), Spinner()
        self.head = QLabel(objectName="vHead", alignment=Qt.AlignCenter)
        self.text = QLabel(objectName="vText", alignment=Qt.AlignHCenter | Qt.AlignTop, wordWrap=True)
        self.text.setFixedWidth(430)
        self.row = QHBoxLayout()
        lay = QVBoxLayout(self)
        lay.setSpacing(14)
        lay.addStretch(1)
        for w in (self.icon, self.spin, self.head, self.text):
            lay.addWidget(w, 0, Qt.AlignHCenter)
        lay.addLayout(self.row)
        lay.addStretch(1)

    def tell(self, icon: str, color: str, head: str, text: str, buttons=()):
        """buttons = [(texto, función)…]; el primero es el principal si lleva un tercero verdadero."""
        while self.row.count():
            it = self.row.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()
        self.icon.setVisible(bool(icon))
        self.spin.setVisible(not icon)
        if icon:
            self.icon.setPixmap(icons.pixmap(icon, 64, color))
        self.head.setText(head)
        self.text.setText(text)
        self.text.setFixedHeight(self.text.heightForWidth(self.text.width()))
        self.row.addStretch(1)
        for name, fn, *main in buttons:
            b = QPushButton(name, objectName="primary" if main and main[0] else "ghost")
            b.clicked.connect(lambda _=False, f=fn: f())
            self.row.addWidget(b)
        self.row.addStretch(1)


class DataPanel(QFrame):
    def __init__(self):
        super().__init__(objectName="vData")
        self.setFixedWidth(290)
        self.head = QLabel(objectName="vName")
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(14)
        self.grid.setVerticalSpacing(11)
        self.grid.setColumnStretch(1, 1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 18, 14, 14)
        lay.setSpacing(14)
        lay.addWidget(self.head)
        lay.addLayout(self.grid)
        lay.addStretch(1)

    def put(self, title: str, rows):
        self.head.setText(title)
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        for i, (k, v) in enumerate(rows):
            a, b = QLabel(k, objectName="vKey"), QLabel(objectName="vValue", wordWrap=True)
            b.setTextFormat(Qt.PlainText)      # viene de dentro del archivo: nunca como HTML
            b.setText(v.replace("\\", "\\\u200b"))   # una ruta larga puede partir por las barras
            b.setToolTip(html.escape(v))
            self.grid.addWidget(a, i, 0, Qt.AlignTop)
            self.grid.addWidget(b, i, 1, Qt.AlignTop)


class Window(QWidget):
    def __init__(self, client=None, store: QSettings | None = None):
        super().__init__(objectName="visor")
        self.store = store or settings()
        self.paths, self.at, self.path, self.kind = [], 0, "", ""
        self.rows, self.shown, self.note, self.res = [], None, "", None
        self.space = None                      # el 3D se carga con el primer modelo
        self.loader = Loader(self, client)
        tint(self)
        self.setMinimumSize(560, 380)
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self._build()
        L = self.loader
        L.image.connect(self._image)
        L.patch.connect(lambda n, r: n == L.token and self.canvas.set_patch(r["img"], r["box"]))
        L.model.connect(self._model)
        L.data.connect(self._data)
        L.failed.connect(self._failed)
        L.stays.connect(self._stays)
        self._wait = QTimer(self, singleShot=True, interval=WAIT_MS, timeout=self._waiting)
        geo = self.store.value("geometry")
        if geo is None or not self.restoreGeometry(geo):
            s = QGuiApplication.primaryScreen().availableSize()
            self.resize(min(1240, int(s.width() * .8)), min(800, int(s.height() * .85)))
        self._empty()
        self.setFocus()

    # ------------------------------------------------------------------ montar
    def _btn(self, text="", icon="", tip="", fn=None, check=False) -> QPushButton:
        b = QPushButton(text)
        if icon:
            b.setIcon(icons.icon(icon, 16, T.TEXT_SOFT))
            b.setIconSize(QSize(16, 16))
        b.setToolTip(tip)
        b.setAccessibleName(text or tip)
        b.setCheckable(check)
        b.setFocusPolicy(Qt.TabFocus)
        if fn:
            b.clicked.connect(lambda _=False: fn())
        return b

    def _build(self):
        self.canvas, self.card, self.stack = Canvas(), Card(), QStackedWidget()
        for w in (self.canvas, self.card):
            self.stack.addWidget(w)
        self.panel = DataPanel()
        self.panel.hide()
        self.bar = QWidget(objectName="vBar")
        self.bar.setFixedHeight(52)
        self.look = QLabel(tr("Solo mirar"), objectName="vLook")
        self.look.setToolTip(tr("El Visor nunca cambia el archivo ni su carpeta"))
        self.lock = QLabel()
        self.lock.setPixmap(icons.pixmap("lock", 15, T.MUTED))
        self.minus = self._btn(icon="minus", tip=tr("Alejar (−)"), fn=lambda: self.canvas.step(-1))
        self.zoom = QLabel(objectName="vZoom", alignment=Qt.AlignCenter)
        self.zoom.setMinimumWidth(72)
        self.plus = self._btn(icon="plus", tip=tr("Acercar (+)"), fn=lambda: self.canvas.step(1))
        self.fit_b = self._btn(tr("Encajar"), tip=tr("Ver la foto entera (0)"), fn=self.fit, check=True)
        self.one = self._btn("100 %", tip=tr("Un píxel de la foto en uno de la pantalla (1)"), fn=lambda: self.canvas.set_zoom(1.0) or self._bar(), check=True)
        self.full_b = self._btn(icon="expand", tip=tr("Pantalla completa (F)"), fn=self.toggle_full)
        self.data_b = self._btn(tr("Datos"), "info", tr("Datos del archivo (I)"), self.toggle_data, True)
        self.open_b = self._btn(tr("Abrir en"), "chev_up", tip=tr("Seguir con este archivo en PhootFlow"), fn=self.open_menu)
        self.open_b.setObjectName("primary")
        self.open_b.setIcon(icons.icon("chev_up", 14, T.WHITE))
        self.open_b.setLayoutDirection(Qt.RightToLeft)
        left, mid, right = QHBoxLayout(), QHBoxLayout(), QHBoxLayout()
        self.left, self.mid = left, mid
        for lay, ws in ((left, (self.lock, self.look)), (mid, (self.minus, self.zoom, self.plus, self.fit_b, self.one, self.full_b)),
                        (right, (self.data_b, self.open_b))):
            lay.setSpacing(6)
            for w in ws:
                lay.addWidget(w)
        left.addStretch(1)
        right.insertStretch(0, 1)
        lay = QHBoxLayout(self.bar)
        lay.setContentsMargins(14, 0, 12, 0)
        lay.addLayout(left, 1)
        lay.addLayout(mid)
        lay.addLayout(right, 1)
        mid_row = QHBoxLayout()
        mid_row.setSpacing(0)
        mid_row.addWidget(self.stack, 1)
        mid_row.addWidget(self.panel)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addLayout(mid_row, 1)
        root.addWidget(self.bar)
        self.arrows = []
        for name, text, n in (("back", tr("Anterior (←)"), -1), ("play", tr("Siguiente (→)"), 1)):
            b = QToolButton(self, objectName="vArrow")
            b.setIcon(QIcon(_chevron(n)))
            b.setIconSize(QSize(20, 20))
            b.setFixedSize(42, 42)
            b.setToolTip(text)
            b.setAccessibleName(text)
            b.setFocusPolicy(Qt.TabFocus)
            b.clicked.connect(lambda _=False, k=n: self.go(k))
            self.arrows.append(b)
        self.pill = QLabel(self, objectName="vPill")
        self.pill.setTextFormat(Qt.PlainText)
        self.pill.hide()
        self.canvas.zoomed.connect(self._bar)
        self.canvas.wantDetail.connect(lambda box, px: self.loader.detail(self.path, box, px))

    # ------------------------------------------------------------------ abrir y pasar
    def open(self, path: str):
        self.paths = F.siblings(path)
        self.at = F.index_of(self.paths, path)
        self._load()

    def go(self, n: int):
        if len(self.paths) > 1:
            self.at = (self.at + n) % len(self.paths)
            self._load()

    def _load(self):
        self.path = self.paths[self.at]
        self.kind = F.kind_of(self.path)
        self.rows, self.shown, self.note, self.res = [], None, "", None
        self.setWindowTitle(f"{os.path.basename(self.path)}   {self.at + 1} {tr('de')} {len(self.paths)}")
        self._say("")
        self.loader.open(self.path)
        self._wait.start()
        self._panel()
        self._bar()

    def _waiting(self):
        if self.shown is None:
            space = self.kind in F.SPACE
            self._tell("", "", tr("Abriendo…"), tr("Puede tardar unos segundos. Se puede cancelar o pasar al siguiente mientras tanto.") if space else "",
                       [(tr("Cancelar"), self.cancel)])

    def cancel(self):
        self.loader.cancel()
        self._wait.stop()
        self.shown = "card"
        self._tell("x", T.MUTED, tr("Cancelado"), "", [(tr("Volver a abrirlo"), self._load)])

    def _empty(self):
        self.shown = "card"
        self.setWindowTitle("PhootFlow Visor")
        self._tell("image", T.MUTED, tr("Abre un archivo"), tr("Fotos, RAW, SVG y modelos 3D. También puedes soltarlo aquí."),
                   [(tr("Elegir un archivo…"), self.choose, True)])

    def choose(self):
        exts = " ".join("*" + e for e in sorted(F.ALL))
        p, _f = QFileDialog.getOpenFileName(self, tr("Abrir un archivo"), "", f"{tr('Lo que abre el Visor')} ({exts})")
        if p:
            self.open(p)

    def _tell(self, *a):
        self.card.tell(*a)
        self.stack.setCurrentWidget(self.card)
        self._bar()

    # ------------------------------------------------------------------ lo que llega del lector
    def _image(self, n, r):
        if n != self.loader.token:
            return
        self._wait.stop()
        keep = self.shown == "image"
        self.shown = "image"
        self.res = r["full"]
        self.canvas.set_image(r["levels"], r["full"], self.kind == "svg", keep)
        self.stack.setCurrentWidget(self.canvas)
        if self.kind == "svg":
            w, h = (f"{v:g}" for v in (round(r["full"][0], 1), round(r["full"][1], 1)))
            self._say(f"{w} × {h} px · {tr('se ve nítido a cualquier tamaño')}" if not r["note"] else r["note"], bool(r["note"]))
        else:
            self._say(tr("Cargando la foto completa…") if r["stage"] == "quick" and self.kind == "raw" else r["note"], bool(r["note"]))
        self._panel()
        self._bar()

    def _stays(self, n, _code):
        if n == self.loader.token and self.canvas.levels:
            im = self.canvas.levels[0]
            self._say(f"{tr('Vista previa de la cámara')} · {im.width()} × {im.height()} px", True,
                      tr("Aún no sé revelar este RAW: se ve la foto pequeña que lleva dentro."))

    def _failed(self, n, code, detail):
        if n != self.loader.token:
            return
        self._wait.stop()
        self.shown = "card"
        head, text = F.Unreadable(code, detail).words()
        nxt = [(tr("Siguiente ›"), lambda: self.go(1))] if len(self.paths) > 1 else []
        if code == "engine":
            self._tell("folder", T.WARN, head, text, nxt)
        else:
            self._tell("warn", T.DANGER, head, text, nxt)

    def _model(self, n, r):
        pass

    def _data(self, n, rows):
        if n == self.loader.token:
            self.rows = rows
            self._panel()

    # ------------------------------------------------------------------ alrededor
    def _say(self, text: str, warn=False, tip=""):
        self.pill.setText(text)
        self.pill.setToolTip(tip)
        if self.pill.property("warn") != warn:
            self.pill.setProperty("warn", warn)
            self.pill.style().polish(self.pill)
        self.pill.setVisible(bool(text))
        self._place()

    def _panel(self):
        if self.panel.isHidden() or not self.path:
            return
        rows = [(tr(a), b) for a, b in self.rows]
        if self.res and self.kind != "svg":
            rows.append((tr("Tamaño"), f"{self.res[0]} × {self.res[1]} px"))
        try:
            size = F.size_text(os.path.getsize(self.path))
        except OSError:
            size = ""
        kind = "RAW " if self.kind == "raw" else ""
        rows += [(tr("Archivo"), f"{kind}{F.ext_of(self.path)[1:].upper()} · {size}"), (tr("Carpeta"), os.path.dirname(self.path))]
        self.panel.put({"svg": tr("Datos del dibujo"), "mesh": tr("Datos del modelo"), "solid": tr("Datos de la pieza")}.get(self.kind, tr("Datos de la foto")), rows)

    def _bar(self):
        img = self.shown == "image"
        z = self.canvas.zoom
        for b in (self.minus, self.plus, self.fit_b, self.one):
            b.setEnabled(img)
        self.zoom.setText("" if not img else tr("Encajada") if z is None else f"{z * 100:.0f} %")
        self.fit_b.setChecked(img and z is None)
        self.one.setChecked(img and z is not None and abs(z - 1) < 1e-6)
        self.data_b.setEnabled(bool(self.path))
        self.open_b.setEnabled(bool(self.path))
        for a in self.arrows:
            a.setVisible(len(self.paths) > 1)
        self._place()

    def _place(self):
        s = self.stack.geometry()
        y = s.y() + s.height() // 2 - 21
        self.arrows[0].move(s.x() + 14, y)
        self.arrows[1].move(s.right() - 55, y)
        self.pill.adjustSize()
        self.pill.move(s.x() + 14, s.bottom() - self.pill.height() - 13)
        for w in (*self.arrows, self.pill):
            w.raise_()

    def resizeEvent(self, _e):
        QTimer.singleShot(0, self._place)

    def fit(self):
        self.canvas.set_zoom(None)
        self._bar()

    def toggle_data(self):
        self.panel.setVisible(self.panel.isHidden())
        self.data_b.setChecked(not self.panel.isHidden())
        self._panel()
        self.layout().activate()
        self._place()

    def toggle_full(self):
        full = not self.isFullScreen()
        if full:
            self._was_max = self.isMaximized()
        self.bar.setVisible(not full)
        if full:
            self.showFullScreen()
        else:
            self.showMaximized() if getattr(self, "_was_max", False) else self.showNormal()

    def open_menu(self):
        pass

    # ------------------------------------------------------------------ teclado y soltar
    def keyPressEvent(self, e):
        k = e.key()
        if k == Qt.Key_Escape:
            self.toggle_full() if self.isFullScreen() else self.close()
        elif k in (Qt.Key_Left, Qt.Key_PageUp):
            self.go(-1)
        elif k in (Qt.Key_Right, Qt.Key_PageDown, Qt.Key_Space):
            self.go(1)
        elif k in (Qt.Key_F, Qt.Key_F11):
            self.toggle_full()
        elif k == Qt.Key_I and self.path:
            self.toggle_data()
        elif k == Qt.Key_O and e.modifiers() & Qt.ControlModifier:
            self.choose()
        elif self.shown == "image" and k in (Qt.Key_Plus, Qt.Key_Equal):
            self.canvas.step(1)
        elif self.shown == "image" and k == Qt.Key_Minus:
            self.canvas.step(-1)
        elif self.shown == "image" and k == Qt.Key_1:
            self.canvas.set_zoom(1.0)
        elif k == Qt.Key_0:
            self.fit()
        else:
            super().keyPressEvent(e)

    def _dropped(self, e) -> str:
        return next((u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile() and F.kind_of(u.toLocalFile())), "")

    def dragEnterEvent(self, e):
        if self._dropped(e):
            e.setDropAction(Qt.CopyAction)     # nunca mover: el Explorador borraría el original
            e.accept()

    def dropEvent(self, e):
        p = self._dropped(e)
        if p:
            e.setDropAction(Qt.CopyAction)
            e.accept()
            self.open(p)

    # ------------------------------------------------------------------ cerrar
    def closeEvent(self, e):
        if not self.isFullScreen():
            self.store.setValue("geometry", self.saveGeometry())
        self.shut()
        super().closeEvent(e)

    def shut(self):
        if not getattr(self, "_shut", False):
            self._shut = True
            self._wait.stop()
            self.loader.close()


def _chevron(n: int) -> QPixmap:
    pm = QPixmap(40, 40)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(T.TEXT_STRONG), 3.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPolyline([QPoint(20 - 5 * n, 9), QPoint(20 + 6 * n, 20), QPoint(20 - 5 * n, 31)])
    p.end()
    pm.setDevicePixelRatio(2)
    return pm
