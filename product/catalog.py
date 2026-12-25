"""Catálogo de productos en FLOW (fase 8 en lo que no necesita lámina nueva) y «plantilla a varias» (fase 6). Sin Qt.

- `build(cfg, doc)`: un documento de FLOW (A4, 2 × 2 productos por página) hecho con «Combinar datos»
  (`flow_merge`) sobre `model.products_table`: foto, nombre, referencia y variante. La foto es la principal de la
  tienda si ya está guardada (fondo blanco, `shop`), si no el recorte y si no la foto. Se abre y se retoca en FLOW
  como cualquier documento; rehacerlo crea otro (nunca pisa uno retocado).
- `apply_scene(doc, ajustes, pids)`: la escena de un producto en los demás (su recorte principal), sin tocar los
  que no tienen recorte (se dicen).
Sin ventanas, pero como todo FLOW necesita una QApplication (mide el texto con Qt).
Pendiente (necesita lámina o decisión): comparativas de variantes, galerías y fichas de producto con más datos.
"""
from __future__ import annotations

import os

import product.model as PM
import product.scene as SC
import product.shop as SH
from textos import claro

PER_ROW, PER_COL = 2, 2


def photo_for(doc: dict, p: dict) -> str:
    """La mejor foto para el catálogo: la principal guardada para la tienda, el recorte o la foto."""
    made = [v for v in SH.load_state(doc)["made"].values()
            if v["pid"] == p["id"] and v["role"] == "principal" and os.path.exists(v["path"])]
    if made:
        return sorted(made, key=lambda v: v["store"] != "web")[0]["path"]
    src = SH.sources(doc, p["id"])
    for role in ("principal", "detalle"):
        if role in src:
            return PM.image_path(doc, src[role]["image"])
    return ""


def rows(doc: dict) -> list[dict]:
    out = PM.products_table(doc, lambda p: photo_for(doc, p))
    for r in out:
        if r["Foto"] and not os.path.isfile(r["Foto"]):
            r["Foto"] = ""                      # se dice en los avisos, no sale un hueco roto
    return out


def template(name: str = "Catálogo (combinar datos)") -> dict:
    """La primera celda de 2 × 2 en A4: foto, {{Producto}}, {{SKU}} y {{Variante}}."""
    import flow_model as FM
    import flow_story as ST
    import flow_templates as FTP
    import flow_text as FT
    d = FTP._new(name, "Dossier A4", columns=1)
    x, y, w, h = ST.area(d, 0)
    cw, ch = w / PER_ROW, h / PER_COL
    g = ST.gap(d) / 2
    f = FM.add_frame(d, 0, x + g, y + g, cw - 2 * g, ch * .74, name="Foto")
    f["field"] = "Foto"
    for txt, st, fy in (("{{Producto}}", "subtitulo", .77), ("{{SKU}}  {{Variante}}", "cuerpo", .88)):
        el = FM.add_text(d, 0, txt, "body")
        el.update(x=x + g, y=y + ch * fy, w=cw - 2 * g)
        FT.set_para_style(d, el, st)
    return d


def build(cfg: str, doc: dict, name: str = "") -> tuple[str, list[str]]:
    """Crea el documento de FLOW y lo guarda. Devuelve (ruta, avisos). Sin productos, ValueError."""
    import flow_merge as FMG
    import flow_store as FS
    data = rows(doc)
    if not data:
        raise ValueError("No hay productos para el catálogo.")
    out, warns = FMG.merge(template(), data, doc["folder"], cols=PER_ROW, grid_rows=PER_COL,
                           name=name or f"Catálogo · {doc['name']}")
    missing = [r["Producto"] for r in data if not r["Foto"]]
    if missing:
        warns.append(f"Sin foto: {', '.join(missing)}.")
    return FS.save(cfg, out, version=False), warns


def scene_plan(doc: dict, settings_of: str = "") -> tuple[list[str], list[str]]:
    """Productos con recorte, menos `settings_of`: (sin escena todavía, con la suya, que cambiaría)."""
    new, have = [], []
    for p in doc["products"]:
        src = SH.sources(doc, p["id"]).get("principal")
        if src is not None and p["id"] != settings_of:
            (have if PM.derived(doc, p["id"], src["cutout"]["id"], "scene") else new).append(p["id"])
    return new, have


def apply_scene(doc: dict, settings: dict, pids=None) -> tuple[list[dict], list[str]]:
    """La escena `settings` (sin la proporción ni la colocación de cada uno: las del producto de partida) en el
    recorte principal de cada producto. Devuelve (escenas hechas, «producto: motivo» de los que no)."""
    done, skipped = [], []
    for p in doc["products"]:
        if pids is not None and p["id"] not in pids:
            continue
        src = SH.sources(doc, p["id"]).get("principal")
        if src is None:
            skipped.append(f"{p['name']}: falta el recorte")
            continue
        try:
            done.append(SC.save(doc, p["id"], src["cutout"]["id"], settings))
        except ValueError as e:
            skipped.append(f"{p['name']}: {claro(e)}")
    return done, skipped
