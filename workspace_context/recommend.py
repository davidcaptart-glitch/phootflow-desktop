"""Puntuación y recomendación del WORKSPACE CONTEXT ENGINE (sin Qt; arquitectura §7).

`recommend(señales, discovery, extra=(), saved="")`:
1. **Contexto del proyecto** (`saved`, fase 4): si la carpeta ya tiene destino y se puede abrir, manda y no se
   puntúa nada más (`auto`).
2. **Evidencias** por destino: nombre de la carpeta, documentos de PhootFlow, análisis guardado de Events, IA al
   abrir (opcional), metadatos (número de fotos, focal, ISO) y las que lleguen de fuera en `extra` (reglas del
   usuario y memoria, fases 6 y 7). Cada una con su fuerza 0..1 y su frase.
3. **Puntuación** = Σ fuerza × peso de la fuente (`SOURCE_WEIGHT`) × peso del destino.
4. **Sustitutos**: lo de un workspace que aún no se puede abrir pasa a su tipo de sesión de Events
   (`Discovery.stand_in`); lo que no se puede abrir y no tiene sustituto no se recomienda nunca.
5. **Confianza** = fuerza del primero × margen sobre el segundo que no sea «de la misma familia» (un workspace y el
   tipo de sesión de su perfil dicen lo mismo, no compiten). Por debajo de `SUGGEST_MIN` no se recomienda nada.
   `auto` solo con contexto del proyecto o una regla, y confianza ≥ `AUTO_MIN`: nunca por la IA. Un destino
   cuyos motivos son solo metadatos («hay 40 fotos») tampoco se destaca.
6. **No disponibles** (`missed`): lo que encajaría mejor pero no se puede abrir ni tiene sustituto (REAL ESTATE
   sin vista, o un workspace fuera de la licencia) se devuelve aparte, con su motivo, para decirlo; nunca se abre.
"""
from __future__ import annotations

import math

from workspace_context import targets as T
from workspace_context.model import (AI, ANALYSIS, ENVIRONMENT, FILES, METADATA, NAME, PROJECT, RULE,
                                     SESSION_TYPE, SOURCE_WEIGHT, WORKSPACE, Evidence, Recommendation, Scored)

SUGGEST_MIN = 0.35     # confianza mínima para destacar un destino
AUTO_MIN = 0.8         # y para abrirlo sin preguntar (solo proyecto o regla)
SESSION_PHOTOS = 30    # desde aquí, una carpeta de fotos es una sesión (Events); por debajo, foto a foto (Studio)
SCENE_MIN = 0.15       # fracción mínima de fotos de una escena para contarla
OBJECT_MIN = 0.1
TELE_MM = 200          # focal mediana de teleobjetivo (deporte)
HIGH_ISO = 3200        # ISO mediana de poca luz (noche, discoteca)
_KIND_BONUS = {WORKSPACE: 1.05, SESSION_TYPE: 1.02, ENVIRONMENT: 1.0}  # a igualdad, lo más específico
_PHOTO_ENVS = ("events", "studio", "edits")


def _pct(x: float) -> str:
    return f"{round(x * 100)} %"


def _match(word: str, key: str) -> bool:
    """«bodas» ~ «boda», «futbolistas» ~ «futbol»; nunca palabras de menos de 4 letras por prefijo."""
    if word == key:
        return True
    a, b = sorted((word, key), key=len)
    return len(a) >= 4 and b.startswith(a) and len(b) <= 2 * len(a)


def _name_evidence(t, sig) -> list:
    kw = t.signals.keywords
    if not kw:
        return []
    own = [w for w in sig.name_words if any(_match(w, k) for k in kw)]
    up = [w for w in sig.parent_words if any(_match(w, k) for k in kw)]
    if not own and not up:
        return []
    strength = min(1.0, 0.6 * len(own) + 0.3 * len(up))
    words = own or up
    where = "El nombre de la carpeta" if own else "La carpeta de arriba"
    return [Evidence(t.id, NAME, strength, f"{where} dice «{'», «'.join(words[:3])}»")]


def _file_evidence(t, sig) -> list:
    out = []
    for e in t.signals.exts:
        n = sig.docs.get(e, 0)
        if n:
            out.append(Evidence(t.id, FILES, 1.0, f"Hay {n} archivo{'s' if n > 1 else ''} {e}"))
    return out


def _scene_evidence(t, dist: dict, source: str, n: int) -> list:
    out = []
    for s in t.signals.scenes:
        f = float(dist.get(s, 0.0))
        if f < SCENE_MIN:
            continue
        if source == AI:
            why = f"La IA ve «{s}» en {round(f * n)} de {n} miniaturas"
        else:
            why = f"El análisis de Events ve «{s}» en el {_pct(f)} de las fotos"
        out.append(Evidence(t.id, source, f, why))
    return out


