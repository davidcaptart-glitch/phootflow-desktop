"""El portal de ENTITY HUB antes de publicar (maqueta APROBADA Colab5 A + «Ver como…» de la B, D-256), sin Qt.

Lo que se ve sale **del mismo cálculo que decide lo que se sube**: `collab.transport.portal.groups` sobre
`Hub.portal_plan`, lo que usa `portal.publish`. Nunca otro cálculo (`tests/test_collab_portal.py` lo compara con lo
que sube un Drive simulado).

`view(hub, ref)` → {title, published, groups: [Group], left_out, changes, notes, notice, limits, profile, expires}.
Cada papel (grupo de Drive: el equipo con el mismo alcance comparte carpeta; familias, deportistas y clientes, cada uno
en la suya) dice qué **verá** (por área o proyecto, con cuántos) y qué **no verá** y por qué (fuera de su alcance,
privacidad, sin confirmar quién sale, apartado a mano). `as_person(v, principal)` = la carpeta tal cual la verá
alguien («Ver como…»)."""
from __future__ import annotations

from dataclasses import dataclass, field

import settings_link as SL

tr = SL.tr


@dataclass
class Group:
    key: str
    name: str
    role: str
    people: list = field(default_factory=list)          # [{id, name, email}]
    comment: bool = False
    items: list = field(default_factory=list)            # ids de LIBRARY que sube `publish` a su carpeta
    see: list = field(default_factory=list)              # [(qué, cuántos, ids)]
    not_see: list = field(default_factory=list)          # [(qué, cuántos, por qué)]


def view(hub, ref: str) -> dict:
    from collab.transport import portal as PT
    plan = hub.portal_plan(ref)
    gs, left = PT.groups(hub, ref, plan)
    items = {i["asset"]: i for i in plan["items"]}
    labels = {a["id"]: a["label"] for a in hub.areas(ref)}
    labels["include"] = tr("Elegidos a mano")

    def where(i: dict) -> str:
        w = (i.get("where") or ["include"])[0]
        if w in labels:
            return labels[w]
        e = hub.cat.entity(w) if hasattr(hub.cat, "entity") else None
        return (e or {}).get("name") or w

    common_out = []
    if plan.get("blocked"):
        common_out.append((tr("Personas sin permiso para publicar (menores sin consentimiento, «no»)"),
                           plan["blocked"], tr("privacidad")))
    if plan.get("unconfirmed_out"):
        common_out.append((tr("Fotos sin confirmar quién sale"), len(plan["unconfirmed_out"]),
                           tr("puede haber menores")))
    if plan.get("excluded"):
        common_out.append((tr("Lo marcado como privado o apartado a mano"), plan["excluded"], tr("tú lo apartaste")))
    out = []
    cat = hub.cat
    up = {i: PT.uploadable(cat.asset(i)) for i in items}
    not_up = sum(1 for ok in up.values() if not ok)
    if not_up:                         # `publish` solo sube imágenes que están aquí (`portal.uploadable`)
        common_out.append((tr("Lo que no es una imagen o no está en este equipo"), not_up,
                           tr("el portal de Drive solo lleva imágenes")))
    for k, g in sorted(gs.items(), key=lambda kv: kv[1]["name"]):
        mine = [i for i in g["items"] if i in items and up[i]]
        see: dict[str, list] = {}
        for i in mine:
            see.setdefault(where(items[i]), []).append(i)
        other = len({i for i in items if up[i]} - set(mine))
        not_see = ([(tr("Lo de otras áreas y equipos"), other, tr("fuera de su alcance"))] if other else []) + common_out
        out.append(Group(key=k, name=g["name"], role=g["role"],
                         people=[{"id": pid, **m} for pid, m in g["members"].items()], comment=g["comment"],
                         items=list(mine), see=[(w, len(ids), ids) for w, ids in sorted(see.items(), key=lambda kv: -len(kv[1]))],
                         not_see=not_see))
    cfg = hub.config(ref)["portal"]
    drive = cfg.get("drive") or {}
    published = bool(drive.get("root"))
    n_people = sum(len(g.people) for g in out)
    changes = [
        (tr("Se ponen al día {n} carpetas") if published else tr("Se crean {n} carpetas")).format(n=len(out))
        + (": " + ", ".join(f"«{g.name}»" for g in out[:4]) + ("…" if len(out) > 4 else "") if out else ""),
        tr("Se comparten por correo con {n} personas (con cuenta de Google para entrar).").format(n=n_people),
        tr("Van copias reducidas con marca; los originales no salen de tu equipo."),
    ]
    for what, n, _why in common_out:
        changes.append(tr("{n} · {w}: no salen en ninguna carpeta.").format(n=n, w=what))
    for x in left:
        changes.append(tr("{w} no entra: {y}").format(w=x["name"], y=x["why"]))
    changes.append(tr("Quitar el acceso cierra las carpetas; lo que ya hayan visto o guardado no se puede recuperar."))
    return {"title": plan["title"], "enabled": plan["enabled"], "published": published, "groups": out,
            "left_out": left, "changes": changes, "notes": plan.get("notes") or [], "notice": PT.SHARE_NOTICE,
            "limits": PT.LIMITS, "profile": cfg.get("profile") or "", "expires": plan.get("expires"),
            "names": {i: items[i]["name"] for i in items}, "types": {i: items[i]["type"] for i in items}}


def count_text(v: dict, ids) -> str:
    """«6 fotos», «1 foto» o «3 imágenes»: qué son, no solo cuántos (al portal de Drive solo van imágenes)."""
    ids = list(ids)
    n = len(ids)
    photos = all(str(v["types"].get(i) or "").startswith("photo") for i in ids)
    if photos:
        return tr("1 foto") if n == 1 else tr("{n} fotos").format(n=n)
    return tr("1 imagen") if n == 1 else tr("{n} imágenes").format(n=n)


def as_person(v: dict, principal: str) -> Group | None:
    """El grupo (la carpeta) que verá esa persona, o None si no entra."""
    return next((g for g in v["groups"] if any(p["id"] == principal for p in g.people)), None)


def people(v: dict) -> list[dict]:
    """Todas las personas que entran, para «Ver como…»: [{id, name, group}]."""
    return [{"id": p["id"], "name": p["name"], "group": g.name} for g in v["groups"] for p in g.people]
