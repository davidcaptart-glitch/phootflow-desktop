"""«Últimos trabajos» (sin Qt, D-451): lo último que has hecho en cualquier módulo o espacio, para el panel de la barra de abajo y la
pantalla de inicio. Una sola lista en los dos sitios, y no es una lista guardada: se saca cada vez de lo que ya hay.

- Los documentos de los módulos y los proyectos de los espacios, de sus carpetas de siempre.
- Las sesiones: las que LIBRARY conoce (`library.modules.known_sessions`; el Shell apunta ahí cada sesión que abres), las del directo y la abierta.
- `when` = cuándo se trabajó: la fecha que guarda el propio trabajo, no la de su archivo (copiarlo o indexarlo no la cambia); en una sesión, la de su
  última decisión o la última vez que se abrió (`contexto.json`).
- Lo que ya no está en su sitio sale con `missing`; aquí no se quita nada. Lo sensible de PORTRAIT no sale (`library.private`).

`collect(cfg)` lee disco: en un hilo. Lo ya leído se recuerda en memoria por su fecha y tamaño. `find` y `groups` no leen nada.
"""
from __future__ import annotations

import importlib
import json
import os
import threading
import time
from datetime import date, datetime, timedelta

from shell_welcome import Recent, norm

BIG = 40_000_000
PERIODS = (("all", "Todo"), ("today", "Hoy"), ("week", "Esta semana"), ("month", "Este mes"), ("between", "Entre dos fechas"))
STORES = {"real-estate": "realestate.store", "brand": "brand_core.store", "jewelry": "jewelry.project", "print3d": "print3d.job"}
PHOTO = (".jpg", ".jpeg", ".png", ".webp")
_lock = threading.Lock()
_seen: dict[str, tuple] = {}             # {archivo: ((fecha, tamaño), {name, when, id} o None)}


