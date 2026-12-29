"""LIBRARY en el marco nuevo (D-493, trozo 12; dibujo `final/library.png`, inventario en docs/marco_c.md).

No es un módulo sino la pantalla `shell.library_screen`: las tareas de abajo cambian de página (Entidades, Explorar, Por decidir, Modelos 3D), y Buscar,
Filtros y el archivo elegido van en el panel de la derecha. Las rejillas pasan a fichas grandes (`Cards`). Todo se presta y al apagar vuelve."""
from __future__ import annotations

import os

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QFrame, QLabel, QMenu, QPushButton, QScrollArea, QStyle, QStyledItemDelegate, QVBoxLayout, QWidget

import brand_icons as BI
import shell_bars as SB
import shell_buttons as B
import shell_frame_tasks as FT
import theme as T

tr = FT.tr
VIEWS = ("entities", "explore", "pending", "models")
PAGES = {"file": "Archivo elegido", "search": "Buscar", "filters": "Filtros"}
CARD, BAND, GAP, CUT = 330, 62, 14, 16
THUMB_PX, KEEP = 420, 300                                # más nítidas y, a cambio, menos en memoria (≈ 100 MB, como siempre)


class Cards(QStyledItemDelegate):
    """La ficha: la imagen, y debajo el logo de su módulo, el nombre y qué es (con la nube en marcha, dónde está)."""

    def __init__(self, deck, grid):
        super().__init__(grid)
        self.deck, self.grid = deck, grid

    def sizeHint(self, _option, _index):
        return self.grid.gridSize()

    def paint(self, p: QPainter, option, index) -> None:
        aid = index.data(Qt.UserRole)
        mod, kind = self.deck.about(aid)
        r = QRectF(option.rect).adjusted(3, 3, -GAP + 3, -GAP + 3)
        path = QPainterPath()
        path.addPolygon(QPolygonF([r.topLeft(), r.topRight(), QPointF(r.right(), r.bottom() - CUT), QPointF(r.right() - CUT, r.bottom()), r.bottomLeft()]))
        path.closeSubpath()
        p.save()
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        p.fillPath(path, QColor(T.SURFACE))
        pic = QRectF(r.x(), r.y(), r.width(), r.height() - BAND)
        pm = self.deck.view.thumbs.get(aid)
        if pm is not None and not pm.isNull():
            z = pm.deviceIndependentSize()
            whole = mod in ("graphics", "vector", "flow")                 # un diseño se ve entero; una foto llena la ficha
            if whole:
                p.fillRect(pic, QColor(T.SURFACE_2))
                k = min((pic.width() - 20) / z.width(), (pic.height() - 20) / z.height())
                c = pic.center()
                pic = QRectF(c.x() - z.width() * k / 2, c.y() - z.height() * k / 2, z.width() * k, z.height() * k)
            k = max(pic.width() / z.width(), pic.height() / z.height())
            w, h = pic.width() / k, pic.height() / k
            f = pm.devicePixelRatio()
            p.drawPixmap(pic, pm, QRectF((z.width() - w) / 2 * f, (z.height() - h) / 2 * f, w * f, h * f))
        else:
            p.fillRect(pic, QColor(T.SURFACE_2))
            ic = index.data(Qt.DecorationRole)
            if ic is not None:
                q = pic.center().toPoint()
                ic.paint(p, QRect(q.x() - 24, q.y() - 24, 48, 48))
        x, y = r.x() + 12, r.bottom() - BAND
        if mod:
            logo = BI.pixmap(mod, 28, env=self.deck.fc.shade(mod)) if mod in SB.NAMES else BI.pixmap(mod, 28)
            p.drawPixmap(QPointF(x, y + (BAND - 28) / 2), logo)
            x += 40
        room = int(r.right() - x - CUT)
        p.setFont(T.ui_font(T.UI_TEXT, 15, 600))
        p.setPen(QColor(T.TEXT_STRONG))
        p.drawText(QRectF(x, y + 9, room, 22), Qt.AlignVCenter, p.fontMetrics().elidedText(index.data(Qt.DisplayRole) or "", Qt.ElideRight, room))
        state = self.deck.state(aid)
        p.setFont(T.ui_font(T.UI_TEXT, 13, 400))
        p.setPen(QColor(state[1] if state else T.TEXT_SOFT))
        text = state[0] if state else " · ".join(t for t in (SB.NAMES.get(mod, ""), kind) if t)
        p.drawText(QRectF(x, y + 31, room, 20), Qt.AlignVCenter, p.fontMetrics().elidedText(text, Qt.ElideRight, room))
        on = bool(option.state & QStyle.State_Selected)
        if on or option.state & QStyle.State_MouseOver:
            p.setPen(QPen(QColor(T.TEXT_STRONG if on else T.EDGE_HOVER), 3 if on else 1.5))
            p.drawPath(path)
        p.restore()


