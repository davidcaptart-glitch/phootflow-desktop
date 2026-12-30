"""Ventana de «Entrégame 120» en EVENTS (lámina Entregame120, D-433): ocupa la zona de trabajo de Events.

`events_pick_pages.PickView(main)` es la vista (`open_pick(main)` la abre): pedir el número, la propuesta con su motivo bajo cada foto,
las caras en grande (ráfaga y grupo), quién sale poco, cambiar una por otra, qué hacer si no cuadra o no hay bastantes
buenas, y aceptar. Las cuentas son de `events_pick`; aquí no se marca, mueve ni borra ninguna foto: aceptar guarda la
entrega con nombre en `<salida>/.phootflow/entregas.json` y, si se quiere, exporta solo esas y deja una copia en
«Entregas/<nombre>». Las caras se leen en un hilo, solo en este equipo; sin el reconocimiento de caras encendido no
hay reparto por persona.
"""
from __future__ import annotations

import os

from PySide6.QtCore import QEvent, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QIntValidator, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QListView, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPushButton,
                               QScrollArea, QSizePolicy, QStackedWidget, QStyle,
                               QStyledItemDelegate, QVBoxLayout, QWidget)

import engine as E
import events_pick as P
import shell_inside as IN
import theme as T
from settings_link import tr
from textos import claro

THUMB_W, THUMB_H = 232, 150
WHY_H = 24                # la línea del motivo, bajo la foto (marco nuevo)
KEYS_HINT = "X quita y entra otra · C elige cuál · F la fija · Intro la ve en grande · Ctrl+Z deshace"


def fmt(n: int) -> str:
    return f"{n:,}".replace(",", " ")


# ------------------------------------------------------------------ piezas
# Con el marco nuevo encendido (`dress`, lo llama `events_frame`), las mismas piezas salen de `shell_inside`; apagado, como siempre.
LOOK = {"key": "", "env": "", "mode": "mouse"}
_KINDS = {"muted": "inSoft", "noticeTitle": "inStrong", "h1": "inTitle", "cardTitle": "inSection"}


def framed() -> bool:
    return bool(LOOK["key"])


def pick_color(c: str) -> str:
    """El color de lo elegido: el del módulo en el marco nuevo; si no, `c`, el de siempre."""
    import shell_buttons as B
    return B.color_of(LOOK["key"], LOOK["env"]) if framed() else c


def dress(m, key: str, env: str = "", mode: str = "mouse") -> None:
    """«Entrégame» y «Adelanto» con la cara del marco nuevo (`key` = «events»), o la de siempre sin clave. Lo que haya abierto se rehace igual."""
    if (LOOK["key"], LOOK["env"], LOOK["mode"]) == (key, env, mode):
        return
    LOOK.update(key=key, env=env, mode=mode)
    for v in m.__dict__.get("_pick_views", {}).values():
        v.wear()
        if v.pick is not None and v.page:
            v.go(v.page)


def label(text: str, kind: str = "", wrap: bool = True) -> QLabel:
    if framed():
        return IN.text(text, _KINDS.get(kind, kind), wrap)
    lb = QLabel(text)
    lb.setTextFormat(Qt.PlainText)
    if kind:
        lb.setObjectName(kind)
    lb.setWordWrap(wrap)
    return lb


def title(text: str) -> QLabel:
    if framed():
        return IN.section(text)
    return label(text.upper(), "cardTitle")


def button(text: str, fn, kind: str = "ghost", tip: str = "") -> QPushButton:
    if framed():
        return IN.button(text, fn, {"primary": "inMain", "flat": "inQuiet", "seg": "inQuiet"}.get(kind, ""), tip)
    b = QPushButton(text)
    b.setObjectName(kind)
    b.setCursor(Qt.PointingHandCursor)
    b.setToolTip(tip)
    b.setFocusPolicy(Qt.TabFocus)
    b.clicked.connect(lambda _=False: fn())
    return b


def card(margin: int = 14, spacing: int = 9) -> tuple[QFrame, QVBoxLayout]:
    if framed():
        return IN.card(margin, spacing)
    f = QFrame()
    f.setObjectName("wsCard")
    v = QVBoxLayout(f)
    v.setContentsMargins(margin, margin, margin, margin)
    v.setSpacing(spacing)
    return f, v


def notice(head: str, text: str, kind: str = "ok") -> QFrame:
    if framed():
        return IN.notice(kind, head, text)
    f = QFrame()
    f.setObjectName("wsNotice")
    f.setProperty("kind", kind)
    v = QVBoxLayout(f)
    v.setContentsMargins(12, 9, 12, 10)
    v.setSpacing(3)
    v.addWidget(label(head, "noticeTitle"))
    v.addWidget(label(text, "muted"))
    return f


def clear(lay) -> None:
    while lay.count():
        it = lay.takeAt(0)
        if it.widget() is not None:
            it.widget().hide()
            it.widget().deleteLater()
        elif it.layout() is not None:
            clear(it.layout())


def segments(items, on: str = "", fill: bool = True):
    return IN.Segments(items, on, fill) if framed() else Segments(items, on)


class Segments(QFrame):
    changed = Signal(str)

    def __init__(self, items, on: str = ""):
        super().__init__()
        self.setObjectName("segBar")
        h = QHBoxLayout(self)
        h.setContentsMargins(2, 2, 2, 2)
        h.setSpacing(2)
        self.group = QButtonGroup(self)
        self.b = {}
        for k, text in items:
            b = QPushButton(text)
            b.setObjectName("seg")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setFocusPolicy(Qt.TabFocus)
            b.clicked.connect(lambda _=False, k=k: self.changed.emit(k))
            self.group.addButton(b)
            self.b[k] = b
            h.addWidget(b)
        self.set(on or items[0][0])

    def set(self, k: str) -> None:
        if k in self.b:
            self.b[k].setChecked(True)

    def value(self) -> str:
        return next((k for k, b in self.b.items() if b.isChecked()), "")


