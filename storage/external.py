"""Copia de seguridad en un disco externo (D-428/D-429, pieza 2; sin Qt). Sobre la cola de siempre (`storage.sync`).

    acc = EX.prepare("E:\\", "Disco de copias")       # una vez: deja su marca en el disco y da la cuenta
    SC.add_account(cfg, acc); EX.set_folders(cfg, acc["id"], ["D:/Fotos"]); SC.save(cfg_dir, cfg)
    EX.present(cfg)                                  # {cuenta: raíz} de los discos enchufados ahora
    EX.copy_new(cfg_dir, acc["id"])                  # pone en la cola lo nuevo o cambiado (el trabajo, o None)
    w = EX.Watch(cfg_dir); w.check()                 # cada poco: copia lo nuevo de los que acaban de enchufarse

El disco se reconoce por su marca (`MARKER` en la raíz, con un id que no cambia), no por la letra: puede ser E: hoy
y F: mañana. Dentro, todo va a `<disco>/PhootFlow/<carpeta>/…`. Nunca borra ni pisa nada del disco: lo que ya está
igual no se copia, una copia nuestra cambiada pasa a «Versiones anteriores/» y lo cambiado por otro se queda al lado
(lo hace la cola). Cada archivo se comprueba por huella (SHA-256 del registro) después de copiarlo, antes de darle su
nombre bueno. «Descartadas», lo oculto (salvo la edición de las fotos, `sync.SIDECARS`) y lo que está a medias no se
copia nunca.
"""
from __future__ import annotations

import json
import os
import string
import threading
import time
import uuid

from storage import private as PV
from storage import sync as SY
from storage.providers.base import Account, Conflict, Entry, NotFound, ProviderError
from storage.providers.local import LocalProvider
from storage.registry import content_hash

MARKER = "PhootFlow-copia.json"
ROOT = "PhootFlow"
KIND = "external"
CHECK_EVERY = 20.0                       # segundos entre miradas a los discos (solo mira si existe la marca)
SPACES = "Espacios"                      # en el disco: los proyectos que no salen a la nube (`hooks.PERSONAL`)
NO_DISK = ("caras",)                     # carpetas que no se copian nunca, tampoco al disco: datos de caras


class DiskMissing(ProviderError):
    """El disco de esa cuenta no está enchufado."""


# ------------------------------------------------------------------ discos y marcas
def drive_roots() -> list[str]:
    """Las raíces de las unidades que hay ahora (Windows: A:\\ … Z:\\). Las pruebas lo sustituyen."""
    if os.name != "nt":
        return [p for p in ("/media", "/Volumes") if os.path.isdir(p)]
    return [f"{c}:\\" for c in string.ascii_uppercase if os.path.exists(f"{c}:\\")]


ROOTS = drive_roots                      # función que da las raíces (sustituible)


def read_marker(root: str) -> dict | None:
    try:
        with open(os.path.join(root, MARKER), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) and d.get("id") else None
    except (OSError, ValueError):
        return None


def prepare(root: str, label: str = "") -> dict:
    """La cuenta de un disco para copias. Deja su marca en la raíz la primera vez (si ya la tiene, la respeta: el
    mismo disco da siempre la misma cuenta). No copia nada."""
    m = read_marker(root)
    if m is None:
        m = {"id": uuid.uuid4().hex[:16], "label": label or "Disco de copias", "created": time.time(),
             "app": "PhootFlow"}
        tmp = os.path.join(root, MARKER + ".part")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(m, f, ensure_ascii=False, indent=1)
        os.replace(tmp, os.path.join(root, MARKER))
    return {"id": "disk-" + m["id"], "provider": KIND, "label": label or m.get("label") or "Disco de copias",
            "root": ROOT, "extra": {"disk": m["id"]}, "folders": [], "spaces": True}


def find(disk_id: str, roots=None) -> str | None:
    """La raíz de la unidad que lleva la marca `disk_id`, o None si no está enchufado."""
    for r in (roots if roots is not None else ROOTS()):
        m = read_marker(r)
        if m and m["id"] == disk_id:
            return r
    return None


def disks(cfg: dict) -> list[dict]:
    return [a for a in cfg.get("accounts", []) if a.get("provider") == KIND]


