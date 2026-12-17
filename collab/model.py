"""Vocabulario y formas de COLLABORATION (sin Qt ni E/S).

- **Espacio** (`space`): todo lo colaborativo cuelga de uno, anclado a un contexto que ya existe (entidad de LIBRARY,
  proyecto, sesión de Events, documento o una selección suelta). No copia el contexto: lo apunta.
- **Principal**: quien actúa. `owner` = la licencia de este equipo; `member` = cuenta de la organización (Cloud);
  `guest` = invitado con invitación; `link` = quien tenga un enlace abierto (nunca verificado).
- **Share**: lo que sale del equipo. Su contenido es una **lista explícita** de elementos con la versión fijada al
  publicar (D-08); un grant nunca alcanza nada fuera de esa lista.
- **CollabRef**: cómo se nombra cualquier cosa compartida (activo de LIBRARY + archivo y versión del registro de
  Storage, D-15; o una entidad; o una parte de un documento).
"""
from __future__ import annotations

import hashlib
import secrets
import uuid

SPACE_KINDS = {"entity": "Entidad", "project": "Proyecto", "session": "Sesión", "document": "Documento",
               "adhoc": "Selección suelta"}
PRINCIPAL_KINDS = {"owner": "Tú", "member": "Miembro", "guest": "Invitado", "link": "Enlace abierto"}
CHANNELS = {"email": "Correo", "link": "Enlace", "code": "Código"}
PURPOSES = {"view": "Ver", "selection": "Selección", "review": "Revisión", "approval": "Aprobación",
            "delivery": "Entrega", "production": "Producción", "portal": "Portal"}
SCOPE_KINDS = {"asset": "Archivos", "collection": "Colección", "folder": "Carpeta", "project": "Proyecto",
               "entity": "Entidad", "workspace": "Espacio de trabajo"}
TRANSPORTS = {"local": "Sin publicar", "drive": "Google Drive", "cloud": "PhootFlow Cloud"}
REF_KINDS = ("asset", "entity", "collection", "folder", "document", "page", "artboard", "piece", "step")
DOWNLOADS = ("preview", "final", "original")

# Qué se puede bajar por defecto según el propósito (la política del Share manda; nunca originales por defecto).
DEFAULT_DOWNLOAD = {
    "view": {"preview": False, "final": False, "original": False},
    "selection": {"preview": False, "final": False, "original": False},
    "review": {"preview": False, "final": False, "original": False},
    "approval": {"preview": False, "final": False, "original": False},
    "delivery": {"preview": True, "final": True, "original": False},
    "production": {"preview": True, "final": True, "original": True},
    "portal": {"preview": True, "final": False, "original": False},
}

# Registro de actividad: acciones conocidas (otras se admiten, pero estas tienen texto).
ACTIONS = {
    "space.create": "Creó el espacio", "space.archive": "Archivó el espacio", "space.update": "Cambió el espacio",
    "participant.add": "Añadió a una persona", "participant.update": "Cambió los permisos de una persona",
    "participant.revoke": "Quitó el acceso a una persona", "invitation.create": "Invitó",
    "invitation.accept": "Aceptó la invitación", "invitation.revoke": "Anuló una invitación",
    "share.create": "Preparó una compartición", "share.publish": "Publicó", "share.update": "Cambió la compartición",
    "share.revoke": "Dejó de compartir", "grant.set": "Dio permisos", "grant.remove": "Quitó permisos",
}


class CollabError(ValueError):
    """Error con un motivo que se puede enseñar tal cual."""


def new_id(prefix: str = "") -> str:
    """Id opaco de 128 bits (no se puede adivinar ni enumerar)."""
    return prefix + uuid.uuid4().hex


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(("phootflow-collab:" + token).encode("utf-8")).hexdigest()


def email_hash(email: str) -> str:
    return hashlib.sha256(email.strip().lower().encode("utf-8")).hexdigest() if email else ""


def make_ref(kind: str = "asset", asset_id: str = "", file_ref: str = "", version_id: str = "", entity: str = "",
             sub: dict | None = None, env: str = "", name: str = "") -> dict:
    if kind not in REF_KINDS:
        raise CollabError(f"Tipo de referencia desconocido: «{kind}».")
    return {"kind": kind, "asset_id": asset_id, "file_ref": file_ref, "version_id": version_id, "entity": entity,
            "sub": dict(sub or {}), "env": env, "name": name}


def clean_ref(r: dict | None) -> dict:
    """Conserva las claves que no conoce (una versión más nueva puede añadir campos)."""
    r = dict(r or {})
    out = make_ref(r.get("kind") if r.get("kind") in REF_KINDS else "asset", str(r.get("asset_id") or ""),
                   str(r.get("file_ref") or ""), str(r.get("version_id") or ""), str(r.get("entity") or ""),
                   r.get("sub") if isinstance(r.get("sub"), dict) else {}, str(r.get("env") or ""),
                   str(r.get("name") or ""))
    return dict(r, **out)


def ref_key(r: dict) -> str:
    """Clave estable de un elemento dentro de un Share: el archivo lógico (no la ruta, no la versión) + la parte."""
    base = r.get("file_ref") or (f"asset:{r['asset_id']}" if r.get("asset_id") else r.get("entity") or "")
    if not base:
        raise CollabError("La referencia no nombra nada.")
    sub = r.get("sub") or {}
    return base + ("#" + ",".join(f"{k}={sub[k]}" for k in sorted(sub)) if sub else "")


def clean_download(d: dict | None, purpose: str) -> dict:
    base = dict(DEFAULT_DOWNLOAD.get(purpose, DEFAULT_DOWNLOAD["view"]))
    for k in DOWNLOADS:
        if isinstance(d, dict) and k in d:
            base[k] = bool(d[k])
    if base["original"]:
        base["final"] = True
    return base
