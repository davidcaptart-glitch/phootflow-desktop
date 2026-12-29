"""Trabajo de DTF PRODUCTION (sin Qt).

Un trabajo («DTF Job») guarda **relaciones y parámetros**, no píxeles: cada diseño es un archivo que ya existe (PNG,
TIFF, JPEG, SVG, documento de Vector o diseño de Graphics) y aquí solo va su ficha de `flow_assets` (ruta, fecha y
tamaño, para saber si cambió o desapareció) más lo que es propio de la producción: tamaño de impresión en mm,
copias, espejo, giro y notas. El original nunca se toca (docs/dtf_production_auditoria.md §3).

Las listas `sheets` (planchas, fase 4), `preflight` (fase 6) y `exports` (fase 7) ya están en el formato para que
un trabajo de hoy se abra igual mañana. `log` guarda los cambios de estado (trazabilidad).
"""
from __future__ import annotations

import copy
import os
import re
import time
import uuid

import flow_assets as FA
from dtf import cut as DC
from dtf import prep as DP
from dtf import profile as DPF
from dtf import sheet as DSH
from dtf import white as DW

FORMAT = "phootflow-dtf"
VERSION = 1
EXT = ".pfdtf"
MM_PER_IN = 25.4
DEFAULT_DPI = 300.0          # solo para estimar el tamaño de una imagen sin ppp en sus metadatos
MAX_SIZE_MM = 5000.0         # un rollo de 5 m de diseño ya es un error de unidades
MAX_QTY = 10000

# Estados de la especificación (ids en inglés, etiquetas en español, en el orden del flujo)
STATUSES = {"draft": "Borrador", "preparation": "Preparación", "layout": "Montaje", "preflight": "Revisión técnica",
            "approved": "Aprobado", "production": "En producción", "completed": "Terminado",
            "archived": "Archivado"}
OPEN_STATUSES = ("draft", "preparation", "layout", "preflight", "approved", "production")
DESIGN_KINDS = ("image", "photo", "vector", "design")


def new_id(prefix: str = "dj") -> str:
    return prefix + uuid.uuid4().hex[:10]


def new_job(name: str = "Trabajo sin título", client: str = "", profile: str = "generico") -> dict:
    now = time.time()
    return normalize({"format": FORMAT, "version": VERSION, "id": new_id(), "name": name, "created": now,
                      "modified": now, "client": {"name": client}, "profile": profile})


def _num(v, default=None, lo=None, hi=None):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    if v != v:  # NaN
        return default
    if lo is not None:
        v = max(lo, v)
    if hi is not None:
        v = min(hi, v)
    return v


def _size(v) -> list | None:
    if not isinstance(v, (list, tuple)) or len(v) != 2:
        return None
    w, h = _num(v[0], None, 0.0, MAX_SIZE_MM), _num(v[1], None, 0.0, MAX_SIZE_MM)
    return [round(w, 2), round(h, 2)] if w and h else None


def _px(v) -> list | None:
    if not isinstance(v, (list, tuple)) or len(v) != 2:
        return None
    w, h = _num(v[0], None, 1, 10 ** 6), _num(v[1], None, 1, 10 ** 6)
    return [int(w), int(h)] if w and h else None


def _design(d: dict) -> dict | None:
    if not isinstance(d, dict) or not isinstance(d.get("asset"), str):
        return None
    rot = int(_num(d.get("rotation"), 0)) % 360
    out = {"id": d.get("id") if isinstance(d.get("id"), str) else new_id("d"),
           "asset": d["asset"],
           "name": str(d.get("name") or "")[:120],
           "size_mm": _size(d.get("size_mm")),
           "qty": int(_num(d.get("qty"), 1, 1, MAX_QTY)),
           "mirror": bool(d.get("mirror", False)),
           "rotation": rot if rot in (0, 90, 180, 270) else 0,
           "notes": str(d.get("notes") or ""),
           "added": _num(d.get("added"), time.time()),
           # preparación no destructiva (dtf/prep.py) y tamaño en px a resolución completa del resultado
           "steps": DP.clean_steps(d.get("steps")),
           "prep_px": _px(d.get("prep_px")),
           # tinta blanca: solo lo que este diseño cambia respecto al trabajo (dtf/white.py)
           "white": DW.clean(d.get("white"), partial=True),
           # corte: igual, solo lo que este diseño cambia (dtf/cut.py)
           "cut": DC.clean(d.get("cut"), partial=True)}
    o = d.get("origin")
    out["origin"] = dict(o) if isinstance(o, dict) and o.get("kind") in ("import", "library", "graphics", "vector",
                                                                         "fashion", "duplicate") else {"kind": "import"}
    return out


