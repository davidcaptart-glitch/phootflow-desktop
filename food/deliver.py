"""Entrega de COMIDA (sin Qt): los cuatro tamaños de cada plato y las plantillas de GRAPHICS (lámina D-360, paso 6).

    <carpeta de la foto>/Comida/<proyecto>/<plato> - Carta.tif   1:1, 300 ppp (para la imprenta)
                                         … - Redes.jpg            4:5, 1080 × 1350
                                         … - Historia.jpg         9:16, 1080 × 1920
                                         … - Web.jpg              16:9, 1600 × 900

- Los JPG salen sin datos de la cámara ni del sitio (`workspaces.photo_delivery._write`); un montaje lo dice en los datos
  del archivo (`realestate.handover.put_notice`, EXIF y XMP; en el TIFF, la descripción).
- Nunca pisa lo que no escribió ella: lo suyo se rehace en el mismo sitio; lo demás toma otro nombre.
- Nunca se amplía: si la foto no da para la medida, sale más pequeña y se dice.
- Las plantillas son diseños de GRAPHICS con la foto y huecos: el nombre, el precio y los alérgenos los escribes tú.
"""
from __future__ import annotations

import os
import time

import cv2
import numpy as np

import food.crops as FC
import food.enhance as FE
import food.model as FM

FOLDER = "Comida"


def dest_root(doc: dict, ph: dict) -> str:
    base = doc.get("dest") or os.path.join(os.path.dirname(ph["path"]), FOLDER)
    name = "".join(c for c in doc["name"] if c.isalnum() or c in " -_.").strip() or "Carta"
    return os.path.join(base, name)


def _name(ph: dict, dest: str) -> str:
    clean = "".join(c for c in ph["name"] if c.isalnum() or c in " -_.").strip() or "Plato"
    return f"{clean} - {FC.DESTS[dest][0]}.{'tif' if FC.DESTS[dest][3] == 'TIFF' else 'jpg'}"


def _free(path: str, mine: set) -> str:
    """El primer nombre libre o que ya era nuestro («… 2», «… 3» si el de antes es de otro)."""
    stem, ext = os.path.splitext(path)
    cand, n = path, 2
    while os.path.exists(cand) and os.path.normcase(cand) not in mine:
        cand, n = f"{stem} {n}{ext}", n + 1
    return cand


def results(ph: dict, w: int, h: int) -> dict:
    """{dest: {"box", "cut"}} del encuadre `w × h` que sale de `render`."""
    plan = ph["plan"]
    out = {}
    for d in FC.DESTS:
        o = FC.opts(plan, d)
        subj = FE.subject_box(ph["path"], plan, o["center"])
        b, cut = FC.box(w, h, subj, d, o)
        out[d] = {"box": b, "cut": cut}
    return out


def _fit(img: np.ndarray, size) -> tuple[np.ndarray, str]:
    if not size:
        return img, ""
    h, w = img.shape[:2]
    if w >= size[0] and h >= size[1]:
        return cv2.resize(img, tuple(size), interpolation=cv2.INTER_AREA), ""
    return img, f"sale a {w} × {h} px: la foto no da para {size[0]} × {size[1]} px"


def _write_tiff(rgb8: np.ndarray, path: str, note: str) -> None:
    from PIL import Image
    im = Image.fromarray(rgb8)
    kw = {"dpi": (FC.PRINT_DPI, FC.PRINT_DPI), "compression": "tiff_lzw"}
    if note:
        from PIL import TiffImagePlugin
        info = TiffImagePlugin.ImageFileDirectory_v2()
        info[270] = note
        kw["tiffinfo"] = info
    tmp = path + ".part"
    im.save(tmp, format="TIFF", **kw)
    os.replace(tmp, path)


def write(doc: dict, ph: dict, progress=None, cancel=lambda: False) -> dict:
    """Escribe los cuatro tamaños de una foto. Devuelve {"files": [...], "notes": [...]} y lo apunta en `ph["delivered"]`."""
    from realestate.handover import put_notice
    from workspaces.photo_delivery import _write
    plan = ph["plan"]
    of = FM.made_of(ph)
    rgb = FE.render(ph["path"], plan, 0)
    h, w = rgb.shape[:2]
    rgb8 = FE.to8(rgb)
    res = results(ph, w, h)
    folder = dest_root(doc, ph)
    os.makedirs(folder, exist_ok=True)
    mine = {os.path.normcase(f["path"]) for f in (ph.get("delivered") or {}).get("files", [])}
    montage = FM.is_montage(plan)
    note = FM.MONTAGE_NOTE if montage else ""
    files, notes = [], []
    for i, (d, spec) in enumerate(FC.DESTS.items()):
        if cancel():
            break
        x0, y0, x1, y1 = res[d]["box"]
        img, why = _fit(rgb8[y0:y1, x0:x1], spec[2])
        path = _free(os.path.join(folder, _name(ph, d)), mine)
        if spec[3] == "TIFF":
            _write_tiff(np.ascontiguousarray(img), path, note)
        else:
            _write(img, path, 92)
            if note:
                put_notice(path, note)
        if why:
            notes.append(f"{spec[0]}: {why}")
        files.append({"dest": d, "path": path, "px": [int(img.shape[1]), int(img.shape[0])], "montage": montage})
        if progress:
            progress(i + 1, len(FC.DESTS))
    ph["delivered"] = {"t": time.time(), "files": files, "of": of, "done": FM.done_text(plan)}
    ph["state"] = "ready"
    FM.log(doc, f"Entregada «{ph['name']}» ({len(files)} archivos)")
    return {"files": files, "notes": notes}


