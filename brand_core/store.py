"""Marcas en disco (sin Qt): `%APPDATA%\\PhootFlow\\marcas\\` con el almacén común de los workspaces.

    marcas/proyectos/<id>/proyecto.pfbrand   la marca (escritura atómica; autoguardado aparte)
    marcas/versiones/<id>/…                   versiones (como mucho una cada 5 min al guardar, hasta 40)
    marcas/papelera/<id>-<fecha>/             marcas borradas (se pueden recuperar)
    marcas/migracion.json                     lo ya migrado del kit de Graphics y de la biblioteca de Flow

`save` sube la revisión de la marca (`model.touch`) salvo que se pida lo contrario.
"""
from __future__ import annotations

import os

from brand_core import model as BM
from workspaces.project_store import ProjectStore

ROOT = "marcas"


def _summary(d: dict) -> dict:
    return {"status": d.get("status", "draft"), "parent": d.get("parent", ""), "revision": d.get("revision", 1),
            "colors": BM.palette(d)[:8], "logos": len(d.get("logos") or [])}


STORE = ProjectStore(ROOT, BM.EXT, BM.normalize, BM.new_id, summary=_summary)


def root(cfg: str) -> str:
    return STORE.root(cfg)


def list_brands(cfg: str) -> list[dict]:
    """Resúmenes {id, name, status, parent, revision, colors, logos, modified, path, recovery}."""
    return STORE.list_projects(cfg)


def exists(cfg: str, bid: str) -> bool:
    return bool(bid) and os.path.isfile(STORE.path_of(cfg, bid))


def load(cfg: str, bid: str) -> dict | None:
    """La marca o None si no está (o no se puede leer)."""
    if not exists(cfg, bid):
        return None
    try:
        return STORE.load(cfg, bid)
    except (OSError, ValueError):
        return None


def load_all(cfg: str) -> list[dict]:
    out = []
    for r in list_brands(cfg):
        b = load(cfg, r["id"])
        if b is not None:
            out.append(b)
    return out


def save(cfg: str, b: dict, bump: bool = True, version: bool = True) -> dict:
    b = BM.normalize(b)
    if bump and exists(cfg, b["id"]):
        BM.touch(b)
    STORE.save(cfg, b, version=version)
    return b


def create(cfg: str, name: str, **kw) -> dict:
    b = BM.new_brand(name, **kw)
    STORE.save(cfg, b)
    return b


def duplicate(cfg: str, b: dict, name: str | None = None) -> dict:
    def clean(d):
        d.update(revision=1, status="draft", guidelines=[], applications=[])
    return STORE.duplicate(cfg, b, name, clean=clean)


def delete(cfg: str, bid: str) -> str:
    """A la papelera de marcas (nunca se borra directamente). Las submarcas pasan a ser principales."""
    for r in list_brands(cfg):
        if r.get("parent") == bid:
            child = load(cfg, r["id"])
            if child is not None:
                child.update(parent="", relation="")
                save(cfg, child, bump=False, version=False)
    return STORE.delete(cfg, bid)


def deleted(cfg: str) -> list[dict]:
    return STORE.deleted_projects(cfg)


def restore_deleted(cfg: str, folder: str) -> str:
    return STORE.restore_deleted(cfg, folder)


def versions(cfg: str, bid: str) -> list[dict]:
    return STORE.versions(cfg, bid)


def import_file(cfg: str, path: str) -> dict:
    return STORE.import_file(cfg, path)


def children(cfg: str, bid: str) -> list[dict]:
    return [r for r in list_brands(cfg) if r.get("parent") == bid]
