"""Proveedor del disco de este equipo: una carpeta raíz (sin Qt)."""
from __future__ import annotations

import os
import shutil
import stat as _stat

from storage import private as PV
from storage.registry import content_hash
from .base import Account, Conflict, Entry, NotFound, PathError, Quota, StorageProvider, clean_path, join

FILE_ATTRIBUTE_OFFLINE = 0x1000
FILE_ATTRIBUTE_RECALL_ON_OPEN = 0x40000
FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x400000
_CLOUD_ONLY = FILE_ATTRIBUTE_OFFLINE | FILE_ATTRIBUTE_RECALL_ON_OPEN | FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS


def _default_trash(paths: list[str]) -> None:
    import engine                      # solo al mandar a la papelera: engine pesa
    engine.send_to_trash(paths)


def same_content(a: str, b: str) -> bool:
    try:
        if os.path.getsize(a) != os.path.getsize(b):
            return False
    except OSError:
        return False
    return content_hash(a) == content_hash(b)


class LocalProvider(StorageProvider):
    kind = "local"
    caps = frozenset({"read", "write", "mkdir", "move", "trash", "quota", "local_path"})

    def __init__(self, account: Account, trash=None):
        super().__init__(account)
        if not account.root:
            raise PathError("Falta la carpeta raíz")
        self.root = os.path.abspath(account.root)
        self._trash = trash or _default_trash

    @classmethod
    def at(cls, root: str, label: str = "", **kw) -> "LocalProvider":
        return cls(Account(id=cls.kind, provider=cls.kind, label=label, root=root), **kw)

    def abs(self, path: str) -> str:
        p = clean_path(path)
        full = os.path.normpath(os.path.join(self.root, *p.split("/"))) if p else self.root
        if os.path.commonpath([os.path.normcase(full), os.path.normcase(self.root)]) != os.path.normcase(self.root):
            raise PathError(f"La ruta sale de la raíz: {path}")
        return full

    def _entry(self, path: str, full: str, st: os.stat_result) -> Entry:
        attrs = getattr(st, "st_file_attributes", 0)
        return Entry(path=clean_path(path), name=os.path.basename(full) if path else os.path.basename(self.root),
                     is_dir=_stat.S_ISDIR(st.st_mode), size=-1 if _stat.S_ISDIR(st.st_mode) else int(st.st_size),
                     mtime=round(st.st_mtime, 3), cloud_only=bool(attrs & _CLOUD_ONLY))

    # ---- lectura
    def stat(self, path: str) -> Entry | None:
        full = self.abs(path)
        try:
            return self._entry(path, full, os.stat(full))
        except FileNotFoundError:
            return None

    def list(self, path: str = "") -> list[Entry]:
        full = self.abs(path)
        if not os.path.isdir(full):
            raise NotFound(f"No existe la carpeta «{path}»")
        out = []
        with os.scandir(full) as it:
            for de in it:
                if de.name.startswith(".") or de.name.lower() in ("desktop.ini", "thumbs.db"):
                    continue
                try:
                    out.append(self._entry(join(path, de.name), de.path, de.stat()))
                except (OSError, ValueError):
                    continue
        return sorted(out, key=lambda e: (not e.is_dir, e.name.lower()))

    def local_path(self, path: str) -> str | None:
        return self.abs(path)

    def md5(self, path: str) -> str | None:
        full = self.abs(path)
        if not os.path.isfile(full):
            return None
        import hashlib
        h = hashlib.md5()
        with open(full, "rb") as f:
            for b in iter(lambda: f.read(1 << 20), b""):
                h.update(b)
        return h.hexdigest()

    def read_to(self, path: str, local_path: str, progress=None) -> str:
        src = self.abs(path)
        if not os.path.isfile(src):
            raise NotFound(f"No existe «{path}»")
        if os.path.normcase(os.path.abspath(local_path)) != os.path.normcase(src):
            os.makedirs(os.path.dirname(os.path.abspath(local_path)), exist_ok=True)
            shutil.copy2(src, local_path)
        return local_path

    # ---- escritura
    def mkdir(self, path: str) -> Entry:
        full = self.abs(path)
        if os.path.isfile(full):
            raise Conflict(path, f"«{path}» es un archivo, no una carpeta")
        os.makedirs(full, exist_ok=True)
        return self.stat(path)

    def write_from(self, local_path: str, path: str, overwrite: bool = False, progress=None) -> Entry:
        """Copia `local_path` a `path` (conserva la fecha). Escribe en «.part» y cambia el nombre al final: un
        corte a medias nunca deja un archivo roto con el nombre bueno."""
        PV.keep_here(local_path)
        dst = self.abs(path)
        if not os.path.isfile(local_path):
            raise NotFound(f"No existe {local_path}")
        if os.path.isdir(dst):
            raise Conflict(path, f"«{path}» es una carpeta")
        if os.path.exists(dst) and not overwrite:
            if same_content(local_path, dst):
                return self.stat(path)
            raise Conflict(path)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        tmp = dst + ".part"
        try:
            shutil.copy2(local_path, tmp)
            os.replace(tmp, dst)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        if progress:
            progress(1, 1)
        return self.stat(path)

    def move(self, src: str, dst: str) -> Entry:
        a, b = self.abs(src), self.abs(dst)
        if not os.path.exists(a):
            raise NotFound(f"No existe «{src}»")
        if os.path.exists(b) and os.path.normcase(a) != os.path.normcase(b):
            raise Conflict(dst)
        os.makedirs(os.path.dirname(b), exist_ok=True)
        os.replace(a, b)            # cambia también mayúsculas/minúsculas en el mismo nombre
        return self.stat(dst)

    def trash(self, path: str) -> None:
        full = self.abs(path)
        if not path or full == self.root:
            raise PathError("No se manda a la papelera la carpeta raíz")
        if not os.path.exists(full):
            raise NotFound(f"No existe «{path}»")
        self._trash([full])

    def quota(self) -> Quota | None:
        try:
            u = shutil.disk_usage(self.root)
        except OSError:
            return None
        return Quota(u.total, u.used, u.free)
