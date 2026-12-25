"""Importar plantillas de deportistas desde CSV o XLSX (sin Qt).

Tres pasos, para ver lo que va a pasar antes de tocar nada:

1. `read(path)` → (columnas, filas) con el lector de Flow (`flow_merge.read_table`).
2. `guess_mapping(columnas)` propone qué columna es cada dato (nombre o nombre + apellidos, dorsal, equipo,
   posición, nacimiento, menor, tutor, licencia); se puede cambiar a mano.
3. `plan(doc, filas, mapping, team)` concilia con el club sin cambiarlo: cada fila es «new», «update» (con lo que
   cambia) o «same»; equipos que se crearán; deportistas de los equipos tocados que no vienen en la hoja
   (`missing`: posibles bajas) y filas sin nombre (`skipped`). `apply(doc, plan)` lo aplica y lo anota en el
   registro.

Reglas: se reconoce a un deportista por su licencia/id externo y, si no hay, por el nombre (sin tildes ni
mayúsculas) cuando solo hay uno así; una celda vacía nunca borra lo que había; el consentimiento **nunca** sale de
una hoja (se pide y se anota en la ficha); una baja solo se marca como inactiva si se pide, y nunca se borra la
ficha. Con solo el año de nacimiento se considera menor a quien pueda no haber cumplido 18 (privacidad primero).
"""
from __future__ import annotations

import datetime as dt
import re

import flow_merge as FMG
import sports.model as SM

FIELDS = {"name": "Nombre completo", "first": "Nombre", "last": "Apellidos", "number": "Dorsal", "team": "Equipo",
          "position": "Posición", "birth": "Nacimiento (año o fecha)", "minor": "Menor de edad",
          "guardian": "Madre, padre o tutor", "external_id": "Licencia o id"}
SYNONYMS = {
    "name": ("nombre completo", "nombre y apellidos", "jugador", "jugadora", "deportista", "atleta", "full name",
             "player"),
    "first": ("nombre", "name", "first name"),
    "last": ("apellidos", "apellido", "last name", "surname"),
    "number": ("dorsal", "numero", "num", "n", "no", "nº", "dorsal nº", "number", "bib"),
    "team": ("equipo", "team", "categoria y equipo"),
    "position": ("posicion", "puesto", "demarcacion", "position"),
    "birth": ("nacimiento", "fecha de nacimiento", "f nacimiento", "ano de nacimiento", "año", "ano", "birth",
              "birthdate", "date of birth"),
    "minor": ("menor", "menor de edad", "minor"),
    "guardian": ("tutor", "tutora", "tutor legal", "madre o padre", "padre o madre", "responsable", "guardian"),
    "external_id": ("licencia", "n licencia", "ficha", "id", "dni", "codigo", "license"),
}
YES = {"si", "s", "x", "1", "true", "yes", "y", "menor"}


def _k(s: str) -> str:
    return re.sub(r"[^a-z0-9ñ ]+", " ", SM._key(s)).strip()


def read(path: str) -> tuple[list[str], list[dict]]:
    return FMG.read_table(path)


def guess_mapping(columns: list[str]) -> dict:
    """{campo: columna} con los nombres de columna habituales. «Nombre» solo es el nombre completo si no hay
    columna de apellidos."""
    keys = {_k(c): c for c in columns}
    out: dict = {}
    used: set = set()
    for field in ("name", "last", "first", "number", "team", "position", "birth", "minor", "guardian",
                  "external_id"):
        for syn in SYNONYMS[field]:
            c = keys.get(_k(syn))
            if c and c not in used:
                out[field] = c
                used.add(c)
                break
    if "first" in out and "last" not in out and "name" not in out:
        out["name"] = out.pop("first")
    return out


def _birth_year(v: str) -> tuple[int | None, dt.date | None]:
    v = v.strip()
    m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", v)
    if m:
        try:
            d = dt.date(int(m[3]), int(m[2]), int(m[1]))
            return d.year, d
        except ValueError:
            return None, None
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})(?:[ T].*)?", v)
    if m:
        try:
            d = dt.date(int(m[1]), int(m[2]), int(m[3]))
            return d.year, d
        except ValueError:
            return None, None
    m = re.fullmatch(r"(\d{4})(?:\.0)?", v)
    return (int(m[1]), None) if m and 1900 <= int(m[1]) <= 2200 else (None, None)


def _is_minor(year: int | None, date: dt.date | None, today: dt.date) -> bool | None:
    if date is not None:
        age = today.year - date.year - ((today.month, today.day) < (date.month, date.day))
        return age < 18
    if year is not None:
        return today.year - year <= 18          # puede que aún no los haya cumplido
    return None


def row_values(row: dict, mapping: dict, today: dt.date | None = None) -> dict:
    """Los datos de una fila con el mapeo; solo lo que trae (las celdas vacías no aparecen)."""
    today = today or dt.date.today()
    get = {f: str(row.get(c, "")).strip() for f, c in mapping.items() if c}
    name = get.get("name") or " ".join(x for x in (get.get("first"), get.get("last")) if x)
    out = {"name": re.sub(r"\s+", " ", name).strip()}
    num = get.get("number", "")
    if num:
        out["number"] = num[:-2] if re.fullmatch(r"\d+\.0", num) else num   # 10.0 de Excel = 10
    for f in ("position", "guardian", "external_id", "team"):
        if get.get(f):
            out[f] = get[f]
    year, date = _birth_year(get.get("birth", ""))
    if year:
        out["birth_year"] = year
    minor = _is_minor(year, date, today)
    if get.get("minor"):
        minor = _k(get["minor"]) in YES or bool(minor)        # la columna solo puede sumar, no quitar
    if minor is not None:
        out["minor"] = minor
    return out


