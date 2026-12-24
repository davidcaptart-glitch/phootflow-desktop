"""Photo Finder de SPORTS STUDIO (sin Qt): las fotos de un deportista o de un equipo en todos los eventos del club.

Lee las asignaciones de cada sesión (`sports.assign`, el `sports.json` junto a la sesión) sin medir nada: lo que
encuentra es lo que dejó «Clasificar» más lo decidido a mano. Encima:

- `decide`: confirmar, rechazar («No es X») o deshacer desde el buscador; se guarda en la sesión.
- `assign_photo`: «esta foto es de…» aunque nadie la sugiriera.
- `export_athlete`: copia los JPG de entrega ya revelados por Events (`Entrega/Color` y `Blanco y negro`) a una
  carpeta del deportista, por evento. **Solo lo confirmado** y solo si su consentimiento de imagen lo permite
  (`consent_ok(image)`; en un menor, constando quién firma). Copia: nunca mueve ni borra, no pisa una copia igual y
  no revela nada (lo no exportado en Events se cuenta como «falta»). Compartir y galerías son de la fase 5.
"""
from __future__ import annotations

import json
import os
import re
import shutil
from dataclasses import dataclass, field

import sports.assign as SA
import sports.model as SM
from workspaces import photo_sessions as PS

DELIVERY_DIR, COLOR_DIR, BW_DIR = "Entrega", "Color", "Blanco y negro"   # los de engine (sin importarlo)


@dataclass
class Hit:
    event: dict
    session: dict
    photo: str
    assigns: list = field(default_factory=list)    # asignaciones que la traen
    via_team: bool = False                         # solo por ser del equipo del deportista

    @property
    def state(self) -> str:
        """La más fuerte: confirmed > suggested > rejected."""
        states = {a["state"] for a in self.assigns}
        return next((s for s in ("confirmed", "suggested", "rejected") if s in states), "suggested")

    @property
    def score(self) -> float:
        return max((a["score"] for a in self.assigns), default=0.0)

    @property
    def key(self) -> tuple:
        return self.session["id"], self.photo

    def thumb(self) -> str:
        return os.path.join(PS.out_dir(self.session), ".phootflow", self.photo + ".thumb.jpg")


def _load(doc: dict, e: dict, s: dict) -> dict:
    return SA.load(PS.out_dir(s), club=doc["id"], event=e["id"])


def sessions(doc: dict, season: str | None = "", event: str = ""):
    """(evento, sesión) del club; `season` "" = todas, None = la actual."""
    for e in SM.events_in(doc, season):
        if event and e["id"] != event:
            continue
        for s in e["sessions"]:
            yield e, s


def find(doc: dict, athlete: str = "", team: str = "", states=("confirmed", "suggested"), season: str | None = "",
         event: str = "", with_team: bool = False) -> list[Hit]:
    """Fotos de un deportista (`athlete`) o de un equipo (`team`, también `assign.RIVAL` dentro de un evento).
    `with_team`: añade las fotos confirmadas de su equipo en los eventos de ese equipo (marcadas `via_team`).
    Ordenadas por fecha del evento y nombre de la foto."""
    if not athlete and not team:
        return []
    a = SM.item(doc, "athletes", athlete) if athlete else None
    my_teams = set(a["teams"]) if a else set()
    out: dict = {}
    for e, s in sessions(doc, season, event):
        d = _load(doc, e, s)
        for x in d["assign"]:
            if x["state"] not in states:
                continue
            mine = (athlete and x["kind"] == "athlete" and x["ref"] == athlete) or \
                   (team and x["kind"] == "team" and x["ref"] == team)
            by_team = (with_team and athlete and x["kind"] == "team" and x["ref"] in my_teams
                       and x["state"] == "confirmed" and x["ref"] in e["teams"])
            if not (mine or by_team):
                continue
            h = out.setdefault((s["id"], x["photo"]), Hit(e, s, x["photo"], via_team=True))
            if mine:
                h.via_team = False
                h.assigns.append(x)
            elif h.via_team:
                h.assigns.append(x)
        # lo rechazado para el deportista no entra por la puerta del equipo
        if athlete:
            for x in d["assign"]:
                if x["kind"] == "athlete" and x["ref"] == athlete and x["state"] == "rejected" \
                        and "rejected" not in states:
                    out.pop((s["id"], x["photo"]), None)
    return sorted(out.values(), key=lambda h: (h.event["date"] or "9999", h.event["time"], h.photo))


