"""Los engranajes en un ensamblaje (D-513): cada rueda es una pieza con su nombre, unidas con «Engrane». La tarjeta es la de una pieza (`forms_gear_card.fill`); aquí, lo que
hace en un ensamblaje, cómo se ve antes de hacerla y cómo se gira. Las cuentas, en `forms.gear_asm` y `forms.gearing`."""
from __future__ import annotations

import copy
import math

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPen

import forms_gear_card as GA
import settings_link as SL
import render_icons as RI
import theme as T
from forms import assembly as A
from forms import gear_asm as GM
from forms import gear_pair as GP
from forms import gearing as GG
from forms import params as PA
from textos import claro

tr = SL.tr
TOOL = "gears"                                                 # la tarjeta; «gear» es la unión entre dos ruedas que ya están
SAY = "Los dientes de una en los huecos de la otra: quedan a su distancia, en el mismo plano, y giran juntas."


def round_line(s: dict) -> list[np.ndarray]:
    """Lo que se dibuja de una rueda que aún no existe, en sus ejes (origen, x, y, eje): el contorno de los dientes o sus dos bordes."""
    if "outline" in s:
        q = [p for e in s["outline"] for p in e["p"][:-1]]
        q = np.array(q + q[:1], float)
        return [np.column_stack([q, np.full(len(q), z)]) for z in (0.0, s["width"])]
    r = GP.outside(s) / 2
    t = np.linspace(0, math.tau, 73)
    return [np.column_stack([r * np.cos(t), r * np.sin(t), np.full(73, z)]) for z in (0.0, s["width"])]


