"""Proyecto de ENGRAVING STUDIO (sin Qt).

Un proyecto es **un trabajo de grabado**: una pieza (plantilla de producto con sus medidas reales) y su diseño, que
es un documento de Vector normal (.pfvector) creado en la carpeta del proyecto y enlazado por su ficha de
`flow_assets` (ruta, fecha y tamaño: se sabe si cambió fuera o desapareció). Aquí no se guardan gráficos.

    {"format": "phootflow-engraving", "version": 1, "id", "name", "created", "modified", "notes",
     "product": {pieza: products.normalize},
     "design": id de la ficha del diseño | None, "assets": {id: ficha de flow_assets},
     "material": copia del material de la biblioteca | None,   # engraving.operations.snapshot
     "machine": None, "batches": [],              # fases 4 y 7
     "operations": [{...}],                       # por color del diseño (engraving.operations)
     "test": {...},                               # solo en una rejilla de prueba (engraving.testgrid)
     "images": [{"node", "name", "prep"}],         # foto → grabado (engraving.imageprep)
     "exports": [{"path", "format", "when", "units", "size_mm"}]}

Las listas de fases futuras ya están en el formato para que un proyecto de hoy se abra igual mañana; `normalize`
conserva las claves que no conoce.
"""
from __future__ import annotations

import copy
import hashlib
import os
import re
import shutil
import time
import uuid

import flow_assets as FA
from engraving import products as PR
from textos import cuantos

FORMAT = "phootflow-engraving"
VERSION = 1
EXT = ".pfengrave"
MM_PX = PR.MM_PX
DESIGN_DIR = "diseno"        # dentro de la carpeta del proyecto
ASSETS_DIR = "recursos"      # copias de las imágenes importadas (el original no se toca)
RASTER_EXT = (".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp")
IMPORT_EXT = (".svg",) + RASTER_EXT


def new_id(prefix: str = "e") -> str:
    return prefix + uuid.uuid4().hex[:10]


def _num(v, default=None):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return default if v != v else v


def new_project(name: str = "Trabajo sin título", template: str = PR.DEFAULT, cfg_dir: str | None = None) -> dict:
    now = time.time()
    tpl = next((t for t in PR.all_templates(cfg_dir) if t["id"] == template), None) or PR.by_id(PR.DEFAULT)
    return normalize({"format": FORMAT, "version": VERSION, "id": new_id("ep"), "name": name, "created": now,
                      "modified": now, "product": tpl})


def normalize(doc: dict) -> dict:
    """Completa y sanea un proyecto leído de disco (o recién creado). Conserva lo que no conoce."""
    if not isinstance(doc, dict) or doc.get("format") not in (None, FORMAT):
        raise ValueError("No es un proyecto de ENGRAVING STUDIO.")
    if int(_num(doc.get("version"), VERSION)) > VERSION:
        raise ValueError("Este proyecto es de una versión más nueva de PhootFlow. Actualiza para abrirlo.")
    d = copy.deepcopy(doc)
    d["format"], d["version"] = FORMAT, VERSION
    d["id"] = d["id"] if isinstance(d.get("id"), str) and re.fullmatch(r"[A-Za-z0-9_-]{3,40}", d["id"]) \
        else new_id("ep")
    d["name"] = str(d.get("name") or "Trabajo sin título")[:120]
    now = time.time()
    d["created"] = _num(d.get("created"), now)
    d["modified"] = _num(d.get("modified"), d["created"])
    d["notes"] = str(d.get("notes") or "")
    d["product"] = PR.normalize(d.get("product"))
    d["assets"] = {k: v for k, v in d["assets"].items() if isinstance(k, str) and isinstance(v, dict)
                   and v.get("path")} if isinstance(d.get("assets"), dict) else {}
    d["design"] = d.get("design") if d.get("design") in d["assets"] else None
    for k in ("material", "machine"):
        d[k] = d.get(k) if isinstance(d.get(k), dict) else None
    p = d.get("place")                               # la esquina de la pieza en la mesa del láser; None = centrada
    d["place"] = [min(5000.0, max(0.0, _num(v, 0.0))) for v in p] if isinstance(p, (list, tuple)) and len(p) == 2 else None
    for k in ("operations", "images", "batches", "exports"):
        d[k] = [x for x in d.get(k) or [] if isinstance(x, dict)]
    return d


