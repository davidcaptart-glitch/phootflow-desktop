"""Registro de usos de una marca (BRAND STUDIO fase 3, sin Qt): qué documentos de PhootFlow la usan y cuáles se han
quedado atrás. Solo lee: nunca reaplica nada.

Un documento usa la marca si guarda su referencia (`doc["brand"] = model.ref`): diseños de Graphics (los que tomaron
la marca, las aplicaciones de marca) y documentos de Flow (los que aplicaron la marca y los manuales). Vector y los
demás entornos todavía no la guardan.
"""
from __future__ import annotations

import os

import graphics_engine as G
from brand_core import applications as BA
from brand_core import model as BM

MODULES = {"graphics": "Graphics", "flow": "Flow"}


def _graphics(cfg: str) -> list[tuple[str, dict]]:
    try:
        return G.list_designs(G.designs_dir(cfg))
    except OSError:
        return []


def _flow(cfg: str) -> list[tuple[str, dict]]:
    try:
        import flow_store as FS
        return FS.list_documents(cfg)
    except (ImportError, OSError, ValueError):
        return []


def uses(cfg: str, b: dict) -> list[dict]:
    """[{module, path, name, kind (application/manual/document), app (id de la aplicación o ""), stale (partes
    cambiadas)}] de los documentos que usan la marca, los desactualizados primero."""
    apps = {os.path.normcase(os.path.abspath((g.get("target") or {}).get("path", ""))): g["id"]
            for g in BA.entries(b) if (g.get("target") or {}).get("path")}
    done = BA.superseded(b)
    out = []
    for module, docs in (("graphics", _graphics(cfg)), ("flow", _flow(cfg))):
        for path, d in docs:
            r = (d or {}).get("brand") or {}
            if not isinstance(r, dict) or r.get("id") != b["id"]:
                continue
            app = apps.get(os.path.normcase(os.path.abspath(path)), "")
            stale = [] if app and app in done else BA.outdated(d, b) if module == "graphics" else BM.stale(r, b)
            kind = "application" if app else "manual" if d.get("brand_manual") else "document"
            out.append({"module": module, "path": path, "name": d.get("name") or os.path.basename(path),
                        "kind": kind, "app": app, "stale": stale})
    return sorted(out, key=lambda u: (not u["stale"], u["module"], u["name"].lower()))


def summary(cfg: str, b: dict, limit: int = 12) -> str:
    """Texto para el panel: dónde se usa la marca y qué se ha quedado atrás."""
    us = uses(cfg, b)
    if not us:
        return "Ningún diseño de Graphics ni documento de Flow usa esta marca todavía."
    by = {}
    for u in us:
        by.setdefault(u["module"], []).append(u)
    lines = [f"{MODULES[m]}: {len(v)} documento{'s' if len(v) != 1 else ''}" for m, v in by.items()]
    late = [u for u in us if u["stale"]]
    s = " · ".join(lines) + "."
    if late:
        s += ("\nSe han quedado atrás: " + "; ".join(
            f"{u['name']} ({', '.join(BA.AREAS.get(p, p) for p in u['stale'])})" for u in late[:limit])
              + (" …" if len(late) > limit else "")
              + ". Nada se cambia solo: actualiza las aplicaciones desde «Aplicaciones» o reaplica la marca en su "
                "módulo.")
    return s
