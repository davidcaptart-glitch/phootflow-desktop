"""RENDER en el marco nuevo (D-493, trozo 14; dibujo `final/render.png`): el selector Escena · Imagen, sus tareas, el árbol a la derecha y las vistas junto al nombre.

Reparte lo que ya hay en `render_panels.Ui` y `RenderView`, sin cambiarlos. El visor llega hasta los bordes. Planta, Alzado, Perfil e Isométrica salen antes de la
cámara del render, que no se mueve; «3D» vuelve a ella (D-502). Las vistas y cómo se encaja la pieza en el hueco son las de FORMS (`forms_frame`)."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, Qt, QTimer
from PySide6.QtWidgets import QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu, QScrollArea, QToolButton, QVBoxLayout, QWidget

import brand_icons as BI
import forms_frame as OF
import render_panels as RP
import shell_buttons as B
import shell_frame_tasks as FT
import shell_inside as IN
import shell_inside_old as IN_OLD
import theme as T
from edits_frame import Tool
from render3d import glsl
from render3d import shots as SH
from shell_frame import Group
from ui import chip

tr = FT.tr
PAGES = {"pieces": "Escena", "lights": "Luces", "materials": "Materiales", "env": "Entorno", "camera": "Cámara", "size": "Tamaño", "focus": "Enfoque",
         "expo": "Exposición", "output": "Salida", "results": "Resultados"}
TAB = {"pieces": "scene", "lights": "light", "env": "light", "materials": "materials", "results": "result"}       # la pestaña de siempre que pone al día cada página
PAGE = {"scene": "pieces", "light": "lights", "materials": "materials", "camera": "camera", "result": "results"}
KIND = {"node": ("scene", "obj"), "light": ("light", "light"), "env": ("light", "env"), "shot": ("camera", "cam"), "": ("scene", "obj")}
PLACE = (("move", "Mover", "M"), ("rotate", "Girar", "Q"), ("scale", "Escalar", "S"), ("measure", "Medir", "T"))
QUALITY = (("draft", "Borrador"), ("normal", "Normal"))


def _go(aid: str) -> None:
    from actions import bind as AB
    AB.run("render." + aid, external=False)


def dress_start(f: QFrame, pre: str, key: str, env: str = "", mode: str = "", tone: str = "") -> None:
    """Viste la tarjeta de «aún no hay nada» con `shell_inside`; sin `tone`, como estaba. `pre`: los nombres de siempre, «rd» en RENDER y «fm» en SCULPT."""
    f.__dict__.pop("theme_changed", None)
    IN.dress(f, "")
    logo = f.findChild(QLabel, pre + "Logo")
    logo.setPixmap(BI.pixmap(key, 44))
    for lb in f.findChildren(QLabel, pre + "Lbl"):
        lb.setText(IN_OLD.sentence(lb.text()) if tone else lb.text().upper())
    if not tone:
        return
    IN.dress(f, key, env, mode)

    def more() -> None:                                                   # al cambiar de noche a día, `shell_inside` rehace su parte: esta va detrás otra vez
        _start_css(f, pre, tone, mode)
    f.theme_changed = more
    _start_css(f, pre, tone, mode)


def _start_css(f: QFrame, pre: str, tone: str, mode: str) -> None:
    f.setStyleSheet(f.styleSheet() + f"""
