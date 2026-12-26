"""File Reference Registry: una identidad lógica por archivo, independiente de su ruta y de su proveedor (sin Qt).

    %APPDATA%\\PhootFlow\\almacenamiento\\registro.db      (SQLite, decisión D-11)

- `file_ref`: el archivo lógico. Id = UUID que no cambia al mover, renombrar ni subir a la nube.
- `file_version`: cada contenido distinto que ha tenido. Id = SHA-256 del contenido, así que una versión es
  inmutable por definición: un cambio crea otra versión, nunca pisa la anterior. Papel (`ROLES`): original, de
  trabajo, editada, aprobada o final. Una versión bloqueada (`lock`, p. ej. aprobada) no se puede olvidar.
- `file_location`: dónde está cada versión (proveedor, cuenta, ruta o id remoto) y su estado (`STATES`). Hoy solo
  el proveedor «local»; los de la nube llegan en la etapa S2/S3 con la misma tabla.
- `legacy_id`: los ids antiguos de FLOW (`flow_assets.asset_id`, SHA-1 de la ruta) apuntan al mismo archivo, así
  que los documentos de antes siguen resolviendo (decisión D-02). Se calcula aquí con la misma fórmula para no
  importar flow_assets (que arrastra graphics_engine); una prueba comprueba que coinciden.

Reglas: el registro nunca toca los archivos (solo los lee para calcular el hash); un archivo que desaparece se
marca «missing» y, si su mismo contenido aparece en otra ruta, se reconoce como movido (`register`,
`find_moved`). Dos copias presentes a la vez del mismo contenido son dos archivos lógicos (`duplicates` lo dice).
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time
import uuid

SCHEMA = 1
ROLES = ("original", "working", "edited", "approved", "final")
STATES = ("local_only", "synced", "pending_up", "pending_down", "conflict", "cloud_only", "missing")
CATEGORIES = ("photos.original", "photos.raw", "photos.edited", "projects", "designs", "vectors", "resources",
              "presets", "documents", "videos", "exports", "deliveries", "production", "backups")
LOCAL = ("local", "local")          # (proveedor, cuenta) del disco de este equipo
CHUNK = 1 << 20

_DDL = """
create table if not exists meta (k text primary key, v text not null);
create table if not exists file_ref (
    id text primary key, kind text not null default '', category text not null default '',
    name text not null default '', created real not null, current_version text);
create table if not exists file_version (
    file_id text not null references file_ref(id) on delete cascade, id text not null, size integer not null,
    created real not null, role text not null, parent text, label text not null default '',
    locked integer not null default 0, primary key (file_id, id));
create table if not exists file_location (
    file_id text not null references file_ref(id) on delete cascade, version_id text,
    provider text not null, account text not null, path text not null, remote_id text not null default '',
    size integer not null default -1, mtime real not null default 0, state text not null,
    synced_at real, primary key (provider, account, path));
create index if not exists loc_file on file_location (file_id);
create index if not exists ver_hash on file_version (id);
create table if not exists legacy_id (legacy text primary key, file_id text not null references file_ref(id)
    on delete cascade);
