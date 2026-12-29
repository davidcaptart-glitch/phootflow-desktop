"""SIGNAGE STUDIO · Proyecto de rotulación (sin Qt). Formato `.pfsignage` (JSON).

Un proyecto guarda **relaciones y decisiones**, no geometría ni píxeles: el vehículo es una referencia al catálogo
(id + versión + huella, `signage.catalog.ref_of`), las fotos de referencia son fichas de `flow_assets` (el archivo no
se copia ni se toca) y el diseño de cada propuesta vivirá en su lámina (documento de Flow, una página por cara; fase
2b). Lo que aún no existe (`renders`, `exports`, `measurements`) ya tiene su sitio para que un proyecto de hoy se abra
igual mañana. `log` guarda los cambios de estado.

Estados de la especificación: draft → design → client_review → approved → production → completed → archived. Se
puede volver atrás. Al aprobar, la propuesta activa queda **aprobada y bloqueada**: nada la cambia sin desbloquearla a
mano (ni la IA ni una migración de catálogo), y la vista guarda una versión con nombre.
"""
from __future__ import annotations

import copy
import os
import re
import time
import uuid

import flow_assets as FA
from signage import catalog as C

FORMAT = "phootflow-signage"
VERSION = 1
EXT = ".pfsignage"

STATUSES = {"draft": "Borrador", "design": "Diseño", "client_review": "Revisión del cliente", "approved": "Aprobado",
            "production": "En producción", "completed": "Terminado", "archived": "Archivado"}
OPEN_STATUSES = ("draft", "design", "client_review", "approved", "production")
REFERENCE_KINDS = ("photo", "image")
FINISHES = {"gloss": "Brillo", "satin": "Satinado", "matte": "Mate"}
MAX_VARIANTS = 50
MAX_MM = 5000.0           # anchos de bobina, solapes y excesos: más es un error de unidades

# pasos del flujo y los que existen en esta versión (los demás se ven, pero no se pulsan)
STEPS = (("project", "Proyecto"), ("vehicle", "Vehículo"), ("design", "Diseño"), ("preview", "Vista 3D"),
         ("layout", "Paños"), ("production", "Archivos"))
AVAILABLE = {"project", "vehicle", "design", "preview", "layout", "production"}


def new_id(prefix: str = "sg") -> str:
    return prefix + uuid.uuid4().hex[:10]


def _num(v, default=None, lo=None, hi=None):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    if v != v:  # NaN
        return default
    if lo is not None and v < lo:
        return default
    if hi is not None and v > hi:
        return default
    return v


def _variant(x: dict) -> dict | None:
    if not isinstance(x, dict):
        return None
    ap = x.get("approved") if isinstance(x.get("approved"), dict) else None
    return {"id": x["id"] if isinstance(x.get("id"), str) and x["id"] else new_id("v"),
            "name": str(x.get("name") or "Propuesta")[:80],
            "sheet": x["sheet"] if isinstance(x.get("sheet"), str) and x["sheet"] else None,
            "panels": {k: dict(p) for k, p in (x.get("panels") or {}).items() if isinstance(p, dict)}
            if isinstance(x.get("panels"), dict) else {},
            "base_color": x["base_color"] if isinstance(x.get("base_color"), str)
            and re.fullmatch(r"#[0-9A-Fa-f]{6}", x["base_color"]) else None,
            "notes": str(x.get("notes") or ""),
            "finish": x["finish"] if x.get("finish") in FINISHES else "gloss",      # cómo se ve el vinilo en 3D
            "show": bool(x.get("show", True)),                                      # ¿va en lo que se enseña al cliente?
            "approved": {"when": _num(ap.get("when"), time.time()), "status_log": int(_num(ap.get("status_log"), 0)),
                         "art": str(ap.get("art") or "")[:64]}                      # huella de lo aprobado (signage.client.art_sig)
            if ap else None,
            "created": _num(x.get("created"), time.time())}


def new_project(name: str = "Proyecto sin título", client: str = "") -> dict:
    now = time.time()
    return normalize({"format": FORMAT, "version": VERSION, "id": new_id(), "name": name, "created": now,
                      "modified": now, "client": {"name": client}})


WAYS = ("h", "v", "auto")        # paños tumbados, de pie, o como salgan menos


