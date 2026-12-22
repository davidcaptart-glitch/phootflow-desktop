"""Las revisiones y galerías de Flow en la revisión común (C4, sin Qt; arquitectura §7.6, tabla de correspondencias).

Flow sigue guardando su compartición en el documento (`flow_share`) y su pestaña sigue igual; esto la refleja en
`collab.review` sin perder nada, para que todas las revisiones se lean igual (informe, COLLABORATION HUB):

- una compartición = una solicitud (`origin` «flow», `link_id` = id de la compartición), ya pedida;
- cada archivo subido = un elemento; su versión es la huella de lo subido (`sig`) y se apunta **cuándo se publicó**
  cada una: al volver a publicar con otra imagen empieza una ronda nueva;
- cada comentario de Drive = un comentario **de la versión que había cuando se escribió** (su fecha frente a la de
  publicación; si es anterior a todas, la primera que se vio). Drive conserva los comentarios al cambiar el contenido
  del archivo, así que esto es lo que impide que un «aprobado» de la versión 1 valga para la 2 (R2). Sin fecha
  legible, el comentario queda sin versión y no puede contar (se dice);
- **ningún texto de Drive decide nada** (D-20): lo que se lee en un comentario («perfecto», «cambia esto») llega a la
  bandeja de C3 como propuesta (`drive_inbox.from_flow`). Solo al confirmarla el fotógrafo (`confirm_proposal`)
  es una decisión de su autor, sin verificar y «confirmada por ti», sobre la versión de ese comentario. Quien comenta
  no se vuelve aprobador: los aprobadores los elige el fotógrafo (o `make_approver` al confirmar). Un «pide cambios»
  sin confirmar solo avisa (`warnings`);
- lo fijado a mano en Flow (`manual`) = decisión tuya sobre la versión publicada; si lo quitas, se retira.
Se puede repetir: lo ya traído no se duplica.
"""
from __future__ import annotations

import datetime as dt

from collab import review as RV
from collab.model import CollabError

_MANUAL = {"approved": "approved", "changes": "changes"}
DECISION_OF = {"select": "approved", "retouch": "changes"}       # acción de la bandeja → decisión
NO_VERSION = ("No se sabe a qué versión se refería este comentario (Drive no da su fecha): no puede contar como "
              "decisión.")


