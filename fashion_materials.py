"""FASHION · Material Engine (sin Qt).

Cada material tiene dos partes que no se mezclan:

- `visual`: cómo se dibuja en el visor (rugosidad, brillo de tela «sheen», relieve del punto, tipo de punto y su
  tamaño en mm, jaspeado y opacidad). Es una **simulación**; se puede retocar por prenda o por pieza.
- `tech`: lo que se le pide al proveedor (composición, gramaje, tejido, cuidados, técnicas de estampación que
  suelen admitirse). Son valores **orientativos** de tejidos habituales, no la ficha de ningún fabricante: la
  ficha técnica lo dice así hasta que se ponga la del proveedor real.
"""
from __future__ import annotations

import copy

KNITS = {"jersey": "Punto liso (jersey)", "pique": "Piqué", "fleece": "Felpa perchada", "rib": "Rib (canalé)",
         "interlock": "Interlock", "mesh": "Malla deportiva", "technical": "Técnico (ripstop)", "flat": "Liso"}

VISUAL_KEYS = [("roughness", "Rugosidad", 0.0, 1.0), ("sheen", "Brillo de tela", 0.0, 1.0),
               ("relief", "Relieve", 0.0, 1.0), ("knit_mm", "Tamaño del punto (mm)", 0.4, 6.0),
               ("heather", "Jaspeado", 0.0, 1.0), ("opacity", "Opacidad", 0.5, 1.0)]

_DEF_VIS = {"roughness": 0.85, "sheen": 0.35, "relief": 0.5, "knit": "jersey", "knit_mm": 1.1, "heather": 0.0,
            "opacity": 1.0}

MATERIALS = {
    "cotton": {"name": "Algodón", "visual": {"knit": "jersey", "knit_mm": 1.1, "roughness": 0.88, "sheen": 0.35},
               "tech": {"composicion": "100 % algodón peinado", "gramaje": "160–180 g/m²", "tejido": "Punto liso (jersey)",
                        "cuidados": "Lavar a 30 °C, del revés; no usar secadora", "tecnicas": "DTF, DTG, serigrafía, vinilo, bordado"}},
    "cotton_heavy": {"name": "Algodón grueso", "visual": {"knit": "jersey", "knit_mm": 1.4, "roughness": 0.9,
                                                          "sheen": 0.3, "relief": 0.6},
                     "tech": {"composicion": "100 % algodón peinado", "gramaje": "220–260 g/m²",
                              "tejido": "Punto liso de galga gruesa", "cuidados": "Lavar a 30 °C, del revés",
                              "tecnicas": "DTF, DTG, serigrafía, bordado"}},
    "organic_cotton": {"name": "Algodón orgánico", "visual": {"knit": "jersey", "knit_mm": 1.2, "roughness": 0.9,
                                                              "sheen": 0.3, "relief": 0.55, "slub": 0.5},
                       "tech": {"composicion": "100 % algodón orgánico (certificación GOTS u OCS, a confirmar)",
                                "gramaje": "160–200 g/m²", "tejido": "Punto liso (jersey)",
                                "cuidados": "Lavar a 30 °C, del revés", "tecnicas": "DTF, DTG, serigrafía, bordado"}},
    "polyester": {"name": "Poliéster", "visual": {"knit": "interlock", "knit_mm": 0.8, "roughness": 0.55,
                                                 "sheen": 0.55, "relief": 0.35},
                  "tech": {"composicion": "100 % poliéster", "gramaje": "130–160 g/m²", "tejido": "Interlock",
                           "cuidados": "Lavar a 40 °C; no planchar sobre el estampado",
                           "tecnicas": "Sublimación (colores claros), DTF a baja temperatura, vinilo"}},
    "blend_cvc": {"name": "Mezcla CVC 60/40", "visual": {"knit": "jersey", "knit_mm": 1.0, "roughness": 0.8,
                                                         "sheen": 0.42, "heather": 0.25},
                  "tech": {"composicion": "60 % algodón, 40 % poliéster", "gramaje": "150–180 g/m²",
                           "tejido": "Punto liso (jersey)", "cuidados": "Lavar a 30 °C",
                           "tecnicas": "DTF, serigrafía, vinilo; DTG con menos intensidad de color"}},
    "pique": {"name": "Piqué", "visual": {"knit": "pique", "knit_mm": 1.8, "roughness": 0.9, "sheen": 0.28,
                                         "relief": 0.75},
              "tech": {"composicion": "100 % algodón", "gramaje": "200–220 g/m²", "tejido": "Piqué",
                       "cuidados": "Lavar a 40 °C", "tecnicas": "Bordado, DTF, serigrafía (el relieve puede marcar)"}},
    "fleece": {"name": "Felpa", "visual": {"knit": "fleece", "knit_mm": 1.2, "roughness": 0.95, "sheen": 0.45,
                                          "relief": 0.45},
               "tech": {"composicion": "80 % algodón, 20 % poliéster", "gramaje": "280–320 g/m²",
                        "tejido": "Felpa perchada por dentro", "cuidados": "Lavar a 30 °C, del revés",
                        "tecnicas": "DTF, serigrafía, bordado; DTG con pretratamiento"}},
    "sport_knit": {"name": "Tejido deportivo", "visual": {"knit": "interlock", "knit_mm": 0.7, "roughness": 0.5,
                                                          "sheen": 0.6, "relief": 0.3},
                   "tech": {"composicion": "100 % poliéster reciclado, acabado transpirable", "gramaje": "130–150 g/m²",
                            "tejido": "Punto técnico", "cuidados": "Lavar a 30 °C; sin suavizante",
                            "tecnicas": "Sublimación, DTF a baja temperatura, vinilo"}},
    "sport_mesh": {"name": "Malla deportiva", "visual": {"knit": "mesh", "knit_mm": 1.6, "roughness": 0.55,
                                                         "sheen": 0.55, "relief": 0.8, "opacity": 0.97},
                   "tech": {"composicion": "100 % poliéster", "gramaje": "120–140 g/m²", "tejido": "Malla (bird-eye)",
                            "cuidados": "Lavar a 30 °C", "tecnicas": "Sublimación; DTF con prueba previa"}},
    "technical": {"name": "Material técnico", "visual": {"knit": "technical", "knit_mm": 4.0, "roughness": 0.45,
                                                         "sheen": 0.3, "relief": 0.5},
                  "tech": {"composicion": "Poliamida/elastano", "gramaje": "110–140 g/m²", "tejido": "Ripstop elástico",
                           "cuidados": "Lavar a 30 °C", "tecnicas": "Vinilo, DTF de baja temperatura; probar antes"}},
    "rib": {"name": "Rib", "visual": {"knit": "rib", "knit_mm": 2.2, "roughness": 0.9, "sheen": 0.3, "relief": 0.8},
            "tech": {"composicion": "95 % algodón, 5 % elastano", "gramaje": "—", "tejido": "Rib 1x1 / 2x1",
                     "cuidados": "Como la prenda", "tecnicas": "No recomendable para estampar"}},
    "sport_rib": {"name": "Rib técnico", "visual": {"knit": "rib", "knit_mm": 1.4, "roughness": 0.6, "sheen": 0.5,
                                                    "relief": 0.6},
                  "tech": {"composicion": "Poliéster/elastano", "gramaje": "—", "tejido": "Rib", "cuidados": "Como la prenda",
                           "tecnicas": "No recomendable para estampar"}},
    "label": {"name": "Etiqueta tejida", "visual": {"knit": "flat", "roughness": 0.7, "sheen": 0.2, "relief": 0.1},
              "tech": {"composicion": "Poliéster (etiqueta tejida o satén)", "gramaje": "—", "tejido": "—",
                       "cuidados": "—", "tecnicas": "Etiqueta tejida, impresa o transfer"}},
}
TECH_NAMES = [("composicion", "Composición"), ("gramaje", "Gramaje"), ("tejido", "Tejido"), ("cuidados", "Cuidados"),
              ("tecnicas", "Técnicas habituales")]


