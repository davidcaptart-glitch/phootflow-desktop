"""Versión gratuita al exportar (D-269…D-274, contrato en docs/licencias_web.md §1.4), sin Qt.

Decide `entitlements` (el `uso` del token: cada entorno «completo» o «gratuita»); **esta es la única pieza que lo
aplica**. Los módulos solo preguntan, en tres momentos:

    why = FE.blocked("graphics", FE.PRINT, "PDF de imprenta")   # antes: "" = se puede; si no, el motivo para decirlo
    note = FE.notice("graphics")                                   # antes: qué sale limitado y qué familia lo quita
    FE.finish("graphics", rutas)                                   # después: reduce y marca lo escrito

Un entorno «completo» (o un token sin `uso`, o sin licencia leída) no cambia nada: `blocked` da "", `notice` da "" y
`finish` no toca los archivos. Uno en «gratuita»:

- imágenes (`RASTER`) y vídeo MP4: como mucho `export_max_px` por el lado largo y con la marca de PhootFlow quemada
  (`protection.watermark`, la misma de Compartir; el vídeo, fotograma a fotograma con `protection.video`). Se
  reescribe **la copia exportada**, nunca el original ni lo guardado;
- `PRINT` (imprenta y taller: PDF de imprenta, paños, DXF, EPS, ficha técnica, DTF, láser) y `VECTOR` (SVG, PDF
  vectorial, EPUB, 3D editable: no se les puede quemar una marca ni limitar los píxeles): no salen, con su motivo;
- `OWN` (los formatos propios de PhootFlow, guardar, importar): siempre se puede.

Abrir, editar, guardar e importar nunca pasan por aquí. Los espacios ya no se abren en gratuita (la puerta de
`workspaces.registry.access` pide el derecho del entorno). Los 3D (FORMS, SCULPT, RENDER) no salen en `uso`: van
como hoy hasta que David decida (`Entitlements.mode`).
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field

IMAGE, VIDEO, VECTOR, PRINT, OWN = "image", "video", "vector", "print", "own"
RASTER = (".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp", ".gif", ".avif")
VIDEOS = (".mp4", ".mov", ".m4v")
MARK_TEXT = "PhootFlow · versión gratuita"
MARKS = [{"mode": "center", "text": MARK_TEXT, "opacity": 0.4, "size": 0.05}]
ENV_NAMES = {"events": "Events", "studio": "Studio", "edits": "Edits", "graphics": "Graphics", "vector": "Vector",
             "fashion": "Fashion", "flow": "Flow", "render": "Render", "forms": "Forms", "sculpt": "Sculpt"}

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
    mark: bool = False
    print_ok: bool = True
    families: list = field(default_factory=list)      # nombres de lo que lo quita («PHOOTFLOW PHOTOGRAPHY»…)


def policy(env: str) -> Policy:
    ent = _ent()
    lim = ent.limits(env) if ent is not None and hasattr(ent, "limits") else None
    if not lim:
        return Policy(env)
    return Policy(env, True, int(lim.get("export_max_px") or 0), bool(lim.get("marca")),
                  bool(lim.get("imprenta")), unlocking(env))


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
    what = []
    if p.mark:
        what.append("con la marca de PhootFlow")
    if p.max_px:
        what.append(f"como mucho a {p.max_px} px")
    return (f"Versión gratuita de {ENV_NAMES.get(env, env)}: lo exportado sale {' y '.join(what)}."
            + _with(p))


def blocked(env: str, kind: str, what: str = "") -> str:
    """"" si se puede exportar algo de este tipo; si no, el motivo para enseñarlo junto a la entrada (en gris)."""
    p = policy(env)
    if not p.limited or kind in (IMAGE, VIDEO, OWN):
        return ""
    if kind == PRINT and p.print_ok:
        return ""
    name = what or ("Esta salida de imprenta o taller" if kind == PRINT else "Este formato")
    why = ("no está en la versión gratuita" if kind == PRINT
           else "no está en la versión gratuita: se exporta en imagen o vídeo, con marca")
    return f"{name} {why}.{_with(p)}"


def kind_of(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    return IMAGE if ext in RASTER else VIDEO if ext in VIDEOS else VECTOR


def blocked_path(env: str, path: str) -> str:
    """Como `blocked`, por la extensión de lo que se va a escribir (para los diálogos de «Guardar como»)."""
    ext = os.path.splitext(path)[1].lower()
    return blocked(env, kind_of(path), f"Exportar en {ext[1:].upper()}" if ext else "")


# ------------------------------------------------------------------ aplicar (solo en gratuita)
def limit_array(rgb, p: Policy):
    """Una imagen en memoria (H×W×3 o ×4, uint8) → reducida y marcada. Lo de fuera de la gratuita, tal cual."""
    import numpy as np
    if not p.limited:
        return rgb
    a = np.asarray(rgb)
    alpha = a[..., 3:4] if a.ndim == 3 and a.shape[2] == 4 else None
    c = np.ascontiguousarray(a[..., :3]) if a.ndim == 3 else np.repeat(a[..., None], 3, 2)
    h, w = c.shape[:2]
    if p.max_px and max(h, w) > p.max_px:
        import cv2
        k = p.max_px / max(h, w)
        size = (max(1, round(w * k)), max(1, round(h * k)))
        c = cv2.resize(c, size, interpolation=cv2.INTER_AREA)
        if alpha is not None:
            alpha = cv2.resize(alpha, size, interpolation=cv2.INTER_AREA)[..., None]
    if p.mark:
        from protection import watermark as WM
        from protection.profiles import clean_mark
        c = WM.apply(c, [clean_mark(m) for m in MARKS])
    return np.concatenate([c, alpha], 2) if alpha is not None else c


MARKER = "PhootFlow - version gratuita"      # en el Exif (Software, ASCII) de lo marcado: nunca dos veces
EXIF_SOFTWARE = 0x0131
FRESH_S = 3600.0                             # solo se toca lo escrito hace menos de esto (lo de esta exportación)
_marked: dict = {}                           # ruta → (tamaño, fecha) tras marcarla en esta sesión
on_error = None                              # fn(texto): lo pone free_export_ui para decirlo en la ventana


class LimitError(OSError):
    """No se ha podido poner la marca: esas copias se han quitado (nunca quedan sin marca en silencio)."""

    def __init__(self, removed: list, reason: str):
        self.removed = list(removed)
        super().__init__(f"No se ha podido poner la marca de la versión gratuita en {len(removed)} archivo(s), y se "
                         f"han quitado: {', '.join(os.path.basename(r) for r in removed)}. ({reason})")


def _stamp(path: str):
    st = os.stat(path)
    return st.st_size, st.st_mtime_ns


def already_marked(path: str) -> bool:
    """Ya lleva la marca: la puso esta sesión (mismo tamaño y fecha) o lo dice su Exif."""
    key = os.path.normcase(os.path.abspath(path))
    try:
        if _marked.get(key) == _stamp(path):
            return True
        from PIL import Image
        with Image.open(path) as im:
            return im.getexif().get(EXIF_SOFTWARE) == MARKER
    except Exception:  # noqa: BLE001 - no se lee el Exif: no consta
        return False


def _remember(path: str) -> None:
    _marked[os.path.normcase(os.path.abspath(path))] = _stamp(path)


def _limit_tiff16(path: str, p: Policy, icc) -> bool:
    """Un TIFF de 16 bits sigue en 16 bits y con su perfil (Pillow no guarda RGB de 16 bits). False = no lo es."""
    import cv2
    import numpy as np
    a = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    if a is None or a.dtype != np.uint16 or a.ndim != 3 or a.shape[2] not in (3, 4):
        return False
    rgb = a[..., 2::-1] if a.shape[2] == 3 else a[..., [2, 1, 0]]
    h, w = rgb.shape[:2]
    if p.max_px and max(h, w) > p.max_px:
        k = p.max_px / max(h, w)
        rgb = cv2.resize(rgb, (max(1, round(w * k)), max(1, round(h * k))), interpolation=cv2.INTER_AREA)
    if p.mark:
        from protection import video as PV
        from protection.profiles import clean_mark
        m = PV._mark((rgb.shape[1], rgb.shape[0]), [clean_mark(x) for x in MARKS], {})
        if m is not None:                                        # (suma, deja pasar) en BGR de 8 bits
            add, keep = m[0][..., ::-1], m[1][..., ::-1]
            rgb = np.clip(rgb.astype(np.float32) * keep + add * 257.0 + 0.5, 0, 65535).astype(np.uint16)
    import color_spaces as CS
    tmp = path + ".part.tif"
    CS.write_tiff16(tmp, rgb, icc or b"")
    os.replace(tmp, path)
    return True


def _limit_image(path: str, p: Policy) -> None:
    import numpy as np
    from PIL import Image, ImageOps, ImageSequence
    ext = os.path.splitext(path)[1].lower()
    if ext in (".tif", ".tiff"):
        with Image.open(path) as im:
            icc = im.info.get("icc_profile")
        if _limit_tiff16(path, p, icc):
            return
    with Image.open(path) as im:
        fmt = im.format or ""
        icc = im.info.get("icc_profile")
        exif = im.getexif()
        many = getattr(im, "n_frames", 1) > 1
        # derecha antes de marcar: la marca se escribe en los píxeles tal como se ven (orientación del Exif)
        frames = [f.copy() for f in ImageSequence.Iterator(im)] if many else [ImageOps.exif_transpose(im)]
        dur = im.info.get("duration")
        loop = im.info.get("loop", 0)
    out = []
    for f in frames:
        has_a = f.mode in ("RGBA", "LA", "PA") or (f.mode == "P" and "transparency" in f.info)
        a = np.asarray(f.convert("RGBA" if has_a else "RGB"))
        out.append(Image.fromarray(limit_array(a, p)))
    exif[0x0112] = 1                                             # ya está derecha
    exif[EXIF_SOFTWARE] = MARKER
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


def _limit_video(path: str, p: Policy) -> None:
    from protection import video as PV
    from protection.profiles import clean_profile
    prof = clean_profile({"id": "gratuita", "label": "Versión gratuita", "max_px": p.max_px or 0,
                          "marks": MARKS if p.mark else []})
    tmp = path + ".gratuita.mp4"
    PV.render(path, prof, tmp, fields={"studio": "PhootFlow"})
    os.replace(tmp, path)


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


def finish(env: str, paths, quiet: bool = False) -> list[str]:
    """Tras escribir: aplica la gratuita a cada imagen o vídeo **que se acaba de escribir** en esta exportación.

    Solo archivos, nunca carpetas (lo de otros que hubiera dentro no se toca), escritos hace menos de `FRESH_S` y
    sin la marca ya puesta (`already_marked`): pasar dos veces por aquí no marca dos veces. Si no se puede poner la
    marca en uno, esa copia se borra y se lanza `LimitError` (con `quiet`, se dice con `on_error` y no se lanza).
    Devuelve los que ha cambiado. En «completo» no toca nada."""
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
        if k not in (IMAGE, VIDEO):
            continue
        try:
            if now - os.path.getmtime(f) > FRESH_S or already_marked(f):
                continue
            (_limit_image if k == IMAGE else _limit_video)(f, p)
            _remember(f)
            done.append(f)
        except Exception as e:  # noqa: BLE001 - nunca sin marca en silencio: fuera esa copia
            why = why or f"{type(e).__name__}: {e}"
            try:
                os.remove(f)
                removed.append(f)
            except OSError:
                removed.append(f)
    if removed:
        err = LimitError(removed, why)
        if quiet:
            _notify(str(err))
        else:
            raise err
    return done
