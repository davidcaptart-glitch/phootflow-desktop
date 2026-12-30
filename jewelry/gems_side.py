"""Joyería › Diseño › Gemas (Qt, lámina Joyeria4, pantalla 15): la lista de grupos y, del elegido, cuál es, cómo va, cuánto mide y si cabe.

Lo que no cabe no se cambia solo: se dice, con la medida que sí cabe y la de separarlas (`fixes.options`).
"""
from __future__ import annotations

import copy

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractButton, QCheckBox, QMenu, QSizePolicy, QVBoxLayout, QWidget

import theme as T
import workspaces.view_kit as VK
from textos import coma

from . import checks as C
from . import fixes as F
from . import gems as G
from . import pieces as PC
from . import rings as R
from . import stones as ST
from . import ui_kit as U

SETS = [("prongs4", "4 garras", "engaste_prongs4"), ("prongs6", "6 garras", "engaste_prongs6"), ("bezel", "Chatón", "engaste_bezel")]
GEMS = ("diamond", "sapphire", "ruby", "emerald")
SIZES = {"": (2.0, 12.0), "sides": (1.0, 8.0), "row": (0.8, 4.0), "halo": (0.8, 3.0)}


def about(ring: dict, gid: str) -> tuple[str, str]:
    """(nombre con cuántas son, medida y cómo van) de un grupo; "" = la central."""
    g = G.group(ring, gid) if gid else ring
    s, st = g["stone"], g.get("setting")
    size = ST.size_text(s)
    if gid and g["kind"] == "halo":
        return f"{G.label(ring, gid)} · {g['count']}", f"{size} · con granos"
    if not gid or g["kind"] == "sides":
        how = f"{st['count']} garras" if st["type"] == "prongs" else "chatón"
        return G.label(ring, gid) + (f" · {G.many(ring, g)}" if gid else "") + one_side(g), f"{size} · {how}"
    return f"{G.label(ring, gid)} · {g['count']}" + ("" if G.middle(ring, g) else " por lado" if g["side"] == "both" else "") + one_side(g), f"{size} · con granos"


def one_side(g: dict) -> str:
    return {"right": " a un lado", "left": " al otro lado"}.get(g.get("side"), "")


class Card(QAbstractButton):
    """Un grupo de la lista: su dibujo, su nombre y su medida."""

    def __init__(self, color: str, gem: str, name: str, sub: str, on: bool, bad: bool):
        super().__init__()
        self.color, self.pic, self.sub, self.bad = color, "gema_" + gem, sub, bad
        self.setText(name)
        self.setAccessibleName(f"{name}. {sub}" + (". No cabe" if bad else ""))
        self.setCheckable(True)
        self.setChecked(on)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(46)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r, path = QRectF(self.rect()).adjusted(1, 1, -1, -1), QPainterPath()
        path.addRoundedRect(r, 9, 9)
        p.fillPath(path, QColor(T.SURFACE_2))
        pix = U.art(self.pic)
        if not pix.isNull():
            s = pix.deviceIndependentSize()
            k = min(42 / s.width(), 36 / s.height())
            p.drawPixmap(QRectF(28 - s.width() * k / 2, r.center().y() - s.height() * k / 2, s.width() * k, s.height() * k), pix, QRectF(pix.rect()))
        f, w = p.font(), int(r.width() - 62)
        for text, y, size, bold, col in ((self.text(), 5, 13, True, T.TEXT_STRONG), (self.sub, 23, 12, False, T.DANGER if self.bad else T.MUTED)):
            f.setPixelSize(size)
            f.setBold(bold)
            p.setFont(f)
            p.setPen(QColor(col))
            p.drawText(QRectF(56, y, w, 18), Qt.AlignLeft | Qt.AlignVCenter, p.fontMetrics().elidedText(text, Qt.ElideRight, w))
        hot = self.underMouse() or self.hasFocus()
        p.setPen(QPen(QColor(self.color if self.isChecked() else T.DANGER if self.bad else T.EDGE_HOVER if hot else T.LINE), 2 if self.isChecked() or self.hasFocus() else 1))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)