def summary(hits: list[Hit]) -> dict:
    out = {"photos": len(hits), "confirmed": 0, "suggested": 0, "rejected": 0, "team": 0, "events": 0}
    for h in hits:
        if h.via_team:
            out["team"] += 1
        else:
            out[h.state] += 1
    out["events"] = len({h.event["id"] for h in hits})
    return out


def clubs(cfg: str, current: dict | None = None) -> list[dict]:
    """Los clubes guardados (el abierto, con lo que aún no se ha guardado). Para verlos juntos en **solo lectura**:
    cada uno sigue en su `.pfsports` y nada se mezcla."""
    import sports.store as SS
    out = []
    for p in SS.STORE.list_projects(cfg):
        if current is not None and p["id"] == current["id"]:
            out.append(current)
            continue
        try:
            out.append(SS.STORE.load(cfg, p["id"]))
        except (OSError, ValueError):
            continue
    if current is not None and all(d["id"] != current["id"] for d in out):
        out.insert(0, current)
    return out


def counts_by_athlete(doc: dict, season: str | None = "") -> dict[str, dict]:
    """{id de deportista: {"confirmed": n, "suggested": n}} en todo el club (para la lista del buscador)."""
    out: dict = {}
    for e, s in sessions(doc, season):
        for x in _load(doc, e, s)["assign"]:
            if x["kind"] == "athlete" and x["state"] in ("confirmed", "suggested"):
                c = out.setdefault(x["ref"], {"confirmed": 0, "suggested": 0})
                c[x["state"]] += 1
    return out


# ------------------------------------------------------------------ decidir desde el buscador
def _event_session(doc: dict, sid: str) -> tuple[dict, dict]:
    for e in doc["events"]:
        for s in e["sessions"]:
            if s["id"] == sid:
                return e, s
    raise KeyError(sid)


def decide(doc: dict, hit: Hit, state: str, athlete: str = "", team: str = "") -> int:
    """Confirma, rechaza o deshace (state = confirmed / rejected / suggested) lo que une la foto con el deportista
    o el equipo buscado. Una foto que llegó «por el equipo» se confirma o rechaza para el deportista a mano.
    Devuelve cuántas asignaciones cambió."""
    e, s = _event_session(doc, hit.session["id"])
    d = _load(doc, e, s)
    kind, ref = ("athlete", athlete) if athlete else ("team", team)
    a = SA.find(d, hit.photo, kind, ref)
    n = 0
    if a is None:
        if state == "confirmed":
            SA.set_manual(d, hit.photo, kind, ref)
            n = 1
        elif state == "rejected":
            a = SA._clean_assign({"photo": hit.photo, "kind": kind, "ref": ref, "source": "manual", "score": 0.0})
            d["assign"].append(a)
            SA.reject(d, a["id"])
            n = 1
    elif state == "confirmed" and a["state"] != "confirmed":
        SA.confirm(d, a["id"])
        n = 1
    elif state == "rejected" and a["state"] != "rejected":
        SA.reject(d, a["id"])
        n = 1
    elif state == "suggested" and (a["state"] != "suggested" or a["source"] == "manual"):
        SA.reopen(d, a["id"])
        n = 1
    if n:
        SA.save(PS.out_dir(s), d)
    return n


def assign_photo(doc: dict, sid: str, photo: str, kind: str, ref: str) -> None:
    e, s = _event_session(doc, sid)
    d = _load(doc, e, s)
    SA.set_manual(d, photo, kind, ref)
    SA.save(PS.out_dir(s), d)


