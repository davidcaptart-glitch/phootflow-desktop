"""Galería y entrega de REAL ESTATE STUDIO (F7). Sin Qt.

Nada propio que no exista ya: la galería y la entrega por Drive son `collab.transport.module_share` (lo mismo que
PORTRAIT y CELEBRATION: marca, caducidad, «Enlaces compartidos», bandeja de comentarios); aquí solo se dice qué va.

- **Qué va**: las fotos elegidas, con el resultado más nuevo en lugar de su original (`marketing.photos`).
- **Aviso de composición en la foto y en el archivo** (D-339): una imagen `composite` o `generative` lleva su aviso
  (`model.disclosure`) en una franja al pie de la propia imagen (en la galería, debajo; en los portales, dentro, sin
  cambiar la medida: `handover.with_notice`) y en los datos del archivo (`handover.put_notice`). No se quita aunque el
  portal no admita texto encima: además va en `aviso_para_el_anuncio.txt` y en la lista CSV, para el texto del anuncio.
- **Portales** (`assets/realestate/portales.json`, mismo formato que las tiendas de PRODUCT: página oficial, fecha y
  «sin comprobar»; los del usuario en `inmobiliaria\\portales\\<id>.json` mandan por id): cada foto sale con su mejor
  acabado (Edits, Studio o Events; RAW incluidos) por la pieza común `workspaces.photo_delivery.write_files`, reducida
  al ancho del portal (nunca se amplía ni se recorta), en `<destino>/Portales/<portal>/<nn>-<estancia>.jpg`. Nunca
  pisa un archivo que no hizo esta entrega («-2»). Se puede cancelar: lo hecho queda apuntado.
- La entrega final por Drive sube esos archivos tal cual (sin marca, `final=True`).
"""
from __future__ import annotations

import csv
import json
import os
import shutil
import time

import temporales
import cv2
import numpy as np

import realestate.marketing as MK
import realestate.model as RM

MODULE = "realestate"
PORTALES = "Portales"
GALLERY_PX = 2048
JPEG_Q = 90


# ------------------------------------------------------------------ perfiles
def builtin_path() -> str:
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "realestate",
                        "portales.json")


def user_dir(cfg: str) -> str:
    return os.path.join(cfg, "inmobiliaria", "portales")


def portals(cfg: str | None = None) -> dict[str, dict]:
    with open(builtin_path(), encoding="utf-8") as f:
        out = {p["id"]: dict(p) for p in json.load(f)["portals"]}
    d = user_dir(cfg) if cfg else ""
    if d and os.path.isdir(d):
        for n in sorted(os.listdir(d)):
            if n.endswith(".json"):
                try:
                    with open(os.path.join(d, n), encoding="utf-8") as f:
                        p = json.load(f)
                    p.setdefault("id", n[:-5])
                    out[p["id"]] = dict(out.get(p["id"], {}), **p, own=True)
                except (OSError, ValueError):
                    continue
    for p in out.values():
        p["width_px"] = int(max(320, min(8000, float(p.get("width_px") or 1920))))
        p["verified"] = [k for k in p.get("verified") or [] if k in ("width_px", "overlay")]
    return out


def unverified(p: dict) -> list[str]:
    if p.get("own") and not p.get("url"):
        return []
    out = [] if "width_px" in p["verified"] else ["ancho"]
    if p.get("overlay") is not True and "overlay" not in p["verified"]:
        out.append("si admite texto encima")
    return out


def checked_text(p: dict) -> str:
    if p.get("own") and not p.get("url"):
        return "Medida tuya"
    when = p.get("checked") or "?"
    if not p["verified"]:
        return f"Sin comprobar (revisado {when})" + (f": {p['why_unverified']}" if p.get("why_unverified") else "")
    miss = unverified(p)
    return f"Comprobado en su página el {when}" + (f" · sin comprobar: {', '.join(miss)}" if miss else "")


# ------------------------------------------------------------------ imágenes
def _read(path: str) -> np.ndarray:
    a = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)
    if a is None:
        raise ValueError(f"No se puede leer {os.path.basename(path)}.")
    return a[..., ::-1]


def with_footer(rgb: np.ndarray, text: str) -> np.ndarray:
    """La foto con una franja al pie con el aviso (añadida debajo: no tapa nada de la foto)."""
    from PIL import Image, ImageDraw
    from realestate.plans import _font
    h, w = rgb.shape[:2]
    fs = max(12, int(w / 70))
    band = int(fs * 2.2)
    im = Image.new("RGB", (w, h + band), (24, 28, 38))
    im.paste(Image.fromarray(np.ascontiguousarray(rgb)), (0, 0))
    dr = ImageDraw.Draw(im)
    f = _font(fs)
    dr.text((fs, h + (band - fs) / 2 - fs * 0.15), text, font=f, fill=(240, 240, 240))
    return np.asarray(im)


