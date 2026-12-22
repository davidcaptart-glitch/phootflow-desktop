"""LIBRARY · buscar por contenido (sin Qt): metadatos EXIF y etiquetas de la IA local de las fotos e imágenes.

Nada sale del equipo: el EXIF se lee del archivo (`engine.read_meta`, también HEIC/WebP por Pillow) y las etiquetas
son de CLIP ViT-B/32 local (el modelo de imagen de `scene_ai`, que Events descarga al pedir la IA de escena) contra
textos ya calculados en `assets/library/contenido_embeddings.*` (`tools/crear_embeddings_contenido.py`). Sin el
modelo no se descarga nada: solo se lee el EXIF.

Lo que se guarda en `meta` del activo (y entra en el texto de búsqueda con `search_words`):
    camera, lens, captured (ISO), captured_ts, width, height, orientation,
    exif = {make, model, iso, fnumber, exposure, focal},
    content = [claves de LABELS], content_scores = {clave: probabilidad}, content_sig = firma de lo leído.

`run(cat, tagger, cancelled, progress)` recorre lo que falta (`pending`: fotos e imágenes locales cuya firma —tamaño,
fecha, versión y si hubo IA— no es la guardada) y escribe con `Catalog.update_asset(source="ai")`. Nunca toca el
archivo. Lo pone a trabajar `library_ui.ContentThread` tras poner LIBRARY al día.
"""
from __future__ import annotations

import datetime as dt
import os

VERSION = 1
SMALL_PX = 448                  # lado del que se saca la imagen para CLIP (recorta a 224)
MIN_P = 0.12                    # una etiqueta entra si la IA le da al menos esto…
MAX_LABELS = 4                  # … y como mucho estas por foto
TYPES = ("photo", "image")
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EMB = os.path.join(HERE, "assets", "library", "contenido_embeddings.npy")

# clave → (nombre, otras palabras con las que se busca)
LABELS = {
    "retrato": ("Retrato", ["persona", "cara"]),
    "grupo": ("Grupo", ["personas", "gente", "multitud"]),
    "ninos": ("Niños", ["niño", "niña", "infantil"]),
    "bebe": ("Bebé", ["recién nacido"]),
    "boda": ("Boda", ["novia", "novios", "nupcial"]),
    "pareja": ("Pareja", ["romántica"]),
    "fiesta": ("Fiesta", ["celebración", "baile"]),
    "concierto": ("Concierto", ["escenario", "música", "músico"]),
    "discoteca": ("Discoteca", ["club", "noche", "dj"]),
    "deporte": ("Deporte", ["partido", "jugador", "deportista"]),
    "religion": ("Iglesia", ["ceremonia", "comunión", "bautizo"]),
    "perro": ("Perro", ["mascota"]),
    "gato": ("Gato", ["mascota"]),
    "caballo": ("Caballo", []),
    "coche": ("Coche", ["vehículo", "automóvil"]),
    "moto": ("Moto", ["motocicleta", "vehículo"]),
    "bicicleta": ("Bicicleta", ["bici", "ciclismo"]),
    "comida": ("Comida", ["plato", "gastronomía", "restaurante"]),
    "bebida": ("Bebida", ["copa", "cóctel", "café", "vino"]),
    "tarta": ("Tarta", ["pastel", "cumpleaños"]),
    "flores": ("Flores", ["ramo", "flor"]),
    "playa": ("Playa", ["mar", "arena"]),
    "montana": ("Montaña", ["montañas", "paisaje"]),
    "bosque": ("Bosque", ["árboles", "naturaleza"]),
    "campo": ("Campo", ["naturaleza", "paisaje"]),
    "ciudad": ("Ciudad", ["calle", "urbano"]),
    "edificio": ("Edificio", ["arquitectura", "fachada", "monumento"]),
    "interior": ("Interior", ["casa", "habitación"]),
    "noche": ("Noche", ["nocturna", "luces"]),
    "atardecer": ("Atardecer", ["puesta de sol", "ocaso"]),
    "nieve": ("Nieve", ["invierno"]),
    "agua": ("Agua", ["piscina", "lago", "río"]),
    "producto": ("Producto", ["bodegón", "tienda"]),
    "moda": ("Moda", ["ropa", "prenda", "modelo"]),
    "texto": ("Texto", ["documento", "cartel"]),
    "logo": ("Logo", ["logotipo", "icono"]),
    "ilustracion": ("Ilustración", ["dibujo"]),
    "pantalla": ("Captura de pantalla", ["pantallazo"]),
}
RAW_EXT = {".arw", ".srf", ".sr2", ".cr2", ".cr3", ".crw", ".nef", ".nrw", ".raf", ".dng", ".orf", ".rw2", ".raw",
           ".pef", ".srw", ".x3f", ".3fr", ".iiq"}


