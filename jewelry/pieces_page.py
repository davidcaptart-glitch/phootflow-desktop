"""Joyería, lo de colgantes, pendientes y pulseras (Qt, láminas 22 a 26 de Joyeria5, D-383): «¿Qué quieres hacer?» y los mandos de Diseño de cada una.

Las medidas salen de `pieces.DIMS` y `pieces.FIT`; lo que solo sabe quien la hace (su cadena, su mano, su tope de peso) se escribe aquí y, hasta entonces, se dice.
"""
from __future__ import annotations

import functools
import json
import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF, QTransform
from PySide6.QtWidgets import QFrame, QGridLayout, QLabel, QLineEdit, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

import theme as T
import workspaces.view_kit as VK
from textos import coma

from . import checks as C
from . import checks_pieces as CP
from . import fixes as F
from . import look as L
from . import pieces as P
from . import quick_pieces as QP
from . import shop as SH
from . import ui_kit as U

ASK = "¿Qué quieres hacer?"
RINGS = (("sol6", "Solitario"), ("bez", "Chatón"), ("wed", "Alianza"), ("wedwide", "Ancho"))
FITTED = {"ring": "la talla del dedo", "pendant": "la cadena y cómo cuelga", "earrings": "el peso en cada oreja", "bracelet": "el contorno de la muñeca"}
START = {"ring": "Diseñar un anillo", "pendant": "Diseñar un colgante", "earrings": "Diseñar unos pendientes", "bracelet": "Diseñar una pulsera"}
FACE = {"ring": "modelo_sol6", "pendant": "base_pendant_bezel", "earrings": "base_earrings_hook", "bracelet": "base_bracelet_open"}
TAB = {"pendant": "Asa", "earrings": "Oreja", "bracelet": "Muñeca"}
BLANK = "Para seguirla en FORMS y SCULPT"
#        medida: (nombre corto, paso)
NAME = {"d": "Diámetro", "w": "Ancho", "h": "Alto", "t": "Grosor", "wire": "Hilo", "width": "Ancho", "thick": "Grosor", "l": "Largo", "pl": "Largo", "pw": "Ancho",
        "ease": "Holgura", "gap": "Abertura"}