def _object_evidence(t, sig) -> list:
    out = []
    for o in t.signals.objects:
        f = float(sig.objects.get(o, 0.0))
        if f >= OBJECT_MIN:
            out.append(Evidence(t.id, ANALYSIS, min(1.0, 2 * f), f"Hay {o} en el {_pct(f)} de las fotos"))
    return out


def _photo_target(t) -> bool:
    """¿Trabaja con una carpeta de fotos de sesión? Events, sus tipos y los workspaces que exigen Events."""
    if t.kind == ENVIRONMENT:
        return t.open == "events"
    if t.kind == SESSION_TYPE:
        return True
    from workspaces import registry as R
    ws = R.get(t.workspace)
    return ws is not None and "events" in ws.requires


def _metadata_evidence(t, sig) -> list:
    out = []
    if sig.n_photos >= SESSION_PHOTOS and _photo_target(t):
        out.append(Evidence(t.id, METADATA, 0.8, f"{sig.n_photos} fotos: una sesión"))
    elif 0 < sig.n_photos < SESSION_PHOTOS and t.kind == ENVIRONMENT and t.open == "studio":
        out.append(Evidence(t.id, METADATA, 0.6, f"Solo {sig.n_photos} fotos: mejor foto a foto"))
    if sig.focal >= TELE_MM and "pelota" in t.signals.objects:
        out.append(Evidence(t.id, METADATA, 0.5, f"Teleobjetivo (mediana {round(sig.focal)} mm)"))
    if sig.iso >= HIGH_ISO and t.kind != ENVIRONMENT and "Discoteca / noche" in t.signals.scenes:
        out.append(Evidence(t.id, METADATA, 0.4, f"ISO alto (mediana {round(sig.iso)}): poca luz"))
    return out


def evidence_for(t, sig) -> list:
    """Todas las evidencias de `t` a partir de las señales de la carpeta (sin reglas ni memoria)."""
    return (_name_evidence(t, sig) + _file_evidence(t, sig) + _scene_evidence(t, sig.scenes, ANALYSIS, sig.analyzed)
            + _object_evidence(t, sig) + _scene_evidence(t, sig.ai, AI, sig.ai_n) + _metadata_evidence(t, sig))


def _score(evidence: list, weight: float = 1.0, kind: str = ENVIRONMENT) -> float:
    return sum(max(0.0, min(1.0, e.strength)) * SOURCE_WEIGHT.get(e.source, 0.0) for e in evidence) \
        * weight * _KIND_BONUS.get(kind, 1.0)


def _family(t) -> str:
    """Lo que se considera la misma recomendación: el tipo de sesión y el workspace cuyo perfil apunta a él."""
    if t.kind == SESSION_TYPE:
        return "events:" + t.session_type
    if t.kind == WORKSPACE:
        from workspaces import registry as R
        ws = R.get(t.workspace)
        st = T._ws_session_type(ws) if ws is not None else ""
        if st:
            return "events:" + st
    return t.id


def _best_reasons(evidence: list, limit: int = 4) -> list:
    ranked = sorted(evidence, key=lambda e: -e.strength * SOURCE_WEIGHT.get(e.source, 0.0))
    out = []
    for e in ranked:
        if e.reason and e.reason not in out:
            out.append(e.reason)
    return out[:limit]


def _project(saved: str, disc) -> Recommendation | None:
    if not saved:
        return None
    t = next((x for x in disc.available if x.id == saved), None)
    sub = ""
    if t is None:
        t = disc.stand_in(saved)
        sub = saved if t is not None else ""
    if t is None:
        return None
    reasons = [f"Esta carpeta se trabajó en {t.name}"]
    if sub:
        old = T.get(sub)
        reasons.insert(0, f"{old.name if old else sub} no se puede abrir ahora: se usa {t.name}")
    return Recommendation(t, 1.0, PROJECT, reasons, auto=True, stands_in_for=sub)


