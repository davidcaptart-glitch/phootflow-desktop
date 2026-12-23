"""Sugerencias de LIBRARY por carpeta, fecha y escena (sin Qt; §8.10 de docs/library_arquitectura.md).

Lo que ya decidiste enseña lo que falta: si varios archivos de una carpeta, o del mismo día, están **confirmados** como
de X (un cliente, un club, una campaña…), los demás de esa carpeta o de ese día se proponen como de X. La escena (el
tipo de evento que la IA de Events vio en la foto, `meta["scene"]`) refuerza, nunca basta sola.

- Solo `belongs_to` confirmado y puesto por alguien (nunca lo que dice un workspace, como la sesión de Events: eso ya
  es la carpeta), y nunca entidades sensibles (no se adivina quién sale en una foto).
- Todo entra **sugerido** con `Catalog.suggest` (fuente «folder», «date» o «scene», confianza ≤ `MAX_SCORE` y el
  motivo en la nota): nada se confirma solo, lo rechazado no vuelve y lo confirmado no se toca.
- Sin ninguna confirmación, no propone nada: no inventa grupos.
"""
from __future__ import annotations

import os
from collections import Counter, defaultdict

from library import catalog as C

MIN_SUPPORT = 2           # archivos confirmados de X que hacen falta en la carpeta o el día
MIN_SHARE = 0.5           # de los decididos de esa carpeta o día, la parte que es de X
MIN_SCORE = 0.45          # por debajo no se propone
MAX_SCORE = 0.8           # una pista nunca pasa de aquí: confirma el usuario
SCENE_BONUS = 0.1


def _day(meta: dict) -> str:
    c = str(meta.get("captured") or "")
    return c[:10] if len(c) >= 10 and c[4] == "-" else ""


def _rows(cat: C.Catalog) -> dict:
    """{id: (carpeta, día, escena)} de los activos locales."""
    out = {}
    hidden = cat._private_ids()
    for r in cat._q("select id, path, provider, json_extract(meta, '$.captured') as cap, "
                    "json_extract(meta, '$.scene') as scene from asset"):
        if r["provider"] != "local" or not r["path"] or r["id"] in hidden:
            continue
        out[r["id"]] = (os.path.normcase(os.path.dirname(os.path.abspath(r["path"]))),
                        _day({"captured": r["cap"]}), str(r["scene"] or ""))
    return out


def _members(cat: C.Catalog) -> dict:
    """{id del activo: {entidades}} con `belongs_to` confirmado a mano (sin las implícitas ni las sensibles)."""
    out = defaultdict(set)
    ents = {}
    for r in cat._q("select subject, object, source from relation where predicate='belongs_to' and "
                    "state='confirmed'"):
        if not C.is_asset_ref(r["subject"]) or r["source"] == "workspace":
            continue
        e = ents.get(r["object"])
        if e is None:
            e = ents[r["object"]] = cat.entity(r["object"]) or {}
        if not e or e.get("sensitive") or e.get("type") == "session":
            continue
        out[C.aid_of(r["subject"])].add(r["object"])
    return out


def _known(cat: C.Catalog) -> set:
    """(activo, entidad) que ya tienen relación belongs_to en cualquier estado: no se vuelven a proponer."""
    return {(C.aid_of(r["subject"]), r["object"]) for r in
            cat._q("select subject, object from relation where predicate='belongs_to'")}


def proposals(cat: C.Catalog, ids=None) -> list[dict]:
    """Lo que se propondría, sin tocar nada: [{asset, entity, score, source, note}], mejor primero."""
    rows = _rows(cat)
    members = _members(cat)
    if not members:
        return []
    known = _known(cat)
    by_folder, by_day = defaultdict(list), defaultdict(list)
    for aid, ents in members.items():
        if aid in rows:
            f, d, _s = rows[aid]
            by_folder[f].append(aid)
            if d:
                by_day[d].append(aid)
    names = {}
    out = []
    cand = [i for i in (ids if ids is not None else rows) if i in rows]
    for aid in cand:
        folder, day, scene = rows[aid]
        ev = {}
        for key, group in (("folder", by_folder.get(folder, [])), ("date", by_day.get(day, []) if day else [])):
            group = [g for g in group if g != aid]
            if len(group) < MIN_SUPPORT:
                continue
            count = Counter(e for g in group for e in members[g])
            for ent, n in count.items():
                share = n / len(group)
                if n >= MIN_SUPPORT and share >= MIN_SHARE:
                    sup = [g for g in group if ent in members[g]]
                    ev.setdefault(ent, {})[key] = (n, len(group), share, sup)
        for ent, e in ev.items():
            if (aid, ent) in known or ent in members.get(aid, ()):
                continue
            score = 0.25
            bits = []
            if "folder" in e:
                n, tot, share, _ = e["folder"]
                score += 0.35 * share
                bits.append(f"{n} de {tot} archivos de esta carpeta")
            if "date" in e:
                n, tot, share, _ = e["date"]
                score += 0.25 * share
                bits.append(f"{n} de {tot} archivos del mismo día")
            sup = {g for v in e.values() for g in v[3]}
            source = "folder" if "folder" in e else "date"
            if scene and sup and sum(rows[g][2] == scene for g in sup) / len(sup) >= 0.5:
                score += SCENE_BONUS
                bits.append(f"misma escena ({scene})")
                if source == "date" and "folder" not in e:
                    source = "scene"
            score = round(min(MAX_SCORE, score), 3)
            if score < MIN_SCORE:
                continue
            if ent not in names:
                names[ent] = (cat.entity(ent) or {}).get("name", ent)
            out.append({"asset": aid, "entity": ent, "score": score, "source": source,
                        "note": f"De «{names[ent]}» como " + ", ".join(bits)})
    out.sort(key=lambda p: -p["score"])
    return out


def suggest(cat: C.Catalog, ids=None) -> list[dict]:
    """Crea las sugerencias de `proposals` (las que `Catalog.suggest` acepta). Devuelve las relaciones creadas o
    actualizadas."""
    made = []
    with cat._tx():
        for p in proposals(cat, ids):
            r = cat.suggest(C.asset_ref(p["asset"]), "belongs_to", p["entity"], p["source"], p["score"], p["note"])
            if r:
                made.append(r)
    return made
