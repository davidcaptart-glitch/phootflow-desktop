"""CELEBRATION STUDIO: curaduría asistida y narrativa (fase 3; sin Qt).

Todo es una **propuesta** que se revisa: aquí nada se marca, mueve ni borra. Lo decidido por el usuario está en
`doc["selection"]` ({«fuente/foto»: «in» | «out»}, `CM.set_pick`) y manda siempre sobre lo propuesto.

- Puntuación de cada foto **dentro de su momento** (`score`): nitidez relativa (la de la cara si la hay), ojos,
  la ★ de Events, que Events la conserve, caras en los momentos de personas. Con los motivos a favor y en contra.
- Secuencias (`sequences`): fotos seguidas de la misma cámara, a pocos segundos y casi iguales (dHash). De cada
  secuencia se propone una sola.
- Propuesta (`propose`): las mejores de cada momento, tantas como pide su prioridad (`TARGET`), sin descartadas ni
  repetidas de la misma secuencia; lo decidido a mano se respeta y cuenta.
- Dejar fuera (`leave_out`): la quitada no vuelve a proponerse y entra la siguiente mejor en su lugar.
- Lo que falta (`missing`): momentos importantes sin fotos, con en qué otro momento pueden estar (`elsewhere`), fotos
  sin momento y descartadas. «No hubo primer baile» = `skip_moment` (momento omitido; se puede recuperar).
- Narrativa (`story_moments`, `narrative`): el orden de los momentos según `doc["story_order"]`: el que pide el tipo de
  evento (`story` del perfil, por clase de momento), por la hora o el propio (`doc["story"]`); dentro de cada
  momento, por la hora.
Solo lee lo que ya leyó `celebration.photos` de la caché de Events.
"""
from __future__ import annotations

import datetime as dt

import celebration.model as CM
import celebration.photos as CPH

TARGET = {"alta": 8, "media": 5, "baja": 3}     # fotos propuestas por momento según su prioridad
SEQ_SECONDS = 4          # dos fotos seguidas a menos de esto y parecidas = la misma secuencia
SEQ_BITS = 10            # dHash a ≤ estos bits = parecidas
EYES_CLOSED = 0.35       # como eyes.THRESHOLD: por debajo, ojos quizá cerrados
PEOPLE_KINDS = {"retratos", "familia", "grupo", "anillos", "ceremonia", "entrada", "discursos", "baile", "llegada",
                "salida"}


def _ham(a: int, b: int) -> int:
    return bin((a ^ b) & ((1 << 64) - 1)).count("1")


def _rank(values: list[float]) -> list[float]:
    """Percentil de cada valor en su grupo (0 = el peor, 1 = el mejor); uno solo vale 1."""
    n = len(values)
    if n <= 1:
        return [1.0] * n
    order = sorted(range(n), key=lambda i: values[i])
    out = [0.0] * n
    for pos, i in enumerate(order):
        out[i] = pos / (n - 1)
    return out


# ------------------------------------------------------------------ secuencias
def sequences(photos: list[dict]) -> dict:
    """{clave: nº de secuencia} de las fotos que van en secuencia (2 o más); las sueltas no aparecen."""
    out, seq = {}, 0
    by_cam: dict = {}
    for p in photos:
        if p["time"] is not None:
            by_cam.setdefault((p["source"], p["camera"]), []).append(p)
    for ps in by_cam.values():
        ps.sort(key=lambda p: p["time"])
        cur = [ps[0]] if ps else []
        for a, b in zip(ps, ps[1:]):
            close = (b["time"] - a["time"]).total_seconds() <= SEQ_SECONDS
            alike = not a["dhash"] or not b["dhash"] or _ham(a["dhash"], b["dhash"]) <= SEQ_BITS
            if close and alike:
                cur.append(b)
                continue
            if len(cur) > 1:
                seq += 1
                out.update({p["key"]: seq for p in cur})
            cur = [b]
        if len(cur) > 1:
            seq += 1
            out.update({p["key"]: seq for p in cur})
    return out


# ------------------------------------------------------------------ puntuación
def score(doc: dict, photos: list[dict], assigned: dict) -> dict:
    """{clave: {"score" 0..1, "why": [...], "issues": [...]}} relativo al momento de cada foto."""
    kinds = {m["id"]: m["kind"] for m in doc["moments"]}
    groups: dict = {}
    for p in photos:
        groups.setdefault(assigned.get(p["key"], CPH.NO_MOMENT), []).append(p)
    out = {}
    for mid, ps in groups.items():
        sharp = [p["face_sharp"] if p["faces"] and p["face_sharp"] > 0 else p["sharp"] for p in ps]
        ranks = _rank(sharp)
        people = kinds.get(mid) in PEOPLE_KINDS
        for p, rk in zip(ps, ranks):
            why, issues = [], []
            sc = 0.45 * rk
            if len(ps) > 1 and rk >= 0.75:
                why.append("De las más nítidas del momento" + (" (la cara)" if p["faces"] else ""))
            elif len(ps) > 2 and rk <= 0.2:
                issues.append("De las menos nítidas del momento")
            if p["faces"]:
                sc += 0.2 * max(0.0, min(1.0, p["eyes_open"]))
                if p["eyes_open"] < EYES_CLOSED:
                    issues.append("Ojos quizá cerrados")
            else:
                sc += 0.1
            if people:
                sc += 0.1 if p["faces"] else 0.0
                if not p["faces"]:
                    issues.append("Sin caras en un momento de personas")
            if p["fav"]:
                sc += 0.2
                why.append("★ en Events")
            if p["keep"]:
                sc += 0.05
            else:
                issues.append("Descartada en Events" + (f" ({p['reason']})" if p["reason"] else ""))
            if p["warn"]:
                issues.append(p["warn"])
            out[p["key"]] = {"score": round(min(1.0, sc), 3), "why": why, "issues": issues}
    return out


