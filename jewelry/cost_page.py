"""Joyería › Peso y coste (Qt, lámina D-366): el mismo anillo en cada metal, lado a lado, y en qué se va el dinero. Las cuentas son de `cost`.

Lo que falta se pide en su celda. Con un dato sin poner, el total dice «Incompleto». PhootFlow no busca precios.
"""
from __future__ import annotations

import datetime

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import QCheckBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget

import theme as T
import workspaces.view_kit as VK

from . import gems as G
from . import cost as CO
from . import metals as ME
from . import pieces as PC
from . import shop as SH
from . import stones as ST
from . import ui_kit as U
from . import words as W
from .pages import Side, column

START = ("gold750y", "gold585y", "gold750w", "silver925", "platinum950")
MOST = 6                                         # metales a la vez: más no caben a 1366 px
OLD = 7                                          # días a partir de los que el precio del metal se vuelve a mirar
SHORT = {"gold750y": "Oro 18", "gold750r": "Rosa 18", "gold750w": "Blanco 18", "gold585y": "Oro 14", "gold585r": "Rosa 14", "gold585w": "Blanco 14", "silver925": "Plata",
         "platinum950": "Platino"}
ROWS = (("finished", "Terminada"), ("cast", "Fundida"), ("melt", "Hay que fundir"), ("metal", "Metal"), ("stone", "Piedra"), ("work", "Trabajo"), ("total", "Total"))
TINTS = {"Metal": T.WARN, "Trabajo": T.VIOLET_LIGHT, "Comprado": T.OK}


def picture(metal: str) -> str:
    """El dibujo de ese metal (el oro de 14 se ve como el de 18)."""
    return "metal_" + metal.replace("585", "750")


def age(date: str) -> int | None:
    try:
        return (datetime.date.today() - datetime.date.fromisoformat(date)).days
    except ValueError:
        return None


ROW = 42                       # alto de cada fila de la tabla: el de un botón con su aire


class Column(QFrame):
    """Un metal con todas sus cifras; se elige con un clic."""
    clicked = Signal()

    def __init__(self, color: str, name: str, pic: str, on: bool, cells: list, tall: int = 84, row: int = ROW):
        super().__init__()
        self.name = name
        self.setObjectName("jwCol")
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(name + (": el elegido" if on else ""))
        self.setProperty("assistantAvoid", True)               # la mascota no tapa los totales
        self.setStyleSheet(f"QFrame#jwCol {{ background: {T.SURFACE_2}; border-radius: 10px; border: {f'2px solid {color}' if on else f'1px solid {T.LINE}'}; }}"
                           f"QFrame#jwCol:hover, QFrame#jwCol:focus {{ border-color: {color if on else T.EDGE_HOVER}; }}")
        v = QVBoxLayout(self)
        v.setContentsMargins(5, 6, 5, 6)
        v.setSpacing(0)
        im = QLabel()
        im.setAlignment(Qt.AlignCenter)
        im.setFixedHeight(tall)
        im.setPixmap(U.art(pic).scaled(tall - 4, tall - 2, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        v.addWidget(im)
        t = U.strong(name)
        t.setAlignment(Qt.AlignCenter)
        t.setFixedHeight(26)
        v.addWidget(t)
        self.cells = {}
        for key, cell in cells:
            cell.setFixedHeight(row)
            v.addWidget(cell)
            self.cells[key] = cell

    def mouseReleaseEvent(self, e) -> None:
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()

    def keyPressEvent(self, e) -> None:
        self.clicked.emit() if e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space) else super().keyPressEvent(e)


class Bar(QWidget):
    """En qué se va el dinero, en una franja."""

    def __init__(self, color: str):
        super().__init__()
        self.color, self.parts = color, []
        self.setFixedHeight(32)

    def tint(self, name: str) -> str:
        return TINTS.get(name, self.color)

    def set(self, parts: list) -> None:
        self.parts = parts
        self.setAccessibleName(", ".join(f"{t} {100 * v:.0f} %" for t, v in parts))
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(self.rect()), 8, 8)
        p.setClipPath(clip)
        p.fillRect(self.rect(), QColor(T.SURFACE_3))
        x = 0.0
        for t, k in self.parts:
            w = self.width() * k
            p.fillRect(QRectF(x, 0, max(w - 2, 1), self.height()), QColor(self.tint(t)))
            x += w