class StartPage(QWidget):
    """La entrada: una tarjeta por tipo de joya, con sus bases."""

    def __init__(self, view, rings, mine):
        """`rings()` abre la galería de anillos; `mine()`, las joyas guardadas."""
        super().__init__()
        self.v = view
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(12)
        h1 = QLabel(ASK)
        h1.setObjectName("h1")
        self.b_open = U.act("Abrir una joya…", mine)
        lay.addWidget(U.row(h1, U.plain("Pulsa una base para empezar con ella"), None, self.b_open))
        hold, g = QWidget(), QGridLayout()
        hold.setLayout(g)
        g.setContentsMargins(0, 0, 6, 0)
        g.setSpacing(14)
        self.picks: dict[str, U.Picks] = {}
        self.go: dict[str, object] = {}
        for i, (k, name) in enumerate((("ring", "Anillo"), *P.KINDS.items())):
            f = QFrame()
            f.setObjectName("jwKind")
            f.setStyleSheet(f"QFrame#jwKind {{ background: {T.SURFACE}; border: 1px solid {T.LINE}; border-radius: 12px; }}")
            v = QVBoxLayout(f)
            v.setContentsMargins(14, 12, 14, 14)
            v.setSpacing(8)
            pic = QLabel()
            pic.setAlignment(Qt.AlignCenter)
            pic.setFixedHeight(150)
            pic.setMinimumWidth(120)
            pix = U.art(FACE[k])
            if not pix.isNull():
                pic.setPixmap(pix.scaled(230, 150, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            v.addWidget(pic)
            v.addWidget(U.strong(name, 17))
            v.addWidget(VK.note(f"Se ajusta con: {FITTED[k]}"))
            items = [(m, t, "modelo_" + m) for m, t in RINGS] if k == "ring" else [(b, t, f"base_{k}_{b}", BLANK if b == "blank" else "") for b, t in P.BASES[k].items()]
            p = self.picks[k] = U.Picks(view.color, items, 3 if len(items) > 4 else 2, height=76)
            p.picked.connect(lambda b, k=k: self.start(k, b))
            v.addWidget(p)
            v.addStretch(1)
            b = self.go[k] = U.act(START[k], rings if k == "ring" else lambda k=k: self.start(k, next(iter(P.BASES[k]))))
            v.addWidget(b)
            g.addWidget(f, 0, i)
            g.setColumnStretch(i, 1)
        g.setRowStretch(1, 1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(hold)
        lay.addWidget(scroll, 1)
        lay.addWidget(VK.note("Todo se puede cambiar después. «Lisa» es una base sin nada, para darle tú la forma en FORMS y en SCULPT.", "faint"))

    def start(self, kind: str, base: str) -> None:
        self.picks[kind].set("")
        if kind == "ring":
            from .pages import models
            self.v.new_project(next(m for m in models()["models"] if m["id"] == base)["ring"])
        else:
            self.v.new_project({"kind": kind, "base": base})


# ------------------------------------------------------------------ dibujos pequeños
@functools.lru_cache(16)
def _side(key: str) -> list:
    """El colgante de lado, como triángulos de (z, y) con su luz: [(metal o piedra, luz, 3 puntos)], de atrás hacia delante."""
    r, out = json.loads(key), []
    from . import make as MK
    where = {k: (m, at) for k, m, at in P.layout(r)}
    back = P.VIEW.T
    items = []
    for k, parts in QP.pieces(r).items():
        m, at = where[k]
        items += [("asa" if k else "", (p @ m + at) @ back, t) for p, t, _n in parts.values()]
    items += [("stone", pos @ back, tri) for _p, pos, tri in MK.stone_meshes(r)]
    for what, pos, tri in items:
        q = pos[tri]
        n = np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0])
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
        see = n[:, 0] < -1e-6
        out += [(float(-c[:, 0].mean()), what, float(0.5 + 0.5 * max(0.0, -k[0])), [(float(z), float(y)) for _x, y, z in c]) for c, k in zip(q[see], n[see])]
    return [x[1:] for x in sorted(out, key=lambda x: x[0])]


class HangView(QWidget):
    """De lado: cómo queda al colgar. A la izquierda, quien lo lleva."""

    def __init__(self, color: str):
        super().__init__()
        self.color, self.ring, self.angle = color, None, 0.0
        self.setFixedHeight(124)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set(self, ring: dict, angle: float) -> None:
        self.ring, self.angle = ring, angle
        self.setAccessibleName(f"De lado, cuelga con {abs(angle):.0f} grados de inclinación")
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.SURFACE))
        p.drawRoundedRect(self.rect(), 10, 10)
        if self.ring is None:
            return
        r = self.ring
        faces = _side(json.dumps({**r, "extra": []}, sort_keys=True))
        pts = np.array([q for _w, _s, c in faces for q in c])
        y, z = CP.pivot(r)
        lo, hi = pts.min(axis=0), pts.max(axis=0)
        k = min((self.height() - 26) / (hi[1] - lo[1]), (self.width() - 90) / (hi[0] - lo[0] + 2))
        cx, top = self.width() / 2, 13.0
        p.setPen(QPen(QColor(T.EDGE_HOVER), 1, Qt.DashLine))
        p.drawLine(QPointF(cx, 4), QPointF(cx, self.height() - 4))
        base = QTransform().translate(cx, top + (hi[1] - y) * k).scale(k, -k)
        lean = QTransform(base).rotate(self.angle).translate(-z, -y)
        fixed = QTransform(base).translate(-z, -y)
        p.setPen(Qt.NoPen)
        metal, stone = QColor(L.metal(r["metal"])["color"]), QColor(self.color)
        for what, light, c in faces:
            p.setTransform(fixed if what == "asa" else lean)
            col = QColor(stone if what == "stone" else metal)
            col = QColor.fromRgbF(*(min(1.0, v * light) for v in col.getRgbF()[:3]))
            p.setBrush(col)
            p.setPen(QPen(col, 0))
            p.drawPolygon(QPolygonF([QPointF(*q) for q in c]))
        p.resetTransform()
        f = p.font()
        f.setPixelSize(11)
        p.setFont(f)
        p.setPen(QColor(T.MUTED))
        p.drawText(QRectF(8, 6, 90, 16), Qt.AlignLeft, "De lado")
        p.drawText(QRectF(self.width() - 78, self.height() - 22, 70, 16), Qt.AlignRight, "delante")


