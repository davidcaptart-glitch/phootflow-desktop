"""«Mi impresora y mis materiales» en lo mínimo para trabajar, y los avisos de la primera vez con resina (Qt).

Lo que no se sabe se deja vacío: no hay medidas, precios ni tiempos de fábrica. La pantalla completa espera a su lámina.
"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit, QScrollArea, QVBoxLayout, QWidget)

import icons as I
import workspaces.view_kit as VK

from . import cards as K

KIND = {"resin": "Resina", "filament": "Filamento"}
MIRROR = ((None, "No lo sé"), (False, "No"), (True, "Sí"))
FIELDS = {
    ("printer", ""): (("x_mm", "Ancho de la zona de impresión", "mm"), ("y_mm", "Fondo", "mm"), ("z_mm", "Alto", "mm"), ("margin_mm", "Margen que no usas en los bordes", "mm"),
                      ("layer_mm", "Altura de capa", "mm"), ("min_wall_mm", "Pared mínima", "mm")),
    ("printer", "resin"): (("lift_s", "Entre capa y capa, sin contar la luz", "s"), ("px_x", "Puntos de la pantalla a lo ancho", ""), ("px_y", "Puntos de la pantalla a lo largo", "")),
    ("printer", "filament"): (("nozzle_mm", "Boquilla", "mm"), ("overhang_deg", "Inclinación que aguanta sin soportes, desde la vertical", "°")),
    ("printer", "end"): (("watts", "Consumo", "W"), ("hour_price", "Lo que te cuesta cada hora de uso", "€")),
    ("material", ""): (("density", "Densidad", "g/cm³"), ("price", "Precio", "€"), ("min_wall_mm", "Pared mínima", "mm")),
    ("material", "resin"): (("exposure_s", "Luz por capa", "s"), ("bottom_exposure_s", "Luz en las primeras capas", "s"), ("bottom_layers", "Cuántas primeras capas", "")),
}


def says(v) -> str:
    return "" if v is None else f"{v:g}".replace(".", ",")


class CardDialog(QDialog):
    """Una ficha. `got` es la guardada; None si se cierra sin guardar."""

    def __init__(self, cfg: str, what: str, card: dict | None = None, kind: str = "", parent=None):
        super().__init__(parent)
        self.lib, self.what, self.got = K.Library(cfg, what), what, None
        self.card = dict(card or {})
        self.setWindowTitle("Mi impresora" if what == "printer" else "Mi material")
        self.setMinimumSize(520, 420)
        v = QVBoxLayout(self)
        t = QLabel(self.windowTitle())
        t.setObjectName("h1")
        v.addWidget(t)
        v.addWidget(VK.note("Copia los datos de tu máquina o de tu bote. Lo que no sepas, déjalo vacío: no se inventa nada, y lo que dependa de ello se avisa.", "muted"))
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        self.form = QFormLayout(body)
        self.form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        area.setWidget(body)
        v.addWidget(area, 1)
        self.name = QLineEdit(self.card.get("name") or "")
        self.name.setPlaceholderText("Un nombre para reconocerla")
        self.form.addRow("Nombre", self.name)
        self.kind = QComboBox()
        for k, n in KIND.items():
            self.kind.addItem(n, k)
        self.kind.setCurrentIndex(max(0, self.kind.findData(self.card.get("kind") or kind)))
        self.form.addRow("Tipo", self.kind)
        self.start = None
        if what == "material" and not card:
            self.start = QComboBox()
            self.start.addItem("Empezar vacía", None)
            for m in K.starters():
                self.start.addItem(m["name"], m)
            self.start.activated.connect(self._start)
            self.form.addRow("Partir de", self.start)
        self.edits: dict[str, QLineEdit] = {}
        for part in ("", "resin", "filament", "end"):
            for key, label, unit in FIELDS.get((what, part), ()):
                e = QLineEdit(says(self.card.get(key)))
                e.setPlaceholderText("no lo sé" + (f" · {unit}" if unit else ""))
                e.setAccessibleName(label)
                e.setProperty("part", part)
                self.edits[key] = e
                self.form.addRow(label + (f" ({unit})" if unit else ""), e)
        self.per = self.mirror = None
        if what == "material":
            self.per = QComboBox()
            for k, n in ((None, "No lo sé"), ("kg", "por kilo"), ("l", "por litro")):
                self.per.addItem(n, k)
            self.per.setCurrentIndex(max(0, self.per.findData(self.card.get("per"))))
            self.form.insertRow(self.form.getWidgetPosition(self.edits["price"])[0] + 1, "El precio es", self.per)
            self.source = QLineEdit(self.card.get("source") or "")
            self.source.setPlaceholderText("La etiqueta, la web del fabricante…")
            self.form.addRow("De dónde salen los datos", self.source)
        else:
            self.mirror = QComboBox()
            for k, n in MIRROR:
                self.mirror.addItem(n, k)
            self.mirror.setCurrentIndex([k for k, _n in MIRROR].index(self.card.get("mirror") if isinstance(self.card.get("mirror"), bool) else None))
            self.form.addRow("Pide las imágenes en espejo", self.mirror)
        self.kind.currentIndexChanged.connect(self._kind)
        self._kind()
        self.warn = VK.note("", "warn")
        self.warn.hide()
        v.addWidget(self.warn)
        h = QHBoxLayout()
        h.addStretch(1)
        no, ok = VK.button("Cancelar"), VK.button("Guardar", "primary")
        ok.setDefault(True)
        no.clicked.connect(self.reject)
        ok.clicked.connect(self.save)
        h.addWidget(no)
        h.addWidget(ok)
        v.addLayout(h)

    def _kind(self) -> None:
        k = self.kind.currentData()
        for e in self.edits.values():
            if e.property("part") in K.KINDS:
                self.form.setRowVisible(e, e.property("part") == k)
        if self.mirror is not None:
            self.form.setRowVisible(self.mirror, k == "resin")
        if self.start is not None:
            self.form.setRowVisible(self.start, k == "filament")

    def _start(self) -> None:
        m = self.start.currentData()
        if m:
            self.edits["density"].setText(says(m["density"]))
            self.source.setText(m["source"])
            self.name.setText(self.name.text() or m["name"])

    def values(self) -> dict:
        d = {**self.card, "name": self.name.text().strip(), "kind": self.kind.currentData(), **{k: e.text().strip() or None for k, e in self.edits.items()}}
        if self.per is not None:
            d.update(per=self.per.currentData(), source=self.source.text().strip())
        if self.mirror is not None:
            d["mirror"] = self.mirror.currentData()
        return d

    def save(self) -> None:
        d = self.values()
        m = self.lib.clean(d)
        bad = [e.accessibleName() for k, e in self.edits.items() if e.text().strip() and m.get(k) is None]
        if not d["name"]:
            bad.insert(0, "el nombre")
        if bad:
            self.warn.setText("Revisa: " + ", ".join(bad))
            self.warn.show()
            return
        try:
            self.got = self.lib.save(m)
        except OSError as e:
            self.warn.setText(f"No se ha podido guardar: {e.strerror or e}")
            self.warn.show()
            return
        self.accept()


SAFETY = (("hand", "Ponte guantes", "Con la resina líquida y con las piezas sin lavar: tocarla muchas veces puede dar alergia. Si te cae en la piel, agua y jabón."),
          ("waves", "Ventila", "Lo que pida la ficha de seguridad de tu resina: cada una es distinta."),
          ("zap", "El alcohol de lavar arde", "Ni llamas ni chispas cerca."),
          ("warn", "No es para comer ni para la piel", "PhootFlow no puede decirte que una pieza valga para alimentos, para llevarla puesta o para uso médico."))


class SafetyDialog(QDialog):
    """«Antes de usar resina». La ficha de seguridad se enlaza desde el material: el archivo no se copia."""

    def __init__(self, cfg: str, material: dict | None, color: str, parent=None):
        super().__init__(parent)
        self.lib, self.material = K.Library(cfg, "material"), material
        self.setWindowTitle("Antes de usar resina")
        self.setMinimumWidth(640)
        v = QVBoxLayout(self)
        v.setContentsMargins(26, 22, 26, 22)
        v.setSpacing(12)
        t = QLabel("Antes de usar resina")
        t.setObjectName("h1")
        v.addWidget(t)
        v.addWidget(VK.note("Sale la primera vez. Luego lo tienes en el menú de la impresora.", "muted"))
        for icon, title, text in SAFETY:
            h = QHBoxLayout()
            h.setSpacing(14)
            ic = QLabel()
            ic.setPixmap(I.icon(icon, 22, color).pixmap(22, 22))
            h.addWidget(ic, 0, Qt.AlignVCenter)
            lab = QLabel(f"<b>{title}</b><br>{text}")
            lab.setWordWrap(True)
            h.addWidget(lab, 1)
            v.addLayout(h)
        h = QHBoxLayout()
        self.b_sheet = VK.button("")
        self.b_sheet.clicked.connect(self.sheet)
        self.b_sheet.setEnabled(bool(material))
        if not material:
            self.b_sheet.setToolTip("Haz antes la ficha de tu resina")
        ok = VK.button("Entendido", "primary")
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        h.addWidget(self.b_sheet)
        h.addStretch(1)
        h.addWidget(ok)
        v.addLayout(h)
        self._say()

    def _path(self) -> str:
        p = (self.material or {}).get("sds") or ""
        return p if os.path.isfile(p) else ""

    def _say(self) -> None:
        self.b_sheet.setText("Abrir la ficha de seguridad" if self._path() else "Añadir la ficha de seguridad…")

    def _open(self, path: str) -> None:
        os.startfile(path)  # noqa: S606 — el documento del propio usuario, con su programa

    def _choose(self) -> str:
        return QFileDialog.getOpenFileName(self, "La ficha de seguridad de tu resina", "", "Documentos (*.pdf *.jpg *.jpeg *.png)")[0]

    def sheet(self) -> None:
        if self._path():
            self._open(self._path())
        elif path := self._choose():
            self.material = self.lib.save({**self.material, "sds": path})
            self._say()
