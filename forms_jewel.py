"""«Diseño libre» de Joyería en la ventana de FORMS (D-539): añadir formas y copias de otros diseños, y engastar piedras tocando la joya.

Es la misma ventana y el mismo motor: aquí está lo que se elige, lo que se prueba sin cambiar la receta, lo que se arrastra encima de la pieza y cómo se ve la joya con
su metal y sus piedras. Los paneles, en `forms_jewel_ui`; las operaciones, `forms.stick` y `forms.gems`.
"""
from __future__ import annotations

import copy
import math
import threading

import numpy as np
from PySide6.QtCore import QTimer

import forms_gem_card as GC
import settings_link as SL
import theme as T
from forms import doc as D
from forms import gems as GM
from forms import stick as SK
from forms import stick_copy as SC
from jewelry import look as LK
from jewelry import stones as ST
from textos import claro

tr = SL.tr
ADD, STONE = "jadd", "jstone"
TOOLS = (ADD, STONE)
TITLE = {ADD: "Añadir", STONE: "Piedra"}
HINT = {ADD: "Arrástralo a la joya: se pega a la superficie", STONE: "Toca la joya donde la quieras: se engasta sola"}
EXPOSURE = -0.85                                               # la luz «Joyería» en la ventana de FORMS
SECONDS = 150.0                                                # un pavé entero puede pasar del minuto
MANY = {"one": 3.0, "row": 1.5, "round": 1.3, "zone": 1.4}     # cuántas → mm de partida
ZONE = (12.0, 6.0)                                             # mm de largo y de ancho al tocar


# ------------------------------------------------------------------ lo elegido
def fresh(tool: str) -> dict:
    if tool == ADD:
        return {"tool": ADD, "edit": "", "spot": None, **SK.START, "round": False, "file": "", "name": "", "source": None, "notes": []}
    return {"tool": STONE, "edit": "", "spot": None, "many": "one", "about": None, "cut": "brilliant", "gem": "diamond", "hold": "prongs", "w": MANY["one"], "w2": None, "gap": 0.13,
            "count": 1, "both": False, "turn": False, "stone": None, "long": None, "zone": list(ZONE)}


def of(f: dict) -> dict | None:
    """Lo de una operación ya puesta; None si no se cambia desde aquí."""
    if f["type"] == "stick":
        return {**fresh(ADD), **{k: copy.deepcopy(f[k]) for k in (*SK.START, "round", "file", "name", "source") if f.get(k) is not None}, "edit": f["id"],
                "spot": {"ref": f["face"], "p": f["p"], "d": f["d"], "face": None}}
    if f["type"] != "gems" or f.get("loop"):
        return None
    s = f.get("spread") or {}
    many = {"round": "round", "about": "round", "zone": "zone"}.get(s.get("kind")) or ("one" if f.get("count", 1) == 1 and not f.get("both") else "row")
    return {**fresh(STONE), **{k: copy.deepcopy(f[k]) for k in ("gem", "hold", "w", "w2", "gap", "count", "both", "turn", "stone", "long") if f.get(k) is not None}, "cut": f.get("cut") or "brilliant",
            "many": many, "about": s.get("gem", "") if s.get("kind") == "about" else None, "zone": [s["long"], s["wide"]] if many == "zone" else list(ZONE), "edit": f["id"],
            "spot": {"ref": f.get("face") or {}, "p": f["start"], "d": f["d"], "face": None}}


def way(m: dict, gems: list[dict]) -> list[float]:
    """Hacia dónde sigue: la que ya tenía, o alrededor de la joya y alejándose de la piedra más cercana."""
    s = m["spot"]
    return list(s["d"]) if s.get("face") is None else GC.follow(s["face"], s["p"], gems)


