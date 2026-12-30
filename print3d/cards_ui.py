"""«Mi impresora» y «Mis materiales» (lámina Impresion3D2, D-363), y los avisos de la primera vez con resina (Qt).

Lo que no se sabe se deja vacío y se dice; de cada dato se guarda quién lo dio.
"""
from __future__ import annotations

import os

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QBoxLayout, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QScrollArea, QVBoxLayout, QWidget

import icons as I
import theme as T
import ui as UI
import workspaces.view_kit as VK

from . import cards as K
from . import ui_kit as U

KIND = {"resin": "Resina", "filament": "Filamento"}
MIRROR = ((None, "No lo sé"), (False, "No"), (True, "Sí"))
# (clave, nombre, debajo, unidad); la parte dice con qué tipo sale
FIELDS = {
    "printer": (("QUÉ CABE", "", (("x_mm", "Ancho", "", "mm"), ("y_mm", "Fondo", "", "mm"), ("z_mm", "Alto", "", "mm"), ("margin_mm", "Margen por los lados", "Lo que no usas en los bordes", "mm"))),
                ("CÓMO IMPRIME", "", (("layer_mm", "Altura de capa", "", "mm"),)),
                ("", "resin", (("lift_s", "Espera entre capas", "Lo que tarda en subir y bajar", "s"), ("px_x", "Puntos de la pantalla, a lo ancho", "", ""), ("px_y", "Puntos de la pantalla, a lo largo", "", ""))),
                ("", "filament", (("nozzle_mm", "Boquilla", "", "mm"), ("overhang_deg", "Inclinación que aguanta", "Sin soportes, desde la vertical", "°"))),
                ("", "", (("min_wall_mm", "Pared mínima", "Más fina, PhootFlow avisa", "mm"),)),
                ("LO QUE CUESTA USARLA", "", (("watts", "Consumo", "", "W"), ("kwh_price", "Precio de la luz", "Por kilovatio hora", "€"), ("hour_price", "Tu precio por hora", "Si no lo pones, no se cobra la máquina", "€")))),
    "material": (("CUÁNTO CUESTA", "", (("price", "Precio", "", "€"), ("density", "Densidad", "Suele venir en el bote o en su web", "g/cm³"))),
                 ("LO QUE AGUANTA", "", (("min_wall_mm", "Pared mínima", "Más fina, PhootFlow avisa", "mm"), ("shrink_pct", "Encoge al endurecer", "Para piezas que encajan", "%"))),
                 ("LUZ", "resin", (("exposure_s", "Cada capa", "", "s"), ("bottom_exposure_s", "Las primeras capas", "Para que se agarre a la base", "s"), ("bottom_layers", "Cuántas primeras capas", "", "")))),
}


def says(v) -> str:
    return "" if v is None else f"{v:.10g}".replace(".", ",")