# ------------------------------------------------------------------ diseño (documento de Vector)
def design_path(doc: dict) -> str | None:
    return doc["assets"][doc["design"]]["path"] if doc.get("design") else None


def design_status(doc: dict) -> str:
    """«none» (sin diseño), «ok», «modified» (cambió fuera de aquí) o «missing»."""
    if not doc.get("design"):
        return "none"
    return FA.link_status(doc["assets"][doc["design"]])


def _safe_name(name: str) -> str:
    return re.sub(r"[^\w\- ]+", "", name, flags=re.UNICODE).strip()[:60] or "diseño"


def create_design(doc: dict, project_dir: str) -> str:
    """Crea el documento de Vector del trabajo: mesa del tamaño real de la pieza (o desarrollada si es un
    cilindro), capa guía bloqueada con la pieza y una capa «Diseño» vacía. Devuelve su ruta."""
    import vector_model as VM
    p = doc["product"]
    w, h = PR.flat_size_mm(p)
    vd = VM.new_document(w * MM_PX, h * MM_PX, doc["name"])
    vd["root"]["children"] = [VM.group(name="Diseño", layer=True)]
    PR.apply_to_vector(vd, p)
    vd.setdefault("view", {})["stroke_unit"] = "mm"
    vd["swatches"] = ["#000000"]
    folder = os.path.join(project_dir, DESIGN_DIR)
    os.makedirs(folder, exist_ok=True)
    base = _safe_name(doc["name"])
    path, n = os.path.join(folder, base + VM.EXT), 2
    while os.path.exists(path):
        path, n = os.path.join(folder, f"{base} {n}{VM.EXT}"), n + 1
    VM.save(VM.normalize(vd), path)
    set_design_file(doc, path)
    doc.pop("design_source", None)
    return path


def set_design_file(doc: dict, path: str) -> None:
    """Enlaza un .pfvector existente como diseño del trabajo (por referencia)."""
    path = os.path.abspath(path)
    if not os.path.isfile(path) or not path.lower().endswith(".pfvector"):
        raise ValueError("El diseño tiene que ser un documento de Vector (.pfvector).")
    old = doc.get("design")
    rec = FA.asset_record(path, module="vector", kind="vector")
    FA.place(doc, rec)
    doc["design"] = FA.asset_id(path)
    if old and old != doc["design"]:
        doc["assets"].pop(old, None)


def load_design(doc: dict) -> dict:
    import vector_model as VM
    p = design_path(doc)
    if not p or not os.path.isfile(p):
        raise ValueError("El trabajo no tiene diseño o no se encuentra su archivo.")
    return VM.load(p)


def save_design(doc: dict, vdoc: dict) -> None:
    import vector_model as VM
    VM.save(vdoc, design_path(doc))
    FA.update_link(doc, doc["design"])   # el cambio es nuestro: no es «archivo cambiado fuera»


def accept_change(doc: dict) -> None:
    if doc.get("design"):
        FA.update_link(doc, doc["design"])


KEPT_DIR = ".deshacer"       # dentro de `diseno/`: el dibujo de cada paso, para poder volver a él


def _sha(path: str) -> str:
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:16]


def _own_design(doc: dict, project_dir: str) -> str | None:
    """Ruta del diseño si es del trabajo. Uno de fuera, elegido por el usuario, no se cambia al deshacer."""
    p = design_path(doc)
    folder = os.path.normcase(os.path.abspath(os.path.join(project_dir, DESIGN_DIR))) + os.sep
    return p if p and os.path.isfile(p) and os.path.normcase(p).startswith(folder) else None


