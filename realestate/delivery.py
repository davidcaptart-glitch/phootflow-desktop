"""Galería y entrega de REAL ESTATE STUDIO (F7). Sin Qt.

Nada propio que no exista ya: la galería y la entrega por Drive son `collab.transport.module_share` (lo mismo que
PORTRAIT y CELEBRATION: marca, caducidad, «Enlaces compartidos», bandeja de comentarios); aquí solo se dice qué va.

- **Qué va**: las fotos elegidas, con el resultado más nuevo en lugar de su original (`marketing.photos`).
- **Aviso de composición al pie**: una imagen `composite` o `generative` lleva su aviso (`model.disclosure`) en una
  franja al pie de la propia imagen en la galería y en la web de la agencia. En los portales **solo si el portal admite
  texto encima** (`overlay` del perfil); si no o no se sabe, el aviso va en `aviso_para_el_anuncio.txt` y en la lista
  CSV para ponerlo en el texto del anuncio, y la foto sale limpia.
- **Portales** (`assets/realestate/portales.json`, mismo formato que las tiendas de PRODUCT: página oficial, fecha y
  «sin comprobar»; los del usuario en `inmobiliaria\\portales\\<id>.json` mandan por id): la foto se reduce al ancho del
  portal (nunca se amplía ni se recorta) y va a `<destino>/Portales/<portal>/<nn>-<estancia>.jpg`. Nunca pisa un
  archivo que no hizo esta entrega (« 2»). Se puede cancelar: lo hecho queda apuntado.
- La entrega final por Drive sube esos archivos tal cual (sin marca, `final=True`).
"""
from __future__ import annotations

import csv
import json
import os
import shutil
import tempfile
import time

import cv2
import numpy as np

import realestate.marketing as MK
import realestate.model as RM

MODULE = "realestate"
PORTALES = "Portales"
GALLERY_PX = 2048
JPEG_Q = 90
STATE = ".phootflow_entrega.json"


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


def _width(rgb: np.ndarray, w: int) -> np.ndarray:
    h0, w0 = rgb.shape[:2]
    if w0 <= w:
        return rgb                                    # nunca se amplía
    return cv2.resize(rgb, (w, round(h0 * w / w0)), interpolation=cv2.INTER_AREA)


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
def _state(dest: str) -> dict:
    try:
        with open(os.path.join(dest, PORTALES, STATE), encoding="utf-8") as f:
            st = json.load(f)
        return st if isinstance(st, dict) and isinstance(st.get("made"), dict) else {"made": {}}
    except (OSError, ValueError):
        return {"made": {}}


def _target(folder: str, base: str, st: dict, key: str) -> str:
    old = st["made"].get(key)
    if old and os.path.exists(old):
        return old
    p, n = os.path.join(folder, base + ".jpg"), 2
    mine = set(st["made"].values())
    while os.path.exists(p) and p not in mine:
        p, n = os.path.join(folder, f"{base} {n}.jpg"), n + 1
    return p


def export_portals(cfg: str, doc: dict, dest: str, portal_ids, progress=None, cancel=lambda: False) -> dict:
    """Las fotos elegidas a la medida de cada portal. Devuelve la entrada guardada en `doc["deliveries"]`."""
    ps = portals(cfg)
    rows = MK.photos(doc, 200)
    if not rows:
        raise ValueError("No hay fotos elegidas.")
    root = os.path.join(dest, PORTALES)
    os.makedirs(root, exist_ok=True)
    st = _state(dest)
    files, notes, n, total = [], [], 0, len(rows) * len(portal_ids)
    cancelled = False
    for pid in portal_ids:
        p = ps[pid]
        folder = os.path.join(root, "".join(c for c in p["name"] if c.isalnum() or c in " .-_").strip())
        os.makedirs(folder, exist_ok=True)
        listing = []
        for i, x in enumerate(rows):
            if cancel():
                cancelled = True
                break
            rgb = _width(_read(RM.item_path(doc, x)), p["width_px"])
            warn = RM.disclosure(x)
            if warn and p.get("overlay") is True:
                rgb = with_footer(rgb, warn)
            key = f"{pid}|{x['id']}"
            out = _target(folder, _name(i, x), st, key)
            _save_jpg(rgb, out)
            st["made"][key] = out
            files.append({"portal": pid, "item": x["id"], "path": out, "edit": x["edit"],
                          "notice": warn, "in_image": bool(warn and p.get("overlay") is True)})
            if warn and p.get("overlay") is not True:
                listing.append(f"{os.path.basename(out)}: {warn}")
            n += 1
            if progress:
                progress(n, total)
        if listing:
            with open(os.path.join(folder, "aviso_para_el_anuncio.txt"), "w", encoding="utf-8") as f:
                f.write("Pon este aviso en el texto del anuncio (el portal no admite texto sobre la foto o no "
                        "se ha comprobado):\n\n" + "\n".join(listing) + "\n")
            notes.append(f"{p['name']}: {len(listing)} imagen(es) con modificaciones; el aviso va en "
                         "«aviso_para_el_anuncio.txt», no sobre la foto.")
        if cancelled:
            break
    with open(os.path.join(root, STATE), "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    write_csv(doc, files, os.path.join(root, "lista.csv"))
    entry = {"id": RM.new_id("e"), "kind": "delivery", "what": "portals", "t": time.time(), "dest": dest,
             "portals": list(portal_ids), "files": files, "cancelled": cancelled, "notes": notes}
    doc["deliveries"].append(entry)
    RM.log(doc, f"Fotos para portales: {len(files)} archivo(s)" + (" (cancelado)" if cancelled else ""))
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
        notes.append(f"{comp} imagen(es) con modificaciones virtuales: llevan el aviso al pie.")
    return {"rows": keep, "out": plan["out"], "notes": notes}


def publish_gallery(drive, cfg: str, doc: dict, title: str = "", profile: str = "", days="default",
                    progress=None, cancel=lambda: False) -> dict:
    """Manda (o pone al día) la galería con enlace; cada imagen compuesta con su aviso al pie."""
    from collab.transport import module_share as MS
    plan = plan_gallery(cfg, doc)
    if not plan["rows"]:
        raise ValueError("No hay fotos elegidas que enviar.")
    tmp = tempfile.mkdtemp(prefix="pf_inmo_")
    try:
        items = []
        for i, x in enumerate(plan["rows"]):
            if cancel():
                raise ValueError("Cancelado: no se ha enviado nada.")
            rgb = _width(_read(RM.item_path(doc, x)), GALLERY_PX)
            if RM.disclosure(x):
                rgb = with_footer(rgb, RM.disclosure(x))
            p = os.path.join(tmp, f"{i:04d}.jpg")
            _save_jpg(rgb, p)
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
    RM.log(doc, f"Entrega por Drive: {len(items)} archivo(s)")
    return out
