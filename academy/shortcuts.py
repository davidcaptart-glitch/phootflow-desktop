"""ACADEMY E1 · perfiles de atajos de teclado (sin Qt; diseño en docs/academy_arquitectura.md §5, ShortcutProfile).

Perfil = {"schema": 1, "id", "name", "inspired_by", "bindings": {id de acción: [teclas]}} — solo lo que cambia
respecto a las teclas por defecto del registro (`actions.registry`); `[]` = esa acción sin tecla.

- Incluidos en `assets/academy/atajos/<id>.json` (el «PhootFlow» de siempre, sin cambios); los del usuario en
  `%APPDATA%\\PhootFlow\\academy\\atajos\\<id>.json`, que mandan por id (borrar la copia restaura el incluido).
- El activo se guarda en `academy\\atajos\\activo.json`; `activate` lo pone en `actions.keymap`, de donde lo lee
  `actions.bind.keys_for` (menús, QShortcut del registro, Ctrl+K). Las teclas instaladas se crean al abrir cada
  módulo: un cambio vale del todo al volver a abrir PhootFlow.
- `editable(acción)`: si un perfil cambia de verdad esa tecla. Las `via="host"` que la ventana instala por su cuenta
  (hoy: Supr/Retroceso de los lienzos y las del Shell) se ven pero no se cambian (`FIXED_WHY`). Vector lee todas las
  suyas con `keys_for` (la ventana, `VectorView._shortcuts`, y las herramientas, `vector_canvas.tool_keys`).
- `conflicts(perfil)` = `registry.conflicts` con el perfil puesto; `clashes(perfil, acción, tecla)` = con quién
  chocaría una tecla al editarla. Nunca se guarda un perfil con conflictos que antes no había.
- `.pfatajos` = un perfil en JSON para llevarlo a otro equipo (al importar, nunca pisa un id).
"""
from __future__ import annotations

import json
import os
import trash
import re
import time

from actions import keymap as KM
from actions import nav3d
from actions import registry as R

SCHEMA = 1
EXT = ".json"
EXPORT_EXT = ".pfatajos"
DEFAULT = "phootflow"
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(HERE, "assets", "academy", "atajos")
# acciones via="host" cuya ventana ya pone sus teclas con `keys_for` (flow.py y fashion.py)
HOST_READS = {"flow." + x for x in ("edit.undo", "edit.redo", "file.save", "edit.duplicate", "edit.group",
                                     "edit.ungroup", "view.fit", "file.export", "file.present", "file.present_here",
                                     "add.vectorize")} | {"fashion.edit.undo", "fashion.edit.redo",
                                                          "fashion.file.save_version"}
HOST_PREFIXES = ("vector.",)        # módulos cuya ventana instala todas sus teclas `via="host"` con keys_for
HOST_FIXED = {"vector.edit.delete"}  # Supr/Retroceso del lienzo de Vector: las lee su keyPressEvent
FIXED_WHY = "La pone la ventana del módulo: no se puede cambiar aún."
_ID_RE = re.compile(r"[^a-z0-9_-]+")


class ShortcutError(ValueError):
    pass


def _dir(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "academy", "atajos")


