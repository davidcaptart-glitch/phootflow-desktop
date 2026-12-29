"""Revisar y arreglar una chapa en la ventana de FORMS (lámina «FormsChapaArreglar», D-277).

`FixDesk` acompaña a `forms_sheet_view.SheetDesk`: después de cada desplegado, revisa la pieza en el proceso del motor (`forms.sheet_fix`)
y enseña lo que hay en la pestaña «Por revisar», en la pieza y en el desplegado. Tres pasos: lo seguro de una vez (con antes y después),
lo que cambia cómo encaja de una en una, y qué ha cambiado, con un «Deshacer» por arreglo. Los arreglos son operaciones de la pieza:
el archivo traído no se toca. `MinsDialog` = las distancias mínimas, que se guardan por taller, material y espesor (`forms.shops`).
"""
from __future__ import annotations

import copy
import json
import math
import os

from PySide6.QtCore import QObject, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QProgressBar, QPushButton,
                               QScrollArea, QVBoxLayout, QWidget)

import brand_icons as BI
import settings_link as SL
import render_icons as RI
import shell_inside_old as OLD
import theme as T
from forms import doc as D
from forms import sheet as S
from forms import sheet_check as C
from forms import sheet_fix as F
from forms.engine import EngineError
from textos import claro

tr, num = SL.tr, S.num
ACCENT = BI.ACCENT["forms"]
COLOR = {"safe": T.OK, "ask": T.WARN, "no": T.DANGER}
MOST = 150                                                     # filas a la vista
CLOSE = {"relief": ("Cortes en las puntas del pliegue", "Al doblar, la chapa ya no tira de lo que tiene al lado."), "corner": ("Esquina separada", "Así las dos paredes se doblan sin tocarse."),
         "radius": ("Pliegue más suave", "Por fuera mide lo mismo."), "sharp": ("Pliegue redondeado", "Por fuera mide lo mismo.")}
SHORT = {"relief": "Cortes en las puntas", "corner": "Separar la esquina", "radius": "Radio de {} mm", "sharp": "Dar un radio de {} mm"}

QSS = f"""
QPushButton#fsTab {{ background: transparent; border: 0; border-radius: 6px; padding: 5px 12px; color: {T.MUTED}; font-weight: 600; }}
QPushButton#fsTab:checked {{ background: {T.SURFACE_4}; color: {RI.STRONG}; }}
QPushButton#fsLink {{ background: transparent; border: 0; color: {ACCENT}; font-weight: 700; padding: 3px 6px; }}
QPushButton#fsLink:hover, QPushButton#fsLink:focus {{ text-decoration: underline; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 14px; height: 14px; border: 1px solid {T.EDGE_HOVER}; background: {T.BG}; border-radius: 4px; }}
QRadioButton::indicator {{ border-radius: 8px; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QRadioButton::indicator:checked {{ background: {T.BG}; border: 4px solid {ACCENT}; width: 8px; height: 8px; }}
QLabel#fsStrong {{ color: {RI.STRONG}; font-weight: 700; font-size: 12.5px; }}
QFrame#fsRow {{ background: transparent; border: 0; border-left: 3px solid transparent; }}
QFrame#fsRow[on="true"] {{ background: {RI.veil(T.WARN, 30)}; border-left: 3px solid {T.WARN}; }}
QFrame#fsSafe {{ background: {RI.veil(T.OK, 22)}; border: 1px solid {RI.veil(T.OK, 110)}; border-radius: 9px; }}
QFrame#fsAsk {{ background: {RI.veil(T.WARN, 20)}; border: 1px solid {RI.veil(T.WARN, 110)}; border-radius: 9px; }}
QFrame#fsOpt {{ background: {T.SURFACE_2}; border: 1px solid {T.EDGE}; border-radius: 9px; }}
QFrame#fsOpt[on="true"] {{ background: {RI.veil(ACCENT, 26)}; border: 1px solid {ACCENT}; }}
QWidget#fsRows, QScrollArea#fsScroll {{ background: transparent; border: 0; }}
"""


def badge(p, q, text: str, color, on: bool = False, done: bool = False) -> None:
    """El número de una cosa por revisar, o su «hecho»."""
    f = p.font()
    f.setBold(True)
    p.setFont(f)
    c = QColor(color)
    if on:
        ring = QColor(color)
        ring.setAlpha(130)
        p.setPen(QPen(ring, 3))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(q, 16, 16)
    p.setPen(QPen(c if done else QColor(T.CHROME), 1.6))
    p.setBrush(QColor(T.CHROME) if done else c)
    p.drawEllipse(q, 10.5, 10.5)
    p.setPen(c if done else QColor(T.CHROME))
    p.drawText(QRectF(q.x() - 14, q.y() - 11, 28, 22), Qt.AlignCenter, "✓" if done else text)


class Badge(QWidget):
    def __init__(self, text: str, color, done: bool = False):
        super().__init__()
        self.t, self.c, self.done = text, color, done
        self.setFixedSize(26, 26)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        badge(p, QPointF(13, 13), self.t, self.c, done=self.done)


class Bend(QWidget):
    """El canto de un pliegue, con su radio."""

    def __init__(self, r: float, t: float, angle: float):
        super().__init__()
        self.r, self.t, self.g = r, t, angle
        self.setMinimumSize(60, 60)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(T.BG))
        leg = 7 * self.t
        pts = []
        for e in C._bend_loop(self.g, self.r, self.t, leg)[0]:
            if e["kind"] == "line":
                pts.append(e["a"])
                continue
            a, b = (math.atan2(e[k][1] - e["c"][1], e[k][0] - e["c"][0]) for k in "ab")
            b += 2 * math.pi if b < a else 0
            run = [[e["c"][0] + e["r"] * math.cos(a + (b - a) * i / 24), e["c"][1] + e["r"] * math.sin(a + (b - a) * i / 24)] for i in range(25)]
            pts += run if e["fwd"] else run[::-1]
        x0, x1 = min(q[0] for q in pts), max(q[0] for q in pts)
        y0, y1 = min(q[1] for q in pts), max(q[1] for q in pts)
        k = min((self.width() - 14) / (x1 - x0), (self.height() - 14) / (y1 - y0))
        p.setPen(QPen(QColor(RI.STRONG), 1.2))
        p.setBrush(QColor(T.SURFACE_4).lighter(210))
        p.drawPolygon(QPolygonF([QPointF(self.width() / 2 + (q[0] - (x0 + x1) / 2) * k, self.height() / 2 - (q[1] - (y0 + y1) / 2) * k) for q in pts]))


def _n(n: int, one: str, many: str) -> str:
    return f"{n} {tr(one if n == 1 else many)}"


def _wipe(lay) -> None:
    while lay.count():
        it = lay.takeAt(0)
        if it.widget():
            it.widget().hide()
            it.widget().deleteLater()
        elif it.layout():
            _wipe(it.layout())


