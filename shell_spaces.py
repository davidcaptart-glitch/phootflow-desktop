"""Espacios de trabajo en el Shell (diseño aprobado: «B · Selector arriba» + «C · Pantalla de espacios»).

- `badge(...)`: la insignia de un espacio (dos letras sobre su color) como QPixmap.
- `SpacesScreen`: pantalla con todos los espacios del catálogo por oficio, cada uno disponible, con candado (la
  licencia no lo da, con el motivo) o «Próximamente» (planificado o sin vista). Se abre con «Ver todos los
  espacios…» del selector o del menú Espacios. Fijar (📌) guarda el espacio en `pins` y sale primero en el selector.
- `fill_menu(menu, shell)`: el menú del selector de espacio: «Sin espacio», los fijados y los demás por oficio, y
  «Ver todos los espacios…».

El Shell decide si se entra (`Shell.switch`, la única puerta); aquí solo se pinta y se pide."""
from __future__ import annotations

import hashlib

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea,
                               QToolButton, QVBoxLayout, QWidget)

import brand_icons as BI
import theme as T

PHOTO_ENVS = {"events", "studio", "edits"}
GROUPS = ("Fotografía", "Diseño y producción")
THEME_FIXED = ("COLORS", "_SPARE")      # datos, no aspecto: iguales de noche y de día
# color de cada espacio (los que no están, salen de su id)
COLORS = {"tattoo": "#E0405A", "dtf": "#FF7A59", "brand": "#9B6BFF", "signage": "#2EC4D6", "engraving": "#C9A26B",
          "portrait": "#E8B04A", "product": "#4C8DF6", "real-estate": "#4CC38A", "celebration": "#F50D8A",
          "nightlife": "#B04CFF", "sports": "#12A36B", "food": "#F5A524", "jewelry": "#8FEFFF", "illustration": "#62B4FF"}
_SPARE = ("#E0405A", "#FF7A59", "#9B6BFF", "#2EC4D6", "#E8B04A", "#4C8DF6", "#4CC38A", "#F50D8A", "#B04CFF")


def qss() -> str:
    """Se lee al construir la pantalla: de día, títulos y nombres en oscuro."""
    return f"""
QWidget#spacesScreen {{ background: {T.CHROME}; }}
QLabel#spTitle {{ color: {T.lit()}; font-size: 24px; font-weight: 700; }}
QLabel#spSub {{ color: {T.ICON}; font-size: 13px; }}
QLabel#spGroup {{ color: {T.MUTED}; font-size: 10.5px; font-weight: 600; letter-spacing: 1px; }}
QLineEdit#spSearch {{ height: 40px; border-radius: 10px; border: 1px solid {T.EDGE}; background: {T.SURFACE_2};
    color: {T.lit()}; padding: 0 12px; font-size: 13px; }}
QFrame#spCard {{ background: {T.SURFACE}; border: 1px solid {T.LINE}; border-radius: 14px; }}
QFrame#spCard:hover {{ border-color: {T.EDGE_HOVER}; }}
QFrame#spCard[current="true"] {{ border: 1px solid {T.ACCENT}; }}
QLabel#spName {{ color: {T.lit()}; font-size: 14px; font-weight: 700; }}
QLabel#spName[dim="true"] {{ color: {T.MUTED}; }}
QLabel#spUses {{ color: {T.MUTED}; font-size: 11.5px; }}
QLabel#spState {{ font-size: 11.5px; color: {T.OK}; }}
QLabel#spState[st="lock"] {{ color: {T.MUTED}; }}
QLabel#spState[st="soon"] {{ color: #5A6278; }}
QToolButton#spPin {{ border: 0; background: transparent; color: #5A6278; font-size: 11.5px; }}
QToolButton#spPin:hover {{ color: {T.lit()}; }}
QToolButton#spPin:checked {{ color: {T.ACCENT}; }}
QPushButton#spOpen {{ height: 30px; padding: 0 12px; border: 0; border-radius: 8px; color: {T.WHITE}; font-weight: 600;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {T.ACCENT_FILL}, stop:1 {T.VIOLET}); }}
"""