class WristView(QWidget):
    """Desde arriba: la muñeca, la pulsera y lo que queda libre."""

    def __init__(self, color: str):
        super().__init__()
        self.color, self.ring = color, None
        self.setFixedHeight(150)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set(self, ring: dict) -> None:
        self.ring = ring
        a, b = (2 * x for x in P.wrist(ring["size"]))
        self.setAccessibleName(f"Desde arriba: la muñeca mide unos {a:.0f} por {b:.0f} milímetros")
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.SURFACE))
        p.drawRoundedRect(self.rect(), 10, 10)
        r = self.ring
        if r is None:
            return
        rigid = r["base"] in P.RIGID
        room = P.around(r) if rigid else P.closed(r)
        thick = r["body"]["thick"] if rigid else r["body"]["wire"] * 2
        a, b = P.wrist(room)
        k = min((self.width() - 30) / (2 * (a + thick)), (self.height() - 22) / (2 * (b + thick)))
        p.translate(self.width() / 2, self.height() / 2)

        def oval(mm):
            at = P._walk(mm)
            return QPolygonF([QPointF(x * k, z * k) for x, z, _t in (at(s) for s in np.linspace(-mm / 2, mm / 2, 121))])
        gold = QColor(L.metal(r["metal"])["color"])
        line = QPen(gold, max(2.0, thick * k), Qt.SolidLine if rigid else Qt.DashLine, Qt.FlatCap)
        p.setBrush(Qt.NoBrush)
        p.setPen(line)
        ring = oval(room + math.pi * thick)
        if r["base"] == "open":                                # abierta por detrás
            gap = r["body"]["gap"] / 2 * k
            ring = QPolygonF([q for q in ring if not (q.y() < 0 and abs(q.x()) < gap)])
            p.drawPolyline(ring)
        else:
            p.drawPolygon(ring)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.SURFACE_4))
        p.drawPolygon(oval(r["size"]))
        x, y = (2 * v for v in P.wrist(r["size"]))
        f = p.font()
        f.setPixelSize(12)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(T.TEXT_STRONG))
        p.drawText(QRectF(-80, -18, 160, 18), Qt.AlignCenter, f"{x:.0f} × {y:.0f} mm")
        f.setBold(False)
        f.setPixelSize(11)
        p.setFont(f)
        p.setPen(QColor(T.MUTED))
        p.drawText(QRectF(-80, 0, 160, 16), Qt.AlignCenter, "la muñeca")


class WeightBar(QWidget):
    """Lo que lleva cada oreja y el tope que has puesto."""

    def __init__(self, color: str):
        super().__init__()
        self.color, self.now, self.most = color, None, None
        self.setFixedHeight(16)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set(self, now: float | None, most: float | None) -> None:
        self.now, self.most = now, most
        self.setAccessibleName("" if now is None or most is None else f"{coma(now):.1f} de {coma(most):g} gramos")
        self.setVisible(now is not None and most is not None)
        self.update()

    def paintEvent(self, _e) -> None:
        if self.now is None or self.most is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, full = self.width() - 2, max(self.most * 1.25, self.now)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.SURFACE_4))
        p.drawRoundedRect(QRectF(1, 4, w, 8), 4, 4)
        p.setBrush(QColor(T.WARN if self.now > self.most else self.color))
        p.drawRoundedRect(QRectF(1, 4, max(8.0, w * self.now / full), 8), 4, 4)
        x = 1 + w * self.most / full
        p.setPen(QPen(QColor(T.WHITE), 2))
        p.drawLine(QPointF(x, 1), QPointF(x, 15))


class Known(QWidget):
    """Un dato que solo sabe el usuario: vacío hasta que lo escribe. `done(valor o None)`."""
    done = Signal(object)

    def __init__(self, name: str, unit: str, hint: str):
        super().__init__()
        self.unit, self.v = unit, None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(1)
        self.edit = QLineEdit()
        self.edit.setFixedWidth(82)
        self.edit.setAlignment(Qt.AlignRight)
        self.edit.setPlaceholderText("Escribir…")
        self.edit.setAccessibleName(name)
        self.edit.setToolTip(hint)
        self.edit.editingFinished.connect(self._typed)
        self.state = QLabel()
        lab = QLabel(name)
        lab.setObjectName("muted")
        v.addWidget(U.row(lab, None, self.state, self.edit, spacing=8))

    def set(self, v: float | None, state: str = "", color: str = "") -> None:
        self.v = v
        self.edit.setText("" if v is None else f"{U.short(v)} {self.unit}")
        self.state.setText(state)
        self.state.setStyleSheet(f"color: {color or T.MUTED}; font-weight: 600;")

    def _typed(self) -> None:
        t = self.edit.text().strip()
        try:
            got = U.read(t) if t else None
        except ValueError:
            got = self.v
        if got != self.v:
            self.done.emit(got)
        else:
            self.set(self.v, self.state.text(), self.state.palette().windowText().color().name())


