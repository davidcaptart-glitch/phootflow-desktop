"""«¿Qué hace cada módulo?»: pantalla del Shell (como Library y Ajustes), aprobada por David: A «Escaparate» con el
encendido de la B al escribir en «Quiero…», la ficha de cada módulo, «Diferencias» y «¿Cuál necesito?».

Textos de `module_cards` por `modules_help` (nunca copiados aquí), lo de la interfaz por `settings_link.tr`, colores de
`theme.py` y los dibujos de `modules_art`. «Quiero…» solo enciende: nunca abre nada. Abrir pasa por la puerta del Shell
(`on_open`); lo que la licencia no da se dice, pero su ficha se lee; lo «próximamente» no tiene «Abrir».
Lo pone en marcha `shell_wiring.show_modules`."""
from __future__ import annotations

from PySide6.QtCore import QByteArray, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QFrame, QGraphicsOpacityEffect, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QScrollArea, QSizePolicy, QStackedWidget, QToolButton, QVBoxLayout,
                               QWidget)

import brand_icons as BI
import icons as I
import module_cards as MC
import modules_art as ART
import modules_help as H
import settings_link as SL
import shell_inside_old as OLD
import theme as T

tr = SL.tr

QSS = f"""
QWidget#mhScreen {{ background: {T.CHROME}; }}
QScrollArea#mhScroll, QWidget#mhInner {{ background: transparent; border: 0; }}
QLabel#mhTitle {{ color: {T.TEXT_STRONG}; font-size: 22px; font-weight: 800; }}
QLabel#mhH2 {{ color: {T.TEXT_STRONG}; font-size: 24px; font-weight: 800; letter-spacing: 0.5px; }}
QLabel#mhName {{ color: {T.TEXT_STRONG}; font-size: 14px; font-weight: 800; letter-spacing: 0.4px; }}
QLabel#mhName[soon="true"] {{ color: {T.MUTED}; }}
QLabel#mhText {{ color: {T.TEXT_SOFT}; font-size: 12.5px; }}
QLabel#mhLead {{ color: {T.TEXT}; font-size: 15px; }}
QLabel#mhMuted {{ color: {T.MUTED}; font-size: 11.5px; }}
QLabel#mhLbl {{ color: {T.MUTED}; font-size: 10.5px; font-weight: 700; letter-spacing: 0.8px; }}
QLabel#mhTag {{ color: {T.MUTED}; font-size: 9.5px; font-weight: 700; letter-spacing: 0.5px; padding: 1px 6px;
    border-radius: 5px; background: {T.SURFACE_3}; border: 1px solid {T.EDGE}; }}
QLabel#mhLock {{ color: {T.WARN}; font-size: 12px; }}
QLabel#mhReason {{ color: {T.TEXT_SOFT}; font-size: 12.5px; }}
QFrame#mhCard {{ background: {T.SURFACE}; border: 1px solid {T.LINE}; border-radius: 14px; }}
QFrame#mhCard:hover, QFrame#mhCard:focus {{ border-color: {T.EDGE_HOVER}; }}
QFrame#mhCard[place="true"] {{ border-style: dashed; border-color: {T.EDGE}; }}
QFrame#mhSection {{ background: {T.SURFACE}; border: 1px solid {T.LINE}; border-radius: 12px; }}
QLineEdit#mhWant {{ background: {T.SURFACE}; border: 1px solid {T.EDGE}; border-radius: 11px; padding: 0 14px;
    min-height: 42px; color: {T.TEXT_STRONG}; font-size: 14px; }}
QLineEdit#mhWant:focus {{ border-color: {T.ACCENT}; }}
QPushButton#mhSeg {{ background: transparent; border: 0; border-radius: 7px; padding: 6px 14px; color: {T.ICON};
    font-size: 13px; font-weight: 600; }}
QPushButton#mhSeg:checked {{ background: {T.SURFACE_3}; color: {T.WHITE}; }}
QFrame#mhSegBox {{ background: {T.BORDER}; border: 1px solid {T.LINE}; border-radius: 10px; }}
QPushButton#mhChip {{ background: transparent; border: 1px solid {T.EDGE}; border-radius: 11px; padding: 4px 12px;
    color: {T.TEXT_SOFT}; font-size: 12px; }}
QPushButton#mhChip:hover {{ border-color: {T.EDGE_HOVER}; color: {T.WHITE}; }}
QPushButton#mhChip:checked {{ background: {T.ACCENT_FILL}; border-color: {T.ACCENT_FILL}; color: {T.WHITE}; }}
QPushButton#mhLink {{ background: transparent; border: 0; color: {T.ACCENT}; font-size: 12.5px; padding: 0; text-align: left; }}
QPushButton#mhLink:hover {{ color: {T.ACCENT_HOVER}; }}
QPushButton#mhSide {{ background: transparent; border: 0; border-radius: 8px; padding: 6px 8px; text-align: left;
    color: {T.ICON}; font-size: 12.5px; }}
QPushButton#mhSide:hover {{ background: {T.SURFACE_2}; color: {T.TEXT}; }}
QPushButton#mhSide:checked {{ background: {T.SURFACE_3}; color: {T.WHITE}; font-weight: 700; }}
QPushButton#mhPrimary {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {T.ACCENT_FILL}, stop:1 {T.VIOLET});
    color: {T.WHITE}; border: 0; border-radius: 9px; padding: 8px 18px; font-weight: 700; }}
QPushButton#mhPrimary:disabled {{ background: {T.SURFACE_3}; color: {T.FAINT}; }}
QPushButton#mhBtn {{ background: {T.SURFACE}; color: {T.TEXT_SOFT}; border: 1px solid {T.EDGE}; border-radius: 9px;
    padding: 8px 14px; }}
QPushButton#mhBtn:hover {{ border-color: {T.EDGE_HOVER}; color: {T.WHITE}; }}
QFrame#mhSideBox {{ background: {T.SURFACE}; border-right: 1px solid {T.LINE}; }}
"""

