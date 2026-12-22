"""FASHION · colecciones (fase 5 de docs/fashion_arquitectura.md): motor sin ventanas.

Una colección agrupa prendas del proyecto, o combinaciones de color de una prenda, para verlas y compararlas lado a
lado, con temporada y categoría. Vive en `doc["collections"]` (el formato ya lo reservaba; nada más cambia):

    {"id", "name", "season", "category", "notes", "created",
     "items": [{"id", "garment": id de la prenda, "colorway": id de su combinación o None (los colores de ahora),
                "note"}]}

- Operaciones que devuelven lo creado o si cambió algo (la ventana las pasa por su historial): `new_collection`,
  `update`, `remove_collection`, `add_item` (no repite la misma prenda con la misma combinación), `remove_item`,
  `move_item`, `add_all_colorways`.
- `clean`: quita lo que apunta a prendas que ya no están y deja en «colores de ahora» la combinación borrada.
- `item_garment`: la prenda tal como se ve en ese elemento (una copia con su combinación aplicada; el proyecto no
  cambia).
- `compare_rows`: una fila por elemento (modelo, talla, tejido, colores, capas, técnicas…) y `differs` = las columnas
  que cambian entre ellos (lo que la comparación debe resaltar).
- `render_thumbs` (con `fashion_gl.OffscreenRenderer`) y `contact_sheet`/`export_sheet`: miniaturas y una hoja con
  todas, con nombre y colores, para enseñar la colección.
"""
from __future__ import annotations

import copy
import os
import time
import uuid

SEASON_HINTS = ("Primavera-Verano", "Otoño-Invierno", "Todo el año", "Cápsula")
CATEGORY_HINTS = ("Básicos", "Streetwear", "Equipación deportiva", "Merchandising", "Uniforme y trabajo", "Evento")
FIELDS = ("name", "season", "category", "notes")
COLUMNS = [("model", "Modelo"), ("size", "Talla"), ("material", "Tejido"), ("colorway", "Combinación"),
           ("colors", "Colores"), ("layers", "Capas de arte"), ("techniques", "Técnicas"), ("wash", "Lavado")]


def _id() -> str:
    return uuid.uuid4().hex[:10]


def collections(doc: dict) -> list:
    if not isinstance(doc.get("collections"), list):
        doc["collections"] = []
    return doc["collections"]


def find(doc: dict, cid: str | None) -> dict | None:
    return next((c for c in collections(doc) if c.get("id") == cid), None)


def _garment(doc: dict, gid: str) -> dict | None:
    return next((g for g in doc.get("garments", []) if g.get("id") == gid), None)


def _colorway(g: dict, cw: str | None) -> dict | None:
    return next((c for c in g.get("colorways", []) if c.get("id") == cw), None) if cw else None


# ------------------------------------------------------------------ operaciones

def new_collection(doc: dict, name: str, season: str = "", category: str = "", notes: str = "") -> dict:
    c = {"id": _id(), "name": (name or "").strip() or f"Colección {len(collections(doc)) + 1}",
         "season": (season or doc.get("season") or "").strip(), "category": (category or "").strip(),
         "notes": notes or "", "created": time.time(), "items": []}
    collections(doc).append(c)
    return c


def update(doc: dict, cid: str, **fields) -> bool:
    c = find(doc, cid)
    if c is None:
        return False
    changed = False
    for k, v in fields.items():
        if k in FIELDS and isinstance(v, str):
            v = v if k == "notes" else v.strip()
            if k == "name" and not v:
                continue
            if c.get(k) != v:
                c[k] = v
                changed = True
    return changed


def remove_collection(doc: dict, cid: str) -> bool:
    c = find(doc, cid)
    if c is None:
        return False
    collections(doc).remove(c)
    return True


def add_item(doc: dict, cid: str, gid: str, colorway: str | None = None, note: str = "") -> dict | None:
    """Añade la prenda (con esa combinación) a la colección. None si no existe o ya está."""
    c, g = find(doc, cid), _garment(doc, gid)
    if c is None or g is None or (colorway and _colorway(g, colorway) is None):
        return None
    if any(it["garment"] == gid and it.get("colorway") == colorway for it in c["items"]):
        return None
    it = {"id": _id(), "garment": gid, "colorway": colorway, "note": note}
    c["items"].append(it)
    return it