def normalize(doc: dict) -> dict:
    """Completa y sanea un proyecto leído de disco (o recién creado). No inventa datos ni borra fichas."""
    if not isinstance(doc, dict) or doc.get("format") not in (None, FORMAT):
        raise ValueError("No es un proyecto de SIGNAGE STUDIO.")
    if int(_num(doc.get("version"), VERSION)) > VERSION:
        raise ValueError("Este proyecto es de una versión más nueva de PhootFlow. Actualiza para abrirlo.")
    d = copy.deepcopy(doc)
    d["format"], d["version"] = FORMAT, VERSION
    d["id"] = d["id"] if isinstance(d.get("id"), str) and re.fullmatch(r"[A-Za-z0-9_-]{3,40}", d["id"]) \
        else new_id()
    d["name"] = str(d.get("name") or "Proyecto sin título")[:120]
    now = time.time()
    d["created"] = _num(d.get("created"), now)
    d["modified"] = _num(d.get("modified"), d["created"])
    c = d.get("client") if isinstance(d.get("client"), dict) else {}
    d["client"] = {"name": str(c.get("name") or "")[:120], "ref": str(c.get("ref") or "")[:80],
                   "contact": str(c.get("contact") or "")[:200]}
    d["status"] = d.get("status") if d.get("status") in STATUSES else "draft"
    d["brand"] = str(d.get("brand") or "")[:64]          # id de la marca de brand_core (fase 7 de BRAND)
    veh = d.get("vehicle")
    d["vehicle"] = {"id": str(veh["id"]), "name": str(veh.get("name") or veh["id"])[:120],
                    "model_version": int(_num(veh.get("model_version"), 1)),
                    "sha256": str(veh.get("sha256") or "")[:64],
                    "precision": veh.get("precision") if veh.get("precision") in C.PRECISION else "illustrative"} \
        if isinstance(veh, dict) and veh.get("id") else None
    m = d.get("measurements") if isinstance(d.get("measurements"), dict) else {}
    d["measurements"] = {f: x for f, x in m.items() if f in C.FACES and isinstance(x, dict)}
    variants, seen = [], set()
    for x in d.get("variants") or []:
        x = _variant(x)
        if x and x["id"] not in seen:
            seen.add(x["id"])
            variants.append(x)
    if not variants:
        variants = [_variant({"name": "Propuesta A"})]
    d["variants"] = variants[:MAX_VARIANTS]
    if d.get("active_variant") not in {v["id"] for v in d["variants"]}:
        d["active_variant"] = d["variants"][0]["id"]
    d["assets"] = {k: v for k, v in d["assets"].items() if isinstance(k, str) and isinstance(v, dict) and v.get("path")} \
        if isinstance(d.get("assets"), dict) else {}
    d["references"] = [a for a in dict.fromkeys(d.get("references") or []) if a in d["assets"]]
    p = d.get("production") if isinstance(d.get("production"), dict) else {}
    t = p.get("tiling") if isinstance(p.get("tiling"), dict) else {}
    # sin valores por defecto inventados: lo que no se ha decidido queda en None (docs §8)
    d["production"] = {"profile": str(p.get("profile") or "generico"),
                       "icc": str(p.get("icc") or ""),                       # el perfil de color de su imprenta, si se elige aquí
                       "tol_mm": _num(p.get("tol_mm"), None, 0.1, 100),      # cuánto puede desviarse una medida: lo dice el taller
                       "tiling": {"roll_mm": _num(t.get("roll_mm"), None, 1, MAX_MM),
                                  "overlap_mm": _num(t.get("overlap_mm"), None, 0, MAX_MM),
                                  "excess_mm": _num(t.get("excess_mm"), None, 0, MAX_MM),
                                  "direction": t.get("direction") if t.get("direction") in WAYS else None,      # None = el del taller
                                  "faces": {f: x for f, x in (t.get("faces") if isinstance(t.get("faces"), dict) else {}).items()
                                            if f in C.FACES and x in WAYS}}}      # el sentido de los paños de cada cara
    s = d.get("proposal") if isinstance(d.get("proposal"), dict) else {}      # lo que recibe el cliente (signage.client)
    d["proposal"] = {**{k: bool(s.get(k, True)) for k in ("views", "flats", "notice")},
                     "how": s.get("how") if s.get("how") in ("link", "pdf") else "link", "fid": str(s.get("fid") or "")}
    for k in ("renders", "exports"):
        d[k] = [x for x in d.get(k) or [] if isinstance(x, dict)]
    d["notes"] = str(d.get("notes") or "")
    d["log"] = [x for x in d.get("log") or [] if isinstance(x, dict) and x.get("to") in STATUSES][-200:]
    return d


# ------------------------------------------------------------------ estado
def set_status(doc: dict, status: str, note: str = "") -> bool:
    """Cambia el estado y lo apunta. Al pasar a «approved» la propuesta activa queda aprobada y bloqueada."""
    if status not in STATUSES:
        raise ValueError(f"Estado desconocido: {status}")
    if doc["status"] == status:
        return False
    doc["log"].append({"when": time.time(), "from": doc["status"], "to": status, "note": str(note)[:200],
                       "variant": doc["active_variant"]})
    doc["status"] = status
    if status == "approved":
        v = active_variant(doc)
        v["approved"] = {"when": time.time(), "status_log": len(doc["log"]) - 1}
    return True


