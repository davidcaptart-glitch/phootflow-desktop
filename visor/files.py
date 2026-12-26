"""Qué abre el Visor (solo la biblioteca estándar: es lo primero que se carga)."""
from __future__ import annotations

import functools
import os
import re

RAW = {".arw", ".srf", ".sr2", ".cr2", ".cr3", ".crw", ".nef", ".nrw", ".raf", ".dng", ".orf", ".rw2", ".raw", ".rwl",
       ".srw", ".pef", ".x3f", ".3fr", ".fff", ".iiq", ".mos", ".mef", ".mrw", ".kdc", ".dcr", ".erf", ".gpr"}
PHONE = {".heic", ".heif", ".hif", ".avif"}
IMAGE = {".jpg", ".jpeg", ".jpe", ".jfif", ".png", ".webp", ".tif", ".tiff", ".bmp", ".gif"}
DRAWING = {".svg"}
FIGURE = {".pfsculpt"}                         # las de SCULPT, solo en su sitio: las lee `library.models3d`
MESH = {".glb", ".gltf", ".obj", ".stl", ".ply", ".3mf"} | FIGURE
FORMS = {".pfpart", ".pfweld", ".pfasm", ".pfform"}          # lo mismo que `forms.kinds.ALL`, sin cargarlo
IGES = {".igs", ".iges"}
BREP = {".brep", ".brp"}
SOLID = {".step", ".stp"} | IGES | BREP | FORMS
KINDS = {"raw": RAW, "image": IMAGE | PHONE, "svg": DRAWING, "mesh": MESH, "solid": SOLID}
ALL = set().union(*KINDS.values())
SPACE = ("mesh", "solid")                      # los que se ven en 3D

MAX_IMAGE = 2 << 30                            # bytes
MAX_PIXELS = 400_000_000
MAX_SVG = 20 << 20                             # como `vector_svg.UNTRUSTED_MAX_BYTES`
MAX_MODEL = 512 << 20                          # como `library.models3d.MAX_BYTES`

CODES = {
    "missing": ("Ya no está aquí", "El archivo se ha movido o borrado."),
    "locked": ("No se puede abrir", "Windows no deja leerlo: puede que otro programa lo tenga ocupado o que no tengas permiso."),
    "empty": ("El archivo está vacío", "No tiene nada dentro: puede que la copia se cortara. Prueba a copiarlo otra vez."),
    "damaged": ("El archivo está dañado", "No se ha tocado. Prueba a copiarlo otra vez desde el original."),
    "unsafe": ("Este dibujo no se abre", "Lleva dentro algo que podría hacer daño, y el Visor no lo abre."),
    "big": ("Es demasiado grande", "No se abre para no dejar el equipo sin memoria."),
    "unknown": ("Este archivo no se abre aquí", "El Visor abre fotos, RAW, SVG y modelos 3D."),
    "engine": ("Falta el motor de FORMS", "Para ver un STEP, un IGES o un BREP hace falta un componente que se instala una vez, desde PhootFlow."),
    "newer": ("Es de una versión más nueva", "Actualiza PhootFlow para abrirlo."),
    "shapeless": ("No lleva dentro cómo se ve", "Se guardó sin su forma ni su miniatura. Ábrelo en FORMS para verlo."),
    "library": ("Falta una pieza para este formato", "La instalación de PhootFlow no está completa en este equipo."),
    "slow": ("Tarda demasiado", "Se ha dejado de leer. El archivo no se ha tocado."),
    "crashed": ("No se ha podido leer", "El archivo ha parado al lector. No se ha tocado y puedes seguir con los demás."),
}


