"""Almacén local de COLLABORATION (sin Qt): `%APPDATA%\\PhootFlow\\colaboracion\\colab.db` (SQLite WAL, D-11/D-13).

Es la verdad del dueño en este equipo; con PhootFlow Cloud habrá un espejo y lo que hagan los invitados bajará de
allí. Aquí solo hay datos: las reglas están en `spaces`, `shares` y `policy`.

El registro de actividad es **solo añadir**: dos disparadores impiden cambiarlo o borrarlo.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time

from collab.model import CollabError

SCHEMA = 1

_DDL = """
create table if not exists meta (k text primary key, v text not null);
create table if not exists space (
    id text primary key, kind text not null, title text not null default '', context text not null default '{}',
    owner_scope text not null default 'local', status text not null default 'active',
    settings text not null default '{}', created real not null);
create table if not exists principal (
    id text primary key, kind text not null, display text not null default '', email text not null default '',
    email_hash text not null default '', account_id text not null default '', verified integer not null default 0,
    created real not null, revoked_at real);
create index if not exists principal_email on principal (email_hash);
create table if not exists participant (
    space_id text not null references space(id) on delete cascade,
    principal_id text not null references principal(id) on delete cascade,
    role text not null, scope text not null default '{}', extra text not null default '[]',
    denied text not null default '[]', invited_by text not null default '', invited_at real not null,
    accepted_at real, expires real, revoked_at real, primary key (space_id, principal_id));
create table if not exists invitation (
    id text primary key, space_id text not null references space(id) on delete cascade,
    principal_id text not null references principal(id) on delete cascade, channel text not null,
    token_hash text not null unique, created real not null, expires real, accepted_at real, revoked_at real);
create table if not exists share (
    id text primary key, space_id text not null references space(id) on delete cascade, title text not null,
    purpose text not null, scope_kind text not null, source text not null default '{}',
    follow integer not null default 0, transport text not null default 'local',
    protection_profile text not null default '', download text not null default '{}', expires real,
    password_hash text not null default '', notes text not null default '[]', created real not null,
    published_at real, revoked_at real);
create table if not exists share_item (
    share_id text not null references share(id) on delete cascade, key text not null, ref text not null,
    asset_id text not null default '', version_id text not null default '', label text not null default '', ord integer not null default 0,
    added_at real not null, removed_at real, primary key (share_id, key));
create index if not exists share_item_asset on share_item (asset_id);
create table if not exists grant_ (
    id text primary key, share_id text not null references share(id) on delete cascade,
    principal_id text not null, permissions text not null default '[]', include text not null default '[]',
    exclude text not null default '[]', unique (share_id, principal_id));
create table if not exists activity (
    seq integer primary key autoincrement, space_id text not null default '', principal_id text not null default '',
    action text not null, target text not null default '', detail text not null default '', at real not null);
create index if not exists activity_space on activity (space_id, seq);
create trigger if not exists activity_no_update before update on activity
    begin select raise(abort, 'el registro de actividad no se cambia'); end;
create trigger if not exists activity_no_delete before delete on activity
    begin select raise(abort, 'el registro de actividad no se borra'); end;
"""

_JSON = {"context": {}, "settings": {}, "scope": {}, "extra": [], "denied": [], "source": {}, "download": {},
         "notes": [], "ref": {}, "permissions": [], "include": [], "exclude": []}


def default_path(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "colaboracion", "colab.db")


def _j(v) -> str:
    return json.dumps(v, ensure_ascii=False, sort_keys=True)


class Store:
    """Una conexión y un candado; seguro entre hilos."""

    def __init__(self, db_path: str):
        self.path = db_path
        if db_path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(db_path, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.execute("pragma foreign_keys = on")
        if db_path != ":memory:":
            self._db.execute("pragma journal_mode = wal")
            self._db.execute("pragma synchronous = normal")
        self._db.executescript(_DDL)
        row = self._db.execute("select v from meta where k = 'schema'").fetchone()
        if row is None:
            self._db.execute("insert into meta values ('schema', ?)", (str(SCHEMA),))
        elif int(row["v"]) > SCHEMA:
            raise CollabError("Los datos de colaboración son de una versión más nueva de PhootFlow.")

    @classmethod
    def for_cfg(cls, cfg_dir: str) -> "Store":
        return cls(default_path(cfg_dir))

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # ---- utilidades
    def tx(self):
        st = self

        class _T:
            def __enter__(self):
                st._lock.acquire()
                st._db.execute("begin immediate")
                return st._db

            def __exit__(self, et, ev, tb):
                try:
                    st._db.execute("rollback" if et else "commit")
                finally:
                    st._lock.release()
        return _T()

    def q(self, sql: str, args=()) -> list[dict]:
        with self._lock:
            return [self._row(r) for r in self._db.execute(sql, args).fetchall()]

    def one(self, sql: str, args=()) -> dict | None:
        r = self.q(sql, args)
        return r[0] if r else None

    @staticmethod
    def _row(r) -> dict:
        d = dict(r)
        for k, default in _JSON.items():
            if k in d and isinstance(d[k], str):
                try:
                    d[k] = json.loads(d[k])
                except ValueError:
                    d[k] = default
        for k in ("verified", "follow"):
            if k in d:
                d[k] = bool(d[k])
        return d

    def insert(self, db, table: str, rec: dict) -> None:
        cols = list(rec)
        vals = [_j(rec[c]) if isinstance(rec[c], (dict, list)) else rec[c] for c in cols]
        db.execute(f"insert into {table} ({', '.join(cols)}) values ({', '.join('?' * len(cols))})", vals)

    def update(self, db, table: str, where: dict, fields: dict) -> None:
        sets = ", ".join(f"{k} = ?" for k in fields)
        vals = [_j(v) if isinstance(v, (dict, list)) else v for v in fields.values()]
        cond = " and ".join(f"{k} = ?" for k in where)
        db.execute(f"update {table} set {sets} where {cond}", vals + list(where.values()))

    # ---- actividad (solo añadir)
    def log(self, db, action: str, space_id: str = "", principal_id: str = "", target: str = "",
            detail: str = "") -> None:
        db.execute("insert into activity (space_id, principal_id, action, target, detail, at) values (?,?,?,?,?,?)",
                   (space_id, principal_id, action, target, detail[:2000], time.time()))

    def activity(self, space_id: str | None = None, since: int = 0, limit: int = 500) -> list[dict]:
        if space_id is None:
            return self.q("select * from activity where seq > ? order by seq limit ?", (since, limit))
        return self.q("select * from activity where space_id = ? and seq > ? order by seq limit ?",
                      (space_id, since, limit))
