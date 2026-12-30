"""Kit común de vista para los Specialized Workspaces (docs/estilo_comun.md §2).

Todos los workspaces se ven igual: cabecera con el logo y el nombre del espacio, navegación vertical con «Panel»
primero, páginas en tarjetas con un `h1` y una línea de explicación, como mucho una acción principal por página,
secciones futuras con candado y «Próximamente» (se ven, no se pulsan) y una banda fina del color del espacio con «Volver»
sobre la vista de un módulo prestada (`Shell.borrow_view`).

Sin QSS propio: solo `objectName` de `theme.QSS` (los de este kit los pone la sesión del estilo común; ver
`OBJECT_NAMES`) y el color del espacio de `shell_spaces.color`, que se pinta (es distinto en cada espacio). Lo
activo (navegación y chips marcados) va en ese color con `space_qss`, puesto en el marco y sus páginas, nunca en la
vista prestada ni en theme.QSS; el degradado queda solo en la acción principal.

    frame = VK.WorkspaceFrame(ws)                  # ws = workspaces.registry.Workspace o su id
    frame.header_left(nombre_editable); frame.header_right(botón)
    panel = VK.Page("Panel", "Lo que hay en este proyecto y lo siguiente.")
    panel.card("Estado").add(...)
    frame.add_page("panel", "Panel", "info", panel)
    frame.add_page("designs", "Diseños", "pen", página)
    frame.add_planned()                            # las secciones `planned` del catálogo, bloqueadas
    frame.add_hidden("designer", banda_y_vista)    # fuera de la navegación
    frame.go("designs")

Distribución aprobada de cada espacio (docs/estilo_comun.md §6), opcional; piezas en `workspaces.view_layout`:

    frame = VK.WorkspaceFrame("dtf", layout="route")          # C: recorrido numerado arriba; sin nada, barra izquierda (A)
    tira = frame.strip("Diseños", add=self.add_files)          # elementos a la izquierda; tira.set_items([...])
    tira.picked.connect(self.elegir)
    props = frame.props()                                      # a la derecha
    props.fact("size", "Tamaño de impresión"); props.table("Proyecto", [("film", "Film")])
    props.set_next("Preparar los diseños", lambda: frame.go("prep"))
    frame.sides_for("job", strip=False)                        # qué lados se ven en una página
    frame.set_done("job", True)                                # ✓ en el recorrido
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QFormLayout, QFrame, QHBoxLayout, QLabel, QLayout, QListWidget, QListWidgetItem, QPushButton,
                               QScrollArea, QStackedWidget, QVBoxLayout, QWidget)

import icons as I

# los objectName del kit (en theme.QSS, de la sesión del estilo común)
OBJECT_NAMES = ("wsHeader", "wsNav", "wsCard", "wsBand", "wsTitle", "warn", "empty")
NOTE_KINDS = ("warn", "empty", "muted", "faint")
LOCKED_TEXT = "Próximamente"
PANEL_ICON = "info"      # el Panel lleva el mismo icono en todos los espacios
NAV_WIDTH = 190
KEY_ROLE = Qt.UserRole + 1


def _ws(ws):
    if isinstance(ws, str):
        from workspaces import registry as R
        found = R.get(ws)
        if found is None:
            raise KeyError(f"no hay ningún workspace «{ws}»")
        return found
    return ws


def space_color(ws) -> str:
    """El color del espacio (brand_icons vía shell_spaces); nunca se usa como fondo grande."""
    try:
        import shell_spaces as SS
        return SS.color(ws)
    except ImportError:   # sin la parte visual del Shell (pruebas mínimas): el acento de la app
        import theme
        return theme.ACCENT


def _rgb(c: str):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _lum(rgb) -> float:
    def ch(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    """Contraste WCAG entre dos colores #RRGGBB."""
    la, lb = sorted((_lum(_rgb(a)), _lum(_rgb(b))), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def mix(color: str, under: str, alpha: float) -> str:
    """`color` con opacidad `alpha` sobre `under`, como lo pinta Qt."""
    c, u = _rgb(color), _rgb(under)
    return "#" + "".join(f"{round(a * alpha + b * (1 - alpha)):02x}" for a, b in zip(c, u))


ACTIVE_ALPHA = 0.16      # fondo de lo activo: el color del espacio a esta opacidad


def active_colors(ws) -> dict:
    """Colores de lo activo de un espacio y el contraste del texto sobre ellos (WCAG ≥ 4,5)."""
    import theme as T
    col = space_color(ws)
    r, g, b = _rgb(col)
    out = {"color": col, "bg": f"rgba({r}, {g}, {b}, {ACTIVE_ALPHA})",
           "border": f"rgba({r}, {g}, {b}, 0.75)"}
    out["nav_bg"] = mix(col, T.SURFACE, ACTIVE_ALPHA)
    out["chip_bg"] = mix(col, T.SURFACE_2, ACTIVE_ALPHA)
    out["contrast"] = min(contrast(T.TEXT_STRONG, out["nav_bg"]), contrast(T.TEXT_STRONG, out["chip_bg"]))
    return out


def space_qss(ws) -> str:
    """Lo activo (navegación y chips marcados) en el color del espacio. Se pone en el marco y en sus páginas, nunca
    en la vista prestada de un módulo ni en theme.QSS: los módulos y el Shell siguen en magenta. El degradado
    queda solo en la acción principal (QPushButton#primary, de theme.QSS)."""
    import theme as T
    a = active_colors(ws)
    return (f"QListWidget#wsNav::item:selected {{ background: {a['bg']}; color: {T.TEXT_STRONG};"
            f" border-left: 2px solid {a['color']}; }}\n"
            f"QPushButton#chip:checked, QCheckBox#chip:checked {{ background: {a['bg']};"
            f" border: 1px solid {a['border']}; color: {T.TEXT_STRONG}; }}\n"
            f"QLabel#chipAccent {{ background: {a['bg']}; }}\n")


def space_name(ws) -> str:
    try:
        import shell_spaces as SS
        return SS.nice_name(ws)
    except ImportError:
        return ws.name


def short_path(path: str) -> str:
    """Una ruta para leerla: las dos últimas partes. La entera va en la ayuda."""
    parts = [p for p in path.replace("\\", "/").split("/") if p]
    return path if len(parts) < 4 else "…\u200b/" + "/".join(parts[-2:])


def note(text: str, kind: str = "muted") -> QLabel:
    """Aviso o texto secundario: «warn» (algo que revisar), «empty» (no hay nada aún), «muted», «faint»."""
    if kind not in NOTE_KINDS:
        raise ValueError(f"tipo de nota desconocido: {kind!r}")
    lab = QLabel(text)
    lab.setObjectName(kind)
    lab.setWordWrap(True)
    if kind == "empty":
        lab.setAlignment(Qt.AlignCenter)
    return lab


class Words(QLabel):
    """Texto en varias líneas que siempre tiene el alto que necesita: dentro de una tarjeta, Qt cortaba la última."""

    def __init__(self, text: str = "", kind: str = "", low: int = 0):
        super().__init__(text)
        self.low = low                                    # el alto que guarda aunque el texto sea corto
        self.setObjectName(kind)
        self.setWordWrap(True)
        self.setMinimumHeight(low)

    def hasHeightForWidth(self) -> bool:
        return False                                      # el alto ya va puesto: un formulario montaba la fila siguiente encima

    def sizeHint(self):
        s = super().sizeHint()
        s.setHeight(max(self.low, self.minimumHeight()))
        return s

    def _fit(self) -> None:
        h = max(self.low, self.heightForWidth(self.width()))
        if h > 0 and h != self.minimumHeight():
            self.setMinimumHeight(h)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        QTimer.singleShot(0, self, self._fit)             # fuera del reparto en curso: dentro, Qt no volvía a colocar lo de debajo

    def setText(self, text: str) -> None:
        super().setText(text)
        self._fit()


def clear_layout(lay) -> None:
    """Vacía una fila o columna (también las de dentro). Esconde cada widget antes de `deleteLater`: si no, se sigue
    viendo hasta que Qt lo borra, encima de lo nuevo. En un QFormLayout quita también las filas: `takeAt` deja el
    hueco y las filas vacías se acumulan. Sin `removeRow`, que borra en el acto (un botón de la fila que se está
    pulsando se borraría bajo su propia señal)."""
    def drop(it):
        if it is None:
            return
        w, sub = it.widget(), it.layout()
        if w is not None:
            w.hide()
            w.setParent(None)
            w.deleteLater()
        elif sub is not None:
            clear_layout(sub)
            sub.deleteLater()

    if isinstance(lay, QFormLayout):
        while lay.rowCount():
            row = lay.takeRow(0)
            drop(row.labelItem)
            drop(row.fieldItem)
        return
    while lay.count():
        drop(lay.takeAt(0))


def needs(view, *buttons, when=None, tip: str = "Elige antes algo de la lista") -> None:
    """Botones que solo valen con algo elegido en `view` (lista o tabla): en gris y con el motivo mientras no lo haya, en
    vez de pulsarse y no hacer nada. Vale una fila de botones. `when()` cambia la condición (que haya algo en la lista)."""
    flat = [w for b in buttons for w in ([b.itemAt(i).widget() for i in range(b.count())] if isinstance(b, QLayout)
                                         else [b]) if w is not None]
    own = {b: b.toolTip() for b in flat}

    last = [None]

    def sync(*_):
        try:
            on = bool(when()) if when is not None else view.currentRow() >= 0
            if on == last[0]:           # al rellenar una lista larga se llama una vez por foto
                return
            last[0] = on
            for b, t in own.items():
                b.setEnabled(on)
                b.setToolTip(t if on else tip)
        except RuntimeError:            # la página se está cerrando
            pass
    m = view.model()
    for sig in (view.itemSelectionChanged, view.selectionModel().currentChanged, m.rowsInserted, m.rowsRemoved, m.modelReset):
        sig.connect(sync)
    before = getattr(view, "needs_sync", None)      # para cuando `when` depende de algo más que de la lista
    view.needs_sync = sync if before is None else lambda: (before(), sync())
    sync()


def menu_needs(menu, has, *actions) -> None:
    """Entradas de un menú que solo valen con algo abierto: en gris mientras `has()` sea falso."""
    menu.aboutToShow.connect(lambda: [a.setEnabled(bool(has())) for a in actions])


def button(text: str, kind: str = "ghost", icon: str | None = None, tip: str = "") -> QPushButton:
    if kind not in ("primary", "ghost", "flat", "small"):
        raise ValueError(f"tipo de botón desconocido: {kind!r}")
    b = QPushButton(text)
    b.setObjectName(kind)
    b.setCursor(Qt.PointingHandCursor)
    if icon:
        b.setIcon(I.icon(icon, 16))
    if tip:
        b.setToolTip(tip)
    return b


class Card(QFrame):
    """Tarjeta SURFACE_2 (radio 12) con su rótulo opcional en `cardTitle`."""

    def __init__(self, title: str = ""):
        super().__init__()
        self.setObjectName("wsCard")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(18, 16, 18, 16)
        self.lay.setSpacing(8)
        self.title = None
        if title:
            self.title = QLabel(title.upper())
            self.title.setObjectName("cardTitle")
            self.lay.addWidget(self.title)

    def add(self, w, stretch: int = 0):
        if isinstance(w, QWidget):
            self.lay.addWidget(w, stretch)
        else:
            self.lay.addLayout(w, stretch)
        return w


class Blank(QWidget):
    """Sin nada abierto todavía: el logo del espacio, una frase y por dónde se empieza, en el centro del hueco."""

    def __init__(self, ws, title: str, text: str, action: str, fn):
        super().__init__()
        v = QVBoxLayout(self)
        v.setSpacing(12)
        v.addStretch(1)
        logo = QLabel()
        import shell_spaces as SS
        logo.setPixmap(SS.badge(_ws(ws), 88))
        v.addWidget(logo, 0, Qt.AlignHCenter)
        self.title = QLabel(title)
        self.title.setObjectName("h1")
        self.title.setAlignment(Qt.AlignCenter)
        self.title.setWordWrap(True)
        v.addWidget(self.title)
        self.text = note(text, "empty")
        v.addWidget(self.text)
        self.button = button("  " + action, "ghost", "plus")
        self.button.clicked.connect(lambda: fn())
        v.addWidget(self.button, 0, Qt.AlignHCenter)
        v.addStretch(1)


class Notice(QFrame):
    """Un aviso en su tarjeta, con el borde de su color: icono, título, una línea y, si hace falta, un botón.
    `kind`: warn (revisar), error (lo impide), ok, plain. `say("")` la esconde."""
    LOOK = {"warn": ("WARN", "warn"), "error": ("DANGER", "x"), "ok": ("OK", "check"), "plain": ("LINE", "")}

    def __init__(self, kind: str = "warn", button_text: str = "", fn=None, icon: str = ""):
        super().__init__()
        import theme as T
        name, ic = self.LOOK[kind]
        color = getattr(T, name)
        self.kind = kind
        self.setObjectName("wsNotice")
        self.setProperty("kind", kind)
        h = QHBoxLayout(self)
        h.setContentsMargins(14, 10, 12, 10)
        h.setSpacing(12)
        if icon or ic:
            lab = QLabel()
            lab.setPixmap(I.pixmap(icon or ic, 20, T.ICON if kind == "plain" else color))
            h.addWidget(lab)
        v = QVBoxLayout()
        v.setSpacing(2)
        self.t, self.s = QLabel(), QLabel()
        self.t.setObjectName("noticeTitle")
        self.s.setObjectName("muted")
        for lab in (self.t, self.s):
            lab.setWordWrap(True)
            v.addWidget(lab)
        h.addLayout(v, 1)
        self.b = button(button_text, "ghost")
        self.b.setVisible(bool(button_text))
        if fn:
            self.b.clicked.connect(lambda: fn())
        h.addWidget(self.b)

    def say(self, title: str, text: str = "") -> None:
        self.t.setText(title)
        self.s.setText(text)
        self.s.setVisible(bool(text))
        self.setVisible(bool(title))


class Page(QScrollArea):
    """Página de un workspace: `h1`, una línea `muted` y tarjetas en columna (o en filas con `row`)."""

    def __init__(self, title: str, subtitle: str = ""):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        self.lay = QVBoxLayout(body)
        self.lay.setContentsMargins(28, 24, 28, 24)
        self.lay.setSpacing(16)
        self.h1 = QLabel(title)
        self.h1.setObjectName("h1")
        self.h1.setWordWrap(True)
        self.sub = note(subtitle, "muted")
        self.sub.setVisible(bool(subtitle))
        head = QVBoxLayout()
        head.setSpacing(4)
        head.addWidget(self.h1)
        head.addWidget(self.sub)
        self.head_row = QHBoxLayout()
        self.head_row.setSpacing(8)
        self.head_row.addLayout(head, 1)
        self.lay.addLayout(self.head_row)
        self._cards = QVBoxLayout()
        self._cards.setSpacing(16)
        self.lay.addLayout(self._cards)
        self.lay.addStretch(1)
        self._rows: list[QHBoxLayout] = []
        self.setWidget(body)
        self._primary: QPushButton | None = None

    def set_title(self, title: str, subtitle: str | None = None) -> None:
        self.h1.setText(title)
        if subtitle is not None:
            self.sub.setText(subtitle)
            self.sub.setVisible(bool(subtitle))

    def card(self, title: str = "", stretch: int = 0) -> Card:
        c = Card(title)
        self._cards.addWidget(c, stretch)
        return c

    def fill(self) -> None:
        """La tarjeta con `stretch` llega hasta abajo (sin hueco vacío debajo): para una zona de trabajo."""
        self.lay.setStretch(self.lay.count() - 1, 0)
        self.lay.setStretchFactor(self._cards, 1)

    def row(self, *cards_titles: str, stretches: tuple = ()) -> list[Card]:
        """Tarjetas lado a lado."""
        h = QHBoxLayout()
        h.setSpacing(16)
        out = []
        for i, t in enumerate(cards_titles):
            c = Card(t)
            h.addWidget(c, stretches[i] if i < len(stretches) else 1)
            out.append(c)
        self._cards.addLayout(h)
        self._rows.append(h)
        return out

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._stack_rows()

    def showEvent(self, e):
        super().showEvent(e)
        self._stack_rows()

    def eventFilter(self, o, e):     # noqa: N802
        out = super().eventFilter(o, e)
        if o is self.widget() and e.type() == QEvent.LayoutRequest:      # lo de dentro ha crecido (un desplegable relleno)
            self._stack_rows()
        return out

    def _stack_rows(self) -> None:
        """Las tarjetas que no caben lado a lado pasan una debajo de otra, en vez de dejar la página más ancha que la ventana."""
        m = self.lay.contentsMargins()
        room = self.viewport().width() - m.left() - m.right()
        for h in self._rows:
            need = [h.itemAt(i).minimumSize().width() for i in range(h.count()) if not h.itemAt(i).isEmpty()]
            way = QHBoxLayout.TopToBottom if sum(need) + h.spacing() * max(0, len(need) - 1) > room else QHBoxLayout.LeftToRight
            if h.direction() != way:
                h.setDirection(way)

    def add(self, w, stretch: int = 0):
        """Algo suelto entre las tarjetas (una nota, una fila de botones)."""
        if isinstance(w, QWidget):
            self._cards.addWidget(w, stretch)
        else:
            self._cards.addLayout(w, stretch)
        return w

    def primary(self, text: str, icon: str | None = None, tip: str = "") -> QPushButton:
        """La acción principal de la página (degradado), arriba a la derecha. Solo una."""
        if self._primary is not None:
            raise ValueError("una página solo tiene una acción principal")
        self._primary = button(text, "primary", icon, tip)
        self.head_row.addWidget(self._primary, 0, Qt.AlignTop)
        return self._primary

    def ghost(self, text: str, icon: str | None = None, tip: str = "") -> QPushButton:
        """Acción secundaria junto a la principal."""
        b = button(text, "ghost", icon, tip)
        self.head_row.insertWidget(self.head_row.count() - (1 if self._primary else 0), b, 0, Qt.AlignTop)
        return b


class WorkspaceFrame(QWidget):
    """Esqueleto de un workspace: cabecera, navegación (Panel primero) y páginas."""

    pageChanged = Signal(str)

    def __init__(self, ws, parent=None, layout: str = "nav"):
        """`layout`: «nav» = secciones a la izquierda (la de siempre, propuesta A); «route» = recorrido arriba (C)."""
        super().__init__(parent)
        if layout not in ("nav", "route"):
            raise ValueError(f"distribución desconocida: {layout!r}")
        self.ws = _ws(ws)
        # «root» = el fondo de la aplicación (theme.QSS): así el espacio no depende de la ventana que lo aloje
        self.setObjectName("root")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._keys: list[str] = []          # una por fila de la navegación (None en los bloqueados)
        self._index: dict[str, int] = {}    # clave → índice en `pages`
        self._locked: set[str] = set()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.header = QFrame()
        self.header.setObjectName("wsHeader")
        h = QHBoxLayout(self.header)
        h.setContentsMargins(14, 6, 10, 6)
        h.setSpacing(8)
        self.badge = QLabel()
        try:
            import shell_spaces as SS
            self.badge.setPixmap(SS.badge(self.ws, 22))
        except ImportError:
            pass
        self.space_lbl = QLabel(space_name(self.ws))
        self.space_lbl.setObjectName("meta")
        h.addWidget(self.badge)
        h.addWidget(self.space_lbl)
        self._left = QHBoxLayout()
        self._left.setSpacing(6)
        h.addLayout(self._left)
        h.addStretch(1)
        self._right = QHBoxLayout()
        self._right.setSpacing(4)
        h.addLayout(self._right)
        v.addWidget(self.header)
        self.body = body = QHBoxLayout()
        self.route = self._sides = None
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self.nav = QListWidget()
        self.nav.setObjectName("wsNav")
        self.nav.setIconSize(QSize(18, 18))
        self.nav.setFixedWidth(NAV_WIDTH)
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.nav.setTextElideMode(Qt.ElideRight)
        self.nav.setWordWrap(True)
        self.pages = QStackedWidget()
        body.addWidget(self.nav)
        body.addWidget(self.pages, 1)
        v.addLayout(body, 1)
        self.nav.currentRowChanged.connect(self._row_changed)
        self.qss = space_qss(self.ws)
        for w in (self.nav, self.header):
            w.setStyleSheet(self.qss)
        import shell_inside_old as OLD
        OLD.wear(self.header)
        if layout == "route":
            from workspaces import view_layout as VL
            self.route = VL.RouteBar(self, space_color(self.ws), self.badge.pixmap())
            v.insertWidget(1, self.route)
            self.nav.hide()                 # sigue siendo la navegación; el recorrido la pinta

    # ---------------------------------------------------------------- distribución (opcional)
    def _side(self):
        if self._sides is None:
            from workspaces import view_layout as VL
            self._sides = VL.Sides(self)
        return self._sides

    def strip(self, title: str, add=None, add_tip: str = "Añadir", empty: str = ""):
        """La tira de elementos a la izquierda de las páginas (`view_layout.ItemStrip`)."""
        from workspaces import view_layout as VL
        w = VL.ItemStrip(title, space_color(self.ws), add, add_tip, empty)
        self._side().add(w, title, True)
        return w

    def props(self, title: str = "Propiedades", width: int = 0):
        """Las propiedades a la derecha, con el siguiente paso (`view_layout.PropsPanel`)."""
        from workspaces import view_layout as VL
        w = VL.PropsPanel(title, width or VL.PROPS_WIDTH)
        self._side().add(w, title, False)
        return w

    def sides_for(self, key: str, strip: bool = True, props: bool = True) -> None:
        """Qué lados se ven en esa página. Sin decir nada: los dos, menos en el Panel y en una vista prestada."""
        s = self._side()
        s.rules[key] = (strip, props)
        if self.current() == key:
            s.show_for(key)

    def set_done(self, key: str, on: bool = True) -> None:
        """Paso terminado (✓) en el recorrido; con la barra izquierda no cambia nada."""
        if self.route is not None:
            self.route.set_done(key, on)

    # ---------------------------------------------------------------- cabecera
    def header_left(self, w: QWidget) -> QWidget:
        """Junto al nombre del espacio: el título del documento (QLineEdit#wsTitle) y su estado."""
        self._left.addWidget(w)
        return w

    def header_right(self, w: QWidget) -> QWidget:
        self._right.addWidget(w)
        return w

    # ---------------------------------------------------------------- páginas
    def add_page(self, key: str, title: str, icon: str, widget: QWidget) -> QWidget:
        if key in self._index or key in self._locked:
            raise ValueError(f"la página «{key}» ya existe")
        if not self._keys and key != "panel":
            raise ValueError("la primera página de un workspace es el Panel (clave «panel»)")
        if key == "panel":
            icon = PANEL_ICON
        it = QListWidgetItem(I.icon(icon, 18), title)
        it.setData(KEY_ROLE, key)
        self.nav.addItem(it)
        self._keys.append(key)
        self._index[key] = self.pages.addWidget(self._tint(widget))
        self._synced()
        return widget

    def _synced(self) -> None:
        if self.route is not None:
            self.route.sync()

    def add_locked(self, key: str, title: str, icon: str = "lock") -> None:
        """Sección que todavía no existe: se ve con el candado y «Próximamente» (en FAINT), no se pulsa."""
        if key in self._index or key in self._locked:
            raise ValueError(f"la página «{key}» ya existe")
        short = self.nav.fontMetrics().elidedText(title, Qt.ElideRight, NAV_WIDTH - 64)   # una línea: título
        it = QListWidgetItem(I.icon(icon, 18), f"{short}\n{LOCKED_TEXT}")
        it.setData(KEY_ROLE, key)
        it.setData(KEY_ROLE + 1, title)
        it.setFlags(Qt.NoItemFlags)
        it.setToolTip(f"{title}: todavía no está en esta versión de {space_name(self.ws)}.")
        self.nav.addItem(it)
        self._keys.append(key)
        self._locked.add(key)
        self._synced()

    def add_planned(self, icon: str = "lock") -> list[str]:
        """Las secciones `planned` del catálogo del workspace (sus `workflows`), bloqueadas. Así la lista vive en un
        solo sitio: al dar código a una, se cambia su estado en el catálogo y se registra con `unlock`."""
        out = []
        for wid, name, status in getattr(self.ws, "workflows", ()):
            if status == "planned" and wid not in self._index and wid not in self._locked:
                self.add_locked(wid, name, icon)
                out.append(wid)
        return out

    def unlock(self, key: str, widget: QWidget, title: str | None = None, icon: str | None = None) -> QWidget:
        """Una sección bloqueada que ya existe: misma fila, ahora con su página."""
        if key not in self._locked:
            raise KeyError(f"«{key}» no está bloqueada")
        row = self._keys.index(key)
        it = self.nav.item(row)
        it.setText(title or it.data(KEY_ROLE + 1))
        if icon:
            it.setIcon(I.icon(icon, 18))
        it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        it.setToolTip("")
        self._locked.discard(key)
        self._index[key] = self.pages.addWidget(self._wear(widget))
        self._synced()
        return widget

    def add_hidden(self, key: str, widget: QWidget) -> QWidget:
        """Página fuera de la navegación (la vista prestada de un módulo, un asistente)."""
        if key in self._index or key in self._locked:
            raise ValueError(f"la página «{key}» ya existe")
        self._index[key] = self.pages.addWidget(self._tint(widget))
        return widget

    def _tint(self, widget: QWidget) -> QWidget:
        """Las páginas del espacio llevan su color activo; la vista prestada de un módulo, no."""
        if not isinstance(widget, BorrowBand) and not widget.styleSheet():
            widget.setStyleSheet(self.qss)
        return self._wear(widget)

    @staticmethod
    def _wear(widget: QWidget) -> QWidget:
        """Con el marco nuevo, la letra y las medidas de ahora; apagado, nada. La vista prestada lleva las de su módulo."""
        if not isinstance(widget, BorrowBand):
            import shell_inside_old as OLD
            OLD.wear(widget)
        return widget

    def set_enabled(self, key: str, on: bool) -> None:
        """Deshabilita una página que existe (por ejemplo, sin proyecto abierto); no es «Próximamente»."""
        if key in self._locked:
            return
        row = self._keys.index(key)
        it = self.nav.item(row)
        it.setFlags(it.flags() | Qt.ItemIsEnabled if on else it.flags() & ~Qt.ItemIsEnabled)
        if not on and self.current() == key:
            self.go(self._keys[0])

    EXPORT_KEYS = ("export", "production", "shop", "delivery", "portal", "gallery")     # de la más directa a la menos

    def go_export(self) -> str:
        """El Exportar del carril dentro de un espacio: lleva a la página de la que salen los archivos. "" o por qué no."""
        key = next((k for k in self.EXPORT_KEYS if k in self._index and k in self._keys), None)
        if key is None:
            return "Este espacio todavía no tiene una página para exportar."
        if not self.nav.item(self._keys.index(key)).flags() & Qt.ItemIsEnabled:
            return "Aún no hay nada abierto que exportar: crea o abre algo desde el Panel."
        self.go(key)
        return ""

    def is_locked(self, key: str) -> bool:
        return key in self._locked

    def keys(self) -> list[str]:
        return list(self._keys)

    def page(self, key: str) -> QWidget:
        return self.pages.widget(self._index[key])

    def current(self) -> str:
        w = self.pages.currentWidget()
        return next((k for k, i in self._index.items() if self.pages.widget(i) is w), "")

    def go(self, key: str) -> None:
        if key in self._locked:
            return
        if key not in self._index:
            raise KeyError(key)
        if key in self._keys:
            row = self._keys.index(key)
            if self.nav.currentRow() == row:
                self._show(key)
            else:
                self.nav.setCurrentRow(row)   # → _row_changed → _show
        else:   # oculta: sin fila elegida en la navegación
            self.nav.blockSignals(True)
            self.nav.clearSelection()
            self.nav.setCurrentRow(-1)
            self.nav.blockSignals(False)
            self._show(key)

    def _row_changed(self, row: int) -> None:
        if 0 <= row < len(self._keys) and self._keys[row] in self._index:
            self._show(self._keys[row])

    def _show(self, key: str) -> None:
        self.pages.setCurrentIndex(self._index[key])
        if self._sides is not None:
            self._sides.show_for(key)
        self.pageChanged.emit(key)


class _Strip(QWidget):
    """La franja del color del espacio, debajo de la banda (2 px)."""
    THEMED = ("color",)

    def __init__(self, color: str):
        super().__init__()
        self.color = QColor(color)
        self.setFixedHeight(2)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), self.color)
        p.end()