def approve_variant(doc: dict, vid: str, note: str = "") -> None:
    """Aprueba **esa** propuesta (la que ha elegido el cliente) y la deja bloqueada, aunque se estuviera trabajando en otra."""
    v = variant(doc, vid)
    if v is None:
        raise KeyError(vid)
    doc["active_variant"] = vid
    if doc["status"] in ("draft", "design", "client_review"):
        set_status(doc, "approved", note)
    elif not is_locked(v):
        doc["log"].append({"when": time.time(), "from": doc["status"], "to": doc["status"], "note": str(note)[:200], "variant": vid})
        v["approved"] = {"when": time.time(), "status_log": len(doc["log"]) - 1}


def clean_copy(doc: dict) -> None:
    """Un proyecto duplicado nace sin aprobar, sin lo enviado al cliente y sin los archivos de taller del otro."""
    for v in doc["variants"]:
        v["approved"] = None
    if doc["status"] not in ("draft", "design"):
        doc["status"] = "design"
    doc["exports"], doc["log"] = [], []
    doc["proposal"]["fid"] = ""


# ------------------------------------------------------------------ vehículo
def set_vehicle(doc: dict, v: dict) -> None:
    """Elige el vehículo (una ficha del catálogo). Con una propuesta aprobada no se cambia: crea otra primero."""
    if any(x["approved"] for x in doc["variants"]):
        raise ValueError("Hay una propuesta aprobada: para cambiar de vehículo, desbloquéala o crea otro proyecto.")
    doc["vehicle"] = C.ref_of(v)


def clear_vehicle(doc: dict) -> None:
    if any(x["approved"] for x in doc["variants"]):
        raise ValueError("Hay una propuesta aprobada: desbloquéala antes de quitar el vehículo.")
    doc["vehicle"] = None


# ------------------------------------------------------------------ propuestas
def variant(doc: dict, vid: str) -> dict | None:
    return next((x for x in doc["variants"] if x["id"] == vid), None)


def active_variant(doc: dict) -> dict:
    return variant(doc, doc["active_variant"]) or doc["variants"][0]


def is_locked(v: dict) -> bool:
    return bool(v.get("approved"))


def _unique_name(doc: dict, base: str) -> str:
    names = {x["name"] for x in doc["variants"]}
    if base not in names:
        return base
    k = 2
    while f"{base} {k}" in names:
        k += 1
    return f"{base} {k}"


def add_variant(doc: dict, name: str = "") -> dict:
    if len(doc["variants"]) >= MAX_VARIANTS:
        raise ValueError(f"Como mucho {MAX_VARIANTS} propuestas por proyecto.")
    letter = chr(ord("A") + len(doc["variants"]) % 26)
    v = _variant({"name": _unique_name(doc, name.strip() or f"Propuesta {letter}")})
    doc["variants"].append(v)
    doc["active_variant"] = v["id"]
    return v


def duplicate_variant(doc: dict, vid: str) -> dict:
    """Copia editable de una propuesta (también de una aprobada: la copia nace sin aprobar). Aquí solo la ficha;
    la lámina la copia `signage.sheet.duplicate` (archivos en disco)."""
    if len(doc["variants"]) >= MAX_VARIANTS:
        raise ValueError(f"Como mucho {MAX_VARIANTS} propuestas por proyecto.")
    src = variant(doc, vid)
    if src is None:
        raise KeyError(vid)
    v = _variant(dict(copy.deepcopy(src), id=new_id("v"), name=_unique_name(doc, src["name"] + " (copia)"),
                      approved=None, sheet=None, created=time.time()))
    doc["variants"].insert(doc["variants"].index(src) + 1, v)
    doc["active_variant"] = v["id"]
    return v


def rename_variant(doc: dict, vid: str, name: str) -> None:
    v = variant(doc, vid)
    if v is None:
        raise KeyError(vid)
    if name.strip():
        v["name"] = _unique_name(doc, name.strip()[:80]) if name.strip() != v["name"] else v["name"]


def remove_variant(doc: dict, vid: str) -> None:
    v = variant(doc, vid)
    if v is None:
        raise KeyError(vid)
    if is_locked(v):
        raise ValueError("Una propuesta aprobada no se elimina: desbloquéala antes.")
    if len(doc["variants"]) == 1:
        raise ValueError("El proyecto necesita al menos una propuesta.")
    i = doc["variants"].index(v)
    doc["variants"].remove(v)
    if doc["active_variant"] == vid:
        doc["active_variant"] = doc["variants"][max(0, i - 1)]["id"]


