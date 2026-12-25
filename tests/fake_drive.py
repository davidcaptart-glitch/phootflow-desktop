"""Un Google Drive de mentira con lo que importa para compartir: permisos heredados de las carpetas, papelera que **no** quita el acceso,
`appProperties`, sitio limitado y sin red. `sees()` = lo que vería alguien con el enlace. Nada sale a internet."""
import os
import urllib.error

import drive as gdrive
from tests.test_storage_gdrive import FOLDER
from tests.test_storage_gdrive import FakeDrive as Base


class FakeDrive(Base):
    def __init__(self, limit=15 * 10 ** 9, usage=8 * 10 ** 9):
        super().__init__()
        self.limit, self.used = limit, usage
        self.perms: dict[str, list] = {}
        self.offline = self.dead = False
        self.cut_after_upload = False
        self.on_call = None

    def _go(self, what=""):
        if self.on_call:
            self.on_call(what)
        if self.offline:
            raise urllib.error.URLError("sin red")
        if self.dead:
            raise gdrive.DriveError("Google rechazó la autorización (400): invalid_grant")

    def _has(self, fid):
        if fid not in self.files:
            raise gdrive.DriveError("Drive respondió 404: File not found", 404)

    def _set(self, fid, data):
        more = len(data) - len(self.data.get(fid, b""))
        if self.used + more > self.limit:
            raise gdrive.DriveError("Drive respondió 403: storageQuotaExceeded", 403)
        self.used += more
        super()._set(fid, data)

    def children(self, parent, name=None):
        self._go("children")
        return super().children(parent, name)

    def ensure_folder(self, name, parent):
        self._go("ensure_folder")
        return super().ensure_folder(name, parent)

    def upload_tagged(self, path, parent, props, name=None):
        self._go("upload")
        self._has(parent)
        with open(path, "rb") as f:
            data = f.read()
        if self.used + len(data) > self.limit:
            raise gdrive.DriveError("Drive respondió 403: storageQuotaExceeded", 403)
        fid = self._new(name or os.path.basename(path), parent, "image/jpeg", data)
        self.files[fid]["appProperties"] = dict(props)
        self.calls.append(("upload", self.files[fid]["name"], parent))
        if self.cut_after_upload:
            self.cut_after_upload = False
            raise urllib.error.URLError("se cortó antes de saberlo")
        return fid

    def find_tagged(self, parent, key, value):
        self._go("find")
        return [f["id"] for f in super().children(parent) if f.get("appProperties", {}).get(key) == value]

    def update_content(self, fid, path):
        self._go("update")
        self._has(fid)
        return super().update_content(fid, path)

    def metadata(self, fid):
        self._go("metadata")
        self._has(fid)
        return super().metadata(fid)

    def move(self, fid, new_parent=None, old_parent=None, new_name=None):
        self._go("move")
        self._has(fid)
        return super().move(fid, new_parent, old_parent, new_name)

    def trash(self, fid):
        self._go("trash")
        self._has(fid)
        super().trash(fid)

    def quota(self):
        self._go("quota")
        return {"limit": str(self.limit), "usage": str(self.used)} if self.limit < 10 ** 15 else {"usage": str(self.used)}

    def share_link(self, fid, role="reader"):
        self._go("share")
        self._has(fid)
        if not any(p["type"] == "anyone" for p in self.perms.get(fid, [])):
            self.perms.setdefault(fid, []).append({"id": "anyone", "type": "anyone", "role": role})
        return f"https://drive.google.com/drive/folders/{fid}?usp=sharing"

    def unshare(self, fid):
        self._go("unshare")
        self._has(fid)
        old = self.perms.get(fid, [])
        self.perms[fid] = [p for p in old if p["type"] != "anyone"]
        return len(old) - len(self.perms[fid])

    def permissions(self, fid):
        self._go("permissions")
        self._has(fid)
        return self._perms(fid)

    def _perms(self, fid):
        out = [{"id": "owner", "type": "user", "role": "owner", "email": "yo@ejemplo.test", "inherited": False}]
        at, first = [fid], True
        while at:
            out += [dict(p, inherited=not first) for i in at for p in self.perms.get(i, [])]
            at, first = [p for i in at for p in self.files.get(i, {}).get("parents", [])], False
        return out

    def sees(self):
        """Los archivos que puede abrir cualquiera con el enlace, también desde la papelera."""
        return sorted(f["name"] for i, f in self.files.items() if f["mimeType"] != FOLDER and any(p["type"] == "anyone" for p in self._perms(i)))
