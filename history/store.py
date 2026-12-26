"""Historial por acciones de cada archivo: acciones, puntos, ramas, hitos y limpieza (sin Qt).

Diseño aprobado en `PhootFlow Capture Live/docs/16_PDM_HISTORY_AND_BRANCHES.md` §11 (CO-29…CO-36 = D-127…D-134) y
arquitectura de COLLABORATION §15.

    %APPDATA%\\PhootFlow\\historial\\historial.db          índice (SQLite WAL)
    %APPDATA%\\PhootFlow\\historial\\obj\\<aa>\\<sha256>     contenido comprimido (zlib), por su SHA-256

Unidad: **la acción** («Mover capa», «Aplicar preset Boda»). Cada acción guarda el estado del documento como **punto**
(copia completa, cada `CHECK_EVERY` acciones, cada `CHECK_SECONDS` o al guardar) o como **delta** reversible respecto a
la anterior (`history.delta`): una acción se reconstruye con el punto anterior y como mucho `CHECK_EVERY - 1` deltas.
El estado es el JSON que dan los historiales de los módulos (el último elemento del `token()` de su
`RecipeHistory`); su identidad es el SHA-256 del JSON canónico (`canon`): restaurar y volver dan el mismo.

- **Ramas**: punteros a una acción (cabeza) con su punto de partida (base) y su cursor (dónde estás: deshacer lo
  mueve hacia atrás, rehacer hacia la cabeza). Todo archivo tiene la principal. Deshacer y hacer algo nuevo **no tira
  nada**: lo deshecho queda en una rama automática «Alternativa n» (`auto`, sin nombre propio, CO-35).
- **Hitos**, guardados (Ctrl+S: marca pequeña), check-ins, aprobado y compartido son marcas sobre una acción.
- **Privado / equipo** (CO-34, CO-36): acciones, autoguardados y ramas automáticas sin nombre no salen de este equipo.
  `checkin` devuelve lo que ve el equipo: la versión del check-in y, solas, todas las ramas con nombre que cambiaron,
  con sus hitos; `team_view` lo que ya ve.
- **Limpieza** (CO-31): detalle por acción `DETAIL_DAYS` días (`RASTER_DAYS` si el archivo pinta píxeles); después,
  un punto por hora (primer día), por día (primer mes) y por semana (hasta `KEEP_DAYS`), y de lo demás solo el nombre.
  Nunca se limpia lo protegido (`protected`): hitos, cabezas, bases y cursores de rama, check-ins, aprobado y
  compartido. Presupuestos: `FILE_BUDGET` por archivo (se adelanta la limpieza del detalle viejo) y el menor de
  `TOTAL_BUDGET` y `DISK_SHARE` del disco en total (si no cabe, `budget()["autosave"]` = False; nada protegido se
  borra).

No toca los documentos ni los archivos de los módulos: guarda copias del estado. Un archivo con ruta se identifica
por su `file_ref` del registro de Storage si se da uno (un documento movido conserva su historial), si no por la
clave que pase quien llama (`file_for`).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import threading
import time
import uuid
import zlib

from history import delta as D
from textos import claro

SCHEMA = 2                  # 2: varios hitos por acción, cada uno con su origen (a mano = "")
MERGE_SECONDS = 2.0              # pasos seguidos con la misma clave (arrastrar, teclear) = una acción
CHECK_EVERY = 50                 # acciones entre dos puntos (CO-30)
CHECK_SECONDS = 600              # o 10 minutos
SESSION_GAP = 30 * 60            # una pausa más larga empieza otra sesión de trabajo (CO-29)
DETAIL_DAYS = 30                 # detalle por acción (CO-31)
RASTER_DAYS = 7
KEEP_DAYS = 182                  # hasta aquí, un punto por semana; después solo lo protegido
FILE_BUDGET = 250 * 1024 ** 2    # D-96 / CO-22
TOTAL_BUDGET = 5 * 1024 ** 3
DISK_SHARE = 0.03
WARN_SHARE = 0.80
DELTA_MAX = 0.6                  # un delta más grande que esto del estado → punto
KINDS = ("open", "action", "restore", "external", "recovery")
MARKS = ("checkin", "approved", "shared")
BRANCH_STATES = ("active", "archived", "approved")
DAY = 86400.0


class HistoryError(RuntimeError):
    pass


def canon(state) -> str:
    """JSON canónico de un estado (str JSON u objeto)."""
    if isinstance(state, (bytes, bytearray)):
        state = state.decode("utf-8")
    if isinstance(state, str):
        state = json.loads(state)
    return json.dumps(state, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def default_dir(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "historial")


_DDL = """
create table if not exists meta (k text primary key, v text not null);
create table if not exists hfile (
    id text primary key, key text not null unique, module text not null default '', name text not null default '',
    raster integer not null default 0, created real not null, active text, session integer not null default 0);
create table if not exists branch (
    id text primary key, file text not null references hfile(id) on delete cascade, name text not null,
    auto integer not null default 0, base integer, head integer, cursor integer,
    state text not null default 'active', is_main integer not null default 0, created real not null,
    touched real not null, published integer not null default 0, published_head integer, by text not null default '');
create index if not exists br_file on branch (file);
create table if not exists action (
    id integer primary key autoincrement, file text not null references hfile(id) on delete cascade,
    parent integer, t real not null, module text not null default '', action_id text not null default '',
    label text not null default '', key text not null default '', kind text not null default 'action',
    state_sha text not null, chk text, delta text, since integer not null default 0, chk_t real not null,
    detail integer not null default 1, saved integer not null default 0, session integer not null default 0,
    recipe text not null default '', thumb text, size integer not null default 0);
create index if not exists act_file on action (file, t);
create index if not exists act_parent on action (parent);
create table if not exists milestone (
    id integer primary key autoincrement, action integer not null references action(id) on delete cascade,
    file text not null, name text not null, note text not null default '', origin text not null default '',
    created real not null, by text not null default '', published integer not null default 0,
    unique (action, origin, name));
create index if not exists milestone_file on milestone (file);
create table if not exists mark (
    id integer primary key autoincrement, action integer not null references action(id) on delete cascade,
    file text not null, kind text not null, t real not null, data text not null default '{}');
create index if not exists mark_action on mark (action);
create table if not exists blob (sha text primary key, size integer not null, stored integer not null,
    created real not null, last_used real not null);
