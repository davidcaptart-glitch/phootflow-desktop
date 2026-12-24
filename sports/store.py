"""Clubes de SPORTS STUDIO en disco (sin Qt), con el almacén común de los workspaces. Un archivo por club:

    %APPDATA%\\PhootFlow\\sports\\proyectos\\<id>\\proyecto.pfsports   el club
    %APPDATA%\\PhootFlow\\sports\\versiones\\<id>\\<fecha>.pfsports     versiones
    %APPDATA%\\PhootFlow\\sports\\papelera\\<id>-<fecha>\\             clubes eliminados (se pueden recuperar)

`export_copy` escribe el club en cualquier carpeta para llevarlo a otro PC; allí se abre con doble clic o
«Abrir un archivo de club» (`import_file`: nunca pisa otro club). Las fotos no están aquí: viven en las carpetas de
sesión de Events enlazadas a cada evento.
"""
from __future__ import annotations

import os

import flow_store as FS
import sports.model as SM
from workspaces.project_store import AUTOSAVE, ProjectStore  # noqa: F401

STORE = ProjectStore("sports", SM.EXT, SM.normalize, new_id=lambda: SM.new_id("sc"), summary=SM.summary)


def export_copy(doc: dict, path: str) -> str:
    """Copia del club en `path` (se añade la extensión si falta). No toca el de la biblioteca."""
    if not path.lower().endswith(SM.EXT):
        path += SM.EXT
    FS._write_json(os.path.abspath(path), SM.normalize(doc), compact=False)
    return path


def delete(cfg: str, pid: str) -> str:
    """El club a la papelera; sus referencias de caras (cifradas, fuera del club) y las propuestas por cara de sus
    sesiones se borran del todo."""
    import sports.faces as SF
    SF.forget_club(cfg, pid)
    try:
        SF._purge_suggestions(STORE.load(cfg, pid), set())
    except (OSError, ValueError):            # club ilegible: a la papelera igual
        pass
    return STORE.delete(cfg, pid)


def expire_faces(cfg: str, today=None) -> int:
    """Al abrir SPORTS: en **todos** los clubes, no solo en el que se abre, borra las caras de las temporadas
    acabadas. Devuelve de cuántos clubes se borró algo."""
    import sports.faces as SF
    d = os.path.join(cfg, "sports", "caras")
    n = 0
    for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if f.startswith("grupos_") or not f.endswith(".bin"):
            continue
        pid = f[:-4]
        if not os.path.exists(STORE.path_of(cfg, pid)):
            SF.forget_club(cfg, pid)
            n += 1
            continue
        try:
            doc = STORE.load(cfg, pid)
            pending = STORE.recovery(cfg, pid) is not None      # cambios por recuperar: no se pisan
            if SF.sync(cfg, doc, today)["refs"]:
                n += 1
                if not pending:
                    STORE.save(cfg, doc, version=False)
        except (OSError, ValueError):        # de una versión más nueva, o dañado: se mira al abrirlo
            continue
    return n


def duplicate(cfg: str, doc: dict) -> dict:
    """Otro club con la misma estructura (temporadas, equipos, ficha) y sin deportistas, eventos ni registro: los
    consentimientos son de las personas de este. Las referencias de caras no se copian
    (viven aparte, `sports.faces`). Las temporadas nuevas van dentro del mismo club, no en una copia."""
    return STORE.duplicate(cfg, doc, clean=lambda d: d.update(athletes=[], events=[], log=[], galleries=[],
                                                              orders=[],
                                                              privacy=dict(d["privacy"], no_faces=[])))
