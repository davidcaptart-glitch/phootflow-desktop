"""Procesos de REAL ESTATE STUDIO sobre las fotos de una propiedad (sin Qt).

Une la propiedad (`realestate.model`) con los motores comunes: `stack` (HDR) y `perspective` (verticales, lente).
Nunca toca un original: lee en sRGB lineal (`engine.load_linear`, RAW incluidos), escribe un TIFF de 16 bits nuevo
en la carpeta de resultados de la propiedad y lo añade como ficha derivada (`edit` = «photo»: corrección
fotográfica) con sus orígenes, los ajustes y el informe del proceso, para poder rehacerlo o explicarlo.
"""
from __future__ import annotations

import os

import cv2
import numpy as np

import perspective as PV
import realestate.model as RM
import realestate.store as RS
import scene_light as SL
import stack as ST

PREVIEW_PX = 1400


# ------------------------------------------------------------------ leer
def load_linear(path: str, max_px: int = 0) -> np.ndarray:
    """La foto en sRGB lineal float32. `max_px` > 0: reducida (vista previa; los RAW se revelan a media)."""
    import engine as E
    lin = _jpeg_linear(path, max_px)
    if lin is None:
        lin = E.load_linear(path, half=bool(max_px and max_px <= 3000))
    if max_px:
        h, w = lin.shape[:2]
        s = max_px / max(h, w)
        if s < 1:
            lin = cv2.resize(lin, (max(1, int(w * s)), max(1, int(h * s))), interpolation=cv2.INTER_AREA)
    return lin.astype(np.float32)


_SMALL_EXT = (".jpg", ".jpeg")
_LIN8 = None


def _lin8() -> np.ndarray:
    """Los 256 valores de 8 bits ya en lineal (la misma fórmula de `engine._to_linear`, en float32)."""
    global _LIN8
    if _LIN8 is None:
        import engine as E
        _LIN8 = E._to_linear(np.arange(256, dtype=np.float32) / 255.0)
    return _LIN8


def _jpeg_linear(path: str, max_px: int = 0) -> np.ndarray | None:
    """Un JPEG en lineal con una tabla de 256 valores (el mismo número que `engine.load_linear`, sin la cuenta por
    píxel). Con `max_px` se decodifica ya a menos tamaño (`draft`, de 1/2 a 1/8, nunca por debajo de `max_px`): antes
    se pasaba a lineal la foto entera para reducirla luego. None si no es un JPEG o no se puede: entonces, como
    siempre."""
    if os.path.splitext(path)[1].lower() not in _SMALL_EXT:
        return None
    try:
        from PIL import Image, ImageOps
        with Image.open(path) as im:
            if max_px:
                im.draft("RGB", (max_px, max_px))
            im = ImageOps.exif_transpose(im).convert("RGB")
            return _lin8()[np.asarray(im, dtype=np.uint8)]
    except Exception:
        return None


def to_display(lin: np.ndarray) -> np.ndarray:
    """Lineal → RGB uint8 sRGB para enseñar."""
    x = np.clip(lin, 0, 1)
    s = np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1 / 2.4) - 0.055)
    return (s * 255 + 0.5).astype(np.uint8)


def thumb_jpeg(path: str, size: int = 240) -> bytes:
    """Miniatura rápida en JPEG (el JPEG incrustado de los RAW; los TIFF de 16 bits, con OpenCV)."""
    if os.path.splitext(path)[1].lower() in (".tif", ".tiff"):
        a = cv2.imread(path, cv2.IMREAD_UNCHANGED | cv2.IMREAD_ANYDEPTH | cv2.IMREAD_ANYCOLOR)
        if a is None:
            return b""
        if a.dtype == np.uint16:
            a = (a / 257).astype(np.uint8)
        h, w = a.shape[:2]
        s = size / max(h, w)
        if s < 1:
            a = cv2.resize(a, (max(1, int(w * s)), max(1, int(h * s))), interpolation=cv2.INTER_AREA)
        ok, buf = cv2.imencode(".jpg", a, [cv2.IMWRITE_JPEG_QUALITY, 85])
        return buf.tobytes() if ok else b""
    from studio import quick_thumb
    return quick_thumb(path, size)