def _read(path: str, check=None) -> dict | None:
    """{name, when, id} de un documento; None si no lo es. Solo se abre si ha cambiado."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    sig = (st.st_mtime_ns, st.st_size)
    with _lock:
        hit = _seen.get(path)
    if hit is not None and hit[0] == sig:
        return hit[1]
    out = {"name": os.path.splitext(os.path.basename(path))[0], "when": st.st_mtime, "id": ""}
    if st.st_size < BIG:
        try:
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
            if not isinstance(d, dict) or check is not None and not check(d):
                out = None
            else:
                n, w = d.get("name"), d.get("modified")
                if isinstance(n, str) and n.strip():
                    out["name"] = n.strip()[:200]
                if isinstance(w, (int, float)) and 0 < w <= time.time() + 86400:
                    out["when"] = float(w)
                out["id"] = str(d.get("id") or "")
                if path.endswith(".pfcinema"):
                    out["home"], out["mechs"] = d.get("home"), bool(d.get("mechs"))
                if path.endswith(".pfflow"):
                    out["shares"] = [str(s["id"]) for s in d.get("shares") or [] if isinstance(s, dict) and s.get("id")]
        except (OSError, ValueError, RecursionError):
            pass                                     # dañado: sale con el nombre del archivo, y al abrirlo su módulo lo dice
    with _lock:
        _seen[path] = (sig, out)
    return out


def shares_of(path: str) -> list[str]:
    """Lo compartido desde un documento de Flow, de la última lectura."""
    with _lock:
        hit = _seen.get(path)
    return list((hit[1] or {}).get("shares") or ()) if hit else []


def _docs(cfg: str) -> list[Recent]:
    from library import modules as M
    out = []
    for cls in M.MODULE_ADAPTERS:
        if not issubclass(cls, M._DocsAdapter):
            continue
        try:
            a = cls(cfg)
            files = a.files()
        except Exception:  # noqa: BLE001 — un módulo que falla no deja sin lista
            continue
        if a.editable_in.startswith("ws:"):          # los de un espacio, en `_projects`
            continue
        env = a.module
        check = (lambda d: "elements" in d and "w" in d) if env == "graphics" else None
        for p in files:
            r = None if p.endswith(".autosave") else _read(p, check)
            if r:
                out.append(_row(r["name"], env, r["when"], p, doc_id=r["id"]))
    return out


def _row(name: str, target: str, when: float, path: str, **kw) -> Recent:
    from shell_shortcuts import target_name
    return Recent(name, target_name(target), target, when, path, target=target, **kw)


def _projects(cfg: str) -> list[Recent]:
    from storage import home as H
    from workspaces import registry as R
    out = []
    for ws in R.all_workspaces():
        if not ws.file_ext:
            continue
        try:
            mod = importlib.import_module(STORES.get(ws.id, ws.id.replace("-", "") + ".store"))
            st = getattr(mod, "STORE", None)
            base = H.work_dir(cfg, f"{st.root_name if st is not None else ws.id}/proyectos")
            file = st.project_file if st is not None else mod.PROJECT_FILE
            names = os.listdir(base)
        except Exception:  # noqa: BLE001 — sin proyectos, o un espacio que falla
            continue
        for n in names:
            p = os.path.join(base, n, file)
            r = _read(p)
            if r:
                target = "ws:" + ws.id.removeprefix("ws:")
                if "mechs" in r:                                 # CINEMATICS y ENGINEERING comparten carpeta
                    from cinematics import home as HM
                    target = HM.SPACES[HM.of(r)]
                out.append(_row(r["name"], target, r["when"], p, doc_id=r["id"]))
    return out


def _mtime(p: str) -> float:
    try:
        return os.path.getmtime(p)
    except OSError:
        return 0.0


def _session(folder: str, name: str = "", at: float = 0.0) -> Recent:
    from library import modules as M
    from workspace_context import project as PC
    name = name or os.path.basename(folder.rstrip("\\/")) or folder
    if not os.path.isdir(folder):
        return _row(name, "events", at, folder, kind="session", missing=True)
    work = os.path.join(M.session_out(folder), ".phootflow")
    when = max([at] + [_mtime(os.path.join(work, n)) for n in ("revision.json", "ajustes.json", "exportadas.json", "analisis.json")])
    target = "events"
    if os.path.isfile(PC.path(folder)):
        c = PC.load(folder)
        for u in c["used"]:
            try:
                when = max(when, datetime.fromisoformat(u["last"]).timestamp())
            except (KeyError, TypeError, ValueError):
                pass
        t = str((c.get("current") or {}).get("target") or "")
        if t in ("env:studio", "env:edits"):
            target = t[4:]
    return _row(name, target, when or _mtime(folder), folder, kind="session")


def _sessions(cfg: str, folder: str) -> list[Recent]:
    from library import catalog as C, modules as M, private as PV
    rows: dict[str, tuple[str, str, float]] = {C.norm_path(f): (f, "", 0.0) for f in M.known_sessions(cfg)}
    try:
        from live import events as LE
        for e in LE.recent(cfg):
            rows[C.norm_path(e["folder"])] = (e["folder"], str(e.get("name") or ""), float(e.get("at") or 0))
    except Exception:  # noqa: BLE001
        pass
    if folder and os.path.isdir(folder):
        rows.setdefault(C.norm_path(folder), (folder, "", 0.0))
    hidden = PV.roots(cfg)
    out = []
    for f, name, at in rows.values():
        if PV.inside(f, hidden):
            continue
        try:
            out.append(_session(f, name, at))
        except Exception:  # noqa: BLE001 — una carpeta rara no deja sin lista
            continue
    return out


def collect(cfg: str, folder: str = "") -> list[Recent]:
    """Todos los trabajos, el último primero. Lee disco. Nunca lanza."""
    out: list[Recent] = []
    for fn in (lambda: _docs(cfg), lambda: _projects(cfg), lambda: _sessions(cfg, folder)):
        try:
            out += fn()
        except Exception:  # noqa: BLE001
            continue
    try:
        from library import private as PV
        hidden = PV.roots(cfg)
        out = [r for r in out if not PV.inside(r.path, hidden)]
    except Exception:  # noqa: BLE001 — sin saber qué es sensible, nada de PORTRAIT ni sesiones
        out = [r for r in out if r.kind != "session" and r.target != "ws:portrait"]
    return sorted(out, key=lambda r: -r.when)


def note_session(cfg: str, folder: str) -> None:
    """La sesión que se abre entra en las que LIBRARY conoce (si tiene trabajo de Events). Nunca lanza."""
    try:
        from library import modules as M
        M.add_session(cfg, folder)
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------------------------ buscar y agrupar
def span(period: str, today: date | None = None, a: date | None = None, b: date | None = None) -> tuple[date, date] | None:
    """Los dos días (incluidos) de un filtro; None = sin límite. Las fechas al revés se ordenan."""
    t = today or date.today()
    if period == "today":
        return t, t
    if period == "week":
        return t - timedelta(days=t.weekday()), t
    if period == "month":
        return t.replace(day=1), t
    if period == "between" and a and b:
        return min(a, b), max(a, b)
    return None


def places(rows: list[Recent]) -> list[str]:
    """Los módulos que tienen algún trabajo, en el orden de siempre; «spaces» junta los de los espacios."""
    from shell_welcome import MODULE_NAMES
    got = {r.target if r.target in MODULE_NAMES else "spaces" for r in rows}
    return [k for k in (*MODULE_NAMES, "spaces") if k in got]


def find(rows: list[Recent], text: str = "", days: tuple[date, date] | None = None, place: str = "") -> list[Recent]:
    """Los que llevan todas las palabras en el nombre (sin tildes ni mayúsculas) y son de esos días y de ese sitio (`places`)."""
    q = norm(text).split()
    lo = hi = 0.0
    if days:
        lo = datetime.combine(days[0], datetime.min.time()).timestamp()
        hi = datetime.combine(days[1] + timedelta(days=1), datetime.min.time()).timestamp()
    out = []
    if place:
        from shell_welcome import MODULE_NAMES
        rows = [r for r in rows if (r.target if r.target in MODULE_NAMES else "spaces") == place]
    for r in rows:
        if days and not lo <= r.when < hi:
            continue
        if q:
            n = norm(r.name)
            if not all(w in n for w in q):
                continue
        out.append(r)
    return out


def groups(rows: list[Recent], today: date | None = None) -> list[tuple[str, list[Recent]]]:
    """[(«Hoy» | «Ayer» | «Esta semana» | «Antes», trabajos)], sin grupos vacíos."""
    t = today or date.today()
    mon = t - timedelta(days=t.weekday())
    got: dict[str, list[Recent]] = {"Hoy": [], "Ayer": [], "Esta semana": [], "Antes": []}
    for r in rows:
        d = date.fromtimestamp(r.when) if r.when > 0 else date.min
        got["Hoy" if d >= t else "Ayer" if d == t - timedelta(days=1) else "Esta semana" if d >= mon else "Antes"].append(r)
    return [(k, v) for k, v in got.items() if v]


# ------------------------------------------------------------------ miniatura
def picture(cfg: str, r: Recent) -> str | bytes | None:
    """De dónde sale su miniatura: una imagen del disco o el PNG de su historial. None = el logo de su sitio."""
    if r.missing:
        return None
    if r.kind == "session":
        from library import modules as M
        for d in (os.path.join(M.session_out(r.path), "Entrega", "Color"), r.path):
            try:
                with os.scandir(d) as it:
                    p = min((e.path for e in it if e.name.lower().endswith(PHOTO)), default=None)
            except OSError:
                continue
            if p:
                return p
        return None
    im = _history_thumb(cfg, r)
    if im is None and r.target in ("video", "ws:podcast"):
        from video import cover
        im = cover.jpeg(r.path, 480)
    if im is None and r.target == "motion":
        from motion import cover
        im = cover.png(r.path, 480)
    if im is None and r.target == "music":
        from music import cover
        im = cover.png(r.path, 480)
    return im


def _history_thumb(cfg: str, r: Recent) -> bytes | None:
    """La última miniatura que guardó el historial del documento (solo mirar: no abre ni crea nada)."""
    import sqlite3
    import zlib
    root = os.path.join(cfg, "historial")
    db = os.path.join(root, "historial.db")
    if not os.path.isfile(db):
        return None
    try:
        c = sqlite3.connect(f"file:{db.replace(os.sep, '/')}?mode=ro", uri=True, timeout=1)
        try:
            row = c.execute("select a.thumb from action a join hfile h on a.file = h.id where h.key in (?, ?) and a.thumb is not null "
                            "and a.thumb != '' order by a.id desc limit 1", (f"{r.target}:{r.doc_id}", "path:" + os.path.normcase(os.path.abspath(r.path)))).fetchone()
        finally:
            c.close()
        if not row:
            return None
        with open(os.path.join(root, "obj", row[0][:2], row[0]), "rb") as f:
            return zlib.decompress(f.read())
    except (OSError, sqlite3.Error, zlib.error):
        return None
