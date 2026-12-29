"""«Tornillería» al añadir una pieza a un ensamblaje: tornillos, tuercas y rodamientos por su medida, sin dibujarlos (`forms.hardware`)."""
from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QGridLayout, QLineEdit, QVBoxLayout, QWidget

import settings_link as SL
from forms import draft as DR
from forms import hardware as HW
from forms import holes as HO

tr = SL.tr


class Picker(QWidget):
    """Qué es, su medida y, si es un tornillo, su largo. `picked()` = (tipo, medida, largo) o None."""

    def __init__(self):
        from forms_panels import label
        super().__init__()
        self.changed = lambda: None                            # lo pone quien la usa
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        g = QGridLayout()
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(8)
        g.setColumnStretch(1, 1)
        self.kind, self.size, self.long = QComboBox(), QComboBox(), QLineEdit("20")
        for k, t in (("screw", "Tornillo de cabeza cilíndrica (Allen)"), ("nut", "Tuerca hexagonal"), ("bearing", "Rodamiento de bolas")):
            self.kind.addItem(tr(t), k)
        self.names = {}
        for i, (k, t, w) in enumerate((("kind", "Qué es", self.kind), ("size", "Medida", self.size), ("long", "Largo, sin la cabeza (mm)", self.long))):
            self.names[k] = label(t, "fmHint", False)
            g.addWidget(self.names[k], i, 0)
            g.addWidget(w, i, 1)
            w.setAccessibleName(tr(t))
        lay.addLayout(g)
        self.what = label("", "fmBody")
        lay.addWidget(self.what)
        lay.addWidget(label("Van simplificados: sin la hélice de la rosca, sin redondeos y, el rodamiento, sin sus bolas. Sirven para montar, comprobar choques y contar piezas."))
        lay.addStretch(1)
        self.kind.currentIndexChanged.connect(self._sizes)
        self.size.currentIndexChanged.connect(self._say)
        self.long.textChanged.connect(self._say)
        self._sizes()

    def _sizes(self, *_a) -> None:
        k = self.kind.currentData()
        self.size.blockSignals(True)
        self.size.clear()
        for s, v in HW.TABLES[k].items():
            self.size.addItem(s if k != "bearing" else "{} · {} × {} × {} mm".format(s, *map(HO.num, v)), s)
        self.size.setCurrentIndex(max(0, self.size.findData("608" if k == "bearing" else "M4")))
        self.size.blockSignals(False)
        for w in (self.names["long"], self.long):
            w.setVisible(k == "screw")
        self._say()

    def _say(self, *_a) -> None:
        k, s = self.kind.currentData(), self.size.currentData()
        v = HW.TABLES[k][s]
        self.what.setText(tr({"screw": "Cabeza de Ø {} × {} mm, llave Allen de {}.", "nut": "{} mm entre caras y {} de alto.",
                              "bearing": "Eje de {} mm, {} por fuera y {} de ancho."}[k]).format(*map(HO.num, v[:3])))
        self.changed()

    def picked(self) -> tuple | None:
        k = self.kind.currentData()
        n = DR.number(self.long.text().strip().removesuffix("mm").strip()) if k == "screw" else None
        return None if k == "screw" and (n is None or not 1 <= n <= HW.LONGEST) else (k, self.size.currentData(), n)
