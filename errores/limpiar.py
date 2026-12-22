"""Limpieza de todo texto que entra en un informe de errores (§3 de docs/registro_errores.md). Sin Qt.

Rutas → recortadas (`<usuario>\\…\\*.ARW`, `<datos>`, `<unidad>`, `<red>`, `<py>/<paquete>`, relativas a la app para
el código); correos, URLs, secretos y números largos → marcadores; literales entre comillas solo si parecen una
clave de código. Nunca lanza: lo que no sabe limpiar lo sustituye entero."""
from __future__ import annotations

import os
import re
import sys

MAX_MSG = 500
MAX_COMMENT = 1000

# Nombres propios de PhootFlow que ayudan y no son de nadie (lista cerrada; la prueba la comprueba).
KEEP_DIRS = frozenset(n.lower() for n in (
    ".phootflow", "Editadas", "Entrega", "Color", "Blanco y negro", "Otros tamaños", "Formatos", "Descartadas",
    "studio", "edits", "capas", "copias", "instantaneas", "modelos", "lienzos", "dng", "Directo", "Personas",
    "estilos", "luts", "presets_studio", "diseños", "vectores", "recursos", "flow", "documentos", "fashion",
    "proyectos", "biblioteca", "academy", "errores", "pendientes", "almacenamiento", "colaboracion", "historial",
    "ia", "online", "perfiles", "marcas", "workspaces", "proteccion"))
KEEP_FILES = frozenset(n.lower() for n in (
    "Originales.zip", "analisis.json", "revision.json", "exportadas.txt", "ajustes.json", "licencia.json",
    "catalogo.db", "registro.db", "colab.db", "historial.db", "biblioteca.json", "personas.json",
    "conocidas.json", "contexto.json", "directo.json", "originales.json", "informe.csv", "drive_token.bin",
    "cuenta.json", "almacenamiento.json", "sesion.json", "nativo.log"))

