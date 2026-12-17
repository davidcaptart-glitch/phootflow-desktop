"""Operaciones de ENGRAVING STUDIO (sin Qt): qué hace el láser con cada parte del diseño.

Como en los programas de láser, el diseño se reparte **por color**: cada color de relleno es un barrido, cada
color de trazo sigue la línea, y las fotos van aparte. De ahí sale una operación por clave:

    clave = "fill:#RRGGBB" | "line:#RRGGBB" | "image"

    doc["operations"] = [{"id", "key", "name", "kind": line|fill|cut|image, "enabled",
                          "power" %, "speed" mm/min, "passes", "interval_mm", "source": None|manual|material|test,
                          "material", "missing"}]

El orden de la lista es el orden de trabajo (por defecto: fotos, rellenos, líneas y los cortes al final). Una
operación cuyo color ya no está en el diseño se conserva marcada `missing` (deshacer en Vector la recupera) y no se
graba. Los valores empiezan vacíos: salen del material del trabajo (`apply_material`) o los escribe el usuario.

El material del trabajo se guarda **copiado** en `doc["material"]` (id, nombre, tipo, recetas en ese momento):
el trabajo no cambia si luego se edita la biblioteca, y `material_stale` avisa de que cambió.
"""
from __future__ import annotations

import copy
import csv
import time
import uuid

from engraving import materials as MT
from engraving import products as PR

KINDS = MT.KINDS
ORDER = {"image": 0, "fill": 1, "line": 2, "cut": 3}
SOURCE_KIND = {"fill": "fill", "line": "line", "image": "image"}   # tipo propuesto para una clave nueva
ALLOWED = {"fill": ("fill", "line", "cut"), "line": ("line", "cut", "fill"), "image": ("image",)}
VALUE_KEYS = ("power", "speed", "passes", "interval_mm")


def _hex(v) -> str | None:
    """Color de relleno o trazo → «#RRGGBB» (un degradado cuenta por su primera parada)."""
    if isinstance(v, dict):
        stops = v.get("stops") or []
        v = stops[0].get("c") if stops and isinstance(stops[0], dict) else None
    if not isinstance(v, str) or not v.startswith("#") or len(v) not in (4, 7, 9):
        return None
    if len(v) == 4:
        v = "#" + "".join(c * 2 for c in v[1:])
    return v[:7].upper()


def collect(vd: dict) -> list[dict]:
    """Lo que hay en el diseño, agrupado por clave → [{"key", "source", "color", "count", "nodes"}], en el orden
    en que aparece. Sin la guía de la pieza ni lo oculto."""
    import vector_model as VM
    found: dict[str, dict] = {}

    def add(key, source, color, nid):
        e = found.setdefault(key, {"key": key, "source": source, "color": color, "count": 0, "nodes": []})
        e["count"] += 1
        e["nodes"].append(nid)

    def rec(node):
        if not node.get("visible", True):
            return
        t = node.get("type")
        if t == "group":
            for c in node.get("children", []):
                rec(c)
            return
        if t in ("image", "raster"):
            add("image", "image", None, node["id"])
            return
        st = node.get("style") or {}
        fill = _hex(st.get("fill"))
        stroke = _hex(st.get("stroke")) if (st.get("stroke_w") or 0) > 0 else None
        if fill and t != "line":
            add(f"fill:{fill}", "fill", fill, node["id"])
        if stroke:
            add(f"line:{stroke}", "line", stroke, node["id"])

    for lay in VM.layers(vd):
        if not PR.is_guide(lay):
            rec(lay)
    return list(found.values())


def _name(key: str) -> str:
    if key == "image":
        return "Fotos"
    src, color = key.split(":", 1)
    return f"{'Relleno' if src == 'fill' else 'Trazo'} {color}"


def new_op(key: str, kind: str | None = None) -> dict:
    src = key.split(":", 1)[0]
    return {"id": "o" + uuid.uuid4().hex[:8], "key": key, "name": _name(key),
            "kind": kind if kind in ALLOWED.get(src, ()) else SOURCE_KIND.get(src, "line"), "enabled": True,
            "power": None, "speed": None, "passes": 1, "interval_mm": None, "source": None, "material": None,
            "missing": False}


