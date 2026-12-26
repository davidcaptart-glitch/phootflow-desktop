"""Vídeo y tipografías en FLOW (motor sin ventanas; las fuentes necesitan QGuiApplication).

Vídeo. Un vídeo de la biblioteca (`flow_assets`, tipo «video») se coloca como un marco de imagen normal cuyo
`path` es su **cartel** (un fotograma en PNG, `poster`, en `%APPDATA%\\PhootFlow\\flow\\carteles`), con
`el["asset"]` = el vídeo y `el["video"] = {"t", "loop", "muted", "autoplay", "controls"}`. Así lo pintan sin saber
nada de vídeo el lienzo, el PDF, la imprenta y las miniaturas (en papel solo existe el cartel), y `relink` del
vídeo no toca el cartel (`video_path` siempre lo busca en `doc["assets"]`). Lo que sí lo reproduce: la
presentación (con la ventana) y el EPUB (`flow_epub` pone un `<video>` encima de la página). `notices` dice lo que
conviene saber antes de exportar (en papel no se mueve, falta el archivo, formato que un lector EPUB no abre).

Tipografías. Las fuentes de la biblioteca (`.ttf`/`.otf`, tipo «font») se registran en Qt con `register` y se
anotan en el documento (`doc["fonts"] = {familia: id del recurso}`, `attach_fonts`) para que el documento se vea
igual en otro equipo o tras copiarlo: `load_fonts` las registra al abrirlo. `used_families` = las que usa el
documento (textos de páginas y maestras, estilos de párrafo); `missing` = las que no están ni en Windows ni en el
documento (para `production.preflight(..., fonts=available(doc))`); `collect` copia los archivos de fuente a una
carpeta para entregar el paquete, avisando de que la licencia la decide el autor de cada fuente.
"""
from __future__ import annotations

import hashlib
import os
import shutil

import flow_assets as FA

EPUB_VIDEO = {".mp4": "video/mp4", ".m4v": "video/mp4", ".webm": "video/webm"}
VIDEO_DEFAULTS = {"t": None, "loop": False, "muted": True, "autoplay": False, "controls": True}


def _cfg() -> str:
    from storage import home as H                # la carpeta de la persona activa (D-447)
    return H.data("flow")


# ------------------------------------------------------------------ vídeo
def probe(path: str) -> dict | None:
    """{w, h, fps, frames, duration} del vídeo, o None si OpenCV no lo abre."""
    import cv2
    cap = cv2.VideoCapture(path)
    try:
        if not cap.isOpened():
            return None
        w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        if w <= 0 or h <= 0:
            return None
        return {"w": w, "h": h, "fps": fps, "frames": n, "duration": n / fps if fps > 0 else 0.0}
    finally:
        cap.release()


def default_time(info: dict) -> float:
    """El instante del cartel por defecto: un 10 % del vídeo (lo primero suele ser negro), como mucho 3 s."""
    return round(min(3.0, 0.1 * float(info.get("duration") or 0.0)), 3)


def poster(path: str, t: float | None = None, folder: str | None = None) -> str | None:
    """PNG del fotograma en el segundo `t` (el de `default_time` si None), en caché por archivo + fecha + instante.
    None si no se puede leer."""
    import cv2
    info = probe(path)
    if not info:
        return None
    if t is None:
        t = default_time(info)
    t = max(0.0, min(float(t), max(0.0, info["duration"] - 1e-3)))
    st = os.stat(path)
    key = hashlib.sha1(f"{os.path.normcase(os.path.abspath(path))}|{int(st.st_mtime)}|{st.st_size}".encode()).hexdigest()[:16]
    folder = folder or os.path.join(_cfg(), "carteles")
    out = os.path.join(folder, f"{key}_{int(round(t * 1000))}.png")
    if os.path.isfile(out):
        return out
    cap = cv2.VideoCapture(path)
    try:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
        ok, frame = cap.read()
        if not ok:                       # algunos contenedores no saltan bien: desde el principio
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, frame = cap.read()
    finally:
        cap.release()
    if not ok or frame is None:
        return None
    os.makedirs(folder, exist_ok=True)
    ok, buf = cv2.imencode(".png", frame)
    if not ok:
        return None
    tmp = out + ".part"
    buf.tofile(tmp)
    os.replace(tmp, out)
    return out


