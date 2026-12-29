"""La unión «Engrane» de un ensamblaje (D-513), sin Qt ni OCCT: cómo encajan dos ruedas que son piezas aparte, y cómo giran todas al girar una.

En el documento: {"id", "type": "gear", "a": {"copy", "gear"}, "b": {"copy", "gear"}, "side"}. `gear` = la operación de engranaje de esa pieza: el eje, los dientes y el
módulo salen de ella, no se copian. `side` = hacia dónde queda la segunda desde la primera, en los ejes del ensamblaje; sin él puede rodearla. El encaje de los dientes no
se guarda: es el de las posiciones, a menos de un diente.

`mesh(a, b)` = lo que tienen que cumplir. En las cuatro parejas es lo mismo: zb · tb + k · ta + c ≡ π (en vueltas enteras), con ta = de un diente de la primera a la
segunda y tb = de la primera a un diente de la segunda, cada ángulo alrededor de su eje. Es lo que hace `gears.resolve` al poner una pareja.
"""
from __future__ import annotations

import math

import numpy as np

from . import doc as D
from . import gears as GE
from . import gestures as G

SAME = 1e-6


def frame(s: dict) -> tuple[tuple, tuple, tuple]:
    """(punto, x de un diente, eje) de un engranaje ya resuelto, en los ejes de su pieza."""
    if not isinstance(s["plane"], str):
        raise ValueError("Para engranar, la rueda tiene que estar en un plano fijo de su pieza (suelo, frente o lado), no sobre una cara")
    f = {k: np.array(v, float) for k, v in G.WORLD[s["plane"]].items()}
    o, x, n = (np.array(v, float) for v in s["pose"])
    m = np.column_stack([f["x"], f["y"], f["n"]])
    return tuple(f["o"] + f["n"] * s["offset"] + m @ o), tuple(m @ x), tuple(m @ n)


def wheel(part: dict, common: dict, fid: str) -> dict:
    """El engranaje `fid` de una pieza, resuelto y con su `frame`. `ValueError` si no está o no sale."""
    f = next((f for f in part["features"] if f["id"] == fid and f["type"] == "gear" and not f.get("off")), None)
    if f is None:
        raise ValueError(f"«{part.get('name', 'La pieza')}» ya no tiene ese engranaje")
    if any(g["type"] in ("move", "rotate") and not g.get("off") for g in part["features"]):
        raise ValueError("Esa pieza mueve o gira su cuerpo por dentro: quítaselo y colócala en el ensamblaje")
    vals, all_ = D.values(part, common), {}
    for g in part["features"]:
        if g["type"] == "gear" and not g.get("off"):
            try:
                all_[g["id"]] = GE.resolve(g, vals, all_[g["mate"]] if g.get("mate") else None)
            except KeyError as e:
                if g["id"] == fid:
                    raise ValueError(f"Al engranaje le falta «{e.args[0]}»") from None
            except ValueError:
                if g["id"] == fid:
                    raise
    s = all_[fid]
    return {**s, "frame": frame(s)}


def gears_of(part: dict) -> list[str]:
    return [f["id"] for f in part["features"] if f["type"] == "gear" and not f.get("off")]


