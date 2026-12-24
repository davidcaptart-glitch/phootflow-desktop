"""Lo exportado fuera de las carpetas que LIBRARY lee (decisión D3 de `docs/hoja_de_ruta/enlace_modulos.md`; sin Qt).

LIBRARY se entera sola de lo que cada módulo guarda en sus sitios (`library.modules`). Lo que se exporta a otra parte
(un PNG de Graphics en el escritorio, «Exportar lo que ves» a una carpeta del cliente) se lo cuenta el módulo con una
sola llamada, que **nunca bloquea ni falla**:

    from library import exports as LX
    LX.record_export(ruta_exportada, derived_from=ruta_de_partida, module="graphics")

Va a una cola que atiende un hilo con su propia conexión al catálogo: el archivo se da de alta por referencia (nunca
se copia ni se toca) y la relación «derivada de» entra **confirmada** (es un hecho, no una suposición). Si algo falla
(sin disco, catálogo ocupado, archivo ya borrado), se apunta en `errors()` y el módulo no se entera. Llamarla para algo
que LIBRARY ya lee no hace daño: es el mismo id (`catalog.asset_id`).
"""
from __future__ import annotations

import atexit
import os
import queue
import threading
import time

from library import catalog as C

_QUEUE: "queue.Queue[dict | None]" = queue.Queue()
_LOCK = threading.Lock()
_WORKER: threading.Thread | None = None
_ERRORS: list[str] = []
MAX_ERRORS = 50
RETRIES = 3


def default_cfg_dir() -> str:
    return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "PhootFlow")


def record_export(path: str, derived_from: str | list | None = None, module: str = "", workspace: str = "",
                  cfg_dir: str | None = None) -> None:
    """Apunta un archivo exportado (y de qué sale) en LIBRARY, en segundo plano. Nunca lanza."""
    try:
        if not path:
            return
        src = [derived_from] if isinstance(derived_from, str) else list(derived_from or [])
        _QUEUE.put({"path": os.path.abspath(path), "src": [os.path.abspath(p) for p in src if p],
                    "module": str(module or ""), "workspace": str(workspace or ""),
                    "cfg": cfg_dir or default_cfg_dir(), "at": time.time()})
        _ensure_worker()
    except Exception as exc:                       # noqa: BLE001  (nunca molesta al módulo)
        _error(f"cola: {exc}")


def flush(timeout: float = 10.0) -> bool:
    """Espera a que la cola se vacíe (pruebas y al cerrar PhootFlow). True si dio tiempo."""
    end = time.time() + timeout
    while time.time() < end:
        if _QUEUE.unfinished_tasks == 0:
            return True
        time.sleep(0.02)
    return _QUEUE.unfinished_tasks == 0


def errors() -> list[str]:
    return list(_ERRORS)


def _error(text: str) -> None:
    _ERRORS.append(text)
    del _ERRORS[:-MAX_ERRORS]


def _ensure_worker() -> None:
    global _WORKER
    with _LOCK:
        if _WORKER is None or not _WORKER.is_alive():
            _WORKER = threading.Thread(target=_run, name="library-exports", daemon=True)
            _WORKER.start()


@atexit.register
def shutdown(timeout: float = 5.0) -> None:
    """Al terminar el proceso: acaba lo que hay en la cola y cierra el hilo y su catálogo. Si siguiera dentro de
    sqlite mientras Python se apaga, el proceso se caía al salir (access violation). Nunca lanza."""
    try:
        w = _WORKER
        if w is None or not w.is_alive():
            return
        flush(timeout)
        _QUEUE.put(None)
        w.join(timeout)
    except Exception:                              # noqa: BLE001
        pass


def _run() -> None:
    cats: dict[str, C.Catalog] = {}
    try:
        while True:
            try:
                job = _QUEUE.get(timeout=30)
            except queue.Empty:
                return                             # sin trabajo: el hilo se va (volverá con la próxima llamada)
            if job is None:                        # `shutdown`
                _QUEUE.task_done()
                return
            try:
                for attempt in range(RETRIES):
                    try:
                        cat = cats.get(job["cfg"])
                        if cat is None:
                            cat = cats[job["cfg"]] = C.Catalog(C.default_path(job["cfg"]))
                        _apply(cat, job)
                        break
                    except Exception as exc:       # noqa: BLE001  (catálogo ocupado: otro intento)
                        if attempt == RETRIES - 1:
                            _error(f"{job['path']}: {exc}")
                        time.sleep(0.2 * (attempt + 1))
            finally:
                _QUEUE.task_done()
    finally:
        for cat in cats.values():
            try:
                cat.close()
            except Exception:                      # noqa: BLE001
                pass


def _apply(cat: C.Catalog, job: dict) -> None:
    if not os.path.isfile(job["path"]):
        _error(f"{job['path']}: ya no existe")
        return
    a = cat.add_asset(job["path"], module=job["module"] or "file", workspace=job["workspace"], source="export",
                      by=job["module"], origin={"exported": job["at"]})
    for src in job["src"]:
        if not os.path.isfile(src):
            continue
        s = cat.by_path(src) or cat.add_asset(src, source="export", by=job["module"])
        if s["id"] != a["id"]:
            cat.relate(a["ref"], "derived_from", s["ref"], source="export", by=job["module"])
