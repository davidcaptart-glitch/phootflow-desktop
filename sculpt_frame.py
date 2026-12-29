"""SCULPT en el marco nuevo (D-493, trozo 16; dibujo `final/sculpt.png`): el selector Esculpir · Construir · Pintar, los pinceles encima de la barra y las partes a la derecha.

Reparte lo que ya hay en `sculpt_panels.Ui` y `SculptView`, sin cambiarlos. Las pestañas de siempre siguen mandando por dentro: Pinceles = Esculpir, Malla y Crear =
Construir, Color = Pintar. El hueco libre, las filas y las vistas son las de RENDER (`render_frame.Stage`)."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QEvent, QObject, QRect, Qt, QTimer
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QMenu, QSizePolicy, QVBoxLayout, QWidget

import forms_frame as OF
import sculpt_panels as PN
import shell_buttons as B
import shell_frame_tasks as FT
import sculpt_look as LK
import theme as T
from render_frame import Stage, dress_start
from shell_frame import Group
from sculpt import doc as D
from sculpt.shapes import SHAPES

tr = FT.tr
PAGES = {"parts": "Partes", "depth": "Profundidad", "mesh": "Malla", "color": "Color", "brush": "Pincel"}
PAGE = {"size": "brush", "force": "brush", "fall": "brush", "edge": "brush"}           # Tamaño, Fuerza, Caída y Borde son una sola página
TAB = {"brush": "sculpt", "color": "paint", "mesh": "build", "vector": "build"}
SHARED = ("size", "force", "sym", "mask")                                              # valen al esculpir y al pintar
ROWS = {"brushes": [k for k in PN.BRUSHES if k != "mask"], "color": ["paint", "fill", "erase", "pick"]}
WORDS = {"paint": "Pincel", "erase": "Borrar", "smooth": "Suavizar", "pick": "Cuentagotas"}
KEYS = {"smooth": "Mayús", "pick": "Alt"}                                              # se usan sin soltar el pincel
PLACE = ("move", "rotate", "scale", "bend", "twist", "copy", "flip")
CREATE = (("puff", "Traer un dibujo", "file.vector"), ("ai", "Crear con IA", "file.ai"), ("lathe", "Tornear", "file.lathe"), ("ribbon", "Extruir", "file.ribbon"),
          ("model", "Modelo 3D", "file.model"), ("scan", "Escanear", ""))
PLACED = {"move": "edit.move", "rotate": "edit.rotate", "scale": "edit.scale", "copy": "part.duplicate", "bend": "place.bend", "twist": "place.twist"}
MASK = (("mask", "Pintar", "Pinta lo que no se debe mover; con Ctrl, lo quita"), ("invert", "Invertir", "Lo tapado queda libre, y al revés, en la parte elegida"),
        ("clear", "Quitar", "Quita la máscara de la parte elegida"), ("split", "Separar", "Lo tapado, en otra parte: las dos quedan cerradas y encajan"),
        ("peel", "Sacar con grosor", "Lo tapado, como una pieza puesta encima: una prenda, una placa"))


def _go(aid: str) -> None:
    from actions import bind as AB
    AB.run("sculpt." + aid, external=False)


def _n(n: int) -> str:
    return f"{n:,}".replace(",", ".")


class SculptDeck(Stage):
    _cross = (0.5, 0.5)
    env, names = "sculpt", PAGES
    parts = (("sculpt", "Esculpir", ("brushes", "fall")), ("build", "Construir", ("create", "shapes", "line", "place", "depth", "mesh")), ("paint", "Pintar", ("color", "edge")))
    icons = {"brushes": "arcilla", "color": "color", "create": "crear", "shapes": "solidos", "line": "tubo", "place": "mover_3d", "depth": "profundidad",
             "mesh": "malla", "mask": "mascara_3d", "size": "tamano_pincel", "force": "fuerza", "fall": "caida_pincel", "edge": "borde_pincel",
             "sym": "simetria", "parts": "partes", "more": "mas"}
    row_icons = {"clay": "arcilla", "draw": "dibujar_relieve", "smooth": "suavizar", "grab": "estirar", "inflate": "inflar", "flatten": "aplanar",
                 "pinch": "pellizcar", "plane_cut": "recortar_plano", "texture": "textura", "paint": "pincel", "fill": "bote", "erase": "borrador",
                 "pick": "cuentagotas", "puff": "traer_dibujo", "ai": "crear_ia", "lathe": "revolucion", "ribbon": "empujar", "model": "modelo_3d",
                 "scan": "escanear", "sphere": "esfera", "cube": "cubo", "cylinder": "cilindro", "capsule": "capsula", "cone": "cono", "ring": "aro",
                 "slab": "losa", "tube": "tubo", "lock": "mechon", "rope": "cuerda", "braid": "trenza", "beads": "cuentas", "move": "mover_3d",
                 "rotate": "girar", "scale": "escalar", "bend": "doblar_3d", "twist": "retorcer", "copy": "duplicar", "flip": "al_otro_lado",
                 "mask": "mascara_3d", "invert": "invertir", "clear": "quitar_mascara", "split": "partir", "peel": "sacar_grosor"}
    overflow = ("fall", "edge", "sym", "force", "mask", "mesh", "line")
    whole = tr("Toda la figura")
    specs = (("brushes", "Pinceles", "Con qué se da forma", ("Recortar plano",), None), ("color", "Color", "Pintar sobre la figura", ("Cuentagotas",), None),
             ("create", "Crear", "De dónde sale la figura: un dibujo, una imagen, un perfil o un modelo", (), None),
             ("shapes", "Formas", "Una esfera, un cubo, un cilindro… para empezar sin dibujo", (), None),
             ("line", "Líneas", "Dibuja una línea sobre la figura: un tubo, un mechón, una cuerda, una trenza", ("Mechón",), None),
             ("place", "Colocar", "Mover, girar, escalar, doblar y duplicar la parte elegida", ("Retorcer",), None),
             ("depth", "Profundidad", "Grosor, relieve y adelanto de cada parte", ("88,8 mm",), None),
             ("mesh", "Malla", "Cuántos triángulos tiene: más detalle o más ligera", ("888.888",), None),
             ("mask", "Máscara", "Tapa lo que no se debe mover", ("Pintar",), None), None,
             ("size", "Tamaño", "El círculo que ves en la figura ([ y ], o Alt + rueda)", ("188 px",), None),
             ("force", "Fuerza", "Con un lápiz, la presión manda dentro de esta fuerza", ("100 %",), None),
             ("fall", "Caída", "Cómo se apaga el pincel hacia el borde", ("En punta",), None),
             ("edge", "Borde", "De nítido a deshecho desde el centro", ("100 %",), None),
             ("sym", "Simetría", "Repite cada trazo al otro lado del eje (X)", ("No",), None), None,
             ("parts", "Partes", "Cada parte de la figura: elegir, esconder y bloquear", ("88",), None), ("more", "Más", "Lo demás de Sculpt", (), None))

    # ------------------------------------------------------------ montar
    def build(self) -> None:
        v = self.view
        ui = self.ui = v.ui
        self.stage, self._menu, self._menu_of = v.viewer, None, ""
        self.add_tasks([t and (t[0], tr(t[1]), tr(t[2]), t[3], None) for t in self.specs])
        self.part = TAB[ui.tab]
        self.task = {"sculpt": "brushes", "build": "create", "paint": "color"}[self.part]
        self._undo.append(lambda: (ui.set_tab(ui.tab), ui.sync(), ui.brush(), ui.place(), v.viewer.update()))
        tools = next(w for w in v.findChildren(PN.QScrollArea) if w.widget() is ui.tool_btn["clay"].parentWidget())
        for w in (ui.bar, tools, ui.right, ui.foot, ui.views, ui.nav, ui.hint, ui.folds[0].strip):
            self.mute(w)
        f = ui.folds[0]
        self.put(f, "set_open", self._fold)
        self.put(f, "is_open", lambda: bool(self.at))
        self.put(f, "touch", self.touch)
        self._pages()
        self._rows()
        g = self.note = Group(v, tr("Aviso"))                             # el viaje de vuelta («Volver a…»)
        h = QHBoxLayout(g)
        h.setContentsMargins(4, 0, 4, 0)
        h.addWidget(self.take(ui.trip))
        self.extra.append(g)
        self._views()
        self._hooks()
        self.ready = True
        at = self.fc.shell.s.value(self._key("open"), "parts")
        if v.step or at in ("parts", "depth", "mesh", "color", "size"):
            self.open("depth" if v.step else "color" if self.part == "paint" else "parts" if at in ("depth", "color") else at)

    def _fold(self, on: bool, remember: bool = True) -> None:
        """Lo que SCULPT pide por su panel de siempre: el paso de la profundidad."""
        if self.ready:
            self.open("depth" if self.view.step else self.at or "parts") if on else self.close()

    # ------------------------------------------------------------ las páginas del panel
    def _pages(self) -> None:
        v, ui, self.pages = self.view, self.ui, {}
        low, high = ui.tree.minimumHeight(), ui.tree.maximumHeight()
        lay = self._page("parts")
        lay.addWidget(self.take(ui.jewel))
        lay.addWidget(self.take(ui.none))
        lay.addWidget(self.take(ui.tree))
        self._undo.append(lambda: ui.join.what.setMinimumHeight(0))
        self._undo.append(lambda: (ui.tree.setMinimumHeight(low), ui.tree.setMaximumHeight(high)))
        self.about = PN.label("La de arriba, delante")
        lay.addWidget(self.about)
        self.of = QWidget()
        o = QVBoxLayout(self.of)
        o.setContentsMargins(0, 0, 0, 0)
        o.setSpacing(8)
        self.of_name, self.of_tris = PN.label("", "scBig"), PN.label("", "fmHint")
        o.addWidget(self.of_name)
        o.addWidget(self.of_tris)
        self.alone_btn = PN.button("Ver solo esta", lambda: _go("view.isolate"), "Esconde las demás mientras trabajas en ella")
        self.unsculpt = PN.button("Quitar lo esculpido", lambda: _go("part.unsculpt"), "Vuelve a la forma de su dibujo. Se puede deshacer")
        r = QHBoxLayout()
        r.addWidget(self.alone_btn, 1)
        r.addWidget(self.unsculpt, 1)
        o.addLayout(r)
        o.addWidget(self.take(ui.warp))
        o.addWidget(self.take(ui.line))
        o.addWidget(self.take(ui.join))
        o.addWidget(PN.button("Profundidad de esta parte", lambda: self.press("depth") if self.at != "depth" else None, "Grosor, relieve, adelanto y dónde se apoya"))
        lay.addWidget(self.of)
        lay.addStretch(1)
        # Profundidad: el paso guiado y los reguladores de siempre
        lay = self._page("depth")
        lay.addWidget(self.take(ui.step))
        lay.addWidget(ui.props_area.takeWidget())
        self._undo.append(lambda: ui.props_area.setWidget(ui.props))
        self.guide = PN.button("Repasar parte por parte", lambda: v.set_step(True), "Una a una, con la figura señalada")
        lay.addWidget(self.guide)
        lay.addStretch(1)
        # Malla
        lay = self._page("mesh")
        lay.addWidget(PN.label("Detalle de la figura", "fmLbl"))
        lay.addWidget(self.take(ui.fine))
        self.m_of, self.m_tris = PN.label("", "fmLbl"), PN.label("", "fmHint")
        lay.addWidget(self.m_of)
        lay.addWidget(self.m_tris)
        sub = next(b for b in ui.opts["mesh"].findChildren(PN.QPushButton) if b.text() == tr("Subdividir"))
        for b in (sub, *ui.mesh_btn.values()):
            lay.addWidget(self.take(b))
        for b in (ui.fine, *ui.mesh_btn.values()):
            was = b.sizePolicy()
            b.setSizePolicy(QSizePolicy.Expanding, was.verticalPolicy())
            self._undo.append(lambda b=b, was=was: b.setSizePolicy(was))
        lay.addStretch(1)
        # Color
        lay = self._page("color")
        lay.addWidget(ui.color_area.takeWidget())
        self._undo.append(lambda: ui.color_area.setWidget(ui.color_side))
        # Pincel: los mismos reguladores al esculpir y al pintar
        lay = self._page("brush")
        self.b_rows = {}
        for k, t, s, n in (("size", "Tamaño", ui.size, ui.size_lbl), ("force", "Fuerza", ui.force, ui.force_lbl), ("edge", "Borde", ui.edge, ui.edge_lbl)):
            w = self.b_rows[k] = QWidget()
            o = QVBoxLayout(w)
            o.setContentsMargins(0, 0, 0, 0)
            o.setSpacing(4)
            h = QHBoxLayout()
            h.addWidget(PN.label(t, "fmBody"), 1)
            h.addWidget(self.take(n))
            o.addLayout(h)
            low_w, high_w = s.minimumWidth(), s.maximumWidth()
            o.addWidget(self.take(s))
            s.setMinimumWidth(0)
            s.setMaximumWidth(16_777_215)
            self._undo.append(lambda s=s, a=low_w, b=high_w: (s.setMinimumWidth(a), s.setMaximumWidth(b)))
            lay.addWidget(w)
        w = self.b_rows["fall"] = QWidget()
        o = QHBoxLayout(w)
        o.setContentsMargins(0, 0, 0, 0)
        o.addWidget(PN.label("Caída", "fmBody"))
        o.addWidget(self.take(ui.fall), 1)
        lay.addWidget(w)
        lay.addWidget(self.take(ui.tex))
        lay.addStretch(1)
        for w in self.pages.values():
            self.panel.box.addWidget(w, 1)
            w.hide()
        self._undo.insert(1, lambda: [(w.setParent(None), w.deleteLater()) for w in self.pages.values()])        # cuando ya ha vuelto cada pieza
        for q in self.panel.findChildren(QLabel, "fmLbl"):
            self.put_text(q, q.text().capitalize())

    def _rows(self) -> None:
        v = self.view
        from actions import bind as AB
        from actions import sculpt as AS
        aid = {k: a for k, (a, *_r) in {**AS.BRUSHES, **AS.COLOURS, **AS.LINES}.items()}
        tips = {k: t for _g, ts in PN.GROUPS for k, _n, t in ts}

        def key(a):
            return AB.display_keys(AB.keys_for("sculpt." + a)[:1]) if a else ""

        def brush(k):
            v.press(k)
            self.sync()

        def make(k):
            {"puff": lambda: v.press("puff"), "ai": lambda: v.create.start(), "lathe": lambda: v.press("lathe"), "ribbon": lambda: v.press("ribbon"), "model": v.bring_model, "scan": v.scan}[k]()
            self.soon.start()

        def mask(k):
            brush("mask") if k == "mask" else _go("mask." + k)
        self._make_rows({
            "brushes": ("Pinceles", [(k, WORDS.get(k, PN.NAMES[k]), KEYS.get(k) or key(aid[k]), tips[k]) for k in ROWS["brushes"]], brush),
            "color": ("Color", [(k, WORDS.get(k, PN.NAMES[k]), KEYS.get(k) or key(aid[k]), tips[k]) for k in ROWS["color"]], brush),
            "create": ("Crear", [(k, t, key(a), {"puff": "Un dibujo de VECTOR o un SVG: cada capa, una parte", "ai": "De una imagen, en tu equipo", "lathe": tips["lathe"], "ribbon": tips["ribbon"],
                                                 "model": "STL, OBJ, GLB, 3MF o PLY", "scan": "Con fotos del móvil, a tamaño real y con color"}[k]) for k, t, a in CREATE], make),
            "shapes": ("Formas", [(k, tr(t), "", tr("Añadirla a la figura, lista para esculpir")) for k, t in SHAPES.items()], v.add_basic),
            "line": ("Líneas", [(k, PN.NAMES[k], key(aid[k]), tips[k]) for k in PN.LINES], brush),
            "place": ("Colocar", [(k, PN.NAMES[k], key(PLACED.get(k, "")), tips[k]) for k in PLACE], v.press),
            "mask": ("Máscara", [(k, t, key(aid["mask"]) if k == "mask" else "", tip) for k, t, tip in MASK], mask)})

    # ------------------------------------------------------------ lo que SCULPT hace por su cuenta
    def _hooks(self) -> None:
        v, ui, vw = self.view, self.ui, self.view.viewer
        place, sync, set_tab, brush, fit = ui.place, ui.sync, ui.set_tab, ui.brush, vw._fit_views

        def placed():
            place()
            self._floating()

        def synced():
            sync()
            self.soon.start()

        def tabbed(k):
            set_tab(k)
            self._tabbed(k)

        def brushed():
            brush()
            self.soon.start()

        def fitted(only=None):
            fit(only)
            self._aim(vw)
        for obj, name, fn in ((ui, "place", placed), (ui, "sync", synced), (ui, "set_tab", tabbed), (ui, "brush", brushed), (vw, "_fit_views", fitted), (vw, "cube_off", (0, 0))):
            self.put(obj, name, fn)
        self.watch = _Covers(self)
        for w in (v.create.shade, vw):
            w.installEventFilter(self if w is vw else self.watch)
        links = ((v.changed, self.soon.start), (v.busyChanged, lambda _b: self.soon.start()), (v.toolChanged, self._tool), (vw.layoutChanged, self.soon.start),
                 (vw.cameraChanged, lambda _i: self.soon.start()))
        for sig, fn in links:
            sig.connect(fn)
        self._undo.append(lambda: (vw.removeEventFilter(self), v.create.shade.removeEventFilter(self.watch), self.watch.deleteLater(), [sig.disconnect(fn) for sig, fn in links]))

    def _tabbed(self, k: str) -> None:
        """Un pincel, una tecla o el propio SCULPT han cambiado de pestaña: el selector va con ella."""
        if not self.ready:
            return
        part = TAB[k]
        if part != self.part:
            self.set_part(part)
            self._home(part)
        self.soon.start()

    def _tool(self, k: str) -> None:
        if k in ("texture", *PN.LINES, *PN.WARPS) and self.ready and self.fc.on and not self.solo:       # sus dibujos y medidas, a la vista
            self.open("size" if k == "texture" else "parts")
        self.soon.start()

    def _home(self, part: str) -> None:
        """Al entrar en una parte: su fila y, si el panel está a la vista, la página que le toca."""
        self.task = {"sculpt": "brushes", "build": "create", "paint": "color"}[part]
        if self.at:
            self.open("color" if part == "paint" else "depth" if self.view.step else "parts")

    def covered(self) -> bool:
        """«Crear en 3D con IA» tiene algo delante: mientras tanto, solo eso."""
        c = self.view.create
        return c.look is not None or not c.shade.isHidden()

    def showing(self) -> bool:
        return super().showing() and not self.covered()

    def look(self, k: str) -> None:
        super().look(k)
        self.ui._views()                                                  # sus botones de siempre, también al día

    def quad(self, on: bool) -> None:
        self.ui.set_mode("quad" if on else "single")

    def busy(self) -> bool:
        return False

    def apart(self) -> bool:
        return False                                                      # también las cuatro vistas llegan a los bordes: cada una centra la figura en lo que se ve

    def _aim(self, vw) -> None:
        lay, (w, h) = vw.layout3d, (vw.width(), vw.height())
        rects = lay.rects(w, h)
        if len(rects) < 2 or w < 50 or h < 50:
            return super()._aim(vw)
        r = self.hole_in(vw)
        for i, (x, y, a, b) in rects.items():
            see = r & QRect(x, y, a, b)
            if see.width() < 40 or see.height() < 40:
                continue
            cam = lay.cams[i]
            cam.fit(vw.bbox(), see.width() / see.height())
            cam.dist *= b / see.height()
            ax, mm = cam.axes(), 2 * cam.half / b
            cam.target = np.asarray(cam.target, float) - ax[0] * ((see.x() - x - (x + a - see.x() - see.width())) / 2 * mm) \
                + ax[1] * ((see.y() - y - (y + b - see.y() - see.height())) / 2 * mm)
        self._seen = (self._where(vw), vw)

    def _split(self) -> None:
        """El cruce de las cuatro vistas, en medio de lo que dejan libre los grupos, mientras la persona no lo mueva."""
        vw = self.view.viewer
        lay, r, (w, h) = vw.layout3d, self.hole_in(vw), (vw.width(), vw.height())
        if lay.mode != "quad" or w < 50 or h < 50 or r.isEmpty() or (lay.rx, lay.ry) not in ((0.5, 0.5), self._cross):
            return
        now = (min(.8, max(.2, (r.x() + r.width() / 2) / w)), min(.8, max(.2, (r.y() + r.height() / 2) / h)))
        if now != (lay.rx, lay.ry):
            lay.rx, lay.ry = self._cross = now
            self._again = True
            QTimer.singleShot(0, self, self.refit)

    def lay_extra(self, d: dict, show: bool, m: list) -> None:
        super().lay_extra(d, show, m)
        if show:
            self._split()
        if self.at and show:                                              # si no cabe entero se desplaza; sin su alto, Qt aplasta los botones
            area = self.pages[PAGE.get(self.at, self.at)]
            lay, vw = area.widget().layout(), self.panel.width() - 31
            if self.need_h(self.panel.width()) > self.panel.height():
                vw -= area.verticalScrollBar().sizeHint().width()
            lay.invalidate()
            area.widget().setMinimumHeight(lay.totalHeightForWidth(vw) if lay.hasHeightForWidth() else 0)
        r, on = d["r"], show and not self.ui.trip.isHidden()
        self.note.setVisible(on)
        if on:
            z = self.note.layout().sizeHint()
            w = min(z.width(), max(200, self.free.width() - 24))
            self.note.setGeometry(self.free.x() + (self.free.width() - w) // 2, max(d["top"], self.free.y()), w, z.height())
        elif r.isNull():
            self.note.hide()

    def _floating(self) -> None:
        """Avisos, espera, «Tu dibujo ha cambiado» y la tarjeta del principio, en el hueco que dejan los grupos."""
        ui = self.ui
        if not self.showing():
            return
        r = self.hole_in(self.view.viewer)
        x, y = r.center().x(), r.y() + 10 + (self.note.height() + 8 if not self.note.isHidden() else 0)
        for w in (ui.news, ui.busy, *ui.extra, ui.good):
            if not w.isHidden():
                w.move(max(0, x - w.width() // 2), y)
                y += w.height() + 8
        ui.toast.move(max(0, x - ui.toast.width() // 2), r.bottom() - ui.toast.height() - 10)
        ui.empty.move(max(0, x - ui.empty.width() // 2), max(r.y(), r.center().y() - ui.empty.height() // 2))

    # ------------------------------------------------------------ valores
    def away(self) -> list[str]:
        base = super().away()
        need = ("size", "sym") if self.view.kind in PN.LINES else ()         # con una línea también cuentan el tamaño y el otro lado
        return [k for k in base if k not in need] + [k for k in SHARED if k not in base and k not in need] if self.part == "build" else base

    def value(self, key: str) -> str:
        v, vw = self.view, self.view.viewer
        doc = v.model.doc
        if key == "brushes":
            return tr(WORDS.get(v.kind, PN.NAMES[v.kind])) if v.kind in ROWS["brushes"] else ""
        if key == "color":
            return tr(WORDS.get(v.kind, PN.NAMES[v.kind])) if v.kind in ROWS["color"] else ""
        if key == "line":
            return tr(PN.NAMES[v.kind]) if v.kind in PN.LINES else ""
        if key == "place":
            return tr(PN.NAMES[vw.tool]) if vw.tool in PN.PLACE else tr(PN.NAMES[v.kind]) if v.kind in PN.WARPS else ""
        if key == "mask":
            return tr("Pintar") if v.kind == "mask" else tr("Sí") if self.masked() else FT.DASH
        if key == "size":
            return f"{vw.px} px"
        if key == "force":
            return f"{round(vw.strength * 100)} %"
        if key == "edge":
            return f"{round(vw.edge * 100)} %"
        if key == "fall":
            return self.ui.fall.currentText()
        if key == "sym":
            return "X" if vw.symmetry is not None else tr("No")
        if key == "parts":
            return str(len(doc["parts"]) or "")
        if key == "mesh":
            return _n(v.tris()) if doc["parts"] else ""
        if key == "depth":
            p = v.part
            return f"{v.model.thickness(p['id']):.1f} mm".replace(".", ",") if p is not None and not p["own"] else ""
        return ""

    def short(self, key: str, value: str) -> str:
        """Junto al dibujo, las cifras y si hay simetría o máscara; la herramienta, en su fila y en la ayuda."""
        return "" if key in ("brushes", "color", "line", "place", "fall") or value == tr("Pintar") else value

    def masked(self) -> bool:
        m = self.view.model._mesh.get(self.view.sel)
        return m is not None and bool(m["mask"].any())

    def is_on(self, key: str) -> bool:
        return key == self._menu_of or key == self.at or key in self.rows and self.task == key

    def _row_on(self, task: str, k: str) -> bool:
        return k in (self.view.viewer.tool, self.view.kind) if task == "place" else self.view.kind == k

    # ------------------------------------------------------------ pulsar
    def press(self, key: str) -> None:
        v = self.view
        if key == "more":
            m = self._menu = QMenu(self.bt["more"])
            self._menu_of = key
            self.fill_more(m)
            b, z, side = self.bt["more"], m.sizeHint(), self.pen_side()
            b.set_on(True)
            pt = b.rect().topLeft()
            pt.setX(b.width() + 8 if side == "left" else -z.width() - 8 if side else 0)
            pt.setY(0 if side else -z.height() - 12)
            m.exec(b.mapToGlobal(pt))
            self._menu, self._menu_of = None, ""
        elif key == "sym":
            v.press("symmetry")
        elif key == "color":
            self.task = key
            if v.kind == "mask":
                v.set_brush("paint")
            self.close() if self.at == key else self.open(key)
        elif key in self.rows:
            self.task = "" if self.task == key else key
            if self.task == "place":
                v.set_tool("move")
            elif v.viewer.tool != "select":
                v.set_tool("select")
            if self.task == "line" and v.model.doc["parts"] and v.kind not in PN.LINES:
                v.set_brush("lock")
            elif self.task != "line" and v.kind in PN.LINES + PN.WARPS:
                v.set_brush("")
            if self.task == "brushes" and v.model.doc["parts"] and v.kind not in ROWS["brushes"]:
                v.set_brush(v._sculpting)
            if self.task == "mask" and v.model.doc["parts"] and v.kind != "mask":
                v.set_brush("mask")                                       # lo primero de su fila: si no, se seguiría esculpiendo sin querer
        elif PAGE.get(key, key) in PAGES:
            self.close() if self.at == key else self.open(key)
        self.sync()

    def choose(self, part: str) -> None:
        v = self.view
        if part == self.part or self.covered():
            return
        if part == "paint":
            v.pick_tab("color")                                           # sin figura lo dice, y se queda donde está
        elif part == "build":
            if v.kind:
                v.set_brush("")
            v.pick_tab("vector")
        else:
            v.pick_tab("brush")
            if v.model.doc["parts"] and v.kind not in PN.BRUSHES:
                v.set_brush(v._sculpting)
        self.sync()

    # ------------------------------------------------------------ el panel
    def open(self, key: str) -> None:
        page = PAGE.get(key, key)
        for k, w in self.pages.items():
            w.setVisible(k == page)
        super().open(key)
        self.fc.shell.s.setValue(self._key("open"), key)

    def close(self) -> None:
        super().close()
        self.fc.shell.s.setValue(self._key("open"), "")

    def title(self, key: str) -> str:
        return tr(PAGES[PAGE.get(key, key)])

    def width_of(self, key: str) -> int:
        return super().width_of(key) + (28 if key == "depth" else 0)      # el paso guiado lleva tres mandos en línea

    def need_h(self, w: int) -> int:
        body = self.pages[PAGE.get(self.at, self.at)].widget()
        lay = body.layout()
        does = self.view.ui.join.what                                     # siempre dos líneas: al cambiar la frase los botones no se mueven ni se pisan
        does.setMinimumHeight(2 * does.fontMetrics().lineSpacing() + 2)
        self.of.layout().invalidate()
        self.of.updateGeometry()
        lay.invalidate()
        lay.activate()
        h = lay.totalHeightForWidth(w - 31) if lay.hasHeightForWidth() else lay.sizeHint().height()
        return h + self.panel.head.sizeHint().height() + 40

    # ------------------------------------------------------------ poner al día
    def sync(self) -> None:
        if not self.ready or self.solo or not self.fc.on:
            return
        v, ui = self.view, self.ui
        ps, p = v.model.doc["parts"], v.part
        if (v.viewer.tool in PN.PLACE or v.kind in PN.WARPS) and self.part == "build":              # con su tecla, o al añadir una forma
            self.task = "place"
        elif v.kind in PN.LINES and self.part == "build":
            self.task = "line"
        elif self.task == "place" and v.viewer.tool == "select":
            self.task = "create"
        for key, ks in (("brushes", ROWS["brushes"]), ("line", PN.LINES)):                          # el dibujo de lo último que has usado; el nombre no cambia
            if v.kind in ks and self.bt[key].icon_name != self.row_icons[v.kind]:
                self.bt[key].icon_name = self.row_icons[v.kind]
                self.bt[key].update()
        have = bool(ps)
        ui.tree.setVisible(have)
        ui.none.setVisible(not have)
        ui.props.setVisible(have)
        ui.tree.setFixedHeight(max(1, min(len(ps), 10)) * max(34, ui.tree.sizeHintForRow(0)) + 6)
        self.about.setVisible(len(ps) > 1)
        self.of.setVisible(p is not None)
        self.guide.setVisible(not v.step and any(not q["own"] for q in ps))
        self.m_of.setVisible(p is not None)
        self.m_tris.setVisible(p is not None)
        if p is not None:
            text = tr("Triángulos") + ": " + _n(v.tris(p["id"]))
            self.of_name.setText(p["name"] + (" · " + tr("bloqueada") if p["locked"] else ""))
            self.of_tris.setText(text)
            self.m_of.setText(tr("Solo esta parte") + " · " + p["name"])
            self.m_tris.setText(text)
            self.alone_btn.setText(tr("Ver todas") if v.viewer.isolated else tr("Ver solo esta"))
            self.unsculpt.setEnabled(v.is_sculpted(p["id"]) and not p["locked"])
        paint = self.part == "paint"
        self.b_rows["edge"].setVisible(paint)
        line = v.kind in PN.LINES
        self.b_rows["force"].setVisible(not line)
        self.b_rows["fall"].setVisible(not paint and not line)
        ui.edge.show()
        ui.edge_lbl.show()
        ui.fall.show()
        ui.tex.setVisible(v.kind == "texture" and not paint)
        lay, tone = v.viewer.layout3d, self.fc.color(self.env)
        now = "quad" if lay.mode == "quad" else getattr(lay.cams[lay.active], "view", "")
        for k, b in self.v_btn.items():
            b.look(tone, k == now, self.fc.mode or "mouse")
        super().sync()

    def paint(self, tone: str) -> None:
        hit = {"touch": 44, "pen": 36}.get(self.fc.mode, 34) - 2
        self.view.viewer.shade = tone
        name = "QWidget#mcPanel "
        self.panel.setStyleSheet(self.view.styleSheet() + FT.css(tone, self.fc.mode) + f"""
{name}QLabel#fmLbl {{ {T.ui_css(T.UI_TITLE)} font-size: 13px; font-weight: 600; letter-spacing: 0px; color: {T.TEXT_SOFT}; padding-top: 4px; }}
{name}QLabel#fmHint, {name}QLabel#fmBody, {name}QCheckBox {{ font-size: 13px; color: {T.TEXT_SOFT}; }}
{name}QScrollArea, {name}QScrollArea > QWidget > QWidget {{ background: transparent; border: 0; }}
{name}QPushButton, {name}QToolButton#fmBtn {{ {T.ui_css(T.UI_TEXT)} min-height: {hit}px; padding: 0 9px; font-size: 13px; border: 1px solid {T.SURFACE_3}; border-radius: 9px;
    background: {T.SURFACE_3}; color: {T.TEXT_STRONG}; }}
{name}QPushButton:hover, {name}QToolButton#fmBtn:hover {{ border-color: {T.EDGE_HOVER}; }}
{name}QPushButton:disabled, {name}QToolButton#fmBtn:disabled {{ color: {T.MUTED}; }}
{name}QPushButton:checked, {name}QPushButton#primary {{ background: {tone}; border-color: {tone}; color: {B.INK}; font-weight: 600; }}
{name}QPushButton#mcSmall {{ background: transparent; border-color: transparent; color: {T.TEXT_SOFT}; font-weight: 400; }}
{name}QPushButton#mcSmall:checked {{ background: {T.SURFACE_3}; border-color: transparent; color: {T.TEXT_STRONG}; }}
{name}QToolButton#scTex {{ border: 1px solid {T.SURFACE_3}; border-radius: 9px; background: {T.SURFACE_2}; font-size: 13px; padding: 2px; }}
{name}QToolButton#scTex:checked {{ border: 2px solid {tone}; color: {T.TEXT_STRONG}; }}
{name}QTreeWidget {{ {T.ui_css(T.UI_TEXT)} font-size: 14px; }}
{name}QTreeWidget::item:selected {{ background: {T.SURFACE_4}; color: {T.TEXT_STRONG}; }}
{LK.rails(name)}{name}QSlider::handle:horizontal {{ background: {LK.STRONG}; }}
{name}QSlider::sub-page:horizontal {{ background: {tone}; border-radius: 2px; }}
{name}QFrame#scStep {{ border-color: {tone}; }}
""")

        dress_start(self.ui.empty, "fm", "sculpt", self.env, self.fc.mode or "mouse", tone)
        import sculpt_windows as WN
        for w in (self.ui.toast, self.ui.busy, self.ui.news, self.ui.good):                         # lo que flota sobre la figura: los avisos y el avance
            w.setStyleSheet(WN.say_css() + f"""