def mesh(a: dict, b: dict) -> dict:
    """Lo que tienen que cumplir dos engranajes resueltos para engranar. `ValueError` dice por qué no pueden."""
    if b["gear"] not in GE.PAIRS.get(a["gear"], ()):
        raise ValueError(f"{GE.NAMES[a['gear']]} y {GE.NAMES[b['gear']].lower()} no engranan entre sí")
    if abs(a["module"] - b["module"]) > SAME * a["module"]:
        raise ValueError(f"No engranan: una tiene módulo {GE.mm(a['module'])} y la otra {GE.mm(b['module'])}. Tienen que llevar el mismo")
    if abs(a["angle"] - b["angle"]) > SAME:
        raise ValueError(f"No engranan: una tiene el diente a {GE.mm(a['angle'])}° y la otra a {GE.mm(b['angle'])}°")
    m, kind = a["module"], b["gear"]
    if kind == "bevel":
        if (a["teeth"], a["other"]) != (b["other"], b["teeth"]):
            raise ValueError(f"No engranan: la primera es para una de {a['other']} dientes y la segunda, de {b['teeth']}, para una de {b['other']}")
        return {"kind": kind, "za": a["teeth"], "zb": b["teeth"], "k": -a["teeth"], "c": 0.0, "ha": a["apex"], "hb": b["apex"], "d": 0.0}
    if kind == "wheel":
        if any(abs(p - q) > SAME for p, q in zip(b["made"], (a["size"], a["starts"], float(a["left"])))):
            raise ValueError("Esa corona se hizo para otro sinfín: no lleva el mismo diámetro, las mismas entradas o la misma mano")
        k = -a["starts"] if a["left"] else a["starts"]
        return {"kind": kind, "za": a["starts"], "zb": b["teeth"], "k": k, "c": -a["width"] / m, "ha": a["width"] / 2, "hb": b["width"] / 2, "d": a["size"] / 2 + b["tooth"]["r"] + b["tooth"]["x"] * m}
    t = a["tooth"]
    if kind == "rack":
        if b["head"] > GE.rack_head(t, m, math.radians(a["angle"])) + 1e-6:
            raise ValueError("Esa cremallera se hizo para otra rueda: rascaría el pie de los dientes")
        return {"kind": kind, "za": a["teeth"], "zb": b["teeth"], "k": a["teeth"], "c": 0.0 if b["teeth"] % 2 == 0 else math.pi, "m": m, "d": t["r"] + t["x"] * m}
    d, aw = GE.centers(t, b["teeth"], b["tooth"]["x"])
    GE.rubs(t, b["tooth"], d, aw)
    return {"kind": kind, "za": a["teeth"], "zb": b["teeth"], "k": -a["teeth"], "c": 0.0, "d": d}


# ---------------------------------------------------------------------------------------------- girar
def _turned(m, p, n, w: float) -> list[float]:
    from .joints import _exp
    M = np.array(m, float).reshape(3, 4)
    R, p = _exp(np.array(n) * w), np.array(p)
    return np.column_stack([R @ M[:, :3], p + R @ (M[:, 3] - p)]).ravel().tolist()


