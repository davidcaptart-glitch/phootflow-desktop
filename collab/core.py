"""Punto de entrada de COLLABORATION (sin Qt): junta almacén, espacios, comparticiones y referencias.

    from collab.core import Collab
    col = Collab.for_cfg(cfg_dir)                 # abre LIBRARY y el registro de Storage de este equipo
    sp = col.spaces.create("session", "Boda Ana", context=col.refs.for_entity("session:…"))
    sh = col.shares.create(sp["id"], "selection", "folder", {"path": carpeta})
    col.shares.publish(sh["id"])
"""
from __future__ import annotations

from collab.refs import Refs
from collab.shares import Shares
from collab.spaces import Spaces
from collab.store import Store


class Collab:
    def __init__(self, store: Store, catalog, registry, cfg_dir: str | None = None, resolvers: dict | None = None):
        self.store = store
        self.catalog = catalog
        self.registry = registry
        self.refs = Refs(catalog, registry)
        self.spaces = Spaces(store, cfg_dir)
        self.shares = Shares(store, self.spaces, catalog, self.refs, resolvers)

    @classmethod
    def for_cfg(cls, cfg_dir: str) -> "Collab":
        from library import catalog as C
        from storage import registry as RG
        return cls(Store.for_cfg(cfg_dir), C.Catalog.for_cfg(cfg_dir), RG.Registry.for_cfg(cfg_dir), cfg_dir)

    def activity(self, space_id: str | None = None, since: int = 0, limit: int = 500) -> list[dict]:
        return self.store.activity(space_id, since, limit)

    def close(self) -> None:
        for x in (self.store, self.catalog, self.registry):
            try:
                x.close()
            except Exception:  # noqa: BLE001 - cerrar nunca debe fallar
                pass
