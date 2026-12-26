"""Las fotos de la joya (sin ventana): las mismas en cada metal y piedra, de cerca y la vuelta en vídeo, con el pintor de RENDER.

    for t in tasks(ring, metals, gems, "whole", folder, …): make(off, t, stop)     # en un hilo con su `SceneOffscreen`

Todas salen con «Imagen de diseño»: la joya aún no existe. Lo hecho se guarda también reducido dentro del proyecto (`keep`) y solo vale mientras el
anillo no cambie (`album`): la ficha del cliente nunca enseña uno que ya no es.
"""
from __future__ import annotations

import hashlib
import json
import os
import time

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPainter

from ai_core.jobs import Cancelled
from render3d import motion as MO
from render3d import queue as RQ
from render3d import shots as SH

from . import gems as G
from . import look as L
from . import project as PJ
from . import quick as Q
from . import pieces as PC
from . import quick_pieces as QP
from . import rings as R
from . import stones as ST

LABEL = "Imagen de diseño"
KINDS = {"whole": "Entera", "close": "De cerca", "turn": "Vuelta en vídeo"}
BACKS = {"warm": ("Crema", "#EDE9E2"), "white": ("Blanco", "#FFFFFF"), "dark": ("Oscuro", "#12151D"), "mint": ("Verde agua", "#C9D6D8"), "rose": ("Rosa", "#E6CFC7")}
SIZES = {"web": ("Web", 1600), "print": ("Catálogo", 3000), "clear": ("Transparente", 3000)}
TURNS = {"tall": ("Vertical", [1080, 1920]), "square": ("Cuadrado", [1080, 1080])}
SECONDS = (4, 6, 8, 12)
YAW, PITCH = 28.0, 22.0
ZOOM = (1.5, 6.0)


def variant(ring: dict, metal: str, gem: str | None) -> dict:
    r = R.clean(ring)
    r["metal"] = metal
    if r["stone"] and gem:
        r["stone"]["gem"] = gem
    return r


def title(ring: dict) -> str:
    from . import words as W
    r = R.clean(ring)
    return W.metal(r["metal"]).capitalize() + (f" · {ST.gem(every[0][0]['gem'])['name'].lower()}" if (every := G.stones(r)) else "")


def scene(ring: dict, back: str = "warm", parts: dict | None = None) -> dict:
    """`parts` = la joya ya hecha por el motor; sin ella, el dibujo rápido, que no sabe de lo hecho a mano."""
    r = R.clean(ring)
    return L.scene(parts or Q.mesh(r), r, bg=BACKS[back][1])


def shot(sc: dict, ring: dict, kind: str = "whole", zoom: float = 3.0, light: float = 0.0, size=(1600, 1600), clear: bool = False, yaw: float = YAW, pitch: float = PITCH) -> dict:
    """La toma: entera, o acercada `zoom` veces a la piedra (o a lo alto del aro)."""
    s = SH.new(sc, LABEL, size)
    s["transparent"], s["exposure"] = clear, light
    c = SH.camera(s)
    c.yaw, c.pitch = yaw, pitch
    c.dist *= 1.06
    if kind == "close":
        c.target = target(ring)
        c.dist /= zoom
    s["view"] = c.state()
    return s


def target(ring: dict) -> np.ndarray:
    r = R.clean(ring)
    if PC.ours(r):
        got = R.stones_at(r)
        front = max(got, key=lambda p: p["m"][2] @ [0.35, -1.0, 0.2] + (p["at"][0] > 0) * 0.01)["at"] if got else np.array(QP.spots(r)["band"])
        return L.up(front)
    z = R.stone_at(r)["z"] - 0.12 * r["stone"]["w"] if r["stone"] else r["size"] / (2 * np.pi) + r["band"]["thick"] * bool(r["groups"])
    return L.up([0.0, 0.0, z])


def task(ring: dict, kind: str, folder: str, back: str = "warm", size: str = "web", zoom: float = 3.0, light: float = 0.0, seconds: int = 6, turn: str = "tall",
         name: str = "", quality: str = "normal", side: int = 0, parts: dict | None = None) -> dict:
    """Una foto (o el vídeo) por hacer. `side` = lado en píxeles, si no el de `size`."""
    r = R.clean(ring)
    sc = scene(r, back, parts)
    if kind == "turn":
        s = shot(sc, r, "whole", light=light, size=TURNS[turn][1])
        t = MO.turntable_task(s, folder, seconds, quality="draft")
    else:
        n = side or SIZES[size][1]
        s = shot(sc, r, kind, zoom, light, (n, n), size == "clear")
        t = RQ.task(s, folder, quality, "png" if size == "clear" else "jpg")
    t["name"] = RQ.task(s, folder, name=(f"{name} - " if name else "") + title(r).replace(" · ", " - ") + {"close": " - de cerca", "turn": " - vuelta"}.get(kind, ""))["name"]
    return {**t, "ring": r, "scene": sc, "what": kind}


