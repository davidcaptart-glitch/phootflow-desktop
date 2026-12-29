"""EDITS en el marco nuevo (D-493, trozo 7; dibujo `final/edits.png`, inventario en docs/marco_c.md).

Reparte lo que ya hay en `EditsView` y `edits_layout`: los seis grupos son las tareas de abajo, las herramientas del grupo van en una segunda fila
encima de ellas, y a la derecha está siempre «Capas», con lo de la herramienta y las propiedades de la capa elegida debajo. Todo se presta y al apagar
vuelve."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFontMetricsF, QPainter
from PySide6.QtWidgets import QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu, QPushButton, QScrollArea, QSizePolicy, QToolButton, QVBoxLayout, QWidget

import edits_layout as EDL
import shell_buttons as B
import shell_frame_back as FBK
import shell_frame_tasks as FT
import theme as T
from shell_frame import EDGE_GAP, Group

tr = FT.tr
TIPS = {"retouch": "Corregir, clonar, quitar y aclarar u oscurecer", "paint": "Pincel, borrador y colores", "select": "Elegir una zona de la foto",
        "montage": "Colocar, mover y mezclar imágenes", "text": "Escribir en la foto", "effects": "Luz, partículas, fondo y efectos"}
TOOL_WORD = {"heal": "Corrector", "clone": "Clonar", "patch": "Parche", "fill": "Rellenar", "light": "Aclarar", "liquify": "Licuar", "brush": "Pincel",
             "eraser": "Borrador", "bucket": "Bote", "eyedrop": "Cuentagotas", "skin": "Máscara", "marquee": "Marco", "lasso": "Lazo", "subject": "Sujeto",
             "wand": "Varita", "move": "Mover", "type": "Texto", "hand": "Mano", "zoom": "Zoom"}
TOOL_ICON = {"heal": "corrector", "clone": "clonar", "patch": "parche", "fill": "rellenar", "light": "aclarar", "liquify": "licuar", "brush": "pincel",
             "eraser": "borrador", "bucket": "bote", "eyedrop": "cuentagotas", "skin": "mascaras", "marquee": "marco", "lasso": "lazo", "subject": "sujeto",
             "wand": "varita", "move": "mover_capa", "type": "texto"}
PAGES = {"layers": "Capas", "refs": "Referencias", "export": "Exportar"}
STRIP = 104
ROOMY = 3                              # con poca altura, las capas que se ven a la vez


class Tool(B.WordButton):
    """Una herramienta sin dibujo: la palabra y su tecla, en una línea. La usan los módulos que aún no tienen iconos; con ellos, `B.ToolButton`."""

    def __init__(self, word: str, key: str, env: str, tip: str):
        self.key_hint = self.hint = key
        super().__init__(word, "", env, tip)
        self.setAccessibleName(f"{word}, {key}" if key else word)

    def sync(self) -> None:
        pass

    def _hint_font(self):
        return T.ui_font(T.UI_TEXT, B.SIZES[self._mode]["value"] - 1, 500)

    def sizeHint(self) -> QSize:
        z = super().sizeHint()
        pad = B.SIZES[self._mode]["pad"]
        return QSize(z.width() - 2 * pad + 24 + (int(QFontMetricsF(self._hint_font()).horizontalAdvance(self.hint)) + 8 if self.hint else 0), z.height())

    minimumSizeHint = sizeHint

    def paintEvent(self, e):
        s = B.SIZES[self._mode]
        pad, s["pad"] = s["pad"], 12
        try:
            super().paintEvent(e)
        finally:
            s["pad"] = pad
        if not self.hint:
            return
        p = QPainter(self)
        p.setFont(self._hint_font())
        p.setPen(QColor(B.INK if self.is_on() else T.TEXT_SOFT))
        p.drawText(QRectF(0, 0, self.width() - 12, self.height()), Qt.AlignVCenter | Qt.AlignRight, self.hint)
        p.end()


def short_keys(tool: str) -> str:
    from actions import bind as AB
    ks = AB.keys_for("edits.tool." + tool)
    return str(ks[0]).replace("Shift", "Mayús").replace("+", " ") if ks else ""


class EditsDeck(FT.Deck):
    env = "edits"
    icons = {"photos": "fotos", "retouch": "corrector", "paint": "pincel", "select": "marco", "montage": "fotomontaje", "text": "texto", "effects": "efectos",
             "more": "mas"}
    overflow = ("effects", "text", "montage", "select", "paint")

    @property
    def specs(self):
        out = [(k, name, TIPS[k], tuple(TOOL_WORD[t] for t in tools)) for k, name, tools in EDL.GROUPS]
        return out + [None, ("photos", "Fotos", "Las fotos de la sesión: clic para abrir, arrastrar para añadirla como capa", ("888 de 888",)),
                      ("more", "Más", "Lo demás de Edits", ())]

    # ------------------------------------------------------------ montar
    def build(self) -> None:
        v = self.view
        self.film_on = self.fc.shell.s.value(self._key("film"), "0") == "1"
        self.used: dict[str, str] = {}                  # la última herramienta de cada tarea
        self.sec, self._menu, self._tight = "tool", None, False
        self._look = False
        self.shut_by_you = {"tool": False, "props": False}
        self.add_tasks([t and (t[0], tr(t[1]), tr(t[2]), t[3], None) for t in self.specs])
        self._undo.append(lambda: EDL.select_group(v, v.ed_group))      # lo último: paleta y barra, como antes
        ctx = v.ed_portrait.parentWidget()
        self.hide_for_now(ctx)
        for w in (v.ed_left, v.ed_palette, v.ed_pill, v.ed_right):
            self.hide_for_now(w)
        self._tools()
        self._panel()
        self._film()
        self._notice()
        self._canvas()
        self.used[v.ed_group] = v.tool
        self.d_ready = True
        if self.fc.shell.s.value(self._key("open"), "1") == "1":
            self.open("layers")

    def _tools(self) -> None:
        """Las herramientas de la tarea, en su propia fila."""
        v = self.view
        g = self.row = Group(v, tr("Herramientas"))
        g.cut, g.square = 14, True
        self.row_lay = None
        self.tb: dict[str, B.ToolButton] = {}
        for tools in (t for _k, _n, t in EDL.GROUPS):
            for t in tools:
                if t not in self.tb:
                    b = self.tb[t] = B.ToolButton(TOOL_ICON[t], tr(TOOL_WORD[t]), short_keys(t), self.env, v.tool_btn[t].toolTip())
                    b.setParent(g)
                    b.clicked.connect(lambda _=False, t=t: (v.set_tool(t), self.sync()))
        self.colors = self.take(v.swatches)                       # frontal y de fondo, tras el cuentagotas
        self.colors.setParent(g)
        self._row_now = None
        self.extra.append(g)
        self._undo.append(lambda: v.ed_swatch_wrap.layout().setAlignment(v.swatches, Qt.AlignHCenter))

    def _panel(self) -> None:
        v, box = self.view, self.panel.box
        self.pages = {}
        sc = self.pages["layers"] = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = self.body = QWidget()
        lay = self.body_lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 0, 7, 0)
        lay.setSpacing(7)
        sc.setWidget(body)
        self.heads = FT.Heads(self)
        # capas
        self.take(v.layer_list)
        lay.addWidget(v.layer_list)
        old = [b for b in v.ed_right.findChildren(QToolButton) if b.objectName() == "edLayerBtn"]
        adj = next((a.menu() for a in v.ed_new_menu.actions() if a.menu() is not None and a.menu().title() == "Capa de ajuste"), None)
        grid = QGridLayout()
        grid.setSpacing(6)
        for i, (text, menu, tip) in enumerate((("＋ Capa", old[0].menu(), old[0].toolTip()), ("＋ Ajuste", adj, "Nueva capa de ajuste"),
                                               ("Máscara", old[1].menu(), old[1].toolTip()), ("Grupo", old[2].menu(), old[2].toolTip()),
                                               ("Efectos", old[3].menu(), old[3].toolTip()))):
            b = QPushButton(tr(text))
            b.setToolTip(tr(tip))
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, b=b, m=menu: m is not None and m.exec(b.mapToGlobal(QPoint(0, b.height() + 4))))
            grid.addWidget(b, *((0, i * 3, 1, 3) if i < 2 else (1, (i - 2) * 2, 1, 2)))
        lay.addLayout(grid)
        h = QHBoxLayout()
        h.setSpacing(6)
        self.take(v.blend_cb)
        self.take(v.opacity)
        h.addWidget(v.blend_cb, 1)
        h.addWidget(v.opacity)
        lay.addLayout(h)
        self.take(v.clip_chk)
        lay.addWidget(v.clip_chk)
        # la herramienta
        self.t_head, t = self._section("tool")
        self.take(v.ed_portrait)
        t.addWidget(v.ed_portrait)
        for w in (v.opt_mode, v.opt_size, v.opt_hard, v.opt_str):
            self.take(w)
            lo, hi = w.minimumWidth(), w.maximumWidth()
            w.setMinimumWidth(0)
            w.setMaximumWidth(16777215)
            self._undo.append(lambda w=w, lo=lo, hi=hi: (w.setMinimumWidth(lo), w.setMaximumWidth(hi)))
            t.addWidget(w)
        self.put(v.ed_mid, "set_items", lambda items: None)       # lo del grupo va en el panel
        self.group_box = {}
        for key, widgets in v.ed_group_extra.items():
            w = self.group_box[key] = QWidget()
            g = QGridLayout(w)
            g.setContentsMargins(0, 0, 0, 0)
            g.setSpacing(6)
            n = 0
            for x in widgets:
                par, shown = x.parentWidget(), not x.isHidden()
                if x.parentWidget() is v.ed_mid:
                    v.ed_mid.layout().removeWidget(x)
                self._undo.append(lambda x=x, par=par, shown=shown: (x.setParent(par), x.setVisible(shown)))
                if x is v.opt_sel:                        # en dos filas: con su forma y su calado no cabe en una
                    g.addWidget(x, 0, 0, 1, 2)
                    self.take(v.opt_shape)
                    g.addWidget(v.opt_shape, 1, 0, 1, 2)
                    self.take(v.opt_feather)
                    old = next(q for q in x.findChildren(QLabel) if q.text().startswith("Calar"))
                    self.hide_for_now(old)
                    self.calar = QLabel(tr("Calar el borde"))
                    g.addWidget(self.calar, 2, 0)
                    g.addWidget(v.opt_feather, 2, 1)
                    n = 6
                    continue
                wide = len(x.text()) > 17
                n += n % 2 if wide else 0
                g.addWidget(x, n // 2, n % 2, 1, 2 if wide else 1)
                pol = x.sizePolicy()
                x.setSizePolicy(QSizePolicy.Expanding, pol.verticalPolicy())
                self._undo.append(lambda x=x, pol=pol: x.setSizePolicy(pol))
                x.show()
                n += 2 if wide else 1
            t.addWidget(w)
            self._undo.append(lambda w=w: (w.hide(), w.setParent(None), w.deleteLater()))
        self.take(v.opt_hint)
        v.opt_hint.setWordWrap(True)
        self._undo.append(lambda: (v.opt_hint.setWordWrap(False), v.opt_hint.setMinimumHeight(0)))
        t.addWidget(v.opt_hint)
        # las propiedades de la capa elegida (y el historial de la foto, plegado al final)
        self.p_head, p = self._section("props")
        inner = v.props_title.parentWidget()
        area = inner.parentWidget().parentWidget()
        area.takeWidget()
        inner.setObjectName("mcProps")
        p.addWidget(inner)
        inner.show()
        self.hide_for_now(v.props_title)
        said = v.txt_bar.itemAt(0).widget()              # «Selección»: con ella los botones no caben; lo que explica, en el cuadro
        self.hide_for_now(said)
        tip = v.txt_rich.toolTip()
        v.txt_rich.setToolTip(said.toolTip())
        self._undo.append(lambda: v.txt_rich.setToolTip(tip))
        for x in inner.findChildren(QLabel):             # las herramientas ya no están a la izquierda
            if "a la izquierda" in x.text():
                old_t = x.text()
                x.setText(tr("Elige una tarea y su herramienta abajo y pinta sobre la foto, o añade una capa con «＋ Capa». Cada herramienta crea su capa la primera vez."))
                self._undo.append(lambda x=x, t=old_t: x.setText(t))
        self._undo.append(lambda: (p.removeWidget(inner), area.setWidget(inner), inner.show()))
        lay.addStretch(1)
        for cb in body.findChildren(QComboBox):
            pol, n = cb.sizeAdjustPolicy(), cb.minimumContentsLength()
            cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(3)
            self._undo.append(lambda cb=cb, pol=pol, n=n: (cb.setSizeAdjustPolicy(pol), cb.setMinimumContentsLength(n)))
        # referencias y exportar
        for key, w in (("refs", v.refs), ("export", v.ed_export.content)):
            page = self.pages[key] = QWidget()
            page.setObjectName("mcRefs" if key == "refs" else "mcExport")
            pv = QVBoxLayout(page)
            pv.setContentsMargins(0, 0, 0, 0)
            self.take(w)
            pv.addWidget(w)
            w.show()
        self.hide_for_now(v.ed_export)
        self.put(v.ed_export, "flip", lambda: self.press("export"))
        for key, w in self.pages.items():
            box.addWidget(w, 1)
            w.hide()
        self._undo.append(lambda: [(w.hide(), w.setParent(None), w.deleteLater()) for w in self.pages.values()])
        for fold, key in ((v.ed_fold, "photos"), (v.refs_fold, "refs")):
            for w in (fold.strip, fold.pin_btn, fold.fold_btn):
                if w is not None:
                    self.hide_for_now(w)
            was = fold._open
            self.put(fold, "set_open", lambda on, remember=True, k=key: self._fold(k, on))
            self.put(fold, "toggle", lambda k=key: self.press(k))
            self.put(fold, "is_open", lambda k=key: self.film_on if k == "photos" else self.at == k)
            self.put(fold, "touch", lambda: None)
            self._undo.append(lambda fold=fold, was=was: (setattr(fold, "_open", was), fold._apply()))
        self.panel.setMinimumHeight(0)

    def _section(self, key: str):
        """Un apartado plegable del panel; con poca altura solo queda abierto el de lo último tocado."""
        h, w = QPushButton(), QWidget()
        h.setObjectName("section")
        h.setCheckable(True)
        h.setChecked(True)
        h.setCursor(Qt.PointingHandCursor)
        h.installEventFilter(self.heads)
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 4)
        lay.setSpacing(7)
        h.clicked.connect(lambda _=False: self._flip(key))
        self.body_lay.addWidget(h)
        self.body_lay.addWidget(w)
        setattr(self, f"{key}_box", w)
        return h, lay

    def _flip(self, key: str) -> None:
        if self._tight:
            self.sec = key if self.sec != key else {"tool": "props", "props": "tool"}[key]
        else:
            self.shut_by_you[key] = not self.shut_by_you[key]
        self.place()

    def _fold(self, key: str, on: bool) -> None:
        if key == "photos":
            if on != self.film_on:
                self.press("photos")
        elif on:
            self.open(key)
        elif self.at == key:
            self.close()

    def _film(self) -> None:
        v, f = self.view, self.view.film
        g = self.strip = Group(v, tr("Fotos de la sesión"))
        g.cut = 18
        lay = QHBoxLayout(g)
        lay.setContentsMargins(12, 6, 10, 4)
        lay.setSpacing(10)
        side = QVBoxLayout()
        side.setSpacing(5)
        for w in (v.ed_f_ok, v.ed_f_ret, v.lib_info):
            self.take(w)
            side.addWidget(w)
            w.show()
        lay.addLayout(side)
        self.take(f)
        lay.addWidget(f, 1)
        old = (f.maximumHeight(), f.toolTip())
        f.setWrapping(False)
        f.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        f.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        f.setMaximumHeight(16777215)
        f.setToolTip(tr("Clic: abrirla para retocarla. Arrástrala al lienzo: se añade como capa de imagen"))

        def back():
            f.setWrapping(True)
            f.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            f.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            f.setMaximumHeight(old[0])
            f.setToolTip(old[1])
            v.ed_tone = ""
            EDL._soon(f, lambda: EDL._fit_lib(v))
        self._undo.append(back)
        self.extra.append(g)

    def _notice(self) -> None:
        """«Retocando para Events» y sus respuestas, en una píldora arriba."""
        v = self.view
        g = self.note = Group(v, tr("Aviso"))
        lay = QHBoxLayout(g)
        lay.setContentsMargins(10, 2, 6, 2)
        w = v.banner_wrap
        home = EDL.FP.find_layout(w)
        i, on = home.indexOf(w), not w.isHidden()
        home.takeAt(i)
        lay.addWidget(w)
        w.setVisible(on)
        css = v.banner.styleSheet()
        v.banner.setStyleSheet(FBK.band_css(self.fc.color(self.env)))      # el fondo ya es el del grupo

        def back():
            v.banner.setStyleSheet(css)
            on = not w.isHidden()
            lay.removeWidget(w)
            home.insertWidget(i, w)
            w.setVisible(on)
        self._undo.append(back)
        w.installEventFilter(self)
        self._undo.append(lambda: w.removeEventFilter(self))
        self.extra.append(g)

    def _canvas(self) -> None:
        v = self.view
        w = self.blank = FT.Blank(v.canvas, self.env, self.start)
        self._undo.append(lambda: (w.hide(), w.setParent(None), w.deleteLater()))
        v.canvas.installEventFilter(self)
        self._undo.append(lambda: v.canvas.removeEventFilter(self))
        self.put(v.ed_vcard, "setVisible", self._card)            # los reguladores junto a la mano, solo con el lápiz
        shown = not v.ed_vcard.isHidden()
        QFrame.setVisible(v.ed_vcard, False)
        self._undo.append(lambda: QFrame.setVisible(v.ed_vcard, shown))
        show = v._show_props

        def props():
            show()
            lay = v._layer()
            if (lay or {}).get("id") != self._lay:       # otra capa: lo que toca son sus propiedades
                self._lay, self.sec, self._look = (lay or {}).get("id"), "props", True
            self.soon.start()
        self._lay = (v._layer() or {}).get("id")
        self.put(v, "_show_props", props)
        heard = [(v.film.currentRowChanged, self._soon)]
        for sig, fn in heard:
            sig.connect(fn)
        self._undo.append(lambda: [sig.disconnect(fn) for sig, fn in heard])

    def start(self) -> None:
        """Sin foto: abrir la carpeta o, con ella abierta, enseñar sus fotos."""
        if self.view.film.count():
            self.film_on or self.press("photos")
        else:
            self.fc.shell.open_folder()

    def sync_blank(self) -> None:
        v, c = self.view, self.view.canvas
        if self.has_photo():
            return self.blank.hide()
        self.blank.setGeometry(c.rect())
        if v.film.count():
            self.blank.say(self.fc, tr("Elige una foto para retocarla"), tr("Están en la tira de fotos de la sesión."), "" if self.film_on else tr("Ver las fotos"))
        else:
            self.blank.say(self.fc, tr("Elige la carpeta de tus fotos"), tr("Lo que retoques se guarda aparte: tus originales no se tocan."), tr("Abrir carpeta"), works=True)

    def _card(self, on: bool) -> None:
        self.card_on = bool(on)
        QFrame.setVisible(self.view.ed_vcard, self.card_on and self.fc.mode == "pen" and self.at != "layers" and self.showing())

    def _soon(self, *_a) -> None:
        self.soon.start()

    def tool_changed(self) -> None:
        """Edits ha cambiado de herramienta o de grupo (una tecla, un clic en la foto…)."""
        if self.view.tool in next(t for k, _n, t in EDL.GROUPS if k == self.view.ed_group):
            self.used[self.view.ed_group] = self.view.tool
        self.sec, self._look = "tool", True
        self.soon.start()

    # ------------------------------------------------------------ valores
    def value(self, key: str) -> str:
        v = self.view
        if key == "photos":
            return f"{v.film.currentRow() + 1} de {v.film.count()}" if v.film.count() else FT.DASH
        if key == "more":
            return ""
        tools = next(t for k, _n, t in EDL.GROUPS if k == key)
        t = v.tool if key == v.ed_group and v.tool in tools else self.used.get(key, tools[0])
        return tr(TOOL_WORD.get(t, TOOL_WORD[tools[0]]))

    def short(self, key: str, value: str) -> str:
        return value if key == "photos" else ""                       # la última herramienta la dice el dibujo; con palabras, la ayuda

    def is_on(self, key: str) -> bool:
        v = self.view
        if key == "photos":
            return self.film_on
        if key == "more":
            return self._menu is not None
        return key == v.ed_group

    # ------------------------------------------------------------ pulsar
    def press(self, key: str) -> None:
        v = self.view
        if key == "photos":
            self.film_on = not self.film_on
            self.fc.shell.s.setValue(self._key("film"), "1" if self.film_on else "0")
        elif key == "more":
            self.more_menu(self.bt["more"])
        elif key in PAGES:
            self.close() if self.at == key else self.open(key)
        elif key == v.ed_group:                         # otra vez la misma: esconde o trae el panel
            self.close() if self.at == "layers" else self.open("layers")
        else:
            last = self.used.get(key)
            EDL.select_group(v, key)
            if last and last != v.tool:
                v.set_tool(last)
            if self.at and self.at != "layers":
                self.open("layers")
        self.sync()

    def open(self, key: str) -> None:
        for k, w in self.pages.items():
            w.setVisible(k == key)
        super().open(key)
        self.fc.shell.s.setValue(self._key("open"), "1")

    def close(self) -> None:
        super().close()
        self.fc.shell.s.setValue(self._key("open"), "0")

    def has_photo(self) -> bool:
        return self.view.cur is not None or self.view.canvas.pm is not None

    def has_panel(self) -> bool:                         # sin foto, ni capas ni herramientas: solo qué hacer
        return self.at != "layers" or self.has_photo()

    PIN = True

    def title(self, key: str) -> str:
        return tr(PAGES[key])

    def width_of(self, key: str) -> int:
        return self.view.refs.width() + 24 if key == "refs" else super().width_of(key)

    # ------------------------------------------------------------ colocar
    def _fill_row(self, cls: str, vertical: bool, bare: bool) -> None:
        """`bare` = sin las teclas: con el lápiz o el dedo no hacen falta, y en un panel estrecho no caben."""
        v = self.view
        now = (v.ed_group, cls, vertical, bare)
        if now == self._row_now:
            return
        self._row_now = now
        if self.row_lay is not None:
            while self.row_lay.count():
                self.row_lay.takeAt(0)
            QWidget().setLayout(self.row_lay)
        lay = self.row_lay = (QVBoxLayout if vertical else QHBoxLayout)(self.row)
        lay.setContentsMargins(5, 5, 5, 5)
        lay.setSpacing(0)
        tools = next(t for k, _n, t in EDL.GROUPS if k == v.ed_group)
        for t, b in self.tb.items():
            b.set_mode(cls)
            b.hint = "" if bare else b.key_hint
            b.setMinimumWidth(0)
            b.setMaximumWidth(16777215)
            b.setVisible(t in tools)
        wide = max(self.tb[t].sizeHint().width() for t in tools)
        for t in tools:
            if vertical:
                self.tb[t].setFixedWidth(wide)
            lay.addWidget(self.tb[t])
        self.colors.setVisible(v.ed_group == "paint")
        if v.ed_group == "paint":
            lay.addSpacing(8)
            lay.addWidget(self.colors, 0, Qt.AlignCenter)
            lay.addSpacing(6)
        lay.activate()

    def _place_sel(self, d: dict) -> int:
        """Las herramientas, pegadas encima de las tareas (con el lápiz, a su lado)."""
        side, r = self.pen_side(), d["r"]
        if not self.has_photo():
            self.row.setGeometry(self.bar.x(), self.bar.y(), 0, 0)
            return 0
        cls = {"pen": "pick_pen", "touch": "pick_touch"}.get(self.fc.mode, "pick")
        room, bare = r.width() - 2 * EDGE_GAP, self.fc.mode in ("pen", "touch")
        self._fill_row(cls, bool(side), bare)
        if not side and not bare and self.row_lay.sizeHint().width() > room:
            self._fill_row(cls, False, True)
        z = self.row_lay.sizeHint()
        if side:
            x = self.bar.geometry().right() + 7 if side == "left" else self.bar.x() - 6 - z.width()
            self.row.setGeometry(x, self.bar.y(), z.width(), z.height())
            return 0
        w = min(z.width(), room)
        x = max(r.left() + EDGE_GAP, min(self.bar.x() + (self.bar.width() - w) // 2, r.right() + 1 - EDGE_GAP - w))
        self.row.setGeometry(x, self.bar.y() - z.height() - 6, w, z.height())
        return z.height() + 6

    def side_w(self) -> int:
        return self.bar.width() + 6 + self.row.width()

    def place(self) -> None:
        if not hasattr(self, "d_ready"):                 # aún montándose
            return
        if not self.solo and self.fc.on and self.view.isVisible() and self.at == "layers":
            self._sections()
        super().place()

    def _sections(self) -> None:
        """Con sitio, los dos apartados abiertos; sin él, solo el de lo último tocado (inventario, punto 3)."""
        v = self.view
        d = self.area()
        room = d["bottom"] - d["top"] - (0 if self.pen_side() else 150) - (STRIP + 8 if self.film_on else 0)
        self.group_now()
        for w in (self.tool_box, self.props_box):
            w.show()
        v.ed_rows = 6
        EDL._fit_layers(v)
        self._tight = self.need_h(self.width_of("layers")) > room
        v.ed_rows = ROOMY if self._tight else 6
        EDL._fit_layers(v)
        for k, h, w in (("tool", self.t_head, self.tool_box), ("props", self.p_head, self.props_box)):
            on = self.sec == k if self._tight else not self.shut_by_you[k]
            w.setVisible(on)
            h.setChecked(on)

    def group_now(self) -> None:
        v = self.view
        for k, w in self.group_box.items():
            w.setVisible(k == v.ed_group)
        v.ed_portrait.setVisible(v.ed_group == "retouch")
        v.opt_hint.setVisible(bool(v.opt_hint.text()))
        w = v.opt_hint.width()
        v.opt_hint.setMinimumHeight(v.opt_hint.heightForWidth(w) if v.opt_hint.text() and w > 100 else 0)   # en dos líneas, entera
        name = {k: tip.split(":")[0] for k, _, tip, _, _ in EDL.ED.TOOLS}[v.tool]
        lay = v._layer()
        for h, text in ((self.t_head, tr(name)), (self.p_head, lay["name"] if lay else tr("Fondo"))):
            if h.property("mcTitle") != text:
                h.setProperty("mcTitle", text)
                h.setAccessibleName(text)
                h.update()

    def need_h(self, w: int) -> int:
        if self.at == "refs":
            return 760
        page = self.body if self.at == "layers" else self.pages[self.at]
        lay = page.layout()
        lay.invalidate()
        lay.activate()
        h = lay.totalHeightForWidth(w - 31) if lay.hasHeightForWidth() else lay.sizeHint().height()
        return h + self.panel.head.sizeHint().height() + 40

    def photo(self):
        return self.view.canvas

    def can_compare(self) -> bool:
        return self.has_photo() and self.view.canvas.pm is not None

    def lay_extra(self, d: dict, show: bool, m: list) -> None:
        v, r, side = self.view, d["r"], self.pen_side()
        self.d = d
        self.row.setVisible(show and self.has_photo())
        if show and self.film_on:
            x = d["left"] if side != "left" else self.row.geometry().right() + 13
            right = r.right() + 1 - EDGE_GAP if side != "right" else self.row.x() - 12
            h = STRIP + (14 if self.fc.mode == "touch" else 0)
            self.strip.setGeometry(x, d["floor"] - h, max(200, right - x), h)
            m[3] = r.bottom() + 1 - (d["floor"] - h) + 8
            if self.at:
                low = self.strip.y() - 8 - self.panel.y()
                if self.panel.height() > low:
                    self.panel.resize(self.panel.width(), max(140, low))
        self.strip.setVisible(show and self.film_on)
        note = not v.banner_wrap.isHidden() and v.isVisible()
        if note:
            FBK.place_band(self.note, v.banner_txt, d["top"], d["left"], r.right() + 1 - EDGE_GAP, self.fc.d["group"])
        self.note.setVisible(note)
        self.sync_blank()
        self._card(getattr(self, "card_on", False))
        self.float_canvas()

    def float_canvas(self) -> None:
        """Lo que Edits enseña sobre la foto: sugerencias y avisos arriba, bajo los grupos; los reguladores del lápiz, junto a las herramientas."""
        v, c = self.view, self.view.canvas
        d = getattr(self, "d", None)
        if d is None:
            return
        at = c.mapTo(v, QPoint(0, 0)) + d["r"].topLeft()
        top = max(8, d["top"] - at.y()) if self.showing() else 18
        if not self.note.isHidden():
            top += self.note.height() + 8
        v.ed_hints.adjustSize()
        v.ed_hints.move((c.width() - v.ed_hints.width()) // 2, top)
        if v.ed_hints.isVisible():
            top += v.ed_hints.height() + 8
        v.ed_toast.adjustSize()
        v.ed_toast.move((c.width() - v.ed_toast.width()) // 2, top)
        v.ed_vcard.adjustSize()
        if self.pen_side():
            z = v.ed_vcard.size()
            x = self.row.geometry().right() + 13 - at.x() if self.pen_side() == "left" else self.row.x() - 12 - z.width() - at.x()
            v.ed_vcard.move(max(0, min(x, c.width() - z.width())), max(8, d["floor"] - at.y() - z.height() - 8))
        v.pb.setGeometry(0, 0, c.width(), 3)

    def paint(self, tone: str) -> None:
        v = self.view
        v.ed_tone = tone
        self.tint((v.ed_vsize, v.ed_vhard, v.ed_vstr), tone)
        hit = {"touch": 44, "pen": 36}.get(self.fc.mode, 34) - 2
        self.panel.setStyleSheet(self.panel.styleSheet() + f"""