ART_CACHE: dict = {}


def svg_pixmap(svg: str, w: int, h: int, dpr: float = 1.0) -> QPixmap:
    """Un SVG de `modules_art` pintado a `w`×`h` (con la densidad de la pantalla). En caché por texto y tamaño."""
    key = (svg, w, h, dpr)
    pm = ART_CACHE.get(key)
    if pm is None:
        pm = QPixmap(max(1, int(w * dpr)), max(1, int(h * dpr)))
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        QSvgRenderer(QByteArray(svg.encode("utf-8"))).render(p, QRectF(0, 0, pm.width(), pm.height()))
        p.end()
        pm.setDevicePixelRatio(dpr)
        if len(ART_CACHE) > 400:
            ART_CACHE.clear()
        ART_CACHE[key] = pm
    return pm


def _space(target: str):
    """El espacio de «ws:<id>» en el registro."""
    import workspaces.registry as R
    return R.get(target)


def accent(module: str) -> str:
    if module.startswith("ws:"):
        import shell_spaces as SS
        return SS.color(_space(module))
    return BI.ACCENT.get(module, T.EDGE_HOVER)


def logo_label(module: str, size: int, muted: bool = False) -> QLabel:
    lab = QLabel()
    lab.setFixedSize(size, size)
    if module.startswith("ws:"):
        import shell_spaces as SS
        lab.setPixmap(SS.badge(_space(module), size))
    elif module in getattr(BI, "_GLYPH", {}):
        lab.setPixmap(BI.pixmap(module, size, muted=muted))
    else:   # LIBRARY: el mismo botón del carril (borde y su icono)
        lab.setAlignment(Qt.AlignCenter)
        lab.setPixmap(I.pixmap("library", int(size * .55), T.TEXT_SOFT))
        lab.setStyleSheet(f"background:{T.SURFACE};border:1px solid {T.EDGE};border-radius:{int(size * .25)}px;")
    return lab


def _label(text: str, name: str, wrap: bool = False) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName(name)
    lab.setWordWrap(wrap)
    lab.setTextInteractionFlags(Qt.NoTextInteraction)
    return lab


