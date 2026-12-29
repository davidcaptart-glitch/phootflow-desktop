"""Los ganchos que ponen los módulos para el modo híbrido (sin Qt; etapa S4). Nunca fallan ni frenan la ventana.

    import storage.hooks as SH
    SH.hold("events.export")   …   SH.release("events.export")    # la cola cede el paso mientras dura
    SH.after_stage(carpeta)                                        # al acabar una etapa: sube lo nuevo, si toca
    SH.after_files([rutas])                                        # solo esos archivos (lo exportado)
    SH.after_save([rutas], "graphics")                             # al guardar un proyecto (final=True al cerrar)
    SH.flush()                                                     # al salir: lo que quedó frenado

`after_stage` mira la configuración y, solo si alguna regla eligió el modo híbrido o el de caché, recorre la
carpeta en un hilo y lo pone en la cola (`storage.status.Storage.sync_folder`). Sin eso no hace nada: conectar
Drive no sube nada por sí solo. `start` retoma al arrancar lo que quedó en la cola la vez anterior.
"""
from __future__ import annotations

import os
import threading
import time

from storage import sync as SY

hold = SY.hold
release = SY.release
busy = SY.busy


def _cfg(cfg_dir: str | None) -> str:
    from storage import status as ST
    return cfg_dir or ST.default_cfg_dir()


def _wanted(cfg_dir: str) -> bool:
    """¿Alguna regla elige subir sola? (barato: no toca el disco más que almacenamiento.json)."""
    from storage import config as SC
    from storage import status as ST
    try:
        cfg = SC.load(cfg_dir)
    except Exception:
        return False
    return any(SC.MODE_ALIASES.get(r.get("mode"), r.get("mode")) in ST.FREE_MODES or r.get("backup") is True
               for r in cfg.get("rules", [])) or _disks(cfg)


def _disks(cfg: dict) -> bool:
    """¿Hay algún disco de copias con carpetas elegidas?"""
    return any(a.get("provider") == "external" and a.get("folders") for a in cfg.get("accounts", []))


_watch = None                                              # `storage.external.Watch` en marcha (uno por proceso)


def watch_disks(cfg_dir: str):
    """Pone a mirar los discos de copias (al enchufar uno, copia lo nuevo). Solo si hay alguno con carpetas."""
    global _watch
    from storage import config as SC
    from storage import external as EX
    if not _disks(SC.load(cfg_dir)):
        return None
    if _watch is None or _watch.cfg_dir != cfg_dir:
        if _watch is not None:
            _watch.stop()
        _watch = EX.Watch(cfg_dir)
    _watch.start()
    return _watch


# ------------------------------------------------------------------ copia de proyectos y documentos (D-428/D-429)
PROJECT_CATEGORIES = ("projects", "designs", "vectors", "documents", "presets", "resources")
NEVER = ("photos.raw", "photos.original", "backups")       # nunca por aquí: los originales tienen su pieza
# espacios cuyo proyecto guarda datos de otras personas (participantes, menores, consentimientos): suben con su
# `privado/` a «PhootFlow/Privado/<espacio>», que nunca se comparte (D-436, `storage.private`), salvo que el interruptor
# los deje solo en el equipo (`storage.setup.personal_cloud`). Los datos de caras, nunca.
PERSONAL = ("celebration", "sports", "portrait")
SAVE_GAP = 600.0                                           # como mucho una copia de cada archivo cada 10 min
_last: dict[str, float] = {}                               # ruta → última vez que se puso en la cola
_later: dict[str, tuple[str, str, str]] = {}               # ruta → (cfg, módulo, proyecto): frenadas, para flush
_save_lock = threading.Lock()


def backs_up(rule: dict) -> bool:
    """¿Esta regla resuelta (`config.resolve`) pide copia? Solo con una cuenta elegida por el usuario y, además, un
    modo híbrido o de caché elegido, o `backup` encendido. Conectar una cuenta sola no sube nada."""
    from storage import status as ST
    why = rule.get("why") or {}
    if not (rule.get("account") and why.get("account")):
        return False
    return bool((rule.get("mode") in ST.FREE_MODES and why.get("mode")) or
                (rule.get("backup") is True and why.get("backup")))


def project_reason(path: str, category: str) -> str | None:
    """Por qué este archivo no entra en la copia de proyectos (o None)."""
    if SY.is_sidecar(path):
        return SY.blocked_reason(path)                     # la edición de una foto (Studio, Edits)
    if category in NEVER or category not in PROJECT_CATEGORIES:
        return "No es un proyecto ni un documento"
    if os.path.splitext(path)[1].lower() == ".zip" and "originales" in os.path.basename(path).lower():
        return "Es un ZIP de originales"
    return SY.blocked_reason(path)