QFrame#{pre}Empty {{ background: {T.SURFACE}; border: 1px solid {T.EDGE}; border-radius: 14px; }}
QLabel#{pre}Title {{ {T.ui_css(T.UI_TITLE)} font-size: 19px; font-weight: 600; color: {T.TEXT_STRONG}; }}
QLabel#{pre}Hint, QLabel#{pre}Body {{ font-size: 14px; color: {T.TEXT_SOFT}; }}
QLabel#{pre}Lbl {{ {T.ui_css(T.UI_TITLE)} font-size: 14px; font-weight: 600; letter-spacing: 0px; color: {T.TEXT_SOFT}; }}
QPushButton#primary, QPushButton#primary:hover, QPushButton#chip:checked {{ background: {tone}; border-color: {tone}; color: {T.INK}; font-weight: 700; }}
QPushButton#primary:focus {{ border-color: {T.TEXT_STRONG}; }}
QPushButton#chip {{ min-height: {IN.HIT[mode] - 2}px; max-height: {IN.HIT[mode] - 2}px; padding: 0 8px; }}
""")


class Stage(FT.Deck):
    """Lo común de los módulos con visor 3D de un solo juego de piezas (RENDER y SCULPT): el hueco libre, las filas de encima de la barra y las vistas."""
    names: dict = {}                                                      # la palabra de cada página del panel
    row_icons: dict = {}                                                  # el dibujo de cada herramienta de las filas (`assets/interfaz/barra/`)
    ready = False
    stage = job = None                                                    # el visor (con lo que ocupe su sitio) y lo que se está haciendo
    pad_in, _pad, _seen, free = (0, 0, 0, 0), None, None, QRect()

    mute = OF.FormsDeck.mute                                              # escondido mientras dure el marco; lo que el módulo le pida se cumple al volver
    _views = OF.FormsDeck._views
    _name_fits = OF.FormsDeck._name_fits
    _aim = OF.FormsDeck._aim
    _where = staticmethod(OF.FormsDeck._where)

    def apart(self) -> bool:
        """Si la zona de trabajo se queda entre los grupos en vez de llegar a los bordes."""
        return self.view.viewer.layout3d.mode == "quad"

    def moved(self) -> None:
        """Ha cambiado el hueco."""

    def busy(self) -> bool:
        return False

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

    def _box(self, *ws) -> QWidget:
        """Piezas de siempre juntas, para llevarlas de una página a otra."""
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(7)
        for x in ws:
            lay.addWidget(self.take(x))
        return w

    def put_text(self, w, text: str) -> None:
        old = w.text()
        w.setText(text)
        self._undo.append(lambda: w.setText(old))

    def _make_rows(self, rows: dict) -> None:
        """Las filas de encima de la barra: {tarea: (nombre, [(clave, palabra, tecla, ayuda)], qué hacer)}."""
        self.rows = {}
        for task, (name, items, fn) in rows.items():
            g = Group(self.view, tr(name))
            g.cut, g.square = 14, True
            bs = {}
            for k, t, key, tip in items:
                b = bs[k] = B.ToolButton(self.row_icons[k], tr(t), key, self.env, tr(tip)) if k in self.row_icons else Tool(tr(t), key, self.env, tr(tip))
                b.setParent(g)
                b.clicked.connect(lambda _=False, k=k, fn=fn: fn(k))
            self.rows[task] = (g, bs)
            self.extra.append(g)

    def _grid(self, task: str, cols: int, keys: bool):
        """La fila en tantas columnas, con sus teclas o sin ellas; devuelve lo que mide."""
        g, bs = self.rows[task]
        lay = g.layout()
        if lay is None:
            lay = QGridLayout(g)
            lay.setContentsMargins(5, 5, 5, 5)
            lay.setSpacing(0)
        for n, x in enumerate(bs.values()):
            x.hint = x.key_hint if keys else ""
            x.updateGeometry()
            lay.addWidget(x, n // cols, n % cols)
        lay.invalidate()
        lay.activate()
        return lay.sizeHint()

    def _lay_rows(self, show: bool) -> int:
        """Pone la fila de la tarea y lo que se está haciendo; devuelve lo que ocupan encima de la barra."""
        side = self.pen_side()
        cls = {"pen": "pick_pen", "touch": "pick_touch"}.get(self.fc.mode, "pick")
        used, b = 0, self.bar.geometry()
        top = self.sel.y() if self.sel is not None and self._up else b.y()
        for task, (g, bs) in self.rows.items():
            on = show and task == self.task and task not in self.away()
            g.setVisible(on)
            if not on:
                continue
            for k, x in bs.items():
                x.set_mode(cls)
                x.set_key(self.env, self.fc.shade(self.env))
                x.set_on(self._row_on(task, k))
            if side:
                z = self._grid(task, 1, True)
                g.setGeometry(b.right() + 7 if side == "left" else b.x() - 6 - z.width(), b.y(), z.width(), z.height())
                continue
            r, p = self.area()["r"], self.panel
            left, right = r.left() + 6, r.right() - 6
            low = self.at and p.y() + p.height() > top - 2 * b.height()   # el panel llega hasta aquí abajo
            if low and p.x() - 8 - left >= 520:
                right = p.x() - 8
            z = self._grid(task, len(bs), True)
            if z.width() > right - left:                                  # justo: las teclas se quedan en la ayuda de cada una
                z = self._grid(task, len(bs), False)
            if z.width() > right - left:                                  # y si aun así no cabe, en dos líneas
                z = self._grid(task, (len(bs) + 1) // 2, False)
            mid = b.x() + self.bt[task].geometry().center().x() if task not in self.hidden else b.center().x()
            g.setGeometry(max(left, min(mid - z.width() // 2, right - z.width())), top - z.height() - 6, z.width(), z.height())
            if low and g.geometry().intersects(p.geometry()):             # en un hueco estrecho, el panel acaba encima de la fila
                p.resize(p.width(), max(120, g.y() - 8 - p.y()))
            used = z.height() + 6
        busy = show and self.busy()
        if self.job is not None:
            self.job.setVisible(busy)
        if busy:
            z = self.job.layout().sizeHint()
            w = max(z.width(), min(460, b.width()))
            y = (self.area()["bottom"] if side else top - used) - z.height() - 6
            x = b.x() + (0 if side else (b.width() - w) // 2)
            if not side and self.at and self.panel.y() + self.panel.height() > y:
                x = min(x, self.panel.x() - w - 8)
            self.job.setGeometry(max(0, x), y, w, z.height())
            used += 0 if side else z.height() + 6
        return used

    def side_w(self) -> int:
        g = self.rows.get(self.task, (None,))[0]
        return self.bar.width() + (6 + g.width() if g is not None else 0)

    def hole_in(self, w: QWidget) -> QRect:
        if not self.free.isValid() or not self.showing():
            return w.rect()
        at = w.mapTo(self.host, QPoint(0, 0)) if self.host is not w else QPoint(0, 0)
        return self.free.translated(-at) & w.rect()

    def place(self) -> None:
        if self.ready:
            super().place()

    def lay_extra(self, d: dict, show: bool, m: list) -> None:
        r = d["r"]
        used = self._lay_rows(show)
        a = max(r.left() + m[0], d["left"] if self.pen_side() != "left" else 0)
        b = r.right() + 1 - (m[2] if show else 0)
        top = d["top"]
        if self.sel is not None and self.host is self.view and self.sel.y() < r.top() + 60:
            top = max(top, self.sel.geometry().bottom() + 7)
        low = min(d["floor"], r.bottom() + 1)
        self.free = QRect(a, top, max(1, b - a), max(1, low - used - top)) if show else r
        pad = (max(0, a - r.left()), max(0, top - r.top()), max(0, r.right() + 1 - b), max(0, r.bottom() + 1 - low)) if show else (0, 0, 0, 0)
        m[:] = [0, 0, 0, 0]
        quad = self.apart()
        if quad and show:
            pad = (*pad[:3], pad[3] + used)
        out, pad = (pad, (0, 0, 0, 0)) if quad else ((0, 0, 0, 0), pad)     # las cuatro vistas, solo en el hueco: si no, medio dibujo queda debajo
        box = self.stage.parentWidget().layout()
        if box.contentsMargins() != FT._margins(out):
            box.setContentsMargins(*out)
        self.pad_in = pad
        vw = self.view.viewer
        off = (pad[2], max(0, pad[1] - 6))
        if vw.cube_off != off:
            vw.cube_off = off
            vw.update()
        clear = (max(pad[0], pad[2]) + 8, max(pad[1], pad[3] + used) + 8) if any(pad) else (0, 0)
        if vw.clear != clear:                                             # el encuadre entero a la vista: la cámara no se mueve
            vw.clear = clear
            vw.update()
        if pad != self._pad:
            self._pad = pad
            QTimer.singleShot(0, self, self.refit)
            self.moved()
        self._floating()
        self.v_box.setVisible(self.view.isVisible() and self.alone() and not self.fc.tucked)
        QTimer.singleShot(0, self, self._name_fits)

    def refit(self) -> None:
        """Cambia el hueco: si la escena estaba encajada se vuelve a encajar; si no, o si se mira por la cámara, no se toca."""
        vw = self.view.viewer
        if self.ready and vw.shot is None and vw.sc and self._seen == (self._where(vw), vw):
            vw.fit()

    def look(self, k: str) -> None:
        if k == "quad":
            self.quad(self.view.viewer.layout3d.mode != "quad")
        else:
            if self.view.viewer.layout3d.mode == "quad":
                self.quad(False)
            self.view.viewer.set_view(k)
        self.sync()

    PIN = True

    def title(self, key: str) -> str:
        return tr(self.names[key])

    def width_of(self, key: str) -> int:
        return 360 if self.fc.mode == "touch" else 330

    def eventFilter(self, obj, e):
        t = e.type()
        if t == QEvent.MouseButtonPress and e.button() == Qt.LeftButton and self.view.tool() == "select":
            self.touch()
        elif t == QEvent.Resize:
            self.soon.start()
        return False


class RenderDeck(Stage):
    env, names = "render", PAGES
    parts = (("scene", "Escena", ("select", "place", "pieces", "lights", "materials", "env")),
             ("image", "Imagen", ("camera", "size", "focus", "expo", "output", "quality", "results")))
    icons = {"select": "elegir_2d", "place": "mover_3d", "pieces": "piezas", "lights": "luces", "materials": "materiales", "env": "entorno", "camera": "camara",
             "size": "medida", "focus": "enfoque", "expo": "exposicion", "output": "tipo_salida", "quality": "calidad", "results": "resultados",
             "go": "renderizar", "more": "mas"}
    row_icons = {"move": "mover_3d", "rotate": "girar", "scale": "escalar", "measure": "medir", "draft": "borrador_imagen", "normal": "imagen",
                 **{k: "prop_" + k.replace(":", "x") for k in SH.RATIOS}}
    overflow = ("quality", "focus", "env", "expo", "select", "materials", "results", "size", "output")
    whole = tr("Todo dentro del encuadre")
    specs = (("select", "Elegir", "Tocar una pieza para elegirla (V)", (), None), ("place", "Colocar", "Mover, girar, escalar y medir", ("Escalar",), None), None,
             ("pieces", "Piezas", "Lo que hay en la escena, y dónde está", ("88",), None), ("lights", "Luces", "Las luces: preparadas o una a una", ("88",), None),
             ("materials", "Materiales", "La biblioteca, y el material de cada pieza", ("88",), None),
             ("env", "Entorno", "Lo que hay alrededor: estudio, foto de 360° o fondo infinito", ("Fondo infinito",), None),
             ("camera", "Cámara", "Objetivo, distancia y altura", ("85 mm",), None), ("size", "Tamaño", "La proporción y los píxeles", ("9:16",), None),
             ("focus", "Enfoque", "El diafragma, y dónde sale nítido", ("Todo nítido",), None), ("expo", "Exposición", "Más clara o más oscura, y el color", ("+0,5",), None), None,
             ("output", "Salida", "Imagen, giro de 360° o vídeo, y solo una zona", ("Giro 360°",), None), ("quality", "Calidad", "Rápida para probar o limpia para entregar", ("Borrador",), None),
             ("results", "Resultados", "Lo que ya has renderizado", ("88",), None), None,
             ("go", "Renderizar", "Hace la imagen con la cámara elegida (F12)", (), None), ("more", "Más", "Lo demás de Render", (), None))

    # ------------------------------------------------------------ montar
    def build(self) -> None:
        v = self.view
        ui = self.ui = v.ui
        self.task, self._menu, self._menu_of, self.back, self.many = "", None, "", False, ("", None)
        self.stage = ui.center
        self.add_tasks([t and (t[0], tr(t[1]), tr(t[2]), t[3], None) for t in self.specs])
        was = ui.tab
        self._undo.append(lambda: (ui.show_tab(was), ui.place(), v.viewer.update()))                     # lo último: como estaba
        self.real_tab, self.inside = ui.show_tab, False
        for w in (v.layout().itemAt(0).widget(), ui.left, ui.right, ui.bar.parentWidget(), ui.tools, ui.views, ui.pills, *(f.strip for f in ui.folds)):
            if w is not None:
                self.mute(w)
        self.put(ui, "fit_bar", lambda: None)
        for n, f in enumerate(ui.folds):
            self.put(f, "set_open", lambda on, remember=True, n=n: self._fold(n, on))
            self.put(f, "is_open", lambda: self.inside or bool(self.at))
            self.put(f, "touch", lambda n=n: None if n else self.touch())
        self._pages()
        self._rows()
        self._job()
        self._views()
        self._stage()
        self.put(ui, "show_tab", self._show_tab)
        self.ready = True
        at = self.fc.shell.s.value(self._key("open"), "pieces")
        if at in PAGES and at != "results":
            self.open(at)

    def _fold(self, n: int, on: bool) -> None:
        if self.ready:
            if on and not self.at:
                self.open(PAGE[self.ui.tab] if n else "pieces")
            elif not on:
                self.close()

    # ------------------------------------------------------------ las páginas del panel
    def _slot(self, page: str, lay, *names) -> None:
        at = QVBoxLayout()
        at.setSpacing(8)
        lay.addLayout(at)
        self.slots[page] = (at, names)

    def _old(self, key: str) -> QWidget:
        """Una página de siempre entera; al apagar vuelve a su sitio."""
        st, w = self.ui.pages, self.ui.page[key]
        i = st.indexOf(w)
        st.removeWidget(w)
        self._undo.append(lambda: st.insertWidget(i, w))
        w.show()
        return w

    def _pages(self) -> None:
        v, ui, self.pages, self.slots = self.view, self.ui, {}, {}

        def item(lay, i):
            return lay.itemAt(i).widget()
        light, cam = (ui.page[k].widget().layout() for k in ("light", "camera"))
        hint, rec, one, env = (item(light, i) for i in range(4))
        cam_do, cb = item(cam, 1), ui.c_box.layout()
        region = ui.c_region_off.parentWidget()
        focus = item(cb, cb.indexOf(ui.c_dof) + 1)
        self.boxes = {"obj": self._box(ui.o_none, ui.o_box, ui.o_src), "light": self._box(one), "env": self._box(env),
                      "cam": self._box(ui.c_name, ui.c_focal, ui.c_dist, ui.c_high, ui.c_lock, ui.c_thirds)}
        # Escena: el árbol, lo que se añade y, debajo, lo elegido
        lay = self._page("pieces")
        plus = next(b for b in ui.left.findChildren(QToolButton) if b.text() == "＋")
        self.put_text(plus, tr("＋  Añadir a la escena"))
        low, high = ui.tree.minimumHeight(), ui.tree.maximumHeight()
        lay.addWidget(self.take(ui.tree))
        self._undo.append(lambda low=low, high=high: (ui.tree.setMinimumHeight(low), ui.tree.setMaximumHeight(high)))
        lay.addWidget(self.take(plus))
        self._slot("pieces", lay, *self.boxes)
        lay.addStretch(1)
        # Luces
        lay = self._page("lights")
        lay.addWidget(self.take(hint))
        lay.addWidget(RP.label("AÑADIR", "rdLbl"))
        lay.addWidget(RP.flow(*(RP.button(t, lambda k=k: v.add_light(k)) for k, t in (("area", "Luz de área"), ("sun", "Sol"), ("spot", "Foco"), ("point", "Bombilla")))))
        lay.addWidget(self.take(rec))
        self._slot("lights", lay, "light")
        lay.addWidget(self.take(ui.c_auto))
        lay.addStretch(1)
        # Materiales
        lay = self._page("materials")
        lay.addWidget(RP.flow(RP.button("Pintar con un clic", lambda: v.set_tool("paint"), "Toca una pieza para ponerle el material elegido (B)"),
                              RP.button("Copiar de otra pieza", lambda: v.set_tool("dropper"), "Toca una pieza para copiar el suyo (I)")))
        lay.addWidget(self._old("materials"), 1)
        old = ui.page["materials"]
        self._undo.append(lambda: lay.removeWidget(old))
        # Entorno
        lay = self._page("env")
        lay.addWidget(RP.flow(RP.button("Foto de 360°…", v.photo_dialog, "La luz y los reflejos de un sitio de verdad"),
                              RP.button("Fondo infinito", v.add_backdrop, "Suelo y pared en una curva, detrás de la pieza")))
        lay.addWidget(self.take(ui.p_box))
        lay.addWidget(RP.label("ESCENA PREPARADA", "rdLbl"))
        from render_view import READY
        ready = []
        for k, t, *_x in READY:
            b = chip(tr(t), checkable=False)
            b.setToolTip(tr("Luz, fondo y cámara ya puestos; el modelo no cambia"))
            b.clicked.connect(lambda _=False, k=k: v.ready(k))
            ready.append(b)
        lay.addWidget(RP.flow(*ready))
        self._slot("env", lay, "env")
        lay.addStretch(1)
        # Cámara, Tamaño, Enfoque y Exposición
        lay = self._page("camera")
        self.cams = RP.Pick("Cámara", [], lambda i: v.select("shot", i))
        lay.addWidget(self.cams)
        lay.addWidget(self.take(cam_do))
        self._slot("camera", lay, "cam")
        lay.addWidget(self.take(ui.x_box))
        lay.addStretch(1)
        lay = self._page("size")
        h = QHBoxLayout()
        for s in ui.c_size:
            h.addWidget(self.take(s), 1)
        lay.addLayout(h)
        lay.addWidget(RP.label("La proporción, encima de la barra. Con otra, la cámara no se mueve."))
        lay.addStretch(1)
        for key, ws in (("focus", (ui.c_f, ui.c_dof, focus)), ("expo", (ui.c_ev, ui.c_tone, ui.c_glow, ui.c_glow_r, ui.c_mirror, ui.c_mirror_b, ui.c_alpha, ui.c_shade))):
            lay = self._page(key)
            for w in ws:
                lay.addWidget(self.take(w))
            lay.addStretch(1)
        # Salida
        lay = self._page("output")
        h = QHBoxLayout()
        h.setSpacing(6)
        for b in ui.outs.values():
            self.put_text(b, b.accessibleName())
            h.addWidget(self.take(b), 1)
        lay.addLayout(h)
        for w in (ui.fmt, ui.turn, ui.opens, ui.secs, ui.sim):
            lay.addWidget(self.take(w))
        low, high = ui.secs.minimumWidth(), ui.secs.maximumWidth()
        ui.secs.setMinimumWidth(0)
        ui.secs.setMaximumWidth(16777215)
        self._undo.append(lambda low=low, high=high: (ui.secs.setMinimumWidth(low), ui.secs.setMaximumWidth(high)))
        lay.addWidget(RP.label("ZONA", "rdLbl"))
        lay.addWidget(self.take(ui.c_region))
        lay.addWidget(self.take(region))
        self.all_btn = RP.button("Renderizar todas las cámaras", lambda: _go("output.all"))
        lay.addWidget(self.all_btn)
        lay.addStretch(1)
        self.pages["results"] = self._old("result")
        self.no_cam = [ui.c_name, ui.c_focal, ui.c_dist, ui.c_high, ui.c_lock, ui.c_thirds, *ui.c_size, ui.c_f, ui.c_dof, focus, ui.c_ev, ui.c_tone, ui.c_glow, ui.c_glow_r, ui.c_mirror, ui.c_mirror_b, ui.c_alpha, ui.c_auto,
                       ui.c_region, region]
        for w in self.pages.values():
            self.panel.box.addWidget(w, 1)
            w.hide()

        def off():
            for k, w in self.pages.items():
                w.hide()
                if k != "results":
                    w.setParent(None)
                    w.deleteLater()
        self._undo.insert(1, off)                                         # cuando ya ha vuelto cada pieza
        for w in (self.panel, *self.boxes.values()):
            for q in w.findChildren(QLabel, "rdLbl"):
                self.put_text(q, q.text().capitalize())

    # ------------------------------------------------------------ las filas y lo que se está haciendo
    def _rows(self) -> None:
        v = self.view
        self._make_rows({"place": ("Colocar", [(k, t, key, t) for k, t, key in PLACE], v.set_tool),
                         "size": ("Tamaño", [(k, k, "", k) for k in SH.RATIOS], lambda k: v.edit_shot(size=SH.ratio_size(k, max(v.shot()["size"])))),
                         "quality": ("Calidad", [(k, t, "", t) for k, t in QUALITY], lambda k: v.set_output(quality=k))})

    def apart(self) -> bool:
        return self.view.viewer.layout3d.mode == "quad" and self.ui.tab != "result"

    def moved(self) -> None:
        self.ui.picture.update()

    def quad(self, on: bool) -> None:
        self.ui.set_views("quad" if on else "single")

    def _job(self) -> None:
        """«42 % · quedan ~10 s · Pausar · Cancelar», encima de la barra mientras se hace."""
        ui = self.ui
        w = ui.bar.widget(1)
        ui.bar.removeWidget(w)
        self._undo.append(lambda: ui.bar.insertWidget(1, w))
        g = self.job = Group(self.view, tr("Renderizando"))
        h = QHBoxLayout(g)
        h.setContentsMargins(14, 5, 8, 5)
        h.addWidget(w)
        w.show()
        low = ui.prog.minimumWidth()
        ui.prog.setMinimumWidth(180)
        self._undo.append(lambda: ui.prog.setMinimumWidth(low))
        self.put_text(w.layout().itemAt(0).widget(), tr("Renderizando"))
        self.extra.append(g)

    def busy(self) -> bool:
        j = self.view.job()
        return j is not None and not j.is_final

    def _row_on(self, task: str, k: str) -> bool:
        v, s = self.view, self.view.shot()
        if task == "place":
            return v.tool() == k
        if task == "quality":
            return v.output["quality"] == k
        return s is not None and self.ratio() == k

    def ratio(self) -> str:
        s = self.view.shot()
        if s is None:
            return ""
        w, h = s["size"]
        return next((k for k, (a, b) in SH.RATIOS.items() if abs(w / h - a / b) < .002), tr("A medida"))

    # ------------------------------------------------------------ el visor
    def _stage(self) -> None:
        v, ui, vw = self.view, self.ui, self.view.viewer
        place = ui.place

        def placed():
            place()
            self._floating()
        self.put(ui, "place", placed)
        fit, look = vw._fit_views, vw.set_view

        def fitted(only=None):
            fit(only)
            if vw.shot is None:                                           # por la cámara manda su encuadre
                self._aim(vw)
        self.put(vw, "_fit_views", fitted)

        def set_view(name, pane=None):
            """Mirar desde planta es para colocar: la cámara del render no se mueve, y con «3D» se vuelve a ella."""
            if name != "persp" and v.through:
                v.look_through(False)
                self.back = True
            look(name, pane)
            if name == "persp" and self.back and pane in (None, vw.layout3d.main):
                v.look_through(True)
            if v.through:
                self.back = False
            self.soon.start()
        self.put(vw, "set_view", set_view)
        self.put(vw, "cube_off", (0, 0))
        self.put(vw, "clear", (0, 0))
        box = ui.picture.rect_of

        def rect_of(img):
            """El render acabado, entero en el hueco."""
            r = self.hole_in(ui.picture)
            k = min((r.width() - 24) / max(img.width(), 1), (r.height() - 24) / max(img.height(), 1))
            if k <= 0:
                return box(img)
            w, h = img.width() * k, img.height() * k
            return QRectF(r.x() + (r.width() - w) / 2, r.y() + (r.height() - h) / 2, w, h)
        self.put(ui.picture, "rect_of", rect_of)
        ui.tree.itemClicked.disconnect(ui._tree_click)
        ui.tree.itemClicked.connect(self._tree_click)
        self._undo.append(lambda: ui.center.parentWidget().layout().setContentsMargins(0, 0, 0, 0))
        links = ((v.changed, self.soon.start), (v.selected, self._chosen), (v.jobChanged, self._jobbed), (vw.layoutChanged, self.soon.start), (vw.cameraChanged, self._turned),
                 (v.docChanged, self._count))
        for sig, fn in links:
            sig.connect(fn)
        vw.installEventFilter(self)
        self._undo.append(lambda: (vw.removeEventFilter(self), [sig.disconnect(fn) for sig, fn in links], ui.tree.itemClicked.disconnect(self._tree_click),
                                   ui.tree.itemClicked.connect(ui._tree_click)))
        QTimer.singleShot(0, self, self._count)

    def _turned(self, _i: int) -> None:
        self.soon.start()                                                 # al girar se sale de planta: el botón lo dice

    def _jobbed(self, _i: str) -> None:
        if self.busy() != self.job.isVisible():
            self._count()
        elif self.job.isVisible():
            self.place()

    def _count(self) -> None:
        """Cuántos renders tiene la escena (se lee del disco: solo al abrirla y al acabar uno)."""
        if self.ready:
            v = self.view
            self.many = (v.doc["id"], None if v.empty and v.fresh else len(v.renders()))
            self.soon.start()

    def _floating(self) -> None:
        """Los avisos y la tarjeta del principio, en el hueco que dejan los grupos."""
        ui, r = self.ui, self.hole_in(self.ui.center)
        ui.toast.move(r.center().x() - ui.toast.width() // 2, r.bottom() - ui.toast.height() - 10)
        ui.empty.move(max(0, r.center().x() - ui.empty.width() // 2), max(r.top(), r.center().y() - ui.empty.height() // 2))

    # ------------------------------------------------------------ las vistas
    # ------------------------------------------------------------ valores
    def value(self, key: str) -> str:
        v, s = self.view, self.view.shot()
        doc, o = v.doc, v.output
        if key == "place":
            return tr({k: t for k, t, _h in PLACE}.get(v.tool(), ""))
        if key == "pieces":
            return str(sum(1 for n in doc["nodes"] if not n.get("parent") and n.get("role") != "backdrop") or "")
        if key == "lights":
            return str(len(doc["lights"]) or "")
        if key == "materials":
            return str(len({p["mat"] for n in doc["nodes"] if n["mesh"] and n.get("role") != "backdrop" for p in doc["meshes"][n["mesh"]]["prims"] if p["mat"]}) or "")
        if key == "env" and s and s.get("plate") and not s["transparent"]:
            return tr("Tu foto")
        if key == "env" and doc["env"].get("grad"):
            return tr("Degradado")
        if key == "env":
            if any(n.get("role") == "backdrop" for n in doc["nodes"]):
                return tr("Fondo infinito")
            e = doc["env"]["kind"]
            return tr("Foto de 360°") if e == "photo" else tr(glsl.ENVIRONMENTS.get(e, {}).get("name", ""))
        if key == "output":
            return tr(dict(RP.OUTPUTS)[o["kind"]])
        if key == "quality":
            return tr(dict(QUALITY).get(o["quality"], ""))
        if key == "results":
            n = self.many[1] if self.many[0] == doc["id"] else None
            return str(n) if n else ""
        if s is None:
            return ""
        if key == "camera":
            return f"{s['focal']:.0f} mm"
        if key == "size":
            return self.ratio()
        if key == "focus":
            return f"f/{s['fstop']:g}".replace(".", ",") if s["fstop"] else tr("Todo nítido")
        if key == "expo":
            return f"{s['exposure']:+.1f}".replace(".", ",") if s["exposure"] else "0,0"
        return ""

    def short(self, key: str, value: str) -> str:
        """Junto al dibujo, las cifras; el fondo, la salida y la calidad, en la ayuda."""
        return "" if key in ("place", "env", "output", "quality") or key == "focus" and not value.startswith("f/") else value

    def is_on(self, key: str) -> bool:
        if key == self._menu_of or key == "go" and self.busy():
            return True
        if key in self.rows:
            return self.task == key or self.at == key
        if key == "select":
            return self.view.tool() == "select" and not self.task and not self.at
        return key == self.at and not (key == "pieces" and self.task == "place")

    # ------------------------------------------------------------ pulsar
    def press(self, key: str) -> None:
        v = self.view
        if key == "more":
            m = self._menu = QMenu(self.bt["more"])
            self._menu_of = key
            self.fill_more(m)
            b, z, side = self.bt["more"], m.sizeHint(), self.pen_side()
            b.set_on(True)
            m.exec(b.mapToGlobal(QPoint(b.width() + 8, 0) if side == "left" else QPoint(-z.width() - 8, 0) if side else QPoint(0, -z.height() - 12)))
            self._menu, self._menu_of = None, ""
        elif key == "go":
            v.render()
        elif key == "select":
            self.task = ""
            v.set_tool("select")
        elif key == "place":
            on = self.task != "place"
            self.task = "place" if on else ""
            v.set_tool("move" if on else "select")
        elif key == "quality":
            self.task = "" if self.task == key else key
        elif key in PAGES:
            on = self.at != key
            if v.tool() in ("move", "rotate", "scale", "measure") and key != "pieces":
                v.set_tool("select")
            self.task = key if on and key in self.rows else ""
            self.open(key) if on else self.close()
        self.sync()

    def choose(self, part: str) -> None:
        super().choose(part)
        if self.task and self.part_of(self.task) != part:
            if self.task == "place":
                self.view.set_tool("select")
            self.task = ""
        self.sync()

    def _show_tab(self, k: str) -> None:
        """Lo que RENDER pide por su nombre de siempre: atajos, menú Ventana, acabar un render…"""
        if self.at == "pieces" and k == KIND[self.view.item[0]][0] and k != "materials":
            self.tab(k)
        else:
            if self.task and self.task != PAGE[k]:
                self.task = ""
            self.open(PAGE[k])

    def tab(self, k: str) -> None:
        """La pestaña de siempre, que es quien pone al día sus mandos; el panel lo lleva el marco."""
        self.inside = True
        try:
            self.real_tab(k)
        finally:
            self.inside = False

    def _tree_click(self, i, _c) -> None:
        self._chosen()

    def _chosen(self) -> None:
        """En «Escena», lo elegido enseña lo suyo debajo del árbol, sea pieza, luz, entorno o cámara."""
        if self.at == "pieces":
            tab, box = KIND[self.view.item[0]]
            if self.ui.tab != tab:
                self.tab(tab)
            for k, w in self.boxes.items():
                w.setVisible(k == box)
        self.soon.start()

    # ------------------------------------------------------------ el panel
    def open(self, key: str) -> None:
        if key not in self.pages:
            return
        at, names = self.slots.get(key, (None, ()))
        for n in names:
            at.addWidget(self.boxes[n])
            self.boxes[n].show()
        for k, w in self.pages.items():
            w.setVisible(k == key)
        self.tab(TAB.get(key, "camera"))
        super().open(key)
        if key == "pieces":
            self._chosen()
        elif key == "results":
            self._count()
        self.fc.shell.s.setValue(self._key("open"), key)

    def close(self) -> None:
        if self.at == "results":                                          # al cerrar se vuelve a la escena
            self.tab("scene")
        if self.task in PAGES:
            self.task = ""
        super().close()
        self.fc.shell.s.setValue(self._key("open"), "")

    def need_h(self, w: int) -> int:
        if self.at in ("materials", "results"):
            return 760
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
        v, ui = self.view, self.ui
        if self.task == "place" and v.tool() not in ("move", "rotate", "scale", "measure"):
            self.task = ""
        elif not self.task and v.tool() in ("move", "rotate", "scale", "measure"):
            self.task = "place"                                           # con su tecla
            self.set_part("scene")
        has = v.shot() is not None
        for w in self.no_cam:
            w.setVisible(has)
        self.cams.setVisible(len(v.doc["shots"]) > 1)
        rows = [(s["name"], s["id"]) for s in v.doc["shots"]]
        if rows != [(self.cams.box.itemText(i), self.cams.box.itemData(i)) for i in range(self.cams.box.count())]:
            self.cams.box.clear()
            for t, i in rows:
                self.cams.box.addItem(t, i)
        if has:
            self.cams.set(v.shot()["id"])
        self.all_btn.setVisible(len(rows) > 1)
        n = sum(1 for i in ui._items() if i.parent() is None or i.parent().isExpanded())
        most = 14 if not v.item[0] else max(5, min(14, (v.height() - 400) // 60))          # con algo elegido, lo suyo se ve debajo sin desplazarse
        ui.tree.setFixedHeight(max(1, min(n, most)) * max(30, ui.tree.sizeHintForRow(0)) + 6)
        lay, tone = v.viewer.layout3d, self.fc.color(self.env)
        now = "quad" if lay.mode == "quad" else getattr(lay.cams[lay.active], "view", "")
        for k, b in self.v_btn.items():
            b.look(tone, k == now, self.fc.mode or "mouse")
        super().sync()

    def paint(self, tone: str) -> None:
        self.ui.l_list.tone, self.ui.l_list.ink = tone, B.INK
        self.ui.l_list.viewport().update()
        hit = {"touch": 44, "pen": 36}.get(self.fc.mode, 34) - 2
        for g in (self.panel, self.job):
            name = "QWidget#mcPanel " if g is self.panel else ""
            g.setStyleSheet(self.view.styleSheet() + (FT.css(tone, self.fc.mode) if name else "") + f"""
{name}QLabel#rdLbl {{ {T.ui_css(T.UI_TITLE)} font-size: 13px; font-weight: 600; letter-spacing: 0px; color: {T.TEXT_SOFT}; padding-top: 4px; }}
{name}QLabel#rdHint, {name}QCheckBox {{ font-size: 13px; color: {T.TEXT_SOFT}; }}
{name}QScrollArea, {name}QScrollArea > QWidget > QWidget {{ background: transparent; border: 0; }}
{name}QPushButton, {name}QToolButton#rdBtn {{ {T.ui_css(T.UI_TEXT)} min-height: {hit}px; padding: 0 9px; font-size: 13px; border: 1px solid {T.SURFACE_3}; border-radius: 9px;
    background: {T.SURFACE_3}; color: {T.TEXT_STRONG}; }}
{name}QPushButton:hover, {name}QToolButton#rdBtn:hover {{ border-color: {T.EDGE_HOVER}; }}
{name}QPushButton:disabled {{ color: {T.MUTED}; }}
{name}QPushButton:checked, {name}QPushButton#rdOut:checked, {name}QPushButton#primary {{ background: {tone}; border-color: {tone}; color: {B.INK}; font-weight: 600; }}
{name}QPushButton#mcSmall {{ background: transparent; border-color: transparent; color: {T.TEXT_SOFT}; font-weight: 400; }}
{name}QPushButton#mcSmall:checked {{ background: {T.SURFACE_3}; border-color: transparent; color: {T.TEXT_STRONG}; }}
{name}QProgressBar#rdProg::chunk {{ background: {tone}; border-radius: 3px; }}
{name}QTreeWidget#rdTree {{ {T.ui_css(T.UI_TEXT)} font-size: 14px; }}
{name}QTreeWidget#rdTree::item:selected {{ background: {T.SURFACE_4}; color: {T.TEXT_STRONG}; }}
""")
        dress_start(self.ui.empty, "rd", "render", self.env, self.fc.mode or "mouse", tone)
        self.ui.empty.setFixedWidth(680 if self.fc.mode == "touch" else 570)
        self.ui.place()

    def drop(self) -> None:
        self.ready = False
        dress_start(self.ui.empty, "rd", "render")
        self.ui.empty.setFixedWidth(470)
        self.ui.place()
        self.ui.l_list.tone, self.ui.l_list.ink = RP.ACCENT, T.BG
        super().drop()
        self.view.ui.sync()

    # ------------------------------------------------------------ Más
    def fill_more(self, m: QMenu) -> None:
        """Lo que no está en la barra ni en un panel. El menú de la P sigue teniéndolo todo."""
        v, ui = self.view, self.ui
        words = {t[0]: t[1] for t in self.specs if t}

        def add(menu, text, fn, on=None):
            a = menu.addAction(tr(text), fn)
            if on is not None:
                a.setCheckable(True)
                a.setChecked(bool(on))
        for k in [t[0] for t in self.specs if t and t[0] in self.hidden]:
            add(m, words[k], lambda k=k: self.press(k), self.is_on(k))
        if self.hidden:
            m.addSeparator()
        sub = m.addMenu(tr("Vistas"))
        lay = v.viewer.layout3d
        for k, text, _s in OF.VIEWS:
            add(sub, "Perspectiva" if k == "persp" else text, lambda k=k: self.look(k),
                lay.mode == "quad" if k == "quad" else lay.mode != "quad" and getattr(lay.cams[lay.active], "view", "") == k)
        sub.addSeparator()
        add(sub, "Ver por la cámara", lambda: v.look_through(not v.through), v.through)
        if v.item[0]:
            sub = m.addMenu(tr("Lo elegido"))
            for a in ui.item_menu(*v.item).actions():
                sub.addAction(a)
        sub = m.addMenu(tr("Archivo"))
        ui._fill_file(sub)
        sub = m.addMenu(tr("Añadir"))
        ui._fill_add(sub)
        add(m, "Atajos de RENDER", lambda: _go("window.help"))

    # ------------------------------------------------------------ «Vista»
    def view_marks(self) -> list:
        v, ui, out = self.view, self.ui, []

        def mark(text, on, fn, tip):
            c = QCheckBox(tr(text))
            c.setToolTip(tr(tip))
            c.setChecked(bool(on))
            c.toggled.connect(fn)
            out.append(c)
        mark("Vista en vivo", v.viewer.live, ui.set_live, "Al parar, la imagen se ve como saldrá (Mayús+V)")
        mark("Ver por la cámara", v.through, v.look_through, "Ver y mover por la cámara elegida, con su encuadre")
        mark("Guías de tercios", v.viewer.thirds, ui._thirds, "Dos líneas a cada lado, para componer. No salen en la imagen")
        return out

    def zoom(self, what: str) -> None:
        v, vw = self.view, self.view.viewer
        if what in ("fit", "100"):
            v.fit_camera()
        else:
            i = vw.layout3d.active
            vw.layout3d.cams[i].zoom(1 / 1.25 if what == "+" else 1.25)
            vw.cameraChanged.emit(i)
            vw.update()
        self.soon.start()