# ------------------------------------------------------------------ copiar las fotos de un deportista
def folder_name(text: str) -> str:
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "", str(text)).strip(" .") or "Sin nombre"


def _analysis_names(session: dict) -> dict:
    """{archivo: nombre de la foto en Events} del análisis de la sesión."""
    try:
        with open(os.path.join(PS.out_dir(session), ".phootflow", "analisis.json"), encoding="utf-8") as fh:
            rows = json.load(fh)
    except (OSError, ValueError):
        return {}
    if not isinstance(rows, dict):
        return {}
    return {k: r["data"]["name"] for k, r in rows.items()
            if isinstance(r, dict) and isinstance(r.get("data"), dict) and r["data"].get("name")}


def delivery_files(hit: Hit, names: dict | None = None) -> list[tuple[str, bool]]:
    """JPG de entrega de la foto que ya exportó Events: [(ruta, es B/N)]. Se busca por el nombre de la foto en el
    análisis (`ph.name`): con dos cámaras y el mismo archivo (DSC0001.ARW y .NEF) son «DSC0001_ARW» y
    «DSC0001_NEF», nunca el nombre sin extensión. `names` = `_analysis_names` ya leído (para muchas fotos)."""
    if names is None:
        names = _analysis_names(hit.session)
    stem = names.get(hit.photo) or os.path.splitext(hit.photo)[0]
    out_dir = PS.out_dir(hit.session)
    out = []
    for bw in (False, True):
        p = os.path.join(out_dir, DELIVERY_DIR, BW_DIR if bw else COLOR_DIR, stem + ".jpg")
        if os.path.isfile(p):
            out.append((p, bw))
    return out


def can_export(athlete: dict) -> tuple[bool, str]:
    if SM.consent_ok(athlete, "image"):
        return True, ""
    st = SM.consent_state(athlete)
    return False, f"{athlete['name']}: {SM.CONSENT_TEXT[st].lower()}. Sin permiso de imagen no se le entregan fotos."


# Carpetas al copiar, en este orden; se eligen cuáles se usan (`parts`). Por defecto, deportista / partido.
PARTS = {"club": "Club", "category": "Categoría", "athlete": "Deportista", "event": "Partido"}
DEFAULT_PARTS = ("athlete", "event")


def event_label(doc: dict, e: dict) -> str:
    return " ".join(x for x in (e["date"], SM.event_title(doc, e)) if x)


def category_of(doc: dict, a: dict | None, e: dict) -> str:
    """Categoría (nombre) del equipo que jugó ese evento en esa temporada: el del deportista si está, si no el
    primero del evento. «» si el equipo no tiene categoría."""
    import sports.catalog as SCAT
    teams = [SM.item(doc, "teams", t) for t in e["teams"]]
    teams = [t for t in teams if t]
    mine = [t for t in teams if a and t["id"] in a["teams"]] or teams
    cat = mine[0]["category"] if mine else ""
    return SCAT.categories().get(cat, "") if cat else ""


def team_of(doc: dict, a: dict | None, e: dict) -> str:
    teams = [SM.item(doc, "teams", t) for t in e["teams"]]
    mine = [t for t in teams if t and a and t["id"] in a["teams"]] or [t for t in teams if t]
    return mine[0]["name"] if mine else ""


GROUP_BY = {"event": "Partido", "category": "Categoría", "team": "Equipo"}


def group_hits(doc: dict, a: dict | None, hits: list[Hit], by: str = "event") -> list[tuple[str, list[Hit]]]:
    """Las fotos por partido (como la lámina), por categoría o por equipo, en el orden de los eventos."""
    out: dict[str, list] = {}
    for h in hits:
        k = event_label(doc, h.event) if by == "event" else \
            (category_of(doc, a, h.event) or "Sin categoría") if by == "category" else \
            (team_of(doc, a, h.event) or "Sin equipo")
        out.setdefault(k, []).append(h)
    return list(out.items())


