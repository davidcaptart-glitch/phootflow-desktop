"""La luz del equipo del cartel, editada en STUDIO o EDITS, sin perder el recorte (sin Qt).

Al colocar un equipo recortado se guarda con él (`el["champ"]`) la foto de partida (`src`), la máscara final —la de la
IA con los retoques de pincel— en un PNG aparte (`mask`) y el recorte que se le hizo (`trim`). «Editar la luz en
STUDIO» abre esa foto; al volver, `stale` mira si cambiaron sus ajustes de STUDIO o sus capas de EDITS y `refresh`
la vuelve a revelar con ellos y le pone la misma máscara: mismo recorte, mismos retoques, mismo sitio en el cartel.
STUDIO puede recortar, girar o enderezar la foto; aquí se usa entera (si no, la máscara no casaría) y se avisa."""
from __future__ import annotations

import hashlib
import os

import numpy as np

def _geometry() -> dict:
    """Ajustes de STUDIO que mueven píxeles (girar, enderezar, perspectiva) con su valor neutro."""
    import studio_engine as SE
    return {k: SE.DEFAULTS.get(k, 0.0) for k in ("angle",) + tuple(SE.GEO_KEYS)}


def _save(path, arr, mode):
    from PIL import Image
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Image.fromarray(arr, mode).save(path)


def _read_l(path):
    from PIL import Image
    with Image.open(path) as im:
        return np.asarray(im.convert("L"))


def remember(el: dict, src: str, alpha: np.ndarray, folder: str) -> None:
    """Guarda con el equipo de dónde sale y su máscara final (alfa 0..1 al tamaño con que se recortó)."""
    a8 = np.clip(alpha * 255 + 0.5, 0, 255).astype(np.uint8)
    key = hashlib.sha1(a8[::9, ::9].tobytes() + src.encode("utf-8", "replace")).hexdigest()[:12]
    mp = os.path.join(folder, f"mascara_{key}.png")
    _save(mp, a8, "L")
    ys, xs = np.nonzero(a8 > 8)
    trim = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1] if len(ys) else [0, 0, a8.shape[1], a8.shape[0]]
    ch = el.setdefault("champ", {"role": "team"})
    ch.update(src=src, mask=mp, trim=trim, light=signature(src))


def _studio_file(src):
    import studio_engine as SE
    return SE.settings_file(os.path.dirname(src), src)


def _edits_file(src):
    import edits_engine as EE
    return EE.doc_path(os.path.dirname(src), src)


def signature(src: str) -> list:
    """Lo que, si cambia, pide revelar otra vez: ajustes de STUDIO y capas de EDITS de esa foto (fecha y tamaño)."""
    out = []
    for p in (_studio_file(src), _edits_file(src)):
        try:
            st = os.stat(p)
            out.append([st.st_mtime_ns, st.st_size])
        except OSError:
            out.append(None)
    return out


def can_edit(el: dict) -> bool:
    ch = el.get("champ") or {}
    return bool(ch.get("src") and ch.get("mask") and os.path.exists(ch["src"]) and os.path.exists(ch["mask"]))


def stale(el: dict) -> bool:
    ch = el.get("champ") or {}
    return can_edit(el) and signature(ch["src"]) != ch.get("light")


def warning(src: str) -> str:
    """Si STUDIO recorta, gira o endereza la foto: en el cartel va entera (la máscara es de la foto entera)."""
    import studio_engine as SE
    s = SE.load(os.path.dirname(src), src) or {}
    crop = list(s.get("crop") or [0, 0, 1, 1])
    geo = any(abs(float(s.get(k) or 0) - float(v or 0)) > 1e-6 for k, v in _geometry().items())
    if crop != [0.0, 0.0, 1.0, 1.0] and crop != [0, 0, 1, 1] or geo:
        return ("En STUDIO esta foto está recortada o girada. En el cartel se usa la foto entera, con su luz y su "
                "color nuevos, para que el recorte del equipo siga casando.")
    return ""


