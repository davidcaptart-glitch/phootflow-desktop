"""Clasificar las fotos de un evento de SPORTS STUDIO (sin Qt).

Trabaja **sobre lo que ya dejó el análisis de Events** (`<salida>/.phootflow/analisis.json`: personas de YOLOX, hora,
dHash, vista previa) sin volver a revelar los RAW ni tocar nada de Events, y deja el resultado en `sports.json`
junto a la sesión (`sports.assign`):

- **Disciplina por foto** con la IA de escena (CLIP, `scene_ai`) y los textos de `assets/sports/disciplinas_*`
  (`tools/crear_embeddings_disciplinas.py`). Solo informa: marca las que parecen de otro deporte.
- **Equipo por la equipación** (`sports.kits`): color del torso de cada persona contra los colores de los equipos
  del evento y del rival. Sugerencia de equipo por foto.
- **Dorsales** (`sports.bibs`, proveedor de `ai_core.ocr`): número leído + plantilla → sugerencia de deportista.
  Sin proveedor, no se intenta.
- **Secuencias de acción**: disparos seguidos (≤ `SEQ_GAP` s) del mismo encuadre o con el sujeto moviéndose.

Caras: solo si se pasa `faces` (`sports.faces.matcher`, con el permiso de cada deportista y los dos interruptores);
si no, no mira caras. Todo es sugerencia; confirmar es cosa de la persona. Una foto cuya firma de análisis
no cambió no se vuelve a medir (salvo `force`), pero sí se recalculan sus sugerencias (por si cambió la plantilla).
"""
from __future__ import annotations

import json
import os
import time

import cv2
import numpy as np

import sports.assign as SA
import sports.bibs as SB
import sports.kits as SK
import sports.model as SM

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DISC_EMB = os.path.join(HERE, "assets", "sports", "disciplinas_embeddings.npy")
SEQ_GAP = 2.0          # segundos entre disparos de una misma secuencia
SEQ_MIN = 3            # fotos para que cuente como secuencia de acción
DISC_MIN_P = 0.45      # probabilidad para decir «parece otro deporte»
TEAM_MIN = 0.25        # puntuación mínima de una persona para sugerir su equipo
BIB_MIN = 0.35


# ------------------------------------------------------------------ IA de disciplinas
def disciplines_available() -> bool:
    return os.path.isfile(DISC_EMB) and os.path.isfile(os.path.splitext(DISC_EMB)[0] + ".json")


def discipline_ai(cfg_models: str | None = None):
    """Clasificador de disciplinas, o None si falta el modelo de CLIP (lo descarga Events) o los textos."""
    if not disciplines_available():
        return None
    import scene_ai
    d = cfg_models or os.path.join(os.environ.get("APPDATA", ""), "PhootFlow", "modelos")
    model = os.path.join(d, scene_ai.MODEL_FILE)
    if not os.path.isfile(model):
        return None
    return scene_ai.SceneAI(model, DISC_EMB)


# ------------------------------------------------------------------ lo que dejó Events
def work_dir(session: dict) -> str:
    return os.path.join(SM.PS.out_dir(session), ".phootflow")


def analysis_rows(session: dict) -> dict:
    """{nombre: {"sig", "data"}} del análisis de Events (vacío si aún no se analizó)."""
    try:
        with open(os.path.join(work_dir(session), "analisis.json"), encoding="utf-8") as fh:
            rows = json.load(fh)
        return rows if isinstance(rows, dict) else {}
    except (OSError, ValueError):
        return {}


def kept_names(session: dict) -> set | None:
    """Fotos descartadas en la revisión de Events (None = sin revisión guardada)."""
    try:
        with open(os.path.join(work_dir(session), "revision.json"), encoding="utf-8") as fh:
            rows = json.load(fh)
    except (OSError, ValueError):
        return None
    return {k for k, r in rows.items() if k != "_meta" and isinstance(r, dict) and not r.get("keep", True)}


def load_image(session: dict, name: str, data: dict) -> np.ndarray | None:
    """Vista previa del análisis (ya girada) en RGB 0..1; si no está, la miniatura."""
    for p in (data.get("preview_path") or "", os.path.join(work_dir(session), name + ".thumb.jpg")):
        if p and os.path.isfile(p):
            buf = np.fromfile(p, np.uint8)                 # rutas con tildes en Windows
            bgr = cv2.imdecode(buf, cv2.IMREAD_COLOR)
            if bgr is not None:
                return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
    return None


