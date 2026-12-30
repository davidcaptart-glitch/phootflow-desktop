"""La puerta única del Shell para llevar algo a otro módulo (sin Qt): `Shell.open_in(destino, ref, desde, volver)`.

Sustituye a las puertas que nacieron cada una para un caso (`open_from_flow`, `edit_in_studio`/`edit_in_edits`,
`studio_to_edits`); esas quedan como alias que llaman aquí (docs/hoja_de_ruta/enlace_modulos.md P1).

- `destino`: un entorno («studio»…), un workspace («ws:<id>»), «library», o `AUTO`/None = **su sitio**, el que da
  LIBRARY (`library.link.open_target` para un archivo, `entity_target` para una entidad); sin catálogo, por la
  extensión (`place_of`).
- `ref`: una ruta, un id de LIBRARY (`asset:<id>` o el id solo), una entidad («session:…», «lib:…») o una lista
  (se abre el primero que se pueda; Library recibe la entidad).
- `desde`: de dónde se viene (por defecto el módulo a la vista, o «library»).
- `volver`: ida y vuelta. True = al volver, regresar a `desde`; una función `volver(use: bool)` = la llama al volver
  (así hace Events con la revisión: aprueba y sigue con la siguiente). El viaje pendiente lo da `trip(shell)` (la
  banda «Volver…» de la sesión de diseño) y se cierra con `go_back(shell, use)`.
- `init` (solo Studio y Edits): ajustes de partida que manda Events (`edit_for_events`).

Nunca toca archivos: abre. La licencia la sigue decidiendo `Shell.switch` (la única puerta de entrada).
"""
from __future__ import annotations

import os
import sistema

AUTO = "auto"
LIBRARY = "library"
ENVS = ("events", "studio", "edits", "graphics", "vector", "flow", "fashion", "render", "forms", "sculpt")
# extensión → módulo que lo edita cuando no hay catálogo de LIBRARY (el mismo criterio que `library.link`)
DOC_EXT = {".pfvector": "vector", ".svg": "vector", ".dxf": "vector", ".dwg": "vector", ".pfflow": "flow", ".pffashion": "fashion",
           ".pfscene": "render", ".glb": "render", ".obj": "render",
           ".pfpart": "forms", ".pfweld": "forms", ".pfasm": "forms", ".pfform": "forms", ".step": "forms", ".stp": "forms", ".iges": "forms", ".igs": "forms",
           ".sldprt": "forms", ".prt": "forms", ".ipt": "forms", ".x_t": "forms", ".x_b": "forms",
           ".pfsculpt": "sculpt", ".phootflow": "events"}
TRIPS_MAX = 20


# ------------------------------------------------------------------ referencias
def _is_entity(ref: str) -> bool:
    return isinstance(ref, str) and ":" in ref.split("\\")[0].split("/")[0] and not ref.startswith("asset:") \
        and not os.path.splitdrive(ref)[0]


def _catalog(shell):
    """El catálogo de LIBRARY ya abierto por su pantalla, o uno nuevo si existe en disco; None si no hay."""
    scr = getattr(shell, "library_screen", None)
    cat = getattr(scr, "cat", None)
    if cat is not None:
        return cat, False
    cfg = getattr(shell, "cfg_dir", None) or _cfg_dir()
    if not cfg:
        return None, False
    try:
        from library import catalog as C
        path = C.default_path(cfg)
        if not os.path.exists(path):
            return None, False
        return C.Catalog(path), True
    except Exception:  # noqa: BLE001  (sin LIBRARY se decide por la extensión)
        return None, False


def _cfg_dir() -> str:
    import sys
    for mod in (sys.modules.get("__main__"), sys.modules.get("app")):
        if mod is not None and isinstance(getattr(mod, "CFG_DIR", None), str):
            return mod.CFG_DIR
    return ""


