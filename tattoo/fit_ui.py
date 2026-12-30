"""«Ajustar el cuerpo» (D-533, lámina aprobada): de lo que mide la cinta al cuerpo del cliente.

Se escribe lo medido o se tira de un punto en la vista; lo demás se calcula. El panel solo dice qué cuerpo sale (`changed`); ponerlo en el
proyecto y guardarlo en la ficha del cliente es de `try3d`. Siempre se parte del cuerpo de antes de ajustar, no del ya ajustado: así una
medida corregida no arrastra las anteriores.
"""
from __future__ import annotations

import json
import re

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import QGridLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

import theme as T
import workspaces.view_kit as VK
from body3d import figure as F
from body3d import fit as FT

HELP = {"chest": "Por debajo de las axilas, donde más mide, con los brazos sueltos.", "waist": "En lo más estrecho, sin meter tripa.",
        "hips": "Donde más mide, con los pies juntos.", "arm": "Brazo suelto, a media altura entre el hombro y el codo. Cinta ajustada, sin apretar.",
        "forearm": "Un poco por debajo del codo, donde más mide.", "wrist": "Justo encima del hueso de la muñeca.",
        "thigh": "De pie, un poco por encima de media altura entre la cadera y la rodilla.", "calf": "De pie, donde más mide.",
        "height": "Descalzo, con la espalda en la pared.", "arm_length": "Del hombro al codo.", "forearm_length": "Del codo a la muñeca.",
        "thigh_length": "De la cadera a la rodilla.", "calf_length": "De la rodilla al tobillo."}
TAGS = {"tape": ("con cinta", "OK"), "eye": ("a ojo", "WARN"), "": ("calculado", "MUTED")}
LIMITS = (30.0, 2500.0)                      # mm: lo demás es un error al escribir


