"""El mismo trabajo en dos equipos con la misma nube (D-437, modo Nube «cloud_cache»; sin Qt).

`Mirror(cfg_dir, provider, machine).sync()` compara, archivo a archivo, lo de este equipo, lo de la nube y lo último en
que estuvieron de acuerdo (`espejo.db`, en `cfg_dir/almacenamiento`), y hace lo único que no pierde nada:

    solo cambió aquí           → sube (la copia anterior de la nube va a «Versiones anteriores»)
    solo cambió en la nube     → baja (lo de aquí va a `almacenamiento/anteriores/<fecha>/…`)
    cambió en los dos          → conflicto: se quedan los dos, aquí y en la nube, y no se toca hasta que se elija
    se quitó aquí / allí       → en el otro lado se aparta (a «Papelera de PhootFlow» en la nube, a `anteriores` aquí)

Nunca borra ni pisa. Las bases de datos (catálogo de LIBRARY, historial) no se copian abiertas: sube una copia
coherente hecha con la copia de seguridad de SQLite, y la que baja espera al lado (`.desde-la-nube`) a que PhootFlow
se abra (`apply_pending`). Se corta la red, se llena la cuenta o se retira el permiso: para, lo dice (`Result.stopped`)
y lo hecho hasta ahí vale; lo demás sigue la próxima vez.

Qué viaja (`areas`): los proyectos de todos los módulos y espacios con el mismo sitio en la nube que la copia de
seguridad de `storage.hooks` (así no se sube dos veces), sus versiones y papelera, marcas, plantillas, estilos, presets,
LUT, pinceles, recursos colocados, Academy, perfiles de trabajo, el historial, el catálogo de LIBRARY, los ajustes que no
son del equipo (`ajustes.json`) y las sesiones de Events registradas (`add_session`) con su `.phootflow` (análisis,
revisión, Studio, Edits con capas) y, si se aceptaron, los originales. Nunca: datos de caras (el análisis sube sin
ellos, `export_bytes`; se vuelven a calcular), licencia, cuenta, permisos de la nube, colas, cachés, modelos.
"""
from __future__ import annotations

import json
import os
import posixpath
import shutil
import sqlite3
import tempfile
import time
from dataclasses import dataclass, field

from storage import home as H
from storage import private as PV
from storage import sync as SY
from storage.providers import base as PB

ROOT = "PhootFlow"
WORK = "Trabajo"                     # lo que no tiene copia de seguridad propia: PhootFlow/Trabajo/<área>
TRASH = "Papelera de PhootFlow"       # lo quitado en un equipo, apartado en la nube (nunca borrado)
DB_EXT = (".db", ".sqlite")
DAMAGED = "damaged"
SKIP_NAMES = {"thumbs.db", "desktop.ini"}
SKIP_DIRS = {"cache", "caché", "versiones anteriores", ".antes_de_volver", "__pycache__"} | set(SY.SKIP_DIRS)
SKIP_SUFFIX = (".part", ".tmp", ".lock", "-wal", "-shm", "-journal", ".desde-la-nube")
SESSION_META = ("analisis.json", "revision.json", "ajustes.json", "exportadas.txt", "entregas.json",
                "originales.json", "contexto.json")
# carpetas de `cfg_dir` que viajan tal cual (PhootFlow/Trabajo/<nombre>)
CFG_EXTRA = ("estilos", "presets_studio", "ajustes_sesion", "luts", "pinceles", "academy", "edits_capas",
             "workspaces", "referencias", "flow", "fashion", "tattoo", "diseños", "vectores")
DBS = (("biblioteca", "catalogo.db"), ("historial", "historial.db"))
OTHER_STORES = ("illustration", "joyeria", "print3d", "sculpt")


