"""El mecanismo de un ensamblaje de FORMS (sin Qt ni OCCT): qué se puede mover y dónde queda cada pieza al moverlo. **Solo es movimiento: no calcula fuerzas ni si
aguanta.** Las uniones, los topes y los engranes son los de FORMS (`forms.joints`, `forms.gearing`); aquí no se inventa ninguna.

Al traerlo se guarda su ficha (`card`): cómo está cada pieza y sus uniones ya resueltas, para no volver a necesitar el motor de sólidos:

    {"at": {pieza: 12 números}, "names", "still": [las quietas], "nodes": {pieza: su sitio en el modelo}, "joints": [`forms.joints.Joint`], "limits": {unión: [desde, hasta]},
     "wheels": {pieza: {"id", "rack", "teeth", "frame"}}, "tied": [[a, b]…]}

`Mech(ficha).drivers()` = lo que puede llevar un motor: una unión con medida (con sus topes), una rueda, o lo que una pieza tiene libre. `at(motor, cuánto)` = dónde
queda todo, en grados o en mm desde como está. Se llega por pasos pequeños: así una biela no salta al otro lado, y los pasos se guardan."""
from __future__ import annotations

import hashlib
import json
import math
import threading
from dataclasses import asdict, fields, replace

import numpy as np

from forms import gearing as GG
from forms import joints as J
from forms.gestures import ZUP

STEP = {"turn": 5.0, "slide": 5.0}                     # grados y mm
MAX_STEPS = 20_000


def card(cfg: str, pid: str, got: dict) -> dict | None:
    """La ficha de un ensamblaje recién leído (`got` = `render3d.link.read`). None si no tiene uniones. Abre el motor de FORMS: en un hilo."""
    from forms import assembly as A
    from forms import engine as EN
    from forms import params as PA
    from render3d import model_import as MI
    doc = A.STORE.load(cfg, pid)
    js = [j for j in doc["joints"] if not j.get("off")]
    if not js:
        return None
    eng = EN.Engine()
    try:
        s = A.Assembly(eng, cfg, doc)
        of = {c["id"]: c["part"] for c in doc["copies"]}
        ends = iter(s.ends(doc, [(of[j[k]["copy"]], j[k]) for j in js if j["type"] not in ("fixed", "gear") for k in "ab"]))
        try:
            vals = PA.resolve(doc["params"])
        except PA.ParamError:
            vals = {}
        ready, wheels = [], {}
        for j in js:
            two = [next(ends), next(ends)] if j["type"] not in ("fixed", "gear") else []
            try:
                ready.append(s._gear(doc, j) if j["type"] == "gear" else A._joint(j, two, vals))
            except (ValueError, KeyError, TypeError):
                continue                                               # FORMS ya dice qué le pasa a esa unión
            if j["type"] == "gear":
                for e in (j["a"], j["b"]):
                    w = s.wheel(doc, of[e["copy"]], e["gear"])
                    wheels[e["copy"]] = {"id": e["gear"], "rack": w["gear"] == "rack", "teeth": w.get("teeth") or w.get("starts") or 0, "frame": [list(map(float, v)) for v in w["frame"]]}
        names = A.copy_names(doc)
    finally:
        eng.close()
    paths = MI._paths(got["scene"]["nodes"])
    return signed({"at": {c["id"]: [float(v) for v in c["m"]] for c in doc["copies"]}, "names": names, "still": [c["id"] for c in doc["copies"] if c.get("fixed")],
            "nodes": {n["id"][5:]: paths[n["id"]] for n in got["scene"]["nodes"] if n["id"].startswith("copy-")},
            "joints": [_plain(asdict(j)) for j in ready], "limits": {j["id"]: [j.get("min"), j.get("max")] for j in js if "min" in j or "max" in j}, "wheels": wheels,
            "tied": [[j["a"]["copy"], j["b"]["copy"]] for j in js if j["type"] == "fixed"]})


def _plain(v):
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    return float(v) if isinstance(v, np.floating) else int(v) if isinstance(v, np.integer) else v


def _joint(d: dict) -> J.Joint:
    d = {f.name: d[f.name] for f in fields(J.Joint) if f.name in d}
    return J.Joint(**{k: tuple(v) if isinstance(v, list) and k != "rel" else v for k, v in d.items()})