# ------------------------------------------------------------------ HDR
def find_brackets(doc: dict, iids: list[str] | None = None) -> list[list[str]]:
    """Series de horquillado entre las fotos originales (o las elegidas): listas de ids, de la más oscura a la
    más clara. Las que ya se fusionaron también salen (se pueden rehacer con otros ajustes)."""
    pool = [x for x in RM.items(doc, "photo") if x["edit"] == "original"
            and (iids is None or x["id"] in iids)]
    shots, by_path = [], {}
    for x in pool:
        p = RM.item_path(doc, x)
        if not os.path.isfile(p):
            continue
        s = ST.shot(p)
        shots.append(s)
        by_path[p] = x["id"]
    return [[by_path[s["path"]] for s in g] for g in ST.group_brackets(shots)]


def bracket_evs(doc: dict, iids: list[str]) -> list[float] | None:
    evs = [ST.shot(RM.item_path(doc, RM.item(doc, i)))["ev"] for i in iids]
    return evs if all(e is not None for e in evs) else None


def hdr_preview(doc: dict, iids: list[str], p: dict | None = None, max_px: int = PREVIEW_PX):
    """(RGB uint8, informe) a tamaño de vista previa."""
    paths = [RM.item_path(doc, RM.item(doc, i)) for i in iids]
    frames = [lambda q=q: load_linear(q, max_px) for q in paths]
    out, rep = ST.hdr(frames, bracket_evs(doc, iids), p)
    return to_display(out), rep