# ------------------------------------------------------------------ los mandos
class PieceSide(QWidget):
    """«Base» en Diseño: con qué se empieza y sus medidas."""

    def __init__(self, view):
        super().__init__()
        self.v, self._sig = view, None
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(5)
        self.dials: dict[str, U.Dial] = {}

    def _build(self, r: dict) -> None:
        v, c, add = self.v, self.v.color, self.lay.addWidget
        VK.clear_layout(self.lay)
        kind, base = r["kind"], r["base"]
        add(U.title("Base"))
        self.bases = U.Picks(c, [(b, t, f"base_{kind}_{b}", BLANK if b == "blank" else "") for b, t in P.BASES[kind].items()], 3, height=66)
        self.bases.picked.connect(self.change)
        add(self.bases)
        self.dials, self.shape = {}, None
        if kind == "bracelet" and base in P.RIGID:
            add(U.title("El aro"))
            self.shape = U.Segments(c, list(P.BANDS.items()))
            self.shape.picked.connect(lambda k: v.edit(lambda r: r["body"].update(type=k), "Cambiar el aro"))
            add(self.shape)
        elif kind == "bracelet":
            add(U.title("El eslabón"))
        row = []
        for k, spec in P.DIMS.get((kind, base), {}).items():
            if kind == "bracelet" and k in ("ease", "gap"):    # van en «Muñeca»
                continue
            row.append(self.dial(("body", k), spec, NAME[k]))
        k = next((i for i, d in enumerate(row) if d is self.dials.get("pl")), len(row))
        for part in (row[:k], row[k:]):
            if part and part[0] is self.dials.get("pl"):
                add(U.title("La placa"))
            for i in range(0, len(part), 2):
                add(U.row(*part[i:i + 2], spacing=14))
        self.say = VK.note("")
        add(self.say)

    def dial(self, at: tuple, spec: tuple, name: str) -> U.Dial:
        """Un mando para esa medida."""
        v, (part, k) = self.v, at
        _start, lo, hi, _what = spec
        d = U.Dial(v.color, name, lo, hi, 0.1 if hi <= 80 else 1.0)
        d.moved.connect(lambda x: v.try_edit(lambda r: r[part].update({k: x})))
        d.done.connect(lambda x: v.edit(lambda r: r[part].update({k: x}), name, part + k))
        self.dials[k] = d
        return d

    def change(self, b: str) -> None:
        """Otra base: el metal, la piedra y el asa que valgan en las dos se quedan."""
        r = self.v.ring
        if b == r["base"]:
            return
        kind = r["kind"]
        new = {"kind": kind, "base": b, "metal": r["metal"], "size": r["size"], "fit": {k: x for k, x in r["fit"].items() if k != "type" or kind == "pendant"}, "body": {}}
        have = P.DIMS.get((kind, b), {})
        if (kind, b) != ("bracelet", "plate") and r["base"] != "plate":
            new["body"] = {k: min(max(x, have[k][1]), have[k][2]) for k, x in r["body"].items() if k in have and k != "ease"}
        if r["stone"] and b in P.STONED[kind]:
            want = b if kind == "pendant" and b in ("prongs", "bezel") else "bezel" if b in ("drop", "long") else r["setting"]["type"]
            new["stone"], new["setting"] = r["stone"], r["setting"] if want == r["setting"]["type"] else {"type": want}
        if b in P.RIGID and r["base"] in P.RIGID:
            new["groups"], new["body"]["type"], new["body"]["ease"] = r["groups"], r["body"]["type"], r["body"]["ease"]
        bare = {k: x for k, x in new.items() if k != "setting"}
        for tried in (new, {**new, "body": {}}, {**bare, "body": {}}, {**bare, "stone": None, "body": {}}, {k: new[k] for k in ("kind", "base", "metal", "size")}):
            try:                                               # si sus medidas no valen en la otra, las de partida
                got = P.clean(tried)
                break
            except ValueError:
                continue
        self.v.replace(got, "Cambiar la base")

    def refresh(self) -> None:
        r = self.v.ring
        if self._sig != (r["kind"], r["base"]):
            self._sig = (r["kind"], r["base"])
            self._build(r)
        self.bases.set(r["base"])
        for k, d in self.dials.items():
            d.set(r["body"][k])
        if self.shape:
            self.shape.set(r["body"]["type"])
        text = {"links": f"Se diseña un eslabón y salen los {P.count(r)}. Tu taller los funde sueltos, los une y los suelda." if r["base"] == "links" else "",
                "plate": "La placa va delante y los eslabones, la mitad a cada lado. Un nombre se graba en FORMS." if r["base"] == "plate" else "",
                "blank": "Una base lisa. Dale tú la forma con «Seguir a mano»: en FORMS con medidas, o esculpida en SCULPT."}.get(r["base"], "")
        self.say.setText(text)
        self.say.setVisible(bool(text))


