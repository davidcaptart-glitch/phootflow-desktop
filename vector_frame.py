"""VECTOR en el marco nuevo (D-493, trozo 11; dibujo `final/vector.png`, inventario en docs/marco_c.md).

Reparte lo que ya hay en `VectorView` y `vector_layout`. Arriba, el selector Dibujo · Técnico · Letra (D-505; Letra, D-540: `font_ui.Desk`), que va con la capa elegida; abajo, las tareas
y, encima, las herramientas de la que está abierta; a la derecha, el panel: Capas (con lo elegido, las opciones de la herramienta y las ayudas), Color,
Contornos o cualquiera de los paneles de siempre. Todo se presta y al apagar vuelve."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter
from PySide6.QtWidgets import (QAbstractButton, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QScrollArea, QSizePolicy,
                               QToolButton, QVBoxLayout, QWidget)

import shell_buttons as B
import shell_frame_tasks as FT
import theme as T
import vector_canvas as VC
import vector_layout as VL
import vector_model as VM
import vector_studio as VST
import vector_technical as VTE
import vector_technical_ui as VTU
from shell_frame import EDGE_GAP, Group

tr = FT.tr
A = "vector."
WARP = ("arc", "arc_lower", "arc_upper", "arch", "bulge", "flag", "wave", "fish", "rise", "inflate", "squeeze", "twist")
# la fila de cada tarea: herramienta del lienzo, acción del registro, menú de acciones o página del panel
ROWS = {
    "draw": (("tool", "pen", "Pluma"), ("tool", "pencil", "Lápiz"), ("tool", "brush", "Pincel"), ("tool", "paint", "Pintar"), ("tool", "erase", "Borrador"),
             ("page", "brushes", "Pinceles")),
    "shapes": (("tool", "rect", "Rectángulo"), ("tool", "ellipse", "Elipse"), ("tool", "polygon", "Polígono"), ("tool", "line", "Línea"),
               ("tool", "builder", "Generador"), ("tool", "artboard", "Mesa"), ("tool", "perspective", "Perspectiva")),
    "nodes": (("tool", "direct", "Directa"), ("tool", "width", "Grosor"), ("do", "object.simplify", "Simplificar"),
              ("do", "object.expand_stroke", "Expandir trazo"), ("do", "object.offset_path", "Desplazar…"), ("do", "object.to_path", "A trazado")),
    "text": (("tool", "text", "Texto"), ("page", "fonts", "Fuentes"), ("do", "text.on_path", "En trazado"), ("do", "text.on_path_options", "Opciones…"),
             ("do", "text.release_path", "Soltar del trazado")),
    "color": (("tool", "eyedropper", "Cuentagotas"), ("tool", "gradient", "Degradado"), ("tool", "fill", "Relleno"), ("do", "style.swap", "Intercambiar"),
              ("do", "style.default", "Por defecto")),
    "combine": (("do", "bool.unite", "Unir"), ("do", "bool.minus_front", "Restar"), ("do", "bool.intersect", "Intersecar"), ("do", "bool.exclude", "Excluir"),
                ("menu", "compound", "Compuesto", ("object.compound", "object.release_compound")),
                ("menu", "symbols", "Símbolos", ("object.symbol_create", "object.symbol_detach", "=symbols")),
                ("menu", "warp", "Deformar", (*("warp." + k for k in WARP), "", "warp.mesh", "warp.shape", "", "warp.options", "warp.edit", "warp.expand",
                                              "warp.release")),
                ("menu", "weave", "Entrelazar", ("weave.create", "weave.options", "weave.invert", "weave.alternate", "weave.expand", "weave.release")),
                ("menu", "pattern", "Patrón", ("pattern.create", "pattern.fill", "pattern.edit", "pattern.options")),
                ("menu", "symmetry", "Simetría", ())),
    "tdraw": (("tool", "tec_line", "Línea"), ("tool", "tec_circle", "Círculo"), ("tool", "tec_arc", "Arco"), ("tool", "tec_ellipse", "Elipse"),
              ("tool", "tec_spline", "Curva libre"), ("tool", "tec_point", "Punto")),
    "tretouch": (("tool", "tec_trim", "Recortar"), ("tool", "tec_extend", "Alargar"), ("tool", "tec_fillet", "Redondear"), ("tool", "tec_split", "Partir"))}
# el dibujo de cada herramienta de la fila (`assets/interfaz/barra/`)
TOOL_ICON = {"pen": "pluma", "pencil": "lapiz", "brush": "pincel", "paint": "pintar", "erase": "borrador", "brushes": "pinceles",
             "rect": "rect", "ellipse": "elipse", "polygon": "poligono", "line": "linea", "builder": "generador", "artboard": "mesa", "perspective": "perspectiva",
             "direct": "directa", "width": "trazo_grosor", "object.simplify": "simplificar", "object.expand_stroke": "expandir_trazo",
             "object.offset_path": "desplazar", "object.to_path": "a_trazado", "text": "texto", "fonts": "tipografia", "text.on_path": "texto_trazado",
             "text.on_path_options": "opciones", "text.release_path": "soltar_trazado", "eyedropper": "cuentagotas", "gradient": "degradado", "fill": "bote",
             "style.swap": "intercambiar", "style.default": "por_defecto", "bool.unite": "unir", "bool.minus_front": "restar", "bool.intersect": "intersecar",
             "bool.exclude": "excluir", "compound": "compuesto", "symbols": "simbolo", "warp": "deformar", "weave": "entrelazar", "pattern": "patron",
             "symmetry": "simetria", "tec_line": "linea", "tec_circle": "circulo", "tec_arc": "arco", "tec_ellipse": "elipse", "tec_spline": "curva_libre",
             "tec_point": "punto", "tec_trim": "retocar_tecnico", "tec_extend": "alargar", "tec_fillet": "redondear", "tec_split": "partir_linea"}
TASK_OF = {it[1]: k for k, row in ROWS.items() for it in row if it[0] == "tool"}
WORD = {it[1]: it[2] for row in ROWS.values() for it in row}
# las páginas del panel y los paneles de siempre (`DockHost`) que enseña cada una
PAGES = {"layers": ("Capas", ()), "color": ("Color", ("color", "stroke", "width", "gradient", "swatches", "effects")), "contours": ("Contornos", ("contours",)),
         "brushes": ("Pinceles", ("brushes", "paint_brushes")), "symbols": ("Símbolos", ("symbols",)), "transform": ("Transformar", ("transform",)),
         "history": ("Historial del dibujo", ("history",)), "nav": ("Navegador", ("nav",)), "export": ("Exportar por lotes", ("export",)),
         "dxf": ("DXF y DWG", ("dxf",)), "fonts": ("Fuentes", ()), "brand": ("Marca", ("brand",)), "refs": ("Referencias", ())}
HOME = {d: k for k, (_n, ds) in PAGES.items() for d in ds}
AIDS = (("snap", "Imán"), ("rulers", "Reglas"), ("grid", "Cuadrícula"))
FONT = ("fpoints", "fform", "fmirror", "ffrom", "ftry", "fsave")                 # las tareas de «Letra» (`font_ui.Desk`)
MORE_AIDS = (("snap", "Imán"), ("rulers", "Reglas"), ("guides", "Guías"), ("grid", "Cuadrícula"))


def _go(aid: str) -> None:
    from actions import bind as AB
    AB.run(A + aid)


def _keys(aid: str) -> str:
    from actions import bind as AB
    ks = AB.keys_for(A + aid)
    return str(ks[0]).replace("Shift", "Mayús").replace("+", " ") if ks else ""


class VectorDeck(FT.Deck):
    env = "vector"
    parts = (("draw", "Dibujo", ("draw", "shapes", "nodes", "text", "combine")), ("tech", "Técnico", ("tdraw", "tretouch", "constr", "contours")), ("font", "Letra", FONT))
    icons = {"select": "elegir_2d", "tdraw": "dibujar_tecnico", "tretouch": "retocar_tecnico", "constr": "construccion", "contours": "contornos",
             "draw": "pluma", "shapes": "formas", "nodes": "nodos", "text": "texto", "color": "color", "combine": "combinar", "layers": "capas", "more": "mas",
             "fpoints": "nodos", "fform": "tipografia", "fmirror": "simetria", "ffrom": "combinar", "ftry": "vista_previa", "fsave": "exportar"}
    overflow = ("fmirror", "ffrom", "combine", "text", "nodes", "color", "contours", "constr", "tretouch")
    ready = False
    specs = (("select", "Elegir", "Elegir y mover lo que hay en el dibujo (V)", (), None), None,
             ("tdraw", "Dibujar", "Línea, círculo, arco, elipse, curva libre y punto, con su medida exacta", ("Curva libre",), None),
             ("tretouch", "Retocar", "Recortar, alargar, redondear una esquina y partir", ("Redondear",), None),
             ("constr", "Construcción", "Líneas de apoyo, discontinuas: no cuentan como contorno (Q)", ("no",), None),
             ("contours", "Contornos", "Los que están abiertos, los que se cruzan y los que están listos", ("88 avisos",), None),
             ("fpoints", "Puntos", "Mover los puntos de la letra abierta", (), None),
             ("fform", "Forma", "Grosor, anchura, curvas, inclinación y remates de todas las letras o de una", (), None),
             ("fmirror", "Espejo", "Dar la vuelta a una letra, o sacar la d, la p y la q de la b", (), None),
             ("ffrom", "Partir de", "De qué letra se parte: una nuestra, una tuya o varias mezcladas", (), None),
             ("ftry", "Probar", "Verla escrita en grande, en pequeño y en un párrafo", (), None),
             ("fsave", "Guardar", "Su nombre, su licencia y guardarla en «Mías»", (), None),
             ("draw", "Dibujar", "Pluma, lápiz, pincel, pintura y borrador", ("Borrador",), None),
             ("shapes", "Formas", "Rectángulo, elipse, polígono, línea, generador, mesa y perspectiva", ("Perspectiva",), None),
             ("nodes", "Nodos", "Mover nodos, corregir el grosor, simplificar y desplazar", ("Directa",), None),
             ("text", "Texto", "Escribir, en línea o siguiendo un trazado", ("Texto",), None),
             ("color", "Color", "Relleno, trazo, degradado, muestras y efectos", ("Cuentagotas",), None),
             ("combine", "Combinar", "Unir, restar, símbolos, deformar, entrelazar, patrones y simetría", ("Intersecar",), None), None,
             ("layers", "Capas", "Las capas, lo elegido y las opciones de la herramienta", ("88",), None), ("more", "Más", "Lo demás de Vector", (), None))

    # ------------------------------------------------------------ montar
    def build(self) -> None:
        v = self.view
        self.font = None                                                 # la parte «Letra», al entrar por primera vez
        self.task, self.used, self._menu, self._fit, self._pad = "", {}, None, None, (0, 0, 0, 0)
        self._made, self._layer, self._stale, self._count, self._row_now = None, None, True, "", None
        self.add_tasks([t and (t[0], tr(t[1]), tr(t[2]), t[3], None) for t in self.specs])
        self._undo.append(lambda: self._old(v))                          # lo último: la paleta, los paneles y las tarjetas, como estaban
        for w in (v.vx_prec.parentWidget(), v.vx_palette, v.vx_vcard, v.vx_pill, v.vx_layers_btn, v.vx_layers):
            self.hide_for_now(w)
            self.put(w, "setVisible", lambda _on: None)
            self.put(w, "show", lambda: None)
        place = VL.place
        self.put(VL, "place", lambda x: self.float_toast() if x is v else place(x))
        apply = VL._apply_docks
        self.put(VL, "_apply_docks", lambda x: self._docks_off() if x is v else apply(x))
        toggle = VL.toggle_dock
        self.put(VL, "toggle_dock", lambda x, key: self.press(HOME[key]) if x is v and key in HOME else toggle(x, key))
        layers = VL.toggle_layers
        self.put(VL, "toggle_layers", lambda x, on=None: self._layers_on(on) if x is v else layers(x, on))
        contours = VTU._show_contours
        self.put(VTU, "_show_contours", lambda x: None if x is v else contours(x))      # cuántos avisos hay lo dice su tarea
        self._row()
        self._pages()
        self._canvas()
        self._docks_off()
        if self.part == "font":                                          # se quedó en «Letra» la última vez: la abre el dibujo, si lo es
            self.part = "draw"
        self.ready = True
        self._follow()
        if not getattr(v, "vx_half", False) and self.fc.shell.s.value(self._key("open"), "layers") in PAGES:      # en media pantalla (TATTOO) taparía el dibujo
            self.open(self.fc.shell.s.value(self._key("open"), "layers"))

    @staticmethod
    def _old(v) -> None:
        VL._apply_docks(v)
        VL.select_group(v, v.vx_group if v.vx_group in v.vx_group_btn else "draw")
        VL.refresh(v)
        VTU.sync(v)

    def _row(self) -> None:
        g = self.row = Group(self.view, tr("Herramientas"))
        g.cut, g.square = 14, True
        self.row_lay, self.tb = None, {}
        for task, row in ROWS.items():
            for it in row:
                kind, k, word = it[:3]
                key = _keys("tool." + k if kind == "tool" else k) if kind in ("tool", "do") else ""
                b = self.tb[k] = B.ToolButton(TOOL_ICON[k], tr(word), key, self.env, self._tip(kind, k, word))
                b.setParent(g)
                b.clicked.connect(lambda _=False, t=task, it=it, b=b: self._pick(t, it, b))
        self.rest = B.ToolButton("mas", tr("Más"), "", self.env, tr("Lo demás de esta tarea"))
        self.rest.setParent(g)
        self.rest.clicked.connect(lambda: self._pop(self._fill_rest, self.rest))
        self.left_out: list = []
        self.extra.append(g)

    def _fill_rest(self, m: QMenu) -> None:
        for it in self.left_out:
            m.addAction(tr(it[2]), lambda it=it: self._pick(self.task, it, self.rest))

    @staticmethod
    def _tip(kind: str, k: str, word: str) -> str:
        from actions import registry as R
        a = R.get(A + ("tool." + k if kind == "tool" else k)) if kind in ("tool", "do") else None
        return tr(a.name if a else word)

    def _inner(self, key: str) -> QWidget:
        """Lo de dentro de un panel acoplado; al apagar vuelve a él."""
        d = self.view.host.docks[key]
        w = d.widget()
        if isinstance(w, QScrollArea) and w.objectName() == "vecPageScroll":
            inner = w.takeWidget()
            inner.setAutoFillBackground(False)                           # se lo puso el cuadro que lo desplazaba; al volver, otra vez
            self._undo.append(lambda: (w.setWidget(inner), inner.show()))
            return inner
        self._undo.append(lambda: (d.setWidget(w), w.show()))
        return w

    def _scroll(self, key: str):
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
        lb = QLabel(tr(text))
        lb.setObjectName("mcSub")
        return lb

    def _pages(self) -> None:
        v, self.pages = self.view, {}
        for key, (_name, docks) in PAGES.items():
            if key in ("layers", "refs", "fonts"):
                continue
            lay = self._scroll(key)
            have = [k for k in docks if k in v.host.docks]
            for k in have:
                d = v.host.docks[k]
                if len(have) > 1:
                    lay.addWidget(self._head(d.windowTitle()))
                w = self._inner(k)
                lay.addWidget(w, 1 if len(have) == 1 else 0)
                w.show()
                self.put(d, "isVisible", lambda key=key: self.at == key)          # lo preguntan Ventana › y quien los abre
            if len(have) > 1:
                lay.addStretch(1)
        self._layers()
        self._refs()
        import font_list_ui as FLU
        self.fonts = FLU.FontsPage(self)
        self._scroll("fonts").addWidget(self.fonts)
        self.view.canvas.docChanged.connect(self.fonts.look)
        self._undo.append(lambda: self.view.canvas.docChanged.disconnect(self.fonts.look))
        self.hide_for_now(v.contours_panel.title)                         # ya lo dice la cabecera
        for w in self.pages.values():
            self.panel.box.addWidget(w, 1)
            w.hide()
        self._undo.append(lambda: [(w.hide(), w.setParent(None), w.deleteLater()) for w in self.pages.values()])
        for cb in self.panel.findChildren(QComboBox):
            pol, n = cb.sizeAdjustPolicy(), cb.minimumContentsLength()
            cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(3)
            self._undo.append(lambda cb=cb, pol=pol, n=n: (cb.setSizeAdjustPolicy(pol), cb.setMinimumContentsLength(n)))
        g = v.f_dash.parentWidget().parentWidget().findChildren(QGridLayout)      # Trazo: las dos columnas, iguales
        for x in g:
            if x.indexOf(v.f_dash.parentWidget()) >= 0:
                x.setColumnStretch(0, 1)
                x.setColumnStretch(1, 1)
                self._undo.append(lambda x=x: (x.setColumnStretch(0, 0), x.setColumnStretch(1, 0)))
        for b in self.panel.findChildren(QAbstractButton):                # lo marcado va sobre el color del módulo: su dibujo, en tinta
            if b.isCheckable() and not b.icon().isNull():
                old, new = b.icon(), QIcon(b.icon())
                pm = old.pixmap(b.iconSize() * 2, QIcon.Normal, QIcon.Off)
                p = QPainter(pm)
                p.setCompositionMode(QPainter.CompositionMode_SourceIn)
                p.fillRect(QRect(QPoint(0, 0), pm.size()), QColor(B.INK))
                p.end()
                for mode in (QIcon.Normal, QIcon.Active):
                    new.addPixmap(pm, mode, QIcon.On)
                b.setIcon(new)
                self._undo.append(lambda b=b, old=old: b.setIcon(old))

    def _layers(self) -> None:
        """Capas: la lista, lo elegido (la tarjeta de siempre), las opciones de la herramienta y las ayudas."""
        v = self.view
        lay = self._scroll("layers")
        i = next(i for i in range(v.vx_layers_lay.count()) if (w := v.vx_layers_lay.itemAt(i).widget()) is not None and w.isAncestorOf(v.tree))
        tree = self.take(v.vx_layers_lay.itemAt(i).widget())
        low = tree.minimumHeight()
        tree.setMinimumHeight(210)
        self._undo.append(lambda: tree.setMinimumHeight(low))
        lay.addWidget(tree)
        tree.show()
        for b in tree.findChildren(QToolButton):                          # los siete botones de debajo caben en el panel
            if b.objectName() == "iconBtn":
                lo, hi = b.minimumWidth(), b.maximumWidth()
                b.setFixedWidth(36)
                self._undo.append(lambda b=b, lo=lo, hi=hi: (b.setMinimumWidth(lo), b.setMaximumWidth(hi)))
        self.tech_box = QWidget()
        g = QGridLayout(self.tech_box)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(6)
        for n, (text, aid) in enumerate((("Abrir DXF o DWG…", "file.open_dxf"), ("Guardar DXF…", "file.save_dxf"), ("Volver a capa normal", "tech.make_normal"))):
            b = QPushButton(tr(text))
            b.clicked.connect(lambda _=False, a=aid: _go(a))
            g.addWidget(b, n // 2, n % 2, 1, 2 if n == 2 else 1)
        lay.addWidget(self.tech_box)
        self.take(v.vx_card)
        lo, hi, m = v.vx_card.minimumWidth(), v.vx_card.maximumWidth(), v.vx_card.layout().contentsMargins()
        v.vx_card.setMinimumWidth(0)
        v.vx_card.setMaximumWidth(16777215)
        v.vx_card.layout().setContentsMargins(0, 0, 0, 0)
        self._undo.append(lambda: (v.vx_card.setMinimumWidth(lo), v.vx_card.setMaximumWidth(hi), v.vx_card.layout().setContentsMargins(m)))
        lay.addWidget(v.vx_card)
        self.opt_head = self._head("Opciones")
        lay.addWidget(self.opt_head)
        self.opt = {}
        for key, box in v.ctx.groups.items():
            if key != "style":                                            # relleno, trazo y grosor ya van en la tarjeta
                self.opt[key] = self._options(box)
                lay.addWidget(self.opt[key])
        show = v.ctx.show_groups

        def show_groups(title, keys, hint=""):
            show(title, keys, hint)
            self._opt_keys = set(keys)
            for k, w in self.opt.items():
                w.setVisible(k in keys)
            self.opt_head.setVisible(bool(set(keys) & set(self.opt)))
        self.put(v.ctx, "show_groups", show_groups)
        lay.addWidget(self._head("Ayudas"))
        h = QHBoxLayout()
        h.setSpacing(6)
        self.aid = {}
        for k, text in AIDS:
            b = self.aid[k] = QPushButton(tr(text))
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=k: v.toggle_view(k))
            h.addWidget(b)
        lay.addLayout(h)
        lay.addStretch(1)

    def _options(self, box) -> QWidget:
        """Las opciones de una herramienta, de la fila de siempre a dos columnas: el nombre y su campo, o los botones de dos en dos."""
        w = QWidget()
        g = QGridLayout(w)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(6)
        g.setColumnStretch(0, 1)
        g.setColumnStretch(1, 1)
        items = [box.layout().itemAt(i).widget() for i in range(box.layout().count())]
        row, col, label = 0, 0, False
        for x in items:
            if x is None or isinstance(x, QFrame) and not isinstance(x, QLabel) and x.maximumWidth() <= 2:        # las rayas
                continue
            self.take(x)
            if isinstance(x, QLabel):
                row, col = row + (1 if col else 0), 0
                g.addWidget(x, row, 0)
                x.show()
                label = True
                continue
            lo, hi, pol = x.minimumWidth(), x.maximumWidth(), x.sizePolicy()
            x.setMinimumWidth(0)
            x.setMaximumWidth(16777215)
            x.setSizePolicy(QSizePolicy.Expanding, pol.verticalPolicy())
            self._undo.append(lambda x=x, lo=lo, hi=hi, pol=pol: (x.setMinimumWidth(lo), x.setMaximumWidth(hi), x.setSizePolicy(pol)))
            if label:
                g.addWidget(x, row, 1)
                row, col, label = row + 1, 0, False
            elif isinstance(x, (QComboBox, QLineEdit)) or type(x) is QWidget:
                row, col = row + (1 if col else 0), 0
                g.addWidget(x, row, 0, 1, 2)
                row += 1
            else:
                g.addWidget(x, row, col)
                row, col = (row + 1, 0) if col else (row, 1)
        w.hide()
        self._undo.append(lambda: (w.hide(), w.setParent(None), w.deleteLater()))
        return w

    def _refs(self) -> None:
        v = self.view
        page = self.pages["refs"] = QWidget()
        page.setObjectName("mcRefs")
        rv = QVBoxLayout(page)
        rv.setContentsMargins(0, 0, 0, 0)
        self.take(v.refs)
        rv.addWidget(v.refs)
        v.refs.show()
        for fold, key in ((v.refs_fold, "refs"), (v.vx_fold, "layers")):
            for w in (fold.strip, fold.pin_btn, fold.fold_btn):
                if w is not None:
                    self.hide_for_now(w)
            was = fold._open
            self.put(fold, "set_open", lambda on, remember=True, k=key: self.open(k) if on else self.at == k and self.close())
            self.put(fold, "toggle", lambda k=key: self.press(k))
            self.put(fold, "is_open", lambda k=key: self.at == k)
            self.put(fold, "touch", lambda: None)
            self._undo.append(lambda fold=fold, was=was: (setattr(fold, "_open", was), fold._apply()))

    def _canvas(self) -> None:
        v, c = self.view, self.view.canvas
        self.put(VC, "ACTIVE", VC.ACTIVE)
        self.put(VL, "GREEN", VL.GREEN)
        self.put(VST, "ACTIVE", VST.ACTIVE)
        v.vx_tone = ""
        self._undo.append(lambda: (setattr(v, "vx_tone", ""), VTU._rebuild(v)))
        self.put(c, "pad", (0, 0, 0, 0))
        for name in ("fit_all", "fit_artboard"):
            fn = getattr(c, name)

            def fit(*a, _fn=fn):
                _fn(*a)
                self._fit = (self._where(), fit)
            self.put(c, name, fit)
        self._undo.insert(0, lambda: QTimer.singleShot(0, c, c.fit_all))
        c.installEventFilter(self)
        links = ((c.toolChanged, self.tool_changed), (c.selectionChanged, self._moved), (c.docChanged, self._changed), (c.viewOptionsChanged, self._moved),
                 (c.viewChanged, self.soon.start))
        for sig, fn in links:
            sig.connect(fn)
        self._undo.append(lambda: (c.removeEventFilter(self), [sig.disconnect(fn) for sig, fn in links]))
        self._fit = (self._where(), c.fit_all)

    def _docks_off(self) -> None:
        for d in self.view.host.docks.values():
            d.setVisible(False)
        if self.ready and self.view.persona == "export":
            self.open("export")

    def _layers_on(self, on) -> None:
        if on is None:
            self.press("layers")
        elif on:
            self.open("layers")
        elif self.at == "layers":
            self.close()

    # ------------------------------------------------------------ lo que pasa en el dibujo
    def tool_changed(self, tool: str) -> None:
        """Una tecla, un clic en la fila o el propio Vector han cambiado de herramienta."""
        k = TASK_OF.get(tool)
        if k:
            self.used[k] = tool
            self.task = k
            self.set_part(self.part_of(k))
        elif tool == "select":
            self.task = self.task if self.task == "combine" else ""       # con Combinar abierto se elige y se sigue combinando
        if not tool.startswith("tec_"):
            self._unmake()
        if tool in ("brush", "paint") and self.at == "brushes":
            self.open("brushes")
        self.soon.start()

    def _moved(self, *_a) -> None:
        self._follow()
        self.soon.start()

    def _changed(self, *_a) -> None:
        self._stale = True
        st = self.view.history.undo_stack
        if self._made is not None and len(st) > 1 and st[-2] is self._made:       # la capa técnica y lo primero que se dibuja, un solo Ctrl+Z
            st[-1].ops = self._made.ops + st[-1].ops
            del st[-2]
            self._made = None
            self.view.st_msg.setText(tr("Capa técnica creada: en milímetros, con el cero abajo a la izquierda de la mesa."))
        self.soon.start()

    def tech(self) -> bool:
        return self.view.doc is not None and self.view.canvas.tech_layer() is not None

    def _follow(self) -> None:
        """Al elegir una capa técnica se pasa a Técnico; con una normal, a Dibujo."""
        now = (id(self.view.doc), self.view.canvas.active_layer)
        if now != self._layer:
            other = self._layer is None or self._layer[0] != now[0]
            self._layer, self._stale = now, True
            if other:
                import font_list_ui as FLU
                FLU.offer(self.view, "vector")
            if other and self.only_font():                                # un dibujo que es una letra se abre en «Letra»
                self.set_part("font")
                return
            if not other and self.part == "font":
                return
            self.set_part("tech" if self.tech() else "draw")
            if self.part_of(self.task) not in ("", self.part):
                self.task = ""

    def only_font(self) -> bool:
        d = self.view.doc
        return bool(d and d.get("font")) and not any(x.get("children") for x in VM.layers(d)) and not self.quiet()

    def set_part(self, part: str) -> None:
        was = self.part
        super().set_part(part)
        if self.ready and was != self.part and "font" in (was, self.part):
            if self.part == "font":
                if self.font is None:
                    import font_ui as FU
                    self.font = FU.Desk(self)
                self.font.enter()
            elif self.font is not None:
                self.font.leave()

    def away(self) -> list[str]:
        """En «Letra» no hay color ni capas: eso es del dibujo."""
        return super().away() + (["select", "color", "layers"] if self.part == "font" else [])

    def choose(self, part: str) -> None:
        """La persona elige la parte: también la capa, si hay una de esa clase."""
        v, c = self.view, self.view.canvas
        self.set_part(part)
        if part == "font":
            self.sync()
            return
        if self.part_of(self.task) not in ("", part):
            self.task = ""
            c.set_tool("select")
        if v.doc is not None and self.tech() != (part == "tech"):
            lid = next((x["id"] for x in reversed(VM.layers(v.doc)) if bool(x.get("technical")) == (part == "tech")), None)
            if lid:
                c.active_layer = lid
                VTU._rebuild(v)
                self._layer = (id(v.doc), lid)
        self.sync()

    def _make(self) -> None:
        """Sin capa técnica, al coger la primera herramienta se crea sola; si no se llega a dibujar, se quita."""
        v = self.view
        self.choose("tech")
        if self.tech():
            return
        lid = v._do(tr("Capa técnica nueva"), lambda tx: VTE.new_layer(tx, v.doc, v.canvas.active_layer))
        if lid:
            v.canvas.active_layer = lid
            self._made = v.history.undo_stack[-1]
            self._layer = (id(v.doc), lid)
            VTU._rebuild(v)

    def _unmake(self) -> None:
        st = self.view.history.undo_stack
        if self._made is not None and st and st[-1] is self._made:
            self._made = None
            self.view.undo()
            if self.view.history.redo_stack:
                self.view.history.redo_stack.pop()
        self._made = None

    # ------------------------------------------------------------ valores
    def value(self, key: str) -> str:
        v, c = self.view, self.view.canvas
        if key == "constr":
            return tr("sí") if c.tech_tools().construction else tr("no")
        if key == "contours":
            return self._contours()
        if key == "layers":
            return str(len(VM.layers(v.doc))) if v.doc else FT.DASH
        if key in ROWS:
            t = c.tool if TASK_OF.get(c.tool) == key else self.used.get(key)
            return tr(WORD[t]) if t else ""
        return ""

    def short(self, key: str, value: str) -> str:
        """La herramienta que tienes la marca su fila; junto al dibujo, solo lo que se cuenta."""
        return "" if key in ROWS else value

    def _contours(self) -> str:
        if not self.tech():
            return ""
        if self._stale:
            import vector_technical_contours as VCO
            self._stale = False
            r = VCO.check(self.view.doc, self.view.canvas.tech_layer())
            n = len(r.items)
            self._count = tr("1 aviso") if n == 1 else tr("{n} avisos").format(n=n) if n else tr("cerrado") if r.closed else ""
        return self._count

    def is_on(self, key: str) -> bool:
        if key in FONT:
            return self.font is not None and self.font.is_on(key)
        if key == "select":
            return not self.task and self.view.canvas.tool == "select"
        if key == "constr":
            return self.view.canvas.tech_tools().construction
        if key == "more":
            return self._menu is not None
        if key == "layers" and self.pinned():                             # fijado, está siempre: no es lo que se hace ahora
            return False
        return key == self.task or key == self.at and key != "color"

    # ------------------------------------------------------------ pulsar
    def press(self, key: str) -> None:
        c = self.view.canvas
        if key in FONT:
            self.set_part("font")
            self.font.press(key)
        elif key == "select":
            self.task = ""
            c.set_tool("select")
        elif key == "more":
            self._pop(self.fill_more, self.bt["more"])
        elif key == "constr":
            c.tech_tools().toggle_construction()
        elif key in ROWS:
            if self.task == key:                                         # otra vez la misma: se recoge
                self.task = ""
                if TASK_OF.get(c.tool) == key:
                    c.set_tool("select")
                if self.at == {"color": "color", "text": "fonts"}.get(key):
                    self.close()
            else:
                self.set_part(self.part_of(key))
                if key in ("tdraw", "tretouch") and not self.tech():
                    self._make()
                first = next((it[1] for it in ROWS[key] if it[0] == "tool"), None)
                if first is None:
                    c.set_tool("select")
                else:
                    c.set_tool(self.used.get(key, first))
                self.task = key
                if key == "color" or key == "text" and not getattr(self.view, "vx_half", False):      # en media pantalla (TATUAJE) taparía el dibujo
                    self.open("color" if key == "color" else "fonts")
        elif key in PAGES:
            self.close() if self.at == key else self.open(key)
        self.sync()

    def _pick(self, task: str, it: tuple, b) -> None:
        v, (kind, k) = self.view, it[:2]
        if kind == "tool":
            v.canvas.set_tool(k)
        elif kind == "do":
            _go(k)
            if task == "combine":
                self.used[task] = k
        elif kind == "page":
            self.press(k)
        elif k == "symmetry":
            v.sym_menu.aboutToShow.emit()
            self._pop(v.sym_menu, b)
        else:
            self._pop(lambda m: self._fill(m, it[3]), b)
        self.sync()

    def _fill(self, m: QMenu, items) -> None:
        from actions import registry as R
        for aid in items:
            if not aid:
                m.addSeparator()
            elif aid[0] == "=":
                m.addAction(tr("Panel de {n}").format(n=tr(PAGES[aid[1:]][0]).lower()), lambda k=aid[1:]: self.open(k))
            elif R.get(A + aid) is not None:
                m.addAction(tr(R.get(A + aid).name.replace("Deformar: ", "").capitalize()), lambda a=aid: _go(a))

    def _pop(self, what, b) -> None:
        m = what if isinstance(what, QMenu) else QMenu(b)
        if m is not what:
            what(m)
        self._menu = m
        b.set_on(True)
        z, side = m.sizeHint(), self.pen_side()
        m.exec(b.mapToGlobal(QPoint(b.width() + 8, 0) if side == "left" else QPoint(-z.width() - 8, 0) if side else QPoint(0, -z.height() - 12)))
        self._menu = None
        self.soon.start()

    def open(self, key: str) -> None:
        if key not in self.pages:
            return
        for k, w in self.pages.items():
            w.setVisible(k == key)
        if key == "export":
            v = self.view
            v.export_panel.set_doc(v.doc)
            if not v.export_panel.folder.text():
                v.export_panel.folder.setText(v.ui_state.get("export_dir", ""))
        elif key == "contours":
            self.view.contours_panel.refresh()
        super().open(key)
        if self.part != "font":
            self.fc.shell.s.setValue(self._key("open"), key if key in ("layers", "color") else "layers")

    def close(self) -> None:
        super().close()
        if self.part != "font":
            self.fc.shell.s.setValue(self._key("open"), "")

    PIN = True

    def title(self, key: str) -> str:
        return tr(PAGES[key][0] if key in PAGES else self.font.TITLES[key])

    def width_of(self, key: str) -> int:
        if key in FONT:
            return 400 if self.fc.mode == "touch" else 372
        if key == "fonts":
            return 372
        return self.view.refs.width() + 24 if key == "refs" else 360 if self.fc.mode == "touch" else 320

    def need_h(self, w: int) -> int:
        if self.at in ("layers", "contours", "color", "transform", "brand", "dxf", "fonts") or self.at in FONT:
            body = self.pages[self.at].widget()
            lay = body.layout()
            lay.invalidate()
            lay.activate()
            h = lay.totalHeightForWidth(w - 31) if lay.hasHeightForWidth() else lay.sizeHint().height()
            return h + self.panel.head.sizeHint().height() + 40
        return 760

    # ------------------------------------------------------------ colocar
    def _fill_row(self, cls: str, vertical: bool, bare: bool, room: int = 0) -> None:
        """`room`: con tan poco sitio que ni sin las teclas cabe, lo último pasa a «···»."""
        now = (self.task, cls, vertical, bare, room)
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
        items = ROWS.get(self.task, ())
        mine = [it[1] for it in items]
        for b in (*self.tb.values(), self.rest):
            b.set_mode(cls)
            b.hint = "" if bare else b.key_hint
            b.setMinimumWidth(0)
            b.setMaximumWidth(16777215)
        while room and mine and sum(self.tb[k].sizeHint().width() for k in mine) + 10 + (self.rest.sizeHint().width() if len(mine) < len(items) else 0) > room:
            mine.pop()
        self.left_out = list(items[len(mine):])
        for k, b in self.tb.items():
            b.setVisible(k in mine)
        self.rest.setVisible(bool(self.left_out))
        wide = max((self.tb[k].sizeHint().width() for k in mine), default=0)
        for k in mine:
            if vertical:
                self.tb[k].setFixedWidth(wide)
            lay.addWidget(self.tb[k])
        if self.left_out:
            lay.addWidget(self.rest)
        lay.activate()

    def _place_sel(self, d: dict) -> int:
        up, side, r = super()._place_sel(d), self.pen_side(), d["r"]
        if not self.task:
            self.row.setGeometry(self.bar.x(), self.bar.y(), 0, 0)
            return up
        cls = {"pen": "pick_pen", "touch": "pick_touch"}.get(self.fc.mode, "pick")
        room, bare = r.width() - 2 * EDGE_GAP, self.fc.mode in ("pen", "touch")
        self._fill_row(cls, bool(side), bare)
        if not side and not bare and self.row_lay.sizeHint().width() > room:
            self._fill_row(cls, False, True)
        if not side and self.row_lay.sizeHint().width() > room:
            self._fill_row(cls, False, True, room)
        z = self.row_lay.sizeHint()
        self._row_h = z.height()
        if side:
            x = self.bar.geometry().right() + 7 if side == "left" else self.bar.x() - 6 - z.width()
            self.row.setGeometry(x, self.bar.y(), z.width(), z.height())
            return up
        w = min(z.width(), room)
        x = max(r.left() + EDGE_GAP, min(self.bar.x() + (self.bar.width() - w) // 2, r.right() + 1 - EDGE_GAP - w))
        self.row.setGeometry(x, self.bar.y() - z.height() - 6, w, z.height())
        if up:                                                            # el selector, sin sitio arriba, va encima de la fila
            self.sel.move(self.sel.x(), self.sel.y() - z.height() - 6)
        return up + z.height() + 6

    def quiet(self) -> bool:
        """Prestado a quien trae sus propios pinceles (ILUSTRACIÓN): ni tareas ni selector, solo el dibujo y el panel."""
        return bool(getattr(self.view, "vx_quiet", False))

    def has_sel(self) -> bool:
        return not self.quiet()

    def touch(self) -> None:
        if not self.quiet():
            super().touch()

    def side_w(self) -> int:
        if self.quiet():
            return 0
        return self.bar.width() + (6 + self.row.width() if self.task else 0)

    def place(self) -> None:
        if self.ready:
            super().place()
            if self.quiet():
                self.bar.hide()

    def lay_extra(self, d: dict, show: bool, m: list) -> None:
        v, c, r = self.view, self.view.canvas, d["r"]
        self.row.setVisible(show and bool(self.task) and not self.quiet())
        if self.quiet():
            d["floor"] = r.bottom() + 1
        top = d["top"]
        if self.sel is not None and not self.quiet() and self.host is v and self.sel.y() < r.top() + 60:
            top = max(top, self.sel.geometry().bottom() + 7)
        a = max(r.left() + m[0], d["left"] if not self.pen_side() else 0)
        b = r.right() + 1 - m[2]
        font = self.part == "font" and self.font is not None
        rulers = show and not font and c.view_opt("rulers") and c.rulers_fit()
        m[:] = [a - r.left(), top - r.top(), 0, 0] if rulers else [0, 0, 0, 0]          # las reglas, por dentro de los grupos; sin ellas, hasta el borde
        x0, y0 = (a, top) if rulers else (r.left(), r.top())
        n = VC.RULER if rulers else 0
        low = d["floor"] if self.task or self.pen_side() or self.quiet() or font else d["floor"] - getattr(self, "_row_h", 46) - 6     # abrir una tarea no mueve el dibujo
        pad = (max(0, a - x0) + n, max(0, top - y0) + n, max(0, r.right() + 1 - b), max(0, r.bottom() + 1 - low)) if show else (0, 0, 0, 0)
        self.hole = QRect(a, top, max(1, b - a), max(1, d["floor"] - top))
        if pad != self._pad:
            self._pad = c.pad = pad
            QTimer.singleShot(0, self, self.refit)
        if font and show:
            self.font.stage.place(QRect(c.mapFrom(self.host, self.hole.topLeft()), self.hole.size()))
        self.float_toast()

    def _where(self) -> tuple:
        c = self.view.canvas
        return (round(c.zoom, 5), round(c.pan[0], 1), round(c.pan[1], 1), c.rotation)

    def refit(self) -> None:
        """Cambia el hueco: si la vista estaba encajada, se vuelve a encajar; si no, se queda donde la persona la dejó."""
        if self.ready and self._fit is not None and self._fit[0] == self._where():
            self._fit[1]()

    def float_toast(self) -> None:
        v, c = self.view, self.view.canvas
        if not self.ready or not hasattr(self, "hole"):
            return
        t = v.vx_toast
        t.adjustSize()
        off = c.mapTo(self.host, QPoint(0, 0)) if self.host is not c else QPoint(0, 0)
        n = VC.RULER if c.view_opt("rulers") else 0
        t.move(max(n, self.hole.center().x() - off.x() - t.width() // 2), max(n + 6, self.hole.top() - off.y() + n + 6))
        t.raise_()

    # ------------------------------------------------------------ poner al día
    def sync(self) -> None:
        super().sync()
        if self.solo or not self.fc.on or not self.ready:
            return
        c = self.view.canvas
        self.rest.set_key(self.env, self.fc.shade(self.env))
        for k, b in self.tb.items():
            b.set_key(self.env, self.fc.shade(self.env))
            b.set_on(k == c.tool or k == self.at)
        for key in ("draw", "shapes", "tdraw", "tretouch"):               # el dibujo de la última herramienta usada; el nombre no cambia
            k = c.tool if TASK_OF.get(c.tool) == key else self.used.get(key)
            name, b = TOOL_ICON.get(k, self.icons[key]), self.bt[key]
            if b.icon_name != name:
                b.icon_name = name
                b.update()
        for k, b in self.aid.items():
            b.setChecked(bool(c.view_opt(k)))
        self.tech_box.setVisible(self.tech())

    def paint(self, tone: str) -> None:
        v = self.view
        VC.ACTIVE = VL.GREEN = tone
        if self.font is not None:
            self.font.build_pages(tone)
        VST.ACTIVE = tone
        self.tint((v.vx_vs,), tone)
        if v.vx_tone != tone:
            v.vx_tone = tone
            VTU._rebuild(v)
        hit = {"touch": 44, "pen": 36}.get(self.fc.mode, 34) - 2
        self.panel.setStyleSheet(v.styleSheet() + FT.css(tone, self.fc.mode) + f"""
