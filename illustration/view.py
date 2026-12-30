"""ILLUSTRATION STUDIO: la ventana del espacio (Qt; láminas aprobadas Ilustracion, D-357, e Ilustracion2, D-374).

Empezar → Medidas → Posturas → Cara y manos → Colores → (Modelo 3D: `model_page`) → Pintar → Hoja. La lógica está en `anatomy`, `scene`, `sheet`, `model` y
`store`; el lienzo de Pintar es la VectorView del Shell (`paint_page`). Lo pintado a mano no se mueve con la postura, y se dice."""
from __future__ import annotations

import copy
import os
import time

from PySide6.QtCore import QEvent, QRectF, QSettings, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (QButtonGroup, QColorDialog, QFileDialog, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
                               QMenu, QMessageBox, QPushButton, QScrollArea, QSizePolicy, QToolButton, QVBoxLayout, QWidget)

import brand_icons as BI
import flow_history as FH
import icons as I
import theme as T
import ui as UI
import workspaces.view_kit as VK
from body3d import source
from illustration import anatomy as AN
from illustration import face as F
from illustration import figure as FG
from illustration import guide as GD
from illustration import hands as M
from illustration import model as IM
from illustration import scene as SC
from illustration import store as ST
from illustration import tracing as TR
from illustration.ink import at, group
from illustration.paint_page import PaintPage
from illustration.parts import WS, Bar, FacePanel, Option, PicCard, Pieces, Stage, Swatch, backdrop, figure_picture, guide_picture, picture
from textos import claro

APP, TITLE = "PhootFlow", "ILUSTRACIÓN"
SOON = "Próximamente"
GROUPS = ("Personas", "Oficios", "Deporte", "Fantasía", "Animales", "Los míos")
JOINT = {"W": ("Muñeca", "Gira sobre el codo sin cambiar el largo del brazo.", "Arrastra la muñeca: el antebrazo gira"),
         "E": ("Codo", "Gira sobre el hombro y se lleva el antebrazo.", "Arrastra el codo: el brazo entero gira"),
         "S": ("Hombro", "Inclina el tronco. Para hombros más anchos, ve a «Medidas».", "Arrastra el hombro: se inclina el tronco"),
         "K": ("Rodilla", "Gira sobre la cadera y se lleva la pierna.", "Arrastra la rodilla: la pierna entera gira"),
         "A": ("Tobillo", "Gira sobre la rodilla sin cambiar el largo de la pierna.", "Arrastra el tobillo: la pierna gira"),
         "H": ("Cadera", "Inclina el tronco. Para más cadera, ve a «Medidas».", "Arrastra la cadera: se inclina el tronco"),
         "n": ("Cuello", "Inclina el tronco sobre la cadera.", "Arrastra el cuello: se inclina el tronco"),
         "C": ("Cabeza", "Se inclina sobre el cuello.", "Arrastra la cabeza: se inclina")}
OUT = (("png", "Imagen sin fondo (PNG)", "lista para poner encima de otra cosa", "image"),
       ("pdf", "Hoja del personaje (PDF)", "para enseñarla o imprimirla", "layers"),
       ("svg", "Líneas (SVG)", "solo lo que son líneas y formas; lo pintado va como imagen", "pen"))


def _lab(text: str = "", kind: str = "", wrap: bool = True) -> QLabel:
    w = QLabel(text)
    if kind:
        w.setObjectName(kind)
    w.setWordWrap(wrap)
    return w


def _head(text: str) -> QLabel:
    return _lab(text.upper(), "cardTitle", False)


def _chip(text: str, tip: str = "", on: bool = False, fn=None) -> QPushButton:
    b = VK.button(text, "ghost", None, tip)
    b.setObjectName("chip")
    b.setCheckable(True)
    b.setChecked(on)
    if fn:
        b.clicked.connect(lambda: fn())
    return b


def _column(width: int) -> tuple[QWidget, QVBoxLayout]:
    """Una columna de los lados: lo que no quepa se desplaza."""
    s = QScrollArea()
    s.setWidgetResizable(True)
    s.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    s.setFixedWidth(width)
    w = QWidget()
    v = QVBoxLayout(w)
    v.setContentsMargins(12, 12, 12, 12)
    v.setSpacing(8)
    s.setWidget(w)
    s.setProperty("assistantAvoid", True)                          # la mascota se aparta: no tapa lo que se lee aquí
    return s, v


class _Three(QWidget):
    """Izquierda, centro con sus botones arriba y derecha con la acción principal abajo."""

    def __init__(self, left: int = 240, right: int = 232):
        super().__init__()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.left_w, self.left = _column(left)
        h.addWidget(self.left_w)
        mid = QVBoxLayout()
        mid.setContentsMargins(6, 10, 6, 10)
        mid.setSpacing(8)
        self.bar = QHBoxLayout()
        self.bar.setSpacing(6)
        mid.addLayout(self.bar)
        self.mid = QVBoxLayout()
        self.mid.setSpacing(6)
        mid.addLayout(self.mid, 1)
        h.addLayout(mid, 1)
        side = QVBoxLayout()
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(0)
        w, self.right = _column(right)
        side.addWidget(w, 1)
        foot = QVBoxLayout()
        foot.setContentsMargins(12, 0, 12, 12)
        self.primary = VK.button("", "primary")
        self.primary.setMinimumHeight(34)
        foot.addWidget(self.primary)
        self.foot = foot
        side.addLayout(foot)
        h.addLayout(side)


class SheetView(QWidget):
    """La hoja, entera y a su proporción."""

    def __init__(self):
        super().__init__()
        self.pm: QPixmap | None = None
        self.setMinimumSize(320, 220)

    def paintEvent(self, _e) -> None:
        if self.pm is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        k = min(self.width() / self.pm.width(), self.height() / self.pm.height())
        w, h = self.pm.width() * k, self.pm.height() * k
        p.drawPixmap(QRectF((self.width() - w) / 2, 0, w, h), self.pm, QRectF(self.pm.rect()))
        p.end()


