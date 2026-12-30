"""Bienvenida al abrir PhootFlow (lienzo «Estilo común», página Bienvenida): las tres pantallas aprobadas, y cada
usuario elige la suya (queda en QSettings, `shell_welcome.STYLE_KEY`).

- A «Tarjetas»: «¿Qué quieres hacer hoy?» con 3×3 tarjetas, «Continuar donde lo dejaste» y a la derecha Abrir
  carpeta / archivo, tus perfiles de trabajo y Academy.
- B «Lista»: pestaña de inicio compacta, todo en listas (Empezar, Recientes, Perfiles, Academy).
- C «Diario» (D-461): lo hecho, día a día, con lo elegido en grande (`diary_ui.DiaryPage`).
- La del modo IA (`W.ORDER`): «¿Qué vamos a hacer?» con un buscador que propone opciones, espacios, perfiles y tutoriales; chips de
  intención y una zona para soltar una carpeta o un archivo.

Solo interfaz: cada elección sale por la señal `act(tipo, dato)` y la resuelve `shell_wiring.welcome_act` por las
puertas de siempre (`Shell.switch`, `open_folder`, `open_in`…). Los datos, de `shell_welcome`."""
from __future__ import annotations

import os
import time
from dataclasses import replace

from PySide6.QtCore import QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout,
                               QWidget)

import shell_welcome as W
import shell_inside_old as OLD
import theme as T

QSS = f"""
QWidget#welcome {{ background: {T.CHROME}; }}
QWidget#welcome QLabel {{ background: transparent; }}
QLabel#wcH1 {{ color: {T.TEXT_STRONG}; font-size: 20pt; font-weight: 700; }}
QLabel#wcLead {{ color: {T.TEXT}; font-size: 10pt; }}
QLabel#wcSection {{ color: {T.MUTED}; font-size: 8pt; font-weight: 700; letter-spacing: 1px; }}
QLabel#wcMuted {{ color: {T.MUTED}; font-size: 9pt; }}
QLabel#wcFaint {{ color: {T.FAINT}; font-size: 8.5pt; }}
QFrame#wcCard {{ background: {T.SURFACE}; border: 1px solid {T.LINE}; border-radius: 8px; }}
QFrame#wcCard:hover {{ border-color: {T.ACCENT}; background: #1a0d1a; }}
QFrame#wcCard[locked="true"]:hover {{ border-color: {T.LINE}; background: {T.SURFACE}; }}
QFrame#wcCard QLabel#wcTitle {{ color: {T.TEXT_STRONG}; font-size: 11.5pt; font-weight: 700; }}
QFrame#wcCard[locked="true"] QLabel#wcTitle {{ color: {T.MUTED}; }}
QFrame#wcCard QLabel#wcText {{ color: {T.TEXT}; font-size: 9.5pt; }}
QFrame#wcCard[locked="true"] QLabel#wcText {{ color: {T.FAINT}; }}
QFrame#wcCard QLabel#wcWhere {{ color: {T.FAINT}; font-size: 8.5pt; }}
QLabel#wcNew {{ background: #3a0a24; color: {T.ACCENT_HOVER}; border-radius: 6px; padding: 1px 6px;
               font-size: 7.5pt; font-weight: 700; }}
QFrame#wcRow {{ background: {T.SURFACE}; border: 1px solid {T.LINE}; border-radius: 6px; }}
QFrame#wcRow:hover {{ border-color: {T.ACCENT}; }}
QFrame#wcRow QLabel#wcTitle {{ color: {T.TEXT_STRONG}; font-weight: 600; }}
QFrame#wcRow QLabel#wcSub {{ color: {T.MUTED}; font-size: 8.5pt; }}
QFrame#wcLine {{ background: transparent; border: none; border-radius: 6px; }}
QFrame#wcLine:hover {{ background: {T.SURFACE_2}; }}
QFrame#wcLine QLabel#wcTitle {{ color: {T.TEXT_STRONG}; }}
QFrame#wcLine[locked="true"] QLabel#wcTitle {{ color: {T.MUTED}; }}
QFrame#wcLine QLabel#wcSub {{ color: {T.MUTED}; font-size: 8.5pt; }}
QFrame#wcRecent {{ background: transparent; border: none; }}
QFrame#wcRecent QLabel#wcTitle {{ color: {T.TEXT_STRONG}; font-weight: 600; }}
QFrame#wcRecent QLabel#wcSub {{ color: {T.MUTED}; font-size: 8.5pt; }}
QWidget#wcSide {{ background: {T.SURFACE}; border-left: 1px solid {T.LINE}; }}
QPushButton#wcOpen {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 6px; color: {T.TEXT_STRONG};
                      padding: 9px 14px; text-align: left; font-weight: 600; }}
QPushButton#wcOpen:hover {{ border-color: {T.ACCENT}; }}
QPushButton#wcLink {{ background: transparent; border: none; color: {T.ACCENT_HOVER}; }}
QPushButton#wcLink:hover {{ text-decoration: underline; }}
QPushButton#wcStyle {{ background: transparent; border: none; color: {T.MUTED}; padding: 4px 10px; border-radius: 5px; }}
QPushButton#wcStyle:checked {{ background: {T.SURFACE_3}; color: {T.TEXT_STRONG}; }}
QFrame#wcStyles {{ background: {T.SURFACE}; border: 1px solid {T.LINE}; border-radius: 7px; }}
QLineEdit#wcSearch {{ background: {T.SURFACE}; border: 1px solid {T.LINE}; border-radius: 10px; color: {T.TEXT_STRONG};
                      font-size: 13pt; padding: 12px 16px; }}
QLineEdit#wcSearch:focus {{ border-color: {T.ACCENT}; }}
QPushButton#wcChip {{ background: {T.SURFACE}; border: 1px solid {T.LINE}; border-radius: 14px; color: {T.TEXT};
                      padding: 5px 12px; }}
QPushButton#wcChip:hover {{ border-color: {T.ACCENT}; color: {T.TEXT_STRONG}; }}
QPushButton#wcChip:disabled {{ color: {T.FAINT}; }}
QFrame#wcDrop {{ background: {T.SURFACE}; border: 1px dashed #3a4258; border-radius: 10px; }}
QFrame#wcDrop[hot="true"] {{ border-color: {T.ACCENT}; background: #1a0d1a; }}
QWidget#welcome QScrollArea {{ background: transparent; border: none; }}
QWidget#welcome QScrollArea > QWidget > QWidget {{ background: transparent; }}
QCheckBox#wcNever {{ color: {T.TEXT}; }}
"""


