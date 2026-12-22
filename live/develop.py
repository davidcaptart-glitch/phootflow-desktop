"""Revelado rápido del directo: la foto entera con el estilo de la sesión, a `long_side` píxeles (sin Qt).

Es el mismo revelado de Events (`engine.develop_lin`) hecho a media resolución. Si la foto está retocada en Studio o en
Edits para Events, sale con ese retoque, como al exportar. «Mejorar con IA» no se hace aquí (un minuto por foto): espera a
la exportación, que revela otra vez a tamaño completo.
"""
from __future__ import annotations

import hashlib
import json
import os

import numpy as np

LONG_SIDE = 3000
QUALITY = 90


def _mtime(path: str) -> int:
    try:
        return os.stat(path).st_mtime_ns
    except OSError:
        return 0


def _retouch_files(folder: str, path: str) -> tuple[str, str]:
    base = os.path.basename(path) + ".json"
    d = os.path.join(folder, ".phootflow")
    return os.path.join(d, "studio", base), os.path.join(d, "edits", base)


def retouch_sig(folder: str, path: str) -> tuple[int, int]:
    """Cambia cuando se guarda un retoque de Studio o de Edits de esta foto."""
    return tuple(_mtime(p) for p in _retouch_files(folder, path))


def retouched(folder: str, path: str) -> bool:
    """¿Se entrega con un retoque de Studio o de Edits?"""
    for p in _retouch_files(folder, path):
        try:
            with open(p, encoding="utf-8") as f:
                if json.load(f).get("_events_override"):
                    return True
        except (OSError, ValueError, AttributeError):
            pass
    return False


def sig(ph, st, folder: str, long_side: int = LONG_SIDE) -> str:
    """Huella de todo lo que decide cómo sale la foto: si no cambia, el JPG del directo vale."""
    d = [st.style, st.nr, st.look, st.bw_style, st.portrait, st.undereye, st.bokeh, st.camera_profile, long_side,
         round(ph.ev, 3), round(ph.angle, 3), [round(float(v), 4) for v in ph.crops.get(ph.best, (0, 0, 1, 1))],
         ph.look, ph.bw_style, ph.lut_strength, ph.bokeh, ph.speed, ph.retouch, retouch_sig(folder, ph.path)]
    return hashlib.sha1(json.dumps(d, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _fit(img: np.ndarray, long_side: int) -> np.ndarray:
    import cv2
    f = long_side / max(img.shape[:2])
    if f >= 1:
        return img
    return cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)


def develop(ph, st, folder: str, long_side: int = LONG_SIDE, key: str = "") -> np.ndarray:
    """La foto revelada, girada y recortada (RGB 0..1). `key` identifica su contenido en las cachés de máscaras."""
    import engine as E
    key = key or ph.path + "#directo"
    studio, edits = _retouch_files(folder, ph.path)
    if os.path.exists(edits):
        import edits_engine as EE
        doc = EE.load(folder, ph.path)
        if doc and doc.get("_events_override") and EE.has_edits(doc):
            return np.clip(EE.render_final(folder, ph.path, doc, long_side)[0], 0, 1)
    half = max(E.full_size(ph.path)) * 0.5 >= 0.8 * long_side
    burnt = ph.clipped > 0.002
    if os.path.exists(studio):
        import studio_engine as SE
        s = SE.load(folder, ph.path)
        if s and s.get("_events_override"):
            s = SE.WB.ensure(SE.LN.ensure(dict(s), ph.path), ph.path)
            img = SE.render(SE.load_for(ph.path, s, half=half, rebuild_highlights=burnt), s, crop=False, key=key,
                            native=SE.native_long(ph.path), display=SE.is_display(ph.path))
            h, w = img.shape[:2]
            own = s.get("crop_ratio") or "Original"
            return np.clip(_fit(SE._cut(img, SE.fit_ratio(s["crop"], own, w, h)), long_side), 0, 1)
    lin = E.load_linear(ph.path, half=half, rebuild_highlights=burnt)
    img = np.clip(E.rotate(E.develop_lin(lin, ph, st), ph.angle), 0, 1)
    del lin
    img = E.blur_fx(E.portrait_fx(img, ph, st, key), ph, st, key)
    h, w = img.shape[:2]
    x0, y0, x1, y1 = ph.crops.get(ph.best, (0.0, 0.0, 1.0, 1.0))
    return np.clip(_fit(img[int(round(y0 * h)):int(round(y1 * h)), int(round(x0 * w)):int(round(x1 * w))], long_side),
                   0, 1)


def save(img: np.ndarray, path: str, exif: bytes = b"", quality: int = QUALITY) -> int:
    """Guarda el JPG y lo lleva al disco. Devuelve lo que ocupa."""
    import engine as E
    E._save(img, path, quality, exif)
    with open(path, "r+b") as f:
        os.fsync(f.fileno())
        return f.seek(0, 2)
