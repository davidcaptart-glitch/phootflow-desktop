"""FORMS: los dibujos de lo guardado, para «Añadir pieza», «Abrir» y el inicio (D-264, D-265). Una pieza y un ensamblaje se dibujan igual: su
sólido, de tres cuartos. Se guardan en `<cfg>/forms/miniaturas` con la huella de lo que enseñan, así que cada uno se calcula una sola vez; si la pieza
cambia, su huella es otra. El sólido se rehace en otro hilo, de uno en uno; pintarlo, en el de la ventana.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import weakref

from PySide6.QtCore import QObject, QSize, Signal
from PySide6.QtGui import QIcon, QImage, QPixmap

import theme as T
from forms import assembly as A
from forms import colors as CO
from forms import doc as D
from forms import gestures as G
from forms import store as ST

ROUGH = {"deflection": 0.3, "angle": 20.0}
SIDE = QSize(224, 148)


def listing(cfg: str) -> list[dict]:
    """Piezas y ensamblajes guardados, lo último que se tocó primero; `kind` = «form», «weld» o «assembly»."""
    rows = [{**r, "kind": "weld" if r.get("kind") == "weld" else "form"} for r in ST.listing(cfg)] + [{**r, "kind": "assembly"} for r in ST.listing(cfg, A.STORE)]
    return sorted(rows, key=lambda r: -r["modified"])


def when(t: float, now: float | None = None) -> str:
    """«hoy», «ayer», «20/12» o «20/12/2025»."""
    a, b = time.localtime(t), time.localtime(now)
    if a[:3] == b[:3]:
        return "hoy"
    if a[:3] == time.localtime(time.mktime((*b[:3], 12, 0, 0, 0, 0, -1)) - 86400)[:3]:
        return "ayer"
    return time.strftime("%d/%m" if a[0] == b[0] else "%d/%m/%Y", a)


def _doc(cfg: str, row: dict) -> dict:
    store = A.STORE if row["kind"] == "assembly" else ST.STORE
    try:
        return store.read(store.path_of(cfg, row["id"]))
    except D.Newer:
        raise
    except (OSError, ValueError, TypeError, KeyError):
        good = ST.last_good(cfg, row["id"], store)
        if good is None:
            raise ValueError("No se puede leer") from None
        return good[0]


def solid(engine, cfg: str, row: dict) -> dict:
    """{size, image} si ya está dibujado; si no, {size, base, items: [(sólido, color, matriz, pieza)]} para pintarlo. `ValueError` si no tiene volumen."""
    doc = _doc(cfg, row)
    if row["kind"] == "assembly":
        parts = {p["id"]: p for p in doc["parts"]}
        seen = [(p.get("link", {}).get("sig") or p.get("features"), p["color"], CO.look_key(p)) for p in doc["parts"]], doc["params"], [(c["part"], c["m"]) for c in doc["copies"]]
    else:
        recipe = A._recipe(D.first(doc), doc["params"])
        seen = recipe
    base = os.path.join(cfg, "forms", "miniaturas", hashlib.sha256(json.dumps(seen, sort_keys=True).encode()).hexdigest()[:32])
    if T.THEME["id"] != T.NIGHT:                              # el dibujo lleva el fondo del aspecto: cada uno, el suyo
        base += "-" + T.THEME["id"]
    try:
        with open(base + ".json", encoding="utf-8") as f:
            size = json.load(f)["size"]
        if not QImage(base + ".png").isNull():
            return {"size": size, "image": base + ".png"}
    except (OSError, ValueError, KeyError, TypeError):
        pass
    if row["kind"] != "assembly":
        if not D.has_body(recipe["part"]):
            raise ValueError("Aún no tiene volumen")
        out = engine.call("rebuild", {**D.plan(recipe["part"], common=recipe["params"], files=ST.STORE.project_dir(cfg, row["id"])),
                                      "topology": True, "mesh": ROUGH, "simple": True})
        if not out["body"]:
            raise ValueError("Sin volumen")
        return {"size": [b - a for a, b in zip(*out["body"]["bbox"])], "image": "", "base": base, "items": [(G.Shown(out), recipe["part"]["color"], None, recipe["part"])]}
    a, got, looks = A.Assembly(engine, cfg, doc, ROUGH), {}, {}
    whole = True
    for pid in parts:
        try:
            looks[pid] = A.recipe(doc, a.folder, pid)["part"]
            got[pid] = G.Shown(a.info(pid))                   # la malla se lee ya: el motor solo guarda la de sus últimas llamadas
        except (ValueError, OSError):
            whole = False                                     # se dibuja lo que se pueda, y no se guarda
    items = [(got[c["part"]], parts[c["part"]]["color"], c["m"], looks[c["part"]]) for c in doc["copies"] if c["part"] in got]
    if not items:
        raise ValueError("No hay nada que dibujar")
    return {"size": None, "image": "", "base": base if whole else "", "items": items}


def plain(pm: QPixmap) -> QIcon:
    """El mismo dibujo también en la fila elegida: Qt lo teñiría de azul."""
    ic = QIcon(pm)
    ic.addPixmap(pm, QIcon.Selected)
    return ic


def _weak(p):
    """Avisa a `p` mientras exista, sin retenerlo."""
    ref = weakref.ref(p)

    def fn(*_a) -> None:
        if (x := ref()) is not None:
            x.retone()
    return fn


class Pictures(QObject):
    """Los dibujos que hagan falta, de uno en uno. `ready(id, {size, pixmap})`; `pixmap` nulo si no se puede dibujar."""
    ready = Signal(str, object)

    def __init__(self, engine, cfg: str, parent=None):
        super().__init__(parent)
        from forms_view import _Bg
        self.engine, self.cfg = engine, cfg
        self.bg = _Bg(self)
        self.got: dict[tuple, dict] = {}
        self._wait: list[dict] = []
        self._on = self._over = False
        self._gl = None
        self._last: list[dict] = []
        self._tone = 0                                         # cuántas veces ha cambiado el aspecto
        T.on_change(_weak(self))

    @staticmethod
    def key(row: dict) -> tuple:
        return row["id"], row["modified"]

    def of(self, row: dict) -> dict | None:
        return self.got.get(self.key(row))

    def want(self, rows: list[dict]) -> None:
        """Los que se ven ahora; los que se pidieron antes y ya no se ven se dejan."""
        self._last = list(rows)
        self._wait = [r for r in rows if r["state"] != "newer" and self.key(r) not in self.got]
        self._next()

    def retone(self) -> None:
        """Otro aspecto: los que se ven, con su fondo."""
        self.got.clear()
        self._tone += 1
        if not self._over:
            self.want(self._last)

    def _next(self) -> None:
        if self._on or self._over or not self._wait:
            return
        row = self._wait.pop(0)
        self._on, tone = True, self._tone

        def end(got, err):
            self._on = False
            if self._over:
                return
            if tone != self._tone:                             # cambió mientras se dibujaba: se repite
                self._wait = [r for r in self._last if r["state"] != "newer" and self.key(r) not in self.got]
                self._next()
                return
            pm = QPixmap()
            if err is None:
                pm = QPixmap(got["image"]) if got["image"] else self._draw(got)
            self.got[self.key(row)] = r = {"size": got["size"] if err is None else None, "pixmap": pm}
            self.ready.emit(row["id"], r)
            self._next()
        self.bg.run(lambda: solid(self.engine, self.cfg, row), end)

    def _draw(self, got: dict) -> QPixmap:
        from forms_assembly_canvas import full
        from render3d import scene as SC
        from render3d.pbr import SceneOffscreen
        if self._gl is None:
            self._gl = SceneOffscreen()
        if not self._gl.ok:
            return QPixmap()                                  # sin 3D: se elige por el nombre
        sc, mesh = SC.new_scene(), {}
        for s, color, m, part in got["items"]:
            at = G.ZUP if m is None else G.ZUP @ full(m)
            k = id(s)
            if k not in mesh:
                mesh[k] = SC.new_id()
                one = s.scene(color, part=CO.shown_whole(part))[0]
                sc["textures"].update(one["textures"])
                sc["materials"].update(one["materials"])
                sc["meshes"][mesh[k]] = {"name": "", "prims": [{n: v for n, v in q.items() if n != "lines"} for x in one["meshes"].values() for q in x["prims"]]}
            SC.add_node(sc, mesh[k], "", at)
        img = self._gl.render(sc, size=SIDE, opts={"bg": T.SURFACE_3, "grid": False})
        if got["base"]:
            try:
                os.makedirs(os.path.dirname(got["base"]), exist_ok=True)
                if img.save(got["base"] + ".png"):
                    with open(got["base"] + ".json", "w", encoding="utf-8") as f:
                        json.dump({"size": got["size"]}, f)
            except OSError:
                pass                                          # sin sitio donde guardarlo, se vuelve a pintar otro día
        return QPixmap.fromImage(img)

    def stop(self) -> None:
        self._over, self._wait = True, []
        if self._gl is not None:
            self._gl.close()
            self._gl = None