# ------------------------------------------------------------------ qué viaja
@dataclass
class Area:
    key: str
    local: str              # carpeta de este equipo
    remote: str             # prefijo en la nube
    kind: str = "tree"      # tree · files (solo el primer nivel) · session · file
    exclude: tuple = ()     # subcarpetas del primer nivel que no (las lleva otra área)
    originals: bool = False

    def allowed(self, rel: str) -> bool:
        parts = rel.split("/")
        low = [x.lower() for x in parts]
        if low[-1] in SKIP_NAMES or low[-1].endswith(SKIP_SUFFIX) or any(x in SKIP_DIRS for x in low[:-1]):
            return False
        if self.kind == "files" and len(parts) > 1:
            return False
        if parts[0] in self.exclude and len(parts) > 1:
            return False
        if PV.is_face_data(rel) or PV.is_body_data(os.path.join(self.local, rel)) or low[-1] in ("personas.json",):
            return False
        if "(de la nube, " in low[-1] or "(conflicto, " in low[-1]:   # las dos de un conflicto: hasta elegir, aparte
            return False
        if self.kind == "folder":                       # una carpeta de fotos enlazada (PRODUCT…)
            if any(x.startswith(".") for x in low[:-1]) or (SY.is_original(rel) and not self.originals):
                return False
        if self.kind == "session":
            if any(x.startswith(".") and x != ".phootflow" for x in low[:-1]):
                return False
            if ".phootflow" in low[:-1]:
                i = low.index(".phootflow")
                return (len(low) == i + 2 and low[-1] in SESSION_META) or SY.is_sidecar("x/" + rel)
            if "descartadas" in low[:-1]:
                return False
            if SY.is_original(rel) and not self.originals:
                return False
        if len(parts) == 1 and parts[0] in H.PROTECTED:
            return False
        return True


def root_of(cfg: dict) -> str:
    """La carpeta de PhootFlow en la nube: «PhootFlow», u otra si se empezó aparte en este equipo (D-438)."""
    from storage import config as SC
    return SC.resolve(cfg, "project").get("root") or ROOT


def _proj_prefix(cfg: dict, module: str, personal: bool = False) -> str:
    """El sitio en la nube que `storage.hooks` da a un módulo («PhootFlow/<módulo>», o en «Privado»)."""
    from storage import config as SC
    r = SC.resolve(cfg, "project", project=module)
    where = SC.expand(r.get("structure") or "{project}", {"project": module, "category": "project"})
    return PB.join(r.get("root") or ROOT, *([PV.PRIVATE] if personal else []), where)


def areas(cfg_dir: str, cfg: dict | None = None) -> list[Area]:
    from storage import config as SC
    from storage import hooks as SHK
    from storage import originals as ORIG
    from storage import setup as SU
    cfg = cfg if cfg is not None else SC.load(cfg_dir)
    top = root_of(cfg)
    out = [Area("graphics", os.path.join(cfg_dir, "diseños"), _proj_prefix(cfg, "graphics"), "files"),
           Area("vector", os.path.join(cfg_dir, "vectores"), _proj_prefix(cfg, "vector"), "files"),
           Area("flow", os.path.join(cfg_dir, "flow", "documentos"), _proj_prefix(cfg, "flow"), "files"),
           Area("fashion", os.path.join(cfg_dir, "fashion", "proyectos"), _proj_prefix(cfg, "fashion"), "files"),
           Area("tattoo", os.path.join(cfg_dir, "tattoo", "proyectos"), _proj_prefix(cfg, "tattoo"))]
    for k in CFG_EXTRA:                                   # el resto de esas carpetas (recursos, versiones…)
        ex = {"flow": ("documentos",), "fashion": ("proyectos", "cache", "dtf"), "tattoo": ("proyectos",)}.get(k, ())
        kind = "tree"
        if k in ("diseños", "vectores"):
            kind = "subdirs"
        out.append(Area(f"work:{k}", os.path.join(cfg_dir, k), PB.join(top, WORK, k), kind, ex))
    personal_ok = SU.personal_cloud(cfg)
    for root in H.SPACES + OTHER_STORES:
        personal = root in SHK.PERSONAL
        if personal and not personal_ok:
            continue
        out.append(Area(root, H.work_dir(cfg_dir, f"{root}/proyectos"), _proj_prefix(cfg, root, personal)))
        priv = [PV.PRIVATE] if personal else []
        for sub in ("versiones", "papelera"):
            out.append(Area(f"{root}:{sub}", H.work_dir(cfg_dir, f"{root}/{sub}"), PB.join(top, *priv, WORK, root, sub)))
        out.append(Area(f"work:{root}", os.path.join(cfg_dir, root), PB.join(top, *priv, WORK, root, "otros"), "tree",
                        ("proyectos", "versiones", "papelera", "caras")))
    for d, n in DBS:
        out.append(Area(f"db:{d}", os.path.join(cfg_dir, d, n), PB.join(top, WORK, d, n), "file"))
    out.append(Area("historial:obj", os.path.join(cfg_dir, "historial", "obj"), PB.join(top, WORK, "historial", "obj")))
    out.append(Area("usuario", os.path.join(cfg_dir, "usuario", "imagen.png"), PB.join(top, WORK, "usuario", "imagen.png"), "file"))      # su foto o logo (D-537)
    out.append(Area("ajustes", os.path.join(cfg_dir, "ajustes.json"), PB.join(top, WORK, "ajustes.json"), "file"))
    orig = ORIG.enabled(cfg)
    for name, path in sessions(cfg).items():
        out.append(Area(f"session:{name}", path, PB.join(top, name), "session", originals=orig))
    for name, path in folders(cfg).items():
        out.append(Area(f"folder:{name}", path, PB.join(top, FOLDERS, name), "folder", originals=orig))
    return out


