"""Proyecto de ILLUSTRATION STUDIO (sin ventanas): un personaje y su dibujo.

    {"format": "phootflow-illustration", "version": 1, "id", "name", "created", "modified", "notes",
     "character": {anatomy.clean_character} | None,      # None = hoja en blanco
     "figure": bool,                                     # False = solo la guía, para calcar
     "guide": {"visible", "opacity"},
     "model": {illustration.tracing.clean} | None,       # el modelo 3D para calcar debajo; nunca sale al guardar
     "sheet": {illustration.sheet.clean},
     "exports": [{"path", "format", "when"}]}

El dibujo es un .pfvector normal, en `dibujo/` de la carpeta del proyecto: aquí no se guardan píxeles. `sync` lo pone al día
con el personaje sin tocar nada de lo pintado."""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shutil
import time
import uuid

from illustration import anatomy as AN
from illustration import figure as FG
from illustration import guide as GD
from illustration import scene as SC
from illustration import sheet as SH

FORMAT, VERSION, EXT = "phootflow-illustration", 1, ".pfillustration"
DRAWING_DIR, OUT_DIR = "dibujo", "salida"


def new_id(prefix: str = "i") -> str:
    return prefix + uuid.uuid4().hex[:10]


def _num(v, default):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return v if v == v else default


def new_project(name: str = "Personaje", character: dict | None = None, figure: bool = True) -> dict:
    now = time.time()
    return normalize({"id": new_id("ip"), "name": name, "created": now, "modified": now, "character": character, "figure": figure})


def normalize(doc: dict) -> dict:
    """Completa y sanea un proyecto. Conserva lo que no conoce."""
    if not isinstance(doc, dict) or doc.get("format") not in (None, FORMAT):
        raise ValueError("No es un proyecto de Ilustración.")
    if int(_num(doc.get("version"), VERSION)) > VERSION:
        raise ValueError("Este proyecto es de una versión más nueva de PhootFlow. Actualiza para abrirlo.")
    d = copy.deepcopy(doc)
    d["format"], d["version"] = FORMAT, VERSION
    if not (isinstance(d.get("id"), str) and re.fullmatch(r"[A-Za-z0-9_-]{3,40}", d["id"])):
        d["id"] = new_id("ip")
    d["name"] = str(d.get("name") or "Personaje")[:120]
    d["created"] = _num(d.get("created"), time.time())
    d["modified"] = _num(d.get("modified"), d["created"])
    d["notes"] = str(d.get("notes") or "")
    d["character"] = AN.clean_character(d["character"]) if isinstance(d.get("character"), dict) else None
    d["figure"] = bool(d.get("figure", True))
    g = d.get("guide") if isinstance(d.get("guide"), dict) else {}
    d["guide"] = {"visible": bool(g.get("visible", True)), "opacity": min(1.0, max(.05, _num(g.get("opacity"), .35)))}
    d["model"] = _model(d.get("model"))
    d["sheet"] = SH.clean(d.get("sheet"))
    d["exports"] = [x for x in d.get("exports") or [] if isinstance(x, dict) and x.get("path")]
    return d


def _model(m) -> dict | None:
    if not isinstance(m, dict):
        return None
    from illustration import tracing as TR
    return TR.clean(m)


# ---------------------------------------------------------------- el modelo 3D para calcar
def model_sig(m: dict) -> str:
    """Huella de lo que se ve del modelo (no de cuánto se ve)."""
    s = json.dumps({k: v for k, v in m.items() if k not in ("on", "opacity", "from")}, sort_keys=True)
    return hashlib.sha256(s.encode()).hexdigest()[:20]


def model_opacity(m: dict) -> float:
    return 1.0 if m["look"] == "entero" else m["opacity"]


def model_stale(doc: dict, project_dir: str) -> bool:
    """¿Hay que volver a pintar el modelo del dibujo?"""
    m = doc["model"]
    if not m or not has_drawing(project_dir):
        return bool(m)
    g = SC.layer_of(load_drawing(project_dir), SC.MODEL)
    if g is None or g.get("ilu_sig") != model_sig(m):
        return True
    p = g["children"][0]["href"]
    return not os.path.isfile(p) or os.path.normcase(os.path.dirname(os.path.abspath(p))) != os.path.normcase(os.path.abspath(os.path.join(project_dir, DRAWING_DIR)))


