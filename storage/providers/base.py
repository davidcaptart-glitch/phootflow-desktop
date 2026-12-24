"""Interfaz común de los proveedores de almacenamiento (sin Qt).

Un proveedor es una cuenta con una raíz: el disco local, una carpeta que sincroniza otra aplicación (Google Drive
para escritorio, OneDrive, Dropbox) y, desde la etapa S3, Google Drive por su API. Las rutas del proveedor son
**relativas a su raíz y con «/»** («Clientes/Ana/Entrega/DSC1.jpg»); nunca pueden salir de la raíz (`clean_path`).

Reglas comunes (docs/PHOOTFLOW_STORAGE_COLLABORATION_ARCHITECTURE.md §2.8):
- `write_from(..., overwrite=False)` nunca pisa en silencio: si el destino existe con **otro** contenido lanza
  `Conflict`; con el mismo contenido no hace nada. Pisar se pide de forma explícita (`overwrite=True`).
- Borrar es `trash` (recuperable). `delete` (para siempre) solo existe si el proveedor lo declara en `caps`.
- Lo que un proveedor no sabe hacer lanza `Unsupported` y no figura en `caps`.
"""
from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass, field

CAPS = ("read", "write", "mkdir", "move", "trash", "delete", "quota", "versions", "changes", "share", "local_path")


class ProviderError(RuntimeError):
    pass


class NotFound(ProviderError):
    pass


class Conflict(ProviderError):
    """El destino existe con otro contenido: el usuario tiene que elegir qué hacer."""

    def __init__(self, path: str, msg: str = ""):
        super().__init__(msg or f"Ya existe otro archivo en «{path}»")
        self.path = path


class Unsupported(ProviderError):
    pass


class PathError(ProviderError):
    pass


@dataclass
class Entry:
    path: str                  # relativa a la raíz, con «/» («» = la raíz)
    name: str
    is_dir: bool
    size: int = -1
    mtime: float = 0.0
    remote_id: str = ""        # id del proveedor (Drive); en disco, vacío
    cloud_only: bool = False   # marcador de posición de OneDrive/Drive/Dropbox: el contenido no está en el equipo


@dataclass
class Quota:
    total: int | None          # bytes; None = sin límite conocido
    used: int | None
    free: int | None


@dataclass
class Account:
    """Lo que se guarda de una cuenta en almacenamiento.json (sin secretos: los tokens van en el almacén del
    sistema, decisión D-06)."""
    id: str
    provider: str
    label: str = ""
    root: str = ""             # local / sincronizada: carpeta del disco; Drive: id de la carpeta raíz
    extra: dict = field(default_factory=dict)


_BAD = re.compile(r'[<>:"|?*\x00-\x1f]')


def clean_path(path: str) -> str:
    """Ruta relativa segura con «/». Rechaza absolutas, unidades, «..» y caracteres que Windows no admite."""
    p = (path or "").replace("\\", "/")
    if p.startswith("/") or re.match(r"^[A-Za-z]:", p):
        raise PathError(f"La ruta tiene que ser relativa: {path}")
    parts = []
    for part in p.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            raise PathError(f"La ruta no puede salir de la raíz: {path}")
        if _BAD.search(part) or part.endswith((" ", ".")):
            raise PathError(f"Nombre no válido en Windows: «{part}»")
        parts.append(part)
    return "/".join(parts)


def join(*parts: str) -> str:
    return clean_path(posixpath.join(*[clean_path(p) for p in parts if p]))


class StorageProvider:
    """Base: cada proveedor declara `kind` y `caps` y sobrescribe lo que sabe hacer."""
    kind = ""
    caps: frozenset = frozenset()

    def __init__(self, account: Account):
        self.account = account

    def can(self, cap: str) -> bool:
        return cap in self.caps

    def _no(self, what: str):
        raise Unsupported(f"{self.kind}: no se puede {what}")

    # lectura
    def stat(self, path: str) -> Entry | None:
        self._no("consultar archivos")

    def list(self, path: str = "") -> list[Entry]:
        self._no("explorar carpetas")

    def read_to(self, path: str, local_path: str, progress=None) -> str:
        self._no("leer archivos")

    def thumbnail(self, path: str) -> bytes | None:
        """La miniatura que da el proveedor (o None: no todos la dan)."""
        return None

    def local_path(self, path: str) -> str | None:
        """Ruta del disco donde ya está el archivo (local y sincronizada), sin copiar. None si no aplica."""
        return None

    # escritura
    def mkdir(self, path: str) -> Entry:
        self._no("crear carpetas")

    def write_from(self, local_path: str, path: str, overwrite: bool = False, progress=None) -> Entry:
        self._no("guardar archivos")

    def move(self, src: str, dst: str) -> Entry:
        self._no("mover")

    def rename(self, path: str, new_name: str) -> Entry:
        parent = posixpath.dirname(clean_path(path))
        return self.move(path, join(parent, new_name))

    def trash(self, path: str) -> None:
        self._no("mandar a la papelera")

    def delete(self, path: str) -> None:
        self._no("borrar para siempre")

    # información
    def quota(self) -> Quota | None:
        return None

    def versions(self, path: str) -> list[dict]:
        return []

    def md5(self, path: str) -> str | None:
        """MD5 del contenido tal como lo guarda el proveedor (para comprobar una copia antes de liberar espacio).
        None si no lo sabe o no existe."""
        return None

    def describe(self) -> dict:
        return {"id": self.account.id, "provider": self.kind, "label": self.account.label,
                "root": self.account.root, "caps": sorted(self.caps)}
