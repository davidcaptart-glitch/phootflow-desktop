"""Datos de un partido de SPORTS para los huecos de un pack (sin Qt): un diccionario plano, comparable entre dos lecturas.

Todo lo que sale de una persona pasa por `sports.match.person`: sin permiso de publicar, solo el dorsal. Las fotos no
van aquí: las propone `packs.photos` y solo de quien puede salir.
"""
from __future__ import annotations

import datetime as dt
import re

import sports.match as SM

DAYS = ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo")
MONTHS = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
          "noviembre", "diciembre")
KEYS = ("club", "club_short", "rival", "rival_short", "crest_club", "crest_rival", "colors", "date", "weekday", "time", "place",
        "competition", "round", "competition_line", "score", "score_us", "score_them", "scorers_us", "scorers_them",
        "lineup", "lineup_title", "formation", "mvp", "mvp_number", "mvp_note", "table", "sport", "scoring", "points")


def date_text(iso: str) -> str:
    """«2026-05-16» → «Sábado 16 de mayo». Sin fecha, ""."""
    try:
        d = dt.date.fromisoformat(iso or "")
    except ValueError:
        return ""
    return f"{DAYS[d.weekday()]} {d.day} de {MONTHS[d.month - 1]}"


def _colors(text: str) -> list[str]:
    """Los colores del club escritos como «#1E3FA8, #F5C518» (lo demás se ignora)."""
    return [c.upper() for c in re.findall(r"#[0-9A-Fa-f]{6}\b", text or "")][:4]


def _crest(path: str, initials: str) -> dict:
    return {"path": path or "", "initials": initials}


def from_sports(doc: dict, event: dict) -> dict:
    """Los datos del partido para los huecos. Claves en `KEYS`; lo que no se sabe queda "" o []."""
    r = SM.rules(event.get("sport", "")) or {}
    m = SM.match_of(event)
    us = SM.ours(event)
    c = SM.crests(doc, event)
    rows = SM.lineup(doc, event)
    pos = SM.formation(rows)
    lineup = [{"number": p["number"], "label": SM.label(p), "line": p["line"], "public": p["public"],
               "x": round(x, 4), "y": round(y, 4)} for p, (x, y) in zip(rows, pos)]
    mvp = SM.mvp(doc, event)
    comp = event.get("competition", "")
    rnd = f"Jornada {event['round']}" if event.get("round") else ""
    pts = SM.top_points(doc, event, 12)
    return {
        "club": doc.get("name", ""), "club_short": _short_club(doc.get("name", "")),
        "rival": event.get("rival", ""), "rival_short": "",
        "crest_club": _crest(c["club"], c["club_initials"]), "crest_rival": _crest(c["rival"], c["rival_initials"]),
        "colors": _colors(doc.get("colors", "")),
        "date": date_text(event.get("date", "")), "weekday": date_text(event.get("date", "")).split(" ")[0].lower(), "time": event.get("time", ""), "place": event.get("place", ""),
        "competition": comp, "round": rnd, "competition_line": " · ".join(x for x in (comp, rnd) if x),
        "score": f"{us[0]}-{us[1]}" if us else "", "score_us": str(us[0]) if us else "",
        "score_them": str(us[1]) if us else "",
        "scorers_us": SM.scorer_lines(doc, event),
        "scorers_them": [f"{s['name']} {s['minute']}'" if s["minute"] is not None else s["name"]
                         for s in m["rival_scorers"]],
        "lineup": lineup, "lineup_title": r.get("lineup", "Alineación"), "formation": [[x["x"], x["y"]] for x in lineup],
        "mvp": SM.label(mvp) if mvp else "", "mvp_number": mvp["number"] if mvp else "",
        "mvp_note": mvp["note"] if mvp else "",
        "table": [{"team": t["team"], "points": t["points"], "us": t["us"]} for t in SM.table_rows(event)],
        "sport": event.get("sport", ""), "scoring": r.get("scoring", ""),
        "points": [{"label": SM.label(p), "number": p["number"], "points": p["points"]} for p in pts],
    }


def _short_club(name: str) -> str:
    """«C.D. Ribera» → «Ribera»: lo que va en el marcador."""
    words = [w for w in (name or "").split() if not re.fullmatch(r"(?i)(c\.?d\.?|u\.?d\.?|s\.?d\.?|club|cf|"
                                                                  r"c\.?f\.?|a\.?d\.?)", w)]
    return " ".join(words) or name


def empty() -> dict:
    """Datos vacíos (un pack «escribo yo»): las mismas claves."""
    out = {k: "" for k in KEYS}
    out.update(crest_club=_crest("", ""), crest_rival=_crest("", ""), colors=[], scorers_us=[], scorers_them=[],
               lineup=[], formation=[], table=[], points=[])
    return out
