"""Proyecto de TATTOO STUDIO (sin Qt).

Un proyecto guarda **relaciones y parámetros**, no gráficos: cada diseño es un documento de Vector (.pfvector), un
diseño de Graphics o una imagen, y aquí solo va su ficha de `flow_assets` (ruta, fecha y tamaño, para saber si
cambió o desapareció) más lo que es propio del tatuaje: estilo, zona del cuerpo, tamaño en mm y estado.

Datos del cliente: solo un alias y notas libres. Nada de teléfonos, documentos ni datos de salud
(docs/tattoo_studio_arquitectura.md §6). Las fotos corporales (fase 6) irán aparte, con su consentimiento.

Las listas `stencils`, `bodymaps` y `exports` se rellenan en las fases siguientes; ya están en el formato para que
un proyecto de hoy se abra igual mañana.
"""
from __future__ import annotations

import copy
import os
import re
import time
import uuid

import flow_assets as FA
from textos import coma

FORMAT = "phootflow-tattoo"
VERSION = 1
EXT = ".pftattoo"
MM_PX = 96 / 25.4          # unidades de Vector por mm (las mismas que su importador de SVG)

STATUSES = {"idea": "Idea", "propuesta": "En propuesta", "aprobado": "Aprobado", "descartado": "Descartado"}

# Zonas del cuerpo (las del encargo). Sirven para ordenar diseños y, en la fase 6, para el body mapping.
ZONES = {
    "": "Sin zona",
    "arm": "Brazo", "forearm": "Antebrazo", "shoulder": "Hombro", "hand": "Mano",
    "leg": "Pierna", "thigh": "Muslo", "calf": "Pantorrilla", "foot": "Pie",
    "back": "Espalda", "chest": "Pecho", "abdomen": "Abdomen", "neck": "Cuello", "ribs": "Costillas",
}

# Qué se puede añadir como diseño (kind de flow_assets): vectores, diseños de Graphics e imágenes.
DESIGN_KINDS = ("vector", "design", "image", "photo")
MAX_SIZE_MM = 2000.0       # una espalda entera cabe de sobra; más es un error de unidades


def new_id(prefix: str = "t") -> str:
    return prefix + uuid.uuid4().hex[:10]


def new_project(name: str = "Proyecto sin título", style: str = "fine_line") -> dict:
    now = time.time()
    return normalize({"format": FORMAT, "version": VERSION, "id": new_id("tp"), "name": name, "created": now,
                      "modified": now, "style": style})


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


def _design(d: dict) -> dict | None:
    if not isinstance(d, dict) or not isinstance(d.get("asset"), str):
        return None
    out = {"id": d.get("id") if isinstance(d.get("id"), str) else new_id("d"),
           "asset": d["asset"],
           "name": str(d.get("name") or ""),
           "style": str(d.get("style") or ""),
           "zone": d.get("zone") if d.get("zone") in ZONES else "",
           "size_mm": _size(d.get("size_mm")),
           "status": d.get("status") if d.get("status") in STATUSES else "idea",
           "notes": str(d.get("notes") or ""),
           "added": _num(d.get("added"), time.time())}
    o = d.get("origin")
    out["origin"] = dict(o) if isinstance(o, dict) and o.get("kind") in ("manual", "import", "ai") else \
        {"kind": "import"}
    return out


