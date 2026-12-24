"""Materiales de ENGRAVING STUDIO (sin Qt).

Dos cosas distintas:

- **Tipos de material** (`assets/engraving/materiales.json`): nombre, familia y si se puede grabar con un láser de
  diodo (`ok` / `caution` / `no`, con el motivo de seguridad). Son datos, **sin potencias ni velocidades**.
- **La biblioteca del usuario** (`%APPDATA%\\PhootFlow\\engraving\\materiales\\<id>.json`): sus materiales reales
  (un tipo, grosor, color, notas, la máquina con la que los probó) con una **receta por tipo de operación** que solo
  él rellena, a mano o eligiendo una celda de una rejilla de prueba (`engraving.testgrid`). PhootFlow no inventa
  valores: una receta sin potencia o sin velocidad está «sin ajustar».

    {"format": "phootflow-engraving-material", "version": 1, "id", "name", "type", "thickness_mm", "color",
     "notes", "machine", "created", "modified",
     "recipes": {tipo de operación: {"power" %, "speed" mm/min, "passes", "interval_mm", "notes",
                                     "source": "manual" | "test", "test", "cell": [fila, columna], "date"}},
     "tests": [{"id", "job", "kind", "date"}]}

Las claves que no conoce se conservan.
"""
from __future__ import annotations

import copy
import json
import os
import re
import time
import uuid
from textos import coma

FORMAT = "phootflow-engraving-material"
VERSION = 1
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATALOG = os.path.join(HERE, "assets", "engraving", "materiales.json")

# tipos de operación (los mismos de engraving.operations)
KINDS = {"line": "Línea", "fill": "Relleno", "cut": "Corte", "image": "Imagen"}
KIND_HELP = {"line": "Graba siguiendo el trazo, sin atravesar.",
             "fill": "Barre el interior de las formas cerradas, línea a línea.",
             "cut": "Sigue el trazo hasta atravesar el material (varias pasadas si hace falta).",
             "image": "Graba las fotos tramadas, punto a punto."}
NEEDS_INTERVAL = ("fill",)          # la imagen toma el intervalo de sus ppp (engraving.imageprep)
LASER = {"ok": "Apto", "caution": "Con cuidado", "no": "No grabar"}
POWER = (0.0, 100.0)               # % de la potencia máxima de la máquina ($30 en GRBL)
SPEED = (1.0, 100000.0)            # mm/min
PASSES = (1, 50)
INTERVAL = (0.01, 2.0)             # mm entre líneas


def _num(v, lo, hi, cast=float):
    try:
        v = cast(float(v))
    except (TypeError, ValueError):
        return None
    if v != v:
        return None
    return min(hi, max(lo, v))


# ------------------------------------------------------------------ tipos de material (datos)
_cat: dict | None = None