def _save_jpg(rgb: np.ndarray, path: str) -> None:
    from PIL import Image
    import jpeg_out
    with open(path + ".part", "wb") as f:
        jpeg_out.save(Image.fromarray(np.ascontiguousarray(rgb)), f, quality=JPEG_Q, optimize=True)
    os.replace(path + ".part", path)


def _name(i: int, x: dict) -> str:
    room = RM.ROOMS.get(x["room"], "") if x["room"] else ""
    base = f"{i + 1:02d}" + (f"-{room}" if room else "")
    return "".join(c for c in base if c.isalnum() or c in "-_ ").strip()


# ------------------------------------------------------------------ portales
def _known(doc: dict) -> dict:
    """Lo que ya hizo una entrega anterior de esta propiedad (para rehacerlo en el mismo sitio sin pisar nada más)."""
    out = {}
    for e in doc["deliveries"]:
        if e.get("what") == "portals":
            for f in e.get("files") or []:
                out[os.path.normcase(f["path"])] = f
    return out


def row_of(doc: dict, x: dict) -> dict:
    """La fila de `workspaces.photo_delivery` de una ficha: su sesión de Events si sale de una (para el acabado de
    Edits, Studio o Events), si no la carpeta de la foto. Un HDR o una composición es su propio archivo."""
    path = RM.item_path(doc, x)
    folder = os.path.normcase(os.path.dirname(os.path.abspath(path)))
    ses = next((s for s in doc["sessions"] if os.path.normcase(os.path.abspath(s["folder"])) == folder),
               {"folder": os.path.dirname(path), "out": ""})
    return {"path": path, "name": os.path.basename(path), "stem": os.path.splitext(os.path.basename(path))[0],
            "session": ses, "key": x["id"]}


def export_portals(cfg: str, doc: dict, dest: str, portal_ids, progress=None, cancel=lambda: False) -> dict:
    """Las fotos elegidas, con su mejor acabado, a la medida de cada portal (`photo_delivery.write_files`: nunca pisa
    ni amplía). Devuelve la entrada guardada en `doc["deliveries"]`."""
    import workspaces.photo_delivery as FD
    ps = portals(cfg)
    chosen = MK.photos(doc, 200)
    if not chosen:
        raise ValueError("No hay fotos elegidas.")
    root = os.path.join(dest, PORTALES)
    by_path = {RM.item_path(doc, x): x for x in chosen}
    rows = [row_of(doc, x) for x in chosen]
    order = {r["path"]: i for i, r in enumerate(rows)}

    def folder_of(pid):
        return os.path.join(root, "".join(c for c in ps[pid]["name"] if c.isalnum() or c in " .-_").strip())

    # la medida del portal es el ancho: las fotos de un inmueble son horizontales (una vertical sale con ese alto)
    specs = {pid: {"name": ps[pid]["name"], "long_px": ps[pid]["width_px"]} for pid in portal_ids}
    res = FD.write_files(rows, specs, lambda r, i, pid: os.path.join(folder_of(pid), _name(i, by_path[r["path"]])
                                                                   + ".jpg"),
                         _known(doc), progress=progress, cancel=cancel)
    files, notes = [], list(res["notes"]) + [f"{n}: {e}" for n, e in res["errors"]]
    listing: dict[str, list[str]] = {}
    for f in res["files"]:
        x, pid = by_path[f["source"]], f["profile"]
        import realestate.handover as HO
        warn = RM.disclosure(x)
        inside = bool(warn)
        if warn:                                     # el aviso siempre dentro de la foto y en sus datos
            _save_jpg(HO.with_notice(_read(f["path"]), warn), f["path"])
            HO.put_notice(f["path"], warn)
            if ps[pid].get("overlay") is not True:   # y, si el portal no dice que admite texto encima, en el anuncio
                listing.setdefault(pid, []).append(f"{os.path.basename(f['path'])}: {warn}")
        st = os.stat(f["path"])
        files.append(dict(f, portal=pid, item=x["id"], edit=x["edit"], notice=warn, in_image=inside,
                          size=st.st_size, mtime=st.st_mtime, n=order[f["source"]]))
    for pid, lines in listing.items():
        with open(os.path.join(folder_of(pid), "aviso_para_el_anuncio.txt"), "w", encoding="utf-8") as fh:
            fh.write("Pon este aviso también en el texto del anuncio (la foto ya lo lleva, pero no se ha "
                     "comprobado que el portal admita texto sobre la foto):\n\n" + "\n".join(lines) + "\n")
        notes.append(f"{ps[pid]['name']}: {RM.count(len(lines), 'imagen', 'imágenes')} con modificaciones; el aviso va en la foto y en "
                     "«aviso_para_el_anuncio.txt», para el texto del anuncio.")
    if files:
        write_csv(doc, files, os.path.join(root, "lista.csv"))
    entry = {"id": RM.new_id("e"), "kind": "delivery", "what": "portals", "t": time.time(), "dest": dest,
             "portals": list(portal_ids), "files": files, "cancelled": res["cancelled"], "notes": notes}
    doc["deliveries"].append(entry)
    RM.log(doc, f"Fotos para portales: {RM.count(len(files), 'archivo', 'archivos')}" + (" (cancelado)" if res["cancelled"] else ""))
    return entry


