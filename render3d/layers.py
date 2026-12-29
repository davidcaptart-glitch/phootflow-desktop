"""La toma por capas, para retocarla en EDITS (o en Photoshop): un solo PSD con la imagen y, debajo de ojos apagados, sus piezas.

    path = export(run)            # lo llama la cola con el formato «psd» (`queue.Run`)

- «Imagen»: la de siempre, a la vista. Encima, todo apagado: cada cosa se enciende cuando hace falta.
- «Objetos»: cada objeto recortado con su borde suave, con los mismos píxeles que la imagen.
- «Luces»: lo que da cada luz sola (y el entorno), en modo Trama: al encender una capa, esa luz sube. Sumar luces ya reveladas es aproximado.
- «Sombras»: lo que oscurecen las sombras de las luces, en modo Multiplicar.
- «Profundidad»: blanco lo cercano, negro lo lejano: para niebla o desenfocar.

Cada capa es otra pasada del mismo pintor (`render3d.still`): los recortes no salen de adivinar bordes en la imagen.
"""
from __future__ import annotations

import os

import numpy as np

from render3d import scene as SC
from render3d import still as ST

EXT, NAME = "psd", "PSD · por capas"
MASK, SHARE = 32, 0.4                        # muestras de un recorte, y qué parte de las de la imagen lleva cada luz
MOST = 40                                    # objetos con su capa: los más grandes; los demás van juntos


def objects(sc: dict, hidden=()) -> list[tuple[str, set]]:
    """(nombre, sus nodos) de cada pieza a la vista, el fondo aparte; si son muchas, juntas por el modelo del que vienen."""
    seen = {n["id"] for n in SC.visible_nodes(sc, set(hidden)) if n.get("mesh") and n.get("role") != "backdrop"}
    by, up = {n["id"]: n for n in sc["nodes"]}, {}
    for i in seen:
        r = i
        while len(seen) > MOST and by[r].get("parent") in by:
            r = by[r]["parent"]
        up.setdefault(r, set()).add(i)
    return [(n.get("name") or "Objeto", up[n["id"]]) for n in sc["nodes"] if n["id"] in up]


def _alone(sc: dict, li: dict | None) -> dict:
    """La escena con esa sola luz; None = solo la luz del entorno."""
    env = {**sc["env"], "show": False, "grad": None, "strength": sc["env"].get("strength", 1.0) if li is None else 0.0}
    mats = {k: {**m, "emissive_strength": 0.0} if li is not None else m for k, m in sc["materials"].items()}
    dark = SC.light("sun", id="nada", dir=[0, -1, 0], intensity=1e-9)          # sin ninguna, el pintor pondría la suya
    return {**sc, "env": env, "materials": mats, "lights": [li if li is not None else dark]}


def _array(img, n: int = 3) -> np.ndarray:
    from PySide6.QtGui import QImage
    return ST._pixels(img.convertToFormat(QImage.Format_RGBA8888 if n == 4 else QImage.Format_RGB888), n)


def _near_far(s: ST.Still, nodes: set) -> tuple[np.ndarray, float, float]:
    """Hacia dónde se aleja la cámara, y entre qué dos distancias están los objetos."""
    back = s.cam.axes()[2]
    wm, d = SC.world_matrices(s.sc), []
    for n in s.sc["nodes"]:
        if n["id"] in nodes:
            for p in s.sc["meshes"][n["mesh"]]["prims"]:
                q = np.asarray(p["pos"], float).reshape(-1, 3)
                lo, hi = q.min(axis=0), q.max(axis=0)
                q = np.array([[(lo, hi)[k][j] for j, k in enumerate(c)] for c in np.ndindex(2, 2, 2)])
                d.append((q @ wm[n["id"]][:3, :3].T + wm[n["id"]][:3, 3]) @ -back)
    d = np.concatenate(d)
    return -back, float(d.min()), float(d.max())