# ------------------------------------------------------------------ iconos
def _rounded(pm: QPixmap, r: float) -> QPixmap:
    out = QPixmap(pm.size())
    out.setDevicePixelRatio(pm.devicePixelRatio())
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    path = QPainterPath()
    w, h = pm.width() / pm.devicePixelRatio(), pm.height() / pm.devicePixelRatio()
    path.addRoundedRect(0, 0, w, h, r, r)
    p.setClipPath(path)
    p.drawPixmap(0, 0, pm)
    p.end()
    return out


@T.picture
def icon_pixmap(name: str, size: int = 28, dim: bool = False, env: str = "") -> QPixmap:
    """Logo de un módulo («events»), de un espacio («ws:tattoo»), Academy o «print» (producción)."""
    try:
        import brand_icons as BI
        if name in BI.GRADIENT:
            return BI.pixmap(name, size, muted=dim, env=env)
        if name.startswith("ws:"):
            import shell_spaces as SS
            import workspaces.registry as R
            w = R.get(name)
            if w is not None:
                return SS.badge(w, size, dim=dim)
    except Exception:
        pass
    dpr = 2.0
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    g = QLinearGradient(0, 0, size, size)
    a, b = (("#3A4258", "#5A6278") if dim else (T.ACCENT_FILL, T.VIOLET))
    g.setColorAt(0, QColor(a))
    g.setColorAt(1, QColor(b))
    p.setBrush(g)
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(0, 0, size, size, size * 0.28, size * 0.28)
    import icons as I
    glyph = {"print": "export", "academy": "academy", "ai": "spark"}.get(name, "star")
    ic = I.icon(glyph, int(size * 0.62), color="#ffffff")
    k = int(size * 0.62)
    p.drawPixmap(int((size - k) / 2), int((size - k) / 2), ic.pixmap(QSize(k, k)))
    p.end()
    return pm


class _Line(QLabel):
    """Una nota que pide sitio para ir en una línea; si no lo hay, se parte."""

    def sizeHint(self) -> QSize:        # noqa: N802
        s = super().sizeHint()
        return QSize(max(s.width(), self.fontMetrics().horizontalAdvance(self.text()) + 6), s.height() if not self.wordWrap() else self.heightForWidth(9999))