# ------------------------------------------------------------------ plantilla del evento
def event_athletes(doc: dict, event: dict) -> list[dict]:
    """Deportistas activos de los equipos del evento (todos los activos si el evento no tiene equipos)."""
    act = [a for a in doc["athletes"] if a["active"]]
    if not event["teams"]:
        return act
    return [a for a in act if set(a["teams"]) & set(event["teams"])]


def palettes(doc: dict, event: dict) -> dict:
    """{ref: [Lab]} de los equipos del evento y del rival (`assign.RIVAL`)."""
    out = {}
    for tid in event["teams"]:
        t = SM.item(doc, "teams", tid)
        if t is not None:
            out[tid] = SK.parse_colors(t["colors"])
    if event.get("rival"):
        out[SA.RIVAL] = SK.parse_colors(event.get("rival_colors", ""))
    return out


def team_name(doc: dict, event: dict, ref: str) -> str:
    if ref == SA.RIVAL:
        return event.get("rival") or "Rival"
    t = SM.item(doc, "teams", ref)
    return t["name"] if t else "?"


def missing_colors(doc: dict, event: dict) -> list[str]:
    """Equipos del evento (y rival) sin colores que se entiendan: sin ellos no hay sugerencia por equipación."""
    return [team_name(doc, event, r) for r, p in palettes(doc, event).items() if not p]


# ------------------------------------------------------------------ medir una foto
def measure(rgb01: np.ndarray, data: dict, ai=None, reader=None) -> dict:
    """Lo que se mide de una foto (se guarda en `photos[nombre]`)."""
    m = {"discipline": [], "people": []}
    if ai is not None:
        try:
            sc = ai.scores(cv2.resize(rgb01, (224, 224), interpolation=cv2.INTER_AREA))
            best = max(sc, key=sc.get)
            m["discipline"] = [best, round(float(sc[best]), 3)]
        except Exception:
            pass
    for _, box in SK.persons(data.get("objects")):
        p = {"box": [round(v, 4) for v in box],
             "kit": [[[round(float(x), 2) for x in c], round(s, 3)] for c, s in SK.kit_colors(rgb01, box)]}
        if reader is not None:
            p["bibs"] = [[n, round(c, 3)] for n, c in SB.read_person(rgb01, box, reader)]
        m["people"].append(p)
    return m


def suggest_photo(d: dict, name: str, m: dict, pals: dict, athletes: list[dict]) -> set:
    """Sugerencias de una foto a partir de lo medido. Devuelve {(kind, ref)} sugeridos en esta pasada."""
    made = set()
    teams: dict[str, float] = {}
    for p in m.get("people", []):
        kit = [(np.array(c, np.float32), s) for c, s in p.get("kit", [])]
        ref, score, _ = SK.match(kit, pals)
        if ref and score >= TEAM_MIN:
            teams[ref] = max(teams.get(ref, 0.0), score)
        for num, conf in p.get("bibs", []):
            cands = SB.candidates(athletes, num, ref if ref != SA.RIVAL else "")
            if ref == SA.RIVAL:              # un dorsal del rival no es de nadie del club
                continue
            for a in cands:
                score_b = conf / len(cands)
                if score_b >= BIB_MIN:
                    SA.suggest(d, name, "athlete", a["id"], "bib", score_b, note=f"Dorsal {num}")
                    made.add(("athlete", a["id"]))
    for ref, score in teams.items():
        SA.suggest(d, name, "team", ref, "kit", score)
        made.add(("team", ref))
    return made


# ------------------------------------------------------------------ secuencias
def sequences(rows: dict) -> dict[str, int]:
    """{nombre: n.º de secuencia} de las fotos en secuencias de ≥ SEQ_MIN disparos seguidos."""
    import datetime as dt
    timed = []
    for name, r in rows.items():
        w = (r.get("data") or {}).get("when")
        try:
            timed.append((dt.datetime.fromisoformat(w).timestamp(), name))
        except (TypeError, ValueError):
            continue
    timed.sort()
    groups, cur, last = [], [], None
    for t, name in timed:
        if last is not None and t - last > SEQ_GAP:
            groups.append(cur)
            cur = []
        cur.append(name)
        last = t
    if cur:
        groups.append(cur)
    out, n = {}, 0
    for g in groups:
        if len(g) >= SEQ_MIN:
            n += 1
            for name in g:
                out[name] = n
    return out


