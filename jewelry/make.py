"""De lo elegido a la joya hecha (sin ventana): sólidos con el motor de FORMS, avisos, peso, coste y archivos.

    job = Job(engine, doc, shop)
    job.finished()            # la joya terminada: volumen, malla
    job.issues()              # avisos (receta + sólido + lo que falta del taller)
    job.cost()                # peso y coste
    job.write_print(ruta)     # STL o 3MF para la impresora de cera, ya agrandado; se vuelve a leer antes de darlo por bueno
    job.write_reference(ruta) # 3MF de la joya terminada con sus piedras, para quien la revisa

El archivo de imprimir va sin colocar ni soportes: eso es de Impresión 3D. Nunca pisa uno que ya exista.
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass

import numpy as np

import relief_art as RA
from forms import doc as D
from forms import export as X
from textos import coma

from . import checks as C
from . import cost as CO
from . import hand as HD
from . import pieces as PC
from . import quick_pieces as QP
from . import rings as R
from . import shop as SH
from . import stones as ST
from . import versions as V

FINE = {"deflection": 0.01, "angle": 6.0, "f64": True}
NOTE = "Cera para fundir: no vaciar ni volver a agrandar por el metal"


class MakeError(ValueError):
    pass


@dataclass
class Solid:
    volume: float                                # mm³, exacto
    pos: np.ndarray
    tri: np.ndarray
    parts: dict | None = None                    # un colgante, unos pendientes o una pulsera: {pieza: su sólido en sus ejes}; lo de arriba es la joya montada
    cuts: tuple = ()                             # lo grabado en FORMS: [{"what", "left" = mm de metal debajo, "past" = no cabe}]
    kind: np.ndarray | None = None               # y qué es cada triángulo (`quick_pieces.NAMES`)


def distinct(pos: np.ndarray) -> np.ndarray:
    """Los puntos con las cifras que guarda un STL, sin dos iguales. Con relieve hay algunos a menos de una millonésima de mm: el STL los haría uno y la malla dejaría
    de leerse cerrada. Se separan lo mínimo que se puede escribir."""
    p = np.asarray(pos, np.float32) + np.float32(0)            # sin -0
    for _ in range(100):
        order = np.lexsort(p.T)
        same = np.zeros(len(p), bool)
        same[order[1:]] = (p[order[1:]] == p[order[:-1]]).all(axis=1)
        if not same.any():
            break
        axis = np.abs(p[same]).argmax(axis=1)
        at = np.nonzero(same)[0]
        p[at, axis] = np.nextafter(p[at, axis], np.float32(np.inf))
    return p


def free(path: str) -> str:
    """La misma ruta, o con -2, -3… si ya está."""
    base, ext = os.path.splitext(path)
    n = 1
    while os.path.exists(path):
        n += 1
        path = f"{base}-{n}{ext}"
    return path


def inner_size(pos: np.ndarray) -> float:
    """El perímetro del hueco del dedo (o de la muñeca) medido en la malla."""
    return 2 * math.pi * float(np.hypot(pos[:, 0], pos[:, 2]).min())


class Job:
    def __init__(self, engine, doc: dict, shop: dict, progress=None, cancel=None, soft=None, got=None, cfg: str = ""):
        """`soft` = otro `Event`: lo deja sin parar el motor. `got(versión, sólido)` avisa en cuanto sale cada una; si no unen bien, vuelve a avisar."""
        self.soft, self.got, self.cfg = soft, got, cfg         # `cfg` = dónde están los relieves de SCULPT
        self.engine, self.doc, self.shop, self.ring = engine, doc, shop, R.clean(doc["ring"])
        self.progress, self.cancel, self._made, self._error, self.why, self.sink = progress, cancel, {}, "", "", 0.0

    def _solid(self, cast: dict | None, sink: float, mesh: dict = FINE) -> Solid:
        if PC.ours(self.ring):
            parts = {"": self._one(R.build(self.ring, cast=cast), mesh), **{o["id"]: self._one(o["part"], mesh) for o in PC.others(self.ring, cast)}}
            return assembled(self.ring, parts, cast)
        return self._one(R.build(self.ring, cast=cast, sink=sink), mesh)

    def _one(self, part: dict, mesh: dict) -> Solid:
        r = self.engine.call("rebuild", {**D.plan(part, files=HD.bodies(self.cfg)), "topology": False, "mesh": mesh}, None, self.progress, self.cancel, self.soft)
        bad = C.solid(r)
        if bad:
            raise MakeError("El motor no ha podido hacer la pieza: " + "; ".join(i.text for i in bad))
        pos, tri = X.read_mesh(os.path.join(r["dir"], r["mesh"]["file"]), r["mesh"])
        if not X.check(pos, tri)["closed"]:
            raise MakeError("La malla no queda cerrada")
        got = {f["id"]: f for f in part["features"] if f["type"] == "relief"}
        cuts = tuple({"what": RA.label(f["art"]) if f.get("art") else "", "left": i["left"] if i["deep"] else None, "past": bool(i["past"])}
                     for k, i in (r.get("reliefs") or {}).items() if (f := got.get(k)))
        return Solid(r["body"]["volume"], pos, tri, cuts=cuts)

    def _carved(self, s: Solid, r, cast: dict | None) -> Solid:
        """La pieza con el relieve de SCULPT encima; su volumen, el exacto más lo que añade o quita la malla."""
        from . import relief as RL
        if s.parts:
            one = self._carved(s.parts[""], r, cast)
            return assembled(self.ring, {**s.parts, "": one}, cast)
        pos, tri = r.refine(*RL._whole(s.pos, s.tri), RL.outer(self.ring, cast))
        out = r.on(self.ring, pos, tri, cast)
        if not X.check(out, tri)["closed"]:
            raise MakeError("Con el relieve de SCULPT la malla no queda cerrada")
        return Solid(s.volume + _volume(out, tri) - _volume(pos, tri), out, tri, cuts=s.cuts)

    def _make(self) -> None:
        """La terminada y, si el taller ha dado sus datos, la fundida: las dos con el engaste igual de hundido. A veces el motor no sabe unir dos
        curvas que casi se rozan; con unas décimas más dentro del aro, que no se ven, sí."""
        if self._made or self._error:
            return
        try:
            cast, self.why = V.cast(self.ring, self.shop), ""
        except ValueError as e:
            cast, self.why = None, str(e)
        sinks = R.SINKS if not PC.ours(self.ring) and (self.ring["stone"] or self.ring["groups"]) else (0.0,)
        if HD.made(self.ring):                                 # con lo de FORMS encima cada intento es lento: el que valió antes, y uno más
            first = HD.form(self.ring).get("sink", sinks[0])
            sinks = (first, *(s for s in sinks if s != first))[:2]
        for sink in sinks:
            try:
                got, r = {}, None
                if HD.relief(self.ring):
                    from . import relief as RL
                    try:
                        r = RL.load(self.cfg, HD.relief(self.ring))
                    except ValueError as e:
                        raise MakeError(str(e)) from None
                for k, c in (("finished", None), ("cast", cast)):
                    if k == "finished" or c:
                        got[k] = self._solid(c, sink)
                        if r is not None:                      # la exacta se guarda: sobre ella se vuelve a esculpir
                            got[k + "_bare"], got[k] = got[k], self._carved(got[k], r, c)
                        if self.got:
                            self.got(k, got[k])
            except MakeError as e:
                self._error = self._error or str(e)
                continue
            self._made, self._error, self.sink = got, "", sink
            return

    def state(self) -> tuple:
        """Lo hecho, para dárselo a otro `Job` del mismo anillo (`take`) y no repetirlo."""
        self._make()
        return self._made, self._error, self.why, self.sink

    def take(self, state: tuple) -> Job:
        self._made, self._error, self.why, self.sink = state
        return self

    def _get(self, key: str) -> Solid:
        self._make()
        if self._error:
            raise MakeError(self._error)
        if key not in self._made:
            raise MakeError(self.why)
        return self._made[key]

    def finished(self) -> Solid:
        return self._get("finished")

    def rough(self) -> Solid:
        """La terminada, sin el relieve y con triángulos más grandes: de ahí sale la figura de SCULPT."""
        from .relief import ROUGH
        self._get("finished")
        return self._one(R.build(self.ring), ROUGH) if PC.ours(self.ring) else self._solid(None, self.sink, ROUGH)

    def cast(self) -> Solid:
        """La pieza fundida. `MakeError` si falta algún dato del taller."""
        return self._get("cast")

    def form(self) -> dict:
        """El documento de FORMS de la joya terminada, tal como se ha hecho aquí."""
        self._get("finished")
        return R.document(self.ring, self.doc["name"], self.sink)

    def issues(self) -> list[C.Issue]:
        """Lo de la receta y lo que falta para poder fundirla; el sólido, si no sale, también es un aviso."""
        if PC.ours(self.ring) or HD.made(self.ring):           # el peso de un pendiente y lo que queda bajo un grabado, con el sólido de verdad
            self._make()
        out = C.ring(self.ring, SH.limits(self.shop), self._made["finished"].volume if self._made else None, SH.get(self.shop, "density", self.ring["metal"]))
        out += C.engraved(self.ring, self._made["finished"].cuts, SH.limits(self.shop)) if self._made else []
        lost = V.missing(self.ring, self.shop)
        if HD.relief(self.ring) and self.cfg:
            from . import relief as RL
            out += RL.issues(self.ring, self.shop, self.cfg)
        out += [C.Issue("shop", C.MISSING, "Taller", f"Falta de tu taller: {t}", "Sin él no se puede preparar el archivo para imprimir") for t in lost]
        self._make()
        if self._error or (self.why and not lost):
            out.append(C.Issue("solid", C.STOP, "Pieza", self._error or self.why))
        return sorted(out, key=lambda i: (C.STOP, C.ASK, C.MISSING).index(i.level))

    def cost(self) -> CO.Cost:
        d = self.doc
        return CO.cost(self.ring, self.shop, self.finished().volume, self.cast().volume, d["stones_price"], bool(d["plating"]), d["mark"], d["bought_price"])

    def write_print(self, path: str) -> dict:
        """El modelo para la impresora de cera. Devuelve lo que mide y dónde ha quedado."""
        kind = os.path.splitext(path)[1].lower()
        if kind not in (".stl", ".3mf"):
            raise MakeError("El modelo para imprimir se guarda en STL o 3MF")
        s, k = self.cast(), V.scale(self.ring, self.shop)
        if s.parts:
            return self._print_parts(s, k, kind, path)
        pos, want, path = s.pos * k, s.volume * k ** 3, free(path)
        tmp = path + ".part"
        try:
            if kind == ".stl":
                X.write_stl(tmp, distinct(pos), s.tri)
                back = X.read_stl(tmp)
            else:
                X.write_3mf(tmp, [(pos, s.tri)], self.doc["name"])
                back = X.read_3mf(tmp)
            c, size, goal = X.check(*back), inner_size(back[0]), V.sizes(self.ring, self.shop)["print"]
            if not c["closed"] or abs(_volume(*back) / want - 1) > 0.005:
                raise MakeError("El archivo no sale igual que la pieza al volver a leerlo: no se guarda")
            if abs(size - goal) > 0.02:
                raise MakeError(f"El hueco del dedo mide {coma(size):.2f} mm y tenía que medir {coma(goal):.2f}: no se guarda")
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        return {"path": path, "size": size, "volume": want, "tris": len(s.tri), "bbox": np.ptp(pos, axis=0).tolist(), "note": NOTE}

    def _print_parts(self, s: Solid, k: float, kind: str, path: str) -> dict:
        """Todas las piezas que se funden, sueltas y en fila, cada una tantas veces como hace falta. Lo que se compra hecho no va."""
        many = PC.counts(self.ring)
        out, names, want, path = [], [], 0.0, free(path)
        for (p, n), at in zip(((s.parts[i], n) for i, n in many.items() for _ in range(n)), _spread_out([np.ptp(s.parts[i].pos, axis=0) * k for i, n in many.items() for _ in range(n)])):
            out.append((p.pos * k - (p.pos * k).min(axis=0) + at, p.tri))
        for i, n in many.items():
            names += [PC.called(self.ring, i)] * n
            want += n * s.parts[i].volume * k ** 3
        tmp = path + ".part"
        try:
            if kind == ".stl":
                p, t = QP.join(out)
                X.write_stl(tmp, distinct(p), t)
                back = X.read_stl(tmp)
            else:
                X.write_3mf(tmp, out, self.doc["name"], names)
                back = X.read_3mf(tmp)
            c, (what, goal) = X.check(*back), QP.span(self.ring, V.cast(self.ring, self.shop))
            if not c["closed"] or abs(_volume(*back) / want - 1) > 0.005:
                raise MakeError("El archivo no sale igual que las piezas al volver a leerlo: no se guarda")
            size = _measured(self.ring, s.parts[""].pos) * k
            if not HD.made(self.ring) and abs(size - goal * k) > 0.05:
                raise MakeError(f"«{what}» mide {coma(size):.2f} mm y tenía que medir {coma(goal * k):.2f}: no se guarda")
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        return {"path": path, "size": size, "volume": want, "tris": sum(len(t) for _p, t in out), "bbox": np.ptp(np.concatenate([p for p, _t in out]), axis=0).tolist(),
                "note": NOTE, "pieces": len(out)}

    def write_reference(self, path: str) -> str:
        """La joya terminada con las piedras en su sitio, a tamaño real. Es para mirar y medir, no para fundir."""
        s, path = self.finished(), free(path)
        meshes, names = [(s.pos, s.tri)], ["Joya terminada (no fundir)"]
        for p, pos, tri in stone_meshes(self.ring):
            meshes.append((pos, tri))
            names.append(stone_text(p["stone"]))
        tmp = path + ".part"
        try:
            X.write_3mf(tmp, meshes, self.doc["name"], names)
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        return path


def assembled(ring: dict, parts: dict, cast: dict | None) -> Solid:
    """La joya montada con sus piezas: el volumen es la suma de todas las que lleva."""
    many, out, kind = PC.counts(ring), [], []
    for k, m, at in PC.layout(ring, cast):
        out.append(PC.turned(m, at, parts[k].pos, parts[k].tri))
        kind.append(np.full(len(parts[k].tri), QP.NAMES.index("loose" if k else "band"), np.int8))
    return Solid(sum(n * parts[k].volume for k, n in many.items()), *QP.join(out), parts, parts[""].cuts, np.concatenate(kind))


def _spread_out(boxes: list, gap: float = 3.0) -> list:
    """Dónde va la esquina de cada pieza, en filas, sin tocarse."""
    side = max(80.0, max(b[0] for b in boxes) + 1)
    out, x, y, row = [], 0.0, 0.0, 0.0
    for b in boxes:
        if x and x + b[0] > side:
            x, y, row = 0.0, y + row + gap, 0.0
        out.append(np.array([x, y, 0.0]))
        x, row = x + b[0] + gap, max(row, b[1])
    return out


def _measured(ring: dict, pos: np.ndarray) -> float:
    """La medida de `quick_pieces.span`, en la malla."""
    if ring["kind"] == "bracelet" and ring["base"] in PC.RIGID:
        b = pos[np.abs(pos[:, 2]) < np.ptp(pos[:, 2])]         # por dentro: de los dos radios del óvalo, medidos en su ancho libre
        big, small = PC.radii(1.0)
        v, r = PC.values(ring), np.hypot(b[:, 0], b[:, 2] + PC.values(ring)["centro"])
        front = float(r[b[:, 2] > v["radio_lado"] * 0.8].min())
        side = b[np.abs(b[:, 2]) < 0.6 * v["radio_lado"]]
        lat = float(np.hypot(np.abs(side[:, 0]) - v["centro"], side[:, 2]).min())
        return math.pi * (front + lat)
    return float(np.ptp(pos[:, 0 if ring["kind"] == "bracelet" or ring["base"] == "hoop" else 1]))


def _volume(pos, tri) -> float:
    a, b, c = (pos[tri[:, k]] for k in range(3))
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6)


def stone_meshes(ring: dict, one: bool = False) -> list[tuple]:
    """Las gemas en los ejes de la joya, con sus esquinas soldadas: [(ficha de su sitio, puntos, triángulos)]. `one` = solo las de la pieza principal y en sus ejes."""
    out, cut = [], {}
    for p in PC.stones(R.clean(ring)) if one and PC.ours(ring) else R.stones_at(ring):
        k = tuple(p["stone"].items())
        if k not in cut:
            pos, tri, _n = ST.mesh(p["stone"], girdle=True)
            cut[k] = X.weld(pos, tri)
        pos, tri = cut[k]
        out.append((p, pos @ p["m"] + p["at"], tri))
    return out


def stone_text(stone: dict) -> str:
    s = ST.clean(stone)
    ct = ST.carats(s)
    size = f"{coma(s['w']):.2f} mm" if s["cut"] == "brilliant" else f"{coma(s['l']):.2f} × {coma(s['w']):.2f} mm"
    return f"{ST.gem(s['gem'])['name']} · {ST.CUTS[s['cut']]['name'].lower()} · {size}" + (f" · {coma(sum(ct) / 2):.2f} ct calculados" if ct else "")
