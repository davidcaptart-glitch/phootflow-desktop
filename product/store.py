"""Proyectos de PRODUCT STUDIO en disco (sin Qt), con el almacén común de los workspaces (`workspaces.project_store`).

    %APPDATA%\\PhootFlow\\product\\proyectos\\<id>\\proyecto.pfproduct   el proyecto
    %APPDATA%\\PhootFlow\\product\\versiones\\<id>\\                     versiones
    %APPDATA%\\PhootFlow\\product\\papelera\\<id>-<fecha>\\              proyectos eliminados (se pueden recuperar)
    <carpeta de fotos>\\Originales\\<producto>\\                         las fotos importadas (copias); STUDIO y
                                                                        EDITS guardan sus ajustes al lado

Eliminar un proyecto lo lleva a la papelera de PRODUCT STUDIO: la carpeta de fotos no se toca nunca.
"""
from __future__ import annotations

import os

import product.model as PM
from workspaces.project_store import ProjectStore


def _summary(d: dict) -> dict:
    s = PM.summary(d)
    return {"products": s["products"], "images": s["images"], "brand": d["brand"], "client": d["client"],
            "folder": d["folder"]}


STORE = ProjectStore("product", PM.EXT, PM.normalize, lambda: PM.new_id("pp"), summary=_summary)


def create(cfg_dir: str, name: str, folder: str, category: str = "otros", brand: str = "", client: str = "",
           collection: str = "") -> dict:
    """Proyecto nuevo con su carpeta de fotos (se crea si no existe)."""
    if folder:
        os.makedirs(folder, exist_ok=True)
    doc = PM.new_project(name, category, folder)
    doc.update(brand=brand.strip()[:120], client=client.strip()[:120], collection=collection.strip()[:120])
    STORE.save(cfg_dir, doc)
    return doc


def _clean_copy(d: dict) -> None:
    d["outputs"] = []


def duplicate(cfg_dir: str, doc: dict, name: str | None = None) -> dict:
    """Copia del proyecto que comparte la carpeta de fotos (las fotos no se duplican); sin exportaciones."""
    return STORE.duplicate(cfg_dir, doc, name, clean=_clean_copy)