class LibraryDeck(FT.Deck):
    env = "library"
    icons = {"entities": "entidades", "explore": "explorar", "pending": "por_decidir", "models": "modelo_3d", "search": "buscar", "filters": "filtros",
             "add": "anadir", "more": "mas"}
    overflow = ("models", "add", "pending", "filters")
    ready = False
    specs = (("entities", "Entidades", "Clientes, clubes, marcas, sesiones y proyectos, con todo lo suyo", (), None),
             ("explore", "Explorar", "Todos tus archivos", (), None),
             ("pending", "Por decidir", "Lo que PhootFlow cree que es de alguien y espera tu sí", ("888",), None),
             ("models", "Modelos 3D", "Los modelos de tus carpetas, de FORMS y de SCULPT", (), None), None,
             ("search", "Buscar", "Por nombre, por lo que sale o por de quién es", ("Retrato en",), None),
             ("filters", "Filtros", "Tipo, orden, publicables, elegidas por el cliente y dónde está", ("Ninguno",), None), None,
             ("add", "Añadir", "Una carpeta, archivos sueltos o un objeto escaneado", (), None), ("more", "Más", "Lo demás de Library", (), None))

    # ------------------------------------------------------------ montar
    def build(self) -> None:
        v = self.view
        self._menu, self._menu_of, self.known, self.dressed = None, "", {}, []
        self.add_tasks([t and (t[0], tr(t[1]), tr(t[2]), t[3], None) for t in self.specs])
        self._undo.append(lambda: v.go(v.page))                           # lo último: la página, como siempre
        low = v.center.minimumSize()
        v.center.setMinimumSize(300, 240)                                 # la página del conflicto, más grande, agrandaba la ventana en un portátil
        self._undo.append(lambda: v.center.setMinimumSize(low))
        self._left()
        self._explore()
        self._pages()
        for name in ("go", "_refreshed", "_show_results", "refresh_stats", "pick_asset"):
            fn = getattr(v, name)

            def wrap(*a, _fn=fn, _n=name, **k):
                if _n in ("go", "_refreshed"):
                    self.known.clear()
                out = _fn(*a, **k)
                if _n == "pick_asset":
                    self.picked()
                elif _n == "go" and v.page != "explore" and self.at in ("search", "filters"):
                    self.open("file") if self.pinned() else self.close()      # solo valen para Explorar
                self.soon.start()
                return out
            self.put(v, name, wrap)
        self.put(v, "thumb_cache", KEEP)
        self.put(v.loader, "px", THUMB_PX)
        self.put(v.loader, "docs", True)
        self._forget_thumbs()
        self._undo.append(self._forget_thumbs)
        for g in list(v.grids):
            self.dress(g)
        self._undo.append(self._undress)
        import shell_inside_old as OLD
        OLD.wear(v)                                                       # el árbol, el tablero, la ficha y los avisos, con la letra de ahora
        self._undo.insert(0, lambda: OLD.take_off(v))
        self.ready = True
        if v.panel.aid or self.pinned():
            self.open("file")

    def _forget_thumbs(self) -> None:
        self.view.thumbs.clear()
        self.view.loader.done.clear()

    def _left(self) -> None:
        """La columna de la izquierda queda en el árbol de entidades y su buscador, y solo en Entidades."""
        v = self.view
        self.nav = v.left_v.parentWidget()
        self.hide_for_now(self.nav)
        where = getattr(getattr(v, "cloud", None), "where", None)
        for i in range(v.left_v.count()):
            w = v.left_v.itemAt(i).widget()
            if w is not None and w not in (v.tree, v.stats, where):
                self.hide_for_now(w)
                self.put(w, "setVisible", lambda _on: None)
        m, style = v.left_v.contentsMargins(), self.nav.styleSheet()
        v.left_v.setContentsMargins(0, 0, 12, 0)
        self.nav.setStyleSheet("QFrame#sidebar { background: transparent; border: 0; }")
        self._undo.append(lambda: (v.left_v.setContentsMargins(m), self.nav.setStyleSheet(style)))

    def _explore(self) -> None:
        """Las páginas, sin su título ni su buscador: el título es la tarea encendida, y lo demás va en el panel."""
        v = self.view
        ev = v.explore_v
        for page in (ev.parentWidget(), v.plist.parentWidget(), v.models_page):
            lay = page.layout()
            m = lay.contentsMargins()
            lay.setContentsMargins(4, 0, 4, 0)
            self._undo.append(lambda lay=lay, m=m: lay.setContentsMargins(m))
            for w in page.findChildren(QLabel):
                if w.objectName() == "h1":
                    self.hide_for_now(w)
        for i in range(ev.count()):
            w = ev.itemAt(i).widget()
            if isinstance(w, QLabel) and w.objectName() == "muted":       # «Busca por texto, tipo y relaciones…»: pasa a Buscar
                self.said = w
                self.hide_for_now(w)
                break
        for b in ev.parentWidget().findChildren(QPushButton):
            if b.menu() is not None and b.text() == "Añadir":
                self.adds = b.menu()
                self.hide_for_now(b)
            elif b.text() == "＋ Entidad":
                self.hide_for_now(b)
        self.of = next(w for w in ev.parentWidget().findChildren(QLabel) if w.text() == "De:")
        self.hide_for_now(self.of)

    def _page(self, key: str):
        sc = self.pages[key] = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 7, 0)
        lay.setSpacing(8)
        sc.setWidget(w)
        return lay

    def _pages(self) -> None:
        v, self.pages = self.view, {}
        # el archivo elegido
        p = v.panel
        page = self.pages["file"] = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        self.none = QLabel(tr("Elige un archivo para ver de quién es, dónde se usa y quién lo ve."))
        self.none.setObjectName("mcSoft")
        self.none.setWordWrap(True)
        lay.addWidget(self.none)
        self.take(p)
        lay.addWidget(p, 1)
        p.setMinimumWidth(0)
        p.setMaximumWidth(16777215)
        m = p.v.contentsMargins()
        p.v.setContentsMargins(0, 0, 7, 0)
        self._undo.append(lambda: (p.setFixedWidth(p.WIDTH), p.v.setContentsMargins(m), p.b_open.setStyleSheet("")))
        p.show()
        self.hide_for_now(p.v.itemAt(0).widget())                         # «ARCHIVO ELEGIDO» y su nombre: en la cabecera
        self.hide_for_now(p.title)
        # buscar
        lay = self._page("search")
        self.take(v.q)
        lay.addWidget(v.q)
        b = QPushButton(tr("＋ Entidad: solo lo de…"))
        b.clicked.connect(v.add_related)
        lay.addWidget(b)
        self.note = QLabel(self.said.text())
        self.note.setObjectName("mcSoft")
        self.note.setWordWrap(True)
        lay.addWidget(self.note)
        lay.addStretch(1)
        # filtros
        lay = self._page("filters")
        for text, w in (("Tipo", v.kind), ("Orden", v.sort)):
            lay.addWidget(QLabel(tr(text)))
            self.take(w)
            lay.addWidget(w)
        for w in (v.publ, v.client_sel, v.sugg):
            self.take(w)
            lay.addWidget(w)
        self.clear = QPushButton(tr("Quitar los filtros"))
        self.clear.clicked.connect(self.no_filters)
        lay.addWidget(self.clear)
        cloud = getattr(v, "cloud", None)
        if cloud is not None:
            self.take(cloud.where)
            lay.addWidget(cloud.where)
        lay.addStretch(1)
        for w in self.pages.values():
            self.panel.box.addWidget(w, 1)
            w.hide()
        self._undo.append(lambda: [(w.hide(), w.setParent(None), w.deleteLater()) for w in self.pages.values()])

    # ------------------------------------------------------------ las fichas
    def dress(self, g) -> None:
        """Una rejilla (también las que Library hace al abrir una entidad) pasa a fichas grandes."""
        old = (g, g.itemDelegate(), g.gridSize(), g.uniformItemSizes(), g.hasMouseTracking())
        self.dressed.append(old)
        g.mc_cards = Cards(self, g)
        g.setItemDelegate(g.mc_cards)
        g.setMouseTracking(True)
        g.installEventFilter(self)
        self._measure(g)

    def _measure(self, g) -> None:
        room = max(200, g.width() - g.verticalScrollBar().sizeHint().width() - 6)
        n = max(1, round(room / CARD))
        w = room // n
        z = QSize(w, int((w - GAP) * .59) + BAND + GAP)
        if g.gridSize() != z:
            g.setGridSize(z)
            g.setUniformItemSizes(False)                                  # olvida la medida guardada
            g.setUniformItemSizes(True)
            g._kick.start()

    def _undress(self) -> None:
        import library_ui as LU
        for g, d, z, uni, track in self.dressed:
            if LU._alive(g):
                g.removeEventFilter(self)
                g.setItemDelegate(d)
                g.setGridSize(z)
                g.setUniformItemSizes(not uni)
                g.setUniformItemSizes(uni)
                g.setMouseTracking(track)
        self.dressed = []

    def about(self, aid: str) -> tuple:
        """(módulo, qué es) de un archivo; se pregunta una vez, y solo de lo que se ve."""
        got = self.known.get(aid)
        if got is None:
            a = self.view.cat.asset(aid)
            got = self.known[aid] = (self.view.module_for(a) or "", self.view.cat.schema.asset_label(a["type"])) if a else ("", "")
        return got

    def state(self, aid: str) -> tuple | None:
        cloud = getattr(self.view, "cloud", None)
        fs = cloud.status_of(aid) if cloud is not None else None
        if fs is None:
            return None
        import library_cloud_ui as CU
        return CU.LC.word(fs), CU.TONE[CU.LC.TONE[fs.state]]

    # ------------------------------------------------------------ valores
    def filters(self) -> int:
        v = self.view
        cloud = getattr(v, "cloud", None)
        return (sum(w.isChecked() for w in (v.publ, v.client_sel, v.sugg)) + bool(v.kind.currentData()) + bool(v.related) +
                (cloud is not None and cloud.on and cloud.filter != "all"))

    def no_filters(self) -> None:
        v = self.view
        for w in (v.publ, v.client_sel, v.sugg):
            w.setChecked(False)
        v.kind.setCurrentIndex(0)
        v.related.clear()
        v._fill_related()
        cloud = getattr(v, "cloud", None)
        if cloud is not None and cloud.on:
            cloud.set_filter("all")
        v.refresh_results()
        self.sync()

    def value(self, key: str) -> str:
        v = self.view
        if key == "pending":
            n = len(v.cat.pending()) if not v._closed else 0
            return str(n) if n else ""
        if key == "search":
            return v.q.text().strip()[:12]
        if key == "filters":
            n = self.filters()
            return str(n) if n else tr("Ninguno")
        return ""

    def short(self, key: str, value: str) -> str:
        """Junto al dibujo, cuántos; lo que buscas, en la ayuda."""
        return "" if key == "search" or key == "filters" and not value.isdigit() else value

    def is_on(self, key: str) -> bool:
        if key in ("add", "more"):
            return self._menu_of == key
        return key == self.view.page or key == self.at

    # ------------------------------------------------------------ pulsar
    def press(self, key: str) -> None:
        v = self.view
        if key in VIEWS:
            v.go(key)
        elif key in ("search", "filters"):
            if self.at == key:
                self.open("file") if self.pinned() else self.close()
            else:
                if v.page != "explore":
                    v.go("explore")
                self.open(key)
                if key == "search":
                    v.q.setFocus()
                    v.q.selectAll()
        elif key == "add":
            self._pop(self.adds, "add")
        elif key == "more":
            m = QMenu(self.bt["more"])
            self.fill_more(m)
            self._pop(m, "more")
        self.sync()

    def _pop(self, m: QMenu, key: str) -> None:
        b = self.bt[key] if key not in self.hidden else self.bt["more"]
        self._menu_of = key
        b.set_on(True)
        z, side = m.sizeHint(), self.pen_side()
        m.exec(b.mapToGlobal(QPoint(b.width() + 8, 0) if side == "left" else QPoint(-z.width() - 8, 0) if side else QPoint(0, -z.height() - 12)))
        self._menu_of = ""
        self.soon.start()

    def picked(self) -> None:
        """Se ha elegido un archivo: su ficha, a la derecha."""
        if self.view.panel.aid:
            self.open("file")

    def open(self, key: str) -> None:
        if key not in self.pages:
            return
        for k, w in self.pages.items():
            w.setVisible(k == key)
        super().open(key)

    PIN = True

    def title(self, key: str) -> str:
        if key == "file" and self.view.panel.aid:
            t = self.panel.title
            t.ensurePolished()
            t.setToolTip(self.view.panel.title.text())
            return t.fontMetrics().elidedText(os.path.splitext(self.view.panel.title.text())[0], Qt.ElideRight, 196)
        return tr(PAGES[key])

    def has_panel(self) -> bool:
        return self.at != "file" or bool(self.view.panel.aid) or self.view.width() >= 800      # en un hueco estrecho, vacío, solo taparía fichas

    def width_of(self, key: str) -> int:
        return 360 if self.fc.mode == "touch" else 320

    def need_h(self, w: int) -> int:
        if self.at == "file" and not self.view.panel.aid:
            return self.none.heightForWidth(w - 24) + self.panel.head.sizeHint().height() + 40
        body = self.view.panel.widget() if self.at == "file" else self.pages[self.at].widget()
        lay = body.layout()
        lay.invalidate()
        lay.activate()
        h = lay.totalHeightForWidth(w - 31) if lay.hasHeightForWidth() else lay.sizeHint().height()
        return h + self.panel.head.sizeHint().height() + 40

    # ------------------------------------------------------------ colocar
    def showing(self) -> bool:
        if self.tucked or not self.view.isVisible():
            return False
        s = self.fc.shell
        return self.alone() or self.view.window() is not s or s.panes.host.active_env() == "library"

    def place(self) -> None:
        if self.ready:
            super().place()

    def lay_extra(self, d: dict, show: bool, m: list) -> None:
        r = d["r"]
        if not show:
            return
        if not self.pen_side():
            m[0] = max(m[0], d["left"] - r.left())
        m[1], m[3] = d["top"] - r.top(), max(0, r.bottom() + 1 - d["floor"] + 6)

    # ------------------------------------------------------------ poner al día
    def sync(self) -> None:
        if self.ready and self.fc.on and not self.solo:
            v = self.view
            QWidget.setVisible(self.nav, v.page == "entities")
            self.of.setVisible(bool(v.related))
            self.clear.setVisible(bool(self.filters()))
            v.panel.setVisible(bool(v.panel.aid))
            self.none.setVisible(not v.panel.aid)
            if self.at == "file":
                self.panel.title.setText(self.title("file"))
            mod = self.about(v.panel.aid)[0] if v.panel.aid else ""
            c = self.fc.color(mod) if mod else T.TEXT_STRONG
            v.panel.b_open.setStyleSheet(f"QPushButton {{ background: {c}; border-color: {c}; color: {B.on_fill(c)}; font-weight: 600; }}"
                                         f"QPushButton:disabled {{ background: {T.SURFACE_3}; border-color: {T.SURFACE_3}; color: {T.MUTED}; }}")
        super().sync()

    def paint(self, tone: str) -> None:
        self.panel.setStyleSheet(self.panel.styleSheet() + f"""
QWidget#mcPanel QScrollArea#sidebar {{ background: transparent; border: 0; }}
QWidget#mcPanel QLabel#mcSoft {{ color: {T.TEXT_SOFT}; font-size: 13px; }}
QWidget#mcPanel QLabel#cardTitle {{ {T.ui_css(T.UI_TITLE)} font-size: 13px; font-weight: 600; letter-spacing: 0; color: {T.TEXT_SOFT}; }}
QWidget#mcPanel QPushButton {{ padding: 0 7px; }}
QWidget#mcPanel QPushButton#flat {{ background: transparent; border-color: transparent; }}
QWidget#mcPanel QPushButton#primary {{ background: {tone}; border-color: {tone}; color: {B.on_fill(tone)}; font-weight: 600; }}
""")

    def drop(self) -> None:
        self.ready = False
        super().drop()

    # ------------------------------------------------------------ Más
    def fill_more(self, m: QMenu) -> None:
        v = self.view
        words = {t[0]: t[1] for t in self.specs if t}
        for k in [t[0] for t in self.specs if t and t[0] in self.hidden]:
            if k == "add":
                sub = m.addMenu(tr("Añadir"))
                sub.addActions(self.adds.actions())
                continue
            a = m.addAction(tr(words[k]), lambda k=k: self.press(k))
            a.setCheckable(True)
            a.setChecked(self.is_on(k))
        if self.hidden:
            m.addSeparator()
        m.addAction(tr("Nueva entidad…"), v.new_entity)
        m.addAction(tr("Archivo elegido"), lambda: self.open("file"))
        cloud = getattr(v, "cloud", None)
        if cloud is not None and cloud.on:
            m.addAction(tr("Liberar espacio…"), cloud.open_free)
        import settings_link as SL
        m.addAction(tr("Enlaces compartidos"), SL.open_links)
        m.addSeparator()
        m.addAction(tr("Volver a leer"), v.reload_workspaces)

    def eventFilter(self, obj, e):
        if e.type() == QEvent.Resize and hasattr(obj, "mc_cards"):
            QTimer.singleShot(0, self, lambda: self._remeasure(obj))
        return False

    def _remeasure(self, g) -> None:
        import library_ui as LU
        if self.ready and LU._alive(g):
            self._measure(g)
