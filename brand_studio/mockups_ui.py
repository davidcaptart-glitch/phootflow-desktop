"""Sección «Mockups» de BRAND STUDIO (D-326; lámina «BrandMockups», vistas 1 a 6).

1. Elegir la pieza: todas con la marca puesta, filtros por categoría y casillas para la lámina.
2. Cambiar lo que se pone: logotipo, color del objeto, ancho en mm, sitio y fondo; la vista se rehace al soltar.
3. Si no se ve sobre el fondo, se avisa y se propone cómo arreglarlo («Usar el negativo», otro color). Se avisa, pero
   no se impide.
4. Lámina de presentación: reparto, orden, tamaño, nombre, frase y colores; PNG o PDF, o «Seguir en GRAPHICS» como
   un diseño normal.
5. Cuando cambia la marca: aviso con el antes y el después; «Ver cómo quedarían» las enseña lado a lado sin cambiar
   nada y «Actualizar las N» las rehace. Las imágenes ya guardadas no cambian; una aprobada se copia en borrador.
6. Guardar imagen (con la casilla del rótulo «Simulación») y «Llevar a RENDER».

El rótulo «Simulación, no válida para producción» sale siempre en el programa. El motor es `brand_core.mockups`; aquí
solo se enseña. Estilo común: `workspaces.view_kit` y theme.py.
"""
from __future__ import annotations

import os

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QMenu, QPushButton, QRadioButton, QScrollArea, QSizePolicy,
                               QStackedWidget, QVBoxLayout, QWidget)

import theme as T
import workspaces.view_kit as VK
from brand_core import mockups as MK
from brand_core import model as BM
from brand_core import store as BS

THUMB = (900, 675)
BIG = (1400, 1050)
SAVE_SIZES = {"Pantalla": (1600, 1200), "Grande": (4000, 3000), "Muy grande": (6000, 4500)}
SHEET_SIZES = {"A4 apaisado": (3508, 2480), "A3 apaisado": (4961, 3508), "Pantalla 16:9": (3840, 2160)}
LAYOUT_NAMES = {"a": "Una grande y las demás", "b": "Rejilla", "c": "Franja", "d": "Columnas"}


def _rgba(col: str, a: float) -> str:
    c = col.lstrip("#")
    return f"rgba({int(c[0:2], 16)}, {int(c[2:4], 16)}, {int(c[4:6], 16)}, {a})"


def _box(col: str) -> str:
    return (f"QFrame#mkBox {{ background: {_rgba(col, 0.10)}; border: 1px solid {_rgba(col, 0.6)};"
            f" border-radius: 8px; }}")


# dónde está lo que sí se fabrica: adónde lleva y lo que dice el botón
MAKE = {"card": ("applications", "Abrir el diseño en GRAPHICS"), "poster": ("applications", "Abrir el diseño en GRAPHICS"),
        "tshirt": ("fashion", "Ficha técnica, en FASHION"),
        "mug": ("logos", "Abrir el logotipo en VECTOR"), "bag": ("logos", "Abrir el logotipo en VECTOR")}


class Renderer:
    """Pinta con RENDER. Sin OpenGL 3.3 (`ok` False) no pinta y lo dice."""

    def __init__(self):
        self._off = None
        self.err = ""

    def off(self):
        if self._off is None:
            try:
                from render3d import pbr
                self._off = pbr.SceneOffscreen()
                self.err = "" if self._off.ok else (self._off.err or "La tarjeta gráfica de este equipo no tiene lo que hace falta (OpenGL 3.3).")
            except Exception as ex:  # noqa: BLE001
                self.err = str(ex)
                self._off = False
        return self._off if self._off and self._off.ok else None

    def ok(self) -> bool:
        return self.off() is not None

    def __call__(self, cfg, b, m, size, angle="turn"):
        off = self.off()
        if off is None:
            return None
        return MK.render(off, cfg, b, m, size, 40, angle)


def labeled_pixmap(path_or_img, w: int, h: int) -> QPixmap:
    """La pieza **entera** dentro de w × h (sin recortar; lo que sobra, del color de su fondo) y con el rótulo
    «Simulación» a ese tamaño: siempre se lee entero."""
    img = QImage(path_or_img) if isinstance(path_or_img, str) else path_or_img
    if img is None or img.isNull():
        return QPixmap()
    img = img.convertToFormat(QImage.Format_RGB32)
    sc = img.scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    out = QImage(w, h, QImage.Format_RGB32)
    x0, y0 = (w - sc.width()) // 2, (h - sc.height()) // 2
    p = QPainter(out)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    sw, sh = sc.width(), sc.height()            # lo que sobra = el borde de la propia imagen estirado: sin costura
    if x0 > 0:
        p.drawImage(QRectF(0, 0, x0 + 1, h), sc, QRectF(0, 0, 1, sh))
        p.drawImage(QRectF(x0 + sw - 1, 0, w - x0 - sw + 1, h), sc, QRectF(sw - 1, 0, 1, sh))
    if y0 > 0:
        p.drawImage(QRectF(0, 0, w, y0 + 1), sc, QRectF(0, 0, sw, 1))
        p.drawImage(QRectF(0, y0 + sh - 1, w, h - y0 - sh + 1), sc, QRectF(0, sh - 1, sw, 1))
    p.drawImage(x0, y0, sc)
    p.end()
    return QPixmap.fromImage(MK.label(out))


