"""Dónde está cada archivo y qué se puede hacer con él: el contrato con LIBRARY (sin Qt; etapa S4, §10 del plan).

LIBRARY (y Ajustes) lo llaman desde su hilo; nunca escriben en el registro ni en la cola. Todo devuelve al momento:
las acciones se ponen en la cola (`storage.sync`) y se hacen en segundo plano.

    st = Storage.for_cfg(cfg_dir)            # o las funciones de abajo, con la carpeta de datos de siempre
    st.status(path="…/DSC1.jpg")             # → FileStatus
    st.status_many(paths=[…])                # una consulta; solo lee el registro y hace stat (sin hashear)
    st.in_state(["cloud", "both"], under="…/Boda")
    st.estimate("free_local", refs)          # → Estimate(n, bytes, blocked {ref: motivo})
    jid = st.request("free_local", refs)     # → id del trabajo; st.job(jid), st.cancel(jid)
    seq, refs = st.changes_since(seq)        # para repintar solo lo que cambió

Estados (`STATES`, texto en `LABELS`):
    local     Solo en este equipo
    both      En este equipo y en la nube (la misma versión, comprobada al subir)
    cloud     Solo en la nube (no ocupa aquí; también un marcador «solo en línea» de Drive para escritorio u OneDrive)
    upload    Subiendo o en cola para subir (con `progress`)
    download  Bajando o en cola para bajar
    conflict  Distinto aquí y en la nube: no se ha pisado nada, están las dos
    missing   No está en ningún sitio conocido

Garantías: «Liberar espacio» (`free_local`) solo con la misma versión en la nube, comprobada otra vez por MD5 justo
antes, a la Papelera, nunca un original ni en una carpeta que trabaja «Solo en este equipo»; «Subir» nunca pisa.
"""
from __future__ import annotations

import os
import threading
from dataclasses import dataclass, field

from storage import config as SC
from storage import registry as RG
from storage import sync as SY
from storage.providers import base as PB

STATES = ("local", "both", "cloud", "upload", "download", "conflict", "missing")
LABELS = {"local": "Solo en este equipo", "both": "En este equipo y en la nube", "cloud": "Solo en la nube",
          "upload": "Subiendo", "download": "Bajando", "conflict": "Conflicto: distinto aquí y en la nube",
          "missing": "No encontrado"}
ACTIONS = ("upload", "bring_local", "free_local")
ACTION_LABELS = {"upload": "Subir a la nube", "bring_local": "Traer a este equipo", "free_local": "Liberar espacio"}
FREE_MODES = ("hybrid", "cloud_cache")
CLOUD_STATES = ("synced", "conflict")
_PLACEHOLDER = 0x1000 | 0x40000 | 0x400000      # sin conexión / recuperar al abrir / al leer (Windows)


@dataclass
class Place:
    account: str
    provider: str
    label: str
    remote_path: str
    remote_id: str = ""
    size: int = -1
    synced_at: float | None = None
    same: bool = False            # la misma versión que la de este equipo
    state: str = "synced"


@dataclass
class FileStatus:
    state: str
    label: str
    file_ref: str | None
    local_path: str | None
    size: int = -1
    cloud: list[Place] = field(default_factory=list)
    progress: float | None = None
    mode: str = "local"
    mode_label: str = ""
    actions: dict = field(default_factory=dict)     # acción → None si se puede, o el motivo si no
    role: str = ""
    category: str = ""

    def can(self, action: str) -> bool:
        return action in self.actions and self.actions[action] is None


@dataclass
class Estimate:
    n: int
    bytes: int
    blocked: dict              # ref o ruta → motivo


role_for = SY.role_for


def _rel_true_case(path: str, folder: str, resolve: bool = True) -> str:
    """Ruta de `path` relativa a `folder` con «/» y con las mayúsculas que tiene en el disco (el registro guarda
    las rutas en minúsculas). Fuera de `folder`, solo el nombre."""
    try:
        rel = os.path.relpath(path, folder)
    except ValueError:                                   # otra unidad
        rel = ".."
    n = 1 if rel.startswith("..") else len(rel.replace("\\", "/").split("/"))
    true = RG.true_case(path) if resolve and os.path.exists(path) else path
    parts = os.path.normpath(true).replace("\\", "/").split("/")
    return "/".join(parts[-n:])