def develop(src: str, size: tuple[int, int]) -> np.ndarray:
    """La foto con su luz de STUDIO (y las capas de EDITS si las tiene), sin recortar ni girar, a `size` (w, h).
    RGB uint8."""
    import cv2
    import edits_engine as EE
    import studio_engine as SE
    folder = os.path.dirname(src)
    doc = EE.load(folder, src)
    img = None
    if doc and doc.get("layers"):
        s = dict(EE.base_settings(folder, src, doc), crop=[0.0, 0.0, 1.0, 1.0], **_geometry())
        base = EE.render_base(src, s, full=True, key=src + "#cartel")
        img, _ = EE.compose(base, doc, [0.0, 0.0, 1.0, 1.0], src + "#cartel")
    else:
        s = SE.load(folder, src)
        if s is None:                         # sin STUDIO: como se recortó (el revelado de GRAPHICS, como la cámara)
            import cv2
            import graphics_engine as G
            rgb = G.load_rgb(src, max(size), True)
            if rgb is None:
                return None
            if (rgb.shape[1], rgb.shape[0]) != tuple(size):
                rgb = cv2.resize(rgb, tuple(size), interpolation=cv2.INTER_AREA)
            return np.ascontiguousarray(rgb[..., :3])
        s = dict(s, crop=[0.0, 0.0, 1.0, 1.0], **_geometry())
        lin = SE.load_for(src, s, half=False, rebuild_highlights=True)
        img = SE.render(lin, s, key=src + "#cartel", display=SE.is_display(src))
    img = np.clip(np.asarray(img, np.float32)[..., :3], 0, 1)
    if (img.shape[1], img.shape[0]) != tuple(size):
        img = cv2.resize(img, tuple(size), interpolation=cv2.INTER_AREA)
    return (img * 255 + 0.5).astype(np.uint8)


def retouch_problem(el: dict) -> str:
    """Por qué no se puede repasar el recorte de este equipo ("" si se puede)."""
    ch = (el or {}).get("champ") or {}
    if ch.get("role") != "team" or not el.get("path"):
        return "Elige el equipo de un cartel «Equipo de la temporada»."
    if not ch.get("src") or not ch.get("mask"):
        return ("Este equipo no recuerda su foto ni su máscara (se puso antes de que existiera esto). Vuelve a "
                "soltar la foto del grupo en el hueco del equipo para recortarla con el pincel.")
    if not os.path.exists(ch["src"]):
        return f"No se encuentra la foto original del equipo:\n{ch['src']}\n\nSi la has movido, vuelve a ponerla ahí."
    if not os.path.exists(ch["mask"]):
        return f"No se encuentra la máscara del recorte:\n{ch['mask']}"
    return ""


def retouched(el: dict, rgb: np.ndarray, alpha8: np.ndarray, folder: str) -> tuple[np.ndarray, list[int]]:
    """Tras repasar con el pincel: guarda la máscara nueva en un archivo NUEVO (la de antes queda: deshacer en el
    cartel vuelve a ella) y devuelve el recorte (RGBA, ya recortado al grupo) y su caja en la foto."""
    import group_cutout as GC
    ch = el["champ"]
    a8 = np.ascontiguousarray(alpha8.astype(np.uint8))
    key = hashlib.sha1(a8[::5, ::5].tobytes()).hexdigest()[:12]
    mp = os.path.join(folder, f"mascara_{key}.png")
    if not os.path.exists(mp):
        _save(mp, a8, "L")
    ys, xs = np.nonzero(a8 > 8)
    if not len(ys):
        raise ValueError("vacío")
    trim = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]
    col = GC.decontaminate(rgb, a8.astype(np.float32) / 255)
    x0, y0, x1, y1 = trim
    ch.update(mask=mp, trim=trim, light=signature(ch["src"]))
    return np.ascontiguousarray(np.dstack([col, a8])[y0:y1, x0:x1]), trim


def refresh(el: dict, folder: str) -> str | None:
    """Revela otra vez con la luz nueva y pone la imagen del equipo al día (misma máscara y recorte, mismo sitio).
    Devuelve el aviso (o "") o None si no se ha podido."""
    import group_cutout as GC
    ch = el.get("champ") or {}
    if not can_edit(el):
        return None
    a8 = _read_l(ch["mask"])
    h, w = a8.shape
    rgb = develop(ch["src"], (w, h))
    if rgb is None:
        return None
    a = a8.astype(np.float32) / 255
    col = GC.decontaminate(rgb, a)
    x0, y0, x1, y1 = ch.get("trim") or [0, 0, w, h]
    rgba = np.dstack([col, a8])[y0:y1, x0:x1]
    key = hashlib.sha1(rgba[::7, ::7].tobytes()).hexdigest()[:12]
    p = os.path.join(folder, f"equipo_{key}.png")
    _save(p, np.ascontiguousarray(rgba), "RGBA")
    el["path"] = p
    ch["cutout"] = p                          # el recorte vigente (la serie lo sigue)
    el.pop("adj", None)                       # la luz ya es la de STUDIO: sin el acercamiento automático
    ch["light"] = signature(ch["src"])
    return warning(ch["src"])