def _when(t) -> float | None:
    """La fecha de Drive (RFC 3339) en segundos; None si no se entiende."""
    if isinstance(t, (int, float)):
        return float(t)
    try:
        return dt.datetime.fromisoformat(str(t).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def find(rv: RV.Reviews, share_id: str) -> dict | None:
    return next((r for r in rv.all(origin="flow", link_id=share_id)), None)


def sync_share(rv: RV.Reviews, s: dict, doc_name: str = "", now: float | None = None) -> str:
    """Refleja una compartición de Flow; devuelve el id de su solicitud."""
    import flow_share as FS
    published = float(s.get("published") or 0) or None
    items = [{"key": it["key"], "path": it.get("src") or "", "title": it.get("name", ""),
              "version": it.get("sig") or "", "seen_at": published} for it in s.get("items", [])]
    r = find(rv, s["id"])
    if r is None:
        title = s.get("name") or FS.KINDS.get(s.get("kind"), "Flow")
        r = rv.create(f"{doc_name} · {title}" if doc_name else title, items, approvers=(), origin="flow",
                      link_id=s["id"])
        with rv.st.tx() as db:                  # ya publicada: no pasa por borrador
            db.execute("update review_request set state = ? where id = ?", (RV.READY, r["id"]))
    else:
        known = {it["key"] for it in rv.items(r["id"], with_state=False)}
        rv.add_items(r["id"], [it for it in items if it["key"] not in known])
        for it in rv.items(r["id"], with_state=False):
            if it["key"] not in {x["key"] for x in items}:
                rv.remove_item(r["id"], it["key"])
    rid = r["id"]
    if rv.state(rid) in (RV.FINAL, RV.ARCHIVED):
        return rid
    rv.refresh(rid, versions={it["key"]: it["version"] for it in items if it["version"]}, seen_at=published)
    by_file = {it.get("file_id"): it for it in s.get("items", []) if it.get("file_id")}
    for fid, cs in (s.get("comments") or {}).items():
        it = by_file.get(fid)
        if not it:
            continue
        for c in sorted(cs, key=lambda c: str(c.get("time", ""))):
            ver = rv.version_at(rid, it["key"], _when(c.get("time")))
            new = rv.comment(rid, c.get("author") or "Cliente", c.get("text") or "(sin texto)", key=it["key"],
                             source="drive", external_id="c:" + c["id"], version=ver or "")
            root = new or rv.st.one("select * from review_comment where review_id = ? and external_id = ?",
                                    (rid, "c:" + c["id"]))
            for rp in c.get("replies", []):
                if rp.get("text"):
                    rv.comment(rid, RV.OWNER if rp.get("me") else (rp.get("author") or "Cliente"), rp["text"],
                               parent=root["id"], source="drive", external_id="r:" + rp.get("id", ""))
            if bool(c.get("resolved")) != (root["status"] == "resolved"):
                rv.resolve(root["id"], reopen=not c.get("resolved"))
    for it in s.get("items", []):
        _manual(rv, rid, it)
    return rid


def _manual(rv: RV.Reviews, rid: str, it: dict) -> None:
    """Lo fijado a mano en Flow = tu decisión sobre la versión publicada; quitarlo (o cambiarlo) retira la de antes."""
    m = _MANUAL.get(it.get("manual") or "")
    want = f"m:{it['key']}:{m}:{it.get('sig', '')}" if m else ""
    for d in rv.st.q("select * from review_decision where review_id = ? and key = ? and external_id like ? "
                     "and withdrawn_at is null", (rid, it["key"], f"m:{it['key']}:%")):
        if d["external_id"] != want:
            rv.withdraw(d["id"], why="ya no está fijado a mano en Flow")
    if m:
        rv.decide(rid, it["key"], RV.OWNER, m, transport="manual", external_id=want)


def sync_document(rv: RV.Reviews, doc: dict) -> list[str]:
    """Todas las comparticiones publicadas de un documento de Flow."""
    import flow_share as FS
    return [sync_share(rv, s, doc.get("name", "")) for s in FS.shares(doc) if s.get("items")]


def _comment_of(rv: RV.Reviews, rid: str, it: dict) -> dict | None:
    ext = ("r:" + it["reply_id"]) if it.get("reply_id") else ("c:" + it["comment_id"])
    return rv.st.one("select * from review_comment where review_id = ? and external_id = ?", (rid, ext))


def confirm_proposal(rv: RV.Reviews, box, iid: str, action: str | None = None,
                     make_approver: bool = False) -> dict:
    """El fotógrafo confirma una propuesta de la bandeja sobre una compartición de Flow: la decisión de quien escribió
    el comentario, sobre **la versión de ese comentario**, sin verificar y confirmada por ti. Un «aprobado» de alguien
    que no aprueba en esta revisión no se apunta salvo que lo hagas aprobador (`make_approver`)."""
    it = box.get(iid)
    if not it or it["origin"] != "flow":
        raise CollabError("Esa propuesta no es de una compartición de Flow.")
    act = action or it["suggestion"]
    decision = DECISION_OF.get(act)
    if not decision:
        raise CollabError("Elige si es una aprobación o si pide cambios.")
    r = find(rv, it["link_id"])
    if not r:
        raise CollabError("Esta compartición aún no está en la revisión común: sincronízala antes.")
    c = _comment_of(rv, r["id"], it)
    if not c:
        raise CollabError("No encuentro ese comentario en la revisión.")
    if not c["version"]:
        raise CollabError(NO_VERSION)
    who = c["author"]
    roles = {p["principal"]: p["role"] for p in rv.participants(r["id"])}
    if decision == "approved" and who != RV.OWNER and roles.get(who) != "approver":
        if not make_approver:
            raise CollabError(f"{who} no aprueba en esta revisión: hazlo aprobador o decide tú.")
        rv.set_participant(r["id"], who, "approver")
    elif who not in roles and who != RV.OWNER:
        rv.set_participant(r["id"], who, "reviewer")
    d = rv.decide(r["id"], c["key"], who, decision, note=c["body"], transport="drive", verified=False,
                  external_id="p:" + iid, comment_id=c["id"], version=c["version"])
    if not d:                                    # ya se había confirmado antes (y se deshizo): otra vez
        old = rv.st.one("select * from review_decision where external_id = ?", ("p:" + iid,))
        with rv.st.tx() as db:
            db.execute("update review_decision set withdrawn_at = null where id = ?", (old["id"],))
        d = old
    box.confirm_external(iid, act, {"review_decision": d["id"], "review": r["id"], "version": c["version"]})
    return d


def warnings(rv: RV.Reviews, box, rid: str) -> dict[str, list[str]]:
    """Por elemento: «pide cambios» que el fotógrafo aún no ha confirmado (avisan; no cambian el estado)."""
    from collab import inbox as IB
    r = rv.get(rid)
    out: dict[str, list[str]] = {}
    for p in box.items(origin="flow", link_id=r["link_id"]):
        if p["suggestion"] != IB.RETOUCH:
            continue
        c = _comment_of(rv, rid, p)
        if c:
            out.setdefault(c["key"], []).append(f"{p['author'] or 'Cliente'} pide cambios (sin confirmar): "
                                                f"«{p['text'][:80]}»")
    return out
