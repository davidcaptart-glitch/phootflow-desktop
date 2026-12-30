"""Versión gratuita al exportar (D-269…D-274, contrato en docs/licencias_web.md §1.4), sin Qt.

Decide `entitlements` (el `uso` del token: cada entorno «completo» o «gratuita»); **esta es la única pieza que lo
aplica**. Los módulos solo preguntan, en tres momentos:

    why = FE.blocked("graphics", FE.PRINT, "PDF de imprenta")   # antes: "" = se puede; si no, el motivo para decirlo
    note = FE.notice("graphics")                                   # antes: qué sale limitado y qué familia lo quita
    FE.finish("graphics", rutas)                                   # después: reduce lo escrito

Un entorno «completo» (o un token sin `uso`, o sin licencia leída) no cambia nada: `blocked` da "", `notice` da "" y
`finish` no toca los archivos. Uno en «gratuita»:

- imágenes (`RASTER`) y vídeo MP4: como mucho `export_max_px` por el lado largo, **sin marca** (D-289: para que se
  pueda usar y probar). Se reescribe **la copia exportada**, nunca el original ni lo guardado;
- sonido de MUSIC (D-544): como mucho `MAX_SOUND_S` segundos por exportación, sin contar lo que tarda en apagarse lo último (`TAIL_S` como
  mucho). `sound_piece` dice qué trozo sale; `finish` acorta lo que llegue más largo por cualquier otra vía. La canción guardada no se toca;
- `PRINT` (imprenta y taller: PDF de imprenta, paños, DXF, EPS, ficha técnica, DTF, láser) y `VECTOR` (SVG, PDF
  vectorial, EPUB, 3D editable): son formatos de producción, no salen, con su motivo;
- `OWN` (los formatos propios de PhootFlow, guardar, importar): siempre se puede.

Abrir, editar, guardar e importar nunca pasan por aquí. Los espacios ya no se abren en gratuita (la puerta de
`workspaces.registry.access` pide el derecho del entorno). FORMS, SCULPT y RENDER (D-281) van en gratuita con un
token con `uso`, salvo con su derecho `environment.<módulo>.access` (`Entitlements.mode`).

Un token antiguo con `limites.marca` = true no pinta nada: la marca ya no existe aquí. La de las galerías y Compartir
(`protection`, D-126) es otra cosa y no cambia.
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from textos import claro

IMAGE, VIDEO, AUDIO, VECTOR, PRINT, OWN = "image", "video", "audio", "vector", "print", "own"
RASTER = (".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp", ".gif", ".avif")
VIDEOS = (".mp4", ".mov", ".m4v")
SOUNDS = (".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".aif", ".aiff", ".wma")
MAX_SOUND_S = {"music": 30}                     # segundos; en los demás módulos, como hasta ahora
TAIL_S = 10                                     # la nota más larga y la sala se apagan en menos
FADE_S = 0.5                                    # al cortar una canción
ENV_NAMES = {"events": "Events", "studio": "Studio", "edits": "Edits", "graphics": "Graphics", "vector": "Vector",
             "fashion": "Fashion", "flow": "Flow", "render": "Render", "forms": "Forms", "sculpt": "Sculpt",
             "video": "Video", "music": "Music"}

_source = None             # fn() -> Entitlements; por defecto, la licencia de este equipo
_cache: list = [0.0, None]
CACHE_S = 60.0


def set_source(fn) -> None:
    """Quién da los derechos (el Shell pasa su `_entitlements`; las pruebas, uno hecho a mano). None = la licencia."""
    global _source
    _source = fn
    _cache[:] = [0.0, None]


def _ent():
    if _source is not None:
        return _source()
    now = time.monotonic()
    if _cache[1] is None or now - _cache[0] > CACHE_S:
        try:
            import entitlements as EN
            _cache[:] = [now, EN.current()]
        except Exception:  # noqa: BLE001 - sin licencia que leer: como hoy
            _cache[:] = [now, None]
    return _cache[1]


@dataclass
class Policy:
    env: str
    limited: bool = False
    max_px: int = 0
    print_ok: bool = True
    max_s: int = 0                                     # segundos de sonido; 0 = este módulo no tiene ese límite
    families: list = field(default_factory=list)      # nombres de lo que lo quita («PHOOTFLOW PHOTOGRAPHY»…)


def policy(env: str) -> Policy:
    ent = _ent()
    lim = ent.limits(env) if ent is not None and hasattr(ent, "limits") else None
    if not lim and env in MAX_SOUND_S and getattr(ent, "uso", None) is not None and not ent.allowed(f"environment.{env}.access"):
        lim = {"export_max_px": 0}                     # la licencia aún no lo conoce: como FORMS, SCULPT y RENDER (D-281)
    if not lim:
        return Policy(env)
    return Policy(env, True, int(lim.get("export_max_px") or 0),
                  bool(lim.get("imprenta")), MAX_SOUND_S.get(env, 0), unlocking(env))


def unlocking(env: str) -> list[str]:
    """Nombres de los productos que se venden y dan este entorno completo."""
    try:
        import derechos as D
        from workspaces import gate as WG
        if env in D.FREE_ENVIRONMENTS:                 # D-281: aún no se venden
            return ["PHOOTFLOW 3D DESIGN, cuando salga a la venta"]
        cat = D.catalog_v1()
        return [cat["productos"][c]["nombre"] for c in WG.products_with(D.env_grant(env), cat)]
    except Exception:  # noqa: BLE001
        return []


def _join(names) -> str:
    names = list(names)
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " o " + names[-1] if names else ""


def _with(p: Policy) -> str:
    return f" Sin límites con {_join(p.families)}." if p.families else ""


def notice(env: str) -> str:
    """Lo que se dice antes de exportar (una vez, sin insistir); "" si va completo."""
    p = policy(env)
    if not p.limited:
        return ""
    if p.max_s:
        return (f"Versión gratuita de {ENV_NAMES.get(env, env)}: cada exportación lleva hasta {p.max_s} segundos. Una canción más corta sale entera; "
                f"de una más larga eliges qué trozo. Tu canción se guarda y se escucha completa." + _with(p))
    size = f" como mucho a {p.max_px} px" if p.max_px else ""
    return (f"Versión gratuita de {ENV_NAMES.get(env, env)}: lo exportado sale en imagen o vídeo{size}, sin "
            f"imprenta, taller ni formatos de producción." + _with(p))


def blocked(env: str, kind: str, what: str = "") -> str:
    """"" si se puede exportar algo de este tipo; si no, el motivo para enseñarlo junto a la entrada (en gris)."""
    p = policy(env)
    if not p.limited or kind in (IMAGE, VIDEO, OWN) or (kind == AUDIO and p.max_s):
        return ""
    if kind == PRINT and p.print_ok:
        return ""
    name = what or ("Esta salida de imprenta o taller" if kind == PRINT else "Este formato")
    why = ("no está en la versión gratuita" if kind == PRINT
           else "es un formato de producción y no está en la versión gratuita: se exporta en imagen o vídeo")
    return f"{name} {why}.{_with(p)}"


def kind_of(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    return IMAGE if ext in RASTER else VIDEO if ext in VIDEOS else AUDIO if ext in SOUNDS else VECTOR


def blocked_path(env: str, path: str) -> str:
    """Como `blocked`, por la extensión de lo que se va a escribir (para los diálogos de «Guardar como»)."""
    ext = os.path.splitext(path)[1].lower()
    return blocked(env, kind_of(path), f"Exportar en {ext[1:].upper()}" if ext else "")


# ------------------------------------------------------------------ aplicar (solo en gratuita)
FRESH_S = 3600.0                             # solo se toca lo escrito hace menos de esto (lo de esta exportación)
on_error = None                              # fn(texto): lo pone free_export_ui para decirlo en la ventana


class LimitError(OSError):
    """No se ha podido reducir: esas copias se han quitado (nunca quedan a tamaño completo en silencio)."""

    def __init__(self, removed: list, reason: str):
        self.removed = list(removed)
        super().__init__(f"No se ha podido reducir a la medida de la versión gratuita {len(removed)} archivo(s), y se "
                         f"han quitado: {', '.join(os.path.basename(r) for r in removed)}. ({reason})")


def _target(w: int, h: int, p: Policy):
    """El tamaño reducido, o None si ya cabe."""
    if not p.max_px or max(w, h) <= p.max_px:
        return None
    k = p.max_px / max(w, h)
    return max(1, round(w * k)), max(1, round(h * k))


def limit_array(rgb, p: Policy):
    """Una imagen en memoria (H×W, ×3 o ×4) → reducida. Lo de fuera de la gratuita, tal cual."""
    import numpy as np
    a = np.asarray(rgb)
    size = _target(a.shape[1], a.shape[0], p) if p.limited else None
    if size is None:
        return a
    import cv2
    return cv2.resize(a, size, interpolation=cv2.INTER_AREA)


def _limit_tiff16(path: str, p: Policy, icc) -> bool:
    """Un TIFF de 16 bits sigue en 16 bits y con su perfil (Pillow no guarda RGB de 16 bits). False = no lo es."""
    import cv2
    import numpy as np
    a = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    if a is None or a.dtype != np.uint16 or a.ndim != 3 or a.shape[2] not in (3, 4):
        return False
    rgb = a[..., 2::-1] if a.shape[2] == 3 else a[..., [2, 1, 0]]
    import color_spaces as CS
    tmp = path + ".part.tif"
    CS.write_tiff16(tmp, limit_array(rgb, p), icc or b"")
    os.replace(tmp, path)
    return True


def _limit_image(path: str, p: Policy) -> bool:
    """Reduce la copia exportada; False si ya cabía (no se reescribe)."""
    from PIL import Image, ImageOps, ImageSequence
    ext = os.path.splitext(path)[1].lower()
    with Image.open(path) as im:
        if _target(*im.size, p) is None:
            return False
        icc = im.info.get("icc_profile")
    if ext in (".tif", ".tiff") and _limit_tiff16(path, p, icc):
        return True
    with Image.open(path) as im:
        fmt = im.format or ""
        exif = im.getexif()
        many = getattr(im, "n_frames", 1) > 1
        # derecha antes de reducir: el tamaño es el que se ve (orientación del Exif)
        frames = [f.copy() for f in ImageSequence.Iterator(im)] if many else [ImageOps.exif_transpose(im)]
        dur = im.info.get("duration")
        loop = im.info.get("loop", 0)
    out = [f.resize(_target(*f.size, p) or f.size, Image.LANCZOS) for f in frames]
    exif[0x0112] = 1                                             # ya está derecha
    tmp = path + ".part" + ext
    kw = {"icc_profile": icc} if icc and ext not in (".gif", ".bmp") else {}
    if ext in (".jpg", ".jpeg", ".webp", ".png", ".avif"):     # en un TIFF, su Exif traería el tamaño de antes
        kw["exif"] = exif.tobytes()
    if ext in (".jpg", ".jpeg"):
        import jpeg_out
        jpeg_out.save(out[0].convert("RGB"), tmp, quality=90, optimize=True, **kw)
    elif len(out) > 1:
        out[0].save(tmp, format=fmt or None, save_all=True, append_images=out[1:], duration=dur, loop=loop)
    else:
        out[0].save(tmp, format=fmt or None, **kw)
    os.replace(tmp, path)
    return True


def _limit_video(path: str, p: Policy) -> bool:
    import cv2
    cap = cv2.VideoCapture(path)
    w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.release()
    if w and h and _target(w, h, p) is None:
        return False
    from protection import video as PV
    from protection.profiles import clean_profile
    prof = clean_profile({"id": "gratuita", "label": "Versión gratuita", "max_px": p.max_px or 0, "marks": []})
    tmp = path + ".gratuita.mp4"
    PV.render(path, prof, tmp, fields={})
    os.replace(tmp, path)
    return True


def sound_piece(env: str, length: int, rate: int, start: int = 0, end: int | None = None) -> tuple[int, int]:
    """El trozo que sale de una canción de `length` muestras, de los que se piden (`start`, `end`; sin pedir, entera): en gratuita, desde
    `start`, como mucho lo permitido."""
    a = min(max(0, start), length)
    b = length if end is None else min(max(a, end), length)
    top = policy(env).max_s * rate
    return a, min(b, a + top) if top else b


_tails: dict = {}                                               # lo ya aceptado con su final apagándose: (tamaño, fecha) → segundos


def _limit_sound(path: str, p: Policy, tail: float) -> bool:
    """Acorta la copia exportada; False si ya cabía."""
    import wave

    import numpy as np
    if os.path.splitext(path)[1].lower() != ".wav":
        raise ValueError("de momento solo se puede acortar un WAV")
    st = os.stat(path)
    key = (st.st_size, st.st_mtime_ns)
    tail = min(max(tail, _tails.get(key, 0)), TAIL_S)
    with wave.open(path, "rb") as r:
        rate, ch, wide, n = r.getframerate(), r.getnchannels(), r.getsampwidth(), r.getnframes()
        if n <= (p.max_s + tail) * rate:
            if tail:
                _tails[key] = tail                              # la misma puede volver a pasar por aquí (`note_exports`)
            return False
        n, k = p.max_s * rate, int(FADE_S * rate)
        tmp = path + ".part.wav"
        with wave.open(tmp, "wb") as w:
            w.setparams((ch, wide, rate, 0, "NONE", ""))
            left = n - k
            while left:
                got = min(left, rate)
                w.writeframesraw(r.readframes(got))
                left -= got
            b = np.frombuffer(r.readframes(k), np.uint8).reshape(-1, wide)
            x = np.zeros((len(b), 4), np.uint8)
            x[:, 4 - wide:] = b if wide > 1 else b ^ 128        # un WAV de 8 bits va sin signo
            y = x.view("<i4")[:, 0].reshape(-1, ch) * np.linspace(1, 0, k)[:, None]
            x = y.astype("<i4").reshape(-1, 1).view(np.uint8)[:, 4 - wide:]
            w.writeframes((x if wide > 1 else x ^ 128).tobytes())
    os.replace(tmp, path)
    return True


def _notify(text: str) -> None:
    fn = on_error
    if fn is None:
        try:
            from PySide6.QtWidgets import QApplication
            if QApplication.instance() is not None:
                import free_export_ui  # noqa: F401 - pone on_error
                fn = on_error
        except Exception:  # noqa: BLE001
            fn = None
    if fn is not None:
        try:
            fn(text)
        except Exception:  # noqa: BLE001
            pass


def finish(env: str, paths, quiet: bool = False, tail: float = 0) -> list[str]:
    """Tras escribir: reduce cada imagen, vídeo o sonido **que se acaba de escribir** en esta exportación. `tail` = los segundos del
    final de un sonido en los que solo se apaga lo último.

    Solo archivos, nunca carpetas (lo de otros que hubiera dentro no se toca), escritos hace menos de `FRESH_S` y más
    grandes que el límite (pasar dos veces no cambia nada). Si no se puede reducir uno, esa copia se borra y se lanza
    `LimitError` (con `quiet`, se dice con `on_error` y no se lanza). Devuelve los que ha cambiado. En «completo» no
    toca nada."""
    p = policy(env)
    if not p.limited:
        return []
    if isinstance(paths, str):
        paths = [paths]
    now = time.time()
    done, removed, why = [], [], ""
    for f in paths or ():
        if not f or not os.path.isfile(f):
            continue
        k = kind_of(f)
        if k not in (IMAGE, VIDEO) and not (k == AUDIO and p.max_s):
            continue
        try:
            if now - os.path.getmtime(f) > FRESH_S:
                continue
            if _limit_sound(f, p, tail) if k == AUDIO else (_limit_image if k == IMAGE else _limit_video)(f, p):
                done.append(f)
        except Exception as e:  # noqa: BLE001 - nunca a tamaño completo en silencio: fuera esa copia
            why = why or claro(e)
            try:
                os.remove(f)
            except OSError:
                pass
            removed.append(f)
    if removed:
        err = LimitError(removed, why)
        if quiet:
            _notify(str(err))
        else:
            raise err
    return done