FOLDERS = "Carpetas"                  # carpetas de fotos enlazadas desde un proyecto: PhootFlow/Carpetas/<nombre>


def folders(cfg: dict) -> dict:
    return {k: H.resolve(v) for k, v in ((cfg.get("mirror") or {}).get("folders") or {}).items()}


def add_folder(cfg: dict, folder: str, name: str = "") -> str:
    have = folders(cfg)
    for k, v in have.items():
        if os.path.normcase(v) == os.path.normcase(os.path.abspath(folder)):
            return k
    base = name or os.path.basename(os.path.normpath(folder)) or "Carpeta"
    name, n = base, 2
    while name in have:
        name, n = f"{base} ({n})", n + 1
    cfg.setdefault("mirror", {}).setdefault("folders", {})[name] = H.rel(folder)
    return name


def linked(cfg_dir: str) -> list[str]:
    """Las carpetas de fotos que enlazan los proyectos (solo leyendo): `folder` y `session` de los proyectos de los
    espacios y de PRODUCT, y las sesiones de la biblioteca de Flow. Las que existen aquí."""
    found = set()

    def walk(o, depth=0):
        if depth > 12:
            return
        if isinstance(o, dict):
            for k, v in o.items():
                if k in ("folder", "session") and isinstance(v, str) and os.path.isabs(v) and os.path.isdir(v):
                    found.add(os.path.normpath(v))
                else:
                    walk(v, depth + 1)
        elif isinstance(o, list):
            for v in o:
                walk(v, depth + 1)
    files = []
    for root in H.SPACES + OTHER_STORES + ("tattoo",):
        d = H.work_dir(cfg_dir, f"{root}/proyectos")
        if os.path.isdir(d):
            files += [os.path.join(d, x, n) for x in os.listdir(d) if os.path.isdir(os.path.join(d, x))
                      for n in os.listdir(os.path.join(d, x)) if n.startswith("proyecto.")]
    files.append(os.path.join(cfg_dir, "flow", "biblioteca.json"))
    for f in files:
        try:
            with open(f, encoding="utf-8") as fh:
                walk(json.load(fh))
        except (OSError, ValueError):
            continue
    work = os.path.normcase(os.path.abspath(cfg_dir))
    return sorted(x for x in found if not os.path.normcase(x).startswith(work + os.sep))


def sessions(cfg: dict) -> dict:
    """{nombre: carpeta de este equipo} de las sesiones de Events que viajan."""
    return {k: H.resolve(v) for k, v in ((cfg.get("mirror") or {}).get("sessions") or {}).items()}


def add_session(cfg: dict, folder: str, name: str = "") -> str:
    have = sessions(cfg)
    for k, v in have.items():
        if os.path.normcase(v) == os.path.normcase(os.path.abspath(folder)):
            return k
    base = name or os.path.basename(os.path.normpath(folder))
    name, n = base, 2
    while name in have:                                   # dos sesiones con el mismo nombre de carpeta
        name, n = f"{base} ({n})", n + 1
    cfg.setdefault("mirror", {}).setdefault("sessions", {})[name] = H.rel(folder)
    return name


# ------------------------------------------------------------------ lo que sube del análisis (sin caras)
def _strip_people(obj):
    if isinstance(obj, dict):
        return {k: _strip_people(v) for k, v in obj.items() if k != "people"}
    if isinstance(obj, list):
        return [_strip_people(v) for v in obj]
    return obj


def export_bytes(path: str) -> bytes | None:
    """Lo que sube de `path` si no es el archivo tal cual (el análisis, sin los vectores de las caras); si no, None."""
    if os.path.basename(path).lower() != "analisis.json":
        return None
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    return json.dumps(_strip_people(d), ensure_ascii=False, sort_keys=True).encode("utf-8")


def _md5_bytes(b: bytes) -> str:
    import hashlib
    return hashlib.md5(b).hexdigest()


