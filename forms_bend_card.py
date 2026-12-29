"""«Doblar» y «Chapa doblada» en la ventana de FORMS: una chapa que se dobla por una línea dibujada encima, y una que nace ya doblada de un perfil de líneas. El
sólido lo hace `forms.occt_bend`; al abrirla con «Desplegar» sale para VECTOR o DXF como cualquier otra."""
from __future__ import annotations

import copy

import numpy as np
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QHBoxLayout, QWidget

import forms_sweep_card as SW
import settings_link as SL
import render_icons as RI
import theme as T
from forms import doc as D
from forms import params as PA
from forms import sheet as SH
from forms import solve as SO
from forms import way as W
from textos import claro

tr = SL.tr
BEND, FOLD = TOOLS = ("bend", "fold")
TITLE = {BEND: "Doblar", FOLD: "Chapa doblada"}
NEAR = 9                                                       # px
SIDE = (("one", "Delante", "Crece desde el dibujo hacia donde mira"), ("both", "Centrada", "La mitad a cada lado del dibujo"), ("back", "Detrás", "Crece hacia el otro lado"))


def fresh(tool: str = BEND) -> dict:
    return {"tool": tool, "sketch": "", "lines": [], "radius": 2.0, "edit": "", "angle": 90.0, "down": False, "start": False, "flip": [],
            "thickness": 2.0, "length": 40.0, "side": "one", "other": False, "op": "new"}


def of(f: dict) -> dict:
    m = {**fresh(f["type"]), "sketch": f["sketch"], "lines": list(f.get("lines") or []), "radius": f["radius"], "edit": f["id"]}
    if f["type"] == BEND:
        m.update(angle=90.0 if f.get("angle") is None else f["angle"], down=bool(f.get("down")), start=bool(f.get("start")), flip=list(f.get("flip") or []))
    else:
        m.update(thickness=f["thickness"], length=f["length"], side="both" if f.get("both") else "back" if f.get("back") else "one", other=bool(f.get("other")), op=f.get("op", "new"))
    return m


def data(m: dict, k=None) -> dict:
    """Lo que se guarda en la receta."""
    if m["tool"] == BEND:
        return {"sketch": m["sketch"], "lines": list(m["lines"]), "angle": m["angle"], "radius": m["radius"], "down": m["down"], "start": m["start"],
                "flip": [x for x in m["flip"] if x in m["lines"]], **({"k": k} if k else {})}
    return {"sketch": m["sketch"], "lines": list(m["lines"]), "thickness": m["thickness"], "radius": m["radius"], "length": m["length"], "op": m["op"],
            "both": m["side"] == "both", "back": m["side"] == "back", "other": m["other"]}


# ------------------------------------------------------------------ el lienzo
class Layer:
    """Las líneas por las que se dobla: se tocan para ponerlas o quitarlas."""

    def __init__(self, canvas, view, lines: dict):
        self.c, self.v, self.lines = canvas, view, lines       # {croquis: [(id, puntos en el espacio)]}

    def press(self, x, y) -> bool:
        return False

    def touch(self, x: float, y: float) -> dict | None:
        from forms_canvas import GZ, UP
        i = self.c.layout3d.at(x, y, self.c.width(), self.c.height())
        if i is None:
            return None
        a, b, w, h = self.c._rect(i)
        at, best, most = np.array([x - a, y - b]), None, NEAR
        for fid, ls in self.lines.items():
            for k, ln in ls:
                q, ok = GZ.project(self.c.layout3d.cams[i], w, h, ln @ UP.T)
                if not ok.all():
                    continue
                u = q[1] - q[0]
                t = np.clip(float((at - q[0]) @ u) / max(float(u @ u), 1e-12), 0, 1)
                d = float(np.linalg.norm(q[0] + u * t - at))
                if d < most:
                    best, most = {"kind": "line", "sketch": fid, "line": k}, d
        return best

    def over(self, p, cam, w, h, line, dot) -> None:
        from forms_canvas import MARK as ACCENT
        m, hov = self.v.bd, self.c._hover.get("way") or {}
        for fid, ls in self.lines.items():
            for k, ln in ls:
                on = fid == m["sketch"] and (k in m["lines"])
                if on or fid == hov.get("sketch") and (k == hov.get("line") or m["tool"] == FOLD):
                    line(ln, ACCENT if on else RI.STRONG, 2.6 if on else 2.0)


