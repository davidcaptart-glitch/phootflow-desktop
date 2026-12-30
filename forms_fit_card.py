"""«Ajuste para imprimir» en la ventana de FORMS: dos piezas dibujadas a medida que tienen que entrar una en otra, la holgura que se deja y la plaquita con la que se
averigua cuál pide cada impresora. El sólido lo hace `forms.occt_fit`; la plaquita, `forms.fit_plate`. Ninguna holgura se da por buena: la de partida se dice que lo es."""
from __future__ import annotations

import copy
import os

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

import forms_split_card as PT
import forms_sweep_card as SW
import settings_link as SL
import render_icons as RI
import theme as T
from forms import doc as D
from forms import fit_plate as FP
from forms import holes as HO
from textos import claro

tr = SL.tr
TOOL = "fit"
TITLE = "Ajuste para imprimir"
KEY = "fit_gap_mm"                                             # en la ficha de la impresora: la que se ha probado
WAYS = (("", "Por donde se vea"), ("-Z", "Hacia abajo"), ("Z", "Hacia arriba"), ("X", "Hacia la derecha"), ("-X", "Hacia la izquierda"), ("Y", "Hacia el fondo"), ("-Y", "Hacia delante"))


def fresh() -> dict:
    return {"body": "", "to": "", "gap": None, "lead": None, "dir": "", "edit": ""}


def of(f: dict) -> dict:
    return {"body": f["body"], "to": f["to"], "gap": f.get("gap"), "lead": f.get("lead") or None, "dir": copy.deepcopy(f.get("dir")) or "", "edit": f["id"]}


def proved(card: dict) -> float | None:
    """La holgura que se guardó en la ficha de la impresora después de probar la plaquita."""
    v = card.get(KEY)
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v <= 5 else None


# ------------------------------------------------------------------ el lienzo
class Layer:
    """Las dos piezas con su papel; se tocan para elegirlas."""

    def __init__(self, canvas, view):
        self.c, self.v = canvas, view

    def press(self, x, y) -> bool:
        return False

    def touch(self, x: float, y: float) -> dict | None:
        k = self.c.body_at(x, y)
        return {"kind": "body", "body": k} if k in self.v.fit_bodies() else None

    def over(self, p, cam, w, h, line, dot) -> None:
        from forms_canvas import MARK as ACCENT
        sh, m, hov = self.c.shown, self.v.fi, self.c._hover.get("way")
        if not sh:
            return
        for k, col, wide in ((m["to"], RI.STRONG, 1.6), (m["body"], ACCENT, 2.2)):
            for e, ln in zip(sh.edges, sh.lines) if k else ():
                if e.get("body") == k:
                    line(ln, col, wide)
        for k, name, col in ((m["to"], "La otra", T.TEXT_SOFT), (m["body"], "A esta se le quita", ACCENT)):
            b = self.v.body_box(k) if k else None
            if b is not None:
                self.c._tag(p, cam, w, h, [*((b[0] + b[1]) / 2)[:2], b[1][2]], tr(name), col)
        if hov and hov["body"] not in (m["body"], m["to"]):
            for e, ln in zip(sh.edges, sh.lines):
                if e.get("body") == hov["body"]:
                    line(ln, RI.STRONG, 2.0)


# ------------------------------------------------------------------ la tarjeta
@T.picture
def plate_look(m: dict, w: int = 248, h: int = 74) -> QPixmap:
    """La plaquita, dibujada: los agujeros con su número y el pasador."""
    from forms_canvas import MARK as ACCENT
    pm = QPixmap(w * 2, h * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(QColor(T.SURFACE_3))
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    r = QRectF(10, 12, w - 68, h - 24)
    p.setBrush(QColor(T.TEXT_SOFT))
    p.drawRoundedRect(r, 4, 4)
    try:
        all_ = FP.gaps(m)
    except ValueError:
        all_ = []
    one = r.width() / max(len(all_), 1)
    f = QFont(p.font())
    f.setPixelSize(max(8, min(12, int(one / 3))))
    f.setBold(True)
    p.setFont(f)
    big = min(9.0, one * 0.28)
    for i, g in enumerate(all_):
        c = QPointF(r.left() + one * (i + 0.5), r.top() + r.height() * 0.36)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.SURFACE_3))
        q = big + 3.0 * (i + 1) / len(all_)
        p.drawEllipse(c, q, q)
        p.setPen(QColor(T.INK))
        p.drawText(QRectF(c.x() - one / 2, r.bottom() - 18, one, 16), Qt.AlignCenter, FP.text(g))
    p.setPen(Qt.NoPen)
    c = QPointF(w - 30, h / 2)
    p.setBrush(QColor(ACCENT).darker(150))
    p.drawEllipse(c, big + 7, big + 7)
    p.setBrush(QColor(ACCENT))
    p.drawEllipse(c, big, big)
    p.end()
    return pm