"""


class HistoryStore:
    """Un historial por equipo. Seguro entre hilos (una conexión y un candado). `clock` se puede sustituir (pruebas)."""

    def __init__(self, root: str, registry=None, clock=time.time):
        self.root = root
        self.signer = lambda: ""                          # quién firma ramas, hitos y aprobaciones (history_shell)
        self.registry = registry
        self.clock = clock
        os.makedirs(os.path.join(root, "obj"), exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(os.path.join(root, "historial.db"), check_same_thread=False,
                                   isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.execute("pragma foreign_keys = on")
        self._db.execute("pragma journal_mode = wal")
        self._db.execute("pragma synchronous = normal")
        self._migrate_milestones()
        self._db.executescript(_DDL)
        row = self._db.execute("select v from meta where k = 'schema'").fetchone()
        if row is None:
            self._db.execute("insert into meta values ('schema', ?)", (str(SCHEMA),))
        elif int(row["v"]) > SCHEMA:
            raise HistoryError("El historial es de una versión más nueva de PhootFlow")
        elif int(row["v"]) < SCHEMA:
            self._db.execute("update meta set v = ? where k = 'schema'", (str(SCHEMA),))
        self._cache: dict[int, object] = {}      # acción → estado (los últimos reconstruidos)

    def _migrate_milestones(self) -> None:
        """Bases de antes (un hito por acción, la acción como clave): a la tabla de ahora sin perder nada. Los que
        juntaban varias instantáneas de un módulo («A · B», nota «<origen>:[nombres]») vuelven a ser uno por nombre."""
        cols = {r[1] for r in self._db.execute("pragma table_info(milestone)")}
        if not cols or "id" in cols:
            return
        self._db.execute("begin")
        try:
            self._db.execute("alter table milestone rename to milestone_v1")
            self._db.execute("""create table milestone (
    id integer primary key autoincrement, action integer not null references action(id) on delete cascade,
    file text not null, name text not null, note text not null default '', origin text not null default '',
    created real not null, by text not null default '', published integer not null default 0,
    unique (action, origin, name))""")
            for r in self._db.execute("select * from milestone_v1").fetchall():
                note, rows = r["note"] or "", None
                if ":[" in note:
                    origin, _, names = note.partition(":")
                    try:
                        names = json.loads(names)
                    except ValueError:
                        names = None
                    if isinstance(names, list) and names and origin and " " not in origin:
                        rows = [(str(n), "", origin) for n in names]
                for name, nt, origin in rows or [(r["name"], note, "")]:
                    self._db.execute("insert or ignore into milestone (action, file, name, note, origin, created, by, "
                                     "published) values (?, ?, ?, ?, ?, ?, ?, ?)",
                                     (r["action"], r["file"], name, nt, origin, r["created"], r["by"],
                                      r["published"]))
            self._db.execute("drop table milestone_v1")
            self._db.execute("commit")
        except Exception:
            self._db.execute("rollback")
            raise

    @classmethod
    def for_cfg(cls, cfg_dir: str, registry=None) -> "HistoryStore":
        return cls(default_dir(cfg_dir), registry)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # ------------------------------------------------------------------ SQL
    def _tx(self):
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

    def _q(self, sql: str, args=()) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute(sql, args).fetchall()

    def _one(self, sql: str, args=()):
        r = self._q(sql, args)
        return r[0] if r else None

    # ------------------------------------------------------------------ almacén por contenido
    def _obj(self, h: str) -> str:
        return os.path.join(self.root, "obj", h[:2], h)

    def _put(self, data: bytes, h: str | None = None) -> str:
        h = h or hashlib.sha256(data).hexdigest()
        p = self._obj(h)
        now = self.clock()
        if not os.path.isfile(p):
            z = zlib.compress(data, 6)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            tmp = p + ".part"
            with open(tmp, "wb") as f:
                f.write(z)
            os.replace(tmp, p)
            with self._lock:
                self._db.execute("insert or replace into blob values (?, ?, ?, ?, ?)",
                                 (h, len(data), len(z), now, now))
        return h

    def _get(self, h: str) -> bytes:
        try:
            with open(self._obj(h), "rb") as f:
                return zlib.decompress(f.read())
        except (OSError, zlib.error) as e:
            raise HistoryError(f"Falta un trozo del historial ({h[:12]}): {claro(e)}") from e

    # ------------------------------------------------------------------ archivos
    def file_for(self, key: str = "", path: str = "", module: str = "", name: str = "", raster: bool = False) -> str:
        """Id del historial de un documento (lo crea con su rama principal si no existe). Con `path` y un registro de
        Storage, la clave es su `file_ref` (sigue al archivo si se mueve); si no, `key` (p. ej. «graphics:<id>»)."""
        if path and self.registry is not None and os.path.isfile(path):
            try:
                key = "ref:" + self.registry.register(path)["id"]
            except Exception:  # noqa: BLE001 — sin registro, la clave de siempre
                pass
        if not key:
            if not path:
                raise HistoryError("Hace falta una clave o una ruta")
            key = "path:" + os.path.normcase(os.path.abspath(path))
        r = self._one("select id from hfile where key = ?", (key,))
        if r:
            if raster:
                with self._lock:
                    self._db.execute("update hfile set raster = 1 where id = ?", (r["id"],))
            return r["id"]
        fid = uuid.uuid4().hex
        now = self.clock()
        bid = uuid.uuid4().hex
        with self._tx() as db:
            db.execute("insert into hfile (id, key, module, name, raster, created, active) values (?, ?, ?, ?, ?, ?, ?)",
                       (fid, key, module, name, int(raster), now, bid))
            db.execute("insert into branch (id, file, name, is_main, created, touched) values (?, ?, ?, 1, ?, ?)",
                       (bid, fid, "Principal", now, now))
        return fid

    def file(self, fid: str) -> dict:
        r = self._one("select * from hfile where id = ?", (fid,))
        if not r:
            raise HistoryError("Archivo sin historial")
        return dict(r)

    def files(self) -> list[dict]:
        return [dict(r) for r in self._q("select * from hfile order by created")]

    def forget(self, fid: str) -> None:
        """Quita el historial de un archivo (sus trozos se borran en la siguiente limpieza)."""
        with self._tx() as db:
            db.execute("delete from mark where file = ?", (fid,))
            db.execute("delete from milestone where file = ?", (fid,))
            db.execute("update action set parent = null where file = ?", (fid,))
            db.execute("delete from action where file = ?", (fid,))
            db.execute("delete from branch where file = ?", (fid,))
            db.execute("delete from hfile where id = ?", (fid,))

    # ------------------------------------------------------------------ ramas
    def branch(self, bid: str) -> dict:
        r = self._one("select * from branch where id = ?", (bid,))
        if not r:
            raise HistoryError("Rama desconocida")
        return dict(r)

    def active(self, fid: str) -> dict:
        return self.branch(self.file(fid)["active"])

    def branches(self, fid: str, archived: bool = True) -> list[dict]:
        rows = self._q("select * from branch where file = ? order by is_main desc, created", (fid,))
        out = []
        for r in rows:
            b = dict(r)
            if not archived and b["state"] == "archived":
                continue
            b["team"] = bool(b["published"]) and not b["auto"]     # lo ve el equipo (CO-36)
            b["private"] = bool(b["auto"])
            out.append(b)
        return out

    def _set_branch(self, db, bid: str, **kw) -> None:
        cols = ", ".join(f"{k} = ?" for k in kw)
        db.execute(f"update branch set {cols} where id = ?", (*kw.values(), bid))

    def _next_alt(self, fid: str) -> str:
        n = len(self._q("select 1 from branch where file = ? and is_main = 0", (fid,))) + 2
        names = {r["name"] for r in self._q("select name from branch where file = ?", (fid,))}
        while f"Alternativa {n}" in names:
            n += 1
        return f"Alternativa {n}"

    def new_branch(self, fid: str, from_action: int | None = None, name: str = "", by: str = "") -> str:
        """«Recuperar como rama nueva» desde cualquier acción (por defecto, donde estás). La rama nueva pasa a ser la
        activa; la de antes no cambia. Sin nombre se llama «Alternativa n» (y ya tiene nombre: no es automática)."""
        by = by or self.signer()           # quien ha entrado (D-447)
        src = from_action if from_action is not None else self.active(fid)["cursor"]
        if src is not None:
            self.action(src)
        now = self.clock()
        bid = uuid.uuid4().hex
        with self._tx() as db:
            db.execute("insert into branch (id, file, name, auto, base, head, cursor, created, touched, by) "
                       "values (?, ?, ?, 0, ?, ?, ?, ?, ?, ?)",
                       (bid, fid, name.strip() or self._next_alt(fid), src, src, src, now, now, by))
            db.execute("update hfile set active = ? where id = ?", (bid, fid))
        if src is not None:
            self.materialize(src)
        return bid

    def checkout(self, fid: str, bid: str):
        """Cambia a otra rama: devuelve el estado de su cursor (lo que abre el módulo)."""
        b = self.branch(bid)
        if b["file"] != fid:
            raise HistoryError("La rama es de otro archivo")
        with self._tx() as db:
            db.execute("update hfile set active = ? where id = ?", (bid, fid))
            if b["state"] == "archived":
                self._set_branch(db, bid, state="active", touched=self.clock())
        return self.state(b["cursor"]) if b["cursor"] is not None else None

    def main_branch(self, fid: str) -> dict:
        r = self._one("select * from branch where file = ? and is_main = 1", (fid,))
        if not r:
            raise HistoryError("El archivo no tiene rama principal")
        return dict(r)

    def tagged_branch(self, fid: str, tag: str, name: str = "", from_action: int | None = None) -> str:
        """La rama de `tag` (p. ej. «copy:2», una copia virtual de Studio): la crea la primera vez desde
        `from_action` (por defecto, donde está la principal) con `name`, y la recuerda en `meta`. No cambia la rama
        activa. Si aquella se eliminó, crea otra."""
        k = f"tag:{fid}:{tag}"
        row = self._one("select v from meta where k = ?", (k,))
        if row:
            try:
                b = self.branch(row["v"])
                if b["file"] == fid:
                    return b["id"]
            except HistoryError:
                pass
        active = self.file(fid)["active"]
        src = from_action if from_action is not None else self.main_branch(fid)["cursor"]
        bid = self.new_branch(fid, src, name)
        with self._tx() as db:
            db.execute("insert or replace into meta (k, v) values (?, ?)", (k, bid))
            db.execute("update hfile set active = ? where id = ?", (active, fid))
        return bid

    def is_tagged(self, bid: str | None) -> bool:
        """¿Es la rama de una etiqueta (`tagged_branch`)?"""
        return bool(bid) and self._one("select 1 from meta where k like 'tag:%' and v = ?", (bid,)) is not None

    def rename_branch(self, bid: str, name: str, allowed: bool = True) -> None:
        """Poner nombre. Una rama automática pasa a ser una rama con nombre: la verá el equipo desde el siguiente
        check-in (CO-36). `allowed`: en un Workspace, si quien lo pide tiene `ramas.crear` (lo decide quien llama con
        la política de COLLABORATION)."""
        if not name.strip():
            raise HistoryError("La rama necesita un nombre")
        if not allowed:
            raise PermissionError("No tienes permiso para crear ramas en este espacio")
        with self._tx() as db:
            self._set_branch(db, bid, name=name.strip(), auto=0, touched=self.clock())

    def archive_branch(self, bid: str) -> None:
        b = self.branch(bid)
        if b["is_main"]:
            raise HistoryError("La rama principal no se archiva")
        with self._tx() as db:
            self._set_branch(db, bid, state="archived")
            f = db.execute("select active from hfile where id = ?", (b["file"],)).fetchone()
            if f["active"] == bid:
                main = db.execute("select id from branch where file = ? and is_main = 1", (b["file"],)).fetchone()
                db.execute("update hfile set active = ? where id = ?", (main["id"], b["file"]))

    def set_main(self, bid: str) -> None:
        b = self.branch(bid)
        with self._tx() as db:
            db.execute("update branch set is_main = 0 where file = ?", (b["file"],))
            self._set_branch(db, bid, is_main=1, state="active" if b["state"] == "archived" else b["state"])

    def delete_plan(self, bid: str) -> dict:
        """Qué libera eliminar la rama, sin tocar nada: {ok, reason, actions, bytes}. Solo lo que es **solo** suyo:
        nunca el tramo común con otra rama, lo aprobado, lo compartido, un hito ni un check-in."""
        b = self.branch(bid)
        if b["is_main"]:
            return {"ok": False, "reason": "La rama principal no se elimina: elige antes otra como principal.",
                    "actions": 0, "bytes": 0, "ids": []}
        others = set()
        for o in self._q("select * from branch where file = ? and id != ?", (b["file"], bid)):
            for col in ("head", "base", "cursor"):
                if o[col] is not None:
                    others.update(self.chain(o[col]))
        own = [a for a in (self.chain(b["head"]) if b["head"] is not None else []) if a not in others]
        prot = self._protected_ids(b["file"], with_branches=False)
        blocked = [a for a in own if a in prot]
        if blocked:
            kinds = {r["kind"] for r in self._q(
                f"select kind from mark where action in ({','.join('?' * len(blocked))})", blocked)}
            if self._q(f"select 1 from milestone where action in ({','.join('?' * len(blocked))})", blocked):
                kinds.add("hito")
            names = {"approved": "algo aprobado", "shared": "algo compartido", "checkin": "un check-in",
                     "hito": "un hito"}
            why = ", ".join(sorted(names.get(k, k) for k in kinds))
            return {"ok": False, "reason": f"La rama tiene {why}: no se puede eliminar.", "actions": len(own),
                    "bytes": 0, "ids": own}
        gone = list(self._shas_of(own) - self._shas_of(a for a in self._all_ids(b["file"]) if a not in own))
        size = 0
        for i in range(0, len(gone), 500):
            part = gone[i:i + 500]
            size += self._one(f"select coalesce(sum(stored), 0) s from blob where sha in "
                              f"({','.join('?' * len(part))})", part)["s"]
        return {"ok": True, "reason": "", "actions": len(own), "bytes": size, "ids": own}

    def delete_branch(self, bid: str, allowed: bool = True) -> dict:
        """Eliminar de verdad (solo explícito, con la confirmación de `delete_plan`). `allowed`: `ramas.borrar` en un
        Workspace."""
        if not allowed:
            raise PermissionError("No tienes permiso para eliminar ramas en este espacio")
        plan = self.delete_plan(bid)
        if not plan["ok"]:
            raise HistoryError(plan["reason"])
        b = self.branch(bid)
        ids = plan["ids"]
        with self._tx() as db:
            if ids:
                q = ",".join("?" * len(ids))
                db.execute(f"delete from mark where action in ({q})", ids)
                db.execute(f"update action set parent = null where id in ({q})", ids)
                db.execute(f"delete from action where id in ({q})", ids)
            db.execute("delete from branch where id = ?", (bid,))
            f = db.execute("select active from hfile where id = ?", (b["file"],)).fetchone()
            if f["active"] == bid:
                main = db.execute("select id from branch where file = ? and is_main = 1", (b["file"],)).fetchone()
                db.execute("update hfile set active = ? where id = ?", (main["id"], b["file"]))
        for a in ids:
            self._cache.pop(a, None)
        self._sweep()
        return plan

    # ------------------------------------------------------------------ acciones
    def action(self, aid: int) -> dict:
        r = self._one("select * from action where id = ?", (aid,))
        if not r:
            raise HistoryError("Acción desconocida")
        return dict(r)

    def chain(self, aid: int) -> list[int]:
        """Ids desde la primera acción hasta `aid` (incluida)."""
        rows = self._q("with recursive c(id, parent) as (select id, parent from action where id = ? union all "
                       "select a.id, a.parent from action a join c on a.id = c.parent) select id from c", (aid,))
        return [r["id"] for r in reversed(rows)]

    def _all_ids(self, fid: str) -> list[int]:
        return [r["id"] for r in self._q("select id from action where file = ? order by id", (fid,))]

    def _shas_of(self, ids) -> set:
        ids = list(ids)
        out = set()
        for i in range(0, len(ids), 500):
            part = ids[i:i + 500]
            for r in self._q(f"select chk, delta, thumb from action where id in ({','.join('?' * len(part))})",
                             part):
                out.update(x for x in (r["chk"], r["delta"], r["thumb"]) if x)
        return out

    def state(self, aid: int):
        """El estado del documento tras la acción `aid` (objeto JSON). HistoryError si su detalle ya se limpió."""
        if aid in self._cache:
            return self._cache[aid]
        a = self.action(aid)
        if a["chk"]:
            obj = json.loads(self._get(a["chk"]).decode("utf-8"))
        elif a["delta"] and a["parent"] is not None:
            obj = D.apply(self.state(a["parent"]), json.loads(self._get(a["delta"]).decode("utf-8")))
        else:
            raise HistoryError("Esa acción ya solo conserva su nombre: no se puede volver a ella")
        self._remember(aid, obj)
        return obj

    def restorable(self, aid: int) -> bool:
        a = self.action(aid)
        while not a["chk"]:
            if not a["delta"] or a["parent"] is None:
                return False
            a = self.action(a["parent"])
        return True

    def _remember(self, aid: int, obj) -> None:
        self._cache[aid] = obj
        while len(self._cache) > 64:
            self._cache.pop(next(iter(self._cache)))

    def materialize(self, aid: int) -> None:
        """Convierte la acción en punto (copia completa) si no lo era."""
        a = self.action(aid)
        if a["chk"]:
            return
        text = canon(self.state(aid))
        h = self._put(text.encode("utf-8"), a["state_sha"])
        with self._lock:
            self._db.execute("update action set chk = ?, since = 0, chk_t = t, detail = 1 where id = ?", (h, aid))

    def open(self, fid: str, state, module: str = "", label: str = "Abrir"):
        """Al abrir un documento: si el historial está vacío, guarda el estado de partida (no sale en la línea). Si
        el documento en disco no es el del cursor (cambió fuera de PhootFlow), lo apunta como «Cambiado fuera»."""
        b = self.active(fid)
        if b["cursor"] is None:
            return self.record(fid, state, label=label, module=module, kind="open")
        text = canon(state)
        if self.action(b["cursor"])["state_sha"] != sha(text):
            return self.record(fid, text, label="Cambiado fuera de PhootFlow", module=module, kind="external")
        return None

    def record(self, fid: str, state, label: str = "", module: str = "", action_id: str = "", key: str = "",
               kind: str = "action", recipe: str = "", force_point: bool = False, t: float | None = None,
               merge: bool = False):
        """Apunta una acción con el estado que deja. Devuelve su id, o None si el estado no cambió. Si se había
        deshecho algo, lo deshecho pasa a una rama automática (CO-35) y la rama actual sigue con esta acción.
        Sin `label`, el nombre sale del cambio (`delta.describe`: «Mover», «Añadir»…). `merge` con `key`: si la
        última acción es de la misma clave, de hace menos de `MERGE_SECONDS` y nada depende de ella, se rehace con
        este estado (un arrastre = una acción); devuelve su id."""
        if kind not in KINDS:
            raise HistoryError(f"Tipo de acción desconocido: {kind}")
        text = canon(state)
        h = sha(text)
        now = self.clock() if t is None else t
        with self._lock:
            f = self.file(fid)
            b = self.branch(f["active"])
            cur = self.action(b["cursor"]) if b["cursor"] is not None else None
            if cur is not None and cur["state_sha"] == h:
                return None
            obj = json.loads(text)
            if merge and key and kind == "action" and cur is not None and self._mergeable(cur, b, key, now):
                return self._merge(cur, obj, text, h, now)
            if not label and kind == "action" and cur is not None:
                try:
                    label = D.describe(D.diff(self.state(cur["id"]), obj))
                except (HistoryError, TypeError, KeyError, IndexError, ValueError):
                    label = ""
            chk = dlt = None
            since, chk_t = 0, now
            if cur is not None and not force_point and kind == "action" and cur["detail"]:
                since, chk_t = cur["since"] + 1, cur["chk_t"]
                if since < CHECK_EVERY and now - chk_t < CHECK_SECONDS:
                    try:
                        ops = D.diff(self.state(cur["id"]), obj)
                        dtext = json.dumps(ops, separators=(",", ":"), ensure_ascii=False)
                        if len(dtext) <= DELTA_MAX * len(text) and \
                                canon(D.apply(self.state(cur["id"]), ops)) == text:
                            dlt = self._put(dtext.encode("utf-8"))
                    except (HistoryError, TypeError, KeyError, IndexError, ValueError):
                        dlt = None
            if dlt is None:
                chk = self._put(text.encode("utf-8"), h)
                since, chk_t = 0, now
            last = self._one("select max(t) m from action where file = ?", (fid,))["m"]
            session = f["session"] + (1 if last is None or now - last > SESSION_GAP else 0)
            with self._tx() as db:
                if cur is not None and b["head"] != b["cursor"]:
                    db.execute("insert into branch (id, file, name, auto, base, head, cursor, created, touched) "
                               "values (?, ?, ?, 1, ?, ?, ?, ?, ?)",
                               (uuid.uuid4().hex, fid, self._next_alt(fid), b["cursor"], b["head"], b["head"],
                                now, now))
                c = db.execute(
                    "insert into action (file, parent, t, module, action_id, label, key, kind, state_sha, chk, "
                    "delta, since, chk_t, session, recipe, size) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (fid, cur["id"] if cur else None, now, module or f["module"], action_id, label, key, kind, h,
                     chk, dlt, since, chk_t, session, recipe, len(text)))
                aid = c.lastrowid
                self._set_branch(db, b["id"], head=aid, cursor=aid, touched=now,
                                 **({"base": aid} if b["base"] is None and b["head"] is None else {}))
                db.execute("update hfile set session = ? where id = ?", (session, fid))
            self._remember(aid, obj)
            return aid

    def _mergeable(self, cur, b, key: str, now: float) -> bool:
        if cur["key"] != key or cur["kind"] != "action" or cur["parent"] is None or b["cursor"] != b["head"] \
                or now - cur["t"] > MERGE_SECONDS or not cur["detail"]:
            return False
        aid = cur["id"]
        return not (self._one("select 1 x from action where parent = ?", (aid,))
                    or self._one("select 1 x from mark where action = ?", (aid,))
                    or self._one("select 1 x from milestone where action = ?", (aid,))
                    or self._one("select 1 x from branch where base = ? or (head = ? and id != ?) "
                                 "or (cursor = ? and id != ?)", (aid, aid, b["id"], aid, b["id"])))

    def _merge(self, cur, obj, text: str, h: str, now: float) -> int:
        """Rehace la acción `cur` con otro estado, guardado desde su padre."""
        aid, parent = cur["id"], self.action(cur["parent"])
        chk = dlt = None
        since, chk_t = cur["since"], cur["chk_t"]
        if cur["delta"] and parent["detail"]:
            try:
                base = self.state(parent["id"])
                ops = D.diff(base, obj)
                dtext = json.dumps(ops, separators=(",", ":"), ensure_ascii=False)
                if len(dtext) <= DELTA_MAX * len(text) and canon(D.apply(base, ops)) == text:
                    dlt = self._put(dtext.encode("utf-8"))
            except (HistoryError, TypeError, KeyError, IndexError, ValueError):
                dlt = None
        if dlt is None:
            chk = self._put(text.encode("utf-8"), h)
            since, chk_t = 0, now
        with self._tx() as db:
            db.execute("update action set state_sha = ?, chk = ?, delta = ?, since = ?, chk_t = ?, t = ?, size = ?, "
                       "thumb = null where id = ?", (h, chk, dlt, since, chk_t, now, len(text), aid))
        self._cache.pop(aid, None)
        self._remember(aid, obj)
        return aid

    def undo(self, fid: str):
        """Ctrl+Z del historial: el cursor de la rama activa pasa a la acción anterior. Devuelve el estado al que
        volver, o None si no hay más (o si su detalle ya se limpió). Funciona tras cerrar y reabrir (CO-32)."""
        b = self.active(fid)
        if b["cursor"] is None:
            return None
        a = self.action(b["cursor"])
        if a["parent"] is None or a["kind"] == "open" or not self.restorable(a["parent"]):
            return None
        st = self.state(a["parent"])
        with self._tx() as db:
            self._set_branch(db, b["id"], cursor=a["parent"], touched=self.clock())
        return st

    def redo(self, fid: str):
        """Rehacer: el cursor avanza una acción hacia la cabeza de la rama. Siempre disponible mientras haya algo
        deshecho, también tras reabrir (CO-35). Devuelve el estado o None."""
        b = self.active(fid)
        if b["cursor"] is None or b["cursor"] == b["head"]:
            return None
        path = self.chain(b["head"])
        if b["cursor"] not in path:
            return None
        nxt = path[path.index(b["cursor"]) + 1]
        st = self.state(nxt)
        with self._tx() as db:
            self._set_branch(db, b["id"], cursor=nxt, touched=self.clock())
        return st

    def can_undo(self, fid: str) -> bool:
        b = self.active(fid)
        if b["cursor"] is None:
            return False
        a = self.action(b["cursor"])
        return a["parent"] is not None and a["kind"] != "open" and self.restorable(a["parent"])

    def can_redo(self, fid: str) -> bool:
        b = self.active(fid)
        return b["cursor"] is not None and b["cursor"] != b["head"]

    def seek(self, fid: str, state) -> str | None:
        """Si el módulo ha deshecho o rehecho por su cuenta (su propia pila), mueve el cursor a la acción vecina con
        ese estado: «undo», «redo» o None si no es ninguna (entonces es una acción nueva)."""
        b = self.active(fid)
        if b["cursor"] is None:
            return None
        h = sha(canon(state))
        a = self.action(b["cursor"])
        if a["parent"] is not None and a["kind"] != "open" and self.action(a["parent"])["state_sha"] == h:
            with self._tx() as db:
                self._set_branch(db, b["id"], cursor=a["parent"], touched=self.clock())
            return "undo"
        if b["cursor"] != b["head"]:
            path = self.chain(b["head"])
            if b["cursor"] in path:
                nxt = path[path.index(b["cursor"]) + 1]
                if self.action(nxt)["state_sha"] == h:
                    with self._tx() as db:
                        self._set_branch(db, b["id"], cursor=nxt, touched=self.clock())
                    return "redo"
        return None

    def restore(self, fid: str, aid: int):
        """«Volver aquí»: una acción nueva en la rama activa con el estado de `aid` (nada de lo de después se pierde).
        Devuelve (id de la acción nueva o None si ya estabas ahí, estado)."""
        st = self.state(aid)
        a = self.action(aid)
        when = time.strftime("%H:%M", time.localtime(a["t"]))
        new = self.record(fid, st, label=f"Volver a «{a['label'] or 'la acción'}» ({when})", kind="restore",
                          force_point=True)
        return new, st

    def set_thumb(self, aid: int, png: bytes) -> None:
        h = self._put(png)
        with self._lock:
            self._db.execute("update action set thumb = ? where id = ?", (h, aid))

    def thumb(self, aid: int) -> bytes | None:
        a = self.action(aid)
        return self._get(a["thumb"]) if a["thumb"] else None

    # ------------------------------------------------------------------ marcas
    def mark_saved(self, fid: str) -> int | None:
        """Ctrl+S: marca pequeña en la acción actual, que pasa a ser punto (CO-33). Los autoguardados no marcan."""
        b = self.active(fid)
        if b["cursor"] is None:
            return None
        self.materialize(b["cursor"])
        with self._lock:
            self._db.execute("update action set saved = 1 where id = ?", (b["cursor"],))
        return b["cursor"]

    def add_milestone(self, fid: str, name: str, aid: int | None = None, note: str = "", by: str = "",
                      origin: str = "") -> int:
        """Un hito en `aid` (la acción actual si no). Una acción puede tener varios: los puestos a mano (`origin`
        vacío) y los de cada módulo (`origin` = su etiqueta, p. ej. «studio-snapshot»). El mismo nombre del mismo
        origen en la misma acción no se repite. Devuelve la acción."""
        by = by or self.signer()           # quien ha entrado (D-447)
        aid = aid if aid is not None else self.active(fid)["cursor"]
        if aid is None:
            raise HistoryError("No hay nada en el historial todavía")
        if not name.strip():
            raise HistoryError("El hito necesita un nombre")
        self.materialize(aid)
        with self._lock:
            self._db.execute("insert into milestone (action, file, name, note, origin, created, by) "
                             "values (?, ?, ?, ?, ?, ?, ?) on conflict (action, origin, name) do update set "
                             "note = excluded.note, by = excluded.by",
                             (aid, fid, name.strip(), note, origin, self.clock(), by))
        return aid

    def remove_milestone(self, aid: int | None = None, origin: str | None = "", name: str | None = None,
                         fid: str | None = None) -> int:
        """Quita hitos: los de la acción `aid` (o de todo el archivo `fid`) de ese `origin` («» = los puestos a
        mano; None = de cualquier origen) y, si se da, con ese `name`. Los de otro origen se quedan. Devuelve
        cuántos."""
        sql, args = "delete from milestone where 1 = 1", []
        if aid is not None:
            sql += " and action = ?"
            args.append(aid)
        if fid is not None:
            sql += " and file = ?"
            args.append(fid)
        if aid is None and fid is None:
            raise HistoryError("Falta la acción o el archivo del hito")
        if origin is not None:
            sql += " and origin = ?"
            args.append(origin)
        if name is not None:
            sql += " and name = ?"
            args.append(name)
        with self._lock:
            return self._db.execute(sql, args).rowcount

    def rename_milestone(self, fid: str, origin: str, old: str, new: str) -> int:
        with self._lock:
            return self._db.execute("update or ignore milestone set name = ? where file = ? and origin = ? and "
                                    "name = ?", (new.strip(), fid, origin, old)).rowcount

    def milestones(self, fid: str) -> list[dict]:
        return [dict(r) for r in self._q("select m.*, a.t as at from milestone m join action a on a.id = m.action "
                                         "where m.file = ? order by a.t, m.id", (fid,))]

    def _mark(self, fid: str, aid: int, kind: str, **data) -> None:
        self.materialize(aid)
        with self._lock:
            self._db.execute("insert into mark (action, file, kind, t, data) values (?, ?, ?, ?, ?)",
                             (aid, fid, kind, self.clock(), json.dumps(data, ensure_ascii=False)))

    def marks(self, fid: str, kind: str | None = None) -> list[dict]:
        rows = self._q("select * from mark where file = ?" + (" and kind = ?" if kind else "") + " order by t",
                       (fid, kind) if kind else (fid,))
        return [dict(r, data=json.loads(r["data"] or "{}")) for r in rows]

    def approve(self, fid: str, aid: int, by: str = "", version_id: str = "") -> None:
        """Aprobado (C4): la acción queda protegida y su rama, «aprobada»."""
        by = by or self.signer()           # quien ha entrado (D-447)
        self._mark(fid, aid, "approved", by=by, version_id=version_id)
        with self._tx() as db:
            for r in db.execute("select id, head from branch where file = ?", (fid,)).fetchall():
                if r["head"] == aid:
                    self._set_branch(db, r["id"], state="approved")

    def mark_shared(self, fid: str, aid: int, share_id: str) -> None:
        self._mark(fid, aid, "shared", share=share_id)

    def unmark_shared(self, fid: str, share_id: str) -> None:
        with self._lock:
            for m in self.marks(fid, "shared"):
                if m["data"].get("share") == share_id:
                    self._db.execute("delete from mark where id = ?", (m["id"],))

    def proposal(self, fid: str, branch_ids: list[str]) -> list[dict]:
        """H4, «Proponer al cliente»: la cabeza de cada rama elegida, para un Share (lista explícita, D-08). Quien crea
        el Share llama luego a `mark_shared` con su id."""
        out = []
        for bid in branch_ids:
            b = self.branch(bid)
            if b["file"] != fid or b["head"] is None:
                continue
            self.materialize(b["head"])
            a = self.action(b["head"])
            out.append({"branch": bid, "name": b["name"], "action": a["id"], "state_sha": a["state_sha"],
                        "state": self.state(a["id"])})
        return out

    # ------------------------------------------------------------------ equipo (CO-34, CO-36)
    def checkin(self, fid: str, version_id: str = "", by: str = "", reservation: str = "") -> dict:
        """Check-in en un Workspace: marca la versión entregada (acción actual de la rama activa) y devuelve lo que
        pasa a ver el equipo: esa versión y, **solas**, todas las ramas con nombre que cambiaron desde el anterior
        check-in con sus hitos y lo aprobado. Nunca la lista de acciones, los autoguardados ni las ramas automáticas
        sin nombre. Quien llama sube los bytes al almacenamiento del cliente y los metadatos al servidor."""
        by = by or self.signer()           # quien ha entrado (D-447)
        b = self.active(fid)
        if b["cursor"] is None:
            raise HistoryError("No hay nada que entregar")
        aid = b["cursor"]
        self._mark(fid, aid, "checkin", by=by, version_id=version_id, branch=b["id"], reservation=reservation)
        a = self.action(aid)
        out = {"version": {"action": aid, "state_sha": a["state_sha"], "version_id": version_id,
                           "branch": b["id"], "by": by, "t": self.clock()},
               "branches": [], "milestones": [], "approved": []}
        named = [x for x in self.branches(fid) if not x["auto"] and x["head"] is not None]
        for x in named:
            if x["published"] and x["published_head"] == x["head"]:
                continue
            self.materialize(x["head"])
            h = self.action(x["head"])
            out["branches"].append({"id": x["id"], "name": x["name"], "head": x["head"],
                                    "head_sha": h["state_sha"], "base": x["base"], "is_main": bool(x["is_main"]),
                                    "state": x["state"]})
        visible = set()
        for x in named:
            visible.update(self.chain(x["head"]))
        new_ms = [m for m in self.milestones(fid) if not m["published"] and m["action"] in visible]
        for m in new_ms:
            out["milestones"].append({"action": m["action"], "name": m["name"], "note": m["note"],
                                      "state_sha": self.action(m["action"])["state_sha"]})
        out["approved"] = [{"action": m["action"], "version_id": m["data"].get("version_id", "")}
                           for m in self.marks(fid, "approved")]
        with self._tx() as db:
            for x in out["branches"]:
                self._set_branch(db, x["id"], published=1, published_head=x["head"])
            for m in new_ms:
                db.execute("update milestone set published = 1 where id = ?", (m["id"],))
        return out

    def team_view(self, fid: str) -> dict:
        """Lo que ya ve el equipo de este archivo: check-ins, ramas con nombre publicadas (con la cabeza del último
        check-in), hitos publicados y lo aprobado."""
        return {
            "checkins": [{"action": m["action"], **m["data"]} for m in self.marks(fid, "checkin")],
            "branches": [{"id": b["id"], "name": b["name"], "head": b["published_head"], "is_main": bool(b["is_main"]),
                          "state": b["state"]} for b in self.branches(fid) if b["team"]],
            "milestones": [{"action": m["action"], "name": m["name"], "note": m["note"]}
                           for m in self.milestones(fid) if m["published"]],
            "approved": [{"action": m["action"], **m["data"]} for m in self.marks(fid, "approved")],
        }

    def recovery_branch(self, fid: str, person: str, state, module: str = "") -> str:
        """Reserva perdida (H5): el trabajo sin entregar queda en la rama «Recuperación de <persona>»."""
        cur = self.active(fid)["cursor"]
        bid = self.new_branch(fid, cur, f"Recuperación de {person}", by=person)
        self.record(fid, state, label="Trabajo sin entregar", module=module, kind="recovery", force_point=True)
        return bid

    # ------------------------------------------------------------------ línea de tiempo (para la interfaz)
    def timeline(self, fid: str, bid: str | None = None, undone: bool = True) -> dict:
        """La línea de tiempo de una rama para la tira «Historial»: sesiones de trabajo (la más nueva primero) →
        horas → filas. Cada fila agrupa acciones seguidas iguales («Mover capa ×12»). Lo deshecho (después del
        cursor) va con `undone` = True. Ver `history/__init__.py` para la forma exacta."""
        b = self.branch(bid) if bid else self.active(fid)
        if b["head"] is None:
            return {"branch": b, "cursor": None, "can_undo": False, "can_redo": False, "sessions": []}
        ids = self.chain(b["head"])
        cur_i = ids.index(b["cursor"]) if b["cursor"] in ids else len(ids) - 1
        rows = {}
        for i in range(0, len(ids), 500):
            part = ids[i:i + 500]
            for r in self._q(f"select * from action where id in ({','.join('?' * len(part))})", part):
                rows[r["id"]] = dict(r)
        ms: dict[int, dict] = {}
        for m in self.milestones(fid):                  # varios en la misma acción: un solo hito con sus nombres
            x = ms.setdefault(m["action"], {"name": [], "note": [], "items": []})
            x["name"].append(m["name"])
            if m["note"]:
                x["note"].append(m["note"])
            x["items"].append({"id": m["id"], "name": m["name"], "note": m["note"], "origin": m["origin"]})
        ms = {k: {"name": " · ".join(v["name"]), "note": " · ".join(v["note"]), "items": v["items"]}
              for k, v in ms.items()}
        mk: dict[int, list] = {}
        for m in self.marks(fid):
            mk.setdefault(m["action"], []).append({"kind": m["kind"], **m["data"]})
        born: dict[int, list] = {}
        for x in self.branches(fid):
            if x["id"] != b["id"] and x["base"] is not None:
                born.setdefault(x["base"], []).append({"id": x["id"], "name": x["name"], "auto": bool(x["auto"]),
                                                       "state": x["state"]})
        items: list[dict] = []
        for i, aid in enumerate(ids):
            a = rows[aid]
            is_undone = i > cur_i
            if is_undone and not undone:
                break
            if a["kind"] == "open":
                continue
            row = {"id": aid, "ids": [aid], "label": a["label"] or "Editar", "count": 1, "t": a["t"], "t0": a["t"],
                   "module": a["module"], "action_id": a["action_id"], "kind": a["kind"], "recipe": a["recipe"],
                   "restorable": bool(a["detail"]) and (bool(a["chk"]) or bool(a["delta"])),
                   "saved": bool(a["saved"]), "milestone": ms.get(aid),
                   "marks": mk.get(aid, []), "branches": born.get(aid, []), "undone": is_undone,
                   "current": aid == b["cursor"], "session": a["session"], "thumb": bool(a["thumb"])}
            prev = items[-1] if items else None
            if prev and prev["label"] == row["label"] and prev["action_id"] == row["action_id"] and \
                    prev["kind"] == "action" == row["kind"] and prev["session"] == row["session"] and \
                    prev["undone"] == row["undone"] and (a["key"] or a["action_id"]) and \
                    not (prev["milestone"] or prev["marks"] or prev["branches"] or prev["saved"]) and \
                    rows[prev["id"]]["key"] == a["key"] and \
                    time.localtime(prev["t"]).tm_hour == time.localtime(a["t"]).tm_hour:
                prev.update(id=aid, t=a["t"], count=prev["count"] + 1, restorable=row["restorable"],
                            saved=row["saved"], milestone=row["milestone"], marks=row["marks"],
                            branches=row["branches"], current=prev["current"] or row["current"],
                            thumb=row["thumb"])
                prev["ids"].append(aid)
                continue
            items.append(row)
        sessions: list[dict] = []
        for it in items:
            if not sessions or sessions[-1]["session"] != it["session"]:
                sessions.append({"session": it["session"], "start": it["t0"], "end": it["t"], "count": 0,
                                 "hours": []})
            s = sessions[-1]
            s["end"] = it["t"]
            s["count"] += it["count"]
            hour = int(it["t0"] // 3600)
            if not s["hours"] or s["hours"][-1]["hour"] != hour:
                s["hours"].append({"hour": hour, "start": hour * 3600.0, "end": hour * 3600.0 + 3600, "count": 0,
                                   "items": []})
            s["hours"][-1]["count"] += it["count"]
            s["hours"][-1]["items"].append(it)
        for s in sessions:
            for hh in s["hours"]:
                hh["items"].reverse()
            s["hours"].reverse()
        sessions.reverse()
        return {"branch": b, "cursor": b["cursor"], "can_undo": self.can_undo(fid) if b["id"] == self.file(fid)[
            "active"] else False, "can_redo": b["cursor"] != b["head"], "sessions": sessions}

    # ------------------------------------------------------------------ importar las versiones de antes (H1)
    def import_versions(self, fid: str, items: list[dict], module: str = "") -> int:
        """Las versiones guardadas por Flow, Fashion y los workspaces (`{time, state, label}`, en cualquier orden) como
        acciones «Versión guardada» en la principal, antes de lo que ya hubiera; las con nombre, como hitos. Idempotente:
        lo ya importado (mismo estado y hora) no se repite."""
        f = self.file(fid)
        done = {(round(r["t"], 3), r["state_sha"]) for r in self._q(
            "select t, state_sha from action where file = ? and kind = 'external'", (fid,))}
        items = sorted(items, key=lambda x: x["time"])
        n = 0
        main = self._one("select * from branch where file = ? and is_main = 1", (fid,))
        first = None
        if main["head"] is not None:
            first = self.chain(main["head"])[0]
        prev = None
        for it in items:
            text = canon(it["state"])
            h = sha(text)
            if (round(it["time"], 3), h) in done:
                continue
            ck = self._put(text.encode("utf-8"), h)
            with self._tx() as db:
                c = db.execute("insert into action (file, parent, t, module, label, kind, state_sha, chk, chk_t, "
                               "size) values (?, ?, ?, ?, ?, 'external', ?, ?, ?, ?)",
                               (fid, prev, it["time"], module or f["module"],
                                it.get("label") or "Versión guardada", h, ck, it["time"], len(text)))
                prev = c.lastrowid
                if it.get("label"):
                    db.execute("insert or ignore into milestone (action, file, name, created) values (?, ?, ?, ?)",
                               (prev, fid, it["label"], self.clock()))
            n += 1
        if prev is not None:
            with self._tx() as db:
                if first is not None:
                    db.execute("update action set parent = ? where id = ?", (prev, first))
                    if main["base"] == first:
                        self._set_branch(db, main["id"], base=self.chain(prev)[0])
                else:
                    self._set_branch(db, main["id"], base=self.chain(prev)[0], head=prev, cursor=prev)
        return n

    @staticmethod
    def versions_from_dir(folder: str, ext: str) -> list[dict]:
        """Lee una carpeta de versiones (`flow\\versiones\\<id>`, `fashion\\versiones\\<id>`, `<workspace>\\versiones\\
        <id>`): JSON con `version_label` y `version_time` opcionales, que no son del documento."""
        out = []
        if not os.path.isdir(folder):
            return out
        for n in os.listdir(folder):
            if not n.endswith(ext) or n.startswith("borrado-"):
                continue
            p = os.path.join(folder, n)
            try:
                with open(p, encoding="utf-8") as fh:
                    d = json.load(fh)
            except (OSError, ValueError):
                continue
            if not isinstance(d, dict):
                continue
            label = d.pop("version_label", "") or ""
            t = float(d.pop("version_time", os.path.getmtime(p)))
            out.append({"time": t, "state": d, "label": label})
        return out

    # ------------------------------------------------------------------ limpieza y presupuestos (CO-31)
    def _protected_ids(self, fid: str, with_branches: bool = True) -> set:
        p = {r["action"] for r in self._q("select action from milestone where file = ?", (fid,))}
        p |= {r["action"] for r in self._q("select action from mark where file = ?", (fid,))}
        if with_branches:
            for b in self._q("select * from branch where file = ?", (fid,)):
                if b["auto"] and b["state"] == "archived":
                    continue
                p.update(x for x in (b["head"], b["base"], b["cursor"]) if x is not None)
        return p

    def protected(self, fid: str) -> set:
        """Acciones que la limpieza nunca toca."""
        return self._protected_ids(fid)

    @staticmethod
    def _tiers(ts: list[tuple[int, float]], now: float) -> set:
        """De las acciones viejas, las que se quedan como punto: la última de cada hora (primer día), de cada día
        (primer mes) y de cada semana (hasta KEEP_DAYS)."""
        keep: dict[tuple, int] = {}
        for aid, t in ts:
            age = now - t
            if age <= DAY:
                k = ("h", int(t // 3600))
            elif age <= 30 * DAY:
                k = ("d", int(t // DAY))
            elif age <= KEEP_DAYS * DAY:
                k = ("w", int(t // (7 * DAY)))
            else:
                continue
            if k not in keep or t >= dict(ts)[keep[k]]:
                keep[k] = aid
        return set(keep.values())

    def _compact_file(self, fid: str, now: float, detail_days: float) -> int:
        f = self.file(fid)
        days = min(detail_days, RASTER_DAYS) if f["raster"] else detail_days
        cutoff = now - days * DAY
        with self._tx() as db:     # ramas automáticas sin tocar: se archivan y dejan de protegerse (CO-35)
            db.execute("update branch set state = 'archived' where file = ? and auto = 1 and state = 'active' and "
                       "touched < ? and id != (select active from hfile where id = ?)", (fid, cutoff, fid))
        rows = [dict(r) for r in self._q("select id, parent, t, chk, delta, detail from action where file = ? "
                                         "order by id", (fid,))]
        if not rows:
            return 0
        old = [r for r in rows if r["t"] < cutoff and r["detail"]]
        if not old:
            return 0
        prot = self._protected_ids(fid)
        keep = prot | self._tiers([(r["id"], r["t"]) for r in old], now)
        drop = {r["id"] for r in old if r["id"] not in keep}
        if not drop:
            for r in old:
                if r["id"] in keep and not r["chk"]:
                    self.materialize(r["id"])
            return 0
        need = [r["id"] for r in old if r["id"] in keep and not r["chk"]]
        need += [r["id"] for r in rows if r["id"] not in drop and r["detail"] and not r["chk"]
                 and r["parent"] in drop]
        for aid in sorted(set(need)):
            if self.restorable(aid):
                self.materialize(aid)
        ids = sorted(drop)
        with self._tx() as db:
            for i in range(0, len(ids), 500):
                part = ids[i:i + 500]
                db.execute(f"update action set chk = null, delta = null, detail = 0 where id in "
                           f"({','.join('?' * len(part))})", part)
        for aid in ids:
            self._cache.pop(aid, None)
        return len(ids)

    def file_bytes(self, fid: str) -> int:
        shas = self._shas_of(self._all_ids(fid))
        if not shas:
            return 0
        shas = list(shas)
        tot = 0
        for i in range(0, len(shas), 500):
            part = shas[i:i + 500]
            tot += self._one(f"select coalesce(sum(stored), 0) s from blob where sha in "
                             f"({','.join('?' * len(part))})", part)["s"]
        return tot

    def total_bytes(self) -> int:
        return self._one("select coalesce(sum(stored), 0) s from blob")["s"]

    def budget(self, total: int | None = None) -> dict:
        """Presupuesto total: el menor de TOTAL_BUDGET y DISK_SHARE del disco. `autosave` = False si no cabe
        (los guardados siguen); `warn` al WARN_SHARE."""
        if total is None:
            try:
                disk = shutil.disk_usage(self.root).total
            except OSError:
                disk = TOTAL_BUDGET / DISK_SHARE
            total = int(min(TOTAL_BUDGET, disk * DISK_SHARE))
        used = self.total_bytes()
        return {"used": used, "limit": total, "share": used / total if total else 1.0,
                "warn": used >= WARN_SHARE * total, "autosave": used < total}

    def cleanup(self, now: float | None = None, file_budget: int = FILE_BUDGET,
                detail_days: float = DETAIL_DAYS) -> dict:
        """Limpieza escalonada de todos los archivos (en segundo plano al abrir y cada hora). Nunca toca lo
        protegido. Si un archivo pasa de `file_budget`, adelanta la limpieza de su detalle viejo."""
        now = self.clock() if now is None else now
        dropped = 0
        for f in self.files():
            dropped += self._compact_file(f["id"], now, detail_days)
            days = detail_days
            while self.file_bytes(f["id"]) > file_budget and days > 0:
                days = days / 2 if days > 1 else 0
                dropped += self._compact_file(f["id"], now, days)
                self._sweep()
        freed = self._sweep()
        return {"dropped": dropped, "freed": freed, **self.budget()}

    def _sweep(self) -> int:
        """Borra los trozos que ya no usa ninguna acción."""
        used = set()
        for r in self._q("select chk, delta, thumb from action"):
            used.update(x for x in (r["chk"], r["delta"], r["thumb"]) if x)
        freed = 0
        for r in self._q("select sha, stored from blob"):
            if r["sha"] in used:
                continue
            try:
                os.remove(self._obj(r["sha"]))
            except OSError:
                pass
            with self._lock:
                self._db.execute("delete from blob where sha = ?", (r["sha"],))
            freed += r["stored"]
        return freed