def _category(st, path: str) -> str:
    if SY.is_sidecar(path):
        return "projects"                                  # la edición de una foto, también sus capas en PNG
    try:
        f = st.reg.by_path(path)
        if f and f.get("category"):
            return f["category"]
    except Exception:
        pass
    c = SY.guess_category(path)
    ext = os.path.splitext(path)[1].lower()
    if not c and ext == ".json":
        c = "designs"                                      # los diseños de Graphics son .json
    elif not c and ext.startswith(".pf"):
        c = "projects"                                     # el proyecto de cualquier espacio
    return c


def _save_now(cfg: str, items: list[tuple]) -> str | None:
    """Pone en la cola lo que toca de `items` = [(ruta, módulo, proyecto, base)]. Devuelve el trabajo o None."""
    from storage import config as SC
    from storage import status as ST
    st = ST.Storage.for_cfg(cfg)
    conf = st.config()
    from storage import private as PV
    from storage import setup as SU
    jid = None
    groups: dict[tuple[str, str], list] = {}
    todo = []
    for path, module, project, base in items:
        if module in PERSONAL:
            if not SU.personal_cloud(conf):
                continue                                   # el interruptor: solo en este equipo
            project = PV.project_for(module)
            todo += [(x, module, project, base) for x in [path] + PV.extra_files(path)]
        else:
            todo.append((path, module, project, base))
    for path, module, project, base in todo:
        if not os.path.isfile(path) or PV.is_face_data(path) or PV.is_body_data(path):
            continue
        cat = _category(st, path)
        if project_reason(path, cat):
            continue
        proj = project or module or "Documentos"
        if not backs_up(SC.resolve(conf, cat, project=proj)):
            continue
        fs = st.status_many(paths=[path], project=proj).get(path)
        if fs is None or fs.state == "upload" or not fs.can("upload"):
            continue                                       # ya en camino, o no se puede (en conflicto…)
        if fs.category != cat:
            fs.category = cat
        groups.setdefault((base or os.path.dirname(path), proj), []).append((path, fs))
    for (base, proj), want in groups.items():
        j = st._enqueue("upload", want, None, base, proj, False)
        jid = jid or j
    if jid:
        st.queue.start()
    return jid


def after_save(files, module: str, cfg_dir: str | None = None, final: bool = False, project: str = "",
               base: str = "", clock=time.monotonic) -> threading.Thread | None:
    """Al guardar (o al cerrar, `final=True`) un proyecto o documento de un módulo: lo copia a la nube en segundo
    plano si su regla lo pide (`backs_up`). Va a `PhootFlow/<estructura con {project} = módulo>/<nombre>` por la cola
    de siempre: nunca pisa (lo anterior, a «Versiones anteriores»). Freno: cada archivo como mucho cada `SAVE_GAP`
    s; lo frenado sube al cerrar o con `flush()`. Nunca un original ni lo que vive en carpetas ocultas. `base` =
    la carpeta desde la que se cuenta la ruta en la nube (los espacios: `proyectos/`, para que cada proyecto lleve
    su carpeta)."""
    files = [f for f in files or () if isinstance(f, str) and f]
    try:
        cfg = _cfg(cfg_dir)
        if not files or not _wanted(cfg):
            return None
    except Exception:
        return None
    now = clock()
    go = []
    with _save_lock:
        for f in files:
            k = os.path.normcase(os.path.abspath(f))
            if final or now - _last.get(k, -SAVE_GAP) >= SAVE_GAP:
                _last[k] = now
                _later.pop(k, None)
                go.append((f, module, project, base))
            else:
                _later[k] = (cfg, module, project, base)
    if not go:
        return None
    return _run(cfg, go, "phootflow-after-save")


def _run(cfg: str, items, name: str) -> threading.Thread:
    def run():
        try:
            _save_now(cfg, items)
        except Exception as e:                       # noqa: BLE001 - nunca rompe el guardado del módulo
            try:
                import errores
                errores.report(e, nivel="aviso", accion="storage.after_save")
            except Exception:
                pass
    t = threading.Thread(target=run, name=name, daemon=True)
    t.start()
    return t


def flush(clock=time.monotonic) -> list[threading.Thread]:
    """Sube ya lo que el freno dejó para luego (al salir de PhootFlow). Devuelve los hilos."""
    with _save_lock:
        later = dict(_later)
        _later.clear()
        now = clock()
        for k in later:
            _last[k] = now
    by_cfg: dict[str, list] = {}
    for k, (cfg, module, project, base) in later.items():
        by_cfg.setdefault(cfg, []).append((k, module, project, base))
    return [_run(cfg, items, "phootflow-save-flush") for cfg, items in by_cfg.items()]


