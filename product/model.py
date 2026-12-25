"""Proyecto de PRODUCT STUDIO (sin Qt).

El proyecto (`.pfproduct`) se guarda con el almacén común de los workspaces (`product/store.py`), y sus fotos en
una **carpeta de fotos** que elige el usuario (`folder`): las importadas se copian a `<folder>/Originales/<producto>/`
(el archivo de partida no se toca ni se mueve) y STUDIO y EDITS guardan sus ajustes junto a ellas, en `.phootflow/`,
como con cualquier carpeta. El proyecto solo guarda fichas de
`flow_assets` (ruta, fecha y tamaño, para saber si una foto cambió o desapareció) y relaciones:

    {"format": "phootflow-product", "version": 1, "id", "name", "created", "modified",
     "folder", "brand", "client", "collection", "category", "notes",
     "assets": {id: ficha de flow_assets + "rel" (ruta relativa a `folder`) + "source" (de dónde se copió)},
     "products": [producto], "scenes": [], "outputs": []}

    producto = {"id", "name", "sku", "category" ("" = la del proyecto), "attributes": [[clave, valor]],
                "variants": [{"id", "name", "attributes": [[clave, valor]]}], "tags", "notes", "created",
                "images": [imagen]}
    imagen   = {"id", "asset", "role", "origin", "variant" (id o ""), "angle", "notes", "added",
                "workflow" (flujo de fotografía aplicado o ""), "cutout" (ajustes del recorte o None),
                "derived_from" (id de la imagen de la que sale o ""), "process" ("" o "cutout")}

Una imagen **derivada** (el recorte de otra, en `<folder>/Recortes/<producto>/`) sabe de qué imagen sale y con qué
proceso; se rehace al volver a guardar el recorte y nunca sustituye a la foto de partida.

El **origen** de cada imagen dice qué es documental (foto o foto editada) y qué no (generada con IA, render 3D,
reconstrucción aproximada): nunca se presenta una imagen generada como fotografía del producto real.
`scenes` y `outputs` se rellenan en las fases siguientes (docs/product_studio_arquitectura.md §5).
"""
from __future__ import annotations

import copy
import os
import re
import shutil
import time
import uuid

import flow_assets as FA

FORMAT = "phootflow-product"
VERSION = 1
EXT = ".pfproduct"
ORIGINALS = "Originales"
CUTOUTS = "Recortes"
SCENES = "Escenas"
PROCESSES = {"cutout": "Recorte del fondo", "scene": "Escena de producto"}
# Ajustes del recorte de una foto (product/cutout.py los aplica). Los píxeles del producto no se tocan nunca: el
# recorte solo decide la transparencia.
CUTOUT_METHODS = {"ai": "IA (IS-Net)", "classic": "Clásico (sin IA)"}
CUTOUT_DEFAULTS = {"method": "ai", "edge": True, "shift": 0.0, "feather": 0.0, "smooth": 0.0, "fill": True,
                   "largest": True, "strokes": []}
MAX_STROKES = 400
MAX_POINTS = 4000

# Papel de cada imagen dentro de la ficha del producto (los de una tienda online y los de trabajo)
ROLES = {
    "principal": "Imagen principal", "secundaria": "Imagen secundaria", "detalle": "Detalle",
    "escala": "Escala", "uso": "En uso", "comparativa": "Comparativa", "caracteristicas": "Características",
    "promocional": "Promocional", "referencia": "Referencia",
}
# De dónde sale la imagen. Solo «photo» y «edited» son documentales.
ORIGINS = {
    "photo": "Fotografía", "edited": "Fotografía editada", "generated": "Generada con IA (conceptual)",
    "render3d": "Render de un modelo 3D", "approx3d": "Reconstrucción 3D aproximada",
}
DOCUMENTARY = ("photo", "edited")
IMAGE_KINDS = ("photo", "image")
MAX_TEXT = 4000


def new_id(prefix: str = "p") -> str:
    return prefix + uuid.uuid4().hex[:10]


