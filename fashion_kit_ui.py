"""FASHION · Paneles de la fase 4 (equipaciones y acabados): estilo de las capas vectoriales y del texto,
combinaciones de color, lavado, forro de la capucha y el diálogo del dorsal.

Los paneles no tocan el documento: emiten lo que cambió y la ventana (`fashion.FashionView`) lo aplica con las
operaciones de `fashion_design` / `fashion_doc` y lo guarda en el historial.
"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFontComboBox, QFormLayout, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QPushButton, QSlider, QSpinBox, QVBoxLayout, QWidget)

import fashion_design as DZ
import fashion_doc as FD
import theme as T
import ui as UI


def _field(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("fashField")
    return lab


class ColorButton(QPushButton):
    """Botón con la muestra del color; abre el selector. Con `clearable`, el clic derecho lo deja sin color."""
    picked = Signal(str)

    def __init__(self, title: str, clearable: bool = False, parent=None, compact: bool = False):
        super().__init__(parent)
        self.title, self.clearable, self.color, self.compact = title, clearable, "", compact
        self.setObjectName("ghost")
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumWidth(64)
        self.clicked.connect(self._pick)
        if clearable:
            self.setContextMenuPolicy(Qt.CustomContextMenu)
            self.customContextMenuRequested.connect(lambda _p: self.picked.emit(""))
        self.set_color("")

    def set_color(self, c: str | None) -> None:
        self.color = c or ""
        pm = QPixmap(14, 14)
        pm.fill(QColor(self.color) if self.color else Qt.transparent)
        if not self.color:
            p = QPainter(pm)
            p.setPen(QColor(T.MUTED))
            p.drawRect(0, 0, 13, 13)
            p.drawLine(0, 13, 13, 0)
            p.end()
        self.setIcon(QIcon(pm))
        self.setText("" if self.compact else (self.color or "Ninguno"))
        tip = f"{self.title}: haz clic para elegir"
        if self.clearable:
            tip += "; clic derecho para quitarlo"
        self.setToolTip(tip)

    def theme_changed(self) -> None:
        if not self.color:                                     # el aspa de «sin color» es del programa; la muestra, del usuario
            self.set_color("")

    def _pick(self) -> None:
        c = QColorDialog.getColor(QColor(self.color or "#FFFFFF"), self, self.title)
        if c.isValid():
            self.picked.emit(c.name().upper())


def _spin(lo: float, hi: float, dec: int = 0, suffix: str = "") -> QDoubleSpinBox:
    sp = QDoubleSpinBox()
    sp.setRange(lo, hi)
    sp.setDecimals(dec)
    sp.setSuffix(suffix)
    sp.setKeyboardTracking(False)
    return sp


def _combo(items) -> QComboBox:
    cb = QComboBox()
    for k, nm in items:
        cb.addItem(nm, k)
    return cb


# ------------------------------------------------------------------ estilo de una capa

class StylePanel(QWidget):
    """Controles propios de cada tipo de capa (texto en arco y contornos, formas, rayas, texturas y ribetes)."""
    changed = Signal(dict, str, str)          # {clave: valor}, etiqueta del historial, clave para fundir pasos

    def __init__(self, parent=None):
        super().__init__(parent)
        self.L: dict | None = None
        self._busy = False
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        self.boxes = {}

        # --- texto: arco y contornos
        box = QWidget()
        g = QGridLayout(box)
        g.setContentsMargins(0, 0, 0, 0)
        g.addWidget(_field("Arco"), 0, 0)
        self.arc = _spin(-180, 180, 0, "°")
        self.arc.setToolTip("Curva el texto: positivo hacia arriba (estilo universitario), negativo en sonrisa")
        self.arc.valueChanged.connect(lambda x: self._emit({"arc": float(x)}, "Arco del texto", "arc"))
        g.addWidget(self.arc, 0, 1)
        self.ol = ColorButton("Contorno", clearable=True)
        self.ol.picked.connect(lambda c: self._outline("outline", c))
        self.olw = _spin(0, 20, 1, " %")
        self.olw.setToolTip("Grosor del contorno, en % del tamaño de la letra")
        self.olw.valueChanged.connect(lambda x: self._emit({"outline_w": float(x)}, "Grosor del contorno", "olw"))
        g.addWidget(_field("Contorno"), 1, 0, 1, 2)
        g.addWidget(self.ol, 2, 0)
        g.addWidget(self.olw, 2, 1)
        self.ol2 = ColorButton("Segundo contorno", clearable=True)
        self.ol2.picked.connect(lambda c: self._outline("outline2", c))
        self.ol2w = _spin(0, 20, 1, " %")
        self.ol2w.valueChanged.connect(lambda x: self._emit({"outline2_w": float(x)}, "Grosor del segundo contorno",
                                                           "ol2w"))
        g.addWidget(_field("Segundo contorno (por fuera)"), 3, 0, 1, 2)
        g.addWidget(self.ol2, 4, 0)
        g.addWidget(self.ol2w, 4, 1)
        self.boxes["text"] = box

        # --- forma
        box = QWidget()
        g = QGridLayout(box)
        g.setContentsMargins(0, 0, 0, 0)
        self.shape = _combo(DZ.SHAPES)
        self.shape.activated.connect(lambda _: self._emit({"shape": self.shape.currentData()}, "Forma"))
        g.addWidget(_field("Forma"), 0, 0, 1, 2)
        g.addWidget(self.shape, 1, 0, 1, 2)
        self.s_c1 = ColorButton("Color")
        self.s_c1.picked.connect(lambda c: self._emit({"color": c}, "Color de la forma"))
        self.s_c2 = ColorButton("Segundo color del degradado")
        self.s_c2.picked.connect(lambda c: self._emit({"color2": c}, "Color del degradado"))
        g.addWidget(_field("Color"), 2, 0)
        g.addWidget(_field("Hacia"), 2, 1)
        g.addWidget(self.s_c1, 3, 0)
        g.addWidget(self.s_c2, 3, 1)
        self.grad = _combo([("none", "Liso"), ("linear", "Degradado lineal"), ("radial", "Degradado radial")])
        self.grad.activated.connect(lambda _: self._emit({"grad": self.grad.currentData()}, "Degradado"))
        self.gang = _spin(-180, 180, 0, "°")
        self.gang.setToolTip("Dirección del degradado lineal (90° = de arriba abajo)")
        self.gang.valueChanged.connect(lambda x: self._emit({"grad_angle": float(x)}, "Dirección del degradado",
                                                            "gang"))
        g.addWidget(self.grad, 4, 0)
        g.addWidget(self.gang, 4, 1)
        self.boxes["shape"] = box

        # --- rayas
        box = QWidget()
        g = QGridLayout(box)
        g.setContentsMargins(0, 0, 0, 0)
        g.addWidget(_field("Colores (en orden)"), 0, 0, 1, 4)
        self.st_cols = []
        for i in range(4):
            b = ColorButton(f"Color {i + 1}", clearable=i >= 2, compact=True)
            b.setMinimumWidth(30)
            b.picked.connect(lambda c, k=i: self._stripe_color(k, c))
            g.addWidget(b, 1, i)
            self.st_cols.append(b)
        g.addWidget(_field("Franjas"), 2, 0, 1, 2)
        g.addWidget(_field("Hueco"), 2, 2, 1, 2)
        self.st_n = QSpinBox()
        self.st_n.setRange(1, 80)
        self.st_n.setKeyboardTracking(False)
        self.st_n.valueChanged.connect(lambda x: self._emit({"count": int(x)}, "Número de franjas", "stn"))
        self.st_gap = QSlider(Qt.Horizontal)
        self.st_gap.setRange(0, 90)
        self.st_gap.setToolTip("Parte transparente de cada franja: deja ver la tela")
        self.st_gap.sliderReleased.connect(lambda: self._emit({"gap": self.st_gap.value() / 100.0}, "Hueco entre franjas"))
        g.addWidget(self.st_n, 3, 0, 1, 2)
        g.addWidget(self.st_gap, 3, 2, 1, 2)
        note = QLabel("Clic derecho en los colores 3 y 4 para quitarlos. Gira la capa para rayas en diagonal.")
        note.setObjectName("fashNote")
        note.setWordWrap(True)
        g.addWidget(note, 4, 0, 1, 4)
        self.boxes["stripes"] = box

        # --- textura
        box = QWidget()
        g = QGridLayout(box)
        g.setContentsMargins(0, 0, 0, 0)
        self.pat = _combo(DZ.PATTERNS)
        self.pat.activated.connect(lambda _: self._emit({"pattern": self.pat.currentData()}, "Textura"))
        g.addWidget(_field("Textura"), 0, 0, 1, 2)
        g.addWidget(self.pat, 1, 0, 1, 2)
        self.p_c1 = ColorButton("Color")
        self.p_c1.picked.connect(lambda c: self._emit({"color": c}, "Color de la textura"))
        self.p_c2 = ColorButton("Fondo", clearable=True)
        self.p_c2.picked.connect(lambda c: self._emit({"color2": c}, "Fondo de la textura"))
        self.p_c2_lbl = _field("Fondo")
        g.addWidget(_field("Color"), 2, 0)
        g.addWidget(self.p_c2_lbl, 2, 1)
        g.addWidget(self.p_c1, 3, 0)
        g.addWidget(self.p_c2, 3, 1)
        g.addWidget(_field("Tamaño del dibujo"), 4, 0, 1, 2)
        self.p_sc = _spin(2, 200, 0, " mm")
        self.p_sc.valueChanged.connect(lambda x: self._emit({"scale": float(x)}, "Tamaño de la textura", "psc"))
        g.addWidget(self.p_sc, 5, 0, 1, 2)
        self.boxes["pattern"] = box

        # --- ribete / cenefa
        box = QWidget()
        g = QGridLayout(box)
        g.setContentsMargins(0, 0, 0, 0)
        self.t_edge = QComboBox()
        self.t_edge.activated.connect(lambda _: self._emit({"edge": self.t_edge.currentData()}, "Borde del ribete"))
        self.t_motif = _combo(DZ.TRIM_MOTIFS)
        self.t_motif.activated.connect(lambda _: self._emit({"motif": self.t_motif.currentData()}, "Motivo del ribete"))
        g.addWidget(_field("Borde"), 0, 0)
        g.addWidget(_field("Motivo"), 0, 1)
        g.addWidget(self.t_edge, 1, 0)
        g.addWidget(self.t_motif, 1, 1)
        self.t_w = _spin(2, 120, 0, " mm")
        self.t_w.valueChanged.connect(lambda x: self._emit({"width": float(x)}, "Grosor del ribete", "tw"))
        self.t_off = _spin(0, 300, 0, " mm")
        self.t_off.setToolTip("Distancia desde el borde de la pieza hacia dentro")
        self.t_off.valueChanged.connect(lambda x: self._emit({"offset": float(x)}, "Distancia al borde", "toff"))
        g.addWidget(_field("Grosor"), 2, 0)
        g.addWidget(_field("Desde el borde"), 2, 1)
        g.addWidget(self.t_w, 3, 0)
        g.addWidget(self.t_off, 3, 1)
        self.t_c1 = ColorButton("Color")
        self.t_c1.picked.connect(lambda c: self._emit({"color": c}, "Color del ribete"))
        self.t_c2 = ColorButton("Segundo color", clearable=True)
        self.t_c2.picked.connect(lambda c: self._emit({"color2": c}, "Segundo color del ribete"))
        g.addWidget(_field("Color"), 4, 0)
        g.addWidget(_field("Segundo color"), 4, 1)
        g.addWidget(self.t_c1, 5, 0)
        g.addWidget(self.t_c2, 5, 1)
        self.boxes["trim"] = box

        for b in self.boxes.values():
            v.addWidget(b)

    # ---------------------------------------------------------------
    def show_layer(self, L: dict | None, piece: dict | None) -> bool:
        """Rellena los controles de la capa; False si su tipo no tiene estilo propio (una imagen)."""
        self.L = L
        kind = L["type"] if L else None
        for k, b in self.boxes.items():
            b.setVisible(k == kind)
        if kind not in self.boxes:
            return False
        self._busy = True
        locked = bool(L.get("locked"))
        self.setEnabled(not locked)
        if kind == "text":
            self.arc.setValue(float(L.get("arc") or 0.0))
            self.ol.set_color(L.get("outline"))
            self.olw.setValue(float(L.get("outline_w") or 0.0))
            self.ol2.set_color(L.get("outline2"))
            self.ol2w.setValue(float(L.get("outline2_w") or 0.0))
            self.olw.setEnabled(bool(L.get("outline")))
            self.ol2w.setEnabled(bool(L.get("outline2")))
        elif kind == "shape":
            self.shape.setCurrentIndex(max(0, self.shape.findData(L.get("shape", "rect"))))
            self.s_c1.set_color(L.get("color"))
            self.s_c2.set_color(L.get("color2"))
            self.grad.setCurrentIndex(max(0, self.grad.findData(L.get("grad", "none"))))
            self.gang.setValue(float(L.get("grad_angle", 90.0)))
            grad = L.get("grad", "none") != "none"
            self.s_c2.setEnabled(grad)
            self.gang.setEnabled(L.get("grad") == "linear")
        elif kind == "stripes":
            cols = list(L.get("colors") or [])
            for i, b in enumerate(self.st_cols):
                b.set_color(cols[i] if i < len(cols) else "")
            self.st_n.setValue(int(L.get("count", 8)))
            self.st_gap.setValue(int(round(float(L.get("gap", 0.0)) * 100)))
        elif kind == "pattern":
            self.pat.setCurrentIndex(max(0, self.pat.findData(L.get("pattern", "dots"))))
            self.p_c1.set_color(L.get("color"))
            self.p_c2.set_color(L.get("color2"))
            self.p_c2_lbl.setText("Segundo color" if L.get("pattern") == "camo" else "Fondo")
            self.p_sc.setValue(float(L.get("scale", 14.0)))
        elif kind == "trim":
            self.t_edge.clear()
            for k, nm in (DZ.trim_edges(piece) if piece else []):
                self.t_edge.addItem(nm, k)
            self.t_edge.setCurrentIndex(max(0, self.t_edge.findData(L.get("edge"))))
            self.t_motif.setCurrentIndex(max(0, self.t_motif.findData(L.get("motif", "solid"))))
            self.t_w.setValue(float(L.get("width", 12.0)))
            self.t_off.setValue(float(L.get("offset", 0.0)))
            self.t_c1.set_color(L.get("color"))
            self.t_c2.set_color(L.get("color2"))
        self._busy = False
        return True

    def _emit(self, d: dict, label: str, merge: str = "") -> None:
        if self._busy or self.L is None:
            return
        if all(self.L.get(k) == v for k, v in d.items()):
            return
        self.changed.emit(d, label, f"{merge}-{self.L['id']}" if merge else "")

    def _outline(self, key: str, c: str) -> None:
        d = {key: c}
        wkey = key + "_w"
        if c and not float(self.L.get(wkey) or 0.0):
            d[wkey] = 5.0 if key == "outline" else 4.0
        if not c:
            d[wkey] = 0.0
        self._emit(d, "Contorno del texto" if key == "outline" else "Segundo contorno")

    def _stripe_color(self, i: int, c: str) -> None:
        cols = list(self.L.get("colors") or [])
        while len(cols) <= i:
            cols.append(cols[-1] if cols else "#000000")
        cols[i] = c
        cols = [x for k, x in enumerate(cols) if x or k < 2] or ["#000000"]
        self._emit({"colors": cols}, "Colores de las rayas")


# ------------------------------------------------------------------ prenda: combinaciones, lavado, forro

@T.picture
def swatch_icon(colors: list[str], size: QSize = QSize(44, 16)) -> QIcon:
    pm = QPixmap(size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    n = max(1, len(colors))
    w = size.width() / n
    for i, c in enumerate(colors):
        p.fillRect(int(i * w), 0, int(w) + 1, size.height(), QColor(c))
    p.setPen(QColor(T.LINE))
    p.drawRect(0, 0, size.width() - 1, size.height() - 1)
    p.end()
    return QIcon(pm)


class ColorwaysBox(QWidget):
    op = Signal(str, str)                       # operación (save, apply, update, rename, delete), id

    def __init__(self, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.list = QListWidget()
        self.list.setObjectName("fashList")
        self.list.setIconSize(QSize(44, 16))
        self.list.setMaximumHeight(110)
        self.list.itemDoubleClicked.connect(lambda it: self.op.emit("apply", it.data(Qt.UserRole)))
        v.addWidget(self.list)
        row = QHBoxLayout()
        row.setSpacing(4)
        self.need = []                          # las que necesitan una combinación elegida
        for icon, tip, name in (("plus", "Guardar los colores de ahora como una combinación nueva", "save"),
                                ("check", "Aplicar la combinación elegida (o doble clic)", "apply"),
                                ("refresh", "Guardar los colores de ahora en la combinación elegida", "update"),
                                ("pencil", "Renombrar", "rename"), ("trash", "Borrar la combinación", "delete"),
                                ("palette", "Combinaciones con los colores de tu marca (no se aplica ninguna)",
                                 "brand")):
            b = UI.icon_button(icon, tip, size=16)
            b.clicked.connect(lambda _, n=name: self._op(n))
            row.addWidget(b)
            if name not in ("save", "brand"):
                self.need.append(b)
        self.list.itemSelectionChanged.connect(self._sync)
        self._sync()
        row.addStretch(1)
        v.addLayout(row)
        note = QLabel("Una combinación guarda el color del tejido, de cada pieza, del forro y del arte que no es una "
                      "imagen (rayas, formas, textos, ribetes). El diseño es el mismo.")
        note.setObjectName("fashNote")
        note.setWordWrap(True)
        v.addWidget(note)

    def fill(self, g: dict) -> None:
        self.list.setVisible(bool(g.get("colorways")))
        cur = self.list.currentItem().data(Qt.UserRole) if self.list.currentItem() else None
        self.list.clear()
        for cw in g.get("colorways", []):
            it = QListWidgetItem(swatch_icon(FD.colorway_swatches(cw, g=g)), cw["name"])
            it.setData(Qt.UserRole, cw["id"])
            self.list.addItem(it)
            if cw["id"] == cur:
                self.list.setCurrentItem(it)
        self._sync()

    def _sync(self) -> None:
        for b in self.need:
            b.setEnabled(self.list.currentItem() is not None)

    def _op(self, name: str) -> None:
        it = self.list.currentItem()
        if name in ("save", "brand"):
            self.op.emit(name, "")
        elif it is not None:
            self.op.emit(name, it.data(Qt.UserRole))


class WashBox(QWidget):
    wash = Signal(str, float, bool)             # lavado, intensidad, final

    def __init__(self, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.chips = {}
        ws = []
        for k, nm in FD.WASHES:
            b = UI.chip(nm)
            b.clicked.connect(lambda _, kk=k: self.wash.emit(kk, self.amount.value() / 100.0, True))
            self.chips[k] = b
            ws.append(b)
        v.addWidget(UI.flow(ws, 4))
        v.addWidget(_field("Intensidad"))
        self.amount = QSlider(Qt.Horizontal)
        self.amount.setRange(10, 100)
        self.amount.sliderReleased.connect(lambda: self.wash.emit(self.cur, self.amount.value() / 100.0, True))
        v.addWidget(self.amount)
        self.cur = "none"
        note = QLabel("Simulación visual: el lavado también aclara el estampado, y las costuras y los bajos se "
                      "gastan más.")
        note.setObjectName("fashNote")
        note.setWordWrap(True)
        v.addWidget(note)

    def fill(self, g: dict) -> None:
        w = g.get("wash") or {}
        self.cur = w.get("id", "none")
        for k, b in self.chips.items():
            b.setChecked(k == self.cur)
        self.amount.blockSignals(True)
        self.amount.setValue(int(round(float(w.get("amount", 0.6)) * 100)))
        self.amount.blockSignals(False)
        self.amount.setEnabled(self.cur != "none")


class LiningBox(QWidget):
    lining = Signal(str)                         # "" = sin forro

    def __init__(self, parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.btn = ColorButton("Forro de la capucha", clearable=True)
        self.btn.picked.connect(self.lining.emit)
        row.addWidget(self.btn, 1)
        b = QPushButton("Sin forro")
        b.setObjectName("ghost")
        b.clicked.connect(lambda: self.lining.emit(""))
        row.addWidget(b)

    def fill(self, g: dict) -> None:
        self.btn.set_color(g.get("lining"))


class LabelBox(QWidget):
    """Forma de la etiqueta del cuello (fashion_doc.LABEL_SHAPES)."""
    shape = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.cb = QComboBox()
        for k, n in FD.LABEL_SHAPES:
            self.cb.addItem(n, k)
        self.cb.currentIndexChanged.connect(lambda _i: self.shape.emit(self.cb.currentData()))
        row.addWidget(self.cb, 1)

    def fill(self, g: dict) -> None:
        self.cb.blockSignals(True)
        self.cb.setCurrentIndex(max(0, self.cb.findData(FD.label_shape(g))))
        self.cb.blockSignals(False)


# ------------------------------------------------------------------ dorsal

class JerseyDialog(QDialog):
    """Nombre y número de una equipación: crea las capas en la espalda (y el número pequeño delante)."""

    def __init__(self, parent=None, dark: bool = False):
        super().__init__(parent)
        self.setWindowTitle("Dorsal")
        f = QFormLayout(self)
        self.name = QLineEdit()
        self.name.setPlaceholderText("Nombre (opcional)")
        self.number = QLineEdit()
        self.number.setPlaceholderText("10")
        self.number.setMaxLength(3)
        self.font = QFontComboBox()
        self.font.setCurrentFont(QFont("Arial Black"))
        self.color = ColorButton("Color del dorsal")
        self.color.set_color("#FFFFFF" if dark else "#141414")
        self.color.picked.connect(self.color.set_color)
        self.outline = ColorButton("Contorno", clearable=True)
        self.outline.picked.connect(self.outline.set_color)
        self.front = QCheckBox("Número pequeño también delante")
        self.front.setChecked(True)
        f.addRow("Nombre", self.name)
        f.addRow("Número", self.number)
        f.addRow("Fuente", self.font)
        f.addRow("Color", self.color)
        f.addRow("Contorno", self.outline)
        f.addRow("", self.front)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Añadir")
        bb.button(QDialogButtonBox.Cancel).setText("Cancelar")
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def _ok(self) -> None:
        if self.name.text().strip() or self.number.text().strip():
            self.accept()

    def values(self) -> dict:
        return {"name": self.name.text(), "number": self.number.text(), "font": self.font.currentFont().family(),
                "color": self.color.color or "#141414", "outline": self.outline.color,
                "outline_w": 6.0 if self.outline.color else 0.0, "front": self.front.isChecked()}


def ask_rename(parent, current: str) -> str | None:
    t, ok = QInputDialog.getText(parent, "Renombrar la combinación", "Nombre:", text=current)
    return t.strip() if ok and t.strip() else None