def _box(m) -> np.ndarray:
    return np.array(m, float).reshape(3, 4)


class Mech:
    def __init__(self, c: dict):
        self.card = c
        self.at0 = {k: _box(m) for k, m in c["at"].items()}
        self.joints = [_joint(j) for j in c["joints"]]
        self.still, self.names = set(c["still"]), c["names"]
        self._way: dict = {}                                           # motor → [las posturas de cada paso], hacia un lado y hacia el otro
        t = self.train = GG.Train.__new__(GG.Train)                    # el de FORMS, con las ruedas ya resueltas
        t.at = {k: {"m": c["at"][k], "fixed": k in self.still} for k in c["at"]}
        t.wheels = {(k, w["id"]): {"gear": "rack" if w["rack"] else "spur", "frame": w["frame"]} for k, w in c["wheels"].items()}
        t.joints = [({"a": {"copy": j.a, "gear": c["wheels"][j.a]["id"]}, "b": {"copy": j.b, "gear": c["wheels"][j.b]["id"]}}, j.mesh) for j in self.joints if j.type == "gear"]
        t.tied, t.copies = {}, {k for j in self.joints if j.type == "gear" for k in (j.a, j.b)}
        for a, b in c["tied"]:
            t.tied.setdefault(a, set()).add(b)
            t.tied.setdefault(b, set()).add(a)
        self._drivers = None
        self._direct: dict[str, bool] = {}
        self._moved: dict[str, set] = {}

    # ------------------------------------------------------------------ qué se puede mover
    def drivers(self) -> list[dict]:
        """[{"id", "copy" la pieza que se elige, "kind" turn | slide, "name", "lo", "hi": lo que falta hasta cada tope, o None}]"""
        if self._drivers is not None:
            return self._drivers
        out = []
        for j in self.joints:                                          # una bisagra o un cajón con su medida: el motor la cambia
            lim = self.card["limits"].get(j.id)
            if j.type == "angle" and j.turn or j.type == "faces" and lim:
                lo, hi = (None if v is None else v - j.value for v in lim or (None, None))
                who = j.a if j.b in self.still else j.b
                if who not in self.still:
                    out.append({"id": "j:" + j.id, "copy": who, "kind": "turn" if j.type == "angle" else "slide", "lo": lo, "hi": hi})
        got = {d["copy"] for d in out}
        for k in self.card["wheels"]:
            if k not in got:                                           # como en FORMS: una rueda fija no cambia de sitio, pero gira
                try:
                    self.train.moves(k, 1.0)
                except ValueError:
                    continue
                out.append({"id": "g:" + k, "copy": k, "kind": "slide" if self.card["wheels"][k]["rack"] else "turn", "lo": None, "hi": None})
        got |= {d["copy"] for d in out}
        rep = J.solve(self.at0, self.still, self.joints)
        self.free = rep.free
        for k, f in rep.free.items():
            if k in got or k in self.still or not f["n"] or f["n"] > 3:         # suelta del todo: no es un mecanismo
                continue
            if f["turn"]:
                p = f["turn"][0]
                out.append({"id": "t:" + k, "copy": k, "kind": "turn", "p": p["p"], "d": p["d"], "lo": None, "hi": None})
            elif f["slide"]:
                out.append({"id": "s:" + k, "copy": k, "kind": "slide", "d": f["slide"][0], "lo": None, "hi": None})
        for d in out:                                                  # lo que se ha acotado en este rodaje: cierra los topes, nunca los abre
            lo, hi = self.card.get("own", {}).get(d["id"], (None, None))
            d["lo"] = max((v for v in (d["lo"], lo) if v is not None), default=None)
            d["hi"] = min((v for v in (d["hi"], hi) if v is not None), default=None)
        self._drivers = [{**d, "name": self.names.get(d["copy"], "")} for d in out]
        return self._drivers

    def driver(self, did: str) -> dict | None:
        return next((d for d in self.drivers() if d["id"] == did), None)

    # ------------------------------------------------------------------ moverlo
    def clamp(self, d: dict, amount: float) -> float:
        """Hasta donde deja el tope."""
        return min(max(amount, -math.inf if d["lo"] is None else d["lo"]), math.inf if d["hi"] is None else d["hi"])

    def _set(self, d: dict, amount: float, now: dict) -> dict:
        """Las posturas con el motor en `amount`, desde las de un sitio cercano."""
        kind, ref = d["id"].split(":", 1)
        joints, held = self.joints, set(self.still)
        now = dict(now)
        if kind == "j":
            joints = [replace(j, value=j.value + amount) if j.id == ref else j for j in joints]
        elif kind == "g":
            for k, m in self.train.turn(ref, amount).items():
                now[k] = _box(m)
                held.add(k)
            if self.direct(d):
                return now
            joints = [j for j in joints if j.type != "gear"]
        else:
            m = self.at0[ref]
            if kind == "t":
                R, p = J._exp(np.array(d["d"]) * math.radians(amount)), np.array(d["p"])
                now[ref] = np.column_stack([R @ m[:, :3], p + R @ (m[:, 3] - p)])
            else:
                now[ref] = np.column_stack([m[:, :3], m[:, 3] + np.array(d["d"]) * amount])
            held.add(ref)
        w = J._World(now, joints)                                          # todas a la vez desde donde estaban: mucho antes, y sin cambiar de lado
        who = list(dict.fromkeys(k for j in joints for k in (j.a, j.b) if k not in held))
        if who:
            got = w.settle(joints, now, who)
            if w.ok(joints, got):
                return got
        rep = J.solve(now, held, joints)
        if rep.clash:
            raise Stuck(d, amount, self.names)
        return rep.poses

    def at(self, did: str, amount: float) -> tuple[dict, float]:
        """({pieza: 3 × 4}, hasta dónde ha llegado). Se para en su tope, o donde el mecanismo ya no da más de sí."""
        d = self.driver(did)
        if d is None:
            return self.at0, 0.0
        amount = self.clamp(d, float(amount))
        side = -1 if amount < 0 else 1
        way = self._way.setdefault((did, side), {"poses": [self.at0], "end": None, "again": 0})
        step = STEP[d["kind"]]
        if self.direct(d):                                             # solo ruedas: su sitio se sabe sin recorrer el camino
            return self._set(d, amount, self.at0), amount
        if way["end"] is not None:
            amount = side * min(abs(amount), way["end"])
        if way["again"] and abs(amount) >= way["again"]:
            return self.at(did, side * math.fmod(abs(amount), way["again"]))[0], amount
        n = min(int(abs(amount) / step), MAX_STEPS)
        while len(way["poses"]) <= n:
            k = len(way["poses"])
            try:
                way["poses"].append(self._set(d, side * k * step, way["poses"][-1]))
            except Stuck:
                way["end"] = self._edge(d, side, (k - 1) * step, k * step, way["poses"][-1])
                return self.at(did, amount)
            if d["kind"] == "turn" and k * step % 360 == 0 and self._same(way["poses"][-1]):
                way["again"] = k * step                                      # vuelve a empezar: las vueltas que quieras
                return self.at(did, amount)
        if abs(abs(amount) - n * step) < 1e-9:
            return way["poses"][n], amount
        try:
            return self._set(d, amount, way["poses"][n]), amount
        except Stuck:
            way["end"] = self._edge(d, side, n * step, abs(amount), way["poses"][n])
            return self.at(did, amount)

    def direct(self, d: dict) -> bool:
        """Si todo lo que mueve son ruedas y lo que va fijo a ellas."""
        if not d["id"].startswith("g:"):
            return False
        if d["id"] not in self._direct:
            held = self.still | set(self.train.moves(d["copy"], 1.0))
            self._direct[d["id"]] = not any({j.a, j.b} - held and {j.a, j.b} & held for j in self.joints)
        return self._direct[d["id"]]

    def _edge(self, d: dict, side: int, lo: float, hi: float, near: dict) -> float:
        """Hasta dónde llega de verdad, a la centésima."""
        while hi - lo > .01:
            m = (lo + hi) / 2
            try:
                near, lo = self._set(d, side * m, near), m
            except Stuck:
                hi = m
        return lo

    def _same(self, poses: dict) -> bool:
        return all(np.abs(poses[k] - m).max() < 1e-3 for k, m in self.at0.items())

    def ratios(self, did: str) -> dict[str, float]:
        """{pieza: vueltas que da por cada una del motor}, si es una rueda."""
        return self.train.ratios(did[2:]) if did.startswith("g:") and not self.card["wheels"][did[2:]]["rack"] else {}


