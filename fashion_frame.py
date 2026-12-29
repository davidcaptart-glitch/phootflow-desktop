"""FASHION en el marco nuevo (D-493, trozo 13; dibujo `final/fashion.png`, inventario en docs/marco_c.md).

Reparte lo que ya hay en `FashionView` y `fashion_layout`, sin cambiar esos archivos. Arriba, el selector Prenda · Estampado · Producción (D-505);
abajo, las tareas; a la derecha, el panel de la tarea. La prenda llega hasta los bordes y queda centrada en el hueco libre; el patrón, a su derecha.
Unas pocas piezas (la talla, el material, los colores, la técnica) salen en dos páginas: van a la que esté abierta. Todo se presta y al apagar vuelve."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt, QTimer
from PySide6.QtWidgets import QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMenu, QPushButton, QScrollArea, QVBoxLayout, QWidget

import fashion_design as DZ
import fashion_garments as FG
import fashion_gl as FGL
import fashion_layout as FL
import fashion_materials as MA
import fashion_sim as FS
import fashion_start as FST
import shell_buttons as B
import shell_frame_tasks as FT
import theme as T
from render3d.camera import Camera
from shell_frame import Group

tr = FT.tr
A = "fashion."
PAGES = {"model": "Modelo", "fabric": "Tela", "color": "Color", "size": "Talla", "drape": "Caída", "image": "Imagen", "text": "Texto", "tech": "Técnica",
         "layers": "Capas", "measures": "Medidas", "view": "Ver", "refs": "Referencias"}
# los grupos de la distribución de siempre: los piden el menú Ventana y la propia vista
GROUP = {"garment": "model", "pattern": "measures", "fabric": "fabric", "print": "image", "sizes": "size", "production": "dtf"}
ACTIONS = {"jersey": "art.jersey", "sheet": "file.techpack", "dtf": "file.send_dtf", "photo": "file.save_image"}
MODES = (("2d", "Patrón"), ("split", "Dividida"), ("3d", "3D"))
HOLE_W = .85                                             # con el hueco más estrecho que esto, la prenda se encoge para caber de ancho


class Hole:
    """La cámara del visor, puesta en el hueco que dejan los grupos. La de verdad no cambia: con ella se guardan las imágenes."""

    def __init__(self, cam, deck):
        self.cam, self.deck = cam, deck

    def __getattr__(self, name):
        return getattr(self.cam, name)

    def matrices(self, aspect: float):
        a, t, b, c = self.deck.pad3
        w, h = 1 - a - b, 1 - t - c
        proj, look = self.cam.matrices(aspect * w / h)
        k = min(1.0, aspect * w / h / HOLE_W)
        s = np.eye(4)
        s[0, 0], s[1, 1], s[0, 3], s[1, 3] = w * k, h * k, a - b, c - t
        return s @ proj, look


def _go(aid: str) -> None:
    from actions import bind as AB
    AB.run(A + aid)


class FashionDeck(FT.Deck):
    env = "fashion"
    parts = (("garment", "Prenda", ("model", "fabric", "color", "size", "drape")),
             ("print", "Estampado", ("select", "image", "text", "jersey", "shapes", "tech", "layers")),
             ("make", "Producción", ("measures", "sheet", "dtf", "photo", "collections", "mobile")))
    icons = {"model": "camiseta", "fabric": "tela", "color": "color", "size": "talla", "drape": "caida", "select": "elegir_2d", "image": "imagen", "text": "texto",
             "jersey": "dorsal", "shapes": "formas", "tech": "estampar", "layers": "capas", "measures": "cinta_metrica", "sheet": "ficha", "dtf": "dtf",
             "photo": "camara", "collections": "colecciones", "mobile": "movil", "view": "ver_modos", "more": "mas"}
    overflow = ("mobile", "drape", "tech", "photo", "jersey", "size", "select", "sheet", "view")
    whole = tr("La prenda entera")
    ready = False
    specs = (("model", "Modelo", "Las prendas de este proyecto y el catálogo", ("Camiseta",), None),
             ("fabric", "Tela", "El material, el lavado, el forro y la etiqueta", ("Algodón",), None),
             ("color", "Color", "El color del tejido y las combinaciones", ("Antracita",), None),
             ("size", "Talla", "La talla y sus medidas", ("XXL",), None), None,
             ("drape", "Caída", "La postura y las arrugas", ("Colgada",), None), None,
             ("select", "Elegir", "Toca una pieza o un diseño para moverlo", (), None), None,
             ("image", "Imagen", "Una foto, un logo o un diseño de otro módulo", (), None),
             ("text", "Texto", "Un texto sobre la pieza", (), None),
             ("jersey", "Dorsal", "El nombre y el número de la espalda", ("888",), None),
             ("shapes", "Formas", "Formas, rayas, texturas y ribetes", (), None), None,
             ("tech", "Técnica", "Cómo se estampa: DTF, serigrafía o bordado", ("Serigrafía",), None),
             ("layers", "Capas", "Todo lo que se estampa, su sitio y su tamaño", ("88",), None), None,
             ("measures", "Medidas", "Las piezas y las costuras", ("cm",), None),
             ("sheet", "Ficha", "La ficha técnica en PDF para el taller", (), None),
             ("dtf", "DTF", "Las zonas con diseño, a tamaño real, a un trabajo de DTF", ("88 zonas",), None), None,
             ("photo", "Foto", "La vista en grande o fotos de producto", (), None),
             ("collections", "Colecciones", "Las prendas juntas, para compararlas y sacar la hoja", ("88",), None),
             ("mobile", "Móvil", "Llevar la prenda al móvil y traer lo que cambies allí", (), None), None,
             ("view", "Ver", "Patrón, dividida o 3D, el lado que se ve, el fondo y la luz", ("Dividida",), None),
             ("more", "Más", "Lo demás de Fashion", (), None))

    # ------------------------------------------------------------ montar
    def build(self) -> None:
        v = self.view
        self.start, self._starting, self._was_at, self.coll_tone = None, False, "", T.ACCENT
        self._menu, self._menu_of, self.shapes, self._hole, self._moved, self.pad3 = None, "", False, None, False, (0, 0, 0, 0)
        self.add_tasks([t and (t[0], tr(t[1]), tr(t[2]), t[3], None) for t in self.specs])
        if getattr(v, "fold_panels", None) is None:                        # Fashion no tenía lista de paneles: Tab los esconde por ella
            v.fold_panels = [self]
            self._undo.append(lambda: delattr(v, "fold_panels"))
        was = (v.fa_group, not v.fa_left.isHidden())
        self._undo.append(lambda: (FL.select_group(v, was[0]), FL.toggle_left(v, was[1]), FL.refresh(v)))         # lo último: como estaba
        bottom = v.fa_saved.parentWidget()
        head = v.fa_pat.layout().itemAt(0).layout()
        for w in (v.fa_ctx, v.fa_left, bottom, v.fa_tools_box, v.fa_nav, v.fa_hint, *(head.itemAt(i).widget() for i in range(head.count()))):
            if w is not None:
                self.hide_for_now(w)
        self.put(v.fa_hint, "setVisible", lambda _on: None)
        self.put(FL, "select_group", lambda x, key, _f=FL.select_group: self._group(key) if x is v else _f(x, key))
        self.put(FL, "toggle_left", lambda x, on=None, _f=FL.toggle_left: self._tab(on) if x is v else _f(x, on))
        self.put(FL, "update_spots", lambda x, _f=FL.update_spots: self._spots(_f) if x is v else _f(x))
        self._pages()
        self._row()
        self._stage()
        for w in (v.fa_garment_col, v.fa_work, v):                         # sin la barra de antes pide menos ancho: que se sepa ya, o la ventana crece
            w.layout().invalidate()
            w.layout().activate()
            w.updateGeometry()
        self.ready = True
        at = self.fc.shell.s.value(self._key("open"), "model")
        if at in PAGES:
            self.open(at)

    def _group(self, key: str) -> None:
        if self.ready:
            self.open(GROUP[key]) if GROUP[key] in PAGES else self.choose("make")

    def _tab(self, on) -> None:
        if on is None:
            import fold_panel as FP
            FP.tab([self])

    def _spots(self, real) -> None:
        """Los puntos con número, solo al estampar: ahí sirven para elegir la pieza."""
        v = self.view
        if self.part == "print":
            return real(v)
        for w in v.fa_spots:
            w.hide()
            w.deleteLater()
        v.fa_spots = []

    # ------------------------------------------------------------ las páginas del panel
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

    @staticmethod
    def _head(text: str) -> QLabel:
        q = QLabel(tr(text))
        q.setObjectName("mcSub")
        return q

    def _old_page(self, key: str) -> QWidget:
        """Una página del panel de la izquierda de siempre; al apagar vuelve a su sitio."""
        st, w = self.view.fa_pages, self.view.fa_page[key]
        i = st.indexOf(w)
        st.removeWidget(w)
        self._undo.append(lambda: st.insertWidget(i, w))
        w.show()
        return w

    def _section(self, w: QWidget, title: str | None = "") -> QWidget:
        """Un apartado de siempre (`ui.section`), sin sangría y con el título en minúsculas; `None` = sin título (ya lo dice la cabecera)."""
        self.take(w)
        lay, t = w.layout(), w.findChild(QLabel, "blockTitle")
        m, text = lay.contentsMargins(), t.text()
        lay.setContentsMargins(0, 0, 0, 4)
        t.setText(tr(title) if title else text.capitalize())
        if title is None:
            t.hide()
        self._undo.append(lambda: (lay.setContentsMargins(m), t.setText(text), t.show()))
        return w

    def _box(self, *rows) -> QWidget:
        """Una pieza que va de página en página: filas de (palabra, widget) o de widgets sueltos."""
        w = QWidget()
        g = QGridLayout(w)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(6)
        for n, (text, x) in enumerate(rows):
            if text:
                g.addWidget(QLabel(tr(text)), n, 0)
            g.addWidget(self.take(x), n, 1 if text else 0, 1, 1 if text else 2)
            x.show()
        g.setColumnStretch(1, 1)
        return w

    def _pages(self) -> None:
        v, self.pages, self.slots = self.view, {}, {}
        secs = v.fa_page["fabric"].widget().layout()
        drape, combos, wash, lining, label, scope, color, mat, spec = (secs.itemAt(i).widget() for i in range(1, 10))
        self.boxes = {"mat": self._box(("Tela", v.mat)), "size": self._box(("Talla", v.size))}
        dots = self.boxes["dots"] = QWidget()
        h = QHBoxLayout(dots)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(9)
        for b in v.fa_dots:
            h.addWidget(self.take(b))
        h.addStretch(1)
        self.boxes["scope"] = self._section(scope)
        art, sheet = v.fa_page["print"].findChild(QScrollArea), v.fa_pat.layout().itemAt(1).layout()
        tech = self.boxes["tech"] = QWidget()
        g = QGridLayout(tech)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(6)
        g.setColumnStretch(3, 1)
        for n, w in enumerate((v.fa_piece_lbl, v.fa_art_lbl)):
            g.addWidget(self.take(w), n, 0, 1, 4)
        for n, b in enumerate(v.fa_tech.values()):
            g.addWidget(self.take(b), 2, n)
        g.addWidget(self.take(v.fa_clear), 3, 0)
        for w in (v.fa_piece_lbl, v.fa_art_lbl, *v.fa_tech.values(), v.fa_clear):
            w.show()
        assert sheet.count() <= 1                                        # solo queda el hueco
        # Modelo
        lay = self._page("model")
        old = self._old_page("garment")
        lay.addWidget(old, 1)
        self._undo.append(lambda: lay.removeWidget(old))
        lay.addWidget(self._head("Tela y talla"))
        self._slot("model", lay, "mat", "size", "dots")
        low, high = v.glist.minimumHeight(), v.glist.maximumHeight()
        cat, tall = v.catalog.minimumHeight(), (v.llist.minimumHeight(), v.llist.maximumHeight())
        self._undo.append(lambda: (v.glist.setMinimumHeight(low), v.glist.setMaximumHeight(high), v.catalog.setMinimumHeight(cat),
                                   v.llist.setMinimumHeight(tall[0]), v.llist.setMaximumHeight(tall[1])))
        v.catalog.setMinimumHeight(2 * v.catalog.gridSize().height() + 4)
        for sec in [old.layout().itemAt(i).widget() for i in range(old.layout().count())]:
            t, m = sec.findChild(QLabel, "blockTitle"), sec.layout().contentsMargins()
            text = t.text()
            t.setText(text.capitalize())
            sec.layout().setContentsMargins(0, 0, 0, 4)
            self._undo.append(lambda sec=sec, t=t, m=m, text=text: (t.setText(text), sec.layout().setContentsMargins(m)))
        # Tela, Color, Talla y Caída
        lay = self._page("fabric")
        self._slot("fabric", lay, "scope", "mat")
        for w in (mat, wash, lining, label, spec):
            lay.addWidget(self._section(w))
        lay.addStretch(1)
        lay = self._page("color")
        self._slot("color", lay, "scope")
        for w in (color, combos):
            lay.addWidget(self._section(w))
        lay.addStretch(1)
        sizes = self.pages["size"] = self._old_page("sizes")
        for q in sizes.widget().findChildren(QLabel, "faLbl"):
            text = q.text()
            q.setText(text.capitalize())
            self._undo.append(lambda q=q, text=text: q.setText(text))
        lay = self._page("drape")
        lay.addWidget(self._section(drape, None))
        lay.addStretch(1)
        # Imagen: los archivos de la sesión y «Añadir desde», sin el texto (tiene su tarea) ni las capas (tienen la suya)
        lay = self._page("image")
        w = self._old_page("print")
        lay.addWidget(w)
        self.hide_for_now(art)
        for q in w.findChildren(QLabel):
            if q.text() == "CAPAS DE LA PIEZA":
                self.hide_for_now(q)
        for b in w.findChildren(FL.QToolButton):
            if b.objectName() == "faAdd" and b.text() == "Texto":
                self.hide_for_now(b)
        b = QPushButton(tr("Convertir una foto en vector…"))
        b.clicked.connect(lambda: _go("art.vectorize"))
        lay.addWidget(b)
        lay.addStretch(1)
        # Capas, Texto y Técnica
        body = art.widget().layout()
        layers, box, none = (body.itemAt(i).widget() for i in (1, 2, 3))
        self.arts = [self._section(x) for x in (v.text_box, v.style_box)]
        lay = self._page("layers")
        lay.addWidget(self._section(layers, None))
        self._slot("layers", lay, "tech")
        self.take(box)
        for i in range(box.layout().count()):
            x = box.layout().itemAt(i).widget()
            t, m = x.findChild(QLabel, "blockTitle"), x.layout().contentsMargins()
            text = t.text()
            t.setText(text.capitalize())
            x.layout().setContentsMargins(0, 0, 0, 4)
            self._undo.append(lambda x=x, t=t, m=m, text=text: (t.setText(text), x.layout().setContentsMargins(m)))
        lay.addWidget(box)
        self.art_slot = QVBoxLayout()
        lay.addLayout(self.art_slot)
        lay.addWidget(self.take(none))
        b = QPushButton(tr("Llevar a otras prendas…"))
        b.clicked.connect(lambda: _go("art.to_garments"))
        lay.addWidget(b)
        lay.addStretch(1)
        lay = self._page("text")
        b = QPushButton(tr("＋ Texto nuevo…"))
        b.clicked.connect(lambda: _go("art.text"))
        lay.addWidget(b)
        self.no_text = QLabel(tr("Elige un texto de la prenda para cambiarlo, o pon uno nuevo."))
        self.no_text.setObjectName("mcSoft")
        self.no_text.setWordWrap(True)
        lay.addWidget(self.no_text)
        self.text_slot = QVBoxLayout()
        lay.addLayout(self.text_slot)
        lay.addStretch(1)
        lay = self._page("tech")
        self._slot("tech", lay, "tech")
        q = QLabel(tr("La usan la ficha técnica y el envío a DTF."))
        q.setObjectName("mcSoft")
        q.setWordWrap(True)
        lay.addWidget(q)
        lay.addStretch(1)
        # Medidas
        lay = self._page("measures")
        self.piece_list = QListWidget()
        self.piece_list.setAccessibleName(tr("Piezas"))
        self.piece_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.piece_list.itemClicked.connect(lambda it: v._set_scope(it.data(Qt.UserRole)))
        lay.addWidget(self.piece_list)
        self._slot("measures", lay, "size")
        lay.addWidget(self._head("Material, superficie, costuras e historial"))
        tabs = self._old_page("pattern")
        tabs.setMinimumHeight(230)
        self._undo.append(lambda: tabs.setMinimumHeight(0))
        lay.addWidget(tabs, 1)
        self._view_page()
        self._refs()
        for w in self.pages.values():
            self.panel.box.addWidget(w, 1)
            w.hide()

        def off():
            for k, w in self.pages.items():
                w.hide()
                if k not in ("size",):
                    w.setParent(None)
                    w.deleteLater()
        self._undo.insert(1, off)                                         # cuando ya ha vuelto cada pieza
        for cb in self.panel.findChildren(QComboBox):
            pol, n = cb.sizeAdjustPolicy(), cb.minimumContentsLength()
            cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(3)
            self._undo.append(lambda cb=cb, pol=pol, n=n: (cb.setSizeAdjustPolicy(pol), cb.setMinimumContentsLength(n)))

    def _slot(self, page: str, lay, *names) -> None:
        at = QVBoxLayout()
        at.setSpacing(8)
        lay.addLayout(at)
        self.slots[page] = (at, names)

    def _view_page(self) -> None:
        v = self.view
        lay = self._page("view")

        def grid(items, cols, fn, check=False):
            g, out = QGridLayout(), {}
            g.setSpacing(6)
            for n, (k, text) in enumerate(items):
                b = out[k] = QPushButton(tr(text))
                b.setCheckable(check)
                b.clicked.connect(lambda _=False, k=k: (fn(k), self.sync()))
                g.addWidget(b, n // cols, n % cols)
            lay.addLayout(g)
            return out
        self.mode_btn = grid(MODES, 3, lambda k: v.set_view_mode(k), True)
        lay.addWidget(self._head("Desde dónde se ve"))
        short = {"left": "Izquierdo", "right": "Derecho"}
        grid([(k, short.get(k, n)) for k, n in FGL.VIEW_NAMES], 3, lambda k: v.viewer.set_view(k))
        grid(((-30, "⟲  Girar"), (30, "Girar  ⟳")), 2, lambda deg: FL.rotate(v, deg))
        self.marks = grid((("mannequin", "Maniquí"), ("shadows", "Sombras")), 2, lambda k: v._view_opt(k, not self._shown()[k]), True)
        self.sets = {}
        for key, text, names in (("bg", "Fondo", [*FGL.SCENES, *FGL.BACKGROUNDS]), ("gobo", "Sombra de ambiente", list(FGL.GOBOS))):
            lay.addWidget(self._head(text))
            cb = self.sets[key] = QComboBox()
            cb.setAccessibleName(tr(text))
            for n in names:
                cb.addItem(tr(n), n)
            cb.activated.connect(lambda _i, k=key, cb=cb: v._view_opt(k, cb.currentData()))
            lay.addWidget(cb)
        lay.addWidget(self._head("Luz"))
        lay.addWidget(self.take(v.light))
        for text, s in (("Girar la luz", v.light_ang), ("Perspectiva", v.fov)):
            h = QHBoxLayout()
            h.addWidget(QLabel(tr(text)))
            low, high = s.minimumWidth(), s.maximumWidth()
            h.addWidget(self.take(s), 1)
            s.setMinimumWidth(60)
            s.setMaximumWidth(16777215)
            self._undo.append(lambda s=s, low=low, high=high: (s.setMinimumWidth(low), s.setMaximumWidth(high)))
            lay.addLayout(h)
        lay.addStretch(1)

    def _shown(self) -> dict:
        import fashion_doc as FD
        g = self.view.cur()
        return {**FD.VIEW_DEFAULT, **(g["view"] if g else {})}

    def _refs(self) -> None:
        v = self.view
        page = self.pages["refs"] = QWidget()
        page.setObjectName("mcRefs")
        rv = QVBoxLayout(page)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.addWidget(self.take(v.refs))
        v.refs.show()
        fold = v.refs_fold
        for w in (fold.strip, fold.pin_btn, fold.fold_btn):
            if w is not None:
                self.hide_for_now(w)
        was = fold._open
        self.put(fold, "set_open", lambda on, remember=True: self.open("refs") if on else self.at == "refs" and self.close())
        self.put(fold, "toggle", lambda: self.press("refs"))
        self.put(fold, "is_open", lambda: self.at == "refs")
        self.put(fold, "touch", lambda: None)
        self._undo.append(lambda: (setattr(fold, "_open", was), fold._apply()))

    # ------------------------------------------------------------ la fila de Formas
    def _row(self) -> None:
        g = self.row = Group(self.view, tr("Formas"))
        g.cut, g.square = 14, True
        self.row_lay, self.row_key, self.tb = None, None, {}
        v = self.view
        for k, icon, text, items, fn in (("shape", "formas", "Forma", DZ.SHAPES, lambda x: v.add_vector("shape", shape=x)), ("stripes", "rayas", "Rayas", None, None),
                                   ("pattern", "patron", "Textura", DZ.PATTERNS, lambda x: v.add_vector("pattern", pattern=x)),
                                   ("trim", "ribete", "Ribete", DZ.TRIM_MOTIFS, lambda x: v.add_trim(x))):
            b = self.tb[k] = B.ToolButton(icon, tr(text), "", self.env, tr("Franjas de colores recortadas a la pieza") if items is None else tr(text))
            b.setParent(g)
            b.clicked.connect(lambda _=False, k=k, items=items, fn=fn: self._shape_menu(k, items, fn))
        self.extra.append(g)

    def _shape_menu(self, key: str, items, fn) -> None:
        if items is None:
            _go("art.stripes")
        else:
            m = QMenu(self.tb[key])
            for k, name in items:
                m.addAction(tr(name), lambda k=k: fn(k))
            self._pop(m, self.tb[key], key)
        self.soon.start()

    def _lay_row(self) -> None:
        side = self.pen_side()
        cls = {"pen": "pick_pen", "touch": "pick_touch"}.get(self.fc.mode, "pick")
        if self.row_key != (cls, bool(side)):
            self.row_key = (cls, bool(side))
            if self.row_lay is not None:
                while self.row_lay.count():
                    self.row_lay.takeAt(0)
                QWidget().setLayout(self.row_lay)
            lay = self.row_lay = (QVBoxLayout if side else QHBoxLayout)(self.row)
            lay.setContentsMargins(5, 5, 5, 5)
            lay.setSpacing(0)
            for b in self.tb.values():
                b.set_mode(cls)
                lay.addWidget(b)
            lay.activate()
        z, b = self.row_lay.sizeHint(), self.bar.geometry()
        if side:
            self.row.setGeometry(b.right() + 7 if side == "left" else b.x() - 6 - z.width(), b.y(), z.width(), z.height())
        else:
            x = b.x() + self.bt["shapes"].geometry().center().x() - z.width() // 2 if "shapes" not in self.hidden else b.x()
            top = self.sel.y() if self.sel is not None and self._up else b.y()
            self.row.setGeometry(max(b.x(), min(x, b.right() + 1 - z.width())), top - z.height() - 6, z.width(), z.height())

    # ------------------------------------------------------------ la prenda y el patrón
    def _stage(self) -> None:
        v, cam = self.view, self.view.viewer.cam
        hole, shot, draw, spots3 = Hole(cam, self), v.viewer.grab_image, v.viewer.r.draw, FL.piece_spots

        def grab(*a, **k):                                               # la imagen que se guarda no lleva el hueco
            pad, self.pad3 = self.pad3, (0, 0, 0, 0)
            try:
                return shot(*a, **k)
            finally:
                self.pad3 = pad
        self.put(v.viewer.r, "draw", lambda _cam, *a: draw(hole, *a))
        self.put(cam, "ray", lambda *a: Camera.ray(hole, *a))
        self.put(FL, "piece_spots", lambda mesh, c, w, h: spots3(mesh, hole if c is cam else c, w, h))
        self.put(v.viewer, "grab_image", grab)
        for w in (v.fa_banner, v.fa_toast):
            self.put(w, "move", lambda *_a, w=w: self._say(w))
        mode = v.set_view_mode

        def set_mode(m):
            mode(m)
            self._hole = None
            self.soon.start()
        self.put(v, "set_view_mode", set_mode)
        for name in ("_fill_layer_props", "_fill_props", "_fill_garments", "_fill_layers", "_show_mesh"):
            fn = getattr(v, name)

            def wrap(*a, _fn=fn, **k):
                _fn(*a, **k)
                self.soon.start()
            self.put(v, name, wrap)
        sp, pat = v.vsplit, v.fa_pat.layout()
        sizes, m, css = sp.sizes(), pat.contentsMargins(), v.fa_pat.styleSheet()
        v.fa_pat.setStyleSheet(f"QFrame#faPat {{ background: {T.either('BG', 'CHROME')}; border: 0; }}")
        moved = lambda *_a: setattr(self, "_moved", True)               # noqa: E731 — la persona ha elegido el reparto
        sp.splitterMoved.connect(moved)
        spots = [(w, w.minimumSize()) for w in (v.canvas, v.viewer)]
        for w, _z in spots:                                                # en un panel estrecho no pide más sitio del que hay
            w.setMinimumSize(80, 120)
            w.installEventFilter(self)
        stack = v.fa_work.currentChanged
        stack.connect(self.soon.start)
        self._undo.append(lambda: (stack.disconnect(self.soon.start), sp.splitterMoved.disconnect(moved), sp.setSizes(sizes), pat.setContentsMargins(m),
                                   v.fa_pat.setStyleSheet(css), [(w.removeEventFilter(self), w.setMinimumSize(z)) for w, z in spots], v.viewer.update()))

    def _say(self, w) -> None:
        """Los avisos, debajo de los grupos de arriba y centrados en el hueco de la prenda."""
        par = w.parentWidget()
        off = par.mapTo(self.host, QPoint(0, 0)) if self.host is not par else QPoint(0, 0)
        r = getattr(self, "free", QRect(off, QWidget.size(par)))      # `par.size` de FashionView es la lista de tallas
        QWidget.move(w, max(0, r.center().x() - off.x() - w.width() // 2), max(0, r.top() - off.y() + 4))

    def showing_collections(self) -> bool:
        return FL.collections_shown(self.view)

    def has_panel(self) -> bool:
        return not self.showing_collections()

    def showing_start(self) -> bool:
        return self.start is not None and self.view.fa_work.currentWidget() is self.start

    def _start(self) -> None:
        """Sin ninguna prenda, en la zona de trabajo se escoge la primera (`fashion_start`); con una, vuelve la prenda y el panel que hubiera."""
        v = self.view
        want = v.doc is not None and v.cur() is None and not self.showing_collections()
        if want == self.showing_start():
            return
        if want:
            if self.start is None:
                self.start = FST.StartPage(v)
                v.fa_work.addWidget(self.start)
            self.start.fill()
            self.start.paint(self.coll_tone)
            self._was_at = self.at
            v.fa_work.setCurrentWidget(self.start)
            self.at = ""
        elif not self.showing_collections():
            v.fa_work.setCurrentWidget(v.fa_garment_col)
            if not self.at and self._was_at:
                self.open(self._was_at)

    def place(self) -> None:
        if self.ready and not self._starting:
            self._starting = True
            try:
                self._start()
            finally:
                self._starting = False
            super().place()

    def lay_extra(self, d: dict, show: bool, m: list) -> None:
        v, r, coll = self.view, d["r"], self.showing_collections() or self.showing_start()
        self.row.setVisible(show and self.shapes and self.part == "print" and not coll)
        self._lay_row()
        side = self.pen_side()
        a = max(r.left() + m[0], d["left"] if side != "left" else 0)
        b = min(r.right() + 1 - m[2], r.right() + 1 if side != "right" else self.bar.x() - 8)
        top, low = d["top"], min(d["floor"], r.bottom() + 1)
        if self.sel is not None and self.host is v and self.sel.y() < r.top() + 60:
            top = max(top, self.sel.geometry().bottom() + 7)
        if coll:
            if self.start is not None:
                self.start.paint(self.coll_tone)
            self._coll_look()
            m[:] = [a - r.left(), top - r.top(), max(8, r.right() + 1 - b), r.bottom() + 1 - low]
            return
        m[:] = [0, 0, 0, 0]
        if not show:
            a, top, b, low = r.left(), r.top(), r.right() + 1, r.bottom() + 1
        mode, W, H = v.view_mode, max(1, r.width()), max(1, r.height())
        key = (mode, a, top, b, low, W, H)
        if mode == "split":
            if key != self._hole and not self._moved:
                first = a - r.left() + int((b - a) * .47)
                v.vsplit.setSizes([first, W - first])
            sx = r.left() + v.fa_stage.width()
        else:
            sx = r.left() if mode == "2d" else r.right() + 1
        self._hole = key
        gap = 12
        pm = ((a if mode == "2d" else sx + gap) - (r.left() if mode == "2d" else sx), top - r.top(), max(gap, r.right() + 1 - b), max(gap, r.bottom() + 1 - low))
        pat = v.fa_pat.layout()
        if pat.contentsMargins() != FT._margins(pm):
            pat.setContentsMargins(*pm)
        end = min(b, sx) if mode == "split" else b
        self.free = QRect(a, top, max(1, end - a), max(1, low - top))
        w3 = max(1, sx - r.left()) if mode == "split" else W
        pad = ((a - r.left()) / w3, (top - r.top()) / H, max(0, w3 - (end - r.left())) / w3, (r.bottom() + 1 - low) / H)
        if pad[0] + pad[2] > .8 or pad[1] + pad[3] > .8:                   # sin sitio: como siempre
            pad = (0, 0, 0, 0)
        if pad != self.pad3:
            self.pad3 = pad
            v.viewer.update()
            QTimer.singleShot(0, self, lambda: self.ready and (FL.update_spots(v), FL._layout_stage(v)))

    def side_w(self) -> int:
        return self.bar.width() + (6 + self.row.width() if self.shapes and self.part == "print" and self.row_lay is not None else 0)

    # ------------------------------------------------------------ valores
    def _number(self) -> str:
        g = self.view.cur()
        return next((L.get("text", "") for L in DZ.layers(g) if L["type"] == "text" and L["name"].startswith("Número")), "") if g else ""

    def value(self, key: str) -> str:
        import fashion_dtf as FX
        v = self.view
        g, L = v.cur(), v._cur_layer()
        d = v.defn(g) if g else None
        if key == "view":
            return tr(dict(MODES).get(v.view_mode, ""))
        if key == "measures":
            return "cm"
        if key == "collections":
            n = len((v.doc or {}).get("collections") or [])
            return str(n) if n else ""
        if d is None:
            return ""
        if key == "model":
            return d["name"].split()[0]
        if key in ("fabric", "color"):
            look = MA.resolve(g, d, v.scope or "front", None)
            if key == "fabric":
                return MA.material(look["material"])["name"]
            return next((tr(n) for n, c in FG.BLANK_COLORS if c.lower() == look["color"].lower()), look["color"])
        if key == "size":
            return g["size"]
        if key == "drape":
            return tr(dict(FS.POSES)[self._shown().get("pose", FS.POSE_DEFAULT)].replace("Colgada en percha", "Colgada"))
        if key == "jersey":
            return self._number()[:4]
        if key == "tech":
            return tr(dict(FL.TECHS).get(L.get("tech", "dtf"), "")) if L else ""
        if key == "layers":
            n = len(DZ.layers(g))
            return str(n) if n else ""
        if key == "dtf":
            n = len(FX.zones(g, v.pieces_of(g)))
            return (tr("1 zona") if n == 1 else tr("{n} zonas").format(n=n)) if n else ""
        return ""

    def short(self, key: str, value: str) -> str:
        """Junto al dibujo, lo corto: la talla, el dorsal y lo que se cuenta; los nombres, en la ayuda."""
        return value if key in ("size", "jersey", "layers", "dtf", "collections") else ""

    def is_on(self, key: str) -> bool:
        if key == self._menu_of:
            return True
        if self.showing_collections():
            return key == "collections"
        if key == "shapes":
            return self.shapes
        if key == "select":
            return not self.shapes and self.at not in ("image", "text", "tech", "layers")
        return key == self.at

    # ------------------------------------------------------------ pulsar
    def press(self, key: str) -> None:
        v = self.view
        if key == "more":
            m = QMenu(self.bt["more"])
            self.fill_more(m)
            return self._pop(m, self.bt["more"], key)
        if key == "collections":
            import fashion_collection_ui as FCU
            FCU.show(v, not self.showing_collections())
            return self.sync()
        if self.showing_collections():
            FL.show_collections(v, False)
        if key != "shapes":
            self.shapes = False
        if key == "mobile":
            m = QMenu(self.bt["mobile"])
            m.addAction(tr("Exportar la prenda para el móvil…"), lambda: _go("file.to_mobile"))
            m.addAction(tr("Traer los cambios del móvil…"), lambda: _go("file.from_mobile"))
            self._pop(m, self.bt["mobile"], key)
        elif key == "select":
            v._set_scope(None)
            if self.at in ("image", "text", "tech"):
                self.close()
        elif key == "shapes":
            self.shapes = not self.shapes
        elif key in ACTIONS:
            _go(ACTIONS[key])
        elif key == "text" and self.at != "text":
            self.open("text")
            if (v._cur_layer() or {}).get("type") != "text":
                _go("art.text")
        elif key in PAGES:
            self.close() if self.at == key else self.open(key)
        self.sync()

    def _pop(self, m: QMenu, b, key: str) -> None:
        if b.isHidden():
            b = self.bt["more"]
        self._menu, self._menu_of = m, key
        b.set_on(True)
        z, side = m.sizeHint(), self.pen_side()
        m.exec(b.mapToGlobal(QPoint(b.width() + 8, 0) if side == "left" else QPoint(-z.width() - 8, 0) if side else QPoint(0, -z.height() - 12)))
        self._menu, self._menu_of = None, ""
        b.set_on(False)
        self.soon.start()

    def choose(self, part: str) -> None:
        super().choose(part)
        self.shapes = False
        FL.update_spots(self.view)
        self.sync()

    # ------------------------------------------------------------ el panel
    def open(self, key: str) -> None:
        if key not in self.pages:
            return
        v = self.view
        at, names = self.slots.get(key, (None, ()))
        for n in names:                                                   # lo que sale en dos páginas, a esta
            at.addWidget(self.boxes[n])
            self.boxes[n].show()
        if key in ("text", "layers"):
            for w in self.arts:
                (self.text_slot if key == "text" else self.art_slot).addWidget(w)
        for k, w in self.pages.items():
            w.setVisible(k == key)
        v.fa_group = {"size": "sizes", "image": "print"}.get(key, "")
        if key == "size":
            FL._fill_sizes(v)
        elif key == "image":
            FL.fill_files(v)
        part = self.part
        super().open(key)
        self.fc.shell.s.setValue(self._key("open"), key)
        if part != self.part:
            FL.update_spots(v)

    def close(self) -> None:
        super().close()
        self.fc.shell.s.setValue(self._key("open"), "")

    PIN = True

    def title(self, key: str) -> str:
        return tr(PAGES[key])

    def width_of(self, key: str) -> int:
        return self.view.refs.width() + 24 if key == "refs" else 360 if self.fc.mode == "touch" else 330

    def need_h(self, w: int) -> int:
        if self.at in ("refs", "model"):
            return 860
        if self.at == "measures":
            return 640
        body = self.pages[self.at].widget()
        lay = body.layout()
        lay.invalidate()
        lay.activate()
        h = lay.totalHeightForWidth(w - 31) if lay.hasHeightForWidth() else lay.sizeHint().height()
        return h + self.panel.head.sizeHint().height() + 40

    # ------------------------------------------------------------ poner al día
    def sync(self) -> None:
        if not self.ready or self.solo or not self.fc.on:
            return
        v = self.view
        if self.at == "model":
            q = v.glist
            q.setFixedHeight(max(1, min(5, q.count())) * max(30, q.sizeHintForRow(0)) + 8)
        elif self.at == "layers":
            q = v.llist
            q.setFixedHeight(max(2, min(6, q.count())) * max(30, q.sizeHintForRow(0)) + 8)
        elif self.at == "measures":
            self._list_pieces()
        elif self.at == "view":
            now = self._shown()
            for k, b in self.mode_btn.items():
                b.setChecked(k == v.view_mode)
            for k, b in self.marks.items():
                b.setChecked(bool(now.get(k)))
            for k, cb in self.sets.items():
                cb.setCurrentIndex(max(0, cb.findData(now.get(k))))
        L = v._cur_layer()
        text = (L or {}).get("type") == "text"
        self.no_text.setVisible(not text)
        if self.at == "text":
            v.text_box.setVisible(text)
            v.style_box.setVisible(text)
        elif self.at == "layers":
            v.text_box.setVisible(text)
            if L is None:
                v.style_box.hide()
        for b in self.tb.values():
            b.set_key(self.env, self.fc.shade(self.env))
        super().sync()

    def _list_pieces(self) -> None:
        v, q = self.view, self.piece_list
        rows = []
        for p in v.pieces_of():
            at = v.canvas.lay.get(p["id"])
            if at is None:
                continue
            w, h = (at["hi"][0] - at["lo"][0]) / 10, (at["hi"][1] - at["lo"][1]) / 10
            rows.append((p["id"], p["name"], f"{w:.1f} × {h:.1f} cm".replace(".", ",")))
        now = [(q.item(i).data(Qt.UserRole), q.item(i).data(Qt.UserRole + 1)) for i in range(q.count())]
        if now != [(a, c) for a, _b, c in rows]:
            q.clear()
            for pid, name, size in rows:
                it = QListWidgetItem(f"{name}\n{size}", q)
                it.setData(Qt.UserRole, pid)
                it.setData(Qt.UserRole + 1, size)
            q.setFixedHeight(min(260, q.sizeHintForRow(0) * len(rows) + 8) if rows else 40)
        for i in range(q.count()):
            q.item(i).setSelected(q.item(i).data(Qt.UserRole) == v.scope)

    def _coll_look(self) -> None:
        """La página de Colecciones es la de siempre: aquí solo toma el color del módulo en lo elegido."""
        page = getattr(self.view, "collections_page", None)
        css = f"""QPushButton#chip:checked {{ background: {self.coll_tone}; border-color: {self.coll_tone}; color: {B.INK}; }}
