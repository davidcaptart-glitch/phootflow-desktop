"""El panel «Marca» común de GRAPHICS, FLOW y VECTOR, sin Qt (D-325, D-329; lámina «PanelMarca»).

Una sola pieza para los tres: elegir la marca, poner sus colores y letras en todo o solo en la página o en lo elegido,
arrastrar el logotipo, comprobar y el aviso «la marca ha cambiado». La ventana (`brand_panel.py`) solo enseña lo que
dice este módulo; cada módulo da un anfitrión con su documento.

- `doc_ref(b)` = lo que guarda un documento que tiene puesta la marca: la referencia de siempre (`model.ref`) más la
  paleta y las letras de ese momento, para enseñar el antes → después cuando la marca cambia.
- `state(ref, b)` = «none» (sin marca), «other» (tiene puesta otra), «current» (al día), «stale» (la marca cambió:
  `parts` y `before`/`after`) o «kept» (cambió y elegiste «Dejarlo así»: no se vuelve a avisar hasta otro cambio).
- `keep(ref, b)` = «Dejarlo así»: el documento no cambia, solo se apunta que ya lo viste.
- Aplicar: `graphics(d, b, …)`, `flow(doc, b, …)` y `vector_changes(doc, b, …)` (lo que cambia, para el historial de
  VECTOR). Nada se aplica solo.
- Quién edita: con BRAND STUDIO, todas las marcas; sin él, solo «Mi marca» (`mine`), que se elige una vez si había
  varias (`needs_choice`, `set_mine`). Las demás se siguen viendo y poniendo; nada se borra.
"""
from __future__ import annotations

import copy

from brand_core import apply as AP
from brand_core import model as BM

STATES = ("none", "other", "current", "stale", "kept")
SCOPE_TEXT = {"graphics": "Solo esta página", "flow": "Solo esta página", "vector": "Solo lo elegido"}
DOC_WORD = {"graphics": "diseño", "flow": "documento", "vector": "dibujo"}
TITLE_SIZE_VECTOR = 32.0     # px, como `check_vector.TITLE_SIZE`


# ------------------------------------------------------------------ referencia y estado
def doc_ref(b: dict) -> dict:
    r = BM.ref(b)
    r["colors"] = BM.palette(b)
    r["fonts"] = BM.fonts_for(b)
    return r


def _fp_key(b: dict) -> str:
    fp = BM.fingerprint(b)
    return "|".join(fp[k] for k in sorted(fp))


def state(r: dict | None, b: dict | None) -> dict:
    """Cómo está la marca `b` en un documento que guarda la referencia `r`."""
    if not b:
        return {"kind": "none", "parts": [], "before": [], "after": []}
    if not isinstance(r, dict) or not r.get("id"):
        return {"kind": "none", "parts": [], "before": [], "after": BM.palette(b)}
    if r.get("id") != b.get("id"):
        return {"kind": "other", "parts": [], "before": list(r.get("colors") or []), "after": BM.palette(b),
                "name": r.get("name", "")}
    parts = BM.stale(r, b)
    out = {"parts": parts, "before": list(r.get("colors") or []), "after": BM.palette(b)}
    if not parts:
        out["kind"] = "current"
    elif r.get("kept") == _fp_key(b):
        out["kind"] = "kept"
    else:
        out["kind"] = "stale"
    return out


def changed_colors(st: dict) -> list[tuple[str, str]]:
    """Parejas (antes, después) de los colores que cambiaron, por su sitio en la paleta (para «● › ●»)."""
    before, after = st.get("before") or [], st.get("after") or []
    return [(a, b) for a, b in zip(before, after) if a.lower() != b.lower()]


def keep(r: dict, b: dict) -> dict:
    """«Dejarlo así»: la misma referencia, apuntando que esta versión de la marca ya se vio."""
    out = dict(r)
    out["kept"] = _fp_key(b)
    return out


def status_text(st: dict, module: str) -> str:
    word = DOC_WORD.get(module, "documento")
    k = st["kind"]
    if k == "none":
        return f"Todavía no está puesta en este {word}."
    if k == "other":
        return f"Este {word} tiene puesta otra marca: «{st.get('name') or 'sin nombre'}»."
    if k == "current":
        return f"Puesta en este {word} · al día"
    if k == "kept":
        return f"Puesta en este {word} · la dejaste como estaba"
    return "La marca ha cambiado: " + ", ".join(BM.AREAS[p] for p in st["parts"]) + "."


