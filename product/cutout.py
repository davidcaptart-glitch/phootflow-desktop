"""Recorte del producto (sin Qt): separar el producto del fondo, refinar el borde y retocarlo con el pincel.

1. **Máscara de partida**: IS-Net general (`MODEL_*`: Apache-2.0, ONNX de las releases de rembg, 179 MB, SHA-256
   comprobado; se descarga a la carpeta de modelos la primera vez que se pide, `ensure_model`) a 1024 × 1024, o sin
   IA el quitar fondo de Graphics (`graphics_engine.remove_background`: fondo liso del estudio o GrabCut). Se guarda
   en caché junto a la foto (`.phootflow/product/mascaras/`), así que rehacer el refinado no vuelve a pasar el modelo.
2. **Refinado** (`refine`): ajustar el borde a la foto con el filtro guiado de `bokeh.subject_alpha`, quedarse con
   el objeto principal, tapar motas, suavizar el contorno, crecer o encoger y difuminar. Las medidas van en px a
   1000 px de lado largo, así que valen igual en la vista previa y a resolución completa.
3. **Pincel** (`apply_strokes`): trazos «añadir» y «quitar» en coordenadas 0..1 de la foto, que mandan sobre todo.

**Fidelidad**: el recorte solo decide la transparencia. Los píxeles del producto salen tal cual (sin
descontaminar el color del borde ni retocar nada): en el PNG transparente el color de cada píxel visible es el de
la foto de partida. Las transparencias reales (cristal, líquidos) piden retoque a mano: la IA no las sabe.

`save` escribe el resultado como imágenes nuevas en `<carpeta>/Recortes/<producto>/` (PNG transparente y/o JPG sobre
blanco), las registra como derivadas de la foto (`model.add_derived`) y guarda los ajustes en la foto de partida
para poder rehacerlo. Nunca escribe en `Originales/`.
"""
from __future__ import annotations

import hashlib
import os
import threading
import urllib.request

import cv2
import numpy as np

import product.model as PM

MODEL_URL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/isnet-general-use.onnx"
MODEL_SHA256 = "60920e99c45464f2ba57bee2ad08c919a52bbf852739e96947fbb4358c0d964a"
MODEL_SIZE = 178648008
MODEL_MB = 179
MODEL_FILE = "isnet-general-use.onnx"
MODEL_LICENSE = "Apache-2.0 (IS-Net / DIS, xuebinqin)"
MODEL_SIDE = 1024
WORK_PX = 1600          # vista previa
CACHE_DIR = os.path.join(".phootflow", "product", "mascaras")
BACKGROUNDS = ("transparent", "white")
_S = {"session": None, "lock": threading.Lock(), "dir": ""}


class ModelMissing(RuntimeError):
    """Se pidió el recorte con IA y el modelo no está descargado."""


# ------------------------------------------------------------------ modelo
def models_dir() -> str:
    if _S["dir"]:
        return _S["dir"]
    import fx_engine as FX
    return FX.models_dir()


def configure(model_dir: str) -> None:
    _S["dir"] = model_dir
    _S["session"] = None


def model_path() -> str:
    return os.path.join(models_dir(), MODEL_FILE)


def model_ready() -> bool:
    p = model_path()
    return os.path.isfile(p) and os.path.getsize(p) == MODEL_SIZE