def _asset_path(cat, ref: str) -> tuple[str, str]:
    """(id, ruta) de un id de LIBRARY o de una ruta."""
    aid = ref[6:] if ref.startswith("asset:") else ref
    if cat is not None and not os.path.splitdrive(ref)[0] and not os.path.isabs(ref):
        a = cat.asset(aid)
        if a:
            return aid, a.get("path") or ""
    if os.path.exists(ref):
        try:
            from library import catalog as C
            return C.asset_id(ref), ref
        except Exception:  # noqa: BLE001
            return "", ref
    return aid, ""


def _is_photo(path: str) -> bool:
    try:
        import engine as E
        ext = os.path.splitext(path)[1].lower()
        return ext in E.RAW_EXT or ext in E.IMG_EXT
    except Exception:  # noqa: BLE001
        return os.path.splitext(path)[1].lower() in (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".arw", ".nef")


def place_of(path: str) -> str | None:
    """Su sitio por la extensión (sin LIBRARY): documentos a su módulo, carpetas a Events, fotos a Studio."""
    if os.path.isdir(path):
        return "events"
    ext = os.path.splitext(path)[1].lower()
    if ext in DOC_EXT:
        return DOC_EXT[ext]
    if ext == ".json" and os.path.basename(os.path.dirname(path)).lower().startswith("dise"):
        return "graphics"
    if _is_photo(path):
        return "studio"
    try:
        from workspaces import gate as WG
        ws = WG.workspace_for_file(path)
        if ws is not None:
            return ws.env
    except Exception:  # noqa: BLE001
        pass
    return None


# ------------------------------------------------------------------ ida y vuelta
def _trips(shell) -> list:
    return shell.__dict__.setdefault("_open_trips", [])


def trip(shell) -> dict | None:
    """El viaje pendiente (el último): {desde, destino, ref, label, band}; None si no hay vuelta. `band` = lo que enseña `trip_band`."""
    t = _trips(shell)
    if not t:
        return None
    x = t[-1]
    return {"desde": x["desde"], "destino": x["destino"], "ref": x["ref"], "label": x["label"], "band": getattr(x["cb"], "band", None)}


def go_back(shell, use: bool = True) -> bool:
    """Cierra el viaje pendiente: llama a su `volver(use)` o regresa a `desde`. False si no había viaje."""
    t = _trips(shell)
    if not t:
        return False
    x = t.pop()
    if callable(x["cb"]):
        x["cb"](use)
        return True
    return _go(shell, x["desde"])


def _go(shell, where: str) -> bool:
    if where == LIBRARY:
        import shell_wiring as SW
        return bool(SW.show_library(shell))
    return bool(where) and bool(shell.switch(where))


def _label(desde: str) -> str:
    names = {"events": "la revisión", "library": "Library"}
    return "Volver a " + names.get(desde, desde.upper() if desde in ENVS else desde.split(":")[-1])


def current(shell) -> str:
    """Dónde está el usuario: «library» si se ve su pantalla, si no el entorno o workspace activo."""
    scr = getattr(shell, "library_screen", None)
    stack = getattr(shell, "stack", None)
    if scr is not None and stack is not None and stack.currentWidget() is scr:
        return LIBRARY
    return getattr(shell, "env", "") or ""


def current_ref(shell) -> str | None:
    """«Lo que tienes a la vista»: el archivo elegido en Library («asset:<id>»), la foto de Events, Studio o Edits, el
    diseño de Graphics o el documento de Vector, Flow, Fashion, Render, Forms o Sculpt. None si no hay nada (las acciones solo cambian)."""
    where = current(shell)
    try:
        if where == LIBRARY:
            aid = getattr(getattr(shell.library_screen, "panel", None), "aid", None)
            return f"asset:{aid}" if aid else None
        view = getattr(shell, where, None) if where in ENVS else None
        if view is None:
            return None
        if where in ("events", "studio", "edits"):
            cur = getattr(view, "cur", None)
            return getattr(cur, "path", None) or None
        if where == "graphics":
            d = getattr(view, "d", None) or {}
            p = os.path.join(getattr(view, "ddir", ""), f"{d.get('id', '')}.json")
            return p if d.get("id") and os.path.isfile(p) else None
        if where == "fashion":
            doc = getattr(view, "doc", None)
            if not doc:
                return None
            import fashion_doc as FD
            p = FD.path_of(view.cfg, doc["id"])
            return p if os.path.isfile(p) else None
        if where == "forms" and (view.asm is not None or view.inside is not None):
            return None                            # ningún otro módulo abre aún un ensamblaje
        if where in ("render", "forms", "sculpt"):
            p = "" if view.fresh else view.path()
            return p if p and os.path.isfile(p) else None
        p = getattr(view, "path", None)        # vector, flow
        return p if p and os.path.isfile(p) else None
    except Exception:  # noqa: BLE001  (una vista a medio crear: nada a la vista)
        return None