def worn_task(ring: dict, parts: dict, view: str, folder: str, shirt: str = "navy", back: str = "warm", size: str = "web", name: str = "") -> dict:
    """La joya puesta en el maniquí (`worn`). El maniquí se prepara al hacerla, en su hilo."""
    from render3d import scene as SC

    from . import worn as WN
    r, n = R.clean(ring), SIZES[size][1]
    s = SH.new(SC.new_scene(), LABEL, (n, n))

    def build() -> tuple[dict, dict]:
        sc = WN.scene(r, parts, shirt, BACKS[back][1])
        return sc, {**WN.shot(sc, r, view, (n, n)), "id": s["id"], "name": s["name"]}
    t = RQ.task(s, folder, "normal", "jpg")
    t["name"] = RQ.task(s, folder, name=(f"{name} - " if name else "") + title(r).replace(" · ", " - ") + " - " + WN.VIEWS[view].lower())["name"]
    return {**t, "ring": r, "build": build, "what": "worn-" + view}


class _Run(RQ.Run):
    def stills(self, *a, **kw):
        for im in super().stills(*a, **kw):
            yield stamp(im)


def stamp(im: QImage) -> QImage:
    from brand_core import mockups as MK
    return MK.label(im, LABEL)


def make(off, t: dict, stop, progress=None, preview=None) -> str:
    """Hace una (con el contexto del hilo). `Cancelled` si `stop`; entonces no queda nada a medias."""
    def check():
        if stop.is_set():
            raise Cancelled()
    os.makedirs(t["folder"], exist_ok=True)
    if "build" in t:
        sc, s = t["build"]()
        t = {**t, "scene": sc, "shot": {**t["shot"], **s}}
    off.gl.make_current()
    try:
        return RQ.KINDS[t["kind"]](_Run(off, t["scene"], t, check, progress or (lambda f: None), preview or (lambda im: None)))
    finally:
        off.gl.done()


def still(off, sc: dict, s: dict, stop, samples: int = 48, label: bool = True) -> QImage | None:
    """Una imagen acabada para enseñarla, sin guardarla; None si `stop`. Descansa entre muestras para que el visor siga fluido."""
    from render3d.still import Still
    off.gl.make_current()
    try:
        one = Still(off.r, sc, s, samples)
        try:
            while one.step():
                if stop.is_set():
                    return None
                time.sleep(0.003)
            return stamp(one.image()) if label else one.image()
        finally:
            one.release()
    finally:
        off.gl.done()


# ---------------------------------------------------------------------------------------------- las del proyecto
def signature(ring: dict) -> str:
    return hashlib.sha1(json.dumps(R.clean(ring), sort_keys=True).encode()).hexdigest()[:16]


def folder(cfg: str, pid: str) -> str:
    return os.path.join(PJ.STORE.project_dir(cfg, pid), "fotos")


def keep(cfg: str, pid: str, ring: dict, kind: str, path: str) -> str:
    """Una copia reducida (1400 px) para la ficha, con fondo blanco si era transparente."""
    im = QImage(path)
    if im.isNull():
        return ""
    im = im.scaled(1400, 1400, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    if im.hasAlphaChannel():
        flat = QImage(im.size(), QImage.Format.Format_RGB32)
        flat.fill(QColor("#FFFFFF"))
        p = QPainter(flat)
        p.drawImage(0, 0, im)
        p.end()
        im = flat
    os.makedirs(folder(cfg, pid), exist_ok=True)
    out = os.path.join(folder(cfg, pid), f"{kind}-{signature(ring)}.jpg")
    ok = im.save(out + ".part", "JPG", 92)                     # a medias no puede acabar en la ficha
    try:
        if ok:
            os.replace(out + ".part", out)
        else:
            os.remove(out + ".part")
    except OSError:
        ok = False
    return out if ok else ""


def album(cfg: str, doc: dict) -> dict[str, str]:
    """{«whole» o «close»: ruta} de las fotos de este anillo tal como está ahora."""
    s, d = signature(doc["ring"]), folder(cfg, doc["id"])
    return {k: p for k in ("whole", "close") if os.path.isfile(p := os.path.join(d, f"{k}-{s}.jpg"))}