def _placeholder(st: os.stat_result) -> bool:
    return bool(getattr(st, "st_file_attributes", 0) & _PLACEHOLDER)


class Storage:
    _shared: dict[str, "Storage"] = {}
    _shared_lock = threading.Lock()

    def __init__(self, cfg_dir: str, registry: RG.Registry | None = None, queue: SY.SyncQueue | None = None,
                 config: dict | None = None):
        self.cfg_dir = cfg_dir
        self.reg = registry or (queue.reg if queue else RG.Registry.for_cfg(cfg_dir))
        self.queue = queue or SY.SyncQueue(cfg_dir, self.reg)
        self._config = config

    @classmethod
    def for_cfg(cls, cfg_dir: str) -> "Storage":
        with cls._shared_lock:
            key = os.path.normcase(os.path.abspath(cfg_dir))
            if key not in cls._shared:
                cls._shared[key] = cls(cfg_dir)
            return cls._shared[key]

    def config(self) -> dict:
        """La configuración de almacenamiento de ahora (una copia, con su memoria de reglas para esta consulta)."""
        cfg = dict(self._config if self._config is not None else SC.load(self.cfg_dir))
        cfg["_memo"] = {}
        return cfg

    def _account_label(self, cfg: dict, aid: str) -> str:
        a = SC.account(cfg, aid) or {}
        return a.get("label") or aid

    # ---- consultas
    def ref_for_path(self, path: str) -> str | None:
        f = self.reg.by_path(path)
        return f["id"] if f else None

    def path_for_ref(self, ref: str) -> str | None:
        f = self.reg.resolve(ref)
        if not f:
            return None
        return self.reg.locate(f["id"]) or next(
            (loc["path"] for loc in self.reg.locations(f["id"]) if loc["provider"] == RG.LOCAL[0]
             and os.path.isfile(loc["path"])), None)

    def status(self, path: str | None = None, file_ref: str | None = None, project: str = "") -> FileStatus:
        key = file_ref or path
        res = self.status_many(paths=[path] if path and not file_ref else None,
                               refs=[file_ref] if file_ref else None, project=project)
        return res.get(key) or self._missing(path, file_ref)

    def status_many(self, paths=None, refs=None, project: str = "") -> dict[str, FileStatus]:
        """{ruta o ref (lo que se pidió): FileStatus}. Un solo paso por el registro y la cola; del disco, solo stat."""
        paths, refs = list(paths or ()), list(refs or ())
        resolved = {}
        for r in refs:
            f = self.reg.resolve(r)
            resolved[r] = f["id"] if f else None
        by_path, data = self.reg.bulk(paths, [v for v in resolved.values() if v])
        fids = list(data)
        pend = self.queue.pending(fids)
        conf = self.queue.conflicts(fids)
        loose = self.queue.pending_paths([p for p in paths if RG.norm_path(p) not in by_path])
        cfg = self.config()
        out = {}
        for p in paths:
            fid = by_path.get(RG.norm_path(p))
            out[p] = self._one(cfg, data.get(fid), pend.get(fid), fid in conf, project) if fid \
                else self._unregistered(cfg, p, project, loose.get(RG.norm_path(p)))
        for r, fid in resolved.items():
            out[r] = self._one(cfg, data.get(fid), pend.get(fid), fid in conf, project) if fid \
                else self._missing(None, r)
        return self._mirror(cfg, paths, out)

    def _mirror(self, cfg: dict, paths: list, out: dict) -> dict:
        """En modo Nube lo de las carpetas del espejo lo cuenta el espejo (D-437), no la cola."""
        try:
            from storage import mirror_status as MS
            if paths and MS.on(cfg):
                ids = {p: MS.path_of(self.cfg_dir, cfg, p) for p in paths if MS.is_mirror_id(p)}
                got = MS.states(self.cfg_dir, cfg, [ids.get(p) or p for p in paths])
                for p in paths:
                    if (ids.get(p) or p) in got:
                        out[p] = got[ids.get(p) or p]
        except Exception:  # noqa: BLE001 - nunca impide ver el estado de siempre
            pass
        return out

    def _mode(self, cfg: dict, category: str, project: str) -> tuple[str, dict]:
        memo = cfg.get("_memo")                      # lo pone `config()`: vale para una sola consulta
        key = (category, project)
        if memo is None or key not in memo:
            r = SC.resolve(cfg, category or "*", project=project)
            if memo is None:
                return r["mode"], r
            memo[key] = r
        r = memo[key]
        return r["mode"], r

    def _missing(self, path, ref) -> FileStatus:
        return FileStatus("missing", LABELS["missing"], ref, path,
                          actions={a: "No se encuentra el archivo" for a in ACTIONS})

    def _unregistered(self, cfg: dict, path: str, project: str, pend: dict | None = None) -> FileStatus:
        try:
            st = os.stat(path)
        except OSError:
            return self._missing(path, None)
        cat = SY.guess_category(path)
        mode, r = self._mode(cfg, cat, project)
        fs = FileStatus("cloud" if _placeholder(st) else "local", "", None, os.path.abspath(path), int(st.st_size),
                        mode=mode, mode_label=SC.MODES.get(mode, mode), category=cat)
        if pend:
            fs.state, fs.progress = pend["kind"], pend["progress"]
        fs.label = LABELS[fs.state]
        busy = "Ya hay un trabajo en marcha con este archivo" if pend else None
        fs.actions = {"upload": busy or self._upload_reason(path, r, have_local=True, same=False),
                      "bring_local": None if fs.state == "cloud" else "Ya está en este equipo",
                      "free_local": "Aún no hay copia en la nube"}
        return fs

    def _upload_reason(self, path, r: dict, have_local: bool, same: bool) -> str | None:
        if not have_local:
            return "No está en este equipo"
        if same:
            return "La nube ya tiene esta versión"
        why = SY.blocked_reason(path or "")
        if why:
            return why
        if not r.get("account"):
            return "No hay ninguna cuenta en la nube para estos archivos (Ajustes › Almacenamiento)"
        return None

    def _one(self, cfg: dict, d: dict | None, pend: dict | None, conflict: bool, project: str) -> FileStatus:
        if not d:
            return self._missing(None, None)
        f, locs = d["file"], d["locs"]
        cur = f["current_version"]
        ver = self.reg.version(f["id"], cur) if cur else None
        cat = f["category"] or SY.guess_category(next((x["path"] for x in locs if x["provider"] == RG.LOCAL[0]), ""))
        mode, r = self._mode(cfg, cat, project)
        local_path, local_ver, size, have_local, placeholder = None, None, -1, False, False
        for loc in locs:
            if loc["provider"] != RG.LOCAL[0] or loc["state"] in ("missing", "cloud_only"):
                continue
            try:
                st = os.stat(loc["path"])
            except OSError:
                continue
            if _placeholder(st):
                placeholder, local_path = True, loc["path"]
                continue
            same_stat = st.st_size == loc["size"] and abs(round(st.st_mtime, 3) - loc["mtime"]) < 0.01
            better = local_path is None or loc["version_id"] == cur
            if better:
                local_path, size, have_local = loc["path"], int(st.st_size), True
                local_ver = loc["version_id"] if same_stat else None      # None = cambió y aún no se ha mirado
        if not have_local and local_path is None:
            local_path = next((x["path"] for x in locs if x["provider"] == RG.LOCAL[0]), None)
        places = []
        for loc in locs:
            if loc["provider"] == RG.LOCAL[0] or loc["state"] not in CLOUD_STATES:
                continue
            places.append(Place(loc["account"], loc["provider"], self._account_label(cfg, loc["account"]),
                                loc["path"], loc["remote_id"], loc["size"], loc["synced_at"],
                                same=bool(local_ver and loc["version_id"] == local_ver and loc["state"] == "synced"),
                                state=loc["state"]))
        in_cloud = [p for p in places if p.state == "synced"]
        same = any(p.same for p in places)
        if conflict or any(p.state == "conflict" for p in places):
            state = "conflict"
        elif pend:
            state = "upload" if pend["kind"] == "upload" else ("download" if pend["kind"] == "download"
                                                               else ("both" if have_local else "cloud"))
        elif have_local and same:
            state = "both"
        elif have_local:
            state = "local"
        elif in_cloud or placeholder:
            state = "cloud"
        else:
            state = "missing"
        fs = FileStatus(state, LABELS[state], f["id"], local_path, size if size >= 0 else (ver or {}).get("size", -1),
                        places, pend.get("progress") if pend else None, mode, SC.MODES.get(mode, mode),
                        role=(ver or {}).get("role", ""), category=cat)
        busy = "Ya hay un trabajo en marcha con este archivo" if pend else None
        fs.actions["upload"] = busy or self._upload_reason(local_path, r, have_local, same)
        if have_local:
            fs.actions["bring_local"] = "Ya está en este equipo"
        elif not in_cloud:
            fs.actions["bring_local"] = ("Está en una carpeta sincronizada: se trae al abrirlo" if placeholder
                                         else "No hay copia en la nube")
        else:
            fs.actions["bring_local"] = busy
        fs.actions["free_local"] = busy or self._free_reason(fs, have_local, same, mode)
        return fs

    def _free_reason(self, fs: FileStatus, have_local: bool, same: bool, mode: str) -> str | None:
        if not have_local:
            return "No ocupa espacio en este equipo"
        if fs.state == "conflict":
            return "Hay un conflicto: decide antes qué versión vale"
        if not same:
            return "La nube no tiene esta versión: primero hay que subirla"
        if fs.role == "original":
            return "Es un original: PhootFlow no lo quita de este equipo (Events lo archiva en el ZIP de originales)"
        if mode not in FREE_MODES:
            return f"Esta carpeta trabaja «{SC.MODES.get(mode, mode)}»: no se libera espacio"
        return None

    def in_state(self, states, under: str | None = None) -> list[str]:
        """Ids de archivo en esos estados (para el filtro de LIBRARY), dentro de `under` si se da."""
        want = set(states)
        fids = self.reg.under(under) if under else [r["id"] for r in self.reg._q("select id from file_ref")]
        res = self.status_many(refs=fids)
        return [fid for fid in fids if res[fid].state in want]

    # ---- acciones
    def _targets(self, action: str, items) -> tuple[list[tuple[str, FileStatus]], dict]:
        items = list(items or ())
        refs = [x for x in items if self.reg.resolve(x)]
        paths = [x for x in items if x not in refs]
        res = self.status_many(paths=paths, refs=refs)
        ok, blocked = [], {}
        for k in items:
            fs = res[k]
            why = fs.actions.get(action, "Acción desconocida")
            if action not in ACTIONS:
                why = f"Acción desconocida: {action}"
            (blocked.__setitem__(k, why) if why else ok.append((k, fs)))
        return ok, blocked

    def estimate(self, action: str, items) -> Estimate:
        """Cuántos archivos y bytes haría `action` y cuáles no, con su motivo (para «¿Seguro? Se liberarán 12 GB»)."""
        ok, blocked = self._targets(action, items)
        total = 0
        for _k, fs in ok:
            if action == "bring_local":
                total += max(0, max((p.size for p in fs.cloud if p.state == "synced"), default=0))
            else:
                total += max(0, fs.size)
        return Estimate(len(ok), total, blocked)

    def request(self, action: str, items, account: str | None = None, base: str | None = None,
                project: str = "", screen: bool = False) -> str | None:
        """Pone `action` en la cola para los archivos que se puede (los demás se saltan: `estimate` dice por qué).
        `items` = rutas locales o ids. Para subir: `base` = la carpeta del proyecto (la ruta en la nube va relativa
        a ella; por defecto, la carpeta del archivo) y `project` = su nombre (por defecto, el de `base`).
        `screen=True` = lo pide la pantalla ahora: va delante. Devuelve el id del trabajo o None si no hay nada."""
        if action not in ACTIONS:
            raise ValueError(f"Acción desconocida: {action}")
        ok, _blocked = self._targets(action, items)
        mine = [(k, fs) for k, fs in ok if fs.file_ref and fs.file_ref.startswith("mirror:")]
        if mine:                                        # modo Nube: lo hace el espejo, no la cola
            from storage import mirror_status as MS
            cfg = self.config()
            paths = [fs.local_path for _k, fs in mine]
            jid = (MS.free(self.cfg_dir, cfg, paths) if action == "free_local"
                   else MS.bring(self.cfg_dir, cfg, paths) if action == "bring_local" else None)
            rest = [x for x in ok if x not in mine]
            other = self._enqueue(action, rest, account, base, project, screen)
            return jid or other
        return self._enqueue(action, ok, account, base, project, screen)

    def _enqueue(self, action, ok, account, base, project, screen) -> str | None:
        if not ok:
            return None
        cfg = self.config()
        rules: dict[str, dict] = {}
        by_account: dict[str, list[dict]] = {}
        for k, fs in ok:
            if action == "upload":
                f = self.reg.get(fs.file_ref) if fs.file_ref else None
                cat = (f or {}).get("category") or fs.category
                folder = base or os.path.dirname(fs.local_path)
                proj = project or os.path.basename(os.path.normpath(folder))
                if cat not in rules:
                    rules[cat] = SC.resolve(cfg, cat or "*", project=project)
                r = rules[cat]
                acc = account or r["account"]
                given = fs.file_ref != k                   # nos han dado la ruta: trae sus mayúsculas
                rel = _rel_true_case(os.path.abspath(k) if given else fs.local_path, folder, resolve=not given)
                head, _s, last = proj.rpartition("/")         # «Privado/sports» (D-436): la carpeta privada delante
                where = SC.expand(r["structure"] or "{project}", {"project": last, "category": cat})
                remote = PB.join(r["root"] or "PhootFlow", *([head] if head else []), where, rel)
                by_account.setdefault((acc, "upload"), []).append(
                    {"file_id": f["id"] if f else None, "version_id": f["current_version"] if f else None,
                     "local_path": fs.local_path, "size": fs.size,
                     "remote_path": remote, "priority": SY.SCREEN if screen else SY.priority_for(cat)})
                continue
            place = next((p for p in fs.cloud if (p.same if action == "free_local" else p.state == "synced")
                          and (account is None or p.account == account)), None)
            if place is None:
                continue
            local = fs.local_path or self._bring_target(fs)
            ver = self.reg.by_path(local)["current_version"] if action == "free_local" else None
            kind = "download" if action == "bring_local" else action
            by_account.setdefault((place.account, kind), []).append(
                {"file_id": fs.file_ref, "version_id": ver, "local_path": local, "remote_path": place.remote_path,
                 "priority": SY.SCREEN if screen else SY.priority_for(fs.category)})
        if not by_account:
            return None
        jid = None
        for (acc, kind), its in by_account.items():
            jid = self.queue.enqueue(kind, its, acc) if jid is None else self._join(jid, kind, its, acc)
        return jid

    def sync_folder(self, folder: str, project: str = "", screen: bool = False) -> str | None:
        """Sube lo de `folder` que aún no está en la nube, si esa carpeta trabaja en modo híbrido o de caché (si no,
        no hace nada). El modo tiene que haberlo elegido el usuario (una regla de Ajustes o del proyecto): el de por
        defecto, «share», nunca sube nada aquí. Para que un módulo lo llame al acabar una etapa (analizar, exportar,
        archivar). Solo hace stat: el alta en el registro y el hash van en la cola. Las carpetas ocultas (análisis,
        caras, revisión) y «Descartadas» no se suben."""
        project = project or os.path.basename(os.path.normpath(folder))
        cfg = self.config()
        found = []
        from storage import originals as ORIG
        orig_ok = ORIG.enabled(cfg)                       # los originales, solo si la persona los encendió
        for d, dirs, files in os.walk(folder):
            dirs[:] = [x for x in dirs if not x.startswith(".") and x.lower() not in SY.SKIP_DIRS]
            found += [os.path.join(d, n) for n in files if not SY.blocked_reason(os.path.join(d, n))
                      and (orig_ok or not SY.is_original(os.path.join(d, n)))]
        res = self.status_many(paths=found, project=project)
        rules: dict[str, dict] = {}
        want = []
        for p, fs in res.items():
            if fs.category not in rules:
                rules[fs.category] = SC.resolve(cfg, fs.category or "*", project=project)
            r = rules[fs.category]
            # solo si el usuario eligió ese modo (una regla lo dice): conectar una cuenta no sube nada por sí solo
            if r["mode"] in FREE_MODES and r["why"].get("mode") and r["account"] and fs.can("upload"):
                want.append((p, fs))
        return self._enqueue("upload", want, None, folder, project, screen)

    def _join(self, jid: str, action: str, items: list[dict], account: str) -> str:
        """Varias cuentas en un mismo trabajo: las tareas de la segunda cuenta pasan al primer trabajo."""
        other = self.queue.enqueue(action, items, account)
        self.queue._x("update task set job_id = ? where job_id = ?", (jid, other))
        self.queue._x("delete from job where id = ?", (other,))
        return jid

    def _bring_target(self, fs: FileStatus) -> str:
        """Dónde se trae un archivo que solo está en la nube: donde estuvo, o la caché de trabajo."""
        if fs.local_path:
            return fs.local_path
        p = fs.cloud[0]
        base = os.path.join(os.environ.get("LOCALAPPDATA") or self.cfg_dir, "PhootFlow", "cache", p.account)
        return os.path.join(base, *p.remote_path.split("/"))

    def job(self, job_id: str) -> dict:
        if isinstance(job_id, str) and job_id.startswith("mirror:"):
            from storage import mirror_status as MS
            return MS.job(job_id) or {"id": job_id, "state": "missing", "counts": {}, "files": 0, "bytes": 0,
                                      "bytes_done": 0, "errors": []}
        return self.queue.job(job_id)

    def cancel(self, job_id: str) -> int:
        return self.queue.cancel(job_id)

    def changes_since(self, seq: int = 0) -> tuple[int, list[str]]:
        return self.queue.changes_since(seq)


