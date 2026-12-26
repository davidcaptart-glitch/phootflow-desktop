"""Leer cada formato con los motores de PhootFlow (sin ventana). Corre en el proceso de `worker`: aquí se carga lo pesado.

Cada función recibe una ruta y devuelve un dict que viaja a la ventana, o `files.Unreadable`. Ninguna escribe junto al
archivo: el RAW no pasa por `engine.load_linear`, que puede dejar un DNG convertido en la carpeta.
"""
from __future__ import annotations

import io
import os

from visor import files as F
from visor.files import Unreadable

NATIVE = 0.9                                   # una vista previa así de grande ya es la foto completa
SVG_SIDE = 4096                                # lado mayor de un SVG pintado entero; más cerca, solo lo que se ve
SVG_PIXELS = 24_000_000
STRIP = 512
CREASE_TRIS = 4_000_000


def _pack(im, note: str = "") -> dict:
    """Una imagen de Pillow, a RGB o RGBA de 8 bits."""
    alpha = im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info)
    if im.mode.startswith("I;16") or im.mode in ("I", "F"):
        import numpy as np
        a = np.asarray(im, dtype=np.float32)
        top = 65535.0 if im.mode != "F" or a.max() > 1.0 else 1.0
        from PIL import Image
        im = Image.fromarray(np.clip(a / top * 255.0, 0, 255).astype(np.uint8))
    mode = "RGBA" if alpha else "RGB"
    im = _to_srgb(im, mode)
    return {"w": im.width, "h": im.height, "mode": mode, "data": im.tobytes(), "note": note}


def _to_srgb(im, mode: str):
    icc = im.info.get("icc_profile")
    if icc:
        try:
            from PIL import ImageCms
            src = ImageCms.ImageCmsProfile(io.BytesIO(icc))
            if im.mode in ("RGB", "RGBA", "CMYK", "L"):
                return ImageCms.profileToProfile(im, src, ImageCms.createProfile("sRGB"),
                                                 outputMode="RGB" if im.mode in ("CMYK", "L") else im.mode).convert(mode)
        except Exception:                      # noqa: BLE001 — un perfil roto no quita la foto
            pass
    return im.convert(mode)


def _pillow(src, heif: bool = False):
    try:
        from PIL import Image, ImageOps
    except ImportError:
        raise Unreadable("library") from None
    Image.MAX_IMAGE_PIXELS = F.MAX_PIXELS
    names = ["JPEG", "PNG", "TIFF", "WEBP", "BMP", "GIF", "AVIF", "MPO", "JPEG2000"]
    if heif:
        try:
            import pillow_heif
            pillow_heif.register_heif_opener()
            names.append("HEIF")
        except Exception:                      # noqa: BLE001 — sin la librería o bloqueada por Windows
            raise Unreadable("library") from None
    try:
        Image.init()
        im = Image.open(src, formats=[n for n in names if n in Image.OPEN])
        if im.width * im.height > F.MAX_PIXELS:
            raise Unreadable("big", f"Mide {im.width} × {im.height} px.")
        im.load()
        return ImageOps.exif_transpose(im)
    except Unreadable:
        raise
    except Image.DecompressionBombError:
        raise Unreadable("big") from None
    except MemoryError:
        raise Unreadable("big") from None
    except FileNotFoundError:
        raise Unreadable("missing") from None
    except PermissionError:
        raise Unreadable("locked") from None
    except Exception:                          # noqa: BLE001 — lo que sea: el archivo es de fuera
        raise Unreadable("damaged") from None


def image(path: str) -> dict:
    """Lo que Qt no lee (HEIC, AVIF, TIFF raros) o no ha podido leer."""
    F.check(path)
    return _pack(_pillow(path, heif=F.ext_of(path) in F.PHONE))


# ------------------------------------------------------------------ RAW
def _open_raw(path: str):
    try:
        import rawpy
    except Exception:                          # noqa: BLE001 — falta o Smart App Control la bloquea
        raise Unreadable("library") from None
    try:
        return rawpy, rawpy.imread(path)
    except rawpy.LibRawFileUnsupportedError:
        return rawpy, None
    except (rawpy.LibRawError, OSError):
        raise Unreadable("damaged") from None


