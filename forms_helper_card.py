"""Planos, ejes y puntos auxiliares en la ventana de FORMS (lámina «Órdenes 3D» 1–3, D-394): tocar dónde se apoyan, verlos en azul a trazos, y qué hacer si pierden
su apoyo. Lo que son y dónde caen: `forms.helpers` y `forms.occt_helpers`."""
from __future__ import annotations

import copy
import math

import numpy as np
from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QPainterPath, QPen
from PySide6.QtWidgets import QButtonGroup, QCheckBox, QHBoxLayout, QPushButton, QWidget

import settings_link as SL
import render_icons as RI
import theme as T
from forms import doc as D
from forms import helpers as HE
from textos import claro

tr = SL.tr
TOOL = "helper"
HOWS = (("offset", "A una distancia", "De la cara que toques"), ("tilt", "Inclinado", "Girado sobre una arista"), ("three", "Por tres puntos", "Los que toques"),
        ("middle", "A mitad", "Entre dos caras"), ("front", "De frente a un recorrido", "El que pide un barrido"))
ASK = {"offset": ("Toca una cara o un plano",), "tilt": ("Toca la cara", "Toca la arista sobre la que gira"), "three": ("Toca el primer punto", "Toca el segundo punto", "Toca el tercer punto"),
       "middle": ("Toca la primera cara", "Toca la segunda cara"), "front": ("Toca una arista",), "two": ("Toca un agujero, una arista o un punto", "Toca el otro punto")}
LOST = {"hole": "sin agujero", "edge": "sin arista", "mid": "sin arista", "tilt": "sin apoyo", "offset": "sin cara", "center": "sin cara", "corner": "sin esquina", "front": "sin recorrido"}
NEAR = 9.0                                                     # px
PLANES = {"XY": "El suelo", "XZ": "El plano de frente", "YZ": "El plano de lado"}


def fresh(what: str = "plane", how: str = "", edit: str = "") -> dict:
    return {"what": what, "how": how or {"plane": "offset", "axis": "two", "point": "corner"}[what], "on": [], "say": [], "distance": 10.0, "angle": 45.0, "t": 0.0, "from": None,
            **({"edit": edit} if edit else {})}


def of(f: dict) -> dict:
    return {**fresh(f["what"], f["how"]), **{k: copy.deepcopy(f[k]) for k in ("on", "distance", "angle", "t", "from") if k in f}}


def full(m: dict) -> bool:
    return len(m["on"]) == HE.NEED[m["how"]] and None not in m["on"]


def data(m: dict) -> dict:
    more = {"offset": ("distance",), "tilt": ("angle",), "front": ("t", "from")}.get(m["how"], ())
    return {"what": m["what"], "how": m["how"], "on": copy.deepcopy(m["on"]), **{k: copy.deepcopy(m[k]) for k in more}}


# ------------------------------------------------------------------ qué se toca
def touch(c, x: float, y: float) -> dict | None:
    """Lo que hay bajo el cursor que sirve de apoyo: {kind, on, p, say}. Primero lo más concreto: una esquina, la mitad de una arista, la arista, un auxiliar y la cara."""
    from forms_canvas import GZ, UP
    i = c.layout3d.at(x, y, c.width(), c.height())
    if i is None:
        return None
    a, b, w, h = c._rect(i)
    cam, at = c.layout3d.cams[i], np.array([x - a, y - b])

    def far(p) -> float:
        q, ok = GZ.project(cam, w, h, UP @ np.array(p, float))
        return float(np.linalg.norm(q[0] - at)) if ok[0] else math.inf
    k = c.edge_at(x, y) if c.shown else -1
    if k >= 0 and c.shown.edges[k].get("ref"):
        e = c.shown.edges[k]
        round_ = e["ends"][0] == e["ends"][1]
        for p in () if round_ else e["ends"]:
            if far(p) <= NEAR + 3:
                near = [o["ref"] for j, o in enumerate(c.shown.edges) if j != k and o.get("ref") and o.get("body") == e.get("body") and any(math.dist(p, q) < 1e-6 for q in o["ends"])]
                if near:
                    return {"kind": "corner", "on": {"corner": copy.deepcopy([e["ref"], near[0]]), "near": list(p)}, "p": p, "say": "Vértice"}
        if e["kind"] == "line" and far(e["mid"]) <= NEAR + 3:
            return {"kind": "mid", "on": {"edge": copy.deepcopy(e["ref"])}, "p": e["mid"], "say": "Mitad de la arista"}
        return {"kind": "edge", "on": {"edge": copy.deepcopy(e["ref"])}, "p": e["mid"], "round": e.get("center"), "say": "Arista redonda" if e.get("center") else "Arista", "ends": e["ends"]}
    got = at_helper(c, x, y)
    if got:
        return {"kind": got["kind"], "on": {"helper": got["id"]}, "p": got["c"], "say": got["name"]}
    f = c.face_at(x, y)
    if f is None:
        return None
    f = c.shown.faces[f[0]]
    if not f.get("ref"):
        return None
    kind = "plane" if f["kind"] == "plane" else "round" if f["kind"] in ("cylinder", "cone") else "face"
    p = f["center"]
    if f["kind"] == "cylinder":
        o, u = np.array(f["at"], float), np.array(f["axis"], float)
        p = list(o + u * float((np.array(p, float) - o) @ u))
    return {"kind": kind, "on": {"face": copy.deepcopy(f["ref"])}, "p": p, "say": {"plane": "Cara", "round": "Agujero o cara redonda"}.get(kind, "Cara curva"), "frame": f.get("frame")}