def short_id(w) -> str:
    return w.id.split(":", 1)[-1]


def color(w) -> str:
    k = short_id(w)
    if k in BI.SPACE_ACCENT:
        return BI.SPACE_ACCENT[k]
    if k in BI.SPACE_GRADIENT:
        return BI.SPACE_GRADIENT[k][0]
    if k in COLORS:
        return COLORS[k]
    return _SPARE[int(hashlib.md5(k.encode()).hexdigest(), 16) % len(_SPARE)]


def nice_name(w) -> str:
    """«TATTOO STUDIO» → «Tattoo Studio» (las siglas, como DTF, se quedan)."""
    if not w.name.isupper():
        return w.name
    return " ".join(x if len(x) <= 3 else x.title() for x in w.name.split())


def initials(name: str) -> str:
    word = name.replace("STUDIO", "").replace("Studio", "").strip().split()
    word = word[0] if word else name
    return (word[:2] or "?").upper()


def group_of(w) -> str:
    return GROUPS[0] if set(w.requires) & PHOTO_ENVS else GROUPS[1]


@T.picture
def badge(w, size: int = 26, dim: bool = False, dpr: float = 2.0) -> QPixmap:
    """Logo del espacio (brand_icons, familia aprobada C: insignia con su módulo; gris si no se puede entrar). Un
    espacio sin logo todavía: dos letras blancas sobre su color."""
    if short_id(w) in BI.SPACE_GRADIENT:
        return BI.pixmap(short_id(w), size, muted=dim, dpr=dpr)
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    if dim:
        p.setOpacity(0.45)
    c = QColor(color(w))
    g = QLinearGradient(0, 0, size, size)
    g.setColorAt(0, c)
    c2 = QColor(c)
    c2.setAlpha(150)
    g.setColorAt(1, c2)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, size, size), size * 0.28, size * 0.28)
    p.fillPath(path, g)
    f = QFont()
    f.setPixelSize(max(7, int(size * 0.38)))
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor("#FFFFFF"))
    p.drawText(QRectF(0, 0, size, size), Qt.AlignCenter, initials(w.name))
    p.end()
    return pm


def env_names(w) -> str:
    """En qué entornos se puede añadir (D-535): «Style o 3D Design»; "" = en ninguno todavía."""
    import derechos as D
    import video_shell as VS
    ns = [e["nombre"] for e in VS.environments(D.ENTORNOS_APP).values() if short_id(w) in e["espacios"]]
    return " o ".join(ns)


def included(w, code: str) -> bool:
    """Portrait viene con Photography (como hasta ahora): no hay que añadirlo."""
    return short_id(w) == "portrait" and code == "PF-PHO"


def of_env(ent, code: str, pins: list[str]) -> tuple[list, list]:
    """(los que tienes en ese entorno, los que puedes añadir): filas de `entries`. Los que aún no existen, fuera."""
    import derechos as D
    import video_shell as VS
    ids = (VS.environments(D.ENTORNOS_APP).get(code) or {}).get("espacios", ())
    rows = sorted((r for r in entries(ent) if short_id(r[0]) in ids and r[1] != "soon"), key=lambda r: ids.index(short_id(r[0])))
    mine = [r for r in rows if r[1] == "ok" and (r[0].id in pins or included(r[0], code))]
    return mine, [r for r in rows if r not in mine]


def entries(ent) -> list[tuple]:
    """(workspace, estado, motivo) de todo el catálogo: estado ok / lock / soon."""
    import workspaces.registry as R
    out = []
    for w in R.catalog():
        st = R.state(w)
        if not st.get("functional"):
            out.append((w, "soon", "Próximamente"))
            continue
        acc = R.access(w, ent)
        out.append((w, "ok" if acc.ok else "lock", "" if acc.ok else acc.message))
    return out