def normalize(doc: dict) -> dict:
    """Completa y sanea un trabajo leído de disco (o recién creado). No inventa diseños ni borra fichas."""
    if not isinstance(doc, dict) or doc.get("format") not in (None, FORMAT):
        raise ValueError("No es un trabajo de DTF PRODUCTION.")
    if int(_num(doc.get("version"), VERSION)) > VERSION:
        raise ValueError("Este trabajo es de una versión más nueva de PhootFlow. Actualiza para abrirlo.")
    d = copy.deepcopy(doc)
    d["format"], d["version"] = FORMAT, VERSION
    d["id"] = d["id"] if isinstance(d.get("id"), str) and re.fullmatch(r"[A-Za-z0-9_-]{3,40}", d["id"]) \
        else new_id()
    d["name"] = str(d.get("name") or "Trabajo sin título")[:120]
    now = time.time()
    d["created"] = _num(d.get("created"), now)
    d["modified"] = _num(d.get("modified"), d["created"])
    c = d.get("client") if isinstance(d.get("client"), dict) else {}
    d["client"] = {"name": str(c.get("name") or "")[:120], "ref": str(c.get("ref") or "")[:80]}
    d["status"] = d.get("status") if d.get("status") in STATUSES else "draft"
    d["profile"] = str(d.get("profile") or "generico")
    d["material"] = str(d.get("material") or "")[:120]
    d["due"] = str(d.get("due") or "")[:40]
    d["notes"] = str(d.get("notes") or "")
    d["assets"] = {k: v for k, v in d["assets"].items() if isinstance(k, str) and isinstance(v, dict) and v.get("path")} \
        if isinstance(d.get("assets"), dict) else {}
    designs, seen = [], set()
    for x in d.get("designs") or []:
        x = _design(x)
        if x and x["asset"] in d["assets"] and x["id"] not in seen:
            seen.add(x["id"])
            designs.append(x)
    d["designs"] = designs
    # el blanco del trabajo guarda solo lo que se ha cambiado: lo demás lo pone el perfil del taller. Los trabajos de
    # antes llevaban todas las claves: las que seguían en el punto de partida no eran una decisión
    w = DW.clean(d.get("white"), partial=True)
    if not d.get("white_own"):
        w = {k: v for k, v in w.items() if v != DW.DEFAULTS[k]}
    w["edits"] = []                             # los retoques a mano son de cada diseño
    d["white"], d["white_own"] = w, True
    d["cut"] = DC.clean(d.get("cut"), partial=True)
    ids = {x["id"] for x in designs}
    sheets = []
    for x in d.get("sheets") or []:
        x = DSH.clean(x)
        if x and x["id"] not in {y["id"] for y in sheets}:
            x["items"] = [it for it in x["items"] if it["design"] in ids]    # sin diseños que ya no están
            sheets.append(x)
    d["sheets"] = sheets
    for k in ("preflight", "exports"):
        d[k] = [x for x in d.get(k) or [] if isinstance(x, dict)]
    d["log"] = [x for x in d.get("log") or [] if isinstance(x, dict) and x.get("to") in STATUSES][-200:]
    return d


# ------------------------------------------------------------------ estado
def set_status(doc: dict, status: str, note: str = "") -> bool:
    """Cambia el estado y lo apunta en el registro. Cualquier paso es válido (un trabajo puede volver atrás)."""
    if status not in STATUSES:
        raise ValueError(f"Estado desconocido: {status}")
    if doc["status"] == status:
        return False
    doc["log"].append({"when": time.time(), "from": doc["status"], "to": status, "note": str(note)[:200]})
    doc["status"] = status
    return True