class CostPage(QStackedWidget):
    def __init__(self, view):
        super().__init__()
        self.v = view
        # --- todos los metales
        self.every, v = column(margins=(18, 14, 18, 12), spacing=10)
        h = QLabel("La misma joya, en cada metal")
        h.setObjectName("h1")
        self.b_add = VK.button("+ Añadir metal")
        self.m_add = QMenu(self.b_add)
        self.m_add.aboutToShow.connect(self._menu)
        self.b_add.setMenu(self.m_add)
        v.addWidget(U.row(h, None, self.b_add))
        self.table = QWidget()
        self.cols = QHBoxLayout(self.table)
        self.cols.setContentsMargins(0, 0, 0, 0)
        self.cols.setSpacing(8)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        hold, hv = column()
        hv.addWidget(self.table)
        hv.addStretch(1)
        scroll.setWidget(hold)
        v.addWidget(scroll, 1)
        self.addWidget(self.every)
        # --- en qué se va el dinero
        self.money, v = column(margins=(18, 14, 18, 12), spacing=10)
        h = QLabel("En qué se va el dinero")
        h.setObjectName("h1")
        self.which = U.plain("")
        v.addWidget(U.row(h, self.which, None, U.act("‹ Todos los metales", lambda: self.show_money(False))))
        self.bar = Bar(view.color)
        v.addWidget(self.bar)
        self.legend = QLabel()
        self.legend.setTextFormat(Qt.RichText)
        v.addWidget(self.legend)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        self.lines = Side()
        self.lines.lay.setSpacing(0)
        scroll.setWidget(self.lines)
        v.addWidget(scroll, 1)
        self.addWidget(self.money)
        self.side = Side()

    # ------------------------------------------------------------------ cuentas
    def metals(self) -> list[str]:
        d = self.v.doc
        rows = d["compare"] or list(START)
        now = d["ring"]["metal"]
        return rows if now in rows else [now, *rows][:MOST]

    def cost(self, metal: str) -> CO.Cost | None:
        v, vol = self.v, self.v.result().get("vol", {})
        if "finished" not in vol:
            return None
        return CO.cost({**v.ring, "metal": metal}, v.shop, vol["finished"], vol.get("cast"), v.doc["stones_price"], bool(v.doc["plating"]), v.doc["mark"], v.doc["bought_price"])

    # ------------------------------------------------------------------ pedir un dato
    def ask(self, key: str, metal: str = "") -> None:
        """Escribe lo que falta sin salir de aquí. `key` de `shop`, o «stones» (lo que cuesta la piedra)."""
        v = self.v
        if key == "stones":
            now, t = v.doc["stones_price"], "¿Cuánto te cuesta la piedra? (€)" if G.total(v.ring) == 1 else "¿Cuánto te cuestan todas las piedras? (€)"
        elif key == "bought":
            now, t = v.doc["bought_price"], f"{PC.bought(v.ring)}: ¿cuánto te cuesta? (€)"
        else:
            now = SH.get(v.shop, key, metal)
            t = next(x["ask"] for _g, xs in W.rows({**v.ring, "metal": metal or v.ring["metal"]}, v.shop) for x in xs if x["key"] == key and x["metal"] in ("", metal))
        got = v._text(t, "" if now is None else U.short(now))
        if not got:
            return
        try:
            x = U.euros(got) if key in ("stones", "bought") or key in SH.TARIFFS else U.read(got)
        except ValueError:
            v._warn("Escribe un número.")
            return
        if key in ("stones", "bought"):
            if not 0 <= x < 1e8:
                v._warn("Ese precio no vale.")
                return
            v.doc[key + "_price"] = x
            v.commit("Precio de la piedra" if key == "stones" else "Precio del cierre")
            return
        self.put(key, x, metal)

    def put(self, key: str, value: float, metal: str = "", date: str = "") -> None:
        try:
            SH.put(self.v.shop, key, value, metal, date)
        except ValueError as e:
            self.v._warn(str(e))
            return
        self.v.shop_changed()

    def _need(self, text: str, fn) -> QWidget:
        b = VK.button(text, "flat", tip="Escribirlo ahora")
        b.setStyleSheet(f"QPushButton {{ color: {T.WARN}; border: 1px dashed {T.WARN}; border-radius: 6px; padding: 0 5px; font-size: 11px; }}"
                        f"QPushButton:hover, QPushButton:focus {{ background: {T.SURFACE_3}; }}")
        b.clicked.connect(lambda _=False: fn())
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 4, 0, 4)
        h.addWidget(b, 0, Qt.AlignCenter)
        w.button = b
        return w

    @staticmethod
    def _cell(text: str, big: bool = False, color: str = "") -> QLabel:
        lab = QLabel(text)
        lab.setAlignment(Qt.AlignCenter)
        lab.setStyleSheet(f"border-top: 1px solid {T.LINE}; color: {color or (T.TEXT_STRONG if big else T.TEXT)};" + (" font-weight: 700; font-size: 14px;" if big else ""))
        lab.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        return lab

    def _rows(self) -> list:
        """Las filas; con algo comprado hecho (un cierre, las mariposas), también esa."""
        what = PC.bought(self.v.ring) if PC.ours(self.v.ring) else ""
        return [r for t in ROWS for r in ((t, ("bought", what.split()[0])) if t[0] == "stone" and what else (t,))]

    def _cells(self, m: str) -> list:
        c, v, busy = self.cost(m), self.v, "…"
        if c is None:
            return [(k, self._cell(busy if v.busy() else "—")) for k, _t in self._rows()]
        out = {}
        out["finished"] = self._cell(U.grams(c.finished, 2)) if c.finished.known else self._need("Falta densidad", lambda: self.ask("density", m))
        out["cast"] = self._cell(U.grams(c.cast, 2)) if c.cast.known else self._cell("—") if c.finished.known is False else self._need("Mi taller ›", v.open_shop)
        if c.melt:
            out["melt"] = self._cell(U.grams(ME.Weight(*c.melt, ""), 1))
        else:
            out["melt"] = self._cell("—") if not c.cast.known else self._need("Falta el canal", lambda: self.ask("sprue"))
        line = {x.what: x for x in c.lines}
        metal = line["Metal"]
        if metal.low is not None:
            out["metal"] = self._cell(U.money(metal.low, metal.high))
        elif SH.get(v.shop, "price", m) is None:
            out["metal"] = self._need("Falta el precio", lambda: self.ask("price", m))
        elif SH.get(v.shop, "loss") is None:
            out["metal"] = self._need("Falta la merma", lambda: self.ask("loss"))
        else:
            out["metal"] = self._cell("—")
        s = line.get("Piedras")
        out["stone"] = self._cell("Sin piedra") if s is None else self._cell(U.money(s.low)) if s.low is not None else self._need("Falta el precio", lambda: self.ask("stones"))
        b = next((x for x in c.lines if x.what == PC.bought(v.ring)), None) if PC.ours(v.ring) else None
        if b:
            out["bought"] = self._cell(U.money(b.low)) if b.low is not None else self._need("Falta el precio", lambda: self.ask("bought"))
        work = [x for x in c.lines if x.what in SH.TARIFFS.values()]
        lost = [k for k, t in SH.TARIFFS.items() if any(x.what == t and x.low is None for x in work)]
        out["work"] = self._need(f"Falta{'n' if len(lost) > 1 else ''} {len(lost)} tarifa{'s' if len(lost) > 1 else ''}", lambda: self.show_money(True)) if lost else \
            self._cell(U.money(sum(x.low for x in work)))
        out["total"] = self._cell("Incompleto", True, T.WARN) if c.partial else self._cell(U.money(*c.total), True)
        return [(k, out[k]) for k, _t in self._rows()]

    # ------------------------------------------------------------------ pintar
    def _menu(self) -> None:
        self.m_add.clear()
        now = self.metals()
        for m in ME.all_metals():
            a = self.m_add.addAction(m["name"], lambda k=m["id"]: self._toggle(k))
            a.setCheckable(True)
            a.setChecked(m["id"] in now)
            a.setEnabled(m["id"] != self.v.ring["metal"] and (m["id"] in now or len(now) < MOST))

    def _toggle(self, m: str) -> None:
        rows = self.metals()
        self.v.doc["compare"] = [x for x in rows if x != m] if m in rows else [*rows, m]
        self.v.commit("Metales que se comparan")

    def show_money(self, on: bool) -> None:
        self.setCurrentWidget(self.money if on else self.every)
        self.v.refresh()

    def choose(self, m: str) -> None:
        if m == self.v.ring["metal"]:
            self.show_money(True)
        else:
            self.v.edit(lambda r: r.update(metal=m), "Cambiar el metal")

    def _sizes(self) -> tuple[int, int]:
        """El alto del dibujo y el de cada fila: la tabla crece con la ventana."""
        n = len(self._rows())
        row = min(60, max(ROW, (self.height() - 230) // n))
        self._made = (min(200, max(84, self.height() - 130 - row * n)), row)
        return self._made

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        was = getattr(self, "_made", None)
        if was and self.v.ring is not None and self.currentWidget() is self.every and self.isVisible() and self._sizes() != was:
            self._table()

    def refresh(self) -> None:
        self._table() if self.currentWidget() is self.every else self._money()

    def _table(self) -> None:
        v, now = self.v, self.v.ring["metal"]
        VK.clear_layout(self.cols)
        names, n = column(margins=(0, 7, 0, 7), spacing=0)
        tall, row = self._sizes()
        n.addSpacing(tall + 26)
        for k, t in self._rows():
            lab = U.strong(t) if k == "total" else U.plain(t)
            lab.setFixedHeight(row)
            n.addWidget(lab)
        names.setFixedWidth(96)
        self.cols.addWidget(names)
        self.by = {}
        for m in self.metals():
            c = self.by[m] = Column(v.color, SHORT[m], picture(m), m == now, self._cells(m), tall, row)
            c.setToolTip("Ver en qué se va el dinero" if m == now else f"Elegir {W.metal(m)}")
            c.clicked.connect(lambda m=m: self.choose(m))
            self.cols.addWidget(c, 1)
        self._side(now)

    def _side(self, now: str) -> None:
        v, c = self.v, self.cost(now)
        name = U.strong(ME.get(now)["name"], 16)
        name.setWordWrap(True)
        out = [U.title("Elegido"), name]
        if c is None:
            out.append(U.Notice("info", "Calculando el peso" if v.busy() else "Sin peso todavía", v.trouble or "Unos segundos: lo mide el motor con la pieza de verdad."))
        else:
            out.append(U.line("Te cuesta", "Incompleto" if c.partial else U.money(*c.total), T.WARN if c.partial else v.color))
            if c.finished.known and c.finished.low != c.finished.high:
                out.append(VK.note("El peso va con margen porque cada taller hace su mezcla de metal."))
            if c.partial:
                out.append(self._lost(c))
        for m in self.metals():
            if SH.get(v.shop, "shrink", m) is None and (m == now or SH.get(v.shop, "price", m) is not None):
                out.append(U.Notice("bad", f"En {W.metal(m)} no se puede fundir aún", "Tu taller no ha dicho cuánto encoge.", [("Escribirlo", lambda m=m: self.ask("shrink", m))]))
        out += [U.act("En qué se va el dinero ›", lambda: self.show_money(True)), VK.note("Es lo que te cuesta a ti. El precio de venta lo pones tú.", "faint")]
        self.side.fill(*out)

    @staticmethod
    def _lost(c: CO.Cost) -> QWidget:
        return U.Notice("warn", "Falta por saber", "; ".join(x.split(" (")[0].removeprefix("Tarifa: ").lower() for x in c.missing).capitalize() + ".")

    def _money(self) -> None:
        v, m = self.v, self.v.ring["metal"]
        c = self.cost(m)
        self.which.setText(ME.get(m)["name"])
        if c is None:
            self.bar.set([])
            self.legend.setText("")
            self.lines.fill(VK.note(v.trouble or "Calculando el peso de la pieza…"))
            self._price(m, None)
            return
        parts = [] if c.partial else CO.share(c)
        self.bar.set(parts)
        self.legend.setText("&nbsp;&nbsp;&nbsp;".join(f"<span style='color:{self.bar.tint(t)}'>■</span> <span style='color:{T.TEXT}'>{t}</span> <b>{100 * k:.0f} %</b>" for t, k in parts)
                            or f"<span style='color:{T.MUTED}'>Cuando esté todo, aquí verás qué parte se lleva cada cosa.</span>")
        price, loss = SH.get(v.shop, "price", m), SH.get(v.shop, "loss")
        rows = []
        for x in c.lines:
            key = next((k for k, t in SH.TARIFFS.items() if t == x.what), "")
            if x.what == "Metal":
                note = "" if x.low is None else f"{U.grams(c.cast)} a {U.short(price)} €/g, más un {U.short(loss)} % que se pierde"
                fn = (lambda: self.ask("density", m)) if not c.finished.known else (lambda: self.ask("price", m)) if price is None else (lambda: self.ask("loss")) if loss is None else v.open_shop
            elif x.what == "Piedras":
                every = G.stones(v.ring)
                s, n = every[0]
                note, fn = f"{n} {ST.gem(s['gem'])['name'].lower()} de {U.short(s['w'])} mm" + (f" y {G.total(v.ring) - n} más" if len(every) > 1 else "") + " · precio tuyo", lambda: self.ask("stones")
            elif not key:                                      # comprado hecho
                note, fn = f"{x.note} · precio tuyo", lambda: self.ask("bought")
            else:
                f = SH.fact(v.shop, key)
                note, fn = " · ".join(t for t in (x.note, f"Tarifa de {v.shop['name']}" if f else "") if t), lambda k=key: self.ask(k)
            rows.append(self._line(("Piedra" if G.total(v.ring) == 1 else "Piedras") if x.what == "Piedras" else x.what.split(",")[0], note, None if x.low is None else U.money(x.low, x.high), fn))
        rows.append(self._line("Total", "", "Incompleto" if c.partial else U.money(*c.total), None, True, T.WARN if c.partial else ""))
        self.lines.fill(*rows)
        self.lines.lay.addStretch(1)
        self._price(m, c)

    def _line(self, name: str, note: str, value: str | None, fn, big: bool = False, color: str = "") -> QWidget:
        w = QFrame()
        w.setObjectName("jwMoney")
        w.setStyleSheet(f"QFrame#jwMoney {{ border: none; border-top: 1px solid {T.EDGE_HOVER if big else T.LINE}; }}")
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 6, 0, 6)
        a, b = U.strong(name, 15 if big else 0), QLabel(note)
        a.setFixedWidth(150)
        b.setObjectName("muted")
        h.addWidget(a)
        h.addWidget(b, 1)
        if value is None:
            h.addWidget(self._need("Escribir", fn))
        elif fn is None:
            h.addWidget(U.strong(value, 15) if not color else self._total(value, color))
        else:
            t = VK.button(value, "flat", tip="Cambiarlo")
            t.setStyleSheet(f"color: {T.TEXT_STRONG}; font-weight: 700;")
            t.clicked.connect(lambda _=False: fn())
            h.addWidget(t)
        w.name = name
        return w

    @staticmethod
    def _total(text: str, color: str) -> QLabel:
        lab = QLabel(text)
        lab.setStyleSheet(f"color: {color}; font-weight: 700; font-size: 15px;")
        return lab

    # --- el precio del metal, con su día
    def _price(self, m: str, c: CO.Cost | None) -> None:
        v, f = self.v, SH.fact(self.v.shop, "price", m)
        pay = QLineEdit(f"{U.short(f['value'])} €/g" if f else "")
        pay.setPlaceholderText("€ por gramo")
        pay.setAccessibleName("Lo que pagas por gramo")
        pay.setFixedWidth(110)
        when = QLineEdit(self._show(f["date"]) if f else "")
        when.setPlaceholderText("día/mes/año")
        when.setAccessibleName("Qué día lo miraste")
        when.setFixedWidth(110)
        when.setEnabled(bool(f))
        pay.editingFinished.connect(lambda: self._pay(m, pay, f))
        when.editingFinished.connect(lambda: self._when(m, when, f))
        self.pay, self.when = pay, when
        out = [U.title(f"Precio: {W.metal(m)}"), U.row(U.plain("Lo que pagas"), None, pay), U.row(U.plain("Lo miraste el"), None, when)]
        n = age(f["date"]) if f else None
        if f and (n is None or n >= OLD):
            out.append(U.Notice("warn", f"Tiene {n} días" if n is not None else "No sabemos de qué día es", "El metal cambia de precio. Míralo antes de dar un presupuesto.",
                                [("Sigue igual", lambda: self.put("price", f["value"], m))]))
        out.append(U.Notice("info", "PhootFlow no busca precios en internet"))
        if c is not None and c.partial:
            out.append(self._lost(c))
            if SH.get(v.shop, "shrink", m) is None:
                out.append(U.act("Escribir cuánto encoge", lambda: self.ask("shrink", m)))
        if c is not None:
            out += [U.title("Metal que hay que poner"), U.line("La pieza", U.grams(c.cast)), U.line("Con el canal por donde entra", U.grams(ME.Weight(*c.melt, "")) if c.melt else "—"),
                    VK.note("Lo que sobra del canal se vuelve a fundir. Aquí no se cobra: solo lo que se pierde.")]
        for on, text, fn in ((bool(v.doc["plating"]), "Lleva baño" + (f": {v.doc['plating'].lower()}" if v.doc["plating"] else ""), self._plating), (v.doc["mark"], "Lleva contraste", self._mark)):
            b = QCheckBox(text)
            b.setChecked(on)
            b.toggled.connect(fn)
            out.append(b)
        self.side.fill(*out)

    @staticmethod
    def _show(d: str) -> str:
        y = d.split("-")
        return "/".join(reversed(y)) if len(y) == 3 else d

    def _pay(self, m: str, e: QLineEdit, f: dict | None) -> None:
        t = e.text().strip()
        if t == (f"{U.short(f['value'])} €/g" if f else ""):
            return
        try:
            x = U.read(t) if t else None
        except ValueError:
            self.v._warn("Escribe el precio por gramo con números.")
            self.refresh()
            return
        self.put("price", x, m)

    def _when(self, m: str, e: QLineEdit, f: dict) -> None:
        t = e.text().strip()
        if t == self._show(f["date"]):
            return
        try:
            d = datetime.datetime.strptime(t, "%d/%m/%Y").date()
            if d > datetime.date.today():
                raise ValueError
        except ValueError:
            self.v._warn("Escribe el día así: 12/12/2026, y que no sea de los que aún no han llegado.")
            self.refresh()
            return
        self.put("price", f["value"], m, d.isoformat())

    def _plating(self, on: bool) -> None:
        got = (self.v._text("¿De qué es el baño?", "Rodio") or "Rodio") if on else ""
        self.v.doc["plating"] = got[:60]
        self.v.commit("Baño")

    def _mark(self, on: bool) -> None:
        self.v.doc["mark"] = on
        self.v.commit("Contraste")