def _num(v, default=None):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return default if v != v else v


def _txt(v, n: int = 200) -> str:
    return str(v if v is not None else "").strip()[:n]


def _pairs(v) -> list[list[str]]:
    """Atributos como lista ordenada de [clave, valor]; sin claves vacías ni repetidas."""
    out, seen = [], set()
    for x in v if isinstance(v, (list, tuple)) else []:
        if isinstance(x, (list, tuple)) and len(x) == 2:
            k, val = _txt(x[0], 80), _txt(x[1], 400)
            if k and k.lower() not in seen:
                seen.add(k.lower())
                out.append([k, val])
    return out


def _id(v, prefix: str) -> str:
    return v if isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9_-]{3,40}", v) else new_id(prefix)


def new_project(name: str = "Proyecto sin título", category: str = "otros", folder: str = "") -> dict:
    now = time.time()
    return normalize({"format": FORMAT, "version": VERSION, "name": name, "created": now, "modified": now,
                      "category": category, "folder": folder})


def _stroke(st) -> dict | None:
    if not isinstance(st, dict) or st.get("op") not in ("add", "remove"):
        return None
    pts = []
    for q in st.get("pts") or []:
        if isinstance(q, (list, tuple)) and len(q) in (2, 3):     # 3.º = parte del radio con la presión del lápiz
            u, v = _num(q[0]), _num(q[1])
            if u is not None and v is not None:
                p = [round(min(1.5, max(-0.5, u)), 5), round(min(1.5, max(-0.5, v)), 5)]
                k = _num(q[2]) if len(q) == 3 else None
                if k is not None:
                    p.append(round(min(1.0, max(0.05, k)), 3))
                pts.append(p)
    if not pts:
        return None
    r = _num(st.get("r"), 0.02)
    return {"op": st["op"], "r": round(min(0.25, max(0.001, r)), 5), "pts": pts[:MAX_POINTS]}


def clean_cutout(c) -> dict | None:
    """Ajustes del recorte saneados (None = la foto no se ha recortado)."""
    if not isinstance(c, dict):
        return None
    d = dict(CUTOUT_DEFAULTS)
    d["method"] = c.get("method") if c.get("method") in CUTOUT_METHODS else "ai"
    for k in ("edge", "fill", "largest"):
        d[k] = bool(c.get(k, CUTOUT_DEFAULTS[k]))
    d["shift"] = min(20.0, max(-20.0, _num(c.get("shift"), 0.0)))      # px a 1000 px de lado largo: + crece
    d["feather"] = min(20.0, max(0.0, _num(c.get("feather"), 0.0)))    # px a 1000 px
    d["smooth"] = min(100.0, max(0.0, _num(c.get("smooth"), 0.0)))     # 0..100
    d["strokes"] = [x for x in (_stroke(st) for st in (c.get("strokes") or [])[:MAX_STROKES]) if x]
    return d


def _image(x: dict, variants: set) -> dict | None:
    if not isinstance(x, dict) or not isinstance(x.get("asset"), str):
        return None
    return {"id": _id(x.get("id"), "i"), "asset": x["asset"],
            "role": x.get("role") if x.get("role") in ROLES else "secundaria",
            "origin": x.get("origin") if x.get("origin") in ORIGINS else "photo",
            "variant": x.get("variant") if x.get("variant") in variants else "",
            "angle": _txt(x.get("angle"), 60), "notes": _txt(x.get("notes"), MAX_TEXT),
            "added": _num(x.get("added"), time.time()),
            "workflow": _txt(x.get("workflow"), 40), "cutout": clean_cutout(x.get("cutout")),
            "scene": _scene(x.get("scene")),
            "derived_from": _txt(x.get("derived_from"), 40), "made_from": _txt(x.get("made_from"), 200),
            "process": x.get("process") if x.get("process") in PROCESSES else ""}