class FitSide(QWidget):
    """Cómo se lleva: el asa y la cadena, lo que entra en la oreja y lo que pesa, o la muñeca y el cierre."""

    def __init__(self, view):
        super().__init__()
        self.v, self._sig = view, None
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(5)

    def _dial(self, part: str, k: str, name: str) -> U.Dial:
        spec = (P.FIT if part == "fit" else {self.v.ring["kind"]: P.DIMS[self.v.ring["kind"], self.v.ring["base"]]})[self.v.ring["kind"]][k]
        d = PieceSide.dial(self, (part, k), spec, name)
        self.parts[k] = part
        return d

    def _known(self, k: str, name: str, unit: str, hint: str) -> Known:
        w = self.known[k] = Known(name, unit, hint)
        w.done.connect(lambda x: self.v.edit(lambda r: r["fit"].update({k: x}), name, k))
        return w

    def _build(self, r: dict) -> None:
        v, c, add = self.v, self.v.color, self.lay.addWidget
        VK.clear_layout(self.lay)
        self.dials, self.parts, self.known, self.type = {}, {}, {}, None
        self.pic = self.bar = None
        kind, f = r["kind"], r["fit"]

        def types(items):
            self.type = U.Segments(c, items)
            self.type.picked.connect(lambda k: v.edit(lambda r: r["fit"].update(type=k), "Cambiar cómo se sujeta"))
            add(self.type)
        if kind == "pendant":
            add(U.title("El asa"))
            types([("drop", "Con anilla"), ("hidden", "Escondida"), ("fixed", "Fija")])
            add(U.row(self._dial("fit", "h", "Alto"), self._dial("fit", "w", "Ancho") if f["type"] == "drop" else self._dial("fit", "t", "Grosor"), spacing=14))
            add(U.title("Qué pasa por ella"))
            add(self._known("chain", "Tu cadena", "mm", "El grosor de la cadena que llevará. Mídela con un calibre"))
            add(self._known("end", "Su cierre", "mm", "Lo más ancho del cierre o de la anilla del final"))
            self.pic = HangView(c)
        elif kind == "earrings":
            add(U.title("Cuántos"))
            self.pair = U.Segments(c, list(P.PAIRS.items()))
            self.pair.picked.connect(lambda k: v.edit(lambda r: r["fit"].update(pair=k), "Uno o un par"))
            add(self.pair)
            add(VK.note("Dos distintos: próximamente. De momento, haz dos joyas con «Solo uno».", "faint"))
            add(U.title("Cómo se pone"))
            if f["type"] == "hoop":
                add(VK.note("Se abre por arriba: la aguja va soldada en una punta y entra en la otra."))
                add(self._dial("fit", "wire", "Grosor de la aguja"))
            else:
                types([("post", "Palillo"), ("hook", "Gancho")])
                add(U.row(self._dial("fit", "wire", "Grosor"), self._dial("fit", "long", "Largo") if f["type"] == "post" else self._dial("fit", "h", "Alto"), spacing=14))
            add(U.title("Peso en cada oreja"))
            self.bar = WeightBar(c)
            add(self.bar)
            add(self._known("most", "Tu tope", "g", "Lo que quieres que pese como mucho cada uno. Lo decides tú"))
        else:
            rigid = r["base"] in P.RIGID
            add(U.title("La muñeca"))
            add(self._dial("body", "ease", "Holgura todo alrededor" if rigid else "Holgura en total"))
            if r["base"] == "open":
                add(self._dial("body", "gap", "Abertura"))
            elif rigid:
                add(self._known("hand", "La mano, cerrada", "mm", "Con el pulgar pegado a la palma, el contorno por los nudillos"))
            else:
                add(U.title("El cierre"))
                add(self._dial("fit", "clasp", "Largo, con sus anillas"))
            self.pic = WristView(c)
        self.notes = QVBoxLayout()
        self.notes.setSpacing(5)
        if self.pic:
            add(self.pic)
        self.lay.addLayout(self.notes)

    def _arrange(self, code: str, text: str) -> tuple:
        """El botón que arregla ese aviso."""
        v = self.v

        def go():
            i = next((i for i in C.ring(v.ring, v.limits()) if i.code == code), None)
            got = F.fix(v.ring, i, v.limits()) if i else None
            if got:
                v.replace(got[0], text)
            else:
                v.toast("Con estas medidas no llega: prueba a cambiar la base.")
        return text, go

    def refresh(self) -> None:
        v, r = self.v, self.v.ring
        kind, f = r["kind"], r["fit"]
        sig = (kind, r["base"], f.get("type"))
        if self._sig != sig:
            self._sig = sig
            self._build(r)
        for k, d in self.dials.items():
            d.set(r[self.parts[k]][k])
        if self.type:
            self.type.set(f["type"])
        for k, w in self.known.items():
            w.set(f[k])
        VK.clear_layout(self.notes)
        add = self.notes.addWidget
        bad = {i.code: i for i in v.issues()}
        if kind == "pendant":
            free = P.hole(r)
            for k in ("chain", "end"):
                if f[k] is not None:
                    self.known[k].set(f[k], *(("Pasa", T.OK) if f[k] <= free else ("No pasa", T.DANGER if k == "chain" else T.WARN)))
            a = CP.lean(r)
            self.pic.set(r, a)
            add(VK.note(f"El hueco mide {coma(free):.1f} mm. " + ("Cuelga derecho." if abs(a) <= CP.LEAN else f"Cuelga con unos {abs(a):.0f}° de inclinación: la cara mira un poco hacia {'arriba' if a > 0 else 'abajo'}.")))
            if "chain" in bad and bad["chain"].level == C.STOP:
                add(U.Notice("bad", "Tu cadena no pasa", "", [self._arrange("chain", "Agrandar el asa")]))
            elif "end" in bad:
                add(U.Notice("warn", "El cierre no pasa", "La cadena se pone antes de cerrar el asa.", [self._arrange("end", "Agrandar el asa")]))
            if "lean" in bad:
                add(U.act("Ponerlo recto", self._arrange("lean", "Ponerlo recto")[1], tip="Mueve el asa hacia donde está el peso"))
        elif kind == "earrings":
            self.pair.set(f["pair"])
            st = v.result().get("vol", {}).get("finished")
            g = CP.grams(r, st, SH.get(v.shop, "density", r["metal"]))
            self.bar.set(g, f["most"])
            add(VK.note("Sin peso: falta la densidad de tu aleación." if g is None else f"Ahora, {coma(g):.1f} g con su piedra." if r["stone"] else f"Ahora, {coma(g):.1f} g."))
            if "weight" in bad and bad["weight"].level != C.MISSING:
                add(U.Notice("warn", "Pasa de tu tope", "Hazlo más fino, más pequeño o en un metal más ligero."))
            add(VK.note("El tope lo pones tú. PhootFlow avisa si te pasas.", "faint"))
            if P.bought(r):
                add(VK.note(f"{'Las mariposas se compran hechas' if f['pair'] == 'mirror' else 'La mariposa se compra hecha'}: ni se dibuja{'n' if f['pair'] == 'mirror' else ''} ni se funde{'n' if f['pair'] == 'mirror' else ''}.", "faint"))
        else:
            self.pic.set(r)
            if "wrist" in bad:
                i = bad["wrist"]
                add(U.Notice("warn", "Hay que abrirla para ponérsela", f"La muñeca mide unos {i.limit:.0f} mm de canto y la abertura, {coma(i.value):g}. Pregunta a tu taller si aguanta.", [self._arrange("wrist", "Abrir más")]))
            if "hand" in bad and bad["hand"].level == C.STOP:
                add(U.Notice("bad", "No entra la mano", bad["hand"].why + ".", [self._arrange("hand", "Darle holgura")]))
            if r["base"] not in P.RIGID:
                add(VK.note(f"Son {P.count(r)} eslabones: cerrada mide {coma(P.closed(r) / 10):.1f} cm. Un eslabón más o menos son {coma(P.pitch(r) / 10):.1f} cm."))
                add(U.Notice("info", "El cierre se compra hecho", "Aquí cuenta su largo. No se funde. Su precio lo pones tú, en Peso y coste."))
            elif r["base"] != "open":
                add(VK.note(f"Por dentro mide {coma(P.around(r) / 10):.1f} cm de contorno. Con bisagra: próximamente.", "faint"))