def op(m: dict, gems: list[dict]) -> tuple[str, dict]:
    """(tipo de operación, sus datos) de lo elegido."""
    s = m["spot"]
    at = {"face": copy.deepcopy(s["ref"]), "d": way(m, gems)}
    if m["tool"] == ADD:
        own = {k: copy.deepcopy(m[k]) for k in ("file", "name", "source")} if m["shape"] == "own" else {}
        return "stick", {**at, "p": list(s["p"]), **{k: m[k] for k in SK.START}, "round": bool(m["round"]), **own}
    kind = {"round": {"kind": "about", "gem": m["about"]} if m["about"] is not None else {"kind": "round"}, "zone": {"kind": "zone", "long": m["zone"][0], "wide": m["zone"][1]}}.get(m["many"])
    base = ST.clean({"cut": m["cut"], "w": 1.0})
    return "gems", {**at, "start": list(s["p"]), "count": m["count"] if m["many"] == "row" else 1, "both": bool(m["both"]) and m["many"] == "row", "w": m["w"],
                    "w2": m["w2"] if m["many"] == "row" else None, "gap": m["gap"], "hold": m["hold"], "gem": m["gem"], "cut": m["cut"], "turn": bool(m["turn"]), "spread": kind, "long": m["long"],
                    "stone": m["stone"] or {k: base[k] for k in ("table", "crown", "pavilion", "girdle")}}


def rail_ok(m: dict) -> bool:
    """El carril es para una fila o la vuelta entera del aro."""
    return m["many"] == "row" or m["many"] == "round" and m["about"] is None


def change(m: dict, **k) -> dict:
    """`m` con eso cambiado, y lo que va con ello: las medidas de partida de cada reparto y un engaste que valga ahí."""
    new = {**m, **k}
    if m["tool"] == ADD:
        if k.get("shape") and k["shape"] != m["shape"]:
            new["notes"] = k.get("notes", [])
            if k["shape"] == "rope":
                new.update(count=1, both=False)
        if new["sink"] >= new["size"]:
            new["sink"] = round(new["size"] * 0.5, 2)
        return new
    if "many" in k and k["many"] != m["many"]:
        if m["w"] == MANY[m["many"]]:
            new["w"] = MANY[k["many"]]
        if m["many"] == "one" and m["hold"] == "prongs":
            new["hold"] = "beads"
        elif k["many"] == "one" and m["hold"] in ("beads", "rail"):
            new["hold"] = "prongs"
        new["count"] = max(4, m["count"]) if k["many"] == "row" else 1
        if k["many"] != "round":
            new["about"] = None
    if "cut" in k and k["cut"] != m["cut"]:
        new.update(stone=None, long=None)
    if "w" in k:
        new["w2"] = None
    if new["hold"] == "rail" and not rail_ok(new):
        new["hold"] = "beads"
    if new["cut"] == "cabochon" and new["hold"] == "beads" and new["many"] == "one":
        new["hold"] = "bezel"
    return new


def carats(got: dict) -> float | None:
    """Los quilates de esas piedras, calculados por su medida; None si no se sabe de alguna."""
    out = 0.0
    for a in got["at"]:
        cut = a.get("cut") or "brilliant"
        c = ST.carats({"cut": cut, "gem": got["gem"], "w": a["w"], **({} if cut == "brilliant" else {"l": a.get("l", a["w"])}), **{k: v for k, v in got["stone"].items() if k in GM.ROUND}})
        if c is None:
            return None
        out += sum(c) / 2
    return out


# ------------------------------------------------------------------ verla de metal
class Look:
    """La joya, con su metal y sus piedras y la luz «Joyería», en el visor de FORMS."""

    def __init__(self, metal: str):
        self.metal = metal

    EXPOSURE = EXPOSURE

    @staticmethod
    def backdrop(viewer) -> None:
        """El fondo de la lámina: algo más oscuro que el de FORMS de noche, para que brille el metal."""
        viewer.set_option("bg", T.either("#25262B", "VIEW3D"))

    @staticmethod
    def stone(sc: dict, i: int, g: dict) -> None:
        """Una piedra, con su talla y su material de RENDER."""
        from forms import gestures as G
        from render3d import scene as SCN
        pos, nrm, tri = GC.mesh(g, False)
        mat = SCN.add_material(sc, LK.gem({"gem": g["gem"], "cut": g.get("cut") or "brilliant", "w": g["w"]}), "piedra/" + g["gem"])
        SCN.add_object(sc, SCN.prim(pos, tri, nrm, mat=mat), "Gema", G.ZUP, oid=f"gem-{i}")

    def dress(self, sc: dict, viewer) -> None:
        """El metal y la luz «Joyería»."""
        from render3d import lights as LT
        from render3d import scene as SCN
        mat = None
        for n in sc["nodes"] if not viewer.dimmed else ():
            if str(n["id"]) == viewer.shown.oid or str(n["id"]).startswith("body-"):
                mat = mat or SCN.add_material(sc, LK.metal(self.metal), "metal")
                for p in sc["meshes"][n["mesh"]]["prims"]:
                    p["mat"] = mat
        rec = LK._light()
        center, radius, _floor = LT.subject(sc)
        sc["env"].update(kind=rec["env"], strength=rec["strength"])
        sc["lights"] = [LT.make(x, center, radius) for x in rec["lights"]]