# ------------------------------------------------------------------ diseños
def natural_size_mm(path: str) -> tuple[list | None, float | None]:
    """Tamaño de impresión de una imagen según sus ppp (o 300 si no los trae) y los ppp usados.
    (None, None) si no es una imagen legible: un vector no tiene tamaño hasta que se le da."""
    try:
        with DP.open_image(path) as im:
            w, h = im.size
            dpi = im.info.get("dpi") or (0, 0)
    except Exception:  # noqa: BLE001 — cualquier formato que Pillow no abra
        return None, None
    ppp = float(dpi[0]) if dpi and float(dpi[0] or 0) >= 30 else DEFAULT_DPI
    return [round(w / ppp * MM_PER_IN, 1), round(h / ppp * MM_PER_IN, 1)], ppp


def design(doc: dict, did: str) -> dict | None:
    return next((x for x in doc["designs"] if x["id"] == did), None)


def design_asset(doc: dict, d: dict) -> dict:
    return doc["assets"][d["asset"]]


def add_design(doc: dict, path: str, module: str = "file", size_mm=None, qty: int = 1, origin: dict | None = None,
               name: str = "") -> dict:
    """Añade un archivo existente como diseño (por referencia: no se copia ni se toca). Si ya está en el trabajo
    devuelve su diseño. Sin `size_mm`, una imagen toma el tamaño de sus ppp, un SVG el de su width/height, un
    documento de Vector el de su primera mesa y un diseño de Graphics el suyo."""
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        raise ValueError(f"No existe el archivo: {path}")
    kind = FA.kind_for(path)
    if kind not in DESIGN_KINDS:
        raise ValueError("Solo se pueden añadir imágenes (PNG, TIFF, JPEG, WebP…), SVG, documentos de Vector y "
                         "diseños de Graphics.")
    aid = FA.asset_id(path)
    for x in doc["designs"]:
        if x["asset"] == aid:
            return x
    if size_mm is None:
        size_mm, _ = DP.natural_size_mm(path, kind)
    FA.place(doc, FA.asset_record(path, module=module, kind=kind))
    d = _design({"asset": aid, "name": name or os.path.splitext(os.path.basename(path))[0], "size_mm": size_mm,
                 "qty": qty, "origin": origin or {"kind": "import"}})
    doc["designs"].append(d)
    return d


def take_sent(doc: dict, disk: dict) -> int:
    """Trae a `doc` lo que FASHION ha enviado al archivo del mismo trabajo (`disk`) mientras `doc` tenía cambios sin
    guardar: los diseños nuevos y el tamaño, las copias y la ficha de los reenviados. Lo demás de `doc` manda."""
    n = 0
    for s in disk["designs"]:
        if (s.get("origin") or {}).get("kind") != "fashion":
            continue
        mine, rec = design(doc, s["id"]), disk["assets"][s["asset"]]
        old = doc["assets"].get(s["asset"])
        if mine is not None and old == rec and all(mine[k] == s[k] for k in ("size_mm", "qty", "notes")):
            continue
        doc["assets"][s["asset"]] = copy.deepcopy(rec)
        if mine is None:
            doc["designs"].append(copy.deepcopy(s))
        elif old != rec:                                         # reenviado: el archivo se ha rehecho
            for k in ("size_mm", "qty", "notes", "origin"):
                mine[k] = copy.deepcopy(s[k])
        n += 1
    return n


def duplicate_design(doc: dict, did: str) -> dict:
    """Otra ficha del mismo archivo (p. ej. a otro tamaño). El archivo sigue siendo uno."""
    src = design(doc, did)
    if src is None:
        raise KeyError(did)
    d = _design(dict(copy.deepcopy(src), id=new_id("d"), name=src["name"] + " (copia)",
                     origin={"kind": "duplicate", "from": src["id"]}, added=time.time()))
    doc["designs"].insert(doc["designs"].index(src) + 1, d)
    return d


def set_design(doc: dict, did: str, **fields) -> dict:
    d = design(doc, did)
    if d is None:
        raise KeyError(did)
    new = _design(dict(d, **fields))
    new["id"], new["asset"], new["added"], new["origin"] = d["id"], d["asset"], d["added"], d["origin"]
    d.clear()
    d.update(new)
    return d


def set_steps(doc: dict, did: str, steps: list[dict], prep_px=None) -> dict:
    """Pila de preparación del diseño (el original no se toca). `prep_px` = tamaño del resultado si se conoce."""
    d = design(doc, did)
    if d is None:
        raise KeyError(did)
    d["steps"] = DP.clean_steps(steps)
    d["prep_px"] = _px(prep_px)
    return d


