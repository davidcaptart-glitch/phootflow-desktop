"""FORMS: entrar en un croquis y salir de él (D-514).

«Croquis» (o una tecla de dibujo) pide dónde: una cara plana, un plano auxiliar, el suelo, el frente o el lado, o cualquiera de ellos separado unos milímetros.
Al elegirlo se crea el croquis, la vista se pone de frente y sin perspectiva, y al salir vuelve a donde estaba. Lo de dentro es de `forms_sketch_card`.
"""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QTimer

import forms_helper_card as AX
import settings_link as SL
import theme as T
from forms import doc as D
from forms import gestures as G
from forms import params as PA
from sketch2d import model as M
from textos import claro

tr = SL.tr
TOOL = "sketch"
PLANES = {"pl_xy": ("XY", "Suelo", "El plano horizontal"), "pl_xz": ("XZ", "Frente", "El plano que ves de cara"), "pl_yz": ("YZ", "Lado", "El plano de perfil")}
NAMES = {p: n for p, n, _t in PLANES.values()}
BACK = ("bend", "fold", "sweep", "loft", "revolve")          # las que piden un dibujo: al salir del croquis, se vuelve a ellas
FAR = 100.0                                                  # mm de los planos que se ven con la pieza vacía


# ---------------------------------------------------------------------------------------------- en el lienzo
def world() -> list[dict]:
    """Los tres planos de siempre, como un rincón: así ninguno tapa a otro. Solo con la pieza vacía."""
    out = []
    for k, (u, v) in (("XY", (1, -1)), ("XZ", (1, 1)), ("YZ", (-1, 1))):
        f = {e: np.array(w, float) for e, w in G.WORLD[k].items()}
        x, y = f["x"] * u * FAR, f["y"] * v * FAR
        out.append({"id": k, "world": k, "kind": "plane", "name": tr(NAMES[k]), "new": False, "lost": False, **f, "c": f["o"] + (x + y) / 2, "quad": [f["o"], f["o"] + x, f["o"] + x + y, f["o"] + y]})
    return out


def world_at(c, x: float, y: float) -> str:
    """Cuál de los tres se toca: el que está más cerca de quien mira. «» = ninguno."""
    ray, best, most = c._part_ray(x, y), "", np.inf
    for g in c.aux if ray else ():
        if "world" not in g:
            continue
        o, u = (np.asarray(q, float) for q in ray)
        k = float(u @ g["n"])
        if abs(k) < 1e-6:
            continue
        t = float((g["o"] - o) @ g["n"]) / k
        p = o + u * t
        lo, hi = np.min(g["quad"], 0) - 1e-6, np.max(g["quad"], 0) + 1e-6
        if (p >= lo).all() and (p <= hi).all() and t < most - 1e-6:
            best, most = g["world"], t
    return best


def upright(frame: dict) -> np.ndarray:
    """Los ejes de la vista de frente a un plano: derecha, arriba y hacia quien mira. De los cuatro giros, el que deja lo de arriba arriba."""
    x, y, n = (np.array(frame[k], float) for k in "xyn")
    u, v = max(((x, y), (y, -x), (-x, -y), (-y, x)), key=lambda q: 10 * q[1][2] + q[0][0] + q[1][1] + 0.5 * q[0][1])
    return np.array([u, v, n])


# ---------------------------------------------------------------------------------------------- el panel
def fill(ui) -> None:
    """Dónde va el croquis: los tres planos, los auxiliares de la pieza y a qué distancia."""
    from forms_hole_card import _field
    from forms_panels import label
    v, k = ui.v, ui.v.skn or {}
    if k.get("put"):                                         # colocando una copia, o cambiando uno de sitio
        import forms_sketch_place as SPL
        return SPL.fill(ui)
    p, ui.card = ui.p_lay, {}
    p.addWidget(label("CROQUIS NUEVO", "fmLbl"))
    p.addWidget(label("Toca una cara plana de la pieza, o elige un plano.", "fmBody"))
    planes(ui, v.enter_sketch)
    _field(ui, "Separado", k.get("off", 0), lambda x: v.sketch_off(x), tip="Milímetros desde la cara o el plano que elijas, hacia fuera. Con − va hacia dentro")
    p.addWidget(label("La vista se pone de frente para dibujar. Al salir, vuelve a como está ahora.", "fmHint"))