def ensure_model(progress=None) -> str:
    """Descarga IS-Net (179 MB) la primera vez, comprobando su SHA-256. Lanza RuntimeError si no cuadra."""
    if model_ready():
        return model_path()
    import net
    os.makedirs(models_dir(), exist_ok=True)
    path = model_path()
    tmp = path + ".part"
    h = hashlib.sha256()
    req = urllib.request.Request(MODEL_URL, headers={"User-Agent": "PhootFlow"})
    with net.urlopen(req, timeout=60) as r, open(tmp, "wb") as out:
        total = int(r.headers.get("Content-Length") or MODEL_SIZE)
        done = 0
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            out.write(chunk)
            h.update(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    if h.hexdigest() != MODEL_SHA256:
        os.remove(tmp)
        raise RuntimeError("El modelo de recortar ha llegado dañado. Vuelve a descargarlo.")
    os.replace(tmp, path)
    return path


def _session():
    with _S["lock"]:
        if _S["session"] is None:
            if not model_ready():
                raise ModelMissing("Falta el modelo de recorte (IS-Net).")
            import onnxruntime as ort
            opt = ort.SessionOptions()
            opt.intra_op_num_threads = max(1, min(4, (os.cpu_count() or 2) - 1))
            path = model_path()
            ses = ort.InferenceSession(path, opt, providers=["CPUExecutionProvider"])
            if path != model_path():        # la carpeta de modelos cambió mientras se cargaba
                return ses
            _S["session"] = ses
        return _S["session"]


def predict(rgb: np.ndarray, session=None) -> np.ndarray:
    """Alfa del objeto principal (float32 0..1) a MODEL_SIDE × MODEL_SIDE. `rgb`: uint8 RGB(A) de cualquier tamaño."""
    s = session or _session()
    x = cv2.resize(np.ascontiguousarray(rgb[..., :3]), (MODEL_SIDE, MODEL_SIDE),
                   interpolation=cv2.INTER_AREA).astype(np.float32)
    x = x / max(float(x.max()), 1e-6) - 0.5        # la normalización con la que se entrenó (media 0,5, desv. 1)
    x = np.ascontiguousarray(x.transpose(2, 0, 1)[None])
    y = s.run(None, {s.get_inputs()[0].name: x})[0][0, 0].astype(np.float32)
    lo, hi = float(y.min()), float(y.max())
    return (y - lo) / (hi - lo) if hi - lo > 1e-6 else np.zeros_like(y)


def classic(rgb: np.ndarray) -> np.ndarray:
    """Sin IA: el quitar fondo de Graphics (fondo liso de estudio por color; si no, GrabCut). Alfa float32."""
    import graphics_engine as G
    out, _ = G.remove_background(np.ascontiguousarray(rgb[..., :3]).astype(np.uint8), "auto", feather=0)
    return out[..., 3].astype(np.float32) / 255.0


# ------------------------------------------------------------------ máscara de partida (con caché)
def _cache_path(photo: str, method: str) -> str:
    os.stat(photo)                                  # si no está, que lo diga aquí
    d = os.path.join(os.path.dirname(os.path.abspath(photo)), CACHE_DIR)
    return os.path.join(d, f"{os.path.basename(photo)}.{method}.{look(photo)}.png")


def base_alpha(photo: str, method: str, rgb: np.ndarray | None = None) -> np.ndarray:
    """Máscara de partida de la foto (float32 0..1, a su resolución de cálculo), de la caché si está."""
    cp = _cache_path(photo, method)
    a = None
    if os.path.isfile(cp):   # cv2.imread no abre rutas con tildes en Windows
        a = cv2.imdecode(np.fromfile(cp, np.uint8), cv2.IMREAD_GRAYSCALE)
    if a is not None:
        return a.astype(np.float32) / 255.0
    if rgb is None:
        rgb = load(photo, WORK_PX)
    if method == "ai":
        a = predict(rgb)
    else:
        a = classic(rgb if max(rgb.shape[:2]) <= WORK_PX else _fit(rgb, WORK_PX))
    os.makedirs(os.path.dirname(cp), exist_ok=True)
    for old in os.listdir(os.path.dirname(cp)):     # la de una versión anterior de la foto sobra
        if old.startswith(f"{os.path.basename(photo)}.{method}.") and old != os.path.basename(cp) \
                and not old.endswith(".part"):
            try:
                os.remove(os.path.join(os.path.dirname(cp), old))
            except OSError:
                pass
    ok, buf = cv2.imencode(".png", np.clip(a * 255 + 0.5, 0, 255).astype(np.uint8))
    if ok:
        with open(cp + ".part", "wb") as f:
            f.write(buf.tobytes())
        os.replace(cp + ".part", cp)
    return a


# ------------------------------------------------------------------ refinado y pincel
def _fit(rgb: np.ndarray, side: int) -> np.ndarray:
    h, w = rgb.shape[:2]
    f = side / max(h, w)
    return cv2.resize(rgb, (max(1, round(w * f)), max(1, round(h * f))), interpolation=cv2.INTER_AREA) \
        if f < 1 else rgb


def edited(photo: str) -> str:
    """«edits», «studio» o "" si la foto no tiene retoque ni revelado (las estrellas no cuentan). Barato: casi siempre
    basta con ver que no hay archivo."""
    import workspaces.photo_delivery as PD
    st = PM.edit_state(photo)
    folder = os.path.dirname(photo)
    if st["edits"]:
        import edits_engine as EE
        if EE.has_edits(EE.load(folder, photo)):
            return "edits"
    if st["studio"]:
        import studio_engine as SE
        if PD._developed(SE.load(folder, photo)):
            return "studio"
    return ""


def look(photo: str) -> str:
    """Huella de cómo está la foto ahora: el archivo y lo hecho en Studio y Edits. Cambia si algo de eso cambia."""
    import workspaces.photo_delivery as PD
    try:
        st = os.stat(photo)
    except OSError:
        return ""
    out = f"{st.st_size}-{int(st.st_mtime)}"
    if edited(photo):
        import edits_engine as EE
        import ratings as RT
        out += PD._hash(RT.settings_path(photo), RT.MARK_KEYS) + PD._hash(EE.doc_path(os.path.dirname(photo), photo))
    return out


def load(photo: str, max_side: int = 0) -> np.ndarray:
    """La foto como RGB uint8, con lo que le hiciste en Studio y Edits (los RAW sin tocar, revelados como en Events)."""
    if edited(photo):
        import edits_engine as EE
        folder = os.path.dirname(photo)
        img, alpha = EE.render_final(folder, photo, EE.load(folder, photo) or EE.new_doc(), max_side or None)
        img = img[..., :3]
        if alpha is not None:                       # con el fondo quitado en Edits: sobre blanco
            a = alpha if alpha.ndim == 3 else alpha[..., None]
            img = img * a + (1 - a)
        return np.ascontiguousarray((np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8))
    import graphics_engine as G
    rgb = G.load_rgb(photo, max_side)
    if rgb is None:
        raise ValueError(f"No se pudo abrir la foto: {photo}")
    return np.ascontiguousarray(rgb[..., :3])


def _px(v: float, long_side: int) -> float:
    """Medida de los ajustes (px a 1000 px de lado largo) en px de esta imagen."""
    return v * long_side / 1000.0


def _keep_main(a: np.ndarray) -> np.ndarray:
    """El objeto principal y lo que sea al menos un 5 % de él (un set de varias piezas se conserva)."""
    m = (a > 0.5).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    if n <= 2:
        return a
    areas = st[1:, cv2.CC_STAT_AREA]
    keep = np.isin(lab, 1 + np.flatnonzero(areas >= 0.05 * areas.max()))
    near = cv2.dilate(keep.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0    # el borde suave de lo que queda
    return np.where(near, a, 0).astype(np.float32)


def _fill_specks(a: np.ndarray) -> np.ndarray:
    """Tapa los agujeros diminutos (motas del modelo). El hueco de un asa o de una botella con cristal no se toca:
    solo lo que es menos del 0,3 % del objeto."""
    import bokeh as BK
    return BK.fill_enclosed(a, max_frac=0.003)


def refine(rgb: np.ndarray, base: np.ndarray, s: dict) -> np.ndarray:
    """Alfa final (float32 0..1) al tamaño de `rgb` a partir de la máscara de partida y los ajustes."""
    h, w = rgb.shape[:2]
    long_side = max(h, w)
    a = cv2.resize(base.astype(np.float32), (w, h), interpolation=cv2.INTER_LINEAR)
    if s.get("edge", True):
        import bokeh as BK
        a = BK.subject_alpha(rgb.astype(np.float32) / 255.0, a)
    a = np.clip(a, 0, 1)
    if s.get("largest", True):
        a = _keep_main(a)
    if s.get("fill", True):
        a = _fill_specks(a)
    sm = float(s.get("smooth", 0) or 0)
    if sm > 0:
        sig = max(0.5, _px(sm / 100.0 * 6.0, long_side))
        b = cv2.GaussianBlur(a, (0, 0), sig)
        t = np.clip((b - 0.35) / 0.3, 0, 1)
        a = (t * t * (3 - 2 * t)).astype(np.float32)
    sh = _px(float(s.get("shift", 0) or 0), long_side)
    if abs(sh) >= 0.5:
        r = int(round(abs(sh)))
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
        a = cv2.dilate(a, k) if sh > 0 else cv2.erode(a, k)
    fe = _px(float(s.get("feather", 0) or 0), long_side)
    if fe > 0.3:
        a = cv2.GaussianBlur(a, (0, 0), fe)
    return apply_strokes(np.clip(a, 0, 1).astype(np.float32), s.get("strokes") or [])


def stroke_mask(shape, st: dict) -> np.ndarray:
    """Un trazo del pincel como máscara float32 0..1 (borde algo suave)."""
    h, w = shape[:2]
    long_side = max(h, w)
    r = max(1, int(round(st["r"] * long_side)))
    m = np.zeros((h, w), np.uint8)
    if any(len(q) > 2 for q in st["pts"]):                  # con la presión del lápiz: el radio cambia por punto
        pts = [(int(round(q[0] * w)), int(round(q[1] * h)), max(1, int(round(r * (q[2] if len(q) > 2 else 1.0)))))
               for q in st["pts"]]
        for (x0, y0, r0), (x1, y1, r1) in zip(pts, pts[1:]):   # el radio cambia poco a poco a lo largo del tramo
            n = max(1, int(np.hypot(x1 - x0, y1 - y0) / max(1.0, 0.4 * min(r0, r1))))
            for t in np.linspace(0.0, 1.0, n + 1):
                cv2.circle(m, (int(round(x0 + (x1 - x0) * t)), int(round(y0 + (y1 - y0) * t))),
                           max(1, int(round(r0 + (r1 - r0) * t))), 255, -1, cv2.LINE_AA)
        for x, y, rr in pts:
            cv2.circle(m, (x, y), rr, 255, -1, cv2.LINE_AA)
        f = m.astype(np.float32) / 255.0
        soft = max(0.0, 0.12 * r)
        return cv2.GaussianBlur(f, (0, 0), soft) if soft > 0.5 else f
    pts = [(int(round(u * w)), int(round(v * h))) for u, v in st["pts"]]
    if len(pts) == 1:
        cv2.circle(m, pts[0], r, 255, -1, cv2.LINE_AA)
    else:
        cv2.polylines(m, [np.array(pts, np.int32)], False, 255, 2 * r, cv2.LINE_AA)
        for q in (pts[0], pts[-1]):
            cv2.circle(m, q, r, 255, -1, cv2.LINE_AA)
    f = m.astype(np.float32) / 255.0
    soft = max(0.0, 0.12 * r)
    return cv2.GaussianBlur(f, (0, 0), soft) if soft > 0.5 else f


def apply_strokes(a: np.ndarray, strokes: list) -> np.ndarray:
    for st in strokes:
        m = stroke_mask(a.shape, st)
        a = np.maximum(a, m) if st["op"] == "add" else np.minimum(a, 1.0 - m)
    return a.astype(np.float32)


# ------------------------------------------------------------------ resultado
def compose(rgb: np.ndarray, alpha: np.ndarray, bg: str = "transparent") -> np.ndarray:
    """RGBA uint8 (transparente: el color de la foto tal cual) o RGB sobre blanco."""
    a8 = np.clip(alpha * 255 + 0.5, 0, 255).astype(np.uint8)
    if bg == "transparent":
        return np.dstack([rgb[..., :3], a8])
    if bg != "white":
        raise ValueError(bg)
    a = alpha[..., None].astype(np.float32)
    return np.clip(rgb[..., :3].astype(np.float32) * a + 255.0 * (1 - a) + 0.5, 0, 255).astype(np.uint8)


def cutout(photo: str, settings: dict | None, max_side: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """(RGB uint8, alfa float32) de la foto recortada con estos ajustes (max_side = 0: resolución completa).
    Lanza ModelMissing si se pide la IA y no está el modelo."""
    s = PM.clean_cutout(settings or {}) or dict(PM.CUTOUT_DEFAULTS)
    rgb = load(photo, max_side)
    small = rgb if max(rgb.shape[:2]) <= WORK_PX else None
    base = base_alpha(photo, s["method"], small)
    return rgb, refine(rgb, base, s)


def coverage(alpha: np.ndarray) -> float:
    """Parte de la foto que ocupa el producto (0..1)."""
    return float((alpha > 0.5).mean())


def _out_path(doc: dict, prod: dict, src: dict, suffix: str, ext: str) -> str:
    """Dónde va un resultado: el de antes de esta foto y este proceso si ya existía; si no, un nombre libre."""
    for im in PM.derived(doc, prod["id"], src["id"], "cutout"):
        p = PM.image_path(doc, im)
        if p.lower().endswith(suffix + ext):
            return p
    d = PM.cutout_folder(doc["folder"] or os.path.dirname(PM.image_path(doc, src)), prod)
    stem = os.path.splitext(os.path.basename(PM.image_path(doc, src)))[0]
    p, n = os.path.join(d, stem + suffix + ext), 2
    while os.path.exists(p):
        p, n = os.path.join(d, f"{stem} ({n}){suffix}{ext}"), n + 1
    return p


def _write(path: str, img: np.ndarray, jpg: bool) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    bgr = cv2.cvtColor(img, cv2.COLOR_RGBA2BGRA if img.shape[2] == 4 else cv2.COLOR_RGB2BGR)
    ok, buf = cv2.imencode(".jpg" if jpg else ".png", bgr,
                           [cv2.IMWRITE_JPEG_QUALITY, 95] if jpg else [cv2.IMWRITE_PNG_COMPRESSION, 6])
    if not ok:
        raise OSError(f"No se pudo escribir {path}")
    with open(path + ".part", "wb") as f:
        f.write(buf.tobytes())
    os.replace(path + ".part", path)


OUTPUTS = {"transparent": ("-recorte", ".png"), "white": ("-fondo-blanco", ".jpg")}


def stale(doc: dict, pid: str, im: dict) -> bool:
    """¿El recorte o la escena es de antes del último cambio de la foto (o del recorte) de donde sale?"""
    src = PM.image(doc, pid, im["derived_from"]) if im["process"] and im["made_from"] else None
    now = look(PM.image_path(doc, src)) if src else ""
    return bool(now) and now != im["made_from"]


def pending(doc: dict) -> list[tuple[str, str]]:
    """(producto, foto) de las fotos sin recorte, o con uno de antes de su último cambio."""
    out = []
    for p in doc["products"]:
        for im in p["images"]:
            if im["process"] or not os.path.isfile(PM.image_path(doc, im)):
                continue
            cuts = PM.derived(doc, p["id"], im["id"], "cutout")
            if not cuts or any(stale(doc, p["id"], c) for c in cuts):
                out.append((p["id"], im["id"]))
    return out


def save(doc: dict, pid: str, iid: str, settings: dict, outputs=("transparent",)) -> list[dict]:
    """Recorta la foto a resolución completa, escribe los resultados en `Recortes/<producto>/` y los registra como
    imágenes derivadas. Guarda los ajustes en la foto de partida. Devuelve las imágenes (nuevas o actualizadas)."""
    prod = PM.product(doc, pid)
    src = PM.image(doc, pid, iid)
    if prod is None or src is None:
        raise KeyError(iid)
    if src["process"]:
        raise ValueError("Esta imagen ya es un resultado: recorta la foto de la que sale.")
    s = PM.clean_cutout(settings) or dict(PM.CUTOUT_DEFAULTS)
    photo = PM.image_path(doc, src)
    was = look(photo)
    rgb, alpha = cutout(photo, s)
    out = []
    for kind in outputs:
        suffix, ext = OUTPUTS[kind]
        path = _out_path(doc, prod, src, suffix, ext)
        _write(path, compose(rgb, alpha, kind), ext == ".jpg")
        im = PM.add_derived(doc, pid, iid, path, "cutout")
        im["made_from"] = was
        out.append(im)
    src["cutout"] = s
    return out