def add_all_colorways(doc: dict, cid: str, gid: str) -> list[dict]:
    """La prenda con cada una de sus combinaciones (o con sus colores de ahora si no tiene)."""
    g = _garment(doc, gid)
    if g is None:
        return []
    cws = [cw["id"] for cw in g.get("colorways", [])] or [None]
    return [it for it in (add_item(doc, cid, gid, cw) for cw in cws) if it]


def remove_item(doc: dict, cid: str, iid: str) -> bool:
    c = find(doc, cid)
    it = next((x for x in (c or {}).get("items", []) if x["id"] == iid), None)
    if it is None:
        return False
    c["items"].remove(it)
    return True


def move_item(doc: dict, cid: str, iid: str, index: int) -> bool:
    c = find(doc, cid)
    if c is None:
        return False
    it = next((x for x in c["items"] if x["id"] == iid), None)
    if it is None:
        return False
    old = c["items"].index(it)
    index = max(0, min(len(c["items"]) - 1, int(index)))
    if index == old:
        return False
    c["items"].insert(index, c["items"].pop(old))
    return True


def clean(doc: dict) -> int:
    """Quita lo que apunta a prendas borradas y olvida combinaciones borradas. Devuelve cuántos cambió."""
    n = 0
    for c in collections(doc):
        c.setdefault("id", _id())
        c.setdefault("name", "Colección")
        for k in ("season", "category", "notes"):
            if not isinstance(c.get(k), str):
                c[k] = ""
        keep = []
        for it in c.get("items") or []:
            g = _garment(doc, it.get("garment")) if isinstance(it, dict) else None
            if g is None:
                n += 1
                continue
            it.setdefault("id", _id())
            if it.get("colorway") and _colorway(g, it["colorway"]) is None:
                it["colorway"] = None
                n += 1
            keep.append(it)
        c["items"] = keep
    return n


# ------------------------------------------------------------------ ver y comparar

def item_garment(doc: dict, item: dict) -> dict | None:
    """Copia de la prenda con la combinación del elemento aplicada (el proyecto no cambia)."""
    import fashion_doc as FD
    g = _garment(doc, item.get("garment"))
    if g is None:
        return None
    g = copy.deepcopy(g)
    if item.get("colorway"):
        FD.apply_colorway(g, item["colorway"])
    return g


def item_label(doc: dict, item: dict) -> str:
    g = _garment(doc, item.get("garment"))
    if g is None:
        return "?"
    cw = _colorway(g, item.get("colorway"))
    return g["name"] + (f" · {cw['name']}" if cw else "")


def compare_rows(doc: dict, coll: dict, catalog: dict | None = None) -> tuple[list[dict], set]:
    """([fila por elemento], columnas que cambian entre ellos). Cada fila: id, label y las claves de `COLUMNS`."""
    import fashion_doc as FD
    import fashion_materials as MA
    rows = []
    for it in coll.get("items", []):
        g = item_garment(doc, it)
        if g is None:
            continue
        defn = (catalog or {}).get(g["garment"]) or {}
        try:
            mat = MA.material(g["material"].get("id"))["name"]
        except Exception:  # noqa: BLE001  (material de otra versión: su id)
            mat = g["material"].get("id", "")
        cw = _colorway(_garment(doc, it["garment"]) or {}, it.get("colorway"))
        colors = FD.colorway_swatches({"data": FD.capture_colors(g)})
        techs = sorted({L.get("tech") for L in g.get("layers", []) if L.get("tech")})
        wash = dict(FD.WASHES).get((g.get("wash") or {}).get("id", "none"), "")
        rows.append({"id": it["id"], "label": item_label(doc, it), "model": defn.get("name", g["garment"]),
                     "size": g.get("size", ""), "material": mat, "colorway": cw["name"] if cw else "Colores de ahora",
                     "colors": colors, "layers": len([L for L in g.get("layers", []) if L.get("visible", True)]),
                     "techniques": ", ".join(techs), "wash": wash})
    differs = {k for k, _ in COLUMNS if len({str(r[k]) for r in rows}) > 1}
    return rows, differs


