"""La marca fuera de Graphics, Flow y Vector (fase 7 de BRAND, sin IA): FASHION y SIGNAGE leen `brand_core`.

- FASHION: `garment_colorways(g, b)` propone una combinación de color por cada color de la paleta (el tejido de ese
  color y el arte que no es imagen en el color de la paleta que mejor se lee encima). `add_garment_colorways` las
  añade como combinaciones normales de la prenda, sin repetir las que ya tienen ese nombre, y no aplica ninguna: se
  aplican como siempre, una a una. Cada una recuerda la marca (`cw["brand"]`).
- SIGNAGE: un proyecto puede llevar su marca (`doc["brand"]` = id). `stamp(d, b)` apunta en una lámina de Graphics
  qué marca toma (`d["brand"]`), así el panel «Marca» de Graphics la abre con esa marca y avisa si cambia.

Nada de esto cambia la marca ni pisa lo que el usuario ya tenía.
"""
from __future__ import annotations

import copy

from brand_core import color as C
from brand_core import model as BM
from brand_core import panel as BP

PREFIX = "Marca · "


def _name(b: dict, hex_: str) -> str:
    for c in b.get("colors") or []:
        if c["hex"].lower() == hex_.lower()[:7]:
            return c.get("name") or hex_
    return hex_


def best_on(fabric: str, pal: list[str]) -> str:
    """El color de la paleta (o blanco o negro) que mejor se lee sobre el tejido."""
    opts = [c for c in pal if c.lower()[:7] != fabric.lower()[:7]] + ["#FFFFFF", "#111111"]
    return max(opts, key=lambda c: C.contrast(c[:7], fabric[:7]))


def garment_colorways(g: dict, b: dict) -> list[dict]:
    """Propuestas [{"name", "data", "brand"}] con el formato de `fashion_doc.capture_colors`."""
    import fashion_doc as FD
    pal = BM.palette(b)
    base = FD.capture_colors(g)
    out = []
    for fabric in pal:
        d = copy.deepcopy(base)
        d["base"] = fabric[:7]
        d["pieces"] = {}
        ink = best_on(fabric, pal)[:7]
        for lid, keys in d.get("layers", {}).items():
            if "color" in keys:
                keys["color"] = ink
            if "color2" in keys:
                keys["color2"] = best_on(ink, [c for c in pal if c.lower()[:7] != fabric.lower()[:7]])[:7]
            if isinstance(keys.get("colors"), list) and keys["colors"]:
                others = [c[:7] for c in pal if c.lower()[:7] != fabric.lower()[:7]] or [ink]
                keys["colors"] = [others[i % len(others)] for i in range(len(keys["colors"]))]
        out.append({"name": PREFIX + _name(b, fabric), "data": d, "brand": BM.ref(b)})
    return out


def add_garment_colorways(g: dict, b: dict) -> int:
    """Añade a la prenda las combinaciones de la marca que aún no tiene (por nombre). Devuelve cuántas."""
    import fashion_doc as FD
    have = {c["name"] for c in g.get("colorways") or []}
    n = 0
    for p in garment_colorways(g, b):
        if p["name"] in have:
            continue
        g.setdefault("colorways", []).append({"id": FD.new_id(), "name": p["name"], "data": p["data"],
                                              "brand": p["brand"]})
        n += 1
    return n


def stamp(d: dict, b: dict | None) -> dict:
    """La lámina toma la marca (sin cambiar nada de lo que se ve)."""
    if b:
        d["brand"] = BP.doc_ref(b)
    return d
