"""Cola de sincronización del modo híbrido: subir, bajar y liberar espacio en segundo plano (sin Qt; etapa S4).

    %APPDATA%\\PhootFlow\\almacenamiento\\cola.db      (SQLite, junto al registro)

Reglas (plan S4, docs/hoja_de_ruta/plan_almacenamiento_S4.md §4, §10 y §11):
- **Nunca pisa nada.** Si en la nube hay otro contenido con el mismo nombre:
  * si es una copia que subió PhootFlow (su MD5 está apuntado en `remote`), esa copia se aparta a
    «Versiones anteriores/<nombre> <fecha><ext>» en la misma carpeta y la nueva ocupa el nombre;
  * si no (la cambió otra persona o otro programa), lo nuestro se sube al lado como
    «<nombre> (conflicto, <equipo>, <fecha>)<ext>», la tarea queda en «conflict» y el registro lo apunta.
  Al bajar, si en el equipo ya hay otro contenido en esa ruta, se baja al lado («<nombre> (de la nube)<ext>»).
- **No toca los originales**: subir solo lee. Lo único que quita algo del equipo es «Liberar espacio» (`free_local`),
  y solo si la nube tiene el MISMO contenido comprobado por MD5 en ese momento y el archivo no cambió desde que se
  pidió; va a la Papelera (`trash`), nunca se borra.
- **Reanudable**: las tareas viven en la base; al abrir, lo que estaba «running» vuelve a la cola. Un fallo de red
  reintenta (`MAX_ATTEMPTS`), un fallo que no se arregla solo queda «failed» con su motivo.
- **Prioridades** (`priority_for`): lo que pide la pantalla > entregas y lo editado > documentos > copias (ZIP) >
  originales. Lo que está en «Descartadas» no se sube nunca (`blocked_reason`).
- **Tope de banda** (`limit_bps`): se cumple con las llamadas de progreso de cada subida o bajada y, si un
  proveedor no avisa, al terminar cada archivo.

La cola no decide qué subir: se lo pide `storage.status.request` (Library, Ajustes) o un módulo al terminar una
etapa. Las pruebas usan un Drive falso: nada sale a la red.
"""
from __future__ import annotations

import hashlib
import json
import os
import posixpath
import socket
import sqlite3
import threading
import time
import uuid

from storage import registry as RG
from storage.providers import base as PB
from textos import claro

FILE = os.path.join("almacenamiento", "cola.db")
KINDS = ("upload", "download", "free_local")
TASK_STATES = ("queued", "running", "done", "failed", "cancelled", "conflict", "blocked", "resolved")
OPEN = ("queued", "running")
MAX_ATTEMPTS = 3
VERSIONS_DIR = "Versiones anteriores"
SCREEN = 0                                        # lo que pide la pantalla ahora
PRIORITY = {"deliveries": 1, "photos.edited": 1, "exports": 1, "production": 1,
            "projects": 2, "designs": 2, "vectors": 2, "documents": 2, "presets": 2, "resources": 2, "videos": 2,
            "backups": 3, "photos.original": 4, "photos.raw": 4}
DEFAULT_PRIORITY = 3
SKIP_DIRS = ("descartadas",)
RAW_EXT = (".arw", ".nef", ".cr2", ".cr3", ".raf", ".orf", ".rw2", ".dng", ".pef", ".srw", ".x3f", ".3fr", ".iiq")
IMG_EXT = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".heic", ".hif", ".avif", ".bmp")

_DDL = """
create table if not exists job (id text primary key, kind text not null, account text not null default '',
    created real not null, state text not null default 'active');
create table if not exists task (id integer primary key autoincrement, job_id text not null, kind text not null,
    file_id text not null, version_id text, local_path text not null, account text not null,
    remote_path text not null, priority integer not null, state text not null, size integer not null default -1,
    done integer not null default 0, attempts integer not null default 0, error text not null default '',
    result text not null default '', updated real not null);
create index if not exists task_open on task (state, priority, id);
create index if not exists task_file on task (file_id);
create index if not exists task_path on task (local_path);
create table if not exists remote (account text not null, remote_path text not null, remote_id text not null
    default '', md5 text not null, version_id text, synced_at real not null, primary key (account, remote_path));
create table if not exists change (seq integer primary key autoincrement, file_id text not null, at real not null);
"""


