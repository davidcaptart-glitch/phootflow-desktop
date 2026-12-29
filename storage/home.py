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
import sys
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
             "online", "proteccion", POINTER, "usuarios", "usuarios.json")


def appdata(fallback: str = "~") -> str:
    """`%APPDATA%`; en Mac, `~/Library/Application Support` (la carpeta del usuario no: ahí está `default_root`, tu trabajo)."""
    if sys.platform == "darwin" and not os.environ.get("APPDATA"):
        fallback = "~/Library/Application Support"
    return os.environ.get("APPDATA") or os.path.expanduser(fallback)


def base(fallback: str = "~") -> str:
    """`%APPDATA%\\PhootFlow`: la del equipo (y la de la primera persona, sin mover nada)."""
    return os.path.join(appdata(fallback), APP)


def data(*parts: str, fallback: str = "~") -> str:
    """`%APPDATA%\\PhootFlow\\…`: lo protegido **de la persona activa** (D-447). Sin partes, el `cfg_dir` de siempre.
    Con una sola persona (o ninguna), la de siempre. Lo del equipo (`MACHINE`: modelos, licencia, servidor de la
    cuenta, perfiles de color y de lente) es de todas."""
    b = base(fallback)
    if parts and parts[0] in MACHINE:
        return os.path.join(b, *parts)
    return os.path.join(user_root(b), *parts)


# ------------------------------------------------------------------ una carpeta por persona (D-447)
USERS = "usuarios.json"           # en la del equipo: {"first": id, "active": id, "users": {id: {name, since}}}
USERS_DIR = "usuarios"
MACHINE = ("modelos", "licencia.json", "cuenta.json", USERS, USERS_DIR, "perfiles", "perfiles_lente",
           "perfiles_icc")
_left: set = set()                 # carpetas de personas que se dejaron en este proceso (lo suyo ya no corre)


def users(b: str | None = None) -> dict:
    try:
        with open(os.path.join(b or base(), USERS), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_users(b: str, d: dict) -> None:
    os.makedirs(b, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=b, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(b, USERS))


def _safe(uid: str) -> str:
    out = "".join(c if c.isalnum() or c in "-_" else "_" for c in str(uid))[:64]
    if not out.strip("_"):
        raise ValueError("Identificador de persona no válido")
    return out


def user_root(b: str | None = None, uid: str | None = None) -> str:
    """La carpeta de datos de `uid` (o de la activa). La primera persona usa la del equipo, como hasta hoy."""
    b = b or base()
    d = users(b)
    uid = d.get("active") if uid is None else uid
    if not uid or uid == d.get("first"):
        return b
    return os.path.join(b, USERS_DIR, _safe(uid))


def machine_dir(cfg_dir: str) -> str:
    """La carpeta del equipo para unos datos: la de siempre aunque `cfg_dir` sea la de otra persona (usuarios/<id>).
    Para lo que es del equipo y no de la persona (tabletas, pantallas)."""
    p = os.path.abspath(cfg_dir)
    parent = os.path.dirname(p)
    if os.path.basename(parent).lower() == USERS_DIR and os.path.isfile(os.path.join(os.path.dirname(parent), USERS)):
        return os.path.dirname(parent)
    return p


def active_user() -> str:
    return users().get("active") or ""


def user_for(account_id: str, name: str = "", b: str | None = None) -> str:
    """La persona de esta cuenta (la crea si no estaba). La primera que entra se queda con la carpeta de siempre."""
    b = b or base()
    d = users(b)
    uid = _safe(account_id)
    us = d.setdefault("users", {})
    if uid not in us:
        us[uid] = {"name": name, "since": __import__("time").time()}
        d.setdefault("first", uid)
        if not d.get("active"):
            d["active"] = uid
        _write_users(b, d)
    return uid


def switch_user(uid: str, close=None, b: str | None = None) -> str:
    """Cambiar de persona: primero se cierra lo de la actual (`close()`: lo abierto en la ventana) y se para lo que
    corre con sus datos (el espejo, la cola de subida, el historial), y luego se apunta la nueva. Lo de antes sigue
    en su carpeta, intacto. Hay que volver a abrir PhootFlow (sus módulos leyeron la carpeta al arrancar). Devuelve
    la carpeta de la nueva."""
    b = b or base()
    d = users(b)
    uid = _safe(uid)
    if uid not in (d.get("users") or {}):
        raise ValueError("Esa persona no ha entrado nunca en este equipo")
    old = user_root(b)
    if close is not None:
        close()
    stop_running(old)
    _left.add(os.path.normcase(os.path.abspath(old)))
    d["active"] = uid
    _write_users(b, d)
    new = user_root(b)
    _left.discard(os.path.normcase(os.path.abspath(new)))
    return new


def left(cfg_dir: str) -> bool:
    """¿Es de una persona que ya no está activa en este proceso? (lo que corre con sus datos tiene que parar)."""
    return bool(_left) and os.path.normcase(os.path.abspath(cfg_dir)) in _left


def stop_running(cfg_dir: str) -> None:
    """Para el espejo del modo Nube, la cola de subida y el historial de `cfg_dir`. Nunca lanza."""
    for fn in (_stop_cloud, _stop_queue, _stop_history):
        try:
            fn(cfg_dir)
        except Exception:  # noqa: BLE001
            pass


def _stop_cloud(cfg_dir):
    from storage import hooks as SHK
    SHK.stop(2.0)


def _stop_queue(cfg_dir):
    from storage import status as ST
    key = os.path.normcase(os.path.abspath(cfg_dir))
    st = ST.Storage._shared.pop(key, None)
    if st is not None:
        st.queue.stop(2.0)


def _stop_history(cfg_dir):
    import history_shell as HSH
    if HSH._STATE.get("cfg") == cfg_dir and HSH._STATE.get("store") is not None:
        HSH._STATE["store"].close()
        HSH._STATE.update(store=None, cfg="")


def models(*parts: str) -> str:
    return data("modelos", *parts)


def local(*parts: str) -> str:
    """`%LOCALAPPDATA%\\PhootFlow\\…`: cachés que se pueden rehacer."""
    own = "~/Library/Caches" if sys.platform == "darwin" else "~"
    return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser(own), APP, *parts)


def default_root() -> str:
    """La carpeta PhootFlow de fábrica: `C:\\Users\\<usuario>\\PhootFlow` (la de otra persona de PhootFlow en esta
    misma cuenta de Windows: «PhootFlow - <nombre>», D-447)."""
    d = users()
    uid = d.get("active")
    if uid and uid != d.get("first"):
        name = ((d.get("users") or {}).get(uid) or {}).get("name") or uid
        return os.path.join(os.path.expanduser("~"), f"{APP} - {_safe(name)}")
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
