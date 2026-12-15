"""FASHION · Garment Engine: catálogo de prendas (sin Qt).

Una prenda es una definición de datos:

    {"id", "name", "category", "version", "description",
     "sizes": [...], "base": "M", "measures": {...talla base, mm}, "grade": {medida: mm por talla},
     "parts": [{"id", "name", "draft", ...}], "materials": [...], "default_material", "colors": [...],
     "tech": {...}, "view": {"arm_angle", "aspect"}}

Las piezas no se guardan dibujadas: `pieces(defn, talla)` las genera con las fórmulas de `fashion_pattern`, y
la malla 3D sale de ellas (`fashion_mesh`). Una prenda nueva es una definición nueva: un JSON en
`%APPDATA%\\PhootFlow\\fashion\\prendas` con la misma forma se suma al catálogo (si el id coincide, sustituye
a la incluida), sin tocar el motor.

Medidas (mm, prenda plana × 2 = contorno): chest (pecho), hem (bajo), length (largo del cuerpo desde el HPS, sin
bandas), shoulder (hombro a hombro), armhole (del HPS a la axila), slope (caída de hombro), neck_w (ancho del
escote), neck_front y neck_back (bajada del escote), sleeve (largo de manga desde el punto del hombro, sin puño),
bicep y sleeve_hem (contornos de la manga) y las de bandas, cuello y capucha.
"""
from __future__ import annotations

import copy
import json
import os

import fashion_pattern as P

SIZES = ["XS", "S", "M", "L", "XL", "XXL"]

CATEGORIES = {"camisetas": "Camisetas", "sudaderas": "Sudaderas", "polos": "Polos", "deporte": "Deporte"}
# preparadas para más adelante (sin prendas todavía; no se muestran vacías)
FUTURE = {"chaquetas": "Chaquetas", "pantalones": "Pantalones", "gorras": "Gorras", "bolsas": "Bolsas",
          "uniformes": "Uniformes", "tecnica": "Ropa técnica", "complementos": "Complementos"}

BLANK_COLORS = [("Blanco", "#F4F4F1"), ("Natural", "#EAE3D2"), ("Gris jaspeado", "#A9AAAD"), ("Antracita", "#3B3D42"),
                ("Negro", "#141416"), ("Marino", "#1D2840"), ("Azul royal", "#2347A8"), ("Celeste", "#9CC3E4"),
                ("Rojo", "#B71F2A"), ("Burdeos", "#5E1A26"), ("Rosa", "#EBB4C4"), ("Naranja", "#E06A2C"),
                ("Amarillo", "#F0C93A"), ("Verde botella", "#1F4733"), ("Caqui", "#7A7556"), ("Arena", "#CDB998")]
HEATHER = {"#A9AAAD"}   # colores jaspeados (mezcla): el material los muestra con moteado

_BASE_GRADE = {"chest": 50, "hem": 50, "length": 20, "shoulder": 15, "armhole": 8, "neck_w": 5, "sleeve": 8,
               "bicep": 20, "sleeve_hem": 15}

_TEE = {"chest": 1040, "hem": 1040, "length": 720, "shoulder": 460, "armhole": 240, "slope": 38, "neck_w": 180,
        "neck_front": 95, "neck_back": 22, "sleeve": 205, "bicep": 400, "sleeve_hem": 370, "neckband_h": 20,
        "neck_rib": 0.86}

