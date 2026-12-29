"""Carril de módulos del Shell (diseño común aprobado, al estilo de la suite Affinity): a la izquierda, de arriba
abajo, la P de PhootFlow, los siete módulos con su logo (brand_icons, familia C), Library, Academy, Ajustes, una línea
y Exportar.

Solo interfaz: el Shell decide qué hace cada botón (`add_module` devuelve el botón para su QButtonGroup).

Ventanas bajas (decisión de David): la P, Library, Academy, Ajustes y Exportar quedan siempre fijos; los módulos van en
una zona que se desplaza (`ModuleScroll`): sin barra, con rueda, arrastre táctil y teclado; si no caben, un degradado
con un chevrón arriba o abajo dice que hay más (clic = un módulo más). El módulo marcado o con el foco se pone a la vista
solo. Los botones nunca se aplastan y el carril no sube el alto mínimo de la ventana."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QScroller, QToolButton,
                               QVBoxLayout, QWidget)

import brand_icons as BI
import theme as T

WIDTH = 76

QSS = f"""
QFrame#moduleRail {{ background: {T.BORDER}; border-right: 1px solid #141927; }}
QToolButton#railBtn {{ min-width: 64px; max-width: 64px; min-height: 58px; max-height: 58px; padding: 0;
    border: 0; border-radius: 10px; background: transparent; color: {T.MUTED}; font-size: 10.5px; font-weight: 600; }}
QToolButton#railBtn:hover {{ background: {T.SURFACE_2}; color: {T.TEXT}; }}
QToolButton#railBtn:checked {{ background: {T.SURFACE_3}; color: #FFFFFF; }}
QToolButton#railBtn[locked="true"] {{ color: #5A6275; }}
QToolButton#railBtn[coming="true"] {{ color: #5A6275; padding-top: 12px;
    min-height: 46px; max-height: 46px; }}
QToolButton#railBtn[coming="true"]:hover {{ background: {T.SURFACE_2}; color: {T.MUTED}; }}
QLabel#railSoon {{ font-size: 7px; font-weight: 700; padding: 0 2px; border-radius: 3px;
    background: {T.SURFACE_3}; color: {T.MUTED}; border: 1px solid {T.EDGE}; }}
QFrame#comingCard {{ background: {T.SURFACE}; border: 1px solid {T.EDGE}; border-radius: 12px; }}
QLabel#comingTitle {{ color: #FFFFFF; font-size: 15px; font-weight: 700; }}
QLabel#comingTag {{ color: {T.MUTED}; font-size: 10px; font-weight: 700; letter-spacing: 0.6px; }}
QLabel#comingText {{ color: {T.TEXT_SOFT}; font-size: 12px; }}
QLabel#comingMuted {{ color: {T.MUTED}; font-size: 11px; }}
QToolButton#railAcademy, QToolButton#railLibrary {{ min-width: 64px; max-width: 64px; min-height: 58px; max-height: 58px; padding: 0;
    border: 1px solid {T.EDGE}; border-radius: 10px; background: {T.SURFACE}; color: {T.TEXT}; font-size: 10.5px;
    font-weight: 600; }}
QToolButton#railAcademy:hover, QToolButton#railLibrary:hover {{ border-color: {T.EDGE_HOVER}; color: #FFFFFF; }}
QToolButton#railLibrary[active="true"] {{ background: {T.SURFACE_3}; border-color: #34405A; color: #FFFFFF; }}
QToolButton#railSettings {{ min-width: 64px; max-width: 64px; min-height: 58px; max-height: 58px; padding: 0;
    border: 1px solid {T.EDGE}; border-radius: 10px; background: {T.SURFACE}; color: {T.TEXT}; font-size: 10.5px;
    font-weight: 600; }}
QToolButton#railSettings:hover {{ border-color: {T.EDGE_HOVER}; color: #FFFFFF; }}
QToolButton#railSettings[active="true"] {{ background: {T.SURFACE_3}; border: 1px solid {T.ACCENT}; color: #FFFFFF; }}
QToolButton#railExport {{ min-width: 64px; max-width: 64px; min-height: 58px; max-height: 58px; padding: 0;
    border: 0; border-radius: 10px; color: #FFFFFF; font-size: 10.5px; font-weight: 600;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {T.ACCENT_FILL}, stop:1 {T.VIOLET}); }}