"""


class RegistryError(RuntimeError):
    pass


# ------------------------------------------------------------------ utilidades sin estado
def norm_path(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def true_case(path: str) -> str:
    """`path` con las mayúsculas que tiene en el disco, y nada más: una carpeta que se llega por su nombre corto
    (RUNNER~1), una unión o una unidad `subst` sigue escrita como la dio quien llama (`os.path.realpath` las
    desenrolla y la ruta deja de ser la misma que guarda el registro). Solo se corrige lo que es igual salvo
    mayúsculas, pieza a pieza."""
    a = os.path.abspath(path)
    try:
        r = os.path.realpath(a)
    except (OSError, ValueError):
        return a
    if os.path.normcase(r) == os.path.normcase(a):
        return r
    pa, pr = a.split(os.sep), r.split(os.sep)
    if len(pa) != len(pr):
        return a
    ps = _short(r).split(os.sep)                 # un nombre corto, como lo escribe Windows (NOMBRE~1)
    if len(ps) != len(pr):
        ps = pr
    return os.sep.join(y if os.path.normcase(x) == os.path.normcase(y) else
                       z if os.path.normcase(x) == os.path.normcase(z) else x for x, y, z in zip(pa, pr, ps))


def _short(path: str) -> str:
    if os.name != "nt":
        return path
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(1024)
        n = ctypes.windll.kernel32.GetShortPathNameW(path, buf, len(buf))
        return buf.value if 0 < n < len(buf) else path
    except (OSError, AttributeError, ValueError):
        return path


def legacy_asset_id(path: str) -> str:
    """El id de `flow_assets.asset_id` (misma fórmula)."""
    return "a" + hashlib.sha1(norm_path(path).encode("utf-8")).hexdigest()[:12]


def content_hash(path: str, progress=None) -> str:
    """SHA-256 del contenido (la identidad de una versión)."""
    h = hashlib.sha256()
    done, total = 0, os.path.getsize(path)
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(CHUNK), b""):
            h.update(b)
            done += len(b)
            if progress:
                progress(done, total)
    return h.hexdigest()


def _stat(path: str) -> tuple[int, float]:
    st = os.stat(path)
    return int(st.st_size), round(st.st_mtime, 3)


def default_path(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "almacenamiento", "registro.db")


# ------------------------------------------------------------------ registro
class Registry:
    """Un registro por equipo. Seguro entre hilos (una conexión y un candado)."""

    def __init__(self, db_path: str):
        self.path = db_path
        if db_path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self._lock = threading.RLock()
        from storage import door                    # la puerta común (D-449): apagada, el sqlite3 de siempre
        self._db = door.connect(db_path, check_same_thread=False, isolation_level=None)
        self._db.row_factory = door.Row(self._db)
        self._db.execute("pragma foreign_keys = on")
        if db_path != ":memory:":
            self._db.execute("pragma journal_mode = wal")
            self._db.execute("pragma synchronous = normal")   # WAL: sin riesgo de corrupción, ≈20× más rápido
        self._db.executescript(_DDL)
        row = self._db.execute("select v from meta where k = 'schema'").fetchone()
        if row is None:
            self._db.execute("insert into meta values ('schema', ?)", (str(SCHEMA),))
        elif int(row["v"]) > SCHEMA:
            raise RegistryError("El registro de archivos es de una versión más nueva de PhootFlow")

    @classmethod
    def for_cfg(cls, cfg_dir: str) -> "Registry":
        return cls(default_path(cfg_dir))

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # ---- transacciones
    def _tx(self):
        reg = self

        class _T:
            def __enter__(self):
                reg._lock.acquire()
                reg._db.execute("begin immediate")
                return reg._db

            def __exit__(self, et, ev, tb):
                try:
                    reg._db.execute("rollback" if et else "commit")
                finally:
                    reg._lock.release()
        return _T()

    def _q(self, sql: str, args=()) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute(sql, args).fetchall()

    # ---- lectura
    def get(self, file_id: str) -> dict | None:
        r = self._q("select * from file_ref where id = ?", (file_id,))
        return dict(r[0]) if r else None

    def resolve(self, any_id: str) -> dict | None:
        """Un id de archivo o un id antiguo de FLOW → el archivo lógico."""
        f = self.get(any_id)
        if f:
            return f
        r = self._q("select file_id from legacy_id where legacy = ?", (any_id,))
        return self.get(r[0]["file_id"]) if r else None

    def by_path(self, path: str, provider: tuple[str, str] = LOCAL) -> dict | None:
        r = self._q("select file_id from file_location where provider = ? and account = ? and path = ?",
                    (*provider, norm_path(path) if provider == LOCAL else path))
        return self.get(r[0]["file_id"]) if r else None

    def versions(self, file_id: str) -> list[dict]:
        return [dict(r) for r in self._q("select * from file_version where file_id = ? order by created, rowid",
                                         (file_id,))]

    def version(self, file_id: str, version_id: str) -> dict | None:
        r = self._q("select * from file_version where file_id = ? and id = ?", (file_id, version_id))
        return dict(r[0]) if r else None

    def locations(self, file_id: str) -> list[dict]:
        return [dict(r) for r in self._q("select * from file_location where file_id = ?", (file_id,))]

    def legacy_ids(self, file_id: str) -> list[str]:
        return [r["legacy"] for r in self._q("select legacy from legacy_id where file_id = ?", (file_id,))]

    def files_with_hash(self, version_id: str) -> list[str]:
        return [r["file_id"] for r in self._q("select distinct file_id from file_version where id = ?",
                                              (version_id,))]

    def count(self) -> int:
        return self._q("select count(*) n from file_ref")[0]["n"]

    def locate(self, file_id: str, version_id: str | None = None) -> str | None:
        """Ruta local que existe ahora mismo de la versión pedida (la actual si no se dice), o None."""
        f = self.get(file_id)
        if not f:
            return None
        want = version_id or f["current_version"]
        for loc in self.locations(file_id):
            if loc["provider"] != LOCAL[0] or (want and loc["version_id"] != want):
                continue
            if os.path.isfile(loc["path"]):
                return loc["path"]
        return None

    # ---- alta y cambios
    def register(self, path: str, kind: str = "", category: str = "", role: str = "original", name: str = "",
                 file_hash: str | None = None) -> dict:
        """Da de alta (o reconoce) un archivo local. Idempotente:

        - misma ruta y mismo tamaño/fecha → el mismo archivo, sin leerlo;
        - misma ruta y contenido distinto → versión nueva («working» salvo que se diga otro papel), la anterior queda;
        - ruta nueva con el contenido de un archivo cuyas ubicaciones ya no existen → movido: mismo archivo;
        - si no → archivo nuevo con un UUID.
        """
        p = norm_path(path)
        if not os.path.isfile(p):
            raise RegistryError(f"No existe el archivo: {path}")
        if role not in ROLES:
            raise RegistryError(f"Papel desconocido: {role}")
        size, mtime = _stat(p)
        known = self.by_path(p)
        if known:
            loc = self._q("select * from file_location where provider = ? and account = ? and path = ?",
                          (*LOCAL, p))[0]
            gone = loc["state"] in ("missing", "cloud_only")      # cloud_only = liberado (S4) y vuelve
            if loc["size"] == size and abs(loc["mtime"] - mtime) < 0.01 and not gone:
                return known
            h = file_hash or content_hash(p)
            with self._tx() as db:
                if not db.execute("select 1 from file_version where file_id = ? and id = ?",
                                  (known["id"], h)).fetchone():
                    self._add_version(db, known["id"], h, size, "working" if role == "original" else role,
                                      known["current_version"], "")
                db.execute("update file_ref set current_version = ? where id = ?", (h, known["id"]))
                db.execute("update file_location set version_id = ?, size = ?, mtime = ?, state = ? "
                           "where provider = ? and account = ? and path = ?",
                           (h, size, mtime, "local_only", *LOCAL, p))
            return self.get(known["id"])
        h = file_hash or content_hash(p)
        moved = self._moved_candidate(h)
        with self._tx() as db:
            if moved:
                fid = moved
                db.execute("delete from file_location where file_id = ? and provider = ? and state = 'missing'",
                           (fid, LOCAL[0]))
            else:
                fid = str(uuid.uuid4())
                db.execute("insert into file_ref (id, kind, category, name, created, current_version) "
                           "values (?, ?, ?, ?, ?, ?)",
                           (fid, kind, category, name or os.path.basename(path), time.time(), h))
                self._add_version(db, fid, h, size, role, None, "")
            db.execute("insert into file_location (file_id, version_id, provider, account, path, size, mtime, "
                       "state) values (?, ?, ?, ?, ?, ?, ?, 'local_only')", (fid, h, *LOCAL, p, size, mtime))
            db.execute("insert or ignore into legacy_id values (?, ?)", (legacy_asset_id(p), fid))
        return self.get(fid)

    def _moved_candidate(self, h: str) -> str | None:
        """Archivo con ese contenido cuyas ubicaciones locales ya no existen (el primero, si hay varios)."""
        for fid in self.files_with_hash(h):
            locs = [loc for loc in self.locations(fid) if loc["provider"] == LOCAL[0]]
            if locs and not any(os.path.isfile(loc["path"]) for loc in locs):
                self._mark_missing(fid)
                return fid
        return None

    @staticmethod
    def _add_version(db, fid: str, h: str, size: int, role: str, parent: str | None, label: str) -> None:
        db.execute("insert into file_version (file_id, id, size, created, role, parent, label) "
                   "values (?, ?, ?, ?, ?, ?, ?)", (fid, h, size, time.time(), role, parent, label))

    def add_version(self, file_id: str, path: str, role: str = "edited", label: str = "",
                    parent: str | None = None) -> dict:
        """Otra versión del mismo archivo lógico que vive en otra ruta (p. ej. la editada de «Entrega/Color»).
        Pasa a ser la actual. Si ese contenido ya era una versión suya, solo añade la ubicación."""
        if role not in ROLES:
            raise RegistryError(f"Papel desconocido: {role}")
        f = self.get(file_id)
        if not f:
            raise RegistryError(f"Archivo desconocido: {file_id}")
        p = norm_path(path)
        other = self.by_path(p)
        if other and other["id"] != file_id:
            raise RegistryError("Esa ruta ya es otro archivo del registro")
        size, mtime = _stat(p)
        h = content_hash(p)
        with self._tx() as db:
            if not db.execute("select 1 from file_version where file_id = ? and id = ?", (file_id, h)).fetchone():
                self._add_version(db, file_id, h, size, role, parent or f["current_version"], label)
            db.execute("insert or replace into file_location (file_id, version_id, provider, account, path, size, "
                       "mtime, state) values (?, ?, ?, ?, ?, ?, ?, 'local_only')",
                       (file_id, h, *LOCAL, p, size, mtime))
            db.execute("update file_ref set current_version = ? where id = ?", (h, file_id))
        return self.version(file_id, h)

    def set_role(self, file_id: str, version_id: str, role: str, label: str | None = None) -> None:
        if role not in ROLES:
            raise RegistryError(f"Papel desconocido: {role}")
        with self._tx() as db:
            v = db.execute("select locked from file_version where file_id = ? and id = ?",
                           (file_id, version_id)).fetchone()
            if not v:
                raise RegistryError("Versión desconocida")
            if v["locked"]:
                raise RegistryError("La versión está bloqueada")
            db.execute("update file_version set role = ?, label = coalesce(?, label) where file_id = ? and id = ?",
                       (role, label, file_id, version_id))

    def lock(self, file_id: str, version_id: str, locked: bool = True) -> None:
        """Bloquea una versión (aprobada, entregada): no cambia de papel ni se puede olvidar."""
        with self._tx() as db:
            n = db.execute("update file_version set locked = ? where file_id = ? and id = ?",
                           (int(locked), file_id, version_id)).rowcount
            if not n:
                raise RegistryError("Versión desconocida")

    def set_meta(self, file_id: str, kind: str | None = None, category: str | None = None,
                 name: str | None = None) -> None:
        if category and category not in CATEGORIES:
            raise RegistryError(f"Categoría desconocida: {category}")
        with self._tx() as db:
            db.execute("update file_ref set kind = coalesce(?, kind), category = coalesce(?, category), "
                       "name = coalesce(?, name) where id = ?", (kind, category, name, file_id))

    def forget(self, file_id: str) -> None:
        """Quita el archivo del registro (nunca lo borra del disco). No se puede con versiones bloqueadas."""
        with self._tx() as db:
            if db.execute("select 1 from file_version where file_id = ? and locked = 1", (file_id,)).fetchone():
                raise RegistryError("Tiene versiones bloqueadas")
            db.execute("delete from file_ref where id = ?", (file_id,))

    # ---- ubicaciones en la nube (etapa S4: las escribe `storage.sync`)
    def set_location(self, file_id: str, version_id: str | None, provider: str, account: str, path: str,
                     remote_id: str = "", size: int = -1, mtime: float = 0.0, state: str = "synced",
                     synced_at: float | None = None) -> None:
        """Apunta (o pone al día) dónde está una copia. En la nube `path` es la ruta dentro de la cuenta."""
        if state not in STATES:
            raise RegistryError(f"Estado desconocido: {state}")
        if provider == LOCAL[0]:
            path = norm_path(path)
        with self._tx() as db:
            if not db.execute("select 1 from file_ref where id = ?", (file_id,)).fetchone():
                raise RegistryError(f"Archivo desconocido: {file_id}")
            db.execute("insert or replace into file_location (file_id, version_id, provider, account, path, "
                       "remote_id, size, mtime, state, synced_at) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (file_id, version_id, provider, account, path, remote_id, size, mtime, state, synced_at))

    def set_location_state(self, provider: str, account: str, path: str, state: str) -> None:
        if state not in STATES:
            raise RegistryError(f"Estado desconocido: {state}")
        if provider == LOCAL[0]:
            path = norm_path(path)
        with self._tx() as db:
            db.execute("update file_location set state = ? where provider = ? and account = ? and path = ?",
                       (state, provider, account, path))

    def remove_location(self, provider: str, account: str, path: str) -> None:
        """Olvida una ubicación (nunca toca el archivo)."""
        if provider == LOCAL[0]:
            path = norm_path(path)
        with self._tx() as db:
            db.execute("delete from file_location where provider = ? and account = ? and path = ?",
                       (provider, account, path))

    def bulk(self, paths=(), ids=()) -> tuple[dict, dict]:
        """Para consultas de muchos archivos en pocas lecturas: ({ruta local normalizada: file_id},
        {file_id: {"file": dict, "locs": [dict]}}). Solo lee el registro, no el disco."""
        by_path, fids = {}, set(ids or ())
        norm = [norm_path(p) for p in paths or ()]
        for i in range(0, len(norm), 500):
            part = norm[i:i + 500]
            q = ",".join("?" * len(part))
            for r in self._q(f"select path, file_id from file_location where provider = ? and account = ? "
                             f"and path in ({q})", (*LOCAL, *part)):
                by_path[r["path"]] = r["file_id"]
                fids.add(r["file_id"])
        out = {}
        fl = sorted(fids)
        for i in range(0, len(fl), 500):
            part = fl[i:i + 500]
            q = ",".join("?" * len(part))
            for r in self._q(f"select * from file_ref where id in ({q})", part):
                out[r["id"]] = {"file": dict(r), "locs": []}
            for r in self._q(f"select * from file_location where file_id in ({q})", part):
                if r["file_id"] in out:
                    out[r["file_id"]]["locs"].append(dict(r))
        return by_path, out

    def under(self, folder: str) -> list[str]:
        """Archivos con alguna ubicación local dentro de `folder` (o de sus subcarpetas)."""
        base = norm_path(folder).rstrip("\\/") + os.sep
        like = base.replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%"
        return [r["file_id"] for r in self._q("select distinct file_id from file_location where provider = ? and "
                                              "account = ? and path like ? escape '!'", (*LOCAL, like))]

    # ---- comprobaciones
    def _mark_missing(self, file_id: str) -> None:
        with self._tx() as db:
            for loc in db.execute("select path from file_location where file_id = ? and provider = ?",
                                  (file_id, LOCAL[0])).fetchall():
                if not os.path.isfile(loc["path"]):
                    db.execute("update file_location set state = 'missing' where provider = ? and account = ? "
                               "and path = ?", (*LOCAL, loc["path"]))

    def status(self, file_id: str) -> str:
        """«ok», «modified» (la ubicación actual cambió en disco: falta `register`) o «missing»."""
        f = self.get(file_id)
        if not f:
            return "missing"
        locs = [loc for loc in self.locations(file_id) if loc["provider"] == LOCAL[0]
                and loc["version_id"] == f["current_version"]]
        for loc in locs:
            if os.path.isfile(loc["path"]):
                size, mtime = _stat(loc["path"])
                return "ok" if size == loc["size"] and abs(mtime - loc["mtime"]) < 0.01 else "modified"
        self._mark_missing(file_id)
        return "missing"

    def find_moved(self, file_id: str, roots: list[str], progress=None) -> str | None:
        """Busca en `roots` el contenido de la versión actual (primero por tamaño, luego por hash) y, si lo
        encuentra, lo registra en su nueva ruta. Devuelve la ruta o None."""
        f = self.get(file_id)
        v = f and f["current_version"] and self.version(file_id, f["current_version"])
        if not v:
            return None
        for root in roots:
            for d, dirs, files in os.walk(root):
                dirs[:] = [x for x in dirs if not x.startswith(".")]
                for n in files:
                    p = os.path.join(d, n)
                    try:
                        if os.path.getsize(p) != v["size"]:
                            continue
                        if progress:
                            progress(p)
                        if content_hash(p) == v["id"]:
                            self._mark_missing(file_id)
                            return self.register(p, file_hash=v["id"]) and norm_path(p)
                    except OSError:
                        continue
        return None

    def duplicates(self) -> list[list[str]]:
        """Grupos de archivos lógicos distintos cuya versión actual tiene el mismo contenido."""
        rows = self._q("select current_version h, group_concat(id) ids from file_ref where current_version "
                       "is not null group by current_version having count(*) > 1")
        return [sorted(r["ids"].split(",")) for r in rows]

    # ---- migración desde FLOW
    def import_flow_library(self, library_json: str, progress=None) -> dict[str, str]:
        """Da de alta los recursos de `flow\\biblioteca.json` (sin modificarlo) y guarda su id antiguo como alias.
        Devuelve {asset_id: file_id}. Los que faltan en disco se saltan (y se cuentan en la clave «»)."""
        try:
            with open(library_json, encoding="utf-8") as fh:
                assets = (json.load(fh) or {}).get("assets", {})
        except (OSError, ValueError):
            return {}
        out, missing = {}, 0
        items = list(assets.items())
        for n, (aid, rec) in enumerate(items):
            if progress:
                progress(n, len(items), rec.get("name", ""))
            path = rec.get("path") or ""
            if not path or not os.path.isfile(path):
                missing += 1
                continue
            f = self.register(path, kind=rec.get("kind", ""), name=rec.get("name", ""))
            with self._tx() as db:
                db.execute("insert or ignore into legacy_id values (?, ?)", (aid, f["id"]))
            out[aid] = f["id"]
        if missing:
            out[""] = str(missing)
        return out