def is_video(el: dict) -> bool:
    return el.get("type") == "image" and isinstance(el.get("video"), dict)


def video_path(doc: dict, el: dict) -> str:
    rec = doc.get("assets", {}).get(el.get("asset") or "")
    return rec.get("path", "") if rec else ""


def add_video(doc: dict, i: int, rec: dict, x: float, y: float, w: float | None = None, h: float | None = None,
              t: float | None = None, folder: str | None = None, **opts) -> dict | None:
    """Coloca el vídeo `rec` (ficha de la biblioteca) en la página i como marco con su cartel. Sin alto o ancho, los
    de su proporción. None si el vídeo no se puede leer."""
    import flow_model as FM
    info = probe(rec["path"])
    if not info:
        return None
    if t is None:
        t = default_time(info)
    pp = poster(rec["path"], t, folder)
    if not pp:
        return None
    ar = info["w"] / info["h"]
    if w is None and h is None:
        pw, _ = FM.page_size(doc, doc["pages"][i])
        w = pw * 0.5
    if h is None:
        h = w / ar
    elif w is None:
        w = h * ar
    FA.place(doc, rec)
    el = FM.add_frame(doc, i, x, y, w, h, asset=rec["id"], path=pp, name=rec.get("name", ""))
    el["video"] = dict(VIDEO_DEFAULTS, t=t, **{k: v for k, v in opts.items() if k in VIDEO_DEFAULTS})
    el["video"]["duration"] = round(info["duration"], 3)
    return el


def set_poster(doc: dict, el: dict, t: float, folder: str | None = None) -> bool:
    """Otro fotograma como cartel. False si no se pudo (el elemento no cambia)."""
    if not is_video(el):
        return False
    pp = poster(video_path(doc, el), t, folder)
    if not pp:
        return False
    el["path"] = pp
    el["video"]["t"] = float(t)
    return True


def refresh_posters(doc: dict, folder: str | None = None) -> int:
    """Rehace los carteles que faltan (otro equipo, caché borrada) o de vídeos que cambiaron. Devuelve cuántos."""
    n = 0
    for pg in doc["pages"] + doc.get("masters", []):
        for el in pg["elements"]:
            if is_video(el) and os.path.exists(video_path(doc, el)):
                pp = poster(video_path(doc, el), el["video"].get("t"), folder)
                if pp and pp != el.get("path"):
                    el["path"] = pp
                    n += 1
    return n


def videos(doc: dict) -> list[tuple[int, dict]]:
    """[(página, elemento)] de los vídeos de las páginas (las maestras no llevan vídeo)."""
    return [(i, el) for i, pg in enumerate(doc["pages"]) for el in pg["elements"] if is_video(el)]


def notices(doc: dict, target: str = "pdf") -> list[dict]:
    """Avisos sobre los vídeos para `target` pdf/print/image (solo el cartel) o epub/present."""
    out = []
    for i, el in videos(doc):
        nm = el.get("name") or "vídeo"
        p = video_path(doc, el)
        if not os.path.exists(p):
            out.append({"level": "error", "code": "video_missing", "page": i, "element": el["id"],
                        "text": f"Página {i + 1}: falta el archivo del vídeo «{nm}»."})
            continue
        if target in ("pdf", "print", "image"):
            out.append({"level": "info", "code": "video_poster", "page": i, "element": el["id"],
                        "text": f"Página {i + 1}: «{nm}» sale como imagen fija (su cartel)."})
        elif target == "epub" and os.path.splitext(p)[1].lower() not in EPUB_VIDEO:
            out.append({"level": "warning", "code": "video_format", "page": i, "element": el["id"],
                        "text": f"Página {i + 1}: «{nm}» es {os.path.splitext(p)[1]}; los lectores EPUB abren MP4 "
                                "o WebM. Se pondrá solo el cartel."})
    return out