class Layer:
    """La pareja que se está haciendo, dibujada donde quedará, con la distancia entre ejes."""

    def __init__(self, canvas, seen: list[dict]):
        self.c, self.seen = canvas, seen

    @staticmethod
    def _lines(s: dict) -> list[np.ndarray]:
        o, x, n = (np.array(s[k], float) for k in "oxn")
        return [ln @ np.array([x, np.cross(n, x), n]) + o for ln in round_line(s)]

    def box(self) -> np.ndarray | None:
        pts = [ln for s in self.seen for ln in self._lines(s)]
        return np.vstack(pts) if pts else None

    def over(self, p, cam, w, h) -> None:
        from forms_canvas import MARK as ACCENT
        for s in self.seen:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(RI.STRONG if s["new"] else ACCENT), 1.6, Qt.DashLine if s["new"] else Qt.SolidLine))
            for ln in self._lines(s):
                q = self.c._path(cam, w, h, ln)
                if q is not None:
                    p.drawPath(q)
        if len(self.seen) == 2 and (two := GP.axle(*self.seen)):
            q0, q1 = (self.c._at(cam, w, h, q) for q in two)
            if q0 is not None and q1 is not None:
                p.setPen(QPen(QColor(RI.STRONG), 2.0, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(q0, q1)
                self.c._tag(p, cam, w, h, (two[0] + two[1]) / 2, f"{tr('Al eje' if self.seen[1]['gear'] == 'rack' else 'Entre ejes')} {GP.num(self.seen[1]['centers'])} mm", ACCENT)


class GearMixin(GA.GearMixin):
    """Lo de los engranajes en `forms_assembly_view.AssemblyView`. Una rueda se nombra «copia/operación»."""
    gr: dict = {"m": GP.fresh(), "edit": []}

    gear_place = "Se hacen dos piezas, una por rueda, al lado de lo que ya hay. Luego llévalas a su sitio: siguen encajadas."

    # --- lo que hay
    def _gear_vals(self) -> dict:
        try:
            return PA.resolve(self.doc["params"])
        except PA.ParamError:
            return {}

    def gear_solved(self) -> dict:
        """{copia/operación: rueda resuelta} de todo el ensamblaje."""
        out = {}
        for c in self.doc["copies"]:
            for g in GG.gears_of(self.got["recipes"].get(c["part"]) or {"features": []}):
                try:
                    out[f"{c['id']}/{g}"] = self.a.wheel(self.doc, c["part"], g)
                except ValueError:
                    continue
        return out

    def gear_kind(self, k: str) -> str:
        return self.gear_solved()[k]["gear"]

    def gear_name(self, k: str) -> str:
        return "«" + self.names[k.split("/")[0]] + "»"

    def is_wheel(self, cid: str) -> bool:
        return any(k.startswith(cid + "/") for k in self.gear_solved())

    def gear_own(self) -> list[str]:
        return []

    def gear_ready(self) -> bool:
        return not self.gear_bad()

    def gear_bad(self) -> str:
        m = self.gr["m"]
        try:
            mate = self.gear_solved().get(m["with"]) if m["with"] else None
            if m["with"] and mate is None:
                return "Esa rueda tiene un fallo: arréglala antes"
            GP.look(m, self._gear_vals(), mate)
        except (ValueError, KeyError) as e:
            return claro(e)
        return ""

    # --- la tarjeta
    def begin_gears(self, m: dict | None = None, jid: str = "") -> None:
        one = next((k for k in self.gear_solved() if self.sel and k.split("/")[0] == self.sel[0]), "") if m is None else ""
        self.gr = {"m": m or GP.fresh(), "edit": [jid] * bool(jid)}
        if one and GP.fits(self.gear_kind(one)):               # con una rueda elegida, lo normal es querer otra que engrane con ella
            k = GP.fits(self.gear_kind(one))[0]
            self.gr["m"] = {**GP.to_kind(self.gr["m"], k), "with": one}

    def open_gears(self, jid: str) -> None:
        """«Cambiar…» en una unión «Engrane»."""
        try:
            m = GM.of(self.doc, self.a.folder, jid)
        except (ValueError, KeyError) as e:
            self.ui.say(claro(e))
            return
        self.set_tool(TOOL)
        self.gr = {"m": m, "edit": [jid]}
        self.use_gear(m)

    def use_gear(self, m: dict) -> None:
        self.gr = {**self.gr, "m": m}
        self.marks()
        self.changed.emit()

    def gear_with(self, k: str) -> None:
        m = {**self.gr["m"], "alone": k == "one", "with": "" if k == "one" else k}
        if m["with"] and m["kind"] not in (can := GP.fits(self.gear_kind(k))):
            if not can:
                raise ValueError("Con esa pieza no engrana ninguna otra")
            m = {**GP.to_kind(m, can[0]), "with": k}
        self.use_gear(m)

    def tap_wheel(self, cid: str) -> None:
        """Un toque en una pieza con la tarjeta abierta: la nueva engrana con ella."""
        k = next((k for k in self.gear_solved() if k.split("/")[0] == cid), "")
        if not k:
            raise ValueError("Esa pieza no es una rueda: toca un engranaje, o deja «Una pareja nueva»")
        if not self.gr["edit"]:
            self.gear_with(k)

    # --- cómo quedará
    def _beyond(self) -> list[float]:
        """Dónde va el eje de la primera: a la derecha de todo lo que hay."""
        far = None
        for it in self.v.items.values():
            lo, hi = np.array(it["shown"].result["body"]["bbox"], float)
            q = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]) @ it["m"][:3, :3].T + it["m"][:3, 3]
            far = max(q[:, 0].max(), -1e9 if far is None else far)
        if far is None:
            return [0.0, 0.0, 0.0]
        m = GM._nums({**self.gr["m"], "center": [0.0, 0.0]}, self._gear_vals())
        left = min(float((np.array(g["o"]) @ np.eye(3)[0]) - (GP.outside(s) / 2 if "tooth" in s or "size" in s else 0.0)) for g, s in self._new(m))
        return [round(float(far) + 10 - left, 3), 0.0, 0.0]

    @staticmethod
    def _new(m: dict) -> list[tuple[dict, dict]]:
        p = GM._temp(m)
        at, all_ = GM.spots(p), GP.solved(p)
        return [(at[k], all_[k]) for k in at]

    def gear_seen(self) -> list[dict]:
        """Las ruedas de la tarjeta, donde quedarán: {o, x, n, new} y lo resuelto de cada una."""
        m = self.gr["m"]
        if self.gear_bad() or self.gr["edit"]:
            return []
        num = GM._nums(m, self._gear_vals())
        if m["with"]:
            cid, gid = m["with"].split("/")
            f, s, M, _side = GM.place_to(self.doc, self.a.folder, num, {"copy": cid, "gear": gid})
            t = self.gear_solved()[m["with"]]
            H = np.array(A.item(self.doc, "copies", cid)["m"], float).reshape(3, 4)
            two = self.gear_look()[-1]
            put = lambda M, q, new: {"o": M[:, :3] @ np.array(q["frame"][0]) + M[:, 3], "x": M[:, :3] @ np.array(q["frame"][1]), "n": M[:, :3] @ np.array(q["frame"][2]), "new": new}  # noqa: E731
            return [{**t, **put(H, t, False)}, {**s, "centers": two["centers"], **put(M, s, True)}]
        o = self._beyond()
        return [{**s, **g, "o": np.array(g["o"], float) + o, "new": True} for g, s in self._new({**num, "center": [0.0, 0.0]})]

    def gear_marks(self) -> None:
        """La capa de la tarjeta y qué ruedas se pueden girar, en el lienzo."""
        v = self.v
        try:
            v.stamp = Layer(v, self.gear_seen()) if self.tool == TOOL else None
        except (ValueError, KeyError):
            v.stamp = None
        v.spin = {}
        if self.tool in ("move", "rotate") and len(self.sel) == 1:
            try:
                t = self.a.train(self.doc)
                if self.sel[0] in t.copies and t.is_rack(self.sel[0]) == (self.tool == "move"):
                    v.spin = {"copy": self.sel[0], "frame": t.axis(self.sel[0]), "turn": t.turn}
            except (ValueError, StopIteration):
                pass

    # --- hacer
    def apply(self) -> None:
        self.make_gears()

    def make_gears(self) -> None:
        m, jid, bad, vals = copy.deepcopy(self.gr["m"]), (self.gr["edit"] or [""])[0], self.gear_bad(), self._gear_vals()
        if bad:
            raise ValueError(bad)
        at, was, first = self._beyond() if not jid else None, {c["id"] for c in self.doc["copies"]}, not self.doc["copies"]

        def go(a):
            def put(d):
                if jid:
                    return GM.change(self.engine, self.cfg, d, a.folder, jid, m, vals)
                if m["with"]:
                    cid, gid = m["with"].split("/")
                    return GM.add_to(self.cfg, d, a.folder, m, {"copy": cid, "gear": gid}, vals)
                return GM.add_pair(self.cfg, d, a.folder, m, vals, at)
            a.change("Cambiar los engranajes" if jid else "Engranajes", put)

        def then(_o):
            self.set_tool("select")
            new = [c["id"] for c in self.doc["copies"] if c["id"] not in was]
            self.select(new[-1:], jid)
            if not jid:
                self.ui.fit()
        self.do("Cambiar los engranajes" if jid else "Engranajes", go, then, refit=first, text="Haciendo los dientes…")

    def bring_gears(self, part: dict, at: dict, common: dict, only=None, host: str = "") -> None:
        """Las ruedas de una pieza de FORMS, cada una por su lado; `host` = la pieza guardada que las lleva al lado (con `only`, solo esas salen)."""
        def go(a):
            def put(d):
                cid = A.add_form(self.cfg, d, a.folder, host) if host else ""
                return GM.bring(self.cfg, d, a.folder, part, at, common, only, cid, True)
            return a.change("Engranajes", put)
        self.do("Engranajes", go, lambda _o: self.set_tool("select"), refit=True, text="Haciendo los dientes…")

    # --- girar
    def turned(self, d: dict) -> None:
        cid, much = d["copy"], d["turn"]

        def go(a):
            if d["again"] and a._undo and a._undo[-1][0] == "Girar":
                a.undo()
            a.turn(cid, much)
        if not self.do("Girar", go):
            self._show()


def wheel_ends(a: A.Assembly, one: str, two: str) -> tuple[dict, dict]:
    """Los dos engranajes que engranan entre esas dos copias. `ValueError` dice por qué no."""
    why = ""
    d = a.doc
    of = {c: GG.gears_of(A.recipe(d, a.folder, A.item(d, "copies", c)["part"])["part"]) for c in (one, two)}
    for x, y in ((one, two), (two, one)):
        for g in of[x]:
            for h in of[y]:
                try:
                    GG.mesh(a.wheel(d, A.item(d, "copies", x)["part"], g), a.wheel(d, A.item(d, "copies", y)["part"], h))
                    return {"copy": x, "gear": g}, {"copy": y, "gear": h}
                except ValueError as e:
                    why = why if why and "entre sí" in str(e) else str(e)
    raise ValueError(why or "Las dos piezas tienen que ser engranajes")
