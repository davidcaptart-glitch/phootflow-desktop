"""Un material con tus fotos: una sola (una tela, una madera) o el juego entero de una textura (sin Qt al importar).

De un juego se reconoce qué es cada imagen por su nombre («madera_color.jpg», «madera_roughness.png», «madera_normal_dx.png»…) y se
traen solas las demás de la misma carpeta. De una foto suelta se puede sacar el relieve (lo claro sale y lo oscuro se hunde: aproximado) y se
repite sin juntas. Todo se copia en la escena, a `SIDE` px como mucho; los archivos de partida no se tocan.
"""
from __future__ import annotations

import io
import os
import re

import numpy as np

from render3d import materials as MT
from render3d import scene as SC
from render3d import scene_doc as SD

SIDE = {"base": 4096, "emissive": 2048}
FLAT = 2048                                  # los demás mapas
EXTS = ("jpg", "jpeg", "png", "webp", "tif", "tiff", "bmp")
MAX_BYTES, MAX_PIXELS = 400 * 2 ** 20, 200_000_000
NAMES = {"base": "Color", "normal": "Relieve", "rough": "Rugosidad", "metal": "Metal", "occlusion": "Rincones", "emissive": "Luz propia", "height": "Altura",
         "gloss": "Brillo", "alpha": "Transparencia"}
_WORDS = {"base": "basecolor basecolour color colour albedo diffuse diff col base", "normal": "normal normals nrm nor norm normalgl normaldx nmap",
          "rough": "roughness rough rgh", "metal": "metallic metalness metal mtl", "occlusion": "ambientocclusion occlusion ao", "emissive": "emissive emission emit",
          "height": "displacement height disp bump", "gloss": "glossiness gloss smoothness", "alpha": "opacity alpha mask"}
_ROLE = {w: k for k, ws in _WORDS.items() for w in ws.split()}
_PAIRS = {("base", "color"): "base", ("ambient", "occlusion"): "occlusion", ("base", "colour"): "base"}


def role(path: str) -> tuple[str, str]:
    """(qué es, de qué juego) por el nombre; («», «») si no lo dice. Manda la última palabra que lo diga: «red_metal_diff» es el color de un metal rojo."""
    words = [w for w in re.split(r"[^a-z0-9]+", re.sub(r"(?<=[a-z])(?=[A-Z])", "_", os.path.splitext(os.path.basename(path))[0]).lower()) if w]
    for i in range(len(words) - 1, 0, -1):                                    # la primera palabra es el nombre del juego
        two = _PAIRS.get(tuple(words[i - 1:i + 1])) if i > 1 else None
        if two or words[i] in _ROLE:
            return two or _ROLE[words[i]], " ".join(words[:i - 1 if two else i])
    return "", ""


def gather(paths: list[str]) -> dict[str, str]:
    """{qué es: archivo}. Con un solo archivo de un juego, también sus hermanos de la carpeta; una foto cualquiera es el color."""
    got = {}
    for p in paths:
        r, _s = role(p)
        got.setdefault(r or "base", p)
    r, name = role(paths[0])
    if len(paths) == 1 and r:
        here = os.path.dirname(os.path.abspath(paths[0]))
        for f in sorted(os.listdir(here)):
            k, s = role(f)
            if s == name and k and f.rsplit(".", 1)[-1].lower() in EXTS and not (k == "normal" and _dx(f) and k in got):
                if k not in got or k == "normal" and _dx(got[k]) and got[k] != paths[0]:
                    got[k] = os.path.join(here, f)
    return got


def _dx(path: str) -> bool:
    """¿El relieve viene con el verde al revés (DirectX)?"""
    return re.search(r"(?:^|[^a-z])(?:dx|directx)(?:[^a-z]|$)|normaldx", os.path.basename(path).lower().replace("normal_dx", "normaldx")) is not None