def _uses(w) -> QWidget:
    box = QWidget()
    h = QHBoxLayout(box)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(5)
    lbl = QLabel("Usa" if any(m in BI.MODULES for m in w.requires) else "")      # los que no necesitan ninguno (Joyería), sin la palabra suelta
    lbl.setObjectName("spUses")
    h.addWidget(lbl)
    for m in w.requires:
        if m in BI.MODULES:
            i = QLabel()
            i.setPixmap(BI.pixmap(m, 16))
            i.setToolTip(m.title())
            h.addWidget(i)
    h.addStretch(1)
    return box


class _Card(QFrame):
    def __init__(self, screen: "SpacesScreen", w, st: str, why: str, pinned: bool, current: bool):
        super().__init__()
        self.setObjectName("spCard")
        self.setProperty("current", current)
        self.w, self.st = w, st
        self.setFixedSize(256, 150)
        self.setCursor(Qt.PointingHandCursor if st != "soon" else Qt.ArrowCursor)
        self.setToolTip(w.tip if st == "ok" else why)
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 12, 12, 12)
        v.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(10)
        b = QLabel()
        b.setPixmap(badge(w, 38, dim=st != "ok"))
        top.addWidget(b)
        name = QLabel(nice_name(w))
        name.setObjectName("spName")
        name.setProperty("dim", st != "ok")
        name.setWordWrap(True)
        top.addWidget(name, 1)
        self.pin = QToolButton()
        self.pin.setObjectName("spPin")
        self.pin.setCheckable(True)
        self.pin.setChecked(pinned)
        self.pin.setText("Añadido" if pinned else "Añadir")
        self.pin.toggled.connect(lambda on: self.pin.setText("Añadido" if on else "Añadir"))
        self.pin.setToolTip("Añadirlo a tus espacios: sale en tu entorno y el primero en el selector. Otra vez, lo quita de ahí; tus trabajos no se tocan")
        self.pin.setVisible(st == "ok" or pinned)              # sin licencia no se puede añadir: lo dice abajo
        self.pin.toggled.connect(lambda on: screen.set_pinned(w.id, on))
        top.addWidget(self.pin, 0, Qt.AlignTop)
        v.addLayout(top)
        v.addWidget(_uses(w))
        where = env_names(w)
        if where:
            lb = QLabel("En " + where)
            lb.setObjectName("spUses")
            v.addWidget(lb)
        v.addStretch(1)
        foot = QHBoxLayout()
        state = QLabel({"ok": "Disponible", "lock": "🔒 Se paga aparte",
                        "soon": "Próximamente"}[st])
        state.setObjectName("spState")
        state.setProperty("st", st)
        foot.addWidget(state, 1)
        if st == "ok":
            go = QPushButton("Abrir")
            go.setObjectName("spOpen")
            go.setCursor(Qt.PointingHandCursor)
            go.clicked.connect(lambda: screen.chosen.emit(w.id))
            foot.addWidget(go)
        v.addLayout(foot)
        self._screen = screen

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.st != "soon":
            self._screen.chosen.emit(self.w.id)  # con candado, el Shell dice por qué no
        super().mouseReleaseEvent(e)


