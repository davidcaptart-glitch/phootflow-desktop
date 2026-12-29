"""Vídeo de RENDER: el giro de 360° y el recorrido entre cámaras. Cada fotograma es una imagen de `render3d.still`.

En el giro da vueltas el objeto, no la cámara, como sobre un plato: las luces y el fondo se quedan quietos y el último
fotograma empalma con el primero. El recorrido pasa por las tomas en orden, con una curva suave, y arranca y frena sin
tirones. La exposición se mide una vez para todo el vídeo. Sale en MP4, o el giro también en fotos numeradas (las que piden
los visores 360° de las tiendas), o en una página para la web que se gira con el dedo (`render3d.webturn`).
"""
from __future__ import annotations

import copy
import math
import os
import shutil

import numpy as np

from render3d import exploded as EX
from render3d import scene as SC
from render3d import shots as SH
from render3d import webturn as WT

FPS = 30
MAX_SIDE = 1920                              # del vídeo; las fotos del giro salen al tamaño de la toma
SAMPLES = {"draft": 12, "normal": 48}
PHOTOS = (24, 36, 72)


def video_size(size) -> tuple[int, int]:
    """La proporción de la toma, sin pasar de `MAX_SIDE` y con lados pares, que es lo que admite el vídeo."""
    k = min(1.0, MAX_SIDE / max(size))
    return tuple(max(2, round(v * k / 2) * 2) for v in size)


def turned(sc: dict, deg: float, center) -> dict:
    """La escena con sus objetos girados alrededor de la vertical que pasa por `center`. La geometría no se copia."""
    a = math.radians(deg)
    r, to, back = np.eye(4), np.eye(4), np.eye(4)
    r[0, 0] = r[2, 2] = math.cos(a)
    r[0, 2], r[2, 0] = math.sin(a), -math.sin(a)
    to[[0, 2], 3], back[[0, 2], 3] = [-center[0], -center[2]], [center[0], center[2]]
    m, ids = back @ r @ to, {n["id"] for n in sc["nodes"]}
    if sc.get("away"):                                                         # el corte da la vuelta con la pieza
        sc = {**sc, "away": {i: np.asarray(p) @ np.linalg.inv(m) for i, p in sc["away"].items()}}
    return {**sc, "nodes": [n if n.get("role") == "backdrop" or n.get("parent") in ids
                            else {**n, "matrix": m @ np.asarray(n["matrix"], float)} for n in sc["nodes"]]}


def _hermite(p: np.ndarray, t: float) -> np.ndarray:
    """Curva suave que pasa por todos los puntos (filas), t de 0 a len−1."""
    i = min(int(t), len(p) - 2)
    u = t - i
    tan = np.gradient(p, axis=0) if len(p) > 2 else np.repeat(p[1:] - p[:1], 2, axis=0)
    return ((2 * u**3 - 3 * u**2 + 1) * p[i] + (u**3 - 2 * u**2 + u) * tan[i]
            + (3 * u**2 - 2 * u**3) * p[i + 1] + (u**3 - u**2) * tan[i + 1])


def between(shots: list[dict], t: float) -> dict:
    """La toma en el punto `t` (0…1) del recorrido, que arranca y frena sin tirones."""
    t = min(1.0, max(0.0, t))
    return along(shots, t * t * (3 - 2 * t) * (len(shots) - 1))


def along(shots: list[dict], t: float) -> dict:
    """La toma en el punto `t` del camino: 0 = la primera, 1 = la segunda… Con dos o más; el tamaño y el aspecto son los de la primera.
    Un poco fuera de los extremos, sigue la misma curva (el rebote de CINEMATICS)."""
    cams = [SH.camera(s) for s in shots]
    lens = [SH.lens(s) for s in shots]
    yaw = np.degrees(np.unwrap(np.radians([c.yaw for c in cams])))             # por el lado corto
    rows = np.array([[*c.target, y, c.pitch, math.log(c.dist), math.log(c.radius), math.log(s["focal"]), r, math.log(d), roll]
                     for c, s, y, (r, d), roll in zip(cams, shots, yaw, lens, np.degrees(np.unwrap(np.radians([c.roll for c in cams]))))])
    v = _hermite(rows, t)
    out = copy.deepcopy(shots[0])
    out["focal"] = math.exp(v[7])
    out["fstop"] = out["focal"] / (2 * v[8]) if v[8] > 1e-3 else 0.0
    c = SH.camera(out)
    c.target, c.yaw, c.pitch, c.dist, c.radius = v[:3].copy(), float(v[3]), float(np.clip(v[4], -89.9, 89.9)), math.exp(v[5]), math.exp(v[6])
    c.roll = (float(v[10]) + 180) % 360 - 180 if any(k.roll for k in cams) else 0.0
    out["view"] = c.state()
    out["focus"] = [float(x) for x in c.eye() - c.axes()[2] * math.exp(v[9])]
    k = max(0, min(int(t), len(shots) - 2))
    for key in ("apart", "cut"):
        out.pop(key, None)
    out.update(EX.between(shots[k], shots[k + 1], min(1.0, max(0.0, t - k))))
    return out


def turntable_task(shot: dict, folder: str, seconds: float = 6.0, photos: int = 0, clockwise: bool = False, opens: bool = False, web: bool = False, **kw) -> dict:
    """El giro para `queue.Queue.add`. Con `photos`, esa cantidad de fotos en una carpeta en vez de un vídeo; con `web`, dentro de una página que se gira con el dedo."""
    from render3d.queue import task
    if web:
        photos, kw = photos or WT.PHOTOS, {"fmt": "html", **kw}
    return task(shot, folder, kind="turntable", seconds=float(min(60, max(1, seconds))), photos=int(min(360, max(0, photos))),
                clockwise=bool(clockwise), open=bool(opens), **{"name": f"{shot['name']} · giro", "fmt": "png" if photos else "mp4", **kw})


