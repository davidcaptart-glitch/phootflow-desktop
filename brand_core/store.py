"""Marcas en disco (sin Qt): `%APPDATA%\\PhootFlow\\marcas\\` con el almacén común de los workspaces.

    marcas/proyectos/<id>/proyecto.pfbrand   la marca (escritura atómica; autoguardado aparte)
    marcas/versiones/<id>/…                   versiones (como mucho una cada 5 min al guardar, hasta 40)
    marcas/papelera/<id>-<fecha>/             marcas borradas (se pueden recuperar)
    marcas/migracion.json                     lo ya migrado del kit de Graphics y de la biblioteca de Flow

`save` sube la revisión de la marca (`model.touch`) salvo que se pida lo contrario.
`load` devuelve la marca **efectiva** (con lo heredado de su madre, `brand_core.family`); `save` guarda solo lo
suyo (`family.own`) y devuelve otra vez la efectiva. `load_raw` = el archivo tal cual.
"""
from __future__ import annotations

import os

from brand_core import family as BF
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


def load_raw(cfg: str, bid: str) -> dict | None:
    """La marca como está en el archivo (sin herencia) o None si no está (o no se puede leer)."""
    if not exists(cfg, bid):
        return None
    try:
        return STORE.load(cfg, bid)
    except (OSError, ValueError):
        return None


def effective(cfg: str, b: dict) -> dict:
    return BF.effective(b, lambda i: load_raw(cfg, i))


def load(cfg: str, bid: str) -> dict | None:
    """La marca efectiva (con lo que hereda de su madre) o None si no está (o no se puede leer)."""
    b = load_raw(cfg, bid)
    return effective(cfg, b) if b is not None else None


def load_all(cfg: str) -> list[dict]:
    out = []
    for r in list_brands(cfg):
        b = load(cfg, r["id"])
        if b is not None:
            out.append(b)
    return out


def save(cfg: str, b: dict, bump: bool = True, version: bool = True) -> dict:
    """Guarda lo propio de la marca (lo heredado sin tocar no se copia) y devuelve la marca efectiva."""
    if any(k in b for k in BF.PRIVATE):
        b = BF.own(b, load_raw(cfg, b.get("id", "")))
    if b.get("parent") and BF.would_cycle(b.get("id", ""), b["parent"], lambda i: load_raw(cfg, i)):
        raise ValueError("Esa marca madre haría un círculo (una marca no puede depender de sí misma).")
    b = BM.normalize(b)
    if bump and exists(cfg, b["id"]):
        BM.touch(b)
    STORE.save(cfg, b, version=version)
    return effective(cfg, b)


def create(cfg: str, name: str, **kw) -> dict:
    """Marca nueva. Con `parent` y sin `inherit`, hereda todo de la madre (luego se va quitando)."""
    if kw.get("parent") and "inherit" not in kw:
        kw["inherit"] = list(BM.INHERIT)
    b = BM.new_brand(name, **kw)
    STORE.save(cfg, b)
    return effective(cfg, b)


def duplicate(cfg: str, b: dict, name: str | None = None) -> dict:
    def clean(d):
        d.update(revision=1, status="draft", guidelines=[], applications=[], portal={})   # los enlaces son de la otra
    raw = BF.own(b, load_raw(cfg, b.get("id", ""))) if any(k in b for k in BF.PRIVATE) else b
    return effective(cfg, STORE.duplicate(cfg, raw, name, clean=clean))


def delete(cfg: str, bid: str) -> str:
    """A la papelera de marcas (nunca se borra directamente). Las submarcas pasan a ser principales y se quedan
    con una copia de lo que heredaban (no pierden colores, fuentes ni logos)."""
    for r in list_brands(cfg):
        if r.get("parent") == bid:
            child = load(cfg, r["id"])
            if child is not None:
                child = BF.own(dict(child, inherit=[]), None)
                child.update(parent="", relation="", inherit=[])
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


def for_others(b: dict) -> dict:
    """La marca para un archivo que sale del equipo: sin los enlaces de Drive, ni los paquetes (dicen qué no se pudo
    compartir y por qué), ni las rutas de sus diseños y manuales."""
    return dict(BF.strip(b), portal={}, guidelines=[], applications=[])


def children(cfg: str, bid: str) -> list[dict]:
    return [r for r in list_brands(cfg) if r.get("parent") == bid]
