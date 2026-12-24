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

from forms import doc as D
from forms import export as X
from textos import coma

from . import checks as C
from . import cost as CO
from . import hand as HD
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


def free(path: str) -> str:
    """La misma ruta, o con -2, -3… si ya está."""
    base, ext = os.path.splitext(path)
    n = 1
    while os.path.exists(path):
        n += 1
        path = f"{base}-{n}{ext}"
    return path


def inner_size(pos: np.ndarray) -> float:
    """El perímetro del hueco del dedo medido en la malla."""
    return 2 * math.pi * float(np.hypot(pos[:, 0], pos[:, 2]).min())


class Job:
    def __init__(self, engine, doc: dict, shop: dict, progress=None, cancel=None, soft=None, got=None, cfg: str = ""):
        """`soft` = otro `Event`: lo deja sin parar el motor. `got(versión, sólido)` avisa en cuanto sale cada una; si no unen bien, vuelve a avisar."""
        self.soft, self.got, self.cfg = soft, got, cfg         # `cfg` = dónde están los relieves de SCULPT
        self.engine, self.doc, self.shop, self.ring = engine, doc, shop, R.clean(doc["ring"])
        self.progress, self.cancel, self._made, self._error, self.why, self.sink = progress, cancel, {}, "", "", 0.0

    def _solid(self, cast: dict | None, sink: float, mesh: dict = FINE) -> Solid:
        r = self.engine.call("rebuild", {**D.plan(R.build(self.ring, cast=cast, sink=sink)), "topology": False, "mesh": mesh}, None, self.progress, self.cancel, self.soft)
        bad = C.solid(r)
        if bad:
            raise MakeError("El motor no ha podido hacer la pieza: " + "; ".join(i.text for i in bad))
        pos, tri = X.read_mesh(os.path.join(r["dir"], r["mesh"]["file"]), r["mesh"])
        if not X.check(pos, tri)["closed"]:
            raise MakeError("La malla no queda cerrada")
        return Solid(r["body"]["volume"], pos, tri)

    def _carved(self, s: Solid, r, cast: dict | None) -> Solid:
        """La pieza con el relieve de SCULPT encima; su volumen, el exacto más lo que añade o quita la malla."""
        from . import relief as RL
        from .rings import values
        pos, tri = r.refine(*RL._whole(s.pos, s.tri), values(self.ring, cast)["aro_fuera"])
        out = r.on(self.ring, pos, tri, cast)
        if not X.check(out, tri)["closed"]:
            raise MakeError("Con el relieve de SCULPT la malla no queda cerrada")
        return Solid(s.volume + _volume(out, tri) - _volume(pos, tri), out, tri)

    def _make(self) -> None:
        """La terminada y, si el taller ha dado sus datos, la fundida: las dos con el engaste igual de hundido. A veces el motor no sabe unir dos
        curvas que casi se rozan; con unas décimas más dentro del aro, que no se ven, sí."""
        if self._made or self._error:
            return
        try:
            cast, self.why = V.cast(self.ring, self.shop), ""
        except ValueError as e:
            cast, self.why = None, str(e)
        sinks = R.SINKS if self.ring["stone"] or self.ring["groups"] else (0.0,)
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
        return self._solid(None, self.sink, ROUGH)

    def cast(self) -> Solid:
        """La pieza fundida. `MakeError` si falta algún dato del taller."""
        return self._get("cast")

    def form(self) -> dict:
        """El documento de FORMS de la joya terminada, tal como se ha hecho aquí."""
        self._get("finished")
        return R.document(self.ring, self.doc["name"], self.sink)

    def issues(self) -> list[C.Issue]:
        """Lo de la receta y lo que falta para poder fundirla; el sólido, si no sale, también es un aviso."""
        out, lost = C.ring(self.ring, SH.limits(self.shop)), V.missing(self.ring, self.shop)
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
        return CO.cost(self.ring, self.shop, self.finished().volume, self.cast().volume, d["stones_price"], bool(d["plating"]), d["mark"])

    def write_print(self, path: str) -> dict:
        """El modelo para la impresora de cera. Devuelve lo que mide y dónde ha quedado."""
        kind = os.path.splitext(path)[1].lower()
        if kind not in (".stl", ".3mf"):
            raise MakeError("El modelo para imprimir se guarda en STL o 3MF")
        s, k = self.cast(), V.scale(self.ring, self.shop)
        pos, want, path = s.pos * k, s.volume * k ** 3, free(path)
        tmp = path + ".part"
        try:
            if kind == ".stl":
                X.write_stl(tmp, pos, s.tri)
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


def _volume(pos, tri) -> float:
    a, b, c = (pos[tri[:, k]] for k in range(3))
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6)


def stone_meshes(ring: dict) -> list[tuple]:
    """Las gemas en los ejes de la joya, con sus esquinas soldadas: [(ficha de su sitio, puntos, triángulos)]."""
    out, cut = [], {}
    for p in R.stones_at(ring):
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