class ColorButton(QPushButton):
    """Un color de la marca: el suyo no cambia de noche a día aunque coincida con uno del programa; su borde, sí."""

    def __init__(self, color: str, on: bool):
        super().__init__()
        self.hex, self.on = color[:7], on
        self.setFixedSize(30, 30)
        self.setCursor(Qt.PointingHandCursor)
        self.setProperty("ownColors", True)
        self.theme_changed()

    def theme_changed(self) -> None:
        self.setStyleSheet(f"QPushButton {{ background: {self.hex}; border-radius: 6px;"
                           f" border: {'2px solid ' + T.TEXT_STRONG if self.on else '1px solid ' + T.LINE}; }}")


class TileCheck(QCheckBox):
    """La casilla de la lámina: violeta con su ✓ al marcarla; sin marcar, el borde violeta sobre la imagen."""
    SIDE = 22

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(self.SIDE, self.SIDE)
        self.setCursor(Qt.PointingHandCursor)

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect().adjusted(1, 1, -1, -1)
        if self.isChecked():
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.VIOLET))
            p.drawRoundedRect(r, 6, 6)
            pen = QPen(QColor(T.WHITE), 2.4)
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            w = r.width()
            p.drawPolyline([QPointF(r.x() + w * .26, r.y() + w * .52), QPointF(r.x() + w * .43, r.y() + w * .69),
                            QPointF(r.x() + w * .75, r.y() + w * .33)])
        else:
            c = QColor(T.SURFACE)
            c.setAlpha(170)
            p.setBrush(c)
            p.setPen(QPen(QColor(T.VIOLET_LIGHT), 1.6))
            p.drawRoundedRect(r, 6, 6)
        p.end()


class Tile(QFrame):
    opened = Signal(str)
    toggled = Signal(str, bool)

    def __init__(self, b: dict, m: dict, checked: bool):
        super().__init__()
        self.m = m
        self.setObjectName("wsCard")
        self.setCursor(Qt.PointingHandCursor)
        v = QVBoxLayout(self)
        v.setContentsMargins(8, 8, 8, 8)
        v.setSpacing(6)
        self.img = QLabel()
        self.img.setMinimumSize(240, 170)
        self.img.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)   # la imagen no ensancha su columna
        self.img.setFixedHeight(230)
        self.img.setAlignment(Qt.AlignCenter)
        self._path = ""
        self.img.setStyleSheet(f"background: {T.SURFACE_3}; border-radius: 8px;")
        self.set_image(m.get("image", ""))
        self.check = TileCheck(self.img)
        self.check.setChecked(checked)
        self.check.setToolTip("Ponerla en la lámina")
        self.check.move(10, 10)
        self.check.toggled.connect(lambda on: self.toggled.emit(m["id"], on))
        v.addWidget(self.img)
        name, _cat, source = MK.KINDS[m["kind"]]
        extra = source
        if m["kind"] in MK.TINTED:
            extra = f"{'Logotipo negativo' if m.get('logo') == 'negativo' else 'Logotipo principal'} · " \
                    f"{MK.color_name(b, m.get('color', ''))}"
        if MK.state(b, m) == "stale":
            extra = "⚠ La marca ha cambiado · " + extra
        if m.get("status") == "approved":
            extra = "Aprobada · " + extra
        lab = QLabel(f"<b>{name}</b>  <span style='color:{T.MUTED}'>{extra}</span>")
        lab.setWordWrap(True)
        v.addWidget(lab)

    def set_image(self, path: str) -> None:
        self._path = path
        if path and os.path.exists(path):
            w, h = max(240, self.img.width()), self.img.height()
            self.img.setPixmap(labeled_pixmap(path, w, h))
        else:
            self.img.setText("Pintando…")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self._path:
            self.set_image(self._path)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.opened.emit(self.m["id"])