def _plate(ui) -> None:
    from forms_hole_card import _combo, _field
    from forms_panels import button, label
    v, lay, m = ui.v, ui.p_lay, ui.v.fit_plate
    lay.addWidget(label("PLAQUITA DE PRUEBA", "fmLbl"))
    img = QLabel()
    img.setPixmap(plate_look(m))
    img.setAccessibleName(tr("Una placa con agujeros de holgura distinta y un pasador"))
    lay.addWidget(img)
    lay.addWidget(label("Cada agujero lleva escrita su holgura. Imprímela con tu material, prueba el pasador en todos y quédate con el que entre como quieres."))

    def put(key):
        def go(x):
            if not ui.hole_look:
                v.use_plate({**m, key: x})
        return go
    _field(ui, "Pasador", m["diameter"], put("diameter"), tip="Su diámetro: mejor, el de tu pieza")
    _field(ui, "Grueso", m["thickness"], put("thickness"), tip="Lo hondo que entra: mejor, como en tu pieza")
    _field(ui, "La más justa", m["first"], put("first"))
    _field(ui, "De una a otra", m["step"], put("step"))
    ui.card["Plaquita"] = button("Llevar la plaquita a IMPRESIÓN 3D", v.print_plate, "En un trabajo nuevo. Tu pieza no cambia")
    lay.addWidget(ui.card["Plaquita"])
    try:
        all_ = FP.gaps(m)
    except ValueError as e:
        SW._note(ui, "bad", "Así no sale la plaquita", claro(e))
        return
    pr = PT.my_printer(v)
    now = proved(pr)
    _combo(ui, "La que entra bien", [(None, "Aún no lo sé"), *((g, FP.text(g) + " mm") for g in sorted({*all_, *([now] if now else [])}))], now, v.keep_gap,
           "Se queda guardada para tu impresora, y se usa en los ajustes que hagas desde ahora")
    if pr:
        lay.addWidget(label(tr("Se guarda en la ficha de tu impresora:") + " " + pr["name"], "fmHint"))
    else:
        lay.addWidget(label("Para que se quede guardada, pon antes tu impresora en IMPRESIÓN 3D."))


