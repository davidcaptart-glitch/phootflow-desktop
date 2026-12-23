"""Lo que pide cada taller de chapa, por material y espesor (D-277), sin Qt.

No es un sistema aparte: son los perfiles de fabricante de siempre (`production.Profiles`) con un bloque más,
`sheet` = {material: {espesor en mm: {"mins": {clave de `sheet_check.RULES`: mm}, "rule": {"k": …} o {"bd": …}}}}. Una imprenta que también
pliega puede llevarlo; los que se crean aquí llevan `only` = «sheet» y no salen en FLOW, DTF ni SIGNAGE. El último taller y material
usados van en `flow/fabricantes/chapa.txt` (no es un perfil).

«Los que tengo en el taller» (D-286) = `bars` {id del perfil de `forms.profiles`: largo de su barra en mm} y `kerf`, lo que se come la sierra.
"""
from __future__ import annotations

import json
import os

from . import sheet_check as C

MATERIALS = ("Acero", "Acero inoxidable", "Aluminio", "Latón", "Cobre")
MAX_PLATE, MAX_GROW = 500, 50                                   # mm: el grueso de una plancha y sus creces
MAX_BAR = 30000                                                # mm
NEAR = 0.005                                                   # dos espesores que son el mismo


def _name(text: str, what: str) -> str:
    text = " ".join(str(text).split())[:60]
    if not text:
        raise ValueError(f"Escribe el nombre del {what}")
    return text


def _key(t: float) -> str:
    return f"{float(t):.3f}".rstrip("0").rstrip(".")