def clean_op(o: dict) -> dict:
    o = dict(o)
    src = str(o.get("key", "")).split(":", 1)[0]
    if src not in ALLOWED:
        raise ValueError("Operación sin clave válida.")
    if o.get("kind") not in ALLOWED[src]:
        o["kind"] = SOURCE_KIND[src]
    r = MT.clean_recipe(o, o["kind"] if o["kind"] in MT.NEEDS_INTERVAL else "line")
    o.update({k: r[k] for k in VALUE_KEYS})
    o["id"] = o.get("id") or "o" + uuid.uuid4().hex[:8]
    o["name"] = str(o.get("name") or _name(o["key"]))[:80]
    o["enabled"] = bool(o.get("enabled", True))
    o["missing"] = bool(o.get("missing"))
    o["source"] = o.get("source") if o.get("source") in ("manual", "material", "test") else None
    return o


def ops(doc: dict) -> list[dict]:
    return doc["operations"]


def by_key(doc: dict, key: str) -> dict | None:
    return next((o for o in doc["operations"] if o.get("key") == key), None)


def sync(doc: dict, vd: dict) -> dict:
    """Pone las operaciones al día con el diseño: añade las claves nuevas (con el material del trabajo, si tiene
    receta para ese tipo), marca `missing` las que ya no están y desmarca las que vuelven. Nada se borra.
    → {"added": [...], "missing": [...]}"""
    found = {e["key"]: e for e in collect(vd)}
    doc["operations"] = [clean_op(o) for o in doc["operations"] if isinstance(o, dict) and o.get("key")]
    have = {o["key"] for o in doc["operations"]}
    added = []
    for key in found:
        if key not in have:
            o = new_op(key)
            if doc.get("material"):
                _fill_from(o, doc["material"])
            doc["operations"].append(o)
            added.append(key)
    missing = []
    for o in doc["operations"]:
        o["missing"] = o["key"] not in found
        if o["missing"]:
            missing.append(o["key"])
    if added:
        sort_default(doc, only_new=set(added))
    return {"added": added, "missing": missing}


def sort_default(doc: dict, only_new: set | None = None) -> None:
    """Orden habitual: fotos, rellenos, líneas y cortes al final (lo que se corta se mueve). Con `only_new`, las
    que ya estaban conservan su orden y solo las nuevas se colocan."""
    if only_new is None:
        doc["operations"].sort(key=lambda o: ORDER.get(o["kind"], 9))
        return
    old = [o for o in doc["operations"] if o["key"] not in only_new]
    for o in [o for o in doc["operations"] if o["key"] in only_new]:
        i = len(old)
        while i > 0 and ORDER.get(old[i - 1]["kind"], 9) > ORDER.get(o["kind"], 9):
            i -= 1
        old.insert(i, o)
    doc["operations"][:] = old


def move(doc: dict, op_id: str, delta: int) -> bool:
    L = doc["operations"]
    i = next((k for k, o in enumerate(L) if o["id"] == op_id), -1)
    j = i + delta
    if i < 0 or not 0 <= j < len(L):
        return False
    L[i], L[j] = L[j], L[i]
    return True


def update(doc: dict, op_id: str, **values) -> dict:
    """Cambia una operación. Tocar un valor a mano la marca como `manual`."""
    o = next((o for o in doc["operations"] if o["id"] == op_id), None)
    if o is None:
        raise KeyError(op_id)
    o.update(values)
    if any(k in values for k in VALUE_KEYS) and "source" not in values:
        o["source"] = "manual"
    o.update(clean_op(o))
    return o


# ------------------------------------------------------------------ material del trabajo
def snapshot(m: dict) -> dict:
    return {"id": m["id"], "name": m["name"], "type": m["type"], "thickness_mm": m.get("thickness_mm"),
            "recipes": copy.deepcopy(m.get("recipes") or {}), "taken": time.time()}


def _fill_from(o: dict, mat: dict) -> bool:
    r = (mat.get("recipes") or {}).get(o["kind"])
    if not MT.complete(r, o["kind"]):
        return False
    o.update({k: r.get(k) for k in VALUE_KEYS})
    if o["kind"] not in MT.NEEDS_INTERVAL:
        o["interval_mm"] = None
    o["source"], o["material"] = "material", mat["id"]
    return True


def apply_material(doc: dict, m: dict | None, overwrite: bool = True) -> list[str]:
    """Pone el material en el trabajo (copia) y, en cada operación cuyo tipo tiene receta completa, sus valores.
    Sin `overwrite` no toca las escritas a mano. Con None quita el material (las operaciones se quedan).
    → claves de las operaciones rellenadas."""
    if m is None:
        doc["material"] = None
        return []
    doc["material"] = snapshot(m)
    done = []
    for o in doc["operations"]:
        if not overwrite and o.get("source") == "manual":
            continue
        if _fill_from(o, doc["material"]):
            done.append(o["key"])
    return done


