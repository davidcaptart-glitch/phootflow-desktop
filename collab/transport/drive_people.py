"""Compartir en Google Drive con personas concretas, por correo (sin Qt; común al portal de ENTITY HUB y a proponer
alternativas al cliente, H4).

Las piezas que no dependen de qué se publica (`collab.transport.portal` las usaba dentro; se sacaron aquí sin cambiar
lo que hacen):

- `foreign`: los permisos que no son del dueño ni de los permitidos (por el id que se apuntó al dar acceso o por el
  correo sin mayúsculas ni espacios); «cualquiera» siempre es ajeno. `foreign_on` los pide a Drive.
- `retire_file`: saca un archivo de lo compartido moviéndolo a una carpeta privada, comprueba que ya no lo ve nadie más
  y solo entonces lo manda a la papelera (en Drive la papelera sola no quita el acceso; al mover se vuelven a calcular
  los permisos heredados). Lo que Drive dice que ya no existe (404) cuenta como quitado.
- `unshare`: quita el permiso de una persona (404 = ya estaba quitado).
- `put_file`: sube o pone al día un archivo con `appProperties` (`tag`): si se cortó entre subir y apuntarlo, se
  reconoce y no se duplica; si el apuntado ya no está en Drive, se vuelve a subir.
- `Attempts`: un fallo al retirar no para las demás retiradas; se apuntan y quien llama decide (no subir nada).
- `Blocked`: no se publica porque hay un acceso que no debería estar (`perms`) o algo que no se pudo retirar.
"""
from __future__ import annotations

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".bmp"}


class Blocked(RuntimeError):
    """No se publica: hay un acceso en Drive que no debería estar (`perms` = los permisos ajenos)."""

    def __init__(self, msg: str, perms: list[dict] | None = None):
        super().__init__(msg)
        self.perms = perms or []


def foreign(perms: list[dict], allowed: set[str], ids: set[str] = frozenset()) -> list[dict]:
    """Los permisos que no son del dueño ni de los permitidos, por su id (el que se apuntó al dar acceso) o por su
    correo sin mayúsculas ni espacios. «Cualquiera» siempre es ajeno."""
    allowed = {e.strip().lower() for e in allowed}
    return [p for p in perms if p["role"] != "owner" and p.get("id") not in ids
            and (p["type"] != "user" or (p.get("email") or "").strip().lower() not in allowed)]


def foreign_on(drive, file_id: str, allowed: set[str] = frozenset(), ids: set[str] = frozenset()) -> list[dict]:
    return foreign(drive.permissions(file_id), set(allowed), ids)


def who(perms: list[dict]) -> str:
    """«ana@x.com, anyone» para los mensajes."""
    return ", ".join(p.get("email") or p["type"] for p in perms)


def gone(e: Exception) -> bool:
    """Drive dice que ya no existe (lo borró alguien a mano): lo que se quería quitar ya está quitado."""
    return getattr(e, "code", None) == 404


def retire_file(drive, file_id: str, retired: str, from_folder: str, name: str) -> None:
    """Saca un archivo de lo compartido, comprueba que ya no lo ve nadie más y lo manda a la papelera. `Blocked` si
    sigue compartido; un 404 es que ya no estaba; otro fallo se lanza."""
    try:
        drive.move(file_id, retired, from_folder)
        left = foreign(drive.permissions(file_id), set())
        if left:
            raise Blocked(f"«{name}» sigue compartido tras sacarlo del portal: revísalo en Drive.", left)
        drive.trash(file_id)
    except Blocked:
        raise
    except Exception as e:  # noqa: BLE001 - un 404 es que ya no estaba; lo demás lo decide quien llama
        if not gone(e):
            raise


def unshare(drive, folder: str, perm: str | None) -> None:
    """Quita el permiso `perm` de la carpeta (sin permiso apuntado, o 404, no hay nada que quitar)."""
    if not perm:
        return
    try:
        drive.unshare_user(folder, perm)
    except Exception as e:  # noqa: BLE001
        if not gone(e):
            raise


def put_file(drive, folder: str, path: str, name: str, tag: tuple[str, str], old_id: str | None = None
             ) -> tuple[str, str]:
    """(id en Drive, "updated" | "uploaded"). Con `old_id` sustituye su contenido (mismo archivo, mismo enlace); si ya
    no está, busca uno con la etiqueta `tag` (subido y no apuntado por un corte) o lo sube de nuevo."""
    if old_id:
        try:
            drive.update_content(old_id, path)
            return old_id, "updated"
        except Exception as e:  # noqa: BLE001 - ya no está en Drive: se vuelve a crear
            if not gone(e):
                raise
    found = drive.find_tagged(folder, tag[0], tag[1])
    if found:
        drive.update_content(found[0], path)
        return found[0], "uploaded"
    return drive.upload_tagged(path, folder, {tag[0]: tag[1]}, name=name), "uploaded"


class Attempts:
    """Intentos que no se paran entre sí: `run(qué, fn, *args)`; `failed` = «qué: error» de los que fallaron."""

    def __init__(self):
        self.failed: list[str] = []

    def run(self, what: str, fn, *args) -> bool:
        try:
            fn(*args)
            return True
        except Exception as e:  # noqa: BLE001 - se sigue con lo demás y se dice al final
            self.failed.append(f"{what}: {e}")
            return False