class Shops:
    def __init__(self, cfg_dir: str):
        import production as PR
        self.db = PR.Profiles(cfg_dir)
        self.last_file = os.path.join(self.db.dir, "chapa.txt")

    def all(self) -> list[dict]:
        return [p for p in self.db.every() if not p.get("builtin") and isinstance(p.get("sheet"), dict)]

    def get(self, sid: str) -> dict | None:
        return next((p for p in self.all() if p["id"] == sid), None)

    def add(self, name: str) -> dict:
        name = _name(name, "taller")
        for p in self.db.every():                              # una imprenta que ya está y también pliega: la misma ficha
            if not p.get("builtin") and p["name"].casefold() == name.casefold():
                return p if isinstance(p.get("sheet"), dict) else self.db.save({**p, "sheet": {}})
        return self.db.save({"name": name, "only": "sheet", "sheet": {}})

    def materials(self, sid: str = "") -> list[str]:
        p = self.get(sid) or {"sheet": {}}
        return [*MATERIALS, *sorted(m for m in p["sheet"] if m not in MATERIALS)]

    def add_material(self, sid: str, name: str) -> str:
        name = _name(name, "material")
        same = next((m for m in self.materials(sid) if m.casefold() == name.casefold()), None)
        if same:
            return same
        p = self.get(sid)
        if p is None:
            raise ValueError("Elige antes el taller")
        p["sheet"][name] = {}
        self.db.save(p)
        return name

    def look(self, sid: str, material: str, t: float) -> dict | None:
        """{mins, rule} de ese taller para ese material y espesor; None si no se ha guardado. Nunca se toma lo de otro espesor."""
        rows = ((self.get(sid) or {}).get("sheet") or {}).get(material)
        for k, v in (rows.items() if isinstance(rows, dict) else ()):
            try:
                if abs(float(k) - t) <= NEAR:
                    C.minimums(t, v.get("mins"))
                    return {"mins": dict(v.get("mins") or {}), "rule": dict(v.get("rule") or {})}
            except (ValueError, TypeError, AttributeError):    # tocado a mano y estropeado: como si no estuviera
                continue
        return None

    def save(self, sid: str, material: str, t: float, mins: dict, rule: dict | None = None) -> None:
        p = self.get(sid)
        if p is None:
            raise ValueError("Elige antes el taller")
        rows = p["sheet"].setdefault(_name(material, "material"), {})
        for k in [k for k in rows if _same(k, t)]:
            del rows[k]
        rows[_key(t)] = {"mins": {k: v for k, v in C.minimums(t, mins).items()}, "rule": {k: v for k, v in (rule or {}).items() if k in ("k", "bd") and v is not None}}
        self.db.save(p)
        self.remember(sid, material)

    def forget(self, sid: str, material: str, t: float) -> None:
        p = self.get(sid)
        rows = (p or {}).get("sheet", {}).get(material) or {}
        gone = [k for k in rows if _same(k, t)]
        for k in gone:
            del rows[k]
        if gone:
            self.db.save(p)

    # -------------------------------------------------------------------------------------- perfiles y barras
    def bars(self, sid: str) -> dict[str, float]:
        """{perfil: largo de barra} de lo que tiene ese taller."""
        rows = (self.get(sid) or {}).get("bars")
        return {k: float(v) for k, v in (rows.items() if isinstance(rows, dict) else ())
                if isinstance(v, (int, float)) and 0 < v <= MAX_BAR}

    def set_bar(self, sid: str, pid: str, mm: float | None) -> None:
        """Marca ese perfil como «lo tengo», con el largo de su barra; None lo quita."""
        p = self.get(sid)
        if p is None:
            raise ValueError("Elige antes el taller")
        rows = self.bars(sid)
        if mm is None:
            rows.pop(pid, None)
        else:
            if not 0 < float(mm) <= MAX_BAR:
                raise ValueError(f"El largo de la barra tiene que estar entre 1 y {MAX_BAR} mm")
            rows[pid] = float(mm)
        self.db.save({**p, "bars": rows})

    def kerf(self, sid: str) -> float | None:
        k = (self.get(sid) or {}).get("kerf")
        return float(k) if isinstance(k, (int, float)) and 0 <= k <= 20 else None

    def set_kerf(self, sid: str, mm: float) -> None:
        p = self.get(sid)
        if p is None:
            raise ValueError("Elige antes el taller")
        if not 0 <= float(mm) <= 20:
            raise ValueError("El corte de la sierra tiene que estar entre 0 y 20 mm")
        self.db.save({**p, "kerf": float(mm)})

    # -------------------------------------------------------------------------------------- láser (D-300)
    def laser(self, sid: str, material: str) -> dict:
        """{plates: [mm], max: mm | None, edge, face: mm | None} de ese taller. Lo que no se ha escrito, vacío: no se supone nada."""
        b = (self.get(sid) or {}).get("laser")
        b = b if isinstance(b, dict) else {}
        row = (b.get("materials") or {}).get(material) if isinstance(b.get("materials"), dict) else None
        row = row if isinstance(row, dict) else {}

        def mm(v, top):
            return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= top else None
        ps = row.get("plates")
        return {"plates": sorted({p for p in (mm(x, MAX_PLATE) for x in (ps if isinstance(ps, list) else ())) if p}), "max": mm(row.get("max"), MAX_PLATE) or None,
                "edge": mm(b.get("edge"), MAX_GROW), "face": mm(b.get("face"), MAX_GROW)}

    def set_laser(self, sid: str, material: str, plates=None, most: float | None = None, edge: float | None = None, face: float | None = None) -> None:
        """Las planchas que tiene y lo más grueso que corta, por material; las creces, para todo."""
        p = self.get(sid)
        if p is None:
            raise ValueError("Elige antes el taller")
        ps = sorted({round(float(x), 3) for x in plates or ()})
        if any(not 0 < x <= MAX_PLATE for x in [*ps, *([most] if most is not None else [])]):
            raise ValueError(f"El grueso de una plancha tiene que estar entre 0 y {MAX_PLATE} mm")
        if any(g is not None and not 0 <= float(g) <= MAX_GROW for g in (edge, face)):
            raise ValueError(f"Las creces tienen que estar entre 0 y {MAX_GROW} mm")
        b = p.get("laser") if isinstance(p.get("laser"), dict) else {}
        rows = dict(b["materials"]) if isinstance(b.get("materials"), dict) else {}
        rows[_name(material, "material")] = {"plates": ps, "max": None if most is None else float(most)}
        self.db.save({**p, "laser": {**b, "materials": rows, "edge": edge, "face": face}})

    def remember(self, sid: str, material: str) -> None:
        with open(self.last_file, "w", encoding="utf-8") as f:
            json.dump({"shop": sid, "material": material}, f, ensure_ascii=False)

    def last(self) -> tuple[str, str]:
        """(taller, material) de la última vez; ("", "") si no hay o el taller ya no está."""
        try:
            with open(self.last_file, encoding="utf-8") as f:
                d = json.load(f)
            return (d["shop"], str(d["material"])) if self.get(d["shop"]) else ("", "")
        except (OSError, ValueError, KeyError, TypeError):
            return "", ""


def _same(k: str, t: float) -> bool:
    try:
        return abs(float(k) - t) <= NEAR
    except ValueError:
        return False