class Cancelled(Exception):
    pass


# ---- ceder el paso: un análisis o una exportación en marcha manda sobre la cola
_HOLDS: dict[str, int] = {}
_HOLDS_LOCK = threading.Lock()
YIELD_SECONDS = 0.5


def hold(name: str) -> None:
    """Algo pesado empieza (p. ej. «events.export»): la cola no coge tareas nuevas y lo que está subiendo se para
    entre trozo y trozo hasta `release`. Se puede anidar."""
    with _HOLDS_LOCK:
        _HOLDS[name] = _HOLDS.get(name, 0) + 1


def release(name: str) -> None:
    with _HOLDS_LOCK:
        n = _HOLDS.get(name, 0) - 1
        if n > 0:
            _HOLDS[name] = n
        else:
            _HOLDS.pop(name, None)


def held() -> bool:
    with _HOLDS_LOCK:
        return bool(_HOLDS)


class busy:
    """`with storage.sync.busy("events.analyze"): …` = `hold` + `release`, también si falla."""

    def __init__(self, name: str):
        self.name = name

    def __enter__(self):
        hold(self.name)
        return self

    def __exit__(self, *exc):
        release(self.name)
        return False


def md5_of(path: str) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def guess_category(path: str) -> str:
    """Categoría de `storage.registry.CATEGORIES` por la ruta, para lo que el registro no sabe."""
    p = path.replace("\\", "/").lower()
    parts = p.split("/")
    ext = os.path.splitext(p)[1]
    if "entrega" in parts or "otros tamaños" in parts or "formatos" in parts:
        return "deliveries"
    if ext == ".zip" and "originales" in os.path.basename(p):
        return "backups"
    if ext in RAW_EXT:
        return "photos.raw"
    if ext in IMG_EXT:
        return "photos.original"
    if ext in (".pfflow", ".pffashion", ".pftattoo", ".pfdtf", ".pfbrand", ".pfproduct"):
        return "projects"
    if ext in (".pfvector", ".svg"):
        return "vectors"
    if ext in (".pdf", ".docx", ".txt", ".md", ".csv", ".xlsx"):
        return "documents"
    if ext in (".mp4", ".mov"):
        return "videos"
    return ""


ORIGINALS = ("photos.raw", "photos.original", "backups")


def is_original(path: str) -> bool:
    """¿Es un original (RAW, foto de partida o ZIP de originales)? Lo de «Editadas» y las entregas, no."""
    parts = [x.lower() for x in path.replace("\\", "/").split("/")]
    if "editadas" in parts[:-1]:
        return False
    return guess_category(path) in ORIGINALS


def role_for(category: str) -> str:
    """Papel con que se da de alta en el registro un archivo que aún no estaba."""
    if category in ("deliveries", "exports", "photos.edited", "production"):
        return "final"
    if category in ("photos.raw", "photos.original", "backups"):
        return "original"
    return "working"


def priority_for(category: str) -> int:
    return PRIORITY.get(category or "", DEFAULT_PRIORITY)