class IntField(QLineEdit):
    """Un número que se escribe, sin caja (un QSpinBox sin botones no pinta la cifra con el tema de PhootFlow)."""
    valueChanged = Signal(int)

    def __init__(self, value: int, lo: int, hi: int, qss: str = ""):
        super().__init__()
        self.lo, self.hi, self._v = lo, hi, None
        self.setValidator(QIntValidator(0, 99999, self))
        self.setAlignment(Qt.AlignCenter)
        self.setStyleSheet("QLineEdit { background: transparent; border: none; border-radius: 0; padding: 0; " + qss + " }")
        self.editingFinished.connect(lambda: self.setValue(int(self.text() or self.lo)))
        self.setValue(value)

    def value(self) -> int:
        return self._v

    def setValue(self, v: int) -> None:
        v = max(self.lo, min(self.hi, int(v)))
        self.setText(str(v))
        if v != self._v:
            self._v = v
            self.valueChanged.emit(v)

    def stepBy(self, d: int) -> None:
        self.setValue(self._v + d)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Up, Qt.Key_Down):
            return self.stepBy(1 if e.key() == Qt.Key_Up else -1)
        super().keyPressEvent(e)


class Stepper(QFrame):
    """− número +: se pulsa o se escribe. `edited` solo cuando lo cambia la persona, nunca con `put`."""
    edited = Signal(int)

    def __init__(self, value: int, lo: int, hi: int):
        super().__init__()
        self.setObjectName("inStep" if framed() else "segBar")
        self.setFixedHeight(IN.HIT[LOOK["mode"]] if framed() else 30)
        h = QHBoxLayout(self)
        h.setContentsMargins(2, 1, 2, 1)
        h.setSpacing(0)
        self.box = IntField(value, lo, hi, f"font-weight: 600; color: {T.TEXT_STRONG};")
        self.box.setFixedWidth(44)
        self.box.valueChanged.connect(self.edited)
        for x in (button("−", lambda: self.box.stepBy(-1), "seg"), self.box, button("+", lambda: self.box.stepBy(1), "seg")):
            h.addWidget(x)

    def value(self) -> int:
        return self.box.value()

    def put(self, v: int) -> None:
        self.box.blockSignals(True)
        self.box.setValue(v)
        self.box.blockSignals(False)


def bar():
    return IN.Level(0.0, 8) if framed() else Bar()


class Bar(QWidget):
    def __init__(self):
        super().__init__()
        self.f = 0.0
        self.setFixedHeight(8)
        self.setMinimumWidth(80)

    def put(self, f: float) -> None:
        self.f = max(0.0, min(1.0, f))
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.SURFACE_3))
        p.drawRoundedRect(self.rect(), 4, 4)
        if self.f > 0:
            p.setBrush(QColor(T.VIOLET_LIGHT))
            p.drawRoundedRect(QRect(0, 0, max(8, int(self.width() * self.f)), self.height()), 4, 4)


class Pic(QLabel):
    """Una foto o una cara; se puede pulsar."""
    THEMED = ("border",)
    clicked = Signal()

    def __init__(self, pm: QPixmap | None, size: QSize, border: str = "", tip: str = ""):
        super().__init__()
        self.setFixedSize(size)
        self.border = border
        self.pm = pm
        self.setToolTip(tip)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        if framed():
            IN.paint_photo(p, self.rect(), self.pm, False, "", T.TEXT_STRONG, self.border, cover=True)
            return
        path = QPainterPath()
        r = self.rect().adjusted(1, 1, -1, -1)
        path.addRoundedRect(r, 8, 8)
        p.setClipPath(path)
        p.fillRect(self.rect(), QColor(T.SURFACE_3))
        if self.pm is not None and not self.pm.isNull():
            draw_cover(p, r, self.pm)
        p.setClipping(False)
        if self.border:
            p.setPen(QPen(QColor(self.border), 2))
            p.drawPath(path)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(e)


def draw_cover(p: QPainter, r: QRect, pm: QPixmap) -> None:
    """La foto llenando el hueco, recortada por arriba lo menos posible (las caras suelen estar arriba)."""
    s = max(r.width() / pm.width(), r.height() / pm.height())
    w, h = r.width() / s, r.height() / s
    p.drawPixmap(r, pm, QRect(int((pm.width() - w) / 2), int((pm.height() - h) * 0.35), int(w), int(h)))


class GridDelegate(QStyledItemDelegate):
    """Miniatura con su motivo debajo a la izquierda; ámbar si es dudosa, con un punto si está fijada."""

    def __init__(self, view):
        super().__init__(view)
        self.view = view

    def sizeHint(self, option, index):
        g = self.view.lw.gridSize()
        return g if g.isValid() else QSize(THUMB_W, THUMB_H)

    def paint(self, p, option, index):
        k = index.data(Qt.UserRole)
        r = option.rect.adjusted(4, 4, -4, -4)
        why, doubt = index.data(Qt.UserRole + 1) or "", bool(index.data(Qt.UserRole + 2))
        if framed():
            return self._paint_c(p, option, k, why, doubt)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(r, 8, 8)
        p.setClipPath(path)
        p.fillRect(r, QColor(T.SURFACE_3))
        pm = self.view.thumb(k)
        if pm is not None:
            draw_cover(p, r, pm)
        p.setClipping(False)
        f = QFont(option.font)
        f.setPointSizeF(8.5)
        f.setWeight(QFont.DemiBold)
        p.setFont(f)
        fm = p.fontMetrics()
        text = fm.elidedText(why, Qt.ElideRight, r.width() - 30)
        w = fm.horizontalAdvance(text) + 14
        pill = QRect(r.x() + 6, r.bottom() - fm.height() - 12, w, fm.height() + 6)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(7, 10, 18, 222))
        p.drawRoundedRect(pill, 6, 6)
        p.setPen(QColor(T.WARN if doubt else T.WHITE))
        p.drawText(pill, Qt.AlignCenter, text)
        if self.view.pick is not None and self.view.pick.hand.get(k) == "in":
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.ACCENT))
            p.drawEllipse(r.right() - 16, r.y() + 8, 9, 9)
        on = bool(option.state & QStyle.State_Selected)
        if on or doubt:
            p.setPen(QPen(QColor(T.ACCENT if on else T.WARN), 2))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
        p.restore()


    def _paint_c(self, p, option, k: str, why: str, doubt: bool) -> None:
        """La foto entera y, debajo, el motivo: no se escribe encima de ella."""
        v = self.view
        r = option.rect.adjusted(4, 4, -4, -4)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        fixed = v.pick is not None and v.pick.hand.get(k) == "in"
        IN.paint_photo(p, r.adjusted(0, 0, 0, -WHY_H), v.thumb(k), bool(option.state & QStyle.State_Selected),
                       "warn" if doubt else "fijar" if fixed else "", pick_color(T.ACCENT), hot=bool(option.state & QStyle.State_MouseOver))
        p.setFont(T.ui_font(T.UI_TEXT, 13, 500))
        p.setPen(QColor(T.TEXT_STRONG if doubt else T.TEXT_SOFT))
        p.drawText(QRect(r.x(), r.bottom() - WHY_H + 1, r.width(), WHY_H), Qt.AlignCenter, p.fontMetrics().elidedText(why, Qt.ElideRight, r.width()))
        p.restore()