def look(doc: dict) -> Look | None:
    j = doc.get("jewel")
    if not isinstance(j, dict):
        return None
    try:
        LK.metal(j.get("metal"))
        return Look(j["metal"])
    except Exception:                                          # noqa: BLE001 - guardada antes de decir el metal, o uno que ya no está
        return Look("gold750y")


# ------------------------------------------------------------------ lo que se arrastra encima
class Grip:
    """Los extremos de una fila y los bordes de una zona: se tira de ellos para poner más o menos."""

    def __init__(self, canvas, view):
        self.c, self.v = canvas, view
        self.held, self.now = "", None

    # --- dónde están
    def _axis(self):
        """El eje alrededor del que gira la cara tocada, o None si es plana."""
        f = self.v.jw["spot"].get("face") or {}
        r = f.get("round") or ((f["at"], f["axis"]) if f.get("at") and f.get("axis") else None)
        return None if f.get("kind") == "plane" or r is None else (np.array(r[0], float), np.array(r[1], float))

    def _go(self, p, d, far: float) -> np.ndarray:
        """El punto a `far` mm de `p` hacia `d`, siguiendo la joya."""
        ax = self._axis()
        p, d = np.array(p, float), np.array(d, float)
        if ax is not None:
            o, a = ax
            r = p - o
            r = r - a * (r @ a)
            k = float(np.linalg.norm(r))
            if k > 1e-6 and abs(d @ a) < 0.5:
                u, s = far / k, np.sign(np.cross(a, r) @ d) or 1.0
                return p - r + r * math.cos(u) + np.cross(a, r) * s * math.sin(u)
        return p + d * far

    def _far(self, p, d, q) -> float:
        """Lo andado de `p` a `q` hacia `d`, por la joya."""
        ax, p, d, q = self._axis(), np.array(p, float), np.array(d, float), np.array(q, float)
        if ax is not None:
            o, a = ax
            r, s = p - o, q - o
            r, s = r - a * (r @ a), s - a * (s @ a)
            k = float(np.linalg.norm(r))
            if k > 1e-6 and abs(d @ a) < 0.5:
                return k * math.atan2(np.cross(r, s) @ a, r @ s) * float(np.sign(np.cross(a, r) @ d) or 1.0)
        return float((q - p) @ d)

    def _frame(self):
        m = self.v.jw
        d = np.array(way(m, self.v.jewel_others()), float)
        p = np.array(m["spot"]["p"], float)
        ax = self._axis()
        if ax is not None:
            y = ax[1] if abs(d @ ax[1]) < 0.5 else np.cross(ax[1], d)
        else:
            f = self.v.jw["spot"].get("face")
            n = np.array(f["frame"]["n"], float) if f and f.get("frame") else np.array(self._normal(), float)
            y = np.cross(n, d)
        return p, d, y / (np.linalg.norm(y) or 1)

    def _normal(self):
        got = self.v.jewel_got()
        return got["at"][0]["n"] if got and got["at"] else (0, 0, 1)

    def pitch(self) -> float:
        m = self.v.jw
        long = 1.0 if m["cut"] == "brilliant" or m["turn"] else (m["long"] or GM.CUTS[m["cut"]][0])
        return m["w"] * long + m["gap"]

    def points(self) -> dict:
        m = self.v.jw
        if not m or m["tool"] != STONE or not m["spot"] or m["many"] not in ("row", "zone") or not all(isinstance(x, (int, float)) for x in (m["w"], m["gap"], m["count"], *m["zone"])):
            return {}
        p, d, y = self._frame()
        if m["many"] == "row":
            n = self.now if self.now is not None else m["count"]
            q = self._go(p, d, (n - 0.5) * self.pitch())
            return {"end": q, **({"twin": q * [-1, 1, 1]} if m["both"] else {})}
        a, b = self.now or m["zone"]
        return {"+x": self._go(p, d, a / 2), "-x": self._go(p, -d, a / 2), "+y": self._go(p, y, b / 2), "-y": self._go(p, -y, b / 2)}

    # --- arrastrar
    def _pane(self, x, y):
        c = self.c
        i = c.layout3d.at(x, y, c.width(), c.height())
        return None if i is None else (i, c.layout3d.rects(c.width(), c.height())[i])

    def hit(self, x, y) -> str:
        from forms_canvas import GZ, UP
        got = self._pane(x, y)
        if got is None:
            return ""
        i, (a, b, w, h) = got
        for k, p in self.points().items():
            q, ok = GZ.project(self.c.layout3d.cams[i], w, h, (p @ UP.T).reshape(1, 3))
            if ok[0] and math.hypot(q[0][0] - x + a, q[0][1] - y + b) <= 13:
                return k
        return ""

    def touch(self, x, y):
        k = self.hit(x, y)
        return {"kind": "grip", "id": k} if k else None

    def press(self, x, y) -> bool:
        self.held = self.hit(x, y)
        return bool(self.held)

    def _under(self, x, y):
        """El punto de la joya bajo el cursor; fuera de ella, el del plano que mira a la cámara."""
        got = self.c.face_at(x, y)
        if got:
            return np.array(got[1], float)
        ray, at = self.c._part_ray(x, y), self.points().get(self.held)
        if not ray or at is None:
            return None
        o, u = (np.array(v, float) for v in ray)
        return o + u * float((at - o) @ u)

    def move(self, x, y, free: bool = False) -> None:
        q = self._under(x, y)
        if q is None:
            return
        m = self.v.jw
        p, d, side = self._frame()
        if m["many"] == "row":
            q = q * [-1, 1, 1] if self.held == "twin" else q
            self.now = min(max(1, round(self._far(p, d, q) / self.pitch() + 0.5)), GM.MOST)
        else:
            z = list(self.now or m["zone"])
            k = 0 if self.held[1] == "x" else 1
            z[k] = round(max(2 * abs(self._far(p, d if k == 0 else side, q)), m["w"] + 0.2), 1)
            self.now = z
        self.c.update()

    def release(self) -> None:
        now, self.now, self.held = self.now, None, ""
        if now is not None:
            self.v.use_jewel(**({"count": now} if self.v.jw["many"] == "row" else {"zone": now}))
        self.c.update()

    # --- pintarlos
    def over(self, p, cam, w, h, line, dot) -> None:
        from forms_canvas import MARK
        m, at = self.v.jw, self.points()
        if not at:
            return
        o, d, y = self._frame()
        if m["many"] == "zone":
            a, b = (x / 2 for x in (self.now or m["zone"]))
            steps = [i / 12 * 2 - 1 for i in range(13)]
            for s in (-1, 1):
                line([self._go(self._go(o, y, s * b), d, t * a) for t in steps], MARK, 1.6)
                line([self._go(self._go(o, d, s * a), y, t * b) for t in steps], MARK, 1.6)
        for q in at.values():
            dot(q, MARK, 6.0)
        if self.now is not None and m["many"] == "row":
            self.c._tag(p, cam, w, h, at.get(self.held, at["end"]), str(self.now), MARK)
        elif self.now is not None:
            from forms_view import num
            self.c._tag(p, cam, w, h, at[self.held], num(self.now[0 if self.held[1] == "x" else 1]) + " mm", MARK)


