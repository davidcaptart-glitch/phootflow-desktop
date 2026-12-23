"""Lo que se guarda en este equipo: `%APPDATA%\\PhootFlow\\errores\\` (§2.2 de docs/registro_errores.md). Sin Qt.

Todo lo que hay en `pendientes\\` ya está limpio: es exactamente lo que saldría. Escritura atómica (.tmp +
`os.replace`); la misma huella pendiente no crea otro archivo, suma `veces`. Topes: 100 informes, 5 MB, 30 días.
Sin servidor todavía: nada sale de aquí (enviar = marcar «para enviar»)."""
from __future__ import annotations

import json
import os
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone

MAX_PENDING = 100
MAX_BYTES = 5 * 1024 * 1024
MAX_DAYS = 30
MAX_SENT = 500
MAX_LOG = 64 * 1024
MAX_STACKS = 3
PERM = "diagnostics"      # D-148: «Diagnóstico técnico» de INSIGHTS = enviar informes de errores, un solo permiso


def base_dir() -> str:
    d = os.environ.get("PHOOTFLOW_ERRORES_DIR")
    if d:
        return d
    root = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(root, "PhootFlow", "errores")


def enabled() -> bool:
    return os.environ.get("PHOOTFLOW_ERRORES", "").lower() != "off"


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _p(*parts) -> str:
    return os.path.join(base_dir(), *parts)