def planes(ui, take) -> None:
    """Los tres planos y los auxiliares de la pieza, en botones: `take(dónde)`."""
    from forms_panels import button
    from PySide6.QtWidgets import QHBoxLayout, QWidget
    v, p = ui.v, ui.p_lay
    box = QWidget()
    h = QHBoxLayout(box)
    h.setContentsMargins(0, 0, 0, 0)
    ui.plane_btn = {}
    for t, (w, name, tip) in PLANES.items():
        ui.plane_btn[t] = button(name, lambda w=w: take(w), tip)
        h.addWidget(ui.plane_btn[t])
    p.addWidget(box)
    for g in AX.seen(v.part, {**(v.s.result or {}), "body": (v.s.shown or {}).get("body")}, v.op_name):
        if g["kind"] == "plane" and not g["lost"]:
            ui.plane_btn[g["id"]] = button(g["name"], lambda g=g: take(AX.where(g)), "Un plano auxiliar de esta pieza")
            p.addWidget(ui.plane_btn[g["id"]])


# ---------------------------------------------------------------------------------------------- la ventana
class StartMixin:
    skn: dict | None = None                                  # lo que se sabe del croquis que se va a hacer: {draw, back, off}
    _asking = False

    def begin_sketch(self, draw: str = "") -> None:
        """«Croquis», o una tecla de dibujo: a elegir dónde. Con una cara plana o un plano ya elegidos, directamente ahí."""
        on = self._sketch_place() if self.has_engine else None
        back = self.tool if self.tool in BACK else (self.skn or {}).get("back", "") if self.tool == TOOL else ""
        self.skn, self._asking = {"draw": draw, "back": back, "off": 0}, True
        try:
            self.set_tool(TOOL)
        finally:
            self._asking = False
        if self.tool != TOOL:                                # falta el motor
            self.skn = None
        elif on is not None:
            self.enter_sketch(on)
        else:
            self._show()
            self.ui.say(tr("Toca una cara plana, o elige un plano: Suelo, Frente o Lado"))

    def _sketch_place(self):
        """La cara plana o el plano auxiliar que ya está elegido; None si no hay uno solo."""
        faces = self.v.chosen_faces()
        if len(faces) == 1 and faces[0]["kind"] == "plane" and faces[0].get("ref"):
            return faces[0]
        f = self.feature()
        g = next((g for g in self.v.aux if f and g["id"] == f["id"] and "quad" in g and not g["lost"]), None)
        return AX.where(g) if g else None

    def sketch_off(self, x) -> None:
        if self.skn is not None:
            self.skn["off"] = x

    def enter_sketch(self, where) -> bool:
        """Crea el croquis en ese sitio y entra en él. `where` = «XY», «XZ», «YZ», una cara plana o un plano auxiliar."""
        k = self.skn or {"draw": "", "back": "", "off": 0}
        try:
            off = PA.number(k["off"], self._vals())
            plane = G._plane(where)
        except ValueError as e:                              # `ParamError` y `GestureError` también lo son
            self.ui.say(claro(e))
            return False
        n = len(self.s._undo)

        def go(p):
            pl = plane
            if off:
                h = D.add(p, "helper", what="plane", how="offset", on=[pl], distance=k["off"])
                pl = {"helper": h}
            return D.add(p, "sketch", plane=pl, sketch=M.new_sketch())
        return self.change("Croquis", go, then=lambda: self.open_sketch(self.sel, n, k["draw"], k["back"]))

    # --- la vista
    def _sketch_cam(self):
        lay = self.v.layout3d
        return lay.cams[self.skt["pane"]] if self.skt and "pane" in self.skt else lay.cams[lay.active]

    def sketch_front(self) -> bool:
        """«De frente»: el croquis abierto, en plano. False si no hay ninguno."""
        if self.skt is None or self.v.open is None:
            return False
        from forms_canvas import UP
        cam = self._sketch_cam()
        cam.view, cam.ortho = "sketch", True
        cam._aim(upright(self.v.open.frame) @ UP.T)
        self.v.fit(self.skt["pane"])
        self.ui._camera()
        self.v.cameraChanged.emit(self.skt["pane"])
        self.ui._views()
        return True

    def _sketch_look(self) -> None:
        """Al entrar: se guarda cómo se estaba mirando y se pone de frente."""
        lay = self.v.layout3d
        self.skt["pane"] = lay.active
        self.skt["cam"] = lay.cams[lay.active].state()
        self.skt["first"] = not (self.s.shown or {}).get("body")
        self.sketch_front()

    def _sketch_look_back(self, k: dict) -> None:
        """Al salir: como se estaba mirando. Si es otro documento, manda el suyo."""
        if "cam" not in k or k["doc"] != self.s.doc["id"]:
            return
        self.v.layout3d.cams[k["pane"]].restore(k["cam"])
        if k["first"]:                                       # no había pieza que mirar: que se vea lo dibujado
            QTimer.singleShot(0, self.ui, lambda: self.skt or self.v.fit(k["pane"]))
        self.v.cameraChanged.emit(k["pane"])
        self.v.update()
        self.ui._views()