def path_task(shots: list[dict], folder: str, seconds: float = 3.0, **kw) -> dict:
    """El recorrido por esas tomas, a `seconds` por tramo."""
    from render3d.queue import task
    if len(shots) < 2:
        raise ValueError("Para un recorrido hacen falta dos cámaras o más")
    return task(shots[0], folder, kind="path", shots=copy.deepcopy(shots), seconds=float(min(60, max(0.5, seconds))),
                **{"name": f"{shots[0]['name']} · recorrido", "fmt": "mp4", **kw})


def frames(t: dict) -> int:
    if t["kind"] == "path":
        return max(2, round(t["seconds"] * FPS * (len(t["shots"]) - 1)))
    return t["photos"] or max(2, round(t["seconds"] * FPS))


def at(sc: dict, t: dict, k: int, n: int, center) -> tuple[dict, dict]:
    """(escena, toma) del fotograma `k` de `n`."""
    if t["kind"] == "path":
        return sc, between(t["shots"], k / (n - 1))
    return turned(EX.dress(sc, opening(t, k / n)), 360 * k / n * (-1 if t["clockwise"] else 1), center), t["shot"]


def opening(t: dict, u: float) -> dict:
    """La toma del giro en `u` de la vuelta: con `open`, las piezas salen y vuelven a su sitio y el corte entra y sale."""
    s = t["shot"]
    if not t.get("open"):
        return s
    k = math.sin(math.pi * u) ** 2
    return {**s, **{key: {**s[key], how: s[key][how] * k} for key, how in (("apart", "amount"), ("cut", "at")) if s.get(key)}}


def _center(sc: dict) -> np.ndarray:
    box = SC.bbox(sc)
    return np.zeros(3) if box is None else (box[0] + box[1]) / 2


def export(run) -> str:
    """Lo llama la cola (`queue.Run`). Escribe aparte: si se para, no queda nada."""
    from render3d import queue as Q
    t, sc = run.task, run.sc
    t["shot"]["region"] = None                                                 # la zona es para la imagen
    for s in t.get("shots", ()):
        s["region"] = None
        s.pop("plate", None)                                                   # tu foto no se mueve con la cámara: en un recorrido no casaría
    web, photos = t["format"] == "html", t["format"] != "mp4"
    n, center = frames(t), _center(sc)
    if not photos:
        for s in (t["shot"], *t.get("shots", ())):
            s["transparent"] = False                                           # el vídeo no guarda transparencia
    if t["kind"] == "turntable" and not t.get("open"):
        sc = EX.dress(sc, t["shot"])                                           # se separa una vez, no en cada fotograma
    size = WT.size(t["shot"]["size"]) if web else tuple(t["shot"]["size"]) if photos else video_size(t["shot"]["size"])
    shoot = run.stills((at(sc, t, k, n, center) for k in range(n)), n, SAMPLES[t["quality"]], size)
    if web:
        jpgs, bg = [], "#FFFFFF"
        for img in shoot:
            bg = bg if jpgs else WT.corner(img)
            jpgs.append(WT.jpg(img))
        path = Q.free_path(t["folder"], t["name"], "html")
        WT.write(path, WT.page(jpgs, t.get("title") or t["name"], bg, t["clockwise"]))
        return path
    if not photos:
        return write_mp4(Q.free_path(t["folder"], t["name"], "mp4"), shoot, n, size)
    path, i = os.path.join(t["folder"], t["name"]), 2
    while os.path.exists(path):
        path, i = os.path.join(t["folder"], f"{t['name']}-{i}"), i + 1
    tmp = path + ".part"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    ok = False
    try:
        for k, img in enumerate(shoot):
            Q.save_image(img, os.path.join(tmp, f"{k + 1:03d}.{t['format']}"), t["format"])
        ok = True
    finally:
        if not ok:
            shutil.rmtree(tmp, ignore_errors=True)
    os.rename(tmp, path)
    return path


def write_mp4(path: str, shoot, n: int, size, fps: float = FPS) -> str:
    """Las `n` imágenes de `shoot`, en un MP4 nuevo. Se escribe aparte y se comprueba entero: a medias no queda nada."""
    import cv2

    import export_formats as EF
    tmp = path + ".part.mp4"
    writer = cv2.VideoWriter(tmp, cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
    if not writer.isOpened():
        raise RuntimeError("Este equipo no puede escribir vídeo MP4")
    ok = False
    try:
        for img in shoot:
            writer.write(np.ascontiguousarray(EF.qimage_to_array(img)[..., 2::-1]))
        ok = True
    finally:
        writer.release()
        if not ok and os.path.exists(tmp):
            os.remove(tmp)
    if os.path.getsize(tmp) < 1000:
        os.remove(tmp)
        raise OSError("No se ha podido escribir el vídeo: comprueba que queda sitio en el disco")
    if _length(tmp) < n:                                                       # sin sitio, el vídeo se queda cortado y nadie avisa
        os.remove(tmp)
        raise OSError("El vídeo se ha quedado cortado: comprueba que queda sitio en el disco y vuelve a hacerlo")
    os.rename(tmp, path)
    return path


def _length(path: str) -> int:
    """Los fotogramas que se leen de verdad hasta el último; 0 si no se abre."""
    import cv2
    v = cv2.VideoCapture(path)
    try:
        n = int(v.get(cv2.CAP_PROP_FRAME_COUNT)) if v.isOpened() else 0
        return n if n > 0 and v.set(cv2.CAP_PROP_POS_FRAMES, n - 1) and v.read()[0] else 0
    finally:
        v.release()