# ------------------------------------------------------------------ la puerta
def place_in(shell, dest: str, path: str, desde: str | None = None) -> tuple[bool, str]:
    """Coloca el archivo `path` en lo que está abierto en `dest` («graphics»: enlazado si es un .pfvector, con
    `place_photo`; «flow»: a la biblioteca de Flow y a la página; «fashion»: arte enlazado en la prenda abierta). Siempre por `shell.switch` (la puerta de la
    licencia). Devuelve (hecho, motivo si no)."""
    if not path or not os.path.isfile(path):
        return False, "El archivo ya no está en su sitio."
    if dest not in ("graphics", "flow", "fashion"):
        return False, f"No se puede colocar en «{dest}»."
    if not shell.switch(dest):
        return False, ""
    view = getattr(shell, dest, None)
    if view is None:
        return False, "El módulo no está disponible."
    if dest == "graphics":
        return bool(view.place_photo(path)), ""
    if dest == "fashion":
        if view.add_design(path, quiet=True):
            return True, ""
        return False, "Abre o crea antes en FASHION un proyecto con una prenda."
    if not getattr(view, "doc", None):
        return False, "Abre o crea antes un documento en FLOW."
    recs = view.lib.import_files([path]) or []
    if not recs:
        return False, "FLOW no pudo añadir el archivo a su biblioteca."
    view.place_asset(recs[0])
    return True, ""


def open_in(shell, destino, ref, desde: str | None = None, volver=None, init: dict | None = None) -> bool:
    """Abre `ref` en `destino` (ver el módulo). True si se abrió."""
    refs = [r for r in (ref if isinstance(ref, (list, tuple)) else [ref]) if r]
    desde = desde or current(shell)
    dest = destino or AUTO
    if dest == LIBRARY:
        ok = _open_library(shell, refs)
    elif dest == AUTO:
        ok = _open_auto(shell, refs, init)
    else:
        ok = False
        cat, own = (None, False)
        try:
            for r in refs or [None]:
                if r is not None and not os.path.splitdrive(str(r))[0] and not os.path.isabs(str(r)) \
                        and not _is_entity(r) and cat is None:
                    cat, own = _catalog(shell)
                path = _asset_path(cat, r)[1] if r is not None and not _is_entity(r) else (r or "")
                ok = _open_env(shell, dest, path, init)
                if ok:
                    break
        finally:
            if own:
                cat.close()
    if ok and volver:
        t = _trips(shell)
        t.append({"desde": desde, "destino": dest, "ref": refs[0] if refs else None, "label": _label(desde),
                  "cb": volver if callable(volver) else None})
        del t[:-TRIPS_MAX]
    return ok


def _open_library(shell, refs) -> bool:
    import shell_wiring as SW
    ent = next((r for r in refs if _is_entity(r)), None)
    if not SW.show_library(shell, ent):
        return False
    scr = getattr(shell, "library_screen", None)
    asset = next((r for r in refs if not _is_entity(r)), None)
    if asset is not None and scr is not None and hasattr(scr, "pick_asset"):
        aid, _path = _asset_path(getattr(scr, "cat", None), asset)
        if aid:
            try:
                scr.pick_asset(aid)
            except Exception:  # noqa: BLE001  (no está en el catálogo: se ve Library igual)
                pass
    return True


