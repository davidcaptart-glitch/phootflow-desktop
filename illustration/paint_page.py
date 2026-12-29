"""Pantalla «Pintar» de ILLUSTRATION STUDIO (Qt): los pinceles por lo que vas a hacer y, al lado, la VectorView del Shell.

No hay otro editor: capas, deshacer, mezcla y todo lo demás son los de VECTOR. Elegir un pincel lleva también a su capa."""
from __future__ import annotations

import math
import tempfile


import numpy as np
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import QColorDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QScrollArea, QSlider, QVBoxLayout, QWidget

import vector_model as VM
import workspaces.view_kit as VK
from illustration import scene as SC
from illustration.ink import INK
from illustration.parts import WS, PicCard

# (para qué, capa a la que lleva o "", [(pincel, nombre corto)])
USES = (("Boceto", "Boceto", (("pf.pencil", "Lápiz"), ("pf.graphite", "Grafito"))),
        ("Pasar a tinta", "Tinta", (("pf.ink", "Tinta"), ("pf.ink_speed", "Tinta rápida"))),
        ("Dar color", "Color", (("pf.marker", "Rotulador"), ("pf.watercolor", "Acuarela"), ("pf.oil", "Óleo"),
                                ("pf.colored_pencil", "Lápiz de color"))),
        ("Sombras y luz", "Sombras", (("pf.airbrush", "Aerógrafo"), ("pf.smudge", "Difuminar"))),
        ("Textura", "", (("pf.charcoal", "Carboncillo"), ("pf.dry_brush", "Pincel seco"), ("pf.splatter", "Salpicadura"))),
        ("Borrar", "", (("pf.eraser", "Borrador"), ("pf.eraser_soft", "Suave"))))
SAMPLE = {"pf.colored_pencil": "#C2412E", "pf.oil": "#B7472A", "pf.watercolor": "#2F7BE0", "pf.airbrush": "#7A55C7", "pf.marker": "#E0567E"}
SIZE = {"pf.ink": 12, "pf.ink_speed": 14, "pf.pencil": 8, "pf.graphite": 14, "pf.colored_pencil": 14, "pf.airbrush": 160}
STEADY = 5
_cache: dict = {}
_lib = None


def library():
    """Los pinceles incluidos, para las muestras (sin tocar los recientes de nadie)."""
    global _lib
    if _lib is None:
        from draw.library import Library
        _lib = Library(tempfile.gettempdir())
    return _lib


def sample(bid: str, w: int, h: int, dpr: float = 1.0) -> QPixmap:
    """Un trazo de verdad del pincel, sobre papel."""
    key = (bid, w, h, dpr)
    if key in _cache:
        return _cache[key]
    from draw.input import Sample
    from draw.paint import make_stroke
    from draw.raster import TileSurface
    W, H = max(8, round(w * dpr)), max(8, round(h * dpr))
    s, lib = TileSurface(), library()

    def stroke(b, pts, color, size, press=lambda t: .12 + .88 * math.sin(math.pi * min(1, t * 1.05)) ** .8, **more):
        d = dict(lib.get(b), size=size, **more)
        P = np.array(pts, float)
        L = np.r_[0, np.cumsum(np.hypot(*np.diff(P, axis=0).T))]
        q = np.linspace(0, L[-1], max(6, int(L[-1] / 2)))
        x, y = np.interp(q, L, P[:, 0]), np.interp(q, L, P[:, 1])
        st = make_stroke(s, d, color)
        st.add([Sample(float(a), float(c), float(press(i / len(q))), t=i * .004) for i, (a, c) in enumerate(zip(x, y))])
        st.end()
    t = np.linspace(0, 1, 60)
    wave = np.c_[W * (.08 + .84 * t), H / 2 + H * .18 * np.sin(t * 6.6)]
    erases = "eraser" in bid
    if erases or bid == "pf.smudge":                               # se ve sobre algo ya pintado
        for i in range(9):
            x = W * (.06 + i * .11)
            stroke("pf.marker", [(x, H * .1), (x, H * .9)], ("#2F7BE0", "#F08A3C", "#E0567E")[i % 3], H * .42, lambda _t: .8, opacity=1)
        for y in ((.5,) if erases else (.3, .5, .7)):
            stroke(bid, wave if erases else [(W * .04, H * y), (W * .96, H * y)], "#000000", H * .34, lambda _t: .9)
    else:
        stroke(bid, wave, SAMPLE.get(bid, "#20243A"), H * (.5 if bid == "pf.airbrush" else .10 if "ink" in bid or "pencil" in bid else .38))
    a = s.read_straight(0, 0, W, H).copy()
    im = QImage(a.data, W, H, W * 4, QImage.Format_RGBA8888).copy()
    pm = QPixmap(W, H)
    pm.fill(QColor(SC.PAPER))
    from PySide6.QtGui import QPainter
    p = QPainter(pm)
    p.drawImage(0, 0, im)
    p.end()
    pm.setDevicePixelRatio(dpr)
    _cache[key] = pm
    return pm


