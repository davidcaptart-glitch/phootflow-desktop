"""Motor de PhootFlow: análisis, descarte, sugerencia de formato, revelado y exportación."""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import json
import math
import errno
import os
import queue
import re
import shutil
import stat
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
import zipfile
import zlib
from dataclasses import dataclass, field

import cv2
import numpy as np
from PIL import Image, ImageCms, ImageOps, TiffImagePlugin

import dcp
import gpu
import luts
import smartcrop as SC
import styles
from textos import claro, coma

try:
    import rawpy
except Exception:  # pragma: no cover - se informa en la interfaz
    rawpy = None
try:
    import exifread
except Exception:  # pragma: no cover
    exifread = None
try:  # HEIF/HEIC/HIF (iPhone, y Sony, Canon y Fuji en modo HEIF); sin la librería, esas fotos no se listan
    import pillow_heif
    pillow_heif.register_heif_opener()
    HEIF = True
except Exception:  # pragma: no cover - p. ej. si Smart App Control bloquea su DLL
    HEIF = False

# RAW que lee LibRaw: Sony, Canon, Nikon, Fujifilm, Olympus/OM, Panasonic/Leica, Pentax, Samsung, Sigma,
# Hasselblad, Phase One, Leaf, Mamiya, Minolta, Kodak, Epson, GoPro y DNG (también de móviles)
RAW_EXT = {".arw", ".srf", ".sr2", ".cr2", ".cr3", ".crw", ".nef", ".nrw", ".raf", ".dng", ".orf", ".rw2", ".raw",
           ".rwl", ".srw", ".pef", ".x3f", ".3fr", ".fff", ".iiq", ".mos", ".mef", ".mrw", ".kdc", ".dcr", ".erf",
           ".gpr"}
IMG_EXT = {".jpg", ".jpeg", ".jpe", ".jfif", ".png", ".tif", ".tiff", ".webp", ".bmp", ".avif"} | \
    ({".heic", ".heif", ".hif"} if HEIF else set())
PREVIEW_ONLY: set = set()  # RAW que LibRaw no sabe revelar: se trabaja con el JPEG grande que lleva dentro
PREVIEW_WARN = ("RAW no compatible (p. ej. NEF «High Efficiency»): se edita su vista previa JPEG. Instala el "
                "Adobe DNG Converter (gratis) y se revelará a calidad completa")
DNG_URL = "https://helpx.adobe.com/camera-raw/using/adobe-dng-converter.html"
_DNG_OF: dict = {}       # RAW que LibRaw no revela -> su DNG convertido (caché en <carpeta>/.phootflow/dng)
_DNG_LOCKS: dict = {}
_DNG_GUARD = threading.Lock()
_DNG_EXE: list = []      # ruta del conversor, buscada una vez


def dng_converter() -> str:
    """Ruta del Adobe DNG Converter (gratuito; lee los NEF «High Efficiency», CR3 nuevos…) o "" si no está."""
    if not (_DNG_EXE and _DNG_EXE[0]):  # si no estaba, se vuelve a mirar (por si se instala con la app abierta)
        _DNG_EXE.clear()
        cands = [os.environ.get("PHOOTFLOW_DNG_CONVERTER", "")]
        for base in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", ""),
                     os.environ.get("LOCALAPPDATA", "")):
            if base:
                cands.append(os.path.join(base, "Adobe", "Adobe DNG Converter", "Adobe DNG Converter.exe"))
        _DNG_EXE.append(next((c for c in cands if c and os.path.isfile(c)), ""))
    return _DNG_EXE[0]


def _run_converter(exe: str, src: str, out_dir: str, out_name: str) -> None:
    """DNG 1.4 sin pérdida (sin JPEG XL, que LibRaw no siempre lee) y con vista previa media."""
    subprocess.run([exe, "-c", "-dng1.4", "-p1", "-d", out_dir, "-o", out_name, src], timeout=600,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def converted_dng(path: str) -> str:
    """DNG del RAW `path` hecho con el Adobe DNG Converter (caché; el original no se toca). "" si no se puede."""
    exe = dng_converter()
    if not exe:
        return ""
    with _DNG_GUARD:
        lock = _DNG_LOCKS.setdefault(os.path.normcase(path), threading.Lock())
    with lock:  # análisis y exportación en paralelo: se convierte una sola vez
        stem = os.path.splitext(os.path.basename(path))[0]
        name = f"{stem}_{hashlib.sha1(os.path.normcase(path).encode()).hexdigest()[:6]}.dng"
        dirs = [os.path.join(os.path.dirname(path), ".phootflow", "dng"),
                os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "PhootFlow", "dng")]
        for d in dirs:
            out = os.path.join(d, name)
            if os.path.isfile(out) and os.path.getsize(out) > 0 and os.path.getmtime(out) >= os.path.getmtime(path):
                return out
        for d in dirs:
            try:
                os.makedirs(d, exist_ok=True)
                out = os.path.join(d, name)
                _run_converter(exe, path, d, name)
                if os.path.isfile(out) and os.path.getsize(out) > 0:
                    return out
            except Exception:
                continue
    return ""


def file_filter(raw: bool = True, label: str = "Fotos") -> str:
    """Filtro de QFileDialog con todos los formatos que se abren (RAW de todas las marcas, JPEG, HEIF…)."""
    exts = sorted(IMG_EXT | (RAW_EXT if raw else set()))
    return f"{label} ({' '.join('*' + e for e in exts)})"

# nombre -> (ancho, alto)
RATIOS = {
    "4:5": (4, 5), "5:4": (5, 4),
    "2:3": (2, 3), "3:2": (3, 2),
    "3:4": (3, 4), "4:3": (4, 3),
    "5:7": (5, 7), "7:5": (7, 5),
    "9:16": (9, 16), "16:9": (16, 9),
    "1:1": (1, 1),
}
SIZES = {"max": None, "2048": 2048, "1080": 1080}  # 2048 = lado largo, 1080 = ancho
NR_LEVELS = {"Suave": 0.6, "Normal": 1.0, "Fuerte": 1.5}
SENS = {"Baja": 0.30, "Normal": 0.45, "Alta": 0.60}
SHARP_ABS_MIN = 0.008  # por debajo de esto no hay nada nítido en la imagen
EV_MAX = 5.0            # tope de subida de exposición
EV_HOPELESS = 7.5       # a partir de aquí la foto se considera irrecuperable
FACE_TARGET = 0.21      # luminancia lineal a la que se lleva la piel de las caras (antes 0,32: caras planas)
EYES_CLOSED = 0.35      # por debajo, ojos cerrados (escala 0..1 de Photo.eyes_open)

# Salidas propias (DSC0001_4x5_max.jpg, DSC0001_original_1080.jpg…) y copias editadas: no se reeditan
OWN_OUTPUT = re.compile(r"((_bn)?_(original|\d+x\d+)_(max|2048|1080)|_editada|_edited)$", re.I)
SOFTWARE = "PhootFlow"


