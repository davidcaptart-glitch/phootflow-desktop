"""El menú «Abrir en»: los módulos que valen para ese archivo y «Ver en su carpeta»."""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QAbstractButton, QFrame, QMessageBox, QPushButton, QVBoxLayout

import icons
import theme as T
from settings_link import tr

FOLDER = "folder"


def free(dests) -> dict[str, str]:
    """{módulo: qué sale limitado} de los que se abrirán en versión gratuita (D-284). Lo dice la licencia guardada en este
    equipo y solo se lee al abrir el menú: la foto no espera. Sin poder leerla no se afirma nada."""
    try:
        import entitlements
        import free_export as FE
        import license
        st = license.evaluate()                # sin red y sin escribir
        ent = entitlements.from_estado(st)
        nobody = st.codigo == "sin_licencia"   # se pide al pulsar; una caducada o sin comprobar no es «gratuita»
        return {d: FE.notice(d) or tr(TEXT) for d in dests if nobody or ent.limits(d)}
    except Exception:                          # noqa: BLE001 — el Visor funciona igual sin licencia
        return {}


TEXT = ("Se abre igual, en versión gratuita: lo que exportes sale sin marca, como mucho a 2048 px "
        "y sin imprenta ni taller. "
        "Si aún no tienes cuenta, se pide al pulsar «Abrir en».")


class Row(QAbstractButton):
    def __init__(self, dest: str, name: str, text: str, tag: str = ""):
        super().__init__()
        self.dest, self.text2, self.tag = dest, text, tag
        self.setText(name)
        self.setAccessibleName(". ".join(x for x in (name, text, tag) if x))
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        if dest == FOLDER:
            self.pm = icons.pixmap("folder", 20, T.TEXT_SOFT)
        else:
            import brand_icons
            self.pm = brand_icons.pixmap(dest, 28)

    def sizeHint(self):
        return QSize(330 if self.tag else 268, 54)

    def enterEvent(self, e):
        self.setFocus()
        super().enterEvent(e)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        if self.hasFocus() or self.isDown():
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.SURFACE_3))
            p.drawRoundedRect(QRectF(self.rect()), 6, 6)
        s = self.pm.deviceIndependentSize()
        p.drawPixmap(QPoint(round(26 - s.width() / 2), round((self.height() - s.height()) / 2)), self.pm)
        f = QFont(self.font())
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(T.TEXT_STRONG))
        p.drawText(QRectF(52, 9, self.width() - 60, 18), Qt.AlignVCenter, self.text())
        if self.tag:
            f.setPointSizeF(max(7.0, f.pointSizeF() - 1))
            p.setFont(f)
            w = p.fontMetrics().horizontalAdvance(self.tag) + 16
            r = QRectF(self.width() - w - 10, (self.height() - 22) / 2, w, 22)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.SURFACE_4))
            p.drawRoundedRect(r, 5, 5)
            p.setPen(QColor(T.TEXT_STRONG))
            p.drawText(r, Qt.AlignCenter, self.tag)
        p.setFont(self.font())
        p.setPen(QColor(T.MUTED))
        p.drawText(QRectF(52, 27, self.width() - 60, 18), Qt.AlignVCenter, self.text2)


class OpenMenu(QFrame):
    chosen = Signal(str)

    def __init__(self, parent, targets):
        super().__init__(parent, Qt.Popup)
        self.setObjectName("vMenu")
        self.setStyleSheet(f"QFrame#vMenu {{ background: {T.SURFACE}; border: 1px solid {T.EDGE}; }}")
        self.setAttribute(Qt.WA_DeleteOnClose)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(2)
        self.free = free([t[0] for t in targets])
        self.rows = [Row(d, n, tr(t), tr("Versión gratuita") if d in self.free else "") for d, n, t in targets] + [Row(FOLDER, tr("Ver en su carpeta"), tr("En el Explorador de Windows"))]
        for r in self.rows:
            r.clicked.connect(lambda _=False, d=r.dest: self._go(d))
            lay.addWidget(r)
        if self.free:
            b = QPushButton(tr("Ver qué incluye…"), objectName="flat")
            b.setFocusPolicy(Qt.NoFocus)
            b.clicked.connect(lambda _=False: self._explain())
            lay.addWidget(b, 0, Qt.AlignLeft)
        self.rows[0].setFocus()

    def _explain(self):
        box = QMessageBox(QMessageBox.Information, tr("Versión gratuita"), tr(TEXT), parent=self.parentWidget())
        box.setTextFormat(Qt.PlainText)
        box.setInformativeText("\n\n".join(dict.fromkeys(t for t in self.free.values() if t != tr(TEXT))))
        self.close()
        box.open()

    def _go(self, dest: str):
        self.close()
        self.chosen.emit(dest)

    def keyPressEvent(self, e):
        k = e.key()
        i = next((i for i, r in enumerate(self.rows) if r.hasFocus()), 0)
        if k in (Qt.Key_Up, Qt.Key_Down):
            self.rows[(i + (1 if k == Qt.Key_Down else -1)) % len(self.rows)].setFocus()
        elif k in (Qt.Key_Return, Qt.Key_Enter):
            self._go(self.rows[i].dest)
        else:
            super().keyPressEvent(e)

    def above(self, button) -> None:
        self.adjustSize()
        at = button.mapToGlobal(QPoint(button.width(), 0))
        self.move(at.x() - self.width(), at.y() - self.height() - 8)
        self.show()