def normalize(doc: dict) -> dict:
    """Completa y sanea un proyecto leído de disco (o recién creado). No inventa diseños ni borra fichas."""
    if not isinstance(doc, dict):
        raise ValueError("No es un proyecto de TATTOO STUDIO.")
    if doc.get("format") not in (None, FORMAT):
        raise ValueError("No es un proyecto de TATTOO STUDIO.")
    if int(_num(doc.get("version"), VERSION)) > VERSION:
        raise ValueError("Este proyecto es de una versión más nueva de PhootFlow. Actualiza para abrirlo.")
    d = copy.deepcopy(doc)
    d["format"], d["version"] = FORMAT, VERSION
    d["id"] = d["id"] if isinstance(d.get("id"), str) and re.fullmatch(r"[A-Za-z0-9_-]{3,40}", d["id"]) \
        else new_id("tp")
    d["name"] = str(d.get("name") or "Proyecto sin título")[:120]
    now = time.time()
    d["created"] = _num(d.get("created"), now)
    d["modified"] = _num(d.get("modified"), d["created"])
    d["style"] = str(d.get("style") or "fine_line")
    c = d.get("client") if isinstance(d.get("client"), dict) else {}
    d["client"] = {"alias": str(c.get("alias") or "")[:80], "notes": str(c.get("notes") or "")}
    p = d.get("privacy") if isinstance(d.get("privacy"), dict) else {}
    d["privacy"] = {"body_photos": [x for x in p.get("body_photos") or [] if isinstance(x, dict)],
                    "consent": p.get("consent") if isinstance(p.get("consent"), dict) else None,
                    "ai_allowed": bool(p.get("ai_allowed", False))}
    d["assets"] = {k: v for k, v in (d.get("assets") or {}).items()
                   if isinstance(k, str) and isinstance(v, dict) and v.get("path")} \
        if isinstance(d.get("assets"), dict) else {}
    designs, seen = [], set()
    for x in d.get("designs") or []:
        x = _design(x)
        if x and x["asset"] in d["assets"] and x["id"] not in seen:
            seen.add(x["id"])
            designs.append(x)
    d["designs"] = designs
    for k in ("stencils", "bodymaps", "exports"):
        d[k] = [x for x in d.get(k) or [] if isinstance(x, dict)]
    if d["bodymaps"]:
        from tattoo.placement import clean_map
        d["bodymaps"] = [clean_map(m) for m in d["bodymaps"]]
    d["notes"] = str(d.get("notes") or "")
    return d


# ------------------------------------------------------------------ diseños
def design(doc: dict, did: str) -> dict | None:
    return next((x for x in doc["designs"] if x["id"] == did), None)


def design_asset(doc: dict, d: dict) -> dict:
    return doc["assets"][d["asset"]]


def add_design(doc: dict, path: str, module: str = "file", style: str = "", zone: str = "",
               size_mm=None, status: str = "idea", origin: dict | None = None, name: str = "") -> dict:
    """Añade un archivo existente como diseño (por referencia: el archivo no se copia ni se toca).
    Si ese archivo ya está en el proyecto devuelve su diseño."""
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        raise ValueError(f"No existe el archivo: {path}")
    kind = FA.kind_for(path)
    if kind not in DESIGN_KINDS:
        raise ValueError("Solo se pueden añadir vectores (.pfvector, .svg), diseños de Graphics e imágenes.")
    aid = FA.asset_id(path)
    for x in doc["designs"]:                                # por la ruta: uno vuelto a enlazar conserva su id de antes
        if os.path.normcase(doc["assets"][x["asset"]]["path"]) == os.path.normcase(path):
            return x
    rec = FA.asset_record(path, module=module, kind=kind)
    if aid in doc["assets"]:                                # ese id es de un archivo que se movió a otro sitio
        aid = rec["id"] = new_id("a")
    FA.place(doc, rec)
    d = _design({"asset": aid, "name": name or os.path.splitext(os.path.basename(path))[0],
                 "style": style or doc.get("style", ""), "zone": zone, "size_mm": size_mm, "status": status,
                 "origin": origin or {"kind": "import"}})
    doc["designs"].append(d)
    return d


def set_design(doc: dict, did: str, **fields) -> dict:
    d = design(doc, did)
    if d is None:
        raise KeyError(did)
    merged = dict(d, **fields)
    new = _design(merged)
    new["id"], new["asset"], new["added"] = d["id"], d["asset"], d["added"]
    d.clear()
    d.update(new)
    return d


def remove_design(doc: dict, did: str) -> bool:
    """Quita el diseño del proyecto. El archivo sigue en su sitio; su ficha se va si nadie más la usa."""
    d = design(doc, did)
    if d is None:
        return False
    doc["designs"].remove(d)
    if d["asset"] not in _used(doc):
        doc["assets"].pop(d["asset"], None)
    return True


