"""VECTOR · dibujos con miles de objetos (un plano grande): el trabajo largo se hace a ratos para que la ventana no se pare (D-531).

- `Paint`: la imagen del lienzo pintada por tandas; el resultado es el mismo que `vector_render.paint_document`. Mientras tanto el lienzo
  enseña lo último que tenía, movido con la vista (`vector_canvas._paint_in_turns`).
- `Saver(vista)`: el guardado automático, por tandas. Escribe lo mismo que `vector_model.save`; si el dibujo cambia a media tanda, se deja y
  vuelve a empezar cuando el temporizador de siempre toque.
- `content_box`: la caja de lo dibujado, de una pasada.

`is_big(doc)` decide: por debajo de `FROM` objetos todo va como siempre."""
from __future__ import annotations

import contextlib
import gc
import json
import os
import sys
import time

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QPainter

import vector_geom as VG
import vector_model as VM
import vector_render as VR

FROM = 3000                         # objetos a partir de los que se trabaja a ratos
TURN = 0.08                         # segundos por tanda
RUN = 48                            # objetos entre dos miradas al reloj
MAX_MISSED = 60.0                   # segundos sin poder acabar de guardar porque no paras de cambiar cosas
CHUNK = 400                         # objetos que se escriben de una vez al guardar


_fast = [0, 0.0, True]


@contextlib.contextmanager
def fair():
    """Mientras un hilo trabaja: Python le cambia el turno a la ventana cada medio milisegundo, no cada cinco (cada línea que pinta Qt pide
    el turno, y con cinco una regla tarda un segundo) y no para a repasar la memoria, que con millones de datos es otro segundo."""
    if not _fast[0]:
        _fast[1:] = [sys.getswitchinterval(), gc.isenabled()]
        gc.disable()
        sys.setswitchinterval(0.0005)
    _fast[0] += 1
    try:
        yield
    finally:
        _fast[0] -= 1
        if not _fast[0]:
            sys.setswitchinterval(_fast[1])
            if _fast[2]:
                gc.enable()


def is_big(doc: dict | None) -> bool:
    if not doc:
        return False
    n = 0
    todo = [doc["root"]]
    while todo:
        kids = todo.pop().get("children") or ()
        n += len(kids)
        if n >= FROM:
            return True
        todo += [k for k in kids if k.get("children")]
    return False


def once(canvas, name: str, fn):
    """Lo que da `fn()` mirando todo el dibujo, una sola vez por revisión si es enorme (cada panel lo pide por su cuenta)."""
    if not canvas.is_big():
        return fn()
    key = (canvas._doc_rev, id(canvas.doc))
    if getattr(canvas, "_once", (None,))[0] != key:
        canvas._once = (key, {})
    got = canvas._once[1]
    if name not in got:
        got[name] = fn()
    return got[name]


# ------------------------------------------------------------------ pintar

def _plain(n: dict, op: float) -> bool:
    """Un grupo que se puede pintar por partes: nada se compone sobre el conjunto."""
    import vector_compose as VCP
    return n.get("type") == "group" and not (n.get("fx") or n.get("symmetry") or n.get("clip") or VCP.needs_layer(n, op))


def _steps(kids: list, M, op: float, tech: bool, skip):
    """Tandas de hermanos seguidos: (matriz, opacidad, ¿capa técnica?, nodos). Un recorte nunca se separa de su base."""
    import vector_technical as VTE
    run, i = [], 0
    while i < len(kids):
        n = kids[i]
        j = i + 1
        while j < len(kids) and kids[j].get("clip"):
            j += 1
        if j == i + 1 and len(n.get("children") or ()) > RUN and _plain(n, op):
            if run:
                yield M, op, tech, run
                run = []
            if n.get("visible", True) and not (skip and n["id"] in skip):
                o = op * float(n.get("opacity", 1.0))
                if o > 0.001:
                    yield from _steps(list(n["children"]), VR.qtransform(n.get("transform", VM.IDENTITY)) * M, o,
                                      VTE.is_technical(n) if n.get("layer") else tech, skip)
        else:
            if n.get("layer") and run:                                   # cada capa sabe si es técnica: no se mezcla con otra
                yield M, op, tech, run
                run = []
            run += kids[i:j]
            if len(run) >= RUN or n.get("layer"):
                yield M, op, VTE.is_technical(n) if n.get("layer") else tech, run
                run = []
        i = j
    if run:
        yield M, op, tech, run


class Paint:
    """Pinta el documento en `pm` por tandas. `base(q)` dibuja antes lo de debajo (mesas, cuadrícula…); `view` = la vista (QTransform)."""

    def __init__(self, key, doc: dict, pm, view, base=None, skip=None):
        self.key, self.doc, self.pm, self.view, self.base, self.skip = key, doc, pm, view, base, skip
        self.steps, self.done, self.began = None, False, time.perf_counter()

    def run(self, budget: float = TURN) -> bool:
        """Una tanda. True cuando ya está todo."""
        if self.done:
            return True
        t = time.perf_counter()
        q = QPainter(self.pm)
        q.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        try:
            if self.steps is None:
                if self.base is not None:
                    self.base(q)
                self.steps = _steps(list(VM.layers(self.doc)), VR.qtransform(VM.IDENTITY), 1.0, False, self.skip)
            q.setTransform(self.view)
            with VR.on_screen(q, self.doc):
                for M, op, tech, nodes in self.steps:
                    VR.paint_run(q, M, op, tech, nodes, self.skip)
                    if time.perf_counter() - t > budget:
                        return False
            self.done = True
            return True
        finally:
            q.end()


