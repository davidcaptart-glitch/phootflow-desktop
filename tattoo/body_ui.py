"""«Configurar el cuerpo» (láminas D-319 y D-321): el panel y el recuadro que enseña que el tatuaje no cambia.

Cambia el cuerpo, no el tatuaje. El panel solo dice qué ficha se quiere (`changed`); guardarla en el proyecto es de `try3d`.
«Caída del pecho» es la firmeza del cuerpo al revés: más caído = menos `firm`.
"""
from __future__ import annotations

import os

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QSlider, QToolButton, QVBoxLayout, QWidget

import workspaces.view_kit as VK
from body3d import bodies as BB
from body3d import figure as F

PICS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "body3d", "cuerpos")
# clave: (nombre, lo que hay a la izquierda, a la derecha)
MACRO = {"weight": ("Peso", "Más delgado", "Más grueso"), "muscle": ("Músculo", "Menos", "Más"),
         "proportions": ("Proporciones", "Menos marcadas", "Más marcadas"), "bust": ("Tamaño del pecho", "Más pequeño", "Más grande"),
         "firm": ("Caída del pecho", "Más alto", "Más caído")}
BACK = ("firm",)                                                                             # van al revés que en la ficha
WOMAN = ("bust", "firm")
PARTS = {"shoulders": "Hombros", "chest": "Pecho", "waist": "Cintura", "hips": "Cadera", "arm": "Brazo", "forearm": "Antebrazo", "thigh": "Muslo", "calf": "Gemelo",
         "neck": "Cuello", "wrist": "Muñeca", "belly": "Barriga", "buttocks": "Glúteos", "arm_length": "Largo del brazo",
         "forearm_length": "Largo del antebrazo", "thigh_length": "Largo del muslo", "calf_length": "Largo de la pierna"}
INSET = 148


