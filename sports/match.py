"""Datos del partido de SPORTS (sin Qt, D-406): lo que necesita un pack de «Jornada de partido».

En cada evento, `event["match"]` guarda lo que no estaba ya en el evento (rival, competición, jornada, fecha, lugar y
resultado siguen en el evento):

    {"crest_rival": ruta del escudo del rival ("" = sus iniciales),
     "lineup": [{"athlete": id, "line": "porteria|defensa|medio|ataque|" , "number": dorsal si no es del club,
                 "name": nombre si no es del club}],          # el once o el quinteto, en orden
     "bench": [igual],                                         # los que salen desde el banquillo
     "scorers": [{"athlete": id, "minute": 12, "added": 0, "own": False, "penalty": False}],   # fútbol: nuestros goles
     "rival_scorers": [{"name": "Rivas", "minute": 40}],       # opcional
     "assists": [{"athlete": id, "count": 1}],                 # opcional: sin apuntar, no se dice nada
     "points": [{"athlete": id, "points": 17}],                # baloncesto: puntos de cada uno
     "bench_points": 0,                                        # baloncesto: los que no se apuntan por persona
     "periods": [[1, 0], [2, 1]],                              # parciales, siempre nosotros primero
     "mvp": id del jugador del partido, "mvp_note": texto escrito a mano (vacío = `mvp_line` lo cuenta),
     "table": {"on": False, "rows": [{"team": "Ribera", "points": 52, "us": True}]}}

El escudo del club va en la ficha del club (`doc["crest"]`). Las sumas se comprueban (`check`): goles = resultado,
puntos + banquillo = resultado, parciales = resultado, el once tiene 11 y el quinteto 5. Nada se corrige solo.

Permisos: quien no puede publicarse (`consent_state` distinto de «ok») sale **solo con su dorsal** (`person`), y
`photo_ok` dice que sus fotos no se proponen. Es la única puerta: los packs no miran el consentimiento por su cuenta.
"""
from __future__ import annotations

import copy
import re

import celebration.model as CM

# Reglas por deporte: cuántos salen, qué se cuenta y cómo se llaman las partes. Solo fútbol (y sala) y baloncesto.
RULES = {
    "futbol": {"players": 11, "scoring": "goals", "period": "parte", "periods": 2, "lineup": "Once inicial"},
    "futbol_sala": {"players": 5, "scoring": "goals", "period": "parte", "periods": 2, "lineup": "Quinteto"},
    "baloncesto": {"players": 5, "scoring": "points", "period": "cuarto", "periods": 4, "lineup": "Quinteto"},
}
LINES = {"porteria": "Portería", "defensa": "Defensa", "medio": "Medio", "ataque": "Ataque", "": "—"}
# la posición de la ficha del deportista → su línea en el campo
POSITION_LINE = {"portero": "porteria", "portera": "porteria", "defensa": "defensa", "lateral": "defensa",
                 "central": "defensa", "cierre": "defensa", "centrocampista": "medio", "medio": "medio",
                 "ala": "medio", "delantero": "ataque", "delantera": "ataque", "pivot": "ataque", "punta": "ataque"}
_SCORE = re.compile(r"^\s*(\d{1,3})\s*[-–:]\s*(\d{1,3})\s*$")


def rules(sport: str) -> dict | None:
    """Las reglas del deporte, o None si los packs aún no lo saben llevar."""
    return copy.deepcopy(RULES.get(sport or "")) if sport in RULES else None


def _int(v, lo=0, hi=999):
    try:
        v = int(v)
    except (TypeError, ValueError):
        return None
    return v if lo <= v <= hi else None


def _s(v, n=120) -> str:
    return str(v or "").strip()[:n]


def _who(d) -> dict:
    d = d if isinstance(d, dict) else {}
    return {"athlete": _s(d.get("athlete"), 40), "line": d.get("line") if d.get("line") in LINES else "",
            "number": _s(d.get("number"), 6), "name": _s(d.get("name"))}