# ------------------------------------------------------------------ la sesión entera
def classify_session(doc: dict, event: dict, session: dict, ai=None, reader=None, progress=None,
                     cancelled=lambda: False, force: bool = False, skip_discarded: bool = True, faces=None) -> dict:
    """Mide y sugiere en una sesión de Events del evento y lo guarda en su `sports.json`. Devuelve un resumen:
    {"photos", "measured", "skipped", "teams": {ref: n}, "athletes": n, "sequences", "other_sport": [nombres],
    "missing_colors", "bibs": bool, "cancelled"}."""
    out = SM.PS.out_dir(session)
    rows = analysis_rows(session)
    d = SA.load(out, club=doc["id"], event=event["id"])
    discarded = (kept_names(session) or set()) if skip_discarded else set()
    pals = palettes(doc, event)
    athletes = event_athletes(doc, event)
    sport = event.get("sport") or next((SM.item(doc, "teams", t)["sport"] for t in event["teams"]
                                        if SM.item(doc, "teams", t)), "")
    names = sorted(n for n in rows if n not in discarded)
    summary = {"photos": len(names), "measured": 0, "skipped": len(discarded & set(rows)), "teams": {},
               "athletes": 0, "sequences": 0, "other_sport": [], "missing_colors": missing_colors(doc, event),
               "bibs": reader is not None, "faces": faces is not None, "cancelled": False}
    for i, name in enumerate(names):
        if cancelled():
            summary["cancelled"] = True
            break
        r = rows[name]
        data = r.get("data") or {}
        prev = d["photos"].get(name) or {}
        fresh = (not force and prev.get("sig") == r.get("sig") and "people" in prev
                 and (prev.get("bibs") or reader is None) and (prev.get("discipline") or ai is None))
        img = None
        if not fresh or faces is not None:
            img = load_image(session, name, data)
        if not fresh:
            if img is not None:
                m = measure(img, data, ai, reader)
                m["sig"], m["bibs"] = r.get("sig"), reader is not None
                if not m["discipline"] and prev.get("discipline"):
                    m["discipline"] = prev["discipline"]
                d["photos"][name] = prev = m
                summary["measured"] += 1
        made = suggest_photo(d, name, prev, pals, athletes)
        by_face = faces.suggest(d, name, img) if faces is not None and img is not None else set()
        made |= by_face                                # las caras se miran y se olvidan: nada va a `photos`
        for a in d["assign"]:                          # lo que la cara reforzó y esta vez no
            if a["photo"] == name and "face" in a and ("athlete", a["ref"]) not in by_face:
                a.pop("face", None)
                a.pop("face_note", None)
        SA.drop_stale(d, name, made)
        disc = prev.get("discipline") or []
        if sport and disc and disc[0] != sport and disc[1] >= DISC_MIN_P:
            summary["other_sport"].append(name)
        if progress:
            progress(i + 1, len(names))
    seq = sequences({n: rows[n] for n in names})
    for name in names:
        if name in d["photos"]:
            d["photos"][name]["seq"] = seq.get(name, 0)
    summary["sequences"] = len(set(seq.values()))
    live = [a for a in d["assign"] if a["state"] != "rejected"]
    for a in live:
        if a["kind"] == "team":
            summary["teams"][a["ref"]] = summary["teams"].get(a["ref"], 0) + 1
    summary["athletes"] = len({a["photo"] for a in live if a["kind"] == "athlete"})
    d["classified"] = time.time()
    SA.save(out, d)
    return summary


def event_summary(doc: dict, event: dict) -> dict:
    """Estado de la clasificación del evento leyendo los `sports.json` de sus sesiones (sin medir nada)."""
    tot = {"sessions": 0, "classified": 0, "suggested": 0, "confirmed": 0, "rejected": 0}
    for s in event["sessions"]:
        tot["sessions"] += 1
        d = SA.load(SM.PS.out_dir(s), club=doc["id"], event=event["id"])
        if d["classified"]:
            tot["classified"] += 1
        for k, v in SA.counts(d).items():
            tot[k] += v
    return tot