def run_hdr(cfg: str, doc: dict, iids: list[str], p: dict | None = None, name: str = "", progress=None) -> dict:
    """Fusiona la serie a resolución completa y la añade a la propiedad. Devuelve la ficha nueva."""
    if len(iids) < 2:
        raise ValueError("Elige al menos dos tomas de la misma serie.")
    src = [RM.item(doc, i) for i in iids]
    if any(x is None for x in src):
        raise KeyError("foto desconocida")
    paths = [RM.item_path(doc, x) for x in src]
    q = ST.hdr_params(p)
    out, rep = ST.hdr([lambda q_=pp: load_linear(q_) for pp in paths], bracket_evs(doc, iids), q, progress)
    base = (name or src[len(src) // 2]["name"]) + " HDR"
    path = RS.unique_path(RS.results_dir(cfg, doc["id"]), base, ".tif")
    ST.save_tiff16(out, path)
    rep = {k: (list(v) if isinstance(v, tuple) else v) for k, v in rep.items()}
    return RM.add_derived(doc, path, iids, "photo", {"op": "hdr", "params": q, "report": rep}, name=base)


# ------------------------------------------------------------------ perspectiva
def focal35(doc: dict, iid: str) -> float:
    """La focal equivalente de la toma original (para el modelo de cámara de la corrección)."""
    for o in RM.originals(doc, iid):
        f = PV.exif_focal35(RM.item_path(doc, o))
        if f:
            return f
    return 0.0


def perspective_auto(doc: dict, iid: str, mode: str = "vertical", guides=None, max_px: int = PREVIEW_PX) -> dict:
    lin = load_linear(RM.item_path(doc, RM.item(doc, iid)), max_px)
    return PV.auto(lin, mode, focal35(doc, iid), guides)


def perspective_preview(lin: np.ndarray, p: dict) -> tuple[np.ndarray, dict]:
    """(RGB uint8 corregido, informe de proporciones) de una vista previa ya cargada."""
    h, w = lin.shape[:2]
    return to_display(PV.apply(lin, p)), PV.proportion_report(w, h, p)


def run_perspective(cfg: str, doc: dict, iid: str, p: dict, name: str = "") -> dict:
    """Aplica la corrección a resolución completa y la añade como resultado de la foto."""
    x = RM.item(doc, iid)
    if x is None:
        raise KeyError(iid)
    q = PV.params(p)
    if not q["focal35"]:
        q["focal35"] = focal35(doc, iid) or 0.0
    lin = load_linear(RM.item_path(doc, x))
    out = PV.apply(lin, q)
    h, w = lin.shape[:2]
    rep = PV.proportion_report(w, h, q)
    base = (name or x["name"]) + " perspectiva"
    path = RS.unique_path(RS.results_dir(cfg, doc["id"]), base, ".tif")
    ST.save_tiff16(out, path)
    return RM.add_derived(doc, path, [iid], "photo",
                          {"op": "perspective", "params": q,
                           "report": {"stretch": rep["stretch"], "area": list(rep["area"]),
                                      "warning": rep["warning"]}}, name=base)


# ------------------------------------------------------------------ ventanas y luz (fase 3)
def dark_candidates(doc: dict, iid: str) -> list[str]:
    """Tomas más oscuras de la misma escena, de la más oscura a la más clara: los orígenes de un HDR o el resto de
    su serie de horquillado. Sin serie, ninguna (no se mezclan escenas distintas)."""
    x = RM.item(doc, iid)
    if x is None:
        return []
    if x["derived_from"]:
        src = [s for s in x["derived_from"] if RM.item(doc, s) is not None]
        if x["process"].get("op") == "hdr":
            return _darkest_first(doc, src)
        return dark_candidates(doc, src[0]) if len(src) == 1 else []
    for g in find_brackets(doc):
        if iid in g:
            return [i for i in g[:g.index(iid)]]
    return []


def _darkest_first(doc: dict, ids: list[str]) -> list[str]:
    """Por la exposición de los EXIF; sin ellos, por el brillo medido en pequeño."""
    evs = bracket_evs(doc, ids)
    if evs is not None:
        return [i for _, i in sorted(zip(evs, ids))]
    lum = {i: float(np.median(SL.luma(load_linear(RM.item_path(doc, RM.item(doc, i)), 200)))) for i in ids}
    return sorted(ids, key=lum.get)


def light_params(p: dict | None = None) -> dict:
    q = SL.params(p)
    q["dark"] = (p or {}).get("dark") or ""
    q["sky_path"] = (p or {}).get("sky_path") or ""
    return q


def _light_inputs(doc: dict, q: dict, max_px: int, shape) -> tuple:
    dark = None
    if q["windows"] and q["dark"] and RM.item(doc, q["dark"]) is not None:
        dark = load_linear(RM.item_path(doc, RM.item(doc, q["dark"])), max_px)
        if dark.shape[:2] != shape[:2]:
            dark = cv2.resize(dark, (shape[1], shape[0]), interpolation=cv2.INTER_AREA)
    sky = None
    if q["sky"] == "image" and q["sky_path"] and os.path.isfile(q["sky_path"]):
        sky = load_linear(q["sky_path"], 3000)
    return dark, sky


def lighting_preview(doc: dict, lin: np.ndarray, p: dict | None = None) -> tuple[np.ndarray, dict]:
    """(RGB uint8, informe) de una vista previa ya cargada de la foto."""
    q = light_params(p)
    dark, sky = _light_inputs(doc, q, max(lin.shape[:2]), lin.shape)
    out, rep = SL.interior(lin, q, dark, sky)
    return to_display(out), rep


def lighting_edit(q: dict, rep: dict | None = None) -> str:
    """Traer la vista de la toma oscura es luz real de la escena (corrección); cambiar el cielo es componer.
    Con el informe, solo si de verdad se ha cambiado algo de cielo."""
    if not q["sky"] or q.get("sky_amount", 100) <= 0:
        return "photo"
    if rep is not None and not (rep.get("sky") or {}).get("sky"):
        return "photo"
    return "composite"


def run_lighting(cfg: str, doc: dict, iid: str, p: dict | None = None, name: str = "") -> dict:
    """Ventanas, paredes y cielo a resolución completa; resultado nuevo de la foto (la de partida no cambia)."""
    x = RM.item(doc, iid)
    if x is None:
        raise KeyError(iid)
    q = light_params(p)
    lin = load_linear(RM.item_path(doc, x))
    dark, sky = _light_inputs(doc, q, 0, lin.shape)
    if q["sky"] == "image" and sky is None:
        raise FileNotFoundError("No se encuentra la imagen del cielo.")
    out, rep = SL.interior(lin, q, dark, sky)
    base = (name or x["name"]) + " luz"
    path = RS.unique_path(RS.results_dir(cfg, doc["id"]), base, ".tif")
    ST.save_tiff16(out, path)
    sources = [iid] + ([q["dark"]] if dark is not None else [])
    return RM.add_derived(doc, path, sources, lighting_edit(q, rep), {"op": "lighting", "params": q, "report": rep},
                          name=base)


# ------------------------------------------------------------------ sesiones de Events
def link_session(doc: dict, folder: str, add_photos: bool = True) -> tuple[dict, list[dict]]:
    """Enlaza la carpeta de una sesión de Events y, si se pide, añade sus fotos (por referencia)."""
    from workspaces import photo_sessions as PS
    s = PS.link(doc["sessions"], folder)
    added = []
    if add_photos:
        import engine as E
        paths = [ph.path for ph in E.list_photos(folder)]
        added, _ = RM.add_files(doc, paths, module="events")
    RM.log(doc, f"Sesión enlazada: {os.path.basename(folder.rstrip(os.sep))}")
    return s, added


def jpeg_bytes(rgb8: np.ndarray, quality: int = 88) -> bytes:
    ok, buf = cv2.imencode(".jpg", cv2.cvtColor(rgb8, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, quality])
    return buf.tobytes() if ok else b""

