"""Prueba de color en pantalla (soft-proof), S7 de Studio. Sin Qt, con LittleCMS (Pillow ImageCms) como `color_cmyk`.

`proof(img, icc)` devuelve la foto (sRGB 0..1) **como saldrá** con el perfil de la impresora, del papel o de la
imprenta: sRGB → perfil → sRGB, con su intención (`color_cmyk.INTENTS`) y compensación de punto negro. Con
`paper=True` se simula también el blanco del papel y el negro de la tinta (colorimétrica absoluta, como «Simular papel
y tinta» de Lightroom). `gamut(img, icc)` = máscara de lo que el perfil no puede reproducir (ΔE76 > `GAMUT_DE` tras ir
y volver en colorimétrica relativa). Sirve cualquier perfil de salida RGB o CMYK.

Perfiles: los de Windows (`%WINDIR%\\System32\\spool\\drivers\\color`) y los del usuario
(`%APPDATA%\\PhootFlow\\perfiles_icc`). Solo cambia lo que se ve: nada se guarda en la foto ni en lo exportado.
"""
from __future__ import annotations

import os
import threading

import numpy as np

import color_cmyk as CC

GAMUT_DE = 4.0
EXTS = (".icc", ".icm")
INTENT_NAMES = {"perceptual": "Perceptual", "relative": "Colorimétrica relativa", "saturation": "Saturación",
                "absolute": "Colorimétrica absoluta"}
_lock = threading.Lock()
_cache: dict[tuple, object] = {}


def profile_dirs() -> list[str]:
    win = os.environ.get("WINDIR") or os.environ.get("SystemRoot") or r"C:\Windows"
    app = os.environ.get("APPDATA", os.path.expanduser("~"))
    return [os.path.join(win, "System32", "spool", "drivers", "color"), user_dir(app)]


def user_dir(appdata: str | None = None) -> str:
    if appdata:
        return os.path.join(appdata, "PhootFlow", "perfiles_icc")
    from storage import home
    return home.data("perfiles_icc")


def list_profiles(dirs: list[str] | None = None) -> list[dict]:
    """[{name, path, space}] de los perfiles de salida (RGB, CMYK, gris) instalados, sin repetir nombre."""
    out, seen = [], set()
    for d in dirs or profile_dirs():
        try:
            names = sorted(os.listdir(d))
        except OSError:
            continue
        for n in names:
            if not n.lower().endswith(EXTS):
                continue
            p = os.path.join(d, n)
            info = CC.icc_info(p)
            if not info["ok"] or info["space"] not in ("RGB", "CMYK", "GRAY") or not usable(p):
                continue
            key = info["name"].lower()
            if key in seen:
                continue
            seen.add(key)
            out.append({"name": info["name"], "path": p, "space": info["space"]})
    return sorted(out, key=lambda x: x["name"].lower())


def usable(icc: str) -> bool:
    """¿Sirve el perfil para la prueba? (algunos de Windows son solo de entrada y LittleCMS no los usa de salida)."""
    try:
        _proof_xf(icc, "relative", True, False)
        return True
    except Exception:  # noqa: BLE001 — perfil dañado o solo de entrada
        return False


def _key(icc: str, *rest) -> tuple:
    st = os.stat(icc)
    return (os.path.normcase(os.path.abspath(icc)), int(st.st_mtime), st.st_size, *rest)


def _proof_xf(icc: str, intent: str, bpc: bool, paper: bool):
    from PIL import ImageCms
    k = _key(icc, "proof", intent, bpc, paper)
    with _lock:
        xf = _cache.get(k)
        if xf is None:
            srgb = ImageCms.createProfile("sRGB")
            F = getattr(ImageCms, "Flags", None)
            flags = int(F.SOFTPROOFING) if F else 0x4000
            if bpc and not paper:
                flags |= int(F.BLACKPOINTCOMPENSATION) if F else 0x2000
            proof_intent = CC.INTENTS["absolute"] if paper else CC.INTENTS[intent]
            xf = ImageCms.buildProofTransform(srgb, srgb, ImageCms.getOpenProfile(icc), "RGB", "RGB",
                                              renderingIntent=CC.INTENTS["relative"],
                                              proofRenderingIntent=proof_intent, flags=flags)
            _cache[k] = xf
    return xf


def _to8(img: np.ndarray) -> np.ndarray:
    return (np.clip(img[..., :3], 0, 1) * 255 + 0.5).astype(np.uint8)


def proof(img: np.ndarray, icc: str, intent: str = "relative", bpc: bool = True, paper: bool = False) -> np.ndarray:
    """La imagen sRGB 0..1 (float) como se verá impresa con `icc`. Devuelve float32 sRGB 0..1."""
    from PIL import Image, ImageCms
    im = Image.fromarray(np.ascontiguousarray(_to8(img)), "RGB")
    out = ImageCms.applyTransform(im, _proof_xf(icc, intent, bpc, paper))
    return np.asarray(out, np.float32) / 255.0


def gamut(img: np.ndarray, icc: str, limit: float = GAMUT_DE) -> np.ndarray:
    """Máscara bool de los píxeles que `icc` no puede reproducir: pierden más de `limit` de croma (Lab) al ir y
    volver."""
    import cv2
    back = proof(img, icc, "relative", True, False)
    a = cv2.cvtColor(np.clip(img[..., :3], 0, 1).astype(np.float32), cv2.COLOR_RGB2LAB)
    b = cv2.cvtColor(back, cv2.COLOR_RGB2LAB)
    ca = np.hypot(a[..., 1], a[..., 2])
    cb = np.hypot(b[..., 1], b[..., 2])
    return (ca - cb) > limit


def overlay(img: np.ndarray, mask: np.ndarray, color=(0.15, 0.55, 1.0)) -> np.ndarray:
    """Pinta en `color` lo que está fuera de gama (como el aviso de Lightroom)."""
    out = np.array(img[..., :3], np.float32, copy=True)
    out[mask] = color
    return out


def view(img: np.ndarray, opts: dict | None) -> np.ndarray:
    """La vista de Studio con la prueba: `opts` = {icc, intent, bpc, paper, gamut} o None (sin prueba)."""
    if not opts or not opts.get("icc") or not os.path.isfile(opts["icc"]):
        return img
    out = proof(img, opts["icc"], opts.get("intent", "relative"), opts.get("bpc", True), opts.get("paper", False))
    if opts.get("gamut"):
        out = overlay(out, gamut(img, opts["icc"]))
    return out