class BodySetup(QWidget):
    changed = Signal(object, str)            # la ficha nueva y qué regulador: arrastrar uno es un solo Ctrl+Z
    under = Signal(bool)                     # «Ropa interior» (D-322): de fábrica, puesta
    save = Signal()
    look = Signal()                          # el tono de piel está en «Cómo se ve»
    done = Signal()

    def __init__(self, seg):
        super().__init__()
        self.spec, self._busy = F.clean({}), False
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 14, 16, 14)
        v.setSpacing(8)
        t = QLabel("Configurar el cuerpo")
        t.setObjectName("h1")
        v.addWidget(t)
        self.fixed = VK.note("Un escaneo, una figura o un objeto ya tienen su forma. Esto es para el cuerpo de PhootFlow.", "empty")
        v.addWidget(self.fixed)
        self.box = QWidget()
        o = QVBoxLayout(self.box)
        o.setContentsMargins(0, 0, 0, 0)
        o.setSpacing(8)
        bar, self.b_sex = seg((("female", "Mujer"), ("male", "Hombre")), lambda k: self._set(BB.with_sex(self.spec, k)))
        o.addWidget(bar)
        o.addWidget(VK.note("Cuerpo de partida", "muted"))
        g = QGridLayout()
        g.setSpacing(2)
        self.b_preset = {}
        for i, (k, (name, _v)) in enumerate(BB.PRESETS.items()):
            b = QToolButton()
            b.setObjectName("personChip")
            b.setCheckable(True)
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            b.setIconSize(QSize(44, 66))
            b.setText(name)
            b.setAccessibleName(name)
            b.setFixedWidth(100)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, x=k: self._set(BB.start(self.spec["sex"], x, self.spec)))
            self.b_preset[k] = b
            g.addWidget(b, i // 3, i % 3)
        o.addLayout(g)
        self.s, self.rows = {}, {}
        self._row(o, "height_mm", "Altura", f"{F.HEIGHTS[0] / 10:.0f}", f"{F.HEIGHTS[1] / 10:.0f}", int(F.HEIGHTS[0] / 10), int(F.HEIGHTS[1] / 10))
        for k, (name, a, b) in MACRO.items():
            self._row(o, k, name, a, b, 0, 100)
        self.b_parts = VK.button("Ajustar por partes", "ghost")
        self.b_parts.setCheckable(True)
        self.b_parts.toggled.connect(self._open)
        o.addWidget(self.b_parts)
        self.parts = QWidget()
        p = QGridLayout(self.parts)
        p.setContentsMargins(0, 0, 0, 0)
        p.setHorizontalSpacing(10)
        p.setVerticalSpacing(5)
        for i, (k, name) in enumerate(PARTS.items()):
            s = self._slider(k, name, -100, 100)
            p.addWidget(VK.note(name, "muted"), i, 0)
            p.addWidget(s, i, 1)
        p.setColumnMinimumWidth(0, 128)
        p.setColumnStretch(1, 1)
        self.b_plain = VK.button("Quitar los cambios por partes", "ghost", "undo")
        self.b_plain.clicked.connect(lambda: self._set({**self.spec, "shape": {}}))
        p.addWidget(self.b_plain, len(PARTS), 0, 1, 2)
        self.parts.hide()
        o.addWidget(self.parts)
        self.b_under = QCheckBox("Ropa interior")
        self.b_under.setChecked(True)
        self.b_under.setToolTip("Quítala para colocar tatuajes en la cadera, la ingle, el glúteo o el bajo vientre. El cuerpo es liso, como un maniquí.")
        self.b_under.clicked.connect(self.under)
        o.addWidget(self.b_under)
        b = VK.button("Tono de piel: en «Cómo se ve» ›", "flat")
        b.clicked.connect(self.look)
        o.addWidget(b, 0, Qt.AlignLeft)
        self.say = VK.note("", "warn")
        o.addWidget(self.say)
        o.addWidget(VK.note("Es un cuerpo parecido, no el de tu cliente. Antes de tatuar, mide sobre su piel.", "warn"))
        h = QHBoxLayout()
        self.b_save = VK.button("Guardar cuerpo…", "ghost")
        self.b_save.setToolTip("Con un nombre, para otros proyectos. Se queda en este ordenador.")
        self.b_save.clicked.connect(self.save)
        self.b_done = VK.button("Hecho", "primary")
        self.b_done.clicked.connect(self.done)
        h.addWidget(self.b_save, 1)
        h.addWidget(self.b_done, 1)
        o.addLayout(h)
        o.addWidget(VK.note("Se queda en este ordenador.", "faint"))
        v.addWidget(self.box)
        v.addStretch(1)

    def _slider(self, k: str, name: str, lo: int, hi: int) -> QSlider:
        s = self.s[k] = QSlider(Qt.Horizontal)
        s.setRange(lo, hi)
        s.setAccessibleName(name)
        s.valueChanged.connect(lambda x: self._moved(k, x))
        return s

    def _row(self, lay, k: str, name: str, a: str, b: str, lo: int, hi: int) -> None:
        w = self.rows[k] = QWidget()
        g = QGridLayout(w)
        g.setContentsMargins(0, 0, 0, 0)
        g.setVerticalSpacing(1)
        g.addWidget(QLabel(name), 0, 0)
        if k == "height_mm":
            self.l_tall = QLabel("")
            g.addWidget(self.l_tall, 0, 1, Qt.AlignRight)
        g.addWidget(self._slider(k, name, lo, hi), 1, 0, 1, 2)
        g.addWidget(VK.note(a, "faint"), 2, 0)
        r = VK.note(b, "faint")
        r.setAlignment(Qt.AlignRight)
        g.addWidget(r, 2, 1)
        lay.addWidget(w)

    # ------------------------------------------------------------------
    def _open(self, on: bool) -> None:
        self.parts.setVisible(on)
        self._count()

    def _count(self) -> None:
        n = sum(1 for x in self.spec["shape"].values() if abs(x) > 0.004)
        self.b_parts.setText("Ajustar por partes" + (f" · {n} cambiada{'s' if n > 1 else ''}" if n else "") + ("  ▴" if self.b_parts.isChecked() else "  ▾"))
        self.b_plain.setEnabled(n > 0)

    def _moved(self, k: str, x: int) -> None:
        if self._busy:
            return
        s = dict(self.spec)
        if k == "height_mm":
            s[k] = x * 10.0
        elif k in MACRO:
            s[k] = 1 - x / 100 if k in BACK else x / 100
        else:
            s["shape"] = {a: b for a, b in {**s["shape"], k: x / 100}.items() if b}
        self._set(s, k)

    def _set(self, spec: dict, key: str = "") -> None:
        self.show_spec(spec)
        self.changed.emit(self.spec, key)

    def show_spec(self, spec: dict | None, say: str = "", dressed: bool | None = None) -> None:
        """Lo que hay en el proyecto. None: el modelo no es el cuerpo de PhootFlow."""
        self.box.setVisible(spec is not None)
        self.fixed.setVisible(spec is None)
        if spec is None:
            return
        self.spec = s = F.clean(spec)
        if dressed is not None:
            self.b_under.setChecked(dressed)
        self._busy = True
        for k, w in self.s.items():
            x = s["height_mm"] / 10 if k == "height_mm" else (1 - s[k] if k in BACK else s[k]) * 100 if k in MACRO else s["shape"].get(k, 0.0) * 100
            w.setValue(round(x))
        self.l_tall.setText(f"{s['height_mm'] / 10:.0f} cm")
        self.b_sex[s["sex"]].setChecked(True)
        now = BB.preset_of(s)
        for k, b in self.b_preset.items():
            b.setChecked(k == now)
            f = os.path.join(PICS, f"{s['sex']}_{k}.png")
            if b.property("pic") != f:
                b.setProperty("pic", f)
                b.setIcon(QIcon(f))
        for k in WOMAN:
            self.rows[k].setVisible(s["sex"] == "female")
        self._count()
        self._busy = False
        self.tell(say)

    def tell(self, text: str) -> None:
        self.say.setText(text)
        self.say.setVisible(bool(text))


class Inset(QFrame):
    """El tatuaje de cerca, sobre el 3D: mismo sitio y mismos milímetros mientras cambia el cuerpo."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("sessionChip")
        self.setProperty("assistantAvoid", True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        v = QVBoxLayout(self)
        v.setContentsMargins(8, 8, 8, 8)
        v.setSpacing(4)
        self.pic, self.size_mm = QLabel(), QLabel()
        self.size_mm.setObjectName("h1")
        self.text = VK.note("Mismo sitio y misma medida, aunque cambies el cuerpo.", "muted")
        self.text.setFixedWidth(INSET)
        for w in (self.pic, self.size_mm, self.text):
            v.addWidget(w)
        self.hide()

    def put(self, im: QImage, size) -> None:
        r = self.devicePixelRatioF()
        px = QPixmap.fromImage(im)
        px.setDevicePixelRatio(r)
        self.pic.setPixmap(px)
        self.pic.setVisible(not im.isNull())
        self.size_mm.setText(f"{size[0]:.0f} × {size[1]:.0f} mm")
        self.adjustSize()
