"""El «kit de marca» de Graphics como vista de una marca de brand_core (sin Qt).

Graphics trabaja con un diccionario plano ({"colors", "palettes", "title_font", "body_font", "logos": [rutas]}).
Ahora ese diccionario sale de la **marca activa** (`diseños\\marca.json` → "active") y lo que se cambia en la
pestaña «Marca» de Graphics se guarda en esa marca, así que Flow, Vector y BRAND STUDIO ven lo mismo. Sin marca
activa, Graphics sigue con su kit de siempre (`graphics_engine.load_brand/save_brand`).
"""
from __future__ import annotations

import os

from brand_core import migrate as MG
from brand_core import model as BM
from brand_core import store as BS


def _raw(cfg: str) -> dict:
    import graphics_engine as G
    return MG._read_json(G.brand_path(cfg))


def active_id(cfg: str) -> str:
    bid = _raw(cfg).get("active", "")
    return bid if BS.exists(cfg, bid) else ""


def set_active(cfg: str, bid: str) -> None:
    import graphics_engine as G
    kit = _raw(cfg)
    kit["active"] = bid or ""
    G.save_brand(cfg, kit)


def active(cfg: str) -> dict | None:
    bid = active_id(cfg)
    return BS.load(cfg, bid) if bid else None


def kit_of(b: dict) -> dict:
    f = BM.fonts_for(b)
    return {"colors": BM.palette(b), "palettes": [dict(p) for p in b.get("palettes") or []],
            "title_font": f["title"], "body_font": f["body"],
            "logos": [p for p in BM.logo_paths(b) if os.path.exists(p)], "brand_id": b["id"], "name": b["name"]}


def load(cfg: str) -> dict:
    """El kit que usa Graphics: el de la marca activa o, si no hay, el de siempre."""
    import graphics_engine as G
    MG.migrate(cfg)
    b = active(cfg)
    return kit_of(b) if b is not None else G.load_brand(cfg)


def update_brand(b: dict, kit: dict) -> dict:
    """Lleva a la marca lo que se tocó en el kit, conservando nombres, papeles y fichas de lo que ya estaba."""
    import flow_assets as FA
    have = {c["hex"]: c for c in b.get("colors") or []}
    cols = []
    for h in dict.fromkeys(x for x in (BM.C.norm_hex(c) for c in kit.get("colors") or []) if x):
        cols.append(have.get(h) or BM.new_color(h, "", "primary" if not cols and not have else "secondary"))
    b["colors"] = cols
    b["palettes"] = [dict(p) for p in kit.get("palettes") or []]
    by_path = {os.path.normcase(lg["asset"].get("path", "")): lg for lg in b.get("logos") or []}
    logos, seen = [], set()
    for q in kit.get("logos") or []:
        k = os.path.normcase(q)
        if k in seen:
            continue
        seen.add(k)
        logos.append(by_path.get(k) or BM.new_logo(FA.asset_record(q, "graphics"),
                                                   "principal" if not logos and not by_path else "secundario"))
    # los logos sin archivo (aún no encontrados) no se pierden por guardar desde Graphics
    logos += [lg for k, lg in by_path.items() if k not in seen and not os.path.exists(lg["asset"].get("path", ""))]
    b["logos"] = logos
    return BM.set_fonts(b, kit.get("title_font", ""), kit.get("body_font", ""))


def save(cfg: str, kit: dict) -> dict:
    """Guarda el kit en la marca activa (o en el archivo de siempre si no hay marca activa)."""
    import graphics_engine as G
    b = active(cfg)
    if b is None:
        G.save_brand(cfg, {k: v for k, v in kit.items() if k not in ("brand_id", "name")})
        return kit
    b = BS.save(cfg, update_brand(b, kit))
    return kit_of(b)