# ------------------------------------------------------------------ resultado
@dataclass
class Result:
    up: list = field(default_factory=list)
    down: list = field(default_factory=list)
    conflicts: list = field(default_factory=list)      # (área, ruta relativa, copia al lado)
    aside: list = field(default_factory=list)          # quitados en un lado y apartados en el otro
    damaged: list = field(default_factory=list)        # bases de datos que no se pueden leer: se dejan como están
    same: int = 0
    stopped: str = ""                                  # «full» · «offline» · «revoked» · «» (terminó)
    message: str = ""

    @property
    def ok(self) -> bool:
        return not self.stopped


MESSAGES = {
    "full": "Tu nube está llena: no se ha subido lo que faltaba. No se ha perdido nada; libera sitio en la nube o "
            "amplíala y seguirá sola.",
    "offline": "Sin conexión con tu nube: lo hecho hasta ahora está bien y lo demás seguirá cuando vuelva.",
    "revoked": "Tu nube ya no da permiso a PhootFlow. No se ha perdido nada: vuelve a conectarla en Ajustes › "
               "Almacenamiento.",
}


class Stop(Exception):
    def __init__(self, why: str):
        super().__init__(why)
        self.why = why


def _classify(e: Exception) -> str:
    code = getattr(e, "code", None)
    text = str(e).lower()
    if code in (401,) or "no está conectado" in text or "autoriz" in text or "permiso" in text:
        return "revoked"
    if code in (403,) and ("quota" in text or "storage" in text or "lleno" in text):
        return "full"
    return "offline"