# ------------------------------------------------------------------ propuesta
def propose(doc: dict, photos: list[dict], assigned: dict, scores: dict | None = None,
            seqs: dict | None = None) -> dict:
    """{momento: [claves propuestas, de mejor a peor]}. Lo elegido a mano entra siempre y cuenta para el cupo; lo
    puesto «fuera» nunca. Sin descartadas de Events, una por secuencia. Fotos sin momento: no se proponen."""
    scores = score(doc, photos, assigned) if scores is None else scores
    seqs = sequences(photos) if seqs is None else seqs
    sel = doc["selection"]
    out = {}
    groups: dict = {}
    for p in photos:
        groups.setdefault(assigned.get(p["key"], CPH.NO_MOMENT), []).append(p)
    for m in doc["moments"]:
        if m["status"] == "omitido":
            continue
        ps = groups.get(m["id"], [])
        chosen = [p["key"] for p in ps if sel.get(p["key"]) == "in"]
        used_seq = {seqs[k] for k in chosen if k in seqs}
        target = max(TARGET.get(m["priority"], 5), len(chosen))
        for p in sorted(ps, key=lambda p: -scores[p["key"]]["score"]):
            if len(chosen) >= target:
                break
            k = p["key"]
            if k in chosen or sel.get(k) == "out" or not p["keep"]:
                continue
            if k in seqs and seqs[k] in used_seq:
                continue
            chosen.append(k)
            if k in seqs:
                used_seq.add(seqs[k])
        out[m["id"]] = chosen
    return out


def accept(doc: dict, proposal: dict, moment: str | None = None) -> int:
    """Pasa lo propuesto a elegido (todo o un momento). No toca lo ya decidido. Devuelve cuántas entran."""
    keys = [k for mid, ks in proposal.items() if moment is None or mid == moment for k in ks
            if k not in doc["selection"]]
    CM.set_pick(doc, keys, "in")
    return len(keys)


def leave_out(doc: dict, photos: list[dict], assigned: dict, key: str, scores: dict | None = None,
              seqs: dict | None = None) -> str | None:
    """Deja una foto fuera: no se vuelve a proponer. Devuelve la que entra en su lugar, o None si no queda ninguna."""
    before = {k for ks in propose(doc, photos, assigned, scores, seqs).values() for k in ks}
    CM.set_pick(doc, [key], "out")
    after = propose(doc, photos, assigned, scores, seqs).get(assigned.get(key), [])
    return next((k for k in after if k not in before), None)


def explain(p: dict, scores: dict, seqs: dict, sizes: dict | None = None, best: bool = True) -> tuple[list, list]:
    """(motivos a favor, pegas) de una foto, con su ráfaga. `best` = es la que se propone de ella."""
    s = scores.get(p["key"], {"why": [], "issues": []})
    why = list(s["why"])
    n = (sizes if sizes is not None else seq_sizes(seqs)).get(seqs.get(p["key"]), 0)
    if n and best:
        why.append(f"Es la mejor de una ráfaga de {n}")
    return why, list(s["issues"])


def seq_sizes(seqs: dict) -> dict:
    """{nº de secuencia: cuántas fotos tiene}."""
    out: dict = {}
    for n in seqs.values():
        out[n] = out.get(n, 0) + 1
    return out


def one_per_seq(photos: list[dict], scores: dict, seqs: dict, shown=()) -> list[dict]:
    """Las fotos con una sola por ráfaga (la mejor), sin las ráfagas que ya tienen una en `shown`."""
    seen = {seqs[k] for k in shown if k in seqs}
    best: dict = {}
    for p in photos:
        n = seqs.get(p["key"])
        if n is not None and n not in seen and (n not in best or scores[p["key"]]["score"] >
                                                scores[best[n]]["score"]):
            best[n] = p["key"]
    keep = set(best.values())
    return [p for p in photos if p["key"] not in seqs or p["key"] in keep]


# ------------------------------------------------------------------ lo que falta
NEAR = {"baile": ("fiesta",), "tarta": ("banquete", "fiesta"), "discursos": ("banquete",), "anillos": ("ceremonia",),
        "llegada": ("ceremonia",), "salida": ("ceremonia",), "entrada": ("banquete", "coctel"),
        "familia": ("grupos", "coctel", "retratos"), "grupos": ("familia", "coctel"), "retratos": ("exterior", "familia"),
        "detalles": ("preparativos",), "vestuario": ("preparativos",), "regalos": ("banquete", "fiesta"),
        "fiesta": ("baile",), "decoracion": ("detalles", "banquete")}