def tap(m: dict, d: dict | None) -> dict:
    """La tarjeta con un apoyo más. `ValueError` con lo que hacía falta tocar."""
    m, k = copy.deepcopy(m), d["kind"] if d else ""
    what, how = m["what"], m["how"]
    if full(m):
        m.update(on=[], say=[])
    if what == "plane":
        if how in ("offset", "middle"):
            if d is None:
                d = {"on": "XY", "say": PLANES["XY"]}
            elif k != "plane":
                raise ValueError("Ahí hace falta una cara plana o un plano")
        elif how == "tilt":
            slot = {"plane": 0, "edge": 1, "mid": 1, "axis": 1}.get(k)
            if slot is None or d.get("round"):
                raise ValueError("Toca una cara plana y una arista recta suya")
            m["on"], m["say"] = (m["on"] + [None, None])[:2], (m["say"] + ["", ""])[:2]
            m["on"][slot], m["say"][slot] = d["on"], d["say"]
            return m
        elif how == "three" and k not in ("corner", "mid", "point") and not (d and d.get("round")):
            raise ValueError("Toca un vértice, la mitad de una arista o un punto auxiliar")
        elif how == "front":
            if k not in ("edge", "mid", "corner"):
                raise ValueError("Toca una arista de la pieza")
            on = {"edge": d["on"]["corner"][0]} if k == "corner" else d["on"]
            m.update(on=[on], say=["Arista"], **{"from": list(d["p"] if k == "corner" else d.get("ends", [d["p"]])[0]), "t": 0.0})
            return m
    elif what == "axis":
        if k in ("round", "edge", "axis"):
            m.update(how="hole" if k == "round" else "edge", on=[d["on"]], say=[d["say"]])
            return m
        if k not in ("corner", "mid", "point"):
            raise ValueError("Toca un agujero, una arista o dos puntos")
        if m["how"] != "two":
            m.update(how="two", on=[], say=[])
    else:
        if d is None or k == "axis":
            raise ValueError("Toca un vértice, una arista, una cara o escribe las coordenadas")
        if k == "point":
            raise ValueError("Ahí ya hay un punto")
        if k == "plane" and "helper" in d["on"]:
            raise ValueError("Un plano no tiene un punto: toca una cara")
        m.update(how="corner" if k == "corner" else "mid" if k in ("mid", "edge") and not d.get("round") else "center", on=[d["on"]], say=[d["say"]])
        return m
    m["on"].append(d["on"])
    m["say"].append(d["say"])
    return m


