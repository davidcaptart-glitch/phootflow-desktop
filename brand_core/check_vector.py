"""Coherencia de marca de un dibujo de VECTOR (BRAND STUDIO fase 5, sin Qt): las reglas de `brand_core.check` que
tienen sentido en un dibujo, con las mismas incidencias, niveles y textos.

- colors_only_palette: relleno, trazo y cada parada de los degradados de los nodos visibles (neutros admitidos si
  la regla lo dice).
- fonts_only_brand: textos con una familia que no es de la marca.
- font_license: familias de la marca con la licencia sin comprobar o «personal» que se usan.
- stale_brand: el dibujo tomó una versión anterior de la marca (`doc["brand"]`, como los logotipos de BRAND STUDIO).

Logotipo, contraste y márgenes no se comprueban aquí: un dibujo de VECTOR suele *ser* el logotipo y no tiene «lo
de debajo» de cada texto como un diseño. Lo que no se ve (ocultos, capas guía `pf_role`) no cuenta.

**Nunca corrige solo**: `changes(doc, incidencia, marca)` dice qué cambiar → [(id del nodo, clave, valor)] y la
ventana lo aplica en un paso del historial (`vector_history`), así que Ctrl+Z lo deshace.
"""
from __future__ import annotations

import copy

from brand_core import check as BC
from brand_core import color as C
from brand_core import model as BM

KINDS = ("colors_only_palette", "fonts_only_brand", "font_license", "stale_brand")
TITLE_SIZE = 32.0    # px: un texto de este tamaño o más se corrige con la fuente de títulos


def is_vector(doc: dict) -> bool:
    return isinstance(doc.get("root"), dict) and "artboards" in doc


def _visible(doc: dict):
    """(nodo, nombre de su capa) de lo que se ve, sin las capas guía."""
    def rec(n, layer, hidden):
        hidden = hidden or not n.get("visible", True)
        if n.get("pf_role"):
            return
        if not hidden and n is not doc["root"]:
            yield n, layer
        for ch in n.get("children", ()):
            yield from rec(ch, layer or (ch.get("name") if n is doc["root"] else ""), hidden)
    yield from rec(doc["root"], "", False)


def _paints(st: dict):
    """(clave, color hex) de relleno y trazo; en un degradado, una por parada: «fill.stops.N»."""
    for key in ("fill", "stroke"):
        v = st.get(key)
        if key == "stroke" and float(st.get("stroke_w", 0) or 0) <= 0:
            continue
        if isinstance(v, str):
            h = BC._hex(v)
            if h:
                yield key, h
        elif isinstance(v, dict):
            for i, s in enumerate(v.get("stops") or []):
                h = BC._hex(s.get("c"))
                if h:
                    yield f"{key}.stops.{i}", h


def _name(n: dict) -> str:
    return n.get("name") or n.get("type", "objeto")


def check(doc: dict, b: dict, only: list[str] | None = None) -> list[dict]:
    """Incidencias del dibujo contra la marca, con la forma de `brand_core.check.check` (page = −1)."""
    active = {r["kind"]: r for r in BC.rules(b) if r["enabled"] and r["kind"] in KINDS
              and (only is None or r["kind"] in only)}
    pal = BM.palette(b)
    fams = {f["family"].lower() for f in (b.get("typography") or {}).get("families") or []}
    fams |= {f.lower() for f in BM.fonts_for(b).values() if f}
    lic = {f["family"].lower(): f["license"] for f in (b.get("typography") or {}).get("families") or []}
    out: list[dict] = []
    used: dict[str, int] = {}
    shown: dict[str, str] = {}
    r = active.get("stale_brand")
    ref = doc.get("brand") if isinstance(doc.get("brand"), dict) else None
    if r and ref and ref.get("id") == b["id"]:
        parts = BM.stale(ref, b)
        if parts:
            out.append(BC._issue(r, "Tomó una versión anterior de la marca: han cambiado "
                                 + ", ".join(BM.AREAS[p] for p in parts) + ".", -1))
    rc = active.get("colors_only_palette")
    tol = float(rc["params"]["tolerance_de"]) if rc else 0.0
    neu = bool(rc["params"]["allow_neutrals"]) if rc else True
    for n, _layer in _visible(doc):
        el = {"id": n["id"], "name": _name(n)}
        if rc and pal and n.get("type") not in ("group", "image", "raster"):
            for key, h in _paints(n.get("style") or {}):
                if neu and BC._neutral(h):
                    continue
                if not any(C.delta_e(h, p[:7]) <= tol for p in pal):
                    where = " (en un degradado)" if ".stops." in key else ""
                    out.append(BC._issue(rc, f"«{el['name']}»: {h}{where} no es de la paleta.", -1, el, key=key,
                                         color=h))
        if n.get("type") == "text":
            f = (n.get("family") or "").strip()
            if f:
                used[f.lower()] = used.get(f.lower(), 0) + 1
                shown.setdefault(f.lower(), f)
            rf = active.get("fonts_only_brand")
            if rf and fams and f and f.lower() not in fams:
                out.append(BC._issue(rf, f"«{el['name']}»: la fuente «{f}» no es de la marca.", -1, el, font=f))
    rl = active.get("font_license")
    if rl:
        for f, k in used.items():
            if lic.get(f) in ("?", "personal"):
                out.append(BC._issue(rl, f"«{shown[f]}» ({k} texto{'s' if k != 1 else ''}): licencia "
                                     f"{BM.FONT_LICENSES[lic[f]].lower()}.", -1))
    order = list(BC.LEVELS)
    return sorted(out, key=lambda x: order.index(x["level"]))


def changes(doc: dict, issue: dict, b: dict) -> list[tuple[str, str, object]]:
    """Qué cambiar para corregir una incidencia: [(id del nodo, "style" | "family", valor nuevo)]. Solo colores (al
    más parecido de la paleta) y fuentes (títulos o texto de la marca); [] si no hay nada que hacer."""
    from brand_core.apply import nearest_color
    import vector_model as VM
    n, _p, _i = VM.find(doc, issue.get("element") or "")
    if n is None:
        return []
    code, data = issue.get("code"), issue.get("data") or {}
    pal = BM.palette(b)
    if code == "colors_only_palette" and pal:
        st = copy.deepcopy(n.get("style") or {})
        key = data.get("key", "")
        parts = key.split(".")
        if parts[0] not in ("fill", "stroke"):
            return []
        if len(parts) == 3:
            paint = st.get(parts[0])
            k = int(parts[2])
            if not isinstance(paint, dict) or k >= len(paint.get("stops") or []):
                return []
            paint = copy.deepcopy(paint)
            old = paint["stops"][k]["c"]
            new = nearest_color(old[:7], pal) + (old[7:9] if len(old) == 9 else "")
            if new == old:
                return []
            paint["stops"][k]["c"] = new
            st[parts[0]] = paint
        else:
            old = st.get(parts[0])
            if not isinstance(old, str):
                return []
            new = nearest_color(old[:7], pal) + (old[7:9] if len(old) == 9 else "")
            if new == old:
                return []
            st[parts[0]] = new
        return [(n["id"], "style", st)]
    if code == "fonts_only_brand" and n.get("type") == "text":
        f = BM.fonts_for(b)
        new = f["title"] if float(n.get("size", 0)) >= TITLE_SIZE else (f["body"] or f["title"])
        if not new or new == n.get("family"):
            return []
        return [(n["id"], "family", new)]
    return []