def _product(p: dict, assets: dict) -> dict | None:
    if not isinstance(p, dict):
        return None
    variants, vids = [], set()
    for v in p.get("variants") or []:
        if isinstance(v, dict) and _txt(v.get("name")):
            vid = _id(v.get("id"), "v")
            if vid not in vids:
                vids.add(vid)
                variants.append({"id": vid, "name": _txt(v.get("name"), 120), "attributes": _pairs(v.get("attributes"))})
    images, iids = [], set()
    for x in p.get("images") or []:
        im = _image(x, vids)
        if im and im["asset"] in assets and im["id"] not in iids:
            iids.add(im["id"])
            images.append(im)
    return {"id": _id(p.get("id"), "p"), "name": _txt(p.get("name"), 120) or "Producto sin nombre",
            "sku": _txt(p.get("sku"), 80), "category": _txt(p.get("category"), 60),
            "attributes": _pairs(p.get("attributes")), "variants": variants,
            "tags": [t for t in (_txt(t, 40) for t in p.get("tags") or []) if t][:40],
            "notes": _txt(p.get("notes"), MAX_TEXT), "created": _num(p.get("created"), time.time()),
            "images": images}


def normalize(doc: dict) -> dict:
    """Completa y sanea un proyecto leído de disco (o recién creado). No inventa productos ni borra fichas."""
    if not isinstance(doc, dict) or doc.get("format") not in (None, FORMAT):
        raise ValueError("No es un proyecto de PRODUCT STUDIO.")
    if int(_num(doc.get("version"), VERSION)) > VERSION:
        raise ValueError("Este proyecto es de una versión más nueva de PhootFlow. Actualiza para abrirlo.")
    d = copy.deepcopy(doc)
    d["format"], d["version"] = FORMAT, VERSION
    d["id"] = _id(d.get("id"), "pp")
    d["name"] = _txt(d.get("name"), 120) or "Proyecto sin título"
    now = time.time()
    d["created"] = _num(d.get("created"), now)
    d["modified"] = _num(d.get("modified"), d["created"])
    for k in ("brand", "client", "collection"):
        d[k] = _txt(d.get(k), 120)
    from storage import paths as SP
    d["folder"] = (os.path.abspath(SP.find(d["folder"])) if isinstance(d.get("folder"), str) and d["folder"].strip()
                   else "")                                  # la carpeta en este equipo (D-437)
    d["category"] = _txt(d.get("category"), 60) or "otros"
    d["notes"] = _txt(d.get("notes"), MAX_TEXT)
    d["assets"] = {k: v for k, v in (d.get("assets") or {}).items()
                   if isinstance(k, str) and isinstance(v, dict) and v.get("path")} \
        if isinstance(d.get("assets"), dict) else {}
    for rec in d["assets"].values():                          # foto que no está donde decía: dentro de la carpeta
        if d["folder"] and rec.get("rel") and not os.path.exists(rec["path"]):
            q = os.path.normpath(os.path.join(d["folder"], rec["rel"]))
            if os.path.isfile(q):
                rec["path"] = q                               # solo en memoria (D-437)
    products, seen = [], set()
    for p in d.get("products") or []:
        p = _product(p, d["assets"])
        if p and p["id"] not in seen:
            seen.add(p["id"])
            products.append(p)
    d["products"] = products
    for k in ("scenes", "outputs"):
        d[k] = [x for x in d.get(k) or [] if isinstance(x, dict)]
    return d


# ------------------------------------------------------------------ carpeta de fotos
def rebase(doc: dict, folder: str) -> int:
    """La carpeta de fotos se movió (o se copió a otro equipo) y se elige su sitio nuevo: las fotos que estaban
    dentro se buscan por su ruta relativa y `folder` pasa a ser la nueva. Devuelve cuántas se volvieron a encontrar
    (sin tocar su fecha: «modified» lo dirá si cambiaron)."""
    folder = os.path.abspath(folder)
    doc["folder"] = folder
    n = 0
    for rec in doc["assets"].values():
        rel = rec.get("rel")
        p = os.path.normpath(os.path.join(folder, rel)) if rel else ""
        if p and os.path.normcase(p) != os.path.normcase(rec["path"]) and os.path.isfile(p):
            rec["path"] = p         # también si la de antes sigue ahí: se copió la carpeta y se trabaja en la copia
            n += 1
    return n


