"""Copiar y pegar el estilo en GRAPHICS (D-432, pieza 1). Sin Qt.

El estilo es el aspecto de un elemento, sin lo que dice ni dónde está: de un texto, la letra, su tamaño, color,
alineación, interlineado, espaciado, mayúsculas, contorno, sombra, curva y efectos de texto; de una forma, relleno,
degradado, trazo y esquinas; de una foto, sus ajustes, filtro, borde, B/N y esquinas. Opacidad y sombra valen para
todos. Entre tipos distintos solo pasa lo que tiene sentido: el color de un texto es el relleno de una forma, y al
revés. Pegar en varios a la vez = un paso de Ctrl+Z (lo hace la ventana con `commit`).
"""
from __future__ import annotations

import copy

COMMON = ("opacity", "shadow")
STYLE = {
    "text": ("font", "size", "size_max", "bold", "italic", "underline", "strike", "color", "align", "line",
             "spacing", "upper", "stretch", "outline", "outline_w", "tfx", "curve", "grad"),
    "shape": ("fill", "grad", "stroke", "stroke_w", "radius"),
    "image": ("adj", "art", "edge", "look", "bw", "radius", "clip"),
    "vector": (),
}
COLOR_OF = {"text": "color", "shape": "fill"}          # el color principal de cada tipo


def copy_style(el: dict) -> dict:
    """El estilo de `el` para pegarlo: {"type", "style"}."""
    keys = STYLE.get(el.get("type"), ()) + COMMON
    return {"type": el.get("type"), "style": {k: copy.deepcopy(el[k]) for k in keys if k in el}}


def describe(clip: dict | None) -> str:
    """Para la barra: qué se pegará."""
    if not clip:
        return "No hay estilo copiado"
    return {"text": "Estilo de un texto", "shape": "Estilo de una forma", "image": "Estilo de una foto"}.get(
        clip.get("type"), "Estilo copiado")


def paste_style(clip: dict, el: dict) -> list[str]:
    """Pone el estilo de `clip` en `el` (en su sitio) y devuelve las claves cambiadas. El texto, la foto y la
    posición no cambian; un texto que cambia de letra conserva su caja de ancho y ajusta su alto."""
    if not clip or el.get("locked"):
        return []
    src, dst = clip.get("type"), el.get("type")
    st = clip.get("style") or {}
    if src == dst:
        keys = [k for k in STYLE.get(dst, ()) + COMMON if k in st]
        new = {k: copy.deepcopy(st[k]) for k in keys}
    else:
        new = {k: copy.deepcopy(st[k]) for k in COMMON if k in st}
        a, b = COLOR_OF.get(src), COLOR_OF.get(dst)
        if a and b and st.get(a):
            new[b] = st[a]
    changed = [k for k, v in new.items() if el.get(k) != v]
    for k in changed:
        el[k] = new[k]
    if dst == "text" and any(k in changed for k in ("font", "size", "bold", "italic", "line", "spacing",
                                                     "upper", "stretch")):
        import graphics_engine as G
        el["h"] = G.text_height(el)
    return changed


def paste_many(clip: dict, els: list[dict]) -> int:
    """Pegar en todos los elegidos; devuelve en cuántos cambió algo."""
    return sum(1 for e in els if paste_style(clip, e))
