"""La mascota en pantalla (Qt), común a la bienvenida, Ajustes › Asistente y el asistente de Híbrido.

- `MascotView`: enseña una pose. Con un WebP/GIF animado lo reproduce con QMovie fotograma a fotograma (no carga el
  clip entero en memoria); con «reducir movimiento» de Windows, solo el primer fotograma. Sin archivos, la imagen fija;
  sin nada, una inicial sobre un círculo con el color de la mascota (así DIXI y VALLY ya se ven).
- `MascotCard`: tarjeta para elegir (nombre, lema, «Elegida» o «Animaciones en preparación»)."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QMovie, QPainter, QPixmap, QRadialGradient
from PySide6.QtWidgets import QFrame, QLabel, QSizePolicy, QVBoxLayout

import mascots as MS
import theme as T


def reduce_motion() -> bool:
    """Windows › Accesibilidad › Efectos de animación apagados (SPI_GETCLIENTAREAANIMATION)."""
    try:
        import ctypes
        v = ctypes.c_int(1)
        if ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(v), 0):
            return not bool(v.value)
    except Exception:
        pass
    return False


def placeholder(m: MS.Mascot, size: int) -> QPixmap:
    """Círculo con el color de la mascota y su inicial: lo que se ve mientras no hay animaciones instaladas."""
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    c = QColor(m.color if m else T.ACCENT)
    g = QRadialGradient(size, size * 0.8, size)
    g.setColorAt(0, c.lighter(130))
    g.setColorAt(1, c.darker(160))
    p.setBrush(g)
    p.setPen(Qt.NoPen)
    p.drawEllipse(int(size * 0.2), int(size * 0.2), int(size * 1.6), int(size * 1.6))
    f = QFont()
    f.setPixelSize(int(size * 0.9))
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor("#FFFFFF"))
    p.drawText(pm.rect(), Qt.AlignCenter, (m.name[:1] if m else "?").upper())
    p.end()
    pm.setDevicePixelRatio(2.0)
    return pm


class MascotView(QLabel):
    """Una pose de la mascota a `height` px de alto."""

    def __init__(self, mascot: MS.Mascot | None, height: int = 200, pose: str = "idle", parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignCenter)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.h = height
        self.sharp = False                  # con el marco nuevo: a los píxeles de la pantalla (125 y 150 %)
        self.movie: QMovie | None = None
        self.mascot = None
        self.pose = ""
        self.set_mascot(mascot, pose)

    def set_mascot(self, mascot: MS.Mascot | None, pose: str = "idle") -> None:
        self.mascot = mascot
        self.pose = ""
        self.show_pose(pose)

    def show_pose(self, pose: str, reverse: bool = False) -> None:
        if pose == self.pose:
            return
        self.pose = pose
        self._stop()
        path = self.mascot.media(pose) if self.mascot else ""
        if path:
            mv = QMovie(path)
            if mv.isValid() and mv.frameCount() != 1:
                mv.setCacheMode(QMovie.CacheNone)
                mv.jumpToFrame(0)
                fs = mv.currentImage().size()
                if fs.height() > 0:
                    px = round(self.h * self.ratio())
                    mv.setScaledSize(QSize(round(fs.width() * px / fs.height()), px))
                self.movie = mv
                self.play(mv)
                if not reduce_motion():
                    mv.start()
                return
            pm = QPixmap(path)
            if not pm.isNull():
                self._show(pm.scaledToHeight(round(self.h * self.ratio()), Qt.SmoothTransformation))
                return
        self.setPixmap(placeholder(self.mascot, self.h // 2))

    def ratio(self) -> float:
        return self.devicePixelRatioF() if self.sharp else 1.0

    def _show(self, pm: QPixmap) -> None:
        pm.setDevicePixelRatio(self.ratio())
        self.setPixmap(pm)

    def play(self, mv: QMovie) -> None:
        """Sin escala de pantalla la pinta la etiqueta, como siempre; con ella, fotograma a fotograma, para que no salga borrosa."""
        if self.ratio() == 1.0:
            self.setMovie(mv)
            return
        mv.frameChanged.connect(lambda _i: self._show(mv.currentPixmap()))
        self._show(mv.currentPixmap())

    def _stop(self) -> None:
        if self.movie is not None:
            self.movie.stop()
            self.setMovie(None)
            self.movie.deleteLater()
            self.movie = None

    def sizeHint(self):
        return QSize(self.h, self.h)


CARD_QSS = f"""
QFrame#mascotCard {{ background: {T.SURFACE}; border: 1px solid {T.LINE}; border-radius: 14px; }}
QFrame#mascotCard:hover {{ border-color: {T.FAINT}; }}
QFrame#mascotCard[on="true"] {{ border: 2px solid {T.ACCENT}; }}
QLabel#mcName {{ color: #FFFFFF; font-size: 16px; font-weight: 800; }}
QLabel#mcLead {{ color: {T.MUTED}; font-size: 12px; }}
QLabel#mcOn {{ color: {T.OK}; background: rgba(76,195,138,0.14); border-radius: 9px; padding: 1px 8px; font-size: 11px; }}
QLabel#mcPrep {{ color: {T.WARN}; background: rgba(232,176,74,0.15); border-radius: 9px; padding: 1px 8px;
    font-size: 11px; }}
"""


class MascotCard(QFrame):
    """Tarjeta de una mascota para elegirla. `chosen(id)` al pulsarla."""

    chosen = Signal(str)

    def __init__(self, mascot: MS.Mascot, on: bool = False, height: int = 200, compact: bool = False, parent=None):
        super().__init__(parent)
        from settings_link import tr
        self.mascot = mascot
        self.compact = compact
        self.setObjectName("mascotCard")
        self.setStyleSheet(CARD_QSS)
        self.setCursor(Qt.PointingHandCursor)
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 14, 14, 14)
        v.setSpacing(4)
        self.view = MascotView(mascot, height)
        v.addWidget(self.view, 1, Qt.AlignHCenter)
        self.name = QLabel(mascot.name)
        self.name.setObjectName("mcName")
        v.addWidget(self.name, 0, Qt.AlignHCenter if compact else Qt.AlignLeft)
        if not compact and mascot.tagline:
            lead = QLabel(tr(mascot.tagline))
            lead.setObjectName("mcLead")
            lead.setWordWrap(True)
            v.addWidget(lead)
        self.state = QLabel()
        v.addWidget(self.state, 0, Qt.AlignHCenter if compact else Qt.AlignLeft)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.setFixedWidth(150 if compact else 260)
        self.set_on(on)

    def set_on(self, on: bool) -> None:
        from settings_link import tr
        self.setProperty("on", on)
        self.style().unpolish(self)
        self.style().polish(self)
        if not self.mascot.complete:
            self.state.setObjectName("mcPrep")
            self.state.setText(tr("En preparación") if self.compact else tr("Animaciones en preparación"))
            self.state.setToolTip(tr("Animaciones en preparación: de momento se ve su inicial"))
        elif on:
            self.state.setObjectName("mcOn")
            self.state.setText(tr("Elegida"))
        else:
            self.state.setObjectName("mcLead")
            self.state.setText("")
        self.state.style().unpolish(self.state)
        self.state.style().polish(self.state)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.chosen.emit(self.mascot.id)
        super().mouseReleaseEvent(e)