# ------------------------------------------------------------------ la vista (las demás páginas, en events_pick_pages)
class MiniDelegate(QStyledItemDelegate):
    """Solo la foto, en pequeño (las de una entrega ya hecha)."""

    def __init__(self, view):
        super().__init__(view)
        self.v = view

    def sizeHint(self, option, index):
        return QSize(192, 130) if framed() else QSize(132, 92)

    def paint(self, p, option, index):
        r = option.rect.adjusted(3, 3, -3, -3)
        pm = self.v.thumb(index.data(Qt.UserRole))
        if framed():
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            IN.paint_photo(p, r, pm, False, "", T.TEXT_STRONG)
            return
        if pm is None:
            p.fillRect(r, QColor(T.SURFACE_2))
        else:
            draw_cover(p, r, pm)


class PickBase(QWidget):
    def __init__(self, main):
        super().__init__()
        self.m = main
        self.pick: P.Pick | None = None
        self.folder = ""
        self.cur = ""                       # foto que se está mirando
        self.filter = ("moment", "")
        self._pm: dict = {}
        self.setFocusPolicy(Qt.StrongFocus)
        self.setProperty("assistantCanvas", True)      # todo son fotos y botones: la mascota se encoge y baja a la barra
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 14, 20, 14)
        v.setSpacing(12)
        head = QHBoxLayout()
        tx = QVBoxLayout()
        tx.setSpacing(2)
        self.h1 = label("", "h1")
        self.sub = label("", "muted")
        tx.addWidget(self.h1)
        tx.addWidget(self.sub)
        head.addLayout(tx, 1)
        self.counter = label("", "", wrap=False)
        self.counter.setTextFormat(Qt.RichText)
        self.counter.setAlignment(Qt.AlignCenter)
        head.addWidget(self.counter)
        v.addLayout(head)
        self.stack = QStackedWidget()
        v.addWidget(self.stack, 1)
        self.foot = QHBoxLayout()
        self.foot.setSpacing(8)
        v.addLayout(self.foot)
        self.told: QLabel | None = None     # donde se dice lo que acaba de pasar (al pie)
        self.pages: dict[str, QWidget] = {}
        self.page = ""
        self.wear()

    def wear(self) -> None:
        """La cara de siempre o la del marco nuevo. En él no hay cabecera: el título es el del panel y el número va en la barra de abajo."""
        on = framed()
        IN.dress(self, LOOK["key"], LOOK["env"], LOOK["mode"])
        self.h1.setVisible(not on)
        self.sub.setVisible(not on)
        self.setAutoFillBackground(on)
        if on:
            self.theme_changed()
        else:
            self.make_room(20, 14, 20, 14)
        self.refresh_counter()

    def theme_changed(self) -> None:
        """El fondo de la página, del color del aspecto."""
        if self.autoFillBackground():
            pal = self.palette()
            pal.setColor(self.backgroundRole(), QColor(T.BG))
            self.setPalette(pal)

    def make_room(self, left: int, top: int, right: int, low: int) -> None:
        """Lo que se aparta de los grupos del marco."""
        self.layout().setContentsMargins(left, top, right, low)
        for s in self.findChildren(IN.Side):
            s.setFixedWidth(self.side_w())

    def side_w(self) -> int:
        """El ancho del panel en el marco nuevo."""
        return IN.SIDE_TOUCH if IN.mode_of(self) == "touch" else IN.SIDE_W if self.window().width() >= 1500 else IN.SIDE_LOW

    def side(self, name: str, width: int = 0) -> tuple[QFrame, QVBoxLayout]:
        """El panel de la página: a la derecha en el marco nuevo, con su título; en la de siempre, la tarjeta de la izquierda."""
        if framed():
            f = IN.Side(name, self.side_w())
            f.setProperty("assistantAvoid", True)     # = assistant_ui.AVOID: la mascota no lo tapa
            return f, f.body
        f, v = card()
        if width:
            f.setFixedWidth(width)
        return f, v

    def pane(self) -> tuple[QWidget, QVBoxLayout]:
        """Lo del centro: sobre el fondo en el marco nuevo; en la de siempre, una tarjeta."""
        if not framed():
            return card()
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        return w, v

    def body(self, side: QWidget, centre, wide: int = 0) -> QWidget:
        """La página: el panel y lo demás, cada uno en su lado. `wide` = la de siempre, dentro de una zona que se desplaza."""
        if framed():
            return IN.aside(centre, side)
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12)
        h.addWidget(scroll(side, wide) if wide else side)
        if isinstance(centre, QWidget):
            h.addWidget(centre, 1)
        else:
            h.addLayout(centre, 1)
        return w

    # ---- abrir y cerrar
    def start(self) -> bool:
        """Lee la sesión y enseña dónde se quedó (la propuesta a medias) o la pregunta. False si no hay análisis."""
        m = self.m
        rows = P.rows_of(m.photos)
        if not rows:
            return False
        self.folder, self.out = m.src.text().strip(), m.out_dir()
        self.wd = os.path.join(self.out, ".phootflow")
        self.photos = {os.path.basename(p.path): p for p in m.photos}
        self._pm.clear()
        people, names = P.people_of(m.people_bar.people if E.faces_enabled() else None)
        teams, team_names = P.teams_of(self.out, m.cfg_dir, [r["key"] for r in rows])
        got = P.celebration_moments(m.cfg_dir, self.folder, rows)
        ms, assigned = got if got else (None, None)
        self.from_celebration = bool(got)
        self.gap_i = None
        self.pick = P.Pick(rows, ms, assigned, people, names, teams, team_names)
        d = P.load(self.wd)["draft"]
        self.go("grid" if d and self.pick.from_json(d) else "ask")
        return True

    def close_view(self) -> None:
        self.save_draft()
        self.pick = None
        close_pick(self.m)

    def save_draft(self) -> None:
        if self.pick is not None and self.pick.sel:
            try:
                P.save_draft(self.wd, self.pick)
            except OSError as e:
                self.m.status.setText(f"No se pudo guardar la propuesta: {claro(e)}")

    # ---- páginas
    def go(self, page: str) -> None:
        self.page = page
        w = self.pages.pop(page, None)
        new = getattr(self, "_page_" + page)()
        self.pages[page] = new
        self.stack.addWidget(new)
        self.stack.setCurrentWidget(new)
        if w is not None:
            self.stack.removeWidget(w)
            w.deleteLater()
        self.refresh_counter()
        self.setFocus()

    def heading(self, h: str, sub: str) -> None:
        self.h1.setText(tr(h))
        self.sub.setText(tr(sub))

    def footer(self, text: str, *buttons, left=()) -> None:
        clear(self.foot)
        for b in left:
            self.foot.addWidget(b)
        self.told = label("" if framed() else tr(text), "muted")       # en el marco nuevo solo lo que acaba de pasar
        self.foot.addWidget(self.told, 1)
        self.told.setVisible(not framed())
        for b in buttons:
            self.foot.addWidget(b)

    def refresh_counter(self) -> None:
        p = self.pick
        self.counter.setVisible(self.page not in ("ask", "") and not framed())
        if p is None:
            return
        n, de = len(p.sel), p.request["n"]
        big, c = n, T.OK if n == de else T.WARN
        if self.page == "conflict":
            big, c = p.result.needed, T.WARN
        self.counter.setText(f"<span style='font-size:18pt;font-weight:700;color:{c}'>{fmt(big)}</span>"
                             f"<span style='color:{T.TEXT_SOFT}'> de {fmt(de)}</span>")
        self.counter.setStyleSheet(f"border: 1px solid {c}; border-radius: 10px; padding: 3px 13px;")

    # ---- imágenes
    def thumb(self, k: str) -> QPixmap | None:
        pm = self._pm.get(k)
        if pm is None:
            ph = self.photos.get(k)
            if ph is None or not ph.thumb:
                return None
            pm = QPixmap()
            pm.loadFromData(ph.thumb)
            self._pm[k] = pm
        return pm if not pm.isNull() else None

    def big(self, k: str) -> QPixmap | None:
        import people_ui as PUI
        ph = self.photos.get(k)
        a = PUI._preview_bgr(ph) if ph is not None else None
        if a is None:
            return self.thumb(k)
        a = a[..., ::-1].copy()
        return QPixmap.fromImage(QImage(a.data, a.shape[1], a.shape[0], 3 * a.shape[1], QImage.Format_RGB888).copy())

    # ================================================================ 1 · pedir
    def _page_ask(self) -> QWidget:
        p, r = self.pick, self.pick.request
        self.heading(f"Entrégame {r['n']}", "Dices el número y te propongo cuáles. No se marca, mueve ni borra nada "
                                            "hasta que aceptes.")
        c = framed()
        left, v = self.side("Entrégame", 320)
        v.addWidget(title("¿Cuántas quieres entregar?"))
        row = QHBoxLayout()
        self.n_box = IntField(r["n"], 1, P.MAX_N, (f"{T.ui_css(T.UI_TITLE)} font-size: 44px; " if c else "font-size: 32pt; ") +
                              f"font-weight: 700; color: {T.TEXT_STRONG}; border-bottom: 3px solid {pick_color(T.VIOLET_LIGHT)};")
        self.n_box.setFixedSize(150, 66)
        minus, plus = button("−", lambda: self._set_n(self.n_box.value() - 5)), button(
            "+", lambda: self._set_n(self.n_box.value() + 5))
        for x in (minus, self.n_box, plus):
            row.addWidget(x, 0, Qt.AlignCenter)
        v.addLayout(row)
        self.n_box.valueChanged.connect(self._set_n)
        chips = QHBoxLayout()
        self.n_chips = {}
        for n in (50, 80, 120, 200):
            b = button(str(n), lambda n=n: self._set_n(n), "chip")
            b.setCheckable(True)
            self.n_chips[n] = b
            chips.addWidget(b)
        v.addLayout(chips)
        out = sum(1 for x in p.rows if not x["keep"])
        v.addWidget(label(f"Salen de {fmt(len(p.rows))} fotos." + (f" Las descartadas ({fmt(out)}) no entran."
                                                                   if out else ""), "muted"))
        v.addWidget(title("Que no falte nadie"))
        if p.names:
            self.s_person = Stepper(r["person"], 0, 99)
            self.s_person.edited.connect(lambda x: self._ask(person=x))
            v.addLayout(self._line("Cada persona, al menos", self.s_person))
        if p.team_names:
            self.s_team = Stepper(r["team"], 0, P.MAX_N)
            self.s_team.edited.connect(lambda x: self._ask(team=x, team_auto=False))
            v.addLayout(self._line("Cada equipo, al menos", self.s_team))
        v.addWidget(label(self._who_text(), "muted"))
        if not E.faces_enabled():
            from settings_link import link
            v.addWidget(link("Encender las caras en Ajustes ›", "privacy", "faces"))
        v.addWidget(title("Además"))
        for key, text, tip in (("burst", "Una sola por ráfaga", "De varias fotos seguidas casi iguales, la mejor"),
                               ("favs", f"Mis favoritas ★ entran siempre ({sum(x['fav'] and x['keep'] for x in p.rows)})",
                                "Las que marcaste con la estrella")):
            c = QCheckBox(text)
            c.setChecked(r[key])
            c.setToolTip(tip)
            c.toggled.connect(lambda on, key=key: self._ask(**{key: on}))
            v.addWidget(c)
        v.addStretch(1)

        right, rv = self.pane()
        top = QHBoxLayout()
        top.addWidget(label("Cómo se reparten", "h1" if c else "noticeTitle"), 1)
        self.seg_spread = segments([("auto", "Según lo que hubo"), ("equal", "Por igual"), ("hand", "A mano")],
                                   r["spread"], fill=False)
        self.seg_spread.changed.connect(self._set_spread)
        top.addWidget(self.seg_spread)
        rv.addLayout(top)
        self.rows_w = QWidget()
        self.rows_lay = QVBoxLayout(self.rows_w)
        self.rows_lay.setContentsMargins(0, 0, 0, 0)
        self.rows_lay.setSpacing(0)
        rv.addWidget(scroll(self.rows_w), 1)
        self.total = label("", "noticeTitle")
        rv.addWidget(self.total)
        foot = QHBoxLayout()
        foot.addWidget(label("Los momentos son los de tu proyecto de CELEBRATION." if self.from_celebration else
                             "Los momentos salen de las pausas entre fotos: puedes cambiarles el nombre o juntarlos.",
                             "muted"), 1)
        if not self.from_celebration:
            foot.addWidget(button("Menos momentos", lambda: self._gap(-1)))
            foot.addWidget(button("Más momentos", lambda: self._gap(1)))
        rv.addLayout(foot)
        w = self.body(left, right, 336)
        self._moment_rows()
        self._ask_sync()
        self.b_go = button(f"Proponer {r['n']}", self.propose, "primary")
        back = button("Cancelar", self.close_view)
        self.footer("Tarda unos segundos: usa el análisis que ya está hecho.", back, self.b_go)
        return w

    def _line(self, text: str, w: QWidget) -> QHBoxLayout:
        h = QHBoxLayout()
        h.addWidget(label(text), 1)
        h.addWidget(w)
        return h

    def _who_text(self) -> str:
        p = self.pick
        a = []
        if p.names:
            a.append(f"{len(p.names)} personas reconocidas" if len(p.names) != 1 else "1 persona reconocida")
        if p.team_names:
            a.append(f"{len(p.team_names)} equipos" if len(p.team_names) != 1 else "1 equipo")
        if a:
            return ", ".join(a) + "."
        if not E.faces_enabled():
            return "El reconocimiento de caras está apagado: se reparte por momentos."
        return "En esta sesión no hay caras reconocidas: se reparte por momentos."

    def _ask(self, **ch) -> None:
        self.pick.request.update(ch)
        self._ask_sync()

    def _set_n(self, n: int) -> None:
        n = max(1, min(P.MAX_N, int(n)))
        self.pick.request["n"] = n
        self.pick.fit_team()
        self._ask_sync()

    def _ask_sync(self) -> None:
        p, r = self.pick, self.pick.request
        self.n_box.blockSignals(True)
        self.n_box.setValue(r["n"])
        self.n_box.blockSignals(False)
        for n, b in self.n_chips.items():
            b.setChecked(n == r["n"])
        if p.team_names:
            self.s_team.put(r["team"])
        self.seg_spread.set(r["spread"])
        self.h1.setText(f"Entrégame {fmt(r['n'])}")
        if self.page == "ask" and hasattr(self, "b_go"):
            try:
                self.b_go.setText(f"Proponer {fmt(r['n'])}")
            except RuntimeError:
                pass
        q = p.quotas()
        top = max([1, *q.values()])
        for mid, (st, bar) in self.m_rows.items():
            st.put(q.get(mid, 0))
            bar.put(q.get(mid, 0) / top)
        tot = sum(q.values())
        self.total.setText(f"En total: {fmt(tot)}" + (" justas" if tot == r["n"] else
                                                     ". En los otros momentos no hay más buenas." if r["spread"] == "hand" else
                                                     f". Solo hay {fmt(tot)} buenas y distintas: te enseñaré las dudosas."))

    def _moment_rows(self) -> None:
        p = self.pick
        clear(self.rows_lay)
        self.m_rows = {}
        total = p.moment_counts(p.by_key)
        firsts = {}
        for x in p.rows:
            k, mid = x["key"], p.assigned[x["key"]]
            if x["keep"] and p.scores[k]["score"] > firsts.get(mid, (-1, ""))[0]:
                firsts[mid] = (p.scores[k]["score"], k)
        for m in p.moments:
            f = QWidget()
            h = QHBoxLayout(f)
            h.setContentsMargins(0, 6, 0, 6)
            h.setSpacing(12)
            h.addWidget(Pic(self.thumb(firsts.get(m["id"], (0, ""))[1]), QSize(108, 72) if framed() else QSize(76, 48)))
            tx = QVBoxLayout()
            tx.setSpacing(0)
            nm = QLineEdit(m["name"])
            nm.setObjectName("inName" if framed() else "wsTitle")
            nm.setFixedWidth(190)
            nm.setCursorPosition(0)
            nm.setToolTip("Nombre del momento: escríbelo para cambiarlo")
            nm.editingFinished.connect(lambda nm=nm, mid=m["id"]: p.rename_moment(mid, nm.text()))
            tx.addWidget(nm)
            n = total[m["id"]]
            tx.addWidget(label("  de " + fmt(n), "muted"))
            h.addLayout(tx)
            lv = bar()
            h.addWidget(lv, 1)
            st = Stepper(0, 0, P.MAX_N)
            st.edited.connect(lambda x, mid=m["id"]: self._quota(mid, x))
            h.addWidget(st)
            if len(p.moments) > 1 and not self.from_celebration:
                h.addWidget(button("Juntar", lambda mid=m["id"]: self._join(mid), "flat", "Juntarlo con el siguiente"))
            self.m_rows[m["id"]] = (st, lv)
            self.rows_lay.addWidget(f)
        self.rows_lay.addStretch(1)

    def _quota(self, mid: str, n: int) -> None:
        self.pick.set_quota(mid, n)
        self._ask_sync()

    def _set_spread(self, k: str) -> None:
        q = self.pick.quotas()
        self.pick.request.update(spread=k, quotas=dict(list(q.items())[:-1]) if k == "hand" else {})
        self._ask_sync()

    def _join(self, mid: str) -> None:
        self.pick.join_moment(mid)
        QTimer.singleShot(0, self, lambda: (self._moment_rows(), self._ask_sync()))

    def _gap(self, d: int) -> None:
        """Más o menos momentos: otra pausa. Los nombres puestos a mano se pierden, así que se pregunta."""
        p = self.pick
        if any(not m["auto"] for m in p.moments) and not self._confirm(
                "Rehacer los momentos", "Se rehacen los momentos y se pierden los nombres que has puesto. ¿Seguir?",
                "Rehacerlos"):
            return
        now = len(p.moments)
        opts = [P.split_moments(p.rows, g) for g in P.GAPS]
        want = [o for o in opts if (len(o[0]) > now if d > 0 else len(o[0]) < now)]
        if not want:
            return self.total.setText("No hay " + ("pausas más cortas que separen nada más." if d > 0 else
                                                   "forma de juntarlos más por la hora."))
        ms, a = want[0] if d > 0 else want[-1]
        p.request["quotas"] = {}
        p.set_moments(ms, a)
        self._moment_rows()
        self._ask_sync()

    def propose(self) -> None:
        self.pick._step()
        self.after_proposal(self.pick.propose())

    def after_proposal(self, res) -> None:
        self.filter = ("moment", "")
        self.save_draft()
        if res.unmet or res.over:
            self.go("conflict")
        elif res.missing:
            self.go("missing")
        else:
            self.go("grid")

    # ================================================================ 2 · la propuesta
    def _page_grid(self) -> QWidget:
        left, v = self.side("Entrégame", 268)
        p = self.pick
        tabs = [("moment", "Momento")] + ([("team", "Equipo")] if p.team_names else []) + \
               ([("person", "Persona")] if p.names else [])
        self.seg_by = segments(tabs, self.filter[0] if self.filter[0] in dict(tabs) else "moment")
        self.seg_by.changed.connect(lambda k: self._set_filter(k, ""))
        v.addWidget(self.seg_by)
        self.side_list = QListWidget()
        self.side_list.setFocusPolicy(Qt.NoFocus)
        self.side_list.itemClicked.connect(lambda it: self._set_filter(*it.data(Qt.UserRole)))
        v.addWidget(self.side_list, 1)
        self.b_short = button("", lambda: self.go("people"), "flat")
        self.b_short.setStyleSheet(f"color: {T.WARN}; text-align: left;")
        self.b_short.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)          # un nombre largo no ensancha el panel
        v.addWidget(self.b_short)
        if framed():
            self._this_photo(v)
        self.lw = QListWidget()
        self.lw.setViewMode(QListView.IconMode)
        self.lw.setResizeMode(QListView.Adjust)
        self.lw.setMovement(QListView.Static)
        self.lw.setUniformItemSizes(True)
        self.lw.setFrameShape(QFrame.NoFrame)
        self.lw.setSpacing(1)
        self.lw.setItemDelegate(GridDelegate(self))
        self.lw.setVerticalScrollMode(QListView.ScrollPerPixel)
        self.lw.setContextMenuPolicy(Qt.CustomContextMenu)
        self.lw.customContextMenuRequested.connect(self._grid_menu)
        self.lw.currentItemChanged.connect(lambda it, _o: self._current(it.data(Qt.UserRole) if it else ""))
        self.lw.itemDoubleClicked.connect(lambda it: self.show_faces(it.data(Qt.UserRole)))
        self.lw.installEventFilter(self)
        self.lw.viewport().installEventFilter(self)
        w = self.body(left, self.lw)
        self.fill_grid()
        extra = [button("Quién sale poco", lambda: self.go("people"))] if p.names else []
        self.b_accept = button("", lambda: self.go("accept"), "primary")
        self._accept_text()
        self.footer(KEYS_HINT, *extra, button("‹ Cambiar lo que pido", lambda: self.go("ask")), self.b_accept,
                    left=(button("Salir", self.close_view, tip="La propuesta se guarda tal como está"),))
        return w

    def _accept_text(self) -> None:
        n, de = len(self.pick.sel), self.pick.request["n"]
        self.b_accept.setText(f"Aceptar las {fmt(n)}")
        IN.step(self.b_accept, "Aceptar", f"{fmt(n)} de {fmt(de)}" if n != de else f"las {fmt(n)}")

    def _this_photo(self, v) -> None:
        """La foto elegida: por qué está y lo que se puede hacer con ella (lo mismo que las teclas)."""
        v.addWidget(title("Esta foto"))
        self.l_this, self.l_why = label("", "noticeTitle"), label("", "muted")
        v.addWidget(self.l_this)
        v.addWidget(self.l_why)
        self.this_b = [button("Verla en grande", lambda: self.show_faces(self.cur), tip="Intro"),
                       button("", lambda: self.toggle_pin(self.cur), tip="F"),
                       button("Poner otra", lambda: self.swap_now(self.cur), tip="Sale esta y entra la siguiente mejor (X)"),
                       button("Elegir otra…", lambda: self.show_swap(self.cur), tip="Tú dices cuál entra (C)")]
        for a, b in (self.this_b[:2], self.this_b[2:]):
            x = QHBoxLayout()
            x.setSpacing(6)
            x.addWidget(a, 1)
            x.addWidget(b, 1)
            v.addLayout(x)

    def _current(self, k: str) -> None:
        self.cur = k
        if not framed() or self.page != "grid" or self.pick is None:
            return
        ok = k in self.pick.sel
        good, bad = self.pick.why(k) if ok else ([], [])
        doubts = self.pick.by_key[k]["doubts"] if ok else []
        self.l_this.setText(self.name(k) if ok else "Ninguna elegida")
        self.l_why.setText(". ".join([*doubts, *good[:3], *bad[:2]]) + ("." if ok else ""))
        for b in self.this_b:
            b.setEnabled(ok)
        self.this_b[1].setText("Dejar de fijarla" if ok and self.pick.hand.get(k) == "in" else "Fijarla")

    def shown(self) -> list[str]:
        p, (by, x) = self.pick, self.filter
        if x == "!doubt":
            return [k for k in p.sel if p.by_key[k]["doubts"]]
        if x == "!alike":
            return list(dict.fromkeys(k for ab in p.alike() for k in ab))
        if not x:
            return list(p.sel)
        if by == "moment":
            return [k for k in p.sel if p.assigned[k] == x]
        w = ("p" if by == "person" else "t", x)
        return [k for k in p.sel if w in p.who(k)]

    def _set_filter(self, by: str, x: str) -> None:
        self.filter = (by, x)
        self.fill_grid()

    def fill_side(self) -> None:
        p, by = self.pick, self.filter[0]
        rows = [("Todas", len(p.sel), "")]
        if by == "moment":
            c = p.moment_counts()
            rows += [(m["name"], c[m["id"]], m["id"]) for m in p.moments]
        elif by == "team":
            rows += [(n, p.count(("t", t)), t) for t, n in p.team_names.items()]
        else:
            rows += [(d["name"], d["have"], d["id"]) for d in p.people_table()]
        n1, n2 = sum(bool(p.by_key[k]["doubts"]) for k in p.sel), len(p.alike())
        rows += [("Dudosas", n1, "!doubt")] if n1 else []
        rows += [("Muy parecidas", n2, "!alike")] if n2 else []
        self.side_list.clear()
        for text, n, x in rows:
            it = QListWidgetItem()
            it.setData(Qt.UserRole, (by, x))
            it.setSizeHint(QSize(10, 34 if framed() else 30))
            self.side_list.addItem(it)
            f = QWidget()
            f.setAttribute(Qt.WA_TransparentForMouseEvents)
            h = QHBoxLayout(f)
            h.setContentsMargins(6, 0, 8, 0)
            a, b = label(text, wrap=False), label(fmt(n), "muted", wrap=False)
            if x.startswith("!"):
                a.setStyleSheet(f"color: {T.WARN};")
            h.addWidget(a, 1)
            h.addWidget(b)
            self.side_list.setItemWidget(it, f)
            if x == self.filter[1]:
                self.side_list.setCurrentItem(it)
        if framed():
            self.side_list.setFixedHeight(min(len(rows), 12) * 34 + 4)
        r = p.result
        bad = {**r.unmet, **r.short}
        if bad:
            self.b_short.setText(("Con menos: " if framed() else "Por debajo de lo pedido: ") + p._list(bad, 2) + " ›")
            self.b_short.setToolTip("Por debajo de lo pedido: " + p._list(bad, 20))
        self.b_short.setVisible(bool(bad) and bool(p.names))

    def fill_grid(self) -> None:
        p = self.pick
        self.fill_side()
        keys = self.shown()
        name = {"": "La propuesta", "!doubt": "Dudosas", "!alike": "Muy parecidas"}.get(self.filter[1])
        if name is None:
            by, x = self.filter
            name = p.moment_name(x) if by == "moment" else p.label(("p" if by == "person" else "t", x))
        n = len(keys)
        self.heading(f"{name} · {fmt(n)} {'foto' if n == 1 else 'fotos'}",
                     "En cada una, por qué la propongo. Doble clic para verla con las caras en grande.")
        cur, pos = self.cur, self.lw.verticalScrollBar().value()
        self.lw.blockSignals(True)
        self.lw.clear()
        for k in keys:
            it = QListWidgetItem()
            it.setData(Qt.UserRole, k)
            self._tell(it, k)
            self.lw.addItem(it)
        self.lw.blockSignals(False)
        i = keys.index(cur) if cur in keys else (0 if keys else -1)
        self.lw.setCurrentRow(i)
        self._current(keys[i] if keys else "")
        self.lw.verticalScrollBar().setValue(pos)

    def _tell(self, it, k: str) -> None:
        good, bad = self.pick.why(k)
        doubts = self.pick.by_key[k]["doubts"]
        it.setData(Qt.UserRole + 1, doubts[0] if doubts else good[0])
        it.setData(Qt.UserRole + 2, bool(doubts))
        it.setToolTip("\n".join([self.pick.by_key[k]["name"], *("+ " + g for g in good), *("– " + b for b in bad)]))

    def _grid_menu(self, pos) -> None:
        it = self.lw.itemAt(pos)
        if it is None:
            return
        k = it.data(Qt.UserRole)
        self.lw.setCurrentItem(it)
        mn = QMenu(self)
        mn.addAction("Verla en grande", lambda: self.show_faces(k))
        mn.addAction("Quitarla y que entre otra  (X)", lambda: self.swap_now(k))
        mn.addAction("Cambiarla por la que yo elija…  (C)", lambda: self.show_swap(k))
        fixed = self.pick.hand.get(k) == "in"
        mn.addAction("Dejar de fijarla  (F)" if fixed else "Fijarla: que no salga  (F)", lambda: self.toggle_pin(k))
        mn.exec(self.lw.viewport().mapToGlobal(pos))

    # ---- decisiones
    def changed(self) -> None:
        self.save_draft()
        self.refresh_counter()
        if self.page == "grid":
            self.fill_grid()
            self._accept_text()

    def swap_now(self, k: str) -> str | None:
        if not k or k not in self.pick.sel:
            return None
        keys = self.shown() if self.page == "grid" else []
        new = self.pick.swap(k)
        if new is None:
            self.say("No queda ninguna otra buena que poner en su lugar. Con C puedes elegir tú, o quitarla sin cambiarla.")
            return None
        self.cur = new
        if self.page == "grid" and new not in self.shown():           # entra en otro sitio: se sigue donde se estaba
            i = keys.index(k) if k in keys else 0
            left = [x for x in keys if x != k]
            self.cur = left[min(i, len(left) - 1)] if left else new
        self.changed()
        self.say(f"Sale {self.name(k)} y entra {self.name(new)}. Siguen siendo {fmt(len(self.pick.sel))}.")
        return new

    def toggle_pin(self, k: str) -> None:
        if k in self.pick.sel:
            self.pick.pin(k, self.pick.hand.get(k) != "in")
            self.changed()

    def undo(self) -> None:
        if self.pick is None or not self.pick.undo():
            return
        self.save_draft()
        self.go(self.page if self.page != "swap" else "grid") if self.pick.sel else self.go("ask")

    def name(self, k: str) -> str:
        return self.pick.by_key[k]["name"]

    def say(self, text: str) -> None:
        if self.told is not None:
            self.told.setText(text)
            self.told.setVisible(bool(text))

    def _confirm(self, head: str, text: str, yes: str) -> bool:
        b = QMessageBox(QMessageBox.Question, head, text, QMessageBox.NoButton, self)
        ok = b.addButton(yes, QMessageBox.AcceptRole)
        b.addButton("Cancelar", QMessageBox.RejectRole)
        b.exec()
        return b.clickedButton() is ok

    # ================================================================ teclas (las de Events no llegan mientras se ve)
    KEYS = {Qt.Key_X, Qt.Key_C, Qt.Key_F, Qt.Key_P, Qt.Key_Y, Qt.Key_Z, Qt.Key_Space, Qt.Key_Escape, Qt.Key_Return,
            Qt.Key_Enter, Qt.Key_E, Qt.Key_S}

    def eventFilter(self, o, e):
        lw = getattr(self, "lw", None)
        if self.page == "grid" and lw is not None:
            if e.type() == QEvent.Resize and o is not lw:           # las columnas llenan el ancho
                w = e.size().width()
                cols = max(1, w // THUMB_W)
                c = (w - 2) / cols
                lw.setGridSize(QSize(int(c), int((c - 8) / 1.5) + 8 + WHY_H if framed() else int(c * THUMB_H / THUMB_W)))
            elif e.type() == QEvent.KeyPress and o is lw and (e.key() in self.KEYS or e.text().isalpha()):
                self.keyPressEvent(e)                                # la lista se quedaba las letras para buscar
                return True
        return super().eventFilter(o, e)

    def event(self, e):
        if e.type() == QEvent.ShortcutOverride and e.key() in self.KEYS and not (e.modifiers() & Qt.AltModifier):
            e.accept()
            return True
        return super().event(e)

    def keyPressEvent(self, e):
        k, ctrl = e.key(), bool(e.modifiers() & Qt.ControlModifier)
        if ctrl:
            if k == Qt.Key_Z:
                self.undo()
            return
        if k == Qt.Key_Escape:
            return self.back()
        if self.page == "grid" and self.cur:
            if k == Qt.Key_X:
                self.swap_now(self.cur)
            elif k == Qt.Key_C:
                self.show_swap(self.cur)
            elif k == Qt.Key_F:
                self.toggle_pin(self.cur)
            elif k in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
                self.show_faces(self.cur)

    def back(self) -> None:
        if self.page in ("grid", "ask"):
            self.close_view() if self.page == "grid" or not self.pick.sel else self.go("grid")
        else:
            self.go("grid" if self.pick.sel else "ask")


def scroll(w: QWidget, width: int = 0) -> QScrollArea:
    s = QScrollArea()
    s.setWidgetResizable(True)
    s.setFrameShape(QFrame.NoFrame)
    s.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    s.setWidget(w)
    if width:
        s.setFixedWidth(width)
    return s


# ------------------------------------------------------------------ enganche en Events
def view_of(m, adelanto: bool = False) -> PickBase:
    """La vista de «Entrégame» o la de «Adelanto»: cada una vive aparte y la que se usa es `m.pick_view`."""
    views = m.__dict__.setdefault("_pick_views", {})
    if not views:
        m.src.textChanged.connect(lambda _t: close_pick(m))       # otra carpeta: la propuesta era de la de antes
    v = views.get(adelanto)
    if v is None:
        if adelanto:
            from events_adelanto_ui import AdelantoView as View
        else:
            from events_pick_pages import PickView as View
        v = views[adelanto] = View(m)
        m._ev_root.addWidget(v, 1)
        v.hide()
    if getattr(m, "pick_view", None) is not v:
        close_pick(m)
        m.pick_view = v
    return v


def open_pick(m, adelanto: bool = False) -> bool:
    """«Entrégame N» (o «Adelanto»): la vista ocupa la zona de trabajo de Events. Sin sesión analizada, lo dice."""
    if m._working():
        m.status.setText("Espera a que termine lo que está haciendo.")
        toast(m, "Espera a que termine lo que está haciendo")
        return False
    v = view_of(m, adelanto)
    if v.isVisibleTo(m) and v.pick is not None:
        return True
    if not v.start():
        toast(m, "Analiza primero la sesión")
        return False
    m._ev_page.hide()
    v.show()
    v.setFocus()
    return True


def close_pick(m) -> None:
    v = getattr(m, "pick_view", None)
    if v is None or not v.isVisibleTo(m):
        return
    v.pick = None
    v.hide()
    m._ev_page.show()


def toast(m, text: str) -> None:
    import events_layout as EVL
    EVL.toast(m, text)