def consent_phrase(a: dict) -> str:
    """La frase de permiso de la ficha y de la copia (la misma que dice `can_export`)."""
    st = SM.consent_state(a)
    by = a["consent"]["by"]
    txt = SM.CONSENT_TEXT[st]
    return txt + (f". Firma: {by}" if by and st != "tutor" else "")


def export_plan(doc: dict, athlete_id: str, hits: list[Hit], dest: str, parts=DEFAULT_PARTS) -> dict:
    """Lo que haría `export_athlete` sin copiar nada: {"jobs": [(origen, destino)], "missing": [Hit sin exportar
    en Events], "pending": n por confirmar (no van), "folder"}."""
    a = SM.item(doc, "athletes", athlete_id)
    if a is None:
        raise KeyError(athlete_id)
    jobs, missing, names = [], [], {}
    pending = sum(1 for h in hits if not h.via_team and h.state == "suggested")
    for h in hits:
        if h.via_team or h.state != "confirmed":
            continue
        sid = h.session["id"]
        if sid not in names:
            names[sid] = _analysis_names(h.session)
        files = delivery_files(h, names[sid])
        if not files:
            missing.append(h)
            continue
        bits = {"club": doc["name"], "category": category_of(doc, a, h.event) or "Sin categoría",
                "athlete": a["name"], "event": event_label(doc, h.event)}
        sub = [folder_name(bits[p]) for p in PARTS if p in parts]
        for src, bw in files:
            jobs.append((src, os.path.join(dest, *sub, *([BW_DIR] if bw else []), os.path.basename(src))))
    prefix = []                     # lo que es igual para todas: la carpeta que se abre al acabar
    for p in PARTS:
        if p not in parts:
            continue
        if p == "club":
            prefix.append(folder_name(doc["name"]))
        elif p == "athlete" and "category" not in parts:
            prefix.append(folder_name(a["name"]))
        else:
            break
    folder = os.path.join(dest, *prefix)
    return {"jobs": jobs, "missing": missing, "pending": pending, "folder": folder}


def export_athlete(doc: dict, athlete_id: str, hits: list[Hit], dest: str, progress=None,
                   parts=DEFAULT_PARTS) -> dict:
    """Copia los JPG de entrega de las fotos **confirmadas** a `<dest>/<carpetas de parts>/` (por defecto
    `<deportista>/<fecha evento>/`). Devuelve {"copied", "same", "missing", "missing_names", "folder"}. Lanza
    ValueError sin permiso de imagen."""
    a = SM.item(doc, "athletes", athlete_id)
    if a is None:
        raise KeyError(athlete_id)
    ok, why = can_export(a)
    if not ok:
        raise ValueError(why)
    plan = export_plan(doc, athlete_id, hits, dest, parts)
    jobs, base = plan["jobs"], plan["folder"]
    rep = {"copied": 0, "same": 0, "missing": len(plan["missing"]), "folder": base,
           "missing_names": [h.photo for h in plan["missing"]], "missing_hits": plan["missing"]}
    for i, (src, dst) in enumerate(jobs):
        s = os.stat(src)
        if os.path.exists(dst) and os.path.getsize(dst) == s.st_size and os.stat(dst).st_mtime_ns >= s.st_mtime_ns:
            rep["same"] += 1
        else:
            if os.path.exists(dst):                     # otra versión: no se pisa, va al lado
                root, ext = os.path.splitext(dst)
                k = 2
                while os.path.exists(f"{root}-{k}{ext}"):
                    k += 1
                dst = f"{root}-{k}{ext}"
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            tmp = dst + ".part"
            shutil.copy2(src, tmp)
            os.replace(tmp, dst)
            rep["copied"] += 1
        if progress:
            progress(i + 1, len(jobs))
    if rep["copied"]:
        SM.log(doc, "entrega", f"{a['name']}: {rep['copied']} foto(s) copiada(s) a {base}")
    return rep