def drawing_mm(doc: dict, d: dict) -> list | None:
    """Lo que mide de verdad el dibujo (la mesa de VECTOR o el SVG); None si es una imagen o no se puede leer."""
    rec = design_asset(doc, d)
    if rec["kind"] != "vector":
        return None
    from tattoo import placement as PL
    try:
        return _size(PL.natural_mm(rec["path"]))
    except Exception:  # noqa: BLE001 — dañado o perdido: ya lo dice su aviso
        return None


def keep_links(doc: dict, now: dict) -> None:
    """Al deshacer o volver a una versión, los archivos siguen siendo los de ahora: lo ya visto no vuelve a salir como «ha cambiado»."""
    for aid, r in doc["assets"].items():
        o = now.get(aid)
        if o and o["path"] == r["path"]:
            r["mtime"], r["size"] = o.get("mtime"), o.get("size")


def links(doc: dict) -> dict:
    """{id de diseño: «ok» | «modified» | «missing»}."""
    return {d["id"]: FA.link_status(doc["assets"][d["asset"]]) for d in doc["designs"]}


def accept_change(doc: dict, did: str) -> None:
    """El archivo del diseño cambió en su módulo (Vector, Graphics…): se acepta la versión de ahora."""
    FA.update_link(doc, design(doc, did)["asset"])


def relink(doc: dict, did: str, new_path: str) -> int:
    """El archivo se movió: se apunta a su sitio nuevo sin perder el diseño. Si se movió la carpeta entera, los demás que faltan y están
    igual de colocados en la nueva van detrás. Cuántos más se han encontrado."""
    # (FA.relink también reescribe las páginas de un documento de Flow; aquí no hay páginas)
    if not os.path.isfile(new_path):
        raise ValueError(f"No existe el archivo: {new_path}")
    kind = FA.kind_for(new_path)
    if kind not in DESIGN_KINDS:
        raise ValueError("Ese archivo no es un diseño: elige un vector (.pfvector, .svg), un diseño de Graphics o una imagen.")
    aid = design(doc, did)["asset"]
    rec, new_path = doc["assets"][aid], os.path.abspath(new_path)
    a, b = rec["path"], new_path
    rec["path"], rec["kind"] = new_path, kind
    FA.update_link(doc, aid)
    a, b = os.path.dirname(a), os.path.dirname(b)
    while os.path.basename(a) and os.path.basename(a).lower() == os.path.basename(b).lower():
        a, b = os.path.dirname(a), os.path.dirname(b)       # lo común del final: queda la carpeta que se movió
    root, n = os.path.normcase(a).rstrip(os.sep) + os.sep, 0
    if os.path.normcase(a) == os.path.normcase(b):
        return 0
    for x, r in doc["assets"].items():
        if os.path.normcase(r["path"]).startswith(root) and not os.path.exists(r["path"]):
            p = os.path.join(b, r["path"][len(root):])
            if os.path.isfile(p):
                r["path"] = p
                FA.update_link(doc, x)
                n += 1
    return n


def svg_to_vector(doc: dict, did: str, folder: str, svg: str = "") -> str:
    """El SVG de un diseño pasa a ser un dibujo de VECTOR del proyecto, para poder retocarlo: el SVG no se toca y donde ya estaba puesto se
    sigue viendo, ahora con el dibujo. Devuelve su ruta. `svg`: el archivo que sale de vectorizar una imagen, si el diseño lo es."""
    import vector_model as VM
    import vector_svg as VS
    d = design(doc, did)
    old = d["asset"]
    vd, _rep = VS.open_svg_as_document(svg or doc["assets"][old]["path"])
    vd.setdefault("view", {})["stroke_unit"] = "mm"
    os.makedirs(folder, exist_ok=True)
    path = _free(folder, d["name"], VM.EXT)
    VM.save(vd, path)
    rec = FA.asset_record(path, module="vector", kind="vector")
    FA.place(doc, rec)
    d["asset"] = rec["id"]
    for m in doc["bodymaps"]:
        for p in m.get("placements", []):
            if p.get("design") == did and p.get("asset") == old:
                p["asset"] = rec["id"]
    if old not in _used(doc):
        doc["assets"].pop(old, None)
    return path