def label_name(key: str) -> str:
    return LABELS.get(key, (key, []))[0]


def search_words(meta: dict | None) -> list[str]:
    """Palabras que suma lo leído al texto de búsqueda del activo (etiquetas con sus sinónimos, cámara, objetivo)."""
    m = meta if isinstance(meta, dict) else {}
    out = []
    for k in m.get("content") or []:
        name, more = LABELS.get(k, (str(k), []))
        out += [name, *more]
    out += [str(m[k]) for k in ("camera", "lens") if m.get(k)]
    return out


# ------------------------------------------------------------------ leer
def _num(v) -> float | None:
    try:
        while isinstance(v, (list, tuple)):                       # [Ratio], [(2.8,)]…
            v = v[0] if v else None
        if v is None:
            return None
        for n, d in (("num", "den"), ("numerator", "denominator")):   # exifread.Ratio, Fraction, IFDRational
            if hasattr(v, n) and hasattr(v, d):
                return float(getattr(v, n)) / float(getattr(v, d)) if getattr(v, d) else None
        s = str(v)
        if "/" in s:
            a, b = s.split("/", 1)
            return float(a) / float(b) if float(b) else None
        return float(s)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _size(path: str) -> tuple[int, int] | None:
    """Ancho y alto tal como se ve (con el giro del EXIF); los RAW por su JPEG incrustado no cuentan."""
    if os.path.splitext(path)[1].lower() in RAW_EXT:
        return None
    try:
        from PIL import Image
        with Image.open(path) as im:
            w, h = im.size
            o = (im.getexif() or {}).get(0x0112, 1)
        return (h, w) if o in (5, 6, 7, 8) else (w, h)
    except Exception:  # noqa: BLE001  (un archivo dañado no para nada)
        return None


def exif_meta(path: str) -> dict:
    """Lo que se sabe del archivo sin abrir la foto entera: cámara, objetivo, fecha, tamaño y exposición."""
    import engine as E
    ph = E.Photo(path=path)
    E.read_meta(ph)
    m = ph.meta or {}
    out: dict = {}
    make, model = str(m.get("make") or "").strip(), str(m.get("model") or "").strip()
    cam = model if (not make or model.lower().startswith(make.lower().split()[0])) else f"{make} {model}"
    if cam.strip():
        out["camera"] = cam.strip()
    if str(m.get("lens") or "").strip():
        out["lens"] = str(m["lens"]).strip()
    if ph.when:
        out["captured"] = ph.when.replace(microsecond=0).isoformat()
        out["captured_ts"] = ph.when.timestamp()
    ex = {"make": make or None, "model": model or None, "iso": int(ph.iso) if ph.iso else None,
          "fnumber": _num(m.get("fnumber")), "exposure": _num(m.get("exposure")), "focal": _num(m.get("focal"))}
    ex = {k: (round(v, 6) if isinstance(v, float) else v) for k, v in ex.items() if v is not None}
    if ex:
        out["exif"] = ex
    wh = _size(path)
    if wh:
        out["width"], out["height"] = wh
        r = wh[0] / max(1, wh[1])
        out["orientation"] = "cuadrada" if 0.97 <= r <= 1.03 else ("horizontal" if r > 1 else "vertical")
    return out


def load_small(path: str, px: int = SMALL_PX):
    """RGB 0..1 pequeño para la IA (el JPEG incrustado de un RAW; los JPEG, con el modo borrador). None si no se
    puede."""
    import io
    import numpy as np
    from PIL import Image, ImageOps
    try:
        if os.path.splitext(path)[1].lower() in RAW_EXT:
            import rawpy
            with rawpy.imread(path) as r:
                th = r.extract_thumb()
            if th.format == rawpy.ThumbFormat.JPEG:
                im = Image.open(io.BytesIO(th.data))
            else:
                im = Image.fromarray(np.asarray(th.data))
        else:
            try:
                import pillow_heif
                pillow_heif.register_heif_opener()
            except Exception:  # noqa: BLE001  (sin HEIF: esas no se leen)
                pass
            im = Image.open(path)
        im.draft("RGB", (px, px))
        im = ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
            im = Image.alpha_composite(bg, im)
        im = im.convert("RGB")
        im.thumbnail((px, px))
        return np.asarray(im, dtype=np.float32) / 255.0
    except Exception:  # noqa: BLE001
        return None