class Stuck(ValueError):
    def __init__(self, d: dict, amount: float, names: dict):
        super().__init__(f"«{names.get(d['copy'], '')}» no puede llegar hasta ahí")


# ------------------------------------------------------------------ en el rodaje: el motor es un recorrido más (`cinematics.anim`), con {"amount"} en cada punto
SPEED = {"turn": 30.0, "slide": 50.0}                  # de fábrica: vueltas por minuto y mm por segundo
_local = threading.local()                             # cada hilo, los suyos: la ventana y la cola no se pisan


def get(c: dict) -> Mech:
    """El mecanismo de esa ficha, con lo que ya ha calculado."""
    have = _local.__dict__.setdefault("have", {})
    if c["sig"] not in have:
        while len(have) >= 8:
            have.pop(next(iter(have)))
        have[c["sig"]] = Mech(c)
    return have[c["sig"]]


def signed(c: dict) -> dict:
    return {**c, "sig": hashlib.sha256(json.dumps(c, sort_keys=True).encode()).hexdigest()[:20]}


def clean(mechs, models: dict) -> dict:
    """Las fichas de lo que sigue en la escena y se puede leer."""
    out = {}
    for mid, c in (mechs if isinstance(mechs, dict) else {}).items():
        if mid not in models or not isinstance(c, dict):
            continue
        try:
            out[mid] = c if c.get("sig") else signed(c)
            get(out[mid])
        except (KeyError, TypeError, ValueError, AttributeError):
            out.pop(mid, None)                                         # al actualizar la pieza vuelve
    return out