# ------------------------------------------------------------------ lo que se ve
def seen(part: dict, r: dict | None, name, trial: str = "") -> list[dict]:
    """Los auxiliares tal como se pintan. Un plano ocupa un poco más que la pieza."""
    out = []
    box = ((r or {}).get("body") or {}).get("bbox")
    cs = np.array([[box[i][0], box[j][1], box[k][2]] for i in (0, 1) for j in (0, 1) for k in (0, 1)], float) if box else None
    big = float(np.linalg.norm(cs[7] - cs[0])) if box else 60.0
    names = {f["id"]: name(f["id"]) for f in part["features"] if f["type"] == "helper" and not f.get("off")}
    for k, h in ((r or {}).get("helpers") or {}).items():
        if k not in names and k != trial:
            continue
        a = {**h, "id": k, "name": names.get(k) or tr("Nuevo"), "new": k == trial}
        c, n = np.array(h["c"], float), np.array(h.get("n") or (0, 0, 1), float)
        if h["kind"] == "plane":
            x, y = np.array(h["x"], float), np.array(h["y"], float)
            q = np.array([[(p - c) @ x, (p - c) @ y] for p in cs]) if box else np.array([[-30, -30], [30, 30.0]])
            lo, hi = q.min(0) - 0.08 * big, q.max(0) + 0.08 * big
            a["quad"] = [c + x * u + y * v for u, v in ((lo[0], lo[1]), (hi[0], lo[1]), (hi[0], hi[1]), (lo[0], hi[1]))]
        elif h["kind"] == "axis":
            t = (cs - c) @ n if box else np.array([-30.0, 30.0])
            a["line"] = [c + n * (min(t.min(), 0) - 0.12 * big), c + n * (max(t.max(), 0) + 0.12 * big)]
        out.append(a)
    return out


def _spots(c, a: dict) -> list:
    return [*a["quad"], a["quad"][0]] if "quad" in a else a.get("line") or [a["c"], a["c"]]


def at_helper(c, x: float, y: float) -> dict | None:
    """El auxiliar que se toca por su borde, su línea o su cruz."""
    from forms_canvas import GZ, UP
    i = c.layout3d.at(x, y, c.width(), c.height())
    if i is None:
        return None
    a, b, w, h = c._rect(i)
    at, best, most = np.array([x - a, y - b]), None, NEAR
    for g in c.aux:
        if g["new"]:
            continue
        q, ok = GZ.project(c.layout3d.cams[i], w, h, np.array(_spots(c, g), float) @ UP.T)
        if not ok.all():
            continue
        p, v = q[:-1], np.diff(q, axis=0)
        t = np.clip(((at - p) * v).sum(1) / np.maximum((v * v).sum(1), 1e-12), 0, 1)
        d = float(np.min(np.linalg.norm(p + v * t[:, None] - at, axis=1)))
        if d < most:
            best, most = g, d
    return best


def under(c, x: float, y: float) -> dict | None:
    """El plano auxiliar en el que se dibujaría: el elegido, si el cursor cae dentro; si no, el que se toca por su borde. Como una cara: {kind, frame, helper}."""
    on = next((g for g in c.aux if g["id"] in c.aux_on and "quad" in g), None)
    if on:
        ray = c._part_ray(x, y)
        n, o = np.array(on["n"], float), np.array(on["o"], float)
        k = float(ray[1] @ n) if ray else 0.0
        if abs(k) > 1e-6:
            p = ray[0] + ray[1] * float((o - ray[0]) @ n) / k
            q = np.array([[(v - o) @ np.array(on[e], float) for e in "xy"] for v in (*on["quad"], p)])
            if (q[4] >= q[:4].min(0)).all() and (q[4] <= q[:4].max(0)).all():
                return where(on)
    got = at_helper(c, x, y)
    return where(got) if got and "quad" in got else None


def where(g: dict) -> dict | str:
    if "world" in g:
        return g["world"]
    return {"kind": "plane", "helper": g["id"], "frame": {k: list(g[k]) for k in "oxyn"}, "names": [], "center": g["c"]}


def paint(c, p, cam, w, h, line, dot) -> None:
    said = []
    for g in c.aux:
        on = g["id"] in c.aux_on or g["new"]
        col = T.DANGER if g["lost"] else T.TECH
        if "quad" in g:
            q = c._path(cam, w, h, g["quad"], True)
            if q is not None:
                veil = QColor(col)
                veil.setAlpha(58 if on else 26)
                p.setPen(QPen(QColor(col), 2.0 if on else 1.3, Qt.DashLine))
                p.setBrush(veil)
                p.drawPath(QPainterPath(q))
            said.append((g["quad"][2], g["name"], col))
        elif "line" in g:
            line(g["line"], col, 2.4 if on else 1.5, Qt.DashLine)
            said.append((g["line"][1], g["name"], col))
        else:
            q = dot(g["c"], col, 2.0)
            if q is not None:
                x, y = map(float, q)
                p.setPen(QPen(QColor(col), 2.4 if on else 1.8))
                p.drawLine(QPointF(x - 7, y), QPointF(x + 7, y))
                p.drawLine(QPointF(x, y - 7), QPointF(x, y + 7))
            said.append((g["c"], g["name"], col))
    for at, text, col in said if len(said) < 13 else [s for g, s in zip(c.aux, said) if g["id"] in c.aux_on or g["new"]]:
        c._tag(p, cam, w, h, at, text, col)
    d = c._hover.get("aux")
    if d:
        dot(d["p"], T.SNAP, 4.5)
        c._tag(p, cam, w, h, d["p"], d["say"], T.SNAP)