def recommend(sig, disc, extra=(), saved: str = "") -> Recommendation:
    """Destino recomendado para la carpeta de `sig` (signals.FolderSignals) entre los de `disc`
    (targets.discover). `extra`: Evidence de reglas y memoria. `saved`: id del destino guardado en el proyecto."""
    fixed = _project(saved, disc)
    if fixed is not None:
        fixed.signals = sig.to_dict()
        return fixed
    avail = {t.id: t for t in disc.available}
    unavailable = {a.target.id: a for a in disc.planned + disc.locked}
    extra = list(extra or ())
    scored: dict[str, Scored] = {}
    missed = []
    for t in [*disc.available, *(a.target for a in unavailable.values())]:
        ev = evidence_for(t, sig) + [e for e in extra if e.target == t.id]
        if not ev or (t.kind != ENVIRONMENT and all(e.source == METADATA for e in ev)):
            continue  # «hay fotos» por sí solo no dice qué tipo de sesión es
        if t.id in avail:
            dest, sub = t, ""
        else:
            dest = disc.stand_in(t.id)
            if dest is None:  # no se puede abrir y no tiene sustituto: nunca se recomienda, pero se dice
                sc = _score(ev, t.signals.weight, t.kind)
                if sc > 0:
                    missed.append((sc, unavailable[t.id], _best_reasons(ev, 2)))
                continue
            sub = t.id
            ev = [Evidence(dest.id, e.source, e.strength, e.reason) for e in ev]
        s = scored.setdefault(dest.id, Scored(dest, 0.0))
        s.evidence.extend(ev)
        if sub and not s.stands_in_for:
            s.stands_in_for = sub
    for s in scored.values():
        # la misma frase por dos caminos (el workspace y su tipo de sesión) cuenta una vez
        seen, ev = set(), []
        for e in s.evidence:
            k = (e.source, e.reason)
            if k not in seen:
                seen.add(k)
                ev.append(e)
        s.evidence = ev
        s.score = _score(ev, s.target.signals.weight, s.target.kind)
    ranked = sorted((s for s in scored.values() if s.score > 0), key=lambda s: (-s.score, s.target.id))
    rec = Recommendation(None, signals=sig.to_dict())
    best = ranked[0].score if ranked else 0.0
    rec.missed = [{"target": a.target.id, "name": a.target.name, "message": a.message, "status": a.status,
                   "reasons": why} for sc, a, why in sorted(missed, key=lambda m: -m[0]) if sc >= max(best, 0.25)]
    if not ranked:
        return rec
    top = ranked[0]
    fam = _family(top.target)
    rivals = [s for s in ranked[1:] if _family(s.target) != fam]
    s2 = rivals[0].score if rivals else 0.0
    strength = 1.0 - math.exp(-top.score / 0.35)
    margin = (top.score - s2) / top.score
    conf = round(strength * (0.5 + 0.5 * margin), 3)
    rec.alternatives = ranked[1:7]
    rec.confidence = conf
    if conf < SUGGEST_MIN or all(e.source == METADATA for e in top.evidence):
        # poca confianza, o solo «hay fotos»: se enseña el catálogo sin destacar nada (como hasta ahora)
        rec.alternatives = ranked[:6]
        return rec
    rec.target = top.target
    rec.source = top.source
    rec.reasons = _best_reasons(top.evidence)
    rec.stands_in_for = top.stands_in_for
    if top.stands_in_for:
        old = T.get(top.stands_in_for)
        rec.reasons.append(f"{old.name if old else top.stands_in_for} todavía no se puede abrir: "
                           f"se propone {top.target.name}")
    rec.auto = top.source in (PROJECT, RULE) and conf >= AUTO_MIN
    return rec


def apply_rule(rec: Recommendation, hit, notes=()) -> Recommendation:
    """Una regla del usuario (rules.evaluate) manda sobre lo adivinado, no sobre el contexto guardado."""
    rec.notes = list(notes)
    if hit is None or rec.source == PROJECT:
        return rec
    if rec.target is not None and rec.target.id != hit.target.id:
        rec.alternatives = [Scored(rec.target, rec.confidence)] + list(rec.alternatives)
    rec.alternatives = [a for a in rec.alternatives if a.target.id != hit.target.id][:6]
    r = hit.rule
    rec.target, rec.confidence, rec.source = hit.target, 1.0, RULE
    rec.reasons = [f"Tu regla «{r['name']}»: {hit.reason}"]
    rec.stands_in_for = hit.stands_in_for
    if hit.stands_in_for:
        old = T.get(hit.stands_in_for)
        rec.reasons.append(f"{old.name if old else hit.stands_in_for} todavía no se puede abrir: "
                           f"se propone {hit.target.name}")
    rec.profile = r["then"].get("profile", "")
    rec.rule = r["id"]
    rec.auto = bool(r.get("direct"))
    return rec


def recommend_folder(folder: str, ent, out_dir: str = "", extra=(), saved: str = "", deep: bool = True,
                     ai_scores=None) -> Recommendation:
    """Atajo: señales de la carpeta + descubrimiento con la licencia `ent` + recomendación. `ai_scores` (lista de
    {escena: prob}, nivel 4) solo si quien llama tiene la IA cargada y permitida."""
    from workspace_context import signals as S
    sig = S.collect(folder, out_dir=out_dir, deep=deep)
    if ai_scores:
        S.with_ai(sig, ai_scores)
    return recommend(sig, T.discover(ent), extra=extra, saved=saved)