# ------------------------------------------------------------------ el espejo
class Mirror:
    def __init__(self, cfg_dir: str, provider: PB.StorageProvider, machine: str = "", account: str = "nube",
                 cfg: dict | None = None, clock=time.time):
        import platform
        self.cfg_dir, self.prov, self.account = cfg_dir, provider, account
        self.machine = machine or platform.node() or "este equipo"
        self.cfg = cfg
        self.clock = clock
        d = os.path.join(cfg_dir, "almacenamiento")
        os.makedirs(d, exist_ok=True)
        self.db = sqlite3.connect(os.path.join(d, "espejo.db"), check_same_thread=False)
        self.db.execute("create table if not exists base (account text, remote text, md5 text, lsize int, "
                        "lmtime real, lmd5 text, primary key (account, remote))")
        self.db.execute("create table if not exists conflict (account text, remote text, area text, rel text, "
                        "side text, at real, primary key (account, remote))")
        self.db.execute("create table if not exists freed (account text, remote text, local text, at real, "
                        "primary key (account, remote))")
        self.db.commit()

    def close(self) -> None:
        self.db.close()

    # -------------------------------------------------------------- lectura
    def _base(self, rp: str):
        r = self.db.execute("select md5, lsize, lmtime, lmd5 from base where account = ? and remote = ?",
                            (self.account, rp)).fetchone()
        return r

    def _set_base(self, rp: str, md5: str, local: str | None) -> None:
        st = os.stat(local) if local and os.path.isfile(local) else None
        self.db.execute("insert or replace into base values (?, ?, ?, ?, ?, ?)",
                        (self.account, rp, md5, st.st_size if st else -1, round(st.st_mtime, 3) if st else 0, md5))
        self.db.commit()

    def _drop_base(self, rp: str) -> None:
        self.db.execute("delete from base where account = ? and remote = ?", (self.account, rp))
        self.db.commit()

    def _local_md5(self, path: str, rp: str) -> str:
        """El md5 de lo que subiría de `path` (con caché por tamaño y fecha)."""
        st = os.stat(path)
        b = self._base(rp)
        if b and b[1] == st.st_size and b[2] == round(st.st_mtime, 3) and b[3]:
            return b[3]
        if path.lower().endswith(DB_EXT):
            try:
                return "db:" + _db_signature(path)
            except sqlite3.DatabaseError:
                return DAMAGED                          # dañada: ni sube ni se pisa con la de la nube
        eb = export_bytes(path)
        return _md5_bytes(eb) if eb is not None else SY.md5_of(path)

    def _remote_tree(self, prefix: str) -> dict:
        """{ruta relativa: ruta en la nube} de los archivos bajo `prefix` (sin «Versiones anteriores»)."""
        out, todo = {}, [""]
        while todo:
            sub = todo.pop()
            for e in self.prov.list(PB.join(prefix, sub) if sub else prefix):
                rel = posixpath.join(sub, e.name) if sub else e.name
                if e.is_dir:
                    if e.name.lower() not in SKIP_DIRS:
                        todo.append(rel)
                else:
                    out[rel] = PB.join(prefix, rel)
        return out

    def _local_tree(self, a: Area) -> dict:
        out = {}
        if a.kind == "file":
            if os.path.isfile(a.local):
                out[""] = a.local
            return out
        if not os.path.isdir(a.local):
            return out
        for d, dirs, files in os.walk(a.local):
            dirs.sort()
            for n in files:
                p = os.path.join(d, n)
                rel = os.path.relpath(p, a.local).replace("\\", "/")
                if self._wanted(a, rel):
                    out[rel] = p
        return out

    def _wanted(self, a: Area, rel: str) -> bool:
        if a.kind == "subdirs":                          # solo las subcarpetas (lo de arriba va con su módulo)
            if "/" not in rel:
                return False
            return Area(a.key, a.local, a.remote, "tree", a.exclude).allowed(rel)
        return a.allowed(rel)

    # -------------------------------------------------------------- sincronizar
    def sync(self, only: set | None = None, progress=None) -> Result:
        from storage import config as SC
        cfg = self.cfg if self.cfg is not None else SC.load(self.cfg_dir)
        res = Result()
        if H.left(self.cfg_dir):                            # D-447: es de otra persona, ya no activa
            res.stopped, res.message = "user", "Ha cambiado la persona: lo de antes no se sube"
            return res
        from storage import people as PE
        why = PE.may_upload(self.cfg_dir)                   # D-448: salir de la cuenta para la nube
        if why:
            res.stopped, res.message = "user", why
            return res
        try:
            self._top = root_of(cfg)
            changed = self._collect(cfg)
            if (self._discover(cfg) or changed) and self.cfg is None:
                SC.save(self.cfg_dir, cfg)
            for a in areas(self.cfg_dir, cfg):
                if only and a.key not in only:
                    continue
                self._area(a, res)
        except Stop as s:
            res.stopped, res.message = s.why, MESSAGES[s.why]
        return res

    def _discover(self, cfg: dict) -> list[str]:
        """Las sesiones de Events que otro equipo subió y aquí no están: se apuntan en la carpeta de trabajo de este
        equipo (`setup.work_folder`), con su nombre. Una sesión se reconoce por su `.phootflow` en la nube."""
        from storage import setup as SU
        known = set(sessions(cfg))
        taken = {a.remote.split("/")[1] for a in areas(self.cfg_dir, cfg) if a.remote.count("/") >= 1}
        taken |= {WORK, PV.PRIVATE, TRASH, "Entregas", FOLDERS, "Equipos"}
        new = []
        top = root_of(cfg)
        if not self._call(self.prov.stat, top):
            return new
        for e in self._call(self.prov.list, top):
            if not e.is_dir or e.name in known or e.name in taken:
                continue
            if self._call(self.prov.stat, PB.join(top, e.name, ".phootflow")):
                add_session(cfg, os.path.join(SU.work_folder(cfg), e.name), e.name)
                new.append(e.name)
        have = folders(cfg)
        if self._call(self.prov.stat, PB.join(top, FOLDERS)):
            for e in self._call(self.prov.list, PB.join(top, FOLDERS)):
                if e.is_dir and e.name not in have:
                    cfg.setdefault("mirror", {}).setdefault("folders", {})[e.name] = H.rel(
                        os.path.join(SU.work_folder(cfg), e.name))
                    new.append(e.name)
        return new

    def _collect(self, cfg: dict) -> bool:
        """Las carpetas que enlazan los proyectos de aquí, apuntadas para que viajen (sesión o carpeta de fotos)."""
        changed = False
        known = {os.path.normcase(v) for v in list(sessions(cfg).values()) + list(folders(cfg).values())}
        for d in linked(self.cfg_dir):
            if os.path.normcase(d) in known:
                continue
            if os.path.isdir(os.path.join(d, ".phootflow")):
                add_session(cfg, d)
            else:
                add_folder(cfg, d)
            changed = True
        return changed

    def _free_name(self, rp: str) -> str:
        """`rp`, o «… (2)», «… (3)»… si ya hay algo con ese nombre en la nube (nunca se pisa)."""
        stem, ext = posixpath.splitext(rp)
        cand, n = rp, 2
        while self._call(self.prov.stat, cand) is not None:
            cand, n = f"{stem} ({n}){ext}", n + 1
        return cand

    def _call(self, fn, *args, **kw):
        try:
            return fn(*args, **kw)
        except (PB.Conflict, PB.NotFound, PB.PathError):
            raise
        except Stop:
            raise
        except Exception as e:  # noqa: BLE001 - red, permiso o cuenta llena: se para sin perder nada
            raise Stop(_classify(e)) from e

    def _area(self, a: Area, res: Result) -> None:
        local = self._local_tree(a)
        if a.kind == "file":
            st = self._call(self.prov.stat, a.remote)
            remote = {"": a.remote} if st is not None and not st.is_dir else {}
        else:
            remote = self._call(self._remote_tree, a.remote) if self._call(self.prov.stat, a.remote) else {}
            remote = {k: v for k, v in remote.items() if self._wanted(a, k)}
        for rel in sorted(set(local) | set(remote)):
            rp = remote.get(rel) or (PB.join(a.remote, rel) if rel else a.remote)
            lp = local.get(rel) or (os.path.join(a.local, *rel.split("/")) if rel else a.local)
            if self.db.execute("select 1 from conflict where account = ? and remote = ?",
                               (self.account, rp)).fetchone():
                continue
            freed = self.db.execute("select 1 from freed where account = ? and remote = ?",
                                    (self.account, rp)).fetchone()
            b = self._base(rp)
            if b and b[3] == "pending":                 # una base de datos bajada que espera a que se abra PhootFlow
                continue
            L = self._local_md5(lp, rp) if rel in local else None
            if L == DAMAGED:
                res.damaged.append((a.key, rel))
                continue
            R = self._call(self.prov.md5, rp) if rel in remote else None
            if freed and L is None:
                continue
            Bl, Br = (b[3], b[0]) if b else (None, None)
            lc, rc = L != Bl, R != Br                   # ¿cambió aquí? ¿cambió en la nube? (desde que coincidieron)
            if L is not None and R is not None:
                if not lc and not rc:
                    res.same += 1
                elif L == R and not L.startswith("db:"):
                    self._set_base(rp, L, lp)
                    res.same += 1
                elif b is None:                         # los dos lo tienen distinto y nunca coincidieron
                    self._conflict(lp, rp, a, rel, res)
                elif lc and not rc:
                    self._up(lp, rp, a, res, rel, replace=True)
                elif rc and not lc:
                    self._down(rp, lp, R, a, res, rel)
                else:
                    self._conflict(lp, rp, a, rel, res)
            elif L is not None:
                if b is not None and not lc:            # estaba en los dos y se quitó de la nube: se aparta aquí
                    self._keep_local(lp, a, rel)
                    self._drop_base(rp)
                    res.aside.append((a.key, rel))
                else:
                    self._up(lp, rp, a, res, rel, replace=False)
            elif R is not None:
                if b is not None and not rc:            # se quitó aquí: en la nube se aparta, no se borra
                    self._call(self.prov.move, rp, self._free_name(PB.join(self._top, TRASH,
                                                                           f"{_stamp(self.clock())} {self.machine}", rp)))
                    self._drop_base(rp)
                    res.aside.append((a.key, rel))
                else:
                    self._down(rp, lp, R, a, res, rel)

    # -------------------------------------------------------------- piezas
    def _upload_source(self, lp: str) -> tuple[str, bool]:
        """(archivo que sube, temporal) — una copia coherente si es una base de datos; el análisis sin caras."""
        if lp.lower().endswith(DB_EXT):
            fd, tmp = tempfile.mkstemp(suffix=os.path.splitext(lp)[1])
            os.close(fd)
            snapshot_db(lp, tmp)
            return tmp, True
        eb = export_bytes(lp)
        if eb is not None:
            fd, tmp = tempfile.mkstemp(suffix=".json")
            with os.fdopen(fd, "wb") as f:
                f.write(eb)
            return tmp, True
        return lp, False

    def _check_room(self, size: int) -> None:
        try:
            q = self.prov.quota()
        except Exception:  # noqa: BLE001
            q = None
        if q is not None and q.free is not None and q.free < size:
            raise Stop("full")

    def _up(self, lp: str, rp: str, a: Area, res: Result, rel: str, replace: bool) -> None:
        src, tmp = self._upload_source(lp)
        try:
            self._check_room(os.path.getsize(src))
            if replace:
                d, n = posixpath.split(rp)
                stem, ext = posixpath.splitext(n)
                self._call(self.prov.move, rp, self._free_name(PB.join(d, SY.VERSIONS_DIR,
                                                                       f"{stem} {_stamp(self.clock())}{ext}")))
            self._call(self.prov.write_from, src, rp, overwrite=False)
            md5 = SY.md5_of(src)
            there = self._call(self.prov.md5, rp)
            if there and there != md5:
                raise Stop("offline")
            self._set_base(rp, there or md5, lp)
            if lp.lower().endswith(DB_EXT):              # en la nube, el md5 de la copia; aquí, la firma de la base
                self.db.execute("update base set lmd5 = ? where account = ? and remote = ?",
                                (self._local_md5(lp, "-"), self.account, rp))
                self.db.commit()
            elif export_bytes(lp) is not None:
                self.db.execute("update base set lmd5 = ? where account = ? and remote = ?", (md5, self.account, rp))
                self.db.commit()
            res.up.append((a.key, rel))
        finally:
            if tmp:
                os.remove(src)

    def _down(self, rp: str, lp: str, R: str, a: Area, res: Result, rel: str) -> None:
        os.makedirs(os.path.dirname(lp), exist_ok=True)
        is_db = lp.lower().endswith(DB_EXT)
        part = lp + (".desde-la-nube" if is_db else ".part")
        self._call(self.prov.read_to, rp, part)
        if R and SY.md5_of(part) != R:
            os.remove(part)
            raise Stop("offline")
        if is_db:                                       # se cambia al abrir PhootFlow, nunca con la base abierta
            self.db.execute("insert or replace into base values (?, ?, ?, ?, ?, ?)",
                            (self.account, rp, R, -1, 0, "pending"))
            self.db.commit()
        else:
            if os.path.exists(lp):
                self._keep_local(lp, a, rel)
            os.replace(part, lp)
            self._set_base(rp, R, lp)
            if export_bytes(lp) is not None:            # el análisis llega sin caras: su md5 es el suyo
                self.db.execute("update base set lmd5 = ? where account = ? and remote = ?", (R, self.account, rp))
                self.db.commit()
        res.down.append((a.key, rel))

    def _keep_local(self, lp: str, a: Area, rel: str) -> None:
        """Lo de aquí que va a cambiar o a quitarse, a `almacenamiento/anteriores/<fecha>/<área>/…` (nunca se borra)."""
        if not os.path.exists(lp):
            return
        safe = a.key.replace(":", "_")
        dst = os.path.join(self.cfg_dir, "almacenamiento", "anteriores", _stamp(self.clock()), safe,
                           *(rel.split("/") if rel else [os.path.basename(lp)]))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if os.path.exists(dst):
            dst += f".{int(self.clock() * 1000) % 100000}"
        shutil.move(lp, dst)

    def _conflict(self, lp: str, rp: str, a: Area, rel: str, res: Result) -> None:
        stem, ext = os.path.splitext(lp)
        side = f"{stem} (de la nube, {_stamp(self.clock())}){ext}"
        self._call(self.prov.read_to, rp, side)
        src, tmp = self._upload_source(lp)
        try:
            self._call(self.prov.write_from, src, SY.aside_name(rp, f"conflicto, {self.machine}, "
                                                                   f"{_stamp(self.clock())}"), overwrite=False)
        finally:
            if tmp:
                os.remove(src)
        self.db.execute("insert or replace into conflict values (?, ?, ?, ?, ?, ?)",
                        (self.account, rp, a.key, rel, side, self.clock()))
        self.db.commit()
        res.conflicts.append((a.key, rel, side))

    # -------------------------------------------------------------- conflictos y liberar sitio
    def conflicts(self) -> list[dict]:
        return [{"remote": r[0], "area": r[1], "rel": r[2], "side": r[3], "at": r[4]} for r in self.db.execute(
            "select remote, area, rel, side, at from conflict where account = ? order by at", (self.account,))]

    def resolve(self, remote: str, keep: str) -> None:
        """«mine»: lo de aquí gana (sube; lo de la nube queda en «Versiones anteriores» y su copia al lado aquí).
        «theirs»: lo de la nube gana (lo de aquí va a `anteriores`). La copia al lado no se borra."""
        r = self.db.execute("select area, rel, side from conflict where account = ? and remote = ?",
                            (self.account, remote)).fetchone()
        if not r:
            return
        a = next(x for x in areas(self.cfg_dir, self.cfg) if x.key == r[0])
        lp = os.path.join(a.local, *r[1].split("/")) if r[1] else a.local
        res = Result()
        if keep == "mine":
            self._up(lp, remote, a, res, r[1], replace=True)
        else:
            R = self.prov.md5(remote)
            self._keep_local(lp, a, r[1])
            self._down(remote, lp, R, a, res, r[1])
        self.db.execute("delete from conflict where account = ? and remote = ?", (self.account, remote))
        self.db.commit()

    def free_plan(self, paths: list[str]) -> list[dict]:
        """De `paths` (de las áreas), los que se pueden liberar ahora: el md5 de la nube igual que el de aquí, en
        este momento. Los originales solo en modo Nube y con su texto aceptado (`allow_originals`)."""
        out = []
        index = {}
        for a in areas(self.cfg_dir, self.cfg):
            index[os.path.normcase(os.path.abspath(a.local))] = a
        for p in paths:
            ap = os.path.normcase(os.path.abspath(p))
            a = next((x for k, x in index.items() if ap.startswith(k + os.sep)), None)
            if not a or not os.path.isfile(p) or p.lower().endswith(DB_EXT):
                continue
            rel = os.path.relpath(p, a.local).replace("\\", "/")
            rp = PB.join(a.remote, rel)
            there = self.prov.md5(rp)
            if there and there == SY.md5_of(p):
                out.append({"path": p, "remote": rp, "size": os.path.getsize(p),
                            "original": a.kind == "session" and SY.is_original(rel)})
        return out

    def free(self, plan: list[dict], trash, allow_originals: bool = False, preview=None) -> list[str]:
        """Liberar lo aceptado: se comprueba otra vez y va a la Papelera (`trash`). Deja una vista pequeña si
        `preview(ruta)` la sabe hacer. Devuelve lo liberado."""
        done = []
        for it in plan:
            if it["original"] and not allow_originals:
                continue
            p = it["path"]
            if not os.path.isfile(p) or self.prov.md5(it["remote"]) != SY.md5_of(p):
                continue
            if preview:
                try:
                    preview(p)
                except Exception:  # noqa: BLE001
                    pass
            trash([p])
            self.db.execute("insert or replace into freed values (?, ?, ?, ?)", (self.account, it["remote"], p,
                                                                                 self.clock()))
            self.db.commit()
            done.append(p)
        return done

    def bring(self, path: str) -> bool:
        """Lo liberado que se abre: baja de la nube a su sitio (nunca encima de otro)."""
        r = self.db.execute("select remote from freed where account = ? and local = ?",
                            (self.account, path)).fetchone()
        if not r or os.path.exists(path):
            return False
        R = self.prov.md5(r[0])
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.prov.read_to(r[0], path + ".part")
        if R and SY.md5_of(path + ".part") != R:
            os.remove(path + ".part")
            return False
        os.replace(path + ".part", path)
        self.db.execute("delete from freed where account = ? and remote = ?", (self.account, r[0]))
        self.db.commit()
        return True