def _write(path: str, data: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(data)
    os.replace(tmp, path)


def _read_json(path: str, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def log(line: str) -> None:
    """Fallos del propio capturador (≤ 64 KB, rotado). Nunca lanza."""
    try:
        p = _p("capturador.log")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        if os.path.exists(p) and os.path.getsize(p) > MAX_LOG:
            os.replace(p, p + ".1")
        with open(p, "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (now_iso(), str(line)[:500]))
    except Exception:
        pass


# ---------------------------------------------------------------- id de informes y ajustes
def report_id() -> str:
    """Id aleatorio de 128 bits (ER-04): no se deriva de la licencia ni del equipo."""
    p = _p("id")
    try:
        with open(p, encoding="utf-8") as f:
            v = f.read().strip()
        if len(v) == 32 and all(c in "0123456789abcdef" for c in v):
            return v
    except Exception:
        pass
    return new_report_id()


def new_report_id() -> str:
    v = secrets.token_hex(16)
    try:
        _write(_p("id"), v)
    except Exception as e:
        log("id: %s" % type(e).__name__)
    return v


def cfg_dir() -> str:
    """La carpeta de datos de PhootFlow (la de encima de `errores`)."""
    return os.path.dirname(os.path.normpath(base_dir()))


def settings() -> dict:
    return _read_json(_p("ajustes.json"), {}) or {}


def _migrate(cfg: str) -> None:
    """Antes había un ajuste propio (`enviar` preguntar/siempre/nunca). Si uno de los dos estaba encendido y el
    otro no, gana lo más privado: apagado. El cambio queda en permisos.jsonl con origen «migracion»."""
    s = settings()
    if "enviar" not in s:
        return
    import insights_consent as IC
    old_on = s.get("enviar") == "siempre"
    if IC.perms(cfg).get(PERM) and not old_on:
        IC.set_one(cfg, PERM, False, "migracion")
    s.pop("enviar", None)
    s["migrado"] = now_iso()
    try:
        _write(_p("ajustes.json"), json.dumps(s, ensure_ascii=False, indent=1))
    except OSError as e:
        log("migrar: %s" % type(e).__name__)


def sending(cfg: str | None = None) -> bool:
    """¿Está encendido «Diagnóstico técnico»? Apagado por defecto. Aun encendido, hoy no sale nada (sin servidor)."""
    try:
        import insights_consent as IC
        cfg = cfg or cfg_dir()
        if os.path.normcase(cfg) == os.path.normcase(cfg_dir()):
            _migrate(cfg)
        return bool(IC.perms(cfg).get(PERM))
    except Exception as e:
        log("sending: %s" % type(e).__name__)
        return False


def set_sending(on: bool, origin: str = "ajustes", cfg: str | None = None) -> None:
    import insights_consent as IC
    IC.set_one(cfg or cfg_dir(), PERM, bool(on), origin)


# ---------------------------------------------------------------- pendientes
def _pend_dir() -> str:
    return _p("pendientes")


def pending() -> list[dict]:
    """Informes guardados, del más reciente al más antiguo."""
    out = []
    d = _pend_dir()
    try:
        names = [n for n in os.listdir(d) if n.endswith(".json")]
    except OSError:
        return []
    for n in names:
        r = _read_json(os.path.join(d, n))
        if isinstance(r, dict) and r.get("id"):
            out.append(r)
    out.sort(key=lambda r: r.get("ultima") or r.get("ocurrido") or "", reverse=True)
    return out


def get(rid: str) -> dict | None:
    return _read_json(os.path.join(_pend_dir(), "%s.json" % _safe(rid)))


def _safe(rid: str) -> str:
    return "".join(c for c in str(rid) if c.isalnum() or c == "-")[:64]


def save(rep: dict) -> dict:
    """Guarda un informe ya limpio. Con la misma huella pendiente (salvo `manual`) suma `veces` en el mismo archivo."""
    os.makedirs(_pend_dir(), exist_ok=True)
    if rep.get("nivel") != "manual" and rep.get("huella"):
        for old in pending():
            if old.get("huella") == rep["huella"] and old.get("nivel") != "manual":
                old["veces"] = int(old.get("veces", 1)) + int(rep.get("veces", 1))
                old["ultima"] = rep.get("ocurrido") or now_iso()
                if old.get("nivel") == "aviso" and rep.get("nivel") in ("error", "fatal", "nativo"):
                    old["nivel"] = rep["nivel"]
                stacks = old.setdefault("otras_pilas", [])
                if rep.get("pila") != old.get("pila") and rep.get("pila") not in stacks \
                        and len(stacks) < MAX_STACKS - 1:
                    stacks.append(rep.get("pila"))
                old["contexto"] = rep.get("contexto", old.get("contexto"))
                old["rastro"] = rep.get("rastro", old.get("rastro"))
                _put(old)
                return old
    rep.setdefault("id", str(uuid.uuid4()))
    rep.setdefault("veces", 1)
    rep.setdefault("primera", rep.get("ocurrido") or now_iso())
    rep.setdefault("ultima", rep["primera"])
    _put(rep)
    prune()
    return rep


def _put(rep: dict) -> None:
    _write(os.path.join(_pend_dir(), "%s.json" % _safe(rep["id"])), json.dumps(rep, ensure_ascii=False, indent=1))


def update(rid: str, **changes) -> dict | None:
    r = get(rid)
    if r is None:
        return None
    r.update(changes)
    _put(r)
    return r


def mark_to_send(rid: str, comentario: str | None = None, contactar: bool = False) -> dict | None:
    """«Enviar» sin servidor: se queda aquí marcado para cuando lo haya (fase 3)."""
    from . import limpiar as L
    ch = {"para_enviar": True, "contactar": bool(contactar)}
    if comentario:
        ch["comentario"] = L.clean_comment(comentario)
    return update(rid, **ch)


def delete(rid: str) -> None:
    try:
        os.remove(os.path.join(_pend_dir(), "%s.json" % _safe(rid)))
    except OSError:
        pass


def delete_all() -> int:
    n = 0
    for r in pending():
        delete(r["id"])
        n += 1
    return n


def prune(now: float | None = None) -> int:
    """Aplica los topes: 30 días, 100 informes y 5 MB (se van los más antiguos)."""
    d = _pend_dir()
    try:
        files = [os.path.join(d, n) for n in os.listdir(d) if n.endswith(".json")]
    except OSError:
        return 0
    info = []
    for f in files:
        try:
            st = os.stat(f)
            info.append((st.st_mtime, st.st_size, f))
        except OSError:
            pass
    info.sort()
    now = time.time() if now is None else now
    limit = now - MAX_DAYS * 86400
    gone = 0
    total = sum(s for _, s, _ in info)
    while info and (info[0][0] < limit or len(info) > MAX_PENDING or total > MAX_BYTES):
        _, s, f = info.pop(0)
        try:
            os.remove(f)
            gone += 1
        except OSError:
            pass
        total -= s
    return gone


def size_bytes() -> int:
    d = _pend_dir()
    try:
        return sum(os.path.getsize(os.path.join(d, n)) for n in os.listdir(d) if n.endswith(".json"))
    except OSError:
        return 0


# ---------------------------------------------------------------- enviados (para la fase 3)
def sent() -> list[dict]:
    out = []
    try:
        with open(_p("enviados.jsonl"), encoding="utf-8") as f:
            for ln in f:
                try:
                    out.append(json.loads(ln))
                except ValueError:
                    pass
    except OSError:
        pass
    return out


def note_sent(entry: dict) -> None:
    rows = (sent() + [entry])[-MAX_SENT:]
    _write(_p("enviados.jsonl"), "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))


def stack_sent(huella: str, version_principal: str) -> bool:
    return any(r.get("huella") == huella and r.get("version_principal") == version_principal and r.get("pila")
               for r in sent())


def old_iso(days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
