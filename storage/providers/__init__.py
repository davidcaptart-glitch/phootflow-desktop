"""Proveedores de almacenamiento. `make(account)` crea el de una cuenta de almacenamiento.json.

Hoy: «local», «synced» y «gdrive» (Google Drive por su API). OneDrive/Dropbox/S3 en la etapa S5.
"""
from __future__ import annotations

from .base import (CAPS, Account, Conflict, Entry, NotFound, PathError, ProviderError, Quota, StorageProvider,
                   Unsupported, clean_path, join)
from .gdrive import GoogleDriveProvider
from .local import LocalProvider
from .synced import SyncedFolderProvider, detect

PROVIDERS = {"local": LocalProvider, "synced": SyncedFolderProvider, "gdrive": GoogleDriveProvider}
LABELS = {"local": "Este equipo", "synced": "Carpeta sincronizada", "gdrive": "Google Drive"}


def make(account: Account | dict, **kw) -> StorageProvider:
    if isinstance(account, dict):
        account = Account(id=account["id"], provider=account["provider"], label=account.get("label", ""),
                          root=account.get("root", ""), extra=dict(account.get("extra") or {}))
    cls = PROVIDERS.get(account.provider)
    if not cls:
        raise Unsupported(f"Proveedor desconocido: {account.provider}")
    return cls(account, **kw)


__all__ = ["CAPS", "Account", "Conflict", "Entry", "NotFound", "PathError", "ProviderError", "Quota",
           "StorageProvider", "Unsupported", "clean_path", "join", "GoogleDriveProvider", "LocalProvider", "SyncedFolderProvider",
           "detect", "PROVIDERS", "LABELS", "make"]
