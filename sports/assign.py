"""Asignaciones foto ↔ deportista o equipo de SPORTS STUDIO (sin Qt).

Se guardan **junto a la sesión de Events** (`<salida>/.phootflow/sports.json`), para que viajen con ella, y no en el
archivo del club. Una sesión es de un solo evento (`model.link_session`), así que el archivo dice de qué club y evento
es; si se abre desde otro club, no se mezcla (`load(..., club=)` lo ignora).

Cada asignación: `{id, photo, kind: athlete|team, ref, source, score, state, by, when, note}`.

- `source`: `manual` (siempre gana), `bib` (dorsal leído + plantilla), `kit` (color de equipación), `context`,
  `face` (solo si el club lo tiene encendido, fase posterior).
- `state`: `suggested` → `confirmed` o `rejected` **solo con una acción** (`confirm`, `reject`, `set_manual`).
  Volver a clasificar nunca confirma nada, ni resucita lo rechazado («No es X» manda, como en Personas), ni toca lo
  confirmado; solo actualiza la confianza de lo que sigue sugerido o quita lo sugerido que ya no sale.

Además `photos[nombre]` guarda lo que se midió de cada foto (disciplina, secuencia, colores de equipación, dorsales
leídos y la firma del análisis), para no repetirlo si la foto no cambió.
"""
from __future__ import annotations

import json
import os
import re
import time
import uuid

FILE = "sports.json"
VERSION = 1
KINDS = ("athlete", "team")
SOURCES = {"manual": "A mano", "bib": "Dorsal", "kit": "Equipación", "context": "Contexto", "face": "Cara"}
STATES = {"suggested": "Sugerida", "confirmed": "Confirmada", "rejected": "Rechazada"}
RIVAL = "rival"          # ref del equipo rival del evento (no es un equipo del club)


def path_of(out_dir: str) -> str:
    return os.path.join(out_dir, ".phootflow", FILE)


def empty(club: str = "", event: str = "") -> dict:
    return {"format": "phootflow-sports-assign", "version": VERSION, "club": club, "event": event,
            "classified": 0.0, "photos": {}, "assign": []}


def _clean_assign(a) -> dict | None:
    if not isinstance(a, dict) or a.get("kind") not in KINDS or not a.get("photo") or not a.get("ref"):
        return None
    try:
        score = max(0.0, min(1.0, float(a.get("score", 0.0))))
    except (TypeError, ValueError):
        score = 0.0
    out = dict(a)
    out.update({"id": str(a.get("id") or "a" + uuid.uuid4().hex[:10]), "photo": str(a["photo"]),
                "ref": str(a["ref"]), "source": a.get("source") if a.get("source") in SOURCES else "manual",
                "score": score, "state": a.get("state") if a.get("state") in STATES else "suggested",
                "by": str(a.get("by") or ""), "when": float(a.get("when") or 0.0), "note": str(a.get("note") or "")})
    return out


def normalize(d) -> dict:
    """Sanea lo leído de disco. Conserva las claves que no conoce."""
    if not isinstance(d, dict):
        return empty()
    out = dict(d)
    out["format"], out["version"] = "phootflow-sports-assign", VERSION
    out["club"], out["event"] = str(d.get("club") or ""), str(d.get("event") or "")
    out["classified"] = float(d.get("classified") or 0.0)
    out["photos"] = {str(k): v for k, v in (d.get("photos") or {}).items() if isinstance(v, dict)}
    seen, rows = set(), []
    for a in d.get("assign") or []:
        a = _clean_assign(a)
        if a and a["id"] not in seen:
            seen.add(a["id"])
            rows.append(a)
    out["assign"] = rows
    return out


def _read(path: str) -> dict | None:
    try:
        with open(path, encoding="utf-8") as fh:
            return normalize(json.load(fh))
    except (OSError, ValueError, TypeError):
        return None


def _mine(d: dict, club: str, event: str) -> bool:
    return not (club and d["club"] and d["club"] != club) and not (event and d["event"] and d["event"] != event)


def _aside(out_dir: str, club: str, event: str) -> str:
    """Donde queda lo de otro partido cuando la carpeta se enlaza en uno distinto: si vuelve al suyo, sigue ahí."""
    return os.path.join(out_dir, ".phootflow", re.sub(r"[^A-Za-z0-9_-]", "", f"sports-{club}-{event}") + ".json")


def owner(out_dir: str) -> tuple[str, str]:
    """(club, evento) del que es lo clasificado en esa carpeta; vacíos si no hay nada."""
    d = _read(path_of(out_dir))
    return (d["club"], d["event"]) if d else ("", "")


def load(out_dir: str, club: str = "", event: str = "") -> dict:
    """Lo guardado de la sesión. Si es de otro club o de otro evento, se empieza en blanco (no se mezcla); el archivo
    de disco no se toca hasta `save`."""
    d = _read(path_of(out_dir))
    if d is None or not _mine(d, club, event):
        d = _read(_aside(out_dir, club, event)) if d is not None and club and event else None
        if d is None or not _mine(d, club, event):
            return empty(club, event)
    d["club"], d["event"] = d["club"] or club, d["event"] or event
    return d