# ------------------------------------------------------------------ funciones con la carpeta de datos de siempre
def default_cfg_dir() -> str:
    from storage import home
    return home.data()


def _st(cfg_dir: str | None) -> Storage:
    return Storage.for_cfg(cfg_dir or default_cfg_dir())


def status(path=None, file_ref=None, cfg_dir=None, project="") -> FileStatus:
    return _st(cfg_dir).status(path, file_ref, project)


def status_many(paths=None, refs=None, cfg_dir=None, project="") -> dict[str, FileStatus]:
    return _st(cfg_dir).status_many(paths, refs, project)


def in_state(states, under=None, cfg_dir=None) -> list[str]:
    return _st(cfg_dir).in_state(states, under)


def ref_for_path(path, cfg_dir=None) -> str | None:
    return _st(cfg_dir).ref_for_path(path)


def path_for_ref(ref, cfg_dir=None) -> str | None:
    return _st(cfg_dir).path_for_ref(ref)


def estimate(action, items, cfg_dir=None) -> Estimate:
    return _st(cfg_dir).estimate(action, items)


def request(action, items, cfg_dir=None, **kw) -> str | None:
    return _st(cfg_dir).request(action, items, **kw)


def job(job_id, cfg_dir=None) -> dict:
    return _st(cfg_dir).job(job_id)


def cancel(job_id, cfg_dir=None) -> int:
    return _st(cfg_dir).cancel(job_id)


def changes_since(seq=0, cfg_dir=None) -> tuple[int, list[str]]:
    return _st(cfg_dir).changes_since(seq)
