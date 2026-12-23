"""SIGNAGE STUDIO · Catálogo de vehículos (sin Qt): fichas técnicas, categorías, precisión y versiones.

Cada vehículo es una carpeta con su ficha (`vehiculo.json`) y, cuando la tenga, su geometría:

    assets/signage/vehiculos/<id>/                    incluidos con PhootFlow
    %APPDATA%\\PhootFlow\\signage\\vehiculos\\<id>\\      del usuario: mandan sobre los incluidos con el mismo id

Añadir un vehículo es añadir una carpeta: el workspace no cambia. Una ficha dañada se aparta (`errors`) sin tumbar
el resto del catálogo.

Reglas (docs/signage_studio_arquitectura.md §3 y §8):
- **Nada se inventa.** Una dimensión que no se conoce queda en None; nunca se rellena con un valor «típico».
- Tres orígenes: `parametric` (genérico, la malla sale de parámetros), `imported` (glTF/OBJ) y `oem` (datos del
  fabricante con permiso). Un modelo genérico no lleva fabricante: no se presenta como un modelo comercial.
- La **precisión** va por vehículo y por cara. Solo `measured`, `verified_template` y `oem` permiten archivos «listos
  para producción»; `illustrative` sirve para diseñar y presentar.
- Versión: `model_version` (entero que sube con cada cambio de geometría) + huella `sha256`. Un proyecto guarda las
  dos y se le avisa si el catálogo cambió (`check_ref`); nunca se migra solo.
- Los **paramétricos** (`signage.parametric`) no guardan geometría: caras, paneles, zonas y juntas se construyen al
  cargar desde `params`; la versión del generador entra en la huella. `check_catalog` repasa todo el catálogo.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re

from signage import parametric as P

FORMAT = "phootflow-vehicle"
SCHEMA = 1
FICHA = "vehiculo.json"

# categoría → (nombre, {subcategoría: nombre}). `future` = ampliación prevista, todavía sin modelos
CATEGORIES = {
    "van": ("Furgonetas", {"compact": "Compacta", "medium": "Mediana", "large": "Grande",
                           "high_roof": "Techo elevado", "cargo": "De carga", "glazed": "Acristalada"}),
    "car": ("Automóviles", {"compact": "Compacto", "sedan": "Berlina", "suv": "SUV", "offroad": "Todoterreno",
                            "sports": "Deportivo"}),
    "industrial": ("Vehículos industriales", {"pickup": "Pick-up", "rigid_truck": "Camión rígido",
                                              "box_truck": "Camión con caja", "articulated": "Camión articulado",
                                              "special": "Comercial especial"}),
    "transport": ("Transporte colectivo", {"minibus": "Minibús", "passenger_van": "Furgoneta de pasajeros",
                                           "bus": "Autobús"}),
    "future": ("Ampliación futura", {"motorcycle": "Motocicleta", "trailer": "Remolque",
                                     "machinery": "Maquinaria industrial", "special": "Vehículo especial"}),
}

ORIGINS = {"parametric": "Genérico paramétrico", "imported": "Modelo importado",
           "oem": "Específico de fabricante y versión", "measured": "Medido por ti"}

# nivel → (nombre, ¿permite archivos listos para producción?)
PRECISION = {
    "illustrative": ("Orientativo (sin verificar)", False),
    "measured": ("Medido en el vehículo", True),
    "verified_template": ("Plantilla verificada a 1:1", True),
    "oem": ("Datos del fabricante", True),
}

FACES = {"left": "Lateral izquierdo", "right": "Lateral derecho", "front": "Frontal", "rear": "Trasera",
         "top": "Techo"}

DIMS = {"length": "Longitud", "width": "Anchura", "height": "Altura", "wheelbase": "Distancia entre ejes"}
MAX_DIM_MM = 30000.0     # un articulado largo cabe; más es un error de unidades

_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{1,63}$")


def builtin_dir() -> str:
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "signage", "vehiculos")


def user_dir(cfg_dir: str) -> str:
    d = os.path.join(cfg_dir, "signage", "vehiculos")
    os.makedirs(d, exist_ok=True)
    return d


def precision_label(level: str) -> str:
    return PRECISION.get(level, PRECISION["illustrative"])[0]


def production_ready(level: str) -> bool:
    return PRECISION.get(level, PRECISION["illustrative"])[1]


def category_label(cat: str, sub: str = "") -> str:
    name, subs = CATEGORIES.get(cat, (cat, {}))
    return f"{name} · {subs[sub]}" if sub in subs else name


def _dim(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return round(v, 1) if 0 < v <= MAX_DIM_MM and v == v else None


def _str(v, n: int = 120) -> str:
    return str(v or "").strip()[:n]


def normalize(raw: dict) -> dict:
    """Sanea una ficha. Lanza ValueError si le falta lo que la identifica (id, nombre, categoría)."""
    if not isinstance(raw, dict) or raw.get("format") not in (None, FORMAT):
        raise ValueError("No es una ficha de vehículo de PhootFlow.")
    if int(raw.get("schema") or SCHEMA) > SCHEMA:
        raise ValueError("Ficha de una versión más nueva de PhootFlow.")
    v = copy.deepcopy(raw)
    vid = _str(v.get("id"), 64).lower()
    if not _ID.match(vid):
        raise ValueError(f"Identificador de vehículo no válido: {v.get('id')!r}")
    name = _str(v.get("name"))
    if not name:
        raise ValueError(f"{vid}: falta el nombre")
    cat = v.get("category")
    if cat not in CATEGORIES:
        raise ValueError(f"{vid}: categoría desconocida {cat!r}")
    sub = v.get("subcategory") if v.get("subcategory") in CATEGORIES[cat][1] else ""
    origin = v.get("origin") if v.get("origin") in ORIGINS else "imported"
    dims = v.get("dims_mm") if isinstance(v.get("dims_mm"), dict) else {}
    prec = v.get("precision") if isinstance(v.get("precision"), dict) else {}
    level = prec.get("vehicle") if prec.get("vehicle") in PRECISION else "illustrative"
    faces_p = prec.get("faces") if isinstance(prec.get("faces"), dict) else {}
    out = {
        "format": FORMAT, "schema": SCHEMA, "id": vid, "name": name,
        "model_version": max(1, int(v.get("model_version") or 1)),
        "sha256": _str(v.get("sha256"), 64).lower(),
        "maker": _str(v.get("maker")) or None,
        "category": cat, "subcategory": sub,
        "generation": _str(v.get("generation")) or None,
        "body": _str(v.get("body"), 60),
        "origin": origin,
        "dims_mm": {k: _dim(dims.get(k)) for k in DIMS},
        "dims_source": _str(v.get("dims_source"), 200),
        "precision": {"vehicle": level,
                      "faces": {f: faces_p[f] for f in FACES if faces_p.get(f) in PRECISION}},
        "params": v.get("params") if isinstance(v.get("params"), dict) else {},
        "geometry": _str(v.get("geometry"), 200) or None,
        "faces": {f: x for f, x in (v.get("faces") or {}).items() if f in FACES and isinstance(x, dict)}
        if isinstance(v.get("faces"), dict) else {},
        "panels": {k: x for k, x in (v.get("panels") or {}).items() if isinstance(k, str) and isinstance(x, dict)}
        if isinstance(v.get("panels"), dict) else {},
        "zones": [z for z in v.get("zones") or [] if isinstance(z, dict) and z.get("id")],
        "gaps": [x for x in v.get("gaps") or [] if isinstance(x, dict) and x.get("face")],
        "cameras": {k: x for k, x in (v.get("cameras") or {}).items() if isinstance(x, dict)}
        if isinstance(v.get("cameras"), dict) else {},
        "license": {k: _str((v.get("license") or {}).get(k), 200) for k in ("name", "author", "source")}
        if isinstance(v.get("license"), dict) else {"name": "", "author": "", "source": ""},
        "notes": _str(v.get("notes"), 2000),
    }
    # «medida» se demuestra con las medidas, no se escribe: sin ellas, orientativa (`signage.survey`)
    from signage import survey as SV
    out["precision"]["faces"] = {f: "illustrative" if p == "measured" else p for f, p in out["precision"]["faces"].items()}
    if out["precision"]["vehicle"] == "measured":
        out["precision"]["vehicle"] = "illustrative"
    if origin == "measured":
        out["survey"] = SV.normalize(v.get("survey")) or SV._new("", {})
        SV._refresh(out)
    # un genérico no se presenta como un modelo comercial: ni fabricante ni precisión de fabricante
    if out["origin"] == "parametric":
        out["maker"] = None
        if out["precision"]["vehicle"] == "oem":
            out["precision"]["vehicle"] = "illustrative"
        out["precision"]["faces"] = {f: p for f, p in out["precision"]["faces"].items() if p != "oem"}
    return out


def apply_parametric(v: dict) -> dict:
    """Construye la geometría de un paramétrico a partir de sus parámetros (ValueError si no se puede)."""
    built = P.build(v["params"])
    v["dims_mm"] = {k: _dim(built["dims_mm"].get(k)) for k in DIMS}
    v["dims_source"] = "Parámetros del modelo genérico (orientativos, no son las de ningún vehículo comercial)"
    for k in ("faces", "panels", "zones", "gaps"):
        v[k] = built[k]
    v["cameras"] = v["cameras"] or built["cameras"]
    v["precision"] = {"vehicle": "illustrative", "faces": {}}   # un genérico nunca es de producción
    return v


def _inside_rect(poly, r, tol=1.0) -> bool:
    return all(r[0] - tol <= x <= r[2] + tol and r[1] - tol <= y <= r[3] + tol for x, y in poly)


def problems(v: dict) -> list[str]:
    """Avisos de una ficha ya saneada (no impiden cargarla)."""
    out = []
    if v["origin"] == "oem" and not v["maker"]:
        out.append("Un modelo de fabricante necesita el fabricante.")
    if v["origin"] == "oem" and not v["license"]["source"]:
        out.append("Un modelo de fabricante necesita la fuente de sus datos y el permiso para usarlos.")
    if v["origin"] not in ("parametric", "measured") and not v["geometry"]:
        out.append("Falta la geometría (modelo .glb u .obj).")
    known = [k for k, x in v["dims_mm"].items() if x]
    if known and not v["dims_source"] and v["origin"] != "parametric":
        out.append("Las dimensiones no dicen de dónde salen.")
    if production_ready(v["precision"]["vehicle"]) and not known:
        out.append("Precisión de producción sin ninguna dimensión conocida.")
    if v["origin"] == "parametric" and not v["faces"]:
        out.append("Modelo paramétrico sin geometría construida.")
    for f, face in v["faces"].items():
        r = face.get("rect_mm")
        if not (isinstance(r, list) and len(r) == 4 and r[2] > r[0] and r[3] > r[1]):
            out.append(f"{FACES[f]}: falta su rectángulo en mm.")
    for pid, pn in v["panels"].items():
        face = v["faces"].get(pn.get("face"))
        if face is None:
            out.append(f"Panel {pid}: su cara {pn.get('face')!r} no existe.")
        elif len(pn.get("poly_mm") or []) < 3:
            out.append(f"Panel {pid}: sin contorno.")
        elif face.get("rect_mm") and not _inside_rect(pn["poly_mm"], face["rect_mm"]):
            out.append(f"Panel {pid}: se sale de su cara.")
    for z in v["zones"]:
        if z.get("face") not in v["faces"]:
            out.append(f"Zona {z['id']}: su cara {z.get('face')!r} no existe.")
        if z.get("panel") and z["panel"] not in v["panels"]:
            out.append(f"Zona {z['id']}: su panel {z['panel']!r} no existe.")
    return out


def face_precision(v: dict, face: str) -> str:
    """Precisión de una cara: la suya si la tiene, si no la del vehículo."""
    return v["precision"]["faces"].get(face, v["precision"]["vehicle"])


def ready_panels(v: dict, face: str) -> set[str]:
    """Los paneles rotulables de una cara de los que se puede fabricar: en una medida por el usuario, solo los comprobados."""
    if v.get("survey"):
        from signage import survey as SV
        return SV.ready(v, face)
    if not production_ready(face_precision(v, face)):
        return set()
    return {k for k, p in v["panels"].items() if p.get("face") == face and p.get("printable", True)}


def fingerprint(v: dict, folder: str | None = None) -> str:
    """Huella de la geometría: sha256 del archivo de geometría o, en los paramétricos, de sus parámetros."""
    if v.get("geometry") and folder and os.path.isfile(os.path.join(folder, v["geometry"])):
        h = hashlib.sha256()
        with open(os.path.join(folder, v["geometry"]), "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    if v.get("origin") == "measured":                      # la forma, venga de donde venga
        rnd = lambda q: [[round(float(x), 2), round(float(y), 2)] for x, y in q or []]  # noqa: E731
        what = [{k: rnd(f.get("outline_mm")) for k, f in v["faces"].items()}, {k: [p.get("face"), p.get("printable", True), rnd(p.get("poly_mm"))] for k, p in v["panels"].items()},
                [[z["id"], z.get("face"), z.get("kind"), rnd(z.get("poly_mm"))] for z in v["zones"]], [[g["face"], rnd(g.get("line_mm"))] for g in v["gaps"]]]
        return hashlib.sha256(json.dumps(what, sort_keys=True).encode()).hexdigest()
    gen = P.generator_version((v.get("params") or {}).get("template", "")) if v.get("origin") == "parametric" else None
    return hashlib.sha256(json.dumps({"params": v.get("params", {}), "dims": v.get("dims_mm", {}), "generator": gen},
                                     sort_keys=True).encode()).hexdigest()


class Catalog:
    """Fichas del catálogo incluido y del usuario (las del usuario mandan por id)."""

    def __init__(self, cfg_dir: str | None = None, builtin: str | None = None):
        self.dirs = [("builtin", builtin or builtin_dir())]
        if cfg_dir:
            self.dirs.append(("user", user_dir(cfg_dir)))
        self.reload()

    def reload(self) -> None:
        self.vehicles: dict[str, dict] = {}
        self.where: dict[str, tuple[str, str]] = {}   # id → (origen, carpeta)
        self.errors: list[tuple[str, str]] = []       # (carpeta, motivo)
        for src, base in self.dirs:
            if not os.path.isdir(base):
                continue
            for n in sorted(os.listdir(base)):
                folder = os.path.join(base, n)
                path = os.path.join(folder, FICHA)
                if not os.path.isfile(path):
                    continue
                try:
                    with open(path, encoding="utf-8") as f:
                        v = normalize(json.load(f))
                    if v["origin"] == "parametric":
                        apply_parametric(v)
                except (OSError, ValueError) as e:
                    self.errors.append((folder, str(e)))
                    continue
                if not v["sha256"] or v["origin"] == "parametric":   # en los paramétricos, siempre calculada
                    v["sha256"] = fingerprint(v, folder)
                self.vehicles[v["id"]] = v
                self.where[v["id"]] = (src, folder)

    def get(self, vid: str) -> dict | None:
        return self.vehicles.get(vid)

    def all(self) -> list[dict]:
        order = list(CATEGORIES)
        def key(v):
            subs = list(CATEGORIES[v["category"]][1])
            return (order.index(v["category"]), subs.index(v["subcategory"]) if v["subcategory"] in subs else 99,
                    v["name"].lower())
        return sorted(self.vehicles.values(), key=key)

    def by_category(self) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = {}
        for v in self.all():
            out.setdefault(v["category"], []).append(v)
        return out

    def folder(self, vid: str) -> str | None:
        return self.where.get(vid, (None, None))[1]

    def is_user(self, vid: str) -> bool:
        return self.where.get(vid, ("", ""))[0] == "user"


def check_catalog(cat: "Catalog") -> list[tuple[str, str]]:
    """Todo lo que falla o avisa en el catálogo: [(vehículo o carpeta, motivo)]."""
    out = [(os.path.basename(d), e) for d, e in cat.errors]
    for v in cat.all():
        out += [(v["id"], p) for p in problems(v)]
    return out


def printable_area(v: dict, face: str | None = None) -> float:
    """m² rotulables (paneles marcados como rotulables, sin descontar zonas) de una cara o de todo el vehículo."""
    return round(sum(p.get("area_m2", 0) for p in v["panels"].values()
                     if p.get("printable", True) and (face is None or p.get("face") == face)), 3)


def ref_of(v: dict) -> dict:
    """Lo que un proyecto guarda de su vehículo (la ficha sigue en el catálogo)."""
    return {"id": v["id"], "name": v["name"], "model_version": v["model_version"], "sha256": v["sha256"],
            "precision": v["precision"]["vehicle"]}


def check_ref(ref: dict | None, cat: Catalog) -> str:
    """Aviso si el vehículo de un proyecto ya no está o cambió en el catálogo ("" si todo coincide)."""
    if not ref:
        return ""
    v = cat.get(ref.get("id", ""))
    if v is None:
        return f"El vehículo «{ref.get('name') or ref.get('id')}» ya no está en el catálogo."
    if v["model_version"] != ref.get("model_version") or (ref.get("sha256") and v["sha256"] != ref["sha256"]):
        return (f"El vehículo «{v['name']}» ha cambiado en el catálogo (versión {ref.get('model_version')} → "
                f"{v['model_version']}). El proyecto sigue con la suya hasta que decidas actualizarlo.")
    return ""
