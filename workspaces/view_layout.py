"""Distribución aprobada de los espacios (docs/estilo_comun.md §6), piezas de `workspaces.view_kit.WorkspaceFrame`.

Cada espacio la pide; el que no pide nada queda como siempre (secciones a la izquierda y la página):
- `RouteBar`: recorrido numerado arriba (propuesta C). No guarda nada: pinta las filas de `frame.nav`, que sigue siendo
  la navegación de verdad, así que `go`, `set_enabled`, `add_planned` y `unlock` valen igual.
- `ItemStrip`: tira de elementos (diseños, logotipos, momentos…) a la izquierda de la zona de trabajo.
- `PropsPanel`: propiedades a la derecha, con los datos del proyecto y el «Siguiente paso» siempre a la vista.
- `Sides`: qué lados se ven en cada página, plegarlos (`fold_panel`, con Tab) y, si la ventana es estrecha, plegarlos
  solos para que la zona de trabajo no baje de `work_min`; al ensanchar vuelven.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton,
                               QScrollArea, QSizePolicy, QStyle, QStyledItemDelegate, QVBoxLayout, QWidget)

import fold_panel as FP
import icons as I
import theme as T

STRIP_WIDTH = 196
PROPS_WIDTH = 264
WORK_MIN = 620          # lo menos que se deja a la zona de trabajo antes de plegar un lado
ID_ROLE = Qt.UserRole
SUB_ROLE = Qt.UserRole + 1
WARN_ROLE = Qt.UserRole + 2
THUMB_H = 84


def _ink(color: str) -> QColor:
    """Tinta que se lee sobre ese color."""
    from workspaces.view_kit import contrast
    return QColor(T.CHROME if contrast(T.CHROME, color) >= contrast(T.WHITE, color) else T.WHITE)


# ------------------------------------------------------------------ recorrido
class Step(QAbstractButton):
    """Un paso: círculo con su número (✓ si está hecho, candado si aún no existe) y su nombre."""

    def __init__(self, text: str, number: int, color: str, badge: QPixmap | None = None, parent=None):
        super().__init__(parent)
        self.setText(text)
        self.number, self.color, self.badge = number, color, badge
        self.done = self.locked = self.compact = self.keyboard = False
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setAccessibleName(text)

    def _font(self) -> QFont:
        f = QFont(self.font())
        f.setBold(self.isChecked() or self.badge is not None)
        return f

    def _bold_width(self) -> int:
        f = QFont(self.font())
        f.setBold(True)                         # siempre en negrita: al elegirlo no baila lo de al lado
        return QFontMetrics(f).horizontalAdvance(self.text())

    def sizeHint(self) -> QSize:
        icon = 16 if self.locked else 22
        if self.compact and not self.isChecked():
            return QSize(icon + 8, 32)
        return QSize(icon + 7 + self._bold_width() + 8, 32)

    minimumSizeHint = sizeHint

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on, live = self.isChecked(), self.isEnabled()
        cy = self.height() / 2
        size = 16 if self.locked else 22
        box = QRectF(4, cy - size / 2, size, size)
        if self.badge is not None:
            p.drawPixmap(box.toRect(), self.badge)
        elif self.locked:
            p.drawPixmap(box.toRect(), I.icon("lock", 16).pixmap(16, 16))
        else:
            fill = QColor(self.color) if on else QColor(T.OK) if self.done and live else None
            p.setPen(Qt.NoPen if fill else QPen(QColor(T.EDGE_HOVER if live else T.LINE), 1))
            p.setBrush(fill or Qt.NoBrush)
            p.drawEllipse(box.adjusted(0.5, 0.5, -0.5, -0.5))
            f = QFont(self.font())
            f.setBold(True)
            p.setFont(f)
            p.setPen(_ink(self.color if on else T.OK) if fill else QColor(T.MUTED if live else T.FAINT))
            p.drawText(box, Qt.AlignCenter, "✓" if self.done and live and not on else str(self.number))
        if self.sizeHint().width() > size + 12:
            hot = on or (live and self.underMouse())
            p.setFont(self._font())
            p.setPen(QColor(T.TEXT_STRONG if hot or self.badge is not None else T.MUTED if live else T.FAINT))
            p.drawText(QRectF(4 + size + 7, 0, self.width(), self.height()), Qt.AlignVCenter | Qt.AlignLeft, self.text())
        if self.hasFocus() and self.keyboard:
            p.setPen(QPen(QColor(self.color), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 2.5, -0.5, -2.5), 6, 6)
        p.end()

    def focusInEvent(self, e):
        self.keyboard = e.reason() in (Qt.TabFocusReason, Qt.BacktabFocusReason)
        super().focusInEvent(e)

    def event(self, e):
        if e.type() in (QEvent.Enter, QEvent.Leave):
            self.update()
        return super().event(e)


class _Dash(QWidget):
    """La raya entre dos pasos; se encoge antes que los nombres."""

    def __init__(self):
        super().__init__()
        self.setMinimumWidth(6)
        self.setMaximumWidth(24)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(0, self.height() // 2, self.width(), 1, QColor(T.EDGE))
        p.end()


class RouteBar(QFrame):
    """Las secciones en fila y numeradas. Si no caben, los pasos no elegidos se quedan en su número."""

    def __init__(self, frame, color: str, badge: QPixmap | None):
        super().__init__()
        self.frame, self.color, self.badge = frame, color, badge
        self.setObjectName("wsHeader")
        self.setFixedHeight(42)
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(10, 4, 10, 4)
        self.row.setSpacing(4)
        self.steps: dict[str, Step] = {}
        self.done: set[str] = set()
        m = frame.nav.model()
        for sig in (m.rowsInserted, m.dataChanged):
            sig.connect(lambda *_: self.sync())
        frame.nav.currentRowChanged.connect(lambda _r: self._check())

    def minimumSizeHint(self) -> QSize:
        return QSize(200, 42)                   # nunca agranda la ventana

    def sync(self) -> None:
        """Rehace los pasos con lo que diga la navegación."""
        fr = self.frame
        keys = fr.keys()
        if len(keys) != fr.nav.count():         # la fila ya está pero su clave aún no: `add_page` avisa después
            return
        if list(self.steps) != keys:
            while self.row.count():
                w = self.row.takeAt(0).widget()
                if w is not None:
                    w.hide()
                    w.deleteLater()
            self.steps = {}
            for n, key in enumerate(keys):
                s = Step("", n, self.color, self.badge if key == "panel" else None, self)
                s.clicked.connect(lambda _on=False, k=key: self._go(k))
                if n:
                    self.row.addWidget(_Dash(), 1)
                self.row.addWidget(s)
                self.steps[key] = s
            self.row.addStretch(3)
        for n, key in enumerate(keys):
            it, s = fr.nav.item(n), self.steps[key]
            s.locked = fr.is_locked(key)
            s.setText(it.data(ID_ROLE + 2) if s.locked else it.text())     # sin «Próximamente» debajo
            s.setEnabled(bool(it.flags() & Qt.ItemIsEnabled))
            s.done = key in self.done
            s.setToolTip(it.toolTip() or s.text())
        self._check()

    def _go(self, key: str) -> None:
        self.frame.go(key)
        self._check()                           # pulsar el que ya estaba no lo apaga

    def _check(self) -> None:
        cur = self.frame.nav.currentRow()
        for n, s in enumerate(self.steps.values()):
            s.setChecked(n == cur)
        self._fit()

    def set_done(self, key: str, on: bool) -> None:
        (self.done.add if on else self.done.discard)(key)
        if key in self.steps:
            self.steps[key].done = on
            self.steps[key].update()

    def _fit(self) -> None:
        for compact in (False, True):
            for s in self.steps.values():
                s.compact = compact and s.badge is None
            need = 20 + sum(s.sizeHint().width() + 4 for s in self.steps.values()) + 10 * max(0, len(self.steps) - 1)
            if need <= self.width():
                break
        for s in self.steps.values():
            s.updateGeometry()
            s.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()


# ------------------------------------------------------------------ tira
class _CardDelegate(QStyledItemDelegate):
    def __init__(self, color: str, parent=None):
        super().__init__(parent)
        self.color = color

    def sizeHint(self, _opt, idx) -> QSize:
        return QSize(100, THUMB_H + (48 if idx.data(SUB_ROLE) else 32))

    def paint(self, p, opt, idx):
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(opt.rect).adjusted(3, 3, -3, -3)
        on = bool(opt.state & QStyle.State_Selected)
        p.setPen(QPen(QColor(self.color), 1.4) if on else Qt.NoPen)
        p.setBrush(QColor(T.SURFACE_3 if on or opt.state & QStyle.State_MouseOver else T.SURFACE_2))
        p.drawRoundedRect(r, 8, 8)
        ic = idx.data(Qt.DecorationRole)
        if isinstance(ic, QIcon) and not ic.isNull():
            ic.paint(p, r.adjusted(8, 6, -8, 0).toRect().adjusted(0, 0, 0, -(r.toRect().height() - THUMB_H)))
        text = QRectF(r.x() + 8, r.y() + THUMB_H, r.width() - 16, 18)
        p.setFont(opt.font)
        p.setPen(QColor(T.TEXT_STRONG if on else T.TEXT))
        p.drawText(text, Qt.AlignVCenter, opt.fontMetrics.elidedText(idx.data(Qt.DisplayRole) or "", Qt.ElideRight,
                                                                    int(text.width())))
        if idx.data(SUB_ROLE):
            p.setPen(QColor(T.WARN if idx.data(WARN_ROLE) else T.MUTED))
            p.drawText(text.translated(0, 17), Qt.AlignVCenter,
                       opt.fontMetrics.elidedText(idx.data(SUB_ROLE), Qt.ElideRight, int(text.width())))
        p.restore()


class ItemStrip(QFrame):
    """Los elementos del espacio, siempre a la vista. No guarda nada del documento: se le dan con `set_items`."""
    picked = Signal(str)        # se ha elegido otro (con el ratón o el teclado, nunca al rellenarla)
    opened = Signal(str)        # doble clic
    menuAsked = Signal(str, QPoint)

    def __init__(self, title: str, color: str, add=None, add_tip: str = "Añadir", empty: str = ""):
        super().__init__()
        self.setObjectName("wsNavPane")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.QSS = f"QFrame#wsNavPane {{ background: {T.SURFACE}; border-right: 1px solid {T.LINE}; }}"
        self.setStyleSheet(self.QSS)
        import shell_inside_old as OLD
        OLD.wear(self)
        self.setFixedWidth(STRIP_WIDTH)
        v = QVBoxLayout(self)
        v.setContentsMargins(8, 6, 8, 8)
        v.setSpacing(4)
        self.head = QHBoxLayout()
        self.head.setSpacing(2)
        self.title = QLabel(title)
        self.title.setObjectName("cardTitle")
        self.head.addWidget(self.title, 1)
        self.b_add = None
        if add is not None:
            self.b_add = QPushButton()
            self.b_add.setObjectName("flat")
            self.b_add.setIcon(I.icon("plus", 16))
            self.b_add.setFixedSize(28, 26)
            self.b_add.setToolTip(add_tip)
            self.b_add.setAccessibleName(add_tip)
            self.b_add.clicked.connect(lambda: add())
            self.head.addWidget(self.b_add)
        v.addLayout(self.head)
        self.list = QListWidget()
        self.list.setObjectName("wsStrip")
        self.list.setStyleSheet("QListWidget#wsStrip { background: transparent; border: none; outline: 0; }")
        self.list.setItemDelegate(_CardDelegate(color, self.list))
        self.list.setMouseTracking(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.setAccessibleName(title)
        self.list.currentItemChanged.connect(lambda it, _old: it is not None and self.picked.emit(it.data(ID_ROLE)))
        self.list.itemDoubleClicked.connect(lambda it: self.opened.emit(it.data(ID_ROLE)))
        self.list.customContextMenuRequested.connect(self._menu)
        v.addWidget(self.list, 1)
        self.empty = QLabel(empty)
        self.empty.setObjectName("muted")
        self.empty.setWordWrap(True)
        self.empty.setAlignment(Qt.AlignTop)
        v.addWidget(self.empty, 1)
        self.empty.hide()

    def set_items(self, items, current: str = "") -> None:
        """`items` = [(id, nombre, detalle, QIcon | QPixmap | None[, aviso])]. No emite `picked`."""
        self.list.blockSignals(True)
        try:
            pos = self.list.verticalScrollBar().value()
            self.list.clear()
            for iid, name, sub, pic, *rest in items:
                it = QListWidgetItem(name)
                it.setData(ID_ROLE, iid)
                it.setData(SUB_ROLE, sub)
                it.setData(WARN_ROLE, bool(rest and rest[0]))
                it.setToolTip(name + (f"\n{sub}" if sub else ""))
                if pic is not None:
                    it.setIcon(pic if isinstance(pic, QIcon) else QIcon(pic))
                self.list.addItem(it)
                if iid == current:
                    self.list.setCurrentItem(it)
            self.list.verticalScrollBar().setValue(pos)
        finally:
            self.list.blockSignals(False)
        has = self.list.count() > 0
        self.list.setVisible(has or not self.empty.text())
        self.empty.setVisible(not has and bool(self.empty.text()))
        self._resized()

    def _resized(self) -> None:
        if self.parentWidget() is not None:
            self.parentWidget().updateGeometry()

    def tall(self) -> int:
        n = self.list.count()
        body = sum(self.list.sizeHintForRow(i) for i in range(n)) + 2 * self.list.frameWidth() + 6 if n else self.empty.heightForWidth(STRIP_WIDTH - 16) + 8
        return max(self.head.sizeHint().height(), 26) + body + 18

    def set_bare(self, on: bool) -> None:
        """Sin fondo ni borde propios: los pone el marco que flota."""
        self.setStyleSheet("QFrame#wsNavPane { background: transparent; border: 0; }" if on else self.QSS)

    def set_current(self, iid: str) -> None:
        """Marca uno sin emitir `picked`; si no está, no queda ninguno marcado."""
        self.list.blockSignals(True)
        row = next((i for i in range(self.list.count()) if self.list.item(i).data(ID_ROLE) == iid), -1)
        self.list.setCurrentRow(row)
        if row < 0:
            self.list.clearSelection()
        else:
            self.list.scrollToItem(self.list.item(row))
        self.list.blockSignals(False)
        self.list.viewport().update()

    def current(self) -> str:
        it = self.list.currentItem()
        return it.data(ID_ROLE) if it is not None else ""

    def _menu(self, pos) -> None:
        it = self.list.itemAt(pos)
        if it is not None:
            self.menuAsked.emit(it.data(ID_ROLE), self.list.viewport().mapToGlobal(pos))


# ------------------------------------------------------------------ propiedades
class _Body(QWidget):
    """El contenido se ajusta siempre al ancho del panel: nada se queda debajo de la barra."""

    def minimumSizeHint(self):
        return QSize(0, super().minimumSizeHint().height())


class PropsPanel(QFrame):
    """Propiedades: tarjetas con un dato (`fact`) o con controles (`card`), la ficha del proyecto (`table`) y abajo,
    fijo, el siguiente paso (`set_next`)."""

    def __init__(self, title: str = "Propiedades", width: int = PROPS_WIDTH):
        super().__init__()
        self.setObjectName("wsProps")
        self.setProperty("assistantAvoid", True)     # = assistant_ui.AVOID: la mascota se aparta a su izquierda
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.QSS = f"QFrame#wsProps {{ background: {T.SURFACE}; border-left: 1px solid {T.LINE}; }}"
        self.setStyleSheet(self.QSS)
        import shell_inside_old as OLD
        OLD.wear(self)
        self.setFixedWidth(width)
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 6, 10, 10)
        v.setSpacing(8)
        self.head = QHBoxLayout()
        self.title = QLabel(title)
        self.title.setObjectName("cardTitle")
        self.head.addWidget(self.title, 1)
        v.addLayout(self.head)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.body = _Body()
        self.lay = QVBoxLayout(self.body)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(8)
        self.lay.addStretch(1)
        scroll.setWidget(self.body)
        v.addWidget(scroll, 1)
        self.pages: dict[str, QWidget] = {}
        self.facts: dict[str, QLabel] = {}
        self.rows: dict[str, tuple[QLabel, QLabel]] = {}
        self.next_lab = QLabel("Siguiente paso")
        self.next_lab.setObjectName("muted")
        self.b_next = QPushButton()
        self.b_next.setObjectName("primary")
        self.b_next.setMinimumHeight(34)
        self.b_next.setCursor(Qt.PointingHandCursor)
        self.b_next.clicked.connect(self._run_next)
        self._next = None
        self._page = ""
        v.addWidget(self.next_lab)
        v.addWidget(self.b_next)
        self.set_next("", None)
        self.body.installEventFilter(self)

    def eventFilter(self, w, e) -> bool:
        if w is self.body and e.type() == QEvent.LayoutRequest and self.parentWidget() is not None:
            self.parentWidget().updateGeometry()             # flotando, el panel mide lo que lleva dentro
        return super().eventFilter(w, e)

    def tall(self) -> int:
        self.lay.activate()
        w = self.width() - 20
        body = self.lay.totalHeightForWidth(w) if self.lay.hasHeightForWidth() else self.lay.totalSizeHint().height()
        nxt = 0 if self.b_next.isHidden() else self.next_lab.sizeHint().height() + max(34, self.b_next.sizeHint().height()) + 16
        return max(self.head.sizeHint().height(), 24) + body + nxt + 26

    def set_bare(self, on: bool) -> None:
        """Sin fondo ni recuadros propios: los pone el marco que flota."""
        self.setStyleSheet("QFrame#wsProps { background: transparent; border: 0; } QFrame#wsCard { background: transparent; border: 0; }" if on else self.QSS)

    def _add(self, w: QWidget) -> QWidget:
        self.lay.insertWidget(self.lay.count() - 1, w)
        return w

    def card(self, title: str = ""):
        from workspaces.view_kit import Card
        c = Card(title)
        c.lay.setContentsMargins(12, 10, 12, 10)
        return self._add(c)

    def page_card(self, page: str, widget: QWidget, title: str = ""):
        """Los ajustes de una página (lo que antes llevaba a su derecha): arriba del todo y solo en esa página."""
        c = self.card(title)
        self.lay.removeWidget(c)
        self.lay.insertWidget(len(self.pages), c)
        c.add(widget)
        c.setVisible(page == self._page)
        self.pages[page] = c
        return c

    def show_page(self, key: str) -> None:
        self._page = key
        for k, c in self.pages.items():
            c.setVisible(k == key)

    def fact(self, key: str, title: str) -> QLabel:
        """Una tarjeta con un dato que se cambia con `set_fact`; sin texto, no se ve."""
        c = self.card(title)
        lab = QLabel()
        lab.setWordWrap(True)
        c.add(lab)
        c.hide()
        self.facts[key] = lab
        lab._card = c
        return lab

    def set_fact(self, key: str, text: str, warn: bool = False) -> None:
        lab = self.facts[key]
        lab.setText(text)
        lab.setStyleSheet(f"color: {T.WARN if warn else T.TEXT_STRONG}; font-weight: 600;")
        lab._card.setVisible(bool(text))

    def table(self, title: str, rows) -> None:
        """La ficha: `rows` = [(clave, nombre)]; los valores, con `set_row`."""
        c = self.card(title)
        for key, name in rows:
            w = QWidget()
            h = QHBoxLayout(w)
            h.setContentsMargins(0, 0, 0, 0)
            a, b = QLabel(name), QLabel("—")
            a.setObjectName("muted")
            b.setWordWrap(True)
            b.setAlignment(Qt.AlignRight | Qt.AlignTop)
            h.addWidget(a, 0, Qt.AlignTop)
            h.addWidget(b, 1)
            c.add(w)
            self.rows[key] = (a, b)

    def set_row(self, key: str, value: str) -> None:
        self.rows[key][1].setText(value or "—")

    def set_next(self, text: str, fn, tip: str = "") -> None:
        """El siguiente paso y lo que hace; sin texto, no se ve."""
        self._next = fn
        self.b_next.setText(f"{text}  →" if text else "")
        self.b_next.setToolTip(tip)
        self.b_next.setVisible(bool(text))
        self.next_lab.setVisible(bool(text))

    def _run_next(self) -> None:
        if self._next is not None:
            self._next()

    def set_quiet(self, on: bool) -> None:
        """Una página que ya tiene su acción principal: el siguiente paso va en gris (una sola principal a la vista)."""
        name = "ghost" if on else "primary"
        if self.b_next.objectName() != name:
            self.b_next.setObjectName(name)
            self.b_next.style().unpolish(self.b_next)
            self.b_next.style().polish(self.b_next)


# ------------------------------------------------------------------ los dos lados
class _Holder(QWidget):
    """Lleva el panel y su tira plegada. Con el marco nuevo flota (`Sides.set_floating`): el marco de los grupos y solo el alto que necesita."""
    IN = 5

    def __init__(self, side: str):
        super().__init__()
        self.floating, self.need = False, None
        self.gap = (8, 16) if side == "right" else (0, 0)                    # a la izquierda, sitio para la barra de desplazamiento; a la derecha, el borde

    def set_floating(self, on: bool) -> None:
        self.floating = on
        n = self.IN if on else 0
        a, b = self.gap if on else (0, 0)
        self.layout().setContentsMargins(n + a, n, n + b, n + (1 if on else 0))
        self.updateGeometry()
        self.update()

    def sizeHint(self) -> QSize:
        z = super().sizeHint()
        return QSize(z.width(), self.need() + 2 * self.IN + 1) if self.floating else z

    def paintEvent(self, _e):
        if not self.floating:
            return
        import shell_buttons as B
        from shell_frame import ALPHA, RADIUS
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QColor(T.SURFACE)
        c.setAlpha(ALPHA)
        p.setBrush(c)
        p.setPen(QPen(QColor(T.EDGE_HOVER), 1))
        p.drawPath(B.frame_path(QRectF(self.rect()).adjusted(.5 + self.gap[0], .5, -.5 - self.gap[1], -.5), RADIUS, 18))
        p.end()


class _Side:
    def __init__(self, module: str, key: str, panel: QWidget, title: str, side: str):
        self.holder = _Holder(side)             # ocultarlo quita el panel y su tira plegada
        self.holder.need = self._need
        h = QHBoxLayout(self.holder)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(panel)
        self.panel = panel
        self.fold = FP.Fold(module, key, panel, title, side)
        self._out = QWidget(self.holder)        # «Fijar» no tiene sentido aquí: tocar la página no pliega nada
        self._out.hide()
        self.fold.pin_btn.setParent(self._out)
        panel.head.addWidget(self.fold.fold_btn)
        self.auto = False                       # lo plegó la falta de sitio, no la persona
        self.by_hand = False                    # abierto a mano sin que quepa: se respeta
        self.fold.changed.connect(self._changed)
        self._mine = False

    def _need(self) -> int:
        """El alto que pide lo que hay dentro."""
        return self.panel.tall() if self.fold.is_open() else 200

    def _changed(self, on: bool) -> None:
        if not self._mine:
            self.auto, self.by_hand = False, on
        self.holder.updateGeometry()

    def set_auto(self, folded: bool) -> None:
        self._mine = True
        self.auto = folded
        self.fold.set_open(not folded, remember=False)
        self._mine = False


class Sides(QObject):
    """La tira y las propiedades de un `WorkspaceFrame`."""

    def __init__(self, frame, work_min: int = WORK_MIN):
        super().__init__(frame)
        self.frame, self.work_min = frame, work_min
        self.left: _Side | None = None
        self.right: _Side | None = None
        self.rules: dict[str, tuple[bool, bool]] = {}
        self.floating = False
        frame.pages.setMinimumSize(320, 240)    # una página grande no agranda la ventana por estar ahí sin verse
        frame.installEventFilter(self)

    def add(self, panel: QWidget, title: str, left: bool) -> None:
        fr = self.frame
        s = _Side("ws." + fr.ws.id, "strip" if left else "props", panel, title, "left" if left else "right")
        if left:
            self.left = s
            fr.body.insertWidget(fr.body.indexOf(fr.pages), s.holder)
        else:
            self.right = s
            fr.body.addWidget(s.holder)
        if self.floating:
            self._float(s)
        FP.install_tab(fr, [x.fold for x in (self.left, self.right) if x])
        self.show_for(fr.current())

    def show_for(self, key: str) -> None:
        """En el Panel y sobre la vista prestada de un módulo no hay lados, salvo que el espacio diga otra cosa."""
        from workspaces.view_kit import BorrowBand, Page
        w = self.frame.pages.currentWidget()
        plain = key in ("", "panel") or isinstance(w, BorrowBand)
        strip, props = self.rules.get(key, (not plain, not plain))
        for s, on in ((self.left, strip), (self.right, props)):
            if s is not None:
                s.holder.setVisible(on)
        if self.right is not None:
            self.right.panel.show_page(key)
            self.right.panel.set_quiet(isinstance(w, Page) and w._primary is not None)
        self.fit()

    def set_floating(self, on: bool) -> None:
        """Con el marco nuevo, los lados no son columnas: flotan, cada uno con el alto de lo que lleva dentro."""
        self.floating = on
        for s in (self.left, self.right):
            if s is not None:
                self._float(s)

    def _float(self, s: _Side) -> None:
        s.panel.set_bare(self.floating)
        s.holder.set_floating(self.floating)
        self.frame.body.setAlignment(s.holder, Qt.AlignTop if self.floating else Qt.Alignment())

    def _shown(self) -> list:
        return [s for s in (self.left, self.right) if s is not None and not s.holder.isHidden()]

    def fit(self) -> None:
        """Pliega primero la tira y luego las propiedades si la zona de trabajo se queda corta."""
        fr = self.frame
        if fr.width() < 200:                    # aún sin colocar
            return
        room = fr.width() - (0 if fr.nav.isHidden() else fr.nav.width()) - self.work_min
        used = {s: s.panel.minimumWidth() for s in self._shown()}
        for s in self._shown():
            if s.auto or s.fold.is_open():
                want = sum(used.values()) <= room
                if want:
                    s.by_hand = False
                    if s.auto:
                        s.set_auto(False)
                elif not s.by_hand:
                    used[s] = FP.STRIP
                    if not s.auto:
                        s.set_auto(True)
            else:
                used[s] = FP.STRIP              # plegado por la persona: así se queda

    def eventFilter(self, _o, e):
        if e.type() == QEvent.Resize:
            self.fit()
        return False