def _keep_other(out_dir: str, d: dict) -> None:
    """Antes de escribir encima: un archivo dañado o de otro partido se aparta, no se pierde. De lo apartado se quitan las
    propuestas por la cara (nadie las repasaría al retirar un permiso)."""
    p = path_of(out_dir)
    if not os.path.isfile(p):
        return
    old = _read(p)
    if old is None:
        os.replace(p, os.path.join(out_dir, ".phootflow", f"sports.dañado-{time.strftime('%Y%m%d-%H%M%S')}.json"))
    elif old["club"] and old["event"] and not _mine(old, d.get("club", ""), d.get("event", "")):
        old["assign"] = [dict({k: v for k, v in a.items() if k not in ("face", "face_note")},
                              **({"source": "manual", "note": ""} if a["source"] == "face" else {}))
                         for a in old["assign"] if not (a["source"] == "face" and a["state"] == "suggested")]
        aside = _aside(out_dir, old["club"], old["event"])
        with open(aside + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(old, fh, ensure_ascii=False)
        os.replace(aside + ".tmp", aside)


def save(out_dir: str, d: dict) -> str:
    if not os.path.isdir(out_dir) and not os.path.isdir(os.path.dirname(out_dir)):
        raise FileNotFoundError(f"No se encuentra la carpeta de las fotos: {os.path.dirname(out_dir)}")   # movida
    p = path_of(out_dir)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    _keep_other(out_dir, d)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(normalize(d), fh, ensure_ascii=False)
    os.replace(tmp, p)
    return p


# ------------------------------------------------------------------ consultas
def find(d: dict, photo: str, kind: str, ref: str) -> dict | None:
    return next((a for a in d["assign"] if a["photo"] == photo and a["kind"] == kind and a["ref"] == ref), None)


def get(d: dict, aid: str) -> dict | None:
    return next((a for a in d["assign"] if a["id"] == aid), None)


def for_photo(d: dict, photo: str, states=("suggested", "confirmed")) -> list[dict]:
    return [a for a in d["assign"] if a["photo"] == photo and a["state"] in states]


def photos_of(d: dict, kind: str, ref: str, states=("confirmed",)) -> list[str]:
    return sorted({a["photo"] for a in d["assign"] if a["kind"] == kind and a["ref"] == ref and a["state"] in states})


def counts(d: dict) -> dict:
    out = {s: 0 for s in STATES}
    for a in d["assign"]:
        out[a["state"]] += 1
    return out


# ------------------------------------------------------------------ sugerir (la máquina) y decidir (la persona)
def suggest(d: dict, photo: str, kind: str, ref: str, source: str, score: float, note: str = "") -> dict | None:
    """Añade o actualiza una sugerencia. Nunca confirma, nunca toca lo confirmado ni lo rechazado. Devuelve la
    asignación (o None si estaba rechazada o confirmada)."""
    if kind not in KINDS or source not in SOURCES or source == "manual":
        raise ValueError("Una sugerencia necesita un tipo y un origen automático.")
    a = find(d, photo, kind, ref)
    score = max(0.0, min(1.0, float(score)))
    if a is None:
        a = _clean_assign({"photo": photo, "kind": kind, "ref": ref, "source": source, "score": score,
                           "state": "suggested", "when": time.time(), "note": note})
        d["assign"].append(a)
        return a
    if a["state"] != "suggested":
        return None
    if score >= a["score"] or a["source"] == source:   # la mejor razón se queda
        a.update(source=source, score=score, note=note or a["note"], when=time.time())
    return a


def drop_stale(d: dict, photo: str, keep: set) -> int:
    """Quita de la foto las sugerencias automáticas que ya no salen (`keep` = {(kind, ref)} de esta pasada). Lo
    confirmado y lo rechazado se quedan."""
    before = len(d["assign"])
    d["assign"] = [a for a in d["assign"] if not (a["photo"] == photo and a["state"] == "suggested"
                                                  and (a["kind"], a["ref"]) not in keep)]
    return before - len(d["assign"])


def _decide(d: dict, aid: str, state: str, by: str) -> dict:
    a = get(d, aid)
    if a is None:
        raise KeyError(aid)
    a.update(state=state, by=by or "usuario", when=time.time())
    return a


def confirm(d: dict, aid: str, by: str = "") -> dict:
    return _decide(d, aid, "confirmed", by)


def reject(d: dict, aid: str, by: str = "") -> dict:
    return _decide(d, aid, "rejected", by)


def reopen(d: dict, aid: str) -> dict:
    """Deshace una decisión: vuelve a sugerida (las manuales se quitan)."""
    a = get(d, aid)
    if a is None:
        raise KeyError(aid)
    if a["source"] == "manual":
        d["assign"].remove(a)
    else:
        a.update(state="suggested", by="", when=time.time())
    return a


def confirm_many(d: dict, ids, by: str = "") -> int:
    n = 0
    for aid in ids:
        a = get(d, aid)
        if a is not None and a["state"] == "suggested":
            confirm(d, aid, by)
            n += 1
    return n


def reject_many(d: dict, ids, by: str = "") -> int:
    n = 0
    for aid in ids:
        a = get(d, aid)
        if a is not None and a["state"] != "rejected":
            reject(d, aid, by)
            n += 1
    return n


def set_manual(d: dict, photo: str, kind: str, ref: str, by: str = "") -> dict:
    """La persona dice «esta foto es de X»: confirmada y con origen manual (manda sobre todo)."""
    if kind not in KINDS or not ref:
        raise ValueError("Falta a quién se asigna.")
    a = find(d, photo, kind, ref)
    if a is None:
        a = _clean_assign({"photo": photo, "kind": kind, "ref": ref, "source": "manual", "score": 1.0})
        d["assign"].append(a)
    a.update(source="manual", score=1.0, state="confirmed", by=by or "usuario", when=time.time())
    return a
