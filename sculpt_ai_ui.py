"""«Crear en 3D con IA» de SCULPT (lámina SculptIA, D-283): elegir la imagen, esperar, mirar lo que ha salido y quedárselo o no.

`Create` lleva el orden y el trabajo, que va en su propio hilo: mientras, se sigue esculpiendo o se cambia de módulo. Lo que se
enseña va en `Shade` (una tarjeta delante, con lo de atrás apagado) y en `Look` (la figura por delante y por detrás). La figura no
entra en el documento hasta «Quedármela y esculpir». El motor es `sculpt.ai`; nada sale del equipo y el modelo solo se descarga
si se pulsa «Descargar».
"""
from __future__ import annotations

import os
import threading
import time

import numpy as np
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QProgressBar, QPushButton, QToolButton, QVBoxLayout, QWidget

import brand_icons as BI
import settings_link as SL
import shell_inside_old as OLD
import sculpt_look as LK
import theme as T
from forms_panels import button, label
from forms_view import _Bg
from sculpt import ai as A
from sculpt import doc as D
from sculpt import mesh as M
from sculpt import progress as PG
from sculpt_canvas import ACCENT, SculptViewer

tr = SL.tr
IMAGES = "*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff"
IMAGE_EXT = tuple(x[1:] for x in IMAGES.split())
HEIGHT = 100.0                               # mm; se cambia después
TOP = 52                                     # la barra de arriba no se tapa
STEPS = ("Quitar el fondo", "Imaginar la figura", "Darle forma y alisarla", "Ponerle el color y comprobar que está cerrada")
AT = {"Sacar la forma": 2, "Limpiar la figura": 2, "Poner el color": 3}
QSS = f"""
QWidget#scShade {{ background: {LK.veil(T.INK, 158)}; }}
QFrame#scCard {{ background: {T.SURFACE}; border: 1px solid {T.EDGE_HOVER}; border-radius: 16px; }}
QLabel#scHead {{ color: {LK.STRONG}; font-size: 18px; font-weight: 700; }}
QLabel#scText {{ color: {T.TEXT_SOFT}; font-size: 13px; }}
QLabel#scNow {{ color: {LK.STRONG}; font-size: 14px; }}
QLabel#scDone {{ color: {T.TEXT_STRONG}; font-size: 14px; }}
QLabel#scWait {{ color: {T.MUTED}; font-size: 14px; }}
QLabel#scAmber {{ color: {T.WARN}; font-size: 15px; font-weight: 700; }}
QProgressBar#scBar {{ background: {T.SURFACE_3}; border: 0; border-radius: 4px; min-height: 8px; max-height: 8px; }}
QProgressBar#scBar::chunk {{ border-radius: 4px; background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {T.either(OLD.PINKS[0], 'ACCENT')}, stop:1 {T.either(OLD.VIOLETS[0], 'VIOLET')}); }}
QToolButton#scClose {{ border: 0; background: transparent; color: {T.MUTED}; font-size: 18px; min-width: 28px; min-height: 28px; }}
QToolButton#scClose:hover {{ color: {LK.STRONG}; }}
QWidget#scLook {{ background: {T.BG}; }}
QFrame#scCol {{ background: {T.SURFACE_2}; border-right: 1px solid {T.EDGE}; }}
QFrame#scRows {{ background: {T.SURFACE_2}; border: 1px solid {T.EDGE}; border-radius: 10px; }}
"""


EXTRA = f"""
QLabel#fmTitle {{ color: {LK.STRONG}; font-size: 14px; font-weight: 700; }}
QLabel#fmHint {{ color: {T.MUTED}; font-size: 11.5px; }}
"""


def size_text(n: float) -> str:
    return f"{n / 1e9:.1f}".replace(".", ",")