# ------------------------------------------------------------------ tipografías
_registered: dict[str, list[str]] = {}


def register(path: str) -> list[str]:
    """Registra el archivo de fuente en Qt (una vez) y devuelve sus familias ([] si no es válido)."""
    import graphics_fonts as GF
    from PySide6.QtGui import QFontDatabase
    key = os.path.normcase(os.path.abspath(path))
    if key not in _registered:
        with GF.quiet():
            fid = QFontDatabase.addApplicationFont(path) if os.path.isfile(path) else -1
        _registered[key] = list(QFontDatabase.applicationFontFamilies(fid)) if fid >= 0 else []
    return _registered[key]


def attach_fonts(doc: dict, recs: list[dict]) -> dict[str, str]:
    """Anota en el documento las fuentes de la biblioteca (fichas de tipo «font»): {familia: id}. Las registra."""
    added = {}
    fonts = doc.setdefault("fonts", {})
    for rec in recs:
        if rec.get("kind") != "font":
            continue
        fams = register(rec["path"])
        if not fams:
            continue
        FA.place(doc, rec)
        for f in fams:
            fonts[f] = rec["id"]
            added[f] = rec["id"]
    return added


def load_fonts(doc: dict) -> list[str]:
    """Al abrir: registra las fuentes anotadas en el documento. Devuelve las familias que no se pudieron cargar."""
    bad = []
    for fam, aid in (doc.get("fonts") or {}).items():
        rec = doc.get("assets", {}).get(aid)
        if not rec or fam not in register(rec.get("path", "")):
            bad.append(fam)
    return bad


def used_families(doc: dict) -> set[str]:
    out = set()
    for pg in doc["pages"] + doc.get("masters", []):
        for el in pg["elements"]:
            if el.get("type") == "text" and el.get("font"):
                out.add(el["font"])
    styles = (doc.get("styles") or {}).get("para") or []
    for st in styles if isinstance(styles, list) else styles.values():
        if isinstance(st, dict) and st.get("font"):
            out.add(st["font"])
    return out


def available(doc: dict) -> set[str]:
    """Familias que este equipo puede pintar: las instaladas y las del documento que se han cargado."""
    from PySide6.QtGui import QFontDatabase
    import graphics_fonts as GF
    load_fonts(doc)
    return set(QFontDatabase.families()) | set(GF.load())          # Windows da «Archivo» por «Archivo Black»


def missing(doc: dict) -> list[str]:
    have = {f.lower() for f in available(doc)}
    return sorted(f for f in used_families(doc) if f.lower() not in have)


def unused_fonts(doc: dict) -> list[str]:
    """Familias anotadas en el documento que ya no usa ningún texto ni estilo."""
    used = {f.lower() for f in used_families(doc)}
    return sorted(f for f in (doc.get("fonts") or {}) if f.lower() not in used)


def collect(doc: dict, folder: str, only_used: bool = True) -> list[str]:
    """Copia a `folder` los archivos de fuente del documento (sin repetir, sin pisar). Devuelve las rutas copiadas.
    Quien entrega el paquete responde de la licencia de cada fuente."""
    used = {f.lower() for f in used_families(doc)}
    out, seen = [], set()
    for fam, aid in (doc.get("fonts") or {}).items():
        if only_used and fam.lower() not in used:
            continue
        rec = doc.get("assets", {}).get(aid)
        src = rec.get("path", "") if rec else ""
        if not os.path.isfile(src) or src in seen:
            continue
        seen.add(src)
        os.makedirs(folder, exist_ok=True)
        dst = os.path.join(folder, os.path.basename(src))
        if os.path.exists(dst):
            continue
        shutil.copy2(src, dst)
        out.append(dst)
    return out
