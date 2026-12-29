"""EVENTS en el marco nuevo (D-493, trozo 6; dibujo `final/events.png`, inventario en docs/marco_c.md).

Reparte lo que ya hay en `Main` y `events_layout`: las tareas abajo con su selector «Revisar · Ajustar · Entregar» (D-505), la tira en su grupo y la
ficha de la derecha en el panel. Cada tarea **pulsa lo de siempre** (`events_layout.do`, `set_mode`…). Sin analizar, solo enseña cómo empezar."""
from __future__ import annotations


import shiboken6
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QMenu, QPushButton, QScrollArea, QStackedWidget, QVBoxLayout, QWidget

import events_layout as EVL
import shell_buttons as B
import shell_frame_tasks as FT
import theme as T
from shell_frame import EDGE_GAP, Group

tr = FT.tr
# clave, palabra, ayuda, valores de muestra (la medida no baila), decisión (D-499)
TASKS = [("folder", "Abrir carpeta", "Elegir la carpeta de la sesión", (), ""),
         ("analyze", "Analizar", "Pasada rápida para revisar antes de exportar: no mueve ni borra nada", ("8888 fotos",), ""),
         ("auto", "Procesar todo", "Analiza, elige y exporta la sesión sin parar", (), ""),
         ("progress", "Progreso", "Pasos, fotos en curso y tiempo que queda", ("100 %",), ""),
         ("cancel", "Cancelar", "Para lo que está haciendo", (), ""),
         ("loupe", "Lupa", "La foto grande con la tira debajo", ("888 de 888",), ""),
         ("grid", "Rejilla", "Todas las fotos en rejilla", (), ""),
         ("compare", "Comparar", "Dos fotos lado a lado: la que tenías elegida queda fija y la otra es la que eliges en la tira", (), ""),
         ("review", "Revisar", "La ventana de revisión, una a una. Se guarda sola", ("faltan 888",), ""), None,
         ("approve", "Aprobar", "Conservar y editar (P)", ("8888",), "yes"),
         ("discard", "Descartar", "Descartar (X)", ("ojos cerrados",), "no"),
         ("photo", "Esta foto", "Exposición, look y LUT de esta foto, y los ajustes de la sesión", ("+0,0",), ""),
         ("crop", "Recorte", "Formato de la entrega de esta foto", ("Original",), ""),
         ("level", "Enderezar", "Girar esta foto", ("−8,8°",), ""),
         ("bw", "B/N", "Esta foto en blanco y negro", ("Alto contraste",), ""),
         ("ai", "Mejorar", "Mejorar con IA: enfoca, limpia, restaura caras y aclara esta foto", (), ""),
         ("presets", "Presets", "Elegir cómo se ven las fotos de la sesión", (), ""),
         ("pick", "Entrégame", "Dices cuántas fotos quieres entregar y te propongo cuáles", (), ""),
         ("adelanto", "Adelanto", "Unas pocas fotos, hoy mismo, mientras preparas el resto", (), ""),
         ("export", "Exportar", "Exporta las aprobadas como está configurada la sesión (Ctrl+E)", ("8888 fotos",), ""),
         ("drive", "A Drive", "Exporta la sesión y la sube a Google Drive con su enlace", (), ""),
         ("out", "Carpeta", "Abrir la carpeta de salida", (), ""), None,
         ("more", "Más", "Lo demás de Events", (), "")]
PAGES = {"photo": "Esta foto", "crop": "Recorte", "level": "Enderezar", "bw": "Blanco y negro", "ai": "Mejorar con IA", "refs": "Referencias"}
START, BUSY = ("folder", "analyze", "auto"), ("progress", "cancel")
NEEDS = ("approve", "discard", "crop", "level", "bw", "ai")                 # las que piden una foto elegida
STRIP = 104