class BeforeAfter(QWidget):
    """El antes → después de un módulo (`modules_art.scene`), a lo ancho que le den."""

    def __init__(self, module: str, height: int = 50, muted: bool = False, parent=None):
        super().__init__(parent)
        self.module, self.muted = module, muted
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumWidth(120)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        aw = 26
        one = max(10, (self.width() - aw) // 2)
        h = self.height()
        dpr = self.devicePixelRatioF() or 1.0
        if self.muted:
            p.setOpacity(0.45)
        for i, done in enumerate((False, True)):
            x = i * (one + aw)
            pm = svg_pixmap(ART.scene(self.module, done, one, h), one, h, dpr)
            if self.muted:
                pm = QPixmap.fromImage(pm.toImage().convertToFormat(pm.toImage().Format.Format_Grayscale8))
                pm.setDevicePixelRatio(dpr)
            r = QRectF(x, 0, one, h)
            from PySide6.QtGui import QPainterPath
            path = QPainterPath()
            path.addRoundedRect(r, 6, 6)
            p.save()
            p.setClipPath(path)
            p.drawPixmap(r, pm, QRectF(0, 0, pm.width(), pm.height()))
            p.restore()
        p.setOpacity(1.0)
        p.setPen(QColor(T.MUTED))
        p.drawText(QRectF(one, 0, aw, h), Qt.AlignCenter, "→")


class ModuleCard(QFrame):
    """Tarjeta de un módulo en el escaparate: logo, nombre, «Se parece a…» o su estado, la frase y el antes → después.
    Clic o Intro = su ficha."""

    picked = Signal(str)

    def __init__(self, e: H.Entry, parent=None):
        super().__init__(parent)
        self.setObjectName("mhCard")
        self.setProperty("place", e.place)
        self.entry = e
        self.module = e.module
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(f"{e.name}: {e.tagline}")
        soon = e.state == "soon"
        v = QVBoxLayout(self)
        v.setContentsMargins(13, 13, 13, 13)
        v.setSpacing(9)
        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(logo_label(e.module, 34, muted=soon))
        name = _label(e.name.upper(), "mhName")
        name.setProperty("soon", soon)
        head.addWidget(name)
        head.addStretch(1)
        if soon:
            head.addWidget(_label(tr("PRÓXIMAMENTE"), "mhTag"))
        elif e.state == "lock":
            lock = QLabel()
            lock.setPixmap(I.pixmap("lock", 14, T.WARN))
            lock.setToolTip(e.message)
            head.addWidget(lock)
        if e.like and not soon:
            like = _label(tr("Se parece a") + " " + e.like, "mhMuted")
            like.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            like.retone = lambda tone: like.setWordWrap(bool(tone))         # con la letra nueva, en dos líneas: ensanchaba la tarjeta
            head.addWidget(like)
        v.addLayout(head)
        text = _label(e.tagline, "mhText", True)
        text.setMinimumHeight(54)
        text.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        v.addWidget(text)
        v.addWidget(BeforeAfter(e.module, 50, muted=soon))
        self._fx = QGraphicsOpacityEffect(self)
        self._fx.setOpacity(1.0)
        self.setGraphicsEffect(self._fx)

    def set_lit(self, state: str) -> None:
        """`on` = encaja con lo escrito (borde de su color), `off` = atenuada, `` = normal."""
        self._fx.setOpacity(0.4 if state == "off" else 1.0)
        if state == "on":
            self.setStyleSheet(f"QFrame#mhCard {{ border: 2px solid {accent(self.module)}; }}")
        else:
            self.setStyleSheet("")

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.picked.emit(self.module)
        super().mouseReleaseEvent(e)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.picked.emit(self.module)
            return
        super().keyPressEvent(e)


ZOOM = 16          # el círculo amplía ×16 el borde del hombro contra el cielo
ZOOM_NOTE = {"studio": "Píxeles: si se amplía mucho, pierde nitidez.",
             "edits": "Píxeles: si se amplía mucho, pierde nitidez.",
             "vector": "Trazos y formas, sin píxeles: se amplía a cualquier tamaño.",
             "graphics": "La foto sigue siendo de píxeles; se usa ya, en el tamaño de la pieza."}


class DiffPicture(QWidget):
    """La escena de un módulo en «Diferencias» con un círculo que amplía ×16 el mismo borde de verdad: en los de
    píxeles, los píxeles de lo que se ve (vecino más próximo: se ven los cuadros); en Vector, la ilustración vuelta a
    dibujar a ×16 desde sus curvas (borde limpio). En Studio, una cortina antes/después que se arrastra."""

    H = 210

    def __init__(self, module: str, parent=None):
        super().__init__(parent)
        self.module = module
        self.split = 0.5
        self.setFixedHeight(self.H)
        self.setMinimumWidth(200)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        if module == "studio":
            self.setCursor(Qt.SplitHCursor)
            self.setToolTip(tr("Arrastra para comparar sin revelar y revelada"))

    def _svg(self, w: int, h: int, clean: bool = False) -> str:
        return ART.diff_scene(self.module, w, h, clean, tr("Mi primera comunión"), tr("Sábado 16 de mayo · 12:00"))

    def zoom_rect(self) -> QRectF:
        d = min(96, self.height() * .46)
        return QRectF(self.width() - d - 10, self.height() - d - 8, d, d)

    def zoom_pixmap(self, d: int, dpr: float = 1.0) -> QPixmap:
        """Lo que enseña el círculo (d × d): ×16 del borde, de verdad."""
        w, h = self.width(), self.height()
        zx, zy = ART.zoom_point(self.module, w, h)
        src = d / ZOOM
        out = QPixmap(int(d * dpr), int(d * dpr))
        out.fill(Qt.transparent)
        p = QPainter(out)
        if self.module == "vector":   # se vuelve a dibujar desde las curvas: el borde sigue limpio
            p.setRenderHint(QPainter.Antialiasing)
            k = ZOOM * dpr
            QSvgRenderer(QByteArray(self._svg(w, h, clean=True).encode("utf-8"))).render(
                p, QRectF(-(zx - src / 2) * k, -(zy - src / 2) * k, w * k, h * k))
        else:                          # los píxeles de lo que se ve, sin suavizar
            img = svg_pixmap(self._svg(w, h, clean=True) if self.module != "studio" else ART.diff_studio(w, h)[1],
                             w, h, 1.0).toImage()
            crop = img.copy(int(zx - src / 2), int(zy - src / 2), max(1, int(round(src))), max(1, int(round(src))))
            p.drawImage(QRectF(0, 0, out.width(), out.height()),
                        crop.scaled(out.width(), out.height(), Qt.IgnoreAspectRatio, Qt.FastTransformation))
        p.end()
        out.setDevicePixelRatio(dpr)
        return out

    def paintEvent(self, _e):
        from PySide6.QtGui import QPainterPath
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        dpr = self.devicePixelRatioF() or 1.0
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(0, 0, w, h), 8, 8)
        p.setClipPath(clip)
        if self.module == "studio":
            before, after = ART.diff_studio(w, h)
            a, b = svg_pixmap(before, w, h, dpr), svg_pixmap(after, w, h, dpr)
            x = int(w * self.split)
            p.drawPixmap(QRectF(0, 0, x, h), a, QRectF(0, 0, x * dpr, h * dpr))
            p.drawPixmap(QRectF(x, 0, w - x, h), b, QRectF(x * dpr, 0, (w - x) * dpr, h * dpr))
            p.setPen(QPen(QColor(T.WHITE), 2))
            p.drawLine(QPointF(x, 0), QPointF(x, h))
            p.setBrush(QColor(T.WHITE))
            p.drawEllipse(QPointF(x, h / 2), 8, 8)
        else:
            p.drawPixmap(QRectF(0, 0, w, h), svg_pixmap(self._svg(w, h), w, h, dpr), QRectF(0, 0, w * dpr, h * dpr))
        r = self.zoom_rect()
        zx, zy = ART.zoom_point(self.module, w, h)
        p.setPen(QPen(QColor(T.WHITE), 1.2, Qt.DashLine))
        p.setBrush(Qt.NoBrush)
        s = r.width() / ZOOM
        p.drawRect(QRectF(zx - s / 2, zy - s / 2, s, s))
        circle = QPainterPath()
        circle.addEllipse(r)
        p.save()
        p.setClipPath(circle)
        p.drawPixmap(r, self.zoom_pixmap(int(r.width()), dpr), QRectF(0, 0, r.width() * dpr, r.height() * dpr))
        p.restore()
        p.setPen(QPen(QColor(T.WHITE), 3))
        p.drawEllipse(r)
        p.setPen(QColor(T.CHROME))
        tag = QRectF(r.center().x() - 16, r.top() - 24, 32, 18)
        p.setBrush(QColor(255, 255, 255, 220))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(tag, 5, 5)
        p.setPen(QColor(T.CHROME))
        p.drawText(tag, Qt.AlignCenter, f"×{ZOOM}")

    def mousePressEvent(self, e):
        self._drag(e)

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            self._drag(e)

    def _drag(self, e):
        if self.module == "studio" and self.width():
            self.split = max(0.05, min(0.95, e.position().x() / self.width()))
            self.update()


