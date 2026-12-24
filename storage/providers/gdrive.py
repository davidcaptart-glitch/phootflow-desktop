"""Google Drive por su API como proveedor común (sin Qt). Usa `drive.Drive` (OAuth, subida reanudable, permisos).

- La raíz de la cuenta (`Account.root`) es el id de una carpeta de Drive («root» = Mi unidad). Las rutas son de
  nombres, como en el disco; los ids se guardan en caché por ruta.
- Drive admite dos archivos con el mismo nombre en una carpeta; aquí se usa el primero y `duplicates_in` los
  señala. PhootFlow nunca crea un duplicado: escribir sobre un nombre que existe es actualizar ese archivo.
- `write_from` compara el MD5 que da Drive con el del archivo local: igual = nada; distinto = `Conflict` salvo
  `overwrite=True`, que **sustituye el contenido del mismo archivo** (`update_content`): conserva su id, su enlace,
  sus comentarios y el historial de versiones que guarda Drive.
- Borrar = papelera de Drive (30 días). Nunca borrado definitivo.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import os
import posixpath

from .base import Account, Conflict, Entry, NotFound, Quota, StorageProvider, clean_path, join

FOLDER = "application/vnd.google-apps.folder"


def md5_of(path: str) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _mtime(iso: str) -> float:
    try:
        return round(_dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp(), 3)
    except (ValueError, AttributeError):
        return 0.0


class GoogleDriveProvider(StorageProvider):
    kind = "gdrive"
    caps = frozenset({"read", "write", "mkdir", "move", "trash", "quota", "share"})

    def __init__(self, account: Account, drive=None):
        super().__init__(account)
        if drive is None:
            import drive as gdrive
            cfg = account.extra.get("cfg_dir") or os.path.join(os.environ.get("APPDATA") or
                                                               os.path.expanduser("~"), "PhootFlow")
            drive = gdrive.Drive(cfg)
        self.drive = drive
        self.root_id = account.root or "root"
        self._ids: dict[str, str] = {"": self.root_id}   # ruta → id, solo de carpetas

    # ---- rutas → ids
    def _child(self, parent: str, name: str, folder: bool | None = None) -> dict | None:
        found = self.drive.children(parent, name)
        if folder is not None:
            found = [f for f in found if (f.get("mimeType") == FOLDER) == folder]
        return found[0] if found else None

    def _meta(self, path: str) -> dict | None:
        p = clean_path(path)
        if not p:
            return {"id": self.root_id, "name": "", "mimeType": FOLDER}
        parent = self._folder_id(posixpath.dirname(p))
        if parent is None:
            return None
        m = self._child(parent, posixpath.basename(p))
        if m and m.get("mimeType") == FOLDER:
            self._ids[p] = m["id"]
        return m

    def _folder_id(self, path: str, create: bool = False) -> str | None:
        p = clean_path(path)
        if p in self._ids:
            return self._ids[p]
        cur, acc = self.root_id, ""
        for part in p.split("/"):
            acc = f"{acc}/{part}" if acc else part
            if acc in self._ids:
                cur = self._ids[acc]
                continue
            f = self._child(cur, part, folder=True)
            if f is None:
                if not create:
                    return None
                if self._child(cur, part, folder=False):
                    raise Conflict(acc, f"«{acc}» es un archivo, no una carpeta")
                cur = self.drive.ensure_folder(part, cur)
            else:
                cur = f["id"]
            self._ids[acc] = cur
        return cur

    def _entry(self, path: str, m: dict) -> Entry:
        is_dir = m.get("mimeType") == FOLDER
        return Entry(path=clean_path(path), name=m.get("name", ""), is_dir=is_dir,
                     size=-1 if is_dir else int(m.get("size") or -1), mtime=_mtime(m.get("modifiedTime", "")),
                     remote_id=m.get("id", ""))

    # ---- lectura
    def stat(self, path: str) -> Entry | None:
        m = self._meta(path)
        return self._entry(path, m) if m else None

    def list(self, path: str = "") -> list[Entry]:
        fid = self._folder_id(path)
        if fid is None:
            raise NotFound(f"No existe la carpeta «{path}»")
        out = [self._entry(join(path, f["name"]), f) for f in self.drive.children(fid)]
        return sorted(out, key=lambda e: (not e.is_dir, e.name.lower()))

    def duplicates_in(self, path: str = "") -> list[str]:
        """Nombres repetidos dentro de la carpeta (Drive lo permite; aquí se usa siempre el primero)."""
        names = [e.name for e in self.list(path)]
        return sorted({n for n in names if names.count(n) > 1})

    def thumbnail(self, path: str) -> bytes | None:
        m = self._meta(path)
        if not m or m.get("mimeType") == FOLDER or not hasattr(self.drive, "thumbnail"):
            return None
        return self.drive.thumbnail(m["id"])

    def md5(self, path: str) -> str | None:
        m = self._meta(path)
        return (m or {}).get("md5Checksum") if m and m.get("mimeType") != FOLDER else None

    def read_to(self, path: str, local_path: str, progress=None) -> str:
        m = self._meta(path)
        if not m or m.get("mimeType") == FOLDER:
            raise NotFound(f"No existe «{path}»")
        return self.drive.download(m["id"], local_path, progress)

    # ---- escritura
    def mkdir(self, path: str) -> Entry:
        self._folder_id(path, create=True)
        return self.stat(path)

    def write_from(self, local_path: str, path: str, overwrite: bool = False, progress=None) -> Entry:
        p = clean_path(path)
        if not p:
            raise Conflict(path, "No se puede escribir sobre la carpeta raíz")
        if not os.path.isfile(local_path):
            raise NotFound(f"No existe {local_path}")
        parent = self._folder_id(posixpath.dirname(p), create=True)
        old = self._child(parent, posixpath.basename(p))
        if old and old.get("mimeType") == FOLDER:
            raise Conflict(p, f"«{p}» es una carpeta")
        if old:
            same = old.get("md5Checksum") and old["md5Checksum"] == md5_of(local_path)
            if same:
                return self._entry(p, old)
            if not overwrite:
                raise Conflict(p)
            self.drive.update_content(old["id"], local_path)
            fid = old["id"]
        else:
            fid = self.drive.upload(local_path, parent, progress)
            name = posixpath.basename(p)
            if name != os.path.basename(local_path):      # Drive le pone el nombre del archivo local
                self.drive.move(fid, None, None, name)
        return self._entry(p, self.drive.metadata(fid))

    def move(self, src: str, dst: str) -> Entry:
        a, b = clean_path(src), clean_path(dst)
        m = self._meta(a)
        if not m or not a:
            raise NotFound(f"No existe «{src}»")
        new_parent = self._folder_id(posixpath.dirname(b), create=True)
        old_parent = self._folder_id(posixpath.dirname(a))
        other = self._child(new_parent, posixpath.basename(b))
        if other and other["id"] != m["id"]:
            raise Conflict(b)
        name = posixpath.basename(b)
        d = self.drive.move(m["id"], new_parent, old_parent, name if name != m.get("name") else None)
        for k in [k for k in self._ids if k == a or k.startswith(a + "/")]:
            self._ids.pop(k)
        if m.get("mimeType") == FOLDER:
            self._ids[b] = m["id"]
        return self._entry(b, d or self.drive.metadata(m["id"]))

    def trash(self, path: str) -> None:
        p = clean_path(path)
        m = self._meta(p) if p else None
        if not m:
            raise NotFound(f"No existe «{path}»")
        self.drive.trash(m["id"])
        for k in [k for k in self._ids if k == p or k.startswith(p + "/")]:
            self._ids.pop(k)

    def quota(self) -> Quota | None:
        q = self.drive.quota()
        total = int(q["limit"]) if q.get("limit") else None
        used = int(q["usage"]) if q.get("usage") else None
        return Quota(total, used, total - used if total is not None and used is not None else None)

    def share_link(self, path: str, role: str = "reader") -> str:
        m = self._meta(path)
        if not m:
            raise NotFound(f"No existe «{path}»")
        return self.drive.share_link(m["id"], role)