_BUILTIN = [
    {"id": "tee-classic", "name": "Camiseta clásica", "category": "camisetas", "version": 1,
     "description": "Cuello redondo con rib, manga montada corta, corte recto.",
     "measures": dict(_TEE), "grade": dict(_BASE_GRADE),
     "parts": [{"id": "front", "name": "Delantero", "draft": "bodice", "side": "front"},
               {"id": "back", "name": "Espalda", "draft": "bodice", "side": "back"},
               {"id": "sleeve_l", "name": "Manga izquierda", "draft": "sleeve", "side": "left"},
               {"id": "sleeve_r", "name": "Manga derecha", "draft": "sleeve", "side": "right"},
               {"id": "neckband", "name": "Cuello (rib)", "draft": "neckband", "material": "rib"},
               {"id": "label_in", "name": "Etiqueta interior", "draft": "label"}],
     "materials": ["cotton", "organic_cotton", "blend_cvc", "polyester"], "default_material": "cotton",
     "tech": {"construccion": "Cuerpo tubular o con costados, manga montada, cuello rib 1x1 con tapacosturas",
              "costuras": "Remallado 4 hilos; bajos con recubridora de 2 agujas",
              "estampacion": "DTF, DTG, serigrafía, vinilo y bordado"},
     "view": {"arm_angle": 42, "aspect": 0.62}},

    {"id": "tee-oversize", "name": "Camiseta oversize", "category": "camisetas", "version": 1,
     "description": "Hombro caído, cuerpo ancho y manga al codo; cuello rib más alto.",
     "measures": {**_TEE, "chest": 1220, "hem": 1220, "length": 740, "shoulder": 600, "armhole": 275, "slope": 30,
                  "neck_w": 195, "neck_front": 90, "sleeve": 240, "bicep": 490, "sleeve_hem": 450,
                  "neckband_h": 26},
     "grade": dict(_BASE_GRADE),
     "parts": [{"id": "front", "name": "Delantero", "draft": "bodice", "side": "front"},
               {"id": "back", "name": "Espalda", "draft": "bodice", "side": "back"},
               {"id": "sleeve_l", "name": "Manga izquierda", "draft": "sleeve", "side": "left"},
               {"id": "sleeve_r", "name": "Manga derecha", "draft": "sleeve", "side": "right"},
               {"id": "neckband", "name": "Cuello (rib)", "draft": "neckband", "material": "rib"},
               {"id": "label_in", "name": "Etiqueta interior", "draft": "label"}],
     "materials": ["cotton", "organic_cotton", "blend_cvc"], "default_material": "cotton_heavy",
     "tech": {"construccion": "Hombro caído (copa de manga baja), cuello rib 1x1 de 26 mm",
              "costuras": "Remallado 4 hilos; bajos con recubridora",
              "estampacion": "DTF, DTG, serigrafía y bordado; espalda de gran formato"},
     "view": {"arm_angle": 30, "aspect": 0.56}},

    {"id": "tee-longsleeve", "name": "Camiseta manga larga", "category": "camisetas", "version": 1,
     "description": "Cuello redondo, manga larga ajustada con puño de rib.",
     "measures": {**_TEE, "sleeve": 560, "sleeve_hem": 230, "cuff_h": 60, "cuff": 190},
     "grade": {**_BASE_GRADE, "sleeve": 12, "sleeve_hem": 8, "cuff": 5},
     "parts": [{"id": "front", "name": "Delantero", "draft": "bodice", "side": "front"},
               {"id": "back", "name": "Espalda", "draft": "bodice", "side": "back"},
               {"id": "sleeve_l", "name": "Manga izquierda", "draft": "sleeve", "side": "left"},
               {"id": "sleeve_r", "name": "Manga derecha", "draft": "sleeve", "side": "right"},
               {"id": "cuff_l", "name": "Puño izquierdo", "draft": "cuff", "side": "left", "material": "rib"},
               {"id": "cuff_r", "name": "Puño derecho", "draft": "cuff", "side": "right", "material": "rib"},
               {"id": "neckband", "name": "Cuello (rib)", "draft": "neckband", "material": "rib"},
               {"id": "label_in", "name": "Etiqueta interior", "draft": "label"}],
     "materials": ["cotton", "organic_cotton", "blend_cvc", "polyester"], "default_material": "cotton",
     "tech": {"construccion": "Manga montada larga con puño rib 1x1 de 60 mm",
              "costuras": "Remallado 4 hilos", "estampacion": "DTF, DTG, serigrafía; manga larga vertical"},
     "view": {"arm_angle": 66, "aspect": 0.62}},

    {"id": "sweat-crew", "name": "Sudadera", "category": "sudaderas", "version": 1,
     "description": "Cuello redondo, puños y cintura de rib, felpa perchada.",
     "measures": {**_TEE, "chest": 1120, "hem": 1120, "length": 630, "shoulder": 500, "armhole": 255,
                  "neck_w": 190, "neck_front": 90, "sleeve": 560, "bicep": 440, "sleeve_hem": 260,
                  "neckband_h": 25, "cuff_h": 70, "cuff": 200, "hemband_h": 65, "hemband": 940},
     "grade": {**_BASE_GRADE, "sleeve": 12, "hemband": 50, "cuff": 5},
     "parts": [{"id": "front", "name": "Delantero", "draft": "bodice", "side": "front"},
               {"id": "back", "name": "Espalda", "draft": "bodice", "side": "back"},
               {"id": "sleeve_l", "name": "Manga izquierda", "draft": "sleeve", "side": "left"},
               {"id": "sleeve_r", "name": "Manga derecha", "draft": "sleeve", "side": "right"},
               {"id": "cuff_l", "name": "Puño izquierdo", "draft": "cuff", "side": "left", "material": "rib"},
               {"id": "cuff_r", "name": "Puño derecho", "draft": "cuff", "side": "right", "material": "rib"},
               {"id": "hemband", "name": "Cintura (rib)", "draft": "hemband", "material": "rib"},
               {"id": "neckband", "name": "Cuello (rib)", "draft": "neckband", "material": "rib"},
               {"id": "label_in", "name": "Etiqueta interior", "draft": "label"}],
     "materials": ["fleece", "blend_cvc", "organic_cotton"], "default_material": "fleece",
     "tech": {"construccion": "Felpa perchada; cuello, puños y cintura en rib 2x1",
              "costuras": "Remallado 4 hilos; costuras de hombro reforzadas",
              "estampacion": "DTF, serigrafía y bordado (DTG con pretratamiento)"},
     "view": {"arm_angle": 68, "aspect": 0.62}},

    {"id": "hoodie", "name": "Sudadera con capucha", "category": "sudaderas", "version": 1,
     "description": "Capucha de dos piezas, bolsillo canguro, puños y cintura de rib.",
     "measures": {**_TEE, "chest": 1140, "hem": 1140, "length": 640, "shoulder": 510, "armhole": 260,
                  "neck_w": 200, "neck_front": 85, "sleeve": 570, "bicep": 450, "sleeve_hem": 260,
                  "cuff_h": 70, "cuff": 200, "hemband_h": 65, "hemband": 960, "hood_h": 360, "hood_d": 250},
     "grade": {**_BASE_GRADE, "sleeve": 12, "hemband": 50, "cuff": 5, "hood_h": 5, "hood_d": 4},
     "parts": [{"id": "front", "name": "Delantero", "draft": "bodice", "side": "front"},
               {"id": "back", "name": "Espalda", "draft": "bodice", "side": "back"},
               {"id": "sleeve_l", "name": "Manga izquierda", "draft": "sleeve", "side": "left"},
               {"id": "sleeve_r", "name": "Manga derecha", "draft": "sleeve", "side": "right"},
               {"id": "cuff_l", "name": "Puño izquierdo", "draft": "cuff", "side": "left", "material": "rib"},
               {"id": "cuff_r", "name": "Puño derecho", "draft": "cuff", "side": "right", "material": "rib"},
               {"id": "hemband", "name": "Cintura (rib)", "draft": "hemband", "material": "rib"},
               {"id": "hood_l", "name": "Capucha izquierda", "draft": "hood", "side": "left"},
               {"id": "hood_r", "name": "Capucha derecha", "draft": "hood", "side": "right"},
               {"id": "pocket", "name": "Bolsillo canguro", "draft": "kangaroo"},
               {"id": "label_in", "name": "Etiqueta interior", "draft": "label"}],
     "materials": ["fleece", "blend_cvc", "organic_cotton"], "default_material": "fleece",
     "tech": {"construccion": "Capucha forrada de dos piezas, bolsillo canguro con vistas, rib 2x1",
              "costuras": "Remallado 4 hilos; pespunte en bolsillo",
              "estampacion": "DTF, serigrafía y bordado; el bolsillo limita el centro del pecho"},
     "view": {"arm_angle": 68, "aspect": 0.62}},

    {"id": "polo", "name": "Polo", "category": "polos", "version": 1,
     "description": "Piqué, cuello de punto y tapeta de dos botones, bocamanga de rib.",
     "measures": {**_TEE, "chest": 1060, "hem": 1060, "length": 730, "shoulder": 470, "armhole": 245,
                  "neck_w": 175, "neck_front": 70, "neck_back": 20, "sleeve": 200, "bicep": 400,
                  "sleeve_hem": 330, "cuff_h": 25, "cuff": 320, "collar_h": 75, "placket_l": 150,
                  "placket_w": 30},
     "grade": dict(_BASE_GRADE),
     "parts": [{"id": "front", "name": "Delantero", "draft": "bodice", "side": "front"},
               {"id": "back", "name": "Espalda", "draft": "bodice", "side": "back"},
               {"id": "sleeve_l", "name": "Manga izquierda", "draft": "sleeve", "side": "left"},
               {"id": "sleeve_r", "name": "Manga derecha", "draft": "sleeve", "side": "right"},
               {"id": "cuff_l", "name": "Bocamanga izquierda", "draft": "cuff", "side": "left", "material": "rib"},
               {"id": "cuff_r", "name": "Bocamanga derecha", "draft": "cuff", "side": "right", "material": "rib"},
               {"id": "collar", "name": "Cuello polo", "draft": "collar", "material": "rib"},
               {"id": "placket", "name": "Tapeta", "draft": "placket"},
               {"id": "label_in", "name": "Etiqueta interior", "draft": "label"}],
     "materials": ["pique", "cotton", "polyester"], "default_material": "pique",
     "tech": {"construccion": "Piqué; cuello y bocamanga de punto plano, tapeta de 2 botones",
              "costuras": "Remallado; aberturas laterales opcionales",
              "estampacion": "Bordado en pecho; DTF y serigrafía en espalda y manga"},
     "view": {"arm_angle": 40, "aspect": 0.62}},

    {"id": "tee-sport", "name": "Camiseta deportiva", "category": "deporte", "version": 1,
     "description": "Cuello de pico, corte entallado y tejido técnico transpirable.",
     "measures": {**_TEE, "chest": 1000, "hem": 920, "length": 720, "shoulder": 450, "armhole": 235,
                  "neck_style": "v", "neck_w": 175, "neck_front": 150, "neck_back": 20, "sleeve": 195,
                  "bicep": 380, "sleeve_hem": 340, "neckband_h": 18},
     "grade": dict(_BASE_GRADE),
     "parts": [{"id": "front", "name": "Delantero", "draft": "bodice", "side": "front"},
               {"id": "back", "name": "Espalda", "draft": "bodice", "side": "back"},
               {"id": "sleeve_l", "name": "Manga izquierda", "draft": "sleeve", "side": "left"},
               {"id": "sleeve_r", "name": "Manga derecha", "draft": "sleeve", "side": "right"},
               {"id": "neckband", "name": "Cuello de pico", "draft": "neckband", "material": "sport_rib"},
               {"id": "label_in", "name": "Etiqueta (transfer)", "draft": "label"}],
     "materials": ["sport_knit", "sport_mesh", "polyester", "technical"], "default_material": "sport_knit",
     "tech": {"construccion": "Punto técnico de poliéster, costuras planas (flatlock), cuello de pico",
              "costuras": "Flatlock 4 agujas", "estampacion": "Sublimación (poliéster claro), DTF y vinilo"},
     "view": {"arm_angle": 40, "aspect": 0.6}},
]


