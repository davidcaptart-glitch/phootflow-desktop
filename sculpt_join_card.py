"""La ficha «Unir o restar» de SCULPT: con qué otra parte y qué se hace. Mientras está abierta, la figura enseña por dónde se cortan.

Es una sola pieza, en el mismo sitio que la de las líneas y la de doblar.
"""
from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QComboBox, QGridLayout, QVBoxLayout, QWidget

import settings_link as SL
from sculpt import doc as D
from sculpt import exact as EX

tr = SL.tr


class JoinCard(QWidget):
    def __init__(self, ui):
        super().__init__()
        from sculpt_panels import button, label
        self.v = ui.v
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(7)
        self.open = button("Unir o restar con otra…", lambda: self.v.join_start() if self.v.joining is None else self.v.join_end(),
                           "Dos partes en una sola piel, o un hueco con la forma de la otra")
        self.open.setCheckable(True)
        lay.addWidget(self.open)
        self.other = QComboBox()
        self.other.setAccessibleName(tr("Con qué parte"))
        self.other.activated.connect(lambda _i: self.v.join_with(self.other.currentData()))
        lay.addWidget(self.other)
        self.what = label("", "fmHint")
        lay.addWidget(self.what)
        self.does = QWidget()
        r = QGridLayout(self.does)
        r.setContentsMargins(0, 0, 0, 0)
        r.setSpacing(6)
        self.ops = {}
        for n, (op, t, tip) in enumerate((("add", "Unir", "Una sola piel: lo de dentro desaparece"), ("cut", "Restar", "Quita a la elegida lo que ocupa la otra: un agujero, una ranura"),
                           ("common", "Lo común", "Se queda solo donde están las dos a la vez"),
                           ("split", "Partir", "Dos trozos que encajan: la elegida sin la otra, y lo que le quita, aparte"))):
            b = self.ops[op] = button(t, lambda op=op: self.v.join(op), tip)
            r.addWidget(b, n // 2, n % 2)
        lay.addWidget(self.does)
        self.keep = QCheckBox(tr("Conservar también la otra parte"))
        self.keep.setToolTip(tr("Para hacer varios agujeros con la misma, o para que encaje en su hueco"))
        lay.addWidget(self.keep)
        self.exact = QCheckBox(tr("Aristas exactas"))
        self.exact.setChecked(True)
        self.exact.setToolTip(tr("El canto sale vivo y lo que no toca el corte se queda igual. Sin marcar, se rehace con triángulos parejos: mejor si vas a esculpir justo encima del corte"))
        self.exact.clicked.connect(lambda _on: self.v.ui.sync())
        lay.addWidget(self.exact)

    def sync(self) -> None:
        v = self.v
        parts = v.model.doc["parts"]
        self.setVisible(len(parts) > 1 and v.part is not None and not v.step and v.kind == "")
        on = v.joining is not None and any(p["id"] == v.joining["with"] for p in parts)              # la otra puede no estar ya: figura nueva, deshacer
        self.open.setChecked(on)
        for w in (self.other, self.what, self.does, self.keep):
            w.setVisible(on)
        self.exact.setVisible(on and EX.available())
        if not on:
            return
        self.other.blockSignals(True)
        self.other.clear()
        for p in reversed(parts):
            if p["id"] != v.sel:
                self.other.addItem(p["name"], p["id"])
        self.other.setCurrentIndex(self.other.findData(v.joining["with"]))
        self.other.blockSignals(False)
        cut, lines = v.joining["with"], v.joining["lines"]
        name = D.get(v.model.doc, cut)["name"]
        touch = lines is not None and (len(lines) > 0 or v.joining["inside"])
        self.what.setText(tr("Mirando por dónde se cortan…") if lines is None else
                          tr("No se tocan. Mete una en la otra con Mover") if not touch else
                          tr("La línea de la figura es el corte. Restar quita a «{a}» lo que ocupa «{b}»").format(a=v.part["name"], b=name))
        bad = next((D.get(v.model.doc, i)["name"] for i in v.joining["bad"]), "") if touch and EX.available() and self.exact.isChecked() else ""
        if bad:
            self.what.setText(f"«{bad}» {tr(EX.OPEN)}. {tr('Quita «Aristas exactas» para hacerlo con triángulos parejos')}")
        for b in self.ops.values():
            b.setEnabled(touch and not bad and not v.busy)