QWidget#mcPanel QLabel#mcSub, QWidget#mcPanel QLabel#vxLbl {{ {T.ui_css(T.UI_TITLE)} font-size: 13px; font-weight: 600; letter-spacing: 0; color: {T.TEXT_SOFT};
    padding-top: 4px; }}
QWidget#mcPanel QFrame#vxCard, QWidget#mcPanel QFrame#vxLayers {{ background: transparent; border: 0; }}
QWidget#mcPanel QPushButton {{ min-height: {hit}px; padding: 0 6px; font-size: 13px; }}
QWidget#mcPanel QToolButton {{ min-height: {hit}px; min-width: 28px; border: 1px solid {T.SURFACE_3}; border-radius: 9px; background: {T.SURFACE_3};
    color: {T.TEXT_STRONG}; padding: 0 5px; }}
QWidget#mcPanel QToolButton#iconBtn {{ min-width: 26px; padding: 0 3px; }}
QWidget#mcPanel QToolButton:hover {{ border-color: {T.EDGE_HOVER}; }}
QWidget#mcPanel QToolButton:checked, QWidget#mcPanel QPushButton:checked, QWidget#mcPanel QPushButton#vxKind:checked {{ background: {tone}; border-color: {tone};
    color: {B.INK}; }}
QWidget#mcPanel QToolButton::menu-indicator {{ image: none; }}
QWidget#mcPanel QPushButton#primary {{ background: {tone}; border-color: {tone}; color: {B.INK}; font-weight: 600; }}
QWidget#mcPanel QPushButton#primary:disabled {{ background: {T.SURFACE_3}; border-color: {T.EDGE}; color: {T.MUTED}; }}
QWidget#mcPanel QTreeWidget {{ background: transparent; border: 0; outline: 0; }}
QWidget#mcPanel QWidget#vecPage, QWidget#mcPanel QListWidget {{ background: transparent; }}
QWidget#mcPanel QTreeWidget::item:selected {{ background: {T.SURFACE_4}; color: {T.TEXT_STRONG}; }}
QWidget#mcPanel QTreeWidget::branch:selected {{ background: {T.SURFACE_4}; }}
""" + FT.ticks(tone))
        v.canvas.update()

    def drop(self) -> None:
        self._unmake()
        if self.font is not None:
            self.font.drop()
        self.ready = False
        super().drop()

    # ------------------------------------------------------------ Más
    def fill_more(self, m: QMenu) -> None:
        """Lo que no está en la barra ni en un panel. Los menús de la P siguen teniéndolo todo."""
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
        if self.part == "font":
            add("Encajar la letra", self.font.stage.canvas.fit)
            add("Cambiar el nombre del dibujo…", lambda: VL.rename(v))
            return
        for k, text in (("hand", "Mover la vista"), ("zoom", "Lupa")):
            add(text, lambda k=k: v.canvas.set_tool("select" if v.canvas.tool == k else k), v.canvas.tool == k)
        sub = m.addMenu(tr("Paneles"))
        for k, (name, _d) in PAGES.items():
            add(name, lambda k=k: self.press(k), self.at == k, sub)
        for text, menu in (("Objeto", v.object_menu), ("Alinear y repartir", v.align_menu), ("Reglas, guías y cuadrícula", v.view_menu),
                           ("Reglas de perspectiva", v.persp_menu)):
            menu.aboutToShow.emit()
            menu.setTitle(tr(text))
            m.addMenu(menu)
        m.addSeparator()
        sub = m.addMenu(tr("Capa técnica"))
        for text, aid in (("Capa técnica nueva", "tech.new_layer"), ("Hacer técnica la capa", "tech.make"), ("Volver a capa normal", "tech.make_normal"),
                          ("Abrir DXF o DWG…", "file.open_dxf"), ("Guardar DXF…", "file.save_dxf")):
            add(text, lambda a=aid: _go(a), menu=sub)
        add("Importar SVG o imagen…", lambda: _go("file.import"))
        add("Abrir PDF o Illustrator (AI)…", lambda: _go("file.open_pdf"))
        add("Convertir una imagen en vector…", lambda: _go("file.vectorize"))
        add("Comprobar marca…", lambda: _go("file.brand_check"))
        m.addSeparator()
        add("Cambiar el nombre del dibujo…", lambda: VL.rename(v))

    # ------------------------------------------------------------ zoom y casillas (en «Vista»)
    def zoom(self, what: str) -> None:
        c, h = self.view.canvas if self.part != "font" else self.font.stage.canvas, self.hole
        off = c.mapTo(self.host, QPoint(0, 0))
        mid = (h.center().x() - off.x(), h.center().y() - off.y())
        if what == "fit":
            c.fit_artboard()
        else:
            c.set_zoom(1.0 if what == "100" else c.zoom * (1.25 if what == "+" else 0.8), mid)
        self.soon.start()

    def view_marks(self) -> list:
        """Imán, reglas, guías y cuadrícula, en Vista."""
        from PySide6.QtWidgets import QCheckBox
        v, out = self.view, []
        for k, text in MORE_AIDS if self.part != "font" else ():
            c = QCheckBox(tr(text))
            c.setChecked(bool(v.canvas.view_opt(k)))
            c.toggled.connect(lambda _on, k=k: v.toggle_view(k))
            out.append(c)
        self._marks = out
        return out

    def eventFilter(self, obj, e):
        t = e.type()
        if t == QEvent.KeyPress and e.key() == Qt.Key_Tab and not e.modifiers():
            import fold_panel as FP
            FP.tab([self])
            return True
        if t == QEvent.MouseButtonPress and e.button() == Qt.LeftButton and self.at not in ("refs", "contours"):
            self.touch()
        elif t == QEvent.Resize:
            QTimer.singleShot(0, self, self.refit)
            self.soon.start()
        return False