def material_stale(doc: dict, lib: MT.Library) -> bool | None:
    """¿Cambiaron las recetas del material en la biblioteca desde que se tomó? None = ya no está en ella."""
    mat = doc.get("material")
    if not mat:
        return False
    cur = lib.get(mat["id"])
    if cur is None:
        return None
    strip = lambda rs: {k: {kk: v.get(kk) for kk in VALUE_KEYS} for k, v in (rs or {}).items()}  # noqa: E731
    return strip(cur["recipes"]) != strip(mat.get("recipes"))


# ------------------------------------------------------------------ estado y avisos
def ready(o: dict) -> bool:
    if o.get("missing") or not o.get("enabled"):
        return True
    return MT.complete(o, o["kind"]) if o["kind"] in MT.NEEDS_INTERVAL else \
        o.get("power") is not None and bool(o.get("speed"))


def issues(doc: dict, vd: dict | None = None) -> list[dict]:
    """[{"level": error|warn|info, "op": id|None, "text"}] para la vista (el preflight completo es la fase 5)."""
    out = []
    mat = doc.get("material")
    if mat:
        laser, why = MT.type_of(mat.get("type"))["laser"], MT.type_of(mat.get("type")).get("warn", "")
        if laser == "no":
            out.append({"level": "error", "op": None, "text": f"{mat['name']}: no se debe grabar con láser. {why}"})
        elif laser == "caution" and why:
            out.append({"level": "warn", "op": None, "text": f"{mat['name']}: {why}"})
    else:
        out.append({"level": "info", "op": None,
                    "text": "Sin material: los valores de cada operación los escribes tú."})
    active = [o for o in doc["operations"] if o.get("enabled") and not o.get("missing")]
    if doc["operations"] and not active:
        out.append({"level": "warn", "op": None, "text": "No hay ninguna operación activa: no se grabaría nada."})
    for o in active:
        if not ready(o):
            falta = [n for k, n in (("power", "potencia"), ("speed", "velocidad")) if o.get(k) in (None, 0)]
            if o["kind"] in MT.NEEDS_INTERVAL and not o.get("interval_mm"):
                falta.append("intervalo")
            out.append({"level": "warn", "op": o["id"], "text": f"{o['name']}: falta {', '.join(falta)}."})
    if vd is not None:
        img = by_key(doc, "image")
        if img and img.get("enabled") and not img.get("missing"):
            from engraving import imageprep as IP
            dpis = {IP.prep_of(doc, n["id"])["dpi"] for n in IP.image_nodes(vd)}
            mat_iv = ((mat or {}).get("recipes") or {}).get("image", {}).get("interval_mm") if mat else None
            if len(dpis) > 1:
                out.append({"level": "info", "op": img["id"],
                            "text": "Las fotos tienen resoluciones distintas: el intervalo de cada una sale de "
                                    "sus ppp."})
            if mat_iv and dpis and any(abs(25.4 / d - mat_iv) > mat_iv * 0.05 for d in dpis):
                out.append({"level": "warn", "op": img["id"],
                            "text": f"La prueba del material se hizo a {mat_iv:g} mm entre líneas y las fotos se "
                                    f"tramaron a otra resolución: el tono puede cambiar.".replace(".", ",", 1)})
    return out


def table(doc: dict) -> list[dict]:
    """Filas para mostrar o exportar (solo las que se graban, en orden)."""
    rows = []
    for n, o in enumerate([o for o in doc["operations"] if o.get("enabled") and not o.get("missing")], 1):
        rows.append({"orden": n, "operacion": o["name"], "color": o["key"].split(":", 1)[-1] if ":" in o["key"]
                     else "", "tipo": KINDS[o["kind"]], "potencia_pct": o.get("power"), "velocidad_mm_min":
                     o.get("speed"), "pasadas": o.get("passes"), "intervalo_mm": o.get("interval_mm")})
    return rows


def export_csv(doc: dict, path: str) -> str:
    """Tabla de operaciones (para pasar los valores al programa del láser hasta que exista el G-code)."""
    rows = table(doc)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["orden"], delimiter=";")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if v is None else f"{v:g}".replace(".", ",") if isinstance(v, float) else v)
                        for k, v in r.items()})
    return path