class DoubtCard(QFrame):
    """«¿Cuál necesito?»: la pregunta de `elegir.json`, su regla y las dos opciones con el logo de su módulo."""

    def __init__(self, d: H.Doubt, on_pick, on_diff, parent=None):
        super().__init__(parent)
        self.setObjectName("mhSection")
        self.setStyleSheet(f"QFrame#mhSection {{ border: 1px solid {T.VIOLET_LIGHT}; }}")
        self.doubt = d
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(8)
        v.addWidget(_label(tr("¿Cuál necesito?").upper(), "mhLbl"))
        v.addWidget(_label(d.question, "mhLead", True))
        row = QHBoxLayout()
        row.setSpacing(10)
        self.options: dict[str, QPushButton] = {}
        for m, label, state in d.options:
            b = QPushButton(label)
            b.setObjectName("mhBtn")
            b.setCursor(Qt.PointingHandCursor)
            if m in getattr(BI, "_GLYPH", {}):
                b.setIcon(BI.qicon(m, 20))
                b.setIconSize(QSize(20, 20))
            name = (MC.card(m) or {}).get("name", m)
            b.setToolTip(name + (" · " + tr("no está en tu licencia") if state == "lock" else ""))
            b.setStyleSheet(f"QPushButton#mhBtn {{ border-color: {accent(m)}; }}")
            b.clicked.connect(lambda _=False, mm=m: on_pick(mm))
            row.addWidget(b)
            self.options[m] = b
        row.addStretch(1)
        self.diff = QPushButton(tr("Ver la diferencia ›"))
        self.diff.setObjectName("mhLink")
        self.diff.clicked.connect(on_diff)
        row.addWidget(self.diff)
        v.addLayout(row)
        if d.rule:
            v.addWidget(_label(d.rule, "mhMuted", True))


def section(title: str) -> tuple[QFrame, QVBoxLayout]:
    box = QFrame()
    box.setObjectName("mhSection")
    v = QVBoxLayout(box)
    v.setContentsMargins(13, 12, 13, 13)
    v.setSpacing(7)
    v.addWidget(_label(title.upper(), "mhLbl"))
    return box, v


