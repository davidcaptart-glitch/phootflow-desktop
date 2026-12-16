"""Logotipos de la marca (sin Qt): documentos nuevos de Vector y variantes de color derivadas.

Un logotipo es un documento de Vector (`.pfvector`) o cualquier recurso de la biblioteca (SVG, PNG…). Las variantes
monocromática, negativa y positiva se **proponen** como un documento de Vector nuevo junto al original (el original
no se toca nunca): todos los rellenos y trazos pasan a un solo color, conservando la transparencia; los degradados
pasan a color plano. Las imágenes incrustadas no se pueden recolorear y se cuentan en el informe.
"""
from __future__ import annotations

import os
import re

from brand_core import color as C

DERIVED = {"monocromo": "Monocromático", "negativo": "Negativo (blanco)", "positivo": "Positivo (negro)"}


def logos_dir(cfg: str, brand: dict) -> str:
    """Carpeta de los logotipos que se crean desde BRAND STUDIO: `vectores\\marcas\\<marca>` (Vector los ve)."""
    base = re.sub(r"[^\w\- ]+", "", brand.get("name", ""), flags=re.UNICODE).strip() or brand["id"]
    d = os.path.join(cfg, "vectores", "marcas", base)
    os.makedirs(d, exist_ok=True)
    return d


def _unique(path: str) -> str:
    root, ext = os.path.splitext(path)
    n = 2
    while os.path.exists(path):
        path, n = f"{root} {n}{ext}", n + 1
    return path


def new_logo_document(cfg: str, brand: dict, name: str = "Logotipo", w: float = 1000, h: float = 600) -> str:
    """Documento de Vector vacío para dibujar un logotipo, con los colores de la marca en sus muestras."""
    import vector_model as VM
    from brand_core import model as BM
    name = (name or "Logotipo").strip()[:80]
    doc = VM.new_document(w, h, name)
    doc["artboards"][0]["name"] = name
    doc["swatches"] = BM.palette(brand)[:32]
    base = re.sub(r"[^\w\- ]+", "", name, flags=re.UNICODE).strip() or "logotipo"
    path = _unique(os.path.join(logos_dir(cfg, brand), base + VM.EXT))
    VM.save(doc, path)
    return path


def _solid(v, target: str):
    """Un relleno o trazo pasado a `target` (con el alfa que tenía). None sigue siendo None."""
    if v is None or v == "":
        return v
    if isinstance(v, dict):   # degradado: el alfa medio de sus paradas
        stops = v.get("stops") or []
        al = [int(s["c"][7:9], 16) if isinstance(s.get("c"), str) and len(s["c"]) == 9 else 255 for s in stops]
        a = round(sum(al) / len(al)) if al else 255
        return target if a >= 255 else f"{target}{a:02X}"
    if isinstance(v, str) and C.norm_hex(v):
        alpha = v.lstrip("#")[6:8]
        if alpha.upper() == "00":
            return v              # transparente: sigue sin verse
        return target + alpha.upper() if alpha and alpha.upper() != "FF" else target
    return v


def recolor_document(doc: dict, target: str) -> dict:
    """Todos los rellenos y trazos del documento de Vector a `target`. Devuelve {"recolored", "images"}."""
    import vector_model as VM
    target = C.norm_hex(target) or "#000000"
    rep = {"recolored": 0, "images": 0}
    for n, _, _ in VM.walk(doc["root"]):
        if n.get("type") == "image":
            rep["images"] += 1
            continue
        st = n.get("style")
        if not isinstance(st, dict):
            continue
        for k in ("fill", "stroke"):
            if k in st:
                new = _solid(st[k], target)
                if new != st[k]:
                    st[k] = new
                    rep["recolored"] += 1
    doc["swatches"] = [target] + [c for c in doc.get("swatches", []) if c != target]
    return rep


def derive_variant(src: str, kind: str, color: str = "") -> tuple[str, dict]:
    """Variante de color de un logotipo de Vector en un archivo nuevo junto al original. `kind` en DERIVED;
    `color` solo para el monocromático (por defecto, negro). Devuelve (ruta, informe)."""
    import vector_model as VM
    if kind not in DERIVED:
        raise ValueError(f"Variante desconocida: {kind}")
    if not src.lower().endswith(VM.EXT):
        raise ValueError("Solo se derivan variantes de logotipos hechos en Vector (.pfvector).")
    doc = VM.load(src)
    target = {"negativo": "#FFFFFF", "positivo": "#000000"}.get(kind) or C.norm_hex(color) or "#000000"
    rep = recolor_document(doc, target)
    base = os.path.splitext(os.path.basename(src))[0]
    doc["name"] = f"{doc.get('name') or base} · {DERIVED[kind].split(' (')[0]}"
    path = _unique(os.path.join(os.path.dirname(src), f"{base} - {kind}{VM.EXT}"))
    VM.save(doc, path)
    return path, rep