def _open_auto(shell, refs, init) -> bool:
    cat, own = _catalog(shell)
    try:
        for r in refs:
            t = None
            if cat is not None:
                from library import link as LK
                if _is_entity(r):
                    t = LK.entity_target(cat, r)
                else:
                    aid, path = _asset_path(cat, r)
                    t = LK.open_target(cat, aid) if aid and cat.asset(aid) else None
                    if t is None and path:
                        env = place_of(path)
                        t = LK.Target("env", env, path) if env else LK.Target("system", "", path)
            elif not _is_entity(r) and os.path.exists(r):
                env = place_of(r)
                from types import SimpleNamespace
                t = SimpleNamespace(kind="env" if env else "system", env=env or "", path=r)
            if t is None:
                continue
            if t.kind == "session":
                shell.open_session_file(t.path)
                return True
            if t.kind == "workspace":
                return bool(shell.switch(t.env))
            if t.kind == "system":
                return _system(shell, t.path)
            if t.kind == "env":
                if t.env == "fashion" and not getattr(shell, "opens_fashion", False):
                    return _system(shell, t.path)
                if _open_env(shell, t.env, t.path, init):
                    return True
        return False
    finally:
        if own:
            cat.close()


def _system(shell, path: str) -> bool:
    """Con el programa que tenga el equipo (un PDF, un PNG exportado). Sustituible: `shell.open_system`."""
    fn = getattr(shell, "open_system", None)
    if callable(fn):
        return bool(fn(path))
    return os.path.exists(path) and sistema.open_path(path)


def _same(a: str, b: str) -> bool:
    return bool(a) and bool(b) and os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _open_env(shell, env: str, path: str, init: dict | None = None) -> bool:
    """Abre `path` en el módulo o workspace `env` (sin `path`: solo cambia a él con la carpeta de siempre)."""
    if env.startswith("ws:"):
        if path and os.path.isfile(path):
            from workspaces import registry as R
            ws, ext = R.get(env), os.path.splitext(path)[1].lower()
            if ws is not None and ext in (ws.file_ext.lower(), ws.extra.get("shares")):      # en el espacio que se pide, aunque lo comparta con otro
                view = shell._ws_views().get(env) if shell.switch(env) else None
                return bool(view is not None and hasattr(view, "open_path") and view.open_path(path))
        return bool(shell.switch(env))
    if env not in ENVS:
        return False
    if env == "events":
        if not path:
            return bool(shell.switch(env))
        target = path if (os.path.isdir(path) or path.lower().endswith(".phootflow")) else os.path.dirname(path)
        shell.open_session_file(target)
        return getattr(shell, "env", "") == "events"
    if not shell.switch(env):
        return False
    if not path:
        return True
    if env == "studio":
        if init is not None:
            return _events_trip(shell, shell.studio, path, init)
        shell.studio.open_folder(os.path.dirname(path))
        row = next((r for r, it in enumerate(shell.studio.items) if _same(it.path, path)), -1)
        if row >= 0:
            shell.studio.film.setCurrentRow(row)
        return row >= 0
    if env == "edits":
        if init is not None:
            return _events_trip(shell, shell.edits, path, init)
        folder = os.path.dirname(path)   # una foto de otra carpeta: antes, su carpeta (library §8.4)
        if folder and not _same(folder, getattr(shell.edits, "folder", "") or ""):
            shell.edits.open_folder(folder)
        return shell.edits.open_photo(path) is not False
    if env == "fashion":
        view = getattr(shell, "fashion", None)
        if view is None or not hasattr(view, "open_path"):
            return False
        return view.open_path(path) is not False
    view = getattr(shell, env)   # graphics, vector, flow, render, forms, sculpt
    if env == "forms" and init and init.get("layer"):      # una capa técnica de VECTOR, como croquis
        return view.open_drawing(path, init["layer"], init.get("name") or "") is not False
    return view.open_path(path) is not False


def _events_trip(shell, view, path: str, init: dict) -> bool:
    """Studio/Edits con los ajustes de Events y su propia banda de vuelta; cierra el viaje con `go_back`."""
    return view.edit_for_events(path, init, lambda: go_back(shell, True), lambda: go_back(shell, False)) is not False