def clean(m) -> dict:
    """Sanea `event["match"]`; conserva las claves que no conoce."""
    m = copy.deepcopy(m) if isinstance(m, dict) else {}
    m["crest_rival"] = _s(m.get("crest_rival"), 1000)
    for k in ("lineup", "bench"):
        m[k] = [_who(x) for x in m.get(k) or [] if isinstance(x, dict)][:30]
    m["scorers"] = [{"athlete": _s(x.get("athlete"), 40), "name": _s(x.get("name")),
                     "minute": _int(x.get("minute"), 0, 200), "added": _int(x.get("added"), 0, 30) or 0,
                     "own": bool(x.get("own")), "penalty": bool(x.get("penalty"))}
                    for x in m.get("scorers") or [] if isinstance(x, dict)][:60]
    m["rival_scorers"] = [{"name": _s(x.get("name")), "minute": _int(x.get("minute"), 0, 200)}
                          for x in m.get("rival_scorers") or [] if isinstance(x, dict)][:60]
    m["assists"] = [{"athlete": _s(x.get("athlete"), 40), "count": _int(x.get("count"), 0, 99) or 0}
                    for x in m.get("assists") or [] if isinstance(x, dict) and _s(x.get("athlete"))][:30]
    m["points"] = [{"athlete": _s(x.get("athlete"), 40), "name": _s(x.get("name")), "number": _s(x.get("number"), 6),
                    "points": _int(x.get("points")) or 0} for x in m.get("points") or [] if isinstance(x, dict)][:30]
    m["bench_points"] = _int(m.get("bench_points")) or 0
    m["periods"] = [[_int(p[0]) or 0, _int(p[1]) or 0] for p in m.get("periods") or []
                    if isinstance(p, (list, tuple)) and len(p) == 2][:12]
    m["mvp"] = _s(m.get("mvp"), 40)
    m["mvp_note"] = _s(m.get("mvp_note"), 80)
    t = m.get("table") if isinstance(m.get("table"), dict) else {}
    m["table"] = {"on": bool(t.get("on")), "rows": [
        {"team": _s(r.get("team")), "points": _int(r.get("points"), 0, 999) or 0, "us": bool(r.get("us"))}
        for r in t.get("rows") or [] if isinstance(r, dict) and _s(r.get("team"))][:24]}
    return m


def match_of(event: dict) -> dict:
    return clean(event.get("match"))


# ------------------------------------------------------------------ resultado
def parse_score(text: str) -> tuple[int, int] | None:
    """«3-1» → (3, 1): primero el de casa, como se escribe en el evento."""
    g = _SCORE.match(text or "")
    return (int(g.group(1)), int(g.group(2))) if g else None


def ours(event: dict) -> tuple[int, int] | None:
    """(nuestro, del rival) según juguemos en casa o fuera."""
    s = parse_score(event.get("score", ""))
    if s is None:
        return None
    return s if event.get("home", True) else (s[1], s[0])


def score_text(event: dict, ours_first: bool = False) -> str:
    s = parse_score(event.get("score", ""))
    if s is None:
        return ""
    if ours_first and not event.get("home", True):
        s = (s[1], s[0])
    return f"{s[0]}-{s[1]}"


# ------------------------------------------------------------------ personas y permisos
def athlete(doc: dict, aid: str) -> dict | None:
    return next((a for a in doc.get("athletes", []) if a["id"] == aid), None)


def photo_ok(doc: dict, aid: str) -> bool:
    """Sus fotos se pueden proponer en un pack: solo con «sí» a imagen y a publicar (y su tutor, si es menor)."""
    a = athlete(doc, aid)
    return a is not None and CM.consent_state(a) == "ok"


def person(doc: dict, who: dict) -> dict:
    """Cómo sale alguien en una pieza: {number, name, short, public, athlete}. Sin permiso de publicar, solo el
    dorsal (`name` vacío). Alguien que no es del club (escrito a mano) sale como se escribió."""
    aid = who.get("athlete", "")
    a = athlete(doc, aid) if aid else None
    if a is None:
        name = _s(who.get("name"))
        return {"athlete": "", "number": _s(who.get("number"), 6), "name": name, "short": short(name), "public": True}
    pub = CM.consent_state(a) == "ok"
    return {"athlete": aid, "number": who.get("number") or a.get("number", ""), "name": a["name"] if pub else "",
            "short": short(a["name"]) if pub else "", "public": pub}


def short(name: str) -> str:
    """Lo que se pone en una camiseta o un marcador: el primer apellido o, si solo hay uno, el nombre."""
    parts = [p for p in (name or "").split() if p]
    return parts[1] if len(parts) >= 2 else (parts[0] if parts else "")


def label(p: dict) -> str:
    """«VEGA», o «N.º 13» si no se puede publicar su nombre."""
    return p["short"] or (f"N.º {p['number']}" if p["number"] else "—")


def line_of(doc: dict, who: dict) -> str:
    if who.get("line"):
        return who["line"]
    a = athlete(doc, who.get("athlete", ""))
    pos = (a or {}).get("position", "")
    key = re.sub(r"[^a-z]", "", pos.lower().translate(str.maketrans("áéíóú", "aeiou")))
    return next((v for k, v in POSITION_LINE.items() if key.startswith(k)), "")


def lineup(doc: dict, event: dict) -> list[dict]:
    """El once o el quinteto como salen en las piezas: persona + línea."""
    m = match_of(event)
    return [dict(person(doc, w), line=line_of(doc, w)) for w in m["lineup"]]