class Train:
    """Las ruedas de un ensamblaje que engranan entre sí. `doc` y `folder` = el ensamblaje y su carpeta (ahí están las recetas de sus piezas)."""

    def __init__(self, doc: dict, folder: str, wheel_of=None):
        from . import assembly as A
        self.doc, self.at = doc, {c["id"]: c for c in doc["copies"]}
        self.joints, self.wheels, self.tied = [], {}, {}

        def get(pid, fid):
            r = A.recipe(doc, folder, pid)
            return wheel(r["part"], r["params"], fid)
        get = wheel_of or get
        for j in doc["joints"]:
            a, b = j["a"]["copy"], j["b"]["copy"]
            if j.get("off"):
                continue
            if j["type"] == "fixed":
                self.tied.setdefault(a, set()).add(b)
                self.tied.setdefault(b, set()).add(a)
            elif j["type"] == "gear":
                try:
                    for e in (j["a"], j["b"]):
                        self.wheels.setdefault((e["copy"], e["gear"]), get(self.at[e["copy"]]["part"], e["gear"]))
                    self.joints.append((j, mesh(*(self.wheels[e["copy"], e["gear"]] for e in (j["a"], j["b"])))))
                except ValueError:
                    continue                                  # la unión ya dice qué le pasa
        self.copies = {k for j, _m in self.joints for k in (j["a"]["copy"], j["b"]["copy"])}

    def axis(self, cid: str, fid: str = "") -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(punto, x, eje) de una rueda en el ensamblaje, como está ahora."""
        fid = fid or next(f for c, f in self.wheels if c == cid)
        M = np.array(self.at[cid]["m"], float).reshape(3, 4)
        p, x, n = (np.array(v) for v in self.wheels[cid, fid]["frame"])
        return M[:, :3] @ p + M[:, 3], M[:, :3] @ x, M[:, :3] @ n

    def is_rack(self, cid: str) -> bool:
        return any(c == cid and s["gear"] == "rack" for (c, _f), s in self.wheels.items())

    def moves(self, cid: str, amount: float) -> dict[str, tuple]:
        """{copia: ("turn", punto, eje, radianes) | ("slide", mm en x, y, z)} al girar `cid` esos grados (una cremallera, esos mm)."""
        if cid not in self.copies:
            raise ValueError("Esa pieza no engrana con ninguna: no hay nada que girar con ella")
        p, x, n = self.axis(cid)
        first = ("slide", x * amount) if self.is_rack(cid) else ("turn", p, n, math.radians(amount))
        out, todo = {cid: first}, [cid]

        def put(k, how):
            if k not in out:
                out[k] = how
                todo.append(k)
            elif not self._same(k, out[k], how):
                raise ValueError("Estas ruedas se bloquean entre sí: engranan en círculo y cada una pide un giro distinto")
        while todo:
            k = todo.pop(0)
            for o in self.tied.get(k, ()):
                if self.at[o].get("fixed") and o not in self.copies:
                    raise ValueError("No puede girar: está fija a una pieza que está quieta")
                put(o, out[k])
            for j, ms in self.joints:
                a, b = j["a"]["copy"], j["b"]["copy"]
                if k not in (a, b):
                    continue
                me, other = (j["a"], j["b"]) if k == a else (j["b"], j["a"])
                w = self._along(me, out[k])
                per = ms["m"] * ms["za"] / 2 if ms["kind"] == "rack" else ms["k"] / ms["zb"]      # lo que hace la segunda por cada radián de la primera
                w = w * per if k == a else w / per
                q, ox, on = self.axis(other["copy"], other["gear"])
                put(other["copy"], ("slide", ox * w) if ms["kind"] == "rack" and k == a else ("turn", q, on, w))
        return out

    def _along(self, e: dict, how: tuple) -> float:
        """Lo que gira (o avanza) la rueda `e` alrededor de su propio eje con ese movimiento."""
        p, x, n = self.axis(e["copy"], e["gear"])
        rack = self.wheels[e["copy"], e["gear"]]["gear"] == "rack"
        if how[0] == "slide":
            if rack and np.linalg.norm(how[1] - x * float(how[1] @ x)) < 1e-6 * max(1.0, float(np.linalg.norm(how[1]))):
                return float(how[1] @ x)
        elif not rack and abs(abs(float(how[2] @ n)) - 1) < 1e-9 and np.linalg.norm(np.cross(how[1] - p, n)) < 1e-4:
            return how[3] * float(np.sign(how[2] @ n))
        raise ValueError("No puede girar: lo que va fijo a esa rueda no comparte su eje")

    def _same(self, k: str, one: tuple, two: tuple) -> bool:
        a, b = (np.array(self._moved(k, h)) for h in (one, two))
        return bool(np.abs(a - b).max() < 1e-6)

    def _moved(self, k: str, how: tuple) -> list[float]:
        m = self.at[k]["m"]
        if how[0] == "turn":
            return _turned(m, how[1], how[2], how[3])
        M = np.array(m, float).reshape(3, 4)
        M[:, 3] += how[1]
        return M.ravel().tolist()

    def turn(self, cid: str, amount: float) -> dict[str, list[float]]:
        return {k: self._moved(k, h) for k, h in self.moves(cid, amount).items()}

    def ratios(self, cid: str) -> dict[str, float]:
        """{copia: vueltas que da por cada una de `cid`}, con su sentido visto desde su propio eje. Las cremalleras no están."""
        got = self.moves(cid, 360.0)
        return {k: h[3] / math.tau for k, h in got.items() if h[0] == "turn"}


def turn(doc: dict, folder: str, cid: str, amount: float) -> dict[str, list[float]]:
    """Dónde queda cada copia que se mueve al girar `cid` esos grados desde como está guardada (acumulados: puede pasar de 360). Una cremallera, en mm.
    `ValueError` dice por qué no puede."""
    return Train(doc, folder).turn(cid, amount)
