"""Lo privado y lo que nunca sale (D-436, D-348; sin Qt).

- Los proyectos de CELEBRATION, SPORTS y PORTRAIT (y sus carpetas `privado/`, con los consentimientos firmados) suben
  a la nube de la persona en `PhootFlow/Privado/<espacio>/`, una carpeta que nunca se comparte por enlace: `guard`
  lo impide en `drive.Drive.share_link`/`share_with` (ni ella, ni nada de dentro, ni la carpeta «PhootFlow» que la
  contiene). Con el interruptor (`storage.setup.set_personal_cloud`) se quedan solo en el equipo.
- Los datos de caras (`is_face_data`: carpetas «caras», `personas.json`, `conocidas.json`) no salen nunca, ni a la
  nube ni al disco externo; al recuperar una copia se vuelven a calcular.
- El cuerpo de una persona (`is_body_data`: escaneos de rostro, antebrazo y TATTOO, la ficha de piel de cada cliente y los cuerpos guardados)
  tampoco sale: ni nube, ni carpeta sincronizada, ni disco, ni enlace, aunque vaya cifrado (D-305, D-533). El proyecto sí viaja, sin él.
  `keep_here` es la última puerta: la llaman los proveedores y Drive justo antes de escribir.
"""
from __future__ import annotations

import os
import re

PRIVATE = "Privado"
ROOT = "PhootFlow"
FACE_DIRS = ("caras",)
FACE_FILES = ("personas.json", "conocidas.json")
FACES_WHY = "Son datos de caras: no salen de este equipo; se vuelven a calcular al recuperar"


def is_face_data(path: str) -> bool:
    parts = [x.lower() for x in path.replace("\\", "/").split("/") if x]
    return bool(parts) and (parts[-1] in FACE_FILES or any(x in FACE_DIRS for x in parts[:-1]))


BODY_WHY = "Es el cuerpo de una persona: se queda en este equipo"
_BODY = re.compile(r"(?:^|/)(?:\.piel/|escaneo_trabajo/|escaneos/privado/|tattoo/(?:proyectos|papelera)/[^/]+/privado/"
                   r"|cuerpos/(?:quitados/)?c[0-9a-f]{12}\.json(?:\.tmp)?$|[^/]+\.sellado(?:\.tmp)?$|clave\.bin(?:\.tmp)?$)")


def is_body_data(path: str) -> bool:
    """Vale con la ruta de aquí, la relativa a su proyecto y la de la nube."""
    return bool(_BODY.search((path or "").replace("\\", "/").lower()))


def keep_here(path: str) -> None:
    if is_body_data(path):
        raise PrivateFolder(BODY_WHY)


def project_for(module: str) -> str:
    """El «proyecto» de la estructura de la nube de un espacio personal: `Privado/<espacio>`."""
    return f"{PRIVATE}/{module}"


def remote_is_private(remote_path: str) -> bool:
    parts = [x for x in (remote_path or "").replace("\\", "/").split("/") if x]
    return len(parts) >= 2 and parts[0] == ROOT and parts[1] == PRIVATE


def extra_files(project_file: str) -> list[str]:
    """Lo de `privado/` junto al proyecto de un espacio personal (consentimientos), sin datos de caras."""
    d = os.path.join(os.path.dirname(os.path.abspath(project_file)), "privado")
    out = []
    for r, dirs, files in os.walk(d):
        dirs[:] = [x for x in dirs if x.lower() not in FACE_DIRS and not x.startswith(".")]
        out += [os.path.join(r, f) for f in files if not is_face_data(os.path.join(r, f)) and not is_body_data(os.path.join(r, f))]
    return sorted(out)


class PrivateFolder(PermissionError):
    pass


def guard(drive, file_id: str, depth: int = 16) -> None:
    """Lanza `PrivateFolder` si compartir `file_id` dejaría ver lo privado: es «PhootFlow/Privado», está dentro, o
    es la carpeta «PhootFlow» o la raíz de Drive (que la contienen). Sin poder mirarlo, no se comparte."""
    if file_id in ("root", ""):
        raise PrivateFolder("No se comparte la raíz de tu nube")
    try:
        chain, cur = [], file_id
        for _ in range(depth):
            m = drive.metadata(cur)
            chain.append(m)
            ps = m.get("parents") or []
            if not ps:
                break
            cur = ps[0]
    except PrivateFolder:
        raise
    except Exception as e:  # noqa: BLE001
        raise PrivateFolder("No se ha podido comprobar que no contiene la carpeta privada") from e
    names = [m.get("name") for m in chain]
    for i, n in enumerate(names):
        if n == PRIVATE and i + 1 < len(names) and names[i + 1] == ROOT:
            raise PrivateFolder("Es la carpeta privada de PhootFlow, o está dentro: no se comparte por enlace")
    if names and names[0] == ROOT and chain[0].get("mimeType", "").endswith("folder") and _has_private(drive, file_id):
        raise PrivateFolder("Esa carpeta contiene la carpeta privada de PhootFlow: no se comparte por enlace")


def _has_private(drive, folder_id: str) -> bool:
    try:
        return bool(drive.children(folder_id, PRIVATE))
    except Exception:  # noqa: BLE001 - sin poder mirarlo, se supone que sí
        return True
