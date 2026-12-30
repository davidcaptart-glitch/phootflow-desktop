"""Las tareas de cada módulo en el marco nuevo (D-493, trozo 5; docs/marco_c.md): la barra de abajo y el panel de la tarea elegida.

`Deck` es lo común y cada módulo pone lo suyo (`studio_frame.StudioDeck`). No hace vistas ni estados nuevos: **presta** los widgets que el
módulo ya tiene (`take`) y al apagar los devuelve a su sitio (`drop`).

Dónde vive: con el módulo solo en la ventana, encima de todo (`frame.root`), para bajar junto a los grupos del marco; en un panel de la dividida o
en una ventana suelta, dentro de su propia vista. En la dividida solo enseña sus tareas el panel enfocado."""
from __future__ import annotations

import time
from dataclasses import replace

import shiboken6
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QRegion
from PySide6.QtWidgets import QAbstractButton, QAbstractSpinBox, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QVBoxLayout, QWidget

import settings_link as SL
import shell_bars as SB
import shell_buttons as B
import theme as T
from shell_frame import BAR_W, EDGE_GAP, HAND_KEY, Group, _line

tr = SL.tr
MANY = 10                             # con más tareas que estas, la barra se reparte con el selector
PANEL_W, PINNED_W = 300, 320
NAME_MIN = 100                        # px: del nombre de lo abierto, su icono, unas letras con «…» y la flecha
ENVS = ("studio", "events", "edits", "flow", "graphics", "vector", "fashion", "render", "sculpt", "forms", "library", "video", "motion", "music", "podcast")   # los módulos ya repartidos (Video, Motion y Cinematics, solo si están encendidos)
DASH = "–"
AIR = 7                               # lo que se separan los números del borde de su campo
SIZE_CLASS = {"mouse": ("mouse", "small"), "pen": ("pen", "small"), "touch": ("touch", "touch_slim")}


class Task(B.WordButton):
    """Una tarea. Con `menu`, la flecha (o el clic derecho, o Alt+abajo) enseña sus formas."""

    def __init__(self, *a, menu=None, **k):
        super().__init__(*a, **k)
        self.menu_fn = menu

    def sizeHint(self):
        s = super().sizeHint()
        if self.menu_fn is not None:
            s.setWidth(s.width() + 16)
        return s

    minimumSizeHint = sizeHint

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.menu_fn is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(B.on_fill(self._color) if self.is_on() else T.TEXT_SOFT), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        x, y = self.width() - 17, self.height() / 2 - 2
        p.drawPolyline([QPointF(x - 4, y), QPointF(x, y + 4), QPointF(x + 4, y)])
        p.end()

    def mousePressEvent(self, e):
        if self.menu_fn is not None and (e.button() == Qt.RightButton or e.position().x() > self.width() - 28):
            self.menu_fn(self)
            return
        super().mousePressEvent(e)

    def keyPressEvent(self, e):
        if self.menu_fn is not None and e.key() == Qt.Key_Down and e.modifiers() & Qt.AltModifier:
            self.menu_fn(self)
            return
        super().keyPressEvent(e)


class Heads(QObject):
    """Las cabeceras plegables del panel: raya encima, la palabra en Oxanium y la flecha a la derecha."""

    def eventFilter(self, w, e):
        if e.type() != QEvent.Paint:
            return False
        p = QPainter(w)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(QRect(0, 0, w.width(), 1), QColor(T.EDGE))
        hot = w.underMouse() or w.hasFocus()
        p.setFont(T.ui_font(T.UI_TITLE, 15, 600))
        p.setPen(QColor(T.TEXT_STRONG if hot else T.TEXT_SOFT))
        p.drawText(QRectF(0, 1, w.width() - 24, w.height() - 1), Qt.AlignVCenter | Qt.AlignLeft, w.property("mcTitle") or "")
        p.setPen(QPen(QColor(T.TEXT_STRONG if hot else T.TEXT_SOFT), 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        x, y, d = w.width() - 10, w.height() / 2, -1 if w.isChecked() else 1
        p.drawPolyline([QPointF(x - 4, y - 2 * d), QPointF(x, y + 2 * d), QPointF(x + 4, y - 2 * d)])
        if w.hasFocus():
            p.setPen(QPen(QColor(T.TEXT_STRONG), 1))
            p.drawRoundedRect(QRectF(w.rect()).adjusted(.5, 2.5, -.5, -.5), 5, 5)
        p.end()
        return True


class Ring(QWidget):
    """El borde del ajuste que se queda solo."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.hide()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(T.EDGE_HOVER), 1))
        p.drawPath(B.frame_path(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 11, 13))
        p.end()


def ticks(tone: str) -> str:
    """Las casillas de las listas de un panel, con el color del módulo y la marca que deja `make_app` al arrancar."""
    import os
    import tempfile
    mark = os.path.join(tempfile.gettempdir(), "phootflow_check.svg").replace("\\", "/")
    return f"""
QWidget#mcPanel QListWidget::indicator {{ width: 14px; height: 14px; border: 1px solid {T.EDGE_HOVER}; border-radius: 4px; background: {T.SURFACE_2}; }}
QWidget#mcPanel QListWidget::indicator:checked {{ background: {tone}; border-color: {tone}; image: url({mark}); }}
"""


def css(tone: str, mode: str = "mouse") -> str:
    hit = {"touch": 44, "pen": 36}.get(mode, 34) - 2
    text, title = T.ui_css(T.UI_TEXT), T.ui_css(T.UI_TITLE)
    return f"""
QWidget#mcPanel QLabel, QWidget#mcPanel QPushButton, QWidget#mcPanel QCheckBox, QWidget#mcPanel QComboBox, QWidget#mcPanel QLineEdit,
QWidget#mcPanel QToolButton, QWidget#mcPanel QTabBar, QWidget#mcPanel QListWidget {{ {text} font-size: 14px; }}
QWidget#mcPanel QAbstractSpinBox {{ {text} font-size: 14px; min-height: {hit - 6}px; padding: 0 2px 0 0; }}
QWidget#mcPanel QScrollArea, QWidget#mcPanel QScrollArea > QWidget > QWidget, QWidget#mcPanel QStackedWidget {{ background: transparent; border: none; }}
QWidget#mcPanel QLabel#mcPTitle {{ {title} font-size: 19px; font-weight: 600; color: {T.TEXT_STRONG}; }}
QWidget#mcPanel QPushButton {{ min-height: {hit}px; border: 1px solid {T.SURFACE_3}; border-radius: 9px; background: {T.SURFACE_3}; color: {T.TEXT_STRONG};
    padding: 0 3px; font-weight: 500; }}
