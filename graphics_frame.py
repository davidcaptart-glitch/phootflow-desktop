"""GRAPHICS en el marco nuevo (D-493, trozo 9; dibujo `final/graphics.png`, inventario en docs/marco_c.md).

Reparte lo que ya hay en `GraphicsView` y `graphics_layout`, sin cambiar esos archivos. Arriba, el selector Diseñar · Estilo · Adaptar (D-505);
abajo, las tareas de la parte elegida; a la derecha, el panel de la tarea; junto a lo elegido, su barra corta (la de contexto de siempre, con el
resto en «···»). El inicio de Graphics sigue siendo una pantalla normal. Todo se presta y al apagar vuelve."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QBoxLayout, QCheckBox, QComboBox, QFontComboBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu,
                               QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QSlider, QStyledItemDelegate, QToolButton, QVBoxLayout, QWidget)

import graphics_canvas as GC
import graphics_engine as G
import graphics_layout as GL
import shell_buttons as B
import shell_frame_tasks as FT
import theme as T
from graphics_color import ColorButton
from shell_frame import Group

tr = FT.tr
PAGES = {"templates": "Plantillas", "elements": "Elementos", "text": "Texto", "photos": "Fotos", "draw": "Dibujar", "brand": "Marca", "styles": "Estilos",
         "bg": "Fondo", "fx": "Efectos", "size": "Medida", "versions": "Versiones", "series": "Serie", "anim": "Animar", "pages": "Páginas",
         "layers": "Capas", "refs": "Referencias", "mine": "Mis diseños", "sizes": "Diseño nuevo"}
# las páginas de la biblioteca de siempre, con el nombre que tienen allí
TABS = {"templates": "templates", "elements": "elements", "text": "text", "photos": "photos", "draw": "tools", "brand": "brand", "styles": "styles",
        "mine": "mine", "sizes": "sizes"}
KEY_OF = {"tools": "draw", "uploads": "photos"}
DRAW = ("pen", "direct", "rect", "ellipse")
P, A = "graphics.object.", "graphics.file."
FOOT = {"templates": ((tr("Mis plantillas…"), A + "my_templates"), (tr("Packs de diseños…"), A + "packs"), (tr("Mis diseños"), "mine"),
                      (tr("Otro tamaño…"), A + "new")),
        "elements": ((tr("Código QR…"), P + "qr"), (tr("Dibujo de VECTOR…"), A + "place_vector"), (tr("PDF o Illustrator…"), A + "place_pdf"),
                     (tr("Texturas y más…"), P + "generator")),
        "text": ((tr("Crear una fuente…"), "graphics.text.new_font"),),
        "photos": ((tr("Añadir imagen o logo…"), A + "add_image"),)}
FX_PHOTO = ((tr("Quitar fondo…"), P + "remove_bg"), (tr("La persona sale del marco"), P + "pop_out"), (tr("Quitar la persona delante"), P + "front_remove"),
            (tr("Ampliar con IA…"), P + "upscale"), (tr("Vectorizar imagen…"), P + "vectorize"), (tr("Texto detrás de la persona"), P + "text_behind"))
FX_TEXT = ((tr("La foto dentro del texto"), "graphics.text.photo_fill"), (tr("Sacar la foto del texto"), "graphics.text.photo_out"),
           (tr("Texto en onda"), "graphics.text.wave"), (tr("Quitar la onda"), "graphics.text.wave_off"), (tr("Crear contornos"), "graphics.text.outline"))
FX_ANY = ((tr("Efecto especial…"), P + "fx_effect"),)
SERIES = ((tr("Un cartel por equipo…"), A + "team_series"), (tr("Aplicar a todos…"), A + "series_apply_all"), (tr("Volver a la serie"), A + "series_back"),
          (tr("Otra versión de toda la serie…"), A + "series_versions"), (tr("Deshacer las versiones de la serie"), A + "series_versions_undo"))
VERSIONS = ((tr("Otra versión de este diseño…"), A + "version_new"), (tr("Exportar todas las versiones…"), A + "versions_export"),
            (tr("Volver a la versión principal"), A + "version_main"), (tr("Poner al día la versión"), A + "version_update"))
TEAM = ((tr("Recortar el equipo…"), P + "remove_bg_group"), (tr("Repasar el recorte…"), P + "team_retouch"), (tr("Editar la luz en STUDIO…"), P + "team_light"),
        (tr("Colores del club…"), P + "champions_colors"))
# lo que se ve en la barra de lo elegido sin pulsar «···»
SHORT = {"text": ("N", "K", "S", "Animar", "Efectos ▾"), "image": ("Recortar", "Editar foto", "Voltear ▾", "Quitar fondo", "Elegir foto…"),
         "shape": ("Posición", "Animar"), "vector": ("Editar nodos", "Posición"), "many": ("Posición", "Agrupar", "Combinar ▾", "Recortar con la forma")}


def _go(aid: str) -> None:
    from actions import bind as AB
    AB.run(aid)


def near_spot(box: QRect, hole: QRect, rest: list, w: int, h: int, up: int) -> QRect | None:
    """Dónde poner la barra de lo elegido (`box`) sin tapar nada: encima; si ahí hay otra cosa (`rest`), debajo, a un lado o en el hueco libre más
    cercano. Si no lo hay, donde menos tape: antes una raya que un texto."""
    def clip(x: int) -> int:
        return max(hole.left() + 4, min(x, hole.right() - w - 4))

    def cost(q: QRect) -> float:
        hit = 0.0
        for z in rest:
            k = q & z
            if not k.isEmpty():
                thin = min(z.width(), z.height()) < 12                         # una raya: se sigue viendo por los lados
                graze = min(k.width(), k.height()) <= 6                          # le roza el borde: ahí las letras ya no llegan
                core = k.intersects(z.adjusted(z.width() // 3, z.height() // 4, -z.width() // 3, -z.height() // 4))      # el centro de una foto, la cara
                hit += (.05 if thin else 0 if graze else .5 if core else .3) + k.width() * k.height() / (z.width() * z.height()) * (.1 if thin else 1)
        if q.intersects(box):                                                    # sobre lo elegido, solo si es grande
            hit += .25 if box.height() > 3 * h else 2
        return hit
    mid, top, low = clip(box.center().x() - w // 2), box.top() - h - up, box.bottom() + 12
    first = QRect(mid, top, w, h)
    if hole.contains(first) and cost(first) == 0:
        return first
    close = sorted(rest, key=lambda z: abs(z.center().y() - box.center().y()))[:12]
    ys = [top, low, box.center().y() - h // 2, min(box.bottom(), hole.bottom()) - h - 12, hole.bottom() - h] + [y for z in close for y in (z.top() - h - 8, z.bottom() + 9)]
    xs = [mid, clip(box.left()), clip(box.right() - w), clip(box.right() + 12), clip(box.left() - w - 12)]
    best = None
    for n, (y, x) in enumerate((y, x) for y in ys for x in xs):
        q = QRect(x, y, w, h)
        if y < hole.top() or q.bottom() > hole.bottom():
            continue
        dx = max(0, box.left() - q.right(), q.left() - box.right())
        dy = max(0, box.top() - q.bottom(), q.top() - box.bottom())
        s = (round(cost(q), 2) + (dx + dy) / 2000, abs(x - mid), n)              # lejos no: a 600 puntos ya vale más tapar un poco
        if best is None or s < best[0]:
            best = s, q
    return best[1] if best else None


class SizeRow(QStyledItemDelegate):
    """Una medida: su forma, su nombre y, a la derecha, cuánto mide. El título de cada grupo se lee como título."""

    def __init__(self, deck):
        super().__init__(deck.sizes)
        self.deck = deck

    def sizeHint(self, _o, ix):
        return QSize(100, (52 if self.deck.fc.mode == "touch" else 44) if ix.data(Qt.UserRole) else 38)

    def paint(self, p, o, ix):
        d, r = self.deck, QRectF(o.rect).adjusted(1, 2, -7, -2)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        if not ix.data(Qt.UserRole):
            p.setFont(T.ui_font(T.UI_TITLE, 14, 600))
            p.setPen(QColor(T.TEXT_SOFT))
            p.drawText(r.adjusted(2, 0, 0, -4), Qt.AlignLeft | Qt.AlignBottom, ix.data())
            p.restore()
            return
        w, h, text = ix.data(Qt.UserRole + 1)
        tone, now = QColor(d.fc.color(d.env)), ix.row() == d.size_now
        p.setPen(tone if now or o.state & o.state.State_HasFocus else Qt.NoPen)
        p.setBrush(QColor(T.SURFACE_4 if o.state & o.state.State_MouseOver else T.SURFACE_3))
        p.drawRoundedRect(r.adjusted(.5, .5, -.5, -.5), 8, 8)
        k = 24 / max(w, h)
        a = QRectF(0, 0, max(5, w * k), max(5, h * k))
        a.moveCenter(QRectF(r.x() + 8, r.y(), 28, r.height()).center())
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.TEXT_SOFT))
        p.drawRoundedRect(a, 2, 2)
        p.setFont(T.ui_font(T.UI_TEXT, 13))
        f = p.fontMetrics()
        n = f.horizontalAdvance(text)
        p.setPen(QColor(T.TEXT_SOFT))
        p.drawText(r.adjusted(0, 0, -10, 0), Qt.AlignRight | Qt.AlignVCenter, text)
        p.setFont(T.ui_font(T.UI_TEXT, 14))
        p.setPen(QColor(T.TEXT_STRONG))
        room = int(r.width() - 44 - n - 18)
        p.drawText(r.adjusted(44, 0, 0, 0), Qt.AlignLeft | Qt.AlignVCenter, p.fontMetrics().elidedText(ix.data(), Qt.ElideRight, room))
        p.restore()


class GraphicsDeck(FT.Deck):
    env = "graphics"
    parts = (("design", "Diseñar", ("templates", "elements", "text", "photos", "draw")),
             ("style", "Estilo", ("brand", "styles", "bg", "fx")),
             ("adapt", "Adaptar", ("size", "versions", "series", "anim", "preview")))
    icons = {"select": "elegir_2d", "templates": "plantillas", "elements": "elementos", "text": "texto", "photos": "fotos", "draw": "pluma", "brand": "marca",
             "styles": "estilos", "bg": "fondo", "fx": "efectos", "size": "medida", "versions": "versiones", "series": "serie", "anim": "animar",
             "preview": "vista_previa", "pages": "paginas", "layers": "capas", "more": "mas"}
    overflow = ("preview", "series", "draw", "styles", "elements", "photos", "pages", "templates")
    whole = tr("La página entera")
    ready = False
    specs = (("select", "Elegir", "Elegir y mover lo que hay en la página", (), None), None,
             ("templates", "Plantillas", "Diseños ya hechos, por oficio y uso, y los tuyos", (), None),
             ("elements", "Elementos", "Gráficos, pegatinas y fotos de internet, códigos QR y dibujos de VECTOR", (), None),
             ("text", "Texto", "Títulos, textos y parejas de letras", ("Segoe UI",), None),
             ("photos", "Fotos", "Las fotos de la carpeta y lo que has subido", ("88",), None),
             ("draw", "Dibujar", "Pluma, nodos, formas, marcos de foto y combinar formas", ("Selección directa",), None),
             ("brand", "Marca", "Los colores, las letras y el logotipo de tu marca", ("Sin marca",), None),
             ("styles", "Estilos", "Otras combinaciones de colores y letras para este diseño", (), None),
             ("bg", "Fondo", "El color de la página", ("#888888",), None),
             ("fx", "Efectos", "Efectos para la foto o el texto elegidos", ("Trama de puntos",), None),
             ("size", "Medida", "Cambia la medida de este diseño o haz una copia con otra", ("8888 × 8888",), None),
             ("versions", "Versiones", "El mismo diseño en otras medidas, al día", ("8",), None),
             ("series", "Serie", "Un cartel por equipo, todos con el mismo estilo", ("88",), None),
             ("anim", "Animar", "Cómo entra cada cosa y cuánto dura la página", ("88,8 s",), None),
             ("preview", "Vista previa", "La animación de todas las páginas", (), None), None,
             ("pages", "Páginas", "Las páginas del diseño, su orden y sus notas", ("88 de 88",), None),
             ("layers", "Capas", "Todo lo que hay en la página y las propiedades de lo elegido", ("888",), None),
             ("more", "Más", "Lo demás de Graphics", (), None))

    # ------------------------------------------------------------ montar
    def build(self) -> None:
        v = self.view
        self._menu, self._busy, self._wide, self._drawn, self._fit, self._pad = None, False, False, "pen", None, (0, 0, 0, 0)
        self._size_copy = False
        v.marco_flota = self.working() or self.flat() is not None
        self.add_tasks([t and (t[0], tr(t[1]), tr(t[2]), t[3], None) for t in self.specs])
        was = (v.gl_key, v.gl_left.isVisibleTo(v), v.gl_right.isVisibleTo(v))
        self._undo.append(lambda: self._old_panels(v, was))              # lo último: los paneles, como estaban
        row = v.gl_left.parentWidget().layout()
        rail = next(it.layout().itemAt(0).widget() for it in (row.itemAt(i) for i in range(row.count())) if it.layout() is not None)
        bar = v.page_strip.parentWidget()
        for w in (rail, v.gl_left, v.gl_right, v.gl_bottom, bar, v.tools_col, v.hint_bar, v.gl_pagebtns, v.gl_hint, v.gl_new_size):
            self.hide_for_now(w)
        self.put(v.gl_left, "setVisible", self._left)
        self.put(v.gl_right, "setVisible", lambda on: on and self.ready and self.open("layers"))
        self.put(v.tools_col, "setVisible", lambda on: on and self.ready and self.working() and self.open("draw"))
        for w in (v.hint_bar, v.gl_pagebtns):
            self.put(w, "setVisible", lambda _on: None)
        self.put(v.gl_hint, "show", lambda: None)
        self.put(GL, "show_pages", lambda _v, on=None: self.press("pages") if on is None else on and self.open("pages"))
        self._library()
        self._own_pages()
        self._layers()
        self._refs()
        self._near()
        self._canvas()
        self.ready = True
        if self.fc.shell.s.value(self._key("open"), "") in PAGES and self.working():
            self.open(self.fc.shell.s.value(self._key("open"), ""))

    @staticmethod
    def _old_panels(v, was) -> None:
        key, left, right = was
        GL.select(v, key, open_=left) if v.root_stack.currentWidget() is v.editor else GL.toggle_left(v, left, remember=False)
        GL.toggle_right(v, right, remember=False)

    def _library(self) -> None:
        """Las bibliotecas de siempre (`view.tabs`), con lo que les falta debajo."""
        v, box = self.view, self.panel.box
        self.photo_tabs = QWidget()
        h = QHBoxLayout(self.photo_tabs)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        self.photo_btn = {}
        for k, text in (("photos", tr("De la carpeta")), ("uploads", tr("Subidas"))):
            b = self.photo_btn[k] = QPushButton(text)
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=k: self._photo_page(k))
            h.addWidget(b)
        box.addWidget(self.photo_tabs)
        self.lib = v.gl_left.layout().itemAt(1).widget()
        self.take(self.lib)
        self.lib.show()
        box.addWidget(self.lib, 1)
        for cb in v.tabs.findChildren(QComboBox):
            self._slim(cb)
        was = [(w, w.sizePolicy()) for w in (v.tabs.widget(i) for i in range(v.tabs.count()))]
        self._undo.append(lambda: [w.setSizePolicy(p) for w, p in was])
        s = v.styles.list                                                 # Estilos: en rejilla, con el nombre entero
        keep = (s.isWrapping(), s.gridSize(), s.iconSize(), s.minimumHeight(), s.maximumHeight(), s.horizontalScrollBarPolicy(), s.verticalScrollBarPolicy())

        def back():
            s.setWrapping(keep[0])
            s.setGridSize(keep[1])
            s.setIconSize(keep[2])
            s.setMinimumHeight(keep[3])
            s.setMaximumHeight(keep[4])
            s.setHorizontalScrollBarPolicy(keep[5])
            s.setVerticalScrollBarPolicy(keep[6])
        self._undo.append(back)
        s.setWrapping(True)
        s.setIconSize(QSize(112, 112))
        s.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        s.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        s.model().rowsInserted.connect(self.soon.start)
        self._undo.append(lambda: s.model().rowsInserted.disconnect(self.soon.start))
        self.foot = {}
        for key, items in FOOT.items():
            self.foot[key] = self._buttons(items)
            box.addWidget(self.foot[key])
        w = self.foot["draw"] = QWidget()
        g = QGridLayout(w)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(6)
        for n, (text, b) in enumerate(((tr("Relleno al dibujar"), v.fill_btn), (tr("Contorno al dibujar"), v.stroke_btn))):
            g.addWidget(QLabel(text), n, 0)
            self.take(b)
            g.addWidget(b, n, 1, Qt.AlignRight)
        g.addWidget(QLabel(tr("Combinar lo elegido")), 2, 0, 1, 2)
        self.path_btn = []
        for n, (k, text) in enumerate(G.PATHFINDER.items()):
            b = QPushButton(tr(text.split()[0]))
            b.setToolTip(tr("Buscatrazos: {n}").format(n=tr(text)))
            b.clicked.connect(lambda _=False, k=k: _go(P + "pathfinder." + k))
            g.addWidget(b, 3 + n // 2, n % 2)
            self.path_btn.append(b)
        box.addWidget(w)

    def _slim(self, cb) -> None:
        pol, n = cb.sizeAdjustPolicy(), cb.minimumContentsLength()
        cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        cb.setMinimumContentsLength(4)
        self._undo.append(lambda: (cb.setSizeAdjustPolicy(pol), cb.setMinimumContentsLength(n)))

    def _buttons(self, items, cols: int = 2) -> QWidget:
        w = QWidget()
        g = QGridLayout(w)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(6)
        n = 0
        for text, aid in items:
            b = QPushButton(text)
            b.setToolTip(text)
            b.setProperty("aid", aid)
            b.clicked.connect(lambda _=False, a=aid: self.open(a) if a in PAGES else _go(a))
            wide = cols == 1 or len(text) > 18
            n += n % cols if wide else 0
            g.addWidget(b, n // cols, n % cols, 1, cols if wide else 1)
            n += cols if wide else 1
        return w

    def _page(self, key: str):
        """Una página propia del panel, que se desplaza si no cabe."""
        sc = self.own[key] = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 7, 0)
        lay.setSpacing(8)
        sc.setWidget(w)
        self.panel.box.addWidget(sc, 1)
        return lay

    def _own_pages(self) -> None:
        import graphics_textfx as TFX
        v, self.own = self.view, {}
        # Fondo
        lay = self._page("bg")
        lay.addWidget(QLabel(tr("Color de la página")))
        self.bg_btn = ColorButton(v.d.get("bg", "#FFFFFF"), False, v.design_colors)
        self.bg_btn.setAccessibleName(tr("Color de la página"))
        self.bg_btn.changed.connect(self.set_bg)
        lay.addWidget(self.bg_btn)
        lay.addWidget(QLabel(tr("Los colores del diseño y de tu marca")))
        self.bg_grid = QGridLayout()
        self.bg_grid.setSpacing(6)
        lay.addLayout(self.bg_grid)
        lay.addStretch(1)
        # Efectos
        lay = self._page("fx")
        self.fx_note = QLabel()
        self.fx_note.setWordWrap(True)
        lay.addWidget(self.fx_note)
        self.fx_box = {}
        for key, name, items in (("image", "Foto", FX_PHOTO), ("text", "Texto", FX_TEXT)):
            lay.addWidget(self._head(name))
            self.fx_box[key] = self._buttons(items)
            lay.addWidget(self.fx_box[key])
        lay.addWidget(self._head("Efectos de texto"))
        w = self.fx_box["textfx"] = QWidget()
        g = QGridLayout(w)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(6)
        self.fx_btn = {}
        for n, (k, fx) in enumerate(TFX.FX.items()):
            b = self.fx_btn[k] = QPushButton(tr(fx[0]))
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=k: (_go("graphics.textfx." + k), self.sync()))
            g.addWidget(b, n // 2, n % 2)
        lay.addWidget(w)
        lay.addWidget(self._head("Los dos"))
        self.fx_box["any"] = self._buttons(FX_ANY)
        lay.addWidget(self.fx_box["any"])
        lay.addStretch(1)
        # Medida
        lay = self._page("size")
        h = QHBoxLayout()
        h.setSpacing(6)
        self.size_btn = []
        for copy, text in ((False, tr("Cambiar este")), (True, tr("Hacer una copia"))):
            b = QPushButton(text)
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, c=copy: self._copy(c))
            h.addWidget(b)
            self.size_btn.append(b)
        lay.addLayout(h)
        self.sizes = QListWidget()
        self.sizes.setAccessibleName(tr("Medidas"))
        self.sizes.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.sizes.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.sizes.setMouseTracking(True)
        self.size_now = -1
        self.sizes.setItemDelegate(SizeRow(self))
        for group in G.PRESET_GROUPS:
            it = QListWidgetItem(tr(group), self.sizes)
            it.setFlags(Qt.NoItemFlags)
            it.setForeground(QColor(T.MUTED))
            for g_, name, w_, h_, unit in G.PRESETS:
                if g_ == group:
                    it = QListWidgetItem(name, self.sizes)
                    it.setData(Qt.UserRole, name)
                    text = f"{w_:g} × {h_:g} {unit}".replace(".", ",")
                    it.setData(Qt.UserRole + 1, (w_, h_, text))
                    it.setData(Qt.AccessibleTextRole, f"{name}, {text}")
                    it.setToolTip(f"{name} · {text}")
        self.sizes.itemClicked.connect(lambda it: self.resize(it.data(Qt.UserRole)))
        self.sizes.itemActivated.connect(lambda it: self.resize(it.data(Qt.UserRole)))
        lay.addWidget(self.sizes, 1)
        # Versiones y Serie: las bandas de siempre, puestas en columna
        self.none = {}
        for key, band, items, text in (("versions", v.version_strip, VERSIONS, "Este diseño no tiene otras versiones todavía."),
                                       ("series", v.series_band, SERIES, "Lo que cambies a mano en un cartel de la serie se avisa aquí.")):
            lay = self._page(key)
            note = self.none[key] = QLabel(tr(text))
            note.setWordWrap(True)
            lay.addWidget(note)
            self.take(band)
            self._stack(band)
            lay.addWidget(band)
            lay.addWidget(self._buttons(items, 1))
            lay.addStretch(1)
        # Animar
        lay = self._page("anim")
        self.anim_note = QLabel()
        self.anim_note.setWordWrap(True)
        lay.addWidget(self.anim_note)
        g = QGridLayout()
        g.setSpacing(6)
        self.anim_btn = {}
        for n, (k, text) in enumerate(G.ANIMS.items()):
            b = self.anim_btn[k] = QPushButton(tr(text))
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=k: self.animate(k))
            g.addWidget(b, n // 2, n % 2)
        lay.addLayout(g)
        h = QHBoxLayout()
        h.addWidget(QLabel(tr("Duración de la página")), 1)
        self.dur_text = QLabel()
        h.addWidget(self.dur_text)
        lay.addLayout(h)
        self.dur = QSlider(Qt.Horizontal)
        self.dur.setRange(1, 40)                                          # de medio en medio segundo
        self.dur.setAccessibleName(tr("Duración de la página"))
        self.dur.valueChanged.connect(self._dur_said)
        self.dur.sliderReleased.connect(self._dur_done)
        lay.addWidget(self.dur)
        b = QPushButton(tr("Ver la animación  ▶"))
        b.clicked.connect(lambda _=False: v.preview_animation())
        lay.addWidget(b)
        lay.addStretch(1)
        # Páginas
        lay = self._page("pages")
        s = v.page_strip
        low, high, wrap, hp, vp = s.minimumHeight(), s.maximumHeight(), s.isWrapping(), s.horizontalScrollBarPolicy(), s.verticalScrollBarPolicy()
        self.take(s)
        self._undo.append(lambda: (s.setMinimumHeight(low), s.setMaximumHeight(high), s.setWrapping(wrap), s.setHorizontalScrollBarPolicy(hp),
                                   s.setVerticalScrollBarPolicy(vp)))
        s.setMinimumHeight(120)
        s.setMaximumHeight(16777215)
        s.setWrapping(True)
        s.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        s.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        s.show()
        lay.addWidget(s, 1)
        g = QGridLayout()
        g.setSpacing(6)
        self.page_btn = {}
        for n, (text, op, tip) in enumerate((("Añadir", "add", "Página nueva en blanco detrás de esta"), ("Duplicar", "dup", "Duplicar esta página"),
                                             ("Borrar", "del", "Eliminar esta página"), ("Antes", "left", "Mover la página antes"),
                                             ("Después", "right", "Mover la página después"))):
            b = self.page_btn[op] = QPushButton(tr(text))
            b.setToolTip(tr(tip))
            b.clicked.connect(lambda _=False, op=op: v.page_op(op))
            g.addWidget(b, n // 3, n % 3)
        b = QPushButton(tr("Todas…"))
        b.setToolTip(tr("Todas las páginas en cuadrícula, para ordenarlas arrastrando (Ctrl+Mayús+P)"))
        b.clicked.connect(lambda _=False: v.show_page_grid())
        g.addWidget(b, 1, 2)
        lay.addLayout(g)
        lay.addWidget(QLabel(tr("Notas de esta página (no se exportan)")))
        self.notes = QPlainTextEdit()
        self.notes.setAccessibleName(tr("Notas de esta página"))
        self.notes.setPlaceholderText(tr("Ideas, textos pendientes, qué pidió el cliente…"))
        self.notes.setFixedHeight(76)
        self.notes.installEventFilter(self)
        lay.addWidget(self.notes)

    def _head(self, text: str) -> QLabel:
        q = QLabel(tr(text).upper())                                       # como los de las bibliotecas
        q.setObjectName("blockTitle")
        return q

    def _stack(self, band) -> None:
        """Una banda ancha, en columna: caben en el panel sin hacer otras."""
        todo, out = [band.layout()], []
        while todo:
            lay = todo.pop()
            for i in range(lay.count()):
                it = lay.itemAt(i)
                sub = it.layout() or (it.widget().layout() if it.widget() is not None else None)
                if sub is not None:
                    todo.append(sub)
            if isinstance(lay, QBoxLayout) and lay.direction() == QBoxLayout.LeftToRight:
                out.append(lay)
                lay.setDirection(QBoxLayout.TopToBottom)
        texts = [(q, q.wordWrap()) for q in band.findChildren(QLabel)]
        for q, _w in texts:
            q.setWordWrap(True)
        self._undo.append(lambda: ([x.setDirection(QBoxLayout.LeftToRight) for x in out], [q.setWordWrap(w) for q, w in texts]))

    def _layers(self) -> None:
        """Las capas y, debajo, las propiedades de lo elegido: las dos pestañas de siempre, a la vez."""
        v = self.view
        w = self.own["layers"] = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        tabs = v.right_tabs
        props, layers = tabs.widget(0), tabs.widget(1)
        names, cur = (tabs.tabText(0), tabs.tabText(1)), tabs.currentIndex()
        tabs.removeTab(1)
        tabs.removeTab(0)

        def back():
            for x, name in ((props, names[0]), (layers, names[1])):
                lay.removeWidget(x)
                tabs.addTab(x, name)
            tabs.setCurrentIndex(cur)
        self._undo.append(back)
        lay.addWidget(layers, 2)
        lay.addWidget(self._head("Propiedades"))
        lay.addWidget(props, 3)
        layers.show()
        props.show()
        self.put(tabs, "setCurrentIndex", lambda _i: self.ready and self.open("layers"))
        self.panel.box.addWidget(w, 1)

    def _refs(self) -> None:
        v = self.view
        page = self.own["refs"] = QWidget()
        page.setObjectName("mcRefs")
        rv = QVBoxLayout(page)
        rv.setContentsMargins(0, 0, 0, 0)
        self.take(v.refs)
        rv.addWidget(v.refs)
        v.refs.show()
        self.panel.box.addWidget(page, 1)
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

    def _near(self) -> None:
        """La barra de lo elegido: la de contexto de siempre (`graphics_layout.build_ctx`), corta y a su lado."""
        v, tb = self.view, self.view.taskbar
        g = self.near = Group(v, tr("Lo elegido"))
        g.setObjectName("mcNear")
        g.cut = 14
        h = QHBoxLayout(g)
        h.setContentsMargins(6, 4, 6, 4)
        h.setSpacing(4)
        self.take(tb)
        self._undo.append(lambda tall=tb.minimumHeight(): tb.setFixedHeight(tall))
        h.addWidget(tb)
        self.b_wide = QPushButton("···")
        self.b_wide.setObjectName("mcSmall")
        self.b_wide.setCheckable(True)
        self.b_wide.setToolTip(tr("Todo lo demás: posición, transparencia, bloquear, espaciado…"))
        self.b_wide.setAccessibleName(tr("Más opciones de lo elegido"))
        self.b_wide.toggled.connect(self._widen)
        h.addWidget(self.b_wide)
        self.extra.append(g)
        old = tb.update_for

        def update(sel):
            if [e.get("id") for e in sel] != [e.get("id") for e in tb.sel or []]:
                self._wide = False
            old(sel)
            self._trim(sel)
            self.soon.start()
        self.put(tb, "update_for", update)
        self._undo.append(lambda: QTimer.singleShot(0, tb, lambda: tb.update_for(v.selected())))
        update(v.selected())

    def _canvas(self) -> None:
        v, c = self.view, self.view.canvas
        self.put(c, "fit", self.fit_page)
        self.put(c, "set_zoom", self.set_zoom)
        hp, vp = c.horizontalScrollBarPolicy(), c.verticalScrollBarPolicy()
        c.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)             # el lienzo va por debajo de los paneles: se mueve con la rueda o la mano
        c.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._undo.append(lambda: (c.setHorizontalScrollBarPolicy(hp), c.setVerticalScrollBarPolicy(vp)))
        self.put(GC, "ACCENT", GC.ACCENT)
        self.put(GC, "VC", {**GC.VC, "canvas": T.BG})                     # el mismo fondo que hay detrás de las barras
        c.viewport().installEventFilter(self)
        c.installEventFilter(self)
        v.root_stack.currentChanged.connect(self._screen)
        v.flat_room = self.flat_room
        self._undo.append(lambda: setattr(v, "flat_room", None))
        self._undo.append(lambda: (c.removeEventFilter(self), c.viewport().removeEventFilter(self), v.root_stack.currentChanged.disconnect(self._screen)))
        for name in ("commit", "refresh_pages", "goto_page", "load_design", "set_tool", "refresh_layers"):
            fn = getattr(v, name)

            def wrap(*a, _fn=fn, **k):
                out = _fn(*a, **k)
                self.soon.start()
                return out
            self.put(v, name, wrap)
        self._undo.insert(0, lambda: QTimer.singleShot(0, c, c.fit))      # al apagar: la página, otra vez centrada

    # ------------------------------------------------------------ dónde está
    def _screen(self, *_a) -> None:
        self.view.marco_flota = self.working() or self.flat() is not None
        QTimer.singleShot(0, self, self.fc.refresh)

    def working(self) -> bool:
        return self.view.root_stack.currentWidget() is self.view.editor

    def showing(self) -> bool:
        return self.working() and super().showing()

    # ------------------------------------------------------------ valores
    def value(self, key: str) -> str:
        v = self.view
        d = v.d
        els = d.get("elements") or []
        if key == "text":
            sel = [e for e in v.selected() if e["type"] == "text"]
            return (G.text_font(sel[0]).family() if sel else "") or FT.DASH
        if key == "photos":
            return str(sum(1 for p in d.get("pages") or [] for e in (els if p is d["pages"][d.get("page", 0)] else p["elements"])
                           if e.get("type") == "image" and e.get("path")) or FT.DASH)
        if key == "draw":
            from graphics_style import TOOL_NAMES
            return tr(TOOL_NAMES.get(self._drawn, ""))
        if key == "brand":
            b = d.get("brand")
            return (b.get("name") if isinstance(b, dict) else "") or tr("Sin marca")
        if key == "bg":
            return str(d.get("bg", "#FFFFFF"))[:7].upper()
        if key == "fx":
            import graphics_textfx as TFX
            sel = v.selected()
            k = (sel[0].get("tfx") or {}).get("type") if sel else ""
            return tr(TFX.FX[k][0]) if k in TFX.FX and k != "none" else FT.DASH
        if key == "size":
            mm = d.get("unit") == "mm"
            return " × ".join(f"{G.px_to_mm(d[k], d.get('dpi', 300)) if mm else d[k]:.0f}" for k in ("w", "h"))
        if key == "versions":
            return str(1 + len(d.get("versions") or []))
        if key == "series":
            s = v.series_band.series
            return str(len(s[0]["items"])) if s else FT.DASH
        if key == "anim":
            return self._secs(G.page_duration(GL._page(v)))
        if key == "pages":
            return tr("{a} de {n}").format(a=d.get("page", 0) + 1, n=len(d.get("pages") or [1]))
        if key == "layers":
            return str(len(els) or FT.DASH)
        return ""

    def short(self, key: str, value: str) -> str:
        """Junto al dibujo, las cifras; la letra, la marca, el color y la herramienta, en la ayuda."""
        return "" if key in ("text", "draw", "brand", "bg", "fx") else value

    @staticmethod
    def _secs(x: float) -> str:
        return f"{x:g} s".replace(".", ",")

    def is_on(self, key: str) -> bool:
        if key == "more":
            return self._menu is not None
        if key == "select":                               # sin otra tarea abierta, lo que haces es elegir
            return self.at in ("", "layers", "pages", "refs")
        return key not in ("layers", "pages") and {"mine": "templates", "sizes": "templates"}.get(self.at, self.at) == key

    # ------------------------------------------------------------ pulsar
    def press(self, key: str) -> None:
        v = self.view
        if key == "select":
            v.set_tool("select")
            if self.at not in ("", "layers", "pages"):
                self.open("layers") if self.pinned() else self.close()
        elif key == "preview":
            v.preview_animation()
        elif key == "more":
            self.more_menu(self.bt["more"])
        elif self.at == key:
            self.close()
            if key == "draw":
                v.set_tool("select")
        else:
            if key == "draw":
                v.set_tool(self._drawn)
            elif v.canvas.tool in DRAW:
                v.set_tool("select")
            self.open(key)
        self.sync()

    def open(self, key: str) -> None:
        v = self.view
        if v.root_stack.currentWidget() is not v.editor:
            v.root_stack.setCurrentWidget(v.editor)
        lib = key in TABS
        self.lib.setVisible(lib)
        self.photo_tabs.setVisible(key == "photos")
        for k, w in self.foot.items():
            w.setVisible(k == key)
        for k, w in self.own.items():
            w.setVisible(k == key)
        if lib:
            self._busy = True
            GL.select(v, "uploads" if key == "photos" and self.photo_btn["uploads"].isChecked() else TABS[key])
            self._busy = False
            for i in range(v.tabs.count()):                                # la página más alta o más ancha no manda sobre las demás
                w = v.tabs.widget(i)
                w.setSizePolicy(*(2 * [QSizePolicy.Preferred if i == v.tabs.currentIndex() else QSizePolicy.Ignored]))
            if key == "photos" and not self.photo_btn["uploads"].isChecked():
                self.photo_btn["photos"].setChecked(True)
        elif key == "versions":
            v.version_strip.refresh()
        elif key == "series":
            v.series_band.refresh()
        super().open(key)
        if key == "mine":                                                  # al ensancharse se colocan de nuevo y quedaba empezada
            QTimer.singleShot(60, v.mine, v.mine.scrollToTop)
        self.fc.shell.s.setValue(self._key("open"), key)

    def close(self) -> None:
        super().close()
        self.fc.shell.s.setValue(self._key("open"), "")

    def _left(self, on: bool) -> None:
        """Graphics abre o pliega su panel de siempre (Ventana, Ctrl+K, «Estilos», tocar el fondo…)."""
        if self._busy or not self.ready:
            return
        if on:
            k = self.view.gl_key
            if k in ("photos", "uploads"):
                for x, b in self.photo_btn.items():
                    b.setChecked(x == k)
            self.open(KEY_OF.get(k, k))
        elif not self.pinned() and self.at in TABS:
            self.close()

    def _photo_page(self, key: str) -> None:
        for k, b in self.photo_btn.items():
            b.setChecked(k == key)
        self.open("photos")

    # ------------------------------------------------------------ lo que hacen las páginas
    def set_bg(self, c: str) -> None:
        v = self.view
        v.d["bg"] = c
        v.canvas.resetCachedContent()
        v.canvas.viewport().update()
        v.commit(coalesce="bg")

    def _copy(self, on: bool) -> None:
        self._size_copy = on
        self.sync()

    def resize(self, name) -> None:
        same = bool(name) and not self._size_copy and G.size_label(G.design_from_preset(name)) == G.size_label(self.view.d)
        if name and not same:                              # un doble clic pide la medida dos veces
            (self.view.copy_resized if self._size_copy else self.view.resize_design)(name)
            self._size_copy = False
            self.soon.start()

    def animate(self, k: str) -> None:
        self.view.taskbar._apply("anim", k)
        self.view.taskbar.update_for(self.view.selected())
        self.sync()

    def _dur_said(self, n: int) -> None:
        self.dur_text.setText(self._secs(n / 2))
        if not self.dur.isSliderDown() and not self.dur.signalsBlocked():
            self._dur_done()

    def _dur_done(self) -> None:
        GL._set_dur(self.view, self.dur.value() / 2)

    def _save_note(self) -> None:
        pg, text = self._note_of, self.notes.toPlainText().strip()
        if pg is None or text == (pg.get("notes") or ""):
            return
        if text:
            pg["notes"] = text
        else:
            pg.pop("notes", None)
        self.view.commit()

    _note_of = None
    _hole_w = 0

    def _fill_page(self) -> None:
        """Lo que enseña la página abierta, al día."""
        v, d, key = self.view, self.view.d, self.at
        sel = v.selected()
        kinds = {e["type"] for e in sel}
        if key == "bg":
            self.bg_btn.set(d.get("bg", "#FFFFFF"))
            cols = [c for c in dict.fromkeys([*(c for c in v.brand.get("colors") or [] if isinstance(c, str)), *v.design_colors()])][:15]
            if cols != getattr(self, "_cols", None):
                self._cols = cols
                while self.bg_grid.count():
                    self.bg_grid.takeAt(0).widget().deleteLater()
                for n, c in enumerate(cols):
                    b = QPushButton()
                    b.setToolTip(c)
                    b.setAccessibleName(c)
                    b.setStyleSheet(f"background: {c[:7]}; border: 1px solid {T.EDGE_HOVER};")
                    b.clicked.connect(lambda _=False, c=c: (self.set_bg(c), self.sync()))
                    self.bg_grid.addWidget(b, n // 5, n % 5)
                self.own["bg"].widget().adjustSize()
                QTimer.singleShot(0, self.panel, self.place)                    # el panel crece hasta enseñarlos todos
        elif key == "fx":
            self.fx_note.setText(tr("Elige en la página la foto o el texto que quieres cambiar.") if not sel else "")
            self.fx_note.setVisible(not sel)
            self.fx_box["image"].setEnabled("image" in kinds)
            for k in ("text", "textfx"):
                self.fx_box[k].setEnabled("text" in kinds)
            self.fx_box["any"].setEnabled(len(sel) == 1)
            cur = (sel[0].get("tfx") or {}).get("type") or "none" if "text" in kinds else ""
            for k, b in self.fx_btn.items():
                b.setChecked(k == cur)
        elif key == "size":
            for b, on in zip(self.size_btn, (not self._size_copy, self._size_copy)):
                b.setChecked(on)
            now = (round(d["w"]), round(d["h"]))
            found = -1
            for i in range(self.sizes.count()):
                it = self.sizes.item(i)
                name = it.data(Qt.UserRole)
                if name:
                    p = G.design_from_preset(name)
                    if (round(p["w"]), round(p["h"])) == now and found < 0:
                        found = i
            if self.size_now != found:
                self.size_now = found
                self.sizes.viewport().update()
        elif key == "versions":
            import graphics_versions as GV
            some, on = bool(GV.stored(d).get("versions")), GV.active(d) is not GV.MAIN
            self.none[key].setVisible(not some)
            self._can(key, {"versions_export": some, "version_main": on, "version_update": on or bool(some and GV.behind(d))})
        elif key == "series":
            some = bool(v.series_band.series)
            self.none[key].setVisible(v.series_band.isHidden())
            self._can(key, {"series_apply_all": some, "series_back": some, "series_versions": some,
                            "series_versions_undo": bool(some and getattr(v, "_series_versions_step", None))})
        elif key == "anim":
            self.anim_note.setText(tr("Cómo entra lo elegido") if sel else tr("Elige en la página lo que quieres animar."))
            for k, b in self.anim_btn.items():
                b.setEnabled(bool(sel))
                b.setChecked(bool(sel) and (sel[0].get("anim") or "") == k)
            if not self.dur.isSliderDown():
                self.dur.blockSignals(True)
                self.dur.setValue(round(G.page_duration(GL._page(v)) * 2))
                self.dur.blockSignals(False)
                self.dur_text.setText(self._secs(G.page_duration(GL._page(v))))
        elif key == "pages":
            pg, n = GL._page(v), len(d["pages"])
            if pg is not self._note_of or not self.notes.hasFocus():
                self._note_of = pg
                if self.notes.toPlainText().strip() != (pg.get("notes") or ""):
                    self.notes.setPlainText(pg.get("notes") or "")
            i = d.get("page", 0)
            for op, on in (("del", n > 1), ("left", i > 0), ("right", i < n - 1)):
                self.page_btn[op].setEnabled(on)
        elif key == "draw":
            for b in self.path_btn:
                b.setEnabled(len(sel) > 1)

    # ------------------------------------------------------------ la barra de lo elegido
    def _can(self, key: str, on: dict) -> None:
        """Lo que ahora no tiene nada que hacer, apagado."""
        for b in self.own[key].findChildren(QPushButton):
            k = str(b.property("aid") or "").rsplit(".", 1)[-1]
            if k in on:
                b.setEnabled(on[k])

    def _trim(self, sel) -> None:
        """Deja a la vista lo de cada día; «···» enseña lo demás."""
        tb, v = self.view.taskbar, self.view
        self._items = []
        if not sel:
            return
        kinds = {e["type"] for e in sel}
        many = len(sel) > 1
        kind = "text" if kinds == {"text"} else "many" if many else next(iter(kinds))
        if kind == "image" and sel[0].get("path"):
            b = tb._b(tr("Cambiar"), lambda: v.change_photo(sel[0]), tr("Otra foto en el mismo sitio"))
            tb.h.removeWidget(b)
            tb.h.insertWidget(5, b)
        if kind == "vector" and sel[0].get("link"):
            for text, aid in ((tr("Editar en VECTOR"), P + "edit_in_vector"), (tr("Actualizar desde VECTOR"), P + "update_vector")):
                tb._b(text, lambda a=aid: _go(a))
        if many and kinds == {"text"}:
            tb._b(tr("Agrupar"), lambda: _go(P + "group"), tr("Agrupar (Ctrl+G)"))
        short, seen = SHORT.get(kind, SHORT["shape"]) + (("Posición", "Agrupar") if many else ()), 0
        for i in range(tb.h.count()):
            w = tb.h.itemAt(i).widget()
            if w is None:
                continue
            text = w.text() if isinstance(w, (QPushButton, QToolButton)) else ""
            keep = isinstance(w, (QFontComboBox, QLineEdit)) or text in short or text in (tr("Cambiar"), tr("Editar en VECTOR"), tr("Actualizar desde VECTOR"))
            if isinstance(w, ColorButton) and seen < 2:
                seen, keep = seen + 1, True
                w.setText("")
                w.setFixedSize(38, {"touch": 38, "pen": 30}.get(self.fc.mode, 28))
            self._items.append((w, keep))
        self._widen(self._wide)

    def _widen(self, on: bool) -> None:
        self._wide = on
        self.b_wide.blockSignals(True)
        self.b_wide.setChecked(on)
        self.b_wide.blockSignals(False)
        for w, keep in self._items:
            w.setVisible(keep or on)
        hole, tb = getattr(self, "hole", None), self.view.taskbar
        if hole is not None and not on:                                    # en un hueco estrecho, lo último se queda en «···»
            for w, keep in reversed(self._items):
                tb.h.activate()
                if self._near_w() <= hole.width() - 8:
                    break
                w.hide()
        self.place_near()

    def _near_w(self) -> int:
        return self.view.taskbar.h.sizeHint().width() + 4 + self.b_wide.sizeHint().width() + 20

    def place_near(self) -> None:
        """Encima de lo elegido; si no cabe, debajo. Nunca detrás del panel ni de las barras."""
        v, g = self.view, self.near
        hole = getattr(self, "hole", None)
        items = v.canvas.sc.selectedItems() if hole is not None and self.showing() and not self.solo else []
        c = v.canvas
        if not items or c.cropping is not None or v.canvas.tool == "pen":
            g.hide()
            return
        off = c.viewport().mapTo(v, QPoint(0, 0)) + (QPoint(0, 0) if self.host is v else v.mapTo(self.host, QPoint(0, 0)))

        def seen(it) -> QRect:                                              # lo que se ve de cada uno, sin sus asas
            el = it.el
            return c.mapFromScene(it.mapRectToScene(QRectF(0, 0, el["w"], el["h"]))).boundingRect().translated(off)
        box = QRect()
        for it in items:
            box = box.united(seen(it))
        tb = v.taskbar
        tb.h.activate()
        w = min(self._near_w(), hole.width() - 8)
        h = max(tb.height(), self.b_wide.sizeHint().height()) + 8
        x = max(hole.left() + 4, min(box.center().x() - w // 2, hole.right() - w - 4))
        up = 30 if len(items) == 1 else 12                                 # el asa de girar va encima
        page = v.d["w"] * v.d["h"]
        rest = [seen(it) for it in c.sc.items() if hasattr(it, "el") and not it.isSelected() and it.isVisible() and it.el["w"] * it.el["h"] < .6 * page]
        rest = [q for q in rest if q.width() > 0 and q.height() > 0 and not q.contains(box)]
        at = near_spot(box, hole, rest, w, h, up) or QRect(x, hole.top() + 4, w, h)
        if g.geometry() != at:
            g.setGeometry(at)
        if g.isHidden():
            g.show()
            g.stackUnder(self.panel)

    # ------------------------------------------------------------ colocar
    def title(self, key: str) -> str:
        return tr(PAGES[key])

    @property
    def PIN(self) -> bool:                                 # de fábrica, fijado si sobra sitio
        return self.fc.root.width() >= 1600

    def width_of(self, key: str) -> int:
        if key == "refs":
            return self.view.refs.width() + 24
        return 370 if key == "layers" else 360 if self.fc.mode == "touch" else 336

    def need_h(self, w: int) -> int:
        sc = self.own.get(self.at)
        if self.at in ("bg", "fx", "versions", "series", "anim"):
            body = sc.widget()
            body.layout().activate()
            lay = body.layout()
            n = lay.heightForWidth(w - 30) if lay.hasHeightForWidth() else lay.sizeHint().height()
            return max(n, lay.sizeHint().height()) + self.panel.head.sizeHint().height() + 46
        if self.at == "text":
            body = self.view.tabs.currentWidget().layout()
            return max(body.heightForWidth(w - 40), body.sizeHint().height()) + self.panel.head.sizeHint().height() + 70
        head = self.panel.head.sizeHint().height() + 46
        if self.at == "styles":
            s = self.view.styles.list
            cell = QSize((w - 46) // 2, 124)
            if s.gridSize() != cell:
                s.setGridSize(cell)
            tall = cell.height() * max(1, -(-s.count() // 2)) + 8
            if s.minimumHeight() != tall:
                s.setFixedHeight(tall)
            return head + tall + 134
        if self.at == "brand":
            body = self.view.tabs.currentWidget()
            body = body.widget() if isinstance(body, QScrollArea) and body.widget() else body
            return head + body.sizeHint().height() + 40
        if self.at == "pages":
            s = self.view.page_strip
            g = s.gridSize() if s.gridSize().isValid() and s.gridSize().width() > 0 else QSize(s.sizeHintForColumn(0) + 12, s.sizeHintForRow(0) + 12)
            rows = -(-s.count() // max(1, (w - 40) // max(1, g.width())))
            return head + max(120, rows * g.height() + 12) + 214
        if self.at == "photos" and not (self.view.uploads if self.photo_btn["uploads"].isChecked() else self.view.photos).count():
            return head + 260
        if self.at == "refs" and not self.view.refs.visible_items():
            return head + 530
        return 2000

    def flat(self):
        """«Convertir un cartel en diseño», si es lo que se ve: llega a los bordes, con sus propios grupos (`flat_poster_ui`)."""
        p = getattr(self.view, "flat_page", None)
        return p if p is not None and self.view.root_stack.currentWidget() is p else None

    def flat_room(self) -> None:
        p = self.flat()
        if p is not None:
            d = self.area()
            d["host"] = self.host
            p.room(d, self.fc if self.host is not self.view and not self.tucked else None)

    def place(self) -> None:
        if self.ready:
            super().place()
            self.flat_room()

    def lay_extra(self, d: dict, show: bool, m: list) -> None:
        if not self.ready:
            return
        v, r = self.view, d["r"]
        top = d["top"] + (self.sel.height() + 4 if self.host is v and self.sel is not None and self.sel.y() < v.height() // 2 else 0)
        off = QPoint(0, 0) if self.host is v else v.mapTo(self.host, QPoint(0, 0))
        c = QRect(v.canvas.mapTo(v, QPoint(0, 0)) + off, v.canvas.size())
        a, b = r.left() + max(m[0], d["left"] - r.left()), r.right() + 1 - m[2]
        self.hole = QRect(a, top, max(1, b - a), max(1, d["floor"] - top))
        pad = (max(0, a - c.left()), max(0, top - c.top()), max(0, c.right() + 1 - b), max(0, c.bottom() + 1 - d["floor"])) if show else (0, 0, 0, 0)
        if self.hole.width() != self._hole_w:
            self._hole_w = self.hole.width()
            self._widen(self._wide)
        m[:] = [0, 0, 0, 0]                                                # el lienzo sigue llegando a los bordes
        if pad != self._pad:
            same = self._fit is None or self._fit == self._where()
            self._pad = pad
            if same:
                self.fit_page()
        self.place_near()

    def _where(self) -> tuple:
        c = self.view.canvas
        return (round(c.transform().m11(), 5), c.horizontalScrollBar().value(), c.verticalScrollBar().value())

    def _center(self) -> None:
        """El centro de la página, en el centro del hueco."""
        c, (l, t, r, b) = self.view.canvas, self._pad
        s, vw, vh = c.transform().m11(), c.viewport().width(), c.viewport().height()
        mid = c.page().center()
        c.centerOn(mid.x() + (vw / 2 - (l + vw - r) / 2) / s, mid.y() + (vh / 2 - (t + vh - b) / 2) / s)

    def fit_page(self) -> None:
        c, (l, t, r, b) = self.view.canvas, self._pad
        vw, vh, pg = c.viewport().width(), c.viewport().height(), c.page()
        gap = 0.06 if not any(self._pad) else 0.02
        m = max(pg.width(), pg.height()) * gap
        s = max(0.01, min(max(40, vw - l - r) / (pg.width() + 2 * m), max(40, vh - t - b) / (pg.height() + 2 * m)))
        c.resetTransform()
        c.scale(s, s)
        self._center()
        self._fit = self._where()
        self.view.zoom_changed()

    def set_zoom(self, z: float) -> None:
        c = self.view.canvas
        c.resetTransform()
        c.scale(z, z)
        self._center()
        self.view.zoom_changed()

    def sync(self) -> None:
        if self.ready and self.fc.on and not self.solo:
            tool = self.view.canvas.tool
            if tool in DRAW:
                self._drawn = tool
            self._fill_page()
        super().sync()

    def paint(self, tone: str) -> None:
        v = self.view
        GC.ACCENT = QColor(tone)
        hit = {"touch": 44, "pen": 36}.get(self.fc.mode, 34) - 2
        v.taskbar.setFixedHeight(max(46, hit + 10))
        for w, _keep in self._items:
            if isinstance(w, ColorButton):
                w.setFixedHeight(max(28, hit - 4))
        base = v.styleSheet() + FT.css(tone, self.fc.mode)
        self.panel.setStyleSheet(base + f"""