# ------------------------------------------------------------------ la tarjeta
def fill(ui, m: dict) -> None:
    from forms_hole_card import _combo, _field, _seg
    from forms_panels import button, label
    v, lay, bend = ui.v, ui.p_lay, m["tool"] == BEND
    ui.card, ui.hole_look, ui.hole_ahead = {}, False, lambda _m: None
    use = lambda **q: None if ui.hole_look else v.use_bend({**m, **q})  # noqa: E731
    lay.addWidget(label("POR DÓNDE SE DOBLA" if bend else "EL PERFIL", "fmLbl"))
    n = len(m["lines"])
    if n:
        many = (tr("Una línea") if n == 1 else tr("{} líneas").format(n)) + " · " + v.op_name(m["sketch"])
        lay.addWidget(label(many, "fmBody"))
        lay.addWidget(label("Toca otra línea para doblar también por ella, o una de estas para quitarla." if bend else "Cada línea es un tramo de la chapa; en cada esquina, un pliegue."))
    else:
        lay.addWidget(label("Toca la línea por donde se dobla. Tiene que estar dibujada encima de la chapa y cruzarla de lado a lado." if bend else
                            "Toca un dibujo de líneas seguidas, abierto: la chapa vista de canto."))
        ui.card["Dibujar"] = button("Dibujar la línea" if bend else "Dibujar el perfil", lambda: v.set_tool("line"), "Con la herramienta Línea. Al acabar, vuelve a esta")
        lay.addWidget(ui.card["Dibujar"])
    lay.addWidget(label("EL PLIEGUE" if bend else "LA CHAPA", "fmLbl"))
    if bend:
        _field(ui, "Ángulo", m["angle"], lambda x: use(angle=x), tip="Lo que gira: 90 la deja a escuadra", unit="°")
    else:
        _field(ui, "Espesor", m["thickness"], lambda x: use(thickness=x), tip="El grueso de la chapa")
        _field(ui, "Ancho", m["length"], lambda x: use(length=x), tip="Lo que mide a lo largo de los pliegues")
    _field(ui, "Radio interior", m["radius"], lambda x: use(radius=x), tip="El de la cara de dentro del pliegue: lo da el útil del taller")
    if bend:
        _seg(ui, ((False, "Hacia arriba", "Hacia el lado al que mira el dibujo"), (True, "Hacia abajo", "Hacia el lado contrario")), m["down"], lambda k: use(down=k), "Hacia")
        _seg(ui, ((False, "Centrado", "La línea queda en medio del pliegue"), (True, "Empieza ahí", "El pliegue empieza en la línea: lo que hay detrás no se toca")), m["start"], lambda k: use(start=k), "Pliegue")
        ui.card["Otro lado"] = button("⇄  Que gire el otro lado", lambda: use(flip=[] if m["flip"] else list(m["lines"])), "Se queda quieta la parte que ahora gira")
        ui.card["Otro lado"].setEnabled(bool(n))
        lay.addWidget(ui.card["Otro lado"])
    else:
        _seg(ui, SIDE, m["side"], lambda k: use(side=k), "Crece")
        ui.card["Otro lado"] = button("⇄  El espesor, al otro lado de la línea", lambda: use(other=not m["other"]), "La línea dibujada es una cara de la chapa")
        lay.addWidget(ui.card["Otro lado"])
        if v.bend_bodies():
            _combo(ui, "Qué hace", (("new", "Cuerpo aparte"), ("add", "Suma")), m["op"], lambda k: use(op=k))
    bad = v.bend_bad()
    if bad:
        SW._note(ui, "bad", "Así no sale", bad)
    elif v.bend_ready():
        w = v.bend_strip()
        SW._note(ui, "ok", "Se puede desplegar", (tr("En cada pliegue se doblan {} mm de chapa. Al abrirla mide lo mismo que antes.").format(SH.num(w)) if bend and w else
                                                 tr("Ábrela con «Desplegar», para cortarla en VECTOR o DXF.")))
    row = QWidget()
    h = QHBoxLayout(row)
    h.setContentsMargins(0, 6, 0, 0)
    h.addWidget(button("Cancelar", lambda: v.set_tool("select"), "Esc"), 1)
    ui.bend_go = button("Cambiar" if m["edit"] else "Doblar" if bend else "Hacer la chapa", v.apply, "Intro", True)
    ui.bend_go.setEnabled(v.bend_ready() and not bad)
    h.addWidget(ui.bend_go, 2)
    lay.addWidget(row)