def elsewhere(doc: dict, assigned: dict, mid: str) -> list[tuple[dict, int]]:
    """Dónde pueden estar las fotos de un momento que no tiene: [(momento, nº de fotos)], primero lo que suele ir junto
    (el primer baile con la fiesta) y luego los de al lado en la cronología."""
    ms = [m for m in doc["moments"] if m["status"] != "omitido"]
    me = CM.item(doc, "moments", mid)
    if me is None:
        return []
    count: dict = {}
    for v in assigned.values():
        count[v] = count.get(v, 0) + 1
    near = NEAR.get(me["kind"], ())
    at = CM.clock(doc, me["start"]) if me["start"] else None

    def rank(m):
        gap = abs(CM.clock(doc, m["start"]) - at) if at is not None and m["start"] else 24 * 60
        return (near.index(m["kind"]) if m["kind"] in near else len(near), gap)
    out = [m for m in ms if m["id"] != mid and count.get(m["id"])
           and (m["kind"] in near or (at is not None and m["start"] and rank(m)[1] <= 90))]
    return [(m, count[m["id"]]) for m in sorted(out, key=rank)[:2]]


def missing(doc: dict, photos: list[dict], assigned: dict) -> dict:
    """Lo que hay que mirar antes de dar por buena la selección."""
    have = set(assigned.values())
    return {"empty": [(m, elsewhere(doc, assigned, m["id"])) for m in doc["moments"]
                      if m["status"] != "omitido" and m["priority"] == "alta" and m["id"] not in have],
            "no_moment": sum(1 for p in photos if assigned.get(p["key"], CPH.NO_MOMENT) == CPH.NO_MOMENT),
            "discarded": sum(1 for p in photos if not p["keep"])}


def skip_moment(doc: dict, mid: str, on: bool = True) -> None:
    """«No hubo»: el momento queda omitido (ni se propone ni sale en la historia); con `on=False` vuelve a contar."""
    CM.update(doc, "moments", mid, status="omitido" if on else "pendiente")


# ------------------------------------------------------------------ narrativa
def story_moments(doc: dict, story_kinds: list[str] | None = None) -> list[dict]:
    """Los momentos en el orden de la narrativa: el propio del proyecto, si no el del perfil por clase de momento
    (los de la misma clase, por la hora) y al final los que el perfil no nombra, por la hora. Sin los omitidos."""
    ms = [m for m in doc["moments"] if m["status"] != "omitido"]
    order = doc.get("story_order") or ("own" if doc.get("story") else "profile")
    if order == "time":
        return ms
    if order == "own" and doc.get("story"):
        pos = {mid: i for i, mid in enumerate(doc["story"])}
        return sorted(ms, key=lambda m: (pos.get(m["id"], len(pos)), doc["moments"].index(m)))
    kinds = {k: i for i, k in enumerate(story_kinds or [])}
    return sorted(ms, key=lambda m: (kinds.get(m["kind"], len(kinds)), doc["moments"].index(m)))


def narrative(doc: dict, photos: list[dict], assigned: dict, story_kinds: list[str] | None = None,
              proposal: dict | None = None) -> list[tuple[dict, list[dict]]]:
    """(momento, fotos) en el orden de la narrativa: las elegidas o, si se da `proposal`, también las propuestas
    sin decidir. Dentro de cada momento, por la hora corregida."""
    by_key = {p["key"]: p for p in photos}
    sel = doc["selection"]
    out = []
    for m in story_moments(doc, story_kinds):
        keys = [k for k, v in sel.items() if v == "in" and assigned.get(k) == m["id"]]
        if proposal:
            keys += [k for k in proposal.get(m["id"], []) if k not in keys]
        ps = sorted((by_key[k] for k in keys if k in by_key),
                    key=lambda p: (p["time"] is None, p["time"] or dt.datetime.min, p["key"]))
        out.append((m, ps))
    return out


def loose(doc: dict, photos: list[dict], assigned: dict) -> list[dict]:
    """Elegidas que no están en ningún momento de la historia (sin momento, o en uno omitido): que no se pierdan."""
    live = {m["id"] for m in doc["moments"] if m["status"] != "omitido"}
    return [p for p in photos if doc["selection"].get(p["key"]) == "in" and assigned.get(p["key"]) not in live]


def summary(doc: dict, photos: list[dict], assigned: dict, proposal: dict) -> dict:
    sel = doc["selection"]
    keys = {p["key"] for p in photos}
    return {"chosen": sum(1 for k, v in sel.items() if v == "in" and k in keys),
            "out": sum(1 for k, v in sel.items() if v == "out" and k in keys),
            "proposed": sum(1 for ks in proposal.values() for k in ks if k not in sel),
            "empty": [m["name"] for m in doc["moments"] if m["status"] != "omitido" and m["priority"] == "alta"
                      and not proposal.get(m["id"])]}