def read(path: str, side: int, gray: bool = False) -> np.ndarray:
    """La imagen derecha, 0…1, float32; de color, con su transparencia si la tiene."""
    from PIL import Image, ImageOps
    if os.path.getsize(path) > MAX_BYTES:
        raise ValueError("La imagen es demasiado grande")
    try:
        im = Image.open(path)
        if im.width * im.height > MAX_PIXELS:
            raise ValueError("La imagen es demasiado grande")
        im = ImageOps.exif_transpose(im)
        if im.mode.startswith("I;16") or im.mode in ("I", "F"):
            a = np.asarray(im, np.float32)
            a = a / (65535.0 if a.max() > 255 else 255.0 if a.max() > 1 else 1.0)
            im = Image.fromarray(np.clip(a, 0, 1), "F")
            im.thumbnail((side, side), Image.BILINEAR)
            a = np.asarray(im, np.float32)
            return a if gray else np.repeat(a[..., None], 3, 2)
        clear = im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info
        im = im.convert("L" if gray else "RGBA" if clear else "RGB")
        im.thumbnail((side, side), Image.LANCZOS)
        return np.asarray(im, np.float32) / 255
    except (OSError, SyntaxError) as e:
        raise ValueError(f"No se puede leer «{os.path.basename(path)}»") from e


