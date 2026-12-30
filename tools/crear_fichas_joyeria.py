"""Dibujos de las tarjetas de Joyería (`assets/jewelry/fichas/*.webp`), hechos con RENDER y con las mismas recetas que la ventana.

    python tools/crear_fichas_joyeria.py [carpeta]
    python tools/crear_fichas_joyeria.py --libre               # solo las de «Diseño libre»

Fondo transparente. Se rehacen al cambiar `rings`, `stones`, los materiales o la luz «Joyería».
"""
from __future__ import annotations

import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from jewelry import look as L  # noqa: E402
from jewelry import quick as Q  # noqa: E402
from jewelry import rings as R  # noqa: E402
from jewelry import stones as ST  # noqa: E402
from render3d import pbr  # noqa: E402
from render3d import scene as SC  # noqa: E402
from render3d import shots as SH  # noqa: E402
from render3d import still  # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("--") else os.path.join(HERE, "assets", "jewelry", "fichas")
BASE = {"size": 54, "metal": "gold750y", "stone": {"w": 6.5}, "setting": {"type": "prongs", "count": 6}}


def shoot(off, name: str, sc: dict, size, yaw=28.0, pitch=22.0, near: float = 1.0, at=None) -> None:
    s = SH.new(sc, size=size)
    s["transparent"] = True
    c = SH.camera(s)
    c.yaw, c.pitch = yaw, pitch
    c.dist *= near
    if at is not None:
        c.target = np.asarray(at, float)
    s["view"] = c.state()
    im = still.render(off, sc, s, 96).convertToFormat(QImage.Format.Format_RGBA8888)
    a = np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.bytesPerLine())[:, :im.width() * 4].reshape(im.height(), im.width(), 4)
    b = io.BytesIO()
    Image.fromarray(a.copy()).save(b, "WEBP", quality=88, method=6)
    with open(os.path.join(OUT, name + ".webp"), "wb") as f:
        f.write(b.getvalue())


def libre(off, ring) -> None:
    """Lo de «Diseño libre»: cada forma suelta (`suelta_*`), y cómo quedan las piedras (`puesta_*`). Con el sólido de verdad del motor de FORMS."""
    from forms import doc as D
    from forms import engine as E
    from forms import gestures as G
    from forms import stick as SK
    from tests import forms_parts as P
    from tests import test_forms_stick as TS
    eng, base = E.Engine(), L.scene(Q.mesh(R.clean(BASE)), BASE)

    def solid(part, gems=(), name="", size=(240, 160), only=False, **kw):
        r = eng.call("rebuild", {**D.plan(part), "topology": True, "mesh": {"deflection": 0.02, "angle": 8.0}})
        assert not r["failed"], (name, r["failed"])
        s, sc = G.Shown(r), SC.new_scene()
        sc["env"], sc["lights"] = base["env"], [] if not gems else base["lights"]
        if only:                                               # solo la forma, sin la placa en la que se apoya
            mine = [i for i, f in enumerate(s.faces) if f["kind"] != "plane" or f["center"][2] > 0.41]
            s.tri = s.tri[np.isin(s.face, mine)]
            k, inv = np.unique(s.tri, return_inverse=True)
            s.pos, s.nrm, s.tri = s.pos[k], s.nrm[k], inv.reshape(-1, 3)
        SC.add_object(sc, [SC.prim(L.up(s.pos), s.tri, L.up(s.nrm), None, SC.add_material(sc, L.metal("gold750y")))], "Pieza")
        import forms_gem_card as GC
        for g in GC.shown(part, {}, r) if gems else ():
            pos, nrm, tri = GC.mesh(g, False)
            SC.add_object(sc, [SC.prim(L.up(pos), tri, L.up(nrm), None, SC.add_material(sc, L.gem({"w": g["w"], "gem": g["gem"]})))], "Gema")
        shoot(off, name, sc, size, **kw)
    top = lambda part: max((f for f in P.call(eng, part)["topology"]["faces"] if f["kind"] == "plane"), key=lambda f: f["center"][2])  # noqa: E731
    for k in SK.SHAPES:
        part = D.new_part()
        a, b = 12.0, 12.0
        sk, _p, _l = P.rect_sketch(-a / 2, -b / 2, a, b, str(a), str(b))
        D.add(part, "extrude", sketch=D.add(part, "sketch", plane="XY", sketch=sk), op="new", distance=0.4)
        D.add(part, "stick", face=top(part)["ref"], p=[0, 0, 0.4], d=[1, 0, 0], shape=k, size=9 if k == "rope" else 8, sink=0.4)
        flat = k in ("heart", "star", "moon", "cross", "leaf", "flower", "disc")
        solid(part, name="suelta_" + k, only=True, yaw=-90.0 if k in ("star", "cross", "drop") else 0.0 if flat or k in ("bar", "drop", "rope") else 24.0, pitch=66.0 if flat else 38.0, near=1.32 if k in ("moon", "cross") else 1.15)
    for k, w, op in (("rail", 3.4, {"w": 1.9, "hold": "rail", "count": 5, "both": True, "gap": 0.1}), ("pave", 5.6, {"w": 1.4, "gap": 0.13, "spread": {"kind": "zone", "long": 15, "wide": 5.4}}),
                     ("bezel", 4.0, {"w": 2.6, "hold": "bezel", "count": 1})):
        part = TS.ring(w)
        f = max((f for f in P.call(eng, part)["topology"]["faces"] if f["kind"] == "cylinder"), key=lambda f: f["area"])
        x = 1.0 if op.get("both") else 0.0
        D.add(part, "gems", face=f["ref"], start=[x, 0, (10.5 ** 2 - x * x) ** 0.5], d=[1, 0, 0], gem="diamond", **op)
        solid(part, (1,), "puesta_" + k, (240, 200), yaw=34.0, pitch=34.0, near=0.5, at=L.up([0, 0, 8.6]))
    with open(os.path.join(HERE, "assets", "jewelry", "modelos.json"), encoding="utf-8") as fh:
        ms = {m["id"]: {"size": 54, "metal": "gold750y", **m["ring"]} for m in json.load(fh)["models"]}
    for k, m in (("one", "sol6"), ("row", "solrow"), ("halo", "halo")):
        ring("puesta_" + k, ms[m], yaw=34.0, pitch=34.0, near=0.6, at=L.up([0, 0, R.stone_at(R.clean(ms[m]))["z"] - 3.4]))
    eng.close()