class PaintPage(QWidget):
    """`owner` = la ventana del espacio (host, doc, `drawing_ready`, `after_paint`)."""
    next_step = Signal()

    def __init__(self, owner):
        super().__init__()
        self.owner, self.brush_id, self._mine = owner, "", False
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        side = QWidget()
        v = QVBoxLayout(side)
        v.setContentsMargins(12, 10, 10, 10)
        v.setSpacing(5)
        t = QLabel("¿Qué vas a hacer?")
        t.setObjectName("h1")
        v.addWidget(t)
        self.cards: dict[str, PicCard] = {}
        for title, _layer, brushes in USES:
            lab = QLabel(title.upper())
            lab.setObjectName("cardTitle")
            v.addWidget(lab)
            g = QGridLayout()
            g.setSpacing(6)
            g.setColumnStretch(0, 1)
            g.setColumnStretch(1, 1)
            for i, (bid, name) in enumerate(brushes):
                c = PicCard(name, lambda w, hh, r, b=bid: sample(b, w, hh, r), size=(86, 46))
                c.clicked.connect(lambda _=False, b=bid: self.use(b))
                self.cards[bid] = c
                g.addWidget(c, i // 2, i % 2)
            v.addLayout(g)
        v.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFixedWidth(204)
        scroll.setWidget(side)
        self.side = scroll
        h.addWidget(scroll)
        self.band = VK.BorrowBand(WS, "Volver")
        self.band.b_back.hide()                                    # se sale por los pasos de la izquierda
        self.band.title.setMaximumWidth(210)                       # un nombre largo no ensancha la ventana
        self.size = QSlider(Qt.Horizontal)
        self.size.setRange(1, 300)
        self.size.setFixedWidth(76)
        self.size.setAccessibleName("Grosor")
        self.size.valueChanged.connect(self._size)
        self.size_lab = QLabel()
        self.size_lab.setObjectName("muted")
        self.b_color = VK.button("  Color", "ghost", None, "Color del pincel")
        self.b_color.clicked.connect(self.pick_color)
        self.b_sym = self._chip("Simetría", "Lo que dibujes a un lado sale también al otro, en esta capa", self._symmetry)
        self.b_steady = self._chip("Pulso firme", "La línea sale más tranquila: sigue al lápiz un poco por detrás", self._steady)
        self.b_turn = VK.button("Girar hoja", "ghost", None, "15° cada vez. Clic derecho: recta otra vez")
        self.b_turn.clicked.connect(lambda: self.view and self.view.canvas.rotate_view(15))
        self.b_turn.setContextMenuPolicy(Qt.CustomContextMenu)
        self.b_turn.customContextMenuRequested.connect(lambda _p: self.view and self.view.canvas.set_rotation(0))
        self.b_more = self._chip("Herramientas", "La barra y las herramientas de Vector: formas, nodos, texto…", self._tools)
        self.b_layers = self._chip("Capas", "Las capas del dibujo: verlas, ocultarlas, ordenarlas y su opacidad", self._see_layers)
        self.b_next = VK.button("Hoja ›", "primary", None, "Siguiente paso: la hoja del personaje")
        self.b_next.clicked.connect(self.next_step.emit)
        for w in (self.size_lab, self.size, self.b_color, self.b_sym, self.b_steady, self.b_turn, self.b_layers, self.b_more, self.b_next):
            self.band.option(w)
        self.empty = VK.note("Abre o empieza un personaje para dibujar.", "empty")
        self.empty.setAlignment(Qt.AlignCenter)
        self.band.slot.addWidget(self.empty, 1)
        h.addWidget(self.band, 1)
        self._poll = QTimer(self, interval=250, timeout=self._look)
        self._enable()

    def _chip(self, text: str, tip: str, fn):
        b = VK.button(text, "ghost", None, tip)
        b.setObjectName("chip")
        b.setCheckable(True)
        b.clicked.connect(fn)
        return b

    @property
    def view(self):
        return self.band.view

    @property
    def deck(self):
        """Los mandos de Vector en el marco nuevo, o None sin él."""
        return getattr(self.view, "mc", None)

    def lends(self) -> bool:
        """Mandan las herramientas de Vector: los pasos de Ilustración se apartan hasta volver a los pinceles."""
        return self.view is not None and self.b_more.isChecked()

    def _enable(self) -> None:
        on = self.view is not None
        for w in (*self.cards.values(), self.size, self.b_color, self.b_sym, self.b_steady, self.b_turn, self.b_layers, self.b_more, self.b_next):
            w.setEnabled(on)
        self.empty.setVisible(not on)

    # ---------------------------------------------------------------- prestada
    def attach(self, view, path: str) -> bool:
        """La VectorView, ya prestada, con el dibujo abierto. False si no se puede abrir."""
        if not view.open_path(path):
            return False
        self.empty.hide()
        for w in self._parts(view):                                # antes de ponerla: enseñarla entera ensancharía la ventana
            w.hide()
        view.vx_quiet = True
        self.band.attach(view)
        view.canvas.set_selection([])
        view._color_from_panel("fill", INK, "")
        self._enable()
        self._layers(True)
        self.use(self.brush_id or "pf.ink")
        self._tools()
        self._poll.start()
        QTimer.singleShot(30, self._fit)                          # con la columna ya en su sitio
        return True

    def _fit(self) -> None:
        v = self.view
        if v is not None:
            v.canvas.fit_artboard(0)
            if self.deck is None and v.canvas.width() > 700:                             # a la izquierda del panel de capas
                v.canvas.pan[0] -= 140
                v.canvas.update()

    def _parts(self, view=None) -> list:
        """Lo de Vector que aquí sobra mientras solo se pinta (la distribución de `vector_layout`)."""
        v = view or self.view
        got = [getattr(v, n, None) for n in ("vx_palette", "vx_vcard", "vx_pill")] + [v.findChild(QFrame, "vxCtx")]
        return [w for w in got if w is not None]

    def _tools(self) -> None:
        if self.view is None:
            return
        on = self.b_more.isChecked()
        self.side.setVisible(not on)                               # las dos cosas a la vez no caben en un portátil
        self.b_more.setText("‹ Pinceles" if on else "Herramientas")
        self.b_more.setToolTip("Volver a los pinceles y a los pasos de Ilustración" if on else "La barra y las herramientas de Vector: formas, nodos, texto…")
        if self.deck is not None:
            if self.view.vx_quiet == on:
                self.view.vx_quiet = not on
                self.deck.sync()
                if (own := getattr(self.owner, "mc", None)) is not None:
                    own.sync()
            return
        for w in self._parts():
            if w.isHidden() == on:
                w.setVisible(on)
        if on:
            import vector_layout as VLA
            VLA.refresh(self.view)

    def _layers(self, on: bool) -> None:
        """El panel Capas de Vector, abierto mientras se pinta (sin tocar cómo lo tiene cada uno en Vector)."""
        d = self.deck
        if d is not None:
            s, key = d.fc.shell.s, d._key("open")
            if on:
                self._was_open = (d.at, s.value(key, "layers"))
                d.open("layers")
            else:
                if not isinstance(self._was_open, tuple):          # el marco se puso con la pintura ya abierta
                    return
                at, kept = self._was_open
                d.open(at) if at else d.close()
                s.setValue(key, kept)
            return
        f = getattr(self.view, "vx_fold", None)
        if f is None:
            return
        if on:
            self._was_open = f.is_open()
            f.set_open(True)
            f.touch = lambda: None                                 # pintar no lo pliega
        else:
            f.__dict__.pop("touch", None)
            f.set_open(self._was_open)

    def _see_layers(self) -> None:
        d, f = self.deck, getattr(self.view, "vx_fold", None)
        if d is not None:
            d.open("layers") if self.b_layers.isChecked() else d.close()
        elif f is not None:
            f.set_open(self.b_layers.isChecked())

    def _layers_seen(self) -> bool:
        d, f = self.deck, getattr(self.view, "vx_fold", None)
        return d.at == "layers" if d is not None else f is not None and f.is_open()

    def detach(self) -> None:
        self._poll.stop()
        view = self.view
        if view is not None:
            self._layers(False)
            view.vx_quiet = False
            parts = self._parts()
            self.band.detach()                                     # fuera antes de enseñarlo todo: si no, ensancha la ventana
            self.band.layout().activate()
            self.layout().invalidate()
            for w in parts:
                w.show()
            if hasattr(view, "vx_card"):
                import vector_layout as VLA
                VLA.refresh(view)
        self.side.show()
        self.b_more.setChecked(False)
        self.b_more.setText("Herramientas")
        self._enable()

    # ---------------------------------------------------------------- pincel y capa
    def use(self, bid: str) -> None:
        """Elige el pincel y pasa a su capa."""
        v = self.view
        if v is None:
            return
        first = bid not in v.canvas.raster.brushes
        layer = next((la for _t, la, bs in USES if any(b == bid for b, _n in bs)), "")
        if layer and bid != "pf.smudge":                           # se difumina lo de la capa en la que estás, no otra vacía
            lay = next((n for n in VM.layers(v.doc) if n["name"] == layer and n.get("visible", True) and not n.get("locked")), None)
            if lay is not None and v.canvas.active_layer != lay["id"]:
                v.canvas.active_layer = lay["id"]
                v._rebuild_tree()
        v.canvas.set_tool("paint")
        rt = v.canvas.raster
        rt.set_brush(bid)
        if first and bid in SIZE:
            rt.set_size(SIZE[bid])
        rt.brush["stab"] = STEADY if self.b_steady.isChecked() else 0
        self.brush_id = bid
        v.canvas.setFocus()
        self._look()

    def _look(self) -> None:
        """Lo que se ve en la banda es lo que hay de verdad en el lienzo (se puede cambiar también desde allí)."""
        v = self.view
        if v is None or v.doc is None:
            return
        c = v.canvas
        if not self.b_more.isChecked():
            self._tools()
        on = c.tool == "paint"
        bid = c.raster._bid if on else ""
        for k, card in self.cards.items():
            if card.isChecked() != (k == bid):
                card.setChecked(k == bid)
        lay = VM.find(v.doc, c.active_layer)[0] if c.active_layer else None
        self.band.set_text(f"Pintando en «{lay['name']}»" if on and lay else tool_name(c.tool))
        n = round(c.raster.brush["size"])
        self.size.blockSignals(True)
        self.size.setValue(n)
        self.size.blockSignals(False)
        self.size_lab.setText(f"Grosor {n}")
        if self.b_layers.isChecked() != self._layers_seen():
            self.b_layers.setChecked(not self.b_layers.isChecked())
        self.b_sym.setChecked(bool(lay and (lay.get("symmetry") or {}).get("mode")))
        q = QColor(c.brush_color() if isinstance(c.brush_color(), str) else c.raster.color)
        if getattr(self, "_shown", None) != q.name():
            self._shown = q.name()
            pm = QPixmap(16, 16)
            pm.fill(q)
            self.b_color.setIcon(pm)

    def _size(self, n: int) -> None:
        if self.view:
            self.view.canvas.raster.set_size(n)
            self.size_lab.setText(f"Grosor {n}")

    def pick_color(self) -> None:
        if self.view:
            q = QColorDialog.getColor(QColor(self._shown), self, "Color del pincel")
            if q.isValid():
                self.set_color(q.name())

    def set_color(self, color: str) -> None:
        self.view.canvas.set_selection([])                         # el color es para pintar, no para lo que hubiera elegido
        self.view._color_from_panel("fill", color.upper(), "")
        self._look()

    def _symmetry(self) -> None:
        import vector_symmetry_ui as VSU
        if self.view:
            self.view.canvas.set_selection([])
            VSU.set_mode(self.view, "v" if self.b_sym.isChecked() else None)
            self._look()

    def _steady(self) -> None:
        if self.view:
            self.view.canvas.raster.brush["stab"] = STEADY if self.b_steady.isChecked() else 0


def tool_name(tool: str) -> str:
    import vector_canvas as VC
    return VC.TOOLS.get(tool, (tool, ""))[0]