class Pull:
    """La bolita del plano nuevo: tirar de ella cambia la distancia (mismo trato con el lienzo que `forms_relief_card.Grip`)."""

    def __init__(self, canvas, m: dict, g: dict, use):
        self.c, self.m, self.g, self.use = canvas, m, g, use
        self.n, self.d = np.array(g["n"], float), 0.0
        self.at = np.array(g["c"], float)
        self.was = float(m["distance"])

    def _along(self, x, y) -> float | None:
        ray = self.c._part_ray(x, y)
        if not ray:
            return None
        o, u = ray
        k = float(u @ self.n)
        if 1 - k * k < 1e-3:                                   # mirando justo a lo largo: no se sabe cuánto
            return None
        w = self.at - o
        return float(((w @ u) * k - w @ self.n) / (1 - k * k))

    def press(self, x, y) -> bool:
        from forms_canvas import GZ, UP
        i = self.c.layout3d.at(x, y, self.c.width(), self.c.height())
        if i is None:
            return False
        a, b, w, h = self.c._rect(i)
        q, ok = GZ.project(self.c.layout3d.cams[i], w, h, UP @ self.at)
        if not ok[0] or math.hypot(q[0][0] - x + a, q[0][1] - y + b) > 13:
            return False
        self.t0 = self._along(x, y)
        return self.t0 is not None

    def move(self, x, y, free: bool = False) -> None:
        t = self._along(x, y)
        if t is not None:
            v = self.was + t - self.t0
            self.d = (v if free else round(v)) - self.was
            self.c.update()

    def release(self) -> None:
        if abs(self.d) > 1e-6:
            self.use({**self.m, "distance": round(self.was + self.d, 2) + 0.0})

    def over(self, p, cam, w, h, line, dot) -> None:
        a = self.at - self.n * self.was
        now = self.at + self.n * self.d
        line([a, now], RI.STRONG, 1.4)
        if self.d:
            line([q + self.n * self.d for q in (*self.g["quad"], self.g["quad"][0])], T.TECH, 1.6, Qt.DashLine)
        dot(a, RI.STRONG, 3.0)
        dot(now, T.TECH, 6.5)
        self.c._tag(p, cam, w, h, (a + now) / 2, f"{self.was + self.d:.2f}".rstrip("0").rstrip(".").replace(".", ",") + " mm")


# ------------------------------------------------------------------ la tarjeta
def _switch(ui) -> None:
    import forms_prefs as FPR
    b = ui.aux_see = QCheckBox(tr("Ver los auxiliares"))
    b.setChecked(FPR.helpers())
    b.toggled.connect(ui.v.see_helpers)
    ui.p_lay.addWidget(b)