def keep_design(doc: dict, project_dir: str) -> None:
    """Apunta en `doc["design_rev"]` cómo está el dibujo y guarda una copia: deshacer y las versiones vuelven a ella."""
    p = _own_design(doc, project_dir)
    if p is None:
        doc.pop("design_rev", None)
        return
    rev = _sha(p)
    copy_ = os.path.join(project_dir, DESIGN_DIR, KEPT_DIR, rev + ".pfvector")
    if not os.path.isfile(copy_):
        os.makedirs(os.path.dirname(copy_), exist_ok=True)
        shutil.copyfile(p, copy_ + ".part")
        os.replace(copy_ + ".part", copy_)
    doc["design_rev"] = rev


def bring_design(doc: dict, project_dir: str) -> bool:
    """Deja el dibujo como dice `doc["design_rev"]`. False si no hay copia de ese momento."""
    p, rev = _own_design(doc, project_dir), str(doc.get("design_rev") or "")
    copy_ = os.path.join(project_dir, DESIGN_DIR, KEPT_DIR, rev + ".pfvector")
    if p is None or not re.fullmatch(r"[0-9a-f]{16}", rev) or not os.path.isfile(copy_):
        return False
    if _sha(p) != rev:
        shutil.copyfile(copy_, p + ".part")
        os.replace(p + ".part", p)
    FA.update_link(doc, doc["design"])
    return True


def readable(doc: dict) -> bool:
    """El archivo del dibujo se puede leer (uno que no está tampoco se lee)."""
    try:
        load_design(doc)
        return True
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


def rescue(doc: dict, project_dir: str, revs: list, dry: bool = False) -> bool:
    """El dibujo del trabajo está dañado o se ha perdido: vuelve la primera copia buena de `revs`. El dañado se aparta, no se
    borra. Con `dry` solo dice si hay alguna. False si el dibujo no es del trabajo o no hay copia."""
    import vector_model as VM
    p = design_path(doc)
    folder = os.path.join(project_dir, DESIGN_DIR)
    if not p or os.path.normcase(os.path.dirname(os.path.abspath(p))) != os.path.normcase(os.path.abspath(folder)):
        return False
    for rev in revs:
        copy_ = os.path.join(folder, KEPT_DIR, f"{rev}.pfvector")
        if not re.fullmatch(r"[0-9a-f]{16}", str(rev or "")) or not os.path.isfile(copy_):
            continue
        try:
            VM.load(copy_)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        if not dry:
            if os.path.exists(p):
                os.replace(p, p + time.strftime(".%Y%m%d-%H%M%S.dañado"))
            shutil.copyfile(copy_, p + ".part")
            os.replace(p + ".part", p)
            doc["design_rev"] = rev
            FA.update_link(doc, doc["design"])
        return True
    return False


def prune_kept(project_dir: str, keep: set) -> None:
    """Al abrir el trabajo ya no hay pasos que deshacer: quedan las copias de sus versiones."""
    d = os.path.join(project_dir, DESIGN_DIR, KEPT_DIR)
    for n in os.listdir(d) if os.path.isdir(d) else []:
        if n.split(".")[0] not in keep:
            try:
                os.remove(os.path.join(d, n))
            except OSError:
                pass


# El dibujo del usuario no se toca: el trabajo va sobre su copia y recuerda de cuál salió (`doc["design_source"]`).
def _source_rec(path: str) -> dict:
    st = os.stat(path)
    return {"path": os.path.abspath(path), "sha": _sha(path), "mtime": st.st_mtime, "size": st.st_size}


def _copy_drawing(project_dir: str, src: str, path: str) -> dict:
    """Escribe en `path` el dibujo `src` y devuelve {id de antes: id nuevo} de sus pinturas. Los píxeles de una pintura
    están en una carpeta aparte y se guardan por id: también se copian, con otro id."""
    import vector_model as VM
    import vector_raster as VRA
    vd, ids = VM.load(src), {}
    for n in VRA.raster_nodes(vd):
        old, n["id"] = n["id"], VM.new_id()
        ids[old] = n["id"]
        dst = os.path.join(project_dir, ASSETS_DIR, "raster", n["id"])
        if n.get("src") and os.path.isdir(n["src"]):
            shutil.copytree(n["src"], dst)
        n["src"] = dst
    os.makedirs(os.path.dirname(path), exist_ok=True)
    VM.save(vd, path)
    return ids


