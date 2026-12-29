"""«¿Abrir tus archivos con el Visor?»: se pregunta una vez, por formatos, y lo confirma la persona en Windows."""
from __future__ import annotations

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QStackedWidget, QVBoxLayout, QWidget

import theme as T
from settings_link import tr
from visor import assoc as A

QSS = f"""
QDialog {{ background: {T.SURFACE}; }}
QLabel {{ background: transparent; }}
QFrame#vGroup {{ background: {T.CHROME}; border: 1px solid {T.EDGE}; border-radius: 8px; }}
QFrame#vGroup[on="true"] {{ border-color: {T.ACCENT}; }}
QLabel#vStep {{ background: {T.ACCENT_FILL}; color: {T.WHITE}; border-radius: 11px; font-weight: 700; }}
QLabel#vChip {{ border: 1px solid {T.EDGE}; border-radius: 6px; padding: 5px 9px; color: {T.TEXT_SOFT}; }}
QLabel#vChip[on="true"] {{ border-color: {T.OK}; color: {T.OK}; }}
"""


def should_ask(store, reg=None) -> bool:
    """Una vez, y solo si el instalador ya ha puesto el Visor en Windows."""
    return store.value("asked") is None and A.registered(reg)


class Group(QFrame):
    def __init__(self, gid, name, text, on):
        super().__init__(objectName="vGroup")
        self.id = gid
        self.box = QCheckBox()
        self.box.setAccessibleName(f"{name}: {text}")
        self.box.toggled.connect(self._paint)
        a, b = QLabel(name, objectName="vName"), QLabel(text, objectName="vKey")
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(a)
        col.addWidget(b)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 9, 14, 9)
        lay.setSpacing(12)
        lay.addWidget(self.box)
        lay.addLayout(col, 1)
        self.setCursor(Qt.PointingHandCursor)
        self.box.setChecked(on)
        self._paint(on)

    def _paint(self, on):
        self.setProperty("on", bool(on))
        self.style().polish(self)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.box.toggle()


class FormatsDialog(QDialog):
    def __init__(self, parent=None, store=None, reg=None):
        super().__init__(parent)
        self.store, self.reg = store, reg
        self.setWindowTitle(A.NAME)
        self.setStyleSheet(QSS)
        self.setFixedWidth(520)
        self.pages = QStackedWidget()
        self.pages.addWidget(self._first())
        self.pages.addWidget(self._second())
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 24, 26, 20)
        lay.addWidget(self.pages)

    def _page(self, head, text):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        h, t = QLabel(head, objectName="vHead", wordWrap=True), QLabel(text, objectName="vText", wordWrap=True)
        lay.addWidget(h)
        lay.addWidget(t)
        return w, lay

    def _foot(self, lay, note, *buttons):
        row = QHBoxLayout()
        n = QLabel(note, objectName="vKey", wordWrap=True)
        row.addWidget(n, 1)
        for text, fn, main in buttons:
            b = QPushButton(text, objectName="primary" if main else "ghost")
            b.setDefault(main)
            b.clicked.connect(lambda _=False, f=fn: f())
            row.addWidget(b)
        lay.addStretch(1)
        lay.addSpacing(8)
        lay.addLayout(row)

    def _first(self):
        w, lay = self._page(tr("¿Abrir tus archivos con el Visor?"),
                            tr("Al hacer doble clic en Windows. Elige cuáles; los demás siguen como están."))
        now = A.chosen(self.reg) if A.registered(self.reg) else None
        self.groups = [Group(g, tr(n), tr(e), on if now is None else g in now) for g, n, e, _x, on in A.GROUPS]
        for g in self.groups:
            lay.addWidget(g)
        self._foot(lay, tr("Solo se pregunta una vez. Se cambia cuando quieras en Ajustes."),
                   (tr("Ahora no"), self.reject, False), (tr("Seguir"), self.go_on, True))
        return w

    def _second(self):
        w, lay = self._page(tr("Falta tu confirmación en Windows"),
                            tr("Windows no deja que un programa se ponga solo: tienes que elegirlo tú."))
        for i, s in enumerate((tr("Pulsa «Abrir los ajustes de Windows»."), tr("Busca cada tipo de archivo, púlsalo y elige PhootFlow Visor."),
                               tr("Vuelve aquí: te digo cuáles han quedado."))):
            row = QHBoxLayout()
            n = QLabel(str(i + 1), objectName="vStep", alignment=Qt.AlignCenter)
            n.setFixedSize(22, 22)
            row.addWidget(n)
            row.addWidget(QLabel(s, objectName="vText", wordWrap=True), 1)
            lay.addLayout(row)
        self.chips = {}
        for part in (A.GROUPS[:3], A.GROUPS[3:]):
            row = QHBoxLayout()
            for g, name, *_r in part:
                self.chips[g] = QLabel(tr(name), objectName="vChip")
                row.addWidget(self.chips[g])
            row.addStretch(1)
            lay.addLayout(row)
        self._foot(lay, tr("Sin hacerlo, también puedes usar «Abrir con» en cualquier archivo."),
                   (tr("Terminar"), self.accept, False), (tr("Abrir los ajustes de Windows"), A.open_settings, True))
        return w

    def picked(self) -> list[str]:
        return [g.id for g in self.groups if g.box.isChecked()]

    def go_on(self):
        self._asked()
        if not A.registered(self.reg):
            A.register(self.reg)
        A.choose(self.picked(), self.reg)
        if not self.picked():
            return self.accept()
        self.pages.setCurrentIndex(1)
        self.look()

    def look(self):
        """Lee qué ha elegido la persona en Windows."""
        got = A.outcome(self.picked(), self.reg)
        for g, chip in self.chips.items():
            name = next(tr(n) for i, n, *_r in A.GROUPS if i == g)
            chip.setVisible(g in got)
            chip.setText(("✓ " if got.get(g) else tr("Falta") + ": ") + name)
            chip.setProperty("on", bool(got.get(g)))
            chip.style().polish(chip)

    def _asked(self):
        if self.store is not None:
            self.store.setValue("asked", 1)

    def reject(self):
        self._asked()
        super().reject()

    def changeEvent(self, e):
        if e.type() == QEvent.ActivationChange and self.isActiveWindow() and self.pages.currentIndex() == 1:
            self.look()
        super().changeEvent(e)