def _team_for(doc: dict, name: str, new_teams: dict) -> str:
    """Id del equipo de esta temporada con ese nombre, o una clave «nuevo:<nombre>» que `apply` crea."""
    k = SM._key(name)
    for t in SM.teams_in(doc):
        if SM._key(t["name"]) == k:
            return t["id"]
    new_teams.setdefault(k, name)
    return "nuevo:" + k


def _match(doc: dict, v: dict, team: str) -> dict | None:
    if v.get("external_id"):
        hit = [a for a in doc["athletes"] if a["external_id"] and SM._key(a["external_id"]) == SM._key(v["external_id"])]
        if len(hit) == 1:
            return hit[0]
    hit = [a for a in doc["athletes"] if SM._key(a["name"]) == SM._key(v["name"])]
    if len(hit) > 1 and team:
        hit = [a for a in hit if team in a["teams"]]
    return hit[0] if len(hit) == 1 else None


def plan(doc: dict, rows: list[dict], mapping: dict, team: str = "", today: dt.date | None = None) -> dict:
    """Qué haría la importación (sin cambiar el club). `team` = equipo para las filas sin columna de equipo."""
    if not mapping.get("name") and not (mapping.get("first") or mapping.get("last")):
        raise ValueError("Falta la columna del nombre.")
    changes, skipped, new_teams, seen = [], 0, {}, set()
    for i, row in enumerate(rows):
        v = row_values(row, mapping, today)
        if not v["name"]:
            skipped += 1
            continue
        tid = _team_for(doc, v.pop("team"), new_teams) if v.get("team") else team
        a = _match(doc, v, tid if not tid.startswith("nuevo:") else "")
        if a is not None and a["id"] in seen:
            a = None                       # la misma persona dos veces en la hoja: la segunda entra como nueva
        if a is None:
            changes.append({"row": i, "action": "new", "athlete": None, "team": tid, "values": v, "diff": {}})
            continue
        seen.add(a["id"])
        diff = {k: (a.get(k), x) for k, x in v.items() if k != "name" and x not in ("", None) and a.get(k) != x
                and not (k == "minor" and a["minor"] and not x)}          # una hoja no quita «menor»
        if v["name"] != a["name"]:
            diff["name"] = (a["name"], v["name"])
        if tid and tid not in a["teams"]:
            diff["teams"] = (list(a["teams"]), list(a["teams"]) + [tid])
        if not a["active"]:
            diff["active"] = (False, True)
        changes.append({"row": i, "action": "update" if diff else "same", "athlete": a["id"], "team": tid,
                        "values": v, "diff": diff})
    touched = {c["team"] for c in changes if c["team"] and not c["team"].startswith("nuevo:")}
    missing = [a for a in doc["athletes"] if a["active"] and a["id"] not in seen and set(a["teams"]) & touched]
    return {"changes": changes, "new_teams": list(new_teams.values()), "missing": [a["id"] for a in missing],
            "skipped": skipped,
            "counts": {k: sum(1 for c in changes if c["action"] == k) for k in ("new", "update", "same")}}


def apply(doc: dict, p: dict, deactivate_missing: bool = False, source: str = "") -> dict:
    """Aplica un `plan`. Devuelve {"new", "update", "inactive", "teams"} con lo que hizo."""
    made = {}
    for name in p["new_teams"]:
        t = SM.add(doc, "teams", name=name, sport=doc["sports"][0] if doc["sports"] else "")
        made["nuevo:" + SM._key(name)] = t["id"]
    res = {"new": 0, "update": 0, "inactive": 0, "teams": len(made)}
    for c in p["changes"]:
        tid = made.get(c["team"], c["team"])
        if c["action"] == "new":
            SM.add(doc, "athletes", **c["values"], teams=[tid] if tid else [])
            res["new"] += 1
        elif c["action"] == "update":
            a = SM.item(doc, "athletes", c["athlete"])
            if a is None:
                continue
            fields = {k: new for k, (_, new) in c["diff"].items() if k != "teams"}
            if "teams" in c["diff"]:
                fields["teams"] = list(dict.fromkeys(a["teams"] + [tid]))
            SM.update(doc, "athletes", a["id"], **fields)
            res["update"] += 1
    if deactivate_missing:
        for iid in p["missing"]:
            a = SM.item(doc, "athletes", iid)
            if a and a["active"]:
                a["active"] = False
                res["inactive"] += 1
    SM.log(doc, "plantilla", f"Importada {source or 'una hoja'}: {summary(res)}")
    return res


def summary(res: dict) -> str:
    return (f"{SM.count(res['new'], 'nuevo')}, {SM.count(res['update'], 'actualizado')}, {res['inactive']} de baja, "
            f"{SM.count(res['teams'], 'equipo nuevo', 'equipos nuevos')}")