QLabel#fmBody, QLabel#fmHint {{ {T.ui_css(T.UI_TEXT)} font-size: 14px; color: {T.TEXT_STRONG}; }}
QLabel#fmMagnet {{ color: {T.OK}; font-size: 15px; }}
QPushButton {{ {T.ui_css(T.UI_TEXT)} min-height: {hit - 2}px; padding: 0 12px; font-size: 14px; border: 1px solid {T.SURFACE_3}; border-radius: 9px; background: {T.SURFACE_3}; color: {T.TEXT_STRONG}; }}
QPushButton:hover {{ border-color: {T.EDGE_HOVER}; }}
QPushButton#primary {{ background: {tone}; border-color: {tone}; color: {B.INK}; font-weight: 600; }}
QProgressBar#fmProg {{ background: {T.SURFACE_3}; }}
QProgressBar#fmProg::chunk {{ background: {tone}; border-radius: 3px; }}
""")
        self.ui.place()

    def drop(self) -> None:
        self.ready = False
        self.view.viewer.shade = ""
        dress_start(self.ui.empty, "fm", "sculpt")
        for w in (self.ui.toast, self.ui.busy, self.ui.news, self.ui.good):
            w.setStyleSheet("")
        super().drop()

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
        gone = [t[0] for t in self.specs if t and t[0] in self.hidden and t[0] not in self.away()]
        for k in gone:
            add(m, words[k], lambda k=k: self.press(k), self.is_on(k))
        if gone:
            m.addSeparator()
        sub = m.addMenu(tr("Vistas"))
        lay = v.viewer.layout3d
        for k, text, _s in OF.VIEWS:
            add(sub, "Perspectiva" if k == "persp" else text, lambda k=k: self.look(k),
                lay.mode == "quad" if k == "quad" else lay.mode != "quad" and getattr(lay.cams[lay.active], "view", "") == k)
        sub.addSeparator()
        add(sub, "De frente", v.look_front)
        add(sub, "Girar a la izquierda", lambda: ui.turn(-45))
        add(sub, "Girar a la derecha", lambda: ui.turn(45))
        if v.part is not None:
            sub = m.addMenu(tr("Parte elegida"))
            for a in (menu := ui.part_menu(v.sel)).actions():
                sub.addAction(a)
            menu.setParent(m, menu.windowFlags())                      # sin sus señas de ventana saldría dentro de este, encima de lo primero
        if D.sources(v.model.doc):
            add(m, "Poner al día con su dibujo", v.refresh_drawing)
        ui.fill_file(m.addMenu(tr("Archivo")))
        add(m, "Atajos de SCULPT", lambda: _go("window.help"))

    # ------------------------------------------------------------ «Vista»
    def view_marks(self) -> list:
        """Mate, Arcilla, Alambre, Rayos X y Silueta: es uno u otro."""
        ui, out = self.ui, []
        styles = {tr(t): k for k, t in PN.STYLES}

        def style(k):
            ui.set_style(k)
            for t, b in (getattr(self.fc, "view_marks", None) or {}).items():
                if t in styles:
                    b.blockSignals(True)
                    b.setChecked(styles[t] == k)
                    b.blockSignals(False)
                    b.update()
        for k, t in PN.STYLES:
            c = QCheckBox(tr(t))
            c.setToolTip(tr("Cómo se pinta. No cambia la figura"))
            c.setChecked(ui.style_btn[k].isChecked())
            c.toggled.connect(lambda _on, k=k: style(k))
            out.append(c)
        return out

    def zoom(self, what: str) -> None:
        self.ui.fit() if what in ("fit", "100") else self.ui.zoom(1.25 if what == "+" else 1 / 1.25)
        self.soon.start()

    def eventFilter(self, obj, e):
        t = e.type()
        if t == QEvent.MouseButtonPress and e.button() == Qt.LeftButton:
            self.touch()
        elif t == QEvent.Resize:
            self.soon.start()
        return False


class _Covers(QObject):
    """«Crear en 3D con IA» se abre o se cierra: los grupos se apartan o vuelven."""

    def __init__(self, deck):
        super().__init__(deck)
        self.deck = deck

    def eventFilter(self, _o, e):
        if e.type() in (QEvent.Show, QEvent.Hide):
            QTimer.singleShot(0, self.deck, self.deck.sync)
        return False