def action_text(st: dict) -> str:
    return "Poner la marca" if st["kind"] in ("none", "other") else "Volver a ponerla"


# ------------------------------------------------------------------ aplicar
def graphics(d: dict, b: dict, colors: bool = True, fonts: bool = True, page: int | None = None) -> int:
    """Colores y/o letras de la marca en un diseño de Graphics (todas las páginas o solo `page`)."""
    n = AP.apply_graphics(d, b, recolor=colors, fonts=fonts, pages=None if page is None else [page])
    d["brand"] = doc_ref(b)
    return n


def flow(doc: dict, b: dict, colors: bool = True, fonts: bool = True, page: int | None = None) -> int:
    n = AP.apply_flow(doc, b, pages=None if page is None else [page], fonts=fonts, recolor=colors)
    doc["brand"] = {**doc.get("brand", {}), **doc_ref(b)}
    return n


def _vector_nodes(doc: dict, ids: list[str] | None):
    """Los nodos visibles a los que se pone la marca: todos o lo elegido (con lo que tienen dentro)."""
    import brand_core.check_vector as BCV
    if ids is None:
        return [n for n, _l in BCV._visible(doc)]
    import vector_model as VM
    out, seen = [], set()

    def rec(n):
        if n["id"] in seen or n.get("pf_role") or not n.get("visible", True):
            return
        seen.add(n["id"])
        out.append(n)
        for ch in n.get("children", ()):
            rec(ch)
    for i in ids:
        n, _p, _x = VM.find(doc, i)
        if n is not None:
            rec(n)
    return out


def _near(c: str, pal: list[str]) -> str:
    if not isinstance(c, str) or not AP._rgb(c[:7]) or (len(c) == 9 and c.endswith("00")):
        return c
    return AP.nearest_color(c[:7], pal) + (c[7:9] if len(c) == 9 else "")


def vector_changes(doc: dict, b: dict, colors: bool = True, fonts: bool = True,
                   ids: list[str] | None = None) -> list[tuple[str, str, object]]:
    """[(id del nodo, "style" | "family", valor)] para poner la marca en un dibujo de VECTOR; la ventana lo aplica
    en un paso del historial. Relleno, trazo y paradas de degradado al color más parecido de la paleta; textos de
    32 px o más con la letra de títulos y el resto con la de texto."""
    pal = BM.palette(b)
    f = BM.fonts_for(b)
    out = []
    for n in _vector_nodes(doc, ids):
        if colors and pal and n.get("type") not in ("group", "image", "raster"):
            st = copy.deepcopy(n.get("style") or {})
            for key in ("fill", "stroke"):
                v = st.get(key)
                if isinstance(v, str):
                    st[key] = _near(v, pal)
                elif isinstance(v, dict):
                    for s in v.get("stops") or []:
                        s["c"] = _near(s.get("c"), pal)
            if st != (n.get("style") or {}):
                out.append((n["id"], "style", st))
        if fonts and n.get("type") == "text":
            new = f["title"] if float(n.get("size", 0) or 0) >= TITLE_SIZE_VECTOR else (f["body"] or f["title"])
            if new and new != n.get("family"):
                out.append((n["id"], "family", new))
    return out


# ------------------------------------------------------------------ quién edita qué
def _raw(cfg: str) -> dict:
    import brand_core.kit as BK
    return BK._raw(cfg)


def mine(cfg: str) -> str:
    """El id de «Mi marca» (la que se edita sin BRAND STUDIO): la elegida o, si solo hay una, esa."""
    import brand_core.store as BS
    bid = _raw(cfg).get("mine", "")
    if bid and BS.exists(cfg, bid):
        return bid
    ids = [b["id"] for b in BS.list_brands(cfg)] if hasattr(BS, "list_brands") else []
    return ids[0] if len(ids) == 1 else ""


def needs_choice(cfg: str) -> bool:
    """Había varias marcas y aún no se ha elegido cuál es «Mi marca»."""
    import brand_core.store as BS
    return not mine(cfg) and len(BS.list_brands(cfg)) > 1


def set_mine(cfg: str, bid: str) -> None:
    import graphics_engine as G
    kit = _raw(cfg)
    kit["mine"] = bid or ""
    G.save_brand(cfg, kit)


def can_edit(cfg: str, bid: str, studio: bool) -> bool:
    """Con BRAND STUDIO se edita cualquiera; sin él, solo «Mi marca» (o crear la primera si no hay ninguna)."""
    return studio or (bool(bid) and bid == mine(cfg))
