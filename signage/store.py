"""Proyectos de SIGNAGE STUDIO en disco (sin Qt), con el almacén común de los workspaces.

    %APPDATA%\\PhootFlow\\signage\\proyectos\\<id>\\proyecto.pfsignage   el proyecto
    %APPDATA%\\PhootFlow\\signage\\proyectos\\<id>\\laminas\\            láminas de las variantes (una por cara)
    %APPDATA%\\PhootFlow\\signage\\proyectos\\<id>\\salida\\             lo exportado (fase 7)
    %APPDATA%\\PhootFlow\\signage\\versiones\\<id>\\<fecha>.pfsignage     versiones
    %APPDATA%\\PhootFlow\\signage\\papelera\\<id>-<fecha>\\               proyectos eliminados (se pueden recuperar)
    %APPDATA%\\PhootFlow\\signage\\vehiculos\\<id>\\                      vehículos propios (signage.catalog)
"""
from __future__ import annotations

import os
import shutil

import signage.model as SM
from workspaces.project_store import AUTOSAVE, ProjectStore  # noqa: F401

ART = ".laminas"              # junto a cada versión con nombre, las láminas de ese momento

STORE = ProjectStore("signage", SM.EXT, SM.normalize, new_id=SM.new_id, summary=SM.summary, private=("salida",))


def sheets_dir(cfg_dir: str, pid: str) -> str:
    return os.path.join(STORE.project_dir(cfg_dir, pid), "laminas")


def _copy(src: str, dst: str) -> None:
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("*.copia", "*.dañado", "*.tmp"))


def snapshot(cfg_dir: str, doc: dict, label: str) -> str:
    """Una versión con nombre, con sus láminas: volver a ella trae también el dibujo."""
    path = STORE.snapshot(cfg_dir, doc, label)
    src = sheets_dir(cfg_dir, doc["id"])
    if os.path.isdir(src):
        _copy(src, path + ART)
    return path


def restore_version(cfg_dir: str, pid: str, path: str) -> tuple[dict, bool]:
    """(proyecto de esa versión, ¿han vuelto también sus láminas?). Antes hay que guardar cómo está ahora con `snapshot`."""
    doc = STORE.restore_version(path)
    doc["id"] = pid
    here, old = sheets_dir(cfg_dir, pid), sheets_dir(cfg_dir, pid) + ".antes"
    if not os.path.isdir(path + ART):
        return doc, False
    shutil.rmtree(old, ignore_errors=True)
    if os.path.isdir(here):
        os.rename(here, old)
    try:
        _copy(path + ART, here)
    except OSError:
        shutil.rmtree(here, ignore_errors=True)
        if os.path.isdir(old):
            os.rename(old, here)
        raise
    shutil.rmtree(old, ignore_errors=True)
    return doc, True


def import_file(cfg_dir: str, path: str) -> tuple[dict, bool]:
    """Un proyecto de fuera, con las láminas que tenga al lado. (proyecto, ¿están todas las que dice tener?)"""
    doc = STORE.import_file(cfg_dir, path)
    src, dst = os.path.join(os.path.dirname(os.path.abspath(path)), "laminas"), sheets_dir(cfg_dir, doc["id"])
    if os.path.isdir(src) and not os.path.exists(dst):
        _copy(src, dst)
    return doc, all(os.path.isdir(os.path.join(dst, v["id"])) for v in doc["variants"] if v["sheet"])


def output_dir(cfg_dir: str, pid: str) -> str:
    return os.path.join(STORE.project_dir(cfg_dir, pid), "salida")