def use_design(doc: dict, project_dir: str, src: str) -> str:
    """Usa un dibujo del usuario: copia en el trabajo, con enlace al original. Devuelve la ruta de la copia."""
    import vector_model as VM
    src = os.path.abspath(src)
    if not os.path.isfile(src) or not src.lower().endswith(VM.EXT):
        raise ValueError("El diseño tiene que ser un documento de Vector (.pfvector).")
    folder, base = os.path.join(project_dir, DESIGN_DIR), _safe_name(os.path.splitext(os.path.basename(src))[0])
    path, n = os.path.join(folder, base + VM.EXT), 2
    while os.path.exists(path):
        path, n = os.path.join(folder, f"{base} {n}{VM.EXT}"), n + 1
    source = _source_rec(src)
    ids = _copy_drawing(project_dir, src, path)
    for x in doc["images"]:
        if x.get("id") in ids:
            x["id"] = ids[x["id"]]
    set_design_file(doc, path)
    doc["design_source"] = source
    doc.pop("design_outside", None)
    return path


def adopt_design(doc: dict, project_dir: str) -> bool:
    """Trabajos de antes, que apuntaban al dibujo del usuario: pasan a su copia. True si ha cambiado algo. Mientras no
    se pueda copiar, `design_outside` impide escribir en él."""
    p = design_path(doc)
    if not p or not os.path.isfile(p) or _own_design(doc, project_dir):
        return False
    doc["design_outside"] = True
    use_design(doc, project_dir, p)
    return True


def source_status(doc: dict) -> str:
    """El original del que salió la copia: «none», «ok», «modified» (el usuario lo ha cambiado) o «missing»."""
    s = doc.get("design_source")
    if not isinstance(s, dict) or not s.get("path") or not doc.get("design"):
        return "none"
    try:
        st = os.stat(s["path"])
        if st.st_size == s.get("size") and abs(st.st_mtime - _num(s.get("mtime"), 0)) < 0.01:
            return "ok"
        return "ok" if _sha(s["path"]) == s.get("sha") else "modified"
    except OSError:
        return "missing"


def bring_source(doc: dict, project_dir: str) -> None:
    """El dibujo del trabajo pasa a ser el original tal como está ahora."""
    p, src = _own_design(doc, project_dir), doc["design_source"]["path"]
    if p is None or not os.path.isfile(src):
        raise ValueError("No se encuentra el dibujo original.")
    source = _source_rec(src)
    _copy_drawing(project_dir, src, p)
    doc["design_source"] = source
    FA.update_link(doc, doc["design"])
    set_product(doc, doc["product"])


def keep_copy(doc: dict) -> None:
    """Seguir con la copia: no se vuelve a avisar hasta que el original cambie otra vez."""
    doc["design_source"] = _source_rec(doc["design_source"]["path"])


def relink(doc: dict, new_path: str) -> None:
    if not os.path.isfile(new_path):
        raise ValueError(f"No existe el archivo: {new_path}")
    rec = doc["assets"][doc["design"]]
    rec["path"] = os.path.abspath(new_path)
    FA.update_link(doc, doc["design"])


def set_product(doc: dict, product: dict) -> dict:
    """Cambia la pieza (plantilla o medidas). Si ya hay diseño, su mesa y su capa guía se ajustan; el dibujo se
    queda donde estaba (si ya no cabe, lo dirá el preflight)."""
    doc["product"] = PR.normalize(product)
    if design_status(doc) in ("ok", "modified") and not doc.get("design_outside"):
        vd = load_design(doc)
        PR.apply_to_vector(vd, doc["product"])
        save_design(doc, vd)
    return doc["product"]