class EventsDeck(FT.Deck):
    env = "events"
    specs = TASKS
    icons = {"folder": "carpeta", "analyze": "analizar", "auto": "todo", "progress": "progreso", "cancel": "cancelar", "loupe": "lupa", "grid": "rejilla",
             "compare": "comparar", "review": "revisar", "approve": "aprobar", "discard": "descartar", "photo": "esta_foto", "crop": "recorte",
             "level": "enderezar", "bw": "bn", "ai": "mejorar", "presets": "presets", "pick": "entregame", "adelanto": "adelanto", "export": "exportar",
             "drive": "nube", "out": "salida", "more": "mas"}
    parts = (("review", "Revisar", ("loupe", "grid", "compare", "review", "approve", "discard")),
             ("adjust", "Ajustar", ("photo", "crop", "level", "bw", "ai", "presets")),
             ("deliver", "Entregar", ("pick", "adelanto", "export", "drive", "out")))
    overflow = ("out", "drive", "compare", "presets", "ai", "review", "grid", "bw", "level")

    # ------------------------------------------------------------ montar
    def build(self) -> None:
        m = self.view
        self.add_tasks([t and (t[0], tr(t[1]), tr(t[2]), t[3], None) for t in TASKS])
        for t in TASKS:
            if t and t[4]:
                self.bt[t[0]].decision = t[4]
        self._menu = None
        self.wide = True                                 # la sesión a la vista; no, con «Presets» o «Entrégame» ocupando la pantalla
        ctx = m.ev_ok.parentWidget()
        self.hide_for_now(ctx)
        self.hide_for_now(m.ev_histo.parentWidget())
        self.hide_for_now(m.ev_hint)
        self.hide_for_now(m.ev_export)
        self._panel()
        self._strip()
        self._note()
        self._blank()
        self.put(m.preview, "_area", lambda: QRectF(m.preview.rect()))
        for w in (m.preview, m.ev_cmp2):
            w.installEventFilter(self)
            self._undo.append(lambda w=w: w.removeEventFilter(self))
        m.p_ang.valueChanged.connect(self._turned)
        m.p_fmt.currentTextChanged.connect(self._shaped)
        self._undo.append(lambda: (m.p_ang.valueChanged.disconnect(self._turned), m.p_fmt.currentTextChanged.disconnect(self._shaped)))
        self._keys()
        g = self.steps = Group(m, tr("Pasos"))
        g.square = True
        self.steps_lay = QHBoxLayout(g)
        self.steps_lay.setContentsMargins(5, 0, 5, 0)
        self.steps_lay.setSpacing(0)
        self.step_of: list = []                          # (botón de la página, el suyo en la barra)
        self.extra.append(g)
        if self.fc.shell.s.value(self._key("open"), "1") == "1":
            self.open("photo")

    def _blank(self) -> None:
        w = self.blank = FT.Blank(self.view.ev_center, self.env, lambda: self.press("analyze" if self.view.src.text().strip() else "folder"))
        n = self.none = FT.Blank(self.view.grid, self.env, self._all)
        b = self.none_strip = QPushButton(self.view.grid)                   # lo mismo en la tira, en una línea
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda _=False: self._all())
        b.setStyleSheet(f"QPushButton {{ border: 0; background: {T.SURFACE}; color: {T.TEXT_SOFT}; {T.ui_css(T.UI_TEXT)} font-size: 15px; }}"
                        f" QPushButton:hover, QPushButton:focus {{ color: {T.TEXT_STRONG}; text-decoration: underline; }}")
        b.hide()
        self._undo.append(lambda: [(x.hide(), x.setParent(None), x.deleteLater()) for x in (w, n, b)])
        apply = self.view.apply_filter

        def filtered():
            apply()
            self.sync_none()
        self.put(self.view, "apply_filter", filtered)

    def _all(self) -> None:
        """Quita lo que esconde todas las fotos."""
        m = self.view
        m.people_bar.clear()
        m.seg_btn["all"].click()

    def sync_none(self) -> None:
        """La rejilla o la tira sin ninguna foto que enseñar: se dice por qué y cómo volver."""
        m, g, b = self.view, self.view.grid, self.none_strip
        empty, grid = bool(g.count()) and all(g.item(i).isHidden() for i in range(g.count())), self.mode() == "grid"
        self.none.setVisible(empty and grid)
        b.setVisible(empty and not grid)
        if not empty:
            return
        title = {"fav": tr("Ninguna favorita todavía"), "drop": tr("Ninguna descartada"), "warn": tr("Ninguna foto con avisos")}.get(m.filter, tr("Ninguna foto con este filtro"))
        if grid:
            self.none.setGeometry(g.viewport().geometry())
            self.none.say(self.fc, title, tr("Las demás siguen en «Todas»."), tr("Ver todas"))
        else:
            b.setText(f"{title}. " + tr("Ver todas") + " ›")
            b.setGeometry(g.viewport().geometry())
            b.raise_()

    def sync_blank(self) -> None:
        self.sync_none()
        m, c = self.view, self.view.ev_center
        good = any(p.thumb and not p.error for p in m.photos)
        same = self.mode() == "compare" and good and m.ev_cmp2.a is m.cur
        if self.working() and not good:
            say = (tr("Analizando la sesión"), tr("Las fotos irán saliendo aquí. No se mueve ni se borra nada."), "")
        elif not m.src.text().strip():
            say = (tr("Elige la carpeta de la sesión"), tr("La que tiene los RAW o los JPG del evento."), tr("Abrir carpeta"))
        elif not self.ready():
            say = (tr("Analiza la sesión para empezar"), tr("PhootFlow mira cada foto y te propone cuáles entregar. No mueve ni borra nada."), tr("Analizar"))
        elif same:
            say = (tr("Elige la otra foto"), tr("Toca en la tira la foto con la que quieres compararla."), "")
        else:
            return self.blank.hide()
        half = c.width() // 2 if same else 0
        self.blank.setGeometry(half, 0, c.width() - half, c.height())
        self.blank.say(self.fc, *say, works=not m.src.text().strip())
        if not m.ev_toast.isHidden():
            m.ev_toast.raise_()

    def _cells(self) -> None:
        """En Rejilla, las columnas llenan el ancho."""
        m = self.view
        cell = None
        if self.mode() == "grid" and self.wide:
            room = m.grid.width() - m.grid.verticalScrollBar().sizeHint().width() - 6
            n = max(1, room // 210)
            w = room // n - 4
            cell = QSize(w, 178 + round((min(w, 330) - 206) * .66))
        if cell != getattr(m, "ev_cell", None):
            m.ev_cell = cell
            m.grid.doItemsLayout()

    def _keys(self) -> None:
        """Las teclas de la ventana de revisión, también en la Lupa y la Rejilla (inventario, punto 2). Las de siempre no cambian."""
        m = self.view
        sc = [QShortcut(QKeySequence(k), m._ev_page, fn) for k, fn in (
            ("A", lambda: self.press("approve")), ("R", lambda: self.press("discard")), ("B", lambda: EVL.do(m, "bw")),
            ("I", lambda: EVL.do(m, "ai")), ("C", lambda: m.cur is not None and self.press("crop")),
            ("E", lambda: self.has_photo() and m.request_studio.emit(m.cur)), ("Shift+E", lambda: self.has_photo() and m.request_edits.emit(m.cur)),
            ("\\", lambda: m.set_compare("off" if m.preview.cmp.mode == "full" else "full")),
            ("Ctrl+C", self.copy_edit), ("Ctrl+V", self.paste_edit))]
        self._undo.append(lambda: [x.setParent(None) or x.deleteLater() for x in sc])

    def picking(self) -> bool:
        """«Entrégame» o «Adelanto» ocupan la pantalla."""
        page = getattr(self.view, "pick_view", None)
        return page is not None and not page.isHidden()

    def drop_steps(self) -> None:
        pages = getattr(self.view, "_pick_views", {}).values()
        for b, x in self.step_of:
            if shiboken6.isValid(b) and any(p.foot.indexOf(b) >= 0 for p in pages):       # los del paso de antes ya están retirados
                b.show()
            x.hide()
            x.deleteLater()
        self.step_of = []

    def sync_steps(self) -> None:
        """«Entrégame» ocupa la pantalla: los botones de cada paso (su pie) salen en la barra de abajo y se pulsan los de siempre."""
        page = getattr(self.view, "pick_view", None)
        on = page is not None and page.isVisible() and self.host is not self.view and not self.tucked
        now = [page.foot.itemAt(i).widget() for i in range(page.foot.count())] if on else []
        now = [b for b in now if isinstance(b, QPushButton) and b.text()]
        if on and not page.property("mcSteps"):
            page.setProperty("mcSteps", True)
            page.installEventFilter(self)
        if [b for b, _x in self.step_of] != now:
            self.drop_steps()
            for b in now:
                x = B.WordButton(b.text(), "", self.env, b.toolTip())
                x.clicked.connect(lambda _=False, b=b: (b.click(), self.soon.start()))
                self.steps_lay.addWidget(x)
                x.show()                                   # cuenta ya al medir la barra: si no, el primer ajuste sale con la barra vacía
                self.step_of.append((b, x))
                b.hide()
        full = any(b.property("mcValue") for b, _x in self.step_of)          # con valores, como la barra de tareas
        cls = self.fc.mode if full else {"pen": "pick_pen", "touch": "pick_touch"}.get(self.fc.mode, "pick")
        for b, x in self.step_of:
            if b.isVisible():
                b.hide()
            x.set_on(b.objectName() in ("primary", "inMain") and b.isEnabled())       # apagado, sin color: en naranja parecía que se podía pulsar
            x.set_here(bool(b.property("mcHere")))
            x.set_word(b.property("mcWord") or b.text())
            x.set_value(b.property("mcValue") or "")
            x.setToolTip(b.toolTip())
            x.setEnabled(b.isEnabled())
            x.set_key(self.env, self.fc.shade(self.env))
            x.set_mode(cls)
        g = self.steps
        if self.step_of:
            self.steps_lay.activate()
            w, fc = self.steps_lay.sizeHint().width(), self.fc
            h = self.steps_lay.sizeHint().height() + 14 if full else fc.d["group"]
            lo = fc.low_left.geometry().right() + 13 if fc.has_left and not self.pen_side() else EDGE_GAP
            hi = fc.low_right.x() - 12 if fc.host is not None and not self.pen_side() else self.host.width() - EDGE_GAP
            g.setGeometry(max(lo, min((self.host.width() - w) // 2, hi - w)), fc.low_right.geometry().bottom() + 1 - h, min(w, hi - lo), h)
            g.raise_()
        g.setVisible(bool(self.step_of))
        if page is not None and page.isVisible():
            self._room(page)

    def _room(self, page) -> None:
        """Lo que «Entrégame» se aparta de los grupos del marco. En la dividida y en una ventana suelta no los hay."""
        if self.host is self.view or self.tucked:
            return page.make_room(EDGE_GAP, 12, EDGE_GAP, 12)
        r, fc = QRect(self.view.mapTo(self.host, QPoint(0, 0)), QWidget.size(self.view)), self.fc
        d = self.area()
        low = (self.steps if self.step_of else fc.low_right).y() - 12
        page.make_room(d["left"] + 8 - r.left(), d["top"] - r.top() + fc.__dict__.get("warn", 0), EDGE_GAP, max(8, r.bottom() + 1 - low))

    def has_photo(self) -> bool:
        ph = self.view.cur
        return ph is not None and not ph.error and bool(ph.thumb) and not self.working()

    def clip(self):
        """La edición copiada, la misma que en la revisión; vale para esta sesión."""
        held = getattr(self.view, "_edit_clip", None)
        return held[1] if held and held[0] == self.view.src.text().strip() else None

    def copy_edit(self) -> None:
        import review
        m = self.view
        if not self.has_photo():
            return
        prop = m.propagator()[0]
        if not prop.has_edit(m.cur):
            return EVL.toast(m, tr("Esta foto no tiene edición de Studio ni de Edits que copiar"))
        d = review.CopyDialog(m, prop, m.cur)
        if d.exec():
            clip = prop.make_clip(m.cur, d.groups(), d.layer_ids())
            if clip:
                m._edit_clip = (prop.folder, clip)
                EVL.toast(m, tr("Copiada: {d}. Pégala en otra foto con Ctrl+V").format(d=clip["desc"]))

    def paste_edit(self) -> None:
        m, clip = self.view, self.clip()
        if not self.has_photo():
            return
        if clip is None:
            return EVL.toast(m, tr("No hay ninguna edición copiada: Ctrl+C en una foto editada"))
        m.propagator()[0].apply(clip, [m.cur])
        m.set_keep(True)                                   # como en la revisión: pegar es aprobarla
        EVL.toast(m, tr("Pegada en {f}").format(f=m.cur.name))

    def _page(self, key: str) -> QVBoxLayout:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 8, 0)
        v.setSpacing(8)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sc.setWidget(w)
        self.pages[key] = sc
        self.stack.addWidget(sc)
        return v

    def _panel(self) -> None:
        m = self.view
        self.pages: dict[str, QWidget] = {}
        self.stack = QStackedWidget()
        self.panel.box.addWidget(self.stack, 1)
        # ---- Esta foto: nombre, estado y favorita; los ajustes de la sesión; lo de esta foto; histograma y dónde está
        v = self._page("photo")
        h = QHBoxLayout()
        h.setSpacing(6)
        h.addWidget(self.take(m.p_title), 1)
        self.star = self._btn("★", "Favorita (F): no cambia si se exporta", lambda: m.set_fav(self.star.isChecked()), True)
        self.star.setObjectName("mcSmall")
        self.star.setAccessibleName(tr("Favorita"))
        h.addWidget(self.star)
        v.addLayout(h)
        v.addWidget(self.take(m.ev_state))
        v.addWidget(self._soft("Ajustes de la sesión: cambian todas las fotos"))
        for s in m.ev_sliders.values():
            self.put(s, "on_drag", self.lone)
            self.put(s, "mc", self.fc.color(self.env))
            v.addWidget(self.take(s))
        v.addWidget(self._btn("¿Cómo editar esta sesión?", "Tipo de evento, look, LUT, formatos, descartes y qué exportar (Ctrl+Mayús+E)", m.open_setup))
        v.addWidget(self._soft("Solo esta foto"))
        g = QGridLayout()
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(6)
        for i, (name, w) in enumerate((("Exposición", m.p_ev), ("Look", m.p_look), ("Intensidad del LUT", m.p_lut))):
            g.addWidget(QLabel(tr(name)), i, 0)
            low = w.minimumWidth()
            w.setMinimumWidth(60)
            self._undo.append(lambda w=w, low=low: w.setMinimumWidth(low))
            g.addWidget(self.take(w), i, 1)
        g.setColumnStretch(1, 1)
        v.addLayout(g)
        v.addWidget(self.take(m.ev_histo))
        v.addWidget(self._soft("Esta foto también está en"))
        self.uses = QVBoxLayout()
        self.uses.setSpacing(6)
        v.addLayout(self.uses)
        old = m.ev_uses
        m.ev_uses = self.uses                            # `refresh` lo vuelve a llenar entero

        def back():
            m.ev_uses = old
            EVL.refresh(m)
        self._undo.append(back)
        v.addWidget(self.take(m.ev_pen))
        v.addStretch(1)
        # ---- Recorte
        v = self._page("crop")
        self.fmt_box = self._choices(v, m.p_fmt, "fmt")
        v.addWidget(self._btn("Recortar a mano en la revisión…", "El marco sobre la foto (C en la revisión)", lambda: EVL.review_here(m)))
        v.addStretch(1)
        # ---- Enderezar
        v = self._page("level")
        h = QHBoxLayout()
        h.addWidget(self.take(m.p_ang), 1)
        h.addWidget(self._btn("0°", "Sin giro", lambda: m.p_ang.setValue(0.0)))
        v.addLayout(h)
        v.addWidget(self._btn("Trazar el horizonte en la revisión…", "", lambda: EVL.review_here(m)))
        v.addStretch(1)
        # ---- B/N
        v = self._page("bw")
        self.bw_box = self._choices(v, m.p_bw, "bw")
        v.addStretch(1)
        # ---- Mejorar con IA
        v = self._page("ai")
        self.ai_on = self._btn("Mejorar esta foto", "Enfoca, limpia, restaura caras y aclara", lambda: EVL.do(m, "ai"), True)
        v.addWidget(self.ai_on)
        v.addWidget(self._soft("Se ve en la foto en unos segundos y se exporta así."))
        v.addWidget(self._btn("Qué mejora e intensidad, en la revisión…", "Enfocar y limpiar, caras, aclarar, intensidad y «A las sugeridas…» (I)",
                              lambda: EVL.review_here(m)))
        v.addStretch(1)
        # ---- Referencias
        rf = QWidget()
        rf.setObjectName("mcRefs")
        rv = QVBoxLayout(rf)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.addWidget(self.take(m.refs))
        m.refs.show()
        self.pages["refs"] = rf
        self.stack.addWidget(rf)
        fold = m.refs_fold
        for w in (fold.strip, fold.pin_btn, fold.fold_btn):
            if w is not None:
                self.hide_for_now(w)
        was = fold._open
        self.put(fold, "set_open", lambda on, remember=True: self.open("refs") if on else self.at == "refs" and self.close())
        self.put(fold, "toggle", lambda: self.press("refs"))
        self.put(fold, "is_open", lambda: self.at == "refs")
        self.put(fold, "touch", lambda: None)
        self._undo.append(lambda: (setattr(fold, "_open", was), fold._apply()))
        for w in (m.p_title, m.ev_state, m.ev_histo, m.p_ev, m.p_ang, m.p_look, m.p_lut, *m.ev_sliders.values()):
            w.show()

    def _btn(self, text: str, tip: str, fn, check: bool = False) -> QPushButton:
        b = QPushButton(tr(text))
        b.setToolTip(tr(tip))
        b.setCheckable(check)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda _=False: (fn(), self.sync()))
        return b

    def _soft(self, text: str) -> QLabel:
        x = QLabel(tr(text))
        x.setObjectName("mcSoft")
        x.setWordWrap(True)
        return x

    def _choices(self, box, combo, kind: str) -> dict:
        """Lo que ofrece un desplegable de siempre, a la vista en dos columnas. El desplegable sigue mandando."""
        m, out, g = self.view, {}, QGridLayout()
        g.setSpacing(6)
        box.addLayout(g)

        def choose(t):
            if m.cur is not None and combo.currentText() != t:
                self._own = True
                combo.setCurrentText(t)
                self._own = False
                EVL.refresh(m)

        def fill():
            while g.count():
                w = g.takeAt(0).widget()
                w.hide()
                w.deleteLater()
            out.clear()
            for i in range(combo.count()):
                t = combo.itemText(i)
                b = out[t] = self._btn(t, "", lambda t=t: choose(t), True)
                b.setObjectName("stAdd")
                g.addWidget(b, i // 2, i % 2)
        out_fill = self.__dict__.setdefault("_fills", {})
        out_fill[kind] = (combo, fill, out)
        fill()
        return out

    _own = False

    def _turned(self, _v) -> None:
        self.soon.start()

    def _shaped(self, _t) -> None:
        self.soon.start()

    def _strip(self) -> None:
        m = self.view
        g = self.strip = Group(m, tr("Fotos de la sesión"))
        g.cut = 18
        g.setStyleSheet("QFrame#evStrip, QListWidget#grid { background: transparent; border: 0; }")
        import assistant_ui as AU
        g.setProperty(AU.AVOID, True)                     # la mascota, encima de la tira
        self.strip_lay = QVBoxLayout(g)
        self.strip_lay.setContentsMargins(6, 0, 6, 0)
        self.take(m.ev_strip)
        # la cabecera con los filtros, en Rejilla; con la tira, en «Más»
        self.filters = QWidget()
        h = QHBoxLayout(self.filters)
        h.setContentsMargins(0, 4, 0, 6)
        h.setSpacing(6)
        self.f_btn = {}
        for k, b in m.seg_btn.items():
            x = self.f_btn[k] = self._btn(b.text(), "", b.click, True)
            x.setMinimumHeight(30)
            if k == "fav":
                x.setAccessibleName(tr("Favoritas"))
            h.addWidget(x)
        h.addStretch(1)
        lay = m.ev_strip.layout()
        lay.insertWidget(0, self.filters)
        self._undo.append(lambda: (lay.removeWidget(self.filters), self.filters.hide(), self.filters.setParent(None), self.filters.deleteLater()))
        fold = m.ev_fold
        for w in (fold.strip, fold.pin_btn, fold.fold_btn):
            if w is not None:
                self.hide_for_now(w)
        self.put(fold, "set_open", lambda on, remember=True: None)
        self.put(fold, "touch", lambda: None)
        self.extra.append(g)
        self._undo.append(lambda: EVL.set_mode(m, self.mode()))

    def _note(self) -> None:
        m = self.view
        g = self.note = Group(m, tr("Aviso"))
        lay = QHBoxLayout(g)
        lay.setContentsMargins(8, 2, 6, 2)
        self.take(m.banner)
        lay.addWidget(m.banner)
        m.banner.installEventFilter(self)
        self._undo.append(lambda: m.banner.removeEventFilter(self))
        m.people_bar.installEventFilter(self)
        self._undo.append(lambda: m.people_bar.removeEventFilter(self))
        self.extra.append(g)

    def margin_layout(self):
        return self.view._ev_page.layout()

    def drop(self) -> None:
        import events_pick_ui as EPK
        self.drop_steps()
        super().drop()
        EPK.dress(self.view, "")
        self.view.ev_tone, self.view.ev_cell = "", None
        self.view.grid.doItemsLayout()
        EVL.refresh(self.view)
        EVL.place_overlays(self.view)

    # ------------------------------------------------------------ en qué está la sesión
    def mode(self) -> str:
        return next((k for k, b in self.view.ev_mode_btn.items() if b.isChecked()), "loupe")

    def working(self) -> bool:
        w = self.view.worker
        return w is not None and w.isRunning()

    def ready(self) -> bool:
        return any(p.thumb or p.error for p in self.view.photos)

    def away(self) -> list[str]:
        """Sin analizar, solo cómo empezar; trabajando, cómo va y cancelar."""
        every = [k for k in self.bt if k != "more"]
        if self.working():
            return [k for k in every if k not in BUSY]
        if not self.ready():
            keep = ("analyze", "auto") if self.view.src.text().strip() else ("folder",)
            return [k for k in every if k not in keep]
        return super().away() + [*START, *BUSY]

    def has_sel(self) -> bool:
        return self.ready() and not self.working()

    def has_panel(self) -> bool:
        return self.ready() or self.at == "refs"

    def showing(self) -> bool:
        return self.wide and super().showing()

    # ------------------------------------------------------------ valores
    def short(self, key: str, value: str) -> str:
        if key == "bw":
            return tr("sí")                               # cuál es, en la ayuda: junto al dibujo dejaría un hueco en todas las demás
        return "".join(c for c in value if c.isdigit()) or value if key in ("review", "export", "analyze") else value

    def value(self, key: str) -> str:
        m = self.view
        ph = m.cur
        has = ph is not None and not ph.error and bool(ph.thumb)
        good = [p for p in m.photos if p.thumb and not p.error]
        if key == "analyze":
            return tr("{n} fotos").format(n=len(m.photos)) if m.photos else ""
        if key == "progress":
            return f"{100 * m.pb.value() // m.pb.maximum()} %" if m.pb.maximum() > 0 else "…"
        if key == "loupe":
            seen = sum(1 for i in range(m.grid.count()) if not m.grid.item(i).isHidden())
            at = sum(1 for i in range(m.grid.currentRow() + 1) if not m.grid.item(i).isHidden())
            return f"{at} de {seen}" if seen else FT.DASH
        if key == "review":
            left = sum(1 for p in good if not p.reviewed)
            return tr("faltan {n}").format(n=left) if left else tr("hecho")
        if key == "approve":
            return str(sum(1 for p in good if p.keep))
        if key == "discard":
            if has and not ph.keep and ph.reason:
                return tr("a mano") if ph.reason == "Descartada a mano" else ph.reason[:1].lower() + ph.reason[1:]
            return str(sum(1 for p in good if not p.keep))
        if key == "export":
            return tr("{n} fotos").format(n=sum(1 for p in good if p.keep))
        if not has:
            return FT.DASH if key in ("photo", *NEEDS) else ""
        if key == "photo":
            return f"{m.p_ev.value():+.1f}".replace(".", ",").replace("-", "−")
        if key == "crop":
            t = m.p_fmt.currentText()
            return t if t and t != "Original" else FT.DASH
        if key == "level":
            a = round(m.p_ang.value(), 1)
            return f"{a:.1f}°".replace(".", ",").replace("-", "−") if a else FT.DASH
        if key == "bw":
            return m.p_bw.currentText() if self._bw() else FT.DASH
        if key == "ai":
            return tr("Sí") if m.p_enh.isChecked() else FT.DASH
        return ""

    def _bw(self) -> bool:
        c = self.view.p_bw
        return c.currentIndex() not in (0, c.count() - 1)

    def is_on(self, key: str) -> bool:
        m, ph = self.view, self.view.cur
        if key in m.ev_mode_btn:
            return self.mode() == key
        if key in ("approve", "discard"):                # lleno, lo decidido; ninguno si nadie lo ha decidido (D-499)
            if ph is None or ph.error or not ph.thumb:
                return False
            return bool(ph.reviewed) and ph.keep == (key == "approve")
        if key == "more":
            return self._menu is not None
        return self.at == key

    # ------------------------------------------------------------ pulsar
    def press(self, key: str) -> None:
        m = self.view
        if key in m.ev_mode_btn:
            EVL.set_mode(m, key)
        elif key in ("approve", "discard"):
            EVL.do(m, key)
        elif key in PAGES:
            self.close() if self.at == key else self.open(key)
        elif key == "more":
            b = self.bt["more"]
            menu = QMenu(b)
            self.fill_more(menu)
            self._pop(menu, b)
        else:
            {"folder": lambda: self.fc.shell.open_folder(), "analyze": m.b_an.click, "auto": m.b_auto.click, "progress": m.show_progress, "cancel": m.do_cancel,
             "review": m.b_rev.click, "presets": lambda: EVL.open_presets(m), "pick": m.ev_pick.click, "adelanto": lambda: EVL.open_adelanto(m), "export": lambda: EVL.export_session(m),
             "drive": lambda: EVL.export_drive(m), "out": m.b_open.click}[key]()
        self.sync()

    def part_of(self, key: str) -> str:
        return "" if key == "photo" else super().part_of(key)              # el panel de la foto vale en cualquier parte

    def choose(self, part: str) -> None:
        if part != self.part and self.at and self.part_of(self.at):
            self.open("photo")
        super().choose(part)

    def open(self, key: str) -> None:
        self.stack.setCurrentWidget(self.pages[key])
        super().open(key)
        self.fc.shell.s.setValue(self._key("open"), "1")

    def close(self) -> None:
        super().close()
        self.fc.shell.s.setValue(self._key("open"), "0")

    def title(self, key: str) -> str:
        return tr(PAGES[key])

    def width_of(self, key: str) -> int:
        return self.view.refs.width() + 24 if key == "refs" else super().width_of(key)

    def need_h(self, w: int) -> int:
        if self.at == "refs":
            return 760
        body = self.pages[self.at].widget()
        body.layout().activate()
        lay = body.layout()
        h = lay.totalHeightForWidth(w - 31) if lay.hasHeightForWidth() else body.sizeHint().height()
        return h + self.panel.head.sizeHint().height() + 40

    def _pop(self, menu: QMenu, b) -> None:
        self._menu = menu
        b.set_on(True)
        z = menu.sizeHint()
        menu.exec(b.mapToGlobal(QPoint(b.width() + 8, 0) if self.pen_side() == "left" else QPoint(-z.width() - 8, 0) if self.pen_side()
                                else QPoint(0, -z.height() - 12)))
        self._menu = None
        self.soon.start()

    def fill_more(self, menu: QMenu) -> None:
        """Lo que no está en la barra ni en un panel. Los menús Sesión y Foto de la P siguen teniéndolo todo."""
        m = self.view
        ph = m.cur
        has = ph is not None and not ph.error and bool(ph.thumb)
        idle = not self.working()

        def add(text, fn, on=True, checked=None, to=menu):
            a = to.addAction(tr(text), fn)
            a.setEnabled(bool(on))
            if checked is not None:
                a.setCheckable(True)
                a.setChecked(bool(checked))
        words = {t[0]: t[1] for t in TASKS if t}
        for k in [t[0] for t in TASKS if t and t[0] in self.hidden]:
            add(words[k], lambda k=k: self.press(k), self.bt[k].isEnabled(), self.is_on(k))
        if self.hidden:
            menu.addSeparator()
        sub = menu.addMenu(tr("Qué fotos se ven"))
        for k, b in m.seg_btn.items():
            add("Favoritas ★" if k == "fav" else b.text(), b.click, True, m.filter == k, sub)
        add("Favorita ★  (F)", lambda: m.set_fav(not ph.fav), has and idle, has and ph.fav)
        cmp_ = menu.addMenu(tr("Antes y después"))
        for mode, text in (("off", "Normal"), ("full", "Ver el antes"), ("v", "Cortina vertical"), ("h", "Cortina horizontal")):
            add(text + {"full": "  (\\)", "v": "  (Y)"}.get(mode, ""), lambda mode=mode: m.set_compare(mode), has, m.preview.cmp.mode == mode, cmp_)
        add("Referencias", lambda: self.press("refs"), True, self.at == "refs")
        menu.addSeparator()
        add("Copiar la edición…  (Ctrl+C)", self.copy_edit, has and idle)
        add("Pegar la edición  (Ctrl+V)", self.paste_edit, has and idle and self.clip() is not None)
        add("Pegarla a varias, en la revisión…", lambda: EVL.review_here(m), has and idle)
        add("Retocar en Studio", lambda: m.request_studio.emit(ph), has)
        import video_shell as VS
        if VS.on():
            add("Hacer un vídeo con esta sesión…", lambda: VS.from_session(self.fc.shell), bool(m.src.text().strip()))
        add("Retocar en Edits", lambda: m.request_edits.emit(ph), has)
        if hasattr(m, "convert_to_vector"):
            add("Convertir la foto en vector…", m.convert_to_vector, has)
        menu.addSeparator()
        add("¿Cómo editar esta sesión?  (Ctrl+Mayús+E)", m.open_setup, idle)
        add("Procesar todo sin parar", m.b_auto.click, idle and m.b_auto.isEnabled())
        add("Volver a analizar", m.b_an.click, idle and m.b_an.isEnabled())
        doc = m.__dict__.get("_ev_print_doc")
        if doc:
            add(m.ev_ex_print.name_lbl.text(), m.ev_ex_print.click)

    def undo(self) -> None:
        EVL.do(self.view, "undo")
        self.sync()

    def can_undo(self) -> bool:
        return bool(self.view._ev_undo) and not self.working()

    def zoom(self, what: str) -> None:
        c = self.view.preview
        if c.pm is None:
            return
        mid, area, size, z = QRectF(c.rect()).center(), c._area(), c.pm.size(), c.zoom
        if what == "fit":
            z.pct is not None and z.toggle(mid, area, size)
        elif what == "100":
            z._set_level(1.0, area, size, mid)
        else:
            z.wheel(1 if what == "+" else -1, QPointF(mid), area, size)
        c.update()

    # ------------------------------------------------------------ colocar
    def sync(self) -> None:
        m = self.view
        if self.solo or not self.fc.on or not hasattr(self, "filters"):
            return
        page = not m._ev_page.isHidden()
        flota = page or self.picking()                    # «Entrégame» flota como la sesión; a «Presets», que lleva sus botones, se le deja su franja
        if (page, flota) != (self.wide, m.marco_flota):
            self.wide, m.marco_flota = page, flota
            QTimer.singleShot(0, self.fc, self.fc.refresh)
        for combo, fill, out in self._fills.values():
            if list(out) != [combo.itemText(i) for i in range(combo.count())]:
                fill()
            for t, b in out.items():
                b.setChecked(t == combo.currentText())
        ph = m.cur
        has = ph is not None and not ph.error and bool(ph.thumb) and not self.working()
        for k in NEEDS:
            self.bt[k].setEnabled(has)
        self.bt["export"].setEnabled(any(p.keep and p.thumb for p in m.photos))
        self.bt["drive"].setEnabled(self.bt["export"].isEnabled())
        self.star.setEnabled(has)
        self.star.setChecked(bool(has and ph.fav))
        self.ai_on.setEnabled(has)
        self.ai_on.setChecked(bool(has and m.p_enh.isChecked()))
        m.ev_pen.setVisible(self.fc.mode == "pen")
        for k, b in self.f_btn.items():
            b.setChecked(m.filter == k)
        super().sync()

    def paint(self, tone: str) -> None:
        import events_pick_ui as EPK
        EPK.dress(self.view, self.env, self.fc.shade(self.env), self.fc.mode)
        self.view.ev_tone = tone                          # la elegida en la Rejilla, en el color del módulo
        for s in self.view.ev_sliders.values():
            s.mc = tone
            s.track.setFixedHeight(40 if self.fc.mode == "touch" else 20)
            s.update()
        self.view.ev_state.setStyleSheet(f'QLabel[st="ok"] {{ color: {T.OK}; }} QLabel[st="drop"] {{ color: {T.DANGER_TEXT}; }}')
        self.filters.setStyleSheet(FT.css(tone, self.fc.mode).replace("QWidget#mcPanel ", ""))
        self.view.grid.viewport().update()

    def photo(self):
        return self.view.preview

    def can_compare(self) -> bool:
        return self.mode() == "loupe" and self.has_photo() and self.at != "crop"

    def lay_extra(self, d: dict, show: bool, m: list) -> None:
        v, r = self.view, d["r"]
        self.d = d
        grid = self.mode() == "grid"
        want = v.ev_center.parentWidget().layout() if grid else self.strip_lay
        import fold_panel as FP
        have = FP.find_layout(v.ev_strip)
        if have is not want:
            if have is not None:
                have.removeWidget(v.ev_strip)
            want.addWidget(v.ev_strip)
        v.ev_strip.show()
        if self.filters.isHidden() == grid:
            self.filters.setVisible(grid)
        any_ = bool(v.photos)
        if grid:
            m[0] = max(m[0], d["left"] - r.left() if self.pen_side() != "left" else self.bar.geometry().right() + 13 - r.left())
            m[1] = max(0, d["top"] - r.top() + self.fc.__dict__.get("warn", 0))
            m[3] = max(0, r.bottom() + 1 - d["floor"])
        elif show and any_:
            # las caras de «Personas» (o su aviso) aparecen, se pliegan y se quitan: la tira mide lo que lleva dentro
            h = EVL.fit_strip(v) + 8
            x = d["left"] if self.pen_side() != "left" else self.bar.geometry().right() + 13
            right = r.right() + 1 - EDGE_GAP if self.pen_side() != "right" else self.bar.x() - 12
            self.strip.setGeometry(x, d["floor"] - h, max(200, right - x), h)
            m[3] = r.bottom() + 1 - (d["floor"] - h) + 8
        if self.at:
            self.panel.setMinimumHeight(0)
            self.panel.setMaximumHeight(16777215)
            if show and any_ and not grid:
                low = self.strip.y() - 8 - self.panel.y()
                if self.panel.height() > low:
                    self.panel.resize(self.panel.width(), max(120, low))
        self.strip.setVisible(show and any_ and not grid)
        note = not v.banner.isHidden() and v.isVisible() and self.wide
        if note:
            z = self.note.sizeHint()
            w = min(z.width(), r.width() - 2 * EDGE_GAP)
            self.note.setGeometry(r.left() + (r.width() - w) // 2, d["top"], w, max(z.height(), self.fc.d["group"]))
        self.note.setVisible(note)
        self.float_toast()
        self.sync_steps()
        self.sync_blank()
        QTimer.singleShot(0, self, self._cells)

    def float_toast(self) -> None:
        """Lo que se está haciendo, centrado bajo los grupos de arriba."""
        v = self.view
        d = getattr(self, "d", None)
        if d is None or d["r"].isNull():
            return
        c = v.ev_center
        at = c.mapTo(v, QPoint(0, 0)).y() + d["r"].top()
        v.ev_toast.move(max(0, (c.width() - v.ev_toast.width()) // 2), max(8, d["top"] - at) + (self.note.height() + 8 if not self.note.isHidden() else 0))

    def eventFilter(self, obj, e):
        t = e.type()
        if obj is getattr(self.view, "pick_view", None):
            if t in (QEvent.ChildAdded, QEvent.LayoutRequest, QEvent.Hide, QEvent.Show):
                self.soon.start()
        elif obj is self.view.people_bar:
            if t in (QEvent.ShowToParent, QEvent.HideToParent, QEvent.LayoutRequest):
                self.soon.start()
        elif obj is self.view.banner:
            if t in (QEvent.ShowToParent, QEvent.HideToParent):
                self.soon.start()
        elif t == QEvent.MouseButtonPress and e.button() == Qt.LeftButton and self.at != "refs":
            self.touch()
        elif t == QEvent.Resize:
            self.soon.start()
        return False