QToolButton#railExport:hover {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #FF2C9C, stop:1 #8E49FF); }}
QToolButton#railExport:disabled {{ background: {T.SURFACE_3}; color: #5A6275; }}
QFrame#railLine {{ background: {T.LINE}; max-height: 1px; min-height: 1px; }}
QScrollArea#railScroll, QWidget#railMods {{ background: transparent; border: 0; }}
QToolButton#railMore {{ border: 0; padding: 0; color: {T.TEXT}; font-size: 13px; font-weight: 600; }}
QToolButton#railMore:hover {{ color: #FFFFFF; }}
QToolButton#railMore[edge="top"] {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {T.BORDER},
    stop:0.8 {T.BORDER}, stop:1 rgba(5,7,15,0)); }}
QToolButton#railMore[edge="bottom"] {{ background: qlineargradient(x1:0, y1:1, x2:0, y2:0, stop:0 {T.BORDER},
    stop:0.8 {T.BORDER}, stop:1 rgba(5,7,15,0)); }}
"""

MORE_H = 18        # alto de la franja «hay más»
GAP, TIGHT = 4, 0  # separación entre módulos: la de siempre y la justa para que quepan
STEP = 62          # un botón de módulo + su separación


class ModuleScroll(QScrollArea):
    """La zona de los módulos: se desplaza sin barra y avisa con ▴/▾ de lo que queda fuera."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("railScroll")
        self.setFrameShape(QFrame.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.NoFocus)
        self.inner = QWidget()
        self.inner.setObjectName("railMods")
        self.lay = QVBoxLayout(self.inner)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(GAP)
        self.lay.addStretch(1)
        self.setWidget(self.inner)
        self.setMinimumHeight(STEP)          # el carril nunca exige más alto que un módulo
        QScroller.grabGesture(self.viewport(), QScroller.TouchGesture)
        self.more = {}
        import icons as I
        for edge, ico, d in (("top", "chev_up", -1), ("bottom", "chev_down", 1)):
            b = QToolButton(self)
            b.setObjectName("railMore")
            b.setProperty("edge", edge)
            b.setIcon(I.icon(ico, 16, T.TEXT))
            b.setIconSize(QSize(16, 16))
            b.setCursor(Qt.PointingHandCursor)
            b.setFocusPolicy(Qt.NoFocus)
            b.setToolTip("Hay más módulos: desplaza con la rueda o pulsa aquí")
            b.clicked.connect(lambda _=False, d=d: self.step(d))
            b.hide()
            self.more[edge] = b
        sb = self.verticalScrollBar()
        sb.valueChanged.connect(lambda _v: self._edges())
        sb.rangeChanged.connect(lambda *_a: self._edges())

    def add(self, w: QWidget) -> None:
        self.lay.insertWidget(self.lay.count() - 1, w, 0, Qt.AlignHCenter)
        QTimer.singleShot(0, self, self._fit)
        w.installEventFilter(self)
        if hasattr(w, "toggled"):
            w.toggled.connect(lambda on, w=w: on and QTimer.singleShot(0, w, lambda: self.show_widget(w)))

    def _fit(self) -> None:
        """Si por poco no caben todos, se juntan (nunca se aplastan); con sitio, su separación de siempre."""
        ws = [w for w in self.inner.findChildren(QToolButton, options=Qt.FindDirectChildrenOnly) if not w.isHidden()]
        need = sum(w.sizeHint().height() for w in ws)
        gap = GAP if need + GAP * len(ws) <= self.height() else TIGHT
        if gap != self.lay.spacing():
            self.lay.setSpacing(gap)

    def step(self, d: int) -> None:
        sb = self.verticalScrollBar()
        sb.setValue(sb.value() + d * STEP)

    def show_widget(self, w: QWidget) -> None:
        """Pone el botón a la vista (sin que lo tapen las franjas ▴/▾)."""
        if w.isVisibleTo(self.inner):
            self.ensureWidgetVisible(w, 0, MORE_H)

    def eventFilter(self, obj, e):
        if e.type() == QEvent.FocusIn:
            self.show_widget(obj)
        return False

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()
        for w in self.inner.findChildren(QToolButton):   # al encoger, el módulo marcado sigue a la vista
            if w.isCheckable() and w.isChecked():
                QTimer.singleShot(0, w, lambda w=w: self.show_widget(w))
        self._edges()

    def _edges(self) -> None:
        sb = self.verticalScrollBar()
        w = self.width()
        top, bot = self.more["top"], self.more["bottom"]
        top.setGeometry(0, 0, w, MORE_H)
        bot.setGeometry(0, self.height() - MORE_H, w, MORE_H)
        top.setVisible(sb.value() > sb.minimum())
        bot.setVisible(sb.value() < sb.maximum())
        top.raise_()
        bot.raise_()