def after_stage(folder: str, cfg_dir: str | None = None, project: str = "") -> threading.Thread | None:
    """Al acabar una etapa (exportar, archivar…): en segundo plano, sube lo nuevo de `folder` si su modo es el
    híbrido o el de caché. Devuelve el hilo (o None si no había nada que hacer)."""
    try:
        cfg = _cfg(cfg_dir)
        if not folder or not _wanted(cfg):
            return None
    except Exception:
        return None

    def run():
        try:
            from storage import status as ST
            st = ST.Storage.for_cfg(cfg)
            if st.sync_folder(folder, project=project):
                st.queue.start()
        except Exception as e:                       # noqa: BLE001 - nunca rompe la etapa que acaba de terminar
            try:
                import errores
                errores.report(e, nivel="aviso", accion="storage.after_stage")
            except Exception:
                pass
    t = threading.Thread(target=run, name="phootflow-after-stage", daemon=True)
    t.start()
    return t


def after_files(files, cfg_dir: str | None = None, project: str = "") -> threading.Thread | None:
    """Como `after_stage`, pero solo con esos archivos (lo que acaba de exportar un módulo: nunca recorre la carpeta
    donde cayeron, que puede ser el Escritorio). Cada uno sube si su modo, elegido por el usuario, es híbrido o
    de caché."""
    files = [f for f in files or () if isinstance(f, str)]
    try:
        cfg = _cfg(cfg_dir)
        if not files or not _wanted(cfg):
            return None
    except Exception:
        return None

    def run():
        try:
            import os
            from storage import config as SC
            from storage import status as ST
            st = ST.Storage.for_cfg(cfg)
            conf = st.config()
            from storage import originals as ORIG
            res = st.status_many(paths=[f for f in files if os.path.isfile(f)
                                        and (ORIG.enabled(conf) or not SY.is_original(f))], project=project)
            want = []
            for p, fs in res.items():
                r = SC.resolve(conf, fs.category or "*", project=project)
                if r["mode"] in ST.FREE_MODES and r["why"].get("mode") and r["account"] and fs.can("upload"):
                    want.append((p, fs))
            if want and st._enqueue("upload", want, None, None, project, False):
                st.queue.start()
        except Exception as e:                       # noqa: BLE001
            try:
                import errores
                errores.report(e, nivel="aviso", accion="storage.after_files")
            except Exception:
                pass
    t = threading.Thread(target=run, name="phootflow-after-files", daemon=True)
    t.start()
    return t


def start(cfg_dir: str | None = None) -> bool:
    """Al arrancar: si quedó algo en la cola, la pone en marcha, y mira los discos de copias. True si arrancó."""
    try:
        cfg = _cfg(cfg_dir)
        try:
            watch_disks(cfg)
        except Exception:  # noqa: BLE001
            pass
        import os
        from storage.sync import FILE
        if not os.path.exists(os.path.join(cfg, FILE)):
            return False                                  # sin cola no se crea nada
        from storage import status as ST
        st = ST.Storage.for_cfg(cfg)
        if st.queue.pending():
            st.queue.start()
            return True
    except Exception:
        pass
    return False


def start_in_background(cfg_dir: str | None = None) -> threading.Thread | None:
    """Lo que llama el Shell al arrancar: sin ninguna regla de modo híbrido o de caché no hace nada (ni abre la
    cola); si la hay, mira la cola en un hilo y la pone en marcha si quedó algo. Nunca lanza."""
    try:
        cfg = _cfg(cfg_dir)
        from storage import cloud_mode as CM
        CM.start(cfg)                                     # modo Nube (D-437): el espejo, si está encendido
        if not _wanted(cfg):
            return None
    except Exception:
        return None
    t = threading.Thread(target=start, args=(cfg,), name="phootflow-sync-start", daemon=True)
    t.start()
    return t


def stop(timeout: float = 5.0) -> None:
    """Al cerrar la ventana: deja en la cola lo que el freno de `after_save` tenía para luego y para las colas en
    marcha (lo que se estaba subiendo se retoma la próxima vez)."""
    try:
        from storage import cloud_mode as CM
        CM.stop()
    except Exception:
        pass
    try:
        for t in flush():
            t.join(timeout)
    except Exception:
        pass
    global _watch
    if _watch is not None:
        try:
            _watch.stop()
        except Exception:
            pass
        _watch = None
    try:
        from storage import status as ST
        for st in list(ST.Storage._shared.values()):
            try:
                st.queue.stop(timeout)
            except Exception:
                pass
    except Exception:
        pass