class SpacesScreen(QWidget):
    """Todos los espacios. Señal `chosen(id)` («ws:tattoo»); `pins` = lista de ids fijados."""

    chosen = Signal(str)
    pins_changed = Signal(list)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("spacesScreen")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(qss())
        self.pins: list[str] = []
        self.current = ""
        self._ent = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(30, 22, 30, 10)
        outer.setSpacing(14)
        head = QHBoxLayout()
        tv = QVBoxLayout()
        t = QLabel("Espacios de trabajo")
        t.setObjectName("spTitle")
        s = QLabel("Cada espacio prepara los módulos para un oficio. No vienen con el entorno: se añaden uno a uno y se pagan "
                   "aparte; PhootFlow Completo los trae todos.")
        s.setObjectName("spSub")
        s.setWordWrap(True)
        tv.addWidget(t)
        tv.addWidget(s)
        head.addLayout(tv, 1)
        self.search = QLineEdit()
        self.search.setObjectName("spSearch")
        self.search.setPlaceholderText("Buscar un espacio…")
        self.search.setFixedWidth(360)
        self.search.textChanged.connect(lambda _: self.rebuild())
        head.addWidget(self.search, 0, Qt.AlignBottom)
        outer.addLayout(head)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; }")
        outer.addWidget(self.scroll, 1)
        self.cards: dict[str, _Card] = {}
        import shell_inside_old as OLD
        OLD.wear(self, "inicio")

    def show_for(self, ent, pins: list[str], current: str = "") -> None:
        self._ent, self.pins, self.current = ent, list(pins), current
        self.rebuild()

    def set_pinned(self, wid: str, on: bool) -> None:
        if on and wid not in self.pins:
            self.pins.append(wid)
        elif not on and wid in self.pins:
            self.pins.remove(wid)
        self.pins_changed.emit(list(self.pins))

    def rebuild(self) -> None:
        q = self.search.text().strip().lower()
        body = QWidget()
        body.setObjectName("spacesScreen")
        v = QVBoxLayout(body)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        self.cards = {}
        rows = entries(self._ent)
        order = {"ok": 0, "lock": 1, "soon": 2}
        for g in GROUPS:
            mine = [r for r in rows if group_of(r[0]) == g and (not q or q in r[0].name.lower()
                    or any(q in k.lower() for k in (r[0].keywords or ())))]
            if not mine:
                continue
            mine.sort(key=lambda r: (order[r[1]], r[0].name))
            lbl = QLabel(g.upper())
            lbl.setObjectName("spGroup")
            v.addWidget(lbl)
            grid = QGridLayout()
            grid.setHorizontalSpacing(14)
            grid.setVerticalSpacing(14)
            cols = max(1, (self.width() - 60) // 270) if self.width() > 300 else 4
            for i, (w, st, why) in enumerate(mine):
                c = _Card(self, w, st, why, w.id in self.pins, w.id == self.current)
                self.cards[w.id] = c
                grid.addWidget(c, i // cols, i % cols)
            grid.setColumnStretch(cols, 1)
            v.addLayout(grid)
            v.addSpacing(8)
        v.addStretch(1)
        self.scroll.setWidget(body)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self._ent is not None and e.oldSize().width() // 270 != e.size().width() // 270:
            self.rebuild()


def fill_menu(menu, ent, pins: list[str], current: str, choose, none, show_all) -> None:
    """Menú del selector de espacio (aprobado B): «Sin espacio», fijados, por oficio y «Ver todos los espacios…».
    `choose(id)`, `none()` y `show_all()` los pone el Shell."""
    from PySide6.QtGui import QIcon
    menu.clear()
    menu.setToolTipsVisible(True)
    a = menu.addAction("Sin espacio · solo los módulos", none)
    a.setCheckable(True)
    a.setChecked(not current)
    rows = [r for r in entries(ent) if r[1] != "soon"]
    by_id = {r[0].id: r for r in rows}

    def add(r):
        w, st, why = r
        act = menu.addAction(QIcon(badge(w, 18, dim=st != "ok")), nice_name(w),
                             lambda wid=w.id: choose(wid))
        act.setCheckable(True)
        act.setChecked(w.id == current)
        act.setToolTip(w.tip if st == "ok" else why)
    fixed = [by_id[p] for p in pins if p in by_id]
    if fixed:
        menu.addSection("Tus espacios")
        for r in fixed:
            add(r)
    for g in GROUPS:
        mine = sorted((r for r in rows if group_of(r[0]) == g and r[0].id not in pins), key=lambda r: r[0].name)
        if mine:
            menu.addSection(g)
            for r in mine:
                add(r)
    menu.addSeparator()
    menu.addAction("Ver todos los espacios…", show_all)