def _rail_button(text: str, tip: str, name: str = "railBtn") -> QToolButton:
    b = QToolButton()
    b.setObjectName(name)
    b.setText(text)
    b.setToolTip(tip)
    b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
    b.setIconSize(QSize(24, 24))
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.TabFocus)
    return b


class ModuleRail(QFrame):
    """El carril. Señales: `library`, `academy`, `settings` y `export_clicked` (lo que hacen lo decide el Shell)."""

    library = Signal()
    coming = Signal(str)     # clic en un módulo «Próximamente»: el Shell enseña su tarjeta (no entra)
    academy = Signal()
    settings = Signal()
    export_clicked = Signal()

    def __init__(self, mark_path: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("moduleRail")
        self.setFixedWidth(WIDTH)
        self.setStyleSheet(QSS)
        self.v = v = QVBoxLayout(self)
        v.setContentsMargins(6, 6, 6, 6)
        v.setSpacing(4)
        self.mark = QLabel()
        self.mark.setAlignment(Qt.AlignCenter)
        self.mark.setToolTip("PhootFlow")
        if mark_path:
            pm = QPixmap(mark_path)
            if not pm.isNull():
                dpr = self.devicePixelRatioF() or 1.0
                pm = pm.scaled(int(32 * dpr), int(32 * dpr), Qt.KeepAspectRatio, Qt.SmoothTransformation)
                pm.setDevicePixelRatio(dpr)
                self.mark.setPixmap(pm)
        v.addWidget(self.mark, 0, Qt.AlignHCenter)
        v.addSpacing(6)
        self.scroll = ModuleScroll()
        self._mods = self.scroll.lay
        v.addWidget(self.scroll, 1)
        self.b_library = _rail_button("Library", "Library: todos tus recursos de PhootFlow (fotos, diseños, vectores, "
                                      "marcas…) en un solo catálogo", "railLibrary")
        self.b_library.clicked.connect(self.library)
        v.addWidget(self.b_library, 0, Qt.AlignHCenter)
        self.b_academy = _rail_button("Academy", "Aprende una técnica y hazla en PhootFlow: tutoriales y guías",
                                      "railAcademy")
        self.b_academy.clicked.connect(self.academy)
        v.addWidget(self.b_academy, 0, Qt.AlignHCenter)
        self.b_settings = _rail_button("Ajustes", "Ajustes de PhootFlow: al abrir, tableta, nube, privacidad, IA… "
                                       "(Ctrl+,)", "railSettings")
        self.b_settings.clicked.connect(self.settings)
        v.addWidget(self.b_settings, 0, Qt.AlignHCenter)
        line = QFrame()
        line.setObjectName("railLine")
        line.setFixedWidth(40)
        v.addSpacing(2)
        v.addWidget(line, 0, Qt.AlignHCenter)
        v.addSpacing(2)
        self.b_export = _rail_button("Exportar", "Exportar lo que estás viendo", "railExport")
        self.b_export.clicked.connect(self.export_clicked)
        v.addWidget(self.b_export, 0, Qt.AlignHCenter)
        self.buttons: dict[str, QToolButton] = {}
        self.coming_buttons: dict[str, QToolButton] = {}

    def set_library_icon(self, icon) -> None:
        self.b_library.setIcon(icon)

    def set_library_active(self, on: bool) -> None:
        """Library a la vista (pantalla en el Shell): su botón marcado."""
        self.b_library.setProperty("active", bool(on))
        self.b_library.style().unpolish(self.b_library)
        self.b_library.style().polish(self.b_library)

    def set_settings_icon(self, icon) -> None:
        self.b_settings.setIcon(icon)

    def set_settings_active(self, on: bool) -> None:
        """Ajustes a la vista (pantalla en el Shell): su botón marcado con el borde magenta."""
        self.b_settings.setProperty("active", bool(on))
        self.b_settings.setChecked(False)
        self.b_settings.style().unpolish(self.b_settings)
        self.b_settings.style().polish(self.b_settings)
        self.b_settings.setIcon(self._settings_icons[bool(on)] if hasattr(self, "_settings_icons") else
                                self.b_settings.icon())

    def set_settings_icons(self, off, on) -> None:
        """Iconos del engranaje: normal y con la pantalla abierta (magenta)."""
        self._settings_icons = {False: off, True: on}
        self.b_settings.setIcon(off)

    def set_academy_icon(self, icon) -> None:
        self.b_academy.setIcon(icon)

    def set_export_icon(self, icon) -> None:
        self.b_export.setIcon(icon)

    def add_module(self, key: str, text: str, tip: str) -> QToolButton:
        """Botón de un módulo con su logo (atenuado mientras no está elegido)."""
        b = _rail_button(text, tip)
        b.setCheckable(True)
        b.setProperty("module", key)
        if key in BI.MODULES:
            b.setIcon(BI.qicon(key, 24, dim_off=True))
        self.scroll.add(b)
        self.buttons[key] = b
        return b

    def add_coming(self, key: str, text: str, tip: str) -> QToolButton:
        """Módulo decidido que aún no se puede usar: logo en gris, «PRONTO» y sin marcarse; el clic emite `coming`."""
        import settings_link as SL
        b = _rail_button(text, tip + " · " + SL.tr("Próximamente"))
        b.setProperty("module", key)
        b.setProperty("coming", True)
        b.setIcon(QIcon(BI.pixmap(key, 24, muted=True)))
        soon = QLabel(SL.tr("PRONTO"), b)
        soon.setObjectName("railSoon")
        soon.setStyleSheet(QSS)
        soon.ensurePolished()
        soon.setFixedSize(soon.fontMetrics().horizontalAdvance(soon.text()) + 8, 11)
        soon.setAlignment(Qt.AlignCenter)
        soon.move(64 - soon.width() - 3, 2)
        soon.setAttribute(Qt.WA_TransparentForMouseEvents)
        b.clicked.connect(lambda _=False, k=key: self.coming.emit(k))
        self.scroll.add(b)
        self.coming_buttons[key] = b
        return b

    def show_current(self) -> None:
        """Pone a la vista el módulo marcado (lo llama el Shell al cambiar de módulo, también por Ctrl+K)."""
        for b in self.buttons.values():
            if b.isChecked():
                self.scroll.show_widget(b)


class ComingCard(QFrame):
    """Tarjeta de un módulo «Próximamente» (su ficha de `module_cards`): qué será y qué usar mientras. No entra en él."""

    def __init__(self, key: str, parent: QWidget | None = None):
        super().__init__(parent, Qt.Popup)
        import module_cards as MC
        import settings_link as SL
        self.setObjectName("comingCard")
        self.setStyleSheet(QSS)
        self.setFixedWidth(340)
        c = MC.card(key) or {"name": key.title(), "tagline": "", "purpose": "", "not_when": []}
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 14, 16, 14)
        v.setSpacing(8)
        head = QHBoxLayout()
        head.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(BI.pixmap(key, 36))
        head.addWidget(logo)
        col = QVBoxLayout()
        col.setSpacing(1)
        t = QLabel(c.get("name", key.title()).upper())
        t.setObjectName("comingTitle")
        tag = QLabel(SL.tr("PRÓXIMAMENTE · AÚN NO SE PUEDE ABRIR"))
        tag.setObjectName("comingTag")
        col.addWidget(t)
        col.addWidget(tag)
        head.addLayout(col, 1)
        v.addLayout(head)
        text = (c.get("tagline") or "").replace("Próximamente: ", "")
        lab = QLabel(text[:1].upper() + text[1:])
        lab.setObjectName("comingText")
        lab.setWordWrap(True)
        v.addWidget(lab)
        alts = [n for n in c.get("not_when", []) if isinstance(n, dict) and n.get("when")]
        if alts:
            mean = QLabel(SL.tr("Mientras tanto:") + "\n" + "\n".join("· " + n["when"] for n in alts[:3]))
            mean.setObjectName("comingMuted")
            mean.setWordWrap(True)
            v.addWidget(mean)
        row = QHBoxLayout()
        row.addStretch(1)
        ok = QPushButton(SL.tr("Entendido"))
        ok.clicked.connect(self.close)
        row.addWidget(ok)
        v.addLayout(row)
        self.key = key

    def show_by(self, button: QWidget) -> None:
        """Se abre a la derecha del botón del carril, sin salirse de la pantalla."""
        from PySide6.QtCore import QPoint
        self.adjustSize()
        p = button.mapToGlobal(QPoint(button.width() + 8, 0))
        scr = button.screen().availableGeometry() if button.screen() else None
        if scr is not None:
            p.setY(max(scr.top(), min(p.y(), scr.bottom() - self.height())))
        self.move(p)
        self.show()