def sync_model(doc: dict, project_dir: str, image=None) -> None:
    """Pone, cambia o quita la capa del modelo. `image` = el papel entero (QImage), solo si hay que pintarlo otra vez. Nada de lo dibujado se toca."""
    import vector_model as VM
    vd, m = load_drawing(project_dir), doc["model"]
    g = SC.layer_of(vd, SC.MODEL)
    if m is None:
        if g is None:
            return
        SC.put_model(vd, "", "", 0)
    elif image is None:
        if g is None or (bool(g["visible"]), round(float(g["opacity"]), 3)) == (m["on"], round(model_opacity(m), 3)):
            return
        g.update(visible=m["on"], opacity=model_opacity(m))
    else:
        d, sig = os.path.join(project_dir, DRAWING_DIR), model_sig(m)
        p = os.path.join(d, f"modelo-{sig}.png")                   # otro nombre: el lienzo no enseña el de antes
        if not image.save(p + ".part", "PNG"):
            raise OSError("No se ha podido guardar el modelo.")
        os.replace(p + ".part", p)
        SC.put_model(vd, p, sig, model_opacity(m), m["on"])
    VM.save(vd, drawing_path(project_dir))
    keep = os.path.basename(SC.layer_of(vd, SC.MODEL)["children"][0]["href"]) if m else ""
    for f in os.listdir(os.path.join(project_dir, DRAWING_DIR)):   # los modelos de antes: los hace el programa y se vuelven a hacer
        if re.fullmatch(r"modelo-[0-9a-f]{20}\.png", f) and f != keep:
            os.remove(os.path.join(project_dir, DRAWING_DIR, f))


# ---------------------------------------------------------------- el dibujo
def drawing_path(project_dir: str) -> str:
    """El dibujo del proyecto; "" si aún no hay. Su nombre es el del personaje cuando se creó: así sale en Graphics o Flow."""
    d = os.path.join(project_dir, DRAWING_DIR)
    fs = sorted(f for f in os.listdir(d) if f.endswith(".pfvector")) if os.path.isdir(d) else []
    return os.path.join(d, fs[0]) if fs else ""


def has_drawing(project_dir: str) -> bool:
    return bool(drawing_path(project_dir))


def _safe_name(name: str) -> str:
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", name).strip(" .")[:60] or "Personaje"


def state_of(doc: dict) -> str:
    """Huella de lo que decide el personaje del dibujo (no de lo pintado)."""
    s = json.dumps([doc["character"], _args(doc)], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(s.encode()).hexdigest()[:20]


def _args(doc: dict) -> dict:
    return {"figure": doc["figure"], "guide": doc["guide"]["visible"], "opacity": doc["guide"]["opacity"]}


def create_drawing(doc: dict, project_dir: str) -> str:
    import vector_model as VM
    p = os.path.join(project_dir, DRAWING_DIR, _safe_name(doc["name"]) + ".pfvector")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    vd = SC.build(doc["name"], doc["character"], **_args(doc))
    vd["ilu_state"] = state_of(doc)
    VM.save(vd, p)
    return p


def gather(project_dir: str) -> int:
    """Trae a `<proyecto>/pintura` las pinturas que se guardaron en la carpeta común de VECTOR (los dibujos de antes): se copian y lo de antes
    se queda donde está. Devuelve cuántas."""
    import vector_model as VM
    import vector_raster as VRA
    p = drawing_path(project_dir)
    vd, home, n = VM.load(p), os.path.join(project_dir, "pintura"), 0
    for r in VRA.everywhere(vd):
        src = r.get("src") or ""
        if not os.path.isdir(src) or os.path.normcase(os.path.abspath(src)).startswith(os.path.normcase(os.path.abspath(home)) + os.sep):
            continue
        dst = VRA._new_folder(os.path.join(home, "raster"), os.path.basename(os.path.normpath(src)))
        shutil.copytree(src, dst)
        r["src"], r["own"] = dst, f"{r['id']}|{os.path.abspath(p)}"
        VRA.forget(r["id"])
        n += 1
    if n:
        VM.save(vd, p)
    return n


GOOD = ".anterior"


def keep_good(project_dir: str) -> None:
    """Copia del dibujo que se acaba de abrir bien, por si el archivo se daña."""
    p = drawing_path(project_dir)
    shutil.copy2(p, p + GOOD + ".part")
    os.replace(p + GOOD + ".part", p + GOOD)


def good_drawing(project_dir: str) -> float | None:
    """Cuándo es la última copia buena del dibujo, si se puede leer."""
    import vector_model as VM
    p = drawing_path(project_dir) + GOOD
    try:
        VM.load(p)
        return os.path.getmtime(p)
    except (OSError, ValueError):
        return None


def repair_drawing(project_dir: str) -> None:
    """Vuelve a la última copia buena. El dañado se aparta, no se borra."""
    p = drawing_path(project_dir)
    os.replace(p, p + time.strftime(".%Y%m%d-%H%M%S.dañado"))
    shutil.copy2(p + GOOD, p)


def load_drawing(project_dir: str) -> dict:
    import vector_model as VM
    return VM.load(drawing_path(project_dir))


def sync(doc: dict, project_dir: str) -> dict:
    """Pone el dibujo al día con el personaje. {"kept": capa con lo retocado a mano, "painted": capas que no se mueven}."""
    import vector_model as VM
    if not has_drawing(project_dir):
        create_drawing(doc, project_dir)
        return {"kept": "", "painted": []}
    vd = load_drawing(project_dir)
    out = {"kept": "", "painted": SC.painted(vd)}
    if doc["character"] and vd.get("ilu_state") != state_of(doc):
        out.update(SC.update(vd, doc["character"], **_args(doc)))
        vd["ilu_state"] = state_of(doc)
        VM.save(vd, drawing_path(project_dir))
    return out


def read_back(doc: dict, project_dir: str) -> bool:
    """La guía y el modelo 3D, tal como la persona los ha dejado en el lienzo (vistos u ocultos, y cuánto). True si han cambiado."""
    if not has_drawing(project_dir) or not (doc["character"] or doc["model"]):
        return False
    import vector_model as VM
    vd = load_drawing(project_dir)
    return _model_back(doc, vd) | (bool(doc["character"]) and _guide_back(doc, vd, project_dir, VM))


def _model_back(doc: dict, vd: dict) -> bool:
    m, g = doc["model"], SC.layer_of(vd, SC.MODEL)
    if not m:
        return False
    new = {"on": False} if g is None else {"on": bool(g["visible"])}
    if g is not None and abs(float(g["opacity"]) - model_opacity(m)) > .002:
        new.update(opacity=min(1.0, max(.05, float(g["opacity"]))), look="calcar" if m["look"] == "entero" else m["look"])
    if all(m[k] == v for k, v in new.items()):
        return False
    m.update(new)
    return True


def _guide_back(doc: dict, vd: dict, project_dir: str, VM) -> bool:
    g = SC.layer_of(vd, GD.ROLE)
    new = {"visible": bool(g["visible"]), "opacity": min(1.0, max(.05, float(g["opacity"])))} if g is not None else \
        dict(doc["guide"], visible=False)
    if new == doc["guide"]:
        return False
    fresh = vd.get("ilu_state") == state_of(doc)
    doc["guide"] = new
    if fresh:                                                      # el dibujo ya está así: no hay nada que rehacer
        vd["ilu_state"] = state_of(doc)
        VM.save(vd, drawing_path(project_dir))
    return True


# ---------------------------------------------------------------- sacar
def cropped(img, margin: float = .02):
    """La imagen sin lo vacío de alrededor. None si no hay nada."""
    import numpy as np
    from PySide6.QtGui import QImage
    img = img.convertToFormat(QImage.Format_RGBA8888)
    a = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())[:, 3:img.width() * 4:4]
    ys, xs = np.flatnonzero(a.max(1) > 2), np.flatnonzero(a.max(0) > 2)
    if not len(ys):
        return None
    m = round(margin * max(ys[-1] - ys[0], xs[-1] - xs[0]))
    x0, y0 = max(0, xs[0] - m), max(0, ys[0] - m)
    return img.copy(int(x0), int(y0), int(min(img.width(), xs[-1] + m + 1) - x0), int(min(img.height(), ys[-1] + m + 1) - y0))


