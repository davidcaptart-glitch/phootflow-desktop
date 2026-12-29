"""La entrega de REAL ESTATE STUDIO a la agencia (lámina aprobada RealEstateEntrega, D-339, pantallas 5 y 6). Sin Qt.

Sobre la pieza común de siempre (`workspaces.photo_delivery.write_files`: el mejor acabado de cada foto, nunca amplía
ni pisa) y la de compartir (`collab.transport.module_share`, el camino común con los «no» de cada espacio).

- **Qué va** (`settings`): las fotos elegidas en el orden que se arrastra (`order`), a los tamaños `SIZES` (portales a
  2048 px de lado largo y numeradas en ese orden, imprenta a tamaño completo y 300 ppp, redes en vertical 4:5 de
  1080 px, escaparate = la ficha A3) y, para la agencia, el plano en PDF y en imagen y la ficha y el folleto (`INCLUDE`).
  Nombres con `NAMES` («01_salon-comedor.jpg»). Carpeta `<destino>/Entrega/…`. PhootFlow no sube nada a los portales.
- **El aviso de una imagen modificada va en la foto y en el archivo**: una franja dentro de la foto (no cambia su
  medida) y en los datos del archivo (EXIF ImageDescription y XMP dc:description). No se puede quitar.
- **La ubicación no va**: cada foto se escribe sin los datos de la cámara ni el sitio (`photo_delivery._write`).
- **Marcas de privacidad** que pone el usuario al revisar (`MARKS`; nada lo busca solo): un documento que se lee
  **impide preparar** hasta taparlo o cambiar la foto; el número del portal avisa si solo se enseña la zona.
- **Revisión** (`review`): lo que impide (`block`), lo que avisa (`warn`; la etiqueta energética que falta avisa, pero
  deja entregar) y lo que ya está bien (`ok`), y la lista «Compruébalo tú» (`CHECKLIST`), que no se comprueba sola.
- **Después de entregar** (`after`): qué fotos cambiaron después y rehacer solo esas (`redo`), el enlace y cuánto le
  queda, lo que comentó la agencia, y si la propiedad se vendió, quitar el enlace.
"""
from __future__ import annotations

import os
import shutil
import time

import realestate.delivery as DL
import realestate.marketing as MK
import realestate.model as RM

SIZES = {
    "portals": {"name": "Portales", "folder": "Portales", "spec": {"name": "Portales", "long_px": 2048},
                "text": "2048 px de lado largo, JPG, numeradas en este orden"},
    "print": {"name": "Imprenta", "folder": "Imprenta", "spec": {"name": "Imprenta"},
              "text": "A tamaño completo, 300 ppp"},
    "social": {"name": "Redes", "folder": "Redes", "spec": {"name": "Redes", "box": [1080, 1350], "ratio": True},
               "text": "Vertical 4:5, 1080 px"},
    "window": {"name": "Escaparate", "folder": "Escaparate", "spec": None, "text": "Ficha A3 con su foto grande"},
}
INCLUDE = {"photos": "Fotos para portales y para imprenta", "plan": "Plano en PDF y en imagen",
           "sheet": "Ficha y folleto"}
NAMES = {"n_room": "01_salon-comedor", "room_n": "salon-comedor_01", "name_n": "piso-calle-olmo_01"}
HOW = {"folder": "Carpeta", "drive": "Enlace de Drive"}
DRIVE_DAYS = 90
ROOT = "Entrega"
PRINT_DPI = 300
MARKS = {"document": "Se lee un documento", "house_number": "Se ve el número del portal"}
CHECKLIST = ("No se ven fotos de la familia ni documentos",
             "No se leen matrículas",
             "No sale nadie, tampoco en los espejos",
             "Nada dice dónde están las llaves o la alarma")
NOT_UPLOADED = "PhootFlow no sube nada a los portales: los archivos los subes tú."
LOCATION_OK = "La ubicación no va dentro de los archivos"
LOCATION_WHY = "Se quita el lugar que guarda la cámara"