def slug(name: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", (name or "").strip().lower()).encode("ascii", "ignore").decode()
    s = _ID_RE.sub("-", s).strip("-")
    return s or "perfil"


# ------------------------------------------------------------------ acciones
def editable(a: R.Action) -> bool:
    """Un perfil cambia de verdad su tecla (la instala `actions.bind` o una ventana que la lee de ahí)."""
    if a.kind == "gesture" or a.env == R.SHELL and a.via == "host":
        return False
    return (a.via in ("shortcut", "menu") or a.id in HOST_READS or a.id.split(".", 1)[1] in nav3d.CANVAS
            or a.id.startswith(HOST_PREFIXES) and a.id not in HOST_FIXED)


def normalize(keys) -> list[str]:
    out = []
    for k in keys or ():
        k = R.normalize_key(str(k).strip()) if str(k).strip() else ""
        if k and k not in out:
            out.append(k)
    return out


def clean(p: dict) -> dict:
    """Perfil saneado. Conserva claves y acciones que no conoce (de otra versión o de un módulo que no está)."""
    if not isinstance(p, dict):
        raise ShortcutError("no es un perfil de atajos de PhootFlow")
    out = dict(p)
    out["schema"] = SCHEMA
    out["id"] = slug(str(p.get("id") or p.get("name") or ""))
    out["name"] = str(p.get("name") or out["id"]).strip()
    out["inspired_by"] = str(p.get("inspired_by") or "")
    b = p.get("bindings") if isinstance(p.get("bindings"), dict) else {}
    out["bindings"] = {str(k): normalize(v if isinstance(v, (list, tuple)) else [v]) for k, v in b.items()}
    return out


def keymap(p: dict | None) -> dict:
    """id → teclas en vigor con el perfil (solo las que cambia)."""
    R.load_builtin()
    out = {}
    for aid, keys in ((p or {}).get("bindings") or {}).items():
        a = R.get(aid)
        if a is not None and editable(a):
            out[aid] = tuple(keys)
    return out


def effective(aid: str, p: dict | None) -> tuple:
    a = R.get(aid)
    if a is None:
        return ()
    return keymap(p).get(aid, a.keys)


def conflicts(p: dict | None) -> list[tuple[str, str, list[str]]]:
    return R.conflicts(keymap(p) or None)


def new_conflicts(p: dict) -> list[tuple[str, str, list[str]]]:
    """Los conflictos que el perfil añade a los que ya traen las teclas por defecto."""
    base = {(k, e, tuple(sorted(ids))) for k, e, ids in R.conflicts()}
    return [c for c in conflicts(p) if (c[0], c[1], tuple(sorted(c[2]))) not in base]


def clashes(p: dict | None, aid: str, key: str) -> list[str]:
    """Las acciones que ya usan `key` donde valdría para `aid` (su entorno y el Shell; si es del Shell, todos)."""
    a = R.get(aid)
    if a is None:
        return []
    k = R.normalize_key(key)
    out = []
    for b in R.actions():
        if b.id == aid or b.kind == "gesture":
            continue
        if not (b.env == a.env or b.env == R.SHELL or a.env == R.SHELL):
            continue
        if k in {R.normalize_key(x) for x in effective(b.id, p)}:
            out.append(b.id)
    return out


def set_keys(p: dict, aid: str, keys) -> dict:
    """Pone las teclas de una acción en el perfil (iguales a las de por defecto = se quita del perfil)."""
    a = R.get(aid)
    if a is None:
        raise ShortcutError(f"Acción desconocida: {aid}")
    if not editable(a):
        raise ShortcutError(FIXED_WHY)
    keys = normalize(keys)
    b = dict(p.get("bindings") or {})
    if keys == normalize(a.keys):
        b.pop(aid, None)
    else:
        b[aid] = keys
    return dict(p, bindings=b)


def changed(p: dict) -> list[tuple[str, tuple, tuple]]:
    """[(id, por defecto, en el perfil)] de lo que el perfil cambia y existe."""
    out = []
    for aid, keys in keymap(p).items():
        out.append((aid, R.get(aid).keys, keys))
    return out


def rows(p: dict | None, env: str | None = None, query: str = "") -> list[dict]:
    """Filas para el editor: env, id, nombre, teclas por defecto y en vigor, si cambia y si se puede cambiar."""
    from actions import bind as AB
    R.load_builtin()
    q = query.strip().lower()
    km = keymap(p)
    out = []
    for a in R.actions(env):
        if a.kind == "gesture":
            continue
        keys = km.get(a.id, a.keys)
        if not a.keys and not keys and not editable(a):
            continue
        if q and q not in " ".join([a.name, a.id, " ".join(keys), a.keywords]).lower():
            continue
        out.append({"env": a.env, "module": AB.ENV_NAMES.get(a.env, a.env), "id": a.id, "name": a.name,
                    "default": a.keys, "keys": keys, "changed": a.id in km, "editable": editable(a)})
    return out


def help_rows(envs, p: dict | None = None) -> list[tuple[str, str]]:
    """(qué hace, teclas) en vigor de los entornos pedidos (la ayuda generada de E1)."""
    from actions import bind as AB
    if p is None:
        km = KM.active()
    else:
        km = keymap(p)
    out = []
    for e in envs:
        for a in R.actions(e):
            keys = km.get(a.id, a.keys)          # los gestos («Espacio + arrastrar») salen con su texto
            if keys:
                out.append((a.name, AB.display_keys(keys)))
    return out


# ------------------------------------------------------------------ almacén
def builtin() -> dict[str, dict]:
    out = {}
    if os.path.isdir(ASSETS):
        for fn in sorted(os.listdir(ASSETS)):
            if fn.endswith(EXT):
                try:
                    with open(os.path.join(ASSETS, fn), encoding="utf-8") as f:
                        p = clean(json.load(f))
                    p["origin"] = "incluido"
                    out[p["id"]] = p
                except (OSError, ValueError):
                    continue
    return out


def profiles(cfg_dir: str) -> dict[str, dict]:
    """Todos: los incluidos y los propios (que mandan por id)."""
    out = builtin()
    d = _dir(cfg_dir)
    if os.path.isdir(d):
        for fn in sorted(os.listdir(d)):
            if not fn.endswith(EXT) or fn == "activo.json":
                continue
            try:
                with open(os.path.join(d, fn), encoding="utf-8") as f:
                    p = clean(json.load(f))
            except (OSError, ValueError):
                continue
            p["origin"] = "modificado" if p["id"] in out else "propio"
            out[p["id"]] = p
    return out


def get(cfg_dir: str, pid: str) -> dict | None:
    return profiles(cfg_dir).get(pid)


def _write(path: str, data: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def save(cfg_dir: str, p: dict, allow_conflicts: bool = False) -> dict:
    p = clean(p)
    bad = new_conflicts(p)
    if bad and not allow_conflicts:
        k, env, ids = bad[0]
        raise ShortcutError(f"«{k}» haría dos cosas a la vez en {env}: " + ", ".join(ids))
    data = {k: v for k, v in p.items() if k != "origin"}
    data["modified"] = time.time()
    _write(os.path.join(_dir(cfg_dir), p["id"] + EXT), data)
    if active_id(cfg_dir) == p["id"]:
        KM.set_active(keymap(p))
    return get(cfg_dir, p["id"])


def new_profile(cfg_dir: str, name: str, base: str | None = None, inspired_by: str = "") -> dict:
    """Perfil nuevo (copia de `base` si se da), con un id libre."""
    have = profiles(cfg_dir)
    src = have.get(base or "") or {"bindings": {}}
    pid, n = slug(name), 2
    while pid in have:
        pid, n = f"{slug(name)}-{n}", n + 1
    return save(cfg_dir, {"id": pid, "name": name.strip() or pid, "inspired_by": inspired_by or
                          src.get("inspired_by", ""), "bindings": dict(src.get("bindings") or {})},
                allow_conflicts=True)


def delete(cfg_dir: str, pid: str) -> bool:
    """Borra el propio (o la copia modificada de un incluido, que vuelve a ser el de siempre)."""
    path = os.path.join(_dir(cfg_dir), pid + EXT)
    if not os.path.isfile(path):
        return False
    trash.remove(path)
    if active_id(cfg_dir) == pid and pid not in builtin():
        set_active(cfg_dir, DEFAULT)
    else:
        activate(cfg_dir)
    return True


def active_id(cfg_dir: str) -> str:
    try:
        with open(os.path.join(_dir(cfg_dir), "activo.json"), encoding="utf-8") as f:
            return str(json.load(f).get("active") or DEFAULT)
    except (OSError, ValueError, AttributeError):
        return DEFAULT


def set_active(cfg_dir: str, pid: str) -> dict:
    p = get(cfg_dir, pid)
    if p is None:
        raise ShortcutError(f"No hay ningún perfil «{pid}».")
    _write(os.path.join(_dir(cfg_dir), "activo.json"), {"active": pid})
    KM.set_active(keymap(p))
    return p


def activate(cfg_dir: str) -> dict:
    """Pone en vigor el perfil activo guardado (el de siempre si no hay o falta)."""
    p = get(cfg_dir, active_id(cfg_dir)) or get(cfg_dir, DEFAULT) or {"bindings": {}}
    KM.set_active(keymap(p))
    return p


def export(cfg_dir: str, pid: str, path: str) -> str:
    p = get(cfg_dir, pid)
    if p is None:
        raise ShortcutError(f"No hay ningún perfil «{pid}».")
    if not path.lower().endswith(EXPORT_EXT):
        path += EXPORT_EXT
    _write(path, {k: v for k, v in p.items() if k != "origin"})
    return path


def import_file(cfg_dir: str, path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        p = clean(json.load(f))
    have = profiles(cfg_dir)
    base, n = p["id"], 2
    while p["id"] in have:
        p["id"], n = f"{base}-{n}", n + 1
    return save(cfg_dir, p, allow_conflicts=True)