class IllustrationView(QWidget):
    def __init__(self, cfg_dir: str, host=None):
        super().__init__()
        self.cfg, self.host = cfg_dir, host
        self.qs = QSettings(APP, APP)
        self.doc: dict | None = None
        self.hist: FH.History | None = None
        self.draft: dict | None = None                             # el personaje que se mira antes de empezar
        self.chosen = ""
        self._loading = False
        self.kept = ""
        self.save_timer = QTimer(self, singleShot=True, interval=1200, timeout=self.save_now)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.frame = VK.WorkspaceFrame(WS)
        v.addWidget(self.frame)
        self._topbar()
        from illustration.model_page import ModelPage
        self.paint = PaintPage(self)
        self.p_model = ModelPage(self)
        self.p_model.done.connect(lambda: self.frame.go("paint"))
        self.paint.next_step.connect(lambda: self.frame.go("sheet"))
        for key, title, icon, w in (("panel", "Personajes", "person", self._start_page()), ("measures", "Medidas", "sliders", self._body_page()),
                                    ("poses", "Posturas", "dance", self._pose_page()), ("face", "Cara y manos", "eyes", self._face_page()),
                                    ("colors", "Colores", "palette", self._color_page()),
                                    ("model", "Modelo 3D", "part3d", self.p_model),
                                    ("paint", "Pintar", "pencil", self.paint), ("sheet", "Hoja del personaje", "layers", self._sheet_page())):
            self.frame.add_page(key, title, icon, w)
            self.frame.nav.item(self.frame.nav.count() - 1).setToolTip(title)
        self.frame.add_planned()
        self.frame.pageChanged.connect(self._page_changed)
        for seq, fn in ((QKeySequence.Undo, self.undo), (QKeySequence.Redo, self.redo), (QKeySequence("Ctrl+Shift+Z"), self.redo),
                        (QKeySequence.Save, self.save_version)):
            QShortcut(seq, self, fn, context=Qt.WidgetWithChildrenShortcut)
        self._set_doc(None)
        self._open_last()

    # ---------------------------------------------------------------- arriba
    def _topbar(self) -> None:
        fr = self.frame
        b = VK.button("Mis personajes", "ghost", "open")
        self.menu = QMenu(b)
        self.menu.aboutToShow.connect(self._fill_menu)
        b.setMenu(self.menu)
        fr.header_left(b)
        self.name = QLineEdit()
        self.name.setObjectName("wsTitle")
        self.name.setFixedWidth(230)
        self.name.setAccessibleName("Nombre del personaje")
        self.name.editingFinished.connect(self._rename)
        fr.header_left(self.name)
        self.saved = _lab("", "faint", False)
        fr.header_left(self.saved)
        self.b_undo = UI.icon_button("undo", "Deshacer (Ctrl+Z)")
        self.b_undo.clicked.connect(self.undo)
        self.b_redo = UI.icon_button("redo", "Rehacer (Ctrl+Mayús+Z)")
        self.b_redo.clicked.connect(self.redo)
        fr.header_right(self.b_undo)
        fr.header_right(self.b_redo)

    def _fill_menu(self) -> None:
        m = self.menu
        m.clear()
        m.addAction(I.icon("plus", 16), "Empezar otro", lambda: self.frame.go("panel"))
        m.addAction(I.icon("open", 16), "Abrir un archivo…", self.open_file)
        rows, bad = ST.list_projects(self.cfg)[:12], ST.STORE.damaged(self.cfg)
        if rows or bad:
            m.addSeparator()
        for x in bad:
            m.addAction(f"⚠ {x['name'] or 'Personaje sin nombre'}  ·  dañado", lambda pid=x["id"]: self.open_project(pid))
        for r in rows:
            a = m.addAction(r["name"] + (f"  ·  {r['character']}" if r.get("character") not in (None, r["name"]) else ""),
                            lambda pid=r["id"]: self.open_project(pid))
            a.setCheckable(True)
            a.setChecked(bool(self.doc and r["id"] == self.doc["id"]))
        m.addSeparator()
        mine = [m.addAction("Guardar en «Los míos»…", self.save_mine), m.addAction("Hacer una copia", self.duplicate),
                m.addAction(I.icon("save", 16), "Guardar versión con nombre…  (Ctrl+S)", self.save_version),
                m.addAction(I.icon("refresh", 16), "Volver a una versión…", self.open_versions),
                m.addAction(I.icon("trash", 16), "Eliminar (a la papelera)", self.delete)]
        for a in mine:
            a.setEnabled(self.doc is not None)
        m.addAction("Recuperar uno eliminado…", self.restore)

    # ---------------------------------------------------------------- 1 · Empezar
    def _start_page(self) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        v = QVBoxLayout()
        v.setContentsMargins(18, 14, 8, 8)
        v.setSpacing(8)
        r = QHBoxLayout()
        r.addWidget(_lab("Elige con qué empiezas", "h1", False))
        r.addWidget(_lab("Todo se puede cambiar", "muted", False))
        r.addStretch(1)
        r.addWidget(_lab("Estilo", "muted", False))
        self.style_chips = {}
        gs = QButtonGroup(w)
        for k, (n, ready) in FG.STYLES.items():
            c = self.style_chips[k] = _chip(n if ready else f"{n} · {SOON}", "" if ready else "Se está dibujando", k == FG.DEFAULT_STYLE, self._fill_grid)
            c.setEnabled(ready)
            gs.addButton(c)
            r.addWidget(c)
        v.addLayout(r)
        r = QHBoxLayout()
        r.setSpacing(6)
        g = QButtonGroup(w)
        self.filters = {}
        for n in ("Todos",) + GROUPS:
            c = self.filters[n] = _chip(n, on=n == "Todos", fn=self._fill_grid)
            g.addButton(c)
            r.addWidget(c)
        r.addStretch(1)
        v.addLayout(r)
        s = self.grid_area = QScrollArea()
        s.setWidgetResizable(True)
        s.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        s.viewport().installEventFilter(self)
        box = QWidget()
        self.grid = QGridLayout(box)
        self.grid.setContentsMargins(0, 0, 8, 0)
        self.grid.setSpacing(10)
        for i in range(5):
            self.grid.setColumnStretch(i, 1)
        s.setWidget(box)
        v.addWidget(s, 1)
        h.addLayout(v, 1)
        side = QVBoxLayout()
        side.setSpacing(0)
        c, d = _column(270)
        side.addWidget(c, 1)
        self.d_pic = PicCard("", size=(240, 176))
        self.d_pic.setEnabled(False)
        self.d_pic.setAccessibleName("Cómo queda")
        self.d_pic.setMinimumHeight(96)                            # en pantallas bajas cede sitio a los botones
        self.d_pic.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.d_pic.setMaximumHeight(176)
        self.d_name, self.d_text = _lab("", "h1"), _lab("", "muted")
        for x in (self.d_pic, self.d_name, self.d_text):
            d.addWidget(x)
        self.d_colors_t = _head("Sus colores")
        d.addWidget(self.d_colors_t)
        self.d_colors = UI.FlowLayout(spacing=4)                    # con el dedo los botones crecen: saltan de fila en vez de cortar la columna
        d.addLayout(self.d_colors)
        self.b_look = VK.button("Pelo, ropa y lo que lleva", "ghost", "sliders", "Se cambia por piezas")
        self.look_menu = QMenu(self.b_look)
        self.look_menu.aboutToShow.connect(self._fill_look)
        self.b_look.setMenu(self.look_menu)
        d.addWidget(self.b_look)
        self.d_back = QWidget()
        x = QVBoxLayout(self.d_back)
        x.setContentsMargins(0, 0, 0, 0)
        x.setSpacing(6)
        x.addWidget(_head("Fondo"))
        y = UI.FlowLayout(spacing=6)
        x.addLayout(y)
        self.back_chips, gb = {}, QButtonGroup(w)
        for k, n in (("puntos", "Puntos"), ("liso", "Liso"), ("nada", "Ninguno")):
            c = self.back_chips[k] = _chip(n, "Para dibujar encima. La imagen sale sin fondo, salvo que lo pidas al guardar", False, lambda k=k: self._backdrop(k))
            gb.addButton(c)
            y.addWidget(c)
        d.addWidget(self.d_back)
        self.d_with = _head("Empezar con")
        d.addWidget(self.d_with)
        self.c_whole = _chip("El dibujo entero", on=True)
        self.c_guide = _chip("Solo la guía, para calcar", "Se ve el muñeco y dibujas tú encima")
        self.c_model = _chip("Un modelo 3D, para calcar", "Un cuerpo con su postura y su luz, debajo de tu dibujo. Nunca sale en la imagen")
        gg = QButtonGroup(w)
        for x in (self.c_whole, self.c_guide, self.c_model):
            gg.addButton(x)
            x.clicked.connect(lambda: self._figure(self.c_whole.isChecked()))
            d.addWidget(x)
        d.addStretch(1)
        f = QVBoxLayout()
        f.setContentsMargins(12, 0, 12, 12)
        self.b_start = VK.button("Empezar", "primary")
        self.b_start.setMinimumHeight(34)
        self.b_start.clicked.connect(self.start)
        f.addWidget(self.b_start)
        side.addLayout(f)
        h.addLayout(side)
        return w

    def _fill_grid(self) -> None:
        VK.clear_layout(self.grid)
        self.tiles: dict[str, PicCard] = {}
        what = next(k for k, b in self.filters.items() if b.isChecked())
        rows = []
        if self.doc is not None and what == "Todos":
            rows.append(("doc", self.doc["name"], "En curso", self.doc["character"]))
        if what == "Todos":
            rows.append(("blank", "Hoja en blanco", "", None))
        rows += [(c["id"], c["name"], c["group"], c) for c in self._gallery() if what in ("Todos", c["group"])]
        if self.style() != getattr(self, "_style_was", self.style()) and self.chosen != "doc":
            self.draft, self.chosen = None, self.chosen if any(k == self.chosen for k, *_ in rows) else ""
        self._style_was = self.style()
        for i, (key, name, sub, c) in enumerate(rows):
            t = PicCard(name, (lambda w, h, r, c=c: figure_picture(c, w, h, r)) if c else None, sub, (120, 178),
                        "Dibujas desde cero")
            t.clicked.connect(lambda _=False, k=key: self.choose(k))
            t.mouseDoubleClickEvent = lambda _e, k=key: (self.choose(k), self.start())
            if c and c.get("own"):
                t.setContextMenuPolicy(Qt.CustomContextMenu)
                t.customContextMenuRequested.connect(lambda _p, k=key, n=name: self._drop_mine(k, n))
            self.tiles[key] = t
            self.grid.addWidget(t, i // 5, i % 5)
        if not rows:
            self.grid.addWidget(VK.note("Aún no has guardado ninguno. En «Mis personajes», «Guardar en “Los míos”…».", "empty"), 0, 0, 1, 5)
        self._tile_height()
        self.grid.setRowStretch(len(rows) // 5 + 1, 1)
        self.choose(self.chosen if self.chosen in self.tiles else next(iter(self.tiles), self.chosen))

    def _tile_height(self) -> None:
        """Las tarjetas, altas como anchas: en una pantalla grande no quedan aplastadas ni sobra media página."""
        h = max(178, min(290, round((self.grid_area.viewport().width() - 48) / 5 * .98)))
        for t in self.tiles.values():
            t.base.setHeight(h)
            t.updateGeometry()
        self.grid.parentWidget().setMinimumHeight((h + 10) * -(-len(self.tiles) // 5))      # al rehacerse, Qt no vuelve a medir la lista

    def eventFilter(self, o, e) -> bool:
        if e.type() == QEvent.Resize and o is self.grid_area.viewport() and hasattr(self, "tiles"):
            self._tile_height()
        return super().eventFilter(o, e)

    def style(self) -> str:
        """El estilo que se está mirando en la galería."""
        return next((k for k, b in self.style_chips.items() if b.isChecked()), FG.DEFAULT_STYLE)

    def _gallery(self) -> list[dict]:
        s = self.style()
        return AN.characters(s) + [c for c in ST.own_characters(self.cfg) if c["style"] == s]

    def _backdrop(self, kind: str) -> None:
        c = self._char()
        if c is None:
            return
        c = dict(c, back=dict(c["back"], kind=kind))
        if self.chosen == "doc":
            self._edit({"back": c["back"]}, "Cambiar el fondo")
            self._commit()
        else:
            self.draft = c
        self.tiles[self.chosen].refresh(lambda w, h, r: figure_picture(c, w, h, r))
        self._show_choice()

    def _restyle(self, style: str) -> None:
        """El mismo personaje, dibujado de otra manera."""
        c = AN.clean_character(dict(self._char(), style=style))
        if style == "comic" and c["back"]["kind"] == "nada":
            c["back"]["kind"] = "puntos"
        if self.chosen == "doc":
            self._edit({"style": style, "back": c["back"]}, f"Estilo {FG.STYLES[style][0]}")
            self._commit()
        else:
            self.draft = c
        self.tiles[self.chosen].refresh(lambda w, h, r: figure_picture(c, w, h, r))
        self._show_choice()

    def choose(self, key: str) -> None:
        if key not in getattr(self, "tiles", {}):
            return
        if key != self.chosen or (self.draft is None and key not in ("doc", "blank")):
            c = next((c for c in self._gallery() if c["id"] == key), None)
            self.draft = copy.deepcopy(c)
        self.chosen = key
        for k, t in self.tiles.items():
            t.setChecked(k == key)
        self._show_choice()

    def _char(self) -> dict | None:
        """El personaje que se ve a la derecha: el del proyecto o el que se está mirando."""
        return self.doc["character"] if self.chosen == "doc" and self.doc else self.draft

    def _show_choice(self) -> None:
        c, doc = self._char(), self.chosen == "doc"
        self.d_name.setText(self.doc["name"] if doc else c["name"] if c else "Hoja en blanco")
        comic = bool(c) and c["style"] == "comic"
        self.d_text.setText("Línea de tinta gruesa y dos tonos por color. Va por piezas: todo se cambia." if comic else "Viene por piezas: cambia el pelo, la ropa, los colores, la altura y la postura." if c else
                            "El papel y cuatro capas para dibujar: Boceto, Color, Sombras y Tinta.")
        self.d_pic.refresh((lambda w, h, r: figure_picture(c, w, h, r)) if c else (lambda w, h, r: picture([], w, h, (0, 0, 1, 1), r)))
        VK.clear_layout(self.d_colors)
        for k, n, col in FG.colors(c["look"], c["style"]) if c else ():
            b = QToolButton()
            b.setObjectName("iconBtn")
            pm = QPixmap(22, 22)
            pm.fill(QColor(col))
            b.setIcon(pm)
            b.setIconSize(pm.size())
            b.setFixedSize(30, 32)
            b.setToolTip(f"{n}: cambiar el color")
            b.setAccessibleName(n)
            b.clicked.connect(lambda _=False, k=k, n=n: self._color(k, n))
            self.d_colors.addWidget(b)
        for w in (self.d_colors_t, self.b_look, self.d_with, self.c_whole, self.c_guide, self.c_model):
            w.setVisible(c is not None)
        self.d_back.setVisible(comic)
        if comic:
            self.back_chips[c["back"]["kind"]].setChecked(True)
        if doc and c:
            (self.c_whole if self.doc["figure"] else self.c_model if self.doc["model"] else self.c_guide).setChecked(True)
        self.b_start.setText("Seguir" if doc else "Empezar")

    def _look(self, **new) -> None:
        c = self._char()
        if c is None:
            return
        c = AN.clean_character(dict(c, look=dict(c["look"], **new)))
        if self.chosen == "doc":
            self._edit({"look": c["look"]}, "Cambiar el aspecto")
            self._commit()
        else:
            self.draft = c
        self.tiles[self.chosen].refresh(lambda w, h, r: figure_picture(c, w, h, r))
        self._show_choice()

    def _color(self, key: str, name: str) -> None:
        q = QColorDialog.getColor(QColor(self._char()["look"][key]), self, name)
        if q.isValid():
            self._look(**{key: q.name()})

    def _fill_look(self) -> None:
        m, w = self.look_menu, self._char()["look"]
        m.clear()
        c = self._char()
        s = m.addMenu("Estilo de dibujo")
        for k, (n, ready) in FG.STYLES.items():
            a = s.addAction(n, lambda k=k: self._restyle(k))
            a.setCheckable(True)
            a.setChecked(c["style"] == k)
            a.setEnabled(ready)

        def one(menu, text, on, new):
            a = menu.addAction(text, lambda: self._look(**new))
            a.setCheckable(True)
            a.setChecked(on)
        if w["kind"] == "persona":
            s = m.addMenu("Pelo")
            for k, v in FG.HAIR.items():
                one(s, v[0], w["hair"] == k, {"hair": k})
        s = m.addMenu("De cintura para abajo")
        for k, n in FG.WEAR.items():
            one(s, n, w["wear"] == k, {"wear": k})
        if c["style"] == "comic":
            s = m.addMenu("De cintura para arriba")
            for k, n in FG.SHIRTS.items():
                one(s, n, w["shirt"] == k, {"shirt": k})
        one(m, "Manga larga", w["sleeves"], {"sleeves": not w["sleeves"]})
        s = m.addMenu("Lleva")
        for k, n in FG.EXTRAS.items():
            one(s, n, k in w["with"], {"with": [e for e in w["with"] if e != k] if k in w["with"] else w["with"] + [k]})

    def _figure(self, on: bool) -> None:
        if self.chosen == "doc" and self.doc and self.doc["figure"] != on:
            self.doc["figure"] = on
            self._commit("El dibujo entero" if on else "Solo la guía")

    def start(self) -> None:
        """Empezar: un proyecto nuevo. El que hubiera queda guardado en «Mis personajes»."""
        calco = self.chosen not in ("doc", "blank") and self.c_model.isChecked()      # `_set_doc` vuelve a marcar lo del proyecto
        if self.chosen != "doc":
            self.save_now()
            c = copy.deepcopy(self.draft) if self.chosen != "blank" else None
            doc = IM.new_project(c["name"] if c else "Mi dibujo", c, self.c_whole.isChecked() or c is None)
            if c and self.c_model.isChecked():
                doc["guide"]["visible"] = False                    # manda el modelo: el muñeco de líneas estorba
            try:
                ST.save(self.cfg, doc)
            except OSError as e:
                return self._info(f"No se ha podido guardar el personaje:\n{claro(e)}")
            self._set_doc(doc)
        calco = self.doc["character"] is not None and (calco or self.c_model.isChecked())
        self.frame.go("model" if calco else "measures" if self.doc["character"] else "paint")

    # ---------------------------------------------------------------- 2 · Medidas
    def _body_page(self) -> QWidget:
        w = self.p_body = _Three(230, 226)
        w.left.addWidget(_head("¿Qué edad o estilo?"))
        g = QGridLayout()
        g.setSpacing(6)
        self.ages = {}
        for i, (k, n, b) in enumerate(AN.AGES):
            c = self.ages[k] = PicCard(n, lambda a, h, r, b=b: guide_picture({"body": b}, a, h, r, 20), size=(60, 94))
            c.clicked.connect(lambda _=False, b=b, k=k: self._age(b, k))
            g.addWidget(c, i // 3, i % 3)
        w.left.addLayout(g)
        w.left.addWidget(_head("A tu gusto"))
        self.bars = {}
        for k, n in (("heads", "Alto"), ("shoulders", "Hombros"), ("hips", "Cadera"), ("arms", "Brazos"), ("legs", "Piernas"), ("wide", "Cuerpo")):
            if k not in AN.BODY:
                continue
            lo, hi = AN.BODY_RANGE[k]
            b = self.bars[k] = Bar(n, lo, hi, lambda v, k=k: AN.say(k, v), .1 if k == "heads" else .01)
            b.changed.connect(lambda v, k=k: self._measure(k, v))
            b.s.sliderReleased.connect(self._commit)
            w.left.addWidget(b)
        w.left.addStretch(1)
        w.left.addWidget(_lab("La cabeza es la medida: cuanto más pequeña respecto al cuerpo, más adulto parece.", "muted"))
        self.st_body = Stage("body")
        self.st_body.floor = False
        self.st_body.moved.connect(lambda d: self._edit(d, "Cambiar una medida"))
        self.st_body.dropped.connect(self._commit)
        self.c_guide1 = _chip("Guía", "Ver u ocultar el muñeco de líneas", True, lambda: self._see(self.st_body, "guide", self.c_guide1))
        self.c_mine1 = _chip("Mi dibujo, suave", "Ver tu personaje por debajo", True, lambda: self._see(self.st_body, "mine", self.c_mine1))
        w.bar.addWidget(self.c_guide1)
        w.bar.addWidget(self.c_mine1)
        w.bar.addStretch(1)
        self.b_zoom = []
        for t, k, tip in (("−", .8, "Alejar"), ("+", 1.25, "Acercar (o la rueda)")):
            b = VK.button(t, "ghost", None, tip)
            self.b_zoom.append(b)
            b.clicked.connect(lambda _=False, k=k: self.st_body.set_zoom(self.st_body.zoom * k))
            w.bar.addWidget(b)
        self.b_zoom[0].setEnabled(False)                           # ya se ve entero
        self.st_body.zoomed.connect(lambda z: [b.setEnabled(on) for b, on in zip(self.b_zoom, (z > 1.001, z < self.st_body.NEAR - .001))])
        w.mid.addWidget(self.st_body, 1)
        w.mid.addWidget(_lab("Arrastra un punto azul para cambiar esa medida", "muted", False), 0, Qt.AlignHCenter)
        w.right.addWidget(_head("Capas"))
        self.lay_mine = self._layer_row(w.right, "Dibujo")
        self.lay_guide = self._layer_row(w.right, "Guía", "no se imprime ni sale en la imagen", True)
        self._layer_row(w.right, "Papel", "", True)
        self.b_op = Bar("Se ve la guía", .05, 1, lambda v: f"{round(v * 100)} %", .05)
        self.b_op.changed.connect(self._opacity)
        self.b_op.s.sliderReleased.connect(self._commit)
        w.right.addWidget(self.b_op)
        w.right.addStretch(1)
        n = VK.Notice("plain", icon="shield")
        n.say("La guía es solo una ayuda", "Nunca sale en la imagen final.")
        w.right.addWidget(n)
        w.primary.setText("Dibujar encima")
        w.primary.clicked.connect(lambda: self.frame.go("paint"))
        return w

    def _layer_row(self, lay, name: str, sub: str = "", lock: bool = False) -> QLabel:
        h = QHBoxLayout()
        h.setSpacing(8)
        t = _lab(f"<b>{name}</b>" + (f"<br>{sub}" if sub else ""))
        h.addWidget(t, 1)
        if lock:
            i = QLabel()
            i.setPixmap(I.pixmap("lock", 15, T.ICON))
            i.setToolTip("Con candado: no se pinta en ella")
            h.addWidget(i)
        lay.addLayout(h)
        return t

    def _see(self, stage: Stage, what: str, chip) -> None:
        setattr(stage, what, chip.isChecked())
        stage.update()

    def _age(self, body: dict, kind: str) -> None:
        self._edit({"body": AN.clean_body(body), "age": "nino" if kind in ("bebe", "nino") else "adulto"}, "Cambiar de edad o estilo")
        self._commit()

    def _measure(self, key: str, v: float) -> None:
        self._edit({"body": dict(self.doc["character"]["body"], **{key: v})}, "Cambiar una medida")
        if not self.bars[key].s.isSliderDown():
            self._commit()

    def _opacity(self, v: float) -> None:
        if self.doc:
            self.doc["guide"]["opacity"] = round(v, 3)
            self._label = "Cuánto se ve la guía"
            if not self.b_op.s.isSliderDown():
                self._commit()

    # ---------------------------------------------------------------- 3 · Posturas
    def _pose_page(self) -> QWidget:
        w = self.p_pose = _Three(230, 240)
        w.left.addWidget(_head("Posturas"))
        self.pose_grid = QGridLayout()
        self.pose_grid.setSpacing(6)
        w.left.addLayout(self.pose_grid)
        r = UI.FlowLayout()
        for t, fn, tip in (("Darle la vuelta", self._turn, "La misma postura mirando al otro lado"),
                           ("Guardar la mía", self._save_pose, "Para usarla en otros personajes")):
            b = VK.button(t, "ghost", None, tip)
            b.clicked.connect(lambda _=False, fn=fn: fn())
            r.addWidget(b)
        w.left.addLayout(r)
        w.left.addStretch(1)
        self.st_pose = Stage("pose")
        self.st_pose.moved.connect(lambda d: self._edit(d, "Mover la postura"))
        self.st_pose.dropped.connect(self._commit)
        self.st_pose.picked.connect(lambda _k: self._show_joint())
        self.c_guide2 = _chip("Guía", "Ver u ocultar el muñeco de líneas", True, lambda: self._see(self.st_pose, "guide", self.c_guide2))
        self.c_floor = _chip("Suelo", "La línea donde pisa", True, lambda: self._see(self.st_pose, "floor", self.c_floor))
        self.c_keep = _chip("Que no se estire", "Los brazos y las piernas solo giran. Sin marcar, también se alargan", True,
                            lambda: self._see(self.st_pose, "keep", self.c_keep))
        for c in (self.c_guide2, self.c_floor, self.c_keep):
            w.bar.addWidget(c)
        w.bar.addStretch(1)
        w.mid.addWidget(self.st_pose, 1)
        self.j_hint = _lab("", "muted", False)
        w.mid.addWidget(self.j_hint, 0, Qt.AlignHCenter)
        self.j_name, self.j_text = _head(""), _lab("", "muted")
        w.right.addWidget(self.j_name)
        w.right.addWidget(self.j_text)
        w.right.addWidget(_head("Cara"))
        g = QGridLayout()
        g.setSpacing(6)
        self.moods2 = {}
        for i, k in enumerate(k for k in F.MOODS if k != "dormida"):
            c = self.moods2[k] = PicCard(F.MOODS[k][0], size=(62, 82))
            c.clicked.connect(lambda _=False, k=k: self._face({"mood": k}, "Cambiar el gesto"))
            g.addWidget(c, i // 3, i % 3)
        w.right.addLayout(g)
        w.right.addStretch(1)
        self.n_force = VK.Notice("warn")
        self.n_paint = VK.Notice("warn")
        w.right.addWidget(self.n_force)
        w.right.addWidget(self.n_paint)
        w.primary.setText("Usar esta postura")
        w.primary.clicked.connect(lambda: self.frame.go("face"))
        return w

    def _fill_poses(self) -> None:
        VK.clear_layout(self.pose_grid)
        self.pose_cards = {}
        for i, p in enumerate(AN.poses() + ST.own_poses(self.cfg)):
            c = PicCard(p["name"], lambda a, h, r, p=p: guide_picture({"pose": p}, a, h, r), size=(96, 100))
            c.pose = p
            c.clicked.connect(lambda _=False, p=p: self._pose(p))
            if p.get("own") or p["id"].startswith("mi-"):
                c.setToolTip("Clic derecho: quitarla")
                c.setContextMenuPolicy(Qt.CustomContextMenu)
                c.customContextMenuRequested.connect(lambda _q, p=p: self._drop_pose(p))
            self.pose_cards[p["id"]] = c
            self.pose_grid.addWidget(c, i // 2, i % 2)
        self._look_sig = None

    def _pose(self, p: dict) -> None:
        self._edit({"pose": AN.clean_pose(p)}, f"Postura «{p['name']}»")
        self._commit()

    def _turn(self) -> None:
        if self.doc and self.doc["character"]:
            self._edit({"pose": AN.mirror(self.doc["character"]["pose"])}, "Darle la vuelta")
            self._commit()

    def _save_pose(self) -> None:
        if not (self.doc and self.doc["character"]):
            return
        n = self._ask("Guardar la postura", "¿Cómo la llamas?", self.doc["character"]["pose"]["name"] or "Mi postura")
        if n:
            p = ST.save_pose(self.cfg, self.doc["character"]["pose"], n)
            self._fill_poses()
            self._pose(p)

    def _drop_pose(self, p: dict) -> None:
        if self._confirm(f"¿Quitar la postura «{p['name']}» de tu lista? Los personajes que la usan siguen igual."):
            ST.drop_pose(self.cfg, p["id"])
            self._fill_poses()

    def _show_joint(self) -> None:
        key = self.st_pose.focus_key or "W1"
        n, text, hint = JOINT[key[0]]
        fem = n[-1] == "a"
        side = "" if key[-1] not in "01" else (" izquierd" if key[-1] == "0" else " derech") + ("a" if fem else "o")
        self.j_name.setText((n + side).upper())
        self.j_text.setText(text)
        self.j_hint.setText(hint)

    # ---------------------------------------------------------------- 4 · Cara y manos
    def _face_page(self) -> QWidget:
        w = self.p_face = _Three(236, 232)
        w.left.addWidget(_head("Hacia dónde mira"))
        g = QGridLayout()
        g.setSpacing(6)
        self.looks = []
        for i, (yaw, pitch) in enumerate(F.LOOKS):
            f = {"yaw": yaw, "pitch": pitch}
            c = PicCard("", lambda a, h, r, f=f: picture(F.guide(f, GD.COLOR, .02), a, h, (-.5, -.6, .5, .62), r), size=(62, 62))
            c.setAccessibleName(("De frente", "A la derecha", "A la izquierda", "Arriba", "Arriba a la derecha", "Abajo")[i])
            c.setToolTip(c.accessibleName())
            c.clicked.connect(lambda _=False, f=f: self._face(f, "Girar la cabeza"))
            self.looks.append(c)
            g.addWidget(c, i // 3, i % 3)
        w.left.addLayout(g)
        w.left.addWidget(_head("Qué siente"))
        g = QGridLayout()
        g.setSpacing(6)
        self.moods = {}
        for i, (k, v) in enumerate(F.MOODS.items()):
            c = self.moods[k] = PicCard(v[0], size=(62, 88))
            c.clicked.connect(lambda _=False, k=k: self._face({"mood": k}, "Cambiar el gesto"))
            g.addWidget(c, i // 3, i % 3)
        w.left.addLayout(g)
        self.b_much = Bar("Cuánto", 0, 1, lambda v: f"{round(v * 100)} %", .05)
        self.b_eyes = Bar("Tamaño de los ojos", .6, 1.7, lambda v: "normal" if abs(v - 1) < .06 else "más grandes" if v > 1 else "más pequeños", .05)
        for b, k, t in ((self.b_much, "amount", "Cuánto lo siente"), (self.b_eyes, "eyes", "Tamaño de los ojos")):
            b.changed.connect(lambda v, k=k, t=t, b=b: self._face({k: v}, t, not b.s.isSliderDown()))
            b.s.sliderReleased.connect(self._commit)
            w.left.addWidget(b)
        w.left.addStretch(1)
        self.c_face = _chip("Cara", "", True, self._see_face)
        self.c_hands = _chip("Manos", "", True, self._see_face)
        b = VK.button("Darle la vuelta", "ghost", None, "La cara mira al otro lado y las manos se cambian")
        b.clicked.connect(self._turn_face)
        w.bar.addWidget(self.c_face)
        w.bar.addWidget(self.c_hands)
        w.bar.addStretch(1)
        w.bar.addWidget(b)
        self.faces = QWidget()
        h = QHBoxLayout(self.faces)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(10)
        self.f_guide, self.f_mine = FacePanel("La guía", True), FacePanel("Tu dibujo", False)
        for x in (self.f_guide, self.f_mine):
            x.turned.connect(lambda y, p: self._face({"yaw": y, "pitch": p}, "Girar la cabeza", False))
            x.dropped.connect(self._commit)
            h.addWidget(x)
        w.mid.addWidget(self.faces, 3)
        self.hand_row = QWidget()
        h = QHBoxLayout(self.hand_row)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        self.hand_cards = {}
        for k, v in M.SHAPES.items():
            c = self.hand_cards[k] = PicCard(v[0], size=(84, 172))
            c.clicked.connect(lambda _=False, k=k: self._hand({"shape": k}, "Poner la mano"))
            h.addWidget(c)
        w.mid.addWidget(self.hand_row)
        w.mid.addStretch(0)
        self.hand = 1
        self.h_name = _head("")
        self.h_text = _lab("", "muted")
        w.right.addWidget(self.h_name)
        w.right.addWidget(self.h_text)
        r = QHBoxLayout()
        gg = QButtonGroup(w)
        self.sides = []
        for i, n in enumerate(("Izquierda", "Derecha")):
            c = _chip(n, "La de ese lado, tal como se ve en el papel", i == 1, lambda i=i: self._side(i))
            gg.addButton(c)
            self.sides.append(c)
            r.addWidget(c)
        r.addStretch(1)
        w.right.addLayout(r)
        self.b_hsize = Bar("Tamaño", .6, 1.6, lambda v: "normal" if abs(v - 1) < .06 else "más grande" if v > 1 else "más pequeña", .05)
        self.b_hturn = Bar("Giro", -90, 90, lambda v: f"{round(v)}°", 1)
        for b, k, t in ((self.b_hsize, "size", "Tamaño de la mano"), (self.b_hturn, "turn", "Girar la mano")):
            b.changed.connect(lambda v, k=k, t=t, b=b: self._hand({k: v}, t, not b.s.isSliderDown()))
            b.s.sliderReleased.connect(self._commit)
            w.right.addWidget(b)
        self.b_simple = VK.button("Mano sencilla", "ghost", None, "La mano con que empieza el personaje")
        self.b_simple.clicked.connect(lambda: self._hand({"shape": M.SIMPLE}, "Mano sencilla"))
        w.right.addWidget(self.b_simple, 0, Qt.AlignLeft)
        w.right.addWidget(_head("Cara"))
        w.right.addWidget(_lab("Los ojos caen a media cabeza, y la boca entre la nariz y la barbilla. La guía ya lo tiene en cuenta.", "muted"))
        w.right.addStretch(1)
        w.primary.setText("Poner cara y mano")
        w.primary.clicked.connect(lambda: self.frame.go("colors"))
        return w

    # ---------------------------------------------------------------- 5 · Colores
    def _color_page(self) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(16, 0, 0, 0)
        h.setSpacing(0)
        v = QVBoxLayout()
        v.setContentsMargins(0, 10, 12, 12)
        v.setSpacing(8)
        r = QHBoxLayout()
        r.setSpacing(6)
        self.c_before = _chip("Antes y ahora", "Ver al lado cómo estaba", True, self._show_colors)
        self.c_pieces = _chip("Ver las piezas", "", True, self._show_colors)
        r.addWidget(self.c_before)
        r.addWidget(self.c_pieces)
        r.addStretch(1)
        v.addLayout(r)
        r = QHBoxLayout()
        r.setSpacing(10)
        self.k_before, self.k_now, self.k_pieces = PicCard("Antes", size=(200, 300)), PicCard("Ahora", size=(200, 300)), Pieces()
        for x in (self.k_before, self.k_now):
            x.setEnabled(False)
            x.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
            r.addWidget(x, 1)
        r.addWidget(self.k_pieces)
        self.k_pieces.setProperty("assistantAvoid", True)
        v.addLayout(r, 1)
        h.addLayout(v, 1)
        side = QVBoxLayout()
        side.setSpacing(0)
        c, d = _column(268)
        side.addWidget(c, 1)
        d.addWidget(_head("Colores"))
        self.k_list = QVBoxLayout()
        self.k_list.setSpacing(6)
        d.addLayout(self.k_list)
        self.k_hint = _lab("El segundo color es la sombra. Sale sola, y también puedes cambiarla.", "muted")
        d.addWidget(self.k_hint)
        self.k_draw = QWidget()
        x = QVBoxLayout(self.k_draw)
        x.setContentsMargins(0, 0, 0, 0)
        x.addWidget(_head("Dibujo"))
        say = lambda a, b: lambda v: "normal" if abs(v - 1) < .06 else a if v < 1 else b                         # noqa: E731
        self.b_ink = Bar("Grosor de la línea", *FG.RANGES["ink"], say("más fina", "más gruesa"), .05)
        self.b_shade = Bar("Cuánta sombra", *FG.RANGES["shade"], lambda v: "ninguna" if v < .03 else say("menos", "más")(v), .05)
        for b, k, t in ((self.b_ink, "ink", "Grosor de la línea"), (self.b_shade, "shade", "Cuánta sombra")):
            b.changed.connect(lambda v, k=k, t=t, b=b: self._paint_look({k: v}, t, not b.s.isSliderDown()))
            b.s.sliderReleased.connect(self._commit)
            x.addWidget(b)
        d.addWidget(self.k_draw)
        d.addStretch(1)
        f = QVBoxLayout()
        f.setContentsMargins(12, 0, 12, 12)
        b = VK.button("Pintar encima", "primary")
        b.setMinimumHeight(34)
        b.clicked.connect(lambda: self.frame.go("paint"))
        f.addWidget(b)
        side.addLayout(f)
        h.addLayout(side)
        self.before = None
        return w

    def _paint_look(self, new: dict, label: str, commit: bool = True) -> None:
        self._edit({"look": FG.clean_look(dict(self.doc["character"]["look"], **new))}, label)
        if commit:
            self._commit()

    def _pick(self, now: str, title: str) -> str:
        """Elegir un color. "" si no."""
        q = QColorDialog.getColor(QColor(now), self, title)
        return q.name().upper() if q.isValid() else ""

    def _change_color(self, key: str, name: str) -> None:
        q = self._pick(self.doc["character"]["look"][key], name)
        if q:
            self._paint_look({key: q}, f"Color: {name.lower()}")

    def _change_shade(self, key: str, name: str) -> None:
        look = self.doc["character"]["look"]
        if key in look["shades"]:                                  # ya era a mano: quitarla o cambiarla
            m = QMenu(self)
            m.addAction("Otra sombra…", lambda: self._pick_shade(key, name))
            m.addAction("Que salga sola", lambda: self._paint_look({"shades": {k: v for k, v in look["shades"].items() if k != key}}, f"Sombra automática: {name.lower()}"))
            m.exec(QCursor.pos())
        else:
            self._pick_shade(key, name)

    def _pick_shade(self, key: str, name: str) -> None:
        from illustration import comic
        look = self.doc["character"]["look"]
        q = self._pick(comic.Look(look).dark(key), f"La sombra de: {name.lower()}")
        if q:
            self._paint_look({"shades": dict(look["shades"], **{key: q})}, f"Sombra: {name.lower()}")

    def _show_colors(self) -> None:
        c = self.doc["character"] if self.doc else None
        if c is None:
            return
        comic = c["style"] == "comic"
        old = self.before or c
        self.k_before.setVisible(self.c_before.isChecked())
        self.k_pieces.setVisible(self.c_pieces.isChecked())
        self.k_before.refresh(lambda w, h, r: figure_picture(old, w, h, r))
        now = copy.deepcopy(c)
        self.k_now.refresh(lambda w, h, r: figure_picture(now, w, h, r))
        if self.c_pieces.isChecked():
            self.k_pieces.set_char(now)
        rows = FG.colors(c["look"], c["style"])
        sig = repr((rows, c["look"]["shades"], c["look"]["shade"] if comic else 0, comic))
        if sig != getattr(self, "_rows_sig", None):
            self._rows_sig = sig
            VK.clear_layout(self.k_list)
            from illustration import comic as CO
            L = CO.Look(c["look"])
            for k, n, col in rows:
                b = Swatch(n, col, L.dark(k) if comic and k != "eye" else "", k in c["look"]["shades"])
                b.color_.connect(lambda k=k, n=n: self._change_color(k, n))
                b.shade_.connect(lambda k=k, n=n: self._change_shade(k, n))
                self.k_list.addWidget(b)
        self.k_hint.setVisible(comic)
        self.k_draw.setVisible(comic)
        self.b_ink.set(c["look"]["ink"])
        self.b_shade.set(c["look"]["shade"])

    def _face(self, new: dict, label: str, commit: bool = True) -> None:
        self._edit({"face": F.clean(dict(self.doc["character"]["face"], **new))}, label)
        if commit:
            self._commit()

    def _hand(self, new: dict, label: str, commit: bool = True) -> None:
        hs = copy.deepcopy(self.doc["character"]["hands"])
        hs[self.hand].update(new)
        self._edit({"hands": M.clean(hs)}, label)
        if commit:
            self._commit()

    def _side(self, i: int) -> None:
        self.hand = i
        self._refresh()

    def _see_face(self) -> None:
        self.faces.setVisible(self.c_face.isChecked())
        self.hand_row.setVisible(self.c_hands.isChecked())

    def _turn_face(self) -> None:
        c = self.doc and self.doc["character"]
        if c:
            self._edit({"face": F.clean(dict(c["face"], yaw=-c["face"]["yaw"])), "hands": M.clean(c["hands"][::-1])}, "Darle la vuelta")
            self._commit()

    # ---------------------------------------------------------------- 6 · Hoja
    def _sheet_page(self) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        v = QVBoxLayout()
        v.setContentsMargins(16, 10, 8, 10)
        v.setSpacing(8)
        r = QHBoxLayout()
        r.setSpacing(6)
        self.s_chips = {}
        for k, n, tip in (("poses", "Posturas", "Quitarlas o ponerlas"), ("moods", "Caras", "Quitarlas o ponerlas"),
                          ("colors", "Colores", "Quitarlos o ponerlos"), ("drawing", "Mi dibujo", "Lo que has hecho en el lienzo")):
            c = self.s_chips[k] = _chip(n, tip, True, lambda k=k: self._sheet_toggle(k))
            r.addWidget(c)
        r.addStretch(1)
        b = self.b_add = VK.button("Añadir", "ghost", "plus", "Más posturas y caras")
        self.add_menu = QMenu(b)
        self.add_menu.aboutToShow.connect(self._fill_add)
        b.setMenu(self.add_menu)
        r.addWidget(b)
        v.addLayout(r)
        self.sheet_pic = SheetView()
        v.addWidget(self.sheet_pic, 1)
        h.addLayout(v, 1)
        side = QVBoxLayout()
        side.setSpacing(0)
        c, d = _column(268)
        side.addWidget(c, 1)
        d.addWidget(_head("Guardar"))
        g = QButtonGroup(w)
        self.outs = {}
        for k, t, s, ic in OUT:
            b = self.outs[k] = Option(t, s, ic)
            b.setChecked(k == "png")
            g.addButton(b)
            d.addWidget(b)
        self.c_back = _chip("Con su fondo", "La imagen entera, con los puntos o el color del cómic", False)
        d.addWidget(self.c_back, 0, Qt.AlignLeft)
        g.buttonClicked.connect(lambda _b: self._see_back())
        d.addWidget(_head("Usarlo en"))
        r = UI.FlowLayout()
        self.b_use = {}
        for k in ("graphics", "flow", "fashion"):
            b = self.b_use[k] = VK.button(k.capitalize(), "ghost", None, "Ponerlo en lo que tengas abierto allí")
            b.setIcon(BI.qicon(k, 18))
            b.clicked.connect(lambda _=False, k=k: self.use_in(k))
            r.addWidget(b)
        d.addLayout(r)
        d.addWidget(_lab("Si luego lo cambias aquí, te avisa allí.", "muted"))
        n = VK.Notice("ok")
        n.say("Las guías no salen", "Ni el boceto, si lo ocultas.")
        d.addWidget(n)
        d.addStretch(1)
        f = QVBoxLayout()
        f.setContentsMargins(12, 0, 12, 12)
        self.b_save = VK.button("Guardar…", "primary")
        self.b_save.setMinimumHeight(34)
        self.b_save.clicked.connect(self.export)
        f.addWidget(self.b_save)
        f.addWidget(_lab("En 3D y con animación: próximamente.", "faint"))
        side.addLayout(f)
        h.addLayout(side)
        return w

    def _sheet_toggle(self, k: str) -> None:
        on, s = self.s_chips[k].isChecked(), self.doc["sheet"]
        base = IM.SH.clean(None)
        s[k] = base[k] if on else ([] if isinstance(base[k], list) else False)
        self._commit("Cambiar la hoja")
        self._refresh_sheet()

    def _fill_add(self) -> None:
        m, s = self.add_menu, self.doc["sheet"]
        m.clear()

        def flip(key, item):
            s[key] = [x for x in s[key] if x != item] if item in s[key] else s[key] + [item]
            self.doc["sheet"] = IM.SH.clean(s)
            self._commit("Cambiar la hoja")
            self._refresh_sheet()
        a = m.addAction("La postura de ahora", lambda: flip("poses", copy.deepcopy(self.doc["character"]["pose"])))
        a.setEnabled(len(s["poses"]) < IM.SH.MAX_POSES)
        m.addSeparator()
        for p in AN.poses():
            a = m.addAction(p["name"], lambda i=p["id"]: flip("poses", i))
            a.setCheckable(True)
            a.setChecked(p["id"] in s["poses"])
            a.setEnabled(a.isChecked() or len(s["poses"]) < IM.SH.MAX_POSES)
        m.addSeparator()
        for k, v in F.MOODS.items():
            a = m.addAction("Cara: " + v[0], lambda k=k: flip("moods", k))
            a.setCheckable(True)
            a.setChecked(k in s["moods"])

    def _see_back(self) -> None:
        c = self.doc["character"] if self.doc else None
        self.c_back.setVisible(bool(c) and SC.back_layer(c) is not None and self.outs["png"].isChecked())

    def _refresh_sheet(self) -> None:
        import vector_render as VR
        if not self.doc:
            return
        self._see_back()
        s, has = self.doc["sheet"], self.doc["character"] is not None
        painted = bool(self._painted())
        for k, c in self.s_chips.items():
            n = len(s[k]) if isinstance(s[k], list) else 0
            c.setText({"poses": "Posturas", "moods": "Caras", "colors": "Colores", "drawing": "Mi dibujo"}[k] + (f"  {n}" if n else ""))
            c.setChecked(bool(s[k]))
            c.setVisible(painted or not has if k == "drawing" else has)
        self.b_add.setVisible(has)
        try:
            vd = IM.sheet_document(self.doc, self._pdir())
            self.sheet_pic.pm = QPixmap.fromImage(VR.render_image(vd, 0, .5))
        except (OSError, ValueError) as e:
            self.sheet_pic.pm = None
            self._tell(f"No se puede enseñar la hoja: {claro(e)}")
        self.sheet_pic.update()

    def _path(self, name: str, kind: str) -> str:
        d = self.qs.value("illustration/export_dir", os.path.expanduser("~"))
        p, _ = QFileDialog.getSaveFileName(self, "Guardar", os.path.join(d, name), kind)
        return p

    def export(self) -> str:
        """Guarda lo elegido. Devuelve la ruta, o "" si no."""
        import free_export as FE
        import free_export_ui as FEU
        if not self.doc:
            return ""
        k = next(k for k, b in self.outs.items() if b.isChecked())
        if k != "png" and FEU.deny(self, "vector", FE.VECTOR if k == "svg" else FE.PRINT, "La hoja en PDF" if k == "pdf" else "Guardar en SVG"):
            return ""
        p = self._path(f"{IM._safe_name(self.doc['name'])}{' - hoja' if k == 'pdf' else ''}.{k}", {"png": "PNG (*.png)", "pdf": "PDF (*.pdf)", "svg": "SVG (*.svg)"}[k])
        if not p:
            return ""
        if not p.lower().endswith("." + k):
            p += "." + k
        try:
            self._sync()
            if k == "pdf":
                IM.export_pdf(IM.sheet_document(self.doc, self._pdir()), p)
            elif k == "svg":
                IM.export_svg(IM.load_drawing(self._pdir()), p)
            else:
                IM.export_png(IM.load_drawing(self._pdir()), p, back=self.c_back.isChecked() and not self.c_back.isHidden())
                FE.finish("vector", [p])
        except (OSError, ValueError) as e:
            self._info(f"No se ha podido guardar:\n{claro(e)}")
            return ""
        self.qs.setValue("illustration/export_dir", os.path.dirname(p))
        IM.note_export(self.doc, p, k)
        self._commit("Guardar fuera")
        import export_visible as EV
        EV.note_exports([p], IM.drawing_path(self._pdir()), "illustration")
        self._tell(f"Guardado «{os.path.basename(p)}»")
        return p

    def use_in(self, dest: str) -> bool:
        import shell_open as SO
        if not self.doc:
            return False
        if not hasattr(self.host, "switch"):
            self._info("Esto solo funciona dentro de PhootFlow.")
            return False
        self._sync()
        self.save_now()
        ok, msg = SO.place_in(self.host, dest, IM.drawing_path(self._pdir()), "ws:" + WS)
        if msg:
            self._info(msg)
        return ok

    # ---------------------------------------------------------------- cambios
    def _edit(self, new: dict, label: str) -> None:
        """Cambia el personaje y lo enseña al momento; `_commit` lo apunta en el historial."""
        if self.doc is None or self.doc["character"] is None or self._loading:
            return
        self.doc["character"].update(copy.deepcopy(new))
        self._label = label
        self._refresh()
        if self.frame.current() == "colors":
            self._show_colors()

    def _commit(self, label: str = "") -> None:
        if self.doc is None or self.hist is None or self._loading:
            return
        if self.hist.commit(self.doc, label or getattr(self, "_label", "Cambiar"), None):
            self._tell("Cambios sin guardar…")
            self.save_timer.start()
        self._buttons()

    def _buttons(self) -> None:
        paint = self.paint.view is not None
        self.b_undo.setEnabled(paint or bool(self.hist and self.hist.can_undo()))
        self.b_redo.setEnabled(paint or bool(self.hist and self.hist.can_redo()))

    def undo(self) -> None:
        if self.paint.view is not None:                            # dibujando: lo último que se ha dibujado
            return self.paint.view.undo()
        self._swap(self.hist.undo() if self.hist else None)

    def redo(self) -> None:
        if self.paint.view is not None:
            return self.paint.view.redo()
        self._swap(self.hist.redo() if self.hist else None)

    def _swap(self, doc: dict | None) -> None:
        if doc is None:
            return
        self.doc.clear()
        self.doc.update(IM.normalize(doc))
        self._tell("Cambios sin guardar…")
        self.save_timer.start()
        self._refresh_all()

    def _tell(self, text: str) -> None:
        self.saved.setText(text)

    # ---------------------------------------------------------------- el dibujo
    def _pdir(self) -> str:
        return ST.project_dir(self.cfg, self.doc["id"])

    def _painted(self) -> list[str]:
        if not self.doc or not IM.has_drawing(self._pdir()):
            return []
        try:
            return SC.painted(IM.load_drawing(self._pdir()))
        except (OSError, ValueError):
            return []

    def _sync(self) -> None:
        """El dibujo, al día con el personaje. Lo pintado no se toca."""
        out = IM.sync(self.doc, self._pdir())
        if out["kept"]:
            self.kept = f"Lo que retocaste a mano está en la capa «{out['kept']}», oculta"
        if self.doc["model"] and self.doc["character"] and source.ready():
            self.doc["model"]["spec"] = TR.follow(self.doc["model"], self.doc["character"])      # si han cambiado las medidas del personaje
        img = self.p_model.image(self.doc["model"]) if IM.model_stale(self.doc, self._pdir()) else None
        if img is not None or not IM.model_stale(self.doc, self._pdir()):
            IM.sync_model(self.doc, self._pdir(), img)

    def _load_paint(self) -> None:
        """Lo pintado, para verlo suave debajo del muñeco y avisar de que no se mueve."""
        names, img = self._painted(), None
        if names:
            img = SC.picture(IM.load_drawing(self._pdir()), .4, "paint")
        self.st_body.paint = self.st_pose.paint = img
        self.lay_mine.setText("<b>Dibujo</b><br>" + (", ".join(names) if names else "sin nada pintado a mano"))
        self.n_paint.say("Lo pintado a mano no se mueve solo",
                         f"Has pintado en {', '.join(names)}: se queda donde está." if names else "Cambia la postura antes de pintar.")

    def open_paint(self) -> bool:
        if self.paint.view is not None:
            return True
        borrow = getattr(self.host, "borrow_view", None)
        if self.doc is None or borrow is None:
            return False
        self.save_now()
        if not self._ready():
            return False
        try:
            IM.gather(self._pdir())
            IM.keep_good(self._pdir())
        except OSError as e:                                       # sin sitio en el disco: se pinta igual, donde estaba
            self._tell(f"No se han podido llevar las pinturas al proyecto: {claro(e)}")
        v = borrow("vector", self)
        if v is None:
            return False
        if not self.paint.attach(v, IM.drawing_path(self._pdir())):
            self.host.return_views()
            return False
        self._buttons()
        if self.kept:
            self._tell(self.kept)
            self.kept = ""
        if why := getattr(v, "paint_problem", ""):
            self._info(why)
        return True

    def _ready(self) -> bool:
        """El dibujo, al día y legible. Si el archivo está dañado, ofrece volver a su última copia buena."""
        for _ in range(2):
            try:
                self._sync()
                return True
            except ValueError as e:
                when = IM.good_drawing(self._pdir()) if IM.has_drawing(self._pdir()) else None
                if when is None:
                    self._info(f"No se ha podido abrir el dibujo:\n{claro(e)}")
                    return False
                if not self._confirm("El archivo del dibujo está dañado. ¿Volver a su última copia buena, del "
                                     f"{time.strftime('%d/%m/%Y a las %H:%M', time.localtime(when))}? Lo pintado se queda como está y el archivo "
                                     "dañado se guarda aparte."):
                    return False
                try:
                    IM.repair_drawing(self._pdir())
                except OSError as x:
                    self._info(f"No se ha podido recuperar:\n{claro(x)}")
                    return False
            except OSError as e:
                self._info(f"No se ha podido preparar el dibujo:\n{claro(e)}")
                return False
        return False

    def release_view(self, env: str, view) -> None:
        """El Shell recoge la vista prestada."""
        if self.paint.view is view:
            view.save_now()
            self.paint.detach()
            if self.doc and IM.read_back(self.doc, self._pdir()):
                self._commit("La guía y el modelo")
            self._buttons()

    def close_paint(self) -> None:
        if self.paint.view is not None:
            v = self.paint.view
            self.host.return_views() if hasattr(self.host, "return_views") else self.release_view("vector", v)

    def _page_changed(self, key: str) -> None:
        self.frame.nav.setWordWrap(key != "paint")
        self.frame.nav.setFixedWidth(52 if key == "paint" else VK.NAV_WIDTH)     # pintando, los pasos en iconos: más papel
        if key == "paint":
            self.open_paint()
            return
        self.close_paint()
        if key == "panel":
            self._fill_grid()
        elif key in ("measures", "poses"):
            self._load_paint()
            self._refresh()
        elif key == "face":
            self._refresh()
        elif key == "model" and self.doc:
            if not IM.has_drawing(self._pdir()):
                IM.create_drawing(self.doc, self._pdir())
            self.p_model.open()
        elif key == "colors" and self.doc:
            self.before = copy.deepcopy(self.doc["character"])
            self._show_colors()
        elif key == "sheet" and self.doc and self._ready():
            self._refresh_sheet()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        if self.frame.current() == "paint":                        # al volver al espacio, el lienzo otra vez
            QTimer.singleShot(0, lambda: self.isVisible() and self.frame.current() == "paint" and self.open_paint())

    # ---------------------------------------------------------------- enseñar
    def _refresh(self) -> None:
        c = self.doc["character"] if self.doc else None
        self._loading = True
        for st in (self.st_body, self.st_pose):
            st.set_char(c, st.paint)
        for w in (self.p_body, self.p_pose, self.p_face):
            w.left_w.widget().setEnabled(c is not None)
        if c:
            for k, b in self.bars.items():
                b.set(c["body"][k])
            for k, _n, b in AN.AGES:
                self.ages[k].setChecked(AN.clean_body(b) == c["body"])
            for k, card in self.pose_cards.items():
                card.setChecked(k == c["pose"]["id"])
            self._show_joint()
            bad = AN.strained(c["pose"])
            self.n_force.say(bad[0]["text"] if bad else "", "Puedes dejarlo si lo quieres así.")
            f = c["face"]
            for i, card in enumerate(self.looks):
                card.setChecked(F.LOOKS[i] == (round(f["yaw"]), round(f["pitch"])))
            head = dict(c, look=c["look"])
            sig = repr((c["look"], c["style"], c["back"], c["body"] if c["style"] == "comic" else 0))
            new = getattr(self, "_look_sig", None) != sig
            if new:
                yaw = abs(f["yaw"]) if c["style"] == "comic" else 0
                bust = lambda k: lambda w, h, r: picture(backdrop(head, w, h, (-.62, -.72, .62, .62)) + [FG.draw_head(dict(head, face={"mood": k, "yaw": yaw}), 1, 0, 0)],   # noqa: E731
                                                         w, h, (-.62, -.72, .62, .62), r)
                for k, card in list(self.moods.items()) + list(self.moods2.items()):
                    card.refresh(bust(k))
                for card in self.pose_cards.values():
                    card.refresh((lambda a, h, r, p=card.pose: figure_picture(dict(head, pose=p), a, h, r)) if c["style"] == "comic" else
                                 (lambda a, h, r, p=card.pose: guide_picture({"pose": p}, a, h, r)))
            for k, card in self.moods2.items():
                card.setChecked(k == f["mood"])
            for k, card in self.moods.items():
                card.setChecked(k == f["mood"])
            if new:
                for k, card in self.hand_cards.items():
                    card.refresh(lambda w, h, r, k=k: picture([group(M.guide(k, GD.COLOR, .02), "", at(0, -.12)),
                                                               group(self._hand_nodes(head, k), "", at(0, 1.18))], w, h, (-.7, -1.34, .7, 1.28), r))
                self._look_sig = sig
            self.b_much.set(f["amount"])
            self.b_much.setEnabled(f["mood"] != "normal")
            self.b_eyes.set(f["eyes"])
            self.f_guide.set_char(c)
            self.f_mine.set_char(c)
            x = c["hands"][self.hand]
            side = "la izquierda" if self.hand == 0 else "la derecha"
            self.h_name.setText(f"MANO {'IZQUIERDA' if self.hand == 0 else 'DERECHA'}")
            self.h_text.setText(f"«{M.SHAPES[x['shape']][0]}» puesta en la muñeca, con el giro del brazo." if x["shape"] else
                                f"Elige abajo una mano para {side}. Ahora lleva la sencilla.")
            self.b_hsize.set(x["size"])
            self.b_hturn.set(x["turn"])
            self.b_simple.setEnabled(bool(x["shape"]))
            for k, card in self.hand_cards.items():
                card.setChecked(k == x["shape"])
            self.b_op.set(self.doc["guide"]["opacity"])
        else:
            self.n_force.say("")
        self._loading = False

    @staticmethod
    def _hand_nodes(c: dict, k: str) -> list[dict]:
        if c["style"] != "comic":
            return M.draw(k, c["look"]["skin"], .02)
        from illustration import comic
        return comic.hand(comic.Look(c["look"]), k, "skin", .024)

    def _refresh_all(self) -> None:
        self._refresh()
        if self.frame.current() == "colors":
            self._show_colors()
        self._load_paint()
        self._buttons()
        if self.frame.current() == "model":
            self.p_model.swapped()
        if self.frame.current() == "sheet":
            self._sync() if self.doc else None
            self._refresh_sheet()
        elif self.frame.current() == "panel":
            self._fill_grid()

    # ---------------------------------------------------------------- proyectos
    def _set_doc(self, doc: dict | None) -> None:
        self.close_paint()
        self.doc = doc
        self.hist = FH.History(doc) if doc else None
        self.name.setText(doc["name"] if doc else "")
        self.name.setEnabled(doc is not None)
        self._tell("")
        self.chosen = "doc" if doc else "exploradora"
        self.draft = None
        for k in ("measures", "poses", "face", "colors", "model", "paint", "sheet"):
            self.frame.set_enabled(k, doc is not None and (k != "colors" or doc["character"] is not None))
        self._fill_poses()
        if doc:
            self.qs.setValue("illustration/last", doc["id"])
        self._refresh_all()

    def _open_last(self) -> None:
        pid = self.qs.value("illustration/last", "")
        if pid and os.path.isfile(ST.path_of(self.cfg, pid)):
            self.open_project(pid)
        self.frame.go("panel")
        self._fill_grid()

    def open_project(self, pid: str) -> bool:
        self.save_now()
        bad = next((x for x in ST.STORE.damaged(self.cfg) if x["id"] == pid), None)
        if bad is not None and not self._repair(bad):
            return False
        try:
            doc = ST.load(self.cfg, pid)
        except (OSError, ValueError) as e:
            self._info(f"No se pudo abrir el personaje:\n{claro(e)}")
            return False
        doc = ST.STORE.recover(self.cfg, pid, doc, lambda: self._confirm(
            "Este personaje tiene cambios que no se llegaron a guardar (PhootFlow se cerró antes). ¿Recuperarlos?"))
        self._set_doc(doc)
        self.frame.go("panel")
        return True

    def _repair(self, bad: dict) -> bool:
        if not bad["when"]:
            self._info("El archivo de este personaje está dañado y no hay ninguna versión guardada. Su dibujo sigue en su carpeta.")
            return False
        if not self._confirm(f"El archivo de «{bad['name']}» está dañado. ¿Volver a su última versión buena, del "
                             f"{time.strftime('%d/%m/%Y a las %H:%M', time.localtime(bad['when']))}? El dibujo se queda como está y el archivo "
                             "dañado se guarda aparte."):
            return False
        try:
            ST.STORE.repair(self.cfg, bad["id"])
        except (OSError, ValueError) as e:
            self._info(f"No se ha podido recuperar:\n{claro(e)}")
            return False
        return True

    def open_path(self, path: str) -> bool:
        """Un .pfillustration de fuera: entra en tu lista (con otro id si ya hay uno igual)."""
        try:
            doc = ST.import_file(self.cfg, path)
        except (OSError, ValueError) as e:
            self._info(f"No se pudo abrir el archivo:\n{claro(e)}")
            return False
        return self.open_project(doc["id"])

    def open_file(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Abrir un personaje", "", f"Personajes de Ilustración (*{IM.EXT})")
        if p:
            self.open_path(p)

    def save_now(self) -> None:
        self.save_timer.stop()
        if self.doc is None or self.hist is None or not self.hist.dirty():
            return
        try:
            ST.save(self.cfg, self.doc)
            self.hist.mark_saved()
            self._tell("Guardado · " + time.strftime("%H:%M"))
        except OSError as e:
            try:
                ST.autosave(self.cfg, self.doc)
            except OSError:
                pass
            self._tell(f"No se pudo guardar: {claro(e)}")

    def shutdown(self) -> None:
        self.close_paint()
        self.p_model.close()
        self.save_now()

    def _rename(self) -> None:
        n = self.name.text().strip()[:120]
        if self.doc and n and n != self.doc["name"]:
            self.doc["name"] = n
            self._commit("Cambiar el nombre")
            if self.frame.current() == "panel":
                self._fill_grid()

    def duplicate(self) -> None:
        self.close_paint()
        self.save_now()
        try:
            self._set_doc(ST.duplicate(self.cfg, self.doc))
        except OSError as e:
            self._info(f"No se ha podido copiar:\n{claro(e)}")
        self.frame.go("panel")

    def save_mine(self) -> None:
        if not (self.doc and self.doc["character"]):
            return self._info("La hoja en blanco no tiene personaje que guardar.")
        n = self._ask("Guardar en «Los míos»", "¿Cómo se llama?", self.doc["name"])
        if n:
            ST.save_character(self.cfg, self.doc["character"], n)
            self._tell(f"«{n}» está en «Los míos»")
            self._fill_grid()

    def _drop_mine(self, cid: str, name: str) -> None:
        if self._confirm(f"¿Quitar «{name}» de «Los míos»? Los dibujos que empezaste con él siguen igual."):
            ST.drop_character(self.cfg, cid)
            self._fill_grid()

    def delete(self) -> None:
        if not self.doc or not self._confirm(f"¿Mover «{self.doc['name']}» y su dibujo a la papelera de Ilustración? Se puede "
                                             "recuperar desde «Mis personajes»."):
            return
        self.close_paint()
        self.save_timer.stop()
        ST.save(self.cfg, self.doc, version=False)
        ST.delete(self.cfg, self.doc["id"])
        self.qs.remove("illustration/last")
        self._set_doc(None)
        self.frame.go("panel")

    def restore(self) -> None:
        rows = ST.deleted_projects(self.cfg)
        if not rows:
            return self._info("La papelera de Ilustración está vacía.")
        names = [f"{r['name']}  ·  {time.strftime('%d/%m/%Y %H:%M', time.localtime(r['deleted']))}" for r in rows]
        n, ok = QInputDialog.getItem(self, "Recuperar", "Personaje eliminado:", names, 0, False)
        if ok:
            r = rows[names.index(n)]
            try:
                ST.restore_deleted(self.cfg, r["folder"])
            except (OSError, ValueError) as e:
                return self._info(claro(e))
            self.open_project(r["id"])

    def save_version(self) -> None:
        if not self.doc:
            return
        n = self._ask("Guardar versión", "Nombre de la versión:", "")
        if n is None:
            return
        self.save_now()
        try:
            ST.snapshot(self.cfg, self.doc, n)
            self._tell("Versión guardada")
        except OSError as e:
            self._tell(f"No se pudo guardar la versión: {claro(e)}")

    def open_versions(self) -> None:
        vs = ST.versions(self.cfg, self.doc["id"]) if self.doc else []
        if not vs:
            return self._info("Este personaje todavía no tiene versiones guardadas.")
        names = [time.strftime("%d/%m/%Y %H:%M", time.localtime(x["when"])) + (f"  ·  {x['label']}" if x["label"] else "") for x in vs]
        n, ok = QInputDialog.getItem(self, "Volver a una versión", "Vuelve el personaje (medidas, postura, cara y colores). Lo pintado "
                                     "se queda como está.", names, 0, False)
        if ok:
            self.close_paint()
            self.save_now()
            ST.snapshot(self.cfg, self.doc, "Antes de volver a una versión")
            doc = ST.restore_version(vs[names.index(n)]["path"])
            doc["id"] = self.doc["id"]
            self.doc.clear()
            self.doc.update(doc)
            self._commit("Volver a una versión")
            self._refresh_all()

    # ---------------------------------------------------------------- preguntas (sustituibles en pruebas)
    def _info(self, text: str) -> None:
        QMessageBox.information(self, TITLE, text)

    def _confirm(self, text: str) -> bool:
        return QMessageBox.question(self, TITLE, text) == QMessageBox.Yes

    def _ask(self, title: str, label: str, text: str) -> str | None:
        n, ok = QInputDialog.getText(self, title, label, text=text)
        return n.strip()[:60] if ok else None