QListWidget::item:selected {{ background: {T.SURFACE_4}; color: {T.TEXT_STRONG}; border-left: 3px solid {self.coll_tone}; }}"""
        if page is not None and page.styleSheet() != css:
            page.setStyleSheet(css)

    def paint(self, tone: str) -> None:
        self.coll_tone = tone
        if self.start is not None:
            self.start.paint(tone)
        if self.showing_collections():
            self._coll_look()
        hit = {"touch": 44, "pen": 36}.get(self.fc.mode, 34) - 2
        self.panel.setStyleSheet(self.view.styleSheet() + FT.css(tone, self.fc.mode) + f"""
QWidget#mcPanel QLabel#mcSub, QWidget#mcPanel QLabel#blockTitle, QWidget#mcPanel QLabel#faLbl {{ {T.ui_css(T.UI_TITLE)} font-size: 13px; font-weight: 600;
    letter-spacing: 0px; color: {T.TEXT_SOFT}; padding-top: 4px; }}
QWidget#mcPanel QLabel#mcSoft, QWidget#mcPanel QLabel#faNote, QWidget#mcPanel QLabel#fashNote, QWidget#mcPanel QLabel#muted {{ color: {T.TEXT_SOFT}; font-size: 13px; }}
QWidget#mcPanel QLabel#faPiece {{ color: {B.tone_of(tone)}; font-weight: 600; }}
QWidget#mcPanel QFrame#block, QWidget#mcPanel QFrame#fashPanel, QWidget#mcPanel QTabWidget#fashTabs {{ background: transparent; border: 0; }}
QWidget#mcPanel QPushButton {{ min-height: {hit}px; padding: 0 7px; font-size: 13px; }}
QWidget#mcPanel QPushButton#faSmall {{ min-height: {hit}px; border: 1px solid {T.SURFACE_3}; border-radius: 9px; background: {T.SURFACE_3}; color: {T.TEXT_STRONG};
    padding: 0 9px; font-size: 13px; }}