def fill(ui, m: dict) -> None:
    """La del que se va a poner (o a apoyar en otro sitio)."""
    from forms_canvas import MARK as ACCENT
    from forms_hole_card import _field, _seg
    from forms_panels import button, label
    v, lay = ui.v, ui.p_lay
    ui.card, ui.hole_look, ui.hole_ahead = {}, False, lambda _m: None
    use = lambda new: None if ui.hole_look else v.use_aux(new)  # noqa: E731
    edit = m.get("edit", "")
    if not edit:
        _seg(ui, [(k, n, "") for k, n in HE.KINDS.items()], m["what"], lambda k: use(fresh(k)), "Poner")
    if m["what"] == "plane":
        lay.addWidget(label("CÓMO SE APOYA", "fmLbl"))
        g = QButtonGroup(ui.p_lay.parentWidget())
        for k, n, sub in HOWS:
            b = QPushButton(f"{tr(n)}\n{tr(sub)}")
            b.setCheckable(True)
            b.setChecked(k == m["how"])
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(f"QPushButton {{ text-align: left; padding: 6px 12px; background: {T.SURFACE_2}; border: 1px solid {ACCENT if k == m['how'] else T.LINE}; border-radius: 9px; "
                            f"color: {T.TEXT_STRONG if k == m['how'] else T.MUTED}; }}")
            b.clicked.connect(lambda _=0, k=k: use({**fresh("plane", k, edit)}))
            g.addButton(b)
            lay.addWidget(b)
            ui.card["Cómo:" + k] = b
    elif m["what"] == "axis":
        lay.addWidget(label("Por el centro de un agujero, por una arista o por dos puntos."))
    else:
        lay.addWidget(label("Un vértice, la mitad de una arista, el centro de una cara, o escribe dónde."))
    for k, s in enumerate(m["say"]):
        if s:
            lay.addWidget(label(f"✓  {tr(s)}"))
    ask = ASK.get(m["how"], ())
    if not full(m) and m["what"] != "point":
        n = next((i for i in range(len(ask)) if i >= len(m["on"]) or m["on"][i] is None), 0)
        lay.addWidget(label(ask[n], "fmTitle"))
    if m["how"] == "offset":
        _field(ui, "Distancia", m["distance"], lambda x: use({**m, "distance": x}), tip="Hacia fuera de la cara. Con − va hacia dentro")
    elif m["how"] == "tilt":
        _field(ui, "Ángulo", m["angle"], lambda x: use({**m, "angle": x}), tip="Grados")
    elif m["how"] == "front":
        _field(ui, "A lo largo", m["t"], lambda x: use({**m, "t": x}), tip="0 = la punta más cercana a donde has tocado; 1 = la otra; 0,5 = a mitad")
    if m["what"] == "point":
        at = m["on"][0]["at"] if m["how"] == "at" and full(m) else (v.aux_at() or [0.0, 0.0, 0.0])

        def put(i, x):
            new = [round(q, 4) if isinstance(q, float) else q for q in at]
            new[i] = x
            use({**m, "how": "at", "on": [{"at": new}], "say": []})
        for i, a in enumerate("XYZ"):
            _field(ui, a, round(at[i], 4) if isinstance(at[i], float) else at[i], lambda x, i=i: put(i, x))
    bad = v.aux_bad()
    if bad:
        _warn(ui, "", bad)
    _switch(ui)
    lay.addWidget(label("Sirven para apoyarse. No se fabrican ni pesan."))
    row = QWidget()
    h = QHBoxLayout(row)
    h.setContentsMargins(0, 0, 0, 0)
    h.addWidget(button("Cancelar", lambda: v.set_tool("select"), "Esc"), 1)
    words = tr("Apoyarlo aquí") if edit else {"plane": tr("Crear el plano"), "axis": tr("Crear el eje"), "point": tr("Crear el punto")}[m["what"]]
    ui.aux_go = button(words, v.apply, "Intro", True)
    ui.aux_go.setEnabled(bool(v.trial and v.trial["asked"] == m and not bad))
    h.addWidget(ui.aux_go, 2)
    lay.addWidget(row)


def _warn(ui, title: str, text: str):
    from PySide6.QtWidgets import QFrame, QVBoxLayout

    from forms_panels import label
    f = QFrame()
    f.setObjectName("fmWarn")
    lay = QVBoxLayout(f)
    if title:
        lay.addWidget(label(title, "fmTitle"))
    w = label(text)
    w.setStyleSheet(f"color: {T.TEXT_STRONG};")
    lay.addWidget(w)
    ui.p_lay.addWidget(f)
    return lay


def lost_title(v, f: dict) -> str:
    return tr("{} se ha quedado {}").format(v.op_name(f["id"]), tr(LOST.get(f["how"], "sin apoyo")))


