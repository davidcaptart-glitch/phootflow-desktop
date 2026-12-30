"""Lo hecho a mano, en pantalla (láminas 16, 19 y 21 de Joyeria4, D-373): ir a FORMS, de qué está hecha la joya, qué se puede cambiar aquí, sus versiones y las
preguntas antes de rehacer algo. Aquí no se calcula nada: lo hacen `trips` y `hand`."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QRadioButton, QVBoxLayout, QWidget

import theme as T
import workspaces.view_kit as VK
from textos import coma

from . import hand as HD
from . import pieces as PC
from . import trips as TR
from . import ui_kit as U

SHOWN = 6                                                      # versiones a la vista; las demás, en el menú de la carpeta


class Dialog(QDialog):
    def __init__(self, view, title: str, text: str = "", wide: int = 520):
        super().__init__(view)
        self.v = view
        self.setWindowTitle("Joyería")
        self.setMinimumWidth(wide)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(22, 18, 22, 16)
        self.lay.setSpacing(10)
        h = QLabel(title)
        h.setObjectName("h1")
        h.setWordWrap(True)
        self.lay.addWidget(h)
        if text:
            self.lay.addWidget(VK.note(text))


class Choice(QFrame):
    """Opciones con su explicación; una elegida."""

    def __init__(self, color: str, items: list, done=None):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.by, self.box, self.color, self.done = {}, {}, color, done
        for k, head, text in items:
            f = self.box[k] = QFrame()
            f.setObjectName("jwChoice")
            v = QVBoxLayout(f)
            v.setContentsMargins(12, 9, 12, 9)
            v.setSpacing(2)
            b = self.by[k] = QRadioButton(head)
            b.setAutoExclusive(False)
            b.setStyleSheet(f"font-weight: 700; color: {T.TEXT_STRONG};")
            b.clicked.connect(lambda _=False, k=k: self.set(k))
            v.addWidget(b)
            v.addWidget(VK.note(text))
            f.mousePressEvent = lambda _e, k=k: self.set(k)
            lay.addWidget(f)
        self.set(items[0][0], False)

    def set(self, key: str, tell: bool = True) -> None:
        self.key = key
        for k, b in self.by.items():
            b.setChecked(k == key)
            self.box[k].setStyleSheet(f"QFrame#jwChoice {{ background: {T.SURFACE_2}; border: {2 if k == key else 1}px solid {self.color if k == key else T.LINE}; border-radius: 10px; }}")
        if tell and self.done:
            self.done(key)


class LeaveDialog(Dialog):
    """«Seguir a mano en FORMS»: qué va y qué cambia. `loose` = se ha pedido una copia suelta."""

    def __init__(self, view):
        super().__init__(view, "Seguir a mano en FORMS", wide=620)
        self.loose = False
        pic = QLabel()
        pic.setFixedSize(190, 170)
        pic.setAlignment(Qt.AlignCenter)
        im = view.ring_picture(view.ring, 190, 170)
        if im is not None:
            pic.setPixmap(im)
        lines = QVBoxLayout()
        lines.setSpacing(9)
        for color, head, text in ((T.OK, "Va entera y con sus medidas", "Sus medidas y cada gema siguen teniendo nombre: allí también se cambian."),
                                  (T.OK, "Vuelve a esta misma joya", "Arriba tendrás siempre «Volver a Joyería»."),
                                  (T.WARN, "A partir de ahí, manda lo hecho a mano", "Los ajustes de aquí que la reharían te avisarán antes.")):
            dot = QLabel("●")
            dot.setStyleSheet(f"color: {color};")
            box = QVBoxLayout()
            box.setSpacing(1)
            box.addWidget(U.strong(head))
            box.addWidget(VK.note(text))
            r = QHBoxLayout()
            r.setSpacing(10)
            r.addWidget(dot, 0, Qt.AlignTop)
            r.addLayout(box, 1)
            lines.addLayout(r)
        lines.addStretch(1)
        body = QHBoxLayout()
        body.setSpacing(16)
        body.addWidget(pic, 0, Qt.AlignTop)
        body.addLayout(lines, 1)
        self.lay.addLayout(body)
        name = "Antes de FORMS" if not HD.made(view.ring) else TR.name_of(view.ring, view.system)
        self.lay.addWidget(U.Notice("ok", "La de ahora se guarda", f"Queda como versión «{name}». Puedes volver a ella cuando quieras."))
        self.b_go = U.act("Abrir en FORMS", self.accept, "primary")
        self.lay.addWidget(U.row(U.act("Solo una copia suelta", self._copy, tip="Otra pieza de FORMS, sin vuelta: esta joya no cambia"), None, U.act("Cancelar", self.reject), self.b_go))
        self.b_go.setDefault(True)

    def _copy(self) -> None:
        self.loose = True
        self.accept()


def _what(was: dict, ring: dict, label: str) -> tuple[str, str]:
    """(la pregunta, el botón de dejarlo como está)."""
    for k, t in (("width", "ancho"), ("thick", "grosor")) if not PC.ours(ring) else ():
        a, b = was["band"][k], ring["band"][k]
        if a != b:
            f = lambda x: f"{coma(x):.1f}"  # noqa: E731
            return f"¿Cambiar el {t} del aro de {f(a)} a {f(b)}?", f"Dejarlo en {f(a)}"
    return f"¿{label}?", "Dejarla como está"


class ChangeDialog(Dialog):
    """Antes de un cambio que rehace el aro o un engaste, con trabajo a mano encima."""

    def __init__(self, view, was: dict, ring: dict, label: str):
        title, no = _what(was, ring, label)
        super().__init__(view, title, "Hay que rehacer la joya, y encima hay trabajo tuyo.")
        form, rel = HD.form(was), HD.relief(was)
        keeps = ("Conserva lo que hiciste en FORMS. " if form else "") + ("El relieve no sigue a un aro distinto: habrá que hacerlo otra vez en SCULPT." if rel else
                                                                          "Si algo ya no encaja, te lo dirá en Revisar.")
        self.pick = Choice(view.color, [("new", "Rehacerla en una versión nueva", keeps),
                                        ("apart", "Hacer una joya aparte", "Una copia sin lo hecho a mano. Esta queda como está.")], self._say)
        self.lay.addWidget(self.pick)
        self.lay.addWidget(U.Notice("ok", "En los dos casos, esta no se pierde", f"Queda guardada como «{TR.name_of(was, view.system)}»."))
        self.b_go = U.act("Crear la versión", self.accept, "primary")
        self.lay.addWidget(U.row(None, U.act(no, self.reject), self.b_go))
        self.b_go.setDefault(True)

    def _say(self, k: str) -> None:
        self.b_go.setText("Crear la versión" if k == "new" else "Hacer la joya aparte")

    def choice(self) -> str:
        return self.pick.key


class VersionRow(QFrame):
    def __init__(self, color: str, name: str, when: str, pic: QPixmap | None, now: bool, done=None):
        super().__init__()
        self.done = done
        self.setObjectName("jwVersion")
        self.setStyleSheet(f"QFrame#jwVersion {{ background: {T.SURFACE_2}; border: 1px solid {color if now else T.LINE}; border-radius: 9px; }}")
        h = QHBoxLayout(self)
        h.setContentsMargins(8, 6, 8, 6)
        h.setSpacing(10)
        im = QLabel()
        im.setFixedSize(40, 42)
        im.setAlignment(Qt.AlignCenter)
        if pic is not None and not pic.isNull():
            im.setPixmap(pic.scaled(40, 42, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        h.addWidget(im)
        v = QVBoxLayout()
        v.setSpacing(1)
        t = U.strong(name)
        t.setWordWrap(True)
        v.addWidget(t)
        v.addWidget(VK.note(when, "faint"))
        h.addLayout(v, 1)
        if done:
            b = U.act("Volver a esta", done, "small")
            b.setAccessibleName(f"Volver a la versión {name}")
            h.addWidget(b)


class HandSide(QWidget):
    """La pestaña «A mano» de Diseño."""

    def __init__(self, view):
        super().__init__()
        self.v = view
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(6)
        self.b_forms = self.b_sculpt = None

    def refresh(self) -> None:
        v, r = self.v, self.v.ring
        VK.clear_layout(self.lay)
        add = self.lay.addWidget
        tone = {"jewelry": T.TEXT_STRONG}
        for m in ("forms", "sculpt"):
            import brand_icons as BI
            tone[m] = BI.ACCENT[m]
        for m, text in TR.NAMES.items():
            if v.trips.waiting(m):
                add(U.Notice("warn", f"En {text} hay cambios sin traer", "Los hiciste en la pieza de esta joya.", [("Traerlos", lambda m=m: v.trips.take(m)), ("Dejarlos", lambda m=m: v.trips.leave(m))]))
        add(U.title("De qué está hecha"))
        for text, where, k in HD.rows(r):
            add(U.line(text, where, tone[k]))
        self.b_forms = U.act("Abrir en FORMS", v.to_forms)
        self.b_sculpt = U.act("Abrir en SCULPT", v.to_sculpt)
        add(self.b_forms)                                      # uno debajo de otro: al lado no caben enteros en el panel
        add(self.b_sculpt)
        add(U.title("Qué puedes cambiar aquí"))
        add(U.line("Metal y color de las gemas", "Sin problema", T.OK))
        add(U.line("Talla", "Adapta el aro", T.OK) if not PC.ours(r) else U.line("Tu cadena, tu tope o tu mano", "Sin problema", T.OK))
        add(U.line("Medidas y engastes" if PC.ours(r) else "Ancho, grosor y engastes", "Pregunta antes", T.WARN))
        add(U.title("Versiones"))
        im = v.ring_picture(r, 60, 63)
        add(VersionRow(v.color, TR.name_of(r, v.system), "la de ahora", im, True))
        rows = v.trips.versions()
        for x in rows[:SHOWN]:
            add(VersionRow(v.color, x["label"], v.trips.when(x["when"]), QPixmap(x["pic"]) if x["pic"] else None, False, lambda x=x: v.trips.restore(x)))
        if len(rows) > SHOWN:
            add(VK.note(f"Y {len(rows) - SHOWN} más, en el menú de la carpeta.", "faint"))
        self.lay.addStretch(1)
