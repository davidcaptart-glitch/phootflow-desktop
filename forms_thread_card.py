"""«Rosca por fuera» en la ventana de FORMS: se toca la pared de un cilindro (un tornillo, el cuello de un bote), se elige su rosca de la tabla y, si se quiere, sale
también la tapa que se le enrosca, con la holgura para imprimirlas. El sólido lo hace `forms.occt_thread`; las medidas son las de `forms.threads`."""
from __future__ import annotations

import copy

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QHBoxLayout, QWidget

import forms_fit_card as FI
import forms_split_card as PT
import forms_sweep_card as SW
import settings_link as SL
import render_icons as RI
import theme as T
from forms import bolt as BO
from forms import doc as D
from forms import fit_plate as FP
from forms import holes as HO
from forms import params as PA
from forms import threads as TH
from textos import claro

tr = SL.tr
TOOL, CAP = "thread", "cap"
TITLE = "Rosca por fuera"
START = {"M": "M20", "G": "G 1/2", "UNC": "1/2", "UNF": "1/2", "Tr": "Tr 20"}


def fresh() -> dict:
    return {"face": None, "dia": 0.0, "kind": "M", "size": "M20", "pitch": 2.5, "hand": "right", "length": None, "gap": None, "make": "model", "other": False,
            "cap": False, "wall": BO.WALL, "top": BO.TOP, "ribs": BO.RIBS, "edit": "", "capid": ""}


def of(part: dict, f: dict) -> dict:
    """Lo de una rosca ya puesta, con su tapa si la tiene."""
    t = f["thread"]
    m = {**fresh(), "face": copy.deepcopy(f["face"]), "kind": t["kind"], "size": t["size"], "pitch": HO.row(t)["pitch"], "hand": t.get("hand", "right"), "length": f.get("length"),
         "gap": t.get("gap"), "make": t.get("make", "model"), "other": bool(f.get("other")), "edit": f["id"]}
    c = next((c for c in part["features"] if c["type"] == CAP and c.get("to") == f["id"]), None)
    if c:
        m.update(cap=True, capid=c["id"], gap=c.get("gap"), wall=c.get("wall", BO.WALL), top=c.get("top", BO.TOP), ribs=c.get("ribs", BO.RIBS))
    return m


def put(part: dict, m: dict, gap) -> str:
    """La pone en la receta, o la cambia. Devuelve su id."""
    got = {"face": copy.deepcopy(m["face"]), "length": m["length"], "other": m["other"],
           "thread": {"kind": m["kind"], "size": m["size"], "pitch": m["pitch"], "hand": m["hand"], "gap": gap, "make": m["make"]}}
    fid = m["edit"]
    if fid:
        D.get(part, fid).update(got)
    else:
        fid = D.add(part, TOOL, **got)
    cap = {"to": fid, "gap": gap, "wall": m["wall"], "top": m["top"], "ribs": m["ribs"]}
    if m["cap"] and m["capid"]:
        D.get(part, m["capid"]).update(cap)
    elif m["cap"]:
        D.add(part, CAP, **cap)
    elif m["capid"]:
        part["features"] = [f for f in part["features"] if f["id"] != m["capid"]]
    return fid


# ------------------------------------------------------------------ el lienzo
class Layer:
    """La pared que lleva la rosca: se toca para elegirla."""

    def __init__(self, canvas, view):
        self.c, self.v = canvas, view

    def press(self, x, y) -> bool:
        return False

    def touch(self, x: float, y: float) -> dict | None:
        got = self.c.face_at(x, y) if self.c.shown else None
        f = self.c.shown.faces[got[0]] if got else None
        return {"kind": "face", "i": got[0], "ref": f["ref"], "radius": f["radius"], "names": f["names"]} if f and f["kind"] == "cylinder" else None

    def over(self, p, cam, w, h, line, dot) -> None:
        from forms_canvas import MARK as ACCENT
        sh, hov = self.c.shown, self.c._hover.get("way")
        if not sh:
            return
        want = self.v.thread_face()
        for i, col, wide in ((want, ACCENT, 2.4), (hov["i"] if hov else None, RI.STRONG, 2.0)):
            for e, ln in zip(sh.edges, sh.lines) if i is not None else ():
                if i in e["faces"]:
                    line(ln, col, wide)