# ------------------------------------------------------------------ bases de datos
def snapshot_db(src: str, dst: str) -> None:
    """Copia coherente de una base SQLite aunque esté abierta (la copia de seguridad de SQLite, no copiar el archivo)."""
    s = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    d = sqlite3.connect(dst)
    try:
        s.backup(d)
    finally:
        d.close()
        s.close()


def _db_signature(path: str) -> str:
    """Huella del contenido de la base (no del archivo: SQLite reescribe páginas sin cambiar nada)."""
    import hashlib
    h = hashlib.md5()
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        for line in c.iterdump():
            h.update(line.encode("utf-8"))
    finally:
        c.close()
    return h.hexdigest()


def apply_pending(cfg_dir: str) -> list[str]:
    """Al abrir PhootFlow, antes de abrir las bases: las que bajaron de la nube sustituyen a las de aquí (la de aquí
    va a `anteriores`). Devuelve las que se cambiaron."""
    done = []
    for d, n in DBS:
        p = os.path.join(cfg_dir, d, n)
        new = p + ".desde-la-nube"
        if not os.path.isfile(new):
            continue
        try:
            if os.path.isfile(p):
                keep = os.path.join(cfg_dir, "almacenamiento", "anteriores", _stamp(time.time()), d)
                os.makedirs(keep, exist_ok=True)
                for suf in ("", "-wal", "-shm"):
                    if os.path.isfile(p + suf):
                        shutil.move(p + suf, os.path.join(keep, n + suf))
            os.replace(new, p)
            done.append(p)
        except OSError:
            continue
    if done:
        db = os.path.join(cfg_dir, "almacenamiento", "espejo.db")
        if os.path.isfile(db):
            c = sqlite3.connect(db)
            for p in done:
                c.execute("update base set lmd5 = ?, lsize = ?, lmtime = ? where lmd5 = 'pending' and remote like ?",
                          ("db:" + _db_signature(p), os.path.getsize(p), round(os.path.getmtime(p), 3),
                           "%" + os.path.basename(p)))
            c.commit()
            c.close()
    return done


def _stamp(t: float) -> str:
    return time.strftime("%Y-%m-%d %H.%M", time.localtime(t))
