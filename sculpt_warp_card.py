"""La ficha de «Doblar» y «Retorcer» de SCULPT: cuántos grados, cuánta zona hace la curva, hacia dónde y qué lado se mueve.

Es una sola pieza, en el mismo sitio que la de las líneas (`sculpt_line_card`). Solo se ve con una de esas dos herramientas.
"""
from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QVBoxLayout, QWidget

import settings_link as SL
from sculpt import warp as WP

tr = SL.tr
ALONG = ((1, "A lo alto"), (0, "A lo ancho"), (2, "A lo hondo"))
TO = {0: "De lado", 1: "Arriba y abajo", 2: "Adelante y atrás"}


class WarpCard(QWidget):
    def __init__(self, ui):
        super().__init__()
        from sculpt_panels import Amount, button, label
        self.v = ui.v
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(7)
        self.what = label("", "fmHint")
        lay.addWidget(self.what)
        self.angle = Amount("Grados", -180, 180, "°", "Arrastra en la figura, o escribe el número", 0)
        self.angle.moved.connect(lambda x: self.v.warp_to(angle=x))
        self.zone = Amount("Zona", 0.5, 60, "mm", "La franja que hace la curva: poca, un codo; mucha, un arco")
        self.zone.moved.connect(lambda x: self.v.warp_to(zone=x))
        lay.addWidget(self.angle)
        lay.addWidget(self.zone)
        self.ways = QWidget()
        r = QHBoxLayout(self.ways)
        r.setContentsMargins(0, 0, 0, 0)
        r.setSpacing(6)
        self.axis, self.to = QComboBox(), QComboBox()
        for k, t in ALONG:
            self.axis.addItem(tr(t), k)
        self.axis.setAccessibleName(tr("A lo largo de qué"))
        self.axis.setToolTip(tr("Hacia dónde es larga la pieza que se dobla"))
        self.axis.activated.connect(lambda _i: self.v.warp_to(axis=self.axis.currentData()))
        self.to.setAccessibleName(tr("Hacia dónde se dobla"))
        self.to.activated.connect(lambda _i: self.v.warp_to(to=self.to.currentData()))
        r.addWidget(self.axis, 1)
        r.addWidget(self.to, 1)
        lay.addWidget(self.ways)
        self.flip = button("Que se mueva el otro lado", lambda: self.v.warp_to(flip=not self.v.bend["w"]["flip"]), "Un lado se queda quieto y el otro gira")
        lay.addWidget(self.flip)
        self.note = label("Con tantos grados y tan poca zona se arruga por dentro: sube la zona", "fmHint")
        lay.addWidget(self.note)
        self.all = QCheckBox(tr("Toda la figura"))
        self.all.setToolTip(tr("Dobla todas las partes a la vez. Sin marcar, la que tocas y lo que lleva encima"))
        self.all.clicked.connect(lambda on: self.v.set_bend_all(on))
        lay.addWidget(self.all)

    def sync(self) -> None:
        v = self.v
        self.setVisible(v.kind in WP.KINDS)
        if v.kind not in WP.KINDS:
            return
        b = v.bend
        for x in (self.angle, self.zone, self.ways, self.flip, self.note):
            x.setVisible(b is not None)
        self.all.setChecked(v.bend_all)
        bend = v.kind == "bend"
        self.what.setText(tr(("Toca la figura por donde quieras doblarla y arrastra" if bend else "Toca la figura y arrastra de lado para retorcerla") if b is None else
                             "Lo tapado con la máscara no se mueve"))
        if b is None:
            return
        w = b["w"]
        most = 180 if bend else 720
        if self.angle.bar.maximum() != most:
            self.angle.range(-most, most)
        long = float((b["pts"].max(axis=0) - b["pts"].min(axis=0))[w["axis"]])
        if not self.zone.bar.isSliderDown():
            self.zone.range(0.5, max(1.0, round(long, 1)))
        self.angle.put(w["angle"])
        self.zone.put(w["zone"])
        self.axis.setCurrentIndex(self.axis.findData(w["axis"]))
        self.to.clear()
        for k in WP.SIDE[w["axis"]]:
            self.to.addItem(tr(TO[k]), k)
        self.to.setCurrentIndex(max(0, self.to.findData(w["to"])))
        self.to.setVisible(bend)
        self.note.setVisible(WP.tight(b["pts"], w))