def formation(rows: list[dict]) -> list[tuple[float, float]]:
    """Sitio de cada jugador en un campo de 0..1 (x a lo ancho, y de la portería propia —1— hacia arriba —0—).
    Por líneas; los que no tienen línea van al medio. En baloncesto (5 sin líneas) se reparten en dos filas."""
    order = ("porteria", "defensa", "medio", "ataque")
    groups = {k: [] for k in order}
    for i, r in enumerate(rows):
        groups[r.get("line") if r.get("line") in groups else "medio"].append(i)
    used = [k for k in order if groups[k]]
    if used == ["medio"] and len(rows) <= 5:            # quinteto: 2 delante y 3 detrás
        groups = {"medio": groups["medio"][:3], "ataque": groups["medio"][3:]}
        used = [k for k in ("medio", "ataque") if groups[k]]
    out = [(0.5, 0.5)] * len(rows)
    rows_y = {"porteria": 0.9, "defensa": 0.7, "medio": 0.47, "ataque": 0.22}
    for k in used:
        ids = groups[k]
        for j, i in enumerate(ids):
            out[i] = ((j + 1) / (len(ids) + 1), rows_y[k])
    return out


def scorers(doc: dict, event: dict) -> list[dict]:
    """Nuestros goles en orden de minuto, con quién (dorsal si no se puede publicar)."""
    m = match_of(event)
    out = []
    for s in sorted(m["scorers"], key=lambda s: (s["minute"] is None, s["minute"] or 0, s["added"])):
        p = person(doc, s) if not s["own"] else {"name": "", "short": "", "number": "", "public": True,
                                                  "athlete": ""}
        minute = "" if s["minute"] is None else f"{s['minute']}{'+' + str(s['added']) if s['added'] else ''}'"
        out.append(dict(p, minute=minute, own=s["own"], penalty=s["penalty"],
                        text=("En propia" if s["own"] else label(p).title()) + (f" {minute}" if minute else "")))
    return out


def scorer_lines(doc: dict, event: dict) -> list[str]:
    """«Vega 12' 58'»: un nombre por línea con sus minutos, como en el marcador."""
    seen: dict[str, list[str]] = {}
    for s in scorers(doc, event):
        k = "En propia" if s["own"] else label(s).title()
        seen.setdefault(k, []).append(s["minute"])
    return [" ".join([k] + [m for m in v if m]) for k, v in seen.items()]


def top_points(doc: dict, event: dict, n: int = 5) -> list[dict]:
    m = match_of(event)
    rows = [dict(person(doc, p), points=p["points"]) for p in m["points"]]
    return sorted(rows, key=lambda r: -r["points"])[:n]


def mvp(doc: dict, event: dict) -> dict | None:
    m = match_of(event)
    if not m["mvp"]:
        return None
    return dict(person(doc, {"athlete": m["mvp"]}), note=mvp_line(doc, event))


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def mvp_line(doc: dict, event: dict) -> str:
    """Lo que hizo el jugador del partido: la nota escrita a mano o, si no hay, lo apuntado («2 goles · 1 asistencia»,
    «24 puntos»). Las asistencias son opcionales: si no están apuntadas, no se dice nada de ellas."""
    m = match_of(event)
    if m["mvp_note"] or not m["mvp"]:
        return m["mvp_note"]
    parts = []
    goals = sum(1 for x in m["scorers"] if x["athlete"] == m["mvp"] and not x["own"])
    pts = sum(x["points"] for x in m["points"] if x["athlete"] == m["mvp"])
    if pts:
        parts.append(_plural(pts, "punto", "puntos"))
    elif goals:
        parts.append(_plural(goals, "gol", "goles"))
    ast = sum(x["count"] for x in m["assists"] if x["athlete"] == m["mvp"])
    if ast:
        parts.append(_plural(ast, "asistencia", "asistencias"))
    return " · ".join(parts)


def table_rows(event: dict) -> list[dict]:
    m = match_of(event)
    return sorted(m["table"]["rows"], key=lambda r: -r["points"]) if m["table"]["on"] else []


# ------------------------------------------------------------------ comprobar
def _issue(code: str, text: str, level: str = "warn") -> dict:
    return {"code": code, "text": text, "level": level}


