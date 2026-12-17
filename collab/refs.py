"""Referencias de lo compartido (sin Qt): LIBRARY + registro de Storage (D-15).

- LIBRARY da el **activo** (`asset_id`, ruta actual, tipo, privacidad, `perms`).
- `storage.registry` da el **archivo lógico** (`file_ref`, UUID que sobrevive a mover) y la **versión**
  (`version_id`, SHA-256 del contenido). Solo se registra lo que se comparte (alta perezosa): nunca la sesión entera.

COLLABORATION no escribe en LIBRARY desde aquí ni guarda rutas en lo compartido.
"""
from __future__ import annotations

import os

from collab.model import CollabError, make_ref


class Refs:
    def __init__(self, catalog, registry):
        self.cat = catalog
        self.reg = registry

    # ---- de un activo de LIBRARY a una referencia con versión
    def for_asset(self, aid: str, env: str = "", sub: dict | None = None) -> dict:
        from library import catalog as C
        a = self.cat.asset(C.aid_of(aid))
        if not a:
            raise CollabError("Ese archivo no está en LIBRARY.")
        path = a.get("path") or ""
        if not path or not os.path.isfile(path):
            raise CollabError(f"No se encuentra el archivo de «{a['name']}».")
        f = self.reg.register(path, kind=a["type"], name=a["name"])
        version = self._version_at(f["id"], path) or f["current_version"]
        return make_ref("asset", asset_id=a["id"], file_ref=f["id"], version_id=version,
                        env=env or a.get("module") or "", sub=sub, name=a["name"])

    def _version_at(self, file_id: str, path: str) -> str | None:
        from storage import registry as RG
        p = RG.norm_path(path)
        for loc in self.reg.locations(file_id):
            if loc["provider"] == RG.LOCAL[0] and loc["path"] == p:
                return loc["version_id"]
        return None

    def for_entity(self, ref: str, env: str = "") -> dict:
        e = self.cat.entity(ref)
        if not e:
            raise CollabError("Esa entidad no está en LIBRARY.")
        return make_ref("entity", entity=ref, env=env, name=e.get("name", ""))

    # ---- de una referencia a lo que hay ahora
    def path(self, ref: dict) -> str | None:
        """Ruta local actual (aunque el archivo se haya movido, si el registro lo sabe)."""
        if ref.get("asset_id"):
            a = self.cat.asset(ref["asset_id"])
            if a and a.get("path") and os.path.isfile(a["path"]):
                return a["path"]
        if ref.get("file_ref"):
            p = self.reg.locate(ref["file_ref"], ref.get("version_id") or None) or self.reg.locate(ref["file_ref"])
            if p and os.path.isfile(p):
                return p
        return None

    def current_version(self, ref: dict) -> str | None:
        """La versión que hay hoy en disco (registra si cambió). None si no se encuentra."""
        p = self.path(ref)
        if not p:
            return None
        f = self.reg.register(p)
        return self._version_at(f["id"], p) or f["current_version"]

    def changed(self, ref: dict) -> bool:
        """¿El archivo ya no es la versión de la referencia? (falta = cambiado)."""
        return self.current_version(ref) != ref.get("version_id")

    def asset_of(self, ref: dict) -> dict | None:
        if ref.get("asset_id"):
            a = self.cat.asset(ref["asset_id"])
            if a:
                return a
        p = self.path(ref)
        return self.cat.by_path(p) if p else None