class Unreadable(Exception):
    """Un archivo que no se puede enseñar. `code` = una de `CODES`; `detail` = qué pasa, en claro (o nada)."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(code, detail)
        self.code, self.detail = code if code in CODES else "damaged", detail

    def words(self) -> tuple[str, str]:
        title, text = CODES[self.code]
        return title, f"{self.detail} {text}".strip()


def ext_of(path: str) -> str:
    return os.path.splitext(path)[1].lower()


def kind_of(path: str) -> str:
    ext = ext_of(path)
    return next((k for k, exts in KINDS.items() if ext in exts), "")


def check(path: str) -> int:
    """Tamaño en bytes, o `Unreadable`."""
    kind = kind_of(path)
    try:
        if not os.path.isfile(path):
            raise Unreadable("missing")
        size = os.path.getsize(path)
    except OSError:
        raise Unreadable("locked") from None
    if not kind:
        raise Unreadable("unknown")
    if not size:
        raise Unreadable("empty")
    if size > {"svg": MAX_SVG, "mesh": MAX_MODEL, "solid": MAX_MODEL}.get(kind, MAX_IMAGE):
        raise Unreadable("big", f"Ocupa {size_text(size)}.")
    return size


def sniff(path: str) -> str:
    """Qué imagen es por dentro, diga lo que diga su nombre: el nombre del lector de Qt, o "" si la lee otro."""
    try:
        with open(path, "rb") as f:
            h = f.read(16)
    except OSError:
        raise Unreadable("locked") from None
    if h[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if h[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if h[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if h[:4] == b"RIFF" and h[8:12] == b"WEBP":
        return "webp"
    if h[:2] == b"BM":
        return "bmp"
    if h[:4] in (b"II*\0", b"MM\0*"):
        return "tiff"
    return ""


def cut_short(path: str) -> bool:
    """¿Es un JPEG al que le falta el final? Algunos llevan algo detrás (un vídeo del móvil): basta con que esté la marca."""
    try:
        with open(path, "rb") as f:
            if f.read(2) != b"\xff\xd8":
                return False
            f.seek(0, 2)
            f.seek(max(0, f.tell() - (64 << 10)))
            if b"\xff\xd9" in f.read():
                return False
            f.seek(0)
            return b"\xff\xd9" not in f.read(MAX_MODEL)
    except OSError:
        return False


# ------------------------------------------------------------------ la carpeta
def _natural(name: str) -> list:
    return [(0, int(t), "") if t.isdigit() else (1, 0, t) for t in re.split(r"(\d+)", name.lower()) if t]


def _order():
    """El orden por nombre del Explorador; fuera de Windows, uno parecido."""
    if os.name == "nt":
        try:
            import ctypes
            cmp = ctypes.WinDLL("shlwapi").StrCmpLogicalW
            cmp.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
            return functools.cmp_to_key(cmp)
        except (OSError, AttributeError):
            pass
    return _natural


def siblings(path: str) -> list[str]:
    """Los archivos de su carpeta que abre el Visor, en el orden del Explorador. Solo mira los nombres."""
    path = os.path.abspath(path)
    folder = os.path.dirname(path)
    try:
        with os.scandir(folder) as it:
            names = [e.name for e in it if ext_of(e.name) in ALL and not e.name.startswith(".") and e.is_file()]
    except OSError:
        names = []
    mine = os.path.basename(path)
    if not any(os.path.normcase(n) == os.path.normcase(mine) for n in names):
        names.append(mine)
    return [os.path.join(folder, n) for n in sorted(names, key=_order())]


def index_of(paths: list[str], path: str) -> int:
    key = os.path.normcase(os.path.abspath(path))
    return next((i for i, p in enumerate(paths) if os.path.normcase(p) == key), 0)


def size_text(n: float) -> str:
    for unit in ("bytes", "KB", "MB"):
        if n < 1024:
            return f"{n:.0f} {unit}" if unit == "bytes" or n >= 10 else f"{n:.1f} {unit}".replace(".", ",")
        n /= 1024
    return f"{n:.1f} GB".replace(".", ",")


def argument(argv: list[str]) -> str:
    """El archivo que manda Windows (el primero que no es una opción)."""
    return next((os.path.abspath(a) for a in argv if a and not a.startswith("--")), "")