def fit_size(doc: dict, did: str, px, keep: str = "w") -> dict:
    """Ajusta el tamaño en mm a la proporción de la imagen preparada (`px` = ancho, alto): conserva el ancho
    (`keep` "w") o el alto ("h"). Sin tamaño, toma el de los píxeles a 300 ppp."""
    d = design(doc, did)
    if d is None:
        raise KeyError(did)
    w, h = float(px[0]), float(px[1])
    if not d["size_mm"]:
        d["size_mm"] = _size([w / DEFAULT_DPI * MM_PER_IN, h / DEFAULT_DPI * MM_PER_IN])
    elif keep == "h":
        d["size_mm"] = _size([d["size_mm"][1] * w / h, d["size_mm"][1]])
    else:
        d["size_mm"] = _size([d["size_mm"][0], d["size_mm"][0] * h / w])
    return d


def white_settings(doc: dict, d: dict | None, profile: dict | None = None) -> dict:
    """Ajustes de blanco que valen para el diseño: punto de partida ⊕ perfil del taller ⊕ trabajo ⊕ diseño."""
    return DW.effective(doc.get("white"), (d or {}).get("white"), DPF.white(profile))


def set_white(doc: dict, did: str | None, **fields) -> dict:
    """Cambia el blanco del trabajo (`did` None) o solo el de un diseño. Devuelve los ajustes efectivos."""
    if did is None:
        doc["white"] = DW.clean(dict(doc.get("white") or {}, **fields), partial=True)
        doc["white"]["edits"] = []
        return white_settings(doc, None)
    d = design(doc, did)
    if d is None:
        raise KeyError(did)
    d["white"] = DW.clean(dict(d.get("white") or {}, **fields), partial=True)
    return white_settings(doc, d)


def reset_white(doc: dict, did: str | None, keep_edits: bool = True) -> None:
    """El diseño vuelve a usar el blanco del trabajo (conserva sus retoques a mano si se pide); con `did` None, el
    trabajo vuelve a los valores del perfil del taller."""
    if did is None:
        doc["white"] = {"edits": []}
        return
    d = design(doc, did)
    edits = d.get("white", {}).get("edits") if keep_edits else None
    d["white"] = {"edits": edits} if edits else {}


def cut_settings(doc: dict, d: dict | None, profile: dict | None = None) -> dict:
    """Ajustes de corte que valen para el diseño: punto de partida ⊕ perfil del taller ⊕ trabajo ⊕ diseño."""
    return DC.effective(doc.get("cut"), (d or {}).get("cut"), DC.from_profile(profile))


def set_cut(doc: dict, did: str | None, **fields) -> None:
    """Cambia el corte del trabajo (`did` None) o solo el de un diseño."""
    d = doc if did is None else design(doc, did)
    if d is None:
        raise KeyError(did)
    d["cut"] = DC.clean(dict(d.get("cut") or {}, **fields), partial=True)


def reset_cut(doc: dict, did: str | None) -> None:
    (doc if did is None else design(doc, did))["cut"] = {}


def designs_by_id(doc: dict) -> dict:
    return {d["id"]: d for d in doc["designs"]}


def sheet(doc: dict, sid: str) -> dict | None:
    return next((s for s in doc["sheets"] if s["id"] == sid), None)


def add_sheet(doc: dict, like: dict | None = None, profile: dict | None = None, **kw) -> dict:
    """Plancha nueva: con los ajustes de `like` si se da (mismo rollo, márgenes y separación); si no, con lo que ha
    dicho el taller en su perfil."""
    base = {k: like[k] for k in ("width_mm", "length_mm", "max_length_mm", "margin_mm", "gap_mm", "rotate")} \
        if like else DPF.sheet(profile)
    base.update(kw)
    s = DSH.new_sheet(f"Plancha {len(doc['sheets']) + 1}", **base)
    doc["sheets"].append(s)
    return s


def remove_sheet(doc: dict, sid: str) -> bool:
    s = sheet(doc, sid)
    if s is None:
        return False
    doc["sheets"].remove(s)
    return True