def main() -> int:
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    os.makedirs(OUT, exist_ok=True)
    off = pbr.SceneOffscreen()
    if not off.ok:
        print("Sin OpenGL:", off.err)
        return 1

    def ring(name, r, size=(240, 200), **kw):
        r = R.clean(r)
        shoot(off, name, L.scene(Q.mesh(r), r), size, **kw)

    if "--libre" in sys.argv:
        libre(off, ring)
        off.close()
        return 0
    from jewelry import pieces as PC                           # colgantes, pendientes y pulseras
    for kind, bases in PC.BASES.items():
        for b in bases:
            r = {"kind": kind, "base": b, "metal": "gold750y"}
            yaw, pitch, near = {"pendant": (22.0, 12.0, 1.18), "earrings": (24.0, 14.0, 1.15), "bracelet": (20.0, 32.0, 0.95)}[kind]
            ring(f"base_{kind}_{b}", r, size=(400, 300), yaw=yaw, pitch=pitch, near=near)
    if "--bases" in sys.argv:
        off.close()
        return 0

    def head(r):
        return {"near": 0.56, "at": L.up([0, 0, R.stone_at(R.clean(r))["z"] - 2.4]), "pitch": 14.0}
    for k in R.BANDS:
        ring("aro_" + k, {"size": 54, "metal": "gold750y", "band": {"type": k, "width": 4.5, "thick": 1.9}}, yaw=62.0, pitch=16.0, near=0.8)
    for k, st in (("prongs4", {"type": "prongs", "count": 4}), ("prongs6", {"type": "prongs", "count": 6}), ("bezel", {"type": "bezel"})):
        r = {**BASE, "setting": st}
        ring("engaste_" + k, r, **head(r))
    ring("engaste_none", {"size": 54, "metal": "gold750y"})
    for g in ST.gems():
        r = {**BASE, "stone": {"w": 6.5, "gem": g["id"]}}
        ring("piedra_" + g["id"], r, **head(r))
        sc = SC.new_scene()                                    # la piedra sola, para «Piedras»
        pos, tri, nrm = ST.mesh({"w": 6.5, "gem": g["id"]})
        one = L.scene(Q.mesh(R.clean(BASE)), BASE)
        sc["env"], sc["lights"] = one["env"], []
        SC.add_object(sc, [SC.prim(L.up(pos), tri, L.up(nrm), None, SC.add_material(sc, L.gem({"w": 6.5, "gem": g["id"]})))], "Piedra")
        shoot(off, "gema_" + g["id"], sc, (240, 160), yaw=20.0, pitch=34.0, near=0.7)
    for cut in ST.CUTS:                                        # las formas, vistas por arriba
        s, sc = {"w": 6.5 if cut in ("brilliant", "cabochon") else 5.2, "cut": cut, "gem": "garnet" if cut == "cabochon" else "diamond"}, SC.new_scene()
        pos, tri, nrm = ST.mesh(s)
        sc["env"], sc["lights"] = L.scene(Q.mesh(R.clean(BASE)), BASE)["env"], []
        SC.add_object(sc, [SC.prim(L.up(pos), tri, L.up(nrm), None, SC.add_material(sc, L.gem(s)))], "Piedra")
        shoot(off, "forma_" + cut, sc, (300, 200), yaw=0.0, pitch=78.0, near=0.8)
    for m in ("gold750y", "gold750r", "gold750w", "silver925", "platinum950"):
        ring("metal_" + m, {**BASE, "metal": m}, size=(160, 200), near=0.88)
    with open(os.path.join(HERE, "assets", "jewelry", "modelos.json"), encoding="utf-8") as f:
        for m in json.load(f)["models"]:
            ring("modelo_" + m["id"], {"size": 54, "metal": "gold750y", **m["ring"]}, size=(400, 420))
    off.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
