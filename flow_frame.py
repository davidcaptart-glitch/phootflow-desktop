"""FLOW en el marco nuevo (D-493, trozo 8; dibujo `final/flow.png`, inventario en docs/marco_c.md).

Reparte lo que ya hay en `FlowView` y `flow_layout`. Arriba, el selector Maquetar · Imprenta · Compartir (D-505); abajo, las tareas de la parte
elegida; a la izquierda, el panel de la tarea (Páginas, de fábrica) y a la derecha lo elegido en la página. Si no caben los dos, se ve el último
que se ha tocado. El inicio de Flow sigue siendo una pantalla normal. Todo se presta y al apagar vuelve."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QComboBox, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMenu, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

import flow_layout as FLL
import shell_buttons as B
import shell_frame_tasks as FT
import theme as T
from shell_frame import EDGE_GAP, Group

tr = FT.tr
PAGES = {"pages": "Páginas", "photos": "Fotos", "text": "Texto", "design": "Diseño", "check": "Revisar", "tech": "Técnicas", "sizes": "Medidas",
         "gallery": "Galería", "review": "Revisión", "notes": "Comentarios", "refs": "Referencias"}
SHARED = ("gallery", "review", "notes")                    # las tres enseñan «Compartir»
GROUP_OF = {"production": "tech", "share": "gallery"}         # los grupos de siempre que aquí se llaman de otra forma
OLD_GROUP = {"check": "production", "tech": "production", "sizes": "production", "gallery": "share", "review": "share", "notes": "share"}
ALIGN = (("align_l", "A la izquierda"), ("align_hc", "Al centro"), ("align_r", "A la derecha"), ("align_t", "Arriba"), ("align_vc", "Al medio"),
         ("align_b", "Abajo"))
CAMPAIGN, FAR = "CAMPAÑA EN VARIAS MEDIDAS", "Distancia de lectura…"
SEL_W = 334
MIDDLE = 420                           # lo que tiene que quedar para la página con los dos paneles abiertos


class _Side(QObject):
    """Lo que `Panel` espera de quien lo lleva, para el panel de lo elegido."""

    def __init__(self, deck):
        super().__init__(deck)
        self.d = deck

    def set_pinned(self, on: bool) -> None:
        d = self.d
        d.fc.shell.s.setValue(d._key("pin_sel"), bool(on))
        d.chosen.pin.setText(tr("Fijado") if on else tr("Fijar"))
        d.soon.start()

    def close(self) -> None:
        self.d.show_chosen(False)


class FlowDeck(FT.Deck):
    env = "flow"
    parts = (("lay", "Maquetar", ("select", "frame", "link", "photos", "text", "design")),
             ("print", "Imprenta", ("check", "maker", "tech", "sizes", "price")),
             ("share", "Compartir", ("gallery", "review", "notes", "present")))
    icons = {"select": "elegir_2d", "frame": "marco_foto", "link": "conectar", "photos": "fotos", "text": "texto", "design": "diseno", "check": "revisar_hoja",
             "maker": "taller", "tech": "tecnicas_corte", "sizes": "medida", "price": "precio", "gallery": "galeria", "review": "revision_cliente",
             "notes": "comentarios", "present": "presentar", "pages": "paginas", "more": "mas"}
    overflow = ("price", "link", "frame", "present", "sizes", "review")
    whole = tr("La página entera")
    ready = tight = False
    _shape_was = None

    specs = (("select", "Elegir", "Elegir y mover lo que hay en la página", ("Mover",)), ("frame", "Marco", "Poner un marco para una foto", ()),
             ("link", "Conectar", "Une con una línea los dos elementos elegidos", ()), None,
             ("photos", "Fotos", "Tu biblioteca y tus colecciones: arrastra las fotos a la página", ("88",)),
             ("text", "Texto", "Títulos, textos, artículos, índice, tablas y notas", ("88",)),
             ("design", "Diseño", "Formas, marca, diagrama, distribuciones, línea temporal y vídeo", ("Sin marca",)),
             ("check", "Revisar", "Lo que hay que mirar antes de imprimir, y las letras del documento", ("88 avisos",)),
             ("maker", "Taller", "Medidas, sangrado, papel y precios de quien lo imprime", ("Laboratorio…",)),
             ("tech", "Técnicas", "Corte, plegado, taladros, ojales y cubierta", ("88",)),
             ("sizes", "Medidas", "La distancia de lectura y el mismo cartel en otras medidas", ("888 × 888",)),
             ("price", "Precio", "Presupuesto por páginas y tirada con los precios de tu laboratorio", ()),
             ("gallery", "Galería", "Fotos para que el cliente elija", ("Sin publicar",)),
             ("review", "Revisión", "Las páginas para que el cliente las apruebe o pida cambios", ("Sin publicar",)),
             ("notes", "Comentarios", "Lo que ha dicho el cliente", ("88 nuevos",)), None,
             ("present", "Presentar", "Pantalla completa desde el principio (F5)", ()), None,
             ("pages", "Páginas", "Las páginas del documento", ("88–88 de 88",)), ("more", "Más", "Lo demás de Flow", ()))

    # ------------------------------------------------------------ montar
    def build(self) -> None:
        v = self.view
        self.ready, self._menu, self.last, self.tight, self._sel, self._fit = False, None, "task", False, [], None
        self.sel_open = self.fc.shell.s.value(self._key("sel"), "1") == "1"
        v.marco_flota = self.working()
        self.add_tasks([t and (t[0], tr(t[1]), tr(t[2]), t[3], self.select_menu if t[0] == "select" else self.present_menu if t[0] == "present" else None)
                        for t in self.specs])
        self._undo.append(lambda: self._back_to_old(v))                # lo último: los grupos y paneles, como antes
        ctx = v.editor.layout().itemAt(0).widget()
        for w in (ctx, v.fl_left, v.fl_left_rail, v.fl_right, v.fl_right_rail):
            self.hide_for_now(w)
        for w in (v.fl_palette, v.fl_pill):
            self.hide_for_now(w)
            self.put(w, "setVisible", lambda _on: None)                  # `flow_layout.refresh` los enseña con cada documento
        self.cells: dict = {}
        self._undo.append(self._old_cells)
        self._pages()
        self._chosen()
        self._fill()
        self._canvas()
        self.ready = True
        if self.fc.shell.s.value(self._key("open"), "1") == "1":
            self.open("pages")

    @staticmethod
    def _back_to_old(v) -> None:
        for side, on in (("left", FLL.toggle_left), ("right", FLL.toggle_right)):
            on(v, v.fl_settings.value(f"flow/{side}_open", True) not in (False, "false"), remember=False)
        FLL.select_group(v, v.fl_group, open_=False)
        FLL.refresh(v)

    def _pages(self) -> None:
        v, box = self.view, self.panel.box
        self.check = QWidget()
        cv = QVBoxLayout(self.check)
        cv.setContentsMargins(0, 0, 8, 0)
        cv.setSpacing(8)
        self.issues = QListWidget()
        self.issues.setWordWrap(True)
        self.issues.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.issues.setAccessibleName(tr("Avisos para la imprenta"))
        self.issues.itemActivated.connect(self.go_to)
        cv.addWidget(self.issues)
        h = QHBoxLayout()
        h.setSpacing(6)
        self.b_go, self.b_again = QPushButton(tr("Ir al sitio")), QPushButton(tr("Volver a revisar"))
        self.b_go.setToolTip(tr("Enseña en la página lo que dice el aviso (o doble clic en él)"))
        self.b_go.clicked.connect(lambda _=False: self.go_to(self.issues.currentItem()))
        self.b_again.clicked.connect(lambda _=False: self.revise())
        self.issues.currentItemChanged.connect(lambda *_: self.b_go.setEnabled(self._spot(self.issues.currentItem())[0] is not None))
        for b in (self.b_go, self.b_again):
            h.addWidget(b)
        cv.addLayout(h)
        self.entry = QLabel()
        self.entry.setWordWrap(True)
        cv.addWidget(self.entry)
        box.addWidget(self.check)
        self.take(v.fl_lstack)
        v.fl_lstack.setMinimumHeight(1)                     # la página más alta no manda sobre las demás
        self._undo.append(lambda: v.fl_lstack.setMinimumHeight(0))
        box.addWidget(v.fl_lstack, 1)
        self.refs_page = QWidget()
        self.refs_page.setObjectName("mcRefs")
        rv = QVBoxLayout(self.refs_page)
        rv.setContentsMargins(0, 0, 0, 0)
        self.take(v.refs)
        rv.addWidget(v.refs)
        v.refs.show()
        box.addWidget(self.refs_page, 1)
        # «Compartir», en dos vistas: lo que se enseña y lo que contestan
        share = v.sh_tree.parentWidget()
        intro = next(w for w in share.findChildren(QLabel) if w.objectName() == "muted")
        answer = next(b for b in share.findChildren(QPushButton) if b.text() == "Responder")
        for x in (v.sh_tree, v.sh_comments):
            self._undo.append(lambda x=x, low=x.minimumHeight(), high=x.maximumHeight(): (x.setMinimumHeight(low), x.setMaximumHeight(high)))
        self.only_share, self.only_notes = [intro, v.sh_drive, v.sh_connect], [v.sh_comments, v.sh_reply, v.sh_resolve, answer]
        self._undo.append(lambda: [w.setVisible(True) for w in (*self.only_share, *self.only_notes)])
        for cb in v.fl_lstack.findChildren(QComboBox):
            self._slim(cb)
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

    def _slim(self, cb) -> None:
        pol, n = cb.sizeAdjustPolicy(), cb.minimumContentsLength()
        cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        cb.setMinimumContentsLength(3)
        self._undo.append(lambda: (cb.setSizeAdjustPolicy(pol), cb.setMinimumContentsLength(n)))

    def _chosen(self) -> None:
        """A la derecha, lo elegido: medidas, alinear y lo propio de cada cosa; debajo, las capas, la página y la imprenta."""
        v = self.view
        g = self.chosen = FT.Panel(_Side(self), v)
        g.setAccessibleName(tr("Lo elegido"))
        g.setProperty("assistantAvoid", True)
        sc = self.area_r = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = self.body_r = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 0, 7, 0)
        lay.setSpacing(8)
        inner = v.fl_props.takeWidget()
        inner.setObjectName("mcProps")
        self._undo.append(lambda: (lay.removeWidget(inner), v.fl_props.setWidget(inner), inner.setObjectName(""), inner.show()))
        il = inner.layout()
        m = il.contentsMargins()
        il.setContentsMargins(0, 0, 0, 0)
        self._undo.append(lambda: il.setContentsMargins(m))
        lay.addWidget(inner)
        inner.show()
        self.hide_for_now(v.p_title)
        form = next(il.itemAt(i).layout() for i in range(il.count()) if isinstance(il.itemAt(i).layout(), QFormLayout))
        rows = {q.text(): q for q in (form.itemAt(i).widget() for i in range(form.count())) if isinstance(q, QLabel)}
        for name in ("X · Y", "Ancho · alto", "Giro", "Opacidad"):
            self.hide_for_now(rows[name])
        heads = [w for w in (il.itemAt(i).widget() for i in range(il.count())) if isinstance(w, QLabel) and w.objectName() == "blockTitle"]
        old = il.itemAt(il.indexOf(heads[1]) + 1).layout()               # los botones de «Alinear y ordenar»
        # medidas, de dos en dos y con su nombre encima
        self.size_box = QWidget()
        g2 = QGridLayout(self.size_box)
        g2.setContentsMargins(0, 0, 0, 0)
        g2.setHorizontalSpacing(8)
        g2.setVerticalSpacing(3)
        for n, (name, w) in enumerate((("X", v.p_geo["x"]), ("Y", v.p_geo["y"]), ("Ancho", v.p_geo["w"]), ("Alto", v.p_geo["h"]),
                                       ("Giro", v.p_rot), ("Opacidad", v.p_op))):
            q = QLabel(tr(name))
            q.setBuddy(w)
            w.setAccessibleName(tr(name))
            g2.addWidget(q, n // 2 * 2, n % 2)
            self.take(w)
            g2.addWidget(w, n // 2 * 2 + 1, n % 2)
        # alinear: seis dibujos en una fila; debajo, lo demás
        self.align_box = QWidget()
        g3 = QGridLayout(self.align_box)
        g3.setContentsMargins(0, 0, 0, 0)
        g3.setSpacing(6)
        for n, w in enumerate([old.itemAt(k).widget() for k in range(old.count())]):
            self.take(w)
            if n < 6:
                self._draw(w, *ALIGN[n])
                g3.addWidget(w, 0, n)
            else:
                g3.addWidget(w, 1 + (n - 6) // 2, (n - 6) % 2 * 3, 1, 3)
            w.show()
        self.hide_for_now(heads[1])
        self.take(v.c_margins)
        g3.addWidget(v.c_margins, 4, 0, 1, 6)
        self.take(v.fl_photo_box)
        for n, w in enumerate((self.size_box, self._word("Alinear"), self.align_box, v.fl_photo_box)):
            lay.insertWidget(n, w)
        self.with_sel = [self.size_box, self.align_word, self.align_box, v.wrap_row, rows["Texto alrededor"]]
        self._undo.append(lambda: (v.wrap_row.show(), rows["Texto alrededor"].show()))
        for cb in (*inner.findChildren(QComboBox),):
            self._slim(cb)
        # imprenta y exportar
        self.print_box = QWidget()
        pv = QGridLayout(self.print_box)
        pv.setContentsMargins(0, 0, 0, 0)
        pv.setVerticalSpacing(5)
        t = QLabel("IMPRENTA")
        t.setObjectName("blockTitle")
        pv.addWidget(t, 0, 0)
        self.take(v.fl_warn)
        pv.addWidget(v.fl_warn, 0, 1, Qt.AlignRight)
        for n, (key, name) in enumerate((("maker", "Fabricante"), ("spine", "Lomo"), ("review", "Revisión")), 1):
            pv.addWidget(QLabel(tr(name)), n, 0)
            self.take(v.fl_print[key])
            pv.addWidget(v.fl_print[key], n, 1, Qt.AlignRight)
        lay.addWidget(self.print_box)
        self.take(v.fl_export)
        lay.addWidget(v.fl_export)
        lay.addStretch(1)
        sc.setWidget(body)
        g.box.addWidget(sc, 1)
        g.pin.setChecked(self.sel_pinned())
        g.pin.setText(tr("Fijado") if self.sel_pinned() else tr("Fijar"))
        g.pin.setToolTip(tr("Fijado, se queda aunque no haya nada elegido"))
        self.extra.append(g)

    def _word(self, text: str) -> QLabel:
        q = self.align_word = QLabel(tr(text))
        return q

    def _draw(self, b, icon: str, name: str) -> None:
        """Un botón con su dibujo en vez del signo."""
        import icons as I
        text, tip = b.text(), b.toolTip()
        b.setText("")
        b.setIcon(I.icon(icon, 18, T.TEXT_STRONG))
        b.setToolTip(tr(name))
        b.setAccessibleName(tr(name))
        self._undo.append(lambda: (b.setIcon(QIcon()), b.setText(text), b.setToolTip(tip), b.setAccessibleName("")))

    def _fill(self) -> None:
        """«Rellenar el álbum», mientras haya marcos vacíos."""
        v = self.view
        g = self.fill = Group(v, tr("Marcos vacíos"))
        g.cut, g.square = 14, True
        h = QHBoxLayout(g)
        h.setContentsMargins(14, 0, 5, 0)
        h.setSpacing(12)
        self.fill_text = QLabel()
        h.addWidget(self.fill_text)
        b = self.fill_btn = B.WordButton(tr("Rellenar"), "", self.env, v.fl_pill_btn.toolTip())
        b.setAccessibleName(tr("Rellenar los marcos vacíos con fotos"))
        b.clicked.connect(lambda _=False: FLL.fill_album(v))
        h.addWidget(b)
        self.extra.append(g)

    def _canvas(self) -> None:
        v, c = self.view, self.view.canvas
        c.installEventFilter(self)
        v.stack.currentChanged.connect(self._screen)
        self._undo.append(lambda: (c.removeEventFilter(self), v.stack.currentChanged.disconnect(self._screen)))
        fit = c.fit

        def fitted():
            fit()
            self._fit = (c.scale, c.off.x(), c.off.y()) if c.doc else None
        self.put(c, "fit", fitted)
        self.put(c, "mc_pad", (0, 0, 0, 0))
        self.put(v, "fl_tone", "")

        def again():                                                      # al apagar: la página, otra vez centrada
            c.update()
            c.doc and QTimer.singleShot(0, c, c.fit)
        self._undo.insert(0, again)
        self._home()

    # ------------------------------------------------------------ el inicio de Flow, en una ventana estrecha
    def _home(self) -> None:
        """Sus tarjetas, de tres en tres o de dos en dos: con tres fijas, la ventana no cabía en una pantalla al 125 %."""
        self.tiles = []
        if getattr(self.view, "home_page", None) is not None:      # el inicio nuevo (flow_home) ya se reparte solo
            return
        h = self.view.home
        lay = h.layout()
        self.tiles_grid = next(lay.itemAt(i).layout() for i in range(lay.count()) if isinstance(lay.itemAt(i).layout(), QGridLayout))
        g = self.tiles_grid
        self.tiles = sorted(((g.getItemPosition(i), g.itemAt(i).widget()) for i in range(g.count())), key=lambda x: x[0][:2])
        text = next(w for w in (lay.itemAt(i).widget() for i in range(lay.count())) if isinstance(w, QLabel) and w.objectName() == "muted")
        text.setWordWrap(True)
        low = (h.minimumWidth(), h.minimumHeight())
        self._undo.append(lambda: (self._tiles(3), text.setWordWrap(False), h.setMinimumSize(*low)))
        self.cols = 3
        h.installEventFilter(self)
        self._undo.append(lambda: h.removeEventFilter(self))
        import shell_inside_old as OLD
        big = [w for _at, w in self.tiles if w.objectName() == "stepNext"]      # ninguna tarjeta está elegida: todas iguales
        for b in big:
            b.setObjectName("step")
        OLD.wear(h, "flow")
        self._undo.append(lambda: ([b.setObjectName("stepNext") for b in big], OLD.take_off(h)))
        self._home_fit()

    def _tiles(self, cols: int) -> None:
        for n, (at, w) in enumerate(self.tiles):
            self.tiles_grid.removeWidget(w)
            self.tiles_grid.addWidget(w, *(at if cols == 3 else (n // cols, n % cols, 1, 1)))
        self.cols = cols

    def _home_fit(self) -> None:
        if not self.tiles:
            return
        h = self.view.home
        m, tile = h.layout().contentsMargins(), max(w.sizeHint().width() for _at, w in self.tiles)
        need = lambda n: n * tile + (n - 1) * self.tiles_grid.horizontalSpacing() + m.left() + m.right()      # noqa: E731
        cols = 3 if h.width() >= need(3) else 2
        if cols != self.cols:
            self._tiles(cols)
        shown = self.view.stack.currentWidget() is h
        h.setMinimumSize(need(2) if shown else 1, 0 if shown else 1)     # sin verse, no manda sobre el documento

    def _screen(self, *_a) -> None:
        """Del inicio de Flow a un documento, o al revés: el inicio no lleva mandos flotantes."""
        self.view.marco_flota = self.working()
        self._home_fit()
        QTimer.singleShot(0, self, self.fc.refresh)

    def working(self) -> bool:
        return self.view.doc is not None and self.view.stack.currentWidget() is self.view.editor

    def showing(self) -> bool:
        return self.working() and super().showing()

    # ------------------------------------------------------------ valores
    def value(self, key: str) -> str:
        v = self.view
        doc = v.doc
        if not doc:
            return ""
        if key == "select":
            return tr("Mover") if v.fl_tool == "hand" else ""
        if key == "pages":
            sp, n = v.canvas.spread(), len(doc["pages"])
            return tr("{a} de {n}").format(a="–".join(str(i + 1) for i in (sp[:1] + sp[1:][-1:])), n=n)
        if key == "photos":
            return str(sum(1 for p in doc["pages"] for e in p["elements"] if e.get("type") == "image" and e.get("asset"))) or FT.DASH
        if key == "text":
            return str(len(doc.get("stories") or ())) if doc.get("stories") else FT.DASH
        if key == "design":
            return (doc.get("brand") or {}).get("name") or tr("Sin marca")
        if key == "check":
            n = sum(1 for i in getattr(v, "fl_issues", ()) if i.get("level") in ("error", "warning"))
            return tr("{n} avisos").format(n=n) if n > 1 else tr("1 aviso") if n else tr("Sin avisos")
        if key == "maker":
            name = v._profile().get("name", "").split("(")[0].strip() if "production" in doc else ""
            return (name if len(name) <= 16 else name[:15].rstrip() + "…") or FT.DASH
        if key == "tech":
            return str(sum(1 for p in doc["pages"] for e in p["elements"] if e.get("tech")) or FT.DASH)
        if key == "sizes":
            if "production" not in doc and doc.get("unit") != "mm":
                return FT.DASH
            import production as PR
            k = float((doc.get("production") or {}).get("scale", 1.0))
            w, h = (x * k for x in _page_mm(PR, doc, v.page))
            return f"{w:.0f} × {h:.0f}"
        if key in SHARED:
            import flow_share as SH
            if key == "notes":
                import flow_notify as FN
                new, n = FN.unread_count(doc), sum(len(c) for s in SH.shares(doc) for c in s["comments"].values())
                return (tr("{n} nuevos").format(n=new) if new > 1 else tr("1 nuevo")) if new else str(n or FT.DASH)
            s = self.share_of(key)
            return FT.DASH if s is None else tr("Publicada") if s.get("shared") else tr("Sin publicar")
        return ""

    def short(self, key: str, value: str) -> str:
        """Junto al dibujo, lo que se cuenta; la marca, el taller y lo publicado, en la ayuda."""
        return "" if key in ("select", "design", "maker", "gallery", "review") else value

    def share_of(self, kind: str):
        import flow_share as SH
        return next((s for s in reversed(SH.shares(self.view.doc or {})) if s["kind"] == kind), None)

    def is_on(self, key: str) -> bool:
        if key == "more":
            return self._menu is not None
        if key == "select":                               # sin otra tarea abierta, lo que haces es elegir
            return self.at in ("", "pages", "refs") or not self.has_panel() or self.view.fl_tool == "hand"
        return key != "pages" and self.at == key and self.has_panel()

    # ------------------------------------------------------------ pulsar
    def press(self, key: str) -> None:
        v = self.view
        if key == "select":
            FLL.use_tool(v, "select")
            if self.at not in ("", "pages"):
                self.home_panel()
        elif key in ("frame", "link"):
            FLL.use_tool(v, "frame" if key == "frame" else "connector")
        elif key == "maker":
            v.profiles_dialog()
        elif key == "price":
            import flow_albums_ui as FA
            FA.quote_dialog(v)
        elif key == "present":
            v.present()
        elif key == "more":
            self.more_menu(self.bt["more"])
        elif self.at == key and self.has_panel():
            self.close() if key == "pages" or not self.pinned() else self.home_panel()
        else:
            self.open(key)
        self.sync()

    def home_panel(self) -> None:
        """Se deja una tarea: con el panel fijado vuelven las páginas."""
        self.open("pages") if self.pinned() else self.close()

    def open(self, key: str) -> None:
        v = self.view
        self.last = "task"
        self.check.setVisible(key == "check")
        self.refs_page.setVisible(key == "refs")
        v.fl_lstack.setVisible(key != "refs")
        if key in SHARED:
            v.fl_lstack.setCurrentWidget(v.fl_pages_ui["share"])
            for ws, on in ((self.only_share, key != "notes"), (self.only_notes, key == "notes")):
                for w in ws:
                    w.setVisible(on)
            s = self.share_of(key) if key != "notes" else None
            i = v.sh_combo.findData(s["id"]) if s else -1
            if i >= 0:
                v.sh_combo.setCurrentIndex(i)
        elif key in ("text", "design", "check", "tech", "sizes"):
            v.fl_lstack.setCurrentWidget(v.fl_pages_ui["design"])
            self.sections(key)
            if key == "check":
                self.revise()
        elif key != "refs":
            v.fl_lstack.setCurrentWidget(v.fl_pages_ui[key])
        v.fl_group = OLD_GROUP.get(key, key if key != "refs" else v.fl_group)
        super().open(key)
        self.fc.shell.s.setValue(self._key("open"), "1")

    def close(self) -> None:
        super().close()
        self.fc.shell.s.setValue(self._key("open"), "0")

    def _regrid(self) -> None:
        """Los botones que se ven, seguidos: sin huecos donde estaban los de otra tarea."""
        for title, items in self.view.fl_sections:
            for g in (it.layout() for it in items):
                if not isinstance(g, QGridLayout):
                    continue
                if g not in self.cells:
                    self.cells[g] = [(g.itemAt(i).widget(), g.getItemPosition(i)) for i in range(g.count()) if g.itemAt(i).widget() is not None]
                cells = self.cells[g]
                if any(at[2] * at[3] > 1 for _w, at in cells):
                    continue
                for (w, _at), (_w, at) in zip(sorted(cells, key=lambda x: x[0].isHidden()), cells):
                    g.removeWidget(w)
                    g.addWidget(w, *at)

    def _old_cells(self) -> None:
        for g, cells in self.cells.items():
            for w, at in cells:
                g.removeWidget(w)
                g.addWidget(w, *at)

    def sections(self, key: str) -> None:
        """Las secciones de «Elementos» que tocan en cada tarea."""
        v = self.view
        FLL._filter_sections(v, "design" if key == "design" else "text" if key == "text" else "production")
        v.fl_prod_box.hide()                               # sus cuatro botones son tareas (y Exportar, el de arriba)
        for title, items in v.fl_sections:
            for w in (w for it in items for w in FLL._item_widgets(it)):
                if title == CAMPAIGN:
                    w.setVisible(key == "sizes")
                elif isinstance(w, QPushButton) and w.text() == FAR:
                    w.setVisible(key == "sizes")
                elif title == "CAPAS TÉCNICAS":
                    w.setVisible(key == "tech")
                elif title.startswith("TIPOGRAFÍAS"):
                    w.setVisible(key == "check")
        self._regrid()

    def group(self, key: str, open_: bool = True) -> None:
        """Flow pide uno de sus grupos de siempre (el menú Ventana, «Rellenar el álbum»…)."""
        key = GROUP_OF.get(key, key)
        if key in PAGES and open_:
            self.open(key)

    # ------------------------------------------------------------ revisar
    def revise(self) -> None:
        v = self.view
        if not v.doc:
            return
        v.fl_issues = v.print_issues()
        self.list_issues()
        FLL.refresh(v)

    def list_issues(self) -> None:
        import production as PR
        v, lst = self.view, self.issues
        lst.clear()
        col = {PR.ERROR: T.DANGER, PR.WARNING: T.WARN, PR.INFO: T.MUTED}
        for it in v.fl_issues:
            li = QListWidgetItem(f"{PR.LEVELS[it['level']]}: {it['message']}", lst)
            li.setIcon(_dot(col[it["level"]]))
            li.setData(Qt.UserRole, (it.get("page"), it.get("element")))
            li.setToolTip("\n".join(x for x in (it.get("where"), it.get("why"), it.get("fix")) if x))
        if not v.fl_issues:
            QListWidgetItem(tr("Sin avisos: listo para imprimir."), lst)
        lst.setFixedHeight(min(300, 14 + sum(max(34, lst.sizeHintForRow(i)) for i in range(min(lst.count(), 7)))))
        self.b_go.setEnabled(False)
        p = v._profile()
        self.entry.setText(tr("Entrega: {n} · sangrado {b} mm · {c}").format(n=p.get("name", ""), b=f"{float(p.get('bleed_mm', 0)):g}".replace(".", ","),
                                                                      c=str(p.get("color", "") or "RGB").upper()))

    @staticmethod
    def _spot(li):
        return (li.data(Qt.UserRole) or (None, None)) if li is not None else (None, None)

    def go_to(self, li) -> None:
        v = self.view
        page, el = self._spot(li)
        if page is None:
            return
        v.set_page(page)
        if el:
            v.canvas.sel = [el]
            v.canvas.selection_changed.emit()
        v.canvas.update()

    # ------------------------------------------------------------ colocar
    def _flag(self, what: str, default: bool) -> bool:
        x = self.fc.shell.s.value(self._key(what), default)
        return x if isinstance(x, bool) else str(x).lower() in ("1", "true")

    @property
    def PIN(self) -> bool:                                 # de fábrica, fijado si sobra sitio (inventario, punto 4)
        return self.fc.root.width() >= 1600

    def sel_pinned(self) -> bool:
        return self._flag("pin_sel", True)

    def panel_side(self) -> str:
        return self.pen_side() or "left"

    def title(self, key: str) -> str:
        return tr(PAGES[key])

    def width_of(self, key: str) -> int:
        if key == "refs":
            return self.view.refs.width() + 24
        return 360 if self.fc.mode == "touch" else 268 if key == "pages" else FT.PINNED_W

    def need_h(self, w: int) -> int:
        if self.at in SHARED:
            return self._share_h(w - 24) + self.panel.head.sizeHint().height() + 46
        if self.at in ("text", "design", "check", "tech", "sizes"):
            body = self.view.fl_pages_ui["design"].widget()
            body.layout().activate()
            n = body.layout().sizeHint().height() + (self.check.sizeHint().height() + 8 if self.at == "check" else 0)
            return n + self.panel.head.sizeHint().height() + 46
        return 2000

    def _share_h(self, w: int) -> int:
        """Lo que pide de alto «Compartir»: las listas, según lo que tengan."""
        v = self.view
        lay = v.sh_tree.parentWidget().layout()
        for x, rows in ((v.sh_tree, v.sh_tree.topLevelItemCount()), (v.sh_comments, v.sh_comments.count())):
            h = 34 + sum(max(28, x.sizeHintForRow(i)) for i in range(min(rows, 40))) if rows else 72
            if x.minimumHeight() != min(h, 380):
                x.setFixedHeight(min(h, 380))
        lay.activate()
        return lay.totalHeightForWidth(w - 9) if lay.hasHeightForWidth() else lay.totalSizeHint().height()

    def _host(self) -> QWidget:
        """En la dividida estrecha el panel de la tarea empieza cerrado: la página es lo primero. Al volver, como estaba."""
        was, h = self.host, super()._host()
        if h is not was:
            QTimer.singleShot(60, self, self._narrow)              # cuando ya tiene su ancho
        return h

    def _narrow(self) -> None:
        if self.host is self.view:
            if self.at and self.area()["r"].width() < self.width_of(self.at) + 2 * EDGE_GAP + 2 * MIDDLE:
                self._put_by = self.at
                super().close()                                            # sin apuntarlo: no lo ha cerrado la persona
        elif self._put_by:
            key, self._put_by = self._put_by, ""
            if not self.at:
                self.open(key)

    _put_by = ""

    def wants_chosen(self) -> bool:
        return self.part == "lay" and self.working() and self.sel_open and (self.sel_pinned() or bool(self.view.canvas.sel))

    def show_chosen(self, on: bool) -> None:
        self.sel_open = on
        if on and self.part != "lay":                                      # lo elegido es cosa de «Maquetar»
            self.set_part("lay")
        self.last = "chosen" if on else "task"
        self.fc.shell.s.setValue(self._key("sel"), "1" if on else "0")
        self.sync()

    def has_panel(self) -> bool:
        return not (self.tight and self.last == "chosen" and self.wants_chosen())

    def place(self) -> None:
        if not self.ready:
            return
        if self.view.isVisible() and not self.solo:
            r = self.area()["r"]
            left = self.width_of(self.at) if self.at else 0
            bars = 0 if self.host is self.view or not self.fc.pinned() else 90
            self.tight = bool(left) and r.width() - bars - left - SEL_W - 60 < MIDDLE
        super().place()

    def lay_extra(self, d: dict, show: bool, m: list) -> None:
        if not self.ready:
            return
        v, r, side = self.view, d["r"], self.pen_side()
        # lo elegido, al otro lado
        on = show and self.wants_chosen() and (self.has_panel() is False or not (self.tight and self.at))
        if on:
            w = min(360 if self.fc.mode == "touch" else SEL_W, r.width() - 2 * EDGE_GAP)
            g = self.chosen
            g.setFixedWidth(w)
            at_left = self.panel_side() == "right"
            x = d["left"] if at_left else r.right() + 1 - EDGE_GAP - w
            low = d["bottom"] - (self.fc.low if self.host is not self.view else 0) - 4
            floor = min(d["floor"], low) if not side else min(low, d["bottom"])
            self.body_r.layout().activate()
            need = self.body_r.layout().sizeHint().height() + g.head.sizeHint().height() + 46
            g.setGeometry(x, d["top"], w, max(160, min(floor - d["top"], need)))
            if r.width() - w - 30 >= 400:
                i = 0 if at_left else 2
                m[i] = max(m[i], (x + w + 14 - r.left()) if at_left else r.right() + 1 - x + 14)
        self.chosen.setVisible(on)
        # marcos vacíos
        n = self.empty_frames() if show else 0
        if n:
            self.fill_text.setText(tr("{n} marcos vacíos").format(n=n) if n > 1 else tr("1 marco vacío"))
            self.fill_btn.set_mode({"pen": "pick_pen", "touch": "pick_touch"}.get(self.fc.mode, "pick"))
            g = self.fill
            g.setFixedHeight(self.fc.d["group"])
            g.layout().invalidate()
            w = g.layout().sizeHint().width()
            a, b = r.left() + (m[0] or d["left"] - r.left()), r.right() + 1 - m[2]
            x = (a + b - w) // 2 if side else self.bar.x() + (self.bar.width() - w) // 2
            g.setGeometry(max(a, min(x, b - w)), d["floor"] - g.height() - 2, w, g.height())
            d["floor"] -= g.height() + 6
            if self.at and self.has_panel() and g.geometry().intersects(self.panel.geometry()) or on and g.geometry().intersects(self.chosen.geometry()):
                n = 0                                       # en un panel estrecho no cabe: sigue en «Más»
        self.fill.setVisible(bool(n))
        # la página se encaja en lo que queda; el lienzo sigue llegando a los bordes
        gap = 10
        off = QPoint(0, 0) if self.host is self.view else v.mapTo(self.host, QPoint(0, 0))
        c = QRect(v.canvas.mapTo(v, QPoint(0, 0)) + off, v.canvas.size())         # en la dividida, la vista puede ser más ancha que su panel
        pad = (max(0, r.left() - c.left() + max(m[0], d["left"] - r.left())) + gap, max(0, d["top"] - c.top()) + (0 if self.host is not self.view else self._sel_h()) + gap,
               max(0, c.right() - r.right() + m[2]) + gap, max(0, c.bottom() + 1 - d["floor"]) + gap) if show else (0, 0, 0, 0)
        m[:] = [0, 0, 0, 0]
        self.pad(pad)

    def _sel_h(self) -> int:
        return self.sel.height() + 4 if self.sel is not None and self.has_sel() and self.sel.y() < self.view.height() // 2 else 0

    def pad(self, pad: tuple) -> None:
        """Si la página estaba encajada, se vuelve a encajar; si la has movido o ampliado, se queda donde está."""
        c = self.view.canvas
        if pad == c.mc_pad:
            return
        same = self._fit is None or self._fit == (c.scale, c.off.x(), c.off.y())
        c.mc_pad = pad
        if same and c.doc:
            c.fit()

    def empty_frames(self) -> int:
        doc = self.view.doc
        return sum(1 for p in doc["pages"] for e in p["elements"] if e.get("type") == "image" and not e.get("asset") and not e.get("path")) if doc else 0

    def sync(self) -> None:
        if self.ready:
            v = self.view
            self.chosen.title.setText(v.fl_r_title.text())
            sel = bool(v.doc and v.canvas.sel)
            for w in self.with_sel:
                w.setVisible(sel)
            if self.at == "check" and self.issues.count() == 0:
                self.list_issues()
        super().sync()
        if self.ready and not self.solo and self.fc.on:
            self.fill_btn.set_key(self.env, self.fc.shade(self.env))
            self.fill_btn.set_on(True)

    def paint(self, tone: str) -> None:
        v = self.view
        v.fl_tone = tone
        hit = {"touch": 44, "pen": 36}.get(self.fc.mode, 34) - 2
        more = f"""