def material(mid: str) -> dict:
    return MATERIALS.get(mid) or MATERIALS["cotton"]


def visual(mid: str, overrides: dict | None = None) -> dict:
    v = dict(_DEF_VIS)
    v.setdefault("slub", 0.0)
    v.update(material(mid)["visual"])
    if overrides:
        v.update({k: overrides[k] for k in overrides if k in v})
    return v


def resolve(g: dict, defn: dict, pid: str, default_material: str | None = None) -> dict:
    """Aspecto efectivo de una pieza de una prenda del proyecto: material, color y parámetros visuales.

    Orden: lo de la prenda → material propio de la pieza en el catálogo (p. ej. rib en puños) → lo de la pieza en
    el proyecto."""
    base = g.get("material", {})
    pov = g.get("pieces", {}).get(pid, {})
    mid = pov.get("material") or default_material or base.get("id") or defn.get("default_material", "cotton")
    if pid == "label_in" and not pov.get("material"):
        mid = "label"
    color = pov.get("color") or (base.get("color") if pid != "label_in" else None) or (
        "#F2F2EE" if pid == "label_in" else "#F4F4F1")
    vis_over = {}
    if not pov.get("material") and not default_material and pid != "label_in":
        vis_over.update(base.get("visual", {}))
    vis_over.update(pov.get("visual", {}))
    v = visual(mid, vis_over)
    return {"material": mid, "color": color, "visual": v}


def tech_sheet(mid: str) -> list[tuple[str, str]]:
    t = material(mid)["tech"]
    return [(label, t.get(k, "—")) for k, label in TECH_NAMES]


def copy_visual(mid: str) -> dict:
    return copy.deepcopy(material(mid)["visual"])