# ------------------------------------------------------------------ ajustes de la entrega
def settings(doc: dict) -> dict:
    """Los ajustes de la entrega en la propiedad (`doc["handover"]`), limpios: lo que no vale vuelve a lo de fábrica."""
    h = doc.get("handover") if isinstance(doc.get("handover"), dict) else {}
    ids = {x["id"] for x in RM.items(doc)}
    out = {
        "order": [i for i in h.get("order") or [] if i in ids],
        "sizes": [k for k in h.get("sizes") or ["portals", "print"] if k in SIZES],
        "include": [k for k in h.get("include") or list(INCLUDE) if k in INCLUDE],
        "how": h.get("how") if h.get("how") in HOW else "folder",
        "dest": str(h.get("dest") or ""),
        "names": h.get("names") if h.get("names") in NAMES else "n_room",
        "checked": [c for c in h.get("checked") or [] if c in CHECKLIST],
    }
    doc["handover"] = out
    return out


def set_option(doc: dict, key: str, value) -> dict:
    s = settings(doc)
    s[key] = value
    doc["handover"] = s
    return settings(doc)


def photos(doc: dict) -> list[dict]:
    """Las fotos que van (las elegidas, con el resultado más nuevo), en el orden de la entrega."""
    xs = MK.photos(doc, 500)
    order = {i: n for n, i in enumerate(settings(doc)["order"])}
    return sorted(xs, key=lambda x: (order.get(x["id"], len(order)), xs.index(x)))


def move(doc: dict, iid: str, to: int) -> list[str]:
    """Arrastrar una foto a la posición `to` (0 = la primera)."""
    ids = [x["id"] for x in photos(doc)]
    if iid not in ids:
        return ids
    ids.remove(iid)
    ids.insert(max(0, min(to, len(ids))), iid)
    set_option(doc, "order", ids)
    return ids


