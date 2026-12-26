"""Lo que «Diario» dice de cada trabajo (sin Qt, D-461). Todo se lee de lo que ya hay; en un hilo (`recent_works_ui`).

- `facts(cfg, r)`: por dónde ibas. Sesión: «312 de 480 fotos revisadas» y lo exportado (`revision.json`, `exportadas.txt`). Documento: su último
  cambio (historial).
- `tags(cfg, rows)`: lo que espera algo de ti, por trabajo: la respuesta de un cliente, comentarios, una entrega a medias o un enlace que
  caduca (`collab.seen`, `drive_link` y la sesión). {ruta: (aviso corto, clase, frase)}; uno por trabajo, lo más importante.
- El resumen del día. De los documentos sale del historial. De las sesiones se apunta aquí, solo en este equipo y desde que existe
  (`note_review` ← `engine.save_review`): `<cfg>/diario.json` = {sesión: {día: [revisadas al empezar, revisadas ahora]}}, `KEEP_DAYS` días.

Nada de esto escribe en las sesiones ni en `colab.db`, y nunca lanza.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from datetime import date, datetime, timedelta

FILE = "diario.json"
KEEP_DAYS = 60
RECENT_DAYS = 7                          # el historial va quitando detalle: más atrás no se cuentan los cambios de un día
DAYS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
_lock = threading.Lock()
_log: dict[str, dict] = {}               # {cfg: lo de diario.json}


def _norm(p: str) -> str:
    return os.path.normcase(os.path.abspath(p)) if p else ""


def _n(n: int, one: str, many: str) -> str:
    return f"{n:,}".replace(",", ".") + f" {one if n == 1 else many}"


def day_name(d: date, today: date | None = None) -> str:
    t = today or date.today()
    return "Hoy" if d == t else "Ayer" if d == t - timedelta(days=1) else f"El {DAYS[d.weekday()]}"


# ------------------------------------------------------------------ el resumen del día de las sesiones
def _load(cfg: str) -> dict:
    d = _log.get(cfg)
    if d is None:
        try:
            with open(os.path.join(cfg, FILE), encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            d = {}
        _log[cfg] = d = {k: v for k, v in d.items() if isinstance(v, dict)} if isinstance(d, dict) else {}
    return d


def note_review(cfg: str, work_dir: str, before: int, now: int, today: date | None = None) -> None:
    """Se ha guardado la revisión: `before` y `now` = revisadas que había y hay. La primera del día fija de dónde se partía. Nunca lanza."""
    try:
        t = today or date.today()
        with _lock:
            log = _load(cfg)
            days = log.setdefault(_norm(work_dir), {})
            row = days.get(t.isoformat())
            if row is None:
                if now == before:
                    return                                        # solo mirar no es un día de trabajo
                row = [int(before), int(before)]
            if row[1] == now:
                return
            days[t.isoformat()] = [row[0], int(now)]
            old = (t - timedelta(days=KEEP_DAYS)).isoformat()
            for k in list(log):
                log[k] = {d: v for d, v in log[k].items() if d >= old}
                if not log[k]:
                    del log[k]
            tmp = os.path.join(cfg, FILE + ".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(log, f, ensure_ascii=False)
            os.replace(tmp, os.path.join(cfg, FILE))
    except Exception:  # noqa: BLE001 — un resumen nunca impide guardar la revisión
        pass


def listen(cfg: str):
    """Escucha a `engine.save_review`. Devuelve la función, para poder quitarla."""
    import engine as E
    was: dict[str, int] = {}

    def on_review(photos, work_dir, phase):
        meta = E._review_on_disk(work_dir)[1]                       # lo que `save_review` acaba de leer o de escribir: no vuelve al disco
        if phase == "before":
            was[work_dir] = int(meta.get("reviewed") or 0)
        else:
            note_review(cfg, work_dir, was.get(work_dir, 0), int(meta.get("reviewed") or 0))
    E.on_review_saved(on_review)
    return on_review


def _reviewed_day(cfg: str, work_dir: str, today: date) -> str:
    with _lock:
        days = dict(_load(cfg).get(_norm(work_dir)) or {})
    for k in sorted(days, reverse=True):
        try:
            d, n = date.fromisoformat(k), days[k][1] - days[k][0]
        except (ValueError, TypeError, IndexError):
            continue
        if n > 0:
            return f"{day_name(d, today)}: {_n(n, 'foto revisada', 'fotos revisadas')}" if (today - d).days < RECENT_DAYS else ""
    return ""


# ------------------------------------------------------------------ por dónde ibas
def _session(folder: str) -> dict:
    """{total, reviewed, kept, done, live} de una sesión, de sus archivos y sin tocarlos."""
    from library import modules as M
    out = M.session_out(folder)
    work = os.path.join(out, ".phootflow")
    try:
        with open(os.path.join(work, "revision.json"), encoding="utf-8") as f:
            rows = json.load(f)
        rows = {k: v for k, v in rows.items() if k != "_meta" and isinstance(v, dict)}
    except (OSError, ValueError, AttributeError):
        rows = {}
    try:
        with open(os.path.join(work, "exportadas.txt"), encoding="utf-8") as f:
            names = {x.strip() for x in f if x.strip()}
    except OSError:
        names = set()
    kept = [k for k, v in rows.items() if v.get("keep")]

    def done(k: str) -> bool:
        stem, ext = os.path.splitext(k)
        return stem in names or f"{stem}_{ext[1:].upper()}" in names          # dos cámaras con el mismo número
    return {"out": out, "work": work, "total": len(rows), "reviewed": sum(1 for v in rows.values() if v.get("reviewed")), "kept": len(kept),
            "done": sum(1 for k in kept if done(k)), "live": bool(rows) and _only_touched(folder, work, len(rows))}


def _only_touched(folder: str, work: str, n: int) -> bool:
    """Una carpeta en directo: su revisión solo guarda lo decidido a mano, así que no dice cuántas fotos hay."""
    if not os.path.isfile(os.path.join(work, "directo.json")):
        return False
    import engine as E
    with os.scandir(folder) as it:
        return n < len({os.path.splitext(e.name)[0].lower() for e in it if e.name.lower().endswith(tuple(E.RAW_EXT) + tuple(E.IMG_EXT))})


def _db(path: str):
    return sqlite3.connect(f"file:{path.replace(os.sep, '/')}?mode=ro", uri=True, timeout=1)


def doc_keys(r) -> tuple[str, str]:
    """Las dos claves con que el historial puede conocer ese documento."""
    return f"{r.target}:{r.doc_id}", "path:" + _norm(r.path)


def _document(cfg: str, r, today: date) -> dict:
    db = os.path.join(cfg, "historial", "historial.db")
    if not os.path.isfile(db):
        return {}
    c = _db(db)
    try:
        last = c.execute("select a.file, a.label, a.t from action a join hfile h on a.file = h.id where h.key in (?, ?) and a.label != '' "
                         "order by a.id desc limit 1", doc_keys(r)).fetchone()
        if not last:
            return {}
        d = date.fromtimestamp(last[2])
        out = {"main": f"Último cambio: {last[1]}"}
        if (today - d).days < RECENT_DAYS:
            a = datetime.combine(d, datetime.min.time()).timestamp()
            n = c.execute("select count(*) from action where file = ? and label != '' and t >= ? and t < ?", (last[0], a, a + 86400)).fetchone()[0]
            out["more"] = f"{day_name(d, today)}: {_n(n, 'cambio', 'cambios')}"
        return out
    finally:
        c.close()


def facts(cfg: str, r, today: date | None = None) -> dict:
    """{main, more} de un trabajo; {} si no se sabe nada."""
    t = today or date.today()
    try:
        if r.kind != "session":
            return _document(cfg, r, t)
        s = _session(r.path)
        n, k = s["total"], s["reviewed"]
        if not n:
            return {}
        if s["live"]:                                          # en directo solo se guarda lo decidido a mano: no hay total
            main = _n(k, "foto revisada", "fotos revisadas") if k else ""
        elif not k:
            main = _n(n, "foto analizada, sin revisar", "fotos analizadas, sin revisar")
        elif k >= n:
            main = f"Revisadas las {_n(n, 'foto', 'fotos')}" if n > 1 else "Revisada la única foto"
        else:
            main = f"Te quedaste revisando: {_n(k, '', '').strip()} de {_n(n, 'foto', 'fotos')}"
        more = [_reviewed_day(cfg, s["work"], t), "Sin exportar" if not s["done"] else f"{_n(s['done'], 'foto exportada', 'fotos exportadas')}"]
        return {"main": main, "more": " · ".join(x for x in more if x)}
    except Exception:  # noqa: BLE001 — sin datos, la pantalla sale igual
        return {}


# ------------------------------------------------------------------ lo que espera algo de ti
def _collab(cfg: str) -> tuple[list[dict], dict]:
    """(lo de `collab.seen`, {enlace: (origen, referencia)}). Sin `colab.db`, nada (y no la crea)."""
    from collab import seen as SN
    s = SN.Seen.open(cfg)
    if s is None:
        return [], {}
    try:
        its = s.items()
        try:
            links = {x["id"]: (x["origin"], x["origin_ref"]) for x in s.st.q("select id, origin, origin_ref from drive_link")}
        except sqlite3.Error:
            links = {}
        return its, links
    finally:
        s.close()


def _said(who: str, text: str) -> str:
    text = " ".join((text or "").split())
    return f"{who or 'Tu cliente'}: «{text[:120]}{'…' if len(text) > 120 else ''}»"


def _of_collab(its: list[dict]) -> tuple[str, str, str] | None:
    """El aviso de lo que hay de un trabajo: primero lo que ha dicho alguien; después, los enlaces."""
    by: dict[str, list[dict]] = {}
    for x in its:
        by.setdefault(x["kind"], []).append(x)
    got = by.get("reply")
    if got:
        x = got[-1]
        return (f"{x['who']} ha respondido" if len(got) == 1 and x["who"] else _n(len(got), "respuesta", "respuestas"), "new", _said(x["who"], x["text"]))
    got = (by.get("mention") or []) + (by.get("comment") or [])
    if got:
        x = max(got, key=lambda c: c["at"])
        return _n(len(got), "comentario", "comentarios"), "new", _said(x["who"], x["text"])
    if by.get("pending"):
        return "Quitar acceso", "warn", "Quisiste quitar un acceso y sigue pendiente: se hace en «Enlaces compartidos»"
    if by.get("expiring"):
        x = by["expiring"][0]
        return x["text"], "warn", f"El enlace compartido {x['text'][:1].lower()}{x['text'][1:]}"
    return None


def _half(folder: str) -> tuple[str, str, str] | None:
    """Una entrega a medias: unas fotos exportadas y otras no, o una propuesta de «Entrégame N» sin aceptar."""
    s = _session(folder)
    if 0 < s["done"] < s["kept"]:
        return f"{s['done']} de {s['kept']}", "warn", f"Entrega a medias: exportadas {s['done']} de {_n(s['kept'], 'foto', 'fotos')}"
    try:
        with open(os.path.join(s["work"], "entregas.json"), encoding="utf-8") as f:
            d = json.load(f)
        sel = (d.get("draft") or {}).get("sel") or []
        taken = [x.get("keys") for x in d.get("deliveries") or [] if isinstance(x, dict)]
    except (OSError, ValueError, AttributeError):
        return None
    if sel and sel not in taken:
        return "Entrega a medias", "warn", f"Una propuesta de {_n(len(sel), 'foto', 'fotos')} para entregar, sin aceptar"
    return None


def tags(cfg: str, rows: list, half: int = 40) -> dict[str, tuple[str, str, str]]:
    """{ruta: (aviso corto, «new» | «warn», frase)}. Las entregas a medias se miran en las `half` sesiones más recientes."""
    from library import modules as M
    from recent_works import shares_of
    out: dict[str, tuple[str, str, str]] = {}
    try:
        its, links = _collab(cfg)
    except Exception:  # noqa: BLE001
        its, links = [], {}
    n = 0
    for r in rows:
        if r.missing or not r.path:
            continue
        try:
            here = _norm(r.path)
            ses = r.kind == "session"
            if its:
                ref = {("events", _norm(M.session_out(r.path)))} if ses else {("flow", x) for x in shares_of(r.path)}
                mine = [x for x in its if links.get(x["link_id"]) in ref
                        or x["path"] and (_norm(x["path"]) == here or ses and _norm(x["path"]).startswith(here + os.sep))]
                t = _of_collab(mine) if mine else None
                if t:
                    out[r.path] = t
                    if t[1] == "new":
                        continue
            if ses and n < half:
                n += 1
                h = _half(r.path)
                if h:
                    out[r.path] = h
        except Exception:  # noqa: BLE001 — un trabajo raro no deja sin avisos a los demás
            continue
    return out