class Checker(QWidget):
    """Una imagen con transparencia sobre cuadros (o sola)."""

    def __init__(self, side: int = 0, plain: bool = False):
        super().__init__()
        self.im, self.plain = None, plain
        if side:
            self.setFixedSize(side, side)

    def put(self, rgba: np.ndarray | None) -> None:
        self.im = None
        if rgba is not None:
            a = np.clip(rgba * 255, 0, 255).astype(np.uint8) if rgba.dtype != np.uint8 else rgba
            a = np.ascontiguousarray(a)
            self.im = QImage(a.data, a.shape[1], a.shape[0], 4 * a.shape[1], QImage.Format_RGBA8888).copy()
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if not self.plain:
            path = QPainterPath()
            path.addRoundedRect(r, 12, 12)
            p.setClipPath(path)
            p.fillRect(r, QColor(T.SURFACE_2))
            for y in range(0, self.height(), 11):
                for x in range(11 * (y // 11 % 2), self.width(), 22):
                    p.fillRect(x, y, 11, 11, QColor(T.SURFACE_3))
        if self.im is not None:
            k = min((r.width() - 16) / self.im.width(), (r.height() - 16) / self.im.height())
            w, h = self.im.width() * k, self.im.height() * k
            p.drawImage(QRectF(r.center().x() - w / 2, r.center().y() - h / 2, w, h), self.im.scaledToWidth(
                max(1, round(w * self.devicePixelRatioF())), Qt.SmoothTransformation))
        if not self.plain:
            p.setClipping(False)
            p.setPen(QPen(QColor(T.EDGE), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r, 12, 12)
        p.end()


class _Cover(QWidget):
    """Tapa la zona de trabajo de SCULPT, debajo de la barra."""

    def __init__(self, view, name: str):
        super().__init__(view)
        self.setObjectName(name)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setStyleSheet(QSS + EXTRA)
        OLD.wear(self, "sculpt")                        # con el marco nuevo, su letra, sus medidas y el color de SCULPT
        self.hide()
        view.installEventFilter(self)

    def eventFilter(self, o, e) -> bool:
        if o is self.parent() and e.type() == QEvent.Resize:
            self.fit()
        return False

    def fit(self) -> None:
        self.setGeometry(0, TOP, self.parent().width(), max(0, self.parent().height() - TOP))


class Shade(_Cover):
    """Una tarjeta delante. `card(título, ancho)` da su columna; la de antes desaparece."""
    closed = Signal()

    def __init__(self, view):
        super().__init__(view, "scShade")
        self.box = None

    def card(self, title: str, width: int) -> QVBoxLayout:
        if self.box is not None:
            self.box.hide()
            self.box.deleteLater()
        f = self.box = QFrame(self)
        f.setObjectName("scCard")
        self.want = width
        lay = QVBoxLayout(f)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(16)
        h = QHBoxLayout()
        h.setSpacing(12)
        ic = QLabel()
        ic.setPixmap(BI.pixmap("sculpt", 30))
        h.addWidget(ic)
        h.addWidget(label(title, "scHead", False), 1)
        x = QToolButton()
        x.setObjectName("scClose")
        x.setText("×")
        x.setToolTip(tr("Cerrar"))
        x.setAccessibleName(tr("Cerrar"))
        x.clicked.connect(self.closed)
        h.addWidget(x)
        lay.addLayout(h)
        return lay

    def open(self) -> None:
        self.fit()
        self.show()
        self.raise_()
        self.box.show()
        self.setFocus()

    def fit(self) -> None:
        super().fit()
        if self.box is not None:
            w = min(self.want, self.width() - 24)
            self.box.setFixedWidth(w)
            self.box.layout().activate()
            h = max(self.box.sizeHint().height(), self.box.heightForWidth(w))
            self.box.resize(w, min(h, self.height() - 16))
            self.box.move((self.width() - w) // 2, max(8, (self.height() - self.box.height()) // 2))

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key_Escape:
            self.closed.emit()
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter):
            b = self.box.findChild(QPushButton, "primary")
            if b is not None and b.isEnabled():
                b.click()
        else:
            super().keyPressEvent(e)

    def mousePressEvent(self, e) -> None:
        e.accept()                               # lo de atrás no se toca

    def wheelEvent(self, e) -> None:
        e.accept()


class Turn(SculptViewer):
    """Una figura para mirarla: se gira y se acerca, y no se elige nada."""
    cad = False

    def __init__(self):
        super().__init__()
        self.cube = False
        self.symmetry = None
        self.set_option("grid", False)
        self.set_option("shadows", False)       # sin la sombra del pelo en la cara: aquí se mira el color

    def _click(self, *_a) -> None:
        pass


class Dot(QWidget):
    """Cómo va un paso: hecho, en marcha o por hacer."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(18, 18)
        self.state = 0

    def put(self, state: int) -> None:
        if state != self.state:
            self.state = state
            self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(3, 3, 12, 12)
        if self.state == 2:
            p.setPen(QPen(QColor(T.OK), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPolyline([QPointF(3, 9.5), QPointF(7, 13.5), QPointF(15, 4.5)])
        else:
            c = QColor(OLD.tone(self, ACCENT) if self.state else T.FAINT)
            p.setPen(QPen(c, 1.6))
            p.drawEllipse(r)
            if self.state:
                p.setBrush(c)
                p.drawPie(r, 90 * 16, 180 * 16)
        p.end()


class Switch(QCheckBox):
    """Un interruptor."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(36, 22)
        self.setCursor(Qt.PointingHandCursor)

    def hitButton(self, _at) -> bool:
        return True

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(LK.STRONG), 1) if self.hasFocus() else Qt.NoPen)
        p.setBrush(QColor(OLD.tone(self, ACCENT) if self.isChecked() else T.EDGE))
        p.drawRoundedRect(QRectF(1, 1, 34, 20), 10, 10)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.WHITE))
        p.drawEllipse(QRectF(18 if self.isChecked() else 4, 4, 14, 14))
        p.end()


