"""Dónde está cada cosa de PhootFlow (D-439; sin Qt). Un solo sitio: nadie más calcula `%APPDATA%\\PhootFlow`.

Tres sitios:

- `data(...)`: **lo protegido**, que nunca se mueve ni sale a la vista: `%APPDATA%\\PhootFlow` (licencia, cuenta y
  permisos de la nube, datos de caras, ajustes del equipo, colas, catálogos, modelos). Es el `cfg_dir` de siempre.
- `local(...)`: **cachés** que se pueden rehacer: `%LOCALAPPDATA%\\PhootFlow`.
- `work_dir(cfg_dir, nombre)`: **tu trabajo** (diseños, dibujos, documentos, proyectos de los espacios…). Por defecto
  sigue donde estaba (`cfg_dir/<nombre>`), así que nada cambia para quien ya tiene PhootFlow. Si se ha llevado a la
  carpeta PhootFlow (`~/PhootFlow`, `default_root`) con `storage.home_move`, lo dice `cfg_dir/carpeta.json` y solo para
  lo que se llevó y se comprobó (`moved`).

En `carpeta.json` la carpeta se guarda **relativa** a la del usuario cuando cuelga de ella («~/PhootFlow»): vale en
otro equipo o con otro nombre de usuario (D-437). `rel`/`resolve` hacen lo mismo con cualquier ruta del trabajo.
"""
from __future__ import annotations

import json
import os
import tempfile

APP = "PhootFlow"
POINTER = "carpeta.json"

# el trabajo que se puede llevar a la carpeta PhootFlow: solo lo que ya lee `work_dir` (el resto se queda en `data`).
# De los espacios, lo de su almacén común (`workspaces.project_store`): proyectos, versiones y papelera; lo demás de su
# carpeta (recetas, perfiles, `sports/caras`…) se queda. Graphics, Vector, Flow y Fashion entrarán al leer `work_dir`.
SPACES = ("marcas", "celebration", "dtf", "engraving", "comida", "nightlife", "portrait", "product", "inmobiliaria",
          "signage", "sports")
WORK = tuple(f"{r}/{sub}" for r in SPACES for sub in ("proyectos", "versiones", "papelera"))
# lo que nunca se lleva (aunque alguien lo pida): permisos, caras, ajustes del equipo, colas y cachés
PROTECTED = ("licencia.json", "cuenta.json", "cuenta_sesion.bin", "drive_token.bin", "drive_token.json", "personas",
             "almacenamiento.json", "almacenamiento", "colaboracion", "historial", "modelos", "errores", "ia",
             "online", "proteccion", POINTER)


def appdata(fallback: str = "~") -> str:
    """`%APPDATA%` (o la carpeta del usuario si no hay: fuera de Windows)."""
    return os.environ.get("APPDATA") or os.path.expanduser(fallback)


def data(*parts: str, fallback: str = "~") -> str:
    """`%APPDATA%\\PhootFlow\\…`: lo protegido. Sin partes, el `cfg_dir` de siempre."""
    return os.path.join(appdata(fallback), APP, *parts)


def models(*parts: str) -> str:
    return data("modelos", *parts)


def local(*parts: str) -> str:
    """`%LOCALAPPDATA%\\PhootFlow\\…`: cachés que se pueden rehacer."""
    return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), APP, *parts)


def default_root() -> str:
    """La carpeta PhootFlow de fábrica: `C:\\Users\\<usuario>\\PhootFlow`."""
    return os.path.join(os.path.expanduser("~"), APP)


# ------------------------------------------------------------------ rutas relativas (otro equipo, otro usuario)
def rel(path: str, root: str | None = None) -> str:
    """`path` relativa a `root` (con «/») si cuelga de ella; si no, a la carpeta del usuario («~/…»); si no, tal cual."""
    p = os.path.abspath(path)
    for base, pre in ((root, ""), (os.path.expanduser("~"), "~/")):
        if not base:
            continue
        b = os.path.abspath(base)
        try:
            if os.path.normcase(os.path.commonpath([p, b])) == os.path.normcase(b):
                r = os.path.relpath(p, b).replace("\\", "/")
                if pre:
                    return "~" if r == "." else pre + r
                return "" if r == "." else r
        except ValueError:                                 # otra unidad
            pass
    return p


def resolve(value: str, root: str | None = None) -> str:
    """Lo contrario de `rel`: «~/…» = la carpeta de este usuario; relativa = dentro de `root`; absoluta, tal cual."""
    if not value:
        return root or ""
    if value == "~" or value.startswith("~/"):
        return os.path.normpath(os.path.join(os.path.expanduser("~"), value[2:]))
    if os.path.isabs(value):
        return os.path.normpath(value)
    return os.path.normpath(os.path.join(root or os.path.expanduser("~"), value))


# ------------------------------------------------------------------ la carpeta del trabajo
def pointer(cfg_dir: str) -> dict:
    try:
        with open(os.path.join(cfg_dir, POINTER), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def write_pointer(cfg_dir: str, d: dict) -> None:
    os.makedirs(cfg_dir, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=cfg_dir, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(cfg_dir, POINTER))


def root(cfg_dir: str) -> str:
    """La carpeta del trabajo en uso: la que dice `carpeta.json`, o `cfg_dir` (lo de siempre)."""
    p = pointer(cfg_dir)
    return resolve(p["root"]) if p.get("root") else cfg_dir


def moved(cfg_dir: str) -> tuple[str, ...]:
    return tuple(x for x in pointer(cfg_dir).get("moved") or () if x in WORK)


def work_dir(cfg_dir: str, name: str) -> str:
    """Dónde está `name` (p. ej. «diseños», «dtf») del trabajo: en la carpeta PhootFlow si se llevó allí y se
    comprobó; si no, en `cfg_dir`, como siempre."""
    if name in moved(cfg_dir):
        return os.path.join(root(cfg_dir), *name.split("/"))
    return os.path.join(cfg_dir, *name.split("/"))
