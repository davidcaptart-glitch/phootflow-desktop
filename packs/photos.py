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


def _analysis(wd: str) -> dict[str, dict]:
    try:
        with open(os.path.join(wd, "analisis.json"), encoding="utf-8") as f:
            rows = json.load(f)
    except (OSError, ValueError):
        return {}
    return {n: (r or {}).get("data") or {} for n, r in rows.items() if isinstance(r, dict)}


def _frame(data: dict) -> dict | None:
    """Lo que el recorte inteligente necesita de una foto (lo guarda el análisis de EVENTS): proporción, caras,
    personas y pelota, y el mapa de lo que destaca. Sin proporción, nada."""
    if not data.get("aspect"):
        return None
    return {"aspect": float(data["aspect"]), "faces": data.get("face_boxes") or [],
            "objects": data.get("objects") or [], "sal": data.get("sal") or ""}


SOFT = 0.6          # por debajo de esta parte de la nitidez mediana de la sesión, la foto se ve blanda


def soft_photos(an: dict[str, dict]) -> set[str]:
    """Las fotos blandas de una sesión con la nitidez que mide EVENTS (la de la cara si la hay, comparada con las
    demás caras; si no, la de la foto). Con menos de 5 fotos medidas, ninguna."""
    out = set()
    for key in ("face_sharp", "sharp"):
        vals = {n: float(v.get(key) or 0) for n, v in an.items() if float(v.get(key) or 0) > 0}
        if len(vals) < 5:
            continue
        med = sorted(vals.values())[len(vals) // 2]
        for n, v in vals.items():
            if key == "sharp" and float(an[n].get("face_sharp") or 0) > 0:
                continue                         # con cara, manda la cara
            if v < SOFT * med:
                out.add(n)
    return out


def keep_frames(pack: dict, all_rows: list[dict]) -> None:
    """Guarda en el pack el encuadre de las fotos que usa (solo de esas: el pintor no vuelve a leer EVENTS) y cuáles
    de ellas están blandas (`soft`)."""
    used = {p for v in pack.get("photos", {}).values() for p in v}
    pack["soft"] = sorted({p for p in pack.get("soft", []) if p in used} |
                          {r["path"] for r in all_rows if r["path"] in used and r.get("soft")})
    old = pack.get("frames", {})
    pack["frames"] = {p: f for p, f in old.items() if p in used}
    pack["frames"].update({r["path"]: r["frame"] for r in all_rows if r["path"] in used and r.get("frame")})


def focus(frame: dict | None, hole_aspect: float, scene: str = "Deporte") -> tuple[float, float] | None:
    """Dónde mirar al llenar un hueco de esa proporción con la foto (fx, fy de GRAPHICS, 0..1): el recorte
    inteligente de EVENTS (`smartcrop.plan`), que no parte a nadie y deja aire a la cara. None = sin datos."""
    if not frame or not frame.get("aspect"):
        return None
    try:
        import smartcrop as SC
        crops, _s, _b, _w = SC.plan(frame["aspect"], frame["faces"], frame["objects"],
                                    SC.decode_map(frame["sal"]) if frame.get("sal") else None, scene,
                                    {"hueco": (hole_aspect, 1.0)})
        c = crops.get("hueco")
    except Exception:  # noqa: BLE001 - sin el recorte inteligente, el encuadre de siempre
        return None
    if not c:
        return None
    A = frame["aspect"]
    if hole_aspect >= A:              # el hueco es más ancho: se ve todo el ancho, se elige la altura
        vh = A / hole_aspect
        cy = (c[1] + c[3]) / 2
        return 0.5, min(1.0, max(0.0, (cy - vh / 2) / max(1e-6, 1 - vh)))
    vw = hole_aspect / A
    cx = (c[0] + c[2]) / 2
    return min(1.0, max(0.0, (cx - vw / 2) / max(1e-6, 1 - vw))), 0.5


def rows(doc: dict, event: dict) -> list[dict]:
    """Todas las fotos del evento: {path, thumb, name, score, keep, people: [ids], ok, why: ""|blocked|unconfirmed|
    discarded, who: nombre de quien bloquea}. En el orden de GRAPHICS."""
    out = []
    for s in event.get("sessions", []):
        folder = s.get("folder", "")
        wds = GM.work_dirs(folder) if os.path.isdir(folder) else []
        out_dir = os.path.dirname(wds[0]) if wds else (s.get("out") or folder)
        assign = SA.load(out_dir, doc.get("id", ""), event.get("id", ""))
        an = _analysis(wds[0]) if wds else {}
        faces = {n: int(v.get("faces") or 0) for n, v in an.items()}
        soft = soft_photos(an)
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
            fr = None if ph.get("edited") else _frame(an.get(name, {}))
            out.append(dict(ph, people=conf, ok=not why, why=why, who=who, frame=fr, soft=name in soft))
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