class MockupsSection(QStackedWidget):
    """La sección. `set_brand(b)` al cambiar de marca o al entrar."""

    def __init__(self, cfg_dir: str, view=None, renderer=None):
        super().__init__()
        self.cfg = cfg_dir
        self.view = view
        self.render = renderer or Renderer()
        self.b = None
        self.items: list[dict] = []
        self.picked: list[str] = []
        self.filter = ""
        self.cur = None
        self._queue: list[str] = []
        self._timer = QTimer(self, singleShot=True, interval=30, timeout=self._paint_next)
        self.ask_save = self._ask_save          # sustituibles en pruebas
        self.ask_open = self._ask_open
        self._grid_page()
        self._piece_page()
        self._sheet_page()
        self._compare_page()

    # ---------------------------------------------------------------- datos
    def set_brand(self, b: dict | None) -> None:
        self.b = BS.load(self.cfg, b["id"]) if b else None
        if self.b is None:
            self.items = []
            self.fill_grid()
            return
        self.items = MK.ensure_defaults(self.cfg, self.b)
        self.picked = [m["id"] for m in self.items if m["kind"] in ("card", "mug", "bag", "tshirt")][:4] \
            if not self.picked else [i for i in self.picked if any(m["id"] == i for m in self.items)]
        self.fill_grid()
        self.setCurrentIndex(0)
        self._paint_missing()

    def item(self, mid: str) -> dict | None:
        return next((m for m in self.items if m["id"] == mid), None)

    def _store(self) -> None:
        MK.save(self.cfg, self.b["id"], self.items)

    def _paint_missing(self) -> None:
        """Pinta las que aún no tienen imagen (nuevas), una a una sin parar la ventana. Las de una marca anterior no:
        nada se actualiza solo."""
        self._queue = [m["id"] for m in self.items if MK.state(self.b, m) == "none"]
        if self._queue and self.render.ok():
            self._timer.start()
        elif self._queue:
            self.grid_note.setText("No se pueden pintar las maquetas en este equipo: " + self.render.err)
            for t in self.findChildren(Tile):
                if not t._path:
                    t.img.setText("Sin imagen")

    def _paint_next(self) -> None:
        if not self._queue or self.b is None:
            return
        mid = self._queue.pop(0)
        m = self.item(mid)
        if m is not None:
            self._make(m, THUMB)
            self.fill_grid()
        if self._queue:
            self._timer.start()

    def _make(self, m: dict, size) -> dict:
        img = self.render(self.cfg, self.b, m, size)
        if img is None:
            return m
        os.makedirs(MK.folder(self.cfg, self.b["id"]), exist_ok=True)
        path = os.path.join(MK.folder(self.cfg, self.b["id"]), f"{m['id']}.png")
        img.save(path)
        m.update(image=path, fp=BM.fingerprint(self.b), palette=BM.palette(self.b))
        self._store()
        return m

    # ---------------------------------------------------------------- 1 · elegir la pieza
    def _grid_page(self) -> None:
        pg = VK.Page("Mockups", "Tu marca puesta sobre cosas de verdad, para enseñarla.")
        self.b_sheet = pg.primary("Hacer una lámina ›", "image")
        self.b_sheet.clicked.connect(self.open_sheet)
        self.warn = QFrame()
        self.warn.setObjectName("mkBox")
        self.warn.setStyleSheet(_box(T.WARN))
        wl = QHBoxLayout(self.warn)
        self.warn_text = QLabel()
        self.warn_text.setWordWrap(True)
        wl.addWidget(self.warn_text, 1)
        keep = VK.button("Dejarlas como están", "flat")
        keep.clicked.connect(self.keep_all)
        self.b_compare = VK.button("Ver cómo quedarían", "ghost")
        self.b_compare.clicked.connect(self.open_compare)
        wl.addWidget(keep)
        wl.addWidget(self.b_compare)
        pg.add(self.warn)
        chips = QHBoxLayout()
        self.chip_group = QButtonGroup(self)
        self.chips = {}
        for key in ("",) + MK.CATEGORIES:
            c = QPushButton(key or "Todas")
            c.setObjectName("chip")
            c.setCheckable(True)
            c.setChecked(key == "")
            c.clicked.connect(lambda _c=False, k=key: self.set_filter(k))
            self.chip_group.addButton(c)
            self.chips[key] = c
            chips.addWidget(c)
        chips.addStretch(1)
        pg.add(chips)
        self.grid = QGridLayout()
        self.grid.setSpacing(14)
        for c in range(3):
            self.grid.setColumnStretch(c, 1)                  # tres columnas iguales
        pg.add(self.grid)
        self.grid_note = VK.note("Pulsa una pieza para cambiarla, o marca varias para ponerlas juntas.", "faint")
        pg.add(self.grid_note)
        self.grid_page = pg
        self.addWidget(pg)

    def set_filter(self, key: str) -> None:
        self.filter = key
        self.fill_grid()

    def fill_grid(self) -> None:
        VK.clear_layout(self.grid)
        b = self.b
        self.warn.hide()
        if b is None:
            return
        for key, c in self.chips.items():
            n = sum(1 for m in self.items if not key or MK.KINDS[m["kind"]][1] == key)
            c.setText(f"{key or 'Todas'}  {n}")
        shown = [m for m in self.items if not self.filter or MK.KINDS[m["kind"]][1] == self.filter]
        for i, m in enumerate(shown):
            t = Tile(b, m, m["id"] in self.picked)
            t.opened.connect(self.open_piece)
            t.toggled.connect(self._toggle)
            self.grid.addWidget(t, i // 3, i % 3)
        ch = MK.changes(b, self.items)
        if ch["stale"]:
            sw = "  ".join(f"<span style='color:{a}'>■</span> › <span style='color:{z}'>■</span>"
                           for a, z in ch["colors"][:3])
            self.warn_text.setText(f"<b style='color:{T.WARN}'>Tu marca ha cambiado desde que hiciste estas "
                                   f"maquetas</b><br>{sw}{'  y los logotipos' if ch['logos'] else ''}"
                                   f" · {len(ch['stale'])} maqueta{'s' if len(ch['stale']) != 1 else ''}. "
                                   "Nada se actualiza solo.")
            self.b_compare.setText(f"Ver cómo quedarían las {len(ch['stale'])}" if len(ch["stale"]) > 1
                                   else "Ver cómo quedaría")
            self.warn.show()
        self.b_sheet.setText(f"Hacer una lámina con {len(self.picked)} ›")
        self.b_sheet.setEnabled(bool(self.picked))

    def _toggle(self, mid: str, on: bool) -> None:
        if on and mid not in self.picked:
            self.picked.append(mid)
        elif not on and mid in self.picked:
            self.picked.remove(mid)
        self.b_sheet.setText(f"Hacer una lámina con {len(self.picked)} ›")
        self.b_sheet.setEnabled(bool(self.picked))

    def keep_all(self) -> None:
        """«Dejarlas como están»: no cambia nada; apunta que esta marca ya se vio para no volver a avisar."""
        fp = BM.fingerprint(self.b)
        for m in self.items:
            if MK.state(self.b, m) == "stale":
                m["fp"] = fp
                m["kept"] = True
        self._store()
        self.fill_grid()

    # ---------------------------------------------------------------- 2 y 3 · una pieza
    def _piece_page(self) -> None:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(28, 20, 28, 20)
        top = QHBoxLayout()
        back = VK.button("‹ Todas las piezas", "ghost")
        back.clicked.connect(lambda: (self.fill_grid(), self.setCurrentIndex(0)))
        top.addWidget(back)
        self.p_title = QLabel()
        self.p_title.setObjectName("h1")
        top.addWidget(self.p_title)
        top.addStretch(1)
        v.addLayout(top)
        row = QHBoxLayout()
        row.setSpacing(16)
        left = QVBoxLayout()
        self.p_img = QLabel()
        self.p_img.setAlignment(Qt.AlignCenter)
        self.p_img.setMinimumSize(360, 200)
        self.p_img.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.p_img.setStyleSheet(f"background: {T.SURFACE_3}; border-radius: 10px;")
        left.addWidget(self.p_img, 1)
        angles = QHBoxLayout()
        angles.addStretch(1)
        self.angle_group = QButtonGroup(self)
        for key, word in (("turn", "Girar"), ("front", "Frente"), ("side", "De lado"), ("close", "De cerca")):
            c = QPushButton(word)
            c.setObjectName("chip")
            c.setCheckable(True)
            c.setChecked(key == "turn")
            c.clicked.connect(lambda _c=False, k=key: self.show_angle(k))
            self.angle_group.addButton(c)
            angles.addWidget(c)
        left.addLayout(angles)
        self.p_hint = VK.note("El logotipo se elige solo según el fondo, con lo que dice tu marca. Puedes cambiarlo.",
                              "faint")
        left.addWidget(self.p_hint)
        row.addLayout(left, 3)
        right = QVBoxLayout()
        right.setSpacing(10)
        card = VK.Card("Qué se pone")
        self.p_logo = QComboBox()
        self.p_logo.addItem("El que toca para el fondo", "auto")
        self.p_logo.addItem("Principal", "principal")
        self.p_logo.addItem("Negativo", "negativo")
        self.p_logo.activated.connect(lambda _i: self.set_value("logo", self.p_logo.currentData()))
        card.add(QLabel("Logotipo"))
        card.add(self.p_logo)
        self.p_colors_lab = QLabel("Color")
        card.add(self.p_colors_lab)
        self.p_colors = QHBoxLayout()
        card.add(self.p_colors)
        form = QGridLayout()
        self.p_width = QDoubleSpinBox()
        self.p_width.setRange(5, 400)
        self.p_width.setSuffix(" mm")
        self.p_width.setDecimals(0)
        self.p_width.editingFinished.connect(lambda: self.set_value("width", self.p_width.value()))
        self.p_place = QComboBox()
        for k, t in MK.PLACES.items():
            self.p_place.addItem(t, k)
        self.p_place.activated.connect(lambda _i: self.set_value("place", self.p_place.currentData()))
        self.p_bg = QComboBox()
        for k, (t, _c) in MK.BACKGROUNDS.items():
            self.p_bg.addItem(t, k)
        self.p_bg.activated.connect(lambda _i: self.set_value("bg", self.p_bg.currentData()))
        for r, (lab, w2) in enumerate((("Ancho", self.p_width), ("Sitio", self.p_place), ("Fondo", self.p_bg))):
            form.addWidget(VK.note(lab, "muted"), r, 0)
            form.addWidget(w2, r, 1)
        self.p_form_widgets = (self.p_width, self.p_place)
        card.add(form)
        right.addWidget(card)
        self.p_fit = QFrame()
        self.p_fit.setObjectName("mkBox")
        fl = QVBoxLayout(self.p_fit)
        self.p_fit_title = QLabel()
        self.p_fit_title.setObjectName("cardTitle")
        self.p_fit_text = QLabel()
        self.p_fit_text.setWordWrap(True)
        fl.addWidget(self.p_fit_title)
        fl.addWidget(self.p_fit_text)
        self.p_fixes = QVBoxLayout()
        fl.addLayout(self.p_fixes)
        right.addWidget(self.p_fit)
        self.p_save = VK.button("Guardar imagen…", "primary", "export")
        self.p_save.clicked.connect(self.save_dialog)
        self.p_render = VK.button("Llevar a RENDER", "ghost", "part3d")
        self.p_render.setToolTip("Va la pieza en 3D con el logotipo puesto. Allí cambias luces, materiales y fondo, y "
                                 "haces la foto final.")
        self.p_render.clicked.connect(self.to_render)
        self.p_approve = VK.button("Marcar como aprobada", "flat")
        self.p_approve.clicked.connect(self.toggle_approved)
        right.addWidget(self.p_save)
        right.addWidget(self.p_render)
        right.addWidget(self.p_approve)
        self.p_make = VK.Card("Para fabricarlo de verdad")
        self.p_make.add(VK.note("Una maqueta no sirve para imprimir.", "faint"))
        self.p_make_open = VK.button("", "ghost")
        self.p_make_open.clicked.connect(lambda: self.open_real())
        self.p_make.add(self.p_make_open)
        right.addWidget(self.p_make)
        right.addStretch(1)
        col = QWidget()                      # en una pantalla baja se desplaza; antes se aplastaban los controles
        col.setLayout(right)
        right.setContentsMargins(0, 0, 6, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setMinimumWidth(300)
        scroll.setWidget(col)
        row.addWidget(scroll, 2)
        v.addLayout(row, 1)
        self.p_others = QLabel()
        self.p_others.setWordWrap(True)
        v.addWidget(self.p_others)
        self.addWidget(w)

    def open_piece(self, mid: str) -> None:
        self.cur = self.item(mid)
        if self.cur is None:
            return
        self.setCurrentIndex(1)
        self.fill_piece()
        self.repaint_piece()

    def fill_piece(self) -> None:
        m, b = self.cur, self.b
        self.p_title.setText(MK.KINDS[m["kind"]][0])
        tinted = m["kind"] in MK.TINTED
        for w in (self.p_logo, self.p_colors_lab) + self.p_form_widgets:
            w.setEnabled(tinted)
        self.p_logo.setCurrentIndex(max(0, self.p_logo.findData(m.get("logo", "auto"))))
        self.p_width.setValue(float(m.get("width") or 0))
        self.p_place.setCurrentIndex(max(0, self.p_place.findData(m.get("place", "center"))))
        self.p_bg.setCurrentIndex(max(0, self.p_bg.findData(m.get("bg", "neutral"))))
        lg = MK.logo_of(b, dict(m, logo="auto")) if tinted else None
        name = "" if lg is None else " · negativo" if lg["background"] == "dark" else " · principal"
        self.p_logo.setItemText(0, "El que toca para el fondo" + name)
        self.p_make.setVisible(m["kind"] in MAKE)
        where, text = MAKE.get(m["kind"], ("", ""))
        used = MK.logo_of(b, m) if where == "logos" else None
        if where == "logos" and not str((used or {"asset": {}})["asset"].get("path", "")).lower().endswith((".svg", ".pfvector")):
            text = "Abrir el logotipo" if used else "Ir a Logotipos"      # una imagen no se abre en VECTOR
        self.p_make_open.setText(text)
        VK.clear_layout(self.p_colors)
        if tinted:
            pal = BM.palette(b)
            for c in pal + ([] if any(x.upper()[:7] == "#FFFFFF" for x in pal) else ["#FFFFFF"]):
                sw = ColorButton(c, c.lower() == (m.get("color") or "").lower())
                sw.setToolTip(MK.color_name(b, c))
                sw.clicked.connect(lambda _c=False, c=c: self.set_value("color", c))
                self.p_colors.addWidget(sw)
            self.p_colors.addStretch(1)
        self.p_colors_lab.setText(f"Color de la {MK.KINDS[m['kind']][0].lower()} · de tu paleta" if tinted else "")
        iss = MK.issues(b, m)
        bad = next((x for x in iss if x["kind"] == "contrast"), None)
        VK.clear_layout(self.p_fixes)
        if bad is None:
            self.p_fit.setStyleSheet(_box(T.OK))
            self.p_fit_title.setText("Se lee bien")
            self.p_fit_title.setStyleSheet(f"color: {T.OK};")
            self.p_fit_text.setText(MK.fit(b, m)["text"].replace("Se lee bien · ", ""))
        else:
            self.p_fit.setStyleSheet(_box(T.DANGER))
            self.p_fit_title.setText("Algo no va bien")
            self.p_fit_title.setStyleSheet(f"color: {T.DANGER};")
            self.p_fit_text.setText(bad["text"])
            for fx in bad["fixes"]:
                b2 = VK.button(fx["text"], "ghost")
                b2.clicked.connect(lambda _c=False, s=fx["set"]: self.set_many(s))
                self.p_fixes.addWidget(b2)
            keep = VK.button("Dejarlo así", "flat")
            keep.setToolTip("Se avisa, pero no se impide")
            keep.clicked.connect(lambda: self.p_fit.hide())
            self.p_fixes.addWidget(keep)
        self.p_fit.show()
        others = [x["text"] for x in iss if x["kind"] != "contrast"]
        self.p_others.setText(("<span style='color:%s'>OTROS AVISOS</span>  " % T.WARN + "  ·  ".join(others))
                              if others else "")
        self.p_approve.setText("Quitar «aprobada»" if m.get("status") == "approved" else "Marcar como aprobada")

    def set_value(self, key: str, value) -> None:
        self.set_many({key: value})

    def set_many(self, values: dict) -> None:
        m = self.cur
        if m is None:
            return
        if m.get("status") == "approved":       # una aprobada no se toca: se trabaja en una copia en borrador
            import copy
            import uuid
            m = dict(copy.deepcopy(m), id=uuid.uuid4().hex[:10], status="draft", replaces=m["id"], image="")
            self.items.append(m)
            self.cur = m
        m.update(values)
        self._store()
        self.fill_piece()
        self.repaint_piece()

    def repaint_piece(self, angle: str = "turn") -> None:
        m = self.cur
        img = self.render(self.cfg, self.b, m, BIG, angle) if self.render.ok() else None
        if img is not None and angle == "turn":
            path = os.path.join(MK.folder(self.cfg, self.b["id"]), f"{m['id']}.png")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            img.scaled(THUMB[0], THUMB[1], Qt.KeepAspectRatio, Qt.SmoothTransformation).save(path)
            m.update(image=path, fp=BM.fingerprint(self.b), palette=BM.palette(self.b))
            m.pop("kept", None)
            self._store()
        self._big = img
        if img is None:
            self.p_img.setText("No se pueden pintar las maquetas en este equipo: " + self.render.err
                               if not self.render.ok() else "")
            return
        self.p_img.setPixmap(QPixmap.fromImage(MK.label(img)).scaled(self.p_img.size(), Qt.KeepAspectRatio,
                                                                     Qt.SmoothTransformation))

    def show_angle(self, angle: str) -> None:
        if self.cur is not None:
            self.repaint_piece(angle)

    def toggle_approved(self) -> None:
        if self.cur is not None:
            self.cur["status"] = "draft" if self.cur.get("status") == "approved" else "approved"
            self._store()
            self.fill_piece()

    # ---------------------------------------------------------------- 6 · guardar y RENDER
    def open_real(self) -> None:
        """Una maqueta no se fabrica: lleva a donde está lo de verdad (el diseño, la prenda o el logotipo)."""
        v, m = self.view, self.cur
        if v is None or m is None or m["kind"] not in MAKE:
            return
        where = MAKE[m["kind"]][0]
        if where == "fashion":
            sh = v.window()
            if hasattr(sh, "switch"):
                sh.switch("fashion")
        elif where == "applications":
            v.frame.go("applications")
            app = next((g for g in reversed(self.b.get("applications") or []) if g.get("kind") == m["kind"]
                        and os.path.isfile((g.get("target") or {}).get("path", ""))), None)
            if app is not None:                 # sin ella, se queda en Aplicaciones, que es donde se crea
                v._fill_apps(app["id"])
                v.open_app()
        else:
            lg = MK.logo_of(self.b, m)
            v.frame.go("logos")
            if lg is not None:
                v._fill_logos(lg["id"])
                v.edit_logo()

    def _ask_save(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Guardar imagen")
        v = QVBoxLayout(dlg)
        group = QButtonGroup(dlg)
        for i, (k, (w, h)) in enumerate(SAVE_SIZES.items()):
            r = QRadioButton(f"{k} · {w} × {h} px · PNG")
            r.setProperty("k", k)
            r.setChecked(k == "Grande")
            group.addButton(r, i)
            v.addWidget(r)
        lab = QCheckBox("Poner el rótulo «Simulación»")
        lab.setChecked(True)
        v.addWidget(lab)
        v.addWidget(VK.note("En el programa el rótulo se ve siempre. En la imagen guardada lo puedes quitar.", "faint"))
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        v.addWidget(bb)
        if dlg.exec() != QDialog.Accepted:
            return None
        path, _ = QFileDialog.getSaveFileName(self, "Guardar imagen", f"{self.b['name']} - "
                                              f"{MK.KINDS[self.cur['kind']][0]}.png", "PNG (*.png)")
        return (path, SAVE_SIZES[group.checkedButton().property("k")], lab.isChecked()) if path else None

    def save_dialog(self) -> str | None:
        ans = self.ask_save()
        if not ans or self.cur is None:
            return None
        path, size, with_label = ans
        img = self.render(self.cfg, self.b, self.cur, size)
        if img is None:
            return None
        return MK.save_image(img, path, with_label)

    def to_render(self) -> str | None:
        """La escena a RENDER (GLB en la carpeta de las maquetas), con vuelta a Brand Studio."""
        if self.cur is None:
            return None
        from render3d import scene_glb
        sc, _view = MK.scene(self.cfg, self.b, self.cur)
        path = os.path.join(MK.folder(self.cfg, self.b["id"]), f"{self.cur['id']}.glb")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        scene_glb.export(path, sc, f"{self.b['name']} · {MK.KINDS[self.cur['kind']][0]}")
        sh = self.view.window() if self.view is not None else None
        if sh is not None and hasattr(sh, "open_in"):
            sh.open_in("render", path, "ws:brand", True)
        return path

    # ---------------------------------------------------------------- 4 · lámina
    def _sheet_page(self) -> None:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(28, 20, 28, 20)
        top = QHBoxLayout()
        back = VK.button("‹ Mockups", "ghost")
        back.clicked.connect(lambda: (self.fill_grid(), self.setCurrentIndex(0)))
        top.addWidget(back)
        t = QLabel("Lámina de presentación")
        t.setObjectName("h1")
        top.addWidget(t)
        top.addStretch(1)
        v.addLayout(top)
        row = QHBoxLayout()
        self.s_img = QLabel()
        self.s_img.setAlignment(Qt.AlignCenter)
        self.s_img.setMinimumSize(360, 200)
        self.s_img.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        row.addWidget(self.s_img, 3)
        right = VK.Card("")
        self.s_name = QLabel()
        self.s_name.setObjectName("cardTitle")
        right.add(self.s_name)
        right.add(VK.note("Reparto", "muted"))
        lays = QHBoxLayout()
        self.layout_group = QButtonGroup(self)
        for k, word in LAYOUT_NAMES.items():
            c = QPushButton(word)
            c.setObjectName("chip")
            c.setCheckable(True)
            c.setChecked(k == "a")
            c.setProperty("k", k)
            c.clicked.connect(self.paint_sheet)
            self.layout_group.addButton(c)
            lays.addWidget(c)
        right.add(lays)
        right.add(VK.note("Piezas · arrastra para ordenarlas", "muted"))
        self.s_list = QListWidget()
        self.s_list.setDragDropMode(QListWidget.InternalMove)
        self.s_list.setIconSize(QSize(48, 36))
        self.s_list.model().rowsMoved.connect(lambda *_a: self._sheet_reordered())
        self.s_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.s_list.customContextMenuRequested.connect(self._sheet_menu)
        right.add(self.s_list)
        add = VK.button("+ Añadir pieza", "flat")
        add.clicked.connect(self._sheet_add)
        right.add(add)
        self.s_size = QComboBox()
        for k in SHEET_SIZES:
            self.s_size.addItem(k)
        self.s_size.activated.connect(lambda _i: self.paint_sheet())
        right.add(self.s_size)
        self.s_text = QCheckBox("Nombre, frase y colores")
        self.s_text.setChecked(True)
        self.s_text.toggled.connect(lambda _on: self.paint_sheet())
        self.s_label = QCheckBox("Poner el rótulo «Simulación» al guardar")
        self.s_label.setChecked(True)
        right.add(self.s_text)
        right.add(self.s_label)
        save = VK.button("Guardar PNG o PDF…", "primary", "export")
        save.clicked.connect(self.save_sheet)
        right.add(save)
        cont = VK.button("Seguir en GRAPHICS", "ghost", "graphics")
        cont.clicked.connect(self.sheet_to_graphics)
        right.add(cont)
        right.add(VK.note("En GRAPHICS se abre como un diseño normal: cambias textos, añades páginas o la mandas al "
                          "cliente.", "faint"))
        row.addWidget(right, 2)
        v.addLayout(row, 1)
        self.addWidget(w)

    def open_sheet(self) -> None:
        self.setCurrentIndex(2)
        self.s_name.setText(self.b["name"] if self.b else "")
        self._fill_sheet_list()
        self.paint_sheet()

    def _fill_sheet_list(self) -> None:
        self.s_list.clear()
        for mid in self.picked:
            m = self.item(mid)
            if m is None:
                continue
            it = QListWidgetItem(MK.KINDS[m["kind"]][0])
            if m.get("image") and os.path.exists(m["image"]):
                it.setIcon(QPixmap(m["image"]).scaled(48, 36, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
            it.setData(Qt.UserRole, mid)
            self.s_list.addItem(it)

    def _sheet_reordered(self) -> None:
        self.picked = [self.s_list.item(i).data(Qt.UserRole) for i in range(self.s_list.count())]
        self.paint_sheet()

    def _sheet_menu(self, pos) -> None:
        it = self.s_list.itemAt(pos)
        if it is None:
            return
        menu = QMenu(self)
        a = menu.addAction("Quitar de la lámina")
        if menu.exec(self.s_list.mapToGlobal(pos)) is a:
            self.picked.remove(it.data(Qt.UserRole))
            self._fill_sheet_list()
            self.paint_sheet()

    def _sheet_add(self) -> None:
        menu = QMenu(self)
        for m in self.items:
            if m["id"] not in self.picked:
                menu.addAction(MK.KINDS[m["kind"]][0]).setData(m["id"])
        from PySide6.QtGui import QCursor
        a = menu.exec(QCursor.pos())
        if a is not None:
            self.picked.append(a.data())
            self._fill_sheet_list()
            self.paint_sheet()

    def _layout_key(self) -> str:
        btn = self.layout_group.checkedButton()
        return btn.property("k") if btn else "a"

    def _sheet_images(self):
        return [QImage(m["image"]) for m in (self.item(i) for i in self.picked) if m and m.get("image")]

    def sheet_image(self, for_save: bool = False):
        size = SHEET_SIZES[self.s_size.currentText()] if for_save else (1400, 990)
        return MK.sheet(self.b, self._sheet_images(), self._layout_key(), size, self.s_text.isChecked(),
                        with_label=(self.s_label.isChecked() if for_save else True))

    def paint_sheet(self) -> None:
        if self.b is None:
            return
        img = self.sheet_image()
        self.s_img.setPixmap(QPixmap.fromImage(img).scaled(self.s_img.size(), Qt.KeepAspectRatio,
                                                           Qt.SmoothTransformation))

    def _ask_open(self, name: str) -> str:
        path, _ = QFileDialog.getSaveFileName(self, "Guardar la lámina", name, "PNG (*.png);;PDF (*.pdf)")
        return path

    def save_sheet(self) -> str | None:
        path = self.ask_open(f"{self.b['name']} - lámina.png")
        if not path:
            return None
        img = self.sheet_image(for_save=True)
        if path.lower().endswith(".pdf"):
            from PySide6.QtCore import QMarginsF, QRectF, QSizeF
            from PySide6.QtGui import QPageLayout, QPageSize, QPainter, QPdfWriter
            base, n = path[:-4], 2
            while os.path.exists(path):
                path = f"{base}-{n}.pdf"
                n += 1
            pw = QPdfWriter(path)
            pw.setResolution(300)
            w_pt, h_pt = img.width() * 72 / 300, img.height() * 72 / 300
            pw.setPageLayout(QPageLayout(QPageSize(QSizeF(min(w_pt, h_pt), max(w_pt, h_pt)), QPageSize.Point),
                                         QPageLayout.Landscape if w_pt > h_pt else QPageLayout.Portrait,
                                         QMarginsF()))
            p = QPainter(pw)
            p.drawImage(QRectF(0, 0, pw.width(), pw.height()), img)
            p.end()
            return path
        return MK.save_image(img, path, with_label=False)    # el rótulo ya va (o no) según la casilla

    def sheet_to_graphics(self) -> str | None:
        """La lámina como diseño de GRAPHICS (en sus diseños) y abierta allí con vuelta."""
        import graphics_engine as G
        paths = [m["image"] for m in (self.item(i) for i in self.picked) if m and m.get("image")]
        d = MK.sheet_design(self.cfg, self.b, paths, self._layout_key(), self.s_text.isChecked())
        path = G.save(d, G.designs_dir(self.cfg))
        sh = self.view.window() if self.view is not None else None
        if sh is not None and hasattr(sh, "open_in"):
            sh.open_in("graphics", path, "ws:brand", True)
        return path

    # ---------------------------------------------------------------- 5 · cuando cambia la marca
    def _compare_page(self) -> None:
        pg = VK.Page("Mockups", "Así quedarían con la marca de ahora. Todavía no se ha cambiado nada.")
        self.c_update = pg.primary("Actualizar", "refresh")
        self.c_update.clicked.connect(self.update_stale)
        keep = pg.ghost("Dejarlas como están")
        keep.clicked.connect(lambda: (self.keep_all(), self.setCurrentIndex(0)))
        self.c_grid = QGridLayout()
        self.c_grid.setSpacing(12)
        pg.add(self.c_grid)
        pg.add(VK.note("Nada se actualiza solo. Las imágenes que ya guardaste no cambian. Una aprobada tampoco: se hace "
                       "una copia nueva en borrador.", "muted"))
        self.compare_page = pg
        self.addWidget(pg)

    def open_compare(self) -> None:
        stale = [m for m in self.items if MK.state(self.b, m) == "stale"]
        VK.clear_layout(self.c_grid)
        for i, m in enumerate(stale):
            box = QFrame()
            box.setObjectName("wsCard")
            h = QHBoxLayout(box)
            old = QLabel()
            old.setPixmap(labeled_pixmap(m["image"], 220, 150))
            new = QLabel()
            img = self.render(self.cfg, self.b, MK.remap(self.b, m), THUMB) if self.render.ok() else None
            if img is not None:
                new.setPixmap(labeled_pixmap(img, 220, 150))
            else:
                new.setText("—")
            h.addWidget(old)
            h.addWidget(QLabel("›"))
            h.addWidget(new)
            col = QVBoxLayout()
            col.addWidget(box)
            col.addWidget(VK.note(f"{MK.KINDS[m['kind']][0]} · antes › después", "faint"))
            self.c_grid.addLayout(col, i // 2, i % 2)
        self.c_update.setText(f"Actualizar las {len(stale)}" if len(stale) != 1 else "Actualizar la maqueta")
        self.setCurrentIndex(3)

    def update_stale(self) -> None:
        ids = [m["id"] for m in self.items if MK.state(self.b, m) == "stale"]
        out = []
        for m in self.items:
            if m["id"] not in ids:
                out.append(m)
                continue
            if m.get("status") == "approved":       # la aprobada se queda como está; sale una copia en borrador
                import copy
                import uuid
                new = dict(copy.deepcopy(m), id=uuid.uuid4().hex[:10], status="draft", replaces=m["id"], image="")
                m["superseded"] = new["id"]
                out += [m, new]
                continue
            out.append(m)
        self.items = out
        for i, m in enumerate(self.items):
            if (m["id"] in ids and not m.get("superseded")) or (m.get("replaces") in ids and not m.get("image")):
                self.items[i] = m = MK.remap(self.b, m)
                self._make(m, THUMB)
        self._store()
        self.fill_grid()
        self.setCurrentIndex(0)