# ------------------------------------------------------------------ la tarjeta
def fill(ui, m: dict) -> None:
    from forms_hole_card import HANDS, _combo, _field, _seg, pitch_name
    from forms_panels import button, label
    v, lay = ui.v, ui.p_lay
    ui.card, ui.hole_look, ui.hole_ahead = {}, False, lambda _m: None
    use = lambda **q: None if ui.hole_look else v.use_thread({**m, **q})  # noqa: E731
    size = lambda k, s: use(**{x: TH.find(k, s)[x] for x in ("kind", "size", "pitch")})  # noqa: E731
    lay.addWidget(label("EL CILINDRO", "fmLbl"))
    if m["face"]:
        lay.addWidget(label(tr("Ø {} mm").format(HO.num(m["dia"])) if m["dia"] else "La pared elegida", "fmBody"))
        lay.addWidget(label("Toca otra pared redonda para cambiarla."))
    else:
        lay.addWidget(label("Toca la pared de un cilindro de la pieza: el cuerpo de un tornillo o el cuello de un bote. Dibújalo con el diámetro de su rosca."))
    lay.addWidget(label("LA ROSCA", "fmLbl"))
    kind = "M" if m["kind"] == "MF" else m["kind"]
    _combo(ui, "Rosca", [(k, TH.KINDS[k]) for k in HO.SHOWN], kind, lambda k: size(k, START[k]))
    _combo(ui, "Medida", [(s, s.replace(".", ",")) for s in TH.sizes(kind)], m["size"], lambda s: size(kind, s))
    rows = HO.pitches(kind, m["size"])
    now = next(i for i, r in enumerate(rows) if r["kind"] == m["kind"] and abs(r["pitch"] - m["pitch"]) < 1e-9)
    if len(rows) > 1:
        _combo(ui, "Paso", [(i, pitch_name(rows, r)) for i, r in enumerate(rows)], now, lambda i: use(kind=rows[i]["kind"], pitch=rows[i]["pitch"]))
    else:
        ui._row("Paso", label(pitch_name(rows, rows[0])))
    _field(ui, "Largo", m["length"], lambda x: use(length=x), "todo el cilindro", "Desde la punta")
    _combo(ui, "Mano", HANDS, m["hand"], lambda k: use(hand=k))
    _seg(ui, (("model", "Modelada", "La hélice de verdad, para imprimir en 3D"), ("tap", "Para el taller", "El cilindro a su medida, y la rosca apuntada: rápido")), m["make"],
         lambda k: use(make=k), "Hecha")
    ui.card["Otra punta"] = button("⇄  Por la otra punta", lambda: use(other=not m["other"]), "Empieza en el otro lado del cilindro, si está libre")
    ui.card["Otra punta"].setEnabled(bool(m["face"]))
    lay.addWidget(ui.card["Otra punta"])
    lay.addWidget(label("SU TAPA", "fmLbl"))
    _seg(ui, ((False, "Sin tapa", "Solo la rosca"), (True, "Con su tapa", "Otra pieza, enroscada en su sitio")), m["cap"], lambda k: use(cap=k), "Tapa")
    if m["cap"]:
        _field(ui, "Pared", m["wall"], lambda x: use(wall=x), tip="Lo que queda por fuera de la rosca")
        _field(ui, "Techo", m["top"], lambda x: use(top=x))
        _seg(ui, ((True, "Con estrías", "Para agarrarla"), (False, "Lisa", "")), bool(m["ribs"]), lambda k: use(ribs=BO.RIBS if k else 0), "Por fuera")
    if m["make"] == "model" or m["cap"]:
        mine = FI.proved(PT.my_printer(v))
        _field(ui, "Holgura", m["gap"], lambda x: use(gap=x), FP.text(mine or HO.GAP), "Lo que se separan los dos lados de la rosca. Vacío = la de partida, o la que hayas probado en tu impresora")
        lay.addWidget(label("Entre la rosca y su tapa, por cada lado: la que probaste en tu impresora." if mine else
                            "Entre la rosca y su tapa, por cada lado. Es un punto de partida: imprime antes una prueba corta."))
    bad = v.thread_bad()
    if bad:
        SW._note(ui, "bad", "Así no sale", bad)
    elif v.thread_ready():
        ds = BO.outer(HO.row(m), v.thread_gap() if m["make"] == "model" else 0)
        say = tr("Por fuera mide Ø {}; en el fondo, Ø {}.").format(HO.num(ds["major"]), HO.num(ds["minor"]))
        if m["dia"] > HO.row(m)["d"] + 0.05:
            say += " " + tr("El cilindro se rebaja en ese tramo.")
        if m["make"] == "model" and v.s.simple:
            say += " " + tr("Aquí la ves simplificada, con su halo; la hélice va en lo que exportes.")
        SW._note(ui, "ok", HO.label(m), say)
    row = QWidget()
    h = QHBoxLayout(row)
    h.setContentsMargins(0, 6, 0, 0)
    h.addWidget(button("Cancelar", lambda: v.set_tool("select"), "Esc"), 1)
    ui.thread_go = button("Cambiar" if m["edit"] else "Poner la rosca", v.apply, "Intro", True)
    ui.thread_go.setEnabled(v.thread_ready() and not bad)
    h.addWidget(ui.thread_go, 2)
    lay.addWidget(row)


