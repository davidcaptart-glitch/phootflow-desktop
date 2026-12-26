"""El historial por acciones (`history/`) puesto en marcha en PhootFlow (sin Qt).

- `start(cfg_dir)`: abre el almacén (`%APPDATA%\\PhootFlow\\historial`) e instala los Tracker de cada entorno
  (`history.live.install`, escucha `actions.bind`). Una vez por proceso; `store()` lo devuelve. Sin él, nada se apunta.
- Límites de Ajustes › Almacenamiento y nube (`ajustes.json` → `history`): `limits(cfg)` = (por archivo, total) en
  bytes. Los usan la limpieza (`cleanup`, en un hilo al arrancar y cada hora) y `budget(cfg)` (lo ocupado frente al
  tope elegido en Ajustes; sin almacén abierto lo lee sin crearlo).
- `usage(cfg)` = lo que ocupa el historial de versiones en total: este historial + las carpetas `versiones` de los
  módulos (`app_settings.versions_usage`). Lo leen Ajustes y el aviso de `settings_link.notices` (≥ 90 %).
"""
from __future__ import annotations

import os
import threading

CLEAN_EVERY = 3600.0          # s
_STATE: dict = {"store": None, "cfg": "", "timer": None}
_LOCK = threading.Lock()


def limits(cfg_dir: str) -> tuple[int, int]:
    """(bytes por archivo, bytes en total) de Ajustes."""
    import app_settings as AS
    p = AS.load_prefs(cfg_dir).get("history", {})
    try:
        per = int(float(p.get("per_file_mb", 250)) * 1024 ** 2)
    except (TypeError, ValueError):
        per = 250 * 1024 ** 2
    try:
        tot = int(float(p.get("total_gb", 5)) * 1024 ** 3)
    except (TypeError, ValueError):
        tot = 5 * 1024 ** 3
    return max(per, 1), max(tot, 1)


def _dir(cfg_dir: str) -> str:
    from history import store as HS
    return HS.default_dir(cfg_dir)


def store():
    """El almacén abierto por `start`, o None."""
    return _STATE["store"]


def start(cfg_dir: str, background: bool = True, clean: bool = True):
    """Abre el historial e instala los Tracker. Idempotente. Devuelve el almacén (None si no se pudo)."""
    with _LOCK:
        st = _STATE["store"]
        if st is not None and _STATE["cfg"] == cfg_dir:
            return st
        from history import live as HL
        from history import store as HS
        try:
            st = HS.HistoryStore.for_cfg(cfg_dir)
        except Exception:   # noqa: BLE001 — sin historial, PhootFlow sigue como antes
            import traceback
            traceback.print_exc()
            return None
        st.signer = lambda: signer(cfg_dir)
        HL.install(st, background=background)
        _STATE.update(store=st, cfg=cfg_dir)
    if clean:
        schedule_cleanup(cfg_dir)
    return st


def stop() -> None:
    """Desinstala (pruebas)."""
    with _LOCK:
        t = _STATE.get("timer")
        if t is not None:
            t.cancel()
        st = _STATE["store"]
        if st is not None:
            from history import live as HL
            for env in ("graphics", "studio", "edits", "vector", "fashion", "flow", "events", "render", "forms", "sculpt"):
                tr = HL.tracker(env)
                if tr is not None:
                    tr.flush()
            HL.uninstall()
            st.close()
        _STATE.update(store=None, cfg="", timer=None)


def cleanup(cfg_dir: str) -> dict | None:
    """Limpieza escalonada con el tope por archivo de Ajustes. Nunca lanza."""
    st = _STATE["store"]
    if st is None:
        return None
    per, _tot = limits(cfg_dir)
    try:
        return st.cleanup(file_budget=per)
    except Exception:  # noqa: BLE001
        return None


def schedule_cleanup(cfg_dir: str, delay: float = 20.0) -> None:
    """En un hilo: dentro de `delay` s y luego cada `CLEAN_EVERY`."""
    def run():
        cleanup(cfg_dir)
        with _LOCK:
            if _STATE["store"] is not None:
                t = threading.Timer(CLEAN_EVERY, run)
                t.daemon = True
                _STATE["timer"] = t
                t.start()
    t = threading.Timer(delay, run)
    t.daemon = True
    _STATE["timer"] = t
    t.start()


def history_bytes(cfg_dir: str) -> int:
    """Lo que ocupa `historial\\` (base de datos + trozos), sin abrir ni crear nada."""
    root = _dir(cfg_dir)
    st = _STATE["store"]
    if st is not None and _STATE["cfg"] == cfg_dir:
        try:
            return int(st.total_bytes()) + _db_bytes(root)
        except Exception:  # noqa: BLE001
            pass
    total = 0
    if os.path.isdir(root):
        for r, _d, files in os.walk(root):
            for n in files:
                try:
                    total += os.path.getsize(os.path.join(r, n))
                except OSError:
                    pass
    return total


def _db_bytes(root: str) -> int:
    total = 0
    try:
        for n in os.listdir(root):
            p = os.path.join(root, n)
            if os.path.isfile(p):
                total += os.path.getsize(p)
    except OSError:
        pass
    return total


def usage(cfg_dir: str) -> int:
    """Historial por acciones + carpetas `versiones` de los módulos."""
    import app_settings as AS
    return history_bytes(cfg_dir) + AS.versions_usage(cfg_dir)


def budget(cfg_dir: str) -> dict:
    """{used, limit, share, warn (≥ 90 %), full} con el tope de Ajustes."""
    _per, tot = limits(cfg_dir)
    used = usage(cfg_dir)
    share = used / tot if tot else 1.0
    return {"used": used, "limit": tot, "share": share, "warn": share >= 0.9, "full": used >= tot}


def signer(cfg_dir: str) -> str:
    """Quién firma ramas, hitos y aprobaciones: «account:<id>» con la cuenta PhootFlow, nada sin ella (D-447)."""
    from collab import identity as ID
    p = ID.person(cfg_dir)
    return ID.PREFIX + p.account_id if p else ""