def props(ui, f: dict) -> None:
    """La de uno ya puesto."""
    from forms_hole_card import _field
    from forms_panels import button, label
    v, lay = ui.v, ui.p_lay
    ui.card, ui.hole_look, ui.hole_ahead = {}, False, lambda _m: None
    h = v.aux_now(f["id"])

    def put(**k):
        if not ui.hole_look:
            v.change("Cambiar el auxiliar", lambda p: D.get(p, f["id"]).update(k) or f["id"], typed=True)
    ui.aux_lost = []
    if h and h["lost"]:
        hang = [k for k in HE.hang(v.part, f["id"]) if D.get(v.part, k)["type"] != "sketch"]
        box = _warn(ui, lost_title(v, f), tr("Sigue en su último sitio.") + (" " + tr("Lo que cuelga de él, también: ") + ", ".join(v.op_name(k) for k in hang) + "." if hang else ""))
        acts = [("Apoyarlo en otro", lambda: v.hang_again(f["id"])), ("Dejarlo suelto", lambda: v.change("Dejarlo suelto", lambda p: HE.let_go(D.get(p, f["id"])) or f["id"]))]
        if v.s._undo and v.s._undo[-1][0] == "Borrar":
            acts.append(("Deshacer el borrado", v.undo))
        for t, fn in acts:
            ui.aux_lost.append(button(t, fn))
            box.addWidget(ui.aux_lost[-1])
    elif f["how"] == "fixed":
        lay.addWidget(label("Suelto: no sigue a la pieza."))
    else:
        lay.addWidget(label("Va con la pieza: si cambia, la sigue."))
    if f["how"] == "offset":
        _field(ui, "Distancia", f["distance"], lambda x: put(distance=x))
    elif f["how"] == "tilt":
        _field(ui, "Ángulo", f["angle"], lambda x: put(angle=x), tip="Grados")
    elif f["how"] == "front":
        _field(ui, "A lo largo", f["t"], lambda x: put(t=x), tip="De 0 (una punta) a 1 (la otra)")
    elif f["how"] == "at":
        for i, a in enumerate("XYZ"):
            _field(ui, a, f["on"][0]["at"][i], lambda x, i=i: put(on=[{"at": [x if k == i else q for k, q in enumerate(f["on"][0]["at"])]}]))
    if f["what"] == "plane":
        lay.addWidget(label("Con él elegido, lo que dibujes va en él. También sirve de espejo en «Simetría»."))
    elif f["what"] == "axis":
        lay.addWidget(label("Sirve de eje en «Revolución» y en los patrones."))
    _switch(ui)


def note(v, f: dict) -> str:
    """Lo que se dice a la derecha en el árbol."""
    h = v.aux_now(f["id"])
    if h and h["lost"]:
        return tr("sin apoyo")
    w = v.ui.worth
    if f["how"] == "offset":
        return tr("a {} mm").format(w(f["distance"]))
    if f["how"] == "tilt":
        return w(f["angle"]) + "°"
    if f["how"] == "at":
        return " · ".join(f"{a} {w(x)}" for a, x in zip("XYZ", f["on"][0]["at"]))
    return tr({"three": "por tres puntos", "middle": "a mitad", "front": "de frente", "two": "por dos puntos", "edge": "por una arista", "hole": "centro redondo", "corner": "vértice", "mid": "mitad de arista",
               "center": "centro", "fixed": "suelto"}[f["how"]])


