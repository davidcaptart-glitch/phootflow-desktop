"""FOOD STUDIO (Comida): la ventana del espacio (Qt), lámina aprobada D-360 «Comida», seis pantallas.

- Panel: las cartas guardadas, cómo va cada una y «La carta» (los platos y la carta completa en FLOW, `food.menu_view`).
- Fotos: las fotos de los platos (por referencia: el original nunca cambia).
- Mejorar: 1 «De una foto normal…» (seis propuestas con antes y después), 2 «¿Cuánto?» (suave, recomendado o fuerte, y
  lo que no tiene arreglo), 3 «Limpiar el plato» (tú decides qué se quita) y 4 «Fondo» (el tuyo u otro).
- Entrega: 5 «Un recorte para cada sitio» (carta, redes, historia y web) y 6 «Entrega» (guardar todo y las plantillas
  de GRAPHICS).

La lógica está en food/model, enhance, crops y deliver (sin Qt). Nunca se añade comida.
"""
from __future__ import annotations

import copy
import json
import os
import time

from PySide6.QtCore import QCoreApplication, QItemSelectionModel, QPointF, QRectF, QSettings, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (QCheckBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QInputDialog, QLabel,
                               QListWidget, QListWidgetItem, QMenu, QMessageBox, QSizePolicy, QSlider,
                               QStackedWidget, QToolButton, QVBoxLayout, QWidget)

import flow_history as FH
import food.crops as FC
import food.deliver as FD
import food.enhance as FE
import food.model as FM
import food.menu_view as FMV
import food.store as FS
import icons as I
import theme as T
import ui as UI
import workspaces.space_help as SHELP
from workspaces import photo_sessions as PS
from workspaces import view_kit as VK
from workspaces.photo_grid import Ask, PhotoGrid
from textos import claro

APP = "PhootFlow"
TITLE = "FOOD STUDIO"
IMG_EXT = "Fotos (*.jpg *.jpeg *.png *.tif *.tiff *.webp *.heic *.arw *.nef *.cr2 *.cr3 *.dng *.raf *.orf *.rw2)"
STEP_ICON = {"clean": "wand", "light": "sun", "color": "palette", "texture": "detail", "background": "image",
             "straighten": "refresh"}
SAVED = {"changed": "cambiada: guárdala otra vez", "gone": "faltan sus archivos: guárdala otra vez"}
VIEW_PX = 1000            # vista grande
CARD_PX = 420             # tarjetas (niveles, fondos, recortes)


def note(text: str, kind: str = "muted") -> QLabel:
    """`VK.note` con «ok» (lo comprobado, en el verde de theme.py)."""
    if kind != "ok":
        return VK.note(text, kind)
    lab = VK.note(text, "muted")
    lab.setStyleSheet(f"color: {T.OK};")
    return lab


def _n(n: int, one: str) -> str:
    return f"{n} {one}" if n == 1 else f"{n} {one}s"


def _qimage(rgb8) -> QImage:
    h, w = rgb8.shape[:2]
    return QImage(rgb8.data, w, h, 3 * w, QImage.Format_RGB888).copy()


class _Job(QThread):
    """Una cuenta en un hilo; `done(gen, resultado)` o `failed(gen, texto)`."""
    done = Signal(int, object)
    failed = Signal(int, str)
    step = Signal(object)

    def __init__(self, gen, fn, parent=None):
        super().__init__(parent)
        self.gen, self.fn = gen, fn

    def run(self):
        try:
            self.done.emit(self.gen, self.fn())
        except Exception as e:  # noqa: BLE001 - se enseña en la ventana
            self.failed.emit(self.gen, claro(e))


# ------------------------------------------------------------------ piezas
class Picture(QLabel):
    """Una imagen que se ajusta a su sitio."""

    def __init__(self, min_w=120, min_h=90):
        super().__init__()
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(min_w, min_h)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._pm: QPixmap | None = None

    def set_image(self, img: QImage | None) -> None:
        self._pm = QPixmap.fromImage(img) if img is not None else None
        self._fit()

    def _fit(self):
        if self._pm is None:
            self.setText("…")
            return
        self.setPixmap(self._pm.scaled(max(1, self.width() - 2), max(1, self.height() - 2), Qt.KeepAspectRatio,
                                       Qt.SmoothTransformation))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self._pm is not None:
            self._fit()