# ------------------------------------------------------------------ plantillas de GRAPHICS
INK, MUTED = "#2b2522", "#7a6f66"
PLACEHOLDER = {"name": "Nombre del plato", "desc": "Escribe aquí lo que lleva", "price": "0,00 €",
               "allergens": "Alérgenos: escríbelos tú"}


def _photo_file(ph: dict, dest: str) -> str:
    for f in (ph.get("delivered") or {}).get("files", []):
        if f["dest"] == dest and os.path.isfile(f["path"]):
            return f["path"]
    return ph["path"]


def menu_card(doc: dict, ph: dict) -> dict:
    """Página de carta (A5 vertical): título de la carta, la foto 1:1 y huecos para nombre, descripción, precio y
    alérgenos."""
    import graphics_engine as G
    d = G.new_design(148, 210, "mm", f"Carta · {ph['name']}")
    W, H = d["w"], d["h"]
    m = W * 0.08
    d["elements"].append(G.text_el(d, doc["name"], "title", x=m, y=H * 0.05, w=W - 2 * m, size=round(W * 0.07, 1),
                                   color=INK, align="center"))
    side = W - 2 * m
    d["elements"].append(G.base_el("image", m, H * 0.14, side, side, path=_photo_file(ph, "menu"), zoom=1.0, fx=0.5,
                                   fy=0.5, radius=0.0, bw=False, name=ph["name"]))
    y = H * 0.14 + side + H * 0.03
    d["elements"].append(G.text_el(d, PLACEHOLDER["name"], "body", x=m, y=y, w=side * 0.7, size=round(W * 0.05, 1),
                                   bold=True, color=INK))
    d["elements"].append(G.text_el(d, PLACEHOLDER["price"], "body", x=m + side * 0.7, y=y, w=side * 0.3,
                                   size=round(W * 0.05, 1), bold=True, color=INK, align="right"))
    d["elements"].append(G.text_el(d, PLACEHOLDER["desc"], "body", x=m, y=y + H * 0.05, w=side,
                                   size=round(W * 0.035, 1), color=MUTED))
    d["elements"].append(G.text_el(d, PLACEHOLDER["allergens"], "body", x=m, y=H * 0.92, w=side,
                                   size=round(W * 0.03, 1), color=MUTED, align="center"))
    return d


def story(doc: dict, ph: dict) -> dict:
    """Historia 1080 × 1920: la foto 9:16 y un hueco para la frase."""
    import graphics_engine as G
    d = G.new_design(1080, 1920, "px", f"Historia · {ph['name']}")
    W, H = d["w"], d["h"]
    d["elements"].append(G.base_el("image", 0, 0, W, H, path=_photo_file(ph, "story"), zoom=1.0, fx=0.5, fy=0.5,
                                   radius=0.0, bw=False, name=ph["name"]))
    d["elements"].append(G.text_el(d, "Escribe aquí la frase", "title", x=W * 0.08, y=H * 0.78, w=W * 0.84,
                                   size=round(W * 0.07, 1), bold=True, color="#ffffff"))
    return d


TEMPLATES = {"menu": ("Carta", menu_card), "story": ("Historia", story)}


def make_templates(cfg: str, doc: dict, ph: dict) -> list[str]:
    """Crea las plantillas en GRAPHICS (diseños nuevos; nunca pisa uno). Devuelve sus rutas."""
    import graphics_engine as G
    out = []
    for k, (_name_, fn) in TEMPLATES.items():
        d = fn(doc, ph)
        d["food"] = {"project": doc["id"], "photo": ph["id"], "kind": k}
        G.sync_page(d)
        out.append(G.save(d, G.designs_dir(cfg)))
    ph.setdefault("delivered", {})["templates"] = out
    FM.log(doc, f"Plantillas de «{ph['name']}» en Graphics")
    return out