class Tagger:
    """Etiquetas de contenido con CLIP local. Seguro con hilos (comparte la sesión de onnxruntime)."""

    def __init__(self, model_path: str, emb_path: str = EMB, threads: int = 2):
        import scene_ai
        self.ai = scene_ai.SceneAI(model_path, emb_path, threads=threads)
        self.keys = [k for k in self.ai.keys]

    @classmethod
    def for_cfg(cls, cfg_dir: str) -> "Tagger | None":
        """El de este equipo si el modelo ya está descargado y hay textos calculados; si no, None (no descarga)."""
        import scene_ai
        model = os.path.join(cfg_dir, "modelos", scene_ai.MODEL_FILE)
        if not (os.path.isfile(model) and os.path.isfile(EMB)):
            return None
        try:
            return cls(model)
        except Exception:  # noqa: BLE001  (sin onnxruntime o textos dañados: solo EXIF)
            return None

    def labels(self, rgb01) -> list[tuple[str, float]]:
        p = self.ai.scores(rgb01)
        best = sorted(p.items(), key=lambda kv: -kv[1])
        out = [(k, round(v, 3)) for k, v in best if v >= MIN_P][:MAX_LABELS]
        return out


# ------------------------------------------------------------------ catálogo
def signature(asset: dict, tagged: bool) -> str:
    """Tamaño y fecha del archivo tal como está ahora (no los del catálogo, que puede no haberlo visto cambiar)."""
    try:
        st = os.stat(asset["path"])
        size, mtime = st.st_size, round(st.st_mtime, 3)
    except OSError:
        size, mtime = asset.get("size"), asset.get("mtime")
    return f"{size}:{mtime}:{VERSION}:{'ia' if tagged else 'exif'}"


def pending(cat, tagged: bool, limit: int | None = None) -> list[dict]:
    """Fotos e imágenes locales que existen y aún no tienen leído lo de esta versión."""
    out = []
    for a in cat.find(types=TYPES, sort="added"):
        if a.get("provider") not in ("local", None) or not os.path.isfile(a["path"]):
            continue
        if (a["meta"] or {}).get("content_sig") == signature(a, tagged):
            continue
        out.append(a)
        if limit and len(out) >= limit:
            break
    return out


def read_one(asset: dict, tagger: Tagger | None) -> dict:
    """Lo que se guardará en `meta` (sin escribirlo)."""
    try:
        meta = exif_meta(asset["path"])
    except Exception:  # noqa: BLE001
        meta = {}
    if tagger is not None:
        rgb = load_small(asset["path"])
        if rgb is not None:
            try:
                labs = tagger.labels(rgb)
            except Exception:  # noqa: BLE001  (un fallo de la IA no deja la foto a medias: solo EXIF)
                labs = []
            meta["content"] = [k for k, _ in labs]
            meta["content_scores"] = {k: v for k, v in labs}
    meta["content_sig"] = signature(asset, tagger is not None)
    meta["content_at"] = dt.datetime.now().replace(microsecond=0).isoformat()
    return meta


def index_one(cat, asset: dict, tagger: Tagger | None) -> dict:
    meta = read_one(asset, tagger)
    old = asset.get("meta") or {}
    for k in ("camera", "lens", "captured", "width", "height", "orientation"):
        if old.get(k) not in (None, "") and k not in meta:
            meta.pop(k, None)                       # lo que puso otro (un módulo) y aquí no se sabe, se queda
    return cat.update_asset(asset["id"], source="ai", by="", touch=False, meta=meta)


def run(cat, tagger: Tagger | None = None, cancelled=lambda: False, progress=None, limit: int | None = None) -> int:
    """Lee lo que falta. Devuelve cuántos activos se pusieron al día."""
    todo = pending(cat, tagger is not None, limit)
    n = 0
    for i, a in enumerate(todo):
        if cancelled():
            break
        try:
            index_one(cat, a, tagger)
            n += 1
        except Exception:  # noqa: BLE001  (borrado del catálogo mientras tanto, catálogo cerrado…)
            pass
        if progress:
            progress(i + 1, len(todo))
    return n


def find_by_content(cat, key: str, **kw) -> list[dict]:
    """Los activos con esa etiqueta (además de buscar por texto, que ya incluye sus nombres)."""
    return [a for a in cat.find(types=TYPES, **kw) if key in ((a["meta"] or {}).get("content") or [])]