def _norm(d: dict) -> dict:
    d = copy.deepcopy(d)
    d.setdefault("version", 1)
    d.setdefault("sizes", list(SIZES))
    d.setdefault("base", "M")
    d.setdefault("grade", {})
    d.setdefault("colors", [c for _, c in BLANK_COLORS])
    d.setdefault("view", {})
    d["view"].setdefault("arm_angle", 45)
    d["view"].setdefault("aspect", 0.62)
    d.setdefault("tech", {})
    d.setdefault("description", "")
    return d


def user_dir(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "fashion", "prendas")


def catalog(cfg_dir: str | None = None) -> dict:
    """{id: definición} con las incluidas y las del usuario (las del usuario mandan si repiten id)."""
    out = {d["id"]: _norm(d) for d in _BUILTIN}
    if cfg_dir:
        d = user_dir(cfg_dir)
        if os.path.isdir(d):
            for fn in sorted(os.listdir(d)):
                if not fn.lower().endswith(".json"):
                    continue
                try:
                    with open(os.path.join(d, fn), encoding="utf-8") as f:
                        g = json.load(f)
                    validate(g)
                    out[g["id"]] = _norm(g)
                except (OSError, ValueError, KeyError, TypeError):
                    continue   # una definición rota no tumba el catálogo
    return out


