"""Fotos para las piezas de un pack de partido (sin Qt): propuestas, cambiables y con permisos.

Salen de las sesiones de EVENTS del evento, ordenadas como en GRAPHICS («Diseñar con las fotos de la sesión»,
`graphics_magic.session_photos`: nitidez, ojos, caras; descartadas al final; ráfagas detrás de la mejor). Quién sale en
cada foto lo dice SPORTS (`sports.assign`, solo lo **confirmado**). Reglas:

- Una foto con alguien que no puede publicarse (`sports.match.photo_ok`) **no se propone** («Sale Nieto, y no se puede
  publicar su imagen»): `blocked`.
- Una foto con caras y nadie confirmado, o con sugerencias sin confirmar, tampoco: `unconfirmed` («No se proponen hasta
  que lo confirmes en SPORTS»).
- Las descartadas en EVENTS no se proponen.
- El usuario puede elegir cualquier otra foto a mano (también del disco): eso es cosa suya.
"""
from __future__ import annotations

import json
import os

import graphics_magic as GM
import sports.assign as SA
import sports.match as SM

ROLES = {"previa": 1, "resultado": 1, "mvp": 1, "resumen": 4}


def _faces(wd: str) -> dict[str, int]:
    try:
        with open(os.path.join(wd, "analisis.json"), encoding="utf-8") as f:
            rows = json.load(f)
    except (OSError, ValueError):
        return {}
    return {n: int(((r or {}).get("data") or {}).get("faces") or 0) for n, r in rows.items()}


def rows(doc: dict, event: dict) -> list[dict]:
    """Todas las fotos del evento: {path, thumb, name, score, keep, people: [ids], ok, why: ""|blocked|unconfirmed|
    discarded, who: nombre de quien bloquea}. En el orden de GRAPHICS."""
    out = []
    for s in event.get("sessions", []):
        folder = s.get("folder", "")
        wds = GM.work_dirs(folder) if os.path.isdir(folder) else []
        out_dir = os.path.dirname(wds[0]) if wds else (s.get("out") or folder)
        assign = SA.load(out_dir, doc.get("id", ""), event.get("id", ""))
        faces = _faces(wds[0]) if wds else {}
        for ph in GM.session_photos(folder):
            name = ph["name"]
            conf = [a["ref"] for a in SA.for_photo(assign, name, ("confirmed",)) if a["kind"] == "athlete"]
            sugg = [a for a in SA.for_photo(assign, name, ("suggested",)) if a["kind"] == "athlete"]
            why, who = "", ""
            bad = [r for r in conf if not SM.photo_ok(doc, r)]
            if not ph.get("keep", True):
                why = "discarded"
            elif bad:
                a = SM.athlete(doc, bad[0])
                why, who = "blocked", (a or {}).get("name", "")
            elif sugg or (faces.get(name, 0) and not conf):
                why = "unconfirmed"
            out.append(dict(ph, people=conf, ok=not why, why=why, who=who))
    return out


def summary(all_rows: list[dict]) -> dict:
    """Las cuentas de la lámina: {"total", "ok", "blocked", "unconfirmed", "blocked_names": [...]}."""
    b = [r for r in all_rows if r["why"] == "blocked"]
    return {"total": len(all_rows), "ok": sum(r["ok"] for r in all_rows), "blocked": len(b),
            "unconfirmed": sum(r["why"] == "unconfirmed" for r in all_rows),
            "blocked_names": sorted({r["who"] for r in b if r["who"]})}


def propose(doc: dict, event: dict, all_rows: list[dict] | None = None) -> dict[str, list[str]]:
    """Una propuesta por pieza, sin repetir foto: previa y resultado las mejores; mejor jugador, la mejor en la que
    está confirmado; resumen, cuatro más. Solo fotos `ok`. Puede quedar vacía (la pieza sale con el hueco)."""
    all_rows = rows(doc, event) if all_rows is None else all_rows
    good = [r for r in all_rows if r["ok"]]
    used: set[str] = set()

    def take(n: int, pred=lambda r: True) -> list[str]:
        got = []
        for r in good:
            if r["path"] not in used and pred(r):
                got.append(r["path"])
                used.add(r["path"])
                if len(got) == n:
                    break
        return got
    mvp = SM.match_of(event).get("mvp")
    out = {"mvp": take(1, lambda r: mvp and mvp in r["people"]) if mvp else []}
    out["previa"] = take(1, lambda r: bool(r["people"])) or take(1)
    out["resultado"] = take(1)
    out["resumen"] = take(4)
    if not out["mvp"] and not mvp:
        out["mvp"] = []
    return out


def why_text(r: dict) -> str:
    return {"blocked": f"Sale {r['who'] or 'alguien'} y no se puede publicar su imagen.",
            "unconfirmed": "Sin confirmar quién sale. Confírmalo en SPORTS.",
            "discarded": "Descartada en EVENTS.", "": ""}[r["why"]]