class Volume(QWidget):
    """La caja de lo que cabe, con sus tres medidas."""

    def __init__(self, color: str):
        super().__init__()
        self.color, self.size3 = color, (None, None, None)
        self.setFixedHeight(190)
        self.setAccessibleName("Dibujo de la zona de impresión")

    def tell(self, *size) -> None:
        self.size3 = size
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.SURFACE_2))
        p.drawRoundedRect(QRectF(self.rect()), 10, 10)
        if any(not v for v in self.size3):
            p.setPen(QColor(T.MUTED))
            p.drawText(self.rect(), Qt.AlignCenter | Qt.TextWordWrap, "Escribe el ancho, el fondo y el alto")
            return
        w, d, h = self.size3
        ax, ay = np.array([0.86, 0.28]), np.array([0.62, -0.36])                 # a lo ancho y hacia el fondo
        pts = np.array([i * w * ax + j * d * ay + k * h * np.array([0, -1.0]) for k in (0, 1) for j in (0, 1) for i in (0, 1)])
        lo, hi = pts.min(axis=0), pts.max(axis=0)
        s = min((self.width() - 130) / (hi[0] - lo[0]), (self.height() - 52) / (hi[1] - lo[1]))
        pts = (pts - (lo + hi) / 2) * s + (self.width() / 2, self.height() / 2 - 4)
        q = [QPointF(*v) for v in pts]
        floor = QColor(self.color)
        floor.setAlpha(60)
        p.setBrush(floor)
        p.drawPolygon(QPolygonF([q[0], q[1], q[3], q[2]]))
        p.setPen(QPen(QColor(T.ICON), 1.2))
        for a, b in ((0, 1), (1, 3), (3, 2), (2, 0), (4, 5), (5, 7), (7, 6), (6, 4), (0, 4), (1, 5), (2, 6), (3, 7)):
            p.drawLine(q[a], q[b])
        f = p.font()
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(T.TEXT_STRONG))
        for a, b, v, off in ((0, 1, w, (0, 16)), (1, 3, d, (26, 12)), (0, 4, h, (-30, 0))):
            m = (pts[a] + pts[b]) / 2 + off
            p.drawText(QRectF(m[0] - 45, m[1] - 10, 90, 20), Qt.AlignCenter, U.num(v) + " mm")