QWidget#mcPanel QLabel#blockTitle, QWidget#mcPanel QLabel#cardTitle, QWidget#mcPanel QLabel#sectionTitle, QWidget#mcPanel QLabel#noticeTitle {{
    {T.ui_css(T.UI_TITLE)} font-size: 13px; font-weight: 600; letter-spacing: 0; color: {T.TEXT_SOFT}; padding-top: 4px; }}
QWidget#mcPanel QPushButton {{ min-height: {hit}px; padding: 0 5px; font-size: 13px; }}
QWidget#mcPanel QPushButton#vcIcon {{ background: transparent; border-color: transparent; padding: 0; }}
QWidget#mcPanel QPushButton#gTextBtn {{ padding: 6px 12px; text-align: left; }}
QWidget#mcPanel QPushButton#glLink {{ background: transparent; border-color: transparent; color: {tone}; }}
QWidget#mcPanel QPushButton#seg {{ min-height: 44px; text-align: left; padding: 0 8px; }}
QWidget#mcPanel QPushButton#primary {{ background: {tone}; border-color: {tone}; color: {B.INK}; font-weight: 600; }}
QWidget#mcPanel QFrame#wsBand, QWidget#mcPanel QFrame#segBar {{ background: transparent; border: 0; }}
QWidget#mcPanel QListWidget {{ background: {T.SURFACE_2}; border: 0; border-radius: 9px; }}
QWidget#mcPanel QListWidget::item:selected {{ background: {T.SURFACE_4}; border: 1px solid {tone}; border-radius: 6px; }}
QWidget#mcPanel QPlainTextEdit {{ background: {T.SURFACE_2}; border: 1px solid {T.SURFACE_3}; border-radius: 9px; font-size: 14px; }}
QWidget#mcPanel QTabWidget {{ background: transparent; }}
""")
        self.near.setStyleSheet(v.styleSheet() + f"""
