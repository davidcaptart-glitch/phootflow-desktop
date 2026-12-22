"""Registro de la IA en el equipo (sin Qt): `%APPDATA%\\PhootFlow\\ia\\ia.db` (SQLite, WAL), tablas `ai_tool_call`,
`ai_approval` y `ai_audit` de `docs/ai_system/19_AI_DATA_MODEL.md` §2.

Solo **ids y hechos**: qué acción, con qué resultado y nivel, de qué origen, las **claves** de los parámetros y su
huella (nunca sus valores), quién aprobó y cómo. Nada del contenido de los proyectos, ni rutas, ni textos. `sink`
filtra lo que llega con una lista de claves permitidas y valores sencillos: lo demás no se guarda.

La auditoría es de solo añadir: cada línea lleva la huella de la anterior (`prev`, `hash`), unos disparadores impiden
cambiarla y solo dejan borrar lo que tiene más de `RETENTION_DAYS` (limpieza por fecha, `prune`). `verify` recorre la
cadena y dice dónde se rompió si alguien la tocó a mano.

Uso: `ToolEngine(audit=AiStore(cfg_dir).sink)` y el motor apunta solo.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time

RETENTION_DAYS = 30
SCHEMA = 1

# Qué se guarda de cada evento del motor (`ToolEngine._audit`): solo estas claves, con valores sencillos
ALLOWED = {"task", "tool", "code", "level", "origin", "params", "phash", "approval", "rules", "answer", "by", "via",
           "why", "mode", "envs", "ok", "expires", "client"}

_DDL = f"""
CREATE TABLE IF NOT EXISTS ai_meta (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS ai_tool_call (
    id INTEGER PRIMARY KEY, task_id TEXT, action TEXT, origin TEXT, code TEXT, level TEXT,
    params TEXT, phash TEXT, approval_id TEXT, created REAL);
CREATE TABLE IF NOT EXISTS ai_approval (
    id TEXT PRIMARY KEY, task_id TEXT, action TEXT, rules TEXT, phash TEXT, requested REAL, expires REAL,
    answer TEXT, answered REAL, by_whom TEXT, via TEXT);
CREATE TABLE IF NOT EXISTS ai_audit (
    id INTEGER PRIMARY KEY, ts REAL NOT NULL, task_id TEXT, event TEXT NOT NULL, data TEXT NOT NULL,
    prev TEXT NOT NULL, hash TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ai_tool_call_task ON ai_tool_call(task_id);
CREATE INDEX IF NOT EXISTS ai_audit_task ON ai_audit(task_id);
CREATE TRIGGER IF NOT EXISTS ai_audit_no_update BEFORE UPDATE ON ai_audit
BEGIN SELECT RAISE(ABORT, 'ai_audit es de solo añadir'); END;
CREATE TRIGGER IF NOT EXISTS ai_audit_only_old BEFORE DELETE ON ai_audit
WHEN old.ts > CAST(strftime('%s', 'now') AS REAL) - {RETENTION_DAYS * 86400}
BEGIN SELECT RAISE(ABORT, 'ai_audit: solo se borra lo que tiene más de {RETENTION_DAYS} días'); END;
"""


def db_path(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "ia", "ia.db")


def _clean(data: dict) -> dict:
    """Solo las claves permitidas y valores sencillos (texto corto, número, sí/no o lista de textos cortos)."""
    out = {}
    for k, v in (data or {}).items():
        if k not in ALLOWED:
            continue
        if isinstance(v, bool) or v is None or isinstance(v, (int, float)):
            out[k] = v
        elif isinstance(v, str):
            out[k] = v[:120]
        elif isinstance(v, (list, tuple)) and all(isinstance(x, str) for x in v):
            out[k] = [x[:60] for x in v][:40]
    return out


def _hash(prev: str, ts: float, task: str, event: str, data: str) -> str:
    return hashlib.sha256(f"{prev}|{ts!r}|{task}|{event}|{data}".encode("utf-8")).hexdigest()


class AiStore:
    def __init__(self, cfg_dir: str, clock=time.time):
        self.path = db_path(cfg_dir)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.clock = clock
        self._lock = threading.Lock()
        self.db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(_DDL)
        self.db.execute("INSERT OR IGNORE INTO ai_meta VALUES ('schema', ?)", (str(SCHEMA),))

    def close(self) -> None:
        with self._lock:
            self.db.close()

    # ------------------------------------------------------------------ escribir
    def sink(self, event: str, data: dict) -> None:
        """Lo que apunta el motor (`ToolEngine(audit=store.sink)`)."""
        d = _clean(data)
        now = self.clock()
        with self._lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                if event == "tool":
                    self.db.execute(
                        "INSERT INTO ai_tool_call (task_id, action, origin, code, level, params, phash, approval_id,"
                        " created) VALUES (?,?,?,?,?,?,?,?,?)",
                        (d.get("task", ""), d.get("tool", ""), d.get("origin", ""), d.get("code", ""),
                         d.get("level", ""), json.dumps(d.get("params", [])), d.get("phash", ""),
                         d.get("approval", ""), now))
                elif event == "approval_asked":
                    self.db.execute(
                        "INSERT OR REPLACE INTO ai_approval (id, task_id, action, rules, phash, requested, expires)"
                        " VALUES (?,?,?,?,?,?,?)",
                        (d.get("approval", ""), d.get("task", ""), d.get("tool", ""), json.dumps(d.get("rules", [])),
                         d.get("phash", ""), now, d.get("expires")))
                elif event == "approval_answer":
                    self.db.execute("UPDATE ai_approval SET answer=?, answered=?, by_whom=?, via=? WHERE id=?",
                                    (d.get("answer", ""), now, d.get("by", ""), d.get("via", ""),
                                     d.get("approval", "")))
                self._append(now, d.get("task", ""), event, d)
                self.db.execute("COMMIT")
            except Exception:
                self.db.execute("ROLLBACK")
                raise

    def _append(self, ts: float, task: str, event: str, d: dict) -> None:
        row = self.db.execute("SELECT hash FROM ai_audit ORDER BY id DESC LIMIT 1").fetchone()
        prev = row[0] if row else ""
        data = json.dumps(d, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        self.db.execute("INSERT INTO ai_audit (ts, task_id, event, data, prev, hash) VALUES (?,?,?,?,?,?)",
                        (ts, task, event, data, prev, _hash(prev, ts, task, event, data)))

    # ------------------------------------------------------------------ leer
    def calls(self, task_id: str | None = None) -> list[dict]:
        q = "SELECT task_id, action, origin, code, level, params, phash, approval_id, created FROM ai_tool_call"
        rows = self.db.execute(q + (" WHERE task_id=?" if task_id else "") + " ORDER BY id",
                               (task_id,) if task_id else ()).fetchall()
        keys = ("task", "tool", "origin", "code", "level", "params", "phash", "approval", "created")
        return [{**dict(zip(keys, r)), "params": json.loads(r[5] or "[]")} for r in rows]

    def approvals(self, task_id: str | None = None) -> list[dict]:
        q = ("SELECT id, task_id, action, rules, phash, requested, expires, answer, answered, by_whom, via "
             "FROM ai_approval")
        rows = self.db.execute(q + (" WHERE task_id=?" if task_id else "") + " ORDER BY requested",
                               (task_id,) if task_id else ()).fetchall()
        keys = ("id", "task", "tool", "rules", "phash", "requested", "expires", "answer", "answered", "by", "via")
        return [{**dict(zip(keys, r)), "rules": json.loads(r[3] or "[]")} for r in rows]

    def audit(self, task_id: str | None = None) -> list[dict]:
        q = "SELECT id, ts, task_id, event, data FROM ai_audit"
        rows = self.db.execute(q + (" WHERE task_id=?" if task_id else "") + " ORDER BY id",
                               (task_id,) if task_id else ()).fetchall()
        return [{"id": r[0], "ts": r[1], "task": r[2], "event": r[3], "data": json.loads(r[4])} for r in rows]

    def verify(self) -> tuple[bool, int | None]:
        """(la cadena está entera, id de la primera línea rota o None). Tras `prune`, la primera que queda puede
        apuntar a una borrada: se toma su `prev` tal cual."""
        prev = None
        for rid, ts, task, event, data, p, h in self.db.execute(
                "SELECT id, ts, task_id, event, data, prev, hash FROM ai_audit ORDER BY id"):
            if prev is not None and p != prev:
                return False, rid
            if _hash(p, ts, task or "", event, data) != h:
                return False, rid
            prev = h
        return True, None

    # ------------------------------------------------------------------ limpiar
    def prune(self, days: int = RETENTION_DAYS) -> int:
        """Borra lo de más de `days` días (nunca menos que `RETENTION_DAYS`: el disparador no lo deja)."""
        limit = self.clock() - max(days, RETENTION_DAYS) * 86400
        with self._lock:
            n = self.db.execute("DELETE FROM ai_audit WHERE ts < ?", (limit,)).rowcount
            self.db.execute("DELETE FROM ai_tool_call WHERE created < ?", (limit,))
            self.db.execute("DELETE FROM ai_approval WHERE requested < ?", (limit,))
        return n
