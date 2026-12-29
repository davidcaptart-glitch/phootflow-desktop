"""Joyería › Piedras (Qt, lámina D-368): forma, cuál es y medidas; de lado, con sus cotas, y si cabe en el anillo.

Las formas que aún no tienen engaste se ven, pero no se eligen. «La tengo comprada»: las medidas de la piedra de verdad mandan sobre las de tabla.
"""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMenu, QSizePolicy, QVBoxLayout, QWidget

import theme as T
import ui as UI
import workspaces.view_kit as VK
from textos import coma

from . import checks as C
from . import gems as G
from . import hand as HD
from . import pieces as PC
from . import stage as S
from . import stones as ST
from . import ui_kit as U
from .gems_side import about
from .pages import Side, column

SHAPES = (("brilliant", "Brillante"), ("oval", "Oval"), ("emerald", "Esmeralda"), ("baguette", "Baguette"), ("cabochon", "Cabujón"))
LO, HI = 0.8, 12.0


class SideView(QWidget):
    """La piedra de lado, con su ancho y su alto."""

    def __init__(self, color: str):
        super().__init__()
        self.color, self.stone = color, None
        self.setFixedHeight(170)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set(self, stone: dict) -> None:
        self.stone = ST.clean(stone)
        h = ST.heights(stone)
        self.setAccessibleName(f"La piedra de lado: {coma(self.stone['w']):.2f} mm de ancho y {coma(h['top'] - h['culet']):.2f} mm de alto")
        self.update()

    def paintEvent(self, _e) -> None:
        if self.stone is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.SURFACE))
        p.drawRoundedRect(self.rect(), 10, 10)
        s, h = self.stone, ST.heights(self.stone)
        w, tall = s["l"], h["top"] - h["culet"]
        k = min((self.width() - 110) / w, 92 / tall)
        cx, top = self.width() / 2 - 14, 52.0

        def at(x, z):
            return QPointF(cx + x * k, top + (h["top"] - z) * k)
        tint = QColor(ST.gem(s["gem"])["color"])
        for q in ST.facets(s):                                 # las caras que miran hacia aquí, más claras cuanto más de frente
            q = np.asarray(q)
            n = np.cross(q[1] - q[0], q[2] - q[0])
            n = n / max(np.linalg.norm(n), 1e-12)
            if n[1] > -1e-6:
                continue
            shade = 0.45 + 0.55 * abs(float(n @ np.array([-0.35, -0.62, 0.70])))
            c = QColor(*(round(v * shade) for v in tint.getRgb()[:3]))
            p.setBrush(c)
            p.setPen(QPen(QColor(T.WHITE) if tint.lightness() < 200 else QColor(T.EDGE_HOVER), 0.7))
            p.drawPolygon(QPolygonF([at(v[0], v[2]) for v in q]))
        p.setPen(QPen(QColor(self.color), 1.2))
        a, b, y = at(-w / 2, 0).x(), at(w / 2, 0).x(), top - 16
        p.drawLine(QPointF(a, y), QPointF(b, y))
        x, y0, y1 = b + 16, top, top + tall * k
        p.drawLine(QPointF(x, y0), QPointF(x, y1))
        for q in ((a, y, 0), (b, y, 0), (x, y0, 1), (x, y1, 1)):
            d = (4, 0) if q[2] else (0, 4)
            p.drawLine(QPointF(q[0] - d[0], q[1] - d[1]), QPointF(q[0] + d[0], q[1] + d[1]))
        f = p.font()
        f.setPixelSize(12)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(T.TEXT_STRONG))
        p.drawText(int(cx - 60), int(y - 22), 120, 18, Qt.AlignCenter, f"{U.short(w)} mm")
        p.drawText(int(x + 7), int((y0 + y1) / 2 - 9), 70, 18, Qt.AlignLeft | Qt.AlignVCenter, f"{U.num(tall, 1)} mm")


class OwnStone(QDialog):
    """Las medidas de la piedra que ya se tiene, en mm."""
    ROWS = (("w", "Ancho"), ("l", "Largo"), ("crown", "Parte de arriba"), ("pavilion", "Parte de abajo"))

    def __init__(self, view):
        super().__init__(view)
        self.v, self.got = view, None
        self.setWindowTitle("La tengo comprada")
        self.setMinimumWidth(400)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(10)
        h = QLabel("Mide la piedra de verdad")
        h.setObjectName("h1")
        lay.addWidget(h)
        lay.addWidget(VK.note("Con un calibre, en milímetros. Si viene con certificado, copia de ahí. Dos piedras del mismo ancho pueden ser más altas o más bajas."))
        s, form = ST.clean(view.group()["stone"]), QFormLayout()
        self.rows = [x for x in self.ROWS if x[0] != "l" or s["cut"] != "brilliant"]
        self.edits = {}
        for k, t in self.rows:
            e = self.edits[k] = QLineEdit(U.short(s[k] if k in ("w", "l") else s[k] * s["w"]) + " mm")
            e.setAccessibleName(t)
            form.addRow(t, e)
        lay.addLayout(form)
        self.bad = VK.note("", "warn")
        self.bad.hide()
        lay.addWidget(self.bad)
        b = U.act("Usar estas medidas", self.accept, "primary")
        lay.addWidget(U.row(None, U.act("Cancelar", self.reject), b))

    def accept(self) -> None:
        try:
            got = {k: U.read(self.edits[k].text()) for k, _t in self.rows}
            w, up, down = got["w"], got["crown"], got["pavilion"]
        except ValueError:
            return self._say("Escribe todas las medidas con números.")
        if not LO <= w <= HI:
            return self._say(f"El ancho va de {LO:g} a {HI:g} mm.")
        try:
            self.got = ST.clean({**self.v.group()["stone"], "w": w, "l": got.get("l"), "crown": up / w, "pavilion": down / w})
        except ValueError:
            if got.get("l", w) < w:
                return self._say("El largo es el lado mayor de la piedra: ¿los has escrito al revés?")
            return self._say("Esas alturas no son de una piedra de ese ancho. Mira si has medido la parte de arriba y la de abajo por separado.")
        super().accept()

    def _say(self, text: str) -> None:
        self.bad.setText(text)
        self.bad.show()


