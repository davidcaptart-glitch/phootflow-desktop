"""Colaboración en el Shell (Colab3 A, D-256), los datos sin Qt: qué espera respuesta, de ti («Te toca») o de otros
(«Esperas a otros»), agrupado por trabajo. Solo lee `colab.db` (sin ella no la crea y no hay nada).

`overview(cfg_dir)` → {"mine": [Card], "theirs": [Card], "groups": [(trabajo, n)], "links": n}. Cada tarjeta:
- **Te toca**: lo que el cliente escribió en Drive y espera tu decisión (bandeja, agrupado por enlace, persona y
  sugerencia: «Eligió 47 fotos», «Pide cambios», «3 comentarios»; en una revisión, cada «aprobado» escrito es
  «¿Es una aprobación?»: nada se da por aprobado solo), revisiones con cambios pedidos y comentarios sin responder.
- **Esperas a otros**: revisiones pedidas en las que falta quien aprueba («Le falta a Pablo») y propuestas enviadas
  sin elección confirmada. «Copiar recordatorio» da el texto (`reminder`); PhootFlow no envía correos.
Los enlaces (caducidad, marca, quitar acceso) no se repiten: siguen en «Enlaces compartidos».
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field

import settings_link as SL

tr = SL.tr

MODULES = {"portrait": "Portrait Studio", "celebration": "Celebration Studio",
           "events": "Events", "flow": "Flow", "graphics": "Graphics", "studio": "Studio", "edits": "Edits",
           "vector": "Vector", "fashion": "Fashion", "brand": "Brand", "signage": "Signage", "tattoo": "Tattoo",
           "history": "Studio", "portal": "Library", "render": "Render", "forms": "Forms",
           "sculpt": "Sculpt"}


@dataclass
class Card:
    id: str
    side: str                    # mine | theirs
    who: str                     # la persona (o «el cliente»)
    title: str                   # «Eligió 47 fotos»
    context: str                 # «Galería Laura y Pablo»
    group: str                   # el trabajo, para «Por trabajo»
    at: float = 0.0
    action: str = ""             # texto del botón principal
    target: dict = field(default_factory=dict)   # {"section": inbox|reviews|proposal, ...}
    module: str = ""             # «Abrir en <módulo>»
    path: str = ""
    link_url: str = ""
    unverified: bool = False
    paths: list = field(default_factory=list)    # los archivos del trabajo (para su cliente en LIBRARY)
    client: str = ""             # ref del cliente en LIBRARY («» = sin cliente)
    client_name: str = ""

    def matches(self, text: str) -> bool:
        t = (text or "").strip().lower()
        return not t or any(t in (x or "").lower() for x in (self.who, self.title, self.context, self.group))


def exists(cfg_dir: str) -> bool:
    return bool(cfg_dir) and os.path.isfile(os.path.join(cfg_dir, "colaboracion", "colab.db"))


def _plural(n: int, one: str, many: str) -> str:
    return one if n == 1 else many.format(n=n)


def overview(cfg_dir: str, now: float | None = None) -> dict:
    out = {"mine": [], "theirs": [], "groups": [], "links": 0, "clients": [], "no_client": 0}
    if not exists(cfg_dir):
        return out
    from collab import inbox as IB
    from collab import review as RV
    from collab.transport import drive as LD
    rv = RV.Reviews.for_cfg(cfg_dir)
    try:
        st = rv.st
        links = LD.Links(st)
        recs = links.all(active_only=True)
        out["links"] = len(recs)
        by_link = {r["id"]: r for r in recs}

        def link_of(origin, link_id):
            rec = links.find(origin, link_id) if origin and link_id else None
            return rec or by_link.get(link_id) or {}

        ib = IB.Inbox(st)
        groups: dict[tuple, list] = {}
        for it in ib.items():
            groups.setdefault((it["origin"], it["link_id"], it["author"], it["suggestion"]), []).append(it)
        from collab import review_flow as RF
        for (origin, link_id, author, sug), its in groups.items():
            rec = link_of(origin, link_id)
            rq = RF.find(rv, link_id) if origin == "flow" and link_id else None
            if rq is not None and sug in (IB.SELECT, IB.RETOUCH):
                # en una revisión, «aprobado» o «cambia esto» escrito en Drive: lo confirmas tú (D-20)
                for it in its:
                    out["mine"].append(Card(
                        id=f"inr:{it['id']}", side="mine", who=author or tr("el cliente"),
                        title=tr("Escribió «{t}» en {i}").format(t=it["text"][:40], i=it["title"]),
                        context=rq["title"], group=rq["title"], at=it["received"],
                        action=tr("¿Es una aprobación?") if sug == IB.SELECT else tr("¿Pide cambios?"),
                        target={"section": "reviews", "review": rq["id"]}, module=MODULES.get(origin, ""),
                        path=it["path"], link_url=rec.get("url") or "", unverified=True,
                        paths=[i["path"] for i in rv.items(rq["id"])] + [it["path"]]))
                continue
            ctx = rec.get("title") or its[0]["title"]
            n = len(its)
            title = {IB.SELECT: _plural(n, tr("Eligió una foto"), tr("Eligió {n} fotos")),
                     IB.RETOUCH: _plural(n, tr("Pide cambios en una foto"), tr("Pide cambios en {n} fotos")),
                     }.get(sug, _plural(n, tr("Un comentario sin decidir"), tr("{n} comentarios sin decidir")))
            out["mine"].append(Card(
                id=f"in:{origin}:{link_id}:{author}:{sug}", side="mine", who=author or tr("el cliente"),
                title=title, context=ctx, group=ctx, at=max(i["received"] for i in its),
                action=tr("Revisar la selección") if sug == IB.SELECT else tr("Decidir"),
                target={"section": "inbox", "origin": origin, "link_id": link_id},
                module=MODULES.get(origin, ""), path=its[0]["path"], link_url=rec.get("url") or "",
                unverified=True, paths=[i["path"] for i in its]))
        from collab import proposals as P
        pdir = P.default_dir(cfg_dir)
        prop_ids = set(os.listdir(pdir)) if os.path.isdir(pdir) else set()
        for r in rv.all():
            if r["id"] in prop_ids:                 # una propuesta va aparte (`_proposals`)
                continue
            status = r["status"]
            if status in (RV.DRAFT, RV.FINAL, RV.ARCHIVED, RV.REJECTED):
                continue
            ctx = r["title"]
            rec = link_of(r["origin"], r["link_id"])
            items = rv.items(r["id"])
            mod = MODULES.get(r["origin"], "")
            path = next((i["path"] for i in items if i["path"]), "")
            paths = [i["path"] for i in items if i["path"]]
            target = {"section": "reviews", "review": r["id"]}
            changes = [i for i in items if i["status"] == RV.CHANGES]
            if changes:
                who = ", ".join(sorted({d["principal"] for i in changes for d in i["decisions"]
                                        if d["decision"] == "changes"})) or tr("el cliente")
                at = max((d["at"] for i in changes for d in i["decisions"]), default=0)
                out["mine"].append(Card(
                    id=f"rvc:{r['id']}", side="mine", who=who,
                    title=_plural(len(changes), tr("Pide cambios en {i}").format(i=changes[0]["title"]),
                                  tr("Pide cambios en {n} elementos")),
                    context=ctx, group=ctx, at=at, action=tr("Ver cambios"), target=target, module=mod,
                    path=path, link_url=rec.get("url") or "", paths=paths))
            unanswered = [c for c in rv.comments(r["id"]) if c["status"] == "open" and c["author"] != RV.OWNER
                          and not any(x["author"] == RV.OWNER for x in c["replies"])]
            if unanswered:
                out["mine"].append(Card(
                    id=f"rvm:{r['id']}", side="mine", who=unanswered[-1]["author"],
                    title=_plural(len(unanswered), tr("Un comentario sin responder"),
                                  tr("{n} comentarios sin responder")),
                    context=ctx, group=ctx, at=max(c["created"] for c in unanswered), action=tr("Responder"),
                    target=target, module=mod, path=path,
                    link_url=rec.get("url") or "", paths=paths))
            if status in (RV.READY, RV.IN_REVIEW) and r["state"] != RV.DRAFT:
                decided = {d["principal"] for i in items for d in i["decisions"]}
                missing = [p for p in rv.approvers(r["id"]) if p not in decided]
                if missing:
                    out["theirs"].append(Card(
                        id=f"rvw:{r['id']}", side="theirs", who=missing[0],
                        title=tr("Aprobar «{t}»").format(t=r["title"]),
                        context=tr("Le falta a {w}").format(w=", ".join(missing)), group=ctx,
                        at=r["created"], action=tr("Copiar recordatorio"), target=target, module=mod, path=path,
                        link_url=rec.get("url") or "", paths=paths))
        _proposals(cfg_dir, out)
    finally:
        rv.close()
    for side in ("mine", "theirs"):
        out[side].sort(key=lambda c: -c.at)
    _clients(cfg_dir, out)
    counts: dict[str, int] = {}
    for c in out["mine"] + out["theirs"]:
        counts[c.group] = counts.get(c.group, 0) + 1
    out["groups"] = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0].lower()))
    return out


def _clients(cfg_dir: str, out: dict) -> None:
    """El cliente de cada trabajo, de LIBRARY (solo lo confirmado, `collab_clients`); `out["clients"]` = [(ref,
    nombre, n)] y `out["no_client"]` = cuántas tarjetas no lo tienen."""
    import collab_clients as CC
    cards = out["mine"] + out["theirs"]
    try:
        cat = CC.open_catalog(cfg_dir)
    except Exception:  # noqa: BLE001 - sin LIBRARY legible, todo sin cliente
        cat = None
    try:
        memo: dict[tuple, tuple | None] = {}
        for c in cards:
            k = tuple(sorted({p for p in c.paths if p}))
            if k not in memo:
                memo[k] = CC.client_of(cat, k) if k else None
            if memo[k]:
                c.client, c.client_name = memo[k]
    finally:
        if cat is not None:
            cat.close()
    counts: dict[tuple, int] = {}
    for c in cards:
        if c.client:
            counts[(c.client, c.client_name)] = counts.get((c.client, c.client_name), 0) + 1
    out["clients"] = [(r, n, k) for (r, n), k in sorted(counts.items(), key=lambda kv: kv[0][1].lower())]
    out["no_client"] = sum(1 for c in cards if not c.client)


def _proposals(cfg_dir: str, out: dict) -> None:
    from collab import proposals as P
    if not os.path.isdir(P.default_dir(cfg_dir)):
        return
    try:
        ps = P.Proposals(cfg_dir, None)
    except Exception:  # noqa: BLE001 - sin propuestas legibles, nada
        return
    try:
        for p in ps.all():
            sent = any(g.get("perm") for g in ((p.get("drive") or {}).get("people") or {}).values())
            if p.get("status") in ("chosen", "withdrawn") or not sent:
                continue
            ch = ps.chosen(p["id"])
            if ch.get("branch") or not ch.get("waiting"):
                continue
            out["theirs"].append(Card(
                id=f"pr:{p['id']}", side="theirs", who=ch["waiting"][0],
                title=tr("Elegir entre {n} propuestas").format(n=len(p.get("items") or [])),
                context=tr("Le falta a {w}").format(w=", ".join(ch["waiting"])), group=p.get("title") or "",
                at=p.get("created") or 0,
                action=tr("Copiar recordatorio"), target={"section": "proposal", "proposal": p["id"]},
                module=MODULES.get(p.get("module", ""), "")))
    finally:
        ps.close()


def reminder(card: Card) -> str:
    """El texto de «Copiar recordatorio» (se copia; PhootFlow no envía nada)."""
    who = card.who if card.who and card.who != tr("el cliente") else ""
    hello = tr("Hola, {w}:").format(w=who) if who else tr("Hola:")
    what = card.title[0].lower() + card.title[1:] if card.title else ""
    text = tr("{h} te recuerdo que queda pendiente {q}").format(h=hello, q=what)
    if card.group and card.group not in card.title:
        text += f" ({card.group})"
    text += "."
    if card.link_url:
        text += " " + tr("Está aquí: {u}").format(u=card.link_url)
    return text + " " + tr("¡Gracias!")


def ago(t: float, now: float | None = None) -> str:
    import collab_ui as CU
    return CU.ago(t, now) if t else ""


_ = time