def write_csv(doc: dict, files: list[dict], path: str) -> str:
    ps = portals()
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["portal", "archivo", "estancia", "tipo de cambio", "aviso", "aviso en la foto"])
        for x in files:
            it = RM.item(doc, x["item"]) or {}
            w.writerow([ps.get(x["portal"], {}).get("name", x["portal"]), os.path.basename(x["path"]),
                        RM.ROOMS.get(it.get("room", ""), ""), RM.EDITS.get(x["edit"], ""), x["notice"],
                        "sí" if x["in_image"] else "no"])
    return path


# ------------------------------------------------------------------ galería y entrega por Drive
def gallery_ref(doc: dict) -> str:
    return f"{doc['id']}:galeria"


def delivery_ref(doc: dict) -> str:
    return f"{doc['id']}:entrega"


def plan_gallery(cfg: str, doc: dict) -> dict:
    """Lo que saldría en la galería, sin tocar nada: {rows, out, notes}."""
    from collab.transport import module_share as MS
    rows = MK.photos(doc, 200)
    plan = MS.plan(cfg, [MS.Item(RM.item_path(doc, x), x["name"], source=RM.item_path(doc, x)) for x in rows])
    ok = {i.path for i in plan["ok"]}
    keep = [x for x in rows if RM.item_path(doc, x) in ok]
    notes = list(plan["notes"])
    comp = sum(1 for x in keep if RM.disclosure(x))
    if comp:
        notes.append(f"{RM.count(comp, 'imagen', 'imágenes')} con modificaciones virtuales: llevan el aviso al pie.")
    return {"rows": keep, "out": plan["out"], "notes": notes}


def publish_gallery(drive, cfg: str, doc: dict, title: str = "", profile: str = "", days="default",
                    progress=None, cancel=lambda: False) -> dict:
    """Manda (o pone al día) la galería con enlace; cada imagen compuesta con su aviso al pie."""
    import workspaces.photo_delivery as FD
    from collab.transport import module_share as MS
    plan = plan_gallery(cfg, doc)
    if not plan["rows"]:
        raise ValueError("No hay fotos elegidas que enviar.")
    tmp = temporales.carpeta("pf_inmo_")
    try:
        items = []
        for i, x in enumerate(plan["rows"]):
            if cancel():
                raise ValueError("Cancelado: no se ha enviado nada.")
            p = os.path.join(tmp, f"{i:04d}.jpg")
            FD.render(row_of(doc, x), p, GALLERY_PX, 92)          # el mejor acabado de la foto (RAW incluidos)
            rgb = _read(p)
            if RM.disclosure(x):
                _save_jpg(with_footer(rgb, RM.disclosure(x)), p)
            items.append(MS.Item(p, _name(i, x) + ".jpg", key=x["id"], source=RM.item_path(doc, x)))
            if progress:
                progress(i + 1, 2 * len(plan["rows"]))
        step = (lambda a, b, *_: progress(b + a, 2 * b)) if progress else None
        out = MS.publish(drive, cfg, MODULE, gallery_ref(doc), title or doc["name"], items, kind="gallery",
                         profile=profile, days=days, progress=step, prune=True, studio=doc["client"]["agency"])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    e = {"id": RM.new_id("g"), "at": time.time(), "ref": gallery_ref(doc), "link": out.get("link"),
         "url": out.get("url", ""), "title": title or doc["name"], "photos": [x["id"] for x in plan["rows"]]}
    doc["galleries"] = [g for g in doc["galleries"] if g.get("ref") != e["ref"]] + [e]
    RM.log(doc, f"Galería de {len(items)} fotos")
    out["out"], out["notes"] = plan["out"], plan["notes"]
    return out


def publish_delivery(drive, cfg: str, doc: dict, entry: dict, title: str = "", days="default",
                     progress=None) -> dict:
    """Sube a Drive los archivos de una entrega a portales ya hecha, tal cual (sin marca)."""
    from collab.transport import module_share as MS
    gone = [f for f in entry["files"] if not os.path.exists(f["path"])]
    if gone:
        raise ValueError("Faltan archivos de la entrega: vuelve a prepararla.")
    items = [MS.Item(f["path"], f"{f['portal']}/{os.path.basename(f['path'])}", key=f"{f['portal']}|{f['item']}",
                     source=RM.item_path(doc, RM.item(doc, f["item"])) if RM.item(doc, f["item"]) else f["path"],
                     final=True) for f in entry["files"]]
    out = MS.publish(drive, cfg, MODULE, delivery_ref(doc), title or doc["name"], items, kind="delivery",
                     profile="delivery", days=days, progress=progress, prune=True)
    entry["ref"], entry["url"] = delivery_ref(doc), out.get("url", "")
    if doc["status"] in ("captacion", "sesion", "edicion"):
        doc["status"] = "entregado"
    RM.log(doc, f"Entrega por Drive: {RM.count(len(items), 'archivo', 'archivos')}")
    return out