QWidget#mcPanel QPushButton:checked, QWidget#mcPanel QPushButton#faSmall:checked {{ background: {tone}; border-color: {tone}; color: {B.INK}; }}
QWidget#mcPanel QPushButton#mcSmall:checked {{ background: {T.SURFACE_3}; border-color: transparent; color: {T.TEXT_STRONG}; }}
QWidget#mcPanel QPushButton#primary {{ background: {tone}; border-color: {tone}; color: {B.INK}; font-weight: 600; }}
QWidget#mcPanel QListWidget, QWidget#mcPanel QTreeWidget {{ background: transparent; border: 0; outline: 0; }}
QWidget#mcPanel QListWidget::item:selected, QWidget#mcPanel QTreeWidget::item:selected {{ background: {T.SURFACE_4}; color: {T.TEXT_STRONG};
    border-left: 3px solid {tone}; }}
""" + FT.ticks(tone))

    def drop(self) -> None:
        self.ready = False
        if self.start is not None:
            if self.showing_start():
                self.view.fa_work.setCurrentWidget(self.view.fa_garment_col)
            self.view.fa_work.removeWidget(self.start)                    # Fashion vuelve a enseñar la prenda, como siempre
            self.start.deleteLater()
            self.start = None
        if getattr(self.view, "collections_page", None) is not None:
            self.view.collections_page.setStyleSheet("")
        super().drop()

    # ------------------------------------------------------------ Más
    def fill_more(self, m: QMenu) -> None:
        """Lo que no está en la barra ni en un panel. El menú de la P sigue teniéndolo todo."""
        v = self.view
        words = {t[0]: t[1] for t in self.specs if t}
        for k in [t[0] for t in self.specs if t and t[0] in self.hidden]:
            a = m.addAction(tr(words[k]), lambda k=k: self.press(k))
            a.setCheckable(True)
            a.setChecked(self.is_on(k))
        if self.hidden:
            m.addSeparator()
        m.addAction(tr("Referencias"), lambda: self.press("refs"))
        m.addAction(tr("Añadir una variante de esta prenda"), lambda: _go("garment.variant"))
        m.addSeparator()
        m.addAction(tr("Exportar en 3D (GLB)…"), lambda: _go("file.export_glb"))
        m.addAction(tr("Vídeo de la prenda girando…"), lambda: _go("file.turntable"))
        if v.fa_shell is not None:
            m.addAction(tr("Enviar a RENDER"), lambda: FL.to_render(v, v.fa_shell))
        m.addSeparator()
        m.addAction(tr("Guardar una versión con nombre…"), lambda: _go("file.save_version"))
        m.addAction(tr("Versiones…"), lambda: _go("file.versions"))
        m.addAction(tr("Proyectos…"), lambda: _go("file.open"))

    # ------------------------------------------------------------ zoom (en «Vista»)
    def zoom(self, what: str) -> None:
        v, c = self.view, self.view.canvas
        flat = v.view_mode == "2d"
        if what in ("fit", "100"):
            c.fit() if flat else FL.fit(v)
        elif flat:
            k = 1.25 if what == "+" else .8
            mid = QPointF(c.width() / 2, c.height() / 2)
            z = max(.03, min(20.0, c.zoom * k))
            c.pan, c.zoom, c._auto = mid - (mid - c.pan) * (z / c.zoom), z, False
            c.update()
        else:
            FL.zoom(v, 1.2 if what == "+" else 1 / 1.2)

    def eventFilter(self, obj, e):
        t = e.type()
        if t == QEvent.MouseButtonPress and e.button() == Qt.LeftButton and self.at != "refs":
            self.touch()
        elif t == QEvent.Resize:
            self.soon.start()
        return False
