"""Campaña en varias medidas (FLOW, sin Qt): un cartel de origen → un documento propio por medida.

`make_size(origen, producto, w_mm, h_mm, ruta_origen)` copia el documento entero (recursos, estilos, artículos,
marca, maestras) y recoloca cada página a la medida nueva con el «Cambiar tamaño» de Graphics (`G.reflow`: escala
con el lado menor y conserva lo pegado a los bordes); las capas técnicas no pasan (son de su medida). La medida
recuerda su origen en `spec(doc)["campaign"]` = {source, source_path, sig, made}; el origen apunta sus medidas en
`spec(origen)["campaign_sizes"]`. Nada se rehace solo: `state` dice si el origen cambió desde que se hizo
(«current» / «outdated» / «missing») y quien lo usa avisa.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import time

import flow_model as FM
import graphics_engine as G
import production as PR


def artwork_sig(doc: dict) -> str:
    """Huella del contenido (páginas sin capas técnicas, maestras, recursos, artículos y estilos): no cambia con
    la medida, el perfil ni el guardado."""
    pages = [{"bg": pg.get("bg"), "master": pg.get("master"),
              "elements": [e for e in pg.get("elements", []) if not e.get("tech")]} for pg in doc.get("pages", [])]
    body = {"pages": pages, "masters": doc.get("masters", []), "assets": sorted((doc.get("assets") or {}).keys()),
            "stories": doc.get("stories", {}), "styles": doc.get("styles", {})}
    raw = json.dumps(body, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:20]


def _reflow(elements: list, w0: float, h0: float, W: float, H: float) -> list:
    els = [e for e in elements if not e.get("tech")]
    tmp = {"w": w0, "h": h0, "pages": [{"elements": els, "bg": "#FFFFFF"}], "page": 0, "elements": els,
           "bg": "#FFFFFF"}
    G.reflow(tmp, W, H)
    return tmp["elements"]


def make_size(src: dict, product: str, w_mm: float | None = None, h_mm: float | None = None,
              source_path: str = "", name: str = "") -> dict:
    """Documento nuevo con el contenido de `src` a la medida de `product` (o `w_mm`×`h_mm` si es orientativa)."""
    tgt = PR.new_print_document(product, w_mm=w_mm, h_mm=h_mm,
                                scale=10.0 if PR.product(product)[0] == "Gran formato" or
                                max(w_mm or 0, h_mm or 0) > PR.LARGE_MM else 1.0)
    W, H = tgt["w"], tgt["h"]
    doc = copy.deepcopy(src)
    for pg in doc.get("pages", []):
        w0, h0 = FM.page_size(src, pg)
        pg["elements"] = _reflow(pg.get("elements", []), w0, h0, W, H)
        pg.pop("w", None)
        pg.pop("h", None)
    for m in doc.get("masters", []):
        m["elements"] = _reflow(m.get("elements", []), src["w"], src["h"], W, H)
    sp = dict(tgt["production"])
    for k in ("profile", "icc", "view_m", "mirror", "extend_bleed"):
        if k in PR.spec(src):
            sp[k] = PR.spec(src)[k]
    sp.pop("campaign_sizes", None)
    sp["campaign"] = {"source": src.get("id"), "source_path": source_path, "sig": artwork_sig(src),
                      "made": time.strftime("%Y-%m-%d %H:%M"), "source_name": src.get("name", "")}
    lay = dict(doc.get("layout", {}))
    lay.update(bleed=tgt["layout"]["bleed"], margins=tgt["layout"]["margins"], spreads=False)
    doc.update(id=tgt["id"], name=name or f"{src.get('name') or 'Campaña'} · {product}", w=W, h=H,
               created=tgt.get("created"), modified=tgt.get("modified"), layout=lay, production=sp)
    doc.pop("shares", None)
    return doc


def note_size(src: dict, size_doc: dict, path: str) -> None:
    """El origen apunta la medida (sin repetir ruta)."""
    lst = [r for r in PR.spec(src).get("campaign_sizes", []) if r.get("path") != path]
    lst.append({"id": size_doc["id"], "path": path, "name": size_doc.get("name", ""),
                "product": PR.spec(size_doc).get("product", "")})
    PR.spec(src)["campaign_sizes"] = lst


def state(doc: dict, read=None) -> dict:
    """{"kind": "none"|"current"|"outdated"|"missing", "source_path", "source_name", "made"} de una medida."""
    c = PR.spec(doc).get("campaign")
    if not c:
        return {"kind": "none"}
    out = {"source_path": c.get("source_path", ""), "source_name": c.get("source_name", ""),
           "made": c.get("made", "")}
    path = c.get("source_path") or ""
    if not path or not os.path.exists(path):
        return dict(out, kind="missing")
    try:
        if read is None:
            import flow_store as FS
            read = FS.read
        src = read(path)
    except (OSError, ValueError):
        return dict(out, kind="missing")
    return dict(out, kind="current" if artwork_sig(src) == c.get("sig") else "outdated")


def message(st: dict) -> str:
    k = st.get("kind")
    if k == "outdated":
        return (f"⚠ El cartel de origen «{st.get('source_name', '')}» ha cambiado desde que se hizo esta medida "
                f"({st.get('made', '')}). No se rehace sola: ábrelo y vuelve a hacer la medida, o cámbiala aquí.")
    if k == "missing":
        return f"No se encuentra el cartel de origen «{st.get('source_name', '')}»."
    if k == "current":
        return f"Medida de la campaña «{st.get('source_name', '')}», al día con el origen."
    return ""