def fill(ui, m: dict) -> None:
    from forms_hole_card import _combo, _field
    from forms_panels import button, label
    v, lay = ui.v, ui.p_lay
    ui.card, ui.hole_look, ui.hole_ahead = {}, False, lambda _m: None
    have, bad = v.fit_bodies(), v.fit_bad()
    use = lambda **q: None if ui.hole_look else v.use_fit({**m, **q})  # noqa: E731
    lay.addWidget(label("LAS DOS PIEZAS", "fmLbl"))
    if len(have) < 2:
        lay.addWidget(label("Hacen falta dos cuerpos que encajen, dibujados a medida, tocándose."))
    else:
        names = [("", "Tócala, o elígela aquí")] + [(k, v.op_name(k)) for k in have]
        _combo(ui, "A esta se le quita", names, m["body"], lambda k: use(body=k, to=m["body"] if k == m["to"] else m["to"]), "La que entra adelgaza; si es la del hueco, el hueco crece")
        _combo(ui, "Encaja con", names, m["to"], lambda k: use(to=k, body=m["to"] if k == m["body"] else m["body"]))
        ui.card["Al revés"] = button("⇄  Al revés", lambda: use(body=m["to"], to=m["body"]), "Quitarle la holgura a la otra")
        ui.card["Al revés"].setEnabled(bool(m["body"] and m["to"]))
        lay.addWidget(ui.card["Al revés"])
        lay.addWidget(label("Dibújalas a medida, tocándose: de separarlas se encarga el ajuste. Donde una apoya en la otra, sigue tocando."))
        lay.addWidget(label("CUÁNTO SE SEPARAN", "fmLbl"))
        mine = proved(PT.my_printer(v))
        _field(ui, "Por cada lado", m["gap"], lambda x: use(gap=x), FP.text(mine or HO.GAP), "Vacío = la de partida, o la que hayas probado en tu impresora")
        lay.addWidget(label("La que probaste con la plaquita en tu impresora." if mine else "Es un punto de partida: pruébalo en tu impresora con la plaquita de abajo."))
        _field(ui, "Entrada", m["lead"], lambda x: use(lead=x), "Sin entrada", "Los mm de la boca que se afinan un poco, para que entre sola")
        way = m["dir"] if isinstance(m["dir"], str) else "own"
        _combo(ui, "Hacia dónde", [*WAYS, *([("own", "Como estaba")] if way == "own" else [])], way, lambda k: use(dir=k))
        if bad:
            SW._note(ui, "bad", "Así no sale", bad)
        elif v.fit_ready():
            n = v.fit_walls()
            SW._note(ui, "ok", f"{FP.text(v.fit_gap())} mm por cada lado", tr("Se separa 1 pared.") if n == 1 else tr("Se separan {} paredes.").format(n))
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 6, 0, 0)
        h.addWidget(button("Cancelar", lambda: v.set_tool("select"), "Esc"), 1)
        ui.fit_go = button("Cambiar el ajuste" if m["edit"] else "Poner el ajuste", v.apply, "Intro", True)
        ui.fit_go.setEnabled(v.fit_ready() and not bad)
        h.addWidget(ui.fit_go, 2)
        lay.addWidget(row)
    _plate(ui)


def props(ui, f: dict) -> None:
    """El de uno del árbol."""
    from forms_panels import button, label
    v = ui.v
    ui.card, ui.hole_look, ui.hole_ahead = {}, False, lambda _m: None
    ids = {g["id"] for g in v.part["features"]}
    if {f["body"], f["to"]} <= ids:
        ui.p_lay.addWidget(label(tr("«{}» se separa de «{}»: la holgura se le quita a la primera.").format(v.op_name(f["body"]), v.op_name(f["to"])), "fmBody"))
    ui._field("gap", "Por cada lado", f.get("gap") or 0)
    ui._field("lead", "Entrada", f.get("lead") or 0)
    ui.card["Cambiar"] = button("Cambiar el ajuste…", lambda: v.open_fit(f["id"]), "También con doble clic en la lista", True)
    ui.p_lay.addWidget(ui.card["Cambiar"])


