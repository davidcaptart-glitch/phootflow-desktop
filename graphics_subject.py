"""La persona delante: texto detrás de la persona y persona que sale del marco (D-432, piezas 2 y 3). Sin Qt.

Una capa más, «la persona, delante», encima de lo elegido: el recorte (sin fondo) de exactamente lo que enseña la
foto, en el mismo sitio y a la misma escala, así que la persona tapa lo que tiene debajo (el texto) y el resto de
la foto sigue detrás. Con `top` > 0 la capa sube por encima del marco: lo que de la persona quedaba fuera de la foto
recortada se ve («sale del marco»). Va agrupada con su foto (se mueven juntas) y todo sigue siendo editable: el texto
se escribe igual, la foto se cambia o se recorta y la capa se rehace sola (`refresh`, por la huella de la foto).

`el["front_of"]` = id de la foto; `el["front"]` = {"cut": recorte entero (PNG con transparencia), "top": fracción del
alto del marco que sube, "sig": huella de la foto con que se hizo}.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os

GEO = ("x", "y", "w", "h", "rot", "zoom", "fx", "fy", "flip_x", "flip_y", "path", "radius", "clip")


def _by_id(d):
    import graphics_versions as GV
    return GV._by_id(d)


def fronts_of(d: dict, photo_id: str) -> list[dict]:
    import graphics_versions as GV
    return [e for e in GV._elements(d) if e.get("front_of") == photo_id]


def sig(photo: dict, front: dict) -> str:
    raw = json.dumps({k: photo.get(k) for k in GEO} | {"cut": front.get("cut"), "top": front.get("top")},
                     sort_keys=True)
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def _region(photo: dict, iw: int, ih: int, top: float):
    """Lo que enseña la foto en sus píxeles, ampliado `top` × alto hacia arriba (sin salirse de la imagen)."""
    import graphics_engine as G
    x, y, cw, ch = G.cover_box(iw, ih, photo["w"], photo["h"], photo.get("zoom", 1.0), photo.get("fx", 0.5),
                               photo.get("fy", 0.5))
    up = min(y, ch * max(0.0, top))
    return x, y - up, cw, ch + up, up / ch if ch else 0.0


def build(photo: dict, cut: str, top: float, out_dir: str) -> tuple[str, dict]:
    """La imagen de la capa (un PNG nuevo con el trozo del recorte) y su caja en el diseño."""
    from PIL import Image
    im = Image.open(cut).convert("RGBA")
    if photo.get("flip_x"):
        im = im.transpose(Image.FLIP_LEFT_RIGHT)
    if photo.get("flip_y"):
        im = im.transpose(Image.FLIP_TOP_BOTTOM)
    x, y, cw, ch, up = _region(photo, im.width, im.height, top)
    part = im.crop((int(round(x)), int(round(y)), int(round(x + cw)), int(round(y + ch))))
    os.makedirs(out_dir, exist_ok=True)
    h = hashlib.sha1(f"{cut}|{x:.1f}|{y:.1f}|{cw:.1f}|{ch:.1f}|{photo.get('flip_x')}|{photo.get('flip_y')}"
                     .encode()).hexdigest()[:16]
    path = os.path.join(out_dir, f"delante_{h}.png")
    if not os.path.exists(path):
        part.save(path)
    extra = photo["h"] * up                         # cuánto sube en el diseño
    w, hh = photo["w"], photo["h"] + extra
    a = math.radians(float(photo.get("rot") or 0.0))
    cx, cy = photo["x"] + photo["w"] / 2, photo["y"] + photo["h"] / 2
    dx, dy = 0.0, -extra / 2                        # el centro sube la mitad de lo añadido, girado con la foto
    ncx, ncy = cx + dx * math.cos(a) - dy * math.sin(a), cy + dx * math.sin(a) + dy * math.cos(a)
    box = {"x": ncx - w / 2, "y": ncy - hh / 2, "w": w, "h": hh, "rot": float(photo.get("rot") or 0.0)}
    return path, box


def add_front(d: dict, photo_id: str, cut: str, out_dir: str, top: float = 0.0, above: list | None = None) -> dict:
    """Pone «la persona, delante» encima de la foto y de `above` (los textos que han de quedar detrás), agrupada
    con su foto. Devuelve la capa nueva."""
    import graphics_engine as G
    import graphics_versions as GV
    by = _by_id(d)
    photo = by[photo_id]
    for old in fronts_of(d, photo_id):              # una sola por foto
        remove_front(d, old["id"])
    front = {"cut": cut, "top": float(top)}
    path, box = build(photo, cut, top, out_dir)
    front["sig"] = sig(photo, front)
    el = G.base_el("image", **box, path=path, name="la persona, delante", front_of=photo_id, front=front)
    el["as_camera"] = False
    if photo.get("opacity") is not None:
        el["opacity"] = photo["opacity"]
    gid = photo.get("group") or G.new_id()
    photo["group"] = gid
    el["group"] = gid
    G.sync_page(d)                                  # la página activa es la de d["elements"]
    els = next(pg["elements"] for pg in d["pages"] if any(e.get("id") == photo_id for e in pg["elements"]))
    idx = [i for i, e in enumerate(els) if e.get("id") in set([photo_id] + list(above or []))]
    els.insert(max(idx) + 1, el)
    G.ensure_pages(d)
    GV.note_added(d, [el["id"]])
    return el


def remove_front(d: dict, front_id: str) -> bool:
    """«Quitar la persona delante»: la capa se va; la foto y el texto quedan como estaban."""
    import graphics_engine as G
    import graphics_versions as GV
    G.sync_page(d)
    for pg in d["pages"]:
        for e in list(pg["elements"]):
            if e.get("id") == front_id:
                pg["elements"].remove(e)
                G.ensure_pages(d)
                rest = [x for x in GV._elements(d) if x.get("group") == e.get("group")]
                if len(rest) == 1 and rest[0].get("id") == e.get("front_of"):
                    rest[0].pop("group", None)      # la foto sola: sin grupo
                return True
    return False


def refresh(d: dict, out_dir: str) -> int:
    """Rehace las capas cuya foto cambió de sitio, de tamaño, de recorte o de foto. Devuelve cuántas."""
    by = _by_id(d)
    n = 0
    for e in list(by.values()):
        f = e.get("front")
        if not e.get("front_of") or not isinstance(f, dict):
            continue
        photo = by.get(e["front_of"])
        if photo is None:                            # la foto se borró: la capa también
            remove_front(d, e["id"])
            n += 1
            continue
        if f.get("sig") == sig(photo, f) or not os.path.exists(f.get("cut") or ""):
            continue
        path, box = build(photo, f["cut"], f.get("top", 0.0), out_dir)
        e.update(box, path=path)
        f["sig"] = sig(photo, f)
        n += 1
    return n


def follow(d: dict) -> int:
    """La persona delante va siempre con su foto, también en las versiones (cada una coloca la foto a su manera): se
    rehace con la foto tal como está ahí y, si la foto no sale, tampoco sale ella. No toca nada más."""
    by = {}
    for pg in d.get("pages") or [d]:
        for e in pg.get("elements") or []:
            if e.get("id"):
                by[e["id"]] = e
    n = 0
    for e in by.values():
        f = e.get("front")
        if not e.get("front_of") or not isinstance(f, dict):
            continue
        photo = by.get(e["front_of"])
        if photo is None or photo.get("hidden"):
            if not e.get("hidden"):
                e["hidden"] = True
                f["auto_hidden"] = True                # la ocultó la foto, no tú
                n += 1
            continue
        if f.pop("auto_hidden", False):
            e.pop("hidden", None)
        if f.get("sig") == sig(photo, f) or not os.path.exists(f.get("cut") or ""):
            continue
        path, box = build(photo, f["cut"], f.get("top", 0.0), os.path.dirname(e.get("path") or f["cut"]))
        e.update(box, path=path)
        f["sig"] = sig(photo, f)
        n += 1
    return n


def _follow_if_any(d: dict) -> None:
    for pg in d.get("pages") or [d]:
        if any(e.get("front_of") for e in pg.get("elements") or []):
            follow(d)
            return


def can_pop(photo: dict, iw: int, ih: int) -> float:
    """Cuánto puede subir (fracción del alto del marco): lo que hay de foto por encima de lo que enseña."""
    import graphics_engine as G
    x, y, cw, ch = G.cover_box(iw, ih, photo["w"], photo["h"], photo.get("zoom", 1.0), photo.get("fx", 0.5),
                               photo.get("fy", 0.5))
    return y / ch if ch else 0.0


def copy_front(e: dict) -> dict:
    return copy.deepcopy(e)
