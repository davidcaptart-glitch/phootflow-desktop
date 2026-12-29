"""La ficha de lo que sale de una línea en SCULPT (tubo, mechón, cuerda, trenza, cuentas): se cambia después sin volver a dibujar.

Es una sola pieza: en el marco nuevo va en la página «Partes»; en el de siempre, con los reguladores de la parte elegida.
"""
from __future__ import annotations

from PySide6.QtWidgets import QVBoxLayout, QWidget

import settings_link as SL
from sculpt import tube as TB

tr = SL.tr
ROWS = (("width", "Grosor", 0.2, 60, "mm", "De lado a lado, donde es más gordo", 1), ("root", "Arranque", 5, 100, "%", "Lo gordo que empieza, respecto al medio", 0),
        ("tip", "Punta", 3, 100, "%", "Lo gordo que acaba: poco, en punta", 0), ("flat", "Alto", 20, 100, "%", "100 = redondo; menos, aplastado contra la figura", 0),
        ("turns", "Vueltas", -40, 40, "", "Lo que se retuerce de un extremo al otro; en negativo, hacia el otro lado", 1),
        ("lift", "Despegue", -100, 300, "%", "0 = medio metido en la figura; 100 = posado encima", 0))
ONLY = {"tube": ("width", "root", "tip", "flat", "turns", "lift"), "lock": ("width", "root", "tip", "flat", "turns", "lift"), "rope": ("width", "root", "tip", "turns", "lift"),
        "braid": ("width", "root", "tip", "turns", "lift"), "beads": ("width", "root", "tip", "lift")}


class LineCard(QWidget):
    def __init__(self, ui):
        super().__init__()
        from sculpt_panels import Amount, button, label
        self.v = ui.v
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(7)
        self.what = label("", "fmHint")
        lay.addWidget(self.what)
        self.rows = {}
        for k, name, lo, hi, unit, tip, dec in ROWS:
            w = self.rows[k] = Amount(name, lo, hi, unit, tip, dec)
            w.moved.connect(lambda x, k=k: self.v.nudge(k, x / 100 if ROWS_PCT[k] else x))
            lay.addWidget(w)
        self.apart = button("La próxima, en otra parte", self.v.line_apart, "Para darle otro color, otro grosor u otra forma")
        self.apart.setCheckable(True)
        lay.addWidget(self.apart)

    def sync(self) -> None:
        """Con la parte elegida: sus líneas o, si ya se ha esculpido, por qué no se cambian."""
        p = self.v.part
        cs = self.v.model.curves(p["id"]) if p is not None else []
        old = (p["own"] or {}).get("curves") if p is not None else None
        self.setVisible(bool(old))
        for k, w in self.rows.items():
            w.setVisible(bool(cs) and k in ONLY[cs[0]["type"]])
        self.apart.setVisible(bool(cs))
        self.apart.setChecked(self.v._apart)
        if not old:
            return
        if not cs:
            self.what.setText(tr("Ya está esculpida. Para volver a cambiar su grosor o su punta, quita antes lo esculpido"))
            return
        c = cs[0]
        self.what.setText(tr(TB.KINDS[c["type"]][0]) + " · " + (tr("1 línea") if len(cs) == 1 else f"{len(cs)} " + tr("líneas: cambian todas a la vez")))
        big = max(4.0, 3 * c["width"])
        if not self.rows["width"].bar.isSliderDown():
            self.rows["width"].range(0.2, round(big, 1))
        for k, w in self.rows.items():
            w.put(c[k] * (100 if ROWS_PCT[k] else 1))


ROWS_PCT = {r[0]: r[4] == "%" for r in ROWS}
