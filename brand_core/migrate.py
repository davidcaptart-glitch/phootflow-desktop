"""Paso a la marca única (sin Qt). Se hace una vez y no borra nada.

- Marcas de la biblioteca de Flow (`flow\\biblioteca.json` → "brands"): cada una pasa a `.pfbrand` **con su mismo
  id**, así que los documentos de Flow que la nombran (`doc["brand"]["id"]`) la siguen encontrando. La lista antigua
  se queda en la biblioteca, intacta (una versión anterior de PhootFlow la sigue viendo).
- Kit de Graphics (`diseños\\marca.json`): si tiene algo, se crea la marca «Marca de Graphics» y el kit pasa a
  apuntar a ella (`"active"`); sus claves antiguas se quedan en el archivo.
- `marcas\\migracion.json` recuerda lo migrado: volver a llamar no duplica nada, y una marca borrada después no
  vuelve a aparecer.
"""
from __future__ import annotations

import json
import os
import time

from brand_core import model as BM
from brand_core import store as BS


def _marker_path(cfg: str) -> str:
    return os.path.join(BS.root(cfg), "migracion.json")


def _read_json(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def brand_from_kit(kit: dict, name: str = "Marca de Graphics") -> dict:
    """Marca nueva desde el kit de Graphics (colores, paletas con nombre, fuentes y logos por ruta)."""
    import flow_assets as FA
    cols = []
    for n, h in enumerate(dict.fromkeys(x for x in (BM.C.norm_hex(c) for c in kit.get("colors") or []
                                                     if isinstance(c, str)) if x)):
        cols.append(BM.new_color(h, f"Color {n + 1}", "primary" if n == 0 else "secondary"))
    paths = [q for q in (kit.get("logos") or []) + ([kit["logo"]] if kit.get("logo") else [])
             if isinstance(q, str) and os.path.exists(q)]
    logos = [BM.new_logo(FA.asset_record(q, "graphics"), "principal" if i == 0 else "secundario")
             for i, q in enumerate(dict.fromkeys(paths))]
    b = BM.new_brand(kit.get("name") or name, colors=cols, logos=logos, palettes=kit.get("palettes") or [])
    fonts = kit.get("fonts") or {}
    return BM.set_fonts(b, kit.get("title_font") or fonts.get("title", ""),
                        kit.get("body_font") or fonts.get("body", ""))


def kit_has_content(kit: dict) -> bool:
    return bool(kit.get("colors") or kit.get("title_font") or kit.get("body_font") or kit.get("logos")
                or kit.get("palettes"))


def migrate(cfg: str) -> dict:
    """Migra lo que falte. Devuelve {"flow": [ids nuevos], "graphics": id o ""}."""
    import graphics_engine as G
    marker = _read_json(_marker_path(cfg))
    done_flow = marker.setdefault("flow", {})
    out = {"flow": [], "graphics": ""}
    lib = _read_json(os.path.join(cfg, "flow", "biblioteca.json"))
    assets = lib.get("assets") if isinstance(lib.get("assets"), dict) else {}
    for old in lib.get("brands") or []:
        if not isinstance(old, dict) or not old.get("id") or old["id"] in done_flow:
            continue
        if not BS.exists(cfg, old["id"]):
            b = BM.from_legacy(old, assets)
            BS.save(cfg, b, bump=False)
            out["flow"].append(b["id"])
        done_flow[old["id"]] = old["id"]
    kit_path = G.brand_path(cfg)
    kit = _read_json(kit_path)
    if not marker.get("graphics") and not kit.get("active") and kit_has_content(kit):
        b = brand_from_kit(kit)
        BS.save(cfg, b, bump=False)
        kit["active"] = b["id"]
        G.save_brand(cfg, kit)
        out["graphics"] = marker["graphics"] = b["id"]
    elif kit.get("active") and not marker.get("graphics"):
        marker["graphics"] = kit["active"]
    if out["flow"] or out["graphics"] or not os.path.exists(_marker_path(cfg)):
        marker["when"] = time.time()
        from flow_store import _write_json
        _write_json(_marker_path(cfg), marker, compact=False)
    return out