def _label(text: str, name: str, wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


def _pic(name: str, size: int, dim: bool = False) -> QLabel:
    lb = QLabel()
    lb.setPixmap(icon_pixmap(name, size, dim))
    lb.setFixedSize(size, size)
    return lb


class _Column(QScrollArea):
    """Una columna que solo se desplaza hacia abajo: lo de dentro mide justo su ancho."""

    def resizeEvent(self, e):       # noqa: N802
        super().resizeEvent(e)
        if self.widget() is not None:
            self.widget().setFixedWidth(self.viewport().width())


class _Click(QFrame):
    """Un marco que se pulsa entero (tarjeta, fila)."""
    clicked = Signal()

    def __init__(self, name: str, locked: bool = False, parent=None):
        super().__init__(parent)
        self.setObjectName(name)
        self.setProperty("locked", locked)
        self.setCursor(Qt.PointingHandCursor)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(e)


# ------------------------------------------------------------------ la pantalla
class _Whole(QWidget):
    """Siempre con el alto que pide su contenido a ese ancho: con poco sitio se desplaza, nunca se aprieta."""

    def _tall(self) -> None:
        h = self.layout().heightForWidth(self.width()) if self.layout() is not None and self.layout().hasHeightForWidth() else 0
        if h > 0 and h != self.minimumHeight():
            self.setMinimumHeight(h)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._tall()

    def event(self, e):
        got = super().event(e)
        if e.type() == e.Type.LayoutRequest:
            self._tall()
        return got


class _Steady(QScrollArea):
    """Guarda el sitio de su barra: al salir o quitarse, lo centrado no se mueve de lado."""

    def __init__(self):
        super().__init__()
        bar = self.verticalScrollBar()
        bar.rangeChanged.connect(lambda _a, b: self.setViewportMargins(0, 0, 0 if b > 0 else bar.sizeHint().width(), 0))


class _Fit(QWidget):
    """Una fila con las tarjetas que quepan enteras: nunca ensancha la ventana."""

    def __init__(self, tiles: list[QFrame], gap: int = 16):
        super().__init__()
        self.tiles, self.gap = tiles, gap
        for t in tiles:
            t.setParent(self)
        self.setFixedHeight(max(t.sizeHint().height() for t in tiles))

    def resizeEvent(self, _e):
        w = self.tiles[0].maximumWidth()
        n = max(1, (self.width() + self.gap) // (w + self.gap))
        for i, t in enumerate(self.tiles):
            t.setGeometry(i * (w + self.gap), 0, w, self.height())
            t.setVisible(i < n)


class WelcomeScreen(QWidget):
    """La bienvenida. `data()` la rellena; `act(tipo, dato)`: intent/recent/profile/tutorial/folder/file/spaces/
    library/drop/style/never."""
    act = Signal(str, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("welcome")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(QSS)
        self.setAcceptDrops(True)
        self.ent = None
        self.name = ""
        self.recents: list[W.Recent] = []
        self.profiles: list[dict] = []
        self.tutorials: list[dict] = []
        self.spaces: list = []
        self.style = W.DEFAULT_STYLE
        self.never = False
        self.fixed = False               # modo IA: siempre «search», sin selector de estilo
        self.works = None                # `recent_works_ui.Ctl`: miniaturas, candados y «Ver todos»
        self.reading = False             # la lista de trabajos aún se está leyendo
        self.works_box = None
        self.diary = None                # la página de «Diario», si es la que se ve
        self.shortcuts = None            # `shell_shortcuts_ui.Ctl`: la fila «Tus atajos»; None = sin ella
        self.ai = None                   # (servicio, mascota, carpeta de datos): se puede encargar a la IA (ai_order)
        self._order_after = False
        self.ai_text, self.ai_files, self.ai_photos = "", [], True   # lo escrito no se pierde al rehacerla
        self.ai_level = ""                  # el nivel elegido solo para este encargo; vacío = el de siempre
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.pages = QStackedWidget()
        root.addWidget(self.pages, 1)
        self.page = {}
        OLD.wear(self, "inicio")                # de ningún módulo: en claro

    # -------------------------------------------------------- datos
    def set_data(self, ent=None, name: str = "", recents=(), profiles=(), tutorials=(), spaces=(),
                 style: str = W.DEFAULT_STYLE, never: bool = False, ai=None) -> None:
        self.ent, self.name = ent, name
        self.recents, self.profiles = list(recents), list(profiles)
        self.tutorials, self.spaces = list(tutorials), list(spaces)
        self.never = never
        self.ai = ai
        self.style = style if style == W.ORDER else W.style_of(style)
        self.rebuild()

    def set_recents(self, rows, reading: bool = False) -> None:
        """Llega la lista: solo se rehace su sitio; lo escrito y lo demás se quedan como están."""
        same = reading == self.reading and [vars(r) for r in rows] == [vars(r) for r in self.recents]
        self.recents, self.reading = list(rows), reading
        if not same:
            self._fill_works()

    def set_style(self, style: str) -> None:
        style = W.style_of(style)
        if style != self.style:
            self.style = style
            self.act.emit("style", style)
            self.rebuild()

    def rebuild(self) -> None:
        old = self.pages.currentWidget()
        self.works_box, self.work_items, self.diary = None, [], None
        build = {"cards": self._build_cards, "list": self._build_list, "diary": self._build_diary, "search": self._build_search}[self.style]
        page = build()
        self.pages.addWidget(page)
        self.pages.setCurrentWidget(page)
        if old is not None:
            self.pages.removeWidget(old)
            old.deleteLater()
        self.page = {"style": self.style, "widget": page}

    # -------------------------------------------------------- piezas comunes
    def _state(self, it: W.Intent) -> tuple[str, str]:
        return W.availability(it, self.ent)

    def _style_bar(self) -> QFrame:
        box = QFrame()
        box.setObjectName("wcStyles")
        h = QHBoxLayout(box)
        h.setContentsMargins(3, 3, 3, 3)
        h.setSpacing(2)
        grp = QButtonGroup(box)
        self.style_btn = {}
        for key, text, tip in W.STYLES:
            b = QPushButton(text)
            b.setObjectName("wcStyle")
            b.setCheckable(True)
            b.setChecked(key == self.style)
            b.setToolTip(tip + "\nQueda como tu bienvenida.")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self.set_style(k))
            grp.addButton(b)
            h.addWidget(b)
            self.style_btn[key] = b
        return box

    def _footer(self) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 6, 0, 0)
        self.never_box = QCheckBox("No volver a mostrar al abrir")
        self.never_box.setObjectName("wcNever")
        self.never_box.setChecked(self.never)
        self.never_box.toggled.connect(self._never)
        h.addWidget(self.never_box)
        import settings_link as SL   # la pantalla de inicio y su estilo se cambian también en Ajustes › General
        self.settings_link = SL.link(SL.tr("Cambiar en Ajustes ›"), "general", "welcome_style",
                                     SL.tr("Estilo de la bienvenida y pantalla al abrir, en Ajustes de PhootFlow"))
        h.addWidget(self.settings_link)
        where = _Line("· se cambia en ⚙ › Pantalla al abrir PhootFlow")
        where.setObjectName("wcFaint")
        h.addWidget(where)
        self.modules_link = QPushButton(SL.tr("¿Qué hace cada módulo? ›"))   # la pantalla de ayuda (aprobada A)
        self.modules_link.setObjectName("wcModules")
        self.modules_link.setFlat(True)
        self.modules_link.setCursor(Qt.PointingHandCursor)
        self.modules_link.setStyleSheet("QPushButton#wcModules { border: 0; background: transparent; padding: 0 0 0 14px; "
                                        f"color: {T.ACCENT}; }}")
        self.modules_link.clicked.connect(lambda: self.act.emit("modules", None))
        h.addWidget(self.modules_link)
        h.addStretch(1)
        lock = _label("🔒  Lo que tu licencia no incluye sale con candado", "wcMuted")
        lock.setProperty("assistantAvoid", True)  # la mascota se pone encima, no lo tapa
        h.addWidget(lock)
        for lb in (where, lock):                  # con la letra nueva y el dedo, el pie no cabía en 1366: en dos líneas
            lb.retone = lambda tone, lb=lb: lb.setWordWrap(bool(tone))
        return w

    def _never(self, on: bool) -> None:
        self.never = on
        self.act.emit("never", on)

    def _head(self, title: str, lead: str) -> QWidget:
        w = QWidget()
        g = QGridLayout(w)
        g.setContentsMargins(0, 0, 0, 0)
        g.setVerticalSpacing(4)
        g.addWidget(_label(title, "wcH1"), 0, 0)
        g.addWidget(_label(lead, "wcLead", True), 1, 0)
        g.addWidget(self._style_bar(), 0, 1, Qt.AlignRight | Qt.AlignTop)
        g.setColumnStretch(0, 1)
        return w

    def _shortcuts(self, lay, style: str) -> None:
        """«Tus atajos», lo primero en los tres estilos."""
        self.my_row = None
        if self.shortcuts is not None:
            import shell_shortcuts_ui as SSU
            self.my_row = SSU.home_row(self, self.shortcuts, style)
            lay.addWidget(self.my_row)

    def _greeting(self, q: str) -> str:
        return f"Hola, {self.name}. {q}" if self.name else q

    def _intent_card(self, it: W.Intent) -> QFrame:
        st, why = self._state(it)
        locked = st == "lock"
        c = _Click("wcCard", locked)
        c.setMinimumHeight(150)
        c.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        v = QVBoxLayout(c)
        v.setContentsMargins(16, 14, 16, 12)
        v.setSpacing(6)
        top = QHBoxLayout()
        top.addWidget(_pic(it.icon, 28, locked))
        top.addStretch(1)
        if locked:
            top.addWidget(_label("🔒  No incluido", "wcFaint"))
        elif st == "soon":
            top.addWidget(_label("NUEVO", "wcNew"))
        v.addLayout(top)
        v.addWidget(_label(it.title, "wcTitle"))
        v.addWidget(_label(it.text, "wcText", True))
        v.addStretch(1)
        v.addWidget(_label("→ " + it.where, "wcWhere"))
        c.setToolTip(why or it.text)
        c.clicked.connect(lambda i=it.id: self.act.emit("intent", i))
        c.pf_intent = it.id
        return c

    def _profile_row(self, p: dict) -> QFrame:
        r = _Click("wcRow")
        h = QHBoxLayout(r)
        h.setContentsMargins(10, 8, 10, 8)
        h.setSpacing(10)
        h.addWidget(_pic(W._profile_icon(p), 22))
        col = QVBoxLayout()
        col.setSpacing(1)
        col.addWidget(_label(p.get("name", ""), "wcTitle"))
        col.addWidget(_label(p.get("desc", "") or p.get("category", ""), "wcSub"))
        h.addLayout(col, 1)
        r.setToolTip("Elige la carpeta y se abre con este perfil")
        r.clicked.connect(lambda pid=p.get("id", ""): self.act.emit("profile", pid))
        return r

    def _tutorial_row(self, t: dict) -> QFrame:
        r = _Click("wcLine")
        h = QHBoxLayout(r)
        h.setContentsMargins(4, 4, 4, 4)
        h.setSpacing(10)
        env = (t.get("envs") or ["academy"])[0]
        h.addWidget(_pic(env if env else "academy", 26))
        h.addWidget(_label(t.get("title", ""), "wcTitle", True), 1)
        r.clicked.connect(lambda tid=t.get("id", ""): self.act.emit("tutorial", tid))
        return r

    def _open_buttons(self, v: QVBoxLayout, primary: bool = True) -> None:
        import icons as I
        b = QPushButton("  Abrir carpeta…")
        b.setObjectName("primary" if primary else "wcOpen")
        b.setIcon(I.icon("folder", 16, color="#ffffff" if primary else None))
        b.setMinimumHeight(38)
        b.setToolTip("PhootFlow recomienda dónde trabajarla (Ctrl+O)")
        b.clicked.connect(lambda: self.act.emit("folder", None))
        v.addWidget(b)
        self.b_folder = b
        f = QPushButton("  Abrir un archivo…")
        f.setObjectName("wcOpen")
        f.setIcon(I.icon("open", 16))
        f.setMinimumHeight(38)
        f.clicked.connect(lambda: self.act.emit("file", None))
        v.addWidget(f)
        self.b_file = f

    def _recent_tile(self, r: W.Recent, now: float) -> QFrame:
        c = _Click("wcRecent")
        c.setFixedWidth(178)
        v = QVBoxLayout(c)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        img = QLabel()
        img.setFixedSize(178, 84)
        img.setPixmap(self._thumb(r, 178, 84))
        v.addWidget(img)
        self._work_texts(c, v, r, now)
        c.redo = lambda: img.setPixmap(self._thumb(r, 178, 84))
        c.clicked.connect(lambda x=r: self.act.emit("recent", x))
        return c

    def _thumb(self, r: W.Recent, w: int, h: int) -> QPixmap:
        """Miniatura de la imagen si es una; si no, el color del módulo con su logo en la esquina."""
        dpr = 2.0
        pm = QPixmap(int(w * dpr), int(h * dpr))
        pm.setDevicePixelRatio(dpr)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        base = self.works.pic(r) if self.works is not None and r.kind != "order" and not r.missing else None
        if base is not None:
            import recent_works_ui as RWU
            RWU.rounded(p, base, QRect(0, 0, w, h), 0)
        import brand_icons as BI
        env = BI.env_of_work(r.icon, r.path)
        if base is None:
            try:
                mod = r.icon if r.icon in BI.GRADIENT else "events"
                a, b = BI.tones(mod, env or BI.env_now(mod))[1:]
            except Exception:
                a, b = T.ACCENT, T.VIOLET
            g = QLinearGradient(0, 0, w, h)
            g.setColorAt(0, QColor(b).darker(160))
            g.setColorAt(1, QColor(a).darker(260))
            p.fillRect(0, 0, w, h, g)
        p.drawPixmap(*((8, 8, icon_pixmap(r.icon, 20, env=env)) if h > 40 else (3, 3, icon_pixmap(r.icon, 14, env=env))))
        p.end()
        return _rounded(pm, 6)

    # -------------------------------------------------------- últimos trabajos (D-451)
    def _look(self, r: W.Recent) -> tuple[bool, str]:
        return self.works.look(r) if self.works is not None and r.target else (False, "")

    def _work_texts(self, c, v, r: W.Recent, now: float) -> None:
        """Nombre, dónde y cuándo, en una línea cada uno; lo que falta o no abre la licencia, dicho."""
        import shell_shortcuts_ui as SSU
        locked, note = self._look(r)
        v.addWidget(SSU.Elide(r.name, "wcTitle"))
        when = W.when_text(r.when, now)
        sub = SSU.Elide(("🔒  " if locked else "") + ("No se encuentra" if r.missing else r.sub + (f" · {when}" if when else "")), "wcSub")
        v.addWidget(sub)
        c.setToolTip("\n".join(x for x in (r.name, note, r.path) if x))
        c.setAccessibleName(f"{r.name}. {r.sub} {when}. {note}")

    def _work_line(self, r: W.Recent, now: float) -> QFrame:
        import shell_shortcuts_ui as SSU
        c = _Click("wcLine", self._look(r)[0])
        h = QHBoxLayout(c)
        h.setContentsMargins(8, 4, 8, 4)
        h.setSpacing(10)
        img = QLabel()
        img.setFixedSize(48, 32)
        img.setPixmap(self._thumb(r, 48, 32))
        h.addWidget(img)
        v = QVBoxLayout()
        v.setSpacing(0)
        self._work_texts(c, v, r, now)
        h.addLayout(v, 1)
        c.setMinimumHeight(SSU.ROW_H - 6)
        c.redo = lambda: img.setPixmap(self._thumb(r, 48, 32))
        c.clicked.connect(lambda x=r: self.act.emit("recent", x))
        return c

    def _work(self, r: W.Recent, now: float) -> QFrame:
        """Tarjeta con su imagen; en Lista, y en Buscar con el encargo a la IA (hay menos alto), una línea con la miniatura."""
        if self.style == "cards" or (self.style == "search" and self.ai is None):
            return self._recent_tile(r, now)
        c = self._work_line(r, now)
        if self.style == "search":
            c.setFixedWidth(228)                     # tres por fila
        return c

    def _works(self, lay) -> None:
        """«Últimos trabajos» y «Ver todos ›», en los tres estilos. La lista puede llegar después (`set_recents`)."""
        head = QHBoxLayout()
        head.addWidget(self._section("Últimos trabajos"))
        head.addStretch(1)
        self.more = QPushButton("Ver todos ›")
        self.more.setObjectName("wcLink")
        self.more.setCursor(Qt.PointingHandCursor)
        self.more.setToolTip("Buscar por nombre y por fecha")
        self.more.clicked.connect(lambda: self.works is not None and self.works.show_panel(self.more))
        head.addWidget(self.more)
        lay.addLayout(head)
        self.works_box = QWidget()
        QVBoxLayout(self.works_box).setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.works_box)
        if self.style != "list":                     # su sitio ya está guardado: al llegar la lista nada se mueve
            self.works_box.setFixedHeight(self._work(W.Recent("Ág", "Ág", "vector", 1.0), time.time()).sizeHint().height())
        self._fill_works()

    def _fill_works(self) -> None:
        if self.diary is not None:
            self.diary.fill()
            return
        if self.works_box is None:
            return
        lay = self.works_box.layout()
        while lay.count():
            w = lay.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.deleteLater()
        self.work_items: list[tuple[W.Recent, QFrame]] = []
        self.more.setVisible(self.works is not None and bool(self.recents))
        if not self.recents:
            lay.addWidget(_label("Buscando tus trabajos…" if self.reading else "Aún nada: lo que hagas saldrá aquí.", "wcMuted"), 0, Qt.AlignTop)
            return
        now = time.time()
        self.work_items = [(r, self._work(r, now)) for r in self.recents[:8]]
        if self.style == "list":
            for _r, c in self.work_items:
                lay.addWidget(c)
            return
        lay.addWidget(_Fit([c for _r, c in self.work_items]))

    def pictured(self, path: str) -> None:
        for r, c in getattr(self, "work_items", ()):
            if r.path == path:
                c.redo()
        if self.diary is not None:
            self.diary.pictured(path)

    def _section(self, text: str) -> QLabel:
        return _label(text.upper(), "wcSection")

    # -------------------------------------------------------- A · tarjetas
    def _build_cards(self) -> QWidget:
        page = QWidget()
        h = QHBoxLayout(page)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(30, 24, 30, 16)
        v.setSpacing(14)
        v.addWidget(self._head(self._greeting("¿Qué quieres hacer hoy?"),
                               "Elige y PhootFlow abre el módulo o el espacio preparado para ello. "
                               "Siempre puedes cambiar desde el carril."))
        self._shortcuts(v, "cards")
        grid = QGridLayout()
        grid.setSpacing(14)
        self.cards = {}
        for n, it in enumerate(W.INTENTS):
            c = self._intent_card(it)
            grid.addWidget(c, n // 3, n % 3)
            self.cards[it.id] = c
        v.addLayout(grid)
        self._works(v)
        v.addStretch(1)
        v.addWidget(self._footer())
        scroll.setWidget(body)
        h.addWidget(scroll, 1)
        side = QWidget()
        side.setObjectName("wcSide")
        side.setAttribute(Qt.WA_StyledBackground, True)
        s = QVBoxLayout(side)
        s.setContentsMargins(18, 24, 18, 18)
        s.setSpacing(10)
        s.addWidget(self._section("Empezar desde"))
        self._open_buttons(s)
        s.addWidget(_label("Al abrir una carpeta, PhootFlow recomienda dónde trabajarla (sus archivos, el nombre, "
                           "tus reglas).", "wcMuted", True))
        if self.profiles:
            s.addSpacing(6)
            s.addWidget(self._section("Tus perfiles de trabajo"))
            for p in self.profiles[:3]:
                s.addWidget(self._profile_row(p))
        if self.tutorials:
            s.addSpacing(6)
            s.addWidget(self._section("Aprende con Academy"))
            for t in self.tutorials[:3]:
                s.addWidget(self._tutorial_row(t))
        s.addStretch(1)
        roll = _Column()                             # con el dedo no cabe entera: se desplaza, en vez de montarse unas líneas en otras
        roll.setWidgetResizable(True)
        roll.setFrameShape(QFrame.NoFrame)
        roll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        roll.setFixedWidth(300)
        roll.setWidget(side)
        h.addWidget(roll)
        return page

    # -------------------------------------------------------- B · lista
    def _line(self, icon: str, title: str, sub: str, kind: str, data, locked: bool = False, tip: str = "") -> QFrame:
        r = _Click("wcLine", locked)
        h = QHBoxLayout(r)
        h.setContentsMargins(8, 6, 8, 6)
        h.setSpacing(10)
        h.addWidget(_pic(icon, 22, locked))
        h.addWidget(_label(title, "wcTitle"))
        h.addStretch(1)
        h.addWidget(_label(("🔒  " if locked else "") + sub, "wcSub"))
        if tip:
            r.setToolTip(tip)
        r.clicked.connect(lambda: self.act.emit(kind, data))
        return r

    def _build_list(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(60, 30, 60, 16)
        v.setSpacing(12)
        v.addWidget(self._head("PhootFlow", self._greeting("¿Qué quieres hacer?") if self.name else
                               "Empieza algo nuevo o sigue con lo de antes."))
        cols = QHBoxLayout()
        cols.setSpacing(40)
        left = QVBoxLayout()
        left.setSpacing(2)
        self._shortcuts(left, "list")
        if self.my_row is not None:
            left.addSpacing(12)
        left.addWidget(self._section("Empezar"))
        self.lines = {}
        for it in W.INTENTS:
            st, why = self._state(it)
            ln = self._line(it.icon, it.title, "Próximamente" if st == "soon" else it.where, "intent", it.id,
                            st == "lock", why or it.text)
            left.addWidget(ln)
            self.lines[it.id] = ln
        left.addSpacing(12)
        btns = QHBoxLayout()
        bx = QVBoxLayout()
        self._open_buttons(bx, primary=False)
        btns.addLayout(bx)
        left.addLayout(btns)
        sp = QPushButton("Ver todos los espacios ›")
        sp.setObjectName("wcLink")
        sp.setCursor(Qt.PointingHandCursor)
        sp.clicked.connect(lambda: self.act.emit("spaces", None))
        left.addWidget(sp, 0, Qt.AlignLeft)
        left.addStretch(1)
        cols.addLayout(left, 5)
        right = QVBoxLayout()
        right.setSpacing(2)
        self._works(right)
        if self.profiles:
            right.addSpacing(12)
            right.addWidget(self._section("Perfiles de trabajo"))
            for p in self.profiles[:4]:
                right.addWidget(self._line(W._profile_icon(p), p.get("name", ""), p.get("desc", "")[:48], "profile",
                                           p.get("id", "")))
        if self.tutorials:
            right.addSpacing(12)
            right.addWidget(self._section("Recorridos de Academy"))
            for t in self.tutorials[:3]:
                mins = t.get("minutes")
                right.addWidget(self._line("academy", t.get("title", ""), f"{mins} min" if mins else "", "tutorial",
                                           t.get("id", "")))
        right.addStretch(1)
        cols.addLayout(right, 6)
        v.addLayout(cols)
        v.addStretch(1)
        v.addWidget(self._footer())
        scroll.setWidget(body)
        outer.addWidget(scroll)
        return page

    # -------------------------------------------------------- C · diario
    def _build_diary(self) -> QWidget:
        import diary_ui as DU
        self.diary = DU.DiaryPage(self)
        return self.diary

    # -------------------------------------------------------- la del modo IA
    def _build_search(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = _Steady()
        scroll.setWidgetResizable(True)
        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(30, 24, 30, 16)
        v.setSpacing(12)
        top = QHBoxLayout()
        top.addStretch(1)
        if not self.fixed:
            top.addWidget(self._style_bar())
        v.addLayout(top)
        mid = QVBoxLayout()
        mid.setSpacing(12)
        h1 = _label(self._greeting("¿Qué vamos a hacer?"), "wcH1")
        h1.setAlignment(Qt.AlignCenter)
        mid.addWidget(h1)
        lead = _label("Escríbelo como se lo dirías a alguien, o suelta aquí una carpeta o un archivo.", "wcLead")
        lead.setAlignment(Qt.AlignCenter)
        mid.addWidget(lead)
        if self.ai is not None:
            import ai_order_ui as OU
            self.search = OU.OrderBox(cfg=self.ai[2], attach=self._takes_files())
        else:
            self.search = QLineEdit()
        self.search.setObjectName("wcSearch" if self.ai is None else "aoBox")
        self.search.setPlaceholderText("Un tatuaje para un antebrazo, las fotos de una boda, un post…")
        self.search.textChanged.connect(self._fill_hits)
        self.search.returnPressed.connect(self._first_hit)
        mid.addWidget(self.search)
        if self.ai is not None:
            self._order_notes(mid)
        self.hits_box = QVBoxLayout()
        self.hits_box.setSpacing(2)
        mid.addLayout(self.hits_box)
        self._shortcuts(mid, "search")
        self.chips = {}
        for it in W.INTENTS:
            st, why = self._state(it)
            b = QPushButton(("🔒 " if st == "lock" else "") + it.title.rstrip("…"))
            b.setObjectName("wcChip")
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(why or it.where)
            b.clicked.connect(lambda _=False, i=it.id: self.act.emit("intent", i))
            self.chips[it.id] = b
        wrap = QWidget()
        import ui as UI
        fl = UI.FlowLayout(wrap, 8)
        for b in self.chips.values():
            fl.addWidget(b)
        mid.addWidget(wrap)
        self.drop = QFrame()
        self.drop.setObjectName("wcDrop")
        self.drop.setMinimumHeight(120 if self.ai is None else 92)      # con el encargo hay más debajo del campo
        if self.ai is not None:
            self.search.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)     # el campo no se aprieta: «Encargar» no se mueve
        dv = QVBoxLayout(self.drop)
        dv.addStretch(1)
        d1 = _label("Suelta aquí una carpeta de fotos o un archivo" if self.ai is None else "Suelta aquí fotos, documentos o una carpeta",
                    "wcTitle")
        d1.setStyleSheet(f"color: {T.TEXT_STRONG}; font-weight: 600;")
        d1.setAlignment(Qt.AlignCenter)
        dv.addWidget(d1)
        d2 = _label("PhootFlow mira lo que es y te propone dónde trabajarlo" if self.ai is None else
                    "Se añaden al encargo; debajo podrás abrirlo sin más", "wcMuted")
        d2.setAlignment(Qt.AlignCenter)
        dv.addWidget(d2)
        row = QHBoxLayout()
        row.addStretch(1)
        bx = QHBoxLayout()
        self._open_buttons(bx, primary=False)
        row.addLayout(bx)
        row.addStretch(1)
        dv.addLayout(row)
        dv.addStretch(1)
        mid.addWidget(self.drop)
        self._works(mid)
        center = QHBoxLayout()
        center.addStretch(1)
        holder = _Whole()
        holder.setMaximumWidth(760)
        holder.setMinimumWidth(560)
        holder.setLayout(mid)
        center.addWidget(holder, 4)
        center.addStretch(1)
        v.addLayout(center)
        v.addStretch(1)
        v.addWidget(self._footer())
        scroll.setWidget(body)
        outer.addWidget(scroll)
        self.hits: list[W.Hit] = []
        if self.ai is not None:
            self.search.setText(self.ai_text)
            self.search.tray.restore(self.ai_files)
            self._fill_hits(self.search.text())
        return page

    # -------------------------------------------------------- encargar a la IA (ai_order, D-253)
    def _order_notes(self, mid) -> None:
        """Bajo el campo, antes de encargar: qué saldría y a quién, «Sin fotos» y lo gastado este mes; debajo, en gris,
        lo que el motor avisa de este encargo (`Draft.what`, lámina IAChat8: informa, no frena)."""
        self.ai_note = QWidget()
        col = QVBoxLayout(self.ai_note)
        col.setContentsMargins(4, 0, 4, 0)
        col.setSpacing(6)
        h = QHBoxLayout()
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(14)
        col.addLayout(h)
        self.ai_out = QVBoxLayout()
        h.addLayout(self.ai_out, 1)
        import ai_order_ui as OU
        import settings_link as SL
        self.ai_nophoto = OU.btn(SL.tr("Sin fotos"))
        self.ai_nophoto.setCheckable(True)
        self.ai_nophoto.setChecked(not self.ai_photos)
        self.ai_nophoto.setToolTip(SL.tr("Las fotos se usan en el trabajo, pero no salen de tu equipo"))
        self.ai_nophoto.toggled.connect(self._photos_off)
        h.addWidget(self.ai_nophoto, 0, Qt.AlignTop)
        self.ai_month = _label("", "wcMuted")
        h.addWidget(self.ai_month, 0, Qt.AlignTop)
        self.ai_what = QWidget()                        # sin nada que avisar, oculta: no deja hueco
        wh = QHBoxLayout(self.ai_what)
        wh.setContentsMargins(0, 0, 0, 0)
        wh.setSpacing(9)
        wh.addWidget(OU.pic("info", 14, T.MUTED), 0, Qt.AlignTop)
        self.ai_what_text = OU.lbl("", "aoSoft")
        self.ai_what_text.setWordWrap(True)
        self.ai_what_text.setTextFormat(Qt.PlainText)  # lo escribe el motor: texto llano
        wh.addWidget(self.ai_what_text, 1)
        self.ai_what.hide()
        col.addWidget(self.ai_what)
        self.ai_note.setStyleSheet(OU.QSS)
        mid.addWidget(self.ai_note)
        self.search.order.connect(self.order)
        self.search.files_changed.connect(self._files)
        self.search.level_changed.connect(self._level)

    def _photos_off(self, off: bool) -> None:
        self.ai_photos = not off
        self._fill_hits(self.search.text())

    def _level(self, lid: str) -> None:
        self.ai_level = lid
        self._fill_hits(self.search.text())

    def _levels(self) -> None:
        """El botón del nivel: siempre a la vista, con el que se va a usar."""
        import ai_order as O
        ls = O.levels(self.ai[0], self._attached())
        ids = [x.id for x in ls]
        if self.ai_level not in ids:
            self.ai_level = ""
        try:
            cur = self.ai_level or (self.ai[0].tier() if ls else "")
        except Exception:
            cur = ""
        self.search.set_levels(ls, cur if cur in ids else (ids[0] if ids else ""))

    def _files(self) -> None:
        self.ai_files = list(self.search.tray.items)
        self._fill_hits(self.search.text())
        if self._order_after and not self.search.tray.reading:
            self.order()

    def _takes_files(self) -> bool:
        return bool(getattr(self.ai[0], "attachments", False))

    def _attached(self) -> list:
        """Lo que se le da al motor: los adjuntos leídos o, si aún no los admite, sus rutas."""
        if not self._takes_files():
            return list(self.search.files)
        import ai_order_files as F
        a = self.search.tray.atts()
        return a if self.ai_photos else F.without_photos(a)

    def _draft(self, text: str):
        """Lo que el motor dice de este encargo antes de hacerlo (sin red); None si no contesta."""
        try:
            kw = {"tier": self.search.level} if self.search.level else {}
            return self.ai[0].draft(text, self._attached() if self.ai_photos or self._takes_files() else [], **kw)
        except Exception:
            return None

    def _fill_order(self, text: str) -> None:
        import ai_order_ui as OU
        import settings_link as SL
        if text != self.ai_text:
            self._order_after = False
        self.ai_text = text
        self._levels()
        d = self.ai_draft = self._draft(text)
        lv = next((x for x in self.search.levels if x.id == self.search.level), None)
        if d is not None and d.can and lv is not None and not lv.can:      # no se cambia de nivel sin decirlo
            d = self.ai_draft = replace(d, can=False, why=lv.why)
        self.search.tray.set_said(d.files if d is not None else ())
        OU.clear(self.ai_out)
        if d is not None and (d.egress.head or d.egress.text):
            self.ai_out.addWidget(OU.egress_row(d.egress))
        what = (d.what or "").strip() if d is not None and d.can and text.strip() else ""
        self.ai_what_text.setText(what)
        self.ai_what.setVisible(bool(what))
        self.ai_nophoto.setVisible(bool(self.ai_files) and ((d is not None and d.photos) or not self.ai_photos))
        self.ai_month.setText("" if d is None or not d.month else
                              f"{SL.tr('Este mes')} {d.month}" + (f" {SL.tr('de')} {d.cap}" if d.cap else ""))
        can = bool(text.strip()) and d is not None and d.can
        self.search.go.setEnabled(can)
        name = self.ai[1].name if self.ai[1] is not None else "Pula"
        if can:
            r = self._line("ai", f"{SL.tr('Que lo haga')} {name}", SL.tr("Te pregunta lo que falte, lo hace y te lo enseña aquí mismo.") + "   ⏎",
                           "order", None, False)
            r.clicked.disconnect()
            r.clicked.connect(self.order)
            r.setObjectName("wcRow")           # la primera propuesta: la de Intro
            r.setStyleSheet(f"QFrame#wcRow {{ border-color: {OLD.tone(self)}; }}")
            self.hits_box.addWidget(r)
        elif text.strip() and d is not None and d.why:
            why = OU.lbl(d.why, "wcMuted")
            self.hits_box.addWidget(why)
        if can:
            self.hits_box.addWidget(_label(SL.tr("O hacerlo tú"), "wcMuted"))
        for p in self.search.files[:1]:
            self.hits_box.addWidget(self._line("library", SL.tr("Abrirlo sin más"), os.path.basename(p), "drop", p, False))

    def can_order(self) -> bool:
        d = getattr(self, "ai_draft", None)
        return self.ai is not None and d is not None and d.can and bool(self.ai_text.strip())

    def order(self) -> None:
        if not self.can_order():
            return
        self._order_after = self.search.tray.reading        # se encarga solo en cuanto se acabe de leer lo añadido
        if not self._order_after:
            self.act.emit("order", (self.ai_text, self._attached(), self.ai_photos, self.search.level))

    def forget_order(self) -> None:
        """El encargo ya está en marcha: el campo, vacío para otro."""
        self.ai_text, self.ai_files, self.ai_photos, self.ai_level = "", [], True, ""

    def _fill_hits(self, text: str) -> None:
        while self.hits_box.count():
            it = self.hits_box.takeAt(0)
            if it.widget() is not None:
                it.widget().deleteLater()
        if self.ai is not None:
            self._fill_order(text)
        self.hits = W.search(text, self.ent, self.spaces, self.profiles, self.tutorials)
        doubt = None
        if len(text.split()) >= 2:
            import modules_help as MH
            doubt = MH.doubt_of(text, self.ent)
        if doubt is not None:   # «¿Cuál necesito?»: la pregunta encima de sus dos opciones
            q = _label(doubt.question, "wcTitle")
            q.setStyleSheet(f"color: {T.TEXT_STRONG}; font-weight: 700; padding: 4px 8px 0 8px;")
            q.setToolTip(doubt.rule)
            self.hits_box.addWidget(q)
        for hit in self.hits:
            kind = {"intent": "intent", "space": "space", "profile": "profile", "tutorial": "tutorial"}[hit.kind]
            sub = "Próximamente" if hit.state == "soon" else hit.sub
            self.hits_box.addWidget(self._line(hit.icon, hit.title, sub, kind, hit.id, hit.state == "lock"))
        if doubt is not None:
            import settings_link as SL
            diff = QPushButton(SL.tr("Ver la diferencia ›"))
            diff.setObjectName("wcDiff")
            diff.setFlat(True)
            diff.setCursor(Qt.PointingHandCursor)
            diff.setStyleSheet("QPushButton#wcDiff { border: 0; background: transparent; padding: 2px 8px; "
                               f"color: {T.ACCENT}; text-align: left; }}")
            diff.clicked.connect(lambda: self.act.emit("modules", "diff"))
            self.hits_box.addWidget(diff)
        if text.strip() and not self.hits and not self.can_order():
            self.hits_box.addWidget(_label("No sé qué es eso todavía: prueba con otras palabras o elige abajo.",
                                           "wcMuted"))

        if self.ai is not None:         # el aviso de lo que sale ocupa sitio: las opciones no se aplastan, se desplaza
            for i in range(self.hits_box.count()):
                w = self.hits_box.itemAt(i).widget()
                w.setMinimumHeight(w.sizeHint().height())

    def _first_hit(self) -> None:
        if self.can_order():
            self.order()
            return
        if self.hits:
            h = self.hits[0]
            self.act.emit(h.kind, h.id)

    # -------------------------------------------------------- soltar
    def dragEnterEvent(self, e):
        if self._order_page() and self._can_add(e.mimeData()) or (
                e.mimeData().hasUrls() and any(u.isLocalFile() for u in e.mimeData().urls())):
            e.acceptProposedAction()
            self._hot(True)

    def _order_page(self) -> bool:
        return self.ai is not None and self.style == "search"

    @staticmethod
    def _can_add(md) -> bool:
        import ai_order_files_ui as FU
        return FU.can_drop(md)

    def dragLeaveEvent(self, e):
        self._hot(False)

    def dropEvent(self, e):
        self._hot(False)
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if self._order_page():
            import ai_order_files_ui as FU
            got = FU.from_mime(e.mimeData())
            if got:
                e.acceptProposedAction()
                self.search.add(got)
        elif paths:
            e.acceptProposedAction()
            self.act.emit("drop", paths[0])

    def _hot(self, on: bool) -> None:
        d = getattr(self, "drop", None)
        try:
            if d is not None:
                d.setProperty("hot", on)
                d.style().unpolish(d)
                d.style().polish(d)
        except RuntimeError:
            pass