# ------------------------------------------------------------------ guardar

class Saver(QObject):
    """El guardado automático por tandas. `start()` → False si no hace falta o el dibujo es pequeño: se guarda como siempre."""

    def __init__(self, view):
        super().__init__(view)
        self.view, self.job, self.missed = view, None, None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._turn)

    def start(self) -> bool:
        v = self.view
        if not v.path or not v.history.dirty or v.history.active is not None or not is_big(v.doc):
            return False
        self.job = (v.doc, v.path, v.canvas._doc_rev, _pieces(v.doc), [])
        self.timer.start(0)
        return True

    def stop(self) -> None:
        self.job = None
        self.timer.stop()

    def _turn(self) -> None:
        if self.job is None:
            return
        v = self.view
        doc, path, rev, pieces, out = self.job
        t = time.perf_counter()
        if v.doc is not doc or v.path != path or v.canvas._doc_rev != rev or not v.history.dirty:
            self.job = None                                    # ha cambiado: su cambio ya ha puesto en marcha otro guardado
            self.missed = self.missed or t
            if t - self.missed > MAX_MISSED and v.doc is doc and v.path == path:      # sin una sola pausa: mejor una parada que perderlo
                self.missed = None
                v.save_now()
            return
        for p in pieces:
            if p is None:                                      # lleva pinturas: sus píxeles se guardan con el documento
                self.job = None
                v.save_now()
                return
            out.append(p)
            if time.perf_counter() - t > TURN:
                self.timer.start(1)
                return
        self.job = self.missed = None
        v._saved_by_turns(out)


def _dumps(x) -> str:
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"))


def _pieces(doc: dict):
    """El texto de `vector_model.save(doc)` a trozos, o None si el dibujo lleva pinturas."""
    root = doc["root"]
    mark = "\x00hijos\x00"
    head = _dumps(dict(doc, root=dict(root, children=mark)))
    yield None if '"type":"raster"' in head else head[:(at := head.index(_dumps(mark)))]
    yield "["
    for i, L in enumerate(root["children"]):
        kids = L.get("children")
        if not isinstance(kids, list) or len(kids) <= CHUNK:
            p = _dumps(L)
            yield None if '"type":"raster"' in p else ("," if i else "") + p
            continue
        h = _dumps(dict(L, children=mark))
        cut = h.index(_dumps(mark))
        yield None if '"type":"raster"' in h else ("," if i else "") + h[:cut] + "["
        for k in range(0, len(kids), CHUNK):
            p = _dumps(kids[k:k + CHUNK])[1:-1]
            yield None if '"type":"raster"' in p else ("," if k else "") + p
        yield "]" + h[cut + len(_dumps(mark)):]
    yield "]" + head[at + len(_dumps(mark)):]


def text(doc: dict) -> list[str] | None:
    """Todos los trozos de una vez, o None si lleva pinturas."""
    out = list(_pieces(doc))
    return None if None in out else out


def write(parts: list[str], path: str) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.writelines(parts)
    os.replace(tmp, path)


# ------------------------------------------------------------------ caja

def content_box(doc: dict):
    """Como `vector_svg.content_bbox`; un trazado sin girar se mide por sus puntos de control (la caja puede salir un pelo mayor)
    y un texto, por sus letras: es para encuadrar la vista."""
    x0 = y0 = float("inf")
    x1 = y1 = float("-inf")

    def rec(n, m):
        nonlocal x0, y0, x1, y1
        if not n.get("visible", True):
            return
        t = n.get("type")
        own = n.get("transform")
        if own and tuple(own) != tuple(VM.IDENTITY):
            m = VG.mul(m, own)
        if t == "group":
            for c in n.get("children") or ():
                rec(c, m)
            return
        if t == "line":
            ps = ((n["x1"], n["y1"]), (n["x2"], n["y2"]))
        elif t == "ellipse" and "cx" in n:
            ps = ((n["cx"] - n["rx"], n["cy"] - n["ry"]), (n["cx"] + n["rx"], n["cy"] - n["ry"]),
                  (n["cx"] + n["rx"], n["cy"] + n["ry"]), (n["cx"] - n["rx"], n["cy"] + n["ry"]))
        elif t == "path":
            ps = [c[k] for s in n["subs"] for c in s["nodes"] for k in ("p", "i", "o")]
        elif t == "text" and not n.get("on_path"):              # a ojo: medir miles de textos tarda segundos
            rows = str(n.get("text", "")).split("\n")
            s = float(n["size"])
            w = max(len(r) for r in rows) * s * 0.6
            ax = {"center": 0.5, "right": 1.0}.get(n.get("align"), 0.0)
            l, top = n["x"] - ax * w, n["y"] - s
            r, bot = l + w, n["y"] + ((len(rows) - 1) * n.get("line_height", 1.2) + 0.25) * s
            ps = ((l, top), (r, top), (r, bot), (l, bot))
        else:
            b = VG.visual_bbox(doc, n["id"])
            if b:
                x0, y0, x1, y1 = min(x0, b[0]), min(y0, b[1]), max(x1, b[2]), max(y1, b[3])
            return
        a, b, c, d, e, f = m
        for x, y in ps:
            X, Y = a * x + c * y + e, b * x + d * y + f
            if X < x0:
                x0 = X
            if X > x1:
                x1 = X
            if Y < y0:
                y0 = Y
            if Y > y1:
                y1 = Y
    root = doc["root"].get("transform", VM.IDENTITY)
    for L in VM.out_layers(doc):
        rec(L, root)
    return (x0, y0, x1, y1) if x1 >= x0 else None