# Lo único de las carpetas ocultas que puede salir: la edición de cada foto en Studio y Edits (copia de seguridad,
# D-428/D-429). Todo lo demás de `.phootflow` (análisis, caras, personas.json, revisión, directo…) no sale nunca.
SIDECARS = {("studio",): (".json",), ("studio", "copias"): (".json",), ("studio", "instantaneas"): (".json",),
            ("edits",): (".json",), ("edits", "capas"): (".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"),
            ("edits", "lienzos"): (".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".json")}


def is_sidecar(path: str) -> bool:
    """¿Es la edición de una foto de Studio o de Edits (`<carpeta>/.phootflow/studio|edits/…`)?"""
    parts = [x.lower() for x in path.replace("\\", "/").split("/")]
    for i, x in enumerate(parts[:-1]):
        if x == ".phootflow":
            sub = tuple(parts[i + 1:-1])
            ok = SIDECARS.get(sub)
            return bool(ok) and parts[-1].endswith(ok) and not any(y.startswith(".") for y in parts[:i])
    return False


def blocked_reason(path: str) -> str | None:
    """Por qué no se sube nunca este archivo (o None)."""
    from storage import private as PV
    if PV.is_face_data(path):
        return PV.FACES_WHY
    if PV.is_body_data(path):
        return PV.BODY_WHY
    parts = [x.lower() for x in path.replace("\\", "/").split("/")]
    if any(x in SKIP_DIRS for x in parts[:-1]):
        return "Está en «Descartadas»: los descartes no se suben"
    if parts[-1].endswith((".part", ".tmp")):
        return "Es un archivo interno o a medias"
    if is_sidecar(path):
        return None
    if any(x.startswith(".") for x in parts[:-1]):
        return "Es un archivo interno o a medias"
    return None


def _stamp(t: float) -> str:
    return time.strftime("%Y-%m-%d %H%M%S", time.localtime(t))


def aside_name(remote_path: str, tag: str) -> str:
    d, n = posixpath.split(remote_path)
    stem, ext = posixpath.splitext(n)
    return posixpath.join(d, f"{stem} ({tag}){ext}") if d else f"{stem} ({tag}){ext}"


def _true_case_dst(local: str, remote_path: str) -> str:
    """El registro guarda las rutas en minúsculas: al traer un archivo, sus carpetas que ya existen conservan las
    suyas y el nombre (y las carpetas que faltan) se toman de la nube, que guardó las de verdad."""
    rparts = remote_path.split("/")
    lparts = os.path.normpath(local).split(os.sep)
    n = 0
    while n < min(len(rparts), len(lparts) - 1) and os.path.normcase(rparts[-1 - n]) == lparts[-1 - n]:
        n += 1
    if not n:
        return local
    head = os.sep.join(lparts[:-n])
    out = head
    for i, part in enumerate(rparts[-n:]):
        cand = os.path.join(out, part)
        if i < n - 1 and os.path.isdir(cand):
            out = RG.true_case(cand)
        else:
            out = cand
    return out


class Throttle:
    """Tope de banda medio en bytes por segundo (None = sin tope)."""

    def __init__(self, bps: int | None = None, sleep=time.sleep, clock=time.monotonic):
        self.bps, self._sleep, self._clock = bps, sleep, clock
        self._t0, self._sent = None, 0

    def start(self) -> None:
        self._t0, self._sent = self._clock(), 0

    def add(self, n: int) -> None:
        if not self.bps or n <= 0:
            return
        if self._t0 is None:
            self.start()
        self._sent += n
        ahead = self._sent / self.bps - (self._clock() - self._t0)
        if ahead > 0:
            self._sleep(ahead)


class SyncQueue:
    """Una cola por equipo. `providers(account_id)` da el proveedor de una cuenta (por defecto el de
    almacenamiento.json). `trash(paths)` manda a la Papelera (por defecto la de Windows)."""

    def __init__(self, cfg_dir: str, registry: RG.Registry | None = None, providers=None, trash=None,
                 limit_bps: int | None = None, machine: str | None = None, sleep=time.sleep, clock=time.time):
        self.cfg_dir = cfg_dir
        self.reg = registry or RG.Registry.for_cfg(cfg_dir)
        self._providers = providers
        self._prov_cache: dict[str, PB.StorageProvider] = {}
        self._trash = trash
        self.limit_bps = limit_bps
        self.machine = machine or socket.gethostname() or "este equipo"
        self._sleep, self._clock = sleep, clock
        self._lock = threading.RLock()
        path = os.path.join(cfg_dir, FILE)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.execute("pragma journal_mode = wal")
        self._db.execute("pragma synchronous = normal")
        self._db.executescript(_DDL)
        self._db.execute("update task set state = 'queued' where state = 'running'")   # reanudar
        self._cancel: set[str] = set()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def close(self) -> None:
        self.stop()
        with self._lock:
            self._db.close()

    # ---- base
    def _q(self, sql: str, args=()) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute(sql, args).fetchall()

    def _x(self, sql: str, args=()) -> int:
        with self._lock:
            return self._db.execute(sql, args).rowcount

    def _changed(self, file_id: str) -> None:
        self._x("insert into change (file_id, at) values (?, ?)", (file_id, self._clock()))

    def provider(self, account: str) -> PB.StorageProvider:
        if account not in self._prov_cache:
            if self._providers:
                self._prov_cache[account] = self._providers(account)
            else:
                from storage import config as SC
                self._prov_cache[account] = SC.provider_for(SC.load(self.cfg_dir), account)
        return self._prov_cache[account]

    def _kind_of(self, account: str) -> str:
        try:
            return self.provider(account).kind
        except PB.ProviderError:
            return "cloud"

    # ---- pedir
    def enqueue(self, kind: str, items: list[dict], account: str) -> str:
        """`items` = [{file_id, version_id, local_path, remote_path, priority?}]. Devuelve el id del trabajo.
        Lo que ya está en cola para ese archivo y esa clase no se repite (se sube su prioridad si hace falta).
        Para subir, `file_id` puede ser None: el archivo se da de alta en el registro al subirlo, en el hilo de la
        cola (así pedir es inmediato aunque sean miles)."""
        if kind not in KINDS:
            raise ValueError(f"Clase de trabajo desconocida: {kind}")
        jid = "j" + uuid.uuid4().hex[:12]
        now = self._clock()
        with self._lock:
            self._db.execute("begin immediate")
            try:
                self._db.execute("insert into job (id, kind, account, created) values (?, ?, ?, ?)",
                                 (jid, kind, account, now))
                open_ = {}
                for r in self._db.execute("select id, file_id, local_path from task where kind = ? and account = ? "
                                          "and state in ('queued', 'running')", (kind, account)):
                    if r["file_id"]:
                        open_[("f", r["file_id"])] = r["id"]
                    open_[("p", r["local_path"])] = r["id"]
                bump, new, changed = [], [], []
                for it in items:
                    pri = it.get("priority", DEFAULT_PRIORITY)
                    fid, lp = it.get("file_id") or "", RG.norm_path(it["local_path"])
                    old = open_.get(("f", fid)) if fid else None
                    old = old or open_.get(("p", lp))
                    if old:
                        bump.append((pri, jid, old))
                        continue
                    size = it.get("size", -1)
                    if size is None or size < 0:
                        size = os.path.getsize(lp) if os.path.isfile(lp) else -1
                    new.append((jid, kind, fid, it.get("version_id"), lp, account, PB.clean_path(it["remote_path"]),
                                pri, size, now))
                    open_[("p", lp)] = -1
                    if fid:
                        changed.append((fid, now))
                self._db.executemany("update task set priority = min(priority, ?), job_id = ? where id = ?", bump)
                self._db.executemany(
                    "insert into task (job_id, kind, file_id, version_id, local_path, account, remote_path, "
                    "priority, state, size, updated) values (?, ?, ?, ?, ?, ?, ?, ?, 'queued', ?, ?)", new)
                self._db.executemany("insert into change (file_id, at) values (?, ?)", changed)
                self._db.execute("commit")
            except BaseException:
                self._db.execute("rollback")
                raise
        self._wake.set()
        return jid

    def cancel(self, job_id: str) -> int:
        """Lo pendiente de ese trabajo no se hace; lo que está en marcha se corta en el siguiente trozo (una subida
        cortada no deja nada en la nube: Drive solo crea el archivo al recibir el último trozo)."""
        self._cancel.add(job_id)
        rows = self._q("select file_id from task where job_id = ? and state = 'queued'", (job_id,))
        n = self._x("update task set state = 'cancelled', updated = ? where job_id = ? and state = 'queued'",
                    (self._clock(), job_id))
        for r in rows:
            self._changed(r["file_id"])
        self._x("update job set state = 'cancelled' where id = ?", (job_id,))
        return n

    # ---- consultar
    def job(self, job_id: str) -> dict:
        rows = self._q("select * from task where job_id = ?", (job_id,))
        j = self._q("select * from job where id = ?", (job_id,))
        counts = {s: 0 for s in TASK_STATES}
        for r in rows:
            counts[r["state"]] += 1
        total = sum(max(r["size"], 0) for r in rows)
        done = sum(max(r["size"], 0) if r["state"] == "done" else r["done"] for r in rows)
        open_ = counts["queued"] + counts["running"]
        state = (j[0]["state"] if j else "missing")
        if state == "active" and not open_:
            state = "done" if not (counts["failed"] or counts["conflict"]) else "done_with_problems"
        return {"id": job_id, "kind": j[0]["kind"] if j else "", "state": state, "counts": counts,
                "files": len(rows), "bytes": total, "bytes_done": done,
                "errors": [{"file_id": r["file_id"], "path": r["local_path"], "state": r["state"],
                            "error": r["error"]} for r in rows if r["state"] in ("failed", "conflict", "blocked")]}

    def pending(self, file_ids=None) -> dict[str, dict]:
        """{file_id: {kind, progress 0..1 | None, state}} de lo que está en cola o en marcha."""
        rows = self._q("select * from task where state in ('queued', 'running') order by priority, id")
        want = set(file_ids) if file_ids is not None else None
        out = {}
        for r in rows:
            if want is not None and r["file_id"] not in want or r["file_id"] in out:
                continue
            prog = (r["done"] / r["size"]) if r["state"] == "running" and r["size"] > 0 else None
            out[r["file_id"]] = {"kind": r["kind"], "state": r["state"], "progress": prog, "job": r["job_id"]}
        return out

    def pending_paths(self, paths) -> dict[str, dict]:
        """Lo mismo que `pending` para archivos que aún no están en el registro, por ruta."""
        want = {RG.norm_path(p) for p in paths}
        out = {}
        if not want:
            return out
        wl = sorted(want)
        rows = []
        for i in range(0, len(wl), 500):
            part = wl[i:i + 500]
            rows += self._q(f"select * from task where local_path in ({','.join('?' * len(part))}) and file_id = '' "
                            f"and state in ('queued', 'running') order by priority, id", part)
        for r in rows:
            if r["local_path"] not in out:
                prog = (r["done"] / r["size"]) if r["state"] == "running" and r["size"] > 0 else None
                out[r["local_path"]] = {"kind": r["kind"], "state": r["state"], "progress": prog, "job": r["job_id"]}
        return out

    def active_jobs(self) -> list[str]:
        """Los trabajos con algo aún por hacer (para «Parar»)."""
        return [r["job_id"] for r in self._q("select distinct job_id from task where state in ('queued', 'running')")]

    def conflicts(self, file_ids=None) -> set[str]:
        rows = self._q("select distinct file_id from task where state = 'conflict'")
        s = {r["file_id"] for r in rows}
        return s if file_ids is None else s & set(file_ids)

    def remote_md5(self, account: str, remote_path: str) -> str | None:
        r = self._q("select md5 from remote where account = ? and remote_path = ?",
                    (account, PB.clean_path(remote_path)))
        return r[0]["md5"] if r else None

    def changes_since(self, seq: int = 0) -> tuple[int, list[str]]:
        rows = self._q("select seq, file_id from change where seq > ? order by seq", (seq,))
        if not rows:
            top = self._q("select max(seq) m from change")[0]["m"] or 0
            return max(seq, top), []
        return rows[-1]["seq"], sorted({r["file_id"] for r in rows})

    def stats(self) -> dict:
        rows = self._q("select kind, state, count(*) n, sum(max(size, 0)) b from task group by kind, state")
        return {f"{r['kind']}.{r['state']}": {"files": r["n"], "bytes": r["b"] or 0} for r in rows}

    # ---- trabajar
    def _next(self) -> sqlite3.Row | None:
        with self._lock:
            r = self._db.execute("select * from task where state = 'queued' order by priority, id limit 1").fetchone()
            if r:
                self._db.execute("update task set state = 'running', done = 0, updated = ? where id = ?",
                                 (self._clock(), r["id"]))
            return r

    def _finish(self, t, state: str, error: str = "", result: dict | None = None) -> None:
        self._x("update task set state = ?, error = ?, result = ?, updated = ? where id = ?",
                (state, error, json.dumps(result or {}, ensure_ascii=False), self._clock(), t["id"]))
        fid = self._q("select file_id from task where id = ?", (t["id"],))[0]["file_id"]
        if fid:
            self._changed(fid)

    def _progress(self, t, throttle: Throttle):
        last = [0]

        def cb(done, total=None):
            while held() and not self._stop.is_set() and t["job_id"] not in self._cancel:
                self._sleep(YIELD_SECONDS)                 # cede el paso sin perder lo ya enviado
            if t["job_id"] in self._cancel or self._stop.is_set():
                raise Cancelled()
            throttle.add(max(0, int(done) - last[0]))
            last[0] = int(done)
            self._x("update task set done = ? where id = ?", (int(done), t["id"]))
        return cb, last

    def run_once(self) -> bool:
        """Hace la siguiente tarea. False si no había ninguna o si hay que ceder el paso (`held`)."""
        if held():
            return False
        from storage import home as H
        if H.left(self.cfg_dir):                            # D-447: nunca lo de una persona con otra activa
            return False
        from storage import people as PE
        if PE.may_upload(self.cfg_dir):                     # D-448: salió de su cuenta u otra persona dentro
            return False
        t = self._next()
        if t is None:
            return False
        if t["job_id"] in self._cancel:
            self._finish(t, "cancelled")
            return True
        try:
            {"upload": self._upload, "download": self._download, "free_local": self._free}[t["kind"]](t)
        except Cancelled:
            self._finish(t, "cancelled", "Cancelado")
        except PB.Conflict as e:
            self._finish(t, "conflict", str(e))
        except (PB.NotFound, PB.PathError, PB.Unsupported, RG.RegistryError) as e:
            self._finish(t, "failed", str(e))
        except Exception as e:                       # red, Drive, disco: se reintenta
            n = t["attempts"] + 1
            state = "queued" if n < MAX_ATTEMPTS else "failed"
            self._x("update task set state = ?, attempts = ?, error = ?, updated = ? where id = ?",
                    (state, n, claro(e), self._clock(), t["id"]))
            if t["file_id"]:
                self._changed(t["file_id"])
            if state == "queued":
                self._sleep(min(30, 2 ** n))
        return True

    def run_all(self, limit: int = 1_000_000) -> int:
        n = 0
        while n < limit and self.run_once():
            n += 1
        return n

    # ---- hilo
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="phootflow-sync", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout)
            self._thread = None

    def _loop(self) -> None:
        from storage import home as H
        while not self._stop.is_set():
            if H.left(self.cfg_dir):                        # D-447: cambió la persona: lo suyo no sube más
                break
            try:
                busy = self.run_once()
            except Exception:
                busy = False
            if not busy:
                self._wake.wait(2.0)
                self._wake.clear()

    # ---- las tres operaciones
    def _record_cloud(self, t, account: str, remote_path: str, entry: PB.Entry, md5: str, version: str | None):
        self.reg.set_location(t["file_id"], version, self._kind_of(account), account, remote_path,
                              entry.remote_id if entry else "", entry.size if entry else -1,
                              entry.mtime if entry else 0.0, "synced", self._clock())
        self._x("insert or replace into remote (account, remote_path, remote_id, md5, version_id, synced_at) "
                "values (?, ?, ?, ?, ?, ?)", (account, remote_path, entry.remote_id if entry else "", md5, version,
                                               self._clock()))

    def _upload(self, t) -> None:
        path = t["local_path"]
        if not os.path.isfile(path):
            raise PB.NotFound("Ya no está en este equipo")
        why = blocked_reason(path)
        if why:
            self._finish(t, "blocked", why)
            return
        known = self.reg.by_path(path)
        cat = (known or {}).get("category") or guess_category(path)
        f = self.reg.register(path, category="" if known else cat, role=role_for(cat))   # versión de ahora
        if not t["file_id"]:
            self._x("update task set file_id = ? where id = ?", (f["id"], t["id"]))
            t = dict(t, file_id=f["id"])
        elif f["id"] != t["file_id"]:
            raise RG.RegistryError("Esa ruta es ahora otro archivo")
        version = f["current_version"]
        prov, acc, rp = self.provider(t["account"]), t["account"], t["remote_path"]
        local_md5 = md5_of(path)
        throttle = Throttle(self.limit_bps, self._sleep)
        throttle.start()
        cb, sent = self._progress(t, throttle)
        old = prov.stat(rp)
        result = {}
        if old is not None and old.is_dir:
            raise PB.Conflict(rp, f"En la nube «{rp}» es una carpeta")
        if old is not None:
            there = prov.md5(rp)
            if there == local_md5:                     # ya estaba igual
                self._record_cloud(t, acc, rp, old, local_md5, version)
                self._finish(t, "done", result={"same": True})
                return
            ours = self.remote_md5(acc, rp)
            if ours and there == ours:                 # una copia nuestra más antigua: se aparta, no se pisa
                rec = self._q("select version_id from remote where account = ? and remote_path = ?", (acc, rp))
                d, n = posixpath.split(rp)
                stem, ext = posixpath.splitext(n)
                aside = PB.join(d, VERSIONS_DIR, f"{stem} {_stamp(old.mtime or self._clock())}{ext}")
                moved = prov.move(rp, aside)
                old_v = rec[0]["version_id"] if rec else None
                self.reg.remove_location(self._kind_of(acc), acc, rp)
                if old_v:
                    self.reg.set_location(t["file_id"], old_v, self._kind_of(acc), acc, aside, moved.remote_id,
                                          moved.size, moved.mtime, "synced", self._clock())
                self._x("delete from remote where account = ? and remote_path = ?", (acc, rp))
                self._x("insert or replace into remote (account, remote_path, remote_id, md5, version_id, "
                        "synced_at) values (?, ?, ?, ?, ?, ?)", (acc, aside, moved.remote_id, ours, old_v,
                                                                  self._clock()))
                result["previous"] = aside
            else:                                      # la cambió otra persona: lo nuestro va al lado
                side = aside_name(rp, f"conflicto, {self.machine}, {_stamp(self._clock())}")
                e = prov.write_from(path, side, overwrite=False, progress=cb)
                throttle.add(max(0, os.path.getsize(path) - sent[0]))
                self._record_cloud(t, acc, side, e, local_md5, version)
                self.reg.set_location(t["file_id"], None, self._kind_of(acc), acc, rp, old.remote_id, old.size,
                                      old.mtime, "conflict", self._clock())
                self._finish(t, "conflict", f"En la nube «{rp}» es distinto: lo de este equipo se ha subido como "
                                            f"«{side}». No se ha pisado nada.",
                             {"side": side, "ours": local_md5, "theirs": there})
                return
        e = prov.write_from(path, rp, overwrite=False, progress=cb)
        throttle.add(max(0, os.path.getsize(path) - sent[0]))
        there = prov.md5(rp)
        if there and there != local_md5:
            raise PB.ProviderError("La copia de la nube no coincide con la de este equipo")
        self._record_cloud(t, acc, rp, e, local_md5, version)
        self._finish(t, "done", result=result)

    def _download(self, t) -> None:
        prov, rp = self.provider(t["account"]), t["remote_path"]
        there = prov.md5(rp)
        if prov.stat(rp) is None:
            raise PB.NotFound(f"Ya no está en la nube: «{rp}»")
        dst = _true_case_dst(t["local_path"], rp)
        ours = None
        if os.path.isfile(dst):
            ours = md5_of(dst)
            if there and ours == there:
                self._local_copy(t["file_id"], dst)
                self._finish(t, "done", result={"same": True})
                return
            stem, ext = os.path.splitext(dst)
            dst, n = f"{stem} (de la nube){ext}", 2
            while os.path.exists(dst):
                dst, n = f"{stem} (de la nube {n}){ext}", n + 1
        throttle = Throttle(self.limit_bps, self._sleep)
        throttle.start()
        cb, got = self._progress(t, throttle)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        prov.read_to(rp, dst, cb)
        if there and md5_of(dst) != there:
            try:
                os.remove(dst)                          # lo recién bajado y roto, nunca otra cosa
            except OSError:
                pass
            raise PB.ProviderError("Lo bajado no coincide con la nube")
        throttle.add(max(0, os.path.getsize(dst) - got[0]))
        self._local_copy(t["file_id"], dst)
        if RG.norm_path(dst) == t["local_path"]:
            self._finish(t, "done")
        else:
            self._finish(t, "conflict", f"En este equipo ya había otro «{os.path.basename(t['local_path'])}» "
                                        f"distinto: el de la nube se ha bajado al lado, como "
                                        f"«{os.path.basename(dst)}». No se ha pisado nada.",
                         {"side": dst, "ours": ours, "theirs": there})

    def _local_copy(self, file_id: str, dst: str) -> None:
        """Apunta `dst` como copia en este equipo del mismo archivo lógico (no crea otro)."""
        h = RG.content_hash(dst)
        size, mtime = os.path.getsize(dst), round(os.path.getmtime(dst), 3)
        if not self.reg.version(file_id, h):
            self.reg.add_version(file_id, dst, role="working", label="de la nube")
        else:
            self.reg.set_location(file_id, h, RG.LOCAL[0], RG.LOCAL[1], dst, size=size, mtime=mtime,
                                  state="local_only")

    def _free(self, t) -> None:
        path, acc, rp = t["local_path"], t["account"], t["remote_path"]
        if not os.path.isfile(path):
            self._finish(t, "done", result={"already": True})
            return
        f = self.reg.get(t["file_id"])
        loc = next((x for x in self.reg.locations(t["file_id"]) if x["provider"] == RG.LOCAL[0]
                    and x["path"] == path), None)
        size, mtime = os.path.getsize(path), round(os.path.getmtime(path), 3)
        if not f or not loc or loc["size"] != size or abs(loc["mtime"] - mtime) >= 0.01 \
                or loc["version_id"] != t["version_id"]:
            self._finish(t, "blocked", "Ha cambiado desde que se pidió: no se libera")
            return
        there = self.provider(acc).md5(rp)
        if not there or there != md5_of(path):
            self._finish(t, "blocked", "La copia de la nube no es igual a la de este equipo: no se libera")
            return
        trash = self._trash
        if trash is None:
            from storage.providers.local import _default_trash as trash
        trash([path])
        if os.path.exists(path):
            raise PB.ProviderError("No se ha podido mandar a la Papelera")
        self.reg.set_location_state(RG.LOCAL[0], RG.LOCAL[1], path, "cloud_only")
        self._finish(t, "done", result={"freed": size})
