"""Carpeta que sincroniza otra aplicación: Google Drive para escritorio, OneDrive, Dropbox (sin Qt).

Para PhootFlow es una carpeta del disco (no hace falta OAuth: decisión D-05 la deja como alternativa sin
verificación de Google); la subida y bajada las hace la aplicación del proveedor. Diferencias con `LocalProvider`:
- `Entry.cloud_only`: el archivo es un marcador de posición (Archivos a petición): abrirlo lo descarga.
- `quota()` no se conoce (el disco no es la cuota de la nube): None.
- `detect()` propone las carpetas que encuentra en este equipo.
"""
from __future__ import annotations

import json
import os
import string
import sys

from .base import Account, Quota
from .local import LocalProvider

CLIENTS = {"gdrive_desktop": "Google Drive (escritorio)", "onedrive": "OneDrive", "dropbox": "Dropbox",
           "other": "Otra carpeta sincronizada"}
_GDRIVE_NAMES = ("Mi unidad", "My Drive")


class SyncedFolderProvider(LocalProvider):
    kind = "synced"
    caps = frozenset({"read", "write", "mkdir", "move", "trash", "local_path"})

    def __init__(self, account: Account, trash=None):
        super().__init__(account, trash=trash)
        self.client = account.extra.get("client", "other")

    def quota(self) -> Quota | None:
        return None

    def describe(self) -> dict:
        d = super().describe()
        d["client"] = self.client
        return d


def _onedrive(env) -> list[tuple[str, str]]:
    out = []
    for var in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        p = env.get(var)
        if p and os.path.isdir(p) and all(os.path.normcase(p) != os.path.normcase(q) for _, q in out):
            out.append(("onedrive", p))
    return out


def _dropbox(env) -> list[tuple[str, str]]:
    out = []
    for base in (env.get("APPDATA"), env.get("LOCALAPPDATA")):
        if not base:
            continue
        info = os.path.join(base, "Dropbox", "info.json")
        try:
            with open(info, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        for v in d.values():
            p = isinstance(v, dict) and v.get("path")
            if p and os.path.isdir(p) and all(os.path.normcase(p) != os.path.normcase(q) for _, q in out):
                out.append(("dropbox", p))
    return out


def _gdrive(drives) -> list[tuple[str, str]]:
    out = []
    for root in drives:
        for name in _GDRIVE_NAMES:
            p = os.path.join(root, name)
            if os.path.isdir(p):
                out.append(("gdrive_desktop", p))
    return out


def _letters() -> list[str]:
    return [f"{c}:\\" for c in string.ascii_uppercase[3:] if os.path.exists(f"{c}:\\")]


def _mac(top: str) -> list[tuple[str, str]]:
    """En Mac cada nube cuelga de `~/Library/CloudStorage` con su nombre y la cuenta: «GoogleDrive-ana@…», «OneDrive-Personal», «Dropbox»."""
    out = []
    for n in sorted(os.listdir(top)) if os.path.isdir(top) else []:
        p = os.path.join(top, n)
        kind = n.split("-")[0].lower()
        if not os.path.isdir(p):
            continue
        if kind == "googledrive":
            out += _gdrive([p]) or [("gdrive_desktop", p)]
        elif kind in ("onedrive", "dropbox"):
            out.append((kind, p))
    return out


def detect(env=None, drives=None) -> list[dict]:
    """[{client, label, root}] de las carpetas sincronizadas que hay en este equipo (solo lee)."""
    env = os.environ if env is None else env
    found = _gdrive(_letters() if drives is None else drives) + _onedrive(env) + _dropbox(env)
    if sys.platform == "darwin" and env is os.environ:
        found += _mac(os.path.expanduser("~/Library/CloudStorage"))
    return [{"client": c, "label": f"{CLIENTS[c]} · {os.path.basename(p.rstrip(os.sep)) or p}", "root": p}
            for c, p in found]