class CardsPage(QWidget):
    """«Mi impresora» y «Mis materiales» en una pantalla: las fichas a la izquierda, sus datos en el centro y quién los dio a la derecha.

    Se guarda con «Guardar». Lo escrito y sin guardar se queda en `drafts` mientras la ventana esté abierta."""

    def __init__(self, view):
        super().__init__()
        self.v, self.what, self.card, self.back = view, "printer", {}, "panel"
        self.drafts: dict[str, dict] = {}
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        left, self.rows = self._column(212)
        self.left, self.two = left, None
        mid = QWidget()
        self.mid = QVBoxLayout(mid)
        self.mid.setContentsMargins(20, 14, 20, 14)
        self.mid.setSpacing(10)
        right, self.side = self._column(300)
        h.addWidget(left)
        h.addWidget(mid, 1)
        h.addWidget(right)
        self.edits: dict[str, QLineEdit] = {}
        self.name = QLineEdit()
        self.warn = VK.note("", "warn")

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._fit()

    def _fit(self) -> None:
        """Con poco sitio (Colaboración abierta en un portátil) la lista se esconde —las fichas siguen en el menú de la impresora— y los datos van en una columna."""
        small = self.width() < 1000
        if small == self.left.isHidden() and (self.two is None or (self.two.direction() == QBoxLayout.TopToBottom) == small):
            return
        self.left.setVisible(not small)
        if self.two is not None:
            self.two.setDirection(QBoxLayout.TopToBottom if small else QBoxLayout.LeftToRight)

    @staticmethod
    def _column(width: int):
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        area.setFixedWidth(width)
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)
        area.setWidget(w)
        return area, lay

    # ---------------------------------------------------------------- qué ficha
    def lib(self, what: str = "") -> K.Library:
        return self.v.printers if (what or self.what) == "printer" else self.v.materials

    def open(self, what: str, card: dict | None = None) -> None:
        self.keep()
        self.what = what
        card = card or {"id": "new:" + what, "kind": (self.v.printer().get("kind") if what == "material" else None) or "resin", "name": ""}
        self.card = dict(self.drafts.get(card["id"]) or card)
        self.build()

    @property
    def is_new(self) -> bool:
        return self.card["id"].startswith("new:")

    def dirty(self) -> bool:
        return self.card.get("id") in self.drafts

    def keep(self) -> None:
        """Lo escrito, aparte, si es distinto de lo guardado."""
        if not self.card:
            return
        d, old = self.values(), None if self.is_new else self.lib().get(self.card["id"])
        clean = self.lib().clean
        same = not self.wrong() and (clean(d) == clean(old) if old else not d["name"] and not any(e.text().strip() for e in self.edits.values()))
        if same:
            self.drafts.pop(self.card["id"], None)
        else:
            self.drafts[self.card["id"]] = d

    def values(self) -> dict:
        d = {**self.card, "name": self.name.text().strip()}
        for k, e in self.edits.items():
            d[k] = e.text().strip() or None
        return d

    def wrong(self) -> list[str]:
        """Los datos escritos que no se entienden o no caben en lo posible."""
        m = self.lib().clean(self.values())
        return [e.accessibleName() for k, e in self.edits.items() if e.text().strip() and m.get(k) is None]

    def save(self) -> bool:
        bad = self.wrong()
        if not self.name.text().strip():
            bad.insert(0, "el nombre")
        if bad:
            self.warn.setText("Revisa: " + ", ".join(bad))
            self.warn.show()
            return False
        d, old = self.values(), self.card["id"]
        if self.is_new:
            d.pop("id")
        d.pop("touched", None)
        d.pop("proposed", None)                                # ya lo ha mirado la persona
        try:
            got = self.lib().save(d)
        except OSError as e:
            self.warn.setText(f"No se ha podido guardar: {e.strerror or e}")
            self.warn.show()
            return False
        self.drafts.pop(old, None)
        self.card = got
        now = self.v.printer() if self.what == "printer" else self.v.material()
        if now.get("id") == got["id"] or not now and (self.what == "printer" or self.v.printer().get("kind") in (None, got["kind"])):
            self.v.use_card(self.what, got)                    # la del trabajo ha cambiado, o no tenía ninguna
        else:
            self.v.refresh()
        self.build()
        return True

    def duplicate(self) -> None:
        self.keep()
        d = {**self.values(), "id": "new:" + self.what, "name": (self.name.text().strip() or "Ficha") + " (copia)"}
        self.card = d
        self.drafts[d["id"]] = d
        self.build()

    def drop(self) -> None:
        if self.is_new:
            self.drafts.pop(self.card["id"], None)
        elif not self.v.drop_card(self.what, self.card):
            return
        else:
            self.drafts.pop(self.card["id"], None)
        self.card = {}
        left = self.lib().all()
        self.open(self.what, left[0] if left else None)

    def leave(self) -> None:
        """Al salir de la pantalla se pregunta por lo que está sin guardar; si no, sigue aquí al volver."""
        self.keep()
        if self.card.get("proposed") and not self.card.get("touched"):
            return                                             # lo propuso la IA y nadie lo ha mirado: espera aquí, sin ofrecer guardarlo
        if self.dirty() and not self.wrong() and self.name.text().strip() and self.v._yes(f"¿Guardar los cambios de «{self.name.text().strip()}»?"):
            self.save()

    # ---------------------------------------------------------------- dibujar
    def refresh(self) -> None:
        if not self.card:
            now = self.v.printer() if self.what == "printer" else self.v.material()
            self.open(self.what, now or None)
        else:
            self._list()
            self._right()

    def _list(self) -> None:
        VK.clear_layout(self.rows)
        for what, title, add in (("printer", "MIS IMPRESORAS", "+ Añadir impresora"), ("material", "MIS MATERIALES", "+ Añadir material")):
            self.rows.addWidget(U.head(title))
            for m in self.lib(what).all():
                lack = K.missing(m)
                if what == "printer":
                    text = KIND.get(m["kind"], "Sin tipo")
                else:
                    text = f"{U.num(m['price'], 2)} € " + {"l": "el litro", "kg": "el kilo"}.get(m["per"], "") if m["price"] is not None else KIND.get(m["kind"], "Sin tipo")
                text += " · sin guardar" if m["id"] in self.drafts else f" · falta{'n' if len(lack) > 1 else ''} {len(lack)} dato{'s' if len(lack) > 1 else ''}" if lack else " · completa" if what == "printer" else ""
                r = U.Row(self.v.color, m["name"], text, T.WARN if lack else T.OK)
                r.setChecked(what == self.what and m["id"] == self.card.get("id"))
                r.setToolTip("Falta: " + ", ".join(lack) if lack else "Tiene todo lo necesario")
                r.clicked.connect(lambda _=False, w=what, m=m: self.open(w, m))
                self.rows.addWidget(r)
            b = VK.button(add)
            b.clicked.connect(lambda _=False, w=what: self.open(w))
            self.rows.addWidget(b)
            self.rows.addSpacing(8)
        self.rows.addStretch(1)

    def _button(self, text: str, fn, kind: str = "ghost", tip: str = "", on: bool = True):
        b = VK.button(text, kind, tip=tip)
        b.setEnabled(on)
        b.clicked.connect(lambda _=False: fn())
        return b

    def build(self) -> None:
        c, res = self.card, self.card.get("kind") == "resin"
        VK.clear_layout(self.mid)
        self.edits = {}
        top = QHBoxLayout()
        top.addWidget(self._button("‹ Volver", self.v.cards_back, "flat"))
        self.name = QLineEdit(c.get("name") or "")
        self.name.setObjectName("wsTitle")
        self.name.setPlaceholderText("Ponle un nombre: Mi impresora de resina…" if self.what == "printer" else "Ponle un nombre: Resina gris…")
        self.name.setAccessibleName("Nombre")
        self.name.textEdited.connect(self._typed)
        top.addWidget(self.name, 1)
        self.b_drop = self._button("Quitar", self.drop, tip="La lleva a la papelera de fichas" if not self.is_new else "Olvida lo escrito")
        top.addWidget(self.b_drop)
        top.addWidget(self._button("Duplicar", self.duplicate, on=not self.is_new))
        self.b_save = self._button("Guardar", self.save, "primary")
        top.addWidget(self.b_save)
        self.mid.addLayout(top)
        self.warn = VK.note("", "warn")
        self.warn.hide()
        self.mid.addWidget(self.warn)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        two = self.two = QBoxLayout(QBoxLayout.LeftToRight, body)
        two.setContentsMargins(0, 0, 6, 0)
        two.setSpacing(24)
        cols = [QVBoxLayout(), QVBoxLayout()]
        for q in cols:
            q.setSpacing(6)
            two.addLayout(q, 1)
        kinds = UI.flow([self._chip(n, c.get("kind") == k, lambda k=k: self._set("kind", k)) for k, n in KIND.items()])
        self.box = None
        for i, (title, part, rows) in enumerate(FIELDS[self.what]):
            if part and part != c.get("kind"):
                continue
            q = cols[0 if i == 0 or self.what == "material" and i == 1 else 1]
            if title:
                q.addWidget(U.head(title))
            if self.what == "printer" and i == 0:
                self.box = Volume(self.v.color)
                q.addWidget(self.box)
            if (self.what, i) in (("printer", 1), ("material", 0)):
                q.addWidget(kinds)
            for key, label, sub, unit in rows:
                q.addWidget(self._field(key, label, sub, unit))
                if key == "price":
                    q.addWidget(UI.flow([self._chip(n, c.get("per") == k, lambda k=k: self._set("per", k)) for k, n in (("l", "Por litro"), ("kg", "Por kilo"))]))
        if self.what == "material" and res:
            cols[1].addWidget(U.Notice("warn", "La luz depende de tu máquina", "El mismo bote pide otros segundos en otra impresora. Cópialos del fabricante o de tu prueba."))
        elif self.what == "material" and self.is_new:
            cols[1].addWidget(U.head("PARTIR DE"))
            cols[1].addWidget(VK.note("Plásticos con la densidad ya puesta. El precio y los límites son tuyos.", "muted"))
            cols[1].addWidget(UI.flow([self._chip(m["name"], False, lambda m=m: self._start(m)) for m in K.starters()]))
        for q in cols:
            q.addStretch(1)
        area.setWidget(body)
        self.mid.addWidget(area, 1)
        self._fit()
        self._typed()
        self._list()
        self._right()

    def _chip(self, text: str, on: bool, fn):
        b = UI.chip(text)
        b.setChecked(on)
        b.clicked.connect(lambda _=False: fn())
        return b

    def _set(self, key: str, value) -> None:
        self.card = {**self.values(), key: value}
        self.keep_as(self.card)
        self.build()

    def keep_as(self, d: dict) -> None:
        self.drafts[d["id"]] = d

    def _start(self, m: dict) -> None:
        self.card = {**self.values(), "name": self.name.text().strip() or m["name"], "density": m["density"], "said": m["said"], "source": m["source"]}
        self.keep_as(self.card)
        self.build()

    def _field(self, key: str, label: str, sub: str, unit: str) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 2, 0, 2)
        lab = QLabel(label + (f"<br><span style='color:{T.MUTED}; font-size:12px'>{sub}</span>" if sub else ""))
        lab.setWordWrap(True)
        h.addWidget(lab, 1)
        v = self.card.get(key)
        e = QLineEdit(says(v) if isinstance(v, float) else str(v or ""))
        e.setFixedWidth(92)
        e.setAccessibleName(label)
        e.setPlaceholderText("Escribir…")
        e.textEdited.connect(lambda _t, k=key: self._typed(k))
        lab.setBuddy(e)
        u = QLabel(unit)
        u.setObjectName("muted")
        u.setFixedWidth(40)
        h.addWidget(e)
        h.addWidget(u)
        self.edits[key] = e
        return w

    def _typed(self, key: str = "") -> None:
        """Lo que falta, con el borde a rayas; el dibujo, al día. Lo que se escribe a mano pasa a ser tuyo."""
        need = set(K.NEED.get((self.what, self.card.get("kind")), ()))
        for k, e in self.edits.items():
            e.setStyleSheet(f"QLineEdit {{ border: 1px dashed {T.WARN}; }}" if k in need and not e.text().strip() else "")
        m = self.lib().clean(self.values())
        if self.box is not None:
            self.box.tell(m["x_mm"], m["y_mm"], m["z_mm"])
        if key and self.card.get("proposed"):
            self.card = {**self.card, "touched": True}         # ya la está corrigiendo la persona: la IA no la pisa
        group = next((g for g, _n, keys in K.GROUPS[self.what] if key in keys), "")
        if group:
            had, said = group in (self.card.get("said") or {}), dict(self.card.get("said") or {})
            said[group] = "me"
            self.card["said"] = said
            if not had:
                self._right()
        self.warn.hide()
        self.b_drop.setEnabled(not self.is_new or bool(self.name.text().strip() or any(e.text().strip() for e in self.edits.values())))

    def _right(self) -> None:
        c, m = self.card, self.lib().clean(self.values())
        VK.clear_layout(self.side)
        if c.get("proposed"):
            self.side.addWidget(U.Notice("warn", "Propuesto por la IA, sin guardar", "Compruébalo antes de guardar: " + ", ".join(e.accessibleName() for k, e in self.edits.items() if k in c["proposed"]) + "."))
        lack = K.missing(m)
        self.side.addWidget(U.Notice("warn", f"Falta{'n' if len(lack) > 1 else ''} {len(lack)} dato{'s' if len(lack) > 1 else ''}", ", ".join(lack) + ". Puedes seguir sin ellos: lo que dependa de eso se avisa.") if lack else
                            U.Notice("ok", "Lista para preparar" if self.what == "printer" else "Lista para calcular", "Tiene todo lo necesario."))
        now = self.v.printer() if self.what == "printer" else self.v.material()
        if not self.is_new and now.get("id") != c["id"]:
            ok = self.what == "printer" or self.v.printer().get("kind") in (None, m["kind"])
            self.side.addWidget(self._button("Usar en este trabajo", lambda: (self.v.use_card(self.what, self.lib().get(c["id"])), self.refresh()),
                                             tip="" if ok else "Es para otro tipo de impresora", on=ok))
        said = m["said"]
        if said:
            self.side.addWidget(U.head("QUIÉN LO DICE"))
            for g, name, _keys in K.GROUPS[self.what]:
                if g in said:
                    b = QComboBox()
                    b.setAccessibleName(f"Quién dice {name.lower()}")
                    b.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
                    b.setMinimumContentsLength(8)
                    b.setFixedWidth(128)
                    for k, n in K.WHO.items():
                        b.addItem("El bote o su web" if k == "maker" and self.what == "material" else n, k)
                    b.setCurrentIndex(b.findData(said[g]))
                    b.activated.connect(lambda _i, g=g, b=b: self._who(g, b.currentData()))
                    self.side.addWidget(U.line(name, b))
        if m["source"]:
            lab = QLabel(f"De: <a href='{m['source']}' style='color:{T.MUTED}'>{m['source'].split('/')[2]}</a>" if m["source"].startswith("https://") else "De: " + m["source"])
            lab.setWordWrap(True)
            lab.setOpenExternalLinks(m["source"].startswith("https://"))
            lab.setObjectName("muted")
            self.side.addWidget(lab)
        if self.what == "printer":
            self.side.addWidget(VK.note("Copia los datos del manual. De unas pocas máquinas tenemos ya las medidas de su fabricante.", "muted"))
            self.side.addWidget(self._button("Buscar la mía…", self.find))
            if m["kind"] == "resin":
                self.side.addWidget(U.head("¿SALE AL REVÉS?"))
                self.side.addWidget(VK.note("Algunas impresoras piden la imagen en espejo. Una pieza de prueba con una letra lo aclara.", "muted"))
                self.side.addWidget(UI.flow([self._chip(n, m["mirror"] is k, lambda k=k: self._set("mirror", k)) for k, n in MIRROR]))
                from .raster import missing
                need = ["guardar la ficha"] if self.is_new or self.dirty() else missing(m)
                self.side.addWidget(self._button("Preparar la prueba", lambda: self.v.mirror_test(self.lib().get(c["id"])), tip="Falta: " + ", ".join(need) if need else "", on=not need))
        else:
            got = self.v.this_tray(m)
            if got:
                self.side.addWidget(U.head("EN ESTA BANDEJA"))
                for a, b in got:
                    self.side.addWidget(U.line(a, b))
        self.side.addWidget(VK.note("PhootFlow no se conecta a la impresora ni la enciende." if self.what == "printer" else
                                    "Si falta un dato, lo digo y esa parte no se suma. No pongo números por mi cuenta.", "faint"))
        self.side.addStretch(1)                                # abajo, en la esquina, está la mascota

    def _who(self, group: str, who: str) -> None:
        self.card["said"] = {**self.lib().clean(self.values())["said"], group: who}
        self.keep()
        self._list()

    def find(self) -> None:
        rows = [f"{m['name']}  ·  {U.num(m['x_mm'])} × {U.num(m['y_mm'])} × {U.num(m['z_mm'])} mm" for m in K.KNOWN]
        k = self.v._pick("Medidas publicadas por su fabricante. Compruébalas con tu manual. Si no está la tuya, escríbelas tú:", rows)
        if k >= 0:
            m = K.KNOWN[k]
            d = self.values()
            self.card = {**d, **m, "name": d["name"] or m["name"], "said": {**(d.get("said") or {}), "size": "maker"}}
            self.keep_as(self.card)
            self.build()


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
        try:
            U.open_file(path)
        except OSError:
            QMessageBox.information(self, "Ficha de seguridad", "Este equipo no tiene ningún programa para abrir ese documento.")

    def _choose(self) -> str:
        return QFileDialog.getOpenFileName(self, "La ficha de seguridad de tu resina", "", "Documentos (*.pdf *.jpg *.jpeg *.png)")[0]

    def sheet(self) -> None:
        if self._path():
            self._open(self._path())
        elif path := self._choose():
            self.material = self.lib.save({**self.material, "sds": path})
            self._say()
