"""Plantillas de producto de ENGRAVING STUDIO (sin Qt): la pieza física sobre la que se graba.

Una plantilla describe la pieza en mm: forma (rectángulo con esquinas redondeadas, círculo o cilindro), medidas,
agujeros y margen de la zona de grabado. Las medidas son **habituales, como punto de partida**: cada pieza real
se mide y se corrige en el proyecto. Nada de esto es la especificación de un fabricante.

Un cilindro (vaso, termo, botella, bolígrafo) se diseña **desarrollado**: el ancho de la mesa es el perímetro
(π·diámetro) y el alto, la altura de la zona de grabado; se graba con rotativo (`rotary`).

`guide_layer` dibuja la pieza en una capa de Vector bloqueada y marcada (`"pf_role": "engrave_guide"`): contorno,
agujeros y zona de grabado. Esa capa no se exporta a la máquina (`strip_guides`).
Plantillas propias en `%APPDATA%\\PhootFlow\\engraving\\plantillas\\*.json` (una con el id de una incluida la
sustituye).
"""
from __future__ import annotations

import copy
import json
import math
import os
import trash
import re
from textos import coma

MM_PX = 96 / 25.4          # unidades de Vector por mm (las del importador de SVG y de TATTOO STUDIO)
SHAPES = {"rect": "Rectángulo", "circle": "Círculo", "cylinder": "Cilindro (desarrollado, con rotativo)"}
MAX_MM = 3000.0
GUIDE_ROLE = "engrave_guide"
GUIDE_COLORS = {"piece": "#8A93A6", "zone": "#2BB0ED", "hole": "#F50D8A"}   # agujeros = ACCENT de theme.py (sin Qt aquí)

GROUPS = ("Placas", "Llaveros", "Trofeos", "Vasos y termos", "Botellas", "Joyas y accesorios", "Cuero",
          "Señalética", "Industrial", "Decoración", "Promocional", "Libre")


def _t(tid, name, group, shape, w, h, r=0.0, holes=(), margin=2.0, note=""):
    return {"id": tid, "name": name, "group": group, "shape": shape, "w_mm": float(w), "h_mm": float(h),
            "radius_mm": float(r), "holes": [list(map(float, x)) for x in holes], "margin_mm": float(margin),
            "note": note}


# (x, y, Ø) de los agujeros en mm desde la esquina superior izquierda de la pieza.
# Cilindros: w_mm = diámetro, h_mm = alto de la zona de grabado.
BUILTIN = [
    _t("placa_id", "Placa identificativa 80×30", "Placas", "rect", 80, 30, 3),
    _t("placa_puerta", "Placa de puerta 150×50", "Placas", "rect", 150, 50, 4, [(8, 25, 4), (142, 25, 4)], 3),
    _t("chapa_mascota", "Chapa de mascota Ø30", "Placas", "circle", 30, 30, 0, [(15, 3.5, 3)], 2),
    _t("llavero_rect", "Llavero 50×30", "Llaveros", "rect", 50, 30, 4, [(6, 15, 4)], 2),
    _t("llavero_redondo", "Llavero redondo Ø40", "Llaveros", "circle", 40, 40, 0, [(20, 5, 4)], 2),
    _t("trofeo_placa", "Placa de trofeo 90×60", "Trofeos", "rect", 90, 60, 2, (), 4),
    _t("vaso_75", "Vaso o termo Ø75 (zona de 80 mm)", "Vasos y termos", "cylinder", 75, 80, 0, (), 3,
       "Mide el diámetro donde se graba: en un vaso cónico cambia de arriba abajo."),
    _t("botella_70", "Botella Ø70 (zona de 100 mm)", "Botellas", "cylinder", 70, 100, 0, (), 3,
       "Mide el diámetro donde se graba; el cuello y la base no entran en la zona."),
    _t("colgante_25", "Colgante Ø25", "Joyas y accesorios", "circle", 25, 25, 0, [(12.5, 2.5, 1.8)], 1.5),
    _t("pulsera_barra", "Barra de pulsera 150×6", "Joyas y accesorios", "rect", 150, 6, 3, (), 0.8),
    _t("cartera", "Cartera 110×90", "Cuero", "rect", 110, 90, 6, (), 6),
    _t("parche_cuero", "Parche de cuero 60×60", "Cuero", "rect", 60, 60, 8, (), 4),
    _t("senal_200", "Señal 200×100", "Señalética", "rect", 200, 100, 6, [(10, 50, 5), (190, 50, 5)], 5),
    _t("placa_caract", "Placa de características 100×60", "Industrial", "rect", 100, 60, 2,
       [(5, 5, 4), (95, 5, 4), (5, 55, 4), (95, 55, 4)], 8),
    _t("etiqueta_comp", "Etiqueta de componente 40×15", "Industrial", "rect", 40, 15, 1, (), 1.5),
    _t("posavasos", "Posavasos Ø100", "Decoración", "circle", 100, 100, 0, (), 5),
    _t("tabla_cortar", "Tabla de cortar 300×200", "Decoración", "rect", 300, 200, 20, (), 15),
    _t("boligrafo", "Bolígrafo Ø10 (zona de 50 mm)", "Promocional", "cylinder", 10, 50, 0, (), 1,
       "Superficie muy curva: con rotativo de mandril o grabando solo una franja estrecha."),
    _t("tarjeta_madera", "Tarjeta de madera 85×55", "Promocional", "rect", 85, 55, 3, (), 4),
    _t("libre", "Pieza libre 100×100", "Libre", "rect", 100, 100, 0, (), 0),
]
DEFAULT = "placa_id"