def render_thumbs(off, doc: dict, coll: dict, catalog: dict, mesh_for, size=(320, 400), view: str = "front",
                  opts: dict | None = None) -> list[tuple[str, object]]:
    """[(id del elemento, QImage)] con `off` (un `OffscreenRenderer` abierto). `mesh_for(prenda, definición)` da la
    malla (la caída de la ventana, o `fashion_mesh.build`)."""
    from PySide6.QtCore import QSize
    import fashion_design as DZ
    import fashion_doc as FD
    import fashion_shots as SH
    out = []
    qs = QSize(int(size[0]), int(size[1]))
    for it in coll.get("items", []):
        g = item_garment(doc, it)
        defn = catalog.get(g["garment"]) if g else None
        if g is None or defn is None:
            continue
        mesh = mesh_for(g, defn)
        pieces = FD.garment_pieces(g, defn, [pc["piece"] for pc in mesh["pieces"].values() if pc.get("piece")])
        art = {k: v for k, v in DZ.art_textures(g, pieces, SH.art_ppm(mesh, qs.height())).items() if v}
        out.append((it["id"], off.render(mesh, FD.looks(g, defn, mesh), None, view, qs,
                                         dict({"bg": "#FFFFFF", "floor": True, "shadows": True}, **(opts or {})),
                                         samples=4, art=art)))
    return out


def contact_sheet(doc: dict, coll: dict, thumbs: list, rows: list | None = None, cols: int = 4,
                  cell=(320, 400)):
    """QImage con las miniaturas en rejilla, el nombre de cada una y sus colores, y el título de la colección."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QImage, QPainter
    by_row = {r["id"]: r for r in (rows or [])}
    n = max(1, len(thumbs))
    cols = max(1, min(cols, n))
    cw, ch = int(cell[0]), int(cell[1])
    pad, head, foot = 24, 70, 56
    W = pad + cols * (cw + pad)
    H = head + ((n + cols - 1) // cols) * (ch + foot + pad) + pad
    img = QImage(W, H, QImage.Format_RGB32)
    img.fill(QColor("#FFFFFF"))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    f = QFont("Segoe UI")
    f.setPixelSize(26)
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor("#05070F"))
    p.drawText(QRectF(pad, 12, W - 2 * pad, 32), Qt.AlignLeft | Qt.AlignVCenter, coll.get("name", ""))
    f.setPixelSize(15)
    f.setBold(False)
    p.setFont(f)
    p.setPen(QColor("#5A5C61"))
    sub = " · ".join(x for x in (coll.get("season"), coll.get("category"), f"{len(thumbs)} piezas") if x)
    p.drawText(QRectF(pad, 42, W - 2 * pad, 22), Qt.AlignLeft | Qt.AlignVCenter, sub)
    items = {it["id"]: it for it in coll.get("items", [])}
    for k, (iid, th) in enumerate(thumbs):
        x = pad + (k % cols) * (cw + pad)
        y = head + (k // cols) * (ch + foot + pad)
        p.drawImage(QRectF(x, y, cw, ch), th)
        p.setPen(QColor("#05070F"))
        label = by_row.get(iid, {}).get("label") or item_label(doc, items.get(iid, {}))
        p.drawText(QRectF(x, y + ch + 4, cw, 22), Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(label, Qt.ElideRight, cw))
        for j, c in enumerate((by_row.get(iid) or {}).get("colors", [])[:6]):
            p.setPen(QColor("#C9CBD1"))
            p.setBrush(QColor(c))
            p.drawEllipse(QRectF(x + j * 22, y + ch + 30, 16, 16))
    p.end()
    return img


def export_sheet(path: str, doc: dict, coll: dict, thumbs: list, rows: list | None = None, cols: int = 4,
                 cell=(320, 400)) -> str:
    img = contact_sheet(doc, coll, thumbs, rows, cols, cell)
    tmp = path + ".part.png"
    if not img.save(tmp, "PNG"):
        raise OSError(f"No se pudo escribir {path}")
    os.replace(tmp, path)
    return path