def line(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setWordWrap(True)
    return lab


def cm(mm: float) -> str:
    return f"{mm / 10:.1f}".replace(".", ",")


def read_cm(text: str) -> float | None:
    """«33,8», «33.8 cm» → 338.0. None si está vacío; ValueError si no es una medida."""
    t = text.strip().lower().removesuffix("cm").strip().replace(",", ".")
    if not t:
        return None
    if not re.fullmatch(r"\d{1,3}(\.\d{1,2})?", t) or not LIMITS[0] <= float(t) * 10 <= LIMITS[1]:
        raise ValueError(text)
    return float(t) * 10


class FitPanel(QWidget):
    changed = Signal(object, str, str)       # el cuerpo que sale, qué medida ha cambiado y si es un tirón (varios seguidos son un solo Ctrl+Z)
    back = Signal()                          # volver al de antes
    other = Signal()                         # partir de otro cuerpo
    focus = Signal(str)                      # la medida que se está escribiendo: se resalta en la vista

    def __init__(self):
        super().__init__()
        self.start, self.want, self.now, self._busy = F.clean({}), {}, {}, False
        self._known: dict = {}                                                               # lo medido de cada cuerpo que se ha visto: deshacer lo recupera
        self.key = "arm"
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 14, 16, 14)
        v.setSpacing(8)
        t = QLabel("Ajustar a tu cliente")
        t.setObjectName("h1")
        v.addWidget(t)
        v.addWidget(VK.note("Escribe lo que mide la cinta, en centímetros. El cuerpo cambia al momento.", "muted"))
        self.grid = g = QGridLayout()
        g.setHorizontalSpacing(6)
        g.setVerticalSpacing(5)
        g.setColumnStretch(3, 1)
        self.f, self.tag, self.was, self.name = {}, {}, {}, {}
        for i, k in enumerate(("height", *FT.KEYS)):
            lab = self.name[k] = line(FT.NAMES[k])
            lab.setWordWrap(False)
            e = self.f[k] = QLineEdit()
            e.setFixedWidth(66)
            e.setAccessibleName(FT.NAMES[k])
            e.setToolTip("En centímetros. Bórralo para que se vuelva a calcular." if k != "height" else "En centímetros.")
            e.editingFinished.connect(lambda x=k: self._typed(x))
            e.installEventFilter(self)
            lab.setBuddy(e)
            tag = self.tag[k] = QLabel("")
            tag.setAlignment(Qt.AlignCenter)
            was = self.was[k] = VK.note("", "faint")
            was.setWordWrap(False)
            for j, w in enumerate((lab, e, tag, was)):
                g.addWidget(w, i, j)
        v.addLayout(g)
        self.b_long = VK.button("Largo de brazos y piernas", "ghost")
        self.b_long.setCheckable(True)
        self.b_long.toggled.connect(self._long)
        v.addWidget(self.b_long)
        c = VK.Card()
        self.h_title, self.h_text = line(""), VK.note("", "muted")
        c.add(self.h_title)
        c.add(self.h_text)
        v.addWidget(c)
        self.say = VK.note("", "warn")
        v.addWidget(self.say)
        v.addWidget(VK.note("Es un parecido, no una medida. Los dos lados cambian a la vez. Antes de tatuar, mide sobre la piel.", "warn"))
        self.saved = VK.note("", "faint")
        v.addWidget(self.saved)
        h = QVBoxLayout()
        h.setSpacing(6)
        self.b_back = VK.button("Volver al de antes", "ghost", "undo")
        self.b_back.clicked.connect(self.back)
        self.b_other = VK.button("Partir de otro cuerpo…", "ghost")
        self.b_other.clicked.connect(self.other)
        h.addWidget(self.b_back)
        h.addWidget(self.b_other)
        v.addLayout(h)
        v.addStretch(1)
        self._long(False)
        self._help("arm")

    def _long(self, on: bool) -> None:
        for k in FT.LENGTHS:
            for w in (self.name[k], self.f[k], self.tag[k], self.was[k]):
                w.setVisible(on)
        self.tag["height"].setVisible("height" in self.want)
        self.b_long.setText("Largo de brazos y piernas  " + ("▴" if on else "▾"))

    def _help(self, k: str) -> None:
        self.key = k
        n = FT.NAMES[k].lower()
        self.h_title.setText(("Cómo medir " + ("la " if k in ("height", "waist", "hips", "wrist") else "el ") + n))
        self.h_text.setText(HELP[k])

    def eventFilter(self, o, e) -> bool:
        if e.type() == QEvent.FocusIn:
            k = next((k for k, f in self.f.items() if f is o), "")
            if k:
                self._help(k)
                self.focus.emit(k)
        return False

    # ------------------------------------------------------------------
    @staticmethod
    def _id(spec: dict) -> str:
        return json.dumps(F.clean(spec), sort_keys=True)

    def begin(self, spec: dict, want: dict | None = None) -> None:
        """Se abre el panel con este cuerpo: desde aquí se cuenta «antes»."""
        self.start, self.want = F.clean(spec), {k: {"mm": v["mm"], "how": v["how"]} for k, v in (want or {}).items()}
        self._known = {self._id(spec): dict(self.want)}
        self.before = FT.measures(self.start)
        self.show_spec(spec)

    def show_spec(self, spec: dict, short: dict | None = None) -> None:
        """El cuerpo que hay ahora en el proyecto, también tras deshacer."""
        self.want = dict(self._known.get(self._id(spec), self.want if short is not None else {}))
        self.now = FT.measures(spec)
        for k, e in self.f.items():
            w = self.want.get(k)
            e.setText(cm(w["mm"] if w and w["how"] == "tape" else self.now[k]))
            text, color = TAGS[w["how"] if w else ""]
            self.tag[k].setText(text)
            self.tag[k].setVisible((k != "height" or bool(w)) and (k not in FT.LENGTHS or self.b_long.isChecked()))
            c = getattr(T, color)
            self.tag[k].setStyleSheet(f"color: {c}; background: {VK.mix(c, T.SURFACE, 0.16)}; border-radius: 3px; padding: 2px 5px;")
            old = self.before[k]
            self.was[k].setText(f"antes {cm(old)}" if abs(old - self.now[k]) >= 0.5 else "")
        self.tell(FT.text(short) if short else "")
        self.b_back.setEnabled(self._id(spec) != self._id(self.start))

    def _typed(self, k: str) -> None:
        if self._busy:
            return
        try:
            mm = read_cm(self.f[k].text())
        except ValueError:
            self.tell(f"{FT.NAMES[k]}: escribe una medida en centímetros, como 33,8.")
            return
        w = self.want.get(k)
        shown = w["mm"] if w and w["how"] == "tape" else self.now[k]
        if mm is not None and cm(mm) == cm(shown):                                           # se ha pasado por la casilla sin cambiarla
            return
        self.put(k, mm, "tape")

    def put(self, k: str, mm: float | None, how: str) -> bool:
        """Una medida nueva (None: vuelve a calcularse). False si ese cuerpo no puede ser."""
        want = {a: b for a, b in self.want.items() if a != k}
        if mm is not None:
            want[k] = {"mm": round(float(mm), 1), "how": how}
        try:
            r = FT.fit(self.start, {a: b["mm"] for a, b in want.items()})
        except F.BodyError as e:
            self.tell(str(e))
            self._busy = True
            self.f[k].setText(f"{cm(self.now[k])} cm")
            self._busy = False
            return False
        if how == "eye" and k in r["short"]:                                                 # tirando no se pide más de lo que llega
            want[k]["mm"] = round(r["measures"][k], 1)
            r["short"].pop(k)
        self.want = want
        self._known[self._id(r["spec"])] = dict(want)
        self._help(k)
        self.show_spec(r["spec"], r["short"])
        self.changed.emit(r["spec"], k, how)
        return True

    def say_saved(self, text: str) -> None:
        self.saved.setText(text)

    def tell(self, text: str) -> None:
        self.say.setText(text)
        self.say.setVisible(bool(text))