# ------------------------------------------------------------------ saneado
def _num(v, default, lo=0.0, hi=MAX_MM):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    if v != v:
        return default
    return min(max(v, lo), hi)


def normalize(p: dict | None) -> dict:
    """Plantilla o pieza de un proyecto, saneada (no inventa medidas: lo que falta sale de «libre»)."""
    p = p if isinstance(p, dict) else {}
    base = by_id(p.get("id")) or BUILTIN[-1]
    shape = p.get("shape") if p.get("shape") in SHAPES else base["shape"]
    w = _num(p.get("w_mm"), base["w_mm"], 0.5)
    h = _num(p.get("h_mm"), base["h_mm"], 0.5)
    if shape == "circle":
        h = w
    r = _num(p.get("radius_mm"), 0.0, 0.0, min(w, h) / 2) if shape == "rect" else 0.0
    holes = []
    for x in p.get("holes") or []:
        if isinstance(x, (list, tuple)) and len(x) == 3:
            hx, hy, hd = (_num(x[0], None, -MAX_MM), _num(x[1], None, -MAX_MM), _num(x[2], None, 0.1, 100))
            if None not in (hx, hy, hd):
                holes.append([hx, hy, hd])
    tid = p.get("id") if isinstance(p.get("id"), str) and re.fullmatch(r"[\w-]{1,60}", p["id"]) else base["id"]
    return {"id": tid, "name": str(p.get("name") or base["name"])[:100],
            "group": p.get("group") if p.get("group") in GROUPS else base["group"],
            "shape": shape, "w_mm": w, "h_mm": h, "radius_mm": r, "holes": holes,
            "margin_mm": _num(p.get("margin_mm"), base["margin_mm"], 0.0, min(w, h) / 2),
            "note": str(p.get("note") or "")}


def by_id(tid) -> dict | None:
    for t in BUILTIN:
        if t["id"] == tid:
            return copy.deepcopy(t)
    return None


# ------------------------------------------------------------------ medidas
def rotary(p: dict) -> bool:
    return p["shape"] == "cylinder"


def flat_size_mm(p: dict) -> tuple[float, float]:
    """Tamaño de la mesa de trabajo: la pieza plana, o el cilindro desarrollado (perímetro × alto de la zona)."""
    if p["shape"] == "cylinder":
        return round(math.pi * p["w_mm"], 3), p["h_mm"]
    return p["w_mm"], p["h_mm"]


def zone_rect_mm(p: dict) -> tuple[float, float, float, float]:
    """Zona de grabado (x, y, w, h) en mm dentro de la mesa: la pieza menos el margen."""
    w, h = flat_size_mm(p)
    m = p["margin_mm"]
    if p["shape"] == "cylinder":   # en un cilindro el margen solo es arriba y abajo: el perímetro da la vuelta
        return 0.0, m, w, max(0.0, h - 2 * m)
    return m, m, max(0.0, w - 2 * m), max(0.0, h - 2 * m)


def describe(p: dict) -> str:
    if p["shape"] == "cylinder":
        w, _ = flat_size_mm(p)
        return f"Ø {coma(p['w_mm']):g} mm · zona de {coma(p['h_mm']):g} mm de alto (desarrollo de {coma(w):.1f} mm)"
    if p["shape"] == "circle":
        return f"Ø {coma(p['w_mm']):g} mm"
    return f"{coma(p['w_mm']):g} × {coma(p['h_mm']):g} mm"