REQUIRED = ("chest", "length", "shoulder", "armhole", "slope", "neck_w", "neck_front", "neck_back")
DRAFTS = ("bodice", "sleeve", "neckband", "cuff", "hemband", "collar", "hood", "kangaroo", "placket", "label")


def validate(d: dict) -> None:
    for k in ("id", "name", "category", "measures", "parts"):
        if k not in d:
            raise ValueError(f"falta «{k}»")
    for k in REQUIRED:
        if k not in d["measures"]:
            raise ValueError(f"falta la medida «{k}»")
    ids = set()
    for p in d["parts"]:
        if p.get("draft") not in DRAFTS:
            raise ValueError(f"pieza {p.get('id')}: patrón desconocido «{p.get('draft')}»")
        if p["id"] in ids:
            raise ValueError(f"pieza repetida «{p['id']}»")
        ids.add(p["id"])
    if not {"front", "back"} <= ids:
        raise ValueError("toda prenda necesita delantero y espalda")


def measures(defn: dict, size: str | None = None) -> dict:
    """Medidas de una talla: las de la base más el escalado por cada talla de diferencia."""
    m = dict(defn["measures"])
    sizes = defn.get("sizes", SIZES)
    size = size or defn.get("base", "M")
    if size not in sizes:
        size = defn.get("base", "M")
    steps = sizes.index(size) - sizes.index(defn.get("base", "M"))
    for k, v in defn.get("grade", {}).items():
        if k in m:
            m[k] = m[k] + v * steps
    m.setdefault("hem", m["chest"])
    return m