def export_png(vd: dict, path: str, scale: float = 2.0, back: bool = False) -> str:
    """El dibujo sin guías: sin fondo y recortado a lo que ocupa o, con `back`, el papel entero con su fondo. Lanza ValueError si está vacío."""
    img = SC.picture(SC.with_back(vd), scale, transparent=False) if back else cropped(SC.picture(vd, scale))
    if img is None:
        raise ValueError("El dibujo está vacío: no hay nada que guardar.")
    tmp = path + ".part"
    if not img.save(tmp, "PNG"):
        raise OSError(f"No se ha podido guardar {os.path.basename(path)}.")
    os.replace(tmp, path)
    return path


def export_svg(vd: dict, path: str) -> str:
    import vector_svg as VS
    tmp = path + ".part"
    VS.export_svg(vd, tmp, 0, embed_images=True, background=False, outline_text=True)
    os.replace(tmp, path)
    return path


def sheet_document(doc: dict, project_dir: str) -> dict:
    """La hoja, como documento de VECTOR. Si hay algo pintado, lleva también tu dibujo."""
    drawing = ""
    if doc["sheet"]["drawing"] and has_drawing(project_dir):
        vd = load_drawing(project_dir)
        if SC.painted(vd) or not doc["character"]:
            p = os.path.join(project_dir, OUT_DIR, "hoja_dibujo.png")
            os.makedirs(os.path.dirname(p), exist_ok=True)
            try:
                drawing = export_png(vd, p, .5)
            except ValueError:
                pass
    return SH.build(doc["name"], doc["character"], doc["sheet"], drawing)


def export_pdf(sheet_doc: dict, path: str) -> str:
    """La hoja en PDF, A4 apaisado."""
    import vector_model as VM
    import vector_pdf as VPDF
    k = (297 / 25.4 * 96) / SH.W                                   # VECTOR mide a 96 px por pulgada
    d = copy.deepcopy(sheet_doc)
    for n in d["root"]["children"]:
        n["transform"] = [k, 0, 0, k, 0, 0]
    d["artboards"][0].update(w=SH.W * k, h=SH.H * k)
    VPDF.export_pdf(VM.normalize(d), path)
    return path


def note_export(doc: dict, path: str, fmt: str) -> None:
    doc["exports"].append({"path": os.path.abspath(path), "format": fmt, "when": time.time()})


STEPS = (("start", "Personaje"), ("measures", "Medidas"), ("poses", "Posturas"), ("face", "Cara y manos"), ("paint", "Pintar"),
         ("sheet", "Hoja"))


def summary(doc: dict) -> dict:
    c = doc["character"]
    return {"character": c["name"] if c else "Hoja en blanco", "style": FG.STYLES[c["style"]][0] if c else ""}
