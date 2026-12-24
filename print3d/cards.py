"""Las fichas del usuario: su impresora y sus materiales (sin Qt). **Aquí no se conecta con nada.**

impresora = {"id", "name", "kind": "resin" | "filament", "x_mm", "y_mm", "z_mm", "margin_mm", "layer_mm", "min_wall_mm",
             "overhang_deg" (desde la vertical, filamento), "nozzle_mm", "lift_s" (por capa, sin contar la luz, resina), "px_x", "px_y" (puntos de la pantalla, resina),
             "mirror" (si pide las imágenes en espejo: True | False | None = no se sabe), "watts", "hour_price", "kwh_price", "source"}
material  = {"id", "name", "kind", "density" (g/cm³), "price", "per": "kg" | "l", "min_wall_mm", "exposure_s", "bottom_exposure_s",
             "bottom_layers", "shrink_pct", "source": de dónde salen los datos}
Las dos llevan "said" = {grupo de `GROUPS`: quién dio el dato, de `WHO`}. Lo escrito a mano es de «Tú» hasta que se diga otra cosa.

Lo que no se sabe queda en None y `missing` lo dice: no hay valores de fábrica para los límites, porque cada máquina y cada bote son
distintos. Las densidades orientativas de los plásticos son las de RENDER (`starters`), con su fuente.
"""
from __future__ import annotations

import json
import os
import re
import time
import uuid

FORMAT, VERSION = "phootflow-print3d-card", 1
KINDS = ("resin", "filament")
PRINTER = {"x_mm": (10, 3000), "y_mm": (10, 3000), "z_mm": (10, 3000), "margin_mm": (0, 100), "layer_mm": (0.005, 5), "min_wall_mm": (0.01, 50),
           "overhang_deg": (0, 89), "nozzle_mm": (0.05, 5), "lift_s": (0, 600), "px_x": (100, 40000), "px_y": (100, 40000), "watts": (0, 20000), "hour_price": (0, 10000), "kwh_price": (0, 100)}
MATERIAL = {"density": (0.05, 25), "price": (0, 100000), "min_wall_mm": (0.01, 50), "exposure_s": (0.05, 600), "bottom_exposure_s": (0.05, 600),
            "bottom_layers": (0, 200), "shrink_pct": (0, 20)}
NAMES = {"x_mm": "el ancho de la zona de impresión", "y_mm": "su fondo", "z_mm": "su altura", "layer_mm": "la altura de capa",
         "overhang_deg": "el ángulo que aguanta sin soportes", "px_x": "los puntos a lo ancho de la pantalla", "px_y": "los puntos a lo largo de la pantalla", "lift_s": "los segundos entre capa y capa", "min_wall_mm": "la pared mínima",
         "density": "la densidad", "price": "el precio", "exposure_s": "los segundos de luz por capa",
         "bottom_exposure_s": "los segundos de luz de las primeras capas", "bottom_layers": "cuántas primeras capas"}
NEED = {("printer", "resin"): ("x_mm", "y_mm", "z_mm", "layer_mm", "lift_s"), ("printer", "filament"): ("x_mm", "y_mm", "z_mm", "layer_mm", "overhang_deg"),
        ("material", "resin"): ("density", "price", "min_wall_mm", "exposure_s", "bottom_exposure_s", "bottom_layers"),
        ("material", "filament"): ("density", "price", "min_wall_mm")}
WHO = {"me": "Tú", "maker": "El fabricante", "test": "Tu prueba", "table": "Una tabla publicada"}
GROUPS = {"printer": (("size", "Medidas", ("x_mm", "y_mm", "z_mm", "margin_mm")), ("layer", "Altura de capa", ("layer_mm",)), ("lift", "Espera entre capas", ("lift_s",)),
                      ("dots", "Puntos de la pantalla", ("px_x", "px_y")), ("nozzle", "Boquilla", ("nozzle_mm",)), ("overhang", "Inclinación sin soportes", ("overhang_deg",)),
                      ("wall", "Pared mínima", ("min_wall_mm",)), ("power", "Consumo", ("watts",))),
          "material": (("price", "Precio", ("price",)), ("density", "Densidad", ("density",)), ("light", "Luz", ("exposure_s", "bottom_exposure_s", "bottom_layers")),
                       ("wall", "Pared mínima", ("min_wall_mm",)), ("shrink", "Lo que encoge", ("shrink_pct",)))}
# medidas leídas en la web de cada fabricante el 24-12-2026; las que no se han podido leer allí no están
KNOWN = ({"name": "Creality Ender-3 V3 SE", "kind": "filament", "x_mm": 220, "y_mm": 220, "z_mm": 250, "source": "https://www.creality.com/support/creality-ender-3-v3-se"},
         {"name": "Prusa CORE One+", "kind": "filament", "x_mm": 250, "y_mm": 220, "z_mm": 270, "source": "https://www.prusa3d.com/product/prusa-core-one/"},
         {"name": "Prusa MK4S", "kind": "filament", "x_mm": 250, "y_mm": 210, "z_mm": 220, "source": "https://www.prusa3d.com/product/original-prusa-mk4s-3d-printer-kit/"})
