"""Fotos 360° que alumbran la escena (`.hdr` de Radiance; sin Qt).

    set_photo(doc, blobs, ruta, sun=True)      # la foto como entorno y, si tiene sol, una luz de sol en su sitio

La foto se guarda en el proyecto, reducida a `MAX_W` px de ancho. El centro queda detrás del sujeto visto de frente. `strength`
sale de lo clara que es, para que cualquiera empiece con una luz parecida. Una foto no proyecta sombra dura: por eso, si trae un
sol, se quita de ella (`clip`) y se pone como luz, con su dirección, su color y su fuerza.

También vale un JPEG o PNG panorámico, pero sin luces de verdad: alumbra más plano. EXR no se lee.
"""
from __future__ import annotations

import os
import re

import cv2
import numpy as np

from render3d import scene as SC
from render3d import scene_doc as SD
from render3d.glb import hexcolor

MIME = "image/vnd.radiance"
MAX_W = 4096
MAX_PX = 16384 * 8192
MAX_BYTES = 600 << 20
TOP = 60000.0                                  # cabe en un número de 16 bits con coma
LUM = np.array([0.0722, 0.7152, 0.2126], np.float32)          # BGR


def decode(data: bytes) -> np.ndarray:
    """BGR lineal, float32. `ValueError` si no es una foto que valga."""
    if data[:2] == b"#?":
        m = re.search(rb"[-+]Y (\d+) [-+]X (\d+)\n", data[:65536])
        if not m or int(m[1]) * int(m[2]) > MAX_PX:
            raise ValueError("La foto .hdr está dañada o es demasiado grande")
        a = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
        if a is None or a.ndim != 3 or a.dtype != np.float32:
            raise ValueError("La foto .hdr está dañada")
        return np.clip(np.nan_to_num(a[..., :3], nan=0.0, posinf=TOP), 0, TOP)
    try:
        a = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    except cv2.error:
        a = None
    if a is None:
        raise ValueError("Esa foto no se puede leer")
    return (a.astype(np.float32) / 255) ** 2.2


def _solid(h: int, w: int) -> np.ndarray:
    """Estereorradianes de cada píxel (una columna: todos los de una fila son iguales)."""
    v = (np.arange(h) + 0.5) / h * np.pi
    return (np.sin(v) * (np.pi / h) * (2 * np.pi / w)).astype(np.float32)[:, None]


def direction(u: float, v: float) -> np.ndarray:
    """Hacia dónde mira un punto de la foto (0..1): el centro, hacia −Z."""
    a, b = (u - 0.5) * 2 * np.pi, v * np.pi
    return np.array([np.sin(a) * np.sin(b), np.cos(b), -np.cos(a) * np.sin(b)])


def measure(img: np.ndarray) -> dict:
    """{"mean": luminancia media, "sun": None o {"dir" (hacia él), "lux", "color", "angle", "clip"}}."""
    k = 1024 / img.shape[1]
    a = cv2.resize(img, (1024, 512), interpolation=cv2.INTER_AREA) if k < 1 else img
    h, w = a.shape[:2]
    lum, om = a @ LUM, np.broadcast_to(_solid(h, w), a.shape[:2])
    total = float((lum * om).sum())
    soft = np.minimum(lum, np.percentile(lum, 99))
    mean = float((soft * om).sum() / om.sum())
    clip = max(mean * 12, 1e-6)
    hot = lum > clip
    out = {"mean": mean, "sun": None}
    if hot.any():
        y, x = np.unravel_index(np.argmax(cv2.GaussianBlur(np.where(hot, lum, 0), (0, 0), 3, borderType=cv2.BORDER_REPLICATE)), lum.shape)
        d0 = direction((x + 0.5) / w, (y + 0.5) / h)
        uu, vv = np.meshgrid((np.arange(w) + 0.5) / w, (np.arange(h) + 0.5) / h)
        dirs = np.moveaxis(direction(uu, vv), 0, -1)
        near = hot & (dirs @ d0 > np.cos(np.radians(8)))
        over = np.maximum(lum - clip, 0) * om * near
        e = float(over.sum())
        if e > 0.12 * total and y < h / 2 + 2:                       # pequeño, fuerte y por encima del horizonte
            d = (dirs * over[..., None]).sum((0, 1))
            c = (a * om[..., None] * near[..., None]).sum((0, 1))[::-1]
            size = float(om[near].sum())
            out["sun"] = {"dir": (d / np.linalg.norm(d)).tolist(), "lux": e, "color": hexcolor((c / c.max()).tolist()),
                          "angle": min(12.0, max(0.53, float(np.degrees(2 * np.sqrt(size / np.pi))))), "clip": clip}
    return out


def clipped(img: np.ndarray, clip: float) -> np.ndarray:
    """La foto sin lo que pase de `clip`, conservando el color."""
    if clip <= 0:
        return img
    lum = (img @ LUM)[..., None]
    return img * np.minimum(1.0, clip / np.maximum(lum, 1e-9))


def set_photo(doc: dict, blobs: SD.Blobs, path: str, sun: bool = True) -> dict:
    """Pone la foto como entorno. Devuelve lo que se ha medido en ella."""
    if os.path.getsize(path) > MAX_BYTES:
        raise ValueError("La foto es demasiado grande")
    with open(path, "rb") as f:
        data = f.read()
    img = decode(data)
    h, w = img.shape[:2]
    if abs(w / h - 2) > 0.1:
        raise ValueError("No es una foto de 360°: tiene que ser el doble de ancha que de alta")
    if w > MAX_W or data[:2] != b"#?":
        w = min(w, MAX_W)
        img = cv2.resize(img, (w, w // 2), interpolation=cv2.INTER_AREA) if w < img.shape[1] else img
        data = cv2.imencode(".hdr", img)[1].tobytes()
    got = measure(img)
    s = got["sun"] if sun else None
    name = os.path.splitext(os.path.basename(path))[0]
    tid = SC.new_id()
    doc["textures"].pop(doc["env"].get("texture"), None)
    doc["textures"][tid] = {"name": name[:200], "mime": MIME, "wrap": "repeat", "file": blobs.put_tex(data, MIME)}
    k = 0.45 / max(got["mean"], 1e-6)
    doc["env"] = SC.environment({"kind": "photo", "texture": tid, "strength": k, "clip": s["clip"] if s else 0.0,
                                 "source": os.path.abspath(path)})
    doc["lights"] = [li for li in doc["lights"] if not li.get("from_env")]
    if s:
        li = SC.light("sun", name="Sol de la foto", dir=[-v for v in s["dir"]], color=s["color"], angle=s["angle"], intensity=s["lux"] * k)
        li["from_env"] = True
        doc["lights"].append(li)
    return got


def rotate(doc: dict, degrees: float) -> None:
    """Gira el entorno y, con él, el sol que salió de la foto."""
    a = np.radians(degrees - doc["env"]["rotation"])
    r = np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])
    doc["env"] = SC.environment({**doc["env"], "rotation": degrees})
    for li in doc["lights"]:
        if li.get("from_env"):
            li["dir"] = (r @ li["dir"]).tolist()


def clear(doc: dict, kind: str = "studio") -> None:
    """Vuelve a un entorno de estudio."""
    doc["textures"].pop(doc["env"].get("texture"), None)
    doc["env"] = SC.environment({"kind": kind})
    doc["lights"] = [li for li in doc["lights"] if not li.get("from_env")]