def check(doc: dict, event: dict) -> list[dict]:
    """Lo que no cuadra, con frase. Nada se corrige solo. Códigos: sport, score, lineup_count, lineup_twice,
    not_in_club, goals, rival_goals, points, periods, period_count, mvp, table_us."""
    out = []
    r = rules(event.get("sport", ""))
    if r is None:
        return [_issue("sport", "Los packs de partido llevan fútbol y baloncesto: este deporte aún no.", "info")]
    m = match_of(event)
    sc = ours(event)
    if event.get("score") and sc is None:
        out.append(_issue("score", f"No entiendo el resultado «{event['score']}»: escríbelo como 3-1."))
    n = len(m["lineup"])
    if n and n != r["players"]:
        out.append(_issue("lineup_count", f"{r['lineup']}: hay {n} y deberían ser {r['players']}."))
    ids = [w["athlete"] for w in m["lineup"] + m["bench"] if w["athlete"]]
    twice = sorted({i for i in ids if ids.count(i) > 1})
    for i in twice:
        a = athlete(doc, i)
        out.append(_issue("lineup_twice", f"{a['name'] if a else i} está dos veces en la alineación."))
    for w in m["lineup"] + m["bench"]:
        if w["athlete"] and athlete(doc, w["athlete"]) is None:
            out.append(_issue("not_in_club", "Hay alguien en la alineación que ya no está en el club."))
            break
    if sc is not None:
        us, them = sc
        if r["scoring"] == "goals":
            got = len(m["scorers"])
            if got and got != us:
                out.append(_issue("goals", f"Hay {got} goles apuntados y el resultado dice {us}."))
            if m["rival_scorers"] and len(m["rival_scorers"]) != them:
                out.append(_issue("rival_goals", f"Hay {len(m['rival_scorers'])} goles del rival apuntados y el "
                                                 f"resultado dice {them}."))
        else:
            got = sum(p["points"] for p in m["points"]) + m["bench_points"]
            if m["points"] and got != us:
                parts = " + ".join(str(p["points"]) for p in m["points"])
                out.append(_issue("points", f"Los puntos suman {got} ({parts} + {m['bench_points']} del banquillo) "
                                            f"y el resultado dice {us}."))
        if m["periods"]:
            a, b = sum(p[0] for p in m["periods"]), sum(p[1] for p in m["periods"])
            if (a, b) != (us, them):
                out.append(_issue("periods", f"Los parciales suman {a}-{b} y el resultado es {us}-{them}."))
    if m["periods"] and len(m["periods"]) < r["periods"]:
        out.append(_issue("period_count", f"Faltan parciales: hay {len(m['periods'])} de {r['periods']} "
                                          f"({r['period']}s).", "info"))
    if m["mvp"] and athlete(doc, m["mvp"]) is None:
        out.append(_issue("mvp", "El jugador del partido ya no está en el club."))
    if m["table"]["on"] and m["table"]["rows"] and not any(x["us"] for x in m["table"]["rows"]):
        out.append(_issue("table_us", "En la clasificación no está marcado cuál es el club.", "info"))
    return out


def sums_ok(doc: dict, event: dict) -> str:
    """La frase verde del baloncesto («72 + 6 = 78, como el resultado») o "" si no hay nada que sumar o no cuadra."""
    m, sc = match_of(event), ours(event)
    if sc is None or not m["points"] or any(i["code"] == "points" for i in check(doc, event)):
        return ""
    s = sum(p["points"] for p in m["points"])
    return f"{s} + {m['bench_points']} = {sc[0]}, como el resultado."


# ------------------------------------------------------------------ escudos
def initials(name: str) -> str:
    """Iniciales para un escudo que no hay: «Villar Norte» → «VN»; las palabras cortas no cuentan."""
    words = [w for w in re.split(r"[\s\-]+", name or "") if w and w.lower() not in
             {"de", "del", "la", "el", "los", "las", "y", "c.d.", "cd", "club", "u.d.", "ud", "s.d.", "sd", "cf"}]
    return "".join(w[0] for w in words[:3]).upper() or "?"


def crests(doc: dict, event: dict) -> dict:
    """{"club": ruta o "", "rival": ruta o "", "club_initials", "rival_initials"}; sin escudo, salen sus iniciales."""
    m = match_of(event)
    return {"club": doc.get("crest", ""), "rival": m["crest_rival"],
            "club_initials": initials(doc.get("name", "")), "rival_initials": initials(event.get("rival", ""))}


def known(doc: dict, event: dict) -> list[tuple[str, bool]]:
    """«Lo que ya sabe» de la lámina: (frase, lo sabe)."""
    m = match_of(event)
    r = rules(event.get("sport", "")) or {}
    return [("Equipos, rival y colores", bool(event.get("rival"))),
            ("Fecha, hora y campo", bool(event.get("date") and event.get("place"))),
            ("Competición y jornada", bool(event.get("competition"))),
            ("Plantilla con dorsales", any(a.get("number") for a in doc.get("athletes", []))),
            ("Permisos de cada persona", bool(doc.get("athletes"))),
            ("Escudos: se ponen una vez", bool(doc.get("crest"))),
            (r.get("lineup", "Alineación"), bool(m["lineup"])),
            ("Goleadores" if r.get("scoring") != "points" else "Puntos", bool(m["scorers"] or m["points"])),
            ("Clasificación, si la quieres", m["table"]["on"])]