QWidget#mcPanel QPushButton:hover {{ border-color: {T.EDGE_HOVER}; }}
QWidget#mcPanel QPushButton:focus {{ border-color: {T.TEXT_STRONG}; }}
QWidget#mcPanel QPushButton:checked {{ border-color: {tone}; background: {T.SURFACE_4}; }}
QWidget#mcPanel QPushButton:disabled {{ color: {T.MUTED}; }}
QWidget#mcPanel QPushButton#section {{ min-height: 36px; max-height: 36px; border: 0; background: transparent; padding: 0; }}
QWidget#mcPanel QPushButton#mcSmall {{ min-height: {min(hit, 28) if hit < 34 else hit}px; max-height: {hit}px; min-width: {hit - 10 if mode != 'mouse' else 18}px; background: transparent; border-color: transparent;
    color: {T.TEXT_SOFT}; padding: 0 5px; }}
QWidget#mcPanel QPushButton#mcSmall:hover, QWidget#mcPanel QPushButton#mcSmall:checked {{ color: {T.TEXT_STRONG}; background: {T.SURFACE_3}; }}
QWidget#mcPanel QPushButton#mcSmall[shut="true"] {{ font-size: {20 if mode != 'mouse' else 14}px; }}
QWidget#mcPanel QPushButton#mcSmall:focus {{ border-color: {T.TEXT_STRONG}; }}
QWidget#mcPanel QPushButton#stAdd {{ min-height: {max(hit, 34)}px; padding: 0 2px; font-size: 13px; }}
QWidget#mcPanel QWidget#mcRefs QPushButton {{ font-size: 12px; }}
QWidget#mcPanel QFrame#stHisto {{ background: transparent; border: 0; }}
QWidget#mcPanel QCheckBox {{ spacing: 5px; font-size: 13px; }}
QWidget#mcPanel QCheckBox::indicator {{ width: 15px; height: 15px; border-radius: 4px; border: 1px solid {T.MUTED}; background: {T.SURFACE_2}; }}
QWidget#mcPanel QCheckBox::indicator:checked {{ background: {tone}; border-color: {tone}; }}
QWidget#mcPanel QListWidget::item:selected {{ background: {T.SURFACE_4}; color: {T.TEXT_STRONG}; }}
"""


class Panel(Group):
    """El panel de la tarea: título, «Fijar» y ×, y debajo las páginas del módulo."""

    def __init__(self, deck, parent):
        super().__init__(parent, tr("Ajustes"))
        self.deck, self.cut = deck, 18
        self.setObjectName("mcPanel")
        v = QVBoxLayout(self)
        v.setContentsMargins(15, 11, 8, 14)
        v.setSpacing(6)
        h = self.head = QHBoxLayout()
        h.setContentsMargins(0, 0, 4, 0)
        h.setSpacing(4)
        self.title = QLabel()
        self.title.setObjectName("mcPTitle")
        h.addWidget(self.title, 1)
        self.pin = QPushButton(tr("Fijar"))
        self.pin.setCheckable(True)
        self.pin.setToolTip(tr("Fijado, el panel no se cierra al tocar el lienzo"))
        self.pin.toggled.connect(deck.set_pinned)
        self.shut = QPushButton("×")
        self.shut.setProperty("shut", True)
        self.shut.setAccessibleName(tr("Cerrar el panel"))
        self.shut.setToolTip(tr("Cerrar el panel"))
        self.shut.clicked.connect(deck.close)
        for b in (self.pin, self.shut):
            b.setObjectName("mcSmall")
            b.setCursor(Qt.PointingHandCursor)
            h.addWidget(b)
        v.addLayout(h)
        self.box = QVBoxLayout()
        self.box.setSpacing(6)
        v.addLayout(self.box, 1)
        self.ring = Ring(self)


class WorkCard(QAbstractButton):
    """Una sesión de las últimas: su miniatura, su nombre y cuándo se trabajó."""
    W, H, PIC = 200, 172, 124

    def __init__(self, ctl, r, color: str):
        super().__init__()
        self.ctl, self.r, self.color = ctl, r, color
        self.setFixedSize(self.W, self.H)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setAttribute(Qt.WA_Hover, True)
        import shell_welcome as SW
        self.when = SW.when_text(r.when, time.time())
        self.setText(r.name)
        self.setAccessibleName(f"{r.name}. {self.when}")
        self.setToolTip(f"{r.name}\n{r.path}")

    def paintEvent(self, _e):
        import recent_works_ui as RWU
        import shell_shortcuts_ui as SSU
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        over = self.underMouse() or self.hasFocus()
        p.setPen(QPen(QColor(self.color if over else T.LINE), 2 if over else 1))
        p.setBrush(QColor(T.SURFACE_2 if over else T.SURFACE))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 8, 8)
        box, pm = QRect(4, 4, self.W - 8, self.PIC - 4), self.ctl.pic(self.r)
        if pm is not None and not pm.isNull():
            RWU.rounded(p, pm, box, 6)
        else:
            p.drawPixmap(box.center().x() - 16, box.center().y() - 16, SSU.picture(self.r.icon, 32))
        for y, px, w, c, t in ((self.PIC + 5, 14, QFont.DemiBold, T.TEXT_STRONG, self.text()), (self.PIC + 25, 12, QFont.Normal, T.TEXT_SOFT, self.when)):
            f = T.ui_font(T.UI_TEXT, px)
            f.setWeight(w)
            p.setFont(f)
            p.setPen(QColor(c))
            p.drawText(QRect(10, y, self.W - 20, 20), Qt.AlignVCenter | Qt.AlignLeft, QFontMetrics(f).elidedText(t, Qt.ElideRight, self.W - 20))
        p.end()


class Blank(QWidget):
    """Lo que se dice cuando no hay nada que ver: qué hacer y su botón."""

    def __init__(self, parent, env: str, go):
        super().__init__(parent)
        self.env = env
        self.setObjectName("mcBlank")
        self.setAttribute(Qt.WA_StyledBackground, True)
        v = QVBoxLayout(self)
        v.setSpacing(12)
        v.addStretch(1)
        self.title, self.text = QLabel(), QLabel()
        for x, name in ((self.title, "mcBTitle"), (self.text, "mcBText")):
            x.setObjectName(name)
            x.setAlignment(Qt.AlignCenter)
            x.setWordWrap(True)
            v.addWidget(x)
        self.go = B.WordButton("", "", env)
        self.go.clicked.connect(lambda _=False: go())
        self.go.set_on(True)
        v.addWidget(self.go, 0, Qt.AlignHCenter)
        self.last = QLabel(tr("Tus últimas sesiones"))
        self.last.setObjectName("mcBText")
        self.last.setAlignment(Qt.AlignCenter)
        v.addSpacing(18)
        v.addWidget(self.last)
        self.works = QHBoxLayout()
        self.works.setSpacing(14)
        self.works.setAlignment(Qt.AlignHCenter)
        v.addLayout(self.works)
        self.last.hide()
        self.cards, self.ctl, self.color, self.with_works = [], None, "", False
        v.addStretch(1)
        self.setStyleSheet(f"QWidget#mcBlank {{ background: {T.BG}; }} QLabel#mcBTitle {{ {T.ui_css(T.UI_TITLE)} font-size: 26px; font-weight: 600; color: {T.TEXT_STRONG}; }}"
                           f" QLabel#mcBText {{ {T.ui_css(T.UI_TEXT)} font-size: 16px; color: {T.TEXT_SOFT}; }}")
        self.hide()

    def sessions(self) -> list:
        """Las últimas que siguen en su sitio; las que caben."""
        n = min(4, (self.width() - 40) // (WorkCard.W + 14))
        return [r for r in self.ctl.all if r.kind == "session" and not r.missing][:max(0, n)] if self.with_works and self.ctl is not None else []

    def fill(self, *_a) -> None:
        rows = self.sessions()
        if [(c.r, c.color) for c in self.cards] == [(r, self.color) for r in rows]:
            return
        for c in self.cards:
            self.works.removeWidget(c)
            c.hide()
            c.deleteLater()
        self.cards = []
        for r in rows:
            c = WorkCard(self.ctl, r, self.color)
            c.clicked.connect(lambda _=False, r=r: self.ctl.open(replace(r, target=self.env)))      # aquí, aunque la última vez fuera en otro módulo
            self.works.addWidget(c)
            self.cards.append(c)
        self.last.setVisible(bool(rows))

    def _pictured(self, path: str) -> None:
        for c in self.cards:
            if c.r.path == path:
                c.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.fill()

    def say(self, fc, title: str, text: str, word: str = "", works: bool = False) -> None:
        """`works`: debajo, las últimas sesiones (sin carpeta abierta)."""
        ctl = getattr(fc.shell, "recent_works", None)
        if works and self.ctl is None and ctl is not None:
            self.ctl = ctl
            ctl.changed.connect(self.fill)
            ctl.pictured.connect(self._pictured)
            if not ctl.read:
                ctl.refresh()
        self.with_works, self.color = works, fc.shade(self.env)
        self.fill()
        self.title.setText(title)
        self.text.setText(text)
        self.go.set_word(word)
        self.go.setVisible(bool(word))
        self.go.set_mode(fc.mode or "mouse")
        self.go.set_key(self.env, fc.shade(self.env))
        self.show()
        self.raise_()


class _Shown(QObject):
    """El módulo vuelve a verse: sus tareas se colocan ya con la ventana cambiada."""

    def __init__(self, deck):
        super().__init__(deck)
        self.deck = deck

    def eventFilter(self, _w, e):
        if e.type() == QEvent.Show:
            self.deck.soon.start()
        return False


class Deck(QObject):
    """Lo que un módulo enseña en el marco: `specs` (las tareas), `value(clave)`, `press(clave)`, `page(clave)` y `overflow` (qué pasa a «Más»)."""
    env = ""
    dock = None                       # «Antes y después» junto a la foto (`compare_dock`), en los módulos con `photo`
    overflow: tuple = ()
    parts: tuple = ()                 # (clave, palabra, tareas): el selector de arriba (D-505); lo que no está en ninguna sale siempre

    def __init__(self, fc, view):
        super().__init__(view)
        self.fc, self.view = fc, view
        self._undo: list = []          # cómo se devuelve lo prestado
        self.at = ""                   # la página abierta («» = panel cerrado)
        self.tucked = self.solo = False
        self.enabled, self.by_tab = True, False           # para `fold_panel.tab`: Tab lo esconde todo a la vez
        self.tone = ""
        self.host = view
        self.bar = Group(view, tr("Tareas"))
        self.bar.cut, self.bar.square = 18, True
        self.lay = None
        self.bt: dict[str, Task] = {}
        self.order: list = []          # claves y None (la raya)
        self.lines: list = []
        self.hidden: list[str] = []
        self.panel = Panel(self, view)
        self.extra: list[Group] = []   # otros grupos del módulo (la tira, el navegador…)
        self._tall: list = []          # los altos de lo prestado
        self._shut: list[Group] = []   # los que se veían al pasar a otro módulo
        self._aired: list = []
        self._undo.append(self._airless)
        self.panel.pin.setChecked(self.pinned())
        self.soon = QTimer(self)
        self.soon.setSingleShot(True)
        self.soon.setInterval(40)
        self.soon.timeout.connect(self.sync)
        self._was: list = []           # dónde estaban los grupos la última vez, para la mascota
        self.nudge = QTimer(self, singleShot=True, interval=60)
        self.nudge.timeout.connect(self._nudge)
        self._awake = _Shown(self)
        view.installEventFilter(self._awake)
        self._undo.append(lambda: view.removeEventFilter(self._awake))
        view.marco_flota = True
        view.mc = self
        folds = getattr(view, "fold_panels", None)
        if folds is not None:
            old = list(folds)
            folds[:] = [self]
            self._undo.append(lambda: folds.__setitem__(slice(None), old))
        self.part, self.sel, self.picks = "", None, {}
        if self.parts and sum(1 for s in self.specs if s) > MANY:
            self._selector()
        self.build()
        photo = self.photo()
        if photo is not None:
            import compare_dock as CD
            self.dock = CD.Dock(self, photo, view.set_compare)
            self.extra.append(self.dock)
            self._undo.append(lambda: (photo.removeEventFilter(self.dock), setattr(photo.cmp, "top", 0)))
        for g in (self.bar, self.panel):
            import assistant_ui as AU
            g.setProperty(AU.AVOID, True)

    # ------------------------------------------------------------ el selector de arriba (D-505)
    def _selector(self) -> None:
        g = self.sel = Group(self.view, tr("Parte de la barra de tareas"))
        h = QHBoxLayout(g)
        g.cut, g.square = 14, True
        h.setContentsMargins(5, 0, 5, 0)
        h.setSpacing(0)
        for k, word, tasks in self.parts:
            b = self.picks[k] = Task(tr(word), "", self.env, " · ".join(tr(s[1]) for s in self.specs if s and s[0] in tasks))
            b.clicked.connect(lambda _=False, k=k: self._picked(k))
            h.addWidget(b)
        self.extra.append(g)
        self.part = str(self.fc.shell.s.value(self._key("part"), "") or "")
        if self.part not in self.picks:
            self.part = self.parts[0][0]

    def part_of(self, key: str) -> str:
        return next((k for k, _w, tasks in self.parts if key in tasks), "") if self.sel is not None else ""

    def set_part(self, part: str) -> None:
        if part and part != self.part:
            self.part = part
            self.fc.shell.s.setValue(self._key("part"), part)

    def choose(self, part: str) -> None:
        """Lo elige la persona: cambia la barra."""
        self.set_part(part)
        self.sync()

    def _picked(self, part: str) -> None:
        if self.picks[part].menu_fn is not None:
            self.picks[part].menu_fn(self.picks[part])
        else:
            self.choose(part)

    def _parts_menu(self, b) -> None:
        """El selector en un solo botón: las otras partes, en su desplegable."""
        m = self._sel_menu = QMenu(b)
        for k, o in self.picks.items():
            a = m.addAction(o.word(), lambda k=k: self.choose(k))
            a.setToolTip(o.toolTip())
            a.setEnabled(o.isEnabled())
            a.setCheckable(True)
            a.setChecked(k == self.part)
        m.popup(b.mapToGlobal(QPoint(0, b.height() + 8)))

    def dress(self, level: int, cls: str) -> None:
        """El selector: 0 entero, 1 estrecho y 2 en un solo botón, con las demás partes en su desplegable."""
        for k, b in self.picks.items():
            one = level == 2 and k == self.part
            if (b.menu_fn is not None) != one:
                b.menu_fn = self._parts_menu if one else None
                b.updateGeometry()
            b.set_mode({"pick_touch": "pick_touch_slim"}.get(cls, "pick_slim") if level else cls)
            b.setVisible(level < 2 or one)
        self.sel.layout().invalidate()

    def _cut_name(self, short: int, really: bool = True) -> bool:
        """Acorta con «…» el nombre de lo abierto (entero, al pasar por encima) para que el selector siga arriba."""
        fc = self.fc
        now, noted = fc.b_name.width(), not fc.notice.isHidden()
        if now - short < NAME_MIN:
            return False
        if really:
            fc.b_name.setFixedWidth(now - short)
            fc.left.layout().invalidate()
            fc.left.resize(fc.left.layout().sizeHint().width(), fc.left.height())
            if noted:
                fc.notice.move(fc.notice.x() - short, fc.notice.y())
        return True

    def has_sel(self) -> bool:
        """Si el selector viene a cuento ahora."""
        return True

    def has_panel(self) -> bool:
        """Si el panel tiene algo que enseñar ahora."""
        return True

    def margin_layout(self):
        """La distribución que se aparta para dejar sitio a los mandos."""
        return self.view.layout()

    def away(self) -> list[str]:
        """Las tareas de las otras partes."""
        return [t for k, _w, tasks in self.parts if k != self.part for t in tasks] if self.sel is not None else []

    def _place_sel(self, d: dict) -> int:
        """Arriba y centrado, a la altura del marco. Si no cabe, se estrecha, acorta el nombre y acaba en un solo botón; solo si ni así, va
        encima de las tareas. Devuelve lo que sube el suelo."""
        g, fc = self.sel, self.fc
        if g is None or not self.has_sel():
            return 0
        cls = {"pen": "pick_pen", "touch": "pick_touch"}.get(fc.mode, "pick")
        self.dress(0, cls)
        g.setFixedHeight(fc.d["group"])
        w, r = g.layout().sizeHint().width(), d["r"]
        if self.host is self.view:
            y, a, b = r.top() + 6, r.left() + EDGE_GAP, r.right() + 1 - EDGE_GAP
            if self.at and self.panel_side() != "left":
                b -= self.width_of(self.at) + 12
            elif self.at:
                a += self.width_of(self.at) + (self.bar.width() if self.pen_side() else 0) + 24
            mid = (a + b) // 2
        else:
            y, a, b, mid = fc.left.y(), fc.left.geometry().right() + 13, fc.right.x() - 12, self.host.width() // 2
            if not fc.notice.isHidden():
                a = fc.notice.geometry().right() + 13
            for level in (0, 1, 2):
                self.dress(level, cls)
                w = g.layout().sizeHint().width()
                if b - a >= w:
                    break
                if level and self._cut_name(w - (b - a)):
                    a -= w - (b - a)
                    break
            else:                                         # ni en un botón: entero, encima de las tareas
                self.dress(0, cls)
                w = g.layout().sizeHint().width()
        if b - a >= w and not (self.host is self.view and r.width() < 2 * PANEL_W + w):
            g.setGeometry(max(a, min(mid - w // 2, b - w)), y, w, g.height())
            return 0
        x = self.bar.x() + (self.bar.width() - w) // 2 if not self.pen_side() else (d["left"] + r.right() + 1 - EDGE_GAP - w) // 2
        y = (self.bar.y() if not self.pen_side() else d["floor"]) - g.height() - 6
        g.setGeometry(max(r.left() + 4, x), y, w, g.height())
        return g.height() + 6

    # ------------------------------------------------------------ lo prestado
    def take(self, w: QWidget) -> QWidget:
        """Saca un widget de su sitio; al apagar vuelve al mismo, igual de visible."""
        import fold_panel as FP
        self._note_heights(w)
        lay, par, shown = FP.find_layout(w), w.parentWidget(), not w.isHidden()
        i = lay.indexOf(w) if lay is not None else -1
        stretch = lay.stretch(i) if hasattr(lay, "stretch") and i >= 0 else 0
        cell = lay.getItemPosition(i) if i >= 0 and hasattr(lay, "getItemPosition") and hasattr(lay, "addWidget") else None      # en una rejilla
        role = lay.getWidgetPosition(w) if i >= 0 and hasattr(lay, "getWidgetPosition") else None                               # en un formulario
        if role is not None:
            cell = None
        if i >= 0:
            lay.takeAt(i)

        def back():
            own = FP.find_layout(w)
            if own is not None:
                own.removeWidget(w)
            if cell is not None and not hasattr(lay, "insertWidget"):
                lay.addWidget(w, *cell)
            elif role is not None:
                lay.setWidget(role[0], role[1], w)
            elif i >= 0:
                lay.insertWidget(min(i, lay.count()), w, stretch)
            else:
                w.setParent(par)
            w.setVisible(shown)
        self._undo.append(back)
        return w

    def _note_heights(self, w: QWidget) -> None:
        """Los altos de lo prestado: el `min-height` del panel los pisa y, al salir de él, Qt deja el mínimo en 0."""
        big = SB.MIN_HIT.get(self.fc.mode, 0)
        for x in (w, *w.findChildren(QWidget)):
            own = x.property("ownHeight") if big else None              # en Lápiz o Táctil el alto de ahora es el del modo, no el suyo
            self._tall.append((x, *(own or ((0 if big and isinstance(x, SB.HIT_KINDS) else x.minimumHeight()), x.maximumHeight()))))

    def _own_heights(self) -> None:
        big = SB.MIN_HIT.get(self.fc.mode, 0)
        for x, low, high in reversed(self._tall):
            if not shiboken6.isValid(x):
                continue
            if big and isinstance(x, SB.HIT_KINDS):                     # lo pondrá al volver a Ratón (`shell_bars._own_heights`)
                x.setProperty("ownHeight", [low, high] if low else None)
                low = max(low, x.minimumHeight())
            if x.maximumHeight() != high and (high == SB.FREE or not x.objectName().startswith("qt_")):
                x.setMaximumHeight(high)
            if x.minimumHeight() != low:
                x.setMinimumHeight(low)
        self._tall = []

    def put(self, obj, name: str, value) -> None:
        """Cambia un atributo mientras dure el marco."""
        own, old = name in getattr(obj, "__dict__", {}), getattr(obj, name, None)
        setattr(obj, name, value)
        self._undo.append(lambda: setattr(obj, name, old) if own else delattr(obj, name))

    def tint(self, sliders, tone: str) -> None:
        """Los reguladores del lápiz, que van sobre el lienzo, en el color del módulo."""
        for w in sliders:
            if "ACCENT" in vars(w):
                w.ACCENT = tone
            else:
                self.put(w, "ACCENT", tone)
            w.update()

    def hide_for_now(self, w: QWidget) -> None:
        shown = not w.isHidden()
        w.hide()
        self._undo.append(lambda: w.setVisible(shown))

    def _nudge(self) -> None:
        """Las filas han cambiado de sitio: la mascota busca el suyo, para no quedar encima de un botón."""
        a = getattr(self.fc.shell, "assistant", None)
        if a is not None and a.isVisible() and getattr(a, "framed", False):
            a._place()

    def drop(self) -> None:
        self.soon.stop()
        self.nudge.stop()
        self.lone(None, False)
        self.margin_layout().setContentsMargins(0, 0, 0, 0)       # antes que nada: con lo de siempre de vuelta, el hueco agrandaría la ventana
        for f in reversed(self._undo):
            f()
        self._undo = []
        # lo prestado ya ha vuelto, pero PySide apunta de quién es cada cosa al buscarla y sigue creyéndola del panel: al borrarlo, los botones
        # que la vista guarda dejarían de valer («already deleted»). Buscarla otra vez desde la vista lo pone bien
        self.view.findChildren(QWidget)
        self._own_heights()
        for g in (self.bar, self.panel, *self.extra):
            g.hide()
            g.shade.deleteLater()
            g.deleteLater()
        self.view.mc = None
        self.view.marco_flota = False
        self.margin_layout().setContentsMargins(0, 0, 0, 0)
        self.deleteLater()

    # ------------------------------------------------------------ montar
    def build(self) -> None:
        raise NotImplementedError

    icons: dict = {}                  # tarea → su dibujo (`assets/interfaz/barra`), en los módulos con iconos y nombre (D-512)

    def short(self, key: str, value: str) -> str:
        """El valor que va junto al dibujo; entero, en la ayuda y para el lector de pantalla."""
        return value

    def add_tasks(self, specs) -> None:
        for s in specs:
            self.order.append(s and s[0])
            if s is None:
                continue
            key, word, tip, samples, menu = s
            b = Task(word, lambda k=key: self.value(k), self.env, tip, samples=samples and [(word, x) for x in samples], menu=menu)
            b.clicked.connect(lambda _=False, k=key: self.press(k))
            if key in self.icons:
                b.set_task_icon(self.icons[key], lambda v, k=key: self.short(k, v))
            self.bt[key] = b
            b.setParent(self.bar)

    def _arrange(self, vertical: bool, cls: str, out) -> None:
        """La fila (o, con el lápiz, la columna) con lo que cabe."""
        # en columna todas miden lo que la más ancha: si llega una cifra, hay que volver a medir
        key = (vertical, cls, tuple(out), vertical and tuple(bool(b.icon_name and b._small(b.value())) for b in self.bt.values()))
        if getattr(self, "_shape", None) == key:
            return
        self._shape, away = key, self.away()
        self.hidden = [k for k in out if k not in away]
        if self.lay is not None:
            while self.lay.count():
                self.lay.takeAt(0)
            QWidget().setLayout(self.lay)
        for x in self.lines:
            x.hide()
            x.deleteLater()
        self.lines = []
        self.lay = (QVBoxLayout if vertical else QHBoxLayout)(self.bar)
        self.lay.setContentsMargins(7, 7, 7, 7)
        self.lay.setSpacing(0)
        gap, wide = (7 if cls in ("mouse", "pen", "touch") else 3), 0
        for b in self.bt.values():
            b.set_mode(cls)
            b.setMinimumWidth(0)
            b.setMaximumWidth(16777215)
        if vertical:
            wide = max(b.sizeHint().width() for k, b in self.bt.items() if k not in out)
        last = None
        for k in self.order:
            if k is None:
                if last is not None:
                    last = "line"
                continue
            b = self.bt[k]
            b.setVisible(k not in out)
            if k in out:
                continue
            if last == "line" and not vertical:
                ln = _line(True, 30)
                ln.setStyleSheet(f"background: {T.EDGE};")
                self.lines.append(ln)
                self.lay.addSpacing(gap)
                self.lay.addWidget(ln, 0, Qt.AlignVCenter)
                ln.show()                                 # ya, o la barra se mide sin ella
                self.lay.addSpacing(gap)
            if wide:
                b.setFixedWidth(wide)
            self.lay.addWidget(b)
            last = k
        self.lay.activate()

    def _need(self, vertical: bool, cls: str, out) -> int:
        n = 16
        last = None
        for k in self.order:
            if k is None:
                last = last and "line"
                continue
            if k in out:
                continue
            b = self.bt[k]
            b._mode, old = cls, b._mode
            z = b.sizeHint()
            b._mode = old
            n += z.height() if vertical else z.width() + ((2 * (7 if cls in ("mouse", "pen", "touch") else 3) + 1) if last == "line" else 0)
            last = k
        return n

    def fit(self, room: int, vertical: bool) -> None:
        mode = self.fc.mode or "mouse"
        base = self.away()
        for cls in SIZE_CLASS[mode]:
            if self._need(vertical, cls, base) <= room:
                return self._arrange(vertical, cls, base)
        for k in self.overflow:
            if k not in base:
                base.append(k)
            if self._need(vertical, cls, base) <= room:
                break
        self._arrange(vertical, cls, base)

    # ------------------------------------------------------------ dónde está
    def alone(self) -> bool:
        """El módulo ocupa la zona de trabajo de la ventana principal."""
        s = self.fc.shell
        return self.view.window() is s and s.stack.currentWidget() is self.view

    def showing(self) -> bool:
        if self.tucked or not self.view.isVisible():
            return False
        s = self.fc.shell
        return self.alone() or self.view.window() is not s or self.fc.env == self.env or self.env in getattr(s, "_lent", {})      # prestado a un espacio

    def _host(self) -> QWidget:
        h = self.fc.root if self.alone() else self.view
        if h is not self.host:
            self.host = h
            for g in (self.bar, self.panel, *self.extra):
                on = not g.isHidden()
                g.shade.setParent(h)
                g.setParent(h)
                g.setVisible(on)
        return h

    def area(self) -> dict:
        """El sitio libre, en coordenadas de `host`: `r` (el de la vista), `top` y `low` (hasta dónde llegan los grupos) y `a`, `b` (el hueco de abajo)."""
        h, fc = self._host(), self.fc
        r = QRect(self.view.mapTo(h, QPoint(0, 0)) if h is not self.view else QPoint(0, 0), QWidget.size(self.view))     # en Edits, `size` es un selector
        d = {"r": r, "top": r.top() + 12, "low": r.bottom() + 1, "a": r.left() + EDGE_GAP, "b": r.right() + 1 - EDGE_GAP, "left": r.left() + EDGE_GAP}
        if h is self.view:
            seen = self.view.visibleRegion().boundingRect()          # en un panel estrecho la vista es más ancha que él y se desplaza
            if seen.width() > 200:
                r = d["r"] = QRect(seen.left(), r.top(), seen.width(), r.height())
                d.update(a=r.left() + EDGE_GAP, b=r.right() + 1 - EDGE_GAP, left=r.left() + EDGE_GAP)
            d["bottom"] = r.bottom() + 1 - EDGE_GAP
            return d
        d["top"], d["bottom"] = max(fc.top, r.top()), h.height() - EDGE_GAP
        if fc.pinned() and h.width() >= 1280:
            d["left"] = EDGE_GAP + BAR_W + 8
        d["a"] = d["left"]
        if fc.has_left:
            d["a"] = max(d["a"], fc.low_left.geometry().right() + 13)
        if fc.host is not None:
            x = fc.low_right.geometry()
            if fc.mode == "pen":
                left = min(x.left(), fc.low_left.x() if fc.has_left else x.left())
                d["a"], d["b"] = (max(d["a"], x.right() + 13), h.width() - EDGE_GAP) if left < h.width() / 2 else (d["left"], left - 12)
            else:
                d["b"] = x.left() - 12
        d["b"] = min(d["b"], r.right() + 1 - EDGE_GAP)
        return d

    def pen_side(self) -> str:
        """Con el lápiz, tareas y panel van al lado contrario de la mano."""
        if self.fc.mode != "pen":
            return ""
        return "right" if self.fc.shell.s.value(HAND_KEY, "right") == "left" else "left"

    def panel_side(self) -> str:
        """El lado del panel de la tarea."""
        return self.pen_side() or "right"

    def place(self) -> None:
        if self.solo or not self.fc.on:
            return
        show, m = self.showing(), [0, 0, 0, 0]
        if self.alone():                                                 # las vistas junto al nombre, solo las del módulo que se ve
            for o in decks(self.fc.shell):
                if o is not self and getattr(o, "v_box", None) is not None and not o.alone():      # un espacio y la escena que lleva dentro están los dos
                    o.v_box.hide()
        side = self.pen_side()
        if not self.view.isVisible():                    # otro módulo en su sitio: nada suyo queda encima
            for g in self.extra:
                if not g.isHidden():
                    self._shut.append(g)
                    g.hide()
        else:
            for g in self._shut:
                g.show()
            self._shut = []
            d = self.area()
            r = d["r"]
            low_h = self.fc.low if self.host is not self.view else 0
            if side:
                y1 = d["bottom"] - (low_h - EDGE_GAP + 8 if low_h else 0)
                self.fit(y1 - d["top"], True)
                z = self.lay.sizeHint()
                x = d["left"] if side == "left" else r.right() + 1 - EDGE_GAP - z.width()
                self.bar.setGeometry(x, d["top"], z.width(), z.height())
                floor = y1
            else:
                self.fit(d["b"] - d["a"], False)
                z = self.lay.sizeHint()
                x = max(d["a"], (d["a"] + d["b"] - z.width()) // 2)
                self.bar.setGeometry(x, d["bottom"] - z.height(), min(z.width(), max(60, r.right() + 1 - EDGE_GAP - x)), z.height())
                floor = d["bottom"] - z.height() - 8
            d["floor"] = min(floor, r.bottom() + 1)
            up = self._place_sel(d)
            self._up = up
            d["floor"] -= up
            if self.at and self.has_panel():
                w = min(self.width_of(self.at), r.width() - 2 * EDGE_GAP)
                self.panel.setFixedWidth(w)
                gap = self.side_w() + 12 if side else 0
                at_left = self.panel_side() == "left"
                x = d["left"] + gap if at_left else r.right() + 1 - EDGE_GAP - w - gap
                room = max(160, (d["floor"] if side else min(d["floor"], d["bottom"] - low_h - 4)) - d["top"])
                self.panel.setGeometry(x, d["top"], w, min(room, self.need_h(w)))
                if show and r.width() - w - 30 >= 400:          # la foto se aparta; en un panel muy estrecho, el panel va encima
                    if at_left:
                        m[0] = x + w + 14 - r.left()
                    else:
                        m[2] = r.right() + 1 - x + 14
                elif show and side:
                    m[0 if side == "left" else 2] = self.side_w() + EDGE_GAP + 8
            self.lay_extra(d, show, m)
            if self.dock is not None:
                self.dock.lay(d, show and self.can_compare(), m)
        if self.sel is not None:
            self.sel.setVisible(show and self.has_sel())
        lay = self.margin_layout()
        if lay.contentsMargins() != _margins(m):
            lay.setContentsMargins(*m)
        self.bar.setVisible(show)
        self.panel.setVisible(show and bool(self.at) and self.has_panel())
        for g in (*self.extra, self.panel, self.bar):
            if g.isVisible():
                g.raise_()
        if self.fc.pop is not None:
            self.fc.pop.raise_()
        if self.host is not self.view:                                   # la mascota se aparta ya, sin esperar a su repaso
            now = [g.geometry() for g in (*self.extra, self.panel, self.bar) if g.isVisible()]
            if now != self._was:
                self._was = now
                self.nudge.start()

    def photo(self):
        """El lienzo con la foto y su «antes» (`cmp`), si el módulo lo tiene: con él sale «Antes y después» a su lado."""
        return None

    def can_compare(self) -> bool:
        """¿Hay una foto a la vista que comparar? Al recortar, no."""
        return True

    def lay_extra(self, d: dict, show: bool, m: list) -> None:
        """Los otros grupos del módulo; `m` = lo que se aparta la vista."""

    def side_w(self) -> int:
        """Con el lápiz, lo que ocupan de ancho las tareas."""
        return self.bar.width()

    def width_of(self, key: str) -> int:
        return 360 if self.fc.mode == "touch" else PINNED_W if self.pinned() else PANEL_W

    def need_h(self, w: int) -> int:
        """Lo que ocupa de alto lo que enseña el panel."""
        return 2000

    def low_need(self) -> int:
        """Lo que las tareas bajan más que los grupos del marco (para la tira del Historial y Colaboración)."""
        return 0 if self.pen_side() or not self.showing() else self.bar.height() + 2 * EDGE_GAP - 8 + getattr(self, "_up", 0)

    # ------------------------------------------------------------ el panel
    def _key(self, what: str) -> str:
        return f"marco/{self.env}/{what}"

    PIN = False                                            # ¿su panel sale fijado la primera vez? (NORMAS_C, punto 4)

    def pinned(self) -> bool:
        """Lo que se eligió en este módulo con «Fijar»; si nunca se tocó, lo de fábrica."""
        v = self.fc.shell.s.value(self._key("pin"), self.PIN)
        return v if isinstance(v, bool) else str(v).lower() in ("1", "true")

    def set_pinned(self, on: bool) -> None:
        self.fc.shell.s.setValue(self._key("pin"), bool(on))
        self.panel.pin.setText(tr("Fijado") if on else tr("Fijar"))
        self.place()

    def open(self, key: str) -> None:
        self.at = key
        self.set_part(self.part_of(key))                  # una tecla o el propio módulo: el selector va con la tarea
        self.panel.title.setText(self.title(key))
        self.panel.setAccessibleName(self.title(key))
        self.sync()

    def close(self) -> None:
        if self.at:
            self.at = ""
            self.sync()

    def touch(self) -> None:
        """Se tocó el lienzo: el panel suelto se va."""
        if self.at and not self.pinned():
            self.close()

    def title(self, key: str) -> str:
        return key

    # ------------------------------------------------------------ Tab (como un panel plegable más)
    def is_open(self) -> bool:
        return not self.tucked

    def set_open(self, on: bool, remember: bool = True) -> None:
        self.tucked = not on
        self.place()

    # ------------------------------------------------------------ se mueve un ajuste: solo ese
    def lone(self, row, on: bool) -> None:
        if on == self.solo:
            return
        p = self.panel
        self.solo = on
        if on:
            at = QRect(row.mapTo(p, QPoint(0, 0)), row.size()).adjusted(-12, -5, 12, 7) & p.rect()
            path = B.frame_path(QRectF(QRect(QPoint(0, 0), at.size())), 11, 13)
            p.setMask(QRegion(path.toFillPolygon().toPolygon()).translated(at.topLeft()))
            p.ring.setGeometry(at)
            p.ring.show()
            p.ring.raise_()
            p.shade.hide()
            self.bar.hide()
            for g in self.extra:
                g.hide()
        else:
            p.clearMask()
            p.ring.hide()
            p.shade.setVisible(p.isVisible())
        if self.host is not self.view:
            self.fc.quiet(on)
        if not on:
            self.sync()

    # ------------------------------------------------------------ poner al día
    def is_on(self, key: str) -> bool:
        return self.at == key

    def sync(self) -> None:
        if self.solo or not self.fc.on:
            return
        tone = self.fc.color(self.env)
        if (tone, self.fc.mode) != self.tone:
            self.tone = (tone, self.fc.mode)
            self.panel.setStyleSheet(css(tone, self.fc.mode))
            self.paint(tone)
        for k, b in self.picks.items():
            b.set_key(self.env, self.fc.shade(self.env))
            b.set_on(k == self.part)
            b.setAccessibleName(tr("{p}, elegida").format(p=b.word()) if k == self.part else b.word())
        for k, b in self.bt.items():
            b.set_key(self.env, self.fc.shade(self.env))
            b.set_on(self.is_on(k))
            b.sync()
        self._air()
        self.place()

    def _air(self) -> None:
        """Los números de los campos, separados del borde como el resto: la hoja de estilo no llega a su cuadro de dentro."""
        for g in (self.panel, *self.extra):
            for s in g.findChildren(QAbstractSpinBox):
                air = AIR if s.width() >= 90 else 2                     # en uno estrecho, que se lea entero
                e = s.findChild(QLineEdit, "qt_spinbox_lineedit")
                if e is not None and e.textMargins().left() != air:
                    e.setTextMargins(air, 0, 0, 0)
                    self._aired.append(s)

    def _airless(self) -> None:
        for s in self._aired:
            try:
                s.findChild(QLineEdit, "qt_spinbox_lineedit").setTextMargins(0, 0, 0, 0)
            except RuntimeError:                         # ya no existe: era de unas propiedades que se rehicieron
                pass

    def paint(self, tone: str) -> None:
        """El color del módulo ha cambiado (otro entorno)."""


def _margins(m):
    from PySide6.QtCore import QMargins
    return QMargins(*m)


# ---------------------------------------------------------------- lo que llama el marco
def _makers() -> dict:
    import edits_frame as DF
    import events_frame as EF
    import fashion_frame as MF
    import flow_frame as LF
    import forms_frame as OF
    import render_frame as RF
    import sculpt_frame as UF
    import graphics_frame as GF
    import library_frame as BF
    import music_frame as UD
    import podcast_frame as PD
    import studio_frame as SF
    import vector_frame as CF
    import video_frame as VF
    return {"studio": SF.StudioDeck, "events": EF.EventsDeck, "edits": DF.EditsDeck, "flow": LF.FlowDeck, "graphics": GF.GraphicsDeck, "vector": CF.VectorDeck, "fashion": MF.FashionDeck, "render": RF.RenderDeck, "sculpt": UF.SculptDeck, "forms": OF.FormsDeck, "library": BF.LibraryDeck, "video": VF.VideoDeck, "motion": VF.MotionDeck, "music": UD.MusicDeck, "podcast": PD.PodcastDeck}


def _view(shell, env: str):
    """La vista de un módulo, o la pantalla de Library, si ya está hecha."""
    return getattr(shell, "library_screen", None) if env == "library" else shell.made(env)


def _mounted(env: str, v) -> bool:
    """Su distribución ya está puesta (Graphics no lleva `st_ready`: se le conoce por sus últimas piezas)."""
    return getattr(v, "st_ready", False) or env in ("video", "motion", "music", "podcast", "library", "render", "sculpt", "forms") or \
        hasattr(v, "refs_fold") and (env == "graphics" and hasattr(v, "gl_left") or env == "vector" and hasattr(v, "vx_fold") or env == "fashion" and hasattr(v, "fa_events"))


def decks(shell) -> list:
    import space_frame as WF
    return [v.mc for v in (*(_view(shell, k) for k in ENVS), *WF.views(shell).values(), *WF.films(shell)) if v is not None and getattr(v, "mc", None) is not None]


def _seen(fc, v) -> bool:
    """Lo que no se ve se pone al día al llegar a ello: con todos los módulos abiertos, cambiar de color o de modo paraba la ventana 6 segundos."""
    return v.isVisible() or v.isVisibleTo(fc.shell)


def sync(fc) -> None:
    for k in ENVS:
        v = _view(fc.shell, k)
        if v is None or not _mounted(k, v):
            continue
        new = getattr(v, "mc", None) is None
        if new:
            _makers()[k](fc, v)
        if new or _seen(fc, v):
            v.mc.sync()
    import space_frame as WF
    for v in WF.films(fc.shell):
        new = getattr(v, "mc", None) is None
        if new:
            import video_frame as VF
            (v.deck() if hasattr(v, "deck") else VF.CinemaDeck)(fc, v)          # la vista puede decir cuál es el suyo
        if new or _seen(fc, v):
            v.mc.sync()
    for k, v in WF.views(fc.shell).items():
        new = getattr(v, "mc", None) is None
        if new:
            WF.SpaceDeck(fc, v, k)
        if new or _seen(fc, v):
            v.mc.sync()


def place(fc) -> None:
    for d in decks(fc.shell):
        d.place()
        if getattr(d, "v_box", None) is not None and not d.alone():      # en Ajustes, Library o Inicio, sus vistas tampoco
            d.v_box.hide()


def here(fc):
    """Las tareas que se ven con el módulo solo en la ventana principal."""
    return next((d for d in decks(fc.shell) if d.alone() and d.showing()), None)


def undoer(fc):
    """De quién son «Deshacer» y «Rehacer»: del módulo que se ve o, si un espacio pinta con las herramientas de otro, del espacio."""
    return here(fc) or next((d for d in decks(fc.shell) if d.alone() and getattr(d, "undoes", lambda: False)()), None)


def groups(fc) -> list:
    return [g for d in decks(fc.shell) if d.view.window() is fc.shell for g in (*d.extra, d.panel, d.bar)]


def palette(fc) -> list[tuple]:
    """Ctrl+K: las partes del módulo que se ve."""
    import shell_bars as SB
    d = here(fc)
    if d is None or d.sel is None:
        return []
    return [("sliders", f"{SB.NAMES.get(d.env) or fc._title()[0]}: {b.word()}", "parte selector tareas barra " + b.toolTip(), lambda k=k: d.choose(k)) for k, b in d.picks.items()]


def drop(shell) -> None:
    for d in decks(shell):
        d.drop()