def present(cfg: dict, roots=None) -> dict[str, str]:
    """{id de cuenta: raíz de la unidad} de los discos de copias enchufados ahora."""
    rs = list(roots if roots is not None else ROOTS())
    out = {}
    for a in disks(cfg):
        r = find((a.get("extra") or {}).get("disk", ""), rs)
        if r:
            out[a["id"]] = r
    return out


def set_folders(cfg: dict, account_id: str, folders) -> dict:
    """Qué carpetas de este equipo se copian a ese disco (las elige la persona)."""
    a = next((x for x in disks(cfg) if x["id"] == account_id), None)
    if a is None:
        raise KeyError(account_id)
    seen, out = set(), []
    for f in folders or ():
        k = os.path.normcase(os.path.abspath(f))
        if k not in seen:
            seen.add(k)
            out.append(os.path.abspath(f))
    a["folders"] = out
    return a


# ------------------------------------------------------------------ el proveedor
class ExternalProvider(LocalProvider):
    """Un disco externo: como una carpeta de este equipo, pero se busca por su marca cada vez que cambia de letra, y
    cada copia se comprueba por huella antes de darle su nombre. Sin papelera: aquí nunca se borra nada."""
    kind = KIND
    caps = frozenset({"read", "write", "mkdir", "move", "quota", "local_path"})

    def __init__(self, account: Account, roots=None, **kw):
        self.disk = (account.extra or {}).get("disk", "")
        self._roots = roots
        self._drive = None
        account = Account(id=account.id, provider=account.provider, label=account.label,
                          root=account.root or ROOT, extra=dict(account.extra or {}))
        self.sub = account.root
        super().__init__(Account(id=account.id, provider=KIND, label=account.label,
                                 root=os.path.abspath(os.sep), extra=account.extra), trash=self._no_trash, **kw)
        self._locate()

    @staticmethod
    def _no_trash(paths):
        raise ProviderError("En el disco de copias no se borra nada")

    def _locate(self) -> str:
        if self._drive and read_marker(self._drive) and read_marker(self._drive)["id"] == self.disk:
            return self.root
        r = find(self.disk, self._roots() if callable(self._roots) else self._roots)
        if r is None:
            raise DiskMissing(f"El disco «{self.account.label or 'de copias'}» no está enchufado")
        self._drive = r
        self.root = os.path.abspath(os.path.join(r, self.sub))
        os.makedirs(self.root, exist_ok=True)
        return self.root

    def abs(self, path: str) -> str:
        self._locate()
        return super().abs(path)

    def write_from(self, local_path: str, path: str, overwrite: bool = False, progress=None) -> Entry:
        """Como el de este equipo, pero la copia a medias se compara por huella con el original antes de darle su
        nombre: si no coincide, no queda nada con el nombre bueno."""
        PV.keep_here(local_path)
        dst = self.abs(path)
        if not os.path.isfile(local_path):
            raise NotFound(f"No existe {local_path}")
        if os.path.isdir(dst):
            raise Conflict(path, f"«{path}» es una carpeta")
        if os.path.exists(dst) and not overwrite:
            if os.path.getsize(dst) == os.path.getsize(local_path) and content_hash(dst) == content_hash(local_path):
                return self.stat(path)
            raise Conflict(path)
        import shutil
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        tmp = dst + ".part"
        try:
            shutil.copy2(local_path, tmp)
            if content_hash(tmp) != content_hash(local_path):
                raise ProviderError(f"La copia de «{os.path.basename(local_path)}» no salió igual; se reintentará")
            os.replace(tmp, dst)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        if progress:
            progress(1, 1)
        return self.stat(path)


# ------------------------------------------------------------------ qué copiar
def _wanted_file(path: str) -> bool:
    return SY.blocked_reason(path) is None


def walk(folder: str):
    """Los archivos de `folder` que van a la copia (sin «Descartadas», ni lo oculto salvo la edición de las fotos)."""
    for d, dirs, files in os.walk(folder):
        keep = []
        for x in dirs:
            if x.lower() in SY.SKIP_DIRS or x.lower() in NO_DISK:
                continue
            if x.startswith(".") and x.lower() != ".phootflow":
                continue
            keep.append(x)
        dirs[:] = keep
        for n in files:
            p = os.path.join(d, n)
            if _wanted_file(p):
                yield p