# ------------------------------------------------------------------ en la ventana
class JewelMixin:
    """Lo de «Añadir» y «Piedra» en `forms_view.FormsView`."""
    jw: dict = {}
    jw_soft = None                                             # deja a medias la prueba en curso
    jw_wait = None                                             # lo que se hace en cuanto acabe la prueba: dejarlo puesto y seguir
    jw_left = False                                            # se ha dejado de calcular a propósito

    def is_jewel(self) -> bool:
        return isinstance(self.s.doc.get("jewel"), dict) and self.asm is None and self.inside is None

    def begin_jewel(self, tool: str, m: dict | None = None) -> None:
        self.sel, self.trial, self.jw, self.jw_wait, self.jw_left = "", None, m or fresh(tool), None, False
        self.v.mark("")
        self._show()

    def drop_jewel(self) -> None:
        """Esc: lo que se estaba probando no se queda."""
        if self.jw:
            self.jw = {}
            if self.jw_soft:
                self.jw_soft.set()

    def leave_jewel(self, tool: str) -> bool:
        """Se coge otra herramienta: lo que se ve puesto, se queda puesto. True = se cambiará de herramienta en cuanto esté."""
        if not self.jw or self.tool not in TOOLS:
            return False
        if self.jw["spot"] and self.jewel_ready() and not self.trial_bad() and not self.busy:
            self.jewel_done(lambda: self.set_tool(tool))
            return True
        if self.jw["spot"] and not self.jw["edit"]:
            self.ui.say("Lo que no había acabado de calcularse no se ha quedado")
        self.drop_jewel()
        return False

    def open_jewel(self, fid) -> bool:
        """Volver a una forma o a unas piedras ya puestas, para cambiarlas."""
        f = next((f for f in self.part["features"] if f["id"] == fid), None)
        m = f and f["type"] in ("stick", "gems") and (f["type"] == "stick" or self.is_jewel()) and of(f)
        if not (m and self.has_engine):
            return False
        if self.tool in TOOLS:                                 # de una a otra sin soltar la herramienta
            self.jw = {}
        self.set_tool(m["tool"])
        if self.tool == m["tool"]:
            self.begin_jewel(m["tool"], m)
            self.preview()
        return True

    # --- lo que se sabe
    def jewel_others(self) -> list[dict]:
        return [g for g in self._other_gems() if g["of"] != self.jw.get("edit") or not g["of"]]

    def jewel_ready(self) -> bool:
        return bool(self.trial and self.trial.get("asked") == self.jw and self.trial.get("doc") is self.s.doc)

    def jewel_got(self) -> dict | None:
        """Lo que ha dicho el motor de lo que se prueba."""
        if not self.jewel_ready() or self.trial_bad():
            return None
        return (self.trial.get("gems" if self.jw["tool"] == STONE else "sticks") or {}).get(self.trial["trial"])

    def jewel_heart(self) -> dict | None:
        """La piedra central de la joya, si la tiene."""
        return next((g for g in self._other_gems() if not g["of"]), None)

    # --- lo que se elige
    def use_jewel(self, **k) -> None:
        """Lo elegido en el panel o en la joya: se prueba, sin cambiar la receta."""
        new = change(self.jw, **k)
        if new == self.jw:
            return
        self.jw, self.jw_wait, self.jw_left = new, None, False
        if self.jw_soft:
            self.jw_soft.set()
        if new["tool"] == STONE and k.get("many") == "round" and new["about"] is None and (heart := self.jewel_heart()):
            self.jw = change(new, about=heart["id"])
            self.jw["spot"] = self.jw["spot"] or {"ref": {}, "p": [0.0, 0.0, 0.0], "d": [1.0, 0.0, 0.0], "face": None}
        elif new["tool"] == STONE and new["spot"] and not new["spot"]["ref"] and new["about"] is None:
            self.jw["spot"] = None                              # venía de rodear una piedra: aún no se ha tocado el metal
        self.trial = None
        self.changed.emit()
        self.preview()

    def tap_jewel(self, d: dict) -> None:
        """Se ha tocado la joya: una piedra o una forma ya puestas se cambian; el metal, ahí va lo elegido."""
        m = self.jw
        if not m:
            return
        g, mine = d.get("gem"), self.trial["trial"] if self.trial else ""
        if g is not None:
            if m["tool"] == STONE and m["many"] == "round" and g["of"] != (mine or m["edit"] or "?"):
                return self.use_jewel(about=g["id"], spot={"ref": {}, "p": list(map(float, g["o"])), "d": list(map(float, g["x"])), "face": None})
            if not g["of"]:
                raise ValueError(GC.OURS)
            if g["of"] in (mine, m["edit"]):
                return
            return self.jewel_open_next(g["of"])
        ops = {n.split("/", 1)[0] for n in d["face"]["names"]}
        put = next((f["id"] for f in self.part["features"] if f["type"] == "stick" and f["id"] in ops), "")
        if mine and mine in ops or m["edit"] and m["edit"] in ops:
            return
        if put and m["tool"] == ADD:
            return self.jewel_open_next(put)
        spot = GC.spot(d["face"], d["p"])
        if m["tool"] == ADD:
            return self.use_jewel(spot=spot)
        zone = {"zone": [ZONE[0], self.jewel_wide(d["face"])]} if m["many"] == "zone" and m["zone"] == list(ZONE) else {}
        self.use_jewel(spot=spot, about=None, **zone)

    def jewel_wide(self, face: dict) -> float:
        """El ancho de una zona de partida: lo que mide el aro de lado a lado, si es menos que lo de siempre."""
        body = (self.s.shown or {}).get("body")
        if not body or face["kind"] == "plane":
            return ZONE[1]
        lo, hi = body["bbox"]
        return max(1.5, min(ZONE[1], round(hi[1] - lo[1], 1)))

    def jewel_open_next(self, fid: str) -> None:
        """Pasar a cambiar otra; la que estaba a la vista se queda puesta."""
        if self.jw["spot"] and self.jewel_ready() and not self.trial_bad() and not self.busy and not (self.jw["edit"] and not self._jewel_new()):
            self.jewel_done(lambda: self.open_jewel(fid))
        else:
            self.open_jewel(fid)

    def drop_on_jewel(self, x: float, y: float, now: bool = True) -> bool:
        """Se ha soltado una forma del panel encima de la joya. `now` = probarla ya; si no, espera a que llegue la copia."""
        got = self.v.face_at(x, y)
        if got is None:
            self.ui.say("Suéltalo encima de la joya")
            return False
        try:
            spot = GC.spot(self.v.shown.faces[got[0]], got[1])
            if now:
                self.trial = None
                self.use_jewel(spot=spot)
            else:
                self.jw = {**self.jw, "spot": spot}
        except ValueError as e:
            self.ui.say(claro(e))
            return False
        return True

    def bring_jewel(self, kind: str, what: str, name: str) -> None:
        """Trae la copia de otro diseño, que queda elegida. El de fuera no se toca."""
        fn = {"sculpt": lambda: SC.from_sculpt(self.engine, self.cfg, what, self.s.files, lambda v, t="": self.bg.progress(v, ""), self.cancel),
              "forms": lambda: SC.from_forms(self.engine, self.cfg, what, self.s.files, lambda v, t="": self.bg.progress(v, ""), self.cancel),
              "file": lambda: SC.from_file(self.engine, what, self.s.files, None, lambda v, t="": self.bg.progress(v, ""), self.cancel)}[kind]

        def end(got, err):
            if err is not None:
                if getattr(err, "code", "") != "cancelled":
                    self.ui.say(tr("No se ha podido traer «{}»: ").format(name) + claro(err))
                self.changed.emit()
                return
            if self.jw and self.jw["tool"] == ADD:
                got.pop("size", None)
                self.use_jewel(**{**got, "size": max(self.jw["size"], 3.0) if self.jw["shape"] != "own" else self.jw["size"]})
        if self.jw_soft:
            self.jw_soft.set()
        if self.busy:
            QTimer.singleShot(100, self, lambda: self.bring_jewel(kind, what, name))
            return
        self.work(fn, end, tr("Copiando «{}»…").format(name))

    # --- probar y hacer
    def show_jewel(self) -> None:
        if self.tool not in TOOLS or not self.jw:
            return
        ids = {f["id"] for f in self.part["features"]}
        if self.jw["edit"] and self.jw["edit"] not in ids:     # se ha deshecho
            self.jw, self.trial = fresh(self.tool), None
        if self.jw["spot"] and not self.busy and not self.jw_left and not self.jewel_ready():
            QTimer.singleShot(0, self, lambda: self.tool in TOOLS and self.jw and self.preview())      # se ha deshecho o rehecho algo debajo
        if not isinstance(self.v.stamp, Grip):
            self.v.stamp = Grip(self.v, self)

    def _put_jewel(self, p: dict, m: dict) -> str:
        kind, data = op(m, self.jewel_others())
        if not m["edit"]:
            return D.add(p, kind, **data)
        f = D.get(p, m["edit"])
        for k in ("file", "name", "source", "spread", "w2", "long"):
            f.pop(k, None)
        f.update({k: v for k, v in data.items()})
        return m["edit"]

    def _jewel_new(self) -> bool:
        """¿Lo que se ve es distinto de lo que hay en la receta?"""
        if not self.jw["edit"]:
            return True
        p = copy.deepcopy(self.part)
        self._put_jewel(p, self.jw)
        return D.get(p, self.jw["edit"]) != D.get(self.part, self.jw["edit"]) and of(D.get(self.part, self.jw["edit"])) != self.jw

    def _try_jewel(self) -> None:
        m = self.jw
        if not m:
            return
        if self.busy:
            QTimer.singleShot(60, self, lambda: self.tool in TOOLS and self.preview())
            return
        if not m["spot"]:
            self._show()
            return
        if self.jewel_ready() or self.jw_left:
            return self.changed.emit()
        self.jw_soft = soft = threading.Event()

        def end(r, err):
            if self.jw_soft is soft:
                self.jw_soft = None
            if self.tool not in TOOLS or not self.jw:
                self._show()
                return
            if self.jw != m:                                   # se ha cambiado mientras tanto
                return self.preview()
            if r:
                self.trial = {**r, "asked": m, "doc": self.s.doc}
            else:
                self.jw_left = True                            # ni acabado ni a medias: no se repite solo
            self._show()
            if err is not None:
                self.jw_wait = None
                if getattr(err, "code", "") != "cancelled":
                    self.ui.say(claro(err))
            elif self.jw_wait:
                then, self.jw_wait = self.jw_wait, None
                if not self.trial_bad():
                    self.jewel_done(then)
        try:
            op(m, self.jewel_others())
        except (ValueError, KeyError) as e:
            self.ui.say(claro(e))
            return
        self.work(lambda: self.s.trial(lambda p: self._put_jewel(p, m), soft, self.cancel, SECONDS), end, tr("Engastando…") if m["tool"] == STONE else tr("Uniéndolo a la joya…"))
        self.changed.emit()

    def jewel_retry(self) -> None:
        self.jw_left = False
        self.preview()

    def jewel_done(self, then=None) -> None:
        """«Listo»: se queda en la receta, como un paso que se deshace."""
        m = self.jw
        end = then or (lambda: self.set_tool("select"))
        if not m or not m["spot"]:
            self.drop_jewel()
            return end()
        if not self.jewel_ready():
            self.jw_wait, self.jw_left = end, False            # en cuanto acabe de calcularse
            self.changed.emit()
            return self.preview()
        if self.trial_bad():
            return self.ui.say(claro(self.trial_bad()))
        if not self._jewel_new():
            self.drop_jewel()
            return end()
        what = SK.name(m) if m["tool"] == ADD else "Piedra" if m["many"] == "one" else "Piedras"

        def done():
            self.drop_jewel()
            end()
        self.change((tr("Cambiar") if m["edit"] else tr("Añadir")) + " · " + what, lambda p: self._put_jewel(p, m), then=done)

    def jewel_off(self) -> None:
        """«Quitar»: lo que se está poniendo, o lo ya puesto."""
        fid, tool = self.jw["edit"], self.jw["tool"]
        self.drop_jewel()
        self.trial = None
        self.begin_jewel(tool)
        if fid:
            self.delete(fid)