# ------------------------------------------------------------------ capa guía en Vector
def guide_layer(p: dict) -> dict:
    """Capa de Vector bloqueada con el contorno de la pieza, sus agujeros y la zona de grabado (unidades de Vector)."""
    import vector_model as VM
    k = MM_PX
    w, h = flat_size_mm(p)
    thin = {"fill": None, "stroke_w": 0.6, "cap": "butt", "join": "miter"}
    kids = []
    if p["shape"] == "circle":
        kids.append(VM.ellipse(w * k / 2, h * k / 2, w * k / 2, h * k / 2,
                               VM.style(stroke=GUIDE_COLORS["piece"], **thin), "Pieza"))
    else:
        kids.append(VM.rect(0, 0, w * k, h * k, p["radius_mm"] * k,
                            VM.style(stroke=GUIDE_COLORS["piece"], **thin), "Pieza"))
    zx, zy, zw, zh = zone_rect_mm(p)
    if p["margin_mm"] > 0 and zw > 0 and zh > 0:
        dash = dict(thin, dash=[4.0, 3.0])
        if p["shape"] == "circle":
            kids.append(VM.ellipse(w * k / 2, h * k / 2, zw * k / 2, zh * k / 2,
                                   VM.style(stroke=GUIDE_COLORS["zone"], **dash), "Zona de grabado"))
        else:
            kids.append(VM.rect(zx * k, zy * k, zw * k, zh * k, max(0.0, p["radius_mm"] - p["margin_mm"]) * k,
                                VM.style(stroke=GUIDE_COLORS["zone"], **dash), "Zona de grabado"))
    for i, (hx, hy, hd) in enumerate(p["holes"]):
        kids.append(VM.ellipse(hx * k, hy * k, hd * k / 2, hd * k / 2,
                               VM.style(stroke=GUIDE_COLORS["hole"], **thin), f"Agujero {i + 1}"))
    lay = VM.group(kids, name="Pieza (guía, no se graba)", layer=True)
    lay["locked"] = True
    lay["pf_role"] = GUIDE_ROLE
    return lay


def is_guide(node: dict) -> bool:
    return node.get("pf_role") == GUIDE_ROLE


def apply_to_vector(vdoc: dict, p: dict) -> dict:
    """Ajusta un documento de Vector a la pieza: mesa 0 del tamaño (plano o desarrollado) y capa guía nueva
    (abajo del todo). El diseño no se toca."""
    k = MM_PX
    w, h = flat_size_mm(p)
    if not vdoc["artboards"]:
        import vector_model as VM
        vdoc["artboards"].append(VM.artboard(0, 0, w * k, h * k))
    ab = vdoc["artboards"][0]
    ab["w"], ab["h"] = round(w * k, 4), round(h * k, 4)
    ab["name"] = f"{p['name']} · {describe(p)}"
    kids = vdoc["root"]["children"]
    old = [i for i, n in enumerate(kids) if is_guide(n)]
    g = guide_layer(p)
    g["transform"] = [1.0, 0.0, 0.0, 1.0, ab["x"], ab["y"]]
    if old:
        kids[old[0]] = g
        for i in reversed(old[1:]):
            del kids[i]
    else:
        kids.insert(0, g)
    return vdoc


def strip_guides(vdoc: dict) -> dict:
    """Copia del documento sin las capas guía (lo que va a la máquina)."""
    d = copy.deepcopy(vdoc)
    d["root"]["children"] = [n for n in d["root"]["children"] if not is_guide(n)]
    return d


# ------------------------------------------------------------------ plantillas propias
def user_dir(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "engraving", "plantillas")


def all_templates(cfg_dir: str | None = None) -> list[dict]:
    """Incluidas + propias (una propia con el id de una incluida la sustituye), en el orden de GROUPS."""
    out = {t["id"]: normalize(t) for t in BUILTIN}
    if cfg_dir and os.path.isdir(user_dir(cfg_dir)):
        for n in sorted(os.listdir(user_dir(cfg_dir))):
            if not n.endswith(".json"):
                continue
            try:
                with open(os.path.join(user_dir(cfg_dir), n), encoding="utf-8") as f:
                    t = json.load(f)
            except (OSError, ValueError):
                continue
            if isinstance(t, dict) and isinstance(t.get("id"), str):
                t = normalize(t)
                t["user"] = True
                out[t["id"]] = t
    return sorted(out.values(), key=lambda t: (GROUPS.index(t["group"]), t["name"].lower()))


def save_user_template(cfg_dir: str, p: dict, name: str) -> dict:
    t = normalize(dict(p, name=name))
    slug = re.sub(r"[^\w-]+", "_", name.strip().lower(), flags=re.UNICODE).strip("_")[:40] or "plantilla"
    t["id"] = "u_" + slug
    os.makedirs(user_dir(cfg_dir), exist_ok=True)
    path = os.path.join(user_dir(cfg_dir), t["id"] + ".json")
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(t, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    return t


def delete_user_template(cfg_dir: str, tid: str) -> bool:
    path = os.path.join(user_dir(cfg_dir), f"{tid}.json")
    if os.path.isfile(path):
        trash.remove(path)
        return True
    return False