class Compare(QWidget):
    """Antes y después con una línea que se arrastra (lámina, paso 1)."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(320, 240)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.before: QImage | None = None
        self.after: QImage | None = None
        self.split = 0.5

    def set_images(self, before: QImage | None, after: QImage | None) -> None:
        self.before, self.after = before, after
        self.update()

    def _rect(self) -> QRectF:
        img = self.after or self.before
        if img is None:
            return QRectF()
        f = min(self.width() / img.width(), self.height() / img.height())
        w, h = img.width() * f, img.height() * f
        return QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)

    def _move(self, x):
        r = self._rect()
        if r.width() > 0:
            self.split = min(1.0, max(0.0, (x - r.x()) / r.width()))
            self.update()

    def mousePressEvent(self, e):
        self._move(e.position().x())

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            self._move(e.position().x())

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = self._rect()
        if r.isEmpty():
            p.setPen(QColor(T.MUTED))
            p.drawText(self.rect(), Qt.AlignCenter, "Elige una foto")
            return
        if self.after is not None:
            p.drawImage(r, self.after)
        if self.before is not None:
            x = r.x() + r.width() * self.split
            p.save()
            p.setClipRect(QRectF(r.x(), r.y(), x - r.x(), r.height()))
            p.drawImage(r, self.before)
            p.restore()
            p.setPen(QPen(QColor(T.WHITE), 2))
            p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
            p.setBrush(QColor(T.SURFACE))
            p.drawEllipse(QPointF(x, r.center().y()), 11, 11)
            p.drawText(QRectF(x - 11, r.center().y() - 11, 22, 22), Qt.AlignCenter, "‹›")
        for txt, left in (("Antes", True), ("Después", False)):
            fm = p.fontMetrics()
            w = fm.horizontalAdvance(txt) + 14
            box = QRectF(r.x() + 8 if left else r.right() - w - 8, r.y() + 8, w, 20)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 150))
            p.drawRoundedRect(box, 4, 4)
            p.setPen(QColor(T.WHITE))                    # siempre sobre el recuadro oscuro, también de día
            p.drawText(box, Qt.AlignCenter, txt)


class SpotView(QWidget):
    """«Limpiar el plato»: lo encontrado en círculos. Tocar uno lo deja (o lo vuelve a quitar); tocar la foto añade otro."""
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.setMinimumSize(320, 240)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.img: QImage | None = None
        self.spots: list[dict] = []

    def set_data(self, img: QImage | None, spots: list[dict]) -> None:
        self.img, self.spots = img, spots
        self.update()

    def _rect(self) -> QRectF:
        if self.img is None:
            return QRectF()
        f = min(self.width() / self.img.width(), self.height() / self.img.height())
        w, h = self.img.width() * f, self.img.height() * f
        return QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)

    def click(self, u: float, v: float) -> None:
        """Clic en (u, v) de la foto: un círculo cambia de «quitar» a «dejar»; fuera de todos, se añade uno."""
        r = self._rect()
        side = max(r.width(), r.height()) or 1.0
        for s in self.spots:
            du, dv = (u - s["u"]) * r.width(), (v - s["v"]) * r.height()
            if (du * du + dv * dv) ** 0.5 <= max(10.0, s["r"] * side * 1.3):
                s["keep"] = not s["keep"]
                self.changed.emit()
                self.update()
                return
        self.spots.append({"id": FM.new_id("sp"), "u": u, "v": v, "r": 0.012, "kind": "crumb", "near_food": False,
                           "keep": False, "added": True})
        self.changed.emit()
        self.update()

    def mousePressEvent(self, e):
        r = self._rect()
        if r.isEmpty() or not r.contains(e.position()):
            return
        self.click((e.position().x() - r.x()) / r.width(), (e.position().y() - r.y()) / r.height())

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self._rect()
        if r.isEmpty():
            return
        p.drawImage(r, self.img)
        side = max(r.width(), r.height())
        for s in self.spots:
            c = QPointF(r.x() + s["u"] * r.width(), r.y() + s["v"] * r.height())
            rad = max(8.0, s["r"] * side * 1.3)
            col = QColor(T.MUTED if s["keep"] else T.SNAP)
            p.setPen(QPen(col, 2, Qt.DashLine if s["keep"] else Qt.SolidLine))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(c, rad, rad)
        lab = QRectF(r.x() + 8, r.y() + 8, p.fontMetrics().horizontalAdvance("Lo que he encontrado") + 16, 22)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 150))
        p.drawRoundedRect(lab, 4, 4)
        p.setPen(QColor(T.WHITE))                    # siempre sobre el recuadro oscuro, también de día
        p.drawText(lab, Qt.AlignCenter, "Lo que he encontrado")


AIR = 18, 4, 16, 8               # aire alrededor de la foto: ni pegada a la tira ni al borde


def _side(lay: QVBoxLayout) -> QFrame:
    """El panel de la derecha de cada paso: flota al lado de la foto, con el alto de lo que lleva."""
    f = QFrame()
    f.setObjectName("wsCard")
    f.setFixedWidth(284)
    lay.setContentsMargins(12, 12, 12, 12)
    f.setLayout(lay)
    return f


class Choice(QFrame):
    """Una tarjeta que se elige: imagen, título y una línea (niveles, fondos y recortes)."""
    clicked = Signal(str)

    def __init__(self, key: str, title: str, sub: str = "", img_h: int = 150, grow: bool = False):
        """`grow` = la imagen crece hasta llenar el sitio; `img_h` es entonces lo menos que mide."""
        super().__init__()
        self.key = key
        self.setObjectName("wsCard")
        self.setCursor(Qt.PointingHandCursor)
        v = QVBoxLayout(self)
        v.setContentsMargins(6, 6, 6, 6)
        v.setSpacing(4)
        self.pic = Picture(100, img_h)
        if grow:
            self.pic.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        else:
            self.pic.setFixedHeight(img_h)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding if grow else QSizePolicy.Maximum)
        self.title = QLabel(title)
        self.title.setStyleSheet("font-weight: 600;")
        self.sub = QLabel(sub)
        self.sub.setObjectName("muted")
        self.sub.setWordWrap(True)
        v.addWidget(self.pic, 1)
        v.addWidget(self.title)
        v.addWidget(self.sub)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(title)
        self.set_on(False)

    def set_on(self, on: bool) -> None:
        self.on = on
        self.setAccessibleDescription("Elegido" if on else "")
        self.setStyleSheet(f"QFrame#wsCard {{ border: 2px solid {T.WARN if on else T.LINE}; border-radius: 8px; }}"
                           f"QFrame#wsCard:focus {{ border-color: {T.TEXT_STRONG}; }}")

    def mousePressEvent(self, _e):
        self.clicked.emit(self.key)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
            self.clicked.emit(self.key)
        else:
            super().keyPressEvent(e)


class Row(QFrame):
    """Una propuesta del paso 1: icono, nombre, casilla, lo que he visto y, si tiene cantidad, su regulador."""

    def __init__(self, step: str, view: "FoodView"):
        super().__init__()
        self.step = step
        self.setObjectName("wsCard")
        g = QGridLayout(self)
        g.setContentsMargins(8, 6, 8, 6)
        g.setSpacing(2)
        ic = QLabel()
        ic.setPixmap(I.icon(STEP_ICON[step], 16).pixmap(16, 16))
        self.name = QLabel(FM.STEP_NAMES[step])
        self.name.setStyleSheet("font-weight: 600;")
        self.box = QCheckBox()
        self.box.setToolTip(f"{FM.STEP_NAMES[step]}: aplicarlo o no")
        self.sub = QLabel("")
        self.sub.setObjectName("muted")
        self.sub.setWordWrap(True)
        g.addWidget(ic, 0, 0)
        g.addWidget(self.name, 0, 1)
        g.addWidget(self.box, 0, 2, Qt.AlignRight)
        g.addWidget(self.sub, 1, 1, 1, 2)
        g.setColumnStretch(1, 1)
        self.slider = None
        if step in FM.AMOUNTED:
            self.slider = QSlider(Qt.Horizontal)
            self.slider.setRange(0, 100)
            self.slider.setToolTip("Cuánto")
            g.addWidget(self.slider, 2, 1, 1, 2)
            self.slider.sliderReleased.connect(lambda: view.set_amount(step, self.slider.value()))
            self.slider.valueChanged.connect(lambda v: None if self.slider.isSliderDown()
                                             else view.set_amount(step, v))
        self.box.toggled.connect(lambda on: view.set_on(step, on))
        if step in ("clean", "background"):
            more = VK.button("Ver ›", "ghost")
            more.setToolTip("Limpiar el plato" if step == "clean" else "Elegir el fondo")
            more.clicked.connect(lambda: view.show_step("clean" if step == "clean" else "background"))
            g.addWidget(more, 1, 2, Qt.AlignRight)
            g.addWidget(self.sub, 1, 1)                          # al lado del botón, no debajo


# ------------------------------------------------------------------ la ventana
class FoodView(QWidget, FMV.MenuMixin):
    def __init__(self, cfg_dir: str, host=None):
        super().__init__()
        self.cfg = cfg_dir
        self.host = host
        self.open_in = getattr(host, "open_from_flow", None)
        self.qs = QSettings(APP, APP)
        self.doc: dict | None = None
        self.hist: FH.History | None = None
        self.cur = ""                       # foto elegida
        self.sync = False                   # las pruebas calculan en el hilo principal
        self.jobs: list[_Job] = []
        self._gen = 0
        self._imgs: dict = {}
        self._loading = False
        self._spots_before: list | None = None
        self._thumbs: dict = {}
        self._thumbs_busy = False
        self._measuring: set = set()        # fotos que se están mirando por primera vez
        self._unreadable: set = set()
        self._saving = False                # guardando en Entrega
        self._stop = False
        self.save_timer = QTimer(self, singleShot=True, interval=1200, timeout=self.save_now)
        self.render_timer = QTimer(self, singleShot=True, interval=180, timeout=self._render_current)

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.frame = VK.WorkspaceFrame("food")
        v.addWidget(self.frame)
        self._topbar()
        self.strip = self.frame.strip("Fotos", add=self.add_photos, add_tip="Añadir fotos",
                                      empty="Añade las fotos de los platos")
        self.strip.picked.connect(self.pick)
        self.frame.add_page("panel", "Panel", "info", self._panel_page())
        self.frame.add_page("photos", "Fotos", "image", self._photos_page())
        self.frame.add_page("improve", "Mejorar", "wand", self._improve_page())
        self.frame.add_page("delivery", "Entrega", "send", self._delivery_page())
        self.frame.add_planned()
        for k in ("panel", "photos"):
            self.frame.sides_for(k, strip=False, props=False)
        for k in ("improve", "delivery"):
            self.frame.sides_for(k, strip=True, props=False)
        self.frame.pageChanged.connect(self._page_changed)
        for seq, fn in ((QKeySequence.Undo, self.undo), (QKeySequence.Redo, self.redo),
                        (QKeySequence("Ctrl+Shift+Z"), self.redo), (QKeySequence.Save, self.save_version)):
            QShortcut(seq, self, fn, context=Qt.WidgetWithChildrenShortcut)
        self.frame.go("panel")
        self._refresh_all()
        QTimer.singleShot(0, self._open_last)

    # ------------------------------------------------------------------ avisos (las pruebas los sustituyen)
    def _info(self, text: str) -> None:
        QMessageBox.information(self, TITLE, text)

    def _ask(self, text: str) -> bool:
        return QMessageBox.question(self, TITLE, text) == QMessageBox.Yes

    def _pick_files(self, title: str, multi: bool = True) -> list[str]:
        if multi:
            return QFileDialog.getOpenFileNames(self, title, "", IMG_EXT)[0]
        p = QFileDialog.getOpenFileName(self, title, "", IMG_EXT)[0]
        return [p] if p else []

    # ------------------------------------------------------------------ construcción
    def _topbar(self) -> None:
        fr = self.frame
        b = UI.icon_button("folder", "Cartas: nueva, abrir, duplicar, eliminar, versiones")
        b.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(b)
        m.addAction(I.icon("plus", 16), "Nueva carta", self.new_project)
        m.addAction(I.icon("open", 16), "Abrir un archivo de carta…", self.open_file)
        m.addAction("Duplicar esta carta", self.duplicate_project)
        m.addSeparator()
        m.addAction(I.icon("save", 16), "Guardar versión con nombre…  (Ctrl+S)", self.save_version)
        m.addAction("Volver a una versión…", lambda: self.restore_version())
        m.addSeparator()
        m.addAction(I.icon("trash", 16), "Eliminar esta carta (a la papelera)", self.delete_project)
        m.addAction("Recuperar una carta eliminada…", self.restore_deleted)
        b.setMenu(m)
        fr.header_left(b)
        from PySide6.QtWidgets import QLineEdit
        self.title_edit = QLineEdit()
        self.title_edit.setObjectName("wsTitle")
        self.title_edit.setPlaceholderText("Nombre de la carta")
        self.title_edit.editingFinished.connect(self._rename)
        fr.header_left(self.title_edit)
        self.saved_lbl = QLabel("")
        self.saved_lbl.setObjectName("meta")
        fr.header_right(self.saved_lbl)
        self.b_undo = UI.icon_button("undo", "Deshacer (Ctrl+Z)")
        self.b_undo.clicked.connect(self.undo)
        self.b_redo = UI.icon_button("redo", "Rehacer (Ctrl+Y)")
        self.b_redo.clicked.connect(self.redo)
        fr.header_right(self.b_undo)
        fr.header_right(self.b_redo)
        self.b_help = SHELP.install(fr)              # «?» y F1: la ficha del espacio

    def _panel_page(self) -> QWidget:
        pg = VK.Page("Comida", "Fotos de platos para la carta, las redes y la web. Nunca se añade comida.")
        self.p_list = QListWidget()
        self.p_list.itemDoubleClicked.connect(lambda it: self.open_project(it.data(Qt.UserRole)))
        c2, c = pg.row("Los platos", "Tus cartas", stretches=(3, 1))
        pg._cards.setStretch(0, 1)
        self.p_list.setObjectName("list")
        self.p_none = c.add(VK.note("Aquí irán tus cartas.", "empty"), 1)
        c.add(self.p_list, 1)
        row = QHBoxLayout()
        row.addWidget(pg.primary("Nueva carta", "plus"))
        row.itemAt(0).widget().clicked.connect(self.new_project)
        op = pg.ghost("Abrir", "open")
        self.p_open = op
        op.clicked.connect(lambda: self.p_list.currentItem() and self.open_project(
            self.p_list.currentItem().data(Qt.UserRole)))
        row.addWidget(op)
        row.addStretch(1)
        c.layout().addLayout(row)
        self.p_summary = note("", "muted")
        c2.add(self.p_summary)
        self.p_wall = PhotoGrid(170, many=False, shape=.72)
        self.p_wall.setToolTip("Clic: abrirla en Mejorar")
        self.p_wall.itemClicked.connect(lambda it: (self.pick(it.data(Qt.UserRole)), self.frame.go("improve")))
        c2.add(self.p_wall, 1)
        self.p_ask = c2.add(Ask("food"), 1)
        self._menu_card(pg)
        pg.fill()
        self.panel_pg = pg
        return pg

    def _photos_page(self) -> QWidget:
        pg = VK.Page("Fotos", "Las fotos de los platos. Se usan donde están: el original nunca cambia.")
        self.ph_list = PhotoGrid(220, 640, many=False, shape=.72)
        self.ph_list.itemDoubleClicked.connect(lambda it: (self.pick(it.data(Qt.UserRole)), self.frame.go("improve")))
        self.ph_lost = VK.Notice("warn", "Decir dónde están…", lambda: self.find_photos())
        self.ph_lost.say("")
        pg.add(self.ph_lost)
        c = pg.card("", 1)
        c.add(self.ph_list, 1)
        self.ph_ask = c.add(Ask("food"), 1)
        pg.fill()
        row = QHBoxLayout()
        add = pg.primary("Añadir fotos…", "plus")
        add.clicked.connect(self.add_photos)
        ren = pg.ghost("Cambiar el nombre…")
        ren.clicked.connect(self.rename_photo)
        rm = pg.ghost("Quitar de la carta")
        rm.setToolTip("La foto no se borra: solo sale de esta carta")
        rm.clicked.connect(self.remove_photo)
        for w in (add, ren, rm):
            row.addWidget(w)
        row.addStretch(1)
        c.layout().addLayout(row)
        return pg

    # ---- Mejorar (pasos 1 a 4)
    def _head(self, title: str, sub: str = "") -> tuple[QHBoxLayout, QLabel]:
        h = QHBoxLayout()
        t = QLabel(title)
        t.setObjectName("h1")
        h.addWidget(t)
        if sub:
            s = QLabel(sub)
            s.setObjectName("muted")
            h.addWidget(s)
        h.addStretch(1)
        return h, t

    def _improve_page(self) -> QWidget:
        self.imp = QStackedWidget()
        # 1 · propuestas
        w = QWidget()
        g = QHBoxLayout(w)
        g.setContentsMargins(*AIR)
        g.setSpacing(16)
        left = QVBoxLayout()
        h, self.i_title = self._head("")
        self.b_none = VK.button("Quitar todo", "ghost")
        self.b_none.clicked.connect(self.clear_all)
        self.b_like = VK.button("Me gusta", "primary")
        self.b_like.setToolTip("Seguir con los recortes")
        self.b_like.clicked.connect(self.like)
        self.b_amount = VK.button("¿Cuánto? ›", "ghost")
        self.b_amount.clicked.connect(lambda: self.show_step("amount"))
        for b in (self.b_amount, self.b_none, self.b_like):
            h.addWidget(b)
        left.addLayout(h)
        self.compare = Compare()
        left.addWidget(self.compare, 1)
        left.addWidget(note("Arrastra la línea para comparar. Tu foto original no cambia.", "faint"))
        self.i_problems = QVBoxLayout()
        left.addLayout(self.i_problems)
        g.addLayout(left, 1)
        right = QVBoxLayout()
        lab = QLabel("LO QUE PROPONGO")
        lab.setObjectName("meta")
        right.addWidget(lab)
        self.rows = {k: Row(k, self) for k in FM.STEPS}
        for r in self.rows.values():
            right.addWidget(r)
        right.addStretch(1)
        g.addWidget(_side(right), 0, Qt.AlignTop)
        self.imp.addWidget(w)
        # 2 · ¿cuánto?
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(*AIR)
        h, _ = self._head("¿Cuánto?", "Mueve todo a la vez; luego puedes ajustar cada cosa")
        b = VK.button("Ajustar una a una ›", "ghost")
        b.clicked.connect(lambda: self.show_step("overview"))
        h.addWidget(b)
        v.addLayout(h)
        cards = QHBoxLayout()
        self.levels = {}
        for k, (name, sub, _f) in FM.LEVELS.items():
            c = Choice(k, name, sub, 220, grow=True)
            c.clicked.connect(self.set_level)
            self.levels[k] = c
            cards.addWidget(c)
        v.addLayout(cards, 1)
        self.lv_warn = VK.note("", "warn")
        self.lv_warn.setWordWrap(True)
        v.addWidget(self.lv_warn)
        lab = QLabel("SI LA FOTO NO DA PARA MÁS")
        lab.setObjectName("meta")
        v.addWidget(lab)
        self.lv_problems = QVBoxLayout()
        v.addLayout(self.lv_problems)
        self.imp.addWidget(w)
        # 3 · limpiar el plato
        w = QWidget()
        g = QHBoxLayout(w)
        g.setContentsMargins(*AIR)
        g.setSpacing(16)
        left = QVBoxLayout()
        h, _ = self._head("Limpiar el plato")
        cancel = VK.button("Cancelar", "ghost")
        cancel.clicked.connect(self.cancel_clean)
        self.b_clean = VK.button("Quitar", "primary")
        self.b_clean.clicked.connect(self.apply_clean)
        h.addWidget(cancel)
        h.addWidget(self.b_clean)
        left.addLayout(h)
        self.spot_view = SpotView()
        self.spot_view.changed.connect(self._spots_changed)
        left.addWidget(self.spot_view, 1)
        left.addWidget(note("Toca un círculo para dejarlo, o la foto para añadir otro.", "faint"))
        g.addLayout(left, 1)
        right = QVBoxLayout()
        lab = QLabel("ASÍ QUEDA")
        lab.setObjectName("meta")
        right.addWidget(lab)
        self.c_after = Picture(240, 160)
        right.addWidget(self.c_after)
        lab = QLabel("HE ENCONTRADO")
        lab.setObjectName("meta")
        right.addWidget(lab)
        self.c_counts = QLabel("")
        self.c_counts.setWordWrap(True)
        right.addWidget(self.c_counts)
        right.addStretch(1)
        right.addWidget(note("La comida no se toca. Solo se limpia el plato y la mesa. No se añade ni se cambia nada "
                             "de comer.", "ok"))
        self.c_near = VK.note("", "warn")
        self.c_near.setWordWrap(True)
        right.addWidget(self.c_near)
        g.addWidget(_side(right), 0, Qt.AlignTop)
        self.imp.addWidget(w)
        # 4 · fondo
        w = QWidget()
        g = QHBoxLayout(w)
        g.setContentsMargins(*AIR)
        g.setSpacing(16)
        left = QVBoxLayout()
        h, _ = self._head("Fondo")
        mine = VK.button("Poner una foto mía…", "ghost")
        mine.clicked.connect(self.background_photo)
        use = VK.button("Usar este", "primary")
        use.clicked.connect(lambda: self.show_step("overview"))
        h.addWidget(mine)
        h.addWidget(use)
        left.addLayout(h)
        self.bg_view = Picture(320, 240)
        left.addWidget(self.bg_view, 1)
        self.bg_tag = note("", "faint")
        left.addWidget(self.bg_tag)
        cards = QHBoxLayout()
        self.bgs = {}
        for k, (name, _m) in FM.BACKGROUNDS.items():
            if k == "photo":
                continue
            c = Choice(k, name, "", 70)
            c.clicked.connect(self.set_background)
            self.bgs[k] = c
            cards.addWidget(c)
        left.addLayout(cards)
        g.addLayout(left, 1)
        right = QVBoxLayout()
        lab = QLabel("PIZARRA")
        lab.setObjectName("meta")
        self.bg_name = lab
        right.addWidget(lab)
        self.bg_sliders = {}
        for k, name in (("shadow", "Sombra debajo"), ("light", "Luz del fondo"), ("blur", "Borroso")):
            right.addWidget(QLabel(name))
            s = QSlider(Qt.Horizontal)
            s.setRange(0, 100)
            s.sliderReleased.connect(lambda k=k, s=s: self.set_bg_value(k, s.value()))
            s.valueChanged.connect(lambda val, k=k, s=s: None if s.isSliderDown() else self.set_bg_value(k, val))
            self.bg_sliders[k] = s
            right.addWidget(s)
        lab = QLabel("EL BORDE DEL PLATO")
        lab.setObjectName("meta")
        right.addWidget(lab)
        edge = VK.button("Repasar con pincel", "ghost")
        edge.setToolTip("Abre la foto en EDITS para repasar el borde a mano")
        edge.clicked.connect(lambda: self._open_current("edits"))
        right.addWidget(edge)
        right.addStretch(1)
        self.bg_warn = VK.note("", "warn")
        self.bg_warn.setWordWrap(True)
        right.addWidget(self.bg_warn)
        right.addWidget(note("Con «El tuyo» y «Oscuro y borroso» no hay montaje: es tu mesa.", "muted"))
        g.addWidget(_side(right), 0, Qt.AlignTop)
        self.imp.addWidget(w)
        self.imp_keys = ["overview", "amount", "clean", "background"]
        return self.imp

    # ---- Entrega (pasos 5 y 6)
    def _delivery_page(self) -> QWidget:
        self.dl = QStackedWidget()
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(*AIR)
        h, _ = self._head("Un recorte para cada sitio", "Buscando que el plato salga entero")
        nxt = VK.button("Entrega ›", "primary")
        nxt.clicked.connect(lambda: self.show_step("deliver"))
        h.addWidget(nxt)
        v.addLayout(h)
        cards = QHBoxLayout()
        self.crop_cards = {}
        for k, (name, ratio, _px, _fmt, sub) in FC.DESTS.items():
            c = Choice(k, name, sub, 220, grow=True)
            c.clicked.connect(self.pick_crop)
            self.crop_cards[k] = c
            cards.addWidget(c, ratio[0] * 10 // ratio[1] + 4)
        v.addLayout(cards, 1)
        tools = QHBoxLayout()
        self.b_move = VK.button("Mover el recorte", "ghost")
        self.b_move.setCheckable(True)
        self.b_move.toggled.connect(lambda on: self.move_box.setVisible(on))
        self.b_closer = VK.button("Más cerca", "ghost")
        self.b_closer.setCheckable(True)
        self.b_closer.toggled.connect(lambda on: self.set_crop("zoom", 0.82 if on else 1.0))
        self.b_text = VK.button("Dejar sitio para texto", "ghost")
        self.b_text.setCheckable(True)
        self.b_text.toggled.connect(lambda on: self.set_crop("text", on))
        for b in (self.b_move, self.b_closer, self.b_text):
            tools.addWidget(b)
        tools.addStretch(1)
        v.addLayout(tools)
        self.move_box = QWidget()
        mv = QHBoxLayout(self.move_box)
        mv.setContentsMargins(0, 0, 0, 0)
        self.mv = {}
        for k, name in (("dx", "Izquierda ↔ derecha"), ("dy", "Arriba ↕ abajo")):
            mv.addWidget(QLabel(name))
            s = QSlider(Qt.Horizontal)
            s.setRange(-50, 50)
            s.sliderReleased.connect(lambda k=k, s=s: self.set_crop(k, s.value() / 100))
            self.mv[k] = s
            mv.addWidget(s, 1)
        self.move_box.hide()
        v.addWidget(self.move_box)
        self.crop_notes = QVBoxLayout()
        v.addLayout(self.crop_notes)
        self.dl.addWidget(w)
        # 6 · entrega
        w = QWidget()
        g = QHBoxLayout(w)
        g.setContentsMargins(*AIR)
        g.setSpacing(16)
        left = QVBoxLayout()
        h, self.d_title = self._head("Entrega")
        self.d_sub = QLabel("")
        self.d_sub.setObjectName("muted")
        h.insertWidget(1, self.d_sub)
        gr = VK.button("Abrir en GRAPHICS", "ghost")
        gr.setToolTip("Plantillas de carta e historia con la foto: el nombre, el precio y los alérgenos los escribes tú")
        gr.clicked.connect(self.open_graphics)
        save = VK.button("Guardar todo", "primary")
        save.clicked.connect(self.save_all)
        back = VK.button("‹ Recortes", "ghost")
        back.clicked.connect(lambda: self.show_step("crops"))
        self.b_all = VK.button("Guardar todas las fotos", "ghost")
        self.b_all.setToolTip("Guarda las que has mejorado y aún no están guardadas con lo último")
        self.b_all.clicked.connect(lambda: self.save_every())
        self.b_stop = VK.button("Parar", "ghost")
        self.b_stop.setToolTip("Acaba la que está guardando y para. Lo guardado se queda")
        self.b_stop.clicked.connect(self.stop_saving)
        self.b_stop.hide()
        self.b_save = save
        for b in (back, gr, save):
            h.addWidget(b)
        left.addLayout(h)
        pics = QHBoxLayout()
        self.d_menu = Picture(220, 220)
        self.d_story = Picture(140, 240)
        pics.addWidget(self.d_menu, 3)
        pics.addWidget(self.d_story, 2)
        left.addLayout(pics, 1)
        left.addWidget(note("Las plantillas se terminan en GRAPHICS: el nombre, el precio y los alérgenos los "
                            "escribes tú.", "faint"))
        g.addLayout(left, 1)
        right = QVBoxLayout()
        lab = QLabel("SE GUARDAN")
        lab.setObjectName("meta")
        right.addWidget(lab)
        for k, (name, ratio, _px, fmt, _s) in FC.DESTS.items():
            r = QHBoxLayout()
            r.addWidget(QLabel(f"{name}, {ratio[0]}:{ratio[1]}" if k != "menu" else "Carta, para imprenta"))
            r.addStretch(1)
            f = QLabel(fmt)
            f.setObjectName("meta")
            r.addWidget(f)
            right.addLayout(r)
        lab = QLabel("QUÉ SE HA HECHO")
        lab.setObjectName("meta")
        right.addWidget(lab)
        self.d_done = QLabel("")
        self.d_done.setWordWrap(True)
        right.addWidget(self.d_done)
        self.d_ok = note("No se ha añadido comida. Es tu foto, ajustada.", "ok")
        self.d_ok.setWordWrap(True)
        right.addWidget(self.d_ok)
        self.d_montage = VK.note(FM.MONTAGE_NOTE + " Queda apuntado en el archivo.", "warn")
        self.d_montage.setWordWrap(True)
        right.addWidget(self.d_montage)
        self.d_saved = note("", "muted")
        self.d_saved.setWordWrap(True)
        right.addWidget(self.d_saved)
        right.addStretch(1)
        self.b_same = VK.button("Hacer lo mismo en las otras", "ghost")
        self.b_same.clicked.connect(self.same_on_others)
        right.addWidget(self.b_same)
        right.addWidget(note("Cada una se revisa antes de guardar.", "faint"))
        right.addWidget(self.b_all)
        right.addWidget(self.b_stop)
        g.addWidget(_side(right), 0, Qt.AlignTop)
        self.dl.addWidget(w)
        self.crop_sel = "menu"
        return self.dl

    # ------------------------------------------------------------------ documento
    def _open_last(self) -> None:
        if self.doc is not None:
            return
        last = self.qs.value("food/last", "")
        if last in {p["id"] for p in FS.STORE.list_projects(self.cfg)}:
            self.open_project(last)
        else:
            self._refresh_all()

    def _set_doc(self, doc: dict | None) -> None:
        self._forget_disk()
        self.doc = doc
        self.hist = FH.History(doc) if doc is not None else None
        self._imgs.clear()
        self._gen += 1
        self.cur = doc["photos"][0]["id"] if doc and doc["photos"] else ""
        if doc is not None:
            self.qs.setValue("food/last", doc["id"])
        self._refresh_all()

    def new_project(self, name: str | None = None) -> None:
        if self._busy():
            return
        self.save_now()
        if not isinstance(name, str):                           # el clic del botón y el del menú mandan False
            name, ok = QInputDialog.getText(self, "Nueva carta", "Nombre de la carta o de la sesión:", text="Carta nueva")
            if not ok:
                return
        doc = FM.new_project(name.strip() or "Carta nueva")
        FS.STORE.save(self.cfg, doc)
        self._set_doc(doc)
        self.frame.go("photos")

    def open_project(self, pid: str) -> None:
        if self._busy():
            return
        self.save_now()
        try:
            doc = FS.STORE.recover(self.cfg, pid, FS.STORE.load(self.cfg, pid),
                                   lambda: self._ask("Hay cambios sin guardar de la última vez. ¿Recuperarlos?"))
        except (OSError, ValueError) as e:
            self._info(f"No se pudo abrir la carta: {claro(e)}")
            return
        self._set_doc(doc)

    def open_file(self) -> None:
        p = QFileDialog.getOpenFileName(self, "Abrir una carta", "", f"Carta de COMIDA (*{FM.EXT})")[0]
        if p:
            self.open_path(p)

    def open_path(self, path: str) -> None:
        try:
            doc = FS.STORE.import_file(self.cfg, path)
        except (OSError, ValueError) as e:
            self._info(f"No se pudo abrir: {claro(e)}")
            return
        self.open_project(doc["id"])        # pasa por recuperar, como abrirla de la lista

    def duplicate_project(self) -> None:
        if self.doc is None or self._busy():
            return
        self.save_now()
        d = FS.STORE.duplicate(self.cfg, self.doc, f"{self.doc['name']} (copia)")
        for p in d["photos"]:                   # lo guardado y la carta montada son de la otra: aquí se hacen nuevos
            p["delivered"] = {}
        d["menu"] = {}
        FS.STORE.save(self.cfg, d)
        self._set_doc(d)

    def delete_project(self) -> None:
        if self.doc is None or self._busy() or not self._ask(
                f"¿Eliminar «{self.doc['name']}»? Va a la papelera de COMIDA y se puede recuperar desde el menú de cartas. Las fotos no se tocan."):
            return
        FS.STORE.delete(self.cfg, self.doc["id"])
        self._set_doc(None)

    def restore_deleted(self) -> None:
        if self._busy():
            return
        items = FS.STORE.deleted_projects(self.cfg)
        if not items:
            self._info("La papelera de COMIDA está vacía.")
            return
        names = [f"{r['name']}  ·  {time.strftime('%d/%m/%Y %H:%M', time.localtime(r['deleted']))}" for r in items]
        choice, ok = QInputDialog.getItem(self, "Recuperar una carta", "Carta eliminada:", names, 0, False)
        if not ok:
            return
        r = items[names.index(choice)]
        try:
            FS.STORE.restore_deleted(self.cfg, r["folder"])
        except (OSError, ValueError) as e:
            self._info(f"No se pudo recuperar: {claro(e)}")
            return
        self.open_project(r["id"])

    def save_version(self) -> None:
        if self.doc is None:
            return
        label, ok = QInputDialog.getText(self, "Guardar versión", "Nombre de la versión:")
        if ok:
            self.save_now()
            FS.STORE.snapshot(self.cfg, self.doc, label.strip())

    def _rename(self) -> None:
        if self.doc is None or self._loading:
            return
        t = self.title_edit.text().strip()
        if t and t != self.doc["name"]:
            self.doc["name"] = t
            self._changed("Cambiar el nombre")

    def _changed(self, label: str, key: str | None = None, render: bool = True) -> None:
        if self.doc is None or self.hist is None:
            return
        if self.hist.commit(self.doc, label, key):
            self.saved_lbl.setText("Cambios sin guardar…")
            self.save_timer.start()
        self._refresh_all(render)

    def undo(self) -> None:
        self._swap(self.hist.undo() if self.hist else None)

    def redo(self) -> None:
        self._swap(self.hist.redo() if self.hist else None)

    def _swap(self, doc: dict | None) -> None:
        if doc is not None:
            self._replace(doc)
            self.save_timer.start()
            self._refresh_all()

    def restore_version(self, path: str | None = None) -> None:
        if self.doc is None or self._busy():
            return
        if path is None:
            vs = FS.STORE.versions(self.cfg, self.doc["id"])
            if not vs:
                self._info("Esta carta todavía no tiene versiones guardadas.")
                return
            names = [time.strftime("%d/%m/%Y %H:%M:%S", time.localtime(x["when"]))
                     + (f"  ·  {x['label']}" if x["label"] else "") for x in vs]
            choice, ok = QInputDialog.getItem(self, "Volver a una versión", "Versión:", names, 0, False)
            if not ok:
                return
            path = vs[names.index(choice)]["path"]
        self.save_now()
        FS.STORE.snapshot(self.cfg, self.doc, "Antes de volver a una versión")
        self._replace(dict(FS.STORE.restore_version(path), id=self.doc["id"]))
        self._changed("Volver a una versión")

    def _replace(self, doc: dict) -> None:
        # lo que ya ha pasado no se deshace: los archivos guardados y la carta montada en FLOW siguen ahí
        done = {p["id"]: p["delivered"] for p in self.doc["photos"] if p["delivered"]}
        menu = self.doc["menu"]
        self.doc.clear()
        self.doc.update(FM.normalize(doc))
        for p in self.doc["photos"]:
            p["delivered"] = done.get(p["id"], p["delivered"])
        self.doc["menu"] = menu or self.doc["menu"]
        if FM.photo(self.doc, self.cur) is None:
            self.cur = self.doc["photos"][0]["id"] if self.doc["photos"] else ""

    def save_now(self) -> None:
        self.save_timer.stop()
        if self.doc is None or self.hist is None or not self.hist.dirty():
            return
        try:
            FS.STORE.save(self.cfg, self.doc)
            self.hist.mark_saved()
            self.saved_lbl.setText("Guardado · " + time.strftime("%H:%M"))
        except OSError as e:
            FS.STORE.autosave(self.cfg, self.doc)
            self.saved_lbl.setText(f"No se pudo guardar: {claro(e)}")

    def shutdown(self) -> None:
        self._stop = True                       # acaba la foto que está guardando y para
        for j in list(self.jobs):
            j.wait(60000 if self._saving else 3000)
        QCoreApplication.sendPostedEvents()     # lo último que han contado los trabajos (qué se ha guardado)
        self.save_now()

    # ------------------------------------------------------------------ fotos
    def photo(self) -> dict | None:
        return FM.photo(self.doc, self.cur) if self.doc and self.cur else None

    def add_photos(self, paths=None) -> None:
        if self._busy():
            return
        if self.doc is None:
            self.new_project("Carta nueva")
        paths = paths if paths else self._pick_files("Añadir fotos de platos")
        new = FM.add_photos(self.doc, paths or [])
        if new:
            self.cur = new[0]["id"]
            self._changed("Añadir fotos")

    def remove_photo(self) -> None:
        it = self.ph_list.currentItem()
        pid = it.data(Qt.UserRole) if it else self.cur
        if not pid:
            return
        FM.remove_photo(self.doc, pid)
        if self.cur == pid:
            self.cur = self.doc["photos"][0]["id"] if self.doc["photos"] else ""
        self._changed("Quitar foto")

    def rename_photo(self) -> None:
        ph = self.photo()
        if ph is None:
            return
        name, ok = QInputDialog.getText(self, "Nombre del plato", "Nombre del plato:", text=ph["name"])
        if ok and name.strip():
            ph["name"] = name.strip()
            self._changed("Nombre del plato")

    def pick(self, pid: str) -> None:
        if pid and pid != self.cur:
            self.cur = pid
            self._spots_before = None
            self._refresh_all()

    def _open_current(self, env: str) -> None:
        ph = self.photo()
        if ph and self.open_in:
            self.open_in(env, ph["path"])
        elif ph:
            self._info(f"Abre la foto en {env.upper()} desde PhootFlow: {ph['path']}")

    # ------------------------------------------------------------------ cálculos
    def _run(self, fn, done, failed=None) -> None:
        self._gen += 1
        gen = self._gen
        if self.sync:
            try:
                done(fn())
            except Exception as e:  # noqa: BLE001
                (failed or (lambda t: self.saved_lbl.setText(t)))(claro(e))
            return
        j = _Job(gen, fn, self)
        j.done.connect(lambda g, r: done(r) if g == self._gen else None)
        j.failed.connect(lambda g, t: (failed or (lambda t: self.saved_lbl.setText(t)))(t) if g == self._gen else None)
        j.finished.connect(lambda: self.jobs.remove(j) if j in self.jobs else None)
        self.jobs.append(j)
        j.start()

    def _bg(self, fn, done, failed, step=None) -> None:
        """Un trabajo que tiene que acabar aunque cambies de foto (medir, guardar, el PDF). Con `step`, a `fn` se le da una
        función para contar cómo va: lo que cuente llega a `step(dato)` en la ventana."""
        if self.sync:
            try:
                res = fn(step) if step else fn()
            except Exception as e:  # noqa: BLE001
                failed(claro(e))
                return
            done(res)
            return
        j = _Job(0, fn, self)
        if step:
            j.fn = lambda: fn(j.step.emit)
            j.step.connect(step)
        j.done.connect(lambda _g, r: done(r))
        j.failed.connect(lambda _g, t: failed(t))
        j.finished.connect(lambda: self.jobs.remove(j) if j in self.jobs else None)
        self.jobs.append(j)
        j.start()

    def _key(self, ph: dict, side: int, level=None, plan=None) -> str:
        return json.dumps([FE._key(ph["path"], side), level, plan if plan is not None else ph["plan"]], sort_keys=True)

    def image(self, ph: dict, side: int, level=None, plan=None, original=False) -> QImage:
        """La foto (o el original) a `side`, con caché. En el hilo que la pida."""
        k = "orig" + str(FE._key(ph["path"], side)) if original else self._key(ph, side, level, plan)
        if k not in self._imgs:
            if original:
                rgb = FE.load(ph["path"], side)
            else:
                rgb = FE.render(ph["path"], plan if plan is not None else ph["plan"], side, level)
            if len(self._imgs) > 60:
                self._imgs.clear()
            self._imgs[k] = _qimage(FE.to8(rgb))
        return self._imgs[k]

    def _make_thumbs(self, paths: list[str]) -> None:
        """Miniaturas de la tira, en un hilo (aparte de las vistas: no las cancela)."""
        self._thumbs_busy = True

        def work():
            out = {}
            for p in paths[:12]:                    # de doce en doce: se van viendo
                try:
                    out[p] = _qimage(FE.to8(FE.load(p, 640)))
                except Exception:  # noqa: BLE001 - una foto dañada no deja a las demás sin miniatura
                    out[p] = QImage()
            return out

        def done(res):
            self._thumbs_busy = False
            self._thumbs.update({p: QPixmap.fromImage(img) for p, img in res.items()})
            self._loading = True
            try:
                self._refresh_photos()
            finally:
                self._loading = False
        self._bg(work, done, lambda _t: setattr(self, "_thumbs_busy", False))

    def _measure(self, photos: list[dict], then=None) -> None:
        """Medir y proponer la primera vez que se mira una foto, sin parar la ventana (lo que tú cambias después manda)."""
        todo = [(p["id"], p["path"]) for p in photos if not p["plan"]["proposed"] and p["id"] not in self._measuring
                and p["path"] not in self._unreadable]
        doc = self.doc
        self._measuring |= {i for i, _p in todo}

        def work(tell):
            out = {}
            for k, (pid, path) in enumerate(todo):
                if self._stop:
                    break
                try:
                    out[pid] = FE.analyze(path)
                except Exception as e:  # noqa: BLE001 - se dice en la ventana
                    out[pid] = claro(e)
                tell((k + 1, len(todo)))
            return out

        def step(x):
            if x[1] > 1:
                self.saved_lbl.setText(f"Mirando las fotos: {x[0]} de {x[1]}")

        def done(res):
            self._measuring -= {i for i, _p in todo}
            if self.doc is not doc:
                return
            for pid, path in todo:
                ph, an = FM.photo(self.doc, pid), res.get(pid)
                if isinstance(an, str):
                    self._unreadable.add(path)
                    self.saved_lbl.setText(f"No se pudo leer «{os.path.basename(path)}»: {an}")
                elif ph is not None and an is not None:
                    self._propose(ph, an)
            if then:
                then()
            else:
                self.hist.cur = FH._dump(self.doc)      # medir no es un paso: Ctrl+Z no lo quita
                self.save_timer.start()
                self._refresh_all()
        if todo or then:
            self._bg(work, done, lambda t: self.saved_lbl.setText(t), step)

    def _propose(self, ph: dict, an: dict) -> None:
        if ph["plan"]["proposed"]:
            return
        ph["analysis"] = {k: v for k, v in an.items() if k != "spots"}
        ph["plan"] = FE.propose(ph["plan"], an)
        if ph["state"] == "untouched":
            ph["state"] = "working"

    # ------------------------------------------------------------------ acciones
    def set_on(self, step: str, on: bool) -> None:
        ph = self.photo()
        if ph is None or self._loading or ph["plan"]["on"][step] == on:
            return
        ph["plan"]["on"][step] = on
        self._changed(f"{FM.STEP_NAMES[step]}: {'sí' if on else 'no'}")

    def set_amount(self, step: str, val: int) -> None:
        ph = self.photo()
        if ph is None or self._loading or ph["plan"]["amount"][step] == val:
            return
        ph["plan"]["amount"][step] = float(val)
        ph["plan"]["on"][step] = True
        self._changed(f"Cuánto: {FM.STEP_NAMES[step]}", key=f"amount-{step}")

    def clear_all(self) -> None:
        ph = self.photo()
        if ph is None:
            return
        for k in FM.STEPS:
            ph["plan"]["on"][k] = False
        self._changed("Quitar todo")

    def like(self) -> None:
        self.frame.go("delivery")
        self.show_step("crops")

    def set_level(self, level: str) -> None:
        ph = self.photo()
        if ph is None or ph["plan"]["level"] == level:
            return
        ph["plan"]["level"] = level
        self._changed(f"Nivel: {FM.LEVELS[level][0]}")

    def _spots_changed(self) -> None:
        self._refresh_clean_side()

    def apply_clean(self) -> None:
        ph = self.photo()
        if ph is None:
            return
        ph["plan"]["spots"] = [dict(s) for s in self.spot_view.spots]
        ph["plan"]["on"]["clean"] = any(not s["keep"] for s in ph["plan"]["spots"])
        self._spots_before = None
        self._changed("Limpiar el plato")
        self.show_step("overview")

    def cancel_clean(self) -> None:
        self._spots_before = None
        self.show_step("overview")

    def set_background(self, kind: str) -> None:
        ph = self.photo()
        if ph is None:
            return
        ph["plan"]["bg"]["kind"] = kind
        ph["plan"]["on"]["background"] = kind != "own"
        self._changed(f"Fondo: {FM.BACKGROUNDS[kind][0]}")

    def background_photo(self, path: str | None = None) -> None:
        ph = self.photo()
        if ph is None:
            return
        paths = [path] if path else self._pick_files("Una foto tuya para el fondo", multi=False)
        if not paths:
            return
        ph["plan"]["bg"].update(kind="photo", photo=paths[0])
        ph["plan"]["on"]["background"] = True
        self._changed("Fondo: una foto tuya")

    def set_bg_value(self, k: str, val: int) -> None:
        ph = self.photo()
        if ph is None or self._loading or ph["plan"]["bg"][k] == val:
            return
        ph["plan"]["bg"][k] = float(val)
        self._changed("Fondo", key=f"bg-{k}")

    def pick_crop(self, dest: str) -> None:
        self.crop_sel = dest
        self._refresh_crops(render=False)

    def set_crop(self, k: str, val) -> None:
        ph = self.photo()
        if ph is None or self._loading:
            return
        c = ph["plan"]["crops"].setdefault(self.crop_sel, dict(FC.DEFAULT_OPTS))
        if c.get(k) == val:
            return
        c[k] = val
        self._changed(f"Recorte de {FC.DESTS[self.crop_sel][0]}", key=f"crop-{self.crop_sel}-{k}")

    def crop_options(self, dests) -> None:
        """«Ver opciones» de un recorte que corta el plato: centrar en la comida o alejar."""
        m = QMenu(self)
        m.addAction("Centrar en la comida", lambda: self._fix_crops(dests, "center", "food"))
        m.addAction("Alejar el recorte", lambda: self._fix_crops(dests, "zoom", 1.0))
        m.exec(self.cursor().pos())

    def _fix_crops(self, dests, k, val) -> None:
        ph = self.photo()
        for d in dests:
            ph["plan"]["crops"].setdefault(d, dict(FC.DEFAULT_OPTS))[k] = val
        self._changed("Recortes")

    def save_all(self) -> None:
        """Los cuatro tamaños de la foto que se ve."""
        ph = self.photo()
        if ph is not None:
            self._save_photos([ph])

    def save_every(self) -> None:
        """«Guardar todas»: las mejoradas que no están guardadas con lo último. Las «por revisar», solo si lo dices."""
        if self.doc is None:
            return
        todo = [p for p in self.doc["photos"] if p["plan"]["proposed"] and p["state"] != "untouched"
                and os.path.isfile(p["path"]) and FM.saved_state(p) != "current"]
        wait = [p for p in todo if p["state"] == "review"]
        if wait and not self._ask((f"«{wait[0]['name']}» está" if len(wait) == 1 else f"Hay {len(wait)} fotos")
                                  + " por revisar. ¿Guardarlas también sin mirarlas? Si dices que no, se guardan las demás."
                                  .replace("Guardarlas", "Guardarla" if len(wait) == 1 else "Guardarlas")
                                  .replace("mirarlas", "mirarla" if len(wait) == 1 else "mirarlas")):
            todo = [p for p in todo if p["state"] != "review"]
        if todo:
            self._save_photos(todo)
        elif not wait:
            self._info("Las fotos que has mejorado ya están guardadas con lo último.")

    def stop_saving(self) -> None:
        self._stop = True
        self.saved_lbl.setText("Parando cuando acabe esta foto…")

    def _busy(self) -> bool:
        """Guardando fotos: ni abrir otra carta ni quitar esta hasta que acabe (se perdería qué se ha guardado)."""
        if self._saving:
            self._info("Estoy guardando fotos. Espera a que acabe o pulsa «Parar» en Entrega.")
        return self._saving

    def _save_photos(self, photos: list[dict]) -> None:
        if self._saving:
            return
        doc, n = self.doc, len(photos)
        head = {"name": doc["name"], "dest": doc["dest"], "log": []}
        snaps = [copy.deepcopy(p) for p in photos]
        self._saving, self._stop = True, False
        bad, notes = [], []
        self.saved_lbl.setText("Guardando…" if n == 1 else f"Guardando 1 de {n}…")
        self._sync_saving()

        def work(tell):
            for k, snap in enumerate(snaps):
                if self._stop:
                    break
                try:
                    res = FD.write(head, snap)
                    tell((k, snap, res, ""))
                except Exception as e:  # noqa: BLE001 - una que falla no deja a las demás sin guardar
                    tell((k, snap, None, claro(e)))
            return None

        def step(x):
            k, snap, res, err = x
            p = FM.photo(doc, snap["id"])
            if err:
                bad.append(f"«{snap['name']}»: {err}")
            elif p is not None:
                p["delivered"] = snap["delivered"]
                if FM.made_of(p)[0] == snap["delivered"]["of"][0]:
                    p["state"] = "ready"        # si la has cambiado mientras se guardaba, no está lista
                FM.log(doc, f"Guardada «{snap['name']}»")
                notes.extend(f"{snap['name']} · {t}" for t in res["notes"])
            if n > 1 and k + 1 < n and not self._stop:
                self.saved_lbl.setText(f"Guardando {k + 2} de {n}…")
            FS.STORE.autosave(self.cfg, doc)    # si el programa se corta, se sabe qué está guardado
            step.done += not err

        def done(_res):
            self._saving = False
            self._forget_disk()
            self._sync_saving()
            self._changed("Entrega", render=False)
            self.save_now()
            self.last_notes = notes
            if n == 1 and step.done:
                self.d_saved.setText(f"{len(FC.DESTS)} archivos en {FD.dest_root(head, snaps[0])}"
                                     + "".join("\n" + t for t in notes))
            if bad:
                self._info("No se han podido guardar:\n\n" + "\n".join(bad[:8])
                           + (f"\nY {len(bad) - 8} más." if len(bad) > 8 else ""))
            elif n > 1:
                t = f"{step.done} de {n} fotos guardadas." if self._stop else f"{step.done} fotos guardadas."
                if notes:
                    t += f"\n\n{len(notes)} archivos salen más pequeños: la foto no da para la medida entera."
                self._info(t)
        step.done = 0
        self._bg(work, done, lambda t: (done(None), self._info(t)), step)

    def _sync_saving(self) -> None:
        self.b_stop.setVisible(self._saving)
        for b in (self.b_all, self.b_save):
            b.setEnabled(not self._saving and self.photo() is not None)

    def find_photos(self, folder: str | None = None) -> bool:
        """«Decir dónde están…»: la carpeta nueva de las fotos que no se encuentran."""
        if self.doc is None or self._busy():
            return False
        lost = FM.missing(self.doc)
        folder = folder or QFileDialog.getExistingDirectory(self, "¿Dónde están ahora las fotos?")
        if not folder:
            return False
        n = FM.relink(self.doc, folder)
        left = len(lost) - n
        self._forget_disk()
        self._changed("Decir dónde están las fotos")
        if left:
            names = ", ".join(os.path.basename(p["path"]) for p in FM.missing(self.doc)[:5])
            self._info((f"He encontrado {n}. " if n else "") + f"Ahí no están (o hay dos con el mismo nombre): {names}"
                       + (f" y {left - 5} más." if left > 5 else "."))
        return n > 0

    def open_graphics(self) -> None:
        ph = self.photo()
        if ph is None:
            return
        try:
            paths = FD.make_templates(self.cfg, self.doc, ph)
        except (OSError, ValueError) as e:
            self._info(f"No se pudieron crear las plantillas: {claro(e)}")
            return
        self._changed("Plantillas en Graphics", render=False)
        if self.open_in:
            self.open_in("graphics", paths[0])
        else:
            self._info("Plantillas creadas en GRAPHICS:\n" + "\n".join(paths))

    def same_on_others(self) -> None:
        ph = self.photo()
        others = [p["id"] for p in self.doc["photos"] if p is not ph] if ph else []
        if not others:
            return
        src = ph["id"]
        self.b_same.setEnabled(False)

        def then():                             # las manchas y el giro son de cada foto: se han buscado antes
            good = [i for i in others if (p := FM.photo(self.doc, i)) and p["plan"]["proposed"]]
            n = FM.copy_plan_to(self.doc, src, good) if FM.photo(self.doc, src) else 0
            self._changed("Lo mismo en las otras")
            bad = len(others) - n
            self._info(("Hecho en otra foto. Queda" if n == 1 else f"Hecho en otras {n} fotos. Quedan")
                       + " «por revisar»: míralas antes de guardar."
                       + (f"\n\nNo se han podido leer: {bad}." if bad else ""))
        self._measure([FM.photo(self.doc, i) for i in others], then)

    # ------------------------------------------------------------------ navegación
    def show_step(self, key: str) -> None:
        if key in self.imp_keys:
            if self.frame.current() != "improve":
                self.frame.go("improve")
            if key == "clean":
                ph = self.photo()
                self._spots_before = copy.deepcopy(ph["plan"]["spots"]) if ph else None
            self.imp.setCurrentIndex(self.imp_keys.index(key))
        else:
            if self.frame.current() != "delivery":
                self.frame.go("delivery")
            self.dl.setCurrentIndex(0 if key == "crops" else 1)
        self._refresh_all()

    def _page_changed(self, key: str) -> None:
        self._forget_disk()
        self._refresh_all()

    # ------------------------------------------------------------------ pintar
    def _disk(self) -> dict:
        """Lo que ya se ha mirado en el disco (FM.seen). Se vuelve a mirar al cambiar de página, al volver a la ventana, al
        guardar y, como mucho, a los dos minutos."""
        if time.monotonic() - getattr(self, "_disk_t", -1e9) > 120:
            self._disk_memo, self._disk_t = {}, time.monotonic()
        return self._disk_memo

    def _forget_disk(self) -> None:
        self._disk_t = -1e9

    def _refresh_all(self, render: bool = True) -> None:
        self._loading = True
        try:
            self._refresh_panel()
            with FM.seen(self._disk()):
                self._refresh_menu()
                self._refresh_photos()
            ph = self.photo()
            if ph is not None and render:
                self._measure([ph])
            self._refresh_controls()
            self.b_undo.setEnabled(bool(self.hist and self.hist.can_undo()))
            self.b_redo.setEnabled(bool(self.hist and self.hist.can_redo()))
        finally:
            self._loading = False
        if render:
            if self.sync:
                self._render_current()
            else:
                self.render_timer.start()

    def _refresh_panel(self) -> None:
        self.p_list.clear()
        for p in FS.STORE.list_projects(self.cfg):
            s = p.get("summary") or {}
            if self.doc and p["id"] == self.doc["id"]:      # la abierta, como está ahora: puede tener cambios sin guardar
                s = {"photos": len(self.doc["photos"]), "ready": sum(x["state"] == "ready" for x in self.doc["photos"])}
            it = QListWidgetItem(f"{p.get('name', '')}  ·  {_n(s.get('photos', 0), 'foto')}, {_n(s.get('ready', 0), 'lista')}")
            it.setData(Qt.UserRole, p["id"])
            self.p_list.addItem(it)
        n = self.p_list.count()
        for w in (self.p_list, self.p_open):
            w.setVisible(n > 0)
        self.p_none.setVisible(not n)
        d = self.doc
        self.m_card.setVisible(d is not None)
        self.p_summary.setVisible(bool(d and d["photos"]))
        self.title_edit.setText(d["name"] if d else "")
        self.title_edit.setEnabled(d is not None)
        if d is None:
            self.p_summary.setText("Crea una carta y añade las fotos de los platos.")
        else:
            n = len(d["photos"])
            st = {k: sum(1 for p in d["photos"] if p["state"] == k) for k in FM.STATES}
            self.p_summary.setText(f"{_n(n, 'foto')} · " + ", ".join(_n(v, "lista") if k == "ready" else f"{v} {FM.STATES[k]}" for k, v in st.items() if v)
                                   if n else "Sin fotos todavía.")

    def _refresh_photos(self) -> None:
        d = self.doc
        items, lost = [], 0
        lists = (self.ph_list, self.p_wall)
        for lst in lists:
            lst.clear()
        for p in (d["photos"] if d else []):
            sub = SAVED.get(FM.saved_state(p)) or FM.STATES[p["state"]]
            ok = FM.is_file(p["path"])
            lost += not ok
            pm = self._thumbs.get(p["path"])
            items.append((p["id"], p["name"], sub if ok else "no se encuentra", pm, not ok))
            for lst in lists:
                it = QListWidgetItem(p["name"] + "\n" + (sub if ok else "no se encuentra"))
                it.setIcon(I.icon("image", 64) if pm is None or pm.isNull() else pm)
                it.setData(Qt.UserRole, p["id"])
                lst.addItem(it)
                if p["id"] == self.cur:
                    lst.setCurrentItem(it, QItemSelectionModel.NoUpdate)
        for lst, ask in zip(lists, (self.ph_ask, self.p_ask)):
            lst.setVisible(bool(items))
            ask.setVisible(not items)
            if d is None:
                ask.say("Tu primera carta" if not self.p_list.count() else "Abre una carta, o empieza otra",
                        "Fotografía los platos y PhootFlow los deja listos para la carta, las redes y la web.", "Crear una carta", "plus", self.new_project)
            else:
                ask.say("Añade las fotos de los platos", "Se usan donde están: el original nunca cambia.", "Añadir fotos…", "plus", self.add_photos)
        self.strip.set_items(items, self.cur)
        missing = [p["path"] for p in (d["photos"] if d else []) if p["path"] not in self._thumbs
                   and FM.is_file(p["path"])]
        if missing and not self._thumbs_busy:
            self._make_thumbs(missing)
        self.strip.title.setText(f"Fotos · {len(items)}")
        self.ph_lost.say("" if not lost else "Una foto no está donde estaba" if lost == 1 else
                         f"{lost} fotos no están donde estaban",
                         "¿Has movido la carpeta? Di dónde está y sigue todo igual: lo mejorado, lo guardado y la carta.")

    def _refresh_controls(self) -> None:
        ph = self.photo()
        has = ph is not None
        for w in (self.b_none, self.b_like, self.b_amount, self.b_same):
            w.setEnabled(has)
        if not has:
            self.i_title.setText("Añade una foto")
            return
        plan, an = ph["plan"], {**ph.get("analysis", {}), "spots": ph["plan"]["spots"]}
        self.i_title.setText(ph["name"])
        tx = FE.texts(an, plan)
        for k, r in self.rows.items():
            r.box.setChecked(plan["on"][k])
            r.sub.setText(tx[k])
            if r.slider is not None:
                r.slider.setValue(int(plan["amount"][k]))
        for k, c in self.levels.items():
            c.set_on(plan["level"] == k)
        warns = FE.warnings(dict(plan, level="strong"))
        self.lv_warn.setText(warns[0] if warns else "")
        probs = FE.problems(ph.get("analysis", {}))
        for lay in (self.i_problems, self.lv_problems):
            VK.clear_layout(lay)
        for p in probs:
            box = QHBoxLayout()
            lab = VK.note(f"{p['title']}. {p['text']}", "warn")
            lab.setWordWrap(True)
            box.addWidget(lab, 1)
            if p["kind"] == "blurry":
                b = VK.button("Consejos", "ghost")
                b.clicked.connect(lambda: self._info("\n".join(FE.ADVICE)))
                box.addWidget(b)
            self.lv_problems.addLayout(box)
        if not probs:
            self.lv_problems.addWidget(note("Nada: la foto da para todo.", "ok"))
        # limpiar
        if self._spots_before is None:
            self.spot_view.spots = [dict(s) for s in plan["spots"]]
        self._refresh_clean_side()
        # fondo
        kind = plan["bg"]["kind"]
        for k, c in self.bgs.items():
            c.set_on(plan["on"]["background"] and kind == k or (not plan["on"]["background"] and k == "own"))
        self.bg_name.setText(FM.BACKGROUNDS[kind][0].upper())
        for k, s in self.bg_sliders.items():
            s.setValue(int(plan["bg"][k]))
        self.bg_warn.setText(FE.warnings(dict(plan, level="recommended"))[0] if FM.is_montage(plan) else "")
        self.bg_warn.setVisible(FM.is_montage(plan))
        self.bg_tag.setText("El plato es el tuyo; el fondo, no." if FM.is_montage(plan) else "")
        # recortes y entrega
        o = FC.opts(plan, self.crop_sel)
        self.b_closer.setChecked(o["zoom"] < 1)
        self.b_text.setChecked(o["text"])
        for k, s in self.mv.items():
            s.setValue(int(o[k] * 100))
        for k, c in self.crop_cards.items():
            c.set_on(k == self.crop_sel)
        n = len(self.doc["photos"]) - 1
        self.b_same.setText(f"Hacer lo mismo en las otras {n}" if n > 0 else "Hacer lo mismo en las otras")
        self.b_same.setEnabled(n > 0 and not self._measuring)
        self._sync_saving()
        self.d_sub.setText(f"{ph['name']} · {len(FC.DESTS)} tamaños")
        self.d_done.setText(FM.done_text(plan))
        self.d_montage.setVisible(FM.is_montage(plan))
        files = (ph.get("delivered") or {}).get("files") or []
        self.d_saved.setText(f"Guardadas en {PS.short(os.path.dirname(files[0]['path']))}" if files else "")
        self.d_saved.setToolTip(os.path.dirname(files[0]["path"]) if files else "")

    def _refresh_clean_side(self) -> None:
        spots = self.spot_view.spots
        go = [s for s in spots if not s["keep"]]
        crumbs = sum(1 for s in go if s["kind"] == "crumb")
        stains = len(go) - crumbs
        self.c_counts.setText(f"Migas    {crumbs}\nManchas    {stains}")
        self.b_clean.setText(f"Quitar {len(go)}")
        near = [s for s in spots if s["near_food"] and s["keep"]]
        self.c_near.setText("Esto parece de la comida (quizá una semilla del pan). Lo dejo: quítalo tú si quieres."
                            if near else "")
        self.c_near.setVisible(bool(near))

    def _render_current(self) -> None:
        """Las imágenes de la pantalla que se ve, en un hilo."""
        ph = self.photo()
        if ph is None or not os.path.isfile(ph["path"]):
            self.compare.set_images(None, None)
            return
        page = self.frame.current()
        step = self.imp_keys[self.imp.currentIndex()] if page == "improve" else \
            ("crops" if self.dl.currentIndex() == 0 else "deliver") if page == "delivery" else ""
        ph = copy.deepcopy(ph)
        spots = [dict(s) for s in self.spot_view.spots]

        def work():
            out = {}
            if step == "overview":
                out["before"] = self.image(ph, VIEW_PX, original=True)
                out["after"] = self.image(ph, VIEW_PX)
            elif step == "amount":
                out["levels"] = {k: self.image(ph, CARD_PX, level=k) for k in FM.LEVELS}
            elif step == "clean":
                plan = dict(ph["plan"], on=dict(ph["plan"]["on"], clean=False, background=False))
                out["spots"] = self.image(ph, VIEW_PX, plan=plan)
                out["after"] = self.image(ph, CARD_PX, plan=dict(plan, spots=spots, on=dict(plan["on"], clean=True)))
            elif step == "background":
                out["bg"] = self.image(ph, VIEW_PX)
                out["choices"] = {k: self.image(ph, 240, plan=dict(
                    ph["plan"], bg=dict(ph["plan"]["bg"], kind=k), on=dict(ph["plan"]["on"], background=k != "own")))
                    for k in self.bgs}
            elif step in ("crops", "deliver"):
                img = self.image(ph, VIEW_PX)
                rgb_w, rgb_h = img.width(), img.height()
                res = FD.results(ph, rgb_w, rgb_h)
                out["crops"] = {d: (img.copy(*_xywh(r["box"])), r["cut"]) for d, r in res.items()}
                px = (ph.get("analysis") or {}).get("px") or [rgb_w, rgb_h]
                out["res"] = res
                out["scale"] = max(px) / max(rgb_w, rgb_h)
                out["menu"] = _mock_menu(out["crops"]["menu"][0], self.doc["name"] if self.doc else "")
                out["story"] = _mock_story(out["crops"]["story"][0])
            return out
        self._run(work, self._show_render)

    def showEvent(self, e) -> None:
        """Al volver (de repasar la foto en EDITS, por ejemplo), lo que se ve se pone al día."""
        super().showEvent(e)
        self._forget_disk()
        if self.doc is not None and self.photo() is not None:
            self.render_timer.start()

    def _show_render(self, out: dict) -> None:
        if "after" in out and "before" in out:
            self.compare.set_images(out["before"], out["after"])
        if "levels" in out:
            for k, img in out["levels"].items():
                self.levels[k].pic.set_image(img)
        if "spots" in out:
            self.spot_view.set_data(out["spots"], self.spot_view.spots)
            self.c_after.set_image(out["after"])
        if "bg" in out:
            self.bg_view.set_image(out["bg"])
            for k, img in out["choices"].items():
                self.bgs[k].pic.set_image(img)
        if "crops" in out:
            for d, (img, _cut) in out["crops"].items():
                self.crop_cards[d].pic.set_image(img)
            self.d_menu.set_image(out["menu"])
            self.d_story.set_image(out["story"])
            self._show_crop_notes(out["res"], out["scale"])

    def _refresh_crops(self, render: bool = True) -> None:
        self._refresh_all(render)

    def _show_crop_notes(self, res: dict, scale: float = 1.0) -> None:
        VK.clear_layout(self.crop_notes)
        cut = [d for d, r in res.items() if r["cut"]]
        notes = FC.notes(res, scale)
        for n in notes:
            box = QHBoxLayout()
            lab = note(f"{n['title']}. {n['text']}", "ok" if n["kind"] == "ok" else "warn")
            lab.setWordWrap(True)
            box.addWidget(lab, 1)
            if n.get("action") == "options":
                b = VK.button("Ver opciones", "ghost")
                b.clicked.connect(lambda: self.crop_options(cut))
                box.addWidget(b)
            self.crop_notes.addLayout(box)
        self.last_crop_notes = notes


def _mock_menu(photo: QImage, title: str) -> QImage:
    """Cómo queda en la carta (vista previa; la plantilla de verdad es la de GRAPHICS)."""
    W, H = 560, 790
    img = QImage(W, H, QImage.Format_RGB888)
    img.fill(QColor("#f6f1e8"))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    f = p.font()
    f.setPointSizeF(26)
    p.setFont(f)
    p.setPen(QColor(FD.INK))
    p.drawText(QRectF(0, 24, W, 50), Qt.AlignCenter, title or "Carta")
    m = 44
    side = W - 2 * m
    p.drawImage(QRectF(m, 96, side, side), photo)
    y = 96 + side + 24
    f.setPointSizeF(15)
    f.setBold(True)
    p.setFont(f)
    p.drawText(QRectF(m, y, side * 0.7, 30), Qt.AlignLeft | Qt.AlignVCenter, FD.PLACEHOLDER["name"])
    p.drawText(QRectF(m + side * 0.7, y, side * 0.3, 30), Qt.AlignRight | Qt.AlignVCenter, FD.PLACEHOLDER["price"])
    f.setBold(False)
    f.setPointSizeF(11)
    p.setFont(f)
    p.setPen(QColor(FD.MUTED))
    p.drawText(QRectF(m, y + 34, side, 24), Qt.AlignLeft | Qt.AlignVCenter, FD.PLACEHOLDER["desc"])
    p.drawText(QRectF(m, H - 50, side, 24), Qt.AlignCenter, FD.PLACEHOLDER["allergens"])
    p.end()
    return img


def _mock_story(photo: QImage) -> QImage:
    img = photo.scaled(540, 960, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation).convertToFormat(
        QImage.Format_RGB888)
    p = QPainter(img)
    f = p.font()
    f.setPointSizeF(26)
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor(T.WHITE))
    p.drawText(QRectF(40, img.height() * 0.74, img.width() - 80, 120), Qt.AlignLeft | Qt.TextWordWrap,
               "Escribe aquí la frase")
    p.end()
    return img


def _xywh(b):
    x0, y0, x1, y1 = b
    return x0, y0, x1 - x0, y1 - y0