def _thumb(rawpy, r):
    """(imagen de Pillow ya derecha, JPEG tal cual) de lo que guarda la cámara, o (None, b"")."""
    from PIL import Image
    try:
        t = r.extract_thumb()
        if t.format != rawpy.ThumbFormat.JPEG:
            return Image.fromarray(t.data).convert("RGB")
        im = Image.open(io.BytesIO(t.data), formats=["JPEG"])
    except Exception:                          # noqa: BLE001
        return None
    try:
        turned = im.getexif().get(0x0112, 1) not in (0, 1)
        if turned:
            from PIL import ImageOps
            return ImageOps.exif_transpose(im)
        turn = {3: Image.Transpose.ROTATE_180, 5: Image.Transpose.ROTATE_90, 6: Image.Transpose.ROTATE_270}.get(r.sizes.flip)
        im.load()
        return im.transpose(turn) if turn is not None else im
    except Exception:                          # noqa: BLE001
        return None


def _full_size(r) -> tuple[int, int]:
    s = r.sizes
    return (s.iheight, s.iwidth) if s.flip in (5, 6) else (s.iwidth, s.iheight)


def raw_quick(path: str) -> dict:
    """La vista previa que guarda la cámara. `full` = lo que mide la foto; `done` si no hace falta revelar."""
    F.check(path)
    rawpy, r = _open_raw(path)
    if r is None:
        raise Unreadable("damaged", "Este RAW no se reconoce.")
    with r:
        full = _full_size(r)
        im = _thumb(rawpy, r)
    if im is None:
        return {"w": 0, "h": 0, "full": full, "done": False}
    out = _pack(im)
    return {**out, "full": full, "done": max(out["w"], out["h"]) >= NATIVE * max(full)}


