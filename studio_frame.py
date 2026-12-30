"""STUDIO en el marco nuevo (D-493, trozo 5; dibujo `final/studio.png`, inventario en docs/marco_c.md).

Reparte lo que ya hay en `StudioView` y `studio_layout`: sus páginas de reguladores van al panel de la derecha, las herramientas y los grupos a la
barra de tareas, la tira de fotos y el navegador a sus grupos, y la banda de «Volver a…» a una píldora arriba. Todo se presta y al apagar vuelve."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt
from PySide6.QtWidgets import QAbstractButton, QApplication, QComboBox, QHBoxLayout, QMenu, QPushButton, QSizePolicy, QVBoxLayout, QWidget

import shell_frame_back as FBK
import shell_frame_tasks as FT
import studio as ST
import studio_layout as SL
import theme as T
from shell_frame import EDGE_GAP, Group

tr = FT.tr
TASKS = [("photos", "Fotos", "Las fotos de la carpeta, con su filtro y sus estrellas", ("888 de 888",)), None,
         ("presets", "Presets", "Ajustes guardados y de fábrica", ("Película 8",)),
         ("light", "Luz", "Exposición, contraste, presencia y curva", ("+0,00",)),
         ("color", "Color", "LUT, blanco y negro, color selectivo, HSL y gradación", ("Matiz −88",)),
         ("effects", "Efectos", "Viñeta, grano, flash, película y desenfoque del fondo", ("Viñeta −15",)),
         ("detail", "Detalle", "Nitidez y ruido", ("Nitidez 88",)),
         ("crop", "Recortar", "Recortar, enderezar, lente y geometría (R)", ("Original",)),
         ("masks", "Máscaras", "Ajustar solo una zona", ("8",)),
         ("brush", "Pincel", "Pincel de máscara (B): pinta la zona de la máscara elegida", ("888 px",)),
         ("ai", "IA", "Mejorar con IA y versión ilustrada", ("100 %",)), None,
         ("move", "Mover", "Mano: mover la foto ampliada. La rueda acerca y aleja", ("Encajar",)),
         ("more", "Más", "Lo demás de Studio", ())]
PAGES = {"presets": "Presets", "light": "Luz", "color": "Color", "effects": "Efectos", "detail": "Detalle", "masks": "Máscaras", "ai": "IA",
         "crop": "Recortar", "refs": "Referencias"}
SHORT = {"Reducción de ruido": "Ruido", "Ruido de color": "Ruido c.", "Eliminar neblina": "Neblina", "Altas luces": "A. luces",
         "Desenfocar fondo": "Fondo", "Iluminaciones": "Ilum.", "Temperatura": "Temp."}          # lo que se lee de un vistazo en la barra
HISTO = ("light", "color", "detail")
STRIP = 184


def mc(view):
    return getattr(view, "mc", None)


class StudioDeck(FT.Deck):
    env = "studio"
    specs = TASKS
    parts = (("develop", "Revelar", ("presets", "light", "color", "effects", "detail")), ("retouch", "Retocar", ("crop", "masks", "brush", "ai")))
    icons = {"photos": "fotos", "presets": "presets", "light": "luz", "color": "color", "effects": "efectos", "detail": "detalle", "crop": "recorte",
             "masks": "mascaras", "brush": "pincel", "ai": "mejorar", "move": "mover", "more": "mas"}
    overflow = ("move", "ai", "detail", "presets", "effects", "brush", "masks", "crop", "color")

    # ------------------------------------------------------------ montar
    def build(self) -> None:
        v = self.view
        self.blank = None
        self.asked = ""
        self.back = self.back_part = ""                 # lo que había abierto antes de Recortar
        self.film_on = self.preset = False
        self.presets: dict[str, str] = {}
        self.mine: dict[str, str] = {}                  # el último panel de cada parte
        self.zone, self.veil = True, False              # si se ven las guías de la máscara; si el velo estaba puesto al salir de Máscaras
        self.last: dict[tuple, str] = {}
        specs = [t and (t[0], tr(t[1]), tr(t[2]), t[3], None) for t in TASKS]
        self.add_tasks(specs)
        self.hide_for_now(v.st_ctx)
        self.hide_for_now(v.st_tools)
        self.hide_for_now(v.st_panel)
        self._panel()
        self._film()
        self._navigator()
        self._notice()
        self._canvas()
        self._menu = None
        for page, sc in v.st_pages.items():          # de qué tarea es cada regulador
            for k, r in v.rows.items():
                if sc.isAncestorOf(r):
                    self.last.setdefault(("page", k), page)
        if v.crop_mode:
            self.open("crop")
        elif self.fc.shell.s.value(self._key("open"), "1") == "1":
            self.open(getattr(v, "st_group", "light"))

    def _panel(self) -> None:
        v, box = self.view, self.panel.box
        self.auto = QPushButton(tr("Auto"))
        self.auto.setObjectName("mcSmall")
        self.auto.setToolTip(tr("Ajuste automático (exposición en caras, giro, recorte)"))
        self.auto.clicked.connect(v.auto)
        self.panel.head.insertWidget(1, self.auto)
        # histograma y datos de la toma, arriba de Luz, Color y Detalle
        old = v.st_histo.size()
        self.take(v.st_histo)
        v.st_histo.setFixedSize(269, 64)
        self._undo.append(lambda: v.st_histo.setFixedSize(old))
        self.take(v.exif)
        box.addWidget(v.st_histo)
        box.addWidget(v.exif)
        self.take(v.st_stack)
        box.addWidget(v.st_stack, 1)
        for cb in v.st_stack.findChildren(QComboBox):     # el panel manda en el ancho, no el texto más largo
            pol, n = cb.sizeAdjustPolicy(), cb.minimumContentsLength()
            cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(3)
            self._undo.append(lambda cb=cb, pol=pol, n=n: (cb.setSizeAdjustPolicy(pol), cb.setMinimumContentsLength(n)))
        for b, text in ((v.splash_cb, tr("Activar")), (v.b_splash_pick, tr("Cuentagotas"))):      # la tecla C va en la ayuda
            old_t, old_tip = b.text(), b.toolTip()
            b.setText(text)
            b.setToolTip(old_tip or tr("Color selectivo (C)"))
            self._undo.append(lambda b=b, a=old_t, c=old_tip: (b.setText(a), b.setToolTip(c)))
        # presets e instantáneas; el historial es el común
        left = {s.title: s for s in v.st_left.findChildren(ST.Section)}
        self.page, self.refs_page = QWidget(), QWidget()
        self._undo.append(lambda: [(p.hide(), p.setParent(None), p.deleteLater()) for p in (self.page, self.refs_page)])
        pv = QVBoxLayout(self.page)
        pv.setContentsMargins(0, 0, 8, 0)
        pv.setSpacing(0)
        for name in ("Presets", "Instantáneas"):
            self.take(left[name])
            pv.addWidget(left[name], 1 if name == "Presets" else 0)
            left[name].show()
        v.st_stack.addWidget(self.page)
        self.take(v.refs)
        self.refs_page.setObjectName("mcRefs")
        rv = QVBoxLayout(self.refs_page)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.addWidget(v.refs)
        v.refs.show()
        v.st_stack.addWidget(self.refs_page)
        self._undo.append(lambda: (v.st_stack.removeWidget(self.page), v.st_stack.removeWidget(self.refs_page),
                                   SL.select_group(v, v.st_group)))
        for fold, key in ((v.st_fold, "presets"), (v.refs_fold, "refs")):
            for w in (fold.strip, fold.pin_btn, fold.fold_btn):
                if w is not None:
                    self.hide_for_now(w)
            was = fold._open
            self.put(fold, "set_open", lambda on, remember=True, k=key: self.open(k) if on else self.at == k and self.close())
            self.put(fold, "toggle", lambda k=key: self.press(k))
            self.put(fold, "is_open", lambda k=key: self.at == k)
            self.put(fold, "touch", lambda: None)
            self._undo.append(lambda fold=fold, was=was: (setattr(fold, "_open", was), fold._apply()))
        self.hide_for_now(v.st_left)
        self._sections()
        self._mask_tools()
        for r in v.findChildren(SL.BarSlider) + self.panel.findChildren(SL.BarSlider):
            self.put(r, "on_drag", self.lone)
        self._undo.append(lambda: self._sliders(""))
        self.panel.setMinimumHeight(0)

    def _sections(self) -> None:
        """Plegadas menos la primera; la que se llama como el panel, sin cabecera."""
        self.heads = FT.Heads(self)
        for key, sc in [*self.view.st_pages.items(), ("presets", self.page)]:
            first = True
            for s in sc.findChildren(ST.Section):
                if s.title == "Navegador":
                    continue
                inner = any(isinstance(p, ST.Section) for p in _parents(s, sc)) or key == "masks"
                bare = s.title in ("Básico", tr(PAGES[key])) and not inner
                self._head(s, bare)
                was = s.head.isChecked()
                self._undo.append(lambda s=s, was=was: s.head.setChecked(was))
                if not inner:
                    s.head.setChecked(bare or first)
                    first = False

    def _head(self, s, bare: bool) -> None:
        h = s.head
        h.setProperty("mcTitle", s.title)
        h.installEventFilter(self.heads)
        shown = not h.isHidden()
        h.setVisible(not bare)
        m, pol = s.lay.contentsMargins(), h.sizePolicy()
        h.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)          # su texto de siempre no ensancha el panel
        s.lay.setContentsMargins(0, 0, 0, 6)
        self._undo.append(lambda: (h.removeEventFilter(self.heads), h.setSizePolicy(pol), h.setVisible(shown), s.lay.setContentsMargins(m)))

    def _mask_tools(self) -> None:
        """Con la máscara a mano: pincel, borrar, cuentagotas, ver y activar (antes, en la paleta y en la barra de arriba)."""
        v = self.view
        self.mt = QWidget()
        g = QVBoxLayout(self.mt)
        g.setContentsMargins(0, 0, 0, 4)
        g.setSpacing(6)
        self.mt_btn = {}
        for row in ((("brush", "Pincel", "Pincel de máscara (B)", lambda: self.press("brush")),
                     ("erase", "Borrar", "Borrar de la máscara (E): quita zona", lambda: self.tool("erase")),
                     ("dropper", "Cuentagotas", "Cuentagotas (I): toma el color de la foto para una máscara de color", lambda: self.tool("dropper"))),
                    (("show", "Ver máscara", "Ver en color la zona que coge la máscara elegida (O)", v.st_mask_chip.click),
                     ("active", "Activa", "Activar o desactivar el efecto de esta máscara (H)", v.b_mon.click))):
            h = QHBoxLayout()
            h.setSpacing(6)
            for k, text, tip, fn in row:
                b = QPushButton(tr(text))
                b.setToolTip(tr(tip))
                b.setCheckable(True)
                b.setObjectName("stAdd")
                b.setCursor(Qt.PointingHandCursor)
                b.clicked.connect(lambda _=False, fn=fn: (fn(), self.sync()))
                h.addWidget(b, 1)
                self.mt_btn[k] = b
            g.addLayout(h)
        for x in v.st_mask_panel.findChildren(SL._Link):
            wrap = x.wordWrap()
            x.setWordWrap(True)
            self._undo.append(lambda x=x, wrap=wrap: x.setWordWrap(wrap))
        lay = v.st_mask_panel.parentWidget().layout()
        lay.insertWidget(0, self.mt)
        self._undo.append(lambda: (lay.removeWidget(self.mt), self.mt.hide(), self.mt.setParent(None), self.mt.deleteLater()))

    def _film(self) -> None:
        v = self.view
        g = self.strip = Group(v, tr("Fotos"))
        g.cut = 18
        g.setStyleSheet("QListWidget#grid { background: transparent; border: 0; } QFrame#filmstrip { background: transparent; border: 0; }")
        lay = QVBoxLayout(g)
        lay.setContentsMargins(8, 6, 8, 4)
        lay.setSpacing(0)
        self.take(v.st_strip)
        lay.addWidget(v.st_strip)
        v.st_strip.show()
        self.marks = QWidget()
        self.marks.setFixedHeight(30)
        lay.addWidget(self.marks)
        self.take(v.nav_info)
        v.nav_info.setParent(self.marks)
        v.nav_info.setWordWrap(False)
        self._undo.append(lambda: v.nav_info.setWordWrap(True))
        self.stars = QWidget(self.marks)
        h = QHBoxLayout(self.stars)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(4)
        for w in (*v.stars, v.b_pick, v.b_rej, v.flag_lbl):
            self.take(w)
            h.addWidget(w)
            w.show()
        v.film.horizontalScrollBar().valueChanged.connect(self._marks)
        self._undo.append(lambda: [w.setProperty("mcTone", None) for w in (v.film, v.survey)])
        self._undo.append(lambda: v.film.horizontalScrollBar().valueChanged.disconnect(self._marks))
        self.extra.append(g)
        self.film_on = self.fc.shell.s.value(self._key("film"), "0") == "1"

    def _marks(self, *_a) -> None:
        """Las estrellas y las marcas, debajo de la foto elegida."""
        v = self.view
        self.stars.adjustSize()
        it = v.film.currentItem()
        r = v.film.visualItemRect(it) if it is not None else None
        c = v.film.viewport().mapTo(self.strip, r.center()).x() - self.marks.x() if r is not None else 0
        w, room = self.stars.width(), self.marks.width()
        x = max(0, min(room - w, c - w // 2))
        self.stars.move(x, 0)
        self.stars.setVisible(it is not None)
        left = x > room - x - w                          # los datos de la foto, en el lado con más sitio
        v.nav_info.setGeometry(8 if left else x + w + 16, 0, max(0, x - 24 if left else room - x - w - 24), 30)
        v.nav_info.show()

    def _navigator(self) -> None:
        v = self.view
        g = self.nav = Group(v, tr("Navegador"))
        lay = QVBoxLayout(g)
        lay.setContentsMargins(8, 8, 8, 8)
        self.take(v.nav)
        lay.addWidget(v.nav)
        v.nav.show()
        g.setFixedSize(236, 168)
        self.extra.append(g)

    def _notice(self) -> None:
        v = self.view
        g = self.note = Group(v, tr("Aviso"))
        lay = QHBoxLayout(g)
        lay.setContentsMargins(10, 2, 6, 2)
        box = v.banner.parentWidget()
        shown = v.banner.isHidden()
        i = box.layout().indexOf(v.banner)
        box.layout().takeAt(i)
        lay.addWidget(v.banner)
        v.banner.setVisible(not shown)
        self.hide_for_now(box)
        css = v.banner.styleSheet()
        v.banner.setStyleSheet(FBK.band_css(self.fc.color(self.env)))      # el fondo ya es el del grupo

        def back():
            v.banner.setStyleSheet(css)
            on = not v.banner.isHidden()
            lay.removeWidget(v.banner)
            box.layout().insertWidget(i, v.banner)
            v.banner.setVisible(on)
        self._undo.append(back)
        v.banner.installEventFilter(self)
        self._undo.append(lambda: v.banner.removeEventFilter(self))
        self.extra.append(g)

    def _canvas(self) -> None:
        v = self.view
        self.put(v.canvas, "pad", (0, 0, 0, 0))
        self.put(v.canvas, "msg_font", T.ui_font(T.UI_TEXT, 15))
        w = self.blank = FT.Blank(v.canvas, self.env, self.start)
        self._undo.append(lambda: (w.hide(), w.setParent(None), w.deleteLater()))
        guide, draws = v._gz_comp, v.canvas.mask_drawing
        self.put(v, "_gz_comp", lambda: guide() if self.zone else None)
        self.put(v.canvas, "mask_drawing", lambda: (self.zone or bool(v._picking) or v.st_tool in ("brush", "erase", "dropper")) and draws())
        self._undo.append(lambda: (v.st_toast.setMinimumWidth(0), v.st_toast.setMaximumWidth(16777215)))
        v.canvas.installEventFilter(self)
        self._undo.append(lambda: v.canvas.removeEventFilter(self))
        heard = [v.film.currentRowChanged, v.b_mon.toggled, v.b_mshow.toggled, v.preset_list.itemClicked]
        for sig in heard:
            sig.connect(self._soon)
        v.preset_list.itemClicked.connect(self._preset)
        self._undo.append(lambda: ([s.disconnect(self._soon) for s in heard], v.preset_list.itemClicked.disconnect(self._preset)))
        for r in v.rows.values():
            r.changed.connect(self._changed)
        self._undo.append(lambda: [r.changed.disconnect(self._changed) for r in v.rows.values()])

    def start(self) -> None:
        """Sin foto: abrir la carpeta o, con ella abierta, enseñar sus fotos."""
        if self.view.film.count():
            self.film_on or self.press("photos")
        else:
            self.fc.shell.open_folder()

    def sync_blank(self) -> None:
        v, c = self.view, self.view.canvas
        if self.blank is None:
            return
        if v.cur is not None or c.pm is not None or v.survey.isVisible():
            return self.blank.hide()
        self.blank.setGeometry(c.rect())
        if v.film.count():
            self.blank.say(self.fc, tr("Elige una foto para revelarla"), tr("Están en la tira de fotos de la sesión."), "" if self.film_on else tr("Ver las fotos"))
        else:
            self.blank.say(self.fc, tr("Elige la carpeta de tus fotos"), tr("Lo que reveles se guarda aparte: tus originales no se tocan."), tr("Abrir carpeta"), works=True)

    def _soon(self, *_a) -> None:
        self.soon.start()

    def _changed(self, key, _v, _final) -> None:
        if self.view.cur is not None:
            self.last[(self.view.cur.path, self.last.get(("page", key)))] = key
        if not self.solo:
            self.soon.start()

    def _preset(self, it) -> None:
        if self.view.cur is not None:
            self.presets[self.view.cur.path] = it.text().strip()
        self.soon.start()

    def _sliders(self, tone: str) -> None:
        for r in {*self.panel.findChildren(SL.BarSlider), *self.view.findChildren(SL.BarSlider)}:
            r.mc = tone
            r.setFixedHeight(66 if tone and self.fc.mode == "touch" else r.H)
            r.update()

    def paint(self, tone: str) -> None:
        self._sliders(tone)
        for w, shown in ((self.view.film, self.view.film.viewport()), (self.view.survey, self.view.survey)):
            w.setProperty("mcTone", tone)
            shown.update()

    # ------------------------------------------------------------ valores
    def value(self, key: str) -> str:
        v = self.view
        it = v.cur
        if key == "photos":
            return f"{v.film.currentRow() + 1} de {v.film.count()}" if v.film.count() else FT.DASH
        if key == "more":
            return ""
        if it is None or not it.settings:
            return FT.DASH
        s = it.settings
        if key == "presets":
            return self.presets.get(it.path) or FT.DASH
        if key == "masks":
            return str(len(v._masks())) if v._masks() else FT.DASH
        if key == "ai":
            return f"{s.get('ai_amount', 100):.0f} %" if s.get("ai") else FT.DASH
        if key == "move":
            z = v.canvas.zoom
            return f"{z.pct * 100:.0f} %" if z.pct is not None else tr("Encajar")
        if key == "crop":
            c = s.get("crop") or [0, 0, 1, 1]
            return (s.get("crop_ratio") or tr("Libre")) if any(abs(a - b) > 1e-3 for a, b in zip(c, (0, 0, 1, 1))) else FT.DASH
        if key == "brush":
            px = SL._brush_px(v)
            return f"{px} px" if px else FT.DASH
        return self._change(key, s)

    def short(self, key: str, value: str) -> str:
        """Junto al dibujo, la cifra («−15»); qué se ha cambiado («Viñeta −15»), en la ayuda."""
        if key in ("light", "color", "effects", "detail") and value[-1:].isdigit():
            return value.split()[-1]
        if value == tr("Blanco y negro"):
            return tr("B/N")
        return value if len(value) <= 10 else value[:9].rstrip() + "…"

    def _change(self, key: str, s: dict) -> str:
        """La exposición (Luz) o el último cambio de esa tarea."""
        rows = self.view.rows
        moved = [k for k, r in rows.items() if self.last.get(("page", k)) == key and k != "lut_strength"
                 and abs(float(s.get(k, ST.SE.DEFAULTS.get(k, 0)) or 0) - float(ST.SE.DEFAULTS.get(k, 0) or 0)) > 1e-6]
        if key == "light" and "exposure" in moved:
            return rows["exposure"].text_value()
        k = self.last.get((self.view.cur.path, key))
        k = k if k in moved else moved[0] if moved else ""
        if k:
            word = rows[k].lab.text()
            return f"{tr(SHORT.get(word, word))} {rows[k].text_value()}"
        if key == "color":
            return tr("Blanco y negro") if s.get("bw") else tr("Selectivo") if s.get("splash") else "LUT" if s.get("lut") else FT.DASH
        if key == "light" and any(s.get(c) for c in ("curve_pts", "curve_r", "curve_g", "curve_b")):
            return tr("Curva")
        return FT.DASH

    def is_on(self, key: str) -> bool:
        v = self.view
        if key == "photos":
            return self.film_on
        if key == "move":
            return v.st_tool == "hand"
        if key == "brush":
            return v.st_tool == "brush"
        if key == "crop":
            return bool(v.crop_mode) or self.at == "crop"
        if key == "more":
            return self._menu is not None
        return self.at == key and not (key == "masks" and v.st_tool == "brush")

    # ------------------------------------------------------------ pulsar
    def press(self, key: str) -> None:
        v = self.view
        if key == "photos":
            self.film_on = not self.film_on
            self.fc.shell.s.setValue(self._key("film"), "1" if self.film_on else "0")
        elif key == "move":
            self.tool("hand")
        elif key == "brush":
            self.tool("brush")
        elif key == "crop":
            if v.cur is None:
                self.close() if self.at == "crop" else self.open("crop")
            else:
                v.b_crop.toggle()
        elif key == "more":
            self.more_menu(self.bt["more"])
        elif self.at == key:
            self.close()
        elif key in ("presets", "refs"):
            if v.crop_mode:                                # como al pasar a los demás: el marco se guarda al salir
                v.b_crop.setChecked(False)
            self.open(key)
        else:
            self.asked = key                               # pedido con su botón: se abre ese, también con el dedo (el ratón no está encima)
            try:
                SL.select_group(v, key)
            finally:
                self.asked = ""
        self.sync()

    def choose(self, part: str) -> None:
        """Con el panel abierto, pasa a lo último de esa parte; Recortar nunca se enciende solo."""
        if part != self.part and self.at and self.part_of(self.at):
            self.mine[self.part] = self.at
            key = self.mine.get(part, "")
            self.press(key if key and key != "crop" else {"develop": "light", "retouch": "masks"}[part])
        if part == "develop" and self.view.st_tool in ("brush", "erase"):       # en Revelar no se ve encendido: un clic pintaría sin querer
            SL.set_tool(self.view, None)
        super().choose(part)

    def tool(self, key: str) -> None:
        SL.set_tool(self.view, None if self.view.st_tool == key else key)
        self.sync()

    def shown(self, key: str) -> None:
        """Studio ha pasado a otro grupo (una tecla, el recorte, una máscara…): el panel va con él."""
        if key == "crop":
            if self.at != "crop":
                self.back, self.back_part = self.at, self.part
            self.open("crop")
        elif self.at == "crop" and not self._pressing(key):
            self.set_part(self.back_part)
            self.open(self.back) if self.back else self.close()
        else:
            self.open(key)

    def _pressing(self, key: str) -> bool:
        if self.asked == key:
            return True
        b = QApplication.focusWidget()
        return self.bt.get(key) is not None and self.bt[key].underMouse() or (isinstance(b, QAbstractButton) and b is self.bt.get(key))

    def open(self, key: str) -> None:
        v = self.view
        v.st_stack.setCurrentWidget({"presets": self.page, "refs": self.refs_page}.get(key) or v.st_pages[key])
        v.st_histo.setVisible(key in HISTO)
        v.exif.setVisible(key in HISTO and bool(v.exif.text()))
        self.auto.setVisible(key == "light")
        super().open(key)
        self._zone(key == "masks")
        if key != "crop":
            self.fc.shell.s.setValue(self._key("open"), "1")

    def drop(self) -> None:
        super().drop()
        self._zone(True)                                  # lo último: al devolver los paneles se pasa por Luz

    def _zone(self, on: bool) -> None:
        """El velo y las guías de la máscara son de Máscaras: en otro panel se esconden (y no se tocan) y al volver siguen como estaban."""
        if on == self.zone:
            return
        self.zone, show = on, self.view.b_mshow
        if not on:
            self.veil = show.isChecked()
            show.setChecked(False)
        elif self.veil:
            self.veil = False
            show.setChecked(True)
        self.view.canvas.update()

    def close(self) -> None:
        super().close()
        self.fc.shell.s.setValue(self._key("open"), "0")

    def title(self, key: str) -> str:
        return tr(PAGES[key])

    def width_of(self, key: str) -> int:
        return self.view.refs.width() + 24 if key == "refs" else super().width_of(key)

    def need_h(self, w: int) -> int:
        v = self.view
        if self.at in ("presets", "refs"):
            return 760
        body = v.st_pages[self.at].widget()
        body.layout().activate()
        h = body.layout().totalHeightForWidth(w - 31) if body.layout().hasHeightForWidth() else body.sizeHint().height()
        lay = self.panel.layout()
        lay.invalidate()
        return h + lay.sizeHint().height() - v.st_stack.sizeHint().height() + 8

    # ------------------------------------------------------------ colocar lo demás
    def photo(self):
        return self.view.canvas

    def can_compare(self) -> bool:
        v = self.view
        return v.cur is not None and v.canvas.pm is not None and not v.crop_mode and not v.survey.isVisible()

    def lay_extra(self, d: dict, show: bool, m: list) -> None:
        v, r = self.view, d["r"]
        self.d = d
        floor = d["floor"]
        if show and self.film_on:
            x = d["left"] if self.pen_side() != "left" else self.bar.geometry().right() + 13
            right = r.right() + 1 - EDGE_GAP
            if self.pen_side() == "right":
                right = self.bar.x() - 12
            self.strip.setGeometry(x, floor - STRIP, max(200, right - x), STRIP)
            m[3] = r.bottom() + 1 - (floor - STRIP) + 8
            if self.at:
                self.panel.setFixedHeight(min(self.panel.height(), max(160, floor - STRIP - 8 - self.panel.y())))
            floor -= STRIP + 8
            self._marks()
        if self.at and not (show and self.film_on):
            self.panel.setMinimumHeight(0)
            self.panel.setMaximumHeight(16777215)
        self.strip.setVisible(show and self.film_on)
        nav = show and v.canvas.zoom.active and not v.survey.isVisible()
        if nav:
            low = floor if self.film_on or self.host is self.view or self.pen_side() else min(floor, d["bottom"] - self.fc.d["group"] - 8)
            x = d["left"] if not (self.pen_side() == "left") else max(self.bar.geometry().right(), self.panel.geometry().right() if self.at else 0) + 13
            self.nav.move(x, low - self.nav.height())
        self.nav.setVisible(nav)
        note = not v.banner.isHidden() and v.isVisible()          # espera respuesta: Tab no la esconde
        if note:
            FBK.place_band(self.note, v.banner_txt, d["top"], d["left"], r.right() + 1 - EDGE_GAP, self.fc.d["group"])
        self.note.setVisible(note)
        if v.survey.isVisible() and show:                # varias fotos a la vez: ninguna debajo de los mandos
            m[1] = max(0, d["top"] - r.top())
            m[3] = max(m[3], r.bottom() + 1 - d["floor"])
        # al recortar, las esquinas del marco tienen que poder cogerse: la foto entera, entre los mandos
        pad = (12, 12, 12, 12) if not show else (24, max(12, d["top"] - r.top() + 4), 24, max(12, r.bottom() + 1 - m[3] - d["floor"] + 12))
        pad = pad if v.crop_mode else (0, 0, 0, 0)
        if v.canvas.pad != pad:
            v.canvas.pad = pad
            v.canvas.update()
        self.sync_blank()
        self.float_canvas()

    def float_canvas(self) -> None:
        """Lo que Studio enseña sobre la foto: la pista del pincel, encima de las tareas; los avisos, arriba."""
        v, c = self.view, self.view.canvas
        d = getattr(self, "d", None)
        if d is None:
            return
        at = c.mapTo(v, QPoint(0, 0)).y() + d["r"].top()
        top = max(8, d["top"] - at) if self.showing() else 18
        low = c.height() - max(8, at + c.height() - d["floor"] + 4) if self.showing() else c.height() - 24
        if not self.note.isHidden():
            top += self.note.height() + 8
        v.st_pill.adjustSize()
        v.st_pill.move((c.width() - v.st_pill.width()) // 2, low - v.st_pill.height())
        v.st_toast.setFixedWidth(min(v.st_toast.fontMetrics().horizontalAdvance(v.st_toast.text()) + 40, max(240, c.width() - 80)))
        v.st_toast.adjustSize()
        v.st_toast.move((c.width() - v.st_toast.width()) // 2, top)
        v.st_prog.setGeometry(0, 0, c.width(), 3)

    # ------------------------------------------------------------ menús
    def _pop(self, m: QMenu, b) -> None:
        self._menu = m if b is self.bt["more"] else None
        b.set_on(True)
        up = m.sizeHint()
        at = b.mapToGlobal(QPoint(b.width() + 8, 0) if self.pen_side() == "left" else QPoint(-up.width() - 8, 0) if self.pen_side()
                           else QPoint(0, -up.height() - 12))
        m.exec(at)
        self._menu = None
        self.soon.start()

    def _compare(self, mode: str) -> None:
        self.view.set_compare(mode)
        self.sync()

    def more_menu(self, b) -> None:
        m = QMenu(b)
        self.fill_more(m)
        self._pop(m, b)

    def fill_more(self, m: QMenu) -> None:
        """Lo que no está en la barra ni en un panel. El menú Foto de la P sigue teniéndolo todo."""
        v, sh = self.view, self.fc.shell
        has, many = v.cur is not None, len(v.film.selectedItems()) > 1

        def add(text, fn, on=True, checked=None, menu=m):
            a = menu.addAction(tr(text), fn)
            a.setEnabled(bool(on))
            if checked is not None:
                a.setCheckable(True)
                a.setChecked(bool(checked))
            return a
        words = {t[0]: t[1] for t in TASKS if t}
        for k in [t[0] for t in TASKS if t and t[0] in self.hidden]:      # lo que no ha cabido
            add(words[k], lambda k=k: self.press(k), checked=self.is_on(k))
        if self.hidden:
            m.addSeparator()
        self.before_sub(m)
        add("Referencias", lambda: self.press("refs"), checked=self.at == "refs")
        m.addSeparator()
        add("Copiar ajustes  (Ctrl+Mayús+C)", v.copy_settings, has)
        add("Pegar ajustes  (Ctrl+Mayús+V)", v.paste_settings, has and v.clip is not None)
        add("Sincronizar las elegidas con esta", v.sync_selected, has)
        add("Propagar a fotos de Events…", lambda: SL.propagate(v, v.st_shell), v.st_prop_chip.isEnabled())
        add("Restablecer la foto", v.reset, has)
        add("Guardar una instantánea…", v.take_snapshot, has)
        m.addSeparator()
        add("Prueba de color", lambda: v.b_proof.click(), has, bool(v._proof))
        add("Prueba de color: perfil y espacio de trabajo…", v._proof_menu, has)
        m.addSeparator()
        add("Encuesta: las elegidas a la vez  (N)", v.toggle_survey, many or v.survey.isVisible(), v.survey.isVisible())
        add("Combinar en HDR…", lambda: v.merge_photos("hdr"), many)
        add("Combinar en panorama…", lambda: v.merge_photos("pano"), many)
        m.addSeparator()
        add("Versión ilustrada (vector)…", v.convert_to_vector, has)
        add("Abrir directamente en VECTOR", v.illustration_to_vector, has)
        add("Retocar en Edits", lambda: v.cur and sh.studio_to_edits(v.cur.path), has)

    def before_sub(self, m: QMenu) -> None:
        sub = m.addMenu(tr("Antes y después"))
        for mode, text in (("off", "Normal"), ("full", "Ver el antes  (\\)"), ("v", "Cortina vertical  (Y)"), ("h", "Cortina horizontal")):
            a = sub.addAction(tr(text), lambda mode=mode: self._compare(mode))
            a.setCheckable(True)
            a.setChecked(self.view.canvas.cmp.mode == mode)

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

    # ------------------------------------------------------------ la foto
    def sync(self) -> None:
        super().sync()
        if self.solo or not self.fc.on or not hasattr(self, "mt_btn"):
            return
        v = self.view
        for k in ("brush", "erase", "dropper"):
            self.mt_btn[k].setChecked(v.st_tool == k)
        m = v._mask() if v.cur else None
        self.mt_btn["show"].setChecked(v.b_mshow.isChecked())
        self.mt_btn["active"].setChecked(bool(m and m.get("enabled", True)))
        for k in ("show", "active"):
            self.mt_btn[k].setEnabled(m is not None)

    def _keeps(self) -> bool:
        """Se está trabajando sobre la foto con este panel: tocarla no lo cierra."""
        v = self.view
        return self.at in ("masks", "crop", "refs") or bool(v._picking) or v.st_tool in ("brush", "erase", "dropper", "crop")

    def eventFilter(self, obj, e):
        t = e.type()
        if obj is self.view.banner:
            if t in (QEvent.ShowToParent, QEvent.HideToParent):
                self.soon.start()
        elif t == QEvent.MouseButtonPress and e.button() == Qt.LeftButton and not self._keeps():
            self.touch()
        elif t in (QEvent.Wheel, QEvent.MouseButtonRelease, QEvent.MouseButtonDblClick, QEvent.Resize):
            self.soon.start()
        return False


def _parents(w, stop):
    p = w.parentWidget()
    while p is not None and p is not stop:
        yield p
        p = p.parentWidget()