def size_table(defn: dict) -> list[tuple[str, dict]]:
    return [(s, measures(defn, s)) for s in defn.get("sizes", SIZES)]


MEASURE_NAMES = [("chest", "Contorno de pecho"), ("length", "Largo del cuerpo (HPS)"), ("shoulder", "Hombro a hombro"),
                 ("sleeve", "Largo de manga"), ("bicep", "Contorno de bíceps"), ("sleeve_hem", "Bajo de manga"),
                 ("neck_w", "Ancho de escote"), ("neck_front", "Bajada de escote delantero"),
                 ("hemband_h", "Alto de cintura"), ("cuff_h", "Alto de puño"), ("hood_h", "Alto de capucha")]


def total_length(m: dict) -> float:
    return m["length"] + m.get("hemband_h", 0.0)


def pieces(defn: dict, size: str | None = None) -> list[dict]:
    """Piezas de patrón de la prenda en esa talla (ver fashion_pattern)."""
    m = measures(defn, size)
    out: list[dict] = []
    by = {}
    names = {p["id"]: p for p in defn["parts"]}
    # el cuerpo primero: la manga se calcula con su sisa
    for p in defn["parts"]:
        if p["draft"] == "bodice":
            pc = P.bodice(m, p["side"], p["id"], p["name"])
            by[p["id"]] = pc
    arm = P.length(P.edge(by["front"], "armhole_r")) + P.length(P.edge(by["back"], "armhole_l"))
    neck_len = P.length(P.edge(by["front"], "neck")) + P.length(P.edge(by["back"], "neck"))
    for p in defn["parts"]:
        d, pid, nm = p["draft"], p["id"], p["name"]
        if d == "bodice":
            pc = by[pid]
        elif d == "sleeve":
            pc = P.sleeve(m, p["side"], pid, nm, arm)
        elif d == "neckband":
            pc = P.band(pid, nm, neck_len * m.get("neck_rib", 0.86), m.get("neckband_h", 20), "neck")
        elif d == "cuff":
            pc = P.band(pid, nm, m.get("cuff", m["sleeve_hem"]), m.get("cuff_h", 60), "cuff", side=p["side"],
                        sleeve_hem=m["sleeve_hem"])
        elif d == "hemband":
            pc = P.band(pid, nm, m.get("hemband", m["hem"] * 0.86), m.get("hemband_h", 60), "hem", hem=m["hem"])
        elif d == "collar":
            pc = P.band(pid, nm, neck_len, m.get("collar_h", 75), "collar")
        elif d == "hood":
            mm = dict(m, hood_neck=neck_len / 2.0)
            pc = P.hood(mm, p["side"], pid, nm)
        elif d == "kangaroo":
            hw = m["hem"] / 4.0
            w0, w1, h = min(185.0, hw * 0.66), min(130.0, hw * 0.46), 240.0
            y0 = 25.0
            poly = [(-w0, y0), (w0, y0), (w0, y0 + h * 0.55), (w1, y0 + h), (-w1, y0 + h), (-w0, y0 + h * 0.55)]
            pc = P.patch(pid, nm, poly, "front")
        elif d == "placket":
            w, l = m.get("placket_w", 30) / 2.0, m.get("placket_l", 150)
            yt = m["length"] - m["neck_front"]
            pc = P.patch(pid, nm, [(-w, yt - l), (w, yt - l), (w, yt), (-w, yt)], "front")
        elif d == "label":
            yt = m["length"] - m["neck_back"] - 12.0
            pc = P.patch(pid, nm, [(-25, yt - 35), (25, yt - 35), (25, yt), (-25, yt)], "back", role="label",
                         inside=True)
        else:   # validate() ya lo impide
            continue
        pc["default_material"] = p.get("material")
        out.append(pc)
    for pc in out:
        pc.setdefault("seam_allowance", 10.0 if pc["draft"] in ("bodice", "sleeve") else 6.0)
    _ = names
    return out