def find(doc: dict, nid: str) -> tuple[str, str, Mech] | None:
    """(modelo, pieza, mecanismo) de un objeto de la escena, o None."""
    n = next((n for n in doc["scene"]["nodes"] if n["id"] == nid), None)
    c = doc["mechs"].get(n.get("model")) if n else None
    cid = next((k for k, p in c["nodes"].items() if p == n.get("src")), None) if c else None
    return (n["model"], cid, get(c)) if cid else None


def node_of(doc: dict, mid: str, cid: str) -> str:
    path = doc["mechs"][mid]["nodes"].get(cid)
    return next((n["id"] for n in doc["scene"]["nodes"] if n.get("model") == mid and n.get("src") == path), "") if path else ""


def driver_of(doc: dict, nid: str) -> dict | None:
    """Lo que haría un motor puesto en ese objeto."""
    got = find(doc, nid)
    return next((d for d in got[2].drivers() if d["copy"] == got[1]), None) if got else None


def movable(doc: dict) -> list[tuple[str, dict]]:
    """[(objeto, lo que haría un motor)] de todo lo que hay."""
    return [(nid, d) for mid in doc["mechs"] for d in get(doc["mechs"][mid]).drivers() if (nid := node_of(doc, mid, d["copy"]))]


def moved(m: Mech, did: str) -> set[str]:
    """Las piezas que se mueven con ese motor."""
    if did in m._moved:
        return m._moved[did]
    out = m._moved[did] = set()
    for a in (3.0, -3.0):
        poses, _a = m.at(did, a)
        out |= {k for k, p in poses.items() if np.abs(p - m.at0[k]).max() > 1e-4}
    return out


def matrices(doc: dict, amounts: dict[str, float]) -> dict[str, np.ndarray]:
    """{objeto: cuánto se aparta de su sitio, en los ejes de su modelo (4 × 4, por delante de su matriz)}. `amounts` = {objeto con motor: cuánto}."""
    out = {}
    for nid, amount in amounts.items():
        got = find(doc, nid)
        d = driver_of(doc, nid) if got else None
        if d is None:
            continue
        mid, _cid, m = got
        poses, _a = m.at(d["id"], amount)
        for k, p in poses.items():
            if np.abs(p - m.at0[k]).max() < 1e-9:
                continue
            on = node_of(doc, mid, k)
            if on:
                out[on] = ZUP @ _four(p) @ np.linalg.inv(_four(m.at0[k])) @ np.linalg.inv(ZUP)
    return out


def _four(m) -> np.ndarray:
    return np.vstack([m, [0, 0, 0, 1]])