def unlock_variant(doc: dict, vid: str) -> None:
    """Quita la aprobación (decisión explícita del usuario; queda en el registro)."""
    v = variant(doc, vid)
    if v is None:
        raise KeyError(vid)
    if v["approved"]:
        v["approved"] = None
        doc["log"].append({"when": time.time(), "from": doc["status"], "to": doc["status"],
                           "note": f"Desbloqueada la propuesta «{v['name']}»", "variant": vid})


def set_variant(doc: dict, vid: str, **fields) -> None:
    v = variant(doc, vid)
    if v is None:
        raise KeyError(vid)
    if is_locked(v):
        raise ValueError("La propuesta está aprobada: desbloquéala o duplícala para cambiarla.")
    keys = ("base_color", "notes", "finish")
    v.update({k: fields[k] for k in keys if k in fields})
    new = _variant(v)
    v.update({k: new[k] for k in keys})


# ------------------------------------------------------------------ fotos de referencia
def add_reference(doc: dict, path: str) -> str:
    """Foto del vehículo real, por referencia (no se copia). Es material de presentación y simulación: nunca una
    plantilla de medidas. Devuelve su id de recurso."""
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        raise ValueError(f"No existe el archivo: {path}")
    kind = FA.kind_for(path)
    if kind not in REFERENCE_KINDS:
        raise ValueError("Solo fotos e imágenes (JPEG, PNG, TIFF, HEIC, RAW…).")
    aid = FA.asset_id(path)
    if aid not in doc["assets"]:
        FA.place(doc, FA.asset_record(path, module="file", kind=kind))
    if aid not in doc["references"]:
        doc["references"].append(aid)
    return aid


def lost_references(doc: dict) -> list[str]:
    """Nombres de las fotos del vehículo que ya no están en su sitio."""
    return [os.path.basename(doc["assets"][a]["path"]) for a in doc["references"] if not os.path.isfile(doc["assets"][a]["path"])]


def relink_references(doc: dict, folder: str) -> int:
    """Busca por su nombre, en `folder` y lo que tenga dentro, las que faltan. Con dos del mismo nombre no elige."""
    want = {n.lower() for n in lost_references(doc)}
    names: dict[str, list[str]] = {}
    for base, dirs, files in os.walk(folder) if want else ():
        dirs[:] = [x for x in dirs if not x.startswith(".")]
        for n in files:
            if n.lower() in want:
                names.setdefault(n.lower(), []).append(os.path.join(base, n))
    found = 0
    for a in doc["references"]:
        rec = doc["assets"][a]
        got = names.get(os.path.basename(rec["path"]).lower()) or []
        if len(got) == 1 and not os.path.isfile(rec["path"]):
            st = os.stat(got[0])
            rec.update(path=os.path.abspath(got[0]), mtime=st.st_mtime, size=st.st_size)
            found += 1
    return found


def remove_reference(doc: dict, aid: str) -> None:
    if aid in doc["references"]:
        doc["references"].remove(aid)
    doc["assets"].pop(aid, None)


def links(doc: dict) -> dict:
    return {aid: FA.link_status(doc["assets"][aid]) for aid in doc["references"]}


# ------------------------------------------------------------------ producción
def set_tiling(doc: dict, **kw) -> None:
    t = doc["production"]["tiling"]
    for k in ("roll_mm", "overlap_mm", "excess_mm"):
        if k in kw:
            lo = 1 if k == "roll_mm" else 0
            t[k] = _num(kw[k], None, lo, MAX_MM) if kw[k] is not None else None
    if kw.get("direction") in WAYS:
        if kw.get("face"):
            t["faces"][kw["face"]] = kw["direction"]
        else:
            t["direction"] = kw["direction"]


# ------------------------------------------------------------------ resumen
def pipeline(doc: dict) -> list[dict]:
    """Estado real de cada paso: «done», «next» (lo siguiente que toca), «todo» o «unavailable»."""
    done = {"project": bool(doc["name"]), "vehicle": doc["vehicle"] is not None,
            "design": any(v["sheet"] for v in doc["variants"]), "preview": bool(doc["renders"]),
            "layout": bool(doc["production"]["tiling"]["roll_mm"]), "production": any(x.get("ready") for x in doc["exports"])}
    detail = {"project": STATUSES[doc["status"]],
              "vehicle": doc["vehicle"]["name"] if doc["vehicle"] else "Elige un vehículo del catálogo",
              "design": "Lámina por cara, con Graphics", "preview": "Cómo queda puesto, para enseñarlo", "layout": "Cómo se parte para imprimirlo", "production": "Revisión y archivos para el taller"}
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
    return {"status": doc["status"], "client": doc["client"]["name"],
            "vehicle": doc["vehicle"]["name"] if doc["vehicle"] else "",
            "variants": len(doc["variants"]), "approved": sum(1 for v in doc["variants"] if v["approved"]),
            "references": len(doc["references"]),
            "broken_links": sum(1 for s in links(doc).values() if s != "ok")}