_ID = re.compile(r"[A-Za-z0-9_-]{3,40}")


def _num(v, lo, hi):
    try:
        v = float(str(v).replace(",", ".")) if v is not None and not isinstance(v, bool) else None
    except ValueError:
        return None
    return v if v is not None and lo <= v <= hi else None


def _clean(m, what: str, ranges: dict, name: str) -> dict:
    m = dict(m) if isinstance(m, dict) else {}
    out = dict(m, format=FORMAT, version=VERSION, what=what)
    out["id"] = m["id"] if _ID.fullmatch(str(m.get("id") or "")) else what[0] + uuid.uuid4().hex[:10]
    out["name"] = str(m.get("name") or name)[:80]
    out["kind"] = m.get("kind") if m.get("kind") in KINDS else None
    for k, (lo, hi) in ranges.items():
        out[k] = _num(m.get(k), lo, hi)
    out["notes"], out["source"] = str(m.get("notes") or "")[:1000], str(m.get("source") or "")[:300]
    said = m.get("said") if isinstance(m.get("said"), dict) else {}
    out["said"] = {g: said[g] if said.get(g) in WHO else "me" for g, _n, keys in GROUPS[what] if any(out.get(k) is not None for k in keys)}
    return out


def printer(m: dict | None) -> dict:
    """Saneada: lo que falta o no tiene sentido queda en None, nunca en un valor inventado."""
    out = _clean(m, "printer", PRINTER, "Mi impresora")
    out["mirror"] = out.get("mirror") if isinstance(out.get("mirror"), bool) else None
    return out


def material(m: dict | None) -> dict:
    out = _clean(m, "material", MATERIAL, "Mi material")
    out["per"] = out.get("per") if out.get("per") in ("kg", "l") else None
    return out


def missing(card: dict) -> list[str]:
    if card.get("kind") not in KINDS:
        return ["si es de resina o de filamento"]
    out = [NAMES[k] for k in NEED[card["what"], card["kind"]] if card.get(k) is None]
    if card["what"] == "material" and card.get("price") is not None and not card.get("per"):
        out.append("si el precio es por kilo o por litro")
    return out


def starters() -> list[dict]:
    """Plásticos con la densidad ya puesta, para empezar una ficha. El precio y los límites los pone el usuario."""
    from render3d import materials as RM
    out = []
    for m in json.loads(RM._shipped()).values():
        d = RM.fact(m, "density")
        if d and any(w in m["name"] for w in ("PLA", "PETG", "ABS", "ASA", "TPU", "Nailon", "Policarbonato")):
            out.append({"name": m["name"], "kind": "filament", "density": d["value"] / 1000, "said": {"density": "table"}, "source": str(d.get("source") or "")})
    return out


class Library:
    """Las fichas en `<cfg>/print3d/<impresoras|materiales>`. Una dañada se aparta (`.dañado`); borrar es llevarla a `eliminados`."""

    FOLDER = {"printer": ("impresoras", printer), "material": ("materiales", material)}

    def __init__(self, cfg_dir: str, what: str):
        name, self.clean = self.FOLDER[what]
        self.dir = os.path.join(cfg_dir, "print3d", name)

    def all(self) -> list[dict]:
        out = []
        for n in sorted(os.listdir(self.dir)) if os.path.isdir(self.dir) else ():
            p = os.path.join(self.dir, n)
            if not n.endswith(".json"):
                continue
            try:
                with open(p, encoding="utf-8") as f:
                    out.append(self.clean(dict(json.load(f), id=n[:-5])))
            except (ValueError, TypeError):
                os.replace(p, p[:-5] + ".dañado")
            except OSError:
                pass
        return sorted(out, key=lambda m: m["name"].lower())

    def get(self, cid: str) -> dict | None:
        return next((m for m in self.all() if m["id"] == cid), None)

    def save(self, m: dict) -> dict:
        m = dict(self.clean(m), modified=time.time())
        os.makedirs(self.dir, exist_ok=True)
        p = os.path.join(self.dir, m["id"] + ".json")
        with open(p + ".part", "w", encoding="utf-8") as f:
            json.dump(m, f, ensure_ascii=False, indent=1)
        os.replace(p + ".part", p)
        return m

    def delete(self, cid: str) -> bool:
        p = os.path.join(self.dir, f"{cid}.json")
        if not _ID.fullmatch(cid or "") or not os.path.isfile(p):
            return False
        os.makedirs(os.path.join(self.dir, "eliminados"), exist_ok=True)
        os.replace(p, os.path.join(self.dir, "eliminados", f"{cid}-{int(time.time())}.json"))
        return True