def catalog() -> dict:
    """{"families": [...], "types": [...]} (en caché)."""
    global _cat
    if _cat is None:
        try:
            with open(CATALOG, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            data = {}
        types = [t for t in data.get("types", []) if isinstance(t, dict) and t.get("id") and t.get("name")]
        for t in types:
            t["laser"] = t.get("laser") if t.get("laser") in LASER else "caution"
            t.setdefault("warn", "")
        fams = [f for f in data.get("families", []) if isinstance(f, str)]
        fams += [t["family"] for t in types if t.get("family") not in fams]
        _cat = {"families": fams, "types": types}
    return _cat


def types() -> list[dict]:
    return catalog()["types"]


def type_of(tid: str | None) -> dict:
    return next((t for t in types() if t["id"] == tid), None) or \
        {"id": tid or "otro", "name": "Otro material", "family": "Otros", "laser": "caution",
         "warn": "Comprueba la ficha de seguridad: nada con cloro, flúor ni que desprenda cianuro."}


# ------------------------------------------------------------------ recetas y materiales
def clean_recipe(r: dict | None, kind: str) -> dict:
    """Receta saneada. Los valores que faltan quedan en None (no hay valores por defecto)."""
    r = dict(r) if isinstance(r, dict) else {}
    out = dict(r)
    out["power"] = _num(r.get("power"), *POWER)
    out["speed"] = _num(r.get("speed"), *SPEED)
    out["passes"] = _num(r.get("passes"), *PASSES, cast=int) or 1
    out["interval_mm"] = _num(r.get("interval_mm"), *INTERVAL) if kind in NEEDS_INTERVAL else None
    out["notes"] = str(r.get("notes") or "")[:500]
    out["source"] = r.get("source") if r.get("source") in ("manual", "test") else "manual"
    if out["source"] != "test":
        for k in ("test", "cell"):
            out.pop(k, None)
    out["date"] = _num(r.get("date"), 0, 1e12) or None
    return out


def complete(r: dict | None, kind: str) -> bool:
    """¿Tiene todo lo necesario para grabar? (potencia, velocidad y, en el relleno, el intervalo)."""
    if not r or r.get("power") is None or not r.get("speed"):
        return False
    return kind not in NEEDS_INTERVAL or bool(r.get("interval_mm"))


def new_material(name: str, type_id: str = "madera_maciza", thickness_mm: float | None = None) -> dict:
    now = time.time()
    return clean({"id": "m" + uuid.uuid4().hex[:10], "name": name, "type": type_id, "thickness_mm": thickness_mm,
                  "created": now, "modified": now})


def clean(m: dict) -> dict:
    if not isinstance(m, dict):
        raise ValueError("No es un material.")
    d = copy.deepcopy(m)
    d["format"], d["version"] = FORMAT, VERSION
    if not (isinstance(d.get("id"), str) and re.fullmatch(r"[A-Za-z0-9_-]{3,40}", d["id"])):
        d["id"] = "m" + uuid.uuid4().hex[:10]
    d["name"] = str(d.get("name") or "Material sin nombre").strip()[:80] or "Material sin nombre"
    d["type"] = type_of(d.get("type"))["id"]
    d["thickness_mm"] = _num(d.get("thickness_mm"), 0.0, 200.0) or None
    for k in ("color", "notes", "machine"):
        d[k] = str(d.get(k) or "")[:500]
    now = time.time()
    d["created"] = _num(d.get("created"), 0, 1e12) or now
    d["modified"] = _num(d.get("modified"), 0, 1e12) or d["created"]
    rec = d.get("recipes") if isinstance(d.get("recipes"), dict) else {}
    d["recipes"] = {k: clean_recipe(v, k) for k, v in rec.items() if k in KINDS and isinstance(v, dict)}
    d["tests"] = [t for t in d.get("tests") or [] if isinstance(t, dict) and t.get("id")]
    return d


def set_recipe(m: dict, kind: str, recipe: dict | None) -> dict | None:
    """Pone (o quita, con None) la receta de un tipo de operación."""
    if kind not in KINDS:
        raise ValueError(f"Tipo de operación desconocido: {kind}")
    if recipe is None:
        m["recipes"].pop(kind, None)
        return None
    r = clean_recipe(dict(recipe, date=recipe.get("date") or time.time()), kind)
    m["recipes"][kind] = r
    m["modified"] = time.time()
    return r


def safety(m: dict) -> tuple[str, str]:
    """(«ok»/«caution»/«no», motivo) del tipo del material."""
    t = type_of(m.get("type"))
    return t["laser"], t.get("warn", "")


def describe(m: dict) -> str:
    t = type_of(m.get("type"))
    parts = [t["name"]]
    if m.get("thickness_mm"):
        parts.append(f"{m['thickness_mm']:g} mm".replace(".", ","))
    if m.get("color"):
        parts.append(m["color"])
    return " · ".join(parts)


def recipe_text(r: dict | None, kind: str) -> str:
    if not r or not complete(r, kind):
        return "sin ajustar"
    s = f"{coma(r['power']):g} % · {coma(r['speed']):g} mm/min"
    if r.get("passes", 1) > 1:
        s += f" · {r['passes']} pasadas"
    if r.get("interval_mm"):
        s += f" · {coma(r['interval_mm']):g} mm"
    if r.get("source") == "test":
        s += " · de una prueba"
    return s.replace(".", ",")


# ------------------------------------------------------------------ biblioteca del usuario
class Library:
    """Los materiales del usuario en `<cfg>/engraving/materiales`. Un JSON dañado se aparta (`.dañado`)."""

    def __init__(self, cfg_dir: str):
        self.dir = os.path.join(cfg_dir, "engraving", "materiales")

    def _path(self, mid: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9_-]{3,40}", mid or ""):
            raise ValueError("Id de material no válido.")
        return os.path.join(self.dir, mid + ".json")

    def all(self) -> list[dict]:
        out = []
        if not os.path.isdir(self.dir):
            return out
        for n in sorted(os.listdir(self.dir)):
            if not n.endswith(".json"):
                continue
            p = os.path.join(self.dir, n)
            try:
                with open(p, encoding="utf-8") as f:
                    m = clean(json.load(f))
            except (OSError, ValueError):
                try:
                    os.replace(p, p[:-5] + ".dañado")
                except OSError:
                    pass
                continue
            if m["id"] != n[:-5]:
                m["id"] = n[:-5]
            out.append(m)
        return sorted(out, key=lambda m: m["name"].lower())

    def get(self, mid: str | None) -> dict | None:
        if not mid:
            return None
        try:
            p = self._path(mid)
        except ValueError:
            return None
        if not os.path.isfile(p):
            return None
        try:
            with open(p, encoding="utf-8") as f:
                m = clean(json.load(f))
        except (OSError, ValueError):
            return None
        m["id"] = mid
        return m

    def save(self, m: dict) -> dict:
        m = clean(m)
        m["modified"] = time.time()
        os.makedirs(self.dir, exist_ok=True)
        p = self._path(m["id"])
        tmp = p + ".part"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(m, f, ensure_ascii=False, indent=1)
        os.replace(tmp, p)
        return m

    def duplicate(self, m: dict, name: str | None = None) -> dict:
        c = copy.deepcopy(m)
        c["id"] = "m" + uuid.uuid4().hex[:10]
        c["name"] = name or f"{m['name']} (copia)"
        c["tests"] = []          # las pruebas son de aquel material
        c["created"] = time.time()
        return self.save(c)

    def delete(self, mid: str) -> bool:
        """Lo aparta a `materiales/eliminados` (se puede recuperar a mano); no se borra."""
        p = self._path(mid)
        if not os.path.isfile(p):
            return False
        trash = os.path.join(self.dir, "eliminados")
        os.makedirs(trash, exist_ok=True)
        os.replace(p, os.path.join(trash, f"{mid}-{int(time.time())}.json"))
        return True