class FixDesk(QObject):
    """«Por revisar» de una `SheetDesk`."""

    def __init__(self, desk):
        super().__init__(desk)
        from forms_sheet_view import Flat
        self.d, self.v = desk, desk.v
        self.r: dict | None = None                           # la última revisión
        self.orig: dict | None = None                        # la pieza sin los arreglos: {sheet, u, box}
        self.error = ""
        self.tab, self.auto = "bends", True                  # auto = el usuario no ha elegido pestaña en esta pieza
        self.mode, self.sel = "", None                       # «», «safe», «ask» o «compare»; la clave de lo elegido
        self.skip: list = []
        self.after: dict | None = None                       # lo que saldría con lo seguro
        self.option, self.now, self.decided = "", None, 0
        self._gave = self._asked = None
        self._shops = None
        self.names: list = []                                # [(clave, número)]
        self.before = Flat()
        self.before.hide()
        self.rows = QWidget()
        self.rows.setObjectName("fsRows")
        self.lay = QVBoxLayout(self.rows)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(0)
        self.area = QScrollArea()
        self.area.setObjectName("fsScroll")
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.area.setWidget(self.rows)
        self.area.setStyleSheet(QSS)
        self.area.hide()
        self.tabs = {}
        for k in ("bends", "review"):
            b = QPushButton()
            b.setObjectName("fsTab")
            b.setStyleSheet(QSS)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=0, k=k: self.show_tab(k))
            self.tabs[k] = b

    # ------------------------------------------------------------------ talleres
    @property
    def shops(self):
        if self._shops is None:
            from forms.shops import Shops
            self._shops = Shops(self.v.cfg)
        return self._shops

    def used(self, t: float) -> dict:
        """Con qué se revisa: lo escrito en esta pieza o lo guardado para el último taller y material. {mins, rule, shop, material, own}."""
        c = self.d.conf
        if c.get("mins"):
            return {"mins": c["mins"], "rule": {}, "shop": c.get("shop", ""), "material": c.get("material", ""), "own": True}
        try:
            sid, mat = (c["shop"], c["material"]) if c.get("shop") else self.shops.last()
            got = self.shops.look(sid, mat, t) if sid else None
        except OSError:
            sid, mat, got = "", "", None
        return {"mins": got["mins"] if got else {}, "rule": got["rule"] if got else {}, "shop": sid, "material": mat, "own": False}

    # ------------------------------------------------------------------ revisar
    def clear(self) -> None:
        self.r = self.orig = self.after = self.sel = self.now = self._gave = self._asked = None
        self.error, self.mode, self.tab, self.auto, self.skip, self.decided = "", "", "bends", True, [], 0
        self.names = []

    @property
    def items(self) -> list[dict]:
        return self.r["items"] if self.r else []

    def kept(self, x: dict) -> bool:
        return any(F.same(F.key(x), (k[0], k[1])) for k in self.d.conf.get("kept", ()) if isinstance(k, (list, tuple)) and len(k) == 2)

    def todo(self, *groups) -> list[dict]:
        return [x for x in self.items if x["group"] in (groups or ("safe", "ask", "no")) and not self.kept(x)]

    def done(self) -> list[dict]:
        return F.done(self.v.part)

    def _plan(self):
        common, files = copy.deepcopy(self.v.s.doc["params"]), self.v.s.files
        return lambda part: D.plan(part, common=common, files=files)

    def _body(self) -> str:
        return self.d.body if len(D.alive(self.v.part)) > 1 else ""

    def look(self) -> None:
        """Revisa otra vez si la pieza o las distancias son otras."""
        d = self.d
        t = d.sheet["t"] if d.sheet else None
        mins = self.used(t)["mins"] if t else {}
        want = (d._solid(), json.dumps(mins, sort_keys=True))
        if want in (self._gave, self._asked) or self.v.busy or not D.alive(self.v.part):
            return
        part, plan, eng, cancel, body = copy.deepcopy(self.v.part), self._plan(), self.v.engine, self.v.cancel, self._body()
        fixed = any(f["type"] == "fix" and not f.get("off") for f in part["features"])

        def work():
            r, orig = F.review(eng, plan(part), mins, body, cancel=cancel), None
            if fixed:
                raw = {**part, "features": [f for f in part["features"] if f["type"] != "fix"]}
                try:
                    orig = {"sheet": S.read(eng, plan(raw), body, cancel=cancel)}
                    orig["u"] = S.unfold_in(eng, orig["sheet"], d.rule(orig["sheet"]["t"]), {}, S.inside(orig["sheet"]), cancel=cancel)
                except ValueError:                             # la de antes ni se abría: se dice, y se compara lo que haya
                    orig = orig and {**orig, "u": None}
            return r, orig

        def end(got, err):
            self._asked = None
            if isinstance(err, EngineError) and err.code == "cancelled":
                self.error = tr("Has cancelado la revisión")
            elif err is not None:
                self.r, self.error = None, claro(err)
            else:
                (self.r, self.orig), self.error = got, ""
                self._number()
            self._gave = want
            if self.auto and self.tab == "bends" and (self.todo("safe", "ask") or self.done() or self.r and not (self.r["unfold"] and self.r["unfold"]["ok"])):
                self.tab = "review"
            if self.mode == "ask":
                self._next()
            elif self.mode == "safe":
                self.mode = ""
            if d.on:
                d.fill()
                d.look()
        self._asked = want
        if not self.v.work(work, end, "Revisando…"):
            self._asked = None

    def _number(self) -> None:
        """Cada cosa conserva su número de una revisión a otra."""
        old, top = self.names, max((n for _k, n in self.names), default=0)
        self.names = []
        for x in self.items:
            n = next((n for k, n in old if F.same(F.key(x), k) and n not in {m for _k, m in self.names}), 0)
            top = top if n else top + 1
            x["n"] = n or top
            self.names.append((F.key(x), x["n"]))
        self.names += [(k, n) for k, n in old if n not in {m for _k, m in self.names}]      # si se deshace, vuelve con el suyo

    def again(self) -> None:
        self._gave = None
        self.look()
        self.d.fill()

    # ------------------------------------------------------------------ elegir
    def show_tab(self, k: str) -> None:
        self.tab, self.auto = k, False
        if self.mode:
            self.mode, self.after = "", None
        self.d.fill()

    def pick(self, x: dict | None) -> None:
        """Una cosa de la lista: si hay que decidir, su tarjeta; si no, se señala y se dice por qué."""
        self.sel = F.key(x) if x else None
        if x and x["group"] == "ask":
            return self.ask(x)
        self.d.fill()

    def chosen(self) -> dict | None:
        return next((x for x in self.items if self.sel and F.key(x) == self.sel), None)

    def pick_n(self, n: int) -> None:
        self.pick(next((x for x in self.items if x["n"] == n), None))

    # ------------------------------------------------------------------ lo seguro
    def safe(self) -> None:
        self.mode, self.skip, self.after = "safe", [], None
        self._try()

    def tick(self, x: dict, on: bool) -> None:
        k = F.key(x)
        self.skip = [s for s in self.skip if s != k] + ([] if on else [k])
        self.after = None
        self._try()

    def _try(self) -> None:
        """Lo que saldría, sin tocar la pieza."""
        doc, skip = self.v.s.doc, list(self.skip)
        part, plan, eng, cancel, body, d = copy.deepcopy(self.v.part), self._plan(), self.v.engine, self.v.cancel, self._body(), self.d
        mins, rule = self.used(self.r["sheet"]["t"])["mins"], d.rule(self.r["sheet"]["t"])
        self.d.fill()

        def work():
            ids, last = F.safe(eng, part, plan, mins, body, skip, cancel=cancel)
            side = S.inside(last["sheet"])
            try:
                u = S.unfold_in(eng, last["sheet"], rule, {}, 1 - side if d.conf["out"] else side, cancel=cancel)
            except ValueError:
                u = None
            return {"ids": ids, "part": part, "doc": doc, "skip": skip, "sheet": last["sheet"], "u": u}

        def end(got, err):
            if self.mode != "safe":
                return
            if self.v.s.doc is not doc:
                self.mode = ""
            elif self.skip != skip:
                return self._try()
            elif err is not None:
                self.mode = ""
                self.d.ui.say(tr("Has cancelado el cálculo") if isinstance(err, EngineError) and err.code == "cancelled" else claro(err))
            else:
                self.after = got
            self.d.fill()
        self.v.work(work, end, "Calculando…")

    def do_safe(self) -> bool:
        a = self.after
        if self.mode != "safe" or not a or not a["ids"] or a["doc"] is not self.v.s.doc or self.v.busy:
            return False
        self.mode, self.after, self.decided = "ask" if self.todo("ask") else "", None, 0
        self.now = None

        def go(p):
            p["features"], p["next"] = a["part"]["features"], a["part"]["next"]
        n = len(a["ids"])
        return self.v.change(tr("Arreglar una cosa de la chapa") if n == 1 else f"{tr('Arreglar')} {n} {tr('cosas de la chapa')}", go)

    def leave(self) -> None:
        self.mode, self.after, self.now, self.sel = "", None, None, None
        self.d.fill()

    # ------------------------------------------------------------------ lo que decide el usuario
    def ask(self, x: dict | None = None) -> None:
        todo = self.todo("ask")
        x = x or (todo[0] if todo else None)
        if x is None:
            return self.leave()
        if self.mode != "ask":
            self.decided = 0
        self.mode, self.now, self.tab, self.sel = "ask", x, "review", F.key(x)
        self.option = "keep" if self.kept(x) else x["options"][0]["id"]
        self.d.fill()

    def _next(self) -> None:
        todo = self.todo("ask")
        if todo:
            self.now, self.sel, self.option = todo[0], F.key(todo[0]), todo[0]["options"][0]["id"]
        else:
            self.mode, self.now, self.sel = "", None, None

    def choose(self, oid: str) -> None:
        self.option = oid
        self.d.fill()

    def confirm(self) -> bool:
        x, oid = self.now, self.option
        if self.mode != "ask" or x is None or self.v.busy:
            return False
        o = next(o for o in x["options"] if o["id"] == oid)
        self.decided += 1
        k = F.key(x)
        others = [q for q in self.d.conf.get("kept", ()) if not F.same((q[0], q[1]), k)]
        if o["fix"] is None:
            self.d._keep(x["title"].split(":")[0] + ": " + tr("dejar como está"), lambda c: {**c, "kept": [*others, list(k)]})
            self._next()
            self.d.fill()
            return True

        def go(p):
            F.apply(p, x, oid, self._body())
        return self.v.change(f"{x['what']}: {o['text'][0].lower()}{o['text'][1:]}", go)

    # ------------------------------------------------------------------ el resultado
    def undo_one(self, fid: str = "") -> None:
        """Quita un arreglo, o todos. Si otro se apoya en él, no se quita y se dice."""
        if self.v.busy:
            return
        name = next((x["what"] for x in self.done() if x["id"] == fid), "")

        def go(p):
            p["features"] = [f for f in p["features"] if not (f["type"] == "fix" and fid in ("", f["id"]))]

        def then():
            bad = {f["feature"] for f in self.v.s.failed}
            lean = next((x["what"] for x in self.done() if x["id"] in bad), "")
            if fid and lean:
                self.v.undo()
                self.d.ui.say(f"«{lean}» {tr('se apoya en este arreglo: deshaz antes ese')}")
        self.v.change(f"{tr('Deshacer')}: {name[0].lower()}{name[1:]}" if name else tr("Deshacer los arreglos de la chapa"), go, then=then)

    def compare(self, on: bool = True) -> None:
        self.mode = "compare" if on else ""
        self.d.fill()

    def warn_out(self) -> bool:
        """Antes de sacar una chapa con cosas sin arreglar. True = seguir."""
        if self._asked is not None:
            self.d.ui.say("Espera un momento: aún se está revisando")
            return False
        n = len([x for x in self.items if x["code"] != "curved"])
        return not n or self.v._ask(_n(n, "cosa sigue sin arreglar en esta chapa.", "cosas siguen sin arreglar en esta chapa.") + "\n\n" + "\n".join("· " + tr(x["title"]) for x in self.items[:6]) +
                                    "\n\n" + tr("¿Sacarla igualmente?"))

    # ------------------------------------------------------------------ enseñar
    def at2(self, x3, r: dict | None = None):
        u, sh = (r["u"], r["sheet"]) if r else (self.d.u, self.d.sheet)
        return C.flat(sh, u, x3) if u and sh else None

    def fill(self) -> None:
        """La mesa: qué va a la izquierda, qué debajo y las marcas. El panel lo pide `SheetDesk` con `panel`."""
        d, rev = self.d, self.tab == "review"
        n = len(self.todo())
        self.tabs["bends"].setText(f"{tr('Lista de pliegues')} · {len(d.u['bends']) if d.u else 0}")
        self.tabs["review"].setText(tr("Por revisar") + (" · …" if self.r is None and not self.error else f" · {n}"))
        for k, b in self.tabs.items():
            b.setChecked(k == self.tab)
        both = self.mode in ("safe", "compare") and rev
        d.table.setVisible(not rev)
        self.area.setVisible(rev)
        d.list.setFixedHeight(290 if self.mode in ("safe", "ask") and rev else 260 if rev else 230)
        self.before.setVisible(both)
        self.v.v.setVisible(not both)
        busy = rev and self.mode in ("safe", "ask")            # con una decisión a medias no se saca: sus botones van en ese sitio
        for w in d.out:
            w.setVisible(not busy)
        d.ui.r_title.setText(tr({"safe": "Arreglar lo seguro", "ask": "Lo decides tú"}.get(self.mode, "Resultado" if self.done() else "Revisar la chapa") if rev else "Desplegado"))
        d.t3d.setText(tr("Antes" if both else "Pieza doblada"))
        d.tflat.setText(tr("Después" if both else "Desplegado"))
        if rev:
            d.list_hint.setText(f"<span style='color:{T.OK}'>●</span> {tr('Se arregla sin cambiar cómo encaja')}&nbsp;&nbsp;&nbsp;<span style='color:{T.WARN}'>●</span> {tr('Lo decides tú')}" if not self.mode else "")
        for f in (d.flat, self.before):
            f.marks, f.draw, f.focus, f.numbers = [], None, None, not rev
        marks3 = []
        if rev and both:
            old = self.orig if self.mode == "compare" else {"u": d.u, "sheet": d.sheet}
            new = {"u": d.u, "sheet": d.sheet} if self.mode == "compare" else self.after
            self.before.show_unfold(old and old["u"])
            d.flat.show_unfold(new and new["u"])
            d.from_lbl.setText(self._size(old and old["u"]))
            d.unit.setText(self._size(new and new["u"]))
            for x in self.todo("safe") if self.mode == "safe" else ():
                if F.key(x) in self.skip:
                    continue
                for f, r, ok in ((self.before, old, False), (d.flat, new, True)):
                    q = self.at2(x["at3"][0], r) if r and r["u"] else None
                    if q:
                        f.marks.append((x["n"], q, T.OK, False, ok))
        elif rev:
            for x in self.items:
                on = self.sel is not None and F.key(x) == self.sel
                for p3 in x["at3"] if on else x["at3"][:1]:
                    marks3.append((x["n"], p3, COLOR[x["group"]], on, False))
                    q = self.at2(p3)
                    if q:
                        d.flat.marks.append((x["n"], q, COLOR[x["group"]], on, False))
            for f in self.v.part["features"] if not self.mode else ():
                if f["type"] == "fix" and not f.get("off") and f.get("at3"):
                    c = T.OK if f["code"] in C.SAFE_ORDER else T.WARN
                    marks3.append((0, f["at3"][0], c, False, True))
                    q = self.at2(f["at3"][0])
                    if q:
                        d.flat.marks.append((0, q, c, False, True))
            if self.mode == "ask" and self.now:
                self._zoom()
        self.v.v.folds["marks"] = marks3
        self.v.v.update()
        for f in (d.flat, self.before):
            f.update()
        if rev:
            self._fill_rows()

    @staticmethod
    def _size(u) -> str:
        return " × ".join(num(v) for v in u["size"]) + " mm" if u else tr("Calculando…")

    def _zoom(self) -> None:
        """El sitio de la decisión, de cerca: cómo está ahora y cómo quedaría."""
        x, d = self.now, self.d
        o = next((o for o in x["options"] if o["id"] == self.option), x["options"][0])
        a = self.at2(o.get("at3") or x["at3"][0])
        if a is None:
            return
        b = self.at2(o["to3"]) if o.get("to3") else None
        grow = [q for q in (self.at2(p) for p in o.get("area3") or ()) if q]
        r = o.get("r") or x.get("r") or 0.0
        near = {"hole_bend": tr("del pliegue"), "hole_edge": tr("del borde"), "hole_hole": tr("de otro agujero")}.get(x["code"])
        say = {"facing": (tr("Ahora"), tr("Propuesta")), "flange": (f"{tr('Ahora')}, {num(x['now'])} mm", f"{tr('Propuesta')}, {num(x['want'])} mm"),
               "hole": (f"{tr('Ahora')}, {num(x['now'])} mm", f"{tr('Propuesta')}, {num(x['want'])} mm")}.get(
                   x["code"], (f"{tr('Ahora, a')} {num(max(0, x['now']))} mm {near}", f"{tr('Propuesta, a')} {num(x['want'])} mm"))
        d.flat.focus = (((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) if b else a, max(16.0, 10 * r, 8 * x["want"]))
        d.flat.marks = []
        d.unit.setText(tr("de cerca"))

        def draw(p, f) -> None:
            from forms_sheet_view import pill
            k = f._scale()

            def disc(q, rr, color, dash):
                c = QColor(color)
                c.setAlpha(60)
                p.setBrush(c)
                p.setPen(QPen(QColor(color), 2.2, Qt.DashLine if dash else Qt.SolidLine))
                p.drawEllipse(f.at(q), rr * k, rr * k)
            low = high = f.at(a)
            if r:
                disc(a, r, T.DANGER, True)
            else:
                p.setPen(QPen(QColor(T.WARN), 2.5))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(f.at(a), 14, 14)
            if len(grow) == 4:
                c = QColor(ACCENT)
                c.setAlpha(70)
                p.setBrush(c)
                p.setPen(QPen(QColor(ACCENT), 2))
                p.drawPolygon(QPolygonF([f.at(q) for q in grow]))
            if b:
                disc(b, r, ACCENT, False)
                high = f.at(b)
            elif x["code"] == "hole" and o["id"] == "grow":
                disc(a, x["want"] / 2, ACCENT, False)
            far = max(r * k, 14) + 26
            pill(p, QPointF(low.x(), min(low.y(), high.y()) - far), say[0], T.DANGER, f.width())
            if b or o["id"] == "grow":
                pill(p, QPointF(high.x(), max(low.y(), high.y()) + far), say[1], ACCENT, f.width())
        d.flat.draw = draw

    # --- debajo
    def _label(self, text: str, name: str = "fmBody", wrap: bool = False, color: str = "") -> QLabel:
        from forms_panels import label
        w = label(text, name, wrap)
        w.setMinimumWidth(1)
        if color:
            w.setStyleSheet(f"color: {color};")
        return w

    def _link(self, text: str, fn, tip: str = "") -> QPushButton:
        from forms_panels import button
        b = button(text, fn, tip, name="fsLink")
        b.setStyleSheet(QSS)
        return b

    def _row(self, mark, cells, link=None, on: bool = False, click=None) -> None:
        f = QFrame()
        f.setObjectName("fsRow")
        f.setProperty("on", on)
        f.setFixedHeight(34)
        h = QHBoxLayout(f)
        h.setContentsMargins(6, 0, 6, 0)
        h.setSpacing(10)
        h.addWidget(mark)
        for text, wide, color in cells:
            h.addWidget(self._label(text, "fsStrong" if color == RI.STRONG else "fmBody", False, color), wide)
        if link:
            h.addWidget(link)
        if click:
            f.setCursor(Qt.PointingHandCursor)
            f.mousePressEvent = lambda _e: click()
        self.lay.addWidget(f)

    def _fill_rows(self) -> None:
        _wipe(self.lay)
        if self.mode == "safe":
            self._closeups()
        elif self.mode == "ask":
            self._following()
        elif self.r is None:
            self.lay.addWidget(self._label(self.error + "." if self.error else "Revisando la pieza…", "fmHint", True))
        else:
            done = self.done()
            if done:
                self._changes(done)
            for x in self.items[:MOST]:
                kept = self.kept(x)
                on = self.sel is not None and F.key(x) == self.sel
                text = tr(x["title"]).split(":")[0] + ": " + tr("como estaba") if kept else x["title"]
                fn = (lambda x=x: self.pick(x))
                self._row(Badge(str(x["n"]), COLOR[x["group"]]), [(text, 5, T.WARN if kept else RI.STRONG), (x["short"], 3, T.MUTED)],
                          self._link("Volver a verla ›" if kept else "Ver ›", fn), on, fn)
            if len(self.items) > MOST:
                self.lay.addWidget(self._label(f"{tr('Y')} {len(self.items) - MOST} {tr('más. Arregla estas y saldrán las demás.')}", "fmHint"))
            if not done and not self.items:
                self.lay.addWidget(self._label("No hay nada que revisar con estas distancias mínimas.", "fmHint"))
        self.lay.addStretch(1)

    def _changes(self, done: list) -> None:
        from forms_panels import button
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(42, 0, 6, 2)
        h.setSpacing(10)
        for text, wide in (("Qué ha cambiado", 5), ("Antes", 2), ("Ahora", 3)):
            h.addWidget(self._label(text, "fmHint"), wide)
        h.addWidget(button("Deshacer todo", self.undo_one, "Quita todos los arreglos de la chapa. Se puede volver con Ctrl+Z"))
        self.lay.addWidget(w)
        for x in done:
            b = self._link("Deshacer", lambda x=x: self.undo_one(x["id"]))
            b.setAccessibleName(f"{tr('Deshacer')}: {tr(x['what'])}")
            self._row(Badge("", T.OK if x["safe"] else T.WARN, True), [(x["what"], 5, RI.STRONG), (x["before"], 2, T.MUTED), (x["after"], 3, RI.STRONG)], b)

    def _closeups(self) -> None:
        """Cada cambio, antes y después."""
        from forms_sheet_view import Flat
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 2, 0, 0)
        h.setSpacing(10)
        t, seen = self.r["sheet"]["t"], set()
        for x in self.todo("safe"):
            if x["code"] in seen or F.key(x) in self.skip or len(seen) == 3:      # uno de cada clase basta
                continue
            seen.add(x["code"])
            f = QFrame()
            f.setObjectName("fsCard")
            lay = QVBoxLayout(f)
            lay.setContentsMargins(10, 10, 10, 10)
            row = QHBoxLayout()
            for i, r in enumerate(({"u": self.d.u, "sheet": self.d.sheet}, self.after)):
                if x["code"] in ("radius", "sharp"):
                    b = next((b for b in self.d.u["bends"] if b["n"] == x.get("fold")), None) if self.d.u else None
                    c = Bend(x["want"] if i else x["now"], t, math.radians(b["angle"]) if b and b["angle"] < 170 else math.pi / 2)
                else:
                    c = Flat()
                    c.quiet, c.numbers = True, False
                    c.show_unfold(r and r["u"])
                    q = self.at2(x["at3"][0], r) if r and r["u"] else None
                    c.focus = (q, 9 * max(x["want"], t)) if q else None
                c.setFixedHeight(92)
                c.setAttribute(Qt.WA_TransparentForMouseEvents)
                row.addWidget(c, 1)
                if not i:
                    row.addWidget(self._label("›", "fsStrong", color=T.OK))
            lay.addLayout(row)
            title, text = CLOSE[x["code"]]
            top = QHBoxLayout()
            top.addWidget(Badge(str(x["n"]), T.OK))
            top.addWidget(self._label(title, "fsStrong"), 1)
            lay.addLayout(top)
            what = x["short"][0].upper() + x["short"][1:]
            lay.addWidget(self._label(f"{tr(what)}. {tr(text)}", "fmBody", True))
            lay.addStretch(1)
            h.addWidget(f, 1)
        for _ in range(3 - len(seen)):
            h.addStretch(1)
        self.lay.addWidget(w)

    def _following(self) -> None:
        rest = [x for x in self.todo("ask") if x is not self.now]
        self.lay.addWidget(self._label("<b>" + tr("Las siguientes") + "</b>&nbsp;&nbsp;" + tr("Salen una a una, igual que esta. No se cambia nada que no confirmes") if rest else tr("Es la última."), "fmHint"))
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 6, 0, 0)
        h.setSpacing(10)
        for x in rest[:2]:
            f = QFrame()
            f.setObjectName("fsCard")
            lay = QVBoxLayout(f)
            lay.setContentsMargins(12, 10, 12, 10)
            top = QHBoxLayout()
            top.addWidget(Badge(str(x["n"]), T.WARN))
            top.addWidget(self._label(x["title"].split(":")[0], "fsStrong", True), 1)
            lay.addLayout(top)
            lay.addWidget(self._label(x["why"], "fmHint", True))
            for i, o in enumerate(x["options"]):
                lay.addWidget(self._label(("● " if not i else "○ ") + tr(o["text"]), "fmBody", False, ACCENT if not i else ""))
            lay.addStretch(1)
            h.addWidget(f, 1)
        if len(rest) == 1:
            h.addStretch(1)
        self.lay.addWidget(w)

    # --- el panel de la derecha
    def panel(self) -> bool:
        """True si el panel es de la revisión."""
        if self.tab != "review":
            return False
        if self.mode == "safe":
            self._p_safe()
        elif self.mode == "ask" and self.now:
            self._p_ask()
        elif self.r is None:
            if self.error:
                from forms_panels import button
                self.d._card("bad", "No se ha podido revisar", self.error + ".", button("Volver a intentarlo", self.again))
        elif self.done():
            self._p_result()
        else:
            self._p_list()
        return True

    def _box(self, name: str) -> QVBoxLayout:
        f = QFrame()
        f.setObjectName(name)
        f.setStyleSheet(QSS)
        lay = QVBoxLayout(f)
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(6)
        self.d.p.addWidget(f)
        return lay

    def _lines(self, size: bool = True) -> None:
        d, t = self.d, self.r["sheet"]["t"]
        d._line("Espesor detectado", num(t, 3) + " mm")
        if size and d.u:
            d._line("Medida abierta" if d.u["ok"] else "Medida de esta parte", " × ".join(num(v) for v in d.u["size"]) + " mm")
        u = self.used(t)
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        shop = self.shops.get(u["shop"]) if u["shop"] else None
        name = f"{shop['name']}, {tr(u['material']).lower()}" if shop and u["mins"] and not self.d.conf.get("only") else tr("Solo en esta pieza") if u["own"] else tr("Las propuestas")
        h.addWidget(self._label("Distancias mínimas", "fmHint"), 1)
        h.addWidget(self._link("Cambiar ›", self.distances))
        d.p.addWidget(w)
        d.p.addWidget(self._label(name, "fmHint", True, T.TEXT_STRONG))

    def _why(self, x: dict) -> None:
        """Lo elegido en la lista."""
        size = f"{tr('Ahora')}, {num(x['now'])} mm. {tr('Tendría que ser')} {num(x['want'])} mm." if x["now"] is not None and x["want"] is not None else ""
        self.d._card("bad" if x["group"] == "no" else "", x["title"], f"{tr(x['why'])} {size}".strip())

    def _p_list(self) -> None:
        from forms_panels import button
        d = self.d
        safe, ask, no, x = self.todo("safe"), self.todo("ask"), self.todo("no"), self.chosen()
        if x and x["group"] != "ask" and (safe or ask):
            self._why(x)
        if not self.items:
            d._card("ok", "Nada que arreglar", "Cumple todas las distancias mínimas.")
        elif not safe and not ask and no:
            self._p_no(x if x and x["group"] == "no" else no[0], len(no))
            return
        elif safe or ask:
            d._card("warn", _n(len(safe) + len(ask) + len(no), "cosa por revisar", "cosas por revisar"), "Tal como está, esta pieza daría problemas al doblarla o al montarla.")
        if safe:
            lay = self._box("fsSafe")
            lay.addWidget(self._label(_n(len(safe), "se arregla sin riesgo", "se arreglan sin riesgo"), "fsStrong"))
            lay.addWidget(self._label("La pieza encaja igual que antes.", "fmBody", True))
            lay.addWidget(button("Arreglar todo lo seguro", self.safe, "Antes verás cómo queda", True), 0, Qt.AlignLeft)
        self._ask_box(ask)
        if no and (safe or ask):
            d._card("bad", _n(len(no), "que no puedo arreglar", "que no puedo arreglar"), tr(no[0]["title"]) + ".", button("Ver por qué", lambda: self.pick(no[0])))
        if self.items and not self.todo():
            d._card("warn", _n(len(self.items), "cosa como estaba", "cosas como estaban"), "Antes de cortar, enséñaselo a tu taller.")
        self._lines()
        if self.items:
            d.p.addWidget(self._label("Puedes sacarla sin arreglar. Te avisará antes.", "fmHint", True))

    def _ask_box(self, ask: list) -> None:
        from forms_panels import button
        if ask:
            lay = self._box("fsAsk")
            lay.addWidget(self._label(_n(len(ask), "la decides tú", "las decides tú"), "fsStrong"))
            lay.addWidget(self._label("Cambian un agujero o una medida de fuera. Te las enseño una a una.", "fmBody", True))
            lay.addWidget(button("Ver la primera", self.ask), 0, Qt.AlignLeft)

    def _p_no(self, x: dict, n: int) -> None:
        from forms_panels import button
        from forms_sheet_view import FIX
        d = self.d
        d._card("bad", _n(n, "cosa que no puedo arreglar", "cosas que no puedo arreglar"), tr(x["why"]) if n == 1 else f"{tr(x['title'])}. {tr(x['why'])}")
        if x["at3"]:
            d.p.addWidget(button("Ver dónde", lambda: self.pick(x)), 0, Qt.AlignLeft)
        d.p.addWidget(self._label("QUÉ PUEDES HACER", "fmLbl"))
        mould = "molde" in x["why"]
        d._card("", "Pregunta a tu taller", "Pueden cortar y doblar la pieza, y hacer el hueco después con un molde." if mould else "Enséñales la pieza: puede que tengan otra forma de hacerla.")
        d._card("", "Quítalo del diseño" if mould else "Cambia el diseño", "Si solo era un adorno, bórralo en tu programa de diseño y trae otra vez la pieza." if mould else FIX.get(x["code"], FIX[""]))
        self._lines()

    def _p_safe(self) -> None:
        from forms_panels import button
        d, items, a = self.d, self.todo("safe"), self.after
        n = len(a["ids"]) if a else len(items) - len(self.skip)
        same = not a or max(abs(p - q) for p, q in zip(self.r["sheet"]["box"], a["sheet"]["box"])) < 1e-3
        d._card("ok" if same else "warn", _n(n, "arreglo seguro", "arreglos seguros"), "Los agujeros no se mueven y las medidas de fuera no cambian." if same else
                "Los agujeros no se mueven, pero alguna medida de fuera cambia un poco. Mírala antes.")
        lay = self._box("fsCard")
        for x in items:
            c = QCheckBox(f"{x['n']} · {tr(SHORT[x['code']]).format(num(x['want']))}")
            c.setChecked(F.key(x) not in self.skip)
            c.toggled.connect(lambda on, x=x: self.tick(x, on))
            lay.addWidget(c)
        lay.addWidget(self._label("Quita la marca de lo que no quieras cambiar.", "fmHint", True))
        x = next((x for x in items if x["code"] == "corner" and F.key(x) not in self.skip), None)
        if x:
            d._card("", "El hueco de la esquina se ve", f"{tr('Si la pieza tiene que cerrar sin hueco, por ejemplo para soldarla, quita el')} {x['n']}.")
        if a and a["u"] and d.u:
            for name, p, q in zip(("Ancho abierto", "Alto abierto"), d.u["size"], a["u"]["size"]):
                if abs(p - q) > 5e-3:
                    d._line(tr(name) + ", " + tr("antes"), num(p) + " mm")
                    d._line(tr(name) + ", " + tr("después"), num(q) + " mm")
        self.go = button(("Hacer este arreglo" if n == 1 else f"{tr('Hacer estos')} {n} {tr('arreglos')}") if a else "Calculando…", self.do_safe, "", True)
        self.go.setEnabled(bool(a and a["ids"]))
        more = [f["what"] for f in a["part"]["features"] if f["id"] in a["ids"] and not any(F.same(F.key(f), F.key(x)) for x in items)] if a else []
        if more:                                               # lo que ha salido al arreglar lo marcado
            d.p.addWidget(self._label(f"{tr('Al hacerlos sale otro que también se arregla' if len(more) == 1 else 'Al hacerlos salen otros que también se arreglan')}: {', '.join(tr(m)[0].lower() + tr(m)[1:] for m in more)}.", "fmBody", True))
        d.p.addStretch(100)
        d.p.addWidget(self.go)
        d.p.addWidget(button("Cancelar", self.leave))
        d.p.addWidget(self._label("Se hacen en una copia. Puedes deshacer cada uno", "fmHint", True))

    def _p_ask(self) -> None:
        from forms_panels import button
        d, x = self.d, self.now
        left = len([y for y in self.todo("ask") if y is not x])
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(self._label(f"{tr('Decisión')} {self.decided + 1} {tr('de')} {self.decided + 1 + left}", "fmHint"))
        bar = QProgressBar()
        bar.setTextVisible(False)
        bar.setFixedHeight(4)
        bar.setRange(0, self.decided + 1 + left)
        bar.setValue(self.decided + 1)
        bar.setStyleSheet(f"QProgressBar {{ background: {T.SURFACE_4}; border: 0; border-radius: 2px; }} QProgressBar::chunk {{ background: {T.WARN}; border-radius: 2px; }}")
        h.addWidget(bar, 1)
        d.p.addWidget(w)
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(Badge(str(x["n"]), T.WARN), 0, Qt.AlignTop)
        h.addWidget(self._label(x["title"], "fsStrong", True), 1)
        d.p.addWidget(w)
        d.p.addWidget(self._label(x["why"], "fmBody", True))
        self.opts = {}
        for i, o in enumerate(x["options"]):
            on = o["id"] == self.option
            f = QFrame()
            f.setObjectName("fsOpt")
            f.setProperty("on", on)
            f.setStyleSheet(QSS)
            lay = QVBoxLayout(f)
            lay.setContentsMargins(10, 8, 10, 8)
            lay.setSpacing(2)
            from PySide6.QtWidgets import QRadioButton
            b = QRadioButton(tr(o["text"]) + (f"  ·  {tr('Propuesta')}" if not i and o["fix"] else ""))
            b.setAutoExclusive(False)
            b.setChecked(on)
            b.clicked.connect(lambda _=0, o=o: self.choose(o["id"]))
            f.mousePressEvent = lambda _e, o=o: self.choose(o["id"])
            self.opts[o["id"]] = b
            lay.addWidget(b)
            sub = self._label(o["sub"], "fmHint", True)
            sub.setContentsMargins(22, 0, 0, 0)
            lay.addWidget(sub)
            d.p.addWidget(f)
        if x.get("warn") and self.option != "keep":
            d._card("warn", "Mira dónde encaja", x["warn"])
        d.p.addStretch(100)
        self.go = button("Confirmar y ver la siguiente" if left else "Confirmar", self.confirm, "", True)
        d.p.addWidget(self.go)
        d.p.addWidget(button("Terminar aquí", self.leave, "Lo que falta se queda sin tocar"))

    def _p_result(self) -> None:
        from forms_panels import button
        d, done = self.d, self.done()
        safe, ask, no, x = self.todo("safe"), self.todo("ask"), self.todo("no"), self.chosen()
        kept = [y for y in self.items if self.kept(y)]
        if x and x["group"] != "ask":
            self._why(x)
        d._card("ok", _n(len(done), "arreglada", "arregladas") + (", " + _n(len(kept), "como estaba", "como estaban") if kept else ""),
                "Antes de cortar, enseña a tu taller lo que has dejado como estaba." if kept else "" if safe or ask or no else "La he vuelto a revisar y ya no queda nada.")
        if safe:
            lay = self._box("fsSafe")
            lay.addWidget(self._label(_n(len(safe), "más se arregla sin riesgo", "más se arreglan sin riesgo"), "fsStrong"))
            lay.addWidget(button("Arreglar todo lo seguro", self.safe, "Antes verás cómo queda"), 0, Qt.AlignLeft)
        self._ask_box(ask)
        if no:
            d._card("bad", _n(len(no), "que no puedo arreglar", "que no puedo arreglar"), tr(no[0]["title"]) + ".", button("Ver por qué", lambda: self.pick(no[0])))
        src = next((f for f in self.v.part["features"] if f["type"] == "import" and f.get("source")), None)
        got = self.v.source_of(src)[0] if src else None
        if got:
            d._card("ok", "Tu archivo no se ha tocado", f"{os.path.basename(got['path'])} {tr('sigue igual que lo trajiste. Los arreglos están en esta copia de FORMS.')}")
        d.p.addWidget(self._label("MEDIDAS", "fmLbl"))
        o = self.orig
        if o:
            size = [[b - a for a, b in zip(s["box"][:3], s["box"][3:])] for s in (o["sheet"], self.r["sheet"])]
            if max(abs(a - b) for a, b in zip(o["sheet"]["box"], self.r["sheet"]["box"])) < 1e-3:
                d._line("Por fuera, doblada", tr("Igual que antes"))
            else:
                d._line("Por fuera, antes", " × ".join(num(v) for v in size[0]) + " mm")
                d._line("Por fuera, ahora", " × ".join(num(v) for v in size[1]) + " mm")
            d._line("Abierta, antes", self._size(o["u"]) if o["u"] and o["u"]["ok"] else tr("No se abría"))
        if d.u:
            d._line("Abierta, ahora", self._size(d.u))
        if o and o["u"]:
            d.p.addWidget(button("Volver a la pieza" if self.mode == "compare" else "Comparar con la original", lambda: self.compare(self.mode != "compare")), 0, Qt.AlignLeft)
        d.p.addWidget(button("Guardar la copia en STEP…", self.save_step, "La pieza doblada, ya arreglada, en un archivo nuevo"), 0, Qt.AlignLeft)
        self._lines(False)

    def save_step(self) -> str:
        src = next((f for f in self.v.part["features"] if f["type"] == "import" and f.get("source")), None)
        got = self.v.source_of(src)[0] if src else None
        path = self.v._save_path(tr("Guardar la copia en STEP"), f"{self.v.s.doc['name']} · {tr('arreglada')}.step", "STEP (*.step)")
        if not path:
            return ""
        if got and os.path.normcase(os.path.abspath(path)) == os.path.normcase(os.path.abspath(got["path"])):
            self.v._warn(tr("Ese es el archivo que trajiste. Elige otro nombre: el tuyo no se toca."))
            return ""
        self.v.export(path)
        return path

    # ------------------------------------------------------------------ distancias mínimas
    def distances(self) -> bool:
        t = self.r["sheet"]["t"]
        u = self.used(t)
        got = MinsDialog(self.v, self.shops, t, u, self.d.rule(t)).ask()
        if not got:
            return False
        what, mins, sid, mat = got
        if what == "shop":
            try:
                self.shops.save(sid, mat, t, mins, self.d.rule(t))
            except (OSError, ValueError) as e:
                self.v._warn(tr("No se ha guardado para el taller: ") + claro(e))
                return False
        # la pieza se lleva las cifras: si mañana el taller cambia las suyas, esta no cambia sola
        self.d._keep("Distancias mínimas", lambda c: {**c, "mins": mins, "shop": sid, "material": mat, "only": what == "own", "rule": c["rule"] or self.d.rule(t)})
        self.look()
        self.d.fill()
        return True