def _module_chip(module: str, text: str, on_click) -> QPushButton:
    b = QPushButton(text)
    b.setObjectName("mhChip")
    b.setCursor(Qt.PointingHandCursor)
    col = accent(module)
    b.setStyleSheet(f"QPushButton#mhChip {{ border-color: {col}; color: {col}; font-weight: 600; }}")
    b.clicked.connect(lambda: on_click(module))
    return b


class ModulesScreen(QWidget):
    """La pantalla. `on_open(módulo)` abre por la puerta del Shell; `on_academy(id)` abre una guía; `ent_fn()` = los
    derechos de la licencia (None = todo abierto). `titleChanged` = el texto de su pestaña."""

    titleChanged = Signal(str)
    PAGES = ("all", "card")

    def __init__(self, on_open=None, on_academy=None, ent_fn=None, parent=None):
        super().__init__(parent)
        self.setObjectName("mhScreen")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(QSS)
        self.on_open = on_open or (lambda m: None)
        self.on_academy = on_academy or (lambda tid: None)
        self.ent_fn = ent_fn or (lambda: None)
        self.current = ""
        self.cards: dict[str, ModuleCard] = {}
        self.lit = H.Lit()
        self.doubt_card = None
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 12)
        root.setSpacing(12)
        top = QHBoxLayout()
        self.title = _label(tr("¿Qué hace cada módulo?"), "mhTitle")
        top.addWidget(self.title)
        top.addStretch(1)
        self.seg_box = QFrame()
        self.seg_box.setObjectName("mhSegBox")
        sh = QHBoxLayout(self.seg_box)
        sh.setContentsMargins(3, 3, 3, 3)
        sh.setSpacing(2)
        self.seg: dict[str, QPushButton] = {}
        for key, text in self._segments():
            b = QPushButton(tr(text))
            b.setObjectName("mhSeg")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self.show_page(k))
            sh.addWidget(b)
            self.seg[key] = b
        top.addWidget(self.seg_box)
        root.addLayout(top)
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)
        self.pages: dict[str, QWidget] = {}
        self._build_all()
        self._build_card()
        self._build_diff()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(220)
        self._timer.timeout.connect(self._relight)
        self.show_page("all")
        OLD.wear(self, "inicio")

    # ---------------------------------------------------------------- páginas
    def _want_size(self, tone: str) -> None:
        """Alto fijo con el marco nuevo: con el dedo, la lupa se quedaba abajo."""
        self.want.setMinimumHeight(OLD.wide(self, 0, 44, 50))
        self.want.setMaximumHeight(OLD.wide(self, 16777215, 44, 50))

    def _segments(self):
        return (("all", "Todos los módulos"), ("diff", "Diferencias"))

    def _add_page(self, key: str, w: QWidget) -> None:
        self.pages[key] = w
        self.stack.addWidget(w)

    def show_page(self, key: str) -> None:
        if key not in self.pages:
            return
        self.stack.setCurrentWidget(self.pages[key])
        for k, b in self.seg.items():
            b.setChecked(k == key or (key == "card" and k == "all"))
        if key != "card":
            self.current = ""
        self.titleChanged.emit(self.tab_title())

    def page(self) -> str:
        w = self.stack.currentWidget()
        return next((k for k, p in self.pages.items() if p is w), "")

    def tab_title(self) -> str:
        if self.page() == "card" and self.current:
            e = H.entry(self.current)
            return tr("¿Qué hace cada módulo?") + " · " + (e.name if e else self.current)
        return tr("¿Qué hace cada módulo?")

    def refresh(self) -> None:
        """Vuelve a leer la licencia (lo que se abre o no) y repinta el escaparate y la ficha a la vista."""
        self._fill_grid()
        if self.page() == "card" and self.current:
            self.show_card(self.current)

    # ---------------------------------------------------------------- A «Escaparate»
    def _build_all(self) -> None:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        row = QHBoxLayout()
        row.setSpacing(14)
        self.want = QLineEdit()
        self.want.setObjectName("mhWant")
        self.want.setPlaceholderText(tr("Quiero…  (escribe lo que quieres hacer)"))
        self.want.addAction(I.icon("search", 18), QLineEdit.LeadingPosition)
        self.want.setClearButtonEnabled(True)
        self.want.setMaximumWidth(620)
        self.want.retone = self._want_size
        self.want.textChanged.connect(lambda _t: self._timer.start())
        row.addWidget(self.want, 1)
        q, opts = H.filters()
        row.addWidget(_label(q, "mhMuted"))
        row.addStretch(1)
        v.addLayout(row)
        self.reason = _label("", "mhReason", True)
        self.reason.hide()
        v.addWidget(self.reason)
        chips = QHBoxLayout()
        chips.setSpacing(8)
        self.chips: dict[str, QPushButton] = {}
        for m, text in opts.items():
            b = QPushButton(text)
            b.setObjectName("mhChip")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.toggled.connect(lambda on, mm=m: self._chip(mm, on))
            chips.addWidget(b)
            self.chips[m] = b
        chips.addStretch(1)
        v.addLayout(chips)
        self.doubt_host = QVBoxLayout()
        v.addLayout(self.doubt_host)
        scroll = QScrollArea()
        scroll.setObjectName("mhScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        inner.setObjectName("mhInner")
        self.grid = QGridLayout(inner)
        self.grid.setContentsMargins(0, 4, 0, 4)
        self.grid.setSpacing(14)
        for c in range(4):
            self.grid.setColumnStretch(c, 1)
        scroll.setWidget(inner)
        v.addWidget(scroll, 1)
        self._add_page("all", w)
        self._fill_grid()

    def _fill_grid(self) -> None:
        while self.grid.count():
            it = self.grid.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        self.cards = {}
        ents = H.entries(self.ent_fn())
        col = row = 0
        for e in ents:
            card = ModuleCard(e)
            card.picked.connect(self.show_card)
            span = 2 if e.place else 1
            if col + span > 4:
                col, row = 0, row + 1
            self.grid.addWidget(card, row, col, 1, span)
            self.cards[e.module] = card
            col += span
            if col >= 4:
                col, row = 0, row + 1
        self.grid.setRowStretch(row + 1, 1)
        self._apply_lit()

    def _chip(self, module: str, on: bool) -> None:
        if on:
            for m, b in self.chips.items():
                if m != module and b.isChecked():
                    b.blockSignals(True)
                    b.setChecked(False)
                    b.blockSignals(False)
            self.want.blockSignals(True)
            self.want.clear()
            self.want.blockSignals(False)
            self.lit = H.Lit([module], "", "chip")
        else:
            self.lit = H.Lit()
        self._apply_lit()

    def _relight(self) -> None:
        for b in self.chips.values():
            b.blockSignals(True)
            b.setChecked(False)
            b.blockSignals(False)
        self.lit = H.lit(self.want.text(), self.ent_fn())
        self._apply_lit()

    def _apply_lit(self) -> None:
        on = set(self.lit.modules)
        for m, c in self.cards.items():
            c.set_lit("" if not on else ("on" if m in on else "off"))
        self._show_reason()
        self._show_doubt(H.doubt(self.lit.route) if self.lit.kind == "ask" and self.lit.route is not None else None)

    def _show_doubt(self, d) -> None:
        """«¿Cuál necesito?» encima de las tarjetas cuando lo escrito puede ser de dos módulos: la pregunta, la regla,
        las dos opciones (cada una lleva a su ficha, nunca abre el módulo) y «Ver la diferencia ›»."""
        while self.doubt_host.count():
            it = self.doubt_host.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        self.doubt_card = None
        if d is None:
            return
        self.doubt_card = DoubtCard(d, self.show_card, lambda: self.show_page("diff"))
        self.doubt_host.addWidget(self.doubt_card)

    def _show_reason(self) -> None:
        if self.lit.kind == "ask":   # lo dice la tarjeta de la duda
            self.reason.hide()
            return
        text = self.lit.reason if self.lit.kind not in ("none", "chip") or self.lit.modules else ""
        if self.lit.kind in ("out", "none") and self.want.text().strip() and len(self.want.text().split()) >= 2:
            text = self.lit.reason or tr("No sé todavía qué módulo es. Prueba con otras palabras o mira las tarjetas.")
        self.reason.setText(text)
        self.reason.setVisible(bool(text))

    # ---------------------------------------------------------------- ficha
    def _build_card(self) -> None:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(16)
        side = QFrame()
        side.setObjectName("mhSideBox")
        side.setFixedWidth(190)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(10, 12, 10, 12)
        sv.setSpacing(2)
        sv.addWidget(_label(tr("MÓDULOS"), "mhLbl"))
        self.side: dict[str, QPushButton] = {}
        for e in H.entries():
            b = QPushButton(e.name)
            b.setObjectName("mhSide")
            b.setCheckable(True)
            b.setIcon(I.icon("library", 18) if e.place else BI.qicon(e.module, 20, dim_off=False)
                      if e.module in getattr(BI, "_GLYPH", {}) else I.icon("info", 18))
            b.setIconSize(QSize(20, 20))
            b.clicked.connect(lambda _=False, m=e.module: self.show_card(m))
            sv.addWidget(b)
            self.side[e.module] = b
        sv.addStretch(1)
        back = QPushButton(tr("‹ Todos los módulos"))
        back.setObjectName("mhLink")
        back.clicked.connect(lambda: self.show_page("all"))
        sv.addWidget(back)
        h.addWidget(side)
        self.card_scroll = QScrollArea()
        self.card_scroll.setObjectName("mhScroll")
        self.card_scroll.setWidgetResizable(True)
        self.card_scroll.setFrameShape(QFrame.NoFrame)
        h.addWidget(self.card_scroll, 1)
        self._add_page("card", w)

    def show_card(self, module: str) -> bool:
        """La ficha de un módulo. False si no existe."""
        c = MC.card(module)
        e = H.entry(module, self.ent_fn())
        if c is None or e is None:
            return False
        self.current = module
        for m, b in self.side.items():
            b.setChecked(m == module)
        self.card_scroll.setWidget(self._card_body(c, e))
        self.show_page("card")
        return True

    def _card_body(self, c: dict, e: H.Entry) -> QWidget:
        body = QWidget()
        body.setObjectName("mhInner")
        v = QVBoxLayout(body)
        v.setContentsMargins(0, 0, 8, 8)
        v.setSpacing(14)
        hero = QHBoxLayout()
        hero.setSpacing(20)
        col = QVBoxLayout()
        col.setSpacing(10)
        head = QHBoxLayout()
        head.setSpacing(14)
        head.addWidget(logo_label(e.module, 56, muted=e.state == "soon"))
        names = QVBoxLayout()
        names.setSpacing(3)
        names.addWidget(_label(e.name.upper(), "mhH2"))
        sub = []
        if e.state == "soon":
            sub.append(tr("Próximamente: aún no se puede abrir"))
        if e.like:
            sub.append(tr("Se parece a") + " " + e.like)
        works = (c.get("compare") or {}).get("works_with")
        if works:
            sub.append(works)
        if sub:
            names.addWidget(_label(" · ".join(sub), "mhMuted"))
        head.addLayout(names)
        head.addStretch(1)
        col.addLayout(head)
        col.addWidget(_label(e.tagline, "mhLead", True))
        col.addWidget(_label(c.get("purpose", ""), "mhText", True))
        btns = QHBoxLayout()
        btns.setSpacing(10)
        if e.state != "soon" and not e.place:
            op = QPushButton(tr("Abrir") + " " + e.name)
            op.setObjectName("mhPrimary")
            op.setEnabled(e.state == "ok")
            op.clicked.connect(lambda: self.on_open(e.module))
            btns.addWidget(op)
        elif e.place:
            op = QPushButton(tr("Abrir") + " " + e.name)
            op.setObjectName("mhPrimary")
            op.clicked.connect(lambda: self.on_open(e.module))
            btns.addWidget(op)
        tut = H.tutorial_of(e.module)
        if tut:
            ac = QPushButton(I.icon("academy", 16), " " + tr("Su guía en Academy ›"))
            ac.setObjectName("mhBtn")
            ac.setToolTip(tut.get("title", ""))
            ac.clicked.connect(lambda: self.on_academy(tut["id"]))
            btns.addWidget(ac)
        btns.addStretch(1)
        col.addLayout(btns)
        if e.state == "lock" and e.message:
            col.addWidget(_label("🔒  " + e.message, "mhLock", True))
        hero.addLayout(col, 1)
        if c.get("kind") == "space":                 # un espacio no tiene dibujo de antes y después
            v.addLayout(hero)
            return self._card_rest(v, c, body)
        art = QVBoxLayout()
        art.setSpacing(6)
        ba = BeforeAfter(e.module, 170, muted=e.state == "soon")
        ba.setFixedWidth(430)
        art.addWidget(ba)
        cap = QHBoxLayout()
        cap.addWidget(_label(tr("Antes"), "mhMuted"))
        cap.addStretch(1)
        cap.addWidget(_label(tr("Después"), "mhMuted"))
        art.addLayout(cap)
        art.addStretch(1)
        hero.addLayout(art)
        v.addLayout(hero)
        return self._card_rest(v, c, body)

    def _card_rest(self, v: QVBoxLayout, c: dict, body: QWidget) -> QWidget:
        """Lo de debajo de la cabecera: cuándo sí y cuándo no, ejemplos, qué entra y sale, con qué sigue."""
        r1 = QHBoxLayout()
        r1.setSpacing(12)
        yes, yv = section(tr("Cuándo sí"))
        for t in c.get("use_when", []):
            yv.addWidget(_label("✓  " + t, "mhText", True))
        r1.addWidget(yes, 1)
        if c.get("not_when"):
            no, nv = section(tr("Cuándo no · mejor otro"))
            for n in c["not_when"]:
                rr = QHBoxLayout()
                rr.addWidget(_label("✕  " + n["when"], "mhText", True), 1)
                other = MC.card(n["use"]) or {}
                rr.addWidget(_module_chip(n["use"], other.get("name", n["use"]) + " ›", self.show_card), 0, Qt.AlignTop)
                nv.addLayout(rr)
            r1.addWidget(no, 1)
        v.addLayout(r1)

        r2 = QHBoxLayout()
        r2.setSpacing(12)
        ex, ev = section(tr("Lo que se pide así: «Quiero…»"))
        from ui import FlowLayout
        flow = FlowLayout()
        for t in c.get("examples", []):
            chip = QPushButton("«" + t + "»")
            chip.setObjectName("mhChip")
            chip.setToolTip(tr("Probarlo en «Quiero…»"))
            chip.clicked.connect(lambda _=False, tt=t: self.try_want(tt))
            flow.addWidget(chip)
        holder = QWidget()
        holder.setLayout(flow)
        ev.addWidget(holder)
        r2.addWidget(ex, 2)
        io_, iv = section(tr("Qué entra y qué sale"))
        for t in c.get("inputs", []):
            iv.addWidget(_label(tr("Entra") + " · " + t, "mhText", True))
        for t in c.get("outputs", []):
            iv.addWidget(_label(tr("Sale") + " · " + t, "mhText", True))
        r2.addWidget(io_, 1)
        v.addLayout(r2)

        r3 = QHBoxLayout()
        r3.setSpacing(12)
        if c.get("next"):
            nx, xv = section(tr("Con qué sigue"))
            for n in c["next"]:
                rr = QHBoxLayout()
                rr.addWidget(_module_chip(n["module"], (MC.card(n["module"]) or {}).get("name", n["module"]),
                                          self.show_card), 0, Qt.AlignTop)
                rr.addWidget(_label(n.get("why", ""), "mhText", True), 1)
                xv.addLayout(rr)
            r3.addWidget(nx, 1)
        if c.get("coming_from"):
            cf, fv = section(tr("Si vienes de…"))
            for x in c["coming_from"]:
                fv.addWidget(_label(f"<b>{x.get('program', '')}</b> · {x.get('text', '')}", "mhText", True))
            r3.addWidget(cf, 1)
        if c.get("meanwhile"):
            mw, mv = section(tr("Mientras tanto"))
            for x in c["meanwhile"]:
                rr = QHBoxLayout()
                rr.addWidget(_module_chip(x["module"], (MC.card(x["module"]) or {}).get("name", x["module"]),
                                          self.show_card), 0, Qt.AlignTop)
                rr.addWidget(_label(x.get("why", ""), "mhText", True), 1)
                mv.addLayout(rr)
            r3.addWidget(mw, 1)
        v.addLayout(r3)
        v.addStretch(1)
        return body

    def try_want(self, text: str) -> None:
        """Lleva un ejemplo a «Quiero…» y enseña lo que enciende (no abre nada)."""
        self.show_page("all")
        self.want.setText(text)
        self._timer.stop()
        self._relight()

    # ---------------------------------------------------------------- Diferencias (Studio, Edits, Vector y Graphics)
    def _build_diff(self) -> None:
        cmp_ = MC.comparison()
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        v.addWidget(_label(tr("La misma imagen, de cuatro maneras"), "mhLead"))
        v.addWidget(_label(cmp_["line"], "mhText", True))
        row = QHBoxLayout()
        row.setSpacing(14)
        self.diff_pics: dict[str, DiffPicture] = {}
        for r in cmp_["rows"]:
            m = r["module"]
            box = QFrame()
            box.setObjectName("mhSection")
            bv = QVBoxLayout(box)
            bv.setContentsMargins(13, 12, 13, 13)
            bv.setSpacing(9)
            head = QHBoxLayout()
            head.setSpacing(10)
            head.addWidget(logo_label(m, 30))
            head.addWidget(_label(r.get("name", m).upper(), "mhName"))
            head.addStretch(1)
            bv.addLayout(head)
            pic = DiffPicture(m)
            self.diff_pics[m] = pic
            bv.addWidget(pic)
            note = _label(tr(ZOOM_NOTE[m]), "mhText", True)
            note.setStyleSheet(f"color: {T.OK if m == 'vector' else T.WARN};")
            bv.addWidget(note)
            for key, title in cmp_["columns"].items():
                if r.get(key):
                    bv.addWidget(_label(title.upper(), "mhLbl"))
                    bv.addWidget(_label(r[key], "mhText", True))
            card_btn = QPushButton(tr("Su ficha ›"))
            card_btn.setObjectName("mhLink")
            card_btn.clicked.connect(lambda _=False, mm=m: self.show_card(mm))
            bv.addWidget(card_btn)
            bv.addStretch(1)
            row.addWidget(box, 1)
        v.addLayout(row)
        rules = QHBoxLayout()
        rules.setSpacing(12)
        for a, b in (("studio", "edits"), ("graphics", "vector"), ("edits", "vector")):
            c = MC.confusion(a, b)
            if c:
                t = _label(f"<b>{MC.card(a)['name']} {tr('o')} {MC.card(b)['name']}</b> · {c['rule']}", "mhMuted", True)
                box = QFrame()
                box.setObjectName("mhSection")
                QVBoxLayout(box).addWidget(t)
                rules.addWidget(box, 1)
        v.addLayout(rules)
        v.addStretch(1)
        scroll = QScrollArea()
        scroll.setObjectName("mhScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        w.setObjectName("mhInner")
        scroll.setWidget(w)
        self._add_page("diff", scroll)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape and self.page() == "card":
            self.show_page("all")
            return
        super().keyPressEvent(e)