def raw_full(path: str) -> dict:
    """La foto completa, con el perfil de cámara y la curva de PhootFlow y el brillo de la vista previa: al llegar no salta.
    Para mirar no hace falta la limpieza de ruido de `engine._develop_raw`, que multiplica el tiempo por ocho."""
    from concurrent.futures import ThreadPoolExecutor

    import numpy as np
    F.check(path)
    try:
        import dcp
        import engine as E
    except Exception:                          # noqa: BLE001
        raise Unreadable("library") from None
    rawpy, r = _open_raw(path)
    if r is None:
        raise Unreadable("damaged", "Todavía no se sabe revelar.")
    try:
        with r:
            im = _thumb(rawpy, r)
            pr, neutral = _profile(E, path, r)
            rgb = r.postprocess(use_camera_wb=True, no_auto_bright=True, output_bps=16, gamma=(1, 1),
                                highlight_mode=rawpy.HighlightMode.Blend,
                                output_color=rawpy.ColorSpace.sRGB if neutral is None else rawpy.ColorSpace.raw)
    except MemoryError:
        raise Unreadable("big") from None
    except Exception:                          # noqa: BLE001 — cámara nueva o archivo a medias
        raise Unreadable("damaged", "Todavía no se sabe revelar.") from None
    h, w = rgb.shape[:2]

    def linear(a):
        x = a.astype(np.float32) / 65535.0
        return x if neutral is None else dcp.apply(x, pr, neutral)

    ev = 0.0
    if im is not None:
        im = im.convert("RGB")
        im.thumbnail((400, 400))
        want = float(np.median(E._luma(np.asarray(im, np.float32) / 255.0)))
        small, lo, hi = linear(np.ascontiguousarray(rgb[::max(1, h // 300), ::max(1, w // 300)])), -3.0, 6.0
        for _ in range(14):
            ev = (lo + hi) / 2
            lo, hi = (ev, hi) if float(np.median(E._luma(E.tone(small, ev)))) < want else (lo, ev)
    out = np.empty((h, w, 3), np.uint8)

    def strip(y):
        out[y:y + STRIP] = np.rint(E.tone(linear(rgb[y:y + STRIP]), ev) * 255.0)
    with ThreadPoolExecutor(max(1, min(6, (os.cpu_count() or 2) // 2))) as ex:
        list(ex.map(strip, range(0, h, STRIP)))
    return {"w": w, "h": h, "mode": "RGB", "data": out.tobytes(), "note": ""}


def _profile(E, path: str, r):
    """El perfil DCP de la cámara y el neutro de la toma, como en `engine._develop_raw`; (None, None) = el de LibRaw."""
    import numpy as np
    try:
        pr = E.camera_profile_for(path)
        mul = np.asarray(r.camera_whitebalance, float)[:3]
        if not np.all(mul > 0):
            mul = np.asarray(r.daylight_whitebalance, float)[:3]
        if pr is not None and bytes(r.color_desc)[:3] == b"RGB" and r.num_colors in (3, 4) and np.all(mul > 0):
            return pr, 1.0 / mul
    except Exception:                          # noqa: BLE001 — sin perfil se ve igual, con el color de LibRaw
        pass
    return None, None


# ------------------------------------------------------------------ datos de la foto
def _ratio(v) -> float | None:
    try:
        v = v[0] if isinstance(v, (list, tuple)) else v
        if isinstance(v, str) and "/" in v:
            a, b = v.split("/")
            return float(a) / float(b)
        return float(v)
    except (TypeError, ValueError, ZeroDivisionError, IndexError):
        return None


def _num(v: float) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".").replace(".", ",")


def data(path: str) -> dict:
    """Lo que dicen los EXIF, con las palabras de la ventana. Lo que no viene no sale."""
    F.check(path)
    try:
        import engine as E
    except Exception:                          # noqa: BLE001
        raise Unreadable("library") from None
    ph = E.Photo(path)
    E.read_meta(ph)
    m, rows = ph.meta, []
    if ph.when:
        month = "ene feb mar abr may jun jul ago sep oct nov dic".split()[ph.when.month - 1]
        rows.append(("Fecha", f"{ph.when.day} {month} {ph.when.year}, {ph.when:%H:%M}"))
    make, model = (str(m.get(k) or "").strip() for k in ("make", "model"))
    if model or make:
        rows.append(("Cámara", model if model.lower().startswith(make.lower().split(" ")[0]) and make else
                     f"{make.title() if make.isupper() else make} {model}".strip()))
    if m.get("lens"):
        rows.append(("Objetivo", str(m["lens"]).strip()))
    f, t, n = _ratio(m.get("focal")), _ratio(m.get("exposure")), _ratio(m.get("fnumber"))
    if f:
        rows.append(("Focal", f"{_num(f)} mm"))
    if t or n:
        speed = "" if not t else f"1/{round(1 / t)} s" if t < 0.3 else f"{_num(t)} s"
        rows.append(("Exposición", " · ".join(x for x in (speed, f"f/{_num(n)}" if n else "") if x)))
    if ph.iso:
        rows.append(("ISO", str(ph.iso)))
    return {"rows": [(a, b[:200]) for a, b in rows]}


# ------------------------------------------------------------------ SVG
_svg: dict = {}


def _svg_doc(path: str) -> dict:
    st = os.stat(path)
    key = (path, st.st_size, st.st_mtime_ns)
    if _svg.get("key") == key:
        return _svg
    import re

    import vector_model as VM
    import vector_svg as VS
    with open(path, "rb") as f:
        text = f.read(F.MAX_SVG + 1)
    # la cabecera de siempre de Illustrator e Inkscape (sin entidades) no hace nada: se quita. Cualquier otra, fuera.
    text = re.sub(rb"<!DOCTYPE\s+svg(\s+(PUBLIC|SYSTEM)(\s+(\"[^\"\[\]<>]*\"|'[^'\[\]<>]*'))+)?\s*>", b"", text, count=1, flags=re.I)
    try:
        g, rep = VS.parse_svg(text, untrusted=True)
    except MemoryError:
        raise Unreadable("big") from None
    except ValueError as e:
        s = str(e)
        raise Unreadable("unsafe" if "seguridad" in s else "big" if "grande" in s or "demasiad" in s else "damaged") from None
    except Exception:                          # noqa: BLE001 — XML a medias, números absurdos…
        raise Unreadable("damaged") from None
    w, h = float(rep.width or 0), float(rep.height or 0)
    if not (0 < w < 1e6 and 0 < h < 1e6):
        raise Unreadable("damaged")
    doc = VM.new_document(w, h, "Visor")
    doc["root"]["children"] = VS.import_layers(g) or [VM.group(name="Capa 1", layer=True)]
    _svg.clear()
    _svg.update(key=key, doc=VM.normalize(doc), w=w, h=h, ignored=dict(rep.ignored))
    return _svg


def svg(path: str, box=None, px: int = 1600) -> dict:
    """El dibujo pintado: entero, o el trozo `box` (x, y, ancho, alto en 0..1) con `px` puntos en su lado mayor."""
    F.check(path)
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication, QImage, QPainter
    global _app
    _app = QGuiApplication.instance() or QGuiApplication(["visor"])
    d = _svg_doc(path)
    import vector_render as VR
    bx, by, bw, bh = box or (0.0, 0.0, 1.0, 1.0)
    dw, dh = bw * d["w"], bh * d["h"]
    k = min(px, SVG_SIDE) / max(dw, dh)
    k = min(k, (SVG_PIXELS / (dw * dh)) ** 0.5)
    w, h = max(1, round(dw * k)), max(1, round(dh * k))
    img = QImage(w, h, QImage.Format_RGBA8888_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    try:
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
        p.scale(w / dw, h / dh)
        p.translate(-bx * d["w"], -by * d["h"])
        p.setClipRect(0, 0, d["w"], d["h"])
        VR.paint_document(p, d["doc"])
    finally:
        p.end()
    lost = sum(d["ignored"].values())
    return {"w": w, "h": h, "mode": "RGBAP", "data": bytes(img.constBits()), "size": (d["w"], d["h"]), "box": box,
            "note": "" if not lost else "Una parte del dibujo no se ve aquí" if lost == 1 else f"{lost} partes del dibujo no se ven aquí"}


# ------------------------------------------------------------------ 3D
def _space(sc: dict, m: dict, solid: bool) -> dict:
    """La escena lista para mirar: con aristas vivas, Z arriba en los de impresión y su tamaño de verdad."""
    import numpy as np

    from library import models3d as M3
    from render3d import scene as SC
    if m.get("tris") == 0 or SC.bbox(sc) is None:
        raise Unreadable("damaged", "No tiene ninguna superficie que enseñar.")
    before = SC.bbox(sc)
    diag = float(np.linalg.norm(before[1] - before[0]))
    if not np.isfinite(diag) or diag <= 0:
        raise Unreadable("damaged", "Sus medidas no tienen sentido.")
    sc = M3.thumb_scene(sc, m, solid)
    real = bool(m.get("size_mm")) and 10.0 <= diag <= 1e6           # fuera de ahí la cámara recorta: se ve a otro tamaño
    if real:
        k = diag / M3.THUMB_DIAG
        for n in sc["nodes"]:
            if n["parent"] is None:
                n["matrix"] = (np.diag([k, k, k, 1.0]) @ np.asarray(n["matrix"])).tolist()
    up = solid or m["format"] in M3.Z_UP
    x, y, z = m.get("size_mm") or m.get("size") or (0, 0, 0)
    return {"scene": sc, "size": (x, y, z) if up else (x, z, y), "mm": bool(m.get("size_mm")), "real": real, "z_up": up,
            "tris": m.get("tris") or sum(len(p["tri"]) for me in sc["meshes"].values() for p in me["prims"]),
            "parts": m.get("parts") or 1, "format": m["format"], "solid": solid,
            "color": bool(m.get("materials") or m.get("textures")),
            "notes": [n for n in m.get("notes") or [] if not n.startswith("El archivo no dice sus unidades")][:6]}


def mesh(path: str) -> dict:
    F.check(path)
    from library import models3d as M3
    m, sc = M3.read(path, want_scene=True)
    if m["error"]:
        raise Unreadable("big" if "demasiad" in m["error"] or "memoria" in m["error"] else "damaged", m["error"])
    return _space(sc, m, False)


_engine = None


def solid(path: str) -> dict:
    """Un STEP, un IGES, un BREP o un archivo de FORMS, con el motor de FORMS, que ya va en su propio proceso."""
    F.check(path)
    return _forms(path) if F.ext_of(path) in F.FORMS else _step(path)


def _forms(path: str) -> dict:
    """Pieza, pieza soldada o ensamblaje (D-287): se ve el STEP que lleva dentro; sin él (versión gratuita) o sin motor, su
    miniatura. La receta suelta de antes se rehace. El STEP se saca a una carpeta temporal, nunca junto al archivo."""
    import shutil
    import temporales

    from forms import doc as D
    from forms import kinds as K
    from forms import package as PK
    try:
        if not PK.is_package(path):
            return _recipe(path, D.load(path), K)
        r = PK.read(path, ("step", "png"))
    except D.Newer:
        raise Unreadable("newer") from None
    except OSError:
        raise Unreadable("locked") from None
    except Unreadable:
        raise
    except Exception:                          # noqa: BLE001 — un ZIP de fuera
        raise Unreadable("damaged") from None
    what = K.KINDS.get(r["manifest"].get("kind"))
    extra = {"what": what.name if what else "", "warn": "Se ve como estaba antes de los últimos cambios" if r["stale"] else ""}
    why = ""
    if r["step"]:
        tmp = temporales.carpeta("visor-")
        try:
            p = os.path.join(tmp, "solido.step")
            with open(p, "wb") as f:
                f.write(r["step"])
            return {**_step(p), **extra}
        except Unreadable as e:
            why = e.code
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    if r["png"]:
        try:
            im = _pack(_pillow(io.BytesIO(r["png"])))
            say = "Solo su miniatura: " + ("falta el motor de FORMS" if why == "engine" else "su forma no se ha podido leer" if why
                                           else "se guardó sin su forma exacta")
            return {**extra, "warn": say, "picture": im}
        except Unreadable:
            pass
    raise Unreadable(why or "shapeless")


def _recipe(path: str, doc: dict, K) -> dict:
    """La copia de trabajo o un `.pfform` de antes: sin STEP dentro. Un ensamblaje así solo lo sabe montar FORMS."""
    global _engine
    from forms import engine as FE
    from library import models3d as M3
    k = K.KINDS.get(K.of(doc))
    if k is None or k.id == "assembly":
        raise Unreadable("shapeless")
    if FE.find() is None:
        raise Unreadable("engine")
    _engine = _engine or FE.Engine()
    try:
        sc, body = M3._solid_scene(_engine, path, None, seconds=60)
    except (M3.ModelError, FE.EngineError, ValueError, OSError):
        raise Unreadable("shapeless") from None
    import numpy as np

    from render3d import scene as SC
    lo, hi = np.asarray(body["bbox"] if body.get("bbox") else SC.bbox(sc))
    return {**_space(sc, {"format": "FORMS", "size_mm": (hi - lo).tolist(), "parts": 1, "notes": []}, True), "what": k.name, "warn": ""}


def _step(path: str) -> dict:
    global _engine
    from forms import engine as FE
    if FE.find() is None:
        raise Unreadable("engine")
    from forms import importer as FI
    from library import models3d as M3
    _engine = _engine or FE.Engine()
    try:
        r = FI.look(_engine, path)
        if not r.get("bodies"):
            raise Unreadable("damaged", "No tiene ninguna pieza que enseñar.")
        sc, _body = M3._solid_scene(_engine, path, r)
    except FE.EngineError as e:
        raise Unreadable({"missing": "engine", "start": "engine", "timeout": "slow"}.get(e.code, "damaged")) from None
    except (ValueError, OSError) as e:
        raise Unreadable("damaged", str(e)[:200] if isinstance(e, ValueError) else "") from None
    import numpy as np
    lo = np.min([b["bbox"][0] for b in r["bodies"]], axis=0)
    hi = np.max([b["bbox"][1] for b in r["bodies"]], axis=0)
    notes = ["Un BREP no dice en qué medida está: se enseña en milímetros."] if r["format"] == "BREP" else []
    m = {"format": r["format"], "size_mm": (hi - lo).tolist(), "parts": len(r["bodies"]), "notes": notes}
    return _space(sc, m, True)


JOBS = {"image": image, "raw_quick": raw_quick, "raw_full": raw_full, "data": data, "svg": svg, "mesh": mesh, "solid": solid}


def close() -> None:
    if _engine is not None:
        _engine.close()