class HelperMixin:
    """Lo de los auxiliares en `forms_view.FormsView`."""
    aux: dict = fresh()

    def aux_now(self, fid: str) -> dict | None:
        return ((self.s.result or {}).get("helpers") or {}).get(fid)

    def aux_at(self) -> list | None:
        """Dónde cae el que se está probando."""
        t = self.trial if self.trial and self.trial.get("asked") == self.aux else None
        h = ((t or {}).get("helpers") or {}).get(t["trial"]) if t else None
        return h["c"] if h else None

    def aux_bad(self) -> str:
        t = self.trial if self.trial and self.trial.get("asked") == self.aux else None
        if not t:
            return ""
        h = (t.get("helpers") or {}).get(t["trial"])
        if h and h["lost"]:
            return tr("Eso se hizo después que el auxiliar, y no puede sostenerlo. Toca algo de antes")
        return self.trial_bad()

    def see_helpers(self, on: bool) -> None:
        import forms_prefs as FPR
        FPR.set_helpers(on)
        self._show()

    def show_helpers(self, now: dict | None) -> None:
        """Lo que se pinta en el lienzo. Sin cuerpo aún, también."""
        import forms_prefs as FPR
        r = {**(self.s.result or {}), "body": (self.s.shown or {}).get("body")}
        trial = ""
        if self.tool == TOOL and self.trial:
            r, trial = self.trial, self.trial["trial"]
        self.v.aux = seen(self.part, r, self.op_name, trial) if FPR.helpers() or self.tool == TOOL else []
        if self.tool == "sketch" and not (self.s.shown or {}).get("body"):        # la pieza vacía: los tres planos de siempre
            import forms_sketch_start as ST
            self.v.aux = [*self.v.aux, *ST.world()]
        self.v.aux_on = set(self.chosen_ops())
        g = next((g for g in self.v.aux if g["new"] and "quad" in g), None)
        if self.tool == TOOL:
            ok = g and self.trial["asked"] == self.aux and self.aux["how"] == "offset" and isinstance(self.aux["distance"], (int, float))
            self.v.stamp = Pull(self.v, self.aux, g, self.use_aux) if ok else None

    def use_aux(self, m: dict) -> None:
        self.aux, self.trial = m, None
        self.preview()

    def tap_aux(self, d: dict | None) -> None:
        self.use_aux(tap(self.aux, d))

    def _try_aux(self) -> None:
        if self.busy:
            QTimer.singleShot(100, self, self.preview)
            return
        m = self.aux
        if not full(m):
            self.trial = None
            return self._show()
        if self.trial and self.trial["asked"] == m:
            return self.changed.emit()

        def end(r, err):
            if self.tool != TOOL:
                return
            if self.aux != m:
                return self.preview()
            if r:
                self.trial = {**r, "asked": m, "doc": self.s.doc}
            self._show()
            if err:
                self.ui.say(claro(err))
        self.work(lambda: self.s.trial(lambda p: self._put_aux(p, m)), end)

    @staticmethod
    def _put_aux(p: dict, m: dict) -> str:
        fid = m.get("edit", "")
        if not fid:
            return D.add(p, "helper", **data(m))
        f = D.get(p, fid)
        for k in ("distance", "angle", "t", "from"):
            f.pop(k, None)
        f.update(data(m))
        return fid

    def make_aux(self) -> None:
        m = self.aux
        if not full(m):
            raise ValueError("Toca antes dónde se apoya")
        if self.trial is None or self.trial["asked"] != m or self.aux_bad():
            raise ValueError(self.aux_bad() or "Espera un momento: aún está calculando")
        self.change("Apoyar el auxiliar" if m.get("edit") else HE.KINDS[m["what"]] + " auxiliar", lambda p: self._put_aux(p, m), then=lambda: self._made_aux())

    def _made_aux(self) -> None:
        fid = self.sel
        self.set_tool("select")
        self.select(fid)

    def hang_again(self, fid: str) -> None:
        f = D.get(self.part, fid)
        self.set_tool(TOOL)
        self.use_aux(fresh(f["what"], "" if f["how"] == "fixed" else f["how"], fid))

    def newly_lost(self, before: dict) -> list[str]:
        """Los que han perdido su apoyo con el último cambio."""
        now = (self.s.result or {}).get("helpers") or {}
        return [k for k, h in now.items() if h["lost"] and not before.get(k, {}).get("lost")]


def flip(sketch: dict) -> bool:
    """Un croquis entero de la pieza ↔ auxiliar (tecla Q). Devuelve si ha quedado auxiliar."""
    es = [e for e in sketch["entities"] if e["type"] != "point"] or sketch["entities"]
    on = not all(e.get("construction") for e in es)
    for e in sketch["entities"]:
        if on:
            e["construction"] = True
        else:
            e.pop("construction", None)
    return on


def only_lines(f: dict) -> bool:
    """¿Es un croquis solo de líneas auxiliares?"""
    es = [e for e in f["sketch"]["entities"] if e["type"] != "point"] if f["type"] == "sketch" else []
    return bool(es) and all(e.get("construction") for e in es)


def crossings(lines: list) -> list[tuple[float, float]]:
    """Dónde se cruzan entre sí unas líneas en puntos (2D): para que el imán se pegue al cruce."""
    segs = [(np.array(ln[:-1], float), np.diff(np.array(ln, float), axis=0)) for ln in lines if len(ln) > 1]
    out = []
    for i, (p, u) in enumerate(segs):
        for q, w in segs[i + 1:]:
            d = u[:, None, 0] * w[None, :, 1] - u[:, None, 1] * w[None, :, 0]
            r = q[None] - p[:, None]
            with np.errstate(divide="ignore", invalid="ignore"):
                t, s = (r[..., 0] * w[None, :, 1] - r[..., 1] * w[None, :, 0]) / d, (r[..., 0] * u[:, None, 1] - r[..., 1] * u[:, None, 0]) / d
            for a, b in zip(*np.nonzero((np.abs(d) > 1e-12) & (t >= -1e-9) & (t <= 1 + 1e-9) & (s >= -1e-9) & (s <= 1 + 1e-9))):
                out.append(tuple(np.round(p[a] + u[a] * t[a, b], 6)))
    return out[:400]