class Look(_Cover):
    """Tu imagen, la figura por delante y por detrás, y lo que se puede elegir antes de quedársela."""

    def __init__(self, view, pic: dict, got: dict, file: str, buttons: tuple):
        self.v0, self.cols = view, []
        super().__init__(view, "scLook")
        self.got, self._made, self._busy, self._new = got, {}, False, False
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        c = QFrame()
        c.setObjectName("scCol")
        v = QVBoxLayout(c)
        v.setContentsMargins(18, 16, 14, 16)
        v.setSpacing(3)
        v.addWidget(label("Tu imagen", "scBig", False))
        v.addWidget(label(file, "fmHint"))
        im = Checker(plain=True)
        im.put(pic["rgba"])
        v.addWidget(im, 1)
        row.addWidget(c, 27)
        self.front, self.back = Turn(), Turn()
        for w, t, sub, name in ((self.front, "Por delante", "Parecida a tu imagen" if got["fit"] > A.FITS else "No se parece del todo a tu imagen", "scBig"),
                                (self.back, "Por detrás", "Se lo ha inventado la IA: tu imagen no lo enseña", "scAmber")):
            w.setMinimumWidth(120)
            lay = QVBoxLayout(w)
            lay.setContentsMargins(18, 16, 14, 16)
            lay.setSpacing(3)
            for x in (label(t, name, False), label(sub, "fmHint")):
                x.setAttribute(Qt.WA_TransparentForMouseEvents)
                lay.addWidget(x)
            lay.addStretch(1)
            row.addWidget(w, 40)
        self.tip = QLabel(tr("Arrastra para girar las dos a la vez y mira también los lados"), self)
        self.tip.setObjectName("fmSay")
        self.tip.setAttribute(Qt.WA_TransparentForMouseEvents)
        side = QFrame()
        side.setObjectName("fmSide")
        side.setFixedWidth(330)
        v = QVBoxLayout(side)
        v.setContentsMargins(15, 14, 15, 14)
        v.setSpacing(10)
        v.addWidget(label("¿Te la quedas?", "fmTitle", False))
        v.addWidget(label("Todavía no está en tu figura. Puedes ajustarla o dejarla.", "scText"))
        v.addWidget(label("ANTES DE QUEDÁRTELA", "fmLbl", False))
        self.on = {}
        fits = got["fit"] > A.FITS
        for k, t, sub in (("front", "Tu dibujo en el frente", "Pone tu imagen por delante, nítida, tal como es" if fits else
                           "La figura no encaja bien con tu imagen: por delante lleva los colores de la IA"),
                          ("smooth", "Alisar", "Quita los escalones que deja la IA")):
            g = QGridLayout()
            g.setHorizontalSpacing(10)
            g.setVerticalSpacing(1)
            s = self.on[k] = Switch()
            s.setAccessibleName(tr(t))
            s.setChecked(k == "smooth" or fits)
            s.setEnabled(k == "smooth" or fits)
            s.toggled.connect(lambda _on: self.show_it())
            g.addWidget(s, 0, 0, 2, 1, Qt.AlignTop)
            g.addWidget(label(t, "scBig", False), 0, 1)
            g.addWidget(label(sub, "fmHint"), 1, 1)
            g.setColumnStretch(1, 1)
            v.addLayout(g)
        v.addWidget(label("CÓMO HA SALIDO", "fmLbl", False))
        p, t = got["pos"][True], got["tri"]
        rows = QFrame()
        rows.setObjectName("scRows")
        g = QGridLayout(rows)
        g.setContentsMargins(12, 10, 12, 10)
        for i, (a, b) in enumerate((("Alto", f"{np.ptp(p[:, 1]):.0f} mm"), ("Malla", f"{len(t):,} ".replace(",", ".") + tr("triángulos")),
                                    ("Cerrada", tr("Sí") if M.closed(t) else tr("No")), ("Piezas", tr("Una sola") if got["many"] == 1 else str(got["many"])))):
            g.addWidget(label(a, "fmHint", False), i, 0)
            g.addWidget(label(b, "scBig", False), i, 1, Qt.AlignRight)
        v.addWidget(rows)
        v.addWidget(label("El alto lo cambias después, cuando quieras.", "fmHint"))
        for n in got["notes"]:
            v.addWidget(label(n + ".", "fmHint"))
        v.addStretch(1)
        for text, fn, first in buttons:
            b = button(text, fn, "", first)
            b.setFixedHeight(38 if first else 32)
            v.addWidget(b)
        row.addWidget(side)
        self.side = v
        self.cols = [(w.layout(), w.layout().contentsMargins()) for w in (c, self.front, self.back, side)]
        for a, b in ((self.front, self.back), (self.back, self.front)):
            a.cameraChanged.connect(lambda _i, a=a, b=b: self._turn(a, b))

    def _aside(self) -> None:
        """Nada pegado a los grupos del marco: ni a los de arriba ni a los de abajo."""
        import shell_frame_tasks as FT
        import shell_rename as SRN
        fc, up, low = SRN._frame(self.v0), 0, 0
        if fc is not None and (d := next((x for x in FT.decks(fc.shell) if x.view is self.v0), None)) is not None:
            at = self.mapTo(d.host, QPoint(0, 0)).y()
            up = max(0, d.area()["top"] - at + 8)
            low = fc.low + 14
        for w, m in self.cols:                                            # con el marco apagado, las suyas de siempre
            w.setContentsMargins(m.left(), max(m.top(), up), m.right(), max(m.bottom(), low))

    def choice(self) -> tuple[bool, bool]:
        return self.on["front"].isChecked(), self.on["smooth"].isChecked()

    def show_it(self) -> None:
        k, first = self.choice(), not self._made
        if k not in self._made:
            m = self._made[k] = D.Model(D.new_doc())
            m.add_models(A.layer(self.got, *k))
        for w in (self.front, self.back):
            w.show_model(self._made[k], first)
        if first:
            c = self._cam(self.front)
            c.yaw, c.pitch = 0.0, 4.0
            for w in (self.front, self.back):
                w.fit(w.layout3d.main)
            self._turn(self.front, self.back)

    @staticmethod
    def _cam(w):
        return w.layout3d.cams[w.layout3d.main]

    def _turn(self, a, b) -> None:
        x, y = self._cam(a), self._cam(b)
        y.yaw, y.pitch, y.dist = x.yaw + 180, x.pitch, x.dist
        y.target = x.target * [-1, 1, -1]        # lo que se lleva a un lado por delante, por detrás va al otro
        b.update()

    def fit(self) -> None:
        super().fit()
        import sculpt_windows as WN
        new = WN.fits(self.parent())
        self._aside()
        if self._new != new:                                             # una vez: la pieza común la retoca después
            self._new = new
            self.tip.setStyleSheet(WN.say_css() if new else "")
        self.tip.ensurePolished()
        self.tip.resize(self.tip.fontMetrics().horizontalAdvance(self.tip.text()) + 36, self.tip.sizeHint().height())
        a = self.width() - 330
        left = a * 27 // 107
        self.tip.move(left + (a - left - self.tip.width()) // 2, self.height() - self.tip.height() - 34)
        self.tip.raise_()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        QTimer.singleShot(200, self, self.fit)                           # con su letra ya puesta: si no, la frase de abajo se cortaba

    def done(self) -> None:
        self.hide()
        for w in (self.front, self.back):
            w.release_gl()
        self.parent().removeEventFilter(self)
        self.deleteLater()


class Create(QObject):
    """El orden de todo: una imagen, una figura en marcha como mucho y una esperando respuesta como mucho."""

    def __init__(self, view):
        super().__init__(view)
        self.v = view
        self.shade, self.look = Shade(view), None
        self.shade.closed.connect(self._close)
        self.path, self.raw, self.pic, self.got = "", None, None, None
        self.job = ""                            # «figure» o «model» mientras se trabaja
        self.cancel = threading.Event()
        self.bg = _Bg(self)
        self.bg.step.connect(self._progress)
        self._where = 1
        self._v = 0.0
        self._turn = 0                           # de qué imagen es lo que se está leyendo
        self._t0 = self._step0 = 0.0
        self._tick = QTimer(self, interval=1000, timeout=self._clock)
        self._note = None
        self._news = self._pill = None           # lo que falta por decir fuera de SCULPT y el aviso que lo dice
        self._shape = ()

    # ------------------------------------------------------------------ enseñar y esconder
    def _keys(self, on: bool) -> None:
        """Con algo delante, los atajos de esculpir no hacen nada."""
        for s in self.v.shortcuts:
            s.setEnabled(on)
        self.v.ui.bar.setEnabled(on)

    def _open(self) -> None:
        self._keys(False)
        self.shade.open()

    def _hide(self) -> None:
        self.shade.hide()
        self._keys(self.look is None)
        (self.look or self.v.viewer).setFocus()

    def _close(self) -> None:
        """La × y Esc: lo que está en marcha sigue; lo demás se cierra."""
        self._hide()
        self._float()

    def _buttons(self, lay, *rows, text: str = "") -> None:
        h = QHBoxLayout()
        h.setSpacing(10)
        if text:
            h.addWidget(label(text, "fmHint"), 1)
        else:
            h.addStretch(1)
        for t, fn, first in rows:
            b = button(t, fn, "", first)
            b.setFixedHeight(36)
            h.addWidget(b)
        lay.addLayout(h)

    def ask(self, title: str, text: str, *rows) -> None:
        """Una tarjeta con una frase y sus botones."""
        lay = self.shade.card(title, 470)
        lay.addWidget(label(text, "scText"))
        self._buttons(lay, *rows)
        self._open()

    # ------------------------------------------------------------------ elegir la imagen
    def start(self, path: str = "") -> None:
        if self.job:
            (self._show_job if self.job == "figure" else self._show_down)()
            return
        if self.got is not None and not path:    # ya hay una esperando respuesta
            self.open_look()
            return
        path = path or self.v._open_path(tr("Una imagen para crear la figura"), f"{tr('Imágenes')} ({IMAGES})")
        if path:
            self._leave_look()
            self.path = path
            self.choose()

    def choose(self) -> None:
        lay = self.shade.card("Crear en 3D con IA", 900)
        row = QHBoxLayout()
        row.setSpacing(26)
        c = QVBoxLayout()
        c.setSpacing(10)
        self.view = Checker(min(380, max(200, self.v.height() - TOP - 220)))
        c.addWidget(self.view)
        h = QHBoxLayout()
        h.addWidget(label(os.path.basename(self.path) if len(os.path.basename(self.path)) < 28 else os.path.basename(self.path)[:25] + "…", "scBig", False))
        self.dims = label("", "fmHint", False)
        h.addWidget(self.dims)
        h.addStretch(1)
        h.addWidget(button("Cambiar…", self._other))
        c.addLayout(h)
        self.cut = QCheckBox(tr("Quitar el fondo"))
        self.cut.setChecked(True)
        self.cut.setToolTip(tr("Sin quitarlo, la IA toma toda la imagen por la figura"))
        self.cut.toggled.connect(lambda _on: self._read())
        c.addWidget(self.cut)
        c.addStretch(1)
        row.addLayout(c)
        d = QVBoxLayout()
        d.setSpacing(8)
        d.addWidget(label("SALE MEJOR SI LA IMAGEN TIENE", "fmLbl", False))
        for t in ("Una sola figura, entera y de frente.", "Los brazos separados del cuerpo.", "Mejor un dibujo o un objeto sencillo que una escena."):
            d.addWidget(label("•  " + tr(t), "scText"))
        d.addSpacing(4)
        f = QFrame()
        f.setObjectName("fmNote")
        n = QVBoxLayout(f)
        n.setContentsMargins(12, 10, 12, 10)
        n.setSpacing(3)
        n.addWidget(label("Lo de detrás se lo inventa la IA", "scAmber", False))
        n.addWidget(label("En tu imagen solo se ve el frente. La espalda y los lados serán una suposición: míralos antes de quedártela.", "scText"))
        d.addWidget(f)
        d.addSpacing(4)
        d.addWidget(label("QUÉ VAS A TENER", "fmLbl", False))
        d.addWidget(label("Una base para esculpir, no una figura terminada. Sale en una sola pieza y los detalles pequeños se pierden.", "scText"))
        d.addSpacing(4)
        d.addWidget(label("DÓNDE SE HACE", "fmLbl", False))
        d.addWidget(label("En tu equipo, sin gastar crédito. La imagen no sale de aquí. Alrededor de un minuto.", "scText"))
        self.warn = label("", "fmHint")
        d.addWidget(self.warn)
        d.addStretch(1)
        h = QHBoxLayout()
        h.addStretch(1)
        self.go = button("Crear la figura", self.create, "", True)
        for b in (button("Cancelar", self._close), self.go):
            b.setFixedHeight(38)
            h.addWidget(b)
        d.addLayout(h)
        row.addLayout(d, 1)
        lay.addLayout(row)
        self._open()
        self._read()

    def _other(self) -> None:
        p = self.v._open_path(tr("Una imagen para crear la figura"), f"{tr('Imágenes')} ({IMAGES})")
        if p:
            self._leave_look()
            self.path = p
            self.choose()

    def _read(self) -> None:
        """La imagen sin fondo, tal como la verá la IA."""
        self._turn += 1
        turn, path, cut, box = self._turn, self.path, self.cut.isChecked(), self.shade.box
        self.pic = None
        self.go.setEnabled(False)
        self.warn.setText(tr("Mirando la imagen…"))

        def end(got, err):
            if turn != self._turn or box is not self.shade.box:
                return
            if err is not None:
                if isinstance(err, A.NoFigure):
                    self._no_figure()
                else:
                    self.ask("Esa imagen no vale", tr(str(err)) + ".", ("Cerrar", self._close, False), ("Elegir otra imagen…", self._other, True))
                return
            self.pic = got
            self.view.put(got["rgba"])
            self.dims.setText("{} × {} px".format(*got["size"]))
            self.warn.setText(" ".join(tr(n) + "." for n in got["notes"]))
            self.go.setEnabled(True)
            self.shade.fit()
        self.bg.run(lambda: A.picture(path, cut), end)

    def _no_figure(self) -> None:
        self.ask("No encuentra una figura", "En esta imagen no distingo una figura suelta. Prueba con otra en la que se vea entera, o quítale antes el fondo en EDITS.",
                 *self._to("Abrir en EDITS", "edits", self.path), ("Elegir otra imagen…", self._other, True))

    def _to(self, text: str, env: str, ref) -> tuple:
        """El botón de seguir en otro módulo, si estamos dentro de PhootFlow."""
        if self.v.shell is None or not hasattr(self.v.shell, "open_in"):
            return ()
        return ((text, lambda: (self._close(), self.v.shell.open_in(env, ref, "sculpt", True)), False),)

    # ------------------------------------------------------------------ el modelo
    def create(self) -> None:
        if self.pic is None or self.job:
            return
        if not A.model_ready():
            self.ask("Antes de la primera vez", tr("Hace falta descargar el modelo de IA: {n} GB, una sola vez. Después funciona sin internet.").format(n=size_text(A.MODEL_SIZE)),
                     ("Ahora no", self._close, False), ("Descargar", self.download, True))
            return
        self.got = None
        self._begin("figure")
        pic = self.pic

        def watch(v, name):
            if self.cancel.is_set():
                raise PG.Cancelled
            self.bg.progress(v, name)

        def go():
            with PG.watching(watch):
                return A.make(pic, HEIGHT)
        self._show_job()
        self.bg.run(go, self._made)

    def _begin(self, job: str) -> None:
        self.job, self._where, self._v, self._news = job, 1, 0.0, None
        self.cancel.clear()
        self._t0 = self._step0 = time.monotonic()
        self._tick.start()

    def _end(self) -> None:
        self.job = ""
        self._float()
        self.tell_shell()

    def download(self) -> None:
        self._begin("model")
        self._done = 0

        def said(done, total):
            if self.cancel.is_set():
                raise PG.Cancelled
            self._done = done
            self.bg.progress(done / total, "")

        def end(_got, err):
            self._end()
            if isinstance(err, PG.Cancelled):
                return
            self._tell("El modelo de IA no se ha descargado" if err is not None else "El modelo de IA ya está descargado")
            if err is not None:
                self.ask("La descarga no ha acabado", str(err), ("Cerrar", self._close, False), ("Volver a intentarlo", self.download, True))
            elif not self.shade.isHidden() and self.pic is not None:
                self.create()
            else:
                self.v.ui.say("Ya está el modelo: puedes crear la figura")
        self._show_down()
        self.bg.run(lambda: A.ensure_model(said), end)

    def _show_down(self) -> None:
        lay = self.shade.card("Mientras se descarga", 470)
        lay.addWidget(label("Puedes seguir trabajando.", "scText"))
        self.bar = self._bar(lay)
        self.left = label("", "fmHint", False)
        lay.addWidget(self.left)
        self._buttons(lay, ("Seguir trabajando", self._close, False), ("Cancelar", self.stop, False))
        self._open()
        self._clock()

    @staticmethod
    def _bar(lay) -> QProgressBar:
        b = QProgressBar()
        b.setObjectName("scBar")
        b.setTextVisible(False)
        b.setRange(0, 1000)
        lay.addWidget(b)
        return b

    # ------------------------------------------------------------------ creándola
    def _show_job(self) -> None:
        lay = self.shade.card("Creando la figura en tu equipo", 760)
        row = QHBoxLayout()
        row.setSpacing(24)
        im = Checker(230)
        im.put(self.pic["rgba"])
        row.addWidget(im)
        c = QVBoxLayout()
        c.setSpacing(13)
        self.rows = []
        for t in STEPS:
            h = QHBoxLayout()
            h.setSpacing(12)
            w = (Dot(), label(t, "scWait", False), label("", "fmHint", False))
            h.addWidget(w[0])
            h.addWidget(w[1])
            h.addStretch(1)
            h.addWidget(w[2])
            c.addLayout(h)
            self.rows.append(w)
        c.addSpacing(4)
        self.bar = self._bar(c)
        self.left = label("", "scText", False)
        c.addWidget(self.left)
        c.addStretch(1)
        row.addLayout(c, 1)
        lay.addLayout(row)
        self._buttons(lay, ("Seguir trabajando", self._close, False), ("Cancelar", self.stop, False), text="Puedes seguir en otro módulo: te aviso al acabar.")
        self._open()
        self._clock()

    def _progress(self, v: float, name: str) -> None:
        if not self.job:
            return
        self._v = max(self._v, v)
        i = AT.get(name, 1)
        if i > self._where:
            self._where, self._step0 = i, time.monotonic()
        self._clock()

    def seconds_left(self) -> int | None:
        went = time.monotonic() - self._t0
        return None if self._v < 0.04 or went < 3 else round(went * (1 - self._v) / self._v)

    def _clock(self) -> None:
        self.tell_shell()
        if not self.job:
            if self._news is None:
                self._tick.stop()
            return
        if self.shade.isVisible():
            self.bar.setValue(round(1000 * self._v))
            if self.job == "model":
                self.left.setText(f"{size_text(self._done)} {tr('de')} {size_text(A.MODEL_SIZE)} GB")
            else:
                for i, (dot, text, sec) in enumerate(self.rows):
                    now = i == self._where
                    dot.put(2 if i < self._where else int(now))
                    name = "scDone" if i < self._where else "scNow" if now else "scWait"
                    if text.objectName() != name:
                        text.setObjectName(name)
                        text.style().unpolish(text)
                        text.style().polish(text)
                    sec.setText(f"{round(time.monotonic() - self._step0)} s" if now else "")
                n = self.seconds_left()
                self.left.setText("" if n is None else tr("Ya casi está") if n < 4 else tr("Quedan unos {n} segundos").format(n=n) if n < 120
                                      else tr("Quedan unos {n} minutos").format(n=round(n / 60)))
        elif self._note is not None and self.job:
            self._note.setText(self._short())

    def stop(self) -> None:
        self.cancel.set()
        self._hide()
        self.v.ui.say("Cancelado: todo queda como estaba")

    def _made(self, got, err) -> None:
        seen = not self.shade.isHidden()         # la tarjeta sigue puesta, aunque delante haya otro módulo
        self._end()
        if isinstance(err, PG.Cancelled) or self.cancel.is_set():
            return
        if err is None:
            self.got = got
            if seen and self.v.isVisible():
                self.open_look()
            else:
                if seen:
                    self._hide()
                self._float()
                self._tell("Tu figura ya está hecha", "Verla")
            return
        self._tell("No se ha podido crear tu figura")
        if isinstance(err, MemoryError):
            self.ask("El equipo se queda corto", tr("Hacen falta unos {n} GB de memoria libre y ahora hay {m}. Cierra algún programa y vuelve a intentarlo. No se ha perdido nada.")
                     .format(n=f"{A.NEEDS_GB:.1f}".replace(".", ","), m=f"{A.free_gb():.1f}".replace(".", ",")),
                     ("Cerrar", self._close, False), ("Volver a intentarlo", self.create, True))
        elif isinstance(err, A.NoFigure):
            self.ask("No ha salido nada que valga", "La IA no ha conseguido una figura entera. Prueba con otra imagen, o dibújala por capas en VECTOR y dale volumen aquí.",
                     *self._to("Abrir VECTOR", "vector", None), ("Elegir otra imagen…", self._other, True))
        else:
            self.ask("No se ha podido crear la figura", str(err), ("Cerrar", self._close, False), ("Volver a intentarlo", self.create, True))

    # ------------------------------------------------------------------ mientras se hace otra cosa
    def _short(self) -> str:
        if self.job == "model":
            return f"{tr('Descargando el modelo de IA')} · {round(100 * self._v)} %"
        n = self.seconds_left()
        return tr("Creando la figura") + (f" · {tr('quedan unos')} {n} s" if n else "")

    def _float(self) -> None:
        """El aviso pequeño del lienzo: lo que está en marcha o la figura que espera."""
        ui = self.v.ui
        on = (bool(self.job) or self.got is not None) and self.look is None and not self.shade.isVisible()
        if self._note is None and on:
            f = self._frame = QFrame(self.v.viewer)
            f.setObjectName("fmFloat")
            h = QHBoxLayout(f)
            h.setContentsMargins(14, 5, 6, 5)
            self._note = label("", "fmBody", False)
            h.addWidget(self._note)
            self._see = button("Ver", self.start)
            h.addWidget(self._see)
            ui.extra.append(f)
        if self._note is not None:
            self._note.setText(self._short() if self.job else tr("Tu figura ya está hecha"))
            self._frame.setVisible(on)
            self._frame.raise_()
            ui.place()

    def _tell(self, text: str, act: str = "Ver") -> None:
        self._news = None if self.v.isVisible() else (tr(text), act)
        self.tell_shell()

    def tell_shell(self) -> None:
        """Con otro módulo delante: cómo va o cómo ha acabado, junto a las pestañas. Si ya hay otro aviso, espera a que se quite."""
        tabs = getattr(self.v.shell, "tabs", None)
        if not hasattr(tabs, "set_notice"):
            return
        if self.v.isVisible():
            self._news = None
        say = None
        if not self.v.isVisible():
            running = "Descargando el modelo de IA" if self.job == "model" else "Creando tu figura"
            say = (f"{tr(running)} · {min(99, int(100 * self._v))} %", "Ver") if self.job else self._news
        box = tabs._notice_box
        mine = self._pill is not None and box.count() > 0 and box.itemAt(0).widget() is self._pill
        if say is None:
            if mine:
                tabs.set_notice(None)
            self._pill = None
        elif mine and (len(say[0]), say[1]) == self._shape:   # solo cambia el número: el botón sigue siendo el mismo
            self._said.setText(say[0])
        elif mine or not box.count():
            from shell_bars import ElidedLabel
            w = self._pill = QWidget()
            h = QHBoxLayout(w)
            h.setContentsMargins(0, 0, 0, 0)
            self._said = ElidedLabel(say[0])                  # con poco sitio se acorta: la ventana no crece
            self._said.setObjectName("muted")
            h.addWidget(self._said)
            h.addWidget(button(say[1], self._see_it))
            self._shape = len(say[0]), say[1]
            tabs.set_notice(w)

    def _see_it(self) -> None:
        """«Ver»: a SCULPT, con lo que está en marcha, la figura o lo que ha fallado delante."""
        if self.v.shell.switch("sculpt") is not False:
            self.tell_shell()
            if self.job or self.got is not None and self.look is None:
                self.start()

    # ------------------------------------------------------------------ mirarla
    def open_look(self) -> None:
        self.shade.hide()
        self._leave_look(keep=True)
        self.look = Look(self.v, self.pic, self.got, os.path.basename(self.path), (
            ("Quedármela y esculpir", self.keep, True), ("Probar con otra imagen…", self._other, False), ("Descartar", self.drop, False)))
        self._keys(False)
        self.look.fit()
        self.look.show()
        self.look.raise_()
        self.look.setFocus()
        self.look.show_it()
        self._float()

    def _leave_look(self, keep: bool = False) -> None:
        if self.look is not None:
            self.look.done()
            self.look = None
        if not keep:
            self.got = None
        self._keys(True)

    def drop(self) -> None:
        self._leave_look()
        self._float()

    def keep(self) -> None:
        if self.v.busy:
            self.v.ui.say("Espera un momento: aún está calculando")
            return
        if self.v.model.doc["parts"]:
            self.ask("Ya hay una figura abierta", "¿Dónde la pongo?", ("En una figura nueva", lambda: self._take(True), False), ("Como otra parte", lambda: self._take(False), True))
        else:
            self._take(False)

    def _take(self, fresh: bool) -> None:
        d = A.layer(self.got, *self.look.choice())
        name = os.path.splitext(os.path.basename(self.path))[0].replace("_", " ").strip() or tr("Figura")
        L = d["layers"][0]
        L["name"] = name[:1].upper() + name[1:200]
        L["own"]["ai"]["image"] = os.path.basename(self.path)
        self._hide()
        self._leave_look()
        self._float()
        if fresh:
            self.v.new_doc()
        self.v.add_created(d, L["name"])

    def shutdown(self) -> None:
        self.cancel.set()
        if self.look is not None:
            self.look.done()
            self.look = None