def remove_design(doc: dict, did: str) -> bool:
    """Quita el diseño del trabajo (y de sus planchas). El archivo sigue en su sitio; su ficha se va si nadie más
    la usa."""
    d = design(doc, did)
    if d is None:
        return False
    doc["designs"].remove(d)
    for s in doc["sheets"]:
        s["items"] = [it for it in s.get("items") or [] if it.get("design") != did]
    if d["asset"] not in {x["asset"] for x in doc["designs"]}:
        doc["assets"].pop(d["asset"], None)
    return True


def links(doc: dict) -> dict:
    """{id de diseño: «ok» | «modified» | «missing»}."""
    return {d["id"]: FA.link_status(doc["assets"][d["asset"]]) for d in doc["designs"]}


def accept_change(doc: dict, did: str) -> None:
    FA.update_link(doc, design(doc, did)["asset"])


def relink(doc: dict, did: str, new_path: str) -> None:
    if not os.path.isfile(new_path):
        raise ValueError(f"No existe el archivo: {new_path}")
    aid = design(doc, did)["asset"]
    doc["assets"][aid]["path"] = os.path.abspath(new_path)
    FA.update_link(doc, aid)


def pixel_size(path: str) -> tuple[int, int] | None:
    try:
        with DP.open_image(path) as im:
            return im.size
    except Exception:  # noqa: BLE001
        return None


def effective_dpi(doc: dict, d: dict) -> float | None:
    """Resolución efectiva de una imagen a su tamaño de impresión (el lado más pobre). None si es un vector, no
    tiene tamaño o no se puede leer. No confunde píxeles con tamaño físico: depende de los dos."""
    rec = doc["assets"].get(d["asset"]) or {}
    if rec.get("kind") not in ("image", "photo") or not d["size_mm"]:
        return None
    px = d.get("prep_px") if d.get("steps") else None   # con preparación cuenta el resultado (recortes, ampliar)
    px = px or pixel_size(rec.get("path", ""))
    if not px:
        return None
    return min(px[0] / (d["size_mm"][0] / MM_PER_IN), px[1] / (d["size_mm"][1] / MM_PER_IN))


def printed_area_mm2(doc: dict) -> float:
    """Superficie de las cajas de los diseños × copias (la ocupación real por píxeles opacos llega en la fase 4)."""
    return sum(d["size_mm"][0] * d["size_mm"][1] * d["qty"] for d in doc["designs"] if d["size_mm"])


def summary(doc: dict) -> dict:
    lk = links(doc)
    return {"designs": len(doc["designs"]), "units": sum(d["qty"] for d in doc["designs"]),
            "no_size": sum(1 for d in doc["designs"] if not d["size_mm"]),
            "area_cm2": round(printed_area_mm2(doc) / 100.0, 1), "sheets": len(doc["sheets"]),
            "exports": len(doc["exports"]), "broken_links": sum(1 for s in lk.values() if s != "ok"),
            "status": doc["status"], "client": doc["client"]["name"], "cover": _cover(doc)}


def _cover(doc: dict) -> dict | None:
    """El diseño más grande, para reconocer el trabajo en el Panel: {"path", "kind"}."""
    ds = sorted(doc["designs"], key=lambda d: -(d["size_mm"][0] * d["size_mm"][1] if d["size_mm"] else 0))
    a = next((a for a in (doc["assets"].get(d["asset"]) for d in ds) if a), None)
    return {"path": a["path"], "kind": a["kind"]} if a else None


# ------------------------------------------------------------------ panel (Dashboard)
def dashboard(jobs: list[dict], now: float | None = None, recent: int = 8) -> dict:
    """Resumen del panel a partir de `store.list_projects` (cada fila lleva `summary`). Sin abrir archivos."""
    now = now or time.time()
    by = {s: 0 for s in STATUSES}
    for j in jobs:
        by[j.get("status") if j.get("status") in STATUSES else "draft"] += 1
    pending = [j for j in jobs if j.get("status", "draft") in OPEN_STATUSES]
    return {"by_status": by, "total": len(jobs), "pending": len(pending),
            "recent": sorted(jobs, key=lambda j: -j.get("modified", 0))[:recent],
            "designs": sum(j.get("designs", 0) for j in jobs),
            "sheets": sum(j.get("sheets", 0) for j in jobs),
            "broken": [j for j in jobs if j.get("broken_links")]}