# ------------------------------------------------------------------ en la ventana
class FitMixin:
    """Lo del ajuste en `forms_view.FormsView`."""
    fi: dict = fresh()
    fit_plate: dict = dict(FP.START)

    def begin_fit(self) -> None:
        picked = [f["body"] for f in self.v.chosen_faces()]
        self.sel, self.trial, self.fi = "", None, fresh()
        have = self.fit_bodies()
        if len(have) == 2:                                     # la pequeña suele ser la que entra
            size = {b["id"]: b["volume"] for b in (self.s.shown or {}).get("bodies") or []}
            two = sorted(have, key=lambda k: size.get(k, 0.0))
            self.fi.update(body=two[0], to=two[1])
        elif picked and picked[0] in have:
            self.fi["body"] = picked[0]
        self.ui.options()
        self._show()
        self.preview()

    def open_fit(self, fid) -> bool:
        f = next((f for f in self.part["features"] if f["id"] == fid), None)
        if not (f and f["type"] == TOOL and self.has_engine):
            return False
        self.set_tool(TOOL)
        self.fi, self.trial = of(f), None
        self._show()
        self.preview()
        return True

    # --- lo que se sabe
    def fit_bodies(self) -> list[str]:
        return D.alive(self.part, self.fi["edit"]) if self.fi["edit"] else D.alive(self.part)

    def fit_gap(self) -> float:
        """La holgura que se va a poner: la escrita, la probada o la de partida."""
        g = self.fi["gap"]
        if g is None:
            return proved(PT.my_printer(self)) or HO.GAP
        from forms import params as PA
        return PA.number(g, self._vals())

    def fit_ready(self) -> bool:
        return bool(self.trial and self.trial.get("asked") == self.fi)

    def fit_bad(self) -> str:
        return claro(self.trial_bad()) if self.fit_ready() and self.trial_bad() else ""

    def fit_walls(self) -> int:
        """Cuántas paredes se han separado."""
        return sum(f"{self.trial['trial']}/wall" in f["names"] for f in self.trial["topology"]["faces"]) if self.fit_ready() else 0

    # --- lo que se elige
    def use_fit(self, m: dict) -> None:
        self.fi, self.trial = m, None
        self._show()
        self.preview()

    def tap_fit(self, d: dict | None) -> None:
        if d is None:
            raise ValueError("Toca una de las dos piezas que encajan")
        m, k = self.fi, d["body"]
        if k in (m["body"], m["to"]):
            return
        self.use_fit({**m, "body": k} if not m["body"] else {**m, "to": k})

    def use_plate(self, m: dict) -> None:
        self.fit_plate = m
        self.changed.emit()

    def plate_doc(self) -> dict:
        """La plaquita, con las medidas de la tarjeta; se escriben como cualquier otra."""
        from forms import params as PA
        return FP.plate({k: PA.number(x, self._vals()) for k, x in self.fit_plate.items()})

    def print_plate(self) -> bool:
        import forms_send as SEND
        try:
            d = self.plate_doc()
        except ValueError as e:
            self.ui.say(claro(e))
            return False
        return SEND.print_copy(self, d, "plate:" + d["id"], os.path.dirname(self.path()), "la plaquita")

    def keep_gap(self, g: float | None) -> None:
        """La que ha entrado bien: a la ficha de la impresora."""
        from print3d import cards as K
        pr = PT.my_printer(self)
        if pr:
            pr.pop(KEY, None)
            try:
                K.Library(self.cfg, "printer").save({**pr, **({KEY: g} if g else {})})
            except OSError as e:
                self.ui.say(tr("No se ha podido guardar en la ficha de la impresora:") + " " + claro(e))
        elif g:
            self.ui.say("Sin impresora puesta, solo vale para este ajuste")
        self.use_fit({**self.fi, "gap": None if pr or not g else g})

    # --- lo que se ve
    def show_fit(self) -> None:
        if self.tool != TOOL:
            return
        ids, m = {f["id"] for f in self.part["features"]}, self.fi
        if m["edit"] and m["edit"] not in ids or {m["body"], m["to"]} - ids - {""}:      # se ha deshecho
            self.fi = {**m, **{k: "" for k in ("body", "to", "edit") if m[k] not in ids}}
            self.trial = None
            QTimer.singleShot(0, self, self.preview)
        self.v.stamp = Layer(self.v, self)

    # --- probar y hacer
    def _put_fit(self, p: dict, m: dict) -> str:
        from forms import gestures as G
        gap = self.fit_gap() if m["gap"] is None else m["gap"]
        if m["edit"]:
            f = D.get(p, m["edit"])
            f.pop("dir", None)
            f.update(body=m["body"], to=m["to"], gap=gap, lead=m["lead"] or 0, **({"dir": copy.deepcopy(m["dir"])} if m["dir"] else {}))
            return m["edit"]
        return G.fit(p, m["body"], m["to"], gap, m["lead"] or 0, copy.deepcopy(m["dir"]) or None)

    def _try_fit(self) -> None:
        if self.busy:
            QTimer.singleShot(100, self, self.preview)
            return
        m = self.fi
        if not (m["body"] and m["to"]) or self.fit_ready():
            return self.changed.emit()

        def end(r, err):
            if self.tool != TOOL:
                return
            if self.fi != m:
                return self.preview()
            if r:
                self.trial = {**r, "asked": m, "doc": self.s.doc}
            self._show()
            if err:
                self.ui.say(claro(err))
        self.work(lambda: self.s.trial(lambda p: self._put_fit(p, m)), end)

    def make_fit(self) -> None:
        m, bad = self.fi, self.fit_bad()
        if not (m["body"] and m["to"]):
            raise ValueError("Elige antes las dos piezas que encajan")
        if bad:
            raise ValueError(bad)
        if not self.fit_ready():
            raise ValueError("Espera un momento: aún está calculando")

        def done():
            fid = self.sel
            self.set_tool("select")
            self.select(fid)
        self.change("Cambiar el ajuste" if m["edit"] else "Ajuste para imprimir", lambda p: self._put_fit(p, m), then=done)