def seamless(a: np.ndarray) -> np.ndarray:
    """La misma imagen, que se repite sin juntas: se iguala la luz de un lado a otro y los bordes se funden con el centro."""
    import cv2
    h, w = a.shape[:2]
    small = cv2.resize(a, (64, 64), interpolation=cv2.INTER_AREA)
    soft = cv2.resize(cv2.GaussianBlur(small, (0, 0), 12), (w, h), interpolation=cv2.INTER_CUBIC)
    a = a - soft + a.reshape(h * w, -1).mean(0).reshape((1, 1, -1) if a.ndim == 3 else (1, 1))
    side = lambda n: np.clip(np.minimum(np.arange(n) + 0.5, n - np.arange(n) - 0.5) / (n * 0.18), 0, 1)  # noqa: E731
    k = np.minimum.outer(side(h), side(w)).astype(np.float32)
    k = k * k * (3 - 2 * k)
    k = k[..., None] if a.ndim == 3 else k
    return np.clip(a * k + np.roll(a, (h // 2, w // 2), (0, 1)) * (1 - k), 0, 1).astype(np.float32)


def relief(a: np.ndarray, k: float = 3.0) -> np.ndarray:
    """Normales de una altura (o de una foto: lo claro sale), sin las sombras grandes."""
    import cv2
    h = a if a.ndim == 2 else a[..., :3] @ np.float32([0.2126, 0.7152, 0.0722])
    s = max(h.shape)
    pad = max(2, s // 12)
    big = cv2.copyMakeBorder(h, pad, pad, pad, pad, cv2.BORDER_WRAP)
    h = (cv2.GaussianBlur(big, (0, 0), max(s / 1024, 0.6)) - cv2.GaussianBlur(big, (0, 0), s / 40))[pad:-pad, pad:-pad]
    k *= s / 1024 / max(float(h.std()) * 6, 0.05)
    dx, dy = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * k, (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * k
    n = np.stack([-dx, dy, np.ones_like(h)], -1)
    return n / np.linalg.norm(n, axis=2, keepdims=True) * 0.5 + 0.5


def _bytes(a: np.ndarray, jpeg: bool = False) -> tuple[bytes, str]:
    from PIL import Image
    im, b = Image.fromarray(np.uint8(np.clip(a, 0, 1) * 255 + 0.5)), io.BytesIO()
    if jpeg:
        import jpeg_out
        jpeg_out.save(im, b, quality=93, subsampling=0, optimize=True)
        return b.getvalue(), "image/jpeg"
    im.save(b, "PNG")
    return b.getvalue(), "image/png"


def make(files: dict[str, str], tile: bool | None = None, bumps: bool | None = None) -> dict[str, tuple[bytes, str]]:
    """{mapa de `scene.MAPS`: (datos, tipo)}. `tile` = sin juntas y `bumps` = relieve sacado del color; por defecto, solo con una foto suelta."""
    import cv2
    alone = set(files) == {"base"}
    tile, bumps = alone if tile is None else tile, alone if bumps is None else bumps
    fix = seamless if tile else lambda a: a
    out, base = {}, None
    if "base" in files:
        base = read(files["base"], SIDE["base"])
        if "alpha" in files:
            al = read(files["alpha"], SIDE["base"], True)
            base = np.dstack([base[..., :3], cv2.resize(al, base.shape[1::-1], interpolation=cv2.INTER_AREA)])
        base = fix(base)
        out["base"] = _bytes(base, base.shape[2] == 3)
    if "normal" in files:
        n = read(files["normal"], FLAT)[..., :3].copy()
        if _dx(files["normal"]):
            n[..., 1] = 1 - n[..., 1]
        out["normal"] = _bytes(n)
    elif "height" in files:
        out["normal"] = _bytes(relief(fix(read(files["height"], FLAT, True))))
    elif bumps and base is not None:
        k = FLAT / max(base.shape[:2])
        out["normal"] = _bytes(relief(cv2.resize(base, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else base, 1.6))
    r = read(files["rough"], FLAT, True) if "rough" in files else 1 - read(files["gloss"], FLAT, True) if "gloss" in files else None
    m = read(files["metal"], FLAT, True) if "metal" in files else None
    if r is not None or m is not None:
        h, w = (r if r is not None else m).shape
        r = np.full((h, w), 0.5, np.float32) if r is None else r
        m = np.zeros((h, w), np.float32) if m is None else cv2.resize(m, (w, h), interpolation=cv2.INTER_AREA)
        out["orm"] = _bytes(fix(np.dstack([np.ones_like(r), r, m])))
    if "occlusion" in files:
        out["occlusion"] = _bytes(fix(np.repeat(read(files["occlusion"], FLAT, True)[..., None], 3, 2)))
    if "emissive" in files:
        out["emissive"] = _bytes(fix(read(files["emissive"], SIDE["emissive"])[..., :3]), True)
    if not out:
        raise ValueError("Ahí no hay ninguna imagen que sirva para un material")
    return out


def add(doc: dict, blobs: SD.Blobs, paths: list[str], mm: float = 100.0, tile: bool | None = None, bumps: bool | None = None, mid: str | None = None) -> tuple[str, dict]:
    """Un material nuevo en la escena con esas fotos, a `mm` de ancho por repetición; con `mid`, lo rehace. Devuelve (su id, qué se ha usado)."""
    from PIL import Image
    files = gather(paths)
    maps = make(files, tile, bumps)
    w, h = Image.open(io.BytesIO(next(iter(maps.values()))[0])).size
    _r, name = role(paths[0])
    name = (name or os.path.splitext(os.path.basename(paths[0]))[0]).replace("_", " ").strip()
    m = SC.material(photo=True, name=name[:1].upper() + name[1:120], color="#FFFFFF", roughness=1.0 if "orm" in maps else 0.6, metallic=1.0 if "metal" in files else 0.0,
                    alpha="mask" if "base" in maps and maps["base"][1] == "image/png" else "opaque",
                    tex={"map": "real", "size": [mm, mm * h / w]}, **({"emissive": "#FFFFFF"} if "emissive" in maps else {}))
    if mid is None:
        mid = SC.new_id()
    else:
        was = doc["materials"][mid]
        m.update(name=was["name"], tex={**was["tex"], "size": [was["tex"]["size"][0], was["tex"]["size"][0] * h / w]})
    doc["materials"][mid] = {**m, "edited": True}
    for k, (data, mime) in maps.items():
        MT.set_map(doc, blobs, mid, k, data, mime, f"{name} · {NAMES.get({'orm': 'rough'}.get(k, k), k)}")
    return mid, files