# ------------------------------------------------------------------ importar al diseño
def _copy_asset(project_dir: str, path: str) -> str:
    import hashlib
    d = os.path.join(project_dir, ASSETS_DIR)
    os.makedirs(d, exist_ok=True)
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    dst = os.path.join(d, h.hexdigest()[:12] + "_" + os.path.basename(path))
    if not os.path.exists(dst):
        shutil.copy2(path, dst)
    return dst


def image_size_mm(path: str) -> tuple[float, float] | None:
    """Tamaño físico de una imagen por su resolución guardada (ppp); None si no trae una creíble."""
    from PIL import Image
    with Image.open(path) as im:
        dpi = im.info.get("dpi")
        w, h = im.size
    try:
        dx, dy = float(dpi[0]), float(dpi[1])
    except (TypeError, ValueError, IndexError):
        return None
    if not (50 <= dx <= 5000 and 50 <= dy <= 5000) or (abs(dx - 72) < 0.5 and abs(dy - 72) < 0.5):
        return None   # 72 ppp es lo que ponen por defecto casi todos los programas: no dice nada
    return w / dx * 25.4, h / dy * 25.4


def import_into_design(doc: dict, project_dir: str, path: str) -> dict:
    """Añade un SVG (sus capas, a su tamaño real si trae unidades) o una imagen (copiada a `recursos/`; a su
    tamaño en mm si trae ppp creíbles, si no ajustada a la zona de grabado) al diseño del trabajo.
    Devuelve {"layers": [nombres], "size_mm": (w, h), "fitted": bool, "report": str}. El original no se toca."""
    import vector_model as VM
    import vector_svg as VS
    ext = os.path.splitext(path)[1].lower()
    if ext not in IMPORT_EXT:
        raise ValueError("Se pueden importar SVG, PNG, JPG, BMP, TIFF y WebP.")
    if not os.path.isfile(path):
        raise ValueError(f"No existe el archivo: {path}")
    if design_status(doc) == "none":
        create_design(doc, project_dir)
    vd = load_design(doc)
    ab = vd["artboards"][0]
    zx, zy, zw, zh = PR.zone_rect_mm(doc["product"])
    out = {"layers": [], "size_mm": None, "fitted": False, "report": ""}
    if ext == ".svg":
        g, rep = VS.import_svg_file(path)
        layers = VS.import_layers(g)
        for lay in layers:
            lay["name"] = VM.unique_name([n.get("name", "") for n in vd["root"]["children"]],
                                         lay.get("name") or os.path.splitext(os.path.basename(path))[0])
            vd["root"]["children"].append(lay)
            out["layers"].append(lay["name"])
        if rep.width and rep.height:
            out["size_mm"] = (rep.width / MM_PX, rep.height / MM_PX)
        out["report"] = rep.summary()
    else:
        from PIL import Image
        dst = _copy_asset(project_dir, path)
        with Image.open(dst) as im:
            pw, ph = im.size
        size = image_size_mm(dst)
        if size is None or size[0] > zw or size[1] > zh:   # sin ppp, o más grande que la zona: se encaja
            s = min(zw / pw, zh / ph) if zw > 0 and zh > 0 else 1.0
            size, out["fitted"] = (pw * s, ph * s), True
        w, h = size
        x = ab["x"] / MM_PX + zx + (zw - w) / 2
        y = ab["y"] / MM_PX + zy + (zh - h) / 2
        img = VM.image(dst, x * MM_PX, y * MM_PX, w * MM_PX, h * MM_PX,
                       name=os.path.splitext(os.path.basename(path))[0])
        lay = VM.group([img], name=VM.unique_name([n.get("name", "") for n in vd["root"]["children"]], "Imagen"),
                       layer=True)
        vd["root"]["children"].append(lay)
        out["layers"].append(lay["name"])
        out["size_mm"] = (w, h)
    save_design(doc, VM.normalize(vd))
    return out