def props(ui, f: dict) -> None:
    """El de una del árbol, o el de su tapa."""
    from forms_panels import button, label
    v = ui.v
    if f["type"] == CAP:
        ui._field("wall", "Pared", f.get("wall", BO.WALL))
        ui._field("top", "Techo", f.get("top", BO.TOP))
        ui._field("gap", "Holgura", f.get("gap") or 0)
        to = next((g for g in v.part["features"] if g["id"] == f["to"]), None)
        if to:
            ui.p_lay.addWidget(label(tr("Se enrosca en «{}»: si cambia, la tapa va detrás.").format(v.op_name(to["id"]))))
    else:
        t = f["thread"]
        ui._row("Rosca", label(HO.label(t) + tr(", a izquierdas" if t.get("hand") == "left" else ""), "fmBody"))
        if f.get("length") not in (None, ""):
            ui._field("length", "Largo", f["length"])
    ui.card = {"Cambiar": button("Cambiar la rosca…", lambda: v.open_thread(f["id"]), "También con doble clic en la lista", True)}
    ui.p_lay.addWidget(ui.card["Cambiar"])


def note(f: dict) -> str:
    return HO.label(f["thread"]) + (tr(" · modelada") if f["thread"].get("make", "model") == "model" else "")


# ------------------------------------------------------------------ en la ventana
class ThreadMixin:
    """Lo de la rosca por fuera en `forms_view.FormsView`."""
    th: dict = fresh()

    def begin_thread(self) -> None:
        picked = [f for f in self.v.chosen_faces() if f["kind"] == "cylinder"]
        self.sel, self.trial, self.th = "", None, fresh()
        if picked:
            self.th = self._thread_on(self.th, picked[0]["ref"], picked[0]["radius"])
        self.ui.options()
        self._show()
        self.preview()

    def open_thread(self, fid) -> bool:
        f = next((f for f in self.part["features"] if f["id"] == fid), None)
        if f and f["type"] == CAP:
            f = next((g for g in self.part["features"] if g["id"] == f["to"]), None)
        if not (f and f["type"] == TOOL and self.has_engine):
            return False
        try:
            m = of(self.part, f)
        except ValueError:
            return False
        self.set_tool(TOOL)
        self.th, self.trial = m, None
        self._show()
        self.preview()
        return True

    # --- lo que se sabe
    @staticmethod
    def _thread_on(m: dict, ref: dict, radius: float) -> dict:
        """En esa pared, con la rosca de su diámetro: la que ya había si es esa; si no, la mayor que quepa."""
        d, kinds = 2 * radius, ("M", "MF") if m["kind"] in ("M", "MF") else (m["kind"],)
        r = BO.biggest(d, kinds)
        keep = r is None or abs(HO.row(m)["d"] - r["d"]) < 1e-6
        return {**m, "face": copy.deepcopy(ref), "dia": d, "other": False, **({} if keep else {k: r[k] for k in ("kind", "size", "pitch")})}

    def thread_face(self) -> int | None:
        """La cara elegida, en lo que se ve."""
        sh, ref = self.v.shown, self.th["face"]
        if not (sh and ref):
            return None
        mine = f"{self.th['edit'] or (self.trial or {}).get('trial') or '?'}/side/wall"
        return next((i for i, f in enumerate(sh.faces) if mine in f["names"]), next((i for i, f in enumerate(sh.faces) if f["ref"] == ref), None))

    def thread_gap(self) -> float:
        g = self.th["gap"]
        return FI.proved(PT.my_printer(self)) or HO.GAP if g is None else PA.number(g, self._vals())

    def thread_ready(self) -> bool:
        return bool(self.trial and self.trial.get("asked") == self.th)

    def thread_bad(self) -> str:
        if not self.thread_ready():
            return ""
        got = {f["feature"]: f["message"] for f in reversed(self.trial["failed"])}
        bad = got.get(self.trial["trial"]) or got.get(self.trial["cap"])
        return claro(bad) if bad else ""

    # --- lo que se elige
    def use_thread(self, m: dict) -> None:
        self.th, self.trial = m, None
        self._show()
        self.preview()

    def tap_thread(self, d: dict | None) -> None:
        if d is None:
            raise ValueError("Toca una pared redonda: el cuerpo de un tornillo o el cuello de un bote")
        had = next((f["id"] for f in self.part["features"] if f["type"] == TOOL and f"{f['id']}/side/wall" in d["names"]), "")
        if had and had != self.th["edit"]:                     # ya lleva una: se cambia esa
            self.open_thread(had)
        elif not had:
            self.use_thread(self._thread_on(self.th, d["ref"], d["radius"]))

    # --- lo que se ve
    def show_thread(self) -> None:
        if self.tool != TOOL:
            return
        ids, m = {f["id"] for f in self.part["features"]}, self.th
        if {m["edit"], m["capid"]} - ids - {""}:               # se ha deshecho
            self.th, self.trial = {**fresh(), "edit": ""}, None
            QTimer.singleShot(0, self, self.preview)
        self.v.stamp = Layer(self.v, self)

    # --- probar y hacer
    def _put_thread(self, p: dict, m: dict) -> str:
        return put(p, m, self.thread_gap() if m["gap"] is None else m["gap"])

    def _try_thread(self) -> None:
        if self.busy:
            QTimer.singleShot(100, self, self.preview)
            return
        m, cap = self.th, {}
        if not m["face"] or self.thread_ready():
            return self.changed.emit()

        def go(p):
            fid = self._put_thread(p, m)
            cap["id"] = next((c["id"] for c in p["features"] if c["type"] == CAP and c.get("to") == fid), "")
            return fid

        def end(r, err):
            if self.tool != TOOL:
                return
            if self.th != m:
                return self.preview()
            if r:
                self.trial = {**r, "asked": m, "cap": cap.get("id", ""), "doc": self.s.doc}
            self._show()
            if err:
                self.ui.say(claro(err))
        self.work(lambda: self.s.trial(go), end)

    def make_thread(self) -> None:
        m, bad = self.th, self.thread_bad()
        if not m["face"]:
            raise ValueError("Toca antes la pared redonda que lleva la rosca")
        if bad:
            raise ValueError(bad)
        if not self.thread_ready():
            raise ValueError("Espera un momento: aún está calculando")
        fid = self.trial["trial"]

        def done():
            self.set_tool("select")
            self.select(fid)
        self.change("Cambiar la rosca" if m["edit"] else "Rosca y tapa" if m["cap"] else TITLE, lambda p: self._put_thread(p, m), then=done)