def lost_folder(doc: dict | None) -> bool:
    """¿Se ha movido la carpeta de fotos? (no está y dentro había fotos). Trabajar así crearía otra en el sitio de antes."""
    return bool(doc and doc["folder"] and not os.path.isdir(doc["folder"])
                and any(r.get("rel") for r in doc["assets"].values()))


def n_of(n: int, one: str, many: str = "") -> str:
    """«1 foto», «3 fotos»."""
    return f"{n} {one if n == 1 else many or one + 's'}"


def _rel(path: str, folder: str) -> str:
    try:
        r = os.path.relpath(path, folder)
    except ValueError:      # otra unidad
        return ""
    return "" if r.startswith("..") else r


def safe_name(name: str) -> str:
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", name, flags=re.UNICODE).strip(" .")
    return re.sub(r"\s+", " ", s)[:60] or "Producto"


def product_folder(folder: str, prod: dict) -> str:
    return os.path.join(folder, ORIGINALS, safe_name(prod["name"]))


# ------------------------------------------------------------------ productos
def product(doc: dict, pid: str) -> dict | None:
    return next((p for p in doc["products"] if p["id"] == pid), None)


def add_product(doc: dict, name: str, sku: str = "", category: str = "") -> dict:
    p = _product({"name": name, "sku": sku, "category": category}, doc["assets"])
    doc["products"].append(p)
    return p


def set_product(doc: dict, pid: str, **fields) -> dict:
    p = product(doc, pid)
    if p is None:
        raise KeyError(pid)
    new = _product(dict(p, **fields), doc["assets"])
    new["id"], new["created"] = p["id"], p["created"]
    p.clear()
    p.update(new)
    return p


def remove_product(doc: dict, pid: str) -> bool:
    """Quita el producto del proyecto. Sus fotos siguen en la carpeta; las fichas que nadie más usa se van."""
    p = product(doc, pid)
    if p is None:
        return False
    doc["products"].remove(p)
    _drop_unused(doc)
    return True


def effective_category(doc: dict, prod: dict) -> str:
    return prod["category"] or doc["category"]


def add_variant(doc: dict, pid: str, name: str, attributes=None) -> dict:
    p = product(doc, pid)
    v = {"id": new_id("v"), "name": _txt(name, 120) or "Variante", "attributes": _pairs(attributes)}
    p["variants"].append(v)
    return v


def remove_variant(doc: dict, pid: str, vid: str) -> None:
    p = product(doc, pid)
    p["variants"] = [v for v in p["variants"] if v["id"] != vid]
    for im in p["images"]:
        if im["variant"] == vid:
            im["variant"] = ""


# ------------------------------------------------------------------ imágenes
def _same_file(a: str, b: str) -> bool:
    try:
        return os.path.getsize(a) == os.path.getsize(b) and FA.quick_hash(a) == FA.quick_hash(b)
    except OSError:
        return False


def _target(dst_dir: str, src: str) -> tuple[str, bool]:
    """Dónde copiar `src` sin pisar nada: (ruta, ya estaba la misma foto)."""
    base, ext = os.path.splitext(os.path.basename(src))
    dst, n = os.path.join(dst_dir, base + ext), 2
    while os.path.exists(dst):
        if _same_file(src, dst):
            return dst, True
        dst, n = os.path.join(dst_dir, f"{base} ({n}){ext}"), n + 1
    return dst, False