QWidget#mcPanel QWidget#mcProps {{ background: transparent; }}
QWidget#mcPanel QLabel#blockTitle, QWidget#mcPanel QLabel#flLbl {{ {T.ui_css(T.UI_TITLE)} font-size: 13px; font-weight: 600; color: {T.TEXT_SOFT}; letter-spacing: 0; padding-top: 4px; }}
QWidget#mcPanel QPushButton {{ min-height: {hit}px; height: {hit}px; padding: 0 5px; font-size: 13px; }}
QWidget#mcPanel QPushButton#mcSmall {{ font-size: 14px; }}
QWidget#mcPanel QPushButton#flTile {{ background: {T.SURFACE_2}; }}
QWidget#mcPanel QPushButton#flTile:checked, QWidget#mcPanel QPushButton#flTab:checked {{ border-color: {tone}; background: {T.SURFACE_4}; }}
QWidget#mcPanel QPushButton#flTab {{ background: transparent; border-color: transparent; }}
QWidget#mcPanel QPushButton#primary, QWidget#mcPanel QPushButton#flActOn {{ background: {tone}; border-color: {tone}; color: {B.INK}; font-weight: 600; }}
QWidget#mcPanel QPushButton#primary:disabled {{ background: {T.SURFACE_3}; border-color: {T.SURFACE_3}; color: {T.MUTED}; }}
QWidget#mcPanel QListWidget, QWidget#mcPanel QTreeWidget {{ background: {T.SURFACE_2}; border: 0; border-radius: 9px; }}
QWidget#mcPanel QListWidget::item {{ color: {T.TEXT}; }}
QWidget#mcPanel QListWidget::item:selected {{ background: {T.SURFACE_4}; border: 1px solid {tone}; border-radius: 6px; }}
"""
        for g in (self.panel, self.chosen):
            g.setStyleSheet(FT.css(tone, self.fc.mode) + more)
        self.fill_text.setStyleSheet(f"{T.ui_css(T.UI_TEXT)} font-size: 14px; color: {T.TEXT_STRONG};")
        v.canvas.update()

    # ------------------------------------------------------------ menús
    def _pop(self, m: QMenu, b) -> None:
        self._menu = m if b is self.bt["more"] else None
        b.set_on(True)
        up = m.sizeHint()
        m.exec(b.mapToGlobal(QPoint(b.width() + 8, 0) if self.pen_side() == "left" else QPoint(-up.width() - 8, 0) if self.pen_side()
                             else QPoint(0, -up.height() - 12)))
        self._menu = None
        self.soon.start()

    def _tool(self, key: str) -> None:
        FLL.use_tool(self.view, key)
        self.sync()

    def select_menu(self, b) -> None:
        m = QMenu(b)
        for k, text in (("select", "Elegir"), ("hand", "Mover la vista")):
            a = m.addAction(tr(text), lambda k=k: self._tool(k))
            a.setCheckable(True)
            a.setChecked(self.view.fl_tool == k)
        self._pop(m, b)

    def present_menu(self, b) -> None:
        m = QMenu(b)
        m.addAction(tr("Desde el principio  (F5)"), lambda: self.view.present())
        m.addAction(tr("Desde esta página  (Mayús+F5)"), lambda: self.view.present(True))
        self._pop(m, b)

    def more_menu(self, b) -> None:
        m = QMenu(b)
        self.fill_more(m)
        self._pop(m, b)

    def fill_more(self, m: QMenu) -> None:
        """Lo que no está en la barra ni en los paneles. El menú Foto de la P sigue teniéndolo todo."""
        from actions import bind as AB
        v = self.view
        sel = bool(v.canvas.sel)

        def add(text, fn, on=True, checked=None, page=False):
            """`page`: se hace sobre el documento; sin ninguno abierto se dice qué falta."""
            name = tr(text)
            a = m.addAction(name, fn if v.doc or not page else lambda: v.no_doc(name))
            a.setEnabled(bool(on))
            if checked is not None:
                a.setCheckable(True)
                a.setChecked(bool(checked))
        words = {t[0]: t[1] for t in self.specs if t}
        for k in [t[0] for t in self.specs if t and t[0] in self.hidden]:
            add(words[k], lambda k=k: self.press(k), checked=self.is_on(k))
        if self.hidden:
            m.addSeparator()
        add("Mover la vista", lambda: self._tool("select" if v.fl_tool == "hand" else "hand"), checked=v.fl_tool == "hand")
        add("Panel de lo elegido", lambda: self.show_chosen(not self.chosen.isVisible()), checked=self.chosen.isVisible())
        add("Referencias", lambda: self.press("refs"), checked=self.at == "refs")
        m.addSeparator()
        add("Duplicar lo elegido  (Ctrl+D)", lambda: AB.run("flow.edit.duplicate"), sel)
        add("Borrar lo elegido  (Supr)", lambda: AB.run("flow.edit.delete"), sel)
        add("Convertir la foto en vector…", lambda: AB.run("flow.add.vectorize"), FLL._selected_photo(v))
        m.addSeparator()
        add("Márgenes y columnas…", v.layout_dialog, page=True)
        add("Otras distribuciones para esta página…", lambda: AB.run("flow.design.suggest"), page=True)
        add("Maquetar con fotos…", v.auto_layout, page=True)
        add("Rellenar con las fotos de la sesión…", lambda: FLL.fill_album(v), page=True)
        add("Abrir esta página en Graphics", v.send_to_graphics, page=True)
        m.addSeparator()
        add("Cambiar el nombre del documento…", lambda: FLL.rename(v), page=True)
        add("Versiones del documento…", v.versions_menu, page=True)
        add("Exportar EPUB…", lambda: AB.run("flow.file.epub"), page=True)
        add("Documentos de Flow", v.go_home)

    # ------------------------------------------------------------ zoom y casillas (en «Vista»)
    def zoom(self, what: str) -> None:
        c = self.view.canvas
        if what == "fit":
            c.fit()
        else:
            l, t, r, b = c.mc_pad
            mid = QPoint(l + (c.width() - l - r) // 2, t + (c.height() - t - b) // 2)
            f = 1 / c.scale if what == "100" else 1.25 if what == "+" else 0.8
            c.off = type(c.off)(mid) - (type(c.off)(mid) - c.off) * f
            c.scale *= f
            c.update()
        self.sync()

    def view_marks(self) -> list:
        """Las casillas de «Vista»: los mismos botones de la barra de siempre."""
        v = self.view
        return [v.c_spreads, v.c_grid, v.c_snap, v.c_preview]

    def eventFilter(self, obj, e):
        t = e.type()
        if obj is self.view.home:
            if t == QEvent.Resize and self.ready:
                self._home_fit()
        elif t == QEvent.MouseButtonPress and e.button() == Qt.LeftButton and self.at != "refs":
            self.touch()
        elif t == QEvent.Resize:
            self.soon.start()
            c = self.view.canvas
            if self._fit is None or self._fit == (c.scale, c.off.x(), c.off.y()):
                QTimer.singleShot(0, self, lambda: c.doc and c.fit())
        return False

    def picked(self) -> None:
        """Ha cambiado lo elegido o el documento (`flow_layout.refresh`)."""
        now = list(self.view.canvas.sel) if self.view.doc else []
        if now and now != self._sel:                         # otra cosa elegida: vuelve su panel, si no lo has cerrado tú
            self.last = "chosen"
        elif self._sel and not now:
            self.last = "task"
        self._sel = now
        c = self.view.canvas
        shape = c.spread_size() if c.doc else None
        if shape != self._shape_was and self._shape_was is not None and self._fit == (c.scale, c.off.x(), c.off.y()):
            QTimer.singleShot(0, self, lambda: c.doc and c.fit())       # otra página, de otro tamaño: encajada también
        self._shape_was = shape
        self.soon.start()


@T.picture
def _dot(color: str) -> QIcon:
    pm = QPixmap(20, 20)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(1, 1, 8, 8)
    p.end()
    return QIcon(pm)


def _page_mm(PR, doc, page) -> tuple[float, float]:
    import flow_model as FM
    w, h = FM.page_size(doc, doc["pages"][min(page, len(doc["pages"]) - 1)])
    return PR.px_to_mm(doc, w), PR.px_to_mm(doc, h)
