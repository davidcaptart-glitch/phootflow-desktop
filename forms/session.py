"""Un documento abierto: la receta de su pieza, deshacer y rehacer, y el sólido que se enseña (sin Qt).

Si un cambio deja sin contorno, sin agujero o sin cara a la pieza, se sigue enseñando **el último sólido bueno** y
`failed` dice qué operación y dónde (§6.10). Si solo falla un redondeo, un chaflán o la hélice de una rosca, se enseña la pieza sin él, con el fallo a la vista.
Si el motor se cae, nada cambia: ni la receta ni lo que se enseña.
"""
from __future__ import annotations

import copy

from . import doc as D
from . import helpers as HE
from . import section as SEC
from . import sketch_place as SP

GEM_SECONDS = 150.0                                          # un pavé, o un carril en toda la vuelta
SOFT = ("fillet", "chamfer", "bar", "seam")                  # lo que puede faltar sin que la pieza deje de ser la pieza

TOOLED = ("extrude", "revolve", "hole", "slot", "tube", "sweep", "loft", "gear")              # lo que hace su herramienta aparte y luego la suma o la resta


def hard(part: dict, failed: list[dict]) -> list[dict]:
    """Los fallos que cambian la forma. De una pieza soldada se enseña lo que sale, y se dice lo que no; una hélice que no sale es solo un aviso."""
    w = part.get("weld") or {}
    kinds = {**{x["id"]: "bar" for k in ("members", "plates") for x in w.get(k, ())}, **{x["id"]: "seam" for x in w.get("beads", ())},
             **{f["id"]: f.get("type") for f in part["features"]}}
    return [f for f in failed if kinds.get(f["feature"]) not in SOFT and f["code"] != "helix"]


class Session:
    def __init__(self, engine, doc: dict | None = None, mesh: dict | None = None,
                 files: str | None = None):
        self.engine, self.doc, self.mesh = engine, doc or D.new_form(), mesh
        self.simple = True                          # las roscas modeladas, sin su hélice mientras se edita
        self.files = files                          # la carpeta del documento: ahí están los cuerpos importados
        self.result: dict | None = None             # lo último que ha dicho el motor
        self.shown: dict | None = None              # lo que se enseña: el último sólido bueno
        self.stale = False                          # lo que se enseña no es lo que dice la receta
        self.error = ""                             # el motor no ha podido (se cayó, tardó…)
        self._undo: list[tuple[str, dict]] = []
        self._redo: list[tuple[str, dict]] = []

    @property
    def part(self) -> dict:
        """La pieza que se enseña: la que cambian los gestos."""
        return D.first(self.doc)

    @property
    def failed(self) -> list[dict]:
        return (self.result or {}).get("failed", [])

    def rebuild(self, seconds: float | None = None, cancel=None, progress=None, soft=None) -> dict | None:
        from .engine import EngineError
        from .export import HELIX_SECONDS, helices
        if seconds is None and not self.simple and helices(self.part):
            seconds = HELIX_SECONDS
        elif seconds is None and any(f.get("spread") or f.get("hold") == "rail" for f in self.part["features"] if f["type"] == "gems"):
            seconds = GEM_SECONDS
        try:
            r = self.engine.call("rebuild", {**D.plan(self.part, common=self.doc["params"], files=self.files), "topology": True, "mesh": self.mesh,
                                             "simple": self.simple}, seconds, progress, cancel, soft)
        except EngineError as e:
            if e.code == "cancelled":
                self.stale = self.stale or soft is not None and soft.is_set()
                raise
            self.error, self.stale = str(e), True
            return None
        self.error, self.result = "", r
        self.stale = bool(hard(self.part, r["failed"]))
        if not self.stale or self.shown is None and r.get("body"):      # recién abierta con algo parado: se ve lo que sí sale, para poder arreglarlo
            self.shown = r
        return r

    def trial(self, fn, soft=None, cancel=None, seconds: float | None = None) -> dict:
        """Lo que saldría con `fn(pieza)`, sin cambiar nada. `fn` devuelve la operación que se prueba; `soft` lo deja a medias."""
        part = copy.deepcopy(self.part)
        fid = fn(part)
        r = self.engine.call("rebuild", {**D.plan(part, common=self.doc["params"], files=self.files), "topology": True, "mesh": self.mesh,
                                         "simple": True, "ghost": fid}, seconds, None, cancel, soft)
        r["trial"] = fid
        return r

    def peek(self, fn, fid: str, soft=None) -> dict | None:
        """La herramienta de la operación `fid` con `fn(pieza)` hecho: lo que añade o quita, sin operar con la pieza ni cambiar nada. De un croquis, la
        de la primera operación que lo usa. None = esa operación no tiene nada que enseñar así."""
        part = copy.deepcopy(self.part)
        fn(part)
        op = D.get(part, fid)
        if op["type"] == "sketch":
            op = next((f for f in part["features"] if f.get("sketch") == fid and not f.get("off")), None)
        if op is None or op["type"] not in TOOLED:
            return None
        plan = D.plan(part, op["id"], self.doc["params"], self.files)
        return self.engine.call("peek", {"steps": plan["steps"], "mesh": self.mesh}, soft=soft)

    def change(self, name: str, fn, progress=None, cancel=None, soft=None) -> dict | None:
        """`fn(pieza)` la cambia en un paso que se deshace y se rehace el sólido. Si `fn` falla o se cancela, no ha pasado nada. Con `soft` (se
        está escribiendo otra medida) lo escrito se queda en la receta y solo se deja el cálculo: `stale`."""
        from .engine import EngineError
        new = copy.deepcopy(self.doc)
        fn(D.first(new))
        SP.sync(D.first(new), D.first(self.doc))
        if new == self.doc:
            return self.result
        HE.remember(D.first(new), (self.result or {}).get("helpers"))
        redo = self._redo[:]
        self._undo.append((name, self.doc))
        self._redo.clear()
        self.doc = new
        try:
            return self.rebuild(None, cancel, progress, soft)
        except EngineError:                         # solo sale de ahí lo cancelado
            if soft is not None and soft.is_set():
                raise
            self.doc, self._redo = self._undo.pop()[1], redo
            raise

    def look(self, name: str, doc: dict) -> bool:
        """Otra forma de ver lo mismo (`forms.section`): un paso que se deshace, sin calcular nada."""
        if doc == self.doc:
            return False
        self._undo.append((name, self.doc))
        self._redo.clear()
        self.doc = doc
        return True

    def _move(self, a: list, b: list) -> str:
        if not a:
            return ""
        name, doc = a.pop()
        b.append((name, self.doc))
        was, self.doc = self.doc, doc
        if not SEC.same_solid(was, doc):
            self.rebuild()
        return name

    def undo(self) -> str:
        return self._move(self._undo, self._redo)

    def redo(self) -> str:
        return self._move(self._redo, self._undo)
