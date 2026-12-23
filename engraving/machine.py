"""El láser del usuario (sin Qt): un perfil de láser de diodo con GRBL. **Aquí no se conecta con nada**: es una ficha.

    {"id", "name", "w_mm", "h_mm", "s_max" ($30), "laser_mode" ($32: True | False | None = no se sabe),
     "max_speed" mm/min ($110/$111), "accel" mm/s² ($120/$121), "overscan_mm" (si se quiere fijar a mano),
     "cut_m3" (cortar con potencia constante), "notes"}

Lo que no se sabe queda en None y `missing` dice qué falta: no hay valores de fábrica, porque cada máquina es distinta.
`from_settings` los toma del texto que la máquina enseña con `$$`, si el usuario lo pega o lo abre de un archivo."""
from __future__ import annotations

import json
import os
import re
import time
import uuid

FORMAT, VERSION = "phootflow-engraving-machine", 1
NEED = (("w_mm", "el ancho de la mesa"), ("h_mm", "el fondo de la mesa"), ("s_max", "la potencia máxima ($30)"),
        ("max_speed", "la velocidad máxima"))
RANGE = {"w_mm": (10, 5000), "h_mm": (10, 5000), "s_max": (1, 100000), "max_speed": (10, 200000), "accel": (1, 50000),
         "overscan_mm": (0, 100)}


def _num(v, lo, hi):
    try:
        v = float(str(v).replace(",", ".")) if v is not None and not isinstance(v, bool) else None
    except ValueError:
        return None
    return v if v is not None and v == v and lo <= v <= hi else None


def clean(m: dict | None) -> dict:
    """Saneado. Lo que falta o no tiene sentido queda en None, nunca en un valor inventado."""
    m = dict(m) if isinstance(m, dict) else {}
    out = dict(m, format=FORMAT, version=VERSION)
    out["id"] = m["id"] if re.fullmatch(r"[A-Za-z0-9_-]{3,40}", str(m.get("id") or "")) else "l" + uuid.uuid4().hex[:10]
    out["name"] = str(m.get("name") or "Mi láser")[:80]
    for k, (lo, hi) in RANGE.items():
        out[k] = _num(m.get(k), lo, hi)
    out["laser_mode"] = m.get("laser_mode") if isinstance(m.get("laser_mode"), bool) else None
    out["cut_m3"] = bool(m.get("cut_m3"))
    out["notes"] = str(m.get("notes") or "")[:1000]
    return out


def missing(m: dict | None) -> list[str]:
    m = clean(m)
    return [t for k, t in NEED if m[k] is None]


def overscan(m: dict, speed: float) -> float | None:
    """mm que necesita para llegar a su velocidad (y para frenar) fuera de lo que se graba. None = no se sabe."""
    if m.get("overscan_mm") is not None:
        return m["overscan_mm"]
    if not m.get("accel"):
        return None
    v = min(speed, m.get("max_speed") or speed) / 60.0
    return round(v * v / (2 * m["accel"]) * 1.1 + 0.1, 2)          # un 10 % de más


def from_settings(text: str) -> dict:
    """Lo que dice un volcado de `$$` → solo las claves que trae. De X e Y, la más lenta: vale para las dos."""
    v = {int(k): float(x) for k, x in re.findall(r"^\s*\$(\d+)\s*=\s*(-?\d+(?:\.\d+)?)", text or "", re.M)}
    out = {}
    if 30 in v:
        out["s_max"] = v[30]
    if 32 in v:
        out["laser_mode"] = v[32] == 1
    for key, a, b in (("max_speed", 110, 111), ("accel", 120, 121)):
        if a in v and b in v:
            out[key] = min(v[a], v[b])
    for key, a in (("w_mm", 130), ("h_mm", 131)):
        if a in v:
            out[key] = v[a]
    return {k: x for k, x in out.items() if k not in RANGE or _num(x, *RANGE[k]) is not None}


class Library:
    """Los láseres del usuario en `<cfg>/engraving/maquinas`. Un JSON dañado se aparta (`.dañado`)."""

    def __init__(self, cfg_dir: str):
        self.dir = os.path.join(cfg_dir, "engraving", "maquinas")

    def all(self) -> list[dict]:
        out = []
        for n in sorted(os.listdir(self.dir)) if os.path.isdir(self.dir) else []:
            p = os.path.join(self.dir, n)
            if not n.endswith(".json"):
                continue
            try:
                with open(p, encoding="utf-8") as f:
                    out.append(clean(dict(json.load(f), id=n[:-5])))
            except (OSError, ValueError, TypeError):
                try:
                    os.replace(p, p[:-5] + ".dañado")
                except OSError:
                    pass
        return sorted(out, key=lambda m: m["name"].lower())

    def get(self, mid: str) -> dict | None:
        return next((m for m in self.all() if m["id"] == mid), None)

    def save(self, m: dict) -> dict:
        m = dict(clean(m), modified=time.time())
        os.makedirs(self.dir, exist_ok=True)
        p = os.path.join(self.dir, m["id"] + ".json")
        with open(p + ".part", "w", encoding="utf-8") as f:
            json.dump(m, f, ensure_ascii=False, indent=1)
        os.replace(p + ".part", p)
        return m

    def delete(self, mid: str) -> bool:
        """Se aparta a `maquinas/eliminados`; no se borra."""
        p = os.path.join(self.dir, mid + ".json")
        if not re.fullmatch(r"[A-Za-z0-9_-]{3,40}", mid or "") or not os.path.isfile(p):
            return False
        os.makedirs(os.path.join(self.dir, "eliminados"), exist_ok=True)
        os.replace(p, os.path.join(self.dir, "eliminados", f"{mid}-{int(time.time())}.json"))
        return True