class BorrowBand(QWidget):
    """Banda fina con «Volver» encima de la vista prestada de un módulo (`Shell.borrow_view`), y la vista debajo.

    `attach(vista)` la coloca; `detach()` la suelta (setParent(None)) para que el Shell la devuelva a su sitio."""

    back = Signal()

    def __init__(self, ws, back_text: str = "Volver"):
        super().__init__()
        self.ws = _ws(ws)
        self.view = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.band = QFrame()
        self.band.setObjectName("wsBand")
        h = QHBoxLayout(self.band)
        h.setContentsMargins(10, 5, 10, 5)
        h.setSpacing(8)
        self.b_back = button("  " + back_text, "ghost", "undo")
        self.b_back.clicked.connect(self.back.emit)
        h.addWidget(self.b_back)
        self.title = QLabel("")
        self.title.setObjectName("h1")
        h.addWidget(self.title)
        self.meta = QLabel("")
        self.meta.setObjectName("muted")
        h.addWidget(self.meta)
        h.addStretch(1)
        self._opts = QHBoxLayout()
        self._opts.setSpacing(8)
        h.addLayout(self._opts)
        v.addWidget(self.band)
        import shell_inside_old as OLD
        OLD.wear(self.band)                 # solo la banda: la vista prestada va con lo de su módulo
        self.strip = _Strip(space_color(self.ws))
        v.addWidget(self.strip)
        self.slot = QVBoxLayout()
        self.slot.setContentsMargins(0, 0, 0, 0)
        v.addLayout(self.slot, 1)

    def option(self, w: QWidget) -> QWidget:
        """Un ajuste del espacio en la banda (no herramientas: esas son del módulo)."""
        self._opts.addWidget(w)
        return w

    def set_text(self, title: str, meta: str = "") -> None:
        self.title.setText(title)
        self.meta.setText(meta)

    def attach(self, view: QWidget) -> None:
        if self.view is not None and self.view is not view:
            raise ValueError("la banda ya tiene una vista: suéltala antes con detach()")
        self.view = view
        self.slot.addWidget(view)
        view.show()

    def detach(self):
        view, self.view = self.view, None
        if view is None:
            return None
        self.slot.removeWidget(view)
        view.setParent(None)
        return view