def asset(name: str) -> str:
    """Ruta a un recurso de assets/, tanto en desarrollo como dentro del .exe de PyInstaller."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "assets", name)


_SRGB_ICC = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
_TLS = threading.local()  # los detectores de OpenCV no son seguros entre hilos: uno por hilo
_KEEP: list = []  # y no deben destruirse al terminar el hilo (OpenCV 4.x en Windows se cae): se guardan aquí


@dataclass
class Settings:
    nr: str = "Normal"
    straighten: bool = True
    ev_comp: float = 0.0
    cull_focus: bool = True
    cull_exposure: bool = True
    cull_dupes: bool = True
    sensitivity: str = "Normal"
    ratios: list = field(default_factory=lambda: ["4:5"])
    export_original_ratio: bool = True
    sizes: list = field(default_factory=lambda: ["max", "1080"])
    quality: int = 95
    move_discards: bool = True
    archive_originals: bool = True
    delete_discards: bool = False  # borrar para siempre las descartadas (no van al ZIP)
    trash_originals: bool = False  # tras comprobar el ZIP, los RAW conservados van a la Papelera
    keep_exif: bool = True
    write_xmp: bool = False
    workers: int = 2
    style: dict = field(default_factory=dict)  # parámetros del estilo (styles.PRESETS o aprendido)
    style_name: str = ""
    style_sig: str = ""     # el estilo elegido, sin lo calculado para la sesión: con él se sabe si lo exportado sigue valiendo (export_state)
    bw: bool = False        # además, versión en blanco y negro (carpeta ByN)
    bw_style: str = "Editorial"  # estilo de B/N de la sesión (BW_STYLES); cada foto puede tener el suyo
    look: str = "Natural"       # look de color de la sesión (COLOR_LOOKS); cada foto puede tener el suyo
    cache_dir: str = ""     # vistas previas en disco (no en memoria): imprescindible con miles de fotos
    resume: bool = True     # al exportar, saltar las fotos que ya se terminaron en una pasada anterior
    uniform: bool = True    # una sola curva y color para toda la sesión + exposición igualada
    camera_look: bool = True  # partir del aspecto del JPEG que lleva el RAW (contraste y color de la cámara)
    cull_eyes: bool = False   # descartar (no solo avisar) fotos con ojos cerrados claros
    camera_profile: str = dcp.AUTO  # perfil DCP de los RAW (AUTO = el estilo de la cámara; NONE = LibRaw)
    bokeh: str = ""         # desenfocar fondo en las fotos con sujeto claro (bokeh.LEVELS; "" = no)
    portrait: bool = False  # «Retocar retratos»: piel, volumen, ojeras, dientes y ojos en las de caras grandes
    undereye: str = "Normal"  # ojeras de ese retoque (UNDEREYE_LEVELS)
    smart_crop: bool = True     # la entrega con el recorte inteligente (False: con la proporción de la cámara)
    camera_match: bool = False   # «Como la cámara» (camera_look): luz, contraste y color del JPG de la cámara. Las sesiones nuevas de EVENTS lo llevan
    feature_sharp: bool = False  # nitidez de ojos, cejas, labios y pelo, con la piel protegida (people_look). Igual
    auto_enhance: bool = False  # «Mejorar con IA» en las que lo sugieren, sin esperar a la revisión


@dataclass
class Photo:
    path: str
    extras: list = field(default_factory=list)  # JPG que acompaña al RAW
    name: str = ""
    iso: int = 0
    when: dt.datetime | None = None
    ev: float = 0.0
    ev_raw: float = 0.0
    clipped: float = 0.0
    angle: float = 0.0
    sharp: float = 0.0
    dhash: int = 0
    faces: int = 0
    crops: dict = field(default_factory=dict)  # ratio -> (x0, y0, x1, y1) normalizado sobre el área útil
    scores: dict = field(default_factory=dict)
    best: str = "Original"
    crop_why: str = ""          # qué encuadra el recorte sugerido («pelota y 2 jugadores», «la pareja»…)
    aspect: float = 0.0         # ancho/alto del área útil analizada (0 = análisis antiguo, sin recorte inteligente)
    crop_rules: list = field(default_factory=list)  # reglas de composición del sugerido: [[regla, por qué], …]
    crop_scene: str = ""        # tipo de sesión con el que se planificó el recorte
    horizon: float = -1.0       # altura del horizonte en el área útil (0..1; -1 = no hay uno claro)
    face_boxes: list = field(default_factory=list)  # caras normalizadas (x0, y0, x1, y1, giro) sobre el área útil
    objects: list = field(default_factory=list)     # [clase, confianza, x0, y0, x1, y1] de smartcrop.Detector
    sal: str = ""               # mapa de saliencia (smartcrop.encode_map)
    keep: bool = True
    reason: str = ""
    reviewed: bool = False  # decidida a mano en la revisión (se guarda en revision.json)
    fav: bool = False       # favorita (★, tecla F): en revision.json y en el XMP con 5 estrellas
    thumb: bytes = b""
    preview: bytes = b""        # vista previa grande (sin recortar, ya girada) si no hay caché en disco
    preview_path: str = ""      # … o su ruta en la caché
    preview_ev: float = 0.0     # exposición con la que se generó la vista previa
    preview_angle: float = 0.0
    feats: dict = field(default_factory=dict)  # rasgos para detectar el tipo de sesión
    warn: str = ""              # avisos que no descartan (p. ej. ojos quizá cerrados)
    ev_auto: float = 0.0        # exposición automática de la foto sola (antes de igualar la sesión)
    face_lin: float = 0.0       # luminancia lineal de la piel a 0 EV (0 = sin caras)
    lum_med: float = 0.0        # mediana de luminancia lineal a 0 EV
    face_sharp: float = 0.0     # nitidez de la cara principal
    eyes_open: float = 1.0      # 0 = ojos cerrados … 1 = abiertos (la peor de las caras grandes)
    noise_y: float = 0.0        # ruido medido (luminancia / color) en la imagen de análisis
    noise_c: float = 0.0
    tone_q: list = field(default_factory=list)  # 64 cuantiles de L (Lab) del revelado de análisis
    cam_q: list = field(default_factory=list)   # … y del JPEG de la cámara llevado al mismo brillo
    chroma: float = 0.0         # croma mediana del revelado de análisis
    cam_chroma: float = 0.0     # … y del JPEG de la cámara
    ab: list = field(default_factory=list)      # mediana a, b del revelado de análisis
    scene_ai: dict = field(default_factory=dict)  # probabilidad de cada tipo de evento (IA)
    lut_strength: float | None = None  # intensidad del LUT en esta foto (None = la de la sesión)
    bw_style: str = ""          # estilo de B/N de esta foto ("" = el de la sesión; BW_NONE = sin B/N)
    look: str = ""              # look de color de esta foto ("" = el de la sesión)
    fix: list = field(default_factory=list)      # reparaciones con IA sugeridas (FIX_*), de `suggest_fixes`
    enhance: dict = field(default_factory=dict)  # «Mejorar con IA» elegido en la revisión ({} = no)
    bokeh: str = ""             # desenfocar fondo: "" = la regla de la sesión, BOKEH_NONE = no, o un nivel
    speed: dict = field(default_factory=dict)    # efecto velocidad (revisión): {amount, angle (None = auto), trail}
    hand: dict = field(default_factory=dict)     # lo que manda sobre lo automático al reabrir: {ev, angle: valor; best, enhance: True}
    kept: dict = field(default_factory=dict)     # claves de su fila de revision.json que esta versión no conoce: se conservan
    retouch: str = ""           # retoque de retrato: "" = la regla de la sesión, RETOUCH_NONE = no, RETOUCH_ON = sí
    meta: dict = field(default_factory=dict)  # EXIF útil para copiar a los JPG
    people: dict = field(default_factory=dict)  # caras para reconocer personas (people.describe; {} = sin mirar)
    error: str = ""
    live: dict = field(default_factory=dict)  # del directo (`live.closing`, en revision.json): {out: por qué no se entrega,
    #                             keep: se entrega aunque se propusiera descartarla, ev/look/crop: «como se vio en directo»}
    live_style: dict = field(default_factory=dict)  # el estilo de `live["look"]`: manda sobre el de la sesión
    same_name: bool = False     # otra foto de la sesión se llama igual (DSC0001.ARW y .NEF): `name` lleva la extensión


# ---------------------------------------------------------------- utilidades

def is_apart(ph: Photo) -> bool:
    """Una descartada que ya está en «Descartadas» (con su ruta de allí: así se abre al volver a la sesión)."""
    return os.path.basename(os.path.dirname(ph.path)).lower() == "descartadas"


def _apart_files(folder: str, work_dir: str, here: set) -> list[str]:
    """Los originales de «Descartadas» que esta sesión ya analizó y que no están también en la carpeta. Lo demás que haya allí no se toca."""
    d = os.path.join(folder, "Descartadas")
    names = sorted(_names_in(d))
    if not names:
        return []
    try:
        with open(os.path.join(work_dir, "analisis.json"), encoding="utf-8") as f:
            known = {os.path.splitext(k)[0].lower() for k in json.load(f)}
    except (OSError, ValueError):
        return []
    here = {n.lower() for n in here}
    return [os.path.join(d, n) for n in names if os.path.splitext(n)[0].lower() in known and n.lower() not in here
            and os.path.splitext(n)[1].lower() in RAW_EXT | IMG_EXT]


def list_photos(folder: str, apart: str = "") -> list[Photo]:
    """Fotos de la carpeta (sin subcarpetas). Si hay RAW+JPG con el mismo nombre, manda el RAW.
    `apart` = carpeta de trabajo de la sesión: también las descartadas que ya se apartaron (`is_apart`), para poder recuperarlas.

    Con dos cámaras puede haber dos fotos con el mismo nombre (DSC0001.ARW y DSC0001.NEF): son dos, y cada una se llama
    entonces con su extensión (`DSC0001_ARW`, `DSC0001_NEF`; `_name_photos`), que es el nombre de sus archivos de salida."""
    by_stem: dict[str, dict] = {}
    with os.scandir(folder) as it:   # sin un stat por archivo (con 10.000 fotos, 1 s con la ventana parada)
        entries = sorted(((e.name, e) for e in it), key=lambda x: x[0])
    for fn, e in entries:
        p = os.path.join(folder, fn)
        stem, ext = os.path.splitext(fn)
        ext = ext.lower()
        if ext not in RAW_EXT | IMG_EXT or not _is_file(e):
            continue
        if ext not in RAW_EXT and OWN_OUTPUT.search(stem):
            continue
        by_stem.setdefault(stem.lower(), []).append(p)
    for p in _apart_files(folder, apart, {fn for fn, _e in entries}) if apart else ():
        by_stem.setdefault(os.path.splitext(os.path.basename(p))[0].lower(), []).append(p)
    groups = [_same_name_photos(files) for files in by_stem.values()]
    _name_photos(groups, folder, set(by_stem))
    return [ph for g in groups for ph in g]


def _is_file(entry) -> bool:
    try:
        return entry.is_file()
    except OSError:
        return False


def _names_here(folder: str) -> set[str]:
    try:
        with os.scandir(folder) as it:
            return {os.path.normcase(e.name) for e in it}
    except OSError:
        return set()


def shot_key(path: str) -> tuple | None:
    """(cámara, hora de la toma al segundo) de los EXIF, o None si no se sabe. Sirve para saber si dos archivos con el
    mismo nombre son la misma foto."""
    ph = Photo(path=path)
    read_meta(ph)
    model = str(ph.meta.get("model") or "").strip().lower()
    return (model, ph.when.replace(microsecond=0)) if model and ph.when else None


def _same_name_photos(files: list[str]) -> list[Photo]:
    """Las fotos que hay en unos archivos con el mismo nombre y distinta extensión (en orden alfabético)."""
    raws = [p for p in files if is_raw(p)]
    imgs = [p for p in files if not is_raw(p)]
    if not raws:
        return [Photo(path=p) for p in imgs]
    if len(raws) == 1:  # lo normal, sin abrir nada: el RAW y su JPG
        return [Photo(path=raws[0], extras=imgs)]
    shots: list = []    # [clave, Photo]; un NEF y el DNG hecho con él son la misma toma
    for p in raws:
        k = shot_key(p)
        same = next((ph for key, ph in shots if k is not None and key == k), None)
        if same is not None:
            same.extras.append(p)
        else:
            shots.append((k, Photo(path=p)))
    if len(shots) == 1:
        shots[0][1].extras += imgs
        return [shots[0][1]]
    alone = []
    for p in imgs:
        k = shot_key(p)
        own = [ph for key, ph in shots if k is not None and key == k]
        if own:
            own[0].extras.append(p)
        else:                       # no se sabe de cuál es: foto aparte, no se inventa
            alone.append(Photo(path=p))
    return [ph for _, ph in shots] + alone


def _name_photos(groups: list, folder: str, stems: set) -> None:
    """Pone `name` a cada foto: el del archivo o, si otra foto se llama igual, con la extensión detrás. Lo que ya está
    en «Descartadas» cuenta: que se aparte una no cambia el nombre de la otra. No depende del orden de llegada."""
    gone: dict[str, list] = {}      # nombre -> archivos de «Descartadas»
    d = os.path.join(folder, "Descartadas")
    for fn in sorted(_names_in(d)):
        stem, ext = os.path.splitext(fn)
        if ext.lower() in RAW_EXT | IMG_EXT:
            gone.setdefault(stem.lower(), []).append(os.path.join(d, fn))
    shared = []
    for g in groups:
        for ph in g:
            ph.name = os.path.splitext(os.path.basename(ph.path))[0]
        if len(g) > 1 or _has_discarded_twin(g[0], gone.get(g[0].name.lower(), ())):
            shared += g
    taken = stems | set(gone)
    for ph in sorted(shared, key=lambda p: os.path.basename(p.path).lower()):
        base = n = f"{ph.name}_{os.path.splitext(ph.path)[1][1:].upper()}"
        i = 2
        while n.lower() in taken:   # ya hay una foto que se llama DSC0001_ARW
            n, i = f"{base}-{i}", i + 1
        taken.add(n.lower())
        ph.name, ph.same_name = n, True


def _has_discarded_twin(ph: Photo, files) -> bool:
    """¿Hay en «Descartadas» OTRA foto con el mismo nombre? (No su propio JPG ni el mismo archivo.)"""
    mine = {os.path.basename(p).lower() for p in [ph.path] + ph.extras}
    raws = [p for p in files if is_raw(p) and os.path.basename(p).lower() not in mine]
    if not is_raw(ph.path) or not raws:
        return False
    k = shot_key(ph.path)
    return k is None or any(shot_key(p) != k for p in raws)


def _sticky_name(ph: Photo, cached: str, taken: set) -> None:
    """Una foto que ya salió con la extensión en el nombre lo conserva aunque la otra ya no esté en la carpeta."""
    stem, ext = os.path.splitext(os.path.basename(ph.path))
    if ph.same_name or not re.fullmatch(re.escape(f"{stem}_{ext[1:]}") + r"(-\d+)?", cached or "", re.I):
        return
    if cached.lower() not in taken:
        taken.add(cached.lower())
        ph.name, ph.same_name = cached, True


def _plain_names(photos: list[Photo]) -> set[str]:
    """Nombres (sin extensión) que comparten varias fotos y que ya no usa ninguna."""
    used = {ph.name.lower() for ph in photos}
    return {os.path.splitext(os.path.basename(ph.path))[0].lower() for ph in photos if ph.same_name} - used


def stale_outputs(photos: list[Photo], out_dir: str) -> list[str]:
    """JPG de antes con un nombre que ahora comparten dos fotos (Entrega/Color/DSC0001.jpg cuando ya están
    DSC0001_ARW.jpg y DSC0001_NEF.jpg). No se borran, pero no son de la entrega nueva: se dicen y no se suben."""
    plain = _plain_names(photos)
    if not plain:
        return []
    out = []
    for sub in OUTPUT_DIRS + ("Personas",):
        for r, _, fs in os.walk(os.path.join(out_dir, sub)):
            for f in sorted(fs):
                stem = os.path.splitext(f)[0]
                if stem.lower() in plain or OWN_OUTPUT.sub("", stem).lower() in plain:
                    out.append(os.path.join(r, f))
    return out


def same_name_text(photos: list[Photo], st: "Settings | None" = None, out_dir: str = "") -> str:
    """Qué contar de las fotos con el nombre repetido ("" si no hay)."""
    n = sum(ph.same_name for ph in photos)
    if not n:
        return ""
    t = f" {n} fotos tienen el nombre repetido (dos cámaras): salen con la extensión en el nombre."
    if st is not None and st.write_xmp and any(ph.same_name and is_raw(ph.path) for ph in photos):
        t += " Lightroom puede no leer el XMP de estas fotos."
    old = stale_outputs(photos, out_dir) if out_dir else []
    if old:
        t += (" De una exportación anterior quedan, sin borrar y fuera de la entrega nueva: "
              + ", ".join(os.path.relpath(p, out_dir) for p in old[:5])
              + (f" y {len(old) - 5} más." if len(old) > 5 else "."))
    return t


def read_meta(ph: Photo) -> None:
    if exifread is None:
        return
    try:
        with open(ph.path, "rb") as f:
            t = exifread.process_file(f, details=False)
        for key, tag in [("make", "Image Make"), ("model", "Image Model"), ("lens", "EXIF LensModel"),
                         ("exposure", "EXIF ExposureTime"), ("fnumber", "EXIF FNumber"),
                         ("focal", "EXIF FocalLength"), ("date", "EXIF DateTimeOriginal"),
                         ("artist", "Image Artist"), ("copyright", "Image Copyright")]:
            v = t.get(tag)
            if v is not None:
                ph.meta[key] = v.values if isinstance(v.values, list) and not isinstance(v.values, str) else str(v)
        iso = t.get("EXIF ISOSpeedRatings")
        if iso:
            ph.iso = int(str(iso).split(",")[0].strip("[] "))
            ph.meta["iso"] = ph.iso
        d = t.get("EXIF DateTimeOriginal") or t.get("Image DateTime")
        if d:
            sub = str(t.get("EXIF SubSecTimeOriginal") or "0")
            ph.when = dt.datetime.strptime(str(d), "%Y:%m:%d %H:%M:%S") + dt.timedelta(
                seconds=float("0." + "".join(c for c in sub if c.isdigit()) or 0))
    except Exception:
        pass
    if not ph.meta and not is_raw(ph.path):
        _meta_from_pillow(ph)


def _meta_from_pillow(ph: Photo) -> None:
    """EXIF de los formatos que exifread no lee (HEIC/HIF, WebP, AVIF, PNG) a través de Pillow."""
    try:
        with Image.open(ph.path) as im:
            ex = im.getexif()
        if not ex:
            return
        e = ex.get_ifd(0x8769)
        for key, v in [("make", ex.get(0x010F)), ("model", ex.get(0x0110)), ("lens", e.get(0xA434)),
                       ("exposure", e.get(0x829A)), ("fnumber", e.get(0x829D)), ("focal", e.get(0x920A)),
                       ("date", e.get(0x9003)), ("artist", ex.get(0x013B)), ("copyright", ex.get(0x8298))]:
            if v is None or v == "":
                continue
            if hasattr(v, "numerator"):
                v = [f"{v.numerator}/{v.denominator}"]
            ph.meta[key] = v.strip("\x00 ").strip() if isinstance(v, str) else v
        iso = e.get(0x8827)
        if iso:
            ph.iso = int(iso[0] if isinstance(iso, tuple) else iso)
            ph.meta["iso"] = ph.iso
        d = e.get(0x9003) or ex.get(0x0132)
        if d:
            ph.when = dt.datetime.strptime(str(d).strip("\x00 "), "%Y:%m:%d %H:%M:%S")
    except Exception:
        pass


def is_raw(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in RAW_EXT


def load_linear(path: str, half: bool, rebuild_highlights: bool = False, clip: bool = True, scene: bool = False) -> np.ndarray:
    """Imagen en sRGB lineal float32, ya orientada.

    `rebuild_highlights`: reconstruye los canales quemados (frentes y caras con flash directo) en vez de
    mezclarlos; es más lento, así que solo se usa en las fotos que tienen zonas quemadas.
    `clip=False` (solo Studio con espacio de trabajo amplio): un RAW con perfil DCP conserva lo que se sale de sRGB
    (`dcp.apply`); lo demás llega igual.
    `scene=True` (solo `camera_look`): la escena en ProPhoto, sin la tabla de color del perfil; quien llama sabe que lo hay.
    """
    if scene:
        return _develop_raw(path, half, rebuild_highlights, scene=True)
    if is_raw(path):
        if rawpy is None:
            raise RuntimeError("Falta la librería rawpy para leer RAW")
        if path in _DNG_OF:
            return _develop_raw(_DNG_OF[path], half, rebuild_highlights, src=path, clip=clip)
        if path in PREVIEW_ONLY and dng_converter():  # el conversor se instaló después: a calidad completa
            PREVIEW_ONLY.discard(path)
        if path not in PREVIEW_ONLY:
            try:
                return _develop_raw(path, half, rebuild_highlights, clip=clip)
            except (MemoryError, FileNotFoundError, PermissionError):
                raise
            except Exception as e:  # cámara o compresión que LibRaw aún no conoce (p. ej. NEF «HE»)
                dng = converted_dng(path)  # con el Adobe DNG Converter, a calidad completa
                if dng:
                    try:
                        x = _develop_raw(dng, half, rebuild_highlights, src=path, clip=clip)
                        _DNG_OF[path] = dng
                        return x
                    except Exception:
                        pass
                x = _raw_preview(path, half)
                if x is None:
                    hint = ("El Adobe DNG Converter tampoco ha podido convertirlo: ¿está dañado o es de una cámara "
                            "que tu versión del conversor aún no conoce?" if dng_converter() else
                            "Instala el Adobe DNG Converter (gratis) y PhootFlow lo convertirá solo.")
                    raise RuntimeError(f"Este RAW no se puede leer ({claro(e)}). {hint}") from e
                PREVIEW_ONLY.add(path)
                return x
        x = _raw_preview(path, half)
        if x is None:
            raise RuntimeError("Este RAW no se puede leer ni tiene vista previa JPEG")
        return x
    ext = os.path.splitext(path)[1].lower()
    if ext in (".tif", ".tiff", ".png"):  # 16 bits: sin pasar por 8 (Pillow los reduce)
        x = _read_16bit(path, half)
        if x is not None:
            return x
    im = ImageOps.exif_transpose(Image.open(path))
    if im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info):
        bg = Image.new("RGB", im.size, (255, 255, 255))  # lo transparente, en blanco (no en negro)
        rgba = im.convert("RGBA")
        bg.paste(rgba, mask=rgba.getchannel("A"))
        im = bg
    im = im.convert("RGB")
    if half and max(im.size) > 3200:
        im.thumbnail((3200, 3200), Image.LANCZOS)
    x = np.asarray(im, dtype=np.float32) / 255.0
    return _to_linear(x)


def _to_linear(x: np.ndarray) -> np.ndarray:
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4).astype(np.float32)


CAMERA_PROFILE = dcp.AUTO  # perfil DCP con que se revelan los RAW (AUTO = el estilo de la cámara; NONE = LibRaw)
_CAMS: dict = {}            # ruta -> (marca, modelo, estilo de la cámara)
_FUJI_FILM = {0x000: "provia", 0x100: "portrait", 0x110: "portrait", 0x120: "astia", 0x130: "portrait",
              0x200: "velvia", 0x300: "portrait", 0x400: "velvia", 0x500: "pronegstd", 0x501: "proneghi",
              0x600: "classicchrome", 0x700: "eterna", 0x800: "classicneg", 0x900: "bleachbypass",
              0xA00: "nostalgicneg", 0xB00: "realaace"}


def set_camera_profile(name: str) -> None:
    global CAMERA_PROFILE
    CAMERA_PROFILE = name or dcp.NONE


def _style_from_tags(t: dict) -> str:
    """Estilo elegido en la cámara: Sony Creative Style/Look, Nikon Picture Control, Fujifilm simulación."""
    v = t.get("MakerNote CreativeStyle")
    if v is not None:
        return str(v).strip("\x00 ")
    v = t.get("MakerNote PictureControl") or t.get("MakerNote PictureControlData")
    if v is not None:
        vals = v.values if isinstance(v.values, (list, tuple, bytes)) else []
        try:
            b = bytes(int(x) & 0xFF for x in vals)
            return b[4:24].split(b"\0")[0].decode("ascii", "ignore").strip()
        except Exception:
            return ""
    v = t.get("MakerNote Tag 0x1401")  # Fujifilm FilmMode
    if v is not None:
        try:
            return _FUJI_FILM.get(int(v.values[0]), "")
        except Exception:
            return ""
    return ""


def camera_of(path: str) -> tuple[str, str]:
    """(marca, modelo) del EXIF del archivo, con caché."""
    return _camera_info(path)[:2]


def camera_style(path: str) -> str:
    """El estilo de imagen con que se disparó («Standard», «VV2», «VIVID», «classicchrome»…) o ""."""
    return _camera_info(path)[2]


def _camera_info(path: str) -> tuple[str, str, str]:
    if path not in _CAMS:
        mk = mo = st = ""
        if exifread is not None:
            try:
                with open(path, "rb") as f:
                    t = exifread.process_file(f, details=True)
                mk, mo = str(t.get("Image Make") or "").strip(), str(t.get("Image Model") or "").strip()
                st = _style_from_tags(t)
            except Exception:
                pass
        _CAMS[path] = (mk, mo, st)
    return _CAMS[path]


def camera_profile_for(path: str, name: str | None = None) -> "dcp.Profile | None":
    """El DCP que se usará con este RAW (None: sin perfil instalado o elegido «Sin perfil»).
    Automático: el perfil «Camera …» del estilo con que se disparó (Estándar si no se reconoce)."""
    name = CAMERA_PROFILE if name is None else name
    if not name or name == dcp.NONE:
        return None
    mk, mo = camera_of(path)
    if not mo:
        return None
    if name == dcp.AUTO:
        return dcp.style_profile(mk, mo, camera_style(path))
    return dcp.find(mk, mo, name)


RAW_CLEAN_FROM = 4.0    # niveles de 8 bits: por debajo, la limpieza previa de LibRaw no se nota (docs/hoja_de_ruta/gpu.md)


def raw_noise(r) -> float:
    """El ruido que trae el RAW ya abierto, visto con su exposición (niveles de 8 bits). Se mide en el verde del sensor, así que da lo mismo
    quién lo revele: EVENTS, STUDIO, GRAPHICS o la carpeta en directo. No vale el ISO: una foto oscura a ISO 640 puede traer más
    ruido que una clara a 3200. Si no se puede medir, infinito (se limpia, como siempre)."""
    try:
        ys, xs = np.argwhere(r.raw_colors_visible[:2, :2] == 1)[0]
        lo = float(np.mean(r.black_level_per_channel))
        g = r.raw_image_visible[ys::2, xs::2]
        lin = lambda a: np.repeat((np.maximum(a.astype(np.float32) - lo, 0) / max(float(r.white_level) - lo, 1))[..., None], 3, -1)  # noqa: E731
        ev = estimate_ev(lin(g[::4, ::4]))[0]
        h, w = g.shape
        return noise_sigma(tone(lin(g[max(0, h // 2 - 384):h // 2 + 384, max(0, w // 2 - 384):w // 2 + 384]), ev)[..., 0]) * 255
    except Exception:  # noqa: BLE001 — un sensor raro
        return math.inf


def _develop_raw(path: str, half: bool, rebuild_highlights: bool, src: str = "", clip: bool = True,
                 scene: bool = False) -> np.ndarray:
    pr = None
    try:
        pr = camera_profile_for(src or path)  # del NEF original: el DNG no lleva sus MakerNotes
        if pr is None and src and src != path and CAMERA_PROFILE != dcp.NONE and not camera_of(src)[1]:
            pr = camera_profile_for(path)
    except Exception:
        pr = None
    with rawpy.imread(path) as r:
        hm = rawpy.HighlightMode.Reconstruct(4) if rebuild_highlights else rawpy.HighlightMode.Blend
        neutral = None
        if pr is not None:
            try:
                desc = bytes(r.color_desc)
                mul = np.asarray(r.camera_whitebalance, float)[:3]
                if not np.all(mul > 0):
                    mul = np.asarray(r.daylight_whitebalance, float)[:3]
                if desc[:3] == b"RGB" and r.num_colors in (3, 4) and np.all(mul > 0):
                    neutral = 1.0 / mul
            except Exception:
                neutral = None
        kw = dict(use_camera_wb=True, no_auto_bright=True, output_bps=16, gamma=(1, 1),
                  output_color=rawpy.ColorSpace.raw if neutral is not None else rawpy.ColorSpace.sRGB,
                  highlight_mode=hm)
        if half:
            rgb = r.postprocess(half_size=True, **kw)
        else:
            pat = r.raw_pattern
            bayer = pat is not None and pat.shape == (2, 2)  # X-Trans (Fuji), Foveon…: su propio revelado
            extra = dict(demosaic_algorithm=rawpy.DemosaicAlgorithm.DHT) if bayer else {}
            if bayer and raw_noise(r) > RAW_CLEAN_FROM:
                extra["fbdd_noise_reduction"] = rawpy.FBDDNoiseReductionMode.Full
            rgb = r.postprocess(**extra, **kw)
    x = rgb.astype(np.float32) / 65535.0
    if neutral is not None:  # RGB de la cámara ya equilibrado -> perfil DCP -> sRGB lineal
        if scene:
            return dcp.scene(x, pr, neutral)
        x = dcp.apply(x, pr, neutral) if clip else dcp.apply(x, pr, neutral, clip=False)
    return x


def _raw_preview(path: str, half: bool) -> np.ndarray | None:
    """El JPEG que lleva el RAW, en lineal (para cámaras que LibRaw aún no revela). None si no hay o es pequeño."""
    try:
        with rawpy.imread(path) as r:
            th = r.extract_thumb()
        if th.format == rawpy.ThumbFormat.JPEG:
            im = ImageOps.exif_transpose(Image.open(io.BytesIO(th.data))).convert("RGB")
        else:
            im = Image.fromarray(np.asarray(th.data)).convert("RGB")
    except Exception:
        return None
    if max(im.size) < 1000:
        return None
    if half and max(im.size) > 3200:
        im.thumbnail((3200, 3200), Image.LANCZOS)
    return _to_linear(np.asarray(im, dtype=np.float32) / 255.0)


def _read_16bit(path: str, half: bool) -> np.ndarray | None:
    """TIFF o PNG de 16 bits por canal con toda su precisión (None si es de 8 bits o no se puede)."""
    try:
        a = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_UNCHANGED)
    except Exception:
        return None
    if a is None or a.dtype != np.uint16:
        return None
    if a.ndim == 2:
        a = cv2.cvtColor(a, cv2.COLOR_GRAY2RGB)
    elif a.shape[2] == 4:
        al = a[..., 3:4].astype(np.float32) / 65535.0
        a = a[..., 2::-1].astype(np.float32) * al + 65535.0 * (1 - al)
    else:
        a = a[..., 2::-1]
    x = np.asarray(a, dtype=np.float32) / 65535.0
    try:
        with Image.open(path) as im:
            o = (im.getexif() or {}).get(0x0112, 1)
    except Exception:
        o = 1
    x = {2: lambda v: v[:, ::-1], 3: lambda v: v[::-1, ::-1], 4: lambda v: v[::-1],
         5: lambda v: v.transpose(1, 0, 2), 6: lambda v: np.rot90(v, 3), 7: lambda v: np.rot90(v, 1)[::-1],
         8: lambda v: np.rot90(v, 1)}.get(o, lambda v: v)(x)
    x = np.ascontiguousarray(x)
    if half and max(x.shape[:2]) > 3200:
        f = 3200 / max(x.shape[:2])
        x = cv2.resize(x, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    # los TIFF/PNG de 16 bits suelen venir en sRGB codificado (Lightroom, Capture One, Photoshop)
    return _to_linear(np.clip(x, 0, 1))


def _luma(x: np.ndarray) -> np.ndarray:
    return 0.2126 * x[..., 0] + 0.7152 * x[..., 1] + 0.0722 * x[..., 2]


def estimate_ev(lin: np.ndarray) -> tuple[float, float, float]:
    """(EV aplicado, EV sin limitar, fracción quemada)."""
    lum = _luma(lin[::4, ::4])
    clipped = float((lum >= 0.98).mean())
    p99 = max(float(np.percentile(lum, 99.0)), 1e-5)
    ev_raw = math.log2(0.80 / p99)
    ev = ev_raw
    med = float(np.median(lum)) * 2 ** ev
    if med > 0.30:  # no levantar escenas que ya son luminosas
        ev -= math.log2(med / 0.30)
    return float(np.clip(ev, -1.5, EV_MAX)), ev_raw, clipped


def _filmic_table(contrast: float = 0.25, n: int = 4096):
    """Curva base filmic (Reinhard extendido con rodilla, de LightCraft `tone.rs`, Apache-2.0) sobre
    ev = log2(Y/0.18). Luces que se apagan suavemente hacia el blanco (sin piel «quemada» ni plana)."""
    ev = np.linspace(-14, 10, n)
    slope = 1 + 0.55 * contrast
    wl = 0.18 * 2 ** 2.9
    pre = 1 + 0.18 / wl
    y = 0.18 * 2 ** (ev * slope) * pre
    rh = lambda v: v * (1 + v / wl ** 2) / (1 + v)  # noqa: E731
    knee = wl * 2 ** -0.5
    ok = rh(knee)
    ks = (1 + knee * (2 + knee) / wl ** 2) / (1 + knee) ** 2
    cr = ks * knee / (1 - ok)
    o = np.where(y <= knee, rh(y), 1 - (1 - ok) / (1 + cr * (y / knee - 1)))
    return np.clip(o, 0, 1).astype(np.float32)


_FILMIC = _filmic_table()


_TONE = gpu.Program("""
__kernel void f(__global const float *a, __global float *o, __global const float *t, int n, float gain) {
    size_t i = get_global_id(0) - get_global_offset(0);
    float3 x = vload3(i, a) * gain;
    float y = max(dot(x, (float3)(0.2126f, 0.7152f, 0.0722f)), 1e-9f);
    int k = (int)(clamp((log2(y / 0.18f) + 14.0f) * ((n - 1) / 24.0f), 0.0f, (float)(n - 1)) + 0.5f);
    float v = t[min(k, n - 1)];
    float3 d = x * (v / y);
    float m = max(d.x, max(d.y, d.z));
    float s = m > 1 ? clamp((m - 1) / max(m - v, 1e-6f), 0.0f, 1.0f) : 0.0f;
    d = clamp(d + (v - d) * s, 0.0f, 1.0f);
    d = select(1.055f * pow(max(d, 1e-9f), (float3)(1 / 2.4f)) - 0.055f, 12.92f * d, d <= 0.0031308f);
    vstore3(clamp(d, 0.0f, 1.0f), i, o);
}""")
gpu.register("tono", lambda img=gpu.sample: (lambda a: (lambda: _tone_gpu(a, 0.7), lambda: _tone_cpu(a, 0.7)))(img()))


def tone(lin: np.ndarray, ev: float) -> np.ndarray:
    """Exposición y curva de siempre: ver `_tone_cpu` (en la gráfica, lo mismo)."""
    return gpu.run("tono", lambda: _tone_gpu(lin, ev), lambda: _tone_cpu(lin, ev), lin.size // 3)


def _tone_gpu(lin: np.ndarray, ev: float) -> np.ndarray:
    return _TONE.rows(lin, [_FILMIC, len(_FILMIC), float(2.0 ** ev)])


def _tone_cpu(lin: np.ndarray, ev: float) -> np.ndarray:
    """Exposición + curva filmic sobre la luminancia (conserva el color) + codificación sRGB. Devuelve 0..1.

    Las proporciones RGB se mantienen; lo que se sale por arriba se desatura hacia el blanco, como en los
    reveladores profesionales (así la piel muy iluminada no se vuelve naranja ni rosa plana)."""
    x = lin * np.float32(2.0 ** ev)
    Y = np.maximum(_luma(x), 1e-9)
    idx = np.clip((np.log2(Y / 0.18) + 14.0) * ((len(_FILMIC) - 1) / 24.0), 0, len(_FILMIC) - 1)
    o = _FILMIC[(idx + 0.5).astype(np.int32)]
    d = x * (o / Y)[..., None]
    mx = d.max(-1)
    t = np.where(mx > 1, np.clip((mx - 1) / np.maximum(mx - o, 1e-6), 0, 1), 0)[..., None]
    d = d + (o[..., None] - d) * t
    d = np.clip(d, 0, 1)
    g = np.where(d <= 0.0031308, 12.92 * d, 1.055 * np.power(np.maximum(d, 1e-9), 1 / 2.4) - 0.055)
    return np.clip(g, 0, 1).astype(np.float32)


def _safe_rect(w: int, h: int, angle: float) -> tuple[int, int, int, int]:
    """Rectángulo sin bordes vacíos tras girar `angle` grados."""
    if abs(angle) < 1e-3:
        return 0, 0, w, h
    t = math.radians(abs(angle))
    mx = int(math.ceil(h * math.sin(t) / 2)) + max(2, w // 400)
    my = int(math.ceil(w * math.sin(t) / 2)) + max(2, h // 400)
    return mx, my, w - mx, h - my


def rotate(img: np.ndarray, angle: float) -> np.ndarray:
    if abs(angle) < 1e-3:
        return img
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    r = cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_REFLECT)
    x0, y0, x1, y1 = _safe_rect(w, h, angle)
    return r[y0:y1, x0:x1]


# ------------------------------------------------------------------ análisis

def detect_tilt(gray8: np.ndarray) -> float:
    """Giro (grados, convención de OpenCV) que pone verticales las líneas verticales.

    Solo se fía de las verticales, y solo si las hay a ambos lados del encuadre:
    así la convergencia por perspectiva se compensa y no se confunde con inclinación.
    """
    h, w = gray8.shape
    edges = cv2.Canny(gray8, 40, 120)
    lines = cv2.HoughLinesP(edges, 1, np.pi / 1800, 60, minLineLength=int(0.07 * max(h, w)), maxLineGap=6)
    if lines is None:
        return 0.0
    xs, ds, ws = [], [], []
    for x1, y1, x2, y2 in lines.reshape(-1, 4):
        dev = (math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180) - 90
        if abs(dev) < 8:
            xs.append((x1 + x2) / 2 / w - 0.5)
            ds.append(dev)
            ws.append(math.hypot(x2 - x1, y2 - y1))
    xs, ds, ws = np.array(xs), np.array(ds), np.array(ws)
    if len(xs) < 8 or (xs < -0.1).sum() < 3 or (xs > 0.1).sum() < 3:
        return 0.0
    # desviacion = giro + convergencia * x ; ajuste robusto (los reflejos y pliegues no cuentan)
    wt = ws.copy()
    for _ in range(6):
        A = np.stack([np.ones_like(xs), xs], 1) * wt[:, None] ** 0.5
        roll, conv = np.linalg.lstsq(A, ds * wt ** 0.5, rcond=None)[0]
        res = np.abs(ds - (roll + conv * xs))
        wt = ws / np.maximum(1.0, res / 0.7) ** 2
    if abs(conv) > 8 or np.average(res, weights=ws) > 1.5:
        return 0.0
    return round(float(roll), 2) if 0.4 <= abs(roll) <= 6 else 0.0


_POOL: dict = {}  # nombre -> queue.Queue de detectores creados en el hilo principal


def prepare_detectors(n: int) -> None:
    """Crea en el hilo principal `n` juegos de detectores para los hilos de trabajo.

    Los detectores de OpenCV no son seguros entre hilos, así que cada hilo usa el suyo; y un
    CascadeClassifier creado dentro de un hilo secundario tumba el proceso al salir (OpenCV 4.x, Windows).
    """
    for name, make in _MAKERS.items():
        q = _POOL.setdefault(name, queue.Queue())
        for _ in range(n):
            d = make()
            _KEEP.append(d)
            q.put(d)
    if EYES["ready"]:
        import eyes
        try:
            eyes.prepare(n)
        except Exception:
            EYES["ready"] = False


def _detector(name: str):
    d = getattr(_TLS, name, None)
    if d is None:
        try:
            d = _POOL[name].get_nowait()
        except (KeyError, queue.Empty):
            d = _MAKERS[name]()
            _KEEP.append(d)
        setattr(_TLS, name, d)
    return d


def _haar(file: str):
    return lambda: cv2.CascadeClassifier(os.path.join(cv2.data.haarcascades, file))


def _make_yunet():
    model = asset("face_detection_yunet_2023mar.onnx")
    if os.path.exists(model) and hasattr(cv2, "FaceDetectorYN"):
        try:
            return cv2.FaceDetectorYN.create(model, "", (320, 320), 0.7, 0.3, 5000)
        except Exception:
            pass
    return False


def _make_sface():
    import people
    return people.make_recognizer(FACES["path"]) if FACES["ready"] else False


_MAKERS = {"yunet": _make_yunet, "haar": _haar("haarcascade_frontalface_default.xml"),
           "eye": _haar("haarcascade_eye_tree_eyeglasses.xml"), "sface": _make_sface}

# --- reconocer personas (SFace): opcional; sin el modelo, Events funciona igual sin el panel «Personas».
# **Encendido de fábrica** (D-348) y se apaga en Ajustes › Privacidad (`Main.c_faces`). Apagado no se calculan vectores
# de caras al analizar ni se completan las sesiones antiguas; lo guardado solo se borra si se pide (`forget_faces`,
# `people.forget_all`). Los vectores van cifrados al disco (`people.seal`) y no salen de este equipo.
FACES = {"ready": False, "path": "", "enabled": True}
_faces_lock = threading.Lock()          # una sola descarga aunque la pidan a la vez Events y SPORTS


def faces_enabled() -> bool:
    """¿Está encendido «Reconocer caras (Personas)»? De fábrica, sí."""
    return bool(FACES.get("enabled"))


def enable_faces(on: bool) -> None:
    FACES["enabled"] = bool(on)


def forget_faces(photos: list) -> int:
    """Quita de las fotos los vectores de caras para reconocer personas. Devuelve cuántas tenían."""
    n = 0
    for ph in photos:
        if ph.people:
            ph.people = {}
            n += 1
    return n


def setup_faces(model_dir: str, progress=None) -> bool:
    """Descarga/verifica el modelo SFace (39 MB, la primera vez) y comprueba que carga. Si ya está, no hace nada."""
    with _faces_lock:
        return FACES["ready"] or _setup_faces(model_dir, progress)


def _setup_faces(model_dir: str, progress) -> bool:
    try:
        import people
        path = people.ensure_model(model_dir, progress)
        if people.make_recognizer(path) is False:
            raise RuntimeError("OpenCV no puede cargar el modelo de reconocimiento de caras")
        FACES["path"], FACES["ready"] = path, True
    except Exception as e:
        FACES["ready"], FACES["error"] = False, claro(e)
    return FACES["ready"]


def _sface():
    """El reconocedor de este hilo. Los que se crearon en el pool antes de tener el modelo (False) se saltan."""
    d = getattr(_TLS, "sface", None)
    if d is None or (d is False and FACES["ready"]):
        d = False
        q = _POOL.get("sface")
        while q is not None and d is False:
            try:
                d = q.get_nowait()
            except queue.Empty:
                break
        if d is False and FACES["ready"]:
            d = _make_sface()
            _KEEP.append(d)
        _TLS.sface = d
    return d


def face_ids(rgb: np.ndarray, raw: list) -> dict:
    """Caras de la imagen de análisis para reconocer personas ({} si está apagado, no hay modelo o no hay YuNet)."""
    if not (FACES["ready"] and FACES.get("enabled")):
        return {}
    rec = _sface()
    if rec is False:
        return {}
    import people
    try:
        return people.describe(rec, rgb, raw)
    except Exception:
        return {}


def face_pass(ph: "Photo") -> "Photo":
    """Caras de una foto ya analizada (caché de una versión sin personas) a partir de su vista previa, que es la
    misma imagen de análisis: no hace falta volver a revelar el RAW."""
    try:
        if ph.preview_path and os.path.exists(ph.preview_path):
            bgr = cv2.imread(ph.preview_path, cv2.IMREAD_COLOR)
        elif ph.preview:
            bgr = cv2.imdecode(np.frombuffer(ph.preview, np.uint8), cv2.IMREAD_COLOR)
        else:
            return ph
        if bgr is None:
            return ph
        raw: list = []
        _faces(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY), raw)
        d = face_ids(bgr[..., ::-1], raw)
        if d:
            ph.people = d
    except Exception:
        pass
    return ph


def face_pass_many(photos: list, workers: int = 2, on_done=None, cancelled=lambda: False) -> int:
    """`face_pass` en paralelo de las fotos analizadas que aún no tienen las caras para reconocer."""
    todo = [p for p in photos if p.thumb and not p.error and not p.people]
    if not (FACES["ready"] and FACES.get("enabled")) or not todo:
        return 0

    def one(p):
        if not cancelled():
            face_pass(p)
        return p

    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        for k, _ in enumerate(ex.map(one, todo), start=1):
            if on_done and not cancelled():
                on_done(k, len(todo))
    return len(todo)


def _faces(gray8: np.ndarray, raw: list | None = None) -> list[tuple[int, int, int, int]]:
    """Caras (x, y, w, h). YuNet aguanta mucho mejor ISO alto, perfiles y luz de discoteca que Haar.
    Si se pasa `raw`, se le añaden las filas completas de YuNet (con los puntos de ojos, nariz y boca)."""
    yunet = _detector("yunet")
    if yunet is not False:
        h, w = gray8.shape
        bgr = cv2.cvtColor(gray8, cv2.COLOR_GRAY2BGR)
        yunet.setInputSize((w, h))
        _, det = yunet.detect(bgr)
        m = 0.03 * min(h, w)
        if det is None:
            return []
        keep = [d for d in det if d[2] >= m]
        if raw is not None:
            raw.extend(keep)
        return [(int(max(0, d[0])), int(max(0, d[1])), int(d[2]), int(d[3])) for d in keep]
    return _faces_haar(gray8)


# --- ojos cerrados con MediaPipe (opcional: si no está o falta el modelo, se usa el aviso con Haar)
EYES = {"ready": False}


def setup_eyes(model_dir: str) -> bool:
    """Descarga/verifica el modelo de puntos faciales y comprueba que MediaPipe carga. Llamar una vez."""
    try:
        import eyes
        eyes.configure(model_path=eyes.ensure_model(model_dir))
        eyes._mediapipe()
        EYES["ready"] = True
    except Exception as e:  # sin red, sin mediapipe… la app sigue funcionando
        EYES["ready"], EYES["error"] = False, claro(e)
    return EYES["ready"]


AI = {"ready": False, "obj": None}


def setup_scene_ai(model_dir: str, progress=None) -> bool:
    """Descarga/verifica el modelo CLIP (89 MB, la primera vez) y lo deja listo. Llamar una vez."""
    try:
        import scene_ai
        path = scene_ai.ensure_model(model_dir, progress)
        AI["obj"] = scene_ai.SceneAI(path, asset("text_embeddings.npy"), threads=2)
        AI["obj"].scores(np.zeros((224, 224, 3), np.float32))  # carga la sesión de onnxruntime
        AI["ready"] = True
    except Exception as e:
        AI["ready"], AI["error"] = False, claro(e)
    return AI["ready"]


DET = {"ready": False, "obj": None}


def setup_detector(model_dir: str, progress=None) -> bool:
    """Descarga/verifica YOLOX-tiny (20 MB, la primera vez) para el recorte inteligente. Llamar una vez."""
    try:
        path = SC.ensure_model(model_dir, progress)
        DET["obj"] = SC.Detector(path, threads=1)
        DET["obj"].detect(np.zeros((64, 64, 3), np.float32))
        DET["ready"] = True
    except Exception as e:  # sin red: recorte con caras y saliencia
        DET["ready"], DET["error"] = False, claro(e)
    return DET["ready"]


def _eyes_scores(rgb01: np.ndarray, raw: list) -> list:
    if not EYES["ready"] or not raw:
        return []
    import eyes
    try:
        return eyes.eyes_open_scores(rgb01, np.asarray(raw, np.float32))
    except Exception:
        return []


def _faces_haar(gray8: np.ndarray) -> list[tuple[int, int, int, int]]:
    face = _detector("haar")
    if face.empty():
        return []
    m = int(0.045 * min(gray8.shape))
    f = face.detectMultiScale(gray8, scaleFactor=1.1, minNeighbors=7, minSize=(m, m))
    return [tuple(int(v) for v in r) for r in f]


def _eyes_closed(gray8: np.ndarray, faces: list) -> int:
    """Caras frontales grandes en las que no se encuentra ningún ojo abierto (aviso orientativo)."""
    eye = _detector("eye")
    if eye.empty():
        return 0
    n = 0
    for (x, y, fw, fh) in faces:
        if fw < 90:  # demasiado pequeña para juzgar
            continue
        roi = gray8[y + fh // 6: y + fh // 2 + fh // 10, x: x + fw]
        if roi.size == 0:
            continue
        roi = cv2.equalizeHist(roi)
        m = max(12, fw // 8)
        if len(eye.detectMultiScale(roi, 1.1, 3, minSize=(m, m))) == 0:
            n += 1
    return n


def face_sharpness(gray: np.ndarray, faces: list) -> float:
    """Nitidez dentro de la cara más grande (0 si no hay caras), misma escala que `sharpness`."""
    if not faces:
        return 0.0
    x, y, fw, fh = max(faces, key=lambda f: f[2] * f[3])
    c = gray[y: y + fh, x: x + fw]
    if min(c.shape[:2]) < 40:
        return 0.0
    g = cv2.GaussianBlur(c, (0, 0), 1.0)
    lap = np.abs(cv2.Laplacian(g, cv2.CV_32F))
    rng = float(np.percentile(c, 99) - np.percentile(c, 1)) + 0.05
    return float(np.percentile(lap, 90) / rng)


def face_lum(gray: np.ndarray, faces: list) -> float:
    """Luminancia lineal de la piel (mediana ponderada por tamaño de cara) en la imagen `gray` (sRGB 0..1)."""
    vals, wts = [], []
    for (x, y, fw, fh) in faces:
        c = gray[y + fh // 5: y + 4 * fh // 5, x + fw // 5: x + 4 * fw // 5]
        if c.size:
            v = float(np.median(c))
            vals.append(((v + 0.055) / 1.055) ** 2.4 if v > 0.04045 else v / 12.92)
            wts.append(fw * fh)
    if not vals:
        return 0.0
    order = np.argsort(vals)
    cum = np.cumsum(np.array(wts, float)[order])
    return float(np.array(vals)[order][np.searchsorted(cum, cum[-1] / 2)])


def _face_ev(gray: np.ndarray, faces: list) -> float:
    """Corrección de exposición (EV) para llevar la piel de las caras a su tono, acotada."""
    vals, wts = [], []
    for (x, y, fw, fh) in faces:
        c = gray[y + fh // 5: y + 4 * fh // 5, x + fw // 5: x + 4 * fw // 5]
        if c.size:
            v = float(np.median(c))
            vals.append(((v + 0.055) / 1.055) ** 2.4 if v > 0.04045 else v / 12.92)
            wts.append(fw * fh)
    if not vals:
        return 0.0
    order = np.argsort(vals)
    cum = np.cumsum(np.array(wts, float)[order])
    lum = max(float(np.array(vals)[order][np.searchsorted(cum, cum[-1] / 2)]), 1e-4)
    return float(np.clip(math.log2(FACE_TARGET / lum), -0.7, 0.9))


def noise_sigma(ch: np.ndarray) -> float:
    """Desviación del ruido (método de Immerkær) en una zona central de 768 px. Misma escala que `ch`."""
    h, w = ch.shape
    c = ch[max(0, h // 2 - 384): h // 2 + 384, max(0, w // 2 - 384): w // 2 + 384].astype(np.float32)
    if min(c.shape) < 16:
        return 0.0
    k = np.array([[1, -2, 1], [-2, 4, -2], [1, -2, 1]], np.float32)
    r = np.abs(cv2.filter2D(c, -1, k))[1:-1, 1:-1]
    # sin bordes ni texturas: solo el 50 % más plano de la imagen
    r = r[r <= np.percentile(r, 50)]
    return float(math.sqrt(math.pi / 2) * r.mean() / 6.0 * 1.6) if r.size else 0.0


def lab_stats(rgb01: np.ndarray) -> tuple[list, float, list]:
    """64 cuantiles de L, croma mediana y (a, b) medianos de una imagen pequeña."""
    small = rgb01
    if max(rgb01.shape[:2]) > 512:
        s = 512 / max(rgb01.shape[:2])
        small = cv2.resize(rgb01, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    lab = cv2.cvtColor(np.ascontiguousarray(small, dtype=np.float32), cv2.COLOR_RGB2Lab)
    q = np.percentile(lab[..., 0], np.linspace(0, 100, 64))
    mid = (lab[..., 0] > 20) & (lab[..., 0] < 85)
    if not mid.any():
        return [round(float(x), 3) for x in q], 0.0, [0.0, 0.0]
    c = float(np.median(np.hypot(lab[..., 1], lab[..., 2])[mid]))
    return ([round(float(x), 3) for x in q], round(c, 3),
            [round(float(np.median(lab[..., 1][mid])), 3), round(float(np.median(lab[..., 2][mid])), 3)])


def camera_render(path: str, ref_lin_median: float) -> np.ndarray | None:
    """JPEG que lleva el RAW, llevado al mismo brillo medio que nuestro revelado (conserva su contraste y
    color, no su exposición, que en fotos de evento suele ser oscura)."""
    if not is_raw(path) or rawpy is None:
        return None
    try:
        with rawpy.imread(path) as r:
            th = r.extract_thumb()
        if th.format != rawpy.ThumbFormat.JPEG:
            return None
        im = Image.open(io.BytesIO(th.data))
        im.draft("RGB", (640, 640))
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((512, 512))
        x = np.asarray(im, np.float32) / 255.0
        lin = np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)
        med = float(np.median(_luma(lin)))
        if med <= 1e-4:
            return None
        lin = np.clip(lin * (ref_lin_median / med), 0, 1)
        return np.where(lin <= 0.0031308, 12.92 * lin, 1.055 * np.power(lin, 1 / 2.4) - 0.055).astype(np.float32)
    except Exception:
        return None


def sharpness(gray: np.ndarray) -> float:
    """Nitidez de la zona más nítida del encuadre, normalizada por contraste."""
    g = cv2.GaussianBlur(gray, (0, 0), 1.0)
    lap = np.abs(cv2.Laplacian(g, cv2.CV_32F))
    t = 48
    h, w = lap.shape
    tiles = lap[: h // t * t, : w // t * t].reshape(h // t, t, w // t, t).mean(axis=(1, 3)).ravel()
    top = np.sort(tiles)[-max(3, len(tiles) // 20):].mean()
    rng = float(np.percentile(gray, 99) - np.percentile(gray, 1)) + 0.05
    return float(top / rng)


def _dhash(gray: np.ndarray) -> int:
    s = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA)
    bits = (s[:, 1:] > s[:, :-1]).ravel()
    return int("".join("1" if b else "0" for b in bits), 2)


def photo_scene(ph: Photo) -> str:
    """Tipo de evento más probable de esta foto según la IA ("" si no se sabe)."""
    return max(ph.scene_ai, key=ph.scene_ai.get) if ph.scene_ai else ""


def replan_crop(ph: Photo, scene: str) -> bool:
    """Rehace los recortes sugeridos con lo guardado en el análisis (sin abrir la foto) para el tipo de sesión
    `scene`. Conserva el recorte a mano («Personalizado») y lo elegido en la revisión. False si la foto viene de
    un análisis antiguo sin datos para el recorte inteligente."""
    if not ph.aspect or ph.error:
        return False
    custom = ph.crops.get(CUSTOM_CROP)
    keep_best = ph.best if (ph.reviewed or ph.hand.get("best") or ph.best == CUSTOM_CROP) else None
    _plan_photo(ph, SC.decode_map(ph.sal), scene)
    if custom:
        ph.crops[CUSTOM_CROP] = custom
    if keep_best in ph.crops:
        ph.best = keep_best
    _live_crop(ph)
    return True


def _live_crop(ph: Photo) -> None:
    """El recorte con que se vio en directo, si se eligió ese aspecto."""
    best, rect = ph.live.get("crop") or ("", None)
    if ph.live_style and rect:
        ph.crops[best], ph.best = tuple(float(v) for v in rect), best


def _plan_photo(ph: Photo, sal, scene: str) -> None:
    """Recortes, formato sugerido, qué encuadra y con qué reglas de composición."""
    ph.crops, ph.scores, ph.best, ph.crop_why = SC.plan(ph.aspect, ph.face_boxes, ph.objects, sal, scene,
                                                        RATIOS, ph.horizon)
    ph.crop_scene = scene
    ph.crop_rules = [list(r) for r in SC.explain(ph.aspect, ph.face_boxes, ph.objects, sal, scene,
                                                 ph.crops[ph.best], ph.horizon)]


def crop_rules(ph: Photo, name: str = "") -> list:
    """Reglas de composición (regla, por qué) del recorte `name` (por defecto el elegido) de la foto."""
    name = name or ph.best
    if name == ph.best and ph.crop_rules and name == suggested_crop(ph):
        return [tuple(r) for r in ph.crop_rules]
    if not ph.aspect or name not in ph.crops:
        return []
    return SC.explain(ph.aspect, ph.face_boxes, ph.objects, SC.decode_map(ph.sal), ph.crop_scene,
                      ph.crops[name], ph.horizon)


def suggested_crop(ph: Photo) -> str:
    """El formato que propuso el recorte inteligente (aunque luego se eligiera otro a mano)."""
    return max(ph.scores, key=ph.scores.get) if ph.scores else ph.best


def smart_crops(photos: list[Photo], scene: str) -> int:
    """Recortes de toda la sesión con su tipo ya detectado (en deporte, la pelota y los jugadores; en bodas, la
    pareja…). Instantáneo: usa las cajas y el mapa guardados al analizar. Devuelve cuántas fotos se rehicieron."""
    return sum(replan_crop(ph, scene) for ph in photos)


FOREIGN_TWIN = "El JPG con el mismo nombre es de otra cámara"


def _foreign_twin(ph: Photo) -> bool:
    """¿El JPG que acompaña al RAW lo hizo otra cámara? (se avisa; no se separa)."""
    mine = str(ph.meta.get("model") or "").strip().lower()
    if not mine or not is_raw(ph.path):
        return False
    for p in ph.extras:
        x = Photo(path=p)
        read_meta(x)
        other = str(x.meta.get("model") or "").strip().lower()
        if other and other != mine:
            return True
    return False


def analyze(ph: Photo, st: Settings, people: bool = True) -> Photo:
    """Análisis rápido (media resolución): exposición, giro, nitidez, caras y recortes. `people=False`: sin los datos para
    reconocer personas, que se pueden sacar luego (`face_pass`)."""
    try:
        read_meta(ph)
        lin = load_linear(ph.path, half=True)
        ph.ev, ph.ev_raw, ph.clipped = estimate_ev(lin)
        ph.lum_med = float(np.median(_luma(lin[::4, ::4])))
        g = tone(lin, ph.ev)
        ycc = cv2.cvtColor(g, cv2.COLOR_RGB2YCrCb)
        ph.noise_y = noise_sigma(ycc[..., 0])
        ph.noise_c = max(noise_sigma(ycc[..., 1]), noise_sigma(ycc[..., 2]))
        del ycc
        s = 1600 / max(g.shape[:2])
        if s < 1:
            g = cv2.resize(g, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(g, cv2.COLOR_RGB2GRAY)
        g8 = (gray * 255).astype(np.uint8)
        ph.sharp = sharpness(gray)
        ph.dhash = _dhash(gray)
        ph.angle = detect_tilt(g8) if st.straighten else 0.0
        if ph.angle:
            g, gray = rotate(g, ph.angle), rotate(gray, ph.angle)
            g8 = (np.clip(gray, 0, 1) * 255).astype(np.uint8)
        raw_faces: list = []
        faces = _faces(g8, raw_faces)
        ph.faces = len(faces)
        # medición en las caras: en fotos de evento lo que tiene que quedar bien expuesto es la piel
        d_ev = _face_ev(gray, faces)
        ev = float(np.clip(ph.ev + d_ev + st.ev_comp, -2.5, EV_MAX + 0.5))
        if abs(ev - ph.ev) > 0.1:
            g = tone(lin, ev)
            if s < 1:
                g = cv2.resize(g, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
            g = rotate(g, ph.angle)
            gray = cv2.cvtColor(g, cv2.COLOR_RGB2GRAY)
        ph.ev = ph.ev_auto = ev
        # piel a 0 EV (para igualar la sesión): la medida está hecha con la exposición `ev`
        fl = face_lum(gray, faces)
        ph.face_lin = fl / (2 ** ev) if fl else 0.0
        del lin
        # recorte inteligente: personas y pelota (YOLOX), caras y saliencia, sobre la imagen ya girada
        hh, ww = gray.shape[:2]
        ph.aspect = round(ww / hh, 5)
        yaw = [SC.face_yaw(r) for r in raw_faces] if len(raw_faces) == len(faces) else [0.0] * len(faces)
        ph.face_boxes = [[round(x / ww, 4), round(y / hh, 4), round((x + fw) / ww, 4), round((y + fh) / hh, 4),
                          yw] for (x, y, fw, fh), yw in zip(faces, yaw)]
        ph.horizon = SC.horizon(gray)
        ph.objects = []
        if DET["ready"]:
            try:
                ph.objects = DET["obj"].detect(np.clip(g, 0, 1))
            except Exception:
                ph.objects = []
        sal = SC.saliency(np.clip(g, 0, 1))
        ph.sal = SC.encode_map(sal)
        ph.people = face_ids(g, raw_faces) if people else {}  # YuNet trabajó sobre `g8`, la misma imagen (ya girada) que `g`
        ph.warn = ""
        if EYES["ready"]:  # YuNet trabajó sobre `g8`, que es la misma imagen (ya girada) que `g`
            sc = [x for x in _eyes_scores(np.clip(g, 0, 1), raw_faces) if x is not None]
            ph.eyes_open = float(min(sc)) if sc else 1.0
            if ph.eyes_open < EYES_CLOSED:
                ph.warn = "Ojos cerrados"
        else:
            closed = _eyes_closed((np.clip(gray, 0, 1) * 255).astype(np.uint8), faces)
            ph.warn = f"Revisar: {closed} cara(s) quizá con ojos cerrados" if closed else ""
        fs = ph.face_sharp = face_sharpness(gray, faces)
        if faces and 0 < fs < 0.5 * ph.sharp:
            ph.warn = (ph.warn + " · " if ph.warn else "") + "La cara está menos nítida que el fondo"
        if ph.path in PREVIEW_ONLY:
            ph.warn = (ph.warn + " · " if ph.warn else "") + PREVIEW_WARN
        if _foreign_twin(ph):
            ph.warn = (ph.warn + " · " if ph.warn else "") + FOREIGN_TWIN
        ph.feats = styles.scene_features(g, ph)
        if AI["ready"]:
            try:
                ph.scene_ai = AI["obj"].scores(np.clip(g, 0, 1))
            except Exception:
                ph.scene_ai = {}
        _plan_photo(ph, sal, photo_scene(ph))
        ph.tone_q, ph.chroma, ph.ab = lab_stats(g)
        if st.camera_look:
            gc = np.clip(g, 0, 1)
            cam = camera_render(ph.path, float(np.median(_luma(
                np.where(gc <= 0.04045, gc / 12.92, ((gc + 0.055) / 1.055) ** 2.4)))))
            if cam is not None:
                ph.cam_q, ph.cam_chroma, _ = lab_stats(cam)
        t = Image.fromarray((np.clip(g, 0, 1) * 255).astype(np.uint8))
        ph.preview_ev, ph.preview_angle = ph.ev, ph.angle
        if st.cache_dir:
            os.makedirs(st.cache_dir, exist_ok=True)
            ph.preview_path = os.path.join(st.cache_dir, os.path.basename(ph.path) + ".prev.jpg")
            t.save(ph.preview_path, "JPEG", quality=85)
            ph.preview = b""
        else:
            b = io.BytesIO()
            t.save(b, "JPEG", quality=85)
            ph.preview = b.getvalue()
        t.thumbnail((360, 360))
        b = io.BytesIO()
        t.save(b, "JPEG", quality=82)
        ph.thumb = b.getvalue()
    except Exception as e:  # una foto ilegible no para la sesión
        ph.error = claro(e)
        ph.keep, ph.reason = False, "No se pudo leer"
    return ph


def _rolling_median(vals: list[float], window: int) -> list[float]:
    out = []
    for i in range(len(vals)):
        a, b = max(0, i - window // 2), min(len(vals), i + window // 2 + 1)
        out.append(float(np.median(vals[a:b])))
    return out


def equalize_exposure(photos: list[Photo]) -> None:
    """Iguala el brillo entre fotos de la misma parte de la sesión.

    Parte de la exposición automática de cada foto (`ev_auto`) y la acerca a la mediana de sus vecinas en el
    tiempo (ventana de 31 fotos): así la ceremonia y la fiesta pueden tener brillos distintos, pero dentro de
    cada momento todas las fotos quedan iguales. Con caras manda la piel; sin caras, el brillo medio.
    """
    ok = sorted([p for p in photos if not p.error and p.thumb and not p.live.get("out")],
                key=lambda p: (p.when or dt.datetime.min, p.name))
    if len(ok) < 3:
        return
    for key, gain, lim in (("face_lin", 0.85, 0.8), ("lum_med", 0.6, 0.5)):
        group = [p for p in ok if (p.face_lin > 0) == (key == "face_lin") and getattr(p, key) > 0]
        if len(group) < 3:
            continue
        out = [math.log2(getattr(p, key)) + p.ev_auto for p in group]  # brillo resultante, en EV
        target = _rolling_median(out, 31)
        for p, o, t in zip(group, out, target):
            if not p.live_style:        # la que se entrega como se vio en directo conserva su brillo
                p.ev = float(np.clip(p.ev_auto + np.clip(gain * (t - o), -lim, lim), -2.5, EV_MAX + 0.5))


def calibrate_session(photos: list[Photo], st: Settings) -> dict:
    """`_calibrate` sin tocar la luz puesta a mano en cada foto (`Photo.hand`): se calcula con la automática y luego se repone."""
    hand = [p for p in photos if "ev" in p.hand]
    for p in hand:
        p.ev = p.ev_auto
    try:
        return _calibrate(photos, st)
    finally:
        for p in hand:
            p.ev = float(p.hand["ev"])


def _calibrate(photos: list[Photo], st: Settings) -> dict:
    """Ajustes ÚNICOS para toda la sesión (mismo revelado para todas las fotos).

    - Estilo aprendido de fotos acabadas: una sola curva y un solo color que llevan la sesión entera a tu
      aspecto (antes se ajustaba cada foto por separado).
    - Preset: curva y croma de la cámara (mediana de toda la sesión), a media fuerza.
    Devuelve los parámetros que se suman al estilo (`Settings.style`).
    """
    ok = [p for p in photos if not p.error and len(p.tone_q) == 64 and not p.live.get("out")]
    if not ok:
        return {}
    if st.uniform:
        equalize_exposure(photos)
    sty = dict(styles.BASE, **(st.style or {}))
    if sty.get("cube"):
        # el LUT da el aspecto: fuera la curva y el color propios para no duplicarlos; el LUT recibe
        # imágenes de brillo igualado y contraste normal, que es para lo que están hechos
        out = {"session": True, "target_q": None, "lut": None, "chroma": 1.0, "tint": 0.0, "warmth": 0.0,
               "contrast": round(float(sty["contrast"]) * 0.5, 3), "saturation": 1.0, "black": 0.02}
        lut_review(photos, sty["cube"], float(sty.get("cube_strength", 1.0)))
        return _with_camera(out, ok, st, sty)
    ours = np.median(np.array([p.tone_q for p in ok]), axis=0)
    ours = np.maximum.accumulate(ours + np.arange(64) * 1e-4)
    grid = np.linspace(0, 100, 256)
    out = {"session": True}
    if sty.get("target_q") is not None:
        tq = np.asarray(sty["target_q"], np.float32)
        tq64 = np.interp(np.linspace(0, 1, 64), np.linspace(0, 1, len(tq)), tq)
        k = float(sty.get("strength", 0.6))
        lut = (1 - k) * grid + k * np.interp(grid, ours, tq64)
        chroma = float(np.median([p.chroma for p in ok if p.chroma > 0] or [1.0]))
        ratio = float(np.clip((sty.get("target_chroma") or chroma) / max(chroma, 1e-3), 0.6, 1.6))
        c = 1 + k * (ratio - 1)
        a_med = float(np.median([p.ab[0] for p in ok if p.ab] or [0.0]))
        b_med = float(np.median([p.ab[1] for p in ok if p.ab] or [0.0]))
        out.update(lut=[round(float(x), 3) for x in np.maximum.accumulate(lut)], chroma=round(c, 3),
                   tint=round(float(np.clip(0.5 * k * (float(sty.get("target_a", 0)) - a_med * c), -5, 5)), 2),
                   warmth=round(float(np.clip(0.5 * k * (float(sty.get("target_b", 0)) - b_med * c), -7, 7)), 2),
                   target_q=None, contrast=0.0, black=0.0, saturation=1.0)
    elif st.camera_look:
        cams = [p for p in ok if len(p.cam_q) == 64]
        if len(cams) >= max(1, len(ok) // 3):
            cam = np.median(np.array([p.cam_q for p in cams]), axis=0)
            mine = np.median(np.array([p.tone_q for p in cams]), axis=0)
            mine = np.maximum.accumulate(mine + np.arange(64) * 1e-4)
            lut = 0.5 * grid + 0.5 * np.interp(grid, mine, cam)
            ratio = float(np.median([p.cam_chroma / p.chroma for p in cams if p.chroma > 1]) or 1.0) \
                if any(p.chroma > 1 for p in cams) else 1.0
            out.update(lut=[round(float(x), 3) for x in np.maximum.accumulate(lut)],
                       chroma=round(float(np.clip(1 + 0.5 * (ratio - 1), 0.85, 1.25)), 3),
                       contrast=round(float(sty["contrast"]) * 0.5, 3))
    return _with_camera(out, ok, st, sty)


def _with_camera(out: dict, ok: list[Photo], st: Settings, sty: dict) -> dict:
    """Añade «Como la cámara». Las fotos sin modelo (otra cámara, sin perfil) siguen con lo demás de `out`."""
    if st.camera_match and sty.get("target_q") is None:
        import camera_look
        match = camera_look.session(ok, st)
        if match:
            # `cal`: el contraste que lleva el estilo ya calibrado; lo que se le sume luego (ajuste de la sesión) cuenta igual
            out["cam"] = dict(match, contrast=float(sty["contrast"]), cal=float(out.get("contrast", sty["contrast"])))
    return out


LUT_WARN = "Revisar LUT"


def lut_review(photos: list[Photo], cube: str, strength: float) -> int:
    """Marca las fotos a las que el LUT les sienta claramente peor que al resto de la sesión.

    Se mira la miniatura con el LUT: zonas que se queman o se empastan de más, y cambios de brillo muy
    distintos del cambio típico de la sesión. Devuelve cuántas se marcan (aviso en «Avisos»; no descarta).
    """
    rows = []
    for p in photos:
        p.warn = " · ".join(w for w in p.warn.split(" · ") if w and not w.startswith(LUT_WARN))
        if not p.thumb or p.error:
            continue
        try:
            a = np.asarray(Image.open(io.BytesIO(p.thumb)).convert("RGB"), np.float32) / 255.0
            k = strength if p.lut_strength is None else p.lut_strength
            b = luts.apply(a, cube, k)
        except Exception:
            continue
        la = cv2.cvtColor(a, cv2.COLOR_RGB2Lab)[..., 0]
        lb = cv2.cvtColor(b, cv2.COLOR_RGB2Lab)[..., 0]
        rows.append((p, float((b.max(-1) > 0.985).mean() - (a.max(-1) > 0.985).mean()),
                     float((b.max(-1) < 0.02).mean() - (a.max(-1) < 0.02).mean()),
                     float(lb.mean() - la.mean())))
    if not rows:
        return 0
    med_shift = float(np.median([r[3] for r in rows]))
    n = 0
    for p, hi, lo, shift in rows:
        why = []
        if hi > 0.03:
            why.append(f"quema {hi:.0%}")
        if lo > 0.06:
            why.append(f"empasta {lo:.0%}")
        if abs(shift - med_shift) > 10:
            why.append("brillo muy distinto al resto")
        if why:
            p.warn = (p.warn + " · " if p.warn else "") + f"{LUT_WARN}: " + ", ".join(why)
            n += 1
    return n


def cull(photos: list[Photo], st: Settings) -> None:
    """Marca los descartes. No mueve ni borra nada."""
    ok = [p for p in photos if not p.error and not p.live.get("out")]
    for p in ok:
        p.keep, p.reason = True, ""
    if st.cull_exposure:
        for p in ok:
            if p.clipped > 0.30:
                p.keep, p.reason = False, f"Sobreexpuesta ({p.clipped:.0%} quemado)"
            elif p.ev_raw > EV_HOPELESS:
                p.keep, p.reason = False, f"Subexpuesta sin arreglo ({coma(p.ev_raw):+.1f} EV)"
    if st.cull_focus:
        med = float(np.median([p.sharp for p in ok])) if len(ok) >= 5 else 0.0
        thr = max(SHARP_ABS_MIN, SENS[st.sensitivity] * med)
        # con caras, manda la nitidez de la cara (comparada con las demás caras de la sesión): una foto con
        # mucho fondo oscuro y liso puede tener poca nitidez «global» y la cara perfectamente enfocada
        faced = [p.face_sharp for p in ok if p.face_sharp > 0]
        med_f = float(np.median(faced)) if len(faced) >= 5 else 0.0
        thr_f = SENS[st.sensitivity] * med_f
        for p in ok:
            if not p.keep:
                continue
            blurry = p.face_sharp < thr_f if (p.face_sharp > 0 and med_f) else p.sharp < thr
            if blurry:
                p.keep, p.reason = False, "Desenfocada o movida"
    if st.cull_eyes:
        for p in ok:
            if p.keep and p.eyes_open < EYES_CLOSED:
                p.keep, p.reason = False, "Ojos cerrados"
    if st.cull_dupes:
        maxd = {"Baja": 4, "Normal": 6, "Alta": 9}[st.sensitivity]
        seq = sorted(ok, key=lambda p: (p.when or dt.datetime.min, p.name))
        med_sharp = float(np.median([p.sharp for p in ok])) or 1.0
        faced = [p.face_sharp for p in ok if p.face_sharp > 0]
        med_face = float(np.median(faced)) if faced else 1.0
        group = []

        def score(p):
            """Mejor foto de la ráfaga: cara nítida, ojos abiertos y sin quemados."""
            sh = p.face_sharp / med_face if p.face_sharp > 0 else p.sharp / med_sharp
            return sh * (0.35 + 0.65 * p.eyes_open) * (1 - min(0.5, 4 * p.clipped))

        def close(g):
            live = [p for p in g if p.keep]
            if len(live) > 1:
                best = max(live, key=score)
                burst = len({p.when for p in live if p.when}) > 1
                for p in live:
                    if p is not best:
                        p.keep = False
                        p.reason = (f"Ráfaga: la mejor es {best.name}" if burst else f"Casi duplicada de {best.name}")

        for p in seq:
            if group:
                q = group[-1]
                d_first = bin(p.dhash ^ group[0].dhash).count("1")
                d_last = bin(p.dhash ^ q.dhash).count("1")
                near = max(d_first, d_last) <= maxd
                if p.when and q.when:
                    gap = abs((p.when - q.when).total_seconds())
                    # ráfaga: disparos seguidos (≤ 1 s) del mismo encuadre, aunque el sujeto se mueva
                    burst = gap <= 1.0 and d_last <= 2 * maxd
                    near = (near and gap <= 5) or burst
                if not near:
                    close(group)
                    group = []
            group.append(p)
        close(group)
    suggest_fixes(photos)


# ------------------------------------------------------------------ reparar con IA (sugerencias y aplicación)
# Ver docs/enfocar_ia.md. El análisis solo SUGIERE (no cambia ni mueve nada); en la revisión se elige qué fotos
# se mejoran y se aplica al exportar, sobre el revelado final (fx_engine.enhance).

FIX_FACES, FIX_DETAIL, FIX_LIGHT = "caras", "detalle", "luz"
FIX_LABELS = {FIX_FACES: "cara blanda", FIX_DETAIL: "foto blanda o con ruido", FIX_LIGHT: "oscura"}
FIX_ISO = 6400       # a partir de aquí el ruido pide «Enfocar y limpiar» aunque la foto esté nítida
FIX_SOFT = 0.6       # nitidez por debajo de esta fracción de la mediana de la sesión = foto blanda
FIX_FACE_SOFT = 0.7  # ídem con la nitidez de la cara frente a la mediana de las caras
FIX_DARK = 0.035     # luminancia lineal mediana tras la exposición por debajo de la cual queda oscura


def suggest_fixes(photos: list[Photo]) -> int:
    """Marca en `ph.fix` lo que «Mejorar con IA» podría arreglar: cara blanda, foto blanda o con ruido, oscura.
    Relativo a la sesión (la nitidez depende del objetivo, la distancia y el ISO). Devuelve cuántas tienen algo."""
    ok = [p for p in photos if not p.error and p.sharp > 0 and not p.live.get("out")]
    med = float(np.median([p.sharp for p in ok])) if len(ok) >= 5 else 0.0
    faced = [p.face_sharp for p in ok if p.face_sharp > 0]
    med_f = float(np.median(faced)) if len(faced) >= 5 else 0.0
    ids = {id(p) for p in ok}
    n = 0
    for p in photos:
        fix = []
        if id(p) in ids:
            if p.face_sharp > 0 and (p.face_sharp < 0.5 * p.sharp or (med_f and p.face_sharp < FIX_FACE_SOFT * med_f)):
                fix.append(FIX_FACES)
            if (med and p.sharp < FIX_SOFT * med) or p.iso >= FIX_ISO:
                fix.append(FIX_DETAIL)
            gain = 2 ** p.ev
            dark_face = p.face_lin > 0 and p.face_lin * gain < 2 * FIX_DARK
            if (p.lum_med > 0 and p.lum_med * gain < FIX_DARK) or dark_face:
                fix.append(FIX_LIGHT)
        p.fix = fix
        n += bool(fix)
    return n


def fix_text(ph: Photo) -> str:
    return ", ".join(FIX_LABELS[f] for f in ph.fix if f in FIX_LABELS)


def suggested_enhance(ph: Photo) -> dict:
    """Opciones de «Mejorar con IA» según lo sugerido (si no hay sugerencia, enfocar y caras)."""
    import fx_engine as FX
    o = FX.enhance_opts({})
    if ph.fix:
        o.update(detail=FIX_DETAIL in ph.fix or FIX_FACES not in ph.fix, faces=FIX_FACES in ph.fix,
                 light=FIX_LIGHT in ph.fix)
    return o


def face_points(rgb: np.ndarray, min_eyes: float = 14.0, det=None) -> list:
    """Caras de una imagen RGB 0..1 (o uint8) como 5 puntos (ojos, nariz, comisuras) en sus píxeles, con YuNet.
    `det`: un detector propio (creado en el hilo principal) si se llama desde un hilo suelto."""
    det = _detector("yunet") if det is None else det
    if det is False:
        return []
    h, w = rgb.shape[:2]
    s = min(1.0, 1600 / max(h, w))
    a = rgb[..., :3]
    a8 = a if a.dtype == np.uint8 else (np.clip(a, 0, 1) * 255).astype(np.uint8)
    small = cv2.resize(a8, (max(1, int(w * s)), max(1, int(h * s))), interpolation=cv2.INTER_AREA) if s < 1 else a8
    bgr = np.ascontiguousarray(small[..., ::-1])
    det.setInputSize((bgr.shape[1], bgr.shape[0]))
    _, found = det.detect(bgr)
    pts = []
    for f in (found if found is not None else []):
        lm = (np.asarray(f[4:14], np.float32).reshape(5, 2) / s)
        if f[14] >= 0.75 and np.linalg.norm(lm[0] - lm[1]) >= min_eyes:
            pts.append(lm)
    return pts


_SHARED_YUNET = {"det": None, "lock": threading.Lock()}


def face_points_shared(rgb: np.ndarray) -> list:
    """`face_points` desde cualquier hilo (zoom, render de Studio, exportar): un solo YuNet con cerrojo,
    guardado en `_KEEP` para que no se destruya al acabar el hilo que lo creó."""
    with _SHARED_YUNET["lock"]:
        if _SHARED_YUNET["det"] is None:
            d = _make_yunet()
            _KEEP.append(d)
            _SHARED_YUNET["det"] = d
        det = _SHARED_YUNET["det"]
        return [] if det is False else face_points(rgb, det=det)


def faces_raw_shared(rgb: np.ndarray, min_score: float = 0.75) -> np.ndarray:
    """Caras de YuNet sin procesar (N x 15: caja, 5 puntos, confianza) en los píxeles de `rgb`, desde cualquier
    hilo (el mismo YuNet compartido que `face_points_shared`). Es lo que piden `eyes.*` para el FaceLandmarker."""
    h, w = rgb.shape[:2]
    s = min(1.0, 1600 / max(h, w))
    a = rgb[..., :3]
    a8 = a if a.dtype == np.uint8 else (np.clip(a, 0, 1) * 255).astype(np.uint8)
    small = cv2.resize(a8, (max(1, int(w * s)), max(1, int(h * s))), interpolation=cv2.INTER_AREA) if s < 1 else a8
    bgr = np.ascontiguousarray(small[..., ::-1])
    with _SHARED_YUNET["lock"]:
        if _SHARED_YUNET["det"] is None:
            d = _make_yunet()
            _KEEP.append(d)
            _SHARED_YUNET["det"] = d
        det = _SHARED_YUNET["det"]
        if det is False:
            return np.zeros((0, 15), np.float32)
        det.setInputSize((bgr.shape[1], bgr.shape[0]))
        _, found = det.detect(bgr)
    if found is None or not len(found):
        return np.zeros((0, 15), np.float32)
    found = np.asarray(found, np.float32)
    found = found[found[:, 14] >= min_score].copy()
    found[:, :14] /= s
    return found


def enhance_photo(img: np.ndarray, opts: dict, progress=None, cancel=None) -> np.ndarray:
    """Aplica «Mejorar con IA» al revelado (RGB 0..1). Sin modelos descargados devuelve lo que pueda (o igual)."""
    import fx_engine as FX
    return FX.enhance(img, opts, faces_fn=face_points_shared, progress=progress, cancel=cancel)


# ------------------------------------------------------------------ revelado

def _nlm(ch: np.ndarray, h: float, search: int) -> np.ndarray:
    u = (np.clip(ch, 0, 1) * 65535).astype(np.uint16)
    d = gpu.run("ruido", lambda: gpu.nlm(u, h * 257, search), lambda: _nlm_cpu(u, h, search), u.size)
    return d.astype(np.float32) / 65535.0


def _nlm_cpu(u: np.ndarray, h: float, search: int) -> np.ndarray:
    return cv2.fastNlMeansDenoising(u, h=[h * 257], templateWindowSize=7, searchWindowSize=search, normType=cv2.NORM_L1)


def _nlm_test():
    u = (gpu.sample(ch=1) * 65535).astype(np.uint16)
    return lambda: gpu.nlm(u, 771.0, 15) / 65535.0, lambda: _nlm_cpu(u, 3.0, 15) / 65535.0


gpu.register("ruido", _nlm_test)


def _gf(p: np.ndarray, guide: np.ndarray, r: float, eps: float) -> np.ndarray:
    """Filtro guiado (He et al.) con ventanas gaussianas: suaviza `p` siguiendo los bordes de `guide`."""
    G = lambda x: cv2.GaussianBlur(x, (0, 0), r)  # noqa: E731
    mg, mp = G(guide), G(p)
    a = (G(guide * p) - mg * mp) / (np.maximum(G(guide * guide) - mg * mg, 0) + eps)
    b = mp - a * mg
    return G(a) * guide + G(b)


def denoise_ycc(ycc: np.ndarray, hl: float, hc: float, keep_color: bool = False) -> np.ndarray:
    """Reducción de ruido en dos escalas (modifica el croma de `ycc` y devuelve la luminancia limpia).

    - Color: NLM a media resolución y, encima, un filtro guiado por la luminancia de radio grande: quita
      las manchas de color (moradas/verdes) de baja frecuencia sin desteñir los bordes.
    - Luminancia: NLM a resolución completa (grano fino) y otra pasada a media resolución que limpia el
      grano grueso, que es el que da aspecto «sucio» aunque el ruido fino sea bajo.
    `keep_color` («Como la cámara»): el filtro del color, corto; el largo apaga los colores de lo pequeño.
    """
    y0 = ycc[..., 0]
    h, w = y0.shape
    hw = (w // 2, h // 2)
    y_half = cv2.resize(y0, hw, interpolation=cv2.INTER_AREA)
    r_c, eps = (3.0, 1e-3) if keep_color else (max(3.0, 0.0035 * max(hw)), 4e-3)
    for i in (1, 2):
        c = cv2.resize(ycc[..., i], hw, interpolation=cv2.INTER_AREA)
        c = _nlm(c, hc, 15)
        c = _gf(c, y_half, r_c, eps)
        ycc[..., i] = cv2.resize(c, (w, h), interpolation=cv2.INTER_CUBIC)
    if hl < 1.2:
        return y0.copy()
    y = _nlm(y0, hl, 15)
    # grano grueso: se sustituye la banda media de `y` por su versión limpia a media resolución
    d = cv2.resize(y, hw, interpolation=cv2.INTER_AREA)
    d_clean = _nlm(d, 0.55 * hl, 11)
    band = cv2.resize(d_clean - d, (w, h), interpolation=cv2.INTER_CUBIC)
    # un poco del grano más fino del original (1 px): textura orgánica, como película; sin él la piel queda cerosa
    fine = y0 - cv2.GaussianBlur(y0, (0, 0), 0.8)
    return np.clip(y + band + 0.22 * fine, 0, 1).astype(np.float32)


def sharpen_edges(y: np.ndarray, amount: float, hl: float) -> np.ndarray:
    """Nitidez solo en bordes reales (no en el grano) y más suave cuanto más ruido hay."""
    y = np.ascontiguousarray(y, dtype=np.float32)
    if amount <= 0:
        return y
    return gpu.run("nitidez", lambda: _sharpen_gpu(y, amount, hl), lambda: _sharpen_cpu(y, amount, hl), y.size)


def _sharpen_gpu(y, amount, hl) -> np.ndarray:
    u = cv2.UMat(y)
    blur = cv2.GaussianBlur(u, (0, 0), 1.2)
    unit = lambda x: cv2.threshold(cv2.threshold(x, 0, 0, cv2.THRESH_TOZERO)[1], 1, 1, cv2.THRESH_TRUNC)[1]  # noqa: E731
    thr = max(0.01, 3.0 * hl / 255.0)
    edges = unit(cv2.addWeighted(cv2.magnitude(cv2.Sobel(blur, cv2.CV_32F, 1, 0), cv2.Sobel(blur, cv2.CV_32F, 0, 1)), 1 / (4 * thr), blur, 0, -0.5))
    light = unit(cv2.addWeighted(u, 4.0, u, 0, -0.32))
    return cv2.add(u, cv2.multiply(cv2.multiply(cv2.subtract(u, blur), edges), light, scale=amount / (1 + hl / 4.0))).get()


def _sharpen_cpu(y, amount, hl) -> np.ndarray:
    blur = cv2.GaussianBlur(y, (0, 0), 1.2)
    det = y - blur
    gx = cv2.Sobel(blur, cv2.CV_32F, 1, 0)
    gy = cv2.Sobel(blur, cv2.CV_32F, 0, 1)
    thr = max(0.01, 3.0 * hl / 255.0)
    edges = np.clip(np.hypot(gx, gy) / (4 * thr) - 0.5, 0, 1)
    k = amount / (1 + hl / 4.0)
    return y + det * k * edges * np.clip((y - 0.08) / 0.25, 0, 1)


gpu.register("nitidez", lambda: (lambda a: (lambda: _sharpen_gpu(a, 0.8, 2.0), lambda: _sharpen_cpu(a, 0.8, 2.0)))(gpu.sample(ch=1)))

SKIN_CR, SKIN_CB = 0.585, 0.435  # tono de piel natural en YCrCb (0..1), medio entre pieles claras y oscuras


def skin_mask(ycc: np.ndarray) -> np.ndarray:
    """Probabilidad de piel por color (elipse en Cr/Cb), suavizada. Incluye pieles algo magentas/moradas."""
    cr, cb = ycc[..., 1] - SKIN_CR, ycc[..., 2] - SKIN_CB
    d = (cr / 0.065) ** 2 + (cb / 0.075) ** 2
    m = np.clip(1.5 - d, 0, 1) * np.clip((ycc[..., 0] - 0.12) / 0.15, 0, 1)
    return cv2.resize(_skin_small(m.astype(np.float32)), (m.shape[1], m.shape[0]), interpolation=cv2.INTER_LINEAR)


def _skin_small(m: np.ndarray) -> np.ndarray:
    return cv2.GaussianBlur(cv2.resize(m, None, fx=0.125, fy=0.125, interpolation=cv2.INTER_AREA), (0, 0), 2)


_LEVELS_CL = """
float level(float y, float blk, float k) { y = clamp((clamp(y, 0.0f, 1.0f) - blk) / (1 - blk), 0.0f, 1.0f); return y * (1 - k) + (y * y * (3 - 2 * y)) * k; }
"""
_SKIN = gpu.Program(_LEVELS_CL + """
__kernel void f(__global const float *a, __global float *o, float blk, float k) {
    size_t i = get_global_id(0) - get_global_offset(0);
    float3 c = vload3(i, a);
    float r = (c.y - 0.585f) / 0.065f, b = (c.z - 0.435f) / 0.075f;
    float m = clamp(1.5f - (r * r + b * b), 0.0f, 1.0f) * clamp((level(c.x, blk, k) - 0.12f) / 0.15f, 0.0f, 1.0f);
    vstore3((float3)(m, 0, 0), i, o);
}""")
_MIX = gpu.Program(_LEVELS_CL + """
__kernel void f(__global const float *a, __global float *o, float blk, float k, float sat, int cam, __global const float *s, int sw, int sh, int w, int h) {
    size_t g = get_global_id(0), i = g - get_global_offset(0);
    float3 c = vload3(i, a);
    float x = ((int)(g % w) + 0.5f) * ((float)sw / w) - 0.5f, y = ((int)(g / w) + 0.5f) * ((float)sh / h) - 0.5f;
    x = clamp(x, 0.0f, sw - 1.0f); y = clamp(y, 0.0f, sh - 1.0f);
    int x0 = (int)x, y0 = (int)y, x1 = min(x0 + 1, sw - 1), y1 = min(y0 + 1, sh - 1);
    float skin = mix(mix(s[y0 * sw + x0], s[y0 * sw + x1], x - x0), mix(s[y1 * sw + x0], s[y1 * sw + x1], x - x0), y - y0);
    float l = level(c.x, blk, k), q = sat > 1 ? sat - (sat - 1) * 0.7f * skin : sat;
    float r = 0.5f + (c.y - 0.5f) * q, b = 0.5f + (c.z - 0.5f) * q;
    if (!cam) {
        if (r > 0.585f) r += (0.585f - r) * 0.25f * skin;
        if (b > 0.435f) b += (0.435f - b) * 0.30f * skin;
    }
    r -= 0.5f; b -= 0.5f;
    vstore3(clamp((float3)(l + 1.403f * r, l - 0.714f * r - 0.344f * b, l + 1.773f * b), 0.0f, 1.0f), i, o);
}""")


def _mix_gpu(ycc, blk, k, sat, cam) -> np.ndarray:
    h, w = ycc.shape[:2]
    small = _skin_small(cv2.extractChannel(_SKIN.rows(ycc, [float(blk), float(k)]), 0))
    return _MIX.rows(ycc, [float(blk), float(k), float(sat), int(cam), small, small.shape[1], small.shape[0], w, h])


def _mix_cpu(ycc, blk, k, sat, cam) -> np.ndarray:
    """Negros, contraste, saturación y tonos de piel, y a RGB (modifica `ycc`)."""
    y = ycc[..., 0]
    # la curva base filmic ya da contraste: el de los presets (pensado para la curva plana antigua) se modera
    y = np.clip((np.clip(y, 0, 1) - blk) / (1 - blk), 0, 1)
    y = y * (1 - k) + (y * y * (3 - 2 * y)) * k
    ycc[..., 0] = y
    skin = skin_mask(ycc)
    for i in (1, 2):
        # la piel no se satura como el resto (los focos de colores la vuelven magenta o morada)
        k_sat = sat - (sat - 1.0) * 0.7 * skin if sat > 1 else sat
        ycc[..., i] = 0.5 + (ycc[..., i] - 0.5) * k_sat
    # tonos de piel limpios: lo que se sale del tono natural hacia magenta/morado se acerca a él
    if not cam:  # el color de la cámara ya trae la piel en su sitio
        ycc[..., 1] += (SKIN_CR - ycc[..., 1]) * 0.25 * skin * (ycc[..., 1] > SKIN_CR)
        ycc[..., 2] += (SKIN_CB - ycc[..., 2]) * 0.30 * skin * (ycc[..., 2] > SKIN_CB)
    return np.clip(cv2.cvtColor(ycc, cv2.COLOR_YCrCb2RGB), 0, 1)


def _mix_test():
    a = cv2.cvtColor(gpu.sample(), cv2.COLOR_RGB2YCrCb)
    return lambda: _mix_gpu(a, 0.02, 0.1, 1.1, False), lambda: _mix_cpu(a.copy(), 0.02, 0.1, 1.1, False)


gpu.register("mezcla", _mix_test)


_SIZES: dict = {}


def full_size(path: str) -> tuple[int, int]:
    """(ancho, alto) de la foto a resolución completa y ya orientada, sin revelarla (con caché)."""
    if path in _SIZES:
        return _SIZES[path]
    w = h = 0
    try:
        if path in PREVIEW_ONLY:
            x = _raw_preview(path, False)
            h, w = x.shape[:2] if x is not None else (0, 0)
        elif is_raw(path) and rawpy is not None:
            with rawpy.imread(_DNG_OF.get(path, path)) as r:
                s = r.sizes
                w, h = s.width, s.height
                if s.flip in (5, 6):
                    w, h = h, w
        else:
            with Image.open(path) as im:
                w, h = im.size
                if (im.getexif() or {}).get(0x0112) in (5, 6, 7, 8):
                    w, h = h, w
    except Exception:
        pass
    _SIZES[path] = (w, h)
    return w, h


def load_full(ph: Photo) -> np.ndarray:
    return load_linear(ph.path, half=False, rebuild_highlights=ph.clipped > 0.002)


def load_dev(ph: Photo, st: Settings, half: bool = False) -> np.ndarray:
    """Lo que hay que dar a `develop_lin`: con «Como la cámara» la escena sin la tabla del perfil; si no, lo de siempre."""
    import camera_look
    return load_linear(ph.path, half=half, rebuild_highlights=ph.clipped > 0.002, scene=camera_look.model_for(ph, st) is not None)


def develop(ph: Photo, st: Settings) -> np.ndarray:
    """Revelado a resolución completa: exposición, grano, contraste, nitidez, estilo y giro. RGB 0..1."""
    return np.clip(rotate(develop_lin(load_dev(ph, st), ph, st, whole=True), ph.angle), 0, 1)


def develop_lin(lin: np.ndarray, ph: Photo, st: Settings, color_stats: dict | None = None, zone=None,
                whole: bool = False) -> np.ndarray:
    """El revelado de Events sobre una imagen lineal (entera o una zona), SIN girar. Todo es local salvo los
    ajustes de sesión, que llegan en `st`: por eso sirve también para el detalle al 100 % de una zona (`zone`, dónde cae:
    `event_presets.zone_of`). `whole`: es la foto entera (la nitidez de los rasgos necesita ver a la gente)."""
    sty = dict(styles.BASE, **(ph.live_style or st.style or {}))
    import camera_look
    cam = camera_look.model_for(ph, st)
    ev = ph.ev
    if cam:  # «Como la cámara»: su luz y su curva; del tipo de sesión queda solo lo que cambia sobre el neutro
        e = camera_look.exposure(ph, st, cam)
        g = camera_look.render(lin, camera_look.profile_of(ph.path), cam, e)
        c = st.style["cam"]
        extra = float(sty["contrast"]) - float(c["cal"]) if "cal" in c else 0.0
        sty.update(contrast=float(c.get("contrast", styles.BASE["contrast"])) - styles.BASE["contrast"] + extra, black=max(0.0, float(sty["black"]) - styles.BASE["black"]),
                   saturation=float(sty["saturation"]) / styles.BASE["saturation"], lut=None, chroma=1.0)
    else:
        g = tone(lin, ph.ev + float(sty["ev_bias"]))
    del lin
    mult = NR_LEVELS[st.nr] * float(sty["nr"])
    # grano: según el ruido MEDIDO en la foto (a resolución completa ≈ el doble que en la de análisis,
    # y corregido por la diferencia de exposición). Si no hay medida, por ISO y exposición.
    # (half_size de LibRaw toma un píxel por celda, no promedia: el ruido medido ya es el de resolución completa)
    scale = 2 ** (ev - ph.ev_auto) * 255
    hd = 0.0
    if cam and ph.noise_y > 0:
        ny, nc, nd = camera_look.noise(ph, st, e)
        hd = float(np.clip(1.15 * nd * 255, 0.6, 12.0)) * mult       # las sombras, que esta curva abre
        hl = float(np.clip(1.3 * ny * 255, 0.6, 12.0)) * mult
        hc = float(np.clip(max(2.4 * hl, 1.8 * nc * 255 * mult), 1.0, 16.0))
    elif ph.noise_y > 0:
        hl = float(np.clip(0.8 * ph.noise_y * scale, 0.6, 12.0)) * mult
        hc = float(np.clip(max(2.4 * hl, 1.8 * ph.noise_c * scale * mult), 1.0, 16.0))
    else:
        hl = (0.8 + 0.35 * (math.log2(max(ph.iso, 100) / 100) + max(ev, 0))) * mult
        hc = min(2.8 * hl, 14.0)
    ycc = cv2.cvtColor(g, cv2.COLOR_RGB2YCrCb)
    del g
    y0 = ycc[..., 0].copy()
    y = denoise_ycc(ycc, max(hl, hd), hc, bool(cam))
    if hd > hl:                     # se limpia lo que piden las sombras; de los medios a las luces, solo lo que piden ellos
        keep = np.clip((y - 0.30) / 0.20, 0, 1) * (1 - hl / hd)
        y = y * (1 - keep) + y0 * keep
        del keep
    # textura fina devuelta solo en zonas claras, y menos cuanto más ruido (si no, vuelve el grano)
    m = np.clip((y - 0.25) / 0.35, 0, 1) * 0.22 * (1 - np.clip((hl - 2.5) / 5.0, 0, 1))
    y = y * (1 - m) + y0 * m
    del y0
    y = sharpen_edges(y, float(sty["sharpen"]), hl)
    ycc[..., 0] = y
    del y
    mix = (float(sty["black"]) * 0.6, float(sty["contrast"]) * 0.6, float(sty["saturation"]), bool(cam))
    out = gpu.run("mezcla", lambda: _mix_gpu(ycc, *mix), lambda: _mix_cpu(ycc, *mix), ycc.size // 3)
    del ycc
    out = styles.apply_color(out, sty, color_stats)
    if sty.get("cube"):
        k = float(sty.get("cube_strength", 1.0)) if ph.lut_strength is None else float(ph.lut_strength)
        out = luts.apply(out, sty["cube"], k)
    look = photo_look(ph, st)
    before = out
    out = apply_look(out, look, zone, ph.dhash & 0xFFFFFFFF)
    if whole and st.feature_sharp:
        import people_look
        out = people_look.finish(before, out, look not in ("", "Natural"), ph.path + "#rasgos")
    del before
    if sty.get("grain_s"):  # «Grano» de los ajustes de la sesión (barra derecha de Events): el grano común
        import night_fx as NF
        out = NF.studio_classic(out, float(sty["grain_s"]), seed=ph.dhash & 0xFFFFFFFF)
    if sty.get("bw"):
        bws = photo_bw_style(ph, st)
        if bws != BW_NONE:
            out = bw_editorial(out, seed=ph.dhash & 0xFFFFFFFF, style=bws)
    return np.clip(out, 0, 1)


BW_NONE = "Sin B/N"  # valor por foto: esta foto no tiene versión en blanco y negro
_BW = dict(mix=(0.42, 0.46, 0.12), local=0.35, sharp=0.25, s=0.55, gamma=1.0, black=0.02, white=0.975,
           grain=0.010, grain_size=1.0, vignette=0.0, tone_sh=(0, 0, 0), tone_hi=(0, 0, 0))
BW_STYLES: dict[str, dict] = {
    "Editorial": dict(_BW),
    "Alto contraste": dict(_BW, mix=(0.45, 0.45, 0.10), local=0.55, s=0.9, gamma=1.05, black=0.0, white=1.0,
                           grain=0.006),
    "Suave mate": dict(_BW, mix=(0.38, 0.48, 0.14), local=0.15, s=0.2, gamma=0.95, black=0.09, white=0.94,
                       grain=0.008),
    "Película clásica": dict(_BW, mix=(0.40, 0.48, 0.12), local=0.3, s=0.65, black=0.03, white=0.97, grain=0.020,
                             grain_size=1.6),
    "Filtro rojo": dict(_BW, mix=(0.75, 0.25, 0.0), s=0.6, grain=0.012),
    "Filtro verde": dict(_BW, mix=(0.20, 0.70, 0.10), s=0.5),
    "Clave alta": dict(_BW, gamma=0.75, local=0.2, s=0.3, black=0.05, white=1.0, grain=0.006),
    "Noir": dict(_BW, gamma=1.35, s=0.85, local=0.45, black=0.0, white=0.96, vignette=0.35, grain=0.015),
    "Selenio": dict(_BW, tone_sh=(-0.010, -0.004, 0.020), tone_hi=(0.006, 0.004, 0.0)),
    "Sepia": dict(_BW, s=0.5, black=0.04, tone_sh=(0.035, 0.012, -0.025), tone_hi=(0.045, 0.022, -0.030)),
}


def bw_editorial(rgb: np.ndarray, seed: int = 0, style: str = "Editorial") -> np.ndarray:
    """Blanco y negro a partir del revelado en color (RGB 0..1, sRGB), en uno de los `BW_STYLES`.

    Todos comparten la misma receta, con distintos parámetros:
    - Mezcla de canales (como los filtros de color en B/N: rojo aclara la piel y oscurece cielos; verde al revés).
    - Contraste local de radio grande (volumen sin halos) y nitidez fina.
    - Clave (gamma) y curva en S; puntos negro y blanco (negros levantados = mate).
    - Grano de luminancia, más en medios tonos; viñeta opcional; virado opcional (selenio, sepia).
    Devuelve RGB 0..1 (neutro salvo en los estilos virados).
    """
    p = BW_STYLES.get(style) or BW_STYLES["Editorial"]
    h, w = rgb.shape[:2]
    lin = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    mr, mg, mb = p["mix"]
    y = mr * lin[..., 0] + mg * lin[..., 1] + mb * lin[..., 2]
    y = np.where(y <= 0.0031308, 12.92 * y, 1.055 * np.power(np.maximum(y, 1e-9), 1 / 2.4) - 0.055)
    y = np.clip(y, 0, 1).astype(np.float32)
    if p["gamma"] != 1.0:
        y = np.power(y, p["gamma"]).astype(np.float32)
    mid = 1 - np.abs(y - 0.5) * 2
    if p["local"]:
        base = cv2.GaussianBlur(y, (0, 0), max(4.0, 0.012 * max(h, w)))
        y = y + (y - base) * p["local"] * np.clip(mid * 1.6, 0, 1)
    if p["sharp"]:
        y = y + (y - cv2.GaussianBlur(y, (0, 0), 1.0)) * p["sharp"]
    y = np.clip(y, 0, 1)
    y = (1 - p["s"]) * y + p["s"] * (y * y * (3 - 2 * y))
    y = p["black"] + (p["white"] - p["black"]) * y
    if p["vignette"]:
        yy, xx = np.ogrid[0:h, 0:w]
        r = np.hypot((xx - w / 2) / (w / 2), (yy - h / 2) / (h / 2)) / math.sqrt(2)
        y = y * (1 - p["vignette"] * np.clip((r - 0.35) / 0.65, 0, 1) ** 2)
    if p["grain"]:  # el grano común (night_fx), el mismo de siempre
        import night_fx as NF
        y = NF.bw_classic(y, p["grain"], p["grain_size"], mid, seed)
    y = np.clip(y, 0, 1).astype(np.float32)
    out = np.repeat(y[..., None], 3, axis=2)
    if any(p["tone_sh"]) or any(p["tone_hi"]):
        sh = ((1 - y) ** 2)[..., None] * np.array(p["tone_sh"], np.float32) * 4
        hi = (y ** 2)[..., None] * np.array(p["tone_hi"], np.float32) * 4
        out = np.clip(out + (sh + hi) * (y * (1 - y))[..., None] * 4, 0, 1)
    return out


_LK = dict(warm=0.0, tint=0.0, sat=1.0, contrast=0.0, fade=0.0, sh=(0.0, 0.0), hi=(0.0, 0.0), bright=0.0)
COLOR_LOOKS: dict[str, dict] = {
    "Natural": dict(_LK),
    "Cálido": dict(_LK, warm=5.0, tint=1.0, sat=1.03),
    "Frío": dict(_LK, warm=-5.0, tint=-0.5, sat=0.97),
    "Vivo": dict(_LK, sat=1.22, contrast=0.18),
    "Suave": dict(_LK, sat=0.92, contrast=-0.18, fade=0.02, bright=0.02),
    "Mate": dict(_LK, sat=0.88, contrast=-0.08, fade=0.07),
    "Cinematográfico": dict(_LK, contrast=0.12, sh=(-4.0, -7.0), hi=(3.0, 7.0), sat=0.95),
    "Película": dict(_LK, fade=0.045, sat=0.9, hi=(1.5, 5.0), contrast=0.05),
    "Dorado": dict(_LK, warm=8.0, tint=2.0, hi=(2.0, 6.0), sat=1.05),
    "Noche azul": dict(_LK, warm=-3.0, sh=(1.0, -9.0), contrast=0.1, sat=1.05),
}


def apply_look(rgb01: np.ndarray, name: str, zone=None, seed: int = 0) -> np.ndarray:
    """Look de color sobre la imagen ya revelada (sRGB 0..1), en Lab: calidez/matiz, saturación, contraste,
    desvaído (negros levantados), tono en sombras y luces. «Natural» no cambia nada. Un preset de eventos
    («preset:…») es un look más: lo pone `event_presets`."""
    if name and name.startswith("preset:"):
        import event_presets
        return event_presets.apply(rgb01, name, zone, seed)
    p = COLOR_LOOKS.get(name)
    if not p or p == _LK:
        return rgb01
    lab = cv2.cvtColor(np.ascontiguousarray(np.clip(rgb01, 0, 1), dtype=np.float32), cv2.COLOR_RGB2Lab)
    L = lab[..., 0] / 100.0
    if p["contrast"]:
        L = L + (L * L * (3 - 2 * L) - L) * p["contrast"] * 2
    if p["bright"]:
        L = L + p["bright"] * (1 - L)
    if p["fade"]:
        L = p["fade"] + (1 - p["fade"]) * L
    L = np.clip(L, 0, 1)
    w_sh = (1 - L) ** 2
    w_hi = L ** 2
    lab[..., 1] = lab[..., 1] * p["sat"] + p["tint"] + w_sh * p["sh"][0] + w_hi * p["hi"][0]
    lab[..., 2] = lab[..., 2] * p["sat"] + p["warm"] + w_sh * p["sh"][1] + w_hi * p["hi"][1]
    lab[..., 0] = L * 100
    return np.clip(cv2.cvtColor(lab, cv2.COLOR_Lab2RGB), 0, 1)


def _mono_look(name: str) -> bool:
    if not name.startswith("preset:"):
        return False
    import event_presets
    return event_presets.look_is_mono(name)


def photo_look(ph: "Photo", st: "Settings") -> str:
    """Look de color de esta foto: el suyo si se eligió a mano, si no el de la sesión."""
    return ph.look or st.look or "Natural"


def photo_bw_style(ph: "Photo", st: "Settings") -> str:
    """Estilo de B/N de esta foto: el suyo si se eligió a mano, si no el de la sesión. `BW_NONE` = sin B/N."""
    return ph.bw_style or st.bw_style or "Editorial"


def _tag(ratio: str) -> str:
    return ratio.replace(":", "x")


def _rat(v):
    """Racional EXIF desde lo que dé exifread (Ratio o lista) o desde la caché de la sesión ("[1/2500]", "7/2")."""
    try:
        v = v[0] if isinstance(v, (list, tuple)) else v
        if hasattr(v, "num"):
            return TiffImagePlugin.IFDRational(int(v.num), int(v.den) or 1)
        if isinstance(v, str):
            v = v.strip("[] ").split(",")[0].strip()
            if "/" in v:
                a, b = v.split("/", 1)
                return TiffImagePlugin.IFDRational(int(a), int(b) or 1)
        return TiffImagePlugin.IFDRational(float(v))
    except Exception:
        return None


def _num(v) -> float | None:
    r = _rat(v)
    try:
        return float(r) if r is not None else None
    except (ZeroDivisionError, ValueError, TypeError):
        return None


def shot_info(ph: "Photo") -> dict:
    """Datos de la toma, ya en texto: cámara, objetivo, velocidad, apertura, ISO, focal y fecha y hora."""
    m = ph.meta or {}
    out = {}
    cam = " ".join(str(m[k]).strip() for k in ("make", "model") if m.get(k))
    if cam:
        out["camara"] = cam
    if m.get("lens"):
        out["objetivo"] = str(m["lens"]).strip()
    t = _num(m.get("exposure")) if m.get("exposure") is not None else None
    if t:
        out["velocidad"] = f"1/{round(1 / t)} s" if t < 0.4 else f"{t:g} s"
    f = _num(m.get("fnumber")) if m.get("fnumber") is not None else None
    if f:
        out["apertura"] = f"f/{f:g}"
    iso = ph.iso or m.get("iso")
    if iso:
        out["iso"] = f"ISO {iso}"
    fl = _num(m.get("focal")) if m.get("focal") is not None else None
    if fl:
        out["focal"] = f"{fl:g} mm"
    when = ph.when
    if when is None and m.get("date"):
        try:
            when = dt.datetime.strptime(str(m["date"]), "%Y:%m:%d %H:%M:%S")
        except ValueError:
            when = None
    if when:
        out["fecha"] = f"{when:%d/%m/%Y}"
        out["hora"] = f"{when:%H:%M:%S}"
    return out


def build_exif(ph: Photo, version: str = "") -> bytes:
    """EXIF básico (cámara, objetivo, exposición, fecha) para los JPG exportados. Orientación ya aplicada."""
    m = ph.meta
    ex = Image.Exif()
    if not m and not is_raw(ph.path):
        try:
            with Image.open(ph.path) as src:
                ex = src.getexif()
        except Exception:
            pass
    else:
        for tag, key in [(0x010F, "make"), (0x0110, "model"), (0x013B, "artist"), (0x8298, "copyright")]:
            if key in m:
                ex[tag] = str(m[key]).strip()
        e = ex.get_ifd(0x8769)
        if "date" in m:
            e[0x9003] = e[0x9004] = str(m["date"])
        if "iso" in m:
            e[0x8827] = int(m["iso"])
        for tag, key in [(0x829A, "exposure"), (0x829D, "fnumber"), (0x920A, "focal")]:
            r = _rat(m[key]) if key in m else None
            if r is not None:
                e[tag] = r
        if "lens" in m:
            e[0xA434] = str(m["lens"]).strip()
    ex[0x0112] = 1
    ex[0x0131] = f"{SOFTWARE} {version}".strip()
    try:
        return ex.tobytes()
    except Exception:
        return b""


class FolderGone(OSError):
    """La carpeta de las fotos (o la de salida) ha desaparecido a mitad de exportar: disco externo desconectado,
    tarjeta sacada, carpeta movida. La exportación se para sin crear nada y sigue donde iba al volver a pulsar."""

    def __init__(self, path: str):
        super().__init__(errno.ENOENT, "Ya no está la carpeta", path)
        self.path = path


def need_session(work_dir: str) -> None:
    """La sesión se ha movido o su disco ya no está: guardar crearía su carpeta otra vez, vacía, y lo guardado se perdería ahí.
    `work_dir` = `<salida>/.phootflow`; la salida puede estar por crear, la carpeta que la contiene no."""
    out = os.path.dirname(os.path.abspath(work_dir))
    if not os.path.isdir(out) and not os.path.isdir(os.path.dirname(out)):
        raise FolderGone(os.path.dirname(out))


_GUARDS: list = []     # carpetas que tienen que seguir ahí mientras dura `export_many`


def _check_guards() -> None:
    for d in list(_GUARDS):
        if not os.path.isdir(d):
            raise FolderGone(d)


def _save(img: np.ndarray, path: str, quality: int, exif: bytes = b"") -> None:
    _check_guards()        # sin la carpeta, nada de volver a crearla con lo que se escribe después
    os.makedirs(os.path.dirname(path), exist_ok=True)
    kw = {"exif": exif} if exif else {}
    tmp = path + ".part"
    import jpeg_out
    try:
        jpeg_out.save(Image.fromarray((img * 255 + 0.5).astype(np.uint8)), tmp, quality=quality, subsampling=0,
                      optimize=True, icc_profile=_SRGB_ICC, **kw)
        os.replace(tmp, path)  # un corte a mitad nunca deja un JPG a medias
    except BaseException:
        try:                   # disco lleno o sin permiso: sin restos «.part» a medias en la entrega
            os.remove(tmp)
        except OSError:
            pass
        raise


BOKEH_NONE = "No"  # en la revisión: esta foto sin desenfocar el fondo aunque la sesión lo haga


def photo_bokeh(ph: Photo, st: Settings) -> int:
    """Cantidad (0..100) de desenfoque de fondo de la foto: la elegida en la revisión o, si no hay, la regla de
    la sesión, que solo vale para las de sujeto claro (retratos, parejas; no grupos grandes ni paisajes)."""
    import bokeh as BK
    if ph.bokeh:
        return 0 if ph.bokeh == BOKEH_NONE else BK.LEVELS.get(ph.bokeh, 0)
    if not st.bokeh or not BK.events_eligible(ph.objects, ph.face_boxes):
        return 0
    return BK.LEVELS.get(st.bokeh, 0)


def blur_fx(img: np.ndarray, ph: Photo, st: Settings, key: str = "") -> np.ndarray:
    """Desenfocar fondo y efecto velocidad de Events sobre el revelado (sin recortar)."""
    amt = photo_bokeh(ph, st)
    if not amt and not ph.speed:
        return img
    import bokeh as BK
    key = key or ph.path + "#events"
    try:
        if amt:
            img = BK.bokeh(img, amt, "auto", key)
        if ph.speed:
            sp = ph.speed
            img = BK.speed(img, float(sp.get("amount", 50)), sp.get("angle"), float(sp.get("trail", 50)), "auto", key)
    except Exception as e:  # sin el efecto antes que sin la foto
        print("blur_fx:", type(e).__name__, e)
    return img


RETOUCH_NONE, RETOUCH_ON = "no", "si"
PORTRAIT_MIN_FACE = 0.05  # ancho de la cara más grande (fracción del ancho) para que se note el retoque
# ojeras del retoque de retratos en lote (regulador «Ojeras» de la capa `portrait` de Edits); «Normal» = el de
# Edits (30), lo que hacía Events antes de poder elegirlo
UNDEREYE_LEVELS = {"No": 0, "Suave": 20, "Normal": 30, "Fuerte": 50}
UNDEREYE_DEFAULT = "Normal"


def photo_retouch(ph: Photo, st: Settings) -> bool:
    """¿Lleva esta foto el retoque de retrato? Lo elegido en la revisión manda; si no, la regla de la sesión:
    con caras y la más grande de al menos PORTRAIT_MIN_FACE del ancho (análisis antiguo sin cajas: con caras)."""
    if ph.retouch:
        return ph.retouch == RETOUCH_ON
    if not st.portrait or not ph.faces:
        return False
    return not ph.face_boxes or max(b[2] - b[0] for b in ph.face_boxes) >= PORTRAIT_MIN_FACE


def portrait_fx(img: np.ndarray, ph: Photo, st: Settings, key: str = "") -> np.ndarray:
    """Retoque de retrato de Edits (piel + retrato automático) sobre el revelado de Events: el mismo aspecto que
    el resto de la sesión, y llega a todos los formatos y al B/N."""
    if not photo_retouch(ph, st):
        return img
    try:
        import edits_engine as EE
        key = key or ph.path + "#events"
        amount = UNDEREYE_LEVELS.get(st.undereye, UNDEREYE_LEVELS[UNDEREYE_DEFAULT])
        if amount == EE.PORTRAIT_DEFAULTS["undereye"]:
            return EE.auto_portrait(img, key)
        # lo mismo que auto_portrait con otras ojeras
        img = EE.apply_skin(np.ascontiguousarray(img, dtype=np.float32), EE.new_layer("skin", **EE.AUTO_SKIN), key)
        return EE.apply_portrait(img, EE.new_layer("portrait", undereye=amount), key)
    except Exception as e:  # sin el retoque antes que sin la foto
        print("portrait_fx:", type(e).__name__, e)
        return img


def export(ph: Photo, st: Settings, out_dir: str, version: str = "") -> list[str]:
    """Revela la foto y guarda el formato sugerido más los formatos elegidos, en cada tamaño."""
    img = develop(ph, st)
    if ph.enhance:
        img = enhance_photo(img, ph.enhance)
    img = portrait_fx(img, ph, st)
    img = blur_fx(img, ph, st)
    exif = build_exif(ph, version) if st.keep_exif else b""
    H, W = img.shape[:2]
    wanted = [ph.best]
    if st.export_original_ratio and "Original" not in wanted:
        wanted.append("Original")
    wanted += [r for r in st.ratios if r in ph.crops and r not in wanted]
    written = []
    mono = _mono_look(photo_look(ph, st))   # un preset de B/N: se entrega en «Blanco y negro», como desde Studio
    for ratio in wanted:
        x0, y0, x1, y1 = ph.crops[ratio]
        c = img[int(round(y0 * H)):int(round(y1 * H)), int(round(x0 * W)):int(round(x1 * W))]
        if ratio == ph.best:
            written += save_delivery(c, out_dir, ph.name, mono, st, exif)
        else:
            written += save_sizes(c, os.path.join(out_dir, FORMATS_DIR, _tag(ratio)),
                                  f"{ph.name}_{_tag(ratio) if ratio != 'Original' else 'original'}", st, exif)
    if st.bw and not mono and not st.style.get("bw") and photo_bw_style(ph, st) != BW_NONE:  # B/N del formato sugerido
        x0, y0, x1, y1 = ph.crops[ph.best]
        c = img[int(round(y0 * H)):int(round(y1 * H)), int(round(x0 * W)):int(round(x1 * W))]
        del img
        bw = bw_editorial(c, seed=ph.dhash & 0xFFFFFFFF, style=photo_bw_style(ph, st))
        written += save_delivery(bw, out_dir, ph.name, True, st, exif, sharpen=False)
    return written


# Carpetas de salida: lo que se manda al cliente va en «Entrega» (Color y Blanco y negro, a tamaño de entrega
# y con el nombre de la foto, sin coletillas); los demás tamaños y los formatos extra quedan fuera de ella.
DELIVERY_DIR, COLOR_DIR, BW_DIR = "Entrega", "Color", "Blanco y negro"
FORMATS_DIR, SIZES_DIR = "Formatos", "Otros tamaños"
OUTPUT_DIRS = (DELIVERY_DIR, FORMATS_DIR, SIZES_DIR)


def delivery_size(sizes) -> str:
    """El tamaño que va en «Entrega»: el máximo si se exporta; si no, el primero elegido."""
    return "max" if "max" in sizes or not sizes else sizes[0]


def delivery_path(out_dir: str, name: str, size: str, bw: bool, sizes) -> str:
    """`Entrega/Color/<foto>.jpg` (o «Blanco y negro»); otros tamaños en `Otros tamaños/<n> px/Color/…`."""
    sub = BW_DIR if bw else COLOR_DIR
    if size == delivery_size(sizes):
        return os.path.join(out_dir, DELIVERY_DIR, sub, f"{name}.jpg")
    return os.path.join(out_dir, SIZES_DIR, f"{size} px", sub, f"{name}.jpg")


def save_delivery(c: np.ndarray, out_dir: str, name: str, bw: bool, st: Settings, exif: bytes = b"",
                  sharpen: bool = True) -> list[str]:
    """Guarda la versión de entrega (color o B/N) de una foto en cada tamaño elegido."""
    return save_sizes(c, "", "", st, exif, sharpen,
                      path_for=lambda size: delivery_path(out_dir, name, size, bw, st.sizes))


def save_sizes(c: np.ndarray, folder: str, stem: str, st: Settings, exif: bytes = b"",
               sharpen: bool = True, path_for=None) -> list[str]:
    """Guarda `c` en cada tamaño elegido como `<carpeta>/<stem>_<tamaño>.jpg` (1080 = ancho; nunca amplía).
    `path_for(tamaño)` da otra ruta en lugar de esa."""
    written = []
    for size in st.sizes:
        ch, cw = c.shape[:2]
        if size == "max":
            r = c
        else:
            px = SIZES[size]
            s = px / cw if size == "1080" else px / max(cw, ch)
            if s >= 1:
                continue  # no se amplía
            r = cv2.resize(c, (int(round(cw * s)), int(round(ch * s))), interpolation=cv2.INTER_AREA)
            if sharpen:
                r = np.clip(r + (r - cv2.GaussianBlur(r, (0, 0), 0.6)) * 0.35, 0, 1)
        p = path_for(size) if path_for else os.path.join(folder, f"{stem}_{size}.jpg")
        _save(np.clip(r, 0, 1), p, st.quality, exif)
        written.append(p)
    import free_export as FE
    FE.finish("events", written)          # versión gratuita (D-274, D-289): 2048 px; completo = sin cambios
    return written


_XMP_OWNER = re.compile(r"""(?:SidecarForExtension\s*(?:=\s*["']|>)\s*|RawFileName\s*(?:=\s*["']|>)[^"'<]*\.)(\w+)""")


CLIENT_KEYWORD = "Elegida por el cliente"


def _xmp_owner(path: str) -> str:
    """Extensión del RAW al que dice pertenecer un XMP («nef»), o "" si no lo dice o no se puede leer."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            m = _XMP_OWNER.search(f.read(4 << 20))
    except OSError:
        return ""
    return m.group(1).lower() if m else ""


def xmp_files(ph: Photo) -> list[str]:
    """Rutas (existan o no) de los XMP de la foto; la primera es donde lo escribe PhootFlow.

    Con el nombre repetido, cada RAW tiene el suyo (`DSC0001.ARW.xmp`). Un `DSC0001.xmp` que ya hubiera es de la que
    diga dentro; si no lo dice, de las dos."""
    stem, ext = os.path.splitext(ph.path)
    plain = stem + ".xmp"
    if not ph.same_name:
        return [plain]
    owner = _xmp_owner(plain)
    return [ph.path + ".xmp"] + ([plain] if owner in ("", ext[1:].lower()) else [])


def xmp_sidecar(ph: Photo, st: Settings) -> str:
    """XMP de Lightroom/Camera Raw con exposición, giro, recorte sugerido y reducción de ruido.

    Se escribe junto al RAW solo si no existe ya uno (nunca se pisa el trabajo hecho en Lightroom).
    Los descartes se marcan como rechazadas (Rating -1) y las favoritas con 5 estrellas, salvo que la foto tenga
    valoración en Studio (`ratings`): entonces sus estrellas, su rechazo y su etiqueta de color. Si el cliente la
    eligió (`ratings.client`, confirmado en la bandeja de COLLABORATION) lleva la palabra clave `CLIENT_KEYWORD`
    (`dc:subject`); los XMP que ya existen no se tocan. Devuelve la ruta, o "" si no se escribió.
    """
    if not is_raw(ph.path):
        return ""
    if any(os.path.exists(p) for p in xmp_files(ph)):
        return ""
    path = xmp_files(ph)[0]
    x0, y0, x1, y1 = ph.crops.get(ph.best, (0.0, 0.0, 1.0, 1.0))
    nr = {"Suave": 15, "Normal": 25, "Fuerte": 40}.get(st.nr, 25)
    boost = int(min(30, max(0.0, math.log2(max(ph.iso, 100) / 800)) * 8))
    has_crop = ph.best != "Original" or bool(ph.angle)
    import ratings as RT   # valoración única: si la foto tiene estrellas o marca en Studio, mandan
    rating = RT.xmp_rating(ph.path)
    rating = ((5 if ph.fav else 1) if ph.keep else -1) if rating is None else rating
    label = RT.xmp_label(ph.path)
    label = f'\n   xmp:Label="{label}"' if label else ""
    # lo que el cliente eligió (confirmado en la bandeja): una palabra clave, nunca estrellas ni color
    chosen = bool(RT.read(ph.path).get("client"))
    tail = (f'>\n   <dc:subject><rdf:Bag><rdf:li>{CLIENT_KEYWORD}</rdf:li></rdf:Bag></dc:subject>\n'
            f'  </rdf:Description>' if chosen else "/>")
    dc = '\n    xmlns:dc="http://purl.org/dc/elements/1.1/"' if chosen else ""
    body = f"""<x:xmpmeta xmlns:x="adobe:ns:meta/" x:xmptk="{SOFTWARE}">
 <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
  <rdf:Description rdf:about=""
    xmlns:xmp="http://ns.adobe.com/xap/1.0/"
    xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/"{dc}
   xmp:CreatorTool="{SOFTWARE}"
   xmp:Rating="{rating}"{label}
   crs:Version="15.0"
   crs:ProcessVersion="11.0"
   crs:HasSettings="True"
   crs:WhiteBalance="As Shot"
   crs:Exposure2012="{ph.ev:+.2f}"
   crs:Highlights2012="-30"
   crs:Shadows2012="+15"
   crs:LuminanceSmoothing="{min(80, nr + boost)}"
   crs:ColorNoiseReduction="{min(60, 25 + boost)}"
   crs:HasCrop="{has_crop}"
   crs:CropTop="{y0:.6f}"
   crs:CropLeft="{x0:.6f}"
   crs:CropBottom="{y1:.6f}"
   crs:CropRight="{x1:.6f}"
   crs:CropAngle="{-ph.angle:.2f}"
   crs:CropConstrainToWarp="0"{tail}
 </rdf:RDF>
</x:xmpmeta>
"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(body)
    return path


# ------------------------------------------------------------- sesiones grandes: caché y reanudación

_CACHE_SKIP = {"thumb", "preview", "keep", "reason", "reviewed", "same_name", "live", "live_style", "hand", "kept"}
_CACHE_FROM_FOLDER = {"path", "name", "extras"}  # lo dice la carpeta, no la caché


def _sig(ph: Photo, st: Settings) -> str:
    try:
        stt = os.stat(ph.path)
        base = f"{os.path.basename(ph.path)}|{stt.st_size}|{stt.st_mtime_ns}|{st.straighten}|{st.ev_comp:.2f}|v5"
    except OSError:
        return ""
    return hashlib.sha1(base.encode()).hexdigest()[:16]


_JOURNAL = "analisis.parcial.jsonl"  # lo analizado desde el último analisis.json completo (una línea por foto)
_journaled: dict[str, set[str]] = {}  # carpeta de trabajo -> fotos que ya están en el diario o en analisis.json
_journal_lock = threading.Lock()


def _wd_key(work_dir: str) -> str:
    return os.path.normcase(os.path.abspath(work_dir))


def _names_in(folder: str) -> set[str]:
    """Nombres de una carpeta de una vez (con 10 000 fotos, un os.path.exists por foto se nota)."""
    try:
        return set(os.listdir(folder))
    except OSError:
        return set()


def _cache_row(ph: Photo, st: Settings) -> dict | None:
    sig = _sig(ph, st)
    if not sig:
        return None
    d = {k: v for k, v in ph.__dict__.items() if k not in _CACHE_SKIP}
    if "ev" in ph.hand:                 # aquí, lo que dio el análisis; lo puesto a mano va en revision.json
        d["ev"] = ph.ev_auto
    if "angle" in ph.hand:
        d["angle"] = ph.preview_angle
    if ph.people:
        import people
        d["people"] = people.seal(ph.people)      # los vectores de las caras, nunca en claro en el disco
    d["when"] = ph.when.isoformat() if ph.when else None
    d["meta"] = {k: str(v) if not isinstance(v, (int, float, str)) else v for k, v in ph.meta.items()}
    return {"sig": sig, "data": d}


def _write_thumb(ph: Photo, work_dir: str, have: set[str] | None) -> None:
    name = os.path.basename(ph.path) + ".thumb.jpg"
    if have is not None and name in have:
        return
    tp = os.path.join(work_dir, name)
    if have is None and os.path.exists(tp):
        return
    with open(tp, "wb") as f:
        f.write(ph.thumb)


def save_session(photos: list[Photo], st: Settings, work_dir: str, partial: bool = False) -> None:
    """Guarda el análisis (sin imágenes) para no repetirlo si se cierra el programa o se reanuda.
    `partial=True` (durante el análisis): solo añade al diario `analisis.parcial.jsonl` las fotos nuevas, sin
    reescribir analisis.json (con 10 000 fotos, reescribirlo cada 50 eran ~200 escrituras de ~45 MB). Sin
    `partial`, analisis.json completo y fuera el diario: es lo que leen los demás módulos."""
    need_session(work_dir)
    os.makedirs(work_dir, exist_ok=True)
    key = _wd_key(work_dir)
    jpath = os.path.join(work_dir, _JOURNAL)
    if partial:
        with _journal_lock:
            done = _journaled.setdefault(key, set())
            lines = []
            for ph in photos:
                name = os.path.basename(ph.path)
                if not ph.thumb or ph.error or name in done:
                    continue
                row = _cache_row(ph, st)
                if row is None:
                    continue
                _write_thumb(ph, work_dir, None)
                lines.append(json.dumps(dict(row, n=name)))
                done.add(name)
            if lines:
                with open(jpath, "a", encoding="utf-8") as f:
                    f.write("\n".join(lines) + "\n")
                    f.flush()
                    os.fsync(f.fileno())
        return
    have = _names_in(work_dir)
    rows = {}
    for ph in photos:
        if not ph.thumb or ph.error:
            continue
        row = _cache_row(ph, st)
        if row is None:
            continue
        rows[os.path.basename(ph.path)] = row
        _write_thumb(ph, work_dir, have)
    tmp = os.path.join(work_dir, "analisis.json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(json.dumps(rows))   # de una vez: `json.dump` a un archivo escribe trozo a trozo y es 10 veces más lento
        f.flush()
        os.fsync(f.fileno())  # un apagón justo después no deja el archivo a ceros
    with _journal_lock:
        os.replace(tmp, os.path.join(work_dir, "analisis.json"))
        try:
            os.remove(jpath)
        except OSError:
            pass
        _journaled[key] = set(rows)


def forget_saved(work_dir: str, name: str) -> None:
    """El archivo `name` es ahora otra foto: su análisis guardado ya no vale y el siguiente se guarda entero."""
    with _journal_lock:
        _journaled.get(_wd_key(work_dir), set()).discard(name)
    try:
        os.remove(os.path.join(work_dir, name + ".thumb.jpg"))
    except OSError:
        pass


def _read_journal(work_dir: str) -> dict:
    """Las filas del diario (la última de cada foto manda); una línea cortada por un cierre a medias se salta."""
    rows = {}
    try:
        with open(os.path.join(work_dir, _JOURNAL), encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                    rows[r.pop("n")] = r
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
    except OSError:
        pass
    return rows


CUSTOM_CROP = "Personalizado"  # recorte dibujado a mano en la revisión
_REVIEW_FIELDS = ("keep", "reviewed", "reason", "best", "look", "bw_style", "lut_strength", "enhance", "bokeh",
                  "speed", "retouch", "fav")


def has_saved_work(work_dir: str) -> bool:
    """¿Hay un trabajo guardado de esta sesión (análisis en caché) que se pueda recuperar sin analizar?"""
    return any(os.path.exists(os.path.join(work_dir, n)) for n in ("analisis.json", _JOURNAL))


def review_meta(work_dir: str) -> dict:
    """Dónde se quedó el trabajo: {"stage": analizada|revisando|exportada, "last": índice, "saved_at": fecha}."""
    try:
        with open(os.path.join(work_dir, "revision.json"), encoding="utf-8") as f:
            return dict(json.load(f).get("_meta") or {})
    except (OSError, ValueError, AttributeError):
        return {}


_REVIEW_LISTENERS: list = []


def on_review_saved(fn, add: bool = True) -> None:
    """`fn(photos, work_dir, fase)` en cada `save_review`: fase «before» (aún está en el disco la revisión anterior)
    y «after». Lo usa el historial por acciones para las marcas de Events; `add=False` lo quita."""
    if add and fn not in _REVIEW_LISTENERS:
        _REVIEW_LISTENERS.append(fn)
    elif not add and fn in _REVIEW_LISTENERS:
        _REVIEW_LISTENERS.remove(fn)


def review_row(ph: Photo) -> dict:
    """Lo decidido de una foto, como va en revision.json."""
    r = dict(ph.kept, **{k: getattr(ph, k) for k in _REVIEW_FIELDS})
    for k in ("ev", "angle"):           # solo si se han puesto a mano: lo automático se vuelve a calcular
        if k in ph.hand:
            r[k] = ph.hand[k]
    over = [k for k in ("best", "enhance") if ph.hand.get(k)]
    if over:
        r["hand"] = over
    if CUSTOM_CROP in ph.crops:
        r["crop"] = list(ph.crops[CUSTOM_CROP])
    live = {k: v for k, v in ph.live.items() if k != "out" or not (ph.reviewed and ph.keep)}
    if live:
        r["live"] = live
    return r


_REVIEW_KEYS = {*_REVIEW_FIELDS, "crop", "live", "ev", "angle", "hand"}
_REST: dict = {}        # {carpeta: (tamaño y fecha de revision.json, filas, _meta)}: lo último leído o escrito, para no releerlo


def _review_on_disk(work_dir: str) -> tuple[dict, dict]:
    """(filas, `_meta`) de la revisión guardada. Si está dañada se aparta: guardar encima borraría lo que se pueda rescatar."""
    path, key = os.path.join(work_dir, "revision.json"), _wd_key(work_dir)
    try:
        s = os.stat(path)
    except OSError:
        return {}, {}
    got = _REST.get(key)
    if got and got[0] == (s.st_size, s.st_mtime_ns):
        return got[1], got[2]
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        if not isinstance(d, dict):
            raise ValueError
    except ValueError:
        try:
            os.replace(path, os.path.join(work_dir, f"revision.dañado-{int(s.st_mtime)}.json"))
        except OSError:
            pass
        return {}, {}
    return {k: v for k, v in d.items() if k != "_meta"}, dict(d.get("_meta") or {})


def save_review(photos: list[Photo], work_dir: str, meta: dict | None = None, rows_of: dict | None = None) -> None:
    """Guarda lo decidido en la revisión (aprobar/rechazar, recorte, look, B/N) para seguir otro día.
    `meta`: dónde se quedó (etapa y última foto vista), para volver ahí al abrir la carpeta.
    `rows_of`: filas ya hechas {archivo: fila} que se guardan tal cual y mandan sobre `photos` (la carpeta en directo:
    solo lo decidido a mano, también de fotos que aún no se han analizado)."""
    need_session(work_dir)
    if rows_of is None:                 # lo de las fotos que hoy no están, no se leen o no se han llegado a analizar se queda
        rest, old = _review_on_disk(work_dir)
        meta = {**old, **(meta or {})}
    else:
        rest = {}
    rows = {**rest, "_meta": dict(meta or {}, saved_at=dt.datetime.now().isoformat(timespec="seconds"),
                          reviewed=sum(1 for p in photos if p.reviewed))}
    for ph in photos:
        if not ph.thumb or ph.error:
            continue
        rows[os.path.basename(ph.path)] = review_row(ph)
    rows.update(rows_of or {})
    _tell_review(photos, work_dir, "before")
    os.makedirs(work_dir, exist_ok=True)
    used = {r.get("look") for r in rows.values() if str(r.get("look") or "").startswith("preset:")}
    if used:
        import event_presets
        event_presets.remember(work_dir, used)
    tmp = os.path.join(work_dir, "revision.json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(json.dumps(rows, ensure_ascii=False))   # de una vez (con 10.000 fotos, 0,6 s → 0,05 s por guardado)
        f.flush()
        os.fsync(f.fileno())  # lo decidido a mano no se puede rehacer: al disco antes de sustituir lo anterior
    path = os.path.join(work_dir, "revision.json")
    os.replace(tmp, path)
    s = os.stat(path)
    _REST.clear()
    _REST[_wd_key(work_dir)] = ((s.st_size, s.st_mtime_ns), {k: v for k, v in rows.items() if k != "_meta"}, rows["_meta"])
    _tell_review(photos, work_dir, "after")


def _tell_review(photos, work_dir: str, phase: str) -> None:
    for fn in list(_REVIEW_LISTENERS):
        try:
            fn(photos, work_dir, phase)
        except Exception:  # noqa: BLE001 — el historial nunca impide guardar la revisión
            pass


def load_review(photos: list[Photo], work_dir: str) -> int:
    """Recupera la revisión guardada (después de `cull`, que propone de nuevo). Devuelve cuántas estaban revisadas."""
    try:
        with open(os.path.join(work_dir, "revision.json"), encoding="utf-8") as f:
            rows = json.load(f)
    except (OSError, ValueError):
        return 0
    n, looks = 0, live_looks(work_dir)
    import event_presets
    event_presets.attach(work_dir)          # los presets que usa la sesión, con su copia
    for ph in photos:
        r = rows.get(os.path.basename(ph.path))
        if r:
            n += apply_review_row(ph, r, looks)
    return n


LIVE_LOOKS = "directo_aspecto.json"     # {huella: estilo} de las fotos que se entregan como se vieron en directo


def live_looks(work_dir: str) -> dict:
    try:
        with open(os.path.join(work_dir, LIVE_LOOKS), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def apply_review_row(ph: Photo, r: dict, looks: dict | None = None) -> bool:
    """Pone en la foto lo decidido (una fila de revision.json). True si estaba revisada a mano."""
    ph.kept = {k: v for k, v in r.items() if k not in _REVIEW_KEYS}
    if "angle" in ph.hand and "angle" not in r:
        ph.angle = ph.preview_angle
    ph.hand = {k: float(r[k]) for k in ("ev", "angle") if isinstance(r.get(k), (int, float))}
    ph.hand.update({k: True for k in ("best", "enhance") if k in (r.get("hand") or ())})
    ph.live = dict(r.get("live") or {})
    ph.live_style = dict((looks or {}).get(ph.live.get("look")) or {})
    if ph.live.get("out") and not (r.get("reviewed") and r.get("keep")):
        # llegó tras cerrar el evento: ni se entrega ni se aparta, salvo que se acepte en la revisión
        ph.keep, ph.reason, ph.reviewed = False, ph.live["out"], False
        return False
    ph.live.pop("out", None)
    if ph.live.get("keep") and not ph.error:
        ph.keep, ph.reason = True, ""
    if r.get("crop") and len(r["crop"]) == 4:
        ph.crops[CUSTOM_CROP] = tuple(float(v) for v in r["crop"])
    if r.get("best") in ph.crops:
        ph.best = r["best"]
    if ph.live_style:
        ph.ev = float(ph.live["ev"])
        if r.get("best") in (None, ph.live["crop"][0]):     # si no, se eligió otro recorte después
            _live_crop(ph)
    ph.ev, ph.angle = ph.hand.get("ev", ph.ev), ph.hand.get("angle", ph.angle)
    ph.look, ph.bw_style = r.get("look") or "", r.get("bw_style") or ""
    ph.lut_strength = r.get("lut_strength")
    ph.enhance = dict(r.get("enhance") or {})
    ph.bokeh, ph.speed = r.get("bokeh") or "", dict(r.get("speed") or {})
    ph.retouch = r.get("retouch") or ""
    ph.fav = bool(r.get("fav"))
    if r.get("reviewed"):
        ph.keep, ph.reason, ph.reviewed = bool(r.get("keep")), r.get("reason") or "", True
    return bool(r.get("reviewed"))


def _seal_old(rows: dict, work_dir: str) -> None:
    """Un análisis de una versión que guardaba los vectores de las caras en claro: se cifran al abrirlo."""
    import people
    n = 0
    for r in rows.values() if isinstance(rows, dict) else ():
        d = r.get("data") if isinstance(r, dict) else None
        if isinstance(d, dict) and isinstance(d.get("people"), dict) and d["people"].get("e"):
            d["people"] = people.seal(d["people"])
            n += 1
    if n:
        p = os.path.join(work_dir, "analisis.json")
        try:
            with open(p + ".tmp", "w", encoding="utf-8") as f:
                f.write(json.dumps(rows))
            os.replace(p + ".tmp", p)
        except OSError:                 # carpeta de solo lectura: se usa igual
            pass


def load_session(photos: list[Photo], st: Settings, work_dir: str) -> int:
    """Recupera el análisis guardado de las fotos que no han cambiado (analisis.json y, encima, el diario de un
    análisis que no llegó a acabar). Devuelve cuántas se recuperaron."""
    try:
        with open(os.path.join(work_dir, "analisis.json"), encoding="utf-8") as f:
            rows = json.load(f)
    except (OSError, ValueError):
        rows = {}
    _seal_old(rows, work_dir)
    rows.update(_read_journal(work_dir))
    try:        # las que no cuentan para la sesión (`live["out"]`) se saben antes de calibrarla
        with open(os.path.join(work_dir, "revision.json"), encoding="utf-8") as f:
            review = json.load(f)
        for ph in photos:
            why = ((review.get(os.path.basename(ph.path)) or {}).get("live") or {}).get("out")
            if why:
                ph.live = {"out": why}
    except (OSError, ValueError, AttributeError):
        pass
    if not rows:
        return 0
    have = _names_in(work_dir)
    dirs: dict[str, set[str]] = {}  # carpetas de las vistas previas: se listan una vez

    def exists(path: str) -> bool:
        folder, name = os.path.split(path)
        if folder not in dirs:
            dirs[folder] = _names_in(folder)
        return name in dirs[folder]

    n, loaded = 0, set()
    taken = {ph.name.lower() for ph in photos}
    for ph in photos:
        name = os.path.basename(ph.path)
        r = rows.get(name)
        if not r or (name + ".thumb.jpg") not in have or r.get("sig") != _sig(ph, st):
            continue
        d = r["data"]
        if d.get("preview_path"):       # la de esta carpeta: si la sesión se ha movido o copiado, su vista previa ha venido con ella
            here = os.path.join(work_dir, "previas", os.path.basename(d["preview_path"]))
            if exists(here):
                d["preview_path"] = here
            elif not exists(d["preview_path"]):
                continue
        for k, v in d.items():
            if hasattr(ph, k) and k not in _CACHE_FROM_FOLDER:
                setattr(ph, k, v)
        _sticky_name(ph, d.get("name"), taken)
        if ph.people:
            import people
            ph.people = people.unseal(ph.people)
        ph.when = dt.datetime.fromisoformat(d["when"]) if d.get("when") else None
        ph.crops = {k: tuple(v) for k, v in d.get("crops", {}).items()}
        with open(os.path.join(work_dir, name + ".thumb.jpg"), "rb") as f:
            ph.thumb = f.read()
        loaded.add(name)
        n += 1
    with _journal_lock:  # lo recuperado ya está guardado: el diario solo recibirá lo nuevo
        _journaled[_wd_key(work_dir)] = loaded
    return n


def _done_file(out_dir: str) -> str:
    return os.path.join(out_dir, ".phootflow", "exportadas.txt")


def redo_exports(out_dir: str) -> None:
    """Olvida lo ya exportado para que se vuelva a hacer (ha cambiado el revelado). Los JPG no se tocan."""
    try:
        os.replace(_done_file(out_dir), os.path.join(out_dir, ".phootflow", "exportadas.antes.txt"))
    except OSError:
        pass


def replace_style(st: Settings, extra: dict) -> Settings:
    """Los mismos ajustes con otros valores de sesión (los diccionarios de `extra` se comparten)."""
    import dataclasses
    return dataclasses.replace(st, style=dict(st.style, **extra))


def exported_names(out_dir: str) -> set[str]:
    try:
        with open(_done_file(out_dir), encoding="utf-8") as f:
            return {line.strip() for line in f if line.strip()}
    except OSError:
        return set()


def _delivered(ph: Photo, st: Settings, out_dir: str) -> bool:
    size = delivery_size(st.sizes)
    return any(os.path.exists(delivery_path(out_dir, ph.name, size, bw, st.sizes)) for bw in (False, True))


def analyze_many(photos: list[Photo], st: Settings, workers: int = 2, on_done=None, cancelled=lambda: False,
                 people: bool = True):
    """Analiza en paralelo con hilos (OpenCV y LibRaw sueltan el GIL). `on_done(i)` al terminar cada foto.
    Las fotos que ya traen análisis (recuperado de la caché) no se repiten."""
    def one(i):
        if not cancelled() and not photos[i].thumb:
            analyze(photos[i], st, people)
        return i

    set_camera_profile(st.camera_profile)
    if threading.current_thread() is threading.main_thread():  # si no, lo llama quien lanza el hilo (app.Main.run)
        prepare_detectors(max(1, workers))
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        for i in ex.map(one, range(len(photos))):
            if on_done and not cancelled():
                on_done(i)


def export_many(photos: list[Photo], st: Settings, out_dir: str, version: str = "", on_done=None,
                cancelled=lambda: False, on_event=None) -> int:
    """Exporta en paralelo (`st.workers` hilos). Un fallo en una foto queda en `ph.error` y no para el lote.
    `on_done(hechas, total)` tras cada foto. `on_event(fase, foto)` desde los hilos: "start", "done", "skip"
    (ya exportada otra vez) o "error". Devuelve el número de archivos JPG escritos."""
    set_camera_profile(st.camera_profile)
    done_before = exported_names(out_dir) if st.resume else set()
    lock = threading.Lock()
    src_dirs = {os.path.dirname(os.path.abspath(p.path)) for p in photos}
    out_abs = os.path.abspath(out_dir)
    for d in sorted(src_dirs) + [out_abs if os.path.isdir(out_abs) else os.path.dirname(out_abs)]:
        if not os.path.isdir(d):        # la salida se crea la primera vez; su carpeta de arriba, no
            raise FolderGone(d)
    os.makedirs(os.path.dirname(_done_file(out_dir)), exist_ok=True)
    guards = sorted(src_dirs | {out_abs})
    written = exported_names(out_dir)       # `exportadas.txt` sin repetidos, también sin «Reanudar»
    made: list = []                         # [(foto, archivos)]: con qué se hizo cada una (export_state)
    gone: list = []

    def one(ph):
        key = os.path.basename(ph.path)
        if cancelled() or gone:
            return 0
        if any(not os.path.isdir(d) for d in guards):
            gone.append(next(d for d in guards if not os.path.isdir(d)))
            return 0
        # con el nombre repetido, «hecha» puede ser con su nombre de antes: solo vale si está el JPG del de ahora
        if key in done_before and (not ph.same_name or _delivered(ph, st, out_dir)):
            if on_event:
                on_event("skip", ph)
            return 0
        if on_event:
            on_event("start", ph)
        try:
            files = export(ph, st, out_dir, version)
            n = len(files)
            if st.write_xmp:
                xmp_sidecar(ph, st)
            with lock:
                made.append((ph, files))
                if key not in written:
                    written.add(key)
                    with open(_done_file(out_dir), "a", encoding="utf-8") as f:
                        f.write(key + "\n")
            if on_event:
                on_event("done", ph)
            return n
        except Exception as e:
            if isinstance(e, FolderGone) or any(not os.path.isdir(d) for d in guards):
                gone.append(getattr(e, "path", "") or next((d for d in guards if not os.path.isdir(d)), ""))
                return 0               # no es un fallo de la foto: se hará cuando vuelva la carpeta
            ph.error = claro(e)
            if on_event:
                on_event("error", ph)
            return 0

    files = 0
    _GUARDS[:] = guards
    try:
        with ThreadPoolExecutor(max_workers=max(1, st.workers)) as ex:
            for k, n in enumerate(ex.map(one, photos), start=1):
                files += n
                if on_done:
                    on_done(k, len(photos))
    finally:
        _GUARDS.clear()
        if made and not gone:
            import export_state
            export_state.record(out_dir, made, st)
    if gone:
        raise FolderGone(gone[0])
    return files


def unread(ph: Photo) -> bool:
    """No se ha podido leer (dañada, de una cámara nueva, copia a medias): no es una descartada. Ni se aparta ni se borra, salvo que la
    descarte una persona."""
    return bool(ph.error) and not ph.reviewed


def move_discards(photos: list[Photo], src_dir: str) -> int:
    """Mueve los originales descartados a <carpeta>/Descartadas. Nunca borra."""
    dest = os.path.join(src_dir, "Descartadas")
    n = 0
    for ph in photos:
        if ph.keep or ph.live.get("out") or unread(ph):
            continue
        os.makedirs(dest, exist_ok=True)
        for p in [ph.path] + ph.extras:
            target = os.path.join(dest, os.path.basename(p))
            if os.path.exists(p) and not os.path.exists(target):
                shutil.move(p, target)
                n += 1
    return n


def still_apart(photos: list[Photo]) -> None:
    """Tras `cull` y `load_review`: lo que está en «Descartadas» sigue descartado, salvo que una persona lo haya conservado."""
    for ph in photos:
        if is_apart(ph) and ph.keep and not (ph.reviewed or ph.live.get("keep")):
            ph.keep, ph.reason = False, "Ya estaba en «Descartadas»"


def bring_back(photos: list[Photo], src_dir: str, anyway: bool = False) -> int:
    """Una descartada que ya se apartó y ahora se conserva: su original vuelve de «Descartadas» a la carpeta. Nunca pisa.
    `anyway`: aunque siga descartada (para abrirla en otro módulo)."""
    gone, n = os.path.join(src_dir, "Descartadas"), 0
    if not os.path.isdir(gone):
        return 0
    for ph in photos:
        if not (ph.keep or anyway) or os.path.exists(ph.path) and not is_apart(ph):
            continue
        home = []
        for p in [ph.path] + ph.extras:
            kept, back = os.path.join(gone, os.path.basename(p)), os.path.join(src_dir, os.path.basename(p))
            if os.path.exists(kept) and not os.path.exists(back):
                shutil.move(kept, back)
                n += 1
            home.append(back if os.path.exists(back) else p)
        ph.path, ph.extras = home[0], home[1:]
    return n


def write_report(photos: list[Photo], out_dir: str) -> str:
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "informe.csv")
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        wr = csv.writer(f, delimiter=";")
        wr.writerow(["archivo", "estado", "motivo", "formato_sugerido", "exposicion_ev", "giro_grados",
                     "nitidez", "iso", "caras", "aviso", "fecha", "hora", "camara", "objetivo", "velocidad",
                     "apertura", "focal", "composicion"])
        for p in photos:
            s = shot_info(p)
            wr.writerow([os.path.basename(p.path), "conservada" if p.keep else "descartada",
                         p.reason or p.error, p.best, f"{p.ev:+.2f}", f"{p.angle:+.2f}", f"{p.sharp:.4f}",
                         p.iso or "", p.faces, p.warn] + [s.get(k, "") for k in
                                                          ("fecha", "hora", "camara", "objetivo", "velocidad",
                                                           "apertura", "focal")] + [SC.summary(crop_rules(p))])
    return path


ZIP_NAME = "Originales.zip"
# ya comprimidos: deflate apenas les quita un 11 % (ARW de Sony, medido) y tarda 10 veces más -> sin comprimir.
# XMP, JSON y lo demás (pequeño, texto), con deflate. Decisión de David (17-12-2026).
ZIP_STORE_EXT = RAW_EXT | {".jpg", ".jpeg", ".jpe", ".jfif", ".png", ".webp", ".avif", ".heic", ".heif", ".hif"}


def zip_compression(name: str) -> int:
    """Cómo va cada archivo en «Originales.zip»: RAW y JPG/imágenes ya comprimidas sin comprimir, el resto deflate."""
    return zipfile.ZIP_STORED if os.path.splitext(name)[1].lower() in ZIP_STORE_EXT else zipfile.ZIP_DEFLATED


def originals_zip(out_dir: str, src_dir: str = "") -> str:
    """Dónde va «Originales.zip»: junto a «Editadas», en la carpeta de la sesión (si la salida está dentro de ella;
    si no, dentro de la salida, para no mezclar sesiones)."""
    if src_dir:
        a, b = os.path.normcase(os.path.abspath(out_dir)), os.path.normcase(os.path.abspath(src_dir))
        if a.startswith(b.rstrip("\\/") + os.sep):
            return os.path.join(src_dir, ZIP_NAME)
    return os.path.join(out_dir, ZIP_NAME)


def _existing_zip(out_dir: str, src_dir: str = "") -> str:
    """El ZIP de originales que hay: el de ahora o el de versiones anteriores (dentro de «Editadas»)."""
    for p in (originals_zip(out_dir, src_dir), os.path.join(out_dir, ZIP_NAME)):
        if os.path.exists(p):
            return p
    return ""


def original_files(ph: Photo) -> list[str]:
    """Archivos originales de una foto que existen: el RAW, su JPG gemelo y su XMP."""
    return [p for p in [ph.path] + ph.extras + xmp_files(ph) if os.path.exists(p)]


def _originals_of(photos: list[Photo]) -> list[str]:
    """Los originales de varias fotos, cada archivo una vez (un XMP puede ser de dos)."""
    return list(dict.fromkeys(p for ph in photos for p in original_files(ph)))


def archive_originals(photos: list[Photo], out_dir: str, progress=None, src_dir: str = "") -> str:
    """Guarda los originales de las fotos aprobadas (RAW, JPG gemelo y XMP) en un ZIP sin pérdida y lo verifica
    (RAW y JPG sin comprimir, XMP con deflate: `zip_compression`). No toca los originales. Las descartadas no entran. De un ZIP anterior pasa al nuevo lo que ya no está en disco
    (p. ej. RAW quitados tras el ZIP), salvo lo de las fotos que ahora están descartadas."""
    os.makedirs(out_dir, exist_ok=True)
    path = originals_zip(out_dir, src_dir)
    old_path = _existing_zip(out_dir, src_dir)
    files = _originals_of([ph for ph in photos if ph.keep])
    names = {os.path.basename(p) for p in files}
    of = lambda keep: {os.path.basename(p) for ph in photos if bool(ph.keep) == keep  # noqa: E731
                       for p in [ph.path] + ph.extras + xmp_files(ph)}
    discarded = of(False) - of(True)  # un XMP compartido con una conservada se queda
    carry = []
    if old_path:
        try:
            with zipfile.ZipFile(old_path) as old:
                carry = [i for i in old.infolist() if i.filename not in names and i.filename not in discarded]
        except zipfile.BadZipFile:
            carry = []
    manifest = _read_manifest(out_dir)
    import disco
    disco.require(path, sum(os.path.getsize(p) for p in files) + sum(i.compress_size for i in carry), f"«{ZIP_NAME}»")
    tmp = path + ".tmp"
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as z:
            for i, p in enumerate(files):
                z.write(p, os.path.basename(p), compress_type=zip_compression(p))
                manifest[os.path.basename(p)] = os.stat(p).st_mtime_ns
                if progress:
                    progress(i + 1, len(files))
            if carry:
                with zipfile.ZipFile(old_path) as old:
                    for info in carry:  # con la compresión de ahora (un ZIP antiguo venía todo en deflate)
                        zi = zipfile.ZipInfo(info.filename, info.date_time)
                        zi.compress_type, zi.external_attr = zip_compression(info.filename), info.external_attr
                        with old.open(info) as src, z.open(zi, "w", force_zip64=True) as dst:
                            shutil.copyfileobj(src, dst, 1 << 20)
        with zipfile.ZipFile(tmp) as z:
            bad = z.testzip()
            if bad or len(z.namelist()) != len(files) + len(carry):
                raise RuntimeError(f"El ZIP de originales no pasó la verificación ({bad})")
    except BaseException:                   # disco lleno, un original que no se lee…: el ZIP a medias (gigas) no se queda; el anterior, intacto
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    os.replace(tmp, path)
    if old_path and os.path.normcase(old_path) != os.path.normcase(path):
        os.remove(old_path)  # el de antes, dentro de «Editadas»: todo su contenido ya está en el nuevo
    _write_manifest(out_dir, manifest)
    return path


def _manifest_path(out_dir: str) -> str:
    return os.path.join(out_dir, ".phootflow", "originales.json")


def _read_manifest(out_dir: str) -> dict:
    """{archivo: mtime_ns} de los originales del ZIP: al recuperarlos vuelven con su fecha y el análisis sirve."""
    try:
        with open(_manifest_path(out_dir), encoding="utf-8") as f:
            return dict(json.load(f))
    except (OSError, ValueError):
        return {}


def _write_manifest(out_dir: str, m: dict) -> None:
    os.makedirs(os.path.dirname(_manifest_path(out_dir)), exist_ok=True)
    with open(_manifest_path(out_dir), "w", encoding="utf-8") as f:
        json.dump(m, f, indent=0)


def archived_missing(src_dir: str, out_dir: str) -> list[str]:
    """Originales que están en `Originales.zip` pero ya no en la carpeta de la sesión (ni en Descartadas)."""
    path = _existing_zip(out_dir, src_dir)
    if not path:
        return []
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
    except (OSError, zipfile.BadZipFile):
        return []
    here, gone = _names_here(src_dir), _names_here(os.path.join(src_dir, "Descartadas"))   # sin un stat por foto

    def present(n):
        if "/" in n or "\\" in n:
            return os.path.exists(os.path.join(src_dir, n)) or os.path.exists(os.path.join(src_dir, "Descartadas", n))
        k = os.path.normcase(n)
        return k in here or k in gone
    return [n for n in names if not present(n)]


def restore_originals(src_dir: str, out_dir: str, progress=None) -> int:
    """Recupera la sesión: saca del ZIP los originales que faltan en la carpeta, con su fecha de antes
    (así el análisis, la revisión y los retoques de Studio/Edits guardados vuelven a valer). No pisa nada."""
    missing = archived_missing(src_dir, out_dir)
    if not missing:
        return 0
    manifest = _read_manifest(out_dir)
    n = 0
    with zipfile.ZipFile(_existing_zip(out_dir, src_dir)) as z:
        import disco
        disco.require(src_dir, sum(z.getinfo(name).file_size for name in missing), "lo que hay en «Originales.zip»")
        for i, name in enumerate(missing):
            dest = os.path.join(src_dir, name)
            tmp = dest + ".part"
            try:
                with z.open(name) as src, open(tmp, "wb") as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
                os.replace(tmp, dest)
            except BaseException:
                if os.path.exists(tmp):
                    os.remove(tmp)
                raise
            mt = manifest.get(name)
            if mt is None:
                mt = int(dt.datetime(*z.getinfo(name).date_time).timestamp() * 1e9)
            os.utime(dest, ns=(int(mt), int(mt)))
            n += 1
            if progress:
                progress(i + 1, len(missing))
    return n


def discard_files(photos: list[Photo], src_dir: str) -> list[str]:
    """Originales de las descartadas (RAW, JPG gemelo y XMP), estén aún en la carpeta o ya en «Descartadas»,
    más todo lo que haya en «Descartadas» de exportaciones anteriores. Nunca uno de una foto conservada."""
    out, seen = [], set()

    def add(p):
        k = os.path.normcase(os.path.abspath(p))
        if os.path.isfile(p) and k not in seen:
            seen.add(k)
            out.append(p)
    keep = {os.path.normcase(os.path.abspath(p)) for ph in photos
            if ph.keep or ph.live.get("out") or unread(ph) for p in original_files(ph)}
    for ph in photos:
        if not ph.keep:
            for p in [ph.path] + ph.extras + xmp_files(ph):
                add(p)
                add(os.path.join(src_dir, "Descartadas", os.path.basename(p)))
    d = os.path.join(src_dir, "Descartadas")
    if os.path.isdir(d):
        for fn in os.listdir(d):
            add(os.path.join(d, fn))
    return [p for p in out if os.path.normcase(os.path.abspath(p)) not in keep]


def delete_discards(photos: list[Photo], src_dir: str) -> tuple[int, int]:
    """Borra PARA SIEMPRE los originales descartados (no van al ZIP ni a la Papelera) y la carpeta «Descartadas»
    si queda vacía. Devuelve (archivos borrados, bytes liberados)."""
    n = size = 0
    for p in discard_files(photos, src_dir):
        try:
            sz = os.path.getsize(p)
            os.chmod(p, stat.S_IWRITE | stat.S_IREAD)  # los RAW de la cámara vienen de solo lectura
            os.remove(p)
            n, size = n + 1, size + sz
        except OSError:
            pass
    d = os.path.join(src_dir, "Descartadas")
    try:
        if os.path.isdir(d) and not os.listdir(d):
            os.rmdir(d)
    except OSError:
        pass
    return n, size


def _crc32_file(path: str) -> int:
    crc = 0
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            crc = zlib.crc32(chunk, crc)
    return crc & 0xFFFFFFFF


def send_to_trash(paths: list[str]) -> None:
    """Manda archivos a la Papelera de reciclaje de Windows (se pueden restaurar). Sin Papelera: error. Es la de
    `trash.py`, común a todo PhootFlow."""
    import trash
    trash.send_to_trash(paths)


def trash_archived_originals(photos: list[Photo], zip_path: str, progress=None, trash=send_to_trash) -> tuple[int, int]:
    """Manda a la Papelera los originales de las fotos conservadas (sin error) que el ZIP guarda intactos.

    Antes comprueba uno a uno que el ZIP tiene el archivo con el mismo tamaño y el mismo CRC que el del disco;
    lo que no cuadra se queda donde está. Devuelve (mandados a la Papelera, dejados por no cuadrar)."""
    with zipfile.ZipFile(zip_path) as z:
        if z.testzip() is not None:
            raise RuntimeError("El ZIP de originales está dañado: no se toca ningún original")
        info = {i.filename: i for i in z.infolist()}
    cands = _originals_of([ph for ph in photos if ph.keep and not ph.error])
    ok, kept = [], 0
    for i, p in enumerate(cands):
        zi = info.get(os.path.basename(p))
        if zi and zi.file_size == os.path.getsize(p) and zi.CRC == _crc32_file(p):
            ok.append(p)
        else:
            kept += 1
        if progress:
            progress(i + 1, len(cands))
    for p in ok:  # los RAW de la cámara vienen de solo lectura
        try:
            os.chmod(p, stat.S_IWRITE | stat.S_IREAD)
        except OSError:
            pass
    trash(ok)
    return len(ok), kept