ROWS = ("hole_bend", "hole_hole", "hole_edge", "hole", "flange", "radius", "relief", "corner")


class Sketch(QWidget):
    """El dibujito de una distancia."""

    def __init__(self, key: str):
        super().__init__()
        self.key = key
        self.setFixedSize(QSize(66, 44))

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.BG))
        p.drawRoundedRect(self.rect(), 6, 6)
        w, g = QPen(QColor(RI.STRONG), 1.8), QPen(QColor(ACCENT), 2)
        p.setBrush(Qt.NoBrush)

        def go(pen, *pts):
            p.setPen(pen)
            path = QPainterPath(QPointF(*pts[0]))
            for q in pts[1:]:
                path.lineTo(*q)
            p.drawPath(path)

        def ring(x, r=8):
            p.setPen(w)
            p.drawEllipse(QPointF(x, 22), r, r)
        k = self.key
        if k in ("hole_bend", "hole_edge"):
            go(QPen(QColor(RI.STRONG), 1.8, Qt.DashLine if k == "hole_bend" else Qt.SolidLine), (13, 6), (13, 38))
            ring(44)
            go(g, (13, 22), (36, 22))
        elif k == "hole_hole":
            ring(15)
            ring(51)
            go(g, (23, 22), (43, 22))
        elif k == "flange":
            go(w, (9, 36), (44, 36), (44, 10))
            go(g, (54, 10), (54, 36))
        elif k == "radius":
            path = QPainterPath(QPointF(9, 36))
            path.lineTo(28, 36)
            path.quadTo(46, 36, 46, 20)
            path.lineTo(46, 8)
            p.setPen(w)
            p.drawPath(path)
            go(g, (28, 18), (40, 30))
        elif k == "relief":
            go(w, (7, 32), (27, 32), (27, 14), (38, 14), (38, 32), (58, 32))
            go(g, (27, 8), (38, 8))
        elif k == "corner":
            go(w, (7, 12), (28, 12), (28, 38))
            go(w, (38, 38), (38, 12), (59, 12))
            go(g, (28, 26), (38, 26))
        else:
            ring(33, 10)
            go(g, (23, 22), (43, 22))