class StonesPage(QWidget):
    def __init__(self, view):
        super().__init__()
        self.v, c = view, view.color
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        body, v = column(margins=(14, 8, 14, 10), spacing=8)
        h = QLabel("La piedra")
        h.setObjectName("h1")
        self.many = U.plain("")
        self.b_own = U.act("La tengo comprada", self.own, tip="Escribe las medidas de tu piedra: mandan sobre las de tabla")
        v.addWidget(U.row(h, self.many, None, self.b_own))
        self.which = QHBoxLayout()
        self.which.setSpacing(6)
        v.addLayout(self.which)
        both, v2 = QHBoxLayout(), v                            # a la izquierda la joya, con su piedra puesta; a la derecha, lo que se elige
        both.setSpacing(16)
        v2.addLayout(both, 1)
        self.hold = S.Bleed()
        both.addWidget(self.hold, 4)
        right, v = column(spacing=8)
        both.addWidget(right, 6)
        v.addWidget(U.title("Forma"))
        self.shapes = U.Picks(c, [(k, t, "forma_" + k, "" if k in ("brilliant", "oval") else "aún sin engaste") for k, t in SHAPES], 5, height=136, spacing=10)
        self.shapes.picked.connect(self._shape)
        v.addWidget(self.shapes)
        v.addWidget(U.title("Cuál es"))
        self.gems = U.Picks(c, [(g["id"], g["name"], "gema_" + g["id"]) for g in ST.gems()], 5, height=104, spacing=8)
        self.gems.picked.connect(lambda k: self.edit(lambda g: g["stone"].update(gem=k), "Cambiar la piedra"))
        v.addWidget(self.gems)
        v.addStretch(1)
        lay.addWidget(body, 1)
        self.facts = U.Facts([("gem", "Piedra"), ("size", "Medida"), ("ct", "Quilates")])
        self.facts.card()
        low = QHBoxLayout()
        low.setContentsMargins(14, 0, 14, 4)
        low.addWidget(self.facts)
        lay.addLayout(low)
        self.side, s = column(spacing=6)
        s.addWidget(U.title("De lado"))
        self.pic = SideView(c)
        s.addWidget(self.pic)
        self.wide = U.Dial(c, "Ancho", LO, HI, 0.1)
        self.wide.moved.connect(self._live)
        self.wide.done.connect(lambda x: self.edit(lambda g: g["stone"].update(ST.resized(g["stone"], x)), "Medida de la piedra", "stone" + view.gid))
        s.addWidget(self.wide)
        self.up, self.down = U.line("Parte de arriba"), U.line("Parte de abajo")
        s.addWidget(self.up)
        s.addWidget(self.down)
        self.say = Side()
        s.addWidget(self.say)

    def take(self) -> None:
        self.hold.put(self.v.stage)

    def resizeEvent(self, e) -> None:
        """Las piedras, tan grandes como quepan."""
        super().resizeEvent(e)
        h = (self.height() - 250) // 4
        self.gems.set_height(min(200, max(76, h)))
        self.shapes.set_height(min(210, max(101, h + 10)))

    def edit(self, fn, label: str, key: str | None = None) -> None:
        gid = self.v.gid
        self.v.edit(lambda r: fn(G.group(r, gid) if gid else r), label, key)

    def _shape(self, k: str) -> None:
        """Otra forma, con el mismo ancho. Una oval lleva 4 o 6 garras."""
        def put(g):
            g["stone"] = {**{q: g["stone"][q] for q in ("gem", "w")}, "cut": k}
            if g["setting"].get("count", 0) > 6:
                g["setting"]["count"] = 6
        self.v.doc["stone_own"] = self.v.doc["stone_own"] and bool(self.v.gid)
        self.edit(put, "Cambiar la forma de la piedra")

    def _live(self, x: float) -> None:
        self._heights(ST.resized(self.v.group()["stone"], x))

    def _is_own(self) -> bool:
        """¿Lleva medidas escritas a mano?"""
        s = self.v.group()["stone"]
        return self.v.doc["stone_own"] if not self.v.gid else s != ST.clean({k: s[k] for k in ("cut", "gem", "w")})

    def _groups(self) -> None:
        VK.clear_layout(self.which)
        r = self.v.ring
        ids = [""] * bool(r["stone"]) + [g["id"] for g in r["groups"]]
        for gid in ids if len(ids) > 1 else ():
            b = UI.chip(about(r, gid)[0])
            b.setChecked(gid == self.v.gid)
            b.clicked.connect(lambda _=False, k=gid: self.v.pick_group(k))
            self.which.addWidget(b)
        for items in HD.lines(r).values():                     # las de FORMS: aquí solo se les cambia la piedra
            b = VK.button(HD.called(items) + " ▾", "ghost")
            b.setToolTip("Puestas en FORMS. Aquí puedes elegir otra piedra; su tamaño y su sitio se cambian allí")
            m = QMenu(b)
            for g in ST.gems():
                m.addAction(g["name"], lambda of=items[0]["of"], k=g["id"]: self.v.edit(lambda r: HD.paint_gems(r, of, k), "Otra piedra"))
            b.setMenu(m)
            self.which.addWidget(b)
        self.which.addStretch(1)

    def _heights(self, stone: dict) -> None:
        s = ST.clean(stone)
        self.pic.set(s)
        self.up.value.setText(f"{U.num(s['crown'] * s['w'])} mm")
        self.down.value.setText(f"{U.num(s['pavilion'] * s['w'])} mm")

    def own(self) -> None:
        d = OwnStone(self.v)
        if self.v.run_dialog(d) and d.got:
            self.v.doc["stone_own"] = self.v.doc["stone_own"] or not self.v.gid
            self.edit(lambda g: g.update(stone=d.got), "Medidas de la piedra comprada")

    def forget(self) -> None:
        self.v.doc["stone_own"] = self.v.doc["stone_own"] and bool(self.v.gid)
        self.edit(lambda g: g.update(stone={k: g["stone"][k] for k in ("cut", "gem", "w")}), "Volver a las medidas de tabla")

    def refresh(self) -> None:
        g, n = self.v.group(), G.total(self.v.ring)
        s = g["stone"]
        self._groups()
        self.b_own.setEnabled(s is not None)
        self.many.setText(f"{n} piedra{'s' if n > 1 else ''}" if s else "Esta joya no lleva piedra")
        for w in (self.shapes, self.gems, self.wide, self.pic, self.up, self.down, self.facts):
            w.setVisible(s is not None)
        if s is None:
            self.say.fill(VK.note("Para ponerle una, elige una base con piedra en Diseño, o engástalas en FORMS." if PC.ours(self.v.ring) else "Para ponerle una, elige unas garras o un chatón en Diseño.", "empty"))
            return
        self.shapes.set(s["cut"])
        for k, b in self.shapes.by.items():
            b.setEnabled(k == "brilliant" or k == "oval" and not self.v.gid and self.v.ring.get("base") not in ("drop", "long"))
        self.gems.set(s["gem"])
        self.wide.set(s["w"])
        self._heights(s)
        own, ct, g = self._is_own(), ST.carats(s), ST.gem(s["gem"])
        self.facts.set("gem", g["name"], ST.CUTS[s["cut"]]["name"].lower())
        self.facts.set("size", ST.size_text(s), "de la tuya" if own else "")
        self.facts.set("ct", U.num(sum(ct) / 2) if ct else "—", "calculados, no certificados" if ct else "no sabemos cuánto pesa esta piedra")
        near = next((i for i in self.v.issues() if i.code in tuple(c + ("@" + self.v.gid if self.v.gid else "") for c in ("culet", "air")) and i.level != C.MISSING), None)
        out, ours = [], PC.ours(self.v.ring)
        skin = "a la piel" if ours else "al dedo"
        if near is None:
            out.append(U.Notice("ok", "Cabe en su sitio" if ours else "Cabe en el anillo", f"La punta no llega {skin}."))
        else:
            out.append(U.Notice("bad" if near.level == C.STOP else "warn", f"La punta llega {skin}" if near.code.startswith("culet") else "La punta queda cerca " + ("de la piel" if ours else "del dedo"),
                                "Pon una piedra más baja o súbela.", [("Ver en Revisar", lambda: self.v.frame.go("check"))]))
        if own:
            out.append(U.Notice("info", "Son las medidas de tu piedra", "Mandan sobre las de tabla.", [("Quitar mis medidas", self.forget)]))
        else:
            out.append(U.Notice("info", "¿Ya la tienes?", "Escribe sus medidas de verdad: mandan sobre las mías."))
        if g["ri"] is None:
            out.append(VK.note(f"{g['name']}: vista como diamante. Aún no tenemos un dato fiable de cómo dobla la luz."))
        out.append(VK.note("Para añadir o quitar piedras: Diseño › Gemas.", "faint"))
        self.say.fill(*out)