# ------------------------------------------------------------------ exportar (fase 1: SVG a tamaño real)
def export_svg(doc: dict, path: str, outline_text: bool = True, processed: bool = True) -> dict:
    """SVG del diseño a tamaño real (width/height en mm), sin la capa guía de la pieza y con el texto convertido
    a contornos (lo que esperan LightBurn y las máquinas). Con `processed`, las fotos con ajustes de tramado
    (`engraving.imageprep`) van ya tramadas a su resolución, incrustadas. Lo anota en `exports`."""
    import vector_svg as VS
    vd = PR.strip_guides(load_design(doc))
    images = []
    if processed and doc["images"]:
        from engraving import imageprep as IP
        images = IP.export_svg_processed(doc, vd, path, outline_text)
    else:
        VS.export_svg(vd, path, 0, embed_images=True, background=False, outline_text=outline_text, units="mm")
    ab = vd["artboards"][0]
    rec = {"path": os.path.abspath(path), "format": "svg", "units": "mm", "when": time.time(),
           "size_mm": [round(ab["w"] / MM_PX, 3), round(ab["h"] / MM_PX, 3)], "outline_text": bool(outline_text)}
    if images:
        rec["images"] = images
    doc["exports"].append(rec)
    return rec


# ------------------------------------------------------------------ estado del flujo
# Pasos del trabajo (docs/engraving_studio_arquitectura.md). `AVAILABLE` = lo que ya existe en esta versión.
STEPS = (("design", "Diseño"), ("image", "Imagen"), ("material", "Material"), ("operations", "Operaciones"),
         ("laser", "Láser"), ("export", "Exportar"))
AVAILABLE = {"design", "image", "material", "operations", "laser", "export"}


def pipeline(doc: dict) -> list[dict]:
    """Estado real de cada paso: «done», «next» (lo siguiente), «todo» o «unavailable» (aún no existe)."""
    st = design_status(doc)
    photos = None
    if st in ("ok", "modified"):
        try:
            from engraving import imageprep as IP
            vd = load_design(doc)
            nodes = IP.image_nodes(vd)
            photos = (len(nodes), len(IP.configured(doc, vd)))
        except (OSError, ValueError, KeyError):
            photos = None
    image_done = photos is not None and photos[1] == photos[0]
    from engraving import operations as OP
    live = [o for o in doc["operations"] if o.get("enabled") and not o.get("missing")]
    pending = [o for o in live if not OP.ready(o)]
    done = {"design": st in ("ok", "modified"), "image": image_done, "material": bool(doc["material"]),
            "operations": bool(live) and not pending, "laser": any(e.get("format") == "gcode" for e in doc["exports"]),
            "export": bool(doc["exports"])}
    detail = {"design": {"none": "Crea el diseño de la pieza", "ok": "Diseño listo",
                         "modified": "El diseño cambió fuera del trabajo", "missing": "No se encuentra el diseño"}[st],
              "image": ("Crea el diseño primero" if photos is None else "Sin fotos en el diseño" if not photos[0]
                        else f"{photos[1]} de {cuantos(photos[0], 'foto preparada', 'fotos preparadas')} para grabar"),
              "material": doc["material"]["name"] if doc["material"] else "Elige el material de la pieza",
              "operations": ("Abre la página para repartir el diseño por colores" if not doc["operations"]
                             else f"{len(pending)} de {cuantos(len(live), 'operación', 'operaciones')} sin valores" if pending
                             else cuantos(len(live), "operación lista", "operaciones listas")),
              "laser": "Mira cómo queda, revísalo y guarda el archivo para tu láser",
              "export": cuantos(len(doc["exports"]), "exportación", "exportaciones") if doc["exports"] else "SVG a tamaño real"}
    out, nxt = [], False
    for key, label in STEPS:
        if done[key]:
            state = "done"
        elif key not in AVAILABLE:
            state = "unavailable"
        elif not nxt and not (key == "laser" and doc["exports"]):     # quien ya sacó el SVG no necesita el otro
            state, nxt = "next", True
        else:
            state = "todo"
        out.append({"key": key, "label": label, "state": state, "detail": detail.get(key, "")})
    return out


def summary(doc: dict) -> dict:
    return {"product": doc["product"]["name"], "size": PR.describe(doc["product"]),
            "design": design_status(doc), "exports": len(doc["exports"])}
