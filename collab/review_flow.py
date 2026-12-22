"""Las revisiones y galerías de Flow en la revisión común (C4, sin Qt; arquitectura §7.6, tabla de correspondencias).

Flow sigue guardando su compartición en el documento (`flow_share`) y su pestaña sigue igual; esto la refleja en
`collab.review` sin perder nada, para que todas las revisiones se lean igual (informe, COLLABORATION HUB):

- una compartición = una solicitud (`origin` «flow», `link_id` = id de la compartición), ya pedida;
- cada archivo subido = un elemento; su versión es la huella de lo subido (`sig`): al volver a publicar con otra
  imagen empieza una ronda nueva y la aprobación anterior queda en la versión vieja (antes quedaba sobre otra
  imagen, R2);
- cada comentario de Drive = un comentario (con sus respuestas; las tuyas como «Tú»), resuelto si lo está;
- lo que el texto decide (`flow_share.verdict`: aprueba / pide cambios sin resolver) = decisión de su autor **sin
  verificar** (Drive no dice quién es de verdad); lo fijado a mano (`manual`) = decisión tuya (`manual`).
Se puede repetir: lo ya traído no se duplica.
"""
from __future__ import annotations

from collab import review as RV

_MANUAL = {"approved": "approved", "changes": "changes"}


def find(rv: RV.Reviews, share_id: str) -> dict | None:
    return next((r for r in rv.all(origin="flow", link_id=share_id)), None)


def sync_share(rv: RV.Reviews, s: dict, doc_name: str = "") -> str:
    """Refleja una compartición de Flow; devuelve el id de su solicitud."""
    import flow_share as FS
    r = find(rv, s["id"])
    items = [{"key": it["key"], "path": it.get("src") or "", "title": it.get("name", ""),
              "version": it.get("sig") or ""} for it in s.get("items", [])]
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
    rv.refresh(rid, versions={it["key"]: it["version"] for it in items if it["version"]})
    by_file = {it.get("file_id"): it for it in s.get("items", []) if it.get("file_id")}
    for fid, cs in (s.get("comments") or {}).items():
        it = by_file.get(fid)
        if not it:
            continue
        for c in sorted(cs, key=lambda c: c.get("time", "")):
            who = c.get("author") or "Cliente"
            if who not in {p["principal"] for p in rv.participants(rid)}:
                rv.set_participant(rid, who, "approver")
            new = rv.comment(rid, who, c.get("text") or "(sin texto)", key=it["key"], source="drive",
                             external_id="c:" + c["id"])
            root = new or rv.st.one("select * from review_comment where review_id = ? and external_id = ?",
                                    (rid, "c:" + c["id"]))
            for rp in c.get("replies", []):
                if rp.get("text"):
                    rv.comment(rid, RV.OWNER if rp.get("me") else (rp.get("author") or "Cliente"), rp["text"],
                               parent=root["id"], source="drive", external_id="r:" + rp.get("id", ""))
            if bool(c.get("resolved")) != (root["status"] == "resolved"):
                rv.resolve(root["id"], reopen=not c.get("resolved"))
            v = c.get("verdict")
            dec = "approved" if v == FS.APPROVE else "changes" if v == FS.CHANGE and not c.get("resolved") else ""
            if dec:
                rv.decide(rid, it["key"], who, dec, note=c.get("text", ""), transport="drive",
                          external_id=f"d:{c['id']}:{it.get('sig', '')}", comment_id=root["id"])
    for it in s.get("items", []):
        m = _MANUAL.get(it.get("manual") or "")
        if m:
            rv.decide(rid, it["key"], RV.OWNER, m, transport="manual",
                      external_id=f"m:{it['key']}:{m}:{it.get('sig', '')}")
    return rid


def sync_document(rv: RV.Reviews, doc: dict) -> list[str]:
    """Todas las comparticiones publicadas de un documento de Flow."""
    import flow_share as FS
    return [sync_share(rv, s, doc.get("name", "")) for s in FS.shares(doc) if s.get("items")]