def import_photos(doc: dict, pid: str, paths, copy_files: bool = True, role: str = "",
                  origin: str = "photo", variant: str = "") -> list[dict]:
    """Añade fotos al producto. Con `copy_files` las copia a `Originales/<producto>/` de la carpeta de fotos del
    proyecto (las que ya están dentro de ella se enlazan donde están; sin carpeta, todas se enlazan donde están). Nunca mueve ni borra el archivo de
    partida. Una foto que ya está en el producto no se repite. Devuelve las imágenes nuevas."""
    p = product(doc, pid)
    if p is None:
        raise KeyError(pid)
    folder = doc["folder"]
    new = []
    have = {im["asset"] for im in p["images"]}
    for src in paths:
        src = os.path.abspath(src)
        if not os.path.isfile(src) or FA.kind_for(src) not in IMAGE_KINDS:
            continue
        path = src
        if copy_files and folder and not _rel(src, folder):
            dst_dir = product_folder(folder, p)
            os.makedirs(dst_dir, exist_ok=True)
            path, same = _target(dst_dir, src)
            if not same:
                shutil.copy2(src, path)
        aid = FA.asset_id(path)
        if aid in have:
            continue
        rec = FA.asset_record(path, module="product")
        FA.place(doc, rec)
        doc["assets"][aid]["rel"] = _rel(path, folder) if folder else ""
        doc["assets"][aid]["source"] = src if src != path else ""
        im = _image({"asset": aid, "origin": origin, "variant": variant,
                     "role": role or ("principal" if not any(i["role"] == "principal" for i in p["images"])
                                      and not new else "secundaria")}, {v["id"] for v in p["variants"]})
        p["images"].append(im)
        new.append(im)
        have.add(aid)
    return new


def image(doc: dict, pid: str, iid: str) -> dict | None:
    p = product(doc, pid)
    return next((i for i in p["images"] if i["id"] == iid), None) if p else None


def image_path(doc: dict, im: dict) -> str:
    return doc["assets"][im["asset"]]["path"]


def set_image(doc: dict, pid: str, iid: str, **fields) -> dict:
    p = product(doc, pid)
    im = image(doc, pid, iid)
    if im is None:
        raise KeyError(iid)
    new = _image(dict(im, **fields), {v["id"] for v in p["variants"]})
    new["id"], new["asset"], new["added"] = im["id"], im["asset"], im["added"]
    new["derived_from"], new["process"] = im["derived_from"], im["process"]
    if new["role"] == "principal":   # una sola principal por producto
        for o in p["images"]:
            if o is not im and o["role"] == "principal":
                o["role"] = "secundaria"
    im.clear()
    im.update(new)
    return im


def remove_image(doc: dict, pid: str, iid: str) -> bool:
    """Quita la imagen de la ficha. El archivo sigue en la carpeta."""
    p = product(doc, pid)
    im = image(doc, pid, iid)
    if im is None:
        return False
    p["images"].remove(im)
    _drop_unused(doc)
    return True


def _drop_unused(doc: dict) -> None:
    used = {im["asset"] for p in doc["products"] for im in p["images"]}
    used |= {s.get("asset") for s in doc["scenes"]} | {o.get("asset") for o in doc["outputs"]}
    for aid in [a for a in doc["assets"] if a not in used]:
        del doc["assets"][aid]


def cutout_folder(folder: str, prod: dict) -> str:
    return os.path.join(folder, CUTOUTS, safe_name(prod["name"]))


def scene_folder(folder: str, prod: dict) -> str:
    return os.path.join(folder, SCENES, safe_name(prod["name"]))


def _scene(s) -> dict | None:
    """Ajustes de la escena de un recorte (product/scene.py los sanea; None = sin escena)."""
    if not isinstance(s, dict):
        return None
    import product.scene as SC
    return SC.clean(s)


def derived(doc: dict, pid: str, src_iid: str, process: str | None = None) -> list[dict]:
    """Las imágenes que salen de `src_iid` (de un proceso o de todos)."""
    p = product(doc, pid)
    return [im for im in (p["images"] if p else []) if im["derived_from"] == src_iid
            and (process is None or im["process"] == process)]