QWidget#mcNear QFrame#gCtx {{ background: transparent; border: 0; }}
QWidget#mcNear QPushButton, QWidget#mcNear QToolButton {{ {T.ui_css(T.UI_TEXT)} font-size: 14px; min-height: {max(28, hit - 4)}px; padding: 0 7px; border: 1px solid transparent;
    border-radius: 8px; background: transparent; color: {T.TEXT_STRONG}; }}
QWidget#mcNear QPushButton:hover, QWidget#mcNear QToolButton:hover {{ background: {T.SURFACE_3}; }}
QWidget#mcNear QPushButton:focus, QWidget#mcNear QToolButton:focus {{ border-color: {T.TEXT_STRONG}; }}
QWidget#mcNear QPushButton:checked {{ background: {tone}; color: {B.INK}; }}
QWidget#mcNear QToolButton::menu-indicator {{ image: none; }}
QWidget#mcNear QFontComboBox, QWidget#mcNear QLineEdit {{ min-height: {max(26, hit - 6)}px; font-size: 14px; }}
""")
        v.canvas.viewport().update()

    # ------------------------------------------------------------ menús
    def more_menu(self, b) -> None:
        m = QMenu(b)
        self.fill_more(m)
        self._menu = m
        b.set_on(True)
        up = m.sizeHint()
        m.exec(b.mapToGlobal(QPoint(b.width() + 8, 0) if self.pen_side() == "left" else QPoint(-up.width() - 8, 0) if self.pen_side()
                             else QPoint(0, -up.height() - 12)))
        self._menu = None
        self.soon.start()

    def fill_more(self, m: QMenu) -> None:
        """Lo que no está en la barra ni en los paneles. El menú Archivo de la P sigue teniéndolo todo."""
        v = self.view
        words = {t[0]: t[1] for t in self.specs if t}

        def add(text, fn, checked=None, menu=m):
            a = menu.addAction(tr(text), fn)
            if checked is not None:
                a.setCheckable(True)
                a.setChecked(bool(checked))
        for k in [t[0] for t in self.specs if t and t[0] in self.hidden]:
            add(words[k], lambda k=k: self.press(k), self.is_on(k))
        if self.hidden:
            m.addSeparator()
        for k, text in (("hand", "Mover la vista"), ("zoom", "Lupa")):
            add(text, lambda k=k: v.set_tool("select" if v.canvas.tool == k else k), v.canvas.tool == k)
        add("Referencias", lambda: self.press("refs"), self.at == "refs")
        add("Información de la capa", lambda: _go("graphics.window.layer_info"))
        m.addSeparator()
        sub = m.addMenu(tr("Equipo"))
        for text, aid in TEAM:
            add(text, lambda a=aid: _go(a), menu=sub)
        add("Convertir un cartel en diseño…", lambda: _go(A + "open_flat"))
        add("Diseñar con las fotos de la sesión…", v.open_session_designer)
        add("Llevar a una prenda…", lambda: _go(A + "to_garment"))
        m.addSeparator()
        add("Vista avanzada", lambda: _go("graphics.view.advanced"), v.adv_act.isChecked())
        add("Retícula y guías…", lambda: _go("graphics.view.grid"))
        add("Pantalla completa  (F11)", v.toggle_fullscreen)
        add("Atajos de teclado", v.show_shortcuts)
        m.addSeparator()
        add("Cambiar el nombre del diseño…", lambda: GL.rename(v))
        add("Inicio de Graphics", v.open_home)

    # ------------------------------------------------------------ zoom y casillas (en «Vista»)
    def zoom(self, what: str) -> None:
        if what == "fit":
            self.fit_page()
        elif what == "100":
            self.set_zoom(1.0)
        else:
            self.view.zoom_by(1.25 if what == "+" else 0.8)
        self.soon.start()

    def view_marks(self) -> list:
        """«Imán», en Vista. La casilla de siempre es una entrada de menú: esta la mueve a ella."""
        v = self.view
        c = QCheckBox(tr("Imán"))
        c.setToolTip(tr("Se pega a los bordes, los centros y las guías al mover"))
        c.setChecked(v.snap_cb.isChecked())
        c.toggled.connect(v.snap_cb.setChecked)
        self._mark = c
        return [c]

    def eventFilter(self, obj, e):
        t = e.type()
        v = self.view
        if obj is self.notes:
            if t == QEvent.FocusOut:
                self._save_note()
            return False
        if obj is v.canvas:
            if t == QEvent.KeyPress and e.key() == Qt.Key_Tab and not e.modifiers():
                import fold_panel as FP
                FP.tab([self])
                return True
            return False
        if t == QEvent.MouseButtonPress and e.button() == Qt.LeftButton and self.at != "refs" and v.canvas.tool == "select":
            if v.canvas.itemAt(e.position().toPoint()) is None:
                self.touch()
        elif t == QEvent.Paint:
            QTimer.singleShot(0, self, self.place_near)
        elif t == QEvent.Resize:
            if self._fit is None or self._fit == self._where():
                QTimer.singleShot(0, self, self.fit_page)
            self.soon.start()
        return False