class GemCards(QWidget):
    """La lista de grupos. `picked(id)`; la central es ""."""
    picked = Signal(str)

    def __init__(self, color: str):
        super().__init__()
        self.color, self.by, self._now = color, {}, None
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(5)

    def fill(self, ring: dict, now: str, bad: set) -> None:
        rows = [("", ring["stone"]["gem"])] if ring["stone"] else []
        rows = [(gid, gem, *about(ring, gid), gid == now, gid in bad) for gid, gem in rows + [(g["id"], g["stone"]["gem"]) for g in ring["groups"]]]
        if rows == self._now:
            return
        self._now = rows
        focus = next((k for k, b in self.by.items() if b.hasFocus()), None)
        VK.clear_layout(self.lay)
        self.by = {}
        for gid, *x in rows:
            b = self.by[gid] = Card(self.color, *x)
            b.clicked.connect(lambda _=False, k=gid: self.picked.emit(k))
            self.lay.addWidget(b)
        if focus in self.by:
            self.by[focus].setFocus()


class GemsSide(QWidget):
    def __init__(self, view):
        super().__init__()
        self.v, c = view, view.color
        s = QVBoxLayout(self)
        s.setContentsMargins(0, 0, 0, 0)
        s.setSpacing(5)
        self.head = U.title("Gemas")
        self.b_add = VK.button("+ Añadir")
        self.m_add = QMenu(self.b_add)
        self.m_add.aboutToShow.connect(self._add_menu)
        self.b_add.setMenu(self.m_add)
        s.addWidget(U.row(self.head, None, self.b_add))
        self.cards = GemCards(c)
        self.cards.picked.connect(view.pick_group)
        s.addWidget(self.cards)
        self.none = VK.note("Este anillo no lleva piedras. Añade una central, o una hilera sola para una media alianza.", "empty")
        s.addWidget(self.none)
        self.warn = QVBoxLayout()
        s.addLayout(self.warn)
        self.box = QWidget()
        b = QVBoxLayout(self.box)
        b.setContentsMargins(0, 0, 0, 0)
        b.setSpacing(5)
        self.name = U.title("")
        b.addWidget(self.name)
        self.b_gem, self.b_set = VK.button(""), VK.button("")
        for x, name, items, fn in ((self.b_gem, "Qué piedra es", [(g["id"], g["name"], "gema_" + g["id"]) for g in ST.gems()], self.set_gem),
                                   (self.b_set, "Cómo se sujeta", SETS, lambda k: view.set_setting(k, view.gid))):
            x.setAccessibleName(name)
            x.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            m = QMenu(x)
            for k, t, pic in items:
                m.addAction(QIcon(U.art(pic)), t, lambda k=k, fn=fn: fn(k))
            x.setMenu(m)
        b.addWidget(U.row(self.b_gem, self.b_set, spacing=6))
        self.size, self._range = None, None
        self.size_hold = QVBoxLayout()
        b.addLayout(self.size_hold)
        self.fits = VK.note("", "faint")
        b.addWidget(self.fits)
        self.long = U.Dial(c, "Largo", 2.0, 20.0, 0.1)
        self.long.moved.connect(lambda x: self.live(lambda g: g["stone"].update(l=max(x, g["stone"]["w"]))))
        self.long.done.connect(lambda x: self.edit(lambda g: g["stone"].update(l=max(x, g["stone"]["w"])), "Largo de la piedra", "l"))
        self.across = QCheckBox("Atravesada en el aro")
        self.across.setToolTip("Sin marcar, el largo de la piedra va a lo largo del dedo")
        self.across.clicked.connect(lambda on: self.edit(lambda g: g["setting"].update(across=on), "Girar la piedra", "across"))
        b.addWidget(self.long)
        b.addWidget(self.across)
        self.count = U.Dial(c, "Cuántas", 1, 24, 1, "", 0)
        self.count.done.connect(lambda x: self.edit(lambda g: g.update(count=round(x)), "Cuántas gemas", "count"))
        self.count.moved.connect(lambda x: self.live(lambda g: g.update(count=round(x))))
        self.gap = U.Dial(c, "Hueco entre gemas", 0.0, 1.0, 0.01, n=2)
        self.gap.done.connect(lambda x: self.edit(lambda g: g.update(gap=x), "Hueco entre gemas", "gap"))
        self.gap.moved.connect(lambda x: self.live(lambda g: g.update(gap=x)))
        self.far = U.Dial(c, "Separación", 0.0, 6.0, 0.05, n=2)
        self.far.moved.connect(self._apart)
        self.far.done.connect(lambda x: self._apart(x, True))
        self.same = QCheckBox("Iguales a los dos lados")
        self.same.clicked.connect(self._same)
        for w in (self.count, self.gap, self.far, self.same):
            b.addWidget(w)
        self.b_copy, self.b_off = U.act("Duplicar", self.duplicate, tip="Otro grupo igual, puesto a continuación"), U.act("Quitar", self.remove)
        b.addWidget(U.row(self.b_copy, self.b_off))
        s.addWidget(self.box)

    # --- cambios
    def edit(self, fn, label: str, key: str) -> None:
        gid = self.v.gid
        self.v.edit(lambda r: fn(G.group(r, gid) if gid else r), label, key + gid)

    def live(self, fn) -> None:
        gid = self.v.gid
        self.v.try_edit(lambda r: fn(G.group(r, gid) if gid else r))

    def _halo(self) -> bool:
        return bool(self.v.gid) and G.group(self.v.ring, self.v.gid)["kind"] == "halo"

    def _apart(self, x: float, done: bool = False) -> None:
        if self._halo():
            (self.edit(lambda g: g.update(far=x), "Separar el halo", "far") if done else self.live(lambda g: g.update(far=x)))
        elif done:
            self.v.replace(G.spaced(self.v.ring, self.v.gid, x), "Separar las gemas", "far")
        else:
            self.v.draw(R.clean(G.spaced(self.v.ring, self.v.gid, x)))

    def _add_menu(self) -> None:
        self.m_add.clear()
        r = self.v.ring
        if PC.ours(r):
            a = self.m_add.addAction("Hilera por delante", lambda: self.add("row"))
            a.setEnabled(r["base"] in PC.RIGID and not r["groups"])
            self.m_add.addAction("Donde quieras, en FORMS…", lambda: self.v.to_forms("jstone"))
            return
        a = self.m_add.addAction("Piedra central", lambda: self.add(""))
        a.setEnabled(not r["stone"])
        a = self.m_add.addAction("Laterales, una a cada lado", lambda: self.add("sides"))
        a.setEnabled(r["stone"] is not None)
        a.setToolTip("" if r["stone"] else "Van a los lados de una central: ponla antes")
        self.m_add.addAction("Hilera por el aro", lambda: self.add("row"))
        a = self.m_add.addAction("Halo alrededor de la central", lambda: self.add("halo"))
        a.setEnabled(r["stone"] is not None and all(g["kind"] != "halo" for g in r["groups"]))
        a.setToolTip("" if a.isEnabled() else "Va alrededor de una piedra central: ponla antes" if not r["stone"] else "Ya lleva uno")
        self.m_add.addAction("Donde quieras, en FORMS…", lambda: self.v.to_forms("jstone"))

    def add(self, kind: str) -> None:
        if not kind:
            self.v.set_setting("prongs6")
            self.v.pick_group("")
            return
        r = copy.deepcopy(self.v.ring)
        g = G.new(r, kind) if not PC.ours(r) else {"id": "g1", "kind": "row"}
        r["groups"].append(g)
        self._put(r, "Añadir gemas", g["id"])

    def _put(self, ring: dict, label: str, gid: str) -> None:
        """Un cambio de la lista, y el grupo que queda elegido."""
        try:
            got = R.clean(ring)
        except ValueError as e:
            self.v.toast(str(e))
            return
        self.v.gid = gid
        self.v.replace(got, label)

    def duplicate(self) -> None:
        r = copy.deepcopy(self.v.ring)
        g = {**copy.deepcopy(G.group(r, self.v.gid)), "at": None}
        g["id"] = G.new(r, g["kind"])["id"]
        r["groups"].append(g)
        self._put(r, "Duplicar gemas", g["id"])

    def remove(self) -> None:
        gid, r = self.v.gid, self.v.ring
        if not gid:
            if any(g["kind"] in ("sides", "halo") for g in r["groups"]):
                self.v.toast("Las laterales y el halo van con la central: quítalos antes.")
                return
            self.v.set_setting("none")
            return
        self._put({**r, "groups": [g for g in r["groups"] if g["id"] != gid]}, "Quitar gemas", "")

    def _same(self, on: bool) -> None:
        self._put((G.join if on else G.split)(self.v.ring, self.v.gid), "Iguales a los dos lados" if on else "Cada lado por separado", self.v.gid)

    # --- poner al día
    def set_gem(self, k: str) -> None:
        self.edit(lambda g: g["stone"].update(gem=k), "Cambiar la piedra", "gem")

    def _size_dial(self, kind: str) -> None:
        if self._range == kind:
            return
        VK.clear_layout(self.size_hold)
        self._range = kind
        self.size = U.Dial(self.v.color, "Tamaño", *SIZES[kind], 0.1)
        self.size.moved.connect(lambda x: self.live(lambda g: g["stone"].update(ST.resized(g["stone"], x))))
        self.size.done.connect(lambda x: self.edit(lambda g: g["stone"].update(ST.resized(g["stone"], x)), "Tamaño de la piedra", "w"))
        self.size_hold.addWidget(self.size)

    def refresh(self) -> None:
        v, r = self.v, self.v.ring
        n, gid = G.total(r), v.gid
        stop = [i for i in v.issues() if i.level == C.STOP and C.base(i.code)[0] in ("touch", "rim") or i.level == C.STOP and i.code.startswith("culet@")]
        bad = {k for i in stop for k in C.base(i.code)[1].split("+")}
        self.head.setText(f"GEMAS · {n}")
        self.cards.fill(r, gid, bad)
        ours = PC.ours(r)
        mine = bool(r["stone"] or r["groups"])                 # las de FORMS se cambian allí
        self.none.setText("Este anillo no lleva piedras. Añade una central, o una hilera sola para una media alianza." if not ours else
                          "Esta base no lleva piedra. " + ("Añade una hilera por delante, o engástalas donde quieras en FORMS." if r["base"] in PC.RIGID else "Engástalas donde quieras en FORMS, o elige una base con piedra."))
        self.none.setVisible(not mine)
        self.box.setVisible(mine)
        VK.clear_layout(self.warn)
        if not mine:
            return
        hit = next((i for i in stop if gid in C.base(i.code)[1].split("+")), stop[0] if stop else None)
        if hit:
            out = F.options(r, hit, v.limits())
            self.warn.addWidget(U.Notice("bad", hit.text, "" if out else "Prueba con gemas más pequeñas o con menos.",
                                         [(t, lambda x=x: v.replace(x, "Que quepan las gemas")) for t, x in out]))
        g = G.group(r, gid) if gid else r
        kind = g["kind"] if gid else ""
        self.name.setText((G.label(r, gid) + one_side(g)).upper())
        self.b_gem.setText(ST.gem(g["stone"]["gem"])["name"])
        own = kind not in ("row", "halo")
        self.b_set.setVisible(own)
        oval = own and g["stone"]["cut"] == "oval"
        for x in (self.long, self.across):
            x.setVisible(oval)
        if oval:
            self.long.set(g["stone"]["l"])
            self.across.setChecked(g["setting"]["across"])
        if own:
            self.b_set.setText(f"{g['setting']['count']} garras" if g["setting"]["type"] == "prongs" else "Chatón")
        self._size_dial(kind)
        self.size.set(g["stone"]["w"])
        w = G.most(r, gid, SIZES[kind][1] + 0.1) if kind != "halo" and not ours else None
        self.fits.setVisible(not ours)
        self.b_off.setVisible(not ours or bool(gid))
        if kind == "halo":
            self.fits.setText("Se reparten solas: tantas como caben alrededor, con ese hueco como poco.")
        else:
            self.fits.setText(f"Caben hasta {coma(w):g} mm sin moverlas." if w and gid else f"Cabe hasta {coma(w):g} mm." if w else "Aquí no cabe ninguna: sepáralas de lo de al lado.")
        self.count.setVisible(kind == "row")
        self.gap.setVisible(kind in ("row", "halo"))
        if kind == "halo":
            self.gap.set(g["gap"])
        if kind == "row":
            self.count.set(g["count"])
            self.gap.set(g["gap"])
            self.count.lab.setText("Cuántas" if G.middle(r, g) or g["side"] != "both" else "Cuántas por lado")
        free = G.halo_far(r, g) if kind == "halo" else G.rooms(r).get(gid) if gid and not ours and not G.middle(r, g) else None
        self.far.setVisible(free is not None)
        if free is not None:
            self.far.set(max(free, 0.0))
            mates = [] if kind == "halo" else [x for x in r["groups"] if x["id"] != gid and x["at"] < g["at"] and set(G.SIDE[x["side"]]) & set(G.SIDE[g["side"]])]
            self.far.lab.setText("Separación de " + ({"sides": "las laterales", "row": "la otra hilera"}[max(mates, key=lambda x: x["at"])["kind"]] if mates else "la central"))
        self.same.setVisible(bool(gid) and not ours and kind != "halo" and not G.middle(r, g))
        self.same.setChecked(g.get("side") == "both")
        self.b_copy.setVisible(bool(gid) and not ours and kind != "halo")
