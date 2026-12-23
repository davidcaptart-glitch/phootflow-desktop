"""Los ganchos que ponen los módulos para el modo híbrido (sin Qt; etapa S4). Nunca fallan ni frenan la ventana.

    import storage.hooks as SH
    SH.hold("events.export")   …   SH.release("events.export")    # la cola cede el paso mientras dura
    SH.after_stage(carpeta)                                        # al acabar una etapa: sube lo nuevo, si toca
    SH.after_files([rutas])                                        # solo esos archivos (lo exportado)

`after_stage` mira la configuración y, solo si alguna regla eligió el modo híbrido o el de caché, recorre la
carpeta en un hilo y lo pone en la cola (`storage.status.Storage.sync_folder`). Sin eso no hace nada: conectar
Drive no sube nada por sí solo. `start` retoma al arrancar lo que quedó en la cola la vez anterior.
"""
from __future__ import annotations

import threading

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
    return any(SC.MODE_ALIASES.get(r.get("mode"), r.get("mode")) in ST.FREE_MODES for r in cfg.get("rules", []))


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
            res = st.status_many(paths=[f for f in files if os.path.isfile(f)], project=project)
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
    """Al arrancar: si quedó algo en la cola, la pone en marcha. True si arrancó."""
    try:
        cfg = _cfg(cfg_dir)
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
        if not _wanted(cfg):
            return None
    except Exception:
        return None
    t = threading.Thread(target=start, args=(cfg,), name="phootflow-sync-start", daemon=True)
    t.start()
    return t


def stop(timeout: float = 5.0) -> None:
    """Al cerrar la ventana: para las colas en marcha (lo que se estaba subiendo se retoma la próxima vez)."""
    try:
        from storage import status as ST
        for st in list(ST.Storage._shared.values()):
            try:
                st.queue.stop(timeout)
            except Exception:
                pass
    except Exception:
        pass
