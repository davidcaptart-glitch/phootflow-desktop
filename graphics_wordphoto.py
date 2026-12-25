"""La palabra con la foto dentro (D-432, pieza 4). Sin Qt.

El texto sigue siendo texto (se escribe, se cambia la letra, el tamaño, el contorno) y se pinta relleno con la foto
(`el["photo_fill"]`, lo pinta `graphics_engine._paint_photo_text`, el mismo en el lienzo y al exportar). La foto que
se mete se guarda dentro (`from`) para sacarla tal cual estaba.
"""
from __future__ import annotations

import copy


def fill_with_photo(d: dict, text_id: str, photo_id: str) -> bool:
    import graphics_engine as G
    import graphics_versions as GV
    by = GV._by_id(d)
    t, ph = by.get(text_id), by.get(photo_id)
    if not t or not ph or t.get("type") != "text" or ph.get("type") != "image" or not ph.get("path"):
        return False
    t["photo_fill"] = {"path": ph["path"], "zoom": ph.get("zoom", 1.0), "fx": ph.get("fx", 0.5),
                       "fy": ph.get("fy", 0.5), "from": copy.deepcopy(ph)}
    G.sync_page(d)
    for pg in d["pages"]:
        if ph in pg["elements"]:
            pg["elements"].remove(ph)
    G.ensure_pages(d)
    return True


def take_out(d: dict, text_id: str) -> bool:
    """«Sacar la foto del texto»: la foto vuelve donde estaba, justo debajo del texto; el texto, a su color."""
    import graphics_engine as G
    import graphics_versions as GV
    t = GV._by_id(d).get(text_id)
    if not t or not isinstance(t.get("photo_fill"), dict):
        return False
    pf = t.pop("photo_fill")
    ph = pf.get("from")
    if isinstance(ph, dict):
        G.sync_page(d)
        for pg in d["pages"]:
            if t in pg["elements"]:
                pg["elements"].insert(pg["elements"].index(t), ph)
        G.ensure_pages(d)
    return True


def move_photo(t: dict, fx: float | None = None, fy: float | None = None, zoom: float | None = None) -> None:
    """Encuadrar la foto dentro de las letras."""
    pf = t.get("photo_fill") or {}
    for k, v in (("fx", fx), ("fy", fy)):
        if v is not None:
            pf[k] = min(1.0, max(0.0, float(v)))
    if zoom is not None:
        pf["zoom"] = max(1.0, float(zoom))