def props(ui, f: dict) -> None:
    """El de una del árbol."""
    from forms_panels import button, label
    v, n = ui.v, len(f.get("lines") or [])
    if f["type"] == BEND:
        ui._field("angle", "Ángulo", 90 if f.get("angle") is None else f["angle"], "°")
        ui._field("radius", "Radio interior", f["radius"])
        ui.p_lay.addWidget(label("Por una línea" if n == 1 else tr("Por {} líneas, todas iguales").format(n)))
    else:
        ui._field("thickness", "Espesor", f["thickness"])
        ui._field("length", "Ancho", f["length"])
        ui._field("radius", "Radio interior", f["radius"])
    ui.card = {"Cambiar": button("Cambiar el pliegue…" if f["type"] == BEND else "Cambiar la chapa…", lambda: v.open_bend(f["id"]), "También con doble clic en la lista", True)}
    ui.p_lay.addWidget(ui.card["Cambiar"])


# ------------------------------------------------------------------ en la ventana
class BendMixin:
    """Lo de doblar en `forms_view.FormsView`."""
    bd: dict = fresh()
    _bd_last: dict = {}                                        # las últimas medidas: la siguiente chapa suele ser igual

    def begin_bend(self, tool: str) -> None:
        was = self.sel
        self.sel, self.trial = "", None
        self.bd = {**fresh(tool), **self._bd_last}
        have = self.bend_lines()
        mine = [k for k in have if k == was] or [k for k, s in self._sketches().items() if s["free"] and k in have]
        if mine:                                               # lo último dibujado
            self.bd.update(sketch=mine[-1], lines=[k for k, _ in have[mine[-1]]])
        if tool == FOLD and not self.bend_bodies():
            self.bd["op"] = "new"
        self.ui.options()
        self._show()
        self.preview()

    def open_bend(self, fid) -> bool:
        f = next((f for f in self.part["features"] if f["id"] == fid), None)
        if not (f and f["type"] in TOOLS and self.has_engine):
            return False
        self.set_tool(f["type"])
        self.bd, self.trial = of(f), None
        self._show()
        self.preview()
        return True

    # --- lo que se sabe
    def bend_bodies(self) -> list[str]:
        return D.alive(self.part, self.bd["edit"]) if self.bd["edit"] else D.alive(self.part)

    def bend_lines(self) -> dict:
        """Las líneas rectas de los croquis que se pueden usar, en su sitio: {croquis: [(id, puntos)]}. En un perfil, solo los que son una fila abierta."""
        out, vals = {}, self._vals()
        frames = (self.s.result or {}).get("frames") or {}
        for f in self.part["features"]:
            if f["id"] == self.bd["edit"]:
                break
            if f["type"] != "sketch" or f["id"] not in frames or f.get("off"):
                continue
            try:
                sk = SO.solve(f["sketch"], vals)[0]
                if self.bd["tool"] == FOLD:
                    SH.chain(sk)
            except ValueError:
                continue
            got = [(e["id"], W.world(frames[f["id"]], [_at(sk, e["a"]), _at(sk, e["b"])])) for e in sk["entities"] if e["type"] == "line" and not e.get("construction")]
            if got:
                out[f["id"]] = got
        return out

    def bend_ready(self) -> bool:
        return bool(self.trial and self.trial.get("asked") == self.bd)

    def bend_bad(self) -> str:
        return claro(self.trial_bad()) if self.bend_ready() and self.trial_bad() else ""

    def bend_strip(self) -> float | None:
        """Los mm de chapa que se doblan en cada línea."""
        rs = [f["radius"] for f in self.trial["topology"]["faces"] if f["kind"] == "cylinder" and any(n.startswith(self.trial["trial"] + "/") for n in f["names"])]
        if not rs:
            return None
        return SH.width(np.radians(abs(PA.number(self.bd["angle"], self._vals()))), min(rs), max(rs) - min(rs), {"k": self.bend_k() or SH.K})

    def bend_k(self):
        """El factor K que se ha puesto en «Desplegar»: con el mismo, abierta mide lo que se dibujó."""
        return self.ui.sheet.rule().get("k") if self.ui.sheet else None

    # --- lo que se elige
    def use_bend(self, m: dict) -> None:
        self.bd, self.trial = m, None
        self._bd_last = {k: m[k] for k in ("radius", "thickness")}
        self._show()
        self.preview()

    def tap_bend(self, d: dict | None) -> None:
        m = self.bd
        if d is None:
            raise ValueError("Toca una línea recta dibujada sobre la chapa" if m["tool"] == BEND else "Toca un dibujo de líneas seguidas, sin cerrar")
        if m["tool"] == FOLD:
            all_ = [k for k, _ in self.bend_lines()[d["sketch"]]]
            return self.use_bend({**m, "sketch": d["sketch"], "lines": all_})
        k, had = d["line"], m["lines"] if d["sketch"] == m["sketch"] else []
        now = [x for x in had if x != k] if k in had else [*had, k]
        self.use_bend({**m, "sketch": d["sketch"] if now else "", "lines": now, "flip": now if m["flip"] else []})

    # --- lo que se ve
    def show_bend(self) -> None:
        if self.tool not in TOOLS:
            return
        ids, m = {f["id"] for f in self.part["features"]}, self.bd
        if m["edit"] and m["edit"] not in ids or m["sketch"] and m["sketch"] not in ids:      # se ha deshecho
            self.bd = {**m, "edit": m["edit"] if m["edit"] in ids else "", **({} if m["sketch"] in ids else {"sketch": "", "lines": [], "flip": []})}
            self.trial = None
            QTimer.singleShot(0, self, self.preview)
        self.v.stamp = Layer(self.v, self, self.bend_lines())

    # --- probar y hacer
    def _put_bend(self, p: dict, m: dict) -> str:
        d = copy.deepcopy(data(m, self.bend_k()))
        if m["edit"]:
            D.get(p, m["edit"]).update(d)
            return m["edit"]
        return D.add(p, m["tool"], **d)

    def _try_bend(self) -> None:
        if self.busy:
            QTimer.singleShot(100, self, self.preview)
            return
        m = self.bd
        if not m["lines"] or self.bend_ready():
            return self.changed.emit()

        def end(r, err):
            if self.tool != m["tool"]:
                return
            if self.bd != m:
                return self.preview()
            if r:
                self.trial = {**r, "asked": m, "doc": self.s.doc}
            self._show()
            if err:
                self.ui.say(claro(err))
        self.work(lambda: self.s.trial(lambda p: self._put_bend(p, m)), end)

    def make_bend(self) -> None:
        m, bad = self.bd, self.bend_bad()
        if not m["lines"]:
            raise ValueError("Toca antes la línea por donde se dobla" if m["tool"] == BEND else "Toca antes el dibujo del perfil")
        if bad:
            raise ValueError(bad)
        if not self.bend_ready():
            raise ValueError("Espera un momento: aún está calculando")

        def done():
            fid = self.sel
            self.set_tool("select")
            self.select(fid)
        self.change(("Cambiar el pliegue" if m["tool"] == BEND else "Cambiar la chapa") if m["edit"] else TITLE[m["tool"]], lambda p: self._put_bend(p, m), then=done)


def _at(sk: dict, k: str) -> list:
    from sketch2d import model as M
    return M.xy(sk, k)