def _free(folder: str, name: str, ext: str) -> str:
    base = re.sub(r"[^\w\- ]+", "", name, flags=re.UNICODE).strip() or "diseño"
    path, n = os.path.join(folder, base + ext), 2
    while os.path.exists(path):
        path, n = os.path.join(folder, f"{base} {n}{ext}"), n + 1
    return path


def _used(doc: dict) -> set:
    return {x["asset"] for x in doc["designs"]} | {s.get("source") for s in doc["stencils"]} | \
        {s.get("result") for s in doc["stencils"]} | \
        {p.get("asset") for m in doc["bodymaps"] for p in m.get("placements", [])}


def new_vector_design(doc: dict, folder: str, name: str, w_mm: float, h_mm: float, style: str = "",
                      palette: list | None = None) -> dict:
    """Crea un documento de Vector vacío del tamaño del tatuaje (en mm) dentro de `folder` y lo añade. `palette`
    (la del estilo) entra como muestras del documento."""
    import vector_model as VM
    w_mm, h_mm = _num(w_mm, 0), _num(h_mm, 0)
    if not w_mm or not h_mm or w_mm <= 0 or h_mm <= 0:
        raise ValueError("El tamaño tiene que ser mayor que 0 mm.")
    w_mm, h_mm = min(w_mm, MAX_SIZE_MM), min(h_mm, MAX_SIZE_MM)
    name = (name or "Diseño").strip()[:80]
    vd = VM.new_document(w_mm * MM_PX, h_mm * MM_PX, name)
    vd["artboards"][0]["name"] = f"{name} · {coma(w_mm):g} × {coma(h_mm):g} mm"
    vd["swatches"] = [c for c in (palette or []) if isinstance(c, str)][:32]
    vd.setdefault("view", {})["stroke_unit"] = "mm"   # el tatuador piensa el trazo en mm
    os.makedirs(folder, exist_ok=True)
    path = _free(folder, name, VM.EXT)
    VM.save(vd, path)
    return add_design(doc, path, module="vector", style=style, size_mm=[w_mm, h_mm], name=name,
                      origin={"kind": "manual"})


# ------------------------------------------------------------------ estado del flujo
# Los pasos del flujo de un tatuador (docs/tattoo_studio_arquitectura.md §8). `available` dice qué secciones
# existen ya en esta versión; los demás pasos se ven, pero no se pueden pulsar.
STEPS = (("design", "Diseño"), ("composition", "Composición"), ("body", "Cuerpo"), ("stencil", "Stencil"),
         ("validate", "Validar"), ("export", "Exportar"))
AVAILABLE = {"design", "body", "stencil"}


def count(n: int, one: str, many: str = "") -> str:
    return f"{n} {one if n == 1 else many or one + 's'}"


def pipeline(doc: dict) -> list[dict]:
    """Estado real de cada paso: «done» (hecho), «next» (lo siguiente que toca), «todo» o «unavailable»."""
    live = [d for d in doc["designs"] if d["status"] != "descartado"]
    done = {"design": bool(live),
            "composition": any(len(m.get("placements", [])) > 1 for m in doc["bodymaps"]),
            "body": bool(doc["bodymaps"]),
            "stencil": bool(doc["stencils"]),
            "validate": any(e.get("preflight") for e in doc["exports"]),
            "export": bool(doc["exports"])}
    detail = {"design": count(len(live), "diseño") if live else "Crea o añade un diseño",
              "composition": "", "body": "", "stencil": count(len(doc["stencils"]), "stencil") if doc["stencils"]
              else "", "validate": "", "export": count(len(doc["exports"]), "exportación", "exportaciones") if doc["exports"] else ""}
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
    by = {s: 0 for s in STATUSES}
    for d in doc["designs"]:
        by[d["status"]] += 1
    return {"designs": len(doc["designs"]), "by_status": by, "stencils": len(doc["stencils"]),
            "bodymaps": len(doc["bodymaps"]), "exports": len(doc["exports"]),
            "broken_links": sum(1 for s in links(doc).values() if s != "ok")}