QWidget#mcPanel QToolButton {{ min-height: {hit}px; border: 1px solid {T.SURFACE_3}; border-radius: 9px; background: {T.SURFACE_3}; color: {T.TEXT_STRONG}; padding: 0 6px; }}
QWidget#mcPanel QToolButton:hover {{ border-color: {T.EDGE_HOVER}; }}
QWidget#mcProps, QWidget#mcExport {{ background: transparent; }}
QWidget#mcPanel QToolButton::menu-indicator {{ image: none; }}
QWidget#mcPanel QListWidget#edLayers {{ background: transparent; border: 0; outline: 0; }}
QWidget#mcPanel QListWidget#edLayers::item:selected {{ background: transparent; }}
QWidget#mcPanel QPushButton#edChipHot {{ border-color: {tone}; }}
QWidget#mcPanel QPushButton#edSection {{ text-align: left; background: transparent; border: 0; color: {T.TEXT_SOFT}; }}
QWidget#mcPanel QPushButton#primary {{ background: {tone}; border-color: {tone}; color: {B.INK}; font-weight: 600; }}
""")
        self.strip.setStyleSheet(FT.css(tone, "mouse").replace("QWidget#mcPanel ", "") +
                                 "QListWidget#edLib { background: transparent; border: 0; } QPushButton { min-height: 24px; padding: 0 8px; font-size: 13px; }"
                                 f"QLabel {{ font-size: 13px; color: {T.TEXT_SOFT}; }}")
        self._sliders(tone)
        v.film.viewport().update()
        v.layer_list.viewport().update()

    def _sliders(self, tone: str) -> None:
        """Raya fina con su tirador. Los de cada capa se hacen al elegirla: se miran en cada `sync`."""
        h = 66 if self.fc.mode == "touch" else 0
        for r in {*self.panel.findChildren(EDL.SL.BarSlider), *self.view.findChildren(EDL.SL.BarSlider)}:
            if r.mc != tone or r.height() != (h or r.H):
                r.mc, r.on_drag = tone, self.lone
                r.setFixedHeight(h or r.H)
                r.update()

    def drop(self) -> None:
        v = self.view
        for r in {*self.panel.findChildren(EDL.SL.BarSlider), *v.findChildren(EDL.SL.BarSlider)}:
            r.mc, r.on_drag = "", None
            r.setFixedHeight(r.H)
        v.ed_rows = 6
        super().drop()
        EDL._fit_layers(v)
        EDL.place(v)

    def sync(self) -> None:
        super().sync()
        if self.solo or not self.fc.on or not hasattr(self, "tb"):
            return
        self._sliders(self.fc.color(self.env))
        self._group_icons()
        for t, b in self.tb.items():
            b.set_key(self.env, self.fc.shade(self.env))
            b.set_on(t == self.view.tool)
        if self._look and self._tight and self.at == "layers":      # con poca altura, el apartado que toca, a la vista
            box, bar = (self.t_head if self.sec == "tool" else self.p_head), self.pages["layers"].verticalScrollBar()
            QTimer.singleShot(0, self, lambda: bar.setValue(min(box.y() - 6, bar.maximum())))
        self._look = False

    def _group_icons(self) -> None:
        """Retoque, Pintar y Selección enseñan la última herramienta usada; el nombre no cambia."""
        v = self.view
        for key, _name, tools in EDL.GROUPS:
            if key in ("retouch", "paint", "select"):
                t = v.tool if key == v.ed_group and v.tool in tools else self.used.get(key, tools[0])
                b, name = self.bt[key], TOOL_ICON.get(t, self.icons[key])
                if b.icon_name != name:
                    b.icon_name = name
                    b.update()

    # ------------------------------------------------------------ menús
    def _pop(self, m: QMenu, b) -> None:
        self._menu = m if b is self.bt["more"] else None
        b.set_on(True)
        up = m.sizeHint()
        m.exec(b.mapToGlobal(QPoint(b.width() + 8, 0) if self.pen_side() == "left" else QPoint(-up.width() - 8, 0) if self.pen_side()
                             else QPoint(0, -up.height() - 12)))
        self._menu = None
        self.soon.start()

    FORMS = (("off", "Normal"), ("full", "Ver el antes  (\\)"), ("v", "◧  Cortina vertical  (Y)"), ("h", "⬒  Cortina horizontal"))

    def _forms(self, m: QMenu) -> None:
        for mode, text in self.FORMS:
            a = m.addAction(tr(text), lambda mode=mode: self._compare(mode))
            a.setCheckable(True)
            a.setChecked(self.view.canvas.cmp.mode == mode)

    def _compare(self, mode: str) -> None:
        self.view.set_compare(mode)
        self.sync()

    def more_menu(self, b) -> None:
        m = QMenu(b)
        self.fill_more(m)
        self._pop(m, b)

    def fill_more(self, m: QMenu) -> None:
        """Lo que no está en la barra ni en el panel. El menú Foto de la P sigue teniéndolo todo."""
        v = self.view
        has = v.cur is not None

        def add(text, fn, on=True, checked=None):
            a = m.addAction(tr(text), fn)
            a.setEnabled(bool(on))
            if checked is not None:
                a.setCheckable(True)
                a.setChecked(bool(checked))
        words = {t[0]: t[1] for t in self.specs if t}
        for k in [t[0] for t in self.specs if t and t[0] in self.hidden]:
            add(words[k], lambda k=k: self.press(k), checked=self.is_on(k))
        if self.hidden:
            m.addSeparator()
        self._forms(m.addMenu(tr("Antes y después")))
        add("Panel de capas", lambda: self.press("layers"), checked=self.at == "layers")
        add("Referencias", lambda: self.press("refs"), checked=self.at == "refs")
        add("Exportar: formato, tamaño y calidad…", lambda: self.press("export"), checked=self.at == "export")
        m.addSeparator()
        for t in ("Filtro", "Capa", "Imagen", "Selección", "Texto"):
            if v.ed_menus.get(t) is not None:
                m.addMenu(v.ed_menus[t]).setEnabled(bool(has))          # sin foto no hay a qué aplicarlos
        m.addSeparator()
        add("Guardar como PSD con capas…", lambda: EDL._run(v, "edits.file.save_psd"), has)
        add("Vectorizar para imprenta…", v.export_vectorized, has)
        m.addSeparator()
        add("Descartar el retoque de esta foto…", v.reset_photo, has)

    # ------------------------------------------------------------ zoom (en «Vista»)
    def zoom(self, what: str) -> None:
        c = self.view.canvas
        if c.pm is None:
            return
        mid = QRectF(c.rect()).center()
        z, area, size = c.zoom, c._area(), c.pm.size()
        if what == "fit":
            z.pct is not None and z.toggle(mid, area, size)
        elif what == "100":
            z._set_level(1.0, area, size, mid)
        else:
            z.wheel(1 if what == "+" else -1, QPointF(mid), area, size)
        c.update()
        self.sync()

    def eventFilter(self, obj, e):
        t = e.type()
        if obj is self.view.banner_wrap:
            if t in (QEvent.ShowToParent, QEvent.HideToParent):
                self.soon.start()
        elif t == QEvent.MouseButtonPress and e.button() == Qt.LeftButton and self.at != "refs":
            self.touch()
        elif t in (QEvent.Wheel, QEvent.MouseButtonRelease, QEvent.Resize):
            self.soon.start()
        return False