class MinsDialog(QDialog):
    """Las distancias mínimas, con su taller, su material y su espesor."""

    def __init__(self, view, shops, t: float, used: dict, rule: dict):
        from forms_panels import button, label
        super().__init__(view)
        self.v, self.shops, self.t, self.got = view, shops, t, None
        self.setWindowTitle(tr("Distancias mínimas"))
        self.setStyleSheet(view.styleSheet() + QSS)
        self.setMinimumWidth(620)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 18)
        lay.setSpacing(8)
        lay.addWidget(label("Distancias mínimas", "fmTitle", False))
        lay.addWidget(label("FORMS las usa para revisar la pieza y proponer arreglos.", "fmBody"))
        g = QGridLayout()
        g.setHorizontalSpacing(10)
        self.shop, self.mat = QComboBox(), QComboBox()
        for i, (name, w) in enumerate((("Taller", self.shop), ("Material", self.mat), ("Espesor detectado", label(num(t, 3) + " mm", "fsStrong", False)))):
            g.addWidget(label(name, "fmHint", False), 0, i)
            g.addWidget(w, 1, i)
            w.setAccessibleName(tr(name))
            g.setColumnStretch(i, 3 if i < 2 else 2)
        lay.addLayout(g)
        note = label("Son orientativas. Cada máquina es distinta: si tu taller te da otras, escríbelas aquí.", "fmBody")
        f = QFrame()
        f.setObjectName("fsAsk")
        QVBoxLayout(f).addWidget(note)
        lay.addWidget(f)
        self.edit = {}
        for k in ROWS:
            r = C.RULES[k]
            h = QHBoxLayout()
            h.setSpacing(12)
            h.addWidget(Sketch(k))
            col = QVBoxLayout()
            col.setSpacing(0)
            col.addWidget(label(r[2], "fsStrong", False))
            sub = label(r[3], "fmHint", False)
            col.addWidget(sub)
            h.addLayout(col, 1)
            e = self.edit[k] = QLineEdit()
            e.setFixedWidth(84)
            e.setAccessibleName(tr(r[2]))
            h.addWidget(e)
            h.addWidget(label("mm", "fmHint", False))
            for w in (sub, e):
                w.setToolTip(tr("De dónde sale la propuesta: ") + tr(r[4]))
            lay.addLayout(h)
        self.bad = label("", "fsBad")
        self.bad.setStyleSheet(f"color: {T.DANGER};")
        self.bad.hide()
        lay.addWidget(self.bad)
        h = QHBoxLayout()
        b = button("Volver a las propuestas", lambda: self.put({}), "Las de FORMS para este espesor", name="fsLink")
        h.addWidget(b)
        h.addStretch(1)
        self.b_own = button("Usar solo en esta pieza", lambda: self.end("own"))
        self.b_shop = button("Guardar para este taller", lambda: self.end("shop"), "", True)
        for b in (self.b_own, self.b_shop):
            b.setAutoDefault(False)
            h.addWidget(b)
        lay.addLayout(h)
        self.foot = label("", "fmHint")
        lay.addWidget(self.foot)
        self.rule = rule
        self._fill(used["shop"], used["material"])
        self.put(used["mins"])
        self.shop.activated.connect(self._shop)
        self.mat.activated.connect(self._mat)
        OLD.wear(self, "forms")                          # con el marco nuevo, su letra, sus medidas y el color de FORMS

    def _fill(self, sid: str, mat: str) -> None:
        self.shop.clear()
        have = self.shops.all()
        for p in have or [{"id": "", "name": tr("Mi taller")}]:                    # el primero se crea al guardar
            self.shop.addItem(p["name"], p["id"])
        self.shop.addItem(tr("Añadir taller…"), "+")
        self.shop.setCurrentIndex(max(0, self.shop.findData(sid)))
        self.mat.clear()
        for m in self.shops.materials(self.shop.currentData()):
            self.mat.addItem(tr(m), m)
        self.mat.addItem(tr("Añadir material…"), "+")
        self.mat.setCurrentIndex(max(0, self.mat.findData(mat)))
        self.at = (self.shop.currentData(), self.mat.currentData())
        rule = f"{tr('tu descuento')} ({num(self.rule['bd'], 3)} mm)" if self.rule.get("bd") is not None else f"{tr('tu factor K')} ({num(self.rule.get('k', S.K), 3)})"
        self.foot.setText(f"<b>{tr('Guardar para este taller:')}</b> {tr('las recuerda en este equipo, con')} {rule}, {tr('para otras piezas de')} {self.shop.currentText()} {tr('en')} "
                          f"{self.mat.currentText().lower()} {tr('de')} {num(self.t, 3)} mm.<br><b>{tr('Usar solo en esta pieza:')}</b> {tr('no guarda nada para las demás.')}<br>"
                          f"{tr('En los dos casos la pieza no cambia: solo se vuelve a revisar.')}")

    def _shop(self, _i=0) -> None:
        sid = self.shop.currentData()
        try:
            if sid == "+":
                name = self.v._name(tr("Nombre del taller"), "")
                sid = self.shops.add(name)["id"] if name else self.at[0]
        except (OSError, ValueError) as e:
            self.v._warn(claro(e))
            sid = self.at[0]
        self._load(sid, self.at[1])

    def _mat(self, _i=0) -> None:
        sid, m = self.at[0], self.mat.currentData()
        try:
            if m == "+":
                name = self.v._name(tr("Nombre del material"), "")
                m = self.at[1]
                if name:
                    sid = sid or self.shops.add(tr("Mi taller"))["id"]
                    m = self.shops.add_material(sid, name)
        except (OSError, ValueError) as e:
            self.v._warn(claro(e))
        self._load(sid, m)

    def _load(self, sid: str, m: str) -> None:
        """Lo guardado para ese taller y material; si no hay, las propuestas."""
        same = (sid, m) == self.at
        self._fill(sid, m)
        if not same:
            self.put(((self.shops.look(*self.at, self.t) if self.at[0] else None) or {}).get("mins"))

    def put(self, mins: dict | None) -> None:
        for k, v in C.minimums(self.t, mins).items():
            self.edit[k].setText(num(v, 3))
        self.bad.hide()

    def values(self) -> dict:
        from forms import draft as DR
        out = {}
        for k, e in self.edit.items():
            v = DR.number(e.text().strip().removesuffix("mm").strip())
            if v is None:
                raise ValueError(f"«{C.RULES[k][2]}»: «{e.text()}» {tr('no es un número')}")
            out[k] = v
        return C.minimums(self.t, out)

    def end(self, what: str) -> None:
        try:
            mins, (sid, mat) = self.values(), self.at
            if what == "shop" and not sid:
                sid = self.shops.add(tr("Mi taller"))["id"]
        except (OSError, ValueError) as e:
            self.bad.setText(claro(e))
            self.bad.show()
            return
        self.got = (what, mins, sid, mat)
        self.accept()

    def ask(self):
        return self.got if self.exec() == QDialog.Accepted else None