def add_derived(doc: dict, pid: str, src_iid: str, path: str, process: str) -> dict:
    """Registra (o actualiza, si ya estaba) la imagen `path` hecha a partir de `src_iid`: misma variante y ángulo,
    origen «Fotografía editada» si la de partida era documental (recortar no inventa nada) y la ficha al día."""
    if process not in PROCESSES:
        raise ValueError(process)
    p = product(doc, pid)
    src = image(doc, pid, src_iid)
    if src is None:
        raise KeyError(src_iid)
    path = os.path.abspath(path)
    aid = FA.asset_id(path)
    rec = FA.asset_record(path, module="product")
    if aid in doc["assets"]:
        doc["assets"][aid].update({k: rec[k] for k in ("mtime", "size", "path")})
    else:
        FA.place(doc, rec)
        doc["assets"][aid]["source"] = ""
    doc["assets"][aid]["rel"] = _rel(path, doc["folder"]) if doc["folder"] else ""
    old = next((im for im in p["images"] if im["asset"] == aid), None)
    if old is not None:
        return old
    im = _image({"asset": aid, "role": "secundaria", "origin": "edited" if is_documentary(src) else src["origin"],
                 "variant": src["variant"], "angle": src["angle"], "derived_from": src_iid, "process": process},
                {v["id"] for v in p["variants"]})
    p["images"].insert(p["images"].index(src) + 1, im)
    return im


def put_derived(doc: dict, pid: str, src_iid: str, path: str, process: str, made_from: str, settings: dict) -> bool:
    """Apunta en el proyecto un recorte o una escena hechos aparte. Si entretanto quitaste la foto o el producto, no hace nada
    (el archivo se queda en su carpeta)."""
    src = image(doc, pid, src_iid)
    if src is None:
        return False
    add_derived(doc, pid, src_iid, path, process)["made_from"] = made_from
    src[process] = settings
    return True


def links(doc: dict, images: list[dict] | None = None) -> dict:
    """{id de imagen: «ok» | «modified» | «missing»}; de todo el proyecto o solo de `images`."""
    if images is None:
        images = [im for p in doc["products"] for im in p["images"]]
    return {im["id"]: FA.link_status(doc["assets"][im["asset"]]) for im in images}


def accept_change(doc: dict, pid: str, iid: str) -> None:
    FA.update_link(doc, image(doc, pid, iid)["asset"])


def relink(doc: dict, pid: str, iid: str, new_path: str) -> None:
    if not os.path.isfile(new_path):
        raise ValueError(f"No existe el archivo: {new_path}")
    rec = doc["assets"][image(doc, pid, iid)["asset"]]
    rec["path"] = os.path.abspath(new_path)
    rec["rel"] = _rel(rec["path"], doc["folder"]) if doc["folder"] else ""
    FA.update_link(doc, rec["id"])


def edit_state(path: str) -> dict:
    """¿Tiene la foto ajustes de STUDIO o capas de EDITS? (sus archivos junto a la foto, en .phootflow/)."""
    d, n = os.path.dirname(path), os.path.basename(path) + ".json"
    return {"studio": os.path.isfile(os.path.join(d, ".phootflow", "studio", n)),
            "edits": os.path.isfile(os.path.join(d, ".phootflow", "edits", n))}


def is_documentary(im: dict) -> bool:
    return im["origin"] in DOCUMENTARY


# ------------------------------------------------------------------ estado del flujo
# Los pasos de PRODUCT STUDIO (docs/product_studio_arquitectura.md §5). `AVAILABLE` dice cuáles existen ya; los
# demás se ven, pero no se pueden pulsar.
STEPS = (("products", "Productos"), ("photos", "Fotos"), ("edit", "Revelado y retoque"), ("cutout", "Recorte"),
         ("scene", "Escena"), ("light", "Iluminación"), ("shop", "Tienda"))
AVAILABLE = {"products", "photos", "edit", "cutout", "scene", "shop"}