APP_DIR = os.path.normcase(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_MEI = re.compile(r"[\\/]_MEI\d+[\\/]", re.I)

_SEG = r"[^\\/:*?\"'<>|\r\n\t]"
_WIN = re.compile(r"(?:file:/{2,3})?(?:(?<![A-Za-z0-9])[A-Za-z]:|\\\\\\\\?[^\\/\s'\"<>|]+)(?:[\\/]+%s+(?=[\\/]))*[\\/]+%s*"
                  % (_SEG, _SEG.replace(r"\t]", r"\t ]")))
_POSIX = re.compile(r"(?<![\w.<>])(?:file://)?/(?:home|Users|tmp|mnt|media|var|opt|usr|private|Volumes)"
                    r"(?:/[^/\s'\"<>|:]+)+/?")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_URL = re.compile(r"\b(?:https?|ftp|wss?)://([^/\s'\"<>:?#]+)[^\s'\"<>]*", re.I)
_SECRETS = (re.compile(r"\bBearer\s+\S+", re.I), re.compile(r"\beyJ[\w-]+\.[\w-]+\.[\w-]*"),
            re.compile(r"\bPF-[A-Z0-9][A-Z0-9-]{3,}"))
_LONG = re.compile(r"(?<![\w<])[A-Za-z0-9+/=_-]{24,}(?![\w>])")
_NUM = re.compile(r"(?<![\w.<])\d{7,}(?![\w])")
_QUOTED = re.compile(r"'([^'\n]*)'|\"([^\"\n]*)\"")
_KEY = re.compile(r"^[a-z0-9_.\-]{1,40}$")
_PH = re.compile(r"<[a-z]+(?::[^<>\s]*)?>")


def _env_dirs():
    out = []
    for name, tag in (("APPDATA", "<datos>"), ("USERPROFILE", "<usuario>"), ("HOME", "<usuario>")):
        v = os.environ.get(name)
        if not v:
            continue
        p = os.path.normcase(os.path.normpath(v))
        if tag == "<datos>":
            p = os.path.join(p, "phootflow")
        out.append((p, tag))
    for p in {getattr(sys, "prefix", ""), getattr(sys, "base_prefix", "")}:
        if p:
            out.append((os.path.normcase(os.path.normpath(p)), "<py>"))
    out.sort(key=lambda x: len(x[0]), reverse=True)        # lo más concreto primero (Python dentro del perfil)
    return out


def _tail(segs, keep_first=False):
    """Carpetas finales conocidas + `*.ext` (o el nombre si es de PhootFlow)."""
    if not segs:
        return ""
    name = segs[-1]
    dirs = segs[:-1]
    if name.lower() in KEEP_FILES:
        last = name
    elif name.lower() in KEEP_DIRS:
        dirs, last = segs, ""
    else:
        root, ext = os.path.splitext(name)
        last = ("*" + ext if 0 < len(ext) <= 7 and ext[1:].isalnum() else ("*.?" if ext else "*"))
    first = []
    if keep_first and dirs and dirs[0].lower() in KEEP_DIRS:
        first, dirs = [dirs[0]], dirs[1:]
    kept = []
    for d in reversed(dirs):
        if d.lower() not in KEEP_DIRS:
            break
        kept.insert(0, d)
    gap = ["…"] if len(kept) < len(dirs) else []
    return "\\".join(first + gap + kept + ([last] if last else []))


def clean_path(raw: str) -> str:
    """Una ruta → su forma recortada (§3.1). Nunca devuelve un nombre de archivo de fuera de PhootFlow."""
    try:
        p = raw
        if p.lower().startswith("file:"):
            p = re.sub(r"^file:/*", "", p, flags=re.I)
            if re.match(r"^[A-Za-z]:", p) is None and not p.startswith("\\"):
                p = "/" + p
        unc = p.startswith("\\\\") or p.startswith("//")
        p = re.sub(r"[\\/]+", "\\\\", p)
        if unc:
            p = "\\" + p
        low = os.path.normcase(p)
        m = _MEI.search(low)
        if m:
            return p[m.end():].replace("\\", "/")
        if low == APP_DIR or low.startswith(APP_DIR + "\\"):
            rel = p[len(APP_DIR) + 1:].replace("\\", "/")
            return rel or "."
        i = low.find("\\site-packages\\")
        if i >= 0:
            return "<py>/" + p[i + 15:].replace("\\", "/")
        for base, tag in _env_dirs():
            if low == base or low.startswith(base + "\\"):
                rest = [s for s in p[len(base):].split("\\") if s]
                if tag == "<py>":
                    if rest and rest[0].lower() == "lib":
                        rest = rest[1:]
                    return "<py>/" + "/".join(rest)
                t = _tail(rest, keep_first=(tag == "<datos>"))
                return tag + ("\\" + t if t else "")
        segs = [s for s in p.split("\\") if s]
        if unc:
            return "<red>\\" + _tail(segs[2:])
        if re.match(r"^[A-Za-z]:$", segs[0] if segs else ""):
            if len(segs) > 2 and segs[1].lower() in ("users", "documents and settings"):
                return "<usuario>\\" + _tail(segs[3:])
            return "<unidad>\\" + _tail(segs[1:])
        if segs and segs[0].lower() in ("home", "users") and len(segs) > 1:
            return "<usuario>\\" + _tail(segs[2:])
        return "<ruta>"
    except Exception:
        return "<ruta>"


def _paths(text: str, made: set) -> str:
    def sub(m):
        out = clean_path(m.group(0))
        made.add(out)
        return out
    text = _WIN.sub(sub, text)
    return _POSIX.sub(sub, text)


def _web(text: str) -> str:
    text = _EMAIL.sub("<correo>", text)
    return _URL.sub(lambda m: "<url:%s>" % m.group(1).lower(), text)


def _common(text: str) -> str:
    for r in _SECRETS:
        text = r.sub("<secreto>", text)

    def long_tok(m):
        s = m.group(0)
        mixed = any(c.isdigit() for c in s) and any(c.isalpha() for c in s)
        return "<secreto>" if mixed else s
    text = _LONG.sub(long_tok, text)
    return _NUM.sub("<num>", text)


def clean_text(text, limit: int = MAX_MSG) -> str:
    """Mensaje de excepción o mensaje de Qt (§3.2)."""
    try:
        if text is None:
            return ""
        text = str(text)
        made: set = set()
        text = _common(_paths(_web(text), made))

        def lit(m):
            q = "'" if m.group(1) is not None else '"'
            s = m.group(1) if m.group(1) is not None else m.group(2)
            if s in made or _KEY.match(s) or _PH.fullmatch(s) or s == "":
                return q + s + q
            return "<texto:%d>" % len(s)
        text = _QUOTED.sub(lit, text)
        if len(text) > limit:
            text = text[:limit - 1] + "…"
        return text
    except Exception:
        return "<texto>"


def clean_comment(text, limit: int = MAX_COMMENT) -> str:
    """Comentario del usuario: solo rutas, correos, URLs, secretos y números largos (§7.3)."""
    try:
        made: set = set()
        text = _common(_paths(_web(str(text or "")), made)).strip()
        return text[:limit]
    except Exception:
        return ""


def clean_code(line: str, limit: int = 200) -> str:
    """Línea de código fuente: es código, pero por si lleva una ruta o un correo escritos a mano."""
    try:
        return _common(_paths(_web(str(line)), set()))[:limit]
    except Exception:
        return ""


def kind_of(clean_file: str) -> str:
    """«app», «lib» u «other» según cómo quedó la ruta de un marco."""
    if clean_file.startswith("<py>/"):
        return "lib"
    if clean_file.startswith("<") or clean_file.startswith("…"):
        return "other"
    return "app"