def export(run) -> str:
    from interchange.psd_write import PsdWriter
    from render3d import queue as Q
    t, sc, shot = run.task, run.sc, run.task["shot"]
    many = ST.QUALITY[t["quality"]][1]
    few = max(12, round(many * SHARE))
    hid = {n["id"] for n in sc["nodes"] if n.get("role") == "backdrop"} if shot["transparent"] or shot.get("plate") else set()
    objs = objects(sc)
    size = {k: sum(len(p["pos"]) for n in sc["nodes"] if n["id"] in ids for p in sc["meshes"][n["mesh"]]["prims"]) for k, (_n, ids) in enumerate(objs)}
    keep = sorted(sorted(size, key=size.get, reverse=True)[:MOST])
    if len(objs) > MOST:
        rest = set().union(*(objs[k][1] for k in size if k not in keep))
        objs = [objs[k] for k in keep] + [("Los demás", rest)]
    lights = [li for li in sc["lights"] if li["on"] and SC.power(li) > 0]
    masks = [objs[i:i + 3] for i in range(0, len(objs), 3)]
    total = many + few * (len(lights) + 1 + bool(lights)) + MASK * (len(masks) + 1)
    done, main = [0], {}

    def shoot(scene, sh, samples, setup=None, show=False):
        s = ST.Still(run.off.r, scene, sh, samples)
        try:
            if setup:
                setup(s)
            run.whole(s, lambda k: run.progress(0.95 * (done[0] + k) / total), show)
            done[0] += samples
            main.setdefault("exposure", s.exposure)
            img = s.image()
            if show and t.get("label"):
                from brand_core import mockups as MK
                img = MK.label(img)
            return img
        finally:
            s.release()
    first = shoot(sc, shot, many, None, True)
    run.preview(first)
    base = _array(first, 4 if first.hasAlphaChannel() else 3)
    h, w = base.shape[:2]
    fixed = {**shot, "auto": False, "exposure": main["exposure"], "glow": 0.0, "transparent": False}
    for k in ("plate", "ground_shadow"):
        fixed.pop(k, None)
    raw = {**fixed, "tone": "linear", "exposure": 0.0}

    def matte(colours, depth=None):
        def go(s):
            s.r.hidden = s.hidden = s.hidden | hid
            s.r.opts.update(matte=colours, shadows=False)
            if depth:
                s.r.opts["depth"] = _near_far(s, depth)
        return go

    def hide(s):
        s.r.hidden = s.hidden = s.hidden | hid
    black = {**sc, "env": {**sc["env"], "show": False, "grad": None, "bg": "#000000"}}
    psd = PsdWriter(w, h)
    psd.image(base, "Imagen")
    # objetos: tres por pasada, uno en cada canal
    g = psd.group("Objetos (recortados)", visible=False)
    inks = ((1, 0, 0), (0, 1, 0), (0, 0, 1))
    for some in masks:
        a = _array(shoot(black, raw, MASK, matte({i: inks[k] for k, (_n, ids) in enumerate(some) for i in ids})))
        for k, (name, _ids) in enumerate(some):
            _put(psd, np.dstack([base[..., :3], a[..., k]]), name, g)
    # luces
    g = psd.group("Luces (enciende una para subirla)", visible=False)
    for li in [None, *lights]:
        a = _array(shoot({**_alone(sc, li), "env": {**_alone(sc, li)["env"], "bg": "#000000"}}, fixed, few, hide))
        if a.max() > 2:
            psd.image(a, _light_name(li), blend="screen", visible=False, parent=g)
    if lights:
        def bare(s):
            hide(s)
            s.r.opts["shadows"] = False
        lit = _array(shoot(sc, fixed, few, bare)).astype(float)
        k = np.minimum(1.0, (base[..., :3].astype(float).sum(axis=2) + 6) / (lit.sum(axis=2) + 6))
        if base.shape[2] == 4:
            k = np.where(base[..., 3] < 255, 1.0, k)
        psd.image(np.repeat(np.uint8(k * 255 + 0.5)[..., None], 3, axis=2), "Sombras (más oscuras)", blend="multiply", visible=False)
    everything = set().union(*(ids for _n, ids in objs)) if objs else set()
    if everything:
        a = _array(shoot(black, raw, MASK, matte({}, everything)))
        psd.image(a, "Profundidad (blanco, lo cercano)", visible=False)
    run.check()
    path = Q.free_path(t["folder"], t["name"], EXT)
    flat = base[..., :3] if base.shape[2] == 3 else np.uint8(base[..., :3] * (base[..., 3:] / 255.0) + 255 - base[..., 3:])
    psd.save(path, flat)
    return path


def _light_name(li: dict | None) -> str:
    return "Entorno" if li is None else li.get("name") or "Luz"


def _put(psd, rgba: np.ndarray, name: str, group) -> None:
    """La capa, recortada a lo que ocupa. Lo que no se ve desde esta cámara no tiene capa."""
    a = rgba[..., 3] > 0
    if a.any():
        ys, xs = np.flatnonzero(a.any(axis=1)), np.flatnonzero(a.any(axis=0))
        psd.image(rgba[ys[0]:ys[-1] + 1, xs[0]:xs[-1] + 1], name, int(xs[0]), int(ys[0]), parent=group)