def _slug(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    out = "".join(c if c.isalnum() else "-" for c in s)
    while "--" in out:
        out = out.replace("--", "-")
    return out.strip("-") or "foto"


def name_for(doc: dict, i: int, x: dict, names: str | None = None) -> str:
    """El nombre del archivo sin extensión: «01_salon-comedor»."""
    names = names or settings(doc)["names"]
    room = _slug(RM.ROOMS.get(x["room"], "") if x["room"] else "") if x["room"] else "foto"
    n = f"{i + 1:02d}"
    if names == "room_n":
        return f"{room}_{n}"
    if names == "name_n":
        return f"{_slug(doc['name'])}_{n}"
    return f"{n}_{room}"


def dest_root(doc: dict) -> str:
    s = settings(doc)
    return os.path.join(s["dest"], ROOT) if s["dest"] else ""


def example_path(doc: dict) -> str:
    """«Piso calle Olmo › Entrega › Portales › 01_salon-comedor.jpg»."""
    ph = photos(doc)
    s = settings(doc)
    size = next((k for k in s["sizes"] if SIZES[k]["spec"]), "portals")
    first = name_for(doc, 0, ph[0]) + ".jpg" if ph else "01_salon-comedor.jpg"
    top = os.path.basename(os.path.normpath(s["dest"])) if s["dest"] else doc["name"]
    return " › ".join((top, ROOT, SIZES[size]["folder"], first))


# ------------------------------------------------------------------ marcas de privacidad (las pone el usuario)
def marks(x: dict) -> list[str]:
    return [m for m in x.get("privacy") or [] if m in MARKS]


def set_mark(doc: dict, iid: str, mark: str, on: bool = True) -> list[str]:
    if mark not in MARKS:
        raise ValueError(f"Marca desconocida: {mark}")
    x = RM.item(doc, iid)
    if x is None:
        raise ValueError("No está esa foto.")
    cur = [m for m in marks(x) if m != mark] + ([mark] if on else [])
    x["privacy"] = cur
    return cur


def _where(x: dict) -> str:
    room = RM.ROOMS.get(x["room"], "") if x["room"] else ""
    if not room:
        return f"«{x['name']}»"
    return ("de la " if room.lower().endswith(("a", "ción")) else "del ") + room.lower()


# ------------------------------------------------------------------ revisión
def review(doc: dict) -> dict:
    """{block, warn, ok}: cada uno [{title, text, action, item}]. Con algo en `block`, no se prepara."""
    s = settings(doc)
    ph = photos(doc)
    block, warn, ok = [], [], []
    if not ph:
        block.append({"title": "No hay fotos elegidas", "text": "Elígelas en Selección.", "action": "select",
                      "item": ""})
    if not s["sizes"] and "photos" in s["include"]:
        block.append({"title": "No hay ningún tamaño elegido", "text": "Elige al menos uno en «A qué tamaño».",
                      "action": "", "item": ""})
    if not s["include"]:
        block.append({"title": "No va nada para la agencia", "text": "Marca qué le llega.", "action": "", "item": ""})
    if s["how"] == "folder" and not s["dest"]:
        block.append({"title": "Falta la carpeta de la entrega", "text": "Elige dónde se guarda.", "action": "dest",
                      "item": ""})
    for x in ph:
        m = marks(x)
        if "document" in m:
            block.append({"title": f"En la foto {_where(x)} se lee un documento",
                          "text": "Lo marcaste tú al revisar. Tápalo o cambia la foto.", "action": "edits",
                          "item": x["id"]})
        if "house_number" in m and doc["address_show"] != "full":
            warn.append({"title": f"La foto {_where(x)} enseña el número del portal",
                         "text": "Has elegido enseñar solo la zona." if doc["address_show"] == "zone"
                         else "Has elegido enseñar solo la calle.", "action": "view", "item": x["id"]})
    if MK.missing_energy(doc):
        warn.append({"title": "Falta la etiqueta energética", "text": RM.ENERGY_NOTE, "action": "energy", "item": ""})
    if "plan" in s["include"] and not MK.plan_image(doc):
        warn.append({"title": "No hay plano con estancias", "text": "Guárdalo en Planos, o no irá.", "action": "plans",
                     "item": ""})
    comp = [x for x in ph if RM.disclosure(x)]
    if comp:
        ok.append({"title": f"{len(comp)} {'foto modificada lleva' if len(comp) == 1 else 'fotos modificadas llevan'}"
                   " su aviso", "text": "El aviso va dentro de la foto y también en los datos del archivo.",
                   "action": "", "item": comp[0]["id"]})
    ok.append({"title": LOCATION_OK, "text": LOCATION_WHY, "action": "", "item": ""})
    return {"block": block, "warn": warn, "ok": ok}


def can_prepare(doc: dict) -> bool:
    return not review(doc)["block"]


# ------------------------------------------------------------------ el aviso dentro de la foto y en el archivo
def with_notice(rgb, text: str):
    """La foto con el aviso en una franja dentro de ella, abajo (misma medida: vale para 4:5 y para los portales)."""
    import numpy as np
    from PIL import Image, ImageDraw
    from realestate.plans import _font
    h, w = rgb.shape[:2]
    fs = max(12, int(min(w, h * 1.3) / 60))
    band = int(fs * 2.2)
    im = Image.fromarray(np.ascontiguousarray(rgb)).convert("RGBA")
    over = Image.new("RGBA", im.size, (0, 0, 0, 0))
    dr = ImageDraw.Draw(over)
    dr.rectangle((0, h - band, w, h), fill=(16, 20, 28, 200))
    f = _font(fs)
    dr.text((fs, h - band + (band - fs) / 2 - fs * 0.15), text, font=f, fill=(245, 245, 245, 255))
    return np.asarray(Image.alpha_composite(im, over).convert("RGB"))


def put_notice(path: str, text: str, dpi: int = 0) -> None:
    """El aviso en los datos del archivo (EXIF ImageDescription y XMP dc:description), sin volver a comprimir; `dpi`
    pone la resolución de la cabecera JFIF (300 para la imprenta)."""
    from xml.sax.saxutils import escape

    from PIL import Image
    with open(path, "rb") as f:
        data = f.read()
    if data[:2] != b"\xff\xd8":
        raise ValueError("No es un JPG.")
    at = 2
    if data[2:4] == b"\xff\xe0":
        n = int.from_bytes(data[4:6], "big")
        if dpi and data[6:11] == b"JFIF\0":                        # unidades = ppp, densidad x e y
            data = data[:13] + b"\x01" + dpi.to_bytes(2, "big") * 2 + data[18:]
        at = 4 + n
    if not text:
        if dpi:
            with open(path + ".part", "wb") as f:
                f.write(data)
            os.replace(path + ".part", path)
        return
    ex = Image.Exif()
    ex[0x010E] = text.encode("utf-8")             # en UTF-8, como lo leen Windows, Lightroom y los navegadores
    exif = ex.tobytes()
    exif = exif if exif.startswith(b"Exif") else b"Exif\0\0" + exif
    t = escape(text)
    xmp = ('<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?><x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF '
           'xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description rdf:about="" '
           'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:description><rdf:Alt><rdf:li xml:lang="x-default">'
           f'{t}</rdf:li></rdf:Alt></dc:description></rdf:Description></rdf:RDF></x:xmpmeta>'
           '<?xpacket end="w"?>').encode("utf-8")
    seg = b"".join(b"\xff\xe1" + (len(x) + 2).to_bytes(2, "big") + x
                   for x in (exif, b"http://ns.adobe.com/xap/1.0/\0" + xmp))
    with open(path + ".part", "wb") as f:
        f.write(data[:at] + seg + data[at:])
    os.replace(path + ".part", path)


def read_notice(path: str) -> str:
    """Lo que dicen los datos del archivo (para comprobarlo): el XMP; si no, el EXIF."""
    import re
    from xml.sax.saxutils import unescape

    from PIL import Image
    with open(path, "rb") as f:
        head = f.read(1 << 18)
    m = re.search(rb"<dc:description><rdf:Alt><rdf:li[^>]*>(.*?)</rdf:li>", head, re.S)
    if m:
        return unescape(m.group(1).decode("utf-8"))
    with Image.open(path) as im:
        return str(im.getexif().get(0x010E, ""))


def _finish(path: str, x: dict, size: str) -> None:
    warn = RM.disclosure(x)
    if warn:
        DL._save_jpg(with_notice(DL._read(path), warn), path)
    put_notice(path, warn, PRINT_DPI if size == "print" else 0)


# ------------------------------------------------------------------ preparar
def _sig(doc: dict, x: dict) -> list:
    """Huella de una foto que va: el archivo, su acabado (Studio y Edits junto a la foto) y su aviso."""
    import edits_engine as EE
    import studio_engine as SE
    import workspaces.photo_delivery as FD
    p = RM.item_path(doc, x)
    folder = os.path.dirname(p)
    try:
        how, src = FD.finished(DL.row_of(doc, x))
    except Exception:  # noqa: BLE001 - sin acabado legible cuenta el archivo
        how, src = "base", p
    out = [x["id"], x["edit"], RM.disclosure(x), how]
    for q in (p, src, EE.doc_path(folder, p), SE.settings_file(folder, p)):
        try:
            s = os.stat(q)
            out += [round(s.st_mtime, 3), s.st_size]
        except OSError:
            out += [0, 0]
    return out


def _rows(doc, xs):
    return [DL.row_of(doc, x) for x in xs]


def _write_photos(doc, entry, xs, index, progress, cancel, known):
    import workspaces.photo_delivery as FD
    s = entry["settings"]
    root = entry["root"]
    by_path = {RM.item_path(doc, x): x for x in xs}
    specs = {k: SIZES[k]["spec"] for k in s["sizes"] if SIZES[k]["spec"] and "photos" in s["include"]}
    if not specs:
        return [], []
    res = FD.write_files(_rows(doc, xs), specs,
                         lambda r, i, k: os.path.join(root, SIZES[k]["folder"],
                                                      name_for(doc, index[by_path[r["path"]]["id"]],
                                                               by_path[r["path"]], s["names"]) + ".jpg"),
                         known, progress=progress, cancel=cancel)
    files = []
    for f in res["files"]:
        x = by_path[f["source"]]
        _finish(f["path"], x, f["profile"])
        st = os.stat(f["path"])
        files.append({"path": f["path"], "source": f["source"], "size_key": f["profile"], "item": x["id"],
                      "n": index[x["id"]],
                      "notice": RM.disclosure(x), "size": st.st_size, "mtime": st.st_mtime})
    entry["cancelled"] = entry.get("cancelled") or res["cancelled"]
    return files, _base_note(doc, xs, res["notes"]) + [f"{n}: {e}" for n, e in res["errors"]]


def _base_note(doc, xs, notes) -> list[str]:
    """Las notas de la entrega con «N sin editar» contando solo las originales sin acabado: un HDR, una perspectiva o
    una luz ya es el acabado (la nota común los contaba como «con el revelado de partida»)."""
    import workspaces.photo_delivery as FD
    head = FD.BASE_NOTE.split("{n}")[1][:20]
    out = [n for n in notes if head not in n]
    base = 0
    for x in xs:
        if x["derived_from"]:
            continue
        try:
            base += FD.finished(DL.row_of(doc, x))[0] == "base"
        except Exception:  # noqa: BLE001 - sin acabado legible: cuenta como sin editar
            base += 1
    return ([FD.BASE_NOTE.format(n=base)] if base else []) + out


def _plan_files(doc, root) -> list[dict]:
    from PIL import Image
    src = MK.plan_image(doc)
    if not src:
        return []
    os.makedirs(os.path.join(root, "Plano"), exist_ok=True)
    png = os.path.join(root, "Plano", "plano.png")
    pdf = os.path.join(root, "Plano", "plano.pdf")
    shutil.copyfile(src, png + ".part")
    os.replace(png + ".part", png)
    with Image.open(src) as im:
        im.convert("RGB").save(pdf + ".part", "PDF", resolution=150)
    os.replace(pdf + ".part", pdf)
    return [{"path": png, "size_key": "plan"}, {"path": pdf, "size_key": "plan"}]


def _material(cfg, doc, root, s) -> tuple[list[dict], list[str]]:
    out, notes = [], []
    want = (["sheet", "brochure"] if "sheet" in s["include"] else []) + (["window"] if "window" in s["sizes"] else [])
    for kind in want:
        folder = os.path.join(root, SIZES["window"]["folder"] if kind == "window" else "Ficha y folleto")
        os.makedirs(folder, exist_ok=True)
        e = MK.latest(doc, kind)
        if not (e and e["sig"] == MK.signature(doc) and os.path.isfile(e["path"])):
            MK.make(cfg, doc, kind, (e or {}).get("style") or "")
            e = doc["deliveries"][-1]
        name = {"sheet": "ficha.pdf", "brochure": "folleto.pdf", "window": "ficha-A3.pdf"}[kind]
        path = os.path.join(folder, name)
        MK.export_pdf(e["path"], path + ".part.pdf")
        os.replace(path + ".part.pdf", path)
        out.append({"path": path, "size_key": kind})
    return out, notes


def prepare(cfg: str, doc: dict, progress=None, cancel=lambda: False) -> dict:
    """Escribe la entrega en `<destino>/Entrega/` y la apunta en `doc["deliveries"]` (what = «handover»). Con algo que
    impide (`review`), no hace nada y lo dice."""
    rv = review(doc)
    if rv["block"]:
        raise ValueError("Antes de preparar: " + "; ".join(b["title"] for b in rv["block"]) + ".")
    s = dict(settings(doc))
    root = dest_root(doc)
    os.makedirs(root, exist_ok=True)
    xs = photos(doc)
    index = {x["id"]: i for i, x in enumerate(xs)}
    entry = {"id": RM.new_id("h"), "kind": "delivery", "what": "handover", "t": time.time(), "dest": s["dest"],
             "root": root, "settings": s, "files": [], "notes": [], "cancelled": False,
             "sigs": {x["id"]: _sig(doc, x) for x in xs}, "order": [x["id"] for x in xs]}
    files, notes = _write_photos(doc, entry, xs, index, progress, cancel, _known(doc))
    if not entry["cancelled"]:
        if "plan" in s["include"]:
            files += _plan_files(doc, root)
        more, n2 = _material(cfg, doc, root, s)
        files += more
        notes += n2
    entry["files"], entry["notes"] = files, notes
    doc["deliveries"].append(entry)
    if doc["status"] in ("captacion", "sesion", "edicion"):
        doc["status"] = "entregado"
    RM.log(doc, f"Entrega preparada: {RM.count(len(files), 'archivo', 'archivos')}" + (" (cancelada)" if entry["cancelled"] else ""))
    return entry


def _known(doc: dict) -> dict:
    out = {}
    for e in doc["deliveries"]:
        if e.get("what") == "handover":
            for f in e.get("files") or []:
                out[os.path.normcase(f["path"])] = f
    return out


def latest(doc: dict) -> dict | None:
    xs = [e for e in doc["deliveries"] if e.get("what") == "handover"]
    return max(xs, key=lambda e: e["t"]) if xs else None


def changed(doc: dict, entry: dict) -> list[dict]:
    """Las fotos de la entrega que han cambiado después (otro acabado, otro aviso, otra versión del archivo)."""
    now = {x["id"]: x for x in photos(doc)}
    return [now[i] for i in entry.get("order") or [] if i in now and _sig(doc, now[i]) != entry["sigs"].get(i)]


def redo(cfg: str, doc: dict, entry: dict, ids=None, progress=None, cancel=lambda: False) -> list[dict]:
    """«Ponerla al día»: rehace solo esas fotos, en el mismo sitio y con el mismo nombre. Lo demás no se toca."""
    xs = [x for x in changed(doc, entry) if ids is None or x["id"] in ids]
    if not xs:
        return []
    index = {i: n for n, i in enumerate(entry["order"])}
    known = {os.path.normcase(f["path"]): f for f in entry["files"]}
    files, notes = _write_photos(doc, entry, xs, index, progress, cancel, known)
    done = {(f["item"], f["size_key"]) for f in files}
    entry["files"] = [f for f in entry["files"] if (f.get("item"), f["size_key"]) not in done] + files
    for x in xs:
        entry["sigs"][x["id"]] = _sig(doc, x)
    entry["notes"] = entry.get("notes", []) + notes
    entry["redone"] = entry.get("redone", []) + [{"t": time.time(), "items": [x["id"] for x in xs]}]
    RM.log(doc, f"Entrega puesta al día: {RM.count(len(xs), 'foto', 'fotos')}")
    return files


# ------------------------------------------------------------------ compartir y después
def share_items(doc: dict, entry: dict):
    from collab.transport import module_share as MS
    gone = [f for f in entry["files"] if not os.path.exists(f["path"])]
    if gone:
        raise ValueError("Faltan archivos de la entrega: vuelve a prepararla.")
    out = []
    for f in entry["files"]:
        rel = os.path.relpath(f["path"], entry["root"]).replace(os.sep, "/")
        x = RM.item(doc, f.get("item", "")) if f.get("item") else None
        out.append(MS.Item(f["path"], rel, key=rel, source=RM.item_path(doc, x) if x else f["path"], final=True))
    return out


def share(drive, cfg: str, doc: dict, entry: dict, title: str = "", days=DRIVE_DAYS, comments: bool = True,
          progress=None) -> dict:
    """Sube la entrega tal cual a Drive con un enlace (ver, descargar y comentar; caduca a los `days` días), por el
    camino común (`module_share.publish`: lo que alguien dijo que no, no sale)."""
    from collab.transport import module_share as MS
    out = MS.publish(drive, cfg, DL.MODULE, DL.delivery_ref(doc), title or doc["name"], share_items(doc, entry),
                     kind="delivery", profile="delivery", days=days, comments=comments, progress=progress,
                     prune=True)
    entry["ref"], entry["url"], entry["sent"] = DL.delivery_ref(doc), out.get("url", ""), time.time()
    RM.log(doc, f"Entrega por Drive: {RM.count(len(entry['files']), 'archivo', 'archivos')}")
    return out


def link(cfg: str, doc: dict) -> dict | None:
    import workspaces.photo_delivery as FD
    xs = FD.links(cfg, DL.MODULE, [DL.delivery_ref(doc)])
    return xs[0] if xs else None


def days_left(rec: dict | None, now: float | None = None) -> int | None:
    if not rec or not rec.get("expires_at"):
        return None
    return max(0, int((float(rec["expires_at"]) - (now or time.time())) // 86400))


def comments(cfg: str, doc: dict, entry: dict) -> list[dict]:
    """Lo que ha comentado la agencia en el enlace, con el número de la foto si es de una."""
    import workspaces.photo_delivery as FD
    rec = link(cfg, doc)
    if not rec:
        return []
    out = []
    for it in FD.answers(cfg, DL.MODULE, [rec.get("id")]):
        n = None
        for f in entry["files"]:
            if f.get("item") and os.path.basename(f["path"]) in str(it.get("file_name") or it.get("name") or ""):
                n = f["n"] + 1
        out.append(dict(it, photo_n=n))
    return out


def after(cfg: str, doc: dict) -> dict:
    """Lo de «Después de entregar»: {entry, files, link, days, comments, sold, changed}."""
    e = latest(doc)
    if e is None:
        return {}
    rec = link(cfg, doc)
    active = bool(rec and not rec.get("revoked_at") and rec.get("status") not in ("expired", "revoked"))
    return {"entry": e, "files": len(e["files"]), "link": rec if active else None, "days": days_left(rec),
            "comments": comments(cfg, doc, e) if active else [],
            "sold": doc["status"] in ("vendido", "alquilado", "retirado") and active,
            "changed": changed(doc, e)}


def take_down(drive, cfg: str, doc: dict, why: str = "Vendido") -> None:
    import workspaces.photo_delivery as FD
    rec = link(cfg, doc)
    if rec:
        FD.close(cfg, drive, rec, why)
        RM.log(doc, "Enlace de la entrega quitado")