def space_sources(cfg_dir: str) -> list[tuple[str, str]]:
    """(carpeta aquí, carpeta en el disco) de los proyectos de los espacios que no salen a la nube (CELEBRATION,
    SPORTS, PORTRAIT: guardan datos de otras personas). Al disco van sin sus datos de caras."""
    import storage.hooks as SH
    from storage import home as HM
    out = []
    for root in SH.PERSONAL:
        d = HM.work_dir(cfg_dir, f"{root}/proyectos")
        if os.path.isdir(d):
            out.append((d, f"{SPACES}/{root}"))
    return out


def plan(folders, provider: ExternalProvider, cancel=lambda: False, extra=()) -> list[tuple[str, str, int]]:
    """[(ruta aquí, ruta en el disco, tamaño)] de lo que falta o ha cambiado en el disco. Solo mira tamaño y fecha
    (barato); la huella se comprueba al copiar. `extra` = [(carpeta, dónde va en el disco)]."""
    out = []
    sources = [(f, os.path.basename(os.path.normpath(f))) for f in folders or ()] + list(extra)
    for folder, name in sources:
        if not os.path.isdir(folder):
            continue
        for p in walk(folder):
            if cancel():
                return out
            rel = os.path.relpath(p, folder).replace("\\", "/")
            remote = f"{name}/{rel}"
            try:
                st = os.stat(p)
                e = provider.stat(remote)
            except (OSError, ProviderError):
                continue
            if e is not None and not e.is_dir and e.size == st.st_size and abs(e.mtime - st.st_mtime) < 2.0:
                continue
            out.append((p, remote, int(st.st_size)))
    return out


def copy_new(cfg_dir: str, account_id: str, queue=None, provider: ExternalProvider | None = None,
             cancel=lambda: False) -> str | None:
    """Pone en la cola lo nuevo o cambiado de las carpetas de ese disco. El trabajo, o None si no hay nada (o el disco
    no está). No copia aquí: lo hace la cola, en su hilo."""
    from storage import config as SC
    cfg = SC.load(cfg_dir)
    acc = next((a for a in disks(cfg) if a["id"] == account_id), None)
    if acc is None:
        return None
    if queue is None:
        from storage import status as ST
        queue = ST.Storage.for_cfg(cfg_dir).queue
    try:
        prov = provider or queue.provider(account_id)
        extra = space_sources(cfg_dir) if acc.get("spaces", True) else []
        todo = plan(acc.get("folders") or [], prov, cancel, extra)
    except DiskMissing:
        return None
    if not todo:
        return None
    pending = queue.pending_paths([p for p, _, _ in todo])
    items = [{"file_id": None, "version_id": None, "local_path": p, "size": size, "remote_path": remote,
              "priority": SY.priority_for(SY.guess_category(p))}
             for p, remote, size in todo if SY.RG.norm_path(p) not in pending]
    return queue.enqueue("upload", items, account_id) if items else None


class Watch:
    """Mira cada poco qué discos de copias están enchufados; al aparecer uno, pone en la cola lo nuevo."""

    def __init__(self, cfg_dir: str, roots=None, queue=None):
        self.cfg_dir, self.roots, self.queue = cfg_dir, roots, queue
        self.seen: set[str] = set()
        self._stop = threading.Event()
        self._thread = None

    def check(self) -> list[str]:
        """Los trabajos puestos en la cola en esta mirada."""
        from storage import config as SC
        try:
            cfg = SC.load(self.cfg_dir)
        except Exception:  # noqa: BLE001
            return []
        now = present(cfg, self.roots() if callable(self.roots) else self.roots)
        jobs = []
        for aid in now:
            if aid in self.seen:
                continue
            j = copy_new(self.cfg_dir, aid, queue=self.queue)
            if j:
                jobs.append(j)
        self.seen = set(now)
        if jobs and self.queue is not None:
            self.queue.start()
        elif jobs:
            from storage import status as ST
            ST.Storage.for_cfg(self.cfg_dir).queue.start()
        return jobs

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()

        def loop():
            while not self._stop.is_set():
                try:
                    self.check()
                except Exception:  # noqa: BLE001 - mirar los discos nunca tumba nada
                    pass
                self._stop.wait(CHECK_EVERY)
        self._thread = threading.Thread(target=loop, name="phootflow-disk-watch", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout)