def pipeline(doc: dict) -> list[dict]:
    """Estado real de cada paso: «done», «next» (lo siguiente que toca), «todo» o «unavailable»."""
    prods = doc["products"]
    every = [(p, im) for p in prods for im in p["images"]]
    imgs = [(p, im) for p, im in every if not im["process"]]      # las fotos; los resultados van aparte
    edited = sum(1 for _, im in imgs if im["origin"] == "edited" or any(edit_state(image_path(doc, im)).values()))
    cut = sum(1 for _, im in every if im["process"] == "cutout")
    import product.shop as SH          # aquí: product.shop usa este módulo
    made = SH.load_state(doc)["made"].values() if doc["folder"] else ()
    in_shop = {v["pid"] for v in made if os.path.exists(v["path"])}
    shop = sum(1 for p in prods if p["id"] in in_shop)
    done = {"products": bool(prods),
            "photos": bool(prods) and all(any(not im["process"] for im in p["images"]) for p in prods),
            "edit": bool(imgs) and edited > 0, "cutout": cut > 0,
            "scene": any(im["process"] == "scene" for _, im in every), "light": False,
            "shop": shop > 0}
    no_photos = sum(1 for p in prods if not any(not im["process"] for im in p["images"]))
    detail = {"products": n_of(len(prods), "producto") if prods else "Registra el primer producto",
              "photos": n_of(len(imgs), "foto") + (f", {n_of(no_photos, 'producto')} sin fotos" if no_photos else "")
              if prods else "", "edit": f"{edited} de {len(imgs)} con revelado o retoque" if imgs else "",
              "cutout": n_of(cut, "recorte") if cut else ("Quita el fondo de las fotos" if imgs else ""),
              "scene": (n_of(sum(1 for _, im in every if im["process"] == "scene"), "escena")
                        if any(im["process"] == "scene" for _, im in every)
                        else ("Pon los recortes en un fondo" if cut else "")), "light": "",
              "shop": f"{shop} de {len(prods)} con sus fotos de tienda guardadas" if shop
              else ("Guarda las fotos a la medida de cada tienda" if imgs else "")}
    out, nxt = [], False
    for key, label in STEPS:
        if done[key]:
            state = "done"
        elif key not in AVAILABLE:
            state = "unavailable"
        elif not nxt:
            state, nxt = "next", True
        else:
            state = "todo"
        out.append({"key": key, "label": label, "state": state, "detail": detail[key]})
    return out


def summary(doc: dict) -> dict:
    imgs = [im for p in doc["products"] for im in p["images"]]
    return {"products": len(doc["products"]), "images": len(imgs),
            "variants": sum(len(p["variants"]) for p in doc["products"]),
            "generated": sum(1 for im in imgs if not is_documentary(im)),
            "broken_links": sum(1 for s in links(doc).values() if s != "ok")}


def products_table(doc: dict, photo=None) -> list[dict]:
    """Un registro por producto (y variante) para combinar datos en FLOW (`flow_merge`): columnas fijas + atributos.
    `Foto` es la imagen principal, o la que diga `photo(producto)`."""
    rows = []
    for p in doc["products"]:
        main = next((im for im in p["images"] if im["role"] == "principal"), p["images"][0] if p["images"] else None)
        base = {"Producto": p["name"], "SKU": p["sku"], "Categoría": effective_category(doc, p),
                "Marca": doc["brand"], "Colección": doc["collection"], "Variante": "",
                "Foto": (photo(p) if photo else "") or (image_path(doc, main) if main else "")}
        base.update({k: v for k, v in p["attributes"]})
        if not p["variants"]:
            rows.append(base)
        for v in p["variants"]:
            r = dict(base, Variante=v["name"])
            r.update({k: val for k, val in v["attributes"]})
            vim = next((im for im in p["images"] if im["variant"] == v["id"]), None)
            if vim:
                r["Foto"] = image_path(doc, vim)
            rows.append(r)
    return rows
